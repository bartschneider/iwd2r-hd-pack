#!/usr/bin/env python3
"""Runtime-palette reassessment of the canonical-head review + portrait-anchored head test.

Follow-up to the canonical-head arm (pipeline/sprite_head_canon.py, PR #14).
The PR #14 sheets rendered the human fighter in the raw BAM false-colour key
palette (green/yellow/magenta), so the visual judgement was made in colours the
game never displays.  This script:

1. Derives the real runtime palette of the male human fighter with the HMF_L
   portrait from the IWD2 engine data (read-only game install):
     * MPALETTE.BMP (12 x 120 master palette) is the colour-ramp source for
       CVidPalette::SetRange (CVidPalette.cpp:841: p + 12*range + 4, 12 entries
       taken from master column 0..11 at row = range value).
     * CScreenCreateChar::ResetColorsPanel (CScreenCreateChar.cpp:1545) sets
       metal=30, leather=23, armor=30 and looks the portrait up in PORTCOLR
       (2DA): HMF_L -> SKIN 84, HAIR 0, MAJOR 66, MINOR 27.  The fallback
       defaults without a PORTCOLR match are metal=30, minor=39, main=41,
       skin=12, leather=23, armor=30, hair=0.
     * CVidPalette::CalculateSubRanges (CVidPalette.cpp:617) regenerates
       entries 88..255 as pairwise averages of adjacent runtime ranges; those
       entries are NOT fixed colours and change whenever a range changes.
   Two runtime palettes are built: `hmf_l` (portrait-matched, primary) and
   `default_fallback` (no portrait match).

2. Re-renders the PR #14 canonical-head sheets in both runtime palettes
   (palette-indexed assets -> runtime palette; plus runtime-coloured contact
   strips and a single-range SetRange sheet), and audits the source head
   pixels (size, palette-index/colour counts, block composition) for an honest
   judgement of what the canonical head can claim.

3. Runs a portrait-anchored head test: downscales the HMF_L portrait face
   (and the game's 42x42 HMF_S thumbnail) to each facing's head-core bbox and
   maps it into the sprite palette (per source block, plus a tone-compressed
   repaint variant).  Outputs a review sheet (`portrait_head_test.png`), a
   full-sprite fit sheet at 1x/1.5x (`portrait_head_fit.png`) and metrics.

Inputs are read-only: the game install (`~/.local/share/iwd2r/game`), the
scratch sprite-pilot tree (`~/hd-exp/sprite-pilot`; game-derived art never
enters git except small review sheets under `pack/review/`).

Usage:
  ~/hd-exp/venv/bin/python pipeline/sprite_head_reassessment.py \
      --out ~/hd-exp/sprite-pilot/head-reassessment-metrics.json \
      --review-dir ~/hd-exp/sprite-pilot/head-reassessment/sheets \
      --pack-review-dir pack/review/sprite-pilot-1/head-reassessment
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.spatial import cKDTree
from skimage.color import deltaE_ciede2000, rgb2lab

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sprite_face as sf
import sprite_head_canon as shc
import sprite_palette as sp
from ie.bmp import decode_bmp
from ie.key import GameData

CREATURE = "human_fighter_axe"
ACTIONS = (("walk", 10), ("attack", 14))
DIRS = range(9)
CH = CW = 80
RANGE_NAMES = list(sp.RANGE_NAMES)

# CVidPalette.h constants used by the two palettes (range order 0..6 =
# metal, minor_cloth, main_cloth, skin, leather, armor, hair).
CONST_NAMES = {
    0: "HAIR_BLACK",
    12: "SKIN_PINK",
    23: "LEATHER_DK_BROWN",
    27: "METAL_SILVER",
    30: "METAL_IRON",
    39: "CLOTH_DK_BROWN_1",
    41: "CLOTH_DK_BROWN_2",
    66: "CLOTH_BLACK",
    84: "SKIN_HARDY",
}

# Source anchors (iwd2r C++), recorded in the metrics and report.
SOURCE_ANCHORS = {
    "master_palette": "CInfGame.cpp:729 m_rgbMasterBitmap(CResRef(\"MPALETTE\"), FALSE, 24); CInfGame.cpp:12224 GetMasterBitmap()",
    "set_range": "CVidPalette.cpp:841 CVidPalette::SetRange(nRange, nValue, bmpMasterPalette): RGBQUAD* pTmpPalette = m_pPalette + 12 * nRange + 4; 12 entries from master.GetPixelColor(nIndex=0..11, nValue)",
    "sub_ranges": "CVidPalette.cpp:617 CalculateSubRanges(): entries 88..255 are pairwise averages of runtime range columns (regenerated in RealizeRange when !m_bSubRangesCalculated or effects are active)",
    "char_palette": "CGameAnimationTypeCharacter.cpp:491-503 SetRange for 7 ranges when m_falseColor; CVidPalette.h:10-17 range order METAL 0, MINOR_CLOTH 1, MAIN_CLOTH 2, SKIN 3, LEATHER 4, ARMOR 5, HAIR 6",
    "char_defaults": "CScreenCreateChar.cpp:4431-4437 m_colors = {30, 39, 41, 12, 23, 30, 0}; CScreenCreateChar.cpp:1545-1600 ResetColorsPanel: metal=30, minor=portcolr MINOR, main=portcolr MAJOR, skin=portcolr SKIN, leather=23, armor=30, hair=portcolr HAIR; fallback without portrait match = {30,39,41,12,23,30,0}",
}


def _font(size=12):
    try:
        return ImageFont.load_default(size=size)
    except Exception:
        return ImageFont.load_default()


def _wrap(draw, text, font, max_w):
    words = text.split()
    lines, cur = [], ""
    for w in words:
        cand = (cur + " " + w).strip()
        if draw.textlength(cand, font=font) <= max_w or not cur:
            cur = cand
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(p: Path) -> str:
    return sha256_bytes(Path(p).read_bytes())


# ----------------------------------------------------------- runtime palette

def calculate_subranges(palette: np.ndarray) -> np.ndarray:
    """Emulate CVidPalette::CalculateSubRanges (CVidPalette.cpp:617)."""
    p = np.asarray(palette, dtype=np.int32).copy()
    d = 88
    for v1 in range(6):
        for v2 in range(v1, 6):
            for j in range(8):
                a = p[6 + 12 * v1 + j]
                b = p[6 + 12 * (v2 + 1) + j]
                p[d, 0] = (int(a[0]) + int(b[0])) // 2
                p[d, 1] = (int(a[1]) + int(b[1])) // 2
                p[d, 2] = (int(a[2]) + int(b[2])) // 2
                d += 1
    assert d == 256
    return p.astype(np.uint8)


def build_runtime_palette(key_palette: np.ndarray, master: np.ndarray,
                          values: list[int]) -> np.ndarray:
    """Apply SetRange(r, values[r], master) for r=0..6, then CalculateSubRanges."""
    p = np.asarray(key_palette, dtype=np.int32).copy()
    for r, v in enumerate(values):
        p[4 + 12 * r:16 + 12 * r] = master[int(v), :12]
    return calculate_subranges(p)


def parse_portcolr(game: GameData) -> dict:
    """Read PORTCOLR (2DA, type 1012) from the install and parse rows."""
    kr = game.resources.get(("PORTCOLR", 1012))
    if kr is None:
        raise RuntimeError("PORTCOLR resource missing from CHITIN.KEY")
    raw = game.biff(kr.bif_index).read(kr.locator)
    lines = raw.decode("latin-1").splitlines()
    columns = [c.strip() for c in lines[2].split("\t") if c.strip()]
    rows = {}
    for line in lines[3:]:
        parts = [c.strip() for c in line.split("\t")]
        if not parts or not parts[0]:
            continue
        vals_raw = [c for c in parts[1:] if c != ""]
        if len(vals_raw) < len(columns):
            continue
        rows[parts[0].upper()] = {columns[i]: int(vals_raw[i]) for i in range(len(columns))}
    return {
        "resource": "PORTCOLR (2DA, key type 1012)",
        "sha256": sha256_bytes(raw),
        "columns": columns,
        "hmf_l": rows["HMF_L"],
        "rows": len(rows),
    }


def load_runtime_inputs(game_dir: str, samples: Path):
    game = GameData(game_dir)
    master_res = game.load("MPALETTE.BMP")
    master_img = decode_bmp(master_res.data)
    master = master_img.pixels[:, :, :3]
    key_palette = sp.load_palette(samples / "palettes" / "CDMB1G11.pal")
    portcolr = parse_portcolr(game)

    row = portcolr["hmf_l"]
    values_hmf = [30, row["MINOR"], row["MAJOR"], row["SKIN"], 23, 30, row["HAIR"]]
    values_default = [30, 39, 41, 12, 23, 30, 0]

    # Sanity: the engine algorithm reproduces the raw precomputed subranges of
    # the exported BAM key palette within +-1 per channel (the BAM palette has
    # its own precomputed table; the engine recomputes from live ranges).
    calc_key = calculate_subranges(key_palette)
    diff = np.abs(calc_key[88:].astype(np.int32) - key_palette[88:].astype(np.int32))
    sub_check = {
        "raw_bam_subrange_entries": int(256 - 88),
        "exact_entries": int(np.all(diff == 0, axis=1).sum()),
        "within_1_per_channel_entries": int(np.all(diff <= 1, axis=1).sum()),
        "max_abs_channel_diff": int(diff.max()),
    }

    rth = build_runtime_palette(key_palette, master, values_hmf)
    rdef = build_runtime_palette(key_palette, master, values_default)

    def describe(values, palette):
        return {
            "values": [int(v) for v in values],
            "range_values": {
                RANGE_NAMES[r]: {
                    "value": int(values[r]),
                    "constant": CONST_NAMES.get(int(values[r]), ""),
                    "ramp_light_to_dark_rgb": [
                        [int(x) for x in palette[4 + 12 * r + j]] for j in range(12)
                    ],
                }
                for r in range(7)
            },
            "derived_subranges_sample_224_231_rgb": [
                [int(x) for x in palette[i]] for i in range(224, 232)
            ],
        }

    info = {
        "master_palette": {
            "resource": "MPALETTE.BMP",
            "source": master_res.source,
            "size": [int(master_img.width), int(master_img.height)],
            "bit_count": int(master_img.bit_count),
            "sha256": sha256_bytes(master_res.data),
            "layout": "row = range value 0..119 (top-down), column = 0..11 = ramp light->dark; SetRange writes m_pPalette[4+12*r + column] = master[value, column]",
        },
        "portcolr": portcolr,
        "key_palette": {
            "path": str(samples / "palettes" / "CDMB1G11.pal"),
            "sha256": sha256_file(samples / "palettes" / "CDMB1G11.pal"),
        },
        "source_anchors": SOURCE_ANCHORS,
        "subrange_engine_vs_raw_bam_palette": sub_check,
        "palettes": {
            "hmf_l": {
                "label": "runtime palette for male human fighter with HMF_L portrait (portcolr row + CScreenCreateChar defaults)",
                **describe(values_hmf, rth),
            },
            "default_fallback": {
                "label": "runtime palette fallback when no PORTCOLR row matches (CScreenCreateChar reset defaults)",
                **describe(values_default, rdef),
            },
        },
    }
    return game, key_palette, master, rth, rdef, info, values_hmf, values_default


# ------------------------------------------------------------- data loading

def load_canonical_assets(root: Path, samples: Path, meta: dict,
                          key_palette: np.ndarray):
    """Build PR #14 lanczos/seedvr2 canonical assets (in-memory) per facing x pose."""
    quantizer = sp.BlockQuantizer(sp.HUMAN, key_palette)
    seqs = {}
    canon = {}
    assets = {}
    for action, _ in ACTIONS:
        for d in DIRS:
            seq = sf.Seq(action, d, root, samples, meta)
            seqs[(action, d)] = seq
            k, _info = shc.choose_canonical(seq)
            canon[(action, d)] = k
            for variant in ("lanczos", "seedvr2"):
                ass = shc.build_asset(seq, k, variant, key_palette, quantizer, root, assets_dir=None)
                if ass is not None:
                    assets[(variant, action, d)] = ass
    return seqs, canon, assets, quantizer


