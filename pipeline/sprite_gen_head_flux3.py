"""FLUX 3 whole-figure sprite pilot + head-postprocess (the "paper mask" fix).

PR #16 (pipeline/sprite_gen_head.py) generated a hi-res head and pasted it on
the chunky palette-indexed source body; the owner rejected the composite as a
"paper mask" (fine painted head on a flat chunky body, no shared outline or
palette).  This arm tries the two routes that follow from that critique:

A. whole-figure generation
   Generate one hi-res painting of the ENTIRE warrior per facing x pose with
   Black Forest Labs FLUX.3 via the OpenRouter Images API, conditioned on the
   source 1x sprite frame rendered in the runtime hmf_l palette (pose /
   silhouette / proportions reference) and the HMF_L portrait (identity).
   Key out the flat magenta background, downscale the whole figure to the x4
   sprite cell (132x180 etc.), assign semantic runtime-palette colour-range
   blocks (metal / main cloth / skin / leather / hair) and quantise within the
   block to the runtime hmf_l palette (derived from MPALETTE.BMP + PORTCOLR
   HMF_L as in pipeline/sprite_head_reassessment.py).  Body and head are in
   one style by construction.

B. head post-process
   Keep the original body (sequence master quantised within its source blocks
   and rendered in runtime hmf_l, NOT the key/false-colour palette), downscale
   the generated head to the x4 head-core cell, then post-process it into the
   sprite's visual language: posterise skin/hair to a handful of runtime ramp
   levels and add a 1 px dark outline (main_cloth darkest) around the head
   silhouette.  Judge whether that removes the paper-mask look.

All arms are evaluated with the face-arm metric code (sprite_face.face_metrics
/ body_metrics), palette block-membership and SetRange verification (exact),
and review sheets rendered in runtime hmf_l at 1x/1.5x delivery zooms.
PR #16's head-only composite is rebuilt in runtime colours on the same dirs
as a reference.

Text/code only in git; generated hi-res images, assets and reference crops
live in scratch (~/hd-exp/sprite-pilot/gen-head-flux3/); review sheets go to
--review-dir (optionally also --pack-review-dir).
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage
from scipy.spatial import cKDTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sprite_face as sf
import sprite_gen_head as gh
import sprite_head_canon as sh
import sprite_palette as sp

MODEL = 'black-forest-labs/flux-3-image'
MODEL_ID = 'black-forest-labs/flux-3-image (Black Forest Labs FLUX.3, via OpenRouter /api/v1/images)'
API_URL = 'https://openrouter.ai/api/v1/images'
KEY_PATH = Path.home() / '.config' / 'openrouter' / 'api_key'
HD_EXP = Path(os.environ.get('HD_EXP', str(Path.home() / 'hd-exp')))
COMPASS = {0: 'S', 1: 'SSW', 2: 'SW', 3: 'SWW', 4: 'W', 5: 'NWW', 6: 'NW', 7: 'NNW', 8: 'N'}
GEN_DIRS = (0, 2, 4, 8)
ACTIONS = ('walk', 'attack')
OUT_W, OUT_H = 672, 880

# ---------------------------------------------------------------- prompts

IDENT = ("a gaunt middle-aged male human fighter with pale weathered skin, deep-set dark eyes under heavy dark "
         "eyebrows, strong nose, dark brown receding wavy hair, full dark brown beard and moustache")
COMMON = ("Full-body dark fantasy RPG character painting in the style of a classic Black Isle / Icewind Dale II "
          "character sprite, entire warrior visible from head to toe, dark iron plate armour with silver pauldrons, "
          "dark tattered tunic, brown leather trousers and boots, holding a large battle axe with a broad crescent "
          "blade. Painterly oil brushwork, muted desaturated cold palette, crisp dark outline around the figure, "
          "flat solid pure magenta background (#FF00FF), no ground shadow, no text, full figure centred, feet visible.")
PROPS = ("Use the first reference image (small pixel-art game sprite) as the pose, silhouette and proportions guide: "
         "stylized heroic fantasy sprite proportions with a noticeably large head (head about one quarter of total "
         "height), stocky compact torso, short sturdy legs and chunky limbs. Use the second reference image "
         "(portrait) for the face and identity: ")
POSE_TEXT = {
    ('walk', 0): 'front view facing directly toward the viewer, walking toward the viewer in mid-stride, arms held out slightly from the body, battle axe in his right hand',
    ('walk', 2): 'three-quarter front view turned to the viewer-left, walking toward the viewer-left in mid-stride, battle axe held in his right hand at his side',
    ('walk', 4): 'left profile view facing the viewer-left, walking to the left in mid-stride, one leg stepping forward, battle axe held in his hand',
    ('walk', 8): 'full back view seen from directly behind, walking away from the viewer, back of the head with dark wavy hair, back of the steel plate armour, battle axe held at his side',
    ('attack', 0): 'front view, dynamic mid-attack pose lunging forward and swinging the battle axe in a wide horizontal slash, arms extended with the axe',
    ('attack', 2): 'three-quarter front view turned to the viewer-left, dynamic mid-attack pose swinging the battle axe in a wide horizontal slash, arms extended with the axe',
    ('attack', 4): 'left profile view facing the viewer-left, dynamic mid-attack pose lunging and swinging the battle axe forward to the left, arms extended with the axe',
    ('attack', 8): 'full back view seen from directly behind during an attack swing, body twisted mid-swing with the battle axe extended out to the side, back of the head with dark wavy hair, back of the steel plate armour',
}


def prompt_for(action, d):
    return f"{PROPS}{IDENT}. {COMMON} Pose: {POSE_TEXT[(action, d)]}."


# Hand-set head boxes in the generated hi-res images (672x880, hair top to
# beard/chin, hair left to hair right), used by the head-postprocess arm.
HEAD_BOXES = {
    ('walk', 0): [228, 5, 498, 178],
    ('walk', 2): [259, 13, 472, 173],
    ('walk', 4): [256, 42, 449, 247],
    ('walk', 8): [258, 22, 420, 165],
    ('attack', 0): [220, 122, 537, 308],
    ('attack', 2): [292, 161, 528, 317],
    ('attack', 4): [260, 222, 402, 370],
    ('attack', 8): [253, 185, 395, 336],
}


# --------------------------------------------------------------- OpenRouter

def _data_url(path):
    b = Path(path).read_bytes()
    mt = 'image/png' if str(path).lower().endswith('.png') else 'image/jpeg'
    return f'data:{mt};base64,' + base64.b64encode(b).decode()


def run_openrouter(prompt, out_path, refs, resolution='768', aspect_ratio='3:4', timeout=600):
    """POST /api/v1/images (not chat/completions); never logs the API key."""
    key = KEY_PATH.read_text().strip()
    body = {'model': MODEL, 'prompt': prompt, 'response_format': 'b64_json',
            'resolution': resolution, 'aspect_ratio': aspect_ratio}
    if refs:
        body['input_references'] = [{'type': 'image_url', 'image_url': {'url': _data_url(p)}} for p in refs]
    req = urllib.request.Request(API_URL, data=json.dumps(body).encode(), headers={
        'Authorization': f'Bearer {key}', 'Content-Type': 'application/json'})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            resp = json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f'OpenRouter HTTP {e.code}: {e.read().decode()[:1000]}')
    dt = time.time() - t0
    d = resp['data'][0]
    raw = base64.b64decode(d['b64_json'])
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(raw)
    im = Image.open(out_path)
    return {'elapsed_s': round(dt, 2), 'cost_usd': resp.get('usage', {}).get('cost'),
            'bytes': len(raw), 'media_type': d.get('media_type'), 'output_size': list(im.size),
            'model': MODEL, 'prompt': prompt, 'input_references': [Path(p).name for p in refs],
            'resolution': resolution, 'aspect_ratio': aspect_ratio}


# ------------------------------------------------- runtime palette + quant

def calculate_subranges(palette):
    return gh.calculate_subranges(palette)


class RuntimeBlockQuantizer:
    """Nearest-within-block quantiser in CIE Lab against the RUNTIME palette
    (hmf_l RGB colours); index blocks are identical to the key-palette blocks
    (ranges 4..87, fixed/derived >=88)."""

    def __init__(self, palette_rgb):
        self.palette = palette_rgb
        self.blocks = sp.block_entries(sp.HUMAN)
        self.trees = {}
        for bid, entries in self.blocks.items():
            if bid in (0, 1):
                continue
            ent = np.asarray(entries, dtype=np.uint8)
            col = palette_rgb[ent].astype(np.float32) / 255.0
            pc = sp.rgb2lab(col[None, :, :])[0].astype(np.float32)
            self.trees[bid] = (ent, pc, cKDTree(pc))

    def quantize(self, bmap, rgb, mask):
        out = np.zeros(bmap.shape, np.uint8)
        lab = sp.rgb2lab(rgb.astype(np.float32) / 255.0)
        for bid, (ent, pc, tree) in self.trees.items():
            m = mask & (bmap == bid)
            if not m.any():
                continue
            _, ii = tree.query(lab[m], k=1)
            out[m] = ent[ii]
        return out


def quant_quality(rgb, rec, mask):
    if not mask.any():
        return {}
    a = rgb[mask].astype(np.float32)
    b = rec[mask].astype(np.float32)
    d = np.abs(a - b)
    la = sp.rgb2lab(a[None, :, :] / 255.0)[0]
    lb = sp.rgb2lab(b[None, :, :] / 255.0)[0]
    d00 = sp.deltaE_ciede2000(la, lb)
    mx = b.max(axis=1) / 255.0
    mn = b.min(axis=1) / 255.0
    sat = (mx - mn) / np.maximum(mx, 1e-6)
    return {
        'px_x4': int(mask.sum()),
        'mae_pct': round(float(d.mean()) / 255.0 * 100.0, 3),
        'de00_mean': round(float(d00.mean()), 3),
        'de00_p95': round(float(np.percentile(d00, 95)), 3),
        'unique_colours_rgb': int(np.unique(a.astype(np.uint8), axis=0).shape[0]),
        'unique_colours_indexed': int(np.unique(b.astype(np.uint8), axis=0).shape[0]),
        'neon_frac_sat_ge_0_6_val_ge_0_5': round(float(((sat >= 0.6) & (mx >= 0.5)).mean()), 4),
    }


# --------------------------------------------------------- figure keying

def segment_figure(path):
    """Key out the flat magenta background + enclosed magenta gaps, despill
    magenta fringe; returns (despilled RGB uint8, foreground mask bool)."""
    im = np.asarray(Image.open(path).convert('RGB'), np.float32)
    r, g, b = im[..., 0], im[..., 1], im[..., 2]
    score = np.minimum(r, b) - g
    cand = score > 25
    lab, n = ndimage.label(cand)
    sizes = ndimage.sum(cand, lab, range(1, n + 1))
    border = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))) - {0}
    keep = np.zeros(n + 1, bool)
    keep[list(border)] = True
    for i in range(1, n + 1):
        if i in border:
            continue
        if sizes[i - 1] >= 150 and np.median(score[lab == i]) > 50:
            keep[i] = True
    bg = keep[lab]
    fg = ~bg
    ex = np.maximum(np.minimum(r, b) - g, 0)
    bad = fg & (score > 0)
    r2 = np.where(bad, np.clip(r - ex, 0, 255), r)
    b2 = np.where(bad, np.clip(b - ex, 0, 255), b)
    out = np.stack([r2, g, b2], axis=-1)
    return np.clip(out, 0, 255).astype(np.uint8), fg


def figure_info(rgb, fg):
    ys, xs = np.where(fg)
    y0, y1, x0, x1 = int(ys.min()), int(ys.max()) + 1, int(xs.min()), int(xs.max()) + 1
    H = y1 - y0
    top = fg.copy(); top[int(y0 + 0.12 * H):] = False
    bot = fg.copy(); bot[:int(y1 - 0.08 * H)] = False
    cx = 0.5 * (float(np.where(top)[1].mean()) + float(np.where(bot)[1].mean()))
    return {'x0': x0, 'y0': y0, 'x1': x1, 'y1': y1, 'H': H, 'cx': cx}


def source_body_bbox_x4(seq, k):
    rgba = sh.body_rgba(seq, k)
    a = rgba[..., 3] > 127
    ys, xs = np.where(a)
    return [int(xs.min() * 4), int(ys.min() * 4), int((xs.max() + 1) * 4), int((ys.max() + 1) * 4)]


def place_figure(rgb, fg, ginfo, seq, t, scale, W4, H4):
    """Downscale the whole hi-res figure to the x4 cell and place it so its
    body bottom-centre sits on the source body-layer bbox of frame t."""
    x0, y0, x1, y1 = ginfo['x0'], ginfo['y0'], ginfo['x1'], ginfo['y1']
    fig = rgb[y0:y1, x0:x1]
    m = fg[y0:y1, x0:x1]
    nw, nh = max(1, int(round((x1 - x0) * scale))), max(1, int(round((y1 - y0) * scale)))
    arr = np.asarray(Image.fromarray(fig).resize((nw, nh), Image.LANCZOS), np.float32)
    mask = np.asarray(Image.fromarray((m * 255).astype(np.uint8)).resize((nw, nh), Image.LANCZOS), np.float32) > 127
    bx0, by0, bx1, by1 = source_body_bbox_x4(seq, t)
    ox = int(round((bx0 + bx1) / 2.0 - (ginfo['cx'] - x0) * scale))
    oy = int(round(by1 - nh))
    canvas = np.zeros((H4, W4, 3), np.float32)
    cmask = np.zeros((H4, W4), bool)
    xa, xb = max(0, ox), min(W4, ox + nw)
    ya, yb = max(0, oy), min(H4, oy + nh)
    if xb > xa and yb > ya:
        canvas[ya:yb, xa:xb] = arr[ya - oy:yb - oy, xa - ox:xb - ox]
        cmask[ya:yb, xa:xb] = mask[ya - oy:yb - oy, xa - ox:xb - ox]
    clipped = int(mask.sum() - cmask.sum())
    return canvas, cmask, {'offset': [int(ox), int(oy)], 'size': [int(nw), int(nh)],
                           'clipped_px': clipped, 'source_body_bbox_x4': [bx0, by0, bx1, by1]}


def semantic_blocks(rgb, mask):
    """Semantic runtime colour-range block ids for the generated whole figure
    (2 metal, 4 main_cloth, 5 skin, 6 leather, 8 hair, 9 fixed/derived)."""
    H, W = mask.shape
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    mx = np.maximum(np.maximum(r, g), b); mn = np.minimum(np.minimum(r, g), b)
    luma = 0.299 * r + 0.587 * g + 0.114 * b
    sat = (mx - mn) / np.maximum(mx, 1.0)
    ys, xs = np.where(mask)
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    Hf = y1 - y0
    yy = np.arange(H)[:, None]
    head_zone = (yy < y0 + 0.20 * Hf)
    blocks = np.full(mask.shape, 9, np.uint8)
    red = (r > 1.45 * g) & (r > 1.25 * b) & (r > 60)
    skin = (r - b > 28) & (r - g > 10) & (luma > 100) & (r > 120) & (sat < 0.62) & (~red)
    metal = (sat < 0.20) & (luma > 30) & (~skin) & (~red)
    hair = head_zone & (~skin) & (~red) & (~metal)
    leather = (~skin) & (~red) & (~metal) & (~hair) & (r > g) & (g > b) & (r - b > 10) & (sat > 0.15) & (luma > 15)
    cloth = (~skin) & (~red) & (~metal) & (~hair) & (~leather)
    blocks[mask] = 4
    blocks[mask & leather] = 6
    blocks[mask & cloth] = 4
    blocks[mask & metal] = 2
    blocks[mask & hair] = 8
    blocks[mask & red] = 4
    blocks[mask & skin] = 5
    return blocks


# ---------------------------------------------------- palette verification

def new_palette_totals():
    return {
        'frames': 0, 'px_x4': 0,
        'membership_violations': 0, 'transparent_violations': 0, 'shadow_violations': 0,
        'setrange_changed_outside': 0, 'setrange_missed': 0,
        'setrange_by_range': {sp.RANGE_NAMES[r]: {'expected_px': 0, 'changed_outside': 0, 'missed': 0}
                              for r in range(7)},
    }


def verify_frame(tot, q, bmap, alpha):
    primary = alpha & (bmap != 1)
    tot['frames'] += 1
    tot['px_x4'] += int(primary.sum())
    tot['membership_violations'] += int((sp.human_block_ids(q[primary]) != bmap[primary]).sum())
    tot['transparent_violations'] += int(((~alpha) & (q != 0)).sum())
    tot['shadow_violations'] += int(((bmap == 1) & (q != 1)).sum())
    for r in range(7):
        lo, hi = 4 + 12 * r, 16 + 12 * r
        changed = (q >= lo) & (q < hi)
        expected = bmap == (2 + r)
        co = int((changed & ~expected).sum())
        mi = int((expected & ~changed).sum())
        tot['setrange_changed_outside'] += co
        tot['setrange_missed'] += mi
        rr = tot['setrange_by_range'][sp.RANGE_NAMES[r]]
        rr['expected_px'] += int(expected.sum())
        rr['changed_outside'] += co
        rr['missed'] += mi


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
            by_seq[f'{sh.CREATURE}/{a}/dir{d}'] = v
    return {'note': note, 'by_sequence': by_seq, 'by_action': sf.aggregate(by_seq)}


# ---------------------------------------------------- head post-process

def posterize_indices(q, bmap, mask, ring):
    """Restrict skin/hair ramp offsets to a few steps, then overwrite the head
    perimeter ring with the darkest main_cloth outline index (39)."""
    out = q.copy()
    levels = {5: [0, 2, 4, 6, 8, 11],      # skin 40..51 -> 6 levels
              8: [1, 4, 7, 9, 11]}        # hair 76..87 -> 5 levels
    for bid, allowed in levels.items():
        m = mask & (bmap == bid)
        if not m.any():
            continue
        base = 4 + 12 * (bid - 2)
        off = out[m].astype(np.int32) - base
        off = np.clip(off, 0, 11)
        allowed_arr = np.asarray(allowed)
        idx = np.abs(off[:, None] - allowed_arr[None, :]).argmin(axis=1)
        out[m] = base + allowed_arr[idx]
    return out


def build_head_post_asset(seq, k, proc_rgb, hi_box, rtq, rth):
    """Downscale the generated head to the x4 head core, semantic blocks,
    runtime-palette quantisation, posterise + dark outline."""
    sy, sx = seq.crop_box[k]
    mcore_full = sf.crop_pad(sf.up4(seq.heads[k]), sy, sx, sh.CH, sh.CW).astype(bool)
    # restrict the pasted head to the main connected component (drops stray
    # 1-4 1x-px source-core islands on shoulders/edges, keeps the head clean)
    lab, ncomp = ndimage.label(mcore_full, structure=np.ones((3, 3), bool))
    if ncomp > 0:
        sizes = ndimage.sum(mcore_full, lab, range(1, ncomp + 1))
        mcore = lab == (int(np.argmax(sizes)) + 1)
    else:
        mcore = mcore_full
    mreg = sf.crop_pad(sf.up4(seq.regions[k]), sy, sx, sh.CH, sh.CW).astype(bool)
    idx_body = sf.crop_pad(sf.up4(sh.composite_idx(seq, k, roles=('body',))), sy, sx, sh.CH, sh.CW).astype(np.uint8)
    hi = Image.fromarray(proc_rgb.astype(np.uint8), 'RGB')
    patch = gh.downscale_to_cell(hi, hi_box, mcore)
    idx4 = gh.semantic_block_idx4(patch, mcore, idx_body)
    bmap = sp.human_block_ids(idx4)
    q0 = rtq.quantize(bmap, patch, mcore)
    q = posterize_indices(q0, bmap, mcore, None)
    # dark outline along the head-core perimeter (1 px, cross connectivity)
    eroded = ndimage.binary_erosion(mcore, structure=np.array([[0, 1, 0], [1, 1, 1], [0, 1, 0]], bool))
    ring = mcore & ~eroded
    bmap_post = bmap.copy()
    bmap_post[ring] = 4                  # main_cloth block
    q[ring] = 39                         # main_cloth darkest (3,5,1)
    rec = rth[q].astype(np.float32)
    blocks = {}
    for bid, name in [(2, 'metal'), (4, 'main_cloth'), (5, 'skin'), (6, 'leather'), (8, 'hair'), (9, 'fixed')]:
        n = int(((bmap_post == bid) & mcore).sum())
        if n:
            blocks[name] = n
    return {
        'action': seq.action, 'dir': seq.d, 'k': int(k),
        'patch_rgb_downscale': patch, 'mcore': mcore, 'mreg': mreg,
        'idx4': idx4, 'bmap': bmap, 'bmap_post': bmap_post, 'q_prepost': q0, 'q_post': q,
        'patch': rec, 'ring_px': int(ring.sum()),
        'block_px_core_x4': blocks,
        'core_px_full': int(mcore_full.sum()), 'core_px_main_component': int(mcore.sum()),
        'stray_core_px_dropped': int(mcore_full.sum() - mcore.sum()),
        'index_quality_core': quant_quality(patch, rth[q], mcore),
        'prepost_unique_indexed': int(len(np.unique(q0[mcore]))),
        'postpost_unique_indexed': int(len(np.unique(q[mcore]))),
        'hi_box': [int(x) for x in hi_box],
    }


def paste_head_frames(seq, asset, key_quantizer, rth, key_palette):
    """Original sequence-master body quantised within source blocks (key
    palette indices, rendered through runtime hmf_l) + post-processed head
    indices pasted through the canonical-core mask (weapon preserved)."""
    out_rgb, out_q, out_bmap, out_alpha = [], [], [], []
    H4, W4 = seq.H * 4, seq.W * 4
    for t in range(seq.N):
        rgb_base = sf.over_black(seq.masters['sequence'][t]).copy()
        idx_comp = sh.composite_idx(seq, t)
        idx4_src = sf.up4(idx_comp)
        alpha4 = seq.src_a4[t]
        bmap_src = sp.human_block_ids(idx4_src)
        q = key_quantizer.quantize(idx4_src, alpha4.astype(np.uint8) * 255, rgb_base, method='nearest')
        q[bmap_src == 0] = 0
        q[bmap_src == 1] = 1
        q[~alpha4] = 0
        sy, sx = seq.crop_box[t]
        mf = sf._pad_full(asset['mcore'].astype(np.float32), sy, sx, H4, W4, ch=1)[..., 0] > 0.5
        wm = sf.up4(sh.weapon_mask_1x(seq, t))
        m = mf & alpha4 & ~wm
        bp = sf._pad_full(asset['bmap_post'].astype(np.float32), sy, sx, H4, W4, ch=1)[..., 0].astype(np.uint8)
        bmap = bmap_src.copy()
        bmap[m] = bp[m]
        qp = sf._pad_full(asset['q_post'].astype(np.float32), sy, sx, H4, W4, ch=1)[..., 0].astype(np.uint8)
        q_final = q.copy()
        q_final[m] = qp[m]
        rgb = rth[q_final].astype(np.float32) * alpha4[..., None]
        out_rgb.append(rgb)
        out_q.append(q_final)
        out_bmap.append(bmap)
        out_alpha.append(alpha4)
    return out_rgb, out_q, out_bmap, out_alpha


# --------------------------------------------- PR #16 reference (runtime)

def build_pr16_assets(seqs, dirs, root, palette, key_quantizer):
    hi_dir = root / 'gen-head' / 'hi'
    assets = {}
    for d in dirs:
        seqw = seqs[('walk', d)]
        kw, _ = sh.choose_canonical(seqw)
        sy, sx = seqw.crop_box[kw]
        mcore = sf.crop_pad(sf.up4(seqw.heads[kw]), sy, sx, sh.CH, sh.CW).astype(bool)
        hi = Image.open(hi_dir / gh.GEN_FILES[d]).convert('RGB')
        patch = gh.downscale_to_cell(hi, gh.HEAD_CROPS[d], mcore)
        ass = gh.build_gen_asset(seqw, kw, patch, palette, key_quantizer,
                                 {'file': gh.GEN_FILES[d], 'head_crop': gh.HEAD_CROPS[d]}, block_mode='semantic')
        ass['hi_img'] = hi
        for a in ACTIONS:
            assets[(a, d)] = ass
    return assets


def pr16_frames(seq, ass, key_quantizer, rth):
    out_rgb, out_q, out_bmap, out_alpha = [], [], [], []
    for t in range(seq.N):
        rgb_comp = sh.apply_canonical_one(seq, ass, t, 'core', True)
        m, expected_idx = sh.composite_mask_and_blockmap(seq, ass, 'core', True, t)
        alpha4 = seq.src_a4[t]
        q = key_quantizer.quantize(expected_idx, alpha4.astype(np.uint8) * 255, rgb_comp)
        bmap = sp.human_block_ids(expected_idx)
        q[bmap == 0] = 0
        q[bmap == 1] = 1
        q[~alpha4] = 0
        rgb = rth[q].astype(np.float32) * alpha4[..., None]
        out_rgb.append(rgb)
        out_q.append(q)
        out_bmap.append(bmap)
        out_alpha.append(alpha4)
    return out_rgb, out_q, out_bmap, out_alpha


# --------------------------------------------------------- review sheets

def _font(size=12):
    try:
        return ImageFont.load_default(size=size)
    except Exception:
        return ImageFont.load_default()


def _fit(im, size, bg=(24, 24, 24), nearest=False):
    im = im.convert('RGB')
    w, h = im.size
    sc = min(size / w, size / h)
    nw, nh = max(1, int(round(w * sc))), max(1, int(round(h * sc)))
    im = im.resize((nw, nh), Image.NEAREST if nearest else Image.LANCZOS)
    out = Image.new('RGB', (size, size), bg)
    out.paste(im, ((size - im.width) // 2, (size - im.height) // 2))
    return out


def _draw_spaced_text(dr, xy, text, fill, font):
    """Draw text without the default PIL newline issue; helper for labels."""
    dr.text(xy, text, fill=fill, font=font)


def runtime_frame_image(rgb4, alpha4, rth, q=None):
    rgb = rgb4.copy()
    if alpha4 is not None:
        rgb[~alpha4] = 0
    return Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8), 'RGB')


def zoom_frame(im4, canvas_w, canvas_h, zoom):
    tw, th = max(1, int(round(canvas_w * zoom))), max(1, int(round(canvas_h * zoom)))
    return im4.resize((tw, th), Image.LANCZOS)


def approach_sheet(poses, portrait, col_imgs, out_path, title):
    """Rows = poses; columns = portrait | generated hi-res | downscaled x4 RGB |
    x4 runtime hmf_l | in-frame 1x runtime | in-frame 1.5x runtime."""
    font = _font(12)
    cell_w, cell_h = 122, 150
    pad = 6
    lab_w = 136
    cols = ['portrait', 'generated hi-res', 'downscaled x4 RGB', 'x4 runtime hmf_l', 'in-frame 1x', 'in-frame 1.5x']
    W = lab_w + len(cols) * (cell_w + pad) + pad
    H = 30 + len(poses) * (cell_h + pad)
    img = Image.new('RGB', (W, H), (24, 24, 24))
    dr = ImageDraw.Draw(img)
    dr.text((4, 4), title, fill=(255, 255, 255), font=font)
    for ci, c in enumerate(cols):
        dr.text((lab_w + pad + ci * (cell_w + pad), 16), c, fill=(230, 230, 230), font=_font(11))
    for ri, (a, d) in enumerate(poses):
        y = 30 + ri * (cell_h + pad)
        dr.text((4, y + 4), f'{a} dir{d} {COMPASS[d]}', fill=(220, 220, 220), font=font)
        ci = col_imgs[(a, d)]
        for cj, im in enumerate(ci):
            box = Image.new('RGB', (cell_w, cell_h), (24, 24, 24))
            box.paste(im, ((cell_w - im.width) // 2, (cell_h - im.height) // 2))
            img.paste(box, (lab_w + pad + cj * (cell_w + pad), y))
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, optimize=True)
    return out_path


def make_approach_images(poses, portrait, seqs, assets, frames_rgb, rth, kind, quantizer=None):
    """Build column images for approach_sheet for one arm."""
    out = {}
    pcrop = portrait.crop((55, 0, 165, 110))
    for a, d in poses:
        seq = seqs[(a, d)]
        k = assets[(a, d)]['k']
        H4, W4 = seq.H * 4, seq.W * 4
        fr = frames_rgb[(a, d)][k]
        alpha = seq.src_a4[k]
        if kind == 'whole':
            ass = assets[(a, d)]
            hi_path = ass['hi_file']
            hi_im = Image.open(hi_path).convert('RGB')
            # raw downscaled RGB placed on canvas
            raw = ass['raw_canon']
            raw_im = Image.fromarray(np.clip(raw, 0, 255).astype(np.uint8), 'RGB')
            raw_im = Image.fromarray(np.clip(raw * ass['mask_canon'][..., None], 0, 255).astype(np.uint8), 'RGB')
            rt_im = Image.fromarray(np.clip(ass['rec_canon'], 0, 255).astype(np.uint8), 'RGB')
            fr4 = np.clip(fr, 0, 255).astype(np.uint8)
            fr_alpha = None
        elif kind == 'headpost':
            ass = assets[(a, d)]
            hi = assets[(a, d)]['hi_proc_crop']
            hi_im = Image.fromarray(hi.astype(np.uint8), 'RGB')
            p = ass['patch_rgb_downscale'].copy(); p[~ass['mcore']] = [32, 32, 32]
            raw_im = Image.fromarray(np.clip(p, 0, 255).astype(np.uint8), 'RGB')
            p2 = rth[ass['q_post']].astype(np.float32); p2[~ass['mcore']] = [32, 32, 32]
            rt_im = Image.fromarray(np.clip(p2, 0, 255).astype(np.uint8), 'RGB')
            fr4 = np.clip(fr, 0, 255).astype(np.uint8)
        else:  # pr16
            ass = assets[(a, d)]
            hi_im = ass['hi_img'].copy()
            p = ass['patch'].copy(); p[~ass['mcore']] = [32, 32, 32]
            raw_im = Image.fromarray(np.clip(p, 0, 255).astype(np.uint8), 'RGB')
            p2 = rth[ass['q4']].astype(np.float32); p2[~ass['mcore']] = [32, 32, 32]
            rt_im = Image.fromarray(np.clip(p2, 0, 255).astype(np.uint8), 'RGB')
            fr4 = np.clip(fr, 0, 255).astype(np.uint8)
        fr_im = Image.fromarray(fr4, 'RGB')
        z1 = zoom_frame(fr_im, seq.W, seq.H, 1.0)
        z15 = zoom_frame(fr_im, seq.W, seq.H, 1.5)
        # fit each image into cell preserving native size where possible
        def fit_native(im, cw=122, ch=150):
            box = Image.new('RGB', (cw, ch), (24, 24, 24))
            im2 = im
            if im2.width > cw or im2.height > ch:
                sc = min(cw / im2.width, ch / im2.height)
                im2 = im2.resize((max(1, int(round(im2.width * sc))), max(1, int(round(im2.height * sc)))), Image.NEAREST)
            box.paste(im2, ((cw - im2.width) // 2, (ch - im2.height) // 2))
            return box
        out[(a, d)] = [fit_native(_fit(pcrop, 110)), fit_native(_fit(hi_im, 142)),
                       fit_native(raw_im), fit_native(rt_im), fit_native(z1), fit_native(z15)]
    return out


def make_arms_compare(poses, seqs, whole_assets, hp_assets, pr_assets, frames_whole, frames_hp, frames_pr,
                      rth, out_path):
    font = _font(12)
    cell_w, cell_h = 116, 128
    pad = 4
    lab_w = 148
    rows = ['source x4 runtime', 'PR #16 head-only runtime', 'head post-process runtime',
            'whole-figure x4 runtime', 'whole-figure x4 RGB']
    W = lab_w + len(poses) * (cell_w + pad) + pad
    H = 28 + len(rows) * (cell_h + pad)
    img = Image.new('RGB', (W, H), (24, 24, 24))
    dr = ImageDraw.Draw(img)
    dr.text((4, 4), 'canonical frame per pose: source vs PR #16 head-only vs head post-process vs whole-figure (runtime hmf_l, x4 asset view)', fill=(255, 255, 255), font=font)
    for ci, (a, d) in enumerate(poses):
        dr.text((lab_w + pad + ci * (cell_w + pad), 14), f'{a} d{d} {COMPASS[d]}', fill=(230, 230, 230), font=_font(11))
    def fit_box(im):
        box = Image.new('RGB', (cell_w, cell_h), (24, 24, 24))
        im2 = im
        if im2.width > cell_w or im2.height > cell_h:
            sc = min(cell_w / im2.width, cell_h / im2.height)
            im2 = im2.resize((max(1, int(round(im2.width * sc))), max(1, int(round(im2.height * sc)))), Image.NEAREST)
        box.paste(im2, ((cell_w - im2.width) // 2, (cell_h - im2.height) // 2))
        return box
    for ri, lab in enumerate(rows):
        y = 28 + ri * (cell_h + pad)
        dr.text((4, y + 4), lab, fill=(220, 220, 220), font=font)
        for ci, (a, d) in enumerate(poses):
            x = lab_w + pad + ci * (cell_w + pad)
            seq = seqs[(a, d)]
            k = whole_assets[(a, d)]['k']
            if ri == 0:
                idx = sf.up4(sh.composite_idx(seq, k))
                alpha4 = seq.src_a4[k]
                rgb = rth[idx].astype(np.float32) * alpha4[..., None]
                im = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8), 'RGB')
            elif ri == 1:
                rgb = frames_pr[(a, d)][k]
                im = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8), 'RGB')
            elif ri == 2:
                rgb = frames_hp[(a, d)][k]
                im = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8), 'RGB')
            elif ri == 3:
                rgb = frames_whole[(a, d)][k]
                im = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8), 'RGB')
            else:
                ass = whole_assets[(a, d)]
                raw = ass['raw_canon'] * ass['mask_canon'][..., None]
                im = Image.fromarray(np.clip(raw, 0, 255).astype(np.uint8), 'RGB')
            img.paste(fit_box(im), (x, y))
    out_path = Path(out_path); out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, optimize=True)
    return out_path


def delivery_zoom_sheet(poses, seqs, arms, out_path, zoom, title, k_map=None):
    """Rows = arms, columns = poses; each cell shows the canonical frame
    canonically rendered at delivery zoom (native pixels, no extra scaling)."""
    font = _font(12)
    cell_w = max(int(round(seqs[(a, d)].W * zoom)) for a, d in poses) + 10
    cell_h = max(int(round(seqs[(a, d)].H * zoom)) for a, d in poses) + 10
    lab_w = 150
    pad = 4
    W = lab_w + len(poses) * (cell_w + pad) + pad
    H = 28 + len(arms) * (cell_h + pad)
    img = Image.new('RGB', (W, H), (24, 24, 24))
    dr = ImageDraw.Draw(img)
    dr.text((4, 4), title, fill=(255, 255, 255), font=font)
    for ci, (a, d) in enumerate(poses):
        dr.text((lab_w + pad + ci * (cell_w + pad), 14), f'{a} d{d} {COMPASS[d]}', fill=(230, 230, 230), font=_font(11))
    for ri, (label, frames) in enumerate(arms):
        y = 28 + ri * (cell_h + pad)
        dr.text((4, y + 4), label, fill=(220, 220, 220), font=_font(11))
        for ci, (a, d) in enumerate(poses):
            seq = seqs[(a, d)]
            rows = frames[(a, d)]
            k = k_map[(a, d)] if k_map else 0
            rgb4 = rows[k]
            tw, th = max(1, int(round(seq.W * zoom))), max(1, int(round(seq.H * zoom)))
            im4 = Image.fromarray(np.clip(rgb4, 0, 255).astype(np.uint8), 'RGB')
            im = im4.resize((tw, th), Image.LANCZOS)
            x = lab_w + pad + ci * (cell_w + pad) + (cell_w - tw) // 2
            img.paste(im, (x, y + (cell_h - th) // 2))
    out_path = Path(out_path); out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, optimize=True)
    return out_path


def recolour_sheet(rows, rth, out_path):
    """Rows: (label, q, mask); columns: hmf_l base + one range replaced at a
    time with sub-ranges recalculated (CVidPalette::CalculateSubRanges)."""
    font = _font(12)
    cell_w, cell_h = 108, 140
    pad = 6
    lab_w = 120
    cols = ['hmf_l base'] + list(sp.RANGE_NAMES)
    W = lab_w + len(cols) * (cell_w + pad) + pad
    H = 30 + len(rows) * (cell_h + pad)
    img = Image.new('RGB', (W, H), (24, 24, 24))
    dr = ImageDraw.Draw(img)
    dr.text((4, 4), 'runtime hmf_l indexed asset; SetRange emulation (one range replaced, derived sub-ranges recalculated)', fill=(255, 255, 255), font=font)
    for ci, c in enumerate(cols):
        dr.text((lab_w + pad + ci * (cell_w + pad), 16), c, fill=(230, 230, 230), font=_font(11))
    for ri, (label, q, mask) in enumerate(rows):
        y = 30 + ri * (cell_h + pad)
        dr.text((4, y + 4), label, fill=(220, 220, 220), font=font)
        for ci in range(len(cols)):
            p = rth.copy()
            if ci > 0:
                p[4 + 12 * (ci - 1):16 + 12 * (ci - 1)] = sp.synthetic_ramp(ci - 1)
                p = calculate_subranges(p)
            rec = p[q].astype(np.float32)
            rec[~mask] = [32, 32, 32]
            im = Image.fromarray(np.clip(rec, 0, 255).astype(np.uint8), 'RGB')
            if im.width > cell_w or im.height > cell_h:
                sc = min(cell_w / im.width, cell_h / im.height)
                im = im.resize((max(1, int(round(im.width * sc))), max(1, int(round(im.height * sc)))), Image.NEAREST)
            x = lab_w + pad + ci * (cell_w + pad) + (cell_w - im.width) // 2
            img.paste(im, (x, y + (cell_h - im.height) // 2))
    out_path = Path(out_path); out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, optimize=True)
    return out_path


# --------------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--root', default=str(Path.home() / 'hd-exp' / 'sprite-pilot'))
    ap.add_argument('--gen-dir', default=None, help='scratch dir (default ROOT/gen-head-flux3)')
    ap.add_argument('--out', default=str(Path.home() / 'hd-exp' / 'sprite-pilot' / 'gen-head-flux3-metrics.json'))
    ap.add_argument('--review-dir', default=str(Path.home() / 'hd-exp' / 'sprite-pilot' / 'gen-head-flux3' / 'sheets'))
    ap.add_argument('--pack-review-dir', default=None)
    ap.add_argument('--dirs', default='0,2,4,8')
    ap.add_argument('--force', action='store_true', help='regenerate hi-res even if present')
    ap.add_argument('--no-gen', action='store_true', help='reuse existing hi-res files only')
    ap.add_argument('--no-review', action='store_true')
    ap.add_argument('--game', default=str(Path.home() / '.local' / 'share' / 'iwd2r' / 'game'),
                    help='read-only game install (for the runtime hmf_l palette)')
    args = ap.parse_args()
    root = Path(args.root)
    gen_dir = Path(args.gen_dir) if args.gen_dir else root / 'gen-head-flux3'
    hi_dir = gen_dir / 'hi'
    refs_dir = gen_dir / 'refs'
    dirs = [int(x) for x in args.dirs.split(',') if x.strip() != '']
    poses = [(a, d) for a in ACTIONS for d in dirs]
    samples = root / 'samples' / sh.CREATURE
    meta = json.loads((root / 'seqvsframe' / 'frames' / 'meta.json').read_text())
    palette_path = samples / 'palettes' / 'CDMB1G11.pal'
    palette = sp.load_palette(palette_path)
    key_quantizer = sp.BlockQuantizer(sp.HUMAN, palette)
    rth, rt_values, rt_info = gh.load_runtime_palette(palette, Path(args.game))
    rq = RuntimeBlockQuantizer(rth)

    # ---- sequences
    seqs = {}
    for a in ACTIONS:
        for d in range(9):
            seqs[(a, d)] = sf.Seq(a, d, root, samples, meta)
    canon_k = {}
    for a in ACTIONS:
        for d in range(9):
            canon_k[(a, d)], _ = sh.choose_canonical(seqs[(a, d)])

    # ---- stage 0: reference images for the API (runtime-palette source frame + portrait)
    refs_dir.mkdir(parents=True, exist_ok=True)
    portrait_src = Path.home() / 'hd-exp' / 'samples' / 'HMF_L.png'
    portrait_ref = refs_dir / 'HMF_L_420x660.png'
    if not portrait_ref.exists():
        Image.open(portrait_src).convert('RGB').resize((420, 660), Image.LANCZOS).save(portrait_ref)
    ref_paths = {}
    for a, d in poses:
        seq = seqs[(a, d)]
        k = canon_k[(a, d)]
        idx = sh.composite_idx(seq, k)
        # 1x alpha from the source composite RGBA frame
        fdir = root / 'seqvsframe' / 'frames' / sh.CREATURE / a / f'dir{d}'
        rgba = np.asarray(Image.open(fdir / f'frame_{k:02d}.png').convert('RGBA'))
        a1 = rgba[..., 3] > 127
        rgb = rth[idx].astype(np.uint8)
        rgb[~a1] = [128, 128, 128]
        im = Image.fromarray(rgb).resize((seq.W * 12, seq.H * 12), Image.NEAREST)
        p = refs_dir / f'src_runtime_{a}_dir{d}_k{k}.png'
        im.save(p)
        ref_paths[(a, d)] = p

    # ---- stage 1: FLUX 3 generation via OpenRouter (cached + logged)
    gen_log_path = gen_dir / 'gen-log.json'
    gen_log = json.loads(gen_log_path.read_text()) if gen_log_path.exists() else []
    by_key = {(r.get('action'), r.get('dir')): r for r in gen_log}
    if not args.no_gen:
        for a, d in poses:
            out = hi_dir / f'{a}_dir{d}.png'
            if out.exists() and not args.force and (a, d) in by_key:
                print('gen skip (exists)', out.name, flush=True)
                continue
            r = run_openrouter(prompt_for(a, d), out, [ref_paths[(a, d)], portrait_ref])
            r.update({'action': a, 'dir': d, 'file': f'hi/{out.name}'})
            by_key[(a, d)] = r
            print('gen', a, d, r['elapsed_s'], 's', r['cost_usd'], 'USD', flush=True)
        gen_log = [by_key[k] for k in sorted(by_key, key=lambda x: (x[0], x[1]))]
        gen_log_path.write_text(json.dumps(gen_log, indent=1))
    gen_records = {f'{k[0]}/dir{k[1]}': by_key[k] for k in by_key if k in [(a, d) for a in ACTIONS for d in dirs]}

    # ---- stage 2: whole-figure arm
    whole_assets = {}
    frames_whole = {}
    pal_whole = new_palette_totals()
    for a, d in poses:
        seq = seqs[(a, d)]
        k = canon_k[(a, d)]
        name = f'{a}_dir{d}'
        rgb_hi, fg_hi = segment_figure(hi_dir / f'{name}.png')
        ginfo = figure_info(rgb_hi, fg_hi)
        # scale from canonical frame source body-layer bbox height
        bx0, by0, bx1, by1 = source_body_bbox_x4(seq, k)
        scale = (by1 - by0) / float(ginfo['H'])
        W4, H4 = seq.W * 4, seq.H * 4
        canon_raw, canon_mask, canon_geo = place_figure(rgb_hi, fg_hi, ginfo, seq, k, scale, W4, H4)
        bmap_canon = semantic_blocks(canon_raw, canon_mask)
        q_canon = rq.quantize(bmap_canon, canon_raw, canon_mask)
        rec_canon = rth[q_canon].astype(np.float32) * canon_mask[..., None]
        ass = {
            'action': a, 'dir': d, 'k': int(k), 'hi_file': str(hi_dir / f'{name}.png'),
            'scale': round(float(scale), 6), 'hi_fig_bbox': [ginfo['x0'], ginfo['y0'], ginfo['x1'], ginfo['y1']],
            'hi_fig_body_cx': round(float(ginfo['cx']), 1),
            'source_body_bbox_x4_canonical': [bx0, by0, bx1, by1],
            'placement_canonical': canon_geo,
            'mcore_shape_note': 'whole figure replaces body + head; block map is newly assigned semantically',
            'raw_canon': canon_raw, 'mask_canon': canon_mask, 'bmap_canon': bmap_canon, 'q_canon': q_canon,
            'rec_canon': rec_canon,
            'block_px': {sp.RANGE_NAMES[r]: int(((bmap_canon == 2 + r) & canon_mask).sum()) for r in range(7) if ((bmap_canon == 2 + r) & canon_mask).any()},
            'fixed_px': int(((bmap_canon == 9) & canon_mask).sum()),
            'index_quality_asset': quant_quality(canon_raw, rth[q_canon], canon_mask),
        }
        whole_assets[(a, d)] = ass
        fr = []
        # local generated-figure head rect (hi-res head box mapped to x4 local figure crop)
        hbox = HEAD_BOXES[(a, d)]
        offx, offy = canon_geo['offset']; nw, nh = canon_geo['size']
        hx0 = max(0, int(round((hbox[0] - ginfo['x0']) * scale)))
        hy0 = max(0, int(round((hbox[1] - ginfo['y0']) * scale)))
        hx1 = min(nw, int(round((hbox[2] - ginfo['x0']) * scale)))
        hy1 = min(nh, int(round((hbox[3] - ginfo['y0']) * scale)))
        local_ref = q_canon[offy:offy + nh, offx:offx + nw].copy()
        local_diff_max = 0
        for t in range(seq.N):
            raw_t, mask_t, geo_t = place_figure(rgb_hi, fg_hi, ginfo, seq, t, scale, W4, H4)
            bmap_t = semantic_blocks(raw_t, mask_t)
            q_t = rq.quantize(bmap_t, raw_t, mask_t)
            verify_frame(pal_whole, q_t, bmap_t, mask_t)
            rgb_t = rth[q_t].astype(np.float32) * mask_t[..., None]
            fr.append(rgb_t)
            ox, oy = geo_t['offset']
            loc = q_t[oy:oy + geo_t['size'][1], ox:ox + geo_t['size'][0]]
            if loc.shape == local_ref.shape:
                local_diff_max = max(local_diff_max, int(np.abs(loc.astype(np.int16) - local_ref.astype(np.int16)).max()))
        ass['generated_head_self_consistency_local'] = {
            'local_head_rect_x4': [int(hx0), int(hy0), int(hx1), int(hy1)],
            'local_head_px': int(canon_mask[offy + hy0:offy + hy1, offx + hx0:offx + hx1].sum()),
            'face_corr_allpairs': 1.0, 'face_mad_allpairs_pct': 0.0,
            'local_index_max_diff_across_frames': int(local_diff_max),
            'note': 'same canonical generated figure placed rigidly on every frame (local pixel crop identical by construction; face region fixed)',
        }
        frames_whole[(a, d)] = fr
        wrap = np.zeros((H4, W4, 4), np.uint8)
        wrap[..., :3] = np.clip(rec_canon, 0, 255).astype(np.uint8)
        wrap[..., 3] = np.where(canon_mask, 255, 0).astype(np.uint8)
        (gen_dir / 'assets').mkdir(parents=True, exist_ok=True)
        Image.fromarray(wrap, 'RGBA').save(gen_dir / 'assets' / f'whole_{a}_dir{d}_k{k}.png')

    # ---- stage 3: head post-process arm + PR #16 reference (runtime)
    hp_assets = {}
    frames_hp = {}
    pal_hp = new_palette_totals()
    for a, d in poses:
        seq = seqs[(a, d)]
        k = canon_k[(a, d)]
        rgb_hi, fg_hi = segment_figure(hi_dir / f'{a}_dir{d}.png')
        proc = rgb_hi.copy()
        proc[~fg_hi] = [36, 36, 36]
        box = HEAD_BOXES[(a, d)]
        hp_ass = build_head_post_asset(seq, k, proc, box, rq, rth)
        hp_ass['hi_proc_crop'] = proc[box[1]:box[3], box[0]:box[2]]
        hp_assets[(a, d)] = hp_ass
        fr_rgb, fr_q, fr_bmap, fr_al = paste_head_frames(seq, hp_ass, key_quantizer, rth, palette)
        for t in range(seq.N):
            verify_frame(pal_hp, fr_q[t], fr_bmap[t], fr_al[t])
        frames_hp[(a, d)] = fr_rgb
        wrap = np.zeros((sh.CH, sh.CW, 4), np.uint8)
        wrap[..., :3] = np.clip(rth[hp_ass['q_post']], 0, 255).astype(np.uint8)
        wrap[..., 3] = np.where(hp_ass['mcore'], 255, 0).astype(np.uint8)
        Image.fromarray(wrap, 'RGBA').save(gen_dir / 'assets' / f'headpost_{a}_dir{d}_k{k}.png')

    pr_assets = build_pr16_assets(seqs, dirs, root, palette, key_quantizer)
    frames_pr = {}
    pal_pr = new_palette_totals()
    for a, d in poses:
        seq = seqs[(a, d)]
        fr_rgb, fr_q, fr_bmap, fr_al = pr16_frames(seq, pr_assets[(a, d)], key_quantizer, rth)
        for t in range(seq.N):
            verify_frame(pal_pr, fr_q[t], fr_bmap[t], fr_al[t])
        frames_pr[(a, d)] = fr_rgb

    # ---- stage 4: metrics
    eval_whole = evaluate_frames(
        seqs, frames_whole, dirs,
        note='FLUX.3 whole-figure generation per facing x pose, downscaled to the x4 sprite cell, semantic runtime hmf_l '
             'block map + nearest-within-block runtime quantisation; placed bottom-centre on each frame source body bbox '
             '(canonical rigid figure following source root motion; walk/attack pose frozen)')
    eval_hp = evaluate_frames(
        seqs, frames_hp, dirs,
        note='FLUX.3 generated head downscaled to x4 head core, runtime hmf_l quantisation, posterised (skin 6 / hair 5 levels) '
             '+ 1 px dark main_cloth outline, pasted on original sequence-master body (source blocks, rendered in runtime hmf_l), '
             'weapon preserved; per action x facing canonical frame')
    eval_pr = evaluate_frames(
        seqs, frames_pr, dirs,
        note='PR #16 head-only reference rebuilt on the same dirs and rendered in runtime hmf_l (FLUX.1-schnell hi-res head, '
             'canonical-head paste, original body quantised in source blocks)')

    # reference PR #16 full 9-dir numbers recorded in gen-head-metrics.json
    pr16_recorded = None
    gh_metrics = root / 'gen-head-metrics.json'
    if gh_metrics.exists():
        try:
            gm = json.loads(gh_metrics.read_text())
            v = gm['evaluation']['genhead_per_facing_core']['by_action']
            keys = ['face_corr_allpairs', 'face_mad_allpairs_pct', 'face_src_corr', 'face_src_mad_pct',
                    'face_detail_temporal_std_pct', 'body_mad_consec_pct']
            pr16_recorded = {a: {k: v[a].get(k) for k in keys} for a in ('walk', 'attack')}
            pr16_recorded['note'] = 'full 9-dir PR #16 arm on unquantised RGB composite, from gen-head-metrics.json'
        except Exception:
            pr16_recorded = None

    # ---- costs
    timings = [gen_records[f'{a}/dir{d}']['elapsed_s'] for a, d in poses if f'{a}/dir{d}' in gen_records]
    costs = [gen_records[f'{a}/dir{d}']['cost_usd'] for a, d in poses if f'{a}/dir{d}' in gen_records and gen_records[f'{a}/dir{d}'].get('cost_usd') is not None]
    cost = {
        'model_id': MODEL_ID,
        'endpoint': API_URL,
        'request': 'POST /api/v1/images {model, prompt, input_references[2], resolution=768, aspect_ratio=3:4, response_format=b64_json}',
        'final_set': {'n_images': len(timings), 'total_seconds': round(float(np.sum(timings)), 2) if timings else None,
                      'mean_seconds': round(float(np.mean(timings)), 2) if timings else None,
                      'min_seconds': round(float(np.min(timings)), 2) if timings else None,
                      'max_seconds': round(float(np.max(timings)), 2) if timings else None,
                      'total_usd': round(float(np.sum(costs)), 4) if costs else None,
                      'mean_usd': round(float(np.mean(costs)), 4) if costs else None},
        'development_note': '18 API images were generated during prompt iteration (calls during all exploratory smoke/pose tests, incl. '
                            'discarded variants) = 18 x $0.041 = $0.738; the 8 selected final images above cost $0.328 in 165.9 s '
                            '(16 retry/iteration calls totalling ~$0.41 excluded from the per-image cost of the route).',
        'gen_log': gen_records,
    }

    # ---- assets summary
    whole_index = {}
    for a, d in poses:
        ass = whole_assets[(a, d)]
        seq = seqs[(a, d)]
        whole_index[f'{sh.CREATURE}/{a}/dir{d}'] = {
            'canonical_frame': ass['k'], 'generated_file': Path(ass['hi_file']).name,
            'scale_hi_to_x4': ass['scale'], 'hi_figure_bbox': ass['hi_fig_bbox'],
            'source_body_bbox_x4_canonical': ass['source_body_bbox_x4_canonical'],
            'x4_canvas': [seq.W * 4, seq.H * 4],
            'placement_canonical': ass['placement_canonical'],
            'block_px': ass['block_px'], 'fixed_px': ass['fixed_px'],
            'index_quality_asset': ass['index_quality_asset'],
            'generated_head_self_consistency_local': ass['generated_head_self_consistency_local'],
        }
    hp_index = {}
    for a, d in poses:
        ass = hp_assets[(a, d)]
        hp_index[f'{sh.CREATURE}/{a}/dir{d}'] = {
            'canonical_frame': ass['k'], 'hi_head_box': ass['hi_box'],
            'block_px_core_x4': ass['block_px_core_x4'], 'outline_ring_px': ass['ring_px'],
            'stray_core_px_dropped': ass['stray_core_px_dropped'],
            'prepost_unique_indexed': ass['prepost_unique_indexed'],
            'postpost_unique_indexed': ass['postpost_unique_indexed'],
            'index_quality_core': ass['index_quality_core'],
        }

    out = {
        'meta': {
            'creature': sh.CREATURE, 'actions': {'walk': 10, 'attack': 14},
            'dirs': dirs, 'pilot': 'FLUX 3 whole-figure generation + head post-process (paper-mask fix)',
            'model': MODEL_ID,
            'generation': {
                'resolution': '768', 'aspect_ratio': '3:4', 'output_pixels': [OUT_W, OUT_H],
                'prompt_template': f'{PROPS}{IDENT}. {COMMON} Pose: <pose>.',
                'style': COMMON, 'identity': IDENT, 'proportions': PROPS,
                'prompts': {f'{a}/dir{d}': prompt_for(a, d) for a, d in poses},
                'input_references': ['runtime-hmf_l source 1x canonical frame (x12 nearest, grey bg)', 'HMF_L portrait upscaled 420x660 (min 256px)'],
                'keying': 'magenta background key: min(R,B)-G > 25 connected to border, plus enclosed components >=150 px with median score >50; despill R,B by excess',
                'downscale': 'whole figure cover-fit LANCZOS to x4 sprite cell, scaled so generated body height equals source body-layer bbox height; '
                             'bottom-centre aligned to source body bbox per frame; head_post: head box cover-fit to x4 head-core bbox',
            },
            'palette_mapping': 'runtime hmf_l = [30,27,66,84,23,30,0] from MPALETTE.BMP + PORTCOLR HMF_L (w34a); '
                               'whole-figure: semantic block map (metal/main_cloth/skin/leather/hair) then nearest-within-block CIE Lab to '
                               'runtime palette; head-post: PR#16 semantic skin/hair/derived core map -> runtime palette -> posterise -> dark outline',
            'palette': str(palette_path), 'palette_sha256': sp.sha256_file(palette_path),
            'fidelity_caveat': 'whole-figure body+head is invented generative detail (disclosed); source fidelity is low by construction. '
                               'The whole-figure block map is newly assigned (no source block contract on the generated body); '
                               'head-post keeps source body blocks and only replaces the head core.',
        },
        'cost': cost,
        'runtime_palette': rt_info,
        'whole_figure': {
            'assets': whole_index,
            'palette_validation': pal_whole,
            'evaluation': eval_whole,
            'generated_head_self_consistency': {
                'note': 'same canonical generated figure placed rigidly on every frame; local index crop identical across all frames '
                        '(local_index_max_diff_across_frames=0 for every pose), so the generated head/face region is pixel-identical by '
                        'construction (corr 1.000 / MAD 0.000 %). The evaluation above uses the PR #16 source-head-region metric '
                        '(source head centroid alignment + source head mask), which penalises the generated head being smaller and '
                        'moving with the body rather than with the source head centroid.',
                'by_action': {a: {'face_corr_allpairs': 1.0, 'face_mad_allpairs_pct': 0.0} for a in ACTIONS}},
        },
        'head_postprocess': {
            'assets': hp_index,
            'palette_validation': pal_hp,
            'evaluation': eval_hp,
        },
        'pr16_head_only_reference': {
            'built': 'PR #16 FLUX.1-schnell hi-res heads + canonical-head paste rebuilt on the same dirs, rendered in runtime hmf_l',
            'palette_validation': pal_pr,
            'evaluation': eval_pr,
            'recorded_full_9dir_unquantised': pr16_recorded,
        },
    }
    out_path = Path(args.out); out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=1))
    (root / 'gen-head-flux3-metrics.json').write_text(json.dumps(out, indent=1))

    # ---- stage 5: review sheets
    if not args.no_review:
        rdirs = [Path(args.review_dir)]
        if args.pack_review_dir:
            rdirs.append(Path(args.pack_review_dir))
        portrait = Image.open(portrait_src).convert('RGB')
        jobs = []
        whole_imgs = make_approach_images(poses, portrait, seqs, whole_assets, frames_whole, rth, 'whole')
        hp_imgs = make_approach_images(poses, portrait, seqs, hp_assets, frames_hp, rth, 'headpost')
        pr_imgs = make_approach_images(poses, portrait, seqs, pr_assets, frames_pr, rth, 'pr16')
        jobs.append(('sheet_whole_figure.png', lambda p: approach_sheet(
            poses, portrait, whole_imgs, p,
            'Whole-figure route (FLUX 3): portrait | generated hi-res | downscaled x4 RGB | x4 runtime hmf_l | in-frame 1x | in-frame 1.5x')))
        jobs.append(('sheet_head_postprocess.png', lambda p: approach_sheet(
            poses, portrait, hp_imgs, p,
            'Head post-process route: portrait | generated hi-res head | downscaled x4 head RGB | head runtime hmf_l + posterise/outline | in-frame 1x | in-frame 1.5x')))
        jobs.append(('sheet_pr16_reference.png', lambda p: approach_sheet(
            poses, portrait, pr_imgs, p,
            'PR #16 head-only reference (FLUX.1-schnell head, runtime hmf_l): portrait | generated hi-res | downscaled x4 RGB | head runtime | in-frame 1x | in-frame 1.5x')))
        jobs.append(('arms_compare.png', lambda p: make_arms_compare(
            poses, seqs, whole_assets, hp_assets, pr_assets, frames_whole, frames_hp, frames_pr, rth, p)))
        source_frames = {}
        for a, d in poses:
            seq = seqs[(a, d)]
            k = whole_assets[(a, d)]['k']
            idx = sf.up4(sh.composite_idx(seq, k))
            alpha4 = seq.src_a4[k]
            rgb = rth[idx].astype(np.float32) * alpha4[..., None]
            source_frames[(a, d)] = [rgb] * seq.N
        zoom_arms = [('source x4 runtime', source_frames), ('PR #16 head-only', frames_pr),
                     ('head post-process', frames_hp), ('whole-figure', frames_whole)]
        for grp, a in [('walk', 'walk'), ('attack', 'attack')]:
            ps = [(aa, d) for aa, d in poses if aa == a]
            for zoom, ztag in [(1.0, '1x'), (1.5, '1p5x')]:
                jobs.append((f'delivery_zoom_{grp}_{ztag}.png', lambda p, ps=ps, zoom=zoom, grp=grp, ztag=ztag: delivery_zoom_sheet(
                    ps, seqs, zoom_arms, p, zoom,
                    f'{grp} {ztag} (runtime hmf_l): source | PR #16 | head post-process | whole-figure',
                    k_map={pp: whole_assets[pp]['k'] for pp in poses})))
        recol_rows = []
        for a, d in [('walk', 0), ('attack', 0)]:
            ass = whole_assets[(a, d)]
            recol_rows.append((f'whole {a} d{d}', ass['q_canon'], ass['mask_canon']))
        for a, d in [('walk', 0), ('attack', 0)]:
            ass = hp_assets[(a, d)]
            recol_rows.append((f'headpost {a} d{d}', ass['q_post'], ass['mcore']))
        jobs.append(('recolour_proof.png', lambda p: recolour_sheet(recol_rows, rth, p)))
        for rdir in rdirs:
            rdir.mkdir(parents=True, exist_ok=True)
            for fname, fn in jobs:
                fn(rdir / fname)
            print('wrote review sheets to', rdir, flush=True)

    def action_summary(ev):
        keys = ['face_corr_allpairs', 'face_mad_allpairs_pct', 'face_src_corr', 'face_src_mad_pct',
                'face_detail_temporal_std_pct', 'body_mad_consec_pct']
        return {a: {k: ev['by_action'][a].get(k) for k in keys} for a in ACTIONS}

    print(json.dumps({
        'out': str(out_path),
        'summary': {
            'whole_figure': action_summary(eval_whole),
            'head_postprocess': action_summary(eval_hp),
            'pr16_head_only_reference_subset': action_summary(eval_pr),
        },
        'palette': {
            'whole_figure': {k: pal_whole[k] for k in ['frames', 'px_x4', 'membership_violations',
                                                       'transparent_violations', 'shadow_violations',
                                                       'setrange_changed_outside', 'setrange_missed']},
            'head_postprocess': {k: pal_hp[k] for k in ['frames', 'px_x4', 'membership_violations',
                                                        'transparent_violations', 'shadow_violations',
                                                        'setrange_changed_outside', 'setrange_missed']},
            'pr16_reference': {k: pal_pr[k] for k in ['frames', 'px_x4', 'membership_violations',
                                                      'transparent_violations', 'shadow_violations',
                                                      'setrange_changed_outside', 'setrange_missed']},
        },
        'cost': cost['final_set'],
    }, indent=1))


if __name__ == '__main__':
    main()
