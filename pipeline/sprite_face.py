"""Face consistency across animation frames for upscaled sprite masters (sprite pilot follow-up).

Measures the owner observation on the human fighter with axe (walk 10 f, attack_slash
14 f, all 9 BAM directions): after upscaling, the head/face changes from frame to frame
far more than the source face does, and the video (sequence) arm is worse than
frame-by-frame on the face even though it smooths the body.

Inputs are scratch (game-derived images never enter git):
  ROOT/samples/human_fighter_axe/        s28a 1x frames: per-layer PNG + .idx + manifest
  ROOT/seqvsframe/frames/meta.json       s28b union canvases, origins, frame counts
  ROOT/seqvsframe/frames/human_fighter_axe/<action>/dir<d>/
                                         source 1x RGBA composites + shadow masks
  ROOT/seqvsframe/masters/human_fighter_axe/<action>/dir<d>/{frame,sequence}/frame_NNN.png
                                         x4 RGBA masters (s28b arms)
  ROOT/face/recipe_variants/<variant>/masters/<action>/dir<d>/frame_NNN.png
                                         optional SeedVR2 recipe variants (seed/steps/model)

Head mask (1x, on the union canvas):
  Hair palette indices 76..87 occur only on the head (top hair + beard) and therefore
  fix the head bounding box in every frame/direction; a raised hand (attack swings)
  cannot pull it away. Inside the hair bbox + 1 px, the head core is hair (76..87),
  skin (40..51) and the fixed face ramp (indices >= 88; the 12-level yellow face
  224..231 lives here); body materials (cloth/leather/armor/metal, indices 4..75) are
  excluded, opaque pixels only. The face is *not* mostly skin indices -- a skin+hair
  mask would measure the hair only. A 1 px dilation of the core is the head region.

Face alignment / window:
  Each frame is aligned by its source head-core centroid at x4 precision (quarter
  1x px) into an 80 x 80 x4 (20 x 20 1x) crop; evaluation uses the head-region mask
  intersected with opaque source pixels, over-black RGB. All arms share the same
  source geometry/crop boxes, so the same crop mask is applied to source, frame and
  sequence masters.

Metrics (per direction; aggregated as action and pooled means):
  face_mad_allpairs_pct / face_corr_allpairs  all-frame-pair aligned head MAD (% full
      8-bit range) and luma Pearson correlation (identity spread across the cycle).
  face_bigdiff32_allpairs_pct  % of head pixels whose max-channel diff between two
      frames exceeds 32/255 (fraction of the face that "changes").
  face_corr_consec / face_mad_consec_pct  consecutive frames incl. loop wrap.
  face_canon_corr  correlation of each frame's face with the canonical frame (the
      frame with the most non-hair face pixels -- cleanest face read).
  face_canon_delta_mad_ratio  MAD(arm_t - arm_canon) / MAD(src_t - src_canon); > 1
      means the arm changes the face more than the source animation actually did.
  face_canon_delta_corr  correlation between the arm's frame-to-canonical change and
      the source's frame-to-canonical change; low = invented face changes.
  face_src_corr / face_src_mad_pct  per-frame fidelity of the face to the source
      nearest-x4 face (does the face still look like the original?).
  face_detail_temporal_std_pct  temporal std of x4 high-pass luma (sigma 2 x4 px)
      over the cycle -- invented micro-detail flicker.
  body_mad_consec_pct / body_corr_consec  anchor-aligned body region (opaque,
      non-shadow, head excluded) consecutive-frame control metric.

Mitigations measured on the sequence arm (frame arm too where meaningful):
  canonical face (hard paste / 65 % blend), head treated separately (plain nearest-x4
  and lanczos-x4 source head composited onto the body master), temporal filters
  (head-aligned median / cyclic Gaussian sigma 1 & 2 / detail-stabilised median),
  sequence+frame ensemble average, and SeedVR2 recipe variants (seed, steps, 3B model).

Text/code only in git; optional review contact strips go to --review-dir.
"""
from __future__ import annotations

import argparse
import json
import math
import warnings
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

CW = CH = 80  # aligned face window at x4 (20 x 20 1x px)


def load_idx(p, w, h):
    return np.frombuffer(Path(p).read_bytes(), dtype=np.uint8).reshape(h, w)


def over_black(rgba):
    rgb = rgba[..., :3].astype(np.float32)
    a = (rgba[..., 3] > 127).astype(np.float32)[..., None]
    return rgb * a


