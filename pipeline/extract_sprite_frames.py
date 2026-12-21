"""Export the sprite-pilot frame/cycle inventory from an IWD2 install.

    python extract_sprite_frames.py --game ~/.local/share/iwd2r/game \
        --out ~/hd-exp/sprite-pilot

Writes, under <out>/samples/<creature>/:
  * raw palette-index frames (.idx, uint8 row-major, width*height bytes),
  * RGBA PNGs of the same frames (the upscaler input),
  * the BAM palette(s) as raw 1024-byte BGRA .pal files,
  * manifest.json with cycles/LUT metadata, signed centres, union canvases,
    palette/colour-range notes and SHA-256 hashes;
and <out>/frames.md + <out>/frames.json (the inventory shared with the
sequencing and normal-map arms).  With --doc-dir, copies of the two summary
files are also written there as sprite-frames.md / sprite-frames.json.

Only the frame entries referenced by the exported cycles are written; frame
numbers are the cycle's frame order (frame_00 .. frame_NN), not BAM entry ids.
Nothing is written to the game directory and no upscaler is run.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from datetime import datetime, timezone

import numpy as np
from PIL import Image

from ie.key import GameData
from ie.bam import (Bam, bam_to_rgba, decode_bamc, encode_bam, encode_bamc,
                    parse_bam)

# ---------------------------------------------------------------------------
# Chosen creatures and the engine's cycle mapping.

DIRECTION_MODELS = {
    "character": {
        "bam_cycles_per_sequence": 9,
        "engine_facings": 16,
        "facings_note": "16 engine facings (DIR_S=0, DIR_SW=2, DIR_W=4, DIR_NW=6, "
                        "DIR_N=8, DIR_NE=10, DIR_E=12, DIR_SE=14, odd facings "
                        "in between); 9 BAM direction cycles per sequence plus "
                        "horizontal mirror for dir 9..15 (MIRROR_BAM=1 default).",
        "cycle_index_formula": "cycle = 9*m_currentBamSequence + dir for dir <= 8; "
                               "9*m_currentBamSequence - dir + 16 for dir 9..15 "
                               "(CGameAnimationTypeCharacter::ChangeDirection, "
                               "m_extendDirectionTest = DIR_N = 8).",
        "bam_cycle_directions": {
            "0": "S", "1": "SSW", "2": "SW", "3": "SWW", "4": "W",
            "5": "NWW", "6": "NW", "7": "NNW", "8": "N",
        },
        "compass_8_to_bam_cycle": {
            "S": 0, "SW": 2, "W": 4, "NW": 6, "N": 8,
            "NE": 6, "E": 4, "SE": 2,
        },
        "mirror_note": "NE/E/SE (and NNE/NEE/SEE/SSE) reuse the NW/W/SW/... cycles "
                       "horizontally mirrored; mirroring flips the x axis, so a "
                       "normal map's x component flips sign too.",
    },
    "icewind_monster": {
        "bam_cycles_per_sequence": 5,
        "engine_facings": 16,
        "facings_note": "16 engine facings; 5 BAM direction cycles per sequence "
                        "(S, SW, W, NW, N) plus horizontal mirror for the other "
                        "half (MIRROR_BAM=1 default).",
        "cycle_index_formula": "bam_direction = facing // 2 for facing 0..9; "
                               "(17 - facing) % 16 // 2 for facing 10..15 "
                               "(CGameAnimationTypeMonsterIcewind::ChangeDirection, "
                               "m_extendDirectionTest = DIR_NNE = 9). The *E "
                               "extension BAMs (8 cycles, 0..4 empty) are only "
                               "loaded when MIRROR_BAM=0 and are not exported.",
        "bam_cycle_directions": {"0": "S", "1": "SW", "2": "W", "3": "NW", "4": "N"},
        "compass_8_to_bam_cycle": {
            "S": 0, "SW": 1, "W": 2, "NW": 3, "N": 4,
            "NE": 3, "E": 2, "SE": 1,
        },
        "mirror_note": "NE/E/SE reuse the NW/W/SW cycles horizontally mirrored; "
                       "mirroring flips the x axis, so a normal map's x component "
                       "flips sign too.",
    },
}

COLOR_RANGE_NAMES = [
    "metal", "minor_cloth", "main_cloth", "skin", "leather", "armor", "hair",
]

CREATURES = [
    {
        "id": "human_fighter_axe",
        "display_name": "Male human fighter (armor 1) with battle axe",
        "kind": "Humanoid player character, body + weapon layers, palette-remapped",
        "animation_id": "0x6100",
        "animation_id_name": "FIGHTER_MALE_HUMAN",
        "animation_class": "CGameAnimationTypeCharacter",
        "direction_model": "character",
        "palette_model": "false_color_ranges",
        "why_chosen": "Core player-character humanoid (the pilot sample's "
                      "CDMB1G11 + WQLAXG1 walk already established the format). "
                      "Has a full walk (10 frames) and a melee attack (14 frames) "
                      "in all 9 BAM directions/16 facings, with separate body and "
                      "axe layers that share one anchor. The palette uses the "
                      "engine's 7 runtime colour ranges, so it exercises the "
                      "palette-remap requirement (issue #6: 'keep the result "
                      "palette-indexed so the colour ranges still work').",
        "animations": [
            {
                "name": "walk",
                "game_sequence": "CGAMESPRITE_SEQ_WALK (10)",
                "game_sequence_note": "CGameAnimationTypeCharacter::SetSequence(10) "
                                      "sets m_currentBamSequence = 0 and the G11 "
                                      "resref; the engine reads cycles 0..8. The "
                                      "walk BAM also carries cycles 9..98 (other "
                                      "sequence slots) which the engine does not "
                                      "use for this file; they are listed but not "
                                      "exported.",
                "layers": [
                    {
                        "resource": "CDMB1G11.BAM",
                        "role": "body",
                        "bam_sequence": 0,
                        "cycles": list(range(9)),
                        "cycle_formula": "cycle = 9*0 + dir = dir (dir 0..8)",
                    },
                    {
                        "resource": "WQLAXG1.BAM",
                        "role": "weapon_axe",
                        "bam_sequence": 0,
                        "cycles": list(range(9)),
                        "cycle_formula": "cycle = 9*0 + dir = dir (dir 0..8)",
                        "layer_note": "drawn over the body at the same anchor "
                                      "(Offset is origin - frame centre for both "
                                      "layers); same 10 frames per cycle as the "
                                      "body walk.",
                    },
                ],
            },
            {
                "name": "attack_slash",
                "game_sequence": "CGAMESPRITE_SEQ_ATTACK_SLASH (11)",
                "game_sequence_note": "CGameSprite::SetSequence(SEQ_ATTACK) picks "
                                      "slash / backslash / jab randomly from the "
                                      "weapon's attack probabilities; all three "
                                      "have the same shape. Only the slash pair "
                                      "(CDMB1A1 + WQLAXA1) is exported; the "
                                      "alternatives are CDMB1A3+WQLAXA3 (backslash) "
                                      "and CDMB1A5+WQLAXA5 (jab).",
                "layers": [
                    {
                        "resource": "CDMB1A1.BAM",
                        "role": "body",
                        "bam_sequence": 0,
                        "cycles": list(range(9)),
                        "cycle_formula": "cycle = 9*0 + dir = dir (dir 0..8)",
                        "not_note": "CDMB1A1 has 135 entries in 9 cycles; each "
                                    "cycle's LUT steps by 15 while using 14 "
                                    "entries (one unreferenced placeholder entry "
                                    "between cycles).",
                    },
                    {
                        "resource": "WQLAXA1.BAM",
                        "role": "weapon_axe",
                        "bam_sequence": 0,
                        "cycles": list(range(9)),
                        "cycle_formula": "cycle = 9*0 + dir = dir (dir 0..8)",
                        "layer_note": "drawn over the body at the same anchor; "
                                      "same 14 frames per cycle as the body attack.",
                    },
                ],
            },
        ],
    },
    {
        "id": "beetle",
        "display_name": "Beetle (monster animation ID 0xE000)",
        "kind": "Non-humanoid monster, single layer, fixed palette",
        "animation_id": "0xE000",
        "animation_id_name": "Beetle",
        "animation_class": "CGameAnimationTypeMonsterIcewind",
        "direction_model": "icewind_monster",
        "palette_model": "fixed",
        "why_chosen": "Non-humanoid monster contrast to the palette-remapped "
                      "humanoid: an IWD2-native 'MonsterIcewind' creature with "
                      "clear 16-frame walk and 13-frame melee attack cycles in "
                      "all 8 compass directions (5 BAM cycles + horizontal "
                      "mirror), a single layer, and a fixed real-colour palette "
                      "with no runtime colour-range substitution. It also tests "
                      "per-direction frame-size changes (60x60 side-on to 80x45 "
                      "for the W direction).",
        "animations": [
            {
                "name": "walk",
                "game_sequence": "CGAMESPRITE_SEQ_WALK (10)",
                "game_sequence_note": "MonsterIcewind::SetSequence(10) selects the "
                                      "MBETWK BAM; ChangeDirection sets cycle = "
                                      "dir//2 (or mirror), so cycles 0..4 are the "
                                      "five half-compass directions.",
                "layers": [
                    {
                        "resource": "MBETWK.BAM",
                        "role": "body",
                        "bam_sequence": 0,
                        "cycles": list(range(5)),
                        "cycle_formula": "cycle = bam_direction (0..4)",
                    },
                ],
            },
            {
                "name": "attack",
                "game_sequence": "CGAMESPRITE_SEQ_ATTACK (0) -> A1",
                "game_sequence_note": "For animation ID 0xE000 the attack "
                                      "probability bits 2 and 8 are clear, so "
                                      "attack, backslash and jab all resolve to "
                                      "the single MBETA1 BAM.",
                "layers": [
                    {
                        "resource": "MBETA1.BAM",
                        "role": "body",
                        "bam_sequence": 0,
                        "cycles": list(range(5)),
                        "cycle_formula": "cycle = bam_direction (0..4)",
                    },
                ],
            },
        ],
    },
]

OPEN_QUESTIONS = [
    "Canvas and centring: frames do NOT share a canvas. Every frame has its own "
    "width/height and signed centre; the engine draws it at "
    "(anchor_x - centre_x, anchor_y - centre_y). Per-cycle union canvases "
    "(origin_x/origin_y = anchor position in the union canvas) are recorded in "
    "manifest.json, but the sequencing/normal-map arms must pick one convention "
    "(upscale native-size frames then place by centre, or pad each cycle onto "
    "its union canvas before inference) and use it identically for RGB, alpha, "
    "shadow and normals.",
    "Direction count and mirroring: humanoid exports 9 BAM cycles (S..N in 22.5 "
    "degree steps, covering all 16 engine facings via mirror) and the beetle "
    "exports 5 cycles (S, SW, W, NW, N, covering 16 facings via mirror). NE/E/SE "
    "are processed as horizontally flipped copies of NW/W/SW; for normal maps "
    "the x component must flip sign on mirrored directions, and any lighting "
    "test must respect the mirror rather than treating the copy as new art.",
    "Humanoid attack variants: the game picks slash (A1), backslash (A3) or jab "
    "(A5) at random per swing, each body+weapon pair with 14 frames per "
    "direction. Only A1 is exported here; the pilot needs to say whether one "
    "variant represents the class or all three must be processed.",
    "Layers: the humanoid body and axe are separate BAMs with the same anchor; "
    "the axe is drawn over the body at the same frame index. Both carry the "
    "false-colour key palette. Decide whether the sequence model sees body and "
    "weapon as separate sequences/composites, and how the normal map is "
    "combined (do not bake the weapon into the body's normal map if they need "
    "independent remapping/palettes).",
    "Palette-remap slots: humanoid palettes are false-colour keys. Indices "
    "4..87 are 7 x 12-entry runtime colour ranges (0 metal, 1 minor cloth, "
    "2 main cloth, 3 skin, 4 leather, 5 armor, 6 hair) whose colours are "
    "replaced from the master palette at run time; index 0 is transparent "
    "(palette entry (0,255,0) green key), index 1 is the black shadow, and the "
    "remaining fixed entries (2, 3, 88..255) are hard-coded. The exported RGBA "
    "PNGs show the key palette, not final in-game colour. Any upscale that "
    "stays palette-indexed must preserve range membership (and blends between "
    "ranges), and review sheets need runtime palettes (>=6 plus tint/fade) "
    "before judging colour.",
    "Beetle palette: fixed real-colour palette, no runtime colour ranges "
    "(m_falseColor = FALSE); index 0 transparent, index 1 black shadow. It can "
    "be reviewed in true colour directly.",
    "Shadow handling: index 1 is opaque black in the RGBA PNGs (as in the "
    "pilot-1 samples). Pilot 1 removed index-1 pixels from RGB inference and "
    "re-ran the mask separately; per-frame shadow_px counts are in the manifest. "
    "The sequencing/normal-map arms should agree on whether the blob shadow is "
    "excluded from RGB/depth inference or replaced by a contact shadow.",
    "Sequence grouping and temporal review: frame counts are humanoid walk 10, "
    "humanoid attack 14, beetle walk 16, beetle attack 13, per direction. "
    "Decide the unit fed to a video/sequence model (one direction cycle at a "
    "time vs all directions together; whether loop wrap is included) and how "
    "to measure static-frame flicker across the cycle. BAM V1 stores no frame "
    "durations; timing comes from the engine animation code, so do not infer "
    "playback rate from these files.",
    "Normal maps per animation: map estimate should be anchored to the same "
    "reused body/weapon geometry across the cycle to avoid per-frame flicker; "
    "the tiny 1x frame sizes (humanoid body ~20-35 x 35-56 px; beetle ~59-82 "
    "x 44-83 px) mean a 4x master is the practical working size before BOX "
    "downsampling to the delivery scale.",
    "Review sheets: composite layers at original centres over the assembled "
    "AR1000 crop / upscaled tiles at 1x, 1.5x and 2x. Humanoid frames need "
    "true runtime palettes before colour judging; the green transparent RGB "
    "in the PNGs is the palette key, not a fringe colour.",
    "Blank weapon frames: WQLAXA1 (attack_slash, cycles 6, 7, 8) contains one "
    "1x1 fully transparent frame per affected cycle with centre (80,80) "
    "(cycle 6 frame 8 / entry 98; cycle 7 frame 8 / entry 113; cycle 8 frame 7 "
    "/ entry 127). It is a 'weapon hidden this frame' placeholder, not a "
    "drawable 80px-offset frame: the exported PNG/.idx are 1x1 transparent, "
    "each cycle's union_canvas excludes all-transparent frames, and frame "
    "records flag placeholder_1x1/all_transparent. Sequence and normal "
    "arms must treat these as blank frames (render nothing) and not let the "
    "(80,80) centre inflate the canvas. No other exported resource has "
    "all-transparent frames.",
]


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def palette_rgba(bam: Bam) -> list[tuple[int, int, int, int]]:
    out = []
    for i in range(256):
        b, g, r, _ = bam.palette[4 * i:4 * i + 4]
        out.append((r, g, b, 0 if i == bam.transparent_index else 255))
    return out


def save_png(arr: np.ndarray, path: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img = Image.fromarray(arr, "RGBA")
    tmp = path + ".tmp"
    img.save(tmp, format="PNG")
    os.replace(tmp, path)


def write_json(path: str, obj, indent=1) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=indent, separators=None if indent else (",", ":"))
        f.write("\n")
    os.replace(tmp, path)


def palette_hex(pal_rgb: list[tuple[int, int, int]]) -> list[str]:
    return [f"{r:02x}{g:02x}{b:02x}" for r, g, b in pal_rgb]


def index_usage(bam: Bam, hist: list[int], palette_model: str) -> dict:
    total = sum(hist)
    t = bam.transparent_index
    shadow = bam.shadow_index()
    out = {
        "exported_pixels_total": total,
        "transparent_px": hist[t] if t is not None else 0,
        "shadow_px": hist[shadow] if shadow is not None and shadow != t else 0,
        "opaque_px": total - (hist[t] if t is not None else 0),
        "indices_used_count": sum(1 for c in hist if c),
        "indices_used": [i for i, c in enumerate(hist) if c],
    }
    if palette_model == "false_color_ranges":
        ranges = {}
        for ri, name in enumerate(COLOR_RANGE_NAMES):
            lo = 4 + 12 * ri
            hi = lo + 12
            px = sum(hist[lo:hi])
            ranges[name] = {
                "range_index": ri,
                "index_start": lo,
                "index_end": hi - 1,
                "px": px,
            }
        out["colour_range_labels"] = COLOR_RANGE_NAMES
        out["colour_ranges"] = ranges
        out["fixed_index_2_3_px"] = hist[2] + hist[3]
        out["fixed_index_88_255_px"] = sum(hist[88:256])
        out["range_total_px"] = sum(hist[4:88])
    else:
        out["colour_ranges"] = None
    return out


def extract_resource(game: GameData, res_filename: str, creature_dir: str,
                     exports: dict[str, list[int]], palette_model: str) -> tuple[dict, dict]:
    """Extract one BAM resource; returns (resource_meta, per_anim_cycle_records)."""
    res = game.load(res_filename)
    raw = res.data
    stem = res.name
    is_bamc = raw[:8] == b"BAMCV1  "
    bam_bytes = decode_bamc(raw) if is_bamc else raw
    bam = parse_bam(bam_bytes)

    rebuilt = encode_bam(bam, layout="preserve")
    ok = rebuilt == bam_bytes
    if is_bamc:
        ok = ok and encode_bamc(rebuilt, level=1) == raw
    if not ok:
        raise RuntimeError(f"{res_filename}: BAM/BAMC round-trip is not byte-identical")

    prgba = palette_rgba(bam)
    pal_rgb = bam.palette_rgb()

    pal_rel = f"palettes/{stem}.pal"
    pal_path = os.path.join(creature_dir, pal_rel)
    os.makedirs(os.path.dirname(pal_path), exist_ok=True)
    with open(pal_path, "wb") as f:
        f.write(bam.palette)

    hist = [0] * 256
    exported_entries: set[int] = set()
    anim_records: dict[str, list[dict]] = {}

    for anim_name, cycles in exports.items():
        anim_records[anim_name] = []
        for cycle in cycles:
            c = bam.cycles[cycle]
            lut = bam.cycle_frames(cycle)  # None for 0xFFFF
            real = [e for e in lut if e is not None]
            cdir = f"{stem}/{anim_name}/cycle{cycle:02d}_dir{cycle:02d}"
            abs_cdir = os.path.join(creature_dir, cdir)
            os.makedirs(abs_cdir, exist_ok=True)
            frames_meta = []
            for fi, e in enumerate(real):
                f = bam.frames[e]
                idx = bam.indices[e]
                if len(idx) != f.width * f.height:
                    raise RuntimeError(f"{stem} entry {e}: index length mismatch")
                for v in idx:
                    hist[v] += 1
                rgba = bam_to_rgba(bam, e, prgba)
                png_rel = f"{cdir}/frame_{fi:02d}.png"
                idx_rel = f"{cdir}/frame_{fi:02d}.idx"
                png_abs = os.path.join(creature_dir, png_rel)
                idx_abs = os.path.join(creature_dir, idx_rel)
                save_png(rgba, png_abs)
                with open(idx_abs, "wb") as fh:
                    fh.write(idx)
                back = np.array(Image.open(png_abs).convert("RGBA"))
                if back.shape != rgba.shape or not np.array_equal(back, rgba):
                    raise RuntimeError(f"PNG round-trip mismatch for {png_abs}")
                arr_idx = np.frombuffer(idx, dtype=np.uint8)
                transparent_px = int(np.sum(arr_idx == bam.transparent_index))
                shadow_px = int(np.sum(arr_idx == 1)) if bam.shadow_index() == 1 else 0
                opaque_px = int(len(idx) - transparent_px)
                frames_meta.append({
                    "index": fi,
                    "frame_entry": e,
                    "width": f.width,
                    "height": f.height,
                    "center_x": f.center_x,
                    "center_y": f.center_y,
                    "transparent_px": transparent_px,
                    "shadow_px": shadow_px,
                    "opaque_px": opaque_px,
                    "all_transparent": opaque_px == 0,
                    "placeholder_1x1": f.width == 1 and f.height == 1,
                    "idx": idx_rel,
                    "png": png_rel,
                    "idx_sha256": sha256_bytes(idx),
                    "png_sha256": sha256_bytes(open(png_abs, "rb").read()),
                })
                exported_entries.add(e)

            blank_frames = [fr["index"] for fr in frames_meta if fr["all_transparent"]]
            drawable = [fr for fr in frames_meta if not fr["all_transparent"]]
            if not drawable:
                drawable = frames_meta
            left = min(-fr["center_x"] for fr in drawable)
            top = min(-fr["center_y"] for fr in drawable)
            right = max(fr["width"] - fr["center_x"] for fr in drawable)
            bottom = max(fr["height"] - fr["center_y"] for fr in drawable)
            union = {
                "left": left, "top": top, "right": right, "bottom": bottom,
                "width": right - left, "height": bottom - top,
                "origin_x": -left, "origin_y": -top,
                "excludes_all_transparent_frames": bool(blank_frames),
                "frame_placement_rule": "frame top-left at (origin_x - center_x, "
                                        "origin_y - center_y) in the union canvas; "
                                        "all-transparent frames are blank "
                                        "(draw nothing)",
            }
            anim_records[anim_name].append({
                "cycle": cycle,
                "bam_direction": cycle,
                "cycle_start": c.start,
                "lut_len": c.frames,
                "lut": lut,
                "frame_count": len(real),
                "frame_entries": real,
                "all_transparent_frames": blank_frames,
                "dir": cdir,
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
                "union_canvas": union,
                "frames": frames_meta,
            })

    meta = {
        "resource": stem,
        "source_file": res_filename.upper(),
        "source": res.source,
        "source_is_override": res.is_override,
        "container": "BAMC" if is_bamc else "BAM",
        "raw_size": len(raw),
        "decoded_bam_size": len(bam_bytes),
        "raw_sha256": sha256_bytes(raw),
        "decoded_bam_sha256": sha256_bytes(bam_bytes),
        "bamc_roundtrip_byte_identical": ok,
        "frame_entry_count": bam.frame_count,
        "cycle_count": bam.cycle_count,
        "transparent_index": bam.transparent_index,
        "transparent_entry_rgb": list(pal_rgb[bam.transparent_index]),
        "shadow_index": bam.shadow_index(),
        "palette_entry1_rgb": list(pal_rgb[1]),
        "palette_entry1_is_black": bam.palette[4:7] == b"\x00\x00\x00",
        "palette_model": palette_model,
        "palette_bin": pal_rel,
        "palette_sha256": sha256_bytes(bam.palette),
        "palette_format": "raw 1024-byte BAM palette: 256 x RGBQUAD (B,G,R,reserved) "
                          "little-endian as stored",
        "palette_rgb_hex": palette_hex(pal_rgb),
        "index_usage_exported_frames": index_usage(bam, hist, palette_model),
        "all_cycle_frame_counts": [c.frames for c in bam.cycles],
        "all_cycle_lut_starts": [c.start for c in bam.cycles],
        "exported_cycles": {k: list(v) for k, v in exports.items()},
        "exported_frame_slots": sum(
            bam.cycles[i].frames for k in exports for i in exports[k]),
        "exported_frame_entries": len(exported_entries),
        "duplicate_frame_entries_in_exported_cycles": (
            sum(bam.cycles[i].frames for k in exports for i in exports[k])
            - len(exported_entries)),
    }
    return meta, anim_records


def build_creature(game: GameData, spec: dict, samples_root: str) -> dict:
    cid = spec["id"]
    creature_dir = os.path.join(samples_root, cid)
    os.makedirs(creature_dir, exist_ok=True)

    # Collect the cycles to export per resource across animations.
    resources: dict[str, dict] = {}
    for anim in spec["animations"]:
        for layer in anim["layers"]:
            res = layer["resource"]
            if res not in resources:
                resources[res] = {}
            resources[res][anim["name"]] = layer["cycles"]

    res_meta: dict[str, dict] = {}
    res_cycles: dict[str, dict[str, list[dict]]] = {}
    for res in resources:
        meta, records = extract_resource(
            game, res, creature_dir, resources[res], spec["palette_model"])
        res_meta[res.replace(".BAM", "").replace(".bam", "")] = meta
        res_cycles[res.replace(".BAM", "").replace(".bam", "")] = records

    dir_model = DIRECTION_MODELS[spec["direction_model"]]
    animations = []
    for anim in spec["animations"]:
        layers_out = []
        for layer in anim["layers"]:
            stem = layer["resource"].replace(".BAM", "").replace(".bam", "")
            cycles_out = []
            for cr in res_cycles[stem][anim["name"]]:
                cr2 = dict(cr)
                cr2["direction_compass"] = dir_model["bam_cycle_directions"].get(
                    str(cr["bam_direction"]))
                cycles_out.append(cr2)
            layer_out = {
                "resource": stem,
                "role": layer["role"],
                "bam_sequence": layer["bam_sequence"],
                "cycle_formula": layer["cycle_formula"],
                "cycles": cycles_out,
            }
            if "layer_note" in layer:
                layer_out["layer_note"] = layer["layer_note"]
            if "not_note" in layer:
                layer_out["note"] = layer["not_note"]
            layers_out.append(layer_out)
        animations.append({
            "name": anim["name"],
            "game_sequence": anim["game_sequence"],
            "game_sequence_note": anim["game_sequence_note"],
            "layers": layers_out,
        })

    manifest = {
        "schema_version": 1,
        "creature": cid,
        "display_name": spec["display_name"],
        "kind": spec["kind"],
        "animation_id": spec["animation_id"],
        "animation_id_name": spec["animation_id_name"],
        "animation_class": spec["animation_class"],
        "why_chosen": spec["why_chosen"],
        "direction_model": spec["direction_model"],
        "direction_model_detail": dir_model,
        "palette_model": spec["palette_model"],
        "palette_model_note": (
            "False-colour runtime palette: indices 4..87 are seven 12-entry "
            "colour ranges (metal, minor cloth, main cloth, skin, leather, "
            "armor, hair) substituted at run time via CVidPalette::SetRange; "
            "the RGBA PNGs show the unremapped key palette, not final game "
            "colours. Index 0 transparent (green key), index 1 black shadow."
            if spec["palette_model"] == "false_color_ranges" else
            "Fixed real-colour palette; no runtime colour ranges "
            "(m_falseColor = FALSE). Index 0 transparent, index 1 black shadow."
        ),
        "sample_dir": f"samples/{cid}",
        "animations": animations,
        "resources": res_meta,
        "conventions": {
            "idx": "raw palette indices, uint8, row-major, width*height bytes; "
                   "dimensions in manifest frame record",
            "png": "RGBA 8-bit; transparent index 0 -> alpha 0; all other "
                   "indices (including shadow index 1) opaque alpha 255 using "
                   "the BAM palette; transparent pixel RGB is the palette entry "
                   "0 RGB (green key), same convention as pilot-1 samples",
            "centres": "signed 16-bit 1x pixels; engine draws frame at "
                       "(anchor_x - center_x, anchor_y - center_y)",
            "shadow": "index 1 is shadow when palette entry 1 is black; kept "
                      "opaque black in PNGs, counted per frame",
            "frame_names": "frame_NN = Nth frame of the cycle LUT (NN starts at 0)",
        },
    }
    write_json(os.path.join(creature_dir, "manifest.json"), manifest)
    return manifest


def fmt_canvas(u: dict) -> str:
    return f"{u['width']}x{u['height']} @({u['origin_x']},{u['origin_y']})"


def build_frames_md(inv: dict) -> str:
    L = []
    L.append("# HD-pack sprite pilot — frame/cycle inventory (part 1, issue #6)")
    L.append("")
    L.append(f"**Generated:** {inv['generated_utc']}  ")
    L.append("**Issue:** thierbig/iwd2r-hd-pack#6 — *Sprite pilot: can upscaled "
             "creature animations hold up next to HD tiles?*  ")
    L.append("**Branch:** `sprite/pilot-frames`  ")
    L.append("**Policy:** `pipeline/fidelity.md` (creature/equipment animation "
             "row) and `~/source/iwd2r/docs/hd-plan.md` § *Sprites: the weak "
             "point, piloted first*  ")
    L.append("**Samples (outside git):** `~/hd-exp/sprite-pilot/samples/`  ")
    L.append("**Machine inventory:** `~/hd-exp/sprite-pilot/frames.json` "
             "(repo copy `pipeline/experiments/sprite-frames.json`)")
    L.append("")
    L.append("**Status:** frame/cycle extraction only. The upscaler has **not** "
             "been run; sequencing (w28b) and normal maps (w28c) are the next "
             "arms. No game-derived images are in git; only this doc, the JSON "
             "inventory and the extractor script are committed.")
    L.append("")
    L.append("## 1. Chosen creatures")
    L.append("")
    L.append("| Creature | Animation ID | Anim class | Animations (frames/dir) | "
             "Directions | Palette |")
    L.append("|---|---|---|---|---|---|")
    for cid, c in inv["creatures"].items():
        anims = []
        for a in c["animations"]:
            layer0 = a["layers"][0]
            fc = sorted({cy["frame_count"] for cy in layer0["cycles"]})
            fcs = "/".join(str(x) for x in fc)
            roles = " + ".join(l["role"] for l in a["layers"])
            anims.append(f"{a['name']} ({fcs}; {roles})")
        ncyc = inv["creatures"][cid]["direction_model_detail"]["bam_cycles_per_sequence"]
        pal = ("7 runtime colour ranges (false-colour)" if c["palette_model"] ==
               "false_color_ranges" else "fixed real-colour palette")
        L.append(f"| `{cid}` — {c['display_name']} | {c['animation_id']} "
                 f"{c['animation_id_name']} | {c['animation_class']} | "
                 f"{'; '.join(anims)} | {ncyc} BAM cycles → 8 compass / 16 facings | {pal} |")
    L.append("")
    for cid, c in inv["creatures"].items():
        L.append(f"- **`{cid}`** — {c['why_chosen']}")
    L.append("")
    L.append("## 2. Cycle and direction model (facts from iwd2r source)")
    L.append("")
    for model_name, dm in DIRECTION_MODELS.items():
        L.append(f"**`{model_name}`** — {dm['facings_note']}")
        L.append("")
        L.append(f"- Formula: {dm['cycle_index_formula']}")
        L.append(f"- BAM cycle → compass: "
                 + ", ".join(f"{k}={v}" for k, v in
                             sorted(dm["bam_cycle_directions"].items(),
                                    key=lambda kv: int(kv[0]))))
        L.append(f"- 8 compass dirs → BAM cycle: "
                 + ", ".join(f"{k}={v}" for k, v in
                             dm["compass_8_to_bam_cycle"].items()))
        L.append(f"- Mirror: {dm['mirror_note']}")
        L.append("")
    L.append("Source anchors: `CGameAnimationTypeCharacter.cpp` "
             "(`SetSequence`, `ChangeDirection`), "
             "`CGameAnimationTypeMonsterIcewind.cpp` (`SetSequence`, "
             "`ChangeDirection`), `CGameSprite.cpp` (`SEQ_*`, attack variant "
             "choice), `CVidPalette.cpp` (`SetRange` = `p + 12*range + 4`), "
             "`CVidCell.cpp` (`GetFrame` resets out-of-range sequences to 0 and "
             "wraps `nFrames`).")
    L.append("")
    L.append("Humanoid attack variants: `CGameSprite::SetSequence(SEQ_ATTACK)` "
             "chooses slash/backslash/jab from the weapon probabilities; the "
             "three body+weapon pairs are `CDMB1A1`+`WQLAXA1`, "
             "`CDMB1A3`+`WQLAXA3`, `CDMB1A5`+`WQLAXA5`. Only the slash pair "
             "(A1) is exported here. The beetle (0xE000) has attack bits clear "
             "so all three map to `MBETA1`.")
    L.append("")
    L.append("## 3. Frame inventory")
    L.append("")
    for cid, c in inv["creatures"].items():
        L.append(f"### `{cid}` — {c['display_name']}")
        L.append("")
        L.append(f"Sample directory: `~/hd-exp/sprite-pilot/samples/{cid}/`")
        L.append("")
        for a in c["animations"]:
            L.append(f"**{a['name']}** — game sequence `{a['game_sequence']}`")
            L.append("")
            L.append(f"{a['game_sequence_note']}")
            L.append("")
            for layer in a["layers"]:
                stem = layer["resource"]
                rm = c["resources"][stem]
                L.append(f"- **{stem}** ({layer['role']}) — source `{rm['source']}` "
                         f"({rm['container']}, {rm['raw_size']} B raw / "
                         f"{rm['decoded_bam_size']} B decoded BAM, "
                         f"{rm['frame_entry_count']} entries, "
                         f"{rm['cycle_count']} cycles, "
                         f"{rm['exported_frame_entries']} exported entries, "
                         f"transparent={rm['transparent_index']}, "
                         f"shadow={rm['shadow_index']})")
                if "layer_note" in layer:
                    L.append(f"  - {layer['layer_note']}")
                if "note" in layer:
                    L.append(f"  - {layer['note']}")
                L.append("")
                L.append("| BAM cycle | dir | compass | frames | LUT start | "
                         "LUT entries | frame sizes (w x h) | centre range (x, y) | "
                         "union canvas |")
                L.append("|---:|---:|---|---:|---:|---|---|---|---|")
                for cy in layer["cycles"]:
                    s = cy["sizes"]
                    ce = cy["centers"]
                    L.append(
                        f"| {cy['cycle']} | {cy['bam_direction']} | "
                        f"{cy['direction_compass']} | {cy['frame_count']} | "
                        f"{cy['cycle_start']} | "
                        f"{cy['lut'][0]}..{cy['lut'][-1]} "
                        f"({sum(1 for x in cy['lut'] if x is None)} null) | "
                        f"{s['min_width']}-{s['max_width']} x "
                        f"{s['min_height']}-{s['max_height']} | "
                        f"{ce['min_x']}..{ce['max_x']}, {ce['min_y']}..{ce['max_y']} | "
                        f"{fmt_canvas(cy['union_canvas'])} |")
                L.append("")
                blanks = [(cy["cycle"], cy["all_transparent_frames"])
                          for cy in layer["cycles"] if cy["all_transparent_frames"]]
                if blanks:
                    L.append("  All-transparent placeholder frames (1x1, centre "
                             "(80,80), weapon hidden this frame; excluded from "
                             "the union canvas, draw nothing): "
                             + ", ".join(f"cycle {cc} frame(s) {ff}"
                                         for cc, ff in blanks) + ".")
                    L.append("")
                L.append(f"  Directory pattern: `{stem}/{a['name']}/"
                         f"cycleCC_dirDD/frame_NN.{{png,idx}}` "
                         f"(CC = BAM cycle 2-digit, DD = BAM direction 2-digit).")
                L.append("")
    L.append("## 4. Palettes, colour ranges, shadow")
    L.append("")
    L.append("| Resource | Raw SHA-256 | Decoded BAM SHA-256 | Palette SHA-256 | "
             "Palette model | Entry 0 (transparent) | Entry 1 (shadow) |")
    L.append("|---|---|---|---|---|---|---|")
    for cid, c in inv["creatures"].items():
        for stem, rm in c["resources"].items():
            L.append(f"| `{stem}` | `{rm['raw_sha256']}` | "
                     f"`{rm['decoded_bam_sha256']}` | `{rm['palette_sha256']}` | "
                     f"{rm['palette_model']} | {tuple(rm['transparent_entry_rgb'])} | "
                     f"{tuple(rm['palette_entry1_rgb'])} |")
    L.append("")
    L.append("**Humanoid false-colour ranges (`CDMB1G11`, `WQLAXG1`, `CDMB1A1`, "
             "`WQLAXA1`).** 256-entry palette; index 0 is transparent (green key), "
             "index 1 is the black shadow blob. Indices 4..87 are seven 12-entry "
             "ranges whose values are replaced at run time by "
             "`CVidPalette::SetRange(range, value, masterBitmap)`:")
    L.append("")
    L.append("| Range | Name | Indices |")
    L.append("|---:|---|---|")
    for ri, name in enumerate(COLOR_RANGE_NAMES):
        lo = 4 + 12 * ri
        L.append(f"| {ri} | {name} | {lo}..{lo + 11} |")
    L.append("")
    L.append("The exported PNGs show the raw key palette (white/cyan/magenta/"
             "yellow/red/blue/green gradients), **not** final game colours. "
             "Indices 2-3 are fixed orange entries; indices 88..255 are fixed "
             "palette entries (greys/coloured details) not remapped by the seven "
             "ranges.")
    L.append("")
    L.append("Index usage over the exported frames (pixel counts):")
    L.append("")
    L.append("| Resource | transparent (0) | shadow (1) | fixed 2-3 | ranges 4-87 | "
             + " | ".join(COLOR_RANGE_NAMES) + " | fixed 88-255 |")
    L.append("|---|---:|---:|---:|---:|" + "---:|" * len(COLOR_RANGE_NAMES) + "---:|")
    for cid, c in inv["creatures"].items():
        for stem, rm in c["resources"].items():
            u = rm["index_usage_exported_frames"]
            if u.get("colour_ranges"):
                rng = u["colour_ranges"]
                vals = " | ".join(str(rng[n]["px"]) for n in COLOR_RANGE_NAMES)
                L.append(f"| `{stem}` | {u['transparent_px']} | {u['shadow_px']} | "
                         f"{u['fixed_index_2_3_px']} | {u['range_total_px']} | "
                         f"{vals} | {u['fixed_index_88_255_px']} |")
            else:
                L.append(f"| `{stem}` | {u['transparent_px']} | {u['shadow_px']} | "
                         f"n/a | n/a | "
                         + "— | " * len(COLOR_RANGE_NAMES) + "n/a |")
    L.append("")
    L.append("**Beetle (`MBETWK`, `MBETA1`).** Fixed real-colour 256-entry "
             "palette (no runtime colour ranges; `m_falseColor = FALSE` in "
             "`CGameAnimationTypeMonsterIcewind`). Entry 0 is the transparent "
             "colour (near-green; transparency comes from the header index 0, "
             "not a green key); entry 1 is black shadow; entries 2..4 are the "
             "dark near-black separators `(1,0,0)`, `(0,1,0)`, `(0,0,1)`.")
    L.append("")
    L.append("All six BAMs round-trip decode → re-encode → BAMC byte-identically "
             "(`bamc_roundtrip_byte_identical: true`).")
    L.append("")
    L.append("## 5. Output layout and file formats")
    L.append("")
    L.append("```text")
    L.append("~/hd-exp/sprite-pilot/")
    L.append("  frames.md, frames.json          this inventory")
    L.append("  samples/")
    L.append("    READY                         marker written last")
    L.append("    <creature>/")
    L.append("      manifest.json               cycles/LUT, centres, palettes, hashes")
    L.append("      palettes/<RESOURCE>.pal     raw 1024-byte BGRA BAM palette")
    L.append("      <RESOURCE>/<anim>/cycleCC_dirDD/")
    L.append("        frame_NN.png              RGBA 8-bit, 1x native frame")
    L.append("        frame_NN.idx              raw uint8 palette indices, w*h bytes")
    L.append("```")
    L.append("")
    L.append("- `frame_NN` is the Nth frame of the cycle's LUT in playback order; "
             "`frame_entry` in the manifest is the BAM frame-table entry index. "
             "Within the exported cycles of all six resources, every LUT slot "
             "maps to a distinct frame entry (`duplicate_frame_entries_in_"
             "exported_cycles: 0`); unused placeholder entries in the BAM tables "
             "are not exported.")
    L.append("- `.idx` is row-major `width*height` bytes; frame `width`, `height`, "
             "`center_x`, `center_y` are in the manifest and `frames.json`.")
    L.append("- PNG convention matches the pilot-1 samples: transparent index 0 → "
             "alpha 0; every other index (including index 1 black shadow) → alpha "
             "255 with the BAM palette RGB; transparent pixel RGB is palette entry "
             "0 (green key). 1× logical pixels.")
    L.append("- Layer alignment: body and axe frames are drawn at the same anchor "
             "`(anchor_x - center_x, anchor_y - center_y)`; the weapon is drawn "
             "on top. Per-cycle union canvases are given in the table above and "
             "in each cycle's `union_canvas` (left/top/right/bottom relative to "
             "the anchor; `origin_x = -left`, `origin_y = -top`).")
    L.append("- `sha256` for every frame's `.idx` and `.png`, and for each raw "
             "resource / decoded BAM / palette, are in `frames.json` and the "
             "per-creature `manifest.json`.")
    L.append("")
    L.append("## 6. Open questions for the sequencing and normal-map arms")
    L.append("")
    for i, q in enumerate(inv["open_questions"], 1):
        L.append(f"{i}. {q}")
    L.append("")
    L.append("## 7. Reproduction")
    L.append("")
    L.append("```sh")
    L.append("cd ~/source/iwd2r-hd-pack-worktrees/s28a/pipeline")
    L.append("~/hd-exp/venv/bin/python extract_sprite_frames.py \\")
    L.append("    --game ~/.local/share/iwd2r/game \\")
    L.append("    --out ~/hd-exp/sprite-pilot \\")
    L.append("    --doc-dir ~/source/iwd2r-hd-pack-worktrees/s28a/pipeline/experiments")
    L.append("```")
    L.append("")
    L.append("The game directory is opened read-only. No upscaler is invoked.")
    L.append("")
    return "\n".join(L)


def write_creature_readme(creature_dir: str, manifest: dict) -> None:
    txt = f"""Sprite pilot — {manifest['creature']} ({manifest['display_name']})
{'=' * 72}
Sample directory for {manifest['creature']}; manifest.json is authoritative.

