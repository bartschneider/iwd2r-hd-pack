#!/usr/bin/env python3
"""Upscale the IWD2 interface's first batch (issue #46) 4x with SeedVR2 7B INT8 + `pst`.

    python3 pipeline/ui_upscale_seedvr2.py upscale \\
        --in ~/hd-exp/ui/1x --out ~/hd-exp/ui/4x --work ~/hd-exp/ui/work
    python3 pipeline/ui_upscale_seedvr2.py sheets \\
        --in ~/hd-exp/ui/1x --out4x ~/hd-exp/ui/4x --sheets pack/review/ui

Panels: mirror-pad by --pad source px on all sides (the same edge fix PR #48 used
for portraits), upscale with SeedVR2 7B INT8 (lanczos x4 pre-resize, euler/simple
1 step, cfg 1.0, denoise 1.0, tile 512/128, colour_correction=none), blend
overlapping 1024 px crops if the padded panel is larger than one crop (the area
script's grid/feather machinery), apply PST `true_colours` (sigma=2.0 source px)
on the padded pair, then crop the padded border at 4x. Panels with holes
(GUIINV08, GUISTBSB) get their original binary alpha back at 4x smoothly
(bicubic resize of the 1x coverage mask); their RGB input is the extractor's
nearest-colour fill, so no dark edge.

Buttons: GBTNMED-000..015 (156x24) and GUIBTACT (128 unique 38x38 files:
000..111 and 224..239). Two ways, pick with --buttons:
  sheet       - each button mirror-padded by --button-pad px and laid out in a
                grid (4x4 for GBTNMED, 16x8 for GUIBTACT), the whole sheet
                mirror-padded and upscaled once, then cells cropped out. Fast.
  individual  - every button mirror-padded and upscaled on its own.
The chosen mode is recorded in metrics.json with the comparison numbers.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))
sys.path.insert(0, str(_HERE / "seedvr2"))

import pack_ui  # noqa: E402
import seedvr_client as sc  # noqa: E402
from area_upscale_seedvr2 import crop_weight, grid_positions, sha256_file  # noqa: E402
from postproc import true_colours  # noqa: E402

SCALE = 4
PANELS = [
    "STON10L", "STON10R", "STON10T", "STON10B",
    "GCOMM008", "GCOMM108", "GACTN008", "GACTN108", "GUWBTP38", "GUCONTB8",
    "GUIINV08", "GUIREC08", "GUISPL08", "GUIMAPAB", "GUIJRNL", "STONEOPT", "GUISTBSB",
    "START",
]
GBTNMED = [f"GBTNMED-{i:03}" for i in range(16)]
GUIBTACT = [f"GUIBTACT-{i:03}" for i in list(range(112)) + list(range(224, 240))]
BUTTONS = GBTNMED + GUIBTACT
SHEETS = {"gbtnmed": (GBTNMED, 4), "guibtact": (GUIBTACT, 16)}


# ---------------------------------------------------------------- io / cache

def load_table(indir: Path) -> dict[str, dict]:
    out = {}
    with open(indir / "ui.csv", newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            name = Path(row["file"]).stem
            out[name] = row
    return out


def load_rgba(indir: Path, table: dict, name: str) -> np.ndarray:
    row = table[name]
    with Image.open(indir / row["file"]) as im:
        arr = np.asarray(im.convert("RGBA"))
    if row["holes"] == "yes":
        return arr
    return arr[..., :3].copy()


def mirror_pad(arr: np.ndarray, pad: int) -> np.ndarray:
    if pad <= 0:
        return arr
    return np.pad(arr, ((pad, pad), (pad, pad), (0, 0)), mode="reflect")


def run_crop(crop_rgb: np.ndarray, work: Path, args, runs: dict, tag: str) -> tuple[np.ndarray, bool, str]:
    """Run one 1x RGB crop through SeedVR2 x4; cached by pixel hash + recipe."""
    h, w = crop_rgb.shape[:2]
    raw_dir, input_dir = work / "raw", work / "inputs"
    raw_dir.mkdir(parents=True, exist_ok=True)
    input_dir.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256(
        np.ascontiguousarray(crop_rgb).tobytes()
        + f"|{h}x{w}|{args.model}|seed{args.seed}|s{SCALE}|t{args.vae_tile}/{args.vae_overlap}".encode()
    ).hexdigest()[:20]
    raw_path = raw_dir / f"{key}.png"
    if raw_path.exists():
        raw = np.asarray(Image.open(raw_path).convert("RGB"))
        assert raw.shape == (h * SCALE, w * SCALE, 3), f"{raw_path}: shape {raw.shape}"
        if key not in runs:
            runs[key] = {"cached_from_disk": True, "size": [w, h]}
        return raw, True, key
    in_path = input_dir / f"{key}.png"
    Image.fromarray(crop_rgb, "RGB").save(in_path)
    info = sc.run_image(in_path, raw_path, model=args.model, color_correction="none", seed=args.seed,
                        scale=SCALE, tile=args.vae_tile, overlap=args.vae_overlap,
                        prefix=f"ui/{tag}_{key[:12]}")
    raw = np.asarray(Image.open(raw_path).convert("RGB"))
    assert raw.shape == (h * SCALE, w * SCALE, 3), f"unexpected raw shape {raw.shape}"
    runs[key] = {"elapsed_s": info["elapsed_s"], "peak_footprint_gb": info["peak_footprint_gb"],
                 "prompt_id": info["prompt_id"], "size": [w, h], "sha256": sha256_file(raw_path)}
    return raw, False, key


def upscale_padded(rgb_pad: np.ndarray, work: Path, args, runs: dict, tag: str,
                   log: list) -> np.ndarray:
    """Grid of overlapping crops over a padded 1x RGB image -> PST -> 4x RGB."""
    h, w = rgb_pad.shape[:2]
    xs = grid_positions(w, args.crop, args.overlap)
    ys = grid_positions(h, args.crop, args.overlap)
    if len(xs) == 1 and len(ys) == 1:
        raw, cached, key = run_crop(np.ascontiguousarray(rgb_pad), work, args, runs, tag)
        print(f"[{tag}] {w}x{h} crop key={key} cached={cached} elapsed={runs[key].get('elapsed_s')}s",
              flush=True)
        log.append({"tag": tag, "x": 0, "y": 0, "size": [w, h], "key": key, "cached": cached,
                    "elapsed_s": runs[key].get("elapsed_s")})
        out = raw
    else:
        H, W = h * SCALE, w * SCALE
        acc = np.zeros((H, W, 3), np.float32)
        wsum = np.zeros((H, W), np.float32)
        for y0 in ys:
            for x0 in xs:
                ch, cw = min(args.crop, h - y0), min(args.crop, w - x0)
                crop = np.ascontiguousarray(rgb_pad[y0:y0 + ch, x0:x0 + cw])
                raw, cached, key = run_crop(crop, work, args, runs, f"{tag}_{x0}_{y0}")
                wt = np.repeat(np.repeat(crop_weight(ch, cw, args.overlap), SCALE, 0), SCALE, 1)
                r0, c0 = y0 * SCALE, x0 * SCALE
                acc[r0:r0 + ch * SCALE, c0:c0 + cw * SCALE] += raw.astype(np.float32) * wt[..., None]
                wsum[r0:r0 + ch * SCALE, c0:c0 + cw * SCALE] += wt
                print(f"[{tag}] crop ({x0},{y0}) {cw}x{ch} key={key} cached={cached} "
                      f"elapsed={runs[key].get('elapsed_s')}s", flush=True)
                log.append({"tag": tag, "x": x0, "y": y0, "size": [cw, ch], "key": key, "cached": cached,
                            "elapsed_s": runs[key].get("elapsed_s")})
        if not (wsum > 0).all():
            raise RuntimeError("grid left pixels uncovered")
        out = np.clip(np.round(acc / wsum[..., None]), 0, 255).astype(np.uint8)
    if args.sigma > 0:
        out = true_colours(out, rgb_pad, sigma=args.sigma)
    return out


def alpha4_smooth(alpha1: np.ndarray, args) -> np.ndarray:
    h, w = alpha1.shape
    im = Image.fromarray(alpha1, "L")
    resample = {"bicubic": Image.BICUBIC, "lanczos": Image.LANCZOS, "bilinear": Image.BILINEAR}[args.alpha_resize]
    return np.asarray(im.resize((w * SCALE, h * SCALE), resample))


# ---------------------------------------------------------------- metrics

def picture_metrics(rgba4: np.ndarray, src: np.ndarray, holes: bool) -> dict:
    """1x BOX comparison against the extracted source (premultiplied over black)."""
    h, w = src.shape[:2]
    big = rgba4.astype(np.float32)
    if holes:
        a = big[..., 3:4] / 255.0
        small_a = src[..., 3].astype(np.float32)[..., None] / 255.0
        big_c = big[..., :3] * a
        src_c = src[..., :3].astype(np.float32) * small_a
        d1 = (big_c.reshape(h, SCALE, w, SCALE, 3).mean((1, 3)) - src_c)
        mae = float(np.abs(d1).mean())
        mse = float((d1 ** 2).mean())
        # alpha coverage and silhouette IoU
        a1 = rgba4[..., 3].astype(np.float32).reshape(h, SCALE, w, SCALE).mean((1, 3))
        a0 = src[..., 3].astype(np.float32)
        alpha_mae = float(np.abs(a1 - a0).mean() / 255.0)
        m0, m1 = a0 >= 128, a1 >= 127.5
        iou = float((m0 & m1).sum() / max((m0 | m1).sum(), 1))
        cov_drift = float(a1.mean() / max(a0.mean(), 1e-6) - 1.0)
    else:
        d1 = big[..., :3].reshape(h, SCALE, w, SCALE, 3).mean((1, 3)) - src[..., :3].astype(np.float32)
        mae = float(np.abs(d1).mean())
        mse = float((d1 ** 2).mean())
        alpha_mae = iou = cov_drift = None
    psnr = float(10 * np.log10(255.0 ** 2 / mse)) if mse > 0 else 99.0
    # Mean signed channel drift over the whole picture (what pack_ui's difference screens)
    out_mean = (big[..., :3] * (big[..., 3:4] / 255.0 if holes else 1)).reshape(h, SCALE, w, SCALE, 3).mean((1, 3))
    src_mean = src[..., :3].astype(np.float32) * (src[..., 3:4].astype(np.float32) / 255.0 if holes else 1)
    drift = [round(float(x), 2) for x in (out_mean.mean((0, 1)) - src_mean.mean((0, 1)))]
    out = {"mae_1x": round(mae, 3), "psnr_1x": round(psnr, 2), "colour_drift_rgb": drift}
    if holes:
        out.update({"alpha_mae_1x": round(alpha_mae, 4), "silhouette_iou": round(iou, 4),
                    "alpha_coverage_drift": round(cov_drift, 4)})
    return out


def pack_diff(rgba4: np.ndarray, src: np.ndarray, holes: bool) -> float:
    """The exact number `pack_ui.py pack` screens by (mean |delta| per channel over black)."""
    h, w = src.shape[:2]
    r4 = rgba4.astype(np.uint32)
    alpha4 = r4[..., 3] if holes else np.full(r4.shape[:2], 255, np.uint32)
    big = alpha4 << 24 | r4[..., 0] << 16 | r4[..., 1] << 8 | r4[..., 2]
    s = src.astype(np.uint32)
    small = np.empty((h, w), np.uint32)
    if holes:
        small[:] = s[..., 3] << 24 | s[..., 0] << 16 | s[..., 1] << 8 | s[..., 2]
    else:
        small[:] = np.uint32(0xFF000000) | s[..., 0] << 16 | s[..., 1] << 8 | s[..., 2]
    return pack_ui.difference(big, small)


# ---------------------------------------------------------------- panels

def upscale_panel(name: str, indir: Path, table: dict, outdir: Path, work: Path, args,
                  runs: dict, log: list, metrics: dict) -> dict:
    src = load_rgba(indir, table, name)
    holes = table[name]["holes"] == "yes"
    rgb = src[..., :3] if holes else src
    h, w = rgb.shape[:2]
    pad = args.pad
    padded = mirror_pad(rgb, pad)
    t0 = time.time()
    big_pad = upscale_padded(padded, work, args, runs, name, log)
    p = pad * SCALE
    big = big_pad[p:p + h * SCALE, p:p + w * SCALE]
    if holes:
        a4 = alpha4_smooth(src[..., 3], args)
        rgba4 = np.dstack([big, a4])
    else:
        rgba4 = big
    out_path = outdir / f"{name}.png"
    Image.fromarray(rgba4, "RGBA" if holes else "RGB").save(out_path)
    wall = time.time() - t0
    m = picture_metrics(rgba4, src, holes)
    m.update({"kind": "panel", "size_1x": [w, h], "size_4x": [w * SCALE, h * SCALE],
              "holes": holes, "mirror_pad_px": pad, "wall_s": round(wall, 2),
              "pack_diff": round(pack_diff(rgba4, src, holes), 3),
              "sha256": sha256_file(out_path)})
    print(f"[panel] {name}: {w}x{h} -> {w*SCALE}x{h*SCALE} MAE {m['mae_1x']} PSNR {m['psnr_1x']} "
          f"pack_diff {m['pack_diff']} ({wall:.1f}s)", flush=True)
    return m


# ---------------------------------------------------------------- buttons

def bg_colour(imgs: list[np.ndarray]) -> tuple[int, int, int]:
    border = np.concatenate([im[0] for im in imgs] + [im[-1] for im in imgs]
                            + [im[:, 0] for im in imgs] + [im[:, -1] for im in imgs])
    return tuple(int(round(x)) for x in np.median(border.astype(np.float32), axis=0))


def make_sheet(names: list[str], imgs: dict[str, np.ndarray], cols: int, pad: int) -> tuple[np.ndarray, list[dict]]:
    """Grid of per-cell mirror-padded buttons; cells touch, no gutter."""
    h, w = imgs[names[0]].shape[:2]
    rows = (len(names) + cols - 1) // cols
    cell_h, cell_w = h + 2 * pad, w + 2 * pad
    sheet = np.zeros((rows * cell_h, cols * cell_w, 3), np.uint8)
    cells = []
    for i, n in enumerate(names):
        r, c = divmod(i, cols)
        if r >= rows:
            break
        sheet[r * cell_h:(r + 1) * cell_h, c * cell_w:(c + 1) * cell_w] = mirror_pad(imgs[n], pad)
        cells.append({"name": n, "row": r, "col": c})
    return sheet, cells


def slice_sheet(big: np.ndarray, cells: list[dict], h: int, w: int, pad: int) -> dict[str, np.ndarray]:
    ch, cw = (h + 2 * pad) * SCALE, (w + 2 * pad) * SCALE
    p = pad * SCALE
    out = {}
    for cell in cells:
        r, c = cell["row"], cell["col"]
        tile = big[r * ch:(r + 1) * ch, c * cw:(c + 1) * cw]
        out[cell["name"]] = tile[p:p + h * SCALE, p:p + w * SCALE]
    return out


def finish_button(name: str, big: np.ndarray, src: np.ndarray, outdir: Path, metrics: dict,
                  log: list) -> None:
    out_path = outdir / f"{name}.png"
    Image.fromarray(big, "RGB").save(out_path)
    m = picture_metrics(big, src, False)
    m.update({"kind": "button", "size_1x": [src.shape[1], src.shape[0]],
              "size_4x": [src.shape[1] * SCALE, src.shape[0] * SCALE], "holes": False,
              "pack_diff": round(pack_diff(big, src, False), 3), "sha256": sha256_file(out_path)})
    metrics[name] = m
    log.append({"tag": name, "button": True})


def upscale_buttons_sheet(indir: Path, table: dict, outdir: Path, work: Path, args,
                          runs: dict, log: list, metrics: dict) -> None:
    for tag, (names, cols) in SHEETS.items():
        imgs = {n: load_rgba(indir, table, n) for n in names}
        # A subset request still lays out the whole sheet (the model sees the
        # same sheet), but only writes the requested cells.
        sheet, cells = make_sheet(names, imgs, cols, args.button_pad)
        sheet_pad = mirror_pad(sheet, args.pad)
        t0 = time.time()
        big_pad = upscale_padded(sheet_pad, work, args, runs, f"sheet_{tag}", log)
        p = args.pad * SCALE
        big = big_pad[p:big_pad.shape[0] - p, p:big_pad.shape[1] - p]
        h, w = imgs[names[0]].shape[:2]
        picked = slice_sheet(big, cells, h, w, args.button_pad)
        wanted = args.only_names if args.only_names is not None else set(names)
        for n in names:
            if n in wanted:
                finish_button(n, picked[n], imgs[n], outdir, metrics, log)
        wall = time.time() - t0
        print(f"[sheet] {tag}: {len(names)} buttons on {sheet.shape[1]}x{sheet.shape[0]} sheet "
              f"in {wall:.1f}s", flush=True)


def upscale_buttons_individual(indir: Path, table: dict, outdir: Path, work: Path, args,
                               runs: dict, log: list, metrics: dict) -> None:
    wanted = args.only_names if args.only_names is not None else set(BUTTONS)
    for n in BUTTONS:
        if n not in wanted:
            continue
        src = load_rgba(indir, table, n)
        h, w = src.shape[:2]
        padded = mirror_pad(src, args.button_pad)
        t0 = time.time()
        big_pad = upscale_padded(padded, work, args, runs, n, log)
        p = args.button_pad * SCALE
        big = big_pad[p:p + h * SCALE, p:p + w * SCALE]
        finish_button(n, big, src, outdir, metrics, log)
        metrics[n]["wall_s"] = round(time.time() - t0, 2)
        print(f"[button] {n}: {w}x{h} pack_diff {metrics[n]['pack_diff']} "
              f"({metrics[n]['wall_s']:.1f}s)", flush=True)


# ---------------------------------------------------------------- review sheets

def _nearest(im: Image.Image, k: int) -> Image.Image:
    return im.resize((im.width * k, im.height * k), Image.NEAREST)


def _checker(w: int, h: int, cell: int = 12) -> Image.Image:
    y, x = np.mgrid[0:h, 0:w]
    c = (((x // cell) + (y // cell)) % 2).astype(np.uint8)
    bg = np.where(c[..., None] == 0, 190, 225).astype(np.uint8).repeat(3, -1)
    return Image.fromarray(bg, "RGB")


def _over(im: Image.Image, checker: bool = True) -> Image.Image:
    rgba = im.convert("RGBA")
    bg = _checker(rgba.width, rgba.height) if checker else Image.new("RGB", rgba.size, (16, 16, 18))
    bg.paste(rgba, (0, 0), rgba)
    return bg


def _as_rgb(im: Image.Image, holes: bool) -> Image.Image:
    return _over(im) if holes else im.convert("RGB")


def _shelf(tiles: list[Image.Image], max_w: int = 2400, gap: int = 10,
           bg: tuple[int, int, int] = (22, 22, 26)) -> Image.Image:
    """Pack varied-size tiles left-to-right into shelves, no fixed grid holes."""
    rows, cur, curw, curh = [], [], gap, 0
    for t in tiles:
        if cur and curw + t.width + gap > max_w:
            rows.append((cur, curh))
            cur, curw, curh = [], gap, 0
        cur.append(t)
        curw += t.width + gap
        curh = max(curh, t.height)
    if cur:
        rows.append((cur, curh))
    W = max(sum(t.width + gap for t in r) + gap for r, _ in rows)
    H = sum(h + gap for _, h in rows) + gap
    out = Image.new("RGB", (W, H), bg)
    y = gap
    for r, h in rows:
        x = gap
        for t in r:
            out.paste(t, (x, y))
            x += t.width + gap
        y += h + gap
    return out


def _pair_tile(name: str, old: Image.Image, new: Image.Image, scale: int, note: str) -> Image.Image:
    """old 1x shown at x scale (nearest) next to new 4x shown at the same logical scale."""
    holes = old.mode == "RGBA" or new.mode == "RGBA"
    o = _as_rgb(old, holes)
    if scale == 1:
        n = _as_rgb(new.resize(old.size, Image.BOX), holes)
    elif scale == 4:
        n = _as_rgb(new.resize(old.size, Image.BOX), holes)
    else:  # 2x logical: old nearest x2, new 4x -> 2x BOX
        o = _nearest(o, 2)
        n = _as_rgb(new.resize((old.width * 2, old.height * 2), Image.BOX), holes)
    if scale == 1:
        o = _nearest(o, 1)
    out = Image.new("RGB", (o.width * 2 + 12, o.height + 20), (22, 22, 26))
    ImageDraw.Draw(out).text((4, 3), f"{name}  {old.width}x{old.height}->{new.width}x{new.height}  "
                                       f"old x{scale} | new {note}", fill=(225, 225, 225))
    out.paste(o, (4, 18))
    out.paste(n, (8 + o.width, 18))
    return out


def cmd_sheets(args) -> int:
    indir, out4x, sheets = Path(args.indir), Path(args.out4x), Path(args.sheets)
    sheets.mkdir(parents=True, exist_ok=True)
    table = load_table(indir)
    files = {p.stem: p for p in out4x.rglob("*.png")}
    for f in sheets.glob("*.png"):
        f.unlink()
    panels = [n for n in PANELS if n in files]
    holes_of = lambda n: table[n]["holes"] == "yes"

    def old_of(n):
        return Image.open(indir / table[n]["file"]).convert("RGBA" if holes_of(n) else "RGB")

    def new_of(n):
        return Image.open(files[n]).convert("RGBA" if holes_of(n) else "RGB")

    # 1. All 18 panels, old 1x next to new at 1x (true logical size).
    order = ["STON10L", "STON10R", "STON10T", "STON10B"] + [n for n in panels if n not in
                                                            ("STON10L", "STON10R", "STON10T", "STON10B")]
    tiles = [_pair_tile(n, old_of(n), new_of(n), 1, "1x BOX") for n in order]
    _shelf(tiles, max_w=2400).save(sheets / "panels_1x_pairs.png")

    # 2. 2x pairs for the recommended start and key panels.
    for tag, names in (("frames", ["STON10L", "STON10R", "STON10T", "STON10B"]),
                       ("screens", ["GUIINV08", "GUISTBSB"]),
                       ("bars", ["GCOMM008", "GUWBTP38", "GACTN008"])):
        ts = [_pair_tile(n, old_of(n), new_of(n), 2, "2x BOX") for n in names if n in files]
        if ts:
            _shelf(ts, max_w=3300).save(sheets / f"panels_2x_{tag}.png")

    # 3. Native 4x detail crops at 1:1 (old x4 nearest | new 4x). Boxes in source px.
    details = {
        "STON10L": (0, 280, 112, 100),
        "STON10T": (0, 0, 112, 84),
        "STON10B": (180, 0, 112, 84),
        "GUIINV08": (180, 380, 112, 100),   # carved border + bottom hole edge (hole y>=433)
        "GUISTBSB": (560, 340, 112, 93),    # bottom-right hole corner (hole x>=650, y>=383)
        "GUIREC08": (120, 120, 112, 100),
        "START": (300, 200, 112, 100),
        "GCOMM008": (250, 0, 112, 100),
    }
    for n, (sx, sy, sw, sh) in details.items():
        if n not in files:
            continue
        old, new = old_of(n), new_of(n)
        sx, sy = min(sx, old.width - sw), min(sy, old.height - sh)
        box = (sx * 4, sy * 4, (sx + sw) * 4, (sy + sh) * 4)
        newc = new.crop(box)
        oldc = _nearest(old.crop((sx, sy, sx + sw, sy + sh)), 4)
        oldc = _as_rgb(oldc, holes_of(n))
        newc = _as_rgb(newc, holes_of(n))
        out = Image.new("RGB", (oldc.width * 2 + 14, oldc.height + 22), (22, 22, 26))
        ImageDraw.Draw(out).text((4, 3), f"{n}  4x detail 1:1 (source box {sx},{sy} {sw}x{sh})  "
                                        f"old x4 nearest | new 4x", fill=(225, 225, 225))
        out.paste(oldc, (4, 18))
        out.paste(newc, (10 + oldc.width, 18))
        out.save(sheets / f"detail_{n}.png")

    # 4. Edge check: 24x24 source-px snippet at the middle of each edge, old x4 vs new 4x.
    edge_panels = order
    rows = []
    snippet = 24  # source px -> 96 px at 4x
    for n in edge_panels:
        old, new = old_of(n), new_of(n)
        w, h = old.size
        spots = [("L", 0, h // 2 - snippet // 2), ("R", w - snippet, h // 2 - snippet // 2),
                 ("T", w // 2 - snippet // 2, 0), ("B", w // 2 - snippet // 2, h - snippet)]
        tiles = []
        for label, x, y in spots:
            ob = old.crop((x, y, x + snippet, y + snippet))
            nb = new.crop((x * 4, y * 4, (x + snippet) * 4, (y + snippet) * 4))
            o = _as_rgb(_nearest(ob, 4), holes_of(n))
            b = _as_rgb(nb, holes_of(n))
            t = Image.new("RGB", (o.width * 2 + 8, o.height + 18), (22, 22, 26))
            ImageDraw.Draw(t).text((2, 2), f"{n} {label} edge", fill=(225, 225, 225))
            t.paste(o, (2, 16))
            t.paste(b, (6 + o.width, 16))
            tiles.append(t)
        row = Image.new("RGB", (sum(t.width + 6 for t in tiles) + 6, tiles[0].height + 6), (22, 22, 26))
        x = 4
        for t in tiles:
            row.paste(t, (x, 3))
            x += t.width + 6
        rows.append(row)
    W = max(r.width for r in rows)
    H = sum(r.height for r in rows) + 6
    page = Image.new("RGB", (W, H), (22, 22, 26))
    y = 3
    for r in rows:
        page.paste(r, (0, y))
        y += r.height
    page.save(sheets / "edges.png")

    # 5. Holes: composite on checkerboard at 1x old | new, plus alpha old | new.
    hole_tiles = []
    for n in ["GUIINV08", "GUISTBSB"]:
        if n not in files:
            continue
        old, new = old_of(n), new_of(n)
        new1 = new.resize(old.size, Image.BOX)
        o_comp = _nearest(_as_rgb(old, True), 1)
        n_comp = _nearest(_as_rgb(new1, True), 1)
        oa = _nearest(Image.fromarray(np.asarray(old)[..., 3], "L").convert("RGB"), 1)
        na = _nearest(Image.fromarray(np.asarray(new1)[..., 3], "L").convert("RGB"), 1)
        t = Image.new("RGB", (old.width * 2 + 12, old.height * 2 + 44), (22, 22, 26))
        d = ImageDraw.Draw(t)
        d.text((4, 3), f"{n}  old 1x | new 1x (BOX)  composite on checker", fill=(225, 225, 225))
        t.paste(o_comp, (4, 18))
        t.paste(n_comp, (8 + old.width, 18))
        d.text((4, 22 + old.height), "alpha old 1x | alpha new 1x (BOX)", fill=(225, 225, 225))
        t.paste(oa, (4, 38 + old.height))
        t.paste(na, (8 + old.width, 38 + old.height))
        hole_tiles.append(t)
    if hole_tiles:
        _shelf(hole_tiles, max_w=2400).save(sheets / "holes.png")

    # 6. Buttons: old (nearest, logical x2) beside new (4x BOX to logical x2).
    for tag, names in (("gbtnmed", GBTNMED), ("guibtact", GUIBTACT)):
        have = [n for n in names if n in files]
        if not have:
            continue
        tiles = []
        # Small groups on one page: per-button tile old | new side by side at logical x2.
        for n in have:
            old, new = old_of(n), new_of(n)
            o2 = _nearest(old, 2)
            n2 = new.resize((old.width * 2, old.height * 2), Image.BOX)
            t = Image.new("RGB", (o2.width * 2 + 12, o2.height + 18), (22, 22, 26))
            ImageDraw.Draw(t).text((2, 2), n, fill=(225, 225, 225))
            t.paste(o2, (2, 16))
            t.paste(n2, (8 + o2.width, 16))
            tiles.append(t)
        if tag == "gbtnmed":
            _shelf(tiles, max_w=1450).save(sheets / f"buttons_{tag}.png")
        else:
            _shelf(tiles, max_w=1300).save(sheets / f"buttons_{tag}.png")

    # 7. Buttons native 4x detail: old x4 nearest on top, new 4x below, 1:1.
    picks = ["GBTNMED-000", "GBTNMED-001", "GBTNMED-004", "GBTNMED-005"]
    picks += [f"GUIBTACT-{i:03}" for i in (0, 1, 2, 3, 4, 5, 224, 225, 23, 87)]
    picks = [n for n in picks if n in files]
    items = []
    for n in picks:
        old, new = old_of(n), new_of(n)
        o4 = _nearest(old, 4)
        tile = Image.new("RGB", (new.width + 4, new.height * 2 + 24), (22, 22, 26))
        ImageDraw.Draw(tile).text((2, 2), n, fill=(225, 225, 225))
        tile.paste(o4, (2, 14))
        tile.paste(new, (2, new.height + 17))
        items.append(tile)
    if items:
        _shelf(items, max_w=1400).save(sheets / "buttons_detail_4x.png")

    total = sum(p.stat().st_size for p in sheets.glob("*.png"))
    print(f"sheets written to {sheets}: {len(list(sheets.glob('*.png')))} PNGs, {total / 1e6:.1f} MB")
    return 0


# ---------------------------------------------------------------- main

def cmd_upscale(args) -> int:
    indir, outdir, work = Path(args.indir), Path(args.out), Path(args.work)
    outdir.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    table = load_table(indir)
    missing = [n for n in PANELS + BUTTONS if n not in table]
    if missing:
        raise SystemExit(f"not in {indir}/ui.csv: {' '.join(missing[:10])} ... ({len(missing)})")
    runs_path = work / "runs.json"
    runs = json.loads(runs_path.read_text()) if runs_path.exists() else {}
    metrics_path = work / "metrics.json"
    metrics = json.loads(metrics_path.read_text()) if metrics_path.exists() else {}
    log: list = []
    t_start = time.time()

    only = None
    if args.only:
        only = {x.strip().upper() for x in args.only.split(",") if x.strip()}
    args.only_names = only

    do_panels = args.part in ("all", "panels") and (only is None or any(n in only for n in PANELS))
    do_buttons = args.part in ("all", "buttons") and (only is None or any(n in only for n in BUTTONS))
    if do_panels:
        for n in PANELS:
            if only is not None and n not in only:
                continue
            metrics[n] = upscale_panel(n, indir, table, outdir, work, args, runs, log, metrics)
            runs_path.write_text(json.dumps(runs, indent=1))
            metrics_path.write_text(json.dumps(metrics, indent=1))
    if do_buttons:
        if args.buttons == "sheet":
            upscale_buttons_sheet(indir, table, outdir, work, args, runs, log, metrics)
        else:
            upscale_buttons_individual(indir, table, outdir, work, args, runs, log, metrics)
        runs_path.write_text(json.dumps(runs, indent=1))
        metrics_path.write_text(json.dumps(metrics, indent=1))

    total_wall = time.time() - t_start
    fresh = [r for r in runs.values() if "elapsed_s" in r and not r.get("cached_from_disk")]
    summary = {"in": str(indir), "out": str(outdir), "work": str(work),
               "recipe": {"model": sc.MODELS[args.model], "vae": sc.VAE, "scale": SCALE, "seed": args.seed,
                          "steps": 1, "cfg": 1.0, "sampler": "euler", "scheduler": "simple",
                          "denoise": 1.0, "pre_resize": "lanczos x4", "vae_tile": args.vae_tile,
                          "vae_overlap": args.vae_overlap, "color_correction": "none",
                          "post": f"pst true_colours sigma={args.sigma}" if args.sigma > 0 else "none",
                          "sigma": args.sigma, "mirror_pad_px": args.pad,
                          "button_mode": args.buttons, "button_mirror_pad_px": args.button_pad,
                          "alpha_resize": args.alpha_resize},
               "timing": {"total_wall_s": round(total_wall, 1),
                          "inference_fresh_s": round(sum(r["elapsed_s"] for r in fresh), 1)
                          if fresh else 0,
                          "inference_fresh_n": len(fresh),
                          "mean_run_s": round(float(np.mean([r["elapsed_s"] for r in fresh])), 1)
                          if fresh else None},
               "pictures": {k: v for k, v in sorted(metrics.items())},
               "runs": runs}
    (work / "metrics.json").write_text(json.dumps(summary, indent=1))
    print(json.dumps({"timing": summary["timing"]}, indent=1), flush=True)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="what", required=True)
    up = sub.add_parser("upscale")
    up.add_argument("--in", dest="indir", default="~/hd-exp/ui/1x")
    up.add_argument("--out", default="~/hd-exp/ui/4x")
    up.add_argument("--work", default="~/hd-exp/ui/work")
    up.add_argument("--only", help="comma-separated picture names to redo")
    up.add_argument("--part", choices=("all", "panels", "buttons"), default="all")
    up.add_argument("--model", default="7b", choices=("7b", "3b"))
    up.add_argument("--seed", type=int, default=sc.SEED)
    up.add_argument("--crop", type=int, default=1024)
    up.add_argument("--overlap", type=int, default=128)
    up.add_argument("--pad", type=int, default=16, help="panel mirror pad, source px")
    up.add_argument("--button-pad", type=int, default=8, help="button mirror pad, source px")
    up.add_argument("--buttons", choices=("sheet", "individual"), default="sheet")
    up.add_argument("--sigma", type=float, default=2.0, help="PST true_colours sigma in source px (0 = off)")
    up.add_argument("--alpha-resize", choices=("bicubic", "lanczos", "bilinear"), default="bicubic")
    up.add_argument("--vae-tile", type=int, default=512)
    up.add_argument("--vae-overlap", type=int, default=128)
    up.set_defaults(func=cmd_upscale)
    sh = sub.add_parser("sheets")
    sh.add_argument("--in", dest="indir", default="~/hd-exp/ui/1x")
    sh.add_argument("--out4x", default="~/hd-exp/ui/4x")
    sh.add_argument("--sheets", default="pack/review/ui")
    sh.set_defaults(func=cmd_sheets)
    a = ap.parse_args(argv)
    for attr in ("indir", "out", "work", "out4x", "sheets"):
        if hasattr(a, attr):
            setattr(a, attr, os.path.expanduser(getattr(a, attr)))
    return a.func(a)


if __name__ == "__main__":
    raise SystemExit(main())
