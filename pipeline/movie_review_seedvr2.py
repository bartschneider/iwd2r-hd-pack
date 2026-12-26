"""Metrics + old-vs-new review sheets for the intro-movie SeedVR2 sample (issue #38).

Reads each source clip (`clips/<name>.mkv`) and its upscaled frames
(`out/<name>/final/frame_NNN.png`), computes colour / sharpness / fidelity / temporal
metrics, and writes old-vs-new review sheets (full frame + 1:1 detail crops).

Old baseline = the source clip scaled to the output size with lanczos, i.e. what the
1080-line screen gets today from the current source.
"""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as ndi
from skimage.metrics import structural_similarity as ssim

sys.path.insert(0, str(Path(__file__).parent))
from movie_upscale_seedvr2 import decode_clip

HD_EXP = Path(os.environ.get("HD_EXP", str(Path.home() / "hd-exp")))
ROOT = HD_EXP / "movies" / "intro"

CLIPS = {
    "a1": {"width": 1920, "height": 1080, "title": "A1  IWINTRO.wbm 0:10-0:15  (3D building + garden)",
           "crops": [(620, 60), (1040, 600)]},
    "a2": {"width": 1920, "height": 1080, "title": "A2  IWINTRO.wbm 1:12-1:17  (ink drawings in the book)",
           "crops": [(470, 30), (850, 280)]},
    "b1": {"width": 1440, "height": 1080, "title": "B1  Intro.mve 0:10-0:15  (3D building + garden)",
           "crops": [(420, 60), (720, 600)]},
    "b2": {"width": 1440, "height": 1080, "title": "B2  Intro.mve 1:12-1:17  (ink drawings in the book)",
           "crops": [(300, 40), (650, 280)]},
}


def luma(a):
    return (0.299 * a[..., 0] + 0.587 * a[..., 1] + 0.114 * a[..., 2]).astype(np.float32)


def highpass_std(a, sigma=2.0):
    y = luma(a)
    return float((y - ndi.gaussian_filter(y, sigma)).std())


def old_frame(src, w, h):
    return np.asarray(Image.fromarray(src, "RGB").resize((w, h), Image.LANCZOS))


