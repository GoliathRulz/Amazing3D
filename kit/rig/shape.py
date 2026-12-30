import sys
import os
import json
import bpy
import numpy as np
from mathutils import Vector, kdtree

FOREARM_L = 'forearm.L'
FOREARM_R = 'forearm.R'
THIGH_L = 'thigh.L'
THIGH_R = 'thigh.R'
UPPER_ARM_L = 'upper_arm.L'
UPPER_ARM_R = 'upper_arm.R'


argv = sys.argv[sys.argv.index('--') + 1 :]
src, J, out = argv[0], json.load(open(argv[1])), argv[2]


def flag(n, d=None):
    return argv[argv.index(n) + 1] if n in argv else d


def kv(s):
    return {k: float(v) for k, v in (t.split('=') for t in s.split(',') if t)} if s else {}


bpy.ops.wm.open_mainfile(filepath=os.path.abspath(src))
body = bpy.data.objects['body']
me = body.data
nV = len(me.vertices)
P = np.zeros(nV * 3)
me.vertices.foreach_get('co', P)
P = P.reshape(-1, 3)
tights = [o for o in bpy.data.objects if o.type == 'MESH' and o.name.startswith('part_') and o.get('tight')]
nB = nV
tsl = {}
for o in tights:
    n_ = len(o.data.vertices)
    q_ = np.zeros(n_ * 3)
    o.data.vertices.foreach_get('co', q_)
    Mw = np.array(o.matrix_world)
    tsl[o.name] = slice(len(P), len(P) + n_)
    P = np.vstack([P, q_.reshape(-1, 3) @ Mw[:3, :3].T + Mw[:3, 3]])
nV = len(P)
isb = np.arange(nV) < nB
x, y, z = P[:, 0], P[:, 1], P[:, 2]


def jn(b, i):
    return np.array(J[b][i], float)


def g(v, c, s):
    return np.exp(-0.5 * ((v - c) / s) ** 2)


def seg(b):
    """each point's distance from bone b, where along it (0 head .. 1 tail) and the push straight out from it"""
    a, c = jn(b, 0), jn(b, 1)
    ab = c - a
    t = np.clip(((P - a) @ ab) / (ab @ ab), 0, 1)
    q = a + t[:, None] * ab
    r = P - q
    return np.linalg.norm(r, axis=1), t, r


bones = [b for b in J if b != 'parent' and not b.startswith('tail')]
D_ = np.stack([seg(b)[0] for b in bones], 1)
Wb = np.exp(-(D_ - D_.min(1, keepdims=True)) / 0.02)
Wb /= Wb.sum(1, keepdims=True)
BI = {b: i for i, b in enumerate(bones)}


def on(*names):
    return Wb[:, [BI[n] for n in names]].sum(1)


zc, zs, zw, zh = jn('chest', 0)[2], jn('spine', 0)[2], (jn('spine', 0)[2] + jn('spine', 1)[2]) / 2, jn('pelvis', 0)[2]
cy = float(np.median(y[(np.abs(z - zw) < 0.02) & (np.abs(x) < 0.2) & isb]))
ztop = jn('chest', 1)[2]
zcm = zc + 0.45 * (ztop - zc)
arms_w = on(UPPER_ARM_L, UPPER_ARM_R, FOREARM_L, FOREARM_R, 'hand.L', 'hand.R')
sh = np.clip((0.26 - np.abs(x)) / 0.06, 0, 1)
torso = (
    on('chest', 'spine', 'pelvis', THIGH_L, THIGH_R) * sh * (1 - arms_w)
)


def across(sx, sy):
    return np.stack([x * sx, (y - cy) * sy, np.zeros(nV)], 1)


def limb(names, amt, taper_end=True):
    d = np.zeros((nV, 3))
    for b in names:
        dd, t, r = seg(b)
        m = Wb[:, BI[b]].copy()
        if taper_end and (b.startswith('forearm') or b.startswith('shin')):
            m *= np.clip((1 - t) / 0.25, 0, 1)
        if b == 'neck':
            m *= (
                np.sin(np.pi * np.clip(t, 0, 1)) ** 0.5
            )
        dd_ = amt * m[:, None] * r
        if b.startswith(('thigh', 'shin')):
            inw = np.clip(-r[:, 0] * np.sign(x) / np.maximum(np.linalg.norm(r, axis=1), 1e-9), 0, 1)
            dd_[:, 0] *= 1 - inw * (1 - np.clip((np.abs(x) - 0.01) / 0.08, 0, 1))
        d += dd_
    return d


side = np.sign(x)


def build():
    d = limb([UPPER_ARM_L, UPPER_ARM_R, FOREARM_L, FOREARM_R, THIGH_L, THIGH_R, 'shin.L', 'shin.R', 'neck'], 0.15)
    return d + 0.15 * (on('chest', 'spine', 'pelvis') * sh * (1 - arms_w))[:, None] * across(1, 1)