# ------------------------------------------------------ canonical-head sheets

def _assets_bbox(assets_list):
    ys, xs = np.where(np.any([a["mcore"] for a in assets_list], axis=0))
    y0 = max(0, int(ys.min()) - 3)
    y1 = min(CH, int(ys.max()) + 4)
    x0 = max(0, int(xs.min()) - 3)
    x1 = min(CW, int(xs.max()) + 4)
    return x0, y0, x1, y1


def canonical_sheet_rows(assets, palette_rows, out_path: Path, title: str, subtitle: str):
    """Masked canonical-head character sheet.

    assets: {(action, d): asset}; palette_rows: list of (label, action, palette)
    where palette is a (256,3) uint8 array; the asset's q4 index map is rendered
    through that palette.
    """
    font = _font(12)
    font_s = _font(10)
    cells = [assets[(a, d)] for a, _ in ACTIONS for d in DIRS if (a, d) in assets]
    x0, y0, x1, y1 = _assets_bbox(cells)
    sc = 3
    cw = (x1 - x0) * sc + 8
    chh = (y1 - y0) * sc + 8
    label_w = 148
    W = label_w + 9 * cw
    title_lines = _wrap(ImageDraw.Draw(Image.new("RGB", (8, 8))), title, font, W - 8)
    sub_lines = _wrap(ImageDraw.Draw(Image.new("RGB", (8, 8))), subtitle, font_s, W - 8)
    head_h = 8 + len(title_lines) * 14 + len(sub_lines) * 12 + 6
    H = head_h + len(palette_rows) * (chh + 2) + 6
    img = Image.new("RGB", (W, H), (24, 24, 24))
    dr = ImageDraw.Draw(img)
    cy = 4
    for line in title_lines:
        dr.text((4, cy), line, fill=(255, 255, 255), font=font)
        cy += 14
    for line in sub_lines:
        dr.text((4, cy), line, fill=(170, 176, 186), font=font_s)
        cy += 12
    y = head_h
    for label, action, pal in palette_rows:
        dr.text((4, y + 4), label, fill=(225, 228, 232), font=font)
        for d in DIRS:
            if (action, d) not in assets:
                continue
            a = assets[(action, d)]
            patch = pal[a["q4"]].astype(np.uint8)[y0:y1, x0:x1].copy()
            m = a["mcore"][y0:y1, x0:x1]
            patch[~m] = [32, 32, 32]
            im = Image.fromarray(patch).resize(((x1 - x0) * sc, (y1 - y0) * sc), Image.NEAREST)
            img.paste(im, (label_w + d * cw + 4, y + 2))
            if label.endswith("source"):
                dr.text((label_w + d * cw + 4, y + 2), f"d{d} k{a['k']}", fill=(255, 255, 255), font=_font(11))
        y += chh + 2
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, optimize=True)
    return out_path


