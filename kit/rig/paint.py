import sys
import os
import json
import math
import bpy
from mathutils import Vector
import numpy as _np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from formula import formula

argv = sys.argv[sys.argv.index('--') + 1 :] if '--' in sys.argv else []
src, out = os.path.abspath(argv[0]), argv[1]
src_dir = src


def flag(n, d=None):
    return argv[argv.index(n) + 1] if n in argv else d


P = json.load(open(os.path.join(src, 'proj.json')))
H = P['H']
os.makedirs(out, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)

PD = os.path.join(src, 'parts')
use_parts = os.path.exists(os.path.join(PD, 'body.obj')) and '--no-parts' not in argv


def load(path, name):
    bpy.ops.object.select_all(action='DESELECT')
    bpy.ops.wm.obj_import(filepath=path)
    o_ = bpy.context.selected_objects[0]
    o_.name = name
    bpy.context.view_layer.objects.active = o_
    bpy.ops.object.transform_apply(
        location=True, rotation=True, scale=True
    )
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.mesh.normals_make_consistent(inside=False)
    bpy.ops.object.mode_set(mode='OBJECT')
    import bmesh as _bm

    _b = _bm.new()
    _b.from_mesh(o_.data)
    if _b.calc_volume(signed=True) < 0:
        o_.data.flip_normals()
        print('paint: %s was inside out after the normals recalculation: turned back (L1175)' % name)
    _b.free()
    m = o_.modifiers.new('cs', 'CORRECTIVE_SMOOTH')
    m.iterations = int(flag('--smooth', 8))
    m.smooth_type = 'LENGTH_WEIGHTED'
    m.use_only_smooth = True
    bpy.ops.object.modifier_apply(modifier='cs')
    bpy.ops.object.shade_smooth()
    me_ = o_.data
    ra = me_.attributes.new('rest', 'FLOAT_VECTOR', 'POINT')
    rn = me_.attributes.new('restn', 'FLOAT_VECTOR', 'POINT')
    co = _np.zeros(len(me_.vertices) * 3)
    me_.vertices.foreach_get('co', co)
    ra.data.foreach_set('vector', co)
    nn = _np.zeros(len(me_.vertices) * 3)
    me_.vertices.foreach_get('normal', nn)
    rn.data.foreach_set('vector', nn)
    return o_


o = load(os.path.join(PD, 'body.obj') if use_parts else os.path.join(src, 'carve.obj'), 'body')
mat = bpy.data.materials.new('painted')
mat.use_nodes = True
nt = mat.node_tree
N = nt.nodes
L = nt.links
for n in list(N):
    N.remove(n)
outn = N.new('ShaderNodeOutputMaterial')
bsdf = N.new('ShaderNodeBsdfPrincipled')
tc = N.new('ShaderNodeAttribute')
tc.attribute_name = 'rest' if '--no-occlude' in argv else 'paint_at'
sx = N.new('ShaderNodeSeparateXYZ')
L.new(tc.outputs['Vector'], sx.inputs[0])
geo = N.new('ShaderNodeAttribute')
geo.attribute_name = 'restn' if '--no-occlude' in argv else 'paint_n'


def math_(op, a, b=None):
    n = N.new('ShaderNodeMath')
    n.operation = op
    for i, v in enumerate((a, b)):
        if v is None:
            continue
        if isinstance(v, (int, float)):
            n.inputs[i].default_value = v
        else:
            L.new(v, n.inputs[i])
    return n.outputs[0]


def proj(name, k, c, w, t, mirror=False, path=None):
    """image `name` painted from angle t (degrees round the character): its column from the point along the camera's
    right, its row from z; and its weight, how squarely the surface faces that camera"""
    pth_ = path or os.path.join(src, name + '.png')
    from PIL import Image as _ImP

    _ip = _ImP.open(pth_)
    if 'A' in _ip.getbands():
        import numpy as _npP
        from scipy import ndimage as _ndP

        _a = _npP.asarray(_ip.convert('RGBA'))
        _op = _a[..., 3] >= 128
        _ins = _ndP.binary_erosion(_op, iterations=5)
        _op = _ins if _ins.any() else _op
        _ii = _ndP.distance_transform_edt(~_op, return_distances=False, return_indices=True)
        pth_ = os.path.join(os.path.abspath(out), os.path.splitext(os.path.basename(pth_))[0] + '-rgb.png')
        _ImP.fromarray(_npP.ascontiguousarray(_a[..., :3][_ii[0], _ii[1]])).save(pth_)
    im = bpy.data.images.load(pth_)
    tex = N.new('ShaderNodeTexImage')
    tex.image = im
    tex.extension = 'EXTEND'
    tex.interpolation = 'Cubic'
    a = math.radians(t)
    right = (math.cos(a), math.sin(a), 0.0)
    look = (math.sin(a), -math.cos(a), 0.0)
    dr = N.new('ShaderNodeVectorMath')
    dr.operation = 'DOT_PRODUCT'
    L.new(tc.outputs['Vector'], dr.inputs[0])
    dr.inputs[1].default_value = right
    u = math_('ADD', math_('MULTIPLY', dr.outputs['Value'], (-1 if mirror else 1) * k / w), c / w)
    v = math_('DIVIDE', sx.outputs[2], H)
    cx = N.new('ShaderNodeCombineXYZ')
    L.new(u, cx.inputs[0])
    L.new(v, cx.inputs[1])
    L.new(cx.outputs[0], tex.inputs[0])
    dn = N.new('ShaderNodeVectorMath')
    dn.operation = 'DOT_PRODUCT'
    L.new(geo.outputs['Vector'], dn.inputs[0])
    dn.inputs[1].default_value = look
    ex = (
        pw
        if not flag('--head-z')
        else math_(
            'ADD',
            pw,
            math_(
                'MULTIPLY',
                math_('GREATER_THAN', sx.outputs[2], float(flag('--head-z'))),
                float(flag('--head-sharp', pw)) - pw,
            ),
        )
    )
    wt = math_('POWER', math_('MAXIMUM', dn.outputs['Value'], 0.0), ex)
    if '--no-occlude' not in argv:
        va = N.new('ShaderNodeAttribute')
        va.attribute_name = 'vis_%d' % (int(t) % 360)
        VIS.append(int(t) % 360)
        wt = math_('MULTIPLY', wt, math_('ADD', math_('MULTIPLY', va.outputs['Fac'], 0.98), 0.02))
    return tex.outputs['Color'], wt


