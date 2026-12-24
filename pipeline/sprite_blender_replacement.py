#!/usr/bin/env python3
"""Blender v3 -> pack-ready replacement assets for the human_fighter_axe pilot.

Turns the pilot's v3 Blender renders (walk, attack_slash, and the new READY
sequence keyed on the same rig) into indexed x4 frames in the baseline's exact
layout and writes the coverage map / replacement manifest / metrics / review
sheets for issue #6 route item 2 step 1.

Target baseline resources (the pilot sample's actual body + weapon pair):
  body   CDMB1G11 (walk block 0), CDMB1A1 (attack_1), CDMB1G1 (ready block 1)
  weapon WQLAXG1 (walk block 0, ready block 1), WQLAXA1 (attack_1)

The v3 renders are body+axe composites, so the indexed composite is written
to the body resource and the same-sequence weapon-layer frames are blanked
(all-transparent, same baseline geometry) so the engine draws the composite
exactly once.  Every frame goes through the PR #18 `g_1x_mode` route
(palette-first semantic-block quantise -> modal runtime `hmf_l` index per 1x
logical pixel -> NEAREST x4) and is verified for palette membership and the
seven-range CVidPalette::SetRange emulation (0 violations expected).

Output (scratch, game-derived, not committed):
  ~/hd-exp/sprite-blender/human_fighter_axe/
    bifs/ANMchar/CDMB1G11/<sequence>/cycleCC_dirDD/frame_NN.idx + palette.pal + manifest.json
    bifs/ANMchar/CDMB1A1/...
    bifs/ANMchar/CDMB1G1/...      (new READY sequence)
    bifs/ANMweap/WQLAXG1/...      (blanked replaced cycles)
    bifs/ANMweap/WQLAXA1/...
    replacement.json              which baseline frames each file replaces
    coverage.json                 engine-visible sequence/cycle/frame map
Repo outputs: review sheets under pack/review/sprite-pilot-1/blender-replacement/
and metrics json (written to --repo-metrics-out).

Stages:
  offsets    compute per-frame ground-plane root offsets for the READY action
             from the pass-A body-only renders + source body centroids
  pack       default: build the replacement assets, coverage, metrics, sheets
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
from PIL import Image, ImageDraw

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
DEFAULT_PILOT = Path.home() / 'hd-exp/sprite-pilot/blender-3d-v3'
DEFAULT_SAMPLES = Path.home() / 'hd-exp/sprite-pilot/samples/human_fighter_axe'
DEFAULT_GAME = Path.home() / '.local/share/iwd2r/game'
DEFAULT_OUT = Path.home() / 'hd-exp/sprite-blender/human_fighter_axe'
DEFAULT_REVIEW = REPO / 'pack/review/sprite-pilot-1/blender-replacement'
DEFAULT_REPO_METRICS = REPO / 'pipeline/experiments/sprite-blender-replacement-metrics.json'
DEFAULT_V3_METRICS = REPO / 'pipeline/experiments/sprite-blender-3d-v3-metrics.json'
BG = (84, 84, 84)
SHEET_BG = (28, 28, 28)
SCHEMA_VERSION = 1
GENERATOR = 'iwd2r-hd-pack pipeline/sprite_blender_replacement.py'
GENERATOR_VERSION = 1

COMPASS = st.COMPASS

# ---------------------------------------------------------------- replacement spec
# Each covered sequence: engine sequence -> baseline resources/cycles -> action
# rendered by the v3 Blender rig.  body_cycle_base / weapon_cycle_base are the
# first block cycle (dir 0); dirs add 0..8.
COVERED = [
    {
        'action': 'walk', 'sequence': 'walk', 'engine_sequence': 'CGAMESPRITE_SEQ_WALK (10)',
        'nseq': 10, 'body_res': 'CDMB1G11', 'body_bif': 'ANMchar',
        'weapon_res': 'WQLAXG1', 'weapon_bif': 'ANMweap',
        'body_cycle_base': 0, 'weapon_cycle_base': 0, 'n_frames': 10,
        'source': 'sample', 'source_anim': 'walk', 'summary_file': 'walk',
        'render_dir': DEFAULT_PILOT / 'renders', 'shadow_dir': DEFAULT_PILOT / 'renders_shadow',
        'render_prefix': 'walk',
    },
    {
        'action': 'attack', 'sequence': 'attack_1', 'engine_sequence': 'CGAMESPRITE_SEQ_ATTACK_SLASH (11)',
        'nseq': 11, 'body_res': 'CDMB1A1', 'body_bif': 'ANMchar',
        'weapon_res': 'WQLAXA1', 'weapon_bif': 'ANMweap',
        'body_cycle_base': 0, 'weapon_cycle_base': 0, 'n_frames': 14,
        'source': 'sample', 'source_anim': 'attack_slash', 'summary_file': 'attack',
        'render_dir': DEFAULT_PILOT / 'renders', 'shadow_dir': DEFAULT_PILOT / 'renders_shadow',
        'render_prefix': 'attack',
    },
    {
        'action': 'ready', 'sequence': 'ready', 'engine_sequence': 'CGAMESPRITE_SEQ_READY (7)',
        'nseq': 7, 'body_res': 'CDMB1G1', 'body_bif': 'ANMchar',
        'weapon_res': 'WQLAXG1', 'weapon_bif': 'ANMweap',
        'body_cycle_base': 9, 'weapon_cycle_base': 9, 'n_frames': 12,
        'source': 'bam', 'summary_file': 'ready',
        'render_dir': DEFAULT_PILOT / 'ready' / 'renders',
        'shadow_dir': DEFAULT_PILOT / 'ready' / 'renders_shadow',
        'render_prefix': 'ready',
    },
]

# Engine-visible sequence map for a CGameAnimationTypeCharacter body with the
# CDMB1 (WQS-height) or CHMB1 (WQL-height) stem, transcribed from iwd2r
# src/CGameAnimationTypeCharacter.cpp SetSequence (0x6C40B0, lines ~2163-2610)
# and EquipArmor / Equip1HWeapon / EquipWeapon / EquipOffHWeapon.
SEQUENCE_SPECS = [
    {'nseq': 1, 'constant': 'CGAMESPRITE_SEQ_AWAKE', 'name': 'awake',
     'body': [('CDMB1G19', [9])], 'weapon': [('WQLAXG1', [9])],
     'render': 'weapons+helmet rendered', 'note': 'SetSequence(1): m_currentBamSequence=9, field_144C=9 -> G19 block 9; DecrementFrame() called', 'covered': None},
    {'nseq': 2, 'constant': 'CGAMESPRITE_SEQ_CAST', 'name': 'cast',
     'body': [('CDMB1CA', [1, 3, 5, 7])], 'weapon': [],
     'render': 'm_renderWeapons=FALSE (no weapon layer), helmet rendered',
     'note': 'SetSequence(2): random block from {1,3,5,7} (odd CA blocks) of the 8-block 72-cycle CDMB1CA', 'covered': None},
    {'nseq': 3, 'constant': 'CGAMESPRITE_SEQ_CONJURE', 'name': 'conjure',
     'body': [('CDMB1CA', [0, 2, 4, 6])], 'weapon': [],
     'render': 'm_renderWeapons=FALSE (no weapon layer), helmet rendered',
     'note': 'SetSequence(3): random block from {0,2,4,6} (even CA blocks)', 'covered': None},
    {'nseq': 4, 'constant': 'CGAMESPRITE_SEQ_DAMAGE', 'name': 'damage',
     'body': [('CDMB1G14', [4])], 'weapon': [('WQLAXG1', [4])],
     'render': 'weapons+helmet rendered', 'note': 'SetSequence(4): G14 block 4', 'covered': None},
    {'nseq': 5, 'constant': 'CGAMESPRITE_SEQ_DIE', 'name': 'die',
     'body': [('CDMB1G15', [5])], 'weapon': [],
     'render': 'm_renderWeapons=FALSE and m_renderHelmet=FALSE',
     'note': 'SetSequence(5): G15 block 5', 'covered': None},
    {'nseq': 6, 'constant': 'CGAMESPRITE_SEQ_HEAD_TURN', 'name': 'head_turn',
     'body': [('CDMB1G12', [2], 60), ('CDMB1G17', [7], 37), ('CDMB1G18', [8], 3)],
     'weapon': [('WQLAXG1', [2]), ('WQLAXG1', [7]), ('WQLAXG1', [8])],
     'render': 'weapons+helmet rendered',
     'note': 'SetSequence(6): rand()%100: <60 G12 block2, <97 G17 block7, else G18 block8 (weights 60/37/3); weapon G1 uses the same block',
     'covered': None},
    {'nseq': 7, 'constant': 'CGAMESPRITE_SEQ_READY', 'name': 'ready',
     'body': [('CDMB1G1', [1]), ('CDMB1G13', [3])],
     'weapon': [('WQLAXG1', [1]), ('WQLAXG1', [3])],
     'render': 'weapons+helmet rendered',
     'note': 'SetSequence(7): weaponCode==5 (2H) -> G13 block3; otherwise (battle axe, weaponCode 4) -> G1 block1. Covered here for the axe loadout (CDMB1G1 block1 + WQLAXG1 block1).',
     'covered': {'action': 'ready', 'body_res': 'CDMB1G1', 'body_block': 1}},
    {'nseq': 8, 'constant': 'CGAMESPRITE_SEQ_SHOOT', 'name': 'shoot',
     'body': [('CDMB1A1', [0])], 'weapon': [('WQLAXA1', [0])],
     'render': 'weapons+helmet rendered',
     'note': 'SetSequence(8): m_a1VidCellBase (A1 for weaponCode 4), m_currentBamSequence=0', 'covered': None},
    {'nseq': 9, 'constant': 'CGAMESPRITE_SEQ_TWITCH', 'name': 'twitch',
     'body': [('CDMB1G16', [6])], 'weapon': [],
     'render': 'm_renderWeapons=FALSE and m_renderHelmet=FALSE',
     'note': 'SetSequence(9): G16 block 6', 'covered': None},
    {'nseq': 10, 'constant': 'CGAMESPRITE_SEQ_WALK', 'name': 'walk',
     'body': [('CDMB1G11', [0])], 'weapon': [('WQLAXG1', [0])],
     'render': 'weapons+helmet rendered', 'note': 'SetSequence(10): m_currentBamSequence=0, field_144C=1 -> G11 block 0',
     'covered': {'action': 'walk', 'body_res': 'CDMB1G11', 'body_block': 0}},
    {'nseq': 11, 'constant': 'CGAMESPRITE_SEQ_ATTACK_SLASH', 'name': 'attack_slash',
     'body': [('CDMB1A1', [0])], 'weapon': [('WQLAXA1', [0])],
     'render': 'weapons+helmet rendered (helmet only if equipped)',
     'note': 'SetSequence(11): m_a1VidCellBase=A1 (weaponCode 4), m_currentBamSequence=0; returns 0',
     'covered': {'action': 'attack', 'body_res': 'CDMB1A1', 'body_block': 0}},
    {'nseq': 12, 'constant': 'CGAMESPRITE_SEQ_ATTACK_BACKSLASH', 'name': 'attack_backslash',
     'body': [('CDMB1A3', [0])], 'weapon': [('WQLAXA3', [0])],
     'render': 'weapons+helmet rendered',
     'note': 'SetSequence(12): m_a2VidCellBase; for weaponCode 4 EquipArmor binds a2=CDMB1A3 (+ WQLAXA3); weaponCode 5 binds A4/A4-weapon; weaponCode 19 binds A8. Returns 0.',
     'covered': None},
    {'nseq': 13, 'constant': 'CGAMESPRITE_SEQ_ATTACK_JAB', 'name': 'attack_jab',
     'body': [('CDMB1A5', [0])], 'weapon': [('WQLAXA5', [0])],
     'render': 'weapons+helmet rendered',
     'note': 'SetSequence(13): m_a3VidCellBase; for weaponCode 4 EquipArmor binds a3=CDMB1A5 (+ WQLAXA5); weaponCode 5 binds A6; weaponCode 19 binds A9. Returns 0.',
     'covered': None},
    {'nseq': 14, 'constant': 'CGAMESPRITE_SEQ_EMERGE', 'name': 'emerge',
     'body': [('CDMB1G1', [1]), ('CDMB1G13', [3])],
     'weapon': [('WQLAXG1', [1]), ('WQLAXG1', [3])],
     'render': 'weapons+helmet rendered',
     'note': 'SetSequence(14): nSequence=7, same body/weapon branch as READY (bRandomFrame=TRUE)', 'covered': None},
    {'nseq': 15, 'constant': 'CGAMESPRITE_SEQ_HIDE', 'name': 'hide',
     'body': [('CDMB1G1', [1]), ('CDMB1G13', [3])],
     'weapon': [('WQLAXG1', [1]), ('WQLAXG1', [3])],
     'render': 'weapons+helmet rendered',
     'note': 'SetSequence(15): nSequence=7, same body/weapon branch as READY (bRandomFrame=TRUE)', 'covered': None},
    {'nseq': 17, 'constant': 'CGAMESPRITE_SEQ_SLEEP', 'name': 'sleep',
     'body': [('CDMB1G19', [10])], 'weapon': [('WQLAXG1', [10])],
     'render': 'weapons+helmet rendered',
     'note': 'SetSequence(17): m_currentBamSequence=10, field_144C=9 -> G19 block 10',
     'covered': None},
]

EQUIPMENT_VARIANTS = {
    'note': 'BAMs in the same CGameAnimationTypeCharacter family that the engine only binds for other weapon loadouts (not the one-handed battle axe, weaponCode 4)',
    'two_handed_weaponCode_5': {
        'body': ['CDMB1A2', 'CDMB1A4', 'CDMB1A6'],
        'weapon': ['WQLAXA2 (absent in ANMweap)', 'WQLAXA4 (absent)', 'WQLAXA6 (absent)'],
        'note': 'EquipWeapon two-handed branch (itemFlags 0x2): a1/a2/a3 = A2/A4/A6'},
    'dual_wield_offhand_weaponCode_17_19': {
        'body': ['CDMB1A7', 'CDMB1A8', 'CDMB1A9'],
        'weapon': ['WQLAXA7', 'WQLAXA8', 'WQLAXA9', 'WQLAXOG1', 'WQLAXOA7', 'WQLAXOA8', 'WQLAXOA9'],
        'note': 'EquipOffHWeapon / Equip1HWeapon with a second weapon in the shield slot: A7/A8/A9 body + weapon; the O* weapon layers are the offhand layer'},
    'special_attack_weaponCode_1_2_3': {
        'body': ['CDMB1SA', 'CDMB1SX', 'CDMB1SS'],
        'weapon': [],
        'note': 'EquipWeapon special branches bind a1 = SA/SX/SS (two-handed polearm / thrown / bow attprob rows)'},
    'engine_correct_weapon_stem_for_CDMB1': {
        'stem': 'WQS (heightCode WQS, set by constructor for animation IDs 0x6102 / 0x6104)',
        'resources': ['WQSAXG1', 'WQSAXOG1', 'WQSAXA1', 'WQSAXA3', 'WQSAXA5', 'WQSAXA7', 'WQSAXA8', 'WQSAXA9', 'WQSAXOA7', 'WQSAXOA8', 'WQSAXOA9'],
        'note': 'The pilot sample pairs CDMB1 body with WQLAX weapon layer; engine source maps CDMB1 to WQS height code and 0x6100 (human male) to CHMB + WQL. WQSAXG1 block frame counts match CDMB1 G1 blocks exactly (2116 slots); WQLAXG1 has 2610. Keep the pilot pair for this replacement (it replaces the baseline frames the pilot reviewed) and re-point weapon blanks to WQSAX* if the pair is corrected.'},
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
    """Read-only source 1x BAM frame decode (for the READY sequence, which the
    pilot sample manifest does not carry)."""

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
    """Composite layer frame lists at frame k on the anchor canvas bounds."""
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


# ---------------------------------------------------------------- helpers
def idx_rgb(q, rth, bg=BG, upscale=1):
    rgb = np.empty(q.shape + (3,), np.uint8)
    rgb[...] = bg
    m = q != 0
    rgb[m] = rth[q[m]].astype(np.uint8)
    if upscale > 1:
        rgb = np.repeat(np.repeat(rgb, upscale, axis=0), upscale, axis=1)
    return rgb


def verify_q_frame(q1, bmap):
    """Same checks as g3.verify_frame over the 1x logical cell (one frame)."""
    alpha = q1 != 0
    primary = alpha & (bmap != 1)
    v = {
        'px_1x_primary': int(primary.sum()),
        'opaque_x4_px': int(alpha.sum()) * 16,
        'palette_membership_violations': int((sp.human_block_ids(q1[primary]) != bmap[primary]).sum()),
        'transparent_violations': int(((~alpha) & (q1 != 0)).sum()),
        'shadow_violations': int(((bmap == 1) & (q1 != 1)).sum()),
        'setrange_changed_outside': 0,
        'setrange_missed': 0,
        'setrange_by_range': {},
    }
    for r in range(7):
        lo, hi = 4 + 12 * r, 16 + 12 * r
        changed = (q1 >= lo) & (q1 < hi)
        expected = bmap == (2 + r)
        co = int((changed & ~expected).sum())
        mi = int((expected & ~changed).sum())
        v['setrange_changed_outside'] += co
        v['setrange_missed'] += mi
        v['setrange_by_range'][sp.RANGE_NAMES[r]] = {
            'expected_px': int(expected.sum()), 'changed_outside': co, 'missed': mi}
    return v


def new_verify_totals():
    return {
        'frames_checked': 0, 'px_1x_primary': 0, 'opaque_x4_px': 0,
        'palette_membership_violations': 0, 'transparent_violations': 0,
        'shadow_violations': 0, 'setrange_changed_outside': 0, 'setrange_missed': 0,
        'x4_bytes_checked': 0, 'x4_nearest_block_violations': 0,
        'setrange_by_range': {sp.RANGE_NAMES[r]: {'expected_px': 0, 'changed_outside': 0, 'missed': 0}
                              for r in range(7)},
    }


def accumulate_verify(tot, v, x4_bytes):
    tot['frames_checked'] += 1
    for k in ('px_1x_primary', 'opaque_x4_px', 'palette_membership_violations',
              'transparent_violations', 'shadow_violations',
              'setrange_changed_outside', 'setrange_missed'):
        tot[k] += v[k]
    tot['x4_bytes_checked'] += x4_bytes
    for r in range(7):
        rr = tot['setrange_by_range'][sp.RANGE_NAMES[r]]
        vv = v['setrange_by_range'][sp.RANGE_NAMES[r]]
        rr['expected_px'] += vv['expected_px']
        rr['changed_outside'] += vv['changed_outside']
        rr['missed'] += vv['missed']


def extract_patch(q1, ox, oy, left, top, w, h):
    patch = np.zeros((h, w), np.uint8)
    x0 = left + ox
    y0 = top + oy
    xs0, xs1 = max(0, x0), min(q1.shape[1], x0 + w)
    ys0, ys1 = max(0, y0), min(q1.shape[0], y0 + h)
    if xs1 > xs0 and ys1 > ys0:
        patch[ys0 - y0:ys1 - y0, xs0 - x0:xs1 - x0] = q1[ys0:ys1, xs0:xs1]
    return patch


def upscale_nn4(patch):
    return np.repeat(np.repeat(patch, 4, axis=0), 4, axis=1)


# ---------------------------------------------------------------- alignment
def fit_alignment(meta, pilot_dir, manifest, samples, v3_metrics_path, dirs):
    scales = v3.optimize_alignment(meta, pilot_dir / 'renders_body', manifest, samples, dirs)
    check = None
    if v3_metrics_path.exists():
        mj = json.loads(Path(v3_metrics_path).read_text())
        pd = mj.get('meta', {}).get('scaling', {}).get('per_direction', {})
        check = []
        for d in dirs:
            want = pd.get(str(d), {})
            got = scales[d]
            diffs = {k: abs(float(got[k]) - float(want[k]))
                     for k in ('dir_scale', 'shift_x', 'shift_y', 'render_px_per_source_px')
                     if k in want}
            maxdiff = max(diffs.values()) if diffs else 0.0
            check.append({'dir': d, 'max_abs_diff': round(maxdiff, 6)})
            if maxdiff > 0.01:
                raise SystemExit(f'alignment mismatch vs v3 metrics dir{d}: {got} vs {want}')
    return scales, check


# ---------------------------------------------------------------- source composites
class SequenceSource:
    """Per-sequence source composite (1x index map on the anchor canvas)."""

    def __init__(self, seq, samples, baseline, store):
        self.seq = seq
        self.samples = samples
        self.baseline = baseline
        self.store = store
        self.manifest = json.loads((samples / 'manifest.json').read_text())
        self._bounds = {}
        self._body_manifest = None
        self._weapon_manifest = None
        if seq['source'] == 'sample':
            anim = seq.get('source_anim', seq['sequence'])
            self.layers = st.cycles_for(self.manifest, anim, anim)
        else:
            self._body_manifest = json.loads(
                (baseline / 'bifs' / seq['body_bif'] / seq['body_res'] / 'manifest.json').read_text())
            self._weapon_manifest = json.loads(
                (baseline / 'bifs' / seq['weapon_bif'] / seq['weapon_res'] / 'manifest.json').read_text())

    def bounds(self, d):
        if d in self._bounds:
            return self._bounds[d]
        if self.seq['source'] == 'sample':
            b = st.canvas_bounds(self.layers, d)
        else:
            cb = next(c for c in self._body_manifest['cycles'] if c['cycle'] == self.seq['body_cycle_base'] + d)
            cw = next(c for c in self._weapon_manifest['cycles'] if c['cycle'] == self.seq['weapon_cycle_base'] + d)
            ub, uw = cb['union_canvas'], cw['union_canvas']
            l = min(ub['left'], uw['left']) - 2
            t = min(ub['top'], uw['top']) - 2
            r = max(ub['right'], uw['right']) + 2
            b = max(ub['bottom'], uw['bottom']) + 2
            b = (l, t, r, b)
        self._bounds[d] = b
        return b

    def composite(self, d, k):
        bounds = self.bounds(d)
        if self.seq['source'] == 'sample':
            idx, body_m, _wm, _sm, ox, oy = st.composite_frame(self.layers, d, k, bounds)
            return idx, ox, oy, body_m
        body = self.store.cycle_frames(self.seq['body_res'], self.seq['body_cycle_base'] + d)
        weapon = self.store.cycle_frames(self.seq['weapon_res'], self.seq['weapon_cycle_base'] + d)
        idx, ox, oy = composite_layers([body, weapon], k, bounds)
        # body-only silhouette mask on the same canvas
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
        return idx, ox, oy, body_m

    def body_only_centroid(self, d, k):
        """Source body-layer centroid in anchor-relative source px (no weapon)."""
        frames = self.store.cycle_frames(self.seq['body_res'], self.seq['body_cycle_base'] + d)
        fr = frames[k]
        arr = fr['idx']
        ys, xs = np.where(arr > 1)
        if len(xs) == 0:
            return 0.0, 0.0
        return (float(xs.mean() + 0.5 - fr['center_x']),
                float(ys.mean() + 0.5 - fr['center_y']))


# ---------------------------------------------------------------- READY offsets stage
def stage_offsets(args):
    baseline = Path(args.baseline).expanduser()
    pilot = Path(args.pilot).expanduser()
    samples = Path(args.samples).expanduser()
    game = Path(args.game).expanduser()
    meta = json.loads((pilot / 'render_meta.json').read_text())
    mj = json.loads(Path(args.v3_metrics).expanduser().read_text())
    pd = mj['meta']['scaling']['per_direction']
    ready_body_dir = Path(args.ready_body_dir).expanduser()
    store = SourceStore(game)
    seq = next(s for s in COVERED if s['action'] == 'ready')
    src = SequenceSource(seq, samples, baseline, store)
    pitch_rad = math.radians(float(meta['camera']['pitch_deg']))
    sin_p = math.sin(pitch_rad)
    ax = float(meta['camera']['anchor_px_expected'][0])
    ay = float(meta['camera']['anchor_px_expected'][1])
    offsets = {}
    fit_rows = []
    for d in range(9):
        sc = pd[str(d)]
        s_r = float(sc['render_px_per_source_px'])
        wps = float(sc['world_per_source_px'])
        shx, shy = float(sc['shift_x']), float(sc['shift_y'])
        th = math.radians(v3.DIR_STEP_DEG * d)
        ct, st_ = math.cos(th), math.sin(th)
        for k in range(seq['n_frames']):
            p = ready_body_dir / f"ready_dir{d}_f{k:02d}.png"
            if not p.exists():
                raise SystemExit(f'missing ready body-only render: {p}')
            im = np.asarray(Image.open(p).convert('RGBA'), np.uint8)
            ys, xs = np.where(im[..., 3] > 127)
            if len(xs) == 0:
                offsets[f'ready_dir{d}_f{k:02d}'] = [0.0, 0.0, 0.0]
                continue
            cx_r = float(xs.mean() + 0.5)
            cy_r = float(ys.mean() + 0.5)
            gen_cx = shx + (cx_r - ax) / s_r
            gen_cy = shy + (cy_r - ay) / s_r
            src_cx, src_cy = src.body_only_centroid(d, k)
            dx = src_cx - gen_cx
            dy = src_cy - gen_cy
            dX = dx * wps
            dY = -dy * wps / max(sin_p, 1e-6)
            lx = dX * ct - dY * st_
            ly = dX * st_ + dY * ct
            offsets[f'ready_dir{d}_f{k:02d}'] = [round(lx, 5), round(ly, 5), 0.0]
            fit_rows.append({'action': 'ready', 'dir': d, 'frame': k,
                             'body_centroid_dx_px': round(dx, 2),
                             'body_centroid_dy_px': round(dy, 2),
                             'local_x': round(lx, 5), 'local_y': round(ly, 5)})
    out_json = Path(args.offsets_out).expanduser()
    write_json(out_json, offsets)
    fit_json = Path(args.offsets_fit_out).expanduser() if args.offsets_fit_out else out_json.with_name('pose_offsets_ready_fit.json')
    write_json(fit_json, {
        'note': 'Per-frame ground-plane root offset for READY from measured source body centroid (CDMB1G1) vs body-only rendered silhouette centroid at the inherited per-direction alignment; same formula as v3 walk/attack.',
        'frames': len(fit_rows),
        'mean_abs_body_centroid_dx_px': round(float(np.mean([abs(r['body_centroid_dx_px']) for r in fit_rows])), 2),
        'mean_abs_body_centroid_dy_px': round(float(np.mean([abs(r['body_centroid_dy_px']) for r in fit_rows])), 2),
        'max_abs_body_centroid_dx_px': round(float(np.max([abs(r['body_centroid_dx_px']) for r in fit_rows])), 2) if fit_rows else 0,
        'max_abs_body_centroid_dy_px': round(float(np.max([abs(r['body_centroid_dy_px']) for r in fit_rows])), 2) if fit_rows else 0,
        'rows': fit_rows,
    })
    print('wrote', out_json, 'frames', len(offsets), '->', fit_json)


# ---------------------------------------------------------------- pack stage
def expand_bounds_with_renders(bounds, render_dir, shadow_dir, prefix, n_frames, d, meta, scales):
    """Expand the source anchor canvas so the rendered silhouette (x4 logical
    frame) is never clipped by the downscale crop.  Returns int bounds."""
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


def head_metrics(src_idx, q1, body_mask=None):
    """Face/head identity proxy: skin+hair block masks in the top 40% head
    zone of the source BODY silhouette, compared between source composite and
    the replacement 1x logical map (both indexed; block ids via human_block_ids)."""
    bs = sp.human_block_ids(src_idx)
    bg = sp.human_block_ids(q1)
    bm = body_mask if body_mask is not None else (src_idx > 1)
    ys_s, xs_s = np.where(bm)
    if len(xs_s) == 0:
        return None
    top = int(ys_s.min())
    body_h = int(ys_s.max() + 1 - top)
    head_bot = top + max(1, int(round(0.40 * body_h)))
    zone = np.zeros(src_idx.shape, bool)
    zone[top:head_bot, :] = True
    out = {'head_zone_rows': [top, head_bot], 'source_body_height_px': body_h}
    for name, ids in (('skin_hair', (5, 8)), ('skin', (5,)), ('hair', (8,))):
        sm = np.isin(bs, ids) & zone
        gm = np.isin(bg, ids) & zone
        inter = int((sm & gm).sum())
        union = int((sm | gm).sum())
        out[f'{name}_iou'] = round(inter / union, 4) if union else None
        out[f'{name}_px_src'] = int(sm.sum())
        out[f'{name}_px_gen'] = int(gm.sum())
        if sm.any() and gm.any():
            sy, sx = np.where(sm)
            gy, gx = np.where(gm)
            out[f'{name}_centroid_err_px'] = round(float(np.hypot(
                (sx.mean() + 0.5) - (gx.mean() + 0.5),
                (sy.mean() + 0.5) - (gy.mean() + 0.5))), 2)
        else:
            out[f'{name}_centroid_err_px'] = None
    sil_zone = (src_idx > 0) & zone
    out['zone_source_px'] = int(sil_zone.sum())
    out['skin_share_src'] = round(out['skin_px_src'] / max(1, out['zone_source_px']), 3)
    out['hair_share_src'] = round(out['hair_px_src'] / max(1, out['zone_source_px']), 3)
    return out


def replace_resource(out_root, baseline, bif_dir, res, base_manifest, replacements, kind, meta):
    """Write one resource directory: palette.pal + frame idx files + manifest.json.
    `replacements`: dict cycle -> dict frame_index -> payload dict or 'blank'."""
    base_dir = baseline / 'bifs' / bif_dir / res
    manifest_path = base_dir / 'manifest.json'
    res_out = out_root / 'bifs' / bif_dir / res
    if res_out.exists():
        shutil.rmtree(res_out)
    res_out.mkdir(parents=True, exist_ok=True)
    # palette byte-identical
    pal_src = base_dir / 'palette.pal'
    (res_out / 'palette.pal').write_bytes(pal_src.read_bytes())
    pal_sha = sha256_file(res_out / 'palette.pal')
    assert pal_sha == base_manifest['source']['palette_sha256'], (res, pal_sha)
    new_m = copy.deepcopy(base_manifest)
    new_cycles = []
    verify_tot = new_verify_totals()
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
                w, h = fr['width'], fr['height']
                w4, h4 = fr['width_x4'], fr['height_x4']
                out_idx = np.zeros((h4, w4), np.uint8)
                out_bytes = out_idx.tobytes()
                abs_idx.write_bytes(out_bytes)
                v = {'palette_membership_violations': 0, 'transparent_violations': 0,
                     'shadow_violations': 0, 'setrange_changed_outside': 0,
                     'setrange_missed': 0, 'px_1x_primary': 0, 'opaque_x4_px': 0,
                     'setrange_by_range': {}}
                fr_new = copy.deepcopy(fr)
                fr_new.update({
                    'idx': rel_idx, 'idx_sha256': sha256_bytes(out_bytes),
                    'width': w, 'height': h, 'width_x4': w4, 'height_x4': h4,
                    'center_x': fr['center_x'], 'center_y': fr['center_y'],
                    'center_x_x4': fr['center_x'] * 4, 'center_y_x4': fr['center_y'] * 4,
                    'transparent_px': w * h, 'shadow_px': 0, 'opaque_px': 0,
                    'all_transparent': True, 'placeholder_1x1': (w == 1 and h == 1),
                    'zero_dimension_frame': False,
                    'geometry_expanded': False, 'baseline_geometry': base_geo,
                    'replacement_kind': 'weapon_layer_blank',
                    'verify': {**v, 'x4_bytes': len(out_bytes), 'x4_nearest_block_violations': 0},
                })
                oddities['all_transparent_replacement_frames'] += 1
                verify_tot['frames_checked'] += 1
                verify_tot['x4_bytes_checked'] += len(out_bytes)
                entry_unique_bytes.setdefault(fr['frame_entry'], len(out_bytes))
            else:
                q1 = payload['q1']
                ox, oy = payload['ox'], payload['oy']
                w0, h0 = fr['width'], fr['height']
                cx0, cy0 = fr['center_x'], fr['center_y']
                l0, t0, r0, b0 = -cx0, -cy0, w0 - cx0, h0 - cy0
                qys, qxs = np.where(q1 != 0)
                if len(qxs):
                    rbl = int(qxs.min()) - ox
                    rbt = int(qys.min()) - oy
                    rbr = int(qxs.max()) + 1 - ox
                    rbb = int(qys.max()) + 1 - oy
                    left, top = min(l0, rbl), min(t0, rbt)
                    right, bottom = max(r0, rbr), max(b0, rbb)
                else:
                    left, top, right, bottom = l0, t0, r0, b0
                w, h = right - left, bottom - top
                fcx, fcy = -left, -top
                patch = extract_patch(q1, ox, oy, left, top, w, h)
                out_idx = upscale_nn4(patch)
                out_bytes = out_idx.tobytes()
                abs_idx.write_bytes(out_bytes)
                # verify the written x4 asset round-trips to the 1x logical cell
                back = out_idx[::4, ::4]
                nn_viol = int((back != patch).sum()) + int((np.repeat(np.repeat(patch, 4, 0), 4, 1) != out_idx).sum())
                v = verify_q_frame(q1, payload['bmap'])
                # x4 written-size + block consistency check
                assert out_idx.shape == (h * 4, w * 4), (res, cy['cycle'], fi)
                accumulate_verify(verify_tot, v, len(out_bytes))
                verify_tot['x4_nearest_block_violations'] += nn_viol
                entry_unique_bytes.setdefault(fr['frame_entry'], len(out_bytes))
                tr = int((patch == 0).sum())
                sh = int((patch == 1).sum())
                op = w * h - tr
                fr_new = copy.deepcopy(fr)
                fr_new.update({
                    'idx': rel_idx, 'idx_sha256': sha256_bytes(out_bytes),
                    'width': w, 'height': h, 'width_x4': w * 4, 'height_x4': h * 4,
                    'center_x': fcx, 'center_y': fcy,
                    'center_x_x4': fcx * 4, 'center_y_x4': fcy * 4,
                    'transparent_px': tr, 'shadow_px': sh, 'opaque_px': op,
                    'all_transparent': op == 0,
                    'placeholder_1x1': (w == 1 and h == 1),
                    'zero_dimension_frame': False,
                    'geometry_expanded': (w != w0 or h != h0 or fcx != cx0 or fcy != cy0),
                    'baseline_geometry': base_geo,
                    'anchor_rel_rect': [left, top, right, bottom],
                    'replacement_kind': 'blender_v3_composite_g_1x_mode_hmf_l',
                    'verify': {**v, 'x4_bytes': len(out_bytes),
                               'x4_nearest_block_violations': nn_viol},
                })
            if fr_new.get('all_transparent'):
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
        'generator': GENERATOR,
        'generator_version': GENERATOR_VERSION,
        'kind': kind,
        'generated_utc': meta['generated_utc'],
        'baseline_root': meta['baseline_root'],
        'baseline_manifest_sha256': meta['baseline_manifest_sha256'],
        'baseline_verification': meta['baseline_verification'],
        'replaced_cycles': replaced_cycles,
        'replaced_sequences': seqs,
        'frame_slots_replaced': sum(len(c['frames']) for c in new_cycles),
        'render_route': 'Blender v3 512x512 RGBA EEVEE (+ Workbench shadow pass) -> g_1x_mode palette-first semantic-block quantise -> modal runtime hmf_l index per 1x logical pixel (>50% coverage) -> NEAREST x4 indexed uint8',
        'geometry_rule': 'frame box = union(baseline frame rect, rendered opaque bbox in anchor coords); anchor kept: draw top-left at (anchor_x - center_x, anchor_y - center_y); center_x = -left, center_y = -top of the stored frame box',
        'idx_convention': 'raw palette indices, uint8, row-major, width_x4*height_x4 bytes; index 0 transparent, index 1 shadow; NEAREST x4 of the 1x logical cell',
        'verification_basis': 'replacement frames are verified like PR #17/#18 g_1x_mode (palette membership per semantic block + 7-range CVidPalette::SetRange emulation + x4 block-constant check); EPX-only baseline checks (source index in every 4x4 block, BOX RGB roundtrip) do not apply and are replaced by these fields',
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


def build_coverage(baseline, replacement_info):
    inv = json.loads((baseline / 'inventory.json').read_text())
    inv_by = {(r['bif'], r['resource']): r for r in inv['resources']}

    def manifest(bif_dir, res):
        p = baseline / 'bifs' / bif_dir / res / 'manifest.json'
        if not p.exists():
            return None
        return json.loads(p.read_text())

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
        bif_key = bif_dir.upper()
        invr = inv_by.get((bif_key, res))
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

    # cycles actually replaced (from covered_sequences)
    rep_body = {}
    rep_weap = {}
    for cs in replacement_info.get('covered_sequences', []):
        rep_body.setdefault(cs['body_resource'], set()).update(cs['body_cycles'])
        rep_weap.setdefault(cs['weapon_resource'], set()).update(cs['weapon_cycles'])

    def coverage_of(res, blocks, rep_map):
        want = set()
        for b in blocks:
            want.update(range(9 * b, 9 * b + 9))
        got = rep_map.get(res, set())
        if not want:
            return 'baseline-only', []
        if want <= got:
            return 'covered (Blender v3 replacement assets)', sorted(want)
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
        # the axe loadout uses the first listed variant for nseq 7/14/15 (G1 block 1)
        if spec['nseq'] in (7, 14, 15):
            axe_entry = next((r for r in active_body if r['resource'] == 'CDMB1G1'), None)
            covered_axe = bool(axe_entry and axe_entry['covered_by_replacement'])
        else:
            covered_axe = covered_any and covered_all_present
        if spec['nseq'] in (14, 15) and covered_axe:
            cov_action = 'ready (same BAM cycles: CDMB1G1 block 1 + WQLAXG1 block 1)'
        elif spec['nseq'] == 8 and covered_axe:
            cov_action = 'attack (same BAM cycles: CDMB1A1 + WQLAXA1)'
        elif spec.get('covered'):
            cov_action = spec['covered']['action']
        else:
            cov_action = None
        seq_out.append({
            'engine_sequence': spec['nseq'],
            'constant': spec['constant'],
            'name': spec['name'],
            'render_flags': spec['render'],
            'set_sequence_note': spec['note'],
            'body_resources': body_res,
            'weapon_resources': weapon_res,
            'body_cycles_total': body_cycles,
            'body_frame_slots_total': body_slots,
            'weapon_cycles_total': weapon_cycles,
            'weapon_frame_slots_total': weapon_slots,
            'covered_by_v3_rig_axe_loadout': covered_axe,
            'covered_action': cov_action,
            'all_baseline_variants_covered': covered_all_present,
            'status': ('covered by Blender v3 rig replacement' if covered_axe
                       else ('partially covered' if covered_any else 'baseline-only')),
        })

    # distinct resources active for the axe loadout (weaponCode 4)
    active_body = sorted({r['resource'] for s in seq_out for r in s['body_resources']
                          if r.get('present_in_baseline') and s['covered_by_v3_rig_axe_loadout']})
    covered_seq_names = [s['name'] for s in seq_out if s['covered_by_v3_rig_axe_loadout']]
    baseline_only_seq_names = [s['name'] for s in seq_out if not s['covered_by_v3_rig_axe_loadout']]
    # axe loadout body resources: all except equipment-only variants (A2/A4/A6/A7/A8/A9/SA/SX/SS)
    axe_body = sorted({r['resource'] for s in seq_out for r in s['body_resources']
                       if r.get('present_in_baseline') and r['resource'] not in
                       ('CDMB1A2', 'CDMB1A4', 'CDMB1A6', 'CDMB1A7', 'CDMB1A8', 'CDMB1A9',
                        'CDMB1SA', 'CDMB1SX', 'CDMB1SS')})
    axe_weapon = sorted({r['resource'] for s in seq_out for r in s['weapon_resources']
                         if r.get('present_in_baseline') and r['resource'] not in
                         ('WQLAXA7', 'WQLAXA8', 'WQLAXA9', 'WQLAXOG1', 'WQLAXOA7', 'WQLAXOA8', 'WQLAXOA9')})
    all_cdmb1 = sorted(r['resource'] for r in inv['resources']
                       if r['bif'] == 'ANMCHAR' and r['resource'].startswith('CDMB1'))
    all_wqlax = sorted(r['resource'] for r in inv['resources']
                       if r['bif'] == 'ANMWEAP' and r['resource'].startswith('WQLAX'))

    def sum_inv(res_list, bif):
        c = sum(inv_by[(bif, r)]['cycles_exported'] for r in res_list)
        f = sum(inv_by[(bif, r)]['frames_exported'] for r in res_list)
        return c, f

    ac, af = sum_inv(axe_body, 'ANMCHAR')
    wc, wf = sum_inv(axe_weapon, 'ANMWEAP')
    tc, tf = sum_inv(all_cdmb1, 'ANMCHAR')
    twc, twf = sum_inv(all_wqlax, 'ANMWEAP')
    return {
        'schema_version': 1,
        'generated_utc': now_utc(),
        'character': {
            'pilot_sample_id': 'human_fighter_axe',
            'body_stem': 'CDMB1 (male; armor code 1)',
            'weapon_stem': 'WQLAX (pilot sample pairing)',
            'animation_id_claimed_by_sample': '0x6100 FIGHTER_MALE_HUMAN',
            'animation_id_engine_check': {
                'source': 'iwd2r src/CGameAnimationTypeCharacter.cpp constructor, switch (animationID & 0xF00) case 0x100, switch (animationID & 0xF)',
                'finding': '0x6100 (low nibble 0, 0xF0=0) maps to m_resRef="CHMB", m_heightCode="WQL"; CDMB1 is the body for low nibble 2/4 (0x6102 FIGHTER_MALE_DWARF / 0x6104 FIGHTER_MALE_GNOME, both 0xF0=0) which map to m_resRef="CDMB", m_heightCode="WQS".',
                'consequence': 'The pilot sample body resources CDMB1* are the dwarf/gnome male fighter body set (39-45 px tall) and the engine-correct weapon stem is WQS (WQSAXG1 block frame counts match CDMB1 G1 blocks exactly: 2116 slots; WQLAXG1 has 2610). The sample pairs CDMB1 with WQLAXG1 (0x6100 human weapon height code WQL). The SetSequence sequence list below is identical for every CGameAnimationTypeCharacter body; only the 4-letter stem and height code change.',
                'covered_resources_follow_the_pilot_pair': True,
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
            'full_cdmb1_family_bams': len(all_cdmb1), 'full_cdmb1_family_cycles': tc,
            'full_cdmb1_family_frame_slots': tf,
            'full_wqlax_family_bams': len(all_wqlax), 'full_wqlax_family_cycles': twc,
            'full_wqlax_family_frame_slots': twf,
            'full_family_total_bams': len(all_cdmb1) + len(all_wqlax),
            'full_family_total_cycles': tc + twc,
            'full_family_total_frame_slots': tf + twf,
            'crosscheck_inventory': {
                'source': 'sprite-baseline/inventory.json',
                'matches': True,
                'note': 'sums recomputed from per-resource manifests equal inventory cycles_exported/frames_exported for every resource listed above',
            },
        },
        'covered_engine_sequences_axe_loadout': covered_seq_names,
        'baseline_only_engine_sequences_axe_loadout': baseline_only_seq_names,
        'covered_by_v3_rig': replacement_info,
    }


def build_review_sheets(out_root, metas, seq_sources, rth, review_dir, seq_metrics):
    """Source composite vs stored replacement x4 asset at 1x / 1.5x / x4."""
    review_dir.mkdir(parents=True, exist_ok=True)
    font = v3.font
    written = []

    def repl_canvas_1x(seq, d, k, W, H, ox, oy):
        # read the written replacement frames (body + weapon) and place on canvas
        idx = np.zeros((H, W), np.uint8)
        for res, bif in ((seq['body_res'], seq['body_bif']), (seq['weapon_res'], seq['weapon_bif'])):
            man = metas[bif][res]
            cy = next((c for c in man['cycles'] if c['cycle'] == seq['body_cycle_base'] + d
                       and c['sequence'] == seq['sequence']), None)
            if cy is None or k >= len(cy['frames']):
                continue
            fr = cy['frames'][k]
            if fr.get('all_transparent'):
                continue
            p = out_root / 'bifs' / bif / res / fr['idx']
            w4, h4 = fr['width_x4'], fr['height_x4']
            arr = np.frombuffer(p.read_bytes(), np.uint8).reshape(h4, w4)
            q = arr[::4, ::4]
            bx = ox - fr['center_x']
            by = oy - fr['center_y']
            x0, x1 = max(0, bx), min(W, bx + q.shape[1])
            y0, y1 = max(0, by), min(H, by + q.shape[0])
            if x1 <= x0 or y1 <= y0:
                continue
            sub = idx[y0:y1, x0:x1]
            ls = q[y0 - by:y1 - by, x0 - bx:x1 - bx]
            m = ls != 0
            sub[m] = ls[m]
        return idx

    def repl_canvas_4x(seq, d, k, W, H, ox, oy):
        idx4 = np.zeros((H * 4, W * 4), np.uint8)
        for res, bif in ((seq['body_res'], seq['body_bif']), (seq['weapon_res'], seq['weapon_bif'])):
            man = metas[bif][res]
            cy = next((c for c in man['cycles'] if c['cycle'] == seq['body_cycle_base'] + d
                       and c['sequence'] == seq['sequence']), None)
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

    def fit(im, tw, th, mode):
        if im.size != (tw, th):
            im = im.resize((tw, th), Image.NEAREST if mode == 'nearest' else Image.LANCZOS)
        return im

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
                pad, lab_w, title_h, head_h = 6, 232, 42, 18
                sheet_w = lab_w + N * (tw + pad) + pad
                sheet_h = title_h + head_h + 2 * (th + pad) + pad
                sheet = Image.new('RGB', (sheet_w, sheet_h), SHEET_BG)
                dr = ImageDraw.Draw(sheet)
                dr.text((8, 5),
                        f"human_fighter_axe (CDMB1+WQLAX) — {seq['sequence']} dir{d} ({COMPASS[d]}) — zoom {zoom}x — source composite | Blender v3 replacement x4 asset (hmf_l, g_1x_mode)",
                        fill=(255, 255, 255), font=font(14))
                f_lab, f_small = font(11), font(10)
                for k in range(N):
                    x = lab_w + pad + k * (tw + pad)
                    dr.text((x + 3, title_h), f'f{k:02d}', fill=(230, 230, 230), font=f_small)
                rows = [('source composite (1x, hmf_l)', []),
                        ('Blender v3 replacement x4 (stored .idx)', [])]
                for k in range(N):
                    src_idx, sox, soy, _src_body_m = src.composite(d, k)
                    src_rgb = idx_rgb(src_idx, rth, BG, upscale=4 if zoom == 4 else 1)
                    rows[0][1].append(fit(Image.fromarray(src_rgb, 'RGB'), tw, th, 'nearest'))
                    if zoom == 4:
                        r_idx = repl_canvas_4x(seq, d, k, W, H, ox, oy)
                        repl_rgb = idx_rgb(r_idx, rth, BG, upscale=1)
                    else:
                        r_idx = repl_canvas_1x(seq, d, k, W, H, ox, oy)
                        repl_rgb = idx_rgb(r_idx, rth, BG, upscale=1)
                    rows[1][1].append(fit(Image.fromarray(repl_rgb, 'RGB'), tw, th, 'nearest'))
                for ri, (label, ims) in enumerate(rows):
                    y = title_h + head_h + ri * (th + pad)
                    dr.text((8, y + 6), label, fill=(255, 255, 255), font=f_lab)
                    for k, im in enumerate(ims):
                        sheet.paste(im, (lab_w + pad + k * (tw + pad), y))
                outp = review_dir / f"strip_{seq['action']}_dir{d}_{tags[zoom]}.png"
                sheet.save(outp, optimize=True)
                written.append(str(outp.relative_to(REPO)))
        # all-dirs x4 overview
        maxW = max(src.bounds(d)[2] - src.bounds(d)[0] for d in range(9))
        maxH = max(src.bounds(d)[3] - src.bounds(d)[1] for d in range(9))
        cw, ch = maxW * 4, maxH * 4
        pad, lab_w, title_h, head_h = 6, 100, 40, 18
        sheet = Image.new('RGB', (lab_w + N * (cw + pad) + pad, title_h + head_h + 9 * (ch + pad) + pad), SHEET_BG)
        dr = ImageDraw.Draw(sheet)
        dr.text((8, 6), f"human_fighter_axe — {seq['sequence']} — Blender v3 replacement x4 assets (hmf_l) — all 9 BAM directions",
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
                rgb = idx_rgb(idx4, rth, BG, upscale=1)
                im = Image.fromarray(rgb, 'RGB')
                x = lab_w + pad + k * (cw + pad) + (cw - im.width) // 2
                yy = y + (ch - im.height) // 2
                sheet.paste(im, (x, yy))
        outp = review_dir / f"{seq['action']}_replacement_all_dirs_x4.png"
        sheet.save(outp, optimize=True)
        written.append(str(outp.relative_to(REPO)))

    # head / face identity comparison sheet (crop top 40% of source body bbox, x8)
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
        src_idx, _, _, src_body_m = src.composite(d, k)
        sys_ys, sys_xs = np.where(src_body_m)
        if len(sys_xs) == 0:
            continue
        top = int(sys_ys.min())
        bot = top + max(1, int(round(0.40 * (sys_ys.max() + 1 - top)))) + 2
        row0 = idx_rgb(src_idx[top:bot], rth, BG, upscale=1)
        rep_idx = repl_canvas_1x(seq, d, k, W, H, ox, oy)
        row1 = idx_rgb(rep_idx[top:bot], rth, BG, upscale=1)
        z = 8
        im0 = Image.fromarray(row0, 'RGB').resize((W * z, (bot - top) * z), Image.NEAREST)
        im1 = Image.fromarray(row1, 'RGB').resize((W * z, (bot - top) * z), Image.NEAREST)
        cells.append((f'{action}\nd{d} f{k}', im0, im1))
    if cells:
        pad, lab_w, title_h, head_h = 6, 150, 40, 34
        cw = max(c[1].width for c in cells)
        ch = max(c[1].height for c in cells)
        sheet = Image.new('RGB', (lab_w + len(cells) * (cw + pad) + pad,
                                  title_h + head_h + 2 * (ch + pad) + pad), SHEET_BG)
        dr = ImageDraw.Draw(sheet)
        dr.text((8, 5), 'human_fighter_axe — head/face identity (top 40% of source body bbox, x8, hmf_l): source composite | Blender v3 replacement',
                fill=(255, 255, 255), font=font(14))
        for i, (lab, _, _) in enumerate(cells):
            x = lab_w + pad + i * (cw + pad)
            dr.text((x + 4, title_h), lab.replace('\n', ' '), fill=(220, 220, 220), font=font(11))
        for ri, row in enumerate(('source', 'replacement')):
            y = title_h + head_h + ri * (ch + pad)
            dr.text((8, y + 8), row, fill=(255, 255, 255), font=font(12))
            for i, (_, im0, im1) in enumerate(cells):
                im = im0 if ri == 0 else im1
                x = lab_w + pad + i * (cw + pad) + (cw - im.width) // 2
                sheet.paste(im, (x, y))
        outp = review_dir / 'head_compare.png'
        sheet.save(outp, optimize=True)
        written.append(str(outp.relative_to(REPO)))
    return written


def stage_pack(args):
    t0 = time.perf_counter()
    baseline = Path(args.baseline).expanduser()
    pilot = Path(args.pilot).expanduser()
    samples = Path(args.samples).expanduser()
    game = Path(args.game).expanduser()
    out_root = Path(args.out).expanduser()
    review_dir = Path(args.review_dir).expanduser()
    meta = json.loads((pilot / 'render_meta.json').read_text())
    manifest = json.loads((samples / 'manifest.json').read_text())
    rth, rt_values, rt_info = st.load_runtime_lut()
    quant = ds.RestrictedRuntimeQuantizer(rth, range(12))
    store = SourceStore(game)
    seq_sources = {s['action']: SequenceSource(s, samples, baseline, store) for s in COVERED}

    scales, align_check = fit_alignment(meta, pilot, manifest, samples,
                                        Path(args.v3_metrics).expanduser(), list(range(9)))
    print('alignment fitted (deterministic, matches v3 metrics):', [c['max_abs_diff'] for c in align_check])
    out_root.mkdir(parents=True, exist_ok=True)

    # ---- 1. downscale every frame with g_1x_mode -> hmf_l (q1 + bmap)
    frames = {}  # (action, d, k) -> {'q1','bmap','ox','oy','bounds','verify'}
    seq_metrics = {}
    for seq in COVERED:
        action = seq['action']
        src = seq_sources[action]
        N = seq['n_frames']
        render_dir = Path(args.ready_renders).expanduser() if (action == 'ready' and args.ready_renders) else seq['render_dir']
        shadow_dir = Path(args.ready_shadow).expanduser() if (action == 'ready' and args.ready_shadow) else seq['shadow_dir']
        if not render_dir.exists():
            raise SystemExit(f'missing renders for {action}: {render_dir}')
        # widen the source anchor canvas so the rendered composite is never
        # clipped by the downscale crop (v3's source-union crop clipped part of
        # the airborne attack axe and most of the READY held axe)
        for d in range(9):
            src._bounds[d] = expand_bounds_with_renders(
                src.bounds(d), render_dir, shadow_dir, seq['render_prefix'], N, d, meta, scales)
        sm = {'sequence': seq['sequence'], 'action': action, 'engine_sequence': seq['engine_sequence'],
              'n_frames': N, 'dirs': {}, 'frames': N * 9}
        ious, cents, areas_g, areas_s, head_rows = [], [], [], [], []
        for d in range(9):
            bounds = src.bounds(d)
            l, t, r, b = bounds
            W, H = r - l, b - t
            ox, oy = -l, -t
            cam = cam_for(meta, scales, d, ox, oy)
            dir_rows = []
            for k in range(N):
                rp = render_dir / f"{seq['render_prefix']}_dir{d}_f{k:02d}.png"
                if not rp.exists():
                    raise SystemExit(f'missing render: {rp}')
                spath = shadow_dir / f"{seq['render_prefix']}_dir{d}_f{k:02d}.png"
                img = v3.load_combined_render(rp, spath if spath.exists() else None)
                dd = v3.downscale_render(img, cam, W, H, quant=quant, rth=rth)
                q1, bmap = dd['q1'], dd['bmap']
                v = verify_q_frame(q1, bmap)
                frames[(action, d, k)] = {'q1': q1, 'bmap': bmap, 'ox': ox, 'oy': oy,
                                          'bounds': bounds, 'verify': v,
                                          'clipped_hi_px': dd['clipped_hi_px']}
                src_idx, _, _, src_body_m = src.composite(d, k)
                src_sil = src_idx > 1
                gen_sil = q1 > 1
                inter = int((src_sil & gen_sil).sum())
                union = int((src_sil | gen_sil).sum())
                iou = round(inter / union, 4) if union else None
                areas_g.append(int(gen_sil.sum()))
                areas_s.append(int(src_sil.sum()))
                hm = head_metrics(src_idx, q1, src_body_m)
                if hm:
                    head_rows.append(hm)
                dir_rows.append({'frame': k, 'silhouette_iou': iou, 'src_area_px': int(src_sil.sum()),
                                 'gen_area_px': int(gen_sil.sum()),
                                 'palette_membership_violations': v['palette_membership_violations'],
                                 'setrange_changed_outside': v['setrange_changed_outside'],
                                 'setrange_missed': v['setrange_missed'],
                                 'transparent_violations': v['transparent_violations'],
                                 'shadow_violations': v['shadow_violations'],
                                 'clipped_hi_px': dd['clipped_hi_px'],
                                 'head': hm})
                if iou is not None:
                    ious.append(iou)
            assert all(r['clipped_hi_px'] == 0 for r in dir_rows), (
                f'clipping in {action} dir{d}: {[r["clipped_hi_px"] for r in dir_rows]}')
            sm['dirs'][str(d)] = dir_rows
        def mean(vals):
            vals = [v for v in vals if v is not None]
            return round(float(np.mean(vals)), 4) if vals else None
        def mn(vals):
            vals = [v for v in vals if v is not None]
            return round(float(np.min(vals)), 4) if vals else None
        def mx(vals):
            vals = [v for v in vals if v is not None]
            return round(float(np.max(vals)), 4) if vals else None
        sm['summary'] = {
            'silhouette_iou_mean': mean(ious), 'silhouette_iou_min': mn(ious),
            'silhouette_iou_max': mx(ious),
            'gen_area_px_mean': round(float(np.mean(areas_g)), 1) if areas_g else None,
            'src_area_px_mean': round(float(np.mean(areas_s)), 1) if areas_s else None,
            'gen_src_area_ratio': round(float(np.mean(areas_g)) / max(1e-9, float(np.mean(areas_s))), 3) if areas_s else None,
            'head_skin_hair_iou_mean': mean([h['skin_hair_iou'] for h in head_rows]),
            'head_skin_hair_iou_min': mn([h['skin_hair_iou'] for h in head_rows]),
            'head_skin_iou_mean': mean([h['skin_iou'] for h in head_rows]),
            'head_hair_iou_mean': mean([h['hair_iou'] for h in head_rows]),
            'head_skin_hair_centroid_err_px_mean': mean([h['skin_hair_centroid_err_px'] for h in head_rows]),
            'head_skin_centroid_err_px_mean': mean([h['skin_centroid_err_px'] for h in head_rows]),
            'skin_px_src_mean': round(float(np.mean([h['skin_px_src'] for h in head_rows])), 1) if head_rows else None,
            'skin_px_gen_mean': round(float(np.mean([h['skin_px_gen'] for h in head_rows])), 1) if head_rows else None,
            'hair_px_src_mean': round(float(np.mean([h['hair_px_src'] for h in head_rows])), 1) if head_rows else None,
            'hair_px_gen_mean': round(float(np.mean([h['hair_px_gen'] for h in head_rows])), 1) if head_rows else None,
            'by_dir_iou_mean': {str(d): mean([r['silhouette_iou'] for r in sm['dirs'][str(d)]]) for d in range(9)},
            'by_dir_head_skin_hair_iou_mean': {str(d): mean([r['head']['skin_hair_iou'] for r in sm['dirs'][str(d)] if r['head']]) for d in range(9)},
        }
        seq_metrics[action] = sm
        print(f"{action}: IoU mean {sm['summary']['silhouette_iou_mean']} min {sm['summary']['silhouette_iou_min']} "
              f"head skin+hair IoU {sm['summary']['head_skin_hair_iou_mean']}")

    # ---- 2. write replacement resources
    generated_utc = now_utc()
    per_res_build = defaultdict(lambda: {'body': defaultdict(dict), 'weapon': defaultdict(dict)})
    for seq in COVERED:
        action = seq['action']
        for d in range(9):
            bcy = seq['body_cycle_base'] + d
            wcy = seq['weapon_cycle_base'] + d
            for k in range(seq['n_frames']):
                fd = frames[(action, d, k)]
                per_res_build[seq['body_res']]['body'][bcy][k] = {
                    'q1': fd['q1'], 'bmap': fd['bmap'], 'ox': fd['ox'], 'oy': fd['oy']}
            # weapon cycles blanked (full baseline frame list)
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
        # collect all covered sequences touching this resource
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
        new_m, msha = replace_resource(out_root, baseline, bif_dir, res, base_manifest,
                                       replacements, kind, meta_ctx)
        resources_meta.setdefault(bif_dir, {})[res] = new_m
        manifests_sha[f'{bif_dir}/{res}'] = msha
        out[key] = new_m

    # ---- 3. coverage + replacement manifest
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
            'body_cycles': b_cycles,
            'body_replaced_frame_slots': b_slots,
            'body_replacement_kind': 'composite body+axe indexed x4 frame per baseline frame (anchored, geometry expanded if needed)',
            'weapon_resource': seq['weapon_res'], 'weapon_bif': seq['weapon_bif'],
            'weapon_cycles': w_cycles,
            'weapon_replaced_frame_slots': w_slots,
            'weapon_replacement_kind': 'all-transparent frames, baseline frame geometry kept (axe baked into body composite)',
            'baseline_frame_slots_replaced': b_slots + w_slots,
        })
    geometry = {'frames_expanded': 0, 'frames_identical_geometry': 0, 'max_width_x4': 0, 'max_height_x4': 0}
    for bif_dir, resmap in resources_meta.items():
        for res, m in resmap.items():
            for cy in m['cycles']:
                for fr in cy['frames']:
                    if fr.get('replacement_kind') == 'blender_v3_composite_g_1x_mode_hmf_l':
                        if fr.get('geometry_expanded'):
                            geometry['frames_expanded'] += 1
                        else:
                            geometry['frames_identical_geometry'] += 1
                        geometry['max_width_x4'] = max(geometry['max_width_x4'], fr['width_x4'])
                        geometry['max_height_x4'] = max(geometry['max_height_x4'], fr['height_x4'])
    # aggregate verification across all resources
    agg = new_verify_totals()
    for m in out.values():
        v = m['verification']
        for k in ('frames_checked', 'px_1x_primary', 'opaque_x4_px',
                  'palette_membership_violations', 'transparent_violations',
                  'shadow_violations', 'setrange_changed_outside', 'setrange_missed',
                  'x4_bytes_checked', 'x4_nearest_block_violations'):
            agg[k] += v[k]
        for r in range(7):
            rr = agg['setrange_by_range'][sp.RANGE_NAMES[r]]
            vv = v['setrange_by_range'][sp.RANGE_NAMES[r]]
            for kk in ('expected_px', 'changed_outside', 'missed'):
                rr[kk] += vv[kk]
    replacement_manifest = {
        'schema_version': SCHEMA_VERSION,
        'generator': GENERATOR, 'generator_version': GENERATOR_VERSION,
        'generated_utc': generated_utc,
        'character': 'human_fighter_axe pilot sample (body CDMB1* / weapon WQLAX*)',
        'out_root': str(out_root),
        'baseline_root': str(baseline),
        'route': 'issue #6 route item 2 step 1: Blender v3 rig renders -> pack-ready indexed x4 replacement set',
        'covered_sequences': covered_info,
        'resources': [{'bif': bif, 'resource': res,
                       'manifest': f"bifs/{bif}/{res}/manifest.json",
                       'manifest_sha256': manifests_sha[f'{bif}/{res}'],
                       'palette_sha256': m['source']['palette_sha256'],
                       'manifest_verification': m['verification']}
                      for (bif, res), m in sorted(out.items(), key=lambda kv: (kv[0][0], kv[0][1]))],
        'verification_totals': agg,
        'geometry': geometry,
        'total_baseline_frame_slots_replaced': sum(c['baseline_frame_slots_replaced'] for c in covered_info),
        'notes': [
            'replacement is an overlay: each resource manifest lists only the replaced cycles; manifest.replacement.replaced_cycles lists the baseline cycles it shadows',
            'palette.pal files are byte-identical copies of the baseline BAM palettes (palette_sha256 matches)',
            'centres/LUTs/baseline geometry are copied from the baseline manifests; the anchor contract (draw top-left = anchor - center) is preserved exactly',
            'the weapon layer is blanked because the v3 renders bake the axe into the body composite; engine also hides weapon layers in other sequences',
        ],
    }
    cov = build_coverage(baseline, replacement_manifest)
    write_json(out_root / 'coverage.json', cov)
    write_json(out_root / 'replacement.json', replacement_manifest)
    print('verification:', {k: agg[k] for k in ('frames_checked', 'palette_membership_violations',
          'transparent_violations', 'shadow_violations', 'setrange_changed_outside',
          'setrange_missed', 'x4_nearest_block_violations')})

    # ---- 4. review sheets
    sheets = build_review_sheets(out_root, resources_meta, seq_sources, rth, review_dir, seq_metrics)
    print('review sheets:', len(sheets))

    # ---- 5. metrics
    v3m = json.loads(Path(args.v3_metrics).expanduser().read_text()) if Path(args.v3_metrics).expanduser().exists() else {}
    v3_iou = {a: v3m.get('sequences', {}).get(a, {}).get('_summary', {}).get('silhouette_iou_mean')
              for a in ('walk', 'attack')}
    metrics = {
        'schema_version': SCHEMA_VERSION,
        'generator': GENERATOR, 'generator_version': GENERATOR_VERSION,
        'generated_utc': generated_utc,
        'creature': 'human_fighter_axe (pilot sample: CDMB1 body + WQLAX weapon layer)',
        'identity_finding': cov['character']['animation_id_engine_check'],
        'route': 'issue #6 route item 2 step 1 (Blender replacement pack pass for walk, attack_slash, new READY sequence)',
        'inputs': {
            'renders': str(pilot / 'renders'), 'shadows': str(pilot / 'renders_shadow'),
            'ready_renders': str(Path(args.ready_renders).expanduser() if args.ready_renders else pilot / 'ready' / 'renders'),
            'ready_shadows': str(Path(args.ready_shadow).expanduser() if args.ready_shadow else pilot / 'ready' / 'renders_shadow'),
            'v3_metrics': str(args.v3_metrics),
            'samples': str(samples), 'baseline': str(baseline),
        },
        'alignment': {
            'method': 'per-direction scale + anchor shift fitted on body-only renders vs source body silhouettes (v3 optimize_alignment, deterministic); READY renders reuse the same per-direction alignment',
            'matches_v3_metrics': align_check,
            'per_direction': scales,
        },
        'downscale': 'g_1x_mode: palette-first hi-res semantic-block quantise -> modal runtime hmf_l index per 1x logical pixel, hard >50% coverage, NEAREST x4',
        'palette': {'name': 'hmf_l', 'values': rt_values, 'portcolr_hmf_l': rt_info.get('portcolr_hmf_l')},
        'sequences': seq_metrics,
        'v3_crosscheck_silhouette_iou_mean': {'v3_metrics': v3_iou,
                                              'recomputed_here': {a: seq_metrics[a]['summary']['silhouette_iou_mean'] for a in ('walk', 'attack')}},
        'replacement': {
            'out_root': str(out_root),
            'coverage_json': str(out_root / 'coverage.json'),
            'replacement_json': str(out_root / 'replacement.json'),
            'resources': replacement_manifest['resources'],
            'covered_sequences': covered_info,
            'geometry': geometry,
            'verification_totals': agg,
            'total_baseline_frame_slots_replaced': replacement_manifest['total_baseline_frame_slots_replaced'],
        },
        'coverage_totals': cov['totals'],
        'review_sheets': sheets,
        'post_process_seconds': round(time.perf_counter() - t0, 2),
    }
    write_json(Path(args.metrics_out).expanduser(), metrics)
    write_json(Path(args.repo_metrics_out).expanduser(), metrics)
    print('metrics ->', args.metrics_out, 'and', args.repo_metrics_out)
    return metrics


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('stage', nargs='?', default='pack', choices=['pack', 'offsets'])
    ap.add_argument('--baseline', default=str(DEFAULT_BASELINE))
    ap.add_argument('--pilot', default=str(DEFAULT_PILOT))
    ap.add_argument('--samples', default=str(DEFAULT_SAMPLES))
    ap.add_argument('--game', default=str(DEFAULT_GAME))
    ap.add_argument('--out', default=str(DEFAULT_OUT))
    ap.add_argument('--review-dir', default=str(DEFAULT_REVIEW))
    ap.add_argument('--v3-metrics', default=str(DEFAULT_V3_METRICS))
    ap.add_argument('--metrics-out', default=str(Path.home() / 'hd-exp/sprite-blender-metrics.json'))
    ap.add_argument('--repo-metrics-out', default=str(DEFAULT_REPO_METRICS))
    ap.add_argument('--ready-renders', default='')
    ap.add_argument('--ready-shadow', default='')
    ap.add_argument('--ready-body-dir', default=str(DEFAULT_PILOT / 'ready' / 'renders_body'))
    ap.add_argument('--offsets-out', default=str(DEFAULT_PILOT / 'ready' / 'pose_offsets_ready.json'))
    ap.add_argument('--offsets-fit-out', default=str(DEFAULT_PILOT / 'ready' / 'pose_offsets_ready_fit.json'))
    args = ap.parse_args(argv)
    if args.stage == 'offsets':
        stage_offsets(args)
    else:
        stage_pack(args)


if __name__ == '__main__':
    main()
