"""Per-frame whole-figure sprite animation pilot (FLUX 3 + g_1x_mode).

PR #17 (pipeline/sprite_gen_head_flux3.py) proved the whole-figure FLUX 3
look with ONE canonical figure per facing x pose placed rigidly on every
frame (no motion).  PR #18 (pipeline/sprite_downscale_style.py) chose
`g_1x_mode` as the default downscaler (palette-first h-res quantise -> modal
runtime palette colour per 1x logical pixel -> NEAREST x4).  This arm tests
the remaining blocker: ANIMATION.

For every frame of one walk cycle and one attack cycle (dir0 first):

1. Generate one FLUX 3 hi-res whole figure per frame through OpenRouter
   (/api/v1/images, black-forest-labs/flux-3-image), conditioned on
   three reference images:
     - the PR #17 canonical generated whole figure for that facing/pose
       (identity/design anchor),
     - the source 1x sprite frame i rendered in the runtime `hmf_l` palette,
       nearest x12 (pose/motion guide),
     - the HMF_L portrait upscaled 420x660 (face/identity).
   The prompt keeps PR #17's style/proportion wording and adds the frame's
   pose.  Every call (prompt, refs, elapsed, cost, output) is cached/logged in
   scratch gen-log.json; cached hi-res is reused unless --force.

2. Downscale each frame with PR #18's `g_1x_mode` (same semantic block map,
   runtime hmf_l palette, modal 1x pooling, hard coverage >50 %), aligned to
   the source body-layer bbox per frame using the PR #17 canonical
   hi->x4 scale, bottom-centre on each frame's source body bbox.  Palette /
   SetRange exactness is verified on every frame (0 violations asserted).

3. Evaluate motion + identity + style against the source and against the
   same g_1x canonical figure placed rigidly per frame (frozen baseline):
     - silhouette IoU vs source body / full non-shadow silhouette, bbox and
       centroid trajectories, furthest-point (axe tip) swing angle/distance;
     - sprite_face.face_metrics / body_metrics on every frame (source-head
       aligned face consistency, body flicker, source fidelity);
     - g_1x pixel-art structure stats and palette validation per frame.
   Review strips (all frames x4, 1x and 1.5x delivery), face-crop strips,
   and GIF/APNG animations are written to --review-dir / --pack-review-dir.

Text/code only in git; generated hi-res, source frame refs and assets stay
in scratch (~/hd-exp/sprite-pilot/anim-gen/); review sheets go to
pack/review/sprite-pilot-1/anim-gen/.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sprite_downscale_style as ds
import sprite_face as sf
import sprite_gen_head as gh
import sprite_gen_head_flux3 as g3
import sprite_head_canon as sh
import sprite_palette as sp

CREATURE = sh.CREATURE
ACTIONS = ('walk', 'attack')
COMPASS = g3.COMPASS
MODEL_ID = g3.MODEL_ID
API_URL = g3.API_URL
BG = (24, 24, 24)
KEY = 'g_1x_mode'

# ------------------------------------------------------------- prompts

ANIM_PRE = (
    "Use the first reference image (canonical whole-figure character painting) as the identity and design "
    "anchor: keep exactly the same gaunt middle-aged male human fighter with pale weathered skin, deep-set dark "
    "eyes under heavy dark eyebrows, strong nose, dark brown receding wavy hair, full dark brown beard and "
    "moustache, the same dark iron plate armour with silver pauldrons, dark tattered tunic, brown leather "
    "trousers and boots, and the same large battle axe with a broad crescent blade. Keep the same stylized "
    "heroic fantasy sprite proportions with a noticeably large head (head about one quarter of total height), "
    "stocky compact torso, short sturdy legs and chunky limbs, and the same painterly oil brushwork, muted "
    "desaturated cold palette and crisp dark outline. Use the second reference image (small pixel-art game "
    "sprite frame) as the pose and motion guide for this animation frame: follow its facing, body orientation, "
    "limb positions and overall silhouette for this frame. If parts of the weapon appear detached as animation "
    "fragments in the second reference, use them only to infer the swing position and keep the battle axe whole "
    "and held in his hands. Use the third reference image (portrait) for the face and identity: "
)
COMMON = (
    "Full-body dark fantasy RPG character painting in the style of a classic Black Isle / Icewind Dale II "
    "character sprite, entire warrior visible from head to toe, dark iron plate armour with silver pauldrons, "
    "dark tattered tunic, brown leather trousers and boots, holding a large battle axe with a broad crescent "
    "blade. Painterly oil brushwork, muted desaturated cold palette, crisp dark outline around the figure, "
    "flat solid pure magenta background (#FF00FF), no ground shadow, no text, full figure centred, feet visible."
)

# Per-frame pose wording for the first dir0 cycles (walk 10 frames, attack 14).
FRAME_POSES = {
    ('walk', 0): [
        'front view facing directly toward the viewer, first step of the walk cycle, right leg stepping forward toward the viewer with boot planted, left leg trailing behind, battle axe held upright at his right side',
        'front view facing directly toward the viewer, second step of the walk cycle, weight shifting onto the forward right foot, left leg lifting behind, torso bobbing slightly, battle axe held upright at his right side',
        'front view facing directly toward the viewer, passing pose of the walk cycle, legs together under the body, torso at the top of the bob, arms relaxed, battle axe held upright at his right side',
        'front view facing directly toward the viewer, left leg swinging forward toward the viewer, right leg planted behind, body lowering slightly, battle axe held upright at his right side',
        'front view facing directly toward the viewer, left leg stepping forward toward the viewer with boot planted, right leg trailing behind, right arm forward, battle axe held upright at his right side',
        'front view facing directly toward the viewer, weight shifting onto the forward left foot, right leg lifting behind, torso bobbing slightly, battle axe held upright at his right side',
        'front view facing directly toward the viewer, passing pose between strides, legs coming together, body at the high point, battle axe held upright at his right side',
        'front view facing directly toward the viewer, right leg beginning to swing forward toward the viewer, left leg planted, body lowering slightly, battle axe held upright at his right side',
        'front view facing directly toward the viewer, right leg stepping forward toward the viewer, left leg trailing behind, torso upright, battle axe held upright at his right side',
        'front view facing directly toward the viewer, weight shifting onto the right foot, left leg lifting to close the cycle, battle axe held upright at his right side',
    ],
    ('attack', 0): [
        'front view facing directly toward the viewer, ready stance with knees bent and feet apart, battle axe held low across the body in both hands, blade toward the viewer-left',
        'front view facing directly toward the viewer, beginning the wind-up, torso twisting to the viewer-right, battle axe gripped in both hands and raised up beside his right shoulder',
        'front view facing directly toward the viewer, crouching into the wind-up, left arm extended forward toward the viewer-left, battle axe raised high overhead behind him',
        'front view facing directly toward the viewer, deep wind-up, torso coiled and turned, right fist and battle axe raised high above his head, left arm drawn across the chest',
        'front view facing directly toward the viewer, peak of the wind-up, back arched and leaning, battle axe raised high overhead, left arm lifted out toward the viewer-left',
        'front view facing directly toward the viewer, peak wind-up held, battle axe high overhead behind the shoulder, body coiled and ready to strike',
        'front view facing directly toward the viewer, starting the downward swing, torso pitching forward, arms bringing the battle axe up and over his head',
        'front view facing directly toward the viewer, mid downward swing, body lunging and hunching forward, battle axe chopping straight down in front of him',
        'front view facing directly toward the viewer, full downward follow-through, deeply crouched and hunched forward with head lowered, battle axe blade swung down low in front of his legs',
        'front view facing directly toward the viewer, low follow-through, body still crouched and twisted forward, battle axe held low in front of him',
        'front view facing directly toward the viewer, beginning to recover, straightening his torso, battle axe swinging out toward the viewer-left',
        'front view facing directly toward the viewer, recovering from the swing, right arm extended toward the viewer-left with the battle axe swinging wide beside him',
        'front view facing directly toward the viewer, rising through the recovery, torso turning upright, battle axe held out diagonally upward toward the viewer-left',
        'front view facing directly toward the viewer, settling back toward the ready stance, battle axe held out toward the viewer-left, body nearly upright',
    ],
}


def frame_pose_text(action, d, i, n):
    poses = FRAME_POSES.get((action, d))
    if poses is not None and i < len(poses):
        return poses[i]
    base = g3.POSE_TEXT[(action, d)]
    return f'{base}, animation frame {i + 1} of {n}'


def frame_prompt(action, d, i, n):
    pose = frame_pose_text(action, d, i, n)
    return f"{ANIM_PRE}{g3.IDENT}. {COMMON} Pose: {pose}. (frame {i + 1} of {n})"


# ------------------------------------------------------- references/gen

def make_source_frame_ref(root, seq, i, rth, out_path):
    idx = sh.composite_idx(seq, i)
    fdir = root / 'seqvsframe' / 'frames' / CREATURE / seq.action / f'dir{seq.d}'
    rgba = np.asarray(Image.open(fdir / f'frame_{i:02d}.png').convert('RGBA'))
    a1 = rgba[..., 3] > 127
    rgb = rth[idx].astype(np.uint8)
    rgb[~a1] = [128, 128, 128]
    im = Image.fromarray(rgb).resize((seq.W * 12, seq.H * 12), Image.NEAREST)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_path)
    return out_path


def ensure_generation(root, seqs, poses, gen_dir, refs_dir, rth, args):
    hi_dir = gen_dir / 'hi'
    hi_dir.mkdir(parents=True, exist_ok=True)
    refs_dir.mkdir(parents=True, exist_ok=True)
    portrait_src = root.parent / 'samples' / 'HMF_L.png'
    if not portrait_src.exists():
        portrait_src = Path.home() / 'hd-exp' / 'samples' / 'HMF_L.png'
    portrait_ref = refs_dir / 'HMF_L_420x660.png'
    if not portrait_ref.exists():
        Image.open(portrait_src).convert('RGB').resize((420, 660), Image.LANCZOS).save(portrait_ref)
    log_path = gen_dir / 'gen-log.json'
    log = json.loads(log_path.read_text()) if log_path.exists() else []
    by_key = {(r.get('action'), r.get('dir'), r.get('frame')): r for r in log if r.get('frame') is not None}
    generated = 0
    for (a, d) in poses:
        seq = seqs[(a, d)]
        canon_ref = root / 'gen-head-flux3' / 'hi' / f'{a}_dir{d}.png'
        if not canon_ref.exists():
            raise SystemExit(f'missing PR #17 canonical hi-res reference: {canon_ref}')
        for i in range(seq.N):
            key = (a, d, i)
            out = hi_dir / f'{a}_dir{d}_f{i:02d}.png'
            src_ref = refs_dir / f'src_runtime_{a}_dir{d}_f{i:02d}.png'
            if not src_ref.exists():
                make_source_frame_ref(root, seq, i, rth, src_ref)
            prompt = frame_prompt(a, d, i, seq.N)
            if out.exists() and not args.force:
                if key not in by_key:
                    rec = {
                        'action': a, 'dir': d, 'frame': i, 'file': f'hi/{out.name}',
                        'model': MODEL_ID, 'prompt': prompt,
                        'input_references': [canon_ref.name, src_ref.name, portrait_ref.name],
                        'resolution': '768', 'aspect_ratio': '3:4',
                        'elapsed_s': None, 'cost_usd': None,
                        'seed': None, 'seed_note': 'cached existing hi-res image; no API metadata for this file',
                    }
                    by_key[key] = rec
                print('gen skip (exists)', out.name, flush=True)
                continue
            if args.no_gen:
                raise SystemExit(f'--no-gen but missing hi-res frame: {out}')
            r = g3.run_openrouter(prompt, out, [canon_ref, src_ref, portrait_ref])
            r.update({
                'action': a, 'dir': d, 'frame': i, 'file': f'hi/{out.name}',
                'seed': None,
                'seed_note': 'OpenRouter /api/v1/images response exposes no seed and seed was not passed; generation is non-deterministic',
            })
            by_key[key] = r
            generated += 1
            log = [by_key[k] for k in sorted(by_key, key=lambda x: (str(x[0]), int(x[1]), int(x[2])))]
            log_path.write_text(json.dumps(log, indent=1))
            print(f"gen {a} dir{d} f{i:02d} {r['elapsed_s']}s ${r['cost_usd']} size={r['output_size']}", flush=True)
    log = [by_key[k] for k in sorted(by_key, key=lambda x: (str(x[0]), int(x[1]), int(x[2])))]
    log_path.write_text(json.dumps(log, indent=1))
    return by_key, portrait_ref, generated


# ------------------------------------------------- g_1x_mode per frame

def canonical_scale(seq, hi_path):
    rgb_hi, fg_hi = g3.segment_figure(hi_path)
    ginfo = g3.figure_info(rgb_hi, fg_hi)
    k, _ = sh.choose_canonical(seq)
    bx0, by0, bx1, by1 = g3.source_body_bbox_x4(seq, k)
    scale = (by1 - by0) / float(ginfo['H'])
    return float(scale), int(k)


def build_g1x_frame(root, seq, i, hi_path, scale, rq, rth):
    """PR #18 g_1x_mode on one generated hi-res frame, pasted per frame on
    the source body bbox (factor 4 logical grid -> NEAREST x4)."""
    rgb_hi, fg_hi = g3.segment_figure(hi_path)
    ginfo = g3.figure_info(rgb_hi, fg_hi)
    x0, y0, x1, y1 = ginfo['x0'], ginfo['y0'], ginfo['x1'], ginfo['y1']
    fig = rgb_hi[y0:y1, x0:x1].astype(np.uint8)
    fgm = fg_hi[y0:y1, x0:x1]
    geo = ds.placement_geometry(seq, i, ginfo, scale, 4)
    q_hi = ds.hires_palette_index(fig, fgm, rq, rth)
    q1, mask1 = ds.pool_mode_indices(q_hi, fgm, geo['nw'], geo['nh'])
    q1[~mask1] = 0
    # paste 1x logical patch onto the 1x logical canvas
    q_c = np.zeros((seq.H, seq.W), np.uint8)
    m_c = np.zeros((seq.H, seq.W), bool)
    ox, oy, nw, nh = geo['ox'], geo['oy'], geo['nw'], geo['nh']
    xa, xb = max(0, ox), min(seq.W, ox + nw)
    ya, yb = max(0, oy), min(seq.H, oy + nh)
    if xb > xa and yb > ya:
        q_c[ya:yb, xa:xb] = q1[ya - oy:yb - oy, xa - ox:xb - ox]
        m_c[ya:yb, xa:xb] = mask1[ya - oy:yb - oy, xa - ox:xb - ox]
    clipped1 = int(mask1.sum() - m_c.sum())
    q4 = ds.repeat_x4(q_c, 4)
    mask4 = ds.repeat_x4(m_c, 4)
    bmap4 = sp.human_block_ids(q4)
    raw4 = rth[q4].astype(np.float32) * mask4[..., None]
    rec4 = raw4.copy()
    return {
        'q4': q4, 'mask4': mask4, 'bmap4': bmap4, 'raw4': raw4, 'rec4': rec4,
        'clipped_logical_px': clipped1, 'clipped_x4_px': clipped1 * 16,
        'geo': geo, 'ginfo': {'x0': x0, 'y0': y0, 'x1': x1, 'y1': y1, 'H': ginfo['H'], 'cx': round(float(ginfo['cx']), 1)},
        'unique_indexed_colours': int(len(np.unique(q4[mask4]))),
    }


def build_frozen_g1x(root, seq, hi_path, k, scale, rq, rth):
    """PR #18 canonical g_1x asset placed rigidly on every frame (frozen
    baseline, same downscaler)."""
    rgb_hi, fg_hi = g3.segment_figure(hi_path)
    ginfo = g3.figure_info(rgb_hi, fg_hi)
    x0, y0, x1, y1 = ginfo['x0'], ginfo['y0'], ginfo['x1'], ginfo['y1']
    fig = rgb_hi[y0:y1, x0:x1].astype(np.uint8)
    fgm = fg_hi[y0:y1, x0:x1]
    geos = {
        'canon': ds.placement_geometry(seq, k, ginfo, scale, 4),
        'frames': [ds.placement_geometry(seq, t, ginfo, scale, 4) for t in range(seq.N)],
    }
    asset = ds.build_variant_pose(KEY, seq, k, fig, fgm, ginfo, scale, geos, rth, rq, rq)
    rgbs, masks = [], []
    for t in range(seq.N):
        out, _clip = ds.paste_canvas(asset, t, seq.H * 4, seq.W * 4, need_raw=False, repeat=True)
        q4, m4 = out['q'], out['mask']
        rgbs.append(rth[q4].astype(np.float32) * m4[..., None])
        masks.append(m4)
    return rgbs, masks, asset


# ----------------------------------------------------------- metrics

def _corr(a, b):
    a = np.asarray(a, np.float64)
    b = np.asarray(b, np.float64)
    if len(a) < 2 or a.std() < 1e-6 or b.std() < 1e-6:
        return None
    return round(float(np.corrcoef(a, b)[0, 1]), 4)


def mask_stats(mask):
    ys, xs = np.where(mask)
    if len(ys) == 0:
        return None
    cx, cy = float(xs.mean()), float(ys.mean())
    # furthest opaque pixel from the mask centroid: axe-tip / swing proxy
    d2 = (xs - cx) ** 2 + (ys - cy) ** 2
    j = int(np.argmax(d2))
    tip_x, tip_y = float(xs[j]), float(ys[j])
    dist = float(np.sqrt(d2[j]))
    angle = float(np.degrees(np.arctan2(tip_y - cy, tip_x - cx)))
    return {
        'bbox_x4': [int(xs.min()), int(ys.min()), int(xs.max() + 1), int(ys.max() + 1)],
        'centroid_x4': [round(cx, 2), round(cy, 2)],
        'centroid_1x': [round(cx / 4.0, 2), round(cy / 4.0, 2)],
        'area_x4': int(mask.sum()),
        'area_1x': round(float(mask.sum()) / 16.0, 2),
        'tip_x4': [round(tip_x, 2), round(tip_y, 2)],
        'tip_dist_x4': round(dist, 2),
        'tip_dist_norm_canvas_h': round(dist / float(mask.shape[0]), 4),
        'tip_angle_deg': round(angle, 2),
    }


def _iou(a, b):
    u = int((a | b).sum())
    return round(float((a & b).sum() / u), 4) if u else 1.0


def _ang_diff(a, b):
    return ((np.asarray(a, np.float64) - np.asarray(b, np.float64) + 180.0) % 360.0) - 180.0


def _range_circular(angles):
    a = np.asarray(angles, np.float64)
    d = _ang_diff(a[:, None], a[None, :])
    return float(np.abs(d).max())


def motion_metrics(root, seq, gen_mask4, gen_rgb4=None):
    """Per-frame silhouette/centroid/axe-swing comparison against the source
    sprite (body-layer silhouette and full non-shadow silhouette)."""
    N = seq.N
    frames = []
    src_full_stats, src_body_stats, gen_stats = [], [], []
    ious_full, ious_body = [], []
    for t in range(N):
        gen = gen_mask4[t].astype(bool)
        src_full = seq.src_a4[t] & ~sf.up4(seq.shadow[t])
        body_rgba = sh.body_rgba(seq, t)
        src_body = sf.up4(body_rgba[..., 3] > 127) & seq.src_a4[t]
        gs = mask_stats(gen)
        fs = mask_stats(src_full)
        bs = mask_stats(src_body)
        if gs is None or fs is None or bs is None:
            continue
        iou_full = _iou(gen, src_full)
        iou_body = _iou(gen, src_body)
        ious_full.append(iou_full)
        ious_body.append(iou_body)
        # centroid / bbox errors in 1x logical px
        gc = np.array(gs['centroid_1x'])
        fc = np.array(fs['centroid_1x'])
        bc = np.array(bs['centroid_1x'])
        gb = np.array(gs['bbox_x4'], np.float64) / 4.0
        bb = np.array(bs['bbox_x4'], np.float64) / 4.0
        fb = np.array(fs['bbox_x4'], np.float64) / 4.0
        gd = gs['tip_dist_norm_canvas_h']
        fd = fs['tip_dist_norm_canvas_h']
        ang = gs['tip_angle_deg']
        sang = fs['tip_angle_deg']
        frames.append({
            'frame': t,
            'generated': {
                'bbox_x4': gs['bbox_x4'], 'centroid_x4': gs['centroid_x4'],
                'centroid_1x': gs['centroid_1x'], 'area_x4': gs['area_x4'], 'area_1x': gs['area_1x'],
                'axe_tip_x4': gs['tip_x4'], 'axe_tip_dist_x4': gs['tip_dist_x4'],
                'axe_tip_dist_norm': gd, 'axe_tip_angle_deg': ang,
            },
            'source_full': {
                'bbox_x4': fs['bbox_x4'], 'centroid_1x': fs['centroid_1x'],
                'area_x4': fs['area_x4'], 'axe_tip_dist_x4': fs['tip_dist_x4'],
                'axe_tip_dist_norm': fd, 'axe_tip_angle_deg': sang,
            },
            'source_body': {
                'bbox_x4': bs['bbox_x4'], 'centroid_1x': bs['centroid_1x'], 'area_x4': bs['area_x4'],
            },
            'iou_vs_source_full_nonshadow': iou_full,
            'iou_vs_source_body': iou_body,
            'centroid_err_1x_px': round(float(np.linalg.norm(gc - fc)), 3),
            'centroid_err_vs_body_1x_px': round(float(np.linalg.norm(gc - bc)), 3),
            'bbox_abs_err_1x_px': [round(float(v), 2) for v in np.abs(gb - bb)],
            'bbox_err_vs_body_1x_px': [round(float(v), 2) for v in np.abs(gb - bb)],
            'axe_tip_angle_err_deg': round(float(_ang_diff(ang, sang)), 2),
            'axe_tip_dist_err_norm': round(float(gd - fd), 4),
        })
        src_full_stats.append(fs)
        src_body_stats.append(bs)
        gen_stats.append(gs)

    def col(stats, field, idx=None):
        if idx is None:
            return [s[field] for s in stats]
        return [s[field][idx] for s in stats]

    gen_cx = [s['centroid_x4'][0] for s in gen_stats]
    gen_cy = [s['centroid_x4'][1] for s in gen_stats]
    src_cx = [s['centroid_x4'][0] for s in src_full_stats]
    src_cy = [s['centroid_x4'][1] for s in src_full_stats]
    body_cx = [s['centroid_x4'][0] for s in src_body_stats]
    body_cy = [s['centroid_x4'][1] for s in src_body_stats]

    def cent_err_series(ax, ay, bx, by):
        ex = (np.asarray(ax) - np.asarray(bx)) / 4.0
        ey = (np.asarray(ay) - np.asarray(by)) / 4.0
        return round(float(np.mean(np.sqrt(ex ** 2 + ey ** 2))), 3), round(float(np.max(np.sqrt(ex ** 2 + ey ** 2))), 3)

    gen_bbox = np.array([s['bbox_x4'] for s in gen_stats], np.float64) / 4.0
    src_bbox = np.array([s['bbox_x4'] for s in src_body_stats], np.float64) / 4.0
    bbox_corr = {name: _corr(gen_bbox[:, j], src_bbox[:, j]) for j, name in enumerate(['x0', 'y0', 'x1', 'y1'])}
    bbox_mae = {name: round(float(np.mean(np.abs(gen_bbox[:, j] - src_bbox[:, j]))), 2)
                for j, name in enumerate(['x0', 'y0', 'x1', 'y1'])}

    # consecutive silhouette stability
    gen_consec_iou = [_iou(gen_mask4[t], gen_mask4[(t + 1) % N]) for t in range(N)]
    src_consec_iou = []
    src_full_masks = [seq.src_a4[t] & ~sf.up4(seq.shadow[t]) for t in range(N)]
    for t in range(N):
        src_consec_iou.append(_iou(src_full_masks[t], src_full_masks[(t + 1) % N]))

    gen_ang = [s['tip_angle_deg'] for s in gen_stats]
    src_ang = [s['tip_angle_deg'] for s in src_full_stats]
    gen_dist = [s['tip_dist_norm_canvas_h'] for s in gen_stats]
    src_dist = [s['tip_dist_norm_canvas_h'] for s in src_full_stats]
    mean_abs_ang_err = float(np.mean(np.abs(_ang_diff(gen_ang, src_ang)))) if frames else None
    gen_area = [s['area_x4'] for s in gen_stats]
    src_area = [s['area_x4'] for s in src_body_stats]

    return {
        'frames': frames,
        'summary': {
            'n_frames': N,
            'iou_vs_source_full_nonshadow_mean': round(float(np.mean(ious_full)), 4) if ious_full else None,
            'iou_vs_source_full_nonshadow_min': round(float(np.min(ious_full)), 4) if ious_full else None,
            'iou_vs_source_body_mean': round(float(np.mean(ious_body)), 4) if ious_body else None,
            'iou_vs_source_body_min': round(float(np.min(ious_body)), 4) if ious_body else None,
            'centroid_err_vs_source_full_1x_px': dict(zip(['mean', 'max'], cent_err_series(gen_cx, gen_cy, src_cx, src_cy))),
            'centroid_err_vs_source_body_1x_px': dict(zip(['mean', 'max'], cent_err_series(gen_cx, gen_cy, body_cx, body_cy))),
            'centroid_traj_corr_x': {'gen_vs_source_full': _corr(gen_cx, src_cx), 'gen_vs_source_body': _corr(gen_cx, body_cx)},
            'centroid_traj_corr_y': {'gen_vs_source_full': _corr(gen_cy, src_cy), 'gen_vs_source_body': _corr(gen_cy, body_cy)},
            'centroid_step_corr_x': {'gen_vs_source_body': _corr(np.diff(gen_cx), np.diff(body_cx))},
            'centroid_step_corr_y': {'gen_vs_source_body': _corr(np.diff(gen_cy), np.diff(body_cy))},
            'bbox_traj_corr_vs_source_body': bbox_corr,
            'bbox_mae_vs_source_body_1x_px': bbox_mae,
            'axe_swing': {
                'gen_angle_deg_range_circular': round(_range_circular(gen_ang), 2),
                'source_angle_deg_range_circular': round(_range_circular(src_ang), 2),
                'gen_dist_norm_range': round(float(max(gen_dist) - min(gen_dist)), 4),
                'source_dist_norm_range': round(float(max(src_dist) - min(src_dist)), 4),
                'angle_traj_corr': _corr(gen_ang, src_ang),
                'dist_traj_corr': _corr(gen_dist, src_dist),
                'mean_abs_angle_err_deg': round(mean_abs_ang_err, 2) if mean_abs_ang_err is not None else None,
                'max_abs_angle_err_deg': round(float(np.max(np.abs(_ang_diff(gen_ang, src_ang)))), 2) if frames else None,
                'mean_abs_dist_err_norm': round(float(np.mean(np.abs(np.asarray(gen_dist) - np.asarray(src_dist)))), 4) if frames else None,
                'gen_angle_traj_deg': [round(float(v), 2) for v in gen_ang],
                'source_angle_traj_deg': [round(float(v), 2) for v in src_ang],
                'gen_dist_traj_norm': [round(float(v), 4) for v in gen_dist],
                'source_dist_traj_norm': [round(float(v), 4) for v in src_dist],
            },
            'silhouette_consec_iou_mean': round(float(np.mean(gen_consec_iou)), 4),
            'source_consec_iou_mean': round(float(np.mean(src_consec_iou)), 4),
            'gen_area_1x_mean': round(float(np.mean(gen_area)) / 16.0, 2),
            'source_body_area_1x_mean': round(float(np.mean(src_area)) / 16.0, 2),
            'gen_area_rel_std': round(float(np.std(gen_area) / max(np.mean(gen_area), 1e-6)), 4),
            'source_body_area_rel_std': round(float(np.std(src_area) / max(np.mean(src_area), 1e-6)), 4),
        },
    }


def evaluate_frames(seqs, frames_by_seq, dirs, note=''):
    by_seq = {}
    for a in ACTIONS:
        for d in dirs:
            seq = seqs[(a, d)]
            rgb_list = frames_by_seq[(a, d)]
            mc, mm = seq.face_stack(rgb_list)
            sc, sm = seq.source_face_stack()
            v = sf.face_metrics(seq, mc, mm, sc, sm)
            v.update(sf.body_metrics(seq, rgb_list))
            by_seq[f'{CREATURE}/{a}/dir{d}'] = v
    return {'note': note, 'by_sequence': by_seq, 'by_action': sf.aggregate(by_seq)}


def summarize_style(asset):
    rec4, mask4, q4 = asset['rec4'], asset['mask4'], asset['q4']
    st = ds.style_stats(rec4, mask4)
    bmap4 = asset['bmap4']
    blocks = {}
    for bid, name in [(2, 'metal'), (3, 'minor_cloth'), (4, 'main_cloth'), (5, 'skin'),
                      (6, 'leather'), (7, 'armor'), (8, 'hair'), (9, 'fixed')]:
        n = int(((bmap4 == bid) & mask4).sum())
        if n:
            blocks[name] = n
    st['block_px'] = blocks
    st['unique_indexed_colours'] = int(len(np.unique(q4[mask4])))
    st['unique_raw_colours'] = st['unique_indexed_colours']
    return st


# ------------------------------------------------------------ review sheets

def _font(size=12):
    try:
        return ImageFont.load_default(size=size)
    except Exception:
        return ImageFont.load_default()


def _img_from_rgb(rgb):
    return Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8), 'RGB')


def _cell(img, cw, ch, bg=BG):
    out = Image.new('RGB', (cw, ch), bg)
    out.paste(img, ((cw - img.width) // 2, (ch - img.height) // 2))
    return out


def strip_sheet(frames_by_row, out_path, title, view, seq, cell_scale=1.0):
    """Rows: labelled lists of per-frame PIL RGB images. columns = frames."""
    N = seq.N
    if view == 'x4':
        ims_rows = frames_by_row
    else:
        zoom = 1.0 if view == '1x' else 1.5
        tw = max(1, int(round(seq.W * zoom)))
        th = max(1, int(round(seq.H * zoom)))
        ims_rows = []
        for label, rgbs, masks in frames_by_row:
            row = []
            for t in range(N):
                im = ds.render_delivery(rgbs[t], masks[t], seq.W, seq.H, zoom)
                row.append(im)
            ims_rows.append((label, row))
    if view != 'x4':
        max_w = max(im.width for _, row in ims_rows for im in row)
        max_h = max(im.height for _, row in ims_rows for im in row)
    else:
        max_w = max(im.width for _, row in ims_rows for im in row)
        max_h = max(im.height for _, row in ims_rows for im in row)
    cw = int(round(max_w * cell_scale)) + 4
    ch = int(round(max_h * cell_scale)) + 4
    lab_w = 152
    pad = 2
    W = lab_w + N * (cw + pad) + pad
    H = 32 + len(ims_rows) * (ch + pad)
    sheet = Image.new('RGB', (W, H), BG)
    dr = ImageDraw.Draw(sheet)
    dr.text((4, 4), title, fill=(255, 255, 255), font=_font(12))
    for t in range(N):
        dr.text((lab_w + pad + t * (cw + pad) + 2, 18), f'f{t:02d}', fill=(220, 220, 220), font=_font(10))
    for ri, (label, row) in enumerate(ims_rows):
        y = 32 + ri * (ch + pad)
        dr.text((4, y + 4), label, fill=(220, 220, 220), font=_font(11))
        for t, im in enumerate(row):
            if cell_scale != 1.0:
                im = im.resize((max(1, int(round(im.width * cell_scale))), max(1, int(round(im.height * cell_scale)))), Image.NEAREST)
            sheet.paste(_cell(im, cw, ch), (lab_w + pad + t * (cw + pad), y))
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, optimize=True)
    return out_path


def face_strip_sheet(seq, frames_by_row, out_path, title, cell=80, scale=2):
    """Rows: labelled rgb4 frame lists; cols = frames; crops aligned by the
    source head-core centroid (same crop boxes as sprite_face.py)."""
    pad = 2
    cell_px = cell * scale
    lab_w = 152
    N = seq.N
    W = lab_w + N * (cell_px + pad) + pad
    H = 32 + len(frames_by_row) * (cell_px + pad)
    sheet = Image.new('RGB', (W, H), BG)
    dr = ImageDraw.Draw(sheet)
    dr.text((4, 4), title, fill=(255, 255, 255), font=_font(12))
    for t in range(N):
        dr.text((lab_w + pad + t * (cell_px + pad) + 2, 18), f'f{t:02d}', fill=(220, 220, 220), font=_font(10))
    for ri, (label, rgbs) in enumerate(frames_by_row):
        y = 32 + ri * (cell_px + pad)
        dr.text((4, y + 4), label, fill=(220, 220, 220), font=_font(11))
        crops, _ = seq.face_stack(rgbs)
        for t in range(N):
            crop = np.clip(crops[t], 0, 255).astype(np.uint8)
            im = Image.fromarray(crop, 'RGB').resize((cell * scale, cell * scale), Image.NEAREST)
            sheet.paste(im, (lab_w + pad + t * (cell_px + pad), y))
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, optimize=True)
    return out_path


def animation_files(seq, rows, out_dir, action, d, duration_ms=120):
    """APNG + GIF triptych (source | per-frame | frozen) at 1x delivery
    scaled x3 NEAREST for visibility."""
    rows_main = [('source', rows[0][1], rows[0][2]),
                 ('per-frame FLUX3 + g_1x_mode', rows[1][1], rows[1][2]),
                 ('frozen canonical g_1x_mode', rows[2][1], rows[2][2])]
    frames = []
    for t in range(seq.N):
        panels = [ds.render_delivery(rgbs[t], masks[t], seq.W, seq.H, 1.0) for _, rgbs, masks in rows_main]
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
    # shared adaptive palette from the middle frame keeps colours stable
    pal_frame = frames[len(frames) // 2].quantize(colors=255, method=Image.MEDIANCUT)
    qframes = [fr.quantize(palette=pal_frame, dither=Image.NONE) for fr in frames]
    qframes[0].save(gif, save_all=True, append_images=qframes[1:], duration=duration_ms, loop=0, optimize=True)
    return apng, gif


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--root', default=str(Path.home() / 'hd-exp' / 'sprite-pilot'))
    ap.add_argument('--gen-dir', default=None, help='scratch dir (default ROOT/anim-gen)')
    ap.add_argument('--out', default=str(Path.home() / 'hd-exp' / 'sprite-pilot' / 'anim-gen-metrics.json'))
    ap.add_argument('--review-dir', default=str(Path.home() / 'hd-exp' / 'sprite-pilot' / 'anim-gen' / 'sheets'))
    ap.add_argument('--pack-review-dir', default=None)
    ap.add_argument('--assets-dir', default=None, help='scratch per-frame assets (default ROOT/anim-gen/assets)')
    ap.add_argument('--actions', default='walk,attack')
    ap.add_argument('--dirs', default='0')
    ap.add_argument('--force', action='store_true', help='regenerate hi-res even if cached')
    ap.add_argument('--no-gen', action='store_true', help='reuse cached hi-res only')
    ap.add_argument('--no-review', action='store_true')
    ap.add_argument('--game', default=str(Path.home() / '.local' / 'share' / 'iwd2r' / 'game'))
    args = ap.parse_args()

    t0 = time.time()
    root = Path(args.root)
    gen_dir = Path(args.gen_dir) if args.gen_dir else root / 'anim-gen'
    refs_dir = gen_dir / 'refs'
    assets_dir = Path(args.assets_dir) if args.assets_dir else gen_dir / 'assets'
    actions = tuple(a.strip() for a in args.actions.split(',') if a.strip())
    dirs = [int(x) for x in args.dirs.split(',') if x.strip() != '']
    poses = [(a, d) for a in actions for d in dirs]
    samples = root / 'samples' / CREATURE
    meta = json.loads((root / 'seqvsframe' / 'frames' / 'meta.json').read_text())
    palette_path = samples / 'palettes' / 'CDMB1G11.pal'
    palette = sp.load_palette(palette_path)
    rth, rt_values, rt_info = gh.load_runtime_palette(palette, Path(args.game))
    rq = g3.RuntimeBlockQuantizer(rth)

    seqs = {}
    canon = {}
    for a in ACTIONS:
        for d in range(9):
            seqs[(a, d)] = sf.Seq(a, d, root, samples, meta)
    for (a, d) in poses:
        seq = seqs[(a, d)]
        scale, k = canonical_scale(seq, root / 'gen-head-flux3' / 'hi' / f'{a}_dir{d}.png')
        canon[(a, d)] = {'k': k, 'scale': scale}

    # ---- stage 1: per-frame FLUX 3 generation (cached + logged)
    records, portrait_ref, n_gen = ensure_generation(root, seqs, poses, gen_dir, refs_dir, rth, args)

    # ---- stage 2: g_1x_mode downscale per frame + frozen baseline
    pal_total = g3.new_palette_totals()
    frames_gen = {}
    masks_gen = {}
    frames_frozen = {}
    masks_frozen = {}
    per_pose = {}
    for (a, d) in poses:
        seq = seqs[(a, d)]
        k = canon[(a, d)]['k']
        scale = canon[(a, d)]['scale']
        hi_canon = root / 'gen-head-flux3' / 'hi' / f'{a}_dir{d}.png'
        fr_rgb, fr_mask, frame_recs = [], [], []
        for i in range(seq.N):
            hi_path = gen_dir / 'hi' / f'{a}_dir{d}_f{i:02d}.png'
            asset = build_g1x_frame(root, seq, i, hi_path, scale, rq, rth)
            g3.verify_frame(pal_total, asset['q4'], asset['bmap4'], asset['mask4'])
            st = summarize_style(asset)
            rec = records.get((a, d, i), {})
            fr_rgb.append(asset['rec4'])
            fr_mask.append(asset['mask4'])
            frame_recs.append({
                'frame': i,
                'hi_file': str(hi_path),
                'hi_log': {kk: rec.get(kk) for kk in
                           ('prompt', 'model', 'input_references', 'resolution', 'aspect_ratio',
                            'elapsed_s', 'cost_usd', 'seed', 'seed_note', 'output_size') if kk in rec},
                'hi_figure_bbox': [asset['ginfo']['x0'], asset['ginfo']['y0'], asset['ginfo']['x1'], asset['ginfo']['y1']],
                'hi_figure_height': asset['ginfo']['H'],
                'placement_1x': {'offset_1x': [asset['geo']['ox'], asset['geo']['oy']],
                                 'size_1x': [asset['geo']['nw'], asset['geo']['nh']],
                                 'offset_x4': [asset['geo']['ox'] * 4, asset['geo']['oy'] * 4],
                                 'size_x4': [asset['geo']['nw'] * 4, asset['geo']['nh'] * 4],
                                 'source_body_bbox_x4': asset['geo']['source_body_bbox']},
                'clipping_x4_px': asset['clipped_x4_px'],
                'unique_indexed_colours': asset['unique_indexed_colours'],
                'style_stats': st,
            })
            assets_dir.mkdir(parents=True, exist_ok=True)
            rgba = ds.rgba_u8(asset['rec4'], asset['mask4'])
            Image.fromarray(rgba, 'RGBA').save(assets_dir / f'{a}_dir{d}_f{i:02d}_g1x.png', optimize=True)
        frames_gen[(a, d)] = fr_rgb
        masks_gen[(a, d)] = fr_mask
        frozen_rgb, frozen_mask, frozen_asset = build_frozen_g1x(root, seq, hi_canon, k, scale, rq, rth)
        frames_frozen[(a, d)] = frozen_rgb
        masks_frozen[(a, d)] = frozen_mask
        motion = motion_metrics(root, seq, fr_mask)
        frozen_motion = motion_metrics(root, seq, frozen_mask)
        # attach per-frame motion values
        for j, frec in enumerate(frame_recs):
            if j < len(motion['frames']):
                frec['motion'] = motion['frames'][j]
        per_pose[f'{CREATURE}/{a}/dir{d}'] = {
            'canonical_frame_pr17': k,
            'scale_hi_to_x4': round(scale, 6),
            'hi_dir': str(gen_dir / 'hi'),
            'frames': frame_recs,
            'motion': motion['summary'],
            'frozen_baseline_motion': frozen_motion['summary'],
            'clipping_x4_total': int(sum(r['clipping_x4_px'] for r in frame_recs)),
            'clipping_x4_max_frame': int(max(r['clipping_x4_px'] for r in frame_recs)),
            'style_aggregate': {
                kk: {'mean': round(float(np.mean(vals)), 4), 'min': round(float(np.min(vals)), 4), 'max': round(float(np.max(vals)), 4)}
                for kk in ('flat_pair_frac', 'blurred_pair_frac', 'soft_share_of_nonzero', 'hard_step_frac_ge24',
                           'uniform_4x4_frac', 'uniform_2x2_frac', 'unique_indexed_colours', 'opaque_frac_canvas')
                if (vals := [r['style_stats'][kk] for r in frame_recs if kk in r['style_stats']])
            },
        }
        print(f'downscale {a} dir{d}: {seq.N} frames, k={k}, scale={scale:.4f}, '
              f'clip_max_x4={per_pose[f"{CREATURE}/{a}/dir{d}"]["clipping_x4_max_frame"]}', flush=True)

    pv = pal_total
    viol = (pv['membership_violations'] + pv['transparent_violations'] + pv['shadow_violations']
            + pv['setrange_changed_outside'] + pv['setrange_missed'])
    if viol != 0:
        raise RuntimeError(f'palette/SetRange contract violated ({viol} violations)')
    for kk in ('membership_violations', 'transparent_violations', 'shadow_violations',
               'setrange_changed_outside', 'setrange_missed'):
        assert pv[kk] == 0, f'{kk}={pv[kk]}'

    # ---- stage 3: face/body evaluation
    eval_gen = evaluate_frames(
        seqs, frames_gen, dirs,
        note='per-frame FLUX 3 whole-figure generation (canonical + source frame i + portrait refs), PR #18 g_1x_mode '
             'downscale, placed bottom-centre on each frame source body bbox at the PR #17 canonical hi->x4 scale')
    eval_frozen = evaluate_frames(
        seqs, frames_frozen, dirs,
        note='same g_1x_mode downscaler on the PR #17 canonical whole figure per facing x pose, placed rigidly on every frame '
             '(frozen baseline; per-frame source body bbox root motion only)')
    for a in ACTIONS:
        if (a, 0) not in poses:
            continue
        key = f'{CREATURE}/{a}/dir0'
        per_pose[key]['face_body_metrics'] = eval_gen['by_sequence'][key]
        per_pose[key]['frozen_baseline_face_body_metrics'] = eval_frozen['by_sequence'][key]

    # recorded PR #17 whole-figure numbers for comparison
    pr17_rec = None
    gh_metrics = root / 'gen-head-flux3-metrics.json'
    if gh_metrics.exists():
        try:
            gm = json.loads(gh_metrics.read_text())
            v = gm['whole_figure']['evaluation']['by_action']
            keys = ['face_corr_allpairs', 'face_mad_allpairs_pct', 'face_src_corr', 'face_src_mad_pct',
                    'face_detail_temporal_std_pct', 'body_mad_consec_pct']
            pr17_rec = {a: {k: v[a].get(k) for k in keys} for a in ('walk', 'attack') if a in v}
            pr17_rec['note'] = 'PR #17 whole-figure frozen canonical (a_lanczos x4) recorded on dirs 0,2,4,8; not recomputed here'
        except Exception:
            pr17_rec = None

    # ---- costs
    recs = [records[k] for k in sorted(records, key=lambda x: (str(x[0]), int(x[1]), int(x[2])))
            if k[0] in actions and k[1] in dirs]
    times = [r['elapsed_s'] for r in recs if r.get('elapsed_s') is not None]
    costs = [r['cost_usd'] for r in recs if r.get('cost_usd') is not None]
    cost = {
        'model_id': MODEL_ID, 'endpoint': API_URL,
        'request': 'POST /api/v1/images {model, prompt, input_references[3] (canonical whole figure, source runtime frame x12, HMF_L 420x660), resolution=768, aspect_ratio=3:4, response_format=b64_json}',
        'frames_total': len(recs),
        'generated_this_run': n_gen,
        'n_with_cost': len(costs),
        'total_seconds': round(float(np.sum(times)), 2) if times else None,
        'mean_seconds': round(float(np.mean(times)), 2) if times else None,
        'min_seconds': round(float(np.min(times)), 2) if times else None,
        'max_seconds': round(float(np.max(times)), 2) if times else None,
        'total_usd': round(float(np.sum(costs)), 4) if costs else None,
        'mean_usd': round(float(np.mean(costs)), 4) if costs else None,
        'development_note': '3 smoke-test frames were generated before the final 24-frame run (walk d0 f00, attack d0 f04/f08): '
                            '3 x $0.041 = $0.123 in scratch test/; total arm 27 API images = $1.107. Only the 24 final frames '
                            'are used in the metrics and review sheets.',
        'gen_log': {f'{r["action"]}/dir{r["dir"]}/f{r["frame"]:02d}': r for r in recs},
    }

    out = {
        'meta': {
            'creature': CREATURE, 'actions': {'walk': 10, 'attack': 14},
            'actions_tested': list(actions), 'dirs': dirs,
            'pilot': 'per-frame whole-figure FLUX 3 animation + PR #18 g_1x_mode downscaler',
            'model': MODEL_ID,
            'generation': {
                'resolution': '768', 'aspect_ratio': '3:4',
                'prompt_template': f'{ANIM_PRE}<IDENT>. {COMMON} Pose: <frame pose>. (frame i of N)',
                'identity': g3.IDENT, 'style': COMMON, 'reference_roles': ANIM_PRE,
                'input_references': ['PR #17 canonical generated whole figure hi-res (identity/design anchor)',
                                     'source 1x sprite frame i rendered in runtime hmf_l x12 nearest on grey',
                                     'HMF_L portrait upscaled 420x660 (face/identity)'],
                'pose_texts': {f'{a}/dir{d}': [frame_pose_text(a, d, i, seqs[(a, d)].N) for i in range(seqs[(a, d)].N)]
                               for a, d in poses},
                'keying': 'magenta background key: min(R,B)-G > 25 connected to border, plus enclosed components >=150 px with median score >50; despill R,B by excess',
                'downscale': 'PR #18 g_1x_mode: palette-first hi-res semantic block quantise -> modal runtime palette colour per 1x logical pixel (hard coverage >50%) -> NEAREST x4; '
                             'placed bottom-centre on each frame source body bbox at the PR #17 canonical hi->x4 scale',
                'seed': 'not exposed by the OpenRouter images API response and not passed; generation is non-deterministic',
            },
            'palette_mapping': 'runtime hmf_l = [30,27,66,84,23,30,0] from MPALETTE.BMP + PORTCOLR HMF_L (w34a); g_1x_mode modal palette indices; '
                               'block map = human_block_ids(modal index); palette/SetRange verified over every frame',
            'palette': str(palette_path), 'palette_sha256': sp.sha256_file(palette_path),
            'fidelity_caveat': 'whole-figure body+head is invented generative detail (disclosed under pipeline/fidelity.md); '
                               'per-frame generation is non-deterministic and may drift in face/armour details; source fidelity is low by construction.',
        },
        'cost': cost,
        'runtime_palette': rt_info,
        'palette_validation_total': pv,
        'per_pose': per_pose,
        'evaluation': {
            'per_frame_anim_g1x': eval_gen,
            'frozen_canonical_g1x': eval_frozen,
            'pr17_whole_figure_frozen_recorded': pr17_rec,
        },
    }
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=1))
    (root / 'anim-gen-metrics.json').write_text(json.dumps(out, indent=1))

    # ---- review sheets
    if not args.no_review:
        rdirs = [Path(args.review_dir)]
        if args.pack_review_dir:
            rdirs.append(Path(args.pack_review_dir))
        jobs = []
        for (a, d) in poses:
            seq = seqs[(a, d)]
            # source runtime x4 frames (with shadow alpha as in PR #17/18 source view)
            src_rgb, src_mask = [], []
            for t in range(seq.N):
                idx4 = sf.up4(sh.composite_idx(seq, t))
                alpha4 = seq.src_a4[t]
                src_rgb.append(rth[idx4].astype(np.float32) * alpha4[..., None])
                src_mask.append(alpha4)
            x4_rows = [('source x4 runtime', [_img_from_rgb(src_rgb[t]) for t in range(seq.N)]),
                       ('per-frame FLUX3 + g_1x', [_img_from_rgb(frames_gen[(a, d)][t]) for t in range(seq.N)]),
                       ('frozen canonical g_1x', [_img_from_rgb(frames_frozen[(a, d)][t]) for t in range(seq.N)])]
            dm_rows = [('source x4 runtime', src_rgb, src_mask),
                       ('per-frame FLUX3 + g_1x', frames_gen[(a, d)], masks_gen[(a, d)]),
                       ('frozen canonical g_1x', frames_frozen[(a, d)], masks_frozen[(a, d)])]
            jobs.append((f'strip_{a}_dir{d}_x4.png', lambda p, rows=x4_rows, a=a, d=d, seq=seq: strip_sheet(
                rows, p, f'{a} dir{d} ({COMPASS[d]}): all frames, x4 asset view (runtime hmf_l) - source | per-frame FLUX3 + g_1x_mode | frozen canonical g_1x_mode',
                'x4', seq)))
            jobs.append((f'strip_{a}_dir{d}_1x.png', lambda p, rows=dm_rows, a=a, d=d, seq=seq: strip_sheet(
                rows, p, f'{a} dir{d} ({COMPASS[d]}): all frames, 1x delivery zoom (runtime hmf_l) - source | per-frame | frozen',
                '1x', seq)))
            jobs.append((f'strip_{a}_dir{d}_1p5x.png', lambda p, rows=dm_rows, a=a, d=d, seq=seq: strip_sheet(
                rows, p, f'{a} dir{d} ({COMPASS[d]}): all frames, 1.5x delivery zoom (runtime hmf_l) - source | per-frame | frozen',
                '1p5x', seq)))
            face_rows = [('source head crop', seq.src_o4),
                         ('per-frame FLUX3 + g_1x', frames_gen[(a, d)]),
                         ('frozen canonical g_1x', frames_frozen[(a, d)])]
            jobs.append((f'face_strip_{a}_dir{d}.png', lambda p, rows=face_rows, a=a, d=d, seq=seq: face_strip_sheet(
                seq, rows, p, f'{a} dir{d} ({COMPASS[d]}): head aligned by source head-core centroid (80x80 x4 window, x2 nearest) - source | per-frame | frozen',
                cell=80, scale=2)))
            jobs.append((f'anim_{a}_dir{d}.png', lambda p, a=a, d=d, seq=seq: animation_files(
                seq, [('source', src_rgb, src_mask),
                      ('per-frame', frames_gen[(a, d)], masks_gen[(a, d)]),
                      ('frozen', frames_frozen[(a, d)], masks_frozen[(a, d)])],
                Path(p).parent, a, d)[0]))
            jobs.append((f'anim_{a}_dir{d}.gif', lambda p, a=a, d=d, seq=seq: animation_files(
                seq, [('source', src_rgb, src_mask),
                      ('per-frame', frames_gen[(a, d)], masks_gen[(a, d)]),
                      ('frozen', frames_frozen[(a, d)], masks_frozen[(a, d)])],
                Path(p).parent, a, d)[1]))
        for rdir in rdirs:
            rdir.mkdir(parents=True, exist_ok=True)
            for fname, fn in jobs:
                fn(rdir / fname)
            print('wrote review sheets to', rdir, flush=True)

    def action_summary(ev):
        keys = ['face_corr_allpairs', 'face_mad_allpairs_pct', 'face_src_corr', 'face_src_mad_pct',
                'face_detail_temporal_std_pct', 'body_mad_consec_pct']
        return {a: {k: ev['by_action'][a].get(k) for k in keys} for a in ev['by_action']}

    print(json.dumps({
        'out': str(out_path),
        'elapsed_s': round(time.time() - t0, 2),
        'cost': cost,
        'summary': {
            'per_frame_anim_g1x': action_summary(eval_gen),
            'frozen_canonical_g1x': action_summary(eval_frozen),
        },
        'palette_validation_total': {k: pv[k] for k in ['frames', 'px_x4', 'membership_violations',
                                                        'transparent_violations', 'shadow_violations',
                                                        'setrange_changed_outside', 'setrange_missed']},
        'motion': {k: {'iou_full_mean': v['motion']['iou_vs_source_full_nonshadow_mean'],
                       'iou_body_mean': v['motion']['iou_vs_source_body_mean'],
                       'centroid_err_1x': v['motion']['centroid_err_vs_source_body_1x_px'],
                       'axe_angle_range_gen': v['motion']['axe_swing']['gen_angle_deg_range_circular'],
                       'axe_angle_range_src': v['motion']['axe_swing']['source_angle_deg_range_circular'],
                       'axe_dist_range_gen': v['motion']['axe_swing']['gen_dist_norm_range'],
                       'axe_dist_range_src': v['motion']['axe_swing']['source_dist_norm_range']}
                   for k, v in per_pose.items()},
    }, indent=1))


if __name__ == '__main__':
    main()