pw = float(flag('--sharp', 6))
VIS = []
kf, cf, wf, hf = P['front']
ks, cs, ws, hs, sg = P['side']
kb, cb, wb, hb = P['back']
st = 270 if sg < 0 else 90
side_p = None
if flag('--zone-arms') and os.path.exists(flag('--zone-arms')):
    import numpy as np
    from PIL import Image
    from scipy import ndimage as _nd

    A_ = np.asarray(Image.open(os.path.join(src, 'side.png')).convert('RGBA')).copy()
    op = A_[..., 3] > 127
    a_r = math.radians(st)
    rt = np.array([math.cos(a_r), math.sin(a_r), 0.0])
    yy, xx = np.mgrid[: A_.shape[0], : A_.shape[1]].astype(float)
    band = np.zeros(op.shape, bool)
    own = np.zeros(op.shape, bool)
    pad_ = float(flag('--arm-pad', 0.03))
    hand_ = float(flag('--arm-hand', 0.16))
    for L_ in [
        l_ for l_ in json.load(open(flag('--zone-arms'))).get('limbs', []) if l_.get('name', '').startswith('arm')
    ]:
        for sx_ in (1.0, -1.0) if L_.get('mirror', True) else (1.0,):
            pts_ = np.array(L_['pts'], float) * np.array([sx_, 1.0, 1.0])
            rr_ = L_.get('r', 0.05)
            rr_ = (
                np.interp(np.linspace(0, 1, len(pts_)), np.linspace(0, 1, len(rr_)), rr_)
                if isinstance(rr_, list)
                else np.full(len(pts_), rr_)
            )
            ch_ = np.vstack([pts_, pts_[-1] - np.array([0.0, 0.0, hand_])])
            cr_ = np.append(rr_, rr_[-1] * 2.2)
            for i_ in range(len(ch_) - 1):
                q0 = np.array([ch_[i_] @ rt * ks + cs, (H - ch_[i_][2]) * ks])
                q1 = np.array([ch_[i_ + 1] @ rt * ks + cs, (H - ch_[i_ + 1][2]) * ks])
                dq = q1 - q0
                tq = np.clip(((xx - q0[0]) * dq[0] + (yy - q0[1]) * dq[1]) / max(dq @ dq, 1e-9), 0, 1)
                d_ = np.hypot(xx - q0[0] - tq * dq[0], yy - q0[1] - tq * dq[1])
                r_ = cr_[i_] + (cr_[i_ + 1] - cr_[i_]) * tq
                band |= d_ < (1.2 * r_ + 0.008 + pad_) * ks
                if i_ < len(pts_) - 1:
                    own |= d_ < r_ * ks
    if '--arm-sides' not in argv:
        own[:] = False
    hole = (
        band
        & ~own
        & op
        & (
            yy
            > (
                H
                - max(
                    l_['pts'][0][2]
                    for l_ in json.load(open(flag('--zone-arms')))['limbs']
                    if l_.get('name', '').startswith('arm')
                )
            )
            * ks
        )
    )
    for e_ in [q_ for q_ in (flag('--arm-fill') or '').split(';') if q_.strip()]:
        eu, ev, erx, ery = (float(t_) for t_ in e_.split(','))
        el_ = ((xx - eu) / erx) ** 2 + ((yy - ev) / ery) ** 2 < 1
        hole |= el_ & op
        band |= el_
    kn_ = (op & ~band).astype(float)
    F_ = np.zeros(A_.shape[:2] + (3,))
    got_ = np.zeros(op.shape, bool)
    for sg_ in (6, 12, 24, 48, 96):
        w_ = _nd.gaussian_filter(kn_, sg_)
        ok_ = (w_ > 0.05) & ~got_
        for c_ in range(3):
            F_[..., c_] = np.where(ok_, _nd.gaussian_filter(A_[..., c_] * kn_, sg_) / np.maximum(w_, 1e-6), F_[..., c_])
        got_ |= ok_
    F_ = np.where(hole[..., None], F_, A_[..., :3])
    F_ = np.stack([_nd.gaussian_filter(F_[..., i], 5) for i in range(3)], -1)
    A_[..., :3] = np.where(hole[..., None], F_, A_[..., :3]).astype(np.uint8)
    side_p = os.path.join(os.path.abspath(out), 'side-armclean.png')
    Image.fromarray(A_).save(side_p)
    print('zone-arms: %d pixels of the side painting round the arms filled from the body (L1199)' % hole.sum())
V = [proj('front', kf, cf, wf, 0), proj('back', kb, cb, wb, 180), proj('side', ks, cs, ws, st, path=side_p)]
mw = float(flag('--mirror', 1.0))
mp = None
if mw > 0 and int(flag('--mirror-blur', 0)) > 1:
    import numpy as np
    from PIL import Image
    from scipy import ndimage as _nd

    A_ = np.asarray(Image.open(os.path.join(src, 'side.png')).convert('RGBA')).astype(float)
    op = A_[..., 3] > 127
    if flag('--joints'):
        Jm = {
            k_.replace('upperarm.', 'upper_arm.'): v_
            for k_, v_ in json.load(open(flag('--joints'))).items()
            if isinstance(v_, list) and len(v_) == 2 and all(isinstance(q_, list) and len(q_) == 3 for q_ in v_)
        }
        Jm.pop('parent', None)
        Jm.pop('head_zone', None)
        a_r = math.radians(st)
        rt = np.array([math.cos(a_r), math.sin(a_r), 0.0])
        shz = min(Jm[n][0][2] for n in Jm if n.startswith('upper_arm.')) - 0.06
        rr_ = float(flag('--arm-reach', 0.07)) * ks
        yy, xx = np.mgrid[: A_.shape[0], : A_.shape[1]].astype(float)
        hole = np.zeros(op.shape, bool)
        for n, (p0, p1) in Jm.items():
            if not (n.startswith('upper_arm') or n.split('.')[0] in ('forearm', 'hand')):
                continue
            q0 = np.array([np.dot(p0, rt) * ks + cs, (H - p0[2]) * ks])
            q1 = np.array([np.dot(p1, rt) * ks + cs, (H - p1[2]) * ks])
            dq = q1 - q0
            tq = np.clip(((xx - q0[0]) * dq[0] + (yy - q0[1]) * dq[1]) / max(dq @ dq, 1e-9), 0, 1)
            hole |= np.hypot(xx - q0[0] - tq * dq[0], yy - q0[1] - tq * dq[1]) < rr_
        hole &= yy > (H - shz) * ks
        op = op & ~hole
    ii = _nd.distance_transform_edt(~op, return_distances=False, return_indices=True)
    C_ = A_[..., :3][ii[0], ii[1]]
    bz = int(flag('--mirror-blur')) | 1
    C_ = np.stack([_nd.median_filter(C_[..., i], size=bz) for i in range(3)], -1)
    mp = os.path.join(os.path.abspath(out), 'side-mirror.png')
    Image.fromarray(np.concatenate([C_, A_[..., 3:]], -1).astype(np.uint8)).save(mp)
if mw > 0:
    cm, wm = proj('side', ks, cs, ws, (st + 180) % 360, True, mp or side_p)
    V.append((cm, wm if mw == 1 else math_('MULTIPLY', wm, mw)))

if flag('--head-z'):
    hz = float(flag('--head-z'))
    gate = math_(
        'ADD', math_('MULTIPLY', math_('GREATER_THAN', sx.outputs[2], hz), -float(flag('--head-gate', 0.92))), 1.0
    )
    for i_ in range(2, len(V)):
        V[i_] = (V[i_][0], math_('MULTIPLY', V[i_][1], gate))
if '--paint-extras' in argv:
    V += [proj(nm, k, c, w, t) for nm, k, c, w, h, t in P.get('extras', [])]
