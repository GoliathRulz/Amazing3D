"""rig/quarterfill.py - adds shape keys that move the face's outline as seen at three-quarters (L1430): for each of
the brow-to-eye, cheek and mouth-to-chin bands, a "tune:quarter-<band>-out" and "-in" that move the skin along its
own normal where that skin makes the far outline of a head turned 20 to 45 degrees. No MakeHuman target does it: of
84 face dials raised one by one on a tuned head, the best moved the three-quarter outline's mean miss by 0.12% of
the face's height, and all of them together left a 3.5% notch. Run inside Blender's Python (bpy).

    python3 rig/quarterfill.py -- <built.blend> <fit.json>

fit.json is tools/facefit.py's fit ({"idx": [body vertex per face point, ...]}). Flow: open the blend; each band runs
between two midline face points' heights (BANDS), eased from full at its middle to nothing at its ends; the skin
that makes a three-quarter outline faces sideways at 45 to 70 degrees from the front (FACING, eased to nothing at
FACING's ends), lies outside the nose's wings (OUTSIDE) and in front of the face's widest points; the eye's lids and
the mouth's corners keep still (KEEP); the weights are smoothed over the mesh's edges (SMOOTH passes) so the skin
moves in one soft sheet, and brought back to a peak of 1; each key moves the body by MOVE at dial 1 out (or in) along each point's normal; save.

Works with: tools/facemake.py (step_build calls this after rig/human.py), tools/facetune.py (tunes the keys as dials),
tools/quartercheck.py (scores the outline they move), rig/tunerender.py (sets them per render).
"""

import json
import math
import sys

import bpy
import numpy as np

BANDS = {'orbit': (9, 6), 'cheek': (6, 2), 'jaw': (13, 175)}
FACING = (45.0, 70.0)
FACING_EASE = 20.0
OUTSIDE = (102, 331)
OUTSIDE_EASE = 0.006
WIDEST = (234, 454)
KEEP = (33, 263, 61, 291)
KEEP_R = (0.004, 0.009)
MOVE = 0.005
SMOOTH = 12


def ease(t):
    """1 at 0, 0 at 1 and past it, eased (cosine squared)."""
    t = np.clip(t, 0.0, 1.0)
    return np.cos(t * math.pi / 2) ** 2


def band_weight(z, top, low):
    """Each point's share of a band from height top down to height low: full at the middle, none at the ends."""
    mid, half = (top + low) / 2, max(abs(top - low) / 2, 1e-6)
    return ease(np.abs(z - mid) / half)


def facing_weight(nrm):
    """Each point's share by how far its normal turns from the front (-y): full within FACING, none past the ease."""
    turn = np.degrees(np.arctan2(np.abs(nrm[:, 0]), -nrm[:, 1]))
    off = np.maximum(FACING[0] - turn, turn - FACING[1])
    return ease(np.maximum(off, 0.0) / FACING_EASE)


def smooth(w, edges, n):
    """The weights averaged with their neighbours' SMOOTH times along the mesh's edges."""
    deg = np.bincount(edges.ravel(), minlength=n).astype(float) + 1.0
    for _ in range(SMOOTH):
        acc = w.copy()
        np.add.at(acc, edges[:, 0], w[edges[:, 1]])
        np.add.at(acc, edges[:, 1], w[edges[:, 0]])
        w = acc / deg
    return w


def weights(base, nrm, pts):
    """The share of the move each point takes in each band, before the smoothing: {band: weights}."""
    side = facing_weight(nrm)
    wing = np.mean([abs(pts[i][0]) for i in OUTSIDE])
    side *= 1 - ease((np.abs(base[:, 0]) - wing) / OUTSIDE_EASE)
    back = np.mean([pts[i][1] for i in WIDEST])
    side *= base[:, 1] < back
    for i in KEEP:
        r = np.linalg.norm(base - pts[i], axis=1)
        side *= 1 - ease((r - KEEP_R[0]) / (KEEP_R[1] - KEEP_R[0]))
    return {b: side * band_weight(base[:, 2], pts[t][2], pts[lo][2]) for b, (t, lo) in BANDS.items()}


def main(argv):
    """Adds the keys, or exits 2 when the head has no body mesh with shape keys."""
    blend, fit = argv[:2]
    bpy.ops.wm.open_mainfile(filepath=blend)
    body = bpy.data.objects.get('body')
    keys = body.data.shape_keys.key_blocks if body and body.data.shape_keys else None
    if keys is None:
        print('quarterfill: no body mesh with shape keys in %s' % blend)
        return 2
    me = body.data
    n = len(me.vertices)
    base, nrm, ed = np.empty(n * 3), np.empty(n * 3), np.empty(len(me.edges) * 2, dtype=np.int64)
    keys[0].data.foreach_get('co', base)
    me.vertices.foreach_get('normal', nrm)
    me.edges.foreach_get('vertices', ed)
    base, nrm, ed = base.reshape(-1, 3), nrm.reshape(-1, 3), ed.reshape(-1, 2)
    idx = json.load(open(fit))['idx']
    pts = {i: base[idx[i]] for i in {*sum(BANDS.values(), ()), *OUTSIDE, *WIDEST, *KEEP}}
    for band, w in weights(base, nrm, pts).items():
        w = smooth(w, ed, n)
        w *= 1.0 / max(w.max(), 1e-9)
        for way, sign in (('out', 1.0), ('in', -1.0)):
            name = 'tune:quarter-%s-%s' % (band, way)
            k = keys.get(name) or body.shape_key_add(name=name, from_mix=False)
            k.data.foreach_set('co', (base + nrm * (sign * MOVE * w)[:, None]).ravel())
        print('quarterfill: %s on %d points, %.1f mm at most' % (band, (w > 0.05).sum(), 1000 * MOVE * w.max()))
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_mainfile()
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[sys.argv.index('--') + 1 :]))
