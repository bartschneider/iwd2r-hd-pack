#!/usr/bin/env python3
"""Measure the source human_fighter_axe silhouette proportions for the v3
hard-surface model: head height, shoulder width, waist, hips and visible leg
length from the 1x body-layer pixel data, with front (dir0 S), profile (dir4 W)
and back (dir8 N) called out explicitly, plus composite block statistics.

    python pipeline/sprite_blender_3d_v3_measure.py \
        --out ~/hd-exp/sprite-pilot/blender-3d-v3/source_measurements_v3.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import sprite_anim_study as st
import sprite_palette as sp

SAMPLES = Path.home() / 'hd-exp/sprite-pilot/samples/human_fighter_axe'
COMPASS = st.COMPASS
RANGE_NAMES = list(sp.RANGE_NAMES)
BLOCK_LABELS = {2 + i: n for i, n in enumerate(RANGE_NAMES)}
BLOCK_LABELS[9] = 'fixed'
ACTIONS = [('walk', 'walk', 10), ('attack', 'attack_slash', 14)]
DIRS = list(range(9))


def body_layer_frame(manifest, anim_name, d, k):
    layers = st.cycles_for(manifest, anim_name, anim_name)
    c = st.get_cycle(layers[0], d)
    fr = c['frames'][k]
    if fr.get('all_transparent') or fr.get('placeholder_1x1'):
        return None, None, None
    li = st.load_idx(SAMPLES / fr['idx'], fr['width'], fr['height'])
    return li, (fr['center_x'], fr['center_y']), fr


def centre_run(row, cx):
    """Width of the contiguous True run containing column cx (or nearest)."""
    xs = np.where(row)[0]
    if len(xs) == 0:
        return 0, None
    if not row[int(round(cx))]:
        idx = xs[np.argmin(np.abs(xs - cx))]
    else:
        idx = int(round(cx))
    l = idx
    while l > 0 and row[l - 1]:
        l -= 1
    r = idx
    while r < len(row) - 1 and row[r + 1]:
        r += 1
    return int(r - l + 1), (l, r)


def measure_frame(manifest, anim_name, d, k):
    li, (cx, cy), fr = body_layer_frame(manifest, anim_name, d, k)
    if li is None:
        return None
    bm = li > 1
    ys, xs = np.where(bm)
    if len(ys) == 0:
        return None
    top, bot = int(ys.min()), int(ys.max())
    left, right = int(xs.min()), int(xs.max())
    bh = bot - top + 1
    bw = right - left + 1
    centre = (left + right) / 2.0
    lbl = sp.human_block_ids(li)
    # ---- head: hair(8)+skin(5) pixels in the top 45% central band, contiguous from top
    head_mask = np.zeros_like(bm)
    band = int(np.ceil(0.48 * bh))
    half_c = max(5.0, 0.34 * bw)
    for y in range(top, min(bot + 1, top + band)):
        for x in np.where(bm[y])[0]:
            if lbl[y, x] in (5, 8) and abs(x - centre) <= half_c:
                head_mask[y, x] = True
    # keep the connected component touching the topmost row of the head region
    from scipy import ndimage
    lab, n = ndimage.label(head_mask, structure=np.ones((3, 3), int))
    if n:
        top_y = ys.min()
        keep = set()
        for y in range(top_y, top + band):
            for x in np.where(head_mask[y])[0]:
                keep.add(int(lab[y, x]))
        keep.discard(0)
        hm = np.isin(lab, list(keep))
        hy, hx = np.where(hm)
        head_top, head_bot = int(hy.min()), int(hy.max())
        head_h = head_bot - head_top + 1
        head_w = int(hx.max() - hx.min() + 1)
        fy, fx = np.where((lbl == 5) & hm)
        face_h = int(fy.max() - fy.min() + 1) if len(fy) else 0
        face_w = int(fx.max() - fx.min() + 1) if len(fx) else 0
    else:
        head_h = head_w = face_h = face_w = 0
        head_top = top
        head_bot = top
    # ---- row widths (full body silhouette + torso central run)
    row_w = [(y, int((np.where(bm[y])[0].max() - np.where(bm[y])[0].min() + 1)) if bm[y].any() else 0)
             for y in range(top, bot + 1)]
    upper = [(y, w) for y, w in row_w if top + int(0.10 * bh) <= y <= top + int(0.55 * bh)]
    shoulder_row, shoulder_w = max(upper, key=lambda t: t[1]) if upper else (top, 0)
    torso_runs = []
    for y in range(top, bot + 1):
        w, lr = centre_run(bm[y], centre)
        torso_runs.append((y, w, lr))
    mid = [(y, w, lr) for y, w, lr in torso_runs
           if top + int(0.40 * bh) <= y <= top + int(0.60 * bh) and w > 0]
    waist_row, waist_w = min(mid, key=lambda t: t[1])[:2] if mid else (top + bh // 2, 0)
    hipband = [(y, w, lr) for y, w, lr in torso_runs
               if top + int(0.55 * bh) <= y <= top + int(0.72 * bh) and w > 0]
    hip_row, hip_w = max(hipband, key=lambda t: t[1])[:2] if hipband else (top + bh // 2, 0)
    # ---- skirt hem: lowest row in the lower 65% where cloth+metal dominates the row
    skirt_bottom = top
    for y in range(top, bot + 1):
        if y < top + int(0.35 * bh):
            continue
        row = bm[y]
        n = int(row.sum())
        if n == 0:
            continue
        torso_n = int((((lbl[y] == 4) | (lbl[y] == 2) | (lbl[y] == 3)) & row).sum())
        if torso_n / n >= 0.55:
            skirt_bottom = y
    leg_vis = bot - skirt_bottom
    return {
        'body_height': bh, 'body_width': bw, 'body_area': int(bm.sum()),
        'top_anchor_rel': top - cy, 'bottom_anchor_rel': bot + 1 - cy,
        'head_height': head_h, 'head_width': head_w,
        'head_height_frac': round(head_h / bh, 4), 'head_width_frac': round(head_w / bh, 4),
        'head_width_frac_body_width': round(head_w / bw, 4),
        'face_skin_w': face_w, 'face_skin_h': face_h,
        'shoulder_width': int(shoulder_w), 'shoulder_width_frac': round(shoulder_w / bh, 4),
        'shoulder_row_frac_from_top': round((shoulder_row - top) / bh, 4),
        'waist_width': int(waist_w), 'waist_width_frac': round(waist_w / bh, 4),
        'waist_row_frac_from_top': round((waist_row - top) / bh, 4),
        'hip_width': int(hip_w), 'hip_width_frac': round(hip_w / bh, 4),
        'hip_row_frac_from_top': round((hip_row - top) / bh, 4),
        'skirt_bottom_row_frac_from_top': round((skirt_bottom - top) / bh, 4),
        'visible_leg_height': int(leg_vis),
        'visible_leg_frac': round(leg_vis / bh, 4),
    }


def summarize(frames):
    keys = ['body_height', 'body_width', 'head_height', 'head_width', 'head_height_frac',
            'head_width_frac', 'head_width_frac_body_width', 'face_skin_w', 'face_skin_h',
            'shoulder_width', 'shoulder_width_frac', 'shoulder_row_frac_from_top',
            'waist_width', 'waist_width_frac', 'waist_row_frac_from_top',
            'hip_width', 'hip_width_frac', 'hip_row_frac_from_top',
            'skirt_bottom_row_frac_from_top', 'visible_leg_height', 'visible_leg_frac',
            'top_anchor_rel', 'bottom_anchor_rel']
    out = {'frames': len(frames)}
    for k in keys:
        vals = [f[k] for f in frames if f is not None]
        out[k] = round(float(np.mean(vals)), 3) if vals else None
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=str(Path.home() / 'hd-exp/sprite-pilot/blender-3d-v3/source_measurements_v3.json'))
    args = ap.parse_args()
    manifest = json.loads((SAMPLES / 'manifest.json').read_text())
    rth, rt_values, rt_info = st.load_runtime_lut()
    res = {'creature': 'human_fighter_axe',
           'palette': {'name': 'hmf_l', 'values': rt_values},
           'note': 'v3 silhouette proportions from 1x body-layer pixel data. head = contiguous hair(8)+skin(5) block component from the body top; '
                   'shoulder = max body row width in top 10-55%; waist = narrowest central torso run in 40-60% band (arms excluded); '
                   'hip = widest central torso run in 55-72%; visible leg = body bottom minus cloth/metal-majority skirt hem row.',
           'by_direction': {}, 'by_action': {}, 'block_counts': {}}
    all_frames = []
    agg_blocks = {}
    for action, anim_name, N in ACTIONS:
        res['by_action'][action] = {}
        for d in DIRS:
            frames = []
            for k in range(N):
                mf = measure_frame(manifest, anim_name, d, k)
                frames.append(mf)
                if mf is not None:
                    all_frames.append(mf)
                layers = st.cycles_for(manifest, anim_name, anim_name)
                bounds = st.canvas_bounds(layers, d)
                idx, bm, wm, shm, ox, oy = st.composite_frame(layers, d, k, bounds)
                bl = sp.human_block_ids(idx)
                solid = idx > 1
                for b in range(2, 10):
                    n = int(((bl == b) & solid).sum())
                    if n:
                        agg_blocks[BLOCK_LABELS[b]] = agg_blocks.get(BLOCK_LABELS[b], 0) + n
            res['by_action'][action][str(d)] = summarize(frames)
    for d in DIRS:
        fr = [measure_frame(manifest, anim_name, d, k)
              for action, anim_name, N in ACTIONS for k in range(N)]
        res['by_direction'][str(d)] = {'compass': COMPASS[d], 'summary': summarize(fr)}
    res['all'] = summarize(all_frames)
    total = sum(agg_blocks.values())
    res['block_counts'] = agg_blocks
    res['block_shares'] = {b: round(n / max(total, 1), 4) for b, n in agg_blocks.items()}
    res['key_dirs'] = {
        'dir0_S_front': res['by_direction']['0']['summary'],
        'dir4_W_profile': res['by_direction']['4']['summary'],
        'dir8_N_back': res['by_direction']['8']['summary'],
    }
    out = Path(args.out).expanduser()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=1))
    print('wrote', out)
    print(json.dumps(res['key_dirs'], indent=1))
    print('all', json.dumps(res['all'], indent=1))
    print('blocks', json.dumps(res['block_counts'], indent=1))


if __name__ == '__main__':
    main()
