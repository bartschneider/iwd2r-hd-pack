#!/usr/bin/env python3
"""Build prompt-ready per-frame choreography for human_fighter_axe walk and
attack_slash from the composited source layers + trajectory metrics."""
from __future__ import annotations

import json
from pathlib import Path

SCRATCH = Path.home() / 'hd-exp/sprite-pilot/anim-study'
_HERE = Path(__file__).resolve().parent
REPO = _HERE.parent if ((_HERE.parent / 'pipeline').exists()) else Path.home() / 'source/iwd2r-hd-pack-worktrees/s40a'
TRAJ = json.loads((SCRATCH / 'source_trajectory.json').read_text())

COMPASS = ['S', 'SSW', 'SW', 'SWW', 'W', 'NWW', 'NW', 'NNW', 'N']

FACING = {
    0: 'front view facing directly toward the viewer',
    1: 'front view turned slightly toward the viewer-left',
    2: 'three-quarter front view turned to the viewer-left',
    3: 'three-quarter front view turned toward the viewer-left, nearly in profile',
    4: 'left profile view facing the viewer-left',
    5: 'three-quarter back view turned away to the viewer-left',
    6: 'three-quarter back view facing away to the viewer-left',
    7: 'back view turned slightly to the viewer-left, mostly seen from behind',
    8: 'full back view seen from directly behind',
}

# ------------------------------------------------------------------ walk
WALK_AXE = {
    0: 'battle axe carried upright in his right hand at his right side (viewer-left), blade up, bobbing only a few pixels with the stride',
    1: 'battle axe carried in his right hand at his right side (viewer-left), angled up-left across his flank, bobbing a few pixels with the stride',
    2: 'battle axe carried in his right hand across the front of his body, shaft diagonal with the blade pointing up-left, bobbing gently with the stride',
    3: 'battle axe carried in his right hand at his right side, held nearly horizontal pointing forward-left with the blade leading, bobbing gently',
    4: 'battle axe carried in his right hand at shoulder height, held horizontal pointing forward-left with the blade leading, bobbing a few pixels with the stride',
    5: 'battle axe carried in his right hand behind him at his right side, shaft nearly horizontal pointing back-left, only a thin edge visible as it bobs',
    6: 'battle axe carried in his right hand on the far side of his body, mostly hidden — only a small edge of the axehead peeks past his right shoulder, bobbing with the stride',
    7: 'battle axe carried at his right side, seen almost edge-on from behind — only a small dark sliver beside his right shoulder bobbing with the stride',
    8: 'battle axe carried in his right hand at his right side, mostly hidden behind his arm and torso from behind — only a thin vertical edge peeks out beside his shoulder, bobbing with the stride',
}

# (leading-side note per frame, body-action phrase)
WALK_BODY = {
    0: ('first step of the walk cycle, right leg reaching forward in the facing direction with the boot planted, left leg trailing behind, torso upright and leaning slightly into the step, arms swinging at his sides',
        'first stride contact'),
    1: ('weight rolling onto the forward right foot, right leg extended taking the stride, left leg pushing off and lifting behind, hips and shoulders bobbing',
        'first stride drive'),
    2: ('left leg swinging through to close the stride, weight over the right foot, torso dipping slightly as the legs pass',
        'closing the first stride'),
    3: ('passing pose, legs together under the body, trailing foot lifting off to swing forward, torso at its lowest dip',
        'passing pose'),
    4: ('left leg reaching forward to plant, stride opening again, torso rising into the next step',
        'second stride lead'),
    5: ('second step of the walk cycle, left leg planted forward in the facing direction with the boot grounded, right leg trailing behind, arms swinging',
        'second stride contact'),
    6: ('weight rolling onto the forward left foot, left leg extended taking the stride, right leg pushing off behind, torso bobbing',
        'second stride drive'),
    7: ('right leg swinging forward to close the stride, weight on the left foot, torso dipping slightly as the legs pass',
        'closing the second stride'),
    8: ('passing pose, legs together under the body, swing foot coming through, torso at its lowest dip',
        'passing pose'),
    9: ('right leg reaching forward again to begin the next stride, stride opening, torso rising into the loop',
        'loop transition'),
}

