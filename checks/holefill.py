import os
import sys
import argparse
import numpy as np
import trimesh
from collections import defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'rig'))
from formula import formula

ap = argparse.ArgumentParser()
ap.add_argument('src')
ap.add_argument('out')
ap.add_argument('region', nargs='?', default='')
ap.add_argument('--max-edges', type=int, default=400)
ap.add_argument('--keep-region', default='')
ap.add_argument('--mesh', default='carve')
ap.add_argument('--rounds', type=int, default=1)
A = ap.parse_args()


def ev(expr, P):
    if not expr:
        return np.ones(len(P), bool)
    x, y, z = P[:, 0], -P[:, 2], P[:, 1]
    return np.asarray(formula(expr, {'x': x, 'y': y, 'z': z, 'abs': np.abs, 'np': np}), bool) & np.ones(len(P), bool)


def walk_edge_loop(comp, nl, seen, st):
    while st:
        x_ = st.pop()
        if x_ in seen:
            continue
        seen.add(x_)
        comp.append(x_)
        for v in x_.verts:
            for y_ in v.link_edges:
                if y_.is_boundary and y_ not in seen:
                    st.append(y_)
    nl += 1
    vs = list({v for c in comp for v in c.verts})
    P = np.array([tuple(M @ v.co) for v in vs])
    return P, nl


if A.src.endswith('.blend'):
    import bpy
    import bmesh

    bpy.ops.wm.open_mainfile(filepath=A.src)
    ob = bpy.data.objects.get(A.mesh) or next(o for o in bpy.data.objects if o.type == 'MESH' and o.data.name == A.mesh)
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    M = ob.matrix_world

    def scan(say):
        seen = set()
        caps = []
        nl = 0
        for e in [e for e in bm.edges if e.is_boundary]:
            if e in seen:
                continue
            st = [e]
            comp = []
            P, nl = walk_edge_loop(comp, nl, seen, st)
            mid = P.mean(0)
            R = np.array(
                [[mid[0], mid[2], -mid[1]]]
            )
            if (
                not ev(A.region, R)[0]
                or (A.keep_region and ev(A.keep_region, R)[0])
                or len(comp) > A.max_edges
                or len(comp) < 3
            ):
                continue
            caps.append(comp)
            if say:
                print('holefill: closing %d edges at x %.3f, y %.3f, z %.3f' % (len(comp), mid[0], mid[1], mid[2]))
        return caps, nl

    uv = bm.loops.layers.uv.active
    added = 0
    caps, nl = scan(True)
    first = len(caps)
    for rnd in range(A.rounds):
        if rnd:
            caps, _ = scan(False)
            if not caps:
                break
            print('holefill: round %d, %d rims left' % (rnd + 1, len(caps)))
        for comp in caps:
            try:
                tf = bmesh.ops.triangle_fill(bm, use_beauty=True, use_dissolve=False, edges=comp)['geom']
                tf = [g for g in tf if isinstance(g, bmesh.types.BMFace)]
            except Exception:
                tf = []
            if tf and all(not e.is_boundary for e in comp if e.is_valid):
                for f in tf:
                    nb = [l2 for lo in f.loops for l2 in lo.vert.link_loops if l2.face not in tf]
                    if nb:
                        f.material_index = nb[0].face.material_index
                    if uv is not None:
                        for lo in f.loops:
                            oth = [l2 for l2 in lo.vert.link_loops if l2.face not in tf]
                            if oth:
                                lo[uv].uv = oth[0][uv].uv
                continue
            if tf:
                bmesh.ops.delete(bm, geom=tf, context='FACES_ONLY')
            comp = [e for e in comp if e.is_valid]
            vs = list({v for c in comp for v in c.verts})
            P = np.array([tuple(v.co) for v in vs])
            mid = P.mean(0)
            _, _, vt = np.linalg.svd(P - mid)
            ax, ay = vt[0], vt[1]
            ang = np.arctan2((P - mid) @ ay, (P - mid) @ ax)
            ring = [vs[k] for k in np.argsort(ang)]
            ce = set(comp)
            deg = {v: sum(1 for e in v.link_edges if e in ce) for v in vs}
            if all(d_ == 2 for d_ in deg.values()):
                w_ = [vs[0]]
                prev = None
                while True:
                    nx = [
                        e.other_vert(w_[-1]) for e in w_[-1].link_edges if e in ce and e.other_vert(w_[-1]) is not prev
                    ]
                    if not nx or nx[0] is w_[0]:
                        break
                    prev = w_[-1]
                    w_.append(nx[0])
                if len(w_) == len(vs):
                    ring = w_
            e0 = next((e for e in comp if e.link_faces), None)
            if e0 is not None and e0.verts[0] in ring and e0.verts[1] in ring:
                f0 = e0.link_faces[0]
                lo = next(l for l in f0.loops if l.edge == e0)
                a_, b_ = lo.vert, lo.link_loop_next.vert
                ia, ib = ring.index(a_), ring.index(b_)
                if (ib - ia) % len(ring) == 1:
                    ring = ring[::-1]
            c = bm.verts.new(tuple(mid))
            added += 1
            rimuv = []
            for k in range(len(ring)):
                q, r_ = ring[k], ring[(k + 1) % len(ring)]
                if q == r_ or bm.edges.get((q, r_)) and len(bm.edges.get((q, r_)).link_faces) >= 2:
                    continue
                try:
                    f = bm.faces.new((q, r_, c))
                except ValueError:
                    continue
                nb = [l2 for l2 in q.link_loops if l2.face is not f]
                if nb:
                    f.material_index = nb[0].face.material_index
                if uv is not None:
                    for lo in f.loops:
                        if lo.vert is c:
                            continue
                        oth = [l2 for l2 in lo.vert.link_loops if l2.face is not f]
                        if oth:
                            lo[uv].uv = oth[0][uv].uv
                            rimuv.append(tuple(oth[0][uv].uv))
            if uv is not None and rimuv:
                m_ = np.array(rimuv).mean(0)
                best = min(rimuv, key=lambda t: (t[0] - m_[0]) ** 2 + (t[1] - m_[1]) ** 2)
                for lo in c.link_loops:
                    lo[uv].uv = best
    bm.normal_update()
    bm.to_mesh(ob.data)
    ob.data.update()
    print('holefill: %d open loops, %d closed, %d points added' % (nl, first, added))
    bpy.ops.wm.save_as_mainfile(filepath=A.out)
    sys.exit(0)
