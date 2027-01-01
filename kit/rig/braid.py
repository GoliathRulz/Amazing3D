"""rig/braid.py - a built person's ponytail made a single braid (L1450, L1451): the hair packs hold loose tails, buns
and messy braids, and no style has the slicked back head with one plaited braid hanging down the back that three
faces' art all show. This keeps the style's cap, takes off its tail, pulls the back of the cap down to the art's tie,
and plaits three strands from there down the back, each fat and flat, crossing over the middle in turn and touching
its neighbours, narrowing toward a band near the end and a loose tuft below it, kept off the skin, in the hair's own
colours. Run inside Blender's Python (bpy).

    python3 rig/braid.py -- <in.blend> <out.blend> [--fit <fit.json>] [--tie <h>] [--length <h>] [--width <h>]
        [--root r,g,b --tip r,g,b]

h is the face's height from the eye line to the chin, read from the body through fit.json's MediaPipe points 33,
263 and 152 (without --fit, h is H_DEFAULT metres and the eye line the old tie). --tie is how far below the eye line
the braid is tied (the art's nape, L1451: a tie left at the ponytail's own height sat .7 h above the eye line where
the art's sat .44 h below it), --length how far it reaches below the tie, --width its width at the tie; facemake reads
all three from the art's side hair (BRAID_DEFAULT when it cannot); --root and --tip are the art braid's colours at
the tie and at the tip (0 to 255; the hair picture's own without them). Flow: the hair's loose parts that reach below the
neck bone are its tail; their top is the old tie; the tail goes, and the cap and the old tie's knot are pulled down
to the new tie, fading with distance and kept on the skin, so no stub and no bare patch are left; the cap's dark
blotches are evened and, with a fit, the cap is lifted off the skull at the crown and back (L1453); the braid's line falls from the tie, lying on the body; three strands wind round it, two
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
SIDES = 14
H_DEFAULT = 0.087
BRAID_DEFAULT = {'tie': 0.44, 'length': 2.9, 'width': 0.47}
CROSS = 3.0
STRAND_ACROSS, STRAND_DEPTH = 0.42, 0.30
SWING, LIFT = (
    0.36,
    0.12,
)
NARROW = 0.5
GAP = 0.004
KNOT_REACH = 0.04
TAIL_BELOW = 0.02
BAND_AT = 0.82
BAND_LONG = 0.008
TIE_UP = 2
BAND_AIM = 6
BAND_SIZE = 0.6
TUFT_LOCKS, TUFT_SPREAD = 36, 0.12
TUFT_THIN = 0.6
TOP_KEEP = 0.5
TOP_IN = 0.25
PULL_REACH = 0.07
PULL_ABOVE = 0.03
LAY = 0.5
CAP_KEEP = 0.007
EVEN = 0.7
EVEN_GAIN = (0.6, 3.0)
LINE_SMOOTH = 12
FALL = 0.5
BRAID_MATERIAL = 'hair.braid'
BAND_MATERIAL = 'hair.band'
COLOUR_OPTS = ('--root', '--tip', '--band')
GAP_SHADE = 0.8
EMERGE = 1.2
LOBE = (0.75, 0.25)
SOFT = 6
BAND_SHADE = 0.4
GATHER_DEEP = 0.6
GATHER = 1.1
TUFT_LEN = (0.45, 1.0)
VOLUME = 0.12
VOLUME_HOLD = 0.3
VOLUME_FRONT = 0.6
VOLUME_TIE = 0.6


def args():
    """The blends in and out, and the options."""
    a = sys.argv[sys.argv.index('--') + 1 :]
    opt = {
        '--fit': None,
        '--tie': None,
        '--length': None,
        '--width': None,
        '--root': None,
        '--tip': None,
        '--band': None,
    }
    for k in opt:
        if k in a:
            v = a[a.index(k) + 1]
            opt[k] = v if k == '--fit' else [float(c) for c in v.split(',')] if k in COLOUR_OPTS else float(v)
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
    """The hair's tail (its vertices that hang below the neck bone's root) with the old tie's knot (its loose parts
    wholly within KNOT_REACH of the tie), and the old tie point at the tail's top."""
    V = np.array([hair.matrix_world @ v.co for v in hair.data.vertices])
    neck_z = (arm.matrix_world @ arm.data.bones['neck'].head_local).z
    parts = loose_parts(hair.data)
    tail = [i for p in parts if V[p, 2].min() < neck_z - TAIL_BELOW for i in p]
    if not tail:
        sys.exit('braid: the hair has no tail below its head to plait')
    T = V[tail]
    old = T[T[:, 2] > T[:, 2].max() - 0.02].mean(0)
    knot = [i for p in parts if np.linalg.norm(V[p] - old, axis=1).max() < KNOT_REACH for i in p]
    return tail + knot, old


