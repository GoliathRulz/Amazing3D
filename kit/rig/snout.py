import sys
import os
import json
import math
import bpy
import bmesh
import numpy as np

argv = sys.argv[sys.argv.index('--') + 1 :]
src, specp, out = argv[:3]
sn = json.load(open(specp))['snout']
bpy.ops.wm.open_mainfile(filepath=os.path.abspath(src))
body = bpy.data.objects['body']
me = body.data

T = np.array(sn['top'], float)
B = np.array(sn['bottom'], float)
W = np.array(sn['w'], float)
zt = lambda y: np.interp(-np.asarray(y), -T[:, 0], T[:, 1])
zb = lambda y: np.interp(-np.asarray(y), -B[:, 0], B[:, 1])
hw = lambda y: np.interp(-np.asarray(y), -W[:, 0], W[:, 1])
cut, tip = float(sn['cut']), float(sn['tip'])
n = float(sn.get('n', 2.4))
rnd = float(sn.get('round', 0.06))
ye = tip + rnd
below = float(sn.get('below', 0.08))


def section(y):
    yy = max(y, ye)
    a, b = float(hw(yy)), (float(zt(yy)) - float(zb(yy))) / 2
    return a, b, (float(zt(yy)) + float(zb(yy))) / 2


P = np.zeros(len(me.vertices) * 3)
me.vertices.foreach_get('co', P)
P = P.reshape(-1, 3)
yq = np.maximum(P[:, 1], ye)
A = hw(yq)
Bh = (zt(yq) - zb(yq)) / 2
Zc = (zt(yq) + zb(yq)) / 2
reg = (P[:, 1] < cut) & (P[:, 2] > zb(yq) - below) & (P[:, 2] < zt(yq) + 0.01) & (np.abs(P[:, 0]) < A + 0.15)
dx = P[:, 0] / A
dz = (P[:, 2] - Zc) / Bh
dy = np.minimum(P[:, 1] - ye, 0) / rnd
rr = (np.abs(dx) ** n + np.abs(dz) ** n + np.abs(dy) ** n) ** (1 / n)
fy = np.clip((cut - P[:, 1]) / 0.04, 0, 1)
mv = reg & (rr > 0.98)
if sn.get('draw', True) is not True:
    mv[:] = (
        False
    )
k = np.ones(len(P))
k[mv] = 0.98 / rr[mv]
k = 1 + (k - 1) * fy
c = np.stack([np.zeros(len(P)), np.where(P[:, 1] < ye, ye, P[:, 1]), Zc], 1)
P2 = P.copy()
P2[mv] = c[mv] + (P[mv] - c[mv]) * k[mv, None]
me.vertices.foreach_set('co', P2.ravel())
me.update()
print('snout: %d carve points drawn in onto it' % int(mv.sum()))

NC = 72
bm = bmesh.new()
rings = []
ys = list(np.linspace(cut + 0.03, ye, 40)) + [ye - rnd * math.sin(math.pi / 2 * i / 16) for i in range(1, 16)]


def sp(th):
    cs, sn_ = math.cos(th), math.sin(th)
    return math.copysign(abs(cs) ** (2 / n), cs), math.copysign(abs(sn_) ** (2 / n), sn_)


for y in ys:
    a, b, zc = section(y)
    s = 1.0
    if y < ye:
        s = math.sqrt(max(0.0, 1 - ((ye - y) / rnd) ** 2)) ** (2 / n) if y > tip else 0.0
    ring = []
    for j in range(NC):
        u, v = sp(2 * math.pi * j / NC)
        ring.append(bm.verts.new((a * s * u, y, zc + b * s * v)))
    rings.append(ring)
a, b, zc = section(ye)
tipv = bm.verts.new((0.0, tip, zc))
for i in range(len(rings) - 1):
    for j in range(NC):
        bm.faces.new((rings[i][j], rings[i][(j + 1) % NC], rings[i + 1][(j + 1) % NC], rings[i + 1][j]))
for j in range(NC):
    bm.faces.new((rings[-1][j], rings[-1][(j + 1) % NC], tipv))
