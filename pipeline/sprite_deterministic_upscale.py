#!/usr/bin/env python3
"""Deterministic / runtime sprite upscaling comparison for the HD pack.

Renders the faithful (non-generative) options on the human_fighter_axe pilot
sample, in the runtime hmf_l palette, with the body + weapon layers composited
at their shared anchor (same compositing as PR #21 / sprite_anim_study.py):

  * source 1x (nearest reference at the same display zoom)
  * nearest x4
  * xBRZ x4 (external GPL-3.0 ~/hd-exp/tools/xbrz_raw/xbrzraw, controls.py)
  * EPX / Scale2x x4 (two passes of the Scale2x rule, implemented here)
  * runtime-style smooth scaling of the 1x source at 1.5x / 2x / 4x:
    bilinear and Catmull-Rom bicubic (what the EE engine does to legacy art)

Outputs contact sheets (display zoom 1x, 1.5x, 2x, 4x) plus a zoomed head/hand
crop under pack/review/sprite-pilot-1/deterministic-upscale/ (derived game
art, review only) and a metrics JSON in scratch. Images never go under
pipeline/; the script is MIT.

Usage:
  ~/hd-exp/venv/bin/python pipeline/sprite_deterministic_upscale.py
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

_HERE = Path(__file__).resolve().parent
_REPO = _HERE.parent if (_HERE.parent / 'pipeline').is_dir() else _HERE
sys.path.insert(0, str(_HERE))
sys.path.insert(0, str(_REPO / 'pipeline'))

import controls  # noqa: E402
import sprite_anim_study as study  # noqa: E402

SAMPLES = study.SAMPLES
BG = (84, 84, 84)
BW = 84  # runtime hmf_l palette values, same as PR #21 sheets

ROWS = [
    # label, manifest action, bam dir, frame index
    ('walk d0 f00', 'walk', 0, 0),
    ('walk d0 f04', 'walk', 0, 4),
    ('walk d0 f08', 'walk', 0, 8),
    ('attack d0 f00', 'attack_slash', 0, 0),
    ('attack d0 f07', 'attack_slash', 0, 7),
    ('walk d4 f04', 'walk', 4, 4),
    ('attack d4 f07', 'attack_slash', 4, 7),
]
ZOOMS = (1.0, 1.5, 2.0, 4.0)
ZOOM_TAG = {1.0: '1x', 1.5: '1p5x', 2.0: '2x', 4.0: '4x'}
METHODS = [
    ('source 1x (nearest xZ)', 'source'),
    ('runtime bilinear', 'bilinear'),
    ('runtime Catmull-Rom', 'catmull'),
    ('nearest x4', 'nearest4'),
    ('xBRZ x4', 'xbrz4'),
    ('EPX (Scale2x) x4', 'epx4'),
]


# ------------------------------------------------------------------ fonts/io

def font(size=12, bold=False):
    cands = ['/System/Library/Fonts/Supplemental/Arial Bold.ttf' if bold else
             '/System/Library/Fonts/Supplemental/Arial.ttf',
             '/System/Library/Fonts/Helvetica.ttc']
    for c in cands:
        if Path(c).exists():
            try:
                return ImageFont.truetype(c, size)
            except OSError:
                pass
    try:
        return ImageFont.load_default(size=size)
    except Exception:
        return ImageFont.load_default()


# ------------------------------------------------------------ frame compositing

def composite_frame_rgba(manifest, action, d, k, rth, pad=2):
    """Body + weapon composited at the shared anchor, in runtime hmf_l, RGBA uint8.

    Transparent index 0 -> (0,0,0,0); index 1 shadow stays opaque black.
    Cropped to the opaque bbox + `pad` transparent px so sheets are compact and
    every upscaler sees a transparent border.
    """
    layers = study.cycles_for(manifest, action, action == 'attack_slash')
    bounds = study.canvas_bounds(layers, d)
    idx, _bm, _wm, _sh, _ox, _oy = study.composite_frame(layers, d, k, bounds)
    m = idx != 0
    rgb = np.zeros(idx.shape + (3,), np.uint8)
    rgb[m] = rth[idx[m]].astype(np.uint8)
    rgba = np.zeros(idx.shape + (4,), np.uint8)
    rgba[..., :3] = rgb
    rgba[..., 3] = np.where(m, 255, 0).astype(np.uint8)
    ys, xs = np.where(m)
    y0 = max(0, ys.min() - pad); y1 = min(idx.shape[0], ys.max() + 1 + pad)
    x0 = max(0, xs.min() - pad); x1 = min(idx.shape[1], xs.max() + 1 + pad)
    return rgba[y0:y1, x0:x1].copy()


def flatten(rgba, bg=BG):
    """Premultiplied-alpha composite onto a solid background -> RGB uint8."""
    a = rgba[..., 3:4].astype(np.float64) / 255.0
    rgb = rgba[..., :3].astype(np.float64) * a + np.array(bg, dtype=np.float64) * (1 - a)
    return np.clip(np.round(rgb), 0, 255).astype(np.uint8)


# ---------------------------------------------------------------- upscalers

def epx_scale2x_pass(rgba):
    """One Scale2x / EPX pass: pure neighbour copying (no new colours)."""
    a = np.ascontiguousarray(rgba)
    p = np.pad(a, ((1, 1), (1, 1), (0, 0)), mode='edge')
    P = a
    A = p[0:-2, 1:-1]  # up
    D = p[2:, 1:-1]    # down
    C = p[1:-1, 0:-2]  # left
    B = p[1:-1, 2:]    # right

    def eq(x, y):
        return np.all(x == y, axis=-1)

    p0 = np.where((eq(C, A) & ~eq(C, D) & ~eq(A, B))[..., None], A, P)  # top-left
    p1 = np.where((eq(A, B) & ~eq(A, C) & ~eq(B, D))[..., None], B, P)  # top-right
    p2 = np.where((eq(C, D) & ~eq(C, A) & ~eq(D, B))[..., None], C, P)  # bottom-left
    p3 = np.where((eq(D, B) & ~eq(D, A) & ~eq(B, C))[..., None], B, P)  # bottom-right
    h, w = a.shape[:2]
    out = np.empty((h * 2, w * 2, 4), np.uint8)
    out[0::2, 0::2] = p0
    out[0::2, 1::2] = p1
    out[1::2, 0::2] = p2
    out[1::2, 1::2] = p3
    return out


def epx_upscale(rgba, factor=4):
    if factor != 4:
        raise ValueError('EPX implementation is two Scale2x passes -> x4 only')
    return epx_scale2x_pass(epx_scale2x_pass(rgba))


def xbrz_upscale(rgba, factor=4):
    clean = np.array(rgba, copy=True)
    clean[clean[..., 3] == 0, :3] = 0
    return controls.xbrz_upscale(clean, factor)


def nearest_upscale(rgba, factor):
    return np.repeat(np.repeat(rgba, factor, axis=0), factor, axis=1)


# ------------------------------------------------------- resampling kernels

def _bilinear_w(t):
    return np.maximum(0.0, 1.0 - np.abs(t))


def _catmull_rom_w(t):
    at = np.abs(t)
    w = np.zeros_like(at)
    m1 = at <= 1
    m2 = (at > 1) & (at < 2)
    w[m1] = 1.5 * at[m1] ** 3 - 2.5 * at[m1] ** 2 + 1.0
    w[m2] = -0.5 * at[m2] ** 3 + 2.5 * at[m2] ** 2 - 4.0 * at[m2] + 2.0
    return w


def _upscale_matrix(n_in, n_out, kernel):
    """Output x input weight matrix for kernel upscaling n_in -> n_out."""
    scale = n_out / n_in
    radius = 1 if kernel is _bilinear_w else 2
    M = np.zeros((n_out, n_in), np.float64)
    for i in range(n_out):
        c = (i + 0.5) / scale - 0.5
        j0 = int(np.floor(c - radius))
        j1 = int(np.ceil(c + radius))
        for j in range(j0, j1 + 1):
            w = float(kernel(np.array([j - c]))[0])
            if w == 0.0:
                continue
            jj = min(max(j, 0), n_in - 1)
            M[i, jj] += w
        s = M[i].sum()
        if s != 0:
            M[i] /= s
    return M


def _area_matrix(n_in, n_out):
    """Output x input area-averaging matrix (BOX) for exact rational minify."""
    f = n_in / n_out
    M = np.zeros((n_out, n_in), np.float64)
    for i in range(n_out):
        lo, hi = i * f, (i + 1) * f
        for j in range(int(np.floor(lo)), min(n_in, int(np.ceil(hi)))):
            ov = min(hi, j + 1) - max(lo, j)
            if ov > 0:
                M[i, j] = ov / f
    return M


def _apply_matrix(rgba, My, Mx):
    """Separable premultiplied-alpha resample."""
    pm = rgba.astype(np.float64)
    alpha = pm[..., 3:4] / 255.0
    pm[..., :3] *= alpha
    tmp = np.einsum('oi,ijc->ojc', My, pm)
    out = np.einsum('pj,ijc->ipc', Mx, tmp)
    a = np.clip(out[..., 3:4], 0, 255)
    rgb = np.where(a > 1e-9, out[..., :3] * 255.0 / np.maximum(a, 1e-9), 0.0)
    res = np.empty(out.shape, np.uint8)
    res[..., :3] = np.clip(np.round(rgb), 0, 255).astype(np.uint8)
    res[..., 3] = np.clip(np.round(a[..., 0]), 0, 255).astype(np.uint8)
    res[res[..., 3] == 0, :3] = 0
    return res


def resample_up(rgba, zoom, kernel):
    """Runtime-style smooth scale of the 1x source to `zoom` (>=1)."""
    h, w = rgba.shape[:2]
    oh, ow = int(round(h * zoom)), int(round(w * zoom))
    if oh == h and ow == w:
        return rgba.copy()
    return _apply_matrix(rgba, _upscale_matrix(h, oh, kernel), _upscale_matrix(w, ow, kernel))


def resample_area(rgba, zoom):
    """Display an x4 HD master at `zoom` logical px scale via premultiplied BOX/area."""
    h, w = rgba.shape[:2]
    # target size is relative to the 1x logical frame: asset is 4x logical
    lh, lw = h / 4.0, w / 4.0
    oh, ow = int(round(lh * zoom)), int(round(lw * zoom))
    if oh == h and ow == w:
        return rgba.copy()
    return _apply_matrix(rgba, _area_matrix(h, oh), _area_matrix(w, ow))


def nearest_display(rgba, zoom):
    """Crisp nearest-neighbour reference display of the 1x source at `zoom`."""
    h, w = rgba.shape[:2]
    oh, ow = int(round(h * zoom)), int(round(w * zoom))
    ys = np.minimum((np.arange(oh) / zoom).astype(int), h - 1)
    xs = np.minimum((np.arange(ow) / zoom).astype(int), w - 1)
    return rgba[ys][:, xs]


# ------------------------------------------------------------------ metrics

def frame_metrics(src_rgba, variants, name):
    src_pal = set(map(tuple, np.unique(src_rgba[src_rgba[..., 3] > 0][:, :3], axis=0).tolist()))
    out = {}
    for vname, rgba in variants.items():
        a = rgba[..., 3]
        op = rgba[a == 255]
        colors = set(map(tuple, np.unique(op[:, :3], axis=0).tolist())) if len(op) else set()
        new_colors = colors - src_pal
        # 1x roundtrip (BOX/area) vs source, for x4 masters only
        rec = None
        if rgba.shape[0] == src_rgba.shape[0] * 4:
            back = resample_area(rgba, 1.0)
            f_src = flatten(src_rgba).astype(np.float64)
            f_back = flatten(back).astype(np.float64)
            m_src = src_rgba[..., 3] > 0
            m_back = back[..., 3] >= 128
            iou = float((m_src & m_back).sum() / max(1, (m_src | m_back).sum()))
            mae = float(np.abs(f_back[m_src] - f_src[m_src]).mean()) if m_src.any() else 0.0
            rec = {'alpha_iou_1x': round(iou, 4), 'rgb_mae_1x': round(mae, 3)}
        out[vname] = {
            'shape': [int(rgba.shape[1]), int(rgba.shape[0])],
            'colors_opaque': len(colors),
            'new_colors_vs_source': len(new_colors),
            'semi_transparent_px': int(((a > 0) & (a < 255)).sum()),
            'roundtrip_1x': rec,
        }
    return {'frame': name, 'source_opaque_colors': len(src_pal), 'variants': out}


# ------------------------------------------------------------------- sheets

def make_sheet(title, col_labels, row_labels, cells, path, zoom_label):
    """cells[row][col] = RGB uint8 image at this sheet's display scale."""
    f_title = font(19, bold=True)
    f_head = font(12, bold=True)
    f_row = font(12)
    pad = 8
    nrows = len(cells)
    ncols = len(col_labels)
    cell_w = max(im.shape[1] for row in cells for im in row)
    cell_h = max(im.shape[0] for row in cells for im in row)
    probe = ImageDraw.Draw(Image.new('RGB', (10, 10)))
    col_w = max(cell_w, max(
        max(int(probe.textlength(line, font=f_head)) for line in lab.split('\n'))
        for lab in col_labels) + 4)
    max_lines = max(len(lab.split('\n')) for lab in col_labels)
    head_h = 16 * max_lines + 14
    title_h = 34
    lab_w = max(118, max(int(probe.textlength(x, font=f_row)) for lab in row_labels
                         for x in lab.split('\n')) + 14)
    title_w = int(probe.textlength(title, font=f_title)) + 20
    W = max(title_w, lab_w + ncols * (col_w + pad) + pad)
    H = title_h + head_h + nrows * (cell_h + pad) + pad
    sheet = Image.new('RGB', (W, H), (24, 24, 24))
    dr = ImageDraw.Draw(sheet)
    dr.text((8, 7), title, fill=(255, 255, 255), font=f_title)
    for c, lab in enumerate(col_labels):
        x = lab_w + pad + c * (col_w + pad)
        lines = lab.split('\n')
        for li, line in enumerate(lines):
            dr.text((x + 2, title_h + 3 + li * 15), line, fill=(235, 235, 235), font=f_head)
        dr.line([(x + 2, title_h + head_h - 12), (x + col_w - 2, title_h + head_h - 12)], fill=(70, 70, 70))
    for r in range(nrows):
        y = title_h + head_h + r * (cell_h + pad)
        rl = row_labels[r].split('\n')
        dr.multiline_text((8, y + cell_h // 2 - 8 * len(rl)), row_labels[r],
                          fill=(235, 235, 235), font=f_row, spacing=2)
        for c in range(ncols):
            x = lab_w + pad + c * (col_w + pad) + (col_w - cells[r][c].shape[1]) // 2
            yy = y + (cell_h - cells[r][c].shape[0]) // 2
            sheet.paste(Image.fromarray(cells[r][c], 'RGB'), (x, yy))
    path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(path, optimize=True)
    return path


def render_method(method, frame, zoom):
    """Return RGBA uint8 at display zoom `zoom` for one method."""
    if method == 'source':
        return nearest_display(frame['src'], zoom)
    if method == 'bilinear':
        return resample_up(frame['src'], zoom, _bilinear_w)
    if method == 'catmull':
        return resample_up(frame['src'], zoom, _catmull_rom_w)
    asset = frame[method]
    if zoom == 4.0:
        return asset
    return resample_area(asset, zoom)


def render_zoom_crop(method, frame, crop_logical, mag=2):
    """Zoomed head/hand crop at x4 asset scale * mag (8x logical when mag=2)."""
    rgba4 = render_method(method, frame, 4.0)
    x0, y0, x1, y1 = crop_logical
    a = rgba4[y0 * 4:y1 * 4, x0 * 4:x1 * 4]
    a = np.repeat(np.repeat(a, mag, axis=0), mag, axis=1)
    return flatten(a)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--pack-review-dir',
                    default=str(_REPO / 'pack/review/sprite-pilot-1/deterministic-upscale'))
    ap.add_argument('--scratch-dir', default=str(Path.home() / 'hd-exp/sprite-pilot/precedent'))
    ap.add_argument('--metrics-out', default=str(Path.home() / 'hd-exp/sprite-pilot/precedent/metrics.json'))
    args = ap.parse_args()
    out_dir = Path(args.pack_review_dir)
    scratch = Path(args.scratch_dir)
    scratch.mkdir(parents=True, exist_ok=True)

    manifest = json.loads((SAMPLES / 'manifest.json').read_text())
    rth, values, rinfo = study.load_runtime_lut()
    print('runtime palette hmf_l', values, rinfo.get('portcolr_hmf_l'))

    frames = []
    metrics = {'creature': 'human_fighter_axe', 'palette': {'name': 'hmf_l', 'values': values},
               'compositing': 'body + weapon at shared anchor (sprite_anim_study.composite_frame), '
                              'body then weapon, index 0 transparent, index 1 shadow opaque black',
               'upscalers': {
                   'nearest': 'integer 4x block replication',
                   'xbrz': f"{controls.DEFAULT_XBRZ_BIN} (xbrz::scale ARGB, Zenju xBRZ GPL-3.0)",
                   'epx': 'two Scale2x/EPX passes (numpy, pure neighbour copy)',
                   'bilinear': 'premultiplied-alpha tent kernel on the 1x source',
                   'catmull': 'premultiplied-alpha Catmull-Rom (a=-0.5) bicubic on the 1x source',
                   'display_masters_below_4x': 'premultiplied-alpha area/BOX resample of the x4 master',
               },
               'frames': []}
    for label, action, d, k in ROWS:
        src = composite_frame_rgba(manifest, action, d, k, rth)
        frame = {'label': label, 'action': action, 'dir': d, 'frame': k, 'src': src,
                 'nearest4': nearest_upscale(src, 4),
                 'xbrz4': xbrz_upscale(src, 4),
                 'epx4': epx_upscale(src, 4)}
        frames.append(frame)
        print(f'{label}: source {src.shape[1]}x{src.shape[0]}')
        metrics['frames'].append(frame_metrics(src, {
            'nearest4': frame['nearest4'], 'xbrz4': frame['xbrz4'], 'epx4': frame['epx4'],
            'bilinear_1p5x': resample_up(src, 1.5, _bilinear_w),
            'catmull_1p5x': resample_up(src, 1.5, _catmull_rom_w),
            'bilinear_2x': resample_up(src, 2.0, _bilinear_w),
            'catmull_2x': resample_up(src, 2.0, _catmull_rom_w),
        }, label))

    row_labels = [f['label'] for f in frames]
    for z in ZOOMS:
        tag = ZOOM_TAG[z]
        cells = []
        for fr in frames:
            row = []
            for _clab, method in METHODS:
                rgba = render_method(method, fr, z)
                row.append(flatten(rgba))
            cells.append(row)
        if z == 4.0:
            labels = [lab.replace('nearest xZ', 'nearest x4') for lab, _m in METHODS]
        else:
            labels = [
                f'source 1x\n(nearest x{tag} display)',
                f'runtime bilinear\n(1x -> {tag})',
                f'runtime Catmull-Rom\n(1x -> {tag})',
                f'nearest x4\n(shown at {tag})',
                f'xBRZ x4\n(shown at {tag})',
                f'EPX (Scale2x) x4\n(shown at {tag})',
            ]
        title = (f'human_fighter_axe — deterministic vs runtime scaling at {tag} display '
                 f'(source 1x, runtime hmf_l, body+weapon at anchor, grey {BG[0]} bg)')
        path = out_dir / f'sheet_{tag}_methods.png'
        make_sheet(title, labels, row_labels, cells, path, z)
        print('sheet', path)

    # Zoomed head/hand crop: walk d0 f04 (head/hand/axe), attack d0 f07 (strike hand+axe).
    # Crop rectangles are in source-logical pixels inside each cropped frame bbox.
    crop_specs = [
        ('walk d0 f04', 'walk d0 f04', (0, 0, 26, 26), 'head / hand / axe'),
        ('attack d0 f07', 'attack d0 f07', (0, 0, 28, 28), 'strike hand / axe / head'),
    ]
    by_label = {f['label']: f for f in frames}
    crop_methods = [
        ('source 1x (nearest x4)', 'source'),
        ('runtime bilinear x4', 'bilinear'),
        ('runtime Catmull-Rom x4', 'catmull'),
        ('nearest x4', 'nearest4'),
        ('xBRZ x4', 'xbrz4'),
        ('EPX (Scale2x) x4', 'epx4'),
    ]
    crop_cells = []
    crop_row_labels = []
    for want, label, (x0, y0, x1, y1), desc in crop_specs:
        fr = by_label[want]
        h, w = fr['src'].shape[:2]
        x1 = min(x1, w); y1 = min(y1, h)
        row = [render_zoom_crop(m, fr, (x0, y0, x1, y1), mag=2) for _l, m in crop_methods]
        crop_cells.append(row)
        crop_row_labels.append(f'{label}\n{desc}')
    crop_title = ('human_fighter_axe — zoomed head/hand crop (x8 logical: x4 asset view x2, '
                  'runtime hmf_l, body+weapon at anchor)')
    crop_col_labels = [l for l, _ in crop_methods]
    # make_sheet uses single-line row labels; put two lines by widening label area via title
    p = make_sheet(crop_title, crop_col_labels, crop_row_labels, crop_cells,
                   out_dir / 'zoom_head_hand_crop.png', 8.0)
    print('sheet', p)

    # save scratch copies of the individual x4 RGB frames (for closer inspection)
    for fr in frames:
        sp = scratch / 'frames'
        sp.mkdir(exist_ok=True)
        for m in ['source', 'nearest4', 'xbrz4', 'epx4']:
            rgba = render_method(m, fr, 4.0)
            Image.fromarray(flatten(rgba), 'RGB').save(
                sp / f"{fr['label'].replace(' ', '_')}_{m}.png", optimize=True)

    Path(args.metrics_out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.metrics_out).write_text(json.dumps(metrics, indent=1))
    print('wrote', args.metrics_out)


if __name__ == '__main__':
    main()