* <RESOURCE>/<anim>/cycleCC_dirDD/frame_NN.png  RGBA 8-bit, 1x native frame.
  Transparent index 0 -> alpha 0; other indices opaque from the BAM palette
  (index 1 shadow is opaque black). Transparent RGB is palette entry 0.
* frame_NN.idx  raw uint8 palette indices, row-major, width*height bytes.
* palettes/<RESOURCE>.pal  raw 1024-byte BAM palette (256 x B, G, R, reserved).
* manifest.json  cycles/LUT, signed centres, union canvases, palette + sha256s.

Draw rule: frame top-left = (anchor_x - center_x, anchor_y - center_y).
Frames do not share a canvas; use each cycle's union_canvas for a fixed canvas.
Not committed to git; no upscaler has been run.
"""
    with open(os.path.join(creature_dir, "README.txt"), "w", encoding="utf-8") as f:
        f.write(txt)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--game", default=os.path.expanduser("~/.local/share/iwd2r/game"))
    ap.add_argument("--out", default=os.path.expanduser("~/hd-exp/sprite-pilot"))
    ap.add_argument("--doc-dir", default=None,
                    help="optional directory to also write sprite-frames.md/.json")
    args = ap.parse_args(argv)
    out = os.path.abspath(args.out)
    samples_root = os.path.join(out, "samples")
    ready_path = os.path.join(samples_root, "READY")
    if os.path.exists(ready_path):
        os.remove(ready_path)
    os.makedirs(samples_root, exist_ok=True)

    game = GameData(args.game)
    t0 = time.time()
    creatures = {}
    for spec in CREATURES:
        creatures[spec["id"]] = build_creature(game, spec, samples_root)
        write_creature_readme(os.path.join(samples_root, spec["id"]),
                              creatures[spec["id"]])

    inv = {
        "schema_version": 1,
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "generator": "iwd2r-hd-pack pipeline/extract_sprite_frames.py",
        "game_key_sha256": sha256_bytes(game.key_bytes),
        "branch": "sprite/pilot-frames",
        "issue": "thierbig/iwd2r-hd-pack#6",
        "policy": "pipeline/fidelity.md",
        "output_root": "~/hd-exp/sprite-pilot",
        "samples_dir": "samples",
        "upscaler_run": False,
        "creatures": creatures,
        "open_questions": OPEN_QUESTIONS,
    }
    write_json(os.path.join(out, "frames.json"), inv, indent=None)
    md = build_frames_md(inv)
    with open(os.path.join(out, "frames.md"), "w", encoding="utf-8") as f:
        f.write(md)

    samples_readme = """iwd2r HD sprite pilot — frame/cycle samples (part 1, issue #6)
========================================================================
Per creature: <creature>/manifest.json (authoritative metadata), palettes and
frames. See ../frames.md and ../frames.json for the inventory and open
questions. No upscaler has been run. Nothing here is committed to git.
"""
    with open(os.path.join(samples_root, "README.txt"), "w", encoding="utf-8") as f:
        f.write(samples_readme)

    if args.doc_dir:
        os.makedirs(args.doc_dir, exist_ok=True)
        write_json(os.path.join(args.doc_dir, "sprite-frames.json"), inv,
                   indent=None)
        with open(os.path.join(args.doc_dir, "sprite-frames.md"), "w",
                  encoding="utf-8") as f:
            f.write(md)

    with open(ready_path, "w", encoding="utf-8") as f:
        f.write("READY\n")

    # Summary on stdout.
    for cid, c in creatures.items():
        print(f"{cid}:")
        for a in c["animations"]:
            for layer in a["layers"]:
                cy = layer["cycles"]
                total = sum(x["frame_count"] for x in cy)
                print(f"  {a['name']:14s} {layer['resource']:10s} "
                      f"{len(cy)} cycles, {total} frames "
                      f"({cy[0]['frame_count']}/dir)")
    print(f"wrote {out}/frames.md, frames.json and samples/ in {time.time() - t0:.2f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
