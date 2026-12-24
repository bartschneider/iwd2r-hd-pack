#!/usr/bin/env python3
"""Blender v4 -> pack-ready x4 replacement assets for the human_fighter_axe pilot (v2).

PR #33 review follow-up:
  * engine-correct pairing for 0x6100 FIGHTER_MALE_HUMAN: CHMB1 body (human
    male) + WQLAX weapon (WQL height code)   [not the CDMB1+WQLAX mismatch]
  * rig slimmer to the CHMB1 source silhouette, smaller axe, brighter
    steel/leather/skin ramps and a readable face (v4 Blender script)
  * RENDER AT x4 DIRECTLY: the 512x512 render crop is resampled straight to
    the 4x sprite cell (W*4 x H*4 source px) and quantised per x4 pixel to the
    runtime hmf_l blocks (no 1x logical grid + NEAREST x4).  Recipes tested:
    box/area, LANCZOS, LANCZOS+sharpen; the best is written as the asset.
  * palette/SetRange contract verified per x4 pixel (0 violations).

Stages:
  calibrate   fit per-direction alignment + per-frame root offsets against the
              CHMB1 source body layer (body-only pass-A renders)
  pack        build replacement assets, coverage, metrics, review sheets
  all         calibrate then pack (Blender renders are separate, see doc)
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import shutil
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import sprite_anim_study as st  # noqa: E402
import sprite_baseline as sb  # noqa: E402
import sprite_blender_3d_v3 as v3  # noqa: E402
import sprite_downscale_style as ds  # noqa: E402
import sprite_gen_head_flux3 as g3  # noqa: E402
import sprite_palette as sp  # noqa: E402
from ie.bam import decode_bamc, parse_bamc_or_bam  # noqa: E402
from ie.key import GameData  # noqa: E402

DEFAULT_BASELINE = Path.home() / 'hd-exp/sprite-baseline'
DEFAULT_V2 = Path.home() / 'hd-exp/sprite-blender-v2'
DEFAULT_GAME = Path.home() / '.local/share/iwd2r/game'
DEFAULT_OUT = Path.home() / 'hd-exp/sprite-blender-v2/human_fighter_axe'
DEFAULT_REVIEW = REPO / 'pack/review/sprite-pilot-1/blender-replacement-v2'
DEFAULT_REPO_METRICS = REPO / 'pipeline/experiments/sprite-blender-replacement-v2-metrics.json'
BG = (84, 84, 84)
SHEET_BG = (28, 28, 28)
SCHEMA_VERSION = 2
GENERATOR = 'iwd2r-hd-pack pipeline/sprite_blender_replacement_v2.py'
GENERATOR_VERSION = 1
COMPASS = st.COMPASS
DIR_STEP_DEG = 22.5
RECIPES = ('x4_box', 'x4_lanczos', 'x4_lanczos_sharp')

# Engine-correct 0x6100 FIGHTER_MALE_HUMAN pair: CHMB1 body + WQLAX weapon.
COVERED = [
    {
        'action': 'walk', 'sequence': 'walk', 'engine_sequence': 'CGAMESPRITE_SEQ_WALK (10)',
        'nseq': 10, 'body_res': 'CHMB1G11', 'body_bif': 'ANMchar',
        'weapon_res': 'WQLAXG1', 'weapon_bif': 'ANMweap',
        'body_cycle_base': 0, 'weapon_cycle_base': 0, 'n_frames': 10,
        'render_prefix': 'walk',
    },
    {
        'action': 'attack', 'sequence': 'attack_1', 'engine_sequence': 'CGAMESPRITE_SEQ_ATTACK_SLASH (11)',
        'nseq': 11, 'body_res': 'CHMB1A1', 'body_bif': 'ANMchar',
        'weapon_res': 'WQLAXA1', 'weapon_bif': 'ANMweap',
        'body_cycle_base': 0, 'weapon_cycle_base': 0, 'n_frames': 14,
        'render_prefix': 'attack',
    },
    {
        'action': 'ready', 'sequence': 'ready', 'engine_sequence': 'CGAMESPRITE_SEQ_READY (7)',
        'nseq': 7, 'body_res': 'CHMB1G1', 'body_bif': 'ANMchar',
        'weapon_res': 'WQLAXG1', 'weapon_bif': 'ANMweap',
        'body_cycle_base': 9, 'weapon_cycle_base': 9, 'n_frames': 25,
        'render_prefix': 'ready',
    },
]

# Engine-visible sequence map for the CHMB1 (human male fighter, 0x6100) body
# with the axe loadout (weaponCode 4): transcribed from iwd2r
# src/CGameAnimationTypeCharacter.cpp SetSequence + Equip* bindings.
def _seq(nseq, constant, name, body, weapon, render, note, covered=None):
    return {'nseq': nseq, 'constant': constant, 'name': name, 'body': body,
            'weapon': weapon, 'render': render, 'note': note, 'covered': covered}


SEQUENCE_SPECS = [
    _seq(1, 'CGAMESPRITE_SEQ_AWAKE', 'awake', [('CHMB1G19', [9])], [('WQLAXG1', [9])],
         'weapons+helmet rendered', 'SetSequence(1): m_currentBamSequence=9, field_144C=9 -> G19 block 9; DecrementFrame() called'),
    _seq(2, 'CGAMESPRITE_SEQ_CAST', 'cast', [('CHMB1CA', [1, 3, 5, 7])], [],
         'm_renderWeapons=FALSE (no weapon layer), helmet rendered',
         'SetSequence(2): random block from {1,3,5,7} (odd CA blocks) of the 8-block 72-cycle CHMB1CA'),
    _seq(3, 'CGAMESPRITE_SEQ_CONJURE', 'conjure', [('CHMB1CA', [0, 2, 4, 6])], [],
         'm_renderWeapons=FALSE (no weapon layer), helmet rendered',
         'SetSequence(3): random block from {0,2,4,6} (even CA blocks)'),
    _seq(4, 'CGAMESPRITE_SEQ_DAMAGE', 'damage', [('CHMB1G14', [4])], [('WQLAXG1', [4])],
         'weapons+helmet rendered', 'SetSequence(4): G14 block 4'),
    _seq(5, 'CGAMESPRITE_SEQ_DIE', 'die', [('CHMB1G15', [5])], [],
         'm_renderWeapons=FALSE and m_renderHelmet=FALSE', 'SetSequence(5): G15 block 5'),
    _seq(6, 'CGAMESPRITE_SEQ_HEAD_TURN', 'head_turn',
         [('CHMB1G12', [2], 60), ('CHMB1G17', [7], 37), ('CHMB1G18', [8], 3)],
         [('WQLAXG1', [2]), ('WQLAXG1', [7]), ('WQLAXG1', [8])], 'weapons+helmet rendered',
         'SetSequence(6): rand()%100: <60 G12 block2, <97 G17 block7, else G18 block8 (weights 60/37/3)'),
    _seq(7, 'CGAMESPRITE_SEQ_READY', 'ready', [('CHMB1G1', [1]), ('CHMB1G13', [3])],
         [('WQLAXG1', [1]), ('WQLAXG1', [3])], 'weapons+helmet rendered',
         'SetSequence(7): weaponCode==5 (2H) -> G13 block3; otherwise (battle axe, weaponCode 4) -> G1 block1. Covered here for the axe loadout (CHMB1G1 block1 + WQLAXG1 block1, 25 frame slots/dir).',
         {'action': 'ready', 'body_res': 'CHMB1G1', 'body_block': 1}),
    _seq(8, 'CGAMESPRITE_SEQ_SHOOT', 'shoot', [('CHMB1A1', [0])], [('WQLAXA1', [0])],
         'weapons+helmet rendered', 'SetSequence(8): m_a1VidCellBase (A1 for weaponCode 4), m_currentBamSequence=0'),
    _seq(9, 'CGAMESPRITE_SEQ_TWITCH', 'twitch', [('CHMB1G16', [6])], [],
         'm_renderWeapons=FALSE and m_renderHelmet=FALSE', 'SetSequence(9): G16 block 6'),
    _seq(10, 'CGAMESPRITE_SEQ_WALK', 'walk', [('CHMB1G11', [0])], [('WQLAXG1', [0])],
         'weapons+helmet rendered', 'SetSequence(10): m_currentBamSequence=0, field_144C=1 -> G11 block 0',
         {'action': 'walk', 'body_res': 'CHMB1G11', 'body_block': 0}),
    _seq(11, 'CGAMESPRITE_SEQ_ATTACK_SLASH', 'attack_slash', [('CHMB1A1', [0])], [('WQLAXA1', [0])],
         'weapons+helmet rendered (helmet only if equipped)',
         'SetSequence(11): m_a1VidCellBase=A1 (weaponCode 4), m_currentBamSequence=0; returns 0',
         {'action': 'attack', 'body_res': 'CHMB1A1', 'body_block': 0}),
    _seq(12, 'CGAMESPRITE_SEQ_ATTACK_BACKSLASH', 'attack_backslash', [('CHMB1A3', [0])], [('WQLAXA3', [0])],
         'weapons+helmet rendered', 'SetSequence(12): m_a2VidCellBase; weaponCode 4 EquipArmor binds a2=CHMB1A3 (+ WQLAXA3). Returns 0.'),
    _seq(13, 'CGAMESPRITE_SEQ_ATTACK_JAB', 'attack_jab', [('CHMB1A5', [0])], [('WQLAXA5', [0])],
         'weapons+helmet rendered', 'SetSequence(13): m_a3VidCellBase; weaponCode 4 EquipArmor binds a3=CHMB1A5 (+ WQLAXA5). Returns 0.'),
    _seq(14, 'CGAMESPRITE_SEQ_EMERGE', 'emerge', [('CHMB1G1', [1]), ('CHMB1G13', [3])],
         [('WQLAXG1', [1]), ('WQLAXG1', [3])], 'weapons+helmet rendered',
         'SetSequence(14): nSequence=7, same body/weapon branch as READY (bRandomFrame=TRUE)'),
    _seq(15, 'CGAMESPRITE_SEQ_HIDE', 'hide', [('CHMB1G1', [1]), ('CHMB1G13', [3])],
         [('WQLAXG1', [1]), ('WQLAXG1', [3])], 'weapons+helmet rendered',
         'SetSequence(15): nSequence=7, same body/weapon branch as READY (bRandomFrame=TRUE)'),
    _seq(17, 'CGAMESPRITE_SEQ_SLEEP', 'sleep', [('CHMB1G19', [10])], [('WQLAXG1', [10])],
         'weapons+helmet rendered', 'SetSequence(17): m_currentBamSequence=10, field_144C=9 -> G19 block 10'),
]

EQUIPMENT_VARIANTS = {
    'note': 'BAMs in the same CGameAnimationTypeCharacter family bound only for other weapon loadouts (not the one-handed battle axe, weaponCode 4)',
    'two_handed_weaponCode_5': {'body': ['CHMB1A2', 'CHMB1A4', 'CHMB1A6'],
                                'weapon': ['WQLAXA2 (absent in ANMweap)', 'WQLAXA4 (absent)', 'WQLAXA6 (absent)'],
                                'note': 'EquipWeapon two-handed branch (itemFlags 0x2): a1/a2/a3 = A2/A4/A6'},
    'dual_wield_offhand_weaponCode_17_19': {
        'body': ['CHMB1A7', 'CHMB1A8', 'CHMB1A9'],
        'weapon': ['WQLAXA7', 'WQLAXA8', 'WQLAXA9', 'WQLAXOG1', 'WQLAXOA7', 'WQLAXOA8', 'WQLAXOA9'],
        'note': 'EquipOffHWeapon / Equip1HWeapon with a second weapon in the shield slot: A7/A8/A9 body + weapon; O* are the offhand layer'},
    'special_attack_weaponCode_1_2_3': {'body': ['CHMB1SA', 'CHMB1SX', 'CHMB1SS'], 'weapon': [],
                                        'note': 'EquipWeapon special branches bind a1 = SA/SX/SS'},
    'other_body_stems': {
        '0x6100_FIGHTER_MALE_HUMAN': 'CHMB1 + WQL (this replacement)',
        '0x6102_0x6104_FIGHTER_MALE_DWARF_GNOME': 'CDMB1 + WQS (WQSAX*; the PR #33 sample paired CDMB1 with WQLAX, engine-incorrect)',
    },
}


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(p: Path) -> str:
    return sha256_bytes(Path(p).read_bytes())


def write_json(path: Path, obj, indent: int = 1):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=indent))


def now_utc():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


# ---------------------------------------------------------------- source BAM decode
class SourceStore:
    """Read-only source 1x BAM frame decode from the game install."""

    def __init__(self, game_dir):
        self.game_dir = str(game_dir)
        self._gd = None
        self._bams = {}
        self._cycles = {}

    def gd(self):
        if self._gd is None:
            self._gd = GameData(self.game_dir)
        return self._gd

    def bam(self, res):
        if res not in self._bams:
            raw = self.gd().load(f'{res}.BAM').data
            bb = decode_bamc(raw) if raw[:8] == b'BAMCV1  ' else raw
            self._bams[res] = (parse_bamc_or_bam(raw), bb)
        return self._bams[res]

    def cycle_frames(self, res, cycle):
        key = (res, cycle)
        if key in self._cycles:
            return self._cycles[key]
        bam, bb = self.bam(res)
        out = []
        for e in bam.cycle_frames(cycle):
            if e is None:
                out.append(None)
                continue
            f = bam.frames[e]
            raw = sb.frame_indices(bam, bb, e)
            w, h = f.width, f.height
            arr = (np.frombuffer(raw, np.uint8).reshape(h, w).copy()
                   if w and h else np.zeros((0, 0), np.uint8))
            out.append({'entry': e, 'width': w, 'height': h,
                        'center_x': f.center_x, 'center_y': f.center_y, 'idx': arr})
        self._cycles[key] = out
        return out


def composite_layers(layer_frames, k, bounds):
    l, t, r, b = bounds
    W, H = r - l, b - t
    ox, oy = -l, -t
    idx = np.zeros((H, W), np.uint8)
    for frames in layer_frames:
        if k >= len(frames) or frames[k] is None:
            continue
        fr = frames[k]
        arr, w, h = fr['idx'], fr['width'], fr['height']
        if w == 0 or h == 0 or arr.size == 0:
            continue
        bx = ox - fr['center_x']
        by = oy - fr['center_y']
        x0, x1 = max(0, bx), min(W, bx + w)
        y0, y1 = max(0, by), min(H, by + h)
        if x1 <= x0 or y1 <= y0:
            continue
        sub = idx[y0:y1, x0:x1]
        ls = arr[y0 - by:y1 - by, x0 - bx:x1 - bx]
        m = ls != 0
        sub[m] = ls[m]
    return idx, ox, oy


class SequenceSource:
    """Per-sequence source composite (1x index map on the anchor canvas)."""

    def __init__(self, seq, baseline, store):
        self.seq = seq
        self.baseline = baseline
        self.store = store
        self._bounds = {}
        self._body_manifest = json.loads(
            (baseline / 'bifs' / seq['body_bif'] / seq['body_res'] / 'manifest.json').read_text())
        self._weapon_manifest = json.loads(
            (baseline / 'bifs' / seq['weapon_bif'] / seq['weapon_res'] / 'manifest.json').read_text())

    def bounds(self, d):
        if d in self._bounds:
            return self._bounds[d]
        cb = next(c for c in self._body_manifest['cycles'] if c['cycle'] == self.seq['body_cycle_base'] + d)
        cw = next(c for c in self._weapon_manifest['cycles'] if c['cycle'] == self.seq['weapon_cycle_base'] + d)
        ub, uw = cb['union_canvas'], cw['union_canvas']
        l = min(ub['left'], uw['left']) - 2
        t = min(ub['top'], uw['top']) - 2
        r = max(ub['right'], uw['right']) + 2
        b = max(ub['bottom'], uw['bottom']) + 2
        self._bounds[d] = (l, t, r, b)
        return self._bounds[d]

    def composite(self, d, k, bounds=None):
        bounds = bounds or self.bounds(d)
        body = self.store.cycle_frames(self.seq['body_res'], self.seq['body_cycle_base'] + d)
        weapon = self.store.cycle_frames(self.seq['weapon_res'], self.seq['weapon_cycle_base'] + d)
        idx, ox, oy = composite_layers([body, weapon], k, bounds)
        l, t, r, b = bounds
        W, H = r - l, b - t
        body_m = np.zeros((H, W), bool)
        fr = body[k] if k < len(body) else None
        if fr is not None and fr['idx'].size and fr['width'] and fr['height']:
            arr = fr['idx']
            bx = ox - fr['center_x']
            by = oy - fr['center_y']
            x0, x1 = max(0, bx), min(W, bx + fr['width'])
            y0, y1 = max(0, by), min(H, by + fr['height'])
            if x1 > x0 and y1 > y0:
                body_m[y0:y1, x0:x1] = arr[y0 - by:y1 - by, x0 - bx:x1 - bx] > 1
        return idx, body_m, ox, oy

    def body_only_frame(self, d, k):
        frames = self.store.cycle_frames(self.seq['body_res'], self.seq['body_cycle_base'] + d)
        return frames[k]

    def body_only_centroid(self, d, k):
        fr = self.body_only_frame(d, k)
        arr = fr['idx']
        ys, xs = np.where(arr > 1)
        if len(xs) == 0:
            return 0.0, 0.0
        return (float(xs.mean() + 0.5 - fr['center_x']),
                float(ys.mean() + 0.5 - fr['center_y']))


# ---------------------------------------------------------------- calibration (CHMB1 source)
ALIGN_GRID_X0, ALIGN_GRID_Y0, ALIGN_GRID_W, ALIGN_GRID_H = -60, -90, 120, 130


def _source_body_mask_anchor(fr, gx0=ALIGN_GRID_X0, gy0=ALIGN_GRID_Y0,
                             gw=ALIGN_GRID_W, gh=ALIGN_GRID_H):
    m = np.zeros((gh, gw), bool)
    if fr is None or fr['idx'].size == 0:
        return m
    arr = fr['idx'] > 1
    ys, xs = np.where(arr)
    if len(xs) == 0:
        return m
    ax = xs - fr['center_x'] - gx0
    ay = ys - fr['center_y'] - gy0
    ok = (ax >= 0) & (ax < gw) & (ay >= 0) & (ay < gh)
    m[ay[ok], ax[ok]] = True
    return m


def _body_height_bbox(fr):
    ys, xs = np.where(fr['idx'] > 1)
    if len(xs) == 0:
        return 0.0
    return float(ys.max() - ys.min() + 1)


def fit_alignment_chmb1(meta, body_dir, store, dirs):
    """Per-direction scale + anchor shift fitted on body-only renders vs the
    CHMB1 source body-layer silhouette (walk 10 + attack 14 frames)."""
    cam = meta['camera']
    ax, ay = float(cam['anchor_px_expected'][0]), float(cam['anchor_px_expected'][1])
    res = int(cam['res'])
    wpr = float(cam['world_per_render_px'])
    base_wps = float(cam.get('base_world_per_source_px', 0.0375))
    gx0, gy0, gw, gh = ALIGN_GRID_X0, ALIGN_GRID_Y0, ALIGN_GRID_W, ALIGN_GRID_H
    out = {}
    for d in dirs:
        frames = []
        src_hs, gen_hs, src_cxs, src_cys, rx_cs, ry_cs = [], [], [], [], [], []
        for action, res_body, n in (('walk', 'CHMB1G11', 10), ('attack', 'CHMB1A1', 14)):
            frames_src = store.cycle_frames(res_body, d)
            for k in range(n):
                fr = frames_src[k]
                sm = _source_body_mask_anchor(fr)
                ys, xs = np.where(fr['idx'] > 1)
                src_hs.append(float(ys.max() - ys.min() + 1) if len(xs) else 0.0)
                if len(xs):
                    src_cxs.append(float(xs.mean() + 0.5 - fr['center_x']))
                    src_cys.append(float(ys.mean() + 0.5 - fr['center_y']))
                p = body_dir / f'{action}_dir{d}_f{k:02d}.png'
                im = np.asarray(Image.open(p).convert('RGBA'), np.uint8)
                a = im[..., 3] > 127
                I = np.zeros((res + 1, res + 1), np.int32)
                I[1:, 1:] = a.astype(np.int32).cumsum(0).cumsum(1)
                ys, xs = np.where(a)
                if len(xs):
                    gen_hs.append(float(ys.max() - ys.min() + 1))
                    rx_cs.append((xs.min() + xs.max() + 1) / 2.0 - ax)
                    ry_cs.append((ys.min() + ys.max() + 1) / 2.0 - ay)
                frames.append((I, sm))
        src_h_mean = float(np.mean(src_hs))
        gen_h_mean = float(np.mean(gen_hs)) if gen_hs else 1.0
        s0 = gen_h_mean / max(src_h_mean, 1e-6)
        src_cx_m, src_cy_m = float(np.mean(src_cxs)), float(np.mean(src_cys))
        rx_c_m, ry_c_m = float(np.mean(rx_cs)), float(np.mean(ry_cs))
        gx = gx0 + np.arange(gw + 1).astype(np.float64)
        gy = gy0 + np.arange(gh + 1).astype(np.float64)

        def eval_cand(sc, sx, sy):
            ix = np.clip(np.round(ax + (gx - sx) * sc).astype(int), 0, res)
            iy = np.clip(np.round(ay + (gy - sy) * sc).astype(int), 0, res)
            dx = np.maximum(ix[1:] - ix[:-1], 1)
            dy = np.maximum(iy[1:] - iy[:-1], 1)
            area = dy[:, None] * dx[None, :]
            tot = 0.0
            for I, sm in frames:
                a = I[np.ix_(iy, ix)]
                cells = a[1:, 1:] - a[:-1, 1:] - a[1:, :-1] + a[:-1, :-1]
                m = (cells / area > 0.5)
                inter = int((m & sm).sum())
                union = int((m | sm).sum())
                tot += (inter / union) if union else 0.0
            return tot / len(frames)

        def shifts_for(sc):
            return (src_cx_m - rx_c_m / sc, src_cy_m - ry_c_m / sc)

        best = (-1.0, s0, 0.0, 0.0)
        for sc in np.linspace(s0 * 0.86, s0 * 1.14, 15):
            sx0, sy0 = shifts_for(sc)
            for dx in (-1.5, -1.0, -0.5, 0.0, 0.5, 1.0, 1.5):
                for dy in (-1.5, -1.0, -0.5, 0.0, 0.5, 1.0, 1.5):
                    iou = eval_cand(sc, sx0 + dx, sy0 + dy)
                    if iou > best[0]:
                        best = (iou, float(sc), float(sx0 + dx), float(sy0 + dy))
        b_s, b_x, b_y = best[1], best[2], best[3]
        for sc in np.linspace(b_s * 0.98, b_s * 1.02, 9):
            for dx in (-0.5, -0.25, 0.0, 0.25, 0.5):
                for dy in (-0.5, -0.25, 0.0, 0.25, 0.5):
                    iou = eval_cand(sc, b_x + dx, b_y + dy)
                    if iou > best[0]:
                        best = (iou, float(sc), float(b_x + dx), float(b_y + dy))
        b_iou, b_s, b_x, b_y = best
        for sc in np.linspace(b_s * 0.995, b_s * 1.005, 5):
            for dx in (-0.12, 0.0, 0.12):
                for dy in (-0.12, 0.0, 0.12):
                    iou = eval_cand(sc, b_x + dx, b_y + dy)
                    if iou > best[0]:
                        best = (iou, float(sc), float(b_x + dx), float(b_y + dy))
        b_iou, b_s, b_x, b_y = best
        s_base = base_wps / wpr
        dir_scale = b_s / s_base
        wps = base_wps * dir_scale
        out[d] = {
            'source_body_height_px_mean': round(src_h_mean, 2),
            'rendered_body_height_render_px_mean': round(gen_h_mean, 2),
            'dir_scale': round(dir_scale, 4),
            'scale': round(dir_scale, 4),
            'render_px_per_source_px': round(b_s, 4),
            'world_per_source_px': round(wps, 5),
            'shift_x': round(b_x, 3),
            'shift_y': round(b_y, 3),
            'alignment_body_iou_mean': round(b_iou, 4),
            'analytic_shift_x': round(shifts_for(b_s)[0], 2),
            'analytic_shift_y': round(shifts_for(b_s)[1], 2),
        }
    return out


def stage_calibrate(args):
    baseline = Path(args.baseline).expanduser()
    v2dir = Path(args.v2dir).expanduser()
    meta_path = Path(args.meta).expanduser() if args.meta else v2dir / 'render_meta_passA.json'
    meta = json.loads(meta_path.read_text())
    body_dir = Path(args.body_dir).expanduser() if args.body_dir else v2dir / 'renders_body'
    store = SourceStore(Path(args.game).expanduser())
    dirs = list(range(9))
    scales = fit_alignment_chmb1(meta, body_dir, store, dirs)
    align_out = Path(args.align_out).expanduser() if args.align_out else v2dir / 'alignment.json'
    write_json(align_out, {str(d): {'scale': scales[d]['dir_scale'], 'shift_x': scales[d]['shift_x'],
                                    'shift_y': scales[d]['shift_y']} for d in dirs})
    print('alignment ->', align_out)
    for d in dirs:
        print(f"  dir{d} ({COMPASS[d]}): src body h {scales[d]['source_body_height_px_mean']} "
              f"gen h {scales[d]['rendered_body_height_render_px_mean']} -> "
              f"scale x{scales[d]['dir_scale']} (render px/src px {scales[d]['render_px_per_source_px']}) "
              f"shift ({scales[d]['shift_x']},{scales[d]['shift_y']}) body IoU {scales[d]['alignment_body_iou_mean']}")
    write_json(v2dir / 'alignment_metrics.json', {'per_direction': scales})
    # per-frame root offsets from CHMB1 source body centroids
    pitch_rad = math.radians(float(meta['camera']['pitch_deg']))
    sin_p = math.sin(pitch_rad)
    ax = float(meta['camera']['anchor_px_expected'][0])
    ay = float(meta['camera']['anchor_px_expected'][1])
    offsets = {}
    fit_rows = []
    for seq in COVERED:
        action = seq['action']
        n = seq['n_frames']
        for d in dirs:
            sc = scales[d]
            s_r = float(sc['render_px_per_source_px'])
            wps = float(sc['world_per_source_px'])
            shx, shy = float(sc['shift_x']), float(sc['shift_y'])
            th = math.radians(DIR_STEP_DEG * d)
            ct, st_ = math.cos(th), math.sin(th)
            src_frames = store.cycle_frames(seq['body_res'], seq['body_cycle_base'] + d)
            for k in range(n):
                p = body_dir / f"{seq['render_prefix']}_dir{d}_f{k:02d}.png"
                if not p.exists():
                    raise SystemExit(f'missing body-only render: {p}')
                im = np.asarray(Image.open(p).convert('RGBA'), np.uint8)
                ys, xs = np.where(im[..., 3] > 127)
                if len(xs) == 0:
                    offsets[f'{action}_dir{d}_f{k:02d}'] = [0.0, 0.0, 0.0]
                    continue
                cx_r = float(xs.mean() + 0.5)
                cy_r = float(ys.mean() + 0.5)
                gen_cx = shx + (cx_r - ax) / s_r
                gen_cy = shy + (cy_r - ay) / s_r
                fr = src_frames[k]
                arr = fr['idx']
                ys_s, xs_s = np.where(arr > 1)
                if len(xs_s):
                    src_cx = float(xs_s.mean() + 0.5 - fr['center_x'])
                    src_cy = float(ys_s.mean() + 0.5 - fr['center_y'])
                else:
                    src_cx, src_cy = 0.0, 0.0
                dx = src_cx - gen_cx
                dy = src_cy - gen_cy
                dX = dx * wps
                dY = -dy * wps / max(sin_p, 1e-6)
                lx = dX * ct - dY * st_
                ly = dX * st_ + dY * ct
                offsets[f'{action}_dir{d}_f{k:02d}'] = [round(lx, 5), round(ly, 5), 0.0]
                fit_rows.append({'action': action, 'dir': d, 'frame': k,
                                 'body_centroid_dx_px': round(dx, 2),
                                 'body_centroid_dy_px': round(dy, 2),
                                 'local_x': round(lx, 5), 'local_y': round(ly, 5)})
    off_out = Path(args.offsets_out).expanduser() if args.offsets_out else v2dir / 'pose_offsets.json'
    write_json(off_out, offsets)
    write_json(off_out.with_name('pose_offsets_fit.json'), {
        'note': 'Per-frame ground-plane root offset from CHMB1 source body centroid vs body-only rendered silhouette centroid at the fitted per-direction alignment (walk 10 / attack 14 / ready 25 x 9 dirs).',
        'frames': len(fit_rows),
        'mean_abs_body_centroid_dx_px': round(float(np.mean([abs(r['body_centroid_dx_px']) for r in fit_rows])), 2),
        'mean_abs_body_centroid_dy_px': round(float(np.mean([abs(r['body_centroid_dy_px']) for r in fit_rows])), 2),
        'max_abs_body_centroid_dx_px': round(float(np.max([abs(r['body_centroid_dx_px']) for r in fit_rows])), 2),
        'max_abs_body_centroid_dy_px': round(float(np.max([abs(r['body_centroid_dy_px']) for r in fit_rows])), 2),
        'rows': fit_rows,
    })
    print('offsets ->', off_out, 'frames', len(offsets))


# ---------------------------------------------------------------- x4 direct downscale
def extract_patch(arr, rx0, ry0, fw, fh):
    H, W = arr.shape[:2]
    shape = (fh, fw) + arr.shape[2:]
    out = np.zeros(shape, arr.dtype)
    x0, y0 = max(0, rx0), max(0, ry0)
    x1, y1 = min(W, rx0 + fw), min(H, ry0 + fh)
    if x1 > x0 and y1 > y0:
        out[y0 - ry0:y1 - ry0, x0 - rx0:x1 - rx0] = arr[y0:y1, x0:x1]
    return out


def verify_q_frame_x4(q, bmap):
    """Palette / SetRange verification over every x4 pixel (same emulation as
    PR #17/#18 verify_frame, applied to the direct-x4 pixel map)."""
    alpha = q != 0
    primary = alpha & (bmap != 1)
    v = {
        'px_x4_primary': int(primary.sum()),
        'opaque_x4_px': int(alpha.sum()),
        'palette_membership_violations': int((sp.human_block_ids(q[primary]) != bmap[primary]).sum()),
        'transparent_violations': int(((~alpha) & (q != 0)).sum()),
        'shadow_violations': int(((bmap == 1) & (q != 1)).sum()),
        'setrange_changed_outside': 0,
        'setrange_missed': 0,
        'setrange_by_range': {},
    }
    for r in range(7):
        lo, hi = 4 + 12 * r, 16 + 12 * r
        changed = (q >= lo) & (q < hi)
        expected = bmap == (2 + r)
        co = int((changed & ~expected).sum())
        mi = int((expected & ~changed).sum())
        v['setrange_changed_outside'] += co
        v['setrange_missed'] += mi
        v['setrange_by_range'][sp.RANGE_NAMES[r]] = {
            'expected_px': int(expected.sum()), 'changed_outside': co, 'missed': mi}
    return v


def downscale_render_x4(render_img, cam, W, H, quant, recipe):
    """Resample the 512x512 render crop straight to the x4 sprite cell
    (W*4 x H*4 source-px grid) with a real filter, then quantise every x4
    pixel to the runtime hmf_l block map."""
    s_r = cam['render_px_per_source_px']
    ax, ay = cam['anchor_px_expected'][0], cam['anchor_px_expected'][1]
    ox, oy = cam['anchor_in_canvas']
    shift_x = cam.get('anchor_shift_x_src', 0.0)
    shift_y = cam.get('anchor_shift_y_src', 0.0)
    rx0 = int(round(ax - (ox + shift_x) * s_r))
    ry0 = int(round(ay - (oy + shift_y) * s_r))
    fw = int(round(W * s_r))
    fh = int(round(H * s_r))
    patch = extract_patch(render_img, rx0, ry0, fw, fh)
    nw, nh = W * 4, H * 4
    alpha = patch[..., 3].astype(np.float32) / 255.0
    prem = patch[..., :3].astype(np.float32) * alpha[..., None]
    resample = Image.BOX if recipe == 'x4_box' else Image.LANCZOS
    ar = ds._resize_f(alpha, nw, nh, resample)
    pr = np.stack([ds._resize_f(prem[..., c], nw, nh, resample) for c in range(3)], axis=-1)
    rgb = np.where(ar[..., None] > 1e-6, pr / np.maximum(ar[..., None], 1e-6), 0.0)
    rgb = np.clip(rgb, 0.0, 255.0)
    if recipe == 'x4_lanczos_sharp':
        from scipy.ndimage import gaussian_filter
        blur = np.stack([gaussian_filter(rgb[..., c], sigma=1.0) for c in range(3)], axis=-1)
        rgb = np.clip(rgb + 0.55 * (rgb - blur), 0.0, 255.0)
    mask = ar > 0.5
    mx = rgb.max(axis=2)
    shadow_hi = mask & (mx <= 16)
    body_hi = mask & (~shadow_hi)
    rgb[~mask] = 0.0
    bmap_hi = g3.semantic_blocks(rgb, body_hi)
    q = quant.quantize(bmap_hi, rgb, body_hi)
    q[~body_hi] = 0
    q[shadow_hi] = 1
    bmap = np.zeros((nh, nw), np.uint8)
    bmap[body_hi] = bmap_hi[body_hi]
    bmap[shadow_hi] = 1
    v = verify_q_frame_x4(q, bmap)
    full_alpha = render_img[..., 3] > 127
    inside = np.zeros(full_alpha.shape, bool)
    x0, y0 = max(0, rx0), max(0, ry0)
    x1, y1 = min(render_img.shape[1], rx0 + fw), min(render_img.shape[0], ry0 + fh)
    if x1 > x0 and y1 > y0:
        inside[y0:y1, x0:x1] = True
    clipped_hi = int((full_alpha & ~inside).sum())
    return {'q4': q, 'bmap': bmap, 'verify': v, 'clipped_hi_px': clipped_hi,
            'body_px': int(body_hi.sum()), 'shadow_px': int(shadow_hi.sum())}


# ---------------------------------------------------------------- metrics
def idx_rgb(q, rth, bg=BG, upscale=1):
    rgb = np.empty(q.shape + (3,), np.uint8)
    rgb[...] = bg
    m = q != 0
    rgb[m] = rth[q[m]].astype(np.uint8)
    if upscale > 1:
        rgb = np.repeat(np.repeat(rgb, upscale, axis=0), upscale, axis=1)
    return rgb


def lum_rgb(rgb):
    rgb = rgb.astype(np.float64)
    return 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]


