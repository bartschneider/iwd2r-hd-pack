#!/usr/bin/env python3
"""Upscale the IWD2 interface's third (last) batch (issue #46): folders
`3-start`, `7-loading`, `4-items`, `5-spells` and the three world maps
`WMAP1`-`WMAP3`, 4x with SeedVR2 7B INT8 + `pst`.

    python3 pipeline/ui_third_batch_seedvr2.py upscale \
        --in ~/hd-exp/ui/1x --out ~/hd-exp/ui/4x --work ~/hd-exp/ui/work3
    python3 pipeline/ui_third_batch_seedvr2.py sheets \
        --in ~/hd-exp/ui/1x --out4x ~/hd-exp/ui/4x --sheets pack/review/ui

Same recipe as batches 1 and 2 (`pipeline/ui_upscale_seedvr2.py`,
`pipeline/ui_second_batch_seedvr2.py`):
SeedVR2 7B INT8 (lanczos x4, euler/simple 1 step, cfg 1.0, denoise 1.0, tile
512/128, colour correction none), PST `true_colours` (sigma 2.0 source px) on
the padded pair, mirror-pad 16 px around panels / sheets, overlapping grid
crops (crop 1152 / overlap 128), alpha for RGBA holes = 1x coverage mask
bicubic x4.

Third-batch specifics:
* Big screens/panels (3-start, 7-loading, WMAP1-3): one picture each,
  mirror-pad 16 px, overlapping crops if larger than one crop.
* BAM pictures (NAME-000 ...): grouped by BAM set and shelf-packed into
  sheets of whole sets in frame order, each cell padded 8 px; state/animation
  sets stay whole in one sheet.
* Item icons (4-items): the two pictures of one item (bag and dragged, frames
  000 and 001) are one set and stay together in ONE sheet so they match; small
  and large icons share the same sheet layout. Padded with each icon's own
  edge colour (holes=yes) — the flat colour is the median RGB of the opacity
  boundary ring, so the silhouette edge gets no rim. RGB under holes is the
  extractor's nearest-colour fill; alpha is the 1x mask bicubic x4.
* Spell pictures (5-spells): same sheets / own edge colour padding.
* `3-start/START.png` was already done in batch 1 (`pack/ui/START.HDM`); it is
  left untouched and skipped here.
"""
from __future__ import annotations

import argparse
import csv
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
    picture_metrics, upscale_padded, _nearest, _checker, _over, _as_rgb, _shelf,
)
from ui_second_batch_seedvr2 import (  # noqa: E402
    BUTTON_PAD, SHEET_MAX_W, SHEET_MAX_H, SHEET_MAX_AREA,
    edge_colour, sheet_cell, layout_sheets, build_sheet, is_mos,
    _pair, _shade, _over_dark,
)
from area_upscale_seedvr2 import sha256_file  # noqa: E402

BATCH3_FOLDERS = ("3-start", "7-loading", "4-items", "5-spells")
MAP_NAMES = ("WMAP1", "WMAP2", "WMAP3")
# 3-start/START.png is in batch 1 (pack/ui/START.HDM); don't touch it.
ALREADY_DONE = {"START"}

# Upscale order requested in #46: start -> loading -> items -> spells -> maps.
GROUPS = [
    ("start", ("3-start",)),
    ("loading", ("7-loading",)),
    ("items", ("4-items",)),
    ("spells", ("5-spells",)),
    ("maps", ("6-maps",)),
]


def in_group(row: dict, folders: tuple[str, ...], name: str) -> bool:
    folder = row["file"].split("/")[0]
    if folder == "6-maps":
        return name in MAP_NAMES and "6-maps" in folders
    return folder in folders


def third_batch_rows(table: dict) -> list[dict]:
    out = []
    for name, row in table.items():
        folder = row["file"].split("/")[0]
        selected = (
            folder in BATCH3_FOLDERS
            and name not in ALREADY_DONE
        ) or (folder == "6-maps" and name in MAP_NAMES)
        if selected:
            out.append({"name": name, "row": row, "folder": folder})
    return out


