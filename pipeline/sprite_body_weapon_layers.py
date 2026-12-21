#!/usr/bin/env python3
"""Sprite pilot — layered route: generate the BODY without the axe, downscale
with g_1x_mode + PR #20 scale normalisation on the source BODY layer
silhouette, then composite the AUTHORED source WEAPON layer (WQLAXA1/WQLAXG1)
at its authored anchors (upscaled x4 nearest, runtime hmf_l indices) over the
generated body.

PR #22 showed FLUX 3 can draw an airborne axe with the PR #21 choreography but
the axe pops/hovers and dir0 f03/f05 revert to a held axe. The engine draws
body and weapon as separate BAM layers at the shared frame anchor (frame
top-left = (-center_x, -center_y), weapon over body). This arm takes the
weapon out of the generator entirely:

1. Per-frame FLUX 3 generation of the BODY ONLY: prompt = PR #21 body/pose
   sentence with every weapon clause stripped + explicit "right hand EMPTY,
   both hands empty, no axe in the picture"; references = PR #17 canonical
   whole-figure hi-res (identity) + the SOURCE BODY-LAYER-ONLY frame (no
   weapon layer) rendered in runtime hmf_l on grey x12 nearest.
2. Downscale with PR #18 g_1x_mode into PR #20's source-aspect area box
   computed from the SOURCE BODY LAYER non-shadow silhouette (not the
   composite); generated ground-shadow pixels and enclosed magenta
   background pockets are keyed out first (`segment_body_figure`).
3. Composite the source weapon layer frame (WQLAXA1 attack / WQLAXG1 walk)
   over the body at its authored anchor relative to the body anchor, x4
   nearest with its exact runtime hmf_l palette indices. Two alignment arms:
   - authored_anchor: exact source anchor (weapon pixel grid unchanged);
   - scaled_k: weapon warped about the source body bbox bottom-centre by the
     frame's body scale factor k (matches the generated body's scale).
   Palette / SetRange verified on every frame.
4. Evaluate with the PR #22 metrics (detached-blob check, silhouette IoU vs
   source composite, scale flicker, face consistency, style/palette) plus a
   weapon/hand landing check (weapon-body overlap and gap vs source at f0 and
   the catch/strike frame), strips (source composite | new layered | PR #22
   regen at 1x / 1.5x / x4), APNG/GIF.

Text/code + review sheets only in git; generated hi-res, refs and per-frame
assets stay in scratch (~/hd-exp/sprite-pilot/body-weapon-layers/).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sprite_anim_mitigation as mit
import sprite_anim_regen as regen
import sprite_anim_study as st
import sprite_downscale_style as ds
import sprite_face as sf
import sprite_gen_anim as ga
import sprite_gen_head as gh
import sprite_gen_head_flux3 as g3
import sprite_head_canon as sh
import sprite_palette as sp

CREATURE = sh.CREATURE
BG = ga.BG
REF_BG = regen.REF_BG
MODEL_ID = g3.MODEL_ID
API_URL = g3.API_URL
KEY_PATH = g3.KEY_PATH
HEAD_PATH = Path(__file__).resolve().parent / 'experiments' / 'sprite-anim-study-choreography.json'

# ------------------------------------------------------------- body-only prompts

STYLE_BODY = (
    "Use the first reference image (canonical whole-figure character painting) as the identity and design "
    "anchor: keep the same character identity, " + g3.IDENT + ", with the same dark iron plate armour with "
    "silver pauldrons, dark tattered tunic, brown leather trousers and boots. Ignore and DO NOT DRAW the "
    "battle axe shown in the first reference — this character has no weapon in this picture. "
    "Keep the same stylized heroic fantasy sprite proportions with a noticeably large head (head about one "
    "quarter of total height), stocky compact torso, short sturdy legs and chunky limbs, and the same "
    "painterly oil brushwork, muted desaturated cold palette and crisp dark outline. Use the second "
    "reference image (the source animation body frame showing ONLY the warrior's body and empty hands, no "
    "weapon) as the pose and motion guide: follow its facing, body orientation, limb positions and overall "
    "silhouette; draw the same body pose with empty hands. "
)
COMMON_BODY = (
    "Full-body dark fantasy RPG character painting in the style of a classic Black Isle / Icewind Dale II "
    "character sprite, entire warrior visible from head to toe, dark iron plate armour with silver "
    "pauldrons, dark tattered tunic, brown leather trousers and boots, NO weapon. Painterly oil brushwork, "
    "muted desaturated cold palette, crisp dark outline around the figure, flat solid pure magenta "
    "background (#FF00FF), no ground shadow, no text, full figure centred, feet visible. "
    "His right hand is EMPTY — no weapon, no axe in the picture; both hands empty, nothing held in either "
    "hand, no axe anywhere in the image."
)

_WEAPON_WORD = re.compile(
    r'\b(axe|blade|shaft|glint|sliver|weapon|spear|sword|shield|hilt|handle|'
    r'spinning|rotating|edge-on|end-on|angled|tumbling|foreshortened|down-screen|'
    r'following through|closing on|gripping pose|unseen toss|unseen catch|vertical at)\b', re.I)
_PHRASE_FIX = [
    ('tracking the spinning axe', 'tracking the unseen overhead point'),
    ('tracking the axe', 'tracking the overhead point'),
    ('after the axe', 'after the unseen overhead toss'),
    ('right arm reaching up and forward to meet the falling axe', 'right arm reaching up and forward'),
    ('to receive the axe', 'as if to catch something overhead'),
    ('right arm thrust out forward at full stretch', 'right arm thrust out forward at full stretch, hand open'),
    ('right arm reaching out to his right side', 'right arm reaching out to his right side, hand open'),
    ('right arm raised out to his right side', 'right arm raised out to his right side, hand open'),
]


def body_sentence(prompt):
    """PR #21 body/pose sentence with all weapon clauses removed."""
    s = prompt
    for a, b in _PHRASE_FIX:
        s = s.replace(a, b)
    parts = [x.strip() for x in s.split(',')]
    keep = [x for x in parts if x and not _WEAPON_WORD.search(x)]
    s = re.sub(r'\s+', ' ', ', '.join(keep)).strip(' ,')
    return s