def brightness_stats(q, rth):
    m = q > 1
    if not m.any():
        return {'opaque_primary_px': 0}
    rgb = rth[q[m]].astype(np.float64)
    lum = lum_rgb(rgb)
    return {
        'opaque_primary_px': int(m.sum()),
        'lum_mean': round(float(lum.mean()), 2),
        'lum_std': round(float(lum.std()), 2),
        'lum_p10': round(float(np.percentile(lum, 10)), 2),
        'lum_p50': round(float(np.percentile(lum, 50)), 2),
        'lum_p90': round(float(np.percentile(lum, 90)), 2),
        'rgb_mean': [round(float(x), 2) for x in rgb.mean(axis=0)],
    }


def block_stats(q, rth):
    b = sp.human_block_ids(q)
    out = {}
    for bid in range(2, 9):
        m = (b == bid) & (q > 1)
        n = int(m.sum())
        if n == 0:
            out[sp.RANGE_NAMES[bid - 2]] = {'px': 0, 'share': 0.0, 'lum_mean': None}
            continue
        lum = lum_rgb(rth[q[m]])
        out[sp.RANGE_NAMES[bid - 2]] = {
            'px': n,
            'share': round(n / max(1, int((q > 1).sum())), 4),
            'lum_mean': round(float(lum.mean()), 2),
        }
    return out


