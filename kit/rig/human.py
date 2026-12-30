import sys
import os
import json
import math
import numpy as np
import bpy
from mathutils import Vector
import bmesh
from scipy.spatial import cKDTree
import zipfile

TARGET_FILE = '.target'
BASE_COLOUR = 'Base Color'
THIGH = 'thigh.'


argv = sys.argv[sys.argv.index('--') + 1 :]
S = json.load(open(argv[0]))
out = argv[1]


def flag(n, d=None):
    return argv[argv.index(n) + 1] if n in argv else d


os.makedirs(out, exist_ok=True)
D = os.path.abspath(
    S['data']
)


def read_obj(p):
    V, T, F = [], [], []
    g = None
    for ln in open(p):
        if ln.startswith('v '):
            V.append([float(x) for x in ln.split()[1:4]])
        elif ln.startswith('vt '):
            T.append([float(x) for x in ln.split()[1:3]])
        elif ln.startswith('g '):
            g = ln.split()[1]
        elif ln.startswith('f '):
            it = [w.split('/') for w in ln.split()[1:]]
            F.append(([int(a[0]) - 1 for a in it], [int(a[1]) - 1 if len(a) > 1 and a[1] else -1 for a in it], g))
    return np.array(V), np.array(T) if T else np.zeros((0, 2)), F


V0, UV, FACES = read_obj(os.path.join(D, '3dobjs', 'base.obj'))
_tc = {}


def target(rel):
    """a .target file: lines of `vertex dx dy dz`; None when the data has no such target"""
    if rel in _tc:
        return _tc[rel]
    p = os.path.join(D, 'targets', rel + TARGET_FILE)
    t = None
    if os.path.exists(p):
        a = np.array([[float(x) for x in ln.split()] for ln in open(p) if ln.strip() and not ln.startswith('#')])
        if a.size:
            t = (a[:, 0].astype(int), a[:, 1:4])
    _tc[rel] = t
    return t


def ends(v):
    """a 0..1 slider's weights on its min, average and max targets"""
    return {'min': max(0.0, 1 - 2 * v), 'average': 1 - abs(2 * v - 1), 'max': max(0.0, 2 * v - 1)}


def ages(y):
    """age in years over the four age targets (1, 11, 25 and 90 years), straight-line between neighbours"""
    pts = [(1, 'baby'), (11, 'child'), (25, 'young'), (90, 'old')]
    y = min(max(y, 1), 90)
    w = {}
    for (a, na), (b, nb) in zip(pts, pts[1:]):
        if a <= y <= b:
            t = (y - a) / (b - a)
            w[na] = 1 - t
            w[nb] = t
            break
    return {k: v for k, v in w.items() if v > 1e-6}


def add_build(H, Q, add, base, g, k, p):
    for e, we in H.items():
        add('macrodetails/height/%s-%sheight' % (base, e), k * we)
    for e, we in Q.items():
        add('macrodetails/proportions/%s-%sproportions' % (base, e), k * we)
    if g == 'female':
        for c_, wc in ends(p.get('breast_size', 0.5)).items():
            for f_, wf in ends(p.get('breast_firmness', 0.5)).items():
                add('breast/%s-%scup-%sfirmness' % (base, c_, f_), k * wc * wf)


def add_mix(A, G, H, M, Q, W, add, p):
    for g, wg in G.items():
        for a, wa in A.items():
            for race, wr in p.get('race', {'caucasian': 1}).items():
                add('macrodetails/%s-%s-%s' % (race, g, a), wr * wg * wa)
            for m, wm in M.items():
                for w_, ww in W.items():
                    base = '%s-%s-%smuscle-%sweight' % (g, a, m, w_)
                    k = wg * wa * wm * ww
                    add('macrodetails/universal-' + base, k)
                    add_build(H, Q, add, base, g, k, p)


def body_at(p):
    """the base mesh with the macro targets of p (gender, age, muscle, weight, height, proportions, race) added"""
    V = V0.copy()
    used = []
    G = {k: v for k, v in {'female': 1 - p['gender'], 'male': p['gender']}.items() if v > 1e-6}
    A = ages(p.get('age', 25))
    M = {k: v for k, v in ends(p['muscle']).items() if v > 1e-6}
    W = {k: v for k, v in ends(p['weight']).items() if v > 1e-6}

    def add(rel, w):
        t = target(rel)
        if t is None or w < 1e-6:
            return
        V[t[0]] += w * t[1]
        used.append((rel, round(w, 3)))

    h = p.get('height', 0.5)
    H = {'min': max(0.0, 1 - 2 * h), 'max': max(0.0, 2 * h - 1)}
    q = p.get('proportions', 0.5)
    Q = {'ideal': max(0.0, 2 * q - 1), 'uncommon': max(0.0, 1 - 2 * q)}
    add_mix(A, G, H, M, Q, W, add, p)
    for rel, w in p.get('detail', {}).items():
        for r_ in [rel.replace('{s}', 'l'), rel.replace('{s}', 'r')] if '{s}' in rel else [rel]:
            if target(r_) is None:
                sys.exit('human: no target %s' % r_)
            add(r_, w)
    return V, used


P0 = {
    k: S.get(k, d)
    for k, d in [
        ('gender', 1.0),
        ('age', 25),
        ('muscle', 0.5),
        ('weight', 0.5),
        ('height', 0.5),
        ('proportions', 0.5),
        ('race', {'caucasian': 1.0}),
        ('detail', {}),
        ('breast_size', 0.5),
        ('breast_firmness', 0.5),
    ]
}
saved = S.get('saved', {})
keys = S.get('keys', {})
Vb, used = body_at(P0)
print('base: %d targets, %s' % (len(used), ', '.join('%s %.2f' % u for u in used[:6])))
KV = {
    k: body_at({**P0, **ch, 'detail': {**P0['detail'], **ch.get('detail', {})}})[0] for k, ch in keys.items()
}
Vs = Vb + sum(saved.get(k, 0) * (KV[k] - Vb) for k in KV)

SK = json.load(open(os.path.join(D, 'rigs', 'default.mhskel')))
JN = SK['joints']


def jt(name, V=Vs):
    return V[JN[name]].mean(0)


def hd(b, V=Vs):
    return jt(SK['bones'][b]['head'], V)


def tl(b, V=Vs):
    return jt(SK['bones'][b]['tail'], V)


