#!/usr/bin/env python3
"""HD-pack sprite pilot — motion-transfer round 2: a CLEAN animation (beetle attack).

Owner feedback on PR #28: the human axe-toss attack (A1) came out with
"body horror" — the sprite stretches like rubber because the axe leaves the
hand and the model does not know what to do with the floating weapon.  Round 2
runs the same Wan-Animate-2 pilot (Arm 1 source-frames-driven, same graph /
weights / settings as PR #28) on a clean animation with no floating weapon:

  * human attack variants A3 (backslash) and A5 (jab) were checked first
    (pipeline/sprite_attack_variants.py): both also detach/toss the axe
    (weapon-body gap up to 19.0 / 14.4 px), so neither is a clean held-weapon
    swing; they are not run through motion transfer.
  * the beetle attack (MBETA1, 13 frames, single body layer, no weapon, fixed
    real-colour palette) is the clean non-humanoid test case, 2 facings
    S (dir0) and W (dir2), reference = the existing x4 master frame_000 per
    facing (no hosted FLUX call used).

Pack pass: per-frame foreground key -> composite_area_box scale normalisation
vs the source non-shadow silhouette -> g_1x_mode palette-first quantise to the
beetle's fixed real-colour palette (MBETA1.pal, nearest Lab over indices
2..255, modal index per 1x pixel, NEAREST x4) -> exact palette verification.

Metrics: silhouette IoU / centroid / bbox / area rel std (scale flicker) /
consecutive silhouette IoU vs source attack silhouette; frame-to-frame and
all-pairs RGB MAD / luma correlation (generated and source, all-silhouette
identity stability — the beetle has no face, so sprite_face metrics are n/a);
wall-clock, peak RSS, $0 local.  Review sheets x4 + 1x/1.5x + APNG/GIF.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import threading
import time
import uuid
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.spatial import cKDTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sprite_anim_mitigation as mit
import sprite_anim_regen as ar
import sprite_downscale_style as ds
import sprite_face as sf
import sprite_gen_anim as ga
import sprite_gen_head as gh
import sprite_gen_head_flux3 as g3
import sprite_motion_transfer as mt
import sprite_palette as sp

BEETLE = 'beetle'
ACTION = 'attack'
COMPASS = {0: 'S', 1: 'SW', 2: 'W', 3: 'NW', 4: 'N'}
DRIVE_BG = mt.DRIVE_BG
DEFAULT_FRAME_H = mt.DEFAULT_FRAME_H

POS_PROMPT = (
    "Character Description: A large monstrous black horned beetle with a glossy dark brown-black chitinous "
    "shell, a thick armoured carapace split by a central seam, a pair of curved horns and mandibles on the "
    "head, orange-brown highlights along the ridges and joints and six spiny legs. Full body, entire beetle "
    "visible, stylized heroic fantasy RPG monster sprite painting, painterly oil brushwork, crisp dark outline.\n"
    "Background description: flat solid pure white background, no ground shadow, no scenery, no text, full figure centred."
)
NEG_PROMPT = (
    "blurry, low quality, distorted, deformed legs, extra legs, bad anatomy, text, watermark, scenery, "
    "ground shadow, flickering identity, colour shift, cropped body"
)
POSE_PROMPT = (
    "A large horned beetle performing a melee attack: rearing up, raising its horned head and front legs, "
    "lunging forward to bite and gore, then settling back to guard, camera static."
)


# ------------------------------------------------------------ beetle source

class BeetleSeq:
    """Duck-typed sequence for the beetle attack cycle on its union canvas."""

    def __init__(self, root: Path, d: int, action: str = ACTION):
        self.root = root
        self.action = action
        self.d = d
        self.key = f'{BEETLE}/{action}/dir{d}'
        meta = json.loads((root / 'seqvsframe/frames/meta.json').read_text())
        info = meta['sequences'][self.key]
        self.W, self.H = info['canvas']
        self.N = info['frame_count']
        self.compass = COMPASS[d]
        fdir = root / 'seqvsframe/frames' / BEETLE / action / f'dir{d}'
        self.src_rgb, self.src_mask, self.src_shadow = [], [], []
        for t in range(self.N):
            rgba = np.asarray(Image.open(fdir / f'frame_{t:02d}.png').convert('RGBA'))
            sh = np.asarray(Image.open(fdir / f'shadow_{t:02d}.png').convert('L')) > 127
            a = rgba[..., 3] > 127
            self.src_rgb.append(rgba[..., :3].astype(np.float32))
            self.src_mask.append(a & ~sh)
            self.src_shadow.append(sh)

    def canonical_index(self):
        return 0


# ------------------------------------------------------------ palette

class FixedPaletteQuantizer:
    """Nearest-within-the-entire-fixed-palette quantiser in CIE Lab.

    Uses palette indices 2..255 (index 0 = transparent key, index 1 = black
    shadow are never written to the sprite).  Same role as the PR #18 runtime
    block quantiser for the human hmf_l palette, but for a fixed real-colour
    palette with no runtime colour ranges."""

    def __init__(self, palette_rgb):
        self.palette = palette_rgb
        self.entries = np.arange(2, 256, dtype=np.int32)
        col = palette_rgb[self.entries].astype(np.float32) / 255.0
        pc = sp.rgb2lab(col[None, :, :])[0].astype(np.float32)
        self.tree = cKDTree(pc)

    def quantize(self, rgb, mask):
        out = np.zeros(mask.shape, np.uint8)
        if mask.any():
            lab = sp.rgb2lab(rgb[mask].astype(np.float32) / 255.0)
            _, ii = self.tree.query(lab, k=1)
            out[mask] = self.entries[ii].astype(np.uint8)
        return out


def new_palette_totals():
    return {
        'frames': 0, 'px_x4': 0,
        'membership_violations': 0, 'transparent_violations': 0,
        'shadow_index_violations': 0,
        'setrange_applicable': False,
        'setrange_changed_outside': 0, 'setrange_missed': 0,
        'note': 'beetle palette is fixed real-colour (MBETA1.pal, m_falseColor=FALSE): '
                'no runtime SetRange ranges exist; every opaque pixel must be a non-zero, '
                'non-shadow palette index and every transparent pixel index 0',
    }


def verify_beetle_frame(tot, q4, mask4):
    tot['frames'] += 1
    tot['px_x4'] += int(mask4.sum())
    opaque = q4[mask4]
    tot['membership_violations'] += int((opaque == 0).sum())
    tot['transparent_violations'] += int(((~mask4) & (q4 != 0)).sum())
    tot['shadow_index_violations'] += int((opaque == 1).sum())


# ------------------------------------------------------------ prep

def make_reference_rgba(rgba_path, res, out_path):
    """Place an RGBA reference master on a flat white `res x res` canvas
    (figure height = DEFAULT_FRAME_H * res, bottom-centre), premultiplied
    LANCZOS resize — same placement as PR #28 make_reference."""
    rgba = np.asarray(Image.open(rgba_path).convert('RGBA'))
    a = rgba[..., 3] > 127
    ys, xs = np.where(a)
    y0, y1, x0, x1 = int(ys.min()), int(ys.max()) + 1, int(xs.min()), int(xs.max()) + 1
    crop = rgba[y0:y1, x0:x1]
    H, W = y1 - y0, x1 - x0
    th = int(round(DEFAULT_FRAME_H * res))
    tw = max(1, int(round(W * th / H)))
    if tw > res - 8:
        tw = res - 8
        th = max(1, int(round(H * tw / W)))
    rgb, ar_ = mt._resize_rgba_premult(crop, tw, th)
    ox = (res - tw) // 2
    oy = max(0, min(res - th, int(round(0.92 * res)) - th))
    canvas = np.full((res, res, 3), DRIVE_BG, np.float32)
    a3 = np.clip(ar_[..., None], 0, 1)
    canvas[oy:oy + th, ox:ox + tw] = rgb * a3 + canvas[oy:oy + th, ox:ox + tw] * (1 - a3)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(np.clip(canvas, 0, 255).astype(np.uint8), 'RGB').save(out_path)
    return {'rgba_input': str(rgba_path), 'out': str(out_path), 'res': res,
            'rgba_bbox': [x0, y0, x1, y1], 'placed_bbox': [ox, oy, ox + tw, oy + th]}


