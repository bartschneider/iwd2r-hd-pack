"""Canonical per-character head stage for upscaled sprite sequences (sprite pilot follow-up).

The face-consistency arm (pipeline/sprite_face.py) showed that per-frame x4
upscaling redraws the face every frame while a head-separate x4 source
composite keeps identity; a canonical-face paste was perfectly consistent but
broke when the head turns.  This stage builds the requested deterministic
canonical head: one fixed head per character x facing, produced once, then
pasted identically into every frame of that facing (aligned by the source head
core centroid at x4 precision, exactly as sprite_face.py).

Inputs (scratch; game-derived images never enter git):
  ROOT/samples/human_fighter_axe/          1x frames: per-layer PNG + .idx + manifest + palettes
  ROOT/seqvsframe/frames/                  1x RGBA composites + metal canvas/origin metadata
  ROOT/seqvsframe/masters/human_fighter_axe/<action>/dir<d>/sequence/
                                           x4 RGBA sequence masters (base body)
  ROOT/head-canon/seedvr2_canon/<action>_dir<d>_k<k>.png
                                           optional SeedVR2 canonical-frame stills
                                           (body layer only, no weapon overlay)
  ROOT/face-metrics.json                   face-arm baselines + w32a mitigations (comparison)

Method
------
1. Canonical frame per (action, direction): the medoid of clean source frames
   (mean aligned-body-crop luma correlation to all frames in the cycle), after
   excluding frames whose head core is contaminated by raised-arm skin-block
   pixels (> 20 skin-range px inside the core).  This is more representative
   than the face arm's max-face-pixels frame, which can pick an extreme turn
   or an arm-overlapped frame.  Walk and attack head poses are compared per
   direction (body-only, weapon excluded); attack tilts/turns the head more
   within the cycle, so both a per-facing (walk) canonical and a per-action
   canonical variant are evaluated.
2. Canonical head asset at x4 (80 x 80 aligned window, same crop as the face
   arm): source is the canonical frame's *body layer only* (no weapon), so an
   axe shaft crossing the head in the source composite cannot be baked into
   the head.  Upscale once, three variants:
     * nearest-x4  (exact source blocks, reference)
     * lanczos-x4  (deterministic smooth; default)
     * seedvr2-x4  (SeedVR2 7B INT8, 1 step, fixed seed, on the body-only
                    canonical still, run once per facing/pose; AI-assisted
                    detail, lower source fidelity)
   Head core / region masks come from the source indices: hair 76-87, skin
   40-51 and fixed >= 88 inside the hair bbox + 1 px (`sprite_face.head_from_idx`).
3. Fixed-in-place application: for every frame of the direction the canonical
   head patch is placed at that frame's head-centroid crop box and replaces
   the sequence master's head core pixels that are opaque in the source, while
   preserving target weapon-layer pixels (weapon is drawn above body in the
   engine and must stay in front where it crosses the head).  The source alpha
   mask is unchanged.
4. Palette constraint: the canonical asset is quantised to the creature
   palette by nearest-within-source-block (CIE Lab KD-tree, same as
   pipeline/sprite_palette.py); composite frames get a block map = target
   source blocks outside the pasted head and canonical source blocks inside
   it.  Block membership, transparent/shadow preservation and the 7-runtime-
   range SetRange emulation (changed_outside = missed = 0) are measured on the
   asset and on all composited frames.
5. Evaluation reuses sprite_face.face_metrics / body_metrics on the resulting
   sequences (all-pairs face correlation, face-to-source fidelity, canonical
   delta corr/ratio, detail flicker) and writes review sheets: masked canonical
   head "character sheet" views, per-frame head contact strips, and a
   SetRange recolour proof.

Text/code only in git; review sheets go to --review-dir (optionally also to
--pack-review-dir); scratch assets to ROOT/head-canon/.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sprite_face as sf
import sprite_palette as sp

CREATURE = 'human_fighter_axe'
ACTIONS = (('walk', 10), ('attack', 14))
DIRS = range(9)
MAX_CLEAN_SKIN_PX = 20
CH = CW = 80
ACTION_ANIM = {'walk': 'walk', 'attack': 'attack_slash'}
RANGE_NAMES = sp.RANGE_NAMES


# ------------------------------------------------------------------ helpers

def _anim_layers(seq):
    anim = [x for x in seq.manifest['animations'] if x['name'] == ACTION_ANIM[seq.action]][0]
    return anim['layers']


def _layer_frame(seq, layer, k):
    cyc = [c for c in layer['cycles'] if c['cycle'] == seq.d][0]
    return cyc['frames'][k], cyc


def composite_idx(seq, k, roles=None):
    """Rebuild the 1x union-canvas palette-index map for frame k.

    roles=None -> all layers (engine draw order, later layers over earlier);
    roles=('body',) -> body layer only (head truth without weapon overlay).
    """
    info = seq.meta['sequences'][seq.key]
    ox, oy = info['origin']
    W, H = seq.W, seq.H
    idx = np.zeros((H, W), np.uint8)
    for L in _anim_layers(seq):
        if roles is not None and L['role'] not in roles:
            continue
        fr, _ = _layer_frame(seq, L, k)
        if fr.get('skipped'):
            continue
        bx = ox - fr['center_x']; by = oy - fr['center_y']
        li = sf.load_idx(seq.samples / fr['idx'], fr['width'], fr['height'])
        x0 = max(0, bx); x1 = min(W, bx + fr['width'])
        y0 = max(0, by); y1 = min(H, by + fr['height'])
        if x1 <= x0 or y1 <= y0:
            continue
        sub = idx[y0:y1, x0:x1]
        lsub = li[y0 - by:y1 - by, x0 - bx:x1 - bx]
        m = lsub != 0
        sub[m] = lsub[m]
    return idx


def weapon_mask_1x(seq, k):
    """Opaque weapon-layer alpha on the 1x canvas (weapon draws above body)."""
    info = seq.meta['sequences'][seq.key]
    ox, oy = info['origin']
    W, H = seq.W, seq.H
    m = np.zeros((H, W), bool)
    for L in _anim_layers(seq):
        if L['role'] == 'body':
            continue
        fr, _ = _layer_frame(seq, L, k)
        if fr.get('skipped'):
            continue
        im = np.asarray(Image.open(seq.samples / fr['png']).convert('RGBA'))
        a = im[..., 3] > 127
        bx = ox - fr['center_x']; by = oy - fr['center_y']
        x0 = max(0, bx); x1 = min(W, bx + fr['width'])
        y0 = max(0, by); y1 = min(H, by + fr['height'])
        if x1 > x0 and y1 > y0:
            m[y0:y1, x0:x1] |= a[y0 - by:y1 - by, x0 - bx:x1 - bx]
    return m


def body_rgba(seq, k):
    """1x union-canvas RGBA of the body layer only (weapon layer omitted)."""
    info = seq.meta['sequences'][seq.key]
    ox, oy = info['origin']
    canvas = Image.new('RGBA', (seq.W, seq.H), (0, 0, 0, 0))
    for L in _anim_layers(seq):
        if L['role'] != 'body':
            continue
        fr, _ = _layer_frame(seq, L, k)
        if fr.get('skipped'):
            continue
        im = Image.open(seq.samples / fr['png']).convert('RGBA')
        canvas.alpha_composite(im, dest=(ox - fr['center_x'], oy - fr['center_y']))
    return np.asarray(canvas)


# ------------------------------------------------------- canonical selection

def _aligned_body_crop(seq, k, size=25):
    """Aligned body-only source crop (over-black RGB) + head region mask."""
    c = seq.infos[k]['centroid']
    rgb = sf.over_black(body_rgba(seq, k))
    reg = seq.regions[k]
    out = np.zeros((size, size, 3), np.float32)
    mm = np.zeros((size, size), bool)
    cxp = int(round(c[0])); cyp = int(round(c[1]))
    y0 = cyp - size // 2; x0 = cxp - size // 2
    H, W = reg.shape
    ya, yb = max(0, y0), min(H, y0 + size)
    xa, xb = max(0, x0), min(W, x0 + size)
    out[ya - y0:yb - y0, xa - x0:xb - x0] = rgb[ya:yb, xa:xb]
    mm[ya - y0:yb - y0, xa - x0:xb - x0] = reg[ya:yb, xa:xb]
    return out, mm


def _luma_corr(a, b):
    m = a[1] & b[1]
    if m.sum() < 4:
        return 0.0
    return sf._corr(sf.luma(a[0]), sf.luma(b[0]), m) or 0.0


def pose_stats(seq, crops):
    N = len(crops)
    M = np.array([[_luma_corr(crops[i], crops[j]) for j in range(N)] for i in range(N)])
    off = M[~np.eye(N, dtype=bool)]
    return M, float(off.mean()), float(off.min())


def choose_canonical(seq):
    """Medoid clean frame: mean aligned body-crop luma correlation to all frames."""
    crops = [_aligned_body_crop(seq, k) for k in range(seq.N)]
    M, within_mean, within_min = pose_stats(seq, crops)
    means = M.mean(axis=1)
    K = []
    for k in range(seq.N):
        idx = composite_idx(seq, k, roles=('body',))
        core = seq.heads[k]
        K.append(int((((idx >= 40) & (idx <= 51)) & core).sum()))
    clean = [k for k in range(seq.N) if K[k] <= MAX_CLEAN_SKIN_PX]
    if not clean:
        clean = list(range(seq.N))
    k = max(clean, key=lambda kk: (means[kk], -kk))
    return k, {
        'canonical_frame': int(k),
        'medoid_mean_corr': round(float(means[k]), 4),
        'clean_frames': [int(x) for x in clean],
        'skin_range_px_in_core': [int(x) for x in K],
        'excluded_contaminated': [int(x) for x in range(seq.N) if x not in clean],
        'within_cycle_corr_mean': round(within_mean, 4),
        'within_cycle_corr_min': round(within_min, 4),
        'face_px_at_canonical': int(seq.infos[k]['face_px']),
        'head_px_at_canonical': int(seq.infos[k]['head_px']),
        'face_arm_canonical_frame': int(seq.canonical_index()),
    }


# --------------------------------------------------------- canonical assets

def load_seedvr2_canon(root, action, d, k):
    p = Path(root) / 'head-canon' / 'seedvr2_canon' / f'{action}_dir{d}_k{k}.png'
    if not p.exists():
        return None
    return np.asarray(Image.open(p).convert('RGB'), np.float32)


def upscale_variant(seq, k, variant, root):
    rgba = body_rgba(seq, k)
    rgb = sf.over_black(rgba)
    u8 = np.clip(rgb, 0, 255).astype(np.uint8)
    if variant == 'nearest':
        return sf.up4(rgb).astype(np.float32)
    if variant == 'lanczos':
        im = Image.fromarray(u8, 'RGB')
        return np.asarray(im.resize((im.width * 4, im.height * 4), Image.LANCZOS), np.float32)
    if variant == 'seedvr2':
        full = load_seedvr2_canon(root, seq.action, seq.d, k)
        if full is None or full.shape[:2] != (seq.H * 4, seq.W * 4):
            return None
        return full
    raise ValueError(variant)


def _quant_quality(rgb, rec, mask, palette):
    if not mask.any():
        return {}
    a = rgb[mask].astype(np.float32)
    b = rec[mask].astype(np.float32)
    d = np.abs(a - b)
    la = sp.rgb2lab(a[None, :, :] / 255.0)[0]
    lb = sp.rgb2lab(b[None, :, :] / 255.0)[0]
    d00 = sp.deltaE_ciede2000(la, lb)
    return {
        'px_x4': int(mask.sum()),
        'mae_pct': round(float(d.mean()) / 255.0 * 100.0, 3),
        'de00_mean': round(float(d00.mean()), 3),
        'de00_p95': round(float(np.percentile(d00, 95)), 3),
        'unique_colours_rgb': int(np.unique(a.astype(np.uint8), axis=0).shape[0]),
        'unique_colours_indexed': int(np.unique(b.astype(np.uint8), axis=0).shape[0]),
    }


def build_asset(seq, k, variant, palette, quantizer, root, assets_dir=None):
    sy, sx = seq.crop_box[k]
    full = upscale_variant(seq, k, variant, root)
    if full is None:
        return None
    patch = sf.crop_pad(full, sy, sx, CH, CW).astype(np.float32)
    mcore = sf.crop_pad(sf.up4(seq.heads[k]), sy, sx, CH, CW).astype(bool)
    mreg = sf.crop_pad(sf.up4(seq.regions[k]), sy, sx, CH, CW).astype(bool)
    idx_body = composite_idx(seq, k, roles=('body',))
    idx4 = sf.crop_pad(sf.up4(idx_body), sy, sx, CH, CW).astype(np.uint8)
    bmap = sp.human_block_ids(idx4)
    # index the canonical asset within its source index blocks
    q4 = quantizer.quantize(idx4, mcore.astype(np.uint8) * 255, patch)
    rec_idx = palette[np.where(mcore, q4, 0)]
    rec_idx = rec_idx.astype(np.float32)
    mem_viol = int((sp.human_block_ids(q4[mcore]) != bmap[mcore]).sum())
    blocks = {}
    for bid, name in [(5, 'skin'), (8, 'hair'), (9, 'fixed')]:
        n = int(((bmap == bid) & mcore).sum())
        blocks[name] = n
    asset = {
        'action': seq.action, 'dir': seq.d, 'k': int(k),
        'variant': variant,
        'patch': patch,                 # x4 RGB (over black) 80x80
        'mcore': mcore,                 # bool x4 head core mask (fixed shape)
        'mreg': mreg,                   # bool x4 head region mask (core + 1x dilation)
        'idx4': idx4,                   # canonical source index (x4 aligned)
        'bmap': bmap,                   # canonical source block id (x4 aligned)
        'q4': q4,                       # palette index (x4) within block
        'rec_idx': rec_idx,             # palette RGB of q4 (masked)
        'crop_box': [int(sy), int(sx)],
        'centroid': [float(x) for x in seq.infos[k]['centroid']],
        'block_px_core_x4': blocks,
        'membership_violations': mem_viol,
        'index_quality_core': _quant_quality(patch, rec_idx, mcore, palette),
    }
    if assets_dir is not None:
        assets_dir = Path(assets_dir); assets_dir.mkdir(parents=True, exist_ok=True)
        tag = f"{variant}_{seq.action}_dir{seq.d}_k{k}"
        rgba = np.zeros((CH, CW, 4), np.uint8)
        rgba[..., :3] = np.clip(patch, 0, 255).astype(np.uint8)
        rgba[..., 3] = np.where(mcore, 255, 0).astype(np.uint8)
        Image.fromarray(rgba, 'RGBA').save(assets_dir / f'{tag}.png')
        rgba_i = np.zeros((CH, CW, 4), np.uint8)
        rgba_i[..., :3] = np.clip(rec_idx, 0, 255).astype(np.uint8)
        rgba_i[..., 3] = np.where(mcore, 255, 0).astype(np.uint8)
        Image.fromarray(rgba_i, 'RGBA').save(assets_dir / f'{tag}_indexed.png')
    return asset


# ---------------------------------------------------- composite application

def apply_canonical(seq, asset, mask='core', preserve_weapon=True):
    cm = asset['mcore'] if mask == 'core' else asset['mreg']
    out = []
    for t in range(seq.N):
        base = sf.over_black(seq.masters['sequence'][t]).copy()
        H4, W4 = base.shape[:2]
        sy, sx = seq.crop_box[t]
        patch = sf._pad_full(asset['patch'], sy, sx, H4, W4)
        mf = sf._pad_full(cm.astype(np.float32), sy, sx, H4, W4, ch=1)[..., 0] > 0.5
        m = mf & seq.src_a4[t]
        if preserve_weapon:
            m &= ~sf.up4(weapon_mask_1x(seq, t))
        base[m] = patch[m]
        out.append(base)
    return out


def composite_mask_and_blockmap(seq, asset, mask='core', preserve_weapon=True, t=0):
    cm = asset['mcore'] if mask == 'core' else asset['mreg']
    H4, W4 = seq.H * 4, seq.W * 4
    sy, sx = seq.crop_box[t]
    mf = sf._pad_full(cm.astype(np.float32), sy, sx, H4, W4, ch=1)[..., 0] > 0.5
    m = mf & seq.src_a4[t]
    if preserve_weapon:
        m &= ~sf.up4(weapon_mask_1x(seq, t))
    idx_comp = composite_idx(seq, t)
    expected_idx = sf.up4(idx_comp).copy()
    canon_idx = sf._pad_full(asset['idx4'].astype(np.float32), sy, sx, H4, W4, ch=1)[..., 0].astype(np.uint8)
    expected_idx[m] = canon_idx[m]
    return m, expected_idx


# ------------------------------------------------------ indexing / SetRange

def index_and_setrange(seqs, assets_by_seq, quantizer, palette, mask='core', preserve_weapon=True):
    """Quantise composited frames within the composite block map and verify
    block membership, transparent/shadow preservation and SetRange exactness."""
    totals = {
        'frames': 0, 'px_x4': 0,
        'membership_violations': 0, 'transparent_violations': 0, 'shadow_violations': 0,
        'setrange_changed_outside': 0, 'setrange_missed': 0,
        'setrange_by_range': {sp.RANGE_NAMES[r]: {'expected_px': 0, 'changed_outside': 0, 'missed': 0}
                              for r in range(7)},
    }
    head_q = {'walk': [], 'attack': []}
    idx_frames = {}
    for a in ['walk', 'attack']:
        for d in DIRS:
            seq = seqs[(a, d)]
            asset = assets_by_seq[(a, d)]
            frames_q = []
            for t in range(seq.N):
                rgb = apply_canonical_one(seq, asset, t, mask, preserve_weapon)
                m, expected_idx = composite_mask_and_blockmap(seq, asset, mask, preserve_weapon, t)
                alpha4 = (seq.src_a4[t].astype(np.uint8) * 255)
                q = quantizer.quantize(expected_idx, alpha4, rgb)
                bmap = sp.human_block_ids(expected_idx)
                q[bmap == 0] = 0
                q[bmap == 1] = 1
                q[~seq.src_a4[t]] = 0
                primary = seq.src_a4[t] & (bmap != 1)
                totals['frames'] += 1
                totals['px_x4'] += int(primary.sum())
                totals['membership_violations'] += int(
                    (sp.human_block_ids(q[primary]) != bmap[primary]).sum())
                totals['transparent_violations'] += int(((~seq.src_a4[t]) & (q != 0)).sum())
                totals['shadow_violations'] += int(((bmap == 1) & (q != 1)).sum())
                for r in range(7):
                    lo = 4 + 12 * r; hi = 16 + 12 * r
                    changed = (q >= lo) & (q < hi)
                    expected = bmap == (2 + r)
                    co = int((changed & ~expected).sum())
                    mi = int((expected & ~changed).sum())
                    totals['setrange_changed_outside'] += co
                    totals['setrange_missed'] += mi
                    rr = totals['setrange_by_range'][sp.RANGE_NAMES[r]]
                    rr['expected_px'] += int(expected.sum())
                    rr['changed_outside'] += co
                    rr['missed'] += mi
                hd = m & primary
                if hd.any():
                    rec = palette[q]
                    qua = _quant_quality(rgb, rec, hd, palette)
                    qua['frame'] = t
                    head_q[a].append(qua)
                frames_q.append(q)
            idx_frames[(a, d)] = frames_q
    out = dict(totals)
    for a in ['walk', 'attack']:
        qs = head_q[a]
        if qs:
            out[f'head_index_quality_{a}'] = {
                'mae_pct': round(float(np.mean([x['mae_pct'] for x in qs])), 3),
                'de00_mean': round(float(np.mean([x['de00_mean'] for x in qs])), 3),
                'de00_p95': round(float(np.mean([x['de00_p95'] for x in qs])), 3),
            }
    return out, idx_frames


def apply_canonical_one(seq, asset, t, mask='core', preserve_weapon=True):
    cm = asset['mcore'] if mask == 'core' else asset['mreg']
    base = sf.over_black(seq.masters['sequence'][t]).copy()
    H4, W4 = base.shape[:2]
    sy, sx = seq.crop_box[t]
    patch = sf._pad_full(asset['patch'], sy, sx, H4, W4)
    mf = sf._pad_full(cm.astype(np.float32), sy, sx, H4, W4, ch=1)[..., 0] > 0.5
    m = mf & seq.src_a4[t]
    if preserve_weapon:
        m &= ~sf.up4(weapon_mask_1x(seq, t))
    base[m] = patch[m]
    return base



def paste_stats_and_core_consistency(seqs, assets_map):
    """Paste coverage stats and all-pairs consistency restricted to head core."""
    out = {'paste': {}, 'core_only': {}}
    for a in ['walk', 'attack']:
        cov = []; pasted_frac = []; weapon_px = 0; alpha_px = 0; core_mean = []
        mads = []; corrs = []
        for d in DIRS:
            seq = seqs[(a, d)]; asset = assets_map[(a, d)]
            cm = asset['mcore']
            rgb4 = apply_canonical(seq, asset, 'core', True)
            crops, _ = seq.face_stack(rgb4)
            cmasks = []
            for t in range(seq.N):
                sy, sx = seq.crop_box[t]
                mf = sf._pad_full(cm.astype(np.float32), sy, sx, seq.H * 4, seq.W * 4, ch=1)[..., 0] > 0.5
                wm = sf.up4(weapon_mask_1x(seq, t))
                m = mf & seq.src_a4[t] & ~wm
                pasted_frac.append(float(m.sum()) / max(1, int(mf.sum())))
                weapon_px += int((mf & wm).sum())
                alpha_px += int((mf & ~seq.src_a4[t]).sum())
                core = sf.up4(seq.heads[t]).astype(bool)
                cov.append(float((m & core).sum()) / max(1, int(core.sum())))
                cmasks.append(sf.crop_pad(m, sy, sx, CH, CW))
            cmasks = np.stack(cmasks)
            lum = sf.luma(crops)
            for t in range(seq.N):
                for u in range(t + 1, seq.N):
                    mm = cmasks[t] & cmasks[u]
                    if mm.sum() < 4:
                        continue
                    dd = np.abs(crops[t] - crops[u])
                    mads.append(float(dd[mm].mean()) / 255.0 * 100.0)
                    corrs.append(sf._corr(lum[t], lum[u], mm) or 0.0)
        out['paste'][a] = {
            'canonical_core_px_x4_mean': round(float(np.mean([assets_map[(a, d)]['mcore'].sum() for d in DIRS])), 1),
            'pasted_fraction_mean': round(float(np.mean(pasted_frac)), 4),
            'pasted_fraction_min': round(float(np.min(pasted_frac)), 4),
            'weapon_preserved_px_total': int(weapon_px),
            'alpha_clipped_px_total': int(alpha_px),
            'target_core_coverage_mean': round(float(np.mean(cov)), 4),
            'target_core_coverage_min': round(float(np.min(cov)), 4),
        }
        out['core_only'][a] = {
            'face_corr_allpairs_core': round(float(np.nanmean(corrs)), 4),
            'face_mad_allpairs_core_pct': round(float(np.mean(mads)), 4),
        }
    return out

# ------------------------------------------------------------------ metrics

def evaluate_variant(seqs, assets_by_seq, src_data, note):
    by_seq = {}
    for a in ['walk', 'attack']:
        for d in DIRS:
            seq = seqs[(a, d)]
            asset = assets_by_seq[(a, d)]
            rgb = apply_canonical(seq, asset, 'core', True)
            mc, mm = seq.face_stack(rgb)
            sc, sm = src_data[(a, d)]
            v = sf.face_metrics(seq, mc, mm, sc, sm)
            v.update(sf.body_metrics(seq, rgb))
            v['canonical_frame_used'] = asset['k']
            by_seq[f'{CREATURE}/{a}/dir{d}'] = v
    return {'note': note, 'by_sequence': by_seq, 'by_action': sf.aggregate(by_seq)}


# ------------------------------------------------------------- review sheets

def _font(size=12):
    try:
        return ImageFont.load_default(size=size)
    except Exception:
        return ImageFont.load_default()


def canonical_sheet(assets, out_path, title):
    """Zoomed character-sheet view of the fixed canonical heads (masked core)."""
    font = _font(12)
    cells = []
    for action in ['walk', 'attack']:
        for d in DIRS:
            cells.append(assets[(action, d)])
    ys, xs = np.where(np.any([a['mcore'] for a in cells], axis=0))
    y0 = max(0, int(ys.min()) - 3); y1 = min(CH, int(ys.max()) + 4)
    x0 = max(0, int(xs.min()) - 3); x1 = min(CW, int(xs.max()) + 4)
    sc = 3
    cw = (x1 - x0) * sc + 8; chh = (y1 - y0) * sc + 8
    label_w = 112; head_h = 20
    W = label_w + 9 * cw; H = head_h + 4 * (chh + 2) + 6
    img = Image.new('RGB', (W, H), (24, 24, 24))
    dr = ImageDraw.Draw(img)
    dr.text((4, 3), title, fill=(255, 255, 255), font=font)
    rows = [('walk RGB', 'walk', 'patch', 'mcore'),
            ('walk indexed', 'walk', 'rec_idx', 'mcore'),
            ('attack RGB', 'attack', 'patch', 'mcore'),
            ('attack indexed', 'attack', 'rec_idx', 'mcore')]
    y = head_h
    for lab, action, field, mf in rows:
        dr.text((4, y + 4), lab, fill=(220, 220, 220), font=font)
        for d in DIRS:
            a = assets[(action, d)]
            patch = a[field][y0:y1, x0:x1].copy()
            m = a[mf][y0:y1, x0:x1]
            patch[~m] = [32, 32, 32]
            im = Image.fromarray(np.clip(patch, 0, 255).astype(np.uint8)).resize(
                ((x1 - x0) * sc, (y1 - y0) * sc), Image.NEAREST)
            img.paste(im, (label_w + d * cw + 4, y + 2))
            if field == 'patch':
                dr.text((label_w + d * cw + 4, y + 2), f'd{d} k{a["k"]}', fill=(255, 255, 255), font=_font(11))
        y += chh + 2
    out_path = Path(out_path); out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, optimize=True)
    return out_path


def contact_sheet(seqs, rows, out_path, cell=80, scale=1):
    font = _font(12)
    label_w = 128; pad = 2; col = cell * scale + pad
    maxn = max(s.N for s in seqs)
    blocks = []
    for seq in seqs:
        r_strips = []
        for label, fn in rows:
            rgb4 = fn(seq)
            crops, _ = seq.face_stack(rgb4)
            cells = []
            off = (CH - cell) // 2
            for k in range(maxn):
                if k < seq.N:
                    c = crops[k][off:off + cell, off:off + cell]
                    cells.append(Image.fromarray(np.clip(c, 0, 255).astype(np.uint8)).resize(
                        (cell * scale, cell * scale), Image.NEAREST))
                else:
                    cells.append(Image.new('RGB', (cell * scale, cell * scale), (20, 20, 20)))
            r_strips.append((label, cells))
        blocks.append((seq, r_strips))
    W = label_w + maxn * col
    head_h = 18; row_h = cell * scale + pad
    H = sum(head_h + len(rows) * row_h for _ in blocks)
    img = Image.new('RGB', (W, H), (24, 24, 24))
    dr = ImageDraw.Draw(img)
    y = 0
    for seq, r_strips in blocks:
        dr.text((4, y + 3), f"{seq.action} dir{seq.d}  ({seq.N} frames)", fill=(255, 255, 255), font=font)
        y += head_h
        for label, cells in r_strips:
            dr.text((4, y + 4), label[:20], fill=(220, 220, 220), font=font)
            for k, im in enumerate(cells):
                img.paste(im, (label_w + k * col, y))
            y += row_h
    out_path = Path(out_path); out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, optimize=True)
    return out_path


def recolour_sheet(assets, palette, out_path):
    """Show SetRange recolouring on the indexed canonical head (walk + attack d0)."""
    font = _font(12)
    sc = 2
    cols = 1 + 7
    cw = CW * sc + 6; chh = CH * sc + 6
    img = Image.new('RGB', (100 + cols * cw, 20 + 2 * chh), (24, 24, 24))
    dr = ImageDraw.Draw(img)
    dr.text((4, 3), 'canonical head indexed + SetRange recolour (per-action asset, one range replaced per column)', fill=(255, 255, 255), font=font)
    for r, action in enumerate(['walk', 'attack']):
        a = assets[(action, 0)]
        y = 20 + r * chh
        dr.text((4, y + 4), f'{action} d0 k{a["k"]}', fill=(220, 220, 220), font=font)
        dr.text((4, y + 20), 'core: hair green', fill=(170, 170, 170), font=_font(10))
        labels = ['original'] + [f'range {RANGE_NAMES[rk]}' for rk in range(7)]
        q = a['q4']
        for ci, lab in enumerate(labels):
            p = palette.copy()
            if ci > 0:
                p[4 + 12 * (ci - 1):16 + 12 * (ci - 1)] = sp.synthetic_ramp(ci - 1)
            rec = p[q].astype(np.float32)
            rec[~a['mcore']] = [32, 32, 32]
            im = Image.fromarray(np.clip(rec, 0, 255).astype(np.uint8)).resize((CW * sc, CH * sc), Image.NEAREST)
            img.paste(im, (100 + ci * cw, y))
            dr.text((100 + ci * cw + 2, y + 2), lab, fill=(255, 255, 255), font=_font(10))
    out_path = Path(out_path); out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, optimize=True)
    return out_path


# --------------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--root', default=str(Path.home() / 'hd-exp' / 'sprite-pilot'))
    ap.add_argument('--out', default=str(Path.home() / 'hd-exp' / 'sprite-pilot' / 'head-canon-metrics.json'))
    ap.add_argument('--review-dir', default=str(Path.home() / 'hd-exp' / 'sprite-pilot' / 'head-canon' / 'sheets'))
    ap.add_argument('--pack-review-dir', default=None,
                    help='optional repo pack review dir to also write the small review sheets into')
    ap.add_argument('--assets-dir', default=None,
                    help='scratch canonical asset output dir (default ROOT/head-canon/assets)')
    ap.add_argument('--no-review', action='store_true')
    args = ap.parse_args()
    root = Path(args.root)
    samples = root / 'samples' / CREATURE
    meta = json.loads((root / 'seqvsframe' / 'frames' / 'meta.json').read_text())
    palette_path = samples / 'palettes' / 'CDMB1G11.pal'
    palette = sp.load_palette(palette_path)
    quantizer = sp.BlockQuantizer(sp.HUMAN, palette)
    assets_dir = Path(args.assets_dir) if args.assets_dir else root / 'head-canon' / 'assets'

    seqs = {}
    src_data = {}
    for a, _ in ACTIONS:
        for d in DIRS:
            s = sf.Seq(a, d, root, samples, meta)
            seqs[(a, d)] = s
            src_data[(a, d)] = s.source_face_stack()

    # ---- canonical frame selection + walk/attack pose comparison
    canon_info = {}
    canon_frames = {}
    for a, _ in ACTIONS:
        for d in DIRS:
            k, info = choose_canonical(seqs[(a, d)])
            canon_frames[(a, d)] = k
            canon_info[f'{CREATURE}/{a}/dir{d}'] = info
    pose_compare = {}
    for d in DIRS:
        cw = _aligned_body_crop(seqs[('walk', d)], canon_frames[('walk', d)])
        ca = _aligned_body_crop(seqs[('attack', d)], canon_frames[('attack', d)])
        pose_compare[f'dir{d}'] = {
            'walk_canonical_frame': canon_frames[('walk', d)],
            'attack_canonical_frame': canon_frames[('attack', d)],
            'walk_vs_attack_canonical_pose_corr': round(_luma_corr(cw, ca), 4),
        }

    # ---- canonical assets (variants)
    variants = ['lanczos', 'seedvr2', 'nearest']
    assets = {}
    for v in variants:
        for a, _ in ACTIONS:
            for d in DIRS:
                k = canon_frames[(a, d)]
                ass = build_asset(seqs[(a, d)], k, v, palette, quantizer, root,
                                  assets_dir=(assets_dir / v) if v in ('lanczos', 'seedvr2') else None)
                if ass is not None:
                    assets[(v, a, d)] = ass

    # ---- evaluate canonical-head variants (w32a face metric code)
    def assets_map(variant, per_action, use_action=None):
        out = {}
        for a, _ in ACTIONS:
            for d in DIRS:
                src_action = a if per_action else 'walk'
                out[(a, d)] = assets[(variant, src_action, d)]
        return out

    evaluation = {}
    specs = [
        ('lanczos_per_facing_core', 'lanczos', False, 'lanczos-x4 canonical head per facing (walk frame), head core pasted per frame, weapon preserved'),
        ('lanczos_per_action_core', 'lanczos', True, 'lanczos-x4 canonical head per facing x action (own medoid frame), head core pasted'),
        ('seedvr2_per_facing_core', 'seedvr2', False, 'SeedVR2-upscaled canonical head per facing (walk frame), head core pasted'),
        ('seedvr2_per_action_core', 'seedvr2', True, 'SeedVR2-upscaled canonical head per facing x action, head core pasted'),
        ('nearest_per_facing_core', 'nearest', False, 'nearest-x4 canonical head per facing (exact source pixels), head core pasted'),
    ]
    for name, var, pa, note in specs:
        if not all((var, a, d) in assets for a, _ in ACTIONS for d in DIRS):
            continue
        amap = assets_map(var, pa)
        evaluation[name] = evaluate_variant(seqs, amap, src_data, note)
        print('evaluated', name, flush=True)
    # region mask (canonical core + 1px dilation) sensitivity on lanczos per facing
    if all(('lanczos', 'walk', d) in assets for d in DIRS):
        amap = {(a, d): assets[('lanczos', 'walk', d)] for a, _ in ACTIONS for d in DIRS}
        by_seq = {}
        for a in ['walk', 'attack']:
            for d in DIRS:
                seq = seqs[(a, d)]; asset = amap[(a, d)]
                rgb = apply_canonical(seq, asset, 'region', True)
                mc, mm = seq.face_stack(rgb)
                sc, sm = src_data[(a, d)]
                v = sf.face_metrics(seq, mc, mm, sc, sm)
                v.update(sf.body_metrics(seq, rgb))
                v['canonical_frame_used'] = asset['k']
                by_seq[f'{CREATURE}/{a}/dir{d}'] = v
        evaluation['lanczos_per_facing_region'] = {
            'note': 'lanczos-x4 canonical head per facing, canonical head region (core + 1px dilation) pasted',
            'by_sequence': by_seq, 'by_action': sf.aggregate(by_seq)}
        print('evaluated lanczos_per_facing_region', flush=True)

    # ---- palette / SetRange exactness on the shipped default (lanczos per action/pose core)
    default_map = {(a, d): assets[('lanczos', a, d)] for a, _ in ACTIONS for d in DIRS}
    paste_core = paste_stats_and_core_consistency(seqs, default_map)
    indexing, _ = index_and_setrange(seqs, default_map, quantizer, palette, 'core', True)
    ai_map = {(a, d): assets[('seedvr2', a, d)] for a, _ in ACTIONS for d in DIRS} \
        if all(('seedvr2', a, d) in assets for a in ['walk', 'attack'] for d in DIRS) else None
    indexing_ai = None
    if ai_map is not None:
        indexing_ai, _ = index_and_setrange(seqs, ai_map, quantizer, palette, 'core', True)
    asset_index = {}
    for (v, a, d), ass in sorted(assets.items()):
        asset_index.setdefault(v, {})[f'{a}/dir{d}'] = {
            'canonical_frame': ass['k'],
            'block_px_core_x4': ass['block_px_core_x4'],
            'membership_violations': ass['membership_violations'],
            'index_quality_core': ass['index_quality_core'],
        }
    # asset-level SetRange exactness: membership violations above already prove
    # every core x4 pixel's index is inside its canonical source block; report
    # per-range px on the canonical assets too.
    asset_range_px = {}
    for v in variants:
        rows = []
        for a, _ in ACTIONS:
            for d in DIRS:
                if (v, a, d) not in assets:
                    continue
                bm = assets[(v, a, d)]['bmap']; core = assets[(v, a, d)]['mcore']
                rows.append({sp.RANGE_NAMES[r]: int(((bm == 2 + r) & core).sum()) for r in range(7)})
        if rows:
            asset_range_px[v] = {k: int(sum(r[k] for r in rows)) for k in RANGE_NAMES}

    # ---- reference numbers from the w32a face arm
    reference = {}
    fpath = root / 'face-metrics.json'
    if fpath.exists():
        fm = json.loads(fpath.read_text())
        keep_m = ['seq_head_nearest', 'seq_head_lanczos', 'seq_canonical_replace',
                  'seq_canonical_blend65', 'seq_temporal_median', 'seq_temporal_gauss_sigma1',
                  'seq_temporal_gauss_sigma2', 'seq_temporal_detail_median', 'seq_ensemble_seq_frame']
        reference = {
            'source': '~/hd-exp/sprite-pilot/face-metrics.json (w32a face arm)',
            'baseline_action_means': {m: fm['baseline'][m]['by_action'] for m in ['source', 'frame', 'sequence']},
            'mitigation_action_means': {m: fm['mitigations'][m]['by_action'] for m in keep_m if m in fm['mitigations']},
        }

    out = {
        'meta': {
            'creature': CREATURE,
            'actions': {'walk': 10, 'attack_slash': 14},
            'dirs': 9,
            'canonical_selection': 'medoid clean frame: max mean aligned body-only luma corr to all cycle frames, '
                                   f'clean = skin-range (40-51) px in head core <= {MAX_CLEAN_SKIN_PX}',
            'canonical_upscale_variants': {
                'lanczos': 'deterministic Lanczos-x4 of 1x body-layer source (over black), once per facing x pose; default',
                'seedvr2': 'SeedVR2 7B INT8 1-step still on body-only canonical frame (seed 959948902156062, cfg 1.0, '
                           'lanczos x4 pre-resize, tile 512/128, MPS); once per facing x pose; AI-assisted detail',
                'nearest': 'nearest-x4 source pixels (exact blocks, reference)',
            },
            'default_variant': 'lanczos_per_action_core (canonical head per character x facing x pose; '
                               'walk and attack head poses differ, so each action keeps its own canonical pose)',
            'alignment': 'canonical head patch placed at each frame head-core centroid crop_box (x4 quarter-1x px, as sprite_face.py)',
            'paste_mask': 'canonical head core (hair 76-87 | skin 40-51 | fixed >=88 inside hair bbox+1) intersected with '
                          'target source alpha and NOT target weapon-layer opaque pixels; source alpha unchanged',
            'palette': str(palette_path),
            'palette_sha256': sp.sha256_file(palette_path),
            'seedvr2_canonical_stills': str(root / 'head-canon' / 'seedvr2_canon'),
        },
        'canonical_selection': canon_info,
        'pose_walk_vs_attack': pose_compare,
        'variants': evaluation,
        'default_paste_and_core_consistency': paste_core,
        'indexing': {
            'default_lanczos_per_action_core': indexing,
            'seedvr2_per_action_core': indexing_ai,
            'asset_block_membership': asset_index,
            'asset_range_px_x4': asset_range_px,
        },
        'reference': reference,
    }
    out_path = Path(args.out); out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=1))

    # ---- review sheets
    if not args.no_review:
        rdirs = [Path(args.review_dir)]
        if args.pack_review_dir:
            rdirs.append(Path(args.pack_review_dir))
        lazy_assets = {(a, d): assets[('lanczos', a, d)] for a in ['walk', 'attack'] for d in DIRS}
        write_jobs = [
            ('canonical_head_sheet.png',
             lambda p: canonical_sheet_for(assets, 'lanczos', p)),
        ]
        if all(('seedvr2', a, d) in assets for a, _ in ACTIONS for d in DIRS):
            write_jobs.append(('canonical_head_sheet_seedvr2.png',
                               lambda p: canonical_sheet_for(assets, 'seedvr2', p)))
        seq_walk = [seqs[('walk', d)] for d in (0, 2, 4, 7)]
        seq_attack = [seqs[('attack', d)] for d in (0, 2, 4, 8)]
        rows = [
            ('source x4', lambda s: s.src_o4),
            ('sequence base', lambda s: [sf.over_black(x) for x in s.masters['sequence']]),
            ('canonical lanczos', lambda s: apply_canonical(s, assets[('lanczos', s.action, s.d)], 'core', True)),
        ]
        if all(('seedvr2', a, d) in assets for a in ['walk', 'attack'] for d in DIRS):
            rows.append(('canonical seedvr2', lambda s: apply_canonical(s, assets[('seedvr2', s.action, s.d)], 'core', True)))
        write_jobs += [
            ('head_contact_walk.png', lambda p: contact_sheet(seq_walk, rows, p)),
            ('head_contact_attack.png', lambda p: contact_sheet(seq_attack, rows, p)),
            ('canonical_head_recolour.png', lambda p: recolour_sheet(lazy_assets, palette, p)),
        ]
        for rdir in rdirs:
            rdir.mkdir(parents=True, exist_ok=True)
            for fname, fn in write_jobs:
                fn(rdir / fname)
            print('wrote review sheets to', rdir)

    # concise console summary
    summary = {}
    for name in ['nearest_per_facing_core', 'lanczos_per_facing_core', 'lanczos_per_action_core',
                 'seedvr2_per_facing_core', 'seedvr2_per_action_core', 'lanczos_per_facing_region']:
        if name not in evaluation:
            continue
        summary[name] = {a: {k: evaluation[name]['by_action'][a].get(k) for k in [
            'face_corr_allpairs', 'face_mad_allpairs_pct', 'face_src_corr', 'face_src_mad_pct',
            'face_canon_delta_corr', 'face_canon_delta_mad_ratio', 'face_detail_temporal_std_pct']}
            for a in ['walk', 'attack']}
    print(json.dumps({'out': str(out_path), 'summary': summary,
                      'indexing_default': {k: indexing[k] for k in [
                          'frames', 'px_x4', 'membership_violations', 'transparent_violations',
                          'shadow_violations', 'setrange_changed_outside', 'setrange_missed']}}, indent=1))


def canonical_sheet_for(assets, variant, out_path):
    sel = {(a, d): assets[(variant, a, d)] for a in ['walk', 'attack'] for d in DIRS}
    title = f'canonical head asset per facing x pose ({variant}), masked head core, 3x zoom'
    return canonical_sheet(sel, out_path, title)


if __name__ == '__main__':
    main()
