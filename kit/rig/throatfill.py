"""rig/throatfill.py - adds the tune:fill shape key to a built head (L1393): head/head-fat-incr's offsets kept only
under the chin and down the throat's front, so the tuner can fill the corner under the chin without widening the
jaw. Run inside Blender's Python (bpy).

    python3 rig/throatfill.py -- <built.blend> <fit.json>

fit.json is tools/facefit.py's fit ({"idx": [body vertex per face point, ...]}); its point 152 is the chin's foot.
Flow: open the blend; take the body's tune:head/head-fat-incr key less its basis; weigh each point by three smooth
fades round the chin's foot (across, height and depth, FILL_*); write the result as the key tune:fill at the same
one-step size; save the blend in place.

Works with: tools/facemake.py (step_build calls this after rig/human.py), tools/facetune.py (tunes tune:fill as a dial),
rig/tunerender.py (sets it per render).
"""

import json
import sys

import bpy
import numpy as np

SOURCE = 'tune:head/head-fat-incr'
FILL_ACROSS, FILL_UP, FILL_BACK = (0.012, 0.030), 0.006, 0.015


def fade(v, full, gone):
    """1 at or before full, 0 at or past gone, smooth between (either way round)."""
    t = np.clip((v - full) / (gone - full), 0.0, 1.0)
    return 1.0 - t * t * (3.0 - 2.0 * t)


def main(argv):
    """Adds the key, or exits 2 when the head has no source key."""
    blend, fit = argv[:2]
    bpy.ops.wm.open_mainfile(filepath=blend)
    body = bpy.data.objects.get('body')
    keys = body.data.shape_keys.key_blocks if body and body.data.shape_keys else None
    if keys is None or SOURCE not in keys:
        print('throatfill: no %s key on the body in %s' % (SOURCE, blend))
        return 2
    n = len(body.data.vertices)
    base, src = np.empty(n * 3), np.empty(n * 3)
    keys[0].data.foreach_get('co', base)
    keys[SOURCE].data.foreach_get('co', src)
    base, src = base.reshape(-1, 3), src.reshape(-1, 3)
    foot = base[json.load(open(fit))['idx'][152]]
    d = base - foot
    w = fade(np.abs(d[:, 0]), *FILL_ACROSS) * fade(d[:, 2], 0.0, FILL_UP) * fade(d[:, 1], FILL_BACK, 0.0)
    w[d[:, 1] < 0] = 0.0
    k = keys.get('tune:fill') or body.shape_key_add(name='tune:fill', from_mix=False)
    k.data.foreach_set('co', (base + (src - base) * w[:, None]).ravel())
    print(
        'throatfill: tune:fill on %d points, %.1f mm at most'
        % ((w > 0.01).sum(), 1000 * np.abs((src - base) * w[:, None]).max())
    )
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_mainfile()
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[sys.argv.index('--') + 1 :]))