def make_arm1_driving(seq: BeetleSeq, res, out_dir):
    """Driving frames = source attack frames (true-colour fixed palette, no
    shadow) on white, fixed union bbox per clip, NEAREST upscale to 82 % height
    — the PR #21 / PR #28 Arm 1 x12-style recipe."""
    frames = []
    for t in range(seq.N):
        rgb = np.zeros((seq.H, seq.W, 3), np.uint8)
        m = seq.src_mask[t]
        rgb[m] = np.clip(seq.src_rgb[t], 0, 255).astype(np.uint8)[m]
        frames.append((rgb, m))
    ys, xs = np.where(np.any([m for _, m in frames], axis=0))
    y0, y1, x0, x1 = int(ys.min()), int(ys.max()) + 1, int(xs.min()), int(xs.max()) + 1
    H, W = y1 - y0, x1 - x0
    th = int(round(DEFAULT_FRAME_H * res))
    tw = max(1, int(round(W * th / H)))
    if tw > res - 8:
        tw = res - 8
        th = max(1, int(round(H * tw / W)))
    ox, oy = (res - tw) // 2, max(0, min(res - th, int(round(0.92 * res)) - th))
    out_dir.mkdir(parents=True, exist_ok=True)
    for t, (rgb, m) in enumerate(frames):
        crop = rgb[y0:y1, x0:x1].copy()
        mc = m[y0:y1, x0:x1]
        crop[~mc] = DRIVE_BG
        im = Image.fromarray(crop, 'RGB').resize((tw, th), Image.NEAREST)
        canvas = Image.new('RGB', (res, res), DRIVE_BG)
        canvas.paste(im, (ox, oy))
        canvas.save(out_dir / f'f{t:02d}.png')
    return {'driver': 'arm1_source_sprite_frames', 'res': res,
            'union_bbox_1x': [x0, y0, x1, y1], 'placed_bbox': [ox, oy, ox + tw, oy + th],
            'scale': 'NEAREST', 'n_frames': seq.N,
            'source_scale_1x_to_drive': round((ox + tw - ox) / W, 3) if W else None}


