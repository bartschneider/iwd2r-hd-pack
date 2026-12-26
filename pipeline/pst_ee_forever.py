#!/usr/bin/env python3
"""PST:EE Forever .HDS upscaled creatures: decode, compare with IWD2, test pack route.

Issue: thierbig/iwd2r-hd-pack#30.  The PST:EE Forever author upscaled 18
Icewind Dale creatures at 4x with SeedVR2 and stores them in the mod's .HDS
format (stash/pst-encounters-hd-sprites in b5635/pst-ee-forever-assets).
This script decodes the .HDS format, audits the 18 prefixes against IWD2's
own resources, and runs the cyclops (MCYC) walk + attack test:

  * HDS format (from the author's tools/site/render.py + tools/packing.py):
      32-byte header: <4sHBBHHIIIII = "HDS1", version, scale (4), margin (1),
      frame count, cycle count, frame-table offset, cycle-table offset,
      lookup-table offset, lookup entry count, crc.
      frame table (16 B each): <HHhhII width, height, centre_x, centre_y,
      stream offset, stream size.  The width/height/centre are the original
      1x BAM frame's values; the HD canvas is (w+2*margin)*scale by
      (h+2*margin)*scale.
      cycle table (4 B each): <HH frame count, lookup start.
      lookup table: u16 frame indices.
      each frame stream (zstd, or zlib in older files): DXT5 block data for
      the x4 RGBA frame, followed by fw*fh*4 bytes of x1 RGBA low-pass.
      The HD frame has anti-aliased alpha and no shadow index; index 1 is
      not stored.

  * Audit: compares every MCYC .HDS with the game's MCYCy*.BAM tables and
    lists, for all 18 prefixes, files present in the stash vs IWD2 resources.

  * MCYC walk + attack test: decodes MCYCWK/WKE (walk) and MCYCA1/A1E
    (attack_1), all 8 stored directions x 30 frames = 480 HD frames, and
    measures silhouette/geometry vs source, true-colour error, palette
    re-indexing to each BAM's own fixed palette, temporal flicker on static
    source pixels, and builds test .I2C files in the pack_creatures.py layout
    (the .HDS frame canvas is larger than 4x with its own centre; the source
    shadow is restored from the BAM).

  * Review sheets go under pack/review/sprite-pilot-1/pst-ee-forever/ (derived
    game art, review only); scratch copies + metrics under ~/hd-exp/pst-ee-forever/.

Usage:
  ~/hd-exp/venv/bin/python pipeline/pst_ee_forever.py --hds-dir ~/hd-exp/pst-ee-forever/hds \
      --pst-tree ~/hd-exp/pst-ee-forever/tree.json --out ~/hd-exp/pst-ee-forever
"""
from __future__ import annotations

import argparse
import io
import json
import os
import struct
import sys
import zlib
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.spatial import cKDTree

_HERE = Path(__file__).resolve().parent
_REPO = _HERE.parent if (_HERE.parent / "pipeline").is_dir() else _HERE
sys.path.insert(0, str(_HERE))

from ie.bam import parse_bamc_or_bam  # noqa: E402
from ie.key import GameData  # noqa: E402
from pack_creatures import HEADER as I2C_HEADER, RECORD as I2C_RECORD, pack_bam  # noqa: E402
from sprite_baseline_review import SourceCache, compose_row, idx_to_rgba  # noqa: E402
from sprite_deterministic_upscale import (  # noqa: E402
    BG, flatten, make_sheet, nearest_display, resample_area,
)

SCALE = 4
MARGIN = 1
HDS_HEADER = struct.Struct("<4sHBBHHIIIII")
HDS_FRAME = struct.Struct("<HHhhII")
HDS_CYCLE = struct.Struct("<HH")
ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"

BASELINE = Path(os.path.expanduser("~/hd-exp/sprite-baseline"))
GAME = Path(os.path.expanduser("~/.local/share/iwd2r/game"))
SCRATCH = Path(os.path.expanduser("~/hd-exp/pst-ee-forever"))
REVIEW_DIR = _REPO / "pack/review/sprite-pilot-1/pst-ee-forever"

# issue #30's 18 IWD2 prefix matches (prefix -> creature name)
PREFIXES = {
    "MBBM": "Black beetle", "MBET": "Copper beetle", "MBFI": "Fire beetle",
    "MBRH": "Rhinoceros beetle", "MCYC": "Cyclops", "MELE": "Earth elemental",
    "MELF": "Fire elemental", "MELW": "Water elemental", "MGFI": "Fire giant",
    "MGFR": "Frost giant", "MGIR": "Iron golem", "MGVE": "Verbeeg",
    "MHAR": "Harpy", "MHIS": "Histachii", "MLI2": "Lizard man",
    "MREM": "Remorhaz", "MUMB": "Elder umber hulk", "MYET": "Tundra yeti",
}
TEST_SEQUENCES = {
    "walk": ("MCYCWK", "MCYCWKE"),
    "attack_1": ("MCYCA1", "MCYCA1E"),
}


def unpack_stream(blob: bytes) -> bytes:
    if blob[:4] == ZSTD_MAGIC:
        import zstandard
        return zstandard.ZstdDecompressor().stream_reader(io.BytesIO(blob)).read()
    return zlib.decompress(blob)


def dds_dxt5_to_rgba(data: bytes, width: int, height: int) -> np.ndarray:
    """Decode raw DXT5 block data to HxWx4 uint8 RGBA through Pillow's DDS reader."""
    hdr = struct.pack("<4sIIIIIII44sII4sIIIIIIIIII", b"DDS ", 124, 0x81007,
                      height, width, len(data), 0, 1, b"\0" * 44, 32, 4,
                      b"DXT5", 0, 0, 0, 0, 0, 0x1000, 0, 0, 0, 0)
    return np.asarray(Image.open(io.BytesIO(hdr + data)).convert("RGBA"))


class Hds:
    """A .HDS file (HDS1): x4 DXT5 HD frames + x1 RGBA low-pass, zstd streams."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.raw = self.path.read_bytes()
        if len(self.raw) < HDS_HEADER.size:
            raise ValueError(f"{self.path}: truncated HDS")
        (self.magic, self.version, self.scale, self.margin, self.n_frames,
         self.n_cycles, self.o_frames, self.o_cycles, self.o_lookup,
         self.n_lookup, self.crc) = HDS_HEADER.unpack_from(self.raw, 0)
        if self.magic != b"HDS1":
            raise ValueError(f"{self.path}: not HDS1 ({self.magic!r})")
        self.frames = [HDS_FRAME.unpack_from(self.raw, self.o_frames + i * HDS_FRAME.size)
                       for i in range(self.n_frames)]
        self.cycles = [HDS_CYCLE.unpack_from(self.raw, self.o_cycles + i * HDS_CYCLE.size)
                       for i in range(self.n_cycles)]
        self.lookup = (list(struct.unpack_from(f"<{self.n_lookup}H", self.raw, self.o_lookup))
                       if self.n_lookup else [])

    def frame_canvas(self, i: int) -> tuple[int, int]:
        w, h, _cx, _cy, _off, _size = self.frames[i]
        return w + 2 * self.margin, h + 2 * self.margin

    def decode(self, i: int) -> tuple[np.ndarray, np.ndarray]:
        """(HD RGBA x4 (fh*s, fw*s, 4), low RGBA x1 (fh, fw, 4)) for frame i."""
        w, h, _cx, _cy, off, size = self.frames[i]
        if size == 0:
            fw, fh = w + 2 * self.margin, h + 2 * self.margin
            return (np.zeros((fh * self.scale, fw * self.scale, 4), np.uint8),
                    np.zeros((fh, fw, 4), np.uint8))
        blob = unpack_stream(self.raw[off:off + size])
        fw, fh = w + 2 * self.margin, h + 2 * self.margin
        tw, th = fw * self.scale, fh * self.scale
        dxt = ((tw + 3) // 4) * ((th + 3) // 4) * 16
        low = fw * fh * 4
        if len(blob) < dxt + low:
            raise ValueError(f"{self.path} frame {i}: stream {len(blob)} < {dxt + low}")
        hd = dds_dxt5_to_rgba(blob[:dxt], tw, th)
        lo = np.frombuffer(blob[dxt:dxt + low], dtype=np.uint8).reshape(fh, fw, 4).copy()
        return hd, lo

    def cycle_frames(self, c: int) -> list[int]:
        count, start = self.cycles[c]
        return [self.lookup[start + k] for k in range(count)]


# ------------------------------------------------------------------ quantise / I2C

def palette_tree(pal_rgb: np.ndarray) -> cKDTree:
    """Nearest-colour tree over the BAM palette's real colours (indices 2..255)."""
    return cKDTree(pal_rgb[2:].astype(np.float64))


