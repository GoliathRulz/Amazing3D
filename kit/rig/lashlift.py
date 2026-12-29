"""rig/lashlift.py - adds the tune:lash-lift shape key to a built head's lashes (L1396): every upper strand raised by
LIFT, whole, so its length and curl hold and the lower strands stay put. Run inside Blender's Python (bpy).

    python3 rig/lashlift.py -- <built.blend>

Flow: open the blend; split the 'lashes' mesh into strands (the pieces its edges join); take each strand's root as its
rearmost point (the face looks toward -y); cut the roots' heights at the widest gap between neighbours, upper above;
write Basis plus LIFT in z on the upper strands as tune:lash-lift; save the blend in place. A head with no lashes is
left as it is.

Works with: tools/facemake.py (step_build calls this after rig/human.py), tools/facetune.py (tunes tune:lash-lift),
rig/tunerender.py (sets it per render).
"""

import sys

import bpy
import numpy as np

LIFT = 0.0005


def strands(me):
    """Each vertex's strand number: the pieces the mesh's edges join (a union of their ends)."""
    up = list(range(len(me.vertices)))

    def root(i):
        """The piece's first vertex, with the path to it shortened."""
        while up[i] != i:
            up[i] = up[up[i]]
            i = up[i]
        return i

    for e in me.edges:
        a, b = root(e.vertices[0]), root(e.vertices[1])
        if a != b:
            up[max(a, b)] = min(a, b)
    return np.array([root(i) for i in range(len(up))])


def main(argv):
    """Adds the key, or leaves a head with no lashes as it is."""
    bpy.ops.wm.open_mainfile(filepath=argv[0])
    o = bpy.data.objects.get('lashes')
    if o is None or not o.data.shape_keys:
        print('lashlift: no lashes with shape keys in %s: nothing to lift' % argv[0])
        return 0
    me = o.data
    base = np.empty(len(me.vertices) * 3)
    me.shape_keys.key_blocks[0].data.foreach_get('co', base)
    base = base.reshape(-1, 3)
    s = strands(me)
    ids = np.unique(s)
    roots = np.array([base[s == k][np.argmax(base[s == k][:, 1]), 2] for k in ids])
    order = np.sort(roots)
    cut = order[np.argmax(np.diff(order))] if len(order) > 1 else order[0] - 1
    upper = np.isin(s, ids[roots > cut])
    k = me.shape_keys.key_blocks.get('tune:lash-lift') or o.shape_key_add(name='tune:lash-lift', from_mix=False)
    co = base.copy()
    co[upper, 2] += LIFT
    k.data.foreach_set('co', co.ravel())
    print('lashlift: %d of %d strands lifted' % (int((roots > cut).sum()), len(ids)))
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_mainfile()
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[sys.argv.index('--') + 1 :]))
