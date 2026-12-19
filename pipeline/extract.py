"""Export the pilot's five sample bundles losslessly from an IWD2 install.

    python extract.py --game ~/.local/share/iwd2r/game --out ~/hd-exp/samples

Writes RGBA PNGs, meta.json, README.txt and (last) the READY marker.
Every BAM is also round-tripped decode -> re-encode -> byte-identical and
the result is recorded in meta.json.  Never writes to the game directory.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import struct
import sys
import time
from datetime import datetime, timezone

import numpy as np
from PIL import Image

from ie.key import GameData, IEError
from ie.bam import (Bam, decode_bamc, encode_bam, encode_bamc, parse_bam,
                    bam_to_rgba)
from ie.bmp import decode_bmp
from ie.tis import assemble_area, decode_tis_tiles, parse_wed

# Area animation placement in AR1000.ARE, decoded from the area animation
# table at the end of the file (ARE V9.1): the 76-byte record for 1000MS1 has
# its resref twice and packed location words (x=2583, y=1953) at offset 32.
AR1000_ANIM_POS = (2583, 1953)
AR1000_CROP_SIZE = 512


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def palette_rgba(bam: Bam) -> list[tuple[int, int, int, int]]:
    out = []
    for i in range(256):
        b, g, r, _ = bam.palette[4 * i:4 * i + 4]
        out.append((r, g, b, 0 if i == bam.transparent_index else 255))
    return out


def frame_meta(bam: Bam, entry: int, png_rel: str | None,
               shadow_active: bool) -> dict:
    f = bam.frames[entry]
    idx = np.frombuffer(bam.indices[entry], dtype=np.uint8)
    transparent_px = int(np.sum(idx == bam.transparent_index)) if idx.size else 0
    shadow_px = int(np.sum(idx == 1)) if idx.size else 0
    m = {
        "entry": entry,
        "width": f.width,
        "height": f.height,
        "center_x": f.center_x,
        "center_y": f.center_y,
        "compressed": f.compressed,
        "placeholder": f.width == 1 and f.height == 1,
        "transparent_px": transparent_px,
        "opaque_px": int(idx.size - transparent_px),
        "shadow_px": shadow_px if shadow_active else 0,
        "indices_sha256": sha256_bytes(bam.indices[entry]),
    }
    if png_rel:
        m["png"] = png_rel
    return m


def save_rgba(arr: np.ndarray, path: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img = Image.fromarray(arr, "RGBA")
    tmp = path + ".tmp"
    img.save(tmp, format="PNG")
    os.replace(tmp, path)


def verify_png_roundtrip(arr: np.ndarray, path: str) -> None:
    back = np.array(Image.open(path).convert("RGBA"))
    if back.shape != arr.shape or not np.array_equal(back, arr):
        raise RuntimeError(f"PNG round-trip mismatch for {path}")


def export_bam_bundle(game: GameData, out_dir: str, filename: str,
                      cycle_indices: list[int] | None, shadow_active: bool,
                      extra_notes: str = "") -> dict:
    """Export frames (all entries if cycle_indices is None, else those cycles)."""
    res = game.load(filename)
    raw = res.data
    is_bamc = raw[:8] == b"BAMCV1  "
    bam_bytes = decode_bamc(raw) if is_bamc else raw
    bam = parse_bam(bam_bytes)
    # Required round-trip: decode -> re-encode -> byte-identical BAMC.
    rebuilt = encode_bam(bam, layout="preserve")
    byte_identical = rebuilt == bam_bytes
    if is_bamc:
        byte_identical = byte_identical and encode_bamc(rebuilt, level=1) == raw
    if not byte_identical:
        raise RuntimeError(f"{filename}: BAMC round-trip not byte-identical")

    stem = res.name
    prgba = palette_rgba(bam)
    bundle_dir = os.path.join(out_dir, stem)
    os.makedirs(bundle_dir, exist_ok=True)

    exported_entries: list[int] = []
    entry_png: dict[int, str] = {}
    if cycle_indices is None:
        exported_entries = list(range(bam.frame_count))
    else:
        seen = set()
        for ci in cycle_indices:
            for e in bam.cycle_frames(ci):
                if e is not None and e not in seen:
                    seen.add(e)
                    exported_entries.append(e)

    frames_meta = []
    for e in exported_entries:
        f = bam.frames[e]
        rgba = bam_to_rgba(bam, e, prgba)
        rel = f"{stem}/frame_{e:03d}.png"
        path = os.path.join(out_dir, rel)
        save_rgba(rgba, path)
        verify_png_roundtrip(rgba, path)
        entry_png[e] = rel
        frames_meta.append(frame_meta(bam, e, rel, shadow_active))

    # Every frame entry (referenced or not) gets index metadata.
    all_entries_meta = [frame_meta(bam, e, entry_png.get(e), shadow_active)
                        for e in range(bam.frame_count)]

    cycles_full = []
    for ci in range(bam.cycle_count):
        cycles_full.append([e for e in bam.cycle_frames(ci)])

    entry1_black = bam.palette[4:7] == b"\x00\x00\x00"
    rgb = [list(c) for c in bam.palette_rgb()]
    info = {
        "kind": "bam",
        "resource": filename,
        "source": res.source,
        "source_is_override": res.is_override,
        "source_sha256": sha256_bytes(raw),
        "container": "BAMC" if is_bamc else "BAM",
        "bam_sha256": sha256_bytes(bam_bytes),
        "bamc_roundtrip_byte_identical": byte_identical,
        "frame_count": bam.frame_count,
        "cycle_count": bam.cycle_count,
        "transparent_index": bam.transparent_index,
        "shadow": {
            "palette_entry1_is_black": entry1_black,
            "engine_rule": "entry 1 is a shadow only when palette entry 1 is black",
            "active_here": shadow_active,
            "note": "shadow pixels are kept opaque black in the RGBA PNGs; "
                    "remove index-1 pixels before RGB inference when shadow_active",
        },
        "palette_rgb": rgb,
        "cycles": cycles_full,
        "frames": all_entries_meta,
        "exported_entries": exported_entries,
        "exported_cycles": cycle_indices,
    }
    if extra_notes:
        info["notes"] = extra_notes
    return info


def export_portrait(game: GameData, out_dir: str) -> dict:
    res = game.load("HMF_L.BMP")
    bmp = decode_bmp(res.data)
    rel = "HMF_L.png"
    path = os.path.join(out_dir, rel)
    save_rgba(bmp.pixels, path)
    verify_png_roundtrip(bmp.pixels, path)
    return {
        "kind": "bmp",
        "resource": "HMF_L.BMP",
        "source": res.source,
        "source_is_override": res.is_override,
        "source_sha256": sha256_bytes(res.data),
        "png": rel,
        "width": bmp.width,
        "height": bmp.height,
        "bit_count": bmp.bit_count,
        "green_keyed_pixels": bmp.green_keyed_pixels,
        "alpha": "opaque (24-bit portrait; no colour-key pixels found)"
        if bmp.green_keyed_pixels == 0 else "contains pure-green keyed pixels",
    }


def composite_character(game: GameData, out_dir: str) -> dict:
    """Composite CDMB1G11 cycle 0 body + WQLAXG1 cycle 0 axe at original centres."""
    body_res = game.load("CDMB1G11.BAM")
    axe_res = game.load("WQLAXG1.BAM")
    body = parse_bam(decode_bamc(body_res.data))
    axe = parse_bam(decode_bamc(axe_res.data))
    bp = palette_rgba(body)
    ap = palette_rgba(axe)
    bframes = body.cycle_frames(0)
    aframes = axe.cycle_frames(0)
    n = min(len(bframes), len(aframes))

    # Union extent around the shared reference point (origin).
    left = top = 10**9
    right = bottom = -10**9
    for e in bframes[:n]:
        f = body.frames[e]
        left = min(left, -f.center_x)
        top = min(top, -f.center_y)
        right = max(right, f.width - f.center_x)
        bottom = max(bottom, f.height - f.center_y)
    for e in aframes[:n]:
        f = axe.frames[e]
        left = min(left, -f.center_x)
        top = min(top, -f.center_y)
        right = max(right, f.width - f.center_x)
        bottom = max(bottom, f.height - f.center_y)
    W, H = right - left, bottom - top
    ox, oy = -left, -top

    out_dir_c = os.path.join(out_dir, "CDMB1G11_WQLAXG1")
    os.makedirs(out_dir_c, exist_ok=True)
    frames = []
    for k in range(n):
        be, ae = bframes[k], aframes[k]
        canvas = np.zeros((H, W, 4), dtype=np.uint8)
        bimg = Image.fromarray(bam_to_rgba(body, be, bp), "RGBA")
        aimg = Image.fromarray(bam_to_rgba(axe, ae, ap), "RGBA")
        bf, af = body.frames[be], axe.frames[ae]
        bpos = (ox - bf.center_x, oy - bf.center_y)
        apos = (ox - af.center_x, oy - af.center_y)
        canvas_img = Image.fromarray(canvas, "RGBA")
        canvas_img.alpha_composite(bimg, dest=bpos)
        canvas_img.alpha_composite(aimg, dest=apos)
        arr = np.array(canvas_img)
        rel = f"CDMB1G11_WQLAXG1/composite_{k:02d}.png"
        save_rgba(arr, os.path.join(out_dir, rel))
        verify_png_roundtrip(arr, os.path.join(out_dir, rel))
        frames.append({
            "frame": k,
            "body_entry": be,
            "axe_entry": ae,
            "body_offset": list(bpos),
            "axe_offset": list(apos),
            "png": rel,
        })
    return {
        "kind": "composite",
        "body": "CDMB1G11.BAM",
        "equipment": "WQLAXG1.BAM",
        "body_cycle": 0,
        "equipment_cycle": 0,
        "body_frames": bframes[:n],
        "equipment_frames": aframes[:n],
        "canvas_width": W,
        "canvas_height": H,
        "origin_x": ox,
        "origin_y": oy,
        "layer_order": "axis-aligned origin = reference point; body drawn then "
                       "equipment alpha-composited on top; offsets are "
                       "origin - frame centre (CVidCell draw rule)",
        "frames": frames,
    }


def export_area(game: GameData, out_dir: str) -> dict:
    wed_res = game.load("AR1000.WED")
    wed = parse_wed(wed_res.data)
    ts_raw, count, size, off = game.tileset("AR1000.TIS")
    tiles = decode_tis_tiles(ts_raw, off, count, size)
    area = assemble_area(wed, {0: tiles})
    H, W = area.shape[:2]
    rel_area = "AR1000/area.png"
    path_area = os.path.join(out_dir, rel_area)
    os.makedirs(os.path.dirname(path_area), exist_ok=True)
    tmp = path_area + ".tmp"
    Image.fromarray(area, "RGB").save(tmp, format="PNG")
    os.replace(tmp, path_area)

    ax, ay = AR1000_ANIM_POS
    half = AR1000_CROP_SIZE // 2
    x0 = max(0, min(W - AR1000_CROP_SIZE, ax - half))
    y0 = max(0, min(H - AR1000_CROP_SIZE, ay - half))
    crop = area[y0:y0 + AR1000_CROP_SIZE, x0:x0 + AR1000_CROP_SIZE]
    rel_crop = "AR1000/area_crop.png"
    path_crop = os.path.join(out_dir, rel_crop)
    tmp = path_crop + ".tmp"
    Image.fromarray(crop, "RGB").save(tmp, format="PNG")
    os.replace(tmp, path_crop)

    are_res = game.load("AR1000.ARE")
    return {
        "kind": "area",
        "area": "AR1000",
        "wed_resource": "AR1000.WED",
        "wed_source": wed_res.source,
        "wed_sha256": sha256_bytes(wed_res.data),
        "tis_resource": "AR1000.TIS",
        "tis_sha256": sha256_bytes(ts_raw),
        "tis_tiles": count,
        "tis_tile_size_bytes": size,
        "layers": [{
            "index": i,
            "tiles_across": l.tiles_across,
            "tiles_down": l.tiles_down,
            "tileset": l.tileset,
            "tile_data_cells": len(l.tile_data),
            "tile_list_len": len(l.tile_list),
        } for i, l in enumerate(wed.layers)],
        "area_png": rel_area,
        "area_width": W,
        "area_height": H,
        "crop_png": rel_crop,
        "crop_rect": [x0, y0, AR1000_CROP_SIZE, AR1000_CROP_SIZE],
        "animation": {
            "resource": "1000MS1.BAM",
            "placement_xy": [ax, ay],
            "placement_source": "AR1000.ARE area-animation record (76-byte entry); "
                                "draw anchor = animation location, frame drawn at "
                                "(x - centre_x, y - centre_y)",
            "placements_in_are": 2,
            "are_sha256": sha256_bytes(are_res.data),
        },
    }


README_TXT = """iwd2r HD pilot 1 — sample bundles (lossless extract)
=====================================================