def source_sheet(assets, rth, out_path: Path):
    """Source nearest-x4 head core rendered in runtime palette, walk + attack."""
    font = _font(12)
    font_s = _font(10)
    x0, y0, x1, y1 = _assets_bbox([assets[(a, d)] for a, _ in ACTIONS for d in DIRS])
    sc = 3
    cw = (x1 - x0) * sc + 8
    chh = (y1 - y0) * sc + 8
    label_w = 148
    W = label_w + 9 * cw
    title = "source head core (nearest-x4, body layer) -> runtime HMF_L palette; honest 1x anatomy"
    sub = ("head core = hair 76-87 | skin 40-51 | derived subranges >=88 inside hair bbox+1; "
           "d0k7 dimensions 9x17 logical px; colours are engine runtime palette")
    head_h = 34
    H = head_h + len(ACTIONS) * (chh + 2) + 6
    img = Image.new("RGB", (W, H), (24, 24, 24))
    dr = ImageDraw.Draw(img)
    dr.text((4, 4), title, fill=(255, 255, 255), font=font)
    dr.text((4, 18), sub, fill=(170, 176, 186), font=font_s)
    y = head_h
    for action, _ in ACTIONS:
        dr.text((4, y + 4), f"{action} source", fill=(225, 228, 232), font=font)
        for d in DIRS:
            a = assets[(action, d)]
            patch = rth[a["idx4"]].astype(np.uint8)[y0:y1, x0:x1].copy()
            m = a["mcore"][y0:y1, x0:x1]
            patch[~m] = [32, 32, 32]
            im = Image.fromarray(patch).resize(((x1 - x0) * sc, (y1 - y0) * sc), Image.NEAREST)
            img.paste(im, (label_w + d * cw + 4, y + 2))
            dr.text((label_w + d * cw + 4, y + 2), f"d{d} k{a['k']}", fill=(255, 255, 255), font=_font(11))
        y += chh + 2
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, optimize=True)
    return out_path


# ----------------------------------------------------------- contact sheets

def runtime_contact_sheet(seqs, assets, rth, key_palette, quantizer, out_path: Path, title: str):
    """Runtime-coloured version of sprite_head_canon.contact_sheet.

    Rows: source x4 (runtime) | sequence base quantised + runtime | canonical
    lanczos + runtime | canonical seedvr2 + runtime.
    """
    font = _font(12)
    font_s = _font(10)
    cell = 80
    label_w = 148
    pad = 2
    col = cell * pad + 2
    # use the PR14 contact layout: 80px aligned face crop per frame, scale 1
    col = 80 + pad
    maxn = max(s.N for s in seqs)
    cache = {}
    t0 = time.time()

    def get_data(seq):
        if seq.key in cache:
            return cache[seq.key]
        base_q = []
        source_rgb = []
        for t in range(seq.N):
            idx_src = shc.composite_idx(seq, t)
            idx4 = sf.up4(idx_src)
            alpha4 = seq.src_a4[t]
            alpha4_u8 = (alpha4.astype(np.uint8)) * 255
            bmap = sp.human_block_ids(idx4)
            master_rgb = seq.masters["sequence"][t][..., :3].astype(np.float32)
            q = quantizer.quantize(idx4, alpha4_u8, master_rgb)
            q[bmap == 0] = 0
            q[bmap == 1] = 1
            q[~alpha4] = 0
            base_q.append(q)
            im = rth[idx4].astype(np.float32)
            im[~alpha4] = 0.0
            source_rgb.append(im)
        out = {"source": source_rgb, "base": [], "lanczos": [], "seedvr2": []}
        for t in range(seq.N):
            alpha4 = seq.src_a4[t]
            b = base_q[t]
            im = rth[b].astype(np.float32)
            im[~alpha4] = 0.0
            out["base"].append(im)
            for variant in ("lanczos", "seedvr2"):
                ass = assets.get((variant, seq.action, seq.d))
                q = b.copy()
                if ass is not None:
                    sy, sx = seq.crop_box[t]
                    H4, W4 = q.shape
                    ya, yb = max(0, sy), min(H4, sy + CH)
                    xa, xb = max(0, sx), min(W4, sx + CW)
                    if yb > ya and xb > xa:
                        mm = ass["mcore"][ya - sy:yb - sy, xa - sx:xb - sx]
                        mm = mm & seq.src_a4[t][ya:yb, xa:xb]
                        wm = sf.up4(shc.weapon_mask_1x(seq, t))[ya:yb, xa:xb]
                        mm &= ~wm
                        sub = q[ya:yb, xa:xb]
                        qq = ass["q4"][ya - sy:yb - sy, xa - sx:xb - sx]
                        sub[mm] = qq[mm]
                im = rth[q].astype(np.float32)
                im[~alpha4] = 0.0
                out[variant].append(im)
        cache[seq.key] = out
        return out

    labels = (("source x4", "source"), ("sequence base", "base"),
              ("canonical lanczos", "lanczos"), ("canonical seedvr2", "seedvr2"))
    blocks = []
    for seq in seqs:
        data = get_data(seq)
        strips = []
        for lab, key in labels:
            rgb4 = data[key]
            crops, _ = seq.face_stack(rgb4)
            cells = []
            off = (CH - cell) // 2
            for k in range(maxn):
                if k < seq.N:
                    c = crops[k][off:off + cell, off:off + cell]
                    cells.append(Image.fromarray(np.clip(c, 0, 255).astype(np.uint8)).resize(
                        (cell, cell), Image.NEAREST))
                else:
                    cells.append(Image.new("RGB", (cell, cell), (20, 20, 20)))
            strips.append((lab, cells))
        blocks.append((seq, strips))
    W = label_w + maxn * col
    head_h = 34
    row_h = cell + pad
    H = head_h + sum(16 + len(labels) * row_h for _ in blocks)
    img = Image.new("RGB", (W, H), (24, 24, 24))
    dr = ImageDraw.Draw(img)
    dr.text((4, 3), title, fill=(255, 255, 255), font=font)
    dr.text((4, 17), f"runtime HMF_L palette (portcolr row + defaults + CalculateSubRanges); "
                     f"face-aligned 80px crops; elapsed {time.time() - t0:.1f}s",
            fill=(170, 176, 186), font=font_s)
    y = head_h
    for seq, strips in blocks:
        dr.text((4, y + 3), f"{seq.action} dir{seq.d} ({seq.N} frames)", fill=(235, 238, 242), font=font)
        y += 16
        for lab, cells in strips:
            dr.text((4, y + 4), lab[:20], fill=(220, 220, 220), font=font)
            for k, im in enumerate(cells):
                img.paste(im, (label_w + k * col, y))
            y += row_h
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, optimize=True)
    return out_path


# ------------------------------------------------------------ recolour sheet

