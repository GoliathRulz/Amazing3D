"""rig/wingcut.py - gives a finished head the nostril wing its side art shows, as the shape key WING_KEY (L1505). Run
inside Blender's Python (bpy).

    python3 rig/wingcut.py -- <head.blend> <fit.json> <values.json> <wing.json>

values.json holds the shape values the renders put on (the tune's dials and the pose); wing.json is tools/wingart.py's
crease. The skin round the wing has edges of 2 to 3 mm, too coarse for a 1.2 mm crease (rig/nosewing.py's never
showed), so the edges there are cut CUTS times first; new points go last, so the fit's point numbers still hold, and
carry every shape key, weight and UV. Then the skin goes in along the crease's own line and out in a bulb in front of
it, the move evened with its neighbours so no small face folds over. The pose file puts WING_KEY on at 1
(tools/facewing.py). On one lady the left profile's likeness went .741 to .803.
Flow: open the blend; the finished shape; cut the edges near the wing; the new points evened; the move along the crease; the key; save.
Exits 2, saving nothing, when wing.json has no crease.
Works with: tools/wingart.py, tools/facewing.py, rig/tunerender.py (the pose's keys are put on in every render).
"""

import json
import sys

import bpy
import bmesh
import numpy as np
from scipy.sparse import coo_matrix, diags
from scipy.sparse.linalg import spsolve

WING = ([48, 64, 102], [278, 294, 331])
WING_KEY = 'wingcut'
EDGE = (7119, 7055, 7057, 11669)
FOOT = 0.015
PULL = 0.05
CUTS = 3
OUT, IN = 0.0118, 0.0118
WIDE = 0.014
BULB = 0.045
FADE = 0.02
EVEN = 4
OFF_MIDDLE = 0.006
WING_REACH = 3.2


def ease(t):
    """0 to 1, smooth at both ends."""
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


def co(k, n):
    """One shape key's points as an (n, 3) array."""
    a = np.empty(n * 3)
    k.data.foreach_get('co', a)
    return a.reshape(-1, 3)


def shape(me, vals):
    """The skin's points with every key at its finished value."""
    n, keys = len(me.vertices), me.shape_keys.key_blocks
    x = co(keys[0], n)
    for k in keys[1:]:
        v = vals.get(k.name, 0.0)
        if v:
            x = x + v * (co(k, n) - co(k.relative_key, n))
    return x


def normals(me, x):
    """Point normals of the finished shape."""
    me.calc_loop_triangles()
    t = np.array([q.vertices[:] for q in me.loop_triangles])
    f = np.cross(x[t[:, 1]] - x[t[:, 0]], x[t[:, 2]] - x[t[:, 0]])
    n = np.zeros_like(x)
    for j in range(3):
        np.add.at(n, t[:, j], f)
    return n / (np.linalg.norm(n, axis=1)[:, None] + 1e-12)


def to_line(p, line):
    """How far each point lies from the crease, and how far along it (0 at the foot, its length at the top)."""
    best, along, run = np.full(len(p), 9.0), np.zeros(len(p)), 0.0
    for a, b in zip(line[:-1], line[1:]):
        d = b - a
        size = np.hypot(*d) + 1e-9
        t = np.clip(((p - a) @ d) / size**2, 0, 1)
        r = np.hypot(*(p - a - t[:, None] * d).T)
        near = r < best
        best[near], along[near] = r[near], run + t[near] * size
        run += size
    return best, along, run


def side_of(x, tip, h):
    """Each point behind and below the tip, in shares, as wing.json is."""
    return np.stack([x[:, 1] - tip[1], tip[2] - x[:, 2]], 1) / h