bm.faces.new(list(reversed(rings[0])))
bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
bmesh.ops.subdivide_edges(bm, edges=bm.edges[:], cuts=1, use_grid_fill=True)
nz = sn.get('nose')
if nz:
    cn = np.array(nz['c'], float)
    rn = np.array(nz['r'], float)
    ng = 0
    for v in bm.verts:
        q = np.array(v.co[:])
        d = (q - cn) / rn
        r = float(np.linalg.norm(d))
        if 1e-6 < r < 1 and q[1] < cn[1] + 0.3 * rn[1]:
            v.co = cn + d / r * rn
            ng += 1
    print('snout: the nose grown out over %d points' % ng)
sm = bpy.data.meshes.new('snout')
bm.to_mesh(sm)
bm.free()
so = bpy.data.objects.new('snout', sm)
bpy.context.scene.collection.objects.link(so)
sm.polygons.foreach_set('use_smooth', [True] * len(sm.polygons))
Q = np.array([v.co[:] for v in sm.vertices])
N = np.array([v.normal[:] for v in sm.vertices])
for nm, val in (('rest', Q), ('restn', N), ('paint_at', Q), ('paint_n', N)):
    a_ = sm.attributes.new(nm, 'FLOAT_VECTOR', 'POINT')
    a_.data.foreach_set('vector', val.ravel())
for nm, d in (('vis_0', (0, -1, 0)), ('vis_90', (1, 0, 0)), ('vis_180', (0, 1, 0)), ('vis_270', (-1, 0, 0))):
    a_ = sm.attributes.new(nm, 'FLOAT', 'POINT')
    a_.data.foreach_set('value', (N @ np.array(d, float) > 0).astype(float))
sm.materials.append(me.materials[0])

nb = len(me.vertices)
mod = body.modifiers.new('snout', 'BOOLEAN')
mod.operation = 'UNION'
mod.object = so
mod.solver = 'EXACT'
bpy.context.view_layer.objects.active = body
bpy.ops.object.modifier_apply(modifier=mod.name)
bpy.data.objects.remove(so, do_unlink=True)
bm = bmesh.new()
bm.from_mesh(body.data)
man = all(e.is_manifold for e in bm.edges)
bm.free()
print(
    'snout: joined, %d points (was %d), %s'
    % (len(body.data.vertices), nb, 'one closed surface' if man else 'NOT closed')
)
if len(body.data.vertices) < 0.8 * nb:
    sys.exit('snout: the union lost most of the body; try "draw": "after" in the spec\'s snout')
if sn.get('draw', True) == 'after':
    me = body.data
    P = np.zeros(len(me.vertices) * 3)
    me.vertices.foreach_get('co', P)
    P = P.reshape(-1, 3)
    yq = np.maximum(P[:, 1], ye)
    A = hw(yq)
    Bh = (zt(yq) - zb(yq)) / 2
    Zc = (zt(yq) + zb(yq)) / 2
    reg = (P[:, 1] < cut) & (P[:, 2] > zb(yq) - below) & (P[:, 2] < zt(yq) + 0.01) & (np.abs(P[:, 0]) < A + 0.15)
    dx = P[:, 0] / A
    dz = (P[:, 2] - Zc) / Bh
    dy = np.minimum(P[:, 1] - ye, 0) / rnd
    rr = (np.abs(dx) ** n + np.abs(dz) ** n + np.abs(dy) ** n) ** (1 / n)
    nose_ = np.zeros(len(P), bool)
    if sn.get('nose'):
        nc_ = np.array(sn['nose']['c'])
        nose_ = np.linalg.norm(P - nc_, axis=1) < 1.6 * max(sn['nose'].get('r', [0.04]))
    mv = reg & (rr > 1.01) & ~nose_
    fy = np.clip((cut - P[:, 1]) / 0.04, 0, 1)
    k = np.ones(len(P))
    k[mv] = 0.96 / rr[mv]
    k = 1 + (k - 1) * fy
    c = np.stack([np.zeros(len(P)), np.where(P[:, 1] < ye, ye, P[:, 1]), Zc], 1)
    P[mv] = c[mv] + (P[mv] - c[mv]) * k[mv, None]
    me.vertices.foreach_set('co', P.ravel())
    me.update()
    print('snout: %d points left outside it laid onto it' % int(mv.sum()))
bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(out))
