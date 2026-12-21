"""Animation mitigation arm for the per-frame whole-figure sprite pilot.

PR #19 (pipeline/sprite_gen_anim.py) generated every walk/attack dir0 frame
with FLUX 3 + PR #18 `g_1x_mode` and showed two mechanical defects: figure
scale flickers (attack silhouette area rel std 12.8 % vs source 3.8 %) and
identity drifts (attack face corr 0.098 vs frozen 0.172; MAD 13.7 % vs 7.3 %).
This arm reuses the SAME 24 cached hi-res frames (NO new generation for the
main arm) and applies two deterministic post-processes before `g_1x_mode`:

1. Deterministic scale normalisation (source-aspect area box).
   For every frame t the generated foreground bbox is measured (hi-res
   foreground area A_hi, bbox W x H, fill = A_hi / (W H)).  The target
   logical box is the source body-layer bbox scaled by k about its
   bottom-centre, with k = sqrt(A_src / (fill * B_w * B_h)) so the rendered
   silhouette area matches the source body silhouette area A_src; the box is
   clamped to the sprite canvas (height <= bbox bottom, width <= canvas) and
   moved minimally horizontally if the source bbox is near an edge.  The
   generated hi-res figure is pooled with `g_1x_mode` directly into that
   target box and placed bottom-centre on the source body bbox.  This kills
   the area flicker (-> near source 3.8 %), removes clipping (PR #19 attack
   f09 had 12 logical px clipped) and restores the source's wider/chunkier
   proportions.  Alternative normalisations (PR #19 canonical fixed scale,
   per-frame height match) are evaluated for comparison.

2. Canonical-head anchor (PR #14-style canonical head paste, at 1x logical
   resolution).  The accepted PR #17 whole-figure -> `g_1x_mode` cell head is
   extracted as its 8x8 / 8x7 logical-pixel skin+hair+derived component,
   rescaled x1.5 NEAREST to a fixed 12x12 canonical head stamp (pixel
   identical every frame) and pasted over the generated head aligned by head
   centroid to the per-frame source head-core centroid (PR #14 alignment).
   The per-frame generated head (FLUX 3 skin + warm hair/beard component
   around the face skin seed) is erased first so there is no double head,
   and source weapon-layer pixels are preserved in front of the paste
   (never erased/overwritten).  Resulting indices are still runtime `hmf_l`
   palette indices; block map = human_block_ids(modal index), palette /
   SetRange exactness re-verified on every frame.

Also evaluated: same scale normalisation without head anchor, and a head
anchor aligned to the generated head centroid instead of the source head
centroid (for honesty about alignment choice).  Metrics: PR #19 motion
metrics (silhouette IoU, centroid/bbox trajectories, axe swing, area rel
std, consecutive IoU), sprite_face face/body consistency, style stats and
palette verification; frozen canonical `g_1x_mode` baseline recomputed;
PR #19 recorded numbers loaded for reference.  Review sheets: x4 / 1x /
1.5x strips, face strips, head zoom, APNG/GIF.

Text/code only in git; generated hi-res, source refs, per-frame assets stay
in scratch (~/hd-exp/sprite-pilot/anim-mitigation/); review sheets go to
pack/review/sprite-pilot-1/anim-mitigation/.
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

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sprite_downscale_style as ds
import sprite_face as sf
import sprite_gen_anim as ga
import sprite_gen_head as gh
import sprite_gen_head_flux3 as g3
import sprite_head_canon as sh
import sprite_palette as sp

CREATURE = sh.CREATURE
ACTIONS = ga.ACTIONS
BG = ga.BG
KEY = ga.KEY
HEAD_STAMP = (12, 12)       # fixed canonical head stamp (logical 1x px), 8x8 * 1.5
HEAD_ERASE_COV = 0.02       # erase a logical pixel if this fraction of its hi block is generated head

VARIANTS = [
    ('canonical_fixed_g1x',
     'PR #19 reference: canonical PR #17 hi->x4 scale, no per-frame scale normalisation, no head anchor'),
    ('per_frame_height_match_g1x',
     'per-frame uniform scale matching generated figure bbox height to source frame body bbox height'),
    ('scale_norm_g1x',
     'source-aspect area-box deterministic scale normalisation + g_1x_mode (no head anchor)'),
    ('scale_norm_head_gen_g1x',
     'scale normalisation + canonical-head anchor aligned to the generated head centroid (erase generated head)'),
    ('scale_norm_head_src_g1x',
     'scale normalisation + canonical-head anchor aligned to per-frame source head-core centroid (PR #14 alignment, erase generated head, weapon preserved)'),
]
FINAL_VARIANT = 'scale_norm_head_src_g1x'


# ------------------------------------------------------- generated head detection

def detect_generated_head(rgb, fg, gi):
    """Detect the generated figure's head in the hi-res painting.

    Face seed = largest skin-block connected component in the upper half of
    the figure (the FLUX face forehead/cheeks).  The head mask is the
    foreground connected region of skin + warm-dark hair/beard colours
    touching the seed, clipped to a local window around the face seed bbox so
    brown clothing / axe handle cannot leak the component into the body.
    Returns (mask, face_centroid_hi, head_centroid_hi).
    """
    r, g, b = rgb[..., 0].astype(np.float32), rgb[..., 1].astype(np.float32), rgb[..., 2].astype(np.float32)
    luma = 0.299 * r + 0.587 * g + 0.114 * b
    bmap = g3.semantic_blocks(rgb, fg)
    skin = (bmap == 5) & fg
    lab, n = ndimage.label(skin, structure=np.ones((3, 3), bool))
    best = None
    for c in range(1, n + 1):
        m = lab == c
        sz = int(m.sum())
        if sz < 100:
            continue
        ys, xs = np.where(m)
        if (ys.mean() - gi['y0']) / max(gi['H'], 1) > 0.45:
            continue
        if best is None or sz > best[0]:
            best = (sz, m, float(xs.mean()), float(ys.mean()),
                    int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max()))
    if best is None:
        raise RuntimeError('no face skin component found')
    seed = best[1]
    face_centroid = (best[2], best[3])
    sw = best[6] - best[4] + 1
    shh = best[7] - best[5] + 1
    cx = (best[4] + best[6] + 1) / 2.0
    warm = (r > g + 4) & (g >= b - 2) & (r - b > 10) & (luma < 170)
    cand = fg & (skin | warm)
    labc, nc = ndimage.label(cand, structure=np.ones((3, 3), bool))
    top_labels = set(np.unique(labc[seed])) - {0}
    hm = np.isin(labc, list(top_labels))
    yy, xx = np.mgrid[0:rgb.shape[0], 0:rgb.shape[1]]
    hm &= (np.abs(xx - cx) <= 1.15 * sw) & (yy >= best[5] - 0.65 * shh) & (yy <= best[7] + 1.5 * shh)
    hy, hx = np.where(hm)
    return hm, face_centroid, (float(hx.mean()), float(hy.mean()))


# ------------------------------------------------------- canonical head patch

def make_head_stamp(q_cell, m_cell, head_stamp=HEAD_STAMP):
    """Extract the canonical head (skin 40-51 | hair 76-87 | derived >=88
    connected component touching the top of the cell) and upscale its logical
    pixels NEAREST to a fixed stamp size; returns (patch_q, patch_m, centroid)."""
    q = q_cell.copy()
    q[~m_cell] = 0
    hs = m_cell & (((q >= 40) & (q <= 51)) | ((q >= 76) & (q <= 87)) | (q >= 88))
    lab, n = ndimage.label(hs, structure=np.ones((3, 3), bool))
    top_labels = set(np.unique(lab[:3][hs[:3]])) - {0}
    if not top_labels:
        raise RuntimeError('canonical head component not found')
    sel = np.isin(lab, list(top_labels))
    ys, xs = np.where(sel)
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    pq = q[y0:y1, x0:x1].copy()
    pm = sel[y0:y1, x0:x1].copy()
    pq = np.asarray(Image.fromarray(pq.astype(np.uint8)).resize((head_stamp[1], head_stamp[0]), Image.NEAREST))
    pm = np.asarray(Image.fromarray((pm * 255).astype(np.uint8)).resize((head_stamp[1], head_stamp[0]), Image.NEAREST)) > 127
    py, px = np.where(pm)
    return pq, pm, (float(px.mean()), float(py.mean()))


# ------------------------------------------------------- scale normalisation

def source_aspect_area_box(seq, i, gi, fg_hi):
    """Deterministic target logical box for frame i: source body-layer bbox
    scaled about its bottom-centre so the rendered silhouette area matches the
    source body silhouette area (see module docstring), clamped to canvas."""
    bx0, by0, bx1, by1 = g3.source_body_bbox_x4(seq, i)
    bw = (bx1 - bx0) / 4.0
    bh = (by1 - by0) / 4.0
    cxsrc = (bx0 + bx1) / 8.0
    y1l = by1 / 4.0
    body = sh.body_rgba(seq, i)
    sbody = sf.up4(body[..., 3] > 127) & seq.src_a4[i]
    a_src = float(sbody.sum()) / 16.0
    gen_w = gi['x1'] - gi['x0']
    gen_h = gi['y1'] - gi['y0']
    a_hi = float(fg_hi.sum())
    fill = a_hi / max(float(gen_w * gen_h), 1.0)
    # k scales the source body bbox so box area * generated fill == source silhouette area
    k = float(np.sqrt(a_src / max(fill * bw * bh, 1e-6)))
    nw, nh = k * bw, k * bh
    if nh > y1l:                      # vertical canvas cap -> widen to compensate
        nh = y1l
        nw = a_src / max(fill * nh, 1e-6)
    if nw > seq.W:                    # horizontal canvas cap -> grow height
        nw = float(seq.W)
        nh = min(y1l, a_src / max(fill * nw, 1e-6))
    nw = max(1, int(round(nw)))
    nh = max(1, int(round(nh)))
    ox = int(round(cxsrc - nw / 2.0))
    ox = max(0, min(seq.W - nw, ox))
    oy = int(round(y1l)) - nh
    return {'ox': ox, 'oy': oy, 'nw': nw, 'nh': nh,
            'src_body_bbox_1x': [float(bx0 / 4), float(by0 / 4), float(bx1 / 4), float(by1 / 4)],
            'src_body_area_1x': round(a_src, 2), 'gen_fill_frac': round(fill, 4),
            'scale_k': round(k, 4), 'hi_figure_bbox': [int(gi['x0']), int(gi['y0']), int(gi['x1']), int(gi['y1'])]}


def _place_patch(q1, m1, seq, ox, oy):
    qc = np.zeros((seq.H, seq.W), np.uint8)
    mc = np.zeros((seq.H, seq.W), bool)
    nw, nh = q1.shape[1], q1.shape[0]
    xa, xb = max(0, ox), min(seq.W, ox + nw)
    ya, yb = max(0, oy), min(seq.H, oy + nh)
    if xb > xa and yb > ya:
        qc[ya:yb, xa:xb] = q1[ya - oy:yb - oy, xa - ox:xb - ox]
        mc[ya:yb, xa:xb] = m1[ya - oy:yb - oy, xa - ox:xb - ox]
    clipped = int(m1.sum() - mc.sum())
    return qc, mc, clipped


def build_mitigated_frame(seq, i, hi_path, rq, rth, canonical_scale, mode,
                          head_stamp=None, head_mode=None,
                          weapon_1x=None, head_cache=None):
    """Build one frame's logical 1x cell and x4 asset for a mitigation variant."""
    rgb_hi, fg_hi = g3.segment_figure(hi_path)
    gi = g3.figure_info(rgb_hi, fg_hi)
    x0, y0, x1, y1 = gi['x0'], gi['y0'], gi['x1'], gi['y1']
    fig = rgb_hi[y0:y1, x0:x1].astype(np.uint8)
    fgm = fg_hi[y0:y1, x0:x1]
    meta = {'hi_figure_bbox': [int(x0), int(y0), int(x1), int(y1)],
            'hi_figure_height': int(gi['H']), 'hi_figure_width': int(x1 - x0)}
    if mode == 'canonical_fixed':
        geo = ds.placement_geometry(seq, i, gi, canonical_scale, 4)
        q_hi = ds.hires_palette_index(fig, fgm, rq, rth)
        q1, m1 = ds.pool_mode_indices(q_hi, fgm, geo['nw'], geo['nh'])
        q1[~m1] = 0
        qc, mc, clipped = _place_patch(q1, m1, seq, geo['ox'], geo['oy'])
        meta['placement'] = geo
    elif mode == 'per_frame_height_match':
        bx0, by0, bx1, by1 = g3.source_body_bbox_x4(seq, i)
        sc = (by1 - by0) / float(gi['H'])
        geo = ds.placement_geometry(seq, i, gi, sc, 4)
        q_hi = ds.hires_palette_index(fig, fgm, rq, rth)
        q1, m1 = ds.pool_mode_indices(q_hi, fgm, geo['nw'], geo['nh'])
        q1[~m1] = 0
        qc, mc, clipped = _place_patch(q1, m1, seq, geo['ox'], geo['oy'])
        meta['placement'] = geo
        meta['uniform_scale_hi_to_x4'] = round(sc, 6)
    elif mode == 'source_aspect_area_box':
        box = source_aspect_area_box(seq, i, gi, fg_hi)
        ox, oy, nw, nh = box['ox'], box['oy'], box['nw'], box['nh']
        q_hi = ds.hires_palette_index(fig, fgm, rq, rth)
        q1, m1 = ds.pool_mode_indices(q_hi, fgm, nw, nh)
        q1[~m1] = 0
        qc, mc, clipped = _place_patch(q1, m1, seq, ox, oy)
        meta['placement'] = {'ox': ox, 'oy': oy, 'nw': nw, 'nh': nh}
        meta['scale_norm'] = box
    else:
        raise ValueError(mode)

    head_meta = None
    if head_stamp is not None and head_mode is not None:
        # generated head mask in hi-res, mapped to the normalised logical box
        hm, face_c, head_c = detect_generated_head(rgb_hi, fg_hi, gi)
        gen_w, gen_h = x1 - x0, y1 - y0
        if mode == 'source_aspect_area_box':
            ox, oy, nw, nh = meta['placement']['ox'], meta['placement']['oy'], meta['placement']['nw'], meta['placement']['nh']
        else:
            # map hi figure via canonical/fixed placement scale: estimate affine box
            g = meta['placement']
            ox, oy, nw, nh = g['ox'], g['oy'], g['nw'], g['nh']
        hmc = hm[y0:y1, x0:x1]
        fh, fw = hmc.shape
        bins = ds._target_bins(fh, fw, nw, nh)
        tot = np.bincount(bins, minlength=nw * nh)
        hcnt = np.bincount(bins[hmc.ravel()], minlength=nw * nh)
        erase_local = ((hcnt / np.maximum(tot, 1)).reshape(nh, nw)) > HEAD_ERASE_COV
        pq, pm, cp = head_stamp
        ph, pw = pq.shape
        if head_mode == 'generated':
            tx = ox + (head_c[0] - x0) * nw / max(gen_w, 1)
            ty = oy + (head_c[1] - y0) * nh / max(gen_h, 1)
        elif head_mode == 'source':
            tx, ty = seq.infos[i]['centroid']
        else:
            raise ValueError(head_mode)
        ax = int(round(tx - cp[0]))
        ay = int(round(ty - cp[1]))
        erased = 0
        protected = 0
        for yy in range(nh):
            for xx in range(nw):
                if erase_local[yy, xx]:
                    Y, X = oy + yy, ox + xx
                    if 0 <= Y < seq.H and 0 <= X < seq.W:
                        if weapon_1x is not None and weapon_1x[Y, X]:
                            protected += 1
                            continue
                        if mc[Y, X]:
                            erased += 1
                        mc[Y, X] = False
                        qc[Y, X] = 0
        pasted = 0
        for yy in range(ph):
            for xx in range(pw):
                if pm[yy, xx]:
                    Y, X = ay + yy, ax + xx
                    if 0 <= Y < seq.H and 0 <= X < seq.W:
                        if weapon_1x is not None and weapon_1x[Y, X]:
                            protected += 1
                            continue
                        qc[Y, X] = pq[yy, xx]
                        mc[Y, X] = True
                        pasted += 1
        head_meta = {
            'head_mode': head_mode, 'head_stamp_xy': [int(pasted), int(erased)],
            'head_patch_top_left': [int(ax), int(ay)],
            'head_target_centroid': [round(float(tx), 2), round(float(ty), 2)],
            'generated_face_centroid_hi': [round(float(face_c[0]), 1), round(float(face_c[1]), 1)],
            'generated_head_centroid_hi': [round(float(head_c[0]), 1), round(float(head_c[1]), 1)],
            'erased_logical_px': erased, 'pasted_logical_px': pasted,
            'weapon_protected_logical_px': protected,
        }

    q4 = ds.repeat_x4(qc, 4)
    mask4 = ds.repeat_x4(mc, 4)
    bmap4 = sp.human_block_ids(q4)
    raw4 = rth[q4].astype(np.float32) * mask4[..., None]
    rec4 = raw4.copy()
    asset = {
        'q4': q4, 'mask4': mask4, 'bmap4': bmap4, 'raw4': raw4, 'rec4': rec4,
        'q1': qc, 'mask1': mc,
        'clipped_logical_px': clipped, 'clipped_x4_px': clipped * 16,
        'meta': meta, 'head_meta': head_meta,
        'unique_indexed_colours': int(len(np.unique(q4[mask4]))),
    }
    asset['style_stats'] = ga.summarize_style(asset)
    return asset