# ------------------------------------------------------------ ComfyUI run

def _run_clip(arm, d, frames_dir, ref_path, res, seed, steps, out_raw, log_path,
              timeout=7200, use_cache=True, poll_s=0.5):
    seq_n = len(sorted(frames_dir.glob('f*.png')))
    length = int(4 * np.ceil((seq_n - 1) / 4.0) + 1) if seq_n > 1 else 1
    tag = f'mt2_{arm}_attack_dir{d}_{uuid.uuid4().hex[:8]}'
    in_sub = mt.COMFY_ROOT / 'input' / 'mt2' / tag
    in_sub.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ref_path, in_sub / 'ref.png')
    for k in range(seq_n):
        shutil.copyfile(frames_dir / f'f{k:02d}.png', in_sub / f'f{k:02d}.png')
    drive_names = [f'mt2/{tag}/f{k:02d}.png' for k in range(seq_n)]
    wf = mt.build_workflow('mt2/' + tag + '/ref.png', drive_names, res, length, seed,
                           steps=steps, use_cache=use_cache, pose_prompt=POSE_PROMPT,
                           pos_prompt=POS_PROMPT, neg_prompt=NEG_PROMPT,
                           prefix='mt2/' + tag)
    pid = mt._server_pid()
    peak = [0.0]
    stop = threading.Event()

    def poll():
        while not stop.is_set():
            if pid:
                peak[0] = max(peak[0], mt._rss_gb(pid))
            time.sleep(0.5)

    th = threading.Thread(target=poll, daemon=True)
    th.start()
    t0 = time.time()
    resp = mt._req('/prompt', {'prompt': wf, 'client_id': 'mt2-pilot'})
    prompt_id = resp['prompt_id']
    outs = []
    while True:
        if time.time() - t0 > timeout:
            stop.set(); th.join(timeout=1)
            raise TimeoutError(f'ComfyUI prompt {prompt_id} timed out after {timeout}s')
        h = mt._req(f'/history/{prompt_id}')
        if prompt_id in h:
            entry = h[prompt_id]
            st_ = entry.get('status', {})
            if st_.get('status_str') == 'error' or (st_.get('completed') is False and not st_.get('success')):
                stop.set(); th.join(timeout=1)
                raise RuntimeError(f'ComfyUI error: {json.dumps(st_)[:4000]}')
            outs = entry.get('outputs', {}).get('99', {}).get('images', [])
            if outs:
                break
        time.sleep(poll_s)
    elapsed = time.time() - t0
    stop.set(); th.join(timeout=1)
    out_raw.mkdir(parents=True, exist_ok=True)
    saved = sorted(outs, key=lambda o: o['filename'])
    for k, o in enumerate(saved[:seq_n]):
        src = mt.COMFY_ROOT / 'output' / o.get('subfolder', '') / o['filename']
        shutil.copyfile(src, out_raw / f'frame_{k:02d}.png')
    rec = {
        'arm': arm, 'creature': BEETLE, 'action': ACTION, 'dir': d,
        'clip': f'{ACTION}_dir{d}', 'compass': COMPASS[d],
        'frames_driving': seq_n, 'length_padded': length, 'res': res,
        'steps': steps, 'seed': seed, 'cache': use_cache,
        'elapsed_s': round(elapsed, 2), 'peak_server_rss_gb': round(peak[0], 2),
        'prompt_id': prompt_id, 'outputs_saved': len(saved),
        'out_raw': str(out_raw),
        'prompts': {'positive': POS_PROMPT, 'negative': NEG_PROMPT, 'positive_pose': POSE_PROMPT},
    }
    logs = json.loads(log_path.read_text()) if log_path.exists() else []
    logs = [r for r in logs if not (r['arm'] == arm and r['clip'] == f'{ACTION}_dir{d}')]
    logs.append(rec)
    log_path.write_text(json.dumps(logs, indent=1))
    print(f'[run] {arm} {ACTION} dir{d} ({COMPASS[d]}): {elapsed:.1f}s peak_rss {peak[0]:.1f} GB -> {out_raw}', flush=True)
    return rec


# ------------------------------------------------------------ pack pass

