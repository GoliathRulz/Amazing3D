import sys
import os
import json
import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

argv = sys.argv[sys.argv.index('--') + 1 :]
src = argv[0]


def flag(n, d=None):
    return argv[argv.index(n) + 1] if n in argv else d


bpy.ops.wm.open_mainfile(filepath=os.path.abspath(src))
reach = float(flag('--reach', 0.08))
ering = int(flag('--edge', 5))
shapes = [s for s in flag('--shapes', 'rest;all=1;all=-1').split(';') if s]
body = bpy.data.objects['body']
cloth = [
    o
    for o in bpy.data.objects
    if o.type == 'MESH' and o.name.startswith(('part_', 'hand_')) and not o.get('undressed') and not o.hide_render
]
if not cloth:
    print('fitcheck: no clothes (a bare build): nothing to test')
    sys.exit(0)
ca = body.data.attributes.get('bare_cover')
if ca is None:
    print('fitcheck: the body has no bare_cover (run rig/bare.py first)')
    sys.exit(2)
nV = len(body.data.vertices)
cov = np.zeros(nV)
ca.data.foreach_get('value', cov)
cov = cov > 0.5
E = np.zeros(len(body.data.edges) * 2, int)
body.data.edges.foreach_get('vertices', E)
E = E.reshape(-1, 2)
inner = cov.copy()
for _ in range(ering):
    bad = ~inner
    nb = np.zeros(nV, bool)
    nb[E[:, 0][bad[E[:, 1]]]] = True
    nb[E[:, 1][bad[E[:, 0]]]] = True
    inner &= ~nb


def loops(me):
    """the open edges of a mesh, as the number of boundary loops"""
    ec = {}
    for p in me.polygons:
        vs = list(p.vertices)
        for a, b in zip(vs, vs[1:] + vs[:1]):
            k = (min(a, b), max(a, b))
            ec[k] = ec.get(k, 0) + 1
    be = [k for k, c in ec.items() if c == 1]
    par = {}

    def f(x):
        while par.get(x, x) != x:
            x = par[x]
        return x

    for a, b in be:
        par[f(a)] = f(b)
    return len({f(a) for a, _ in be})


def keyed(o):
    return o.data.shape_keys.key_blocks if o.data.shape_keys else []


def set_shape(s):
    vals = {}
    for t in s.split(','):
        if t == 'rest' or not t:
            continue
        k, v = t.split('=')
        vals[k] = float(v)
    for o in (
        [body]
        + cloth
        + [o for o in bpy.data.objects if o.type == 'MESH' and (o.name.startswith('hand_') or o.name == 'tail')]
    ):
        for kb in keyed(o)[1:]:
            kb.value = vals.get(kb.name, vals.get('all', 0.0))
    bpy.context.view_layer.update()


def world(o):
    dg = bpy.context.evaluated_depsgraph_get()
    ev = o.evaluated_get(dg)
    me = ev.to_mesh()
    n = len(me.vertices)
    co = np.zeros(n * 3)
    me.vertices.foreach_get('co', co)
    co = co.reshape(-1, 3)
    nn = np.zeros(n * 3)
    me.vertex_normals.foreach_get('vector', nn)
    nn = nn.reshape(-1, 3)
    M = np.array(o.matrix_world)
    co = co @ M[:3, :3].T + M[:3, 3]
    R = M[:3, :3]
    nn = nn @ np.linalg.inv(R)
    nn /= np.maximum(np.linalg.norm(nn, axis=1, keepdims=True), 1e-9)
    tris = [tuple(p.vertices) for p in me.polygons]
    ev.to_mesh_clear()
    return co, nn, tris


rep = {'file': src, 'pieces': {o.name: {'open_edges': loops(o.data)} for o in cloth}, 'shapes': {}}
fail = 0


def cloth_bvh():
    allv, allf, off = [], [], 0
    for o in cloth:
        c, _, t = world(o)
        allv += [tuple(p) for p in c]
        allf += [tuple(i + off for i in f) for f in t]
        off += len(c)
    return BVHTree.FromPolygons(allv, allf, all_triangles=False)


arms_ = [o for o in bpy.data.objects if o.type == 'ARMATURE']
for a_ in arms_:
    a_.data.pose_position = 'REST'
set_shape('rest')
V0, N0, _ = world(body)
b0 = cloth_bvh()
base = np.array(
    [b0.ray_cast(Vector(V0[i]) + Vector(N0[i]) * 0.0005, Vector(N0[i]), reach)[0] is not None for i in range(nV)], bool
)
for a_ in arms_:
    a_.data.pose_position = 'POSE'
bpy.context.view_layer.update()
for s in shapes:
    set_shape(s)
    V, Nn, _ = world(body)
    allv, allf, off = [], [], 0
    for o in cloth:
        c, _, t = world(o)
        allv += [tuple(p) for p in c]
        allf += [tuple(i + off for i in f) for f in t]
        off += len(c)
    bvh = BVHTree.FromPolygons(allv, allf, all_triangles=False)
    tl = bpy.data.objects.get('tail')
    idx = np.nonzero(inner)[0]
    pokes, holes, opening = [], [], []
    if tl is not None and not tl.get('undressed'):
        from mathutils import kdtree

        tc_, _, _ = world(tl)
        kt = kdtree.KDTree(len(tc_))
        for k_, q in enumerate(tc_):
            kt.insert(Vector(q), k_)
        kt.balance()
        tg = float(flag('--tail-gap', 0.04))
        idx = np.array([i for i in idx if kt.find(Vector(V[i]))[2] > tg], int)
    for i in idx:
        p = Vector(V[i])
        n = Vector(Nn[i])
        if bvh.ray_cast(p + n * 0.0005, n, reach)[0] is not None:
            continue
        if bvh.ray_cast(p - n * 0.0005, -n, 0.03)[0] is not None:
            pokes.append(i)
        elif base[i]:
            holes.append(i)
        else:
            opening.append(i)

    def where(ix):
        if not ix:
            return []
        z = V[ix, 2]
        h, e = np.histogram(z, bins=np.arange(0, 2.0, 0.1))
        return ['z %.1f-%.1f: %d' % (e[k], e[k + 1], h[k]) for k in range(len(h)) if h[k]]

    rep['shapes'][s] = {
        'tested': int(len(idx)),
        'seen_into_openings': len(opening),
        'pokes': len(pokes),
        'holes': len(holes),
        'pokes_at': where(pokes),
        'holes_at': where(holes),
        'poke_samples': [[round(float(q), 3) for q in V[i]] for i in pokes[:: max(1, len(pokes) // 30)]],
        'hole_samples': [[round(float(q), 3) for q in V[i]] for i in holes[:: max(1, len(holes) // 30)]],
    }
    fail += len(pokes) + len(holes)
    print(
        'fitcheck %-18s %6d covered points tested: %5d pokes, %5d holes (%d bare at rest too: seen into an opening) %s'
        % (s, len(idx), len(pokes), len(holes), len(opening), '' if not (pokes or holes) else '<- FAIL')
    )
    for w in where(pokes)[:6]:
        print('    pokes  ' + w)
    for w in where(holes)[:6]:
        print('    holes  ' + w)
for o in cloth:
    print('  %-16s %d open edge loops' % (o.name, rep['pieces'][o.name]['open_edges']))
rep['pass'] = fail == 0
if flag('--out'):
    json.dump(rep, open(flag('--out'), 'w'), indent=1)
print('fitcheck: %s' % ('PASS' if fail == 0 else 'FAIL, %d points' % fail))
sys.exit(0 if fail == 0 else 1)