def quantise_hd(hd: np.ndarray, tree: cKDTree, alpha_threshold: int = 128) -> np.ndarray:
    """Palette-index the opaque HDS HD pixels; 0 outside.  No new indices/colours."""
    mask = hd[..., 3] > alpha_threshold
    out = np.zeros(hd.shape[:2], np.uint8)
    rgb = hd[..., :3][mask].astype(np.float64)
    if len(rgb):
        _d, idx = tree.query(rgb)
        out[mask] = (idx + 2).astype(np.uint8)
    return out


def add_source_shadow(q: np.ndarray, src_idx: np.ndarray, margin: int = MARGIN,
                      scale: int = SCALE) -> np.ndarray:
    """Put the BAM's shadow mask (index 1) back under the HD body as index 1."""
    out = q.copy()
    if src_idx.size and (src_idx == 1).any():
        sh = (src_idx == 1)
        sh4 = np.repeat(np.repeat(sh, scale, axis=0), scale, axis=1)
        m = margin * scale
        sh4_pad = np.zeros(out.shape, bool)
        sh4_pad[m:m + sh4.shape[0], m:m + sh4.shape[1]] = sh4
        out[(out == 0) & sh4_pad] = 1
    return out


def i2c_record_for(bam_frame, hds_frame, blob_off: int, blob_n: int,
                   scale: int = SCALE, margin: int = MARGIN) -> tuple:
    w, h, cx, cy = bam_frame.width, bam_frame.height, bam_frame.center_x, bam_frame.center_y
    if w == 0 or h == 0:
        return I2C_RECORD.pack(w, h, cx, cy, 0, 0, 0, 0, 0, 0, 0)
    fw, fh = w + 2 * margin, h + 2 * margin
    return I2C_RECORD.pack(w, h, cx, cy, fw * scale, fh * scale,
                           (cx + margin) * scale, (cy + margin) * scale,
                           blob_off, blob_n, 0)


def write_hds_i2c(bam, hds: Hds, quantised_by_entry: dict[int, np.ndarray],
                  out_path: Path, level: int = 6) -> dict:
    """Write a test .I2C in pack_creatures.py's layout from HDS frames + BAM metadata.

    quantised_by_entry[e] is the x4 indexed image (with shadow restored) for
    BAM frame entry e, in the HDS padded canvas.
    """
    n = bam.frame_count
    base = I2C_HEADER.size + I2C_RECORD.size * n
    records, blobs, seen, at, raw_size = [], [], {}, base, 0
    for e in range(n):
        f = bam.frames[e]
        q = quantised_by_entry[e]
        w, h = f.width, f.height
        if w == 0 or h == 0:
            records.append(i2c_record_for(f, hds.frames[e], 0, 0))
            continue
        raw = q.tobytes()
        raw_size += len(raw)
        key = (q.shape, raw)
        if key not in seen:
            z = zlib.compress(raw, level)
            seen[key] = (at, len(z))
            blobs.append(z)
            at += len(z)
        off, size = seen[key]
        records.append(i2c_record_for(f, hds.frames[e], off, size))
    head = I2C_HEADER.pack(b"I2C1", n, SCALE, bam.transparent_index)
    blob = b"".join([head, *records, *blobs])
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(blob)
    return verify_hds_i2c(blob, bam, quantised_by_entry)


def verify_hds_i2c(blob: bytes, bam, quantised_by_entry: dict[int, np.ndarray]) -> dict:
    """Read the .I2C back and check header, records, centres, payloads and index semantics."""
    sig, count, scale, transparent = I2C_HEADER.unpack_from(blob, 0)
    issues = []
    if (sig, count, scale, transparent) != (b"I2C1", bam.frame_count, SCALE, bam.transparent_index):
        issues.append("header mismatch")
    seen_blobs = 0
    by_off: dict[tuple[int, int], bytes] = {}
    shadow_px = body_px = transparent_px = 0
    for e in range(count):
        w1, h1, cx1, cy1, w, h, cx, cy, off, n, zero = I2C_RECORD.unpack_from(
            blob, I2C_HEADER.size + e * I2C_RECORD.size)
        f = bam.frames[e]
        if (w1, h1, cx1, cy1, zero) != (f.width, f.height, f.center_x, f.center_y, 0):
            issues.append(f"frame {e}: original geometry differs")
        if n == 0:
            continue
        if (off, n) not in by_off:
            if off + n > len(blob):
                issues.append(f"frame {e}: blob out of range")
                continue
            by_off[(off, n)] = zlib.decompress(blob[off:off + n])
            seen_blobs += 1
        raw = by_off[(off, n)]
        exp = quantised_by_entry[e]
        if raw != exp.tobytes():
            issues.append(f"frame {e}: payload differs")
        if (w, h) != ((w1 + 2 * MARGIN) * SCALE, (h1 + 2 * MARGIN) * SCALE):
            issues.append(f"frame {e}: pack size {w}x{h} not HDS canvas")
        if (cx, cy) != ((cx1 + MARGIN) * SCALE, (cy1 + MARGIN) * SCALE):
            issues.append(f"frame {e}: pack centre {cx},{cy} not HDS canvas")
        q = np.frombuffer(raw, np.uint8).reshape(h, w)
        shadow_px += int((q == 1).sum())
        body_px += int((q > 1).sum())
        transparent_px += int((q == 0).sum())
        if ((q == 1) & (q == 0)).any():
            issues.append(f"frame {e}: impossible index overlap")
    return {
        "file_bytes": len(blob),
        "header": {"sig": sig.decode(), "frames": count, "scale": scale,
                   "transparent": transparent},
        "unique_blobs": seen_blobs,
        "uncompressed_bytes": body_px + shadow_px + transparent_px,
        "body_px": body_px, "shadow_px": shadow_px, "transparent_px": transparent_px,
        "issues": issues,
    }


# ------------------------------------------------------------------ audit

def load_pst_tree(tree_path: Path | None) -> dict[str, list[str]]:
    """stem -> path under stash/pst-encounters-hd-sprites from the GitHub tree JSON."""
    out: dict[str, list[str]] = {}
    if not tree_path or not Path(tree_path).exists():
        return out
    tree = json.loads(Path(tree_path).read_text())["tree"]
    for x in tree:
        p = x["path"]
        if x["type"] == "blob" and p.startswith("stash/pst-encounters-hd-sprites/"):
            name = p.rsplit("/", 1)[1]
            if name.upper().endswith(".HDS"):
                out[name[:-4].upper()] = p
    return out


