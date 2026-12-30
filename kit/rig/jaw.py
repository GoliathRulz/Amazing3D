import sys
import os
import json
import bpy
import bmesh
import numpy as np
from mathutils import Vector
from mathutils.kdtree import KDTree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mend import mend_flaps

argv = sys.argv[sys.argv.index('--') + 1 :]
src, spec_f = argv[0], argv[1]
out = argv[2] if len(argv) > 2 else src
bpy.ops.wm.open_mainfile(filepath=os.path.abspath(src))
S = json.load(open(spec_f))
Jw = S['jaw']
sc = bpy.context.scene
body = sc.objects['body']
x0, x1, y0, y1, z0, z1 = Jw['box']
lip = float(Jw['lip'])
tilt = float(Jw.get('lip_tilt', 0.0))
fade = float(Jw.get('fade', 0.05))
hy = float(Jw.get('hinge_y', y1))
corner = float(Jw.get('corner', 0.0))
SM = Jw.get('smile')
xc_, k_ = (float(SM[0]), float(SM[1])) if SM else (1e9, 0.0)


def lip_z(y, x=0.0):
    return lip + tilt * (y - y0) + k_ * max(0.0, abs(x) - xc_)


me = body.data
bm = bmesh.new()
bm.from_mesh(me)
lc_ = bm.verts.layers.int.get('lip_cut') or bm.verts.layers.int.new('lip_cut')
inbox = lambda c: x0 <= c.x <= x1 and y0 <= c.y <= y1 and z0 <= c.z <= z1
faces = [f for f in bm.faces if inbox(f.calc_center_median())]
geom = list({e for f in faces for e in f.edges} | set(faces) | {v for f in faces for v in f.verts})
VV = [g for g in geom if isinstance(g, bmesh.types.BMVert)]
rise = lambda x: k_ * max(0.0, abs(x) - xc_)
for v in VV:
    v.co.z -= rise(v.co.x)
nrm = Vector((0, -tilt, 1)).normalized()
r = bmesh.ops.bisect_plane(bm, geom=geom, plane_co=Vector((0, y0, lip)), plane_no=nrm, dist=1e-5)
cutv = {g for g in r['geom_cut'] if isinstance(g, bmesh.types.BMVert)}
for v in set(VV) | cutv:
    v.co.z += rise(v.co.x)
cute = [
    e
    for e in bm.edges
    if e.verts[0] in cutv
    and e.verts[1] in cutv
    and inbox((e.verts[0].co + e.verts[1].co) / 2)
    and len(e.link_faces) == 2
]

bm.normal_update()
kd0 = KDTree(len(bm.verts))
N0 = []
for i_, v in enumerate(bm.verts):
    kd0.insert(v.co, i_)
    N0.append(v.normal.copy())
kd0.balance()
for v in cutv:
    v[lc_] = 1
bmesh.ops.split_edges(bm, edges=cute)

nflap = mend_flaps(bm)
VN = [N0[kd0.find(v.co)[1]] for v in bm.verts]
bm.to_mesh(me)
bm.free()
me.update()
try:
    me.normals_split_custom_set_from_vertices(VN)
except Exception as e_:
    print('jaw: custom normals not set (%s)' % e_)
P = np.zeros(len(me.vertices) * 3)
me.vertices.foreach_get('co', P)
P = P.reshape(-1, 3)
inside = (P[:, 0] >= x0) & (P[:, 0] <= x1) & (P[:, 1] >= y0) & (P[:, 1] <= y1) & (P[:, 2] >= z0)
below = P[:, 2] < np.array([lip_z(y, x) for x, y in P[:, :2]]) - 1e-6
sm = lambda t: np.clip(t, 0, 1) ** 2 * (3 - 2 * np.clip(t, 0, 1))
w = inside * below * sm((hy - P[:, 1]) / fade) * sm((P[:, 2] - z0) / fade)
cw_ = (sm((P[:, 0] - x0) / corner) * sm((x1 - P[:, 0]) / corner)) if corner > 0 else 1.0
w = w * cw_
on = inside & ~below & (np.abs(P[:, 2] - np.array([lip_z(y, x) for x, y in P[:, :2]])) < 1e-4)
low = np.zeros(len(P), bool)
for poly in me.polygons:
    vs = list(poly.vertices)
    if any(on[v] for v in vs) and np.mean(P[vs, 2]) < lip_z(float(np.mean(P[vs, 1])), float(np.mean(P[vs, 0]))):
        low[[v for v in vs if on[v]]] = True
w = np.where(on & low, sm((hy - P[:, 1]) / fade) * cw_, w)
hg = body.vertex_groups.get('head') or body.vertex_groups.new(name='head')
gi0 = {g.index: g.name for g in body.vertex_groups}
inz = (P[:, 0] >= x0) & (P[:, 0] <= x1) & (P[:, 1] >= y0) & (P[:, 1] <= y1) & (P[:, 2] >= z0) & (P[:, 2] <= z1)
hw = inz * sm((hy - P[:, 1]) / fade) * sm((P[:, 2] - z0) / fade) * sm((z1 - P[:, 2]) / fade)
for vi in np.nonzero(hw > 1e-3)[0]:
    v = me.vertices[int(vi)]
    h0 = 0.0
    for g in v.groups:
        if gi0[g.group] == 'head':
            h0 = g.weight
        else:
            g.weight *= 1 - hw[vi]
    hg.add([int(vi)], float(h0 * (1 - hw[vi]) + hw[vi]), 'REPLACE')
jg = body.vertex_groups.get('jaw') or body.vertex_groups.new(name='jaw')
gi = {g.index: g.name for g in body.vertex_groups}
n = 0
for vi in np.nonzero(w > 1e-3)[0]:
    v = me.vertices[int(vi)]
    for g in v.groups:
        if gi[g.group] != 'jaw':
            g.weight *= 1 - w[vi]
    jg.add([int(vi)], float(w[vi]), 'REPLACE')
    n += 1
print(
    'jaw: %d lip edges cut apart, %d points on the jaw (%d fully), %d flap faces off (L696)'
    % (len(cute), n, int((w > 0.99).sum()), nflap)
)
bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(out))