# ------------------------------------------------------------------ attack
# body pose phrase for each frame (shared across facings; facing prefix
# differs per direction)
ATK_BODY = {
    0: 'ready stance with knees slightly bent and feet apart, torso upright, facing his target',
    1: 'weight shifting as he starts the toss, torso turning slightly, right arm swinging up from his side, left arm bent for balance, knees straightening',
    2: 'stretched tall on his toes, right arm thrown up overhead after the axe, left arm bent across his chest, head tilted back looking up',
    3: 'fully extended, right arm raised high tracking the axe, left arm held out for balance, torso twisted, feet planted',
    4: 'stretched tall on his toes, right arm reaching straight up, left arm held out for balance, chest lifted and back arched slightly',
    5: 'beginning to rock forward, right arm still raised tracking the spinning axe, left arm coming down, knees loosening',
    6: 'leaning forward, right arm reaching up and forward to meet the falling axe, left arm dropping, knees bent, body coiling',
    7: 'lunging forward into the strike, torso pitched low, head down, right arm thrust out forward at full stretch, left arm trailing behind, knees bent, rear leg extended',
    8: 'deep crouch at the end of the slash, hunched forward with head down, right arm swung low in front, left arm braced, knees deeply bent, weight over his shadow',
    9: 'still crouched low, torso beginning to lift and turn, right arm sweeping out to his right side, head lifting',
    10: 'bent low but rising, torso straightening up, right arm reaching out to his right side, knees still bent',
    11: 'rising out of the crouch, chest lifting, right arm raised out to his right side, left arm balancing, legs straightening',
    12: 'nearly upright, right arm raised out to his right side to receive the axe, feet stepping under him, chest opening',
    13: 'upright ready stance, feet settling apart, right arm lowering back to his side with the axe at guard',
}

