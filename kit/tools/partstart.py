"""tools/partstart.py - THE PART START (L1245): the hands and feet of a new shape taken from approved models.

A shape cut from outlines, or made by a shape model, has mittens for hands and lumps for boots. Approved models have good
ones. For every hand and foot the approved part that lies best on the art there is picked, set in place, and joined on.

    python tools/partstart.py <shape_dir> <body_dir> <out_dir> --art front=f.png side=s.png back=b.png
        --from <folder|file> [...] [--parts hand.L,hand.R,foot.L,foot.R] [--except REGEX] [--bar 0.78] [--check]
        [--side-faces left|right]
  <shape_dir>  the carve folder to improve (its carve.obj)
  <body_dir>   tools/bodystart.py's folder for the same art: its bones say where the wrists and ankles are
  --bar        a part that shares less than this of its outline with the art is not used: the shape keeps its own
               (0.78 for hands and 0.70 for feet when not given)
  --check      only rank the parts, join nothing

Flow: read where the hands and feet begin and point from the bent body's bones; take the same part off every approved
model that has it, by its bones and skin weights; turn, size and place each at the joint; score it against the art's front
and side outline past the joint; then cut the shape's own part off there and join the best one with one closed skin. Both hands, and both feet, come from
one model.
Works with: tools/bodystart.py (the bones, the list of models), tools/threefit.py (reads the art), tools/shapematch.py,
tools/glbio.py. Joining needs bpy (Blender's Python); --check does not.
Writes <out_dir>/carve.obj, the shape folder's other files, and partstart.json (every part's ranking and what was used).
Exit 0, 2 on bad input. A part that cannot be joined cleanly leaves the shape's own part as it was, and says so.
"""

import argparse
import json
import os
import re
import shutil

import numpy as np
import scipy.sparse as sp
import trimesh
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

import bodystart as bs
import shapematch as sm
import threefit as tf
from glbio import GLB

CARVE_FILE = 'carve.obj'


PARTS = {
    'hand': (
        r'^(hand|palm_\d|(finger|thumb)[\d_]*)\.%s$',
        'hand',
        'forearm',
        ('finger1_1', 'finger3_1'),
        ('forearm', 'elbow'),
    ),
    'foot': (r'^(foot|toe[\w]*|heel[\w]*)\.%s$', 'foot', 'shin', (), ('shin', 'knee')),
}
BARS = {'hand': 0.78, 'foot': 0.70}
MINE = 0.5
OVERLAP = 0.25
FEWEST = 60
FINE = 5
FINENESS = 550


def rigged(path):
    """Reads a rigged model's skinned surface: points in the kit's frame, faces, and each point's weight by bone name."""
    g = GLB(path)
    points, faces, names, weights, at = [], [], [], [], 0
    for node in g.J.get('nodes', []):
        if 'mesh' not in node or 'skin' not in node:
            continue
        joints = [sm.bone_name(g.J['nodes'][j].get('name', '')) for j in g.J['skins'][node['skin']]['joints']]
        for prim in g.J['meshes'][node['mesh']]['primitives']:
            a = prim['attributes']
            if 'JOINTS_0' not in a or 'indices' not in prim:
                continue
            p = g.acc(a['POSITION']).astype(float)
            points.append(np.stack([p[:, 0], -p[:, 2], p[:, 1]], 1))
            faces.append(g.acc(prim['indices']).astype(int).reshape(-1, 3) + at)
            names.append(np.array(joints)[g.acc(a['JOINTS_0']).astype(int)])
            weights.append(g.acc(a['WEIGHTS_0']).astype(float))
            at += len(p)
    if not points:
        return None
    return np.concatenate(points), np.concatenate(faces), np.concatenate(names), np.concatenate(weights)


def turn(way, across):
    """Builds a frame from the way a part points and a direction across it."""
    x = way / (np.linalg.norm(way) + 1e-9)
    y = across - x * (across @ x)
    if np.linalg.norm(y) < 1e-6:
        y = np.cross(x, [0.3, 0.5, 0.8])
    y /= np.linalg.norm(y)
    return np.stack([x, y, np.cross(x, y)])


