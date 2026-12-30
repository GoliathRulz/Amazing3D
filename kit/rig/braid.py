"""rig/braid.py - a built person's ponytail made a single braid (L1450): the hair packs hold loose tails, buns and
messy braids, and no style has the slicked back head with one plaited braid hanging down the back that three faces'
art all show. This keeps the style's cap, takes off its tail, and plaits three strands from the tie down the back,
each a tube that crosses over the middle in turn, kept off the skin, in the hair's own colour. Run inside Blender's
Python (bpy).

    python3 rig/braid.py -- <in.blend> <out.blend> [--length <m>] [--width <m>] [--drop <m>]

--length is how far the braid reaches below its tie (default: the old tail's own length), --width the braid's width
(default: its tail's width, at most BRAID_WIDTH[1]), --drop how far down the back of the head the tie sits below the
old one (a low braid). Flow: the hair's loose parts that reach below the neck bone are its tail; their top is the
tie; the braid's line falls from there, pushed off the body; three strands wind round it; they are joined into the
"hair" object with a material of their own named hair.braid, so rig/hairtone.py tones them with the rest.
Writes out.blend; stops with a plain message when the hair has no tail.

Works with: rig/human.py (builds the style it starts from), tools/facemake.py (the hair pick), rig/hairtone.py,
rig/hair.py (strand_texture).
"""

import math
import os
import sys

import bpy
import numpy as np
from mathutils.bvhtree import BVHTree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hair import strand_texture

STEP = 0.008
SIDES = 8
BRAID_WIDTH = (0.03, 0.06)
CROSS = 1.6
GAP = 0.012
TAIL_BELOW = 0.02
TIP = 0.12
GRAVITY = 0.25
BRAID_MATERIAL = 'hair.braid'
OPAQUE = 3.0


def args():
    """The blends in and out, and the options."""
    a = sys.argv[sys.argv.index('--') + 1 :]
    opt = {'--length': None, '--width': None, '--drop': 0.0}
    for k in opt:
        if k in a:
            opt[k] = float(a[a.index(k) + 1])
    return a[0], a[1], opt


def loose_parts(me):
    """Each loose part of a mesh, as a list of its vertex indices."""
    nb = [[] for _ in me.vertices]
    for e in me.edges:
        a, b = e.vertices
        nb[a].append(b)
        nb[b].append(a)
    seen, parts = np.zeros(len(me.vertices), bool), []
    for v in range(len(me.vertices)):
        if seen[v]:
            continue
        seen[v], stack, part = True, [v], []
        while stack:
            x = stack.pop()
            part.append(x)
            for o in nb[x]:
                if not seen[o]:
                    seen[o] = True
                    stack.append(o)
        parts.append(part)
    return parts


def find_tail(hair, arm):
    """The hair's tail (its vertices that hang below the neck bone's root), the tie point and the tail's own length
    and width."""
    V = np.array([hair.matrix_world @ v.co for v in hair.data.vertices])
    neck_z = (arm.matrix_world @ arm.data.bones['neck'].head_local).z
    tail = [i for p in loose_parts(hair.data) if V[p, 2].min() < neck_z - TAIL_BELOW for i in p]
    if not tail:
        sys.exit('braid: the hair has no tail below its head to plait')
    T = V[tail]
    top = T[T[:, 2] > T[:, 2].max() - 0.02]
    tie = top.mean(0)
    mid = T[np.abs(T[:, 2] - (tie[2] + T[:, 2].min()) / 2) < 0.02]
    width = float(np.ptp(mid[:, 0])) if len(mid) else BRAID_WIDTH[0]
    return tail, tie, float(tie[2] - T[:, 2].min()), width


def drop_tail(hair, tail):
    """Takes the tail's vertices off the hair."""
    import bmesh

    bm = bmesh.new()
    bm.from_mesh(hair.data)
    bm.verts.ensure_lookup_table()
    bmesh.ops.delete(bm, geom=[bm.verts[i] for i in tail], context='VERTS')
    bm.to_mesh(hair.data)
    bm.free()


def body_tree(body):
    """The body's surface as a tree for nearest-point questions, in world space."""
    dg = bpy.context.evaluated_depsgraph_get()
    ev = body.evaluated_get(dg)
    me = ev.to_mesh()
    V = [body.matrix_world @ v.co for v in me.vertices]
    F = [tuple(p.vertices) for p in me.polygons]
    ev.to_mesh_clear()
    return BVHTree.FromPolygons(V, F)


