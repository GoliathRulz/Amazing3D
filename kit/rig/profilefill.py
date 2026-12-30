"""rig/profilefill.py - adds shape keys that move the face's profile above the nose (L1440): the brow ridge, the root
of the nose between the eyes and the forehead's slope. No MakeHuman target moves them alone: on one tuned head the
profile's brow stood out like a ledge over a deep notch at the nose's root and the forehead sloped back, at the side
and at three-quarters, and no dial the tuner had closed it. Each key comes as "-out" and "-in". Run inside Blender's
Python (bpy).

    python3 rig/profilefill.py -- <built.blend> <fit.json>

fit.json is tools/facefit.py's fit ({"idx": [body vertex per face point, ...]}). Flow: open the blend; each key's
skin is a band of heights (eased from full at its middle to nothing at its ends; the forehead's grows from nothing
.30 of eye corner to chin height above the eye corners to full at .45, holds to .70, then eases off over the scalp),
as wide as a pair of face points or a share of their spread (eased to nothing past it), in front of the face's widest
points; the lids and the outer eye corners keep still (KEEP); the weights are smoothed over the mesh's edges so
the skin moves in one soft sheet and brought back to a peak of 1; the brow ridge and the nose's root move along each point's normal, the forehead straight forward (or back), by
each key's MOVE at dial 1; save.

Works with: tools/facemake.py (step_build calls this after rig/quarterfill.py), tools/facetune.py (tunes the keys as
dials), rig/tunerender.py (sets them per render), rig/quarterfill.py (the same build for the three-quarter outline).
"""

import json
import math
import sys

import bpy
import numpy as np

FOREHEAD, ROOT, CORNERS, CHIN = 151, 168, (33, 263), 152
KEYS = {
    'brow-ridge': {'band': (FOREHEAD, ROOT), 'across': ((70, 300), 1.0), 'move': 0.004, 'normal': True},
    'nose-root': {'band': ('share', 0.11, 0.27), 'across': ((133, 362), 0.6), 'move': 0.006, 'normal': True},
}
FOREHEAD_KEY = {'ramp': (0.35, 0.48, 0.70), 'across': ((54, 284), 1.0), 'move': 0.008}
WAYS = {'brow-ridge': (('out', 1.0),)}
ACROSS_EASE = 0.008
SCALP_EASE = 0.025
WIDEST = (234, 454)
KEEP = (159, 145, 386, 374, 33, 263)
KEEP_R = (0.010, 0.018)
SMOOTH = {'nose-root': 3}


def ease(t):
    """1 at 0, 0 at 1 and past it, eased (cosine squared)."""
    t = np.clip(t, 0.0, 1.0)
    return np.cos(t * math.pi / 2) ** 2


def band_weight(z, top, low):
    """Each point's share of a band from height top down to height low: full at the middle, none at the ends."""
    mid, half = (top + low) / 2, max(abs(top - low) / 2, 1e-6)
    return ease(np.abs(z - mid) / half)


def ramp_weight(z, start, full, top):
    """The forehead's share: none up to start, eased to full at full, full to top, then easing off over the
    scalp."""
    up = 1 - ease((z - start) / max(full - start, 1e-6))
    return np.where(z <= top, up, ease((z - top) / SCALP_EASE))


def smooth(w, edges, n, passes):
    """The weights averaged with their neighbours' passes times along the mesh's edges."""
    deg = np.bincount(edges.ravel(), minlength=n).astype(float) + 1.0
    for _ in range(passes):
        acc = w.copy()
        np.add.at(acc, edges[:, 0], w[edges[:, 1]])
        np.add.at(acc, edges[:, 1], w[edges[:, 0]])
        w = acc / deg
    return w


def across_weight(x, pts, across):
    """Each point's share by how far it is from the middle: full within the reach, eased to nothing past it."""
    (a, b), share = across
    reach = share * np.mean([abs(pts[a][0]), abs(pts[b][0])])
    return ease((np.abs(x) - reach) / ACROSS_EASE)


def weights(base, pts):
    """The share of the move each point takes for each key, before the smoothing: {key: weights}."""
    back = np.mean([pts[i][1] for i in WIDEST])
    face = (base[:, 1] < back).astype(float)
    for i in KEEP:
        r = np.linalg.norm(base - pts[i], axis=1)
        face *= 1 - ease((r - KEEP_R[0]) / (KEEP_R[1] - KEEP_R[0]))
    eye = np.mean([pts[i][2] for i in CORNERS])
    h = max(eye - pts[CHIN][2], 1e-6)
    z = base[:, 2]
    out = {}
    for name, k in KEYS.items():
        band = k['band']
        top, low = (eye + band[2] * h, eye + band[1] * h) if band[0] == 'share' else (pts[band[0]][2], pts[band[1]][2])
        out[name] = face * across_weight(base[:, 0], pts, k['across']) * band_weight(z, top, low)
    start, full, top = (eye + f * h for f in FOREHEAD_KEY['ramp'])
    out['forehead'] = face * across_weight(base[:, 0], pts, FOREHEAD_KEY['across']) * ramp_weight(z, start, full, top)
    return out


def point_ids():
    """Every face point this tool reads."""
    ids = {FOREHEAD, ROOT, CHIN, *CORNERS, *WIDEST, *KEEP, *FOREHEAD_KEY['across'][0]}
    for k in KEYS.values():
        ids |= set(k['across'][0]) | ({k['band'][0], k['band'][1]} if k['band'][0] != 'share' else set())
    return ids


def key_move(name):
    """How far a key moves at dial 1 (metres), and whether along each point's normal."""
    k = KEYS.get(name)
    return (k['move'], True) if k else (FOREHEAD_KEY['move'], False)


def main(argv):
    """Adds the keys, or exits 2 when the head has no body mesh with shape keys."""
    blend, fit = argv[:2]
    bpy.ops.wm.open_mainfile(filepath=blend)
    body = bpy.data.objects.get('body')
    keys = body.data.shape_keys.key_blocks if body and body.data.shape_keys else None
    if keys is None:
        print('profilefill: no body mesh with shape keys in %s' % blend)
        return 2
    me = body.data
    n = len(me.vertices)
    base, nrm, ed = np.empty(n * 3), np.empty(n * 3), np.empty(len(me.edges) * 2, dtype=np.int64)
    keys[0].data.foreach_get('co', base)
    me.vertices.foreach_get('normal', nrm)
    me.edges.foreach_get('vertices', ed)
    base, nrm, ed = base.reshape(-1, 3), nrm.reshape(-1, 3), ed.reshape(-1, 2)
    with open(fit, encoding='utf-8') as fi:
        idx = json.load(fi)['idx']
    pts = {i: base[idx[i]] for i in point_ids()}
    ahead = np.tile([0.0, -1.0, 0.0], (n, 1))
    for name, w in weights(base, pts).items():
        w = smooth(w, ed, n, SMOOTH.get(name, 12))
        w *= 1.0 / max(w.max(), 1e-9)
        move, normal = key_move(name)
        way = nrm if normal else ahead
        for side, sign in WAYS.get(name, (('out', 1.0), ('in', -1.0))):
            kname = 'tune:%s-%s' % (name, side)
            k = keys.get(kname) or body.shape_key_add(name=kname, from_mix=False)
            k.data.foreach_set('co', (base + way * (sign * move * w)[:, None]).ravel())
        print('profilefill: %s on %d points, %.1f mm at most' % (name, (w > 0.05).sum(), 1000 * move))
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_mainfile()
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[sys.argv.index('--') + 1 :]))
