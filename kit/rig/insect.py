import sys
import os
import json
import math
import bpy
import bmesh
import numpy as np
from mathutils import Vector, Euler

BASE_COLOUR = 'Base Color'
GLOW_COLOUR = 'Emission Color'
GLOW_STRENGTH = 'Emission Strength'
SHADER = 'Principled BSDF'


argv = sys.argv[sys.argv.index('--') + 1 :]
S = json.load(open(argv[0]))
out = argv[1]
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene


def srgb(c):
    return [((v / 255) / 12.92 if v / 255 <= 0.04045 else ((v / 255 + 0.055) / 1.055) ** 2.4) for v in c] + [1]


MATS = {}


def mat(rgb, rough=0.45, emit=None, coat=0.25):
    key = (tuple(rgb), rough, tuple(emit or ()))
    if key in MATS:
        return MATS[key]
    m = bpy.data.materials.new('m%d' % len(MATS))
    m.use_nodes = True
    b = m.node_tree.nodes[SHADER]
    b.inputs[BASE_COLOUR].default_value = srgb(rgb)
    b.inputs['Roughness'].default_value = rough
    b.inputs['Coat Weight'].default_value = coat
    if emit:
        b.inputs[GLOW_COLOUR].default_value = srgb(emit)
        b.inputs[GLOW_STRENGTH].default_value = 0.9
    else:
        shell_tex(m, rgb)
    MATS[key] = m
    return m


def shell_tex(m, rgb):
    nt = m.node_tree
    N = nt.nodes
    Lk = nt.links
    bs = N[SHADER]
    P = N.new('ShaderNodeTexCoord').outputs['Object']

    def noise(sc_, det=6.0):
        n_ = N.new('ShaderNodeTexNoise')
        n_.inputs['Scale'].default_value = sc_
        n_.inputs['Detail'].default_value = det
        Lk.new(P, n_.inputs['Vector'])
        return n_.outputs['Fac']

    def ramp(fac, a, b):
        r_ = N.new('ShaderNodeMapRange')
        r_.inputs['From Min'].default_value = 0.35
        r_.inputs['From Max'].default_value = 0.65
        r_.inputs['To Min'].default_value = a
        r_.inputs['To Max'].default_value = b
        Lk.new(fac, r_.inputs['Value'])
        return r_.outputs['Result']

    def mul(a, b):
        x_ = N.new('ShaderNodeMath')
        x_.operation = 'MULTIPLY'
        Lk.new(a, x_.inputs[0])
        Lk.new(b, x_.inputs[1])
        return x_.outputs[0]

    k = mul(mul(ramp(noise(260.0), 0.8, 1.15), ramp(noise(70.0, 3.0), 0.72, 1.08)), ramp(noise(900.0, 1.0), 0.85, 1.1))
    mx = N.new('ShaderNodeMix')
    mx.data_type = 'RGBA'
    mx.blend_type = 'MULTIPLY'
    mx.inputs['Factor'].default_value = 1.0
    mx.inputs[6].default_value = srgb(rgb)
    cc = N.new('ShaderNodeCombineColor')
    [Lk.new(k, cc.inputs[i_]) for i_ in range(3)]
    Lk.new(cc.outputs['Color'], mx.inputs[7])
    Lk.new(mx.outputs[2], bs.inputs[BASE_COLOUR])
    m.name = 'painted_tex_' + m.name


def image(name, A):
    h, w = A.shape[:2]
    im = bpy.data.images.new(name, w, h, alpha=True)
    im.pixels.foreach_set(A[::-1].ravel().astype(np.float32))
    im.pack()
    return im


def curve(pts, n):
    P = np.array(pts, float)
    P = np.vstack([2 * P[0] - P[1], P, 2 * P[-1] - P[-2]])
    C = []
    for i in range(1, len(P) - 2):
        for t in np.linspace(0, 1, 24, endpoint=False):
            p0, p1, p2, p3 = P[i - 1 : i + 3]
            C.append(
                0.5
                * (
                    2 * p1
                    + (-p0 + p2) * t
                    + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t
                    + (-p0 + 3 * p1 - 3 * p2 + p3) * t**3
                )
            )
    C.append(P[-2])
    C = np.array(C)
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(C, axis=0), axis=1))]
    s /= s[-1]
    u = np.linspace(0, 1, n)
    return np.array([np.interp(u, s, C[:, k]) for k in range(3)]).T, u