# ------------------------------------------------------- review sheets

def animation_files_multi(seq, rows, out_dir, action, d, duration_ms=120):
    """APNG + GIF strip of rows (label, rgbs, masks) at 1x delivery x3 NEAREST."""
    frames = []
    for t in range(seq.N):
        panels = [ds.render_delivery(rgbs[t], masks[t], seq.W, seq.H, 1.0) for _, rgbs, masks in rows]
        panels = [p.resize((p.width * 3, p.height * 3), Image.NEAREST) for p in panels]
        gap = 6
        W = sum(p.width for p in panels) + gap * (len(panels) - 1)
        H = max(p.height for p in panels)
        fr = Image.new('RGB', (W, H), BG)
        x = 0
        for p in panels:
            fr.paste(p, (x, (H - p.height) // 2))
            x += p.width + gap
        frames.append(fr)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    apng = out_dir / f'anim_{action}_dir{d}.png'
    frames[0].save(apng, save_all=True, append_images=frames[1:], duration=duration_ms, loop=0, optimize=True)
    gif = out_dir / f'anim_{action}_dir{d}.gif'
    pal_frame = frames[len(frames) // 2].quantize(colors=255, method=Image.MEDIANCUT)
    qframes = [fr.quantize(palette=pal_frame, dither=Image.NONE) for fr in frames]
    qframes[0].save(gif, save_all=True, append_images=qframes[1:], duration=duration_ms, loop=0, optimize=True)
    return apng, gif


def head_zoom_sheet(seq, rows, out_path, title, radius=12, zoom=8):
    """rows: [(label, q1_cells, m1_cells)]; cols = frames; crops centred on the
    per-frame source head-core centroid (logical 1x px), nearest zoom."""
    pad = 2
    cell = radius * 2 * zoom
    lab_w = 160
    N = seq.N
    W = lab_w + N * (cell + pad) + pad
    H = 32 + len(rows) * (cell + pad)
    sheet = Image.new('RGB', (W, H), BG)
    dr = ImageDraw.Draw(sheet)
    dr.text((4, 4), title, fill=(255, 255, 255), font=ga._font(12))
    for t in range(N):
        dr.text((lab_w + pad + t * (cell + pad) + 2, 18), f'f{t:02d}', fill=(220, 220, 220), font=ga._font(10))
    for ri, (label, qcells, mcells) in enumerate(rows):
        y = 32 + ri * (cell + pad)
        dr.text((4, y + 4), label, fill=(220, 220, 220), font=ga._font(11))
        for t in range(N):
            cx, cy = seq.infos[t]['centroid']
            cx, cy = int(round(cx)), int(round(cy))
            q = qcells[t]
            m = mcells[t]
            arr = np.zeros((seq.H, seq.W, 3), np.float32)
            arr[m] = rth_for_zoom[q[m]]
            x0 = max(0, cx - radius)
            x1 = min(seq.W, cx + radius)
            y0 = max(0, cy - radius)
            y1 = min(seq.H, cy + radius)
            crop = np.zeros((radius * 2, radius * 2, 3), np.float32)
            crop[y0 - (cy - radius):y1 - (cy - radius), x0 - (cx - radius):x1 - (cx - radius)] = arr[y0:y1, x0:x1]
            im = Image.fromarray(np.clip(crop, 0, 255).astype(np.uint8), 'RGB').resize((cell, cell), Image.NEAREST)
            sheet.paste(im, (lab_w + pad + t * (cell + pad), y))
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, optimize=True)
    return out_path


rth_for_zoom = None


# ------------------------------------------------------- walk-strength A/B

def _walk_sheet(seq, rows, out_path, title, view):
    """rows: [(label, [rgbs], [masks])] over selected frames (list len = N_sel)."""
    pad, lab_w = 2, 178
    if view == 'x4':
        cells = [[ga._img_from_rgb(rgbs[t]) for t in range(len(rgbs))] for _, rgbs, _ in rows]
    else:
        cells = [[ds.render_delivery(rgbs[t], masks[t], seq.W, seq.H, 1.0) for t in range(len(rgbs))]
                 for _, rgbs, masks in rows]
    n = len(cells[0])
    max_w = max(im.width for row in cells for im in row)
    max_h = max(im.height for row in cells for im in row)
    cw, ch = max_w + 4, max_h + 4
    W = lab_w + n * (cw + pad) + pad
    H = 32 + len(rows) * (ch + pad)
    sheet = Image.new('RGB', (W, H), BG)
    dr = ImageDraw.Draw(sheet)
    dr.text((4, 4), title, fill=(255, 255, 255), font=ga._font(12))
    for t in range(n):
        dr.text((lab_w + pad + t * (cw + pad) + 2, 18), f'f{WALK_TEST_FRAMES[t]:02d}', fill=(220, 220, 220), font=ga._font(10))
    for ri, (label, _, _) in enumerate(rows):
        y = 32 + ri * (ch + pad)
        dr.text((4, y + 4), label, fill=(220, 220, 220), font=ga._font(11))
        for t, im in enumerate(cells[ri]):
            box = Image.new('RGB', (cw, ch), BG)
            box.paste(im, ((cw - im.width) // 2, (ch - im.height) // 2))
            sheet.paste(box, (lab_w + pad + t * (cw + pad), y))
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, optimize=True)
    return out_path


WALK_TEST_FRAMES = [0, 1, 4, 5]


def analyze_walk_test(root, gen_dir_orig, wt_dir, seqs, canon, rq, rth):
    """Evaluate the 8-generation walk-strength A/B (stronger stride/stocky
    prompt vs body-only weapon-free pose reference) on 4 walk dir0 frames,
    reusing the same deterministic scale normalisation (no head anchor)."""
    seq = seqs[('walk', 0)]
    variants = [
        ('PR19_orig', lambda i: gen_dir_orig / 'hi' / f'walk_dir0_f{i:02d}.png',
         'PR19 per-frame'),
        ('A_prompt', lambda i: wt_dir / 'hi' / f'A_prompt_walk_dir0_f{i:02d}.png',
         'A stronger prompt'),
        ('B_bodyonly_ref', lambda i: wt_dir / 'hi' / f'B_bodyonly_ref_walk_dir0_f{i:02d}.png',
         'B body-only pose ref'),
    ]
    rows_eval = []
    sheet_rows = []
    for vid, path_fn, label in variants:
        rgbs, masks, frecs = [], [], []
        for i in WALK_TEST_FRAMES:
            hi = path_fn(i)
            if not hi.exists():
                return None
            asset = build_mitigated_frame(seq, i, hi, rq, rth, canon[('walk', 0)]['scale'], 'source_aspect_area_box')
            rgb_hi, fg_hi = g3.segment_figure(hi)
            gi = g3.figure_info(rgb_hi, fg_hi)
            bx0, by0, bx1, by1 = g3.source_body_bbox_x4(seq, i)
            bw, bh = (bx1 - bx0) / 4.0, (by1 - by0) / 4.0
            body = sh.body_rgba(seq, i)
            src_body = sf.up4(body[..., 3] > 127) & seq.src_a4[i]
            src_full = seq.src_a4[i] & ~sf.up4(seq.shadow[i])
            gen = asset['mask4'].astype(bool)
            iou_body = ga._iou(gen, src_body)
            iou_full = ga._iou(gen, src_full)
            # lower-body horizontal spread proxy (lower 35 % of gen bbox rows)
            ys, xs = np.where(gen)
            y_cut = int(ys.min() + 0.65 * (ys.max() - ys.min() + 1))
            gm = gen[y_cut:ys.max() + 1]
            gcols = np.where(gm.any(axis=0))[0]
            gspread = float(gcols.max() - gcols.min() + 1) if len(gcols) else 0.0
            sys_, sxs = np.where(src_body)
            sy_cut = int(sys_.min() + 0.65 * (sys_.max() - sys_.min() + 1))
            sm = src_body[sy_cut:sys_.max() + 1]
            scols = np.where(sm.any(axis=0))[0]
            sspread = float(scols.max() - scols.min() + 1) if len(scols) else 0.0
            frecs.append({
                'frame': int(i),
                'hi_figure_bbox_xyxy': [int(gi['x0']), int(gi['y0']), int(gi['x1']), int(gi['y1'])],
                'hi_figure_aspect_w_over_h': round((gi['x1'] - gi['x0']) / max(gi['H'], 1), 4),
                'hi_figure_fill_frac': round(asset['meta']['scale_norm']['gen_fill_frac'], 4),
                'source_body_bbox_1x': [round(bw, 2), round(bh, 2)],
                'source_body_aspect_w_over_h': round(bw / max(bh, 1e-6), 4),
                'scale_norm_box': [asset['meta']['placement']['nw'], asset['meta']['placement']['nh']],
                'silhouette_area_1x': round(float(gen.sum()) / 16.0, 2),
                'source_body_area_1x': round(float(src_body.sum()) / 16.0, 2),
                'iou_vs_source_body': iou_body,
                'iou_vs_source_full_nonshadow': iou_full,
                'lower_body_spread_1x': round(gspread / 4.0, 2),
                'source_lower_body_spread_1x': round(sspread / 4.0, 2),
            })
            rgbs.append(asset['rec4'])
            masks.append(asset['mask4'])
        src_rgb, src_mask = [], []
        for i in WALK_TEST_FRAMES:
            idx4 = sf.up4(sh.composite_idx(seq, i))
            a4 = seq.src_a4[i]
            src_rgb.append(rth[idx4].astype(np.float32) * a4[..., None])
            src_mask.append(a4)
        if vid == 'PR19_orig':
            sheet_rows.append(('source x4 runtime', src_rgb, src_mask))
        sheet_rows.append((label, rgbs, masks))
        summ = {}
        for kk in ('hi_figure_aspect_w_over_h', 'hi_figure_fill_frac', 'silhouette_area_1x',
                   'iou_vs_source_body', 'iou_vs_source_full_nonshadow', 'lower_body_spread_1x'):
            vals = [r[kk] for r in frecs]
            summ[kk] = {'mean': round(float(np.mean(vals)), 4),
                        'min': round(float(np.min(vals)), 4), 'max': round(float(np.max(vals)), 4)}
        rows_eval.append({'variant': vid, 'label': label, 'frames': frecs, 'mean': summ})
    return {'frames': WALK_TEST_FRAMES, 'variants': rows_eval, 'sheet_rows': sheet_rows}


# ------------------------------------------------------- main

def main():
    global rth_for_zoom
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--root', default=str(Path.home() / 'hd-exp' / 'sprite-pilot'))
    ap.add_argument('--gen-dir', default=None, help='cached PR #19 hi-res dir (default ROOT/anim-gen)')
    ap.add_argument('--out', default=str(Path.home() / 'hd-exp' / 'sprite-pilot' / 'anim-mitigation-metrics.json'))
    ap.add_argument('--review-dir', default=str(Path.home() / 'hd-exp' / 'sprite-pilot' / 'anim-mitigation' / 'sheets'))
    ap.add_argument('--pack-review-dir', default=None)
    ap.add_argument('--assets-dir', default=None,
                    help='scratch dir for final per-frame RGBA assets (default ROOT/anim-mitigation/assets)')
    ap.add_argument('--actions', default='walk,attack')
    ap.add_argument('--dirs', default='0')
    ap.add_argument('--no-review', action='store_true')
    ap.add_argument('--walk-test-dir', default=None, help='scratch walk-strength A/B dir (default ROOT/anim-mitigation/walk-test)')
    ap.add_argument('--game', default=str(Path.home() / '.local' / 'share' / 'iwd2r' / 'game'))
    args = ap.parse_args()

    t0 = time.time()
    root = Path(args.root)
    gen_dir = Path(args.gen_dir) if args.gen_dir else root / 'anim-gen'
    assets_dir = Path(args.assets_dir) if args.assets_dir else root / 'anim-mitigation' / 'assets'
    actions = tuple(a.strip() for a in args.actions.split(',') if a.strip())
    dirs = [int(x) for x in args.dirs.split(',') if x.strip() != '']
    poses = [(a, d) for a in actions for d in dirs]

    samples = root / 'samples' / CREATURE
    meta = json.loads((root / 'seqvsframe' / 'frames' / 'meta.json').read_text())
    palette_path = samples / 'palettes' / 'CDMB1G11.pal'
    palette = sp.load_palette(palette_path)
    rth, rt_values, rt_info = gh.load_runtime_palette(palette, Path(args.game))
    rth_for_zoom = rth
    rq = g3.RuntimeBlockQuantizer(rth)

    seqs = {}
    for a in ACTIONS:
        for d in range(9):
            seqs[(a, d)] = sf.Seq(a, d, root, samples, meta)

    canon = {}
    frozen = {}
    head_stamps = {}
    for (a, d) in poses:
        seq = seqs[(a, d)]
        k, _ = sh.choose_canonical(seq)
        hi_canon = root / 'gen-head-flux3' / 'hi' / f'{a}_dir{d}.png'
        scale, k2 = ga.canonical_scale(seq, hi_canon)
        canon[(a, d)] = {'k': k2, 'scale': scale}
        fr_rgb, fr_mask, asset = ga.build_frozen_g1x(root, seq, hi_canon, k2, scale, rq, rth)
        frozen[(a, d)] = (fr_rgb, fr_mask)
        head_stamps[(a, d)] = make_head_stamp(asset['q_p'], asset['mask_p'])
        print(f'pose {a} dir{d}: k={k2} canonical_scale={scale:.4f} head_stamp={HEAD_STAMP}', flush=True)

    # ---- build every variant on every cached hi-res frame
    pal_total = g3.new_palette_totals()
    variant_results = {}
    variant_pal = {}
    for vid, vdesc in VARIANTS:
        if vid not in [v for v, _ in VARIANTS]:
            continue
        v_rgb, v_mask, v_q, v_cells, v_frames = {}, {}, {}, {}, {}
        pal_total = g3.new_palette_totals()
        for (a, d) in poses:
            seq = seqs[(a, d)]
            rgbs, masks, qcells, frecs = [], [], [], []
            for i in range(seq.N):
                hi_path = gen_dir / 'hi' / f'{a}_dir{d}_f{i:02d}.png'
                weapon_1x = sh.weapon_mask_1x(seq, i)
                if vid == 'canonical_fixed_g1x':
                    mode, hs, hm = 'canonical_fixed', None, None
                elif vid == 'per_frame_height_match_g1x':
                    mode, hs, hm = 'per_frame_height_match', None, None
                elif vid == 'scale_norm_g1x':
                    mode, hs, hm = 'source_aspect_area_box', None, None
                elif vid == 'scale_norm_head_gen_g1x':
                    mode, hs, hm = 'source_aspect_area_box', head_stamps[(a, d)], 'generated'
                elif vid == 'scale_norm_head_src_g1x':
                    mode, hs, hm = 'source_aspect_area_box', head_stamps[(a, d)], 'source'
                else:
                    raise ValueError(vid)
                asset = build_mitigated_frame(
                    seq, i, hi_path, rq, rth, canon[(a, d)]['scale'], mode,
                    head_stamp=hs, head_mode=hm, weapon_1x=weapon_1x)
                g3.verify_frame(pal_total, asset['q4'], asset['bmap4'], asset['mask4'])
                rgbs.append(asset['rec4'])
                masks.append(asset['mask4'])
                qcells.append((asset['q1'].copy(), asset['mask1'].copy()))
                frecs.append({
                    'frame': i, 'hi_file': str(hi_path),
                    'clipping_x4_px': asset['clipped_x4_px'],
                    'placement_1x': asset['meta']['placement'],
                    'hi_figure_bbox': asset['meta']['hi_figure_bbox'],
                    'hi_figure_height': asset['meta']['hi_figure_height'],
                    'head_anchor': asset['head_meta'],
                    'style_stats': asset['style_stats'],
                    'unique_indexed_colours': asset['unique_indexed_colours'],
                    **({'scale_norm': asset['meta']['scale_norm']} if 'scale_norm' in asset['meta'] else {}),
                    **({'uniform_scale_hi_to_x4': asset['meta']['uniform_scale_hi_to_x4']}
                       if 'uniform_scale_hi_to_x4' in asset['meta'] else {}),
                })
                if vid == FINAL_VARIANT:
                    assets_dir.mkdir(parents=True, exist_ok=True)
                    Image.fromarray(ds.rgba_u8(asset['rec4'], asset['mask4']), 'RGBA').save(
                        assets_dir / f'{a}_dir{d}_f{i:02d}_mitigated.png', optimize=True)
            v_rgb[(a, d)] = rgbs
            v_mask[(a, d)] = masks
            v_cells[(a, d)] = qcells
            v_frames[(a, d)] = frecs
        pv = pal_total
        viol = (pv['membership_violations'] + pv['transparent_violations'] + pv['shadow_violations']
                + pv['setrange_changed_outside'] + pv['setrange_missed'])
        if viol != 0:
            raise RuntimeError(f'variant {vid}: palette/SetRange contract violated ({viol} violations)')
        pal_total_v = {k2: (list(vv) if isinstance(vv, np.ndarray) else vv) for k2, vv in pv.items()}
        variant_pal[vid] = pv

        motion = {}
        for (a, d) in poses:
            seq = seqs[(a, d)]
            m = ga.motion_metrics(root, seq, v_mask[(a, d)])
            motion[f'{CREATURE}/{a}/dir{d}'] = m
            for j, frec in enumerate(v_frames[(a, d)]):
                if j < len(m['frames']):
                    frec['motion'] = m['frames'][j]

        ev = ga.evaluate_frames(
            seqs, {k2: v_rgb[k2] for k2 in poses}, dirs,
            note=f'{vid}: {vdesc}')
        variant_results[vid] = {
            'label': vdesc,
            'palette_validation': {k2: pv[k2] for k2 in
                                   ('frames', 'px_x4', 'membership_violations', 'transparent_violations',
                                    'shadow_violations', 'setrange_changed_outside', 'setrange_missed',
                                    'setrange_by_range')},
            'frames': {f'{CREATURE}/{a}/dir{d}': v_frames[(a, d)] for a, d in poses},
            'motion': {k2: m['summary'] for k2, m in motion.items()},
            'evaluation': ev,
        }
        # style aggregate for final/all
        style_agg = {}
        for (a, d) in poses:
            recs = v_frames[(a, d)]
            agg = {}
            for kk in ('flat_pair_frac', 'blurred_pair_frac', 'soft_share_of_nonzero', 'hard_step_frac_ge24',
                       'uniform_4x4_frac', 'uniform_2x2_frac', 'unique_indexed_colours', 'opaque_frac_canvas'):
                vals = [r['style_stats'][kk] for r in recs if kk in r['style_stats']]
                if vals:
                    agg[kk] = {'mean': round(float(np.mean(vals)), 4), 'min': round(float(np.min(vals)), 4),
                               'max': round(float(np.max(vals)), 4)}
            style_agg[f'{CREATURE}/{a}/dir{d}'] = agg
        variant_results[vid]['style_aggregate'] = style_agg
        variant_results[vid]['clipping_x4_total'] = {
            f'{CREATURE}/{a}/dir{d}': int(sum(r['clipping_x4_px'] for r in v_frames[(a, d)])) for a, d in poses
        }
        variant_results[vid]['clipping_x4_max'] = {
            f'{CREATURE}/{a}/dir{d}': int(max(r['clipping_x4_px'] for r in v_frames[(a, d)])) for a, d in poses
        }
        print(f'variant {vid}: palette viol 0; built', flush=True)

    # frozen canonical baseline evaluation + motion
    frozen_eval_rgb = {k2: frozen[k2][0] for k2 in poses}
    frozen_eval = ga.evaluate_frames(
        seqs, frozen_eval_rgb, dirs,
        note='PR #18 canonical g_1x_mode asset from PR #17 whole figure placed rigidly per frame (frozen baseline)')
    frozen_motion = {}
    for (a, d) in poses:
        seq = seqs[(a, d)]
        frozen_motion[f'{CREATURE}/{a}/dir{d}'] = ga.motion_metrics(root, seq, frozen[(a, d)][1])['summary']

    # PR #19 recorded numbers for reference
    pr19_recorded = None
    pr19_path = root / 'anim-gen-metrics.json'
    if pr19_path.exists():
        try:
            pm = json.loads(pr19_path.read_text())
            keys = ['face_corr_allpairs', 'face_mad_allpairs_pct', 'face_bigdiff32_allpairs_pct', 'face_ssim_allpairs',
                    'face_corr_consec', 'face_mad_consec_pct', 'face_src_corr', 'face_src_mad_pct',
                    'face_detail_temporal_std_pct', 'body_mad_consec_pct', 'body_corr_consec']
            pr19_recorded = {
                'path': str(pr19_path),
                'per_frame_anim_g1x_by_action': {a: {k: pm['evaluation']['per_frame_anim_g1x']['by_action'][a].get(k) for k in keys}
                                                  for a in ('walk', 'attack')},
                'frozen_canonical_g1x_by_action': {a: {k: pm['evaluation']['frozen_canonical_g1x']['by_action'][a].get(k) for k in keys}
                                                    for a in ('walk', 'attack')},
                'per_pose_motion': {k2: {kk: pm['per_pose'][k2]['motion'][kk] for kk in
                                         ('iou_vs_source_body_mean', 'iou_vs_source_full_nonshadow_mean',
                                          'centroid_err_vs_source_body_1x_px', 'bbox_traj_corr_vs_source_body',
                                          'bbox_mae_vs_source_body_1x_px', 'gen_area_1x_mean', 'gen_area_rel_std',
                                          'source_body_area_rel_std', 'silhouette_consec_iou_mean',
                                          'source_consec_iou_mean', 'axe_swing', 'n_frames')}
                                     for k2 in pm['per_pose']},
            }
        except Exception as e:
            pr19_recorded = {'error': str(e)}

    # walk-strength A/B (8 optional generations, if present)
    wt_dir = Path(args.walk_test_dir) if args.walk_test_dir else root / 'anim-mitigation' / 'walk-test'
    wt_eval = None
    wt_sheet_rows = None
    if wt_dir.exists():
        wt = analyze_walk_test(root, gen_dir, wt_dir, seqs, canon, rq, rth)
        if wt is not None:
            wt_sheet_rows = wt.pop('sheet_rows')
            wt_eval = wt
            log_path = wt_dir / 'gen-log.json'
            if log_path.exists():
                wtlog = json.loads(log_path.read_text())
                wt_eval['generation'] = {
                    'n_images': len(wtlog),
                    'total_usd': round(float(sum(r.get('cost_usd') or 0 for r in wtlog)), 4),
                    'total_seconds': round(float(sum(r.get('elapsed_s') or 0 for r in wtlog)), 2),
                    'mean_seconds': round(float(np.mean([r.get('elapsed_s') or 0 for r in wtlog])), 2),
                    'gen_log': wtlog,
                }

    out = {
        'meta': {
            'creature': CREATURE, 'actions': {'walk': 10, 'attack': 14}, 'actions_tested': list(actions), 'dirs': dirs,
            'pilot': 'animation mitigation arm: deterministic source-aspect area-box scale normalisation + canonical-head anchor (no new generation for main arm)',
            'inputs': 'cached PR #19 hi-res frames (ROOT/anim-gen/hi) and PR #17 canonical hi-res (ROOT/gen-head-flux3/hi) reused unchanged',
            'scale_normalisation': 'per-frame source-aspect area box: k = sqrt(A_src_body / (fill_gen * Bw_src * Bh_src)); target logical box = k * source body bbox about bottom-centre, clamped to canvas; g_1x_mode modal pooling directly into target box; box bottom at source body bbox bottom, centre on source body bbox centre (clamped horizontally into canvas)',
            'head_anchor': f'canonical PR #17 whole-figure g_1x_mode cell head (skin/hair/derived top connected component) NEAREST-upscaled to fixed {HEAD_STAMP[1]}x{HEAD_STAMP[0]} logical pixel stamp; generated head (skin + warm hair/beard component around face skin seed) erased where local hi-block head coverage > {HEAD_ERASE_COV}; stamp pasted aligned by centroid to per-frame source head-core centroid (PR #14 alignment); source weapon-layer pixels preserved in front (never erased/overwritten); indices stay runtime hmf_l, block map = human_block_ids(modal index)',
            'palette': str(palette_path), 'palette_sha256': sp.sha256_file(palette_path),
            'runtime_palette': rt_info,
            'fidelity_caveat': 'body is per-frame FLUX 3 invented generative detail (disclosed under pipeline/fidelity.md); head is the accepted PR #17 canonical generated head (also invented generative detail) locked per frame',
            'geometry_metrics_note': 'face/body metrics use sprite_face on source-head-aligned crops/masks (same geometry as PR #19); generated-head-aligned visual evidence is in the head zoom sheet and canonical stamp pixel identity',
        },
        'variants_order': [v for v, _ in VARIANTS],
        'final_variant': FINAL_VARIANT,
        'variants': variant_results,
        'frozen_canonical_g1x': {
            'evaluation': frozen_eval,
            'motion': frozen_motion,
        },
        'pr19_recorded_reference': pr19_recorded,
        'walk_strength_ab': wt_eval,
    }
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=1))
    (root / 'anim-mitigation-metrics.json').write_text(json.dumps(out, indent=1))

    # ---- review sheets (scratch + pack review dir)
    if not args.no_review:
        rdirs = [Path(args.review_dir)]
        if args.pack_review_dir:
            rdirs.append(Path(args.pack_review_dir))
        for rdir in rdirs:
            rdir.mkdir(parents=True, exist_ok=True)
        for (a, d) in poses:
            seq = seqs[(a, d)]
            src_rgb, src_mask = [], []
            for t in range(seq.N):
                idx4 = sf.up4(sh.composite_idx(seq, t))
                alpha4 = seq.src_a4[t]
                src_rgb.append(rth[idx4].astype(np.float32) * alpha4[..., None])
                src_mask.append(alpha4)
            # PR #19 per-frame assets (cached RGBA canvas from scratch)
            pr19_rgb, pr19_mask = [], []
            for t in range(seq.N):
                p = root / 'anim-gen' / 'assets' / f'{a}_dir{d}_f{t:02d}_g1x.png'
                arr = np.asarray(Image.open(p).convert('RGBA'))
                pr19_rgb.append(arr[..., :3].astype(np.float32) * (arr[..., 3:4] > 0))
                pr19_mask.append(arr[..., 3] > 0)
            # recover frame rgb/mask lists from rebuilt variant? rebuild final assets? we did not keep v_rgb outside loop:
            # rebuild from saved final RGBA assets on disk (x4 RGBA canvas)
            final_rgbs, final_masks = [], []
            for t in range(seq.N):
                arr = np.asarray(Image.open(assets_dir / f'{a}_dir{d}_f{t:02d}_mitigated.png').convert('RGBA'))
                final_rgbs.append(arr[..., :3].astype(np.float32) * (arr[..., 3:4] > 0))
                final_masks.append(arr[..., 3] > 0)
            # scale-norm only assets rebuild (from cached hi quickly) for review row
            sn_rgbs, sn_masks, sn_cells = [], [], []
            for t in range(seq.N):
                asset = build_mitigated_frame(seq, t, gen_dir / 'hi' / f'{a}_dir{d}_f{t:02d}.png', rq, rth,
                                              canon[(a, d)]['scale'], 'source_aspect_area_box')
                sn_rgbs.append(asset['rec4'])
                sn_masks.append(asset['mask4'])
                sn_cells.append((asset['q1'].copy(), asset['mask1'].copy()))
            final_cells = []
            for t in range(seq.N):
                asset = build_mitigated_frame(seq, t, gen_dir / 'hi' / f'{a}_dir{d}_f{t:02d}.png', rq, rth,
                                              canon[(a, d)]['scale'], 'source_aspect_area_box',
                                              head_stamp=head_stamps[(a, d)], head_mode='source',
                                              weapon_1x=sh.weapon_mask_1x(seq, t))
                final_cells.append((asset['q1'].copy(), asset['mask1'].copy()))
            frz_rgb, frz_mask = frozen[(a, d)]
            rows_x4 = [('source x4 runtime', [ga._img_from_rgb(src_rgb[t]) for t in range(seq.N)]),
                       ('PR19 per-frame FLUX3 g_1x', [ga._img_from_rgb(pr19_rgb[t]) for t in range(seq.N)]),
                       ('scale-norm g_1x', [ga._img_from_rgb(sn_rgbs[t]) for t in range(seq.N)]),
                       ('scale-norm + head anchor', [ga._img_from_rgb(final_rgbs[t]) for t in range(seq.N)]),
                       ('frozen canonical g_1x', [ga._img_from_rgb(frz_rgb[t]) for t in range(seq.N)])]
            rows_dm = [('source x4 runtime', src_rgb, src_mask),
                       ('PR19 per-frame FLUX3 g_1x', pr19_rgb, pr19_mask),
                       ('scale-norm g_1x', sn_rgbs, sn_masks),
                       ('scale-norm + head anchor', final_rgbs, final_masks),
                       ('frozen canonical g_1x', frz_rgb, frz_mask)]
            ga.strip_sheet(rows_x4, rdirs[0] / f'strip_{a}_dir{d}_x4.png',
                           f'{a} dir{d} ({ga.COMPASS[d]}): all frames x4 asset view (runtime hmf_l) - source | PR19 per-frame | scale-norm | scale-norm + canonical-head anchor | frozen',
                           'x4', seq)
            ga.strip_sheet(rows_dm, rdirs[0] / f'strip_{a}_dir{d}_1x.png',
                           f'{a} dir{d} ({ga.COMPASS[d]}): all frames 1x delivery zoom - source | PR19 per-frame | scale-norm | scale-norm + head anchor | frozen',
                           '1x', seq)
            ga.strip_sheet(rows_dm, rdirs[0] / f'strip_{a}_dir{d}_1p5x.png',
                           f'{a} dir{d} ({ga.COMPASS[d]}): all frames 1.5x delivery zoom - source | PR19 per-frame | scale-norm | scale-norm + head anchor | frozen',
                           '1p5x', seq)
            face_rows = [('source head crop', seq.src_o4),
                         ('PR19 per-frame FLUX3 g_1x', pr19_rgb),
                         ('scale-norm g_1x', sn_rgbs),
                         ('scale-norm + head anchor', final_rgbs),
                         ('frozen canonical g_1x', frz_rgb)]
            ga.face_strip_sheet(seq, face_rows, rdirs[0] / f'face_strip_{a}_dir{d}.png',
                                f'{a} dir{d} ({ga.COMPASS[d]}): source-head-centroid-aligned 80x80 x4 window (x2 nearest) - source | PR19 | scale-norm | final | frozen')
            # head zoom sheet around source head centroid (logical 1x px)
            hz_rows = [('PR19 per-frame', [np.zeros((seq.H, seq.W), np.uint8) for _ in range(seq.N)], [np.zeros((seq.H, seq.W), bool) for _ in range(seq.N)]),
                       ('scale-norm g_1x', [c[0] for c in sn_cells], [c[1] for c in sn_cells]),
                       ('scale-norm + head anchor', [c[0] for c in final_cells], [c[1] for c in final_cells])]
            # fill PR19 cells from RGBA 1x logical? skip row PR19 in zoom (only scale-norm vs final + source x4 not logical)
            hz_rows = hz_rows[1:]
            head_zoom_sheet(seq, hz_rows, rdirs[0] / f'head_zoom_{a}_dir{d}.png',
                            f'{a} dir{d}: logical 1x pixels around per-frame source head centroid (x8 nearest) - scale-norm g_1x | scale-norm + canonical-head anchor')
            animation_files_multi(seq, [('source', src_rgb, src_mask),
                                        ('PR19', pr19_rgb, pr19_mask),
                                        ('scale-norm', sn_rgbs, sn_masks),
                                        ('scale-norm+head', final_rgbs, final_masks),
                                        ('frozen', frz_rgb, frz_mask)],
                                  rdirs[0], a, d)
        if wt_sheet_rows is not None:
            seq_w = seqs[('walk', 0)]
            for rdir in rdirs:
                _walk_sheet(seq_w, wt_sheet_rows, rdir / 'walk_strength_ab_x4.png',
                            'walk dir0 strength A/B (4 frames): source | PR19 | A stronger prompt | B body-only pose ref (scale-normalised x4 asset view)',
                            'x4')
                _walk_sheet(seq_w, wt_sheet_rows, rdir / 'walk_strength_ab_1x.png',
                            'walk dir0 strength A/B (4 frames): source | PR19 | A stronger prompt | B body-only pose ref (scale-normalised 1x delivery)',
                            '1x')
        # copy scratch sheets to pack review dir if both requested
        if len(rdirs) > 1:
            import shutil
            for p in rdirs[0].glob('*'):
                if p.is_file():
                    shutil.copy2(p, rdirs[1] / p.name)
        print(f'wrote review sheets to {", ".join(str(r) for r in rdirs)}', flush=True)

    # ---- console summary
    def brief_variant(vid):
        ev = variant_results[vid]['evaluation']
        outd = {}
        for a in ('walk', 'attack'):
            v = ev['by_action'][a]
            key = f'{CREATURE}/{a}/dir0'
            mo = variant_results[vid]['motion'][key]
            outd[a] = {
                'face_corr_allpairs': v.get('face_corr_allpairs'), 'face_mad_allpairs_pct': v.get('face_mad_allpairs_pct'),
                'face_ssim_allpairs': v.get('face_ssim_allpairs'), 'face_corr_consec': v.get('face_corr_consec'),
                'face_mad_consec_pct': v.get('face_mad_consec_pct'), 'body_mad_consec_pct': v.get('body_mad_consec_pct'),
                'iou_body': mo['iou_vs_source_body_mean'], 'iou_full': mo['iou_vs_source_full_nonshadow_mean'],
                'area_rel_std': mo['gen_area_rel_std'], 'iou_area': None,
                'clipping_x4_total': variant_results[vid]['clipping_x4_total'][key],
            }
        return outd

    summary = {vid: brief_variant(vid) for vid, _ in VARIANTS}
    print(json.dumps({
        'out': str(out_path), 'elapsed_s': round(time.time() - t0, 2),
        'final_variant': FINAL_VARIANT,
        'summary': summary,
        'frozen_eval_action': {a: {k2: frozen_eval['by_action'][a].get(k2) for k2 in
                                   ('face_corr_allpairs', 'face_mad_allpairs_pct', 'face_ssim_allpairs',
                                    'face_corr_consec', 'face_mad_consec_pct', 'body_mad_consec_pct')}
                               for a in ('walk', 'attack')},
    }, indent=1))


if __name__ == '__main__':
    main()