V = [(c_, math_('ADD', w_, 1e-4)) for c_, w_ in V]
tot = V[0][1]
for _, wt in V[1:]:
    tot = math_('ADD', tot, wt)
tot = math_('ADD', tot, 1e-9)


def mix(acc, col, w):
    mm = N.new('ShaderNodeMix')
    mm.data_type = 'RGBA'
    mm.blend_type = 'ADD'
    mm.clamp_result = False
    L.new(math_('DIVIDE', w, tot), mm.inputs['Factor'])
    L.new(acc, mm.inputs[6])
    L.new(col, mm.inputs[7])
    return mm.outputs[2]


black = N.new('ShaderNodeRGB')
black.outputs[0].default_value = (0, 0, 0, 1)
col = black.outputs[0]
for cc, wt in V:
    col = mix(col, cc, wt)
em = float(flag('--emit', 0.75))
L.new(col, bsdf.inputs['Base Color'])
L.new(col, bsdf.inputs['Emission Color'])
bsdf.inputs['Emission Strength'].default_value = em
bsdf.inputs['Roughness'].default_value = 0.6
L.new(bsdf.outputs[0], outn.inputs[0])
o.data.materials.append(mat)
if use_parts:
    for f_ in sorted(os.listdir(PD)):
        if f_.endswith('.obj') and f_ != 'body.obj':
            load(os.path.join(PD, f_), 'part_' + f_[:-4]).data.materials.append(mat)

if flag('--tail'):
    import numpy as np
    from PIL import Image

    T = json.load(open(flag('--tail')))
    if flag('--tail-color'):
        fc = [float(v) for v in flag('--tail-color').split(',')]
    else:
        C = np.asarray(Image.open(os.path.join(src, 'front.png')).convert('RGB')).reshape(-1, 3).astype(int)
        fur = C[(C[:, 2] - C[:, 0] > 18) & (C[:, 2] > 55)]
        fc = list(np.median(fur, axis=0) / 255.0)
    fc = [c**2.2 for c in fc]
    cu = bpy.data.curves.new('tail', 'CURVE')
    cu.dimensions = '3D'
    cu.bevel_depth = 1.0
    cu.bevel_resolution = 6
    cu.use_fill_caps = True
    sp = cu.splines.new('NURBS')
    sp.points.add(len(T) - 1)
    sp.use_endpoint_u = True
    sp.order_u = 4
    for i, (x, y, z, r) in enumerate(T):
        sp.points[i].co = (x, y, z, 1)
        sp.points[i].radius = r
    to = bpy.data.objects.new('tail', cu)
    bpy.context.scene.collection.objects.link(to)
    tm = bpy.data.materials.new('tailfur')
    tm.use_nodes = True
    tb = tm.node_tree.nodes['Principled BSDF']
    tb.inputs['Base Color'].default_value = (*fc, 1)
    tb.inputs['Emission Color'].default_value = (*fc, 1)
    tb.inputs['Emission Strength'].default_value = em * 0.8
    tb.inputs['Roughness'].default_value = 0.6
    tb.inputs['Sheen Weight'].default_value = 0.4
    cu.materials.append(tm)
    if '--tail-paint' in argv:
        bpy.context.view_layer.objects.active = to
        bpy.ops.object.select_all(action='DESELECT')
        to.select_set(True)
        bpy.ops.object.convert(target='MESH')
        tme = to.data
        tr = tme.attributes.new('rest', 'FLOAT_VECTOR', 'POINT')
        trn = tme.attributes.new('restn', 'FLOAT_VECTOR', 'POINT')
        tco = _np.zeros(len(tme.vertices) * 3)
        tme.vertices.foreach_get('co', tco)
        tr.data.foreach_set('vector', tco)
        tnn = _np.zeros(len(tme.vertices) * 3)
        tme.vertices.foreach_get('normal', tnn)
        trn.data.foreach_set('vector', tnn)
        tme.materials.clear()
        tme.materials.append(mat)
        bpy.ops.object.shade_smooth()

if not flag('--tail') and os.path.exists(os.path.join(src, 'tail.obj')):
    bpy.ops.object.select_all(action='DESELECT')
    bpy.ops.wm.obj_import(filepath=os.path.join(src, 'tail.obj'))
    to = bpy.context.selected_objects[0]
    to.name = 'tail'
    bpy.context.view_layer.objects.active = to
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    tm_ = to.modifiers.new('cs', 'CORRECTIVE_SMOOTH')
    tm_.iterations = int(flag('--smooth', 8))
    tm_.smooth_type = 'LENGTH_WEIGHTED'
    tm_.use_only_smooth = True
    bpy.ops.object.modifier_apply(modifier='cs')
    bpy.ops.object.shade_smooth()
    tme = to.data
    tr = tme.attributes.new('rest', 'FLOAT_VECTOR', 'POINT')
    trn = tme.attributes.new('restn', 'FLOAT_VECTOR', 'POINT')
    tco = _np.zeros(len(tme.vertices) * 3)
    tme.vertices.foreach_get('co', tco)
    tr.data.foreach_set('vector', tco)
    tnn = _np.zeros(len(tme.vertices) * 3)
    tme.vertices.foreach_get('normal', tnn)
    trn.data.foreach_set('vector', tnn)
    tme.materials.clear()
    tme.materials.append(mat)