def evaluate_clip(name, cfg):
    clip = ROOT / "clips" / f"{name}.mkv"
    fdir = ROOT / "out" / name / "final"
    frames, sw, sh, fps = decode_clip(clip)
    files = sorted(fdir.glob("frame_*.png"))
    w, h = cfg["width"], cfg["height"]
    assert len(files) == len(frames), f"{name}: {len(files)} outputs vs {len(frames)} source frames"
    sharp_new, sharp_old = [], []
    mad_new, mad_old = [], []
    static_new, static_old, static_frac = [], [], []
    mae, psnr, ssimv = [], [], []
    old_sum = np.zeros(3); new_sum = np.zeros(3); px = 0
    prev_old = prev_new = None
    prev_old_rgb = prev_new_rgb = None
    for i, f in enumerate(files):
        new = np.asarray(Image.open(f).convert("RGB"))
        assert new.shape == (h, w, 3), f"{name} frame {i}: {new.shape} != {(h, w, 3)}"
        old = old_frame(frames[i], w, h)
        sharp_old.append(highpass_std(old)); sharp_new.append(highpass_std(new))
        old_sum += old.reshape(-1, 3).sum(0, dtype=np.float64)
        new_sum += new.reshape(-1, 3).sum(0, dtype=np.float64)
        px += w * h
        if prev_old is not None:
            mad_old.append(float(np.abs(luma(old) - prev_old).mean()) / 255 * 100)
            mad_new.append(float(np.abs(luma(new) - prev_new).mean()) / 255 * 100)
            # static-source flicker: pixels whose 1080p source frame pair is essentially
            # unchanged; how much does the upscale move there between the same frames?
            static_mask = np.abs(old.astype(np.int16) - prev_old_rgb.astype(np.int16)).max(-1) <= 2
            # dilate/keep only where the mask is genuinely large
            if static_mask.any():
                static_frac.append(float(static_mask.mean()))
                static_old.append(float(np.abs(old.astype(np.int16) - prev_old_rgb.astype(np.int16))[
                    static_mask].mean()) / 255 * 100)
                static_new.append(float(np.abs(new.astype(np.int16) - prev_new_rgb.astype(np.int16))[
                    static_mask].mean()) / 255 * 100)
        prev_old, prev_new = luma(old), luma(new)
        prev_old_rgb, prev_new_rgb = old, new
        # fidelity at source resolution (new downscaled to source clip pixel grid)
        d1 = np.asarray(Image.fromarray(new, "RGB").resize((sw, sh), Image.LANCZOS), np.float32)
        s1 = frames[i].astype(np.float32)
        diff = np.abs(d1 - s1)
        mae.append(float(diff.mean()))
        mse = float(((d1 - s1) ** 2).mean())
        psnr.append(float(10 * np.log10(255.0 ** 2 / mse)) if mse > 0 else 99.0)
        if i % 3 == 0:
            ssimv.append(float(ssim(frames[i], d1.astype(np.uint8), channel_axis=2, data_range=255)))
    old_mean = old_sum / px; new_mean = new_sum / px
    out = {
        "clip": name, "source_size": [sw, sh], "out_size": [w, h],
        "n_frames_source": len(frames), "n_frames_output": len(files), "fps": fps,
        "frames": len(files),
        "sharpness_luma_highpass_sigma2": {
            "old_1080p_lanczos_mean": round(float(np.mean(sharp_old)), 3),
            "seedvr2_mean": round(float(np.mean(sharp_new)), 3),
            "ratio_new_over_old": round(float(np.mean(sharp_new) / np.mean(sharp_old)), 3)},
        "temporal_consecutive_luma_MAD_pct": {
            "old_1080p_lanczos_mean": round(float(np.mean(mad_old)), 4),
            "seedvr2_mean": round(float(np.mean(mad_new)), 4),
            "ratio_new_over_old": round(float(np.mean(mad_new) / np.mean(mad_old)), 3),
            "old_per_pair": [round(x, 3) for x in mad_old],
            "seedvr2_per_pair": [round(x, 3) for x in mad_new]},
        "static_source_flicker_1080p": {
            "static_pixel_frac_mean": round(float(np.mean(static_frac)), 4),
            "old_mean_pct": round(float(np.mean(static_old)), 4),
            "seedvr2_mean_pct": round(float(np.mean(static_new)), 4)},
        "colour_means_rgb_1080p": {
            "old": [round(float(x), 3) for x in old_mean],
            "seedvr2_pst": [round(float(x), 3) for x in new_mean],
            "delta": [round(float(x), 3) for x in (new_mean - old_mean)]},
        "fidelity_at_source_res": {
            "mae_mean": round(float(np.mean(mae)), 3),
            "psnr_mean": round(float(np.mean(psnr)), 2),
            "ssim_mean_every3": round(float(np.mean(ssimv)), 4)},
    }
    return out