def near_wing(x, idx, line, tip, h):
    """The skin points round the wing, the ones whose edges are cut."""
    foot, top = line[0], line[-1]
    row = foot[1] + 0.4 * (top[1] - foot[1])
    mid = np.array([line[np.argmin(np.abs(line[:, 1] - row)), 0] - BULB, row])
    reach = max(np.hypot(*(line - mid).T).max() + 3 * WIDE, 2 * BULB)
    out = np.abs(x[:, 0] - tip[0])
    wide = np.abs(x[[idx[i] for s in WING for i in s], 0] - tip[0]).mean()
    return (np.hypot(*(side_of(x, tip, h) - mid).T) < reach) & (out > OFF_MIDDLE) & (out < WING_REACH * wide)


def cut(me, near):
    """Every edge between two points near the wing cut CUTS times; the new points go last."""
    bm = bmesh.new()
    bm.from_mesh(me)
    edges = [e for e in bm.edges if near[e.verts[0].index] and near[e.verts[1].index]]
    bmesh.ops.subdivide_edges(bm, edges=edges, cuts=CUTS, use_grid_fill=True)
    bm.to_mesh(me)
    bm.free()
    me.update()


def wing_move(me, x, line, tip, h):
    """Each point's move along its normal: in along the crease, out in the bulb in front of it, evened out."""
    nrm, p, out_x = normals(me, x), side_of(x, tip, h), x[:, 0] - tip[0]
    on = (np.abs(out_x) > OFF_MIDDLE) * ease((nrm[:, 0] * np.sign(out_x) - 0.05) / 0.3)
    r, along, size = to_line(p, line)
    groove = np.exp(-((r / WIDE) ** 2)) * ease(along / FADE) * ease((size - along) / FADE)
    front = p[:, 0] < np.interp(p[:, 1], line[::-1, 1], line[::-1, 0])
    span = ease(along / (2 * FADE)) * ease((size - along) / (2 * FADE))
    bulb = ease(r / BULB) * ease((3 * BULB - r) / (2 * BULB)) * front * span
    move = h * on * (OUT * bulb - IN * groove)
    ends = np.array([e.vertices[:] for e in me.edges])
    for _ in range(EVEN):
        total, count = np.zeros(len(x)), np.zeros(len(x))
        for a, b in (ends.T, ends.T[::-1]):
            np.add.at(total, a, move[b])
            np.add.at(count, a, 1)
        move = np.where(np.abs(out_x) > OFF_MIDDLE, (move + total / np.maximum(count, 1)) / 2, 0)
    return nrm * move[:, None], move


def pull(x, own, p, line, h):
    """How far back and down every point goes so the head's own wing edge lies on the art's crease, both sides alike
    (L1507): on two heads that edge lay 3 to 5 mm behind the art's, and the cut made a second crease through the
    middle of the nostril."""
    want = np.stack([np.interp(own[:, 1], line[::-1, 1], line[::-1, 0]), own[:, 1]], 1)
    want[0] = line[0]
    want[1] = [np.interp(line[0, 1] - FOOT, line[::-1, 1], line[::-1, 0]), line[0, 1] - FOOT]
    r = np.hypot(p[:, None, 0] - own[None, :, 0], p[:, None, 1] - own[None, :, 1])
    w = np.exp(-((r / PULL) ** 2) / 2)
    out = w @ (want - own) / (w.sum(1)[:, None] + 1e-9) * w.max(1)[:, None]
    print('wingcut: own edge moved back, down by %s mm' % (1000 * h * (want - own)).round(1).tolist())
    return h * out * ease((np.abs(x) - OFF_MIDDLE) / OFF_MIDDLE)[:, None]


def ring_edges(me, n0):
    """The edges that touch a point the cut made, and the edges between the points those reach (L1535)."""
    e = np.array([q.vertices[:] for q in me.edges])
    new = (e >= n0).any(1)
    return e[new | np.isin(e, np.unique(e[new])).all(1)]