_rb = (np.abs(z - (zh - 0.02)) < 0.06) & (y > cy) & isb
ry_ = float(np.percentile(y[_rb], 99)) if _rb.sum() > 20 else cy + 0.12
rdepth = np.clip((y - cy) / max(ry_ - cy, 0.03), 0, 1) ** 1.5
SL = {
    'build': build,
    'shoulders': lambda: (
        (
            0.05
            * g(z, ztop - 0.03, 0.06)
            * np.clip(np.abs(x) / 0.12, 0, 1)
            * on('chest', UPPER_ARM_L, UPPER_ARM_R, 'neck')
        )[:, None]
        * np.c_[side, np.zeros(nV), np.zeros(nV)]
    ),
    'chest': lambda: (
        (0.06 * (g(x, 0.075, 0.045) + g(x, -0.075, 0.045)) * g(z, zcm, 0.05) * (y < cy) * on('chest', 'spine'))[:, None]
        * np.array([0, -1.0, 0])
    ),
    'waist': lambda: (-0.2 * g(z, zw, 0.06) * torso)[:, None] * across(1, 1),
    'hips': lambda: (0.18 * g(z, zh + 0.03, 0.08) * torso)[:, None] * across(1, 0.5),
    'pelvis': lambda: (0.18 * g(z, zh + 0.14, 0.05) * torso)[:, None] * across(1, 0.5),
    'rear': lambda: (
        (
            0.05
            * (g(x, 0.075, 0.05) + g(x, -0.075, 0.05))
            * np.where(z > zh - 0.02, g(z, zh - 0.02, 0.06), g(z, zh - 0.02, 0.035))
            * np.clip(np.abs(x) / 0.035, 0, 1)
            * rdepth
            * torso
        )[:, None]
        * np.array([0, 1.0, 0])
    ),
    'belly': lambda: (
        (0.035 * g(x, 0, 0.07) * g(z, zw - 0.02, 0.06) * (y < cy) * torso)[:, None] * np.array([0, -1.0, 0])
    ),
    'arms': lambda: limb([UPPER_ARM_L, UPPER_ARM_R, FOREARM_L, FOREARM_R], 0.2),
    'legs': lambda: limb([THIGH_L, THIGH_R, 'shin.L', 'shin.R'], 0.2),
    'thighs': lambda: limb([THIGH_L, THIGH_R], 0.22, False),
    'neck': lambda: limb(['neck'], 0.25),
}
D = {k: f() for k, f in SL.items()}
for k_ in D:
    D[k_][np.linalg.norm(D[k_], axis=1) < 2e-4] = (
        0
    )
own = {nm_: {k_: D[k_][sl_] for k_ in D} for nm_, sl_ in tsl.items()}
D = {k_: D[k_][:nB] for k_ in D}
P = P[:nB]
nV = nB
kd = kdtree.KDTree(nV)
for i, p in enumerate(P):
    kd.insert(Vector(p), i)
kd.balance()
others = [
    o
    for o in bpy.data.objects
    if o.type == 'MESH'
    and o is not body
    and (o.name.startswith(('part_', 'hand_', 'prop_', 'ear_')) or o.name == 'tail')
]
link = {}
KN = int(flag('--near', 6))


def pushed(Dk, il):
    ix_, w_ = il
    return (Dk[ix_] * w_[..., None]).sum(1)


def push_on(o, k_):
    pb_ = pushed(D[k_], link[o.name][1]) * link[o.name][2][:, None]
    if o.name not in own:
        return pb_
    w_ = np.clip(1 - np.linalg.norm(own[o.name][k_] - pb_, axis=1) / 0.003, 0, 1)[:, None]
    return pb_ + w_ * (own[o.name][k_] - pb_)


for o in others:
    n = len(o.data.vertices)
    Q = np.zeros(n * 3)
    o.data.vertices.foreach_get('co', Q)
    Q = Q.reshape(-1, 3)

    def near(q):
        hs = [(i_, d_) for co_, i_, d_ in kd.find_n(Vector(q), 12) if abs(q[0]) < 0.01 or co_.x * q[0] >= 0][:KN]
        return hs or [kd.find(Vector(q))[1:]]

    Mw = np.array(o.matrix_world)
    Qw = Q @ Mw[:3, :3].T + Mw[:3, 3]
    kn_ = KN if o.name.startswith('part_') else 1
    hits = [near(q)[:kn_] for q in Qw]
    idx = np.array([[h[min(j, len(h) - 1)][0] for j in range(kn_)] for h in hits])
    dk_ = np.array([[h[min(j, len(h) - 1)][1] for j in range(kn_)] for h in hits])
    dist = dk_[:, 0]
    wk_ = 1.0 / (dk_ + 0.004)
    wk_ /= wk_.sum(1, keepdims=True)
    att = (
        np.ones(n) if o.name.startswith(('part_', 'prop_', 'ear_')) else np.exp(-dist / 0.03)
    )
    link[o.name] = (Q, (idx, wk_), att)