# Weapon layer choreography per direction x frame. Screen-side cues are
# derived from the measured weapon centroid relative to the anchor.
ATK_WPN = {
    0: [  # S: his right = viewer-left; forward strike = down-screen toward viewer
        'battle axe held low in his right hand at his right side (viewer-left), blade angled down-left',
        'battle axe leaving his right hand and rising vertically just above it, blade up',
        'right hand empty, battle axe flying high in mid-air above his head, nearly edge-on and spinning',
        'right hand empty, battle axe spinning in mid-air at the top of its arc directly above his head, seen nearly end-on as a compact rotating shape',
        'right hand empty, battle axe still spinning at its apex above his head, blade face turning through the air',
        'right hand empty, battle axe starting its descent above his head, edge-on and rotating',
        'right hand empty, battle axe dropping and tilting diagonally over his right side (viewer-left), blade swinging down toward his raised hand',
        'battle axe caught back in his right hand and swung forward at arm\'s length in front of him, vertical with the blade down, pointing down-screen toward the viewer below his feet',
        'battle axe swept low in front of his body toward the viewer, vertical at his feet',
        'battle axe airborne again to his right side (viewer-left) at hip height, tumbling up from the low slash',
        'battle axe airborne out to his right side (viewer-left) at waist height, rotating in the air',
        'battle axe airborne at shoulder height out to his right side (viewer-left), spinning in an arc toward his head',
        'battle axe coming back around at head height to his right side (viewer-left), closing on his right hand',
        'battle axe settling back into his right hand at his right side (viewer-left), blade angled down as he returns to guard',
    ],
    1: [  # SSW: mostly front, slightly viewer-left
        'battle axe held low in his right hand at his right side (viewer-left), blade angled down-left',
        'battle axe leaving his right hand and rising vertically just above it, blade up',
        'right hand empty, battle axe high in mid-air above his head, tilted and spinning',
        'right hand empty, battle axe spinning at the top of its arc above him, turning edge-on',
        'right hand empty, battle axe at the apex of its spin above his head, rotating',
        'right hand empty, battle axe tipping over at the top of its arc above him, starting to drop',
        'right hand empty, battle axe dropping vertically above his right side (viewer-left), blade down',
        'battle axe caught in his right hand and thrust down-forward in front of him toward the viewer, angled down-left',
        'battle axe swept low in front of him toward the viewer, angled down-left',
        'battle axe airborne again out to his right side (viewer-left) at hip height, tumbling',
        'battle axe airborne to his right side (viewer-left) at waist height, nearly edge-on',
        'battle axe airborne out to his right side (viewer-left) at shoulder height, spinning diagonally',
        'battle axe sweeping back toward his right hand at head height on his right side (viewer-left)',
        'battle axe settling into his right hand at his right side (viewer-left), angled up-left',
    ],
    2: [  # SW: 3/4 front left; toss arcs up-right/behind then forward-left
        'battle axe held low in his right hand beside his hip, shaft near-horizontal pointing forward-left',
        'battle axe leaving his right hand and rising vertically just above it, blade up',
        'right hand empty, battle axe rising high in mid-air up and to the right behind him (viewer-right), spinning',
        'right hand empty, battle axe high in the air behind his right shoulder (viewer-right), spinning horizontally',
        'right hand empty, battle axe at the top of its arc behind and above his right shoulder (viewer-right), spinning',
        'right hand empty, battle axe high behind him (viewer-right), spinning as it starts to come forward',
        'right hand empty, battle axe swinging forward over his head from behind, tilted diagonally above him',
        'battle axe caught in his right hand and slashed forward down-left toward the viewer-left at arm\'s length, blade leading',
        'battle axe swept low in front of his body, pointing down-left',
        'right hand empty, battle axe on the far side of his body, only a tiny spinning glint visible high above his head',
        'right hand empty, battle axe still mostly hidden behind his head and shoulder, only a speck high above him',
        'right hand empty, battle axe peeking as a thin horizontal glint above his head while spinning around his right side',
        'battle axe swinging around at head height above his right side, a thin sliver as it nears his hand',
        'battle axe settled into his right hand out in front-left of his shoulder, shaft horizontal',
    ],
    3: [  # SWW
        'battle axe held low in his right hand in front of his hip, shaft horizontal pointing left',
        'battle axe leaving his right hand and rising vertically just above it, blade up',
        'right hand empty, battle axe flying high up and behind him to the right (viewer-right), spinning diagonally',
        'right hand empty, battle axe high behind his right shoulder (viewer-right), spinning face-on',
        'right hand empty, battle axe at its apex behind and above his right shoulder (viewer-right), spinning',
        'right hand empty, battle axe high behind him (viewer-right), spinning horizontally as it starts forward',
        'right hand empty, battle axe swinging forward over his head from behind, diagonal above him',
        'battle axe caught in his right hand and slashed forward-left at arm\'s length, shaft diagonal down-left, blade leading',
        'battle axe swept low in front of him, angled down-left',
        'right hand empty, battle axe hidden behind his head and torso with only a tiny glint above',
        'right hand empty, battle axe spinning on the far side of his body, a small glint above his head',
        'right hand empty, battle axe peeking over the top of his head as it spins around behind him',
        'battle axe swinging around at head height behind his right shoulder, about to return to his hand',
        'battle axe settled into his right hand at shoulder height, shaft horizontal pointing left',
    ],
    4: [  # W: left profile; his right = far side; toss up-behind (viewer-right) then over head
        'battle axe held low in his right hand in front of his hip, angled forward-left',
        'battle axe leaving his right hand and rising vertically above his head, blade up',
        'right hand empty, battle axe flying high in mid-air behind him to the right (viewer-right), horizontal and spinning',
        'right hand empty, battle axe high behind his back (viewer-right), spinning diagonally',
        'right hand empty, battle axe at the top of its arc behind his back (viewer-right), spinning diagonally',
        'right hand empty, battle axe high behind his back (viewer-right), spinning as it begins to swing forward',
        'right hand empty, battle axe directly overhead above his head, spinning horizontally',
        'battle axe caught in his right hand and slashed straight forward to the viewer-left at arm\'s length, shaft horizontal with the blade leading forward-left',
        'battle axe pulled low and close in front of his chest, foreshortened, following through the slash',
        'right hand empty, battle axe swinging up behind his back — only a few glint pixels visible just above and behind his head',
        'right hand empty, battle axe spinning up behind his head (viewer-right), only a small diagonal sliver visible above him',
        'right hand empty, battle axe still spinning behind his head and shoulder (viewer-right), a tiny glint visible',
        'battle axe coming back around at head height behind his shoulder (viewer-right), a sliver appearing as it nears his hand',
        'battle axe settling back at his right hand near his shoulder, edge-on and angled back-right',
    ],
    5: [  # NWW
        'battle axe held at his right shoulder, mostly hidden behind his body — only a small part of the axehead visible',
        'battle axe tossed straight up above his right shoulder, vertical with the blade up',
        'right hand empty, battle axe rising high in mid-air up and to the right behind him (viewer-right), horizontal and spinning',
        'right hand empty, battle axe high behind his right side (viewer-right), spinning diagonally',
        'right hand empty, battle axe at the top of its arc behind his right side (viewer-right), spinning diagonally',
        'right hand empty, battle axe high behind his right side, horizontal and spinning as it starts forward',
        'right hand empty, battle axe swinging over his head from behind, horizontal above him',
        'battle axe caught in his right hand and slashed forward to the viewer-left at arm\'s length, horizontal with the blade leading',
        'battle axe drawn low in front of his body, foreshortened after the slash',
        'right hand empty, battle axe swinging up on the far side of his body, a small diagonal glint at shoulder height',
        'right hand empty, battle axe spinning up behind his right shoulder (viewer-right), thin diagonal sliver above him',
        'right hand empty, battle axe still spinning up behind his right shoulder (viewer-right), small glint',
        'battle axe swinging around behind his right shoulder (viewer-right), a sliver nearing his hand',
        'battle axe settling at his right hand near his shoulder, edge-on, pointing back-right',
    ],
    6: [  # NW
        'battle axe held at his right side, almost completely hidden behind his body — only a tiny sliver visible',
        'battle axe tossed straight up high above his head, vertical with the blade up',
        'right hand empty, battle axe flying high up and to the right behind him (viewer-right), spinning diagonally',
        'right hand empty, battle axe high behind his right shoulder (viewer-right), spinning',
        'right hand empty, battle axe at the top of its arc behind and above his right shoulder (viewer-right), spinning',
        'right hand empty, battle axe high behind his right side (viewer-right), spinning and turning horizontal',
        'right hand empty, battle axe sweeping over his head from behind, horizontal above him',
        'battle axe caught in his right hand and slashed forward to the viewer-left, foreshortened to a small compacts axehead at arm\'s length',
        'battle axe hidden in front of his body at the bottom of the slash (weapon fully behind his torso)',
        'right hand empty, battle axe coming back up on his right side, small angled shape at shoulder height (viewer-right)',
        'right hand empty, battle axe spinning up behind his right shoulder (viewer-right), larger angled shape above him',
        'right hand empty, battle axe swinging around behind him to the right (viewer-right), spinning',
        'battle axe coming around to his right hand at shoulder height (viewer-right), spinning',
        'battle axe settling back at his right hand near his shoulder (viewer-right), edge-on vertical',
    ],
    7: [  # NNW
        'battle axe held upright at his right side (viewer-right), seen edge-on beside his shoulder',
        'battle axe tossed straight up above his right shoulder (viewer-right), vertical with the blade up',
        'right hand empty, battle axe rising high in mid-air above his right shoulder (viewer-right), tilted and spinning',
        'right hand empty, battle axe spinning vertically right beside his raised right hand (viewer-right)',
        'right hand empty, battle axe spinning high above his right shoulder (viewer-right), tilted',
        'right hand empty, battle axe high behind him to the right (viewer-right), spinning diagonally',
        'right hand empty, battle axe sweeping over his head from the right, horizontal above him (viewer-right)',
        'battle axe slashed forward in front of him, foreshortened to a small glint at the far left edge of his shoulder',
        'battle axe hidden in front of his body at the bottom of the slash (weapon fully behind his torso)',
        'right hand empty, battle axe swinging around at his right side (viewer-right), angled down-right',
        'right hand empty, battle axe spinning out to his right side (viewer-right) at shoulder height',
        'right hand empty, battle axe swinging around to his right side (viewer-right), blade out',
        'battle axe coming back into his right hand at his side (viewer-right), horizontal',
        'battle axe settled in his right hand at his side (viewer-right), held up at the guard',
    ],
    8: [  # N
        'battle axe held up at his right side (viewer-right), blade up, edge-on',
        'battle axe tossed straight up above his right shoulder (viewer-right), vertical with the blade up',
        'right hand empty, battle axe high above him to the right (viewer-right), vertical and spinning',
        'right hand empty, battle axe spinning vertically just above his raised right hand (viewer-right)',
        'right hand empty, battle axe spinning at the top of the toss beside his raised right hand (viewer-right), vertical',
        'right hand empty, battle axe high above his raised right hand (viewer-right), vertical and spinning',
        'right hand empty, battle axe tilting over above his right shoulder (viewer-right) as it starts down',
        'battle axe hidden in front of his body at the strike (weapon fully behind his torso, empty back view)',
        'right hand empty, battle axe low at his right side (viewer-right), only a small vertical sliver visible',
        'right hand empty, battle axe swinging up from low on his right side (viewer-right), spinning',
        'right hand empty, battle axe spinning out to his right side (viewer-right) at shoulder height',
        'right hand empty, battle axe swinging around to his right side (viewer-right), blade out',
        'battle axe coming back into his right hand at his side (viewer-right), horizontal',
        'battle axe settled in his right hand at his right side (viewer-right), held up at the guard',
    ],
}