def body_prompt(choreo, action, d, i, n):
    fr = regen.frame_record(choreo, action, d, i)
    return (f"{STYLE_BODY}{COMMON_BODY} Pose: {body_sentence(fr['prompt'])}. "
            f"(frame {i + 1} of {n})")


# ------------------------------------------------------- source body/weapon refs

def make_body_ref(seq, i, rth, out_path, zoom=12):
    """Source BODY layer only (no weapon layer), runtime hmf_l on neutral grey,
    x12 nearest."""
    idx = sh.composite_idx(seq, i, roles=('body',))
    rgb = np.empty(idx.shape + (3,), np.uint8)
    rgb[...] = REF_BG
    a = idx != 0
    rgb[a] = rth[idx[a]].astype(np.uint8)
    im = Image.fromarray(rgb, 'RGB').resize((idx.shape[1] * zoom, idx.shape[0] * zoom), Image.NEAREST)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_path)
    return out_path


def ensure_generation(root, seqs, poses, choreo, gen_dir, refs_dir, rth, args):
    hi_dir = gen_dir / 'hi'
    hi_dir.mkdir(parents=True, exist_ok=True)
    refs_dir.mkdir(parents=True, exist_ok=True)
    log_path = gen_dir / 'gen-log.json'
    log = json.loads(log_path.read_text()) if log_path.exists() else []
    by_key = {(r.get('action'), r.get('dir'), r.get('frame')): r
              for r in log if r.get('frame') is not None}
    tasks = []
    for (a, d) in poses:
        seq = seqs[(a, d)]
        canon_ref = root / 'gen-head-flux3' / 'hi' / f'{a}_dir{d}.png'
        if not canon_ref.exists():
            raise SystemExit(f'missing PR #17 canonical hi-res reference: {canon_ref}')
        for i in range(seq.N):
            key = (a, d, i)
            out = hi_dir / f'{a}_dir{d}_f{i:02d}.png'
            src_ref = refs_dir / f'src_body_{a}_dir{d}_f{i:02d}_x12.png'
            if not src_ref.exists():
                make_body_ref(seq, i, rth, src_ref)
            prompt = body_prompt(choreo, a, d, i, seq.N)
            if out.exists() and not args.force:
                if key not in by_key:
                    rec = {
                        'action': a, 'dir': d, 'frame': i, 'file': f'hi/{out.name}',
                        'model': MODEL_ID, 'prompt': prompt,
                        'input_references': [canon_ref.name, src_ref.name],
                        'resolution': '768', 'aspect_ratio': '3:4',
                        'elapsed_s': None, 'cost_usd': None, 'seed': None,
                        'seed_note': 'cached existing hi-res image; no API metadata for this file',
                    }
                    by_key[key] = rec
                print('gen skip (exists)', out.name, flush=True)
                continue
            if args.no_gen:
                raise SystemExit(f'--no-gen but missing hi-res frame: {out}')
            tasks.append((a, d, i, prompt, out, canon_ref, src_ref))

    def gen_one(task):
        a, d, i, prompt, out, canon_ref, src_ref = task
        last = None
        for attempt in range(3):
            try:
                if out.exists():
                    out.unlink()
                r = g3.run_openrouter(prompt, out, [canon_ref, src_ref])
                return task, r
            except Exception as e:  # noqa: BLE001
                last = e
                time.sleep(3 * (attempt + 1))
        raise RuntimeError(f'generation failed for {a}/dir{d}/f{i:02d}: {last}')

    generated = 0
    if tasks:
        with ThreadPoolExecutor(max_workers=args.workers) as ex:
            futs = {ex.submit(gen_one, t): t for t in tasks}
            for fut in as_completed(futs):
                task, r = fut.result()
                a, d, i, prompt, out, canon_ref, src_ref = task
                r.update({
                    'action': a, 'dir': d, 'frame': i, 'file': f'hi/{out.name}',
                    'seed': None,
                    'seed_note': 'OpenRouter /api/v1/images response exposes no seed and seed was not passed; generation is non-deterministic',
                })
                by_key[(a, d, i)] = r
                generated += 1
                log = [by_key[k] for k in sorted(by_key, key=lambda x: (str(x[0]), int(x[1]), int(x[2])))]
                log_path.write_text(json.dumps(log, indent=1))
                print(f"gen {a} dir{d} f{i:02d} {r['elapsed_s']}s ${r['cost_usd']} size={r['output_size']}", flush=True)
    log = [by_key[k] for k in sorted(by_key, key=lambda x: (str(x[0]), int(x[1]), int(x[2])))]
    log_path.write_text(json.dumps(log, indent=1))
    return by_key, generated


