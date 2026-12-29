"""rig/nosewing.py - adds the tune:nose-wing shape key to a built head (L1406): each nostril's wing rounded out as a
bulb, with a crease behind and above it, so the tuner can match a side art whose nose has a clear round wing. No
MakeHuman target makes one (nose-volume-incr swells the whole nose, nose-flaring-incr widens it), and the fit's face
points carry none. Run inside Blender's Python (bpy).

    python3 rig/nosewing.py -- <built.blend> <fit.json>

fit.json is tools/facefit.py's fit ({"idx": [body vertex per face point, ...]}); MediaPipe's WING points sit on each
nostril's wing. Flow: open the blend; per side, the wing's centre is the middle of its WING points moved by WING_SHIFT; every body point
moves along its own normal: out by a smooth bump within WING_R of the centre (WING_OUT at it), and in by CREASE_IN on
a thin arc at CREASE_R, kept only behind the centre, from the wing's top to its foot; write the key; save.

Works with: tools/facemake.py (step_build calls this after rig/human.py), tools/facetune.py (tunes tune:nose-wing as a
dial), rig/tunerender.py (sets it per render).
"""

import json
import sys

import bpy
import numpy as np

WING = ([48, 64, 102], [278, 294, 331])
WING_SHIFT = (0.0038, 0.0006)
WING_R = 0.0065
WING_OUT = 0.003
CREASE_R, CREASE_W = 0.007, 0.0012
CREASE_IN = 0.0012
CREASE_BACK = -0.001


def main(argv):
    """Adds the key, or exits 2 when the head has no body mesh with shape keys."""
    blend, fit = argv[:2]
    bpy.ops.wm.open_mainfile(filepath=blend)
    body = bpy.data.objects.get('body')
    keys = body.data.shape_keys.key_blocks if body and body.data.shape_keys else None
    if keys is None:
        print('nosewing: no body mesh with shape keys in %s' % blend)
        return 2
    n = len(body.data.vertices)
    base, nrm = np.empty(n * 3), np.empty(n * 3)
    keys[0].data.foreach_get('co', base)
    body.data.vertices.foreach_get('normal', nrm)
    base, nrm = base.reshape(-1, 3), nrm.reshape(-1, 3)
    idx = json.load(open(fit))['idx']
    move = np.zeros(n)
    for side in WING:
        c = base[[idx[i] for i in side]].mean(0) + [0.0, -WING_SHIFT[0], WING_SHIFT[1]]
        d = base - c
        r = np.linalg.norm(d, axis=1)
        move += np.clip(1 - (r / WING_R) ** 2, 0, 1) ** 2
        arc = np.exp(-(((r - CREASE_R) / CREASE_W) ** 2))
        arc[(d[:, 1] < CREASE_BACK) | (r > CREASE_R + 3 * CREASE_W)] = 0.0
        move -= arc * CREASE_IN / WING_OUT
    k = keys.get('tune:nose-wing') or body.shape_key_add(name='tune:nose-wing', from_mix=False)
    k.data.foreach_set('co', (base + nrm * (WING_OUT * move)[:, None]).ravel())
    print(
        'nosewing: tune:nose-wing on %d points, %.1f mm out and %.1f mm in at most'
        % ((np.abs(move) > 0.01).sum(), 1000 * WING_OUT * move.max(), -1000 * WING_OUT * move.min())
    )
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_mainfile()
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[sys.argv.index('--') + 1 :]))