J, PAR = {}, {}


def mir(n):
    return n[:-2] + '.R' if n.endswith('.L') else n


def flip(p):
    return [-p[0], p[1], p[2]]


for b in S['bones']:
    J[b['name']] = (b['head'], b['tail'])
    PAR[b['name']] = b.get('parent')
objs = []


def link(name, bm, m, weights):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.polygons.foreach_set('use_smooth', [True] * len(me.polygons))
    me.materials.append(m)
    o = bpy.data.objects.new(name, me)
    sc.collection.objects.link(o)
    objs.append((o, weights))
    return o


for sg in S.get('segments', []):
    for sd, sx in (('L', 1), ('R', -1)) if sg.get('mirror') else (('', 1),):
        bm = bmesh.new()
        bmesh.ops.create_uvsphere(bm, u_segments=32, v_segments=20, radius=1.0)
        R = Euler([math.radians(a) * (sx if i else 1) for i, a in enumerate(sg.get('rot', [0, 0, 0]))]).to_matrix()
        c = Vector([sx * sg['c'][0], sg['c'][1], sg['c'][2]])
        for v in bm.verts:
            p = Vector((v.co.x * sg['r'][0], v.co.y * sg['r'][1], v.co.z * sg['r'][2]))
            if sg.get('wedge'):
                p.y *= 1 + sg['wedge'] * (p.z / sg['r'][2])
            v.co = R @ p + c
        bn = sg.get('bone', 'pelvis')
        bn = bn[:-2] + '.' + sd if (sd and bn.endswith('.L')) else bn
        link(
            'part_' + sg['name'] + ('.' + sd if sd else ''),
            bm,
            mat(sg['color'], sg.get('rough', 0.4), sg.get('emit')),
            {bn: None},
        )


def weigh_rings(W, bones, ev, ks, nb, rings, u):
    for i, ring in enumerate(rings + [[ev]]):
        uu = u[min(i, len(u) - 1)] if i < len(rings) else 1.0
        b = int(np.clip(np.searchsorted(ks, uu, side='right') - 1, 0, nb - 1))
        f = (uu - ks[b]) * nb
        w = {b: 1.0}
        if f < 0.2 and b > 0:
            a = 0.5 + 0.5 * f / 0.2
            w = {b: a, b - 1: 1 - a}
        elif f > 0.8 and b < nb - 1:
            a = 0.5 + 0.5 * (1 - f) / 0.2
            w = {b: a, b + 1: 1 - a}
        for v in ring:
            for k, x in w.items():
                W[bones[k]][v.index] = x


def write_uvs(NC, bm, ev, rings, u):
    lay = bm.loops.layers.uv.new('UVMap')
    idx = {}
    for i, ring in enumerate(rings):
        for j, v in enumerate(ring):
            idx[v] = (j / NC, u[i])
    idx[ev] = (0.5, 1.0)
    for f in bm.faces:
        for l in f.loops:
            l[lay].uv = idx.get(l.vert, (0.5, 0.0))


def tube(name, pts, radii, bones, m, tip='claw', uv=False):
    C, u = curve(pts, 72)
    rr = np.interp(u, np.linspace(0, 1, len(radii)), radii)
    T = np.gradient(C, axis=0)
    T /= np.linalg.norm(T, axis=1)[:, None]
    ref = np.array([0, 0, 1.0]) if abs(T[0][2]) < 0.9 else np.array([1.0, 0, 0])
    nr = np.cross(T[0], ref)
    nr /= np.linalg.norm(nr)
    bm = bmesh.new()
    NC = 16
    rings = []
    for c_, t_, r_ in zip(C, T, rr):
        nr = nr - t_ * (nr @ t_)
        nr /= np.linalg.norm(nr)
        bi = np.cross(t_, nr)
        rings.append(
            [
                bm.verts.new(c_ + r_ * (math.cos(2 * math.pi * j / NC) * nr + math.sin(2 * math.pi * j / NC) * bi))
                for j in range(NC)
            ]
        )
    for i in range(len(rings) - 1):
        for j in range(NC):
            bm.faces.new((rings[i][j], rings[i][(j + 1) % NC], rings[i + 1][(j + 1) % NC], rings[i + 1][j]))
    ev = bm.verts.new(C[-1] + T[-1] * rr[-1] * (2.5 if tip == 'claw' else 0.5))
    for j in range(NC):
        bm.faces.new((rings[-1][j], rings[-1][(j + 1) % NC], ev))
    bm.faces.new(list(reversed(rings[0])))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    if uv:
        write_uvs(NC, bm, ev, rings, u)
    bm.verts.ensure_lookup_table()
    bm.verts.index_update()
    nb = len(bones)
    ks = np.linspace(0, 1, nb + 1)
    W = {b: np.zeros(len(bm.verts)) for b in bones}
    weigh_rings(W, bones, ev, ks, nb, rings, u)
    return link(name, bm, m, W), C


