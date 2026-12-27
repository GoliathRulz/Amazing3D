"""Loose piece check: no part of a model floats clear of the rest of it, measured at the surface (L1200).

A quill, a feather or a scrap can hang in the air close to a spiky body. A test on bounding boxes calls it near, because
the body's own box holds it. This check measures the real gap: it splits every mesh into its connected pieces, joins the
pieces that touch or cross, and names each group that is left standing clear of the biggest one.

Usage: blender --background --python tools/loosecheck.py -- model.glb [more.glb ...] [--gap 0.004] [--skip name,name]
  --gap   how far apart two pieces may be and still count as touching, as a share of the model's height
  --skip  meshes that are meant to float (a held-off effect, a halo), by the start of their name

Flow: import each file, weld points by position, find the pieces, test each pair whose boxes come within the gap (surfaces
crossing, or a point of one within the gap of the other's surface), then print each floating group with its triangle count,
its size, its gap to the body and its middle. Exit 1 when any group floats.
Works with: tools/skinholes.py (holes), S134 in tools/glbcheck.mjs (the box test, a warning only).
"""

import sys

import numpy as np

MOST_POINTS = 1500


def find(parent, i):
    """Return the root of i in a union-find table, shortening the path on the way."""
    while parent[i] != i:
        parent[i] = parent[parent[i]]
        i = parent[i]
    return i


def labels(T, count):
    """Return one label a point, the same for all points joined by triangles (smallest label spreads, chains cut short)."""
    lab = np.arange(count)
    ends = np.concatenate([T[:, [0, 1]], T[:, [1, 2]]])
    while True:
        a, b = lab[ends[:, 0]], lab[ends[:, 1]]
        if (a == b).all():
            return lab
        low = np.minimum(a, b)
        np.minimum.at(lab, a, low)
        np.minimum.at(lab, b, low)
        while (lab[lab] != lab).any():
            lab = lab[lab]


def pieces_of(bpy, skip):
    """Return the scene's connected pieces as (points, triangles) in world space, one entry a piece."""
    out = []
    scene = bpy.context.scene.objects
    marks = {b.custom_shape for o in scene if o.type == 'ARMATURE' for b in o.pose.bones if b.custom_shape}
    for o in [o for o in scene if o.type == 'MESH' and o not in marks and not (skip and o.name.startswith(skip))]:
        me = o.data
        me.calc_loop_triangles()
        P = np.array([(o.matrix_world @ v.co)[:] for v in me.vertices])
        T = np.array([t.vertices[:] for t in me.loop_triangles])
        if not len(T):
            continue
        _, weld = np.unique(np.round(P, 5), axis=0, return_inverse=True)
        T = weld.reshape(-1)[T]
        first = np.zeros(weld.max() + 1, int)
        first[weld.reshape(-1)] = np.arange(len(P))
        P = P[first]
        root = labels(T, len(P))[T[:, 0]]
        order = np.argsort(root, kind='stable')
        for tri in np.split(T[order], np.flatnonzero(np.diff(root[order])) + 1):
            used, idx = np.unique(tri, return_inverse=True)
            out.append((P[used], idx.reshape(-1, 3)))
    return out


def gap_between(a, b):
    """Return the shortest distance from the points of either piece to the other's surface, 0 when the surfaces cross."""
    if a['tree'].overlap(b['tree']):
        return 0.0
    best = np.inf
    for p, q in ((a, b), (b, a)):
        pts = (
            p['P'][np.all((p['P'] >= q['lo'] - best) & (p['P'] <= q['hi'] + best), axis=1)]
            if np.isfinite(best)
            else p['P']
        )
        away = np.linalg.norm(np.maximum(0, np.maximum(q['lo'] - pts, pts - q['hi'])), axis=1)
        for v in pts[np.argsort(away, kind='stable')[:MOST_POINTS]] if len(pts) > MOST_POINTS else pts:
            hit = q['tree'].find_nearest(v)
            if hit[3] is not None:
                best = min(best, hit[3])
    return best


def floating(bpy, tree_type, path, share, skip):
    """Import one model and return (its height, the number of pieces, the groups that float clear of the biggest one)."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=path)
    bpy.context.view_layer.update()
    ps = [{'P': P, 'n': len(T), 'lo': P.min(0), 'hi': P.max(0), 'T': T} for P, T in pieces_of(bpy, skip)]
    if not ps:
        return 0.0, 0, []
    for p in ps:
        p['tree'] = tree_type.FromPolygons(p['P'].tolist(), p['T'].tolist())
    ps.sort(key=lambda p: -p['n'])
    height = max(p['hi'][2] for p in ps) - min(p['lo'][2] for p in ps)
    tol = share * height
    lo, hi = np.array([p['lo'] for p in ps]), np.array([p['hi'] for p in ps])
    parent = list(range(len(ps)))
    for i in range(len(ps)):
        near = np.flatnonzero(np.all((lo <= hi[i] + tol) & (hi >= lo[i] - tol), axis=1))
        for j in near[near > i]:
            if find(parent, i) != find(parent, j) and gap_between(ps[j], ps[i]) <= tol:
                parent[find(parent, j)] = find(parent, i)
    groups = {}
    for i in range(len(ps)):
        groups.setdefault(find(parent, i), []).append(i)
    main = max(groups.values(), key=lambda g: sum(ps[i]['n'] for i in g))
    out = []
    for g in groups.values():
        if g is main:
            continue
        a, b = np.min(lo[g], axis=0), np.max(hi[g], axis=0)
        gap = min(gap_between(ps[i], ps[main[0]]) for i in g)
        out.append((sum(ps[i]['n'] for i in g), float((b - a).max()), gap, (a + b) / 2))
    return height, len(ps), sorted(out, key=lambda r: -r[1])


def main():
    """Check every file named on the command line; exit 1 when any has a floating group."""
    import bpy
    from mathutils.bvhtree import BVHTree

    a = sys.argv[sys.argv.index('--') + 1 :]
    flags = ('--gap', '--skip')
    share = float(a[a.index('--gap') + 1]) if '--gap' in a else 0.004
    skip = tuple(a[a.index('--skip') + 1].split(',')) if '--skip' in a else ()
    bad = 0
    for f in [f for i, f in enumerate(a) if f not in flags and (i == 0 or a[i - 1] not in flags)]:
        height, count, loose = floating(bpy, BVHTree, f, share, skip)
        bad += len(loose) or not count
        print(
            'loose %s: %d pieces, %d floating%s' % (f.split('/')[-1], count, len(loose), '' if count else ' (no mesh)')
        )
        for n, size, gap, c in loose[:8]:
            print('  %d triangles, size %.3f, gap %.4f, at %.2f,%.2f,%.2f (height %.2f)' % (n, size, gap, *c, height))
    print('loosecheck: %s' % ('pass' if bad == 0 else 'FAIL, %d floating' % bad))
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
