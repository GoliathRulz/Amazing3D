"""Ponytail: a hair tail built from a centre line, skinned to the head bone and painted with strands (L1188).

A front painting cannot show a ponytail that hangs behind the head, so the shape run made from it has none; the side
and back paintings do show it. This tool builds the tail as its own part: a smooth tube through the centre line given
in a spec (x y z radius per point, metres, -y forward), flattened side to side by `flat`, with shallow strand grooves
(`groove`), its own UV map and a strand texture in the hair colour (a flat-colour part fails S140), weighted whole to
the head bone so it turns with the head.

Usage: blender --background --python tools/ponytail.py -- in.blend out.blend spec.json
spec.json: {"line": [[x, y, z, r], ...], "colour": [r, g, b] (linear), "flat": 1.35, "groove": 0.15, "bone": "head"}

Flow: open the blend, run a Catmull-Rom line through the points, build rings round it, give the tube UVs and a strand
texture, weight it to the bone, parent it to the skeleton with an Armature modifier, save out.blend.
Works with: rig/export.py (exports it with the body), tools/glbcheck.mjs (S140 reads its texture), moveclash.
"""

import json
import math
import os
import sys
import tempfile

import numpy as np

SIDES = 20
STEPS = 8
TEX_H, TEX_W = 512, 160


def catmull(p0, p1, p2, p3, t):
    """Point at t (0..1) on the Catmull-Rom curve between p1 and p2."""
    return 0.5 * (
        (2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t + (-p0 + 3 * p1 - 3 * p2 + p3) * t**3
    )


def centre_line(spec, Vector):
    """The smooth centre line and its radius at each point, from the spec's points."""
    pts = [Vector(p[:3]) for p in spec['line']]
    rs = [p[3] for p in spec['line']]
    P = [pts[0]] + pts + [pts[-1]]
    L, R = [], []
    for i in range(1, len(P) - 2):
        for k in range(STEPS):
            t = k / STEPS
            L.append(catmull(P[i - 1], P[i], P[i + 1], P[i + 2], t))
            R.append(rs[i - 1] + (rs[i] - rs[i - 1]) * t)
    L.append(pts[-1])
    R.append(rs[-1])
    return L, R


def strand_texture(colour):
    """Write a strand texture in the given linear hair colour to a temporary PNG and return its path."""
    from PIL import Image

    rng = np.random.default_rng(7)
    col = np.array(colour)
    cols = np.repeat(rng.uniform(0.55, 1.6, TEX_W // 4), 4)[:TEX_W]
    rows = 1 + 0.15 * np.sin(np.linspace(0, 40, TEX_H))[:, None]
    lit = np.clip(cols[None, :] * rows * (1 + 0.1 * rng.standard_normal((TEX_H, TEX_W))), 0.3, 2.2)
    lin = np.clip(col[None, None, :] * lit[..., None], 0, 1)
    srgb = np.where(lin <= 0.0031308, 12.92 * lin, 1.055 * np.power(lin, 1 / 2.4) - 0.055)
    fn = os.path.join(tempfile.mkdtemp(), 'ponytail_hair.png')
    Image.fromarray((srgb * 255).astype(np.uint8)).save(fn)
    return fn


def build(bpy, bmesh, Vector, spec):
    """Build the tube mesh with UVs from the spec; returns the new mesh."""
    L, R = centre_line(spec, Vector)
    flat, groove = spec.get('flat', 0.8), spec.get('groove', 0.12)
    bm = bmesh.new()
    rings = []
    for i, c in enumerate(L):
        d = (L[min(i + 1, len(L) - 1)] - L[max(i - 1, 0)]).normalized()
        up = d.cross(Vector((1, 0, 0))).normalized()
        side = up.cross(d).normalized()
        ring = []
        for j in range(SIDES):
            th = 2 * math.pi * j / SIDES
            g = 1 - groove * (0.5 + 0.5 * math.cos(5 * th + i * 0.35))
            ring.append(bm.verts.new(c + R[i] * g * (math.cos(th) * side * flat + math.sin(th) * up)))
        rings.append(ring)
    uv = bm.loops.layers.uv.new('UVMap')
    n = len(rings) - 1
    for i in range(n):
        for j in range(SIDES):
            q = (rings[i][j], rings[i][(j + 1) % SIDES], rings[i + 1][(j + 1) % SIDES], rings[i + 1][j])
            f = bm.faces.new(q)
            for lp, (u, v) in zip(f.loops, ((j, i), (j + 1, i), (j + 1, i + 1), (j, i + 1))):
                lp[uv].uv = (u / SIDES, v / n)
    for ring, v in ((list(reversed(rings[0])), 0.0), (rings[-1], 1.0)):
        f = bm.faces.new(ring)
        for lp in f.loops:
            lp[uv].uv = (0.5, v)
    me = bpy.data.meshes.new('ponytail')
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    return me


def main():
    """Build the ponytail given by the spec on the command line onto the blend and save the result."""
    import bpy
    import bmesh
    from mathutils import Vector

    a = sys.argv[sys.argv.index('--') + 1 :]
    with open(a[2]) as fh:
        spec = json.load(fh)
    bpy.ops.wm.open_mainfile(filepath=a[0])
    sc = bpy.context.scene
    sk = sc.objects['skel']
    me = build(bpy, bmesh, Vector, spec)
    o = bpy.data.objects.new('ponytail', me)
    sc.collection.objects.link(o)
    mt = bpy.data.materials.new('ponytail_mat')
    mt.use_nodes = True
    b = mt.node_tree.nodes['Principled BSDF']
    b.inputs['Roughness'].default_value = 0.6
    im = bpy.data.images.load(strand_texture(spec['colour']))
    im.pack()
    tx = mt.node_tree.nodes.new('ShaderNodeTexImage')
    tx.image = im
    mt.node_tree.links.new(tx.outputs['Color'], b.inputs['Base Color'])
    me.materials.append(mt)
    g = o.vertex_groups.new(name=spec.get('bone', 'head'))
    g.add(list(range(len(me.vertices))), 1.0, 'REPLACE')
    o.parent = sk
    o.modifiers.new('Armature', 'ARMATURE').object = sk
    bpy.ops.wm.save_as_mainfile(filepath=a[1])
    print('ponytail: %d points, %d faces' % (len(me.vertices), len(me.polygons)))


if __name__ == '__main__':
    main()