def build_beetle_frame_asset(seq, i, rgb_hi, fg_hi, rq, rth, src_full):
    gi = g3.figure_info(rgb_hi, fg_hi)
    x0, y0, x1, y1 = gi['x0'], gi['y0'], gi['x1'], gi['y1']
    fig = rgb_hi[y0:y1, x0:x1].astype(np.uint8)
    fgm = fg_hi[y0:y1, x0:x1]
    box = ar.box_for_frame(seq, i, gi, fg_hi, {'full': src_full}, 'composite_area_box')
    ox, oy, nw, nh = box['ox'], box['oy'], box['nw'], box['nh']
    q_hi = rq.quantize(fig.astype(np.float32), fgm)
    q1, m1 = ds.pool_mode_indices(q_hi, fgm, nw, nh)
    q1[~m1] = 0
    qc, mc, clipped = mit._place_patch(q1, m1, seq, ox, oy)
    q4 = ds.repeat_x4(qc, 4)
    mask4 = ds.repeat_x4(mc, 4)
    raw4 = rth[q4].astype(np.float32) * mask4[..., None]
    rec4 = raw4.copy()
    style = ds.style_stats(rec4, mask4)
    uniq = int(len(np.unique(q4[mask4])))
    style['unique_indexed_colours'] = uniq
    style['unique_raw_colours'] = uniq
    style['block_px'] = {'fixed_real_colour_palette': int(mask4.sum())}
    asset = {
        'q4': q4, 'mask4': mask4, 'raw4': raw4, 'rec4': rec4,
        'q1': qc, 'mask1': mc,
        'clipped_logical_px': clipped, 'clipped_x4_px': clipped * 16,
        'unique_indexed_colours': uniq,
        'meta': {'hi_figure_bbox': [int(x0), int(y0), int(x1), int(y1)],
                 'hi_figure_height': int(gi['H']), 'hi_figure_width': int(x1 - x0),
                 'placement': {'ox': ox, 'oy': oy, 'nw': nw, 'nh': nh},
                 'scale_norm': box},
        'style_stats': style,
    }
    return asset


def consistency_metrics(recs, masks):
    """All-pairs and consecutive RGB MAD (% full scale) / luma correlation over
    common opaque pixels of a frame list (works on 1x source or x4 output)."""
    T = len(recs)
    lums = [sf.luma(r) for r in recs]

    def pair(i, j):
        m = masks[i] & masks[j]
        if int(m.sum()) < 16:
            return None
        mad = float(np.abs(recs[i] - recs[j])[m].mean()) / 255.0 * 100.0
        corr = sf._corr(lums[i], lums[j], m)
        return mad, corr

    ap, cs = [], []
    for i in range(T):
        for j in range(i + 1, T):
            v = pair(i, j)
            if v is not None:
                ap.append(v)
    for i in range(T):
        v = pair(i, (i + 1) % T)
        if v is not None:
            cs.append(v)

    def mean(xs, idx):
        vals = [x[idx] for x in xs if x[idx] is not None and np.isfinite(x[idx])]
        return round(float(np.mean(vals)), 4) if vals else None

    return {
        'allpairs_mad_pct': mean(ap, 0), 'allpairs_corr': mean(ap, 1),
        'consec_mad_pct': mean(cs, 0), 'consec_corr': mean(cs, 1),
        'n_pairs': len(ap), 'n_consec': len(cs),
    }


def raw_shape_metrics(raw_dir: Path):
    """Shape-stability of the RAW generated 384^2 frames before the pack pass:
    per-frame foreground bbox aspect ratio (w/h), height/width/area rel std and
    fill-fraction range.  A rubber-stretch failure shows up as a large aspect
    ratio swing in the raw frames; the pack pass normalisation box cannot hide
    it here."""
    fs = sorted(Path(raw_dir).glob('frame_*.png'))
    if not fs:
        return None
    ws, hs, areas, asps, fills = [], [], [], [], []
    for f in fs:
        rgb, fg, _bg = mt.segment_generated(f)
        gi = g3.figure_info(rgb, fg)
        w = gi['x1'] - gi['x0']
        h = gi['y1'] - gi['y0']
        ws.append(w); hs.append(h); areas.append(int(fg.sum()))
        asps.append(w / max(h, 1e-6))
        fills.append(float(fg.sum()) / max(w * h, 1))
    ws = np.asarray(ws, np.float64); hs = np.asarray(hs, np.float64)
    areas = np.asarray(areas, np.float64); asps = np.asarray(asps, np.float64)
    fills = np.asarray(fills, np.float64)
    return {
        'n_frames': len(fs),
        'aspect_ratio_min': round(float(asps.min()), 3),
        'aspect_ratio_max': round(float(asps.max()), 3),
        'aspect_ratio_range': round(float(asps.max() - asps.min()), 3),
        'aspect_ratio_rel_std': round(float(asps.std() / max(asps.mean(), 1e-6)), 4),
        'height_rel_std': round(float(hs.std() / max(hs.mean(), 1e-6)), 4),
        'width_rel_std': round(float(ws.std() / max(ws.mean(), 1e-6)), 4),
        'area_rel_std': round(float(areas.std() / max(areas.mean(), 1e-6)), 4),
        'fill_fraction_range': round(float(fills.max() - fills.min()), 3),
    }