def chain(name, pts, nb, parent, sd):
    C, _ = curve(pts, 64)
    kn = [C[int(round(i * (len(C) - 1) / nb))] for i in range(nb + 1)]
    names = ['%s_%d%s' % (name, i + 1, ('.' + sd) if sd else '') for i in range(nb)]
    for i, n in enumerate(names):
        J[n] = (list(map(float, kn[i])), list(map(float, kn[i + 1])))
        PAR[n] = names[i - 1] if i else parent
    return names


for L in S.get('limbs', []):
    for sd, sx in (('L', 1), ('R', -1)) if L.get('mirror', True) else (('', 1),):
        pts = [[sx * p[0], p[1], p[2]] for p in L['pts']]
        par = L.get('parent', 'pelvis')
        par = par[:-2] + '.' + sd if (sd and par.endswith('.L')) else par
        bones = chain(L['name'], pts, int(L.get('bones', len(pts) - 1)), par, sd)
        tube(
            'limb_%s%s' % (L['name'], ('.' + sd) if sd else ''),
            pts,
            L['r'],
            bones,
            mat(L.get('color', [30, 30, 34]), L.get('rough', 0.45)),
            L.get('tip', 'claw'),
        )

A = S.get('abdomen')
if A:
    nb = int(A.get('bones', 3))
    C, _ = curve(A['pts'], 64)
    kn = [C[int(round(i * (len(C) - 1) / nb))] for i in range(nb + 1)]
    tb = ['tail%d' % (i + 1) for i in range(nb)]
    for i, n in enumerate(tb):
        J[n] = (list(map(float, kn[i])), list(map(float, kn[i + 1])))
        PAR[n] = tb[i - 1] if i else A.get('parent', 'pelvis')
    H_ = 256
    img = np.zeros((H_, 16, 4))
    base = np.array(A['color']) / 255
    band = np.array(A['band']) / 255
    nbd = int(A.get('bands', 4))
    for y in range(H_):
        u_ = y / H_
        on = 0.25 < u_ < 0.85 and math.sin((u_ - 0.25) / 0.6 * nbd * math.pi * 2) > 0.55
        img[y, :, :3] = band if on else base
        img[y, :, 3] = 1
    im = image('bands', img)
    em = image(
        'bands_glow',
        np.where(
            img[..., :3].sum(-1, keepdims=True) > base.sum() + 0.05,
            np.concatenate([img[..., :3], np.ones((H_, 16, 1))], -1),
            np.concatenate([np.zeros((H_, 16, 3)), np.ones((H_, 16, 1))], -1),
        ),
    )
    m = bpy.data.materials.new('abdomen')
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes[SHADER]
    t1 = nt.nodes.new('ShaderNodeTexImage')
    t1.image = im
    nt.links.new(t1.outputs['Color'], b.inputs[BASE_COLOUR])
    t2 = nt.nodes.new('ShaderNodeTexImage')
    t2.image = em
    nt.links.new(t2.outputs['Color'], b.inputs[GLOW_COLOUR])
    b.inputs[GLOW_STRENGTH].default_value = 0.9
    b.inputs['Roughness'].default_value = 0.4
    b.inputs['Coat Weight'].default_value = 0.25
    o, _ = tube('part_abdomen', A['pts'], A['r'], tb, m, 'claw', uv=True)
    for l in o.data.uv_layers[0].data:
        l.uv = (l.uv[0], l.uv[1])