def frame(kind, side, joints):
    """Returns where a part begins and its frame, from a model's bones; None when a bone it needs is missing."""
    _, first, before, spread, _ = PARTS[kind]
    need = [n + '.' + side for n in (first, before) + spread]
    if any(n not in joints for n in need):
        return None
    begin, back = np.array(joints[need[0]]), np.array(joints[need[1]])
    if kind == 'foot':
        return begin, turn(np.array([0, -1.0, 0]), np.array([0, 0, 1.0]))
    across = np.array(joints[need[2]]) - np.array(joints[need[3]])
    return begin, turn(begin - back, across)


def take(model, kind, side):
    """Takes one part off an approved model, read as (bones, skin): its points in its own frame, and its faces."""
    joints, skin = model
    where = skin and frame(kind, side, joints)
    if not where:
        return None
    v, f, names, weights = skin
    begin, axes = where
    mine = np.vectorize(re.compile(PARTS[kind][0] % side).match, otypes=[bool])(names)
    on = (weights * mine).sum(1) >= MINE
    if on.sum() < FEWEST:
        return None
    local = (v - begin) @ axes.T
    size = part_size(kind, local[on])
    limb = (weights * np.isin(names, [n + '.' + side for n in PARTS[kind][4]])).sum(1) >= MINE
    behind = local[:, 0] if kind == 'hand' else -local[:, 1]
    keep = on | (limb & (behind > -OVERLAP * size) & (np.linalg.norm(local, axis=1) < 0.6 * size))
    f = biggest(v, f[keep[f].all(1) & on_one_side(v, side)[f].all(1)])
    if len(f) < FEWEST:
        return None
    used, f = np.unique(f, return_inverse=True)
    return local[used] / size, f.reshape(-1, 3)


def biggest(v, f):
    """Keeps only the largest piece of some faces, counting points at one place as joined."""
    if not len(f):
        return f
    _, same = np.unique(np.round(v[np.unique(f)], 5), axis=0, return_inverse=True)
    index = np.zeros(len(v), int)
    index[np.unique(f)] = same.ravel()
    g = index[f]
    links = sp.coo_matrix((np.ones(2 * len(g)), (g[:, [0, 1]].ravel('F'), g[:, [1, 2]].ravel('F'))), (len(v), len(v)))
    piece = connected_components(links, directed=False)[1][g[:, 0]]
    return f[piece == np.bincount(piece).argmax()]


def on_one_side(v, side):
    """Marks the points on the figure's own left (x above 0) or right."""
    return v[:, 0] > 0 if side == 'L' else v[:, 0] < 0


def part_size(kind, local):
    """Returns a part's size: a hand's reach from the wrist, a foot's length."""
    return float(np.percentile(local[:, 0], 99)) if kind == 'hand' else float(np.ptp(local[:, 0]))


def past(kind, begin, axes, points):
    """Marks the points past a part's joint: beyond the wrist along the arm, below the ankle."""
    local = (points - begin) @ axes.T
    return local[:, 0] > 0 if kind == 'hand' else local[:, 1] < 0


def score(kind, home, begin, axes, size, part, art, height):
    """Says how much of its outline a placed part shares with the art, in the front and the side view, past the joint."""
    v, f = part
    v = begin + (v * size) @ axes
    shares = []
    for name in ('front', 'side'):
        if kind == 'hand' and name == 'side':
            continue
        a = art[name]
        right, _ = sm.look(sm.VIEWS[name])
        metre = a.shape[0] / height
        across = lambda p: (p @ right) * metre + a.shape[1] / 2
        u, r = across(v), (height - v[:, 2]) * metre
        x0, x1 = int(u.min() - 0.3 * size * metre), int(u.max() + 0.3 * size * metre) + 1
        y0, y1 = int(r.min() - 0.3 * size * metre), int(r.max() + 0.3 * size * metre) + 1
        gx, gy = np.meshgrid(np.arange(x0, x1), np.arange(y0, y1))
        want = np.zeros(gx.shape, bool)
        ok = (gx >= 0) & (gx < a.shape[1]) & (gy >= 0) & (gy < a.shape[0])
        want[ok] = a[gy[ok], gx[ok]]
        have = np.zeros(gx.shape, bool)
        t = np.stack([u[f] - x0, r[f] - y0], 2)
        for s in [(i, j, 6 - i - j) for i in range(7) for j in range(7 - i)]:
            q = np.einsum('k,nkd->nd', np.array(s) / 6, t).round().astype(int)
            have[q[:, 1].clip(0, have.shape[0] - 1), q[:, 0].clip(0, have.shape[1] - 1)] = True
        joint, way = home
        spot = (gx.ravel() - a.shape[1] / 2)[:, None] / metre * right + (height - gy.ravel() / metre)[:, None] * [
            0,
            0,
            1,
        ]
        flat = joint - (joint @ np.cross(right, [0, 0, 1])) * np.cross(right, [0, 0, 1])
        area = past(kind, flat, way, spot).reshape(gx.shape)
        want &= area
        have &= area
        shares.append((want & have).sum() / max(1, (want | have).sum()))
    return round(float(np.mean(shares)), 4)


