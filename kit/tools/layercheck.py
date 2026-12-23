import sys
import bpy
from mathutils.bvhtree import BVHTree

argv = sys.argv[sys.argv.index('--') + 1 :]
src = argv[0]


def flag(n, d):
    return float(argv[argv.index(n) + 1]) if n in argv else d


depth, most = flag('--depth', 0.006), int(flag('--most', 10))
bpy.ops.wm.open_mainfile(filepath=src)
dg = bpy.context.evaluated_depsgraph_get()


def world(o):
    e = o.evaluated_get(dg)
    me = e.to_mesh()
    V = [(o.matrix_world @ v.co) for v in me.vertices]
    F = [list(p.vertices) for p in me.polygons]
    e.to_mesh_clear()
    return V, F


meshes = [o for o in bpy.data.objects if o.type == 'MESH' and not o.hide_render and o.visible_get()]
under = [o for o in meshes if o.name == 'body' or o.get('kind') in ('skin', 'skirt')]
over = [o for o in meshes if o.get('kind') in ('tube', 'ellipsoid', 'cyl', 'lathe')]
trees = {}
rims = {}
for o in under:
    V, F = world(o)
    if F:
        trees[o.name] = BVHTree.FromPolygons([v[:] for v in V], F)
        from collections import Counter

        ec_ = Counter(tuple(sorted((f_[i], f_[(i + 1) % len(f_)]))) for f_ in F for i in range(len(f_)))
        rims[o.name] = (
            {
                fi
                for fi, f_ in enumerate(F)
                if any(ec_[tuple(sorted((f_[i], f_[(i + 1) % len(f_)])))] == 1 for i in range(len(f_)))
            }
            if o.name != 'body'
            else set()
        )
fails = []
for o in over:
    V, _ = world(o)
    worst = {}
    for p in V:
        for nm, t in trees.items():
            loc, nrm, fi, d = t.find_nearest(p, 0.03)
            if loc is None or fi in rims[nm]:
                continue
            if -(p - loc).dot(nrm) > depth:
                worst[nm] = worst.get(nm, 0) + 1
    for nm, n in sorted(worst.items(), key=lambda q: -q[1]):
        bad = n > most
        print('layercheck %-16s through %-16s %5d points%s' % (o.name, nm, n, '  <- FAIL' if bad else ''))
        if bad:
            fails.append('%s through %s' % (o.name, nm))
print('layercheck: %s' % ('PASS' if not fails else 'FAIL, ' + '; '.join(fails)))
sys.exit(1 if fails else 0)
