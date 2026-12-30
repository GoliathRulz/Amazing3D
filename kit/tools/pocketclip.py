import bpy
import sys
import math
import numpy as np
from mathutils import Vector as V
from mathutils.bvhtree import BVHTree

ARM_L = 'arm_1.L'
ARM_R = 'arm_1.R'
LEG_L = 'leg1_1.L'
LEG_R = 'leg1_1.R'


a = sys.argv[sys.argv.index('--') + 1 :]
bpy.ops.wm.open_mainfile(filepath=a[0])
PK = a[a.index('--pocket') + 1] if '--pocket' in a else 'pocket'
BODY = a[a.index('--body') + 1] if '--body' in a else 'body'
ao = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
if ao.animation_data:
    ao.animation_data.action = None
ao.data.pose_position = 'POSE'
tools = (
    a[a.index('--tools') + 1].split(',')
    if '--tools' in a
    else [
        o.name
        for o in bpy.data.objects
        if o.type == 'MESH'
        and o.get('bone') == bpy.data.objects[PK].get('bone', 'pelvis')
        and o.name != PK
        and not o.name.startswith('shape_')
    ]
)


def R(d):
    return math.radians(d)


P = [('rest', {})]
for ax, k in (('X', 0), ('Y', 1), ('Z', 2)):
    for s in (-1, 1):
        e = [0, 0, 0]
        e[k] = 22 * s
        P.append(('spine %s%+d' % (ax, 22 * s), {'spine': e}))
        P.append(('spine+neck %s%+d' % (ax, 22 * s), {'spine': e, 'neck': [v / 2 for v in e]}))
_bn = set(ao.pose.bones.keys())


def _pick(*c):
    return next((n for n in c if n in _bn), None)


LEG = {sd: (_pick('leg1_1.' + sd, 'thigh.' + sd), _pick('leg1_2.' + sd, 'shin.' + sd)) for sd in 'LR'}
ARM = {sd: (_pick('arm_1.' + sd, 'upper_arm.' + sd), _pick('arm_2.' + sd, 'forearm.' + sd)) for sd in 'LR'}
SP = _pick('spine', 'chest')
NK = _pick('neck', 'head')
for s in (-1, 1):
    for leg in (LEG_L, LEG_R):
        P.append(('step %s %+d' % (leg, 40 * s), {leg: [40 * s, 0, 0], 'leg1_2' + leg[6:]: [max(0, -50 * s), 0, 0]}))
    P.append(
        (
            'walk %+d' % s,
            {
                LEG_L: [35 * s, 0, 0],
                LEG_R: [-35 * s, 0, 0],
                'spine': [0, 8 * s, 0],
                ARM_L: [-30 * s, 0, 0],
                ARM_R: [30 * s, 0, 0],
            },
        )
    )
    P.append(('sit %+d' % s, {LEG_L: [80, 0, 0], LEG_R: [80, 0, 0], 'spine': [12 * s, 0, 0]}))
    P.append(
        (
            'arms in %+d' % s,
            {ARM_L: [0, 0, 50 * s], ARM_R: [0, 0, -50 * s], 'arm_2.L': [0, 0, 60], 'arm_2.R': [0, 0, -60]},
        )
    )
_MAP = {
    LEG_L: LEG['L'][0],
    'leg1_2.L': LEG['L'][1],
    LEG_R: LEG['R'][0],
    'leg1_2.R': LEG['R'][1],
    ARM_L: ARM['L'][0],
    'arm_2.L': ARM['L'][1],
    ARM_R: ARM['R'][0],
    'arm_2.R': ARM['R'][1],
    'spine': SP,
    'neck': NK,
}
P = [(n_, {_MAP.get(k, k): v for k, v in d_.items()}) for n_, d_ in P]
P = [(n_, d_) for n_, d_ in P if all(k in _bn for k in d_)]


def inside(bvh, p, far=2.0):
    """odd number of hits along +x means inside a closed mesh"""
    n = 0
    o = V(p)
    d = V((1, 0.0013, 0.0007)).normalized()
    while n < 20:
        h = bvh.ray_cast(o, d, far)
        if h[0] is None:
            break
        n += 1
        o = h[0] + d * 1e-5
    return n % 2 == 1