def recolour_runtime_sheet(assets, key_palette, rth, rdef, out_path: Path):
    font = _font(12)
    font_s = _font(10)
    sc = 2
    labels = ["key (raw BAM)", "runtime HMF_L", "runtime fallback"]
    palettes = [key_palette, rth, rdef]
    for r in range(7):
        p = rth.copy()
        p[4 + 12 * r:16 + 12 * r] = sp.synthetic_ramp(r)
        p = calculate_subranges(p)
        palettes.append(p)
        labels.append(f"HMF_L + range {RANGE_NAMES[r]}")
    cols = len(palettes)
    cw = CW * sc + 6
    chh = CH * sc + 6
    label_w = 120
    W = label_w + cols * cw
    rows = [("walk", 0), ("attack", 0)]
    H = 46 + len(rows) * chh
    img = Image.new("RGB", (W, H), (24, 24, 24))
    dr = ImageDraw.Draw(img)
    dr.text((4, 3), "canonical head (lanczos, indexed) rendered in the runtime palette + single-range SetRange test ramps "
                    "(derived subranges recomputed)", fill=(255, 255, 255), font=font)
    dr.text((4, 19), "columns: key false-colour | runtime HMF_L | runtime fallback | HMF_L with each range replaced by a "
                     "synthetic ramp (CalculateSubRanges updated)", fill=(170, 176, 186), font=font_s)
    y = 44
    for action, d in rows:
        a = assets[(action, d)]
        dr.text((4, y + 4), f"{action} d0 k{a['k']}", fill=(225, 228, 232), font=font)
        for ci, (pal, lab) in enumerate(zip(palettes, labels)):
            rec = pal[a["q4"]].astype(np.float32)
            rec[~a["mcore"]] = [32, 32, 32]
            im = Image.fromarray(np.clip(rec, 0, 255).astype(np.uint8)).resize((CW * sc, CH * sc), Image.NEAREST)
            px = label_w + ci * cw
            img.paste(im, (px, y))
            dr.text((px + 2, y + 2), lab, fill=(255, 255, 255), font=_font(10))
        y += chh
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, optimize=True)
    return out_path


# ----------------------------------------------------------- palette swatches

def palette_swatch_sheet(key_palette, rth, rdef, out_path: Path):
    font = _font(12)
    font_s = _font(10)
    cell = 26
    sw = 22
    label_w = 118
    panel_gap = 18
    panel_h = 22 + 7 * (sw + 4)
    derived_cols = 12
    derived_rows = 14
    derived_w = derived_cols * (sw + 2) + 2
    W = label_w + 12 * cell + panel_gap + derived_w + 96
    H = 30 + 3 * panel_h + 10
    img = Image.new("RGB", (W, H), (24, 24, 24))
    dr = ImageDraw.Draw(img)
    dr.text((4, 3), "human fighter runtime palettes from engine data: MPALETTE.BMP rows + portcolr HMF_L + CalculateSubRanges",
            fill=(255, 255, 255), font=font)
    panels = [("key false-colour (BAM)", key_palette),
              ("runtime HMF_L (portcolr + defaults)", rth),
              ("runtime fallback defaults", rdef)]
    y = 30
    for label, pal in panels:
        dr.text((4, y), label, fill=(230, 232, 236), font=font)
        for r in range(7):
            ry = y + 18 + r * (sw + 4)
            dr.text((4, ry + 4), f"{RANGE_NAMES[r]}", fill=(200, 204, 210), font=font_s)
            for j in range(12):
                col = tuple(int(x) for x in pal[4 + 12 * r + j])
                x = label_w + j * cell
                dr.rectangle([x, ry, x + sw - 1, ry + sw - 1], fill=col, outline=(70, 74, 80))
        y += panel_h
    # derived sub-ranges 88..255 grid, HMF_L
    dx = label_w + 12 * cell + panel_gap
    dy = 30
    dr.text((dx, dy), "runtime HMF_L derived sub-ranges 88..255 (CalculateSubRanges)", fill=(230, 232, 236), font=font)
    for i in range(168):
        r = i // derived_cols
        c = i % derived_cols
        col = tuple(int(x) for x in rth[88 + i])
        x = dx + c * (sw + 2)
        yy = dy + 20 + r * (sw + 2)
        dr.rectangle([x, yy, x + sw - 1, yy + sw - 2], fill=col, outline=(70, 74, 80))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, optimize=True)
    return out_path


# ------------------------------------------------------------- runtime stats

def neon_stats(rgb: np.ndarray) -> dict:
    a = rgb.reshape(-1, 3).astype(np.float32)
    if len(a) == 0:
        return {"px": 0}
    mx = a.max(axis=1)
    mn = a.min(axis=1)
    sat = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1), 0.0)
    val = mx / 255.0
    return {
        "px": int(len(a)),
        "neon_fraction": round(float(((sat >= 0.6) & (val >= 0.5)).mean()), 4),
        "mean_saturation": round(float(sat.mean()), 4),
        "mean_value": round(float(val.mean()), 4),
    }


# ------------------------------------------------------------ portrait test

def build_runtime_block_quantizer(rth: np.ndarray):
    """Nearest runtime-palette colour within each head-core block (5=skin, 8=hair, 9=derived)."""
    blocks = {
        5: list(range(40, 52)),
        8: list(range(76, 88)),
        9: [2, 3] + list(range(88, 256)),
    }
    trees = {}
    for bid, ents in blocks.items():
        col = rth[ents].astype(np.float32) / 255.0
        pc = rgb2lab(col[None])[0].astype(np.float32)
        trees[bid] = (np.array(ents, dtype=np.uint8), pc, cKDTree(pc))
    return trees


def quantize_block_runtime(rgb: np.ndarray, bmap: np.ndarray, mask: np.ndarray, trees) -> np.ndarray:
    out = np.zeros(rgb.shape[:2], np.uint8)
    lab = rgb2lab(rgb.astype(np.float32) / 255.0)
    for bid, (ents, pc, tree) in trees.items():
        m = mask & (bmap == bid)
        if not m.any():
            continue
        _, ii = tree.query(lab[m], k=1)
        out[m] = ents[ii]
    return out


def build_semantic_quantizer(rth: np.ndarray):
    """Warm/semantic palette sets for the tone-compressed repaint variant."""
    warm = []
    for i in range(88, 256):
        r, g, b = [float(x) for x in rth[i]]
        lum = 0.299 * r + 0.587 * g + 0.114 * b
        if (r > b + 6 and r > g - 5) or lum < 70:
            warm.append(i)
    sets = {"skin": list(range(40, 52)), "hair": list(range(76, 88)), "warm": warm}
    trees = {}
    for name, ents in sets.items():
        col = rth[ents].astype(np.float32) / 255.0
        pc = rgb2lab(col[None])[0].astype(np.float32)
        trees[name] = (np.array(ents, dtype=np.uint8), pc, cKDTree(pc))
    return trees


def quantize_semantic(rgb: np.ndarray, mask: np.ndarray, trees, thresh: float = 55.0) -> np.ndarray:
    out = np.zeros(rgb.shape[:2], np.uint8)
    f = rgb.astype(np.float32)
    r, g, b = f[..., 0], f[..., 1], f[..., 2]
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    red = (r > g * 1.35) & (r > b * 1.35) & (r > 45)
    hair = mask & ((lum < thresh) | red)
    skin = mask & ~hair
    lab = rgb2lab(f / 255.0)
    for name, m in (("hair", hair), ("skin", skin)):
        ents, pc, tree = trees[name]
        if not m.any():
            continue
        _, ii = tree.query(lab[m], k=1)
        out[m] = ents[ii]
    return out