KIT = {
    'pelvis': (('root', 'h'), ('spine05', 'h')),
    'spine': (('spine05', 'h'), ('spine03', 't')),
    'chest': (('spine02', 'h'), ('spine01', 't')),
    'neck': (('neck01', 'h'), ('neck03', 't')),
    'head': (('head', 'h'), ('head', 't')),
}
PARENT = {'spine': 'pelvis', 'chest': 'spine', 'neck': 'chest', 'head': 'neck'}
FROM = {
    'pelvis': ['root', 'pelvis.L', 'pelvis.R'],
    'spine': ['spine05', 'spine04', 'spine03'],
    'chest': ['spine02', 'spine01', 'clavicle.L', 'clavicle.R', 'breast.L', 'breast.R'],
    'neck': ['neck01', 'neck02', 'neck03'],
    'head': [],
}
for s in 'LR':
    for kb, a, b, par, mh in [
        ('upper_arm', 'upperarm01', 'upperarm02', 'chest', ['shoulder01', 'upperarm01', 'upperarm02']),
        ('forearm', 'lowerarm01', 'lowerarm02', 'upper_arm', ['lowerarm01', 'lowerarm02']),
        ('thigh', 'upperleg01', 'upperleg02', 'pelvis', ['upperleg01', 'upperleg02']),
        ('shin', 'lowerleg01', 'lowerleg02', 'thigh', ['lowerleg01', 'lowerleg02']),
        ('foot', 'foot', 'foot', 'shin', ['foot'] + ['toe%d-%d' % (i, j) for i in range(1, 6) for j in range(1, 4)]),
    ]:
        n = kb + '.' + s
        KIT[n] = ((a + '.' + s, 'h'), (b + '.' + s, 't'))
        PARENT[n] = par if par in ('chest', 'pelvis') else par + '.' + s
        FROM[n] = [m + '.' + s for m in mh]
    n = 'hand.' + s
    KIT[n] = (('wrist.' + s, 'h'), ('metacarpal2.' + s, 't'))
    PARENT[n] = 'forearm.' + s
    FROM[n] = ['wrist.' + s] + ['metacarpal%d.%s' % (i, s) for i in range(1, 5)]
    for f in range(1, 6):
        for j in range(1, 4):
            n = ('thumb%d.%s' % (j, s)) if f == 1 else ('finger%d_%d.%s' % (f - 1, j, s))
            m = 'finger%d-%d.%s' % (f, j, s)
            KIT[n] = ((m, 'h'), (m, 't'))
            FROM[n] = [m]
            PARENT[n] = (
                'hand.' + s
                if j == 1
                else (('thumb%d.%s' % (j - 1, s)) if f == 1 else ('finger%d_%d.%s' % (f - 1, j - 1, s)))
            )
taken = {m for v in FROM.values() for m in v}
FROM['head'] = [
    b for b in SK['bones'] if b not in taken
]
KW = {}
MW = json.load(open(os.path.join(D, 'rigs', 'default_weights.mhw')))['weights']
for kb, ms in FROM.items():
    acc = {}
    for m in ms:
        for vi, w in MW.get(m, []):
            acc[vi] = acc.get(vi, 0) + w
    KW[kb] = acc

body_f = [f for f in FACES if f[2] == 'body']
bv = sorted({i for f in body_f for i in f[0]})


def kit_frame(V):
    return np.c_[V[:, 0], -V[:, 2], V[:, 1]] * 0.1


Ks = kit_frame(Vs)
z0 = Ks[bv, 2].min()
top = Ks[bv, 2].max()
SC = (S['stature'] / (top - z0)) if S.get('stature') else 1.0


def to_kit(V):
    K = kit_frame(V)
    K[:, 2] -= z0
    return K * SC


Kb, Kk, Kv = to_kit(Vb), {k: to_kit(v) for k, v in KV.items()}, to_kit(Vs)
for so in S.get('soften', []):
    ring = {}
    for f in body_f:
        for a, b in zip(f[0], f[0][1:] + f[0][:1]):
            ring.setdefault(a, set()).add(b)
            ring.setdefault(b, set()).add(a)
    for Vk in [Kb, Kv, *Kk.values()]:
        c0 = Vk[JN[so['joint']]].mean(0)
        if so.get('front'):
            bb = np.array(bv)
            cand = bb[np.linalg.norm(Vk[bb] - c0, axis=1) < so['front']]
            c0 = Vk[cand[np.argmin(Vk[cand, 1])]].copy()
        near = [v for v in bv if np.linalg.norm(Vk[v] - c0) < so.get('r', 0.025)]
        for _ in range(so.get('n', 20)):
            new_ = {v: Vk[list(ring[v])].mean(0) for v in near}
            for v, q in new_.items():
                Vk[v] = 0.5 * Vk[v] + 0.5 * q


def tokit_pt(p):
    return to_kit(p[None])[0]


J = {}
for n, ((a, ea), (b, eb)) in KIT.items():
    h_ = hd(a) if ea == 'h' else tl(a)
    t_ = hd(b) if eb == 'h' else tl(b)
    J[n] = [[round(float(x), 4) for x in tokit_pt(h_)], [round(float(x), 4) for x in tokit_pt(t_)]]
J['parent'] = PARENT
json.dump(J, open(os.path.join(out, 'joints.json'), 'w'), indent=1)
print('stature %.3f m (scale %.3f), %d bones' % ((top - z0) * SC, SC, len(KIT)))

for o in list(bpy.data.objects):
    bpy.data.objects.remove(o)
sc = bpy.context.scene


def key_and_weigh(Wsrc, idx, keyset, o, vs):
    if keyset:
        o.shape_key_add(name='Basis', from_mix=False)
        for k, Vkey in keyset.items():
            kb = o.shape_key_add(name=k, from_mix=False)
            kb.slider_min = min(-1, saved.get(k, 0))
            kb.slider_max = max(1, saved.get(k, 0))
            for j, v in enumerate(vs):
                kb.data[j].co = Vector(Vkey[v])
            kb.value = saved.get(k, 0)
    for kb_, ws in Wsrc.items():
        g = o.vertex_groups.new(name=kb_)
        for v, w in ws.items():
            if v in idx and w > 1e-4:
                g.add([idx[v]], w, 'REPLACE')


def mesh_obj(name, faces, uv_faces, Vk, keyset, Wsrc, mat):
    vs = sorted({i for f in faces for i in f})
    idx = {v: k for k, v in enumerate(vs)}
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(Vk[v]) for v in vs], [], [[idx[i] for i in f] for f in faces])
    if uv_faces is not None:
        ul = me.uv_layers.new(name='UVMap')
        li = 0
        for _f, tf in zip(faces, uv_faces):
            for t in tf:
                ul.data[li].uv = tuple(UV[t]) if t >= 0 else (0, 0)
                li += 1
    me.polygons.foreach_set('use_smooth', [True] * len(me.polygons))
    me.materials.append(mat)
    o = bpy.data.objects.new(name, me)
    sc.collection.objects.link(o)
    key_and_weigh(Wsrc, idx, keyset, o, vs)
    return o, vs


