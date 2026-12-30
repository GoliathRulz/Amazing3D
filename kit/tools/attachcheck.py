import sys
import os
import json
import bpy
import numpy as np
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree

argv = sys.argv[sys.argv.index('--') + 1 :]


def flag(n, d=None):
    return argv[argv.index(n) + 1] if n in argv else d


bpy.ops.wm.open_mainfile(filepath=os.path.abspath(argv[0]))
hover_max = float(flag('--hover', 0.03))
touch = float(flag('--touch', 0.002))
sunk_max = float(flag('--sunk', 0.03))
dg = bpy.context.evaluated_depsgraph_get()


def world(o):
    ev = o.evaluated_get(dg)
    me = ev.to_mesh()
    M = o.matrix_world
    V = [M @ v.co for v in me.vertices]
    F = [tuple(p.vertices) for p in me.polygons]
    ev.to_mesh_clear()
    return V, F


def bvh_of(objs):
    V, F, off = [], [], 0
    for o in objs:
        v, f = world(o)
        V += v
        F += [tuple(i + off for i in t) for t in f]
        off += len(v)
    return BVHTree.FromPolygons(V, F, all_triangles=False)


def inside(bvh, p, open_=False):
    best = (False, 1e9)
    for k, b in enumerate(bvh if isinstance(bvh, list) else [bvh]):
        loc, nrm, _, d = b.find_nearest(p)
        if loc is None:
            continue
        if (p - loc).dot(nrm) < 0 and ((k == 0 and not open_) or d < 0.012):
            return True, d
        best = (False, min(best[1], d))
    return best


body = bpy.data.objects['body']
bb = bvh_of([body])
under = [
    o
    for o in bpy.data.objects
    if o.type == 'MESH' and o.name.startswith('part_') and o.get('attach') is None and not o.get('undressed')
]


def closed(o):
    ec = {}
    for p in o.data.polygons:
        vs = list(p.vertices)
        for a, b in zip(vs, vs[1:] + vs[:1]):
            k = (min(a, b), max(a, b))
            ec[k] = ec.get(k, 0) + 1
    return all(c != 1 for c in ec.values())


under = [o for o in under if closed(o)]
body_open = not closed(body)
bu = [
    bvh_of([o]) for o in [body] + under
]

BV_, _ = world(body)
bkd = KDTree(len(BV_))
for i_, v_ in enumerate(BV_):
    bkd.insert(v_, i_)
bkd.balance()
bgn = {g.index: g.name for g in body.vertex_groups}


def top(groups, names):
    g = max((g for g in groups if g.weight > 1e-4), key=lambda g: g.weight, default=None)
    return names.get(g.group) if g else None


def same_bone(o, V):
    on = {g.index: g.name for g in o.vertex_groups}
    own = o.parent_bone if o.parent_type == 'BONE' else None
    out = np.ones(len(V), bool)
    if not on and not own:
        return out
    for i, p in enumerate(V):
        if i >= len(o.data.vertices):
            break
        a = top(o.data.vertices[i].groups, on) or own
        _, bi, _ = bkd.find(p)
        out[i] = a is None or a == top(body.data.vertices[bi].groups, bgn)
    return out


rep, fail = {}, 0
objs = [
    o
    for o in bpy.data.objects
    if o.type == 'MESH' and (o.get('attach') or o.name == 'tail') and not o.get('undressed') and not o.hide_render
]
for o in objs:
    kind = o.get('attach', 'grown')
    V, F = world(o)
    r = {'kind': kind, 'points': len(V)}
    if kind == 'grown':
        st = [inside(bb, p) for p in V]
        ins = np.array([s[0] for s in st])
        d = np.array([s[1] for s in st])
        Va = np.array([tuple(p) for p in V])
        root = Va[ins].mean(0) if ins.any() else Va.mean(0)
        zone = np.linalg.norm(Va - root, axis=1) < 0.3 * np.linalg.norm(Va.max(0) - Va.min(0))
        hov = (~ins) & (d > 0.001) & (d < 0.015) & zone
        hov &= same_bone(o, V)
        r.update(buried=round(float(ins.mean()), 3), hovering=round(float(hov.mean()), 3))
        ok = ins.any() and hov.mean() <= hover_max
        r['why'] = (
            ''
            if ok
            else (
                'no root inside the body'
                if not ins.any()
                else '%.0f%% of it hovers 1-15 mm off the skin (a gap under it)' % (100 * hov.mean())
            )
        )
    elif kind == 'on':
        st = [inside(bu, p, body_open) for p in V]
        ins = np.array([s[0] for s in st])
        d = np.array([s[1] for s in st])
        near = float(d[~ins].min()) if (~ins).any() else 0.0
        r.update(sunk=round(float(ins.mean()), 3), nearest_mm=round(1000 * near, 1))
        ok = ins.mean() <= sunk_max and (near <= touch or ins.any())
        r['why'] = (
            ''
            if ok
            else (
                '%.0f%% of it is inside what it rests on (sunk)' % (100 * ins.mean())
                if ins.mean() > sunk_max
                else 'floats %.1f mm off' % (1000 * near)
            )
        )
    elif kind.startswith('hang:'):
        tgt = bpy.data.objects.get(kind.split(':', 1)[1])
        tb = bvh_of([tgt]) if tgt else None
        near = min((tb.find_nearest(p)[3] for p in V[:: max(1, len(V) // 2000)]), default=1e9) if tb else 1e9
        ok = near <= 0.003
        r.update(target=tgt.name if tgt else None, gap_mm=round(1000 * near, 1))
        r['why'] = '' if ok else 'hangs %.1f mm away from %s' % (1000 * near, tgt.name if tgt else '?')
    elif kind.startswith('through:'):
        tgt = bpy.data.objects.get(kind.split(':', 1)[1])
        hits = bvh_of([o]).overlap(bvh_of([tgt])) if tgt else []
        ok = bool(hits)
        r.update(target=tgt.name if tgt else None, crossings=len(hits))
        r['why'] = '' if ok else 'does not pass through %s' % (tgt.name if tgt else '?')
    else:
        ok = True
        r['why'] = 'unknown kind'
    r['pass'] = bool(ok)
    rep[o.name] = r
    fail += 0 if ok else 1
    print(
        'attach %-16s %-14s %s %s'
        % (
            o.name,
            kind,
            'ok  ' if ok else 'FAIL',
            {k: v for k, v in r.items() if k not in ('kind', 'pass', 'why', 'points')},
        )
        + ('  ' + r['why'] if r['why'] else '')
    )
if flag('--out'):
    json.dump({'file': argv[0], 'objects': rep, 'pass': fail == 0}, open(flag('--out'), 'w'), indent=1)
print('attachcheck: %s' % ('PASS' if fail == 0 else 'FAIL, %d pieces' % fail))
sys.exit(0 if fail == 0 else 1)