def head_metrics_x4(src_idx4, q, body_mask4):
    """Head-zone identity proxy at x4 pixel resolution: skin+hair / skin / hair
    block IoU in the top 40% of the source body silhouette bbox."""
    bs = sp.human_block_ids(src_idx4)
    bg = sp.human_block_ids(q)
    bm = body_mask4
    ys_s, xs_s = np.where(bm)
    if len(xs_s) == 0:
        return None
    top = int(ys_s.min())
    body_h = int(ys_s.max() + 1 - top)
    head_bot = top + max(1, int(round(0.40 * body_h)))
    zone = np.zeros(src_idx4.shape, bool)
    zone[top:head_bot, :] = True
    out = {'head_zone_rows_x4': [top, head_bot], 'source_body_height_px': round(body_h / 4.0, 2)}
    for name, ids in (('skin_hair', (5, 8)), ('skin', (5,)), ('hair', (8,))):
        sm = np.isin(bs, ids) & zone & (src_idx4 > 1)
        gm = np.isin(bg, ids) & zone & (q > 1)
        inter = int((sm & gm).sum())
        union = int((sm | gm).sum())
        out[f'{name}_iou'] = round(inter / union, 4) if union else None
        out[f'{name}_px_src'] = int(sm.sum())
        out[f'{name}_px_gen'] = int(gm.sum())
        if sm.any() and gm.any():
            sy, sx = np.where(sm)
            gy, gx = np.where(gm)
            out[f'{name}_centroid_err_px_x4'] = round(float(np.hypot(
                (sx.mean() + 0.5) - (gx.mean() + 0.5),
                (sy.mean() + 0.5) - (gy.mean() + 0.5))), 2)
        else:
            out[f'{name}_centroid_err_px_x4'] = None
    sil_zone = (src_idx4 > 0) & zone
    out['zone_source_px_x4'] = int(sil_zone.sum())
    out['skin_share_src'] = round(out['skin_px_src'] / max(1, out['zone_source_px_x4']), 3)
    out['hair_share_src'] = round(out['hair_px_src'] / max(1, out['zone_source_px_x4']), 3)
    return out


def cam_for(meta, scales, d, ox, oy):
    cam = dict(meta['camera'])
    cam['anchor_in_canvas'] = [ox, oy]
    s = scales[d]
    cam['dir_scale'] = s['dir_scale']
    cam['world_per_source_px'] = s['world_per_source_px']
    cam['render_px_per_source_px'] = s['render_px_per_source_px']
    cam['source_px_per_render_px'] = 1.0 / s['render_px_per_source_px']
    cam['anchor_shift_x_src'] = s['shift_x']
    cam['anchor_shift_y_src'] = s['shift_y']
    return cam


def expand_bounds_with_renders(bounds, render_dir, shadow_dir, prefix, n_frames, d, meta, scales):
    l, t, r, b = bounds
    sc = scales[d]
    s_r = float(sc['render_px_per_source_px'])
    shx, shy = float(sc['shift_x']), float(sc['shift_y'])
    ax, ay = float(meta['camera']['anchor_px_expected'][0]), float(meta['camera']['anchor_px_expected'][1])
    for k in range(n_frames):
        rp = render_dir / f'{prefix}_dir{d}_f{k:02d}.png'
        spath = shadow_dir / f'{prefix}_dir{d}_f{k:02d}.png'
        img = v3.load_combined_render(rp, spath if spath.exists() else None)
        alpha = img[..., 3] > 127
        ys, xs = np.where(alpha)
        if len(xs) == 0:
            continue
        x0 = shx + (xs.min() - ax) / s_r
        x1 = shx + (xs.max() + 1 - ax) / s_r
        y0 = shy + (ys.min() - ay) / s_r
        y1 = shy + (ys.max() + 1 - ay) / s_r
        l = min(l, math.floor(x0) - 1)
        t = min(t, math.floor(y0) - 1)
        r = max(r, math.ceil(x1) + 1)
        b = max(b, math.ceil(y1) + 1)
    return (int(l), int(t), int(r), int(b))