def material(name, rgb, rough=0.55, sss=0.0, img=None):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes['Principled BSDF']
    b.inputs[BASE_COLOUR].default_value = (*rgb, 1)
    b.inputs['Roughness'].default_value = rough
    if sss:
        b.inputs['Subsurface Weight'].default_value = sss
        b.inputs['Subsurface Radius'].default_value = (0.9, 0.35, 0.2)
    if img:
        t = m.node_tree.nodes.new('ShaderNodeTexImage')
        t.image = bpy.data.images.load(os.path.abspath(img))
        t.image.pack()
        m.node_tree.links.new(t.outputs['Color'], b.inputs[BASE_COLOUR])
    return m


def lin(hx):
    c = [int(hx.lstrip('#')[i : i + 2], 16) / 255 for i in (0, 2, 4)]
    return [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c]


TONES = S.get('skin_tones', [])
tone = next((t for t in TONES if t['id'] == S.get('skin_tone')), None)
skin = material('skin', lin(tone['hex']) if tone else S.get('skin', [0.72, 0.5, 0.38]), 0.5, 0.15)
body, bvs = mesh_obj('body', [f[0] for f in body_f], [f[1] for f in body_f], Kb, Kk, KW, skin)

U = S.get('underwear', {})
hipz = (J['thigh.L'][0][2] + J['thigh.R'][0][2]) / 2
tf = [f for f in FACES if f[2] == 'helper-tights']
zz = lambda f: Kv[f[0], 2]
ec = {}
for f in tf:
    for a, b in zip(f[0], f[0][1:] + f[0][:1]):
        e_ = (min(a, b), max(a, b))
        ec[e_] = ec.get(e_, 0) + 1
rimz = [Kv[v, 2] for e_, c_ in ec.items() if c_ == 1 for v in e_ if Kv[v, 2] > hipz]
utop = min(hipz + U.get('top', 0.10), (min(rimz) - 0.006) if rimz else 9)
print(
    'underwear: waistband %.3f m above the hips (the helper reaches %.3f)'
    % (utop - hipz, (min(rimz) - hipz) if rimz else -1)
)
brief = [f for f in tf if zz(f).min() < utop and zz(f).max() > hipz - U.get('bottom', 0.13) - 0.05]
uw = material('underwear', U.get('colour', [0.08, 0.08, 0.09]), 0.8)
under, uvs = mesh_obj('part_underwear', [f[0] for f in brief], None, Kb, Kk, KW, uw)

bm = bmesh.new()
bm.from_mesh(under.data)
bmesh.ops.triangulate(bm, faces=bm.faces[:])
r = bmesh.ops.bisect_plane(
    bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], plane_co=(0, 0, utop), plane_no=(0, 0, 1), clear_outer=True
)
for sd, sg in (('L', 1), ('R', -1)):
    h_, t_ = np.array(J[THIGH + sd][0]), np.array(J[THIGH + sd][1])
    d_ = (t_ - h_) / np.linalg.norm(t_ - h_)
    side = [
        e
        for e in bm.verts[:] + bm.edges[:] + bm.faces[:]
        if (e.co.x if isinstance(e, bmesh.types.BMVert) else sum(v.co.x for v in e.verts) / len(e.verts)) * sg > 0
    ]
    bmesh.ops.bisect_plane(
        bm, geom=side, plane_co=tuple(h_ + d_ * U.get('bottom', 0.13)), plane_no=tuple(d_), clear_outer=True
    )
bm.normal_update()
lift = U.get('lift', 0.004)
for lay in bm.verts.layers.shape.values():
    for v in bm.verts:
        v[lay] = v[lay] + v.normal * lift
for v in bm.verts:
    v.co += v.normal * lift
bm.to_mesh(under.data)
bm.free()
under.data.polygons.foreach_set('use_smooth', [True] * len(under.data.polygons))

bpos = {v: k for k, v in enumerate(bvs)}
BFk = np.array([[bpos[i] for i in f] for f in [f[0] for f in body_f]])


def vnorm(P):
    n = np.zeros_like(P)
    for a, b, c in ((0, 1, 2), (2, 3, 0)):
        fn = np.cross(P[BFk[:, b]] - P[BFk[:, a]], P[BFk[:, c]] - P[BFk[:, a]])
        for i in range(4):
            np.add.at(n, BFk[:, i], fn)
    return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)


def skin_of(Vk):
    return Vk[bvs]


Pb = skin_of(Kb)
Nb = vnorm(Pb)
kd = cKDTree(Pb)
U0 = (
    np.array([v.co for v in under.data.shape_keys.key_blocks['Basis'].data])
    if under.data.shape_keys
    else np.array([v.co for v in under.data.vertices])
)
dd, nn = kd.query(U0, k=4)
ww = 1 / np.maximum(dd, 1e-5)
ww /= ww.sum(1, keepdims=True)
off = U0[:, None, :] - Pb[nn]
h = (off * Nb[nn]).sum(2)
tang = off - h[..., None] * Nb[nn]
if under.data.shape_keys:
    for k in KV:
        Pk = skin_of(Kk[k])
        Uk = U0 + ((Pk[nn] - Pb[nn]) * ww[..., None]).sum(1)
        kb = under.data.shape_keys.key_blocks[k]
        for j, v in enumerate(Uk):
            kb.data[j].co = Vector(v)

