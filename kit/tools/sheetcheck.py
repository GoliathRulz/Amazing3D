import sys
import bpy
import numpy as np
from mathutils.bvhtree import BVHTree
from mathutils import Vector

a = sys.argv[sys.argv.index('--') + 1 :] if '--' in sys.argv else []


def flag(n, d=None):
    return a[a.index(n) + 1] if n in a else d


glb = a[0]
THIN = float(flag('--thin', 0.012))
CLEAR = float(flag('--clear', 0.02))
MINP = int(flag('--min', 40))
SKIP = [list(map(float, b.split(','))) for b in (flag('--skip') or '').split(';') if b]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=glb)
bodies = [o for o in bpy.data.objects if o.type == 'MESH' and o.name.split('.')[0] in ('carve', 'body')]
if not bodies:
    print('sheetcheck: no carve/body mesh in %s' % glb)
    sys.exit(1)
fail = False
for o in bodies:
    me = o.data
    M = o.matrix_world
    P = [M @ v.co for v in me.vertices]
    N = [(M.to_3x3() @ v.normal).normalized() for v in me.vertices]
    bvh = BVHTree.FromPolygons(P, [list(p.vertices) for p in me.polygons])
    thin = np.zeros(len(P), bool)
    for i, (p, n) in enumerate(zip(P, N)):
        h = bvh.ray_cast(p - n * 1e-4, -n, THIN)
        if h[0] is None:
            continue
        q = h[0] - n * 1e-4
        h2 = bvh.ray_cast(q, -n, CLEAR)
        if h2[0] is None:
            thin[i] = True
    if thin.any():
        dg_ = bpy.context.evaluated_depsgraph_get()
        hid_ = np.zeros(len(P), bool)
        others_ = [BVHTree.FromObject(m_, dg_) for m_ in bpy.data.objects if m_.type == 'MESH' and m_ is not o]

        def _cross(bv_, q_, d_):
            k_ = 0
            for _ in range(64):
                r_ = bv_.ray_cast(q_ + d_ * 1e-4, d_, 10.0)
                if r_[0] is None:
                    break
                k_ += 1
                q_ = r_[0]
            return k_

        for i in np.nonzero(thin)[0]:
            for bv_ in others_:
                if _cross(bv_, P[i], Vector((0, 0, 1))) % 2 and _cross(bv_, P[i], Vector((0, 0, -1))) % 2:
                    hid_[i] = True
                    break
        if hid_.any():
            print(
                'sheetcheck: %s: %d thin points sealed inside another mesh, never seen, not counted (L929)'
                % (o.name, hid_.sum())
            )
        thin &= ~hid_
    W = np.array([[p.x, p.y, p.z] for p in P])
    for b in SKIP:
        thin &= ~(
            (W[:, 0] > b[0])
            & (W[:, 0] < b[1])
            & (W[:, 1] > b[2])
            & (W[:, 1] < b[3])
            & (W[:, 2] > b[4])
            & (W[:, 2] < b[5])
        )
    idx = np.nonzero(thin)[0]
    if not len(idx):
        print('sheetcheck: %s: pass (no thin flap)' % o.name)
        continue
    adj = {}
    for e in me.edges:
        u, v = e.vertices
        if thin[u] and thin[v]:
            adj.setdefault(u, []).append(v)
            adj.setdefault(v, []).append(u)
    seen = set()
    patches = []
    for s in idx:
        if s in seen:
            continue
        st = [s]
        c = []
        seen.add(s)
        while st:
            x = st.pop()
            c.append(x)
            for y in adj.get(x, []):
                if y not in seen:
                    seen.add(y)
                    st.append(y)
        patches.append(c)
    big = [c for c in patches if len(c) >= MINP]
    for c in sorted(big, key=len, reverse=True)[:6]:
        w = W[c]
        print(
            'sheetcheck: %s: FAIL thin flap of %d points, %s to %s (L888: cut it off the carve with `remove` boxes or build the part)'
            % (o.name, len(c), np.round(w.min(0), 3).tolist(), np.round(w.max(0), 3).tolist())
        )
    if big:
        fail = True
    else:
        print('sheetcheck: %s: pass (%d thin points, no patch of %d)' % (o.name, len(idx), MINP))
sys.exit(1 if fail else 0)
