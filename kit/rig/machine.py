import sys
import os
import json
import math
import shutil
import subprocess
import bpy
import bmesh
import numpy as np
from mathutils import Vector, Matrix, Euler
from PIL import Image

COLOUR_FILE = 'color.jpg'


argv = sys.argv[sys.argv.index('--') + 1 :]
spec_f, out = argv[0], argv[1]


def flag(n, d=None):
    return argv[argv.index(n) + 1] if n in argv else d


DET = float(flag('--detail', 1))


def SG(n, lo=6):
    return n if DET >= 1 else min(n, max(lo, int(round(n * DET))))


BVS = 2 if DET >= 1 else 1
TEX = int(flag('--tex', 1024))
S = json.load(open(spec_f))
KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(os.path.dirname(os.path.abspath(out)), '_machine_tex')
os.makedirs(WORK, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene

ad = bpy.data.armatures.new('rig')
arm = bpy.data.objects.new('rig', ad)
sc.collection.objects.link(arm)
bpy.context.view_layer.objects.active = arm
bpy.ops.object.mode_set(mode='EDIT')
for b in S['bones']:
    eb = ad.edit_bones.new(b['name'])
    eb.head = b['head']
    eb.tail = b['tail']
    if b.get('parent'):
        eb.parent = ad.edit_bones[b['parent']]
bpy.ops.object.mode_set(mode='OBJECT')
BONES = {b['name'] for b in S['bones']}



def lib_dir(lib):
    d = os.path.join(KIT, 'library', 'maps', lib, '1k')
    if not os.path.exists(os.path.join(d, COLOUR_FILE)):
        subprocess.run(
            [
                sys.executable if 'python' in os.path.basename(sys.executable) else 'python3',
                os.path.join(KIT, 'tools', 'library.py'),
                'fetch',
                lib,
            ],
            check=False,
        )
        if not os.path.exists(os.path.join(d, COLOUR_FILE)):
            subprocess.run(
                [shutil.which('python3') or 'python3', os.path.join(KIT, 'tools', 'library.py'), 'fetch', lib],
                check=True,
            )
    return d


def load_img(path, name, colour=True):
    im = bpy.data.images.load(path)
    im.name = name
    if not colour:
        im.colorspace_settings.name = 'Non-Color'
    return im


MATS = {}
SEATS = {}


def make_mat(name, m):
    mt = bpy.data.materials.new(name)
    mt.use_nodes = True
    nt = mt.node_tree
    N = nt.nodes
    L = nt.links
    bs = N['Principled BSDF']
    bs.inputs['Roughness'].default_value = m.get('rough', 0.7)
    bs.inputs['Metallic'].default_value = m.get('metal', 0.0)
    if m.get('image'):
        tx = N.new('ShaderNodeTexImage')
        tx.image = load_img(m['image'], name + '_col')
        L.new(tx.outputs['Color'], bs.inputs['Base Color'])
        if m.get(
            'alpha'
        ):
            cut = N.new('ShaderNodeMath')
            cut.operation = 'GREATER_THAN'
            cut.inputs[1].default_value = 0.5
            L.new(tx.outputs['Alpha'], cut.inputs[0])
            L.new(cut.outputs['Value'], bs.inputs['Alpha'])
            try:
                mt.blend_method = 'CLIP'
            except AttributeError:
                print('machine: this Blender has no blend_method, the panel keeps its own')
        mt.use_backface_culling = False
        glow(mt, m)
        return mt
    d = lib_dir(m['lib'])
    sz = int(m.get('size', TEX))
    c = np.asarray(Image.open(os.path.join(d, COLOUR_FILE)).convert('RGB').resize((sz, sz), Image.LANCZOS)).astype(
        np.float32
    )
    mean = c.reshape(-1, 3).mean(0)
    k = float(m.get('contrast', 1.0))
    c = mean + (c - mean) * k
    tint = np.array(m.get('tint', mean), np.float32)
    c = np.clip(c * (tint / np.maximum(c.reshape(-1, 3).mean(0), 1)), 0, 255)
    if m.get('grain') == 'u':
        c = np.ascontiguousarray(np.transpose(c, (1, 0, 2)))
    cp = os.path.join(WORK, name + '-col.jpg')
    Image.fromarray(c.astype(np.uint8)).save(cp, quality=86)
    tx = N.new('ShaderNodeTexImage')
    tx.image = load_img(cp, name + '_col')
    L.new(tx.outputs['Color'], bs.inputs['Base Color'])
    nsz = max(256, sz // 2)

    def gray(fn, dflt):
        p = os.path.join(d, fn)
        if not os.path.exists(p):
            return np.full((nsz, nsz), dflt, np.float32)
        a = np.asarray(Image.open(p).convert('L').resize((nsz, nsz), Image.LANCZOS)).astype(np.float32) / 255
        return np.ascontiguousarray(a.T) if m.get('grain') == 'u' else a

    ro = np.clip(gray('rough.jpg', 0.7) * (m.get('rough', 0.7) / max(1e-3, gray('rough.jpg', 0.7).mean())), 0.05, 1)
    mg = gray('metal.jpg', 1.0)
    me = np.clip(mg / max(1e-3, mg.mean()) * m.get('metal', 0.0), 0, 1)
    orm = np.dstack([np.ones_like(ro), ro, me])
    mp = os.path.join(WORK, name + '-mr.jpg')
    Image.fromarray((orm * 255).astype(np.uint8)).save(mp, quality=88)
    t2 = N.new('ShaderNodeTexImage')
    t2.image = load_img(mp, name + '_mr', False)
    sp = N.new('ShaderNodeSeparateColor')
    L.new(t2.outputs['Color'], sp.inputs['Color'])
    L.new(sp.outputs['Green'], bs.inputs['Roughness'])
    L.new(sp.outputs['Blue'], bs.inputs['Metallic'])
    np_ = os.path.join(d, 'normal.jpg')
    if os.path.exists(np_):
        a = Image.open(np_).convert('RGB').resize((nsz, nsz), Image.LANCZOS)
        if m.get('grain') == 'u':
            a = a.transpose(Image.Transpose.TRANSPOSE)
        npth = os.path.join(WORK, name + '-n.jpg')
        a.save(npth, quality=88)
        t3 = N.new('ShaderNodeTexImage')
        t3.image = load_img(npth, name + '_n', False)
        nm = N.new('ShaderNodeNormalMap')
        nm.inputs['Strength'].default_value = m.get('bump', 1.0)
        L.new(t3.outputs['Color'], nm.inputs['Color'])
        L.new(nm.outputs['Normal'], bs.inputs['Normal'])
    glow(mt, m)
    return mt


def glow(
    mt, m
):
    if not (m.get('emit') or m.get('emit_image')):
        return
    nt = mt.node_tree
    N = nt.nodes
    L = nt.links
    bs = N['Principled BSDF']
    st = float(m.get('emit_strength', 2.0))
    if m.get('emit_image'):
        tx = N.new('ShaderNodeTexImage')
        tx.image = load_img(m['emit_image'], mt.name + '_emit')
        L.new(tx.outputs['Color'], bs.inputs['Emission Color'])
    else:
        lin = lambda c: (c / 255) / 12.92 if c / 255 <= 0.04045 else ((c / 255 + 0.055) / 1.055) ** 2.4
        bs.inputs['Emission Color'].default_value = (*[lin(c) for c in m['emit']], 1.0)
    bs.inputs['Emission Strength'].default_value = st


for name, m in S['mats'].items():
    MATS[name] = make_mat(name, m)


def bm_new():
    return bmesh.new()


def b_box(P):
    bm = bm_new()
    bmesh.ops.create_cube(bm, size=1.0)
    sx, sy, sz = P['size']
    bmesh.ops.scale(bm, vec=(sx, sy, sz), verts=bm.verts)
    bv = P.get('bevel', min(sx, sy, sz) * 0.08)
    if bv > 0:
        bmesh.ops.bevel(bm, geom=list(bm.edges), offset=bv, segments=BVS, affect='EDGES', profile=0.5)
    return bm


def b_cyl(P):
    bm = bm_new()
    r = P['r']
    r2 = P.get('r2', r)
    bmesh.ops.create_cone(
        bm, cap_ends=True, cap_tris=False, segments=SG(P.get('seg', 32)), radius1=r, radius2=r2, depth=P['len']
    )
    if P.get('bevel'):
        bmesh.ops.bevel(
            bm,
            geom=[
                e
                for e in bm.edges
                if len(e.link_faces) == 2
                and abs(e.link_faces[0].normal.z) > 0.9
                or len(e.link_faces) == 2
                and abs(e.link_faces[1].normal.z) > 0.9
            ],
            offset=P['bevel'],
            segments=BVS,
            affect='EDGES',
            profile=0.5,
        )
    return bm


def rings(bm, profile, seg, close=True):
    loops = []
    for r, z in profile:
        if r < 1e-6:
            loops.append([bm.verts.new((0, 0, z))])
            continue
        loops.append(
            [
                bm.verts.new((r * math.cos(2 * math.pi * k / seg), r * math.sin(2 * math.pi * k / seg), z))
                for k in range(seg)
            ]
        )
    for a, b in zip(loops, loops[1:]):
        if len(a) == 1 and len(b) == 1:
            continue
        for k in range(seg):
            k2 = (k + 1) % seg
            if len(a) == 1:
                bm.faces.new((a[0], b[k], b[k2]))
            elif len(b) == 1:
                bm.faces.new((a[k], b[0], a[k2]))
            else:
                bm.faces.new((a[k], a[k2], b[k2], b[k]))
    return loops


def b_lathe(P):
    bm = bm_new()
    seg = SG(P.get('seg', 40))
    lp = rings(bm, P['profile'], seg)
    if P.get('cap', True):
        for lo in (lp[0], lp[-1]):
            if len(lo) > 2:
                bm.faces.new(lo)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


def b_torus(P):
    bm = bm_new()
    R, t = P['R'], P['t']
    n1, n2 = SG(P.get('seg', 48)), SG(P.get('seg2', 12), 4)
    V = []
    for i in range(n1):
        a = 2 * math.pi * i / n1
        V.append(
            [
                bm.verts.new(
                    (
                        (R + t * math.cos(2 * math.pi * j / n2)) * math.cos(a),
                        (R + t * math.cos(2 * math.pi * j / n2)) * math.sin(a),
                        t * math.sin(2 * math.pi * j / n2),
                    )
                )
                for j in range(n2)
            ]
        )
    for i in range(n1):
        for j in range(n2):
            bm.faces.new((V[i][j], V[(i + 1) % n1][j], V[(i + 1) % n1][(j + 1) % n2], V[i][(j + 1) % n2]))
    return bm


def prism_ring(outer, inner, t):
    bm = bm_new()
    n = len(outer)
    O0 = [bm.verts.new((x, y, -t / 2)) for x, y in outer]
    O1 = [bm.verts.new((x, y, t / 2)) for x, y in outer]
    I0 = [bm.verts.new((x, y, -t / 2)) for x, y in inner]
    I1 = [bm.verts.new((x, y, t / 2)) for x, y in inner]
    for k in range(n):
        k2 = (k + 1) % n
        bm.faces.new((O1[k], O1[k2], I1[k2], I1[k]))
        bm.faces.new((O0[k], I0[k], I0[k2], O0[k2]))
        bm.faces.new((O0[k], O0[k2], O1[k2], O1[k]))
        bm.faces.new((I0[k], I1[k], I1[k2], I0[k2]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


def b_arc(P):
    seg = SG(P.get('seg', 24))
    R, w, t = P['R'], P['w'], P['t']
    A = [math.radians(P['a0'] + (P['a1'] - P['a0']) * k / seg) for k in range(seg + 1)]
    bm = bm_new()
    L = lambda r, z: [bm.verts.new((r * math.cos(a), r * math.sin(a), z)) for a in A]
    O0, O1, I0, I1 = L(R, -t / 2), L(R, t / 2), L(R - w, -t / 2), L(R - w, t / 2)
    for k in range(seg):
        k2 = k + 1
        bm.faces.new((O1[k], O1[k2], I1[k2], I1[k]))
        bm.faces.new((O0[k], I0[k], I0[k2], O0[k2]))
        bm.faces.new((O0[k], O0[k2], O1[k2], O1[k]))
        bm.faces.new((I0[k], I1[k], I1[k2], I0[k2]))
    for k in (0, seg):
        bm.faces.new((O0[k], O1[k], I1[k], I0[k]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


def b_ring(P):
    seg = SG(P.get('seg', 64))
    R, w = P['R'], P['w']
    o = [(R * math.cos(2 * math.pi * k / seg), R * math.sin(2 * math.pi * k / seg)) for k in range(seg)]
    i = [((R - w) * math.cos(2 * math.pi * k / seg), (R - w) * math.sin(2 * math.pi * k / seg)) for k in range(seg)]
    bm = prism_ring(o, i, P['t'])
    if P.get('bevel'):
        bmesh.ops.bevel(
            bm,
            geom=[e for e in bm.edges if all(abs(f.normal.z) < 0.5 for f in e.link_faces) is False],
            offset=P['bevel'],
            segments=1,
            affect='EDGES',
        )
    return bm


def b_gear(P):
    R, N, t = P['R'], int(P['teeth']), P['t']
    d = P.get('depth', 2 * math.pi * R / N * 0.42)
    ro, rr = R + d / 2, R - d / 2
    o = []
    for k in range(N):
        a0 = 2 * math.pi * k / N
        step = 2 * math.pi / N
        for fa, rad in ((-0.5, rr), (-0.28, ro), (0.28, ro), (0.5, rr)):
            o.append((rad * math.cos(a0 + fa * step * 1.0), rad * math.sin(a0 + fa * step * 1.0)))
    pts = []
    for p in o:
        if not pts or (abs(p[0] - pts[-1][0]) + abs(p[1] - pts[-1][1])) > 1e-6:
            pts.append(p)
    if (abs(pts[0][0] - pts[-1][0]) + abs(pts[0][1] - pts[-1][1])) < 1e-6:
        pts.pop()
    ri = rr - 1.4 * d
    inner = [(ri * math.cos(math.atan2(y, x)), ri * math.sin(math.atan2(y, x))) for x, y in pts]
    bm = prism_ring(pts, inner, t)
    web = P.get('web', 0.55)
    seg = SG(48)
    if web > 0:
        bm2 = bm_new()
        bmesh.ops.create_cone(bm2, cap_ends=True, segments=seg, radius1=ri + 0.002, radius2=ri + 0.002, depth=t * web)
        me = bpy.data.meshes.new('tmp')
        bm2.to_mesh(me)
        bm2.free()
        bm.from_mesh(me)
        bpy.data.meshes.remove(me)
    hr = P.get('hub', R * 0.22)
    if hr > 0:
        hub = bm_new()
        bmesh.ops.create_cone(hub, cap_ends=True, segments=SG(24), radius1=hr, radius2=hr, depth=t * 1.4)
        me = bpy.data.meshes.new('tmp')
        hub.to_mesh(me)
        hub.free()
        bm.from_mesh(me)
        bpy.data.meshes.remove(me)
    return bm


def catmull(pts, n_per=10, closed=False):
    P_ = [Vector(p) for p in pts]
    if closed:
        P_ = P_ + P_[:3]
    else:
        P_ = [P_[0] * 2 - P_[1]] + P_ + [P_[-1] * 2 - P_[-2]]
    out = []
    for i in range(1, len(P_) - 2):
        p0, p1, p2, p3 = P_[i - 1], P_[i], P_[i + 1], P_[i + 2]
        for k in range(n_per):
            t = k / n_per
            t2, t3 = t * t, t * t * t
            out.append(
                0.5
                * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2 + (-p0 + 3 * p1 - 3 * p2 + p3) * t3)
            )
    if not closed:
        out.append(Vector(pts[-1]))
    return out


def b_tube(P):
    C = catmull(P['pts'], P.get('per', 10), P.get('closed', False))
    n = len(C)
    seg = SG(P.get('seg', 14))
    r = P['r']
    R_ = r if isinstance(r, list) else [r] * len(P['pts'])
    rr = [float(x) for x in np.interp(np.linspace(0, 1, n), np.linspace(0, 1, len(R_)), R_)]
    bm = bm_new()
    loops = []
    up = Vector((0, 0, 1))
    prev_n = None
    for i, p in enumerate(C):
        tg = (C[min(i + 1, n - 1)] - C[max(i - 1, 0)]).normalized()
        nn = (prev_n - tg * prev_n.dot(tg)).normalized() if prev_n is not None else (up - tg * up.dot(tg))
        if nn.length < 1e-4:
            nn = Vector((1, 0, 0)) - tg * tg.x
        nn.normalize()
        prev_n = nn
        bb = tg.cross(nn)
        loops.append(
            [
                bm.verts.new(p + rr[i] * (math.cos(2 * math.pi * k / seg) * nn + math.sin(2 * math.pi * k / seg) * bb))
                for k in range(seg)
            ]
        )
    m_ = len(loops) if P.get('closed') else len(loops) - 1
    for i in range(m_):
        a, b = loops[i], loops[(i + 1) % len(loops)]
        for k in range(seg):
            bm.faces.new((a[k], a[(k + 1) % seg], b[(k + 1) % seg], b[k]))
    if not P.get('closed'):
        bm.faces.new(list(reversed(loops[0])))
        bm.faces.new(loops[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


def close_flag(V, bm, nu, nv):
    for i in range(nu):
        for j in range(nv):
            q = (V[0, i, j], V[0, i + 1, j], V[0, i + 1, j + 1], V[0, i, j + 1])
            bm.faces.new(q)
            bm.faces.new((V[1, i, j], V[1, i, j + 1], V[1, i + 1, j + 1], V[1, i + 1, j]))
    for i in range(nu):
        for j in (0, nv):
            bm.faces.new(
                (V[0, i, j], V[1, i, j], V[1, i + 1, j], V[0, i + 1, j])
                if j == 0
                else (V[0, i, j], V[0, i + 1, j], V[1, i + 1, j], V[1, i, j])
            )
    for j in range(nv):
        for i in (0, nu):
            bm.faces.new(
                (V[0, i, j], V[0, i, j + 1], V[1, i, j + 1], V[1, i, j])
                if i == 0
                else (V[0, i, j], V[1, i, j], V[1, i, j + 1], V[0, i, j + 1])
            )


def flag_uvs(P, f, h, uv, w):
    for lo in f.loops:
        co = lo.vert.co
        u = co.x / w + 0.5
        v = 1 + co.z / h
        lo[uv].uv = (1 - u if P.get('mirror_back') and lo.vert.co.y > 0 else u, v)


def b_flag(P):
    bm = bm_new()
    w, h, nu, nv = P['w'], P['h'], 12, 10
    sag = P.get('sag', 0.0)
    t = P.get('t', 0.004)
    V = {}
    for side in (0, 1):
        for i in range(nu + 1):
            for j in range(nv + 1):
                u, v = i / nu, j / nv
                x = (u - 0.5) * w
                z = -v * h
                y = sag * math.sin(math.pi * u) * (0.4 + 0.6 * v) + (t / 2 if side else -t / 2)
                V[side, i, j] = bm.verts.new((x, y, z))
    close_flag(V, bm, nu, nv)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    uv = bm.loops.layers.uv.new('UVMap')
    for f in bm.faces:
        flag_uvs(P, f, h, uv, w)
    return bm


def b_tri(P):
    w, h, t = P['w'], P['h'], P.get('t', 0.004)
    bm = bm_new()
    pts = [(-w / 2, 0), (w / 2, 0), (0, -h)]
    A = [bm.verts.new((x, -t / 2, z)) for x, z in pts]
    B = [bm.verts.new((x, t / 2, z)) for x, z in pts]
    bm.faces.new(A)
    bm.faces.new(list(reversed(B)))
    for k in range(3):
        k2 = (k + 1) % 3
        bm.faces.new((A[k], B[k], B[k2], A[k2]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


def b_ball(P):
    r_ = P['r'] if isinstance(P['r'], list) else [P['r']] * 3
    return ell_bm((0, 0, 0), r_, None, SG(P.get('seg', 32)))


def ell_bm(c, r, rot, seg=32):
    bm = bm_new()
    bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=seg // 2, radius=1.0)
    M = (
        Matrix.Translation(c)
        @ Euler([math.radians(a) for a in (rot or (0, 0, 0))]).to_matrix().to_4x4()
        @ Matrix.Diagonal((r[0], r[1], r[2], 1))
    )
    bmesh.ops.transform(bm, matrix=M, verts=bm.verts)
    return bm


def obj_from_bm(bm, name):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    o = bpy.data.objects.new(name, me)
    sc.collection.objects.link(o)
    return o


def b_blob(P, name):
    mb = bpy.data.metaballs.new(name)
    mb.resolution = P.get('res', 0.004)
    mb.render_resolution = mb.resolution
    mb.threshold = 0.6
    o_ = bpy.data.objects.new(name + '_mb', mb)
    sc.collection.objects.link(o_)
    for b_ in P['balls']:
        r_ = b_['r'] if isinstance(b_['r'], list) else [b_['r']] * 3
        m_ = max(r_)
        e = mb.elements.new()
        e.type = 'ELLIPSOID'
        e.co = b_['c']
        st_ = b_.get('stiff', P.get('stiff', 5.0))
        e.radius = m_ / math.sqrt(1 - (0.6 / st_) ** (1 / 3))
        e.stiffness = st_
        e.size_x, e.size_y, e.size_z = r_[0] / m_, r_[1] / m_, r_[2] / m_
        if b_.get('rot'):
            e.rotation = Euler([math.radians(a_) for a_ in b_['rot']]).to_quaternion()
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(o_.evaluated_get(dg))
    bpy.data.objects.remove(o_)
    o = bpy.data.objects.new(name, me)
    sc.collection.objects.link(o)
    bpy.context.view_layer.objects.active = o
    o.data.remesh_voxel_size = P.get('voxel', 0.005)
    bpy.ops.object.voxel_remesh()
    sm = o.modifiers.new('sm', 'CORRECTIVE_SMOOTH')
    sm.iterations = P.get('smooth', 6)
    sm.use_only_smooth = True
    sm.smooth_type = 'LENGTH_WEIGHTED'
    bpy.ops.object.modifier_apply(modifier='sm')
    return cut_solid(o, P, name)


def cut_solid(o, P, name):
    from mathutils.bvhtree import BVHTree

    for k, cu in enumerate(P.get('cut', [])):
        c_ = Vector(cu['c'])
        if cu.get(
            'ray'
        ):
            dg_ = bpy.context.evaluated_depsgraph_get()
            bvh = BVHTree.FromObject(o, dg_)
            d_ = Vector(cu['ray']).normalized()
            hit = bvh.ray_cast(c_, d_)
            if hit[0] is None:
                raise SystemExit('machine: cut %d of %s misses its surface' % (k, name))
            c_ = hit[0] + d_ * cu.get('inset', 0.0)
            if cu.get('id'):
                SEATS[cu['id']] = (list(c_), list(hit[1]))
        cut = obj_from_bm(
            ell_bm(c_, cu['r'] if isinstance(cu['r'], list) else [cu['r']] * 3, cu.get('rot'), 24), name + '_cut%d' % k
        )
        bo = o.modifiers.new('cut', 'BOOLEAN')
        bo.operation = 'DIFFERENCE'
        bo.object = cut
        bo.solver = 'EXACT'
        bpy.context.view_layer.objects.active = o
        bpy.ops.object.modifier_apply(modifier='cut')
        bpy.data.objects.remove(cut)
    if P.get('cut'):
        sm = o.modifiers.new('sm2', 'CORRECTIVE_SMOOTH')
        sm.iterations = 3
        sm.use_only_smooth = True
        bpy.context.view_layer.objects.active = o
        bpy.ops.object.modifier_apply(modifier='sm2')
    bm = bm_new()
    bm.from_mesh(o.data)
    bpy.data.objects.remove(o)
    return bm


def b_hull(P, name):
    bm = bm_new()
    vs = [bm.verts.new(p_) for p_ in P['pts']]
    r_ = bmesh.ops.convex_hull(bm, input=vs, use_existing_faces=False)
    bmesh.ops.delete(
        bm,
        geom=list({g for g in r_['geom_interior'] + r_['geom_unused'] if isinstance(g, bmesh.types.BMVert)}),
        context='VERTS',
    )
    bmesh.ops.dissolve_limit(bm, angle_limit=math.radians(1.0), verts=bm.verts, edges=bm.edges)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    if P.get('bevel'):
        bmesh.ops.bevel(
            bm, geom=list(bm.edges), offset=P['bevel'], segments=BVS, affect='EDGES', profile=0.5, clamp_overlap=True
        )
    bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 4])
    if not P.get('cut'):
        return bm
    if P.get('c') or P.get('rot'):
        M = (
            Matrix.Translation(P.get('c', (0, 0, 0)))
            @ Euler([math.radians(a) for a in P.get('rot', (0, 0, 0))], P.get('order', 'XYZ')).to_matrix().to_4x4()
        )
        bmesh.ops.transform(bm, matrix=M, verts=bm.verts)
        P['placed'] = True
    return cut_solid(obj_from_bm(bm, name), P, name)


BUILD = {
    'ball': b_ball,
    'box': b_box,
    'cyl': b_cyl,
    'lathe': b_lathe,
    'torus': b_torus,
    'ring': b_ring,
    'arc': b_arc,
    'gear': b_gear,
    'tube': b_tube,
    'flag': b_flag,
    'tri': b_tri,
}


def box_uv(bm, tile, grain_axis):
    uv = bm.loops.layers.uv.verify()
    bm.normal_update()
    for f in bm.faces:
        n = f.normal
        ax = max(range(3), key=lambda i: abs(n[i]))
        others = [i for i in range(3) if i != ax]
        if grain_axis in others:
            vi = grain_axis
            ui = [i for i in others if i != grain_axis][0]
        else:
            ui, vi = others
        for lo in f.loops:
            lo[uv].uv = (lo.vert.co[ui] / tile, lo.vert.co[vi] / tile)


parts_by = {}
for i, P in enumerate(S['parts']):
    ty = P['type']
    nm = P.get('name', '%s%d' % (ty, i))
    if P['bone'] not in BONES:
        raise SystemExit('machine: part %s rides no bone %s' % (nm, P['bone']))
    if P['mat'] not in MATS:
        raise SystemExit('machine: part %s has no material %s (L290: every part wears a real surface)' % (nm, P['mat']))
    bm = b_blob(P, nm) if ty == 'blob' else b_hull(P, nm) if ty == 'hull' else BUILD[ty](P)
    if ty not in ('flag',):
        m = S['mats'][P['mat']]
        tile = m.get('tile', 0.5)
        if 'grain_axis' in P:
            ga = P['grain_axis']
        elif ty == 'box':
            ga = max(range(3), key=lambda k: P['size'][k])
        elif ty in ('cyl', 'lathe'):
            ga = 2
        else:
            ga = 2
        box_uv(bm, tile, ga)
    if P.get('seat'):
        sc_, sn_ = SEATS[P['seat']]
        P['c'] = [sc_[i] + P.get('seat_off', [0, 0, 0])[i] for i in range(3)]
    M = (
        Matrix.Translation(P.get('c', (0, 0, 0)))
        @ Euler([math.radians(a) for a in P.get('rot', (0, 0, 0))], P.get('order', 'XYZ')).to_matrix().to_4x4()
    )
    if P.get('scale'):
        M = M @ Matrix.Diagonal((*P['scale'], 1))
    if ty not in ('tube', 'blob') and not P.get('placed'):
        bmesh.ops.transform(bm, matrix=M, verts=bm.verts)
    o = obj_from_bm(bm, nm)
    o.data.materials.append(MATS[P['mat']])
    for p_ in o.data.polygons:
        p_.use_smooth = ty in ('ball', 'cyl', 'lathe', 'torus', 'tube', 'blob', 'ring', 'arc') and not P.get('flat')
    if ty in ('cyl', 'ring', 'arc', 'gear', 'lathe'):
        o.data.polygons.foreach_set(
            'use_smooth',
            [
                abs(p_.normal.dot(Vector(M.to_3x3() @ Vector((0, 0, 1))).normalized())) < 0.7 and ty != 'gear'
                for p_ in o.data.polygons
            ],
        )
    vg = o.vertex_groups.new(name=P['bone'])
    vg.add(list(range(len(o.data.vertices))), 1.0, 'REPLACE')
    parts_by.setdefault((P['mat'], P['bone'] if S.get('split_bones') else ''), []).append(o)

final = []
for (mn, _), objs in parts_by.items():
    bpy.ops.object.select_all(action='DESELECT')
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    if len(objs) > 1:
        bpy.ops.object.join()
    o = objs[0]
    o.name = 'part_' + mn
    o.data.name = 'part_' + mn
    md = o.modifiers.new('rig', 'ARMATURE')
    md.object = arm
    o.parent = arm
    final.append(o)
bad = 0
for o in final:
    for v in o.data.vertices:
        ws = [g.weight for g in v.groups if g.weight > 1e-4]
        if len(ws) != 1 or abs(ws[0] - 1) > 1e-4:
            bad += 1
if bad:
    raise SystemExit('machine: %d points do not ride one bone at full weight (L290)' % bad)
nv = sum(len(o.data.vertices) for o in final)
print(
    'machine: %d parts, %d meshes, %d points, %d bones, all rigid' % (len(S['parts']), len(final), nv, len(S['bones']))
)

bpy.ops.object.select_all(action='DESELECT')
bpy.ops.export_scene.gltf(
    filepath=os.path.abspath(out),
    export_format='GLB',
    export_image_format='JPEG',
    export_jpeg_quality=86,
    export_skins=True,
    export_animations=False,
    export_yup=True,
    export_apply=False,
    export_materials='EXPORT',
    export_def_bones=False,
)
print('wrote', out, os.path.getsize(out))
if '--b64' in argv:
    import base64
    import gzip

    raw = open(out, 'rb').read()
    if '--gz' in argv:
        raw = gzip.compress(raw, 9)
        open(out + '.gz.b64.txt', 'w').write(base64.b64encode(raw).decode())
        print('wrote', out + '.gz.b64.txt')
    else:
        open(out + '.b64.txt', 'w').write(base64.b64encode(raw).decode())