def audit(hds_dir: Path, game_dir: Path, tree_path: Path | None,
          baseline: Path = BASELINE) -> dict:
    inv = json.loads((baseline / "inventory.json").read_text())
    iwd2_by_prefix: dict[str, set[str]] = {p: set() for p in PREFIXES}
    pal_by_prefix: dict[str, Counter] = {p: Counter() for p in PREFIXES}
    for r in inv["resources"]:
        name = r["resource"].upper()
        for p in PREFIXES:
            if name.startswith(p):
                iwd2_by_prefix[p].add(name)
                pal_by_prefix[p][r["palette_model"]] += 1
    pst_files = load_pst_tree(tree_path)
    pst_by_prefix: dict[str, set[str]] = {p: set() for p in PREFIXES}
    for stem in pst_files:
        for p in PREFIXES:
            if stem.startswith(p):
                pst_by_prefix[p].add(stem)

    prefixes = {}
    total_iwd2 = total_pst = total_common = 0
    for p, label in PREFIXES.items():
        iw, pst = iwd2_by_prefix[p], pst_by_prefix[p]
        common = iw & pst
        total_iwd2 += len(iw); total_pst += len(pst); total_common += len(common)
        prefixes[p] = {
            "creature": label,
            "iwd2_resources": len(iw),
            "pst_files": len(pst),
            "common": sorted(common),
            "common_count": len(common),
            "missing_in_pst": sorted(iw - pst),
            "extra_in_pst": sorted(pst - iw),
            "iwd2_palette_models": dict(pal_by_prefix[p]),
        }

    # MCYC .HDS headers vs IWD2 BAM tables (frame geometry, cycles, LUT)
    game = GameData(str(game_dir))
    mcyc = []
    for path in sorted(Path(hds_dir).glob("MCYC*.HDS")):
        res = path.stem.upper()
        h = Hds(path)
        row = {
            "resource": res,
            "hds_frames": h.n_frames, "hds_cycles": h.n_cycles,
            "hds_lookup": h.n_lookup, "hds_scale": h.scale,
            "hds_margin": h.margin, "hds_version": h.version,
            "hds_bytes": len(h.raw),
            "hds_frame_canvas_max": [max(x[0] for x in h.frames),
                                     max(x[1] for x in h.frames)],
        }
        try:
            bam = parse_bamc_or_bam(game.load(res + ".BAM").data)
        except Exception:
            row["iwd2_bam"] = False
            mcyc.append(row)
            continue
        row["iwd2_bam"] = True
        row.update({
            "bam_frames": bam.frame_count, "bam_cycles": bam.cycle_count,
            "bam_lookup": len(bam.frame_lut),
            "frames_order_equal": (h.n_frames == bam.frame_count and all(
                (f.width, f.height, f.center_x, f.center_y) ==
                (h.frames[i][0], h.frames[i][1], h.frames[i][2], h.frames[i][3])
                for i, f in enumerate(bam.frames))),
            "cycles_equal": ([tuple(c) for c in h.cycles] ==
                             [(c.frames, c.start) for c in bam.cycles]),
            "lookup_equal": (h.n_lookup == len(bam.frame_lut) and
                             h.lookup == bam.frame_lut),
        })
        if not row["frames_order_equal"]:
            row["frames_note"] = (
                f"HDS {h.n_frames} frames vs BAM {bam.frame_count}; HDS drops the "
                "held repeat frame(s) per direction and flattens the cycle (head_turn)")
        if not row["cycles_equal"]:
            row["hds_cycle_list"] = [list(c) for c in h.cycles]
            row["bam_cycle_list"] = [[c.frames, c.start] for c in bam.cycles]
        mcyc.append(row)
    return {
        "prefixes": prefixes,
        "prefix_totals": {"iwd2_resources": total_iwd2, "pst_files": total_pst,
                          "common": total_common},
        "mcyc_hds_vs_bam": mcyc,
    }


# ------------------------------------------------------------------ metrics

def _hist_stats(hist: np.ndarray) -> dict:
    tot = int(hist.sum())
    if tot == 0:
        return {"mean": None, "median": None, "p95": None, "count": 0}
    vals = np.arange(len(hist), dtype=np.float64)
    mean = float((hist * vals).sum() / tot)
    cdf = np.cumsum(hist)
    med = float(vals[np.searchsorted(cdf, 0.5 * tot)])
    p95 = float(vals[np.searchsorted(cdf, 0.95 * tot)])
    return {"mean": round(mean, 3), "median": round(med, 1),
            "p95": round(p95, 1), "count": tot}