def face_scale(body, fit, old_tie):
    """The eye corners' middle point and h (eye line to chin, metres) from the body's points that fit.json names;
    without a fit, the old tie and H_DEFAULT (and no eye point to lift the cap from)."""
    if not fit:
        return np.asarray(old_tie, float), H_DEFAULT, False
    idx = json.load(open(fit))['idx']
    P = {k: np.array(body.matrix_world @ body.data.vertices[idx[k]].co) for k in (33, 263, 152)}
    eye = (P[33] + P[263]) / 2
    return eye, float(max(eye[2] - P[152][2], 0.03)), True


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
        q = p + move * (t * t * (3 - 2 * t))
        q = hug(tree, q, CAP_KEEP) if t > LAY else off_skin(tree, q, CAP_KEEP)
        step = inv @ Vector(q - p)
        v.co += step
        for k in keys:
            k.data[v.index].co += step
        moved += 1
    return moved


def lift_cap(hair, eye, h, tie):
    """The cap lifted off the skull (L1453): VOLUME h at the crown and back, nothing for VOLUME_HOLD h behind the eye
    corners, then fading in over VOLUME_FRONT h and over VOLUME_TIE h from the tie, every shape key moved too. It
    lifts away from the cap's own middle, a direction that changes smoothly from point to point (L1455: lifted along
    the nearest skin's normal, sheets that met above the ear and at the nape parted, like folded paper)."""
    mw, inv = hair.matrix_world, hair.matrix_world.to_3x3().inverted()
    keys = hair.data.shape_keys.key_blocks if hair.data.shape_keys else []
    P = np.array([mw @ v.co for v in hair.data.vertices])
    top = P[P[:, 2] > tie[2]]
    mid = (top.min(0) + top.max(0)) / 2
    for v, p in zip(hair.data.vertices, P):
        wf = np.clip((p[1] - eye[1] - VOLUME_HOLD * h) / (VOLUME_FRONT * h), 0, 1)
        wt = np.clip(np.linalg.norm(p - tie) / (VOLUME_TIE * h), 0, 1)
        out = p - mid
        if wf * wt == 0 or not out.any():
            continue
        out /= np.linalg.norm(out)
        step = inv @ Vector(out * VOLUME * h * float(wf * wf * (3 - 2 * wf) * wt * wt * (3 - 2 * wt)))
        v.co += step
        for k in keys:
            k.data[v.index].co += step


def even_cap(hair):
    """The hair pictures' blotches taken toward their middle lightness (L1451, L1453: dark lifted and light dimmed):
    a pack's cap had dark patches painted between the light, read as grey patches on the finished head."""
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
            gain = np.clip(mid / np.maximum(lum, 1e-3), *EVEN_GAIN) ** EVEN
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
    P = np.array(pts)
    for _ in range(LINE_SMOOTH):
        P[1:-1] = (P[:-2] + P[1:-1] + P[2:]) / 3
        P[1:] = [off_skin(tree, p, keep) for p in P[1:]]
    return P