def world(o):
    dg = bpy.context.evaluated_depsgraph_get()
    oe = o.evaluated_get(dg)
    me = oe.to_mesh()
    M = o.matrix_world
    P_ = np.array([M @ v.co for v in me.vertices])
    bv = BVHTree.FromPolygons([tuple(p) for p in P_], [tuple(f.vertices) for f in me.polygons])
    oe.to_mesh_clear()
    return P_, bv


bad = 0
OUT = {}
_po = bpy.data.objects[PK]
_R = np.array([_po.matrix_world @ v.co for v in _po.data.vertices])
LB = {}
for x_, z_ in zip(np.round(_R[:, 0] / 0.005).astype(int), _R[:, 2]):
    LB[x_] = max(LB.get(x_, -9), z_)
KB = np.array(sorted(LB))


def lipz(x):
    k_ = int(round(x / 0.005))
    k_ = int(KB[np.argmin(np.abs(KB - k_))])
    return min(LB.get(k_ + d, 9) for d in (-1, 0, 1))


for nm, pose in P:
    for pb in ao.pose.bones:
        pb.rotation_mode = 'XYZ'
        pb.rotation_euler = (0, 0, 0)
    for b, e in pose.items():
        if b in ao.pose.bones:
            ao.pose.bones[b].rotation_euler = tuple(R(v) for v in e)
    bpy.context.view_layer.update()
    Pb, Bb = world(bpy.data.objects[BODY])
    Pp, Bp = world(bpy.data.objects[PK])
    HB = [
        world(o)[1] for o in bpy.data.objects if o.type == 'MESH' and o.name.startswith(('chand', 'hand'))
    ]
    pel = ao.matrix_world @ ao.pose.bones[_po.get('bone', 'pelvis')].matrix
    Mi = pel.inverted()
    B0 = ao.data.bones[_po.get('bone', 'pelvis')].matrix_local
    Rot = pel.to_3x3() @ B0.to_3x3().inverted()
    fwd = (Rot @ V((0, -1, 0))).normalized()
    f_body = f_leather = f_open = 0
    for t in tools:
        Pt, _ = world(bpy.data.objects[t])
        for p in Pt[::2]:
            if inside(Bb, p) or any(inside(bh_, p) for bh_ in HB):
                f_body += 1
            if inside(Bp, p):
                f_leather += 1
            zr = (B0 @ (Mi @ V(p))).z
            if zr < lipz((B0 @ (Mi @ V(p))).x) - 0.003:
                h = Bp.ray_cast(V(p), fwd, 0.08)
                if h[0] is None:
                    f_open += 1
                    if nm == 'rest' and f_open <= 400:
                        OUT.setdefault(t, []).append(tuple(np.round(p, 3)))
    lo_, hi_ = Pp.min(0) - 0.03, Pp.max(0) + 0.03
    near = Pb[np.all((Pb > lo_) & (Pb < hi_), axis=1)]
    f_bin = 0
    for p in near:
        h = Bp.ray_cast(V(p) - fwd * 1e-4, -fwd, 0.08)
        if h[0] is not None and h[1].dot(-fwd) < 0:
            f_bin += 1
    if nm == 'rest' or nm.startswith('spine X'):
        print('   (head top at %.3f, lowest foot %.3f)' % (Pb[:, 2].max(), Pb[:, 2].min()))
    ok = not (f_body or f_leather or f_open or f_bin)
    bad += 0 if ok else 1
    print(
        'pocketclip %-22s %s  tool in body %d, tool in leather %d, tool out the front %d, body in pocket %d'
        % (nm, 'ok ' if ok else 'BAD', f_body, f_leather, f_open, f_bin)
    )
[print('   out the front:', t_, len(v_), v_[:4]) for t_, v_ in OUT.items()]
print('pocketclip: %d of %d poses clean' % (len(P) - bad, len(P)))
sys.exit(1 if bad else 0)
