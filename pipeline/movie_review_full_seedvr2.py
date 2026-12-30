"""Full-movie review + checks for a SeedVR2 movie upscale (issue #38: intro, end, middle).

Checks a whole-movie output mp4 against the 853x480 source clip and the original
source movie:
  - probe: frame count / fps / dimensions / audio streams vs source
  - temporal continuity across chunk seams (crossfade overlaps): per-pair luma MAD
    at low resolution for the whole movie; seam pairs vs local neighbourhood
  - edge fix: last 3 columns and last 3 rows brightness of output frames vs the
    source (before-fix was ~7-28 against ~59-77 in the source)
  - sampled quality metrics: sharpness, colour delta, fidelity at source resolution
  - review sheets: overview old vs new, bottom-right 1:1 edge crops, seam strips

Writes metrics json + review PNGs (committed) and prints a summary.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as ndi
from skimage.metrics import structural_similarity as ssim

sys.path.insert(0, str(Path(__file__).parent))
from movie_full_seedvr2 import probe  # noqa: E402
from movie_upscale_seedvr2 import decode_clip  # noqa: E402


def luma(a):
    return (0.299 * a[..., 0] + 0.587 * a[..., 1] + 0.114 * a[..., 2]).astype(np.float32)


def highpass_std(a, sigma=2.0):
    y = luma(a)
    return float((y - ndi.gaussian_filter(y, sigma)).std())


def old_frame(src, w, h):
    return np.asarray(Image.fromarray(src, "RGB").resize((w, h), Image.LANCZOS))


def decode_gray(path, w, h):
    raw = subprocess.check_output([
        "ffmpeg", "-v", "error", "-i", str(path), "-vf", f"scale={w}:{h}",
        "-f", "rawvideo", "-pix_fmt", "gray", "-"])
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w).astype(np.float32)


def decode_selected_rgb(path, indices, vf_prefix=""):
    """Decode the given frame indices in one pass; returns dict idx -> HxWx3 uint8."""
    idx_sorted = sorted(set(indices))
    sel = "+".join(f"eq(n\\,{i})" for i in idx_sorted)
    vf = (vf_prefix + "," if vf_prefix else "") + f"select='{sel}'"
    st = probe(path)
    w, h = int(st["width"]), int(st["height"])
    raw = subprocess.check_output([
        "ffmpeg", "-v", "error", "-i", str(path), "-vf", vf, "-vsync", "0",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-"])
    arr = np.frombuffer(raw, np.uint8).reshape(-1, h, w, 3)
    assert len(arr) == len(idx_sorted), f"{path}: got {len(arr)} frames for {len(idx_sorted)} indices"
    return {i: arr[k] for k, i in enumerate(idx_sorted)}, w, h


class FrameStore:
    def __init__(self, manifest):
        self.starts = manifest["starts"]
        self.chunk_len = manifest["chunk_frames"]
        self.dirs = [Path(c["out_dir"]) for c in manifest["chunks"]]
        self.n = manifest["n_frames"]

    def chunk_for(self, g):
        k = 0
        for i, s in enumerate(self.starts):
            if s <= g:
                k = i
            else:
                break
        return k, g - self.starts[k]

    def frame(self, g):
        k, local = self.chunk_for(g)
        return np.asarray(Image.open(self.dirs[k] / "final" / f"frame_{local:03d}.png").convert("RGB"))

    def frame_out(self, g):
        """Assembled frame: linear crossfade in chunk overlaps (same as the encoder)."""
        k, _ = self.chunk_for(g)
        if k == 0 or g >= self.starts[k - 1] + self.chunk_len:
            return self.frame(g)
        kp = k - 1
        o = self.starts[kp] + self.chunk_len - self.starts[k]
        w = (g - self.starts[k] + 1) / (o + 1)
        a = np.asarray(Image.open(self.dirs[kp] / "final" / f"frame_{g - self.starts[kp]:03d}.png").convert("RGB"))
        b = np.asarray(Image.open(self.dirs[k] / "final" / f"frame_{g - self.starts[k]:03d}.png").convert("RGB"))
        return np.clip(np.round((1.0 - w) * a.astype(np.float32) + w * b.astype(np.float32)), 0, 255).astype(np.uint8)


def make_overview(store, full_clip, frames_idx, width, height, out_path, label="Intro"):
    frames, sw, sh, fps = decode_clip(full_clip)
    tw, th = 426, 240
    pad, lh = 10, 18
    cols, rows = 2, (len(frames_idx) + 1) // 2
    cell_w = 2 * tw + 3 * pad
    cell_h = lh + th + pad
    W = cols * cell_w + pad
    H = 34 + rows * cell_h + pad
    sheet = Image.new("RGB", (W, H), (22, 22, 26))
    d = ImageDraw.Draw(sheet)
    d.text((pad, 8), f"{label} full 1920x1080 SeedVR2 7B INT8 (edge-padded) — old = 853x480 source -> 1080p lanczos, new = SeedVR2", fill=(235, 235, 240))
    for n, g in enumerate(frames_idx):
        r, c = divmod(n, cols)
        x = pad + c * cell_w
        y = 34 + r * cell_h
        old = old_frame(frames[g], width, height)
        new = store.frame_out(g)
        d.text((x, y), f"frame {g} ({g / 29.97:.2f}s)  OLD", fill=(205, 205, 210))
        d.text((x + tw + pad, y), "NEW SeedVR2 1920x1080", fill=(190, 220, 255))
        sheet.paste(Image.fromarray(old).resize((tw, th), Image.LANCZOS), (x, y + lh))
        sheet.paste(Image.fromarray(new).resize((tw, th), Image.LANCZOS), (x + tw + pad, y + lh))
    sheet.save(out_path, optimize=True)
    return str(out_path)


def make_edge_sheet(store, full_clip, frames_idx, width, height, out_path, cw=560, ch=340):
    frames, sw, sh, fps = decode_clip(full_clip)
    pad, lh = 10, 18
    W = 2 * cw + 3 * pad
    H = 34 + len(frames_idx) * (lh + ch + pad) + pad
    sheet = Image.new("RGB", (W, H), (22, 22, 26))
    d = ImageDraw.Draw(sheet)
    d.text((pad, 8), "Bottom-right corner 1:1 (last columns + last rows) — old = source 1080p lanczos, new = SeedVR2 edge-padded", fill=(235, 235, 240))
    y = 34
    for g in frames_idx:
        old = old_frame(frames[g], width, height)
        new = store.frame_out(g)
        x0, y0 = width - cw, height - ch
        d.text((pad, y), f"frame {g}  OLD 1:1 ({x0},{y0})", fill=(205, 205, 210))
        d.text((pad + cw + pad, y), "NEW 1:1", fill=(190, 220, 255))
        sheet.paste(Image.fromarray(old[y0:y0 + ch, x0:x0 + cw]), (pad, y + lh))
        sheet.paste(Image.fromarray(new[y0:y0 + ch, x0:x0 + cw]), (pad + cw + pad, y + lh))
        y += lh + ch + pad
    sheet.save(out_path, optimize=True)
    return str(out_path)


def make_seam_sheet(store, full_clip, seams, width, height, out_path, thumb_w=440, thumb_h=248):
    """seams: list of (k, [global frame indices to show])."""
    frames, sw, sh, fps = decode_clip(full_clip)
    pad, lh = 10, 18
    per = max(len(fr) for _, fr in seams)
    W = per * (thumb_w + pad) + pad
    H = 34 + len(seams) * (lh + thumb_h + pad) + pad
    sheet = Image.new("RGB", (W, H), (22, 22, 26))
    d = ImageDraw.Draw(sheet)
    d.text((pad, 8), "Chunk-seam strips (crossfaded overlap frames) — new SeedVR2 frames around each seam", fill=(235, 235, 240))
    y = 34
    for k, fidx in seams:
        for j, g in enumerate(fidx):
            x = pad + j * (thumb_w + pad)
            d.text((x, y), f"seam {k}->{k + 1}  frame {g}", fill=(190, 220, 255))
            img = Image.fromarray(store.frame_out(g)).resize((thumb_w, thumb_h), Image.LANCZOS)
            sheet.paste(img, (x, y + lh))
        y += lh + thumb_h + pad
    sheet.save(out_path, optimize=True)
    return str(out_path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True, help="original source movie (wbm)")
    ap.add_argument("--full-clip", required=True, help="853x480 ffv1 source clip")
    ap.add_argument("--out", required=True, help="output mp4")
    ap.add_argument("--scratch", required=True, help="scratch dir with full_run_manifest.json")
    ap.add_argument("--review-dir", required=True)
    ap.add_argument("--metrics-out", required=True)
    ap.add_argument("--width", type=int, default=1920)
    ap.add_argument("--height", type=int, default=1080)
    ap.add_argument("--step", type=int, default=25, help="sample every N frames for quality metrics")
    ap.add_argument("--prefix", default="movie", help="review sheet filename prefix (<prefix>_full_*.png)")
    ap.add_argument("--label", default="Movie", help="human label in the overview title")
    ap.add_argument("--overview-frames", default="", help="comma-separated global frame indices for the overview sheet")
    ap.add_argument("--edge-frames", default="", help="comma-separated global frame indices for the edge luma check")
    ap.add_argument("--edge-sheet-frames", default="", help="comma-separated global frame indices for the edge crop sheet")
    ap.add_argument("--seam-k", default="", help="comma-separated chunk seam indices for the seam sheet")
    a = ap.parse_args()

    scratch = Path(a.scratch)
    manifest = json.loads((scratch / "full_run_manifest.json").read_text())
    store = FrameStore(manifest)
    starts = manifest["starts"]
    chunk_len = manifest["chunk_frames"]
    n_frames = manifest["n_frames"]
    out_mp4 = Path(a.out)
    source = Path(a.source)
    review_dir = Path(a.review_dir)
    review_dir.mkdir(parents=True, exist_ok=True)

    # ---- probe checks ----
    st_out = probe(out_mp4)
    st_src = probe(source)
    streams = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "stream=index,codec_type,codec_name",
        "-of", "json", str(out_mp4)]))["streams"]
    audio_streams = [s for s in streams if s.get("codec_type") == "audio"]
    probe_check = {
        "source_frames": int(st_src["nb_read_frames"]),
        "output_frames": int(st_out["nb_read_frames"]),
        "source_fps": st_src["r_frame_rate"], "output_fps": st_out["r_frame_rate"],
        "source_size": [int(st_src["width"]), int(st_src["height"])],
        "output_size": [int(st_out["width"]), int(st_out["height"])],
        "output_codec": st_out["codec_name"], "output_pix_fmt": st_out["pix_fmt"],
        "output_duration_s": st_out["duration"], "output_bytes": st_out["format_size"],
        "audio_streams": len(audio_streams),
    }
    print("probe:", json.dumps(probe_check), flush=True)

    # ---- temporal continuity + seams (low-res full movie) ----
    lw, lh_ = 320, 180
    out_g = decode_gray(out_mp4, lw, lh_)
    src_g = decode_gray(a.full_clip, lw, lh_)
    mad_out = np.abs(np.diff(out_g, axis=0)).mean((1, 2)) / 255 * 100
    mad_src = np.abs(np.diff(src_g, axis=0)).mean((1, 2)) / 255 * 100
    seam_checks = []
    seam_pairs = set()
    for k in range(len(starts) - 1):
        s0, s1 = starts[k], starts[k + 1]
        o = s0 + chunk_len - s1
        # pairs (g -> g+1) inside/at the overlap: g in [s1-1, s0+chunk_len-2]
        lo, hi = max(0, s1 - 1), min(len(mad_out) - 1, s0 + chunk_len - 1)
        in_seam = mad_out[lo:hi]
        ctx = np.r_[mad_out[max(0, lo - 30):lo], mad_out[hi + 1:min(len(mad_out), hi + 31)]]
        src_seam = mad_src[lo:hi]
        src_ctx = np.r_[mad_src[max(0, lo - 30):lo], mad_src[hi + 1:min(len(mad_src), hi + 31)]]
        frame_diff_lo, frame_diff_hi = max(0, s1), min(len(mad_out) - 1, s0 + chunk_len - 1)
        seam_pairs.update(range(lo, hi))
        seam_checks.append({
            "seam": f"{k}->{k+1}", "overlap_frames": o,
            "overlap_global": [s1, s0 + chunk_len - 1],
            "overlap_frame_diff": [frame_diff_lo, frame_diff_hi],
            "seam_mad_pct_mean": round(float(in_seam.mean()), 4),
            "seam_mad_pct_max": round(float(in_seam.max()), 4),
            "context_mad_pct_mean": round(float(ctx.mean()), 4) if len(ctx) else None,
            "ratio_seam_over_context": round(float(in_seam.mean() / ctx.mean()), 3) if len(ctx) and ctx.mean() > 0 else None,
            "src_seam_mad_pct_mean": round(float(src_seam.mean()), 4),
            "src_context_mad_pct_mean": round(float(src_ctx.mean()), 4) if len(src_ctx) else None,
        })
    seam_ratios = [s["ratio_seam_over_context"] for s in seam_checks if s["ratio_seam_over_context"]]
    # A seam spike counts only if the output seam motion exceeds 1.5x BOTH the local
    # output context AND the source's own motion in the same seam (a source fade to
    # black, for example, has a real cut that the upscale merely reproduces).
    seam_spikes = []
    for s in seam_checks:
        base = max(s["context_mad_pct_mean"] or 0.0, s["src_seam_mad_pct_mean"])
        s["effective_seam_ratio"] = round(s["seam_mad_pct_mean"] / base, 3) if base > 0 else None
        if s["effective_seam_ratio"] is not None and s["effective_seam_ratio"] > 1.5:
            seam_spikes.append({"seam": s["seam"], "ratio": s["effective_seam_ratio"]})
    eff_ratios = [s["effective_seam_ratio"] for s in seam_checks if s["effective_seam_ratio"]]
    temporal = {
        "old_1080p_lanczos_mean_mad_pct": round(float(mad_src.mean()), 4),
        "seedvr2_mean_mad_pct": round(float(mad_out.mean()), 4),
        "ratio_new_over_old": round(float(mad_out.mean() / mad_src.mean()), 3),
        "per_pair_kind": "320x180 gray full movie",
        "seams": seam_checks,
        "seam_ratio_max": round(float(max(seam_ratios)), 3) if seam_ratios else None,
        "seam_ratio_mean": round(float(np.mean(seam_ratios)), 3) if seam_ratios else None,
        "seam_ratio_above_1_5_count": int(sum(1 for r in seam_ratios if r > 1.5)),
        "seam_effective_ratio_max": round(float(max(eff_ratios)), 3) if eff_ratios else None,
        "seam_effective_ratio_mean": round(float(np.mean(eff_ratios)), 3) if eff_ratios else None,
        "seam_spikes": seam_spikes,
    }
    print("temporal:", json.dumps({k: v for k, v in temporal.items() if k != "seams"}), flush=True)

    # ---- sampled quality metrics (PNG final frames vs source clip) ----
    src_frames, sw, sh, fps = decode_clip(a.full_clip)
    sample_idx = sorted(set(list(range(0, n_frames, a.step))
                            + [g for g in (60, 429, 806, 1792, 2601, 3282, 4031, 5400) if g < n_frames]))
    sharp_old, sharp_new, mae, psnr, ssimv = [], [], [], [], []
    old_sum = np.zeros(3); new_sum = np.zeros(3); px = 0
    for n, g in enumerate(sample_idx):
        old = old_frame(src_frames[g], a.width, a.height)
        new = store.frame_out(g)
        assert new.shape == (a.height, a.width, 3)
        sharp_old.append(highpass_std(old)); sharp_new.append(highpass_std(new))
        old_sum += old.reshape(-1, 3).sum(0, dtype=np.float64)
        new_sum += new.reshape(-1, 3).sum(0, dtype=np.float64)
        px += a.width * a.height
        d1 = np.asarray(Image.fromarray(new, "RGB").resize((sw, sh), Image.LANCZOS), np.float32)
        s1 = src_frames[g].astype(np.float32)
        diff = np.abs(d1 - s1)
        mae.append(float(diff.mean()))
        mse = float(((d1 - s1) ** 2).mean())
        psnr.append(float(10 * np.log10(255.0 ** 2 / mse)) if mse > 0 else 99.0)
        if n % 4 == 0:
            ssimv.append(float(ssim(src_frames[g], d1.astype(np.uint8), channel_axis=2, data_range=255)))
    old_mean = old_sum / px; new_mean = new_sum / px
    quality = {
        "n_sampled_frames": len(sample_idx), "sample_step": a.step,
        "sharpness_luma_highpass_sigma2": {
            "old_1080p_lanczos_mean": round(float(np.mean(sharp_old)), 3),
            "seedvr2_mean": round(float(np.mean(sharp_new)), 3),
            "ratio_new_over_old": round(float(np.mean(sharp_new) / np.mean(sharp_old)), 3)},
        "colour_means_rgb_1080p": {
            "old": [round(float(x), 3) for x in old_mean],
            "seedvr2_pst": [round(float(x), 3) for x in new_mean],
            "delta": [round(float(x), 3) for x in (new_mean - old_mean)]},
        "fidelity_at_source_res": {
            "mae_mean": round(float(np.mean(mae)), 3),
            "psnr_mean": round(float(np.mean(psnr)), 2),
            "ssim_mean_sampled_every4": round(float(np.mean(ssimv)), 4)},
    }
    print("quality:", json.dumps(quality), flush=True)

    # ---- edge checks on decoded output mp4 frames vs original source frames ----
    if a.edge_frames:
        edge_idx = [int(x) for x in a.edge_frames.split(",")]
    else:
        edge_idx = [int(round(x)) for x in np.linspace(0.018 * n_frames, 0.968 * n_frames, 11)]
    out_sel, ow, oh = decode_selected_rgb(out_mp4, edge_idx)
    src_sel, swm, shm = decode_selected_rgb(source, edge_idx)
    edge_rows = []
    for g in edge_idx:
        oy = luma(out_sel[g].astype(np.float32))
        sy = luma(src_sel[g].astype(np.float32))
        row = {
            "frame": g,
            "out_right_3cols_luma": [round(float(oy[:, -k].mean()), 1) for k in (3, 2, 1)],
            "src_right_3cols_luma": [round(float(sy[:, -k].mean()), 1) for k in (3, 2, 1)],
            "out_bottom_3rows_luma": [round(float(oy[-k, :].mean()), 1) for k in (3, 2, 1)],
            "src_bottom_3rows_luma": [round(float(sy[-k, :].mean()), 1) for k in (3, 2, 1)],
            "out_left_3cols_luma": [round(float(oy[:, k].mean()), 1) for k in (0, 1, 2)],
            "out_top_3rows_luma": [round(float(oy[k, :].mean()), 1) for k in (0, 1, 2)],
        }
        edge_rows.append(row)
    # pass criteria: on every sampled frame where source is not black, the last 3
    # columns/rows of the output are not dark (>= 0.75x source, and > 10 levels).
    bad = []
    for r, g in zip(edge_rows, edge_idx):
        for kind in ("right_3cols", "bottom_3rows"):
            for i in range(3):
                so = r[f"src_{kind}_luma"][i]; oo = r[f"out_{kind}_luma"][i]
                if so > 20 and (oo < 0.75 * so or oo < 10):
                    bad.append({"frame": g, "edge": f"{kind}[{i}]", "src": so, "out": oo})
    edge_check = {
        "sample_frames": edge_idx,
        "per_frame": edge_rows,
        "min_out_right_3cols_luma": round(float(min(min(r["out_right_3cols_luma"]) for r in edge_rows)), 1),
        "min_out_bottom_3rows_luma": round(float(min(min(r["out_bottom_3rows_luma"]) for r in edge_rows)), 1),
        "min_src_right_3cols_luma": round(float(min(min(r["src_right_3cols_luma"]) for r in edge_rows)), 1),
        "min_src_bottom_3rows_luma": round(float(min(min(r["src_bottom_3rows_luma"]) for r in edge_rows)), 1),
        "failures": bad,
        "pass": len(bad) == 0,
    }
    print("edges:", json.dumps({k: v for k, v in edge_check.items() if k != "per_frame"}), flush=True)

    # ---- review sheets ----
    overview_idx = ([int(x) for x in a.overview_frames.split(",")] if a.overview_frames
                    else [int(round(x)) for x in np.linspace(0.02 * n_frames, 0.9 * n_frames, 4)])
    edge_sheet_idx = ([int(x) for x in a.edge_sheet_frames.split(",")] if a.edge_sheet_frames
                      else [int(round(x)) for x in np.linspace(0.077 * n_frames, 0.82 * n_frames, 3)])
    sheet_prefix = f"{a.prefix}_full"
    sheets = {}
    sheets["overview"] = make_overview(store, a.full_clip, overview_idx, a.width, a.height,
                                       review_dir / f"{sheet_prefix}_overview.png", label=a.label)
    sheets["edges"] = make_edge_sheet(store, a.full_clip, edge_sheet_idx, a.width, a.height,
                                      review_dir / f"{sheet_prefix}_edges.png")
    # seam strips: choose 3 seams spread across the movie with visible motion
    if a.seam_k:
        seam_k = [int(x) for x in a.seam_k.split(",")]
    else:
        seam_k = [int(round(x)) for x in np.linspace(0.15, 0.72, 3) * (len(starts) - 1)]
    seams = []
    for k in seam_k:
        if k >= len(starts) - 1:
            continue
        s1 = starts[k + 1]
        o = starts[k] + chunk_len - s1
        mid = s1 + o // 2
        seams.append((k, [mid - 2, mid, mid + 2, mid + 5]))
    sheets["seams"] = make_seam_sheet(store, a.full_clip, seams, a.width, a.height,
                                      review_dir / f"{sheet_prefix}_seams.png")
    print("sheets:", sheets, flush=True)

    result = {
        "probe": probe_check,
        "temporal": temporal,
        "quality": quality,
        "edges": edge_check,
        "review_sheets": {k: str(Path(v).name) for k, v in sheets.items()},
        "chunks": len(starts), "chunk_frames": chunk_len,
        "edge_pad_to": manifest.get("edge_pad_to"),
    }
    Path(a.metrics_out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.metrics_out).write_text(json.dumps(result, indent=1))
    print("wrote", a.metrics_out, flush=True)

    assert probe_check["source_frames"] == probe_check["output_frames"], "frame count mismatch"
    assert probe_check["output_size"] == [a.width, a.height]
    assert probe_check["output_fps"] == probe_check["source_fps"], "fps mismatch"
    assert probe_check["audio_streams"] == 0, "audio stream present"
    assert edge_check["pass"], f"edge check failures: {bad[:5]}"
    assert not temporal["seam_spikes"], f"seam temporal spike >1.5x context and source: {temporal['seam_spikes']}"


if __name__ == "__main__":
    main()