# ---------------------------------------------------- source weapon layer 1x

def weapon_layer_idx(seq, k):
    """1x union-canvas palette-index map of the weapon layer only (0 elsewhere).
    Source indices are exact runtime hmf_l indices."""
    info = seq.meta['sequences'][seq.key]
    ox, oy = info['origin']
    idx = np.zeros((seq.H, seq.W), np.uint8)
    for L in sh._anim_layers(seq):
        if L['role'] == 'body':
            continue
        fr, _ = sh._layer_frame(seq, L, k)
        if fr.get('skipped') or fr.get('all_transparent') or fr.get('placeholder_1x1'):
            continue
        bx = ox - fr['center_x']; by = oy - fr['center_y']
        x0 = max(0, bx); x1 = min(seq.W, bx + fr['width'])
        y0 = max(0, by); y1 = min(seq.H, by + fr['height'])
        if x1 <= x0 or y1 <= y0:
            continue
        li = sf.load_idx(seq.samples / fr['idx'], fr['width'], fr['height'])
        sub = idx[y0:y1, x0:x1]
        lsub = li[y0 - by:y1 - by, x0 - bx:x1 - bx]
        m = lsub != 0
        sub[m] = lsub[m]
    return idx


def warp_weapon_scale(weapon1x, k, pivot_x, pivot_y):
    """Nearest-neighbour scale of a 1x logical index canvas by factor k about
    (pivot_x, pivot_y) (pixel-centre coordinates).  k == 1 is identity."""
    if abs(k - 1.0) < 1e-6:
        return weapon1x.copy()
    H, W = weapon1x.shape
    yy, xx = np.mgrid[0:H, 0:W]
    # standard nearest: src pixel index = floor(p + (dst+0.5-p)/k)
    xs = np.floor(pivot_x + (xx + 0.5 - pivot_x) / k).astype(np.int64)
    ys = np.floor(pivot_y + (yy + 0.5 - pivot_y) / k).astype(np.int64)
    ok = (xs >= 0) & (xs < W) & (ys >= 0) & (ys < H)
    out = np.zeros_like(weapon1x)
    out[ok] = weapon1x[ys[ok], xs[ok]]
    return out


# --------------------------------------------------------- body build frame

def segment_body_figure(path):
    """Magenta key (+ grey-background fallback) with the PR #22 keying gaps
    closed for the body-only output: (a) enclosed magenta background pockets
    (e.g. the pink between the legs of a wide stance; painted bg score ~47,
    just below g3.segment_figure's enclosed-pocket threshold of 50) are keyed
    out too; (b) generated ground-shadow pixels (magenta-tinted darkened
    background, e.g. RGB ~ (71,34,48)) are keyed out; (c) tiny background-tint
    speck components < 40 px are dropped.  Returns (despilled rgb, fg)."""
    rgb, fg = regen.segment_figure_regen(path)
    raw = np.asarray(Image.open(path).convert('RGB'), np.float32)
    r, g, b = raw[..., 0], raw[..., 1], raw[..., 2]
    score = np.minimum(r, b) - g
    pink = score > 28
    tint = fg & (score > 6) & (r > g * 1.12) & (b > g * 1.02)
    fg2 = fg & ~pink & ~tint
    from scipy import ndimage
    lab, n = ndimage.label(fg2, structure=np.ones((3, 3), bool))
    if n:
        sizes = np.bincount(lab.ravel())[1:]
        keep = np.zeros(n + 1, bool)
        for c in range(1, n + 1):
            if sizes[c - 1] >= 40:
                keep[c] = True
        fg2 = keep[lab]
    return rgb, fg2


def source_body_mask(seq, i):
    """Source BODY layer non-shadow opaque silhouette on the 1x union canvas
    (weapon layer omitted, shadow index 1 excluded)."""
    idx = sh.composite_idx(seq, i, roles=('body',))
    return idx > 1