shells = []
for sh in S.get('shells', []):
    cz = J['chest'][0][2]
    armw = {}
    for kb_, ws_ in KW.items():
        if kb_.startswith(('upper_arm', 'forearm', 'hand', 'finger', 'thumb')):
            for v, w in ws_.items():
                armw[v] = armw.get(v, 0) + w
    pick = [
        f
        for f in body_f
        if Kv[f[0], 2].max() > cz + sh['z'][0]
        and Kv[f[0], 2].min() < cz + sh['z'][1]
        and max(armw.get(v, 0) for v in f[0]) < sh.get('arm', 0.33)
    ]
    lift = sh.get('lift', 0.006)
    sv = sorted({i for f in pick for i in f[0]})
    si = {v: k for k, v in enumerate(sv)}
    nb = [set() for _ in sv]
    for f in pick:
        for a, b in zip(f[0], f[0][1:] + f[0][:1]):
            nb[si[a]].add(si[b])
            nb[si[b]].add(si[a])
    edge = {}
    for f in pick:
        for a, b in zip(f[0], f[0][1:] + f[0][:1]):
            e_ = (min(a, b), max(a, b))
            edge[e_] = edge.get(e_, 0) + 1
    rim = {si[v] for e_, c_ in edge.items() if c_ == 1 for v in e_}
    rnb = {
        i: [] for i in rim
    }
    for e_, c_ in edge.items():
        if c_ == 1:
            rnb[si[e_[0]]].append(si[e_[1]])
            rnb[si[e_[1]]].append(si[e_[0]])
    nb = [[] if i in rim else list(x) for i, x in enumerate(nb)]

    def lifted(Vk):
        """the cloth stretched over the skin, not shrunk onto it: smoothed `smooth` times (it bridges the dip between the
        breasts and a nipple's point), then pushed back out wherever it came nearer the skin than `lift`"""
        P = skin_of(Vk)
        N = vnorm(P)
        kd_ = cKDTree(P)
        Q = Vk[sv] + N[[bpos[v] for v in sv]] * lift
        for _ in range(sh.get('smooth', 12)):
            Q = 0.5 * Q + 0.5 * np.array(
                [Q[n].mean(0) if n else (Q[rnb[i]].mean(0) if rnb.get(i) else Q[i]) for i, n in enumerate(nb)]
            )
            for _ in range(2):
                _, j = kd_.query(Q, k=6)
                d = ((Q[:, None, :] - P[j]) * N[j]).sum(2).min(1)
                jj = j[:, 0]
                Q += N[jj] * np.maximum(0, lift - d)[:, None]
        R = Vk.copy()
        R[sv] = Q
        return R

    KWs = {k: dict(v) for k, v in KW.items()}
    for kb_ in [k for k in KW if k.startswith(('upper_arm', 'forearm', 'hand', 'finger', 'thumb'))]:
        for v in sv:
            w = KWs[kb_].pop(v, 0)
            if w:
                KWs['chest'][v] = KWs['chest'].get(v, 0) + w
    o, _ = mesh_obj(
        'part_' + sh['name'],
        [f[0] for f in pick],
        [f[1] for f in pick],
        Lb := lifted(Kb),
        {k: Lb + (v - Kb) for k, v in Kk.items()},
        KWs,
        material(sh['name'], sh.get('colour', [0.12, 0.11, 0.1]), 0.8),
    )
    bm = bmesh.new()
    bm.from_mesh(o.data)
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bmesh.ops.bisect_plane(
        bm,
        geom=bm.verts[:] + bm.edges[:] + bm.faces[:],
        plane_co=(0, 0, cz + sh['z'][1]),
        plane_no=(0, 0, 1),
        clear_outer=True,
    )
    bmesh.ops.bisect_plane(
        bm,
        geom=bm.verts[:] + bm.edges[:] + bm.faces[:],
        plane_co=(0, 0, cz + sh['z'][0]),
        plane_no=(0, 0, 1),
        clear_inner=True,
    )
    bm.to_mesh(o.data)
    bm.free()
    o.data.polygons.foreach_set('use_smooth', [True] * len(o.data.polygons))
    shells.append(o)
    print('%s: %d faces from the skin' % (o.name, len(pick)))

E = os.path.join(D, 'eyes', 'high-poly')
ev, et, ef = read_obj(os.path.join(E, 'high-poly.obj'))
ef = [f for f in ef if not (np.mean([et[t][0] for t in f[1]]) > 0.8 and np.mean([et[t][1] for t in f[1]]) < 0.2)]
fit, scl = [], {}
for ln in open(os.path.join(E, 'high-poly.mhclo')):
    w = ln.split()
    if not w or w[0].startswith('#'):
        continue
    if w[0] in ('x_scale', 'y_scale', 'z_scale'):
        scl[w[0][0]] = (int(w[1]), int(w[2]), float(w[3]))
    elif len(w) == 9 and fit is not None and all(c.lstrip('-').replace('.', '').isdigit() for c in w):
        fit.append(w)
fit = np.array(fit, float)
fi = fit[:, :3].astype(int)
fw = fit[:, 3:6]
fo = fit[:, 6:9]


def eyes_at(V):
    s = np.array([abs(V[scl[a][0], i] - V[scl[a][1], i]) / scl[a][2] for i, a in enumerate('xyz')])
    return (V[fi] * fw[:, :, None]).sum(1) + fo * s


UVe = et
eye_m = material('eyes', [1, 1, 1], 0.35, 0, os.path.join(D, 'eyes', 'materials', S.get('eyes', 'brown') + '_eye.png'))
me = bpy.data.meshes.new('eyes')
Ke = to_kit(eyes_at(Vb))
me.from_pydata([tuple(v) for v in Ke], [], [f[0] for f in ef])
ul = me.uv_layers.new(name='UVMap')
li = 0
for f in ef:
    for t in f[1]:
        ul.data[li].uv = tuple(et[t])
        li += 1
me.polygons.foreach_set('use_smooth', [True] * len(me.polygons))
me.materials.append(eye_m)
eyes = bpy.data.objects.new('eyes', me)
sc.collection.objects.link(eyes)
if KV:
    eyes.shape_key_add(name='Basis', from_mix=False)
    for k, Vkey in KV.items():
        kb = eyes.shape_key_add(name=k, from_mix=False)
        kb.slider_min = min(-1, saved.get(k, 0))
        kb.slider_max = max(1, saved.get(k, 0))
        for j, v in enumerate(to_kit(eyes_at(Vkey))):
            kb.data[j].co = Vector(v)
        kb.value = saved.get(k, 0)
EYE_SIDE = {}
for i_, v_ in enumerate(Ke):
    EYE_SIDE.setdefault(1 if v_[0] >= 0 else -1, []).append(i_)
EYE_C = {k_: Vector([sum(Ke[i_][a_] for i_ in ix_) / len(ix_) for a_ in range(3)]) for k_, ix_ in EYE_SIDE.items()}
for k_, ix_ in EYE_SIDE.items():
    eyes.vertex_groups.new(name='eyeball.' + ('L' if k_ * J['upper_arm.L'][0][0] > 0 else 'R')).add(ix_, 1.0, 'REPLACE')