def join(shape, cut, parts):
    """Cuts the shape's own parts off past their joints, sets the new ones in, and makes one closed skin over all."""
    import bpy
    import bmesh

    bpy.ops.wm.read_factory_settings(use_empty=True)
    v, f = shape
    bm = bmesh.new()
    for points, faces in [(v, f[~cut[f].any(1)])] + parts:
        me = bpy.data.meshes.new('piece')
        me.from_pydata(points.tolist(), [], faces.tolist())
        bm.from_mesh(me)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    bmesh.ops.holes_fill(bm, edges=[e for e in bm.edges if e.is_boundary], sides=0)
    me = bpy.data.meshes.new('body')
    bm.to_mesh(me)
    bm.free()
    body = bpy.data.objects.new('body', me)
    bpy.context.scene.collection.objects.link(body)
    bpy.context.view_layer.objects.active = body
    skin = body.modifiers.new('skin', 'REMESH')
    skin.mode, skin.voxel_size = 'VOXEL', float(np.ptp(v[:, 2])) / FINENESS
    bpy.ops.object.modifier_apply(modifier='skin')
    me.calc_loop_triangles()
    return np.array([p.co[:] for p in me.vertices]), np.array([t.vertices[:] for t in me.loop_triangles])


def whole(v, f, like, part):
    """Says whether a joined shape is one sound piece, about the size it was before, with the new part's skin on it."""
    near = cKDTree(v).query(part)[0] < 0.01 * np.ptp(like[:, 2])
    m = trimesh.Trimesh(v, f, process=True)
    pieces = m.split(only_watertight=False)
    most = max((len(p.faces) for p in pieces), default=0)
    return most > 0.97 * len(m.faces) and np.allclose(np.ptp(v, 0), np.ptp(like, 0), rtol=0.12) and near.mean() > 0.8


def tries(kind, wide):
    """Lists the small changes a part is tried with: its size, its shift across, along and up, and its turn."""
    if wide:
        turns, sizes, moves = (0,), (0.75, 1.0, 1.3), (-0.15, 0.0, 0.15)
    else:
        turns, sizes, moves = (-15, 0, 15) if kind == 'hand' else (0,), (0.92, 1.0, 1.08), (-0.07, 0.0, 0.07)
    other = 2 if kind == 'hand' else 1
    for size in sizes:
        for x in moves:
            for y in moves:
                for t in turns:
                    shift = np.zeros(3)
                    shift[0], shift[other] = x, y
                    yield size, shift, t


def settle(kind, part, spot, art, height, wide):
    """Tries small changes from one place and returns the best (score, begin, frame, size)."""
    _, begin, axes, size, home = spot
    best = spot
    for grow, shift, degrees in tries(kind, wide):
        a = np.radians(degrees)
        spin = np.array([[np.cos(a), 0, np.sin(a)], [0, 1, 0], [-np.sin(a), 0, np.cos(a)]])
        now = begin + shift * size, axes @ spin, size * grow
        got = score(kind, home, *now, part, art, height)
        if got > best[0]:
            best = (got, *now, home)
    return best


def choose(kind, joints, models, art, height, sides):
    """Ranks the approved models' hands or feet, both sides from one model; returns the best pair and the ranking."""
    homes = {s: frame(kind, s, joints) for s in sides}
    homes = {s: h for s, h in homes.items() if h}
    rows, pairs = [], {}
    for path, model in models.items():
        parts = {s: take(model, kind, s) for s in homes}
        if not homes or not all(parts.values()):
            continue
        spots = {}
        for s, (begin, axes) in homes.items():
            reach = 0.14 * height
            spots[s] = settle(kind, parts[s], (-1.0, begin, axes, reach, (begin, axes)), art, height, True)
        rows.append({'model': path, 'score': round(float(np.mean([x[0] for x in spots.values()])), 4)})
        pairs[path] = parts, spots
    rows.sort(key=lambda row: -row['score'])
    for row in rows[:FINE]:
        parts, spots = pairs[row['model']]
        for s in spots:
            spots[s] = settle(kind, parts[s], spots[s], art, height, False)
        row['score'] = round(float(np.mean([x[0] for x in spots.values()])), 4)
    rows[:FINE] = sorted(rows[:FINE], key=lambda row: -row['score'])
    return pairs[rows[0]['model']] if rows else None, rows