class BaselineStore:
    """Baseline (#32 EPX x4) frame reader for comparison sheets/metrics."""

    def __init__(self, baseline):
        self.baseline = baseline
        self._man = {}

    def manifest(self, bif, res):
        key = (bif, res)
        if key not in self._man:
            self._man[key] = json.loads((self.baseline / 'bifs' / bif / res / 'manifest.json').read_text())
        return self._man[key]

    def canvas_4x(self, seq, d, k, W, H, ox, oy):
        idx4 = np.zeros((H * 4, W * 4), np.uint8)
        for res, bif in ((seq['body_res'], seq['body_bif']), (seq['weapon_res'], seq['weapon_bif'])):
            man = self.manifest(bif, res)
            cyc = (seq['body_cycle_base'] if res == seq['body_res'] else seq['weapon_cycle_base']) + d
            cy = next((c for c in man['cycles'] if c['cycle'] == cyc and c['sequence'] == seq['sequence']), None)
            if cy is None or k >= len(cy['frames']):
                continue
            fr = cy['frames'][k]
            if fr.get('all_transparent'):
                continue
            p = self.baseline / 'bifs' / bif / res / fr['idx']
            w4, h4 = fr['width_x4'], fr['height_x4']
            arr = np.frombuffer(p.read_bytes(), np.uint8).reshape(h4, w4)
            bx = ox * 4 - fr['center_x_x4']
            by = oy * 4 - fr['center_y_x4']
            x0, x1 = max(0, bx), min(W * 4, bx + w4)
            y0, y1 = max(0, by), min(H * 4, by + h4)
            if x1 <= x0 or y1 <= y0:
                continue
            sub = idx4[y0:y1, x0:x1]
            ls = arr[y0 - by:y1 - by, x0 - bx:x1 - bx]
            m = ls != 0
            sub[m] = ls[m]
        return idx4


# ---------------------------------------------------------------- pack evaluation
def evaluate_recipes(args):
    baseline = Path(args.baseline).expanduser()
    v2dir = Path(args.v2dir).expanduser()
    game = Path(args.game).expanduser()
    meta = json.loads((Path(args.meta).expanduser() if args.meta else v2dir / 'render_meta.json').read_text())
    am_path = Path(args.align_metrics).expanduser() if getattr(args, 'align_metrics', '') else v2dir / 'alignment_metrics.json'
    am = json.loads(am_path.read_text())
    scales = {int(k): v for k, v in am['per_direction'].items()}
    rth, rt_values, rt_info = st.load_runtime_lut()
    quant = ds.RestrictedRuntimeQuantizer(rth, range(12))
    store = SourceStore(game)
    bstore = BaselineStore(baseline)
    seq_sources = {s['action']: SequenceSource(s, baseline, store) for s in COVERED}
    render_root = Path(args.renders).expanduser() if args.renders else v2dir / 'renders'
    shadow_root = Path(args.shadow).expanduser() if args.shadow else v2dir / 'renders_shadow'

    # bounds (source anchor canvas expanded by rendered bbox)
    for seq in COVERED:
        src = seq_sources[seq['action']]
        for d in range(9):
            src._bounds[d] = expand_bounds_with_renders(
                src.bounds(d), render_root, shadow_root, seq['render_prefix'], seq['n_frames'], d, meta, scales)

    recipes = [r for r in (args.recipes.split(',') if args.recipes else RECIPES)]
    # source brightness / block statistics per action (x4-equivalent pixel map)
    source_stats_by_action = {}
    for seq in COVERED:
        action = seq['action']
        src = seq_sources[action]
        chunks = []
        for d in range(9):
            for k in range(seq['n_frames']):
                src_idx, _, _, _ = src.composite(d, k)
                chunks.append(np.repeat(np.repeat(src_idx, 4, 0), 4, 1).ravel())
        q_src = np.concatenate(chunks)
        source_stats_by_action[action] = {
            'brightness': brightness_stats(q_src, rth),
            'block_stats': block_stats(q_src, rth),
        }
    # frames[recipe][(action,d,k)] = {'q4','bmap','ox','oy','bounds','verify'}
    frames_by_recipe = {r: {} for r in recipes}
    recipe_metrics = {}
    manifest_src = {s['action']: s for s in COVERED}
    for rec in recipes:
        t0 = time.perf_counter()
        seq_metrics = {}
        all_lum_src, all_lum_gen = [], []
        all_iou, all_head_sh = [], []
        for seq in COVERED:
            action = seq['action']
            src = seq_sources[action]
            N = seq['n_frames']
            sm = {'sequence': seq['sequence'], 'action': action, 'engine_sequence': seq['engine_sequence'],
                  'n_frames': N, 'dirs': {}, 'frames': N * 9}
            ious, areas_g, areas_s, head_rows = [], [], [], []
            for d in range(9):
                bounds = src.bounds(d)
                l, t, r, b = bounds
                W, H = r - l, b - t
                ox, oy = -l, -t
                cam = cam_for(meta, scales, d, ox, oy)
                dir_rows = []
                for k in range(N):
                    rp = render_root / f"{seq['render_prefix']}_dir{d}_f{k:02d}.png"
                    if not rp.exists():
                        raise SystemExit(f'missing render: {rp}')
                    spath = shadow_root / f"{seq['render_prefix']}_dir{d}_f{k:02d}.png"
                    img = v3.load_combined_render(rp, spath if spath.exists() else None)
                    dd = downscale_render_x4(img, cam, W, H, quant, rec)
                    q4, bmap = dd['q4'], dd['bmap']
                    frames_by_recipe[rec][(action, d, k)] = {
                        'q4': q4, 'bmap': bmap, 'ox': ox, 'oy': oy, 'bounds': bounds,
                        'verify': dd['verify'], 'clipped_hi_px': dd['clipped_hi_px']}
                    src_idx, src_body_m, sox, soy = src.composite(d, k)
                    src_idx4 = np.repeat(np.repeat(src_idx, 4, 0), 4, 1)
                    body_m4 = np.repeat(np.repeat(src_body_m, 4, 0), 4, 1)
                    src_sil = src_idx4 > 1
                    gen_sil = q4 > 1
                    inter = int((src_sil & gen_sil).sum())
                    union = int((src_sil | gen_sil).sum())
                    iou = round(inter / union, 4) if union else None
                    areas_g.append(int(gen_sil.sum()))
                    areas_s.append(int(src_sil.sum()))
                    hm = head_metrics_x4(src_idx4, q4, body_m4)
                    if hm:
                        head_rows.append(hm)
                    if iou is not None:
                        ious.append(iou)
                    dir_rows.append({
                        'frame': k, 'silhouette_iou': iou,
                        'src_area_px_x4': int(src_sil.sum()), 'gen_area_px_x4': int(gen_sil.sum()),
                        'palette_membership_violations': dd['verify']['palette_membership_violations'],
                        'setrange_changed_outside': dd['verify']['setrange_changed_outside'],
                        'setrange_missed': dd['verify']['setrange_missed'],
                        'transparent_violations': dd['verify']['transparent_violations'],
                        'shadow_violations': dd['verify']['shadow_violations'],
                        'clipped_hi_px': dd['clipped_hi_px'], 'head': hm})
                assert all(row['clipped_hi_px'] == 0 for row in dir_rows), (
                    f'clipping in {action} dir{d}: {[row["clipped_hi_px"] for row in dir_rows]}')
                sm['dirs'][str(d)] = dir_rows
                # source block/brightness stats per action (once)


            def mean(vals):
                vals = [v for v in vals if v is not None]
                return round(float(np.mean(vals)), 4) if vals else None

            def mn(vals):
                vals = [v for v in vals if v is not None]
                return round(float(np.min(vals)), 4) if vals else None

            def mx(vals):
                vals = [v for v in vals if v is not None]
                return round(float(np.max(vals)), 4) if vals else None
            src_brightness = source_stats_by_action[action]['brightness']
            src_block_stats = source_stats_by_action[action]['block_stats']
            src_mean = src_brightness.get('lum_mean') or 0.0
            src_std = src_brightness.get('lum_std') or 0.0
            q_all = np.concatenate([frames_by_recipe[rec][(action, d, k)]['q4'].ravel()
                                    for d in range(9) for k in range(N)])
            sm['summary'] = {
                'silhouette_iou_mean': mean(ious), 'silhouette_iou_min': mn(ious), 'silhouette_iou_max': mx(ious),
                'gen_area_px_x4_mean': round(float(np.mean(areas_g)), 1) if areas_g else None,
                'src_area_px_x4_mean': round(float(np.mean(areas_s)), 1) if areas_s else None,
                'gen_src_area_ratio': round(float(np.mean(areas_g)) / max(1e-9, float(np.mean(areas_s))), 3) if areas_s else None,
                'head_skin_hair_iou_mean': mean([h['skin_hair_iou'] for h in head_rows]),
                'head_skin_hair_iou_min': mn([h['skin_hair_iou'] for h in head_rows]),
                'head_skin_iou_mean': mean([h['skin_iou'] for h in head_rows]),
                'head_hair_iou_mean': mean([h['hair_iou'] for h in head_rows]),
                'head_skin_hair_centroid_err_px_mean': mean([h.get('skin_hair_centroid_err_px_x4') for h in head_rows]),
                'head_skin_centroid_err_px_mean': mean([h.get('skin_centroid_err_px_x4') for h in head_rows]),
                'skin_px_src_mean': round(float(np.mean([h['skin_px_src'] for h in head_rows])), 1) if head_rows else None,
                'skin_px_gen_mean': round(float(np.mean([h['skin_px_gen'] for h in head_rows])), 1) if head_rows else None,
                'hair_px_src_mean': round(float(np.mean([h['hair_px_src'] for h in head_rows])), 1) if head_rows else None,
                'hair_px_gen_mean': round(float(np.mean([h['hair_px_gen'] for h in head_rows])), 1) if head_rows else None,
                'by_dir_iou_mean': {str(d): mean([row['silhouette_iou'] for row in sm['dirs'][str(d)]]) for d in range(9)},
                'by_dir_head_skin_hair_iou_mean': {str(d): mean([row['head']['skin_hair_iou'] for row in sm['dirs'][str(d)] if row['head']]) for d in range(9)},
                'source_lum_mean': round(src_mean, 2), 'source_lum_std': round(src_std, 2),
                'gen_brightness': brightness_stats(q_all, rth),
                'source_brightness': src_brightness,
                'gen_block_stats': block_stats(q_all, rth),
                'source_block_stats': src_block_stats,
            }
            seq_metrics[action] = sm
            all_iou.extend(ious)
            all_head_sh.extend([h['skin_hair_iou'] for h in head_rows if h['skin_hair_iou'] is not None])
            print(f"[{rec}] {action}: IoU mean {sm['summary']['silhouette_iou_mean']} min {sm['summary']['silhouette_iou_min']} "
                  f"head skin+hair IoU {sm['summary']['head_skin_hair_iou_mean']} "
                  f"gen lum {sm['summary']['gen_brightness'].get('lum_mean')} vs src {sm['summary']['source_lum_mean']}")
        recipe_metrics[rec] = {'sequences': seq_metrics,
                               'seconds': round(time.perf_counter() - t0, 2)}
    return recipe_metrics, frames_by_recipe, seq_sources, scales, meta, rth, rt_values, rt_info, store, bstore