def group_rows(rows: list[dict], folders: tuple[str, ...]) -> list[dict]:
    return [b for b in rows if in_group(b["row"], folders, b["name"])]


def grouped_sets(bams: list[dict]) -> tuple[list[str], dict[str, list[str]]]:
    """BAM base groups in ui.csv first-appearance order, frames sorted."""
    sets_by_base: dict[str, list[str]] = defaultdict(list)
    for b in bams:
        base = re.sub(r"-\d{3}$", "", b["name"])
        sets_by_base[base].append(b["name"])
    order = list(sets_by_base)
    for base in order:
        sets_by_base[base].sort(key=lambda x: int(x.rsplit("-", 1)[1]))
    return order, sets_by_base


def cmd_upscale(args) -> int:
    indir, outdir, work = Path(args.indir), Path(args.out), Path(args.work)
    outdir.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    table = load_table(indir)
    batch = third_batch_rows(table)
    print(f"third batch: {len(batch)} new pictures, "
          f"{sum(int(b['row']['width']) * int(b['row']['height']) for b in batch) / 1e6:.3f} MP at 1x "
          f"(SKIP START: done in batch 1)", flush=True)
    for slug, folders in GROUPS:
        g = group_rows(batch, folders)
        print(f"  {slug:8} {len(g):5} pictures "
              f"{sum(int(b['row']['width']) * int(b['row']['height']) for b in g) / 1e6:.3f} MP", flush=True)

    runs_path = work / "runs.json"
    runs = json.loads(runs_path.read_text()) if runs_path.exists() else {}
    log: list = []
    all_sheets: list = []
    t_start = time.time()
    metrics: dict = {}
    holes_of = lambda n: table[n]["holes"] == "yes"

    for slug, folders in GROUPS:
        rows = group_rows(batch, folders)
        panels = [b for b in rows if is_mos(b["name"], b["row"])]
        bams = [b for b in rows if not is_mos(b["name"], b["row"])]
        print(f"\n=== {slug}: {len(panels)} panels, {len(bams)} BAM pictures", flush=True)

        # ---- panels / screens (one picture each)
        for b in panels:
            n = b["name"]
            src = load_rgba(indir, table, n)
            holes = holes_of(n)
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
            m.update({"kind": "panel", "group": slug, "folder": b["folder"],
                      "size_1x": [w, h], "size_4x": [w * SCALE, h * SCALE],
                      "holes": holes, "mirror_pad_px": pad, "wall_s": round(wall, 2),
                      "pack_diff": round(pack_diff(rgba4, src, holes), 3),
                      "sha256": sha256_file(out_path)})
            metrics[n] = m
            print(f"[panel] {n}: {w}x{h} -> {w * SCALE}x{h * SCALE} MAE {m['mae_1x']} "
                  f"PSNR {m['psnr_1x']} pack_diff {m['pack_diff']} ({wall:.1f}s)", flush=True)
            (work / "runs.json").write_text(json.dumps(runs, indent=1))
            (work / "metrics.json").write_text(json.dumps(metrics, indent=1))

        # ---- BAM sets -> sheets
        if not bams:
            continue
        ordered, sets_by_base = grouped_sets(bams)
        imgs: dict[str, np.ndarray] = {}
        for base in ordered:
            for n in sets_by_base[base]:
                imgs[n] = load_rgba(indir, table, n)
        sets = [(base, sets_by_base[base], {}) for base in ordered]
        sheets = layout_sheets(sets, imgs, holes_of, BUTTON_PAD)
        for s in sheets:
            s["name"] = f"{slug}_{s['name']}"
        sheet_records = [{
            "name": s["name"], "group": slug, "W": s["W"], "H": s["H"],
            "sets": sorted({re.sub(r"-\d{3}$", "", it[0]) for it in s["items"]}),
            "cells": [it[0] for it in s["items"]],
        } for s in sheets]
        all_sheets.extend(sheet_records)
        (work / "sheets.json").write_text(json.dumps(all_sheets, indent=1))
        # Every set must land in one sheet.
        seen: dict[str, set[str]] = defaultdict(set)
        for s in sheets:
            for n, *_ in s["items"]:
                seen[re.sub(r"-\d{3}$", "", n)].add(s["name"])
        split = {b: v for b, v in seen.items() if len(v) > 1}
        assert not split, f"sets split across sheets: {split}"
        print(f"{slug} BAM sheets: {len(sheets)} for {len(ordered)} sets, "
              f"areas {[round(s['W'] * s['H'] / 1e6, 3) for s in sheets]} MP", flush=True)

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
                h_ = ch - 2 * BUTTON_PAD
                w_ = cw - 2 * BUTTON_PAD
                p2 = BUTTON_PAD * SCALE
                tile = big[y * SCALE:(y + ch) * SCALE, x * SCALE:(x + cw) * SCALE]
                rgb4 = tile[p2:p2 + h_ * SCALE, p2:p2 + w_ * SCALE]
                src_rgba = imgs[n]
                holes = holes_of(n)
                if holes:
                    rgba4 = np.dstack([rgb4, alpha4_smooth(src_rgba[..., 3], args)])
                else:
                    rgba4 = rgb4
                out_path = outdir / f"{n}.png"
                Image.fromarray(rgba4, "RGBA" if holes else "RGB").save(out_path)
                m = picture_metrics(rgba4, src_rgba, holes)
                m.update({"kind": "sheet_cell", "group": slug, "folder": table[n]["file"].split("/")[0],
                          "size_1x": [w_, h_], "size_4x": [w_ * SCALE, h_ * SCALE],
                          "holes": holes, "sheet": s["name"],
                          "set": re.sub(r"-\d{3}$", "", n),
                          "cell_pad_px": BUTTON_PAD,
                          "pad_mode": "edge_colour" if holes else "mirror",
                          "pack_diff": round(pack_diff(rgba4, src_rgba, holes), 3),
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
        "selection": {"folders": list(BATCH3_FOLDERS), "maps": list(MAP_NAMES),
                      "skipped_already_done": sorted(ALREADY_DONE),
                      "new_pictures": len(batch),
                      "new_mp_1x": round(sum(int(b["row"]["width"]) * int(b["row"]["height"]) for b in batch) / 1e6, 3)},
        "recipe": {"model": sc.MODELS[args.model], "vae": sc.VAE, "scale": SCALE,
                   "seed": args.seed, "steps": 1, "cfg": 1.0, "sampler": "euler",
                   "scheduler": "simple", "denoise": 1.0, "pre_resize": "lanczos x4",
                   "vae_tile": args.vae_tile, "vae_overlap": args.vae_overlap,
                   "color_correction": "none",
                   "post": f"pst true_colours sigma={args.sigma}" if args.sigma > 0 else "none",
                   "sigma": args.sigma, "mirror_pad_px": args.pad,
                   "cell_mirror_pad_px": BUTTON_PAD, "alpha_resize": args.alpha_resize,
                   "crop_px": args.crop, "overlap_px": args.overlap,
                   "hole_pad": "own edge colour (median RGB of opacity boundary ring)"},
        "timing": {"total_wall_s": round(total_wall, 1),
                   "inference_fresh_s": round(sum(r["elapsed_s"] for r in fresh), 1) if fresh else 0,
                   "inference_fresh_n": len(fresh),
                   "mean_run_s": round(float(np.mean([r["elapsed_s"] for r in fresh])), 1) if fresh else None},
        "pictures": metrics,
        "sheets": all_sheets,
        "runs": runs,
    }
    (work / "metrics_summary.json").write_text(json.dumps(summary, indent=1))
    print(json.dumps({"timing": summary["timing"]}, indent=1), flush=True)
    return 0


# ---------------------------------------------------------------- review sheets

def cmd_sheets(args) -> int:
    indir, out4x, sheets = Path(args.indir), Path(args.out4x), Path(args.sheets)
    sheets.mkdir(parents=True, exist_ok=True)
    table = load_table(indir)
    batch = third_batch_rows(table)
    rows = batch
    present = [b["name"] for b in rows if (out4x / f"{b['name']}.png").exists()]
    if not present:
        raise SystemExit(f"no third-batch 4x pictures in {out4x}")
    present_set = set(present)
    folder_of = {b["name"]: b["folder"] for b in rows}
    holes_of = lambda n: table[n]["holes"] == "yes"
    mos = [n for n in present if is_mos(n, table[n])]
    bam = [n for n in present if not is_mos(n, table[n])]

    def old_of(n):
        return Image.open(indir / table[n]["file"]).convert("RGBA" if holes_of(n) else "RGB")

    def new_of(n):
        return Image.open(out4x / f"{n}.png").convert("RGBA" if holes_of(n) else "RGB")

    def folder_names(folder, names=None):
        if names is None:
            return [n for n in present if folder_of.get(n) == folder]
        return [n for n in names if folder_of.get(n) == folder and n in present_set]

    def by_set(base):
        return sorted((n for n in bam if n == base or n.startswith(base + "-")),
                      key=lambda x: int(x.rsplit("-", 1)[1]) if "-" in x else 0)

    items = folder_names("4-items")
    spells = folder_names("5-spells")
    start_panels = folder_names("3-start", mos)
    loading_panels = folder_names("7-loading", mos)
    map_panels = folder_names("6-maps", mos)
    start_bam = folder_names("3-start", bam)
    loading_bam = folder_names("7-loading", bam)

    # 1. All 3-start panels at actual 1x, old next to new 1x BOX.
    tiles = [_pair(n, old_of(n), new_of(n), 1) for n in start_panels]
    _shelf(tiles, max_w=2400).save(sheets / "b3_start_screens_1x_pairs.png")

    # 2. Representative 2x logical rectangles of start screens.
    crops_start = [
        ("GUICHP0B", 60, 40, 240, 140), ("GUICHP0B", 400, 300, 240, 140),
        ("GUISRSVB", 280, 150, 240, 140), ("GCGPARTY", 300, 240, 240, 140),
        ("GPMO10", 80, 350, 240, 140), ("GUICARBB", 450, 100, 240, 140),
        ("GUICGB", 300, 420, 240, 140), ("STARTN", 240, 100, 240, 140),
        ("GUIMOVB", 450, 120, 240, 140), ("GMPVCHRB", 160, 180, 240, 140),
        ("GUIABB", 140, 160, 240, 140), ("GUIFEAT", 140, 160, 240, 140),
    ]
    t2 = []
    for n, x, y, w, h in crops_start:
        if n not in present_set:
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
    _shelf(t2, max_w=1300).save(sheets / "b3_start_2x_crops.png")

    # 3. Start hole panels: composite on checker old 1x vs new 1x, plus alpha.
    hole_start = [n for n in start_panels if holes_of(n)]
    ht = []
    for n in hole_start:
        old, new = old_of(n), new_of(n)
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
        _shelf(ht, max_w=2400).save(sheets / "b3_start_holes_panels.png")

    # 4. Start button state sets and movie-character frames at 2x.
    sb = []
    for base in ("GBTNLRG3", "MMTRCHB"):
        sb += [_pair(n, old_of(n), new_of(n), 2) for n in by_set(base) if n in present_set]
    _shelf(sb, max_w=2600).save(sheets / "b3_start_buttons_2x.png")

    # 5. All loading panels at actual 1x.
    tiles = [_pair(n, old_of(n), new_of(n), 1) for n in loading_panels]
    _shelf(tiles, max_w=2400).save(sheets / "b3_loading_screens_1x_pairs.png")

    # 6. Representative 2x crops of loading screens.
    crops_loading = [
        ("GPROGBAR", 280, 150, 240, 140), ("GTRCDBG", 300, 200, 240, 140),
        ("LOAD1000", 300, 60, 240, 140), ("LOAD3000", 260, 120, 240, 140),
        ("LOAD5000", 400, 200, 240, 140), ("LOAD6050", 120, 80, 240, 140),
        ("LOAD6300", 300, 180, 240, 140), ("LOAD4100", 200, 200, 240, 140),
        ("GTRBPBG", 200, 5, 240, 50), ("GTRCDREQ", 40, 40, 180, 100),
        ("GTRSPBG", 20, 20, 120, 50), ("LOAD2000", 380, 180, 240, 140),
    ]
    t2 = []
    for n, x, y, w, h in crops_loading:
        if n not in present_set:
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
    _shelf(t2, max_w=1300).save(sheets / "b3_loading_2x_crops.png")

    # 7. Loading RGBA panels and animated sprites at 4x / 2x on checker.
    lh = []
    for n in ["GTRBPBAR", "GTRSPBAR", "GTRSPSK", "GTRSPSK2", "GTRBPCAP", "GTRSPCAP"]:
        if n not in present_set:
            continue
        sc_ = 1 if n in ("GTRBPBAR",) else (2 if n == "GTRSPBAR" else 4)
        lh.append(_pair(n, old_of(n), new_of(n), sc_))
    for base in ("SKULANIM", "GTREAS02"):
        lh += [_pair(n, old_of(n), new_of(n), 4) for n in by_set(base) if n in present_set]
    _shelf(lh, max_w=2000).save(sheets / "b3_loading_holes_sprites.png")

    # ---------------- items
    item_present = set(items)

    def item_set_tile(base, scale=2):
        """The bag (000) and dragged (001) pictures of one item side by side."""
        ns = [n for n in by_set(base) if n in item_present]
        if not ns:
            return None
        ts = [_pair(n, old_of(n), new_of(n), scale, note=("bag" if len(ns) == 2 and n.endswith("-000")
                                                          else "dragged" if len(ns) == 2 and n.endswith("-001")
                                                          else None)) for n in ns]
        w = sum(t.width for t in ts) + 8 * (len(ts) - 1)
        h = max(t.height for t in ts)
        out = Image.new("RGB", (w, h), (22, 22, 26))
        x = 0
        for t in ts:
            out.paste(t, (x, 0))
            x += t.width + 8
        return out

    def pick_item_sets(bases, limit=40):
        out = []
        for base in bases:
            if base in item_present or any(n.startswith(base + "-") for n in item_present):
                out.append(base)
            if len(out) >= limit:
                break
        return out

    # 8. Selected bag+dragged pairs at native 4x.
    pair_picks = [
        "I2HAXE", "IAX1HM0", "ISW1H01", "ISW2H01", "IBOW01", "IDAGG01", "IMACEAR",
        "IHALB01", "IARMCM1", "IRING01", "IAMUL01", "IBELT01", "IBOOT01",
        "IHELM00", "IPOTN01", "IWAND02", "ISCRL02", "IBOOK01", "IKEY01",
        "IMISC01", "IMISC16", "IMISC50", "IGENAD", "IGBAG", "ISHAPE1",
        "GHALB01", "GCHAN01", "GCLCK01", "GSHLD03",
    ]
    pair_picks = [b.strip() for b in pair_picks if b.strip()]
    pt = []
    for base in pair_picks:
        ns = [n for n in by_set(base) if n in item_present]
        if len(ns) == 2:
            t = item_set_tile(base, 4)
            if t is not None:
                pt.append(t)
        if len(pt) >= 12:
            break
    _shelf(pt, max_w=1900).save(sheets / "b3_items_pairs_4x.png")

    # 9-11. Thematic item sets at 2x (bag+dragged kept together).
    weapons_bases = [
        "GAX1H01", "GBLUN01", "GBOW01", "GBULL01", "GDAGG01", "GDART01", "GHAMM01",
        "GSLNG01", "GSPER01", "GSTAF01", "GSW1H01", "GSW2H01", "GXBOW01", "GBOLT01",
        "PINCERS", "PPAW", "WPAW", "FIST", "DPAW", "I2HAXE", "IAROW01", "IAX01",
        "IAX1H01", "IAX1HM0", "IBOW01", "IBOLT01", "ICLUB01", "ICLUBB1", "IDAGG01",
        "IDARTAT", "IDARTB1", "IHALB01", "IHAMM01", "IHARP", "IMACEAR", "IMACEB1",
        "IMAUL", "IMSTRB1", "IPBLADE", "ISLNG01", "ISPER01", "ISTAF01", "ISW1H01",
        "ISW2H01", "IXAIN", "IXBOWH01",
    ]
    armor_bases = [
        "GAMUL02", "GAROW01", "GBELT01", "GBOOT01", "GBRAC01", "GBRAC06", "GCHAN01",
        "GCLCK01", "GCLCK02", "GHELM01", "GHIDEBEE", "GHIDEUMB", "GLEAT01",
        "GSHLD01", "GSHLD03", "GSHLD05", "GSHLD08", "GRING01", "GYETI",
        "IARMCB1", "IARMCM1", "IARMHB1", "IARMLM0", "IAROW01", "IBELT01", "IBOOT01",
        "IBRAC01", "ICHAN01", "ICLCK01", "IHALB01", "IHELM00", "IHIDE01", "ILEAT01",
        "IRING01", "IROBEAC", "ISHLD01", "ISPER01",
    ]
    misc_bases = [
        "GPOTN01", "GSCRL01", "GWAND01", "GBOOK01", "GGEM01", "GSACK01", "GPLAT01",
        "GMISC01", "GMISC54", "GMISC62", "GMISC79", "GMISC80", "GHALB01", "GTREAS01",
        "GCHAN01", "GCLCK01", "IPOTN01", "IPOTN10", "IPOTN20", "IPOTN30", "IPOTN40",
        "IPOTN50", "ISCRL02", "IWAND02", "IWAND20", "IBOOK01", "IBOOK02", "IKEY01",
        "IKEYBC", "IMISC01", "IMISC16", "IMISC50", "IGBAG", "ISCIMITA", "ISHAPE1",
        "ISHAPE2", "SPPR103A", "SPWI101A", "SPWI115B", "IMMMETE",
    ]
    for fname, bases, lim in (
        ("b3_items_weapons_2x.png", weapons_bases, 44),
        ("b3_items_armor_2x.png", armor_bases, 38),
        ("b3_items_misc_2x.png", misc_bases, 42),
    ):
        picks = pick_item_sets(bases, lim)
        seen_p = set()
        ts = []
        for base in picks:
            if base in seen_p:
                continue
            seen_p.add(base)
            t = item_set_tile(base, 2)
            if t is not None:
                ts.append(t)
        _shelf(ts, max_w=2600).save(sheets / fname)

    # 12. All single-frame item pictures at 2x.
    single_bases = []
    for n in items:
        base = re.sub(r"-\d{3}$", "", n)
        ns = [x for x in by_set(base) if x in item_present]
        if len(ns) == 1 and base not in single_bases:
            single_bases.append(base)
    ts = [_pair(n, old_of(n), new_of(n), 2) for base in single_bases for n in by_set(base) if n in item_present]
    _shelf(ts, max_w=2600).save(sheets / "b3_items_singles_2x.png")

    # 13. Item edge/hole check at native 4x on checker.
    pick_items = [
        "I2HAXE-000", "IAX01-001", "IAX01-000", "ISW1H01-001", "ISW1H01-000",
        "IBOW01-000", "IDAGG01-001", "IDAGG01-000", "IPOTN01-001", "IPOTN01-000",
        "IRING01-001", "IRING01-000", "IARMCM1-001", "IARMCM1-000", "IGBAG-000",
        "IMISC16-000", "ISHAPE1-000", "IKEY01-000", "GCLCK01-000", "GSHLD03-000",
        "SPWI115B-000", "DPAW-000", "FIST-000", "GLEAT01-000",
    ]
    hp = [_pair(n, old_of(n), new_of(n), 4) for n in pick_items if n in item_present]
    _shelf(hp, max_w=2000).save(sheets / "b3_items_holes_4x.png")

    # ---------------- spells
    def spell_bases_for(prefixes):
        out = []
        for n in spells:
            base = re.sub(r"-\d{3}$", "", n)
            if any(base.startswith(p) for p in prefixes):
                out.append(base)
        return list(dict.fromkeys(out))

    for fname, prefixes in (
        ("b3_spells_wizard_2x.png", ("SPWI",)),
        ("b3_spells_priest_2x.png", ("SPPR",)),
        ("b3_spells_innate_misc_2x.png", ("SPIN", "SPLN", "IMISC", "IHUM", "IMOON")),
    ):
        ts = []
        for base in spell_bases_for(prefixes):
            for n in by_set(base):
                if n in present_set:
                    ts.append(_pair(n, old_of(n), new_of(n), 2))
        _shelf(ts, max_w=2600).save(sheets / fname)

    # 16. Spell detail crops at native 4x (incl. hole sprites on checker).
    spell_holes = [n for n in spells if holes_of(n)]
    spell_nonholes = [n for n in spells if not holes_of(n)]
    picks_sp = (spell_nonholes[:10] + spell_holes)
    if len(picks_sp) > 18:
        step = max(1, len(spell_holes) // 8)
        picks_sp = spell_nonholes[:10] + spell_holes[::step][:8]
    hp = [_pair(n, old_of(n), new_of(n), 4) for n in picks_sp if n in present_set]
    _shelf(hp, max_w=2000).save(sheets / "b3_spells_details_4x.png")

    # ---------------- world maps
    tiles = [_pair(n, old_of(n), new_of(n), 1) for n in map_panels]
    _shelf(tiles, max_w=1400).save(sheets / "b3_world_maps_1x_pairs.png")

    mt = []
    for n in map_panels:
        old, new = old_of(n), new_of(n)
        for sx, sy, sw, sh in ((180, 80, 160, 100), (430, 220, 160, 100)):
            sx = min(sx, max(0, old.width - sw))
            sy = min(sy, max(0, old.height - sh))
            oc = old.crop((sx, sy, sx + sw, sy + sh))
            nc = new.crop((sx * 4, sy * 4, (sx + sw) * 4, (sy + sh) * 4))
            o2 = _nearest(oc, 2)
            n2 = nc.resize((sw * 2, sh * 2), Image.BOX)
            t = Image.new("RGB", (o2.width * 2 + 14, o2.height + 22), (22, 22, 26))
            ImageDraw.Draw(t).text((4, 3), f"{n}  crop {sx},{sy} {sw}x{sh}  2x: old nearest x2 | new 4x->2x BOX",
                                   fill=(235, 235, 235))
            t.paste(o2, (4, 18))
            t.paste(n2, (10 + o2.width, 18))
            mt.append(t)
        for sx, sy, sw, sh in ((260, 130, 64, 48), (380, 250, 64, 48)):
            sx = min(sx, max(0, old.width - sw))
            sy = min(sy, max(0, old.height - sh))
            oc = old.crop((sx, sy, sx + sw, sy + sh))
            nc = new.crop((sx * 4, sy * 4, (sx + sw) * 4, (sy + sh) * 4))
            o4 = _nearest(oc, 4)
            n4 = nc
            t = Image.new("RGB", (o4.width * 2 + 14, o4.height + 22), (22, 22, 26))
            ImageDraw.Draw(t).text((4, 3), f"{n}  4x box {sx},{sy} {sw}x{sh}: old x4 | new 4x",
                                   fill=(235, 235, 235))
            t.paste(o4, (4, 18))
            t.paste(n4, (10 + o4.width, 18))
            mt.append(t)
    _shelf(mt, max_w=1900).save(sheets / "b3_world_maps_details.png")

    # 19. Edge check: all 78 batch-3 panels, 24x24 source px at mid edges, old x4 vs new 4x.
    snippet = 24
    edge_rows = []
    for n in start_panels + loading_panels + map_panels:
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
        edge_rows.append(row)
    W = max(r.width for r in edge_rows)
    H = sum(r.height for r in edge_rows) + 6
    page = Image.new("RGB", (W, H), (22, 22, 26))
    y = 3
    for r in edge_rows:
        page.paste(r, (0, y))
        y += r.height
    page.save(sheets / "b3_edges.png")

    total = 0
    nfiles = 0
    for p in sorted(sheets.glob("b3_*.png")):
        total += p.stat().st_size
        nfiles += 1
    print(f"third-batch review sheets in {sheets}: {nfiles} PNGs, {total / 1e6:.1f} MB")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="what", required=True)
    up = sub.add_parser("upscale")
    up.add_argument("--in", dest="indir", default="~/hd-exp/ui/1x")
    up.add_argument("--out", default="~/hd-exp/ui/4x")
    up.add_argument("--work", default="~/hd-exp/ui/work3")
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
