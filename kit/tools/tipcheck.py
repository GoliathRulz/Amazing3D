import bpy
import sys
import numpy as np
from mathutils.kdtree import KDTree

a = sys.argv[sys.argv.index('--') + 1 :]
opt = lambda k, d: a[a.index(k) + 1] if k in a else d
R, CONE, MIN, MESH = float(opt('--r', 0.015)), float(opt('--cone', -0.9)), int(opt('--min', 8)), opt('--mesh', 'body')
SKIP = [list(map(float, b.split(','))) for b in opt('--skip', '').split(';') if b]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=a[0])
fails = 0
for o in [o for o in bpy.data.objects if o.type == 'MESH' and o.name.startswith(MESH)]:
    M = o.matrix_world
    P = np.array([tuple(M @ v.co) for v in o.data.vertices])
    kd = KDTree(len(P))
    [kd.insert(p, i) for i, p in enumerate(P)]
    kd.balance()
    tips = []
    for _i, p in enumerate(P):
        if any(b[0] < p[0] < b[1] and b[2] < p[1] < b[3] and b[4] < p[2] < b[5] for b in SKIP):
            continue
        nb = [j for (_, j, d) in kd.find_range(p, R) if d > 0.3 * R]
        if len(nb) < 6:
            continue
        D = P[nb] - p
        ax = -D.mean(0)
        n = np.linalg.norm(ax)
        if n < 1e-9:
            continue
        cos = (D @ (ax / n)) / np.linalg.norm(D, axis=1)
        if cos.mean() < CONE:
            tips.append((cos.mean(), p, ax / n))
    if tips:
        from mathutils.bvhtree import BVHTree
        from mathutils import Vector

        dg_ = bpy.context.evaluated_depsgraph_get()
        oth_ = [BVHTree.FromObject(m_, dg_) for m_ in bpy.data.objects if m_.type == 'MESH' and m_ is not o]

        def _x(bv_, q_, d_):
            k_ = 0
            for _ in range(64):
                r_ = bv_.ray_cast(q_ + d_ * 1e-4, d_, 10.0)
                if r_[0] is None:
                    break
                k_ += 1
                q_ = r_[0]
            return k_

        def _in(p_):
            q_ = Vector(tuple(p_))
            return any(_x(b_, q_, Vector((0, 0, 1))) % 2 and _x(b_, q_, Vector((0, 0, -1))) % 2 for b_ in oth_)

        n0_ = len(tips)
        tips = [t for t in tips if not _in(t[1])]
        if n0_ > len(tips):
            print(
                'tipcheck: %s: %d sharp points sealed inside another mesh, never seen, not counted (L929)'
                % (o.name, n0_ - len(tips))
            )
    tips.sort(key=lambda t: t[0])
    groups = []
    for v, p, ax in tips:
        for g in groups:
            if np.linalg.norm(g[1] - p) < 0.03:
                g[2] += 1
                break
        else:
            groups.append([v, p, 1, ax])
    for _v, p, k, ax in groups:
        if k >= MIN:
            fails += 1
            print(
                'tipcheck: %s: FAIL a sharp point of %d skin points at %s (L911: move it back into the body along its axis %s with a swell at the tip, "move" 2 cm, "smooth": 12)'
                % (o.name, k, [round(float(x), 3) for x in p], [round(float(x), 2) for x in ax])
            )
    print(
        'tipcheck: %s: %s (%d sharp skin points, %d points of %d or more)'
        % (o.name, 'FAIL' if fails else 'pass', len(tips), fails, MIN)
    )
sys.exit(1 if fails else 0)