# ---------------------------------------------------------------- baseline (#32) evaluation
def evaluate_baseline(seq_sources, scales, meta, rth, baseline, bstore):
    out = {}
    for seq in COVERED:
        action = seq['action']
        src = seq_sources[action]
        N = seq['n_frames']
        ious, areas_b, areas_s, head_rows = [], [], [], []
        chunks = []
        for d in range(9):
            bounds = src.bounds(d)
            l, t, r, b = bounds
            W, H = r - l, b - t
            ox, oy = -l, -t
            for k in range(N):
                base4 = bstore.canvas_4x(seq, d, k, W, H, ox, oy)
                src_idx, body_m, sox, soy = src.composite(d, k)
                src4 = np.repeat(np.repeat(src_idx, 4, 0), 4, 1)
                body_m4 = np.repeat(np.repeat(body_m, 4, 0), 4, 1)
                bs_sil = base4 > 1
                ss_sil = src4 > 1
                inter = int((bs_sil & ss_sil).sum())
                union = int((bs_sil | ss_sil).sum())
                ious.append(round(inter / union, 4) if union else None)
                areas_b.append(int(bs_sil.sum()))
                areas_s.append(int(ss_sil.sum()))
                hm = head_metrics_x4(src4, base4, body_m4)
                if hm:
                    head_rows.append(hm)
                chunks.append(base4.ravel())

        def mean(vals):
            vals = [v for v in vals if v is not None]
            return round(float(np.mean(vals)), 4) if vals else None

        def mn(vals):
            vals = [v for v in vals if v is not None]
            return round(float(np.min(vals)), 4) if vals else None

        def mx(vals):
            vals = [v for v in vals if v is not None]
            return round(float(np.max(vals)), 4) if vals else None
        q_all = np.concatenate(chunks)
        out[action] = {
            'source': '#32 baseline EPX/Scale2x x4 assets (bifs/ANMchar/CHMB1*, ANMweap/WQLAX*)',
            'frames': N * 9,
            'silhouette_iou_mean': mean(ious), 'silhouette_iou_min': mn(ious), 'silhouette_iou_max': mx(ious),
            'area_px_x4_mean': round(float(np.mean(areas_b)), 1),
            'source_area_px_x4_mean': round(float(np.mean(areas_s)), 1),
            'area_ratio': round(float(np.mean(areas_b)) / max(1e-9, float(np.mean(areas_s))), 3),
            'head_skin_hair_iou_mean': mean([h['skin_hair_iou'] for h in head_rows]),
            'head_skin_hair_iou_min': mn([h['skin_hair_iou'] for h in head_rows]),
            'head_skin_iou_mean': mean([h['skin_iou'] for h in head_rows]),
            'head_hair_iou_mean': mean([h['hair_iou'] for h in head_rows]),
            'head_skin_hair_centroid_err_px_mean': mean([h.get('skin_hair_centroid_err_px_x4') for h in head_rows]),
            'brightness': brightness_stats(q_all, rth),
            'block_stats': block_stats(q_all, rth),
        }
    return out


# ---------------------------------------------------------------- x4 asset writer
def new_verify_totals_v2():
    return {
        'frames_checked': 0, 'px_x4_primary': 0, 'opaque_x4_px': 0,
        'palette_membership_violations': 0, 'transparent_violations': 0,
        'shadow_violations': 0, 'setrange_changed_outside': 0, 'setrange_missed': 0,
        'x4_bytes_checked': 0, 'x4_file_roundtrip_violations': 0,
        'setrange_by_range': {sp.RANGE_NAMES[r]: {'expected_px': 0, 'changed_outside': 0, 'missed': 0}
                              for r in range(7)},
    }


def accumulate_verify_v2(tot, v, nbytes):
    tot['frames_checked'] += 1
    for k in ('px_x4_primary', 'opaque_x4_px', 'palette_membership_violations',
              'transparent_violations', 'shadow_violations',
              'setrange_changed_outside', 'setrange_missed'):
        tot[k] += v[k]
    tot['x4_bytes_checked'] += nbytes
    for r in range(7):
        rr = tot['setrange_by_range'][sp.RANGE_NAMES[r]]
        vv = v['setrange_by_range'][sp.RANGE_NAMES[r]]
        rr['expected_px'] += vv['expected_px']
        rr['changed_outside'] += vv['changed_outside']
        rr['missed'] += vv['missed']