Machine-readable manifest: meta.json (schema_version 1).
Marker: READY (written last; safe to consume once present).

Conventions
-----------
* Every BAM/BMP image is RGBA PNG, original 1x logical resolution.
* BAM transparent index is 0 -> alpha 0. All other indices are opaque
  (alpha 255) using the BAM's own 256-entry RGBQUAD palette.
* Index 1 is a shadow when palette entry 1 is black. meta.json marks per
  resource whether shadow is active; shadow pixels stay opaque black in the
  PNGs. For RGB inference remove them (or fill from neighbours) when
  shadow.active_here is true. Per-frame shadow_px counts are in meta.json.
* BAM frame files are named by frame-table entry index: <RESREF>/frame_NNN.png.
  A frame entry may be shared by several LUT entries or unused; meta.json
  lists cycles as lists of frame-entry indices (null = 0xFFFF placeholder).
* Centres are signed 16-bit in 1x pixels; the engine draws a frame at
  (anchor_x - center_x, anchor_y - center_y).
* CDMB1G11.BAM and WQLAXG1.BAM use the engine's false-colour runtime palette
  (7 x 12-entry ranges from index 4; index 0 transparent, index 1 shadow).
  Their PNGs therefore show the key palette, not a final in-game colouring.
  Only cycle 0 (one complete walk direction: 10 frames) of each 99-cycle
  BAM is exported; meta.json still lists all 99 cycles.
