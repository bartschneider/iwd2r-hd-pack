#!/usr/bin/env python3
"""Blender-side builder/renderer for the 3D sprite pilot v2 (human fighter + axe).

Runs INSIDE Blender (headless):

  /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup \
      --python pipeline/blender/sprite_blender_3d_v2.py -- \
      --out ~/hd-exp/sprite-pilot/blender-3d-v2/renders \
      --bodyonly-out ~/hd-exp/sprite-pilot/blender-3d-v2/renders_body \
      --meta ~/hd-exp/sprite-pilot/blender-3d-v2/render_meta.json --dirs all

v2 replaces the v1 blockout with:
  * a shaped procedural model (tapered cuirass, flared tunic skirt + belt,
    layered rounded pauldrons, tapered sleeves, bracers, mitt gauntlets,
    leather trousers, knee cops, boots, rounded head with hair cap / brow /
    nose / beard / eyes) built from spheres, lofts, tubes and bevelled boxes;
  * a proper battle axe (tapered haft, leather grip wrap, pommel, collar,
    broad bevelled blade with bright cutting edge + back spike) sized from
    the source weapon pixel bbox;
  * a 20-bone armature (root, hips, spine, chest, neck, head, shoulder /
    upper_arm / forearm / hand L+R, thigh / shin / foot L+R), rigid part
    skinning with ball-joint overlaps; the axe is bone-parented to hand.R
    with a constant grip offset (held frames follow the hand; airborne
    frames are keyed in world space from the PR #21 weapon centroids + PCA
    axes);
  * pose tables for the 10-frame walk (contact/down/passing/up, counter-
    rotation, arm swing, head bob) and the 14-frame attack_slash (guard,
    toss, airborne spin f2-f6, catch + lunge f7, low crouch f8, recovery
    arc f9-f12, settle f13);
  * EEVEE shading (key + fill + rim area lights, soft world fill, Principled
    materials tuned to the runtime hmf_l ramps) + optional inverted-hull
    dark outline (--outline 1, default) for the source's dark ink edge;
  * the same fixed 48 deg / 50 mm camera and transparent RGBA output as v1.

Outputs (scratch): renders/{action}_dir{d}_f{k:02d}.png (512x512 RGBA),
renders_body/ (body only, axe + shadow hidden, for per-direction alignment),
render_meta.json (camera, alignment, material table, per-frame render
seconds, hand-axe / airborne-axe numeric checks).
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

import bpy
import bmesh
from mathutils import Matrix, Quaternion, Vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree
from bpy_extras.object_utils import world_to_camera_view

HERE = Path(__file__).resolve()
REPO = HERE.parent.parent.parent
TRAJ_PATH = REPO / 'pipeline' / 'experiments' / 'sprite-anim-study-trajectory.json'
COMPASS = ['S', 'SSW', 'SW', 'SWW', 'W', 'NWW', 'NW', 'NNW', 'N']
ACTIONS = [('walk', 10), ('attack', 14)]
DIR_STEP_DEG = 22.5

# ---------------------------------------------------------------- colours
# sRGB 0..255 base colours, tuned so the EEVEE-lit render still lands in the
# intended g3.semantic_blocks range (metal / skin / leather / cloth / hair) and
# after runtime hmf_l quantisation matches the source block tone statistics
# (pipeline/sprite_blender_3d_v2_measure.py).
MATERIALS = {
    # name: (srgb, roughness, metallic, emission)
    'steel':         ((112, 116, 120), 0.52, 0.0, False),
    'steel_dark':    ((68, 72, 76), 0.55, 0.0, False),
    'steel_light':   ((160, 164, 168), 0.46, 0.0, False),
    'blade':         ((188, 192, 196), 0.40, 0.0, False),
    'blade_edge':    ((228, 232, 236), 0.34, 0.0, False),
    'cloth':         ((48, 52, 50), 0.92, 0.0, False),
    'cloth_dark':    ((36, 40, 39), 0.94, 0.0, False),
    'skin':          ((210, 154, 112), 0.66, 0.0, False),
    'skin_shadow':   ((176, 122, 86), 0.68, 0.0, False),
    'leather':       ((124, 92, 68), 0.68, 0.0, False),
    'leather_dark':  ((84, 60, 46), 0.72, 0.0, False),
    'leather_light': ((160, 126, 104), 0.66, 0.0, False),
    'hair':          ((64, 52, 43), 0.84, 0.0, False),
    'hair_light':    ((110, 104, 96), 0.82, 0.0, False),
    'wood':          ((112, 82, 60), 0.62, 0.0, False),
    'eye':           ((24, 17, 13), 0.60, 0.0, False),
    # unlit outline (dark warm grey > 16 so post-process classifies it as
    # cloth/hair, not as ground shadow; quantises to the darkest main_cloth /
    # hair ramp entry like the source's dark ink outline)
    'outline':       ((34, 28, 26), 1.0, 0.0, True),
    'shadow':        ((0, 0, 0), 1.0, 0.0, True),
}


def srgb_to_linear(c):
    c = c / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def make_materials():
    mats = {}
    for name, (rgb, rough, metal, emit) in MATERIALS.items():
        m = bpy.data.materials.new('mat_' + name)
        m.use_nodes = True
        lin = tuple(srgb_to_linear(c) for c in rgb) + (1.0,)
        m.diffuse_color = lin
        nt = m.node_tree
        bsdf = nt.nodes.get('Principled BSDF')
        if bsdf is not None:
            bsdf.inputs['Base Color'].default_value = lin
            bsdf.inputs['Roughness'].default_value = rough
            if 'Metallic' in bsdf.inputs:
                bsdf.inputs['Metallic'].default_value = metal
            if 'Specular IOR Level' in bsdf.inputs:
                bsdf.inputs['Specular IOR Level'].default_value = 0.22
            if emit:
                # unlit flat colour for outline / shadow
                out = nt.nodes.get('Material Output')
                em = nt.nodes.new('ShaderNodeEmission')
                em.inputs['Color'].default_value = lin
                em.inputs['Strength'].default_value = 1.0
                if out is not None:
                    nt.links.new(em.outputs['Emission'], out.inputs['Surface'])
        if name == 'outline':
            m.use_backface_culling = True
        mats[name] = m
    return mats


# ---------------------------------------------------------------- geometry
def _xform_verts(verts, center=(0, 0, 0), rot=None, scale=(1, 1, 1)):
    """Apply scale, then optional 3x3 rotation, then translation."""
    out = []
    if rot is None:
        for (x, y, z) in verts:
            out.append((x * scale[0] + center[0],
                        y * scale[1] + center[1],
                        z * scale[2] + center[2]))
    else:
        (r00, r01, r02), (r10, r11, r12), (r20, r21, r22) = rot
        for (x, y, z) in verts:
            x *= scale[0]; y *= scale[1]; z *= scale[2]
            out.append((r00 * x + r01 * y + r02 * z + center[0],
                        r10 * x + r11 * y + r12 * z + center[1],
                        r20 * x + r21 * y + r22 * z + center[2]))
    return out


def geom_sphere(center, radii, segs=18, rings=12, rot=None):
    rx, ry, rz = radii if isinstance(radii, (tuple, list)) else (radii,) * 3
    verts = [(0.0, 0.0, 1.0)]
    for i in range(1, rings):
        phi = math.pi * i / rings
        sp, cp = math.sin(phi), math.cos(phi)
        for j in range(segs):
            th = 2.0 * math.pi * j / segs
            verts.append((sp * math.cos(th), sp * math.sin(th), cp))
    verts.append((0.0, 0.0, -1.0))
    faces = []
    top, bot = 0, len(verts) - 1
    for j in range(segs):
        faces.append((top, 1 + j, 1 + (j + 1) % segs))
    for i in range(rings - 2):
        a = 1 + i * segs
        b = a + segs
        for j in range(segs):
            j2 = (j + 1) % segs
            faces.append((a + j, b + j, b + j2, a + j2))
    a = 1 + (rings - 2) * segs
    for j in range(segs):
        faces.append((bot, a + (j + 1) % segs, a + j))
    return _xform_verts(verts, center, rot, (rx, ry, rz)), faces


def geom_loft(sections, segs=18, rot=None, center=(0, 0, 0), cap=True):
    """Horizontal elliptical loft.  sections: [(z, rx, ry, cx, cy), ...]."""
    verts, faces = [], []
    for (z, rx, ry, cx, cy) in sections:
        for j in range(segs):
            th = 2.0 * math.pi * j / segs
            verts.append((cx + rx * math.cos(th), cy + ry * math.sin(th), z))
    for i in range(len(sections) - 1):
        a = i * segs
        b = a + segs
        for j in range(segs):
            j2 = (j + 1) % segs
            faces.append((a + j, a + j2, b + j2, b + j))
    if cap:
        faces.append(tuple(range(segs - 1, -1, -1)))
        base = (len(sections) - 1) * segs
        faces.append(tuple(base + j for j in range(segs)))
    return _xform_verts(verts, center, rot, (1, 1, 1)), faces


def geom_tube(sections, segs=14, rot=None, center=(0, 0, 0)):
    """Tapered tube along a polyline.  sections: [(point(x,y,z), r), ...]."""
    pts = [Vector(s[0]) for s in sections]
    rads = [s[1] for s in sections]
    verts, faces = [], []
    prev_u = None
    for i, p in enumerate(pts):
        if i == 0:
            w = (pts[1] - pts[0]).normalized()
        elif i == len(pts) - 1:
            w = (pts[-1] - pts[-2]).normalized()
        else:
            w = ((pts[i + 1] - pts[i]).normalized() + (pts[i] - pts[i - 1]).normalized()).normalized()
        if prev_u is None:
            ref = Vector((0, 1, 0)) if abs(w.dot(Vector((0, 1, 0)))) < 0.9 else Vector((1, 0, 0))
            u = w.cross(ref).normalized()
        else:
            u = prev_u
        v = w.cross(u).normalized()
        u = v.cross(w).normalized()
        prev_u = u
        r = rads[i]
        for j in range(segs):
            th = 2.0 * math.pi * j / segs
            q = p + u * (r * math.cos(th)) + v * (r * math.sin(th))
            verts.append((q.x, q.y, q.z))
    for i in range(len(pts) - 1):
        a = i * segs
        b = a + segs
        for j in range(segs):
            j2 = (j + 1) % segs
            faces.append((a + j, a + j2, b + j2, b + j))
    faces.append(tuple(range(segs - 1, -1, -1)))
    base = (len(pts) - 1) * segs
    faces.append(tuple(base + j for j in range(segs)))
    return _xform_verts(verts, center, rot, (1, 1, 1)), faces


def geom_bevel_box(center, size, bevel=0.03, segments=2):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co.x *= size[0]; v.co.y *= size[1]; v.co.z *= size[2]
    if bevel > 0:
        geom = list(bm.edges)
        bmesh.ops.bevel(bm, geom=geom, offset=bevel, segments=segments, profile=0.5, affect='EDGES')
    bm.verts.ensure_lookup_table()
    verts = [(v.co.x + center[0], v.co.y + center[1], v.co.z + center[2]) for v in bm.verts]
    idx = {v: i for i, v in enumerate(bm.verts)}
    faces = [tuple(idx[v] for v in f.verts) for f in bm.faces]
    bm.free()
    return verts, faces


def geom_prism_xz(poly, y0, y1):
    """Extruded polygon: poly is [(x, z)] outline, extruded from y0 to y1."""
    n = len(poly)
    verts = [(x, y0, z) for x, z in poly] + [(x, y1, z) for x, z in poly]
    faces = []
    faces.append(tuple(range(n)))                    # y0 cap
    faces.append(tuple(range(2 * n - 1, n - 1, -1)))  # y1 cap
    for i in range(n):
        j = (i + 1) % n
        faces.append((i, j, n + j, n + i))
    return verts, faces


def geom_prism_plane(poly, axis, a0, a1, origin=(0, 0, 0)):
    """Extrude 2D polygon (u,v) along axis ('x','y','z'). For axis 'y', poly is
    (x,z); axis 'z', poly is (x,y); axis 'x', poly is (y,z)."""
    ox, oy, oz = origin
    verts = []
    for a in (a0, a1):
        for (u, v) in poly:
            if axis == 'y':
                verts.append((u + ox, a + oy, v + oz))
            elif axis == 'z':
                verts.append((u + ox, v + oy, a + oz))
            else:
                verts.append((a + ox, u + oy, v + oz))
    n = len(poly)
    faces = [tuple(range(n)), tuple(range(2 * n - 1, n - 1, -1))]
    for i in range(n):
        j = (i + 1) % n
        faces.append((i, j, n + j, n + i))
    return verts, faces


class Part:
    """Accumulates primitives with material assignments for one rigid part."""

    def __init__(self, name, bone):
        self.name = name
        self.bone = bone
        self.verts = []
        self.faces = []
        self.mat_ids = []
        self.smooth = []
        self.mats = []

    def mat_index(self, matname):
        if matname not in self.mats:
            self.mats.append(matname)
        return self.mats.index(matname)

    def add(self, geom, matname, smooth=True):
        verts, faces = geom
        base = len(self.verts)
        mi = self.mat_index(matname)
        self.verts.extend(verts)
        for f in faces:
            self.faces.append(tuple(base + i for i in f))
            self.mat_ids.append(mi)
            self.smooth.append(smooth)
        return self

    def build(self, mats, arm=None, outline_thick=0.0):
        mesh = bpy.data.meshes.new(self.name)
        mesh.from_pydata(self.verts, [], self.faces)
        mesh.update()
        for mname in self.mats:
            mesh.materials.append(mats[mname])
        for p, mid, sm in zip(mesh.polygons, self.mat_ids, self.smooth):
            p.material_index = mid
            p.use_smooth = sm
        # consistent outward normals
        bm = bmesh.new()
        bm.from_mesh(mesh)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(mesh)
        bm.free()
        mesh.update()
        obj = bpy.data.objects.new(self.name, mesh)
        bpy.context.collection.objects.link(obj)
        if arm is not None and self.bone is not None:
            vg = obj.vertex_groups.new(name=self.bone)
            vg.add(list(range(len(self.verts))), 1.0, 'REPLACE')
            mod = obj.modifiers.new('Armature', 'ARMATURE')
            mod.object = arm
            obj.parent = arm
            obj.matrix_parent_inverse = Matrix.Identity(4)
        outline_obj = None
        if outline_thick > 0:
            # inverted hull: copy mesh, push verts out along vertex normals,
            # flip faces, dark unlit material, same bone binding
            bm = bmesh.new()
            bm.from_mesh(mesh)
            bm.normal_update()
            coords = []
            for v in bm.verts:
                n = v.normal
                coords.append((v.co.x + n.x * outline_thick,
                               v.co.y + n.y * outline_thick,
                               v.co.z + n.z * outline_thick))
            bm.clear()
            new_verts = [bm.verts.new(c) for c in coords]
            bm.verts.ensure_lookup_table()
            for f in mesh.polygons:
                vs = [new_verts[i] for i in reversed(list(f.vertices))]
                try:
                    bm.faces.new(vs)
                except ValueError:
                    pass
            omesh = bpy.data.meshes.new(self.name + '_outline')
            bm.to_mesh(omesh)
            bm.free()
            omesh.materials.append(mats['outline'])
            for p in omesh.polygons:
                p.use_smooth = True
            outline_obj = bpy.data.objects.new(self.name + '_outline', omesh)
            bpy.context.collection.objects.link(outline_obj)
            if arm is not None and self.bone is not None:
                vg = outline_obj.vertex_groups.new(name=self.bone)
                vg.add(list(range(len(omesh.vertices))), 1.0, 'REPLACE')
                mod = outline_obj.modifiers.new('Armature', 'ARMATURE')
                mod.object = arm
                outline_obj.parent = arm
                outline_obj.matrix_parent_inverse = Matrix.Identity(4)
        return obj, outline_obj


# ---------------------------------------------------------------- model
# Proportions from pipeline/sprite_blender_3d_v2_measure.py (source pixel data):
#   body height mean 40.55 src px (38.2-41.7 per direction), head+hair+beard
#   ~39% of body height, shoulders/pauldrons ~0.62 of body height wide, head
#   width ~0.45 of body width, hip-to-sole ~0.58 of height, visible leg below
#   skirt ~0.26 of height, axe length ~0.6 of body height (24 px in profile).
# World model: height 1.80, soles z=0, facing -Y, right side = -X.
MODEL_H = 1.80
PALM_R = Vector((-0.305, -0.015, 0.795))

# rest-pose skeleton (head, tail, parent).  Horizontal widths derived from the
# measured source silhouette: 1 source px ~ 0.0286 world horizontally
# (body height 40.55 px = 1.8 world vertical, camera-plane 0.669 foreshortening),
# shoulders/pauldrons ~0.80 world wide, torso ~0.48, skirt ~0.50, legs x=+-0.14.
BONES = [
    ('root',        (0, 0, 0.00),         (0, 0, 0.18),          None),
    ('hips',        (0, 0, 0.86),         (0, 0, 1.00),          'root'),
    ('spine',       (0, 0, 1.00),         (0, 0, 1.20),          'hips'),
    ('chest',       (0, 0, 1.20),         (0, 0, 1.38),          'spine'),
    ('neck',        (0, 0, 1.38),         (0, 0, 1.46),          'chest'),
    ('head',        (0, 0, 1.46),         (0, 0, 1.82),          'neck'),
    ('shoulder.R',  (-0.075, 0, 1.33),    (-0.245, 0, 1.33),     'chest'),
    ('upper_arm.R', (-0.255, 0, 1.31),    (-0.295, 0, 1.09),     'shoulder.R'),
    ('forearm.R',   (-0.295, 0, 1.09),    (-0.305, 0, 0.87),     'upper_arm.R'),
    ('hand.R',      (-0.305, 0, 0.87),    (-0.305, 0, 0.72),     'forearm.R'),
    ('shoulder.L',  (0.075, 0, 1.33),     (0.245, 0, 1.33),      'chest'),
    ('upper_arm.L', (0.255, 0, 1.31),     (0.295, 0, 1.09),      'shoulder.L'),
    ('forearm.L',   (0.295, 0, 1.09),     (0.305, 0, 0.87),      'upper_arm.L'),
    ('hand.L',      (0.305, 0, 0.87),     (0.305, 0, 0.72),      'forearm.L'),
    ('thigh.R',     (-0.13, 0, 0.88),     (-0.14, 0, 0.50),      'hips'),
    ('shin.R',      (-0.14, 0, 0.50),     (-0.14, 0, 0.12),      'thigh.R'),
    ('foot.R',      (-0.14, 0, 0.12),     (-0.14, -0.20, 0.05),  'shin.R'),
    ('thigh.L',     (0.13, 0, 0.88),      (0.14, 0, 0.50),       'hips'),
    ('shin.L',      (0.14, 0, 0.50),      (0.14, 0, 0.12),       'thigh.L'),
    ('foot.L',      (0.14, 0, 0.12),      (0.14, -0.20, 0.05),   'shin.L'),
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


def rot_matrix(axis, deg):
    q = Quaternion(axis, math.radians(deg))
    return q.to_matrix()


def build_body_parts(mats, outline_thick):
    """Return {name: (Part, obj, outline_obj)}."""
    built = {}

    def finish(part):
        obj, out = part.build(mats, None, outline_thick)  # attach after armature exists
        built[part.name] = (part, obj, out)
        return obj

    parts = []

    # ---------------- hips: tunic skirt, belt, tassets
    p = Part('hips', 'hips')
    # flared tunic skirt (belt z=1.00 -> hem z=0.52), rounded bell
    p.add(geom_loft([
        (0.50, 0.245, 0.185, 0, 0.005),
        (0.56, 0.250, 0.190, 0, 0.005),
        (0.72, 0.222, 0.170, 0, 0.004),
        (0.88, 0.200, 0.156, 0, 0.002),
        (1.00, 0.186, 0.148, 0, 0.0),
    ], segs=20), 'cloth_dark')
    # front tunic panel / tabard (leather-edged cloth)
    p.add(geom_bevel_box((0, -0.150, 0.72), (0.16, 0.040, 0.42), bevel=0.022), 'cloth')
    p.add(geom_bevel_box((0, -0.168, 0.53), (0.175, 0.030, 0.052), bevel=0.013), 'leather_dark')
    # belt band
    p.add(geom_loft([
        (0.965, 0.200, 0.162, 0, 0),
        (1.005, 0.204, 0.166, 0, 0),
        (1.045, 0.196, 0.158, 0, 0),
    ], segs=20), 'leather_dark')
    p.add(geom_bevel_box((0, -0.172, 1.005), (0.075, 0.040, 0.070), bevel=0.017), 'steel_light')
    # side tassets / hip plates (metal-trimmed leather)
    for sx in (-1, 1):
        p.add(geom_bevel_box((sx * 0.210, 0.0, 0.80), (0.062, 0.19, 0.30), bevel=0.025), 'leather')
        p.add(geom_bevel_box((sx * 0.235, 0.0, 0.86), (0.026, 0.15, 0.16), bevel=0.012), 'steel_dark')
    parts.append(p)

    # ---------------- spine: lower cuirass / belly plate (bridges belt->chest)
    p = Part('spine', 'spine')
    p.add(geom_loft([
        (0.99, 0.188, 0.136, 0, 0),
        (1.06, 0.196, 0.144, 0, 0),
        (1.18, 0.208, 0.148, 0, 0),
        (1.24, 0.210, 0.148, 0, 0),
    ], segs=20), 'cloth')
    # abdominal lames (dark steel straps)
    for z, w in ((1.07, 0.36), (1.13, 0.375), (1.19, 0.39)):
        p.add(geom_loft([
            (z - 0.025, w * 0.5 * 0.96, 0.149, 0, 0),
            (z, w * 0.5, 0.156, 0, 0),
            (z + 0.025, w * 0.5 * 0.96, 0.149, 0, 0),
        ], segs=20), 'steel_dark')
    parts.append(p)

    # ---------------- chest: tapered cuirass + collar + chest emblem
    p = Part('chest', 'chest')
    p.add(geom_loft([
        (1.18, 0.210, 0.148, 0, 0),
        (1.28, 0.230, 0.160, 0, 0),
        (1.38, 0.232, 0.158, 0, 0),
        (1.46, 0.209, 0.143, 0, 0),
        (1.51, 0.169, 0.122, 0, 0),
    ], segs=20), 'steel_dark')
    # breastplate front panel (lighter steel, raised)
    p.add(geom_sphere((0, -0.128, 1.31), (0.172, 0.068, 0.150), segs=18, rings=10), 'steel')
    # center ridge / crest
    p.add(geom_tube([((0, -0.180, 1.19), 0.020), ((0, -0.192, 1.31), 0.023),
                     ((0, -0.170, 1.44), 0.017)], segs=10), 'steel_light')
    # chest emblem / buckle
    p.add(geom_bevel_box((0, -0.192, 1.34), (0.075, 0.030, 0.075), bevel=0.017), 'steel_light')
    # gorget/collar ring
    p.add(geom_loft([
        (1.455, 0.132, 0.108, 0, 0),
        (1.500, 0.121, 0.101, 0, 0),
        (1.530, 0.106, 0.090, 0, 0),
    ], segs=18), 'steel')
    # back plate ridge (visible from N)
    p.add(geom_sphere((0, 0.122, 1.30), (0.178, 0.052, 0.180), segs=16, rings=10), 'steel')
    parts.append(p)

    # ---------------- neck + head
    p = Part('neck', 'neck')
    p.add(geom_tube([((0, 0.01, 1.36), 0.095), ((0, 0.0, 1.46), 0.092)], segs=14), 'skin_shadow')
    parts.append(p)

    p = Part('head', 'head')
    # skull / face mass (skin front visible between hairline and beard)
    p.add(geom_sphere((0, -0.020, 1.565), (0.176, 0.174, 0.196), segs=20, rings=14), 'skin')
    # jaw / chin block
    p.add(geom_sphere((0, -0.060, 1.415), (0.148, 0.150, 0.128), segs=18, rings=12), 'skin')
    # ears
    for sx in (-1, 1):
        p.add(geom_sphere((sx * 0.176, 0.010, 1.560), (0.026, 0.040, 0.055), segs=10, rings=8), 'skin_shadow')
    # hair cap: top and upper-back only, lighter grey-brown like the source
    p.add(geom_sphere((0, 0.040, 1.672), (0.183, 0.166, 0.140), segs=20, rings=14), 'hair_light')
    # dark hair back / nape
    p.add(geom_sphere((0, 0.112, 1.530), (0.158, 0.100, 0.150), segs=16, rings=10), 'hair')
    # forehead hairline strip (dark)
    p.add(geom_bevel_box((0, -0.162, 1.672), (0.218, 0.050, 0.040), bevel=0.017), 'hair')
    # brow ridge
    p.add(geom_bevel_box((0, -0.184, 1.620), (0.190, 0.040, 0.028), bevel=0.012), 'hair')
    # eyes (small dark sockets under brow)
    for sx in (-1, 1):
        p.add(geom_sphere((sx * 0.064, -0.190, 1.600), (0.019, 0.012, 0.011), segs=8, rings=6), 'eye')
    # nose
    p.add(geom_sphere((0, -0.200, 1.560), (0.030, 0.045, 0.055), segs=10, rings=8), 'skin')
    # moustache + beard (jaw hugging, dark)
    p.add(geom_sphere((0, -0.095, 1.365), (0.152, 0.135, 0.148), segs=18, rings=12), 'hair')
    p.add(geom_bevel_box((0, -0.195, 1.490), (0.175, 0.040, 0.036), bevel=0.015), 'hair')
    # beard front mass / chin
    p.add(geom_sphere((0, -0.146, 1.290), (0.102, 0.076, 0.090), segs=12, rings=8), 'hair')
    # cheek side burns (narrow, behind the face front)
    for sx in (-1, 1):
        p.add(geom_sphere((sx * 0.150, -0.035, 1.505), (0.038, 0.068, 0.088), segs=10, rings=8), 'hair')
    parts.append(p)

    # ---------------- shoulders + pauldrons
    for side, sx in (('R', -1.0), ('L', 1.0)):
        p = Part(f'shoulder.{side}', f'shoulder.{side}')
        # rounded plate pauldron (two overlapping shells + rim)
        p.add(geom_sphere((sx * 0.278, 0.005, 1.390), (0.155, 0.175, 0.145), segs=18, rings=12), 'steel')
        p.add(geom_sphere((sx * 0.305, 0.010, 1.320), (0.125, 0.160, 0.122), segs=16, rings=10), 'steel_dark')
        # raised shoulder crest
        p.add(geom_bevel_box((sx * 0.278, 0.0, 1.505), (0.105, 0.205, 0.042), bevel=0.018), 'steel_light')
        # rim trim
        p.add(geom_tube([((sx * 0.245, -0.125, 1.265), 0.022), ((sx * 0.355, -0.080, 1.275), 0.022),
                         ((sx * 0.375, 0.050, 1.295), 0.022), ((sx * 0.330, 0.145, 1.295), 0.022)], segs=8), 'steel_light')
        parts.append(p)

    # ---------------- arms
    for side, sx in (('R', -1.0), ('L', 1.0)):
        p = Part(f'upper_arm.{side}', f'upper_arm.{side}')
        p.add(geom_tube([((sx * 0.258, 0, 1.290), 0.076), ((sx * 0.282, 0, 1.190), 0.072),
                         ((sx * 0.296, 0, 1.090), 0.064)], segs=14), 'cloth')
        # elbow ball / coupler
        p.add(geom_sphere((sx * 0.300, 0, 1.085), (0.074, 0.074, 0.074), segs=12, rings=8), 'leather')
        parts.append(p)

        p = Part(f'forearm.{side}', f'forearm.{side}')
        p.add(geom_tube([((sx * 0.298, 0, 1.080), 0.068), ((sx * 0.302, -0.005, 0.980), 0.073),
                         ((sx * 0.302, -0.008, 0.880), 0.066)], segs=14), 'leather')
        # steel vambrace / bracer plate over forearm
        p.add(geom_tube([((sx * 0.300, -0.006, 1.030), 0.078), ((sx * 0.304, -0.008, 0.960), 0.083),
                         ((sx * 0.302, -0.008, 0.900), 0.074)], segs=14), 'steel_dark')
        p.add(geom_tube([((sx * 0.302, -0.008, 0.885), 0.070), ((sx * 0.302, -0.010, 0.845), 0.066)], segs=14), 'leather_dark')
        parts.append(p)

        p = Part(f'hand.{side}', f'hand.{side}')
        # palm / gauntlet mitt + thumb
        p.add(geom_sphere((sx * 0.305, -0.015, 0.795), (0.080, 0.086, 0.092), segs=14, rings=10), 'skin')
        p.add(geom_sphere((sx * 0.255, -0.060, 0.810), (0.036, 0.048, 0.052), segs=10, rings=8), 'skin_shadow')
        p.add(geom_bevel_box((sx * 0.305, -0.020, 0.855), (0.132, 0.145, 0.045), bevel=0.016), 'leather_dark')
        parts.append(p)

    # ---------------- legs
    for side, sx in (('R', -1.0), ('L', 1.0)):
        p = Part(f'thigh.{side}', f'thigh.{side}')
        p.add(geom_sphere((sx * 0.135, 0, 0.850), (0.108, 0.115, 0.115), segs=14, rings=10), 'leather')
        p.add(geom_tube([((sx * 0.138, 0, 0.840), 0.105), ((sx * 0.142, -0.005, 0.680), 0.096),
                         ((sx * 0.144, -0.005, 0.520), 0.083)], segs=14), 'leather')
        parts.append(p)

        p = Part(f'shin.{side}', f'shin.{side}')
        # knee cop
        p.add(geom_sphere((sx * 0.144, -0.018, 0.500), (0.092, 0.096, 0.090), segs=14, rings=10), 'leather_light')
        p.add(geom_bevel_box((sx * 0.144, -0.092, 0.505), (0.115, 0.042, 0.092), bevel=0.022), 'steel_dark')
        # boot shaft
        p.add(geom_tube([((sx * 0.144, 0, 0.470), 0.086), ((sx * 0.144, 0.005, 0.300), 0.082),
                         ((sx * 0.144, 0, 0.130), 0.076)], segs=14), 'leather')
        # boot cuff turn-over (dark)
        p.add(geom_tube([((sx * 0.144, 0.0, 0.450), 0.096), ((sx * 0.144, 0.0, 0.390), 0.093)], segs=14), 'leather_dark')
        parts.append(p)

        p = Part(f'foot.{side}', f'foot.{side}')
        p.add(geom_bevel_box((sx * 0.144, -0.065, 0.078), (0.170, 0.290, 0.140), bevel=0.042, segments=3), 'leather')
        # toe cap
        p.add(geom_sphere((sx * 0.144, -0.190, 0.072), (0.078, 0.075, 0.068), segs=12, rings=8), 'leather_light')
        # sole slab
        p.add(geom_bevel_box((sx * 0.144, -0.060, 0.018), (0.178, 0.305, 0.038), bevel=0.012), 'leather_dark')
        parts.append(p)

    objs = []
    for part in parts:
        obj, out = part.build(mats, None, outline_thick)
        built[part.name] = (part, obj, out)
        objs.append(obj)
    return built


def build_axe(mats, outline_thick):
    """Battle axe in local coords: grip at origin, shaft +Z toward blade head,
    blade extends +X (broad face normal Y).  Sized from the source weapon
    pixel bbox (~24 px in profile vs ~40 px body -> ~0.79 world total length,
    ~0.27 world blade extension)."""
    p = Part('Axe', None)
    # haft (steel-grey like the source weapon layer)
    p.add(geom_tube([((0, 0, -0.25), 0.018), ((0, 0, 0.0), 0.022),
                     ((0, 0, 0.30), 0.020), ((0, 0, 0.56), 0.018)], segs=12), 'steel_dark')
    # grip wrap (leather, with rings)
    p.add(geom_tube([((0, 0, -0.125), 0.028), ((0, 0, 0.0), 0.031), ((0, 0, 0.105), 0.028)], segs=12), 'leather_dark')
    for z in (-0.095, -0.030, 0.035, 0.090):
        p.add(geom_tube([((0, 0, z - 0.009), 0.033), ((0, 0, z + 0.009), 0.033)], segs=12), 'leather')
    # pommel + collar bands
    p.add(geom_sphere((0, 0, -0.268), (0.030, 0.030, 0.036), segs=12, rings=8), 'steel_dark')
    p.add(geom_tube([((0, 0, 0.215), 0.026), ((0, 0, 0.240), 0.026)], segs=12), 'steel_light')
    p.add(geom_tube([((0, 0, 0.480), 0.026), ((0, 0, 0.505), 0.026)], segs=12), 'steel_light')
    # axe head socket / collar
    p.add(geom_bevel_box((0.0, 0.0, 0.415), (0.082, 0.060, 0.130), bevel=0.016), 'steel_dark')

    def T(x, z):
        return (x * 0.62, (z - 0.585) * 0.70 + 0.415)

    # broad blade: polygon in XZ plane, thickness along Y (extruded)
    blade_poly = [T(x, z) for x, z in [
        (0.035, 0.705), (0.130, 0.790), (0.250, 0.815), (0.345, 0.775),
        (0.405, 0.680), (0.430, 0.575), (0.410, 0.465), (0.345, 0.360),
        (0.250, 0.310), (0.130, 0.335), (0.035, 0.430),
    ]]
    p.add(geom_prism_xz(blade_poly, -0.028, 0.028), 'steel_dark', smooth=False)
    inner_poly = [T(x, z) for x, z in [
        (0.085, 0.670), (0.165, 0.730), (0.260, 0.745), (0.330, 0.705),
        (0.360, 0.580), (0.330, 0.450), (0.260, 0.400), (0.165, 0.420),
        (0.085, 0.480),
    ]]
    p.add(geom_prism_xz(inner_poly, -0.038, 0.038), 'steel', smooth=False)
    edge_poly = [T(x, z) for x, z in [
        (0.320, 0.755), (0.400, 0.700), (0.452, 0.585), (0.425, 0.462),
        (0.340, 0.350), (0.305, 0.372), (0.388, 0.472), (0.410, 0.575),
        (0.365, 0.682),
    ]]
    p.add(geom_prism_xz(edge_poly, -0.019, 0.019), 'blade_edge', smooth=False)
    spike_poly = [T(x, z) for x, z in [
        (-0.045, 0.640), (-0.175, 0.600), (-0.185, 0.570), (-0.045, 0.530),
    ]]
    p.add(geom_prism_xz(spike_poly, -0.022, 0.022), 'steel_dark', smooth=False)
    # top cap / finial
    p.add(geom_bevel_box((0.0, 0.0, 0.575), (0.050, 0.050, 0.060), bevel=0.016), 'steel_light')

    part = p
    obj, outline_obj = part.build(mats, None, outline_thick)
    n = len(part.verts)
    cx = sum(v[0] for v in part.verts) / n
    cy = sum(v[1] for v in part.verts) / n
    cz = sum(v[2] for v in part.verts) / n
    return obj, outline_obj, part, Vector((cx, cy, cz))


def build_shadow(mats):
    """Flat black ground-shadow pool: 2 overlapping ellipses on z=0."""
    verts, faces = [], []
    for (cx, cy, rx, ry, segs) in [(0.0, -0.10, 0.56, 0.27, 24),
                                   (0.10, -0.02, 0.42, 0.22, 20),
                                   (-0.12, -0.04, 0.38, 0.20, 20)]:
        base = len(verts)
        verts.append((cx, cy, 0.004))
        for j in range(segs):
            th = 2 * math.pi * j / segs
            verts.append((cx + rx * math.cos(th), cy + ry * math.sin(th), 0.004))
        for j in range(segs):
            j2 = (j + 1) % segs
            faces.append((base, base + 1 + j, base + 1 + j2))
    mesh = bpy.data.meshes.new('Shadow')
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    mesh.materials.append(mats['shadow'])
    obj = bpy.data.objects.new('Shadow', mesh)
    bpy.context.collection.objects.link(obj)
    return obj


# ---------------------------------------------------------------- poses
def q_world_axes(rx, ry, rz):
    qx = Quaternion((1, 0, 0), math.radians(rx))
    qy = Quaternion((0, 1, 0), math.radians(ry))
    qz = Quaternion((0, 0, 1), math.radians(rz))
    return qz @ qy @ qx


BONE_REST_Q = {}


def cache_rest_q(arm):
    for pb in arm.pose.bones:
        BONE_REST_Q[pb.name] = pb.bone.matrix_local.to_quaternion()


def set_bone_rot(arm, bone, rot):
    pb = arm.pose.bones[bone]
    rest_q = BONE_REST_Q[bone]
    q = q_world_axes(*rot)
    pb.rotation_quaternion = rest_q.inverted() @ q @ rest_q


def apply_pose(arm, pose):
    for bone, rot in pose.get('bones', {}).items():
        if bone in arm.pose.bones:
            set_bone_rot(arm, bone, rot)
    arm.location = Vector(pose.get('loc', (0.0, 0.0, 0.0)))


def walk_pose(k):
    """10-frame walk: contact (f0/f5), down (f1/f6), passing (f3/f8), up;
    right leg leads first stride; right arm carries the axe low at the side."""
    phase = 2.0 * math.pi * k / 10.0
    c, s = math.cos(phase), math.sin(phase)
    knee_tab = [5, 8, 16, 30, 24, 5, 10, 32, 40, 18]
    knee_r = knee_tab[k % 10]
    knee_l = knee_tab[(k + 5) % 10]
    thigh_r = -28.0 * c - 2.0
    thigh_l = 28.0 * c - 2.0
    # vertical bob: lowest just after each contact (k=1 and k=6)
    z = -0.018 - 0.020 * math.cos(2.0 * math.pi * (k - 1) / 5.0)
    bones = {
        'hips': (2.0 + 1.0 * math.cos(2 * phase), 0.0, -5.0 * s),
        'spine': (5.0, 0.0, 7.0 * s),
        'chest': (2.0, 0.0, 4.0 * s),
        'neck': (-2.0, 0.0, -4.0 * s),
        'head': (-3.0 + 1.0 * math.cos(2 * phase), 0.0, -3.0 * s),
        'shoulder.R': (0.0, 1.0 * s, 0.0),
        'upper_arm.R': (-8.0 + 3.0 * c, 10.0, 0.0),
        'forearm.R': (-7.0, 0.0, 0.0),
        'hand.R': (5.0, 0.0, 0.0),
        'shoulder.L': (0.0, -2.0 * s, 0.0),
        'upper_arm.L': (-24.0 * c - 4.0, -10.0, 0.0),
        'forearm.L': (-16.0 - 12.0 * max(0.0, c), 0.0, 0.0),
        'hand.L': (0.0, 0.0, 0.0),
        'thigh.R': (thigh_r, 0.0, 0.0),
        'shin.R': (knee_r, 0.0, 0.0),
        'foot.R': (-(thigh_r + knee_r) * 0.72, 0.0, 0.0),
        'thigh.L': (thigh_l, 0.0, 0.0),
        'shin.L': (knee_l, 0.0, 0.0),
        'foot.L': (-(thigh_l + knee_l) * 0.72, 0.0, 0.0),
    }
    return {'loc': (0.0, 0.0, z), 'bones': bones}


# attack_slash 14 frames.  Bone values are (rx, ry, rz) degrees in armature
# rest axes: torso rx>0 leans forward; arm/leg bones hanging down rx<0 swings
# forward; ry>0 swings right limb outward (-X), ry<0 left limb outward (+X).
# Cumulative X rotation of the right-arm chain + torso pitch sets the held-axe
# pitch (rest grip points the shaft forward and ~8 deg down).
def _attack_row(loc, **kw):
    base = {
        'hips': (0, 0, 0), 'spine': (0, 0, 0), 'chest': (0, 0, 0),
        'neck': (0, 0, 0), 'head': (0, 0, 0),
        'shoulder.R': (0, 0, 0), 'upper_arm.R': (0, 10, 0), 'forearm.R': (-8, 0, 0), 'hand.R': (0, 0, 0),
        'shoulder.L': (0, 0, 0), 'upper_arm.L': (0, -10, 0), 'forearm.L': (-14, 0, 0), 'hand.L': (0, 0, 0),
        'thigh.R': (0, 0, 0), 'shin.R': (0, 0, 0), 'foot.R': (0, 0, 0),
        'thigh.L': (0, 0, 0), 'shin.L': (0, 0, 0), 'foot.L': (0, 0, 0),
    }
    base.update(kw)
    return {'loc': loc, 'bones': base}


ATTACK_TABLE = [
    # 0 guard: knees bent, axe low in right hand at right side blade down-forward
    _attack_row((0.00, 0.00, -0.055),
                hips=(2, 0, 0), spine=(8, 0, -4), chest=(4, 0, -4), neck=(0, 0, 4), head=(2, 0, 4),
                **{'upper_arm.R': (-12, 14, 0), 'forearm.R': (-18, 0, 0), 'hand.R': (22, 0, 0),
                   'upper_arm.L': (-10, -14, 0), 'forearm.L': (-30, 0, 0),
                   'thigh.R': (-16, 4, 0), 'shin.R': (30, 0, 0), 'foot.R': (-12, 0, 0),
                   'thigh.L': (-14, -4, 0), 'shin.L': (28, 0, 0), 'foot.L': (-12, 0, 0)}),
    # 1 toss / release: straightening, right arm swings up, axe leaves hand
    _attack_row((0.00, -0.02, -0.012),
                hips=(0, 0, -2), spine=(0, 0, -6), chest=(-2, 0, -4), head=(-4, 0, 2),
                **{'upper_arm.R': (-58, 40, 0), 'forearm.R': (-24, 0, 0), 'hand.R': (35, 0, 0),
                   'upper_arm.L': (-22, -18, 0), 'forearm.L': (-50, 0, 0),
                   'thigh.R': (-6, 2, 0), 'shin.R': (12, 0, 0), 'foot.R': (-4, 0, 0),
                   'thigh.L': (-6, -2, 0), 'shin.L': (12, 0, 0), 'foot.L': (-4, 0, 0)}),
    # 2 airborne rising: stretched tall on toes, right arm thrown up overhead
    _attack_row((0.00, 0.00, 0.030),
                hips=(-2, 0, -2), spine=(-5, 0, -4), chest=(-3, 0, 2), neck=(-5, 0, 0), head=(-10, 0, 0),
                **{'upper_arm.R': (-70, 60, 0), 'forearm.R': (-18, 0, 0), 'hand.R': (0, 0, 0),
                   'upper_arm.L': (-35, -25, 0), 'forearm.L': (-70, 0, 0),
                   'thigh.R': (0, 3, 0), 'shin.R': (2, 0, 0), 'foot.R': (16, 0, 0),
                   'thigh.L': (0, -3, 0), 'shin.L': (2, 0, 0), 'foot.L': (16, 0, 0)}),
    # 3 apex, fully extended, left arm out for balance
    _attack_row((0.00, 0.01, 0.036),
                hips=(-2, 0, 2), spine=(-6, 0, 4), chest=(-3, 0, 4), neck=(-4, 0, 0), head=(-8, 0, 0),
                **{'upper_arm.R': (-145, 44, 0), 'forearm.R': (-10, 0, 0), 'hand.R': (0, 0, 0),
                   'upper_arm.L': (-10, -38, 0), 'forearm.L': (-35, 0, 0),
                   'thigh.R': (-2, 3, 0), 'shin.R': (4, 0, 0), 'foot.R': (18, 0, 0),
                   'thigh.L': (-2, -3, 0), 'shin.L': (4, 0, 0), 'foot.L': (18, 0, 0)}),
    # 4 apex, tall, back arched slightly
    _attack_row((0.00, 0.01, 0.034),
                hips=(-2, 0, -1), spine=(-6, 0, 2), chest=(-2, 0, 1), neck=(-4, 0, 0), head=(-8, 0, 0),
                **{'upper_arm.R': (-155, 40, 0), 'forearm.R': (-8, 0, 0), 'hand.R': (0, 0, 0),
                   'upper_arm.L': (-8, -32, 0), 'forearm.L': (-30, 0, 0),
                   'thigh.R': (-2, 3, 0), 'shin.R': (4, 0, 0), 'foot.R': (18, 0, 0),
                   'thigh.L': (-2, -3, 0), 'shin.L': (4, 0, 0), 'foot.L': (18, 0, 0)}),
    # 5 tipping over from apex, knees loosening, left arm coming down
    _attack_row((0.00, -0.01, 0.014),
                hips=(0, 0, 0), spine=(8, 0, 0), chest=(4, 0, 0), neck=(-2, 0, 0), head=(-2, 0, 0),
                **{'upper_arm.R': (-134, 36, 0), 'forearm.R': (-14, 0, 0), 'hand.R': (0, 0, 0),
                   'upper_arm.L': (-10, -22, 0), 'forearm.L': (-20, 0, 0),
                   'thigh.R': (-8, 3, 0), 'shin.R': (16, 0, 0), 'foot.R': (6, 0, 0),
                   'thigh.L': (-8, -3, 0), 'shin.L': (16, 0, 0), 'foot.L': (6, 0, 0)}),
    # 6 leaning forward, right arm reaching up/forward to meet the falling axe
    _attack_row((0.00, -0.08, -0.045),
                hips=(4, 0, 0), spine=(24, 0, -4), chest=(10, 0, 0), neck=(2, 0, 0), head=(6, 0, 0),
                **{'upper_arm.R': (-98, 30, 0), 'forearm.R': (-18, 0, 0), 'hand.R': (10, 0, 0),
                   'upper_arm.L': (4, -22, 0), 'forearm.L': (-18, 0, 0),
                   'thigh.R': (-22, 3, 0), 'shin.R': (40, 0, 0), 'foot.R': (-12, 0, 0),
                   'thigh.L': (-20, -3, 0), 'shin.L': (38, 0, 0), 'foot.L': (-12, 0, 0)}),
    # 7 catch + lunge forward strike: torso pitched low, right arm thrust forward
    _attack_row((0.04, -0.21, -0.105),
                hips=(6, 0, -4), spine=(26, 0, -6), chest=(12, 0, -2), neck=(4, 0, 0), head=(10, 0, 2),
                **{'shoulder.R': (0, 0, -8),
                   'upper_arm.R': (-72, 6, -6), 'forearm.R': (-10, 0, 0), 'hand.R': (48, 0, 0),
                   'upper_arm.L': (34, -16, 0), 'forearm.L': (-22, 0, 0),
                   'thigh.R': (-48, 4, 0), 'shin.R': (42, 0, 0), 'foot.R': (8, 0, 0),
                   'thigh.L': (24, -4, 0), 'shin.L': (8, 0, 0), 'foot.L': (-24, 0, 0)}),
    # 8 deep crouch follow-through, right arm swung low in front
    _attack_row((0.03, -0.18, -0.185),
                hips=(8, 0, -2), spine=(29, 0, -4), chest=(13, 0, 0), neck=(6, 0, 0), head=(15, 0, 0),
                **{'upper_arm.R': (-54, 8, 0), 'forearm.R': (-24, 0, 0), 'hand.R': (54, 0, 0),
                   'upper_arm.L': (-18, -16, 0), 'forearm.L': (-44, 0, 0),
                   'thigh.R': (-54, 5, 0), 'shin.R': (84, 0, 0), 'foot.R': (-18, 0, 0),
                   'thigh.L': (-44, -5, 0), 'shin.L': (78, 0, 0), 'foot.L': (-22, 0, 0)}),
    # 9 recovery: still crouched, right arm sweeping out to his right side
    _attack_row((0.03, -0.17, -0.205),
                hips=(8, 0, 4), spine=(22, 0, 6), chest=(10, 0, 4), neck=(2, 0, 0), head=(8, 0, 0),
                **{'upper_arm.R': (-16, 56, 0), 'forearm.R': (-18, 0, 0), 'hand.R': (20, 0, 0),
                   'upper_arm.L': (-16, -22, 0), 'forearm.L': (-34, 0, 0),
                   'thigh.R': (-50, 5, 0), 'shin.R': (84, 0, 0), 'foot.R': (-18, 0, 0),
                   'thigh.L': (-42, -5, 0), 'shin.L': (78, 0, 0), 'foot.L': (-20, 0, 0)}),
    # 10 rising, right arm reaching out to his right side
    _attack_row((0.02, -0.13, -0.175),
                hips=(5, 0, 3), spine=(15, 0, 4), chest=(7, 0, 2), neck=(1, 0, 0), head=(3, 0, 0),
                **{'upper_arm.R': (-10, 76, 0), 'forearm.R': (-10, 0, 0), 'hand.R': (10, 0, 0),
                   'upper_arm.L': (-14, -18, 0), 'forearm.L': (-26, 0, 0),
                   'thigh.R': (-42, 4, 0), 'shin.R': (72, 0, 0), 'foot.R': (-14, 0, 0),
                   'thigh.L': (-36, -4, 0), 'shin.L': (66, 0, 0), 'foot.L': (-14, 0, 0)}),
    # 11 rising out of crouch, right arm raised out to his right side
    _attack_row((0.02, -0.09, -0.135),
                hips=(3, 0, 1), spine=(11, 0, 1), chest=(5, 0, 0), neck=(0, 0, 0), head=(0, 0, 0),
                **{'upper_arm.R': (-4, 90, 0), 'forearm.R': (-8, 0, 0), 'hand.R': (0, 0, 0),
                   'upper_arm.L': (-10, -12, 0), 'forearm.L': (-20, 0, 0),
                   'thigh.R': (-30, 4, 0), 'shin.R': (52, 0, 0), 'foot.R': (-10, 0, 0),
                   'thigh.L': (-27, -4, 0), 'shin.L': (48, 0, 0), 'foot.L': (-10, 0, 0)}),
    # 12 nearly upright, right arm raised out to receive
    _attack_row((0.01, -0.04, -0.080),
                hips=(1, 0, 0), spine=(8, 0, 0), chest=(3, 0, 0), head=(0, 0, 0),
                **{'upper_arm.R': (-6, 98, 0), 'forearm.R': (-12, 0, 0), 'hand.R': (0, 0, 0),
                   'upper_arm.L': (-8, -10, 0), 'forearm.L': (-16, 0, 0),
                   'thigh.R': (-17, 3, 0), 'shin.R': (30, 0, 0), 'foot.R': (-6, 0, 0),
                   'thigh.L': (-17, -3, 0), 'shin.L': (28, 0, 0), 'foot.L': (-6, 0, 0)}),
    # 13 settle to guard
    _attack_row((0.00, 0.00, -0.040),
                hips=(2, 0, 0), spine=(7, 0, -2), chest=(4, 0, -2), head=(1, 0, 2),
                **{'upper_arm.R': (-10, 14, 0), 'forearm.R': (-18, 0, 0), 'hand.R': (18, 0, 0),
                   'upper_arm.L': (-9, -12, 0), 'forearm.L': (-26, 0, 0),
                   'thigh.R': (-8, 3, 0), 'shin.R': (16, 0, 0), 'foot.R': (-4, 0, 0),
                   'thigh.L': (-8, -3, 0), 'shin.L': (16, 0, 0), 'foot.L': (-4, 0, 0)}),
]
ATTACK_AIRBORNE = {1, 2, 3, 4, 5, 6, 9, 10, 11, 12}
# out-of-screen tumble (about local X) and shaft roll (about local Z)
ATTACK_SPIN = {
    1: (4.0, 0.0), 2: (24.0, 35.0), 3: (86.0, 95.0), 4: (84.0, 150.0),
    5: (72.0, 200.0), 6: (6.0, 245.0),
    9: (10.0, 300.0), 10: (34.0, 350.0), 11: (20.0, 400.0), 12: (4.0, 450.0),
}


def attack_pose(k):
    return ATTACK_TABLE[k]


def all_pose_bones(pose):
    return list(pose.get('bones', {}).keys())


# ---------------------------------------------------------------- camera
CAM_PITCH_DEG = 48.0
CAM_LENS_MM = 50.0
CAM_SENSOR_MM = 36.0
VIEW_V_AT_TARGET = 5.20
ANCHOR_PX_Y = 535.0
RES = 768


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
        'base_world_per_source_px': 0.0375,
        'world_per_source_px': 0.0375,
        'render_px_per_source_px': 0.0375 / (VIEW_V_AT_TARGET / RES),
        'source_px_per_render_px': (VIEW_V_AT_TARGET / RES) / 0.0375,
        'cam_pos': list(pos), 'look_at': list(look_at),
        'cam_right': list(cam_right), 'cam_up': list(cam_up),
        'view_dir': list(view),
        'anchor_px_expected': [RES / 2.0, ANCHOR_PX_Y],
        'res': RES,
    }, cam_right, cam_up, view, Vector((0, 0, 0))


def build_lights():
    """Key / fill / rim area lights fixed in camera space (front-left key)."""
    specs = [
        # name, location, target, energy, size, color
        ('Key',  (-2.6, -4.2, 4.0), (0, 0, 1.05), 215.0, 3.5, (1.0, 0.98, 0.94)),
        ('Fill', (3.4, -3.6, 2.0), (0, 0, 1.05), 85.0, 4.5, (0.90, 0.94, 1.0)),
        ('Rim',  (1.0, 3.8, 3.6), (0, 0, 1.15), 115.0, 3.0, (0.85, 0.90, 1.0)),
        ('Top',  (0.0, -0.5, 4.6), (0, 0, 1.10), 45.0, 4.0, (1.0, 1.0, 1.0)),
    ]
    for name, loc, tgt, energy, size, col in specs:
        ld = bpy.data.lights.new('L_' + name, 'AREA')
        ld.energy = energy
        ld.shape = 'DISK'
        ld.size = size
        ld.color = col
        ld.use_shadow = False
        ob = bpy.data.objects.new('L_' + name, ld)
        bpy.context.collection.objects.link(ob)
        ob.location = Vector(loc)
        direction = Vector(tgt) - Vector(loc)
        ob.rotation_euler = direction.to_track_quat('-Z', 'Y').to_euler()
    # soft world fill
    world = bpy.data.worlds.new('World')
    world.use_nodes = True
    bg = world.node_tree.nodes.get('Background')
    if bg is not None:
        bg.inputs['Color'].default_value = (0.06, 0.07, 0.09, 1.0)
        bg.inputs['Strength'].default_value = 1.0
    bpy.context.scene.world = world


# ---------------------------------------------------------------- axe helpers
def screen_rot_matrix(alpha_deg, cam_right, cam_up, view):
    """Axe local Z (shaft) -> screen-plane direction (cos a right, sin a down),
    local X (blade) -> perpendicular in screen plane, local Y -> view."""
    a = math.radians(alpha_deg)
    down = -cam_up
    d = cam_right * math.cos(a) + down * math.sin(a)
    e = cam_right * (-math.sin(a)) + down * math.cos(a)
    return Matrix((
        (e.x, view.x, d.x, 0.0),
        (e.y, view.y, d.y, 0.0),
        (e.z, view.z, d.z, 0.0),
        (0.0, 0.0, 0.0, 1.0),
    ))


def choose_axis_dir(axis_deg, action, airborne):
    a = math.radians(axis_deg)
    dx, dy = math.cos(a), math.sin(a)
    if airborne:
        if dy < 0:
            dx, dy = -dx, -dy
    elif action == 'walk':
        if abs(dy) >= 0.55:
            if dy > 0:
                dx, dy = -dx, -dy
        else:
            if dx > 0:
                dx, dy = -dx, -dy
    else:
        if abs(dy) >= 0.5:
            if dy < 0:
                dx, dy = -dx, -dy
        else:
            if dx > 0:
                dx, dy = -dx, -dy
    return math.degrees(math.atan2(dy, dx))


def choose_airborne_spin(weapon, wps, k):
    """Data-driven airborne tumble/roll: the measured source weapon bbox
    (size / area) tells how foreshortened and how edge-on the spinning axe is
    in that frame.  The shaft points along the measured PCA axis (choose_axis_dir)
    and is tumbled about local X so its projected length matches the source
    bbox max dimension; the roll parity (face-on vs edge-on) matches the source
    bbox aspect.  Roll quarters / tumble changes make it visibly spin
    end-over-end; tiny source frames (compact glints) become compact end-on
    shapes instead of a permanently full-size axe."""
    base_t, base_roll = ATTACK_SPIN.get(k, (0.0, 0.0))
    if weapon is None:
        return base_t, base_roll
    w, h = weapon.get('size', [10, 10])
    area = float(weapon.get('px', max(w, h)))
    maxd = float(max(w, h))
    mind = float(max(1, min(w, h)))
    # only override the authored spin table when the source weapon is tiny /
    # compact / thin (the 3D axe would otherwise be a permanently full-size
    # silhouette where the source draws a small glint or edge-on sliver)
    if not (area <= 20.0 or maxd <= 9.0):
        return base_t, base_roll
    L_model = 0.90 / max(wps, 1e-6)   # approximate full axe extent in source px
    ratio = max(0.12, min(1.0, maxd / max(L_model, 1e-6)))
    tumble = math.degrees(math.acos(ratio))
    aspect = maxd / mind
    pca_aspect = float(weapon.get('aspect', aspect) or aspect)
    thin = (aspect >= 4.0) or (pca_aspect >= 4.5) or (maxd <= 4.0 and area <= 6.0)
    if maxd <= 10.0 and area <= 22.0 and aspect < 3.5 and pca_aspect < 3.0:
        thin = True
        tumble = max(tumble, 76.0)
    if thin:
        q = round((base_roll - 90.0) / 180.0)
        roll = 90.0 + 180.0 * q
    else:
        q = round(base_roll / 180.0)
        roll = 180.0 * q
    roll += 25.0 * math.sin(0.9 * k + 0.4)
    return tumble, roll


def grip_rest_matrix():
    """Character-space held grip orientation: shaft forward (-Y) tilted ~9 deg
    down, blade plane vertical (broad face normal along +-X).  Matches the
    measured source weapon PCA axis across facings (dir0 ~90, dir4 ~175, dir8
    ~90 mod 180)."""
    ang = math.radians(9.0)
    Z = Vector((0.0, -math.cos(ang), -math.sin(ang)))
    Y = Vector((-1.0, 0.0, 0.0))
    X = Y.cross(Z).normalized()
    R = Matrix((
        (X.x, Y.x, Z.x, 0.0),
        (X.y, Y.y, Z.y, 0.0),
        (X.z, Y.z, Z.z, 0.0),
        (0.0, 0.0, 0.0, 1.0),
    ))
    return Matrix.Translation(PALM_R) @ R


# ---------------------------------------------------------------- checks
def _eval_verts(obj, depsgraph):
    ev = obj.evaluated_get(depsgraph)
    me = ev.to_mesh()
    n = len(me.vertices)
    import numpy as np
    co = np.empty(n * 3, dtype=np.float32)
    me.vertices.foreach_get('co', co)
    co = co.reshape(n, 3)
    mw = ev.matrix_world
    mat = np.array([[mw[0][0], mw[0][1], mw[0][2], mw[0][3]],
                    [mw[1][0], mw[1][1], mw[1][2], mw[1][3]],
                    [mw[2][0], mw[2][1], mw[2][2], mw[2][3]]], dtype=np.float32)
    world = co @ mat[:, :3].T + mat[:, 3]
    polys = [tuple(p.vertices) for p in me.polygons]
    ev.to_mesh_clear()
    return world, polys


def _min_dist(a, b):
    import numpy as np
    # numpy chunked brute force (vertex sets are small: <= few thousand)
    best = 1e9
    for i in range(0, len(a), 512):
        aa = a[i:i + 512]
        d = np.sqrt(((aa[:, None, :] - b[None, :, :]) ** 2).sum(-1)).min()
        best = min(best, float(d))
    return best


def _project_verts(verts, scene, cam):
    import numpy as np
    out = np.empty((len(verts), 2), dtype=np.float32)
    for i, p in enumerate(verts):
        co = world_to_camera_view(scene, cam, Vector((float(p[0]), float(p[1]), float(p[2]))))
        out[i, 0] = co.x * RES
        out[i, 1] = (1.0 - co.y) * RES
    return out


def axe_checks_for_frame(scene, cam, frame, action, d, k, hand_obj, body_objs, axe_obj, airborne):
    """Numeric checks: hand-axe 3D/2D gap + BVH overlap for held frames;
    axe-body separation + projection for airborne frames."""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    axe_v, axe_polys = _eval_verts(axe_obj, depsgraph)
    hand_v, hand_polys = _eval_verts(hand_obj, depsgraph)
    res = {'frame': k, 'dir': d, 'action': action, 'held': not airborne}
    # 3D BVH overlap (surface intersection) between hand and axe
    bvh_hand = BVHTree.FromPolygons([tuple(v) for v in hand_v.tolist()], hand_polys)
    bvh_axe = BVHTree.FromPolygons([tuple(v) for v in axe_v.tolist()], axe_polys)
    overlap = bvh_hand.overlap(bvh_axe)
    res['hand_axe_bvh_overlap_pairs'] = len(overlap)
    res['hand_axe_min_dist_3d'] = round(_min_dist(hand_v, axe_v), 5)
    # 2D projected gap and bbox overlap (render px)
    ha2 = _project_verts(hand_v, scene, cam)
    ax2 = _project_verts(axe_v, scene, cam)
    res['hand_axe_min_gap_2d_px'] = round(_min_dist(ha2, ax2), 2)
    hb = [float(ha2[:, 0].min()), float(ha2[:, 1].min()), float(ha2[:, 0].max()), float(ha2[:, 1].max())]
    ab = [float(ax2[:, 0].min()), float(ax2[:, 1].min()), float(ax2[:, 0].max()), float(ax2[:, 1].max())]
    res['hand_bbox_2d_px'] = [round(x, 1) for x in hb]
    res['axe_bbox_2d_px'] = [round(x, 1) for x in ab]
    res['bbox_overlap_2d'] = bool(not (hb[2] < ab[0] or ab[2] < hb[0] or hb[3] < ab[1] or ab[3] < hb[1]))
    # axe centroid projected
    ac = axe_v.mean(axis=0)
    aco = world_to_camera_view(scene, cam, Vector((float(ac[0]), float(ac[1]), float(ac[2]))))
    res['axe_centroid_proj_px'] = [round(aco.x * RES, 1), round((1.0 - aco.y) * RES, 1)]
    # body separation (for airborne check)
    if airborne:
        min2 = 1e9
        min3 = 1e9
        for ob in body_objs:
            bv, _ = _eval_verts(ob, depsgraph)
            if len(bv) == 0:
                continue
            b2 = _project_verts(bv, scene, cam)
            min2 = min(min2, _min_dist(ax2, b2))
            min3 = min(min3, _min_dist(axe_v, bv))
        res['axe_body_min_gap_2d_px'] = round(float(min2), 2)
        res['axe_body_min_dist_3d'] = round(float(min3), 5)
    else:
        min2 = 1e9
        for ob in body_objs:
            if ob is hand_obj:
                continue
            bv, _ = _eval_verts(ob, depsgraph)
            if len(bv) == 0:
                continue
            b2 = _project_verts(bv, scene, cam)
            min2 = min(min2, _min_dist(ax2, b2))
        res['axe_otherbody_min_gap_2d_px'] = round(float(min2), 2)
    return res


# ---------------------------------------------------------------- build actions
def _pose_loc(action, k):
    return walk_pose(k)['loc'] if action == 'walk' else attack_pose(k)['loc']


def build_and_render(sc, arm, rig_root, parts_built, axe_obj, axe_outline, axe_centroid_local,
                     shadow_ob, cam, cam_meta, cam_right, cam_up, view, traj, dirs,
                     actions, out_dir, body_out_dir, align, args, only_frames=None,
                     pose_offsets=None):
    shadow_out_dir = Path(args.shadow_out).expanduser() if args.shadow_out else None
    if shadow_out_dir is not None:
        shadow_out_dir.mkdir(parents=True, exist_ok=True)
    timings = []
    meta = {
        'pose_offsets_frames': len(pose_offsets or {}),
        'camera': cam_meta, 'engine': sc.render.engine,
        'shading': 'EEVEE key+fill+rim area lights, Principled materials, Standard view',
        'view_transform': 'Standard', 'outline': bool(args.outline),
        'materials_srgb': {k: list(v[0]) for k, v in MATERIALS.items()},
        'base_world_per_source_px': 0.0375,
        'alignment': {str(d): align.get(d, {'scale': 1.0, 'shift_x': 0.0, 'shift_y': 0.0}) for d in dirs},
        'dirs': {}, 'timings': timings, 'bodyonly_renders': 0,
        'axe_checks': {},
    }
    meta_cam = dict(cam_meta)
    origin = Vector((0, 0, 0))
    shadow_base_loc = Vector((0, 0, 0))

    # cache hand.R parent rest matrix at rest pose for the constant grip offset
    rig_root.rotation_euler = (0, 0, 0)
    arm.location = (0, 0, 0)
    for pb in arm.pose.bones:
        pb.rotation_quaternion = (1, 0, 0, 0)
    sc.frame_set(1)
    bpy.context.view_layer.update()
    pb_rest = arm.pose.bones['hand.R']
    P_rest = (arm.matrix_world @ pb_rest.matrix @
              Matrix.Translation((0.0, arm.data.bones['hand.R'].length, 0.0)))
    grip_world_rest = grip_rest_matrix()
    L_held = P_rest.inverted() @ grip_world_rest
    l_loc, l_rot, _ = L_held.decompose()
    held_local_q = l_rot.copy()
    meta['grip_rest_local'] = {'loc': list(l_loc), 'quat': list(held_local_q)}

    axe_obj.rotation_mode = 'QUATERNION'
    axe_centroid_local = Vector(axe_centroid_local)
    hand_obj = parts_built['hand.R'][1]
    body_objs = [v[1] for v in parts_built.values()] + [v[2] for v in parts_built.values() if v[2] is not None]
    for ob in body_objs:
        ob.rotation_mode = 'XYZ' if ob.rotation_mode != 'QUATERNION' else ob.rotation_mode

    # ---- build bone-rotation actions, one per clip.  Object location (root
    # motion incl. per-frame pose offsets) and the ground shadow location are
    # set directly per frame (not keyed) so the render evaluation does not
    # overwrite them.
    arm.animation_data_create()
    arm_actions = {}
    shadow_ob.rotation_mode = 'XYZ'
    telemetry = {}
    for action, n in actions:
        act = bpy.data.actions.new(f'{action}_v2')
        arm.animation_data.action = act
        for k in range(n):
            f = k + 1
            pose = walk_pose(k) if action == 'walk' else attack_pose(k)
            for bone, rot in pose['bones'].items():
                if bone in arm.pose.bones:
                    set_bone_rot(arm, bone, rot)
                    arm.pose.bones[bone].keyframe_insert('rotation_quaternion', frame=f)
        arm_actions[action] = act
    # shadow is rendered in its own Workbench pass (composited behind the body
    # by post-process, matching the engine's body-over-shadow draw order)
    shadow_ob.hide_render = True

    # ---- per-direction: axe keys, renders, checks
    for d in dirs:
        al = align.get(d, {'scale': 1.0, 'shift_x': 0.0, 'shift_y': 0.0})
        wps = 0.0375 * float(al.get('scale', 1.0))
        shx = float(al.get('shift_x', 0.0))
        shy = float(al.get('shift_y', 0.0))
        rig_root.rotation_euler = (0.0, 0.0, -math.radians(DIR_STEP_DEG * d))
        shadow_ob_rot_z = math.radians(DIR_STEP_DEG * d)
        shadow_ob.rotation_euler = (0.0, 0.0, shadow_ob_rot_z)
        meta['dirs'][str(d)] = {'compass': COMPASS[d], 'z_rot_deg': -DIR_STEP_DEG * d,
                                'align': al, 'actions': {}}
        for action, n in actions:
            arm.animation_data.action = arm_actions[action]
            axe_action = bpy.data.actions.new(f'{action}_axe_dir{d}_v2')
            axe_obj.animation_data_create()
            axe_obj.animation_data.action = axe_action
            dkey = 'attack' if action == 'attack' else 'walk'
            frames_traj = traj['actions'][dkey]['dirs'][d]['frames']
            nsrc = len(frames_traj)
            frame_info = []
            prev_q = None
            for k in range(n):
                f = k + 1
                sc.frame_set(f)
                base_loc = _pose_loc(action, k)
                off = (pose_offsets or {}).get(f'{action}_dir{d}_f{k:02d}', (0.0, 0.0, 0.0))
                arm.location = Vector((base_loc[0] + off[0], base_loc[1] + off[1], base_loc[2] + off[2]))
                shadow_ob.location = Vector((base_loc[0] + off[0], base_loc[1] + off[1], 0.0))
                shadow_ob.rotation_euler = (0.0, 0.0, shadow_ob_rot_z)
                bpy.context.view_layer.update()
                pb = arm.pose.bones['hand.R']
                weapon = frames_traj[k].get('weapon') if k < nsrc else None
                airborne = action == 'attack' and k in ATTACK_AIRBORNE
                if airborne:
                    if weapon is not None:
                        cx, cy = weapon['centroid']
                        axis = weapon.get('axis_deg', 90.0)
                    else:
                        # measured source is a tiny placeholder: park over head
                        cx, cy, axis = 0.0, -55.0, 90.0
                    pos = (origin + cam_right * ((cx - shx) * wps) +
                           cam_up * (-(cy - shy) * wps) - view * 0.12)
                    alpha = choose_axis_dir(axis, action, airborne=True)
                    tumble, roll = choose_airborne_spin(weapon, wps, k)
                    B = screen_rot_matrix(alpha, cam_right, cam_up, view)
                    R = B @ Matrix.Rotation(math.radians(tumble), 4, 'X') @ Matrix.Rotation(math.radians(roll), 4, 'Z')
                    desired = Matrix.Translation(pos) @ R @ Matrix.Translation(-axe_centroid_local)
                else:
                    desired = None  # handled by constant local grip transform
                if desired is None:
                    loc = l_loc.copy()
                    q = held_local_q.copy()
                else:
                    P = (arm.matrix_world @ pb.matrix @
                         Matrix.Translation((0.0, arm.data.bones['hand.R'].length, 0.0)))
                    local = P.inverted() @ desired
                    loc, rot, _scl = local.decompose()
                    q = rot.copy()
                if prev_q is not None and q.dot(prev_q) < 0:
                    q.negate()
                prev_q = q
                axe_obj.location = loc
                axe_obj.rotation_quaternion = q
                axe_obj.keyframe_insert('location', frame=f)
                axe_obj.keyframe_insert('rotation_quaternion', frame=f)
                frame_info.append({
                    'frame': k, 'airborne': bool(airborne),
                    'weapon_present': weapon is not None,
                    'weapon_centroid': weapon['centroid'] if weapon is not None else None,
                    'weapon_axis_deg': weapon.get('axis_deg') if weapon is not None else None,
                })
            meta['dirs'][str(d)]['actions'][action] = {'frames': frame_info}

            # numeric checks for selected frames (held f0/f7 + airborne f2-f6 + f1,8,9-13 cheap subset)
            check_frames = set(range(n)) if d in (0, 4) else {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13}
            for k in range(n):
                f = k + 1
                sc.frame_set(f)
                base_loc = _pose_loc(action, k)
                off = (pose_offsets or {}).get(f'{action}_dir{d}_f{k:02d}', (0.0, 0.0, 0.0))
                arm.location = Vector((base_loc[0] + off[0], base_loc[1] + off[1], base_loc[2] + off[2]))
                shadow_ob.location = Vector((base_loc[0] + off[0], base_loc[1] + off[1], 0.0))
                shadow_ob.rotation_euler = (0.0, 0.0, shadow_ob_rot_z)
                bpy.context.view_layer.update()
                airborne = action == 'attack' and k in ATTACK_AIRBORNE
                if k in check_frames and (airborne or k in (0, 7, 8, 13)):
                    try:
                        chk = axe_checks_for_frame(sc, cam, f, action, d, k, hand_obj,
                                                   body_objs, axe_obj, airborne)
                        meta['axe_checks'][f'{action}_dir{d}_f{k:02d}'] = chk
                    except Exception as e:
                        meta['axe_checks'][f'{action}_dir{d}_f{k:02d}'] = {'error': repr(e)}
                if only_frames is not None and (action, d, k) not in only_frames:
                    continue
                if args.skip_full:
                    pass
                else:
                    out_path = out_dir / f'{action}_dir{d}_f{k:02d}.png'
                    sc.render.filepath = str(out_path)
                    t0 = time.perf_counter()
                    bpy.ops.render.render(write_still=True)
                    dt = time.perf_counter() - t0
                    timings.append({'action': action, 'dir': d, 'frame': k, 'seconds': round(dt, 4)})
                if body_out_dir is not None and not args.skip_bodyonly:
                    axe_visible = not axe_obj.hide_render
                    out_visible = axe_outline is not None and not axe_outline.hide_render
                    axe_obj.hide_render = True
                    if axe_outline is not None:
                        axe_outline.hide_render = True
                    body_path = body_out_dir / f'{action}_dir{d}_f{k:02d}.png'
                    sc.render.filepath = str(body_path)
                    bpy.ops.render.render(write_still=True)
                    axe_obj.hide_render = not axe_visible
                    if axe_outline is not None:
                        axe_outline.hide_render = not out_visible
                    meta['bodyonly_renders'] += 1
    # ---- shadow pass (Workbench flat black, composited behind the body later)
    if shadow_out_dir is not None and not args.skip_full:
        hide_obs = [v[1] for v in parts_built.values()] + [v[2] for v in parts_built.values() if v[2] is not None]
        hide_obs += [axe_obj] + ([axe_outline] if axe_outline is not None else [])
        saved = {ob.name: ob.hide_render for ob in hide_obs}
        for ob in hide_obs:
            ob.hide_render = True
        shadow_ob.hide_render = False
        sc.render.engine = 'BLENDER_WORKBENCH'
        sc.display.shading.light = 'FLAT'
        sc.display.shading.color_type = 'MATERIAL'
        sc.display.shading.show_shadows = False
        sc.display.shading.show_cavity = False
        sc.display.shading.show_object_outline = False
        sc.display.shading.show_specular_highlight = False
        sc.render.film_transparent = True
        t0 = time.perf_counter()
        n_shadow = 0
        for d in dirs:
            rig_root.rotation_euler = (0.0, 0.0, -math.radians(DIR_STEP_DEG * d))
            shadow_ob.rotation_euler = (0.0, 0.0, math.radians(DIR_STEP_DEG * d))
            for action, n in actions:
                arm.animation_data.action = arm_actions[action]
                for k in range(n):
                    if only_frames is not None and (action, d, k) not in only_frames:
                        continue
                    sc.frame_set(k + 1)
                    base_loc = _pose_loc(action, k)
                    off = (pose_offsets or {}).get(f'{action}_dir{d}_f{k:02d}', (0.0, 0.0, 0.0))
                    shadow_ob.location = Vector((base_loc[0] + off[0], base_loc[1] + off[1], 0.0))
                    shadow_ob.rotation_euler = (0.0, 0.0, math.radians(DIR_STEP_DEG * d))
                    bpy.context.view_layer.update()
                    sc.render.filepath = str(shadow_out_dir / f'{action}_dir{d}_f{k:02d}.png')
                    bpy.ops.render.render(write_still=True)
                    n_shadow += 1
        meta['shadow_pass_seconds'] = round(time.perf_counter() - t0, 3)
        meta['shadow_renders'] = n_shadow
        sc.render.engine = 'BLENDER_EEVEE'
        for ob in hide_obs:
            ob.hide_render = saved.get(ob.name, False)
        shadow_ob.hide_render = True
    return meta


def main():
    argv = sys.argv
    if '--' in argv:
        argv = argv[argv.index('--') + 1:]
    else:
        argv = []
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=str(Path.home() / 'hd-exp/sprite-pilot/blender-3d-v2/renders'))
    ap.add_argument('--bodyonly-out', default='')
    ap.add_argument('--shadow-out', default='')
    ap.add_argument('--align-json', default='')
    ap.add_argument('--meta', default=str(Path.home() / 'hd-exp/sprite-pilot/blender-3d-v2/render_meta.json'))
    ap.add_argument('--dirs', default='all')
    ap.add_argument('--actions', default='walk,attack')
    ap.add_argument('--res', type=int, default=RES)
    ap.add_argument('--outline', type=int, default=1)
    ap.add_argument('--outline-thick', type=float, default=0.030)
    ap.add_argument('--skip-full', action='store_true')
    ap.add_argument('--skip-bodyonly', action='store_true')
    ap.add_argument('--frame-list', default='')
    ap.add_argument('--pose-offsets-json', default='')
    args = ap.parse_args(argv)

    out_dir = Path(args.out).expanduser()
    out_dir.mkdir(parents=True, exist_ok=True)
    body_out_dir = Path(args.bodyonly_out).expanduser() if args.bodyonly_out else None
    if body_out_dir is not None:
        body_out_dir.mkdir(parents=True, exist_ok=True)
    align = {}
    if args.align_json:
        raw = json.loads(Path(args.align_json).expanduser().read_text())
        for k, v in raw.items():
            d = int(k)
            if isinstance(v, dict):
                align[d] = {'scale': float(v.get('scale', 1.0)),
                            'shift_x': float(v.get('shift_x', 0.0)),
                            'shift_y': float(v.get('shift_y', 0.0))}
            else:
                align[d] = {'scale': float(v), 'shift_x': 0.0, 'shift_y': 0.0}
    pose_offsets = {}
    if args.pose_offsets_json:
        raw_off = json.loads(Path(args.pose_offsets_json).expanduser().read_text())
        pose_offsets = {k: [float(x) for x in v] for k, v in raw_off.items()}
    dirs = list(range(9)) if args.dirs == 'all' else [int(x) for x in args.dirs.split(',')]
    wanted = set(args.actions.split(','))
    actions = [(a, n) for a, n in ACTIONS if a in wanted]
    only_frames = None
    if args.frame_list:
        only_frames = set()
        for tok in args.frame_list.split(','):
            a, d, f = tok.split(':')
            only_frames.add((a, int(d), int(f)))

    # wipe default scene
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    sc = bpy.context.scene
    sc.render.engine = 'BLENDER_EEVEE'
    try:
        sc.eevee.taa_render_samples = 16
    except Exception:
        pass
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
    build_lights()
    rig_root = bpy.data.objects.new('RigRoot', None)
    bpy.context.collection.objects.link(rig_root)
    arm = build_armature()
    arm.parent = rig_root
    arm.matrix_parent_inverse = Matrix.Identity(4)
    cache_rest_q(arm)
    # build body parts with an armature reference so skinning applies immediately
    outline_thick = args.outline_thick if args.outline else 0.0
    parts_built = {}

    # We rebuild the Part -> object flow with arm binding by monkey-adding arm
    # to build_body_parts output: simplest is to re-implement binding after
    # build using build_body_parts which already returns unbound objects.
    built = build_body_parts(mats, outline_thick)
    for name, (part, obj, out) in built.items():
        bone = part.bone
        for o in (obj, out):
            if o is None:
                continue
            vg = o.vertex_groups.new(name=bone)
            vg.add(list(range(len(o.data.vertices))), 1.0, 'REPLACE')
            mod = o.modifiers.new('Armature', 'ARMATURE')
            mod.object = arm
            o.parent = arm
            o.matrix_parent_inverse = Matrix.Identity(4)
        parts_built[name] = (part, obj, out)
    axe_obj, axe_outline, axe_part, axe_centroid_local = build_axe(mats, outline_thick)
    axe_obj.parent = arm
    axe_obj.parent_type = 'BONE'
    axe_obj.parent_bone = 'hand.R'
    axe_obj.matrix_parent_inverse = Matrix.Identity(4)
    if axe_outline is not None:
        # outline follows the axe: parent to the same bone, same identity basis
        axe_outline.parent = arm
        axe_outline.parent_type = 'BONE'
        axe_outline.parent_bone = 'hand.R'
        axe_outline.matrix_parent_inverse = Matrix.Identity(4)
        # copy initial transform later each frame by constraining via same keys
    shadow = build_shadow(mats)
    shadow.parent = rig_root
    shadow.matrix_parent_inverse = Matrix.Identity(4)
    cam, cam_meta, cam_right, cam_up, view, origin = build_camera()
    if args.res != RES:
        sc.render.resolution_x = sc.render.resolution_y = args.res
        cam_meta['res'] = args.res

    # The axe outline must track the axe object: simplest is to parent the
    # outline object to the axe object itself (so its local transform follows
    # the bone-parented axe exactly).
    if axe_outline is not None:
        axe_outline.parent = axe_obj
        axe_outline.parent_type = 'OBJECT'
        axe_outline.parent_bone = ''
        axe_outline.matrix_parent_inverse = Matrix.Identity(4)
        axe_outline.location = (0, 0, 0)
        axe_outline.rotation_euler = (0, 0, 0)

    traj = json.loads(TRAJ_PATH.read_text())
    t_all = time.perf_counter()
    meta = build_and_render(sc, arm, rig_root, parts_built, axe_obj, axe_outline,
                            axe_centroid_local, shadow, cam, cam_meta, cam_right,
                            cam_up, view, traj, dirs, actions, out_dir,
                            body_out_dir, align, args, only_frames=only_frames,
                            pose_offsets=pose_offsets)
    meta['total_seconds'] = round(time.perf_counter() - t_all, 2)
    meta['traj_path'] = str(TRAJ_PATH)
    meta['axe_centroid_local'] = list(axe_centroid_local)
    meta_path = Path(args.meta).expanduser()
    meta_path.parent.mkdir(parents=True, exist_ok=True)
    meta_path.write_text(json.dumps(meta, indent=1))
    print('WROTE', meta_path, 'renders', len(meta['timings']), 'total', meta['total_seconds'])
    print('ANCHOR_PROJECTED', world_to_camera_view(sc, cam, Vector((0, 0, 0))))


if __name__ == '__main__':
    main()