m = trimesh.load(A.src, process=False)
V = np.asarray(m.vertices, float).copy()
F = np.asarray(m.faces).copy()
key = np.round(V / 1e-5).astype(np.int64)
_, root, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
inv = inv.ravel()
W = root[inv]
ec = defaultdict(int)
orient = {}
for f in F:
    for i in range(3):
        a, b = int(W[f[i]]), int(W[f[(i + 1) % 3]])
        if a == b:
            continue
        k = (min(a, b), max(a, b))
        ec[k] += 1
        orient[k] = (a, b)
nxt = {}
for k, n in ec.items():
    if n == 1:
        a, b = orient[k]
        nxt.setdefault(b, []).append(a)
seen = set()
loops = []
for s in list(nxt):
    if s in seen:
        continue
    lp = [s]
    seen.add(s)
    c = s
    while True:
        nn = [q for q in nxt.get(c, []) if q not in seen]
        if not nn:
            break
        c = nn[0]
        lp.append(c)
        seen.add(c)
    if len(lp) >= 3:
        loops.append(lp)
newV = []
newF = []
closed = 0
for lp in loops:
    P = V[lp]
    mid = P.mean(0)
    if not ev(A.region, mid[None])[0] or (A.keep_region and ev(A.keep_region, mid[None])[0]) or len(lp) > A.max_edges:
        continue
    for _ in range(3):
        mid = 0.5 * mid + 0.5 * P.mean(0)
    ci = len(V) + len(newV)
    newV.append(mid)
    for i in range(len(lp)):
        newF.append([lp[i], lp[(i + 1) % len(lp)], ci])
    closed += 1
    x, y, z = mid[0], -mid[2], mid[1]
    print('holefill: closed %d edges at x %.3f, y %.3f, z %.3f' % (len(lp), x, y, z))
print('holefill: %d open loops, %d closed' % (len(loops), closed))
V2 = np.vstack([V] + ([np.array(newV)] if newV else []))
F2 = np.vstack([F] + ([np.array(newF)] if newF else []))
trimesh.Trimesh(V2, F2, process=False).export(A.out)
