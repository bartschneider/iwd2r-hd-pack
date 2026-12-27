#!/usr/bin/env python3
"""Upscale the IWD2 interface's second batch (issue #46): the rest of folders
`1-world` and `2-screens`, 4x with SeedVR2 7B INT8 + `pst`.

    python3 pipeline/ui_second_batch_seedvr2.py upscale \
        --in ~/hd-exp/ui/1x --out ~/hd-exp/ui/4x --work ~/hd-exp/ui/work2
    python3 pipeline/ui_second_batch_seedvr2.py sheets \
        --in ~/hd-exp/ui/1x --out4x ~/hd-exp/ui/4x --sheets pack/review/ui

Same recipe as the first batch (`pipeline/ui_upscale_seedvr2.py`):
SeedVR2 7B INT8 (lanczos x4, euler/simple 1 step, cfg 1.0, denoise 1.0, tile
512/128, colour correction none), PST `true_colours` (sigma 2.0 source px) on
the padded pair, mirror-pad 16 px around panels / sheets, overlapping grid
crops (crop 1152 / overlap 128: the 1024-wide panels fit one crop, still
smaller than a first-batch 832x632 panel), alpha for RGBA holes = 1x coverage
mask bicubic x4.

Second-batch specifics:
* Panels (MOS, plain names): one picture each, mirror-pad 16 px.
* BAM pictures (NAME-000 ...): grouped by BAM set (all frames of one button /
  animation stay together in the same sheet, in frame order, side by side),
  each cell mirror-padded 8 px, sets shelf-packed into sheets up to 992 px
  wide, sheet mirror-padded 16 px and upscaled once.
* Transparent-background pictures (`holes=yes`, e.g. CURSORS, GCOMMBTN,
  CGEAR, spell school icons): their RGB input under the holes is the
  extractor's nearest-colour fill; the padding around each one is flat *its
  own edge colour* (median RGB of the opaque pixels on its alpha boundary),
  not a shared hole / black colour, so the silhouette edge gets no rim.
  alpha is the 1x mask bicubic x4.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))
sys.path.insert(0, str(_HERE / "seedvr2"))

import pack_ui  # noqa: E402
import seedvr_client as sc  # noqa: E402
from ui_upscale_seedvr2 import (  # noqa: E402
    SCALE, alpha4_smooth, load_rgba, load_table, mirror_pad, pack_diff,
    picture_metrics, run_crop, upscale_padded, _nearest, _checker, _over, _as_rgb, _shelf,
)
from area_upscale_seedvr2 import sha256_file  # noqa: E402

FIRST_BATCH_MOS = [
    "STON10L", "STON10R", "STON10T", "STON10B", "GCOMM008", "GCOMM108",
    "GACTN008", "GACTN108", "GUWBTP38", "GUCONTB8", "GUIINV08", "GUIREC08",
    "GUISPL08", "GUIMAPAB", "GUIJRNL", "STONEOPT", "GUISTBSB", "START",
]
FIRST_BATCH_BAM = [f"GBTNMED-{i:03}" for i in range(16)]
FIRST_BATCH_BAM += [f"GUIBTACT-{i:03}" for i in list(range(112)) + list(range(224, 240))]
FIRST_BATCH = set(FIRST_BATCH_MOS) | set(FIRST_BATCH_BAM)

# Thematic order so related pictures land in the same sheet (sets stay whole).
SET_ORDER = [
    # inventory slots, small stone buttons and icons
    "STONSLOT", "INVBUT3", "INVBUT2", "GUIBTBUT", "GUISTMSC", "GUIRSPOR", "SPLBUT",
    "GBTNPOR", "STONITEM", "STONQUIV", "STONSONG", "STONSPEC", "STONSPEL", "STONWEAP",
    "STONAMUL", "STONARM", "STONBELT", "STONBOOT", "STONCLOK", "STONGLET", "STONHELM",
    "STONRING", "STONSHIL", "STONFORM", "FORM0", "FORM1", "FORM2", "FORM3", "FORM4",
    "FORM5", "FORM6", "FORM7", "FORM8", "FORM9", "FORMA", "FORMB", "HIGHLGHT",
    "STORTIN2", "STORTIN3", "STORTIN4", "STORTINT", "GUISLDR",
    # round menu, globe, buttons, scroll bars, small controls
    "GCOMMBTN", "CGEAR", "GUISTBBC", "GBTNLRG", "GBTNLRG2", "GBTNBFRM", "GBTNMED2",
    "GBTNSTD", "GBTNSPB1", "GBTNSPB2", "GBTNSPB3", "GBTNRECB", "GBTNJBTN",
    "GBTNUPDN", "GBTNMINS", "GBTNPLUS", "GBTNOPT1", "GBTNOPT3", "GBTNSCRL",
    "GCOMMSB", "GUICTRL", "CLIK2CON", "TOOLTIP", "GUIHITPT",
    # pointers / arrows
    "CURSORS", "CURSARW", "WMDAG", "GUIPFC", "CAROT",
    # spell school animations
    "ABJURCG", "ALTERCG", "CONJUCG", "DIVINCG", "ENCHACG", "ILLUSCG", "INVOCCG", "NECROCG",
    # status icons, numbers, map / room pictures
    "STATES", "STATES2", "FLAG1", "MAPICONS", "NUMBER", "NUMBER2", "NUMBER3",
    "NUMFONT", "COLGRAD", "GUIMAPWC", "ROOMDELU", "ROOMMERC", "ROOMNOBE", "ROOMPEAS",
    # container pictures
    "CONTALTR", "CONTBARL", "CONTBODY", "CONTBOOK", "CONTCHST", "CONTCRAT", "CONTDRWR",
    "CONTGRND", "CONTSACK", "CONTSHLF", "CONTTABL", "CONTBACK",
]

# Bitmap font glyphs (2-13 px tall, 1-px strokes, black/white or gold pixels):
# SeedVR2 smears them into grey noise and drifts their colour; fidelity.md's
# UI-chrome hard gate forbids AI-upscaled bitmap text, so these 51 pictures
# keep their exact pixels at 4x nearest (1x BOX back = the original).
EXACT_NEAREST_SETS = {"NUMFONT", "NUMBER", "NUMBER2", "NUMBER3", "CAROT"}

SHEET_MAX_W = 992      # content width before the 16 px sheet mirror pad
SHEET_MAX_H = 992
SHEET_MAX_AREA = 0.55e6
BUTTON_PAD = 8


def second_batch_rows(indir: Path, table: dict) -> list[dict]:
    rows = []
    for name, row in table.items():
        folder = row["file"].split("/")[0]
        if folder in ("1-world", "2-screens") and name not in FIRST_BATCH:
            rows.append({"name": name, "row": row})
    return rows


def is_mos(name: str, row: dict) -> bool:
    if ".MOS" in row.get("used_by", ""):
        return True
    return not re.search(r"-\d{3}$", name)


def edge_colour(rgba: np.ndarray) -> tuple[int, int, int]:
    """Median RGB of opaque pixels that touch transparency (the sprite's own edge)."""
    a = rgba[..., 3] > 0
    if not a.any():
        return (0, 0, 0)
    b = a.copy()
    b[1:, :] &= a[:-1, :]
    b[:-1, :] &= a[1:, :]
    b[:, 1:] &= a[:, :-1]
    b[:, :-1] &= a[:, 1:]
    ring = a & ~b
    if not ring.any():
        ring = a
        ring[[0, -1], :] = a[[0, -1], :]
        ring[:, [0, -1]] |= a[:, [0, -1]]
    pix = rgba[ring][:, :3].astype(np.float32)
    med = np.median(pix, axis=0)
    return tuple(int(round(x)) for x in med)


def sheet_cell(rgba_or_rgb: np.ndarray, holes: bool, pad: int) -> np.ndarray:
    """One mirror-padded cell; hole-bearing pictures pad with their own edge colour."""
    if holes:
        edge = edge_colour(rgba_or_rgb)
        h, w = rgba_or_rgb.shape[:2]
        cell = np.empty((h + 2 * pad, w + 2 * pad, 3), np.uint8)
        cell[:] = edge
        cell[pad:pad + h, pad:pad + w] = rgba_or_rgb[..., :3]
        return cell
    return mirror_pad(rgba_or_rgb, pad)


def layout_sheets(sets: list[tuple[str, list[str], dict]], imgs: dict, holes_of,
                  pad: int = BUTTON_PAD) -> list[dict]:
    """Shelf-pack whole sets into sheets; every set stays in one sheet, in frame order."""
    sheets = []
    cur = None

    def new_sheet():
        return {"items": [], "x": 0, "y": 0, "row_w": 0, "row_h": 0, "max_w": 0}

    def trial(sheet, items):
        x, y, row_w, row_h, max_w = sheet["x"], sheet["y"], sheet["row_w"], sheet["row_h"], sheet["max_w"]
        placed = []
        for n in items:
            img = imgs[n]
            ch, cw = img.shape[0] + 2 * pad, img.shape[1] + 2 * pad
            if row_w and row_w + cw > SHEET_MAX_W:
                y += row_h
                row_w, row_h = 0, 0
            placed.append((n, row_w, y, cw, ch))
            row_w += cw
            row_h = max(row_h, ch)
            max_w = max(max_w, row_w)
        new_h = y + row_h
        if new_h > SHEET_MAX_H or max_w * new_h > SHEET_MAX_AREA:
            return None
        return placed, {"x": row_w, "y": y, "row_w": row_w, "row_h": row_h, "max_w": max_w}

    for base, names, _ in sets:
        items = list(names)
        if cur is None:
            cur = new_sheet()
        t = trial(cur, items)
        if t is None:
            sheets.append(cur)
            cur = new_sheet()
            t = trial(cur, items)
        placed, state = t
        cur["items"].extend(placed)
        cur.update(state)
    if cur is not None and cur["items"]:
        sheets.append(cur)
    for i, s in enumerate(sheets):
        s["name"] = f"sheet{i:02d}"
        s["W"] = s["max_w"]
        s["H"] = s["y"] + s["row_h"]
    return sheets


def build_sheet(sheet: dict, imgs: dict, holes_of, pad: int = BUTTON_PAD) -> np.ndarray:
    W, H = sheet["W"], sheet["H"]
    out = np.zeros((H, W, 3), np.uint8)
    for n, x, y, cw, ch in sheet["items"]:
        cell = sheet_cell(imgs[n], holes_of(n), pad)
        assert cell.shape == (ch, cw, 3)
        out[y:y + ch, x:x + cw] = cell
    return out


def cmd_upscale(args) -> int:
    indir, outdir, work = Path(args.indir), Path(args.out), Path(args.work)
    outdir.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    table = load_table(indir)
    batch = second_batch_rows(indir, table)
    names = [b["name"] for b in batch]
    print(f"second batch: {len(batch)} pictures, "
          f"{sum(int(b['row']['width']) * int(b['row']['height']) for b in batch) / 1e6:.3f} MP at 1x", flush=True)

    runs_path = work / "runs.json"
    runs = json.loads(runs_path.read_text()) if runs_path.exists() else {}
    log: list = []
    t_start = time.time()
    metrics: dict = {}

    # ---- MOS panels (one picture each)
    panels = [b for b in batch if is_mos(b["name"], b["row"])]
    bams = [b for b in batch if not is_mos(b["name"], b["row"])]
    print(f"panels (MOS): {len(panels)}, BAM pictures: {len(bams)}", flush=True)

    for b in panels:
        n = b["name"]
        src = load_rgba(indir, table, n)
        holes = table[n]["holes"] == "yes"
        rgb = src[..., :3] if holes else src
        h, w = rgb.shape[:2]
        pad = args.pad
        padded = mirror_pad(rgb, pad)
        t0 = time.time()
        big_pad = upscale_padded(padded, work, args, runs, f"panel_{n}", log)
        p = pad * SCALE
        big = big_pad[p:p + h * SCALE, p:p + w * SCALE]
        rgba4 = np.dstack([big, alpha4_smooth(src[..., 3], args)]) if holes else big
        out_path = outdir / f"{n}.png"
        Image.fromarray(rgba4, "RGBA" if holes else "RGB").save(out_path)
        wall = time.time() - t0
        m = picture_metrics(rgba4, src, holes)
        m.update({"kind": "panel", "size_1x": [w, h], "size_4x": [w * SCALE, h * SCALE],
                  "holes": holes, "mirror_pad_px": pad, "wall_s": round(wall, 2),
                  "pack_diff": round(pack_diff(rgba4, src, holes), 3),
                  "sha256": sha256_file(out_path)})
        metrics[n] = m
        print(f"[panel] {n}: {w}x{h} -> {w * SCALE}x{h * SCALE} MAE {m['mae_1x']} "
              f"PSNR {m['psnr_1x']} pack_diff {m['pack_diff']} ({wall:.1f}s)", flush=True)
        (work / "runs.json").write_text(json.dumps(runs, indent=1))
        (work / "metrics.json").write_text(json.dumps(metrics, indent=1))

    # ---- Bitmap fonts: exact 4x nearest, no model (see EXACT_NEAREST_SETS)
    exact = [b["name"] for b in bams if re.sub(r"-\d{3}$", "", b["name"]) in EXACT_NEAREST_SETS]
    infer_bams = [b for b in bams if re.sub(r"-\d{3}$", "", b["name"]) not in EXACT_NEAREST_SETS]
    print(f"exact 4x nearest (bitmap fonts): {len(exact)}, BAM pictures via sheets: {len(infer_bams)}", flush=True)
    for n in exact:
        src = load_rgba(indir, table, n)
        holes = table[n]["holes"] == "yes"
        big = np.repeat(np.repeat(src, SCALE, 0), SCALE, 1)
        out_path = outdir / f"{n}.png"
        Image.fromarray(big, "RGBA" if holes else "RGB").save(out_path)
        m = picture_metrics(big, src, holes)
        m.update({"kind": "pixel_exact", "method": "nearest x4",
                  "size_1x": [src.shape[1], src.shape[0]],
                  "size_4x": [src.shape[1] * SCALE, src.shape[0] * SCALE],
                  "holes": holes, "pack_diff": round(pack_diff(big, src, holes), 3),
                  "sha256": sha256_file(out_path)})
        metrics[n] = m
    (work / "metrics.json").write_text(json.dumps(metrics, indent=1))

    # ---- BAM sets -> sheets
    sets_by_base: dict[str, list[str]] = defaultdict(list)
    for b in infer_bams:
        n = b["name"]
        base = re.sub(r"-\d{3}$", "", n)
        sets_by_base[base].append(n)
    for base in sets_by_base:
        sets_by_base[base].sort(key=lambda x: int(x.rsplit("-", 1)[1]))

    ordered = [base for base in SET_ORDER if base in sets_by_base]
    ordered += sorted(set(sets_by_base) - set(ordered))
    missing = [base for base in SET_ORDER if base not in sets_by_base]
    if missing:
        print("note: SET_ORDER names not in this batch:", " ".join(missing), flush=True)

    # Load every BAM picture once.
    imgs: dict[str, np.ndarray] = {}
    holes_of = lambda n: table[n]["holes"] == "yes"
    for base in ordered:
        for n in sets_by_base[base]:
            imgs[n] = load_rgba(indir, table, n)

    sets = [(base, sets_by_base[base], {}) for base in ordered]
    sheets = layout_sheets(sets, imgs, holes_of, BUTTON_PAD)
    (work / "sheets.json").write_text(json.dumps(
        [{"name": s["name"], "W": s["W"], "H": s["H"],
          "sets": sorted({re.sub(r"-\d{3}$", "", it[0]) for it in s["items"]}),
          "cells": [it[0] for it in s["items"]]} for s in sheets], indent=1))
    print(f"BAM sheets: {len(sheets)} "
          f"(areas {[round(s['W'] * s['H'] / 1e6, 3) for s in sheets]} MP)", flush=True)

    for si, s in enumerate(sheets):
        W, H = s["W"], s["H"]
        sheet = build_sheet(s, imgs, holes_of, BUTTON_PAD)
        sheet_pad = mirror_pad(sheet, args.pad)
        t0 = time.time()
        big_pad = upscale_padded(sheet_pad, work, args, runs, f"sheet_{s['name']}_{si}", log)
        p = args.pad * SCALE
        big = big_pad[p:big_pad.shape[0] - p, p:big_pad.shape[1] - p]
        assert big.shape[:2] == (H * SCALE, W * SCALE), (big.shape, H * SCALE, W * SCALE)
        for n, x, y, cw, ch in s["items"]:
            h = ch - 2 * BUTTON_PAD
            w = cw - 2 * BUTTON_PAD
            p2 = BUTTON_PAD * SCALE
            tile = big[y * SCALE:(y + ch) * SCALE, x * SCALE:(x + cw) * SCALE]
            rgb4 = tile[p2:p2 + h * SCALE, p2:p2 + w * SCALE]
            src_rgba = imgs[n]
            holes = holes_of(n)
            if holes:
                rgba4 = np.dstack([rgb4, alpha4_smooth(src_rgba[..., 3], args)])
                src = src_rgba
            else:
                rgba4 = rgb4
                src = src_rgba
            out_path = outdir / f"{n}.png"
            Image.fromarray(rgba4, "RGBA" if holes else "RGB").save(out_path)
            m = picture_metrics(rgba4, src, holes)
            m.update({"kind": "button", "size_1x": [w, h],
                      "size_4x": [w * SCALE, h * SCALE], "holes": holes,
                      "sheet": s["name"], "pack_diff": round(pack_diff(rgba4, src, holes), 3),
                      "sha256": sha256_file(out_path)})
            metrics[n] = m
        wall = time.time() - t0
        print(f"[sheet] {s['name']}: {len(s['items'])} pictures on {W}x{H} "
              f"padded {W + 32}x{H + 32} in {wall:.1f}s", flush=True)
        (work / "runs.json").write_text(json.dumps(runs, indent=1))
        (work / "metrics.json").write_text(json.dumps(metrics, indent=1))

    total_wall = time.time() - t_start
    fresh = [r for r in runs.values() if "elapsed_s" in r and not r.get("cached_from_disk")]
    summary = {
        "in": str(indir), "out": str(outdir), "work": str(work),
        "recipe": {"model": sc.MODELS[args.model], "vae": sc.VAE, "scale": SCALE,
                   "seed": args.seed, "steps": 1, "cfg": 1.0, "sampler": "euler",
                   "scheduler": "simple", "denoise": 1.0, "pre_resize": "lanczos x4",
                   "vae_tile": args.vae_tile, "vae_overlap": args.vae_overlap,
                   "color_correction": "none",
                   "post": f"pst true_colours sigma={args.sigma}" if args.sigma > 0 else "none",
                   "sigma": args.sigma, "mirror_pad_px": args.pad,
                   "button_mirror_pad_px": BUTTON_PAD, "alpha_resize": args.alpha_resize,
                   "crop_px": args.crop, "overlap_px": args.overlap,
                   "hole_pad": "own edge colour (median RGB of opacity boundary ring)"},
        "timing": {"total_wall_s": round(total_wall, 1),
                   "inference_fresh_s": round(sum(r["elapsed_s"] for r in fresh), 1) if fresh else 0,
                   "inference_fresh_n": len(fresh),
                   "mean_run_s": round(float(np.mean([r["elapsed_s"] for r in fresh])), 1) if fresh else None},
        "pictures": metrics,
        "runs": runs,
    }
    (work / "metrics_summary.json").write_text(json.dumps(summary, indent=1))
    print(json.dumps({"timing": summary["timing"]}, indent=1), flush=True)
    return 0


# ---------------------------------------------------------------- review sheets

def _over_dark(im: Image.Image) -> Image.Image:
    rgba = im.convert("RGBA")
    bg = Image.new("RGB", rgba.size, (24, 24, 30))
    bg.paste(rgba, (0, 0), rgba)
    return bg


def _shade(im: Image.Image, holes: bool, dark: bool = False) -> Image.Image:
    return _over_dark(im) if (holes and dark) else _as_rgb(im, holes)


def _pair(name: str, old: Image.Image, new: Image.Image, scale: int,
          dark: bool = False, note: str | None = None) -> Image.Image:
    """old (nearest scale x) beside new (BOX back to the same logical size)."""
    holes = old.mode == "RGBA" or new.mode == "RGBA"
    if scale == 1:
        o = old
        n = new.resize(old.size, Image.BOX)
        exp = "old 1x | new 1x BOX"
    elif scale == 2:
        o = _nearest(old, 2)
        n = new.resize((old.width * 2, old.height * 2), Image.BOX)
        exp = "old x2 | new 2x BOX"
    else:  # 4: old x4 nearest | new native 4x
        o = _nearest(old, 4)
        n = new if new.size == o.size else new.resize(o.size, Image.BOX)
        exp = "old x4 | new 4x"
    o = _shade(o, holes, dark)
    n = _shade(n, holes, dark)
    label = f"{name}  {old.width}x{old.height}"
    extra = f"  {exp}"
    if note:
        extra += f"  {note}"
    w = max(o.width * 2 + 12, 6 * (len(label) + len(extra)) + 8)
    h = o.height + 20
    tile = Image.new("RGB", (w, h), (22, 22, 26))
    d = ImageDraw.Draw(tile)
    d.text((4, 3), label, fill=(235, 235, 235))
    if 6 * (len(label) + len(extra)) + 12 <= w:
        d.text((4 + 6 * len(label), 3), extra, fill=(160, 160, 168))
    tile.paste(o, (4, 18))
    tile.paste(n, (8 + o.width, 18))
    return tile


def cmd_sheets(args) -> int:
    indir, out4x, sheets = Path(args.indir), Path(args.out4x), Path(args.sheets)
    sheets.mkdir(parents=True, exist_ok=True)
    table = load_table(indir)
    batch = second_batch_rows(indir, table)
    names = [b["name"] for b in batch]
    present = [n for n in names if (out4x / f"{n}.png").exists()]
    if not present:
        raise SystemExit(f"no second-batch 4x pictures in {out4x}")
    holes_of = lambda n: table[n]["holes"] == "yes"
    mos = [n for n in present if is_mos(n, table[n])]
    bam = [n for n in present if not is_mos(n, table[n])]

    def old_of(n):
        return Image.open(indir / table[n]["file"]).convert("RGBA" if holes_of(n) else "RGB")

    def new_of(n):
        return Image.open(out4x / f"{n}.png").convert("RGBA" if holes_of(n) else "RGB")

    def by_prefix(*prefixes, exact=()):
        out = []
        for n in present:
            if n in exact:
                out.append(n)
            elif any(n == p or n.startswith(p + "-") for p in prefixes):
                out.append(n)
        return out

    def by_set(base):
        return sorted((n for n in bam if n == base or n.startswith(base + "-")),
                      key=lambda x: int(x.rsplit("-", 1)[1]) if "-" in x else 0)

    # 1. Slots.
    st = [_pair(n, old_of(n), new_of(n), 2) for n in by_set("STONSLOT")]
    _shelf(st, max_w=2500).save(sheets / "b2_slots_2x.png")

    # 2. Round menu and turning globe.
    rg = []
    rg += [_pair(n, old_of(n), new_of(n), 2) for n in by_set("GCOMMBTN")]
    rg += [_pair(n, old_of(n), new_of(n), 2) for n in by_set("CGEAR")]
    _shelf(rg, max_w=2500).save(sheets / "b2_roundmenu_globe_2x.png")

    # 3. Pointers and arrows.
    ptr = [_pair(n, old_of(n), new_of(n), 2) for n in by_set("CURSORS")]
    ptr += [_pair(n, old_of(n), new_of(n), 2) for n in by_set("CURSARW")]
    ptr += [_pair(n, old_of(n), new_of(n), 4) for n in by_set("WMDAG") + by_set("GUIPFC") + by_set("CAROT")]
    _shelf(ptr, max_w=2500).save(sheets / "b2_pointers_2x.png")

    # 4. Scroll bars, arrows and small controls.
    small_sets = ["GBTNSCRL", "GCOMMSB", "GBTNUPDN", "GBTNOPT1", "GBTNOPT3", "GUICTRL",
                  "GUIBTBUT", "INVBUT2", "INVBUT3", "GBTNSPB3", "GBTNMINS", "GBTNPLUS",
                  "GBTNJBTN", "CLIK2CON", "TOOLTIP", "GUIHITPT"]
    sc = []
    for base in small_sets:
        ns = by_set(base)
        if not ns:
            continue
        sc += [_pair(n, old_of(n), new_of(n), 2) for n in ns]
    _shelf(sc, max_w=2500).save(sheets / "b2_small_controls_2x.png")

    # 5. Button sets (all frames of each set side by side, state groups kept together).
    big = []
    for base in ("GBTNLRG", "GBTNLRG2", "GBTNBFRM", "GBTNMED2"):
        big += [_pair(n, old_of(n), new_of(n), 2) for n in by_set(base)]
    _shelf(big, max_w=2600).save(sheets / "b2_buttons_2x_large.png")
    small = []
    for base in ("GBTNSTD", "GBTNSPB1", "GBTNSPB2", "GBTNRECB"):
        small += [_pair(n, old_of(n), new_of(n), 2) for n in by_set(base)]
    _shelf(small, max_w=2500).save(sheets / "b2_buttons_2x_small.png")
    store = [_pair(n, old_of(n), new_of(n), 2) for n in by_set("GUISTBBC")]
    _shelf(store, max_w=2500).save(sheets / "b2_store_buttons_2x.png")

    # 6. Container pictures in the loot panel.
    cont = []
    for base in ("CONTALTR", "CONTBARL", "CONTBODY", "CONTBOOK", "CONTCHST", "CONTCRAT",
                 "CONTDRWR", "CONTGRND", "CONTSACK", "CONTSHLF", "CONTTABL", "CONTBACK"):
        cont += [_pair(n, old_of(n), new_of(n), 2) for n in by_set(base)]
    _shelf(cont, max_w=2500).save(sheets / "b2_containers_2x.png")

    # 7. Spell school animations (all frames, transparent background).
    spell_sets = ["ABJURCG", "ALTERCG", "CONJUCG", "DIVINCG", "ENCHACG", "ILLUSCG", "INVOCCG", "NECROCG"]
    sp = []
    for base in spell_sets:
        sp += [_pair(n, old_of(n), new_of(n), 2) for n in by_set(base)]
    _shelf(sp, max_w=2600).save(sheets / "b2_spells_2x.png")

    # 8. Small status icons, numbers, remaining sprites.
    status = []
    for base in ("STATES", "STATES2", "FLAG1", "MAPICONS"):
        status += [_pair(n, old_of(n), new_of(n), 2) for n in by_set(base)]
    _shelf(status, max_w=2600).save(sheets / "b2_status_icons_2x.png")
    nums = []
    for base in ("NUMBER", "NUMBER2", "NUMBER3", "NUMFONT", "COLGRAD"):
        nums += [_pair(n, old_of(n), new_of(n), 2) for n in by_set(base)]
    _shelf(nums, max_w=2600).save(sheets / "b2_numbers_2x.png")
    misc_bases = ["FORM0", "FORM1", "FORM2", "FORM3", "FORM4", "FORM5", "FORM6", "FORM7",
                  "FORM8", "FORM9", "FORMA", "FORMB", "STONITEM", "STONQUIV", "STONSONG",
                  "STONSPEC", "STONSPEL", "STONWEAP", "STONAMUL", "STONARM", "STONBELT",
                  "STONBOOT", "STONCLOK", "STONGLET", "STONHELM", "STONRING", "STONSHIL",
                  "STONFORM", "STORTIN2", "STORTIN3", "STORTIN4", "STORTINT", "HIGHLGHT",
                  "SPLBUT", "GBTNPOR", "GUIRSPOR", "GUISTMSC"]
    misc = []
    for base in misc_bases:
        misc += [_pair(n, old_of(n), new_of(n), 2) for n in by_set(base)]
    for base in ("SPIN107", "SPIN108", "SPIN109", "SPIN110", "SPIN111", "SPIN114",
                 "SPIN115", "SPIN117", "SPIN244", "SPIN245", "SPIN246"):
        misc += [_pair(n, old_of(n), new_of(n), 2) for n in by_set(base)]
    _shelf(misc, max_w=2600).save(sheets / "b2_misc_sprites_2x.png")

    # 9. All 54 panels: old 1x next to new 1x BOX.
    tiles = [_pair(n, old_of(n), new_of(n), 1) for n in mos]
    _shelf(tiles, max_w=2400).save(sheets / "b2_panels_1x_pairs.png")

    # 10. Big panels at 2x: representative rectangles old nearest x2 | new 2x BOX.
    crops2x = [
        ("GOPFBKB1", 40, 30, 240, 140), ("GOPSNDB", 400, 250, 240, 140),
        ("GUISTMPB", 300, 420, 240, 140), ("GUISTBBB", 60, 260, 240, 140),
        ("GUIMAPWC", 260, 300, 240, 140), ("GUIRLVL1", 120, 100, 240, 140),
        ("GUIRGEN", 20, 40, 240, 140), ("GIITMH08", 100, 180, 240, 140),
        ("GUISTATS", 80, 220, 240, 140), ("GUICPORB", 100, 200, 240, 140),
        ("GMWDMMB0", 700, 80, 240, 140), ("GUDEATH0", 380, 20, 240, 140),
        ("GUWBTP30", 650, 100, 240, 140), ("GUISPLHB", 80, 180, 240, 140),
    ]
    t2 = []
    for n, x, y, w, h in crops2x:
        if n not in present:
            continue
        old, new = old_of(n), new_of(n)
        x = min(x, max(0, old.width - w))
        y = min(y, max(0, old.height - h))
        oc = old.crop((x, y, x + w, y + h))
        nc = new.crop((x * 4, y * 4, (x + w) * 4, (y + h) * 4))
        holes = holes_of(n)
        o2 = _shade(_nearest(oc, 2), holes)
        n2 = _shade(nc.resize((w * 2, h * 2), Image.BOX), holes)
        tile = Image.new("RGB", (o2.width * 2 + 14, o2.height + 22), (22, 22, 26))
        ImageDraw.Draw(tile).text((4, 3), f"{n}  crop {x},{y} {w}x{h}  2x: old nearest x2 | new 4x->2x BOX",
                                  fill=(235, 235, 235))
        tile.paste(o2, (4, 18))
        tile.paste(n2, (10 + o2.width, 18))
        t2.append(tile)
    _shelf(t2, max_w=1300).save(sheets / "b2_panels_2x_crops.png")

    # 11. Native 4x detail crops (panels and sprites), old x4 nearest | new 4x.
    details_p = [
        ("GUISTMPB", 250, 350, 112, 100), ("GUISTMPB", 500, 120, 112, 100),
        ("GOPFBKB1", 250, 140, 112, 100), ("GUIMAPWC", 320, 260, 112, 100),
        ("GUISTBBB", 150, 240, 112, 100), ("GUIRLVL1", 150, 150, 112, 100),
        ("GUISTATS", 180, 250, 112, 100), ("GIITMH08", 180, 200, 112, 100),
        ("GMWDMMB0", 750, 80, 112, 100), ("GUICPORB", 180, 250, 112, 100),
        ("GUIHELP", 250, 140, 112, 100), ("GUDEATH0", 420, 20, 112, 100),
    ]
    dd = []
    for n, sx, sy, sw, sh in details_p:
        if n not in present:
            continue
        old, new = old_of(n), new_of(n)
        sx, sy = min(sx, max(0, old.width - sw)), min(sy, max(0, old.height - sh))
        oc = old.crop((sx, sy, sx + sw, sy + sh))
        nc = new.crop((sx * 4, sy * 4, (sx + sw) * 4, (sy + sh) * 4))
        holes = holes_of(n)
        o4 = _shade(_nearest(oc, 4), holes)
        n4 = _shade(nc, holes)
        tile = Image.new("RGB", (o4.width * 2 + 14, o4.height + 24), (22, 22, 26))
        ImageDraw.Draw(tile).text((4, 3), f"{n}  4x 1:1  box {sx},{sy} {sw}x{sh}  old x4 | new 4x",
                                  fill=(235, 235, 235))
        tile.paste(o4, (4, 20))
        tile.paste(n4, (10 + o4.width, 20))
        dd.append(tile)
    picks4 = ["STONSLOT-000", "STONSLOT-017", "STONSLOT-020", "CURSORS-000", "CURSORS-002",
              "CGEAR-000", "CGEAR-004", "GCOMMBTN-000", "GCOMMBTN-013", "GUISTBBC-000",
              "STONSLOT-026", "GBTNLRG-000", "GBTNLRG-002", "GBTNSTD-000",
              "CONTBOOK", "CONTCHST", "CONTALTR", "ABJURCG-000", "ABJURCG-015", "NECROCG-000",
              "CURSARW-000", "GBTNSCRL-005", "GCOMMSB-000"]
    for n in picks4:
        if n not in present:
            continue
        dd.append(_pair(n, old_of(n), new_of(n), 4))
    _shelf(dd, max_w=1900).save(sheets / "b2_details_4x.png")

    # 12. Edge check: all 54 panels, 24x24 source px at mid edges, old x4 vs new 4x.
    snippet = 24
    rows = []
    for n in mos:
        old, new = old_of(n), new_of(n)
        w, h = old.size
        spots = [("L", 0, h // 2 - snippet // 2), ("R", w - snippet, h // 2 - snippet // 2),
                 ("T", w // 2 - snippet // 2, 0), ("B", w // 2 - snippet // 2, h - snippet)]
        ts = []
        for label, x, y in spots:
            ob = old.crop((x, y, x + snippet, y + snippet))
            nb = new.crop((x * 4, y * 4, (x + snippet) * 4, (y + snippet) * 4))
            holes = holes_of(n)
            o = _shade(_nearest(ob, 4), holes)
            b = _shade(nb, holes)
            t = Image.new("RGB", (o.width * 2 + 8, o.height + 18), (22, 22, 26))
            ImageDraw.Draw(t).text((2, 2), f"{n} {label}", fill=(235, 235, 235))
            t.paste(o, (2, 16))
            t.paste(b, (6 + o.width, 16))
            ts.append(t)
        row = Image.new("RGB", (sum(t.width + 6 for t in ts) + 6, ts[0].height + 6), (22, 22, 26))
        x = 4
        for t in ts:
            row.paste(t, (x, 3))
            x += t.width + 6
        rows.append(row)
    W = max(r.width for r in rows)
    H = sum(r.height for r in rows[0:0]) + sum(r.height for r in rows) + 6
    page = Image.new("RGB", (W, H), (22, 22, 26))
    y = 3
    for r in rows:
        page.paste(r, (0, y))
        y += r.height
    page.save(sheets / "b2_edges.png")

    # 13. Hole panels: composite old/new 1x on checker + alpha old/new.
    hole_panels = [n for n in mos if holes_of(n)]
    ht = []
    for n in hole_panels:
        old, new = old_of(n), new_of(n)
        if old.size != new.size:
            pass
        new1 = new.resize(old.size, Image.BOX)
        o_comp = _nearest(_as_rgb(old, True), 1)
        n_comp = _nearest(_as_rgb(new1, True), 1)
        oa = _nearest(Image.fromarray(np.asarray(old)[..., 3], "L").convert("RGB"), 1)
        na = _nearest(Image.fromarray(np.asarray(new1)[..., 3], "L").convert("RGB"), 1)
        t = Image.new("RGB", (old.width * 2 + 12, old.height * 2 + 44), (22, 22, 26))
        d = ImageDraw.Draw(t)
        d.text((4, 3), f"{n}  old 1x | new 1x (BOX)  composite on checker", fill=(235, 235, 235))
        t.paste(o_comp, (4, 18))
        t.paste(n_comp, (8 + old.width, 18))
        d.text((4, 22 + old.height), "alpha old 1x | alpha new 1x (BOX)", fill=(235, 235, 235))
        t.paste(oa, (4, 38 + old.height))
        t.paste(na, (8 + old.width, 38 + old.height))
        ht.append(t)
    if ht:
        _shelf(ht, max_w=2400).save(sheets / "b2_holes_panels.png")

    # 14. Hole sprites at 4x: old x4 nearest | new 4x on checker.
    hp = []
    for n in ["CURSORS-000", "CURSORS-001", "CURSORS-002", "CGEAR-000", "CGEAR-004",
              "GCOMMBTN-000", "GCOMMBTN-013", "STONSLOT-017", "STONSLOT-035",
              "ABJURCG-000", "ABJURCG-020", "NECROCG-000", "INVBUT2-000",
              "STATES-000", "STATES-050", "FORM0-000", "STONITEM-000", "MAPICONS-000"]:
        if n not in present:
            continue
        hp.append(_pair(n, old_of(n), new_of(n), 4))
    _shelf(hp, max_w=2000).save(sheets / "b2_holes_sprites.png")

    total = 0
    nfiles = 0
    for p in sorted(sheets.glob("b2_*.png")):
        total += p.stat().st_size
        nfiles += 1
    print(f"second-batch review sheets in {sheets}: {nfiles} PNGs, {total / 1e6:.1f} MB")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="what", required=True)
    up = sub.add_parser("upscale")
    up.add_argument("--in", dest="indir", default="~/hd-exp/ui/1x")
    up.add_argument("--out", default="~/hd-exp/ui/4x")
    up.add_argument("--work", default="~/hd-exp/ui/work2")
    up.add_argument("--model", default="7b", choices=("7b", "3b"))
    up.add_argument("--seed", type=int, default=sc.SEED)
    up.add_argument("--crop", type=int, default=1152)
    up.add_argument("--overlap", type=int, default=128)
    up.add_argument("--pad", type=int, default=16)
    up.add_argument("--sigma", type=float, default=2.0)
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
