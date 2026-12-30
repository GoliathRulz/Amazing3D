"""Lock ends: hair locks that end in round beads are smoothed into tapered ends (L1188).

A shape run often closes a long lock of hair by the ear with a round knob, which reads as an earring when the painting
has plain hair there. This tool smooths the head mesh's points inside a box (farther than --x from the middle line,
below --z, behind --y; metres, -y forward) many times, so each knob melts into the lock. Geometry only: a repaint by
UV mask spreads over the face, because the head's UV islands are not split by part.

Usage: blender --background --python tools/lockend.py -- in.blend out.blend --x 0.13 --z 1.17 --y -0.24 [--iters 60]
    [--mesh head]

Flow: open the blend, select the head points in the box (world space), smooth them, save out.blend.
Works with: the head graft (the head mesh it changes), tools/rimskirt.py (the same smoothing at the head's rim).
"""

import sys

import numpy as np

ITERS = 60


def flag(a, name, default):
    """Read the value after a --name flag in the argument list a, or the default."""
    return type(default)(a[a.index(name) + 1]) if name in a else default


def main():
    """Smooth the head points inside the box given on the command line and save the blend."""
    import bpy
    import bmesh

    a = sys.argv[sys.argv.index('--') + 1 :]
    bpy.ops.wm.open_mainfile(filepath=a[0])
    o = bpy.context.scene.objects[flag(a, '--mesh', 'head')]
    me = o.data
    W = np.array(o.matrix_world)
    P = np.array([v.co[:] for v in me.vertices]) @ W[:3, :3].T + W[:3, 3]
    sel = (
        (np.abs(P[:, 0]) > flag(a, '--x', 0.13)) & (P[:, 2] < flag(a, '--z', 1.17)) & (P[:, 1] > flag(a, '--y', -0.24))
    )
    print('lockend: %d points in the box' % sel.sum())
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.verts.ensure_lookup_table()
    vs = [bm.verts[i] for i in np.nonzero(sel)[0]]
    for _ in range(flag(a, '--iters', ITERS)):
        bmesh.ops.smooth_vert(bm, verts=vs, factor=0.5, use_axis_x=True, use_axis_y=True, use_axis_z=True)
    bm.to_mesh(me)
    bm.free()
    me.update()
    bpy.ops.wm.save_as_mainfile(filepath=a[1])


if __name__ == '__main__':
    main()