def portrait_on_core(asset, src_img: np.ndarray, crop: tuple[int, int, int, int],
                     mode: str, rth: np.ndarray, block_trees, sem_trees):
    """Resize portrait crop to the asset's core bbox, return RGB target and mapped q4."""
    mcore = asset["mcore"]
    bmap = asset["bmap"]
    ys, xs = np.where(mcore)
    y0, y1, x0, x1 = int(ys.min()), int(ys.max()) + 1, int(xs.min()), int(xs.max()) + 1
    h, w = y1 - y0, x1 - x0
    x0c, y0c, x1c, y1c = crop
    c = src_img[y0c:y1c, x0c:x1c]
    pim = Image.fromarray(c).resize((w, h), Image.LANCZOS)
    prgb = np.zeros((CH, CW, 3), np.float32)
    prgb[y0:y1, x0:x1] = np.asarray(pim, np.float32)
    if mode == "block":
        q = quantize_block_runtime(prgb, bmap, mcore, block_trees)
    elif mode == "tone":
        f = prgb.copy()
        mean = f[mcore].mean(axis=0)
        f = np.clip(mean + 0.5 * (f - mean), 0, 255)
        q = quantize_semantic(f, mcore, sem_trees, thresh=55.0)
    else:
        raise ValueError(mode)
    return prgb, q


def mae_corr(a: np.ndarray, b: np.ndarray, mask: np.ndarray):
    if not mask.any():
        return None
    diff = np.abs(a[mask].astype(np.float32) - b[mask].astype(np.float32))
    mae = float(diff.mean()) / 255.0 * 100.0
    la = sf.luma(a.astype(np.float32))[mask]
    lb = sf.luma(b.astype(np.float32))[mask]
    corr = sf._corr(la, lb, np.ones_like(la, dtype=bool))
    return {"mae_pct": round(mae, 3), "luma_corr": round(float(corr) if corr is not None else 0.0, 4)}


def deltae_mean(a: np.ndarray, b: np.ndarray, mask: np.ndarray):
    if not mask.any():
        return None
    la = rgb2lab(a[mask].astype(np.float32)[None] / 255.0)[0]
    lb = rgb2lab(b[mask].astype(np.float32)[None] / 255.0)[0]
    d = deltaE_ciede2000(la, lb)
    return {"de00_mean": round(float(d.mean()), 3), "de00_p95": round(float(np.percentile(d, 95)), 3)}


def paste_head_on_frame(seq, k, q_head, mcore, rth, rdef=None):
    """Render canonical frame k (body+weapon source composite) with q_head pasted on the head core."""
    idx = shc.composite_idx(seq, k)
    full = sf.up4(idx)
    q = full.copy()
    sy, sx = seq.crop_box[k]
    H4, W4 = q.shape
    ya, yb = max(0, sy), min(H4, sy + CH)
    xa, xb = max(0, sx), min(W4, sx + CW)
    # source alpha: composite opaque where idx != 0
    alpha4 = np.repeat(np.repeat(idx != 0, 4, 0), 4, 1)
    if yb > ya and xb > xa:
        mm = mcore[ya - sy:yb - sy, xa - sx:xb - sx].copy()
        mm &= alpha4[ya:yb, xa:xb]
        wm = sf.up4(shc.weapon_mask_1x(seq, k))[ya:yb, xa:xb]
        mm &= ~wm
        sub = q[ya:yb, xa:xb]
        qq = q_head[ya - sy:yb - sy, xa - sx:xb - sx]
        sub[mm] = qq[mm]
    rgb = rth[q].astype(np.uint8)
    out = np.zeros_like(rgb)
    out[alpha4] = rgb[alpha4]
    return out, alpha4


