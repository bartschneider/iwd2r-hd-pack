#!/usr/bin/env python3
"""Sprite pilot: regenerate walk + attack frames with the TRUE choreography.

PR #19 generated per-frame FLUX 3 figures from prompts that described a held
"overhead swing" and from body-layer-only source refs; PR #21 studied the
source animation properly and found the attack is an AXE-TOSS attack (toss f1,
axe airborne ~50 px above the head spinning f2-f6, caught + forward/low strike
f7-f8, arcs back up the right side to guard f9-f13) and the walk carries the
axe in the right hand with no swing.

This arm regenerates the frames with:

1. Prompt = the PR #21 choreography sentence for that action x direction x
   frame (``experiments/sprite-anim-study-choreography.json``) wrapped in the
   PR #17 style / chunky-proportion / identity wording, plus an explicit
   weapon-state sentence (airborne axe drawn whole in mid-air with an empty
   hand vs held whole in the right hand).
2. ``input_references`` = the SOURCE COMPOSITE frame for that frame (body +
   weapon composited at the shared anchor, runtime ``hmf_l``, x12 nearest) so
   the airborne axe is visible in the reference, plus the PR #17 canonical
   whole-figure hi-res (identity/design anchor).  Portrait is NOT used here.
3. Downscale with PR #18 ``g_1x_mode`` + PR #20 source-aspect scale
   normalisation.  Because the generated foreground now contains the airborne
   axe (not just the body), the normalisation box is computed against the
   source COMPOSITE (body+weapon, non-shadow) silhouette using PR #20's
   area-box formula (``composite_area_box``); alternatives (literal PR #20
   body box, composite height match) are available via --box-mode.
4. Evaluate BOTH without and with the PR #20 canonical-head anchor
   (``scale_norm_*_g1x`` / ``scale_norm_head_src_g1x``), palette / SetRange
   exact on every frame, silhouette IoU / bbox trajectory / scale flicker /
   face+body consistency vs source composite, plus a frame-by-frame weapon
   position check (is there a detached axe blob above the body at f2-f6?).
5. Review strips: source composite | new generated | new + head anchor | old
   PR #19 at 1x / 1.5x / x4, face strips, APNG/GIF.

Text/code + review sheets only in git; generated hi-res, refs and per-frame
assets stay in scratch (~/hd-exp/sprite-pilot/anim-regen/).
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sprite_anim_mitigation as mit
import sprite_anim_study as st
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
REF_BG = (84, 84, 84)
KEY = ga.KEY
MODEL_ID = g3.MODEL_ID
API_URL = g3.API_URL
REF_DIR = Path(__file__).resolve().parent / 'experiments'
CHOREO_PATH = REF_DIR / 'sprite-anim-study-choreography.json'

# ------------------------------------------------------------- prompts

STYLE_PRE = (
    "Use the first reference image (canonical whole-figure character painting) as the identity and design "
    "anchor: keep the same character identity, " + g3.IDENT + ", with the same dark iron plate armour with silver pauldrons, dark "
    "tattered tunic, brown leather trousers and boots, and the same large battle axe with a broad crescent blade. "
    "Keep the same stylized heroic fantasy sprite proportions with a noticeably large head (head about one quarter "
    "of total height), stocky compact torso, short sturdy legs and chunky limbs, and the same painterly oil "
    "brushwork, muted desaturated cold palette and crisp dark outline. Use the second reference image (composited "
    "source animation frame showing the figure AND the battle axe at their exact positions for this frame) as the "
    "pose, motion and weapon-position guide: follow its facing, body orientation, limb positions, overall "
    "silhouette and the battle axe's exact position and angle. "
)
COMMON = (
    "Full-body dark fantasy RPG character painting in the style of a classic Black Isle / Icewind Dale II "
    "character sprite, entire warrior visible from head to toe, dark iron plate armour with silver pauldrons, "
    "dark tattered tunic, brown leather trousers and boots, with a large battle axe with a broad crescent blade. "
    "Painterly oil brushwork, muted desaturated cold palette, crisp dark outline around the figure, flat solid "
    "pure magenta background (#FF00FF), no ground shadow, no text, full figure centred, feet visible."
)
AIRBORNE_EXTRA = (
    " In this animation frame the battle axe is detached and airborne in mid-air at the position shown in the "
    "second reference: draw the whole battle axe floating there, clearly separated from his hands, with his "
    "right hand empty."
)
HELD_EXTRA = (
    " In this animation frame the battle axe is held whole in his right hand at the position shown in the "
    "second reference."
)


def load_choreo(path=CHOREO_PATH):
    return json.loads(Path(path).read_text())


def frame_record(choreo, action, d, i):
    return choreo['animations'][action]['dirs'][str(d)]['frames'][i]


def frame_prompt(choreo, action, d, i, n):
    fr = frame_record(choreo, action, d, i)
    beat = fr.get('beat', '')
    ws = fr.get('weapon_state', 'holding_or_adjacent')
    extra = AIRBORNE_EXTRA if ws == 'airborne_or_occluded_fragment' else HELD_EXTRA
    return (f"{STYLE_PRE}{COMMON} Pose: {fr['prompt']}.{extra} "
            f"(beat: {beat}; frame {i + 1} of {n})")


# --------------------------------------------------- source composite helpers

def composite_assets(root, action):
    manifest = json.loads((root / 'samples' / CREATURE / 'manifest.json').read_text())
    slash = {'walk': 'walk', 'attack': 'attack_slash'}[action]
    layers = st.cycles_for(manifest, slash, slash)
    return manifest, slash, layers


def source_composite_seq(seq, comp_cache, d, k, root):
    """Source body + weapon (+ shadow) composited at the shared anchor on the
    seq logical canvas (seq.W x seq.H).  Returns 1x idx and masks."""
    key = (seq.action, d)
    if key not in comp_cache:
        _m, _s, layers = composite_assets(root, seq.action)
        bounds = st.canvas_bounds(layers, d)
        comp_cache[key] = (layers, bounds)
    layers, bounds = comp_cache[key]
    idx, body_m, wpn_m, sh_m, ox, oy = st.composite_frame(layers, d, k, bounds)
    info = seq.meta['sequences'][seq.key]
    sep_ox, sep_oy = info['origin']
    dx = int(sep_ox - ox)
    dy = int(sep_oy - oy)
    H, W = seq.H, seq.W

    def shift(arr):
        out = np.zeros((H, W), arr.dtype)
        xa, ya = max(0, dx), max(0, dy)
        xb, yb = min(W, dx + arr.shape[1]), min(H, dy + arr.shape[0])
        if xb > xa and yb > ya:
            out[ya:yb, xa:xb] = arr[ya - dy:yb - dy, xa - dx:xb - dx]
        return out

    bc = shift(body_m)
    wc = shift(wpn_m)
    sc = shift(sh_m)
    return {'idx': shift(idx), 'body': bc, 'weapon': wc, 'shadow': sc, 'full': bc | wc}


def segment_figure_regen(path):
    """Magenta key (g3.segment_figure); if FLUX ignored the magenta background
    and painted a flat neutral grey studio background instead, flood-key the
    uniform grey background from the border (4 of 38 generated frames did
    this).  Returns (rgb uint8, foreground bool)."""
    rgb, fg = g3.segment_figure(path)
    if fg.mean() <= 0.95:
        return rgb, fg
    im = np.asarray(Image.open(path).convert('RGB'), np.float32)
    h, w, _ = im.shape
    border = np.concatenate([im[:6].reshape(-1, 3), im[-6:].reshape(-1, 3),
                             im[:, :6].reshape(-1, 3), im[:, -6:].reshape(-1, 3)])
    bgc = np.median(border, axis=0)
    cand = np.abs(im - bgc[None, None, :]).max(-1) < 18.0
    lab, _n = ndimage.label(cand)
    border_labels = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))) - {0}
    bg = np.isin(lab, list(border_labels))
    fg2 = ~bg
    fl, fn = ndimage.label(fg2)
    if fn:
        sizes = np.bincount(fl.ravel())[1:]
        keep = np.zeros(fn + 1, bool)
        for c in range(1, fn + 1):
            if sizes[c - 1] >= 80:
                keep[c] = True
        fg2 = keep[fl]
    return np.clip(im, 0, 255).astype(np.uint8), fg2


def make_composite_ref(root, comp_cache, action, d, i, rth, out_path, zoom=12):
    """Composite source frame (body+weapon+shadow at anchor, runtime hmf_l) on
    neutral grey, x12 nearest.  This is the pose + weapon-position reference."""
    key = (action, d)
    if key not in comp_cache:
        _m, _s, layers = composite_assets(root, action)
        comp_cache[key] = (layers, st.canvas_bounds(layers, d))
    layers, bounds = comp_cache[key]
    idx, _b, _w, _s, _ox, _oy = st.composite_frame(layers, d, i, bounds)
    rgb = np.empty(idx.shape + (3,), np.uint8)
    rgb[...] = REF_BG
    a = idx != 0
    rgb[a] = rth[idx[a]].astype(np.uint8)
    im = Image.fromarray(rgb, 'RGB').resize((idx.shape[1] * zoom, idx.shape[0] * zoom), Image.NEAREST)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_path)
    return out_path


# ----------------------------------------------------------- generation

def ensure_generation(root, seqs, poses, comp_cache, gen_dir, refs_dir, rth, choreo, args):
    hi_dir = gen_dir / 'hi'
    hi_dir.mkdir(parents=True, exist_ok=True)
    refs_dir.mkdir(parents=True, exist_ok=True)
    log_path = gen_dir / 'gen-log.json'
    log = json.loads(log_path.read_text()) if log_path.exists() else []
    by_key = {(r.get('action'), r.get('dir'), r.get('frame')): r for r in log if r.get('frame') is not None}
    tasks = []
    for (a, d) in poses:
        seq = seqs[(a, d)]
        canon_ref = root / 'gen-head-flux3' / 'hi' / f'{a}_dir{d}.png'
        if not canon_ref.exists():
            raise SystemExit(f'missing PR #17 canonical hi-res reference: {canon_ref}')
        for i in range(seq.N):
            key = (a, d, i)
            out = hi_dir / f'{a}_dir{d}_f{i:02d}.png'
            src_ref = refs_dir / f'src_composite_{a}_dir{d}_f{i:02d}_x12.png'
            if not src_ref.exists():
                make_composite_ref(root, comp_cache, a, d, i, rth, src_ref)
            prompt = frame_prompt(choreo, a, d, i, seq.N)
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
        # warm cache for any new log records first
        for a, d, i, prompt, out, canon_ref, src_ref in tasks:
            if out.exists() and not args.force:
                continue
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


# --------------------------------------------------- scale-normalisation box

def box_for_frame(seq, i, gi, fg_hi, src_comp, mode):
    """Target 1x logical box for the generated whole figure (body + weapon).

    - composite_area_box: PR #20 area-box formula applied to the source
      composite non-shadow (body+weapon) silhouette: box aspect = source
      silhouette bbox aspect, box scaled by k = sqrt(A_src / (fill_gen Bw Bh))
      so rendered silhouette area matches the source composite area; clamped
      to canvas, bottom on source composite bbox bottom, centred on its centre.
    - composite_height_match: uniform scale matching generated fg bbox height
      to source composite silhouette bbox height (keeps generated aspect).
    - pr20_body_box: literal PR #20 source body-layer area box (for A/B; will
      shrink the figure if the generated frame contains a detached axe).
    """
    if mode == 'pr20_body_box':
        return mit.source_aspect_area_box(seq, i, gi, fg_hi)
    full = src_comp['full']
    ys, xs = np.where(full)
    fx0, fy0, fx1, fy1 = int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1
    bw, bh = fx1 - fx0, fy1 - fy0
    cx = (fx0 + fx1) / 2.0
    y1l = fy1
    a_src = float(full.sum())
    gen_w = gi['x1'] - gi['x0']
    gen_h = gi['y1'] - gi['y0']
    a_hi = float(fg_hi.sum())
    fill = a_hi / max(float(gen_w * gen_h), 1.0)
    if mode == 'composite_area_box':
        k = float(np.sqrt(a_src / max(fill * bw * bh, 1e-6)))
        nw, nh = k * bw, k * bh
        if nh > y1l:
            nh = y1l
            nw = a_src / max(fill * nh, 1e-6)
        if nw > seq.W:
            nw = float(seq.W)
            nh = min(y1l, a_src / max(fill * nw, 1e-6))
    elif mode == 'composite_height_match':
        k = bh / max(gen_h, 1.0)
        nh, nw = float(bh), gen_w * k
        if nh > y1l:
            k = y1l / max(gen_h, 1.0)
            nh, nw = y1l, gen_w * k
        if nw > seq.W:
            k = seq.W / max(gen_w, 1.0)
            nw, nh = float(seq.W), min(float(y1l), gen_h * k)
    else:
        raise ValueError(mode)
    nw = max(1, int(round(nw)))
    nh = max(1, int(round(nh)))
    ox = int(round(cx - nw / 2.0))
    ox = max(0, min(seq.W - nw, ox))
    oy = int(round(y1l)) - nh
    return {'ox': ox, 'oy': oy, 'nw': nw, 'nh': nh,
            'src_composite_bbox_1x': [fx0, fy0, fx1, fy1],
            'src_composite_area_1x': round(a_src, 2),
            'src_composite_fill_frac': round(a_src / max(bw * bh, 1), 4),
            'gen_fill_frac': round(fill, 4),
            'scale_k': round(k, 4),
            'hi_figure_bbox': [int(gi['x0']), int(gi['y0']), int(gi['x1']), int(gi['y1'])]}


def build_regen_frame(seq, i, hi_path, rq, rth, box_mode, src_comp,
                      head_stamp=None, head_mode=None, weapon_1x=None):
    """g_1x_mode downscale of one generated hi-res frame into the normalised
    box, with optional PR #20 canonical-head anchor (erased generated head,
    stamp aligned to source head-core centroid, source weapon protected)."""
    rgb_hi, fg_hi = segment_figure_regen(hi_path)
    gi = g3.figure_info(rgb_hi, fg_hi)
    x0, y0, x1, y1 = gi['x0'], gi['y0'], gi['x1'], gi['y1']
    fig = rgb_hi[y0:y1, x0:x1].astype(np.uint8)
    fgm = fg_hi[y0:y1, x0:x1]
    box = box_for_frame(seq, i, gi, fg_hi, src_comp, box_mode)
    ox, oy, nw, nh = box['ox'], box['oy'], box['nw'], box['nh']
    q_hi = ds.hires_palette_index(fig, fgm, rq, rth)
    q1, m1 = ds.pool_mode_indices(q_hi, fgm, nw, nh)
    q1[~m1] = 0
    qc, mc, clipped = mit._place_patch(q1, m1, seq, ox, oy)
    meta = {'hi_figure_bbox': [int(x0), int(y0), int(x1), int(y1)],
            'hi_figure_height': int(gi['H']), 'hi_figure_width': int(x1 - x0),
            'placement': {'ox': ox, 'oy': oy, 'nw': nw, 'nh': nh},
            'scale_norm': box}
    head_meta = None
    if head_stamp is not None and head_mode is not None:
        hm, face_c, head_c = mit.detect_generated_head(rgb_hi, fg_hi, gi)
        gen_w, gen_h = x1 - x0, y1 - y0
        hmc = hm[y0:y1, x0:x1]
        fh, fw = hmc.shape
        bins = ds._target_bins(fh, fw, nw, nh)
        tot = np.bincount(bins, minlength=nw * nh)
        hcnt = np.bincount(bins[hmc.ravel()], minlength=nw * nh)
        erase_local = ((hcnt / np.maximum(tot, 1)).reshape(nh, nw)) > mit.HEAD_ERASE_COV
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
        erased = protected = 0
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


# ----------------------------------------------------------- evaluation

def blob_analysis(fg):
    """Connected-component analysis of a hi-res foreground mask: is there a
    detached blob above the main (body) component?"""
    lab, n = ndimage.label(fg, structure=np.ones((3, 3), bool))
    if n == 0:
        return {'n_components': 0, 'main_area': 0, 'main_bbox': None,
                'detached_blobs': [], 'has_airborne_blob_above': False}
    sizes = np.bincount(lab.ravel())[1:]
    main_id = int(np.argmax(sizes)) + 1
    main = lab == main_id
    ys, xs = np.where(main)
    y0, y1, x0, x1 = int(ys.min()), int(ys.max()) + 1, int(xs.min()), int(xs.max()) + 1
    mh = max(y1 - y0, 1)
    dist_main = ndimage.distance_transform_edt(~main)
    total = int(fg.sum())
    min_blob = max(150, int(0.0015 * total))
    blobs = []
    for cid in range(1, n + 1):
        if cid == main_id:
            continue
        sz = int(sizes[cid - 1])
        if sz < min_blob:
            continue
        m = lab == cid
        bys, bxs = np.where(m)
        cy = float(bys.mean())
        gap = float(dist_main[m].min())
        blobs.append({
            'area_px': sz,
            'centroid': [round(float(bxs.mean()), 1), round(cy, 1)],
            'bbox': [int(bxs.min()), int(bys.min()), int(bxs.max()) + 1, int(bys.max()) + 1],
            'gap_to_main_px': round(gap, 2),
            'above_main_top': bool(cy < y0),
            'rel_height_above_main_top': round((y0 - cy) / mh, 4),
        })
    above = [b for b in blobs if b['above_main_top'] or b['rel_height_above_main_top'] > 0.05]
    return {
        'n_components': int(n), 'main_area': int(sizes[main_id - 1]),
        'main_bbox': [x0, y0, x1, y1], 'fg_total_px': total,
        'detached_blobs': blobs,
        'has_airborne_blob_above': bool(above),
        'largest_detached_blob_area_px': max([b['area_px'] for b in blobs], default=0),
    }


def composite_motion_metrics(seq, src_full1x, gen_mask4):
    """Silhouette IoU / centroid / bbox / area / axe-tip vs the source
    COMPOSITE non-shadow silhouette (body+weapon)."""
    N = seq.N
    src_full4 = [sf.up4(src_full1x[t]) for t in range(N)]
    src_body4 = [sf.up4(src_full1x[t] & False) if False else None for t in range(N)]
    frames = []
    gs_l, ss_l = [], []
    ious_full, ious_body = [], []
    for t in range(N):
        gen = gen_mask4[t].astype(bool)
        src = src_full4[t]
        gs = ga.mask_stats(gen)
        ss = ga.mask_stats(src)
        if gs is None or ss is None:
            continue
        iou = ga._iou(gen, src)
        ious_full.append(iou)
        gb = np.array(gs['bbox_x4'], np.float64) / 4.0
        sb = np.array(ss['bbox_x4'], np.float64) / 4.0
        gc = np.array(gs['centroid_1x'])
        scv = np.array(ss['centroid_1x'])
        frames.append({
            'frame': t,
            'generated': {
                'bbox_x4': gs['bbox_x4'], 'centroid_1x': gs['centroid_1x'],
                'area_x4': gs['area_x4'], 'area_1x': gs['area_1x'],
                'tip_x4': gs['tip_x4'], 'tip_dist_x4': gs['tip_dist_x4'],
                'tip_dist_norm': gs['tip_dist_norm_canvas_h'], 'tip_angle_deg': gs['tip_angle_deg'],
            },
            'source_composite': {
                'bbox_x4': ss['bbox_x4'], 'centroid_1x': ss['centroid_1x'],
                'area_x4': ss['area_x4'], 'area_1x': ss['area_1x'],
                'tip_dist_x4': ss['tip_dist_x4'],
                'tip_dist_norm': ss['tip_dist_norm_canvas_h'], 'tip_angle_deg': ss['tip_angle_deg'],
            },
            'iou_vs_source_composite': iou,
            'centroid_err_1x_px': round(float(np.linalg.norm(gc - scv)), 3),
            'bbox_abs_err_1x_px': [round(float(v), 2) for v in np.abs(gb - sb)],
            'axe_tip_angle_err_deg': round(float(ss['tip_angle_deg'] - gs['tip_angle_deg']), 2),
            'axe_tip_dist_err_norm': round(float(gs['tip_dist_norm_canvas_h'] - ss['tip_dist_norm_canvas_h']), 4),
        })
        gs_l.append(gs)
        ss_l.append(ss)

    def col(lst, fn):
        return [fn(s) for s in lst]

    gen_cx = col(gs_l, lambda s: s['centroid_x4'][0])
    gen_cy = col(gs_l, lambda s: s['centroid_x4'][1])
    src_cx = col(ss_l, lambda s: s['centroid_x4'][0])
    src_cy = col(ss_l, lambda s: s['centroid_x4'][1])
    gen_bbox = np.array([s['bbox_x4'] for s in gs_l], np.float64) / 4.0
    src_bbox = np.array([s['bbox_x4'] for s in ss_l], np.float64) / 4.0
    bbox_corr = {name: ga._corr(gen_bbox[:, j], src_bbox[:, j]) for j, name in enumerate(['x0', 'y0', 'x1', 'y1'])}
    bbox_mae = {name: round(float(np.mean(np.abs(gen_bbox[:, j] - src_bbox[:, j]))), 2)
                for j, name in enumerate(['x0', 'y0', 'x1', 'y1'])}
    gen_consec = [ga._iou(gen_mask4[t], gen_mask4[(t + 1) % N]) for t in range(N)]
    src_consec = [ga._iou(src_full4[t], src_full4[(t + 1) % N]) for t in range(N)]
    gen_ang = col(gs_l, lambda s: s['tip_angle_deg'])
    src_ang = col(ss_l, lambda s: s['tip_angle_deg'])
    gen_dist = col(gs_l, lambda s: s['tip_dist_norm_canvas_h'])
    src_dist = col(ss_l, lambda s: s['tip_dist_norm_canvas_h'])
    gen_area = col(gs_l, lambda s: s['area_x4'])
    src_area = col(ss_l, lambda s: s['area_x4'])

    def cent_err_series(ax, ay, bx, by):
        ex = (np.asarray(ax) - np.asarray(bx)) / 4.0
        ey = (np.asarray(ay) - np.asarray(by)) / 4.0
        e = np.sqrt(ex ** 2 + ey ** 2)
        return round(float(np.mean(e)), 3), round(float(np.max(e)), 3)

    summary = {
        'n_frames': N,
        'iou_vs_source_composite_mean': round(float(np.mean(ious_full)), 4) if ious_full else None,
        'iou_vs_source_composite_min': round(float(np.min(ious_full)), 4) if ious_full else None,
        'centroid_err_vs_source_composite_1x_px': dict(zip(['mean', 'max'], cent_err_series(gen_cx, gen_cy, src_cx, src_cy))),
        'centroid_traj_corr_x': ga._corr(gen_cx, src_cx),
        'centroid_traj_corr_y': ga._corr(gen_cy, src_cy),
        'bbox_traj_corr_vs_source_composite': bbox_corr,
        'bbox_mae_vs_source_composite_1x_px': bbox_mae,
        'gen_area_1x_mean': round(float(np.mean(gen_area)) / 16.0, 2),
        'source_composite_area_1x_mean': round(float(np.mean(src_area)) / 16.0, 2),
        'gen_area_rel_std': round(float(np.std(gen_area) / max(np.mean(gen_area), 1e-6)), 4),
        'source_composite_area_rel_std': round(float(np.std(src_area) / max(np.mean(src_area), 1e-6)), 4),
        'silhouette_consec_iou_mean': round(float(np.mean(gen_consec)), 4),
        'source_composite_consec_iou_mean': round(float(np.mean(src_consec)), 4),
        'axe_swing': {
            'gen_angle_deg_range_circular': round(ga._range_circular(gen_ang), 2),
            'source_angle_deg_range_circular': round(ga._range_circular(src_ang), 2),
            'gen_dist_norm_range': round(float(max(gen_dist) - min(gen_dist)), 4),
            'source_dist_norm_range': round(float(max(src_dist) - min(src_dist)), 4),
            'angle_traj_corr': ga._corr(gen_ang, src_ang),
            'dist_traj_corr': ga._corr(gen_dist, src_dist),
            'gen_dist_traj_norm': [round(float(v), 4) for v in gen_dist],
            'source_dist_traj_norm': [round(float(v), 4) for v in src_dist],
        },
    }
    return {'frames': frames, 'summary': summary}


def eval_pose(seq, rgb_list):
    mc, mm = seq.face_stack(rgb_list)
    sc, sm = seq.source_face_stack()
    v = sf.face_metrics(seq, mc, mm, sc, sm)
    v.update(sf.body_metrics(seq, rgb_list))
    return v


def variant_summary(v):
    keys = ['face_corr_allpairs', 'face_mad_allpairs_pct', 'face_ssim_allpairs',
            'face_corr_consec', 'face_mad_consec_pct', 'body_mad_consec_pct', 'body_corr_consec',
            'face_src_corr', 'face_src_mad_pct']
    return {k: v.get(k) for k in keys}


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--root', default=str(Path.home() / 'hd-exp' / 'sprite-pilot'))
    ap.add_argument('--gen-dir', default=None, help='scratch dir (default ROOT/anim-regen)')
    ap.add_argument('--out', default=str(Path.home() / 'hd-exp' / 'sprite-pilot' / 'anim-regen-metrics.json'))
    ap.add_argument('--review-dir', default=str(Path.home() / 'hd-exp' / 'sprite-pilot' / 'anim-regen' / 'sheets'))
    ap.add_argument('--pack-review-dir', default=None)
    ap.add_argument('--assets-dir', default=None, help='scratch per-frame assets (default ROOT/anim-regen/assets)')
    ap.add_argument('--poses', default='walk:0,attack:0', help='comma list action:dir e.g. walk:0,attack:0,attack:4')
    ap.add_argument('--box-mode', default='composite_area_box',
                    choices=['composite_area_box', 'composite_height_match', 'pr20_body_box'])
    ap.add_argument('--workers', type=int, default=4)
    ap.add_argument('--force', action='store_true', help='regenerate hi-res even if cached')
    ap.add_argument('--no-gen', action='store_true', help='reuse cached hi-res only')
    ap.add_argument('--no-review', action='store_true')
    ap.add_argument('--game', default=str(Path.home() / '.local' / 'share' / 'iwd2r' / 'game'))
    args = ap.parse_args()

    t0 = time.time()
    root = Path(args.root)
    gen_dir = Path(args.gen_dir) if args.gen_dir else root / 'anim-regen'
    refs_dir = gen_dir / 'refs'
    assets_dir = Path(args.assets_dir) if args.assets_dir else gen_dir / 'assets'
    poses = []
    for tok in args.poses.split(','):
        a, d = tok.split(':')
        poses.append((a.strip(), int(d)))
    actions = sorted({a for a, _ in poses})
    dirs = sorted({d for _, d in poses})

    samples = root / 'samples' / CREATURE
    meta = json.loads((root / 'seqvsframe' / 'frames' / 'meta.json').read_text())
    palette_path = samples / 'palettes' / 'CDMB1G11.pal'
    palette = sp.load_palette(palette_path)
    rth, rt_values, rt_info = gh.load_runtime_palette(palette, Path(args.game))
    rq = g3.RuntimeBlockQuantizer(rth)
    choreo = load_choreo()

    seqs = {}
    for a in ACTIONS:
        for d in range(9):
            seqs[(a, d)] = sf.Seq(a, d, root, samples, meta)

    comp_cache = {}
    src_comps = {}
    for (a, d) in poses:
        seq = seqs[(a, d)]
        src_comps[(a, d)] = [source_composite_seq(seq, comp_cache, d, i, root) for i in range(seq.N)]

    # ---- stage 1: per-frame FLUX 3 generation (cached + logged)
    records, n_gen = ensure_generation(root, seqs, poses, comp_cache, gen_dir, refs_dir, rth, choreo, args)

    # canonical head stamps + frozen baseline
    canon = {}
    frozen = {}
    head_stamps = {}
    frozen_rgb = {}
    frozen_mask = {}
    for (a, d) in poses:
        seq = seqs[(a, d)]
        k, _ = sh.choose_canonical(seq)
        hi_canon = root / 'gen-head-flux3' / 'hi' / f'{a}_dir{d}.png'
        scale, k2 = ga.canonical_scale(seq, hi_canon)
        canon[(a, d)] = {'k': k2, 'scale': scale}
        fr_rgb, fr_mask, asset = ga.build_frozen_g1x(root, seq, hi_canon, k2, scale, rq, rth)
        frozen[(a, d)] = asset
        frozen_rgb[(a, d)] = fr_rgb
        frozen_mask[(a, d)] = fr_mask
        head_stamps[(a, d)] = mit.make_head_stamp(asset['q_p'], asset['mask_p'])
        print(f'pose {a} dir{d}: k={k2} canonical_scale={scale:.4f} head_stamp={mit.HEAD_STAMP}', flush=True)

    # ---- stage 2: downscale both variants (no head anchor / head anchor)
    variants = [
        ('regen_scale_norm_g1x', None),
        ('regen_scale_norm_head_src_g1x', 'source'),
    ]
    variant_results = {}
    for vid, head_mode in variants:
        pal_total = g3.new_palette_totals()
        v_rgb, v_mask, v_cells, frames_by_pose = {}, {}, {}, {}
        for (a, d) in poses:
            seq = seqs[(a, d)]
            rgbs, masks, cells, frecs = [], [], [], []
            for i in range(seq.N):
                hi_path = gen_dir / 'hi' / f'{a}_dir{d}_f{i:02d}.png'
                if not hi_path.exists():
                    raise SystemExit(f'missing generated hi-res frame: {hi_path}')
                hs = head_stamps[(a, d)] if head_mode else None
                w1 = sh.weapon_mask_1x(seq, i) if head_mode else None
                asset = build_regen_frame(seq, i, hi_path, rq, rth, args.box_mode,
                                          src_comps[(a, d)][i], head_stamp=hs, head_mode=head_mode,
                                          weapon_1x=w1)
                g3.verify_frame(pal_total, asset['q4'], asset['bmap4'], asset['mask4'])
                rgbs.append(asset['rec4'])
                masks.append(asset['mask4'])
                cells.append((asset['q1'].copy(), asset['mask1'].copy()))
                rgb_hi, fg_hi = segment_figure_regen(hi_path)
                blobs = blob_analysis(fg_hi)
                rec = records.get((a, d, i), {})
                frecs.append({
                    'frame': i, 'hi_file': str(hi_path),
                    'hi_log': {kk: rec.get(kk) for kk in
                               ('prompt', 'model', 'input_references', 'resolution', 'aspect_ratio',
                                'elapsed_s', 'cost_usd', 'seed', 'seed_note', 'output_size') if kk in rec},
                    'hi_figure_bbox': asset['meta']['hi_figure_bbox'],
                    'hi_figure_height': asset['meta']['hi_figure_height'],
                    'placement_1x': asset['meta']['placement'],
                    'scale_norm': asset['meta']['scale_norm'],
                    'head_anchor': asset['head_meta'],
                    'clipping_x4_px': asset['clipped_x4_px'],
                    'unique_indexed_colours': asset['unique_indexed_colours'],
                    'style_stats': asset['style_stats'],
                    'weapon_state_source': frame_record(choreo, a, d, i).get('weapon_state'),
                    'weapon_gap_source_px': frame_record(choreo, a, d, i).get('weapon_body_gap_px'),
                    'generated_hi_blobs': blobs,
                })
                assets_dir.mkdir(parents=True, exist_ok=True)
                Image.fromarray(ds.rgba_u8(asset['rec4'], asset['mask4']), 'RGBA').save(
                    assets_dir / f'{a}_dir{d}_f{i:02d}_{vid}.png', optimize=True)
            v_rgb[(a, d)] = rgbs
            v_mask[(a, d)] = masks
            v_cells[(a, d)] = cells
            motion = composite_motion_metrics(seq, [c['full'] for c in src_comps[(a, d)]], masks)
            for j, frec in enumerate(frecs):
                if j < len(motion['frames']):
                    frec['motion'] = motion['frames'][j]
            frames_by_pose[f'{CREATURE}/{a}/dir{d}'] = {
                'canonical_frame_pr17': canon[(a, d)]['k'],
                'scale_hi_to_x4': round(canon[(a, d)]['scale'], 6),
                'box_mode': args.box_mode,
                'hi_dir': str(gen_dir / 'hi'),
                'frames': frecs,
                'motion': motion['summary'],
                'clipping_x4_total': int(sum(r['clipping_x4_px'] for r in frecs)),
                'clipping_x4_max_frame': int(max(r['clipping_x4_px'] for r in frecs)),
                'face_body_metrics': eval_pose(seq, rgbs),
            }
        pv = pal_total
        viol = (pv['membership_violations'] + pv['transparent_violations'] + pv['shadow_violations']
                + pv['setrange_changed_outside'] + pv['setrange_missed'])
        if viol != 0:
            raise RuntimeError(f'variant {vid}: palette/SetRange contract violated ({viol} violations)')
        variant_results[vid] = {
            'label': f'scale normalisation ({args.box_mode}) + g_1x_mode' + (
                ' + PR #20 canonical-head anchor (source head centroid, weapon preserved)' if head_mode else ' (no head anchor)'),
            'head_mode': head_mode,
            'palette_validation': {k: pv[k] for k in
                                   ('frames', 'px_x4', 'membership_violations', 'transparent_violations',
                                    'shadow_violations', 'setrange_changed_outside', 'setrange_missed')},
            'per_pose': frames_by_pose,
        }
        print(f'variant {vid}: palette viol 0; built {sum(len(v_rgb[p]) for p in poses)} frames', flush=True)

    # frozen baseline metrics
    frozen_eval = {}
    frozen_motion = {}
    for (a, d) in poses:
        seq = seqs[(a, d)]
        key = f'{CREATURE}/{a}/dir{d}'
        m = composite_motion_metrics(seq, [c['full'] for c in src_comps[(a, d)]], frozen_mask[(a, d)])
        frozen_motion[key] = m['summary']
        frozen_eval[key] = {'motion': m['summary'], 'face_body_metrics': eval_pose(seq, frozen_rgb[(a, d)])}

    # source composite blob reference (for the airborne-axe check)
    source_blob_ref = {}
    for (a, d) in poses:
        seq = seqs[(a, d)]
        rows = []
        for i in range(seq.N):
            c = src_comps[(a, d)][i]
            # comp-space analysis: weapon disconnected from body?
            wpn = c['weapon']
            body = c['body']
            rows.append({
                'frame': i,
                'weapon_px_1x': int(wpn.sum()),
                'body_px_1x': int(body.sum()),
                'weapon_overlap_body_px': int((wpn & body).sum()),
                'weapon_state': frame_record(choreo, a, d, i).get('weapon_state'),
                'weapon_body_gap_px': frame_record(choreo, a, d, i).get('weapon_body_gap_px'),
            })
        source_blob_ref[f'{CREATURE}/{a}/dir{d}'] = rows

    # ---- costs
    recs = [records[k] for k in sorted(records, key=lambda x: (str(x[0]), int(x[1]), int(x[2])))
            if k[0] in actions and k[1] in dirs]
    times = [r['elapsed_s'] for r in recs if r.get('elapsed_s') is not None]
    costs = [r['cost_usd'] for r in recs if r.get('cost_usd') is not None]
    cost = {
        'model_id': MODEL_ID, 'endpoint': API_URL,
        'request': 'POST /api/v1/images {model, prompt, input_references[2] (PR #17 canonical whole figure, source composite runtime frame x12 nearest), resolution=768, aspect_ratio=3:4, response_format=b64_json}',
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
            'pilot': 'per-frame whole-figure FLUX 3 animation regenerated with PR #21 choreography + composite source refs + PR #18 g_1x_mode + PR #20 scale normalisation (both without and with canonical-head anchor)',
            'model': MODEL_ID,
            'box_mode': args.box_mode,
            'generation': {
                'resolution': '768', 'aspect_ratio': '3:4',
                'prompt_template': 'STYLE_PRE + COMMON + " Pose: <PR #21 choreography sentence>. <weapon-state sentence> (beat: <beat>; frame i of N)"',
                'style_pre': STYLE_PRE, 'common': COMMON,
                'airborne_extra': AIRBORNE_EXTRA, 'held_extra': HELD_EXTRA,
                'input_references': ['PR #17 canonical generated whole figure hi-res (identity/design anchor)',
                                     'source composite frame i (body + weapon at shared anchor, runtime hmf_l, x12 nearest on grey 84)'],
                'prompts': {f'{a}/dir{d}': [frame_prompt(choreo, a, d, i, seqs[(a, d)].N) for i in range(seqs[(a, d)].N)]
                            for a, d in poses},
                'seed': 'not exposed by the OpenRouter images API response and not passed; generation is non-deterministic',
            },
            'scale_normalisation': args.box_mode,
            'head_anchor': f'PR #20 canonical-head anchor: canonical PR #17 whole-figure g_1x_mode cell head NEAREST-upscaled to {mit.HEAD_STAMP[1]}x{mit.HEAD_STAMP[0]} logical stamp; generated head erased where local hi-block head coverage > {mit.HEAD_ERASE_COV}; stamp aligned by centroid to per-frame source head-core centroid; source weapon pixels preserved',
            'palette_mapping': 'runtime hmf_l = [30,27,66,84,23,30,0]; g_1x_mode modal palette indices; block map = human_block_ids(modal index); palette/SetRange verified over every frame',
            'palette': str(palette_path), 'palette_sha256': sp.sha256_file(palette_path),
            'runtime_palette': rt_info,
            'fidelity_caveat': 'body+weapon are per-frame FLUX 3 invented generative detail (disclosed under pipeline/fidelity.md); per-frame generation is non-deterministic; source fidelity is low by construction.',
        },
        'cost': cost,
        'variants_order': [v for v, _ in variants],
        'variants': variant_results,
        'frozen_canonical_g1x': {'motion': frozen_motion, 'evaluation': frozen_eval},
        'source_composite_weapon_reference': source_blob_ref,
    }
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=1))
    (root / 'anim-regen-metrics.json').write_text(json.dumps(out, indent=1))

    # ---- review sheets
    if not args.no_review:
        rdirs = [Path(args.review_dir)]
        if args.pack_review_dir:
            rdirs.append(Path(args.pack_review_dir))
        for rdir in rdirs:
            rdir.mkdir(parents=True, exist_ok=True)
        for (a, d) in poses:
            seq = seqs[(a, d)]
            # source composite on seq canvas (body + weapon + shadow), runtime hmf_l x4
            src_rgb, src_mask = [], []
            for t in range(seq.N):
                idx4 = sf.up4(src_comps[(a, d)][t]['idx'])
                m4 = idx4 != 0
                src_rgb.append(rth[idx4].astype(np.float32) * m4[..., None])
                src_mask.append(m4)
            # old PR #19 assets (canonical fixed g_1x, no mitigation), if present
            pr19_rgb, pr19_mask = [], []
            pr19_ok = True
            for t in range(seq.N):
                p = root / 'anim-gen' / 'assets' / f'{a}_dir{d}_f{t:02d}_g1x.png'
                if not p.exists():
                    pr19_ok = False
                    break
                arr = np.asarray(Image.open(p).convert('RGBA'))
                pr19_rgb.append(arr[..., :3].astype(np.float32) * (arr[..., 3:4] > 0))
                pr19_mask.append(arr[..., 3] > 0)
            v_no = variant_results['regen_scale_norm_g1x']['per_pose'][f'{CREATURE}/{a}/dir{d}']
            v_hd = variant_results['regen_scale_norm_head_src_g1x']['per_pose'][f'{CREATURE}/{a}/dir{d}']
            no_rgb, no_mask = [], []
            hd_rgb, hd_mask = [], []
            for t in range(seq.N):
                arr = np.asarray(Image.open(assets_dir / f'{a}_dir{d}_f{t:02d}_regen_scale_norm_g1x.png').convert('RGBA'))
                no_rgb.append(arr[..., :3].astype(np.float32) * (arr[..., 3:4] > 0))
                no_mask.append(arr[..., 3] > 0)
                arr = np.asarray(Image.open(assets_dir / f'{a}_dir{d}_f{t:02d}_regen_scale_norm_head_src_g1x.png').convert('RGBA'))
                hd_rgb.append(arr[..., :3].astype(np.float32) * (arr[..., 3:4] > 0))
                hd_mask.append(arr[..., 3] > 0)
            frz_rgb, frz_mask = frozen_rgb[(a, d)], frozen_mask[(a, d)]
            rows_x4 = [('source composite x4', [ga._img_from_rgb(src_rgb[t]) for t in range(seq.N)]),
                       ('new regen scale-norm', [ga._img_from_rgb(no_rgb[t]) for t in range(seq.N)]),
                       ('new regen + head anchor', [ga._img_from_rgb(hd_rgb[t]) for t in range(seq.N)])]
            rows_dm = [('source composite', src_rgb, src_mask),
                       ('new regen scale-norm', no_rgb, no_mask),
                       ('new regen + head anchor', hd_rgb, hd_mask)]
            if pr19_ok:
                rows_x4.append(('old PR19 per-frame', [ga._img_from_rgb(pr19_rgb[t]) for t in range(seq.N)]))
                rows_dm.append(('old PR19 per-frame', pr19_rgb, pr19_mask))
            rows_x4.append(('frozen canonical g_1x', [ga._img_from_rgb(frz_rgb[t]) for t in range(seq.N)]))
            rows_dm.append(('frozen canonical g_1x', frz_rgb, frz_mask))
            ga.strip_sheet(rows_x4, rdirs[0] / f'strip_{a}_dir{d}_x4.png',
                           f'{a} dir{d} ({ga.COMPASS[d]}): all frames x4 asset view (runtime hmf_l) - source composite | new regen scale-norm | new regen + head anchor | old PR19 | frozen',
                           'x4', seq)
            ga.strip_sheet(rows_dm, rdirs[0] / f'strip_{a}_dir{d}_1x.png',
                           f'{a} dir{d} ({ga.COMPASS[d]}): all frames 1x delivery zoom - source composite | new regen | new + head anchor | old PR19 | frozen',
                           '1x', seq)
            ga.strip_sheet(rows_dm, rdirs[0] / f'strip_{a}_dir{d}_1p5x.png',
                           f'{a} dir{d} ({ga.COMPASS[d]}): all frames 1.5x delivery zoom - source composite | new regen | new + head anchor | old PR19 | frozen',
                           '1p5x', seq)
            face_rows = [('source head crop', seq.src_o4),
                         ('new regen scale-norm', no_rgb),
                         ('new regen + head anchor', hd_rgb)]
            if pr19_ok:
                face_rows.append(('old PR19 per-frame', pr19_rgb))
            face_rows.append(('frozen canonical g_1x', frz_rgb))
            ga.face_strip_sheet(seq, face_rows, rdirs[0] / f'face_strip_{a}_dir{d}.png',
                                f'{a} dir{d} ({ga.COMPASS[d]}): source-head-centroid-aligned 80x80 x4 window (x2 nearest) - source | new regen | new + head anchor | old PR19 | frozen')
            anim_rows = [('source composite', src_rgb, src_mask),
                         ('new regen', no_rgb, no_mask),
                         ('new regen + head anchor', hd_rgb, hd_mask)]
            if pr19_ok:
                anim_rows.append(('old PR19', pr19_rgb, pr19_mask))
            mit.animation_files_multi(seq, anim_rows, rdirs[0], a, d)
        if len(rdirs) > 1:
            import shutil
            for p in rdirs[0].glob('*'):
                if p.is_file():
                    shutil.copy2(p, rdirs[1] / p.name)
        print(f'wrote review sheets to {", ".join(str(r) for r in rdirs)}', flush=True)

    # ---- console summary
    summary = {}
    for vid, _ in variants:
        vp = variant_results[vid]['per_pose']
        summary[vid] = {}
        for key, rec in vp.items():
            foo = rec['face_body_metrics']
            mo = rec['motion']
            blobs = [f['generated_hi_blobs']['has_airborne_blob_above'] for f in rec['frames']]
            summary[vid][key] = {
                'iou_composite_mean': mo['iou_vs_source_composite_mean'],
                'iou_composite_min': mo['iou_vs_source_composite_min'],
                'centroid_err': mo['centroid_err_vs_source_composite_1x_px'],
                'bbox_traj_corr': mo['bbox_traj_corr_vs_source_composite'],
                'area_rel_std_gen': mo['gen_area_rel_std'],
                'area_rel_std_src': mo['source_composite_area_rel_std'],
                'clipping_x4_total': rec['clipping_x4_total'],
                'face_corr_allpairs': foo.get('face_corr_allpairs'),
                'face_mad_allpairs_pct': foo.get('face_mad_allpairs_pct'),
                'face_ssim_allpairs': foo.get('face_ssim_allpairs'),
                'body_mad_consec_pct': foo.get('body_mad_consec_pct'),
                'airborne_blob_frames': [i for i, b in enumerate(blobs) if b],
            }
    summary['frozen_canonical_g1x'] = {
        k: {'iou_composite_mean': v['motion']['iou_vs_source_composite_mean'],
            **variant_summary(v['face_body_metrics'])}
        for k, v in frozen_eval.items()}
    print(json.dumps({
        'out': str(out_path),
        'elapsed_s': round(time.time() - t0, 2),
        'cost': {k: cost[k] for k in ('frames_total', 'generated_this_run', 'total_usd', 'mean_seconds', 'total_seconds')},
        'box_mode': args.box_mode,
        'summary': summary,
    }, indent=1))


if __name__ == '__main__':
    main()