def analyse(game_dir: Path, hds_dir: Path, baseline: Path, out_dir: Path) -> dict:
    """Decode MCYC walk + attack (all 8 stored dirs x 30 frames) and measure everything."""
    game = GameData(str(game_dir))
    out_dir.mkdir(parents=True, exist_ok=True)
    i2c_dir = out_dir / "i2c_test"
    i2c_dir.mkdir(parents=True, exist_ok=True)

    pal_hist = np.zeros(512, np.int64)       # palette quantisation distance (Euclid)
    raw_hist = np.zeros(512, np.int64)       # raw HDS block mean vs source RGB (Euclid)
    raw_abs = np.zeros(3, np.float64)
    raw_signed = np.zeros(3, np.float64)
    raw_n = 0
    silhouette = {"iou_1x": [], "area_ratio_1x": [], "iou_4x": [],
                  "centroid_drift_px": [], "bbox_drift_px": []}
    frames_meta = []
    all_i2c = {}
    sequences: dict[str, dict] = {}
    transition_stats = {"static_body_px": 0, "static_body_changed_px": 0,
                        "static_body_changed_ge10pct": 0, "static_body_hd_px": 0,
                        "static_body_hd_changed_px": 0,
                        "static_body_transparency_flips": 0,
                        "static_transparent_px": 0, "static_transparent_flips": 0,
                        "static_raw_rgb_abs_sum": 0.0, "static_raw_rgb_n": 0,
                        "motion_ratio_raw": [], "motion_ratio_quant": [],
                        "transitions": 0}
    per_seq_trans = {}

    for seq_name, (base_res, ext_res) in TEST_SEQUENCES.items():
        res_bams = {}
        res_hds = {}
        res_trees = {}
        res_q: dict[str, dict[int, np.ndarray]] = {}
        for res in (base_res, ext_res):
            bam = parse_bamc_or_bam(game.load(res + ".BAM").data)
            hds = Hds(Path(hds_dir) / f"{res}.HDS")
            pal_rgb = np.array(bam.palette_rgb(), dtype=np.uint8)
            res_bams[res], res_hds[res] = bam, hds
            res_trees[res] = palette_tree(pal_rgb)
            res_q[res] = {}
            # sanity: HDS frame geometry equals the BAM frame entries
            assert hds.n_frames == bam.frame_count, (res, hds.n_frames, bam.frame_count)
            for e, f in enumerate(bam.frames):
                meta = hds.frames[e]
                assert (meta[0], meta[1], meta[2], meta[3]) == (f.width, f.height, f.center_x, f.center_y), (res, e)
        seq_metrics = {"base_resource": base_res, "extension_resource": ext_res,
                       "stored_directions": 8, "frames_per_direction": 30,
                       "frames_total": 240, "dirs": {}}
        tr = {"transitions": 0, "static_body_px": 0, "static_body_changed_px": 0,
              "static_body_changed_ge10pct": 0, "static_body_hd_px": 0,
              "static_body_hd_changed_px": 0, "static_body_transparency_flips": 0,
              "static_transparent_px": 0, "static_transparent_flips": 0,
              "static_raw_rgb_abs_sum": 0.0, "static_raw_rgb_n": 0,
              "static_q_rgb_abs_sum": 0.0, "static_q_rgb_n": 0,
              "static_q_rgb_hist": np.zeros(256, np.int64),
              "motion_ratio_raw": [], "motion_ratio_quant": []}
        for d in range(8):
            res = base_res if d < 5 else ext_res
            bam, hds, tree = res_bams[res], res_hds[res], res_trees[res]
            pal_rgb = np.array(bam.palette_rgb(), dtype=np.uint8)
            cyc = bam.cycles[d]
            src_entries = [bam.frame_lut[cyc.start + k] for k in range(cyc.frames)]
            hds_entries = hds.cycle_frames(d)
            n = min(len(src_entries), len(hds_entries))
            # Common anchor-relative 1x canvas for transition comparisons.
            fmeta = [bam.frames[e] for e in src_entries[:n]]
            left = min(-f.center_x for f in fmeta) - MARGIN
            top = min(-f.center_y for f in fmeta) - MARGIN
            right = max(-f.center_x + f.width for f in fmeta) + MARGIN
            bottom = max(-f.center_y + f.height for f in fmeta) + MARGIN
            CW, CH = right - left, bottom - top
            prev = None
            dir_metrics = []
            # LUT for rendering indexed frames on the grey sheet background
            rgb_lut = np.zeros((256, 3), np.uint8)
            rgb_lut[:] = pal_rgb
            rgb_lut[0] = BG
            rgb_lut[1] = 0
            for k in range(n):
                e_src = src_entries[k]
                e_hds = hds_entries[k]
                f = bam.frames[e_src]
                hw, hh, hcx, hcy, _, _ = hds.frames[e_hds]
                assert (hw, hh, hcx, hcy) == (f.width, f.height, f.center_x, f.center_y)
                idx = np.frombuffer(bam.indices[e_src], dtype=np.uint8).reshape(f.height, f.width)
                hd, _lo = hds.decode(e_hds)
                assert hd.shape[:2] == ((f.height + 2 * MARGIN) * SCALE,
                                        (f.width + 2 * MARGIN) * SCALE)
                q = quantise_hd(hd, tree)
                q_full = add_source_shadow(q, idx)
                res_q[res][e_src] = q_full
                m = MARGIN * SCALE
                hd_crop = hd[m:m + f.height * SCALE, m:m + f.width * SCALE]
                q_crop = q_full[m:m + f.height * SCALE, m:m + f.width * SCALE]

                body = idx > 1
                shadow = idx == 1
                # --- silhouette 1x / 4x, centroid & bbox drift (frame-local, same frame meta)
                a1 = hd_crop[..., 3].astype(np.float32).reshape(f.height, SCALE, f.width, SCALE).mean(axis=(1, 3))
                mask1 = a1 > 127.5
                inter = int((mask1 & body).sum()); union = int((mask1 | body).sum())
                iou1 = inter / union if union else 1.0
                ratio1 = float(mask1.sum() / max(1, body.sum()))
                body4 = np.repeat(np.repeat(body, SCALE, axis=0), SCALE, axis=1)
                mask4 = q_crop > 0
                iou4 = float((mask4 & body4).sum() / max(1, (mask4 | body4).sum()))
                ys, xs = np.nonzero(body); ys1, xs1 = np.nonzero(mask1)
                if len(ys) and len(ys1):
                    cdx = float(xs1.mean() - xs.mean()); cdy = float(ys1.mean() - ys.mean())
                    cdrift = float(np.hypot(cdx, cdy))
                else:
                    cdx = cdy = cdrift = 0.0
                bb = 0
                if len(ys) and len(ys1):
                    bb = max(abs(int(xs1.min() - xs.min())), abs(int(ys1.min() - ys.min())),
                             abs(int(xs1.max() - xs.max())), abs(int(ys1.max() - ys.max())))
                silhouette["iou_1x"].append(iou1); silhouette["area_ratio_1x"].append(ratio1)
                silhouette["iou_4x"].append(iou4)
                silhouette["centroid_drift_px"].append(cdrift)
                silhouette["bbox_drift_px"].append(bb)

                # --- raw colour vs source palette on source body pixels
                hd_flat = flatten(hd).astype(np.float32)  # full padded canvas, RGB on BG
                fh, fw = f.height + 2 * MARGIN, f.width + 2 * MARGIN
                hd1_padded = hd_flat.reshape(fh, SCALE, fw, SCALE, 3).mean(axis=(1, 3))
                hd1 = hd_flat[m:m + f.height * SCALE, m:m + f.width * SCALE] \
                    .reshape(f.height, SCALE, f.width, SCALE, 3).mean(axis=(1, 3))
                src_rgb = pal_rgb[idx].astype(np.float32)
                if body.any():
                    diff = hd1[body] - src_rgb[body]
                    raw_abs += np.abs(diff).sum(axis=0)
                    raw_signed += diff.sum(axis=0)
                    raw_n += int(body.sum())
                    eu = np.sqrt((diff ** 2).sum(axis=1))
                    raw_hist += np.bincount(np.clip(np.rint(eu), 0, 511).astype(int), minlength=512)

                # --- palette quantisation error on opaque HD pixels
                op = hd[..., 3] > 128
                if op.any():
                    rgb = hd[op][:, :3].astype(np.float64)
                    qi = tree.query(rgb)[1]
                    pal_pts = pal_rgb[2:].astype(np.float64)
                    dist = np.linalg.norm(rgb - pal_pts[qi], axis=1)
                    pal_hist += np.bincount(np.clip(np.rint(dist), 0, 511).astype(int), minlength=512)

                # --- per-frame metric record
                dir_metrics.append({
                    "k": k, "hds_frame": e_hds, "bam_frame": e_src,
                    "width": f.width, "height": f.height,
                    "center_x": f.center_x, "center_y": f.center_y,
                    "hd_canvas": [hd.shape[1], hd.shape[0]],
                    "pack_centre": [(f.center_x + MARGIN) * SCALE, (f.center_y + MARGIN) * SCALE],
                    "iou_1x": round(iou1, 4), "area_ratio_1x": round(ratio1, 4),
                    "iou_4x": round(iou4, 4),
                    "centroid_dx": round(cdx, 3), "centroid_dy": round(cdy, 3),
                    "centroid_drift_px": round(cdrift, 3), "bbox_drift_px": int(bb),
                    "body_px_src": int(body.sum()), "shadow_px_src": int(shadow.sum()),
                    "body_px_hds_x4": int(mask4.sum()),
                    "body_px_i2c": int((q_full > 1).sum()),
                    "shadow_px_i2c": int((q_full == 1).sum()),
                })

                # --- place this frame on the common anchor canvas for transitions
                ox = -f.center_x - left
                oy = -f.center_y - top
                canvas_idx = np.zeros((CH, CW), np.uint8)
                canvas_idx[oy:oy + f.height, ox:ox + f.width] = idx
                # HDS padded canvas starts one 1x px above-left of the source frame rect
                qx1, qy1 = ox - MARGIN, oy - MARGIN
                canvas_q4 = np.zeros((CH * SCALE, CW * SCALE), np.uint8)
                qx4, qy4 = qx1 * SCALE, qy1 * SCALE
                canvas_q4[qy4:qy4 + fh * SCALE, qx4:qx4 + fw * SCALE] = q_full
                canvas_hd1 = np.zeros((CH, CW, 3), np.float32)
                canvas_hd1[qy1:qy1 + fh, qx1:qx1 + fw] = hd1_padded
                canvas_mask1 = np.zeros((CH, CW), bool)
                a1_padded = hd[..., 3].astype(np.float32).reshape(fh, SCALE, fw, SCALE).mean(axis=(1, 3)) > 127.5
                canvas_mask1[qy1:qy1 + fh, qx1:qx1 + fw] = a1_padded
                canvas_q1 = np.zeros((CH, CW, 3), np.float32)
                q4_rgb = rgb_lut[q_full]  # (4fh, 4fw, 3)
                q1_rgb = q4_rgb.astype(np.float32).reshape(fh, SCALE, fw, SCALE, 3).mean(axis=(1, 3))
                canvas_q1[qy1:qy1 + fh, qx1:qx1 + fw] = q1_rgb
                canvas_src1 = rgb_lut[canvas_idx].astype(np.float32)
                this_rect = (oy, oy + f.height, ox, ox + f.width)

                if prev is not None:
                    (p_idx, p_q4, p_hd1, p_mask1, p_q1, p_src1, p_rect) = prev
                    static_body = (canvas_idx > 1) & (p_idx > 1) & (canvas_idx == p_idx)
                    # static transparent: inside both source frame rectangles
                    yi0 = max(this_rect[0], p_rect[0]); yi1 = min(this_rect[1], p_rect[1])
                    xi0 = max(this_rect[2], p_rect[2]); xi1 = min(this_rect[3], p_rect[3])
                    in_both = np.zeros((CH, CW), bool)
                    if yi1 > yi0 and xi1 > xi0:
                        in_both[yi0:yi1, xi0:xi1] = True
                    static_trans = in_both & (canvas_idx == 0) & (p_idx == 0)
                    q4_blocks = canvas_q4.reshape(CH, SCALE, CW, SCALE).transpose(0, 2, 1, 3)
                    pq4_blocks = p_q4.reshape(CH, SCALE, CW, SCALE).transpose(0, 2, 1, 3)
                    if static_body.any():
                        changed = (q4_blocks[static_body] != pq4_blocks[static_body])  # (n,4,4)
                        flatc = changed.reshape(changed.shape[0], -1)
                        anyc = flatc.any(axis=1)
                        frac = flatc.mean(axis=1)
                        tr["static_body_px"] += int(static_body.sum())
                        tr["static_body_changed_px"] += int(anyc.sum())
                        tr["static_body_changed_ge10pct"] += int((frac >= 0.10).sum())
                        tr["static_body_hd_px"] += int(changed.size)
                        tr["static_body_hd_changed_px"] += int(changed.sum())
                        trans_a = (q4_blocks[static_body] == 0) != (pq4_blocks[static_body] == 0)
                        tr["static_body_transparency_flips"] += int(
                            trans_a.reshape(trans_a.shape[0], -1).any(axis=1).sum())
                        d_raw = np.abs(canvas_hd1[static_body] - p_hd1[static_body])
                        tr["static_raw_rgb_abs_sum"] += float(d_raw.sum())
                        tr["static_raw_rgb_n"] += int(d_raw.size)
                        # rendered palette-colour change at x4 pixels of static source body blocks
                        q_rgb_blocks = rgb_lut[canvas_q4].reshape(CH, SCALE, CW, SCALE, 3) \
                            .transpose(0, 2, 1, 3, 4)
                        pq_rgb_blocks = rgb_lut[p_q4].reshape(CH, SCALE, CW, SCALE, 3) \
                            .transpose(0, 2, 1, 3, 4)
                        dq = np.abs(q_rgb_blocks[static_body].astype(np.int16) -
                                    pq_rgb_blocks[static_body].astype(np.int16)).max(axis=-1)
                        tr["static_q_rgb_abs_sum"] += float(dq.sum())
                        tr["static_q_rgb_n"] += int(dq.size)
                        tr["static_q_rgb_hist"] += np.bincount(
                            np.clip(dq, 0, 255).astype(int).ravel(), minlength=256)
                    if static_trans.any():
                        flips = (canvas_mask1 != p_mask1)[static_trans]
                        tr["static_transparent_px"] += int(static_trans.sum())
                        tr["static_transparent_flips"] += int(flips.sum())
                    union_body = (canvas_idx > 1) | (p_idx > 1)
                    if union_body.any():
                        ds = np.abs(canvas_src1[union_body] - p_src1[union_body]).mean()
                        if ds > 0.05:
                            tr["motion_ratio_raw"].append(
                                float(np.abs(canvas_hd1[union_body] - p_hd1[union_body]).mean() / ds))
                            tr["motion_ratio_quant"].append(
                                float(np.abs(canvas_q1[union_body] - p_q1[union_body]).mean() / ds))
                    tr["transitions"] += 1
                prev = (canvas_idx, canvas_q4, canvas_hd1, canvas_mask1, canvas_q1, canvas_src1, this_rect)

            agg = {"frames": len(dir_metrics),
                   "iou_1x_mean": round(float(np.mean([x["iou_1x"] for x in dir_metrics])), 4),
                   "iou_1x_min": round(float(np.min([x["iou_1x"] for x in dir_metrics])), 4),
                   "iou_4x_mean": round(float(np.mean([x["iou_4x"] for x in dir_metrics])), 4),
                   "area_ratio_1x_mean": round(float(np.mean([x["area_ratio_1x"] for x in dir_metrics])), 4),
                   "area_ratio_1x_min": round(float(np.min([x["area_ratio_1x"] for x in dir_metrics])), 4),
                   "area_ratio_1x_max": round(float(np.max([x["area_ratio_1x"] for x in dir_metrics])), 4),
                   "centroid_drift_px_mean": round(float(np.mean([x["centroid_drift_px"] for x in dir_metrics])), 3),
                   "centroid_drift_px_max": round(float(np.max([x["centroid_drift_px"] for x in dir_metrics])), 3),
                   "bbox_drift_px_max": int(max(x["bbox_drift_px"] for x in dir_metrics))}
            seq_metrics["dirs"][f"dir{d}"] = {"source": res, "frames": dir_metrics, "summary": agg}

        # aggregate transitions
        ratio_raw = tr.pop("motion_ratio_raw"); ratio_q = tr.pop("motion_ratio_quant")
        tr["motion_ratio_raw_mean"] = round(float(np.mean(ratio_raw)), 4) if ratio_raw else None
        tr["motion_ratio_raw_median"] = round(float(np.median(ratio_raw)), 4) if ratio_raw else None
        tr["motion_ratio_quant_mean"] = round(float(np.mean(ratio_q)), 4) if ratio_q else None
        tr["motion_ratio_quant_median"] = round(float(np.median(ratio_q)), 4) if ratio_q else None
        tr["static_body_changed_pct"] = round(100.0 * tr["static_body_changed_px"] /
                                              max(1, tr["static_body_px"]), 4)
        tr["static_body_changed_ge10pct_pct"] = round(100.0 * tr["static_body_changed_ge10pct"] /
                                                      max(1, tr["static_body_px"]), 4)
        tr["static_body_hd_changed_pct"] = round(100.0 * tr["static_body_hd_changed_px"] /
                                                 max(1, tr["static_body_hd_px"]), 4)
        tr["static_body_transparency_flip_pct"] = round(100.0 * tr["static_body_transparency_flips"] /
                                                        max(1, tr["static_body_px"]), 4)
        tr["static_transparent_flip_pct"] = round(100.0 * tr["static_transparent_flips"] /
                                                  max(1, tr["static_transparent_px"]), 4)
        tr["static_raw_rgb_mae"] = round(tr["static_raw_rgb_abs_sum"] /
                                         max(1, tr["static_raw_rgb_n"]), 3)
        qh = tr.pop("static_q_rgb_hist")
        qt = int(qh.sum())
        tr["static_quant_rgb_mae_maxchannel"] = round(tr["static_q_rgb_abs_sum"] /
                                                      max(1, tr["static_q_rgb_n"]), 3)
        tr["static_quant_rgb_px_gt8_pct"] = round(100.0 * float(qh[9:].sum()) / max(1, qt), 3)
        tr["static_quant_rgb_px_gt16_pct"] = round(100.0 * float(qh[17:].sum()) / max(1, qt), 3)
        tr["static_quant_rgb_px_gt32_pct"] = round(100.0 * float(qh[33:].sum()) / max(1, qt), 3)
        tr["static_quant_rgb_px_p95_maxchannel"] = int(np.searchsorted(np.cumsum(qh), 0.95 * qt))
        tr["_qh"] = qh
        seq_metrics["temporal"] = tr
        per_seq_trans[seq_name] = tr
        sequences[seq_name] = seq_metrics

        # I2C test files for base + extension resources
        for res in (base_res, ext_res):
            bam, hds = res_bams[res], res_hds[res]
            q_by_e = res_q[res]
            missing = [e for e in range(bam.frame_count) if e not in q_by_e]
            if missing:
                # e.g. unused/duplicate frames; HDS has them all, decode now
                for e in missing:
                    if bam.frames[e].width and bam.frames[e].height:
                        hd, _ = hds.decode(e)
                        idx = np.frombuffer(bam.indices[e], np.uint8).reshape(
                            bam.frames[e].height, bam.frames[e].width)
                        q_by_e[e] = add_source_shadow(
                            quantise_hd(hd, res_trees[res]), idx)
            out_path = i2c_dir / f"{res}.I2C"
            info = write_hds_i2c(bam, hds, q_by_e, out_path)
            raw_bam = game.load(res + ".BAM").data
            base_blob, _ = pack_bam(raw_bam)
            info["pack_creatures_baseline_bytes"] = len(base_blob)
            info["size_ratio_vs_epx_i2c"] = round(info["file_bytes"] / len(base_blob), 4)
            info["path"] = str(out_path)
            all_i2c[res] = info

        # free per-resource q cache after I2C built for this sequence
        res_q = {}

    pal_stats = _hist_stats(pal_hist)
    raw_stats = _hist_stats(raw_hist)
    overall_temporal = {
        "static_body_px": sum(per_seq_trans[s]["static_body_px"] for s in per_seq_trans),
        "static_body_changed_px": sum(per_seq_trans[s]["static_body_changed_px"] for s in per_seq_trans),
        "static_body_changed_ge10pct": sum(per_seq_trans[s]["static_body_changed_ge10pct"] for s in per_seq_trans),
        "static_body_hd_changed_px": sum(per_seq_trans[s]["static_body_hd_changed_px"] for s in per_seq_trans),
        "static_body_hd_px": sum(per_seq_trans[s]["static_body_hd_px"] for s in per_seq_trans),
        "static_transparent_px": sum(per_seq_trans[s]["static_transparent_px"] for s in per_seq_trans),
        "static_transparent_flips": sum(per_seq_trans[s]["static_transparent_flips"] for s in per_seq_trans),
        "transitions": sum(per_seq_trans[s]["transitions"] for s in per_seq_trans),
    }
    overall_temporal["static_body_changed_pct"] = round(
        100.0 * overall_temporal["static_body_changed_px"] / max(1, overall_temporal["static_body_px"]), 4)
    overall_temporal["static_body_changed_ge10pct_pct"] = round(
        100.0 * overall_temporal["static_body_changed_ge10pct"] / max(1, overall_temporal["static_body_px"]), 4)
    overall_temporal["static_body_hd_changed_pct"] = round(
        100.0 * overall_temporal["static_body_hd_changed_px"] / max(1, overall_temporal["static_body_hd_px"]), 4)
    overall_temporal["static_transparent_flip_pct"] = round(
        100.0 * overall_temporal["static_transparent_flips"] / max(1, overall_temporal["static_transparent_px"]), 4)
    overall_temporal["static_raw_rgb_mae"] = round(
        sum(per_seq_trans[s]["static_raw_rgb_abs_sum"] for s in per_seq_trans) /
        max(1, sum(per_seq_trans[s]["static_raw_rgb_n"] for s in per_seq_trans)), 3)
    qh = sum(per_seq_trans[s]["_qh"] for s in per_seq_trans)
    qt = int(qh.sum())
    overall_temporal["static_quant_rgb_mae_maxchannel"] = round(
        sum(per_seq_trans[s]["static_q_rgb_abs_sum"] for s in per_seq_trans) /
        max(1, sum(per_seq_trans[s]["static_q_rgb_n"] for s in per_seq_trans)), 3)
    overall_temporal["static_quant_rgb_px_gt8_pct"] = round(100.0 * float(qh[9:].sum()) / max(1, qt), 3)
    overall_temporal["static_quant_rgb_px_gt16_pct"] = round(100.0 * float(qh[17:].sum()) / max(1, qt), 3)
    overall_temporal["static_quant_rgb_px_gt32_pct"] = round(100.0 * float(qh[33:].sum()) / max(1, qt), 3)
    overall_temporal["static_quant_rgb_px_p95_maxchannel"] = int(np.searchsorted(np.cumsum(qh), 0.95 * qt))
    for s in per_seq_trans:
        per_seq_trans[s].pop("_qh", None)

    def _agg(name):
        v = silhouette[name]
        return {"mean": round(float(np.mean(v)), 4), "min": round(float(np.min(v)), 4),
                "max": round(float(np.max(v)), 4)}

    metrics = {
        "schema_version": 1,
        "generator": "iwd2r-hd-pack pipeline/pst_ee_forever.py",
        "subject": "MCYC cyclops, PST:EE Forever HDS vs IWD2 BAM",
        "hds_format": {
            "header_struct": "<4sHBBHHIIIII", "magic": "HDS1", "version": 1,
            "scale": SCALE, "margin": MARGIN,
            "stream": "zstd (0x28b52ffd; older files zlib): DXT5 x4 RGBA then x1 RGBA low-pass",
            "note": "width/height/centre in each HDS frame table entry equal the original BAM frame's; HD canvas = (w+2)*(h+2) x 4",
        },
        "frames_decoded": 480,
        "silhouette": {k: _agg(k) for k in silhouette},
        "colour": {
            "raw_hds_vs_source_palette_rgb_on_body": raw_stats,
            "raw_hds_signed_channel_mean": [round(float(x) / max(1, raw_n), 3) for x in raw_signed],
            "raw_hds_channel_mae": [round(float(x) / max(1, raw_n), 3) for x in raw_abs],
            "palette_quantisation_distance_rgb": pal_stats,
            "note": "raw: 4x4 block mean of HDS HD vs the source frame's palette colour; "
                    "palette: nearest of the BAM's own palette entries 2..255 for every opaque HD pixel",
        },
        "temporal": {"overall": overall_temporal, "per_sequence": per_seq_trans},
        "sequences": sequences,
        "i2c_test": {"route": "HDS x4 -> nearest palette index (per BAM palette) + source shadow index 1 -> I2C1",
                     "layout": "pack_creatures.py I2C1 header/records; frame image = HDS padded canvas (w+2)*4 x (h+2)*4, centre (cx+1)*4,(cy+1)*4",
                     "resources": all_i2c},
    }
    (out_dir / "metrics.json").write_text(json.dumps(metrics, indent=1) + "\n")
    return metrics