def even_rows(x, e, near, n0):
    """The even-surface measure's rows for the points near a new one: each point less its neighbours' mean, nearer
    neighbours weighing more. Returns the rows, whose columns are the points of near in order."""
    at = np.full(len(x), -1)
    at[near] = np.arange(len(near))
    i, j = at[e].T
    w = 1 / np.maximum(np.linalg.norm(x[e[:, 0]] - x[e[:, 1]], axis=1), 1e-6)
    A = coo_matrix((np.r_[w, w], (np.r_[i, j], np.r_[j, i])), shape=(len(near),) * 2).tocsr()
    rows = (diags(np.ones(len(near))) - diags(1 / np.asarray(A.sum(1)).ravel()) @ A).tocsr()
    touch = np.unique(np.r_[i[e[:, 1] >= n0], j[e[:, 0] >= n0], at[near[near >= n0]]])
    return rows[touch]


def fair(me, x, n0):
    """The cut's new points laid on the evenest surface through the old ones, which stay where they are (L1535): the
    cut puts each new point on the straight line between two coarse points, so the coarse faces' flat pieces showed
    as a raised crease from the wing to the lip at three-quarter view, whatever the pull and the bulb did."""
    e = ring_edges(me, n0)
    near = np.unique(e)
    rows, new = even_rows(x, e, near, n0), near >= n0
    y = x[near].copy()
    M, rhs = rows[:, np.nonzero(new)[0]], -(rows[:, np.nonzero(~new)[0]] @ y[~new])
    N = (M.T @ M).tocsc()
    y[new] = np.stack([spsolve(N, M.T @ rhs[:, k]) for k in range(3)], 1)
    out = x.copy()
    out[near] = y
    return out


def edge_gap(x, tip, h, line):
    """How far the head's own wing edge lies from the art's crease, in mm, point by point foot to top."""
    own = side_of(x, tip, h)[list(EDGE)]
    return [round(float(1000 * h * np.hypot(*(line - q).T).min()), 2) for q in own]


def main(argv):
    """Cuts, shapes and saves the head in place."""
    src, fit, vals, wing = argv[:4]
    with open(wing, encoding='utf-8') as fi:
        line = np.array(json.load(fi)['crease'])
    if not len(line):
        print('wingcut: the art shows no crease, nothing cut')
        return 2
    with open(vals, encoding='utf-8') as fi:
        vals = json.load(fi)
    with open(fit, encoding='utf-8') as fi:
        idx = json.load(fi)['idx']
    bpy.ops.wm.open_mainfile(filepath=src)
    body = bpy.data.objects['body']
    me = body.data
    if me.shape_keys.key_blocks.get(WING_KEY) is not None:
        body.shape_key_remove(me.shape_keys.key_blocks[WING_KEY])
    x = shape(me, vals)
    h, tip = x[idx[33], 2] - x[idx[152], 2], x[idx[4]].copy()
    n0 = len(x)
    cut(me, near_wing(x, idx, line, tip, h))
    x = shape(me, vals)
    if np.abs(x[idx[4]] - tip).max() > 1e-6:
        raise SystemExit('wingcut: the point numbers moved')
    was, before = x, edge_gap(x, tip, h, line)
    x = fair(me, x, n0)
    x = x + pull(x[:, 0] - tip[0], side_of(x, tip, h)[list(EDGE)], side_of(x, tip, h), line, h) @ [
        [0, 1, 0],
        [0, 0, -1],
    ]
    d, move = wing_move(me, x, line, tip, h)
    k = body.shape_key_add(name=WING_KEY, from_mix=False)
    k.data.foreach_set('co', (co(me.shape_keys.key_blocks[0], len(x)) + (x - was) + d).ravel())
    print('wingcut: own edge from the art crease, mm: %s before, %s after' % (before, edge_gap(x, tip, h, line)))
    print('wingcut: %d points cut to %d, out %.2f mm, in %.2f mm' % (n0, len(x), 1000 * move.max(), -1000 * move.min()))
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_mainfile()
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[sys.argv.index('--') + 1 :]))
