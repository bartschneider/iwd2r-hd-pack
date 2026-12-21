"""Sprite pilot — downscaling style arm: make generated sprites read as pixel art.

PR #17 (pipeline/sprite_gen_head_flux3.py) generated one FLUX 3 whole-figure
painting per facing x pose and downscaled it to the x4 sprite cell with a plain
LANCZOS cover-fit, then quantised to the runtime `hmf_l` palette.  The owner
rejected that result: the downscale is painterly (soft gradients, anti-aliased
edges, thousands of colours reduced to ~40 runtime entries), not the chunky
pixel-step sprite art the rest of the game uses.  This arm is ONLY about the
downscaling algorithm: same 672x880 hi-res paintings, same x4 sprite cell /
placement, same semantic runtime-palette block contract, same SetRange
exactness, different downscale / quantise order.

Variants (all end at the same x4 cell, runtime `hmf_l`, semantic block map and
nearest-within-block CIE Lab quantiser, verified over all 96 frames):

  a  lanczos         LANCZOS cover-fit to x4 + semantic block quantise
                     (PR #17 baseline)
  b  area            foreground-aware area/BOX average to x4 + hard alpha
                     (>50 % coverage) + quantise
  c  pal_first_nn    quantise hi-res to runtime palette (semantic block map at
                     hi-res), NEAREST downscale to x4, re-quantise
  c2 pal_first_area  same but BOX/area downscale of the palette colours, then
                     re-quantise
  d  mode_pool       for each x4 pixel take the most common quantised runtime
                     palette colour of its hi-res block (flat clusters, hard
                     edges, no AA mush)
  d2 median_pool     median hi-res RGB per x4 pixel, then semantic quantise
  e  1x_lanczos      downscale to the 1x logical sprite cell (LANCZOS,
                     premultiplied alpha), quantise at 1x, NEAREST x4
  e2 1x_box          same with area/BOX to the 1x cell
  g  1x_mode         palette-first hi-res -> modal palette colour per 1x
                     logical pixel -> NEAREST x4
  g2 2x_lanczos      downscale to the 2x logical cell (half-logical 2x2 x4
                     blocks) with LANCZOS, quantise, NEAREST x2
  f  posterise4      PR #17 LANCZOS raw + quantise restricted to 4 ramp levels
                     per colour range (offsets 0, 3, 7, 11)
  f2 sharp_post4     hi-res unsharp (foreground-normalised Gaussian, sigma 4 hi
                     px, amount 1.0) -> LANCZOS x4 -> 4-level posterised
                     quantise

All variants keep the palette / SetRange contract exact (0 membership /
0 transparent / 0 shadow / 0 SetRange outside / 0 missed over all 96 frames).
Stats: unique colours per cell, flat / blurred-band / hard edge-step fractions
of neighbouring luminance steps, aligned uniform 4x4 / 2x2 block fraction,
MAE / CIEDE2000 vs the hi-res target (LANCZOS downscale reference), palette
quantisation error, placement clipping.  Review sheets compare every variant
next to the source sprite at x4 asset zoom, 1x and 1.5x delivery zoom, plus a
zoomed head/body crop.

Text/code only in git; generated hi-res inputs and scratch assets/sheets live
under ~/hd-exp/sprite-pilot/; review sheets go to --review-dir and optionally
--pack-review-dir.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage
from scipy.spatial import cKDTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sprite_face as sf
import sprite_gen_head as gh
import sprite_gen_head_flux3 as g3
import sprite_head_canon as sh
import sprite_palette as sp

CREATURE = sh.CREATURE
ACTIONS = ('walk', 'attack')
DIRS_DEFAULT = (0, 2, 4, 8)
COMPASS = g3.COMPASS
CREATURE_KEY = 'human_fighter_axe'
BG = (24, 24, 24)

VARIANTS = [
    ('a_lanczos', 'a LANCZOS + quantise (PR#17 baseline)'),
    ('b_area', 'b area/BOX average + quantise'),
    ('c_pal_first_nn', 'c palette-first hi-res -> NEAREST x4'),
    ('c2_pal_first_area', 'c2 palette-first -> BOX area + re-quant'),
    ('d_mode_pool', 'd mode pool per x4 px (hi quantised)'),
    ('d2_median_pool', 'd2 median pool per x4 px (hi RGB) + quant'),
    ('e_1x_lanczos', 'e 1x LANCZOS -> quant -> NEAREST x4'),
    ('e2_1x_box', 'e2 1x BOX/area -> quant -> NEAREST x4'),
    ('g_1x_mode', 'g palette-first -> mode pool 1x -> NEAREST x4'),
    ('g2_2x_lanczos', 'g2 2x logical LANCZOS -> quant -> NEAREST x2'),
    ('f_posterise4', 'f LANCZOS + 4-level posterise'),
    ('f2_sharp_posterise4', 'f2 hi unsharp + 4-level posterise'),
]
VARIANT_LABEL = {vid: lab for vid, lab in VARIANTS}
VARIANT_SHORT = {
    'a_lanczos': 'a LANCZOS (PR#17)',
    'b_area': 'b area/BOX',
    'c_pal_first_nn': 'c pal-first NEAREST',
    'c2_pal_first_area': 'c2 pal-first BOX',
    'd_mode_pool': 'd mode pool',
    'd2_median_pool': 'd2 median pool',
    'e_1x_lanczos': 'e 1x LANCZOS + NN4',
    'e2_1x_box': 'e2 1x BOX + NN4',
    'g_1x_mode': 'g 1x mode pal-first + NN4',
    'g2_2x_lanczos': 'g2 2x LANCZOS + NN2',
    'f_posterise4': 'f 4-level posterise',
    'f2_sharp_posterise4': 'f2 unsharp + 4-level',
}
POSTERISE_OFFSETS = [0, 3, 7, 11]   # 4 levels per 12-entry runtime range


# ------------------------------------------------------------ quantisers

class RestrictedRuntimeQuantizer:
    """Nearest-within-block runtime quantiser restricted to a subset of ramp
    offsets per 12-entry runtime range (posterisation).  Every allowed entry
    still lies inside its block, so block/SetRange membership stays exact."""

    def __init__(self, palette_rgb, offsets):
        self.palette = palette_rgb
        self.blocks = sp.block_entries(sp.HUMAN)
        self.trees = {}
        offsets = set(int(o) for o in offsets)
        for bid, entries in self.blocks.items():
            if bid in (0, 1):
                continue
            if 2 <= bid <= 8:
                base = 4 + 12 * (bid - 2)
                ent = [e for e in entries if (int(e) - base) in offsets]
            else:
                ent = list(entries)
            if not ent:
                continue
            ent = np.asarray(ent, dtype=np.uint8)
            col = palette_rgb[ent].astype(np.float32) / 255.0
            pc = sp.rgb2lab(col[None, :, :])[0].astype(np.float32)
            self.trees[bid] = (ent, pc, cKDTree(pc))

    def quantize(self, bmap, rgb, mask):
        out = np.zeros(bmap.shape, np.uint8)
        lab = sp.rgb2lab(rgb.astype(np.float32) / 255.0)
        for bid, (ent, pc, tree) in self.trees.items():
            m = mask & (bmap == bid)
            if not m.any():
                continue
            _, ii = tree.query(lab[m], k=1)
            out[m] = ent[ii]
        return out


# ------------------------------------------------------------ resize utils

def _resize_f(arr, nw, nh, resample):
    """Resize a float32 2-D or 3-D array with PIL (mode F per channel)."""
    arr = arr.astype(np.float32)
    if arr.ndim == 2:
        return np.asarray(
            Image.fromarray(arr, mode='F').resize((nw, nh), resample), np.float32)
    return np.stack([
        np.asarray(Image.fromarray(arr[..., c], mode='F').resize((nw, nh), resample), np.float32)
        for c in range(arr.shape[2])], axis=-1)


def resize_figure_alpha(fig, fgm, nw, nh, resample):
    """Premultiplied-alpha RGB resize: returns (rgb float 0..255, hard mask
    coverage > 50 %).  No background (magenta key) colour can bleed into the
    foreground because all resampling is done on RGB*alpha and alpha."""
    a = fgm.astype(np.float32)
    prem = fig.astype(np.float32) * a[..., None]
    ar = _resize_f(a, nw, nh, resample)
    pr = _resize_f(prem, nw, nh, resample)
    rgb = np.where(ar[..., None] > 1e-6, pr / np.maximum(ar[..., None], 1e-6), 0.0)
    mask = ar > 0.5
    rgb[~mask] = 0.0
    return np.clip(rgb, 0.0, 255.0), mask


def resize_lanczos_unpremult(fig, fgm, nw, nh):
    """PR #17 baseline resize: RGB LANCZOS on the raw crop (incl. keyed
    background), mask LANCZOS > 127.  Reproduces sprite_gen_head_flux3.place_figure."""
    fi = fig.astype(np.uint8)
    arr = np.asarray(Image.fromarray(fi, 'RGB').resize((nw, nh), Image.LANCZOS), np.float32)
    mk = np.asarray(Image.fromarray((fgm * 255).astype(np.uint8)).resize((nw, nh), Image.LANCZOS), np.float32) > 127
    arr[~mk] = 0.0
    return arr, mk


# ------------------------------------------------ hi-res palette quantisation

def hires_palette_index(fig, fgm, rq, rth):
    """Quantise the hi-res figure crop to the runtime palette inside its
    semantic colour-range block map (same heuristic as PR #17)."""
    raw = fig.astype(np.float32)
    bmap_hi = g3.semantic_blocks(raw, fgm)
    q_hi = rq.quantize(bmap_hi, raw, fgm)
    q_hi[~fgm] = 0
    return q_hi


def _target_bins(fh, fw, nw, nh):
    yy, xx = np.mgrid[0:fh, 0:fw]
    tx = (xx.astype(np.int64) * nw // fw).astype(np.int32)
    ty = (yy.astype(np.int64) * nh // fh).astype(np.int32)
    return (ty * nw + tx).ravel()


def pool_mode_indices(q_hi, fgm, nw, nh):
    """For each target pixel take the most common hi-res quantised palette
    index over the foreground hi-res pixels of its block; hard alpha when
    foreground coverage > 50 %."""
    fh, fw = q_hi.shape
    nb = nw * nh
    bins_all = _target_bins(fh, fw, nw, nh)
    fg_flat = fgm.ravel()
    bins = bins_all[fg_flat]
    vals = q_hi.ravel()[fg_flat].astype(np.int32)
    uniq, inv = np.unique(vals, return_inverse=True)
    K = len(uniq)
    counts = np.bincount(bins.astype(np.int64) * K + inv, minlength=nb * K).reshape(nb, K)
    idx = counts.argmax(axis=1)
    q_out = np.zeros(nb, np.uint8)
    has = counts.sum(axis=1) > 0
    q_out[has] = uniq[idx[has]].astype(np.uint8)
    tot = np.bincount(bins_all, minlength=nb)
    fgc = np.bincount(bins, minlength=nb)
    cov = fgc / np.maximum(tot, 1)
    mask = (cov > 0.5).reshape(nh, nw)
    q_out = q_out.reshape(nh, nw)
    q_out[~mask] = 0
    return q_out, mask


def pool_median_rgb(fig, fgm, nw, nh):
    """For each target pixel take the per-channel median hi-res RGB of the
    foreground hi-res pixels of its block; hard alpha coverage > 50 %."""
    fh, fw = fgm.shape
    nb = nw * nh
    bins_all = _target_bins(fh, fw, nw, nh)
    fg_flat = fgm.ravel()
    bins = bins_all[fg_flat]
    rgb = fig.astype(np.float32).reshape(-1, 3)[fg_flat]
    tot = np.bincount(bins_all, minlength=nb)
    fgc = np.bincount(bins, minlength=nb)
    cov = fgc / np.maximum(tot, 1)
    mask = (cov > 0.5).reshape(nh, nw)
    out = np.zeros((nb, 3), np.float32)
    arange = np.arange(nb)
    for c in range(3):
        vals = rgb[:, c]
        order = np.lexsort((vals, bins))
        sb = bins[order]
        sv = vals[order]
        starts = np.searchsorted(sb, arange, 'left')
        ends = np.searchsorted(sb, arange, 'right')
        cnt = ends - starts
        non = cnt > 0
        mid = starts[non] + cnt[non] // 2
        out[non, c] = sv[mid]
    raw = out.reshape(nh, nw, 3)
    raw[~mask] = 0.0
    return raw, mask


def pool_nearest_indices(q_hi, fgm, nw, nh):
    fh, fw = q_hi.shape
    sy = np.minimum(((np.arange(nh) + 0.5) * fh / nh).astype(np.int32), fh - 1)
    sx = np.minimum(((np.arange(nw) + 0.5) * fw / nw).astype(np.int32), fw - 1)
    q = q_hi[np.ix_(sy, sx)].copy()
    m = fgm[np.ix_(sy, sx)].copy()
    q[~m] = 0
    return q, m


def unsharp_hi(fig, fgm, sigma=4.0, amount=1.0):
    """Foreground-normalised unsharp on the hi-res figure crop (no key-colour
    bleed from outside the silhouette)."""
    a = fgm.astype(np.float32)
    fig = fig.astype(np.float32)
    den = ndimage.gaussian_filter(a, sigma=sigma, mode='nearest')
    blur = np.stack([
        ndimage.gaussian_filter(fig[..., c] * a, sigma=sigma, mode='nearest')
        for c in range(3)], axis=-1) / np.maximum(den[..., None], 1e-6)
    return np.clip(fig + amount * (fig - blur), 0.0, 255.0)


# ------------------------------------------------------------ placement

def placement_geometry(seq, t, ginfo, scale, factor):
    """x4-grid placement (factor=1) or logical-grid placement at resolution
    x4/factor (factor=2: 2x logical; factor=4: 1x logical), aligned to the
    source body bbox at that resolution (source bbox is a multiple of 4 x4 px)."""
    bx0, by0, bx1, by1 = g3.source_body_bbox_x4(seq, t)
    bx0f, by0f, bx1f, by1f = bx0 // factor, by0 // factor, bx1 // factor, by1 // factor
    scale_f = scale / factor
    nw = max(1, int(round((ginfo['x1'] - ginfo['x0']) * scale_f)))
    nh = max(1, int(round((ginfo['y1'] - ginfo['y0']) * scale_f)))
    ox = int(round((bx0f + bx1f) / 2.0 - (ginfo['cx'] - ginfo['x0']) * scale_f))
    oy = int(round(by1f - nh))
    return {'ox': ox, 'oy': oy, 'nw': nw, 'nh': nh,
            'source_body_bbox': [int(bx0f), int(by0f), int(bx1f), int(by1f)]}


# ------------------------------------------------------------ variant builds

def finalise(raw, mask, rth, quant):
    """Semantic block map on the raw x4/m-resolution RGB then nearest-within-
    block runtime quantisation; every indexed pixel lies inside its block."""
    raw = np.where(mask[..., None], raw.astype(np.float32), 0.0).astype(np.float32)
    bmap = g3.semantic_blocks(raw, mask)
    q = quant.quantize(bmap, raw, mask)
    q[~mask] = 0
    return raw, mask, bmap, q


def build_variant_pose(vid, seq, k, fig, fgm, ginfo, scale, geo, rth, rq, rq_post):
    """Build one variant's canonical-resolution patch for a pose.

    Returns dict with factor (1/2/4), raw_p, mask_p, bmap_p, q_p and per-frame
    geometries.  Patch resolution is the canonical geometry's (nw, nh)."""
    factor = 1
    geo_c = geo['canon']
    nw, nh = geo_c['nw'], geo_c['nh']

    if vid == 'a_lanczos':
        raw, mask = resize_lanczos_unpremult(fig, fgm, nw, nh)
        raw, mask, bmap, q = finalise(raw, mask, rth, rq)
    elif vid == 'b_area':
        raw, mask = resize_figure_alpha(fig, fgm, nw, nh, Image.BOX)
        raw, mask, bmap, q = finalise(raw, mask, rth, rq)
    elif vid == 'f_posterise4':
        raw, mask = resize_lanczos_unpremult(fig, fgm, nw, nh)
        raw, mask, bmap, q = finalise(raw, mask, rth, rq_post)
    elif vid == 'f2_sharp_posterise4':
        sharp = unsharp_hi(fig, fgm, sigma=4.0, amount=1.0)
        raw, mask = resize_figure_alpha(sharp, fgm, nw, nh, Image.LANCZOS)
        raw, mask, bmap, q = finalise(raw, mask, rth, rq_post)
    elif vid == 'c_pal_first_nn':
        q_hi = hires_palette_index(fig, fgm, rq, rth)
        qn, mask = pool_nearest_indices(q_hi, fgm, nw, nh)
        raw = rth[qn].astype(np.float32) * mask[..., None]
        raw, mask, bmap, q = finalise(raw, mask, rth, rq)
    elif vid == 'c2_pal_first_area':
        q_hi = hires_palette_index(fig, fgm, rq, rth)
        pal_rgb = rth[q_hi].astype(np.float32)
        raw, mask = resize_figure_alpha(pal_rgb, fgm, nw, nh, Image.BOX)
        raw, mask, bmap, q = finalise(raw, mask, rth, rq)
    elif vid == 'd_mode_pool':
        q_hi = hires_palette_index(fig, fgm, rq, rth)
        qm, mask = pool_mode_indices(q_hi, fgm, nw, nh)
        raw = rth[qm].astype(np.float32) * mask[..., None]
        raw, mask, bmap, q = finalise(raw, mask, rth, rq)
    elif vid == 'd2_median_pool':
        raw, mask = pool_median_rgb(fig, fgm, nw, nh)
        raw, mask, bmap, q = finalise(raw, mask, rth, rq)
    elif vid in ('e_1x_lanczos', 'e2_1x_box'):
        factor = 4
        nw1, nh1 = geo_c['nw'], geo_c['nh']
        rs = Image.LANCZOS if vid == 'e_1x_lanczos' else Image.BOX
        raw, mask = resize_figure_alpha(fig, fgm, nw1, nh1, rs)
        raw, mask, bmap, q = finalise(raw, mask, rth, rq)
    elif vid == 'g_1x_mode':
        factor = 4
        nw1, nh1 = geo_c['nw'], geo_c['nh']
        q_hi = hires_palette_index(fig, fgm, rq, rth)
        q1, mask = pool_mode_indices(q_hi, fgm, nw1, nh1)
        q1[~mask] = 0
        raw = rth[q1].astype(np.float32) * mask[..., None]
        bmap = sp.human_block_ids(q1)
        q = q1.copy()
    elif vid == 'g2_2x_lanczos':
        factor = 2
        nw2, nh2 = geo_c['nw'], geo_c['nh']
        raw, mask = resize_figure_alpha(fig, fgm, nw2, nh2, Image.LANCZOS)
        raw, mask, bmap, q = finalise(raw, mask, rth, rq)
    else:
        raise ValueError(vid)

    return {
        'variant': vid, 'factor': factor, 'action': seq.action, 'dir': seq.d, 'k': int(k),
        'raw_p': raw, 'mask_p': mask, 'bmap_p': bmap, 'q_p': q,
        'geo': geo['frames'], 'geo_canon': geo_c,
    }


def repeat_x4(arr, factor):
    if factor > 1:
        return np.repeat(np.repeat(arr, factor, axis=0), factor, axis=1)
    return arr


def paste_canvas(asset, t, H4, W4, need_raw=True, repeat=True):
    """Paste the variant patch of frame t onto its canvas at the variant's
    logical resolution (x4/factor).  With repeat=True, NEAREST-repeat it to the
    full x4 canvas.  Returns (arrays, clipped_px) where clipped_px is counted
    at the variant's logical resolution."""
    F = asset['factor']
    Hc, Wc = H4 // F, W4 // F
    g = asset['geo'][t]
    ox, oy, nw, nh = g['ox'], g['oy'], g['nw'], g['nh']
    patches = {'mask': asset['mask_p']}
    if asset.get('q_p') is not None:
        patches['q'] = asset['q_p']
        patches['bmap'] = asset['bmap_p']
    if need_raw:
        patches['raw'] = asset['raw_p']
    out = {}
    clipped = 0
    for name, p in patches.items():
        if name == 'mask':
            shape, dtype = (Hc, Wc), bool
        elif name == 'raw':
            shape, dtype = (Hc, Wc, 3), np.float32
        else:
            shape, dtype = (Hc, Wc), np.uint8
        canvas = np.zeros(shape, dtype)
        xa, xb = max(0, ox), min(Wc, ox + nw)
        ya, yb = max(0, oy), min(Hc, oy + nh)
        if xb > xa and yb > ya:
            canvas[ya:yb, xa:xb] = p[ya - oy:yb - oy, xa - ox:xb - ox]
        if name == 'mask':
            clipped = int(p.sum() - canvas.sum())
        if repeat and F > 1:
            canvas = np.repeat(np.repeat(canvas, F, axis=0), F, axis=1)
        out[name] = canvas
    return out, clipped


# ------------------------------------------------------------ metrics

def rgba_u8(rec, mask):
    out = np.zeros(rec.shape[:2] + (4,), np.uint8)
    out[..., :3] = np.clip(rec, 0, 255).astype(np.uint8)
    out[..., 3] = np.where(mask, 255, 0).astype(np.uint8)
    out[~mask, :3] = 0
    return out


def style_stats(rgb, mask):
    """Pixel-art structure stats on the runtime-rendered canonical asset."""
    rgb = rgb.astype(np.float32)
    H, W = mask.shape
    lum = sf.luma(rgb)
    hpair = mask[:, :-1] & mask[:, 1:]
    vpair = mask[:-1, :] & mask[1:, :]
    dl = np.concatenate([
        np.abs(lum[:, 1:] - lum[:, :-1])[hpair],
        np.abs(lum[1:, :] - lum[:-1, :])[vpair]]).astype(np.float64)
    out = {'adjacent_pairs': int(dl.size)}
    if dl.size:
        out['flat_pair_frac'] = round(float((dl < 0.5).mean()), 4)
        out['blurred_pair_frac'] = round(float(((dl >= 0.5) & (dl < 12.0)).mean()), 4)
        out['hard_step_frac_ge24'] = round(float((dl >= 24.0).mean()), 4)
        nz = dl[dl >= 0.5]
        out['soft_share_of_nonzero'] = round(float((nz < 12.0).mean()), 4) if nz.size else 0.0
        out['mean_abs_luma_step'] = round(float(dl.mean()), 2)
        out['median_abs_luma_step'] = round(float(np.median(dl)), 2)
    for bname, bs in [('uniform_4x4_frac', 4), ('uniform_2x2_frac', 2)]:
        Hb, Wb = H // bs, W // bs
        if Hb == 0 or Wb == 0:
            out[bname] = 0.0
            out[bname.replace('_frac', '_all_opaque_blocks')] = 0
            continue
        mm = mask[:Hb * bs, :Wb * bs].reshape(Hb, bs, Wb, bs).transpose(0, 2, 1, 3).reshape(Hb, Wb, bs * bs)
        rr = rgb[:Hb * bs, :Wb * bs].reshape(Hb, bs, Wb, bs, 3).transpose(0, 2, 1, 3, 4).reshape(Hb, Wb, bs * bs, 3)
        allop = mm.all(-1)
        same = np.abs(rr - rr[:, :, :1, :]).max(axis=(2, 3)) <= 0.5
        n_all = int(allop.sum())
        out[bname.replace('_frac', '_all_opaque_blocks')] = n_all
        out[bname] = round(float((allop & same).sum() / n_all), 4) if n_all else 0.0
    out['opaque_frac_canvas'] = round(float(mask.mean()), 4)
    return out


def compare_to_hires(rec, raw, mask, ref_raw, ref_mask):
    m = mask & ref_mask
    if not m.any():
        m = mask
    a = rec.astype(np.float32)[m]
    rw = raw.astype(np.float32)[m]
    b = ref_raw.astype(np.float32)[m]
    la = sp.rgb2lab(a / 255.0)
    lr = sp.rgb2lab(rw / 255.0)
    lb = sp.rgb2lab(b / 255.0)
    de_ab = sp.deltaE_ciede2000(la, lb)
    de_rb = sp.deltaE_ciede2000(lr, lb)
    de_ar = sp.deltaE_ciede2000(la, lr)
    union = int((mask | ref_mask).sum())
    iou = round(float((mask & ref_mask).sum() / union), 4) if union else 1.0
    return {
        'common_px': int(m.sum()),
        'mask_iou_vs_baseline': iou,
        'mae_pct_vs_hires': round(float(np.abs(a - b).mean()) / 255.0 * 100.0, 3),
        'de00_mean_vs_hires': round(float(de_ab.mean()), 3),
        'de00_p95_vs_hires': round(float(np.percentile(de_ab, 95)), 3),
        'raw_mae_pct_vs_hires': round(float(np.abs(rw - b).mean()) / 255.0 * 100.0, 3),
        'raw_de00_mean_vs_hires': round(float(de_rb.mean()), 3),
        'quant_mae_pct': round(float(np.abs(a - rw).mean()) / 255.0 * 100.0, 3),
        'quant_de00_mean': round(float(de_ar.mean()), 3),
    }


def summarize_pose_metrics(rec, raw, mask, q, bmap, source_dummy=False):
    stats = style_stats(rec, mask)
    stats['unique_indexed_colours'] = int(len(np.unique(q[mask])))
    stats['unique_raw_colours'] = int(np.unique(np.round(raw[mask]).astype(np.uint8), axis=0).shape[0])
    blocks = {}
    for bid, name in [(2, 'metal'), (3, 'minor_cloth'), (4, 'main_cloth'), (5, 'skin'),
                      (6, 'leather'), (7, 'armor'), (8, 'hair'), (9, 'fixed')]:
        n = int(((bmap == bid) & mask).sum())
        if n:
            blocks[name] = n
    stats['block_px'] = blocks
    return stats


AGG_KEYS = [
    'unique_indexed_colours', 'unique_raw_colours', 'flat_pair_frac', 'blurred_pair_frac',
    'soft_share_of_nonzero', 'hard_step_frac_ge24', 'mean_abs_luma_step', 'median_abs_luma_step',
    'uniform_4x4_frac', 'uniform_2x2_frac', 'opaque_frac_canvas', 'adjacent_pairs',
    'mae_pct_vs_hires', 'de00_mean_vs_hires', 'raw_mae_pct_vs_hires', 'raw_de00_mean_vs_hires',
    'quant_mae_pct', 'quant_de00_mean', 'mask_iou_vs_baseline',
]


def aggregate_metrics(by_pose):
    agg = {}
    for k in AGG_KEYS:
        vals = [p[k] for p in by_pose.values() if k in p]
        if vals:
            agg[k] = {'mean': round(float(np.mean(vals)), 4), 'min': round(float(np.min(vals)), 4),
                      'max': round(float(np.max(vals)), 4)}
    return agg


# ------------------------------------------------------------ review sheets

def _font(size=12):
    try:
        return ImageFont.load_default(size=size)
    except Exception:
        return ImageFont.load_default()


def _fit_nearest(im, cw, ch, bg=BG):
    w, h = im.size
    sc = min(cw / w, ch / h, 1.0) if (w > cw or h > ch) else 1.0
    if sc < 1.0:
        im = im.resize((max(1, int(round(w * sc))), max(1, int(round(h * sc)))), Image.NEAREST)
    out = Image.new('RGBA', (cw, ch), bg + (255,))
    out.alpha_composite(im, ((cw - im.width) // 2, (ch - im.height) // 2))
    return out.convert('RGB')


def _crop_fit_nearest(im, box, scale, cw, ch, bg=BG):
    c = im.crop(box)
    c = c.resize((max(1, int(round(c.width * scale))), max(1, int(round(c.height * scale)))), Image.NEAREST)
    out = Image.new('RGBA', (cw, ch), bg + (255,))
    out.alpha_composite(c, ((cw - c.width) // 2, (ch - c.height) // 2))
    return out.convert('RGB')


def render_delivery(rec, mask, W_log, H_log, zoom):
    """Render a canonical x4 asset through the engine delivery path: alpha-
    aware LANCZOS downscale of the x4 master to the 1x/1.5x display size,
    composited on the dark review background. Returns RGB PIL image."""
    tw = max(1, int(round(W_log * zoom)))
    th = max(1, int(round(H_log * zoom)))
    a = mask.astype(np.float32)
    prem = rec.astype(np.float32) * a[..., None]
    ar = _resize_f(a, tw, th, Image.LANCZOS)
    pr = _resize_f(prem, tw, th, Image.LANCZOS)
    rgb = np.where(ar[..., None] > 1e-6, pr / np.maximum(ar[..., None], 1e-6), 0.0)
    alpha = np.clip(ar, 0.0, 1.0)[..., None]
    bg = np.array(BG, np.float32)[None, None, :]
    comp = np.clip(rgb * alpha + bg * (1.0 - alpha), 0, 255).astype(np.uint8)
    return Image.fromarray(comp, 'RGB')


def grid_sheet(poses, cols, rows_data, out_path, title, cell_w, cell_h, render_fn, label_w=170):
    """Generic rows=poses, cols=variants grid sheet.  rows_data[(pose)][col_id]
    -> PIL image already at the cell content size (fitted by render_fn)."""
    font = _font(12)
    pad = 5
    W = label_w + len(cols) * (cell_w + pad) + pad
    H = 34 + len(poses) * (cell_h + pad)
    img = Image.new('RGB', (W, H), BG)
    dr = ImageDraw.Draw(img)
    dr.text((4, 4), title, fill=(255, 255, 255), font=font)
    for ci, (cid, clab) in enumerate(cols):
        dr.text((label_w + pad + ci * (cell_w + pad), 18), clab, fill=(230, 230, 230), font=_font(10))
    for ri, (a, d) in enumerate(poses):
        y = 34 + ri * (cell_h + pad)
        dr.text((4, y + 4), f'{a} dir{d} {COMPASS[d]}', fill=(220, 220, 220), font=font)
        for ci, (cid, _) in enumerate(cols):
            x = label_w + pad + ci * (cell_w + pad)
            cell = render_fn(a, d, cid)
            img.paste(cell, (x, y))
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, optimize=True)
    return out_path


def zoom_crop_sheet(poses_data, vids, out_path, title):
    """Rows = source + variants; cols = walk d0 head/shoulders x3, walk d0
    torso/axe x2.  Crops are fixed canvas rects of the walk dir0 canonical frame."""
    font = _font(12)
    pad = 5
    lab_w = 180
    head_box = (16, 8, 116, 92)     # x0,y0,x1,y1 in x4 canvas coords (100x84)
    body_box = (0, 84, 132, 180)    # 132x96
    head_cell = (100 * 3, 84 * 3)   # 300x252
    body_cell = (132 * 2, 96 * 2)   # 264x192
    row_h = max(head_cell[1], body_cell[1]) + 2
    W = lab_w + (head_cell[0] + pad) + (body_cell[0] + pad) + pad
    H = 34 + (1 + len(vids)) * (row_h + pad)
    img = Image.new('RGB', (W, H), BG)
    dr = ImageDraw.Draw(img)
    dr.text((4, 4), title, fill=(255, 255, 255), font=font)
    dr.text((lab_w + pad, 18), 'walk d0 head/shoulders x3 (x4 asset px)', fill=(230, 230, 230), font=_font(10))
    dr.text((lab_w + head_cell[0] + 2 * pad, 18), 'walk d0 torso/axe x2', fill=(230, 230, 230), font=_font(10))
    rows = [('source', poses_data['source'])] + [(VARIANT_SHORT[v], poses_data[v]) for v in vids]
    for ri, (lab, im) in enumerate(rows):
        y = 34 + ri * (row_h + pad)
        dr.text((4, y + 4), lab, fill=(220, 220, 220), font=_font(11))
        hc = _crop_fit_nearest(im, head_box, 3, *head_cell)
        bc = _crop_fit_nearest(im, body_box, 2, *body_cell)
        img.paste(hc, (lab_w + pad, y))
        img.paste(bc, (lab_w + pad + head_cell[0] + pad, y))
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, optimize=True)
    return out_path


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--root', default=str(Path.home() / 'hd-exp' / 'sprite-pilot'))
    ap.add_argument('--hi-dir', default=None, help='hi-res FLUX 3 PNG dir (default ROOT/gen-head-flux3/hi)')
    ap.add_argument('--out', default=str(Path.home() / 'hd-exp' / 'sprite-pilot' / 'downscale-style-metrics.json'))
    ap.add_argument('--review-dir', default=str(Path.home() / 'hd-exp' / 'sprite-pilot' / 'downscale-style' / 'sheets'))
    ap.add_argument('--pack-review-dir', default=None)
    ap.add_argument('--assets-dir', default=None,
                    help='scratch dir for canonical variant RGBA assets (default ROOT/downscale-style/assets)')
    ap.add_argument('--dirs', default='0,2,4,8')
    ap.add_argument('--variants', default=','.join(v for v, _ in VARIANTS))
    ap.add_argument('--recommend', default='g_1x_mode',
                    help='variant used for the recolour proof sheet')
    ap.add_argument('--no-review', action='store_true')
    ap.add_argument('--game', default=str(Path.home() / '.local' / 'share' / 'iwd2r' / 'game'))
    args = ap.parse_args()

    t_start = time.time()
    root = Path(args.root)
    hi_dir = Path(args.hi_dir) if args.hi_dir else root / 'gen-head-flux3' / 'hi'
    dirs = [int(x) for x in args.dirs.split(',') if x.strip() != '']
    poses = [(a, d) for a in ACTIONS for d in dirs]
    vids = [v.strip() for v in args.variants.split(',') if v.strip()]
    for v in vids:
        if v not in VARIANT_LABEL:
            raise SystemExit(f'unknown variant {v}')
    assets_dir = Path(args.assets_dir) if args.assets_dir else root / 'downscale-style' / 'assets'

    samples = root / 'samples' / sh.CREATURE
    meta = json.loads((root / 'seqvsframe' / 'frames' / 'meta.json').read_text())
    palette_path = samples / 'palettes' / 'CDMB1G11.pal'
    palette = sp.load_palette(palette_path)
    rth, rt_values, rt_info = gh.load_runtime_palette(palette, Path(args.game))
    rq = g3.RuntimeBlockQuantizer(rth)
    rq_post = RestrictedRuntimeQuantizer(rth, POSTERISE_OFFSETS)

    seqs = {}
    canon_k = {}
    for a in ACTIONS:
        for d in range(9):
            seqs[(a, d)] = sf.Seq(a, d, root, samples, meta)
    for a in ACTIONS:
        for d in range(9):
            canon_k[(a, d)], _ = sh.choose_canonical(seqs[(a, d)])

    # palette validation totals per variant
    pal_tot = {v: g3.new_palette_totals() for v in vids}
    var_metrics = {v: {'label': VARIANT_LABEL[v], 'by_pose': {}} for v in vids}
    source_metrics = {'by_pose': {}}
    canonical = {}   # (a,d) -> {cid: (rec_u8, mask, q)} where cid 'source' or variant id
    hi_fig = {}

    for (a, d) in poses:
        seq = seqs[(a, d)]
        k = canon_k[(a, d)]
        W4, H4 = seq.W * 4, seq.H * 4
        hi_path = hi_dir / f'{a}_dir{d}.png'
        rgb_hi, fg_hi = g3.segment_figure(hi_path)
        ginfo = g3.figure_info(rgb_hi, fg_hi)
        bx0, by0, bx1, by1 = g3.source_body_bbox_x4(seq, k)
        scale = (by1 - by0) / float(ginfo['H'])
        x0, y0, x1, y1 = ginfo['x0'], ginfo['y0'], ginfo['x1'], ginfo['y1']
        fig = rgb_hi[y0:y1, x0:x1].astype(np.uint8)
        fgm = fg_hi[y0:y1, x0:x1]
        hi_fig[(a, d)] = (fig, fgm, ginfo, scale)

        # geometries per factor family
        def geos_for(factor):
            return {
                'canon': placement_geometry(seq, k, ginfo, scale, factor),
                'frames': [placement_geometry(seq, t, ginfo, scale, factor) for t in range(seq.N)],
            }
        geos = {1: geos_for(1), 2: geos_for(2), 4: geos_for(4)}
        # e/g 1x use factor 4, g2 uses factor 2, everything else factor 1
        factor_for = {
            'e_1x_lanczos': 4, 'e2_1x_box': 4, 'g_1x_mode': 4, 'g2_2x_lanczos': 2,
        }

        # baseline reference (palette-free LANCZOS x4 downscale) for MAE/dE vs hi-res
        ref_raw = ref_mask = None

        pose_key = f'{CREATURE_KEY}/{a}/dir{d}'
        assets = {}
        for v in vids:
            f = factor_for.get(v, 1)
            asset = build_variant_pose(v, seq, k, fig, fgm, ginfo, scale, geos[f], rth, rq, rq_post)
            assets[v] = asset
            quant_v = rq_post if v in ('f_posterise4', 'f2_sharp_posterise4') else rq
            # palette validation over all frames; block map/quantisation are
            # computed on each frame's placed canvas at the variant logical
            # resolution (PR #17 baseline semantics; g keeps its modal indices)
            tot = pal_tot[v]
            clip_max = 0
            clip_canon = 0
            canon_pack = None
            for t in range(seq.N):
                out_m, clip = paste_canvas(asset, t, H4, W4, need_raw=True, repeat=False)
                if v == 'g_1x_mode':
                    raw_m, mask_m = out_m['raw'], out_m['mask']
                    q_m, bmap_m = out_m['q'], out_m['bmap']
                else:
                    raw_m, mask_m, bmap_m, q_m = finalise(out_m['raw'], out_m['mask'], rth, quant_v)
                mask4_t = repeat_x4(mask_m, f)
                q4_t = repeat_x4(q_m, f)
                bmap4_t = repeat_x4(bmap_m, f)
                g3.verify_frame(tot, q4_t, bmap4_t, mask4_t)
                clip4 = int(clip) * f * f
                clip_max = max(clip_max, clip4)
                if t == k:
                    clip_canon = clip4
                    raw4 = repeat_x4(raw_m, f)
                    mask4 = mask4_t
                    bmap4 = bmap4_t
                    q4 = q4_t
                    canon_pack = (raw4, mask4, bmap4, q4)
            raw4, mask4, bmap4, q4 = canon_pack
            rec4 = rth[q4].astype(np.float32) * mask4[..., None]
            if v == 'a_lanczos':
                ref_raw, ref_mask = raw4.copy(), mask4.copy()
            m = summarize_pose_metrics(rec4, raw4, mask4, q4, bmap4)
            m.update({
                'canonical_frame': int(k),
                'x4_canvas': [int(W4), int(H4)],
                'downscale_factor': int(asset['factor']),
                'patch_size': [int(asset['geo_canon']['nh']), int(asset['geo_canon']['nw'])],
                'placement_canonical': {kk: asset['geo_canon'][kk] for kk in ('ox', 'oy', 'nw', 'nh')},
                'clipping_canonical_px': int(clip_canon),
                'clipping_max_frame_px': int(clip_max),
            })
            var_metrics[v]['by_pose'][pose_key] = m
            rec_u8 = np.clip(rec4, 0, 255).astype(np.uint8)
            canonical.setdefault((a, d), {})[v] = (rec_u8, mask4, q4)

            # scratch canonical asset PNG (RGBA)
            assets_dir.mkdir(parents=True, exist_ok=True)
            Image.fromarray(rgba_u8(rec4, mask4), 'RGBA').save(
                assets_dir / f'{v}_{a}_dir{d}_k{k}.png', optimize=True)

        # if baseline variant not selected, still build reference for comparisons
        if ref_raw is None:
            geo1 = geos[1]
            r_raw, r_mask = resize_lanczos_unpremult(fig, fgm, geo1['canon']['nw'], geo1['canon']['nh'])
            ref_asset = {
                'factor': 1, 'mask_p': r_mask, 'raw_p': r_raw,
                'q_p': np.zeros(r_mask.shape, np.uint8),
                'bmap_p': np.zeros(r_mask.shape, np.uint8),
                'geo': geo1['frames'],
            }
            o, _ = paste_canvas(ref_asset, k, H4, W4, need_raw=True)
            ref_raw, ref_mask = o['raw'], o['mask']

        # comparisons vs hi-res reference for all selected variants
        for v in vids:
            raw4 = canonical[(a, d)][v][0]
            mask4 = canonical[(a, d)][v][1]
            q4 = canonical[(a, d)][v][2]
            rec4 = rth[q4].astype(np.float32) * mask4[..., None]
            # recover the raw (pre-quantise) canonical asset by re-pasting
            asset = assets[v]
            oc, _ = paste_canvas(asset, k, H4, W4, need_raw=True)
            cmp = compare_to_hires(rec4, oc['raw'], mask4, ref_raw, ref_mask)
            var_metrics[v]['by_pose'][pose_key].update(cmp)

        # source sprite reference stats
        idx4 = sf.up4(sh.composite_idx(seq, k))
        alpha4 = seq.src_a4[k]
        q_src = idx4.copy()
        q_src[~alpha4] = 0
        rec_src = rth[q_src].astype(np.float32) * alpha4[..., None]
        bmap_src = sp.human_block_ids(idx4)
        sm = summarize_pose_metrics(rec_src, rec_src, alpha4, q_src, bmap_src)
        sm['canonical_frame'] = int(k)
        sm['x4_canvas'] = [int(W4), int(H4)]
        source_metrics['by_pose'][pose_key] = sm
        canonical[(a, d)]['source'] = (np.clip(rec_src, 0, 255).astype(np.uint8), alpha4, q_src)

        print(f'{a} dir{d}: k={k} scale={scale:.4f} '
              f'({len(vids)} variants)', flush=True)

    # aggregates + hard palette/SetRange contract gate for every variant
    for v in vids:
        var_metrics[v]['aggregate'] = aggregate_metrics(var_metrics[v]['by_pose'])
        var_metrics[v]['palette_validation'] = pal_tot[v]
        pv = pal_tot[v]
        viol = (pv['membership_violations'] + pv['transparent_violations'] + pv['shadow_violations']
                + pv['setrange_changed_outside'] + pv['setrange_missed'])
        if viol != 0:
            raise RuntimeError(f'variant {v}: palette/SetRange contract violated ({viol} violations)')
    source_metrics['aggregate'] = aggregate_metrics(source_metrics['by_pose'])

    # ---- metrics JSON
    out_obj = {
        'meta': {
            'creature': sh.CREATURE, 'actions': {'walk': 10, 'attack': 14}, 'dirs': dirs,
            'pilot': 'sprite downscaling style arm — variant grid of downscale/quantise algorithms',
            'date_note': 'same 672x880 FLUX 3 hi-res inputs as PR #17 (no regeneration)',
            'hi_dir': str(hi_dir),
            'hi_inputs': {f'{a}_dir{d}': str(hi_dir / f'{a}_dir{d}.png') for a, d in poses},
            'palette': str(palette_path), 'palette_sha256': sp.sha256_file(palette_path),
            'runtime_palette': rt_info,
            'block_contract': 'semantic runtime hmf_l block map (metal/minor_cloth/main_cloth/skin/leather/armor/hair/fixed) computed from each variant raw x4 RGB; '
                              'nearest-within-block CIE Lab quantisation to the runtime hmf_l RGB colours; exact membership + SetRange verified over all 96 frames',
            'x4_cell_policy': 'x4 canvas = source union canvas x4 (W*4 x H*4); figure cover-fit to source body-layer bbox height, bottom-centre on source body bbox per frame; '
                              '1x/2x logical variants align patch and placement to the source logical pixel grid (bbox / 4 or / 2) then NEAREST-repeat to x4',
            'style_stats_definitions': {
                'flat_pair_frac': 'fraction of opaque 4-neighbour pairs with |dluma| < 0.5 (flat continuation)',
                'blurred_pair_frac': 'fraction of opaque 4-neighbour pairs with 0.5 <= |dluma| < 12 (soft / anti-aliased steps)',
                'soft_share_of_nonzero': 'among non-flat opaque pairs, fraction with |dluma| < 12',
                'hard_step_frac_ge24': 'fraction of opaque 4-neighbour pairs with |dluma| >= 24',
                'uniform_4x4_frac': 'fraction of aligned 4x4 canvas blocks (all 16 px opaque) that are a single flat colour',
                'uniform_2x2_frac': 'fraction of aligned 2x2 canvas blocks (all 4 px opaque) that are a single flat colour',
                'mae_pct_vs_hires': 'mean per-channel abs diff /255*100 of the final runtime asset vs the PR #17 LANCZOS palette-free x4 downscale (common opaque mask)',
                'de00_mean_vs_hires': 'mean CIEDE2000 of the final runtime asset vs the same hi-res downscale reference',
                'raw_mae_pct_vs_hires': 'same before final palette quantisation (variant raw x4 RGB vs hi-res reference)',
                'quant_mae_pct': 'final runtime asset vs variant raw x4 RGB (palette quantisation cost)',
            },
            'variants': {v: {'label': VARIANT_LABEL[v], 'posterise_offsets': POSTERISE_OFFSETS if v in ('f_posterise4', 'f2_sharp_posterise4') else None}
                         for v in vids},
        },
        'source_reference': source_metrics,
        'variants_metrics': var_metrics,
        'recommendation': {'variant': args.recommend, 'label': VARIANT_LABEL.get(args.recommend, '')},
    }
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out_obj, indent=1))
    (root / 'downscale-style-metrics.json').write_text(json.dumps(out_obj, indent=1))

    # ---- sheets
    if not args.no_review:
        rdirs = [Path(args.review_dir)]
        if args.pack_review_dir:
            rdirs.append(Path(args.pack_review_dir))
        cols = [('source', 'source x4 runtime')] + [(v, VARIANT_SHORT[v]) for v in vids]
        cols_x4 = [('source', 'source')] + [(v, VARIANT_SHORT[v]) for v in vids]
        cell_w, cell_h = 150, 158
        title_x4 = 'x4 asset view (runtime hmf_l): rows = poses, columns = source | downscale variants'
        title_1x = '1x delivery zoom (runtime hmf_l, native pixels): source | downscale variants'
        title_15 = '1.5x delivery zoom (runtime hmf_l, native pixels): source | downscale variants'

        def render_x4(a, d, cid):
            rec, mask, _ = canonical[(a, d)][cid]
            im = Image.fromarray(rgba_u8(rec, mask), 'RGBA')
            return _fit_nearest(im, cell_w, cell_h)

        max_w1 = max(int(round(seqs[(a, d)].W * 1.0)) for a, d in poses)
        max_h1 = max(int(round(seqs[(a, d)].H * 1.0)) for a, d in poses)
        max_w15 = max(int(round(seqs[(a, d)].W * 1.5)) for a, d in poses)
        max_h15 = max(int(round(seqs[(a, d)].H * 1.5)) for a, d in poses)

        def make_delivery_renderer(zoom):
            def fn(a, d, cid):
                rec, mask, _ = canonical[(a, d)][cid]
                seq = seqs[(a, d)]
                im = render_delivery(rec, mask, seq.W, seq.H, zoom)
                tw = max(1, int(round(seq.W * zoom)))
                th = max(1, int(round(seq.H * zoom)))
                cw = max(1, int(round(max_w1 * zoom))) if zoom == 1.0 else max(1, int(round(max_w15 * zoom)))
                ch = max(1, int(round(max_h1 * zoom))) if zoom == 1.0 else max(1, int(round(max_h15 * zoom)))
                out = Image.new('RGB', (cw, ch), BG)
                out.paste(im, ((cw - tw) // 2, (ch - th) // 2))
                return out
            return fn

        def render_delivery_fixed(zoom, cw, ch):
            def fn(a, d, cid):
                rec, mask, _ = canonical[(a, d)][cid]
                seq = seqs[(a, d)]
                im = render_delivery(rec, mask, seq.W, seq.H, zoom)
                out = Image.new('RGB', (cw, ch), BG)
                out.paste(im, ((cw - im.width) // 2, (ch - im.height) // 2))
                return out
            return fn

        jobs = [
            ('sheet_x4_assets.png', lambda p: grid_sheet(
                poses, cols_x4, None, p, title_x4, cell_w, cell_h, render_x4, label_w=110)),
            ('sheet_delivery_1x.png', lambda p: grid_sheet(
                poses, cols_x4, None, p, title_1x, max_w1 + 4, max_h1 + 4,
                render_delivery_fixed(1.0, max_w1 + 4, max_h1 + 4), label_w=110)),
            ('sheet_delivery_1p5x.png', lambda p: grid_sheet(
                poses, cols_x4, None, p, title_15, max_w15 + 4, max_h15 + 4,
                render_delivery_fixed(1.5, max_w15 + 4, max_h15 + 4), label_w=110)),
        ]

        # zoomed head/body crop sheet uses walk dir0 canonical frames
        wd = (a, d) = ('walk', 0)
        poses_data = {'source': Image.fromarray(rgba_u8(canonical[(a, 0)]['source'][0], canonical[(a, 0)]['source'][1]), 'RGBA')}
        for v in vids:
            rec, mask, _ = canonical[(a, 0)][v]
            poses_data[v] = Image.fromarray(rgba_u8(rec, mask), 'RGBA')
        jobs.append(('zoom_crop_walk_dir0.png', lambda p: zoom_crop_sheet(
            poses_data, vids, p,
            'walk dir0 (S) zoomed crops at x4 asset pixels, nearest: source | downscale variants')))

        # recolour proof for the recommended variant (walk d0 + attack d0)
        rv = args.recommend
        if rv in vids:
            recol_rows = []
            for (a2, d2) in [('walk', 0), ('attack', 0)]:
                if (a2, d2) in canonical and rv in canonical[(a2, d2)]:
                    rec, mask, q = canonical[(a2, d2)][rv]
                    recol_rows.append((f'{VARIANT_SHORT[rv]} {a2} d{d2}', q, mask))
            if recol_rows:
                jobs.append(('recolour_proof.png', lambda p: g3.recolour_sheet(recol_rows, rth, p)))

        for rdir in rdirs:
            rdir.mkdir(parents=True, exist_ok=True)
            for fname, fn in jobs:
                fn(rdir / fname)
            print('wrote review sheets to', rdir, flush=True)

    # ---- console summary
    summary = {}
    for v in vids:
        pv = pal_tot[v]
        ag = var_metrics[v]['aggregate']
        summary[v] = {
            'palette_validation': {
                'frames': pv['frames'], 'px_x4': pv['px_x4'],
                'membership_violations': pv['membership_violations'],
                'transparent_violations': pv['transparent_violations'],
                'shadow_violations': pv['shadow_violations'],
                'setrange_changed_outside': pv['setrange_changed_outside'],
                'setrange_missed': pv['setrange_missed'],
            },
            'unique_indexed_colours_mean': ag.get('unique_indexed_colours', {}).get('mean'),
            'flat_pair_frac_mean': ag.get('flat_pair_frac', {}).get('mean'),
            'blurred_pair_frac_mean': ag.get('blurred_pair_frac', {}).get('mean'),
            'soft_share_of_nonzero_mean': ag.get('soft_share_of_nonzero', {}).get('mean'),
            'hard_step_frac_ge24_mean': ag.get('hard_step_frac_ge24', {}).get('mean'),
            'uniform_4x4_frac_mean': ag.get('uniform_4x4_frac', {}).get('mean'),
            'uniform_2x2_frac_mean': ag.get('uniform_2x2_frac', {}).get('mean'),
            'mae_pct_vs_hires_mean': ag.get('mae_pct_vs_hires', {}).get('mean'),
            'de00_mean_vs_hires_mean': ag.get('de00_mean_vs_hires', {}).get('mean'),
            'quant_mae_pct_mean': ag.get('quant_mae_pct', {}).get('mean'),
        }
    print(json.dumps({'out': str(out_path), 'elapsed_s': round(time.time() - t_start, 2),
                      'summary': summary,
                      'source_reference_aggregate': source_metrics['aggregate']}, indent=1))


if __name__ == '__main__':
    main()