FACE, MOUTH = [], []
if S.get('talking_face'):
    import zipfile

    FD = {}
    for zn_, sub_ in (('faceunits01.zip', 'targets/faceunits/'), ('visemes02.zip', 'targets/visemes/')):
        with zipfile.ZipFile(
            os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'third_party', 'makehuman', 'face', zn_)
        ) as z_:
            for n_ in sorted(z_.namelist()):
                if not (n_.startswith(sub_) and n_.endswith(TARGET_FILE)):
                    continue
                rows_ = [
                    ln.split() for ln in z_.read(n_).decode().splitlines() if ln.strip() and not ln.startswith('#')
                ]
                FD[n_[len(sub_) : -len(TARGET_FILE)]] = (
                    np.array([int(r[0]) for r in rows_], int),
                    np.array([[float(x) for x in r[1:4]] for r in rows_]).reshape(-1, 3),
                )
    if len(FD) != 67:
        sys.exit('human: the face packs hold %d shapes, not 52 + 15' % len(FD))
    FV = {}
    for n_, (ix_, d_) in FD.items():
        Vf_ = Vb.copy()
        if len(ix_):
            Vf_[ix_] += d_
        FV[n_] = Vf_
    FACE = sorted(FV)
    KR = to_kit(Vb)

    def fk(V):
        return Kb + to_kit(V) - KR

    def face_keys(o, at):
        """each face shape as a shape key on o (0 to 1, at rest 0); at(V) gives o's points for a base mesh V"""
        if not o.data.shape_keys:
            o.shape_key_add(name='Basis', from_mix=False)
        for n_ in FACE:
            kb = o.shape_key_add(name=n_, from_mix=False)
            kb.slider_min, kb.slider_max = 0.0, 1.0
            for j, v in enumerate(at(FV[n_])):
                kb.data[j].co = Vector(v)
            kb.value = 0.0

    face_keys(body, lambda V: fk(V)[bvs])
    face_keys(eyes, lambda V: to_kit(eyes_at(V)))
    teeth_m = material('teeth', lin('#EDE6D6'), 0.3)
    tongue_m = material('tongue', lin('#B8545C'), 0.45, 0.1)
    for gn_, nm_, mt_ in (
        ('helper-upper-teeth', 'teeth_upper', teeth_m),
        ('helper-lower-teeth', 'teeth_lower', teeth_m),
        ('helper-tongue', 'tongue', tongue_m),
    ):
        ff_ = [f for f in FACES if f[2] == gn_]
        o_, ovs_ = mesh_obj(nm_, [f[0] for f in ff_], [f[1] for f in ff_], Kb, Kk, KW, mt_)
        miss_ = [v.index for v in o_.data.vertices if not v.groups]
        if miss_:
            (o_.vertex_groups.get('head') or o_.vertex_groups.new(name='head')).add(miss_, 1.0, 'REPLACE')
        face_keys(o_, lambda V, ovs_=ovs_: fk(V)[ovs_])
        MOUTH.append(o_)
    moved = {}
    for n_ in FACE:
        ix_ = FD[n_][0]
        moved[n_] = round(1000 * float(np.linalg.norm((fk(FV[n_]) - Kb)[ix_], axis=1).max()) if len(ix_) else 0.0, 2)
    BODY_STILL = 1e-6
    bix_ = np.array(bvs)
    stray = {n_: float(np.linalg.norm((fk(FV[n_]) - Kb)[np.setdiff1d(bix_, FD[n_][0])], axis=1).max()) for n_ in FACE}
    bad_ = [n_ for n_, d_ in stray.items() if d_ > BODY_STILL]
    if bad_:
        sys.exit(
            'human: face shapes move skin their packs leave alone: %s (%.2f mm)'
            % (bad_[:5], 1000 * max(stray.values()))
        )
    still = [n_ for n_ in FACE if moved[n_] < 0.3 and n_ != 'viseme_sil']
    print(
        'talking face: %d shapes (52 face, 15 speech), teeth and tongue; each moves %.1f to %.1f mm'
        % (len(FACE), min(v for k, v in moved.items() if k != 'viseme_sil'), max(moved.values()))
    )
    if still:
        sys.exit('human: face shapes that move under 0.3 mm: ' + ', '.join(still))
    json.dump(
        {'standard': 'Apple ARKit 52 + Meta 15 visemes', 'movesMm': moved},
        open(os.path.join(out, 'face.json'), 'w'),
        indent=1,
    )



def num(w):
    """whether every word is a number"""
    try:
        [float(c) for c in w]
        return True
    except ValueError:
        return False


def read_fit_line(fit_, meta_, scl_, sec_, shr_, w):
    if not w or w[0].startswith('#'):
        return sec_
    if not num(w[:1]):
        if w[0] in ('x_scale', 'y_scale', 'z_scale'):
            scl_[w[0][0]] = (int(w[1]), int(w[2]), float(w[3]))
        elif w[0].rpartition('shear_')[0] in ('', 'l_', 'r_') and w[0].startswith(('shear_', 'l_shear_', 'r_shear_')):
            shr_.setdefault(w[0][:-1], {})[w[0][-1]] = (int(w[1]), int(w[2]), float(w[3]), float(w[4]))
        elif w[0] in ('verts', 'delete_verts', 'weights'):
            sec_ = w[0]
        else:
            meta_[w[0]] = ' '.join(w[1:])
    elif sec_ == 'verts' and num(w):
        if len(w) == 9:
            fit_.append([float(c) for c in w])
        elif len(w) == 1:
            fit_.append([int(w[0])] * 3 + [1, 0, 0, 0, 0, 0])
    return sec_


def read_obj_line(F_, T_, V_, ln):
    if ln.startswith('v '):
        V_.append(ln)
    elif ln.startswith('vt '):
        T_.append([float(x) for x in ln.split()[1:3]])
    elif ln.startswith('f '):
        it_ = [q.split('/') for q in ln.split()[1:]]
        F_.append(([int(q[0]) - 1 for q in it_], [int(q[1]) - 1 if len(q) > 1 and q[1] else -1 for q in it_]))


def read_material(mat_, meta_, rd):
    for ln in rd(meta_['material']).decode(errors='replace').splitlines():
        w = ln.split()
        if w and not w[0].startswith(('#', '//')):
            mat_[w[0]] = ' '.join(w[1:])


def mh_proxy(zpath, folder):
    """A proxy from a pack zip: (points at a base mesh V, faces, uv faces, uvs, the material's settings, a file reader)."""
    z_ = zipfile.ZipFile(zpath)
    names_ = set(z_.namelist())

    def rd(n):
        """One file of the proxy's folder, read from the zip as bytes."""
        return z_.read(folder + '/' + n)

    clo_ = [n for n in names_ if n.startswith(folder + '/') and n.endswith('.mhclo')]
    if not clo_:
        sys.exit('human: no proxy in %s/%s' % (os.path.basename(zpath), folder))
    clo_ = z_.read(clo_[0]).decode(errors='replace').splitlines()
    meta_ = {}
    fit_ = []
    scl_ = {}
    shr_ = {}
    sec_ = ''
    for ln in clo_:
        w = ln.split()
        sec_ = read_fit_line(fit_, meta_, scl_, sec_, shr_, w)
    box_ = next((shr_[b] for b in ('shear_', 'l_shear_', 'r_shear_') if len(shr_.get(b, {})) == 3), None)
    if 'x' not in scl_ and box_:
        scl_ = {a: (box_[a][0], box_[a][1], box_[a][2] - box_[a][3], True) for a in 'xyz'}
    if 'x' not in scl_:
        sys.exit('human: %s has neither scale nor shear lines' % folder)
    for k in 'yz':
        scl_.setdefault(k, scl_['x'])
    V_, T_, F_ = [], [], []
    for ln in rd(meta_['obj_file']).decode(errors='replace').splitlines():
        read_obj_line(F_, T_, V_, ln)
    if len(fit_) != len(V_):
        sys.exit('human: %s fits %d of its %d points' % (folder, len(fit_), len(V_)))
    fit_ = np.array(fit_, float)
    fi_ = fit_[:, :3].astype(int)
    fw_ = fit_[:, 3:6]
    fo_ = fit_[:, 6:9]

    def span(V, sc, i):
        """One axis's scale: the body's span between the two points over the proxy's, signed for a shear box."""
        d = V[sc[0], i] - V[sc[1], i]
        return d / sc[2] if len(sc) > 3 else abs(d) / sc[2]

    def at(V):
        """The proxy's points placed on a body mesh V by the fitting's weights and offsets."""
        s = np.array([span(V, scl_[a], i) for i, a in enumerate('xyz')])
        return (V[fi_] * fw_[:, :, None]).sum(1) + fo_ * s

    mat_ = {}
    if meta_.get('material'):
        read_material(mat_, meta_, rd)
    return at, F_, T_, mat_, rd