def off_skin(tree, p, keep):
    """p pushed out from the skin to at least keep metres off it."""
    from mathutils import Vector

    hit = tree.find_nearest(Vector(p))
    if hit[0] is None:
        return p
    q, n = np.array(hit[0]), np.array(hit[1])
    d = float(np.dot(p - q, n))
    return p + n * (keep - d) if d < keep else p


def braid_line(tree, tie, length, keep):
    """The braid's middle line from the tie down, falling with gravity and kept off the skin."""
    d = np.array([0.0, 0.15, -1.0])
    d /= np.linalg.norm(d)
    pts = [np.asarray(tie, float)]
    for _ in range(max(2, int(length / STEP))):
        d = d * (1 - GRAVITY) + np.array([0.0, 0.0, -1.0]) * GRAVITY
        d /= np.linalg.norm(d)
        p = off_skin(tree, pts[-1] + d * STEP, keep)
        step = p - pts[-1]
        d = step / max(np.linalg.norm(step), 1e-9)
        pts.append(pts[-1] + d * STEP)
    return np.array(pts)


def frames(line):
    """Each line point's tangent, its outward side (away from the body, toward +y) and its across side."""
    T = np.gradient(line, axis=0)
    T /= np.linalg.norm(T, axis=1)[:, None]
    back = np.array([0.0, 1.0, 0.0])
    N = back - T * (T @ back)[:, None]
    N /= np.maximum(np.linalg.norm(N, axis=1), 1e-9)[:, None]
    return T, N, np.cross(T, N)


def strand_path(line, width, k):
    """Strand k's middle line and radius at each point: it swings across the braid and in and out over the middle,
    a third of a turn behind the strand before it, and gathers to a tuft at the end."""
    T, N, B = frames(line)
    s = np.arange(len(line)) * STEP
    t = 2 * math.pi * s / (CROSS * width) + 2 * math.pi * k / 3
    share = s / max(s[-1], 1e-9)
    gather = np.clip((1 - share) / TIP, 0, 1)
    across = 0.33 * width * np.sin(t) * gather
    depth = 0.12 * width * np.sin(2 * t) * gather
    P = line + B * across[:, None] + N * depth[:, None]
    r = 0.32 * width * (0.8 + 0.2 * np.cos(2 * t)) * (1 - 0.35 * share)
    return P, r, T