# fix typo in dir6 f7
ATK_WPN[6][7] = ATK_WPN[6][7].replace('small compacts axehead', 'small compact axehead')

# beat labels (shared across directions)
ATK_BEAT = {
    0: 'guard',
    1: 'toss / release',
    2: 'axe airborne: rising above head',
    3: 'axe airborne: spinning at apex',
    4: 'axe airborne: spinning at apex',
    5: 'axe airborne: tipping over from apex',
    6: 'axe airborne: dropping / swinging down',
    7: 'catch + forward strike',
    8: 'low follow-through',
    9: 'recovery: axe swings up again on his right side',
    10: 'recovery: axe airborne, body rising',
    11: 'recovery: axe arcs back toward hand',
    12: 'recovery: axe returns to hand',
    13: 'settle to guard',
}

WALK_BEAT = {k: v[1] for k, v in WALK_BODY.items()}


def prompt(facing, body, weapon=None):
    s = f'{facing}, {body}'
    if weapon:
        s += f', {weapon}'
    return s


def build():
    out = {
        'schema_version': 1,
        'creature': 'human_fighter_axe',
        'display_name': 'Male human fighter (armor 1) with battle axe',
        'source': 'composited source BAM layers (body + weapon at shared anchor); metrics from source_trajectory.json',
        'prompt_style': 'same lowercase comma-separated pose phrasing as pipeline/sprite_gen_anim.py FRAME_POSES; FLUX 3 stage wraps this as "Pose: <sentence>. (frame i of N)" after its identity/style preamble',
        'timing': {
            'bam_frame_durations': None,
            'fps': None,
            'manifest_durations': None,
            'evidence': 'BAM v1 header is 24 bytes (frames, cycles, transparent, table/palette/frame-list offsets); FRAMEENTRY is width/height/centre_x/centre_y/offset; SEQUENCEENTRY is frames + starting_frame; there is no duration/fps field in the BAM or in the sample manifest (pipeline/experiments/sprite-frames.md note 8: "BAM V1 stores no frame durations; timing comes from the engine animation code").',
            'note': 'Playback rate is set by the engine animation code, not stored in these files. pipeline/sprite_gen_anim.py uses 120 ms/frame only as a preview GIF/APNG export convention (duration_ms=120), not source timing. Frame counts: walk 10, attack_slash 14.',
        },
        'animations': {},
    }
    for action in ('walk', 'attack'):
        N = 10 if action == 'walk' else 14
        dirs = {}
        for d in range(9):
            entries = []
            traj = TRAJ['actions'][action]['dirs'][d]
            for k in range(N):
                if action == 'walk':
                    body = WALK_BODY[k][0]
                    wpn = WALK_AXE[d]
                    beat = WALK_BEAT[k]
                else:
                    body = ATK_BODY[k]
                    wpn = ATK_WPN[d][k]
                    beat = ATK_BEAT[k]
                p = prompt(FACING[d], body, wpn)
                fr = traj['frames'][k]
                entries.append({
                    'frame': k,
                    'beat': beat,
                    'prompt': p,
                    'weapon_state': ('none_all_transparent_frame' if fr['weapon'] is None else
                                     'holding_or_adjacent' if (fr['weapon_body_gap'] is not None and fr['weapon_body_gap'] <= 4.0) else
                                     'airborne_or_occluded_fragment'),
                    'weapon_centroid_anchor_rel': None if fr['weapon'] is None else fr['weapon']['centroid'],
                    'weapon_bbox_size': None if fr['weapon'] is None else fr['weapon']['size'],
                    'weapon_axis_deg': None if fr['weapon'] is None else fr['weapon'].get('axis_deg'),
                    'weapon_body_gap_px': fr['weapon_body_gap'],
                    'body_centroid_anchor_rel': fr['body']['centroid'],
                    'body_bbox_size': fr['body']['size'],
                })
            dirs[str(d)] = {
                'dir': d,
                'compass': COMPASS[d],
                'facing_prompt': FACING[d],
                'frames': entries,
            }
        anim_name = 'walk' if action == 'walk' else 'attack_slash'
        out['animations'][action] = {
            'animation': anim_name,
            'body_resource': 'CDMB1G11' if action == 'walk' else 'CDMB1A1',
            'weapon_resource': 'WQLAXG1' if action == 'walk' else 'WQLAXA1',
            'frame_count': N,
            'dirs': dirs,
        }
    return out


def markdown_table(ch):
    lines = []
    lines.append('| anim | dir | frame | beat | prompt sentence |')
    lines.append('|---|---|---:|---|---|')
    for action in ('walk', 'attack'):
        a = ch['animations'][action]
        for d in range(9):
            for fr in a['dirs'][str(d)]['frames']:
                p = fr['prompt'].replace('|', '\\|')
                lines.append(f"| {action} | {d} {COMPASS[d]} | {fr['frame']:02d} | {fr['beat']} | {p} |")
    return '\n'.join(lines) + '\n'


if __name__ == '__main__':
    ch = build()
    (SCRATCH / 'choreography.json').write_text(json.dumps(ch, indent=1))
    (SCRATCH / 'choreography_table.md').write_text(markdown_table(ch))
    n = sum(len(a['dirs'][str(d)]['frames']) for a in ch['animations'].values() for d in range(9))
    print('wrote choreography.json + choreography_table.md, sentences:', n)