for Wg in S.get('wings', []):
    Hh, Ww = 256, 512
    yy, xx = np.mgrid[0:Hh, 0:Ww] / np.array([Hh, Ww])[:, None, None]
    rng = np.random.default_rng(7)
    pts = np.c_[rng.random(60), rng.random(60)]
    d = np.sqrt((xx[..., None] - pts[:, 0]) ** 2 * 4 + (yy[..., None] - pts[:, 1]) ** 2)
    ds = np.sort(d, -1)
    vein = np.clip(1 - (ds[..., 1] - ds[..., 0]) / 0.012, 0, 1)
    vein = np.maximum(vein, np.clip(1 - np.abs(yy - 0.35 - 0.1 * xx) / 0.012, 0, 1))
    tint = np.array(Wg.get('tint', [190, 140, 230])) / 255
    col = tint * (1 - 0.75 * vein[..., None])
    al = Wg.get('alpha', 0.45) + 0.4 * vein
    img = np.concatenate([col, al[..., None]], -1)
    im = image('wing_' + Wg['name'], img)
    m = bpy.data.materials.new('wing_' + Wg['name'])
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes[SHADER]
    t1 = nt.nodes.new('ShaderNodeTexImage')
    t1.image = im
    nt.links.new(t1.outputs['Color'], b.inputs[BASE_COLOUR])
    nt.links.new(t1.outputs['Alpha'], b.inputs['Alpha'])
    b.inputs['Roughness'].default_value = 0.25
    b.inputs[GLOW_COLOUR].default_value = srgb(Wg.get('tint', [190, 140, 230]))
    b.inputs[GLOW_STRENGTH].default_value = 0.25
    try:
        m.surface_render_method = 'BLENDED'
    except Exception:
        m.blend_method = 'BLEND'
    m.use_backface_culling = False
    for sd, sx in (('L', 1), ('R', -1)):
        r0 = np.array([sx * Wg['root'][0], Wg['root'][1], Wg['root'][2]])
        dv = np.array([sx * Wg['dir'][0], Wg['dir'][1], Wg['dir'][2]])
        dv /= np.linalg.norm(dv)
        side = np.cross(dv, [0, 0, 1.0])
        side = side if np.linalg.norm(side) > 1e-3 else np.array([0, 1.0, 0])
        side /= np.linalg.norm(side)
        if side[1] < 0:
            side = -side
        bm = bmesh.new()
        lay = bm.loops.layers.uv.new('UVMap')
        grid = []
        for i in range(17):
            s = i / 16
            w = Wg['w'] * math.sin(math.pi * min(1, s * 1.05 + 0.04)) ** 0.6 * (1 - 0.25 * s)
            grid.append(
                [bm.verts.new(r0 + dv * s * Wg['len'] + side * (t * w - 0.25 * w)) for t in np.linspace(0, 1, 5)]
            )
        for i in range(16):
            for j in range(4):
                f = bm.faces.new((grid[i][j], grid[i + 1][j], grid[i + 1][j + 1], grid[i][j + 1]))
                for l, (a, c) in zip(f.loops, ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1))):
                    l[lay].uv = (a / 16, c / 4)
        bn = chain(
            Wg['name'],
            [list(r0), list(r0 + dv * Wg['len'] * 0.5), list(r0 + dv * Wg['len'])],
            1,
            Wg.get('parent', 'pelvis'),
            sd,
        )
        link('wing_%s.%s' % (Wg['name'], sd), bm, m, {bn[0]: None})

arm = bpy.data.armatures.new('skel')
ao = bpy.data.objects.new('skel', arm)
sc.collection.objects.link(ao)
bpy.context.view_layer.objects.active = ao
bpy.ops.object.mode_set(mode='EDIT')
for n, (h, t) in J.items():
    e = arm.edit_bones.new(n)
    e.head = h
    e.tail = t
for n, p in PAR.items():
    if p:
        arm.edit_bones[n].parent = arm.edit_bones[p]
bpy.ops.object.mode_set(mode='OBJECT')
for o, W in objs:
    for bn, w in W.items():
        g = o.vertex_groups.new(name=bn)
        if w is None:
            g.add(list(range(len(o.data.vertices))), 1.0, 'REPLACE')
        else:
            for i, x in enumerate(w):
                if x > 0:
                    g.add([i], float(x), 'REPLACE')
    o.parent = ao
    md = o.modifiers.new('skel', 'ARMATURE')
    md.object = ao
for o, _ in objs:
    if o.name == 'part_thorax':
        o.name = 'body'
        o.data.name = 'body'
lo = min((o.matrix_world @ v.co).z for o, _ in objs for v in o.data.vertices)
print('insect: %d parts, %d bones, lowest point %.4f m' % (len(objs), len(J), lo))
bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(out))
