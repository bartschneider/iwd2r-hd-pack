"""Evaluate arms 1-2: downscale metrics, alpha coverage, temporal + seam
diagnostics, review contact sheets.

    python evaluate.py --samples ~/hd-exp/samples --out ~/hd-exp/out

Outputs under <out>/:
  metrics.csv, metrics.json   per-frame MAE/SSIM/alpha metrics (x4 -> 1x BOX)
  temporal.json               loop-wrap / frame-to-frame flicker diagnostics
  seam.json                   tile-grid, model-tile-join, per-tile diagnostics
  summary.json, summary.md    aggregate tables + outliers
  sheets/*.png                contact sheets at identical logical size
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time

import numpy as np
from PIL import Image, ImageDraw

import controls

ARMS = ["nearest", "xbrz", "scale2x", "real-esrgan"]
ARMS_X2 = [("source_nearest2", None), ("nearest", "nearest"), ("xbrz", "xbrz"),
           ("scale2x", "scale2x"), ("realesrgan_x2", "real-esrgan")]


def load_rgba(path: str) -> np.ndarray:
    return np.array(Image.open(path).convert("RGBA"))


def load_rgb(path: str) -> np.ndarray:
    return np.array(Image.open(path).convert("RGB"))


def arm_frame_path(out: str, arm: str, bundle: str, name: str, scale: str = "masters") -> str:
    return os.path.join(out, scale, arm, bundle, name + ".png")


def build_frame_table(samples: str, meta: dict) -> list[dict]:
    """Canonical list of (bundle, name, entry, source_png, shadow_active)."""
    rows = []
    b = meta["bundles"]
    for fr in b["ui"]["frames"]:
        rows.append({"bundle": "ui", "name": f"frame_{fr['entry']:03d}",
                     "entry": fr["entry"], "src": os.path.join(samples, fr["png"]),
                     "shadow_active": False, "width": fr["width"], "height": fr["height"],
                     "center_x": fr["center_x"], "center_y": fr["center_y"]})
    rows.append({"bundle": "portrait", "name": "HMF_L", "entry": None,
                 "src": os.path.join(samples, b["portrait"]["png"]), "shadow_active": False,
                 "width": b["portrait"]["width"], "height": b["portrait"]["height"],
                 "center_x": 0, "center_y": 0})
    for key, bundle_name in (("character", "character_body"), ("equipment", "character_axe")):
        for fr in b[key]["frames"]:
            if "png" in fr:
                rows.append({"bundle": bundle_name, "name": f"frame_{fr['entry']:03d}",
                             "entry": fr["entry"], "src": os.path.join(samples, fr["png"]),
                             "shadow_active": b[key]["shadow"]["active_here"],
                             "width": fr["width"], "height": fr["height"],
                             "center_x": fr["center_x"], "center_y": fr["center_y"]})
    for key in ("spell", "area_animation"):
        for fr in b[key]["frames"]:
            if "png" in fr:
                rows.append({"bundle": key, "name": f"frame_{fr['entry']:03d}",
                             "entry": fr["entry"], "src": os.path.join(samples, fr["png"]),
                             "shadow_active": False,
                             "width": fr["width"], "height": fr["height"],
                             "center_x": fr["center_x"], "center_y": fr["center_y"]})
    rows.append({"bundle": "area_crop", "name": "area_crop", "entry": None,
                 "src": os.path.join(samples, b["area"]["crop_png"]), "shadow_active": False,
                 "width": b["area"]["crop_rect"][2], "height": b["area"]["crop_rect"][3],
                 "center_x": 0, "center_y": 0})
    return rows


def ssim_metric(a: np.ndarray, b: np.ndarray) -> float | None:
    from skimage.metrics import structural_similarity
    h, w = a.shape[:2]
    win = min(7, h, w)
    if win % 2 == 0:
        win -= 1
    if win < 3:
        return None
    return float(structural_similarity(a, b, channel_axis=2, data_range=255, win_size=win))


def compute_metrics(samples: str, out: str, meta: dict, rows: list[dict]):
    records = []
    for row in rows:
        src = load_rgba(row["src"])
        src_flat = controls.flatten_on(src, (128, 128, 128)).astype(np.float64)
        a_src = src[..., 3].astype(np.float64) / 255.0
        cov_src = float(a_src.mean())
        for arm in ARMS:
            p = arm_frame_path(out, arm, row["bundle"], row["name"])
            if not os.path.exists(p):
                continue
            master = load_rgba(p)
            down = controls.box_downsample(master, 4)
            if down.shape[:2] != src.shape[:2]:
                # e.g. odd sizes should still match: masters are exactly 4x
                raise RuntimeError(f"{arm} {row['name']}: {down.shape} vs {src.shape}")
            out_flat = controls.flatten_on(down, (128, 128, 128)).astype(np.float64)
            mae = float(np.abs(src_flat - out_flat).mean())
            ssim = ssim_metric(src_flat.astype(np.uint8), out_flat.astype(np.uint8))
            a_out = down[..., 3].astype(np.float64) / 255.0
            cov_out = float(a_out.mean())
            alpha_mae = float(np.abs(a_src - a_out).mean())
            m_s = a_src > 0.5
            m_o = a_out > 0.5
            inter = int((m_s & m_o).sum())
            union = int((m_s | m_o).sum())
            alpha_iou = (inter / union) if union else 1.0
            both = (a_src >= 0.5) & (a_out >= 0.5)
            if both.any():
                opaque_mae = float(np.abs(src[..., :3].astype(np.float64) - down[..., :3].astype(np.float64))[both].mean())
            else:
                opaque_mae = None
            rec = {
                "bundle": row["bundle"], "arm": arm, "name": row["name"],
                "entry": row["entry"], "width": row["width"], "height": row["height"],
                "mae_grey_composite": round(mae, 4),
                "ssim_grey_composite": None if ssim is None else round(ssim, 5),
                "opaque_rgb_mae": None if opaque_mae is None else round(opaque_mae, 4),
                "alpha_coverage_src": round(cov_src, 5),
                "alpha_coverage_out": round(cov_out, 5),
                "alpha_coverage_delta": round(cov_out - cov_src, 5),
                "alpha_mae": round(alpha_mae, 5),
                "alpha_iou": round(alpha_iou, 5),
            }
            records.append(rec)
    return records


def summarize(records: list[dict]) -> dict:
    summary = {}
    bundles = sorted({r["bundle"] for r in records})
    for b in bundles:
        summary[b] = {}
        for arm in ARMS:
            rs = [r for r in records if r["bundle"] == b and r["arm"] == arm]
            if not rs:
                continue
            maes = np.array([r["mae_grey_composite"] for r in rs])
            ssims = np.array([r["ssim_grey_composite"] for r in rs if r["ssim_grey_composite"] is not None])
            adeltas = np.array([r["alpha_coverage_delta"] for r in rs])
            aiou = np.array([r["alpha_iou"] for r in rs])
            op = np.array([r["opaque_rgb_mae"] for r in rs if r["opaque_rgb_mae"] is not None])
            summary[b][arm] = {
                "n": len(rs),
                "mae_mean": round(float(maes.mean()), 4),
                "mae_median": round(float(np.median(maes)), 4),
                "mae_max": round(float(maes.max()), 4),
                "ssim_mean": None if ssims.size == 0 else round(float(ssims.mean()), 5),
                "ssim_min": None if ssims.size == 0 else round(float(ssims.min()), 5),
                "alpha_coverage_delta_abs_mean": round(float(np.abs(adeltas).mean()), 5),
                "alpha_coverage_delta_max_abs": round(float(np.abs(adeltas).max()), 5),
                "alpha_iou_mean": round(float(aiou.mean()), 5),
                "opaque_rgb_mae_mean": None if op.size == 0 else round(float(op.mean()), 4),
                "worst_mae": [
                    {"name": r["name"], "mae": r["mae_grey_composite"],
                     "ssim": r["ssim_grey_composite"]}
                    for r in sorted(rs, key=lambda x: -x["mae_grey_composite"])[:5]
                ],
                "worst_ssim": [
                    {"name": r["name"], "mae": r["mae_grey_composite"],
                     "ssim": r["ssim_grey_composite"]}
                    for r in sorted([r for r in rs if r["ssim_grey_composite"] is not None],
                                    key=lambda x: x["ssim_grey_composite"])[:5]
                ],
            }
    return summary


def get_1x_pair(samples: str, out: str, row: dict, arm: str):
    src = load_rgba(row["src"])
    master = load_rgba(arm_frame_path(out, arm, row["bundle"], row["name"]))
    down = controls.box_downsample(master, 4)
    return src, down


def temporal_diagnostics(samples: str, out: str, meta: dict, rows: list[dict]) -> dict:
    by = {(r["bundle"], r["name"]): r for r in rows}
    cycles = {
        "ui_c0": ("ui", [f"frame_{e:03d}" for e in meta["bundles"]["ui"]["cycles"][0]]),
        "ui_c1": ("ui", [f"frame_{e:03d}" for e in meta["bundles"]["ui"]["cycles"][1]]),
        "ui_c2": ("ui", [f"frame_{e:03d}" for e in meta["bundles"]["ui"]["cycles"][2]]),
        "character_body_c0": ("character_body", [f"frame_{e:03d}" for e in meta["bundles"]["character"]["cycles"][0]]),
        "character_axe_c0": ("character_axe", [f"frame_{e:03d}" for e in meta["bundles"]["equipment"]["cycles"][0]]),
        "spell_c0": ("spell", [f"frame_{e:03d}" for e in meta["bundles"]["spell"]["cycles"][0] if e is not None]),
        "area_animation_c0": ("area_animation", [f"frame_{e:03d}" for e in meta["bundles"]["area_animation"]["cycles"][0] if e is not None]),
    }
    results = {}
    for bundle_key, (bundle, names) in cycles.items():
        results[bundle_key] = {}
        # Fixed cycle canvas around the shared anchor (frames vary in size/centre).
        uniq_rows = [by[(bundle, n)] for n in set(names)]
        left = min(-r["center_x"] for r in uniq_rows)
        top = min(-r["center_y"] for r in uniq_rows)
        right = max(r["width"] - r["center_x"] for r in uniq_rows)
        bottom = max(r["height"] - r["center_y"] for r in uniq_rows)
        W, H = right - left, bottom - top
        ox, oy = -left, -top

        def to_canvas(rgba: np.ndarray, row: dict) -> np.ndarray:
            canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            canvas.alpha_composite(Image.fromarray(rgba, "RGBA"),
                                   dest=(ox - row["center_x"], oy - row["center_y"]))
            return np.array(canvas)

        for arm in ARMS:
            cache = {}
            for n in set(names):
                row = by[(bundle, n)]
                src, down = get_1x_pair(samples, out, row, arm)
                sc = to_canvas(src, row)
                oc = to_canvas(down, row)
                cache[n] = (controls.flatten_on(sc, (128, 128, 128)).astype(np.float64),
                            controls.flatten_on(oc, (128, 128, 128)).astype(np.float64),
                            sc[..., 3] >= 250)
            n = len(names)
            pairs = [(i, (i + 1) % n) for i in range(n)]
            src_deltas, arm_deltas = [], []
            static_total = 0
            static_changed = 0
            static_abs_sum = 0.0
            wrap = None
            for i, j in pairs:
                a_n, b_n = names[i], names[j]
                s_a, o_a, m_a = cache[a_n]
                s_b, o_b, m_b = cache[b_n]
                d_src = np.abs(s_a - s_b)
                d_arm = np.abs(o_a - o_b)
                src_deltas.append(float(d_src.mean()))
                arm_deltas.append(float(d_arm.mean()))
                if i == n - 1:
                    wrap = {"src": round(float(d_src.mean()), 4), "arm": round(float(d_arm.mean()), 4)}
                static = (d_src.max(axis=-1) == 0) & m_a & m_b
                cnt = int(static.sum())
                if cnt:
                    static_total += cnt
                    changed = static & (d_arm.max(axis=-1) > 8)
                    static_changed += int(changed.sum())
                    static_abs_sum += float(d_arm[static].mean()) * cnt
            results[bundle_key][arm] = {
                "pairs": len(pairs),
                "src_mean_frame_delta": round(float(np.mean(src_deltas)), 4),
                "arm_mean_frame_delta": round(float(np.mean(arm_deltas)), 4),
                "delta_ratio_vs_src": round(float(np.mean(arm_deltas) / max(np.mean(src_deltas), 1e-9)), 3),
                "static_pixels": static_total,
                "static_flicker_fraction_gt8": round(static_changed / static_total, 5) if static_total else None,
                "static_mean_abs_change": round(static_abs_sum / static_total, 4) if static_total else None,
                "loop_wrap": wrap,
            }
    return results


def seam_diagnostics(samples: str, out: str, meta: dict, rows: list[dict], weights: str) -> dict:
    """Tile-grid and model-tile-join error, plus per-64px-tile inference test."""
    import torch
    from models.realesrgan import load_model, upscale_rgb_tiled

    area_meta = meta["bundles"]["area"]
    x0, y0, cw, ch = area_meta["crop_rect"]
    src = load_rgb(os.path.join(samples, area_meta["crop_png"])).astype(np.float64)
    res = {"area_crop": {"crop_rect": [x0, y0, cw, ch], "arms": {}}}
    # TIS 64px tile grid lines inside the crop
    bx = [x for x in range(cw) if (x0 + x) % 64 == 0]
    by = [y for y in range(ch) if (y0 + y) % 64 == 0]
    bmask = np.zeros((ch, cw), dtype=bool)
    for x in bx:
        bmask[:, max(0, x - 1):min(cw, x + 1)] = True
    for y in by:
        bmask[max(0, y - 1):min(ch, y + 1), :] = True

    # Gradient discontinuity across the 64px TIS grid lines: a seam detector
    # that is sensitive to step artefacts even at 1x.  Boundary columns c are
    # where the step between pixel c and c+1 falls on a tile boundary.
    def grad_seam_ratio(img: np.ndarray):
        rgb = img.astype(np.float64)
        gx = np.abs(rgb[:, 1:, :] - rgb[:, :-1, :]).mean(axis=-1)
        gy = np.abs(rgb[1:, :, :] - rgb[:-1, :, :]).mean(axis=-1)
        bc = [c for c in range(cw - 1) if (x0 + c + 1) % 64 == 0]
        br = [r for r in range(ch - 1) if (y0 + r + 1) % 64 == 0]
        ic = [c for c in range(cw - 1) if c not in bc]
        ir = [r for r in range(ch - 1) if r not in br]
        gx_b, gx_i = float(gx[:, bc].mean()), float(gx[:, ic].mean())
        gy_b, gy_i = float(gy[br, :].mean()), float(gy[ir, :].mean())
        return {
            "gx_boundary": round(gx_b, 3), "gx_interior": round(gx_i, 3),
            "gy_boundary": round(gy_b, 3), "gy_interior": round(gy_i, 3),
            "seam_ratio": round(((gx_b / gx_i) + (gy_b / gy_i)) / 2, 3),
        }

    src_seam = grad_seam_ratio(src)
    res["area_crop"]["source_gradient"] = src_seam

    def arm_down1(arm: str) -> np.ndarray:
        m = load_rgba(arm_frame_path(out, arm, "area_crop", "area_crop"))
        return controls.box_downsample(m, 4)[..., :3].astype(np.float64)

    def arm_err(arm: str):
        down = arm_down1(arm)
        err = np.abs(down - src).mean(axis=-1)
        return err

    for arm in ARMS:
        err = arm_err(arm)
        b = float(err[bmask].mean())
        I = float(err[~bmask].mean())
        g = grad_seam_ratio(arm_down1(arm))
        res["area_crop"]["arms"][arm] = {
            "mae_1x": round(float(err.mean()), 4),
            "tis_grid_boundary_mae": round(b, 4),
            "interior_mae": round(I, 4),
            "boundary_over_interior": round(b / max(I, 1e-9), 3),
            "gradient_seam_ratio": g["seam_ratio"],
            "gradient_seam_excess_vs_src": round(g["seam_ratio"] / max(src_seam["seam_ratio"], 1e-9), 3),
            "gx_boundary": g["gx_boundary"], "gx_interior": g["gx_interior"],
            "gy_boundary": g["gy_boundary"], "gy_interior": g["gy_interior"],
        }
    # model tile join at x=256 / y=256 (tile=256, overlap=16 on 512 crop)
    err = arm_err("real-esrgan")
    join = np.zeros((ch, cw), dtype=bool)
    join[:, 253:259] = True
    join[253:259, :] = True
    res["area_crop"]["arms"]["real-esrgan"]["model_tile_join_mae"] = round(float(err[join].mean()), 4)
    res["area_crop"]["arms"]["real-esrgan"]["model_tile_join_over_interior"] = round(
        float(err[join].mean() / max(float(err[~join].mean()), 1e-9)), 3)

    # per-64px-tile inference (no overlap/context) vs whole-crop inference
    model = load_model(weights, "mps")
    t0 = time.time()
    scale = 4
    stitched = np.empty((ch * scale, cw * scale, 3), dtype=np.uint8)
    for ty in range(0, ch, 64):
        for tx in range(0, cw, 64):
            crop = np.array(Image.open(os.path.join(samples, area_meta["crop_png"])).convert("RGB"))
            tile = crop[ty:ty + 64, tx:tx + 64]
            o, _ = upscale_rgb_tiled(model, tile, tile=64, overlap=0, device="mps")
            stitched[ty * scale:(ty + 64) * scale, tx * scale:(tx + 64) * scale] = o
    if torch.backends.mps.is_available():
        torch.mps.synchronize()
    t_elapsed = time.time() - t0
    down = controls.box_downsample(stitched, 4)[..., :3].astype(np.float64)
    err = np.abs(down - src).mean(axis=-1)
    b = float(err[bmask].mean())
    I = float(err[~bmask].mean())
    g = grad_seam_ratio(down)
    res["area_crop"]["per_64px_tile_inference"] = {
        "tiles": 64,
        "elapsed_s": round(t_elapsed, 2),
        "mae_1x": round(float(err.mean()), 4),
        "tis_grid_boundary_mae": round(b, 4),
        "interior_mae": round(I, 4),
        "boundary_over_interior": round(b / max(I, 1e-9), 3),
        "gradient_seam_ratio": g["seam_ratio"],
        "gradient_seam_excess_vs_src": round(g["seam_ratio"] / max(src_seam["seam_ratio"], 1e-9), 3),
        "gx_boundary": g["gx_boundary"], "gx_interior": g["gx_interior"],
        "gy_boundary": g["gy_boundary"], "gy_interior": g["gy_interior"],
    }
    os.makedirs(os.path.join(out, "diagnostics"), exist_ok=True)
    Image.fromarray(stitched, "RGB").save(os.path.join(out, "diagnostics", "area_crop_realesrgan_per_tile_x4.png"))

    # model tile join on any frame wider than 256 (spell large frames)
    join_records = []
    for row in rows:
        if row["bundle"] == "area_crop" or row["width"] <= 256:
            continue
        s = load_rgba(row["src"])
        m = load_rgba(arm_frame_path(out, "real-esrgan", row["bundle"], row["name"]))
        down = controls.box_downsample(m, 4)
        src_flat = controls.flatten_on(s, (128, 128, 128)).astype(np.float64)
        out_flat = controls.flatten_on(down, (128, 128, 128)).astype(np.float64)
        err = np.abs(src_flat - out_flat).mean(axis=-1)
        join_cols = err[:, 254:258].mean()
        interior = err.mean()
        join_records.append({
            "bundle": row["bundle"], "name": row["name"], "width": row["width"],
            "join_mae": round(float(join_cols), 4), "frame_mae": round(float(interior), 4),
            "join_over_frame": round(float(join_cols / max(interior, 1e-9)), 3),
        })
    res["frames_wider_than_tile"] = join_records
    return res


# ----------------------------- contact sheets -----------------------------

def make_bg(w: int, h: int, kind: str = "checker") -> Image.Image:
    if kind == "checker":
        yy, xx = np.mgrid[0:h, 0:w]
        c = (((xx // 8 + yy // 8) % 2) * 26 + 96).astype(np.uint8)
        arr = np.dstack([c, c, c])
    elif kind == "light":
        arr = np.full((h, w, 3), 238, dtype=np.uint8)
    elif kind == "dark":
        arr = np.full((h, w, 3), 22, dtype=np.uint8)
    else:
        raise ValueError(kind)
    return Image.fromarray(arr, "RGB")


def flatten_img(rgba: np.ndarray, kind: str = "checker") -> Image.Image:
    im = Image.fromarray(rgba, "RGBA")
    bg = make_bg(im.width, im.height, kind)
    bg.paste(im, (0, 0), im)
    return bg


def make_sheet(cells: list[list[np.ndarray]], col_labels: list[str], row_labels: list[str],
               out_path: str, bg_kind: str = "checker") -> None:
    """cells[row][col] = RGBA or RGB uint8 with identical size inside a row."""
    pad = 8
    label_h = 18
    label_w = 72
    col_widths = [max(cells[row][col].shape[1] for row in range(len(cells)))
                  for col in range(len(cells[0]))]
    row_heights = [max(c.shape[0] for c in row) for row in cells]
    W = label_w + sum(col_widths) + pad * (len(col_widths) + 1)
    H = label_h + sum(row_heights) + pad * (len(row_heights) + 1)
    sheet = Image.new("RGB", (W, H), (40, 42, 48))
    draw = ImageDraw.Draw(sheet)
    x = label_w + pad
    for ci, lab in enumerate(col_labels):
        draw.text((x, 4), lab, fill=(235, 235, 235))
        x += col_widths[ci] + pad
    y = label_h + pad
    for ri, row in enumerate(cells):
        draw.text((4, y + 2), row_labels[ri], fill=(235, 235, 235))
        x = label_w + pad
        for ci, cell in enumerate(row):
            if cell.shape[2] == 4:
                bg = make_bg(cell.shape[1], cell.shape[0], bg_kind)
                im = Image.fromarray(cell, "RGBA")
                bg.paste(im, (0, 0), im)
            else:
                bg = Image.fromarray(cell, "RGB")
            sheet.paste(bg, (x, y))
            x += col_widths[ci] + pad
        y += row_heights[ri] + pad
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    sheet.save(out_path)


def build_sheets(samples: str, out: str, meta: dict, rows: list[dict], seam: dict):
    meta["_samples_dir"] = samples
    sheets_dir = os.path.join(out, "sheets")
    os.makedirs(sheets_dir, exist_ok=True)
    by = {(r["bundle"], r["name"]): r for r in rows}

    # ---- x2 sprite sheets (identical logical size D=2)
    def x2_sheet(bundle: str, names: list[str], rows_labels: list[str] | None = None,
                 out_name: str | None = None, bg_kind: str = "checker"):
        cols_labels = ["source (nearest 2x)", "nearest", "xBRZ", "Scale2x", "Real-ESRGAN x4->BOX x2"]
        cells = []
        for n in names:
            row = by[(bundle, n)]
            src = controls.nearest_upscale(load_rgba(row["src"]), 2)
            row_cells = [src]
            for arm in ARMS:
                row_cells.append(load_rgba(arm_frame_path(out, arm, bundle, n, "x2")))
            cells.append(row_cells)
        make_sheet(cells, cols_labels, rows_labels or names,
                   os.path.join(sheets_dir, out_name or f"{bundle}_x2_sheet.png"), bg_kind)

    x2_sheet("ui", [f"frame_{e:03d}" for e in range(12)])
    x2_sheet("portrait", ["HMF_L"])
    for entry in [0]:
        pass
    x2_sheet("spell", [f"frame_{e:03d}" for e in range(30)])
    # area animation: show cycle unique frames 0..15
    x2_sheet("area_animation", [f"frame_{e:03d}" for e in range(16)])

    # ---- character composite sheets at x2 on three backgrounds
    frames_k = list(range(len(meta["bundles"]["character_axe_composite"]["frames"])))
    for bg_kind in ("checker", "light", "dark"):
        cols_labels = ["source (nearest 2x)", "nearest", "xBRZ", "Scale2x", "Real-ESRGAN x4->BOX x2"]
        cells = []
        for k, fr in enumerate(meta["bundles"]["character_axe_composite"]["frames"]):
            src_comp = load_rgba(os.path.join(samples, fr["png"]))
            row_cells = [controls.nearest_upscale(src_comp, 2)]
            from ie.bam import decode_bamc, parse_bam  # noqa: F401
            # build arm composites at scale 2 from x2 masters
            comp_meta = meta["bundles"]["character_axe_composite"]
            bmeta = {f["entry"]: f for f in meta["bundles"]["character"]["frames"]}
            ameta = {f["entry"]: f for f in meta["bundles"]["equipment"]["frames"]}
            W, H = comp_meta["canvas_width"], comp_meta["canvas_height"]
            ox, oy = comp_meta["origin_x"], comp_meta["origin_y"]
            for arm in ARMS:
                be, ae = fr["body_entry"], fr["axe_entry"]
                bf, af = bmeta[be], ameta[ae]
                canvas = Image.new("RGBA", (W * 2, H * 2), (0, 0, 0, 0))
                bimg = Image.fromarray(load_rgba(arm_frame_path(out, arm, "character_body", f"frame_{be:03d}", "x2")), "RGBA")
                aimg = Image.fromarray(load_rgba(arm_frame_path(out, arm, "character_axe", f"frame_{ae:03d}", "x2")), "RGBA")
                canvas.alpha_composite(bimg, dest=(2 * (ox - bf["center_x"]), 2 * (oy - bf["center_y"])))
                canvas.alpha_composite(aimg, dest=(2 * (ox - af["center_x"]), 2 * (oy - af["center_y"])))
                row_cells.append(np.array(canvas))
            cells.append(row_cells)
        suffix = "" if bg_kind == "checker" else f"_{bg_kind}"
        make_sheet(cells, cols_labels, [f"frame {k} (body {fr['body_entry']} + axe {fr['axe_entry']})"
                                        for k, fr in enumerate(meta["bundles"]["character_axe_composite"]["frames"])],
                   os.path.join(sheets_dir, f"character_composite_x2_sheet{suffix}.png"), bg_kind)

    # ---- x4 sheets (masters 1:1) for UI and character composite
    def x4_sheet_bam(bundle: str, names: list[str], out_name: str, bg_kind: str = "checker"):
        cols_labels = ["source (nearest 4x)", "nearest", "xBRZ", "Scale2x", "Real-ESRGAN x4"]
        cells = []
        for n in names:
            row = by[(bundle, n)]
            row_cells = [controls.nearest_upscale(load_rgba(row["src"]), 4)]
            for arm in ARMS:
                row_cells.append(load_rgba(arm_frame_path(out, arm, bundle, n, "masters")))
            cells.append(row_cells)
        make_sheet(cells, cols_labels, names, os.path.join(sheets_dir, out_name), bg_kind)

    x4_sheet_bam("ui", [f"frame_{e:03d}" for e in range(6)], "ui_x4_sheet.png")
    # character composite x4
    frames_meta = meta["bundles"]["character_axe_composite"]["frames"]
    comp_meta = meta["bundles"]["character_axe_composite"]
    bmeta = {f["entry"]: f for f in meta["bundles"]["character"]["frames"]}
    ameta = {f["entry"]: f for f in meta["bundles"]["equipment"]["frames"]}
    W, H = comp_meta["canvas_width"], comp_meta["canvas_height"]
    ox, oy = comp_meta["origin_x"], comp_meta["origin_y"]
    cols_labels = ["source (nearest 4x)", "nearest", "xBRZ", "Scale2x", "Real-ESRGAN x4"]
    cells = []
    for fr in frames_meta:
        src_comp = load_rgba(os.path.join(samples, fr["png"]))
        row_cells = [controls.nearest_upscale(src_comp, 4)]
        be, ae = fr["body_entry"], fr["axe_entry"]
        bf, af = bmeta[be], ameta[ae]
        for arm in ARMS:
            canvas = Image.new("RGBA", (W * 4, H * 4), (0, 0, 0, 0))
            bimg = Image.fromarray(load_rgba(arm_frame_path(out, arm, "character_body", f"frame_{be:03d}")), "RGBA")
            aimg = Image.fromarray(load_rgba(arm_frame_path(out, arm, "character_axe", f"frame_{ae:03d}")), "RGBA")
            canvas.alpha_composite(bimg, dest=(4 * (ox - bf["center_x"]), 4 * (oy - bf["center_y"])))
            canvas.alpha_composite(aimg, dest=(4 * (ox - af["center_x"]), 4 * (oy - af["center_y"])))
            row_cells.append(np.array(canvas))
        cells.append(row_cells)
    make_sheet(cells, cols_labels, [f"frame {k}" for k in range(len(frames_meta))],
               os.path.join(sheets_dir, "character_composite_x4_sheet.png"))

    # ---- area sheets
    area_meta = meta["bundles"]["area"]
    src_area = load_rgb(os.path.join(samples, area_meta["crop_png"]))
    arm_cells_x1 = [src_area]
    for arm in ARMS:
        m = load_rgba(arm_frame_path(out, arm, "area_crop", "area_crop"))
        arm_cells_x1.append(controls.box_downsample(m, 4)[..., :3])
    per_tile_path = os.path.join(out, "diagnostics", "area_crop_realesrgan_per_tile_x4.png")
    per_tile = np.array(Image.open(per_tile_path).convert("RGB")) if os.path.exists(per_tile_path) else None
    if per_tile is not None:
        arm_cells_x1.append(controls.box_downsample(per_tile, 4)[..., :3])
    labels = ["source 1x", "nearest", "xBRZ", "Scale2x", "Real-ESRGAN x4->BOX x1"]
    if per_tile is not None:
        labels.append("Real-ESRGAN per-64px-tile -> x1")
    make_sheet([arm_cells_x1], labels, ["AR1000 crop 512x512"], os.path.join(sheets_dir, "area_crop_x1_sheet.png"))

    # zoom sheet at logical 4x: detail rect in 1x crop coordinates
    rx0, ry0, rw, rh = 176, 112, 160, 160
    zoom_cells = [controls.nearest_upscale(src_area[ry0:ry0 + rh, rx0:rx0 + rw], 4)]
    for arm in ARMS:
        m = load_rgba(arm_frame_path(out, arm, "area_crop", "area_crop"))
        zoom_cells.append(m[ry0 * 4:(ry0 + rh) * 4, rx0 * 4:(rx0 + rw) * 4, :3])
    labels2 = ["source (nearest 4x)", "nearest", "xBRZ", "Scale2x", "Real-ESRGAN x4"]
    if per_tile is not None:
        zoom_cells.append(per_tile[ry0 * 4:(ry0 + rh) * 4, rx0 * 4:(rx0 + rw) * 4, :3])
        labels2.append("Real-ESRGAN per-64px-tile x4")
    make_sheet([zoom_cells], labels2,
               [f"AR1000 crop detail rect ({rx0},{ry0},{rw},{rh}) at 4x"],
               os.path.join(sheets_dir, "area_crop_x4_zoom_sheet.png"))


def write_summary_md(summary: dict, temporal: dict, seam: dict, path: str) -> None:
    lines = []
    lines.append("# Pilot 1 arms 1-2 auto-summary\n")
    lines.append("## Per-bundle fidelity (x4 master BOX-downsampled to 1x, RGB over #808080)\n")
    lines.append("| bundle | arm | n | MAE mean | MAE median | MAE max | SSIM mean | SSIM min | alpha |dCov| mean | alpha IoU mean |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for b in summary:
        for arm, s in summary[b].items():
            lines.append(f"| {b} | {arm} | {s['n']} | {s['mae_mean']} | {s['mae_median']} | {s['mae_max']} | "
                         f"{s['ssim_mean']} | {s['ssim_min']} | {s['alpha_coverage_delta_abs_mean']} | {s['alpha_iou_mean']} |")
    lines.append("\n## Worst MAE outliers (top 5 per bundle/arm)\n")
    for b in summary:
        for arm, s in summary[b].items():
            items = ", ".join(f"{w['name']}:{w['mae']}(ssim {w['ssim']})" for w in s["worst_mae"])
            lines.append(f"- **{b}/{arm}**: {items}")
    lines.append("\n## Temporal diagnostics\n")
    lines.append("| cycle | arm | src Δ | arm Δ | ratio | static flicker >8 | loop wrap src/arm |")
    lines.append("|---|---|---:|---:|---:|---:|---|")
    for cyc, arms in temporal.items():
        for arm, v in arms.items():
            lines.append(f"| {cyc} | {arm} | {v['src_mean_frame_delta']} | {v['arm_mean_frame_delta']} | "
                         f"{v['delta_ratio_vs_src']} | {v['static_flicker_fraction_gt8']} | "
                         f"{v['loop_wrap']['src']}/{v['loop_wrap']['arm']} |")
    lines.append("\n## Seam diagnostics (AR1000 crop)\n")
    sg = seam["area_crop"].get("source_gradient", {})
    if sg:
        lines.append(f"- source gradient seam ratio (boundary/interior): {sg.get('seam_ratio')}")
    for arm, v in seam["area_crop"]["arms"].items():
        lines.append(f"- **{arm}**: MAE {v['mae_1x']}, TIS grid boundary {v['tis_grid_boundary_mae']} vs interior "
                     f"{v['interior_mae']} (ratio {v['boundary_over_interior']}), gradient seam ratio "
                     f"{v.get('gradient_seam_ratio')} (x{v.get('gradient_seam_excess_vs_src')} vs src)")
    pt = seam["area_crop"].get("per_64px_tile_inference")
    if pt:
        lines.append(f"- **per-64px-tile inference (Real-ESRGAN)**: {pt['tiles']} tiles in {pt['elapsed_s']}s, "
                     f"MAE {pt['mae_1x']}, boundary {pt['tis_grid_boundary_mae']} vs interior {pt['interior_mae']} "
                     f"(ratio {pt['boundary_over_interior']}), gradient seam ratio {pt.get('gradient_seam_ratio')} "
                     f"(x{pt.get('gradient_seam_excess_vs_src')} vs src)")
    fw = seam.get("frames_wider_than_tile", [])
    if fw:
        lines.append("\n### Model tile-join on frames wider than 256 px")
        for r in fw:
            lines.append(f"- {r['bundle']}/{r['name']} ({r['width']}px): join {r['join_mae']} vs frame {r['frame_mae']} (x{r['join_over_frame']})")
    with open(path, "w") as f:
        f.write("\n".join(lines) + "\n")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--samples", default=os.path.expanduser("~/hd-exp/samples"))
    ap.add_argument("--out", default=os.path.expanduser("~/hd-exp/out"))
    ap.add_argument("--weights", default=os.path.expanduser("~/hd-exp/models/RealESRGAN_x4plus.pth"))
    ap.add_argument("--skip-seam-inference", action="store_true")
    args = ap.parse_args(argv)
    samples = os.path.abspath(args.samples)
    out = os.path.abspath(args.out)
    with open(os.path.join(samples, "meta.json")) as f:
        meta = json.load(f)
    rows = build_frame_table(samples, meta)

    print("metrics...", flush=True)
    records = compute_metrics(samples, out, meta, rows)
    with open(os.path.join(out, "metrics.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(records[0].keys()))
        w.writeheader()
        w.writerows(records)
    with open(os.path.join(out, "metrics.json"), "w") as f:
        json.dump(records, f, indent=1)
    summary = summarize(records)
    with open(os.path.join(out, "summary.json"), "w") as f:
        json.dump(summary, f, indent=1)

    print("temporal...", flush=True)
    temporal = temporal_diagnostics(samples, out, meta, rows)
    with open(os.path.join(out, "temporal.json"), "w") as f:
        json.dump(temporal, f, indent=1)

    print("seam...", flush=True)
    if args.skip_seam_inference:
        seam = {"area_crop": {"arms": {}}}
    else:
        seam = seam_diagnostics(samples, out, meta, rows, args.weights)
        with open(os.path.join(out, "seam.json"), "w") as f:
            json.dump(seam, f, indent=1)

    print("sheets...", flush=True)
    build_sheets(samples, out, meta, rows, seam)

    write_summary_md(summary, temporal, seam, os.path.join(out, "summary.md"))
    print("done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