* CDMB1G11_WQLAXG1/composite_NN.png overlays cycle-0 body + axe frames at
  their original centres on one shared canvas (origin in meta.json).
* AR1000/area.png is the whole assembled WED/TIS base layer (3200x2304 RGB).
  AR1000/area_crop.png is a 512x512 crop centred on the 1000MS1 animation
  anchor (2583,1953). 1000MS1 frames are in 1000MS1/frame_NNN.png.
* No bitmap text is included. Nothing here may be committed to git.

Bundles
-------
UI          GBTNSTD.BAM        12 frames, 3 cycles, 117x25
Portrait    HMF_L.BMP / HMF_L.png  210x330 24-bit
Character   CDMB1G11.BAM       cycle 0: 10 frames (body walk direction)
Equipment   WQLAXG1.BAM        cycle 0: 10 frames (matching axe cycle)
Spell       FIREBAX.BAM        30 frame entries, 1 cycle of 28 LUT entries
Area anim   1000MS1.BAM        16 frame entries, 1 cycle of 54 LUT entries
Area        AR1000 WED/TIS     full area + 512x512 crop
"""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--game", default=os.path.expanduser("~/.local/share/iwd2r/game"))
    ap.add_argument("--out", default=os.path.expanduser("~/hd-exp/samples"))
    args = ap.parse_args(argv)
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    ready_path = os.path.join(out, "READY")
    if os.path.exists(ready_path):
        os.remove(ready_path)

    game = GameData(args.game)
    t0 = time.time()
    meta: dict = {
        "schema_version": 1,
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "generator": "iwd2r-hd-pack pipeline/pilot1 extract.py",
        "game_key_sha256": sha256_bytes(game.key_bytes),
        "conventions": {
            "png": "RGBA, 1x logical size; BAM transparent index 0 -> alpha 0, "
                   "other indices opaque from the BAM palette (BGRA RGBQUAD)",
            "bam_cycles": "cycles[x] is a list of frame-entry indices; null = 0xFFFF",
            "bam_centres": "signed; draw at (anchor_x - center_x, anchor_y - center_y)",
            "shadow": "entry 1 is shadow only if palette entry 1 is black; "
                      "kept opaque black in PNGs, counted per frame",
            "character_palette": "CDMB1G11/WQLAXG1 palettes are runtime-remapped "
                                 "false-colour key palettes; not final colours",
        },
        "bundles": {},
    }

    print("[1/6] UI GBTNSTD.BAM", flush=True)
    meta["bundles"]["ui"] = export_bam_bundle(
        game, out, "GBTNSTD.BAM", None, shadow_active=False,
        extra_notes="UI button: palette entry 1 is black and used as UI black, "
                    "hand-audited as not a character shadow; no bitmap text.")

    print("[2/6] Portrait HMF_L.BMP", flush=True)
    meta["bundles"]["portrait"] = export_portrait(game, out)

    print("[3/6] Character CDMB1G11.BAM + WQLAXG1.BAM (cycle 0)", flush=True)
    meta["bundles"]["character"] = export_bam_bundle(
        game, out, "CDMB1G11.BAM", [0], shadow_active=True,
        extra_notes="One walk direction = cycle 0 (10 frames). 756 of 846 frame "
                    "entries are 1x1 placeholders; only cycle 0 is exported; all "
                    "99 cycles are listed in meta. Runtime palette ranges active.")
    meta["bundles"]["equipment"] = export_bam_bundle(
        game, out, "WQLAXG1.BAM", [0], shadow_active=False,
        extra_notes="Matching axe cycle = cycle 0 (10 frames), same direction as "
                    "CDMB1G11 cycle 0; only cycle 0 exported, all 99 cycles listed.")
    meta["bundles"]["character_axe_composite"] = composite_character(game, out)

    print("[4/6] Spell FIREBAX.BAM", flush=True)
    meta["bundles"]["spell"] = export_bam_bundle(
        game, out, "FIREBAX.BAM", None, shadow_active=False,
        extra_notes="30 frame entries; the single cycle uses 28 LUT entries; "
                    "entries 28/29 are unreferenced by the cycle.")

    print("[5/6] Area animation 1000MS1.BAM", flush=True)
    meta["bundles"]["area_animation"] = export_bam_bundle(
        game, out, "1000MS1.BAM", None, shadow_active=False,
        extra_notes="16 frame entries; 54-entry cycle repeats 0..15 then holds "
                    "frame 15. Anchor placement and context are in bundles.area.")

    print("[6/6] AR1000 WED/TIS area + crop", flush=True)
    meta["bundles"]["area"] = export_area(game, out)

    meta["elapsed_s"] = round(time.time() - t0, 2)

    meta_path = os.path.join(out, "meta.json")
    with open(meta_path + ".tmp", "w") as f:
        json.dump(meta, f, indent=1)
    os.replace(meta_path + ".tmp", meta_path)
    readme_path = os.path.join(out, "README.txt")
    with open(readme_path + ".tmp", "w") as f:
        f.write(README_TXT)
    os.replace(readme_path + ".tmp", readme_path)

    # READY is the last artefact: another worker polls for it.
    with open(ready_path + ".tmp", "w") as f:
        f.write(f"READY {datetime.now(timezone.utc).isoformat()} "
                f"bundles=ui,portrait,character,equipment,spell,area_animation,area "
                f"meta=meta.json\n")
    os.replace(ready_path + ".tmp", ready_path)
    print(f"wrote {meta_path} and {ready_path} in {meta['elapsed_s']}s")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except IEError as e:
        sys.exit(f"extract: {e}")