def walk_control_analysis(pr28_metrics: Path, raw_root: Path):
    """Quantify the 'rubber stretch' on the PR #28 human clips: raw generated
    frame aspect-ratio swing (before pack-pass normalisation), plus the key
    PR #28 numbers for the walk vs toss comparison."""
    if not pr28_metrics.exists():
        return None
    m = json.loads(pr28_metrics.read_text())
    out = {}
    for arm in ('arm1', 'arm2'):
        armout = {}
        for key, rec in m['arms'][arm]['per_pose'].items():
            clip = rec['clip']
            armout[key] = {
                'iou_mean': rec['motion'].get('iou_vs_source_composite_mean'),
                'centroid_err_mean': rec['motion'].get('centroid_err_vs_source_composite_1x_px', {}).get('mean'),
                'body_mad_consec_pct': rec['face_body_metrics'].get('body_mad_consec_pct'),
                'face_mad_allpairs_pct': rec['face_body_metrics'].get('face_mad_allpairs_pct'),
                'gen_head_corr_allpairs': rec['generated_head_metrics'].get('face_corr_allpairs'),
                'gen_head_mad_allpairs_pct': rec['generated_head_metrics'].get('face_mad_allpairs_pct'),
                'raw_shape': raw_shape_metrics(raw_root / arm / clip),
            }
        out[arm] = armout
    out['source'] = str(pr28_metrics)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--root', default=str(Path.home() / 'hd-exp' / 'sprite-pilot'))
    ap.add_argument('--out-dir', default=None, help='scratch dir (default ROOT/motion-transfer-2)')
    ap.add_argument('--out', default=str(Path.home() / 'hd-exp' / 'sprite-pilot' / 'motion-transfer-2-metrics.json'))
    ap.add_argument('--review-dir', default=str(Path.home() / 'hd-exp' / 'sprite-pilot' / 'motion-transfer-2' / 'sheets'))
    ap.add_argument('--pack-review-dir', default=str(Path(__file__).resolve().parent.parent /
                                                     'pack/review/sprite-pilot-1/motion-transfer-2'))
    ap.add_argument('--poses', default='attack:0,attack:2')
    ap.add_argument('--arms', default='arm1')
    ap.add_argument('--res', type=int, default=384)
    ap.add_argument('--steps', type=int, default=6)
    ap.add_argument('--seed', type=int, default=12345)
    ap.add_argument('--timeout', type=int, default=7200)
    ap.add_argument('--no-cache', action='store_true')
    ap.add_argument('--stage', default='all', choices=['prep', 'run', 'post', 'all'])
    ap.add_argument('--force', action='store_true')
    ap.add_argument('--no-review', action='store_true')
    args = ap.parse_args()

    t_start = time.time()
    root = Path(args.root)
    work = Path(args.out_dir) if args.out_dir else root / 'motion-transfer-2'
    inputs = work / 'inputs'
    raw = work / 'raw'
    assets_dir = work / 'assets'
    sheets_dir = Path(args.review_dir)
    log_path = work / 'run-log.json'
    poses = []
    for tok in args.poses.split(','):
        a, d = tok.split(':')
        poses.append((a.strip(), int(d)))
    arms = [x.strip() for x in args.arms.split(',') if x.strip()]

    seqs = {(a, d): BeetleSeq(root, d, a) for (a, d) in poses}
    palette_path = root / 'samples' / BEETLE / 'palettes' / 'MBETA1.pal'
    rth = sp.load_palette(palette_path)
    pal_info = {
        'path': str(palette_path), 'sha256': sp.sha256_file(palette_path),
        'model': 'fixed real-colour palette (no runtime SetRange ranges)',
        'transparent_index': 0, 'shadow_index': 1,
        'quantiser': 'nearest Lab over palette indices 2..255, modal index per 1x logical pixel, NEAREST x4',
    }

    # ---- prep
    prep_meta = {}
    if args.stage in ('prep', 'all'):
        prep_meta_path = work / 'prep.json'
        prep_meta = json.loads(prep_meta_path.read_text()) if prep_meta_path.exists() else {}
        for (a, d) in poses:
            seq = seqs[(a, d)]
            clip = f'{a}_dir{d}'
            pm = {}
            if 'arm1' in arms:
                master = (root / 'seqvsframe/masters/beetle/attack' / f'dir{d}' /
                          'frame/frame_000.png')
                pm['ref'] = make_reference_rgba(master, args.res, inputs / 'ref' / f'{clip}.png')
                pm['arm1'] = make_arm1_driving(seq, args.res, inputs / 'arm1' / clip)
            prep_meta[clip] = pm
            print(f'[prep] {clip} ({COMPASS[d]}): ref + {len(arms)} driving clip at {args.res}px', flush=True)
        work.mkdir(parents=True, exist_ok=True)
        (work / 'prep.json').write_text(json.dumps(prep_meta, indent=1))
    else:
        p = work / 'prep.json'
        if p.exists():
            prep_meta = json.loads(p.read_text())

    # ---- run
    run_records = {}
    if args.stage in ('run', 'all'):
        logs = json.loads(log_path.read_text()) if log_path.exists() else []
        cached = {(r['arm'], r['clip'], r.get('res'), r.get('steps'), r.get('seed')): r for r in logs}
        for arm in arms:
            for (a, d) in poses:
                clip = f'{a}_dir{d}'
                key = (arm, clip, args.res, args.steps, args.seed)
                out_raw = raw / arm / clip
                if key in cached and not args.force and out_raw.exists() and \
                        len(list(out_raw.glob('frame_*.png'))) >= seqs[(a, d)].N:
                    run_records[(arm, clip)] = cached[key]
                    print(f'[run] {arm} {clip}: cached ({cached[key]["elapsed_s"]}s)', flush=True)
                    continue
                ref_path = inputs / 'ref' / f'{clip}.png'
                frames_dir = inputs / arm / clip
                if not ref_path.exists() or not frames_dir.exists():
                    raise SystemExit(f'missing prep inputs for {arm} {clip} — run --stage prep first')
                rec = _run_clip(arm, d, frames_dir, ref_path, args.res, args.seed, args.steps,
                                out_raw, log_path, timeout=args.timeout, use_cache=not args.no_cache)
                run_records[(arm, clip)] = rec
    else:
        logs = json.loads(log_path.read_text()) if log_path.exists() else []
        for arm in arms:
            for (a, d) in poses:
                clip = f'{a}_dir{d}'
                for r in logs:
                    if r['arm'] == arm and r['clip'] == clip:
                        run_records[(arm, clip)] = r

    if args.stage == 'prep':
        print(json.dumps({'stage': 'prep', 'res': args.res, 'clips': list(prep_meta)}, indent=1))
        return

    # ---- post pass + scoring
    rq = FixedPaletteQuantizer(rth)
    results = {}
    eval_rows = {}
    for arm in arms:
        pal_total = new_palette_totals()
        arm_res = {'label': arm, 'per_pose': {}}
        per_pose_rgb, per_pose_mask = {}, {}
        for (a, d) in poses:
            seq = seqs[(a, d)]
            clip = f'{a}_dir{d}'
            raw_dir = raw / arm / clip
            rgbs, masks, q1s, frecs = [], [], [], []
            for i in range(seq.N):
                p = raw_dir / f'frame_{i:02d}.png'
                if not p.exists():
                    raise SystemExit(f'missing generated frame: {p}')
                rgb_hi, fg_hi, bg_est = mt.segment_generated(p)
                asset = build_beetle_frame_asset(seq, i, rgb_hi, fg_hi, rq, rth, seq.src_mask[i])
                verify_beetle_frame(pal_total, asset['q4'], asset['mask4'])
                rgbs.append(asset['rec4'])
                masks.append(asset['mask4'])
                q1s.append(asset['q1'].copy())
                assets_dir.mkdir(parents=True, exist_ok=True)
                Image.fromarray(ds.rgba_u8(asset['rec4'], asset['mask4']), 'RGBA').save(
                    assets_dir / f'{arm}_{clip}_f{i:02d}.png', optimize=True)
                frecs.append({
                    'frame': i, 'raw_file': str(p),
                    'bg_estimate_rgb': [round(v, 1) for v in bg_est],
                    'hi_figure_bbox': asset['meta']['hi_figure_bbox'],
                    'hi_figure_height': asset['meta']['hi_figure_height'],
                    'placement_1x': asset['meta']['placement'],
                    'scale_norm': asset['meta']['scale_norm'],
                    'clipping_x4_px': asset['clipped_x4_px'],
                    'unique_indexed_colours': asset['unique_indexed_colours'],
                    'style_stats': asset['style_stats'],
                })
            per_pose_rgb[(a, d)] = rgbs
            per_pose_mask[(a, d)] = masks
            motion = ar.composite_motion_metrics(seq, seq.src_mask, masks)
            for j, fr in enumerate(frecs):
                if j < len(motion['frames']):
                    fr['motion'] = motion['frames'][j]
            gen_cons = consistency_metrics(rgbs, masks)
            src_rgb_x4 = [sf.up4(seq.src_rgb[t] * seq.src_mask[t][..., None]) for t in range(seq.N)]
            src_mask_x4 = [sf.up4(seq.src_mask[t]) for t in range(seq.N)]
            src_cons = consistency_metrics(src_rgb_x4, src_mask_x4)
            arm_res['per_pose'][f'{BEETLE}/{a}/dir{d}'] = {
                'clip': clip, 'compass': COMPASS[d], 'n_frames': seq.N,
                'run': {k: v for k, v in run_records.get((arm, clip), {}).items() if k != 'prompts'},
                'prompts': (run_records.get((arm, clip), {}) or {}).get('prompts'),
                'frames': frecs,
                'motion': motion['summary'],
                'raw_shape': raw_shape_metrics(raw_dir),
                'consistency': {
                    'generated': gen_cons, 'source': src_cons,
                    'note': 'RGB MAD (% full 8-bit range) / luma correlation over common opaque '
                            'silhouette pixels; all-pairs and consecutive incl. loop wrap',
                },
                'face_body_metrics': {
                    'applicable': False,
                    'note': 'beetle has no human face/head-core (no hair/skin palette ranges); '
                            'sprite_face source-head metrics are n/a — silhouette consistency replaces them',
                },
                'clipping_x4_total': int(sum(r['clipping_x4_px'] for r in frecs)),
                'clipping_x4_max_frame': int(max(r['clipping_x4_px'] for r in frecs)),
            }
        viol = (pal_total['membership_violations'] + pal_total['transparent_violations']
                + pal_total['shadow_index_violations']
                + pal_total['setrange_changed_outside'] + pal_total['setrange_missed'])
        if viol != 0:
            raise RuntimeError(f'{arm}: palette contract violated ({viol} violations)')
        arm_res['palette_validation'] = {k: pal_total[k] for k in
                                         ('frames', 'px_x4', 'membership_violations',
                                          'transparent_violations', 'shadow_index_violations',
                                          'setrange_applicable', 'setrange_changed_outside',
                                          'setrange_missed', 'note')}
        results[arm] = arm_res
        eval_rows[arm] = (per_pose_rgb, per_pose_mask)
        print(f'[post] {arm}: palette viol 0; built {sum(len(per_pose_rgb[p]) for p in poses)} frames', flush=True)

    # ---- costs
    costs = {}
    for arm in arms:
        recs = [run_records[(arm, f'{a}_dir{d}')] for (a, d) in poses if (arm, f'{a}_dir{d}') in run_records]
        times = [r['elapsed_s'] for r in recs]
        costs[arm] = {
            'model_repo': mt.MODEL_REPO,
            'model_files': mt.MODEL_FILES,
            'download_gb_total': round(sum(mt.MODEL_FILES.values()) / 1e9, 2),
            'weights_note': 'existing PR #28 weights reused from ~/hd-exp/seedvr2/ComfyUI/models; '
                            'no new download and no FLUX-3 / hosted API call in this round',
            'clips': len(recs),
            'wall_clock_s': {r['clip']: r['elapsed_s'] for r in recs},
            'total_s': round(float(np.sum(times)), 2) if times else None,
            'mean_s': round(float(np.mean(times)), 2) if times else None,
            'usd_per_clip': 0.0, 'usd_total': 0.0,
            'note': 'self-hosted local inference on Apple M5 Max (MPS), no API cost',
        }

    variants_path = work / 'variants.json'
    variants = json.loads(variants_path.read_text()) if variants_path.exists() else None
    pr28 = walk_control_analysis(root / 'motion-transfer/motion-transfer-metrics.json',
                                 root / 'motion-transfer/raw')

    out = {
        'meta': {
            'creature': BEETLE,
            'actions': {ACTION: 13},
            'poses_tested': [f'{a}:{d}' for a, d in poses],
            'arms': arms,
            'pilot': 'round 2 — Wan-Animate-2 motion transfer (Arm 1 source-frames-driven) on a CLEAN '
                     'animation without a floating weapon: beetle attack, dir0 S + dir2 W',
            'model': {
                'family': 'Wan2.2-Animate-2-14B',
                'repo': mt.MODEL_REPO,
                'comfy_checkpoint': mt.UNET, 'lora': mt.LORA,
                'text_encoder': mt.CLIP, 'clip_vision': mt.CLIP_VISION, 'vae': mt.VAE,
                'graph': 'same PR #28 graph: WanAnimate2ToVideo + WanAnimate2Cache (cpu) + '
                         'ModelSamplingSD3 shift 5 + BasicScheduler simple 6 steps + '
                         'KSamplerSelect lcm + SamplerCustom cfg 1 + TrimVideoLatent + VAEDecode; '
                         'driving frames as ImageBatch of LoadImage PNGs; length padded to 4k+1',
                'prompts': {'positive': POS_PROMPT, 'negative': NEG_PROMPT, 'positive_pose': POSE_PROMPT},
                'resolution': args.res, 'steps': args.steps, 'seed': args.seed,
                'cache': not args.no_cache,
            },
            'arm_definitions': {
                'arm1': 'reference = existing x4 master frame_000 per facing (beetle attack dir0/dir2); '
                        'driving = source attack frames (non-shadow true colour) on white, fixed union '
                        'bbox, NEAREST upscale to 82 % height (same recipe as PR #28 Arm 1)',
                'arm2': 'not run: no Blender beetle rig exists; PR #28 Arm 2 required per-clip keyframes, '
                        'not available for a different animation',
            },
            'pack_pass': 'per-frame foreground key (border-median flat background + border/enclosed '
                         'component keying, 1 px opening, min component filter) -> PR #20 '
                         'composite_area_box scale normalisation vs source non-shadow silhouette -> '
                         'g_1x_mode palette-first quantise to fixed beetle palette MBETA1.pal '
                         '(nearest Lab over indices 2..255 at hi-res -> modal index per 1x logical '
                         'pixel -> NEAREST x4) -> exact palette membership verification',
            'box_mode': 'composite_area_box',
            'palette': pal_info,
            'fidelity_caveat': 'whole creature is generative repaint driven by the reference master; '
                               'not source pixels (pipeline/fidelity.md).',
        },
        'human_attack_variants': variants,
        'pr28_walk_control_analysis': pr28,
        'prep': prep_meta,
        'cost': costs,
        'arms': results,
    }
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=1))
    (work / 'motion-transfer-2-metrics.json').write_text(json.dumps(out, indent=1))
    print(f'[post] wrote {out_path}', flush=True)

    # ---- review sheets
    if not args.no_review:
        rdirs = [sheets_dir]
        if args.pack_review_dir:
            rdirs.append(Path(args.pack_review_dir))
        for rdir in rdirs:
            rdir.mkdir(parents=True, exist_ok=True)
        labels = {'arm1': 'arm1 source-driven (motion transfer)'}
        for (a, d) in poses:
            seq = seqs[(a, d)]
            src_rgb_x4 = [sf.up4(seq.src_rgb[t] * seq.src_mask[t][..., None]) for t in range(seq.N)]
            src_mask_x4 = [sf.up4(seq.src_mask[t]) for t in range(seq.N)]
            rows_x4 = [('source composite x4', [ga._img_from_rgb(src_rgb_x4[t]) for t in range(seq.N)])]
            rows_dm = [('source composite', src_rgb_x4, src_mask_x4)]
            anim_rows = [('source composite', src_rgb_x4, src_mask_x4)]
            for arm in arms:
                rgbs, masks = eval_rows[arm]
                rows_x4.append((labels.get(arm, arm), [ga._img_from_rgb(rgbs[(a, d)][t]) for t in range(seq.N)]))
                rows_dm.append((labels.get(arm, arm), rgbs[(a, d)], masks[(a, d)]))
                anim_rows.append((labels.get(arm, arm), rgbs[(a, d)], masks[(a, d)]))
            title = f'beetle {a} dir{d} ({COMPASS[d]}): all frames x4 asset view (fixed palette) - source | motion-transfer'
            ga.strip_sheet(rows_x4, rdirs[0] / f'strip_{a}_dir{d}_x4.png', title, 'x4', seq)
            ga.strip_sheet(rows_dm, rdirs[0] / f'strip_{a}_dir{d}_1x.png',
                           f'beetle {a} dir{d} ({COMPASS[d]}): all frames 1x delivery zoom - source | motion-transfer',
                           '1x', seq)
            ga.strip_sheet(rows_dm, rdirs[0] / f'strip_{a}_dir{d}_1p5x.png',
                           f'beetle {a} dir{d} ({COMPASS[d]}): all frames 1.5x delivery zoom - source | motion-transfer',
                           '1p5x', seq)
            mit.animation_files_multi(seq, anim_rows, rdirs[0], a, d)
        if len(rdirs) > 1:
            for p in rdirs[0].glob('*'):
                if p.is_file():
                    shutil.copy2(p, rdirs[1] / p.name)
        print(f'[post] wrote review sheets to {", ".join(str(r) for r in rdirs)}', flush=True)

    summary = {}
    for arm in arms:
        summary[arm] = {}
        for key, rec in results[arm]['per_pose'].items():
            mo = rec['motion']
            co = rec['consistency']
            summary[arm][key] = {
                'iou_composite_mean': mo['iou_vs_source_composite_mean'],
                'iou_composite_min': mo['iou_vs_source_composite_min'],
                'centroid_err': mo['centroid_err_vs_source_composite_1x_px'],
                'area_rel_std_gen': mo['gen_area_rel_std'],
                'area_rel_std_src': mo['source_composite_area_rel_std'],
                'consec_silhouette_iou_gen': mo['silhouette_consec_iou_mean'],
                'consec_silhouette_iou_src': mo['source_composite_consec_iou_mean'],
                'gen_consec_mad_pct': co['generated']['consec_mad_pct'],
                'src_consec_mad_pct': co['source']['consec_mad_pct'],
                'gen_consec_corr': co['generated']['consec_corr'],
                'gen_allpairs_mad_pct': co['generated']['allpairs_mad_pct'],
                'gen_allpairs_corr': co['generated']['allpairs_corr'],
                'raw_aspect_range': (rec.get('raw_shape') or {}).get('aspect_ratio_range'),
                'raw_aspect_rel_std': (rec.get('raw_shape') or {}).get('aspect_ratio_rel_std'),
                'clipping_x4_total': rec['clipping_x4_total'],
                'elapsed_s': rec['run'].get('elapsed_s'),
            }
    print(json.dumps({'out': str(out_path), 'elapsed_s': round(time.time() - t_start, 2),
                      'summary': summary}, indent=1))


if __name__ == '__main__':
    main()