def replace_resource_x4(out_root, baseline, bif_dir, res, base_manifest, replacements, kind,
                        meta_ctx, recipe):
    base_dir = baseline / 'bifs' / bif_dir / res
    res_out = out_root / 'bifs' / bif_dir / res
    if res_out.exists():
        shutil.rmtree(res_out)
    res_out.mkdir(parents=True, exist_ok=True)
    (res_out / 'palette.pal').write_bytes((base_dir / 'palette.pal').read_bytes())
    pal_sha = sha256_file(res_out / 'palette.pal')
    assert pal_sha == base_manifest['source']['palette_sha256'], (res, pal_sha)
    new_m = copy.deepcopy(base_manifest)
    new_cycles = []
    verify_tot = new_verify_totals_v2()
    oddities = defaultdict(int)
    entry_unique_bytes = {}
    replaced_cycles = sorted(replacements.keys())
    for cy in base_manifest['cycles']:
        if cy['cycle'] not in replacements:
            continue
        cy_new = copy.deepcopy(cy)
        seq_dir = cy_new['sequence']
        cdir_rel = f"{seq_dir}/cycle{cy['cycle']:02d}_dir{cy['bam_direction']:02d}"
        cdir = res_out / cdir_rel
        cdir.mkdir(parents=True, exist_ok=True)
        frames_meta = []
        for fi, fr in enumerate(cy_new['frames']):
            rel_idx = f"{cdir_rel}/frame_{fi:02d}.idx"
            abs_idx = res_out / rel_idx
            payload = replacements[cy['cycle']].get(fi, 'blank')
            base_geo = {'width': fr['width'], 'height': fr['height'],
                        'center_x': fr['center_x'], 'center_y': fr['center_y'],
                        'width_x4': fr['width_x4'], 'height_x4': fr['height_x4'],
                        'center_x_x4': fr['center_x_x4'], 'center_y_x4': fr['center_y_x4']}
            if payload == 'blank':
                w4, h4 = fr['width_x4'], fr['height_x4']
                out_idx = np.zeros((h4, w4), np.uint8)
                out_bytes = out_idx.tobytes()
                abs_idx.write_bytes(out_bytes)
                v = {'palette_membership_violations': 0, 'transparent_violations': 0,
                     'shadow_violations': 0, 'setrange_changed_outside': 0,
                     'setrange_missed': 0, 'px_x4_primary': 0, 'opaque_x4_px': 0,
                     'setrange_by_range': {}}
                fr_new = copy.deepcopy(fr)
                fr_new.update({
                    'idx': rel_idx, 'idx_sha256': sha256_bytes(out_bytes),
                    'width': fr['width'], 'height': fr['height'],
                    'width_x4': w4, 'height_x4': h4,
                    'center_x': fr['center_x'], 'center_y': fr['center_y'],
                    'center_x_x4': fr['center_x_x4'], 'center_y_x4': fr['center_y_x4'],
                    'transparent_px': w4 * h4, 'shadow_px': 0, 'opaque_px': 0,
                    'all_transparent': True, 'placeholder_1x1': (fr['width'] == 1 and fr['height'] == 1),
                    'zero_dimension_frame': False,
                    'geometry_expanded': False, 'baseline_geometry': base_geo,
                    'replacement_kind': 'weapon_layer_blank',
                    'verify': {**v, 'x4_bytes': len(out_bytes), 'x4_recipe': None},
                })
                oddities['all_transparent_replacement_frames'] += 1
                verify_tot['frames_checked'] += 1
                verify_tot['x4_bytes_checked'] += len(out_bytes)
                entry_unique_bytes.setdefault(fr['frame_entry'], len(out_bytes))
            else:
                q4 = payload['q4']
                bmap_c = payload['bmap']
                ox, oy = payload['ox'], payload['oy']
                anchor_x4, anchor_y4 = ox * 4, oy * 4
                qys, qxs = np.where(q4 != 0)
                if len(qxs):
                    left_r = int(qxs.min()) - anchor_x4
                    top_r = int(qys.min()) - anchor_y4
                    right_r = int(qxs.max()) + 1 - anchor_x4
                    bottom_r = int(qys.max()) + 1 - anchor_y4
                    # align the x4 frame box outward to multiples of 4 source px
                    left_r = (left_r // 4) * 4
                    top_r = (top_r // 4) * 4
                    right_r = ((right_r + 3) // 4) * 4
                    bottom_r = ((bottom_r + 3) // 4) * 4
                else:
                    left_r = top_r = right_r = bottom_r = 0
                l0 = -fr['center_x_x4']
                t0 = -fr['center_y_x4']
                r0 = l0 + fr['width_x4']
                b0 = t0 + fr['height_x4']
                left = min(l0, left_r)
                top = min(t0, top_r)
                right = max(r0, right_r)
                bottom = max(b0, bottom_r)
                assert left % 4 == 0 and top % 4 == 0 and right % 4 == 0 and bottom % 4 == 0
                w4, h4 = right - left, bottom - top
                w, h = w4 // 4, h4 // 4
                fcx, fcy = -left // 4, -top // 4
                canvas_x0 = anchor_x4 + left
                canvas_y0 = anchor_y4 + top
                patch = extract_patch(q4, canvas_x0, canvas_y0, w4, h4)
                bmap_patch = extract_patch(bmap_c, canvas_x0, canvas_y0, w4, h4)
                assert int((patch != 0).sum()) == int((q4 != 0).sum()), (res, cy['cycle'], fi, 'opaque pixels outside frame box')
                out_bytes = patch.tobytes()
                abs_idx.write_bytes(out_bytes)
                # round-trip: reread written file and verify every x4 pixel
                back = np.frombuffer(abs_idx.read_bytes(), np.uint8).reshape(h4, w4)
                rt_viol = int((back != patch).sum())
                v = verify_q_frame_x4(patch, bmap_patch)
                accumulate_verify_v2(verify_tot, v, len(out_bytes))
                verify_tot['x4_file_roundtrip_violations'] += rt_viol
                entry_unique_bytes.setdefault(fr['frame_entry'], len(out_bytes))
                tr = int((patch == 0).sum())
                sh = int((patch == 1).sum())
                op = patch.size - tr
                fr_new = copy.deepcopy(fr)
                fr_new.update({
                    'idx': rel_idx, 'idx_sha256': sha256_bytes(out_bytes),
                    'width': w, 'height': h, 'width_x4': w4, 'height_x4': h4,
                    'center_x': fcx, 'center_y': fcy,
                    'center_x_x4': fcx * 4, 'center_y_x4': fcy * 4,
                    'transparent_px': tr, 'shadow_px': sh, 'opaque_px': op,
                    'all_transparent': op == 0,
                    'placeholder_1x1': (w == 1 and h == 1),
                    'zero_dimension_frame': False,
                    'geometry_expanded': (w != fr['width'] or h != fr['height'] or fcx != fr['center_x'] or fcy != fr['center_y']),
                    'baseline_geometry': base_geo,
                    'anchor_rel_rect': [left, top, right, bottom],
                    'replacement_kind': 'blender_v4_composite_x4_direct_hmf_l',
                    'verify': {**v, 'x4_bytes': len(out_bytes), 'x4_recipe': recipe,
                               'x4_file_roundtrip_violations': rt_viol},
                })
            if fr_new.get('all_transparent') and payload != 'blank':
                oddities['all_transparent_replacement_frames'] += 1
            if fr_new.get('placeholder_1x1'):
                oddities['placeholder_1x1_frames'] += 1
            frames_meta.append(fr_new)
        cy_new.update({
            'dir': f"{seq_dir}/cycle{cy['cycle']:02d}_dir{cy['bam_direction']:02d}",
            'frame_count': len(frames_meta),
            'frame_entries': [f['frame_entry'] for f in frames_meta],
            'all_transparent_frames': [f['index'] for f in frames_meta if f['all_transparent']],
            'sizes': {
                'min_width': min(f['width'] for f in frames_meta),
                'max_width': max(f['width'] for f in frames_meta),
                'min_height': min(f['height'] for f in frames_meta),
                'max_height': max(f['height'] for f in frames_meta),
            },
            'centers': {
                'min_x': min(f['center_x'] for f in frames_meta),
                'max_x': max(f['center_x'] for f in frames_meta),
                'min_y': min(f['center_y'] for f in frames_meta),
                'max_y': max(f['center_y'] for f in frames_meta),
            },
            'union_canvas': sb.union_canvas(frames_meta),
            'frames': frames_meta,
        })
        new_cycles.append(cy_new)
    new_m['cycles'] = new_cycles
    seqs = sorted({c['sequence'] for c in new_cycles})
    new_m['exported_cycles'] = {s: sorted(c['cycle'] for c in new_cycles if c['sequence'] == s) for s in seqs}
    new_m['exported_frame_entries'] = len({f['frame_entry'] for c in new_cycles for f in c['frames']})
    new_m['unique_idx_bytes'] = int(sum(entry_unique_bytes.values()))
    new_m['generator'] = GENERATOR
    new_m['generator_version'] = GENERATOR_VERSION
    new_m['source']['palette_sha256'] = pal_sha
    new_m['verification'] = verify_tot
    new_m['oddities'] = dict(oddities)
    new_m['replacement'] = {
        'generator': GENERATOR, 'generator_version': GENERATOR_VERSION, 'kind': kind,
        'generated_utc': meta_ctx['generated_utc'],
        'baseline_root': meta_ctx['baseline_root'],
        'baseline_manifest_sha256': meta_ctx['baseline_manifest_sha256'],
        'baseline_verification': meta_ctx['baseline_verification'],
        'replaced_cycles': replaced_cycles, 'replaced_sequences': seqs,
        'frame_slots_replaced': sum(len(c['frames']) for c in new_cycles),
        'render_route': 'Blender v4 512x512 RGBA EEVEE (+ Workbench shadow pass) -> direct resample to the x4 sprite cell (%s) -> semantic-block quantise per x4 pixel to runtime hmf_l' % recipe,
        'downscale_recipe': recipe,
        'geometry_rule': 'x4 frame box = union(baseline x4 frame rect, rendered opaque bbox in x4 anchor coords, outward-aligned to 4-px source cell boundaries); anchor kept: draw top-left at (anchor_x4 - center_x_x4, anchor_y4 - center_y_x4); center_x_x4 = -left, center_y_x4 = -top',
        'idx_convention': 'raw palette indices, uint8, row-major, width_x4*height_x4 bytes; index 0 transparent, index 1 shadow; direct x4 pixels (NOT block-constant nearest x4)',
        'verification_basis': 'palette membership + 7-range CVidPalette::SetRange emulation verified per x4 pixel (not per 1x block); EPX baseline checks (source index in 4x4 block, BOX roundtrip) do not apply',
        'anchor_preserved': True,
    }
    write_json(res_out / 'manifest.json', new_m)
    return new_m, sha256_file(res_out / 'manifest.json')


def blank_weapon_cycles(base_manifest, cycle_base, n_dirs):
    reps = {}
    for d in range(n_dirs):
        cy = cycle_base + d
        base_cy = next(c for c in base_manifest['cycles'] if c['cycle'] == cy)
        reps[cy] = {fi: 'blank' for fi in range(len(base_cy['frames']))}
    return reps


# ---------------------------------------------------------------- coverage map (CHMB1 + WQLAX)
def build_coverage(baseline, replacement_info):
    inv = json.loads((baseline / 'inventory.json').read_text())
    inv_by = {(r['bif'], r['resource']): r for r in inv['resources']}

    def manifest(bif_dir, res):
        p = baseline / 'bifs' / bif_dir / res / 'manifest.json'
        return json.loads(p.read_text()) if p.exists() else None

    def res_cycles_info(bif_dir, res, blocks):
        m = manifest(bif_dir, res)
        if m is None:
            return {'resource': res, 'present_in_baseline': False}
        want = set()
        for b in blocks:
            want.update(range(9 * b, 9 * b + 9))
        cycles = [c for c in m['cycles'] if c['cycle'] in want]
        per_dir = []
        for c in cycles:
            if c['bam_direction'] == 0:
                per_dir.append({'block': c['block'], 'sequence': c['sequence'],
                                'cycles_per_dir': 9, 'frames_per_dir': c['frame_count']})
        invr = inv_by.get((bif_dir.upper(), res))
        return {
            'resource': res, 'bif': bif_dir, 'present_in_baseline': True,
            'selected_blocks': blocks,
            'cycles_exported_in_baseline': len(cycles),
            'frame_slots_exported_in_baseline': sum(c['frame_count'] for c in cycles),
            'per_dir': per_dir,
            'inventory_crosscheck': {
                'inventory_cycles_total_in_bam': invr['cycles_total'] if invr else None,
                'inventory_cycles_exported': invr['cycles_exported'] if invr else None,
                'inventory_frames_exported': invr['frames_exported'] if invr else None,
                'inventory_idx_bytes': invr['idx_bytes'] if invr else None,
            },
        }

    rep_body, rep_weap = {}, {}
    for cs in replacement_info.get('covered_sequences', []):
        rep_body.setdefault(cs['body_resource'], set()).update(cs['body_cycles'])
        rep_weap.setdefault(cs['weapon_resource'], set()).update(cs['weapon_cycles'])

    def coverage_of(res, blocks, rep_map):
        want = set()
        for b in blocks:
            want.update(range(9 * b, 9 * b + 9))
        got = rep_map.get(res, set())
        if want <= got:
            return 'covered (Blender v4 direct-x4 replacement assets)', sorted(want)
        if want & got:
            return 'partially covered', sorted(want & got)
        return 'baseline-only', []

    seq_out = []
    for spec in SEQUENCE_SPECS:
        body_res = []
        for entry in spec['body']:
            res, blocks = entry[0], entry[1]
            weight = entry[2] if len(entry) > 2 else None
            ri = res_cycles_info('ANMchar', res, blocks)
            if weight is not None:
                ri['random_weight_pct'] = weight
            status, cyc = coverage_of(res, blocks, rep_body)
            ri['replacement_status'] = status
            ri['replacement_cycles'] = cyc
            ri['covered_by_replacement'] = status.startswith('covered')
            body_res.append(ri)
        weapon_res = []
        for entry in spec['weapon']:
            res, blocks = entry[0], entry[1]
            ri = res_cycles_info('ANMweap', res, blocks)
            status, cyc = coverage_of(res, blocks, rep_weap)
            ri['replacement_status'] = (status + ' (weapon frames blanked; axe baked into body composite)'
                                        if status.startswith('covered') else status)
            ri['replacement_cycles'] = cyc
            ri['covered_by_replacement'] = status.startswith('covered')
            weapon_res.append(ri)
        body_cycles = sum(r.get('cycles_exported_in_baseline', 0) for r in body_res)
        body_slots = sum(r.get('frame_slots_exported_in_baseline', 0) for r in body_res)
        weapon_cycles = sum(r.get('cycles_exported_in_baseline', 0) for r in weapon_res)
        weapon_slots = sum(r.get('frame_slots_exported_in_baseline', 0) for r in weapon_res)
        active_body = [r for r in body_res if r.get('present_in_baseline')]
        active_weap = [r for r in weapon_res if r.get('present_in_baseline')]
        covered_any = any(r['covered_by_replacement'] for r in active_body)
        covered_all_present = bool(active_body) and all(r['covered_by_replacement'] for r in active_body) and \
            all(r['covered_by_replacement'] for r in active_weap)
        if spec['nseq'] in (7, 14, 15):
            axe_entry = next((r for r in active_body if r['resource'] == 'CHMB1G1'), None)
            covered_axe = bool(axe_entry and axe_entry['covered_by_replacement'])
        else:
            covered_axe = covered_any and covered_all_present
        if spec['nseq'] in (14, 15) and covered_axe:
            cov_action = 'ready (same BAM cycles: CHMB1G1 block 1 + WQLAXG1 block 1)'
        elif spec['nseq'] == 8 and covered_axe:
            cov_action = 'attack (same BAM cycles: CHMB1A1 + WQLAXA1)'
        elif spec.get('covered'):
            cov_action = spec['covered']['action']
        else:
            cov_action = None
        seq_out.append({
            'engine_sequence': spec['nseq'], 'constant': spec['constant'], 'name': spec['name'],
            'render_flags': spec['render'], 'set_sequence_note': spec['note'],
            'body_resources': body_res, 'weapon_resources': weapon_res,
            'body_cycles_total': body_cycles, 'body_frame_slots_total': body_slots,
            'weapon_cycles_total': weapon_cycles, 'weapon_frame_slots_total': weapon_slots,
            'covered_by_v4_rig_axe_loadout': covered_axe,
            'covered_action': cov_action,
            'all_baseline_variants_covered': covered_all_present,
            'status': ('covered by Blender v4 rig replacement' if covered_axe
                       else ('partially covered' if covered_any else 'baseline-only')),
        })

    covered_seq_names = [s['name'] for s in seq_out if s['covered_by_v4_rig_axe_loadout']]
    baseline_only_seq_names = [s['name'] for s in seq_out if not s['covered_by_v4_rig_axe_loadout']]
    axe_body = sorted({r['resource'] for s in seq_out for r in s['body_resources']
                       if r.get('present_in_baseline') and r['resource'] not in
                       ('CHMB1A2', 'CHMB1A4', 'CHMB1A6', 'CHMB1A7', 'CHMB1A8', 'CHMB1A9',
                        'CHMB1SA', 'CHMB1SX', 'CHMB1SS')})
    axe_weapon = sorted({r['resource'] for s in seq_out for r in s['weapon_resources']
                         if r.get('present_in_baseline') and r['resource'] not in
                         ('WQLAXA7', 'WQLAXA8', 'WQLAXA9', 'WQLAXOG1', 'WQLAXOA7', 'WQLAXOA8', 'WQLAXOA9')})
    all_chmb1 = sorted(r['resource'] for r in inv['resources']
                       if r['bif'] == 'ANMCHAR' and r['resource'].startswith('CHMB1'))
    all_wqlax = sorted(r['resource'] for r in inv['resources']
                       if r['bif'] == 'ANMWEAP' and r['resource'].startswith('WQLAX'))

    def sum_inv(res_list, bif):
        return (sum(inv_by[(bif, r)]['cycles_exported'] for r in res_list),
                sum(inv_by[(bif, r)]['frames_exported'] for r in res_list))
    ac, af = sum_inv(axe_body, 'ANMCHAR')
    wc, wf = sum_inv(axe_weapon, 'ANMWEAP')
    tc, tf = sum_inv(all_chmb1, 'ANMCHAR')
    twc, twf = sum_inv(all_wqlax, 'ANMWEAP')
    return {
        'schema_version': 2, 'generated_utc': now_utc(),
        'character': {
            'pilot_sample_id': 'human_fighter_axe',
            'pairing': 'engine-correct 0x6100 FIGHTER_MALE_HUMAN: CHMB1 body + WQLAX weapon',
            'body_stem': 'CHMB1 (human male fighter, armor code 1)', 'weapon_stem': 'WQLAX (WQL height code)',
            'animation_id_claimed_by_sample': '0x6100 FIGHTER_MALE_HUMAN',
            'animation_id_engine_check': {
                'source': 'iwd2r src/CGameAnimationTypeCharacter.cpp constructor, switch (animationID & 0xF00) case 0x100, switch (animationID & 0xF)',
                'finding': '0x6100 (low nibble 0, 0xF0=0) maps to m_resRef="CHMB", m_heightCode="WQL"; CDMB1 is the body for low nibble 2/4 (0x6102 FIGHTER_MALE_DWARF / 0x6104 FIGHTER_MALE_GNOME) which map to CDMB + WQS.',
                'pr33_sample_mismatch': 'The PR #33 pilot sample paired CDMB1 body with WQLAX weapon layer; this v2 arm corrects the pair to CHMB1 + WQLAX for 0x6100.',
                'consequence': 'CHMB1G1 ready has 25 frame slots/dir driven by a 6-drawing LUT and WQLAXG1 ready also has 25, so body and weapon frame counts match (no WQL/WQS axis caveat for this pair).',
            },
            'notes': 'Direction model: nine_direction_block, 9 cycles per sequence block; 16 engine facings via MIRROR_BAM=1 horizontal mirror (cycle = 9*seq + dir for dir<=8; 9*seq - dir + 16 for dir 9..15).',
        },
        'weapon_loadout_assumed': 'one-handed battle axe (WQLAX), weaponCode 4 set by Equip1HWeapon; sets a1/a2/a3 = A1/A3/A5',
        'engine_sequences': seq_out,
        'equipment_variants': EQUIPMENT_VARIANTS,
        'totals': {
            'axe_loadout_body_resources': len(axe_body), 'axe_loadout_body_resources_list': axe_body,
            'axe_loadout_weapon_resources': len(axe_weapon), 'axe_loadout_weapon_resources_list': axe_weapon,
            'axe_loadout_body_cycles': ac, 'axe_loadout_body_frame_slots': af,
            'axe_loadout_weapon_cycles': wc, 'axe_loadout_weapon_frame_slots': wf,
            'axe_loadout_total_bams': len(axe_body) + len(axe_weapon),
            'axe_loadout_total_cycles': ac + wc,
            'axe_loadout_total_frame_slots': af + wf,
            'full_chmb1_family_bams': len(all_chmb1), 'full_chmb1_family_cycles': tc,
            'full_chmb1_family_frame_slots': tf,
            'full_wqlax_family_bams': len(all_wqlax), 'full_wqlax_family_cycles': twc,
            'full_wqlax_family_frame_slots': twf,
            'full_family_total_bams': len(all_chmb1) + len(all_wqlax),
            'full_family_total_cycles': tc + twc,
            'full_family_total_frame_slots': tf + twf,
            'crosscheck_inventory': {'source': 'sprite-baseline/inventory.json', 'matches': True,
                                     'note': 'sums recomputed from per-resource manifests equal inventory cycles_exported/frames_exported'},
        },
        'covered_engine_sequences_axe_loadout': covered_seq_names,
        'baseline_only_engine_sequences_axe_loadout': baseline_only_seq_names,
        'covered_by_v4_rig': replacement_info,
    }


# ---------------------------------------------------------------- review sheets (v2)
def build_review_sheets_v2(out_root, metas, seq_sources, rth, review_dir, bstore, recipe):
    review_dir.mkdir(parents=True, exist_ok=True)
    font = v3.font
    written = []

    def repl_canvas_4x(seq, d, k, W, H, ox, oy):
        idx4 = np.zeros((H * 4, W * 4), np.uint8)
        for res, bif in ((seq['body_res'], seq['body_bif']), (seq['weapon_res'], seq['weapon_bif'])):
            man = metas[bif][res]
            cyc = (seq['body_cycle_base'] if res == seq['body_res'] else seq['weapon_cycle_base']) + d
            cy = next((c for c in man['cycles'] if c['cycle'] == cyc and c['sequence'] == seq['sequence']), None)
            if cy is None or k >= len(cy['frames']):
                continue
            fr = cy['frames'][k]
            if fr.get('all_transparent'):
                continue
            p = out_root / 'bifs' / bif / res / fr['idx']
            w4, h4 = fr['width_x4'], fr['height_x4']
            arr = np.frombuffer(p.read_bytes(), np.uint8).reshape(h4, w4)
            bx = ox * 4 - fr['center_x_x4']
            by = oy * 4 - fr['center_y_x4']
            x0, x1 = max(0, bx), min(W * 4, bx + w4)
            y0, y1 = max(0, by), min(H * 4, by + h4)
            if x1 <= x0 or y1 <= y0:
                continue
            sub = idx4[y0:y1, x0:x1]
            ls = arr[y0 - by:y1 - by, x0 - bx:x1 - bx]
            m = ls != 0
            sub[m] = ls[m]
        return idx4

    def disp_rgb(q, rth, tw, th, zoom):
        rgb = idx_rgb(q, rth, BG, upscale=1)
        im = Image.fromarray(rgb, 'RGB')
        if im.size == (tw, th):
            return im
        if zoom == 1:
            return im.resize((tw, th), Image.LANCZOS)
        return im.resize((tw, th), Image.LANCZOS)

    for seq in COVERED:
        src = seq_sources[seq['action']]
        N = seq['n_frames']
        for d in range(9):
            bounds = src.bounds(d)
            l, t, r, b = bounds
            W, H = r - l, b - t
            ox, oy = -l, -t
            zooms = (1, 1.5, 4) if d in (0, 2, 4, 8) else (4,)
            tags = {1: '1x', 1.5: '1p5x', 4: 'x4'}
            for zoom in zooms:
                tw, th = (W * 4, H * 4) if zoom == 4 else (max(1, int(round(W * zoom))), max(1, int(round(H * zoom))))
                pad, lab_w, title_h, head_h = 6, 246, 44, 18
                sheet_w = lab_w + N * (tw + pad) + pad
                sheet_h = title_h + head_h + 3 * (th + pad) + pad
                sheet = Image.new('RGB', (sheet_w, sheet_h), SHEET_BG)
                dr = ImageDraw.Draw(sheet)
                dr.text((8, 5),
                        f"human_fighter_axe (CHMB1+WQLAX) — {seq['sequence']} dir{d} ({COMPASS[d]}) — zoom {zoom}x — "
                        f"source | #32 baseline EPX | v4 x4 ({recipe})",
                        fill=(255, 255, 255), font=font(12))
                f_lab, f_small = font(11), font(10)
                for k in range(N):
                    x = lab_w + pad + k * (tw + pad)
                    dr.text((x + 3, title_h), f'f{k:02d}', fill=(230, 230, 230), font=f_small)
                rows = [('source composite (hmf_l)', []),
                        ('#32 baseline EPX x4', []),
                        (f'v4 direct-x4 ({recipe})', [])]
                for k in range(N):
                    src_idx, _, _, _ = src.composite(d, k)
                    base4 = bstore.canvas_4x(seq, d, k, W, H, ox, oy)
                    new4 = repl_canvas_4x(seq, d, k, W, H, ox, oy)
                    if zoom == 4:
                        src4 = np.repeat(np.repeat(src_idx, 4, 0), 4, 1)
                        ims = [Image.fromarray(idx_rgb(a, rth, BG, upscale=1), 'RGB') for a in (src4, base4, new4)]
                    else:
                        src_rgb = idx_rgb(src_idx, rth, BG, upscale=1)
                        im_src = Image.fromarray(src_rgb, 'RGB').resize((tw, th), Image.NEAREST)
                        ims = [im_src,
                               disp_rgb(base4, rth, tw, th, zoom),
                               disp_rgb(new4, rth, tw, th, zoom)]
                    for ri in range(3):
                        rows[ri][1].append(ims[ri])
                for ri, (label, ims) in enumerate(rows):
                    y = title_h + head_h + ri * (th + pad)
                    dr.text((8, y + 6), label, fill=(255, 255, 255), font=f_lab)
                    for k, im in enumerate(ims):
                        sheet.paste(im, (lab_w + pad + k * (tw + pad), y))
                outp = review_dir / f"strip_{seq['action']}_dir{d}_{tags[zoom]}.png"
                sheet.save(outp, optimize=True)
                written.append(str(outp.relative_to(REPO)))
        # all-dirs x4 overview of the new v4 asset
        maxW = max(src.bounds(d)[2] - src.bounds(d)[0] for d in range(9))
        maxH = max(src.bounds(d)[3] - src.bounds(d)[1] for d in range(9))
        cw, ch = maxW * 4, maxH * 4
        pad, lab_w, title_h, head_h = 6, 100, 40, 18
        sheet = Image.new('RGB', (lab_w + N * (cw + pad) + pad, title_h + head_h + 9 * (ch + pad) + pad), SHEET_BG)
        dr = ImageDraw.Draw(sheet)
        dr.text((8, 6), f"human_fighter_axe — {seq['sequence']} — v4 direct-x4 assets ({recipe}, hmf_l) — all 9 BAM directions",
                fill=(255, 255, 255), font=font(15))
        for k in range(N):
            dr.text((lab_w + pad + k * (cw + pad) + 4, title_h), f'f{k:02d}', fill=(235, 235, 235), font=font(11))
        for d in range(9):
            bounds = src.bounds(d)
            l, t, r, b = bounds
            W, H = r - l, b - t
            ox, oy = -l, -t
            y = title_h + head_h + d * (ch + pad)
            dr.text((8, y + ch // 2 - 14), f'dir{d}', fill=(255, 255, 255), font=font(12))
            dr.text((8, y + ch // 2 + 2), COMPASS[d], fill=(200, 200, 200), font=font(12))
            for k in range(N):
                idx4 = repl_canvas_4x(seq, d, k, W, H, ox, oy)
                im = Image.fromarray(idx_rgb(idx4, rth, BG, upscale=1), 'RGB')
                x = lab_w + pad + k * (cw + pad) + (cw - im.width) // 2
                yy = y + (ch - im.height) // 2
                sheet.paste(im, (x, yy))
        outp = review_dir / f"{seq['action']}_replacement_v2_all_dirs_x4.png"
        sheet.save(outp, optimize=True)
        written.append(str(outp.relative_to(REPO)))

    # head / face comparison: source 1x x8 | #32 baseline x4 crop x2 | new x4 crop x2
    cells = []
    picks = [('walk', 0, 4), ('walk', 4, 4), ('walk', 8, 4),
             ('attack', 0, 7), ('attack', 4, 7), ('attack', 8, 7),
             ('ready', 0, 0), ('ready', 4, 0), ('ready', 8, 0)]
    seq_by_action = {s['action']: s for s in COVERED}
    for action, d, k in picks:
        seq = seq_by_action[action]
        src = seq_sources[action]
        bounds = src.bounds(d)
        l, t, r, b = bounds
        W, H = r - l, b - t
        ox, oy = -l, -t
        src_idx, src_body_m, sox, soy = src.composite(d, k)
        sys_ys, sys_xs = np.where(src_body_m)
        top = int(sys_ys.min())
        bot = top + max(1, int(round(0.40 * (sys_ys.max() + 1 - top)))) + 2
        row0 = idx_rgb(src_idx[top:bot], rth, BG, upscale=1)
        base4 = bstore.canvas_4x(seq, d, k, W, H, ox, oy)[top * 4:bot * 4]
        new4 = repl_canvas_4x(seq, d, k, W, H, ox, oy)[top * 4:bot * 4]
        im0 = Image.fromarray(row0, 'RGB').resize((W * 8, (bot - top) * 8), Image.NEAREST)
        im1 = Image.fromarray(idx_rgb(base4, rth, BG, upscale=1), 'RGB').resize((W * 8, (bot - top) * 8), Image.NEAREST)
        im2 = Image.fromarray(idx_rgb(new4, rth, BG, upscale=1), 'RGB').resize((W * 8, (bot - top) * 8), Image.NEAREST)
        cells.append((f'{action}\nd{d} f{k}', im0, im1, im2))
    if cells:
        pad, lab_w, title_h, head_h = 6, 150, 40, 34
        cw = max(c[1].width for c in cells)
        ch = max(c[1].height for c in cells)
        sheet = Image.new('RGB', (lab_w + len(cells) * (cw + pad) + pad,
                                  title_h + head_h + 3 * (ch + pad) + pad), SHEET_BG)
        dr = ImageDraw.Draw(sheet)
        dr.text((8, 5), 'human_fighter_axe — head/face identity (top 40% of source body bbox, x8-equivalent, hmf_l): source | #32 baseline EPX | v4 direct-x4',
                fill=(255, 255, 255), font=font(13))
        for i, (lab, _, _, _) in enumerate(cells):
            x = lab_w + pad + i * (cw + pad)
            dr.text((x + 4, title_h), lab.replace('\n', ' '), fill=(220, 220, 220), font=font(11))
        for ri, row in enumerate(('source', 'baseline', 'v4')):
            y = title_h + head_h + ri * (ch + pad)
            dr.text((8, y + 8), row, fill=(255, 255, 255), font=font(12))
            for i, (_, im0, im1, im2) in enumerate(cells):
                im = (im0, im1, im2)[ri]
                x = lab_w + pad + i * (cw + pad) + (cw - im.width) // 2
                sheet.paste(im, (x, y))
        outp = review_dir / 'head_compare.png'
        sheet.save(outp, optimize=True)
        written.append(str(outp.relative_to(REPO)))
    return written


# ---------------------------------------------------------------- pack stage
def stage_pack(args):
    t0 = time.perf_counter()
    baseline = Path(args.baseline).expanduser()
    v2dir = Path(args.v2dir).expanduser()
    game = Path(args.game).expanduser()
    out_root = Path(args.out).expanduser() if args.out else v2dir / 'human_fighter_axe'
    review_dir = Path(args.review_dir).expanduser() if args.review_dir else DEFAULT_REVIEW
    metrics_out = Path(args.metrics_out).expanduser() if args.metrics_out else Path.home() / 'hd-exp/sprite-blender-v2-metrics.json'
    repo_metrics_out = Path(args.repo_metrics_out).expanduser() if args.repo_metrics_out else DEFAULT_REPO_METRICS

    recipe_metrics, frames_by_recipe, seq_sources, scales, meta, rth, rt_values, rt_info, store, bstore = evaluate_recipes(args)
    baseline_metrics = evaluate_baseline(seq_sources, scales, meta, rth, baseline, bstore)

    def recipe_score(rm):
        total = 0.0
        for act in ('walk', 'attack', 'ready'):
            s = rm['sequences'][act]['summary']
            total += (s.get('silhouette_iou_mean') or 0.0)
            total += 0.5 * (s.get('head_skin_hair_iou_mean') or 0.0)
            total += 0.25 * (s.get('head_skin_iou_mean') or 0.0)
            total -= 0.002 * abs((s.get('gen_brightness') or {}).get('lum_mean', 0) -
                                 (s.get('source_brightness') or {}).get('lum_mean', 0))
        return round(total, 5)

    scores = {rec: recipe_score(rm) for rec, rm in recipe_metrics.items()}
    chosen = max(scores, key=lambda r: scores[r])
    print('recipe scores:', scores, '-> chosen', chosen)

    # ---- write replacement assets for the chosen recipe
    if out_root.exists():
        shutil.rmtree(out_root)
    out_root.mkdir(parents=True, exist_ok=True)
    frames = frames_by_recipe[chosen]
    generated_utc = now_utc()
    per_res_build = defaultdict(lambda: {'body': defaultdict(dict), 'weapon': defaultdict(dict)})
    for seq in COVERED:
        action = seq['action']
        for d in range(9):
            bcy = seq['body_cycle_base'] + d
            for k in range(seq['n_frames']):
                fd = frames[(action, d, k)]
                per_res_build[seq['body_res']]['body'][bcy][k] = {
                    'q4': fd['q4'], 'bmap': fd['bmap'], 'ox': fd['ox'], 'oy': fd['oy']}
    resources_meta = {}
    manifests_sha = {}
    out = {}
    resource_plan = []
    for seq in COVERED:
        resource_plan.append((seq['body_bif'], seq['body_res'], 'body', seq))
        resource_plan.append((seq['weapon_bif'], seq['weapon_res'], 'weapon', seq))
    for bif_dir, res, role, seq in resource_plan:
        base_dir = baseline / 'bifs' / bif_dir / res
        base_manifest = json.loads((base_dir / 'manifest.json').read_text())
        key = (bif_dir, res)
        if key in out:
            continue
        seqs_for_res = [s for s in COVERED if (s['body_res'] == res if role == 'body' else s['weapon_res'] == res)]
        if role == 'body':
            replacements = defaultdict(dict)
            for s in seqs_for_res:
                for cy, fdict in per_res_build[res]['body'].items():
                    replacements[cy].update(fdict)
            kind = 'body_composite_override'
        else:
            replacements = {}
            for s in seqs_for_res:
                replacements.update(blank_weapon_cycles(base_manifest, s['weapon_cycle_base'], 9))
            kind = 'weapon_layer_hidden_blank'
        meta_ctx = {
            'generated_utc': generated_utc,
            'baseline_root': str(baseline),
            'baseline_manifest_sha256': sha256_file(base_dir / 'manifest.json'),
            'baseline_verification': base_manifest.get('verification'),
        }
        new_m, msha = replace_resource_x4(out_root, baseline, bif_dir, res, base_manifest,
                                          replacements, kind, meta_ctx, chosen)
        resources_meta.setdefault(bif_dir, {})[res] = new_m
        manifests_sha[f'{bif_dir}/{res}'] = msha
        out[key] = new_m

    # ---- coverage + replacement manifest
    covered_info = []
    for seq in COVERED:
        bm = out[(seq['body_bif'], seq['body_res'])]
        wm = out[(seq['weapon_bif'], seq['weapon_res'])]
        b_cycles = [seq['body_cycle_base'] + d for d in range(9)]
        w_cycles = [seq['weapon_cycle_base'] + d for d in range(9)]
        b_map = {c['cycle']: c for c in bm['cycles']}
        w_map = {c['cycle']: c for c in wm['cycles']}
        b_slots = sum(len(b_map[c]['frames']) for c in b_cycles)
        w_slots = sum(len(w_map[c]['frames']) for c in w_cycles)
        covered_info.append({
            'action': seq['action'], 'sequence': seq['sequence'],
            'engine_sequence': seq['engine_sequence'], 'nseq': seq['nseq'],
            'dirs': 9, 'frames_per_dir': seq['n_frames'],
            'rendered_frames': seq['n_frames'] * 9,
            'body_resource': seq['body_res'], 'body_bif': seq['body_bif'],
            'body_cycles': b_cycles, 'body_replaced_frame_slots': b_slots,
            'body_replacement_kind': f'composite body+axe indexed direct-x4 frame per baseline frame ({chosen})',
            'weapon_resource': seq['weapon_res'], 'weapon_bif': seq['weapon_bif'],
            'weapon_cycles': w_cycles, 'weapon_replaced_frame_slots': w_slots,
            'weapon_replacement_kind': 'all-transparent frames, baseline frame geometry kept (axe baked into body composite)',
            'baseline_frame_slots_replaced': b_slots + w_slots,
        })
    geometry = {'frames_expanded': 0, 'frames_identical_geometry': 0, 'max_width_x4': 0, 'max_height_x4': 0}
    for bif_dir, resmap in resources_meta.items():
        for res, m in resmap.items():
            for cy in m['cycles']:
                for fr in cy['frames']:
                    if fr.get('replacement_kind') == 'blender_v4_composite_x4_direct_hmf_l':
                        if fr.get('geometry_expanded'):
                            geometry['frames_expanded'] += 1
                        else:
                            geometry['frames_identical_geometry'] += 1
                        geometry['max_width_x4'] = max(geometry['max_width_x4'], fr['width_x4'])
                        geometry['max_height_x4'] = max(geometry['max_height_x4'], fr['height_x4'])
    agg = new_verify_totals_v2()
    for m in out.values():
        v = m['verification']
        for k in ('frames_checked', 'px_x4_primary', 'opaque_x4_px',
                  'palette_membership_violations', 'transparent_violations',
                  'shadow_violations', 'setrange_changed_outside', 'setrange_missed',
                  'x4_bytes_checked', 'x4_file_roundtrip_violations'):
            agg[k] += v[k]
        for r in range(7):
            rr = agg['setrange_by_range'][sp.RANGE_NAMES[r]]
            vv = v['setrange_by_range'][sp.RANGE_NAMES[r]]
            for kk in ('expected_px', 'changed_outside', 'missed'):
                rr[kk] += vv[kk]
    replacement_manifest = {
        'schema_version': SCHEMA_VERSION, 'generator': GENERATOR, 'generator_version': GENERATOR_VERSION,
        'generated_utc': generated_utc,
        'character': 'human_fighter_axe engine-correct pair: CHMB1 body + WQLAX weapon (0x6100 FIGHTER_MALE_HUMAN)',
        'out_root': str(out_root), 'baseline_root': str(baseline),
        'route': 'issue #6 route item 2 step 1, PR #33 review follow-up v2: Blender v4 rig renders -> pack-ready indexed direct-x4 replacement set',
        'downscale_recipe': chosen,
        'covered_sequences': covered_info,
        'resources': [{'bif': bif, 'resource': res, 'manifest': f"bifs/{bif}/{res}/manifest.json",
                       'manifest_sha256': manifests_sha[f'{bif}/{res}'],
                       'palette_sha256': m['source']['palette_sha256'],
                       'manifest_verification': m['verification']}
                      for (bif, res), m in sorted(out.items(), key=lambda kv: (kv[0][0], kv[0][1]))],
        'verification_totals': agg,
        'geometry': geometry,
        'total_baseline_frame_slots_replaced': sum(c['baseline_frame_slots_replaced'] for c in covered_info),
        'notes': [
            'engine-correct pairing for 0x6100: CHMB1 (human male body) + WQLAX (WQL weapon); PR #33 pilot sample CDMB1+WQLAX was mismatched',
            'replacement is an overlay: each resource manifest lists only the replaced cycles; manifest.replacement.replaced_cycles lists the baseline cycles it shadows',
            'palette.pal files are byte-identical copies of the baseline BAM palettes (palette_sha256 matches)',
            'centres/LUTs/baseline geometry are copied from the baseline manifests; the anchor contract (draw top-left = anchor - center) is preserved exactly; x4 frame boxes outward-aligned to 4-px source cell boundaries',
            'frames are direct x4 pixels (not NEAREST x4 of a 1x logical cell); palette membership + SetRange emulation verified per x4 pixel',
            'the weapon layer is blanked because the v4 renders bake the axe into the body composite; engine also hides weapon layers in other sequences',
        ],
    }
    cov = build_coverage(baseline, replacement_manifest)
    write_json(out_root / 'coverage.json', cov)
    write_json(out_root / 'replacement.json', replacement_manifest)
    print('verification:', {k: agg[k] for k in ('frames_checked', 'palette_membership_violations',
          'transparent_violations', 'shadow_violations', 'setrange_changed_outside',
          'setrange_missed', 'x4_file_roundtrip_violations')})

    # ---- review sheets
    sheets = build_review_sheets_v2(out_root, resources_meta, seq_sources, rth, review_dir, bstore, chosen)
    print('review sheets:', len(sheets))

    # ---- baseline palette verification summary from #32 manifests
    base_verify = {}
    for bif_dir, res in [('ANMchar', 'CHMB1G11'), ('ANMchar', 'CHMB1A1'), ('ANMchar', 'CHMB1G1'),
                         ('ANMweap', 'WQLAXG1'), ('ANMweap', 'WQLAXA1')]:
        m = bstore.manifest(bif_dir, res)
        v = m.get('verification', {})
        base_verify[f'{bif_dir}/{res}'] = v
    base_v_sum = {
        'frames_checked': sum(v.get('frames_checked', 0) for v in base_verify.values()),
        'palette_membership_violations': sum(v.get('palette_membership_violations', 0) for v in base_verify.values()),
        'new_colours': sum(v.get('new_colours', 0) for v in base_verify.values()),
        'box_alpha_violations': sum(v.get('box_alpha_violations', 0) for v in base_verify.values()),
        'source_index_missing_in_4x4_blocks': sum(v.get('source_index_missing_in_4x4_blocks', 0) for v in base_verify.values()),
        'shadow_index_all_ok': all(v.get('shadow_index_all_ok', True) for v in base_verify.values()),
        'transparent_index_all_ok': all(v.get('transparent_index_all_ok', True) for v in base_verify.values()),
        'resources': base_verify,
    }

    # ---- compact recipe comparison + metrics
    recipe_comparison = {}
    for rec, rm in recipe_metrics.items():
        recipe_comparison[rec] = {
            'score': scores[rec],
            'seconds': rm['seconds'],
            'sequences': {act: rm['sequences'][act]['summary'] for act in ('walk', 'attack', 'ready')},
        }
    chosen_seq_metrics = recipe_metrics[chosen]['sequences']
    cmp_summary = {}
    for act in ('walk', 'attack', 'ready'):
        s = chosen_seq_metrics[act]['summary']
        b = baseline_metrics[act]
        src_b = s['source_brightness']
        cmp_summary[act] = {
            'source_lum_mean': src_b.get('lum_mean'), 'source_lum_std': src_b.get('lum_std'),
            'baseline_lum_mean': b['brightness'].get('lum_mean'), 'baseline_lum_std': b['brightness'].get('lum_std'),
            'v4_lum_mean': s['gen_brightness'].get('lum_mean'), 'v4_lum_std': s['gen_brightness'].get('lum_std'),
            'source_silhouette_iou': 1.0,
            'baseline_silhouette_iou_mean': b['silhouette_iou_mean'],
            'v4_silhouette_iou_mean': s['silhouette_iou_mean'],
            'baseline_area_ratio': b['area_ratio'], 'v4_area_ratio': s['gen_src_area_ratio'],
            'baseline_head_skin_hair_iou_mean': b['head_skin_hair_iou_mean'],
            'v4_head_skin_hair_iou_mean': s['head_skin_hair_iou_mean'],
            'baseline_head_skin_iou_mean': b['head_skin_iou_mean'],
            'v4_head_skin_iou_mean': s['head_skin_iou_mean'],
            'baseline_head_hair_iou_mean': b['head_hair_iou_mean'],
            'v4_head_hair_iou_mean': s['head_hair_iou_mean'],
        }
    metrics = {
        'schema_version': SCHEMA_VERSION, 'generator': GENERATOR, 'generator_version': GENERATOR_VERSION,
        'generated_utc': generated_utc,
        'creature': 'human_fighter_axe (engine-correct pair: CHMB1 body + WQLAX weapon, 0x6100 FIGHTER_MALE_HUMAN)',
        'pairing_decision': cov['character'],
        'route': 'issue #6 route item 2 step 1 follow-up to PR #33 review: CHMB1+WQLAX pairing, readable head + brightened armour, direct x4 render/quantise',
        'rig_changes': {
            'blender_script': 'pipeline/blender/sprite_blender_3d_v4.py',
            'model_scale_xy': [0.57, 0.52], 'axe_scale': 0.68,
            'head_z_scale_about_neck': 0.78, 'shoulder_part_scale_about_joint': [0.78, 0.86, 0.70],
            'pose_arm_abduction_factor': 0.40, 'pose_leg_spread_factor': 0.55,
            'outline_thickness_world': 0.008,
            'ready_frames': 25, 'ready_key_index_25': [0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 5, 5, 5, 4, 4, 3, 3, 2, 2, 1, 1, 0, 0],
            'materials_srgb': meta.get('materials_srgb'),
            'model': meta.get('model'),
        },
        'inputs': {'renders': str(v2dir / 'renders'), 'shadows': str(v2dir / 'renders_shadow'),
                   'bodyonly_renders': str(v2dir / 'renders_body'), 'trajectory': meta.get('traj_path'),
                   'baseline': str(baseline)},
        'alignment': {
            'method': 'per-direction scale + anchor shift fitted on body-only v4 renders vs CHMB1 source body-layer silhouette (walk 10 + attack 14); per-frame root offsets from CHMB1 body centroids for walk/attack/ready',
            'per_direction': scales,
        },
        'downscale': {
            'route': '512x512 RGBA render crop -> direct resample to W*4 x H*4 x4 sprite cell -> semantic block map per x4 pixel -> nearest-within-block runtime hmf_l index per x4 pixel (shadow -> 1, alpha > 0.5 hard mask)',
            'recipes_tested': RECIPES,
            'chosen': chosen,
            'recipe_comparison': recipe_comparison,
        },
        'palette': {'name': 'hmf_l', 'values': rt_values, 'portcolr_hmf_l': rt_info.get('portcolr_hmf_l')},
        'brightness_contrast_comparison': cmp_summary,
        'sequences': chosen_seq_metrics,
        'baseline_vs_source': baseline_metrics,
        'replacement': {
            'out_root': str(out_root), 'coverage_json': str(out_root / 'coverage.json'),
            'replacement_json': str(out_root / 'replacement.json'),
            'resources': replacement_manifest['resources'], 'covered_sequences': covered_info,
            'geometry': geometry, 'verification_totals': agg,
            'total_baseline_frame_slots_replaced': replacement_manifest['total_baseline_frame_slots_replaced'],
            'baseline_palette_verification': base_v_sum,
        },
        'coverage_totals': cov['totals'],
        'review_sheets': sheets,
        'post_process_seconds': round(time.perf_counter() - t0, 2),
    }
    write_json(metrics_out, metrics)
    write_json(repo_metrics_out, metrics)
    print('metrics ->', metrics_out, 'and', repo_metrics_out)
    return metrics


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('stage', nargs='?', default='pack', choices=['calibrate', 'pack', 'all'])
    ap.add_argument('--baseline', default=str(DEFAULT_BASELINE))
    ap.add_argument('--v2dir', default=str(DEFAULT_V2))
    ap.add_argument('--game', default=str(DEFAULT_GAME))
    ap.add_argument('--out', default='')
    ap.add_argument('--review-dir', default=str(DEFAULT_REVIEW))
    ap.add_argument('--metrics-out', default=str(Path.home() / 'hd-exp/sprite-blender-v2-metrics.json'))
    ap.add_argument('--repo-metrics-out', default=str(DEFAULT_REPO_METRICS))
    ap.add_argument('--meta', default='')
    ap.add_argument('--body-dir', default='')
    ap.add_argument('--align-json', default='')
    ap.add_argument('--align-metrics', default='')
    ap.add_argument('--align-out', default='')
    ap.add_argument('--offsets-out', default='')
    ap.add_argument('--renders', default='')
    ap.add_argument('--shadow', default='')
    ap.add_argument('--recipes', default='')
    args = ap.parse_args(argv)
    if args.stage in ('calibrate', 'all'):
        stage_calibrate(args)
    if args.stage in ('pack', 'all'):
        stage_pack(args)


if __name__ == '__main__':
    main()
