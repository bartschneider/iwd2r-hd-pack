"""Normal maps per sprite animation (temporally stabilised), with a flicker
check against independent per-frame estimation.

    # optional: build the composite frames straight from the game install
    python sprite_normals.py --game ~/.local/share/iwd2r/game \
        --frames ~/hd-exp/sprite-pilot/normals_work/frames --extract-only
    python sprite_normals.py --frames ~/hd-exp/sprite-pilot/normals_work/frames \
        --model ~/hd-exp/models/normals/depth-anything-v2-small \
        --out ~/hd-exp/sprite-pilot/normals_work/out

Input layout (scratch, game-derived images stay outside the repo):
    <frames>/<action>/dir<d>/frame_NN.png   RGBA composited sprite frames
    <frames>/<action>/dir<d>/shadow_NN.png  L, 255 = palette-index shadow
                                             (optional; treated as transparent)

Estimator: Depth Anything V2 Small (HF depth-anything/Depth-Anything-V2-Small-hf,
revision 5426e4f0f36572d16453bbda7a8389317b1bef99), Apache-2.0, 99 MB.
It predicts relative inverse depth (disparity); a normal map is derived from
its image-space gradient.  Runs on Apple Silicon MPS.

For each action x direction the script computes:
  * raw:      depth -> normal independently for every frame
  * temporal: cyclic Gaussian filter (sigma frames) over the animation's normal
              maps, renormalised; this is the "normal map per animation"
The cyclic filter wraps across the cycle seam so the loop does not pop.
Also written: vector normals resized to the 1x sprite canvas (out/normals)
and shaded sprites (out/shaded) for visual review.

Metrics (per direction and pooled) are frame-to-frame changes over the shared
opaque mask, including loop-wrap pairs reported separately:
  normal_delta_deg  mean angular change of the normal vector between frames
  shade_delta_pct   mean abs change of the lighting factor (ambient 0.25 +
                    fixed key light from top-left) alone, so real sprite motion
                    does not mask flicker, in 0..100 scale
  shaded_sprite_delta_pct  same on albedo * lighting factor (lit sprite)
  source_delta_pct  mean abs change of unlit sprite luminance (context)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
from datetime import datetime, timezone

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

MODEL_ID = "depth-anything/Depth-Anything-V2-Small-hf"
MODEL_REV = "5426e4f0f36572d16453bbda7a8389317b1bef99"
MODEL_LICENCE = "Apache-2.0"
LIGHT = np.array([-0.45, -0.55, 0.70], dtype=np.float32)
LIGHT /= np.linalg.norm(LIGHT)


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def list_frames(dirpath: str):
    frames = sorted(f for f in os.listdir(dirpath)
                    if f.startswith("frame_") and f.endswith(".png"))
    out = []
    for i, fn in enumerate(frames):
        idx = int(fn[len("frame_"):-4])
        if idx != i:
            raise ValueError(f"{dirpath}: frame gap at {fn}")
        sp = os.path.join(dirpath, f"shadow_{idx:02d}.png")
        shadow = None
        if os.path.exists(sp):
            shadow = np.asarray(Image.open(sp).convert("L")) > 127
        out.append((os.path.join(dirpath, fn), sp if shadow is not None else None))
    return out


def fill_nearest(rgb: np.ndarray, valid: np.ndarray) -> np.ndarray:
    """Replace invalid (transparent/shadow) pixels by the nearest valid colour."""
    if valid.all() or not valid.any():
        return rgb.copy()
    idx = ndi.distance_transform_edt(~valid, return_distances=False,
                                     return_indices=True)
    out = rgb.copy()
    out[~valid] = rgb[idx[0][~valid], idx[1][~valid]]
    return out


def normal_from_disparity(dn: np.ndarray, slope: float, blur: float = 1.5):
    """Image-space normal from inverse depth (higher = closer). x right, y down, z out."""
    d = ndi.gaussian_filter(dn.astype(np.float32), blur)
    gy, gx = np.gradient(d)
    n = np.stack([-slope * gx, -slope * gy, np.ones_like(d)], axis=-1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    return n.astype(np.float32)


def cyclic_gaussian_smoother(n_frames: int, sigma: float):
    if sigma <= 0:
        return None
    r = max(1, int(math.ceil(3.0 * sigma)))
    offs = np.arange(-r, r + 1)
    w = np.exp(-0.5 * (offs / sigma) ** 2)
    w /= w.sum()
    idx = [[(i + int(o)) % n_frames for o in offs] for i in range(n_frames)]
    return idx, w.astype(np.float32)


def temporal_smooth_normals(normals: list[np.ndarray], sigma: float):
    n = len(normals)
    idx, w = cyclic_gaussian_smoother(n, sigma)
    out = []
    for i in range(n):
        acc = np.zeros_like(normals[i])
        for j, wj in zip(idx[i], w):
            acc += wj * normals[j]
        acc /= np.linalg.norm(acc, axis=-1, keepdims=True) + 1e-9
        out.append(acc.astype(np.float32))
    return out


def temporal_smooth_depth(depths: list[np.ndarray], sigma: float):
    n = len(depths)
    idx, w = cyclic_gaussian_smoother(n, sigma)
    out = []
    for i in range(n):
        acc = np.zeros_like(depths[i], dtype=np.float32)
        for j, wj in zip(idx[i], w):
            acc += wj * depths[j]
        out.append(acc)
    return out


def angular_delta_deg(a: np.ndarray, b: np.ndarray, mask: np.ndarray):
    if not mask.any():
        return None
    dot = np.clip(np.sum(a[mask] * b[mask], axis=-1), -1.0, 1.0)
    return float(np.degrees(np.arccos(dot)).mean())


def mean_abs_delta(a: np.ndarray, b: np.ndarray, mask: np.ndarray):
    if not mask.any():
        return None
    return float(np.abs(a[mask] - b[mask]).mean() * 100.0)


def smooth_normals_to_canvas(normals: list[np.ndarray], sizes, mask, out_size):
    """Resize model-res normal maps to the 1x sprite canvas, renormalise, mask."""
    H, W = out_size
    out = []
    for n, (h, w) in zip(normals, sizes):
        if (h, w) != (H, W):
            comps = []
            for c in range(3):
                im = Image.fromarray(n[..., c], mode="F").resize((W, H), Image.BILINEAR)
                comps.append(np.asarray(im, dtype=np.float32))
            n1 = np.stack(comps, -1)
        else:
            n1 = n.copy()
        n1 /= np.linalg.norm(n1, axis=-1, keepdims=True) + 1e-9
        out.append(n1)
    return out


def save_normal_png(n: np.ndarray, mask: np.ndarray, path: str):
    u = np.clip(np.round((n * 0.5 + 0.5) * 255.0), 0, 255).astype(np.uint8)
    a = (mask.astype(np.uint8) * 255)
    rgba = np.concatenate([u, a[..., None]], axis=-1)
    Image.fromarray(rgba, "RGBA").save(path)


# ---------------------------------------------------------------------------
# Optional frame extraction from a local IWD2 install (read-only game data)
# ---------------------------------------------------------------------------
DIR_COMPASS = ["S", "SSW", "SW", "SWW", "W", "NWW", "NW", "NNW", "N"]
SEQUENCES = {
    "walk": {"body": "CDMB1G11.BAM", "weapon": "WQLAXG1.BAM", "seq": "CGAMESPRITE_SEQ_WALK"},
    "attack_slash": {"body": "CDMB1A1.BAM", "weapon": "WQLAXA1.BAM",
                     "seq": "CGAMESPRITE_SEQ_ATTACK_SLASH (slash variant)"},
}


def _load_bam(game, name):
    from ie.bam import parse_bam, decode_bamc

    res = game.load(name)
    raw = res.data
    bam = parse_bam(decode_bamc(raw) if raw[:8] == b"BAMCV1  " else raw)
    pal = []
    for i in range(256):
        b, g, r, _ = bam.palette[4 * i:4 * i + 4]
        pal.append((r, g, b, 0 if i == bam.transparent_index else 255))
    return bam, pal, hashlib.sha256(raw).hexdigest()


def _rgba_indices(bam, entry, pal):
    from ie.bam import bam_to_rgba

    rgba = bam_to_rgba(bam, entry, pal)
    f = bam.frames[entry]
    idx = np.frombuffer(bam.indices[entry], dtype=np.uint8).reshape(f.height, f.width)
    return rgba, idx


def extract_composites(game_dir: str, frames_dir: str):
    """Composite body+weapon frames for walk + attack_slash, 9 BAM directions.

    Character formula (CGameAnimationTypeCharacter): both G1 walk and A1 slash
    use m_currentBamSequence=0, so cycles 0..8 are the 9 unique directions
    S..N; the engine mirrors horizontally for the other 7 facings.
    """
    pipeline_dir = os.path.dirname(os.path.abspath(__file__))
    if pipeline_dir not in sys.path:
        sys.path.insert(0, pipeline_dir)
    from ie.key import GameData

    game = GameData(game_dir)
    os.makedirs(frames_dir, exist_ok=True)
    meta = {"source_game": game_dir, "sequences": {}}
    for action, seq in SEQUENCES.items():
        body, bpal, bsha = _load_bam(game, seq["body"])
        weapon, wpal, wsha = _load_bam(game, seq["weapon"])
        meta["sequences"][action] = {
            "body": seq["body"], "body_sha256": bsha,
            "weapon": seq["weapon"], "weapon_sha256": wsha,
            "game_sequence": seq["seq"], "directions": {},
        }
        for d in range(9):
            bframes = body.cycle_frames(d)
            wframes = weapon.cycle_frames(d)
            if len(bframes) != len(wframes):
                raise ValueError(f"{action} dir {d}: body/weapon frame count mismatch")
            n = len(bframes)
            left = top = 10**9
            right = bottom = -10**9
            for bam, frames in ((body, bframes), (weapon, wframes)):
                for e in frames:
                    if e is None:
                        continue
                    f = bam.frames[e]
                    left = min(left, -f.center_x)
                    top = min(top, -f.center_y)
                    right = max(right, f.width - f.center_x)
                    bottom = max(bottom, f.height - f.center_y)
            W, H = right - left, bottom - top
            ox, oy = -left, -top
            outdir = os.path.join(frames_dir, action, f"dir{d}")
            os.makedirs(outdir, exist_ok=True)
            frames_meta = []
            for k in range(n):
                be, we = bframes[k], wframes[k]
                canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                shadow = np.zeros((H, W), dtype=np.uint8)
                if be is not None:
                    bimg, bidx = _rgba_indices(body, be, bpal)
                    bf = body.frames[be]
                    pos = (ox - bf.center_x, oy - bf.center_y)
                    canvas.alpha_composite(Image.fromarray(bimg, "RGBA"), dest=pos)
                    y0, x0 = pos[1], pos[0]
                    sm = (bidx == 1) & (bimg[..., 3] > 0)
                    shadow[y0:y0 + bf.height, x0:x0 + bf.width] |= sm.astype(np.uint8) * 255
                if we is not None:
                    aimg, aidx = _rgba_indices(weapon, we, wpal)
                    af = weapon.frames[we]
                    apos = (ox - af.center_x, oy - af.center_y)
                    canvas.alpha_composite(Image.fromarray(aimg, "RGBA"), dest=apos)
                    y0, x0 = apos[1], apos[0]
                    sm = (aidx == 1) & (aimg[..., 3] > 0)
                    target = shadow[y0:y0 + af.height, x0:x0 + af.width]
                    target[sm] = 0
                canvas.save(os.path.join(outdir, f"frame_{k:02d}.png"))
                Image.fromarray(shadow, "L").save(os.path.join(outdir, f"shadow_{k:02d}.png"))
                frames_meta.append({"frame": k, "body_entry": be, "weapon_entry": we})
            meta["sequences"][action]["directions"][str(d)] = {
                "compass": DIR_COMPASS[d], "cycle": d, "frame_count": n,
                "width": W, "height": H, "origin_x": ox, "origin_y": oy,
                "frames": frames_meta,
            }
    with open(os.path.join(frames_dir, "..", "frames_meta.json"), "w") as f:
        json.dump(meta, f, indent=1)
    return meta


def run(args):
    import torch
    from transformers import AutoImageProcessor, AutoModelForDepthEstimation

    torch.manual_seed(0)
    device = args.device
    if device == "mps" and not torch.backends.mps.is_available():
        raise SystemExit("MPS not available")
    proc = AutoImageProcessor.from_pretrained(args.model)
    model = AutoModelForDepthEstimation.from_pretrained(args.model).to(device).eval()
    weight = os.path.join(args.model, "model.safetensors")
    model_sha = sha256_file(weight) if os.path.exists(weight) else None

    actions = sorted(a for a in os.listdir(args.frames)
                     if os.path.isdir(os.path.join(args.frames, a)))
    report = {
        "schema_version": 1,
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "model": {"id": MODEL_ID, "revision": MODEL_REV, "licence": MODEL_LICENCE,
                  "weights": "model.safetensors", "sha256": model_sha,
                  "params_m": 24.8, "device": device},
        "settings": {"slope_scale": args.slope, "depth_blur_px": args.blur,
                     "temporal_sigma_frames": args.sigma,
                     "temporal_variant": args.variant,
                     "light_dir_image_xyz": [round(float(x), 4) for x in LIGHT],
                     "ambient": 0.25,
                     "normal_convention": "x right, y down, z toward viewer; image res"},
        "actions": {},
    }

    os.makedirs(os.path.join(args.out, "normals"), exist_ok=True)
    os.makedirs(os.path.join(args.out, "shaded"), exist_ok=True)

    for action in actions:
        adir = os.path.join(args.frames, action)
        dirs = sorted((d for d in os.listdir(adir)
                       if os.path.isdir(os.path.join(adir, d))),
                      key=lambda s: int(s.replace("dir", "")) if s.startswith("dir") else s)
        act_rep = {"directions": {}, "pooled": {}}
        pooled = {"raw": [], "temporal": [], "raw_shade": [], "temporal_shade": [],
                  "raw_shaded": [], "temporal_shaded": [],
                  "raw_wrap": [], "temporal_wrap": [], "raw_shade_wrap": [],
                  "temporal_shade_wrap": [], "raw_shaded_wrap": [],
                  "temporal_shaded_wrap": [], "source": []}
        dir_reports = {}
        for d in dirs:
            ddir = os.path.join(adir, d)
            frame_paths = list_frames(ddir)
            n = len(frame_paths)
            imgs, alphas, shadows = [], [], []
            for fp, sp in frame_paths:
                arr = np.asarray(Image.open(fp).convert("RGBA"))
                imgs.append(arr)
                alpha = arr[..., 3] > 0
                if sp is not None:
                    alpha = alpha & ~(np.asarray(Image.open(sp).convert("L")) > 127)
                alphas.append(alpha)
                shadows.append(None if sp is None else sp)
            H, W = imgs[0].shape[:2]
            depths, normals_raw, normals_temporal = [], [], []
            sizes = []
            for k in range(n):
                rgb = imgs[k][..., :3]
                valid = alphas[k]
                filled = fill_nearest(rgb, valid)
                pil = Image.fromarray(filled, "RGB")
                inp = proc(images=pil, return_tensors="pt")
                inp = {kk: vv.to(device) for kk, vv in inp.items()}
                with torch.no_grad():
                    pred = model(**inp).predicted_depth[0].detach().cpu().numpy().astype(np.float32)
                h, w = pred.shape
                sizes.append((h, w))
                # mask at model resolution (nearest)
                m = np.asarray(Image.fromarray((valid * 255).astype(np.uint8), "L").resize((w, h), Image.NEAREST)) > 127
                if not m.any():
                    m = np.asarray(Image.fromarray((valid * 255).astype(np.uint8), "L").resize((w, h), Image.NEAREST)) > 0
                # robust per-frame normalisation of disparity over the sprite
                p_lo, p_hi = np.percentile(pred[m], [2, 98])
                rng = max(float(p_hi - p_lo), 1e-6)
                dn = (pred - p_lo) / rng
                depths.append(dn.astype(np.float32))
                nr = normal_from_disparity(dn, args.slope, args.blur)
                nr = np.where(m[..., None], nr, 0.0)
                normals_raw.append(nr.astype(np.float32))
            # stabilised estimate
            if args.variant == "normal":
                normals_temporal = temporal_smooth_normals(normals_raw, args.sigma)
                # keep mask zero outside
                for k in range(n):
                    m = np.linalg.norm(normals_raw[k], axis=-1) > 0
                    normals_temporal[k] = np.where(m[..., None], normals_temporal[k], 0.0)
            else:  # smooth disparity then derive normal
                sd = temporal_smooth_depth(depths, args.sigma)
                normals_temporal = []
                for k in range(n):
                    m = np.linalg.norm(normals_raw[k], axis=-1) > 0
                    nt = normal_from_disparity(sd[k], args.slope, args.blur)
                    normals_temporal.append(np.where(m[..., None], nt, 0.0).astype(np.float32))

            # masks at model resolution
            masks = []
            for k in range(n):
                h, w = sizes[k]
                mk = np.linalg.norm(normals_raw[k], axis=-1) > 0
                masks.append(mk)
            # luminance at model resolution for shading (source RGB, nearest-upscaled)
            lum = []
            for k in range(n):
                h, w = sizes[k]
                g = imgs[k][..., :3].astype(np.float32) @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
                # normalise by max 255 -> 0..1
                g = g / 255.0
                gim = np.asarray(Image.fromarray(g, mode="F").resize((w, h), Image.BILINEAR), dtype=np.float32)
                lum.append(gim)

            def shade(normals, k):
                # lighting factor only (isolates lighting flicker from real pixel motion)
                ndotl = np.clip(np.sum(normals[k] * LIGHT, axis=-1), 0.0, 1.0)
                return (0.25 + 0.75 * ndotl).astype(np.float32)

            shade_raw = [shade(normals_raw, k) for k in range(n)]
            shade_temp = [shade(normals_temporal, k) for k in range(n)]
            shaded_raw = [lum[k] * shade_raw[k] for k in range(n)]
            shaded_temp = [lum[k] * shade_temp[k] for k in range(n)]

            # metrics: consecutive pairs + wrap
            def pair_stats(norm_list, shade_list, shaded_list):
                conn, wrap = [], []
                for k in range(n - 1):
                    mask = masks[k] & masks[k + 1]
                    conn.append((angular_delta_deg(norm_list[k], norm_list[k + 1], mask),
                                 mean_abs_delta(shade_list[k], shade_list[k + 1], mask),
                                 mean_abs_delta(shaded_list[k], shaded_list[k + 1], mask)))
                mask = masks[n - 1] & masks[0]
                wrap.append((angular_delta_deg(norm_list[n - 1], norm_list[0], mask),
                             mean_abs_delta(shade_list[n - 1], shade_list[0], mask),
                             mean_abs_delta(shaded_list[n - 1], shaded_list[0], mask)))
                return conn, wrap

            raw_conn, raw_wrap = pair_stats(normals_raw, shade_raw, shaded_raw)
            temp_conn, temp_wrap = pair_stats(normals_temporal, shade_temp, shaded_temp)
            # source luminance delta (context)
            src_conn = []
            for k in range(n - 1):
                mask = masks[k] & masks[k + 1]
                src_conn.append(mean_abs_delta(lum[k], lum[k + 1], mask))
            # deviation of temporal from raw
            dev = []
            for k in range(n):
                dev.append(angular_delta_deg(normals_raw[k], normals_temporal[k], masks[k]))

            def mean_or_none(vals):
                vals = [v for v in vals if v is not None]
                return round(float(np.mean(vals)), 3) if vals else None

            def max_or_none(vals):
                vals = [v for v in vals if v is not None]
                return round(float(np.max(vals)), 3) if vals else None

            def summarize(conn, wrap):
                ang = [c[0] for c in conn]
                sh = [c[1] for c in conn]
                shd = [c[2] for c in conn]
                return {
                    "normal_delta_deg_mean": mean_or_none(ang),
                    "normal_delta_deg_max": max_or_none(ang),
                    "shade_delta_pct_mean": mean_or_none(sh),
                    "shade_delta_pct_max": max_or_none(sh),
                    "shaded_sprite_delta_pct_mean": mean_or_none(shd),
                    "shaded_sprite_delta_pct_max": max_or_none(shd),
                    "wrap_normal_delta_deg": round(float(wrap[0][0]), 3) if wrap[0][0] is not None else None,
                    "wrap_shade_delta_pct": round(float(wrap[0][1]), 3) if wrap[0][1] is not None else None,
                    "wrap_shaded_sprite_delta_pct": round(float(wrap[0][2]), 3) if wrap[0][2] is not None else None,
                }

            rsum = summarize(raw_conn, raw_wrap)
            tsum = summarize(temp_conn, temp_wrap)
            red_n = (1 - tsum["normal_delta_deg_mean"] / rsum["normal_delta_deg_mean"]) * 100 if rsum["normal_delta_deg_mean"] else None
            red_s = (1 - tsum["shade_delta_pct_mean"] / rsum["shade_delta_pct_mean"]) * 100 if rsum["shade_delta_pct_mean"] else None
            drep = {
                "frame_count": n, "canvas": [W, H], "model_res": list(sizes[0]),
                "raw": rsum, "temporal": tsum,
                "reduction_normal_pct": round(red_n, 1) if red_n is not None else None,
                "reduction_shade_pct": round(red_s, 1) if red_s is not None else None,
                "temporal_vs_raw_deviation_deg_mean": mean_or_none(dev),
                "source_lum_delta_pct_mean": mean_or_none(src_conn),
                "per_pair_raw_normal_deg": [round(float(x[0]), 2) if x[0] is not None else None for x in raw_conn],
                "per_pair_temporal_normal_deg": [round(float(x[0]), 2) if x[0] is not None else None for x in temp_conn],
            }
            dir_reports[d] = drep
            pooled["raw"].append(rsum["normal_delta_deg_mean"])
            pooled["temporal"].append(tsum["normal_delta_deg_mean"])
            pooled["raw_shade"].append(rsum["shade_delta_pct_mean"])
            pooled["temporal_shade"].append(tsum["shade_delta_pct_mean"])
            pooled["raw_wrap"].append(rsum["wrap_normal_delta_deg"])
            pooled["temporal_wrap"].append(tsum["wrap_normal_delta_deg"])
            pooled["raw_shaded"].append(rsum["shaded_sprite_delta_pct_mean"])
            pooled["temporal_shaded"].append(tsum["shaded_sprite_delta_pct_mean"])
            pooled["raw_shade_wrap"].append(rsum["wrap_shade_delta_pct"])
            pooled["temporal_shade_wrap"].append(tsum["wrap_shade_delta_pct"])
            pooled["raw_shaded_wrap"].append(rsum["wrap_shaded_sprite_delta_pct"])
            pooled["temporal_shaded_wrap"].append(tsum["wrap_shaded_sprite_delta_pct"])
            pooled["source"].append(drep["source_lum_delta_pct_mean"])

            # save outputs for review: 1x canvas normals + shaded sprites
            nm_raw_1x = smooth_normals_to_canvas(normals_raw, sizes, masks, (H, W))
            nm_tmp_1x = smooth_normals_to_canvas(normals_temporal, sizes, masks, (H, W))
            outd = os.path.join(args.out, "normals", action, d)
            outs = os.path.join(args.out, "shaded", action, d)
            os.makedirs(outd, exist_ok=True)
            os.makedirs(outs, exist_ok=True)
            for k in range(n):
                m1 = np.asarray(Image.fromarray((alphas[k] * 255).astype(np.uint8), "L").resize((W, H), Image.NEAREST)) > 127
                save_normal_png(nm_raw_1x[k], m1, os.path.join(outd, f"raw_{k:02d}.png"))
                save_normal_png(nm_tmp_1x[k], m1, os.path.join(outd, f"temporal_{k:02d}.png"))
                # shaded 1x: nearest shade from model res
                h, w = sizes[k]
                def shade_1x(nl):
                    nd = np.clip(np.sum(nl * LIGHT, axis=-1), 0.0, 1.0)
                    s = lum[k] * (0.25 + 0.75 * nd)
                    return np.asarray(Image.fromarray(s, mode="F").resize((W, H), Image.BILINEAR), dtype=np.float32)
                for tag, nl in (("raw", normals_raw[k]), ("temporal", normals_temporal[k])):
                    nd = np.clip(np.sum(nl * LIGHT, axis=-1), 0.0, 1.0)
                    s = lum[k] * (0.25 + 0.75 * nd)
                    s1 = np.asarray(Image.fromarray(s, mode="F").resize((W, H), Image.BILINEAR), dtype=np.float32)
                    s1 = np.where(m1, np.clip(s1, 0, 1), 0)
                    rgb = np.repeat((s1 * 255).astype(np.uint8)[..., None], 3, axis=-1)
                    rgba = np.concatenate([rgb, (m1 * 255).astype(np.uint8)[..., None]], axis=-1)
                    Image.fromarray(rgba, "RGBA").save(os.path.join(outs, f"{tag}_{k:02d}.png"))

        act_rep["directions"] = dir_reports

        def pooled_mean(key):
            vals = [v for v in pooled[key] if v is not None]
            return round(float(np.mean(vals)), 3) if vals else None

        def pooled_max(key):
            vals = [v for v in pooled[key] if v is not None]
            return round(float(np.max(vals)), 3) if vals else None

        act_rep["pooled"] = {
            "raw_normal_delta_deg_mean": pooled_mean("raw"),
            "raw_normal_delta_deg_max": pooled_max("raw"),
            "temporal_normal_delta_deg_mean": pooled_mean("temporal"),
            "temporal_normal_delta_deg_max": pooled_max("temporal"),
            "raw_shade_delta_pct_mean": pooled_mean("raw_shade"),
            "raw_shade_delta_pct_max": pooled_max("raw_shade"),
            "temporal_shade_delta_pct_mean": pooled_mean("temporal_shade"),
            "temporal_shade_delta_pct_max": pooled_max("temporal_shade"),
            "raw_shaded_sprite_delta_pct_mean": pooled_mean("raw_shaded"),
            "raw_shaded_sprite_delta_pct_max": pooled_max("raw_shaded"),
            "temporal_shaded_sprite_delta_pct_mean": pooled_mean("temporal_shaded"),
            "temporal_shaded_sprite_delta_pct_max": pooled_max("temporal_shaded"),
            "raw_wrap_normal_delta_deg_mean": pooled_mean("raw_wrap"),
            "temporal_wrap_normal_delta_deg_mean": pooled_mean("temporal_wrap"),
            "raw_wrap_shade_delta_pct_mean": pooled_mean("raw_shade_wrap"),
            "raw_wrap_shaded_sprite_delta_pct_mean": pooled_mean("raw_shaded_wrap"),
            "temporal_wrap_shaded_sprite_delta_pct_mean": pooled_mean("temporal_shaded_wrap"),
            "temporal_wrap_shade_delta_pct_mean": pooled_mean("temporal_shade_wrap"),
            "source_lum_delta_pct_mean": pooled_mean("source"),
        }
        pr = act_rep["pooled"]
        if pr["raw_normal_delta_deg_mean"]:
            pr["reduction_normal_pct"] = round((1 - pr["temporal_normal_delta_deg_mean"] / pr["raw_normal_delta_deg_mean"]) * 100, 1)
        if pr["raw_shade_delta_pct_mean"]:
            pr["reduction_shade_pct"] = round((1 - pr["temporal_shade_delta_pct_mean"] / pr["raw_shade_delta_pct_mean"]) * 100, 1)
        report["actions"][action] = act_rep
        print(action, json.dumps(pr))

    outjson = args.metrics or os.path.join(args.out, "..", "metrics.json")
    os.makedirs(os.path.dirname(os.path.abspath(outjson)), exist_ok=True)
    with open(outjson, "w") as f:
        json.dump(report, f, indent=1)
    print("wrote", outjson)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--frames", default=os.path.expanduser("~/hd-exp/sprite-pilot/normals_work/frames"))
    ap.add_argument("--model", default=os.path.expanduser("~/hd-exp/models/normals/depth-anything-v2-small"))
    ap.add_argument("--out", default=os.path.expanduser("~/hd-exp/sprite-pilot/normals_work/out"))
    ap.add_argument("--metrics", default=None)
    ap.add_argument("--device", default="mps")
    ap.add_argument("--sigma", type=float, default=1.0)
    ap.add_argument("--slope", type=float, default=16.0)
    ap.add_argument("--blur", type=float, default=1.5)
    ap.add_argument("--variant", choices=["normal", "depth"], default="normal")
    ap.add_argument("--game", default=None,
                    help="optional IWD2 install; extract walk+attack composites to --frames")
    ap.add_argument("--extract-only", action="store_true",
                    help="only extract composites (with --game), do not run the estimator")
    args = ap.parse_args()
    if args.game:
        meta = extract_composites(args.game, args.frames)
        print("extracted composites:", args.frames,
              {a: len(v["directions"]) for a, v in meta["sequences"].items()})
        if args.extract_only:
            return
    run(args)


if __name__ == "__main__":
    main()