def occlude():
    obs = [
        ob for ob in bpy.data.objects if ob.type == 'MESH' and mat.name in [m_.name for m_ in ob.data.materials if m_]
    ]
    P_ = []
    E_ = []
    n0 = 0
    for ob in obs:
        mm = ob.data
        a = _np.zeros(len(mm.vertices) * 3)
        mm.attributes['rest'].data.foreach_get('vector', a)
        P_.append(a.reshape(-1, 3))
        e = _np.zeros(len(mm.edges) * 2, dtype=_np.int64)
        mm.edges.foreach_get('vertices', e)
        E_.append(e.reshape(-1, 2) + n0)
        n0 += len(mm.vertices)
    Na = _np.concatenate([_np.array([v.vector for v in ob.data.attributes['restn'].data]) for ob in obs])
    Pa = _np.concatenate(P_)
    Ea = _np.concatenate(E_)
    VS = {}
    best = _np.zeros(len(Pa))
    TL = _np.concatenate([_np.full(len(o.data.vertices), o.name == 'tail') for o in obs])
    ARM = None
    Pp = Pa.copy()
    for ze_ in [argv[i + 1] for i, v_ in enumerate(argv) if v_ == '--zone' and i + 1 < len(argv)]:
        zn_ = _np.broadcast_to(
            formula(
                ze_,
                {
                    'x': Pa[:, 0],
                    'y': Pa[:, 1],
                    'z': Pa[:, 2],
                    'nx': Na[:, 0],
                    'ny': Na[:, 1],
                    'nz': Na[:, 2],
                    'abs': _np.abs,
                    'np': _np,
                },
            ),
            len(Pa),
        )
        TL = TL | zn_
        print('zone: %d points are a part of their own (%s)' % (zn_.sum(), ze_))
    if flag('--zone-tail') and os.path.exists(flag('--zone-tail')):
        for L_ in [
            l_ for l_ in json.load(open(flag('--zone-tail'))).get('limbs', []) if l_.get('name', '').startswith('tail')
        ]:
            pts_ = _np.array(L_['pts'], float)
            rr_ = L_.get('r', 0.05)
            rr_ = (
                _np.interp(_np.linspace(0, 1, len(pts_)), _np.linspace(0, 1, len(rr_)), rr_)
                if isinstance(rr_, list)
                else _np.full(len(pts_), rr_)
            )
            zt_ = _np.zeros(len(Pa), bool)
            for i_ in range(len(pts_) - 1):
                a_, b_ = pts_[i_], pts_[i_ + 1]
                d_ = b_ - a_
                t_ = _np.clip(((Pa - a_) @ d_) / max(d_ @ d_, 1e-9), 0, 1)
                dist_ = _np.linalg.norm(Pa - (a_ + t_[:, None] * d_), axis=1)
                r_ = rr_[i_] + (rr_[i_ + 1] - rr_[i_]) * t_
                zt_ |= dist_ < 1.3 * r_ + 0.01
            TL = TL | zt_
            print('zone-tail: %d points are the tail %s (L1191)' % (zt_.sum(), L_['name']))
    if flag('--joints'):
        Jj = {
            k_.replace('upperarm.', 'upper_arm.'): v_
            for k_, v_ in json.load(open(flag('--joints'))).items()
            if isinstance(v_, list) and len(v_) == 2 and all(isinstance(q_, list) and len(q_) == 3 for q_ in v_)
        }
        Jj.pop('parent', None)
        Jj.pop('head_zone', None)
        nm_ = list(Jj)
        a0 = _np.array([Jj[n][0] for n in nm_])
        b0 = _np.array([Jj[n][1] for n in nm_])
        d0 = b0 - a0
        t0 = _np.clip(_np.einsum('vbk,bk->vb', Pa[:, None] - a0[None], d0) / _np.maximum((d0 * d0).sum(1), 1e-9), 0, 1)
        dd_ = _np.linalg.norm(Pa[:, None] - (a0[None] + t0[..., None] * d0[None]), axis=2)
        nb = _np.array(nm_)[dd_.argmin(1)]
        ARM = _np.array([n.split('.')[0] in ('forearm', 'hand') or n.startswith('upper_arm') for n in nb])
        sh = min(Jj[n][0][2] for n in nm_ if n.startswith('upper_arm.'))
        ARM &= Pa[:, 2] < sh - float(
            flag('--arm-top', 0.06)
        )
        side_run = _np.zeros(len(Pa), bool)
        zb = _np.floor(Pa[:, 2] / 0.006).astype(int)
        for z_ in _np.unique(zb[ARM]):
            ix = _np.nonzero(zb == z_)[0]
            o_ = ix[_np.argsort(Pa[ix, 0])]
            cut = _np.nonzero(_np.diff(Pa[o_, 0]) > 0.012)[0] + 1
            for r_ in _np.split(o_, cut):
                if not (Pa[r_, 0].min() <= 0 <= Pa[r_, 0].max()):
                    side_run[r_] = True
        ARM &= side_run & (dd_.min(1) < float(flag('--arm-reach', 0.07)))
        ib_ = dd_.argmin(1)
        ax_ = a0[ib_] + t0[_np.arange(len(Pa)), ib_][:, None] * d0[ib_]
        sq = float(flag('--arm-squeeze', 0.0))
        Pp[ARM] = ax_[ARM] + sq * (Pa[ARM] - ax_[ARM])
        if sq == 0:
            from PIL import Image as _Im

            Fm = _np.asarray(_Im.open(os.path.join(src_dir, 'front.png')).convert('RGBA')).astype(float)
            tq = t0[_np.arange(len(Pa)), ib_]
            band = float(flag('--arm-band', 0.012))
            half = float(flag('--arm-half', 0.035))
            for b_ in _np.unique(ib_[ARM]):
                a_, e_ = a0[b_], b0[b_]
                Lb = float(_np.linalg.norm(e_ - a_))
                dv = _np.array([e_[0] - a_[0], e_[2] - a_[2]])
                if Lb < 1e-6 or _np.linalg.norm(dv) < 1e-6:
                    continue
                dv /= _np.linalg.norm(dv)
                pv = _np.array([-dv[1], dv[0]])
                on = ARM & (ib_ == b_)
                nbin = max(int(Lb / band), 1)
                bi = _np.minimum((tq * nbin).astype(int), nbin - 1)
                for k_ in _np.unique(bi[on]):
                    S_ = []
                    for tt_ in _np.linspace(max(k_ - 0.5, 0) / nbin, min(k_ + 1.5, nbin) / nbin, 4):
                        c3 = a_ + tt_ * (e_ - a_)
                        for o_ in _np.linspace(-half, half, 15):
                            x_, z_ = c3[0] + o_ * pv[0], c3[2] + o_ * pv[1]
                            u_ = int(round(x_ * kf + cf))
                            v_ = int(round((H - z_) * kf))
                            if 0 <= v_ < Fm.shape[0] and 0 <= u_ < Fm.shape[1] and Fm[v_, u_, 3] > 127:
                                S_.append((x_, c3[1], z_, *Fm[v_, u_, :3]))
                    if len(S_) < 5:
                        continue
                    S_ = _np.array(S_)
                    med = _np.median(S_[:, 3:], 0)
                    j_ = _np.abs(S_[:, 3:] - med).sum(1).argmin()
                    Pp[on & (bi == k_)] = S_[j_, :3]
    cell = float(flag('--occ-cell', 0.012))
    tol = float(flag('--occ-tol', 0.025))
    ZARM = None
    if flag('--zone-arms') and os.path.exists(flag('--zone-arms')) and '--arm-sides' not in argv and ARM is None:
        ZARM = _np.zeros(len(Pa), bool)
        for L_ in [
            l_ for l_ in json.load(open(flag('--zone-arms'))).get('limbs', []) if l_.get('name', '').startswith('arm')
        ]:
            for sx_ in (1.0, -1.0) if L_.get('mirror', True) else (1.0,):
                pts_ = _np.array(L_['pts'], float) * _np.array([sx_, 1.0, 1.0])
                rr_ = L_.get('r', 0.05)
                rr_ = (
                    _np.interp(_np.linspace(0, 1, len(pts_)), _np.linspace(0, 1, len(rr_)), rr_)
                    if isinstance(rr_, list)
                    else _np.full(len(pts_), rr_)
                )
                one_ = _np.zeros(len(Pa), bool)
                for i_ in range(len(pts_) - 1):
                    a_, b_ = pts_[i_], pts_[i_ + 1]
                    d_ = b_ - a_
                    t_ = _np.clip(((Pa - a_) @ d_) / max(d_ @ d_, 1e-9), 0, 1)
                    dist_ = _np.linalg.norm(Pa - (a_ + t_[:, None] * d_), axis=1)
                    r_ = rr_[i_] + (rr_[i_ + 1] - rr_[i_]) * t_
                    one_ |= dist_ < 1.2 * r_ + 0.008
                one_ &= (Pa[:, 2] < pts_[0][2] - float(flag('--arm-top', 0.06))) & (
                    Pa[:, 0] * _np.sign(pts_[0][0] or sx_) > abs(pts_[0][0])
                )
                ZARM |= one_
        print('zone-arms: %d carved arm points take no side painting (L1199, L43)' % ZARM.sum())
    for t in sorted(set(VIS)):
        a = math.radians(t)
        look = _np.array([math.sin(a), -math.cos(a), 0.0])
        right = _np.array([math.cos(a), math.sin(a), 0.0])
        Sp = _np.concatenate([Pa, (Pa[Ea[:, 0]] + Pa[Ea[:, 1]]) / 2])
        ds = Sp @ look
        su = _np.floor(Sp @ right / cell).astype(_np.int64)
        sv = _np.floor(Sp[:, 2] / cell).astype(_np.int64)
        u0, v0 = su.min() - 1, sv.min() - 1
        su -= u0
        sv -= v0
        Zd = _np.full((su.max() + 2, sv.max() + 2), -1e9)
        _np.maximum.at(Zd, (su, sv), ds)
        dep = ds[: len(Pa)]
        iu = su[: len(Pa)]
        iv = sv[: len(Pa)]
        vis = (dep >= Zd[iu, iv] - tol).astype(float)
        vis[(Na @ look) < float(flag('--graze', 0.2))] = 0.0
        if ARM is not None and t % 180 != 0 and '--arm-sides' not in argv:
            vis[ARM] = 0.0
        if ZARM is not None and t % 180 != 0:
            vis[ZARM] = 0.0
        if ARM is not None:
            pad = int(round(float(flag('--arm-pad', 0.03)) / cell))
            fp = _np.zeros_like(Zd, bool)
            fp[iu[ARM], iv[ARM]] = True
            from scipy import ndimage as _nd

            fp = _nd.binary_closing(fp, iterations=2)
            fp = _nd.binary_dilation(fp, iterations=pad)
            vis[~ARM & fp[iu, iv]] = 0.0
        if TL is not None and TL.any() and float(flag('--tail-pad', 0.03)) > 0:
            pad = int(round(float(flag('--tail-pad', 0.03)) / cell))
            Zt = _np.full(Zd.shape, -1e9)
            _np.maximum.at(Zt, (iu[TL], iv[TL]), dep[TL])
            from scipy import ndimage as _nd

            Zt = _nd.grey_closing(Zt, size=5)
            Zt = _nd.maximum_filter(Zt, size=2 * pad + 1)
            vis[~TL & (dep < Zt[iu, iv] - tol)] = 0.0
        for _ in range(3):
            acc = vis.copy()
            cnt = _np.ones(len(vis))
            _np.add.at(acc, Ea[:, 0], vis[Ea[:, 1]])
            _np.add.at(acc, Ea[:, 1], vis[Ea[:, 0]])
            _np.add.at(cnt, Ea[:, 0], 1)
            _np.add.at(cnt, Ea[:, 1], 1)
            vis = acc / cnt
        VS[t] = vis
        best = _np.maximum(best, vis * _np.clip(Na @ look, 0, 1))

        print('view %3d: %.1f%% of points seen' % (t, 100 * (vis > 0.5).mean()))
    if flag('--erase'):
        er = _np.broadcast_to(
            formula(
                flag('--erase'),
                {
                    'x': Pa[:, 0],
                    'y': Pa[:, 1],
                    'z': Pa[:, 2],
                    'nx': Na[:, 0],
                    'ny': Na[:, 1],
                    'nz': Na[:, 2],
                    'abs': _np.abs,
                    'np': _np,
                },
            ),
            len(Pa),
        )
        best = _np.where(er, 0.0, best)
        print('%.1f%% of points erased (%s)' % (100 * er.mean(), flag('--erase')))
    if float(flag('--seen', 0.2)) < 0.15:
        print(
            'paint: WARNING --seen %s below 0.15 lets a crown or chin seen edge-on take the outline (L633)'
            % flag('--seen')
        )
    seen_ = best > float(flag('--seen', 0.2))
    good = seen_.copy()
    ftol = float(flag('--fill-tol', 60))
    if ftol > 0:
        from PIL import Image as _Im

        imgs = {'front': (kf, cf), 'back': (kb, cb), 'side': (ks, cs)}
        IM = {}

        def _hue(c):
            r, g, b = c[:, 0], c[:, 1], c[:, 2]
            return _np.degrees(_np.arctan2(_np.sqrt(3) * (g - b), 2 * r - g - b)) % 360

        AP_CV, AP_W = {}, {}
        AP_TB = _np.full(len(Pa), -1)
        col_ = _np.zeros((len(Pa), 3))
        wbest = _np.full(len(Pa), -1.0)
        BG = {}
        AL = {}
        bgd = _np.full(len(Pa), 1e9)
        for t, vis in VS.items():
            nm = {0: 'front', 180: 'back'}.get(t, 'side')
            mir = nm == 'side' and t != st % 360
            if nm not in IM:
                rgba_ = _np.asarray(_Im.open(os.path.join(src_dir, nm + '.png')).convert('RGBA')).astype(float)
                IM[nm] = rgba_[..., :3]
                AL[nm] = rgba_[..., 3] if (rgba_[..., 3] < 128).mean() > 0.01 else None
                bd_ = _np.concatenate(
                    [
                        IM[nm][:4].reshape(-1, 3),
                        IM[nm][-4:].reshape(-1, 3),
                        IM[nm][:, :4].reshape(-1, 3),
                        IM[nm][:, -4:].reshape(-1, 3),
                    ]
                )
                BG[nm] = _np.median(bd_, axis=0)
            a = math.radians(t)
            look = _np.array([math.sin(a), -math.cos(a), 0.0])
            right = _np.array([math.cos(a), math.sin(a), 0.0])
            k_, c_ = imgs[nm]
            im = IM[nm]
            w_ = vis * _np.clip(Na @ look, 0, 1)
            u = _np.clip(_np.round((Pp @ right) * k_ * (-1 if mir else 1) + c_).astype(int), 0, im.shape[1] - 1)
            v = _np.clip(_np.round((H - Pp[:, 2]) * k_).astype(int), 0, im.shape[0] - 1)
            tk = w_ > wbest
            wbest[tk] = w_[tk]
            col_[tk] = im[v[tk], u[tk]]
            if '--auto-patch' in argv:
                AP_TB[tk] = t
            if '--auto-patch' in argv:
                AP_CV[t] = im[v, u].copy()
                AP_W[t] = w_ * (vis > 0.5)
            sm = im[v, u]
            d_ = _np.abs(sm - BG[nm]).max(1)
            hb = _hue(BG[nm][None])[0]
            sb = _np.ptp(BG[nm]) / max(BG[nm].max(), 1.0)
            if sb > 0.35:
                sc_ = _np.ptp(sm, axis=1) / _np.maximum(sm.max(1), 1.0)
                dh = _np.abs((_hue(sm) - hb + 180) % 360 - 180)
                d_ = _np.where((dh < 12) & (sc_ > 0.35), 0.0, d_)
            if AL[nm] is not None:
                d_ = _np.where(AL[nm][v, u] < 128, 0.0, 1e9)
            bgd = _np.where(w_ > float(flag('--bg-weight', 0.12)), _np.minimum(bgd, d_), bgd)
        gk = (bgd < float(flag('--bg-tol', 28))) & (wbest > 0)
        if gk.mean() > 0.3 and all(AL.get(n_) is None for n_ in AL) and '--bg-tol' not in argv:
            print(
                "paint: %d points (%.0f%%) read as the screen, but the views have no cut-out alpha and a bled border is the body's own colour: none taken for the screen (L796; --bg-tol sets it by hand)"
                % (gk.sum(), 100 * gk.mean())
            )
            gk[:] = False
        if gk.any():
            seen_ &= ~gk
            good &= ~gk
            best = _np.where(gk, 0.0, best)
            print('%d points showed the screen behind the painting: filled from round them' % gk.sum())
        n0_ = 0
        for ob in obs:
            nv = len(ob.data.vertices)
            sl = slice(n0_, n0_ + nv)
            sv = seen_[sl]
            grp = ib_[sl] if ARM is not None else _np.zeros(nv, int)
            for g_ in _np.unique(grp):
                gm = grp == g_
                sg_ = sv & gm
                if sg_.sum() > 20:
                    med = _np.median(col_[sl][sg_], axis=0)
                    good[sl] = _np.where(gm, sv & (_np.abs(col_[sl] - med).max(1) < ftol), good[sl])
            n0_ += nv
    zt_walk = TL if (flag('--zone-tail') and TL is not None and TL.any()) else None
    src = _np.where(good, _np.arange(len(Pa)), -1)
    fr = _np.nonzero(src >= 0)[0]
    while len(fr):
        a_ = _np.concatenate([Ea[:, 0], Ea[:, 1]])
        b_ = _np.concatenate([Ea[:, 1], Ea[:, 0]])
        m_ = (src[a_] >= 0) & (src[b_] < 0)
        if zt_walk is not None:
            m_ &= ~(zt_walk[a_] & ~zt_walk[b_])
        if not m_.any():
            break
        src[b_[m_]] = src[a_[m_]]
        fr = b_[m_]
    src[src < 0] = _np.nonzero(src < 0)[0]
    src = _np.where(seen_ & (good | (best > float(flag('--keep', 0.5)))), _np.arange(len(Pa)), src)
    for pt_ in [argv[i + 1] for i, a_ in enumerate(argv) if a_ == '--patch' and i + 1 < len(argv)]:
        env_ = (
            {
                'x': Pa[:, 0],
                'y': Pa[:, 1],
                'z': Pa[:, 2],
                'nx': Na[:, 0],
                'ny': Na[:, 1],
                'nz': Na[:, 2],
                'abs': _np.abs,
                'np': _np,
            },
        )
        mir_ = pt_.split('@')[1].strip() == 'mirror'
        tg_ = _np.broadcast_to(formula(pt_.split('@')[0], *env_), len(Pa))
        so_ = (~tg_) if mir_ else _np.broadcast_to(formula(pt_.split('@')[1], *env_), len(Pa))
        so_ = _np.nonzero(so_ & ~tg_)[0]
        if len(so_) and tg_.any():
            from scipy.spatial import cKDTree as _KDp

            _, jp_ = _KDp(Pa[so_]).query(Pa[tg_] * (_np.array([-1.0, 1.0, 1.0]) if mir_ else 1.0))
            src[_np.nonzero(tg_)[0]] = src[so_[jp_]]
            print('patch: %d points painted from %d source points (%s)' % (tg_.sum(), len(so_), pt_))
    if '--auto-patch' in argv:
        if not flag('--joints') or ftol <= 0:
            print('paint: --auto-patch needs --joints and --fill-tol over 0: skipped (L1048)')
        else:
            atol_ = (
                argv[argv.index('--auto-patch') + 1]
                if argv.index('--auto-patch') + 1 < len(argv)
                and not argv[argv.index('--auto-patch') + 1].startswith('--')
                else str(ftol)
            )
            atol_ = float(atol_)
            parts_ = flag('--auto-parts', 'hand,face').split(',')
            Fa_ = _np.asarray(_Im.open(os.path.join(src_dir, 'front.png')).convert('RGBA')).astype(float)
            pal_ = []
            from scipy import ndimage as _nda

            cov_ = _np.zeros(Fa_.shape[:2], bool)
            uu_ = _np.round(Pa[:, 0] * kf + cf).astype(int)
            vv_ = _np.round((H - Pa[:, 2]) * kf).astype(int)
            ok_ = (uu_ >= 0) & (uu_ < cov_.shape[1]) & (vv_ >= 0) & (vv_ < cov_.shape[0])
            cov_[vv_[ok_], uu_[ok_]] = True
            cov_ = _nda.binary_erosion(_nda.binary_closing(cov_, iterations=4), iterations=3)

            def _samp(p0, p1, n=24):
                S_ = []
                for t_ in _np.linspace(0, 1, n):
                    q_ = _np.array(p0) + t_ * (_np.array(p1) - _np.array(p0))
                    u_ = int(round(q_[0] * kf + cf))
                    v_ = int(round((H - q_[2]) * kf))
                    if 0 <= v_ < Fa_.shape[0] and 0 <= u_ < Fa_.shape[1] and Fa_[v_, u_, 3] > 127 and cov_[v_, u_]:
                        S_.append(Fa_[v_, u_, :3])
                return S_

            if 'hand' in parts_:
                for n_ in nm_:
                    if n_.split('.')[0] == 'hand' or n_.split('_')[0] in (
                        'palm',
                        'finger1',
                        'finger2',
                        'finger3',
                        'finger4',
                        'thumb',
                    ):
                        S_ = _samp(Jj[n_][0], Jj[n_][1])
                        if len(S_) >= 3:
                            pal_.append(_np.median(_np.array(S_), 0))
            if 'face' in parts_ and 'head' in Jj:
                h0_, h1_ = _np.array(Jj['head'][0]), _np.array(Jj['head'][1])
                L_ = h1_[2] - h0_[2]
                S_ = _samp(h0_ + [0, 0, 0.12 * L_], h0_ + [0, 0, 0.40 * L_])
                if len(S_) >= 3:
                    pal_.append(_np.median(_np.array(S_), 0))
            tr_ = (
                _np.isin(
                    nb,
                    [n_ for n_ in nm_ if n_.split('.')[0] in ('pelvis', 'spine', 'chest', 'hips', 'torso', 'abdomen')],
                )
                & seen_
                & ~ARM
            )
            trunk_ = _np.median(col_[tr_], 0) if tr_.sum() > 50 else None
            if trunk_ is not None and pal_:
                pal_ = [c_ for c_ in pal_ if _np.abs(c_ - trunk_).max() >= atol_]
            if not pal_:
                print('paint: --auto-patch found no part colours in the front painting: skipped (L1048)')
            else:
                pal_ = _np.array(pal_)

                def _far(c_):
                    return _np.abs(c_[:, None, :] - pal_[None]).max(2).min(1)

                partlike = _far(col_) < atol_
                other = _np.zeros(len(Pa), bool)
                for t_, cv_ in AP_CV.items():
                    other |= (AP_W[t_] > 0.3) & (_far(cv_) > atol_ * 1.5)
                body_ = (
                    _np.concatenate([_np.full(len(o.data.vertices), o.name == 'body') for o in obs])
                    if any(o.name == 'body' for o in obs)
                    else _np.ones(len(Pa), bool)
                )
                over_ = flag('--auto-over', 'hand').split(',')
                reach_ = float(flag('--auto-reach', 0.05))
                bone_ = _np.array([n_.split('.')[0].split('_')[0] for n_ in nb])
                occ_ = _np.zeros(len(Pa), bool)
                if 'hand' in over_:
                    occ_ |= ARM & _np.isin(
                        bone_, ['hand', 'palm', 'finger1', 'finger2', 'finger3', 'finger4', 'thumb', 'forearm']
                    )
                if 'head' in over_:
                    occ_ |= _np.isin(bone_, ['head', 'jaw', 'eyeball'])
                behind = _np.zeros(len(Pa), bool)
                if occ_.any():
                    from scipy.spatial import cKDTree as _KDo

                    for t_ in AP_CV:
                        a_ = math.radians(t_)
                        lk_ = _np.array([math.sin(a_), -math.cos(a_), 0.0])
                        rt_ = _np.array([math.cos(a_), math.sin(a_), 0.0])
                        q_ = (AP_TB == t_) & partlike & ~occ_
                        if not q_.any():
                            continue
                        P2 = _np.column_stack([Pa @ rt_, Pa[:, 2]])
                        dp_ = Pa @ lk_
                        tree_ = _KDo(P2[occ_])
                        dpo_ = dp_[occ_]
                        iq_ = _np.nonzero(q_)[0]
                        for k_, nbrs_ in zip(iq_, tree_.query_ball_point(P2[iq_], reach_)):
                            if nbrs_ and dpo_[nbrs_].max() > dp_[k_] + 0.01:
                                behind[k_] = True
                isl_ = _np.zeros(len(Pa), bool)
                pk_ = partlike & body_ & seen_
                ep_ = pk_[Ea[:, 0]] & pk_[Ea[:, 1]]
                import scipy.sparse as _sp0
                import scipy.sparse.csgraph as _cg0

                Gp_ = _sp0.coo_matrix((_np.ones(ep_.sum()), (Ea[ep_, 0], Ea[ep_, 1])), shape=(len(Pa), len(Pa)))
                _, lp_ = _cg0.connected_components(Gp_, directed=False)
                partb_ = (
                    _np.isin(
                        bone_,
                        [
                            'hand',
                            'palm',
                            'finger1',
                            'finger2',
                            'finger3',
                            'finger4',
                            'thumb',
                            'head',
                            'jaw',
                            'eyeball',
                            'foot',
                            'toe',
                            'neck',
                        ],
                    )
                    | ARM
                )
                reaches_ = _np.zeros(lp_.max() + 1, bool)
                reaches_[_np.unique(lp_[pk_ & partb_])] = True
                szp_ = _np.bincount(lp_[pk_], minlength=lp_.max() + 1)
                trunkleg_ = _np.isin(bone_, ['pelvis', 'spine', 'chest', 'hips', 'torso', 'abdomen', 'thigh', 'shin'])
                isl_ = pk_ & trunkleg_ & ~reaches_[lp_] & (szp_[lp_] < float(flag('--auto-island', 0.02)) * body_.sum())
                cand = partlike & (other | behind | isl_) & body_ & seen_ & ~ARM & ~TL & ~occ_
                import scipy.sparse as _sp
                import scipy.sparse.csgraph as _cg

                ek_ = cand[Ea[:, 0]] & cand[Ea[:, 1]]
                G_ = _sp.coo_matrix((_np.ones(ek_.sum()), (Ea[ek_, 0], Ea[ek_, 1])), shape=(len(Pa), len(Pa)))
                nc_, lab_ = _cg.connected_components(G_, directed=False)
                sz_ = _np.bincount(lab_[cand], minlength=nc_)
                keep_ = cand & (sz_[lab_] >= int(flag('--auto-min', 40)))
                npatch = len(_np.unique(lab_[keep_]))
                grow_ = keep_.copy()
                for _r in range(
                    int(flag('--auto-grow', 3))
                ):
                    g0_ = grow_.copy()
                    grow_[Ea[g0_[Ea[:, 0]], 1]] = True
                    grow_[Ea[g0_[Ea[:, 1]], 0]] = True
                grow_ &= body_ & ~ARM & ~TL & ~occ_
                so_ = _np.nonzero(body_ & good & ~grow_ & ~ARM & ~TL & ~partlike)[0]
                tg_ = _np.nonzero(grow_)[0]
                if len(so_) and len(tg_):
                    from scipy.spatial import cKDTree as _KDa

                    _, ja_ = _KDa(Pa[so_]).query(Pa[tg_])
                    src[tg_] = src[so_[ja_]]
                print(
                    'auto-patch: part colours %s; %d points in %d patches of part paint on the body, painted from round them (L1048)'
                    % (', '.join('(%d, %d, %d)' % tuple(c_) for c_ in pal_.round().astype(int)[:6]), len(tg_), npatch)
                )
                if flag('--auto-show'):
                    json.dump(
                        {
                            'palette': pal_.round().tolist(),
                            'points': int(len(tg_)),
                            'patches': int(npatch),
                            'where': Pa[tg_].round(3).tolist()[:5000],
                        },
                        open(flag('--auto-show'), 'w'),
                    )
    if ARM is not None and '--arm-walk' not in argv:
        from scipy.spatial import cKDTree as _KD

        ib = dd_.argmin(1)
        tb = t0[_np.arange(len(Pa)), ib] * _np.linalg.norm(d0, axis=1)[ib]
        kept = seen_ & (good | (best > float(flag('--keep', 0.5))))
        n0_ = 0
        nfix = 0
        for ob in obs:
            nv = len(ob.data.vertices)
            sl = _np.arange(n0_, n0_ + nv)
            n0_ += nv
            ok = kept[sl] if ob.name == 'body' else good[sl]
            for b_ in _np.unique(ib[sl][ARM[sl]]):
                on = ARM[sl] & (ib[sl] == b_)
                srcs = sl[on & ok]
                dst = sl[on & ~ok]
                if len(srcs) < 8 or not len(dst):
                    continue
                F = lambda i: _np.column_stack([tb[i], 0.2 * Pa[i]])
                _, j = _KD(F(srcs)).query(F(dst))
                src[dst] = srcs[j]
                nfix += len(dst)
        print('%d arm points painted round their bone' % nfix)
    uc = float(flag('--under-cloth', 0.025))
    if ARM is not None and uc > 0:
        from scipy.spatial import cKDTree as _KD

        obi = _np.concatenate([[k] * len(o.data.vertices) for k, o in enumerate(obs)])
        names_ = [o.name for o in obs]
        if 'body' in names_:
            cl = _np.nonzero(_np.isin(obi, [k for k, n in enumerate(names_) if n.startswith('part_')]))[0]
            bd = _np.nonzero((obi == names_.index('body')) & ARM)[0]
            if len(cl) and len(bd):
                dist_, j = _KD(Pa[cl]).query(Pa[bd])
                u_ = dist_ < uc
                src[bd[u_]] = src[cl[j[u_]]]
                print('%d body arm points under clothes take its paint' % u_.sum())
    print(
        '%.1f%% of points no painting showed, painted from the nearest point one did'
        % (100 * (best <= float(flag('--seen', 0.2))).mean())
    )
    n0 = 0
    for ob in obs:
        nv = len(ob.data.vertices)
        s_ = src[n0 : n0 + nv]
        for t, vis in VS.items():
            at_ = ob.data.attributes.new('vis_%d' % t, 'FLOAT', 'POINT')
            at_.data.foreach_set('value', vis[s_])

        pa = ob.data.attributes.new('paint_at', 'FLOAT_VECTOR', 'POINT')
        pa.data.foreach_set('vector', Pp[s_].ravel())
        Nw = Na[s_].copy()
        if ARM is not None and '--arm-sides' not in argv:
            am = ARM[n0 : n0 + nv]
            Nw[am] = (0.0, -1.0, 0.0)
        if flag('--front-only'):
            fo = _np.broadcast_to(
                formula(
                    flag('--front-only'),
                    {
                        'x': Pa[:, 0],
                        'y': Pa[:, 1],
                        'z': Pa[:, 2],
                        'nx': Na[:, 0],
                        'ny': Na[:, 1],
                        'nz': Na[:, 2],
                        'abs': _np.abs,
                        'np': _np,
                    },
                ),
                len(Pa),
            )[n0 : n0 + nv]
            Nw[fo] = (0.0, -1.0, 0.0)
            if n0 == 0:
                print('%.1f%% of points painted from the front alone (%s)' % (100 * fo.mean(), flag('--front-only')))
        if flag('--side-only'):
            so = _np.broadcast_to(
                formula(
                    flag('--side-only'),
                    {
                        'x': Pa[:, 0],
                        'y': Pa[:, 1],
                        'z': Pa[:, 2],
                        'nx': Na[:, 0],
                        'ny': Na[:, 1],
                        'nz': Na[:, 2],
                        'abs': _np.abs,
                        'np': _np,
                    },
                ),
                len(Pa),
            )[n0 : n0 + nv]
            Nw[so] = _np.column_stack([_np.sign(Pa[n0 : n0 + nv, 0][so]), _np.zeros(so.sum()), _np.zeros(so.sum())])
            if n0 == 0:
                print('%.1f%% of points painted from the side alone (%s)' % (100 * so.mean(), flag('--side-only')))
        if flag('--back-only'):
            bo = _np.broadcast_to(
                formula(
                    flag('--back-only'),
                    {
                        'x': Pa[:, 0],
                        'y': Pa[:, 1],
                        'z': Pa[:, 2],
                        'nx': Na[:, 0],
                        'ny': Na[:, 1],
                        'nz': Na[:, 2],
                        'abs': _np.abs,
                        'np': _np,
                    },
                ),
                len(Pa),
            )[n0 : n0 + nv]
            Nw[bo] = (0.0, 1.0, 0.0)
            if n0 == 0:
                print('%.1f%% of points painted from the back alone (%s)' % (100 * bo.mean(), flag('--back-only')))
        if flag('--front-to-side'):
            ft = _np.broadcast_to(
                formula(
                    flag('--front-to-side'),
                    {
                        'x': Pa[:, 0],
                        'y': Pa[:, 1],
                        'z': Pa[:, 2],
                        'nx': Na[:, 0],
                        'ny': Na[:, 1],
                        'nz': Na[:, 2],
                        'abs': _np.abs,
                        'np': _np,
                    },
                ),
                len(Pa),
            )[n0 : n0 + nv].astype(float)
            on_ = ft >= 0
            t_ = _np.clip(ft[on_], 0, 1)
            t_ = t_ * t_ * (3 - 2 * t_)
            sg_ = _np.where(Pa[n0 : n0 + nv, 0][on_] < 0, -1.0, 1.0)
            v_ = _np.column_stack([t_ * sg_, -(1 - t_), _np.zeros(on_.sum())])
            v_ /= _np.linalg.norm(v_, axis=1)[:, None]
            Nw[on_] = v_
            if n0 == 0:
                print('%.1f%% of points cross-faded front to side (%s)' % (100 * on_.mean(), flag('--front-to-side')))
        pn = ob.data.attributes.new('paint_n', 'FLOAT_VECTOR', 'POINT')
        pn.data.foreach_set('vector', Nw.ravel())
        n0 += nv