def settle_top(tree, line, width, keep):
    """The braid's top laid nearer the head, TOP_KEEP of keep off the skin at the tie and keep EMERGE braid widths
    down, where the strands have parted (L1456: the gathered bundle at full keep stood off the nape as a knob)."""
    s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))])
    e = np.clip(s / (EMERGE * width), 0, 1)
    e = e * e * (3 - 2 * e)
    out = line.copy()
    for i in np.nonzero(e < 1)[0]:
        out[i] = hug(tree, line[i], keep * (TOP_KEEP + (1 - TOP_KEEP) * e[i]))
    return out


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
    neighbours (L1451: thin round cords left see-through gaps), and grows out of one bundle at the tie."""
    T, N, B = frames(line)
    s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))])
    t = np.cumsum(np.concatenate([[0.0], np.diff(s) * 2 * math.pi / (CROSS * W[1:])])) + 2 * math.pi * k / 3
    e = np.clip(s / (EMERGE * W[0]), 0, 1)
    e = e * e * (3 - 2 * e)
    P = line + (B * (SWING * W * np.sin(t))[:, None] + N * (LIFT * W * np.sin(2 * t))[:, None]) * e[:, None]
    lobe = LOBE[0] - LOBE[1] * np.cos(2 * t)
    wide, deep = lobe * e + GATHER * (1 - e), lobe * e + GATHER_DEEP * (1 - e)
    return P, (STRAND_ACROSS * W * wide, STRAND_DEPTH * W * deep), (T, N, B)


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
    """A band round the braid at point index at: a thin round ring gripping the strands, square to the braid's
    run over BAND_AIM points (L1455: square to its own two points, the tie's band stood out from the nape)."""
    n = max(2, int(BAND_LONG / STEP) + 1)
    at = min(at, len(line) - BAND_AIM)
    seg = line[at : at + n]
    axes = [a[:n] for a in frames(np.linspace(line[at], line[at + BAND_AIM - 1], BAND_AIM))]
    r = np.full(len(seg), BAND_SIZE * (SWING + STRAND_ACROSS) * W[min(at, len(W) - 1)])
    return tube(seg, (r, r), axes)


def tuft(line, W, at, rng):
    """The loose tuft below the end band: locks that bulge out from the line and taper together to a point, each
    its own length (L1455: fanned locks all ending at once read as a square-cut brush)."""
    seg = line[at:]
    if len(seg) < 3:
        return []
    T, N, B = frames(seg)
    w0 = W[min(at, len(W) - 1)]
    x = np.linspace(0, 1, len(seg))
    swell = np.sin(math.pi * (0.25 + 0.75 * x))
    r = (0.03 + 0.17 * swell) * w0 * TUFT_THIN
    locks = []
    for _ in range(TUFT_LOCKS):
        a, spread = rng.uniform(0, 2 * math.pi), rng.uniform(0.2, 1.0) * TUFT_SPREAD
        off = (math.cos(a) * B + math.sin(a) * N) * 0.3 * w0
        n = max(3, int(len(seg) * rng.uniform(*TUFT_LEN)))
        path = seg[:n] + off[:n] * (swell[:n, None] * (1 + spread * 4))
        locks.append(tube(path, (r[:n], r[:n]), (T[:n], N[:n], B[:n]), (0.55, 0.0)))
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
    """The strand picture made solid (L1455: a plaited strand is packed tight, and see-through gaps between its hairs
    read as a bundle of wires): the hairs' colour softened across them (SOFT) and the gaps painted GAP_SHADE of each
    row's own colour, so the hair lines are light and dark paint only."""
    from PIL import Image

    from PIL import ImageFilter

    pic = np.asarray(Image.open(path).convert('RGBA')).astype(np.float32) / 255
    a = pic[..., 3:]
    lay = np.concatenate([pic[..., :3] * a, a], -1)
    if SOFT:
        lay = np.asarray(Image.fromarray((lay * 255).astype(np.uint8), 'RGBA').filter(ImageFilter.BoxBlur(SOFT)))
        lay = lay.astype(np.float32) / 255
    cover = lay[..., 3:]
    hairs = lay[..., :3] / np.maximum(cover, 1e-3)
    row = lay[..., :3].sum(1) / np.maximum(cover.sum(1), 1e-3)
    rgb = hairs * cover + row[:, None, :] * GAP_SHADE * (1 - cover)
    out = np.concatenate([rgb, np.ones_like(cover)], -1)
    Image.fromarray((np.clip(out, 0, 1) * 255).astype(np.uint8), 'RGBA').save(path)


def image_material(name, path, solid=False):
    """A material reading its colour, and unless solid its alpha, from one packed picture."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes['Principled BSDF']
    tex = nt.nodes.new('ShaderNodeTexImage')
    tex.image = bpy.data.images.load(path)
    tex.image.pack()
    nt.links.new(tex.outputs['Color'], bsdf.inputs['Base Color'])
    if solid:
        return mat
    nt.links.new(tex.outputs['Alpha'], bsdf.inputs['Alpha'])
    if hasattr(mat, 'surface_render_method'):
        mat.surface_render_method = 'DITHERED'
    return mat


def braid_materials(hair, out, art=None, band_rgb=None):
    """The strands' material (strands in the hair's colours, or the art's own from the tie to the tip, L1453: the
    art's braid fades from mauve at the tie to pink at the tip) and the bands' (a plain tie: band_rgb, 0 to 255, or
    BAND_SHADE of the root colour)."""
    root, tip, shine = hair_colours(hair)
    if art:
        root, tip = art
    path = os.path.join(os.path.dirname(os.path.abspath(out)), 'braid-strands.png')
    strand_texture(path, root, tip, shine, 7, root_shade=0.15)
    thicken(path)
    tie = bpy.data.materials.new(BAND_MATERIAL)
    tie.use_nodes = True
    tie.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value = [
        (c / 255) ** 2.2 for c in (band_rgb or [c * BAND_SHADE for c in root])
    ] + [1]
    return image_material(BRAID_MATERIAL, path, solid=True), tie


def braid_mesh(pieces, hair, made):
    """The strands, bands and tuft as one mesh, each face with its piece's material slot; made is the out blend's
    path (the strand picture is written beside it), the art's root and tip colours or None, and the band colour or None."""
    V, F, UV, M = [], [], [], []
    for (pv, pf, pu), slot in pieces:
        o = len(V)
        V += pv
        F += [tuple(i + o for i in f) for f in pf]
        UV += pu
        M += [slot] * len(pf)
    me = bpy.data.meshes.new('braid')
    me.from_pydata([tuple(v) for v in V], [], F)
    me.polygons.foreach_set('use_smooth', [True] * len(me.polygons))
    uvl = me.uv_layers.new(name=hair.data.uv_layers.active.name)
    for poly, uv, m in zip(me.polygons, UV, M):
        poly.material_index = m
        for li, c in zip(poly.loop_indices, uv):
            uvl.data[li].uv = c
    for mat in braid_materials(hair, *made):
        me.materials.append(mat)
    return me, V


def braid_object(pieces, hair, arm, made):
    """The braid's object (made as braid_mesh takes it), weighted to the head at the tie and to the neck below the
    neck bone."""
    me, V = braid_mesh(pieces, hair, made)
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


def plait(line, width, snug=None):
    """The braid's pieces down its line, each with its material slot (0 strands, 1 bands): three strands narrowing to
    the end band, a band at the tie and one at the end, and the tuft below. snug, the body's tree and how far the
    line keeps off it, lays the tie's band on the head (L1455: reaching straight up, it stood off it at the side)."""
    end = max(2, int(len(line) * BAND_AT))
    W = np.concatenate([width * (1 - (1 - NARROW) * np.linspace(0, 1, end)), np.full(len(line) - end, width * NARROW)])
    up = line[0] + (line[0] - line[1]) * np.arange(TIE_UP, 0, -1)[:, None]
    n_in = max(1, int(TOP_IN * width / STEP))
    into = line[0] + (line[0] - line[1]) * np.arange(n_in, 0, -1)[:, None]
    if snug:
        up = np.array([hug(snug[0], p, snug[1]) for p in up])
        into = np.array([hug(snug[0], p, snug[1] * 0.3) for p in into])
    top = np.vstack([into, line[: end + 1]])
    Wt = np.concatenate([np.full(n_in, W[0]), W[: end + 1]])
    pieces = [(tube(*strand_path(top, Wt, k)), 0) for k in range(3)]
    pieces += [(band(np.vstack([up, line]), np.concatenate([np.full(TIE_UP, W[0]), W]), TIE_UP), 1)]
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
    eye, h, fitted = face_scale(body, opt['--fit'], old)
    size = {k: (opt['--' + k] if opt['--' + k] is not None else v) * h for k, v in BRAID_DEFAULT.items()}
    tree = body_tree(body)
    keep = size['width'] * (STRAND_DEPTH + LIFT) + GAP
    tie = new_tie(tree, old, eye[2] - size['tie'], keep)
    drop_tail(hair, tail)
    moved = pull_cap(hair, tree, old, tie)
    if fitted:
        lift_cap(hair, eye, h, tie)
    even_cap(hair)
    line = braid_line(tree, tie, size['length'], keep)
    line = settle_top(tree, line, size['width'], keep)
    art = (opt['--root'], opt['--tip']) if opt['--root'] and opt['--tip'] else None
    join(hair, braid_object(plait(line, size['width'], (tree, keep)), hair, arm, (out, art, opt['--band'])))
    print(
        'braid: tie %.3f m below the eye line (h %.3f), %.3f m long, %.3f m wide, %d cap points pulled'
        % (eye[2] - tie[2], h, size['length'], size['width'], moved)
    )
    bpy.ops.wm.save_as_mainfile(filepath=out)


main()
