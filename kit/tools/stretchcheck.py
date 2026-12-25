"""Stretch check: no edge of a rigged model grows past four times its rest length in any move (L1186).

A part weighted to bones that do not fit it (finger bones inside a solid hand, a neck bone across a collar) stretches
into slabs when the move plays. Outline and clash checks miss it: the slab stays inside the outline. This check plays
every clip of a glTF, samples six frames of each, and counts the edges of each body mesh longer than --max times
their rest length. Any count above zero fails.

Usage: blender --background --python tools/stretchcheck.py -- model.glb [more.glb ...] [--max 4] [--mesh body]

Flow: import each file, play each action on its armature at six frames, compare evaluated edge lengths with the rest
lengths, print one line per file (clip:count), exit 1 when any clip has a stretched edge, 2 when no file has a
skeleton (the check does not apply).
Works with: tools/handsolid.py (fixes the usual cause), tools/tiers.sh-style ship runs (run it on every tier).
"""

import sys

import numpy as np

SAMPLES = 6


def stretched(bpy, path, most, prefix):
    """Import one glTF and return {clip: worst count of stretched edges} over its body meshes, or None when it has no
    skeleton, so nothing in it can stretch."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=path)
    sc = bpy.context.scene
    arms = [o for o in sc.objects if o.type == 'ARMATURE']
    if not arms:
        return None
    arm = arms[0]
    out = {}
    for o in [o for o in sc.objects if o.type == 'MESH' and o.name.startswith(prefix)]:
        rest = np.array([v.co[:] for v in o.data.vertices])
        E = np.array([e.vertices[:] for e in o.data.edges])
        l0 = np.maximum(np.linalg.norm(rest[E[:, 0]] - rest[E[:, 1]], axis=1), 1e-5)
        for act in bpy.data.actions:
            arm.animation_data.action = act
            fr = act.frame_range
            worst = 0
            for t in np.linspace(fr[0], fr[1], SAMPLES):
                sc.frame_set(int(t))
                ev = o.evaluated_get(bpy.context.evaluated_depsgraph_get())
                m = ev.to_mesh()
                p = np.array([v.co[:] for v in m.vertices])
                ev.to_mesh_clear()
                r = np.linalg.norm(p[E[:, 0]] - p[E[:, 1]], axis=1) / l0
                worst = max(worst, int((r > most).sum()))
            out[act.name] = max(out.get(act.name, 0), worst)
    return out


def main():
    """Check every file named on the command line; exit 1 when any clip stretches an edge."""
    import bpy

    a = sys.argv[sys.argv.index('--') + 1 :]
    most = float(a[a.index('--max') + 1]) if '--max' in a else 4.0
    prefix = a[a.index('--mesh') + 1] if '--mesh' in a else 'body'
    files = [f for i, f in enumerate(a) if not f.startswith('--') and (i == 0 or a[i - 1] not in ('--max', '--mesh'))]
    bad = 0
    bare = 0
    for f in files:
        res = stretched(bpy, f, most, prefix)
        if res is None:
            bare += 1
            print('stretch', f.split('/')[-1], 'no skeleton')
            continue
        bad += sum(res.values())
        print('stretch', f.split('/')[-1], ' '.join('%s:%d' % kv for kv in sorted(res.items())))
    if bare == len(files):
        print('stretchcheck: does not apply: no skeleton, so nothing moves or stretches')
        sys.exit(2)
    print('stretchcheck: %s' % ('pass' if bad == 0 else 'FAIL, %d stretched edges' % bad))
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