# ------------------------------------------------------------------ review sheets

COLS = ["game 1x\n(nearest display)", "EPX/Scale2x x4\nbaseline", "PST:EE HDS x4\nraw DXT5, no shadow",
        "PST:EE HDS → I2C\npalette x4 + shadow"]


class FramePair:
    """Source + EPX baseline + HDS for one MCYC frame, on the common padded canvas."""

    def __init__(self, game, hds_dir: Path, baseline: Path, seq: str, d: int, k: int):
        base_res, ext_res = TEST_SEQUENCES[seq]
        res = base_res if d < 5 else ext_res
        self.res = res
        self.seq, self.d, self.k = seq, d, k
        bam = parse_bamc_or_bam(game.load(res + ".BAM").data)
        hds = Hds(Path(hds_dir) / f"{res}.HDS")
        pal_bgra = np.frombuffer(bam.palette, np.uint8).reshape(256, 4)
        self.pal = pal_bgra[:, [2, 1, 0]].copy()
        cyc = bam.cycles[d]
        e = bam.frame_lut[cyc.start + k]
        he = hds.cycle_frames(d)[k]
        f = bam.frames[e]
        self.w, self.h = f.width, f.height
        self.cx, self.cy = f.center_x, f.center_y
        self.margin = hds.margin
        self.fw, self.fh = self.w + 2 * self.margin, self.h + 2 * self.margin
        self.idx = np.frombuffer(bam.indices[e], np.uint8).reshape(self.h, self.w)
        self.hd, self.low = hds.decode(he)
        tree = palette_tree(self.pal)
        q = quantise_hd(self.hd, tree)
        self.q = add_source_shadow(q, self.idx, self.margin)
        # source 1x RGBA on padded canvas
        src = np.zeros((self.fh, self.fw, 4), np.uint8)
        m = self.margin
        src[m:m + self.h, m:m + self.w] = idx_to_rgba(self.idx, self.pal)
        self.src1 = src
        # EPX baseline x4 indexed frame (from scratch baseline manifest/idx)
        man = json.loads((baseline / "bifs/ANMCYCL" / res / "manifest.json").read_text())
        cmeta = next(c for c in man["cycles"] if c["cycle"] == d)
        fmeta = cmeta["frames"][k]
        idx4 = np.fromfile(baseline / "bifs/ANMCYCL" / res / fmeta["idx"],
                           np.uint8).reshape(fmeta["height"] * SCALE, fmeta["width"] * SCALE)
        epx = np.zeros((self.fh * SCALE, self.fw * SCALE, 4), np.uint8)
        epx[m * SCALE:m * SCALE + idx4.shape[0], m * SCALE:m * SCALE + idx4.shape[1]] = \
            idx_to_rgba(idx4, self.pal)
        self.epx = epx
        self.hds_raw = self.hd
        self.hds_q = idx_to_rgba(self.q, self.pal)

    def crop_all(self, pad_1x: int = 2):
        """Crop source 1x + x4 canvases to the union opaque bbox + pad (1x padded coords)."""
        union = np.zeros((self.fh * SCALE, self.fw * SCALE), bool)
        for im in (self.epx, self.hds_raw, self.hds_q):
            union |= im[..., 3] > 8
        ys, xs = np.nonzero(union)
        y0 = max(0, int(ys.min()) // SCALE - pad_1x)
        y1 = min(self.fh, int(ys.max()) // SCALE + 1 + pad_1x)
        x0 = max(0, int(xs.min()) // SCALE - pad_1x)
        x1 = min(self.fw, int(xs.max()) // SCALE + 1 + pad_1x)
        src = self.src1[y0:y1, x0:x1]
        out4 = [im[y0 * SCALE:y1 * SCALE, x0 * SCALE:x1 * SCALE]
                for im in (self.epx, self.hds_raw, self.hds_q)]
        return src, out4, (x0, y0, x1, y1)


def _flat_rgb(rgba: np.ndarray, bg=BG) -> np.ndarray:
    return flatten(rgba, bg)


def _display_asset(rgba4: np.ndarray, zoom: float) -> np.ndarray:
    if zoom == 4.0:
        return rgba4
    return resample_area(rgba4, zoom)


def _disp_src(src1: np.ndarray, zoom: float) -> np.ndarray:
    return nearest_display(src1, zoom)


def build_sheets(game_dir: Path, hds_dir: Path, baseline: Path, out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    game = GameData(str(game_dir))
    sheets = []
    meta = {"generated_by": "iwd2r-hd-pack pipeline/pst_ee_forever.py",
            "creature": "MCYC cyclops",
            "columns": COLS,
            "background_rgb": list(BG),
            "palette_note": "HDS raw decoded from DXT5 RGBA; I2C column = nearest palette index "
                            "of the resource's own BAM palette + source shadow index 1 restored; "
                            "EPX/Scale2x x4 from ~/hd-exp/sprite-baseline.",
            "sheets": []}

    def row_cells(fp: FramePair, zoom: float, bg=None):
        src1, out4, _box = fp.crop_all(pad_1x=2)
        cells = []
        disp0 = nearest_display(src1, zoom)
        cells.append(_flat_rgb(disp0) if bg is None else _blend_on(disp0, bg))
        for im in out4:
            disp = im if zoom == 4.0 else resample_area(im, zoom)
            cells.append(_flat_rgb(disp) if bg is None else _blend_on(disp, bg))
        return cells

    # --- 4x sheets: walk dir0 and attack dir0, four representative frames
    picks = {"walk": [0, 8, 15, 23], "attack_1": [0, 7, 15, 23]}
    for seq, ks in picks.items():
        rows = []
        labels = []
        for k in ks:
            fp = FramePair(game, hds_dir, baseline, seq, 0, k)
            rows.append(row_cells(fp, 4.0))
            labels.append(f"{seq.replace('_', ' ')} dir0 f{k:02d}\n({fp.res} {fp.w}x{fp.h})")
        name = f"sheet_{seq}_dir0_4x.png"
        title = (f"MCYC cyclops — {seq.replace('_', ' ')} dir0 at 4x: game 1x | EPX/Scale2x x4 | "
                 "PST:EE Forever HDS x4 raw | HDS → I2C palette+shadow (grey 84 bg)")
        make_sheet(title, COLS, labels, rows, out_dir / name, "4x")
        sheets.append(name)
        print("sheet", name)

    # --- 1.5x all stored directions (walk f08, attack f07)
    for seq, k in (("walk", 8), ("attack_1", 7)):
        rows, labels = [], []
        for d in range(8):
            fp = FramePair(game, hds_dir, baseline, seq, d, k)
            rows.append(row_cells(fp, 1.5))
            labels.append(f"dir{d} ({fp.res})\nf{k:02d}")
        name = f"sheet_{seq}_all_dirs_1p5x.png"
        title = (f"MCYC cyclops — {seq.replace('_', ' ')} all 8 stored directions (base 5 + E 3) at 1.5x display")
        make_sheet(title, COLS, labels, rows, out_dir / name, "1.5x")
        sheets.append(name)
        print("sheet", name)

    # --- 8x detail crop: raw vs palette vs EPX (dir0 walk f00, attack f07)
    for seq, k, tag in (("walk", 0, "walk_f00"), ("attack_1", 7, "attack_f07")):
        fp = FramePair(game, hds_dir, baseline, seq, 0, k)
        src1, out4, _box = fp.crop_all(pad_1x=2)
        # pick head/upper-body crop in 4x pixels
        h4, w4 = out4[0].shape[:2]
        y0, y1 = 0, int(h4 * 0.55)
        x0, x1 = int(w4 * 0.20), int(w4 * 0.82)
        cells = []
        cells.append(_flat_rgb(np.repeat(np.repeat(
            nearest_display(src1, 4.0)[y0:y1, x0:x1], 2, axis=0), 2, axis=1)))
        for im in out4:
            c = im[y0:y1, x0:x1]
            c = np.repeat(np.repeat(c, 2, axis=0), 2, axis=1)  # 8x logical
            cells.append(_flat_rgb(c))
        name = f"detail_{tag}_8x.png"
        title = (f"MCYC cyclops — {seq.replace('_', ' ')} dir0 f{k:02d}, upper-body crop at 8x logical "
                 "(2x of x4 asset): source | EPX | HDS raw | HDS → I2C")
        make_sheet(title, COLS, [f"{seq} f{k:02d}"], [cells], out_dir / name, "8x")
        sheets.append(name)
        print("sheet", name)

    # --- motion contact grids: all 30 frames dir0, 3 blocks (game 1x, EPX x4 at 1x, HDS -> I2C at 1x)
    for seq in ("walk", "attack_1"):
        frames = [FramePair(game, hds_dir, baseline, seq, 0, k) for k in range(30)]
        block_imgs = []
        # tight common crop per frame so the cell size is stable; use union crop across frames
        # Use fixed padded canvas cropped to max common bbox + 2 px
        maxw = max(fp.fw for fp in frames); maxh = max(fp.fh for fp in frames)
        for mode in ("src1", "epx", "hds_q"):
            grid = []
            for fp in frames:
                im = getattr(fp, mode)
                if mode == "src1":
                    disp = im  # 1x native
                else:
                    disp = resample_area(im, 1.0)
                grid.append(_flat_rgb(disp))
            block_imgs.append(grid)
        name = f"frames_{seq}_dir0_all30.png"
        _contact_grid(block_imgs,
                      ["game 1x (source)", "EPX/Scale2x x4 shown at 1x",
                       "PST:EE HDS → I2C palette x4 shown at 1x"],
                      f"MCYC cyclops — {seq.replace('_', ' ')} dir0, all 30 frames (1x display, dir0 stored cycle)",
                      out_dir / name, cols=10)
        sheets.append(name)
        print("sheet", name)

    # --- over upscaled AR1000 tiles, if available
    tile_path = Path(os.path.expanduser("~/hd-exp/areas/ar1000/out4x/AR1000.png"))
    if tile_path.exists():
        try:
            tile = Image.open(tile_path).convert("RGB")
            # crop a 4x region; pick a spot with moderate detail
            tcrop = tile.crop((5600, 3600, 6800, 5000))
            tile_np = np.asarray(tcrop)
            rows, labels = [], []
            for seq, k in (("walk", 0), ("walk", 15), ("attack_1", 7), ("attack_1", 15)):
                fp = FramePair(game, hds_dir, baseline, seq, 0, k)
                src1, out4, _box = fp.crop_all(pad_1x=2)
                disps = [nearest_display(src1, 4.0)] + list(out4)
                cells = []
                for disp in disps:
                    # place on a tile crop of matching size (repeat the crop if needed)
                    hh, ww = disp.shape[:2]
                    bg = np.tile(tile_np, (hh // tile_np.shape[0] + 2, ww // tile_np.shape[1] + 2, 1))[:hh, :ww]
                    cells.append(_blend_on(disp, bg))
                rows.append(cells)
                labels.append(f"{seq.replace('_', ' ')} dir0 f{k:02d}")
            name = "sheet_over_tiles_ar1000_4x.png"
            make_sheet("MCYC cyclops over upscaled AR1000 tiles (4x): game 1x | EPX x4 | HDS raw | HDS → I2C",
                       ["game 1x\n(nearest x4)", "EPX/Scale2x x4\nbaseline", "PST:EE HDS x4\nraw", "PST:EE HDS → I2C\npalette x4 + shadow"],
                       labels, rows, out_dir / name, "4x")
            sheets.append(name)
            print("sheet", name)
        except Exception as exc:
            print("tile sheet skipped:", exc)

    meta["sheets"] = sheets
    (out_dir / "sheets.json").write_text(json.dumps(meta, indent=1) + "\n")
    return meta


def _blend_on(rgba: np.ndarray, bg_rgb: np.ndarray) -> np.ndarray:
    a = rgba[..., 3:4].astype(np.float32) / 255.0
    out = rgba[..., :3].astype(np.float32) * a + bg_rgb.astype(np.float32) * (1 - a)
    return np.clip(np.round(out), 0, 255).astype(np.uint8)


def _contact_grid(block_imgs: list[list[np.ndarray]], titles: list[str], title: str,
                  path: Path, cols: int = 10) -> None:
    """Simple labelled contact grid: blocks of frames, cols per row at 1x display."""
    from PIL import ImageDraw, ImageFont
    sys.path.insert(0, str(_HERE))
    from sprite_deterministic_upscale import font
    f_title = font(19, bold=True)
    f_head = font(13, bold=True)
    f_cell = font(10)
    pad = 8
    n = len(block_imgs[0])
    cw = max(im.shape[1] for blk in block_imgs for im in blk) + 4
    ch = max(im.shape[0] for blk in block_imgs for im in blk) + 4
    rows_per_block = (n + cols - 1) // cols
    W = max(int(ImageDraw.Draw(Image.new("RGB", (10, 10))).textlength(title, font=f_title)) + 20,
            pad + cols * cw + pad)
    block_h = 22 + rows_per_block * (ch + 16)
    H = 34 + len(block_imgs) * block_h + pad
    sheet = Image.new("RGB", (W, H), (24, 24, 24))
    dr = ImageDraw.Draw(sheet)
    dr.text((8, 7), title, fill=(255, 255, 255), font=f_title)
    y = 34
    for blk, btitle in zip(block_imgs, titles):
        dr.text((8, y + 2), btitle, fill=(235, 235, 235), font=f_head)
        y += 22
        for i, im in enumerate(blk):
            r, c = divmod(i, cols)
            x = pad + c * cw + (cw - 4 - im.shape[1]) // 2
            yy = y + r * (ch + 16) + (ch - 4 - im.shape[0]) // 2
            sheet.paste(Image.fromarray(im, "RGB"), (x, yy))
            dr.text((pad + c * cw + 2, y + r * (ch + 16) + ch - 12), f"f{i:02d}",
                    fill=(190, 190, 190), font=f_cell)
        y += rows_per_block * (ch + 16) + 4
    path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(path, optimize=True)


# ------------------------------------------------------------------ main

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--game", default=str(GAME))
    ap.add_argument("--hds-dir", default=str(SCRATCH / "hds"))
    ap.add_argument("--pst-tree", default=str(SCRATCH / "tree.json"))
    ap.add_argument("--baseline", default=str(BASELINE))
    ap.add_argument("--out", default=str(SCRATCH))
    ap.add_argument("--review-dir", default=str(REVIEW_DIR))
    ap.add_argument("--audit-only", action="store_true")
    ap.add_argument("--no-sheets", action="store_true")
    a = ap.parse_args(argv)
    out = Path(a.out).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    game_dir = Path(a.game).expanduser()
    hds_dir = Path(a.hds_dir).expanduser()
    baseline = Path(a.baseline).expanduser()

    au = audit(hds_dir, game_dir, Path(a.pst_tree).expanduser(), baseline)
    (out / "audit.json").write_text(json.dumps(au, indent=1) + "\n")
    print("audit: prefixes", au["prefix_totals"])
    for p, rec in au["prefixes"].items():
        if rec["missing_in_pst"] or rec["extra_in_pst"]:
            print(f"  {p}: common {rec['common_count']}, missing {len(rec['missing_in_pst'])}, extra {len(rec['extra_in_pst'])}")
    for r in au["mcyc_hds_vs_bam"]:
        print(f"  {r['resource']}: frames_order_eq={r.get('frames_order_equal')} cycles_eq={r.get('cycles_equal')} lookup_eq={r.get('lookup_equal')}")
    if a.audit_only:
        return 0

    metrics = analyse(game_dir, hds_dir, baseline, out)
    metrics["audit"] = au
    (out / "metrics.json").write_text(json.dumps(metrics, indent=1) + "\n")
    (out / "metrics_full.json").write_text(json.dumps(metrics, indent=1) + "\n")
    print("silhouette", metrics["silhouette"])
    print("colour", {k: v for k, v in metrics["colour"].items() if k != "note"})
    print("temporal overall", metrics["temporal"]["overall"])
    for res, inf in metrics["i2c_test"]["resources"].items():
        print("i2c", res, inf["file_bytes"], "baseline", inf["pack_creatures_baseline_bytes"], "issues", inf["issues"])
    if not a.no_sheets:
        meta = build_sheets(game_dir, hds_dir, baseline, Path(a.review_dir).expanduser())
        print("sheets", meta["sheets"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
