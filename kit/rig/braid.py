"""rig/braid.py - a built person's ponytail made a single braid (L1450, L1451): the hair packs hold loose tails, buns
and messy braids, and no style has the slicked back head with one plaited braid hanging down the back that three
faces' art all show. This keeps the style's cap, takes off its tail, pulls the back of the cap down to the art's tie,
and plaits three strands from there down the back, each fat and flat, crossing over the middle in turn and touching
its neighbours, narrowing toward a band near the end and a loose tuft below it, kept off the skin, in the hair's own
colours. Run inside Blender's Python (bpy).

    python3 rig/braid.py -- <in.blend> <out.blend> [--fit <fit.json>] [--tie <h>] [--length <h>] [--width <h>]

h is the face's height from the eye line to the chin, read from the body through fit.json's MediaPipe points 33,
263 and 152 (without --fit, h is H_DEFAULT metres and the eye line the old tie). --tie is how far below the eye line
the braid is tied (the art's nape, L1451: a tie left at the ponytail's own height sat .7 h above the eye line where
the art's sat .44 h below it), --length how far it reaches below the tie, --width its width at the tie; facemake reads
all three from the art's side hair (BRAID_DEFAULT when it cannot). Flow: the hair's loose parts that reach below the
neck bone are its tail; their top is the old tie; the tail goes, and the cap and the old tie's knot are pulled down
to the new tie, fading with distance and kept on the skin, so no stub and no bare patch are left; the cap's dark
blotches are evened; the braid's line falls from the tie, lying on the body; three strands wind round it, two
bands and a tuft finish it; they are joined into the "hair" object with materials of their own, the strands' named
hair.braid so rig/hairtone.py tones them with the rest. Writes out.blend; stops with a plain message when the hair
has no tail.

Works with: rig/human.py (builds the style it starts from), tools/facemake.py (the hair pick, braid_from_art),
rig/hairtone.py, rig/hair.py (strand_texture).
"""

import json
import math
import os
import sys

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hair import strand_texture

STEP = 0.006
SIDES = 10
H_DEFAULT = 0.087
BRAID_DEFAULT = {'tie': 0.44, 'length': 2.9, 'width': 0.47}
CROSS = 3.0
STRAND_ACROSS, STRAND_DEPTH = 0.36, 0.24
SWING, LIFT = 0.27, 0.10
NARROW = 0.5
GAP = 0.004
TAIL_BELOW = 0.02
BAND_AT = 0.82
BAND_LONG = 0.010
TIE_UP = 2
BAND_SIZE = 0.85
TUFT_LOCKS, TUFT_SPREAD = 14, 0.35
PULL_REACH = 0.07
PULL_ABOVE = 0.03
CAP_KEEP = 0.007
EVEN = 0.6
FALL = 0.5
BRAID_MATERIAL = 'hair.braid'
BAND_MATERIAL = 'braid-band'
OPAQUE = 3.0


def args():
    """The blends in and out, and the options."""
    a = sys.argv[sys.argv.index('--') + 1 :]
    opt = {'--fit': None, '--tie': None, '--length': None, '--width': None}
    for k in opt:
        if k in a:
            v = a[a.index(k) + 1]
            opt[k] = v if k == '--fit' else float(v)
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
    """The hair's tail (its vertices that hang below the neck bone's root) and the old tie point at its top."""
    V = np.array([hair.matrix_world @ v.co for v in hair.data.vertices])
    neck_z = (arm.matrix_world @ arm.data.bones['neck'].head_local).z
    tail = [i for p in loose_parts(hair.data) if V[p, 2].min() < neck_z - TAIL_BELOW for i in p]
    if not tail:
        sys.exit('braid: the hair has no tail below its head to plait')
    T = V[tail]
    return tail, T[T[:, 2] > T[:, 2].max() - 0.02].mean(0)


