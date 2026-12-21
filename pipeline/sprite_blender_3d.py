#!/usr/bin/env python3
"""Sprite pilot — 3D re-render route (Blender) post-process / evaluation.

Takes the 512x512 RGBA renders produced by
pipeline/blender/sprite_blender_3d.py (9 BAM directions x walk 10 + attack 14
frames, transparent film, flat Workbench material colours), downscales every
frame with the PR #18 `g_1x_mode` route (palette-first hi-res semantic-block
quantisation -> modal runtime `hmf_l` index per 1x logical pixel, hard >50 %
coverage -> NEAREST x4) and aligns it to the source sprite cell with a SINGLE
canonical camera-derived scale (fixed for all frames and directions):

  render_px_per_source_px = world_per_source_px / world_per_render_px
                          = 0.0300 / (4.05 / 512) = 3.792

so the 512 render is cropped to the source 1x union canvas region (anchor at
render pixel (256, 355) -> source anchor corner) and pooled 1:1 into the
source canvas logical grid.  No per-frame rescale: the 3D camera is fixed and
the pose changes the silhouette the way a real camera would.

Semantic block map on the hi-res render: black shadow geometry -> palette
index 1; body pixels -> g3.semantic_blocks (skin / metal / leather / cloth /
hair) -> nearest-within-block runtime `hmf_l` entry (CIE Lab KD-tree, same
quantiser as PR #17/#18); verified every frame with g3.verify_frame
(membership / transparent / shadow / 7-range SetRange emulation).

Evaluation: silhouette IoU vs the source composite (body + weapon, non-shadow)
on the source canvas for all 216 frames, centroid error, scale/area, detached
component count, palette violations, render cost.  Review sheets
(source composite | 3D render RGBA | downscaled x4) at 1x / 1.5x / x4,
all-dirs x4 overview sheets, APNG/GIF of walk + attack.

Text/code + review sheets only in git; renders, per-frame assets and scratch
metrics live under ~/hd-exp/sprite-pilot/blender-3d/.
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

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import sprite_anim_study as st
import sprite_downscale_style as ds
import sprite_gen_head_flux3 as g3
import sprite_palette as sp

COMPASS = st.COMPASS
ACTIONS = [('walk', 'walk', 10), ('attack', 'attack_slash', 14)]
DIRS_ALL = list(range(9))
DIRS_STRIP_ZOOMS = {0, 2, 4, 8}
BG = (84, 84, 84)
SHEET_BG = (28, 28, 28)
DURATION_MS = 120  # preview convention only (not source timing)

DEFAULT_SCRATCH = Path.home() / 'hd-exp/sprite-pilot/blender-3d'
DEFAULT_PACK_REVIEW = REPO / 'pack/review/sprite-pilot-1/blender-3d'
DEFAULT_SAMPLES = Path.home() / 'hd-exp/sprite-pilot/samples/human_fighter_axe'
DEFAULT_GAME = Path.home() / '.local/share/iwd2r/game'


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


def extract_render_patch(img, rx0, ry0, fw, fh):
    H, W = img.shape[:2]
    out = np.zeros((fh, fw, 4), np.uint8)
    x0, y0 = max(0, rx0), max(0, ry0)
    x1, y1 = min(W, rx0 + fw), min(H, ry0 + fh)
    if x1 > x0 and y1 > y0:
        out[y0 - ry0:y1 - ry0, x0 - rx0:x1 - rx0] = img[y0:y1, x0:x1]
    return out


def coverage_mask(mask_hi, nw, nh):
    fh, fw = mask_hi.shape
    nb = nw * nh
    bins = ds._target_bins(fh, fw, nw, nh)
    fg = bins[mask_hi.ravel()]
    tot = np.bincount(bins, minlength=nb)
    fgc = np.bincount(fg, minlength=nb)
    cov = fgc / np.maximum(tot, 1)
    return (cov > 0.5).reshape(nh, nw)


def downscale_render(render_img, cam, W, H, nw=None, nh=None, quant=None, rth=None):
    """Crop the 512 RGBA render to the source canvas region with the canonical
    camera-derived scale and run the g_1x_mode downscale.  Returns dict with
    the 1x logical index map, masks, hi-res patch and block/quant info."""
    nw = W if nw is None else nw
    nh = H if nh is None else nh
    s_r = cam['render_px_per_source_px']
    ax, ay = cam['anchor_px_expected'][0], cam['anchor_px_expected'][1]
    ox, oy = cam['anchor_in_canvas']
    shift_y = cam.get('anchor_shift_y_src', 0.0)
    rx0 = int(round(ax - ox * s_r))
    ry0 = int(round(ay - (oy + shift_y) * s_r))
    fw = int(round(W * s_r))
    fh = int(round(H * s_r))
    patch = extract_render_patch(render_img, rx0, ry0, fw, fh)
    alpha = patch[..., 3] > 127
    rgb = patch[..., :3].astype(np.float32)
    mx = rgb.max(axis=2)
    shadow_hi = alpha & (mx <= 16)
    body_hi = alpha & (~shadow_hi)
    # hi-res semantic block map + nearest-within-block runtime quantise on body
    bmap_hi = g3.semantic_blocks(rgb, body_hi)
    q_hi = quant.quantize(bmap_hi, rgb, body_hi)
    qb, mask_b = ds.pool_mode_indices(q_hi, body_hi, nw, nh)
    mask_sh = coverage_mask(shadow_hi, nw, nh) & (~mask_b)
    q1 = np.zeros((nh, nw), np.uint8)
    q1[mask_b] = qb[mask_b]
    q1[mask_sh] = 1
    bmap = np.zeros((nh, nw), np.uint8)
    if mask_b.any():
        bmap[mask_b] = sp.human_block_ids(q1)[mask_b]
    bmap[mask_sh] = 1
    # clipping: hi-res foreground outside the source canvas crop
    full_alpha = render_img[..., 3] > 127
    inside = np.zeros(full_alpha.shape, bool)
    x0, y0 = max(0, rx0), max(0, ry0)
    x1, y1 = min(render_img.shape[1], rx0 + fw), min(render_img.shape[0], ry0 + fh)
    if x1 > x0 and y1 > y0:
        inside[y0:y1, x0:x1] = True
    clipped_hi = int((full_alpha & ~inside).sum())
    return {
        'q1': q1, 'bmap': bmap, 'mask_body': mask_b, 'mask_shadow': mask_sh,
        'patch': patch, 'rgb_hi': rgb, 'shadow_hi': shadow_hi, 'body_hi': body_hi,
        'clipped_hi_px': clipped_hi,
        'hi_semantic_blocks': {int(b): int((bmap_hi[body_hi] == b).sum())
                               for b in np.unique(bmap_hi[body_hi])},
    }


def calibrate_dir_scales(meta, body_dir, traj, dirs):
    """Per-direction canonical scale: make the mean rendered body-only
    silhouette height equal the mean source body-layer bbox height across all
    frames of both clips for that direction."""
    cam = meta['camera']
    s_r_base = cam['world_per_source_px'] / cam['world_per_render_px']
    out = {}
    for d in dirs:
        src_h = []
        for a in ('walk', 'attack'):
            for fr in traj['actions'][a]['dirs'][d]['frames']:
                src_h.append(float(fr['body']['size'][1]))
        gen_h = []
        for action, _slash, N in ACTIONS:
            for k in range(N):
                p = body_dir / f'{action}_dir{d}_f{k:02d}.png'
                im = np.asarray(Image.open(p).convert('RGBA'), np.uint8)
                ys, xs = np.where(im[..., 3] > 127)
                if len(ys):
                    gen_h.append(float(ys.max() - ys.min() + 1))
        t_src = float(np.mean(src_h))
        h_r = float(np.mean(gen_h))
        h_base = h_r / s_r_base
        m = h_base / t_src
        out[d] = {
            'source_body_height_px_mean': round(t_src, 2),
            'rendered_body_height_render_px_mean': round(h_r, 2),
            'rendered_body_height_base_source_px': round(h_base, 2),
            'dir_scale': round(m, 4),
            'world_per_source_px': round(cam['world_per_source_px'] * m, 5),
            'render_px_per_source_px': round(s_r_base * m, 4),
        }
    return out


def silhouette_stats(q1):
    m = q1 > 1
    ys, xs = np.where(m)
    if len(xs) == 0:
        return {'area': 0, 'centroid': None, 'bbox': None}
    cx = float(xs.mean() + 0.5)
    cy = float(ys.mean() + 0.5)
    bbox = [int(xs.min()), int(ys.min()), int(xs.max() + 1), int(ys.max() + 1)]
    lab, n = ndimage.label(m, structure=np.ones((3, 3), int))
    sizes = ndimage.sum(m, lab, range(1, n + 1)) if n else np.array([])
    return {'area': int(len(xs)), 'centroid': [round(cx, 2), round(cy, 2)],
            'bbox': bbox, 'components': int(n),
            'detached_components': int(max(0, n - 1)),
            'largest_component_px': int(sizes.max()) if n else 0}


def source_composite_for(layers, d, k, bounds, rth):
    idx, body_m, wpn_m, sh_m, ox, oy = st.composite_frame(layers, d, k, bounds)
    m = (idx > 1)
    ys, xs = np.where(m)
    area = int(len(xs))
    if area:
        cx = float(xs.mean() + 0.5 - ox)
        cy = float(ys.mean() + 0.5 - oy)
        bbox = [int(xs.min() - ox), int(ys.min() - oy),
                int(xs.max() + 1 - ox), int(ys.max() + 1 - oy)]
        stats = {'area': area, 'centroid': [round(cx, 2), round(cy, 2)], 'bbox': bbox}
    else:
        stats = {'area': 0, 'centroid': None, 'bbox': None}
    return idx, m, stats


def composite_on_grey(arr_rgb, arr_alpha, bg=BG):
    out = np.empty(arr_rgb.shape[:2] + (3,), np.uint8)
    out[...] = bg
    m = arr_alpha
    out[m] = arr_rgb[m]
    return out


def idx_rgb(q, rth, bg=BG, upscale=1):
    rgb = np.empty(q.shape + (3,), np.uint8)
    rgb[...] = bg
    m = q != 0
    rgb[m] = rth[q[m]].astype(np.uint8)
    if upscale > 1:
        rgb = np.repeat(np.repeat(rgb, upscale, axis=0), upscale, axis=1)
    return rgb


def patch_on_grey_rgb(patch, target_w, target_h, resample=Image.LANCZOS):
    a = patch[..., 3].astype(np.float32) / 255.0
    rgb = patch[..., :3].astype(np.float32)
    comp = rgb * a[..., None] + np.array(BG, np.float32)[None, None, :] * (1.0 - a[..., None])
    im = Image.fromarray(np.clip(comp, 0, 255).astype(np.uint8), 'RGB')
    if im.size != (target_w, target_h):
        im = im.resize((target_w, target_h), resample)
    return np.asarray(im)


def build_strip(action, slash, N, d, W, H, layers, bounds, ox, oy,
                frames_data, rth, zoom, out_path):
    """Rows: source composite | 3D render RGBA | downscaled (g_1x_mode x4)."""
    if zoom == 4:
        tw, th = W * 4, H * 4
        src_up, ds_up = 4, 4
    else:
        tw, th = max(1, int(round(W * zoom))), max(1, int(round(H * zoom)))
        src_up, ds_up = 1, 1
    pad = 6
    lab_w = 214
    title_h = 42
    head_h = 18
    cell_w, cell_h = tw, th
    sheet_w = lab_w + N * (cell_w + pad) + pad
    sheet_h = title_h + head_h + 3 * (cell_h + pad) + pad
    f_title, f_lab, f_small = font(15), font(12), font(11)

    def fit(arr, mode):
        im = Image.fromarray(arr, 'RGB')
        if im.size != (tw, th):
            if mode == 'nearest':
                im = im.resize((tw, th), Image.NEAREST)
            else:
                # resize RGB with LANCZOS only for the raw 3D render preview
                im = im.resize((tw, th), Image.LANCZOS)
        return im

    rows = [('source composite', []), ('3D render RGBA (Blender)', []),
            ('downscaled + hmf_l (g_1x_mode)', [])]
    for k in range(N):
        fd = frames_data[k]
        idx, _, _, _, _, _ = st.composite_frame(layers, d, k, bounds)
        src_rgb = idx_rgb(idx, rth, BG, upscale=src_up)
        rows[0][1].append(fit(src_rgb, 'nearest'))
        # raw 3D render RGBA preview: the hi-res crop resized to this zoom
        rows[1][1].append(fit(patch_on_grey_rgb(fd['patch'], tw, th, Image.NEAREST), 'raw'))
        ds_rgb = idx_rgb(fd['q1'], rth, BG, upscale=ds_up)
        rows[2][1].append(fit(ds_rgb, 'nearest'))

    sheet = Image.new('RGB', (sheet_w, sheet_h), SHEET_BG)
    dr = ImageDraw.Draw(sheet)
    dr.text((8, 5), f'human_fighter_axe — {action} dir{d} ({COMPASS[d]}) — zoom {zoom}x — '
                    f'source composite | 3D render RGBA | downscaled hmf_l (g_1x_mode)',
            fill=(255, 255, 255), font=f_title)
    for k in range(N):
        x = lab_w + pad + k * (cell_w + pad)
        dr.text((x + 3, title_h), f'f{k:02d}', fill=(230, 230, 230), font=f_small)
    for ri, (label, ims) in enumerate(rows):
        y = title_h + head_h + ri * (cell_h + pad)
        dr.text((8, y + 6), label, fill=(255, 255, 255), font=f_lab)
        for k, im in enumerate(ims):
            x = lab_w + pad + k * (cell_w + pad)
            sheet.paste(im, (x, y))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, optimize=True)
    return out_path


def build_all_dirs_sheet(action, N, dir_bounds, frames_by_dir, rth, out_path):
    """Downscaled x4 overview: rows = 9 directions, columns = frames."""
    cell_w = max(b[1] for b in dir_bounds.values()) * 4
    cell_h = max(b[2] for b in dir_bounds.values()) * 4
    pad, lab_w, title_h, head_h = 6, 96, 40, 18
    W = lab_w + N * (cell_w + pad) + pad
    H = title_h + head_h + 9 * (cell_h + pad) + pad
    sheet = Image.new('RGB', (W, H), SHEET_BG)
    dr = ImageDraw.Draw(sheet)
    dr.text((8, 6), f'human_fighter_axe — {action} — 3D re-render Blender downscaled to x4 '
                    f'(runtime hmf_l, g_1x_mode) — all 9 BAM directions',
            fill=(255, 255, 255), font=font(15))
    f_small, f_lab = font(11), font(12)
    for k in range(N):
        dr.text((lab_w + pad + k * (cell_w + pad) + 4, title_h), f'f{k:02d}',
                fill=(235, 235, 235), font=f_small)
    for d in range(9):
        y = title_h + head_h + d * (cell_h + pad)
        dr.text((8, y + cell_h // 2 - 14), f'dir{d}', fill=(255, 255, 255), font=f_lab)
        dr.text((8, y + cell_h // 2 + 2), COMPASS[d], fill=(200, 200, 200), font=f_lab)
        for k in range(N):
            fd = frames_by_dir[d][k]
            rgb = idx_rgb(fd['q1'], rth, BG, upscale=4)
            im = Image.fromarray(rgb, 'RGB')
            x = lab_w + pad + k * (cell_w + pad) + (cell_w - im.width) // 2
            yy = y + (cell_h - im.height) // 2
            sheet.paste(im, (x, yy))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, optimize=True)
    return out_path


def build_animation(action, N, d, W, H, layers, bounds, frames_data, rth, out_png, out_gif):
    zoom = 2
    tw, th = W * zoom, H * zoom
    pad = 8
    head_h = 18
    Wc = tw * 2 + pad * 3
    Hc = th + head_h + pad * 2
    rgba_frames = []
    for k in range(N):
        fd = frames_data[k]
        idx, _, _, _, _, _ = st.composite_frame(layers, d, k, bounds)
        src = Image.fromarray(idx_rgb(idx, rth, BG, upscale=1), 'RGB').resize((tw, th), Image.NEAREST)
        gen = Image.fromarray(idx_rgb(fd['q1'], rth, BG, upscale=2), 'RGB')
        canvas = Image.new('RGB', (Wc, Hc), SHEET_BG)
        dr = ImageDraw.Draw(canvas)
        dr.text((pad, 3), f'{action} dir{d} ({COMPASS[d]}) f{k:02d} — source composite | 3D re-render downscaled (hmf_l)',
                fill=(235, 235, 235), font=font(11))
        canvas.paste(src, (pad, head_h + pad))
        canvas.paste(gen, (pad * 2 + tw, head_h + pad))
        rgba_frames.append(canvas.convert('RGBA'))
    out_png.parent.mkdir(parents=True, exist_ok=True)
    rgba_frames[0].save(out_png, save_all=True, append_images=rgba_frames[1:],
                        duration=DURATION_MS, loop=0, disposal=0)
    gif_frames = [im.convert('P', palette=Image.ADAPTIVE, colors=64) for im in rgba_frames]
    gif_frames[0].save(out_gif, save_all=True, append_images=gif_frames[1:],
                       duration=DURATION_MS, loop=0, optimize=False)
    return out_png, out_gif


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--renders', default=str(DEFAULT_SCRATCH / 'renders'))
    ap.add_argument('--meta', default=str(DEFAULT_SCRATCH / 'render_meta.json'))
    ap.add_argument('--scratch', default=str(DEFAULT_SCRATCH))
    ap.add_argument('--samples', default=str(DEFAULT_SAMPLES))
    ap.add_argument('--game', default=str(DEFAULT_GAME))
    ap.add_argument('--pack-review-dir', default=str(DEFAULT_PACK_REVIEW))
    ap.add_argument('--metrics-out', default=str(DEFAULT_SCRATCH.parent / 'blender-3d-metrics.json'))
    ap.add_argument('--repo-metrics-out',
                    default=str(REPO / 'pipeline/experiments/sprite-blender-3d-metrics.json'))
    ap.add_argument('--dirs', default='all')
    ap.add_argument('--bodyonly-dir', default='')
    ap.add_argument('--dir-scale-out', default='')
    ap.add_argument('--calibrate-only', action='store_true')
    args = ap.parse_args()

    renders_dir = Path(args.renders).expanduser()
    meta = json.loads(Path(args.meta).expanduser().read_text())
    samples = Path(args.samples).expanduser()
    scratch = Path(args.scratch).expanduser()
    review_dir = Path(args.pack_review_dir).expanduser()
    assets_dir = scratch / 'assets'
    assets_dir.mkdir(parents=True, exist_ok=True)
    dirs = DIRS_ALL if args.dirs == 'all' else [int(x) for x in args.dirs.split(',')]
    body_dir = Path(args.bodyonly_dir).expanduser() if args.bodyonly_dir else scratch / 'renders_body'
    dir_scale_path = Path(args.dir_scale_out).expanduser() if args.dir_scale_out else scratch / 'dir_scale.json'

    manifest = json.loads((samples / 'manifest.json').read_text())
    rth, rt_values, rt_info = st.load_runtime_lut()
    quant = ds.RestrictedRuntimeQuantizer(rth, range(12))
    traj = json.loads((REPO / 'pipeline/experiments/sprite-anim-study-trajectory.json').read_text())

    scales = calibrate_dir_scales(meta, body_dir, traj, dirs)
    dir_scale_path.parent.mkdir(parents=True, exist_ok=True)
    dir_scale_path.write_text(json.dumps({str(d): scales[d]['dir_scale'] for d in dirs}, indent=1))
    print('dir scales ->', dir_scale_path)
    for d in dirs:
        print(f"  dir{d} ({COMPASS[d]}): src body h {scales[d]['source_body_height_px_mean']} "
              f"gen base {scales[d]['rendered_body_height_base_source_px']} "
              f"-> scale x{scales[d]['dir_scale']} (render px/src px {scales[d]['render_px_per_source_px']})")
    if args.calibrate_only:
        print('calibrate-only: wrote', dir_scale_path)
        return
    used_scale = meta.get('dir_scale') or {}
    scale_warnings = []
    for d in dirs:
        used = float(used_scale.get(str(d), 1.0))
        want = scales[d]['dir_scale']
        if abs(used - want) > 0.01:
            scale_warnings.append(f'dir{d}: renders used x{used:.4f}, calibrated x{want:.4f}')
    if scale_warnings:
        print('WARNING: re-render with --dir-scale-json', dir_scale_path, ';', '; '.join(scale_warnings))

    palette_tot = g3.new_palette_totals()
    palette_tot_seq = {}

    # reference projected anchor from the Blender script
    cam_meta = dict(meta['camera'])
    cam_meta['anchor_in_canvas'] = [0.0, 0.0]  # filled per sequence below

    metrics = {
        'meta': {
            'creature': 'human_fighter_axe',
            'route': '3D re-render in Blender (crude blocky rigged humanoid + battle axe), Workbench flat material colours, transparent RGBA, 512x512',
            'blender_version': '5.3.1',
            'render_engine': meta.get('engine'),
            'render_shading': meta.get('shading'),
            'render_script': 'pipeline/blender/sprite_blender_3d.py',
            'post_script': 'pipeline/sprite_blender_3d.py',
            'trajectory_source': 'pipeline/experiments/sprite-anim-study-trajectory.json (PR #21 weapon/body centroids + axes; airborne axe keyed separately from these, held axe at the rigged right hand)',
            'choreography': 'walk 10 frames; attack_slash 14 frames: guard f0, toss f1, airborne spinning axe f2-f6, catch + forward strike f7, low follow-through f8, recovery arc f9-f13',
            'camera': cam_meta,
            'scaling': {
                'mode': 'single canonical scaling per direction, fixed for ALL frames of that direction (no per-frame rescale)',
                'rule': 'direction scale = mean rendered body-only silhouette height / mean source body-layer bbox height, both averaged over all frames of walk (10) and attack (14); source body-layer height from PR #21 trajectory body.size[1]; rendered body-only height measured from body-only Blender renders (no axe, no shadow)',
                'formula': 'render_px_per_source_px_d = s_r_base * dir_scale_d; s_r_base = %.4f / (4.05/512)' % cam_meta['world_per_source_px'],
                'base_world_per_source_px': cam_meta['world_per_source_px'],
                'anchor_shift_y_src_px': cam_meta.get('anchor_shift_y_src', 0.0),
                'anchor_calibration': 'none (anchor_shift_y_src = 0): the anchor is the rendered world origin, projected to pixel (256, 355); the per-direction canonical scale aligns the 3D figure height to the source body-layer mean height',
                'anchor_render_px': cam_meta['anchor_px_expected'],
                'alignment': 'source 1x union canvas (body+weapon union + 2 px margin) placed at the rendered anchor; cropped render pooled 1:1 into the source logical pixel grid with g_1x_mode',
                'per_direction': {str(d): scales[d] for d in dirs},
                'scale_warnings': scale_warnings,
            },
            'downscale': 'g_1x_mode: palette-first hi-res semantic-block quantise -> modal runtime hmf_l index per 1x logical pixel, hard >50% coverage, NEAREST x4',
            'palette': {'name': 'hmf_l', 'values': rt_values,
                        'portcolr_hmf_l': rt_info.get('portcolr_hmf_l')},
            'semantic_blocks': {
                'source': 'g3.semantic_blocks on hi-res render RGB (skin/metal/leather/cloth/hair)',
                'shadow': 'black ground-shadow geometry rendered RGB 0 -> runtime shadow index 1',
                'quantiser': 'ds.RestrictedRuntimeQuantizer(rth, range(12)): nearest-within-block CIE Lab KD-tree',
            },
            'timing_preview_convention_ms': DURATION_MS,
            'dirs_rendered': dirs,
            'compass': COMPASS,
        },
        'render_cost': {},
        'sequences': {},
        'palette': None,
    }

    # render timing summary
    timings = meta.get('timings', [])
    if timings:
        by_frame = {}
        for t in timings:
            by_frame.setdefault((t['action'], t['dir']), []).append(t['seconds'])
        sec = [t['seconds'] for t in timings]
        metrics['render_cost'] = {
            'frames_rendered': len(timings),
            'render_seconds_mean_per_frame': round(float(np.mean(sec)), 4),
            'render_seconds_max_per_frame': round(float(np.max(sec)), 4),
            'render_seconds_sum': round(float(np.sum(sec)), 3),
            'blender_total_seconds_including_rig_and_keying': meta.get('total_seconds'),
            'clip_seconds': {f'{a}_dir{d}': round(float(np.sum(v)), 3)
                             for (a, d), v in sorted(by_frame.items())},
        }

    frames_data_all = {}
    clipped_total = 0
    per_seq_clip = {}

    t0 = time.perf_counter()
    for action, slash, N in ACTIONS:
        layers = st.cycles_for(manifest, slash, slash)
        metrics['sequences'][action] = {}
        frames_data_all[action] = {}
        palette_tot_seq[action] = g3.new_palette_totals()
        action_iou, action_cent, action_area_g, action_area_s = [], [], [], []
        for d in dirs:
            bounds = st.canvas_bounds(layers, d)
            l, t, r, b = bounds
            W, H = r - l, b - t
            ox, oy = -l, -t
            cam = dict(cam_meta)
            cam['anchor_in_canvas'] = [ox, oy]
            cam['dir_scale'] = scales[d]['dir_scale']
            cam['world_per_source_px'] = scales[d]['world_per_source_px']
            cam['render_px_per_source_px'] = scales[d]['render_px_per_source_px']
            cam['source_px_per_render_px'] = 1.0 / scales[d]['render_px_per_source_px']
            metrics['sequences'][action][str(d)] = {'compass': COMPASS[d], 'canvas': [W, H],
                                                   'anchor_in_canvas': [ox, oy], 'frames': []}
            frames_data = []
            iou_list, cent_err_list = [], []
            gen_areas, src_areas = [], []
            for k in range(N):
                rpath = renders_dir / f'{action}_dir{d}_f{k:02d}.png'
                if not rpath.exists():
                    raise SystemExit(f'missing render: {rpath}')
                img = np.asarray(Image.open(rpath).convert('RGBA'), np.uint8)
                dd = downscale_render(img, cam, W, H, quant=quant, rth=rth)
                q1 = dd['q1']
                g3.verify_frame(palette_tot, q1, dd['bmap'], q1 != 0)
                g3.verify_frame(palette_tot_seq[action], q1, dd['bmap'], q1 != 0)
                src_idx, src_m, src_stats = source_composite_for(layers, d, k, bounds, rth)
                gen_sil = q1 > 1
                inter = int((gen_sil & src_m).sum())
                union = int((gen_sil | src_m).sum())
                iou = round(inter / union, 4) if union else None
                gstats = silhouette_stats(q1)
                if gstats['centroid'] and src_stats['centroid']:
                    cerr = round(float(np.hypot(gstats['centroid'][0] - ox - src_stats['centroid'][0],
                                                gstats['centroid'][1] - oy - src_stats['centroid'][1])), 2)
                else:
                    cerr = None
                if iou is not None:
                    iou_list.append(iou)
                if cerr is not None:
                    cent_err_list.append(cerr)
                gen_areas.append(gstats['area'])
                src_areas.append(src_stats['area'])
                clipped_total += dd['clipped_hi_px']
                per_seq_clip[f'{action}_dir{d}'] = per_seq_clip.get(f'{action}_dir{d}', 0) + dd['clipped_hi_px']
                frames_data.append({**dd, 'iou': iou, 'src_stats': src_stats, 'gen_stats': gstats})
                metrics['sequences'][action][str(d)]['frames'].append({
                    'frame': k,
                    'silhouette_iou': iou,
                    'centroid_error_px': cerr,
                    'gen_area_px': gstats['area'],
                    'src_area_px': src_stats['area'],
                    'gen_components': gstats['components'],
                    'gen_detached_components': gstats['detached_components'],
                    'gen_centroid_anchor_rel': [round(gstats['centroid'][0] - ox, 2),
                                                round(gstats['centroid'][1] - oy, 2)] if gstats['centroid'] else None,
                    'src_centroid_anchor_rel': src_stats['centroid'],
                    'clipped_hi_px': dd['clipped_hi_px'],
                    'hi_semantic_blocks': {str(kk): vv for kk, vv in dd['hi_semantic_blocks'].items()},
                })
                # scratch per-frame x4 asset (not committed)
                x4 = idx_rgb(q1, rth, bg=(0, 0, 0), upscale=4)
                arr = np.zeros((H * 4, W * 4, 4), np.uint8)
                arr[..., :3] = x4
                arr[..., 3] = np.repeat(np.repeat((q1 != 0).astype(np.uint8) * 255, 4, 0), 4, 1)
                Image.fromarray(arr, 'RGBA').save(assets_dir / f'{action}_dir{d}_f{k:02d}_x4.png')
            frames_data_all[action][d] = frames_data
            ss = metrics['sequences'][action][str(d)]
            ss['summary'] = {
                'frames': N,
                'silhouette_iou_mean': round(float(np.mean(iou_list)), 4) if iou_list else None,
                'silhouette_iou_min': round(float(np.min(iou_list)), 4) if iou_list else None,
                'silhouette_iou_max': round(float(np.max(iou_list)), 4) if iou_list else None,
                'centroid_error_px_mean': round(float(np.mean(cent_err_list)), 2) if cent_err_list else None,
                'centroid_error_px_max': round(float(np.max(cent_err_list)), 2) if cent_err_list else None,
                'gen_area_px_mean': round(float(np.mean(gen_areas)), 1),
                'src_area_px_mean': round(float(np.mean(src_areas)), 1),
                'clipped_hi_px_total': per_seq_clip.get(f'{action}_dir{d}', 0),
                'detached_frames': int(sum(1 for fd in frames_data if fd['gen_stats']['detached_components'] > 0)),
            }
            action_iou += iou_list
            action_cent += cent_err_list
            action_area_g += gen_areas
            action_area_s += src_areas
        metrics['sequences'][action]['_summary'] = {
            'dirs': dirs,
            'silhouette_iou_mean': round(float(np.mean(action_iou)), 4) if action_iou else None,
            'silhouette_iou_min': round(float(np.min(action_iou)), 4) if action_iou else None,
            'centroid_error_px_mean': round(float(np.mean(action_cent)), 2) if action_cent else None,
            'gen_area_px_mean': round(float(np.mean(action_area_g)), 1),
            'src_area_px_mean': round(float(np.mean(action_area_s)), 1),
        }

    palette_tot['frames'] = palette_tot['frames']
    def strip_tot(t):
        out = {k: v for k, v in t.items() if k != 'setrange_by_range'}
        out['setrange_by_range'] = {k: dict(v) for k, v in t['setrange_by_range'].items()}
        return out
    metrics['palette'] = {
        'all_frames': strip_tot(palette_tot),
        'by_action': {a: strip_tot(t) for a, t in palette_tot_seq.items()},
        'note': 'g3.verify_frame per frame: membership = human_block_ids(q) vs semantic block map on every opaque non-shadow pixel; SetRange emulates CVidPalette::SetRange over the 7 runtime ranges (expected mask vs changed mask); all expected to be 0',
    }
    metrics['clipping'] = {'clipped_hi_px_total_all_frames': clipped_total,
                           'per_sequence': per_seq_clip}
    metrics['timing_post_seconds'] = round(time.perf_counter() - t0, 2)

    # review sheets
    review_dir.mkdir(parents=True, exist_ok=True)
    t1 = time.perf_counter()
    for action, slash, N in ACTIONS:
        layers = st.cycles_for(manifest, slash, slash)
        for d in dirs:
            bounds = st.canvas_bounds(layers, d)
            l, t, r, b = bounds
            W, H = r - l, b - t
            ox, oy = -l, -t
            # source bounds function uses same canvas
            zooms = (1, 1.5, 4) if d in DIRS_STRIP_ZOOMS else (4,)
            tags = {1: '1x', 1.5: '1p5x', 4: 'x4'}
            for zoom in zooms:
                out = review_dir / f'strip_{action}_dir{d}_{tags[zoom]}.png'
                build_strip(action, slash, N, d, W, H, layers, bounds, ox, oy,
                            frames_data_all[action][d], rth, zoom, out)
        # all dirs overview
        dir_bounds = {}
        for dd_ in dirs:
            bnd = st.canvas_bounds(layers, dd_)
            dir_bounds[dd_] = (bnd[2] - bnd[0], bnd[3] - bnd[1], bnd[3] - bnd[1])
        out = review_dir / f'{action}_3d_all_dirs_x4.png'
        build_all_dirs_sheet(action, N, dir_bounds, frames_data_all[action], rth, out)
        # animations for dirs 0 and 4
        for d in (0, 4):
            if d not in frames_data_all[action]:
                continue
            bnd = st.canvas_bounds(layers, d)
            l, t, r, b = bnd
            W, H = r - l, b - t
            build_animation(action, N, d, W, H, layers, bnd,
                            frames_data_all[action][d], rth,
                            review_dir / f'anim_{action}_dir{d}.png',
                            review_dir / f'anim_{action}_dir{d}.gif')
    metrics['timing_sheets_seconds'] = round(time.perf_counter() - t1, 2)

    out_path = Path(args.metrics_out).expanduser()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(metrics, indent=1))
    repo_out = Path(args.repo_metrics_out).expanduser()
    repo_out.parent.mkdir(parents=True, exist_ok=True)
    repo_out.write_text(json.dumps(metrics, indent=1))
    print('wrote', out_path, 'and', repo_out)
    # concise console summary
    for action, slash, N in ACTIONS:
        s = metrics['sequences'][action]['_summary']
        print(f"{action}: iou mean {s['silhouette_iou_mean']} min {s['silhouette_iou_min']} "
              f"cent err {s['centroid_error_px_mean']} gen area {s['gen_area_px_mean']} src area {s['src_area_px_mean']}")
        for d in dirs:
            ds_ = metrics['sequences'][action][str(d)]['summary']
            print(f"  dir{d} ({COMPASS[d]}): iou {ds_['silhouette_iou_mean']} min {ds_['silhouette_iou_min']} "
                  f"cent {ds_['centroid_error_px_mean']} clip {ds_['clipped_hi_px_total']}")
    p = metrics['palette']['all_frames']
    print('palette', {k: p[k] for k in ('frames', 'px_x4', 'membership_violations', 'transparent_violations',
                                        'shadow_violations', 'setrange_changed_outside', 'setrange_missed')})
    print('clipping total hi px', clipped_total)
    print('render cost', metrics['render_cost'])


if __name__ == '__main__':
    main()
