"""Rim skirt: a grafted head's open bottom rim is eased and carried down into the clothes below (L1189).

A head joined onto a separately shaped body leaves its bottom rim (a hood edge, a collar line) ragged, with a gap to
the scarf or collar below; the gap shows the dark inside of the body as a jagged black band under the chin. This tool
first smooths the head's points below --smooth-z (--iters passes), then extrudes every open edge below --z down by
--drop in --steps rings, drawing each ring --pull of the way towards the neck line at (--cx, --cy), so the rim tucks
into the clothes. The new band keeps the rim's paint (its UVs) and weights.

Usage: blender --background --python tools/rimskirt.py -- in.blend out.blend --z 1.26 [--drop 0.06] [--pull 0.2]
    [--cx 0] [--cy -0.03] [--steps 2] [--smooth-z 1.235] [--iters 40] [--mesh head]

Flow: open the blend, smooth the rim points, find the open edges below --z, extrude them ring by ring, save out.blend;
then run tools/stretchcheck.py on the export (the band must not stretch in any move).
Works with: the head graft (the head it changes), tools/lockend.py (the same smoothing for hair locks).
"""

import sys

import numpy as np

DROP = 0.06
PULL = 0.2


def flag(a, name, default):
    """Read the value after a --name flag in the argument list a, or the default."""
    return type(default)(a[a.index(name) + 1]) if name in a else default


def smooth_rim(bm, o, zmax, iters):
    """Smooth the bmesh points below zmax (world) iters times; returns how many points moved."""
    import bmesh

    W = np.array(o.matrix_world)
    vs = [v for v in bm.verts if (W[:3, :3] @ np.array(v.co) + W[:3, 3])[2] < zmax]
    for _ in range(iters):
        bmesh.ops.smooth_vert(bm, verts=vs, factor=0.5, use_axis_x=True, use_axis_y=True, use_axis_z=True)
    return len(vs)


def extrude_rim(bm, o, zmax, drop, pull, cx, cy, steps):
    """Extrude the open edges below zmax down by drop in steps rings, pulled towards (cx, cy)."""
    import bmesh

    Wm = o.matrix_world
    Wi = Wm.inverted()
    edges = [e for e in bm.edges if e.is_boundary and all((Wm @ v.co).z < zmax for v in e.verts)]
    count = len(edges)
    for _ in range(steps):
        r = bmesh.ops.extrude_edge_only(bm, edges=edges)
        for v in [g for g in r['geom'] if isinstance(g, bmesh.types.BMVert)]:
            w = Wm @ v.co
            w.z -= drop / steps
            f = pull / steps
            w.x += (cx - w.x) * f
            w.y += (cy - w.y) * f
            v.co = Wi @ w
        edges = [g for g in r['geom'] if isinstance(g, bmesh.types.BMEdge) and g.is_boundary]
    return count


def main():
    """Ease and extend the head rim of the blend named on the command line and save the result."""
    import bpy
    import bmesh

    a = sys.argv[sys.argv.index('--') + 1 :]
    bpy.ops.wm.open_mainfile(filepath=a[0])
    o = bpy.context.scene.objects[flag(a, '--mesh', 'head')]
    me = o.data
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.verts.ensure_lookup_table()
    z = flag(a, '--z', 1.26)
    n = smooth_rim(bm, o, flag(a, '--smooth-z', z - 0.025), flag(a, '--iters', 40))
    e = extrude_rim(
        bm,
        o,
        z,
        flag(a, '--drop', DROP),
        flag(a, '--pull', PULL),
        flag(a, '--cx', 0.0),
        flag(a, '--cy', -0.03),
        flag(a, '--steps', 2),
    )
    print('rimskirt: %d points smoothed, %d rim edges carried down' % (n, e))
    bm.normal_update()
    bm.to_mesh(me)
    bm.free()
    me.update()
    bpy.ops.wm.save_as_mainfile(filepath=a[1])


if __name__ == '__main__':
    main()