def face_scale(body, fit, old_tie):
    """The eye line's height and h (eye line to chin, metres) from the body's points that fit.json names."""
    if not fit:
        return float(old_tie[2]), H_DEFAULT
    idx = json.load(open(fit))['idx']
    V = body.data.vertices
    z = {k: (body.matrix_world @ V[idx[k]].co).z for k in (33, 263, 152)}
    eye = (z[33] + z[263]) / 2
    return float(eye), float(max(eye - z[152], 0.03))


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
    hit = tree.find_nearest(Vector(p))
    if hit[0] is None:
        return p
    q, n = np.array(hit[0]), np.array(hit[1])
    d = float(np.dot(p - q, n))
    return p + n * (keep - d) if d < keep else p


def new_tie(tree, old, z, keep):
    """The tie at height z behind the head: straight down from the old tie, then laid on the skin keep metres off."""
    p = np.array([old[0], old[1], z])
    hit = tree.find_nearest(Vector(p))
    if hit[0] is None:
        return p
    return np.array(hit[0]) + np.array(hit[1]) * keep


def pull_cap(hair, tree, old, tie):
    """The cap and the old tie's knot pulled toward the new tie (L1451): each point near the old tie by the tie's
    move, fading to nothing PULL_REACH past the move's own length from it and PULL_ABOVE above it, and kept on the
    skin, so the cap's hair lines run to the new tie and nothing is left standing at the old one."""
    move = tie - old
    reach = float(np.linalg.norm(move)) + PULL_REACH
    mw, inv = hair.matrix_world, hair.matrix_world.to_3x3().inverted()
    keys = hair.data.shape_keys.key_blocks if hair.data.shape_keys else []
    moved = 0
    for v in hair.data.vertices:
        p = np.array(mw @ v.co)
        d = float(np.linalg.norm(p - old))
        if d >= reach or p[2] > old[2] + PULL_ABOVE:
            continue
        t = (1 - d / reach) * float(np.clip((old[2] + PULL_ABOVE - p[2]) / PULL_ABOVE, 0, 1))
        step = inv @ Vector(off_skin(tree, p + move * (t * t * (3 - 2 * t)), CAP_KEEP) - p)
        v.co += step
        for k in keys:
            k.data[v.index].co += step
        moved += 1
    return moved


def even_cap(hair):
    """The hair pictures' dark blotches lifted toward their middle lightness (L1451): a pack's cap had dark patches
    painted between the light, read as grey patches on the finished head."""
    for mat in hair.data.materials:
        for n in mat.node_tree.nodes if mat and mat.node_tree else []:
            if n.type != 'TEX_IMAGE' or not n.image:
                continue
            px = np.empty(len(n.image.pixels), np.float32)
            n.image.pixels.foreach_get(px)
            px = px.reshape(-1, 4)
            lum = px[:, :3].mean(1)
            seen = px[:, 3] > 0.5
            mid = float(np.median(lum[seen])) if seen.any() else 0.5
            gain = np.clip(mid / np.maximum(lum, 1e-3), 1.0, 3.0) ** EVEN
            px[:, :3] = np.clip(px[:, :3] * gain[:, None], 0, 1)
            n.image.pixels.foreach_set(px.ravel())
            n.image.pack()


def hug(tree, p, keep):
    """p laid on the skin, keep metres off it, wherever it hangs (L1451: a line only pushed off the skin hung clear of
    the neck, where the art's braid lies on the nape and the back)."""
    hit = tree.find_nearest(Vector(p))
    return p if hit[0] is None else np.array(hit[0]) + np.array(hit[1]) * keep


def braid_line(tree, tie, length, keep):
    """The braid's middle line from the tie down, lying on the skin and never climbing: each step goes at least
    FALL of a step down (a line laid on the skin each step without it curled round under the skull into a bun)."""
    pts, run = [np.asarray(tie, float)], 0.0
    while run < length and len(pts) < 4 * length / STEP:
        p = hug(tree, pts[-1] + np.array([0.0, 0.0, -STEP]), keep)
        p[2] = min(p[2], pts[-1][2] - FALL * STEP)
        p[0] = pts[0][0]
        step = p - pts[-1]
        pts.append(pts[-1] + step / max(np.linalg.norm(step), 1e-9) * STEP)
        run += STEP
    return np.array(pts)