if VIS:
    occlude()

sc = bpy.context.scene
sc.render.engine = 'CYCLES'
sc.cycles.samples = int(flag('--samples', 32))
sc.cycles.use_denoising = True
sc.render.resolution_x, sc.render.resolution_y = 540, 900
sc.view_settings.view_transform = 'Standard'
w = bpy.data.worlds.new('w')
sc.world = w
w.use_nodes = True
w.node_tree.nodes['Background'].inputs['Color'].default_value = (0.2, 0.2, 0.22, 1)
w.node_tree.nodes['Background'].inputs['Strength'].default_value = 0.35
k = H / 1.8
for nm, loc, en, sz in [
    ('key', (-1.8, -2.6, 2.6), 120, 1.6),
    ('fill', (2.4, -2.2, 1.4), 40, 2.5),
    ('rim', (1.2, 2.4, 2.4), 120, 1.2),
]:
    Lt = bpy.data.lights.new(nm, 'AREA')
    Lt.energy = en * k * k * (1 - em * 0.6)
    Lt.size = sz * k
    lo = bpy.data.objects.new(nm, Lt)
    lo.location = Vector(loc) * k
    sc.collection.objects.link(lo)
    lo.rotation_euler = (-lo.location + Vector((0, 0, 0.9 * k))).to_track_quat('-Z', 'Y').to_euler()
cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam'))
sc.collection.objects.link(cam)
sc.camera = cam
cam.data.lens = 50
for a in [int(v) for v in flag('--views', '330,0,90,180').split(',')]:
    t = math.radians(a)
    d = Vector((math.sin(t), -math.cos(t), 0.12))
    aim = Vector((0, 0, H * 0.52))
    cam.location = aim + d.normalized() * (H * float(flag('--dist', 1.55)))
    cam.rotation_euler = (aim - cam.location).to_track_quat('-Z', 'Y').to_euler()
    sc.render.filepath = os.path.join(out, 'view-%03d.png' % a)
    bpy.ops.render.render(write_still=True)
bpy.ops.file.pack_all()
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(os.path.abspath(out), 'carved.blend'))