def write_uvs(F_, T_, me):
    ul_ = me.uv_layers.new(name='UVMap')
    li_ = 0
    for f in F_:
        for q in f[1]:
            ul_.data[li_].uv = tuple(T_[q]) if q >= 0 else (0, 0)
            li_ += 1


def proxy_obj(name, at, F_, T_, mat):
    """The proxy as an object: its points in every body shape, its picture places, the face shapes, the head's weight."""
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(v) for v in to_kit(at(Vb))], [], [f[0] for f in F_])
    if T_:
        write_uvs(F_, T_, me)
    me.polygons.foreach_set('use_smooth', [True] * len(me.polygons))
    me.materials.append(mat)
    o = bpy.data.objects.new(name, me)
    sc.collection.objects.link(o)
    if KV:
        o.shape_key_add(name='Basis', from_mix=False)
        for k, Vkey in KV.items():
            kb = o.shape_key_add(name=k, from_mix=False)
            kb.slider_min = min(-1, saved.get(k, 0))
            kb.slider_max = max(1, saved.get(k, 0))
            for j, v in enumerate(to_kit(at(Vkey))):
                kb.data[j].co = Vector(v)
            kb.value = saved.get(k, 0)
    o.vertex_groups.new(name='head').add(
        list(range(len(me.vertices))), 1.0, 'REPLACE'
    )
    if FACE:
        face_keys(o, lambda V: to_kit(at(V)))
    MOUTH.append(o)
    return o


PACKS = os.path.abspath(
    S.get('packs', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'third_party', 'makehuman', 'packs'))
)