def luma(rgb):
    return rgb[..., 0] * 0.299 + rgb[..., 1] * 0.587 + rgb[..., 2] * 0.114


def up4(a):
    return np.repeat(np.repeat(a, 4, 0), 4, 1)


def crop_pad(arr, y0, x0, ch=CH, cw=CW):
    h, w = arr.shape[:2]
    out = np.zeros((ch, cw) + arr.shape[2:], arr.dtype)
    ya, yb = max(0, y0), min(h, y0 + ch)
    xa, xb = max(0, x0), min(w, x0 + cw)
    if yb > ya and xb > xa:
        out[ya - y0:yb - y0, xa - x0:xb - x0] = arr[ya:yb, xa:xb]
    return out


def paste_pad(dst, patch, y0, x0):
    h, w = dst.shape[:2]
    ph, pw = patch.shape[:2]
    ya, yb = max(0, y0), min(h, y0 + ph)
    xa, xb = max(0, x0), min(w, x0 + pw)
    if yb > ya and xb > xa:
        dst[ya:yb, xa:xb] = patch[ya - y0:yb - y0, xa - x0:xb - x0]


def head_from_idx(idx):
    """Return (core, region, info): head core / 1px-dilated head region (1x bool), stats."""
    from scipy.ndimage import binary_dilation
    skin = (idx >= 40) & (idx <= 51)
    hair = (idx >= 76) & (idx <= 87)
    fixed = idx >= 88
    ys, xs = np.where(hair)
    if len(ys) == 0:
        return None, None, {}
    H, W = idx.shape
    x0 = max(0, int(xs.min()) - 1); x1 = min(W - 1, int(xs.max()) + 1)
    y0 = max(0, int(ys.min()) - 1); y1 = min(H - 1, int(ys.max()) + 1)
    core = np.zeros_like(hair)
    core[y0:y1 + 1, x0:x1 + 1] = (skin | hair | fixed)[y0:y1 + 1, x0:x1 + 1]
    core &= idx > 0
    region = binary_dilation(core, structure=np.ones((3, 3)), iterations=1) & (idx > 0)
    cy, cx = np.where(core)
    return core, region, {
        'head_px': int(core.sum()),
        'hair_px': int(hair.sum()),
        'face_px': int(core.sum() - hair.sum()),
        'skin_px': int(skin.sum()),
        'centroid': [float(cx.mean()), float(cy.mean())],
        'bbox': [int(cx.min()), int(cy.min()), int(cx.max()), int(cy.max())],
    }


class Seq:
    def __init__(self, action, d, root, samples, meta):
        self.action = action; self.d = d
        self.key = f'human_fighter_axe/{action}/dir{d}'
        self.meta = meta
        self.root = Path(root); self.samples = Path(samples)
        self.seqdir = self.root / 'seqvsframe'
        self.manifest = json.loads((self.samples / 'manifest.json').read_text())
        info = meta['sequences'][self.key]
        self.W, self.H = info['canvas']
        self.N = info['frame_count']
        self.heads, self.regions, self.infos = [], [], []
        self.src_rgb, self.src_o4, self.src_a4, self.src_head4 = [], [], [], []
        self.shadow = []
        anim_name = {'walk': 'walk', 'attack': 'attack_slash'}[action]
        anim = [x for x in self.manifest['animations'] if x['name'] == anim_name][0]
        body = [L for L in anim['layers'] if L['role'] == 'body'][0]
        cyc = [c for c in body['cycles'] if c['cycle'] == d][0]
        ox, oy = info['origin']
        for k in range(self.N):
            fr = cyc['frames'][k]
            idx = np.zeros((self.H, self.W), np.uint8)
            bx = ox - fr['center_x']; by = oy - fr['center_y']
            idx[by:by + fr['height'], bx:bx + fr['width']] = load_idx(
                self.samples / fr['idx'], fr['width'], fr['height'])
            core, region, hinfo = head_from_idx(idx)
            self.heads.append(core); self.regions.append(region); self.infos.append(hinfo)
            fdir = self.seqdir / 'frames' / 'human_fighter_axe' / action / f'dir{d}'
            rgba = np.asarray(Image.open(fdir / f'frame_{k:02d}.png').convert('RGBA'))
            self.src_rgb.append(over_black(rgba))
            self.src_o4.append(up4(over_black(rgba)))
            a4 = up4(rgba[..., 3] > 127)
            self.src_a4.append(a4)
            self.src_head4.append(up4(region) & a4)
            sp = fdir / f'shadow_{k:02d}.png'
            self.shadow.append(np.asarray(Image.open(sp).convert('L')) > 127)
        self.reg4 = [up4(r) & self.src_a4[k] for k, r in enumerate(self.regions)]
        self.crop_box = []
        for k in range(self.N):
            cx, cy = self.infos[k]['centroid']
            sx = int(round(4 * cx + 1.5 - CW / 2))
            sy = int(round(4 * cy + 1.5 - CH / 2))
            self.crop_box.append((sy, sx))
        self.masters = {}
        for mode in ['frame', 'sequence']:
            mdir = self.seqdir / 'masters' / 'human_fighter_axe' / action / f'dir{d}' / mode
            self.masters[mode] = [
                np.asarray(Image.open(mdir / f'frame_{k:03d}.png').convert('RGBA'))
                for k in range(self.N)]

    def canonical_index(self):
        scores = [(self.infos[k]['face_px'], self.infos[k]['head_px'], -k) for k in range(self.N)]
        return max(range(self.N), key=lambda k: scores[k])

    def aligned_crop(self, rgb4, k):
        sy, sx = self.crop_box[k]
        return crop_pad(rgb4, sy, sx)

    def face_stack(self, rgb4_list):
        crops = np.stack([self.aligned_crop(rgb4_list[k], k) for k in range(self.N)])
        masks = np.stack([crop_pad(self.src_head4[k], *self.crop_box[k]) for k in range(self.N)])
        return crops, masks

    def source_face_stack(self):
        return self.face_stack(self.src_o4)


