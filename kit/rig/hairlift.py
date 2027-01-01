"""rig/hairlift.py - raises a head's hair where the art's stands higher from the side (L1538). Run inside Blender's
Python (bpy).

    python3 rig/hairlift.py -- <head.blend> <out.blend> <fit.json> <u:lift,u:lift,...>

fit.json is tools/facefit.py's fit ({"idx": [body vertex per face point, ...]}); each u:lift pair is a distance behind
the outer eye corner and how much higher the art's hair top stands there, both in eye corner to chin heights
(tools/hairside.py lifts). Flow: open the blend; each hair point's lift is the pairs' value at its own distance
behind the eye corner, eased in from nothing at the hair's lowest point above the eye line in its column (BIN behind,
BIN_X across) to full at its bin's highest (the hairline, the sides by the ears and the hair's tail keep still), and it moves that far straight up (the art's top was read straight above each place; the
front's width already fits, so nothing moves sideways); every shape key of the hair moves with its base; save as out.blend.

Works with: tools/hairside.py (the lift step), tools/facemake.py (step_hair), rig/hairswap.py (puts the hair on).
"""

import json
import math
import sys

import bpy
import numpy as np

EYE, CHIN = 33, 152
BIN = 0.1
BIN_X = 0.1
HOLD = 0.08
FRONT = 0.5
SMOOTH_PASSES, PIN = 8, 0.05


def ease_in(t):
    """0 at 0 and below, 1 at 1 and above, eased (sine squared)."""
    t = np.clip(t, 0.0, 1.0)
    return np.sin(t * math.pi / 2) ** 2


def share_up(co, u, eye_z, h):
    """Each point's share of its lift: 0 up to HOLD above the hairline, 1 at the highest hair of its bin behind the eye corner, and 0
    below the eye line. Over the forehead (u under FRONT) the hairline is the lowest hair above the eye line in the
    point's strip BIN_X across, read over the whole front; further back, the lowest hair in its bin (by the ear)."""
    z, out, above = co[:, 2], np.zeros(len(co)), co[:, 2] > eye_z
    row = np.floor(u / BIN).astype(int)
    col = np.floor(co[:, 0] / h / BIN_X).astype(int)
    front = above & (u < FRONT)
    lo = np.full(len(co), np.inf)
    for c in np.unique(col[front]):
        lo[front & (col == c)] = z[front & (col == c)].min()
    for r in np.unique(row[above]):
        inside = above & (row == r)
        back = inside & ~front
        if back.any():
            lo[back] = z[back].min()
        hi = z[inside].max()
        out[inside] = (z[inside] - lo[inside] - HOLD * h) / np.maximum(hi - lo[inside] - HOLD * h, 1e-6)
    return np.clip(out, 0.0, 1.0)


def plan_of(text):
    """The u:lift pairs as two arrays, sorted by u."""
    pairs = sorted(tuple(float(x) for x in p.split(':')) for p in text.split(',') if p)
    return np.array([p[0] for p in pairs]), np.array([p[1] for p in pairs])


def smooth(lift, edges, pinned):
    """The lifts averaged with their neighbours' SMOOTH_PASSES times along the edges, the pinned points kept at 0."""
    deg = np.bincount(edges.ravel(), minlength=len(lift)).astype(float) + 1.0
    for _ in range(SMOOTH_PASSES):
        acc = lift.copy()
        np.add.at(acc, edges[:, 0], lift[edges[:, 1]])
        np.add.at(acc, edges[:, 1], lift[edges[:, 0]])
        lift = np.where(pinned, 0.0, acc / deg)
    return lift


def moves(co, pts, plan, edges):
    """Each hair point's move (metres): straight up by its lift."""
    h = max(pts[EYE][2] - pts[CHIN][2], 1e-6)
    u = (co[:, 1] - pts[EYE][1]) / h
    share = share_up(co, u, pts[EYE][2], h)
    lift = np.interp(u, *plan, left=plan[1][0], right=0.0) * h * ease_in(share)
    lift = smooth(lift, edges, share < PIN)
    out = np.zeros_like(co)
    out[:, 2] = lift
    return out


def main(argv):
    """Writes out.blend, or exits 2 when the head has no hair or no body."""
    src, out, fit, text = argv[:4]
    bpy.ops.wm.open_mainfile(filepath=src)
    hair, body = bpy.data.objects.get('hair'), bpy.data.objects.get('body')
    if hair is None or body is None:
        print('hairlift: no hair or no body in %s' % src)
        return 2
    bk = body.data.shape_keys.key_blocks[0].data if body.data.shape_keys else body.data.vertices
    base = np.empty(len(bk) * 3)
    bk.foreach_get('co', base)
    with open(fit, encoding='utf-8') as fi:
        idx = json.load(fi)['idx']
    pts = {i: base.reshape(-1, 3)[idx[i]] for i in (EYE, CHIN)}
    me = hair.data
    co = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get('co', co)
    ed = np.empty(len(me.edges) * 2, dtype=np.int64)
    me.edges.foreach_get('vertices', ed)
    d = moves(
        co.reshape(-1, 3), pts, plan_of(text), ed.reshape(-1, 2)
    )
    me.vertices.foreach_set('co', (co.reshape(-1, 3) + d).ravel())
    for k in me.shape_keys.key_blocks if me.shape_keys else ():
        kc = np.empty(len(me.vertices) * 3)
        k.data.foreach_get('co', kc)
        k.data.foreach_set('co', (kc.reshape(-1, 3) + d).ravel())
    me.update()
    print(
        'hairlift: %d of %d hair points raised, %.1f mm at most'
        % ((np.linalg.norm(d, axis=1) > 1e-4).sum(), len(d), 1000 * np.linalg.norm(d, axis=1).max())
    )
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=out)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[sys.argv.index('--') + 1 :]))