LA = S.get('lashes')
if LA:
    LA = LA if isinstance(LA, dict) else {}
    st_ = LA.get('style', 'mindfront_eyelashes_01')
    at_, F_, T_, _, _ = mh_proxy(
        os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            '..',
            'third_party',
            'makehuman',
            'lashes',
            'eyelashes01_cc0.zip',
        ),
        'eyelashes/' + st_,
    )
    proxy_obj('lashes', at_, F_, T_, material('lashes', lin(LA.get('colour', '#1E1410')), 0.5))
    print('lashes: %s, %d strands (%d faces)' % (st_, len(F_) // 2, len(F_)))

PNG_SIGN = b'\x89PNG\r\n\x1a\n'


def png_core(b):
    """A PNG with only the chunks that draw it: a pack picture whose colour profile or note chunk fails its checksum
    still loads, its pixels still checked."""
    if not b.startswith(PNG_SIGN):
        return b
    out, i = [PNG_SIGN], len(PNG_SIGN)
    while i + 8 <= len(b):
        n, kind = int.from_bytes(b[i : i + 4], 'big'), b[i + 4 : i + 8]
        if kind[0] < 97 or kind == b'tRNS':
            out.append(b[i : i + 12 + n])
        i += 12 + n
    return b''.join(out)


HS = S.get('hair_style')
if HS:
    at_, F_, T_, mt_, rd_ = mh_proxy(os.path.join(PACKS, HS['pack']), 'hair/' + HS['style'])
    hm = material('hair', lin(HS.get('colour', '#5A3A28')), 0.45)
    tex_ = mt_.get('diffuseTexture')
    if tex_:
        import io
        from PIL import Image as PImage

        im_ = np.asarray(PImage.open(io.BytesIO(png_core(rd_(tex_)))).convert('RGBA')).astype(np.float32) / 255
        L_ = im_[..., :3].mean(2)
        Lm_ = np.median(L_[im_[..., 3] > 0.5]) if (im_[..., 3] > 0.5).any() else 0.5
        root_ = (
            np.array([((int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16))) for h in [HS.get('colour', '#5A3A28')]][0])
            / 255
        )
        k_ = np.clip(L_ / max(Lm_, 1e-3), 0.45, 1.35)[..., None]
        out_ = np.dstack([np.clip(root_ * k_, 0, 1), im_[..., 3]])[::-1]
        img_ = bpy.data.images.new('hair', out_.shape[1], out_.shape[0], alpha=True)
        img_.pixels.foreach_set(out_.astype(np.float32).ravel())
        img_.pack()
        nt_ = hm.node_tree
        bs_ = nt_.nodes['Principled BSDF']
        tx_ = nt_.nodes.new('ShaderNodeTexImage')
        tx_.image = img_
        nt_.links.new(tx_.outputs['Color'], bs_.inputs[BASE_COLOUR])
        nt_.links.new(tx_.outputs['Alpha'], bs_.inputs['Alpha'])
        if hasattr(hm, 'surface_render_method'):
            hm.surface_render_method = 'DITHERED'
    proxy_obj('hair', at_, F_, T_, hm)
    print('hair: %s from %s, %d faces' % (HS['style'], HS['pack'], len(F_)))

arm = bpy.data.armatures.new('skel')
ao = bpy.data.objects.new('skel', arm)
sc.collection.objects.link(ao)
bpy.context.view_layer.objects.active = ao
bpy.ops.object.mode_set(mode='EDIT')
for n in KIT:
    h_, t_ = Vector(J[n][0]), Vector(J[n][1])
    if (t_ - h_).length < 1e-3:
        t_ = h_ + Vector((0, 0, 0.02))
    b = arm.edit_bones.new(n)
    b.head = h_
    b.tail = t_
for n, p in PARENT.items():
    eb = arm.edit_bones[n]
    eb.parent = arm.edit_bones[p]
    eb.use_connect = (eb.head - arm.edit_bones[p].tail).length < 1e-4
for k_, c_ in EYE_C.items():
    eb = arm.edit_bones.new('eyeball.' + ('L' if k_ * J['upper_arm.L'][0][0] > 0 else 'R'))
    eb.head = c_
    eb.tail = c_ + Vector((0, -0.02, 0))
    eb.parent = arm.edit_bones['head']
    eb.use_connect = False
for s_ in 'LR':
    tb_ = arm.edit_bones[THIGH + s_]
    hb_ = arm.edit_bones.new('hip.' + s_)
    hb_.head = tb_.head.copy()
    hb_.tail = tb_.head + (tb_.tail - tb_.head) * 0.5
    hb_.roll = tb_.roll
    hb_.parent = arm.edit_bones['pelvis']
    hb_.use_connect = False
JH_ = [
    (hn_ + '.' + s_, lo_ + '.' + s_, up_ + '.' + s_, bd_, rr_)
    for hn_, lo_, up_, bd_, rr_ in (
        ('knee', 'shin', 'thigh', S.get('knee_band', 0.06), 0.12),
        ('elbow', 'forearm', 'upper_arm', S.get('elbow_band', 0.05), 0.08),
    )
    for s_ in 'LR'
]
for hn_, lo_, up_, _bd, _rr in JH_:
    lb_ = arm.edit_bones[lo_]
    hb_ = arm.edit_bones.new(hn_)
    hb_.head = lb_.head.copy()
    hb_.tail = lb_.head + (lb_.tail - lb_.head) * 0.5
    hb_.roll = lb_.roll
    hb_.parent = arm.edit_bones[up_]
    hb_.use_connect = False
bpy.ops.object.mode_set(mode='OBJECT')
for hn_, lo_, _up, _bd, _rr in JH_:
    c_ = ao.pose.bones[hn_].constraints.new('COPY_ROTATION')
    c_.target = ao
    c_.subtarget = lo_
    c_.owner_space = 'LOCAL'
    c_.target_space = 'LOCAL'
    c_.mix_mode = 'REPLACE'
    c_.influence = 0.5
for s_ in 'LR':
    c_ = ao.pose.bones['hip.' + s_].constraints.new('COPY_ROTATION')
    c_.target = ao
    c_.subtarget = THIGH + s_
    c_.owner_space = 'LOCAL'
    c_.target_space = 'LOCAL'
    c_.mix_mode = 'REPLACE'
    c_.influence = 0.5


def cheek(c, H_):
    return c.y > H_.y + 0.02 and abs(c.x) < abs(H_.x) + S.get('cheek_side', 0.08)


def weigh_hip(band, n, o, pg, s_):
    tg = o.vertex_groups.get(THIGH + s_)
    hg = o.vertex_groups.new(name='hip.' + s_)
    H_ = Vector(J[THIGH + s_][0])
    if not (tg and pg):
        return n
    for v in o.data.vertices:
        c = v.co
        w_ = {g.group: g.weight for g in v.groups}
        t_ = w_.get(tg.index, 0.0)
        q_ = w_.get(pg.index, 0.0)
        if c.y < H_.y - 0.03 or t_ + q_ < 0.02 or cheek(c, H_):
            continue
        m_ = min(t_, q_)
        t_, q_, h_ = t_ - m_, q_ - m_, 2 * m_
        near = (c.x - H_.x) * (1 if H_.x >= 0 else -1) >= -0.5 * abs(H_.x) and (H_ - c).length <= 0.20
        b_ = 1.0 - abs(c.z - H_.z) / band
        if near and b_ > 0:
            b_ = b_ * b_ * (3 - 2 * b_)
            h_ += (t_ + q_) * b_
            t_ *= 1 - b_
            q_ *= 1 - b_
        if h_ < 1e-4:
            continue
        tg.add([v.index], t_, 'REPLACE')
        pg.add([v.index], q_, 'REPLACE')
        hg.add([v.index], h_, 'REPLACE')
        n += 1
    return n


def hip_helpers(o):
    band = S.get('hip_band', 0.07)
    n = 0
    pg = o.vertex_groups.get('pelvis')
    for s_ in 'LR':
        n = weigh_hip(band, n, o, pg, s_)
    return n


def butt_together(o):
    """the cheek behind the joint and the hip's outer side lose their thigh weight to the pelvis from `thigh_top_back`
    up, faded over 8 cm, as rig/skel.py does (L101). rig/skel.py's 3 cm under the joint left the base female's cheek
    falling 3.8 cm with a knee up; from 9 cm under (and the cheek `cheek_side` 8 cm past the joint, not 4, kept off
    the hip helper) the male's moves 1.2 cm and the female's 2 cm. In front the groin keeps it: it folds with the thigh"""
    top = S.get('thigh_top_back', -0.09)
    n = 0
    pg = o.vertex_groups.get('pelvis')
    for s_ in 'LR':
        H_ = Vector(J[THIGH + s_][0])
        tg = o.vertex_groups.get(THIGH + s_)
        for v in o.data.vertices:
            c = v.co
            bt = max(
                min(1.0, max(0.0, (c.y - H_.y + 0.01) / 0.03)),
                min(1.0, max(0.0, (abs(c.x) - abs(H_.x) - 0.06) / 0.04))
                * min(1.0, max(0.0, (c.y - H_.y + 0.06) / 0.03)),
            )
            if bt <= 0 or c.x * (1 if H_.x >= 0 else -1) < -0.01:
                continue
            tt = min(1.0, max(0.0, (c.z - H_.z - top) / 0.08))
            f = (bt * bt * (3 - 2 * bt)) * tt * tt * (3 - 2 * tt)
            w_ = {g.group: g.weight for g in v.groups}
            t_ = w_.get(tg.index, 0.0)
            if f <= 1e-3 or t_ <= 1e-3:
                continue
            tg.add([v.index], t_ * (1 - f), 'REPLACE')
            pg.add([v.index], w_.get(pg.index, 0.0) + t_ * f, 'REPLACE')
            n += 1
    return n


print(
    'seat: %d body points, %d underwear points from the thigh to the pelvis'
    % (butt_together(body), butt_together(under))
)
print('hip helpers: %d body points, %d underwear points' % (hip_helpers(body), hip_helpers(under)))
for o in shells:
    hip_helpers(o)


def weigh_joint(bd_, hn_, lo_, n, o, rr_, up_):
    lg_ = o.vertex_groups.get(lo_)
    ug_ = o.vertex_groups.get(up_)
    if not (lg_ and ug_):
        return n
    hg_ = o.vertex_groups.get(hn_) or o.vertex_groups.new(name=hn_)
    K_ = Vector(J[lo_][0])
    ax_ = (Vector(J[lo_][1]) - K_).normalized()
    au_ = (K_ - Vector(J[up_][0])).normalized()
    for v in o.data.vertices:
        d_ = v.co - K_
        sa_ = d_.dot(ax_) if d_.dot(ax_) > 0 else d_.dot(au_)
        if abs(sa_) >= bd_ or (d_ - (ax_ if sa_ > 0 else au_) * sa_).length > rr_:
            continue
        w_ = {g.group: g.weight for g in v.groups}
        a_ = w_.get(lg_.index, 0.0)
        b2_ = w_.get(ug_.index, 0.0)
        if a_ + b2_ < 0.02:
            continue
        f_ = 1.0 - abs(sa_) / bd_
        f_ = f_ * f_ * (3 - 2 * f_)
        lg_.add([v.index], a_ * (1 - f_), 'REPLACE')
        ug_.add([v.index], b2_ * (1 - f_), 'REPLACE')
        hg_.add([v.index], w_.get(hg_.index, 0.0) + (a_ + b2_) * f_, 'REPLACE')
        n += 1
    return n


def joint_helpers(o):
    n = 0
    for hn_, lo_, up_, bd_, rr_ in JH_:
        n = weigh_joint(bd_, hn_, lo_, n, o, rr_, up_)
    return n


print('joint helpers: %d body points, %d underwear points' % (joint_helpers(body), joint_helpers(under)))
for o in shells:
    joint_helpers(o)
bad = 0
for o in (body, under, eyes, *shells, *MOUTH):
    o.parent = ao
    am = o.modifiers.new('skel', 'ARMATURE')
    am.object = ao
    for v in o.data.vertices:
        t = sum(g.weight for g in v.groups)
        if t < 1e-6:
            bad += 1
            continue
        for g in v.groups:
            g.weight /= t
print('weights: %d vertices with no bone' % bad)
if bad:
    sys.exit('human: %d vertices have no bone' % bad)


def bpts():
    dg = bpy.context.evaluated_depsgraph_get()
    e = body.evaluated_get(dg)
    m = e.to_mesh()
    q = np.zeros(len(m.vertices) * 3)
    m.vertices.foreach_get('co', q)
    e.to_mesh_clear()
    return q.reshape(-1, 3)


bpy.context.view_layer.update()
B0 = bpts()
worst = hi = 0.0
for s_ in 'LR':
    H_ = J[THIGH + s_][0]
    sg = 1.0 if H_[0] >= 0 else -1.0
    m_ = (
        (B0[:, 0] * sg > 0.02)
        & (np.abs(B0[:, 0]) < abs(H_[0]) + 0.07)
        & (B0[:, 2] > H_[2] + 0.02)
        & (B0[:, 2] < H_[2] + 0.17)
        & (B0[:, 1] > H_[1] + 0.01)
    )
    mh = (
        (B0[:, 0] * sg > 0.0)
        & (np.abs(B0[:, 0]) < abs(H_[0]) + 0.10)
        & (B0[:, 2] > H_[2] - 0.16)
        & (B0[:, 2] < H_[2] + 0.17)
        & (B0[:, 1] > H_[1] + 0.02)
    )
    pb = ao.pose.bones[THIGH + s_]
    pb.rotation_mode = 'XYZ'
    for a_ in (25, -25):
        pb.rotation_euler = (math.radians(a_), 0, 0)
        bpy.context.view_layer.update()
        worst = max(worst, float((bpts()[m_, 1] - B0[m_, 1]).max()) if m_.any() else 0.0)
    pb.rotation_euler = (math.radians(-70), 0, 0)
    bpy.context.view_layer.update()
    d_ = bpts() - B0
    hi = max(hi, float((np.maximum(d_[mh, 1], 0) + np.maximum(-d_[mh, 2], 0)).max()) if mh.any() else 0.0)
    pb.rotation_euler = (0, 0, 0)
    pb.rotation_mode = 'QUATERNION'
    bpy.context.view_layer.update()
print(
    'seat: moves back at most %.1f mm with a thigh turned 25 degrees, %.1f mm with a knee up 70'
    % (1000 * worst, 1000 * hi)
)
if worst > S.get('seat_max', 0.015):
    sys.exit('human: the seat juts %.1f mm as a leg steps (most 15)' % (1000 * worst))
if hi > S.get('seat_high_max', 0.03):
    sys.exit('human: the seat juts %.1f mm with a knee up (most 30)' % (1000 * hi))
controls = {
    'sliders': [
        {
            'id': k,
            'label': keys[k].get('label', k.capitalize()),
            'min': min(keys[k].get('min', -1), saved.get(k, 0)),
            'max': max(keys[k].get('max', 1), saved.get(k, 0)),
            'start': saved.get(k, 0),
        }
        for k in keys
        if not k.startswith('face-')
    ],
    'height': {'min': 0.85, 'max': 1.15, 'start': 1},
    'faces': [{'id': k, 'label': keys[k].get('label', k[5:].capitalize())} for k in keys if k.startswith('face-')],
    'talkingFace': {
        'standard': 'Apple ARKit 52 + Meta 15 visemes',
        'shapes': [k for k in FACE if not k.startswith('viseme_')],
        'visemes': [k for k in FACE if k.startswith('viseme_')],
    }
    if FACE
    else None,
    'skinTones': TONES,
    'skinTone': S.get('skin_tone'),
    'skinMaterial': 'skin',
    'helpers': {'hip.L': ['thigh.L', 0.5], 'hip.R': ['thigh.R', 0.5], **{h[0]: [h[1], 0.5] for h in JH_}},
}
json.dump(controls, open(os.path.join(out, 'controls.json'), 'w'), indent=1)
body.data['kit'] = json.dumps(controls)
bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(os.path.join(out, 'rigged.blend')))

