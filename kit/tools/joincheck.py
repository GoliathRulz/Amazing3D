import sys
import bpy
import numpy as np
import bmesh
from mathutils.bvhtree import BVHTree

a = sys.argv[sys.argv.index('--') + 1 :] if '--' in sys.argv else sys.argv[1:]
f = a[0]
gap = float(a[a.index('--gap') + 1]) if '--gap' in a else 0.0006
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=f)
isl = []
for o in bpy.data.objects:
    if o.type != 'MESH' or not len(o.data.polygons) or o.name.lower().startswith('icosphere'):
        continue
    bm = bmesh.new()
    bm.from_mesh(o.data)
    bm.transform(o.matrix_world)
    bm.verts.ensure_lookup_table()
    bm.faces.ensure_lookup_table()
    seen = set()
    k = 0
    for f0 in bm.faces:
        if f0.index in seen:
            continue
        st = [f0]
        comp = []
        seen.add(f0.index)
        while st:
            x = st.pop()
            comp.append(x)
            for e in x.edges:
                for y in e.link_faces:
                    if y.index not in seen:
                        seen.add(y.index)
                        st.append(y)
        vs = sorted({v.index for x in comp for v in x.verts})
        P = [bm.verts[i].co.copy() for i in vs]
        mp = {i: j for j, i in enumerate(vs)}
        bv = BVHTree.FromPolygons(P, [[mp[v.index] for v in x.verts] for x in comp])
        isl.append((o.name, k, P, bv))
        k += 1
    bm.free()
bad = []
for i, (nm, k, P, bv) in enumerate(isl):
    best = 1e9
    for j, (_nm2, _k2, _P2, bv2) in enumerate(isl):
        if j == i:
            continue
        if bv.overlap(bv2):
            best = 0
            break
        step = max(1, len(P) // 400)
        for p in P[::step]:
            r = bv2.find_nearest(p)
            if r[0] is not None:
                best = min(best, r[3])
        if best <= gap:
            break
    if best > gap:
        ext = np.ptp(np.array([p[:] for p in P]), axis=0).max()
        bad.append('%s island %d (%.1f mm across) stands %.1f mm off everything' % (nm, k, ext * 1000, best * 1000))
print('joincheck %s: %d islands, %s' % (f.split('/')[-1], len(isl), 'all joined' if not bad else '%d free' % len(bad)))
for b in bad:
    print('  FAIL ' + b)
sys.exit(1 if bad else 0)
