#!/usr/bin/env python3
"""Blender-side builder/renderer for the 3D sprite pilot (human fighter + axe).

Runs INSIDE Blender (headless):

  /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup \
      --python pipeline/blender/sprite_blender_3d.py -- \
      --out ~/hd-exp/sprite-pilot/blender-3d/renders \
      --meta ~/hd-exp/sprite-pilot/blender-3d/render_meta.json

What it builds (all procedural, no external assets):
  * crude blocky human fighter from box primitives (head, hair/beard, torso
    cuirass, pauldrons, tunic, arms, hands, leather trousers, boots) with
    flat per-material colours matching the runtime `hmf_l` semantic blocks
    (skin, metal, leather, cloth, hair) plus a black ground-shadow blob;
  * a battle axe mesh (handle + blade + back spike), parented to the
    `hand.R` bone;
  * a simple armature (root, spine, head, upper_arm/forearm/hand .R/.L,
    thigh/shin/foot .R/.L) with rigid vertex-group skinning (weight 1);
  * two actions from PR #21 choreography: `walk` (10 frames, legs alternate,
    arms swing, axe carried at the right side) and `attack_slash` (14 frames,
    guard -> toss -> airborne spin -> catch + forward strike -> low
    follow-through -> recovery arc -> guard).  Airborne axe frames are keyed
    independently from the measured per-direction weapon centroids/axes in
    `pipeline/experiments/sprite-anim-study-trajectory.json`; held frames sit
    at the rigged right hand with screen-plane orientation from the measured
    weapon axis.
  * a fixed camera mimicking the BG character camera: downward pitch 48 deg,
    50 mm slight perspective, 512x512 transparent RGBA, character rig rotated
    around Z in 22.5 deg steps for the 9 BAM directions (dir0 S faces camera,
    dir4 W faces viewer-left = -X, dir8 N faces away).

Rendering uses Blender Workbench in FLAT material-colour mode (no textures,
no lights, deterministic diffuse colours converted sRGB -> linear so the PNG
pixels equal the chosen sRGB material colours) with `Standard` view transform
and transparent film.

Outputs (scratch): renders/{action}_dir{d}_f{k:02d}.png (512x512 RGBA),
render_meta.json (camera projection, anchor pixel, world/source-px scale,
per-frame render seconds).  Post-processing / downscale / palette / metrics
live in pipeline/sprite_blender_3d.py.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

import bpy
from mathutils import Matrix, Quaternion, Vector
from bpy_extras.object_utils import world_to_camera_view

HERE = Path(__file__).resolve()
REPO = HERE.parent.parent.parent
TRAJ_PATH = REPO / 'pipeline' / 'experiments' / 'sprite-anim-study-trajectory.json'
COMPASS = ['S', 'SSW', 'SW', 'SWW', 'W', 'NWW', 'NW', 'NNW', 'N']
ACTIONS = [('walk', 10), ('attack', 14)]
DIR_STEP_DEG = 22.5

# ---------------------------------------------------------------- colours
# sRGB 0..255 colours chosen to land in the semantic runtime blocks used by
# g3.semantic_blocks (skin / metal / leather / cloth / hair) and be close to
# the hmf_l ramp tones.  Converted to linear for material.diffuse_color so the
# Standard-view render writes these exact sRGB values.
MATERIALS_SRGB = {
    'skin':        (216, 153, 105),
    'skin_dark':   (198, 132,  89),
    'hair':        ( 52,  34,  25),
    'metal_blade': (235, 236, 238),
    'metal_light': (160, 162, 164),
    'metal_mid':   (123, 127, 130),
    'metal_dark':  ( 73,  75,  74),
    'cloth':       ( 52,  68,  48),
    'cloth_dark':  ( 54,  62,  70),
    'leather':     (120,  92,  77),
    'leather_dark': ( 80,  55,  42),
    'shadow':      (  0,   0,   0),
}


def srgb_to_linear(c):
    c = c / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def make_materials():
    mats = {}
    for name, rgb in MATERIALS_SRGB.items():
        m = bpy.data.materials.new('mat_' + name)
        m.use_nodes = True
        lin = tuple(srgb_to_linear(c) for c in rgb) + (1.0,)
        m.diffuse_color = lin
        bsdf = m.node_tree.nodes.get('Principled BSDF')
        if bsdf is not None:
            bsdf.inputs['Base Color'].default_value = lin
            bsdf.inputs['Roughness'].default_value = 0.9
        mats[name] = m
    return mats


# ---------------------------------------------------------------- mesh helpers

def add_box(verts, faces, mat_ids, center, size, mat_id):
    cx, cy, cz = center
    sx, sy, sz = size
    x0, x1 = cx - sx / 2, cx + sx / 2
    y0, y1 = cy - sy / 2, cy + sy / 2
    z0, z1 = cz - sz / 2, cz + sz / 2
    b = len(verts)
    verts.extend([(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
                  (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)])
    for f in [(0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1),
              (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)]:
        faces.append(tuple(b + i for i in f))
        mat_ids.append(mat_id)


def make_box_object(name, boxes, mats, armature=None, bone=None):
    """boxes: [(center, size, mat_name)] -> one mesh object in rest-world space."""
    verts, faces, mat_ids = [], [], []
    mat_order = []
    for center, size, mname in boxes:
        if mname not in mat_order:
            mat_order.append(mname)
        add_box(verts, faces, mat_ids, center, size, mat_order.index(mname))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    for mname in mat_order:
        mesh.materials.append(mats[mname])
    for p, mid in zip(mesh.polygons, mat_ids):
        p.material_index = mid
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    if armature is not None and bone is not None:
        vg = obj.vertex_groups.new(name=bone)
        vg.add(list(range(len(verts))), 1.0, 'REPLACE')
        mod = obj.modifiers.new('Armature', 'ARMATURE')
        mod.object = armature
        obj.parent = armature
        obj.matrix_parent_inverse = Matrix.Identity(4)
    return obj


# ---------------------------------------------------------------- model

def build_body(arm, mats):
    """Blocky human fighter.  Character faces -Y, feet on z=0, height ~1.79."""
    parts = []

    def part(name, bone, boxes):
        ob = make_box_object(name, boxes, mats, arm, bone)
        parts.append(ob)
        return ob

    # torso / pelvis (root = pelvis, spine = torso + pauldrons + belt)
    part('pelvis', 'root', [((0, 0, 0.86), (0.36, 0.25, 0.22), 'cloth_dark')])
    part('torso', 'spine', [
        ((0, 0, 1.17), (0.44, 0.27, 0.38), 'metal_mid'),
        ((0, 0, 0.97), (0.41, 0.28, 0.07), 'leather_dark'),       # belt
        ((0.29, 0, 1.32), (0.18, 0.25, 0.13), 'metal_light'),      # pauldrons
        ((-0.29, 0, 1.32), (0.18, 0.25, 0.13), 'metal_light'),
        ((0, -0.145, 1.20), (0.20, 0.04, 0.22), 'metal_light'),    # chest plate accent
    ])
    # head + hair/beard
    part('head', 'head', [
        ((0, 0, 1.40), (0.12, 0.12, 0.09), 'skin'),                # neck
        ((0, 0, 1.58), (0.32, 0.30, 0.34), 'skin'),                # head
        ((0, -0.16, 1.56), (0.06, 0.05, 0.08), 'skin_dark'),       # nose
        ((0, 0.01, 1.74), (0.34, 0.32, 0.10), 'hair'),             # hair cap
        ((0, 0.15, 1.60), (0.32, 0.06, 0.24), 'hair'),             # hair back
        ((0, -0.145, 1.51), (0.24, 0.06, 0.14), 'hair'),           # beard
        ((0, -0.155, 1.63), (0.26, 0.03, 0.05), 'hair'),           # brow
    ])
    # arms (right = -X, holds the axe; left = +X)
    for side, sx in (('R', -1.0), ('L', 1.0)):
        part(f'upper_arm.{side}', f'upper_arm.{side}', [
            ((sx * 0.30, 0, 1.17), (0.15, 0.17, 0.28), 'cloth'),
        ])
        part(f'forearm.{side}', f'forearm.{side}', [
            ((sx * 0.31, 0, 0.93), (0.14, 0.16, 0.26), 'leather'),
        ])
        part(f'hand.{side}', f'hand.{side}', [
            ((sx * 0.31, 0, 0.74), (0.13, 0.14, 0.14), 'skin'),
        ])
    # legs (trousers leather, shins/boots dark leather)
    for side, sx in (('R', -1.0), ('L', 1.0)):
        part(f'thigh.{side}', f'thigh.{side}', [
            ((sx * 0.11, 0, 0.68), (0.17, 0.19, 0.40), 'leather'),
        ])
        part(f'shin.{side}', f'shin.{side}', [
            ((sx * 0.11, 0, 0.29), (0.15, 0.16, 0.38), 'leather_dark'),
        ])
        part(f'foot.{side}', f'foot.{side}', [
            ((sx * 0.11, -0.06, 0.06), (0.16, 0.30, 0.12), 'leather_dark'),
        ])
    return parts


def build_axe(mats):
    """Battle axe in local coords: grip at origin, shaft +Z (blade at +Z),
    blade extends +X, thickness Y.  Length 0.74, blade ~0.30."""
    boxes = [
        ((0, 0, 0.08), (0.055, 0.055, 0.74), 'leather_dark'),      # handle
        ((0, 0, -0.05), (0.07, 0.07, 0.10), 'leather'),            # grip wrap
        ((0.15, 0, 0.37), (0.26, 0.055, 0.22), 'metal_blade'),     # blade
        ((0.285, 0, 0.37), (0.05, 0.065, 0.26), 'metal_blade'),    # cutting edge
        ((-0.06, 0, 0.37), (0.08, 0.05, 0.08), 'metal_dark'),      # back spike
        ((0, 0, 0.45), (0.08, 0.07, 0.05), 'metal_light'),         # top cap
    ]
    return make_box_object('Axe', boxes, mats)


def build_shadow(mats):
    """Flat black ground-shadow blob (rendered black -> shadow palette index 1)."""
    # a thin flattened box is a clean area for coverage-tested downscale;
    # rounded via 3 overlapping boxes (ellipse-like silhouette)
    boxes = [
        ((0.0, 0.0, 0.006), (0.80, 0.30, 0.012), 'shadow'),
        ((0.17, 0.0, 0.006), (0.46, 0.24, 0.012), 'shadow'),
        ((-0.17, 0.0, 0.006), (0.46, 0.24, 0.012), 'shadow'),
    ]
    return make_box_object('Shadow', boxes, mats)


# ---------------------------------------------------------------- armature

BONES = [
    # name, head, tail, parent
    ('root',        (0, 0, 0.00),        (0, 0, 0.20),        None),
    ('spine',       (0, 0, 0.90),        (0, 0, 1.36),        'root'),
    ('head',        (0, 0, 1.36),        (0, 0, 1.76),        'spine'),
    ('upper_arm.R', (-0.29, 0, 1.30),    (-0.31, 0, 1.05),    'spine'),
    ('forearm.R',   (-0.31, 0, 1.05),    (-0.31, 0, 0.81),    'upper_arm.R'),
    ('hand.R',      (-0.31, 0, 0.81),    (-0.31, 0, 0.67),    'forearm.R'),
    ('upper_arm.L', (0.29, 0, 1.30),     (0.31, 0, 1.05),     'spine'),
    ('forearm.L',   (0.31, 0, 1.05),     (0.31, 0, 0.81),     'upper_arm.L'),
    ('hand.L',      (0.31, 0, 0.81),     (0.31, 0, 0.67),     'forearm.L'),
    ('thigh.R',     (-0.11, 0, 0.88),    (-0.11, 0, 0.48),    'root'),
    ('shin.R',      (-0.11, 0, 0.48),    (-0.11, 0, 0.10),    'thigh.R'),
    ('foot.R',      (-0.11, 0, 0.10),    (-0.11, -0.18, 0.04), 'shin.R'),
    ('thigh.L',     (0.11, 0, 0.88),     (0.11, 0, 0.48),     'root'),
    ('shin.L',      (0.11, 0, 0.48),     (0.11, 0, 0.10),     'thigh.L'),
    ('foot.L',      (0.11, 0, 0.10),     (0.11, -0.18, 0.04), 'shin.L'),
]


def build_armature():
    arm_data = bpy.data.armatures.new('FighterRig')
    arm = bpy.data.objects.new('FighterRig', arm_data)
    bpy.context.collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    arm.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT')
    ebs = {}
    for name, head, tail, parent in BONES:
        eb = arm_data.edit_bones.new(name)
        eb.head = Vector(head)
        eb.tail = Vector(tail)
        ebs[name] = eb
    for name, head, tail, parent in BONES:
        if parent:
            ebs[name].parent = ebs[parent]
            ebs[name].use_connect = False
    bpy.ops.object.mode_set(mode='OBJECT')
    arm.select_set(False)
    for pb in arm.pose.bones:
        pb.rotation_mode = 'QUATERNION'
    return arm


# ---------------------------------------------------------------- poses

def q_world_axes(rx, ry, rz):
    """Armature-space rotation from degrees (Z @ Y @ X)."""
    qx = Quaternion((1, 0, 0), math.radians(rx))
    qy = Quaternion((0, 1, 0), math.radians(ry))
    qz = Quaternion((0, 0, 1), math.radians(rz))
    return qz @ qy @ qx


def set_bone_rot(arm, bone, rx, ry, rz):
    pb = arm.pose.bones[bone]
    rest_q = pb.bone.matrix_local.to_quaternion()
    q_world = q_world_axes(rx, ry, rz)
    pb.rotation_quaternion = rest_q.inverted() @ q_world @ rest_q


def apply_pose(arm, pose):
    for bone, (rx, ry, rz) in pose.get('bones', {}).items():
        set_bone_rot(arm, bone, rx, ry, rz)
    loc = pose.get('loc', (0.0, 0.0, 0.0))
    arm.location = Vector(loc)


def walk_pose(k):
    """10-frame walk cycle, two strides (right lead first, left lead second)."""
    phase = 2.0 * math.pi * k / 10.0
    c, s = math.cos(phase), math.sin(phase)
    # swing-leg knee bends (right lead table, left shifted half a cycle)
    knee_r_tab = [4, 6, 12, 22, 18, 4, 8, 30, 36, 16]
    knee_r = knee_r_tab[k % 10]
    knee_l = knee_r_tab[(k + 5) % 10]
    thigh_r = -24.0 * c
    thigh_l = 24.0 * c
    bones = {
        'spine': (4.0, 0.0, 6.0 * s),
        'head': (2.0, 0.0, -3.0 * s),
        'upper_arm.R': (8.0 * c, 6.0, 0.0),
        'forearm.R': (-18.0, 0.0, 0.0),
        'hand.R': (0.0, 0.0, 0.0),
        'upper_arm.L': (-22.0 * c, -6.0, 0.0),
        'forearm.L': (-14.0 - 6.0 * max(0.0, -c), 0.0, 0.0),
        'thigh.R': (thigh_r, 0.0, 0.0),
        'shin.R': (knee_r, 0.0, 0.0),
        'foot.R': (-(thigh_r + knee_r) * 0.35, 0.0, 0.0),
        'thigh.L': (thigh_l, 0.0, 0.0),
        'shin.L': (knee_l, 0.0, 0.0),
        'foot.L': (-(thigh_l + knee_l) * 0.35, 0.0, 0.0),
    }
    z = 0.02 * math.cos(2.0 * phase) - 0.02
    return {'loc': (0.0, 0.0, z), 'bones': bones}


# attack_slash 14 frames (guard, toss, airborne spin f2-f6, catch+strike f7,
# low follow-through f8, recovery arc f9-f13).  Bone values (rx, ry, rz) deg;
# spine/head rx>0 = lean forward/look down, arms/legs rx<0 = swing forward.
ATTACK_TABLE = [
    # 0 guard
    {'loc': (0.00, 0.00, -0.04), 'spine': (6, 0, 0), 'head': (2, 0, 0),
     'uR': (-18, 8, 0), 'fR': (-24, 0, 0), 'uL': (-10, -8, 0), 'fL': (-20, 0, 0),
     'tR': (-8, 0, 0), 'tL': (-8, 0, 0), 'sR': (16, 0, 0), 'sL': (16, 0, 0),
     'ftR': (-8, 0, 0), 'ftL': (-8, 0, 0)},
    # 1 toss / release
    {'loc': (0.00, 0.00, -0.01), 'spine': (-2, 0, -6), 'head': (-4, 0, 0),
     'uR': (-105, 10, 0), 'fR': (-18, 0, 0), 'uL': (-25, -15, 0), 'fL': (-55, 0, 0),
     'tR': (-4, 0, 0), 'tL': (-4, 0, 0), 'sR': (8, 0, 0), 'sL': (8, 0, 0),
     'ftR': (-4, 0, 0), 'ftL': (-4, 0, 0)},
    # 2 airborne rising, stretched tall on toes, right arm up
    {'loc': (0.00, 0.00, 0.07), 'spine': (-6, 0, -4), 'head': (-10, 0, 0),
     'uR': (-160, 8, 0), 'fR': (-10, 0, 0), 'uL': (-40, -20, 0), 'fL': (-75, 0, 0),
     'tR': (0, 0, 0), 'tL': (0, 0, 0), 'sR': (0, 0, 0), 'sL': (0, 0, 0),
     'ftR': (18, 0, 0), 'ftL': (18, 0, 0)},
    # 3 apex, fully extended, left arm out for balance
    {'loc': (0.00, 0.00, 0.08), 'spine': (-4, 0, 8), 'head': (-8, 0, 0),
     'uR': (-168, 6, 0), 'fR': (-8, 0, 0), 'uL': (-15, -70, 0), 'fL': (-25, 0, 0),
     'tR': (-2, 0, 0), 'tL': (-2, 0, 0), 'sR': (4, 0, 0), 'sL': (4, 0, 0),
     'ftR': (16, 0, 0), 'ftL': (16, 0, 0)},
    # 4 apex, tall, back arched slightly
    {'loc': (0.00, 0.00, 0.07), 'spine': (-6, 0, 4), 'head': (-8, 0, 0),
     'uR': (-170, 6, 0), 'fR': (-6, 0, 0), 'uL': (-12, -55, 0), 'fL': (-20, 0, 0),
     'tR': (-2, 0, 0), 'tL': (-2, 0, 0), 'sR': (4, 0, 0), 'sL': (4, 0, 0),
     'ftR': (16, 0, 0), 'ftL': (16, 0, 0)},
    # 5 tipping over forward
    {'loc': (0.00, 0.00, 0.04), 'spine': (8, 0, 0), 'head': (-2, 0, 0),
     'uR': (-158, 8, 0), 'fR': (-14, 0, 0), 'uL': (-8, -35, 0), 'fL': (-18, 0, 0),
     'tR': (-8, 0, 0), 'tL': (-8, 0, 0), 'sR': (16, 0, 0), 'sL': (16, 0, 0),
     'ftR': (8, 0, 0), 'ftL': (8, 0, 0)},
    # 6 leaning forward, reaching up/forward to meet it, coiling
    {'loc': (0.00, -0.05, -0.03), 'spine': (24, 0, -4), 'head': (4, 0, 0),
     'uR': (-138, 8, 0), 'fR': (-20, 0, 0), 'uL': (5, -15, 0), 'fL': (-15, 0, 0),
     'tR': (-18, 0, 0), 'tL': (-18, 0, 0), 'sR': (34, 0, 0), 'sL': (34, 0, 0),
     'ftR': (-8, 0, 0), 'ftL': (-8, 0, 0)},
    # 7 catch + lunge forward strike, right arm thrust out, rear leg extended
    {'loc': (0.00, -0.26, -0.09), 'spine': (26, 0, -8), 'head': (18, 0, 0),
     'uR': (-95, 6, 0), 'fR': (-6, 0, 0), 'uL': (38, -10, 0), 'fL': (18, 0, 0),
     'tR': (-44, 0, 0), 'tL': (26, 0, 0), 'sR': (32, 0, 0), 'sL': (8, 0, 0),
     'ftR': (-10, 0, 0), 'ftL': (15, 0, 0)},
    # 8 deep crouch follow-through, right arm swung low in front
    {'loc': (0.00, -0.20, -0.17), 'spine': (32, 0, -5), 'head': (22, 0, 0),
     'uR': (-58, 4, 0), 'fR': (-22, 0, 0), 'uL': (-18, -12, 0), 'fL': (-45, 0, 0),
     'tR': (-38, 0, 0), 'tL': (-32, 0, 0), 'sR': (66, 0, 0), 'sL': (62, 0, 0),
     'ftR': (-15, 0, 0), 'ftL': (-15, 0, 0)},
    # 9 recovery, still crouched, right arm sweeping out to his right side
    {'loc': (0.00, -0.14, -0.14), 'spine': (20, 0, 6), 'head': (10, 0, 0),
     'uR': (-20, 55, 0), 'fR': (-18, 0, 0), 'uL': (-15, -20, 0), 'fL': (-35, 0, 0),
     'tR': (-32, 0, 0), 'tL': (-27, 0, 0), 'sR': (60, 0, 0), 'sL': (54, 0, 0),
     'ftR': (-12, 0, 0), 'ftL': (-12, 0, 0)},
    # 10 rising, right arm reaching out to his right side
    {'loc': (0.00, -0.07, -0.09), 'spine': (13, 0, 4), 'head': (4, 0, 0),
     'uR': (-10, 78, 0), 'fR': (-10, 0, 0), 'uL': (-12, -15, 0), 'fL': (-25, 0, 0),
     'tR': (-22, 0, 0), 'tL': (-22, 0, 0), 'sR': (42, 0, 0), 'sL': (42, 0, 0),
     'ftR': (-8, 0, 0), 'ftL': (-8, 0, 0)},
    # 11 rising out of crouch, right arm raised out to his right side
    {'loc': (0.00, -0.03, -0.06), 'spine': (8, 0, 0), 'head': (0, 0, 0),
     'uR': (0, 92, 0), 'fR': (-10, 0, 0), 'uL': (-10, -10, 0), 'fL': (-20, 0, 0),
     'tR': (-12, 0, 0), 'tL': (-12, 0, 0), 'sR': (22, 0, 0), 'sL': (22, 0, 0),
     'ftR': (-4, 0, 0), 'ftL': (-4, 0, 0)},
    # 12 nearly upright, right arm raised out to receive
    {'loc': (0.00, 0.00, -0.03), 'spine': (4, 0, 0), 'head': (0, 0, 0),
     'uR': (-5, 100, 0), 'fR': (-14, 0, 0), 'uL': (-8, -8, 0), 'fL': (-15, 0, 0),
     'tR': (-5, 0, 0), 'tL': (-5, 0, 0), 'sR': (10, 0, 0), 'sL': (10, 0, 0),
     'ftR': (-2, 0, 0), 'ftL': (-2, 0, 0)},
    # 13 upright guard
    {'loc': (0.00, 0.00, -0.03), 'spine': (5, 0, 0), 'head': (0, 0, 0),
     'uR': (-16, 10, 0), 'fR': (-22, 0, 0), 'uL': (-8, -8, 0), 'fL': (-18, 0, 0),
     'tR': (-6, 0, 0), 'tL': (-6, 0, 0), 'sR': (12, 0, 0), 'sL': (12, 0, 0),
     'ftR': (-4, 0, 0), 'ftL': (-4, 0, 0)},
]
ATTACK_AIRBORNE = {1, 2, 3, 4, 5, 6, 9, 10, 11, 12}
# out-of-screen tumble (about local X) and roll (about shaft, local Z), degrees
ATTACK_SPIN = {
    1: (0.0, 0.0), 2: (40.0, 55.0), 3: (85.0, 110.0), 4: (130.0, 165.0),
    5: (175.0, 220.0), 6: (220.0, 275.0),
    9: (40.0, 320.0), 10: (90.0, 375.0), 11: (140.0, 430.0), 12: (190.0, 485.0),
}


def attack_pose(k):
    row = ATTACK_TABLE[k]
    bones = {
        'spine': row['spine'],
        'head': row['head'],
        'upper_arm.R': row['uR'], 'forearm.R': row['fR'], 'hand.R': (0, 0, 0),
        'upper_arm.L': row['uL'], 'forearm.L': row['fL'], 'hand.L': (0, 0, 0),
        'thigh.R': row['tR'], 'shin.R': row['sR'], 'foot.R': row['ftR'],
        'thigh.L': row['tL'], 'shin.L': row['sL'], 'foot.L': row['ftL'],
    }
    return {'loc': row['loc'], 'bones': bones}


# ---------------------------------------------------------------- camera

CAM_PITCH_DEG = 48.0
CAM_LENS_MM = 50.0
CAM_SENSOR_MM = 36.0
VIEW_V_AT_TARGET = 4.05          # world units visible vertically at target depth
ANCHOR_PX_Y = 355.0              # source anchor -> render pixel y (top-left)
WORLD_PER_SOURCE_PX = 0.0375     # mapping of source anchor-relative px -> world
ANCHOR_SHIFT_Y_SRC = 0.0          # anchor calibration: shift entire render down 4 source px (see report)
RES = 512


def build_camera():
    sc = bpy.context.scene
    sc.render.resolution_x = RES
    sc.render.resolution_y = RES
    sc.render.resolution_percentage = 100
    cam_data = bpy.data.cameras.new('SpriteCam')
    cam_data.lens = CAM_LENS_MM
    cam_data.sensor_width = CAM_SENSOR_MM
    cam_data.sensor_fit = 'AUTO'
    cam = bpy.data.objects.new('SpriteCam', cam_data)
    bpy.context.collection.objects.link(cam)
    theta = math.radians(CAM_PITCH_DEG)
    half_fov = math.atan((CAM_SENSOR_MM / 2.0) / CAM_LENS_MM)
    R = VIEW_V_AT_TARGET / (2.0 * math.tan(half_fov))
    cam_right = Vector((1, 0, 0))
    cam_up = Vector((0, math.sin(theta), math.cos(theta)))
    view = Vector((0, math.cos(theta), -math.sin(theta)))
    anchor_down = (ANCHOR_PX_Y - RES / 2.0) / RES * VIEW_V_AT_TARGET
    look_at = Vector((0, 0, 0)) + cam_up * anchor_down
    pos = look_at - view * R
    basis = Matrix((
        (cam_right.x, cam_up.x, -view.x, pos.x),
        (cam_right.y, cam_up.y, -view.y, pos.y),
        (cam_right.z, cam_up.z, -view.z, pos.z),
        (0, 0, 0, 1),
    ))
    cam.matrix_world = basis
    sc.camera = cam
    return cam, {
        'pitch_deg': CAM_PITCH_DEG, 'lens_mm': CAM_LENS_MM,
        'sensor_mm': CAM_SENSOR_MM, 'distance': R,
        'view_v_at_target': VIEW_V_AT_TARGET,
        'world_per_render_px': VIEW_V_AT_TARGET / RES,
        'world_per_source_px': WORLD_PER_SOURCE_PX,
        'render_px_per_source_px': WORLD_PER_SOURCE_PX / (VIEW_V_AT_TARGET / RES),
        'source_px_per_render_px': (VIEW_V_AT_TARGET / RES) / WORLD_PER_SOURCE_PX,
        'cam_pos': list(pos), 'look_at': list(look_at),
        'cam_right': list(cam_right), 'cam_up': list(cam_up),
        'view_dir': list(view),
        'anchor_px_expected': [RES / 2.0, ANCHOR_PX_Y],
        'anchor_shift_y_src': ANCHOR_SHIFT_Y_SRC,
        'res': RES,
    }


def project_point(scene, cam, p):
    co = world_to_camera_view(scene, cam, Vector(p))
    return [co.x * RES, (1.0 - co.y) * RES, co.z]


# ---------------------------------------------------------------- axe helpers

def screen_rot_matrix(alpha_deg, cam_right, cam_up, view):
    """Matrix mapping axe local X,Y,Z to world: shaft local +Z -> screen-plane
    direction (cos a right, sin a down), blade local +X -> perpendicular in
    screen plane, local Y -> view direction."""
    a = math.radians(alpha_deg)
    down = -cam_up
    d = cam_right * math.cos(a) + down * math.sin(a)
    e = cam_right * (-math.sin(a)) + down * math.cos(a)
    M = Matrix((
        (e.x, view.x, d.x, 0.0),
        (e.y, view.y, d.y, 0.0),
        (e.z, view.z, d.z, 0.0),
        (0.0, 0.0, 0.0, 1.0),
    ))
    return M


def choose_axis_dir(axis_deg, action, airborne):
    """Pick the directed screen angle (y-down convention) for the shaft toward
    the blade from the undirected PCA axis (mod 180).  Walk carries the axe
    blade-up at the side (steep axis) or leading forward-left (horizontal);
    attack held frames point the blade generally down/forward-left."""
    a = math.radians(axis_deg)
    dx, dy = math.cos(a), math.sin(a)
    if airborne:
        if dy < 0:
            dx, dy = -dx, -dy
    elif action == 'walk':
        if abs(dy) >= 0.55:
            if dy > 0:      # steep: blade up-screen
                dx, dy = -dx, -dy
        else:
            if dx > 0:      # near-horizontal: blade leading viewer-left
                dx, dy = -dx, -dy
    else:
        if abs(dy) >= 0.5:
            if dy < 0:      # steep: blade down-screen
                dx, dy = -dx, -dy
        else:
            if dx > 0:      # near-horizontal: blade leading viewer-left
                dx, dy = -dx, -dy
    return math.degrees(math.atan2(dy, dx))


def build_actions(arm, axe, rig_root, cam_meta, traj, dirs, actions, out_dir, body_out_dir, dir_scale, args):
    sc = bpy.context.scene
    shadow_ob = bpy.data.objects.get('Shadow')
    meta_cam = cam_meta
    cam_right = Vector((1, 0, 0))
    theta = math.radians(CAM_PITCH_DEG)
    cam_up = Vector((0, math.sin(theta), math.cos(theta)))
    view = Vector((0, math.cos(theta), -math.sin(theta)))
    origin = Vector((0, 0, 0))

    # --- armature actions (pose + root motion) and shadow follow, one per clip
    shadow_ob = bpy.data.objects.get('Shadow')
    arm_actions = {}
    shadow_actions = {}
    for action, n in actions:
        act = bpy.data.actions.new(f'{action}')
        arm.animation_data_create()
        arm.animation_data.action = act
        sact = bpy.data.actions.new(f'shadow_{action}')
        if shadow_ob is not None:
            shadow_ob.rotation_mode = 'XYZ'
            shadow_ob.animation_data_create()
            shadow_ob.animation_data.action = sact
        for k in range(n):
            f = k + 1
            pose = walk_pose(k) if action == 'walk' else attack_pose(k)
            apply_pose(arm, pose)
            arm.keyframe_insert('location', frame=f)
            for bone in pose['bones']:
                arm.pose.bones[bone].keyframe_insert('rotation_quaternion', frame=f)
            if shadow_ob is not None:
                shadow_ob.location = (0.0, pose['loc'][1], 0.0)
                shadow_ob.keyframe_insert('location', frame=f)
        arm_actions[action] = act
        shadow_actions[action] = sact

    # --- per-direction axe actions + renders
    timings = []
    meta = {
        'camera': meta_cam, 'engine': 'BLENDER_WORKBENCH',
        'shading': 'FLAT / MATERIAL', 'view_transform': 'Standard',
        'materials_srgb': {k: list(v) for k, v in MATERIALS_SRGB.items()},
        'world_per_source_px_base': WORLD_PER_SOURCE_PX,
        'dir_scale': {str(k): float(v) for k, v in dir_scale.items()},
        'dirs': {}, 'timings': timings,
        'bodyonly_renders': 0,
    }
    axe.rotation_mode = 'QUATERNION'
    for d in dirs:
        wps = WORLD_PER_SOURCE_PX * float(dir_scale.get(d, 1.0))
        rig_root.rotation_euler = (0.0, 0.0, -math.radians(DIR_STEP_DEG * d))
        if shadow_ob is not None:
            shadow_ob.rotation_euler = (0.0, 0.0, math.radians(DIR_STEP_DEG * d))
        dir_traj = traj['actions']
        meta['dirs'][str(d)] = {'compass': COMPASS[d], 'z_rot_deg': -DIR_STEP_DEG * d, 'actions': {}}
        for action, n in actions:
            arm.animation_data.action = arm_actions[action]
            if shadow_ob is not None:
                shadow_ob.animation_data.action = shadow_actions[action]
            axe_action = bpy.data.actions.new(f'{action}_axe_dir{d}')
            axe.animation_data_create()
            axe.animation_data.action = axe_action
            dkey = 'attack' if action == 'attack' else 'walk'
            frames_traj = dir_traj[dkey]['dirs'][d]['frames']
            nsrc = len(frames_traj)
            frame_info = []
            prev_q = None
            for k in range(n):
                f = k + 1
                sc.frame_set(f)
                bpy.context.view_layer.update()
                pb = arm.pose.bones['hand.R']
                hand_mid_arm = (pb.head + pb.tail) * 0.5
                grip_world = arm.matrix_world @ hand_mid_arm
                weapon = frames_traj[k].get('weapon') if k < nsrc else None
                airborne = action == 'attack' and k in ATTACK_AIRBORNE
                if airborne and weapon is not None:
                    cx, cy = weapon['centroid']
                    pos = (origin + cam_right * (cx * wps) +
                           cam_up * (-(cy - ANCHOR_SHIFT_Y_SRC) * wps) - view * 0.20)
                    axis = weapon.get('axis_deg', 90.0)
                    alpha = choose_axis_dir(axis, action, airborne=True)
                    tumble, roll = ATTACK_SPIN.get(k, (0.0, 0.0))
                    B = screen_rot_matrix(alpha, cam_right, cam_up, view)
                    M = B @ Matrix.Rotation(math.radians(tumble), 4, 'X') @ Matrix.Rotation(math.radians(roll), 4, 'Z')
                    desired = Matrix.Translation(pos) @ M
                elif airborne and weapon is None:
                    # missing measurement (e.g. dir8 N f7 placeholder): above head
                    cx, cy = 0.0, -55.0
                    pos = (origin + cam_right * (cx * wps) +
                           cam_up * (-(cy - ANCHOR_SHIFT_Y_SRC) * wps) - view * 0.20)
                    B = screen_rot_matrix(90.0, cam_right, cam_up, view)
                    tumble, roll = ATTACK_SPIN.get(k, (0.0, 0.0))
                    M = B @ Matrix.Rotation(math.radians(tumble), 4, 'X') @ Matrix.Rotation(math.radians(roll), 4, 'Z')
                    desired = Matrix.Translation(pos) @ M
                else:
                    # held in right hand: grip at hand centre, screen-plane axis
                    if weapon is not None and weapon.get('axis_deg') is not None:
                        alpha = choose_axis_dir(weapon['axis_deg'], action, airborne=False)
                    else:
                        alpha = 90.0  # vertical fallback
                    B = screen_rot_matrix(alpha, cam_right, cam_up, view)
                    # weapon drawn in front of the body plane (source draws the
                    # weapon layer over the body); move toward the camera
                    desired = Matrix.Translation(grip_world - view * 0.52) @ B
                # parent (armature bone) world matrix for hand.R
                P = (arm.matrix_world @ pb.matrix @
                     Matrix.Translation((0.0, arm.data.bones['hand.R'].length, 0.0)))
                local = P.inverted() @ desired
                loc, rot, _scl = local.decompose()
                q = rot.copy()
                if prev_q is not None and q.dot(prev_q) < 0:
                    q.negate()
                prev_q = q
                axe.location = loc
                axe.rotation_quaternion = q
                axe.keyframe_insert('location', frame=f)
                axe.keyframe_insert('rotation_quaternion', frame=f)
                frame_info.append({
                    'frame': k, 'airborne': bool(airborne),
                    'weapon_present': weapon is not None,
                    'weapon_centroid': weapon['centroid'] if weapon is not None else None,
                })
            meta['dirs'][str(d)]['actions'][action] = {'frames': frame_info}

            # render frames of this action/direction with the keyed axe action
            for k in range(n):
                f = k + 1
                sc.frame_set(f)
                bpy.context.view_layer.update()
                out_path = out_dir / f'{action}_dir{d}_f{k:02d}.png'
                sc.render.filepath = str(out_path)
                t0 = time.perf_counter()
                bpy.ops.render.render(write_still=True)
                dt = time.perf_counter() - t0
                timings.append({'action': action, 'dir': d, 'frame': k,
                                'seconds': round(dt, 4)})
                # body-only measurement render (no axe, no shadow) for the
                # per-direction canonical scale calibration
                if body_out_dir is not None:
                    axe.hide_render = True
                    shadow_ob.hide_render = True
                    body_path = body_out_dir / f'{action}_dir{d}_f{k:02d}.png'
                    sc.render.filepath = str(body_path)
                    bpy.ops.render.render(write_still=True)
                    axe.hide_render = False
                    shadow_ob.hide_render = False
                    meta['bodyonly_renders'] += 1

    return meta


def main():
    argv = sys.argv
    if '--' in argv:
        argv = argv[argv.index('--') + 1:]
    else:
        argv = []
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=str(Path.home() / 'hd-exp/sprite-pilot/blender-3d/renders'))
    ap.add_argument('--bodyonly-out', default='')
    ap.add_argument('--dir-scale-json', default='')
    ap.add_argument('--meta', default=str(Path.home() / 'hd-exp/sprite-pilot/blender-3d/render_meta.json'))
    ap.add_argument('--dirs', default='all')
    ap.add_argument('--actions', default='walk,attack')
    ap.add_argument('--res', type=int, default=RES)
    args = ap.parse_args(argv)

    out_dir = Path(args.out).expanduser()
    out_dir.mkdir(parents=True, exist_ok=True)
    body_out_dir = Path(args.bodyonly_out).expanduser() if args.bodyonly_out else None
    if body_out_dir is not None:
        body_out_dir.mkdir(parents=True, exist_ok=True)
    dir_scale = {}
    if args.dir_scale_json:
        dir_scale = {int(k): float(v) for k, v in json.loads(Path(args.dir_scale_json).expanduser().read_text()).items()}
    dirs = list(range(9)) if args.dirs == 'all' else [int(x) for x in args.dirs.split(',')]
    wanted = set(args.actions.split(','))
    actions = [(a, n) for a, n in ACTIONS if a in wanted]

    # wipe default scene
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    sc = bpy.context.scene
    sc.render.engine = 'BLENDER_WORKBENCH'
    sc.display.shading.light = 'FLAT'
    sc.display.shading.color_type = 'MATERIAL'
    sc.display.shading.show_shadows = False
    sc.display.shading.show_cavity = False
    sc.display.shading.show_object_outline = False
    sc.display.shading.show_specular_highlight = False
    sc.render.film_transparent = True
    sc.render.image_settings.file_format = 'PNG'
    sc.render.image_settings.color_mode = 'RGBA'
    sc.render.image_settings.color_depth = '8'
    sc.render.image_settings.compression = 60
    sc.view_settings.view_transform = 'Standard'
    sc.view_settings.look = 'None'
    sc.view_settings.exposure = 0.0
    sc.view_settings.gamma = 1.0

    mats = make_materials()
    rig_root = bpy.data.objects.new('RigRoot', None)
    bpy.context.collection.objects.link(rig_root)
    arm = build_armature()
    arm.parent = rig_root
    arm.matrix_parent_inverse = Matrix.Identity(4)
    build_body(arm, mats)
    axe = build_axe(mats)
    axe.parent = arm
    axe.parent_type = 'BONE'
    axe.parent_bone = 'hand.R'
    axe.matrix_parent_inverse = Matrix.Identity(4)
    shadow = build_shadow(mats)
    shadow.parent = rig_root
    shadow.matrix_parent_inverse = Matrix.Identity(4)
    cam, cam_meta = build_camera()
    if args.res != RES:
        sc.render.resolution_x = sc.render.resolution_y = args.res
        cam_meta['res'] = args.res

    traj = json.loads(TRAJ_PATH.read_text())
    t_all = time.perf_counter()
    meta = build_actions(arm, axe, rig_root, cam_meta, traj, dirs, actions, out_dir, body_out_dir, dir_scale, args)
    meta['total_seconds'] = round(time.perf_counter() - t_all, 2)
    meta['traj_path'] = str(TRAJ_PATH)
    meta_path = Path(args.meta).expanduser()
    meta_path.parent.mkdir(parents=True, exist_ok=True)
    meta_path.write_text(json.dumps(meta, indent=1))
    print('WROTE', meta_path, 'renders', len(meta['timings']), 'total', meta['total_seconds'])
    print('ANCHOR_PROJECTED', project_point(sc, cam, (0, 0, 0)))


if __name__ == '__main__':
    main()