views = [int(x) for x in flag('--views', '0,90,180,270').split(',') if x]
if views:
    sc.render.engine = 'CYCLES'
    sc.cycles.samples = int(flag('--samples', 24))
    sc.cycles.device = 'CPU'
    sc.render.resolution_x, sc.render.resolution_y = 640, 960
    sc.render.film_transparent = False
    w = bpy.data.worlds.new('w')
    sc.world = w
    w.use_nodes = True
    w.node_tree.nodes['Background'].inputs[1].default_value = 0.6
    ld = bpy.data.lights.new('key', 'SUN')
    ld.energy = 3.5
    lo = bpy.data.objects.new('key', ld)
    sc.collection.objects.link(lo)
    lo.rotation_euler = (math.radians(50), 0, math.radians(-30))
    cd = bpy.data.cameras.new('cam')
    cd.type = 'ORTHO'
    H = float(Kv[bv, 2].max())
    cd.ortho_scale = H * 1.12
    cam = bpy.data.objects.new('cam', cd)
    sc.collection.objects.link(cam)
    sc.camera = cam
    for a in views:
        r = math.radians(a)
        cam.location = (math.sin(r) * 6, -math.cos(r) * 6, H / 2)
        cam.rotation_euler = (math.pi / 2, 0, r)
        sc.render.filepath = os.path.join(out, 'view-%03d.png' % a)
        bpy.ops.render.render(write_still=True)
print('human: wrote %s' % out)
