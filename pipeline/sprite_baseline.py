#!/usr/bin/env python3
"""Baseline EPUB/Scale2x x4 generator for every IWD2 creature animation.

Owner decision (issue #6, 2026-12-21): the baseline for every creature is the
cleaned-up original -- palette-exact EPX/Scale2x x4 -- so the pack is complete
early; Blender renders replace the baseline creature by creature later.

What this does
--------------
1. Reads the ANM*.bif BAM archives through CHITIN.KEY (read-only, Override
   precedence as the engine uses it) and inventories every BAM:
   creature animation, weapon/equipment layer, or other effect art.
2. Selects the cycles the engine plays for each BAM (the iwd2r animation
   classes' direction/sequence mapping -- see SEQUENCE / cycle rules below),
   skipping empty cycles, null LUT slots and the non-selected sequence slots
   of the character G1 variants.
3. Runs two Scale2x/EPX passes on the palette-index map (x4), so the output is
   uint8 palette indices: 0 new colours, 0 semi-transparent pixels, index 0
   stays transparent, shadow index 1 stays index 1, the BAM palette and the
   seven 12-entry false-colour ranges are unchanged (SetRange still works).
4. Writes indexed x4 frames + palette + per-resource manifest JSON (centres,
   union canvas, cycle LUTs, palette hash, sha256) under --out, resumable and
   idempotent per BIF / per resource.  --only <bif> runs one BIF.
5. Verifies every exported frame: palette membership exact (output indices are
   all present in the source frame), every 4x4 block contains the source index,
   BOX-downscale alpha-mask comparison, shadow/transparent index checks; and
   computes the RGB BOX-roundtrip metric on a deterministic frame sample.

Layout (default --out ~/hd-exp/sprite-baseline):
  inventory.json
  bifs/<BIF_STEM>/<BIF_STEM>.manifest.json
  bifs/<BIF_STEM>/<RESOURCE>/manifest.json
  bifs/<BIF_STEM>/<RESOURCE>/palette.pal
  bifs/<BIF_STEM>/<RESOURCE>/<sequence>/cycleCC_dirDD/frame_NN.idx

The generated baseline assets are scratch (game-derived); only this script and
the report/metrics are committed to the repo.

Usage:
  ~/hd-exp/venv/bin/python pipeline/sprite_baseline.py \
      --game ~/.local/share/iwd2r/game --out ~/hd-exp/sprite-baseline
  ~/hd-exp/venv/bin/python pipeline/sprite_baseline.py --only ANMbeet
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import struct
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))

from ie.key import GameData, TYPE_BAM, find_ci  # noqa: E402
from ie.bam import decode_bamc, decode_rle, parse_bamc_or_bam  # noqa: E402

SCHEMA_VERSION = 1
GENERATOR = "iwd2r-hd-pack pipeline/sprite_baseline.py"
GENERATOR_VERSION = 1
SCALE = 4

# Type 1009 = CRE in IWD2 CHITIN.KEY; IWD2 CRE header has animationType at 0x28.
TYPE_CRE = 1009
CRE_ANIM_TYPE_OFFSET = 0x28

BIF_CATEGORY = {
    "ANMWEAP": "weapon_layer",
    "ANMGEN": "other",
}
# Subcategory labels for non-creature BAMs found in those archives.
EFFECT_NOTE = (
    "ANMgen holds effect/ambient BAMs (fire, smoke, torch, ripple, wisps), "
    "not creature animation; inventoried and skipped by the creature baseline."
)
WEAPON_NOTE = (
    "ANMweap holds character equipment layers (WPL/WPM/WPS/WQN/WQL/WQM/WQS/WPT/"
    "WPH...) plus projectile sprites (ARARROW..SPEAR). Equipment layers share "
    "the character body palettes/anchor; the baseline covers them too."
)

# Sequence suffix -> (canonical sequence name, engine sequence note).
SEQ_CODES = {
    "WK": ("walk", "CGAMESPRITE_SEQ_WALK (10)"),
    "A1": ("attack_1", "CGAMESPRITE_SEQ_ATTACK_SLASH (11) / attack A1"),
    "A2": ("attack_2", "attack variant A2 (SEQ_ATTACK_JAB/13 or shoot 8)"),
    "A3": ("attack_3", "CGAMESPRITE_SEQ_ATTACK_BACKSLASH (12) / attack A3"),
    "A4": ("attack_4", "attack variant A4"),
    "A5": ("attack_5", "CGAMESPRITE_SEQ_ATTACK_JAB (13) / attack A5"),
    "A6": ("attack_6", "attack variant A6"),
    "A7": ("attack_7", "attack variant A7"),
    "A8": ("attack_8", "attack variant A8"),
    "A9": ("attack_9", "attack variant A9"),
    "CA": ("cast", "CGAMESPRITE_SEQ_CAST (2) / CGAMESPRITE_SEQ_CONJURE (3)"),
    "SP": ("conjure", "CGAMESPRITE_SEQ_CONJURE (3)"),
    "SL": ("sleep", "CGAMESPRITE_SEQ_SLEEP (17)"),
    "DE": ("die", "CGAMESPRITE_SEQ_DIE (5)"),
    "GH": ("damage", "CGAMESPRITE_SEQ_DAMAGE (4)"),
    "GU": ("awake", "CGAMESPRITE_SEQ_AWAKE (1)"),
    "SC": ("ready", "CGAMESPRITE_SEQ_READY (7) / EMERGE (14) / HIDE (15)"),
    "SD": ("head_turn", "CGAMESPRITE_SEQ_HEAD_TURN (6)"),
    "TW": ("twitch", "CGAMESPRITE_SEQ_TWITCH (9)"),
    "SA": ("special_attack_sa", "special attack / shoot SA BAM"),
    "SX": ("special_attack_sx", "special attack SX BAM"),
    "SS": ("special_attack_ss", "special attack SS BAM"),
    "W2": ("w2_layer", "W2 secondary layer/animation"),
    "G1": ("stand_1", "G1 stand/walk sequence group"),
    "G2": ("stand_2", "G2 group"),
    "G3": ("stand_3", "G3 group"),
}

# Character (0x5000/0x6000) G1 BAMs carry 11 sequence blocks x 9 directions
# (99 cycles). The engine selects one variant resource per sequence block:
#   SetSequence cases in CGameAnimationTypeCharacter.cpp (see report).
CHARACTER_G1_BLOCK_NAMES = {
    0: "walk",
    1: "ready",
    2: "head_turn_a",
    3: "ready_alt",
    4: "damage",
    5: "die",
    6: "twitch",
    7: "head_turn_b",
    8: "head_turn_c",
    9: "awake",
    10: "sleep",
}
# Resource suffix digit -> block(s) the engine reads from that BAM.
CHARACTER_G1_VARIANT_BLOCKS = {
    "": [1],
    "1": [0],
    "2": [2],
    "3": [3],
    "4": [4],
    "5": [5],
    "6": [6],
    "7": [7],
    "8": [8],
    "9": [9, 10],
}

# Engine facings for a cycle offset under default MIRROR_BAM=1.
# 9-direction (Character/Monster): cycle = 9*seq + dir (dir<=8) else 9*seq - dir + 16.
FACINGS_9DIR = {
    0: [0], 1: [1, 15], 2: [2, 14], 3: [3, 13], 4: [4, 12],
    5: [5, 11], 6: [6, 10], 7: [7, 9], 8: [8],
}
# 5-direction MonsterIcewind/Large/Ankheg: cycle = dir//2 or ((17-dir)%16)//2.
FACINGS_5DIR = {
    0: [0, 1], 1: [2, 3, 14, 15], 2: [4, 5, 12, 13],
    3: [6, 7, 10, 11], 4: [8, 9],
}
# Extension *E BAMs (8 cycles, 0..4 empty, 5..7 populated) are read only when
# MIRROR_BAM=0; offsets 5..7 correspond to facings 10..15.
FACINGS_8EXT = {
    5: [10, 11], 6: [12, 13], 7: [14, 15],
}


# --------------------------------------------------------------------- helpers

def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def write_json(path: Path, obj, indent: int | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp{os.getpid()}")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=indent, separators=None if indent else (",", ":"))
        f.write("\n")
    os.replace(tmp, path)


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def epx_scale2x_idx(a: np.ndarray) -> np.ndarray:
    """One Scale2x/EPX pass on a 2-D uint8 palette-index map (edge padding)."""
    p = np.pad(a, 1, mode="edge")
    P = a
    A = p[:-2, 1:-1]  # up
    D = p[2:, 1:-1]   # down
    C = p[1:-1, :-2]  # left
    B = p[1:-1, 2:]   # right
    tl = np.where((C == A) & (C != D) & (A != B), A, P)
    tr = np.where((A == B) & (A != C) & (B != D), B, P)
    bl = np.where((C == D) & (C != A) & (D != B), C, P)
    br = np.where((D == B) & (D != A) & (B != C), B, P)
    h, w = a.shape
    out = np.empty((h * 2, w * 2), dtype=np.uint8)
    out[0::2, 0::2] = tl
    out[0::2, 1::2] = tr
    out[1::2, 0::2] = bl
    out[1::2, 1::2] = br
    return out


def epx_x4_idx(a: np.ndarray) -> np.ndarray:
    """Two Scale2x/EPX passes: palette-index x4, no new index values."""
    return epx_scale2x_idx(epx_scale2x_idx(a))


def parse_resref(name: str, names_set: set[str]) -> dict:
    """Split a BAM resref into stem, sequence code, variant digit, extension."""
    ext = False
    base = name
    if len(base) > 2 and base.endswith("E") and base[:-1] in names_set:
        ext = True
        base = base[:-1]
    code = None
    variant = ""
    pos = None
    m = re.search(r"(G[123])(\d?)$", base)
    if m:
        code = m.group(1)
        variant = m.group(2) or ""
        pos = m.start()
    else:
        for cand in sorted(SEQ_CODES, key=len, reverse=True):
            if base.endswith(cand):
                code = cand
                pos = len(base) - len(cand)
                break
    if code is None:
        # Fallback: last two characters; keeps grouping/inventory readable.
        code = base[-2:] if len(base) >= 2 else base
        pos = len(base) - len(code)
    stem = base[:pos] or base
    return {"stem": stem, "code": code, "variant": variant, "extension": ext}


def palette_model(bam) -> str:
    """Detect the IWD2 false-colour 7-range key palette (characters/NPCs)."""
    pal = bam.palette_rgb()
    if len(pal) >= 17 and pal[4] == (255, 255, 255) and pal[5] == (225, 225, 225) \
            and pal[16] == (246, 255, 255):
        return "false_color_ranges"
    return "fixed"


def cycle_block_model(cycle_count: int) -> tuple[str, int]:
    """Return (direction_model, cycles_per_block)."""
    if cycle_count == 0:
        return "empty", 0
    if cycle_count % 9 == 0:
        return "nine_direction_block", 9
    if cycle_count == 5:
        return "five_direction", 5
    if cycle_count % 8 == 0:
        return "eight_slot_block", 8
    return "linear_cycles", cycle_count


def facings_for(model: str, offset: int, is_extension: bool) -> list[int] | None:
    if model == "nine_direction_block":
        return FACINGS_9DIR.get(offset)
    if model in ("five_direction", "eight_slot_block"):
        if is_extension:
            return FACINGS_8EXT.get(offset)
        if model == "five_direction":
            return FACINGS_5DIR.get(offset)
        # Full 8-slot block: 16-facing/five-direction convention; the base
        # offsets 0..4 are the same five compass directions. Offsets 5..7
        # on a fully populated 8-cycle block are class-specific.
        return FACINGS_5DIR.get(offset) if offset <= 4 else None
    return None


def frame_indices(bam, bam_bytes: bytes, e: int) -> bytes:
    """Decode one frame entry, tolerating zero-dim entries that share an offset.

    Two ANManim BAMs (MWY2G22 / MWYVG22) carry 2x0 placeholder entries 68/69
    sharing entry 70's offset; parse_bam caches the zero-size decode for the
    shared offset, so re-decode directly from the BAM bytes when lengths differ.
    """
    f = bam.frames[e]
    idx = bam.indices[e]
    if len(idx) == f.width * f.height:
        return idx
    start = f.data_offset
    if f.compressed:
        idx, _ = decode_rle(bam_bytes, f.width, f.height,
                            bam.transparent_index, start)
    else:
        idx = bytes(bam_bytes[start:start + f.width * f.height])
    if len(idx) != f.width * f.height:
        raise RuntimeError(f"frame {e} decode length {len(idx)} != "
                           f"{f.width}*{f.height}")
    return idx


def union_canvas(frames: list[dict]) -> dict:
    drawable = [fr for fr in frames if not fr["all_transparent"]]
    blank = [fr["index"] for fr in frames if fr["all_transparent"]]
    use = drawable if drawable else frames
    if not use:
        u = {"left": 0, "top": 0, "right": 0, "bottom": 0, "width": 0, "height": 0,
             "origin_x": 0, "origin_y": 0}
    else:
        left = min(-fr["center_x"] for fr in use)
        top = min(-fr["center_y"] for fr in use)
        right = max(fr["width"] - fr["center_x"] for fr in use)
        bottom = max(fr["height"] - fr["center_y"] for fr in use)
        u = {
            "left": left, "top": top, "right": right, "bottom": bottom,
            "width": right - left, "height": bottom - top,
            "origin_x": -left, "origin_y": -top,
        }
    u.update({
        "left_x4": u["left"] * SCALE, "top_x4": u["top"] * SCALE,
        "right_x4": u["right"] * SCALE, "bottom_x4": u["bottom"] * SCALE,
        "width_x4": u["width"] * SCALE, "height_x4": u["height"] * SCALE,
        "origin_x_x4": u["origin_x"] * SCALE,
        "origin_y_x4": u["origin_y"] * SCALE,
        "excludes_all_transparent_frames": bool(blank),
        "frame_placement_rule":
            "1x: frame top-left at (origin_x - center_x, origin_y - center_y); "
            "x4: top-left at (origin_x_x4 - center_x_x4, origin_y_x4 - "
            "center_y_x4); all-transparent frames are blank (draw nothing)",
    })
    return u


def roundtrip_rgb_mae(src_idx: np.ndarray, out_idx: np.ndarray, pal_rgb: np.ndarray) -> float:
    """BOX 4x4 downscale of the x4 indexed output -> RGB MAE vs source (0..255).

    Uses premultiplied-free grey-background flattening matching
    sprite_deterministic_upscale.frame_metrics (BG=(84,84,84), alpha 0 for
    index 0, 255 otherwise).
    """
    h, w = src_idx.shape
    out_rgba = np.zeros((h * 4, w * 4, 4), dtype=np.float64)
    opaque = out_idx != 0
    out_rgba[..., :3] = pal_rgb[out_idx]
    out_rgba[..., 3] = np.where(opaque, 255.0, 0.0)
    bg = 84.0
    a = out_rgba[..., 3:4] / 255.0
    flat = out_rgba[..., :3] * a + bg * (1.0 - a)
    back = flat.reshape(h, 4, w, 4, 3).mean(axis=(1, 3))
    src_rgb = pal_rgb[src_idx].astype(np.float64)
    src_a = (src_idx != 0)[..., None]
    src_flat = np.where(src_a, src_rgb, bg)
    if not src_a.any():
        return 0.0
    return float(np.abs(back[src_a[:, :, 0]] - src_flat[src_a[:, :, 0]]).mean())


def verify_frame(src_idx: np.ndarray, out_idx: np.ndarray, pal_rgb: np.ndarray,
                 compute_rgb: bool) -> dict:
    h, w = src_idx.shape
    used = np.unique(src_idx)
    out_used = np.unique(out_idx)
    new_vals = np.setdiff1d(out_used, used, assume_unique=True)
    # membership violations: every output pixel must be an index present in src
    if new_vals.size:
        mem_v = int(out_idx.size - np.isin(out_idx, used, assume_unique=False).sum())
        new_colours = int(new_vals.size)
    else:
        mem_v = 0
        new_colours = 0
    blocks = out_idx.reshape(h, 4, w, 4)
    present = (blocks == src_idx[:, None, :, None]).any(axis=(1, 3))
    src_in_block_missing = int((~present).sum())
    # BOX downscale alpha mask: opaque if >= 8 of 16 subpixels are non-zero.
    op_per_block = (blocks != 0).sum(axis=(1, 3))
    box_opaque = op_per_block >= 8
    src_opaque = src_idx != 0
    alpha_viol = int(np.count_nonzero(box_opaque != src_opaque))
    inter = int(np.count_nonzero(box_opaque & src_opaque))
    union = int(np.count_nonzero(box_opaque | src_opaque))
    alpha_iou = 1.0 if union == 0 else inter / union
    shadow_src = int(np.count_nonzero(src_idx == 1))
    shadow_x4 = int(np.count_nonzero(out_idx == 1))
    shadow_ok = (shadow_src == 0 and shadow_x4 == 0) or (shadow_src > 0 and shadow_x4 > 0)
    # index 0 stays the transparent index; every output 0 comes from a source 0
    # neighbour copy (no non-zero index is remapped to 0, no 0 remapped away).
    trans_src = int(np.count_nonzero(src_idx == 0))
    trans_x4 = int(np.count_nonzero(out_idx == 0))
    trans_ok = (trans_src == 0 and trans_x4 == 0) or (trans_src > 0 and trans_x4 > 0)
    v = {
        "palette_membership_violations": mem_v,
        "new_colours": new_colours,
        "semi_transparent_px": 0,
        "source_index_missing_in_4x4_blocks": src_in_block_missing,
        "box_alpha_violations": alpha_viol,
        "box_alpha_iou": round(alpha_iou, 6),
        "shadow_index_ok": bool(shadow_ok),
        "transparent_index_ok": bool(trans_ok),
        "shadow_px_src": shadow_src,
        "shadow_px_x4": shadow_x4,
        "transparent_px_src": trans_src,
        "transparent_px_x4": trans_x4,
    }
    if compute_rgb:
        v["box_roundtrip_rgb_mae"] = round(
            roundtrip_rgb_mae(src_idx, out_idx, pal_rgb), 4)
    return v


def aggregate_verify(frames: list[dict]) -> dict:
    keys = [k for k in frames[0]["verify"] if k not in (
        "shadow_index_ok", "transparent_index_ok", "box_alpha_iou",
        "shadow_px_src", "shadow_px_x4", "transparent_px_src", "transparent_px_x4")]
    out = {
        "frames_checked": len(frames),
        "palette_membership_violations": sum(f["verify"]["palette_membership_violations"] for f in frames),
        "new_colours": sum(f["verify"]["new_colours"] for f in frames),
        "semi_transparent_px": 0,
        "source_index_missing_in_4x4_blocks": sum(f["verify"]["source_index_missing_in_4x4_blocks"] for f in frames),
        "box_alpha_violations": sum(f["verify"]["box_alpha_violations"] for f in frames),
        "box_alpha_iou_min": min(f["verify"]["box_alpha_iou"] for f in frames),
        "shadow_index_all_ok": all(f["verify"]["shadow_index_ok"] for f in frames),
        "transparent_index_all_ok": all(f["verify"]["transparent_index_ok"] for f in frames),
    }
    del keys
    rgb = [f["verify"]["box_roundtrip_rgb_mae"] for f in frames
           if "box_roundtrip_rgb_mae" in f["verify"]]
    if rgb:
        out["box_roundtrip_rgb_mae_sampled_frames"] = len(rgb)
        out["box_roundtrip_rgb_mae_mean"] = round(float(np.mean(rgb)), 4)
        out["box_roundtrip_rgb_mae_max"] = round(float(np.max(rgb)), 4)
    return out


# ------------------------------------------------------- resource processing

def select_cycles(bam, bif_stem: str, name: str, parsed: dict,
                  names_set: set[str]) -> tuple[list[dict], list[dict], str, int, dict]:
    """Return (exported cycle descriptors, skipped cycles, model, dirs, flags)."""
    cycle_count = bam.cycle_count
    model, dirs = cycle_block_model(cycle_count)
    counts = [c.frames for c in bam.cycles]
    flags = {}
    # Detect an *E extension BAM: 8 slots, 0..4 empty, 5..7 populated.
    is_ext = False
    if model == "eight_slot_block" and cycle_count == 8 and all(x == 0 for x in counts[:5]) \
            and any(x > 0 for x in counts[5:]):
        is_ext = True
        flags["extension_bam"] = True
        flags["requires_mirror_bam_0"] = True
        flags["note"] = ("extension-direction BAM (cycles 5..7); loaded by "
                         "CGameAnimationTypeMonsterIcewind/Large/... only when "
                         "MIRROR_BAM=0 (engine default is MIRROR_BAM=1)")

    # Character G1 (99 cycles, body resources in ANMchar) variant selection.
    allowed_blocks: set[int] | None = None
    g1_variant_mode = False
    if bif_stem == "ANMCHAR" and parsed["code"] == "G1" and cycle_count == 99 \
            and parsed["variant"] in CHARACTER_G1_VARIANT_BLOCKS and not parsed["extension"]:
        # ANMchar body G1 resources: each variant resource is used for specific
        # sequence block(s); other blocks are unused copies in this file.
        g1_variant_mode = True
        allowed_blocks = set(CHARACTER_G1_VARIANT_BLOCKS[parsed["variant"]])
        flags["character_g1_variant"] = parsed["variant"] or "(none)"
        flags["selected_blocks"] = sorted(allowed_blocks)
    elif bif_stem == "ANMWEAP" and parsed["code"] == "G1" and cycle_count == 99:
        # Character weapon/equipment layer: one 99-cycle G1 BAM covers all
        # 11 sequence blocks x 9 directions (no variant digits).
        allowed_blocks = set(range(11))
        flags["character_weapon_g1_all_blocks"] = True

    exported: list[dict] = []
    skipped: list[dict] = []
    for cy in range(cycle_count):
        frames = bam.cycles[cy].frames
        block = cy // dirs if dirs else 0
        offset = cy % dirs if dirs else cy
        if allowed_blocks is not None and block not in allowed_blocks:
            skipped.append({
                "cycle": cy, "reason": "unused_sequence_slot_in_character_g1_variant",
                "block": block, "offset": offset, "frames": frames,
            })
            continue
        if frames == 0:
            skipped.append({"cycle": cy, "reason": "empty_cycle",
                            "block": block, "offset": offset, "frames": 0})
            continue
        lut = bam.cycle_frames(cy)
        real_entries = [e for e in lut if e is not None]
        if not real_entries:
            skipped.append({"cycle": cy, "reason": "all_lut_entries_null",
                            "block": block, "offset": offset, "frames": frames})
            continue
        # sequence label for grouping / directory
        code = parsed["code"]
        variant = parsed["variant"]
        seq_label = None
        if code == "G1" and cycle_count == 99 and (bif_stem == "ANMCHAR" or bif_stem == "ANMWEAP"):
            seq_label = CHARACTER_G1_BLOCK_NAMES.get(block, f"g1_block_{block:02d}")
            seq_note = ("CGameAnimationTypeCharacter G1 sequence block "
                        f"{block} (9-dir cycles {block * 9}..{block * 9 + 8})")
        elif code == "CA" and model == "nine_direction_block" and cycle_count // 9 == 8:
            seq_label = "cast" if block % 2 == 1 else "conjure"
            seq_note = ("CGameAnimationTypeCharacter CA block "
                        f"{block} ({'CAST' if block % 2 else 'CONJURE'} variant)")
        else:
            base_name, base_note = SEQ_CODES.get(code, (f"seq_{code.lower()}", f"BAM suffix {code}"))
            seq_note = base_note
            nblocks = (cycle_count // dirs) if dirs else 1
            if nblocks > 1:
                seq_label = f"{base_name}_block{block:02d}"
                seq_note += f", sequence block {block}"
            else:
                seq_label = base_name
        ext_note = " (extension directions, MIRROR_BAM=0)" if is_ext else ""
        cy_facings = facings_for(model, offset, is_ext)
        rec = {
            "cycle": cy,
            "sequence": seq_label,
            "sequence_note": seq_note + ext_note,
            "block": block,
            "bam_direction": offset,
            "cycle_start": bam.cycles[cy].start,
            "lut_len": frames,
            "lut": lut,
            "frame_count": len(real_entries),
            "frame_entries": real_entries,
            "cycle_model": model,
            "extension_cycle": bool(is_ext),
            "requires_mirror_bam_0": bool(is_ext),
            "engine_facings_default_mirror": cy_facings,
        }
        exported.append(rec)
    return exported, skipped, model, dirs, flags


def process_resource(raw: bytes, *, name: str, bif_stem: str, source_name: str,
                     names_set: set[str], res_dir: Path, sample_stride: int,
                     verify_rgb: bool) -> tuple[dict, dict]:
    """Process one BAM into res_dir (already a temp dir); return (manifest, summary)."""
    t0 = time.time()
    is_bamc = raw[:8] == b"BAMCV1  "
    bam_bytes = decode_bamc(raw) if is_bamc else raw
    bam = parse_bamc_or_bam(raw)
    parsed = parse_resref(name, names_set)
    model = palette_model(bam)
    pal_rgb = np.array(bam.palette_rgb(), dtype=np.uint8)
    pal_path = res_dir / "palette.pal"
    pal_path.write_bytes(bam.palette)

    exported, skipped, dir_model, dirs, flags = select_cycles(
        bam, bif_stem, name, parsed, names_set)

    cycles_meta: list[dict] = []
    frame_counter = 0
    total_src_px = 0
    total_x4_px = 0
    idx_bytes = 0
    sample_count = 0
    sampled_rgb_values = []
    exports_by_seq: dict[str, list[int]] = defaultdict(list)
    oddities = Counter()
    exported_entries: set[int] = set()
    duplicate_entry_slots = 0
    all_verify_frames: list[dict] = []
    # Frame entries may be referenced by many cycle slots (common in
    # multi-block BAMs, e.g. 2,196 CA slots from 270 entries).  EPX is
    # deterministic per entry, so compute once and hard-link duplicate slot
    # files to the first copy; manifest paths keep the per-slot convention.
    entry_cache: dict[int, dict] = {}
    unique_idx_bytes = 0

    for cy in exported:
        cy_out = dict(cy)
        seq_dir = cy["sequence"]
        cdir = res_dir / seq_dir / f"cycle{cy['cycle']:02d}_dir{cy['bam_direction']:02d}"
        cdir.mkdir(parents=True, exist_ok=True)
        frames_meta = []
        for fi, e in enumerate(cy["frame_entries"]):
            f = bam.frames[e]
            rel_idx = f"{seq_dir}/cycle{cy['cycle']:02d}_dir{cy['bam_direction']:02d}/frame_{fi:02d}.idx"
            abs_idx = res_dir / rel_idx
            cached = entry_cache.get(e)
            if cached is not None:
                # Helpers/caches already computed; hard-link identical bytes.
                src_abs = res_dir / cached["canonical_idx"]
                try:
                    os.link(src_abs, abs_idx)
                except OSError:
                    abs_idx.write_bytes(src_abs.read_bytes())
                idx_raw = cached["idx_raw"]
                out_bytes = cached["out_bytes"]
                v = dict(cached["verify"])
                src_px = cached["src_px"]
                transparent_px = cached["transparent_px"]
                shadow_px = cached["shadow_px"]
                opaque_px = cached["opaque_px"]
                compute_rgb = False
                cached["duplicates"] += 1
            else:
                idx_raw = frame_indices(bam, bam_bytes, e)
                src_idx = np.frombuffer(idx_raw, dtype=np.uint8).reshape(f.height, f.width) \
                    if f.width and f.height else np.zeros((0, 0), dtype=np.uint8)
                if f.width == 0 or f.height == 0:
                    oddities["zero_dimension_frames"] += 1
                    out_idx = np.zeros((0, 0), dtype=np.uint8)
                else:
                    out_idx = epx_x4_idx(src_idx)
                out_bytes = out_idx.tobytes()
                src_px = f.width * f.height
                compute_rgb = verify_rgb and (
                    fi == 0 or (sample_count % sample_stride == 0))
                if compute_rgb and src_px:
                    sample_count += 1
                v = verify_frame(src_idx, out_idx, pal_rgb, compute_rgb and src_px > 0)
                if compute_rgb and src_px:
                    sampled_rgb_values.append(v["box_roundtrip_rgb_mae"])
                abs_idx.write_bytes(out_bytes)
                transparent_px = int(np.count_nonzero(src_idx == 0)) if src_px else 0
                shadow_px = int(np.count_nonzero(src_idx == 1)) if src_px else 0
                opaque_px = src_px - transparent_px
                entry_cache[e] = {
                    "canonical_idx": rel_idx, "idx_raw": idx_raw,
                    "out_bytes": out_bytes, "verify": v,
                    "src_px": src_px, "transparent_px": transparent_px,
                    "shadow_px": shadow_px, "opaque_px": opaque_px,
                    "duplicates": 0,
                }
                unique_idx_bytes += len(out_bytes)
            frame_counter += 1
            total_src_px += src_px
            total_x4_px += f.width * SCALE * f.height * SCALE
            idx_bytes += len(out_bytes)
            fr_meta = {
                "index": fi,
                "frame_entry": e,
                "width": f.width, "height": f.height,
                "width_x4": f.width * SCALE, "height_x4": f.height * SCALE,
                "center_x": f.center_x, "center_y": f.center_y,
                "center_x_x4": f.center_x * SCALE,
                "center_y_x4": f.center_y * SCALE,
                "transparent_px": transparent_px,
                "shadow_px": shadow_px,
                "opaque_px": opaque_px,
                "all_transparent": opaque_px == 0,
                "placeholder_1x1": f.width == 1 and f.height == 1,
                "zero_dimension_frame": f.width == 0 or f.height == 0,
                "idx": rel_idx,
                "idx_sha256": sha256_bytes(out_bytes),
                "source_idx_sha256": sha256_bytes(idx_raw),
                "verify": v,
            }
            if fr_meta["all_transparent"]:
                oddities["all_transparent_frames"] += 1
            if fr_meta["placeholder_1x1"]:
                oddities["placeholder_1x1_frames"] += 1
            if e in exported_entries:
                duplicate_entry_slots += 1
            exported_entries.add(e)
            frames_meta.append(fr_meta)
        blank_frames = [fr["index"] for fr in frames_meta if fr["all_transparent"]]
        cy_out.update({
            "dir": f"{seq_dir}/cycle{cy['cycle']:02d}_dir{cy['bam_direction']:02d}",
            "frame_count": len(frames_meta),
            "frame_entries": [fr["frame_entry"] for fr in frames_meta],
            "all_transparent_frames": blank_frames,
            "sizes": {
                "min_width": min(fr["width"] for fr in frames_meta),
                "max_width": max(fr["width"] for fr in frames_meta),
                "min_height": min(fr["height"] for fr in frames_meta),
                "max_height": max(fr["height"] for fr in frames_meta),
            },
            "centers": {
                "min_x": min(fr["center_x"] for fr in frames_meta),
                "max_x": max(fr["center_x"] for fr in frames_meta),
                "min_y": min(fr["center_y"] for fr in frames_meta),
                "max_y": max(fr["center_y"] for fr in frames_meta),
            },
            "union_canvas": union_canvas(frames_meta),
            "frames": frames_meta,
        })
        cycles_meta.append(cy_out)
        exports_by_seq[seq_dir].append(cy["cycle"])
        all_verify_frames.extend(frames_meta)

    verify_agg = aggregate_verify(all_verify_frames) if all_verify_frames else {
        "frames_checked": 0}
    if sampled_rgb_values:
        verify_agg["box_roundtrip_rgb_mae_sampled_frames"] = len(sampled_rgb_values)
        verify_agg["box_roundtrip_rgb_mae_mean"] = round(
            float(np.mean(sampled_rgb_values)), 4)
        verify_agg["box_roundtrip_rgb_mae_max"] = round(
            float(np.max(sampled_rgb_values)), 4)
    if duplicate_entry_slots:
        oddities["duplicate_frame_entries_in_exported_cycles"] = duplicate_entry_slots
    if skipped:
        oddities["skipped_cycles"] = len(skipped)

    manifest = {
        "schema_version": SCHEMA_VERSION,
        "generator": GENERATOR,
        "generator_version": GENERATOR_VERSION,
        "resource": name,
        "bif": source_name,
        "creature": parsed["stem"],
        "sequence_code": parsed["code"],
        "sequence_variant": parsed["variant"],
        "extension": parsed["extension"],
        "source": {
            "bif": source_name,
            "raw_size": len(raw),
            "decoded_bam_size": len(bam_bytes),
            "container": "BAMC" if is_bamc else "BAM",
            "raw_sha256": sha256_bytes(raw),
            "decoded_bam_sha256": sha256_bytes(bam_bytes),
            "frame_entry_count": bam.frame_count,
            "cycle_count": bam.cycle_count,
            "transparent_index": bam.transparent_index,
            "shadow_index": bam.shadow_index(),
            "palette_bin": "palette.pal",
            "palette_sha256": sha256_bytes(bam.palette),
            "palette_format": "raw 1024-byte BAM palette: 256 x RGBQUAD "
                              "(B,G,R,reserved) little-endian as stored",
        },
        "palette_model": model,
        "palette_model_note": (
            "false-colour runtime palette: indices 4..87 are seven 12-entry "
            "colour ranges (metal, minor_cloth, main_cloth, skin, leather, "
            "armor, hair) substituted at run time via CVidPalette::SetRange; "
            "index 0 transparent, index 1 black shadow; output stays indexed "
            "so SetRange works unchanged"
            if model == "false_color_ranges" else
            "fixed real-colour palette (no runtime colour ranges); index 0 "
            "transparent, index 1 black shadow"),
        "direction_model": dir_model,
        "direction_model_detail": {
            "cycles_per_block": dirs,
            "blocks": (bam.cycle_count // dirs) if dirs else 1,
            "default_mirror_bam": 1,
            "mirror_rule":
                "MIRROR_BAM=1 default: half the facings reuse the stored "
                "cycles horizontally mirrored",
        },
        "flags": flags,
        "all_cycle_frame_counts": [c.frames for c in bam.cycles],
        "all_cycle_lut_starts": [c.start for c in bam.cycles],
        "exported_cycles": {k: v for k, v in exports_by_seq.items()},
        "exported_frame_entries": len(exported_entries),
        "unique_idx_bytes": unique_idx_bytes,
        "cycles": cycles_meta,
        "skipped_cycles": skipped,
        "oddities": dict(oddities),
        "verification": verify_agg,
        "conventions": {
            "scale": 4,
            "method": "two Scale2x/EPX passes on the palette-index map",
            "idx": "raw palette indices, uint8, row-major, width_x4*height_x4 "
                   "bytes; index 0 transparent, index 1 shadow; palette from "
                   "palette.pal; no alpha channel",
            "palette": "raw 1024-byte BAM palette, byte-identical to source BAM",
            "centres": "signed 1x pixels in centre_x/center_y (source "
                       "convention); centre_x_x4/center_y_x4 are the x4 "
                       "logical equivalents",
            "frame_names": "frame_NN = Nth frame of the cycle LUT (NN starts at 0)",
            "draw_rule": "1x: top-left=(anchor_x-center_x, anchor_y-center_y); "
                         "x4: top-left=(anchor_x4-center_x_x4, anchor_y4-"
                         "center_y_x4)",
        },
    }
    summary = {
        "resource": name,
        "status": "ok",
        "creature": parsed["stem"],
        "sequence_code": parsed["code"],
        "sequence_variant": parsed["variant"],
        "extension": parsed["extension"],
        "category": "weapon_layer" if bif_stem == "ANMWEAP" else (
            "other" if bif_stem == "ANMGEN" else "creature_animation"),
        "palette_model": model,
        "direction_model": dir_model,
        "cycles_total": bam.cycle_count,
        "cycles_exported": len(cycles_meta),
        "cycles_skipped": len(skipped),
        "frames_exported": frame_counter,
        "source_px": total_src_px,
        "x4_px": total_x4_px,
        "idx_bytes": idx_bytes,
        "unique_idx_bytes": unique_idx_bytes,
        "palette_sha256": manifest["source"]["palette_sha256"],
        "raw_sha256": manifest["source"]["raw_sha256"],
        "raw_bytes": len(raw),
        "frame_entry_count": bam.frame_count,
        "exported_frame_entries": len(exported_entries),
        "all_transparent_frames": oddities.get("all_transparent_frames", 0),
        "placeholder_1x1_frames": oddities.get("placeholder_1x1_frames", 0),
        "zero_dimension_frames": oddities.get("zero_dimension_frames", 0),
        "skipped_cycles_detail": skipped[:8],
        "manifest": f"{name}/manifest.json",
        "wall_clock_s": round(time.time() - t0, 3),
        "verification": {
            k: verify_agg.get(k) for k in (
                "frames_checked", "palette_membership_violations",
                "new_colours", "semi_transparent_px",
                "source_index_missing_in_4x4_blocks", "box_alpha_violations",
                "box_alpha_iou_min", "shadow_index_all_ok",
                "transparent_index_all_ok", "box_roundtrip_rgb_mae_mean",
                "box_roundtrip_rgb_mae_max", "box_roundtrip_rgb_mae_sampled_frames")
            if k in verify_agg
        },
    }
    write_json(res_dir / "manifest.json", manifest, indent=1)
    return manifest, summary


# ------------------------------------------------------------ BIF processing

def cre_inventory(game: GameData) -> dict:
    """Count CRE files and distinct animation IDs (IWD2 CRE header offset 0x28)."""
    ids = Counter()
    by_source = Counter()
    bad = 0
    for (resref, rtype), kr in game.resources.items():
        if rtype != TYPE_CRE:
            continue
        try:
            b = game.biff(kr.bif_index).read(kr.locator)
            if len(b) <= CRE_ANIM_TYPE_OFFSET + 2:
                bad += 1
                continue
            aid = struct.unpack_from("<H", b, CRE_ANIM_TYPE_OFFSET)[0]
            ids[aid] += 1
            by_source[game.bif_names[kr.bif_index]] += 1
        except Exception:
            bad += 1
    ov_dir = find_ci(game.game_dir, "override")
    ov_count = 0
    if ov_dir and os.path.isdir(ov_dir):
        for fn in sorted(os.listdir(ov_dir)):
            if not fn.lower().endswith(".cre"):
                continue
            try:
                b = (Path(ov_dir) / fn).read_bytes()
                if b[:4] == b"CRE " and len(b) > CRE_ANIM_TYPE_OFFSET + 2:
                    aid = struct.unpack_from("<H", b, CRE_ANIM_TYPE_OFFSET)[0]
                    ids[aid] += 1
                    ov_count += 1
                    by_source["override"] += 1
            except Exception:
                bad += 1
    class_counts = Counter()
    for aid, n in ids.items():
        class_counts[f"0x{aid & 0xF000:04X}"] += n
    return {
        "creature_files": sum(ids.values()),
        "override_creature_files": ov_count,
        "distinct_animation_ids": len(ids),
        "animation_id_class_counts": dict(sorted(class_counts.items())),
        "animation_id_top": [
            {"animation_id": f"0x{aid:04X}", "creature_files": n}
            for aid, n in ids.most_common(30)
        ],
        "parse_failures": bad,
        "source_note": "IWD2 CRE animationType at offset 0x28 (verified against "
                       "CCreatureFileHeader / CGameSprite::Unmarshal)",
    }


def _worker_init(game_dir: str, bif_stem: str, key_name: str, bif_index: int):
    g = GameData(game_dir)
    _WORKER.clear()
    _WORKER.update(
        game=g, bif=g.biff(bif_index), bif_stem=bif_stem, key_name=key_name)


_WORKER: dict = {}


def _worker_task(task: dict) -> dict:
    """Process one resource inside a worker process (or in-process)."""
    name = task["name"]
    bif_stem = task["bif_stem"]
    key_name = task["key_name"]
    res_dir = Path(task["res_dir"])
    raw = _WORKER["bif"].read(task["locator"])
    names_set = task["names_set"]
    tmp_dir = res_dir.parent / f".{name}.tmp{os.getpid()}"
    if tmp_dir.exists():
        shutil.rmtree(tmp_dir)
    tmp_dir.mkdir(parents=True)
    t0 = time.time()
    try:
        _manifest, summary = process_resource(
            raw, name=name, bif_stem=bif_stem, source_name=key_name,
            names_set=names_set, res_dir=tmp_dir,
            sample_stride=task["sample_stride"],
            verify_rgb=task["verify_rgb"])
        if res_dir.exists():
            shutil.rmtree(res_dir)
        os.replace(tmp_dir, res_dir)
        summary["wall_clock_s"] = round(time.time() - t0, 3)
        return summary
    except Exception as exc:  # keep going; report per-resource failure
        if tmp_dir.exists():
            shutil.rmtree(tmp_dir, ignore_errors=True)
        return {"resource": name, "status": "failed", "error": repr(exc),
                "manifest": None}


def _existing_summary(name: str, existing: dict, raw_sha: str,
                      category: str) -> dict:
    return {
        "resource": name,
        "status": "existing",
        "creature": existing.get("creature"),
        "sequence_code": existing.get("sequence_code"),
        "sequence_variant": existing.get("sequence_variant"),
        "extension": existing.get("extension"),
        "category": category,
        "palette_model": existing.get("palette_model"),
        "direction_model": existing.get("direction_model"),
        "cycles_total": existing["source"]["cycle_count"],
        "cycles_exported": len(existing.get("cycles", [])),
        "cycles_skipped": len(existing.get("skipped_cycles", [])),
        "frames_exported": sum(c["frame_count"] for c in existing.get("cycles", [])),
        "source_px": sum(fr["width"] * fr["height"]
                         for c in existing.get("cycles", [])
                         for fr in c["frames"]),
        "x4_px": sum(fr["width_x4"] * fr["height_x4"]
                     for c in existing.get("cycles", [])
                     for fr in c["frames"]),
        "idx_bytes": sum(fr["width_x4"] * fr["height_x4"]
                         for c in existing.get("cycles", [])
                         for fr in c["frames"]),
        "unique_idx_bytes": existing.get("unique_idx_bytes", sum(
            fr["width_x4"] * fr["height_x4"]
            for c in existing.get("cycles", [])
            for fr in c["frames"])),
        "palette_sha256": existing["source"]["palette_sha256"],
        "raw_sha256": raw_sha,
        "raw_bytes": existing["source"]["raw_size"],
        "frame_entry_count": existing["source"]["frame_entry_count"],
        "exported_frame_entries": existing.get("exported_frame_entries", 0),
        "all_transparent_frames": existing.get("oddities", {}).get(
            "all_transparent_frames", 0),
        "placeholder_1x1_frames": existing.get("oddities", {}).get(
            "placeholder_1x1_frames", 0),
        "zero_dimension_frames": existing.get("oddities", {}).get(
            "zero_dimension_frames", 0),
        "skipped_cycles_detail": existing.get("skipped_cycles", [])[:8],
        "manifest": f"{name}/manifest.json",
        "wall_clock_s": 0.0,
        "verification": existing.get("verification", {}),
    }


def process_bif(game: GameData, bif_stem: str, key_name: str, resources: list,
                out_root: Path, args) -> dict:
    t0 = time.time()
    bif_dir = out_root / "bifs" / bif_stem
    bif_dir.mkdir(parents=True, exist_ok=True)
    category = BIF_CATEGORY.get(bif_stem, "creature_animation")
    if category == "creature_animation":
        category = "creature_animation"
    names_set = {r for r, _ in resources}
    # Load the BIF archive once (read-only). GameData caches it.
    bif_data = game.biff(resources[0][1].bif_index)
    failures = []
    summaries = []
    skipped_existing = 0
    processed = 0
    sample_stride = max(1, int(args.rgb_sample_stride))
    tasks = []
    for name, kr in sorted(resources, key=lambda x: x[0]):
        res_dir = bif_dir / name
        manifest_path = res_dir / "manifest.json"
        raw = bif_data.read(kr.locator)
        raw_sha = sha256_bytes(raw)
        existing = None
        if manifest_path.exists() and not args.force:
            try:
                existing = json.loads(manifest_path.read_text())
                if existing.get("source", {}).get("raw_sha256") != raw_sha:
                    existing = None
            except Exception:
                existing = None
        if existing is not None:
            summaries.append(_existing_summary(name, existing, raw_sha, category))
            skipped_existing += 1
            continue
        tasks.append({
            "name": name, "locator": kr.locator, "res_dir": str(res_dir),
            "bif_stem": bif_stem, "key_name": key_name,
            "names_set": names_set, "sample_stride": sample_stride,
            "verify_rgb": not args.skip_rgb_roundtrip,
        })
    jobs = max(1, int(getattr(args, "jobs", 1)))
    if jobs > 1 and len(tasks) > 1:
        import multiprocessing as mp
        ctx = None
        try:
            ctx = mp.get_context("fork")
        except ValueError:
            ctx = None
        with ProcessPoolExecutor(
                max_workers=min(jobs, len(tasks)), mp_context=ctx,
                initializer=_worker_init,
                initargs=(os.path.abspath(os.path.expanduser(args.game)),
                          bif_stem, key_name, resources[0][1].bif_index)) as ex:
            futs = [ex.submit(_worker_task, t) for t in tasks]
            for fut in as_completed(futs):
                s = fut.result()
                summaries.append(s)
                if s.get("status") == "failed":
                    failures.append({"resource": s["resource"], "error": s.get("error")})
                else:
                    processed += 1
    else:
        _worker_init(os.path.abspath(os.path.expanduser(args.game)), bif_stem,
                     key_name, resources[0][1].bif_index)
        for t in tasks:
            s = _worker_task(t)
            summaries.append(s)
            if s.get("status") == "failed":
                failures.append({"resource": s["resource"], "error": s.get("error")})
            else:
                processed += 1
    summaries.sort(key=lambda s: s["resource"])

    status_counts = Counter(s.get("status") for s in summaries)
    ok = [s for s in summaries if s.get("status") in ("ok", "existing")]
    exported_bams = [s for s in ok if s.get("cycles_exported", 0) > 0]
    bif_wall = round(time.time() - t0, 3)
    prev_manifest_path = bif_dir / f"{bif_stem}.manifest.json"
    if processed == 0 and skipped_existing > 0 and prev_manifest_path.exists():
        try:
            prev = json.loads(prev_manifest_path.read_text())
            if isinstance(prev.get("wall_clock_s"), (int, float)):
                bif_wall = prev["wall_clock_s"]
        except Exception:
            pass
    bif_manifest = {
        "schema_version": SCHEMA_VERSION,
        "generator": GENERATOR,
        "generator_version": GENERATOR_VERSION,
        "bif": bif_stem,
        "key_name": key_name,
        "category": category,
        "category_note": (WEAPON_NOTE if category == "weapon_layer" else
                          EFFECT_NOTE if category == "other" else
                          "creature/NPC/ambient animation BAMs"),
        "generated_utc": now_utc(),
        "wall_clock_s": bif_wall,
        "counts": {
            "bams_total": len(summaries),
            "bams_ok": len(ok),
            "bams_with_exported_cycles": len(exported_bams),
            "bams_failed": len(failures),
            "resources_processed_this_run": processed,
            "resources_resumed_existing": skipped_existing,
            "cycles_total": sum(s.get("cycles_total", 0) for s in ok),
            "cycles_exported": sum(s.get("cycles_exported", 0) for s in ok),
            "cycles_skipped": sum(s.get("cycles_skipped", 0) for s in ok),
            "frames_exported": sum(s.get("frames_exported", 0) for s in ok),
            "source_px": sum(s.get("source_px", 0) for s in ok),
            "x4_px": sum(s.get("x4_px", 0) for s in ok),
            "idx_bytes": sum(s.get("idx_bytes", 0) for s in ok),
            "unique_idx_bytes": sum(s.get("unique_idx_bytes", s.get("idx_bytes", 0)) for s in ok),
            "raw_bytes": sum(s.get("raw_bytes", 0) for s in ok),
            "all_transparent_frames": sum(s.get("all_transparent_frames", 0) for s in ok),
            "placeholder_1x1_frames": sum(s.get("placeholder_1x1_frames", 0) for s in ok),
            "zero_dimension_frames": sum(s.get("zero_dimension_frames", 0) for s in ok),
        },
        "status_counts": dict(status_counts),
        "verification": {
            "palette_membership_violations": sum(
                s.get("verification", {}).get("palette_membership_violations", 0)
                for s in ok),
            "new_colours": sum(
                s.get("verification", {}).get("new_colours", 0) for s in ok),
            "semi_transparent_px": 0,
            "source_index_missing_in_4x4_blocks": sum(
                s.get("verification", {}).get("source_index_missing_in_4x4_blocks", 0)
                for s in ok),
            "box_alpha_violations": sum(
                s.get("verification", {}).get("box_alpha_violations", 0)
                for s in ok),
            "shadow_index_all_ok": all(
                s.get("verification", {}).get("shadow_index_all_ok", True)
                for s in ok),
            "transparent_index_all_ok": all(
                s.get("verification", {}).get("transparent_index_all_ok", True)
                for s in ok),
        },
        "resources": summaries,
        "failures": failures,
    }
    write_json(bif_dir / f"{bif_stem}.manifest.json", bif_manifest)
    return bif_manifest


# ----------------------------------------------------------- global inventory

def build_inventory(game: GameData, out_root: Path, bif_manifests: dict,
                    cre_info: dict, run_started: str, elapsed: float) -> dict:
    # Structural inventory straight from the KEY/BIF tables (independent of run).
    bifs_by_name: dict[str, list] = defaultdict(list)
    for (resref, rtype), kr in game.resources.items():
        if rtype == TYPE_BAM:
            bifs_by_name[game.bif_names[kr.bif_index]].append((resref, kr))
    anm_bifs = {}
    totals = Counter()
    for key_name in sorted(bifs_by_name):
        if "anm" not in key_name.lower():
            continue
        stem = Path(key_name).stem.upper()
        # skip non-animation ANM-named files if any appear outside Data/CD2/Override
        res = bifs_by_name[key_name]
        cat = BIF_CATEGORY.get(stem, "creature_animation")
        bm = bif_manifests.get(stem)
        # disk file size
        p = game._archive_path(key_name)
        file_bytes = os.path.getsize(p) if p and os.path.exists(p) else None
        subcat = cat
        if cat == "weapon_layer":
            n_equip = sum(1 for r, _ in res if r.startswith(("WPL", "WPM", "WPS", "WP", "WQ")))
            n_projectile = len(res) - n_equip
            subcat = "equipment_layer+projectile"
        entry = {
            "bif": stem,
            "key_name": key_name,
            "path": p,
            "file_bytes": file_bytes,
            "category": cat,
            "bams": len(res),
            "bams_by_prefix": dict(Counter(r[:3] for r, _ in res).most_common()),
            "run": None if bm is None else {
                "wall_clock_s": bm["wall_clock_s"],
                "counts": bm["counts"],
                "status_counts": bm["status_counts"],
                "verification": bm["verification"],
                "manifest": f"bifs/{stem}/{stem}.manifest.json",
            },
        }
        if cat == "weapon_layer":
            entry["subcategory"] = subcat
            entry["projectile_bams"] = sum(1 for r, _ in res if not r.startswith(("WPL", "WPM", "WPS", "WPT", "WPH", "WQ", "WPL")))
        anm_bifs[stem] = entry
        totals["bifs"] += 1
        totals[f"bifs_{cat}"] += 1
        totals["bams_total"] += len(res)
        totals[f"bams_{cat}"] += len(res)
        if bm is not None:
            for k, v in bm["counts"].items():
                if k in ("frames_exported", "cycles_exported", "cycles_total",
                         "source_px", "x4_px", "idx_bytes", "unique_idx_bytes",
                         "raw_bytes", "bams_failed", "all_transparent_frames",
                         "placeholder_1x1_frames", "bams_with_exported_cycles"):
                    totals[f"run_{k}"] += v
            totals["run_zero_dimension_frames"] += bm["counts"].get(
                "zero_dimension_frames", 0)
            for k, v in bm["verification"].items():
                if isinstance(v, int) and k not in ("shadow_index_all_ok",
                                                    "transparent_index_all_ok"):
                    totals[f"verify_{k}"] += v
    # Distinct creature animation family stems from processed resource summaries
    family_stems = Counter()
    sequence_counts = Counter()
    palette_models = Counter()
    direction_models = Counter()
    oddities = Counter()
    skipped_reasons = Counter()
    statuses = Counter()
    failures = []
    resources_index = []
    for stem, bm in sorted(bif_manifests.items()):
        for s in bm["resources"]:
            statuses[s.get("status")] += 1
            if s.get("status") == "failed":
                failures.append({"bif": stem, **s})
                continue
            resources_index.append({
                "bif": stem, "resource": s["resource"],
                "category": s.get("category"),
                "creature": s.get("creature"),
                "sequence_code": s.get("sequence_code"),
                "extension": s.get("extension"),
                "palette_model": s.get("palette_model"),
                "direction_model": s.get("direction_model"),
                "cycles_total": s.get("cycles_total"),
                "cycles_exported": s.get("cycles_exported"),
                "cycles_skipped": s.get("cycles_skipped"),
                "frames_exported": s.get("frames_exported"),
                "source_px": s.get("source_px"),
                "x4_px": s.get("x4_px"),
                "idx_bytes": s.get("idx_bytes"),
                "unique_idx_bytes": s.get("unique_idx_bytes"),
                "manifest": s.get("manifest"),
            })
            if s.get("category") == "creature_animation":
                family_stems[s.get("creature")] += 1
                sequence_counts[s.get("sequence_code")] += 1
            palette_models[s.get("palette_model")] += 1
            direction_models[s.get("direction_model")] += 1
            oddities["all_transparent_frames"] += s.get("all_transparent_frames", 0)
            oddities["placeholder_1x1_frames"] += s.get("placeholder_1x1_frames", 0)
            oddities["zero_dimension_frames"] += s.get("zero_dimension_frames", 0)
            for sk in (s.get("skipped_cycles_detail") or []):
                skipped_reasons[sk.get("reason")] += 1
    inv = {
        "schema_version": SCHEMA_VERSION,
        "generator": GENERATOR,
        "generator_version": GENERATOR_VERSION,
        "generated_utc": now_utc(),
        "run_started_utc": run_started,
        "run_wall_clock_s": round(elapsed, 2),
        "game_key_sha256": sha256_bytes(game.key_bytes),
        "game_dir": game.game_dir,
        "output_root": str(out_root),
        "scale": SCALE,
        "method": "two Scale2x/EPX passes on palette-index map (indexed output)",
        "bif_categories": {
            "creature_animation": "all ANM*.bif except ANMweap/ANMgen (includes "
                                  "NPCs, animals/ambients, and the animated keg "
                                  "object class 0xEF50-0xEF70)",
            "weapon_layer": "ANMweap.bif (character equipment layers + projectiles)",
            "other": "ANMgen.bif (effect/ambient BAMs; inventoried, skipped)",
        },
        "creature_inventory": cre_info,
        "totals": dict(totals),
        "resource_status_counts": dict(statuses),
        "distinct_creature_family_stems": len(family_stems),
        "creature_family_stem_sample": sorted(family_stems)[:60],
        "palette_models": dict(palette_models),
        "direction_models": dict(direction_models),
        "sequence_code_bam_counts_creature": dict(sequence_counts.most_common()),
        "oddities": dict(oddities),
        "skipped_cycle_reasons": dict(skipped_reasons),
        "failures": failures,
        "bifs": anm_bifs,
        "resources": resources_index,
    }
    return inv


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--game", default=os.path.expanduser("~/.local/share/iwd2r/game"))
    ap.add_argument("--out", default=os.path.expanduser("~/hd-exp/sprite-baseline"))
    ap.add_argument("--only", action="append", default=[],
                    help="run only this ANM BIF (stem or filename, repeatable/comma-separated)")
    ap.add_argument("--force", action="store_true",
                    help="reprocess resources even if a matching manifest exists")
    ap.add_argument("--jobs", type=int, default=1,
                    help="process this many resources in parallel within a BIF")
    ap.add_argument("--skip-rgb-roundtrip", action="store_true",
                    help="skip sampled BOX RGB MAE metric (exact checks still run)")
    ap.add_argument("--rgb-sample-stride", type=int, default=64,
                    help="deterministic sample stride for BOX RGB MAE metric (default 64)")
    ap.add_argument("--inventory-only", action="store_true",
                    help="write inventory.json only (no frame production)")
    ap.add_argument("--cre-inventory-only", action="store_true",
                    help="print CRE animation-id inventory and exit")
    args = ap.parse_args(argv)

    out_root = Path(os.path.expanduser(args.out)).resolve()
    out_root.mkdir(parents=True, exist_ok=True)
    run_started = now_utc()
    t_all = time.time()
    game = GameData(os.path.expanduser(args.game))

    if args.cre_inventory_only:
        print(json.dumps(cre_inventory(game), indent=1))
        return 0

    # BAM resources grouped by ANM BIF (matches KEY; engine override wins if any)
    bifs_by_name: dict[str, list] = defaultdict(list)
    for (resref, rtype), kr in game.resources.items():
        if rtype == TYPE_BAM:
            bifs_by_name[game.bif_names[kr.bif_index]].append((resref, kr))
    targets = {}
    for key_name in sorted(bifs_by_name):
        if "anm" not in key_name.lower():
            continue
        stem = Path(key_name).stem.upper()
        targets[stem] = (key_name, bifs_by_name[key_name])

    only = []
    for item in args.only:
        only.extend(x.strip() for x in item.split(",") if x.strip())
    only_stems = {Path(x).stem.upper() for x in only}
    if only_stems:
        unknown = sorted(only_stems - set(targets))
        if unknown:
            ap.error(f"--only BIF not found in KEY: {unknown}")
        run_stems = sorted(only_stems)
    else:
        # ANMgen is classified as effect/ambient art ("other"), not creature
        # animation; it is inventoried but not baseline-processed unless
        # requested explicitly with --only.
        run_stems = sorted(s for s in targets
                           if BIF_CATEGORY.get(s) != "other")

    ready_path = out_root / "READY"
    if ready_path.exists():
        ready_path.unlink()

    bif_manifests: dict[str, dict] = {}
    for stem in run_stems:
        key_name, resources = targets[stem]
        t = time.time()
        print(f"[sprite_baseline] {stem}: {len(resources)} BAMs ...", flush=True)
        bm = process_bif(game, stem, key_name, resources, out_root, args)
        bif_manifests[stem] = bm
        c = bm["counts"]
        print(f"[sprite_baseline] {stem}: {c['bams_with_exported_cycles']}/"
              f"{c['bams_total']} BAMs, {c['cycles_exported']} cycles, "
              f"{c['frames_exported']} frames, {c['x4_px']} x4 px, "
              f"{c['idx_bytes'] / 1e9:.2f} GB idx, {time.time() - t:.1f}s"
              + (f", {c['bams_failed']} failed" if c["bams_failed"] else ""),
              flush=True)

    # Merge manifests for all ANM BIFs when running a subset.
    for stem in sorted(targets):
        if stem in bif_manifests:
            continue
        p = out_root / "bifs" / stem / f"{stem}.manifest.json"
        if p.exists():
            try:
                bif_manifests[stem] = json.loads(p.read_text())
            except Exception:
                pass

    cre_info = cre_inventory(game) if not only_stems else {}
    inv = build_inventory(game, out_root, bif_manifests, cre_info,
                          run_started, time.time() - t_all)
    write_json(out_root / "inventory.json", inv, indent=1)

    if not only_stems:
        with open(ready_path, "w", encoding="utf-8") as f:
            f.write("READY\n")
    print(f"[sprite_baseline] wrote {out_root / 'inventory.json'} "
          f"({time.time() - t_all:.1f}s total)", flush=True)
    return 0 if not inv["failures"] else 1


if __name__ == "__main__":
    sys.exit(main())