bake = kv(flag('--bake'))
start = kv(flag('--set'))


def move(name, v):
    global P
    P = P + v * D[name]
    for o in others:
        Q, idx, att = link[o.name]
        link[o.name] = (Q + v * push_on(o, name), idx, att)


for k_, v_ in bake.items():
    move(k_, v_)
me.vertices.foreach_set('co', P.ravel())
me.update()
for o in others:
    Q = link[o.name][0]
    o.data.vertices.foreach_set('co', Q.ravel())
    o.data.update()
for o in [body] + others:
    if o.data.shape_keys is None:
        o.shape_key_add(name='Basis', from_mix=False)
    base = P if o is body else link[o.name][0]
    for k_, Dk in D.items():
        sk = o.data.shape_keys.key_blocks.get(k_) or o.shape_key_add(name=k_, from_mix=False)
        sk.slider_min, sk.slider_max = -1.0, 1.0
        dv = Dk if o is body else push_on(o, k_)
        Qo = link[o.name][0] if o is not body else None
        if Qo is not None and o.get('attach') == 'on' and np.linalg.norm(Qo.max(0) - Qo.min(0)) < 0.06:
            dv = np.tile(dv[np.argmax(np.linalg.norm(dv, axis=1))], (len(dv), 1))
        elif Qo is not None and o.name.startswith('prop_') and o.get('attach') == 'on':
            dv = np.tile(
                np.median(dv, axis=0), (len(dv), 1)
            )
        dv = np.where(np.linalg.norm(dv, axis=1, keepdims=True) < 2e-4, 0, dv)
        sk.data.foreach_set('co', (base + dv).ravel())
        sk.value = start.get(k_, 0.0)
print(
    'shape: %d sliders on %d objects (%s); baked %s; starting %s'
    % (len(D), 1 + len(others), ', '.join(D), bake or 'none', start or 'all at 0')
)
for k_, Dk in D.items():
    print('  %-9s moves up to %.1f cm' % (k_, 100 * np.linalg.norm(Dk, axis=1).max()))
if flag('--hide-under') is not None and tights:
    import bmesh
    from mathutils.bvhtree import BVHTree

    nr_ = int(flag('--hide-under'))
    Bc = np.zeros(len(me.vertices) * 3)
    me.vertices.foreach_get('co', Bc)
    Bc = Bc.reshape(-1, 3)
    vv_, ff_, off_ = [], [], 0
    for o in tights:
        Mw_ = o.matrix_world
        vv_ += [tuple(Mw_ @ v.co) for v in o.data.vertices]
        ff_ += [tuple(i + off_ for i in p_.vertices) for p_ in o.data.polygons]
        off_ += len(o.data.vertices)
    bt_ = BVHTree.FromPolygons(vv_, ff_, all_triangles=False)
    Mb_ = body.matrix_world
    ca_ = me.attributes.get('bare_cover')
    cov_ = np.zeros(len(me.vertices))
    if ca_ is not None:
        ca_.data.foreach_get('value', cov_)
    under = np.array(
        [
            cov_[i] > 0.5 and (lambda h: h[0] is not None and h[3] < 0.015)(bt_.find_nearest(Mb_ @ Vector(Bc[i])))
            for i in range(len(Bc))
        ]
    )
    tl_ = bpy.data.objects.get('tail')
    if tl_ is not None and len(tl_.data.vertices):
        Tw_ = np.array([tuple(tl_.matrix_world @ v.co) for v in tl_.data.vertices])
        kt_ = kdtree.KDTree(len(Tw_))
        for k_, q_ in enumerate(Tw_):
            kt_.insert(Vector(q_), k_)
        kt_.balance()
        under &= np.array([kt_.find(Mb_ @ Vector(q_))[2] > 0.04 for q_ in Bc])
    ed_ = np.zeros(len(me.edges) * 2, int)
    me.edges.foreach_get('vertices', ed_)
    ed_ = ed_.reshape(-1, 2)
    deep = under.copy()
    for _ in range(nr_):
        bad_ = ~deep
        nb_ = np.zeros(len(deep), bool)
        nb_[ed_[bad_[ed_[:, 0]], 1]] = True
        nb_[ed_[bad_[ed_[:, 1]], 0]] = True
        deep &= ~nb_
    bm_ = bmesh.new()
    bm_.from_mesh(me)
    bm_.verts.ensure_lookup_table()
    gone_ = [f for f in bm_.faces if all(deep[v.index] for v in f.verts)]
    bmesh.ops.delete(bm_, geom=gone_, context='FACES_ONLY')
    loose_ = [v for v in bm_.verts if not v.link_faces]
    bmesh.ops.delete(bm_, geom=loose_, context='VERTS')
    bm_.to_mesh(me)
    bm_.free()
    me.update()
    print(
        'shape: %d skin faces under %s hidden (%d rings kept at the edges)'
        % (len(gone_), ', '.join(o.name for o in tights), nr_)
    )
bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(out))