def source_body_area_box(seq, i, src_body, gi, fg_hi):
    """PR #20 source-aspect area box applied to the SOURCE BODY LAYER
    non-shadow silhouette (bbox + area) instead of the composite."""
    ys, xs = np.where(src_body)
    fx0, fy0, fx1, fy1 = int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1
    bw = fx1 - fx0
    bh = fy1 - fy0
    cx = (fx0 + fx1) / 2.0
    y1l = fy1
    a_src = float(src_body.sum())
    gen_w = gi['x1'] - gi['x0']
    gen_h = gi['y1'] - gi['y0']
    a_hi = float(fg_hi.sum())
    fill = a_hi / max(float(gen_w * gen_h), 1.0)
    k = float(np.sqrt(a_src / max(fill * bw * bh, 1e-6)))
    nw, nh = k * bw, k * bh
    if nh > y1l:
        nh = y1l
        nw = a_src / max(fill * nh, 1e-6)
    if nw > seq.W:
        nw = float(seq.W)
        nh = min(y1l, a_src / max(fill * nw, 1e-6))
    nw = max(1, int(round(nw)))
    nh = max(1, int(round(nh)))
    ox = int(round(cx - nw / 2.0))
    ox = max(0, min(seq.W - nw, ox))
    oy = int(round(y1l)) - nh
    return {'ox': ox, 'oy': oy, 'nw': nw, 'nh': nh,
            'src_body_bbox_1x': [fx0, fy0, fx1, fy1],
            'src_body_area_1x': round(a_src, 2),
            'src_body_fill_frac': round(a_src / max(bw * bh, 1), 4),
            'gen_fill_frac': round(fill, 4),
            'scale_k': round(k, 4),
            'hi_figure_bbox': [int(gi['x0']), int(gi['y0']), int(gi['x1']), int(gi['y1'])]}


def build_body_frame(seq, i, hi_path, rq, rth, src_body):
    """g_1x_mode downscale of a generated BODY-ONLY hi-res frame into PR #20's
    source-aspect area box computed from the SOURCE BODY LAYER non-shadow
    silhouette."""
    rgb_hi, fg_hi = segment_body_figure(hi_path)
    gi = g3.figure_info(rgb_hi, fg_hi)
    x0, y0, x1, y1 = gi['x0'], gi['y0'], gi['x1'], gi['y1']
    fig = rgb_hi[y0:y1, x0:x1].astype(np.uint8)
    fgm = fg_hi[y0:y1, x0:x1]
    box = source_body_area_box(seq, i, src_body, gi, fg_hi)
    ox, oy, nw, nh = box['ox'], box['oy'], box['nw'], box['nh']
    q_hi = ds.hires_palette_index(fig, fgm, rq, rth)
    q1, m1 = ds.pool_mode_indices(q_hi, fgm, nw, nh)
    q1[~m1] = 0
    qc, mc, clipped = mit._place_patch(q1, m1, seq, ox, oy)
    meta = {'hi_figure_bbox': [int(x0), int(y0), int(x1), int(y1)],
            'hi_figure_height': int(gi['H']), 'hi_figure_width': int(x1 - x0),
            'placement': {'ox': ox, 'oy': oy, 'nw': nw, 'nh': nh},
            'scale_norm': box}
    return {'q1': qc, 'm1': mc, 'clipped_logical_px': clipped,
            'clipped_x4_px': clipped * 16, 'meta': meta,
            'rgb_hi': rgb_hi, 'fg_hi': fg_hi, 'gi': gi}


def assemble_layered(seq, i, body, weapon_idx1x, rth, variant):
    """Composite weapon indices over body indices (weapon over body), repeat
    x4, build block map, verify palette contract."""
    q1 = body['q1'].copy()
    m1 = body['m1'].copy()
    wm = weapon_idx1x != 0
    q1[wm] = weapon_idx1x[wm]
    m1[wm] = True
    q4 = ds.repeat_x4(q1, 4)
    mask4 = ds.repeat_x4(m1, 4)
    bmap4 = sp.human_block_ids(q4)
    raw4 = rth[q4].astype(np.float32) * mask4[..., None]
    asset = {'q1': q1, 'mask1': m1, 'q4': q4, 'mask4': mask4, 'bmap4': bmap4,
             'raw4': raw4, 'rec4': raw4.copy(),
             'weapon_mask1': wm, 'body_mask1': body['m1'],
             'clipped_logical_px': body['clipped_logical_px'],
             'clipped_x4_px': body['clipped_x4_px'],
             'unique_indexed_colours': int(len(np.unique(q4[mask4])))}
    asset['style_stats'] = ga.summarize_style(asset)
    return asset


def weapon_body_check(seq, i, weapon_mask1, body_mask1, src_weapon_mask, src_body_mask):
    """Weapon/body landing check at 1x: overlap px and min gap, layered vs source."""
    def stats(w, b):
        if not w.any() or not b.any():
            return {'weapon_px': int(w.sum()), 'body_px': int(b.sum()),
                    'overlap_px': 0, 'gap_px': None, 'centroid_dist_px': None}
        ys, xs = np.where(w)
        yb, xb = np.where(b)
        gap = st.min_gap(w, b)
        cent = float(np.hypot(xs.mean() - xb.mean(), ys.mean() - yb.mean()))
        return {'weapon_px': int(w.sum()), 'body_px': int(b.sum()),
                'overlap_px': int((w & b).sum()), 'gap_px': gap,
                'centroid_dist_px': round(cent, 2)}
    return {'layered': stats(weapon_mask1, body_mask1),
            'source': stats(src_weapon_mask, src_body_mask)}


