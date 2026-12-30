import sys
import os
import bpy
import numpy as np
from mathutils import Vector

argv = sys.argv[sys.argv.index('--') + 1 :]


def flag(n, d=None):
    return argv[argv.index(n) + 1] if n in argv else d


bpy.ops.wm.open_mainfile(filepath=os.path.abspath(argv[0]))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'rig'))
import hair as HAIR
from types import SimpleNamespace

body = bpy.data.objects['body']
me = body.data
n = len(me.vertices)
P = np.zeros(n * 3)
N = np.zeros(n * 3)
me.vertices.foreach_get('co', P)
me.vertices.foreach_get('normal', N)
P = P.reshape(-1, 3)
N = N.reshape(-1, 3)
W = {g.name: np.zeros(n) for g in body.vertex_groups}
gi = {g.index: g.name for g in body.vertex_groups}
for v in me.vertices:
    for g in v.groups:
        W[gi[g.group]][v.index] = g.weight


def Wf(*pre):
    return sum((w for k, w in W.items() if k.startswith(pre)), np.zeros(n))


hv = Wf('head') > 0.5
mid = hv & (np.abs(P[:, 0]) < 0.006)
ni = np.nonzero(mid)[0][np.argmin(P[mid, 1])]
nz, ny = P[ni, 2], P[ni, 1]
cm = (np.abs(P[:, 0]) < 0.02) & (P[:, 1] < ny + 0.035) & (P[:, 2] < nz) & (P[:, 2] > nz - 0.15)
chin = float(P[cm, 2].min())
fz = nz - chin
L = SimpleNamespace(
    nose=float(nz),
    nose_y=float(ny),
    chin=chin,
    mouth=float(nz - 0.4 * fz),
    brow=float(nz + 0.75 * fz),
    top=float(P[:, 2].max()),
    back_y=float(P[hv, 1].max()),
    hx=float(np.abs(P[hv & (P[:, 2] > nz), 0]).max()),
)
hb = hv & (P[:, 2] > L.brow)
L.cy = float((P[hb, 1].min() + P[hb, 1].max()) / 2)
L.rx = float(np.abs(P[hb, 0]).max())
L.ry = float((P[hb, 1].max() - P[hb, 1].min()) / 2)
names = (flag('--names') or '').split(',') if flag('--names') else []
hair = [o for o in bpy.data.objects if o.type == 'MESH' and (o.get('hair') or o.name[5:] in names)]
if not hair:
    sys.exit('haircheck: no hair meshes (custom property "hair", or --names)')
for m_ in [m_ for o in bpy.data.objects if o.type == 'MESH' for m_ in o.modifiers if m_.type == 'ARMATURE']:
    m_.show_viewport = False
bpy.context.view_layer.update()
from mathutils.bvhtree import BVHTree

sel = HAIR.outside(
    P, N, HAIR.scalp_mask(P, L, Wf, None, N), BVHTree.FromObject(body, bpy.context.evaluated_depsgraph_get()), Vector
)
allc, miss = HAIR.coverage(P, N, sel, hair, bpy, Vector)
locks = [o for o in hair if not o.name.endswith('_cap')]
lc, _ = HAIR.coverage(P, N, sel, locks, bpy, Vector) if locks else (0.0, None)
from mathutils.bvhtree import BVHTree

dg = bpy.context.evaluated_depsgraph_get()
trees = [BVHTree.FromObject(o, dg) for o in hair]
face = (
    hv
    & (P[:, 1] < L.nose_y + 0.035)
    & (P[:, 2] > L.mouth - 0.012)
    & (P[:, 2] < L.brow)
    & (np.abs(P[:, 0]) < 0.6 * L.hx)
)
fh = sum(
    1
    for i in np.nonzero(face)[0]
    if any(t.ray_cast(Vector(P[i] + np.array([0, -0.002, 0])), Vector((0, -1, 0)), 0.3)[0] is not None for t in trees)
)
mn, ml = float(flag('--min', 0.995)), float(flag('--locks', 0.9))
print(
    'haircheck: scalp %d points, covered %.1f%% (locks alone %.1f%%), face %d points, %d behind hair'
    % (int(sel.sum()), 100 * allc, 100 * lc, int(face.sum()), fh)
)
if len(miss):
    print('  bare at (x, y, z):', '; '.join('%.3f %.3f %.3f' % tuple(P[i]) for i in miss[:8]))
bad = [
    m
    for m, c in (
        ('a bald patch', allc < mn),
        ('a painted helmet, too few locks', lc < ml),
        ('hair across the face', fh > 0),
    )
    if c
]
if bad:
    sys.exit('haircheck: FAIL: ' + ', '.join(bad))
print('haircheck: pass')
