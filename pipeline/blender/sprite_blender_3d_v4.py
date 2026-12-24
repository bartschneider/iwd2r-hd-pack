#!/usr/bin/env python3
"""Blender-side builder/renderer for the 3D sprite pilot v4 (human fighter + axe).

v4 = PR #33 review follow-up (sprite-blender-replacement-v2): engine-correct
CHMB1 human-male body silhouette proportions (slimmer horizontal scale, smaller
axe relative to the taller body), brighter steel/leather/skin material ramps
matching the CHMB1 baseline source hmf_l block brightness, a simpler readable
head (tan face patch, dark swept hair, smaller dark beard, larger eye sockets)
and a 25-frame READY key (CHMB1G1 has 25 frame slots per direction, driven by
its 6-key breathing LUT).

Original v3 docstring follows.

v3 replaces v2's soft primitive blobs

v3 replaces v2's soft primitive blobs ("playdoh") with hard-surface low-poly
geometry built procedurally: explicit polygon plates + bevels, arc-shell body
armour (segmented breastplate, plackart lames, layered pauldrons with rims,
gorget/neck guard, fauld lames, buckle, diagonal strap + pouch), folded ragged
cloth skirt panels, faceted limbs with elbow cops / flared vambraces / blocky
gauntlets, angular knee cops / greaves / cuffed boots, a real faceted head with
jaw/cheek planes, brow ridge, nose, ears, eye sockets, swept-back hair mass and
shaped beard, a red neck scarf, and a shaped battle axe with a ground edge
bevel and a notch.  Materials carry procedural noise/voronoi bump + roughness
and subtle colour variation; the pipeline (20-bone rig, PR #21 pose keys,
per-direction alignment, airborne axe trajectory, EEVEE key/fill lighting,
inverted-hull outline, separate ground-shadow pass, g_1x_mode -> hmf_l) is the
v2 pipeline at 512x512 RGBA.

Inside live Blender (via MCP execute_code) call build_live_scene() to rebuild
the scene in place.  Headless:

  /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup \
      --python pipeline/blender/sprite_blender_3d_v3.py -- --out ... --dirs all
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
TRAJ_PATH = REPO / 'pipeline' / 'experiments' / 'sprite-anim-study-trajectory-chmb1.json'
COMPASS = ['S', 'SSW', 'SW', 'SWW', 'W', 'NWW', 'NW', 'NNW', 'N']
ACTIONS = [('walk', 10), ('attack', 14), ('ready', 25)]
LIVE_ACTIONS = [('walk', 10), ('attack', 14)]
DIR_STEP_DEG = 22.5

# ---------------------------------------------------------------- materials
# name: (srgb, roughness, metallic, emission, texture_kind)
MATERIALS = {
    # v4 brightness pass: steel/leather/skin ramps lifted to match the CHMB1
    # human-male baseline source hmf_l block brightness (source metal+armor
    # lum ~74-114, leather ~63, skin ~111); dark cloth stays the source's
    # near-black tunic/vest ramp (main_cloth lum ~26).
    'steel':         ((170, 176, 184), 0.50, 0.0, False, 'steel'),
    'steel_dark':    ((110, 116, 126), 0.54, 0.0, False, 'steel'),
    'steel_light':   ((222, 226, 232), 0.44, 0.0, False, 'steel'),
    'blade':         ((202, 206, 212), 0.40, 0.0, False, 'steel'),
    'blade_edge':    ((244, 246, 248), 0.30, 0.0, False, 'steel'),
    'cloth':         ((26, 28, 27),    0.92, 0.0, False, 'cloth'),
    'cloth_dark':    ((14, 16, 18),    0.94, 0.0, False, 'cloth'),
    'cloth_light':   ((44, 46, 45),    0.90, 0.0, False, 'cloth'),
    'scarf_red':     ((156, 36, 30),   0.88, 0.0, False, 'cloth'),
    'skin':          ((222, 184, 146), 0.62, 0.0, False, 'skin'),
    'skin_shadow':   ((202, 164, 128), 0.66, 0.0, False, 'skin'),
    'leather':       ((152, 110, 78),  0.68, 0.0, False, 'leather'),
    'leather_dark':  ((92, 66, 48),    0.74, 0.0, False, 'leather'),
    'leather_light': ((188, 142, 104), 0.64, 0.0, False, 'leather'),
    'hair':          ((84, 68, 56),    0.84, 0.0, False, 'hair'),
    'hair_dark':     ((38, 31, 26),    0.86, 0.0, False, 'hair'),
    'hair_light':    ((150, 128, 106), 0.80, 0.0, False, 'hair'),
    'eye':           ((10, 8, 7),      0.55, 0.0, False, 'skin'),
    'outline':       ((32, 26, 24),    1.0, 0.0, True, None),
    'shadow':        ((0, 0, 0),       1.0, 0.0, True, None),
}

TEX_PARAMS = {
    # kind: (noise_scale, noise_detail, bump_strength, rough_var, color_var, voronoi)
    'steel':   (22.0, 4.0, 0.16, 0.16, 0.16, True),
    'cloth':   (46.0, 5.0, 0.30, 0.08, 0.12, False),
    'leather': (30.0, 5.0, 0.26, 0.10, 0.14, False),
    'skin':    (34.0, 3.0, 0.07, 0.07, 0.07, False),
    'hair':    (52.0, 4.0, 0.24, 0.08, 0.12, False),
}


def srgb_to_linear(c):
    c = c / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def make_materials():
    mats = {}
    for name, (rgb, rough, metal, emit, kind) in MATERIALS.items():
        m = bpy.data.materials.new('mat_' + name)
        m.use_nodes = True
        lin = tuple(srgb_to_linear(c) for c in rgb) + (1.0,)
        m.diffuse_color = lin
        nt = m.node_tree
        nt.nodes.clear()
        out = nt.nodes.new('ShaderNodeOutputMaterial')
        out.location = (520, 0)
        if emit or kind is None:
            em = nt.nodes.new('ShaderNodeEmission')
            em.location = (220, 0)
            em.inputs['Color'].default_value = lin
            em.inputs['Strength'].default_value = 1.0
            nt.links.new(em.outputs['Emission'], out.inputs['Surface'])
            if name == 'outline':
                m.use_backface_culling = True
        else:
            bsdf = nt.nodes.new('ShaderNodeBsdfPrincipled')
            bsdf.location = (200, 0)
            bsdf.inputs['Base Color'].default_value = lin
            bsdf.inputs['Roughness'].default_value = rough
            bsdf.inputs['Metallic'].default_value = metal
            bsdf.inputs['Specular IOR Level'].default_value = 0.22
            nt.links.new(bsdf.outputs['BSDF'], out.inputs['Surface'])
            nscale, ndetail, bstrength, rvar, cvar, use_voro = TEX_PARAMS.get(kind, TEX_PARAMS['skin'])
            tc = nt.nodes.new('ShaderNodeTexCoord')
            tc.location = (-760, 0)
            noise = nt.nodes.new('ShaderNodeTexNoise')
            noise.location = (-560, 180)
            noise.inputs['Scale'].default_value = nscale
            noise.inputs['Detail'].default_value = ndetail
            noise.inputs['Roughness'].default_value = 0.62
            nt.links.new(tc.outputs['Object'], noise.inputs['Vector'])
            height_out = noise.outputs['Fac']
            if use_voro:
                voro = nt.nodes.new('ShaderNodeTexVoronoi')
                voro.location = (-560, -140)
                voro.feature = 'DISTANCE_TO_EDGE'
                voro.inputs['Scale'].default_value = nscale * 0.55
                nt.links.new(tc.outputs['Object'], voro.inputs['Vector'])
                ramp_h = nt.nodes.new('ShaderNodeValToRGB')
                ramp_h.location = (-330, -140)
                ramp_h.color_ramp.elements[0].position = 0.0
                ramp_h.color_ramp.elements[0].color = (0.25, 0.25, 0.25, 1)
                ramp_h.color_ramp.elements[1].position = 0.22
                ramp_h.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1)
                nt.links.new(voro.outputs['Distance'], ramp_h.inputs['Fac'])
                mixh = nt.nodes.new('ShaderNodeMixRGB')
                mixh.location = (-100, 40)
                mixh.blend_type = 'MULTIPLY'
                mixh.inputs['Fac'].default_value = 0.55
                nt.links.new(noise.outputs['Fac'], mixh.inputs['Color1'])
                nt.links.new(ramp_h.outputs['Color'], mixh.inputs['Color2'])
                height_out = mixh.outputs['Color']
            bump = nt.nodes.new('ShaderNodeBump')
            bump.location = (40, -200)
            bump.inputs['Strength'].default_value = bstrength
            bump.inputs['Distance'].default_value = 0.03
            nt.links.new(height_out, bump.inputs['Height'])
            nt.links.new(bump.outputs['Normal'], bsdf.inputs['Normal'])
            # roughness variation from noise
            mr = nt.nodes.new('ShaderNodeMapRange')
            mr.location = (-100, -360)
            mr.inputs['From Min'].default_value = 0.25
            mr.inputs['From Max'].default_value = 0.75
            mr.inputs['To Min'].default_value = max(0.05, rough - rvar)
            mr.inputs['To Max'].default_value = min(1.0, rough + rvar)
            nt.links.new(noise.outputs['Fac'], mr.inputs['Value'])
            nt.links.new(mr.outputs['Result'], bsdf.inputs['Roughness'])
            # subtle base-colour variation (multiply with noise ramp)
            cr = nt.nodes.new('ShaderNodeValToRGB')
            cr.location = (-330, 360)
            cr.color_ramp.elements[0].position = 0.25
            cr.color_ramp.elements[0].color = (1.0 - cvar, 1.0 - cvar, 1.0 - cvar, 1)
            cr.color_ramp.elements[1].position = 0.78
            cr.color_ramp.elements[1].color = (1.0 + cvar * 0.6, 1.0 + cvar * 0.6, 1.0 + cvar * 0.6, 1)
            nt.links.new(noise.outputs['Fac'], cr.inputs['Fac'])
            mixc = nt.nodes.new('ShaderNodeMixRGB')
            mixc.location = (-100, 260)
            mixc.blend_type = 'MULTIPLY'
            mixc.inputs['Fac'].default_value = 0.85
            mixc.inputs['Color1'].default_value = lin
            nt.links.new(cr.outputs['Color'], mixc.inputs['Color2'])
            nt.links.new(mixc.outputs['Color'], bsdf.inputs['Base Color'])
        mats[name] = m
    return mats


# ---------------------------------------------------------------- geometry helpers
def _xform_verts(verts, center=(0, 0, 0), rot=None, scale=(1, 1, 1)):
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


def rot_y_mat(deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return ((c, 0.0, s), (0.0, 1.0, 0.0), (-s, 0.0, c))


def rot_x_mat(deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return ((1.0, 0.0, 0.0), (0.0, c, -s), (0.0, s, c))


def rot_z_mat(deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return ((c, -s, 0.0), (s, c, 0.0), (0.0, 0.0, 1.0))


def mat_mul(a, b):
    return tuple(tuple(sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)) for i in range(3))


def geom_bevel_box(center, size, bevel=0.018, segments=1, rot=None):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co.x *= size[0]; v.co.y *= size[1]; v.co.z *= size[2]
    if rot is not None:
        for v in bm.verts:
            x, y, z = v.co.x, v.co.y, v.co.z
            v.co.x = rot[0][0] * x + rot[0][1] * y + rot[0][2] * z
            v.co.y = rot[1][0] * x + rot[1][1] * y + rot[1][2] * z
            v.co.z = rot[2][0] * x + rot[2][1] * y + rot[2][2] * z
    if bevel > 0:
        bmesh.ops.bevel(bm, geom=list(bm.edges), offset=bevel, segments=segments,
                        profile=0.5, affect='EDGES', clamp_overlap=True)
    bm.verts.ensure_lookup_table()
    verts = [(v.co.x + center[0], v.co.y + center[1], v.co.z + center[2]) for v in bm.verts]
    idx = {v: i for i, v in enumerate(bm.verts)}
    faces = [tuple(idx[v] for v in f.verts) for f in bm.faces]
    bm.free()
    return verts, faces


def geom_bevel_geom(geom, offset=0.008, segments=1):
    """Bevel all edges of a closed polygon mesh (crisp chamfers)."""
    verts, faces = geom
    bm = bmesh.new()
    bvs = [bm.verts.new(v) for v in verts]
    bm.verts.ensure_lookup_table()
    for f in faces:
        try:
            bm.faces.new([bvs[i] for i in f])
        except ValueError:
            pass
    bm.normal_update()
    if offset > 0:
        bmesh.ops.bevel(bm, geom=list(bm.edges), offset=offset, segments=segments,
                        profile=0.5, affect='EDGES', clamp_overlap=True)
    bm.verts.ensure_lookup_table()
    bm.verts.index_update()
    out_v = [tuple(v.co) for v in bm.verts]
    out_f = [tuple(v.index for v in f.verts) for f in bm.faces]
    bm.free()
    return out_v, out_f


def geom_prism_plane(poly, axis, a0, a1, origin=(0, 0, 0), bevel=0.0):
    """Extrude 2D polygon (u,v) along axis. axis 'y': (x,z); 'z': (x,y); 'x': (y,z)."""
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
    geom = (verts, faces)
    if bevel > 0:
        geom = geom_bevel_geom(geom, bevel)
    return geom


def geom_loft(sections, segs=10, rot=None, center=(0, 0, 0), cap=True):
    """Faceted horizontal elliptical loft: sections [(z, rx, ry, cx, cy), ...]."""
    verts, faces = [], []
    for sec in sections:
        if len(sec) == 3:
            z, rx, ry = sec; cx, cy = 0.0, 0.0
        else:
            z, rx, ry, cx, cy = sec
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


def geom_ring_loft(rings, cap=True):
    n = len(rings[0])
    verts = []
    for ring in rings:
        verts.extend(ring)
    faces = []
    for i in range(len(rings) - 1):
        a = i * n
        b = a + n
        for j in range(n):
            j2 = (j + 1) % n
            faces.append((a + j, a + j2, b + j2, b + j))
    if cap:
        faces.append(tuple(range(n - 1, -1, -1)))
        base = (len(rings) - 1) * n
        faces.append(tuple(base + j for j in range(n)))
    return verts, faces


def geom_arc_shell(sections, t0_deg, t1_deg, n_t=8, thickness=0.028):
    """Curved armour plate shell around the Z axis.  t=0 is front (-Y),
    +t toward +X (character's left).  sections: [(z, rx, ry[, cy])]."""
    verts = []
    idx_out, idx_in = [], []
    for sec in sections:
        z, rx, ry = sec[0], sec[1], sec[2]
        cy = sec[3] if len(sec) > 3 else 0.0
        oi, ii = [], []
        for k in range(n_t):
            t = math.radians(t0_deg + (t1_deg - t0_deg) * k / (n_t - 1))
            oi.append(len(verts))
            verts.append((rx * math.sin(t), cy - ry * math.cos(t), z))
            ii.append(len(verts))
            verts.append((max(0.004, rx - thickness) * math.sin(t),
                          cy - max(0.004, ry - thickness) * math.cos(t), z))
        idx_out.append(oi)
        idx_in.append(ii)
    faces = []
    ns = len(sections)
    for i in range(ns - 1):
        for k in range(n_t - 1):
            faces.append((idx_out[i][k], idx_out[i][k + 1], idx_out[i + 1][k + 1], idx_out[i + 1][k]))
            faces.append((idx_in[i][k], idx_in[i + 1][k], idx_in[i + 1][k + 1], idx_in[i][k + 1]))
        faces.append((idx_out[i][0], idx_in[i][0], idx_in[i + 1][0], idx_out[i + 1][0]))
        faces.append((idx_out[i][-1], idx_out[i + 1][-1], idx_in[i + 1][-1], idx_in[i][-1]))
    for i in (0, ns - 1):
        for k in range(n_t - 1):
            faces.append((idx_out[i][k], idx_in[i][k], idx_in[i][k + 1], idx_out[i][k + 1]))
    return verts, faces


def geom_hair_cap(center, radii, bottom_z_of_theta_deg, n_theta=17, n_phi=5, back_sweep=0.055):
    """Faceted swept-back hair helmet: ellipsoid cap whose lower edge rises at
    the forehead hairline, dips behind the ears/nape and sweeps back at the
    rear.  t=0 is front (-Y), +90 character's left (+X), 180 back (+Y)."""
    cx, cy, cz = center
    Rx, Ry, Rz = radii
    verts, rings = [], []
    for i in range(n_theta):
        th_deg = -180.0 + 360.0 * i / (n_theta - 1)
        th = math.radians(th_deg)
        bz = bottom_z_of_theta_deg(abs(th_deg))
        phi0 = math.asin(max(-0.97, min(0.97, (bz - cz) / Rz)))
        ring = []
        for k in range(n_phi):
            phi = phi0 + (math.pi / 2.0 - phi0) * k / n_phi
            # superellipse horizontal profile (p<1) keeps the crown broad/flat
            cr = max(0.0, math.cos(phi)) ** 0.72
            x = Rx * cr * math.sin(th)
            y = cy - Ry * cr * math.cos(th)
            z = cz + Rz * math.sin(phi)
            back = 0.5 * (1.0 - math.cos(th))
            sw = back_sweep * back * (0.25 + 0.75 * max(0.0, math.sin(phi)))
            y += sw
            z += 0.015 * back * max(0.0, math.sin(phi))
            ring.append(len(verts))
            verts.append((cx + x, y, z))
        rings.append(ring)
    pole = len(verts)
    verts.append((cx, cy + back_sweep * 0.30, cz + Rz + 0.012))
    faces = []
    for i in range(n_theta - 1):
        for k in range(n_phi - 1):
            faces.append((rings[i][k], rings[i + 1][k], rings[i + 1][k + 1], rings[i][k + 1]))
        faces.append((rings[i][n_phi - 1], rings[i + 1][n_phi - 1], pole))
    faces.append(tuple(rings[i][0] for i in range(n_theta - 1, -1, -1)))
    return verts, faces


def geom_tube(sections, segs=8, rot=None, center=(0, 0, 0)):
    """Faceted tapered tube along a polyline. sections: [(point(x,y,z), r), ...]."""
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


def geom_slab(front_pts, offset_vec):
    n = len(front_pts)
    verts = [tuple(p) for p in front_pts] + [
        (p[0] + offset_vec[0], p[1] + offset_vec[1], p[2] + offset_vec[2]) for p in front_pts]
    faces = [tuple(range(n)), tuple(range(2 * n - 1, n - 1, -1))]
    for i in range(n):
        j = (i + 1) % n
        faces.append((i, j, n + j, n + i))
    return verts, faces


def geom_boolean(a_geom, b_geom, op='DIFFERENCE'):
    """Boolean via temporary objects + EXACT modifier; returns (verts, faces)."""
    def mk(name, geom):
        me = bpy.data.meshes.new(name)
        me.from_pydata(geom[0], [], geom[1])
        me.update()
        ob = bpy.data.objects.new(name, me)
        bpy.context.collection.objects.link(ob)
        return ob
    oa = mk('_bool_a', a_geom)
    ob = mk('_bool_b', b_geom)
    try:
        mod = oa.modifiers.new('bool', 'BOOLEAN')
        mod.operation = op
        mod.solver = 'EXACT'
        mod.object = ob
        bpy.context.view_layer.update()
        deps = bpy.context.evaluated_depsgraph_get()
        ev = oa.evaluated_get(deps)
        me = ev.to_mesh()
        verts = [tuple(v.co) for v in me.vertices]
        faces = [tuple(p.vertices) for p in me.polygons]
        ev.to_mesh_clear()
    finally:
        for o in (oa, ob):
            try:
                bpy.data.objects.remove(o, do_unlink=True)
            except Exception:
                pass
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

    def add(self, geom, matname, smooth=False):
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
        bm = bmesh.new()
        bm.from_mesh(mesh)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(mesh)
        bm.free()
        mesh.update()
        obj = bpy.data.objects.new(self.name, mesh)
        bpy.context.collection.objects.link(obj)
        outline_obj = None
        if outline_thick > 0:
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
        return obj, outline_obj


# ---------------------------------------------------------------- model
# Proportions from source pixel data (pipeline/sprite_blender_3d_v3_measure.py):
# body height 40.55 src px; head (hair+skin+beard) ~0.30-0.36 of body height
# (measured band 0.39), shoulders 0.62 of body height wide, waist ~0.35,
# hips/fauld ~0.42, visible legs below skirt ~0.26.  World: height 1.80,
# soles z=0, facing -Y, character's right = -X.
MODEL_H = 1.80
# v4: CHMB1 human-male source silhouette is much slimmer than CDMB1 (front
# body width/height ~0.41, shoulders ~0.40, profile ~0.24-0.42); scale the
# whole body horizontally (X depth Y) while keeping Z/height, and shrink the
# axe to the CHMB1 weapon bbox (~18-25 src px on a ~60 px body).
MODEL_SX = 0.57
MODEL_SY = 0.52
AXE_SCALE = 0.68
PALM_R = Vector((-0.355 * MODEL_SX, -0.020 * MODEL_SY, 0.750))

BONES = [
    ('root',        (0, 0, 0.00),         (0, 0, 0.18),          None),
    ('hips',        (0, 0, 0.86),         (0, 0, 1.00),          'root'),
    ('spine',       (0, 0, 1.00),         (0, 0, 1.20),          'hips'),
    ('chest',       (0, 0, 1.20),         (0, 0, 1.40),          'spine'),
    ('neck',        (0, 0, 1.40),         (0, 0, 1.47),          'chest'),
    ('head',        (0, 0, 1.47),         (0, 0, 1.82),          'neck'),
    ('shoulder.R',  (-0.08, 0, 1.37),     (-0.28, 0, 1.37),      'chest'),
    ('upper_arm.R', (-0.315, 0, 1.34),    (-0.355, 0, 1.08),     'shoulder.R'),
    ('forearm.R',   (-0.355, 0, 1.08),    (-0.355, 0, 0.84),     'upper_arm.R'),
    ('hand.R',      (-0.355, 0, 0.84),    (-0.355, 0, 0.66),     'forearm.R'),
    ('shoulder.L',  (0.08, 0, 1.37),      (0.28, 0, 1.37),       'chest'),
    ('upper_arm.L', (0.315, 0, 1.34),     (0.355, 0, 1.08),      'shoulder.L'),
    ('forearm.L',   (0.355, 0, 1.08),     (0.355, 0, 0.84),      'upper_arm.L'),
    ('hand.L',      (0.355, 0, 0.84),     (0.355, 0, 0.66),      'forearm.L'),
    ('thigh.R',     (-0.148, 0, 0.88),    (-0.150, 0, 0.50),     'hips'),
    ('shin.R',      (-0.150, 0, 0.50),    (-0.150, 0, 0.13),     'thigh.R'),
    ('foot.R',      (-0.150, 0, 0.13),    (-0.150, -0.22, 0.04), 'shin.R'),
    ('thigh.L',     (0.148, 0, 0.88),     (0.150, 0, 0.50),      'hips'),
    ('shin.L',      (0.150, 0, 0.50),     (0.150, 0, 0.13),      'thigh.L'),
    ('foot.L',      (0.150, 0, 0.13),     (0.150, -0.22, 0.04),  'shin.L'),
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
        eb.head = Vector((head[0] * MODEL_SX, head[1] * MODEL_SY, head[2]))
        eb.tail = Vector((tail[0] * MODEL_SX, tail[1] * MODEL_SY, tail[2]))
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


def _add_skirt_panel(p, angle_deg, rx_top, ry_top, z_top, z_bot, tip_drop,
                     hw_top, hw_bot, flare, thickness, fold, mat, bevel=0.005):
    a = math.radians(angle_deg)
    ox, oy = math.sin(a), -math.cos(a)
    tx, ty = -oy, ox
    top_c = (rx_top * ox, ry_top * oy, z_top)
    bot_c = ((rx_top + flare) * ox, (ry_top + flare) * oy, z_bot)
    tip = ((rx_top + flare) * ox, (ry_top + flare) * oy, z_bot - tip_drop)
    inside = (-thickness * ox, -thickness * oy, 0.0)
    for s in (-1.0, 1.0):
        p0 = (top_c[0], top_c[1] - fold * 0.0, top_c[2])  # centre top
        p0 = (top_c[0] + fold * ox, top_c[1] + fold * oy, z_top)
        p1 = (top_c[0] + tx * s * hw_top, top_c[1] + ty * s * hw_top, z_top)
        p2 = (bot_c[0] + tx * s * hw_bot, bot_c[1] + ty * s * hw_bot, z_bot)
        p3 = (tip[0] + fold * ox * 0.5, tip[1] + fold * oy * 0.5, tip[2])
        geom = geom_slab([p0, p1, p2, p3], inside)
        if bevel > 0:
            geom = geom_bevel_geom(geom, bevel)
        p.add(geom, mat)


def build_body_parts(mats, outline_thick):
    built = {}
    parts = []

    # ===================================================== HIPS: belt, fauld, tabard panels, pouch
    p = Part('hips', 'hips')
    # cloth under-skirt core (dark, fills gaps between ragged panels)
    p.add(geom_loft([(0.50, 0.235, 0.175), (0.66, 0.225, 0.168), (0.84, 0.205, 0.155),
                     (0.96, 0.195, 0.150)], segs=10), 'cloth_dark')
    # ragged folded cloth skirt panels (8 pointed panels, alternating cloth/cloth_dark)
    panels = [
        # angle, z_bot, tip, hw_top, hw_bot, flare, mat
        (0.0,   0.49, 0.12, 0.105, 0.145, 0.112, 'cloth'),
        (38.0,  0.55, 0.09, 0.095, 0.128, 0.100, 'cloth'),
        (-38.0, 0.55, 0.09, 0.095, 0.128, 0.100, 'cloth'),
        (80.0,  0.56, 0.07, 0.085, 0.118, 0.090, 'cloth_dark'),
        (-80.0, 0.56, 0.07, 0.085, 0.118, 0.090, 'cloth_dark'),
        (125.0, 0.53, 0.09, 0.092, 0.125, 0.092, 'cloth'),
        (-125.0, 0.53, 0.09, 0.092, 0.125, 0.092, 'cloth'),
        (180.0, 0.50, 0.10, 0.095, 0.130, 0.095, 'cloth_dark'),
    ]
    for ang, zb, tip, hwt, hwb, flare, matname in panels:
        _add_skirt_panel(p, ang, 0.205, 0.158, 0.955, zb, tip, hwt, hwb, flare, 0.022, 0.024, matname)
    # front tabard leather trim + small crest diamond
    p.add(geom_bevel_box((0.0, -0.247, 0.60), (0.155, 0.030, 0.034), bevel=0.008), 'leather_dark')
    p.add(geom_bevel_box((0.0, -0.262, 0.655), (0.052, 0.022, 0.052), bevel=0.010, rot=rot_y_mat(45)), 'leather_light')
    # belt band (faceted)
    p.add(geom_loft([(0.945, 0.222, 0.170), (0.985, 0.228, 0.174), (1.025, 0.220, 0.166)], segs=12), 'leather_dark')
    # steel belt buckle (two-layer)
    p.add(geom_bevel_box((0.0, -0.185, 0.985), (0.105, 0.038, 0.088), bevel=0.012), 'steel_light')
    p.add(geom_bevel_box((0.0, -0.206, 0.985), (0.056, 0.024, 0.050), bevel=0.008), 'steel_dark')
    for sx in (-1, 1):
        p.add(geom_bevel_box((sx * 0.088, -0.180, 0.985), (0.030, 0.030, 0.040), bevel=0.006), 'steel')
    # fauld lames: overlapping steel plates around the hips, front + back
    fauld_specs = [
        (0.985, 0.84, 0.228, 0.250, 0.174, 0.194, 'leather_dark'),
        (0.900, 0.755, 0.250, 0.278, 0.194, 0.216, 'leather'),
    ]
    for (zt, zb, rxt, rxb, ryt, ryb, matname) in fauld_specs:
        p.add(geom_arc_shell([(zt, rxt, ryt), ((zt + zb) / 2, (rxt + rxb) / 2, (ryt + ryb) / 2),
                              (zb, rxb, ryb)], -102, 102, n_t=11, thickness=0.030), matname)
        p.add(geom_arc_shell([(zt + 0.012, rxt + 0.008, ryt + 0.008), (zt - 0.006, rxt + 0.008, ryt + 0.008)],
                             -100, 100, n_t=11, thickness=0.020), 'leather_light')
    # front tasset plates (layered pointed steel plates over the skirt sides)
    for sx in (-1, 1):
        poly = [(sx * 0.040, 0.900), (sx * 0.180, 0.900), (sx * 0.212, 0.810),
                (sx * 0.158, 0.752), (sx * 0.055, 0.790)]
        p.add(geom_prism_plane(poly, 'y', -0.228, -0.194, bevel=0.012), 'leather_dark')
        poly2 = [(sx * 0.080, 0.862), (sx * 0.165, 0.862), (sx * 0.182, 0.812),
                 (sx * 0.150, 0.782), (sx * 0.094, 0.804)]
        p.add(geom_prism_plane(poly2, 'y', -0.242, -0.222, bevel=0.007), 'leather')
    # side tassets (leather plates)
    for sx in (-1, 1):
        p.add(geom_bevel_box((sx * 0.255, 0.0, 0.83), (0.050, 0.175, 0.24), bevel=0.018), 'leather')
        p.add(geom_bevel_box((sx * 0.278, 0.0, 0.86), (0.024, 0.135, 0.13), bevel=0.010), 'leather_dark')
    # small pouch on right hip (character's right = -X, front-side)
    p.add(geom_bevel_box((-0.205, -0.105, 0.895), (0.105, 0.070, 0.115), bevel=0.018, rot=rot_z_mat(-35)), 'leather_dark')
    p.add(geom_bevel_box((-0.222, -0.125, 0.930), (0.100, 0.075, 0.048), bevel=0.012, rot=rot_z_mat(-35)), 'leather')
    p.add(geom_bevel_box((-0.240, -0.152, 0.902), (0.024, 0.020, 0.024), bevel=0.005, rot=rot_z_mat(-35)), 'steel_light')
    parts.append(p)

    # ===================================================== SPINE: abdominal plackart lames + strap lower
    p = Part('spine', 'spine')
    # leather/cloth torso core
    p.add(geom_loft([(0.98, 0.188, 0.142), (1.10, 0.200, 0.150), (1.24, 0.212, 0.154)], segs=10), 'cloth_dark')
    # three overlapping abdominal lames (front arc) with bright lower rims
    lames = [(1.245, 1.165, 0.228, 0.242, 0.160, 0.176),
             (1.165, 1.085, 0.218, 0.232, 0.156, 0.170),
             (1.085, 1.000, 0.208, 0.222, 0.150, 0.162)]
    for (zt, zb, rxt, rxb, ryt, ryb, ) in lames:
        matname = 'cloth_dark'
        p.add(geom_arc_shell([(zt, rxt, ryt), (zb, rxb, ryb)], -84, 84, n_t=10, thickness=0.028), matname)
        p.add(geom_arc_shell([(zb + 0.020, rxb + 0.006, ryb + 0.006), (zb, rxb + 0.006, ryb + 0.006)],
                             -82, 82, n_t=10, thickness=0.018), 'leather')
    # leather back panel
    p.add(geom_arc_shell([(1.245, 0.220, 0.155), (1.00, 0.205, 0.148)], 100, 260, n_t=9, thickness=0.025), 'leather_dark')
    # diagonal chest strap lower segment: from chest seam (x=+0.01,z=1.20) to right waist (x=-0.205,z=1.025)
    strap_pts = [(0.012, -0.172, 1.205), (-0.065, -0.176, 1.155), (-0.140, -0.176, 1.095), (-0.200, -0.168, 1.035)]
    for i in range(len(strap_pts) - 1):
        a0 = Vector(strap_pts[i]); a1 = Vector(strap_pts[i + 1])
        mid = (a0 + a1) * 0.5
        d = a1 - a0
        length = d.length
        phi = math.degrees(math.atan2(-d.z, d.x))
        p.add(geom_bevel_box((mid.x, mid.y, mid.z), (length + 0.025, 0.024, 0.060), bevel=0.008, rot=rot_y_mat(phi)), 'leather')
    parts.append(p)

    # ===================================================== CHEST: cuirass, breastplate halves, collar, strap
    p = Part('chest', 'chest')
    # v4: dark cloth tunic torso like the CHMB1 source human-male art
    # (cuirass core, breastplate halves, keel, plastron band = dark cloth;
    # leather straps/trim carry the warm brown; steel stays on pauldrons/
    # bracers/gorget/boots as the bright armour accents)
    p.add(geom_loft([(1.18, 0.212, 0.152), (1.28, 0.236, 0.166), (1.38, 0.242, 0.168),
                     (1.45, 0.215, 0.148), (1.49, 0.175, 0.124)], segs=10), 'cloth_dark')
    bp_sections = [(1.20, 0.226, 0.168), (1.28, 0.250, 0.184), (1.35, 0.254, 0.188),
                   (1.42, 0.236, 0.174), (1.47, 0.200, 0.148)]
    for (t0, t1) in ((-84, -5), (5, 84)):
        p.add(geom_arc_shell(bp_sections, t0, t1, n_t=7, thickness=0.040), 'cloth_dark')
    keel = [(1.19, 0.236, 0.176), (1.28, 0.260, 0.192), (1.35, 0.264, 0.196),
            (1.42, 0.246, 0.182), (1.465, 0.208, 0.155)]
    p.add(geom_arc_shell(keel, -5, 5, n_t=3, thickness=0.022), 'cloth')
    p.add(geom_arc_shell([(1.435, 0.225, 0.165), (1.49, 0.182, 0.132)], -76, 76, n_t=9, thickness=0.026), 'cloth_dark')
    for sx in (-1, 1):
        p.add(geom_bevel_box((sx * 0.105, -0.188, 1.315), (0.105, 0.022, 0.026), bevel=0.006, rot=rot_y_mat(sx * 28)), 'leather')
        p.add(geom_bevel_box((sx * 0.170, -0.152, 1.385), (0.030, 0.022, 0.030), bevel=0.006), 'leather')
    # emblem diamond at centre chest
    p.add(geom_bevel_box((0.0, -0.205, 1.335), (0.060, 0.026, 0.060), bevel=0.010, rot=rot_y_mat(45)), 'steel_light')
    # gorget / neck guard ring (faceted, flared)
    p.add(geom_loft([(1.435, 0.185, 0.155), (1.475, 0.165, 0.138), (1.515, 0.150, 0.124)], segs=12), 'steel')
    p.add(geom_loft([(1.505, 0.156, 0.130), (1.528, 0.148, 0.122)], segs=12), 'steel_light')
    # standing back neck guard (high collar at the back)
    p.add(geom_arc_shell([(1.47, 0.170, 0.142), (1.545, 0.205, 0.170), (1.575, 0.218, 0.182)],
                         112, 248, n_t=9, thickness=0.026), 'cloth_dark')
    p.add(geom_arc_shell([(1.575, 0.222, 0.186), (1.560, 0.224, 0.188)], 110, 250, n_t=9, thickness=0.016), 'steel_light')
    # back plate shell with spine ridge
    p.add(geom_arc_shell([(1.18, 0.222, 0.160), (1.30, 0.244, 0.172), (1.42, 0.236, 0.164), (1.47, 0.200, 0.140)],
                         104, 256, n_t=9, thickness=0.030), 'cloth_dark')
    p.add(geom_arc_shell([(1.19, 0.232, 0.168), (1.42, 0.246, 0.174)], 174, 186, n_t=3, thickness=0.020), 'leather')
    # diagonal chest strap upper segment: left shoulder (+X, z 1.44) -> centre chest (x 0.01, z 1.21)
    strap_pts = [(0.175, -0.150, 1.445), (0.115, -0.192, 1.375), (0.058, -0.196, 1.290), (0.012, -0.176, 1.210)]
    for i in range(len(strap_pts) - 1):
        a0 = Vector(strap_pts[i]); a1 = Vector(strap_pts[i + 1])
        mid = (a0 + a1) * 0.5
        d = a1 - a0
        phi = math.degrees(math.atan2(-d.z, d.x))
        p.add(geom_bevel_box((mid.x, mid.y, mid.z), (d.length + 0.028, 0.026, 0.062), bevel=0.008, rot=rot_y_mat(phi)), 'leather')
    # shoulder strap over the top (left)
    p.add(geom_bevel_box((0.185, -0.005, 1.462), (0.075, 0.24, 0.028), bevel=0.010, rot=rot_y_mat(-18)), 'leather')
    # strap buckle
    p.add(geom_bevel_box((0.112, -0.212, 1.335), (0.055, 0.026, 0.062), bevel=0.008, rot=rot_y_mat(-42)), 'steel_light')
    # red scarf: hanging tail on his left side of the chest (+X) with pointed end
    p.add(geom_bevel_box((0.158, -0.176, 1.388), (0.072, 0.046, 0.080), bevel=0.012, rot=rot_y_mat(-18)), 'scarf_red')
    p.add(geom_prism_plane([(0.130, 1.364), (0.196, 1.348), (0.176, 1.272), (0.150, 1.238)], 'y', -0.208, -0.176, bevel=0.007), 'scarf_red')
    parts.append(p)

    # ===================================================== NECK + SCARF WRAP
    p = Part('neck', 'neck')
    p.add(geom_tube([((0, 0.01, 1.38), 0.092), ((0, 0.005, 1.48), 0.088)], segs=8), 'skin_shadow')
    # red scarf wrapped around the neck (faceted thick ring)
    p.add(geom_loft([(1.405, 0.142, 0.128), (1.445, 0.152, 0.138), (1.485, 0.140, 0.126)], segs=10), 'scarf_red')
    p.add(geom_bevel_box((0.0, -0.155, 1.455), (0.095, 0.048, 0.055), bevel=0.012, rot=rot_y_mat(12)), 'scarf_red')
    parts.append(p)

    # ===================================================== HEAD: faceted skull, face planes, hair, beard
    p = Part('head', 'head')
    # faceted skull/face loft: rings of 12 points, jaw/cheek/brow planes explicit
    head_levels = [
        # z, half width, front y, back y
        (1.305, 0.070, -0.170, 0.020),
        (1.350, 0.140, -0.192, 0.085),
        (1.430, 0.170, -0.198, 0.140),
        (1.510, 0.192, -0.196, 0.180),
        (1.590, 0.204, -0.188, 0.200),
        (1.665, 0.192, -0.165, 0.204),
        (1.725, 0.150, -0.105, 0.165),
        (1.760, 0.068, -0.030, 0.085),
    ]
    unit_ring = [(0.00, 0.00), (0.55, 0.04), (0.88, 0.16), (1.00, 0.40), (0.82, 0.66),
                 (0.44, 0.88), (0.00, 1.00), (-0.44, 0.88), (-0.82, 0.66), (-1.00, 0.40),
                 (-0.88, 0.16), (-0.55, 0.04)]
    rings = []
    for (z, w, yf, yb) in head_levels:
        ring = []
        for (u, v) in unit_ring:
            ring.append((u * w, yf + (yb - yf) * v, z))
        rings.append(ring)
    p.add(geom_ring_loft(rings, cap=True), 'skin')
    # v4 readable face patch: slightly proud flat tan face plate across the
    # front of the skull (forehead down to the nose line) so the face survives
    # the x4 downscale as a tan block with dark eyes/brows, like the source.
    p.add(geom_bevel_box((0.0, -0.196, 1.560), (0.285, 0.036, 0.230), bevel=0.020), 'skin')
    # brow ridge (skin shadow, overhanging)
    p.add(geom_bevel_box((0.0, -0.208, 1.628), (0.265, 0.052, 0.040), bevel=0.012), 'skin_shadow')
    # large dark eye sockets under the brow (read at 1x/1.5x)
    for sx in (-1, 1):
        p.add(geom_bevel_box((sx * 0.080, -0.218, 1.572), (0.094, 0.030, 0.052), bevel=0.008), 'eye')
        # angled dark eyebrow strip
        p.add(geom_bevel_box((sx * 0.082, -0.228, 1.618), (0.108, 0.026, 0.026), bevel=0.005, rot=rot_y_mat(sx * 10)), 'hair_dark')
    # cheekbones (skin shadow wedges at the outer edge of the face patch)
    for sx in (-1, 1):
        p.add(geom_bevel_box((sx * 0.132, -0.188, 1.510), (0.052, 0.032, 0.042), bevel=0.010, rot=rot_y_mat(sx * 18)), 'skin_shadow')
    # nose: faceted wedge prism (profile in YZ, extruded across X)
    nose_poly = [(-0.190, 1.628), (-0.220, 1.575), (-0.278, 1.520), (-0.248, 1.494), (-0.194, 1.500)]
    p.add(geom_prism_plane(nose_poly, 'x', -0.034, 0.034, bevel=0.007), 'skin')
    # ears (angular plates, slightly out)
    for sx in (-1, 1):
        p.add(geom_bevel_box((sx * 0.205, 0.020, 1.545), (0.030, 0.070, 0.105), bevel=0.010, rot=rot_z_mat(sx * -12)), 'skin_shadow')
        p.add(geom_bevel_box((sx * 0.214, 0.020, 1.535), (0.018, 0.040, 0.060), bevel=0.006), 'skin')
    # ---- swept-back dark hair mass: faceted helmet cap (hairline high at the
    # forehead, dipping behind the ears and nape, swept back at the rear)
    hairline_ctl = [(0.0, 1.705), (28.0, 1.695), (55.0, 1.648), (82.0, 1.590),
                    (108.0, 1.525), (142.0, 1.455), (180.0, 1.435)]

    def hair_bottom(th_deg):
        th_deg = abs(((th_deg + 180.0) % 360.0) - 180.0)
        for i in range(len(hairline_ctl) - 1):
            a0, z0 = hairline_ctl[i]
            a1, z1 = hairline_ctl[i + 1]
            if th_deg <= a1:
                f = (th_deg - a0) / max(a1 - a0, 1e-6)
                return z0 + (z1 - z0) * f
        return hairline_ctl[-1][1]

    p.add(geom_hair_cap((0.0, 0.020, 1.610), (0.224, 0.236, 0.158), hair_bottom,
                        n_theta=19, n_phi=4, back_sweep=0.062), 'hair')
    # raised swept-back top crest (low broad ridge running front-to-back, not a peak)
    crest_profile = [
        (-0.150, 1.712), (-0.100, 1.744), (-0.015, 1.772), (0.080, 1.788), (0.180, 1.784),
        (0.262, 1.738), (0.246, 1.680), (0.170, 1.724), (0.070, 1.734), (-0.045, 1.716),
    ]
    p.add(geom_prism_plane(crest_profile, 'x', -0.085, 0.085, bevel=0.012), 'hair')
    p.add(geom_prism_plane([(-0.110, 1.730), (-0.058, 1.758), (0.020, 1.774), (0.105, 1.776),
                            (0.165, 1.754), (0.100, 1.756), (0.012, 1.752), (-0.070, 1.736)],
                           'x', -0.130, -0.078, bevel=0.006), 'hair_light')
    p.add(geom_prism_plane([(0.020, 1.760), (0.100, 1.768), (0.178, 1.760), (0.236, 1.730),
                            (0.184, 1.734), (0.108, 1.744), (0.030, 1.742)],
                           'x', 0.078, 0.126, bevel=0.006), 'hair_light')
    # side hair wedges at the temples + sideburns in front of the ears
    for sx in (-1, 1):
        p.add(geom_bevel_box((sx * 0.194, 0.040, 1.622), (0.036, 0.150, 0.116), bevel=0.012, rot=rot_z_mat(sx * -4)), 'hair')
        p.add(geom_bevel_box((sx * 0.194, -0.020, 1.552), (0.026, 0.055, 0.092), bevel=0.008, rot=rot_z_mat(sx * -6)), 'hair')
    # angular swept spikes at the back of the hair
    for (sx, zc, ln) in ((-0.095, 1.595, 0.080), (0.0, 1.560, 0.095), (0.095, 1.595, 0.080)):
        p.add(geom_prism_plane([(0.170, zc + 0.050), (0.170 + ln, zc + 0.012), (0.170 + ln * 0.72, zc - 0.070),
                                (0.180, zc - 0.025)], 'x', sx - 0.032, sx + 0.032, bevel=0.007), 'hair_light')
    # ---- v4 smaller dark beard: jaw/chin arc shell only (leaves the tan face
    # patch and cheeks visible like the source), plus moustache and chin tuft
    beard_sections = [(1.455, 0.178, 0.192), (1.410, 0.188, 0.202), (1.355, 0.164, 0.194),
                      (1.300, 0.110, 0.166), (1.250, 0.052, 0.122)]
    p.add(geom_arc_shell(beard_sections, -76, 76, n_t=9, thickness=0.044), 'hair_dark')
    for (ang, w) in ((-42, 0.018), (0, 0.020), (42, 0.018)):
        a = math.radians(ang)
        bx = 0.186 * math.sin(a)
        by = -0.204 * math.cos(a)
        p.add(geom_bevel_box((bx, by, 1.360), (w, 0.026, 0.120), bevel=0.006, rot=rot_z_mat(ang)), 'hair')
    # moustache (two angled bars under the nose)
    for sx in (-1, 1):
        p.add(geom_bevel_box((sx * 0.054, -0.232, 1.478), (0.092, 0.030, 0.028), bevel=0.008, rot=rot_y_mat(sx * -16)), 'hair')
    # chin beard point tuft
    p.add(geom_prism_plane([(-0.060, 1.305), (0.060, 1.305), (0.032, 1.236), (-0.032, 1.236)], 'y', -0.230, -0.150, bevel=0.010), 'hair_dark')
    parts.append(p)

    # ===================================================== SHOULDERS: layered pauldrons (2-3 plates + rims)
    for side, sx in (('R', -1.0), ('L', 1.0)):
        p = Part(f'shoulder.{side}', f'shoulder.{side}')
        scale_w = 1.0 if side == 'R' else 1.02
        # Plate A: upper shoulder cap (sloping, faceted)
        top_poly = [(sx * 0.230, 1.470), (sx * 0.308, 1.490), (sx * 0.384, 1.454),
                    (sx * 0.425, 1.398), (sx * 0.394, 1.350), (sx * 0.304, 1.362),
                    (sx * 0.254, 1.398)]
        p.add(geom_prism_plane(top_poly, 'y', -0.112, 0.112, bevel=0.014), 'steel')
        # low ridge along the top of plate A
        p.add(geom_bevel_box((sx * 0.318, 0.0, 1.494), (0.110, 0.190, 0.026), bevel=0.007, rot=rot_y_mat(sx * -10)), 'steel_dark')
        # Plate B: outer flare plate overlapping under A (separate angle)
        flare_poly = [(sx * 0.352, 1.430), (sx * 0.412, 1.444), (sx * 0.488 * scale_w, 1.392),
                      (sx * 0.518 * scale_w, 1.325), (sx * 0.484 * scale_w, 1.282),
                      (sx * 0.408 * scale_w, 1.296), (sx * 0.362, 1.344)]
        p.add(geom_prism_plane(flare_poly, 'y', -0.122, 0.122, bevel=0.013), 'steel_dark')
        # Plate C: lower rim lame with pointed outer edge
        low_poly = [(sx * 0.384, 1.304), (sx * 0.482 * scale_w, 1.310), (sx * 0.538 * scale_w, 1.256),
                    (sx * 0.520 * scale_w, 1.196), (sx * 0.444 * scale_w, 1.204), (sx * 0.386, 1.242)]
        p.add(geom_prism_plane(low_poly, 'y', -0.114, 0.114, bevel=0.011), 'steel')
        # rim trim along the lower edge
        p.add(geom_bevel_box((sx * 0.494 * scale_w, 0.0, 1.228), (0.094, 0.234, 0.022), bevel=0.007, rot=rot_y_mat(sx * 18)), 'steel_light')
        # front & back wrap plates (dark under-layer breaks the flat slab silhouette)
        for yy in (-0.126, 0.126):
            p.add(geom_bevel_box((sx * 0.400 * scale_w, yy, 1.350), (0.142, 0.030, 0.122), bevel=0.011,
                                 rot=rot_y_mat(sx * -12)), 'steel_dark')
        # rivets
        for yy in (-0.134, 0.134):
            p.add(geom_bevel_box((sx * 0.438 * scale_w, yy, 1.402), (0.022, 0.018, 0.022), bevel=0.005), 'steel')
        parts.append(p)

    # ===================================================== ARMS: faceted upper arm, elbow cop, vambrace, gauntlet
    for side, sx in (('R', -1.0), ('L', 1.0)):
        p = Part(f'upper_arm.{side}', f'upper_arm.{side}')
        # faceted upper arm (bare skin, source sprite)
        p.add(geom_tube([((sx * 0.318, 0.0, 1.345), 0.080), ((sx * 0.335, 0.0, 1.240), 0.078),
                         ((sx * 0.350, 0.0, 1.120), 0.068), ((sx * 0.355, 0.0, 1.075), 0.064)], segs=8), 'skin')
        # v4: tiny arming cap only under the pauldron so the bare tan upper arm
        # reads like the source human-male fighter (source skin share ~14%)
        p.add(geom_tube([((sx * 0.315, 0.0, 1.372), 0.089), ((sx * 0.322, 0.0, 1.318), 0.087)], segs=8), 'cloth_dark')
        # leather arm strap
        p.add(geom_tube([((sx * 0.342, 0.0, 1.195), 0.082), ((sx * 0.346, 0.0, 1.168), 0.082)], segs=8), 'leather_dark')
        # elbow cop (angular steel cap on the elbow)
        p.add(geom_bevel_box((sx * 0.360, 0.020, 1.075), (0.110, 0.125, 0.115), bevel=0.022, rot=rot_z_mat(sx * -8)), 'steel_dark')
        p.add(geom_bevel_box((sx * 0.365, 0.005, 1.078), (0.055, 0.135, 0.075), bevel=0.012), 'steel_light')
        parts.append(p)

        p = Part(f'forearm.{side}', f'forearm.{side}')
        # faceted forearm core
        p.add(geom_tube([((sx * 0.355, 0.0, 1.085), 0.066), ((sx * 0.357, -0.004, 0.980), 0.064),
                         ((sx * 0.355, -0.006, 0.865), 0.055)], segs=8), 'leather_dark')
        # flared vambrace shell (steel, flares toward the elbow, tapering to wrist)
        p.add(geom_tube([((sx * 0.355, -0.002, 1.045), 0.102), ((sx * 0.356, -0.004, 1.010), 0.094),
                         ((sx * 0.356, -0.006, 0.925), 0.084), ((sx * 0.355, -0.008, 0.862), 0.073)], segs=8), 'steel_dark')
        # bright flared cuff at the elbow end
        p.add(geom_tube([((sx * 0.355, -0.002, 1.062), 0.108), ((sx * 0.355, -0.002, 1.030), 0.105)], segs=8), 'steel_light')
        # wrist band
        p.add(geom_tube([((sx * 0.355, -0.008, 0.870), 0.080), ((sx * 0.355, -0.008, 0.842), 0.078)], segs=8), 'steel')
        # raised forearm ridge / bracer plate
        p.add(geom_bevel_box((sx * 0.356, -0.086, 0.960), (0.062, 0.036, 0.150), bevel=0.010), 'steel')
        p.add(geom_bevel_box((sx * 0.356, -0.100, 1.005), (0.045, 0.024, 0.045), bevel=0.007), 'steel_light')
        parts.append(p)

        p = Part(f'hand.{side}', f'hand.{side}')
        # wrist cuff
        p.add(geom_bevel_box((sx * 0.355, -0.012, 0.826), (0.120, 0.125, 0.050), bevel=0.014), 'leather_dark')
        # blocky gauntlet palm (skin, bare-fingered fighter look with leather back plate)
        p.add(geom_bevel_box((sx * 0.355, -0.018, 0.762), (0.125, 0.110, 0.125), bevel=0.022), 'skin')
        # leather back-of-hand plate
        p.add(geom_bevel_box((sx * 0.355, 0.045, 0.770), (0.105, 0.045, 0.095), bevel=0.012), 'leather')
        # four separate blocky finger blocks (curled grip)
        for fi in range(4):
            fx = sx * 0.355 + (fi - 1.5) * 0.029
            p.add(geom_bevel_box((fx, -0.068, 0.702), (0.026, 0.070, 0.086), bevel=0.008), 'skin_shadow')
            p.add(geom_bevel_box((fx, -0.090, 0.672), (0.025, 0.038, 0.038), bevel=0.007), 'skin')
        # thumb (inner side, angled forward)
        p.add(geom_bevel_box((sx * 0.355 - sx * 0.066, -0.062, 0.735), (0.042, 0.085, 0.052), bevel=0.010, rot=rot_z_mat(sx * -28)), 'skin')
        p.add(geom_bevel_box((sx * 0.355 - sx * 0.082, -0.098, 0.715), (0.036, 0.042, 0.042), bevel=0.008), 'skin_shadow')
        # knuckle plate
        p.add(geom_bevel_box((sx * 0.355, -0.078, 0.735), (0.110, 0.035, 0.032), bevel=0.008), 'steel_dark')
        parts.append(p)

    # ===================================================== LEGS: trouser thigh, thigh plate, knee cop, greave, boot
    for side, sx in (('R', -1.0), ('L', 1.0)):
        p = Part(f'thigh.{side}', f'thigh.{side}')
        # faceted thigh (v4: bare tan thigh like the source human-male art)
        p.add(geom_tube([((sx * 0.145, 0.0, 0.885), 0.108), ((sx * 0.150, -0.005, 0.720), 0.094),
                         ((sx * 0.150, -0.005, 0.520), 0.080)], segs=8), 'skin_shadow')
        # leather thigh strap
        p.add(geom_tube([((sx * 0.150, -0.004, 0.640), 0.104), ((sx * 0.150, -0.004, 0.612), 0.104)], segs=8), 'leather_dark')
        # thigh guard plate (front/outer, beveled steel with bright edge)
        p.add(geom_bevel_box((sx * 0.176, -0.070, 0.715), (0.105, 0.070, 0.215), bevel=0.020, rot=rot_y_mat(8)), 'steel')
        p.add(geom_bevel_box((sx * 0.184, -0.108, 0.735), (0.060, 0.034, 0.150), bevel=0.010, rot=rot_y_mat(8)), 'steel_light')
        parts.append(p)

        p = Part(f'shin.{side}', f'shin.{side}')
        # knee cop: angular kite plate
        kc = sx * 0.150
        knee_poly = [(kc - 0.078, 0.565), (kc, 0.595), (kc + 0.078, 0.565), (kc + 0.068, 0.480),
                     (kc, 0.435), (kc - 0.068, 0.480)]
        p.add(geom_prism_plane(knee_poly, 'y', -0.142, -0.070, bevel=0.014), 'steel')
        p.add(geom_prism_plane([(kc - 0.030, 0.545), (kc, 0.560), (kc + 0.030, 0.545), (kc, 0.470)],
                               'y', -0.156, -0.138, bevel=0.008), 'steel_light')
        # faceted shin / boot shaft
        p.add(geom_tube([((sx * 0.150, 0.0, 0.500), 0.086), ((sx * 0.150, 0.002, 0.330), 0.082),
                         ((sx * 0.150, 0.0, 0.145), 0.080)], segs=8), 'leather')
        # greave / shin guard (front plate with centre ridge)
        p.add(geom_bevel_box((sx * 0.150, -0.074, 0.320), (0.120, 0.058, 0.245), bevel=0.018), 'steel_dark')
        p.add(geom_bevel_box((sx * 0.150, -0.106, 0.325), (0.036, 0.028, 0.205), bevel=0.008), 'steel')
        # boot cuff (flared, dark leather with bright rim)
        p.add(geom_loft([(0.390, 0.104, 0.108, sx * 0.150, 0.0), (0.435, 0.122, 0.124, sx * 0.150, 0.0),
                         (0.465, 0.126, 0.128, sx * 0.150, 0.0)], segs=8), 'leather_dark')
        p.add(geom_loft([(0.458, 0.130, 0.132, sx * 0.150, 0.0), (0.474, 0.126, 0.128, sx * 0.150, 0.0)], segs=8), 'steel_light')
        parts.append(p)

        p = Part(f'foot.{side}', f'foot.{side}')
        # boot body (beveled leather)
        p.add(geom_bevel_box((sx * 0.150, -0.062, 0.082), (0.162, 0.270, 0.135), bevel=0.030), 'leather')
        # steel toe cap (angular)
        p.add(geom_bevel_box((sx * 0.150, -0.200, 0.072), (0.148, 0.115, 0.105), bevel=0.024), 'steel_dark')
        p.add(geom_bevel_box((sx * 0.150, -0.240, 0.082), (0.115, 0.045, 0.070), bevel=0.014), 'steel')
        # sole slab + heel
        p.add(geom_bevel_box((sx * 0.150, -0.058, 0.020), (0.176, 0.320, 0.040), bevel=0.010), 'leather_dark')
        p.add(geom_bevel_box((sx * 0.150, 0.080, 0.032), (0.150, 0.095, 0.060), bevel=0.010), 'leather_dark')
        parts.append(p)

    # v4: horizontal body slim to the CHMB1 human-male source silhouette
    for part in parts:
        part.verts = [(x * MODEL_SX, y * MODEL_SY, z) for (x, y, z) in part.verts]
    # v4: tighten the head height (source human-male head is ~0.23 of body
    # height) and shrink the layered pauldron stacks (source: small bright
    # shoulder caps) so the slim body does not read top-heavy / winged.
    for part in parts:
        if part.name == 'head':
            part.verts = [(x, y, 1.40 + (z - 1.40) * 0.78) for (x, y, z) in part.verts]
        elif part.name.startswith('shoulder'):
            sign = 1.0 if part.name.endswith('.L') else -1.0
            cx = sign * 0.28 * MODEL_SX
            part.verts = [(cx + (x - cx) * 0.78, y * 0.86, 1.36 + (z - 1.36) * 0.70)
                          for (x, y, z) in part.verts]
    objs = []
    for part in parts:
        obj, out = part.build(mats, None, outline_thick)
        built[part.name] = (part, obj, out)
        objs.append(obj)
    return built


def build_axe(mats, outline_thick):
    """Shaped battle axe in local coords: grip at origin, shaft +Z toward head,
    blade extends +X (broad face normal Y).  Total length ~1.04 world matched to
    the source profile weapon bbox (~24 px vs ~40 px body)."""
    p = Part('Axe', None)
    # haft: faceted dark iron shaft
    p.add(geom_tube([((0, 0, -0.295), 0.019), ((0, 0, 0.0), 0.023), ((0, 0, 0.30), 0.021),
                     ((0, 0, 0.62), 0.019)], segs=8), 'steel_dark')
    # grip wrap (leather with ridges)
    p.add(geom_tube([((0, 0, -0.135), 0.029), ((0, 0, 0.0), 0.032), ((0, 0, 0.115), 0.029)], segs=8), 'leather_dark')
    for z in (-0.105, -0.045, 0.018, 0.080):
        p.add(geom_tube([((0, 0, z - 0.011), 0.035), ((0, 0, z + 0.011), 0.035)], segs=8), 'leather')
    # faceted pommel
    p.add(geom_loft([(-0.320, 0.028, 0.028), (-0.300, 0.043, 0.043), (-0.262, 0.038, 0.038), (-0.246, 0.024, 0.024)], segs=6), 'steel')
    # collar bands
    p.add(geom_tube([((0, 0, 0.135), 0.027), ((0, 0, 0.158), 0.027)], segs=8), 'steel_light')
    p.add(geom_tube([((0, 0, 0.555), 0.026), ((0, 0, 0.580), 0.026)], segs=8), 'steel_light')
    # axe head socket / neck (beveled box + langets)
    p.add(geom_bevel_box((0.0, 0.0, 0.455), (0.090, 0.078, 0.190), bevel=0.016), 'steel_dark')
    p.add(geom_bevel_box((0.0, 0.0, 0.565), (0.062, 0.062, 0.060), bevel=0.012), 'steel_light')
    for yy in (-0.044, 0.044):
        p.add(geom_bevel_box((0.0, yy, 0.335), (0.050, 0.024, 0.150), bevel=0.008), 'steel')
    # bearded crescent blade: narrow neck at the socket, tall curved cutting edge
    # (top/bottom horns, belly at x~0.40), V notch cut into the lower beard edge
    blade_simple = [
        (0.040, 0.612), (0.110, 0.632), (0.200, 0.662), (0.300, 0.692),   # top edge -> top horn
        (0.350, 0.664), (0.382, 0.600), (0.398, 0.520), (0.402, 0.440),   # outer cutting arc
        (0.390, 0.358), (0.362, 0.280), (0.320, 0.205), (0.275, 0.165),   # -> bottom horn
        (0.235, 0.200), (0.160, 0.275), (0.095, 0.345), (0.040, 0.418),   # beard back edge
    ]
    notch_poly = [
        (0.040, 0.612), (0.110, 0.632), (0.200, 0.662), (0.300, 0.692),
        (0.350, 0.664), (0.382, 0.600), (0.398, 0.520), (0.402, 0.440),
        (0.390, 0.358), (0.362, 0.280), (0.320, 0.205), (0.275, 0.165),
        (0.245, 0.190), (0.262, 0.292), (0.194, 0.224), (0.130, 0.295),
        (0.075, 0.366), (0.040, 0.418),
    ]
    blade_geom = geom_prism_plane(blade_simple, 'y', -0.030, 0.030, bevel=0.009)
    notch_cut = geom_prism_plane([(0.190, 0.170), (0.290, 0.150), (0.245, 0.318)],
                                 'y', -0.060, 0.060, bevel=0.0)
    try:
        cut_geom = geom_boolean(blade_geom, notch_cut, 'DIFFERENCE')
        if len(cut_geom[0]) > 20 and len(cut_geom[1]) > 12:
            blade_geom = cut_geom
        else:
            blade_geom = geom_prism_plane(notch_poly, 'y', -0.030, 0.030, bevel=0.009)
    except Exception:
        blade_geom = geom_prism_plane(notch_poly, 'y', -0.030, 0.030, bevel=0.009)
    p.add(blade_geom, 'steel_dark')
    # raised cheek panel (lighter steel) near the socket / upper blade
    cheek_poly = [(0.070, 0.600), (0.140, 0.628), (0.222, 0.653), (0.288, 0.672),
                  (0.324, 0.640), (0.322, 0.560), (0.282, 0.500), (0.210, 0.440),
                  (0.128, 0.420), (0.066, 0.480)]
    p.add(geom_prism_plane(cheek_poly, 'y', -0.035, 0.035, bevel=0.007), 'steel')
    # ground cutting-edge bevel strip (bright, thinner) hugging the outer arc
    edge_poly = [(0.304, 0.688), (0.348, 0.660), (0.380, 0.598), (0.394, 0.520),
                 (0.398, 0.440), (0.386, 0.358), (0.358, 0.280), (0.316, 0.204),
                 (0.276, 0.166), (0.300, 0.212), (0.342, 0.288), (0.370, 0.362),
                 (0.382, 0.440), (0.378, 0.518), (0.364, 0.590), (0.336, 0.642),
                 (0.296, 0.662)]
    p.add(geom_prism_plane(edge_poly, 'y', -0.015, 0.015, bevel=0.005), 'blade_edge')
    # two rivets at the socket neck
    for yy in (-0.036, 0.036):
        p.add(geom_bevel_box((0.072, yy, 0.600), (0.026, 0.016, 0.026), bevel=0.005), 'steel_light')
    # back spike / hook opposite the blade
    spike_poly = [(-0.040, 0.545), (-0.140, 0.545), (-0.225, 0.480), (-0.150, 0.440), (-0.040, 0.418)]
    p.add(geom_prism_plane(spike_poly, 'y', -0.026, 0.026, bevel=0.009), 'steel_dark')
    p.add(geom_prism_plane([(-0.055, 0.510), (-0.140, 0.512), (-0.195, 0.482), (-0.140, 0.460), (-0.055, 0.456)],
                           'y', -0.031, 0.031, bevel=0.006), 'steel')
    # small faceted cap at the top of the socket (no tall finial)
    p.add(geom_bevel_box((0.0, 0.0, 0.628), (0.070, 0.074, 0.038), bevel=0.011), 'steel')
    # v4: shrink the axe to the CHMB1 source weapon bbox
    p.verts = [(x * AXE_SCALE, y * AXE_SCALE, z * AXE_SCALE) for (x, y, z) in p.verts]
    part = p
    obj, outline_obj = part.build(mats, None, outline_thick)
    n = len(part.verts)
    cx = sum(v[0] for v in part.verts) / n
    cy = sum(v[1] for v in part.verts) / n
    cz = sum(v[2] for v in part.verts) / n
    return obj, outline_obj, part, Vector((cx, cy, cz))


def build_shadow(mats):
    """Flat black ground-shadow pool: overlapping ellipses on z=0."""
    verts, faces = [], []
    for (cx, cy, rx, ry, segs) in [(0.0, -0.10, 0.32, 0.155, 24),
                                   (0.06, -0.02, 0.24, 0.125, 20),
                                   (-0.08, -0.04, 0.22, 0.115, 20)]:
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


ARM_ABDUCT_FACTOR = 0.40
LEG_SPREAD_FACTOR = 0.55


def slim_pose(pose):
    """v4: the pose tables were keyed for the wide CDMB1 dwarf body; scale
    lateral (Y-axis) arm abduction / leg spread down so the slim CHMB1
    human-male body keeps its arms close to the torso like the source art."""
    out = {'loc': pose.get('loc', (0.0, 0.0, 0.0)), 'bones': {}}
    for bone, rot in pose.get('bones', {}).items():
        rx, ry, rz = rot
        if bone in ('shoulder.R', 'shoulder.L', 'upper_arm.R', 'upper_arm.L',
                    'forearm.R', 'forearm.L'):
            ry = ry * ARM_ABDUCT_FACTOR
        elif bone in ('thigh.R', 'thigh.L'):
            ry = ry * LEG_SPREAD_FACTOR
        out['bones'][bone] = (rx, ry, rz)
    return out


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
    z = -0.018 - 0.020 * math.cos(2.0 * math.pi * (k - 1) / 5.0)
    bones = {
        'hips': (2.0 + 1.0 * math.cos(2 * phase), 0.0, -5.0 * s),
        'spine': (5.0, 0.0, 7.0 * s),
        'chest': (2.0, 0.0, 4.0 * s),
        'neck': (-2.0, 0.0, -4.0 * s),
        'head': (-3.0 + 1.0 * math.cos(2 * phase), 0.0, -3.0 * s),
        'shoulder.R': (0.0, 1.0 * s, 0.0),
        'upper_arm.R': (-8.0 + 3.0 * c, 12.0, 0.0),
        'forearm.R': (-7.0, 0.0, 0.0),
        'hand.R': (5.0, 0.0, 0.0),
        'shoulder.L': (0.0, -2.0 * s, 0.0),
        'upper_arm.L': (-24.0 * c - 4.0, -12.0, 0.0),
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


def _attack_row(loc, **kw):
    base = {
        'hips': (0, 0, 0), 'spine': (0, 0, 0), 'chest': (0, 0, 0),
        'neck': (0, 0, 0), 'head': (0, 0, 0),
        'shoulder.R': (0, 0, 0), 'upper_arm.R': (0, 12, 0), 'forearm.R': (-8, 0, 0), 'hand.R': (0, 0, 0),
        'shoulder.L': (0, 0, 0), 'upper_arm.L': (0, -12, 0), 'forearm.L': (-14, 0, 0), 'hand.L': (0, 0, 0),
        'thigh.R': (0, 0, 0), 'shin.R': (0, 0, 0), 'foot.R': (0, 0, 0),
        'thigh.L': (0, 0, 0), 'shin.L': (0, 0, 0), 'foot.L': (0, 0, 0),
    }
    base.update(kw)
    return {'loc': loc, 'bones': base}


ATTACK_TABLE = [
    _attack_row((0.00, 0.00, -0.055),
                hips=(2, 0, 0), spine=(8, 0, -4), chest=(4, 0, -4), neck=(0, 0, 4), head=(2, 0, 4),
                **{'upper_arm.R': (-12, 16, 0), 'forearm.R': (-18, 0, 0), 'hand.R': (22, 0, 0),
                   'upper_arm.L': (-10, -16, 0), 'forearm.L': (-30, 0, 0),
                   'thigh.R': (-16, 4, 0), 'shin.R': (30, 0, 0), 'foot.R': (-12, 0, 0),
                   'thigh.L': (-14, -4, 0), 'shin.L': (28, 0, 0), 'foot.L': (-12, 0, 0)}),
    _attack_row((0.00, -0.02, -0.012),
                hips=(0, 0, -2), spine=(0, 0, -6), chest=(-2, 0, -4), head=(-4, 0, 2),
                **{'upper_arm.R': (-58, 42, 0), 'forearm.R': (-24, 0, 0), 'hand.R': (35, 0, 0),
                   'upper_arm.L': (-22, -20, 0), 'forearm.L': (-50, 0, 0),
                   'thigh.R': (-6, 2, 0), 'shin.R': (12, 0, 0), 'foot.R': (-4, 0, 0),
                   'thigh.L': (-6, -2, 0), 'shin.L': (12, 0, 0), 'foot.L': (-4, 0, 0)}),
    _attack_row((0.00, 0.00, 0.030),
                hips=(-2, 0, -2), spine=(-5, 0, -4), chest=(-3, 0, 2), neck=(-5, 0, 0), head=(-10, 0, 0),
                **{'upper_arm.R': (-70, 62, 0), 'forearm.R': (-18, 0, 0), 'hand.R': (0, 0, 0),
                   'upper_arm.L': (-35, -27, 0), 'forearm.L': (-70, 0, 0),
                   'thigh.R': (0, 3, 0), 'shin.R': (2, 0, 0), 'foot.R': (16, 0, 0),
                   'thigh.L': (0, -3, 0), 'shin.L': (2, 0, 0), 'foot.L': (16, 0, 0)}),
    _attack_row((0.00, 0.01, 0.036),
                hips=(-2, 0, 2), spine=(-6, 0, 4), chest=(-3, 0, 4), neck=(-4, 0, 0), head=(-8, 0, 0),
                **{'upper_arm.R': (-145, 46, 0), 'forearm.R': (-10, 0, 0), 'hand.R': (0, 0, 0),
                   'upper_arm.L': (-10, -40, 0), 'forearm.L': (-35, 0, 0),
                   'thigh.R': (-2, 3, 0), 'shin.R': (4, 0, 0), 'foot.R': (18, 0, 0),
                   'thigh.L': (-2, -3, 0), 'shin.L': (4, 0, 0), 'foot.L': (18, 0, 0)}),
    _attack_row((0.00, 0.01, 0.034),
                hips=(-2, 0, -1), spine=(-6, 0, 2), chest=(-2, 0, 1), neck=(-4, 0, 0), head=(-8, 0, 0),
                **{'upper_arm.R': (-155, 42, 0), 'forearm.R': (-8, 0, 0), 'hand.R': (0, 0, 0),
                   'upper_arm.L': (-8, -34, 0), 'forearm.L': (-30, 0, 0),
                   'thigh.R': (-2, 3, 0), 'shin.R': (4, 0, 0), 'foot.R': (18, 0, 0),
                   'thigh.L': (-2, -3, 0), 'shin.L': (4, 0, 0), 'foot.L': (18, 0, 0)}),
    _attack_row((0.00, -0.01, 0.014),
                hips=(0, 0, 0), spine=(8, 0, 0), chest=(4, 0, 0), neck=(-2, 0, 0), head=(-2, 0, 0),
                **{'upper_arm.R': (-134, 38, 0), 'forearm.R': (-14, 0, 0), 'hand.R': (0, 0, 0),
                   'upper_arm.L': (-10, -24, 0), 'forearm.L': (-20, 0, 0),
                   'thigh.R': (-8, 3, 0), 'shin.R': (16, 0, 0), 'foot.R': (6, 0, 0),
                   'thigh.L': (-8, -3, 0), 'shin.L': (16, 0, 0), 'foot.L': (6, 0, 0)}),
    _attack_row((0.00, -0.08, -0.045),
                hips=(4, 0, 0), spine=(24, 0, -4), chest=(10, 0, 0), neck=(2, 0, 0), head=(6, 0, 0),
                **{'upper_arm.R': (-98, 32, 0), 'forearm.R': (-18, 0, 0), 'hand.R': (10, 0, 0),
                   'upper_arm.L': (4, -24, 0), 'forearm.L': (-18, 0, 0),
                   'thigh.R': (-22, 3, 0), 'shin.R': (40, 0, 0), 'foot.R': (-12, 0, 0),
                   'thigh.L': (-20, -3, 0), 'shin.L': (38, 0, 0), 'foot.L': (-12, 0, 0)}),
    _attack_row((0.04, -0.21, -0.105),
                hips=(6, 0, -4), spine=(26, 0, -6), chest=(12, 0, -2), neck=(4, 0, 0), head=(10, 0, 2),
                **{'shoulder.R': (0, 0, -8),
                   'upper_arm.R': (-72, 8, -6), 'forearm.R': (-10, 0, 0), 'hand.R': (48, 0, 0),
                   'upper_arm.L': (34, -18, 0), 'forearm.L': (-22, 0, 0),
                   'thigh.R': (-48, 4, 0), 'shin.R': (42, 0, 0), 'foot.R': (8, 0, 0),
                   'thigh.L': (24, -4, 0), 'shin.L': (8, 0, 0), 'foot.L': (-24, 0, 0)}),
    _attack_row((0.03, -0.18, -0.185),
                hips=(8, 0, -2), spine=(29, 0, -4), chest=(13, 0, 0), neck=(6, 0, 0), head=(15, 0, 0),
                **{'upper_arm.R': (-54, 10, 0), 'forearm.R': (-24, 0, 0), 'hand.R': (54, 0, 0),
                   'upper_arm.L': (-18, -18, 0), 'forearm.L': (-44, 0, 0),
                   'thigh.R': (-54, 5, 0), 'shin.R': (84, 0, 0), 'foot.R': (-18, 0, 0),
                   'thigh.L': (-44, -5, 0), 'shin.L': (78, 0, 0), 'foot.L': (-22, 0, 0)}),
    _attack_row((0.03, -0.17, -0.205),
                hips=(8, 0, 4), spine=(22, 0, 6), chest=(10, 0, 4), neck=(2, 0, 0), head=(8, 0, 0),
                **{'upper_arm.R': (-16, 58, 0), 'forearm.R': (-18, 0, 0), 'hand.R': (20, 0, 0),
                   'upper_arm.L': (-16, -24, 0), 'forearm.L': (-34, 0, 0),
                   'thigh.R': (-50, 5, 0), 'shin.R': (84, 0, 0), 'foot.R': (-18, 0, 0),
                   'thigh.L': (-42, -5, 0), 'shin.L': (78, 0, 0), 'foot.L': (-20, 0, 0)}),
    _attack_row((0.02, -0.13, -0.175),
                hips=(5, 0, 3), spine=(15, 0, 4), chest=(7, 0, 2), neck=(1, 0, 0), head=(3, 0, 0),
                **{'upper_arm.R': (-10, 78, 0), 'forearm.R': (-10, 0, 0), 'hand.R': (10, 0, 0),
                   'upper_arm.L': (-14, -20, 0), 'forearm.L': (-26, 0, 0),
                   'thigh.R': (-42, 4, 0), 'shin.R': (72, 0, 0), 'foot.R': (-14, 0, 0),
                   'thigh.L': (-36, -4, 0), 'shin.L': (66, 0, 0), 'foot.L': (-14, 0, 0)}),
    _attack_row((0.02, -0.09, -0.135),
                hips=(3, 0, 1), spine=(11, 0, 1), chest=(5, 0, 0), neck=(0, 0, 0), head=(0, 0, 0),
                **{'upper_arm.R': (-4, 92, 0), 'forearm.R': (-8, 0, 0), 'hand.R': (0, 0, 0),
                   'upper_arm.L': (-10, -14, 0), 'forearm.L': (-20, 0, 0),
                   'thigh.R': (-30, 4, 0), 'shin.R': (52, 0, 0), 'foot.R': (-10, 0, 0),
                   'thigh.L': (-27, -4, 0), 'shin.L': (48, 0, 0), 'foot.L': (-10, 0, 0)}),
    _attack_row((0.01, -0.04, -0.080),
                hips=(1, 0, 0), spine=(8, 0, 0), chest=(3, 0, 0), head=(0, 0, 0),
                **{'upper_arm.R': (-6, 100, 0), 'forearm.R': (-12, 0, 0), 'hand.R': (0, 0, 0),
                   'upper_arm.L': (-8, -12, 0), 'forearm.L': (-16, 0, 0),
                   'thigh.R': (-17, 3, 0), 'shin.R': (30, 0, 0), 'foot.R': (-6, 0, 0),
                   'thigh.L': (-17, -3, 0), 'shin.L': (28, 0, 0), 'foot.L': (-6, 0, 0)}),
    _attack_row((0.00, 0.00, -0.040),
                hips=(2, 0, 0), spine=(7, 0, -2), chest=(4, 0, -2), head=(1, 0, 2),
                **{'upper_arm.R': (-10, 16, 0), 'forearm.R': (-18, 0, 0), 'hand.R': (18, 0, 0),
                   'upper_arm.L': (-9, -14, 0), 'forearm.L': (-26, 0, 0),
                   'thigh.R': (-8, 3, 0), 'shin.R': (16, 0, 0), 'foot.R': (-4, 0, 0),
                   'thigh.L': (-8, -3, 0), 'shin.L': (16, 0, 0), 'foot.L': (-4, 0, 0)}),
]
ATTACK_AIRBORNE = {1, 2, 3, 4, 5, 6, 9, 10, 11, 12}
ATTACK_SPIN = {
    1: (4.0, 0.0), 2: (24.0, 35.0), 3: (86.0, 95.0), 4: (84.0, 150.0),
    5: (72.0, 200.0), 6: (6.0, 245.0),
    9: (10.0, 300.0), 10: (34.0, 350.0), 11: (20.0, 400.0), 12: (4.0, 450.0),
}


def attack_pose(k):
    return ATTACK_TABLE[k]


# READY (CGAMESPRITE_SEQ_READY 7 -> CDMB1G1 block 1; 12 frame LUT = six
# breathing poses played there and back, source CDMB1G1 cycle LUT
# [11,12,13,14,15,16,16,15,14,13,12,11]).  Honest hand-keyed idle from the
# source frames: a standing guard stance (arms slightly out/forward, legs
# apart, axe low in the right hand) with a chest/shoulder breathing curve
# taken from the measured source body area per frame.  The source draws the
# axe mostly hidden behind the body (only an 11x14 px blade peeks out at the
# shoulder), so the held 3D axe reads larger; see the replacement report.
READY_BREATH = [0.0, 0.08, 0.08, 0.42, 0.83, 1.0, 1.0, 0.83, 0.42, 0.08, 0.08, 0.0]
# v4: CHMB1G1 ready has 25 frame slots per direction driven by a 6-drawing LUT
# (entries 11..16 twice each, the centre drawing 5 slots, palindrome).  Map the
# 25 slots onto the original 12-key breathing curve's rising 6 keys
# (READY_BREATH[0..5] = 0, .08, .08, .42, .83, 1.0) so duplicate slots draw the
# same pose exactly like the source's duplicated frame entries.
READY_KEY_INDEX_25 = [0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 5, 5, 5, 4, 4, 3, 3, 2, 2, 1, 1, 0, 0]


def ready_pose(k):
    """Standing ready/idle stance: 25 CHMB1G1 slots over the 6 breathing keys."""
    if k < 25:
        b = READY_BREATH[READY_KEY_INDEX_25[k]]
    else:
        b = READY_BREATH[k % 12]
    return {
        'loc': (0.0, 0.002 * b, -0.020 + 0.008 * b),
        'bones': {
            'hips': (2.0 - 1.0 * b, 0.0, 0.0),
            'spine': (3.0 + 2.5 * b, 0.0, 0.0),
            'chest': (1.0 + 2.5 * b, 0.0, 0.0),
            'neck': (-2.0 - 1.0 * b, 0.0, 0.0),
            'head': (-1.0 - 1.5 * b, 0.0, 0.0),
            'shoulder.R': (0.0, -2.0 * b, 0.0),
            'upper_arm.R': (-14.0 - 2.0 * b, 20.0 + 3.0 * b, 0.0),
            'forearm.R': (-26.0 - 4.0 * b, 0.0, 0.0),
            'hand.R': (10.0, 0.0, 0.0),
            'shoulder.L': (0.0, 2.0 * b, 0.0),
            'upper_arm.L': (-10.0 - 2.0 * b, -20.0 - 3.0 * b, 0.0),
            'forearm.L': (-28.0 - 4.0 * b, 0.0, 0.0),
            'hand.L': (0.0, 0.0, 0.0),
            'thigh.R': (-7.0, 7.0, 0.0),
            'shin.R': (14.0, 0.0, 0.0),
            'foot.R': (-5.0, 0.0, 0.0),
            'thigh.L': (-7.0, -7.0, 0.0),
            'shin.L': (14.0, 0.0, 0.0),
            'foot.L': (-5.0, 0.0, 0.0),
        },
    }


# ---------------------------------------------------------------- camera
CAM_PITCH_DEG = 48.0
CAM_LENS_MM = 50.0
CAM_SENSOR_MM = 36.0
VIEW_V_AT_TARGET = 5.20
ANCHOR_PX_Y = 357.0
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
    specs = [
        ('Key',  (-2.6, -4.2, 4.0), (0, 0, 1.05), 195.0, 3.5, (1.0, 0.98, 0.94)),
        ('Fill', (3.4, -3.6, 2.0), (0, 0, 1.05), 72.0, 4.5, (0.90, 0.94, 1.0)),
        ('Rim',  (1.0, 3.8, 3.6), (0, 0, 1.15), 100.0, 3.0, (0.85, 0.90, 1.0)),
        ('Top',  (0.0, -0.5, 4.6), (0, 0, 1.10), 36.0, 4.0, (1.0, 1.0, 1.0)),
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
    world = bpy.data.worlds.new('World')
    world.use_nodes = True
    bg = world.node_tree.nodes.get('Background')
    if bg is not None:
        bg.inputs['Color'].default_value = (0.06, 0.07, 0.09, 1.0)
        bg.inputs['Strength'].default_value = 1.0
    bpy.context.scene.world = world


# ---------------------------------------------------------------- axe helpers
def screen_rot_matrix(alpha_deg, cam_right, cam_up, view):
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
    base_t, base_roll = ATTACK_SPIN.get(k, (0.0, 0.0))
    if weapon is None:
        return base_t, base_roll
    w, h = weapon.get('size', [10, 10])
    area = float(weapon.get('px', max(w, h)))
    maxd = float(max(w, h))
    mind = float(max(1, min(w, h)))
    if not (area <= 20.0 or maxd <= 9.0):
        return base_t, base_roll
    L_model = 0.90 / max(wps, 1e-6)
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
    """Exact min distance between point sets via KD tree (fast for dense meshes).
    Accepts Nx3 world points or Nx2 projected points (padded to 3D)."""
    import numpy as np
    if len(a) == 0 or len(b) == 0:
        return 1e9
    a = np.asarray(a); b = np.asarray(b)
    if a.ndim == 2 and a.shape[1] == 2:
        a = np.concatenate([a, np.zeros((len(a), 1), dtype=a.dtype)], axis=1)
    if b.ndim == 2 and b.shape[1] == 2:
        b = np.concatenate([b, np.zeros((len(b), 1), dtype=b.dtype)], axis=1)
    if len(a) > len(b):
        a, b = b, a
    kd = KDTree(len(b))
    for i, p in enumerate(b.tolist()):
        kd.insert(p, i)
    kd.balance()
    best = 1e9
    for p in a.tolist():
        _, _, d = kd.find(p)
        if d < best:
            best = d
            if best == 0.0:
                break
    return float(best)


def _project_verts(verts, scene, cam):
    import numpy as np
    out = np.empty((len(verts), 2), dtype=np.float32)
    for i, p in enumerate(verts):
        co = world_to_camera_view(scene, cam, Vector((float(p[0]), float(p[1]), float(p[2]))))
        out[i, 0] = co.x * RES
        out[i, 1] = (1.0 - co.y) * RES
    return out


def axe_checks_for_frame(scene, cam, frame, action, d, k, hand_obj, body_objs, axe_obj, airborne):
    depsgraph = bpy.context.evaluated_depsgraph_get()
    axe_v, axe_polys = _eval_verts(axe_obj, depsgraph)
    hand_v, hand_polys = _eval_verts(hand_obj, depsgraph)
    res = {'frame': k, 'dir': d, 'action': action, 'held': not airborne}
    bvh_hand = BVHTree.FromPolygons([tuple(v) for v in hand_v.tolist()], hand_polys)
    bvh_axe = BVHTree.FromPolygons([tuple(v) for v in axe_v.tolist()], axe_polys)
    overlap = bvh_hand.overlap(bvh_axe)
    res['hand_axe_bvh_overlap_pairs'] = len(overlap)
    res['hand_axe_min_dist_3d'] = round(_min_dist(hand_v, axe_v), 5)
    ha2 = _project_verts(hand_v, scene, cam)
    ax2 = _project_verts(axe_v, scene, cam)
    res['hand_axe_min_gap_2d_px'] = round(_min_dist(ha2, ax2), 2)
    hb = [float(ha2[:, 0].min()), float(ha2[:, 1].min()), float(ha2[:, 0].max()), float(ha2[:, 1].max())]
    ab = [float(ax2[:, 0].min()), float(ax2[:, 1].min()), float(ax2[:, 0].max()), float(ax2[:, 1].max())]
    res['hand_bbox_2d_px'] = [round(x, 1) for x in hb]
    res['axe_bbox_2d_px'] = [round(x, 1) for x in ab]
    res['bbox_overlap_2d'] = bool(not (hb[2] < ab[0] or ab[2] < hb[0] or hb[3] < ab[1] or ab[3] < hb[1]))
    ac = axe_v.mean(axis=0)
    aco = world_to_camera_view(scene, cam, Vector((float(ac[0]), float(ac[1]), float(ac[2]))))
    res['axe_centroid_proj_px'] = [round(aco.x * RES, 1), round((1.0 - aco.y) * RES, 1)]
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


# ---------------------------------------------------------------- build actions / render
def _pose_loc(action, k):
    if action == 'walk':
        return walk_pose(k)['loc']
    if action == 'ready':
        return ready_pose(k)['loc']
    return attack_pose(k)['loc']


def _bind_armature(parts_built, arm):
    for name, (part, obj, out) in parts_built.items():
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


def _setup_scene():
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
    return sc


def build_scene(mats, outline_thick, arm=None, rig_root=None):
    """Create the full model in the current scene; returns dict."""
    build_lights()
    if rig_root is None:
        rig_root = bpy.data.objects.new('RigRoot', None)
        bpy.context.collection.objects.link(rig_root)
    if arm is None:
        arm = build_armature()
    arm.parent = rig_root
    arm.matrix_parent_inverse = Matrix.Identity(4)
    cache_rest_q(arm)
    built = build_body_parts(mats, outline_thick)
    _bind_armature(built, arm)
    axe_obj, axe_outline, axe_part, axe_centroid_local = build_axe(mats, outline_thick)
    axe_obj.parent = arm
    axe_obj.parent_type = 'BONE'
    axe_obj.parent_bone = 'hand.R'
    axe_obj.matrix_parent_inverse = Matrix.Identity(4)
    if axe_outline is not None:
        axe_outline.parent = axe_obj
        axe_outline.parent_type = 'OBJECT'
        axe_outline.parent_bone = ''
        axe_outline.matrix_parent_inverse = Matrix.Identity(4)
        axe_outline.location = (0, 0, 0)
        axe_outline.rotation_euler = (0, 0, 0)
    shadow = build_shadow(mats)
    shadow.parent = rig_root
    shadow.matrix_parent_inverse = Matrix.Identity(4)
    cam, cam_meta, cam_right, cam_up, view, origin = build_camera()
    return {
        'rig_root': rig_root, 'arm': arm, 'parts_built': built,
        'axe_obj': axe_obj, 'axe_outline': axe_outline, 'axe_part': axe_part,
        'axe_centroid_local': axe_centroid_local, 'shadow': shadow,
        'cam': cam, 'cam_meta': cam_meta, 'cam_right': cam_right,
        'cam_up': cam_up, 'view': view, 'origin': origin,
    }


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
        'shading': 'EEVEE key+fill+rim area lights, Principled procedural materials, Standard view',
        'view_transform': 'Standard', 'outline': bool(args.outline),
        'materials_srgb': {k: list(v[0]) for k, v in MATERIALS.items()},
        'base_world_per_source_px': 0.0375,
        'alignment': {str(d): align.get(d, {'scale': 1.0, 'shift_x': 0.0, 'shift_y': 0.0}) for d in dirs},
        'dirs': {}, 'timings': timings, 'bodyonly_renders': 0,
        'axe_checks': {},
        'model': {'height_world': MODEL_H,
                  'verts_body': sum(len(v[0].verts) for v in parts_built.values()),
                  'verts_outline': sum(len(o.data.vertices) for v in parts_built.values() if v[2] is not None for o in [v[2]]),
                  'verts_axe': len(axe_obj.data.vertices)},
    }
    # model proportions from the built geometry (for the source-fit report)
    def _b(vs):
        xs = [v[0] for v in vs]; ys = [v[1] for v in vs]; zs = [v[2] for v in vs]
        return min(xs), max(xs), min(ys), max(ys), min(zs), max(zs)
    hv = parts_built['head'][0].verts
    sl = parts_built['shoulder.L'][0].verts
    sr = parts_built['shoulder.R'][0].verts
    hips_v = parts_built['hips'][0].verts
    chest_v = parts_built['chest'][0].verts
    spine_v = parts_built['spine'][0].verts
    hb = _b(hv); slb = _b(sl); srb = _b(sr); hpb = _b(hips_v); cb = _b(chest_v); spb = _b(spine_v)
    axb = _b([tuple(v.co) for v in axe_obj.data.vertices]) if False else None
    head_h = hb[5] - hb[4]
    sh_w = slb[1] - srb[0]
    meta['model']['proportions'] = {
        'height': MODEL_H,
        'head_height_world': round(head_h, 4),
        'head_height_frac': round(head_h / MODEL_H, 4),
        'head_width_world': round(hb[1] - hb[0], 4),
        'head_width_frac': round((hb[1] - hb[0]) / MODEL_H, 4),
        'shoulder_width_world': round(sh_w, 4),
        'shoulder_width_frac': round(sh_w / MODEL_H, 4),
        'chest_width_world': round(cb[1] - cb[0], 4),
        'chest_width_frac': round((cb[1] - cb[0]) / MODEL_H, 4),
        'waist_width_world': round(spb[1] - spb[0], 4),
        'waist_width_frac': round((spb[1] - spb[0]) / MODEL_H, 4),
        'hip_width_world': round(hpb[1] - hpb[0], 4),
        'hip_width_frac': round((hpb[1] - hpb[0]) / MODEL_H, 4),
        'skirt_hem_min_z': round(hpb[4], 4),
        'visible_leg_height_world': round(hpb[4], 4),
        'visible_leg_frac': round(hpb[4] / MODEL_H, 4),
        'head_center_z': round((hb[4] + hb[5]) / 2, 4),
        'shoulder_top_z': round(slb[5], 4),
    }
    origin = Vector((0, 0, 0))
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
        if ob.rotation_mode != 'QUATERNION':
            ob.rotation_mode = 'XYZ'
    arm.animation_data_create()
    arm_actions = {}
    shadow_ob.rotation_mode = 'XYZ'
    for action, n in actions:
        act = bpy.data.actions.new(f'{action}_v4')
        arm.animation_data.action = act
        for k in range(n):
            f = k + 1
            pose = slim_pose(walk_pose(k) if action == 'walk'
                             else (ready_pose(k) if action == 'ready' else attack_pose(k)))
            for bone, rot in pose['bones'].items():
                if bone in arm.pose.bones:
                    set_bone_rot(arm, bone, rot)
                    arm.pose.bones[bone].keyframe_insert('rotation_quaternion', frame=f)
        arm_actions[action] = act
    shadow_ob.hide_render = True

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
            axe_action = bpy.data.actions.new(f'{action}_axe_dir{d}_v4')
            axe_obj.animation_data_create()
            axe_obj.animation_data.action = axe_action
            dkey = 'attack' if action == 'attack' else ('walk' if action == 'walk' else None)
            if dkey is None:
                # ready/idle: axe stays gripped in hand.R (no trajectory data)
                frames_traj = [{} for _ in range(n)]
            else:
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
                        cx, cy, axis = 0.0, -55.0, 90.0
                    pos = (origin + cam_right * ((cx - shx) * wps) +
                           cam_up * (-(cy - shy) * wps) - view * 0.12)
                    alpha = choose_axis_dir(axis, action, airborne=True)
                    tumble, roll = choose_airborne_spin(weapon, wps, k)
                    B = screen_rot_matrix(alpha, cam_right, cam_up, view)
                    R = B @ Matrix.Rotation(math.radians(tumble), 4, 'X') @ Matrix.Rotation(math.radians(roll), 4, 'Z')
                    desired = Matrix.Translation(pos) @ R @ Matrix.Translation(-axe_centroid_local)
                else:
                    desired = None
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
                if airborne or k in (0, 7, 8, 13):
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


# ---------------------------------------------------------------- live build (MCP)
def compute_held_local(arm):
    """Constant local grip transform under hand.R (rest pose)."""
    saved = [pb.rotation_quaternion.copy() for pb in arm.pose.bones]
    saved_loc = arm.location.copy()
    arm.location = (0, 0, 0)
    for pb in arm.pose.bones:
        pb.rotation_quaternion = (1, 0, 0, 0)
    bpy.context.view_layer.update()
    pb = arm.pose.bones['hand.R']
    P_rest = (arm.matrix_world @ pb.matrix @
              Matrix.Translation((0.0, arm.data.bones['hand.R'].length, 0.0)))
    L = P_rest.inverted() @ grip_rest_matrix()
    loc, rot, _ = L.decompose()
    for pb, q in zip(arm.pose.bones, saved):
        pb.rotation_quaternion = q
    arm.location = saved_loc
    bpy.context.view_layer.update()
    return loc, rot


def live_airborne_local(arm, cam_right, cam_up, view, origin, weapon, wps, shx, shy,
                        axe_centroid_local, k):
    if weapon is not None:
        cx, cy = weapon['centroid']
        axis = weapon.get('axis_deg', 90.0)
    else:
        cx, cy, axis = 0.0, -55.0, 90.0
    pos = (origin + cam_right * ((cx - shx) * wps) +
           cam_up * (-(cy - shy) * wps) - view * 0.12)
    alpha = choose_axis_dir(axis, 'attack', airborne=True)
    tumble, roll = choose_airborne_spin(weapon, wps, k)
    B = screen_rot_matrix(alpha, cam_right, cam_up, view)
    R = B @ Matrix.Rotation(math.radians(tumble), 4, 'X') @ Matrix.Rotation(math.radians(roll), 4, 'Z')
    desired = Matrix.Translation(pos) @ R @ Matrix.Translation(-Vector(axe_centroid_local))
    pb = arm.pose.bones['hand.R']
    P = (arm.matrix_world @ pb.matrix @
         Matrix.Translation((0.0, arm.data.bones['hand.R'].length, 0.0)))
    loc, rot, _ = (P.inverted() @ desired).decompose()
    return loc, rot


def pose_live_frame(s, traj, action, d, k, align=None, pose_offsets=None):
    """Pose the live scene at (action, dir d, frame k) and set the axe local
    transform (held grip or airborne trajectory key) without keying."""
    sc = bpy.context.scene
    arm = s['arm']
    rig_root = s['rig_root']
    shadow = s['shadow']
    axe_obj = s['axe_obj']
    cam_right, cam_up, view = s['cam_right'], s['cam_up'], s['view']
    origin = Vector((0, 0, 0))
    align = align or {}
    al = align.get(d, {'scale': 1.0, 'shift_x': 0.0, 'shift_y': 0.0})
    wps = 0.0375 * float(al.get('scale', 1.0))
    shx = float(al.get('shift_x', 0.0))
    shy = float(al.get('shift_y', 0.0))
    acts = {a.name: a for a in bpy.data.actions}
    arm.animation_data.action = acts[f'{action}_v3']
    rig_root.rotation_euler = (0.0, 0.0, -math.radians(DIR_STEP_DEG * d))
    shadow.rotation_euler = (0.0, 0.0, math.radians(DIR_STEP_DEG * d))
    sc.frame_set(k + 1)
    base_loc = _pose_loc(action, k)
    off = (pose_offsets or {}).get(f'{action}_dir{d}_f{k:02d}', (0.0, 0.0, 0.0))
    arm.location = Vector((base_loc[0] + off[0], base_loc[1] + off[1], base_loc[2] + off[2]))
    shadow.location = Vector((base_loc[0] + off[0], base_loc[1] + off[1], 0.0))
    bpy.context.view_layer.update()
    l_loc, held_q = compute_held_local(arm)
    axe_obj.rotation_mode = 'QUATERNION'
    airborne = action == 'attack' and k in ATTACK_AIRBORNE
    if airborne:
        frames_traj = traj['actions']['attack']['dirs'][d]['frames']
        weapon = frames_traj[k].get('weapon') if k < len(frames_traj) else None
        loc, q = live_airborne_local(arm, cam_right, cam_up, view, origin, weapon, wps, shx, shy,
                                     s['axe_centroid_local'], k)
    else:
        loc, q = l_loc, held_q
    axe_obj.location = loc
    axe_obj.rotation_quaternion = q
    bpy.context.view_layer.update()
    return loc, q


def build_live_scene(outline=True, outline_thick=0.017, align_json=None, bbox_only=False):
    """Wipe the live Blender scene and build the v3 model + rig + actions in
    place.  Returns a short summary string."""
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    for coll_name in ('meshes', 'armatures', 'materials', 'cameras', 'lights', 'actions',
                      'worlds', 'curves', 'images'):
        coll = getattr(bpy.data, coll_name, None)
        if coll is None:
            continue
        for d in list(coll):
            try:
                coll.remove(d)
            except Exception:
                pass
    sc = _setup_scene()
    sc.frame_start = 1
    sc.frame_end = 14
    mats = make_materials()
    t0 = time.perf_counter()
    s = build_scene(mats, outline_thick if outline else 0.0)
    arm = s['arm']
    # actions walk_v3 / attack_v3
    arm.animation_data_create()
    acts = {}
    for action, n in LIVE_ACTIONS:
        act = bpy.data.actions.new(f'{action}_v4')
        arm.animation_data.action = act
        for k in range(n):
            f = k + 1
            pose = walk_pose(k) if action == 'walk' else attack_pose(k)
            for bone, rot in pose['bones'].items():
                if bone in arm.pose.bones:
                    set_bone_rot(arm, bone, rot)
                    arm.pose.bones[bone].keyframe_insert('rotation_quaternion', frame=f)
        act.use_fake_user = True
        acts[f'{action}_v3'] = act
    # axe keys for dir0 (held grip on walk/held attack frames, airborne trajectory on attack toss)
    traj_path = TRAJ_PATH
    if not traj_path.exists():
        traj_path = Path.home() / 'source/iwd2r-hd-pack/pipeline/experiments/sprite-anim-study-trajectory.json'
    traj = json.loads(traj_path.read_text()) if traj_path.exists() else {'actions': {'walk': {'dirs': [{'frames': []} for _ in range(9)]}, 'attack': {'dirs': [{'frames': []} for _ in range(9)]}}}
    align = {}
    apath = Path(align_json).expanduser() if align_json else (Path.home() / 'hd-exp/sprite-pilot/blender-3d-v3/alignment.json')
    if apath.exists():
        try:
            raw = json.loads(apath.read_text())
            for k, v in raw.items():
                align[int(k)] = {'scale': float(v.get('scale', 1.0)),
                                 'shift_x': float(v.get('shift_x', 0.0)),
                                 'shift_y': float(v.get('shift_y', 0.0))}
        except Exception:
            align = {}
    axe_obj = s['axe_obj']
    axe_obj.rotation_mode = 'QUATERNION'
    axe_acts = {}
    for action, n in LIVE_ACTIONS:
        aact = bpy.data.actions.new(f'{action}_axe_dir0_v3')
        aact.use_fake_user = True
        axe_obj.animation_data_create()
        axe_obj.animation_data.action = aact
        prev_q = None
        for k in range(n):
            loc, q = pose_live_frame(s, traj, action, 0, k, align=align)
            if prev_q is not None and q.dot(prev_q) < 0:
                q.negate()
            prev_q = q
            axe_obj.location = loc
            axe_obj.rotation_quaternion = q
            axe_obj.keyframe_insert('location', frame=k + 1)
            axe_obj.keyframe_insert('rotation_quaternion', frame=k + 1)
        axe_acts[action] = aact
    axe_obj.animation_data.action = axe_acts['attack']
    # default: attack_v3 active at frame 1 (guard stance) so the viewport shows the character
    pose_live_frame(s, traj, 'attack', 0, 0, align=align)
    # put the 3D viewport into a close 3/4 front perspective view with clean
    # material-preview shading so the owner can inspect the model in the window
    try:
        from mathutils import Vector as _V
        for area in bpy.context.screen.areas:
            if area.type == 'VIEW_3D':
                for space in area.spaces:
                    if space.type == 'VIEW_3D':
                        rv = space.region_3d
                        target = _V((0.0, 0.0, 0.98))
                        pos = _V((1.55, -3.10, 1.35))
                        dvec = (target - pos).normalized()
                        rv.view_perspective = 'PERSP'
                        rv.view_location = target
                        rv.view_distance = (pos - target).length
                        rv.view_rotation = dvec.to_track_quat('-Z', 'Y')
                        space.overlay.show_overlays = False
                        space.shading.type = 'MATERIAL'
                        space.shading.use_scene_world = False
                        space.shading.use_scene_lights = False
    except Exception:
        pass
    bpy.context.view_layer.update()
    dt = time.perf_counter() - t0
    verts = sum(len(v[0].verts) for v in s['parts_built'].values())
    return (f'v3 scene built in {dt:.2f}s: {len(s["parts_built"])} body parts + axe, '
            f'body verts {verts}, axe verts {len(s["axe_obj"].data.vertices)}, '
            f'actions {[a.name for a in bpy.data.actions if not a.name.startswith("walk_axe") and not a.name.startswith("attack_axe")]}')


# ---------------------------------------------------------------- main (headless)
def main():
    argv = sys.argv
    if '--' in argv:
        argv = argv[argv.index('--') + 1:]
    else:
        argv = []
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=str(Path.home() / 'hd-exp/sprite-pilot/blender-3d-v3/renders'))
    ap.add_argument('--bodyonly-out', default='')
    ap.add_argument('--shadow-out', default='')
    ap.add_argument('--align-json', default='')
    ap.add_argument('--meta', default=str(Path.home() / 'hd-exp/sprite-pilot/blender-3d-v3/render_meta.json'))
    ap.add_argument('--dirs', default='all')
    ap.add_argument('--actions', default='walk,attack')
    ap.add_argument('--res', type=int, default=RES)
    ap.add_argument('--outline', type=int, default=1)
    ap.add_argument('--outline-thick', type=float, default=0.008)
    ap.add_argument('--cavity', type=int, default=0)
    ap.add_argument('--skip-full', action='store_true')
    ap.add_argument('--skip-bodyonly', action='store_true')
    ap.add_argument('--frame-list', default='')
    ap.add_argument('--pose-offsets-json', default='')
    ap.add_argument('--traj', default='')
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

    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    sc = _setup_scene()
    if args.cavity:
        try:
            sc.eevee.use_raytracing = True
            sc.eevee.ray_tracing_method = 'SCREEN'
            sc.eevee.use_fast_gi = True
            sc.eevee.fast_gi_method = 'AMBIENT_OCCLUSION_ONLY'
            sc.eevee.fast_gi_distance = 0.18
        except Exception:
            pass
    mats = make_materials()
    outline_thick = args.outline_thick if args.outline else 0.0
    s = build_scene(mats, outline_thick)
    if args.res != RES:
        sc.render.resolution_x = sc.render.resolution_y = args.res
        s['cam_meta']['res'] = args.res
    traj_path = Path(args.traj).expanduser() if args.traj else TRAJ_PATH
    traj = json.loads(traj_path.read_text())
    t_all = time.perf_counter()
    meta = build_and_render(sc, s['arm'], s['rig_root'], s['parts_built'], s['axe_obj'], s['axe_outline'],
                            s['axe_centroid_local'], s['shadow'], s['cam'], s['cam_meta'], s['cam_right'],
                            s['cam_up'], s['view'], traj, dirs, actions, out_dir,
                            body_out_dir, align, args, only_frames=only_frames,
                            pose_offsets=pose_offsets)
    meta['total_seconds'] = round(time.perf_counter() - t_all, 2)
    meta['traj_path'] = str(traj_path)
    meta['axe_centroid_local'] = list(s['axe_centroid_local'])
    meta['cavity'] = bool(args.cavity)
    meta_path = Path(args.meta).expanduser()
    meta_path.parent.mkdir(parents=True, exist_ok=True)
    meta_path.write_text(json.dumps(meta, indent=1))
    print('WROTE', meta_path, 'renders', len(meta['timings']), 'total', meta['total_seconds'])
    print('ANCHOR_PROJECTED', world_to_camera_view(sc, s['cam'], Vector((0, 0, 0))))


if __name__ == '__main__':
    main()