def _corr(a, b, m):
    if m.sum() < 4:
        return None
    x = a[m].astype(np.float32); y = b[m].astype(np.float32)
    if x.std() < 1e-4 or y.std() < 1e-4:
        return 0.0
    return float(np.corrcoef(x, y)[0, 1])


def face_metrics(seq, crops, masks, src_crops=None, src_masks=None):
    """Face consistency / fidelity metrics over head-aligned x4 crops (T,CH,CW,3)."""
    from scipy.ndimage import gaussian_filter
    from skimage.metrics import structural_similarity as sk_ssim
    T = crops.shape[0]
    lum = luma(crops)
    mad_consec, corr_consec, big_consec = [], [], []
    for t in range(T):
        u = (t + 1) % T
        m = masks[t] & masks[u]
        if m.sum() < 4:
            continue
        d = np.abs(crops[t] - crops[u])
        mad_consec.append(float(d[m].mean()) / 255.0 * 100.0)
        corr_consec.append(_corr(lum[t], lum[u], m))
        big_consec.append(float((d.max(-1)[m] > 32).mean() * 100.0))
    all_mad, all_corr, all_big, all_ssim = [], [], [], []
    for t in range(T):
        for u in range(t + 1, T):
            m = masks[t] & masks[u]
            if m.sum() < 4:
                continue
            d = np.abs(crops[t] - crops[u])
            all_mad.append(float(d[m].mean()) / 255.0 * 100.0)
            all_corr.append(_corr(lum[t], lum[u], m))
            all_big.append(float((d.max(-1)[m] > 32).mean() * 100.0))
            all_ssim.append(float(sk_ssim(lum[t], lum[u], data_range=255.0, win_size=7,
                                          gaussian_weights=True, sigma=1.5)))
    with warnings.catch_warnings():
        warnings.simplefilter('ignore', RuntimeWarning)
        ref = np.nanmedian(np.where(masks[..., None], crops, np.nan), axis=0)
    ref_valid = np.isfinite(ref).all(-1)
    ref_corr, ref_mad = [], []
    for t in range(T):
        m = masks[t] & ref_valid
        if m.sum() < 4:
            continue
        dc = np.abs(crops[t] - np.nan_to_num(ref))
        ref_mad.append(float(dc[m].mean()) / 255.0 * 100.0)
        ref_corr.append(_corr(lum[t], luma(np.nan_to_num(ref)), m))
    out = {
        'n_frames': T,
        'canon_frame': int(seq.canonical_index()),
        'head_area_1x_mean': round(float(np.mean([int(m.sum()) for m in masks]) / 16.0), 1),
        'face_mad_consec_pct': round(float(np.mean(mad_consec)), 4),
        'face_corr_consec': round(float(np.nanmean(corr_consec)), 4),
        'face_bigdiff32_consec_pct': round(float(np.mean(big_consec)), 3),
        'face_mad_allpairs_pct': round(float(np.mean(all_mad)), 4),
        'face_corr_allpairs': round(float(np.nanmean(all_corr)), 4),
        'face_corr_allpairs_min': round(float(np.nanmin(all_corr)), 4),
        'face_bigdiff32_allpairs_pct': round(float(np.mean(all_big)), 3),
        'face_pairs_corr_lt_0_3_pct': round(float(np.mean([1.0 if c < 0.3 else 0.0 for c in all_corr]) * 100.0), 2),
        'face_ssim_allpairs': round(float(np.mean(all_ssim)), 4) if all_ssim else None,
        'face_ref_corr': round(float(np.nanmean(ref_corr)), 4),
        'face_ref_mad_pct': round(float(np.nanmean(ref_mad)), 4),
    }
    common = np.ones_like(masks[0])
    for m in masks:
        common &= m
    if common.sum() < 4:
        common = masks.sum(0) >= max(2, T // 2)
    hp = lum - gaussian_filter(lum, sigma=(0, 2.0, 2.0))
    out['face_detail_temporal_std_pct'] = round(float(hp[:, common].std(axis=0).mean()) / 255.0 * 100.0, 3)
    out['face_luma_temporal_std_pct'] = round(float(lum[:, common].std(axis=0).mean()) / 255.0 * 100.0, 3)
    if src_crops is not None:
        sc, sm = src_crops, src_masks
        canon = seq.canonical_index()
        canon_corr, src_canon_corr, delta_ratio, delta_corr = [], [], [], []
        for t in range(T):
            if t == canon:
                continue
            m = masks[t] & masks[canon]
            if m.sum() < 4:
                continue
            canon_corr.append(_corr(lum[t], lum[canon], m))
            src_canon_corr.append(_corr(luma(sc[t]), luma(sc[canon]), m))
            da = lum[t] - lum[canon]
            ds = luma(sc[t]) - luma(sc[canon])
            delta_ratio.append(float(np.abs(da[m]).mean()) / max(float(np.abs(ds[m]).mean()), 1e-6))
            if da[m].std() > 1e-4 and ds[m].std() > 1e-4:
                delta_corr.append(float(np.corrcoef(da[m], ds[m])[0, 1]))
            else:
                delta_corr.append(0.0)
        out['face_canon_corr'] = round(float(np.nanmean(canon_corr)), 4)
        out['face_canon_corr_min'] = round(float(np.nanmin(canon_corr)), 4)
        out['face_src_canon_corr'] = round(float(np.nanmean(src_canon_corr)), 4)
        out['face_canon_delta_mad_ratio'] = round(float(np.mean(delta_ratio)), 3)
        out['face_canon_delta_corr'] = round(float(np.nanmean(delta_corr)), 4)
        fid_corr, fid_mad, fid_big = [], [], []
        for t in range(T):
            m = masks[t] & sm[t]
            if m.sum() < 4:
                continue
            d = np.abs(crops[t] - sc[t])
            fid_mad.append(float(d[m].mean()) / 255.0 * 100.0)
            fid_corr.append(_corr(lum[t], luma(sc[t]), m))
            fid_big.append(float((d.max(-1)[m] > 32).mean() * 100.0))
        out['face_src_corr'] = round(float(np.nanmean(fid_corr)), 4)
        out['face_src_mad_pct'] = round(float(np.mean(fid_mad)), 4)
        out['face_src_bigdiff32_pct'] = round(float(np.mean(fid_big)), 3)
        slum = luma(sc)
        shp = slum - gaussian_filter(slum, sigma=(0, 2.0, 2.0))
        src_common = np.ones_like(sm[0])
        for m in sm:
            src_common &= m
        if src_common.sum() < 4:
            src_common = sm.sum(0) >= max(2, T // 2)
        src_detail = float(shp[:, src_common].std(axis=0).mean()) / 255.0 * 100.0
        out['face_detail_std_ratio_vs_source'] = round(
            out['face_detail_temporal_std_pct'] / max(src_detail, 1e-6), 3)
    return out


def body_metrics(seq, rgb4_list):
    from scipy.ndimage import binary_dilation
    T = seq.N
    lums = [luma(r) for r in rgb4_list]
    masks = []
    for k in range(T):
        a = seq.src_a4[k]
        sh = up4(seq.shadow[k]) & a
        hreg = up4(binary_dilation(seq.regions[k], iterations=1)) & a
        masks.append(a & ~sh & ~hreg)
    mads, corrs = [], []
    for t in range(T):
        u = (t + 1) % T
        m = masks[t] & masks[u]
        if m.sum() < 8:
            continue
        d = np.abs(rgb4_list[t] - rgb4_list[u])
        mads.append(float(d[m].mean()) / 255.0 * 100.0)
        corrs.append(_corr(lums[t], lums[u], m))
    return {
        'body_mad_consec_pct': round(float(np.mean(mads)), 4),
        'body_corr_consec': round(float(np.nanmean(corrs)), 4),
    }


# ---------------------------------------------------------------- mitigations

def _pad_full(arr_crop, sy, sx, H4, W4, ch=3):
    if ch == 1:
        out = np.zeros((H4, W4), np.float32)
        paste_pad(out, arr_crop, sy, sx)
        return out[..., None]
    out = np.zeros((H4, W4, ch), np.float32)
    paste_pad(out, arr_crop, sy, sx)
    return out


def apply_canonical(seq, base_rgb4, canonical_rgb4, blend=1.0):
    """Align the canonical face (cleanest frame) to each frame's head and paste/blend."""
    canon = seq.canonical_index()
    syc, sxc = seq.crop_box[canon]
    ccrop = crop_pad(canonical_rgb4[canon], syc, sxc)
    cmask = crop_pad(seq.src_head4[canon], syc, sxc)
    out = []
    for t in range(seq.N):
        base = base_rgb4[t].copy()
        sy, sx = seq.crop_box[t]
        patch = _pad_full(ccrop, sy, sx, base.shape[0], base.shape[1])
        mfull = _pad_full(cmask.astype(np.float32), sy, sx, base.shape[0], base.shape[1], ch=1)[..., 0] > 0.5
        m = mfull & seq.src_a4[t]
        if blend >= 1.0:
            base[m] = patch[m]
        else:
            base[m] = blend * patch[m] + (1.0 - blend) * base[m]
        out.append(base)
    return out


def apply_head_source(seq, base_rgb4, variant='nearest'):
    """Composite a plain source head (nearest-x4 or lanczos-x4) onto the body master."""
    out = []
    for t in range(seq.N):
        b = base_rgb4[t].copy()
        if variant == 'nearest':
            src = seq.src_o4[t]
        else:
            im = Image.fromarray(np.clip(seq.src_rgb[t], 0, 255).astype(np.uint8), 'RGB')
            src = np.asarray(im.resize((im.width * 4, im.height * 4), Image.LANCZOS), np.float32)
        m = seq.reg4[t]
        b[m] = src[m]
        out.append(b)
    return out


def apply_temporal(seq, base_rgb4, kind='median', sigma=1.0):
    """Head-aligned temporal filter over the cycle (median, cyclic Gaussian, detail median)."""
    from scipy.ndimage import gaussian_filter
    cs, ms = seq.face_stack(base_rgb4)
    T = seq.N
    masks = ms.astype(bool)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore', RuntimeWarning)
        if kind == 'median':
            common = np.nan_to_num(np.nanmedian(np.where(masks[..., None], cs, np.nan), axis=0))
            filt = np.repeat(common[None], T, axis=0)
        elif kind == 'gauss':
            filt = np.zeros_like(cs)
            for t in range(T):
                acc = np.zeros_like(cs[0]); wsum = np.zeros(masks[0].shape, np.float32)
                for k in range(T):
                    dd = abs(t - k); dd = min(dd, T - dd)
                    w = float(math.exp(-(dd ** 2) / (2.0 * sigma ** 2)))
                    ww = w * masks[k]
                    acc += ww[..., None] * cs[k]
                    wsum += ww
                good = wsum > 1e-8
                filt[t][good] = acc[good] / wsum[good][:, None]
        elif kind == 'detail_median':
            lows = np.stack([gaussian_filter(cs[k], sigma=(2.0, 2.0, 0)) for k in range(T)])
            highs = cs - lows
            hmed = np.nan_to_num(np.nanmedian(np.where(masks[..., None], highs, np.nan), axis=0))
            filt = lows + hmed[None]
        else:
            raise ValueError(kind)
    out = []
    for t in range(T):
        b = base_rgb4[t].copy()
        sy, sx = seq.crop_box[t]
        patch = _pad_full(filt[t], sy, sx, b.shape[0], b.shape[1])
        m = seq.reg4[t]
        b[m] = patch[m]
        out.append(b)
    return out


def apply_ensemble(seq, seq_rgb4, frame_rgb4):
    out = []
    for t in range(seq.N):
        b = seq_rgb4[t].copy()
        m = seq.reg4[t]
        b[m] = 0.5 * (seq_rgb4[t][m] + frame_rgb4[t][m])
        out.append(b)
    return out


# ---------------------------------------------------------------- review sheets

def _font(size=12):
    try:
        return ImageFont.load_default(size=size)
    except Exception:
        return ImageFont.load_default()


def contact_sheet(seqs, rows, out_path, cell=72, scale=1):
    """rows: list of (label, fn(seq) -> rgb4 list). One block per sequence."""
    font = _font(12)
    label_w = 128
    pad = 2
    col_cell = cell * scale + pad
    maxn = max(s.N for s in seqs)
    blocks = []
    for seq in seqs:
        r_strips = []
        for label, fn in rows:
            rgb4 = fn(seq)
            crops, _ = seq.face_stack(rgb4)
            cells = []
            off = (CH - cell) // 2
            for k in range(maxn):
                if k < seq.N:
                    c = crops[k][off:off + cell, off:off + cell]
                    cells.append(Image.fromarray(np.clip(c, 0, 255).astype(np.uint8)).resize(
                        (cell * scale, cell * scale), Image.NEAREST))
                else:
                    cells.append(Image.new('RGB', (cell * scale, cell * scale), (20, 20, 20)))
            r_strips.append((label, cells))
        blocks.append((seq, r_strips))
    W = label_w + maxn * col_cell
    head_h = 18
    row_h = cell * scale + pad
    H = sum(head_h + len(rows) * row_h for _ in blocks)
    img = Image.new('RGB', (W, H), (24, 24, 24))
    dr = ImageDraw.Draw(img)
    y = 0
    for seq, r_strips in blocks:
        title = f"{seq.action} dir{seq.d}  ({seq.N} frames)"
        dr.text((4, y + 3), title, fill=(255, 255, 255), font=font)
        y += head_h
        for label, cells in r_strips:
            dr.text((4, y + 4), label[:18], fill=(220, 220, 220), font=font)
            for k, im in enumerate(cells):
                img.paste(im, (label_w + k * col_cell, y))
            y += row_h
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, optimize=True)
    return out_path


def arg_mean(values):
    vals = [v for v in values if v is not None and not (isinstance(v, float) and math.isnan(v))]
    return round(float(np.mean(vals)), 4) if vals else None


def aggregate(by_seq):
    actions = {'walk': [], 'attack': []}
    for key, m in by_seq.items():
        a = key.split('/')[1]
        actions[a].append(m)
    out = {}
    for name, items in list(actions.items()) + [('all', actions['walk'] + actions['attack'])]:
        keys = [k for k in items[0] if k not in ('canon_frame', 'n_frames') and
                isinstance(items[0][k], (int, float))]
        out[name] = {k: arg_mean([it[k] for it in items]) for k in keys}
    return out


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--root', default=str(Path.home() / 'hd-exp' / 'sprite-pilot'))
    ap.add_argument('--out', default=str(Path.home() / 'hd-exp' / 'sprite-pilot' / 'face-metrics.json'))
    ap.add_argument('--review-dir', default=str(Path.home() / 'hd-exp' / 'sprite-pilot' / 'face' / 'sheets'))
    ap.add_argument('--recipe-dir', default=None,
                    help='optional dir of SeedVR2 recipe-variant masters (default ROOT/face/recipe_variants)')
    ap.add_argument('--no-review', action='store_true')
    args = ap.parse_args()
    root = Path(args.root)
    samples = root / 'samples' / 'human_fighter_axe'
    meta = json.loads((root / 'seqvsframe' / 'frames' / 'meta.json').read_text())
    recipe_dir = Path(args.recipe_dir) if args.recipe_dir else root / 'face' / 'recipe_variants'

    seqs = {}
    for action, nd in [('walk', 10), ('attack', 14)]:
        for d in range(9):
            seqs[f'human_fighter_axe/{action}/dir{d}'] = Seq(action, d, root, samples, meta)

    # ---- baseline
    baseline = {'source': {}, 'frame': {}, 'sequence': {}}
    seq_data = {}
    for key, seq in seqs.items():
        src_crops, src_masks = seq.source_face_stack()
        frames = {m: [over_black(a) for a in seq.masters[m]] for m in ['frame', 'sequence']}
        seq_data[key] = {'src_crops': src_crops, 'src_masks': src_masks, 'frames': frames}
        baseline['source'][key] = face_metrics(seq, src_crops, src_masks, src_crops, src_masks)
        baseline['source'][key].update(body_metrics(seq, seq.src_o4))
        for mode in ['frame', 'sequence']:
            mc, mm = seq.face_stack(frames[mode])
            v = face_metrics(seq, mc, mm, src_crops, src_masks)
            v.update(body_metrics(seq, frames[mode]))
            baseline[mode][key] = v
    out = {'meta': {
        'creature': 'human_fighter_axe', 'actions': {'walk': 10, 'attack_slash': 14}, 'dirs': 9,
        'crop_window_x4': [CH, CW], 'aligned_by': 'source head-core centroid at x4 (quarter 1x px)',
        'head_mask': 'hair 76-87 bbox +1px, core = hair|skin 40-51|fixed >=88, opaque; region = 1px dilation',
        'canonical_frame': 'max non-hair face pixels in head, tie head area, tie earliest',
        'source_fidelity': 'per-frame face vs source nearest-x4 face after same head-centroid alignment',
    }, 'baseline': {}}
    for mode in baseline:
        out['baseline'][mode] = {'by_sequence': baseline[mode], 'by_action': aggregate(baseline[mode])}

    # ---- mitigations
    mitig = {}

    def add(name, base, keys, fn, note):
        by_seq = {}
        for key in keys:
            seq = seqs[key]; sd = seq_data[key]
            rgb = fn(seq, sd)
            mc, mm = seq.face_stack(rgb)
            by_seq[key] = face_metrics(seq, mc, mm, sd['src_crops'], sd['src_masks'])
        for k in by_seq:
            by_seq[k]['canon_frame'] = int(seqs[k].canonical_index())
        mitig[name] = {'base': base, 'note': note, 'by_sequence': by_seq, 'by_action': aggregate(by_seq)}

    all_keys = list(seqs.keys())
    add('seq_canonical_replace', 'sequence', all_keys,
        lambda s, d: apply_canonical(s, d['frames']['sequence'], d['frames']['frame'], 1.0),
        'canonical face (cleanest frame, frame-by-frame x4 upscale) hard-pasted per frame on sequence body')
    add('seq_canonical_blend65', 'sequence', all_keys,
        lambda s, d: apply_canonical(s, d['frames']['sequence'], d['frames']['frame'], 0.65),
        'same canonical face blended at 65 % over the sequence face')
    add('frame_canonical_replace', 'frame', all_keys,
        lambda s, d: apply_canonical(s, d['frames']['frame'], d['frames']['frame'], 1.0),
        'canonical face hard-pasted per frame on frame-by-frame body (self canonical)')
    add('seq_head_nearest', 'sequence', all_keys,
        lambda s, d: apply_head_source(s, d['frames']['sequence'], 'nearest'),
        'head region replaced by plain nearest-x4 source pixels (no invented features)')
    add('frame_head_nearest', 'frame', all_keys,
        lambda s, d: apply_head_source(s, d['frames']['frame'], 'nearest'),
        'head region replaced by plain nearest-x4 source pixels (frame body)')
    add('seq_head_lanczos', 'sequence', all_keys,
        lambda s, d: apply_head_source(s, d['frames']['sequence'], 'lanczos'),
        'head region replaced by lanczos-x4 source pixels (smooth, deterministic, no invented features)')
    add('frame_head_lanczos', 'frame', all_keys,
        lambda s, d: apply_head_source(s, d['frames']['frame'], 'lanczos'),
        'head region replaced by lanczos-x4 source pixels (frame body)')
    add('seq_temporal_median', 'sequence', all_keys,
        lambda s, d: apply_temporal(s, d['frames']['sequence'], 'median'),
        'head-aligned temporal median across all frames, pasted back per frame')
    add('seq_temporal_gauss_sigma1', 'sequence', all_keys,
        lambda s, d: apply_temporal(s, d['frames']['sequence'], 'gauss', 1.0),
        'head-aligned cyclic temporal Gaussian sigma=1.0 frame')
    add('seq_temporal_gauss_sigma2', 'sequence', all_keys,
        lambda s, d: apply_temporal(s, d['frames']['sequence'], 'gauss', 2.0),
        'head-aligned cyclic temporal Gaussian sigma=2.0 frames')
    add('seq_temporal_detail_median', 'sequence', all_keys,
        lambda s, d: apply_temporal(s, d['frames']['sequence'], 'detail_median'),
        'per-frame low-pass kept; x4 high-pass detail replaced by its head-aligned temporal median')
    add('frame_temporal_median', 'frame', all_keys,
        lambda s, d: apply_temporal(s, d['frames']['frame'], 'median'),
        'head-aligned temporal median on frame-by-frame masters')
    add('seq_ensemble_seq_frame', 'sequence', all_keys,
        lambda s, d: apply_ensemble(s, d['frames']['sequence'], d['frames']['frame']),
        'head region = 50/50 average of independent sequence and frame-by-frame x4 outputs')

    # recipe variants (seed / steps / 3b model) if present
    for vname, note in [
        ('seed42', 'SeedVR2 7B sequence, seed 42 (default 959948902156062)'),
        ('steps2', 'SeedVR2 7B sequence, 2 sampler steps (default 1)'),
        ('model3b', 'SeedVR2 3B INT8 sequence, same recipe/seed'),
    ]:
        vroot = recipe_dir / vname / 'masters'
        if not vroot.exists():
            continue
        present = []
        for key in all_keys:
            seq = seqs[key]
            p = vroot / seq.action / f'dir{seq.d}'
            if all((p / f'frame_{k:03d}.png').exists() for k in range(seq.N)):
                present.append(key)
        if len(present) != len(all_keys):
            continue

        def load_variant(seq, sd, vroot=vroot):
            p = vroot / seq.action / f'dir{seq.d}'
            return [over_black(np.asarray(Image.open(p / f'frame_{k:03d}.png').convert('RGBA')))
                    for k in range(seq.N)]
        add(f'seq_recipe_{vname}', 'sequence', all_keys, load_variant, note)

    out['mitigations'] = mitig

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=1))

    # ---- review contact sheets
    if not args.no_review:
        rdir = Path(args.review_dir)
        rdir.mkdir(parents=True, exist_ok=True)
        sel = [seqs['human_fighter_axe/walk/dir0'], seqs['human_fighter_axe/walk/dir4'],
               seqs['human_fighter_axe/attack/dir0'], seqs['human_fighter_axe/attack/dir4']]
        rows = [
            ('source x4', lambda s: s.src_o4),
            ('frame x4', lambda s: seq_data[s.key]['frames']['frame']),
            ('sequence x4', lambda s: seq_data[s.key]['frames']['sequence']),
        ]
        contact_sheet(sel, rows, rdir / 'face_contact_baseline.png')
        sel2 = [seqs['human_fighter_axe/walk/dir0'], seqs['human_fighter_axe/attack/dir0']]
        rows2 = [
            ('source x4', lambda s: s.src_o4),
            ('sequence x4', lambda s: seq_data[s.key]['frames']['sequence']),
            ('canonical', lambda s: apply_canonical(s, seq_data[s.key]['frames']['sequence'], seq_data[s.key]['frames']['frame'], 1.0)),
            ('canon blend65', lambda s: apply_canonical(s, seq_data[s.key]['frames']['sequence'], seq_data[s.key]['frames']['frame'], 0.65)),
            ('head nearest', lambda s: apply_head_source(s, seq_data[s.key]['frames']['sequence'], 'nearest')),
            ('head lanczos', lambda s: apply_head_source(s, seq_data[s.key]['frames']['sequence'], 'lanczos')),
            ('temporal median', lambda s: apply_temporal(s, seq_data[s.key]['frames']['sequence'], 'median')),
            ('temporal gauss2', lambda s: apply_temporal(s, seq_data[s.key]['frames']['sequence'], 'gauss', 2.0)),
            ('detail median', lambda s: apply_temporal(s, seq_data[s.key]['frames']['sequence'], 'detail_median')),
            ('ensemble', lambda s: apply_ensemble(s, seq_data[s.key]['frames']['sequence'], seq_data[s.key]['frames']['frame'])),
        ]
        contact_sheet(sel2, rows2, rdir / 'face_contact_mitigations.png')

    # concise console summary
    print(json.dumps({'out': str(out_path), 'baseline_action_means': {
        m: {a: {k: out['baseline'][m]['by_action'][a].get(k) for k in
                ['face_corr_allpairs', 'face_mad_allpairs_pct', 'face_canon_delta_corr',
                 'face_canon_delta_mad_ratio', 'face_src_corr', 'face_src_mad_pct',
                 'face_detail_temporal_std_pct', 'body_mad_consec_pct']}
            for a in ['walk', 'attack']} for m in ['source', 'frame', 'sequence']}
    }, indent=1))


if __name__ == '__main__':
    main()
