#!/usr/bin/env python3
"""Measure the source human_fighter_axe character from the 1x pixel data.

Reads the sample manifest, per-layer .idx maps (palette indices) and the runtime
hmf_l LUT, and derives the proportions / colour blocks / axe dimensions used to
size the Blender v2 model.  Writes a JSON to scratch; numbers are quoted in
pipeline/experiments/sprite-blender-3d-v2.md.

    python pipeline/sprite_blender_3d_v2_measure.py \
        --out ~/hd-exp/sprite-pilot/blender-3d-v2/source_measurements.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from scipy import ndimage

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import sprite_anim_study as st
import sprite_palette as sp

SAMPLES = Path.home() / 'hd-exp/sprite-pilot/samples/human_fighter_axe'
COMPASS = st.COMPASS
RANGE_NAMES = list(sp.RANGE_NAMES)  # metal, minor_cloth, main_cloth, skin, leather, armor, hair
BLOCK_LABELS = {2 + i: n for i, n in enumerate(RANGE_NAMES)}
BLOCK_LABELS[9] = 'fixed'
ACTIONS = [('walk', 'walk', 10), ('attack', 'attack_slash', 14)]
DIRS = list(range(9))
HELD_ATTACK = {0, 7, 8, 13}


def body_layer_frame(manifest, anim_name, d, k):
    """Body layer only: idx map (1x), center (anchor-relative offset)."""
    layers = st.cycles_for(manifest, anim_name, anim_name)
    c = st.get_cycle(layers[0], d)
    fr = c['frames'][k]
    if fr.get('all_transparent') or fr.get('placeholder_1x1'):
        return None, None
    li = st.load_idx(SAMPLES / fr['idx'], fr['width'], fr['height'])
    return li, (fr['center_x'], fr['center_y'])


def measure_frame(manifest, anim_name, d, k, rth):
    layers = st.cycles_for(manifest, anim_name, anim_name)
    bounds = st.canvas_bounds(layers, d)
    idx, body_m, wpn_m, sh_m, ox, oy = st.composite_frame(layers, d, k, bounds)
    bl = sp.human_block_ids(idx)
    H, W = idx.shape
    out = {}
    # --- composite block pixel counts (body + weapon, non-shadow)
    solid = idx > 1
    counts = {}
    for b in range(2, 10):
        n = int(((bl == b) & solid).sum())
        if n:
            counts[BLOCK_LABELS[b]] = n
    out['block_counts'] = counts
    out['shadow_px'] = int(sh_m.sum())
    out['weapon_px'] = int(wpn_m.sum())
    # --- body-layer proportions
    li, (cx, cy) = body_layer_frame(manifest, anim_name, d, k)
    bm = li > 1
    ys, xs = np.where(bm)
    if len(ys) == 0:
        return out
    top, bot = int(ys.min()), int(ys.max())
    left, right = int(xs.min()), int(xs.max())
    bh = bot - top + 1
    bw = right - left + 1
    out['body'] = {
        'bbox_anchor_rel': [left - cx, top - cy, right + 1 - cx, bot + 1 - cy],
        'height': bh, 'width': bw, 'area': int(bm.sum()),
        'centroid_anchor_rel': [round(float(xs.mean() + 0.5 - cx), 2),
                                round(float(ys.mean() + 0.5 - cy), 2)],
        'top_anchor_rel': top - cy, 'bottom_anchor_rel': bot + 1 - cy,
    }
    lbl = sp.human_block_ids(li)
    # --- head: skin/hair blocks in the top 42% of the body, central columns.
    # (pauldrons sit almost level with the face, so silhouette width cannot
    # find the neck; block colour can: hair cap + face skin + beard hair.)
    head_band = int(np.ceil(0.45 * bh))
    centre_x = (left + right) / 2.0
    half_c = max(5.0, 0.32 * bw)
    head_mask = np.zeros_like(bm)
    for y in range(top, min(bot + 1, top + head_band)):
        xr = np.where(bm[y])[0]
        for x in xr:
            if lbl[y, x] in (5, 8) and abs(x - centre_x) <= half_c:
                head_mask[y, x] = True
    hy, hx = np.where(head_mask)
    if len(hy):
        # keep the contiguous top block of head pixels (head + beard); drop a
        # stray skin pixel if the shoulder line is far below
        head_top, head_bot = int(hy.min()), int(hy.max())
        head_h = head_bot - head_top + 1
        head_w = int(hx.max() - hx.min() + 1)
        # face = skin only
        fy, fx = np.where((lbl == 5) & head_mask)
        face_h = int(fy.max() - fy.min() + 1) if len(fy) else 0
        face_w = int(fx.max() - fx.min() + 1) if len(fx) else 0
        out['head'] = {
            'top_anchor_rel': head_top - cy,
            'bottom_anchor_rel': head_bot + 1 - cy,
            'height': head_h, 'width': head_w,
            'height_frac_of_body': round(head_h / bh, 3),
            'width_frac_of_body': round(head_w / bw, 3),
            'face_skin_height': face_h, 'face_skin_width': face_w,
        }
    # --- shoulder width: max body-row width in the upper half, and metal
    # (pauldron) row width
    widths = []
    metal_widths = []
    for y in range(top, bot + 1):
        xr = np.where(bm[y])[0]
        if len(xr) == 0:
            continue
        widths.append((y, int(xr.max() - xr.min() + 1)))
        if ((lbl[y] == 2) & bm[y]).sum() >= 2:
            metal_widths.append((y, int(xr.max() - xr.min() + 1)))
    upper = [(y, w) for y, w in widths if top + int(0.08 * bh) <= y <= top + int(0.55 * bh)]
    if upper:
        sy, sw = max(upper, key=lambda t: t[1])
        out['shoulder'] = {'max_width': sw, 'row_anchor_rel': sy - cy,
                           'frac_of_body_height': round(sw / bh, 3)}
        # pauldron outer width: rows where metal exists
        if metal_widths:
            mw = max(w for _, w in metal_widths if _ >= top + int(0.08 * bh) and _ <= top + int(0.5 * bh)) \
                if any(top + int(0.08 * bh) <= my <= top + int(0.5 * bh) for my, _ in metal_widths) else 0
            out['shoulder']['metal_row_max_width'] = int(mw)
    # --- torso / leg split: row fraction of cloth+metal (torso + tunic) vs
    # leather/skin/fixed (legs/boots).  The tunic skirt bottom is the lowest row
    # in the lower 65% where cloth+metal blocks are the majority of the row.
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
    # hip/waist row = widest row in the mid-lower band (below shoulders)
    mid = [(y, w) for y, w in widths if top + int(0.35 * bh) <= y <= top + int(0.65 * bh)]
    hip_row = max(mid, key=lambda t: t[1])[0] if mid else top + int(0.5 * bh)
    out['legs'] = {
        'skirt_bottom_anchor_rel': skirt_bottom + 1 - cy,
        'visible_leg_height': leg_vis,
        'visible_leg_frac_of_body': round(leg_vis / bh, 3),
        'hip_row_anchor_rel': hip_row - cy,
        'hip_to_sole_height': bot - hip_row + 1,
        'hip_to_sole_frac_of_body': round((bot - hip_row + 1) / bh, 3),
    }
    # --- weapon layer geometry
    wy, wx = np.where(wpn_m)
    if len(wy):
        out['weapon'] = {
            'area': int(wpn_m.sum()),
            'bbox_anchor_rel': [int(wx.min()) - ox, int(wy.min()) - oy,
                                int(wx.max()) + 1 - ox, int(wy.max()) + 1 - oy],
            'size': [int(wx.max() - wx.min() + 1), int(wy.max() - wy.min() + 1)],
            'centroid_anchor_rel': [round(float(wx.mean() + 0.5 - ox), 2),
                                    round(float(wy.mean() + 0.5 - oy), 2)],
        }
    # --- held vs airborne separation (weapon-body min gap)
    if anim_name == 'attack_slash':
        out['phase'] = 'held' if k in HELD_ATTACK else 'airborne'
    else:
        out['phase'] = 'held'
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=str(Path.home() / 'hd-exp/sprite-pilot/blender-3d-v2/source_measurements.json'))
    args = ap.parse_args()

    manifest = json.loads((SAMPLES / 'manifest.json').read_text())
    rth, rt_values, rt_info = st.load_runtime_lut()
    traj = json.loads((REPO / 'pipeline/experiments/sprite-anim-study-trajectory.json').read_text())

    res = {
        'creature': 'human_fighter_axe',
        'palette': {'name': 'hmf_l', 'values': rt_values,
                    'portcolr_hmf_l': rt_info.get('portcolr_hmf_l'),
                    'range_names': RANGE_NAMES,
                    'ramps': {n: [list(int(c) for c in rth[4 + 12 * i + j]) for j in range(12)]
                              for i, n in enumerate(RANGE_NAMES)}},
        'actions': {},
        'block_counts': {},
        'block_tone_stats': {},
    }
    agg_blocks = {}
    all_frames = []
    for action, anim_name, N in ACTIONS:
        res['actions'][action] = {}
        for d in DIRS:
            frames = []
            for k in range(N):
                mf = measure_frame(manifest, anim_name, d, k, rth)
                frames.append(mf)
                all_frames.append((action, d, k, mf))
                for b, n in mf.get('block_counts', {}).items():
                    agg_blocks[b] = agg_blocks.get(b, 0) + n
            res['actions'][action][str(d)] = {
                'compass': COMPASS[d],
                'frames': frames,
            }
    res['block_counts'] = agg_blocks
    total_solid = sum(agg_blocks.values())
    res['block_shares'] = {b: round(n / total_solid, 4) for b, n in agg_blocks.items()}
    # per-action block totals
    res['block_counts_by_action'] = {}
    for action, anim_name, N in ACTIONS:
        c = {}
        for d in DIRS:
            for fr in res['actions'][action][str(d)]['frames']:
                for b, n in fr.get('block_counts', {}).items():
                    c[b] = c.get(b, 0) + n
        res['block_counts_by_action'][action] = c

    # source composite pixel RGB under the runtime hmf_l LUT -> mean colour and
    # quantised-tone histogram per semantic block (tells the modeller what each
    # block actually looks like; used to pick the v2 material base colours)
    tone = {}
    for action, anim_name, N in ACTIONS:
        layers = st.cycles_for(manifest, anim_name, anim_name)
        for d in DIRS:
            bounds = st.canvas_bounds(layers, d)
            for k in range(N):
                idx, bm, wm, sm, ox, oy = st.composite_frame(layers, d, k, bounds)
                bl = sp.human_block_ids(idx)
                for b in range(2, 10):
                    m = (bl == b) & (idx > 1)
                    if not m.any():
                        continue
                    rgb = rth[idx[m]].astype(np.float64)
                    t = tone.setdefault(BLOCK_LABELS[b], {'n': 0, 'sum': np.zeros(3), 'hist': {}})
                    t['n'] += int(m.sum())
                    t['sum'] += rgb.sum(axis=0)
                    for i in np.unique(idx[m]):
                        t['hist'][int(i)] = t['hist'].get(int(i), 0) + int((idx[m] == i).sum())
    for b, t in tone.items():
        mean = t['sum'] / max(t['n'], 1)
        hist = sorted(t['hist'].items(), key=lambda kv: -kv[1])[:8]
        res['block_tone_stats'][b] = {
            'px': t['n'],
            'mean_rgb': [round(float(x), 1) for x in mean],
            'top_indices': [[int(i), int(n), [int(c) for c in rth[i]]] for i, n in hist],
        }

    # summary proportions over all body frames (and per direction)
    def summarize(frames):
        hs = [f['body']['height'] for f in frames if 'body' in f]
        ws = [f['body']['width'] for f in frames if 'body' in f]
        heads = [f['head'] for f in frames if 'head' in f]
        sh = [f['shoulder'] for f in frames if 'shoulder' in f]
        lg = [f['legs'] for f in frames if 'legs' in f]
        return {
            'frames': len(hs),
            'body_height_px_mean': round(float(np.mean(hs)), 2),
            'body_height_px_range': [int(np.min(hs)), int(np.max(hs))],
            'body_width_px_mean': round(float(np.mean(ws)), 2),
            'head_height_px_mean': round(float(np.mean([h['height'] for h in heads])), 2),
            'head_width_px_mean': round(float(np.mean([h['width'] for h in heads])), 2),
            'head_height_frac_of_body_mean': round(float(np.mean([h['height_frac_of_body'] for h in heads])), 3),
            'head_width_frac_of_body_mean': round(float(np.mean([h['width_frac_of_body'] for h in heads])), 3),
            'face_skin_px_mean': [round(float(np.mean([h['face_skin_width'] for h in heads])), 2),
                                  round(float(np.mean([h['face_skin_height'] for h in heads])), 2)],
            'shoulder_max_width_px_mean': round(float(np.mean([s['max_width'] for s in sh])), 2),
            'shoulder_width_frac_of_body_mean': round(float(np.mean([s['frac_of_body_height'] for s in sh])), 3),
            'metal_row_width_px_mean': round(float(np.mean([s.get('metal_row_max_width', 0) for s in sh])), 2),
            'leg_visible_height_px_mean': round(float(np.mean([l['visible_leg_height'] for l in lg])), 2),
            'leg_visible_frac_of_body_mean': round(float(np.mean([l['visible_leg_frac_of_body'] for l in lg])), 3),
            'hip_to_sole_frac_of_body_mean': round(float(np.mean([l['hip_to_sole_frac_of_body'] for l in lg])), 3),
            'bottom_below_anchor_px_mean': round(float(np.mean(
                [f['body']['bottom_anchor_rel'] for f in frames if 'body' in f])), 2),
            'top_above_anchor_px_mean': round(float(np.mean(
                [f['body']['top_anchor_rel'] for f in frames if 'body' in f])), 2),
        }

    res['summary_all'] = summarize([f[3] for f in all_frames])
    res['summary_by_direction'] = {}
    for d in DIRS:
        res['summary_by_direction'][str(d)] = summarize(
            [f[3] for f in all_frames if f[1] == d])
    # weapon dimensions held vs airborne (from trajectory + masks)
    wpn = {}
    for action, anim_name, N in ACTIONS:
        td = [a for a in traj['actions'][action]['dirs']]
        held_sz, air_sz, held_len, air_len = [], [], [], []
        for d in DIRS:
            frs = res['actions'][action][str(d)]['frames']
            for k, fr in enumerate(frs):
                if 'weapon' not in fr:
                    continue
                w = td[d]['frames'][k].get('weapon') if d < len(td) else None
                if w is None:
                    continue
                length = max(fr['weapon']['size'])
                if fr['phase'] == 'held':
                    held_sz.append(fr['weapon']['size'])
                    held_len.append(length)
                else:
                    air_sz.append(fr['weapon']['size'])
                    air_len.append(length)
        wpn[action] = {
            'held_frames': len(held_len),
            'held_bbox_max_dim_px_mean': round(float(np.mean(held_len)), 2) if held_len else None,
            'held_bbox_max_dim_px_range': [int(np.min(held_len)), int(np.max(held_len))] if held_len else None,
            'held_area_px_mean': round(float(np.mean(
                [np.prod(s) for s in held_sz])), 2) if held_sz else None,
            'airborne_frames': len(air_len),
            'airborne_bbox_max_dim_px_mean': round(float(np.mean(air_len)), 2) if air_len else None,
            'airborne_bbox_max_dim_px_range': [int(np.min(air_len)), int(np.max(air_len))] if air_len else None,
        }
    res['weapon_dims'] = wpn
    res['weapon_axis_held_vs_air'] = {}
    for action in ('walk', 'attack'):
        dirs = traj['actions'][action]['dirs']
        for d in DIRS:
            frames = dirs[d]['frames']
            vals = []
            for k, fr in enumerate(frames):
                w = fr.get('weapon')
                if w and w.get('axis_deg') is not None:
                    vals.append(round(float(w['axis_deg']), 1))
            res['weapon_axis_held_vs_air'][f'{action}_d{d}'] = vals

    out_path = Path(args.out).expanduser()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(res, indent=1))
    print('wrote', out_path)
    print(json.dumps({k: res[k] for k in ('block_counts', 'block_shares', 'summary_all', 'weapon_dims')}, indent=1))
    print('block_tone_stats', json.dumps(res['block_tone_stats'], indent=1))


if __name__ == '__main__':
    main()