def make_sheet(name, cfg, frame_idx=None, crops=None, out_path=None):
    clip = ROOT / "clips" / f"{name}.mkv"
    fdir = ROOT / "out" / name / "final"
    frames, sw, sh, fps = decode_clip(clip)
    files = sorted(fdir.glob("frame_*.png"))
    w, h = cfg["width"], cfg["height"]
    idx = frame_idx if frame_idx is not None else len(files) // 2
    idx = max(0, min(len(files) - 1, idx))
    new = np.asarray(Image.open(files[idx]).convert("RGB"))
    old = old_frame(frames[idx], w, h)
    # sheet layout
    disp_w = 900
    disp_h = int(round(h * disp_w / w))
    old_small = Image.fromarray(old).resize((disp_w, disp_h), Image.LANCZOS)
    new_small = Image.fromarray(new).resize((disp_w, disp_h), Image.LANCZOS)
    pad, lh, head = 10, 18, 30
    crop_w, crop_h = 600, 420
    if crops is None:
        # default two 1:1 detail crops: centre-left and centre-right
        cx, cy = w // 2, h // 2
        crops = [(max(0, cx - crop_w - 40), max(0, cy - crop_h // 2)),
                 (min(w - crop_w, cx + 40), min(h - crop_h, max(0, cy - crop_h // 4)))]
    n_crops = len(crops)
    W = max(2 * disp_w + 3 * pad, 2 * crop_w * n_crops + (2 * n_crops + 1) * pad)
    H = head + lh + disp_h + pad + lh + crop_h + 2 * pad
    sheet = Image.new("RGB", (W, H), (22, 22, 26))
    d = ImageDraw.Draw(sheet)
    d.text((pad, 8), f"{cfg['title']}   frame {idx} of {len(files)}   old = source scaled to {w}x{h} lanczos, new = SeedVR2 7B INT8 video (PST)", fill=(235, 235, 240))
    y = head
    d.text((pad, y), f"OLD  {sw}x{sh} -> {w}x{h} (lanczos)", fill=(200, 200, 205))
    d.text((2 * pad + disp_w, y), f"NEW  SeedVR2 7B INT8  {w}x{h}", fill=(200, 220, 255))
    y += lh
    sheet.paste(old_small, (pad, y))
    sheet.paste(new_small, (2 * pad + disp_w, y))
    y += disp_h + pad
    for ci, (x0, y0) in enumerate(crops):
        x0 = max(0, min(w - crop_w, x0)); y0 = max(0, min(h - crop_h, y0))
        oc = Image.fromarray(old[y0:y0 + crop_h, x0:x0 + crop_w])
        nc = Image.fromarray(new[y0:y0 + crop_h, x0:x0 + crop_w])
        bx = pad + ci * 2 * (crop_w + pad)
        d.text((bx, y), f"OLD 1:1 crop ({x0},{y0}) {crop_w}x{crop_h}", fill=(200, 200, 205))
        d.text((bx + crop_w + pad, y), "NEW 1:1 crop", fill=(200, 220, 255))
        y2 = y + lh
        sheet.paste(oc, (bx, y2)); sheet.paste(nc, (bx + crop_w + pad, y2))
    out_path = Path(out_path) if out_path else ROOT / "review" / f"intro_{name}_compare.png"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, optimize=True)
    return str(out_path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--clips", default="a1,a2,b1,b2")
    ap.add_argument("--skip-sheets", action="store_true")
    ap.add_argument("--metrics-out", default=str(ROOT / "review" / "metrics.json"))
    a = ap.parse_args()
    names = [c.strip() for c in a.clips.split(",") if c.strip()]
    res = {}
    if Path(a.metrics_out).exists():
        res = json.loads(Path(a.metrics_out).read_text())
    for n in names:
        cfg = CLIPS[n]
        if not (ROOT / "out" / n / "run.json").exists():
            print(f"{n}: no run.json, skipping")
            continue
        m = evaluate_clip(n, cfg)
        res[n] = {**m, **{k: v for k, v in json.loads((ROOT / "out" / n / "run.json").read_text()).items()
                          if k in ("elapsed_s", "pst_s", "peak_footprint_gb", "n_in_frames", "n_out_frames", "width")}}
        Path(a.metrics_out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.metrics_out).write_text(json.dumps(res, indent=1))
        print(n, json.dumps({k: v for k, v in m.items() if k != "temporal_consecutive_luma_MAD_pct"}, indent=1))
        print(" temporal", json.dumps({k: v for k, v in m["temporal_consecutive_luma_MAD_pct"].items() if not k.endswith("per_pair")}))
        if not a.skip_sheets:
            print(" sheet", make_sheet(n, cfg))


if __name__ == "__main__":
    main()