def write_shape(now, o, report, shift):
    if not o.check:
        os.makedirs(o.out, exist_ok=True)
        for n in os.listdir(o.shape):
            if n != CARVE_FILE and os.path.isfile(os.path.join(o.shape, n)):
                shutil.copyfile(os.path.join(o.shape, n), os.path.join(o.out, n))
        tf.write(os.path.join(o.out, CARVE_FILE), now[0] + shift, now[1])
        with open(os.path.join(o.out, 'partstart.json'), 'w') as out:
            json.dump(report, out, indent=1)
    for kind, row in report.items():
        top = row['ranked'][0] if row['ranked'] else None
        what = 'no approved part fits' if not top else '%s %.3f' % (os.path.basename(top['model']), top['score'])
        kept = '' if row['used'] or o.check else ' (the shape keeps its own)'
        print('partstart: %s: %s%s' % (kind, what, kept))


def join_parts(f, new, now, report, v):
    for kinds in ([list(new)] if len(new) > 1 else []) + [[k] for k in new]:
        if any(report[k]['used'] for k in kinds):
            break
        rows = [row for k in kinds for row in new[k]]
        cut = np.any([row[1] for row in rows], axis=0)
        made = join((v, f), cut, [row[2] for row in rows])
        if whole(*made, v, np.concatenate([row[3] for row in rows])):
            now = made[0], biggest(*made)
            for k in kinds:
                report[k]['used'] = [row[0] for row in new[k]]
    return now


def main():
    """Picks the parts, joins them onto the shape and writes the new carve folder."""
    ap = argparse.ArgumentParser(description="Take a shape's hands and feet from approved models (L1245).")
    ap.add_argument('shape')
    ap.add_argument('body')
    ap.add_argument('out')
    ap.add_argument('--art', nargs='+', required=True)
    ap.add_argument('--from', dest='places', nargs='+', required=True)
    ap.add_argument('--parts', default='hand.L,hand.R,foot.L,foot.R')
    ap.add_argument('--except', dest='leave_out')
    ap.add_argument('--bar', type=float)
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--side-faces', choices=('left', 'right'), default='left')
    o = ap.parse_args()
    art = tf.read_art(dict(a.split('=', 1) for a in o.art), o.side_faces)
    v, f = sm.read(os.path.join(o.shape, CARVE_FILE))
    with open(os.path.join(o.body, 'bodystart.json')) as j:
        joints = json.load(j)['bones']
    height, low = float(np.ptp(v[:, 2])), v.min(0)
    shift = np.array([(low[0] + v[:, 0].max()) / 2, (low[1] + v[:, 1].max()) / 2, low[2]])
    v = v - shift
    joints = {n: np.array(p) - shift for n, p in joints.items()}
    approved = {}
    for path in bs.models(o.places, o.leave_out):
        skin = rigged(path)
        if skin:
            approved[path] = sm.bones(path), skin
    report, now, new = {}, (v, f), {}
    for kind in PARTS:
        sides = [p.split('.')[1] for p in o.parts.split(',') if p.split('.')[0] == kind]
        pair, rows = choose(kind, joints, approved, art, height, sides) if sides else (None, [])
        report[kind] = {'ranked': rows[:10], 'used': []}
        if not pair or rows[0]['score'] < (o.bar or BARS[kind]) or o.check:
            continue
        for side, (_, begin, axes, size, home) in pair[1].items():
            points, faces = pair[0][side]
            points = begin + (points * size) @ axes
            near = np.linalg.norm(v - np.median(points, 0), axis=1) < 1.3 * size
            cut = near & past(kind, *home, v) & on_one_side(v, side)
            new.setdefault(kind, []).append((side, cut, (points, faces), points[past(kind, *home, points)]))
    now = join_parts(f, new, now, report, v)
    write_shape(now, o, report, shift)


if __name__ == '__main__':
    main()