def mask_blobs_1x_mask(mask4):
    """Connected-component detached-blob check on the final x4 composite mask
    (same rule as PR #22 blob_analysis, on the layered x4 mask)."""
    return regen.blob_analysis(mask4)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--root', default=str(Path.home() / 'hd-exp' / 'sprite-pilot'))
    ap.add_argument('--gen-dir', default=None, help='scratch dir (default ROOT/body-weapon-layers)')
    ap.add_argument('--out', default=str(Path.home() / 'hd-exp' / 'sprite-pilot' / 'body-weapon-layers-metrics.json'))
    ap.add_argument('--review-dir', default=str(Path.home() / 'hd-exp' / 'sprite-pilot' / 'body-weapon-layers' / 'sheets'))
    ap.add_argument('--pack-review-dir', default=None)
    ap.add_argument('--assets-dir', default=None)
    ap.add_argument('--poses', default='walk:0,attack:0,attack:4')
    ap.add_argument('--workers', type=int, default=4)
    ap.add_argument('--force', action='store_true')
    ap.add_argument('--no-gen', action='store_true')
    ap.add_argument('--no-review', action='store_true')
    ap.add_argument('--game', default=str(Path.home() / '.local' / 'share' / 'iwd2r' / 'game'))
    args = ap.parse_args()

    t0 = time.time()
    root = Path(args.root)
    gen_dir = Path(args.gen_dir) if args.gen_dir else root / 'body-weapon-layers'
    refs_dir = gen_dir / 'refs'
    assets_dir = Path(args.assets_dir) if args.assets_dir else gen_dir / 'assets'
    poses = []
    for tok in args.poses.split(','):
        a, d = tok.split(':')
        poses.append((a.strip(), int(d)))

    samples = root / 'samples' / CREATURE
    meta = json.loads((root / 'seqvsframe' / 'frames' / 'meta.json').read_text())
    palette_path = samples / 'palettes' / 'CDMB1G11.pal'
    palette = sp.load_palette(palette_path)
    rth, rt_values, rt_info = gh.load_runtime_palette(palette, Path(args.game))
    rq = g3.RuntimeBlockQuantizer(rth)
    choreo = regen.load_choreo()

    seqs = {}
    for a in ga.ACTIONS:
        for d in range(9):
            seqs[(a, d)] = sf.Seq(a, d, root, samples, meta)
    comp_cache = {}
    src_comps = {}
    for (a, d) in poses:
        seq = seqs[(a, d)]
        src_comps[(a, d)] = [regen.source_composite_seq(seq, comp_cache, d, i, root)
                             for i in range(seq.N)]

    # ---- stage 1: body-only generation
    records, n_gen = ensure_generation(root, seqs, poses, choreo, gen_dir, refs_dir, rth, args)

    # ---- stage 2/3: downscale body + composite weapon (two alignment variants)
    variants = ['layered_authored_anchor', 'layered_scaled_k']
    variant_results = {}
    layered_rgb, layered_mask, body_only_rgb, body_only_mask = {}, {}, {}, {}
    for vid in variants:
        pal_total = g3.new_palette_totals()
        frames_by_pose = {}
        v_rgb, v_mask = {}, {}
        for (a, d) in poses:
            seq = seqs[(a, d)]
            rgbs, masks, frecs = [], [], []
            for i in range(seq.N):
                hi_path = gen_dir / 'hi' / f'{a}_dir{d}_f{i:02d}.png'
                if not hi_path.exists():
                    raise SystemExit(f'missing generated hi-res frame: {hi_path}')
                src_body_m = source_body_mask(seq, i)
                body = build_body_frame(seq, i, hi_path, rq, rth, src_body_m)
                box = body['meta']['scale_norm']
                k = float(box['scale_k'])
                bx0, by0, bx1, by1 = box['src_body_bbox_1x']
                pivot_x = (bx0 + bx1) / 2.0
                pivot_y = by1
                w_src = weapon_layer_idx(seq, i)
                if vid == 'layered_authored_anchor':
                    w_use = w_src
                else:
                    w_use = warp_weapon_scale(w_src, k, pivot_x, pivot_y)
                asset = assemble_layered(seq, i, body, w_use, rth, vid)
                g3.verify_frame(pal_total, asset['q4'], asset['bmap4'], asset['mask4'])
                rgbs.append(asset['rec4'])
                masks.append(asset['mask4'])
                rgb_hi, fg_hi = segment_body_figure(hi_path)
                body_hi_blobs = regen.blob_analysis(fg_hi)
                layered_blobs = mask_blobs_1x_mask(asset['mask4'])
                wb = weapon_body_check(seq, i, w_use != 0, body['m1'],
                                       src_comps[(a, d)][i]['weapon'],
                                       src_comps[(a, d)][i]['body'])
                rec = records.get((a, d, i), {})
                frecs.append({
                    'frame': i, 'hi_file': str(hi_path),
                    'hi_log': {kk: rec.get(kk) for kk in
                               ('prompt', 'model', 'input_references', 'resolution', 'aspect_ratio',
                                'elapsed_s', 'cost_usd', 'seed', 'seed_note', 'output_size') if kk in rec},
                    'body_meta': body['meta'],
                    'weapon_alignment': {
                        'variant': vid,
                        'body_scale_k': k,
                        'pivot_1x': [pivot_x, pivot_y],
                        'weapon_scaled_by_k': bool(vid == 'layered_scaled_k' and abs(k - 1.0) >= 1e-6),
                        'weapon_px_1x': int((w_use != 0).sum()),
                    },
                    'weapon_body_check': wb,
                    'generated_body_hi_blobs': body_hi_blobs,
                    'layered_x4_blobs': layered_blobs,
                    'clipping_x4_px': asset['clipped_x4_px'],
                    'unique_indexed_colours': asset['unique_indexed_colours'],
                    'style_stats': asset['style_stats'],
                    'weapon_state_source': regen.frame_record(choreo, a, d, i).get('weapon_state'),
                    'weapon_gap_source_px': regen.frame_record(choreo, a, d, i).get('weapon_body_gap_px'),
                })
                assets_dir.mkdir(parents=True, exist_ok=True)
                Image.fromarray(ds.rgba_u8(asset['rec4'], asset['mask4']), 'RGBA').save(
                    assets_dir / f'{a}_dir{d}_f{i:02d}_{vid}.png', optimize=True)
                if vid == variants[0]:
                    bm = ds.repeat_x4(body['m1'], 4)
                    Image.fromarray(ds.rgba_u8(rth[ds.repeat_x4(body['q1'], 4)].astype(np.float32) * bm[..., None], bm), 'RGBA').save(
                        assets_dir / f'{a}_dir{d}_f{i:02d}_body_only.png', optimize=True)
                    body_only_rgb.setdefault((a, d), []).append(
                        rth[ds.repeat_x4(body['q1'], 4)].astype(np.float32) * bm[..., None])
                    body_only_mask.setdefault((a, d), []).append(bm)
            v_rgb[(a, d)] = rgbs
            v_mask[(a, d)] = masks
            motion = regen.composite_motion_metrics(seq, [c['full'] for c in src_comps[(a, d)]], masks)
            body_motion = regen.composite_motion_metrics(
                seq, [c['body'] for c in src_comps[(a, d)]], body_only_mask[(a, d)])
            for j, frec in enumerate(frecs):
                if j < len(motion['frames']):
                    frec['motion'] = motion['frames'][j]
            frames_by_pose[f'{CREATURE}/{a}/dir{d}'] = {
                'box_mode': 'pr20_source_aspect_area_box_on_source_body_layer_non_shadow',
                'hi_dir': str(gen_dir / 'hi'),
                'frames': frecs,
                'motion_vs_source_composite': motion['summary'],
                'body_only_motion_vs_source_body': body_motion['summary'],
                'clipping_x4_total': int(sum(r['clipping_x4_px'] for r in frecs)),
                'clipping_x4_max_frame': int(max(r['clipping_x4_px'] for r in frecs)),
                'face_body_metrics': regen.eval_pose(seq, rgbs),
            }
        pv = pal_total
        viol = (pv['membership_violations'] + pv['transparent_violations'] + pv['shadow_violations']
                + pv['setrange_changed_outside'] + pv['setrange_missed'])
        if viol != 0:
            raise RuntimeError(f'variant {vid}: palette/SetRange contract violated ({viol} violations)')
        variant_results[vid] = {
            'label': ('g_1x_mode body (PR #20 source-aspect area box on source BODY layer non-shadow silhouette) + '
                      + ('source weapon layer at exact authored anchor x4 nearest'
                         if vid == 'layered_authored_anchor'
                         else 'source weapon layer scaled about body bbox bottom-centre by frame k, x4 nearest')),
            'palette_validation': {kk: pv[kk] for kk in
                                   ('frames', 'px_x4', 'membership_violations', 'transparent_violations',
                                    'shadow_violations', 'setrange_changed_outside', 'setrange_missed')},
            'per_pose': frames_by_pose,
        }
        if vid == variants[0]:
            layered_rgb, layered_mask = v_rgb, v_mask
        print(f'variant {vid}: palette viol 0; built {sum(len(v_rgb[p]) for p in poses)} frames', flush=True)

    # ---- PR #22 regen comparison arm (cached assets)
    pr22_dir = root / 'anim-regen' / 'assets'
    pr22_metrics_path = root / 'anim-regen-metrics.json'
    pr22_metrics = json.loads(pr22_metrics_path.read_text()) if pr22_metrics_path.exists() else None

    # ---- source composite rows for review
    src_rgb, src_mask = {}, {}
    for (a, d) in poses:
        seq = seqs[(a, d)]
        sr, sm = [], []
        for t in range(seq.N):
            idx4 = sf.up4(src_comps[(a, d)][t]['idx'])
            m4 = idx4 != 0
            sr.append(rth[idx4].astype(np.float32) * m4[..., None])
            sm.append(m4)
        src_rgb[(a, d)], src_mask[(a, d)] = sr, sm

    # ---- costs
    recs = [records[k] for k in sorted(records, key=lambda x: (str(x[0]), int(x[1]), int(x[2])))
            if k[0] in {p[0] for p in poses} and k[1] in {p[1] for p in poses}]
    times = [r['elapsed_s'] for r in recs if r.get('elapsed_s') is not None]
    costs = [r['cost_usd'] for r in recs if r.get('cost_usd') is not None]
    cost = {
        'model_id': MODEL_ID, 'endpoint': API_URL,
        'request': 'POST /api/v1/images {model, prompt, input_references[2] (PR #17 canonical whole figure, source BODY-LAYER-ONLY frame runtime hmf_l x12 nearest on grey 84), resolution=768, aspect_ratio=3:4, response_format=b64_json}',
        'frames_total': len(recs),
        'generated_this_run': n_gen,
        'n_with_cost': len(costs),
        'total_seconds': round(float(np.sum(times)), 2) if times else None,
        'mean_seconds': round(float(np.mean(times)), 2) if times else None,
        'min_seconds': round(float(np.min(times)), 2) if times else None,
        'max_seconds': round(float(np.max(times)), 2) if times else None,
        'total_usd': round(float(np.sum(costs)), 4) if costs else None,
        'mean_usd': round(float(np.mean(costs)), 4) if costs else None,
        'gen_log': {f'{r["action"]}/dir{r["dir"]}/f{r["frame"]:02d}': r for r in recs},
    }

    out = {
        'meta': {
            'creature': CREATURE, 'actions': {'walk': 10, 'attack': 14},
            'poses_tested': [f'{a}:{d}' for a, d in poses],
            'pilot': 'layered route: per-frame BODY-ONLY FLUX 3 + g_1x_mode + PR #20 source-body-layer scale normalisation + authored source weapon layer composited at anchors (upscaled x4 nearest, runtime hmf_l)',
            'model': MODEL_ID,
            'generation': {
                'resolution': '768', 'aspect_ratio': '3:4',
                'prompt_template': 'STYLE_BODY + COMMON_BODY + " Pose: <PR #21 body sentence, weapon clauses stripped>. (frame i of N)"',
                'style_body': STYLE_BODY, 'common_body': COMMON_BODY,
                'input_references': ['PR #17 canonical generated whole figure hi-res (identity/design anchor; axe in ref explicitly ignored)',
                                     'source BODY-LAYER-ONLY frame i (weapon layer omitted, runtime hmf_l, x12 nearest on grey 84)'],
                'prompts': {f'{a}/dir{d}': [body_prompt(choreo, a, d, i, seqs[(a, d)].N) for i in range(seqs[(a, d)].N)]
                            for a, d in poses},
                'seed': 'not exposed by the OpenRouter images API response and not passed; generation is non-deterministic',
            },
            'body_downscale': 'PR #18 g_1x_mode (palette-first hi-res semantic block quantise -> modal runtime palette index per 1x pixel, hard coverage > 50%, NEAREST x4) into PR #20 source-aspect area box computed from the SOURCE BODY LAYER non-shadow silhouette (bbox + area). Generated hi-res ground-shadow pixels (magenta-tinted darkened background) are keyed out before downscale, and tiny background-tint speck components < 40 px dropped.',
            'weapon_layer': 'source authored weapon BAM layer (WQLAXA1 attack / WQLAXG1 walk) per frame, exact runtime hmf_l indices, repeated x4 NEAREST, drawn over the body; authored anchor frame top-left = origin - (center_x, center_y) on the 1x union canvas',
            'weapon_alignment_variants': {
                'layered_authored_anchor': 'weapon at exact source anchor (no rescale)',
                'layered_scaled_k': 'weapon nearest-scaled by the frame body scale factor k about the source body bbox bottom-centre',
            },
            'palette_mapping': 'runtime hmf_l = [30,27,66,84,23,30,0]; g_1x_mode modal indices for body; source weapon indices verbatim; block map = human_block_ids; palette/SetRange verified over every frame',
            'palette': str(palette_path), 'palette_sha256': sp.sha256_file(palette_path),
            'runtime_palette': rt_info,
            'fidelity_caveat': 'body is per-frame FLUX 3 invented generative detail (disclosed under pipeline/fidelity.md); weapon is the original authored 1x source layer (true source pixels, nearest x4). Per-frame generation is non-deterministic; source body fidelity is low by construction.',
        },
        'cost': cost,
        'variants_order': variants,
        'variants': variant_results,
        'pr22_regen_comparison': (
            {k: pr22_metrics['variants']['regen_scale_norm_head_src_g1x']['per_pose'][k]['motion']
             for k in pr22_metrics['variants']['regen_scale_norm_head_src_g1x']['per_pose']}
            if pr22_metrics else None),
    }
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=1))
    (root / 'body-weapon-layers-metrics.json').write_text(json.dumps(out, indent=1))

    # ---- review sheets
    if not args.no_review:
        rdirs = [Path(args.review_dir)]
        if args.pack_review_dir:
            rdirs.append(Path(args.pack_review_dir))
        for rdir in rdirs:
            rdir.mkdir(parents=True, exist_ok=True)
        for (a, d) in poses:
            seq = seqs[(a, d)]
            sr, sm = src_rgb[(a, d)], src_mask[(a, d)]
            lr, lm = layered_rgb[(a, d)], layered_mask[(a, d)]
            br, bm = body_only_rgb[(a, d)], body_only_mask[(a, d)]
            pr22_rgb, pr22_mask = [], []
            pr22_ok = True
            for t in range(seq.N):
                p = pr22_dir / f'{a}_dir{d}_f{t:02d}_regen_scale_norm_head_src_g1x.png'
                if not p.exists():
                    p = pr22_dir / f'{a}_dir{d}_f{t:02d}_regen_scale_norm_g1x.png'
                if not p.exists():
                    pr22_ok = False
                    break
                arr = np.asarray(Image.open(p).convert('RGBA'))
                pr22_rgb.append(arr[..., :3].astype(np.float32) * (arr[..., 3:4] > 0))
                pr22_mask.append(arr[..., 3] > 0)
            rows_x4 = [('source composite x4', [ga._img_from_rgb(sr[t]) for t in range(seq.N)]),
                       ('new layered (body+authored wpn)', [ga._img_from_rgb(lr[t]) for t in range(seq.N)]),
                       ('new body-only (diagnostic)', [ga._img_from_rgb(br[t]) for t in range(seq.N)])]
            rows_dm = [('source composite', sr, sm),
                       ('new layered', lr, lm),
                       ('new body-only', br, bm)]
            if pr22_ok:
                rows_x4.append(('PR22 regen + head anchor', [ga._img_from_rgb(pr22_rgb[t]) for t in range(seq.N)]))
                rows_dm.append(('PR22 regen + head', pr22_rgb, pr22_mask))
            ga.strip_sheet(rows_x4, rdirs[0] / f'strip_{a}_dir{d}_x4.png',
                           f'{a} dir{d} ({ga.COMPASS[d]}): all frames x4 asset view (runtime hmf_l) - source composite | new layered | body-only | PR22 regen',
                           'x4', seq)
            ga.strip_sheet(rows_dm, rdirs[0] / f'strip_{a}_dir{d}_1x.png',
                           f'{a} dir{d} ({ga.COMPASS[d]}): all frames 1x delivery zoom - source composite | new layered | body-only | PR22 regen',
                           '1x', seq)
            ga.strip_sheet(rows_dm, rdirs[0] / f'strip_{a}_dir{d}_1p5x.png',
                           f'{a} dir{d} ({ga.COMPASS[d]}): all frames 1.5x delivery zoom - source composite | new layered | body-only | PR22 regen',
                           '1p5x', seq)
            face_rows = [('source head crop', seq.src_o4), ('new layered', lr), ('new body-only', br)]
            if pr22_ok:
                face_rows.append(('PR22 regen + head', pr22_rgb))
            ga.face_strip_sheet(seq, face_rows, rdirs[0] / f'face_strip_{a}_dir{d}.png',
                                f'{a} dir{d} ({ga.COMPASS[d]}): source-head-centroid-aligned 80x80 x4 window (x2 nearest) - source | layered | body-only | PR22')
            anim_rows = [('source composite', sr, sm), ('new layered', lr, lm)]
            if pr22_ok:
                anim_rows.append(('PR22 regen + head', pr22_rgb, pr22_mask))
            mit.animation_files_multi(seq, anim_rows, rdirs[0], a, d)
        if len(rdirs) > 1:
            import shutil
            for p in rdirs[0].glob('*'):
                if p.is_file():
                    shutil.copy2(p, rdirs[1] / p.name)
        print(f'wrote review sheets to {", ".join(str(r) for r in rdirs)}', flush=True)

    # ---- console summary
    summary = {}
    for vid in variants:
        vp = variant_results[vid]['per_pose']
        summary[vid] = {}
        for key, rec in vp.items():
            mo = rec['motion_vs_source_composite']
            fbm = rec['face_body_metrics']
            blobs = [f['generated_body_hi_blobs']['has_airborne_blob_above'] for f in rec['frames']]
            lblobs = [f['layered_x4_blobs']['has_airborne_blob_above'] for f in rec['frames']]
            summary[vid][key] = {
                'iou_composite_mean': mo['iou_vs_source_composite_mean'],
                'iou_composite_min': mo['iou_vs_source_composite_min'],
                'centroid_err': mo['centroid_err_vs_source_composite_1x_px'],
                'bbox_traj_corr': mo['bbox_traj_corr_vs_source_composite'],
                'area_rel_std_gen': mo['gen_area_rel_std'],
                'area_rel_std_src': mo['source_composite_area_rel_std'],
                'clipping_x4_total': rec['clipping_x4_total'],
                'face_corr_allpairs': fbm.get('face_corr_allpairs'),
                'face_mad_allpairs_pct': fbm.get('face_mad_allpairs_pct'),
                'body_mad_consec_pct': fbm.get('body_mad_consec_pct'),
                'body_hi_blob_frames': [i for i, b in enumerate(blobs) if b],
                'layered_detached_blob_frames': [i for i, b in enumerate(lblobs) if b],
            }
    print(json.dumps({
        'out': str(out_path),
        'elapsed_s': round(time.time() - t0, 2),
        'cost': {k: cost[k] for k in ('frames_total', 'generated_this_run', 'total_usd', 'mean_seconds', 'total_seconds')},
        'summary': summary,
    }, indent=1))


if __name__ == '__main__':
    main()
