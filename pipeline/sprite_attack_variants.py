#!/usr/bin/env python3
"""Human attack variants A3 (backslash) + A5 (jab): extract, composite and
measure whether they are a held-weapon swing or another axe toss.

Owner feedback on PR #28 (issue #6): the A1 attack is an axe-toss animation
(weapon leaves the hand, body stretches like rubber during motion transfer).
The game picks slash / backslash / jab at random: A1 = CDMB1A1+WQLAXA1
(exported sample), A3 = CDMB1A3+WQLAXA3, A5 = CDMB1A5+WQLAXA5.  This script
extracts A3/A5 from the game install, composites body + weapon at the shared
anchor (same convention as sprite_anim_study.py), renders the review strips
in the runtime hmf_l palette and writes per-frame weapon/body trajectories so
the run picks a clean animation for the round-2 motion-transfer pilot.

Text/code + review sheets only in git; extracted frames and scratch metrics
stay under ~/hd-exp/sprite-pilot/motion-transfer-2/.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sprite_anim_study as st
from ie.bam import bam_to_rgba, decode_bamc, parse_bam
from ie.key import GameData

VARIANTS = {
    'backslash': [('CDMB1A3.BAM', 'body'), ('WQLAXA3.BAM', 'weapon_axe')],
    'jab': [('CDMB1A5.BAM', 'body'), ('WQLAXA5.BAM', 'weapon_axe')],
}
N_FRAMES = 14
DIRS = 9


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def extract_resource_direct(game: GameData, res_filename: str, out_dir: Path):
    """Extract every cycle of a BAM to <out_dir>/<stem>/attack/cycleCC_dirDD/
    frame_NN.{png,idx} + palettes/<stem>.pal + manifest records.

    Mirrors extract_sprite_frames.extract_resource frame/PNG/idx output but
    skips its byte-identical BAM round-trip assertion (WQLAXA5 re-encodes
    differently from the original bytes; its frame payload still decodes
    cleanly, which is all the source-frame study needs)."""
    res = game.load(res_filename)
    raw = res.data
    bam_bytes = decode_bamc(raw) if raw[:8] == b'BAMCV1  ' else raw
    bam = parse_bam(bam_bytes)
    stem = res.name
    prgba = []
    for i in range(256):
        b, g, r, _ = bam.palette[4 * i:4 * i + 4]
        prgba.append((r, g, b, 0 if i == bam.transparent_index else 255))
    (out_dir / 'palettes').mkdir(parents=True, exist_ok=True)
    (out_dir / 'palettes' / f'{stem}.pal').write_bytes(bam.palette)
    recs = []
    for c in range(bam.cycle_count):
        lut = bam.cycle_frames(c)
        real = [e for e in lut if e is not None]
        cdir = f'{stem}/attack/cycle{c:02d}_dir{c:02d}'
        (out_dir / cdir).mkdir(parents=True, exist_ok=True)
        frames = []
        for fi, e in enumerate(real):
            f = bam.frames[e]
            idx = bam.indices[e]
            idx_bytes = idx.tobytes() if hasattr(idx, 'tobytes') else bytes(idx)
            rgba = bam_to_rgba(bam, e, prgba)
            Image.fromarray(rgba, 'RGBA').save(out_dir / cdir / f'frame_{fi:02d}.png')
            (out_dir / cdir / f'frame_{fi:02d}.idx').write_bytes(idx_bytes)
            arr_idx = np.frombuffer(idx_bytes, dtype=np.uint8)
            tp = int((arr_idx == bam.transparent_index).sum())
            op = len(idx_bytes) - tp
            frames.append({
                'index': fi, 'frame_entry': e, 'width': f.width, 'height': f.height,
                'center_x': f.center_x, 'center_y': f.center_y,
                'transparent_px': tp,
                'shadow_px': int((arr_idx == 1).sum()) if bam.shadow_index() == 1 else 0,
                'opaque_px': op, 'all_transparent': op == 0,
                'placeholder_1x1': f.width == 1 and f.height == 1,
                'idx': f'{cdir}/frame_{fi:02d}.idx', 'png': f'{cdir}/frame_{fi:02d}.png',
            })
        drawable = [fr for fr in frames if not fr['all_transparent']] or frames
        left = min(-fr['center_x'] for fr in drawable)
        top = min(-fr['center_y'] for fr in drawable)
        right = max(fr['width'] - fr['center_x'] for fr in drawable)
        bottom = max(fr['height'] - fr['center_y'] for fr in drawable)
        recs.append({
            'cycle': c, 'bam_direction': c, 'frame_count': len(real), 'lut': lut,
            'frames': frames,
            'all_transparent_frames': [fr['index'] for fr in frames if fr['all_transparent']],
            'union_canvas': {'left': left, 'top': top, 'right': right, 'bottom': bottom,
                             'width': right - left, 'height': bottom - top,
                             'origin_x': -left, 'origin_y': -top},
        })
    meta = {
        'resource': stem, 'source_file': res_filename.upper(), 'source': res.source,
        'raw_size': len(raw), 'frame_entry_count': bam.frame_count,
        'cycle_count': bam.cycle_count, 'transparent_index': bam.transparent_index,
        'shadow_index': bam.shadow_index(), 'palette_bin': f'palettes/{stem}.pal',
        'palette_sha256': _sha(bam.palette),
        'bamc_roundtrip_byte_identical': None,
    }
    return meta, recs


def extract_variants(game: GameData, out_dir: Path) -> dict:
    animations, resources = [], {}
    for anim, layers in VARIANTS.items():
        lout = []
        for res_fn, role in layers:
            meta, recs = extract_resource_direct(game, res_fn, out_dir)
            stem = res_fn.replace('.BAM', '')
            resources[stem] = meta
            lout.append({'resource': stem, 'role': role, 'bam_sequence': 0, 'cycles': recs})
        animations.append({'name': anim, 'game_sequence': 'attack', 'layers': lout})
    man = {
        'schema_version': 1, 'creature': 'human_fighter_axe_variants',
        'display_name': 'human fighter attack variants A3 backslash / A5 jab',
        'kind': 'humanoid, body + weapon layers, palette-remapped',
        'animations': animations, 'resources': resources,
    }
    (out_dir / 'manifest.json').write_text(json.dumps(man))
    return man


def variant_summary(metrics_json: dict, a1_json: Path | None) -> dict:
    out = {}
    for anim in VARIANTS:
        dirs = metrics_json[anim]['dirs'] if isinstance(metrics_json, dict) and 'dirs' in metrics_json[anim] else metrics_json[anim]
        per = {}
        for d in range(DIRS):
            fr = dirs[d]['frames']
            gaps = [f['weapon_body_gap'] for f in fr if f['weapon_body_gap'] is not None]
            per[d] = {
                'compass': st.COMPASS[d],
                'max_weapon_body_gap_px': round(float(max(gaps)), 2) if gaps else None,
                'frames_gap_gt4_px': int(sum(1 for g in gaps if g > 4.0)),
                'frames_weapon_detached': [f['frame'] for f in fr
                                           if f['weapon_body_gap'] is not None and f['weapon_body_gap'] > 4.0],
                'weapon_centroid_y_range': _y_range(fr),
                'blank_weapon_frames': [f['frame'] for f in fr if f['weapon'] is None],
            }
        out[anim] = {
            'layers': [L['resource'] for L in metrics_json[anim]['layers']] if 'layers' in metrics_json[anim] else None,
            'max_weapon_body_gap_px': max(v['max_weapon_body_gap_px'] for v in per.values()
                                          if v['max_weapon_body_gap_px'] is not None),
            'dirs': per,
        }
    if a1_json and Path(a1_json).exists():
        a1 = json.loads(Path(a1_json).read_text())
        dirs = a1['actions']['attack']['dirs']
        a1_per = {}
        for d in range(DIRS):
            gaps = [f['weapon_body_gap'] for f in dirs[d]['frames'] if f['weapon_body_gap'] is not None]
            a1_per[d] = {
                'compass': st.COMPASS[d],
                'max_weapon_body_gap_px': round(float(max(gaps)), 2) if gaps else None,
                'frames_gap_gt4_px': int(sum(1 for g in gaps if g > 4.0)),
            }
        out['slash_A1_reference'] = {
            'source': str(a1_json),
            'max_weapon_body_gap_px': max(v['max_weapon_body_gap_px'] for v in a1_per.values()),
            'dirs': a1_per,
        }
    return out


def _y_range(frames):
    ys = [f['weapon']['centroid'][1] for f in frames if f['weapon'] is not None]
    if not ys:
        return None
    return round(float(max(ys) - min(ys)), 1)


def render_strips(metrics, rth, out_dir: Path, dirs=(0, 4), zoom=4) -> list[str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    font_lab = st.font(14)
    font_fr = st.font(13)
    for anim in VARIANTS:
        layers = metrics[anim]['layers']
        for d in dirs:
            bounds = st.canvas_bounds(layers, d)
            l, t, r, b = bounds
            W, H = r - l, b - t
            pad = 6
            lab = 140
            strip = Image.new('RGB', (lab + N_FRAMES * (W * zoom + pad) + pad,
                                      H * zoom + 44), (28, 28, 28))
            dr = ImageDraw.Draw(strip)
            dr.text((6, 4), f'human attack variant {anim} (A3 backslash / A5 jab) '
                            f'dir{d} ({st.COMPASS[d]}) x{zoom} runtime hmf_l; body+weapon at anchor',
                    fill=(255, 255, 255), font=font_lab)
            for k in range(N_FRAMES):
                idx, bm, wm, sm, ox, oy = st.composite_frame(layers, d, k, bounds)
                rgb = st.render_idx(idx, rth, st.BG)
                im = Image.fromarray(rgb).resize((W * zoom, H * zoom), Image.NEAREST)
                x = lab + pad + k * (W * zoom + pad)
                dr.text((x + 2, 26), f'f{k:02d}', fill=(230, 230, 230), font=font_fr)
                strip.paste(im, (x, 44))
            p = out_dir / f'human_attack_variants_{anim}_dir{d}_{st.COMPASS[d]}_x4.png'
            strip.save(p, optimize=True)
            written.append(str(p))
    return written


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--game', default=str(Path.home() / '.local/share/iwd2r/game'))
    ap.add_argument('--scratch', default=str(Path.home() / 'hd-exp/sprite-pilot/motion-transfer-2'))
    ap.add_argument('--pack-review-dir', default=str(Path(__file__).resolve().parent.parent /
                                                     'pack/review/sprite-pilot-1/motion-transfer-2'))
    ap.add_argument('--out', default=str(Path.home() / 'hd-exp/sprite-pilot/motion-transfer-2/variants.json'))
    ap.add_argument('--no-extract', action='store_true')
    args = ap.parse_args()

    scratch = Path(args.scratch)
    sdir = scratch / 'samples/variants'
    game = GameData(args.game)
    if not args.no_extract or not (sdir / 'manifest.json').exists():
        man = extract_variants(game, sdir)
        print('extracted variants ->', sdir)
    else:
        man = json.loads((sdir / 'manifest.json').read_text())

    # runtime hmf_l palette (same as sprite_anim_study / PR #28)
    rth, values, info = st.load_runtime_lut()
    pal_src = Path.home() / 'hd-exp/sprite-pilot/samples/human_fighter_axe/palettes/CDMB1G11.pal'
    (sdir / 'palettes').mkdir(parents=True, exist_ok=True)
    if not (sdir / 'palettes/CDMB1G11.pal').exists():
        (sdir / 'palettes/CDMB1G11.pal').write_bytes(pal_src.read_bytes())

    old_samples = st.SAMPLES
    st.SAMPLES = sdir
    try:
        all_metrics = {}
        for anim in VARIANTS:
            layers = st.cycles_for(man, anim, anim)
            m = st.analyze(anim, anim, N_FRAMES, layers)
            all_metrics[anim] = {'layers': layers, 'dirs': m}
            print(f'{anim}: max weapon-body gap '
                  f'{max(max(f["weapon_body_gap"] for f in m[d]["frames"] if f["weapon_body_gap"] is not None) for d in range(DIRS)):.2f} px')
        strips = render_strips(all_metrics, rth, scratch / 'variants/sheets')
        if args.pack_review_dir:
            pdir = Path(args.pack_review_dir)
            pdir.mkdir(parents=True, exist_ok=True)
            for p in strips:
                Image.open(p).save(pdir / Path(p).name, optimize=True)
    finally:
        st.SAMPLES = old_samples

    (scratch / 'variants').mkdir(parents=True, exist_ok=True)
    ser = {k: {'layers': [{'resource': L['resource'], 'role': L['role']} for L in v['layers']],
               'dirs': v['dirs']} for k, v in all_metrics.items()}
    (scratch / 'variants' / 'trajectory.json').write_text(json.dumps(ser, indent=1))
    a1_ref = Path(__file__).resolve().parent / 'experiments/sprite-anim-study-trajectory.json'
    summary = variant_summary({k: {'layers': v['layers'], 'dirs': v['dirs']} for k, v in all_metrics.items()}, a1_ref)
    summary['palette'] = {'name': 'hmf_l', 'values': values}
    summary['weapon_detached_rule'] = 'weapon_body_gap_px > 4 (in-hand / adjacent is 1-3 px)'
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=1))
    print('wrote', out)
    print(json.dumps({k: (v.get('max_weapon_body_gap_px') if isinstance(v, dict) else v) for k, v in summary.items()}, indent=1))


if __name__ == '__main__':
    main()
