"""rig/hairlift.py - raises a head's hair where the art's stands higher from the side (L1538). Run inside Blender's
Python (bpy).

    python3 rig/hairlift.py -- <head.blend> <out.blend> <fit.json> <u:lift,u:lift,...>

fit.json is tools/facefit.py's fit ({"idx": [body vertex per face point, ...]}); each u:lift pair is a distance behind
the outer eye corner and how much higher the art's hair top stands there, both in eye corner to chin heights
(tools/hairside.py lifts). Flow: open the blend; each hair point's lift is the pairs' value at its own distance
behind the eye corner, eased in from nothing at the hair's lowest point above the eye line in its BIN to full at
its highest (the hairline, the sides by the ears and the hair's tail keep still), and it moves that far straight up (the art's top was read straight above each place; the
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


def ease_in(t):
    """0 at 0 and below, 1 at 1 and above, eased (sine squared)."""
    t = np.clip(t, 0.0, 1.0)
    return np.sin(t * math.pi / 2) ** 2


def share_up(co, u, eye_z):
    """Each point's share of its lift: 0 at the lowest hair above the eye line in its bin (the hairline, or the hair
    by the ear), 1 at the highest, and 0 below the eye line."""
    z, out = co[:, 2], np.zeros(len(co))
    key = np.floor(u / BIN).astype(int)
    for k in np.unique(key):
        inside = (key == k) & (z > eye_z)
        if inside.sum() > 1:
            lo, hi = z[inside].min(), z[inside].max()
            out[inside] = (z[inside] - lo) / max(hi - lo, 1e-6)
    return out


def plan_of(text):
    """The u:lift pairs as two arrays, sorted by u."""
    pairs = sorted(tuple(float(x) for x in p.split(':')) for p in text.split(',') if p)
    return np.array([p[0] for p in pairs]), np.array([p[1] for p in pairs])


def moves(co, pts, plan):
    """Each hair point's move (metres): straight up by its lift."""
    h = max(pts[EYE][2] - pts[CHIN][2], 1e-6)
    u = (co[:, 1] - pts[EYE][1]) / h
    lift = np.interp(u, *plan, left=plan[1][0], right=0.0) * h
    lift *= ease_in(share_up(co, u, pts[EYE][2]))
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
    d = moves(co.reshape(-1, 3), pts, plan_of(text))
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
