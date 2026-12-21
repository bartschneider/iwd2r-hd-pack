#!/usr/bin/env python3
"""Study the source human_fighter_axe animation: composite body + weapon
layers correctly (frame top-left = (-center_x, -center_y)) for walk and
attack_slash in all 9 BAM directions, emit review sheets and per-frame
weapon/body trajectory metrics.

Text/code only in git; images go to pack/review/sprite-pilot-1/anim-study/
and scratch stays under ~/hd-exp/sprite-pilot/anim-study/.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

_HERE = Path(__file__).resolve().parent


def _find_repo():
    cands = [_HERE.parent, _HERE, Path.home() / 'source/iwd2r-hd-pack-worktrees/s40a',
             Path.home() / 'source/iwd2r-hd-pack']
    for c in cands:
        if (c / 'pipeline/sprite_gen_head.py').exists():
            return c
    raise SystemExit('cannot locate iwd2r-hd-pack repo')


REPO = _find_repo()
sys.path.insert(0, str(REPO / 'pipeline'))
import sprite_gen_head as gh  # noqa: E402
import sprite_gen_head_flux3 as g3  # noqa: E402
import sprite_face as sf  # noqa: E402

SAMPLES = Path.home() / 'hd-exp/sprite-pilot/samples/human_fighter_axe'
GAME = Path.home() / '.local/share/iwd2r/game'
SCRATCH = Path.home() / 'hd-exp/sprite-pilot/anim-study'
BG = (84, 84, 84)
MARGIN = 2

ACTIONS = [('walk', 'walk', 10), ('attack', 'attack_slash', 14)]
COMPASS = ['S', 'SSW', 'SW', 'SWW', 'W', 'NWW', 'NW', 'NNW', 'N']


def font(size=12):
    for c in ['/System/Library/Fonts/Supplemental/Arial.ttf',
              '/System/Library/Fonts/Helvetica.ttc']:
        if Path(c).exists():
            try:
                return ImageFont.truetype(c, size)
            except OSError:
                pass
    try:
        return ImageFont.load_default(size=size)
    except Exception:
        return ImageFont.load_default()


def cycles_for(manifest, anim_name, action_slash):
    anim = [a for a in manifest['animations'] if a['name'] == anim_name][0]
    layers = anim['layers']  # body first, weapon second (engine draw order)
    return layers


def get_cycle(layer, d):
    return [c for c in layer['cycles'] if c['cycle'] == d][0]


def load_idx(path, w, h):
    a = np.frombuffer(Path(path).read_bytes(), np.uint8)
    assert a.size == w * h, (path, a.size, w, h)
    return a.reshape(h, w)


def canvas_bounds(layers, d):
    """Union of body + weapon union_canvas, padded, in anchor-relative coords."""
    l = t = 10**9
    r = b = -10**9
    for L in layers:
        c = get_cycle(L, d)
        uc = c['union_canvas']
        l = min(l, uc['left']); t = min(t, uc['top'])
        r = max(r, uc['right']); b = max(b, uc['bottom'])
    l -= MARGIN; t -= MARGIN; r += MARGIN; b += MARGIN
    return l, t, r, b


def composite_frame(layers, d, k, bounds):
    """Return (idx_map, body_mask, weapon_mask, shadow_mask) on anchor canvas.

    Draw order: layers in manifest order (body then weapon), later over earlier.
    Index 0 transparent, index 1 shadow (kept opaque); weapon pixels may
    overwrite body pixels (weapon over body).
    """
    l, t, r, b = bounds
    W, H = r - l, b - t
    ox, oy = -l, -t  # anchor position in canvas
    idx = np.zeros((H, W), np.uint8)
    body_m = np.zeros((H, W), bool)
    wpn_m = np.zeros((H, W), bool)
    shadow_m = np.zeros((H, W), bool)
    for L in layers:
        c = get_cycle(L, d)
        fr = c['frames'][k]
        if fr.get('all_transparent') or fr.get('placeholder_1x1'):
            continue
        li = load_idx(SAMPLES / fr['idx'], fr['width'], fr['height'])
        bx = ox - fr['center_x']
        by = oy - fr['center_y']
        x0 = max(0, bx); x1 = min(W, bx + fr['width'])
        y0 = max(0, by); y1 = min(H, by + fr['height'])
        if x1 <= x0 or y1 <= y0:
            continue
        sub = idx[y0:y1, x0:x1]
        lsub = li[y0 - by:y1 - by, x0 - bx:x1 - bx]
        m = lsub != 0
        sub[m] = lsub[m]
        sh = lsub == 1
        shadow_sub = shadow_m[y0:y1, x0:x1]
        shadow_sub[sh] = True
        mm = (lsub > 1)
        if L['role'] == 'body':
            bm = body_m[y0:y1, x0:x1]
            bm[mm] = True
        else:
            wm = wpn_m[y0:y1, x0:x1]
            wm[mm] = True
            bm = body_m[y0:y1, x0:x1]
            bm[mm] = False  # weapon overwrites any body pixel it covers
    return idx, body_m, wpn_m, shadow_m, ox, oy


def render_idx(idx, rth, bg=BG):
    rgb = np.empty(idx.shape + (3,), np.uint8)
    rgb[...] = bg
    a = idx != 0
    rgb[a] = rth[idx[a]].astype(np.uint8)
    return rgb


def stats(mask, ox, oy):
    ys, xs = np.where(mask)
    if len(xs) == 0:
        return None
    cx = xs.mean() + 0.5 - ox
    cy = ys.mean() + 0.5 - oy
    x0, x1 = xs.min() - ox, xs.max() + 1 - ox
    y0, y1 = ys.min() - oy, ys.max() + 1 - oy
    out = {
        'centroid': [round(float(cx), 1), round(float(cy), 1)],
        'bbox': [int(x0), int(y0), int(x1), int(y1)],
        'size': [int(x1 - x0), int(y1 - y0)],
        'px': int(len(xs)),
    }
    if len(xs) >= 3:
        d = np.stack([xs + 0.5, ys + 0.5], 1).astype(np.float64)
        d -= d.mean(0)
        cov = d.T @ d / len(d)
        w, v = np.linalg.eigh(cov)
        major = v[:, np.argmax(w)]
        ang = math.degrees(math.atan2(major[1], major[0])) % 180.0
        # length/thickness (approx 4*sqrt lambda = full extent along axes for uniform bar)
        out['axis_deg'] = round(float(ang), 1)
        out['major_len'] = round(float(4 * math.sqrt(max(w[1], 0))), 1)
        out['minor_len'] = round(float(4 * math.sqrt(max(w[0], 1e-9))), 1)
        out['aspect'] = round(float(math.sqrt(max(w[1], 1e-9) / max(w[0], 1e-9))), 2)
    return out


def min_gap(a_mask, b_mask):
    """Nearest euclidean distance (px) between opaque pixels of two masks."""
    ya, xa = np.where(a_mask)
    yb, xb = np.where(b_mask)
    if len(xa) == 0 or len(xb) == 0:
        return None
    if len(xa) * len(xb) <= 4_000_000:
        d = np.sqrt(((xa[:, None] - xb[None, :]) ** 2 + (ya[:, None] - yb[None, :]) ** 2).min(1)).min()
        return round(float(d), 2)
    # fallback coarse
    da = np.full(a_mask.shape, 1e9, np.float64)
    pa = np.stack([xa, ya], 1)
    pb = np.stack([xb, yb], 1)
    best = 1e9
    for i in range(0, len(pa), 2000):
        d = np.sqrt(((pa[i:i + 2000, None, :] - pb[None, :, :]) ** 2).sum(-1)).min()
        best = min(best, d)
    return round(float(best), 2)


def analyze(action, slash, N, layers, direction_sheets=False):
    out = []
    for d in range(9):
        bounds = canvas_bounds(layers, d)
        l, t, r, b = bounds
        frames = []
        for k in range(N):
            idx, body_m, wpn_m, sh_m, ox, oy = composite_frame(layers, d, k, bounds)
            rec = {
                'frame': k,
                'body': stats(body_m, ox, oy),
                'weapon': stats(wpn_m, ox, oy),
                'shadow_px': int(sh_m.sum()),
                'weapon_body_gap': min_gap(wpn_m, body_m) if wpn_m.any() and body_m.any() else None,
            }
            frames.append(rec)
        out.append({
            'dir': d, 'compass': COMPASS[d],
            'bounds_anchor_rel': [l, t, r, b],
            'canvas_size': [r - l, b - t], 'anchor_in_canvas': [ox, oy],
            'frames': frames,
        })
    return out


def build_sheets(action, slash, N, layers, rth, out_dir, scratch_dir, zoom=4):
    font_title = font(20)
    font_lab = font(14)
    font_fr = font(13)
    problems = []
    rows = []
    maxw = maxh = 0
    for d in range(9):
        bounds = canvas_bounds(layers, d)
        l, t, r, b = bounds
        W, H = r - l, b - t
        cells = []
        for k in range(N):
            idx, body_m, wpn_m, sh_m, ox, oy = composite_frame(layers, d, k, bounds)
            rgb = render_idx(idx, rth, BG)
            im = Image.fromarray(rgb).resize((W * zoom, H * zoom), Image.NEAREST)
            cells.append(im)
        rows.append((d, cells))
        maxw = max(maxw, W * zoom)
        maxh = max(maxh, H * zoom)
        # scratch per-dir strip for close inspection
        pad = 6
        strip_w = 90 + N * (W * zoom + pad) + pad
        strip = Image.new('RGB', (strip_w, H * zoom + 46), (28, 28, 28))
        dr = ImageDraw.Draw(strip)
        dr.text((6, 4), f'{action} dir{d} ({COMPASS[d]}) x{zoom} runtime hmf_l; body+weapon at anchor', fill=(255, 255, 255), font=font_lab)
        for k in range(N):
            x = 90 + pad + k * (W * zoom + pad)
            dr.text((x + 2, 26), f'f{k:02d}', fill=(230, 230, 230), font=font_fr)
            strip.paste(cells[k], (x, 44))
        sd = scratch_dir / 'dir_sheets'
        sd.mkdir(parents=True, exist_ok=True)
        strip.save(sd / f'{action}_dir{d}_{COMPASS[d]}.png', optimize=True)

    # full 9-row sheet
    pad = 6
    lab_w = 120
    title_h = 40
    col_h = 20
    W = lab_w + N * (maxw + pad) + pad
    H = title_h + col_h + 9 * (maxh + pad) + pad
    sheet = Image.new('RGB', (W, H), (28, 28, 28))
    dr = ImageDraw.Draw(sheet)
    dr.text((8, 6), f'human_fighter_axe — {action} (source 1x, body + weapon composited at anchor, runtime hmf_l, x{zoom}, neutral bg)',
            fill=(255, 255, 255), font=font_title)
    for k in range(N):
        x = lab_w + pad + k * (maxw + pad)
        dr.text((x + 4, title_h + 2), f'f{k:02d}', fill=(235, 235, 235), font=font_fr)
    for i, (d, cells) in enumerate(rows):
        y = title_h + col_h + i * (maxh + pad)
        dr.text((8, y + maxh // 2 - 20), f'dir{d}', fill=(255, 255, 255), font=font_lab)
        dr.text((8, y + maxh // 2 - 2), f'{COMPASS[d]}', fill=(200, 200, 200), font=font_lab)
        for k, im in enumerate(cells):
            x = lab_w + pad + k * (maxw + pad) + (maxw - im.width) // 2
            yy = y + (maxh - im.height) // 2
            sheet.paste(im, (x, yy))
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f'{action}_composite_all_dirs_x{zoom}.png'
    sheet.save(path, optimize=True)
    return path


def load_runtime_lut():
    key_pal = None
    import sprite_palette as sp
    pal = SAMPLES / 'palettes' / 'CDMB1G11.pal'
    raw = pal.read_bytes()
    # BAM palette 256 x (B,G,R,reserved); reuse gh.load_runtime_palette
    kp = np.frombuffer(raw, np.uint8).reshape(256, 4)
    key_palette = kp[:, [2, 1, 0]]
    rth, values, info = gh.load_runtime_palette(key_palette, GAME)
    return rth, values, info


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--pack-review-dir', default=str(REPO / 'pack/review/sprite-pilot-1/anim-study'))
    ap.add_argument('--zoom', type=int, default=4)
    ap.add_argument('--metrics-out', default=str(SCRATCH / 'source_trajectory.json'))
    args = ap.parse_args()

    manifest = json.loads((SAMPLES / 'manifest.json').read_text())
    rth, values, rinfo = load_runtime_lut()
    print('runtime palette', values, rinfo.get('portcolr_hmf_l'))

    all_metrics = {'creature': 'human_fighter_axe', 'sampling': 'source 1x frames from manifest',
                   'palette': {'name': 'hmf_l', 'values': values},
                   'draw_rule': 'frame top-left = (anchor_x - center_x, anchor_y - center_y); weapon over body; index 0 transparent, index 1 shadow kept opaque',
                   'actions': {}}
    out_dir = Path(args.pack_review_dir)
    for action, slash, N in ACTIONS:
        layers = cycles_for(manifest, slash, slash)
        print('==', action, [L['resource'] for L in layers], [L['role'] for L in layers])
        metrics = analyze(action, slash, N, layers)
        all_metrics['actions'][action] = {
            'bam_sequence': slash,
            'layers': [{'resource': L['resource'], 'role': L['role']} for L in layers],
            'frame_count': N,
            'dirs': metrics,
        }
        p = build_sheets(action, slash, N, layers, rth, out_dir, SCRATCH, zoom=args.zoom)
        print('sheet', p)
        # print S and W trajectories
        for d in (0, 2, 4, 8):
            print(f'-- dir{d} ({COMPASS[d]})')
            for fr in metrics[d]['frames']:
                w = fr['weapon']; b = fr['body']
                if w is None:
                    print(f"  f{fr['frame']:02d} wpn NONE (all-transparent) | body c={b['centroid']} size={b['size']}")
                    continue
                print(f"  f{fr['frame']:02d} wpn c={w['centroid']} size={w['size']} axis={w.get('axis_deg')} aspect={w.get('aspect')} px={w['px']} gap={fr['weapon_body_gap']} sh={fr['shadow_px']} | body c={b['centroid']} size={b['size']}")
    Path(args.metrics_out).write_text(json.dumps(all_metrics, indent=1))
    print('wrote', args.metrics_out)


if __name__ == '__main__':
    main()