def tube(P, r, T):
    """A tube round a path: its vertices, quads and uvs (u round it, v along it from 1 at the root: a picture's
    top row is v 1 in Blender, and rig/hair.py's strand picture has its root there)."""
    up = np.array([0.0, 0.0, 1.0])
    V, F, UV = [], [], []
    for i, (p, rad, tg) in enumerate(zip(P, r, T)):
        a = np.cross(tg, up)
        a = a / np.linalg.norm(a) if np.linalg.norm(a) > 1e-6 else np.array([1.0, 0.0, 0.0])
        b = np.cross(tg, a)
        for j in range(SIDES):
            ang = 2 * math.pi * j / SIDES
            V.append(p + rad * (math.cos(ang) * a + math.sin(ang) * b))
        if i:
            o = (i - 1) * SIDES
            F += [(o + j, o + (j + 1) % SIDES, o + SIDES + (j + 1) % SIDES, o + SIDES + j) for j in range(SIDES)]
    for f in F:
        UV.append([((f[c] % SIDES) / SIDES, 1 - (f[c] // SIDES) / max(len(P) - 1, 1)) for c in range(4)])
    return V, F, UV


def hair_colours(hair):
    """The hair picture's root, tip and shine colours (0 to 255): the median of its opaque pixels up to the 65th, 85th
    and 98th lightness percentile (a pack's picture has dark shading painted in)."""
    for mat in hair.data.materials:
        for n in mat.node_tree.nodes if mat and mat.node_tree else []:
            if n.type == 'TEX_IMAGE' and n.image:
                px = np.empty(len(n.image.pixels), np.float32)
                n.image.pixels.foreach_get(px)
                px = px.reshape(-1, 4)
                rgb = px[px[:, 3] > 0.5, :3] * 255
                lum = rgb.mean(1)
                return [np.median(rgb[lum <= np.percentile(lum, q[0])], 0).tolist() for q in ((65,), (85,), (98,))]
    return [92, 52, 30], [125, 70, 40], [200, 130, 90]


def thicken(path):
    """The strand picture made near solid (OPAQUE of its strands' alpha): a plaited strand is packed tight, and a
    tube of loose strands showed the far side through."""
    from PIL import Image

    im = np.asarray(Image.open(path)).astype(np.float32)
    im[..., 3] = np.clip(im[..., 3] * OPAQUE, 0, 255)
    Image.fromarray(im.astype(np.uint8), 'RGBA').save(path)


def braid_material(hair, out):
    """A material of the braid's own: strands in the hair's colours, see-through between them."""
    root, tip, shine = hair_colours(hair)
    path = os.path.join(os.path.dirname(os.path.abspath(out)), 'braid-strands.png')
    strand_texture(path, root, tip, shine, 7, root_shade=0.15)
    thicken(path)
    mat = bpy.data.materials.new(BRAID_MATERIAL)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes['Principled BSDF']
    tex = nt.nodes.new('ShaderNodeTexImage')
    tex.image = bpy.data.images.load(path)
    tex.image.pack()
    nt.links.new(tex.outputs['Color'], bsdf.inputs['Base Color'])
    nt.links.new(tex.outputs['Alpha'], bsdf.inputs['Alpha'])
    if hasattr(mat, 'surface_render_method'):
        mat.surface_render_method = 'DITHERED'
    return mat


def braid_object(strands, hair, arm, out):
    """The three strands as one mesh, weighted to the head at the tie and to the neck below the neck bone."""
    V, F, UV = [], [], []
    for sv, sf, su in strands:
        o = len(V)
        V += sv
        F += [tuple(i + o for i in f) for f in sf]
        UV += su
    me = bpy.data.meshes.new('braid')
    me.from_pydata([tuple(v) for v in V], [], F)
    uvl = me.uv_layers.new(name=hair.data.uv_layers.active.name)
    for poly, uv in zip(me.polygons, UV):
        for li, c in zip(poly.loop_indices, uv):
            uvl.data[li].uv = c
    me.materials.append(braid_material(hair, out))
    ob = bpy.data.objects.new('braid', me)
    bpy.context.scene.collection.objects.link(ob)
    neck_z = (arm.matrix_world @ arm.data.bones['neck'].head_local).z
    head_z = (arm.matrix_world @ arm.data.bones['head'].head_local).z
    gh, gn = ob.vertex_groups.new(name='head'), ob.vertex_groups.new(name='neck')
    for i, v in enumerate(V):
        w = float(np.clip((v[2] - neck_z) / max(head_z - neck_z, 1e-6), 0, 1))
        gh.add([i], w, 'REPLACE')
        gn.add([i], 1 - w, 'REPLACE')
    return ob


def join(hair, ob):
    """The braid joined into the hair object."""
    bpy.ops.object.select_all(action='DESELECT')
    ob.select_set(True)
    hair.select_set(True)
    bpy.context.view_layer.objects.active = hair
    bpy.ops.object.join()


def main():
    """Opens the blend, plaits the braid and saves it."""
    src, out, opt = args()
    bpy.ops.wm.open_mainfile(filepath=src)
    hair, body = bpy.data.objects['hair'], bpy.data.objects['body']
    arm = hair.parent if hair.parent and hair.parent.type == 'ARMATURE' else None
    if arm is None:
        sys.exit('braid: the hair is not on a skeleton')
    tail, tie, length, width = find_tail(hair, arm)
    width = float(np.clip(opt['--width'] or width, *BRAID_WIDTH))
    length = opt['--length'] or length
    tie = tie - np.array([0.0, 0.0, opt['--drop']])
    drop_tail(hair, tail)
    line = braid_line(body_tree(body), tie, length, width / 2 + GAP)
    strands = [tube(*strand_path(line, width, k)) for k in range(3)]
    join(hair, braid_object(strands, hair, arm, out))
    print('braid: %d points, %.2f m long, %.3f m wide, tie at %s' % (len(line), length, width, np.round(tie, 3)))
    bpy.ops.wm.save_as_mainfile(filepath=out)


main()
