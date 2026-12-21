"""Palette-indexed finalisation for upscaled sprite masters (sprite pilot part 4).

Takes the x4 RGBA sequence masters (SeedVR2 sequence arm, s28b) and maps them
back to the creature's 8-bit indexed palette, then measures the quality cost of
indexing and checks that the runtime colour-range recolouring still works.

    python pipeline/sprite_palette.py \
        --masters ~/hd-exp/sprite-pilot/seqvsframe/masters \
        --frames  ~/hd-exp/sprite-pilot/seqvsframe/frames \
        --samples ~/hd-exp/sprite-pilot/samples \
        --out     ~/hd-exp/sprite-pilot/palette-indexed-metrics.json \
        --review-dir ~/hd-exp/sprite-pilot/palette-indexed/sheets

Inputs are scratch (game-derived images never enter git):
  * masters/<creature>/<action>/dir<d>/<mode>/frame_NNN.png  x4 RGBA masters
    (alpha is nearest-x4 source coverage; shadow pixels are opaque black).
  * frames/meta.json + frames/<creature>/<action>/dir<d>/   s28b composite
    metadata (canvas, layer draw order/positions, frame counts).
  * samples/<creature>/manifest.json + per-layer frame_NN.idx + palettes/*.pal
    (raw BGRA 1024-byte BAM palettes; the .idx maps are the source index truth).

Method
------
1. Rebuild the source composite index map at 1x for every frame (body then
   weapon at the shared anchor, exactly the engine draw order used by s28b).
   Its nearest-x4 expansion gives every x4 pixel the source index *block*:
     * human (false-colour palette): transparent 0, shadow 1, the seven
       12-entry runtime ranges (4..15 metal, 16..27 minor cloth, 28..39 main
       cloth, 40..51 skin, 52..63 leather, 64..75 armour, 76..87 hair), and
       the fixed entries {2,3} U 88..255.
     * beetle (fixed real-colour palette): transparent 0, shadow 1, and the
       colour entries 2..255.
2. Quantise each opaque non-shadow x4 pixel to the nearest palette entry
   *within its own block* (CIE Lab / dE76 KD-tree), so the set of pixels in
   every runtime range is identical to the source's. Transparent pixels stay
   index 0 and shadow pixels stay index 1. A second variant, `ordered`,
   applies 4x4 Bayer ordered dithering between the two nearest entries of the
   same block (projection onto their Lab segment) to test whether dithering
   buys back any quality. An `unconstrained` variant (global nearest over the
   whole non-transparent palette) is measured only to quantify what breaks:
   range membership leaks and recolouring hits the wrong regions.
3. Measure indexed-vs-RGB-master quality at x4 (per-channel MAE, RMSE, PSNR,
   luma SSIM over the opaque non-shadow sprite mask, CIEDE2000 dE00, unique
   colours, flat-pair/banding/harsh-edge counts) and at 1x after BOX
   downsample. Static-source flicker (source-identical consecutive pixels) is
   measured for RGB vs indexed vs dither.
4. Colour-range test (human only): emulate CVidPalette::SetRange
   (`p + 12*range + 4`, 12 entries replaced by a runtime ramp) with distinct
   synthetic target ramps, render the indexed frames, and verify the changed
   pixel mask equals the source range membership exactly with zero pixels
   changed outside the range. The beetle palette is fixed (no runtime ranges).

All outputs (metrics JSON, optional review sheets) go to scratch; the repo
gets code + text only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import gaussian_filter
from scipy.spatial import cKDTree
from skimage.color import deltaE_ciede2000, rgb2lab
from skimage.metrics import structural_similarity as ssim

HUMAN = "human_fighter_axe"
BEETLE = "beetle"
CREATURES = (HUMAN, BEETLE)
RANGE_NAMES = ("metal", "minor_cloth", "main_cloth", "skin", "leather", "armor", "hair")
ACTION_ORDER = (
    (HUMAN, "walk"),
    (HUMAN, "attack"),
    (BEETLE, "walk"),
    (BEETLE, "attack"),
)
# Replaced-range test ramps: 12 bright->dark entries in a hue far from the raw
# false-colour key ramp so every pixel in the range must change. These are
# test palettes, not extracted game colours.
TEST_RAMPS = {
    "metal": (255, 232, 120),       # gold
    "minor_cloth": (140, 220, 255), # sky blue
    "main_cloth": (255, 70, 70),    # crimson cloth
    "skin": (210, 255, 200),        # pale green (obviously not skin)
    "leather": (160, 110, 40),      # brown
    "armor": (60, 235, 60),         # green armour
    "hair": (200, 120, 255),        # violet
}
BAYER4 = (np.array([[0, 8, 2, 10],
                    [12, 4, 14, 6],
                    [3, 11, 1, 9],
                    [15, 7, 13, 5]], dtype=np.float32) + 0.5) / 16.0


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_palette(path: Path) -> np.ndarray:
    """Read a raw 1024-byte BGRA BAM palette -> (256,3) uint8 RGB."""
    raw = path.read_bytes()
    if len(raw) != 1024:
        raise ValueError(f"{path}: expected 1024 bytes, got {len(raw)}")
    bgra = np.frombuffer(raw, dtype=np.uint8).reshape(256, 4)
    return bgra[:, [2, 1, 0]].copy()


def composite_indices(samples: Path, creature: str, seq: dict, k: int) -> np.ndarray:
    """Rebuild the 1x composite palette-index canvas for frame k.

    Source .idx files are row-major uint8; every opaque source pixel has
    index != 0 and its PNG RGB is exactly palette[index]. Layers are drawn in
    metadata order (body, then weapon over it) at the engine anchor.
    """
    w, h = seq["canvas"]
    idx = np.zeros((h, w), dtype=np.uint8)
    layers = {L["resource"]: L for L in seq["layers"]}
    for fr in seq["frames"]:
        if fr["frame"] != k or fr.get("skipped"):
            continue
        L = layers[fr["layer"]]
        d = samples / creature / L["dir_path"]
        fw, fh = fr["size"]
        x0, y0 = fr["pos"]
        li = np.frombuffer((d / f"frame_{fr['frame']:02d}.idx").read_bytes(),
                           dtype=np.uint8).reshape(fh, fw)
        opaque = li != 0
        sub = idx[y0:y0 + fh, x0:x0 + fw]
        sub[opaque] = li[opaque]
    return idx


def source_idx4(idx: np.ndarray) -> np.ndarray:
    return np.repeat(np.repeat(idx, 4, axis=0), 4, axis=1)


def human_block_ids(idx: np.ndarray) -> np.ndarray:
    """Map palette indices to block ids: 0 transparent, 1 shadow, 2..8 ranges,
    9 fixed {2,3} U 88..255."""
    b = np.full(idx.shape, 9, dtype=np.uint8)
    b[idx == 0] = 0
    b[idx == 1] = 1
    m = (idx >= 4) & (idx <= 87)
    b[m] = (2 + (idx[m].astype(np.int16) - 4) // 12).astype(np.uint8)
    return b


def beetle_block_ids(idx: np.ndarray) -> np.ndarray:
    b = np.full(idx.shape, 2, dtype=np.uint8)
    b[idx == 0] = 0
    b[idx == 1] = 1
    return b


def block_ids(creature: str, idx: np.ndarray) -> np.ndarray:
    return human_block_ids(idx) if creature == HUMAN else beetle_block_ids(idx)


def block_entries(creature: str) -> dict[int, list[int]]:
    if creature == HUMAN:
        blocks = {0: [0], 1: [1]}
        for r in range(7):
            blocks[2 + r] = list(range(4 + 12 * r, 16 + 12 * r))
        blocks[9] = [2, 3] + list(range(88, 256))
        return blocks
    return {0: [0], 1: [1], 2: list(range(2, 256))}


class BlockQuantizer:
    """Build KD-trees in CIE Lab for each allowed block palette."""

    def __init__(self, creature: str, palette: np.ndarray):
        self.creature = creature
        self.palette = palette
        self.blocks = block_entries(creature)
        self.trees = {}
        for bid, entries in self.blocks.items():
            if bid in (0, 1):
                continue
            ent = np.asarray(entries, dtype=np.uint8)
            col = palette[ent].astype(np.float32) / 255.0
            pc = rgb2lab(col[None, :, :])[0].astype(np.float32)
            self.trees[bid] = (ent, pc, cKDTree(pc))

    def quantize(self, idx4: np.ndarray, alpha4: np.ndarray, rgb4: np.ndarray,
                 method: str = "nearest") -> np.ndarray:
        """Return uint8 x4 index map for `nearest` or `ordered` dither."""
        bm = block_ids(self.creature, idx4)
        out = np.zeros(idx4.shape, dtype=np.uint8)
        H, W = idx4.shape
        lab = rgb2lab(rgb4.astype(np.float32) / 255.0)
        if method == "ordered":
            thr = BAYER4[np.arange(H)[:, None] % 4, np.arange(W)[None, :] % 4]
        for bid, (ent, pc, tree) in self.trees.items():
            m = (alpha4 > 127) & (bm == bid)
            if not m.any():
                continue
            px = lab[m]
            if method == "nearest":
                _, ii = tree.query(px, k=1)
                out[m] = ent[ii]
            elif method == "ordered":
                _, ii = tree.query(px, k=2)
                i1, i2 = ii[:, 0], ii[:, 1]
                p1 = pc[i1].astype(np.float32)
                p2 = pc[i2].astype(np.float32)
                c = px.astype(np.float32)
                diff = p2 - p1
                denom = np.maximum((diff * diff).sum(-1), 1e-9)
                t = np.clip(((c - p1) * diff).sum(-1) / denom, 0.0, 1.0)
                pick2 = t > thr[m]
                out[m] = np.where(pick2, ent[i2], ent[i1])
            else:
                raise ValueError(method)
        return out


class GlobalQuantizer:
    """Unconstrained nearest over all non-transparent, non-shadow entries."""

    def __init__(self, palette: np.ndarray):
        self.palette = palette
        ent = np.arange(2, 256, dtype=np.uint8)
        col = palette[ent].astype(np.float32) / 255.0
        pc = rgb2lab(col[None, :, :])[0].astype(np.float32)
        self.ent = ent
        self.tree = cKDTree(pc)

    def quantize(self, idx4: np.ndarray, alpha4: np.ndarray, rgb4: np.ndarray) -> np.ndarray:
        bm = idx4 == 1
        out = np.zeros(idx4.shape, dtype=np.uint8)
        m = (alpha4 > 127) & (~bm)
        lab = rgb2lab(rgb4[m].astype(np.float32) / 255.0)
        _, ii = self.tree.query(lab, k=1)
        out[m] = self.ent[ii]
        return out


def synthetic_ramp(r: int) -> np.ndarray:
    """12-step synthetic runtime ramp for range r, bright at offset 0."""
    name = RANGE_NAMES[r]
    base = np.array(TEST_RAMPS[name], dtype=np.float32)
    # Mix the test hue with a bright white end and a dark end so all 12
    # positions are distinct and far from the raw false-colour key ramp.
    ramp = np.zeros((12, 3), dtype=np.uint8)
    for i in range(12):
        f = i / 11.0
        dark = base * 0.15
        light = base * 0.70 + 255.0 * 0.30
        ramp[i] = np.clip(np.round(dark * (1 - f) + light * f), 0, 255).astype(np.uint8)
    return ramp


def runtime_replaced_palette(key_palette: np.ndarray, ranges=range(7)) -> np.ndarray:
    """Emulate CVidPalette::SetRange(r, value, masterBitmap): 12 entries at
    4 + 12*r..15 + 12*r are overwritten by the runtime ramp."""
    p = key_palette.copy()
    for r in ranges:
        p[4 + 12 * r:16 + 12 * r] = synthetic_ramp(r)
    return p


def luma(rgb: np.ndarray) -> np.ndarray:
    return rgb[..., 0] * 0.299 + rgb[..., 1] * 0.587 + rgb[..., 2] * 0.114


def mask_ssim_luma(master: np.ndarray, rec: np.ndarray, mask: np.ndarray) -> float:
    if not mask.any():
        return float("nan")
    ys, xs = np.where(mask)
    y0 = max(0, ys.min() - 4)
    y1 = min(mask.shape[0], ys.max() + 5)
    x0 = max(0, xs.min() - 4)
    x1 = min(mask.shape[1], xs.max() + 5)
    a = luma(master[y0:y1, x0:x1].astype(np.float32))
    b = luma(rec[y0:y1, x0:x1].astype(np.float32))
    m = mask[y0:y1, x0:x1]
    win = 7 if min(a.shape) >= 7 else 3
    _, smap = ssim(a, b, data_range=255.0, win_size=win, full=True)
    if smap.ndim == 2:
        return float(smap[m].mean())
    return float(smap.mean())


def banding_edges(rec: np.ndarray, master: np.ndarray, mask: np.ndarray) -> dict:
    """Flat-pair banding and harsh-edge statistics on right/down neighbour pairs
    with both endpoints in the opaque non-shadow mask."""
    flat_m = flat_i = grad_band = harsh_m = harsh_i = harsh_new = 0
    pairs = 0
    adj_i = 0.0
    adj_m = 0.0
    for axis in (0, 1):
        if axis == 0:
            sel = mask[:-1] & mask[1:]
            a_r, b_r = rec[:-1][sel], rec[1:][sel]
            a_m, b_m = master[:-1][sel], master[1:][sel]
        else:
            sel = mask[:, :-1] & mask[:, 1:]
            a_r, b_r = rec[:, :-1][sel], rec[:, 1:][sel]
            a_m, b_m = master[:, :-1][sel], master[:, 1:][sel]
        if len(a_r) == 0:
            continue
        d_r = np.abs(a_r.astype(np.int16) - b_r.astype(np.int16)).max(-1)
        d_m = np.abs(a_m.astype(np.int16) - b_m.astype(np.int16)).max(-1)
        pairs += len(d_r)
        flat_m += int((d_m == 0).sum())
        flat_i += int((d_r == 0).sum())
        grad_band += int(((d_m >= 2) & (d_r == 0)).sum())
        harsh_m += int((d_m > 48).sum())
        harsh_i += int((d_r > 48).sum())
        harsh_new += int(((d_m <= 16) & (d_r > 48)).sum())
        adj_m += float(d_m.sum())
        adj_i += float(d_r.sum())
    if pairs == 0:
        return {}
    return {
        "pairs": pairs,
        "flat_pct_master": 100.0 * flat_m / pairs,
        "flat_pct_indexed": 100.0 * flat_i / pairs,
        "banding_flat_pct": 100.0 * grad_band / pairs,
        "harsh_edge_pct_master": 100.0 * harsh_m / pairs,
        "harsh_edge_pct_indexed": 100.0 * harsh_i / pairs,
        "harsh_edges_new_pct": 100.0 * harsh_new / pairs,
        "adjacent_grad_mean_master": adj_m / pairs,
        "adjacent_grad_mean_indexed": adj_i / pairs,
    }


def box_1x(a: np.ndarray) -> np.ndarray:
    """4x4 BOX mean of an x4 RGB array (float32)."""
    H, W = a.shape[:2]
    return a.reshape(H // 4, 4, W // 4, 4, 3).mean(axis=(1, 3))


def frame_metrics(master_rgba: np.ndarray, idx4: np.ndarray, q: np.ndarray,
                  palette: np.ndarray, primary_mask: np.ndarray) -> dict:
    """Metrics for one frame; primary_mask = alpha>127 & not source-shadow."""
    master = master_rgba[..., :3]
    rec = palette[q]
    m = primary_mask
    diff = rec.astype(np.float32) - master.astype(np.float32)
    adiff = np.abs(diff)
    out = {
        "px_x4": int(m.sum()),
        "mae_rgb": adiff[m].mean(axis=0).tolist(),
        "mae": float(adiff[m].mean()),
        "rmse": float(np.sqrt((diff[m] ** 2).mean())),
        "psnr_db": float(10.0 * np.log10(255.0 ** 2 / max(float((diff[m] ** 2).mean()), 1e-12))),
    }
    out["mae_pct"] = out["mae"] / 255.0 * 100.0
    lab_m = rgb2lab(master[m][None, :, :].astype(np.float32) / 255.0)[0]
    lab_q = rgb2lab(rec[m][None, :, :].astype(np.float32) / 255.0)[0]
    d00 = deltaE_ciede2000(lab_m, lab_q)
    d76 = np.sqrt(((lab_m - lab_q) ** 2).sum(-1))
    out["de00"] = d00
    out["de76_mean"] = float(d76.mean())
    out["ssim_luma"] = mask_ssim_luma(master, rec, m)
    # 1x BOX delivery-scale comparison
    m1 = master.astype(np.float32)
    r1 = rec.astype(np.float32)
    primary1 = primary_mask[::4, ::4]
    bm = box_1x(m1)[primary1]
    bq = box_1x(r1)[primary1]
    out["mae_1x"] = float(np.abs(bm - bq).mean())
    out["mae_1x_pct"] = out["mae_1x"] / 255.0 * 100.0
    d00_1x = deltaE_ciede2000(
        rgb2lab(bm[None, :, :] / 255.0)[0],
        rgb2lab(bq[None, :, :] / 255.0)[0])
    out["de00_1x"] = d00_1x
    out["unique_colours_master"] = int(np.unique(master[m], axis=0).shape[0])
    out["unique_colours_indexed"] = int(np.unique(rec[m], axis=0).shape[0])
    out["unique_indices"] = int(np.unique(q[m]).size)
    out["banding"] = banding_edges(rec, master, m)
    return out


def aggregate_frames(frames: list[dict], n_frames: int, static_flicker: dict | None = None) -> dict:
    """Average per-frame metrics into a sequence/action summary."""
    if not frames:
        return {}
    px = sum(f["px_x4"] for f in frames)
    w_mae = sum(f["mae"] * f["px_x4"] for f in frames) / px
    w_rgb = np.zeros(3)
    for f in frames:
        w_rgb += np.array(f["mae_rgb"]) * f["px_x4"]
    w_rgb /= px
    w_rmse = np.sqrt(sum((f["rmse"] ** 2) * f["px_x4"] for f in frames) / px)
    w_mse = sum(((f["rmse"] ** 2) * f["px_x4"]) for f in frames) / px
    psnr = float(10.0 * np.log10(255.0 ** 2 / max(w_mse, 1e-12)))
    d00 = np.concatenate([f["de00"] for f in frames])
    d00_1x = np.concatenate([f["de00_1x"] for f in frames])
    out = {
        "frames": n_frames,
        "px_x4": int(px),
        "mae": float(w_mae),
        "mae_pct": float(w_mae / 255.0 * 100.0),
        "mae_rgb": w_rgb.tolist(),
        "rmse": float(w_rmse),
        "psnr_db": psnr,
        "de00_mean": float(d00.mean()),
        "de00_median": float(np.median(d00)),
        "de00_p95": float(np.percentile(d00, 95)),
        "de00_p99": float(np.percentile(d00, 99)),
        "de00_max": float(d00.max()),
        "de76_mean": float(np.mean([f["de76_mean"] for f in frames])),
        "ssim_luma": float(np.mean([f["ssim_luma"] for f in frames])),
        "mae_1x": float(np.mean([f["mae_1x"] for f in frames])),
        "mae_1x_pct": float(np.mean([f["mae_1x_pct"] for f in frames])),
        "de00_1x_mean": float(d00_1x.mean()),
        "de00_1x_p95": float(np.percentile(d00_1x, 95)),
        "unique_colours_master": float(np.mean([f["unique_colours_master"] for f in frames])),
        "unique_colours_indexed": float(np.mean([f["unique_colours_indexed"] for f in frames])),
        "unique_indices": float(np.mean([f["unique_indices"] for f in frames])),
    }
    # banding: pixel-pair weighted over frames
    total_pairs = sum(f["banding"]["pairs"] for f in frames)
    for key in ("flat_pct_master", "flat_pct_indexed", "banding_flat_pct",
                "harsh_edge_pct_master", "harsh_edge_pct_indexed",
                "harsh_edges_new_pct", "adjacent_grad_mean_master",
                "adjacent_grad_mean_indexed"):
        vals = [f["banding"][key] for f in frames if f["banding"]]
        if (key.startswith("flat") or key.startswith("banding") or
                key.startswith("harsh") or key.startswith("adjacent_grad")):
            # pixel-pair weighted
            num = sum(f["banding"][key] * f["banding"]["pairs"] for f in frames if f["banding"])
            out[key] = float(num / total_pairs) if total_pairs else None
        else:
            out[key] = float(np.mean(vals)) if vals else None
    if static_flicker:
        out["static_flicker"] = static_flicker
    return out


def mean_records(records: list[dict]) -> dict:
    """Mean of per-direction summary records for an action/overall row."""
    if not records:
        return {}
    keys = [k for k in records[0] if isinstance(records[0][k], (int, float))]
    out = {k: float(np.mean([r[k] for r in records])) for k in keys}
    for k, v in records[0].items():
        if isinstance(v, list) and v and all(isinstance(x, (int, float)) for x in v):
            out[k] = np.mean([r[k] for r in records], axis=0).tolist()
    out["directions"] = len(records)
    return out


def analyse_variant(meta: dict, masters: Path, samples: Path, frames_root: Path,
                    mode: str, variant: str) -> dict:
    """Run one quantisation variant across all sequences and return metrics."""
    seq_records = {}
    # per creature palette / quantizer caches
    palettes = {}
    quantizers = {}
    globals_ = {}
    palette_info = {}
    structural = {
        "frames_checked": 0,
        "master_alpha_nearest_source_mismatch_frames": 0,
        "block_violations": 0,
        "transparent_violations": 0,
        "shadow_violations": 0,
        "source_px_x4": 0,
        "master_black_primary_px": 0,
    }
    for creature, action in ACTION_ORDER:
        keys = sorted(
            [k for k, e in meta["sequences"].items()
             if e["creature"] == creature and e["action"] == action],
            key=lambda k: meta["sequences"][k]["dir"])
        for key in keys:
            seq = meta["sequences"][key]
            # palette: human layers share CDMB1G11 palette; beetle uses the
            # sequence's own resource palette (MBETWK walk / MBETA1 attack).
            res = seq["layers"][0]["resource"]
            if creature == HUMAN:
                pal_res = "CDMB1G11"
            else:
                pal_res = res
            if (creature, pal_res) not in palettes:
                pp = samples / creature / "palettes" / f"{pal_res}.pal"
                p = load_palette(pp)
                palettes[(creature, pal_res)] = p
                quantizers[(creature, pal_res)] = BlockQuantizer(creature, p)
                globals_[(creature, pal_res)] = GlobalQuantizer(p)
                palette_info[f"{creature}/{pal_res}"] = {
                    "path": str(pp),
                    "sha256": sha256_file(pp),
                    "unique_rgb": int(np.unique(p, axis=0).shape[0]),
                }
            palette = palettes[(creature, pal_res)]
            bq = quantizers[(creature, pal_res)]
            gq = globals_[(creature, pal_res)]
            n = seq["frame_count"]
            dir_key = key
            frame_results = []
            prev = None
            pair_flicker = []
            static_px_total = 0
            for k in range(n):
                src_idx = composite_indices(samples, creature, seq, k)
                src_idx4 = source_idx4(src_idx)
                bm = block_ids(creature, src_idx4)
                master = np.asarray(
                    Image.open(masters / dir_key / mode / f"frame_{k:03d}.png")
                    .convert("RGBA"))
                alpha4 = master[..., 3]
                master_opaque = alpha4 > 127
                src_opaque = src_idx4 != 0
                if not np.array_equal(master_opaque, src_opaque):
                    structural["master_alpha_nearest_source_mismatch_frames"] += 1
                primary = master_opaque & (bm != 1)
                q = bq.quantize(src_idx4, alpha4, master[..., :3], method=variant)
                q = q.copy()
                q[~master_opaque] = 0
                q[master_opaque & (bm == 1)] = 1
                # structural checks
                qb = block_ids(creature, q)
                structural["frames_checked"] += 1
                structural["source_px_x4"] += int(primary.sum())
                structural["block_violations"] += int((qb != bm).sum())
                structural["transparent_violations"] += int((master_opaque & (q == 0)).sum())
                structural["shadow_violations"] += int(((~master_opaque) & (q != 0)).sum())
                # recolourable block membership exactness (human) - checked
                # separately in recolour_test(); record stale-master black px
                structural["master_black_primary_px"] += int(
                    (primary & (master[..., :3].max(-1) == 0)).sum())
                fm = frame_metrics(master, src_idx4, q, palette, primary)
                frame_results.append(fm)
                # static-source flicker: source pixel opaque non-shadow and
                # identical (RGB) in consecutive frames
                src_rgb = palette[src_idx]
                if prev is not None:
                    p_idx, p_rgb, p_master, p_rec = prev
                    static1 = ((src_idx > 1) & (p_idx > 1) &
                               np.all(src_rgb == p_rgb, axis=-1))
                    static4 = np.repeat(np.repeat(static1, 4, axis=0), 4, axis=1)
                    if static4.any():
                        dm = np.abs(master[..., :3].astype(np.float32) -
                                    p_master[..., :3].astype(np.float32))
                        dr = np.abs(palette[q].astype(np.float32) -
                                    p_rec.astype(np.float32))
                        pair_flicker.append({
                            "px_x4": int(static4.sum()),
                            "rgb_pct": float(dm[static4].mean() / 255.0 * 100.0),
                            "indexed_pct": float(dr[static4].mean() / 255.0 * 100.0),
                        })
                        static_px_total += int(static4.sum())
                prev = (src_idx, src_rgb, master, palette[q])
            # temporal summary
            if pair_flicker:
                # unweighted mean over consecutive frame pairs, matching the
                # s28b seqvsframe static_source_flicker_pct definition
                static_summary = {
                    "pairs": len(pair_flicker),
                    "static_px_x4": static_px_total,
                    "rgb_master_pct": float(np.mean([p["rgb_pct"] for p in pair_flicker])),
                    "indexed_pct": float(np.mean([p["indexed_pct"] for p in pair_flicker])),
                    "rgb_master_max_pair_pct": float(max(p["rgb_pct"] for p in pair_flicker)),
                    "indexed_max_pair_pct": float(max(p["indexed_pct"] for p in pair_flicker)),
                }
            else:
                static_summary = None
            seq_records[key] = aggregate_frames(frame_results, n, static_summary)
            seq_records[key]["creature"] = creature
            seq_records[key]["action"] = action
            seq_records[key]["dir"] = seq["dir"]
            seq_records[key]["compass"] = seq.get("compass")
            seq_records[key]["palette_resource"] = pal_res
    # action / overall aggregates (mean of direction records)
    action_records = {}
    for creature, action in ACTION_ORDER:
        recs = [r for k, r in seq_records.items()
                if r["creature"] == creature and r["action"] == action]
        if recs:
            action_records[f"{creature}/{action}"] = mean_records(recs)
            # aggregate static flicker separately
            fl = [r["static_flicker"] for r in recs if r.get("static_flicker")]
            if fl:
                action_records[f"{creature}/{action}"]["static_flicker"] = {
                    "rgb_master_pct": float(np.mean([x["rgb_master_pct"] for x in fl])),
                    "indexed_pct": float(np.mean([x["indexed_pct"] for x in fl])),
                    "rgb_master_max_pair_pct": float(max(x["rgb_master_max_pair_pct"] for x in fl)),
                    "indexed_max_pair_pct": float(max(x["indexed_max_pair_pct"] for x in fl)),
                }
    overall = mean_records([r for r in seq_records.values()])
    fl = [r["static_flicker"] for r in seq_records.values() if r.get("static_flicker")]
    if fl:
        overall["static_flicker"] = {
            "rgb_master_pct": float(np.mean([x["rgb_master_pct"] for x in fl])),
            "indexed_pct": float(np.mean([x["indexed_pct"] for x in fl])),
        }
    return {
        "variant": variant,
        "palettes": palette_info,
        "structural": structural,
        "by_sequence": seq_records,
        "by_action": action_records,
        "overall": overall,
    }


def analyse_unconstrained(meta: dict, masters: Path, samples: Path, frames_root: Path,
                          mode: str) -> dict:
    """Global-nearest quantisation (no block constraint) to quantify what
    breaks: quality improves, but range membership leaks."""
    palettes = {}
    trees = {}
    seq_records = {}
    leak_by_action = {}
    for creature, action in ACTION_ORDER:
        keys = sorted([k for k, e in meta["sequences"].items()
                       if e["creature"] == creature and e["action"] == action],
                      key=lambda k: meta["sequences"][k]["dir"])
        leak_acc = {
            "px": 0, "block_mismatch": 0, "range_in": 0, "range_out": 0,
            "nonrange_into_range": 0, "range_in_any": 0,
            "per_block": {b: {"src_in": 0, "mapped_out": 0, "src_out": 0, "mapped_in": 0}
                          for b in range(2, 10)},
        }
        for key in keys:
            seq = meta["sequences"][key]
            res = "CDMB1G11" if creature == HUMAN else seq["layers"][0]["resource"]
            if (creature, res) not in palettes:
                pp = samples / creature / "palettes" / f"{res}.pal"
                p = load_palette(pp)
                palettes[(creature, res)] = p
                trees[(creature, res)] = GlobalQuantizer(p)
            p = palettes[(creature, res)]
            gq = trees[(creature, res)]
            frames = []
            for k in range(seq["frame_count"]):
                src_idx = composite_indices(samples, creature, seq, k)
                src_idx4 = source_idx4(src_idx)
                bm = block_ids(creature, src_idx4)
                master = np.asarray(
                    Image.open(masters / key / mode / f"frame_{k:03d}.png").convert("RGBA"))
                alpha4 = master[..., 3]
                master_opaque = alpha4 > 127
                primary = master_opaque & (bm != 1)
                q = gq.quantize(src_idx4, alpha4, master[..., :3]).copy()
                q[~master_opaque] = 0
                q[master_opaque & (bm == 1)] = 1
                frames.append(frame_metrics(master, src_idx4, q, p, primary))
                if creature == HUMAN:
                    qb = block_ids(creature, q)
                    sel = primary
                    leak_acc["px"] += int(sel.sum())
                    leak_acc["block_mismatch"] += int((qb[sel] != bm[sel]).sum())
                    src_range = (bm >= 2) & (bm <= 8)
                    q_range = (qb >= 2) & (qb <= 8)
                    leak_acc["range_in_any"] += int((sel & src_range).sum())
                    leak_acc["range_out"] += int((sel & src_range & ~q_range).sum())
                    leak_acc["nonrange_into_range"] += int((sel & ~src_range & q_range).sum())
                    for b in range(2, 10):
                        sin = sel & (bm == b)
                        sout = sel & (bm != b)
                        leak_acc["per_block"][b]["src_in"] += int(sin.sum())
                        leak_acc["per_block"][b]["mapped_out"] += int((sin & (qb != b)).sum())
                        leak_acc["per_block"][b]["src_out"] += int(sout.sum())
                        leak_acc["per_block"][b]["mapped_in"] += int((sout & (qb == b)).sum())
            seq_records[key] = aggregate_frames(frames, seq["frame_count"])
            seq_records[key]["creature"] = creature
            seq_records[key]["action"] = action
            seq_records[key]["dir"] = seq["dir"]
        if creature == HUMAN:
            leak_by_action[f"{creature}/{action}"] = leak_acc
    action_records = {}
    for creature, action in ACTION_ORDER:
        recs = [r for k, r in seq_records.items()
                if r["creature"] == creature and r["action"] == action]
        if recs:
            action_records[f"{creature}/{action}"] = mean_records(recs)
    return {
        "variant": "unconstrained",
        "by_sequence": seq_records,
        "by_action": action_records,
        "overall": mean_records(list(seq_records.values())),
        "human_range_leakage": leak_by_action,
    }


def recolour_test(meta: dict, masters: Path, samples: Path, mode: str,
                  variant: str) -> dict:
    """Apply CVidPalette::SetRange semantics and verify expected-region masks."""
    result = {"variant": variant,
              "human": {"ranges": {r: {"name": RANGE_NAMES[r]} for r in range(7)},
                        "membership_violations": 0, "changed_outside_range_px": 0,
                        "missed_in_range_px": 0, "frames_tested": 0}}
    key_pal = load_palette(samples / HUMAN / "palettes" / "CDMB1G11.pal")
    # sanity: every test ramp entry differs from the key palette entry
    for r in range(7):
        key_seg = key_pal[4 + 12 * r:16 + 12 * r]
        new_seg = synthetic_ramp(r)
        if np.any(np.all(key_seg == new_seg, axis=1)):
            raise RuntimeError(f"test ramp {RANGE_NAMES[r]} collides with key palette")
    bq = BlockQuantizer(HUMAN, key_pal)
    for key, seq in sorted(meta["sequences"].items()):
        if seq["creature"] != HUMAN:
            continue
        action = seq["action"]
        for k in range(seq["frame_count"]):
            src_idx = composite_indices(samples, HUMAN, seq, k)
            src_idx4 = source_idx4(src_idx)
            bm = block_ids(HUMAN, src_idx4)
            master = np.asarray(
                Image.open(masters / key / mode / f"frame_{k:03d}.png").convert("RGBA"))
            alpha4 = master[..., 3]
            opaque = alpha4 > 127
            q = bq.quantize(src_idx4, alpha4, master[..., :3], method=variant)
            q[~opaque] = 0
            q[opaque & (bm == 1)] = 1
            qb = block_ids(HUMAN, q)
            result["human"]["frames_tested"] += 1
            result["human"]["membership_violations"] += int((qb != bm).sum())
            key_rgb = key_pal[q]
            for r in range(7):
                # emulate SetRange(r) alone: overwrite only this 12-entry range
                pal_r = key_pal.copy()
                pal_r[4 + 12 * r:16 + 12 * r] = synthetic_ramp(r)
                run_rgb = pal_r[q]
                changed = opaque & np.any(run_rgb != key_rgb, axis=-1)
                exp = opaque & (bm == 2 + r)
                changed_out = int((changed & ~exp).sum())
                missed = int((exp & ~changed).sum())
                # structural: quantized indices in range r exactly where source
                # composite index is in range r (opaque only)
                in_q = opaque & (qb == 2 + r)
                if not np.array_equal(in_q, exp):
                    result["human"]["membership_violations"] += int(
                        np.logical_xor(in_q, exp).sum())
                result["human"]["changed_outside_range_px"] += changed_out
                result["human"]["missed_in_range_px"] += missed
                rr = result["human"]["ranges"][r]
                rr["frames_test_mask_match"] = rr.get("frames_test_mask_match", 0) + int(
                    changed_out == 0 and missed == 0)
                rr[f"px_x4_{action}"] = rr.get(f"px_x4_{action}", 0) + int(exp.sum())
                rr[f"px_1x_{action}"] = rr.get(f"px_1x_{action}", 0) + int(
                    ((src_idx >= 4 + 12 * r) & (src_idx <= 15 + 12 * r)).sum())
    # finish per-range mask match flags (frames per action)
    for r in range(7):
        rr = result["human"]["ranges"][r]
        rr["all_frames_mask_match"] = (
            rr.get("frames_test_mask_match", 0) == result["human"]["frames_tested"])
    result["human"]["all_expected_regions_changed"] = (
        result["human"]["changed_outside_range_px"] == 0 and
        result["human"]["missed_in_range_px"] == 0 and
        result["human"]["membership_violations"] == 0)
    result["beetle"] = (
        "not applicable: fixed real-colour palette, m_falseColor=FALSE; "
        "CGameAnimationTypeMonsterIcewind never calls SetRange for it")
    return result


def write_review_sheets(meta: dict, masters: Path, samples: Path, mode: str,
                        out_dir: Path) -> list[str]:
    """Scratch-only visual check: one mid frame per action/dir0, columns
    source x4 | RGB master | indexed nearest | indexed ordered | ranged runtime."""
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    pal_cache = {}
    known_pal = {}
    for key, seq in sorted(meta["sequences"].items()):
        if seq["dir"] != 0:
            continue
        creature = seq["creature"]
        action = seq["action"]
        res = "CDMB1G11" if creature == HUMAN else seq["layers"][0]["resource"]
        if (creature, res) not in pal_cache:
            pal_cache[(creature, res)] = load_palette(
                samples / creature / "palettes" / f"{res}.pal")
            if creature == HUMAN:
                pal_cache[(creature, "runtime")] = runtime_replaced_palette(
                    pal_cache[(creature, res)])
        p = pal_cache[(creature, res)]
        k = seq["frame_count"] // 2
        src_idx = composite_indices(samples, creature, seq, k)
        src_idx4 = source_idx4(src_idx)
        bm = block_ids(creature, src_idx4)
        master = np.asarray(
            Image.open(masters / key / mode / f"frame_{k:03d}.png").convert("RGBA"))
        alpha4 = master[..., 3]
        opaque = alpha4 > 127
        bq = BlockQuantizer(creature, p)
        qn = bq.quantize(src_idx4, alpha4, master[..., :3], method="nearest")
        qd = bq.quantize(src_idx4, alpha4, master[..., :3], method="ordered")
        for q in (qn, qd):
            q[~opaque] = 0
            q[opaque & (bm == 1)] = 1
        cols = []
        # source nearest x4 RGB
        src_rgb = np.zeros((master.shape[0], master.shape[1], 3), dtype=np.uint8)
        src_rgb[opaque] = p[src_idx4][opaque]
        cols.append(("source x4", src_rgb))
        cols.append((f"RGB master ({mode})", master[..., :3]))
        cols.append(("indexed nearest", p[qn]))
        cols.append(("indexed ordered dither", p[qd]))
        if creature == HUMAN:
            cols.append(("recoloured ranges (test ramps)",
                         pal_cache[(creature, "runtime")][qd]))
        # compose on dark grey background, 2px separators
        H, W = master.shape[:2]
        gap = 6
        Wt = sum(W for _ in cols) + gap * (len(cols) - 1)
        canvas = np.full((H + 18, Wt, 3), 40, dtype=np.uint8)
        x = 0
        for label, rgb in cols:
            a = opaque if label != "RGB master" else (master[..., 3] > 127)
            tile = np.full((H, W, 3), 40, dtype=np.uint8)
            tile[a] = rgb[a]
            canvas[18:, x:x + W] = tile
            x += W + gap
        img = Image.fromarray(canvas, "RGB")
        draw = ImageDraw.Draw(img)
        x = 0
        for label, _ in cols:
            draw.text((x + 2, 2), label, fill=(255, 255, 255))
            x += W + gap
        outp = out_dir / f"{creature}_{action}_dir0_frame{k:02d}.png"
        img.save(outp)
        paths.append(str(outp))
    return paths


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--masters", default="~/hd-exp/sprite-pilot/seqvsframe/masters")
    ap.add_argument("--frames", default="~/hd-exp/sprite-pilot/seqvsframe/frames")
    ap.add_argument("--samples", default="~/hd-exp/sprite-pilot/samples")
    ap.add_argument("--mode", default="sequence", choices=["sequence", "frame"])
    ap.add_argument("--out", default="~/hd-exp/sprite-pilot/palette-indexed-metrics.json")
    ap.add_argument("--review-dir", default=None,
                    help="optional scratch directory for derived review sheets "
                         "(never inside pipeline/)")
    args = ap.parse_args()
    masters = Path(args.masters).expanduser()
    frames_root = Path(args.frames).expanduser()
    samples = Path(args.samples).expanduser()
    meta = json.loads((frames_root / "meta.json").read_text())
    variants = {}
    for variant in ("nearest", "ordered"):
        print(f"[sprite_palette] variant {variant} ...", flush=True)
        variants[variant] = analyse_variant(
            meta, masters, samples, frames_root, args.mode, variant)
    print("[sprite_palette] variant unconstrained ...", flush=True)
    variants["unconstrained"] = analyse_unconstrained(
        meta, masters, samples, frames_root, args.mode)
    recolour = {}
    for variant in ("nearest", "ordered"):
        print(f"[sprite_palette] recolour test {variant} ...", flush=True)
        recolour[variant] = recolour_test(meta, masters, samples, args.mode, variant)
    review = []
    if args.review_dir:
        review = write_review_sheets(
            meta, masters, samples, args.mode, Path(args.review_dir).expanduser())
    out = {
        "schema": 1,
        "task": "sprite pilot part 4: palette-indexed finalisation + colour-range cost",
        "mode": args.mode,
        "inputs": {
            "masters": str(masters),
            "frames": str(frames_root),
            "samples": str(samples),
            "sequences": len(meta["sequences"]),
            "frames": sum(e["frame_count"] for e in meta["sequences"].values()),
        },
        "method": {
            "block_constraint": (
                "every x4 pixel is attributed to the source composite index block "
                "(nearest-x4 of the 1x composite .idx) and quantised only to palette "
                "entries of that block; CIE Lab dE76 nearest (KD-tree)"),
            "ordered_dither": (
                "4x4 Bayer threshold between the two nearest entries of the block's "
                "allowed palette, probability = projection of the pixel colour onto "
                "their Lab segment"),
            "primary_mask": "alpha>127 and source index != 1 (opaque, non-shadow)",
            "de00": "CIEDE2000 mean/median/p95/p99/max over primary-mask x4 pixels",
            "ssim": "luma SSIM 7x7 window, mask mean per frame",
            "static_flicker": (
                "consecutive frames, source-identical opaque non-shadow x4 pixels; "
                "mean absolute RGB change as % of full 8-bit range"),
            "action_aggregate": "mean of per-direction values",
        },
        "variants": variants,
        "recolour_test": recolour,
        "review_sheets_scratch": review,
    }
    outp = Path(args.out).expanduser()
    outp.parent.mkdir(parents=True, exist_ok=True)
    outp.write_text(json.dumps(out, indent=1))
    print(f"[sprite_palette] wrote {outp} ({outp.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