def frames(line):
    """Each line point's tangent, its outward side (away from the body, toward +y) and its across side."""
    T = np.gradient(line, axis=0)
    T /= np.linalg.norm(T, axis=1)[:, None]
    back = np.array([0.0, 1.0, 0.0])
    N = back - T * (T @ back)[:, None]
    N /= np.maximum(np.linalg.norm(N, axis=1), 1e-9)[:, None]
    return T, N, np.cross(T, N)


def strand_path(line, W, k):
    """Strand k's middle line, its half sizes across and in depth, and its frames: it swings across the braid and in
    and out over the middle, a third of a turn behind the strand before it, fat and flat enough to touch its
    neighbours (L1451: thin round cords left see-through gaps)."""
    T, N, B = frames(line)
    s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))])
    t = np.cumsum(np.concatenate([[0.0], np.diff(s) * 2 * math.pi / (CROSS * W[1:])])) + 2 * math.pi * k / 3
    P = line + B * (SWING * W * np.sin(t))[:, None] + N * (LIFT * W * np.sin(2 * t))[:, None]
    lobe = 0.85 + 0.15 * np.cos(2 * t)
    return P, (STRAND_ACROSS * W * lobe, STRAND_DEPTH * W * lobe), (T, N, B)


def tube(P, size, axes, v_span=(1.0, 0.0)):
    """A tube round a path with an oval section: its vertices, quads and uvs (u round it, v along it from v_span[0]
    at the root: a picture's top row is v 1 in Blender, and rig/hair.py's strand picture has its root there)."""
    ra, rd = size
    _, N, B = axes
    V, F, UV = [], [], []
    for i, p in enumerate(P):
        for j in range(SIDES):
            ang = 2 * math.pi * j / SIDES
            V.append(p + ra[i] * math.cos(ang) * B[i] + rd[i] * math.sin(ang) * N[i])
        if i:
            o = (i - 1) * SIDES
            F += [(o + j, o + (j + 1) % SIDES, o + SIDES + (j + 1) % SIDES, o + SIDES + j) for j in range(SIDES)]
    v0, v1 = v_span
    for f in F:
        UV.append([((f[c] % SIDES) / SIDES, v0 + (v1 - v0) * (f[c] // SIDES) / max(len(P) - 1, 1)) for c in range(4)])
    return V, F, UV


def band(line, W, at):
    """A band round the braid at point index at: a short fat ring just wider than the strands."""
    n = max(2, int(BAND_LONG / STEP) + 1)
    seg = line[at : at + n] if len(line[at : at + n]) >= 2 else line[-2:]
    r = np.full(len(seg), BAND_SIZE * (SWING + STRAND_ACROSS) * W[min(at, len(W) - 1)])
    return tube(seg, (r, r * (STRAND_DEPTH + LIFT) / (SWING + STRAND_ACROSS)), frames(seg))


def tuft(line, W, at, rng):
    """The loose tuft below the end band: thin locks fanning a little from the line, tapering to points."""
    seg = line[at:]
    if len(seg) < 3:
        return []
    T, N, B = frames(seg)
    w0 = W[min(at, len(W) - 1)]
    grow = np.linspace(0, 1, len(seg))[:, None]
    r = np.linspace(0.12, 0.01, len(seg)) * w0
    locks = []
    for _ in range(TUFT_LOCKS):
        a, spread = rng.uniform(0, 2 * math.pi), rng.uniform(0.2, 1.0) * TUFT_SPREAD
        off = (math.cos(a) * B + math.sin(a) * N) * 0.5 * w0
        locks.append(tube(seg + off * (0.6 + grow * spread * 4), (r, r), (T, N, B), (0.55, 0.0)))
    return locks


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


def image_material(name, path):
    """A material reading its colour and alpha from one packed picture."""
    mat = bpy.data.materials.new(name)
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


def braid_materials(hair, out):
    """The strands' material (strands in the hair's colours) and the bands' (a plain dark tie in the hair's root
    colour)."""
    root, tip, shine = hair_colours(hair)
    path = os.path.join(os.path.dirname(os.path.abspath(out)), 'braid-strands.png')
    strand_texture(path, root, tip, shine, 7, root_shade=0.15)
    thicken(path)
    tie = bpy.data.materials.new(BAND_MATERIAL)
    tie.use_nodes = True
    tie.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value = [c / 255 * 0.35 for c in root] + [1]
    return image_material(BRAID_MATERIAL, path), tie


def braid_mesh(pieces, hair, out):
    """The strands, bands and tuft as one mesh, each face with its piece's material slot."""
    V, F, UV, M = [], [], [], []
    for (pv, pf, pu), slot in pieces:
        o = len(V)
        V += pv
        F += [tuple(i + o for i in f) for f in pf]
        UV += pu
        M += [slot] * len(pf)
    me = bpy.data.meshes.new('braid')
    me.from_pydata([tuple(v) for v in V], [], F)
    uvl = me.uv_layers.new(name=hair.data.uv_layers.active.name)
    for poly, uv, m in zip(me.polygons, UV, M):
        poly.material_index = m
        for li, c in zip(poly.loop_indices, uv):
            uvl.data[li].uv = c
    for mat in braid_materials(hair, out):
        me.materials.append(mat)
    return me, V


def braid_object(pieces, hair, arm, out):
    """The braid's object, weighted to the head at the tie and to the neck below the neck bone."""
    me, V = braid_mesh(pieces, hair, out)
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


def plait(line, width):
    """The braid's pieces down its line, each with its material slot (0 strands, 1 bands): three strands narrowing to
    the end band, a band at the tie and one at the end, and the tuft below."""
    end = max(2, int(len(line) * BAND_AT))
    W = np.concatenate([width * (1 - (1 - NARROW) * np.linspace(0, 1, end)), np.full(len(line) - end, width * NARROW)])
    pieces = [(tube(*strand_path(line[: end + 1], W[: end + 1], k)), 0) for k in range(3)]
    up = line[0] + (line[0] - line[1]) * np.arange(TIE_UP, 0, -1)[:, None]
    pieces += [(band(np.vstack([up, line]), np.concatenate([np.full(TIE_UP, W[0]), W]), 0), 1)]
    pieces += [(band(line, W, end - 1), 1)]
    return pieces + [(lock, 0) for lock in tuft(line, W, end, np.random.default_rng(5))]


def main():
    """Opens the blend, plaits the braid and saves it."""
    src, out, opt = args()
    bpy.ops.wm.open_mainfile(filepath=src)
    hair, body = bpy.data.objects['hair'], bpy.data.objects['body']
    arm = hair.parent if hair.parent and hair.parent.type == 'ARMATURE' else None
    if arm is None:
        sys.exit('braid: the hair is not on a skeleton')
    tail, old = find_tail(hair, arm)
    eye, h = face_scale(body, opt['--fit'], old)
    size = {k: (opt['--' + k] if opt['--' + k] is not None else v) * h for k, v in BRAID_DEFAULT.items()}
    tree = body_tree(body)
    tie = new_tie(tree, old, eye - size['tie'], size['width'] * STRAND_DEPTH + GAP)
    drop_tail(hair, tail)
    moved = pull_cap(hair, tree, old, tie)
    even_cap(hair)
    line = braid_line(tree, tie, size['length'], size['width'] * (STRAND_DEPTH + LIFT) + GAP)
    join(hair, braid_object(plait(line, size['width']), hair, arm, out))
    print(
        'braid: tie %.3f m below the eye line (h %.3f), %.3f m long, %.3f m wide, %d cap points pulled'
        % (eye - tie[2], h, size['length'], size['width'], moved)
    )
    bpy.ops.wm.save_as_mainfile(filepath=out)


main()
