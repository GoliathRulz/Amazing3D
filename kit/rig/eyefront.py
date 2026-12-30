"""rig/eyefront.py - adds the tune:eye-front shape key to a built head (L1399): each eye with its lids, lashes and the
socket's rim brought forward together, so the tuner can match a side art whose lids stand further out than the model's
(two test heads' sat 5 to 6 mm behind; eye:forward moves the ball alone and pokes it through the lids past
0.5 mm, L1395). Run inside Blender's Python (bpy).

    python3 rig/eyefront.py -- <built.blend>

Flow: open the blend; find each eyeball's centre from the 'eyes' mesh (its two halves by side); on every mesh with
shape keys (body, eyes, lashes), weigh each point by a smooth fade of its distance from the nearer eye's centre across
the face (full to FRONT_REACH[0], gone by FRONT_REACH[1]) and by depth (none behind the centre, full FRONT_DEPTH in
front of it), and any point within LID_TOUCH of a ball fully (L1427); move it EYE_FRONT forward (-y) times its weight; write the key; save the blend in place.

Works with: tools/facemake.py (step_build calls this after rig/human.py), tools/facetune.py (tunes tune:eye-front as a
dial), rig/tunerender.py (sets it per render).
"""

import sys

import bpy
import numpy as np
from scipy.spatial import cKDTree

EYE_FRONT = 0.0048
FRONT_REACH = (0.010, 0.036)
FRONT_DEPTH = 0.006
LID_TOUCH = (0.002, 0.006)
MESHES = ('body', 'eyes', 'lashes')


def fade(v, full, gone):
    """1 at or before full, 0 at or past gone, smooth between (either way round)."""
    t = np.clip((v - full) / (gone - full), 0.0, 1.0)
    return 1.0 - t * t * (3.0 - 2.0 * t)


def coords(o):
    """A mesh's basis points as an (n, 3) array."""
    keys = o.data.shape_keys.key_blocks
    co = np.empty(len(o.data.vertices) * 3)
    keys[0].data.foreach_get('co', co)
    return co.reshape(-1, 3)


def main(argv):
    """Adds the key, or exits 2 when the head has no eyes mesh with shape keys."""
    bpy.ops.wm.open_mainfile(filepath=argv[0])
    eyes = bpy.data.objects.get('eyes')
    if eyes is None or eyes.data.shape_keys is None:
        print('eyefront: no eyes mesh with shape keys in %s' % argv[0])
        return 2
    e = coords(eyes)
    centres = [e[e[:, 0] > 0].mean(0), e[e[:, 0] <= 0].mean(0)]
    balls = cKDTree(e)
    most = 0
    for name in MESHES:
        o = bpy.data.objects.get(name)
        if o is None or o.data.shape_keys is None:
            continue
        base = coords(o)
        w = np.zeros(len(base))
        for c in centres:
            d = base - c
            w = np.maximum(w, fade(np.hypot(d[:, 0], d[:, 2]), *FRONT_REACH) * fade(-d[:, 1], FRONT_DEPTH, 0.0))
        w = np.maximum(w, fade(balls.query(base)[0], *LID_TOUCH))
        if name == 'eyes':
            w[:] = 1.0
        k = o.data.shape_keys.key_blocks.get('tune:eye-front') or o.shape_key_add(name='tune:eye-front', from_mix=False)
        co = base.copy()
        co[:, 1] -= EYE_FRONT * w
        k.data.foreach_set('co', co.ravel())
        most = max(most, int((w > 0.01).sum()))
        print('eyefront: %s %d points moved, %.1f mm at most' % (name, (w > 0.01).sum(), 1000 * EYE_FRONT * w.max()))
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_mainfile()
    return 0 if most else 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[sys.argv.index('--') + 1 :]))