def portrait_sheet(assets, rth, hmf_l, hmf_s, lit_asset_cache, out_path: Path):
    """Review sheet: portrait | HMF_S | portrait-downscale RGB | source | candidates."""
    font = _font(12)
    font_s = _font(10)
    tile = 240
    cell = tile + 6
    label_w = 96
    cols = [
        "portrait HMF_L (210x330)",
        "HMF_S (42x42)",
        "portrait downscale (RGB, HMF_L)",
        "source head (runtime HMF_L)",
        "cand 1: HMF_L -> palette blocks",
        "cand 2: HMF_S -> palette blocks",
        "cand 3: HMF_S tone-compressed repaint",
    ]
    rows = [("walk", 0), ("walk", 2), ("attack", 0)]
    W = label_w + len(cols) * cell
    header_h = 46
    H = header_h + len(rows) * (tile + 16) + 6
    img = Image.new("RGB", (W, H), (24, 24, 24))
    dr = ImageDraw.Draw(img)
    dr.text((4, 4), "portrait-anchored head test: HMF_L portrait face downscaled to the sprite head-core bbox (80x80 x4 window)",
            fill=(255, 255, 255), font=font)
    dr.text((4, 20), "portrait crop HMF_L (90,5)-(139,60); HMF_S head crop (6,2)-(34,28); resized LANCZOS to each facing's "
                     "head-core bbox; palette mapping restricted per source block (skin/hair/derived) then runtime HMF_L palette",
            fill=(170, 176, 186), font=font_s)
    for ci, lab in enumerate(cols):
        dr.text((label_w + ci * cell + 3, 34), lab, fill=(220, 224, 230), font=_font(10))
    # portrait images once in first row, repeated (cheap)
    pfull = Image.fromarray(hmf_l)
    pfull.thumbnail((tile - 40, tile), Image.LANCZOS)
    psmall = Image.fromarray(hmf_s).resize((210, 210), Image.NEAREST)
    block_trees = build_runtime_block_quantizer(rth)
    sem_trees = build_semantic_quantizer(rth)
    y = header_h
    for action, d in rows:
        a = assets[(action, d)]
        seq = lit_asset_cache["seqs"][(action, d)]
        # tiles
        def window_from_q(q, bg=(28, 28, 28)):
            im = rth[q].astype(np.uint8).copy()
            im[~a["mcore"]] = bg
            return Image.fromarray(im).resize((tile, tile), Image.NEAREST)

        def window_from_rgb(rgb, bg=(28, 28, 28)):
            im = np.clip(rgb, 0, 255).astype(np.uint8).copy()
            im[~a["mcore"]] = bg
            return Image.fromarray(im).resize((tile, tile), Image.NEAREST)

        # raw portrait downscales
        prgb_l, q_l = portrait_on_core(a, hmf_l, HMF_L_CROP, "block", rth, block_trees, sem_trees)
        prgb_s, q_s = portrait_on_core(a, hmf_s, HMF_S_CROP, "block", rth, block_trees, sem_trees)
        prgb_t, q_t = portrait_on_core(a, hmf_s, HMF_S_CROP, "tone", rth, block_trees, sem_trees)
        dr.text((4, y + 4), f"{action} d{d} k{a['k']}", fill=(230, 232, 236), font=font)
        dr.text((4, y + 20), f"core {int(a['mcore'].sum())} x4 px", fill=(160, 166, 176), font=font_s)
        # portrait col 0
        px = label_w
        canvas = Image.new("RGB", (tile, tile), (24, 24, 24))
        canvas.paste(pfull, ((tile - pfull.width) // 2, (tile - pfull.height) // 2))
        img.paste(canvas, (px + 3, y))
        # col 1 HMF_S
        px += cell
        canvas = Image.new("RGB", (tile, tile), (24, 24, 24))
        canvas.paste(psmall, ((tile - 210) // 2, (tile - 210) // 2))
        img.paste(canvas, (px + 3, y))
        # col 2 portrait downscale RGB (HMF_L)
        px += cell
        img.paste(window_from_rgb(prgb_l), (px + 3, y))
        # col 3 source runtime
        px += cell
        img.paste(window_from_q(a["idx4"]), (px + 3, y))
        # col 4 cand 1
        px += cell
        img.paste(window_from_q(q_l), (px + 3, y))
        # col 5 cand 2
        px += cell
        img.paste(window_from_q(q_s), (px + 3, y))
        # col 6 cand 3
        px += cell
        img.paste(window_from_q(q_t), (px + 3, y))
        y += tile + 16
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, optimize=True)
    return out_path, block_trees, sem_trees


def portrait_fit_sheet(assets, seqs, canon, rth, hmf_l, hmf_s, block_trees, sem_trees, out_path: Path):
    """Full-sprite fit at 1x/1.5x: source runtime vs portrait-derived candidates."""
    font = _font(12)
    font_s = _font(10)
    rows = [("walk", 0), ("attack", 0)]
    variants = ["source", "cand1_hmf_l", "cand2_hmf_s", "cand3_tone"]
    zooms = [1.0, 1.5]
    tiles = {}
    labels = {"source": "source head", "cand1_hmf_l": "cand 1 HMF_L palette",
              "cand2_hmf_s": "cand 2 HMF_S palette", "cand3_tone": "cand 3 HMF_S tone"}
    for action, d in rows:
        a = assets[(action, d)]
        seq = seqs[(action, d)]
        k = canon[(action, d)]
        qs = {"source": a["q4"]}
        for nm, mode, img_src, crop in [
            ("cand1_hmf_l", "block", hmf_l, HMF_L_CROP),
            ("cand2_hmf_s", "block", hmf_s, HMF_S_CROP),
            ("cand3_tone", "tone", hmf_s, HMF_S_CROP),
        ]:
            _, q = portrait_on_core(a, img_src, crop, mode, rth, block_trees, sem_trees)
            qs[nm] = q
        rendered = {}
        for vn in variants:
            rgb, alpha = paste_head_on_frame(seq, k, qs[vn], a["mcore"], rth)
            ys, xs = np.where(alpha)
            pad = 8
            y0 = max(0, int(ys.min()) - pad); y1 = min(rgb.shape[0], int(ys.max()) + pad + 1)
            x0 = max(0, int(xs.min()) - pad); x1 = min(rgb.shape[1], int(xs.max()) + pad + 1)
            crop = rgb[y0:y1, x0:x1]
            pil = Image.fromarray(crop)
            rendered[vn] = {}
            for z in zooms:
                if z == 1.0:
                    rendered[vn][z] = pil
                else:
                    rendered[vn][z] = pil.resize((round(pil.width * z), round(pil.height * z)), Image.BILINEAR)
        tiles[(action, d)] = rendered
    pad = 10
    header_h = 42
    row_labels_h = 18
    row_heights = {}
    for r in rows:
        row_heights[r] = max(tiles[r][vn][z].height for vn in variants for z in zooms) + row_labels_h + 16
    # widths: per variant+zoom tiles, 4 variants x 2 zooms, tile widths vary per row; use row-specific layout but fixed column groups
    col_widths = {}
    for vn in variants:
        for z in zooms:
            col_widths[(vn, z)] = max(tiles[r][vn][z].width for r in rows) + pad
    W = 8 + sum(col_widths.values()) + 8
    H = header_h + sum(row_heights.values()) + 8
    img = Image.new("RGB", (W, H), (24, 24, 24))
    dr = ImageDraw.Draw(img)
    dr.text((4, 3), "portrait-anchored head test - full sprite fit at 1x and 1.5x (runtime HMF_L palette, x4 master)",
            fill=(255, 255, 255), font=font)
    dr.text((4, 19), "canonical frame per row (walk d0 k7, attack d0 k10); source composite body+weapon with candidate q4 "
                     "pasted on core (weapon preserved); 1x = native x4 master pixels, 1.5x bilinear",
            fill=(170, 176, 186), font=font_s)
    y = header_h
    for action, d in rows:
        x = 8
        dr.text((4, y + 2), f"{action} d{d} k{canon[(action, d)]}", fill=(230, 232, 236), font=font)
        for vn in variants:
            for z in zooms:
                im = tiles[(action, d)][vn][z]
                img.paste(im, (x, y + row_labels_h))
                dr.text((x + 1, y + row_labels_h + im.height + 1), f"{labels[vn]} {z:g}x",
                        fill=(180, 186, 196), font=_font(10))
                x += col_widths[(vn, z)]
        y += row_heights[(action, d)]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, optimize=True)
    return out_path


# ------------------------------------------------------------------- main

HMF_L_CROP = (90, 5, 139, 60)
HMF_S_CROP = (6, 2, 34, 28)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default=str(Path.home() / "hd-exp" / "sprite-pilot"))
    ap.add_argument("--game", default=str(Path.home() / ".local" / "share" / "iwd2r" / "game"))
    ap.add_argument("--out", default=str(Path.home() / "hd-exp" / "sprite-pilot" / "head-reassessment-metrics.json"))
    ap.add_argument("--scratch-dir", default=str(Path.home() / "hd-exp" / "sprite-pilot" / "head-reassessment"))
    ap.add_argument("--review-dir", default=None)
    ap.add_argument("--pack-review-dir", default=None)
    ap.add_argument("--no-review", action="store_true")
    args = ap.parse_args()
    t_start = time.time()
    root = Path(args.root)
    samples = root / "samples" / CREATURE
    meta = json.loads((root / "seqvsframe" / "frames" / "meta.json").read_text())
    scratch = Path(args.scratch_dir)
    review_dir = Path(args.review_dir) if args.review_dir else scratch / "sheets"

    game, key_palette, master, rth, rdef, rt_info, values_hmf, values_default = load_runtime_inputs(args.game, samples)

    # ---- canonical assets (PR #14 reconstruction) + source audit
    seqs, canon, assets, quantizer = load_canonical_assets(root, samples, meta, key_palette)
    asset_checks = {}
    for variant in ("lanczos", "seedvr2"):
        for action, _ in ACTIONS:
            for d in DIRS:
                a = assets[(variant, action, d)]
                p = root / "head-canon" / "assets" / variant / f"{variant}_{action}_dir{d}_k{a['k']}_indexed.png"
                if p.exists():
                    arr = np.asarray(Image.open(p).convert("RGBA"))
                    same = bool(np.array_equal(arr[..., 3] > 0, a["mcore"]))
                    # our q4 quantisation is deterministic; compare palette colours too
                    qcol = key_palette[a["q4"]]
                    colour_same = bool(np.array_equal(qcol[a["mcore"]], arr[..., :3][a["mcore"]]))
                    asset_checks[f"{variant}/{action}/dir{d}"] = {"alpha_matches": same, "indexed_colour_matches": colour_same}
    asset_check_summary = {
        "assets_checked": len(asset_checks),
        "alpha_matches": sum(v["alpha_matches"] for v in asset_checks.values()),
        "indexed_colour_matches": sum(v["indexed_colour_matches"] for v in asset_checks.values()),
    }

    audit = {}
    all_neon_key = []
    all_neon_rth = []
    for action, _ in ACTIONS:
        for d in DIRS:
            seq = seqs[(action, d)]
            k = canon[(action, d)]
            a = assets[("lanczos", action, d)]
            idx_body = shc.composite_idx(seq, k, roles=("body",))
            core, _region, info = sf.head_from_idx(idx_body)
            idxs = np.unique(idx_body[core])
            rgb_key = key_palette[a["q4"]][a["mcore"]]
            rgb_rth = rth[a["q4"]][a["mcore"]]
            all_neon_key.append(rgb_key)
            all_neon_rth.append(rgb_rth)
            audit[f"{CREATURE}/{action}/dir{d}"] = {
                "canonical_frame": int(k),
                "head_core_px_1x": int(core.sum()),
                "head_bbox_xyxy_1x": [int(x) for x in info["bbox"]],
                "head_bbox_w_h_1x": [int(info["bbox"][2] - info["bbox"][0] + 1), int(info["bbox"][3] - info["bbox"][1] + 1)],
                "skin_range_px": int((((idx_body >= 40) & (idx_body <= 51)) & core).sum()),
                "hair_range_px": int((((idx_body >= 76) & (idx_body <= 87)) & core).sum()),
                "derived_subrange_px": int(((idx_body >= 88) & core).sum()),
                "distinct_palette_indices": int(len(idxs)),
                "distinct_key_rgb": int(len(np.unique(key_palette[idxs], axis=0))),
                "distinct_runtime_rgb_hmf_l": int(len(np.unique(rth[idxs], axis=0))),
                "palette_indices": [int(x) for x in idxs],
            }
    vals = np.array([v["head_core_px_1x"] for v in audit.values()])
    bw = np.array([v["head_bbox_w_h_1x"][0] for v in audit.values()])
    bh = np.array([v["head_bbox_w_h_1x"][1] for v in audit.values()])
    di = np.array([v["distinct_palette_indices"] for v in audit.values()])
    sk = np.array([v["skin_range_px"] for v in audit.values()])
    hr = np.array([v["hair_range_px"] for v in audit.values()])
    dv = np.array([v["derived_subrange_px"] for v in audit.values()])
    drgb = np.array([v["distinct_runtime_rgb_hmf_l"] for v in audit.values()])
    audit_summary = {
        "n_heads": len(audit),
        "head_core_px_1x": {"min": int(vals.min()), "max": int(vals.max()), "mean": round(float(vals.mean()), 1)},
        "head_bbox_w_1x": {"min": int(bw.min()), "max": int(bw.max()), "mean": round(float(bw.mean()), 1)},
        "head_bbox_h_1x": {"min": int(bh.min()), "max": int(bh.max()), "mean": round(float(bh.mean()), 1)},
        "skin_range_px": {"min": int(sk.min()), "max": int(sk.max()), "mean": round(float(sk.mean()), 1)},
        "hair_range_px": {"min": int(hr.min()), "max": int(hr.max()), "mean": round(float(hr.mean()), 1)},
        "derived_subrange_px": {"min": int(dv.min()), "max": int(dv.max()), "mean": round(float(dv.mean()), 1)},
        "distinct_palette_indices": {"min": int(di.min()), "max": int(di.max()), "mean": round(float(di.mean()), 1)},
        "distinct_runtime_rgb_hmf_l": {"min": int(drgb.min()), "max": int(drgb.max()), "mean": round(float(drgb.mean()), 1)},
        "front_walk_d0_note": audit["human_fighter_axe/walk/dir0"],
    }
    neon = {
        "key_palette": neon_stats(np.concatenate(all_neon_key, axis=0)),
        "runtime_hmf_l": neon_stats(np.concatenate(all_neon_rth, axis=0)),
    }

    # ---- review sheets
    sheet_paths = {}
    if not args.no_review:
        review_dir.mkdir(parents=True, exist_ok=True)
        lanczos = {k2[1:]: v for k2, v in assets.items() if k2[0] == "lanczos"}
        seedvr2 = {k2[1:]: v for k2, v in assets.items() if k2[0] == "seedvr2"}
        rows_l = [
            ("walk - runtime HMF_L", "walk", rth),
            ("attack - runtime HMF_L", "attack", rth),
            ("walk - runtime fallback", "walk", rdef),
            ("attack - runtime fallback", "attack", rdef),
        ]
        sheet_paths["canonical_head_sheet_runtime.png"] = str(canonical_sheet_rows(
            lanczos, rows_l, review_dir / "canonical_head_sheet_runtime.png",
            "canonical head per facing x pose (lanczos, palette-indexed) - runtime palette, masked head core, 3x zoom",
            "walk top two rows: walk HMF_L / fallback; attack bottom two rows: attack HMF_L / fallback. "
            "HMF_L values: metal 30 IRON, minor 27 SILVER, main 66 BLACK, skin 84 HARDY, leather 23 DK_BROWN, armor 30 IRON, hair 0 BLACK."))
        sheet_paths["canonical_head_sheet_runtime_seedvr2.png"] = str(canonical_sheet_rows(
            seedvr2, rows_l, review_dir / "canonical_head_sheet_runtime_seedvr2.png",
            "canonical head per facing x pose (SeedVR2 7B INT8, palette-indexed) - runtime palette, masked head core, 3x zoom",
            "Same runtime palettes as the lanczos sheet; AI-assisted SeedVR2 stills still invent facial/metal detail."))
        rows_key = [
            ("walk - key false-colour", "walk", key_palette),
            ("walk - runtime HMF_L", "walk", rth),
            ("attack - key false-colour", "attack", key_palette),
            ("attack - runtime HMF_L", "attack", rth),
        ]
        sheet_paths["canonical_head_key_vs_runtime.png"] = str(canonical_sheet_rows(
            lanczos, rows_key, review_dir / "canonical_head_key_vs_runtime.png",
            "PR #14 false-colour key palette vs runtime palette (lanczos canonical heads, masked core, 3x zoom)",
            "The neon green/yellow/magenta is the raw BAM false-colour key, not the in-game colour; runtime rows use the engine's SetRange + CalculateSubRanges."))
        sheet_paths["source_head_sheet_runtime.png"] = str(source_sheet(
            lanczos, rth, review_dir / "source_head_sheet_runtime.png"))
        sheet_paths["canonical_head_recolour_runtime.png"] = str(recolour_runtime_sheet(
            lanczos, key_palette, rth, rdef, review_dir / "canonical_head_recolour_runtime.png"))
        sheet_paths["runtime_palette_swatches.png"] = str(palette_swatch_sheet(
            key_palette, rth, rdef, review_dir / "runtime_palette_swatches.png"))

        # contact strips (runtime)
        walk_seqs = [seqs[("walk", d)] for d in (0, 2, 4, 7)]
        attack_seqs = [seqs[("attack", d)] for d in (0, 2, 4, 8)]
        sheet_paths["head_contact_walk_runtime.png"] = str(runtime_contact_sheet(
            walk_seqs, assets, rth, key_palette, quantizer,
            review_dir / "head_contact_walk_runtime.png",
            "head contact - walk dirs 0/2/4/7, runtime HMF_L palette (source x4 | sequence base | canonical lanczos | canonical seedvr2)"))
        sheet_paths["head_contact_attack_runtime.png"] = str(runtime_contact_sheet(
            attack_seqs, assets, rth, key_palette, quantizer,
            review_dir / "head_contact_attack_runtime.png",
            "head contact - attack dirs 0/2/4/8, runtime HMF_L palette (source x4 | sequence base | canonical lanczos | canonical seedvr2)"))

        # ---- portrait-anchored head test
        hmf_l_img = decode_bmp(game.load("HMF_L.BMP").data)
        hmf_s_img = decode_bmp(game.load("HMF_S.BMP").data)
        hmf_l = hmf_l_img.pixels[:, :, :3].copy()
        hmf_s = hmf_s_img.pixels[:, :, :3].copy()
        (scratch / "portrait").mkdir(parents=True, exist_ok=True)
        Image.fromarray(hmf_l).save(scratch / "portrait" / "HMF_L.png")
        Image.fromarray(hmf_s).save(scratch / "portrait" / "HMF_S.png")
        Image.fromarray(hmf_l[HMF_L_CROP[1]:HMF_L_CROP[3], HMF_L_CROP[0]:HMF_L_CROP[2]]).save(
            scratch / "portrait" / "HMF_L_face_crop.png")
        psheet, block_trees, sem_trees = portrait_sheet(
            lanczos, rth, hmf_l, hmf_s, {"seqs": seqs}, review_dir / "portrait_head_test.png")
        sheet_paths["portrait_head_test.png"] = str(psheet)
        sheet_paths["portrait_head_fit.png"] = str(portrait_fit_sheet(
            lanczos, seqs, canon, rth, hmf_l, hmf_s, block_trees, sem_trees, review_dir / "portrait_head_fit.png"))

        portrait_metrics = {}
        for action, d in [("walk", 0), ("walk", 2), ("attack", 0), ("walk", 4)]:
            a = lanczos[(action, d)]
            prgb_l, q_l = portrait_on_core(a, hmf_l, HMF_L_CROP, "block", rth, block_trees, sem_trees)
            prgb_s, q_s = portrait_on_core(a, hmf_s, HMF_S_CROP, "block", rth, block_trees, sem_trees)
            prgb_t, q_t = portrait_on_core(a, hmf_s, HMF_S_CROP, "tone", rth, block_trees, sem_trees)
            m = a["mcore"]
            src = rth[a["idx4"]].astype(np.float32)
            mapped_l = rth[q_l].astype(np.float32)
            mapped_s = rth[q_s].astype(np.float32)
            mapped_t = rth[q_t].astype(np.float32)
            bbox_w = int(np.where(m)[1].max() - np.where(m)[1].min() + 1)
            bbox_h = int(np.where(m)[0].max() - np.where(m)[0].min() + 1)
            portrait_metrics[f"{CREATURE}/{action}/dir{d}"] = {
                "canonical_frame": int(a["k"]),
                "core_bbox_x4_px": [bbox_w, bbox_h],
                "core_bbox_1x_px": [round(bbox_w / 4, 2), round(bbox_h / 4, 2)],
                "downscale_rgb_vs_source_runtime": mae_corr(prgb_l, src, m),
                "cand1_hmf_l_palette_error_vs_downscale": deltae_mean(prgb_l, mapped_l, m),
                "cand1_hmf_l_vs_source_runtime": mae_corr(mapped_l, src, m),
                "cand2_hmf_s_palette_error_vs_downscale": deltae_mean(prgb_s, mapped_s, m),
                "cand2_hmf_s_vs_source_runtime": mae_corr(mapped_s, src, m),
                "cand3_tone_palette_error_vs_downscale": deltae_mean(prgb_t, mapped_t, m),
                "cand3_tone_vs_source_runtime": mae_corr(mapped_t, src, m),
                "distinct_runtime_colours": {
                    "source": int(len(np.unique(src[m].astype(np.uint8), axis=0))),
                    "cand1": int(len(np.unique(mapped_l[m].astype(np.uint8), axis=0))),
                    "cand2": int(len(np.unique(mapped_s[m].astype(np.uint8), axis=0))),
                    "cand3": int(len(np.unique(mapped_t[m].astype(np.uint8), axis=0))),
                },
            }
    else:
        portrait_metrics = {}
        hmf_l_img = decode_bmp(game.load("HMF_L.BMP").data)
        hmf_s_img = decode_bmp(game.load("HMF_S.BMP").data)

    # ---- assemble metrics
    out = {
        "meta": {
            "date": "2026-12-21",
            "issue": "thierbig/iwd2r-hd-pack#6",
            "policy": "pipeline/fidelity.md",
            "creature": CREATURE,
            "script": "pipeline/sprite_head_reassessment.py",
            "inputs": {
                "root": str(root),
                "game": str(Path(args.game)),
                "canonical_assets_source": "PR #14 in-memory reconstruction from samples/human_fighter_axe + seqvsframe + head-canon/seedvr2_canon",
            },
            "elapsed_s": round(time.time() - t_start, 1),
        },
        "runtime_palette": rt_info,
        "canonical_asset_reconstruction": {
            "summary": asset_check_summary,
            "by_asset": asset_checks,
            "canonical_frames": {f"{a}/dir{d}": int(canon[(a, d)]) for a, _ in ACTIONS for d in DIRS},
        },
        "source_head_audit": {"summary": audit_summary, "by_sequence": audit},
        "neon_colour_stats": neon,
        "portrait_test": {
            "ports": {
                "HMF_L.BMP": {
                    "size": [int(hmf_l_img.width), int(hmf_l_img.height)],
                    "bit_count": int(hmf_l_img.bit_count),
                    "sha256": sha256_bytes(game.load("HMF_L.BMP").data),
                    "face_crop_xyxy": list(HMF_L_CROP),
                    "face_crop_w_h": [HMF_L_CROP[2] - HMF_L_CROP[0], HMF_L_CROP[3] - HMF_L_CROP[1]],
                },
                "HMF_S.BMP": {
                    "size": [int(hmf_s_img.width), int(hmf_s_img.height)],
                    "bit_count": int(hmf_s_img.bit_count),
                    "sha256": sha256_bytes(game.load("HMF_S.BMP").data),
                    "head_crop_xyxy": list(HMF_S_CROP),
                    "head_crop_w_h": [HMF_S_CROP[2] - HMF_S_CROP[0], HMF_S_CROP[3] - HMF_S_CROP[1]],
                },
            },
            "method": {
                "cand1_hmf_l": "HMF_L crop resized LANCZOS to the facing's head-core bbox at x4 (80x80 canonical window), quantised to nearest runtime-palette colour within the source pixel's own block (skin 40-51 / hair 76-87 / derived 88-255), rendered with runtime HMF_L palette",
                "cand2_hmf_s": "same with the 42x42 HMF_S thumbnail head crop",
                "cand3_tone": "HMF_S head crop tone-compressed 0.5 around its mean before semantic warm/hair palette mapping (palette repaint attempt)",
                "ai_route": "not used: existing local ComfyUI route is SeedVR2 restoration/upscale (no portrait-identity conditioning); no workable local img2img-with-portrait-reference route was available",
            },
            "by_sequence": portrait_metrics,
        },
        "review_sheets": {k: str(v) for k, v in sheet_paths.items()},
    }
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=1))

    if args.pack_review_dir and sheet_paths:
        pdir = Path(args.pack_review_dir)
        pdir.mkdir(parents=True, exist_ok=True)
        import shutil
        for name, path in sheet_paths.items():
            shutil.copyfile(path, pdir / name)
        print("copied", len(sheet_paths), "sheets to", pdir)

    print(json.dumps({
        "out": str(out_path),
        "elapsed_s": out["meta"]["elapsed_s"],
        "runtime_values_hmf_l": values_hmf,
        "runtime_values_default": values_default,
        "subrange_check": rt_info["subrange_engine_vs_raw_bam_palette"],
        "asset_checks": asset_check_summary,
        "source_head_summary": audit_summary,
        "neon": neon,
        "sheets": list(sheet_paths),
    }, indent=1))


if __name__ == "__main__":
    main()
