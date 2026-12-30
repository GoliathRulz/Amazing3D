import sys
import os
import json
import math
import bpy
import bmesh
import numpy as np
from mathutils import Vector, Matrix
from mathutils import Euler as _Eu
import colorsys
from mathutils import Matrix as _Mx

argv = sys.argv[sys.argv.index('--') + 1 :]
src, spec_f, out, jout = argv[:4]
bpy.ops.wm.open_mainfile(filepath=os.path.abspath(src))
S = json.load(open(spec_f))
sc = bpy.context.scene
body = sc.objects['body']
MACHINE_MATS = ('metal', 'wood', 'rock', 'cloth', 'hide')
_tro = [
    Sh_['name']
    for Sh_ in S.get('shapes', [])
    if str(Sh_.get('name', '')).lower().startswith(('trophy', 'skull_trophy'))
]
if len(_tro) >= 3:
    raise SystemExit(
        'creature: S1135 a trophy built of %d ellipsoid shapes (%s): sculpt it as a "mesh" prop part with its sockets and holes cut (L925)'
        % (len(_tro), ', '.join(_tro[:4]))
    )
if S.get('machine'):
    sc['machine'] = 1
    bare_ = []

    def _has_mat(d_, up_=None):
        t_ = d_.get('tex', (up_ or {}).get('tex'))
        return (
            t_ in MACHINE_MATS
            or d_.get('emit')
            or (up_ or {}).get('emit')
            or d_.get('alpha')
            or d_.get('paint')
            or (up_ or {}).get('paint')
        )

    for Pr_ in S.get('props', []):
        for i_, Pt_ in enumerate(Pr_.get('parts', [])):
            if not _has_mat(Pt_, Pr_):
                bare_.append('prop %s part %d (%s)' % (Pr_.get('name'), i_, Pt_.get('type')))
    for Sh_ in S.get('shapes', []):
        if not _has_mat(Sh_):
            bare_.append('shape %s' % Sh_.get('name'))
    if bare_:
        raise SystemExit(
            'creature: a machine part has no material (L290: metal, wood, rock, cloth or hide): ' + '; '.join(bare_)
        )


def mirror_name(n):
    return n[:-2] + '.R' if n.endswith('.L') else n


PM_ = (
    body.data.materials[0]
    if body.data.materials and body.data.materials[0] and body.data.materials[0].name.startswith('painted')
    else None
)
VIS_ = [a.name for a in body.data.attributes if a.name.startswith('vis_')]
PF_ = S.get('paint_flat') or []
if PF_ and PM_ is not None:
    _srgb2 = lambda c: (
        [((v / 255) / 12.92 if v / 255 <= 0.04045 else ((v / 255 + 0.055) / 1.055) ** 2.4) for v in c] + [1]
    )
    nt_ = PM_.node_tree
    N_ = nt_.nodes
    Lk_ = nt_.links
    bs_ = next(n for n in N_ if n.type == 'BSDF_PRINCIPLED')
    pa_ = N_.new('ShaderNodeAttribute')
    pa_.attribute_name = 'paint_at'
    for F_ in PF_:
        src_ = bs_.inputs['Base Color'].links[0].from_socket
        sub_ = N_.new('ShaderNodeVectorMath')
        sub_.operation = 'SUBTRACT'
        Lk_.new(pa_.outputs['Vector'], sub_.inputs[0])
        sub_.inputs[1].default_value = list(map(float, F_['c']))
        dv_ = N_.new('ShaderNodeVectorMath')
        dv_.operation = 'DIVIDE'
        Lk_.new(sub_.outputs['Vector'], dv_.inputs[0])
        dv_.inputs[1].default_value = list(map(float, F_['r']))
        dt_ = N_.new('ShaderNodeVectorMath')
        dt_.operation = 'DOT_PRODUCT'
        Lk_.new(dv_.outputs['Vector'], dt_.inputs[0])
        Lk_.new(dv_.outputs['Vector'], dt_.inputs[1])
        mr_ = N_.new('ShaderNodeMapRange')
        mr_.inputs['From Min'].default_value = float(F_.get('edge', 0.7))
        mr_.inputs['From Max'].default_value = 1.0
        mr_.inputs['To Min'].default_value = 1.0
        mr_.inputs['To Max'].default_value = 0.0
        Lk_.new(dt_.outputs['Value'], mr_.inputs['Value'])
        fac_ = mr_.outputs['Result']
        if F_.get('n'):
            gp_ = N_.new('ShaderNodeNewGeometry')
            sb2_ = N_.new('ShaderNodeVectorMath')
            sb2_.operation = 'SUBTRACT'
            Lk_.new(gp_.outputs['Position'], sb2_.inputs[0])
            sb2_.inputs[1].default_value = list(map(float, F_.get('nc', F_['c'])))
            dn_ = N_.new('ShaderNodeVectorMath')
            dn_.operation = 'DOT_PRODUCT'
            Lk_.new(sb2_.outputs['Vector'], dn_.inputs[0])
            dn_.inputs[1].default_value = list(map(float, F_['n']))
            st_ = N_.new('ShaderNodeMapRange')
            st_.inputs['From Min'].default_value = float(F_.get('d', 0.0))
            st_.inputs['From Max'].default_value = float(F_.get('d', 0.0)) + float(F_.get('soft', 0.002))
            Lk_.new(dn_.outputs['Value'], st_.inputs['Value'])
            ml_ = N_.new('ShaderNodeMath')
            ml_.operation = 'MULTIPLY'
            Lk_.new(fac_, ml_.inputs[0])
            Lk_.new(st_.outputs['Result'], ml_.inputs[1])
            fac_ = ml_.outputs['Value']
        mx_ = N_.new('ShaderNodeMix')
        mx_.data_type = 'RGBA'
        Lk_.new(fac_, mx_.inputs['Factor'])
        Lk_.new(src_, mx_.inputs[6])
        mx_.inputs[7].default_value = _srgb2(F_['color'])
        if F_.get('grain'):
            g_ = float(F_['grain'])
            sc_ = float(F_.get('grain_scale', 900.0))
            gs_ = N_.new('ShaderNodeVectorMath')
            gs_.operation = 'MULTIPLY'
            Lk_.new(pa_.outputs['Vector'], gs_.inputs[0])
            gs_.inputs[1].default_value = [sc_, sc_, sc_ / 8]
            gn_ = N_.new('ShaderNodeTexNoise')
            gn_.inputs['Scale'].default_value = 1.0
            gn_.inputs['Detail'].default_value = 6.0
            Lk_.new(gs_.outputs['Vector'], gn_.inputs['Vector'])
            gm_ = N_.new('ShaderNodeMix')
            gm_.data_type = 'RGBA'
            Lk_.new(gn_.outputs['Fac'], gm_.inputs['Factor'])
            gm_.inputs[6].default_value = _srgb2([v * (1 - g_) for v in F_['color']])
            gm_.inputs[7].default_value = _srgb2([min(255, v * (1 + g_)) for v in F_['color']])
            Lk_.new(gm_.outputs[2], mx_.inputs[7])
        if F_.get(
            'mottle'
        ):
            nz_ = N_.new('ShaderNodeTexNoise')
            nz_.inputs['Scale'].default_value = float(F_.get('mottle_scale', 60.0))
            nz_.inputs['Detail'].default_value = 4.0
            Lk_.new(pa_.outputs['Vector'], nz_.inputs['Vector'])
            mm_ = N_.new('ShaderNodeMapRange')
            mm_.inputs['From Min'].default_value = 0.3
            mm_.inputs['From Max'].default_value = 0.7
            mm_.inputs['To Min'].default_value = 1.0 - float(F_['mottle'])
            mm_.inputs['To Max'].default_value = 1.0 + float(F_['mottle'])
            Lk_.new(nz_.outputs['Fac'], mm_.inputs['Value'])
            sc_ = N_.new('ShaderNodeVectorMath')
            sc_.operation = 'SCALE'
            sc_.inputs[0].default_value = _srgb2(F_['color'])[:3]
            Lk_.new(mm_.outputs['Result'], sc_.inputs['Scale'])
            Lk_.new(sc_.outputs['Vector'], mx_.inputs[7])
        for k_ in ('Base Color', 'Emission Color'):
            for l_ in list(bs_.inputs[k_].links):
                Lk_.remove(l_)
            if k_ == 'Base Color' or bs_.inputs[k_].links is not None:
                Lk_.new(mx_.outputs[2], bs_.inputs[k_])
    print('creature: %d places painted plain' % len(PF_))
    _me = body.data
    if 'paint_at' in _me.attributes and _me.attributes['paint_at'].domain == 'POINT':
        _pa = np.zeros(len(_me.vertices) * 3)
        _me.attributes['paint_at'].data.foreach_get('vector', _pa)
        _pa = _pa.reshape(-1, 3)
        for F_ in PF_:
            _q = (_pa - np.array(F_['c'], float)) / np.array(F_['r'], float)
            _n = int(((_q * _q).sum(1) <= 1).sum())
            if _n == 0:
                raise SystemExit(
                    "creature: paint_flat at %s holds none of the body (L887): give it in the carve's metres from before the swells (paint_at), not the swollen model's"
                    % (F_['c'],)
                )
    for F_ in PF_:
        if F_.get('eye_ok'):
            continue
        for Sh in S.get('shapes', []):
            if not (Sh.get('socket') and 'c' in Sh):
                continue
            _er = max(map(float, Sh['r'])) if isinstance(Sh.get('r'), (list, tuple)) else float(Sh.get('r', 0.02))
            _d = float(np.linalg.norm(np.array(F_['c'], float) - np.array(Sh['c'], float))) - max(map(float, F_['r']))
            if _d < 3 * _er:
                raise SystemExit(
                    'creature: paint_flat at %s lies by the eye %s and paints its skin plain (L914): use paint_shift to keep the texture there, or add "eye_ok": true if it covers a doubled painted eye'
                    % (F_['c'], Sh.get('name'))
                )
CK_ = S.get('crackle')
if CK_ and PM_ is not None:
    _srgb = lambda c: (
        [((v / 255) / 12.92 if v / 255 <= 0.04045 else ((v / 255 + 0.055) / 1.055) ** 2.4) for v in c] + [1]
    )
    nt_ = PM_.node_tree
    N_ = nt_.nodes
    Lk_ = nt_.links
    bs_ = next(n for n in N_ if n.type == 'BSDF_PRINCIPLED')
    src_ = bs_.inputs['Base Color'].links[0].from_socket

    def _vm(op, a, b=None, sc=None):
        n_ = N_.new('ShaderNodeVectorMath')
        n_.operation = op
        for i_, v_ in enumerate((a, b)):
            if v_ is None:
                continue
            if isinstance(v_, (list, tuple)):
                n_.inputs[i_].default_value = v_
            else:
                Lk_.new(v_, n_.inputs[i_])
        if sc is not None:
            n_.inputs['Scale'].default_value = sc
        return n_.outputs['Value' if op in ('DOT_PRODUCT', 'LENGTH') else 'Vector']

    def _m(op, a, b):
        n_ = N_.new('ShaderNodeMath')
        n_.operation = op
        n_.use_clamp = op in ('MAXIMUM',)
        for i_, v_ in enumerate((a, b)):
            if isinstance(v_, (int, float)):
                n_.inputs[i_].default_value = v_
            else:
                Lk_.new(v_, n_.inputs[i_])
        return n_.outputs[0]

    ra_ = N_.new('ShaderNodeAttribute')
    ra_.attribute_name = 'rest'
    pa_ = N_.new('ShaderNodeAttribute')
    pa_.attribute_name = 'paint_at'
    msk_ = None
    for W_ in CK_.get('where', []):
        q_ = _vm('DIVIDE', _vm('SUBTRACT', pa_.outputs['Vector'], list(map(float, W_['c']))), list(map(float, W_['r'])))
        d2_ = _vm('DOT_PRODUCT', q_, q_)
        mr_ = N_.new('ShaderNodeMapRange')
        mr_.inputs['From Min'].default_value = 0.8
        mr_.inputs['From Max'].default_value = 1.0
        mr_.inputs['To Min'].default_value = 1.0
        mr_.inputs['To Max'].default_value = 0.0
        Lk_.new(d2_, mr_.inputs['Value'])
        msk_ = mr_.outputs['Result'] if msk_ is None else _m('MAXIMUM', msk_, mr_.outputs['Result'])
    scl_ = float(CK_.get('scale', 8.0))
    nz_ = N_.new('ShaderNodeTexNoise')
    nz_.inputs['Scale'].default_value = scl_ * 1.3
    nz_.inputs['Detail'].default_value = 4.0
    Lk_.new(ra_.outputs['Vector'], nz_.inputs['Vector'])
    wp_ = _vm('ADD', ra_.outputs['Vector'], _vm('SCALE', nz_.outputs['Color'], sc=0.6 / scl_))
    vo_ = N_.new('ShaderNodeTexVoronoi')
    vo_.feature = 'DISTANCE_TO_EDGE'
    vo_.inputs['Scale'].default_value = scl_
    Lk_.new(wp_, vo_.inputs['Vector'])
    ln_ = N_.new('ShaderNodeMapRange')
    ln_.inputs['From Min'].default_value = 0.0
    ln_.inputs['From Max'].default_value = float(CK_.get('width', 0.04))
    ln_.inputs['To Min'].default_value = 1.0
    ln_.inputs['To Max'].default_value = 0.0
    Lk_.new(vo_.outputs['Distance'], ln_.inputs['Value'])
    mc_ = N_.new('ShaderNodeMix')
    mc_.data_type = 'RGBA'
    Lk_.new(ln_.outputs['Result'], mc_.inputs['Factor'])
    mc_.inputs[6].default_value = _srgb(CK_.get('base', [40, 40, 38]))
    mc_.inputs[7].default_value = _srgb(CK_.get('line', [236, 206, 96]))
    if CK_.get('keep_sat') is not None:
        hs_ = N_.new('ShaderNodeSeparateColor')
        hs_.mode = 'HSV'
        Lk_.new(src_, hs_.inputs[0])
        ks_ = N_.new('ShaderNodeMapRange')
        ks_.inputs['From Min'].default_value = float(CK_['keep_sat']) - 0.08
        ks_.inputs['From Max'].default_value = float(CK_['keep_sat'])
        ks_.inputs['To Min'].default_value = 1.0
        ks_.inputs['To Max'].default_value = 0.0
        Lk_.new(hs_.outputs[1], ks_.inputs['Value'])
        msk_ = _m('MULTIPLY', msk_, ks_.outputs['Result'])
    mm_ = N_.new('ShaderNodeMix')
    mm_.data_type = 'RGBA'
    Lk_.new(msk_, mm_.inputs['Factor'])
    Lk_.new(src_, mm_.inputs[6])
    Lk_.new(mc_.outputs[2], mm_.inputs[7])
    for k_ in ('Base Color', 'Emission Color'):
        for l_ in list(bs_.inputs[k_].links):
            Lk_.remove(l_)
        Lk_.new(mm_.outputs[2], bs_.inputs[k_])
    print('creature: crackle drawn in %d places' % len(CK_.get('where', [])))


def paint_part(o, spec_, mid=None, keep=0.5):
    if PM_ is None or not spec_.get('paint', True):
        return False
    me_ = o.data
    n_ = len(me_.vertices)
    Pp = np.zeros(n_ * 3)
    me_.vertices.foreach_get('co', Pp)
    if 'rest' not in me_.attributes:
        me_.attributes.new('rest', 'FLOAT_VECTOR', 'POINT').data.foreach_set('vector', Pp)
    if mid is not None:
        Pp = (
            np.asarray(mid, float).reshape(-1, 3) + keep * (Pp.reshape(-1, 3) - np.asarray(mid, float).reshape(-1, 3))
        ).ravel()
    me_.attributes.new('paint_at', 'FLOAT_VECTOR', 'POINT').data.foreach_set('vector', Pp)
    if spec_.get('paint') == 'views':
        Nn_ = np.zeros(n_ * 3)
        me_.vertices.foreach_get('normal', Nn_)
        me_.attributes.new('paint_n', 'FLOAT_VECTOR', 'POINT').data.foreach_set('vector', Nn_)
        PV_ = spec_.get('paint_views')
        for vn_ in VIS_:
            me_.attributes.new(vn_, 'FLOAT', 'POINT').data.foreach_set(
                'value', np.ones(n_) if PV_ is None or int(vn_[4:]) in [int(v) for v in PV_] else np.zeros(n_)
            )
    elif spec_.get('paint') == 'side':
        Pq_ = Pp.reshape(-1, 3)
        Nn_ = np.zeros((n_, 3))
        Nn_[:, 0] = np.where(Pq_[:, 0] >= 0, 1.0, -1.0)
        me_.attributes.new('paint_n', 'FLOAT_VECTOR', 'POINT').data.foreach_set('vector', Nn_.ravel())
        for vn_ in VIS_:
            me_.attributes.new(vn_, 'FLOAT', 'POINT').data.foreach_set('value', np.ones(n_))
    else:
        me_.attributes.new('paint_n', 'FLOAT_VECTOR', 'POINT').data.foreach_set('vector', np.tile([0.0, -1.0, 0.0], n_))
        for vn_ in VIS_:
            me_.attributes.new(vn_, 'FLOAT', 'POINT').data.foreach_set(
                'value', np.full(n_, 1.0 if vn_ == 'vis_0' else 0.0)
            )
    me_.materials.append(PM_)
    return True


if 'rough' in S:
    sc['body_rough'] = float(S['rough'])
if 'body_metal' in S:
    sc['body_metal'] = float(S['body_metal'])
if 'body_mottle' in S:
    sc['body_mottle'] = float(S['body_mottle'])
    sc['body_mottle_scale'] = float(S.get('body_mottle_scale', 9.0))
if S.get('body_grain'):
    sc['body_grain'] = 1
if 'body_metal_grey' in S:
    sc['body_metal_grey'] = [
        float(v) for v in S['body_metal_grey']
    ]
if 'body_iron' in S:
    sc['body_iron'] = [float(v) for v in S['body_iron']]
elif S.get('machine') and not S.get('body_metal_why'):
    sys.exit(
        'creature: L927: a machine needs "body_metal" (0.5 to 0.8 for iron, 0 for a wood or stone machine) or "body_metal_why"'
    )
J = {}
parent = {}
skip = []
for b in S.get('bones', []):
    J[b['name']] = [b['head'], b['tail']]
    if b.get('skin') is False:
        skip.append(b['name'])
    if b.get('parent'):
        parent[b['name']] = b['parent']
    if b['name'].endswith('.L'):
        J[mirror_name(b['name'])] = [[-b['head'][0]] + b['head'][1:], [-b['tail'][0]] + b['tail'][1:]]
        if b.get('parent'):
            parent[mirror_name(b['name'])] = mirror_name(b['parent'])
        if b.get('skin') is False:
            skip.append(mirror_name(b['name']))


def curve(pts, n):
    """a Catmull-Rom curve through the points, n samples, with the share along it of each sample"""
    P = np.array(pts, float)
    P = np.vstack([2 * P[0] - P[1], P, 2 * P[-1] - P[-2]])
    out_ = []
    for i in range(1, len(P) - 2):
        for t in np.linspace(0, 1, 24, endpoint=False):
            p0, p1, p2, p3 = P[i - 1 : i + 3]
            out_.append(
                0.5
                * (
                    2 * p1
                    + (-p0 + p2) * t
                    + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t
                    + (-p0 + 3 * p1 - 3 * p2 + p3) * t**3
                )
            )
    out_.append(P[-2])
    C = np.array(out_)
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(C, axis=0), axis=1))]
    s /= s[-1]
    u = np.linspace(0, 1, n)
    return np.array([np.interp(u, s, C[:, k]) for k in range(3)]).T, u


def srgb(c):
    return [((v / 255) / 12.92 if v / 255 <= 0.04045 else ((v / 255 + 0.055) / 1.055) ** 2.4) for v in c] + [1]


TEX_DEFAULT = S.get('tex', 'grain')
TEX_SCALE = float(S.get('tex_scale', 1.0))


def surface_tex(m, rgb, kind):
    nt = m.node_tree
    N = nt.nodes
    Lk = nt.links
    bs = N['Principled BSDF']
    tc = N.new('ShaderNodeTexCoord')
    P = tc.outputs['Object']
    if TEX_SCALE != 1.0:
        mp_ = N.new('ShaderNodeMapping')
        mp_.inputs['Scale'].default_value = (TEX_SCALE,) * 3
        Lk.new(P, mp_.inputs['Vector'])
        P = mp_.outputs['Vector']

    def noise(sc_, det=6.0, rough_=0.6, src=None):
        n_ = N.new('ShaderNodeTexNoise')
        n_.inputs['Scale'].default_value = sc_
        n_.inputs['Detail'].default_value = det
        n_.inputs['Roughness'].default_value = rough_
        Lk.new(src or P, n_.inputs['Vector'])
        return n_.outputs['Fac']

    def ramp(fac, a, b, lo=(0.35, 0.65)):
        r_ = N.new('ShaderNodeMapRange')
        r_.inputs['From Min'].default_value = lo[0]
        r_.inputs['From Max'].default_value = lo[1]
        r_.inputs['To Min'].default_value = a
        r_.inputs['To Max'].default_value = b
        Lk.new(fac, r_.inputs['Value'])
        return r_.outputs['Result']

    def mul(a, b):
        x_ = N.new('ShaderNodeMath')
        x_.operation = 'MULTIPLY'
        x_.use_clamp = False
        for i_, v_ in enumerate((a, b)):
            if isinstance(v_, float):
                x_.inputs[i_].default_value = v_
            else:
                Lk.new(v_, x_.inputs[i_])
        return x_.outputs[0]

    if kind == 'eye':
        k = ramp(noise(14.0, 3.0), 0.9, 1.05)
    elif kind == 'bone':
        k = mul(
            ramp(noise(4.0, 2.0), 0.8, 1.08), ramp(noise(16.0, 2.0), 0.86, 1.08)
        )
    else:
        k = mul(ramp(noise(9.0), 0.8, 1.15), ramp(noise(2.2, 3.0), 0.72, 1.05))
    if kind == 'metal':
        mp = N.new('ShaderNodeMapping')
        mp.inputs['Scale'].default_value = (1.0, 1.0, 14.0)
        Lk.new(P, mp.inputs['Vector'])
        k = mul(k, ramp(noise(30.0, 2.0, 0.5, mp.outputs['Vector']), 0.96, 1.22, (0.55, 0.75)))
        k = mul(k, ramp(noise(60.0, 2.0), 0.9, 1.0, (0.6, 0.75)))
    elif kind == 'rock':
        vo = N.new('ShaderNodeTexVoronoi')
        vo.feature = 'DISTANCE_TO_EDGE'
        vo.inputs['Scale'].default_value = 7.0
        Lk.new(P, vo.inputs['Vector'])
        k = mul(k, ramp(vo.outputs['Distance'], 0.45, 1.0, (0.0, 0.05)))
    elif kind == 'wood':
        wv = N.new('ShaderNodeTexWave')
        wv.inputs['Scale'].default_value = 3.0
        wv.inputs['Distortion'].default_value = 6.0
        Lk.new(P, wv.inputs['Vector'])
        k = mul(k, ramp(wv.outputs['Fac'], 0.75, 1.1, (0.0, 1.0)))
    elif kind in ('cloth', 'hide'):
        k = mul(k, ramp(noise(140.0 if kind == 'cloth' else 80.0, 1.0), 0.85, 1.08))
    mx = N.new('ShaderNodeMix')
    mx.data_type = 'RGBA'
    mx.blend_type = 'MULTIPLY'
    mx.inputs['Factor'].default_value = 1.0
    mx.inputs[6].default_value = srgb(rgb)
    cc = N.new('ShaderNodeCombineColor')
    [Lk.new(k, cc.inputs[i_]) for i_ in range(3)]
    Lk.new(cc.outputs['Color'], mx.inputs[7])
    Lk.new(mx.outputs[2], bs.inputs['Base Color'])
    m.name = 'painted_tex_' + m.name
    if kind == 'metal':
        m['tex_kind'] = 'metal'
        bs.inputs['Metallic'].default_value = 0.9


def mat(name, rgb, rough=0.5, emit=None, coat=0.2, alpha=None, tex=None, glowtex=False):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bs = m.node_tree.nodes['Principled BSDF']
    bs.inputs['Base Color'].default_value = srgb(rgb)
    bs.inputs['Roughness'].default_value = rough
    tex = TEX_DEFAULT if tex is None else tex
    if tex and (not emit or glowtex) and (alpha is None or alpha >= 1):
        surface_tex(m, rgb, tex)
    bs.inputs[
        'Coat Weight'
    ].default_value = coat
    if emit:
        bs.inputs['Emission Color'].default_value = srgb(emit)
        bs.inputs['Emission Strength'].default_value = 1.5
    if (
        alpha is not None and alpha < 1
    ):
        bs.inputs['Alpha'].default_value = alpha
        bs.inputs['Coat Weight'].default_value = 1.0
        bs.inputs['Coat Roughness'].default_value = 0.05
        if hasattr(m, 'surface_render_method'):
            m.surface_render_method = 'BLENDED'
        if hasattr(m, 'blend_method'):
            m.blend_method = 'BLEND'
        m.use_backface_culling = False
    return m


limbs = []
for L in S.get('limbs', []):
    limbs.append(L)
    if L.get('mirror', True):
        M = dict(L)
        M['pts'] = [[-p[0]] + list(p[1:]) for p in L['pts']]
        M['side'] = 'R'
        if L.get('names'):
            M['names'] = [n[:-2] + '.R' if n.endswith('.L') else n for n in L['names']]
        limbs.append(M)
    L.setdefault('side', 'L' if L.get('mirror', True) else '')

HANDS_ = []
WELDTO_ = []


def _unit(v):
    v = np.asarray(v, float)
    return v / max(float(np.linalg.norm(v)), 1e-9)


def _perp(v, d):
    return _unit(np.asarray(v, float) - d * float(np.dot(v, d)))


def _toward(v, n, deg):
    n_ = _perp(n, v)
    a_ = math.radians(deg)
    return _unit(v * math.cos(a_) + n_ * math.sin(a_))


_handed = {H['arm'] for H in S.get('hands', [])}
for L in S.get('limbs', []):
    if L['name'].lower().startswith(('arm', 'hold')) and L['name'] not in _handed and L.get('hand', True) is not False:
        raise SystemExit(
            'creature: limb %s is an arm with no hand (THE HAND RULE, L271): give it one in "hands", or "hand": false if the art shows none'
            % L['name']
        )
LEG_TILT = 5.0
for L in S.get('limbs', []):
    if not L['name'].lower().startswith('leg') or L.get('splay') or len(L['pts']) < 2:
        continue
    P_ = np.asarray(L['pts'], float)
    ln_ = float(sum(np.linalg.norm(P_[i + 1] - P_[i]) for i in range(len(P_) - 1)))
    for i in range(len(P_) - 1):
        dx_, dz_ = abs(P_[i + 1][0] - P_[i][0]), abs(P_[i + 1][2] - P_[i][2])
        if dz_ > dx_ and math.degrees(math.atan2(dx_, dz_)) > LEG_TILT:
            raise SystemExit(
                'creature: limb %s leans %.1f degrees out from plumb between points %d and %d, seen from the front: legs stand straight up and down (STRAIGHT LEGS, L983, the owner 12-01: "their legs should be straight up and down"); put hip, knee and ankle on one upright line, or `"splay": "why"` for a sprawling crawler the art draws so'
                % (L['name'], math.degrees(math.atan2(dx_, dz_)), i, i + 1)
            )
    if len(P_) >= 3:
        a_, b_ = P_[0][[0, 2]], P_[-1][[0, 2]]
        for k_ in P_[1:-1]:
            t_ = np.clip(np.dot(k_[[0, 2]] - a_, b_ - a_) / max(np.dot(b_ - a_, b_ - a_), 1e-9), 0, 1)
            off_ = abs(k_[0] - (a_ + t_ * (b_ - a_))[0])
            if off_ > 0.03 * ln_:
                raise SystemExit(
                    'creature: limb %s bows: its knee stands %.1f cm out of the hip-to-ankle line seen from the front (STRAIGHT LEGS, L983): set the knee on the line'
                    % (L['name'], 100 * off_)
                )
_PC = np.zeros(len(body.data.vertices) * 3)
body.data.vertices.foreach_get('co', _PC)
_PC = _PC.reshape(-1, 3)
for L in S.get('limbs', []):
    if not L['name'].lower().startswith('leg') or L.get('splay') or not L.get('carved') or len(L['pts']) < 2:
        continue
    P_ = np.asarray(L['pts'], float)
    sg_ = 1.0 if P_[:, 0].mean() >= 0 else -1.0
    z0_, z1_ = P_[0][2], P_[-1][2]
    mid_ = []
    for f_ in np.arange(0.15, 0.801, 0.05):
        z_ = z0_ + f_ * (z1_ - z0_)
        q_ = _PC[(np.abs(_PC[:, 2] - z_) < 0.01 * max(abs(z0_ - z1_), 0.2)) & (_PC[:, 0] * sg_ > 0.02 * abs(z0_ - z1_))]
        if len(q_) < 20:
            continue
        xs_ = np.sort(q_[:, 0])
        cut_ = np.nonzero(np.diff(xs_) > 0.03 * abs(z0_ - z1_))[0]
        lo_ = np.r_[0, cut_ + 1]
        hi_ = np.r_[cut_, len(xs_) - 1]
        xl_ = float(np.interp(z_, P_[::-1, 2], P_[::-1, 0]))
        k_ = int(
            np.argmin(
                [0 if xs_[a] <= xl_ <= xs_[b] else min(abs(xs_[a] - xl_), abs(xs_[b] - xl_)) for a, b in zip(lo_, hi_)]
            )
        )
        if min(abs(xs_[lo_[k_]]), abs(xs_[hi_[k_]])) < 0.02 * abs(z0_ - z1_):
            continue
        mid_.append(((xs_[lo_[k_]] + xs_[hi_[k_]]) / 2, z_))
    if len(mid_) >= 2 and abs(mid_[0][1] - mid_[-1][1]) >= 0.25 * abs(z0_ - z1_):
        mid_ = [mid_[0], mid_[-1]]
    else:
        print('creature: carved leg %s stands free over too little of its length to measure (L991)' % L['name'])
        mid_ = []
    if len(mid_) == 2:
        tl_ = math.degrees(math.atan2(abs(mid_[0][0] - mid_[1][0]), abs(mid_[0][1] - mid_[1][1])))
        if tl_ > LEG_TILT:
            raise SystemExit(
                'creature: carved leg %s: its flesh leans %.1f degrees from plumb seen from the front (STRAIGHT LEGS, L991): straighten the legs in the front and back sheets before the carve, or `"splay": "why"`'
                % (L['name'], tl_)
            )
        print('creature: carved leg %s stands %.1f degrees from plumb (L991)' % (L['name'], tl_))
_G = 0.01
_lo = _PC.min(0) - 0.05


def _grid(i, j):
    ij = np.floor((_PC[:, [i, j]] - _lo[[i, j]]) / _G).astype(int)
    g = np.zeros(tuple(ij.max(0) + 8), bool)
    g[ij[:, 0] + 2, ij[:, 1] + 2] = True
    for _ in range(2):
        g = g | np.roll(g, 1, 0) | np.roll(g, -1, 0) | np.roll(g, 1, 1) | np.roll(g, -1, 1)
    return g


_SF, _SS = (_grid(0, 2), _grid(1, 2)) if len(_PC) else (None, None)


def _sil_in(q):
    ok = True
    for g, (i, j) in ((_SF, (0, 2)), (_SS, (1, 2))):
        u = int(math.floor((q[i] - _lo[i]) / _G)) + 2
        w = int(math.floor((q[j] - _lo[j]) / _G)) + 2
        ok = ok and 0 <= u < g.shape[0] and 0 <= w < g.shape[1] and bool(g[u, w])
    return ok


def _sil_one(q, k):
    g, (i, j) = ((_SF, (0, 2)), (_SS, (1, 2)))[k]
    u = int(math.floor((q[i] - _lo[i]) / _G)) + 2
    w = int(math.floor((q[j] - _lo[j]) / _G)) + 2
    return 0 <= u < g.shape[0] and 0 <= w < g.shape[1] and bool(g[u, w])


for H in S.get('hands', []):
    A = next(L for L in limbs if L['name'] == H['arm'] and (L['side'] in ('L', '') or not L.get('mirror', True)))
    C0, _u = curve(A['pts'], 64)
    r0 = float(A['r'][-1])
    for sd in ('L', 'R') if A.get('mirror', True) else (A.get('side', ''),):
        sg = -1.0 if sd == 'R' and A.get('mirror', True) else 1.0
        Mx = np.array([sg, 1.0, 1.0])
        C = C0 * Mx
        W = C[-1] + np.array(H.get('wrist_off', [0, 0, 0]), float) * Mx
        d = _unit(np.array(H['dir'], float) * Mx) if 'dir' in H else _unit(C[-1] - C[-8])
        side_in = [-(np.sign(W[0]) or 1.0), 0.0, 0.0]
        pal = H.get('palm', 'in')
        n0 = (
            {'in': side_in, 'down': [0, 0, -1], 'up': [0, 0, 1], 'back': [0, 1, 0], 'front': [0, -1, 0]}[pal]
            if isinstance(pal, str)
            else np.array(pal, float) * Mx
        )
        n = np.array(n0, float) - d * float(d @ np.array(n0, float))
        if np.linalg.norm(n) < 0.2:
            n = np.cross(d, [0, 1.0, 0]) if abs(d[1]) < 0.9 else np.cross(d, [1.0, 0, 0])
        n = _unit(n)
        a = _unit(np.cross(d, n))
        tt = (
            np.array(H['thumb_to'], float) * Mx
            if 'thumb_to' in H
            else np.array([0, -1.0, 0] if pal == 'in' else side_in)
        )
        if (
            'thumb_to' not in H and pal != 'in'
        ):
            print(
                'creature.py: hand %s%s: palm %s with no thumb_to; the thumb went to the side toward the body. Check a lit hand close-up: the thumb belongs on the index edge (set thumb_to) (L842)'
                % (H.get('limb', ''), sd, pal)
            )
        if a @ tt < 0:
            a = -a
        Q = _PC - W
        t_ = Q @ d
        rad = np.linalg.norm(Q - np.outer(t_, d), axis=1)
        reg = (t_ > -0.1 * r0) & (t_ < float(H.get('reach', 4.0)) * r0) & (rad < float(H.get('cut_r', 1.6)) * r0)
        mitt = reg & (t_ > 0.15 * r0)
        sz = float(H.get('size', 1.0))
        if mitt.sum() > 50:
            HL = float(np.clip(np.percentile(t_[mitt], 97), 1.8 * r0, 4.2 * r0))
            pw = float(np.clip(2 * np.percentile(np.abs(Q[mitt] @ a), 95), 1.4 * r0, 3.2 * r0))
            pt = float(np.clip(2 * np.percentile(np.abs(Q[mitt] @ n), 95), 0.6 * r0, 2.0 * r0))
        else:
            HL, pw, pt = 2.6 * r0, 2.0 * r0, 0.9 * r0
        HL = float(H.get('len', HL)) * sz
        pw = float(H.get('width', pw)) * sz
        pt = float(H.get('thick', pt)) * sz
        cutm = reg & (t_ < HL + 0.3 * r0) if H.get('cut', True) else np.zeros(len(_PC), bool)
        lft_ = (
            (t_ > 0.3 * r0) & (t_ < HL) & (rad < 4.0 * r0) & ~cutm & (_PC[:, 2] < W[2])
            if H.get('cut', True)
            else np.zeros(len(_PC), bool)
        )
        if lft_.sum() > 150 and not H.get('left_ok'):
            raise SystemExit(
                'creature.py: hand %s%s: %d carved points of the old hand are left beside the built one (L934): set the arm\'s last point on the carved forearm\'s end, widen "cut_r" or "reach", or `"left_ok": "why"`'
                % (H.get('name', ''), sd, int(lft_.sum()))
            )
        HANDS_.append(dict(H=H, A=A, sd=sd, W=W, d=d, n=n, a=a, HL=HL, pw=pw, pt=pt, r0=r0, cut=cutm, src=_PC[mitt]))
        _hs = W[None, :] + np.outer(np.linspace(0.1, 0.95, 18) * HL, d)
        _in = np.array([_sil_in(q_) for q_ in _hs])
        _f = float(_in.mean())
        if os.environ.get('CR_HAND_DEBUG'):
            for q_ in _hs[::3]:
                print('  hand pt %s front %s side %s' % (np.round(q_, 2), _sil_one(q_, 0), _sil_one(q_, 1)))
        print(
            "creature: hand %s%s on %s sits %.0f%% inside the art's outline, front and side (S1131: 80%% at least)"
            % (H.get('name', ''), sd, A['name'], 100 * _f)
        )
        if _f < 0.8 and not H.get('off_outline'):
            raise SystemExit(
                "creature: hand %s%s on %s is %.0f%% inside the carve's front and side outlines (the art's hand is not where it was built, S1131, L541): set the arm's last point at the art's wrist from the overlays (tools/artmeasure.py), or `\"off_outline\": \"why\"` when the art's hand is hidden"
                % (H.get('name', ''), sd, A['name'], 100 * _f)
            )
        print(
            'creature: hand %s%s on %s: %.3f long, %.3f wide, %.3f thick, %d mitt points cut'
            % (H.get('name', ''), sd, A['name'], HL, pw, pt, cutm.sum())
        )

R = S.get('remove', {})
me = body.data
P_ = np.zeros(len(me.vertices) * 3)
me.vertices.foreach_get('co', P_)
P_ = P_.reshape(-1, 3)
cut = np.zeros(len(P_), bool)
if 'below' in R:
    cut |= P_[:, 2] < float(R['below'])
for bx in R.get('boxes', []):
    cut |= (
        (P_[:, 0] > bx[0])
        & (P_[:, 0] < bx[1])
        & (P_[:, 1] > bx[2])
        & (P_[:, 1] < bx[3])
        & (P_[:, 2] > bx[4])
        & (P_[:, 2] < bx[5])
    )
pad = float(R.get('limb_pad', 0.02))
for L in limbs:
    if L.get('carved') or L.get('cut') is False:
        continue
    C, u = curve(L['pts'], 80)
    rr = np.interp(u, np.linspace(0, 1, len(L['r'])), L['r'])
    for c_, r_ in zip(C, rr):
        cut |= np.linalg.norm(P_ - c_, axis=1) < r_ + pad
for hg in HANDS_:
    cut |= hg['cut']
inside = np.zeros(len(P_), bool)
for K in R.get('keep', []):
    q = (P_ - np.array(K['c'])) / np.array(K['r'])
    inside |= (q * q).sum(1) <= 1
cut &= ~inside
if R.get('outside_keep'):
    cut |= ~inside
print('creature: %d carved points cut away for the limbs' % cut.sum())
if cut.any():
    kept = np.nonzero(~cut)[0]
    PA0 = {}
    from scipy.spatial import cKDTree

    for nm in ('paint_at', 'paint_n'):
        if nm in me.attributes and me.attributes[nm].domain == 'POINT':
            A_ = np.zeros(len(me.vertices) * 3)
            me.attributes[nm].data.foreach_get('vector', A_)
            PA0[nm] = A_.reshape(-1, 3)[kept]
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.verts.ensure_lookup_table()
    bmesh.ops.delete(bm, geom=[bm.verts[i] for i in np.nonzero(cut)[0]], context='VERTS')
    bm.verts.ensure_lookup_table()
    seen = set()
    pieces = []
    for v in bm.verts:
        if v.index in seen:
            continue
        st = [v]
        comp = []
        seen.add(v.index)
        while st:
            a = st.pop()
            comp.append(a)
            for e_ in a.link_edges:
                o_ = e_.other_vert(a)
                if o_.index not in seen:
                    seen.add(o_.index)
                    st.append(o_)
        pieces.append(comp)
    pieces.sort(key=len)
    if not pieces:
        raise SystemExit('creature: the cut left no body (every carved point was cut away)')
    keep_ = float(R.get('pieces', 0.2)) * len(pieces[-1])
    for comp in pieces[:-1]:
        if len(comp) < keep_:
            bmesh.ops.delete(bm, geom=comp, context='VERTS')
    rim = [e_ for e_ in bm.edges if e_.is_boundary]
    made = bmesh.ops.holes_fill(bm, edges=rim, sides=0)['faces']
    cap = bmesh.ops.triangulate(bm, faces=made)['faces']
    sub = bmesh.ops.subdivide_edges(bm, edges=list({e_ for f_ in cap for e_ in f_.edges}), cuts=2, use_grid_fill=True)
    capv = {v for f_ in cap if f_.is_valid for v in f_.verts} | {
        g for g in sub['geom_inner'] if isinstance(g, bmesh.types.BMVert)
    }
    rimv = {v for e_ in rim if e_.is_valid for v in e_.verts}
    inner = [v for v in capv if v.is_valid and v not in rimv]
    for _ in range(30):
        bmesh.ops.smooth_vert(bm, verts=inner, factor=0.8, use_axis_x=True, use_axis_y=True, use_axis_z=True)
    rc = np.array([v.co[:] for v in rimv if v.is_valid])
    if len(rc):
        from scipy.spatial import cKDTree

        tr = cKDTree(rc)
        band = [v for v in bm.verts if tr.query(v.co[:])[0] < 0.02]
        for _ in range(15):
            bmesh.ops.smooth_vert(bm, verts=band, factor=0.5, use_axis_x=True, use_axis_y=True, use_axis_z=True)
    bm.to_mesh(me)
    bm.free()
    me.update()
    from scipy.spatial import cKDTree

    Q = np.zeros(len(me.vertices) * 3)
    me.vertices.foreach_get('co', Q)
    Q = Q.reshape(-1, 3)
    old = P_[kept]
    tr = cKDTree(old)
    d_, j_ = tr.query(Q)
    gone = np.zeros(len(kept), bool)
    if 'paint_at' in PA0:
        _, ip_ = cKDTree(P_).query(PA0['paint_at'])
        gone = cut[ip_]
    ok_ = np.nonzero(~gone)[0]
    _, jo = cKDTree(old[ok_]).query(Q)
    jo = ok_[jo]
    redo = (d_ > 1e-6) | gone[j_]
    if gone.any():
        print('creature: %d points painted from a cut part are painted from the body instead' % redo.sum())
    for nm in ('paint_at', 'paint_n', 'rest'):
        if nm in me.attributes and me.attributes[nm].domain == 'POINT':
            A_ = np.zeros(len(me.vertices) * 3)
            me.attributes[nm].data.foreach_get('vector', A_)
            A_ = A_.reshape(-1, 3)
            new_ = d_ > 1e-6
            if nm == 'rest':
                A_[new_] = Q[new_]
            elif nm in PA0:
                A_[redo] = PA0[nm][jo[redo]]
            else:
                A_[new_] = old[j_[new_]]
            me.attributes[nm].data.foreach_set('vector', A_.ravel())

if HANDS_:
    from mathutils.bvhtree import BVHTree as _BTh

    _dg = bpy.context.evaluated_depsgraph_get()
    _bv = _BTh.FromObject(body, _dg)

    def _par(q):
        odd = 0
        for dv in ((0, 0, 1), (0, 0, -1), (1, 0, 0)):
            o = Vector(q)
            d = Vector(dv)
            c = 0
            for _i in range(64):
                h = _bv.ray_cast(o, d)
                if h[0] is None:
                    break
                c += 1
                o = h[0] + d * 1e-4
            odd += c % 2
        return odd >= 2

    for hg in HANDS_:
        H = hg['H']
        _ts = np.linspace(0.1, 0.95, 12) * hg['HL']
        _n = 0
        _k = 0
        for t_ in _ts:
            for o_ in (0.0, 0.4, -0.4):
                q_ = hg['W'] + hg['d'] * t_ + hg['a'] * o_ * hg['pw']
                hit = _bv.find_nearest(Vector(q_))
                if hit[0] is None:
                    continue
                _n += 1
                _k += int((np.asarray(q_) - np.asarray(hit[0])) @ np.asarray(hit[1]) < -0.005 and _par(q_))
        _f = _k / max(_n, 1)
        print(
            'creature: hand %s%s on %s is %.0f%% inside the body (S1131: a fifth at most)'
            % (H.get('name', ''), hg['sd'], hg['A']['name'], 100 * _f)
        )
        if _f > 0.2 and not H.get('in_body'):
            raise SystemExit(
                'creature: hand %s%s on %s is %.0f%% inside the body (no hand in the body, S1131, L542): move the arm\'s last point out to the art\'s wrist, or `"in_body": "why"` when the art buries it'
                % (H.get('name', ''), hg['sd'], hg['A']['name'], 100 * _f)
            )

CP_ = S.get('cap')
if CP_:
    bm = bmesh.new()
    bm.from_mesh(body.data)
    seen_ = set()
    loops_ = []
    for e_ in bm.edges:
        if not e_.is_boundary or e_.index in seen_:
            continue
        st_ = [e_]
        comp_ = []
        seen_.add(e_.index)
        while st_:
            a_ = st_.pop()
            comp_.append(a_)
            for v_ in a_.verts:
                for e2_ in v_.link_edges:
                    if e2_.is_boundary and e2_.index not in seen_:
                        seen_.add(e2_.index)
                        st_.append(e2_)
        zm_ = sum(v_.co.z for x_ in comp_ for v_ in x_.verts) / (2 * len(comp_))
        if ('above' in CP_ and zm_ > float(CP_['above'])) or ('below' in CP_ and zm_ < float(CP_['below'])):
            loops_.append((comp_, zm_))
    for comp_, zm_ in loops_:
        fs_ = bmesh.ops.holes_fill(bm, edges=comp_, sides=0)['faces']
        pk_ = bmesh.ops.poke(bm, faces=fs_)
        for v_ in pk_['verts']:
            nb_ = [e_.other_vert(v_) for e_ in v_.link_edges]
            if not nb_:
                continue
            for la_ in bm.verts.layers.float_vector.values():
                v_[la_] = Vector([sum(n_[la_][k] for n_ in nb_) / len(nb_) for k in range(3)])
            for la_ in bm.verts.layers.float.values():
                v_[la_] = sum(n_[la_] for n_ in nb_) / len(nb_)
        print('creature: cap closed an open loop of %d edges at z %.3f' % (len(comp_), zm_))
    bm.to_mesh(body.data)
    bm.free()
    body.data.update()

PRE_ = np.zeros(len(body.data.vertices) * 3)
body.data.vertices.foreach_get('co', PRE_)
PRE_ = PRE_.reshape(-1, 3)


def _swell(Sw):
    me = body.data
    if Sw.get('split'):
        c0_, r0_ = Vector(Sw['c']), Vector(Sw['r'])
        for _ in range(4):
            bm = bmesh.new()
            bm.from_mesh(me)
            ins_ = lambda v: sum(((v.co[k] - c0_[k]) / r0_[k]) ** 2 for k in range(3)) < 1.0
            long_ = [
                e_
                for e_ in bm.edges
                if e_.calc_length() > float(Sw['split']) and (ins_(e_.verts[0]) or ins_(e_.verts[1]))
            ]
            if long_:
                bmesh.ops.subdivide_edges(bm, edges=long_, cuts=1, use_grid_fill=True)
                bmesh.ops.triangulate(bm, faces=bm.faces[:])
            bm.to_mesh(me)
            bm.free()
            me.update()
            if not long_:
                break
    Ps_ = np.zeros(len(me.vertices) * 3)
    me.vertices.foreach_get('co', Ps_)
    Ps_ = Ps_.reshape(-1, 3)
    c_ = np.array(Sw['c'], float)
    q_ = np.sqrt((((Ps_ - c_) / np.array(Sw['r'], float)) ** 2).sum(1))
    t_ = np.clip(1.0 - q_, 0.0, 1.0)
    f_ = (t_ * t_ * (3 - 2 * t_))[:, None]
    if Sw.get('ease') == 'dome':
        f_ = np.clip(1.0 - q_ * q_, 0.0, 1.0)[:, None]
    sc_ = np.array(Sw.get('scale', [1, 1, 1]), float)
    mv_ = np.array(Sw.get('move', [0, 0, 0]), float)
    Ps_ = Ps_ + f_ * ((Ps_ - c_) * (sc_ - 1.0) + mv_)
    if Sw.get('onto'):
        oc_ = np.array(Sw['onto']['c'], float)
        or_ = np.array(Sw['onto']['r'], float)
        d_ = Ps_ - oc_
        k_ = 1.0 / np.maximum(np.sqrt(((d_ / or_) ** 2).sum(1)), 1e-9)
        Ps_ = Ps_ + f_ * (oc_ + d_ * k_[:, None] - Ps_)
    if (
        Sw.get('repaint') and 'paint_at' in me.attributes
    ):
        P0s_ = np.zeros(len(me.vertices) * 3)
        me.vertices.foreach_get('co', P0s_)
        A_ = np.zeros(len(me.vertices) * 3)
        me.attributes['paint_at'].data.foreach_get('vector', A_)
        A_ = A_.reshape(-1, 3) + (Ps_ - P0s_.reshape(-1, 3))
        me.attributes['paint_at'].data.foreach_set('vector', A_.ravel())
    me.vertices.foreach_set('co', Ps_.ravel())
    me.update()
    if Sw.get(
        'smooth'
    ):
        bm = bmesh.new()
        bm.from_mesh(me)
        bm.verts.ensure_lookup_table()
        vs_ = [bm.verts[i] for i in np.nonzero(f_[:, 0] > 0.05)[0]]
        for _ in range(int(Sw['smooth'])):
            bmesh.ops.smooth_vert(bm, verts=vs_, factor=0.5, use_axis_x=True, use_axis_y=True, use_axis_z=True)
        bm.to_mesh(me)
        bm.free()
        me.update()
    if Sw.get('shell'):
        sh_ = Sw['shell']
        ob_ = body
        cp_ = ob_.copy()
        cp_.data = me.copy()
        bpy.context.scene.collection.objects.link(cp_)
        for m_ in list(cp_.modifiers):
            cp_.modifiers.remove(m_)
        bmh_ = bmesh.new()
        bmh_.from_mesh(cp_.data)
        for _ in range(3):
            _nf = {f_ for e_ in bmh_.edges if not e_.is_manifold and not e_.is_boundary for f_ in e_.link_faces}
            if _nf:
                bmesh.ops.delete(bmh_, geom=list(_nf), context='FACES')
            _lv = [v_ for v_ in bmh_.verts if not v_.link_faces]
            if _lv:
                bmesh.ops.delete(bmh_, geom=_lv, context='VERTS')
            _be = [e_ for e_ in bmh_.edges if e_.is_boundary]
            if not _be:
                break
            bmesh.ops.holes_fill(bmh_, edges=_be, sides=0)
            _be = [e_ for e_ in bmh_.edges if e_.is_boundary]
            if _be:
                bmesh.ops.triangle_fill(
                    bmh_, use_beauty=True, use_dissolve=False, edges=_be
                )
        bmh_.to_mesh(cp_.data)
        bmh_.free()
        cp_.data.update()
        rm_ = cp_.modifiers.new('rm', 'REMESH')
        rm_.mode = 'VOXEL'
        rm_.voxel_size = float(sh_.get('voxel', 0.012))
        sm_ = cp_.modifiers.new('sm', 'LAPLACIANSMOOTH')
        sm_.iterations = int(sh_.get('smooth', 30))
        sm_.lambda_factor = 1.0
        sm_.use_volume_preserve = True
        dgs_ = bpy.context.evaluated_depsgraph_get()
        pxm_ = bpy.data.meshes.new_from_object(cp_.evaluated_get(dgs_))
        px_ = bpy.data.objects.new('shell_proxy', pxm_)
        bpy.context.scene.collection.objects.link(px_)
        px_.matrix_world = cp_.matrix_world
        cm_ = cp_.data
        bpy.data.objects.remove(cp_)
        bpy.data.meshes.remove(cm_)
        Pb_ = np.zeros(len(me.vertices) * 3)
        me.vertices.foreach_get('co', Pb_)
        Pb_ = Pb_.reshape(-1, 3)
        ws_ = np.clip((1.0 - q_) / 0.3, 0.0, 1.0)
        ws_ = ws_ * ws_ * (3 - 2 * ws_)
        vg_ = ob_.vertex_groups.new(name='shell_w')
        for i_ in np.nonzero(ws_ > 0.001)[0]:
            vg_.add([int(i_)], float(ws_[i_]), 'REPLACE')
        swm_ = ob_.modifiers.new('shell_sw', 'SHRINKWRAP')
        swm_.target = px_
        swm_.wrap_method = 'NEAREST_SURFACEPOINT'
        swm_.vertex_group = 'shell_w'
        bpy.ops.object.select_all(action='DESELECT')
        bpy.context.view_layer.objects.active = ob_
        bpy.ops.object.modifier_move_to_index(modifier='shell_sw', index=0)
        bpy.ops.object.modifier_apply(modifier='shell_sw')
        g_ = ob_.vertex_groups.get('shell_w')
        g_ and ob_.vertex_groups.remove(g_)
        bpy.data.objects.remove(px_)
        bpy.data.meshes.remove(pxm_)
        me = ob_.data
        Pa_ = np.zeros(len(me.vertices) * 3)
        me.vertices.foreach_get('co', Pa_)
        Pa_ = Pa_.reshape(-1, 3)
        dd_ = np.linalg.norm(Pa_ - Pb_, axis=1)
        print(
            'creature: shell (voxel %.3f, %d rounds) moved %d points, mean %.1f mm, most %.1f mm'
            % (
                float(sh_.get('voxel', 0.012)),
                int(sh_.get('smooth', 30)),
                int((ws_ > 0.001).sum()),
                1000 * float(dd_[ws_ > 0.001].mean()),
                1000 * float(dd_.max()),
            )
        )
        if float(dd_[ws_ > 0.001].mean()) > max(0.05, 0.25 * float(np.min(Sw['r']))):
            raise SystemExit(
                'creature: the shell at %s moved the skin %.0f mm on average: its remesh did not follow the body (L996)'
                % (Sw['c'], 1000 * float(dd_[ws_ > 0.001].mean()))
            )
        bm_ = bmesh.new()
        bm_.from_mesh(me)
        bm_.verts.ensure_lookup_table()
        n0_ = len(bm_.verts)
        bmesh.ops.remove_doubles(
            bm_, verts=[bm_.verts[i] for i in np.nonzero(ws_ > 0.001)[0]], dist=float(sh_.get('merge', 0.0015))
        )
        bmesh.ops.dissolve_degenerate(bm_, dist=1e-5, edges=bm_.edges[:])
        bmesh.ops.triangulate(bm_, faces=bm_.faces[:])
        lose_ = [v for v in bm_.verts if not v.link_faces]
        if lose_:
            bmesh.ops.delete(bm_, geom=lose_, context='VERTS')
        n1_ = len(bm_.verts)
        bm_.to_mesh(me)
        bm_.free()
        me.update()
        print('creature: shell merged %d points where a shelf closed on itself' % (n0_ - n1_))
    print(
        'creature: swell at %s moved %d points%s'
        % (Sw['c'], int((f_[:, 0] > 0).sum()), ' (after the conform)' if Sw.get('after') == 'conform' else '')
    )


for Sw in S.get('swell', []):
    if Sw.get('after') != 'conform':
        _swell(Sw)

CF_ = S.get('conform')
if CF_:
    from PIL import Image as _Im
    from scipy.ndimage import gaussian_filter1d as _g1

    cdir_ = CF_.get('carve') or next(
        (
            d_
            for d_ in (
                os.path.dirname(os.path.abspath(src)),
                os.path.join(os.path.dirname(os.path.abspath(src)), '..', 'carve'),
                os.path.join(os.path.dirname(os.path.abspath(spec_f)), 'carve'),
                os.path.dirname(os.path.abspath(spec_f)),
            )
            if os.path.exists(os.path.join(d_, 'proj.json'))
        ),
        None,
    )
    if not cdir_:
        raise SystemExit('creature: conform finds no proj.json (give "carve": folder)')
    PNT_ = np.zeros((len(body.data.vertices), 3))
    PNT_[:] = np.nan
    PJ_ = json.load(open(os.path.join(cdir_, 'proj.json')))
    Hc_ = float(PJ_['H'])
    me = body.data
    Pc_ = np.zeros(len(me.vertices) * 3)
    me.vertices.foreach_get('co', Pc_)
    Pc_ = Pc_.reshape(-1, 3)
    P0_ = Pc_.copy()
    lo_, hi_ = CF_.get('clamp', [0.6, 1.8])
    sg_ = float(CF_.get('sigma', 0.015))
    am_ = float(CF_.get('amount', 1.0))
    if CF_.get('height'):
        ht_ = CF_['height']
        zb0_, zb1_ = float(Pc_[:, 2].min()), float(Pc_[:, 2].max())
        zt0_, zt1_ = (
            (0.0, Hc_)
            if ht_ is True
            else (zb0_ if ht_[0] is None else float(ht_[0]), zb1_ if ht_[1] is None else float(ht_[1]))
        )
        Pc_[:, 2] = zt0_ + (Pc_[:, 2] - zb0_) * (zt1_ - zt0_) / max(zb1_ - zb0_, 1e-6)
        print('creature: conform height %.4f to %.4f m stood %.4f to %.4f m' % (zb0_, zb1_, zt0_, zt1_))
    MASKS_ = {}
    for vw_ in CF_.get('views', 'fs'):
        nm_ = {'f': 'front', 's': 'side', 'b': 'back'}[vw_]
        pj_ = PJ_[nm_]
        k_, c_, w_, h_ = pj_[:4]
        sgn_ = (pj_[4] if len(pj_) > 4 else 1) if vw_ == 's' else 1
        ax_ = 1 if vw_ == 's' else 0
        z0_, z1_ = CF_.get('side_z' if vw_ == 's' else 'z', CF_.get('z', [0.0, Hc_]))
        ap_ = (CF_.get('art') or {}).get(nm_)
        im_ = np.asarray(_Im.open(ap_ if ap_ else os.path.join(cdir_, nm_ + '.png')).convert('RGBA'))
        if (im_[..., 3] < 128).mean() > 0.02:
            m_ = im_[..., 3] > 127
            rr_ = np.nonzero(m_.any(1))[0]
            cc_ = np.nonzero(m_.any(0))[0]
            m_ = m_[rr_[0] : rr_[-1] + 1, cc_[0] : cc_[-1] + 1]
            if vw_ == 's' and CF_.get('flip_side'):
                m_ = m_[:, ::-1]
            cv_ = np.asarray(_Im.open(os.path.join(cdir_, nm_ + '.png')).convert('RGB')).astype(float)
            bd_ = np.concatenate([cv_[0], cv_[-1], cv_[:, 0], cv_[:, -1]])
            x0_, y0_, x1_, y1_ = 0, 0, cv_.shape[1], cv_.shape[0]
            if bd_.std(0).max() < 14:
                fg_ = np.sqrt(((cv_ - np.median(bd_, 0)) ** 2).sum(2)) > 40
                rr2_ = np.nonzero(fg_.sum(1) >= 3)[0]
                cc2_ = np.nonzero(fg_.sum(0) >= 3)[0]
                if len(rr2_) and len(cc2_):
                    y0_, y1_, x0_, x1_ = rr2_[0], rr2_[-1] + 1, cc2_[0], cc2_[-1] + 1
            fm_ = np.zeros((int(h_), int(w_)), bool)
            fm_[y0_:y1_, x0_:x1_] = (
                np.asarray(
                    _Im.fromarray((m_ * 255).astype(np.uint8)).resize((int(x1_ - x0_), int(y1_ - y0_)), _Im.BILINEAR)
                )
                > 127
            )
        else:
            a_ = im_[..., :3].astype(float)
            bd_ = np.concatenate([a_[0], a_[-1], a_[:, 0], a_[:, -1]])
            fm_ = np.sqrt(((a_ - np.median(bd_, 0)) ** 2).sum(2)) > 40
        for bx_ in CF_.get('ignore', []):
            if bx_[0] != nm_:
                continue
            u0_, u1_ = sorted(int(round(v * k_ + c_)) for v in bx_[1:3])
            r0_, r1_ = sorted(int(round((1 - v / Hc_) * h_)) for v in bx_[3:5])
            fm_[max(0, r0_) : r1_ + 1, max(0, u0_) : u1_ + 1] = False
        MASKS_[nm_] = (fm_, k_, c_, h_)
        hz_ = Pc_[:, ax_] * (-1.0 if (vw_ == 's' and sgn_ < 0) else 1.0)
        dz_ = 1.0 / k_
        zs_ = np.arange(max(z0_, Pc_[:, 2].min()), min(z1_, Pc_[:, 2].max()), dz_ * 2)
        if len(zs_) < 3:
            continue
        AL_ = np.full(len(zs_), np.nan)
        AR_ = np.full(len(zs_), np.nan)
        mlo_ = np.zeros(len(zs_))
        mro_ = np.zeros(len(zs_))
        fl_ = np.ones(len(zs_))
        fr_ = np.ones(len(zs_))
        cm_ = np.zeros(len(zs_))
        ca_ = np.zeros(len(zs_))
        ok_ = np.zeros(len(zs_), bool)
        for i_, z_ in enumerate(zs_):
            r_ = int(round((1.0 - z_ / Hc_) * h_))
            if not 0 <= r_ < fm_.shape[0]:
                continue
            cols_ = np.nonzero(fm_[r_])[0]
            sel_ = np.abs(Pc_[:, 2] - z_) < dz_ * 1.5
            if len(cols_) < 3 or sel_.sum() < 6:
                continue
            ml_, mr_ = hz_[sel_].min(), hz_[sel_].max()
            br_ = np.nonzero(np.diff(cols_) > 1)[0]
            st_ = np.r_[cols_[0], cols_[br_ + 1]]
            en_ = np.r_[cols_[br_], cols_[-1]] + 1
            sm_, em_ = (st_ - c_) / k_, (en_ - c_) / k_
            tl_ = 0.25 * (mr_ - ml_)
            kp_ = (em_ > ml_ - tl_) & (sm_ < mr_ + tl_)
            if not kp_.any():
                continue
            al_, ar_ = sm_[kp_].min(), em_[kp_].max()
            AL_[i_], AR_[i_] = al_, ar_
            m0_ = (ml_ + mr_) / 2
            a0_ = (al_ + ar_) / 2
            if mr_ - ml_ < 0.005:
                continue
            fl_[i_] = np.clip((a0_ - al_) / max(m0_ - ml_, 1e-4), lo_, hi_)
            fr_[i_] = np.clip((ar_ - a0_) / max(mr_ - m0_, 1e-4), lo_, hi_)
            cm_[i_] = m0_
            ca_[i_] = a0_
            ok_[i_] = True
            mlo_[i_], mro_[i_] = ml_, mr_
            if os.environ.get('CONFORM_DEBUG') and i_ % 10 == 0:
                print('conform row z %.3f art %.3f %.3f model %.3f %.3f' % (z_, al_, ar_, ml_, mr_))
        if ok_.sum() < 3:
            continue
        idx_ = np.arange(len(zs_))
        for arr_ in (fl_, fr_, cm_, ca_, mlo_, mro_):
            arr_[~ok_] = np.interp(idx_[~ok_], idx_[ok_], arr_[ok_])
        mlo_, mro_ = (
            _g1(mlo_, max(1.0, sg_ / (dz_ * 2)), mode='nearest'),
            _g1(mro_, max(1.0, sg_ / (dz_ * 2)), mode='nearest'),
        )
        s_ = max(1.0, sg_ / (dz_ * 2))
        fl_, fr_, cm_, ca_ = (_g1(a, s_, mode='nearest') for a in (fl_, fr_, cm_, ca_))
        hold_ = None
        if vw_ == 's' and CF_.get('side_front') is False:
            hold_ = 'l' if sgn_ >= 0 else 'r'
            print(
                'creature: conform holds the face (side_front false): read the side overlay\'s face profile; bring it forward with an "ease": "dome" swell where it lags (L521)'
            )
        ee_ = max(float(CF_.get('ease', 0.04)), 2 * sg_)
        ezr_ = np.clip(np.minimum(Pc_[:, 2] - zs_[0] + ee_, zs_[-1] + ee_ - Pc_[:, 2]) / ee_, 0, 1)
        ez_ = ezr_ * ezr_ * (3 - 2 * ezr_) * am_
        Fl_ = np.interp(Pc_[:, 2], zs_, fl_)
        Fr_ = np.interp(Pc_[:, 2], zs_, fr_)
        Cm_ = np.interp(Pc_[:, 2], zs_, cm_)
        Ca_ = np.interp(Pc_[:, 2], zs_, ca_)
        d_ = hz_ - Cm_
        new_ = Ca_ + d_ * np.where(d_ < 0, Fl_, Fr_)
        if hold_:
            AL2_ = np.interp(
                Pc_[:, 2],
                zs_,
                _g1(
                    np.where(np.isnan(AL_), np.interp(idx_, idx_[~np.isnan(AL_)], AL_[~np.isnan(AL_)]), AL_),
                    s_,
                    mode='nearest',
                ),
            )
            AR2_ = np.interp(
                Pc_[:, 2],
                zs_,
                _g1(
                    np.where(np.isnan(AR_), np.interp(idx_, idx_[~np.isnan(AR_)], AR_[~np.isnan(AR_)]), AR_),
                    s_,
                    mode='nearest',
                ),
            )
            MLo_ = np.interp(Pc_[:, 2], zs_, mlo_)
            MRo_ = np.interp(Pc_[:, 2], zs_, mro_)
            if hold_ == 'l':
                t_ = (hz_ - MLo_) / np.maximum(MRo_ - MLo_, 1e-4)
                new_ = MLo_ + t_ * np.clip(AR2_ - MLo_, (MRo_ - MLo_) * lo_, (MRo_ - MLo_) * hi_)
            else:
                t_ = (MRo_ - hz_) / np.maximum(MRo_ - MLo_, 1e-4)
                new_ = MRo_ - t_ * np.clip(MRo_ - AL2_, (MRo_ - MLo_) * lo_, (MRo_ - MLo_) * hi_)
        hz2_ = hz_ + ez_ * (new_ - hz_)
        Pc_[:, ax_] = hz2_ * (-1.0 if (vw_ == 's' and sgn_ < 0) else 1.0)
        okr_ = ~np.isnan(AL_)
        if okr_.sum() >= 2:
            mg_ = 3.0 / k_
            aL_ = np.interp(Pc_[:, 2], zs_[okr_], AL_[okr_]) + mg_
            aR_ = np.interp(Pc_[:, 2], zs_[okr_], AR_[okr_]) - mg_
            ph_ = np.clip(hz2_, np.minimum(aL_, aR_), np.maximum(aL_, aR_)) * (
                -1.0 if (vw_ == 's' and sgn_ < 0) else 1.0
            )
            PNT_[:, ax_] = np.where(ez_ > 0, ph_, np.nan)
        print(
            'creature: conform %s, z %.2f to %.2f: widths x%.2f to x%.2f'
            % (nm_, zs_[0], zs_[-1], min(fl_.min(), fr_.min()), max(fl_.max(), fr_.max()))
        )
    for LM_ in CF_.get('limbs', []):
        if 'front' not in MASKS_:
            raise SystemExit('creature: conform limbs need the front view in "views"')
        fm_, k_, c_, h_ = MASKS_['front']
        r_l = float(LM_.get('r', 0.1))
        lo_l, hi_l = LM_.get('clamp', [0.7, 1.8])
        for sx_ in (1, -1) if LM_.get('mirror', True) else (1,):
            Q_ = np.array(LM_['pts'], float) * [sx_, 1]
            for _ in range(4):
                q0_ = Q_[:-1] * 0.75 + Q_[1:] * 0.25
                q1_ = Q_[:-1] * 0.25 + Q_[1:] * 0.75
                Q_ = np.vstack([Q_[:1], np.column_stack([q0_, q1_]).reshape(-1, 2), Q_[-1:]])
            sg_l = Q_[1:] - Q_[:-1]
            ln_l = np.linalg.norm(sg_l, axis=1)
            cu_l = np.r_[0, np.cumsum(ln_l)]
            TL_ = cu_l[-1]
            X_ = np.c_[Pc_[:, 0], Pc_[:, 2]]
            best_d = np.full(len(X_), 9.0)
            tt_ = np.zeros(len(X_))
            ss_ = np.zeros(len(X_))
            nrm_ = np.zeros((len(X_), 2))
            for j_ in range(len(ln_l)):
                d_j = sg_l[j_] / ln_l[j_]
                n_j = np.array([d_j[1], -d_j[0]]) * (1 if sx_ > 0 else -1)
                f_j = np.clip(((X_ - Q_[j_]) @ d_j) / ln_l[j_], 0, 1)
                cp_ = Q_[j_] + np.outer(f_j, sg_l[j_])
                dd_ = np.linalg.norm(X_ - cp_, axis=1)
                bt_ = dd_ < best_d
                best_d[bt_] = dd_[bt_]
                tt_[bt_] = (cu_l[j_] + f_j[bt_] * ln_l[j_]) / TL_
                ss_[bt_] = ((X_ - cp_) @ n_j)[bt_]
                nrm_[bt_] = n_j
            from scipy.ndimage import binary_closing as _bc

            MM_ = np.zeros(fm_.shape, bool)
            uq_ = np.round(Pc_[:, 0] * k_ + c_).astype(int)
            vq_ = np.round((1 - Pc_[:, 2] / Hc_) * h_).astype(int)
            okq_ = (uq_ >= 0) & (uq_ < MM_.shape[1]) & (vq_ >= 0) & (vq_ < MM_.shape[0])
            MM_[vq_[okq_], uq_[okq_]] = True
            MM_ = _bc(MM_, iterations=2)
            sel_l = (best_d < r_l) & (tt_ > 0.0) & (tt_ < 1.0)
            ts_ = np.linspace(0.02, 0.98, 49)
            fo_ = np.ones(len(ts_))
            fi_ = np.ones(len(ts_))
            okl_ = np.zeros(len(ts_), bool)
            mo_s_ = np.full(len(ts_), r_l)
            mi_s_ = np.full(len(ts_), -r_l)
            for i_, t_ in enumerate(ts_):
                s_t = t_ * TL_
                j_ = min(max(np.searchsorted(cu_l, s_t) - 1, 0), len(ln_l) - 1)
                p_ = Q_[j_] + sg_l[j_] * (s_t - cu_l[j_]) / ln_l[j_]
                d_j = sg_l[j_] / ln_l[j_]
                n_j = np.array([d_j[1], -d_j[0]]) * (1 if sx_ > 0 else -1)
                ss = np.linspace(-r_l, r_l, int(2 * r_l * k_) + 1)
                hh_ = p_[0] + ss * n_j[0]
                zz_ = p_[1] + ss * n_j[1]
                uu_ = np.round(hh_ * k_ + c_).astype(int)
                vv_ = np.round((1 - zz_ / Hc_) * h_).astype(int)
                ok_p = (uu_ >= 0) & (uu_ < fm_.shape[1]) & (vv_ >= 0) & (vv_ < fm_.shape[0])
                on_ = np.zeros(len(ss), bool)
                on_[ok_p] = fm_[vv_[ok_p], uu_[ok_p]]
                mid_ = np.argmin(np.abs(ss))
                if not on_[mid_]:
                    continue
                a0_ = mid_
                while a0_ > 0 and on_[a0_ - 1]:
                    a0_ -= 1
                a1_ = mid_
                while a1_ < len(ss) - 1 and on_[a1_ + 1]:
                    a1_ += 1
                on2_ = np.zeros(len(ss), bool)
                on2_[ok_p] = MM_[vv_[ok_p], uu_[ok_p]]
                if not on2_[mid_]:
                    continue
                b0_ = mid_
                while b0_ > 0 and on2_[b0_ - 1]:
                    b0_ -= 1
                b1_ = mid_
                while b1_ < len(ss) - 1 and on2_[b1_ + 1]:
                    b1_ += 1
                mi_, mo_ = ss[b0_], ss[b1_]
                mo_s_[i_], mi_s_[i_] = mo_, mi_
                if mo_ > 0.003:
                    fo_[i_] = np.clip(ss[a1_] / mo_, lo_l, hi_l)
                if mi_ < -0.003:
                    fi_[i_] = np.clip(ss[a0_] / mi_, lo_l, hi_l)
                okl_[i_] = True
            if okl_.sum() < 3:
                continue
            ix_ = np.arange(len(ts_))
            for a_ in (fo_, fi_):
                a_[~okl_] = np.interp(ix_[~okl_], ix_[okl_], a_[okl_])
            fo_ = _g1(fo_, 3.0, mode='nearest')
            fi_ = _g1(fi_, 3.0, mode='nearest')
            Mo_ = np.interp(tt_, ts_, mo_s_)
            Mi_ = np.interp(tt_, ts_, mi_s_)
            wrun_ = np.clip(1 - np.maximum(ss_ - Mo_, Mi_ - ss_) / 0.02, 0, 1)
            wrun_ = wrun_ * wrun_ * (3 - 2 * wrun_)
            Oo_ = np.interp(tt_, ts_, _g1(np.where(okl_, (fo_ - 1) * mo_s_, 0.0), 3.0, mode='nearest'))
            Oi_ = np.interp(tt_, ts_, _g1(np.where(okl_, (fi_ - 1) * -mi_s_, 0.0), 3.0, mode='nearest'))
            ein_ = np.clip(tt_ / 0.12, 0, 1)
            ein_ = ein_ * ein_ * (3 - 2 * ein_)
            eout_ = np.clip((r_l - best_d) / (0.25 * r_l), 0, 1)
            w_l = np.where(sel_l, ein_ * eout_ * wrun_, 0.0)
            sb_ = np.clip(0.5 + ss_ / np.maximum(Mo_ - Mi_, 1e-3), 0, 1)
            off_ = (Oi_ * (1 - sb_) + Oo_ * sb_) * w_l
            me.vertices.foreach_set('co', Pc_.ravel())
            me.update()
            Nv_ = np.zeros(len(Pc_) * 3)
            me.vertices.foreach_get('normal', Nv_)
            Nv_ = Nv_.reshape(-1, 3)
            if LM_.get('depth', 'same') != 'same':
                Nv_[:, 1] *= float(LM_['depth'])
            E_ = np.zeros(len(me.edges) * 2, int)
            me.edges.foreach_get('vertices', E_)
            E_ = E_.reshape(-1, 2)
            nb_ = np.zeros(len(Pc_))
            np.add.at(nb_, E_[:, 0], 1)
            np.add.at(nb_, E_[:, 1], 1)
            nb_ = np.maximum(nb_, 1)
            for _ in range(int(LM_.get('smooth', 8))):
                a_ = np.zeros(len(Pc_))
                np.add.at(a_, E_[:, 0], off_[E_[:, 1]])
                np.add.at(a_, E_[:, 1], off_[E_[:, 0]])
                off_ = 0.5 * off_ + 0.5 * a_ / nb_
                A3_ = np.zeros_like(Nv_)
                np.add.at(A3_, E_[:, 0], Nv_[E_[:, 1]])
                np.add.at(A3_, E_[:, 1], Nv_[E_[:, 0]])
                Nv_ = 0.5 * Nv_ + 0.5 * A3_ / nb_[:, None]
            Nv_ /= np.maximum(np.linalg.norm(Nv_, axis=1), 1e-9)[:, None]
            Pc_ += Nv_ * off_[:, None]
            msg_ = ''
            if LM_.get('tip') and sel_l.any():
                de_ = Q_[-1] - Q_[-4]
                de_ = de_ / np.linalg.norm(de_)
                X2_ = np.c_[Pc_[:, 0], Pc_[:, 2]]
                pr_ = np.where(sel_l, X2_ @ de_, -9.0)
                dl_ = float((np.array(LM_['tip'], float) * [sx_, 1]) @ de_ - pr_.max())
                wt_ = np.clip((tt_ - 0.45) / 0.55, 0, 1)
                wt_ = wt_ * wt_ * (3 - 2 * wt_) * np.where(sel_l, eout_, 0.0)
                Pc_[:, 0] += de_[0] * dl_ * wt_
                Pc_[:, 2] += de_[1] * dl_ * wt_
                msg_ = ', tip drawn %+.3f m' % dl_
            print(
                'creature: conform arm %s, pushed out up to %.3f m, %d points%s'
                % ('L' if sx_ > 0 else 'R', float(off_.max()), int((w_l > 0).sum()), msg_)
            )
    me.vertices.foreach_set('co', Pc_.ravel())
    me.update()
    if 'paint_at' in me.attributes and CF_.get('repaint', True):
        A_ = np.zeros(len(me.vertices) * 3)
        me.attributes['paint_at'].data.foreach_get('vector', A_)
        A_ = A_.reshape(-1, 3)
        A_ += Pc_ - P0_
        for ax_ in (0, 1):
            m_ = ~np.isnan(PNT_[:, ax_])
            A_[m_, ax_] = np.where(
                np.abs(Pc_[m_, ax_] - PNT_[m_, ax_]) > 1e-9, A_[m_, ax_] - (Pc_[m_, ax_] - PNT_[m_, ax_]), A_[m_, ax_]
            )
        me.attributes['paint_at'].data.foreach_set('vector', A_.ravel())
        me.update()
    D_ = Pc_ - P0_

    def _mv(c):
        i_ = np.argsort(((P0_ - np.array(c, float)) ** 2).sum(1))[:24]
        return D_[i_].mean(0)

    for Sh in S.get('shapes', []):
        if 'c' not in Sh or not (Sh.get('socket') or Sh.get('name') in CF_.get('follow', [])):
            continue
        c0 = np.array(Sh['c'], float)
        d = _mv(c0)
        if Sh.get('mirror'):
            dr = _mv(c0 * [-1, 1, 1])
            d = (d + dr * [-1, 1, 1]) / 2
        Sh['c'] = [float(v) for v in c0 + d]
    print(
        'creature: conform moved %d shapes with the skin'
        % sum(
            1
            for Sh in S.get('shapes', [])
            if 'c' in Sh and (Sh.get('socket') or Sh.get('name') in CF_.get('follow', []))
        )
    )
for Sw in S.get('swell', []):
    if Sw.get('after') == 'conform':
        _swell(Sw)


def _flat_cuts():
    me_ = body.data
    nt_ = len(me_.polygons)
    if not nt_ or not R.get('boxes'):
        return []
    C_ = np.zeros(nt_ * 3)
    me_.polygons.foreach_get('center', C_)
    C_ = C_.reshape(-1, 3)
    N_ = np.zeros(nt_ * 3)
    me_.polygons.foreach_get('normal', N_)
    N_ = N_.reshape(-1, 3)
    A_ = np.zeros(nt_)
    me_.polygons.foreach_get('area', A_)
    bm_ = bmesh.new()
    bm_.from_mesh(me_)
    bm_.edges.ensure_lookup_table()
    out_ = []
    for bi_, bx_ in enumerate(R.get('boxes', [])):
        if bi_ in S.get('flat_cut_ok', []):
            continue
        lo_ = np.array(bx_[0::2], float)
        hi_ = np.array(bx_[1::2], float)
        on_ = np.zeros(nt_, bool)
        for ax_ in range(3):
            o1_, o2_ = [k for k in range(3) if k != ax_]
            inr_ = (C_[:, o1_] > lo_[o1_]) & (C_[:, o1_] < hi_[o1_]) & (C_[:, o2_] > lo_[o2_]) & (C_[:, o2_] < hi_[o2_])
            for pl_, sg_ in ((lo_[ax_], -1.0), (hi_[ax_], 1.0)):
                on_ |= (
                    inr_ & (np.abs(C_[:, ax_] - pl_) < 0.002) & (N_[:, ax_] * -sg_ > 0.9)
                )
        if not on_.any():
            continue
        rim_ = 0.0
        at_ = np.zeros(3)
        nr_ = 0
        for e_ in bm_.edges:
            if len(e_.link_faces) != 2:
                continue
            f0_, f1_ = e_.link_faces
            if on_[f0_.index] == on_[f1_.index] or f0_.normal.dot(f1_.normal) > 0.819:
                continue
            rim_ += e_.calc_length()
            at_ += np.array((e_.verts[0].co + e_.verts[1].co) / 2)
            nr_ += 1
        if rim_ > float(S.get('flat_cut_max', 0.02)):
            out_.append((bi_, float(A_[on_].sum()), rim_, at_ / max(nr_, 1)))
    bm_.free()
    return out_


for bi_, a_, rim_, at_ in _flat_cuts():
    print(
        'creature: WARNING flat cut (L906): remove box %d left %.1f cm2 of flat skin with %.1f cm of hard rim round it (about [%.3f, %.3f, %.3f]): a slab with corners that reads as bumps; round it with a swell "onto" (or list it in "flat_cut_ok")'
        % (bi_, a_ * 1e4, rim_ * 100, *at_)
    )


def _ear_check():
    if S.get('ears_ok') or not any(Sh.get('socket') for Sh in S.get('shapes', [])):
        return
    P_ = np.zeros(len(body.data.vertices) * 3)
    body.data.vertices.foreach_get('co', P_)
    P_ = P_.reshape(-1, 3)
    top_ = float(P_[:, 2].max())
    z_ = top_ - 0.02 * float(S.get('height', 1.0)) / 1.75
    B_ = P_[np.abs(P_[:, 2] - z_) < 0.004 * max(float(S.get('height', 1.0)) / 1.75, 0.2)]
    if len(B_) < 20 or (np.abs(B_[:, 0]) < 0.15 * np.abs(B_[:, 0]).max()).any():
        return
    for sg_ in (1.0, -1.0):
        E_ = B_[B_[:, 0] * sg_ > 0]
        if len(E_) < 8:
            continue
        w_ = float(np.ptp(E_[:, 0]))
        d_ = float(np.ptp(E_[:, 1]))
        print('creature: ear %s at z %.3f: %.3f wide, %.3f deep (L935)' % ('left' if sg_ > 0 else 'right', z_, w_, d_))
        if w_ > 0 and d_ > float(S.get('ear_depth', 0.6)) * w_:
            raise SystemExit(
                'creature: the %s ear is a fin %.0f%% as deep as it is wide (L935): thin it front to back with a swell ("scale": [1, 0.5, 1]) and paint it from the front and back (paint_shift with "n"), or "ears_ok": "why"'
                % ('left' if sg_ > 0 else 'right', 100 * d_ / w_)
            )


_ear_check()


def _thigh_check():
    if S.get('thigh_ok') or not S.get('hands'):
        return
    lg_ = [L_ for L_ in S.get('limbs', []) if L_.get('name') == 'leg' and L_.get('carved')]
    if not lg_:
        return
    p0_, p1_ = lg_[0]['pts'][0], lg_[0]['pts'][1]
    P_ = np.zeros(len(body.data.vertices) * 3)
    body.data.vertices.foreach_get('co', P_)
    P_ = P_.reshape(-1, 3)
    H_ = P_[np.abs(P_[:, 2] - p0_[2]) < 0.006]
    zt_ = 0.5 * (p0_[2] + p1_[2])
    T_ = P_[np.abs(P_[:, 2] - zt_) < 0.006]
    if len(H_) < 10 or len(T_) < 10:
        return
    hx_ = np.sort(H_[:, 0])
    hr_ = np.split(hx_, np.nonzero(np.diff(hx_) > 0.02)[0] + 1)
    hr_ = [r_ for r_ in hr_ if r_[0] <= 0 <= r_[-1]] or [hx_]
    hw_ = float(hr_[0][-1] - hr_[0][0])
    for sg_ in (1.0, -1.0):
        X_ = np.sort(T_[T_[:, 0] * sg_ > 0][:, 0] * sg_)
        if len(X_) < 5:
            continue
        rs_ = np.split(X_, np.nonzero(np.diff(X_) > 0.02)[0] + 1)
        lx_ = abs(float(p1_[0]))
        run_ = min(rs_, key=lambda r_: 0.0 if r_[0] <= lx_ <= r_[-1] else min(abs(r_[0] - lx_), abs(r_[-1] - lx_)))
        tw_ = float(run_[-1] - run_[0])
        print(
            'creature: thigh %s at z %.3f is %.3f wide, %.0f%% of the hips (%.3f) (L936)'
            % ('left' if sg_ > 0 else 'right', zt_, tw_, 100 * tw_ / hw_, hw_)
        )
        if tw_ < float(S.get('thigh_share', 0.33)) * hw_:
            raise SystemExit(
                'creature: the %s thigh is %.0f%% of the hips\' width (L936): fill it with a swell ("scale" over 1, "move" toward the middle), or "thigh_ok": "why"'
                % ('left' if sg_ > 0 else 'right', 100 * tw_ / hw_)
            )


_thigh_check()

PFL_ = S.get('prop_follow') or []
if PFL_:
    if len(body.data.vertices) != len(PRE_):
        raise SystemExit(
            'creature: prop_follow cannot read how the skin moved: a "shell" swell merged points (L919); give the props their places after the shell'
        )
    Pn_ = np.zeros(len(body.data.vertices) * 3)
    body.data.vertices.foreach_get('co', Pn_)
    Dn_ = Pn_.reshape(-1, 3) - PRE_

    def _mvp(c):
        i_ = np.argsort(((PRE_ - np.array(c, float)) ** 2).sum(1))[:24]
        return Dn_[i_].mean(0)

    nf_ = 0
    for Pr in S.get('props', []):
        if Pr['name'] not in PFL_:
            continue
        for Pt in Pr['parts']:
            if 'pts' in Pt:
                Q_ = np.array(Pt['pts'], float)
                M_ = np.array([_mvp(q) for q in Q_])
                for _ in range(6):
                    if Pt.get('closed'):
                        M_ = 0.5 * M_ + 0.25 * (np.roll(M_, 1, 0) + np.roll(M_, -1, 0))
                    elif len(M_) > 2:
                        M_[1:-1] = 0.5 * M_[1:-1] + 0.25 * (M_[:-2] + M_[2:])
                Pt['pts'] = (Q_ + M_).tolist()
            if 'c' in Pt:
                Pt['c'] = [float(v) for v in np.array(Pt['c'], float) + _mvp(Pt['c'])]
        nf_ += 1
    print('creature: %d props follow the reshaped body' % nf_)
for T_ in S.get('toes', []):
    me = body.data
    me.update()
    Pt_ = np.zeros(len(me.vertices) * 3)
    me.vertices.foreach_get('co', Pt_)
    Pt_ = Pt_.reshape(-1, 3)
    Nt_ = np.zeros(len(me.vertices) * 3)
    me.vertices.foreach_get('normal', Nt_)
    Nt_ = Nt_.reshape(-1, 3)
    n_t = int(T_.get('n', 4))
    dp_ = float(T_.get('depth', 0.008))
    gw_ = float(T_.get('w', 0.004))
    moved_ = 0
    for sx_ in (1, -1) if T_.get('mirror', True) else (1,):
        c_ = np.array(T_['c'], float) * [sx_, 1, 1]
        r_ = np.array(T_['r'], float)
        q_ = np.sqrt((((Pt_ - c_) / r_) ** 2).sum(1))
        e_ = np.clip(1 - q_, 0, 1)
        e_ = e_ * e_ * (3 - 2 * e_)
        gx_ = c_[0] + r_[0] * (2 * np.arange(1, n_t) / n_t - 1)
        dx_ = np.min(np.abs(Pt_[:, 0][:, None] - gx_[None, :]), axis=1)
        push_ = dp_ * np.exp(-((dx_ / gw_) ** 2)) * e_
        push_ = push_ * np.clip((Nt_[:, 2] + 0.7) / 0.5, 0.0, 1.0)
        Pt_ = Pt_ - Nt_ * push_[:, None]
        moved_ += int((push_ > 1e-4).sum())
    me.vertices.foreach_set('co', Pt_.ravel())
    me.update()
    print('creature: toes, %d grooves a foot, %d points pressed' % (n_t - 1, moved_))

for Pm in S.get('paint_smooth', []):
    me = body.data
    if 'paint_at' not in me.attributes:
        raise SystemExit('creature: paint_smooth needs a body painted per point (paint_at)')
    nv_ = len(me.vertices)
    Pp_ = np.zeros(nv_ * 3)
    me.vertices.foreach_get('co', Pp_)
    Pp_ = Pp_.reshape(-1, 3)
    q_ = np.sqrt((((Pp_ - np.array(Pm['c'], float)) / np.array(Pm['r'], float)) ** 2).sum(1))
    f_ = np.clip((1.0 - q_) * 3.0, 0.0, 1.0)[:, None]
    E_ = np.zeros(len(me.edges) * 2, int)
    me.edges.foreach_get('vertices', E_)
    E_ = E_.reshape(-1, 2)
    on_ = (f_[E_[:, 0], 0] > 0) | (f_[E_[:, 1], 0] > 0)
    E_ = E_[on_]
    A_ = np.zeros(nv_ * 3)
    me.attributes['paint_at'].data.foreach_get('vector', A_)
    A_ = A_.reshape(-1, 3)
    deg_ = np.bincount(E_.ravel(), minlength=nv_).astype(float)[:, None]
    for _ in range(int(Pm.get('iters', 30))):
        S_ = np.zeros_like(A_)
        np.add.at(S_, E_[:, 0], A_[E_[:, 1]])
        np.add.at(S_, E_[:, 1], A_[E_[:, 0]])
        M_ = np.where(deg_ > 0, S_ / np.maximum(deg_, 1), A_)
        A_ = A_ + 0.5 * f_ * (M_ - A_)
    me.attributes['paint_at'].data.foreach_set('vector', A_.ravel())
    me.update()
    if Pm.get('normals') and 'paint_n' in me.attributes:
        N_ = np.zeros(nv_ * 3)
        me.attributes['paint_n'].data.foreach_get('vector', N_)
        N_ = N_.reshape(-1, 3)
        for _ in range(int(Pm.get('iters', 30))):
            S_ = np.zeros_like(N_)
            np.add.at(S_, E_[:, 0], N_[E_[:, 1]])
            np.add.at(S_, E_[:, 1], N_[E_[:, 0]])
            M_ = np.where(deg_ > 0, S_ / np.maximum(deg_, 1), N_)
            N_ = N_ + 0.5 * f_ * (M_ - N_)
            N_ /= np.maximum(np.linalg.norm(N_, axis=1), 1e-9)[:, None]
        me.attributes['paint_n'].data.foreach_set('vector', N_.ravel())
        me.update()
    if Pm.get(
        'skin'
    ):
        for _ in range(int(Pm.get('skin_iters', 6))):
            S_ = np.zeros_like(Pp_)
            np.add.at(S_, E_[:, 0], Pp_[E_[:, 1]])
            np.add.at(S_, E_[:, 1], Pp_[E_[:, 0]])
            M_ = np.where(deg_ > 0, S_ / np.maximum(deg_, 1), Pp_)
            Pp_ = Pp_ + 0.5 * f_ * (M_ - Pp_)
        me.vertices.foreach_set('co', Pp_.ravel())
        me.update()
    print(
        'creature: paint_smooth at %s smoothed the painting%s of %d points'
        % (Pm['c'], ' and skin' if Pm.get('skin') else '', int((f_[:, 0] > 0).sum()))
    )
for Ps in S.get('paint_shift', []):
    me = body.data
    if 'paint_at' not in me.attributes or me.attributes['paint_at'].domain != 'POINT':
        raise SystemExit('creature: paint_shift needs a body painted per point (paint_at)')
    Pp_ = np.zeros(len(me.vertices) * 3)
    me.vertices.foreach_get('co', Pp_)
    Pp_ = Pp_.reshape(-1, 3)
    q_ = np.sqrt((((Pp_ - np.array(Ps['c'], float)) / np.array(Ps['r'], float)) ** 2).sum(1))
    t_ = np.clip(1.0 - q_, 0.0, 1.0)
    f_ = np.clip(t_ * 3.0, 0.0, 1.0)[:, None]
    A_ = np.zeros(len(me.vertices) * 3)
    me.attributes['paint_at'].data.foreach_get('vector', A_)
    A_ = A_.reshape(-1, 3)
    A_ = A_ + f_ * np.array(Ps.get('by', [0, 0, 0]), float)
    me.attributes['paint_at'].data.foreach_set('vector', A_.ravel())
    me.update()
    if Ps.get('n') and 'paint_n' in me.attributes:
        N_ = np.zeros(len(me.vertices) * 3)
        me.attributes['paint_n'].data.foreach_get('vector', N_)
        N_ = N_.reshape(-1, 3)
        n_ = np.array(Ps['n'], float)
        n_ /= np.linalg.norm(n_)
        N_ = N_ * (1 - f_) + f_ * n_
        N_ /= np.maximum(np.linalg.norm(N_, axis=1), 1e-9)[:, None]
        me.attributes['paint_n'].data.foreach_set('vector', N_.ravel())
        me.update()
    print('creature: paint_shift at %s moved the painting of %d points' % (Ps['c'], int((f_[:, 0] > 0).sum())))

_meb = body.data
if 'paint_n' in _meb.attributes:
    _N = np.zeros(len(_meb.vertices) * 3)
    _meb.attributes['paint_n'].data.foreach_get('vector', _N)
    _N = _N.reshape(-1, 3)
    _hz = np.hypot(_N[:, 0], _N[:, 1])
    _up = _hz < 0.12
    if _up.any():
        _P = np.zeros(len(_meb.vertices) * 3)
        _meb.vertices.foreach_get('co', _P)
        _P = _P.reshape(-1, 3)
        _d = _P[:, :2] - _P[:, :2].mean(0)
        _d = np.where(np.linalg.norm(_d, axis=1)[:, None] > 1e-6, _d, np.array([0.0, -1.0]))
        _d /= np.linalg.norm(_d, axis=1)[:, None]
        _h = np.where(_hz[:, None] > 1e-3, _N[:, :2] / np.maximum(_hz, 1e-9)[:, None], _d)
        _N[_up, :2] = 0.12 * _h[_up]
        _N[_up, 2] = np.sign(_N[_up, 2] + 1e-9) * np.sqrt(1 - 0.12**2)
        _meb.attributes['paint_n'].data.foreach_set('vector', _N.ravel())
        _meb.update()
        print('creature: %d points painted as facing straight up or down turned toward their side' % int(_up.sum()))

for Rg in S.get('rigid', []):
    me = body.data
    Pr_ = np.zeros(len(me.vertices) * 3)
    me.vertices.foreach_get('co', Pr_)
    Pr_ = Pr_.reshape(-1, 3)
    cy = Rg['cyl']
    ax_ = 'xyz'.index(cy.get('axis', 'x'))
    d_ = Pr_ - np.array(cy['c'], float)
    rad = np.sqrt((d_**2).sum(1) - d_[:, ax_] ** 2)
    sel = (rad < cy['r']) & (np.abs(d_[:, ax_]) < cy['half'])
    if 'above' in Rg:
        sel &= Pr_[:, 2] > float(Rg['above'])
    if not sel.any():
        raise SystemExit('creature: rigid part %s holds no carved point' % Rg['name'])
    o = body.copy()
    o.data = body.data.copy()
    o.name = 'rigid_' + Rg['name']
    o.data.name = o.name
    sc.collection.objects.link(o)
    for ob_, drop in ((o, ~sel), (body, sel)):
        bm = bmesh.new()
        bm.from_mesh(ob_.data)
        bm.verts.ensure_lookup_table()
        bmesh.ops.delete(bm, geom=[bm.verts[i] for i in np.nonzero(drop)[0]], context='VERTS')
        rim = [e_ for e_ in bm.edges if e_.is_boundary]
        if rim:
            bmesh.ops.triangulate(bm, faces=bmesh.ops.holes_fill(bm, edges=rim, sides=0)['faces'])
        bm.to_mesh(ob_.data)
        bm.free()
        ob_.data.update()
    for g in list(o.vertex_groups):
        o.vertex_groups.remove(g)
    o['bone'] = Rg['bone']
    print('creature: rigid part %s, %d points on %s' % (o.name, int(sel.sum()), Rg['bone']))

MO = S.get('mouth')
if MO:
    h_ = np.array(MO['hinge'], float)
    f_ = np.array(MO['front'], float)
    w_ = float(MO.get('w', 0.08))
    wb_ = float(MO.get('wb', w_ * 1.2))
    fl_ = float(MO.get('floor', f_[2] - 0.6 * abs(h_[1] - f_[1])))
    me = body.data
    Q_ = np.zeros(len(me.vertices) * 3)
    me.vertices.foreach_get('co', Q_)
    Q_ = Q_.reshape(-1, 3)
    span_ = h_[1] - f_[1]
    t_ = np.clip((h_[1] - Q_[:, 1]) / span_, 0, 1)
    if (
        abs(span_) > 0.15
        and MO.get('side_teeth', True)
        and not any(str(P_.get('bone', '')) == 'jaw' for P_ in S.get('props', []))
    ):
        raise SystemExit(
            'creature: the mouth is %.2f m long and no prop rides the jaw bone (L914): build side teeth along both jaws (props on "jaw" and "head"), or set "side_teeth": false if the art draws none'
            % abs(span_)
        )
    lip_ = h_[2] + (f_[2] - h_[2]) * t_
    half_ = wb_ + (w_ - wb_) * t_
    sm_ = MO.get('smile')
    lip_ = lip_ + (float(sm_[1]) * np.maximum(0.0, np.abs(Q_[:, 0]) - float(sm_[0])) if sm_ else 0.0)
    inj = (Q_[:, 1] < h_[1]) & (Q_[:, 2] < lip_) & (Q_[:, 2] > fl_) & (np.abs(Q_[:, 0]) < half_)
    fsel = np.array([all(inj[i] for i in p_.vertices) for p_ in me.polygons])
    vsel = np.zeros(len(me.vertices), bool)
    for p_, f_s in zip(me.polygons, fsel):
        if f_s:
            vsel[list(p_.vertices)] = True
    me.vertices.foreach_set('select', vsel)
    me.edges.foreach_set('select', [bool(vsel[a] and vsel[b]) for a, b in (e_.vertices for e_ in me.edges)])
    me.polygons.foreach_set('select', fsel)
    nsel = sum(p_.select for p_ in me.polygons)
    if nsel == 0:
        raise SystemExit('creature: the mouth holds no carved face below its lip line (check hinge, front, w, floor)')
    kfm_ = body.vertex_groups.get('keep_fine') or body.vertex_groups.new(name='keep_fine')
    kfm_.add(
        [
            int(i)
            for i in np.nonzero(
                (Q_[:, 1] < h_[1]) & (np.abs(Q_[:, 2] - lip_) < 0.05) & (np.abs(Q_[:, 0]) < half_ + 0.03)
            )[0]
        ],
        1.0,
        'REPLACE',
    )
    skin_ = not MO.get('rigid')
    me.polygons.foreach_set('select', [False] * len(me.polygons))
    if skin_:
        me.vertices.foreach_set('select', [False] * len(me.vertices))
        me.edges.foreach_set('select', [False] * len(me.edges))
    if skin_:
        jw = body
        tilt_ = (h_[2] - f_[2]) / (h_[1] - f_[1]) if abs(h_[1] - f_[1]) > 1e-6 else 0.0
        y0_ = float(Q_[inj, 1].min()) - 0.02 if inj.any() else float(f_[1]) - 0.05
        J['jaw_spec'] = {
            'lip': float(f_[2] + tilt_ * (y0_ - f_[1])),
            'lip_tilt': float(tilt_),
            'box': [-wb_, wb_, y0_, float(h_[1]), float(fl_), float(max(h_[2], f_[2]) + 0.25 * abs(span_))],
            'hinge_y': float(h_[1]),
            'fade': float(MO.get('fade', max(0.02, 0.3 * abs(span_)))),
            'corner': float(MO.get('corner', 0.35 * w_)),
        }
        if MO.get('smile'):
            J['jaw_spec']['smile'] = [float(v) for v in MO['smile']]
    else:
        for o in sc.objects:
            o.select_set(False)
        me.polygons.foreach_set('select', fsel)
        body.select_set(True)
        bpy.context.view_layer.objects.active = body
        bpy.ops.object.mode_set(mode='EDIT')
        bpy.ops.mesh.select_mode(type='FACE')
        bpy.ops.mesh.separate(type='SELECTED')
        bpy.ops.object.mode_set(mode='OBJECT')
        jw = next(o for o in sc.objects if o.type == 'MESH' and o.name.startswith('body.'))
        jw.name = 'jaw'
        jw.data.name = 'jaw'
        jw['bone'] = 'jaw'
    for o in sc.objects:
        o.select_set(False)
    J['jaw'] = [list(map(float, h_)), list(map(float, [0.0, f_[1], (h_[2] + f_[2]) / 2]))]
    parent['jaw'] = MO.get('parent', 'head')
    skip.append('jaw')
    L_ = abs(span_)
    mid_ = (h_ + f_) / 2
    wm_ = (w_ + wb_) / 2

    def lid(o, nm, bn):
        bm = bmesh.new()
        bm.from_mesh(o.data)
        bnd = [e_ for e_ in bm.edges if e_.is_boundary]
        if not bnd:
            bm.free()
            return
        keep = {v for e_ in bnd for v in e_.verts}
        bmesh.ops.delete(bm, geom=[f_ for f_ in bm.faces], context='FACES_ONLY')
        bmesh.ops.delete(bm, geom=[v for v in bm.verts if v not in keep], context='VERTS')
        made = bmesh.ops.holes_fill(bm, edges=[e_ for e_ in bm.edges], sides=0)['faces']
        bmesh.ops.triangulate(bm, faces=made)
        bmesh.ops.delete(bm, geom=[e_ for e_ in bm.edges if not e_.link_faces], context='EDGES')
        for f_ in bm.faces:
            f_.smooth = True
        mc_ = Vector((0.0, float(mid_[1]), float(mid_[2])))
        for v in bm.verts:
            v.co = mc_ + Vector(((v.co.x - mc_.x) * 0.88, (v.co.y - mc_.y) * 0.9, (v.co.z - mc_.z) * 0.88))
        mm = bpy.data.meshes.new(nm)
        bm.to_mesh(mm)
        bm.free()
        lo = bpy.data.objects.new(nm, mm)
        sc.collection.objects.link(lo)
        m_ = mat(
            nm, MO.get('inside', [74, 30, 30]), 0.9, MO.get('inside') if MO.get('glow') else None, 0.0, glowtex=True
        )
        m_.use_backface_culling = False
        mm.materials.append(m_)
        lo['bone'] = bn

    if not skin_:
        lid(body, 'shape_mouthroof', 'head')
        lid(jw, 'shape_mouthfloor', 'jaw')

    def blob(nm, c_, r_, rgb, bn, rough=0.5, emit=None):
        bm = bmesh.new()
        bmesh.ops.create_uvsphere(bm, u_segments=20, v_segments=12, radius=1.0)
        for v in bm.verts:
            v.co = Vector((v.co.x * r_[0] + c_[0], v.co.y * r_[1] + c_[1], v.co.z * r_[2] + c_[2]))
        mm = bpy.data.meshes.new(nm)
        bm.to_mesh(mm)
        bm.free()
        mm.polygons.foreach_set('use_smooth', [True] * len(mm.polygons))
        o = bpy.data.objects.new(nm, mm)
        sc.collection.objects.link(o)
        mm.materials.append(mat(nm, rgb, rough, emit, 0.3, None, 'rock' if emit else 'hide', glowtex=True))
        o['bone'] = bn
        return o

    cv_ = MO.get('cave')
    cvo_ = cv_[3:5] if cv_ and len(cv_) >= 5 else [0.0, 0.0]
    blob(
        'shape_mouth',
        [0, mid_[1] + 0.12 * L_ + float(cvo_[0]), mid_[2] + 0.03 * L_ + float(cvo_[1])],
        [float(cv_[0]), float(cv_[1]), float(cv_[2])] if cv_ else [wm_ * 0.75, L_ * 0.36, max(0.012, 0.13 * L_)],
        MO.get('inside', [74, 30, 30]),
        'head',
        0.9,
        MO.get('inside') if MO.get('glow') else None,
    )
    TA_ = MO.get('tongue_at') or {}
    tr_ = [
        wm_ * float(TA_.get('wide', 0.5)),
        L_ * float(TA_.get('long', 0.3)),
        max(0.005, float(TA_.get('thick', 0.06)) * L_),
    ]
    ty_ = mid_[1] + float(TA_.get('back', 0.14)) * L_
    tl_z = h_[2] + (f_[2] - h_[2]) * float(np.clip((h_[1] - ty_) / span_, 0, 1))
    tl_z = min(tl_z, float(f_[2]))
    tz_ = tl_z - tr_[2] - float(TA_.get('gap', 0.15)) * tr_[2]
    if tz_ + tr_[2] > tl_z - 0.0005:
        raise SystemExit(
            "creature: S1141: the tongue's top (z %.4f) stands above the lip line (z %.4f): it must lie on the lower jaw (L1004)"
            % (tz_ + tr_[2], tl_z)
        )
    blob('shape_tongue', [0, ty_, tz_], tr_, MO.get('tongue', [150, 56, 66]), 'jaw', 0.35)
    wt_g = min(w_, wb_ - float(MO.get('corner', 0.35 * w_))) if MO.get('smile') else w_
    if skin_ and MO.get('gum'):
        g_ = MO['gum'] if isinstance(MO['gum'], dict) else {}
        blob(
            'shape_gum',
            [0, f_[1] + float(g_.get('back', 0.3)) * L_, f_[2] - float(g_.get('down', 0.12)) * L_],
            [
                wt_g * float(g_.get('wide', 0.9)),
                L_ * float(g_.get('long', 0.32)),
                max(0.004, float(g_.get('thick', 0.07)) * L_),
            ],
            MO.get('inside', [74, 30, 30]),
            'jaw',
            0.9,
        )
    nt_ = int(MO.get('teeth', 6))
    tl_ = float(MO.get('tooth', 0.12 * L_))
    tc_ = MO.get('tooth_color', [222, 206, 172])

    def rim(o, below=0.0):
        if skin_:
            Pq = np.zeros(len(body.data.vertices) * 3)
            body.data.vertices.foreach_get('co', Pq)
            Pq = Pq.reshape(-1, 3)
            tq = np.clip((h_[1] - Pq[:, 1]) / span_, 0, 1)
            lz = h_[2] + (f_[2] - h_[2]) * tq - below
            if sm_:
                lz = lz + float(sm_[1]) * np.maximum(
                    0.0, np.abs(Pq[:, 0]) - float(sm_[0])
                )
            P = Pq[
                (np.abs(Pq[:, 2] - lz) < max(0.006, 0.04 * abs(span_))) & (Pq[:, 1] < h_[1]) & (np.abs(Pq[:, 0]) < wb_)
            ]
        else:
            bm = bmesh.new()
            bm.from_mesh(o.data)
            P = np.array([v.co[:] for e_ in bm.edges if e_.is_boundary for v in e_.verts])
            bm.free()
        if skin_ and len(P):
            kx = np.round(P[:, 0] / 0.004)
            keep = np.zeros(len(P), bool)
            for k_ in np.unique(kx):
                i_ = np.nonzero(kx == k_)[0]
                keep[i_[np.argmin(P[i_, 1])]] = True
            P = P[keep]
        P = P[P[:, 1] < h_[1] - 0.25 * span_] if len(P) else P
        return P

    def cone(nm, base, dirz, ln, r, bn):
        bm = bmesh.new()
        bmesh.ops.create_cone(bm, cap_ends=True, segments=10, radius1=r, radius2=0.0, depth=ln)
        for v in bm.verts:
            v.co = Vector((v.co.x + base[0], v.co.y + base[1], dirz * v.co.z + base[2] + dirz * ln / 2))
        if dirz < 0:
            bmesh.ops.reverse_faces(bm, faces=bm.faces[:])
        mm = bpy.data.meshes.new(nm)
        bm.to_mesh(mm)
        bm.free()
        mm.polygons.foreach_set('use_smooth', [True] * len(mm.polygons))
        o = bpy.data.objects.new(nm, mm)
        sc.collection.objects.link(o)
        mm.materials.append(mat(nm, tc_, 0.3, None, 0.3, None, MO.get('tooth_tex', 'rock')))
        o['bone'] = bn

    gp_ = float(MO.get('gap', 0.0))
    tk_ = float(MO.get('tuck', 0.0))
    wt_ = min(w_, wb_ - float(MO.get('corner', 0.35 * w_))) if sm_ else w_
    for row, o_, dz, bn in (('up', body, -1, 'head'), ('lo', jw, 1, 'jaw')):
        P = rim(o_, gp_ if row == 'lo' else 0.0)
        if not len(P):
            continue
        P = P[np.abs(P[:, 0]) < wt_ * 0.95]
        if not len(P):
            continue
        n_r = nt_ - 1 if (gp_ and row == 'lo') else nt_
        if row == 'lo' and 'teeth_lo' in MO:
            n_r = int(MO['teeth_lo'])
        for k in range(n_r):
            xk = ((k + (1.0 if n_r < nt_ else 0.5)) / nt_ - 0.5) * 2 * wt_ * 0.85
            c_ = P[np.argmin(np.abs(P[:, 0] - xk) + 3 * np.maximum(0, P[:, 1] - P[:, 1].min()) * 0.2)]
            big_ = MO.get('fangs', True) and k in (0, nt_ - 1)
            ln_ = tl_ * (1.7 if big_ else 1.0) * (1.0 if row == 'up' else 0.8)
            base = [
                c_[0] * 0.9,
                c_[1] + 0.35 * tl_ + tk_,
                c_[2] - dz * 0.25 * ln_ + (0.5 * tk_ if row == 'up' else 0.0),
            ]
            cone('shape_tooth_%s%d' % (row, k), base, dz, ln_, ln_ * 0.28, bn)
    print(
        'creature: mouth %s, %d faces on the lower jaw, %d teeth a lip'
        % ('in the skin (jaw.py weights it)' if skin_ else 'cut rigid', nsel, nt_)
    )

mats = {}
for L in limbs:
    sd = L['side']
    nb = int(L.get('bones', len(L['pts']) - 1))
    C, u = curve(L['pts'], int(L.get('rings', 64)))
    rr = np.interp(u, np.linspace(0, 1, len(L['r'])), L['r'])
    kp_ = L['pts'][1:] if L.get('root_in') else L['pts']
    if L.get('root_in'):
        nb = int(L.get('bones', len(kp_) - 1))
    Ck_ = curve(kp_, 64)[0] if L.get('root_in') else C
    if 'bones' in L:
        knots = [Ck_[int(round(i * (len(Ck_) - 1) / nb))] for i in range(nb + 1)]
    else:
        knots = [np.array(p, float) for p in kp_]
    names = (
        list(L['names'])[:nb]
        if L.get('names')
        else ['%s_%d%s' % (L['name'], i + 1, ('.' + sd) if sd else '') for i in range(nb)]
    )
    for i, n_ in enumerate(names):
        J[n_] = [list(map(float, knots[i])), list(map(float, knots[i + 1]))]
        par = L.get('parent', 'pelvis')
        if sd == 'R' and par.endswith('.L'):
            par = mirror_name(par)
        parent[n_] = names[i - 1] if i else par
    if L.get('carved') and L.get('skin', True) is False:
        skip.extend(names)
    if L.get('carved'):
        continue
    skip.extend(names)
    ks = [0.0]
    for i in range(nb):
        ks.append(ks[-1] + float(np.linalg.norm(knots[i + 1] - knots[i])))
    ks = np.array(ks) / ks[-1]
    bm = bmesh.new()
    NC = int(L.get('around', 14))
    rings = []
    T = np.gradient(C, axis=0)
    T /= np.linalg.norm(T, axis=1)[:, None]
    ref = np.array([0, 0, 1.0]) if abs(T[0][2]) < 0.9 else np.array([1.0, 0, 0])
    nrm = np.cross(T[0], ref)
    nrm /= np.linalg.norm(nrm)
    tip = L.get('tip', 'claw')
    if L['name'] in _handed and tip == 'claw':
        tip = 'round'
        print('creature: limb %s carries a built hand: its tip is round, not a claw (L802)' % L['name'])
    FL_ = (
        [
            np.interp(u, np.linspace(0, 1, len(v)), [float(q) for q in v])
            if isinstance(v, list)
            else np.full(len(u), float(v))
            for v in L['flat']
        ]
        if L.get('flat')
        else None
    )
    for i, (c_, t_, r_) in enumerate(zip(C, T, rr)):
        nrm = nrm - t_ * (nrm @ t_)
        nrm /= np.linalg.norm(nrm)
        bn = np.cross(t_, nrm)
        if tip == 'round' and u[i] > 0.9:
            r_ = r_ * math.sqrt(max(0.05, 1 - ((u[i] - 0.9) / 0.1) ** 2))
        offs = [r_ * (math.cos(2 * math.pi * j / NC) * nrm + math.sin(2 * math.pi * j / NC) * bn) for j in range(NC)]
        if FL_:
            xa_ = np.array([1.0, 0, 0]) - t_ * t_[0]
            xa_ = xa_ / max(float(np.linalg.norm(xa_)), 1e-9)
            tk_ = float(FL_[1][i])
            wk_ = float(FL_[0][i])
            if L.get('flat_thin'):
                ya_ = np.array(L['flat_thin'], float) * (np.array([-1.0, 1.0, 1.0]) if sd == 'R' else 1.0)
                ya_ = ya_ - t_ * float(t_ @ ya_)
                ya_ = ya_ / max(float(np.linalg.norm(ya_)), 1e-9)
                offs = [ya_ * float(o_ @ ya_) * tk_ + (o_ - ya_ * float(o_ @ ya_)) * wk_ for o_ in offs]
            else:
                offs = [xa_ * float(o_ @ xa_) * wk_ + (o_ - xa_ * float(o_ @ xa_)) * tk_ for o_ in offs]
        rings.append([bm.verts.new(c_ + o_) for o_ in offs])
    for i in range(len(rings) - 1):
        for j in range(NC):
            bm.faces.new((rings[i][j], rings[i][(j + 1) % NC], rings[i + 1][(j + 1) % NC], rings[i + 1][j]))
    end = C[-1] + T[-1] * (rr[-1] * (2.5 if tip == 'claw' else 0.6))
    end[2] = max(end[2], min(C[-1][2], 0.002))
    ev = bm.verts.new(end)
    for j in range(NC):
        bm.faces.new((rings[-1][j], rings[-1][(j + 1) % NC], ev))
    bm.faces.new(list(reversed(rings[0])))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.verts.index_update()
    ring_idx = [[v.index for v in ring] for ring in rings] + [[ev.index]]
    nm = 'limb_%s%s' % (L['name'], ('.' + sd) if sd else '')
    mm = bpy.data.meshes.new(nm)
    bm.to_mesh(mm)
    bm.free()
    mm.polygons.foreach_set('use_smooth', [True] * len(mm.polygons))
    o = bpy.data.objects.new(nm, mm)
    sc.collection.objects.link(o)
    key = (tuple(L.get('color', [40, 38, 44])), float(L.get('rough', 0.5)), tuple(L.get('emit') or ()), L.get('tex'))
    if not paint_part(o, L, [C[i] for i in range(len(rings)) for _ in range(NC)] + [C[-1]]):
        if key not in mats:
            mats[key] = mat(
                'limb%d' % len(mats),
                list(key[0]),
                key[1],
                L.get('emit'),
                0.2 if key[1] < 0.6 else 0.0,
                None,
                L.get('tex'),
                glowtex=bool(L.get('tex')),
            )
        mm.materials.append(mats[key])
    G = [o.vertex_groups.new(name=n_) for n_ in names]
    pg = o.vertex_groups.new(name=parent[names[0]])
    for i, idx in enumerate(ring_idx):
        uu = u[min(i, len(u) - 1)] if i < len(rings) else 1.0
        b = int(np.clip(np.searchsorted(ks, uu, side='right') - 1, 0, nb - 1))
        span = ks[b + 1] - ks[b]
        f = (uu - ks[b]) / max(span, 1e-6)
        w = {b: 1.0}
        if f < 0.2 and b > 0:
            a = 0.5 + 0.5 * f / 0.2
            w = {b: a, b - 1: 1 - a}
        elif f > 0.8 and b < nb - 1:
            a = 0.5 + 0.5 * (1 - f) / 0.2
            w = {b: a, b + 1: 1 - a}
        if b == 0 and f < 0.15:
            w = {0: 0.5 + 0.5 * f / 0.15}
            pg.add(idx, 1 - w[0], 'REPLACE')
        for k_, w_ in w.items():
            G[k_].add(idx, w_, 'REPLACE')
    o['own_weights'] = True
    if L.get('weld_to'):
        WELDTO_.append((o, L, nm, list(names)))
        continue
    if L.get('weld'):
        if PM_ is None or not mm.materials or mm.materials[0] != PM_:
            raise SystemExit('creature: limb %s welds only when painted from the art ("paint": true or "views")' % nm)
        bpy.ops.object.select_all(action='DESELECT')
        bpy.context.view_layer.objects.active = body
        body.select_set(True)
        nb0_ = len(body.data.vertices)
        keep_ = body.data.copy()

        def _islands(me_, drop=False):
            bi_ = bmesh.new()
            bi_.from_mesh(me_)
            bi_.verts.ensure_lookup_table()
            seen_ = set()
            comps_ = []
            for v0_ in bi_.verts:
                if v0_.index in seen_:
                    continue
                st_ = [v0_]
                seen_.add(v0_.index)
                c_ = []
                while st_:
                    v_ = st_.pop()
                    c_.append(v_)
                    for e_ in v_.link_edges:
                        w_ = e_.other_vert(v_)
                        if w_.index not in seen_:
                            seen_.add(w_.index)
                            st_.append(w_)
                comps_.append(c_)
            if not drop:
                bi_.free()
                return len(comps_)
            lim_ = max(200, 0.003 * len(bi_.verts))
            crumbs_ = [v_ for c_ in comps_ if len(c_) < lim_ for v_ in c_]
            if crumbs_:
                bmesh.ops.delete(bi_, geom=crumbs_, context='VERTS')
                bi_.to_mesh(me_)
                me_.update()
            n_ = sum(1 for c_ in comps_ if len(c_) >= lim_)
            bi_.free()
            return n_

        ni0_ = _islands(body.data)

        def _union(me_, tolerant):
            old_ = body.data
            body.data = me_
            if old_ is not keep_ and old_ is not me_:
                bpy.data.meshes.remove(old_)
            wm_ = body.modifiers.new('weld', 'BOOLEAN')
            wm_.operation = 'UNION'
            wm_.solver = 'EXACT'
            wm_.object = o
            if tolerant:
                wm_.use_hole_tolerant = True
            bpy.ops.object.modifier_apply(modifier='weld')
            ni1_ = _islands(body.data, True)
            n1_ = len(body.data.vertices)
            ok_ = n1_ >= 0.8 * nb0_ and ni1_ <= ni0_
            if not ok_:
                print('creature: limb %s union: %d islands before, %d after' % (nm, ni0_, ni1_))
            if ok_:
                kp_ = _weld_kept()
                if kp_ < 0.9:
                    ok_ = False
                    print(
                        'creature: limb %s union kept the body but only %.0f%% of the arm past the elbow (L982)'
                        % (nm, 100 * kp_)
                    )
            return ok_, n1_

        def _weld_kept():
            from scipy.spatial import cKDTree as _KDk

            Mt_ = np.array(o.matrix_world)
            Mb_ = np.array(body.matrix_world)
            nt_ = len(o.data.vertices)
            Pt_ = np.zeros(nt_ * 3)
            o.data.vertices.foreach_get('co', Pt_)
            Pt_ = Pt_.reshape(-1, 3) @ Mt_[:3, :3].T + Mt_[:3, 3]
            nb_ = len(body.data.vertices)
            Pb_ = np.zeros(nb_ * 3)
            body.data.vertices.foreach_get('co', Pb_)
            Pb_ = Pb_.reshape(-1, 3) @ Mb_[:3, :3].T + Mb_[:3, 3]
            r0_ = np.linalg.norm(
                Pt_
                - np.asarray(L['pts'][0], float)
                * ([-1.0, 1.0, 1.0] if Pt_[:, 0].mean() * float(L['pts'][-1][0]) < 0 else 1.0),
                axis=1,
            )
            far_ = r0_ > 0.55 * r0_.max()
            if not far_.any() or not nb_:
                return 1.0
            return float((_KDk(Pb_).query(Pt_[far_])[0] < 0.003).mean())

        ok_, nb1_ = _union(body.data, False)
        if not ok_:
            bc_ = bmesh.new()
            bc_.from_mesh(keep_)
            bmesh.ops.remove_doubles(bc_, verts=bc_.verts[:], dist=1e-5)
            bnd_ = [e_ for e_ in bc_.edges if e_.is_boundary]
            if bnd_:
                bmesh.ops.holes_fill(bc_, edges=bnd_, sides=0)
            bmesh.ops.recalc_face_normals(bc_, faces=bc_.faces[:])
            mc_ = keep_.copy()
            bc_.to_mesh(mc_)
            bc_.free()
            ok_, nb1_ = _union(mc_, False)
            print(
                'creature: limb %s weld retried on the closed skin (%d holes capped): %s'
                % (nm, len(bnd_), 'joined' if ok_ else 'not joined')
            )
        if not ok_:
            ok_, nb1_ = _union(keep_.copy(), True)
            print('creature: limb %s weld retried hole tolerant: %s' % (nm, 'joined' if ok_ else 'not joined'))
        if not ok_:
            Cl_, ul_ = curve(L['pts'], 80)
            rl_ = np.interp(ul_, np.linspace(0, 1, len(L['r'])), L['r'])
            from scipy.spatial import cKDTree as _KD2

            mk_ = keep_.copy()
            nk_ = len(mk_.vertices)
            Pk_ = np.zeros(nk_ * 3)
            mk_.vertices.foreach_get('co', Pk_)
            Pk_ = Pk_.reshape(-1, 3)
            ek_ = np.zeros(len(mk_.edges) * 2, int)
            mk_.edges.foreach_get('vertices', ek_)
            ek_ = ek_.reshape(-1, 2)
            el_ = float(np.median(np.linalg.norm(Pk_[ek_[:, 0]] - Pk_[ek_[:, 1]], axis=1))) if len(ek_) else 0.0
            dk_, ik_ = _KD2(Cl_).query(Pk_)
            for kf_ in (2.5, 4.0, 1.6):
                if ok_:
                    break
                near_ = dk_ < np.maximum(
                    kf_ * rl_[ik_], rl_[ik_] + 4 * el_
                )

                def _part(keep_near):
                    b_ = bmesh.new()
                    b_.from_mesh(mk_)
                    b_.verts.ensure_lookup_table()
                    gone_ = [f_ for f_ in b_.faces if any(near_[v_.index] for v_ in f_.verts) != keep_near]
                    bmesh.ops.delete(b_, geom=gone_, context='FACES')
                    m_ = keep_.copy()
                    b_.to_mesh(m_)
                    b_.free()
                    return m_

                if near_.any():
                    pc_ = _part(True)
                    rs_ = _part(False)
                    po_ = bpy.data.objects.new('weldpiece', pc_)
                    sc.collection.objects.link(po_)
                    bpy.ops.object.select_all(action='DESELECT')
                    bpy.context.view_layer.objects.active = po_
                    po_.select_set(True)
                    wm_ = po_.modifiers.new('weld', 'BOOLEAN')
                    wm_.operation = 'UNION'
                    wm_.solver = 'EXACT'
                    wm_.object = o
                    wm_.use_self = True
                    wm_.use_hole_tolerant = True
                    np0_ = len(pc_.vertices)
                    bpy.ops.object.modifier_apply(modifier='weld')
                    np1_ = len(po_.data.vertices)
                    old_ = body.data
                    body.data = rs_
                    if old_ is not keep_:
                        bpy.data.meshes.remove(old_)
                    bpy.ops.object.select_all(action='DESELECT')
                    body.select_set(True)
                    po_.select_set(True)
                    bpy.context.view_layer.objects.active = body
                    bpy.ops.object.join()
                    bj_ = bmesh.new()
                    bj_.from_mesh(body.data)
                    bnd_ = list({v_ for e_ in bj_.edges if e_.is_boundary for v_ in e_.verts})
                    bmesh.ops.remove_doubles(bj_, verts=bnd_, dist=1e-6)
                    bj_.to_mesh(body.data)
                    bj_.free()
                    nb1_ = len(body.data.vertices)
                    ok_ = (
                        np1_ >= 0.8 * np0_
                        and nb1_ >= 0.8 * nb0_
                        and _islands(body.data) <= ni0_
                        and _weld_kept() >= 0.9
                    )
                    print(
                        'creature: limb %s weld retried on the shoulder alone (%d skin points cut out, %.1f radii): %s'
                        % (nm, near_.sum(), kf_, 'joined' if ok_ else 'not joined')
                    )
            bpy.data.meshes.remove(mk_)
        if not ok_:
            bad_ = body.data
            body.data = keep_
            bpy.data.meshes.remove(bad_)
            if names[0] in skip:
                skip.remove(names[0])
            print(
                'creature: limb %s NOT welded: no union joined it to the body (%d of %d points, the carve is not one closed skin); the tube stays, the shoulder skin rides %s'
                % (nm, nb1_, nb0_, names[0])
            )
            continue
        bme_ = body.data
        nv_ = len(bme_.vertices)
        Pw_ = np.zeros(nv_ * 3)
        bme_.vertices.foreach_get('co', Pw_)
        Pw_ = Pw_.reshape(-1, 3)
        Nw_ = np.zeros(nv_ * 3)
        bme_.vertices.foreach_get('normal', Nw_)
        Nw_ = Nw_.reshape(-1, 3)
        from scipy.spatial import cKDTree as _KD

        fk_ = 1.0
        if FL_:
            fk_ = max([1.0, float(np.max(FL_[0])), float(np.max(FL_[1]))])
        dd_, ii_ = _KD(C).query(Pw_)
        if FL_:
            T_ = np.gradient(C, axis=0)
            T_ /= np.linalg.norm(T_, axis=1)[:, None]
            o_ = Pw_ - C[ii_]
            t_ = T_[ii_]
            o_ = o_ - t_ * (o_ * t_).sum(1)[:, None]
            xa_ = np.array([1.0, 0, 0]) - t_ * t_[:, :1]
            xa_ /= np.maximum(np.linalg.norm(xa_, axis=1), 1e-9)[:, None]
            ox_ = (o_ * xa_).sum(1)
            orr_ = np.linalg.norm(o_ - xa_ * ox_[:, None], axis=1)
            dd_ = np.sqrt((ox_ / FL_[0][ii_]) ** 2 + (orr_ / FL_[1][ii_]) ** 2)
        on_ = (dd_ < 1.3 * rr[ii_]) & (np.linalg.norm(Pw_ - C[0], axis=1) > 0.8 * rr[0])
        if on_.any() and 'paint_at' in bme_.attributes:

            def _get(nm_, k_):
                A_ = np.zeros(nv_ * k_)
                bme_.attributes[nm_].data.foreach_get('vector' if k_ == 3 else 'value', A_)
                return A_.reshape(-1, 3) if k_ == 3 else A_

            def _set(nm_, A_, k_):
                bme_.attributes[nm_].data.foreach_set('vector' if k_ == 3 else 'value', A_.ravel())

            pa_ = _get('paint_at', 3)
            pa_[on_] = C[ii_[on_]] + 0.5 * (Pw_[on_] - C[ii_[on_]])
            if L.get('paint') == 'side':
                pa_[on_, 1:] = Pw_[on_, 1:]
            _set('paint_at', pa_, 3)
            if 'rest' in bme_.attributes and bme_.attributes['rest'].domain == 'POINT':
                re_ = _get('rest', 3)
                re_[on_] = Pw_[on_]
                _set('rest', re_, 3)
            sdp_ = L.get('paint') == 'side'
            pn_ = _get('paint_n', 3)
            if L.get('paint') == 'views':
                pn_[on_] = Nw_[on_]
            elif L.get('paint') == 'side':
                pn_[on_] = np.stack(
                    [np.where(Pw_[on_][:, 0] >= 0, 1.0, -1.0), np.zeros(int(on_.sum())), np.zeros(int(on_.sum()))], 1
                )
            else:
                pn_[on_] = np.array([0.0, -1.0, 0.0])
            _set('paint_n', pn_, 3)
            for vn_ in VIS_:
                if vn_ in bme_.attributes:
                    vv_ = _get(vn_, 1)
                    vv_[on_] = (
                        1.0
                        if (
                            (
                                L.get('paint') in ('views', 'side')
                                and (
                                    L.get('paint_views') is None or int(vn_[4:]) in [int(v_) for v_ in L['paint_views']]
                                )
                            )
                            or vn_ == 'vis_0'
                        )
                        else 0.0
                    )
                    _set(vn_, vv_, 1)
            pa_ = _get('paint_at', 3)
            pn_ = _get('paint_n', 3)
            bad_ = (dd_ < 2.0 * fk_ * rr[ii_]) & (
                (np.linalg.norm(pn_, axis=1) < 0.5) | (np.linalg.norm(pa_ - Pw_, axis=1) > 0.03)
            )
            if bad_.any() and (~bad_).any():
                ok_ = np.nonzero(~bad_)[0]
                _, jj_ = _KD(Pw_[ok_]).query(Pw_[bad_])
                src_ = ok_[jj_]
                pa_[bad_] = pa_[src_]
                pn_[bad_] = pn_[src_]
                _set('paint_at', pa_, 3)
                _set('paint_n', pn_, 3)
                for vn_ in VIS_:
                    if vn_ in bme_.attributes:
                        vv_ = _get(vn_, 1)
                        vv_[bad_] = vv_[src_]
                        _set(vn_, vv_, 1)
                if 'rest' in bme_.attributes and bme_.attributes['rest'].domain == 'POINT':
                    re_ = _get('rest', 3)
                    re_[bad_] = Pw_[bad_]
                    _set('rest', re_, 3)
            print(
                "creature: limb %s: %d welded points painted again as the tube, %d seam points given their neighbour's paint"
                % (nm, on_.sum(), int(bad_.sum()))
            )
        for g_ in list(o.vertex_groups):
            o.vertex_groups.remove(g_)
        bpy.data.meshes.remove(keep_)
        bpy.data.objects.remove(o)
        bmw = bmesh.new()
        bmw.from_mesh(body.data)
        root_ = Vector(C[0])
        Rw_ = float(L.get('ease', 2.2)) * float(max(L['r']))
        vw_ = [v for v in bmw.verts if (v.co - root_).length < Rw_]
        fw_ = [min(1.0, max(0.0, 1.0 - (v.co - root_).length / Rw_)) for v in vw_]
        fw_ = [f_ * f_ * (3 - 2 * f_) for f_ in fw_]
        for _ in range(8):
            mv_ = [
                (
                    v,
                    v.co.copy(),
                    sum((e_.other_vert(v).co for e_ in v.link_edges), Vector()) / max(1, len(v.link_edges)),
                )
                for v in vw_
            ]
            for (v, c0_, av_), f_ in zip(mv_, fw_):
                v.co = c0_ + (av_ - c0_) * (0.5 * f_)
        bmw.to_mesh(body.data)
        bmw.free()
        for n_ in names:
            if n_ in skip:
                skip.remove(n_)
        print('creature: limb %s welded into the body, %d seam points eased' % (nm, len(vw_)))
for hg in HANDS_:
    H = hg['H']
    A = hg['A']
    sd = hg['sd']
    W, d, n, a = hg['W'], hg['d'], hg['n'], hg['a']
    HL, pw, pt = hg['HL'], hg['pw'], hg['pt']
    sfx = ('.' + sd) if sd else ''
    pre = H.get('name', '')
    nf = int(H.get('fingers', 4))
    nj = int(H.get('joints', 3))
    nbA = int(
        A.get('bones', len(A['pts']) - (2 if A.get('root_in') else 1))
    )
    armb = (
        (mirror_name(A['names'][nbA - 1]) if sd == 'R' and A.get('mirror', True) else A['names'][nbA - 1])
        if A.get('names')
        else '%s_%d%s' % (A['name'], nbA, sfx)
    )
    pl = HL * float(H.get('palm_share', 0.46))
    fl = HL - pl
    sp = pw / nf
    fr = min(float(H.get('finger_r', 0.38)) * sp, 0.45 * pt)
    K = W + d * pl
    lens = {
        1: [1.0],
        2: [1.0, 0.95],
        3: [0.95, 1.0, 0.9],
        4: [0.92, 1.0, 0.95, 0.8],
        5: [0.9, 1.0, 0.96, 0.86, 0.72],
    }.get(nf, [1.0] * nf)
    if H.get('lens'):
        lens = [
            float(x_) for x_ in H['lens']
        ]
    _bend = H.get(
        'bend', [5.0, 10.0]
    )
    shares = {2: [0.55, 0.45], 3: [0.44, 0.32, 0.24], 4: [0.36, 0.26, 0.22, 0.16]}.get(nj, [1.0 / nj] * nj)
    blobs = []
    segs = []
    bones_ = []
    claws = []

    def bone(nm, h_, t_, par):
        J[nm] = [list(map(float, h_)), list(map(float, t_))]
        parent[nm] = par
        bones_.append(nm)

    def blob(c, ax, rr):
        blobs.append((np.asarray(c, float), ax, rr))

    pb = pre + 'palm_1' + sfx
    bone(pb, W, K, armb)
    _pb = H.get('palm_blob', [0.62, 0.53, 0.5])
    _wb = H.get(
        'wrist_blob'
    )
    blob(W + d * pl * 0.52, (d, a, n), (pl * _pb[0], pw * _pb[1], pt * _pb[2]))
    if _wb:
        blob(W + d * pl * 0.08, (d, a, n), (pl * _wb[0], pw * _wb[1], pt * _wb[2]))
    else:
        blob(
            W + d * (-pt * float(H.get('wrist_t', 0.46)) * 0.5 if H.get('round_wrist') else pl * 0.08),
            (d, a, n),
            (
                max(pl * 0.32, pt * float(H.get('wrist_t', 0.46)) * 0.9) if H.get('round_wrist') else pl * 0.32,
                pw * float(H.get('wrist_w', 0.42)),
                pt * float(H.get('wrist_t', 0.46)),
            ),
        )
    for _b in H.get(
        'blobs', []
    ):
        blob(W + d * _b[0] + a * _b[1] + n * _b[2], (d, a, n), tuple(map(float, _b[3:6])))
    segs.append((pb, W - d * 0.1 * pl, K - d * 0.1 * pl, pt * 0.5))

    def digit(base, dirv, ln, rr0, nm, curlto, bend0):
        p = base
        cur = dirv
        par = pb
        for j in range(nj):
            gb_ = float(H.get('grip', 0)) if nm != 'thumb' else 0.0
            cur = _toward(cur, curlto, gb_ if gb_ else (bend0 if j == 0 else _bend[1]))
            q = p + cur * ln * shares[j]
            rj = rr0 * (1 - 0.09 * j)
            bn = '%s%s_%d%s' % (pre, nm, j + 1, sfx)
            bone(bn, p, q, par)
            par = bn
            nn = _perp(curlto, cur)
            aa = _unit(np.cross(cur, nn))
            fd_ = 1.0 if nm == 'thumb' else float(H.get('finger_deep', 1.0))
            blob((p + q) / 2, (cur, aa, nn), (float(np.linalg.norm(q - p)) / 2 + 0.5 * rj, rj, rj * 0.9 * fd_))
            kk_ = float(H.get('knuckle', 1.1))
            blob(p - nn * rj * 0.12, (cur, aa, nn), (rj * kk_, rj * kk_, rj * (kk_ - 0.05) * fd_))
            segs.append((bn, p, q, rj))
            p = q
        tb = '%s%s_%d%s' % (pre, nm, nj + 1, sfx)
        bone(tb, p, p + cur * rj * 0.6, par)
        if nm != 'thumb':
            tips_.append((p, rj))
        if float(H.get('claw', 0)) > 0:
            claws.append((par, p, cur, float(H['claw']) * ln, rj * 0.85))

    tips_ = []
    for i in range(nf):
        off = ((nf - 1) / 2 - i) * sp
        Ki = K + a * off - d * 0.2 * pl * (2 * off / pw) ** 2
        dv = _unit(
            d
            + a
            * math.tan(
                math.radians(
                    float(H['splay_each'][i]) if 'splay_each' in H else float(H.get('splay', 7)) * off / (pw / 2)
                )
            )
        )
        digit(Ki, dv, fl * lens[i], fr * (1 - 0.05 * abs(i - (nf - 1) / 2)), 'finger%d' % (i + 1), n, _bend[0])
    if nf > 1 and not H.get('mitten'):
        gp_ = min(
            float(np.linalg.norm(tips_[i][0] - tips_[i + 1][0])) - tips_[i][1] - tips_[i + 1][1]
            for i in range(len(tips_) - 1)
        )
        print(
            'creature: hand %s%s fingertip gap %.1f mm (L981: half a finger radius, %.1f mm, at least)'
            % (pre, sd, 1000 * gp_, 500 * fr)
        )
        if gp_ < 0.5 * fr:
            raise SystemExit(
                'creature: hand %s%s fingers fuse into a paddle: the tips stand %.1f mm apart, under half a finger radius (L981). Raise "splay" or "width", or lower "finger_r"; `"mitten": "why"` when the art draws a mitt'
                % (pre, sd, 1000 * gp_)
            )
    if H.get('thumb', True):
        T0 = (
            W + d * pl * float(H.get('thumb_at', 0.2)) + a * ((nf - 1) / 2 + 0.95) * sp + n * pt * 0.18
        )
        if H.get('thumb_off'):
            T0 = T0 + np.array(H['thumb_off'], float) * [
                (-1.0 if sd == 'R' else 1.0),
                1.0,
                1.0,
            ]
        tw_ = [float(q_) for q_ in H.get('thumb_dir', [0.55, 0.75, 0.3])]
        tv_ = _unit(tw_[0] * d + tw_[1] * a + tw_[2] * n)
        if 'thumb_angle' in H:
            ta_ = math.radians(float(H['thumb_angle']))
            wa_, wn_ = H.get('thumb_lean', [0.75, 0.3])
            tv_ = _unit(
                d * math.cos(ta_) + _unit(wa_ * a + wn_ * n) * math.sin(ta_)
            )
        digit(
            T0, tv_, fl * float(H.get('thumb_len', 0.75)), fr * float(H.get('thumb_r', 1.12)), 'thumb', n - a * 0.7, 8.0
        )
        if float(H.get('thumb_web', 1.0)) > 0:
            tr_ = fr * float(H.get('thumb_r', 1.12))
            M0_ = W + d * pl * max(float(H.get('thumb_at', 0.2)), 0.3) + a * pw * 0.22
            e1_ = T0 + tv_ * tr_ * 0.8 - M0_
            ln_ = float(np.linalg.norm(e1_))
            e1_ = _unit(e1_)
            e3_ = _perp(n, e1_)
            blob(
                (M0_ + T0 + tv_ * tr_ * 0.8) / 2,
                (e1_, _unit(np.cross(e3_, e1_))),
                (ln_ / 2 + tr_ * 0.5, tr_ * 1.25 * float(H.get('thumb_web', 1.0)), max(tr_ * 1.05, pt * 0.4)),
            )
    bm = bmesh.new()
    for c, ax, rr in blobs:
        e2 = np.cross(ax[0], ax[1])
        M = Matrix([[ax[0][k] * rr[0], ax[1][k] * rr[1], e2[k] * rr[2], c[k]] for k in range(3)] + [[0, 0, 0, 1]])
        bmesh.ops.create_uvsphere(bm, u_segments=16, v_segments=10, radius=1.0, matrix=M)
    nm = 'chand_%s%s' % (pre, sd)
    hm = bpy.data.meshes.new(nm)
    bm.to_mesh(hm)
    bm.free()
    ho = bpy.data.objects.new(nm, hm)
    sc.collection.objects.link(ho)
    bpy.ops.object.select_all(action='DESELECT')
    ho.select_set(True)
    bpy.context.view_layer.objects.active = ho
    rm = ho.modifiers.new('rm', 'REMESH')
    rm.mode = 'VOXEL'
    rm.voxel_size = float(H.get('voxel', 0)) or max(fr / 3.2, 0.0012)
    bpy.ops.object.modifier_apply(modifier='rm')
    sm = ho.modifiers.new('sm', 'CORRECTIVE_SMOOTH')
    sm.iterations = int(H.get('smooth', 6))
    sm.use_only_smooth = True
    bpy.ops.object.modifier_apply(modifier='sm')
    if H.get('tris'):
        dc = ho.modifiers.new('dc', 'DECIMATE')
        dc.ratio = min(1.0, float(H['tris']) / max(1, sum(len(p_.vertices) - 2 for p_ in ho.data.polygons)))
        bpy.ops.object.modifier_apply(modifier='dc')
    hm = ho.data
    hm.polygons.foreach_set('use_smooth', [True] * len(hm.polygons))
    V = np.zeros(len(hm.vertices) * 3)
    hm.vertices.foreach_get('co', V)
    V = V.reshape(-1, 3)
    Dd = []
    for _bn, p0, p1, rr in segs:
        e = p1 - p0
        t = np.clip((V - p0) @ e / max(float(e @ e), 1e-12), 0, 1)
        Dd.append(np.linalg.norm(V - (p0 + t[:, None] * e), axis=1) - rr)
    Dd = np.array(Dd)
    Ew = np.exp(-(Dd - Dd.min(0)) / (0.3 * fr))
    Ew[Ew < 0.05] = 0
    Ew /= Ew.sum(0)
    fa = np.clip(-((V - W) @ d) / (0.35 * pl), 0, 1)
    G = {bn: ho.vertex_groups.new(name=bn) for bn, *_ in segs}
    ga = ho.vertex_groups.new(name=armb)
    for k_, (bn, *_r) in enumerate(segs):
        for vi in np.nonzero(Ew[k_] > 0)[0]:
            G[bn].add([int(vi)], float(Ew[k_, vi] * (1 - fa[vi])), 'REPLACE')
    for vi in np.nonzero(fa > 0)[0]:
        ga.add([int(vi)], float(fa[vi]), 'REPLACE')
    ho['own_weights'] = True
    skip.extend(bones_)
    _holds = any(
        str(P_.get('bone', '')).startswith(pre + 'palm') and (str(P_.get('bone', '')).endswith(sfx) or P_.get('mirror'))
        for P_ in S.get('props', [])
    )
    if _holds and H.get('paint', True) and not H.get('color'):
        print(
            'creature: hand %s%s holds a prop, so it takes a flat colour, not the views: give the hand "color" (the skin) and "tex"'
            % (pre, sd)
        )
    if len(hg['src']) > 50 and H.get('paint', True) and not H.get('color') and not _holds:
        from scipy.spatial import cKDTree as _KD

        mid_ = hg['src'][_KD(hg['src']).query(V)[1]]
        if not paint_part(ho, {'paint': 'views'}, mid_, 0.0):
            hm.materials.append(mat(nm, H.get('color', [70, 62, 60]), 0.6))
    else:
        hm.materials.append(
            mat(nm, H.get('color', [70, 62, 60]), float(H.get('rough', 0.6)), None, 0.2, None, H.get('tex'))
        )
    for k_, (bn, p, cur, ln, rr) in enumerate(claws):
        bm = bmesh.new()
        bmesh.ops.create_cone(bm, cap_ends=True, segments=12, radius1=rr, radius2=0.0, depth=ln)
        Rm = Vector((0, 0, 1)).rotation_difference(Vector(cur)).to_matrix()
        for v in bm.verts:
            v.co = Rm @ v.co + Vector(p + cur * (ln / 2 - rr * 0.6) + _perp(n, cur) * rr * 0.25)
        cn = 'prop_%sclaw_%d%s' % (pre, k_, sfx)
        cm = bpy.data.meshes.new(cn)
        bm.to_mesh(cm)
        bm.free()
        co_ = bpy.data.objects.new(cn, cm)
        sc.collection.objects.link(co_)
        cm.polygons.foreach_set('use_smooth', [True] * len(cm.polygons))
        ck = (tuple(H.get('claw_color', [214, 204, 180])), 0.35, ())
        if ck not in mats:
            mats[ck] = mat('claw%d' % len(mats), list(ck[0]), 0.35, None, 0.3)
        cm.materials.append(mats[ck])
        co_['bone'] = bn
    G_ = W + d * pl * 0.85 + n * (pt * 0.5 + fr * 1.8)
    print(
        'creature: hand %s: %d bones, %d points; a held thing sits about [%.3f, %.3f, %.3f]'
        % (nm, len(bones_), len(hm.vertices), *G_)
    )
if S.get('tris') and len(body.data.polygons) > int(S['tris']):
    bpy.ops.object.select_all(action='DESELECT')
    body.select_set(True)
    bpy.context.view_layer.objects.active = body
    _dm = body.modifiers.new('pre_dec', 'DECIMATE')
    _dm.ratio = int(S['tris']) / len(body.data.polygons)
    bpy.ops.object.modifier_apply(modifier='pre_dec')
    print('creature: body decimated to %d faces before the sockets' % len(body.data.polygons))
for Sa_ in S.get('smooth_after', []):
    bm = bmesh.new()
    bm.from_mesh(body.data)
    bm.verts.ensure_lookup_table()
    n_sa = 0
    for sx_ in (1, -1) if Sa_.get('mirror') else (1,):
        c_ = np.array(Sa_['c'], float) * [sx_, 1, 1]
        r_ = np.array(Sa_['r'], float)
        ins_ = lambda v: (((np.array(v.co[:]) - c_) / r_) ** 2).sum() < 1.0
        bad_ = [e for e in bm.edges if (len(e.link_faces) != 2) and ins_(e.verts[0]) and ins_(e.verts[1])]
        if bad_:
            F_ = {f for e in bad_ for f in e.link_faces}
            F_ |= {g for f in list(F_) for v in f.verts for g in v.link_faces}
            bmesh.ops.delete(bm, geom=list(F_), context='FACES_ONLY')
            bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context='VERTS')
            bmesh.ops.delete(bm, geom=[e for e in bm.edges if not e.link_faces], context='EDGES')
            rim_ = [v for v in bm.verts if v.is_boundary and ins_(v)]
            bmesh.ops.remove_doubles(bm, verts=rim_, dist=2e-4)
            hf_ = bmesh.ops.holes_fill(
                bm, edges=[e for e in bm.edges if e.is_boundary and ins_(e.verts[0]) and ins_(e.verts[1])], sides=0
            )
            bmesh.ops.triangulate(bm, faces=hf_['faces'])
            for _r in range(3):
                rr_ = [e for e in bm.edges if e.is_boundary and ins_(e.verts[0]) and ins_(e.verts[1])]
                if not rr_:
                    break
                bmesh.ops.remove_doubles(bm, verts=list({v for e in rr_ for v in e.verts}), dist=1e-3 * (_r + 1))
                rr_ = [e for e in bm.edges if e.is_valid and e.is_boundary and ins_(e.verts[0]) and ins_(e.verts[1])]
                if rr_:
                    bmesh.ops.triangulate(bm, faces=bmesh.ops.holes_fill(bm, edges=rr_, sides=0)['faces'])
            bm.verts.ensure_lookup_table()
            print('creature: smooth_after at %s mended %d torn edges' % (Sa_['c'], len(bad_)))
        vs_ = [v for v in bm.verts if ins_(v)]
        n_sa += len(vs_)
        for _ in range(int(Sa_.get('iters', 4))):
            bmesh.ops.smooth_vert(bm, verts=vs_, factor=0.5, use_axis_x=True, use_axis_y=True, use_axis_z=True)
    bm.to_mesh(body.data)
    bm.free()
    body.data.update()
    print('creature: smooth_after at %s smoothed %d points' % (Sa_['c'], n_sa))


def eye_socket(c0, Sh, sd=''):
    r_ = float(max(Sh['r']))
    C0 = Vector(c0)
    VV_ = [v for o_ in [body] + FUSED_ for v in o_.data.vertices]
    near_ = [v for v in VV_ if (v.co - C0).length < 1.5 * r_]
    if not near_:
        nv_ = min(VV_, key=lambda v: (v.co - C0).length) if VV_ else None
        if nv_ is None or (nv_.co - C0).length > 6 * r_:
            raise SystemExit('creature: eye %s: no skin within 6 r of %s for its socket' % (Sh['name'], c0))
        print('creature: eye %s set %.3f m off the skin, brought onto it' % (Sh['name'], (nv_.co - C0).length))
        C0 = nv_.co.copy()
        near_ = [v for v in VV_ if (v.co - C0).length < 1.5 * r_]
    n_ = Vector((0, 0, 0))
    for v in near_:
        n_ += v.normal
    n_.normalize()
    if Sh.get('n'):
        n_ = Vector(Sh['n']) * Vector((1 if c0[0] * Sh['c'][0] >= 0 else -1, 1, 1))
        n_.normalize()
    S0 = min(near_, key=lambda v: ((v.co - C0) - n_ * (v.co - C0).dot(n_)).length).co.copy()
    Cc = (
        C0
        + n_ * (S0 - C0).dot(n_)
        - n_ * r_ * float(Sh.get('sink_R', Sh.get('sink', 0.5)) if sd == 'R' else Sh.get('sink', 0.5))
    )
    if Sh.get('hold') == 'yz':
        ax_ = [v.co for v in VV_ if v.co.x * C0.x > 0 and math.hypot(v.co.y - C0.y, v.co.z - C0.z) < 0.35 * r_]
        sx_ = max(abs(q_.x) for q_ in ax_) if ax_ else abs(S0.x)
        Cc = Vector(
            (
                math.copysign(max(sx_ - float(Sh.get('hold_depth', 0.75)) * float(Sh['r'][0]), 0.2 * sx_), C0.x),
                C0.y,
                C0.z,
            )
        )
        n_ = Vector(
            (math.copysign(1.0, C0.x), 0.0, 0.0)
        )
    lid_ = float(Sh.get('lid', 1.35))
    moved_ = 0
    bm_ = bmesh.new()
    bm_.from_mesh(body.data)
    bm_.edges.ensure_lookup_table()
    for _ in range(int(Sh.get('fine', 2))):
        ed_ = [
            e
            for e in bm_.edges
            if all((v.co - Cc).length < (lid_ + 0.4) * r_ for v in e.verts) and e.calc_length() > 0.12 * r_
        ]
        if not ed_:
            break
        bmesh.ops.subdivide_edges(bm_, edges=ed_, cuts=1, use_grid_fill=True)
        bmesh.ops.triangulate(bm_, faces=[f for f in bm_.faces if len(f.verts) > 4])
    bm_.to_mesh(body.data)
    bm_.free()
    body.data.update()
    VV_ = [v for o_ in [body] + FUSED_ for v in o_.data.vertices]
    kf_ = body.vertex_groups.get('keep_fine') or body.vertex_groups.new(
        name='keep_fine'
    )
    kf_.add([v.index for v in body.data.vertices if (v.co - Cc).length < (lid_ + 0.4) * r_], 1.0, 'REPLACE')
    OLs_ = [float(q_) for q_ in Sh['outline']] if Sh.get('outline') else None
    sgs_ = -1.0 if sd == 'R' else 1.0
    fts_ = float(Sh.get('fit', 1.12))

    def rad_(d_):
        if not OLs_:
            return r_
        f_ = ((math.atan2(d_.z, sgs_ * d_.x) + 2 * math.pi) % (2 * math.pi)) / (2 * math.pi) * len(OLs_)
        k0 = int(f_) % len(OLs_)
        u_ = f_ - int(f_)
        return max(((1 - u_) * OLs_[k0] + u_ * OLs_[(k0 + 1) % len(OLs_)]) * fts_, 0.35 * r_)

    Rx_, Ry_, Rz_ = (float(q_) for q_ in Sh['r'])
    sgx_ = math.copysign(1.0, Cc.x)
    bv_ = set(body.data.vertices) if Sh.get('hold') == 'yz' and 'paint_at' in body.data.attributes else set()
    pa_ = {}
    for v in VV_:
        d_ = v.co - Cc
        if Sh.get('hold') == 'yz':
            dx_ = d_.x * sgx_
            q_ = math.hypot(d_.y / Ry_, d_.z / Rz_)
            if q_ >= lid_ or dx_ < -1.2 * Rx_ or dx_ > 1.5 * max(Ry_, Rz_):
                continue
            if q_ < 0.95:
                k_ = 0.95 / max(q_, 1e-6)
                if q_ < 1e-6:
                    d_ = Vector((d_.x, 0.95 * Ry_, 0.0))
                    k_ = 1.0
                v.co = Vector((Cc.x + sgx_ * Rx_ * math.sqrt(1.06**2 - 0.95**2), Cc.y + d_.y * k_, Cc.z + d_.z * k_))
                moved_ += 1
                if v in bv_:
                    pa_[v.index] = (v.co.x, Cc.y + d_.y * 1.35 / max(q_, 0.05), Cc.z + d_.z * 1.35 / max(q_, 0.05))
                continue
            tl_ = Rx_ * math.sqrt(max(1.06**2 - q_ * q_, 0.0))
            w_ = max(0.0, 1.0 - (q_ - 0.95) / (lid_ - 0.95))
            tn_ = dx_ + (tl_ - dx_) * (w_ if tl_ >= dx_ else min(1.0, w_ * 2.5) ** 2)
            if abs(tn_ - dx_) > 1e-6:
                v.co = Vector((Cc.x + sgx_ * tn_, v.co.y, v.co.z))
                moved_ += 1
            continue
        t_ = d_.dot(n_)
        rho_ = (d_ - n_ * t_).length
        if rho_ >= lid_ * r_ or t_ < -1.2 * r_ or t_ > 1.5 * r_:
            continue
        if OLs_:
            rq_ = rad_(d_ - n_ * t_)
            if rho_ >= lid_ * rq_ + 0.35 * (lid_ - 1) * r_:
                continue
        else:
            rq_ = r_
        if rho_ < 0.95 * rq_:
            u_ = d_ - n_ * t_
            u_ = u_.normalized() if u_.length > 1e-9 else n_.orthogonal().normalized()
            v.co = (
                Cc
                + u_ * (0.95 * rq_)
                + n_ * (math.sqrt(max((1.06 * rq_) ** 2 - (0.95 * rq_) ** 2, 0.0)) * (r_ / rq_ if OLs_ else 1.0))
            )
            moved_ += 1
            continue
        else:
            sh_ = 1.06 * rq_
            tl_ = math.sqrt(max(sh_ * sh_ - rho_ * rho_, 0.0)) * (r_ / rq_ if OLs_ else 1.0)
            w_ = max(0.0, 1.0 - (rho_ - 0.95 * rq_) / ((lid_ - 0.95) * rq_ + (0.35 * (lid_ - 1) * r_ if OLs_ else 0.0)))
            tn_ = t_ + (tl_ - t_) * (w_ if tl_ >= t_ else min(1.0, w_ * 2.5) ** 2)
        if abs(tn_ - t_) > 1e-6:
            v.co = v.co + n_ * (tn_ - t_)
            moved_ += 1
    if pa_:
        at_ = body.data.attributes['paint_at'].data
        for i_, p_ in pa_.items():
            at_[i_].vector = p_
    bn_ = Sh.get('bone', 'eyeball.L')
    bn_ = (bn_[:-2] + '.' + sd) if (sd and bn_.endswith('.L')) else bn_
    if not bn_.startswith('eyeball'):
        raise SystemExit(
            'creature: eye %s with a socket rides an eyeball* bone, not %s (L275, L291)' % (Sh['name'], bn_)
        )
    J[bn_] = [[Cc.x, Cc.y, Cc.z], list(Cc + n_ * r_)]
    parent.setdefault(bn_, 'head')
    Sh['_n' + sd] = n_.copy()
    if bn_ not in skip:
        skip.append(bn_)
    print(
        'creature: eye %s socket at %s on %s, %.0f%% of its width out of the face, %d skin points moved'
        % (Sh['name'], [round(q, 3) for q in Cc], bn_, 100 * (1 - float(Sh.get('sink', 0.5))) / 2, moved_)
    )
    return [Cc.x, Cc.y, Cc.z]


FUSE_ = {}
FUSED_ = []
_sbvh = None


def one_shape(Sh, sd, sg):
    c_ = [sg * Sh['c'][0]] + list(Sh['c'][1:])
    if sd == 'R' and Sh.get('c_R'):
        c_ = list(map(float, Sh['c_R']))
    if Sh.get('socket'):
        c_ = eye_socket(c_, Sh, sd)
    bm = bmesh.new()
    kd_ = Sh.get('kind', 'ball')
    if kd_ == 'box':
        bmesh.ops.create_cube(bm, size=2.0)
        bmesh.ops.bevel(bm, geom=bm.edges[:] + bm.verts[:], offset=0.12, segments=2, affect='EDGES')
    elif kd_ == 'cyl':
        bmesh.ops.create_cone(
            bm,
            cap_ends=True,
            segments=int(Sh['segs'][0]) if Sh.get('segs') else 24,
            radius1=1.0,
            radius2=float(Sh.get('top', 1.0)),
            depth=2.0,
        )
    elif Sh.get('segs'):
        bmesh.ops.create_uvsphere(bm, u_segments=int(Sh['segs'][0]), v_segments=int(Sh['segs'][1]), radius=1.0)
    else:
        bmesh.ops.create_uvsphere(
            bm,
            u_segments=96 if Sh.get('sockets') else (64 if Sh.get('socket') else 24),
            v_segments=64 if Sh.get('sockets') else (40 if Sh.get('socket') else 16),
            radius=1.0,
        )
    if kd_ == 'rose':
        bm.free()
        bm = bmesh.new()
        NP_ = 19
        GA_ = math.radians(137.5)
        for k_ in range(NP_):
            f_ = k_ / (NP_ - 1)
            a0_ = k_ * GA_
            r0_ = 0.04 + 0.26 * f_
            l_ = 0.3 + 0.32 * f_
            tl_ = math.radians(5 + 48 * f_**1.3)
            z0_ = 0.3 - 0.42 * f_
            span_ = math.radians(210 - 95 * f_)
            nu_, nv_ = 13, 8
            grid_ = []
            for iv in range(nv_):
                v_ = iv / (nv_ - 1)
                row_ = []
                sp_ = (
                    span_
                    * (0.55 + 0.45 * math.sin(math.pi * min(v_, 0.85) / 1.7))
                    * (math.sqrt(max(0.12, 1 - ((v_ - 0.6) / 0.4) ** 2)) if v_ > 0.6 else 1.0)
                )
                roll_ = max(0.0, v_ - 0.7) / 0.3
                for side_ in (0.0, 1.0):
                    for iu in range(nu_):
                        u_ = -1 + 2 * iu / (nu_ - 1)
                        th_ = a0_ + u_ * sp_ / 2
                        cup_ = 0.06 * l_ * (1 - u_ * u_)
                        R_ = r0_ + v_ * l_ * math.sin(tl_) + 0.18 * l_ * roll_ * roll_ + cup_ * 0.3 + side_ * 0.014
                        Z_ = z0_ + v_ * l_ * math.cos(tl_) - 0.12 * l_ * roll_ * roll_ - side_ * 0.004
                        row_.append(bm.verts.new((R_ * math.cos(th_), R_ * math.sin(th_), Z_)))
                grid_.append(row_)
            for iv in range(nv_ - 1):
                for sf_ in (0, 1):
                    o_ = sf_ * nu_
                    for iu in range(nu_ - 1):
                        q_ = (
                            grid_[iv][o_ + iu],
                            grid_[iv][o_ + iu + 1],
                            grid_[iv + 1][o_ + iu + 1],
                            grid_[iv + 1][o_ + iu],
                        )
                        bm.faces.new(q_ if sf_ else q_[::-1])
                for e_ in (0, nu_ - 1):
                    q_ = (grid_[iv][e_], grid_[iv + 1][e_], grid_[iv + 1][nu_ + e_], grid_[iv][nu_ + e_])
                    bm.faces.new(q_ if e_ else q_[::-1])
            for iv_ in (0, nv_ - 1):
                for iu in range(nu_ - 1):
                    q_ = (grid_[iv_][iu], grid_[iv_][iu + 1], grid_[iv_][nu_ + iu + 1], grid_[iv_][nu_ + iu])
                    bm.faces.new(q_ if iv_ else q_[::-1])
        bb_ = bmesh.new()
        bmesh.ops.create_uvsphere(bb_, u_segments=16, v_segments=10, radius=1.0)
        for v in bb_.verts:
            v.co = Vector((v.co.x * 0.07, v.co.y * 0.07, 0.4 + v.co.z * 0.22))
        me_ = bpy.data.meshes.new('_bud')
        bb_.to_mesh(me_)
        bb_.free()
        bm.from_mesh(me_)
        bpy.data.meshes.remove(me_)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        for v in bm.verts:
            v.co.z -= 0.5
    if kd_ == 'flame':
        for v in bm.verts:
            if v.co.z > 0:
                t_ = v.co.z
                k_ = 1.0 - 0.9 * t_
                v.co = Vector((v.co.x * k_, v.co.y * k_ + 0.45 * t_ * t_, t_ * 3.0))
    if kd_ == 'claw':
        for v in bm.verts:
            if v.co.z > 0:
                t_ = v.co.z
                k_ = 1.0 - 0.92 * t_
                v.co = Vector((v.co.x * k_, v.co.y * k_, t_ * 2.0))
    for v in bm.verts:
        v.co = Vector((v.co.x * Sh['r'][0], v.co.y * Sh['r'][1], v.co.z * Sh['r'][2]))
    if Sh.get('rot'):
        from mathutils import Euler

        Rm = Euler([math.radians(a_) * (sg if i_ != 0 else 1) for i_, a_ in enumerate(Sh['rot'])]).to_matrix()
        for v in bm.verts:
            v.co = Rm @ v.co
    for v in bm.verts:
        v.co += Vector(c_)
    if kd_ == 'flame' and Sh.get('seat'):
        global _sbvh
        if _sbvh is None:
            from mathutils.bvhtree import BVHTree as _BT

            _sbvh = _BT.FromObject(body, bpy.context.evaluated_depsgraph_get())
        ax_ = Vector((0, 0, 1))
        if Sh.get('rot'):
            ax_ = Rm @ ax_
        foot_ = Vector(c_) - ax_ * float(Sh['r'][2])
        hit_ = _sbvh.ray_cast(foot_ + ax_ * 2.0, -ax_, 4.0)[0]
        if hit_ is not None:
            mv_ = (hit_ - foot_) - ax_ * float(Sh.get('sink', 0.5 * Sh['r'][2]))
            for v in bm.verts:
                v.co += mv_
    if Sh.get('outline'):
        OL = [float(q_) for q_ in Sh['outline']]
        nb_ = len(OL)
        fit_ = float(Sh.get('fit', 1.12))
        cv_ = Vector(c_)
        ang_ = lambda q_: (math.atan2(q_.z, sg * q_.x) + 2 * math.pi) % (2 * math.pi)
        rm_ = [1e-6] * nb_
        for v in bm.verts:
            q_ = v.co - cv_
            k_ = int(ang_(q_) / (2 * math.pi) * nb_ + 0.5) % nb_
            rm_[k_] = max(rm_[k_], math.hypot(q_.x, q_.z))
        for k_ in range(nb_):
            if rm_[k_] <= 1e-6:
                rm_[k_] = max(rm_[(k_ - 1) % nb_], rm_[(k_ + 1) % nb_])
        md_ = sorted(rm_)[
            nb_ // 2
        ]
        rm_ = [max(q_, 0.5 * md_) for q_ in rm_]
        for v in bm.verts:
            q_ = v.co - cv_
            f_ = ang_(q_) / (2 * math.pi) * nb_
            k0 = int(f_) % nb_
            k1 = (k0 + 1) % nb_
            u_ = f_ - int(f_)
            s_ = ((1 - u_) * OL[k0] / rm_[k0] + u_ * OL[k1] / rm_[k1]) * fit_
            v.co = Vector((cv_.x + q_.x * s_, v.co.y, cv_.z + q_.z * s_))
    for sk_ in Sh.get('sockets', []):
        p_ = Vector((sg * sk_[0], sk_[1], sk_[2]))
        n_ = Vector((sg * sk_[3], sk_[4], sk_[5])).normalized()
        u_ = Vector((0, 0, 1)).cross(n_)
        u_ = u_.normalized() if u_.length > 1e-6 else Vector((1, 0, 0))
        w_ = n_.cross(u_)
        for v in bm.verts:
            d_ = v.co - p_
            rr_ = (d_.dot(u_) / (1.5 * sk_[6])) ** 2 + (d_.dot(w_) / (1.5 * sk_[7])) ** 2
            if rr_ < 1 and d_.dot(n_) > -1.2 * max(sk_[6], sk_[7]):
                v.co -= n_ * (sk_[8] * (1 - rr_) ** 2)
    nm = '%s_%s%s' % (
        'fire' if kd_ == 'flame' else 'shape',
        Sh['name'],
        ('.' + sd) if sd else '',
    )
    mm = bpy.data.meshes.new(nm)
    bm.to_mesh(mm)
    bm.free()
    mm.polygons.foreach_set('use_smooth', [True] * len(mm.polygons))
    o = bpy.data.objects.new(nm, mm)
    sc.collection.objects.link(o)
    if Sh.get('fuse'):
        FUSE_.setdefault(Sh['fuse'], []).append((o, Sh, sd))
        return
    key = (
        tuple(Sh.get('color', [40, 38, 44])),
        float(Sh.get('rough', 0.5)),
        tuple(Sh.get('emit') or ()),
        Sh.get('alpha'),
        Sh.get('tex'),
    )
    if (
        isinstance(Sh.get('paint'), (int, float))
        and not isinstance(Sh.get('paint'), bool)
        and float(Sh['paint']) < 0.9
        and 'r' in Sh
        and min(Sh['r']) < 0.2 * max(Sh['r'])
    ):
        print(
            'creature: shape %s is flat and painted at %.2f: its markings come out %.1f times the art\'s and pushed out from its middle; give a flat part "paint" near 1 (L656)'
            % (Sh.get('name', ''), float(Sh['paint']), 1 / max(float(Sh['paint']), 0.05))
        )
    if not (
        Sh.get('paint')
        and paint_part(
            o,
            Sh,
            [c_] * len(mm.vertices),
            0.5
            if Sh.get('paint') == 'middle'
            else 1.0
            if Sh.get('paint') in ('views', 'side') or isinstance(Sh['paint'], bool)
            else float(Sh['paint']),
        )
    ):
        if key not in mats:
            mats[key] = mat(
                'shape%d' % len(mats),
                list(key[0]),
                key[1],
                Sh.get('emit'),
                0.2 if key[1] < 0.6 else 0.0,
                Sh.get('alpha'),
                Sh.get('tex'),
                glowtex=bool(Sh.get('tex')),
            )
        mm.materials.append(mats[key])
    bn = Sh.get('bone', 'pelvis')
    o['bone'] = (bn[:-2] + '.' + sd) if (sd and bn.endswith('.L')) else bn
    if Sh.get('socket') and Sh.get('pupil'):
        n_ = Sh['_n' + sd]
        rr0_ = float(max(Sh['r']))
        g_ = Vector((sg * Sh['gaze'][0], Sh['gaze'][1], Sh['gaze'][2])).normalized() if Sh.get('gaze') else n_.copy()
        E_ = np.array([v.co[:] for v in mm.vertices], float) - np.array(c_, float)
        fr_ = [
            (v.co - Vector(c_)).dot(g_)
            for v in mm.vertices
            if ((v.co - Vector(c_)) - g_ * (v.co - Vector(c_)).dot(g_)).length < 0.25 * rr0_
        ]
        rr_ = min(rr0_, max(fr_)) if fr_ else rr0_
        Rq = g_.to_track_quat('Z', 'Y').to_matrix()
        lay_ = []
        if Sh.get('ring'):
            lay_.append(('irisring', Sh['ring'], 1.006, Vector()))
        if Sh.get('iris'):
            lay_.append(('iris', Sh['iris'], 1.012, Vector()))
        lay_.append(('pupil', Sh['pupil'], 1.022, Vector()))
        if Sh.get('shine'):
            at_ = Sh['shine'].get('at', [0.3, 0.35])
            lay_.append(('shine', Sh['shine'], 1.034, Vector((sg * at_[0] * rr_, 0, at_[1] * rr_))))
        for ln_, Pu, cap_, off_ in lay_:
            pr_ = float(Pu.get('r', rr0_ * (0.5 if ln_ == 'pupil' else 0.75 if ln_ == 'iris' else 0.15)))
            bm = bmesh.new()
            bmesh.ops.create_uvsphere(bm, u_segments=24, v_segments=12, radius=1.0)
            ps_ = [float(q_) for q_ in Pu.get('shape', [1.0, 1.0])]
            for v in bm.verts:
                v.co = (
                    Rq @ Vector((v.co.x * pr_ * ps_[0], v.co.y * pr_ * ps_[1], v.co.z * pr_ * 0.35))
                    + Vector(c_)
                    + g_ * (rr_ * cap_ - pr_ * 0.35)
                    + off_
                )
            for v in bm.verts:
                q_ = v.co - Vector(c_)
                L_ = q_.length
                if L_ < 1e-9:
                    continue
                sup_ = float((E_ @ np.array(q_[:], float)).max()) / L_ if len(E_) else rr_
                if L_ > sup_ * cap_:
                    v.co = Vector(c_) + q_ * (
                        sup_ * cap_ / L_
                    )
                elif q_.dot(g_) > 0.3 * L_ and L_ < sup_ * cap_:
                    v.co = Vector(c_) + q_ * (sup_ * cap_ / L_)
            nm = 'shape_%s_%s%s' % (Sh['name'], ln_, ('.' + sd) if sd else '')
            mp = bpy.data.meshes.new(nm)
            bm.to_mesh(mp)
            bm.free()
            mp.polygons.foreach_set('use_smooth', [True] * len(mp.polygons))
            op = bpy.data.objects.new(nm, mp)
            sc.collection.objects.link(op)
            em_ = Pu.get('emit', [255, 255, 255] if ln_ == 'shine' else None)
            kp = (
                tuple(Pu.get('color', [255, 255, 255] if ln_ == 'shine' else [12, 10, 10])),
                0.1,
                tuple(em_ or ()),
                None,
                'eye',
            )
            if kp not in mats:
                mats[kp] = mat('shape%d' % len(mats), list(kp[0]), kp[1], em_, 0.3, None, 'eye')
            mp.materials.append(mats[kp])
            op['bone'] = o['bone']
    if Sh.get('socket') and Sh.get('lids'):
        Li = Sh['lids'] if isinstance(Sh['lids'], dict) else {}
        rr_ = float(max(Sh['r']))
        n_ = Sh['_n' + sd]
        g_ = n_.normalized()
        ue_ = Vector((0, 0, 1)) - g_ * g_.z
        ue_ = ue_.normalized() if ue_.length > 1e-6 else Vector((0, -1, 0)).cross(g_).normalized()
        xs_ = ue_.cross(g_)
        tl_ = math.radians(float(Li.get('tilt', 0.0)) * (-1.0 if sd == 'R' else 1.0))
        if tl_:
            ue_, xs_ = ue_ * math.cos(tl_) + xs_ * math.sin(tl_), xs_ * math.cos(tl_) - ue_ * math.sin(tl_)
        wr_ = float(Li.get('wrap', 82.0))
        a0_ = float(Li.get('edge', 72.0))
        sh_ = float(Li.get('shut', a0_ + 3.0))
        span_ = float(Li.get('span', 85.0))
        for part_, sgn_, rad_ in (
            ('lidup', 1.0, float(Li.get('rad', 1.045))),
            ('lidlow', -1.0, float(Li.get('rad_low', 1.038))),
        ):
            bm = bmesh.new()
            NA_, NB_ = (int(x_) for x_ in Li.get('grid', [18, 24]))
            rows_ = []
            ae_ = a0_ if part_ == 'lidup' else float(Li.get('edge_low', a0_))
            sp_ = span_ + (a0_ - ae_)
            for i_ in range(NA_):
                a_ = math.radians(sgn_ * (ae_ + sp_ * i_ / (NA_ - 1)))
                row_ = []
                for j_ in range(NB_):
                    b_ = math.radians(-wr_ + 2.0 * wr_ * j_ / (NB_ - 1))
                    d_ = (g_ * math.cos(a_) + ue_ * math.sin(a_)) * math.cos(b_) + xs_ * math.sin(b_)
                    row_.append(bm.verts.new(Vector(c_) + d_ * (rad_ * rr_)))
                rows_.append(row_)
            for i_ in range(NA_ - 1):
                for j_ in range(NB_ - 1):
                    f_ = bm.faces.new((rows_[i_][j_], rows_[i_][j_ + 1], rows_[i_ + 1][j_ + 1], rows_[i_ + 1][j_]))
            bm.normal_update()
            for f_ in bm.faces:
                if f_.normal.dot(f_.calc_center_median() - Vector(c_)) < 0:
                    f_.normal_flip()
            nm = 'shape_%s_%s%s' % (Sh['name'], part_, ('.' + sd) if sd else '')
            mp = bpy.data.meshes.new(nm)
            bm.to_mesh(mp)
            bm.free()
            mp.polygons.foreach_set('use_smooth', [True] * len(mp.polygons))
            op = bpy.data.objects.new(nm, mp)
            sc.collection.objects.link(op)
            kl_ = (tuple(Li.get('color', [96, 94, 92])), 0.8, (), None, 'hide')
            if kl_ not in mats:
                mats[kl_] = mat('shape%d' % len(mats), list(kl_[0]), 0.8, None, 0.0, None, 'hide')
            mats[kl_].use_backface_culling = False
            mp.materials.append(mats[kl_])
            op['bone'] = 'head'
            op['lid_shut'] = sh_ if part_ == 'lidup' else float(Li.get('shut_low', ae_ + 3.0))
            Ln_ = Li.get('liner') if part_ == 'lidup' else None
            if Ln_:
                kn_ = (tuple(Ln_.get('color', [24, 18, 16])), 0.6, (), None, None)
                if kn_ not in mats:
                    mats[kn_] = mat('shape%d' % len(mats), list(kn_[0]), 0.6, None, 0.0, None, None)
                mats[kn_].use_backface_culling = False
                mp.materials.append(mats[kn_])
                nrow_ = int(Ln_.get('rows', 2)) * (NB_ - 1)
                mp.polygons.foreach_set('material_index', [1 if k_ < nrow_ else 0 for k_ in range(len(mp.polygons))])
    if Sh.get('socket') and Sh.get('rim'):
        Ri = Sh['rim']
        rr_ = float(max(Sh['r']))
        n_ = Sh['_n' + sd]
        mw_ = float(Ri.get('w', 0.1)) * rr_
        Rq = n_.to_track_quat('Z', 'Y').to_matrix()
        Ev_ = np.array([v.co[:] for v in mm.vertices], float) - np.array(c_, float)
        nn_ = np.array(n_[:], float)
        dp_ = float((Ev_ @ nn_).max()) if len(Ev_) else rr_
        cr_ = Vector(c_) + n_ * (0.3 * dp_)
        sl_ = Ev_[np.abs(Ev_ @ nn_ - 0.3 * dp_) < 0.2 * dp_] if len(Ev_) else Ev_
        if len(sl_) < 12:
            sl_ = Ev_
        bm = bmesh.new()
        NU_, NV_ = 48, 8
        vs_ = []
        e1_ = np.array((Rq @ Vector((1, 0, 0)))[:], float)
        e2_ = np.array((Rq @ Vector((0, 1, 0)))[:], float)
        rb_ = np.zeros(NU_)
        if len(sl_):
            u_, w_ = sl_ @ e1_, sl_ @ e2_
            kb_ = (np.floor((np.arctan2(w_, u_) % (2 * math.pi)) / (2 * math.pi) * NU_ + 0.5).astype(int)) % NU_
            np.maximum.at(rb_, kb_, np.hypot(u_, w_))
            for _ in range(NU_):
                if not (rb_ <= 0).any():
                    break
                z_ = rb_ <= 0
                rb_[z_] = np.maximum(np.roll(rb_, 1), np.roll(rb_, -1))[z_]
            rb_ = np.maximum(rb_, 0.5 * np.median(rb_))
            rb_ = (np.roll(rb_, 1) + 2 * rb_ + np.roll(rb_, -1)) / 4.0
        for i_ in range(NU_):
            a_ = 2 * math.pi * i_ / NU_
            d_ = Rq @ Vector((math.cos(a_), math.sin(a_), 0))
            R0_ = (0.97 * float(rb_[i_])) if len(sl_) else 0.955 * rr_
            for j_ in range(NV_):
                b_ = 2 * math.pi * j_ / NV_
                rho_ = R0_ + mw_ * math.cos(b_)
                vs_.append(bm.verts.new(d_ * rho_ + n_ * (mw_ * math.sin(b_)) + cr_))
        for i_ in range(NU_):
            for j_ in range(NV_):
                bm.faces.new(
                    [
                        vs_[i_ * NV_ + j_],
                        vs_[((i_ + 1) % NU_) * NV_ + j_],
                        vs_[((i_ + 1) % NU_) * NV_ + (j_ + 1) % NV_],
                        vs_[i_ * NV_ + (j_ + 1) % NV_],
                    ]
                )
        nm = 'shape_lash%d%s' % (
            sum(1 for o_ in bpy.data.objects if o_.name.startswith('shape_lash')) // (2 if sd else 1),
            ('.' + sd) if sd else '',
        )
        mr_ = bpy.data.meshes.new(nm)
        bm.to_mesh(mr_)
        bm.free()
        mr_.polygons.foreach_set('use_smooth', [True] * len(mr_.polygons))
        orr_ = bpy.data.objects.new(nm, mr_)
        sc.collection.objects.link(orr_)
        kr = (tuple(Ri.get('color', [40, 26, 18])), 0.6, (), None, None)
        if kr not in mats:
            mats[kr] = mat('shape%d' % len(mats), list(kr[0]), kr[1], None, 0.0)
        mr_.materials.append(mats[kr])
        orr_['bone'] = 'head'


for Sh in S.get('shapes', []):
    if Sh.get('socket'):
        continue
    for sd, sg in (('L', 1), ('R', -1)) if Sh.get('mirror') else (('', 1),):
        one_shape(Sh, sd, sg)
for fk_, grp_ in FUSE_.items():
    bpy.ops.object.select_all(action='DESELECT')
    for o_, _, _ in grp_:
        o_.select_set(True)
    o = grp_[0][0]
    bpy.context.view_layer.objects.active = o
    if len(grp_) > 1:
        bpy.ops.object.join()
    rmin = min(min(Sh_['r']) for _, Sh_, _ in grp_)
    rm = o.modifiers.new('rm', 'REMESH')
    rm.mode = 'VOXEL'
    rm.voxel_size = float(grp_[0][1].get('voxel', rmin / 6.0))
    bpy.ops.object.modifier_apply(modifier='rm')
    smo = o.modifiers.new('sm', 'CORRECTIVE_SMOOTH')
    smo.iterations = 8
    smo.use_only_smooth = True
    bpy.ops.object.modifier_apply(modifier='sm')
    if grp_[0][1].get('tris') and len(o.data.polygons) > int(grp_[0][1]['tris']):
        _ec = [
            (Vector((sg_ * E_['c'][0], E_['c'][1], E_['c'][2])), 2.5 * float(max(E_['r'])))
            for E_ in S.get('shapes', [])
            if E_.get('socket') and 'c' in E_
            for sg_ in ((1, -1) if E_.get('mirror') else (1,))
        ]
        _vg = o.vertex_groups.new(name='thin')
        _vg.add(
            [v.index for v in o.data.vertices if not any((v.co - c_).length < r_ for c_, r_ in _ec)], 1.0, 'REPLACE'
        )
        _n0 = len(o.data.polygons)
        _dm = o.modifiers.new('thin', 'DECIMATE')
        _dm.ratio = int(grp_[0][1]['tris']) / _n0
        _dm.vertex_group = 'thin'
        _dm.vertex_group_factor = 1000.0
        bpy.ops.object.modifier_apply(modifier='thin')
        o.vertex_groups.remove(o.vertex_groups['thin'])
        print(
            'creature: fused head %s thinned from %d to %d faces, the skin round %d eyes kept (L778)'
            % (fk_, _n0, len(o.data.polygons), len(_ec))
        )
    mm = o.data
    mm.polygons.foreach_set('use_smooth', [True] * len(mm.polygons))
    o.name = mm.name = 'shape_' + fk_
    Sh = grp_[0][1]
    mid_ = None
    kp_ = 0.5
    if Sh.get('paint') == 'views':
        Vf_ = np.array([v.co[:] for v in mm.vertices])
        Nf_ = np.array([v.normal[:] for v in mm.vertices])
        up_ = np.clip((Nf_[:, 2] - 0.35) / 0.4, 0, 1)[:, None]
        din_ = float(Sh.get('paint_in', 0.1 * max(max(S_['r']) for _, S_, _ in grp_)))
        mid_ = (Vf_ - 2.0 * din_ * up_ * Nf_).tolist()
    if not (Sh.get('paint') and paint_part(o, {'paint': Sh.get('paint')}, mid_, kp_)):
        key = (tuple(Sh.get('color', [40, 38, 44])), float(Sh.get('rough', 0.5)), ())
        if key not in mats:
            mats[key] = mat('shape%d' % len(mats), list(key[0]), key[1], None, 0.0)
        mm.materials.append(mats[key])
    o['bone'] = Sh.get('bone', 'pelvis')
    FUSED_.append(o)
    print('creature: fused %d shapes into %s (%d points)' % (len(grp_), o.name, len(mm.vertices)))

for Sh in S.get('shapes', []):
    if not Sh.get('socket'):
        continue
    for sd, sg in (('L', 1), ('R', -1)) if Sh.get('mirror') else (('', 1),):
        one_shape(Sh, sd, sg)

for o, L, nm, names in WELDTO_:
    so_ = sc.objects.get('shape_' + L['weld_to'])
    if so_ is None:
        print('creature: limb %s: no shape %s to weld to; the tube stays as built' % (nm, L['weld_to']))
        continue
    sb_ = so_.get('bone', 'pelvis')
    sg_ = so_.vertex_groups.get(sb_) or so_.vertex_groups.new(name=sb_)
    sg_.add(list(range(len(so_.data.vertices))), 1.0, 'REPLACE')
    for g_ in o.vertex_groups:
        if not so_.vertex_groups.get(g_.name):
            so_.vertex_groups.new(name=g_.name)
    n0_ = len(so_.data.vertices)
    P0s_ = np.zeros(n0_ * 3)
    so_.data.vertices.foreach_get('co', P0s_)
    P0s_ = P0s_.reshape(-1, 3)
    nt_ = len(o.data.vertices)
    Pt_ = np.zeros(nt_ * 3)
    o.data.vertices.foreach_get('co', Pt_)
    Pt_ = Pt_.reshape(-1, 3)
    gnm_ = {g_.index: g_.name for g_ in o.vertex_groups}
    Wt_ = [{gnm_[g_.group]: g_.weight for g_ in v_.groups} for v_ in o.data.vertices]
    rt_ = float(min(L['r']))
    PAt_ = {}
    for an_ in o.data.attributes:
        if an_.domain == 'POINT' and (an_.name in ('paint_at', 'paint_n', 'rest') or an_.name.startswith('vis_')):
            k3_ = 3 if an_.data_type == 'FLOAT_VECTOR' else 1
            A3_ = np.zeros(nt_ * k3_)
            an_.data.foreach_get('vector' if k3_ == 3 else 'value', A3_)
            PAt_[an_.name] = (k3_, A3_.reshape(-1, 3) if k3_ == 3 else A3_)
    bpy.ops.object.select_all(action='DESELECT')
    bpy.context.view_layer.objects.active = so_
    so_.select_set(True)
    wm_ = so_.modifiers.new('weld', 'BOOLEAN')
    wm_.operation = 'UNION'
    wm_.solver = 'EXACT'
    wm_.object = o
    wm_.use_self = True
    wm_.use_hole_tolerant = True
    bpy.ops.object.modifier_apply(modifier='weld')
    if len(so_.data.vertices) < 0.8 * n0_:
        print('creature: limb %s NOT welded to %s' % (nm, so_.name))
        continue
    from scipy.spatial import cKDTree as _KD3

    ns_ = len(so_.data.vertices)
    Ps_ = np.zeros(ns_ * 3)
    so_.data.vertices.foreach_get('co', Ps_)
    Ps_ = Ps_.reshape(-1, 3)
    dt_, it_ = _KD3(Pt_).query(Ps_)
    sg_ = so_.vertex_groups[sb_]
    for v_ in np.nonzero(dt_ < 0.35 * rt_)[0]:
        w_ = Wt_[it_[v_]]
        if not w_:
            continue
        sg_.add([int(v_)], float(w_.get(sb_, 0.0)), 'REPLACE')
        for gn_, gw_ in w_.items():
            if gn_ != sb_:
                so_.vertex_groups[gn_].add([int(v_)], float(gw_), 'REPLACE')
    on3_ = dt_ < 0.35 * rt_
    for an_, (k3_, A3_) in PAt_.items():
        at_ = so_.data.attributes.get(an_)
        if at_ is None or at_.domain != 'POINT' or not on3_.any():
            continue
        B3_ = np.zeros(ns_ * k3_)
        at_.data.foreach_get('vector' if k3_ == 3 else 'value', B3_)
        B3_ = B3_.reshape(-1, 3) if k3_ == 3 else B3_
        B3_[on3_] = A3_[it_[on3_]]
        at_.data.foreach_set('vector' if k3_ == 3 else 'value', B3_.ravel())
    if PAt_ and on3_.any():
        print('creature: limb %s: %d joined points painted again as the tube' % (nm, on3_.sum()))
    if L.get('weld_ease'):
        ds_, _ = _KD3(P0s_).query(Ps_)
        seam_ = np.nonzero((dt_ < 0.006) & (ds_ < 0.006))[0]
        if len(seam_):
            near_ = np.nonzero(_KD3(Ps_[seam_]).query(Ps_)[0] < float(L['weld_ease']))[0]
            bm_ = bmesh.new()
            bm_.from_mesh(so_.data)
            bm_.verts.ensure_lookup_table()
            vs_ = [bm_.verts[int(i_)] for i_ in near_]
            for _ in range(int(L.get('weld_ease_rounds', 20))):
                bmesh.ops.smooth_vert(bm_, verts=vs_, factor=0.5, use_axis_x=True, use_axis_y=True, use_axis_z=True)
            bm_.to_mesh(so_.data)
            bm_.free()
            so_.data.update()
            print(
                'creature: limb %s: weld seam of %d points eased over %d points (L921)' % (nm, len(seam_), len(near_))
            )
    bpy.data.objects.remove(o)
    if 'bone' in so_.keys():
        del so_['bone']
    so_['own_weights'] = True
    for n_ in names:
        if n_ in skip:
            skip.remove(n_)
    print(
        "creature: limb %s welded to %s (%d points), weighted by its bone and the arm's"
        % (nm, so_.name, len(so_.data.vertices))
    )

_bvh = None
_made = []
for Pr in S.get('props', []):
    for sd, sg in (('L', 1), ('R', -1)) if Pr.get('mirror') else (('', 1),):
        for k_, Pt in enumerate(Pr['parts']):
            bm = bmesh.new()
            ty = Pt['type']
            if ty == 'box':
                bmesh.ops.create_cube(bm, size=1.0)
                [setattr(v, 'co', Vector([v.co[i] * Pt['size'][i] for i in range(3)])) for v in bm.verts]
            elif ty == 'cyl' or ty == 'cone':
                bmesh.ops.create_cone(
                    bm,
                    cap_ends=True,
                    segments=int(Pt.get('segs', 24)),
                    radius1=Pt['r'],
                    radius2=Pt.get('r2', Pt['r'] if ty == 'cyl' else 0.0),
                    depth=Pt['len'],
                )
            elif ty == 'sphere':
                bmesh.ops.create_uvsphere(
                    bm,
                    u_segments=int(Pt.get('seg', 20)),
                    v_segments=max(6, int(Pt.get('seg', 20)) * 3 // 5),
                    radius=Pt['r'],
                )
            elif ty == 'torus':
                R_, t_ = Pt['r'], Pt['t']
                nu, nv = int(Pt.get('nu', 28)), int(Pt.get('nv', 10))
                vv = []
                for i in range(nu):
                    a_ = 2 * math.pi * i / nu
                    row = []
                    for j in range(nv):
                        b_ = 2 * math.pi * j / nv
                        row.append(
                            bm.verts.new(
                                (
                                    (R_ + t_ * math.cos(b_)) * math.cos(a_),
                                    (R_ + t_ * math.cos(b_)) * math.sin(a_),
                                    t_ * math.sin(b_),
                                )
                            )
                        )
                    vv.append(row)
                for i in range(nu):
                    for j in range(nv):
                        bm.faces.new(
                            (vv[i][j], vv[(i + 1) % nu][j], vv[(i + 1) % nu][(j + 1) % nv], vv[i][(j + 1) % nv])
                        )
            elif ty == 'lathe':
                prof = Pt['profile']
                nu = int(Pt.get('sides', 32))
                rows = []
                tri_ = float(Pt.get('tricorn', 0.0))
                r0_ = float(Pt.get('crown', max(r_ for r_, h_ in prof)))
                wob_ = Pt.get('wobble') or []
                rm_ = max(1e-6, *(r_ for r_, h_ in prof))
                tw_ = float(Pt.get('twist', 0.0))
                h0_, h1_ = prof[0][1], prof[-1][1]
                for r_, h_ in prof:
                    if (
                        r_ < 1e-6
                    ):
                        rows.append([bm.verts.new((0.0, 0.0, h_))] * nu)
                        continue
                    row_ = []
                    for i in range(nu):
                        th_ = 2 * math.pi * i / nu
                        rr_, hh_ = r_, h_
                        if tri_:
                            b_ = max(0.0, r_ - r0_ * 1.05)
                            c3_ = math.cos(3 * th_)
                            hh_ += tri_ * b_ * (1.0 - max(0.0, c3_) ** 2)
                            rr_ *= 1 + 0.18 * max(0.0, c3_) * min(1.0, b_ / 0.03)
                        if wob_:
                            f_ = (
                                1.0 if Pt.get('even') else (r_ / rm_) ** 2
                            )
                            for W_ in wob_:
                                cw_ = math.cos(
                                    int(W_.get('k', 1))
                                    * (
                                        th_
                                        - math.radians(float(W_.get('at', 0.0)))
                                        - 2 * math.pi * tw_ * (h_ - h0_) / ((h1_ - h0_) or 1.0)
                                    )
                                )
                                rr_ *= 1 + float(W_.get('r', 0.0)) * f_ * cw_
                                hh_ += float(W_.get('h', 0.0)) * f_ * cw_
                        row_.append(bm.verts.new((rr_ * math.sin(th_), -rr_ * math.cos(th_), hh_)))
                    rows.append(row_)
                pairs_ = list(zip(rows[:-1], rows[1:])) + ([(rows[-1], rows[0])] if Pt.get('closed') else [])
                for a_, b_ in pairs_:
                    for i in range(nu):
                        q_ = []
                        for v_ in (a_[i], a_[(i + 1) % nu], b_[(i + 1) % nu], b_[i]):
                            if v_ not in q_:
                                q_.append(v_)
                        if len(q_) >= 3:
                            bm.faces.new(q_)
                if not Pt.get('closed'):
                    for row, top in ((rows[0], False), (rows[-1], True)):
                        if prof[0 if not top else -1][0] > 1e-4:
                            bm.faces.new(row if top else list(reversed(row)))
            elif ty == 'tube':
                sg_t = Pt.get('segs') or [Pt.get('rows', max(16, 12 * len(Pt['pts']))), Pt.get('ring')]
                n_ = int(sg_t[0])
                cp_ = Pt['pts'] + ([Pt['pts'][0]] if Pt.get('closed') else [])
                C_, s_ = curve(cp_, n_)
                C_ = np.asarray(C_, float)
                s_ = np.asarray(s_, float)
                rr_ = Pt['r'] if isinstance(Pt['r'], list) else [Pt['r']] * len(Pt['pts'])
                rr_ = np.interp(
                    s_,
                    np.linspace(0, 1, len(rr_ + ([rr_[0]] if Pt.get('closed') else []))),
                    rr_ + ([rr_[0]] if Pt.get('closed') else []),
                )
                if Pt.get('closed'):
                    C_ = C_[:-1]
                    rr_ = rr_[:-1]
                fl_ = Pt.get('flat')
                lay_ = Pt.get('lay')
                if fl_ or lay_ is not None:
                    if _bvh is None:
                        from mathutils.bvhtree import BVHTree as _BT

                        _bvh = _BT.FromObject(body, bpy.context.evaluated_depsgraph_get())
                    NO_ = []
                    for i in range(len(C_)):
                        loc_, n_b, _, _ = _bvh.find_nearest(Vector(C_[i]))
                        n_b = np.array(
                            n_b if (np.array(C_[i]) - np.array(loc_)) @ np.array(n_b) >= -0.02 else -np.array(n_b),
                            float,
                        )
                        if lay_ is not None:
                            C_[i] = np.array(loc_) + n_b * (float(lay_) + (fl_[1] / 2 if fl_ else rr_[i]))
                        NO_.append(n_b)
                    for _ in range(
                        2
                    ):
                        NO_ = [
                            (NO_[max(i - 1, 0)] + 2 * NO_[i] + NO_[min(i + 1, len(NO_) - 1)]) / 4
                            for i in range(len(NO_))
                        ]
                nr_ = int(sg_t[1]) if sg_t[1] else (12 if not fl_ else 16)
                rows = []
                up_ = np.array([0.0, 0.0, 1.0])
                _pe1 = None
                for i in range(len(C_)):
                    t_ = (
                        C_[min(i + 1, len(C_) - 1)] - C_[max(i - 1, 0)]
                        if not Pt.get('closed')
                        else C_[(i + 1) % len(C_)] - C_[i - 1]
                    )
                    t_ = t_ / max(np.linalg.norm(t_), 1e-9)
                    a_ = up_ if abs(t_ @ up_) < 0.9 else np.array([0.0, -1.0, 0.0])
                    if fl_:
                        e2 = NO_[i] - (NO_[i] @ t_) * t_
                        e2 /= max(np.linalg.norm(e2), 1e-9)
                        e1 = np.cross(e2, t_)
                        sec_ = [
                            (
                                math.copysign(
                                    abs(math.cos(2 * math.pi * j / nr_)) ** 0.35, math.cos(2 * math.pi * j / nr_)
                                )
                                * fl_[0]
                                / 2,
                                math.copysign(
                                    abs(math.sin(2 * math.pi * j / nr_)) ** 0.35, math.sin(2 * math.pi * j / nr_)
                                )
                                * fl_[1]
                                / 2,
                            )
                            for j in range(nr_)
                        ]
                        rows.append(
                            [bm.verts.new(tuple((C_[i] + u_ * e1 + w_ * e2) * np.array([sg, 1, 1]))) for u_, w_ in sec_]
                        )
                        continue
                    e1 = np.cross(t_, a_) if not rows or _pe1 is None else _pe1 - (_pe1 @ t_) * t_
                    if np.linalg.norm(e1) < 1e-6:
                        e1 = np.cross(t_, a_)
                    e1 /= np.linalg.norm(e1)
                    e2 = np.cross(t_, e1)
                    _pe1 = e1
                    rows.append(
                        [
                            bm.verts.new(
                                tuple(
                                    (C_[i] * np.array([sg, 1, 1]))
                                    + rr_[i]
                                    * (math.cos(2 * math.pi * j / nr_) * e1 + math.sin(2 * math.pi * j / nr_) * e2)
                                    * np.array([sg, 1, 1])
                                )
                            )
                            for j in range(nr_)
                        ]
                    )
                pairs_ = list(zip(rows[:-1], rows[1:])) + ([(rows[-1], rows[0])] if Pt.get('closed') else [])
                for a_, b_ in pairs_:
                    for j in range(nr_):
                        bm.faces.new((a_[j], a_[(j + 1) % nr_], b_[(j + 1) % nr_], b_[j]))
                if not Pt.get('closed'):
                    bm.faces.new(list(reversed(rows[0])))
                    bm.faces.new(rows[-1])
            elif ty == 'shell':
                OL_ = [float(q_) for q_ in Pt['outline']]
                R_ = float(Pt['r'])
                dp_ = float(Pt.get('depth', 0.4 * R_))
                sd_ = Pt.get('side', 'both')
                t0_ = float(Pt.get('t', 0.06 * R_))
                t1_ = float(Pt.get('t_edge', 0.03 * R_))
                cu_ = Pt.get('curl') or []
                nu = 48
                nv = 12
                fr_ = []
                bk_ = []
                for j in range(nv + 1):
                    s_ = j / nv
                    rf_, rb_ = [], []
                    for i in range(nu):
                        th_ = 2 * math.pi * i / nu
                        f_ = th_ / (2 * math.pi) * len(OL_)
                        k0 = int(f_) % len(OL_)
                        u_ = f_ - int(f_)
                        rr_ = R_ * ((1 - u_) * OL_[k0] + u_ * OL_[(k0 + 1) % len(OL_)]) * s_
                        hh_ = (
                            dp_ * s_ * s_
                            + sum(
                                float(C_.get('h', 0.0))
                                * math.cos(int(C_.get('k', 1)) * (th_ - math.radians(float(C_.get('at', 0.0)))))
                                for C_ in cu_
                            )
                            * s_**6
                        )
                        tt_ = (t0_ * (1 - s_) + t1_ * s_) / 2
                        x_ = sg * rr_ * math.sin(th_)
                        y_ = -rr_ * math.cos(th_)
                        if j == 0 and i > 0:
                            rf_.append(fr_[0][0] if fr_ else None)
                            rb_.append(None)
                            continue
                        rf_.append(bm.verts.new((x_, y_, hh_ + tt_)))
                        rb_.append(bm.verts.new((x_, y_, hh_ - tt_)))
                    if j == 0:
                        rf_ = [rf_[0]] * nu
                        rb_ = [rb_[0]] * nu
                    fr_.append(rf_)
                    bk_.append(rb_)
                ed_ = []
                for i in range(nu):
                    a_, b_ = fr_[nv][i].co, bk_[nv][i].co
                    m_ = (a_ + b_) / 2
                    d_ = Vector((m_.x, m_.y, 0.0))
                    ed_.append(bm.verts.new(m_ + (d_.normalized() * (t1_ / 2) if d_.length > 1e-9 else Vector())))
                for j in range(nv):
                    for i in range(nu):
                        for L_, rev_ in (
                            ((fr_, False),)
                            if sd_ == 'front'
                            else ((bk_, True),)
                            if sd_ == 'back'
                            else ((fr_, False), (bk_, True))
                        ):
                            q_ = []
                            for v_ in (L_[j][i], L_[j][(i + 1) % nu], L_[j + 1][(i + 1) % nu], L_[j + 1][i]):
                                if v_ not in q_:
                                    q_.append(v_)
                            if len(q_) >= 3:
                                bm.faces.new(list(reversed(q_)) if rev_ else q_)
                for i in range(nu):
                    if sd_ != 'back':
                        bm.faces.new((fr_[nv][i], fr_[nv][(i + 1) % nu], ed_[(i + 1) % nu], ed_[i]))
                    if sd_ != 'front':
                        bm.faces.new((ed_[i], ed_[(i + 1) % nu], bk_[nv][(i + 1) % nu], bk_[nv][i]))
                bmesh.ops.delete(bm, geom=[v_ for v_ in bm.verts if not v_.link_faces], context='VERTS')
                bm.normal_update()
            elif ty == 'prism':
                hx = Pt['len'] / 2
                ends = [[bm.verts.new((sx_, y_, z_)) for y_, z_ in Pt['outline']] for sx_ in (-hx, hx)]
                nO = len(Pt['outline'])
                for i in range(nO):
                    bm.faces.new((ends[0][i], ends[0][(i + 1) % nO], ends[1][(i + 1) % nO], ends[1][i]))
                bm.faces.new(list(reversed(ends[0])))
                bm.faces.new(ends[1])
            elif ty == 'mesh':
                mf_ = (
                    Pt['mesh']
                    if os.path.isabs(Pt['mesh'])
                    else os.path.join(os.path.dirname(os.path.abspath(spec_f)), Pt['mesh'])
                )
                vv_ = []
                for ln_ in open(mf_):
                    if ln_.startswith('v '):
                        vv_.append(bm.verts.new(tuple(float(q_) for q_ in ln_.split()[1:4])))
                    elif ln_.startswith('f '):
                        ix_ = [int(q_.split('/')[0]) for q_ in ln_.split()[1:]]
                        try:
                            bm.faces.new([vv_[i_ - 1 if i_ > 0 else i_] for i_ in ix_])
                        except ValueError:
                            pass
                if sg < 0:
                    [setattr(v_, 'co', Vector((-v_.co.x, v_.co.y, v_.co.z))) for v_ in bm.verts]
                    bmesh.ops.reverse_faces(bm, faces=list(bm.faces))
                bm.normal_update()
            if Pt.get('bevel') and ty in ('box', 'prism', 'cyl'):
                bmesh.ops.bevel(
                    bm,
                    geom=list(bm.edges),
                    offset=float(Pt['bevel']),
                    segments=int(Pt.get('bevel_seg', 2)),
                    affect='EDGES',
                    profile=0.5,
                )
            if Pt.get('scale'):
                for v in bm.verts:
                    v.co = Vector([v.co[i] * Pt['scale'][i] for i in range(3)])
            if Pt.get('rot'):
                Rm = _Eu([math.radians(a_) * (sg if i_ != 0 else 1) for i_, a_ in enumerate(Pt['rot'])]).to_matrix()
                for v in bm.verts:
                    v.co = Rm @ v.co
            c3 = Vector([sg * Pt.get('c', [0, 0, 0])[0]] + list(Pt.get('c', [0, 0, 0])[1:]))
            if Pt.get('seat', Pr.get('seat')) and ty in ('cone', 'cyl'):
                if _bvh is None:
                    from mathutils.bvhtree import BVHTree as _BT

                    _bvh = _BT.FromObject(body, bpy.context.evaluated_depsgraph_get())
                ax_ = (Rm @ Vector((0, 0, 1))) if Pt.get('rot') else Vector((0, 0, 1))
                foot = c3 - ax_ * (Pt['len'] / 2)
                hit = _bvh.ray_cast(foot + ax_ * 2.0, -ax_, 4.0)[0]
                if hit is None:
                    hit = _bvh.find_nearest(foot)[0]
                if hit is not None:
                    c3 = c3 + (hit - foot) - ax_ * float(Pt.get('sink', Pr.get('sink', 0.5 * Pt['r'])))
            for v in bm.verts:
                v.co += c3
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
            nm = 'prop_%s_%d%s' % (Pr['name'], k_, ('.' + sd) if sd else '')
            mm = bpy.data.meshes.new(nm)
            bm.to_mesh(mm)
            bm.free()
            mm.polygons.foreach_set(
                'use_smooth',
                [(ty not in ('box', 'prism') or int(Pt.get('bevel_seg', 2)) > 2) and not Pt.get('facets')]
                * len(mm.polygons),
            )
            o = bpy.data.objects.new(nm, mm)
            sc.collection.objects.link(o)
            _made.append((o, Pr, Pt))
            col = Pt.get('color', Pr.get('color', [40, 38, 44]))
            em_ = Pt.get('emit', Pr.get('emit'))
            ro = float(Pt.get('rough', Pr.get('rough', 0.5)))
            al_ = Pt.get('alpha', Pr.get('alpha'))
            key = (tuple(col), ro, tuple(em_ or ()), Pt.get('tex', Pr.get('tex')), al_)
            if Pt.get('paint', Pr.get('paint')) == 'views' and paint_part(
                o, {'paint': 'views'}, [list(c3)] * len(mm.vertices), 1.0
            ):
                pass
            else:
                if key not in mats:
                    mats[key] = mat(
                        'prop%d' % len(mats),
                        list(col),
                        ro,
                        em_,
                        0.2 if ro < 0.6 else 0.0,
                        al_,
                        Pt.get('tex', Pr.get('tex')),
                        glowtex=bool(Pt.get('tex', Pr.get('tex'))),
                    )
                mm.materials.append(mats[key])
            bn = Pr.get('bone', 'pelvis')
            o['bone'] = (bn[:-2] + '.' + sd) if (sd and bn.endswith('.L')) else bn
            if Pr.get('follow'):
                o['follow'] = float(
                    Pr['follow']
                )
if _made:
    from mathutils.bvhtree import BVHTree as _BTf

    _po = {id(o_) for o_, _, _ in _made}

    def _bv_of(
        x,
    ):
        me_ = x.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh()
        mw_ = x.matrix_world
        t_ = _BTf.FromPolygons([tuple(mw_ @ v.co) for v in me_.vertices], [list(p_.vertices) for p_ in me_.polygons])
        x.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh_clear()
        return t_

    _skin = [_bv_of(x) for x in sc.objects if x.type == 'MESH' and id(x) not in _po and not x.name.startswith('prop_')]
    _own = {id(o_): _bv_of(o_) for o_, _, _ in _made}

    def _near(o_, bvs):
        mine_ = _own[id(o_)]
        if any(mine_.overlap(b_) for b_ in bvs):
            return 0.0
        vs_ = [o_.matrix_world @ v.co for v in o_.data.vertices]
        best_ = 9.0
        for v_ in vs_[:: max(1, len(vs_) // 300)]:
            for b_ in bvs:
                h_ = b_.find_nearest(v_)
                if h_[0] is not None:
                    best_ = min(best_, h_[3])
            if best_ <= 0.012:
                break
        return best_

    on_ = []
    left_ = []
    for o_, Pr_, Pt_ in _made:
        if Pt_.get('free', Pr_.get('free')) or _near(o_, _skin) <= 0.012:
            on_.append(o_)
        else:
            left_.append((o_, Pr_, Pt_))
    while left_:
        bvs_ = [_own[id(x)] for x in on_]
        nxt_ = [(o_, a_, b_) for o_, a_, b_ in left_ if _near(o_, bvs_) <= 0.012]
        if not nxt_:
            break
        on_ += [x[0] for x in nxt_]
        left_ = [x for x in left_ if x not in nxt_]
    if left_:
        raise SystemExit(
            'creature: S1133: these parts float off the creature (nothing within 1.2 cm): %s. Seat them on the skin ("seat": true), move them onto it or remove them; "free": "why" only when the art shows them off the body (L544)'
            % ', '.join('%s %.3f m' % (o_.name, _near(o_, _skin)) for o_, _, _ in left_)
        )
    print('creature: nothing floats: %d prop parts on the creature' % len(on_))
    import re as _re

    _chre = _re.compile(r'chain|strap|rope|leash|tether|tow|lash', _re.I)
    _hands = [
        _bv_of(x) for x in sc.objects if x.type == 'MESH' and _re.match(r'(c?hand|paw|fist|finger)', x.name, _re.I)
    ]
    _bad = []
    _bypr = {}
    for o_, Pr_, _Pt in _made:
        if _chre.search(Pr_.get('name', '')) and not Pr_.get('anchor'):
            _bypr.setdefault(Pr_.get('name'), []).append(o_)
    _skins_ = (
        [_bv_of(x) for x in sc.objects if x.type == 'MESH' and not x.name.startswith('prop_') and id(x) not in _po]
        if _bypr
        else []
    )
    for _nm, objs_ in _bypr.items():
        for o_ in objs_:
            for bv_ in _skins_:
                deep_ = 0.0
                for v_ in [o_.matrix_world @ v.co for v in o_.data.vertices][::3]:
                    odd_ = 0
                    for dr_ in (Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1))):
                        p_, n_ = v_.copy(), 0
                        for _ in range(64):
                            h_ = bv_.ray_cast(p_, dr_)
                            if h_[0] is None:
                                break
                            n_ += 1
                            p_ = h_[0] + dr_ * 1e-4
                        odd_ += n_ % 2
                    if odd_ >= 2:
                        h_ = bv_.find_nearest(v_)
                        deep_ = max(deep_, h_[3] if h_[0] is not None else 0)
                if deep_ > 0.01:
                    _bad.append('%s goes %.3f m into the body' % (o_.name, deep_))
                    break
    _fit = [_own[id(o_)] for o_, Pr_, Pt_ in _made if not _chre.search(Pr_.get('name', ''))] + _hands
    for nm_, objs_ in _bypr.items():
        for end_ in (objs_[0], objs_[-1]):
            vs_ = [end_.matrix_world @ v.co for v in end_.data.vertices]
            best_ = 9.0
            for b_ in _fit:
                if _own[id(end_)].overlap(b_):
                    best_ = 0.0
                    break
                for v_ in vs_[::2]:
                    h_ = b_.find_nearest(v_)
                    if h_[0] is not None:
                        best_ = min(best_, h_[3])
            ln_ = []
            for x in _bypr:
                if x == nm_:
                    continue
                for y in (_bypr[x][0], _bypr[x][-1]):
                    if min((_own[id(y)].find_nearest(v_)[3] or 9.0) for v_ in vs_) <= 0.03:
                        ln_.append(x)
            if best_ > 0.012 and not ln_:
                _bad.append(
                    '%s (an end of chain %s) hooks nothing (%.3f m from the nearest fitting or hand)'
                    % (end_.name, nm_, best_)
                )
    if _bad:
        raise SystemExit(
            'creature: S1134: a chain hangs from nothing the art shows: %s. Hook each end on a fitting (a cuff, ring, yoke, bar) or a hand, as the art draws it (L923)'
            % '; '.join(_bad)
        )
    if _bypr:
        print(
            'creature: chains hooked: %d chain props, every end on a fitting or a hand, none inside the body (S1134)'
            % len(_bypr)
        )

if S.get('scales'):
    _P = None
    _bd = os.path.dirname(os.path.abspath(sys.argv[sys.argv.index('--') + 1]))
    for d_ in (os.path.join(_bd, '..', 'carve'), os.path.join(_bd, '..')):
        if _P is None and os.path.exists(os.path.join(d_, 'proj.json')):
            _P = json.load(open(os.path.join(d_, 'proj.json')))
    if _P is None:
        raise SystemExit('creature: "scales" need the carve\'s proj.json, in <blend>/../carve or <blend>/.. (L797)')
    _vn = lambda s_: {'side-mirror': 'sidem'}.get(s_.replace('-rgb', ''), s_.replace('-rgb', ''))
    _imgs = {
        _vn(n.image.name.split('.png')[0]) + ('m' if n.image.name.endswith('.001') else ''): n.image
        for m_ in body.data.materials
        if m_ and m_.use_nodes
        for n in m_.node_tree.nodes
        if n.type == 'TEX_IMAGE' and n.image
    }
    _px = {
        k: (np.array(im.pixels[:]).reshape(im.size[1], im.size[0], im.channels), im.size[0], im.size[1])
        for k, im in _imgs.items()
    }

    def _col(p, n):
        kf, cf, wf, hf = _P['front']
        ks, cs, ws, hs, sg = _P['side']
        kb, cb, wb, hb = _P['back']
        st = 270 if sg < 0 else 90
        cands = [('front', kf, cf, (1, 0), (0, -1)), ('back', kb, cb, (-1, 0), (0, 1))]
        a = math.radians(st)
        cands.append(('side', ks, cs, (math.cos(a), math.sin(a)), (math.sin(a), -math.cos(a))))
        a = math.radians((st + 180) % 360)
        cands.append(('sidem', -ks, cs, (math.cos(a), math.sin(a)), (math.sin(a), -math.cos(a))))
        nm_, k_, c_, rt, lk = max(cands, key=lambda q: n[0] * q[4][0] + n[1] * q[4][1])
        if nm_ not in _px:
            nm_ = 'side'
        A, w_, h_ = _px[nm_]
        col = int((p[0] * rt[0] + p[1] * rt[1]) * k_ + c_)
        row = int(p[2] / _P['H'] * h_)
        if not (0 <= col < w_ and 0 <= row < h_):
            return None
        px = A[row, col]
        return None if (A.shape[2] > 3 and px[3] < 0.5) else px[:3]

    me_ = body.data
    vs = [v.co.copy() for v in me_.vertices]
    for Sc in S['scales']:
        r_, t_ = Sc.get('r', 0.02), Sc.get('t', 0.006)
        gap = Sc.get('gap', 1.45) * r_
        bx = Sc.get('box')
        seats = []
        for f in me_.polygons:
            c3 = f.center.copy()
            n3 = f.normal.copy()
            if bx and not (bx[0] <= c3.x <= bx[1] and bx[2] <= c3.y <= bx[3] and bx[4] <= c3.z <= bx[5]):
                continue
            px = _col(c3, n3)
            if px is None:
                continue
            h, s_, v_ = colorsys.rgb_to_hsv(*px)
            h *= 360
            if Sc['hue'][0] <= h <= Sc['hue'][1] and s_ >= Sc.get('sat', 0.4) and v_ >= Sc.get('val', 0.45):
                seats.append((c3, n3))
        seats.sort(key=lambda q: -q[0].z)
        taken = []
        cell = {}
        if Sc.get('rows'):
            rw_, pw_ = [float(q) * r_ for q in Sc['rows']]
            ax_ = Sc.get('axis', [0, 0])
            cyl_ = [
                (math.atan2(c3.y - ax_[1], c3.x - ax_[0]), math.hypot(c3.x - ax_[0], c3.y - ax_[1]), c3.z, c3, n3)
                for c3, n3 in seats
            ]
            if cyl_:
                zt_ = max(q[2] for q in cyl_)
                k_ = 0
                while True:
                    zk_ = zt_ - k_ * rw_
                    band_ = [q for q in cyl_ if abs(q[2] - zk_) <= rw_ * 0.5]
                    if zk_ < min(q[2] for q in cyl_) - rw_:
                        break
                    if band_:
                        rho_ = float(np.median([q[1] for q in band_]))
                        n_ = max(int(round(2 * math.pi * rho_ / pw_)), 1)
                        dth_ = 2 * math.pi / n_
                        cd_ = lambda a_, b_: abs(
                            (a_ - b_ + math.pi) % (2 * math.pi) - math.pi
                        )
                        for i_ in range(n_):
                            th_ = (
                                -math.pi / 2 + (i_ + (0.5 if k_ % 2 else 0.0)) * dth_
                            )
                            best_ = min(band_, key=lambda q: (cd_(q[0], th_) * q[1]) ** 2 + (q[2] - zk_) ** 2)
                            if (cd_(best_[0], th_) * best_[1]) ** 2 + (best_[2] - zk_) ** 2 <= (0.6 * r_) ** 2:
                                taken.append((best_[3], best_[4]))
                    k_ += 1
            seats_ = []
        else:
            seats_ = seats
        for c3, n3 in seats_:
            ck = tuple(int(math.floor(c3[i] / gap)) for i in range(3))
            near = [
                q
                for dx in (-1, 0, 1)
                for dy in (-1, 0, 1)
                for dz in (-1, 0, 1)
                for q in cell.get((ck[0] + dx, ck[1] + dy, ck[2] + dz), ())
            ]
            if all((c3 - q).length >= gap for q in near):
                taken.append((c3, n3))
                cell.setdefault(ck, []).append(c3)
        sr = Sc.get('smooth', 1.6) * r_
        allc = {}
        for c3, n3 in seats:
            allc.setdefault(tuple(int(math.floor(c3[i] / sr)) for i in range(3)), []).append((c3, n3))
        sm = []
        for c3, n3 in taken:
            ck = tuple(int(math.floor(c3[i] / sr)) for i in range(3))
            acc_ = Vector()
            cc_ = Vector()
            k_ = 0
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for dz in (-1, 0, 1):
                        for q, nq in allc.get((ck[0] + dx, ck[1] + dy, ck[2] + dz), ()):
                            if (q - c3).length <= sr:
                                acc_ += nq
                                cc_ += q
                                k_ += 1
            sm.append((c3 if not k_ else c3 * 0.5 + (cc_ / k_) * 0.5, acc_.normalized() if acc_.length > 1e-6 else n3))
        taken = sm
        groups = {}
        for c3, n3 in taken:
            bn = Sc.get('bone', 'spine')
            for Bx in Sc.get('bones', []):
                b2 = Bx['box']
                if b2[0] <= c3.x <= b2[1] and b2[2] <= c3.y <= b2[3] and b2[4] <= c3.z <= b2[5]:
                    bn = Bx['bone']
                    break
            groups.setdefault(bn, []).append((c3, n3))
        mt = mat('scale_' + Sc['name'], Sc.get('color', [228, 172, 48]), Sc.get('rough', 0.3), None, 0.0)
        mt.node_tree.nodes['Principled BSDF'].inputs['Metallic'].default_value = Sc.get(
            'metal', 0.15
        )
        for bn, L_ in groups.items():
            bm = bmesh.new()
            for c3, n3 in L_:
                rw = Sc.get('radial', 0.0)
                if rw > 0:
                    ra = Vector((c3.x - Sc.get('axis', [0, 0])[0], c3.y - Sc.get('axis', [0, 0])[1], 0))
                    if ra.length > 1e-6:
                        n3 = (n3 * (1 - rw) + ra.normalized() * rw).normalized()
                nn = Vector((n3.x, n3.y, 0)).normalized() if abs(n3.z) < 0.97 else n3
                axis = Vector((0, 0, 1)).cross(nn) if (Vector((0, 0, 1)).cross(nn)).length > 1e-6 else Vector((1, 0, 0))
                no = (
                    _Mx.Rotation(math.radians(Sc.get('tilt', 22)), 3, axis.normalized()) @ n3
                ).normalized()
                Rq = Vector((0, 0, 1)).rotation_difference(no).to_matrix()
                base = c3 + no * (t_ * 0.5)
                g = bmesh.ops.create_cone(bm, cap_ends=True, segments=20, radius1=r_, radius2=r_ * 0.94, depth=t_)[
                    'verts'
                ]
                pieces = [g]
                if Sc.get('emboss') == 'x':
                    for ang in (45, -45):
                        gb = bmesh.ops.create_cube(bm, size=1.0)['verts']
                        for v in gb:
                            v.co = _Mx.Rotation(math.radians(ang), 3, 'Z') @ Vector(
                                (v.co.x * r_ * 1.25, v.co.y * r_ * 0.22, v.co.z * t_ * 0.5 + t_ * 0.5)
                            )
                        pieces.append(gb)
                for gv in pieces:
                    for v in gv:
                        v.co = Rq @ v.co + base
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
            nm = 'prop_%s_%s' % (Sc['name'], bn)
            mm = bpy.data.meshes.new(nm)
            bm.to_mesh(mm)
            bm.free()
            o = bpy.data.objects.new(nm, mm)
            sc.collection.objects.link(o)
            mm.materials.append(mt)
            o['bone'] = bn
        print(
            'creature: scales %s, %d pieces on %s'
            % (Sc['name'], len(taken), ', '.join('%s %d' % (k, len(v)) for k, v in groups.items()))
        )
for Mb in S.get('membranes', []):
    nb = int(Mb.get('bones', 2))
    for sd, sg in (('L', 1), ('R', -1)):
        P = np.array([[sg * p[0]] + list(p[1:]) for p in Mb['outline']], float)
        r0 = np.array([sg * Mb['root'][0]] + list(Mb['root'][1:]), float)
        tp = np.array([sg * Mb['tip'][0]] + list(Mb['tip'][1:]), float)
        names = ['%s_%d.%s' % (Mb['name'], i + 1, sd) for i in range(nb)]
        for i, n_ in enumerate(names):
            J[n_] = [list(map(float, r0 + (tp - r0) * i / nb)), list(map(float, r0 + (tp - r0) * (i + 1) / nb))]
            parent[n_] = names[i - 1] if i else Mb.get('parent', 'spine')
        skip.extend(names)
        bm = bmesh.new()
        vs = [bm.verts.new(p) for p in P]
        f = bm.faces.new(vs if sg > 0 else list(reversed(vs)))
        bmesh.ops.triangulate(bm, faces=[f], quad_method='BEAUTY', ngon_method='BEAUTY')
        bmesh.ops.subdivide_edges(bm, edges=bm.edges[:], cuts=2, use_grid_fill=True)
        nm = 'membrane_%s.%s' % (Mb['name'], sd)
        mm = bpy.data.meshes.new(nm)
        bm.to_mesh(mm)
        bm.free()
        o = bpy.data.objects.new(nm, mm)
        sc.collection.objects.link(o)
        key = (tuple(Mb.get('color', [40, 38, 44])), float(Mb.get('rough', 0.6)), ())
        m_ = mat('membrane_%s' % Mb['name'], list(key[0]), key[1], Mb.get('emit'), 0.0)
        m_.use_backface_culling = False
        mm.materials.append(m_)
        G = [o.vertex_groups.new(name=n_) for n_ in names]
        d_ = tp - r0
        L2 = float(d_ @ d_)
        for v in mm.vertices:
            t = float(np.clip((np.array(v.co) - r0) @ d_ / L2, 0, 1)) * nb
            b_ = min(int(t), nb - 1)
            f_ = t - b_
            G[b_].add([v.index], 1.0 - 0.5 * max(0.0, f_ - 0.5) * (b_ < nb - 1), 'REPLACE')
            if b_ < nb - 1 and f_ > 0.5:
                G[b_ + 1].add([v.index], 0.5 * (f_ - 0.5), 'REPLACE')
        o['own_weights'] = True
_nob = sorted({'%s (%s)' % (o.name, o['bone']) for o in sc.objects if 'bone' in o.keys() and o['bone'] not in J})
if _nob:
    raise SystemExit(
        'creature: parts ride bones the rig does not have, so they would hang still in the air (L513): '
        + ', '.join(_nob[:8])
    )
print(
    'creature: %d limbs, %d shapes, %d props, %d bones'
    % (len(limbs), len(S.get('shapes', [])), len(S.get('props', [])), len(J))
)
J['parent'] = parent
if S.get('head_zone'):
    J['head_zone'] = S['head_zone']
if S.get('trunk_zone'):
    J['trunk_zone'] = S['trunk_zone']
J['body_skip'] = skip
json.dump(J, open(jout, 'w'), indent=1)
if PF_ and PM_ is not None:
    _pas = []
    for _o in [o for o in bpy.data.objects if o.type == 'MESH' and PM_.name in [m.name for m in o.data.materials if m]]:
        _me = _o.data
        if 'paint_at' in _me.attributes and _me.attributes['paint_at'].domain == 'POINT':
            _p1 = np.zeros(len(_me.vertices) * 3)
            _me.attributes['paint_at'].data.foreach_get('vector', _p1)
            _pas.append(_p1.reshape(-1, 3))
    if _pas:
        _pa = np.concatenate(_pas)
        for F_ in PF_:
            _q = (_pa - np.array(F_['c'], float)) / np.array(F_['r'], float)
            _n = int(((_q * _q).sum(1) <= 1).sum())
            if _n == 0:
                raise SystemExit(
                    "creature: paint_flat at %s holds none of the body (L887): give it in the carve's metres from before the swells (paint_at), not the swollen model's"
                    % (F_['c'],)
                )


def _flank_paint():
    _bo = bpy.data.objects.get('body')
    if (
        PM_ is None
        or _bo is None
        or S.get('flank_paint') is False
        or S.get('side_arm_out')
        or 'paint_at' not in _bo.data.attributes
        or 'paint_n' not in _bo.data.attributes
    ):
        return
    me_ = _bo.data
    nv_ = len(me_.vertices)
    co_ = np.zeros(nv_ * 3)
    me_.vertices.foreach_get('co', co_)
    co_ = co_.reshape(-1, 3)
    pa_ = np.zeros(nv_ * 3)
    me_.attributes['paint_at'].data.foreach_get('vector', pa_)
    pa_ = pa_.reshape(-1, 3)
    pn_ = np.zeros(nv_ * 3)
    me_.attributes['paint_n'].data.foreach_get('vector', pn_)
    pn_ = pn_.reshape(-1, 3)
    mg_ = float(S.get('flank_margin', 0.012))
    ins_ = float(S.get('flank_inset', 0.012))
    soft_ = float(S.get('flank_soft', 0.01))
    view_ = S.get('flank_view', 'auto')
    nb_ = np.array([0.0, 1.0, 0.0] if view_ == 'back' else [0.0, -1.0, 0.0])
    vns_ = ['vis_0', 'vis_180'] if view_ == 'auto' else ['vis_180' if view_ == 'back' else 'vis_0']
    arms_ = {H['arm'] for H in S.get('hands', [])} | {L_['name'] for L_ in S.get('limbs', []) if L_.get('flank')}
    tot_ = np.zeros(nv_)
    for ho_ in [o for o in bpy.data.objects if o.type == 'MESH' and o.name.startswith('chand_')] or [None]:
        for L_ in limbs:
            if L_['name'] not in arms_:
                continue
            c_, _ = curve(L_['pts'], 64)
            r_ = np.interp(np.linspace(0, 1, 64), np.linspace(0, 1, len(L_['r'])), np.array(L_['r'], float))
            sg_ = 1.0 if c_[:, 0].mean() >= 0 else -1.0
            hp_ = np.zeros((0, 3))
            if ho_ is not None:
                hp_ = np.array([ho_.matrix_world @ v.co for v in ho_.data.vertices])
                if np.sign(hp_[:, 0].mean()) != sg_:
                    continue
            d3_ = np.min(np.linalg.norm(co_[:, None, :] - c_[None], axis=2) - r_[None], axis=1)
            dyz_ = np.min(np.hypot(pa_[:, 1:2] - c_[None, :, 1], pa_[:, 2:3] - c_[None, :, 2]) - r_[None], axis=1)
            if len(hp_):
                lo_, hi_ = hp_.min(0), hp_.max(0)
                dh_ = np.maximum.reduce(
                    [lo_[1] - pa_[:, 1], pa_[:, 1] - hi_[1], lo_[2] - pa_[:, 2], pa_[:, 2] - hi_[2], np.zeros(nv_)]
                )
                dyz_ = np.minimum(dyz_, dh_)
            inner_ = float(np.min(np.abs(np.r_[c_[:, 0], hp_[:, 0]])))
            zs_ = max(2.0 * float(np.max(r_)), 0.02)
            side_ = (
                np.clip((co_[:, 0] * sg_ - 0.25 * inner_) / max(0.25 * inner_, 0.005), 0.0, 1.0)
                * (co_[:, 0] * sg_ < float(np.max(np.abs(np.r_[c_[:, 0], hp_[:, 0]]))))
                * np.clip((c_[0, 2] - co_[:, 2]) / zs_, 0.0, 1.0)
            )
            fx_ = np.clip((np.abs(pn_[:, 0]) / np.maximum(np.linalg.norm(pn_, axis=1), 1e-9) - 0.45) / 0.3, 0.0, 1.0)
            zl_ = np.argsort(c_[:, 2])
            xl_ = np.interp(co_[:, 2], c_[zl_, 2], np.abs(c_[zl_, 0]))
            out_ = (co_[:, 0] * sg_ > xl_) & (co_[:, 2] <= c_[:, 2].max()) & (co_[:, 2] >= c_[:, 2].min())
            f_ = np.clip((mg_ + soft_ - dyz_) / soft_, 0.0, 1.0) * side_ * (d3_ > 0.003) * fx_ * ~out_
            tot_ = np.maximum(tot_, f_)
            if ho_ is not None:
                break
    on_ = tot_ > 0
    if not on_.any():
        return
    tgt_ = pa_.copy()
    tgt_[on_, 0] = co_[on_, 0] - np.sign(co_[on_, 0]) * ins_
    f_ = tot_[:, None]
    pa_ = pa_ * (1 - f_) + tgt_ * f_
    if view_ == 'auto':
        tn_ = pn_ / np.maximum(np.linalg.norm(pn_, axis=1), 1e-9)[:, None]
        tn_[:, 0] = 0.0
        tn_[:, 2] *= 0.25
        tn_[:, 1] += float(S.get('flank_lean', 0.35))
        ln_ = np.linalg.norm(tn_, axis=1)
        tn_[ln_ < 1e-3] = [0.0, 1.0, 0.0]
        tn_ /= np.maximum(np.linalg.norm(tn_, axis=1), 1e-9)[:, None]
    else:
        tn_ = np.repeat(nb_[None], nv_, axis=0)
    nn_ = pn_ * (1 - f_) + tn_ * f_
    nn_ /= np.maximum(np.linalg.norm(nn_, axis=1), 1e-9)[:, None]
    me_.attributes['paint_at'].data.foreach_set('vector', pa_.ravel())
    me_.attributes['paint_n'].data.foreach_set('vector', nn_.ravel())
    for vn_ in vns_:
        if vn_ not in me_.attributes:
            continue
        vv_ = np.zeros(nv_)
        me_.attributes[vn_].data.foreach_get('value', vv_)
        vv_ = np.maximum(vv_, tot_)
        me_.attributes[vn_].data.foreach_set('value', vv_)
    me_.update()
    print(
        'creature: %d flank points beside the arms painted from the %s painting, not the arm the side art draws over them (L941)'
        % (int(on_.sum()), view_)
    )


_flank_paint()
_bo = bpy.data.objects.get('body')
if (
    PM_ is not None
    and _bo is not None
    and not S.get('side_arm_out')
    and 'paint_at' in _bo.data.attributes
    and 'paint_n' in _bo.data.attributes
):
    _me = _bo.data
    _nv = len(_me.vertices)
    _co = np.zeros(_nv * 3)
    _me.vertices.foreach_get('co', _co)
    _co = _co.reshape(-1, 3)
    _pa = np.zeros(_nv * 3)
    _me.attributes['paint_at'].data.foreach_get('vector', _pa)
    _pa = _pa.reshape(-1, 3)
    _pn = np.zeros(_nv * 3)
    _me.attributes['paint_n'].data.foreach_get('vector', _pn)
    _pn = _pn.reshape(-1, 3)
    _pn /= np.maximum(np.linalg.norm(_pn, axis=1), 1e-9)[:, None]
    _arms = {H['arm'] for H in S.get('hands', [])}
    for _ho in [o for o in bpy.data.objects if o.type == 'MESH' and o.name.startswith('chand_')]:
        _hp = np.array([_ho.matrix_world @ v.co for v in _ho.data.vertices])
        _lo3, _hi3 = _hp.min(0), _hp.max(0)
        _hh = float(_hi3[2] - _lo3[2])
        _sg = 1.0 if _hp[:, 0].mean() >= 0 else -1.0
        _inner = float(min(abs(_lo3[0]), abs(_hi3[0])))
        _fp = [(_hp[:, 1], _hp[:, 2], np.full(len(_hp), 0.004))]
        for _L in limbs:
            if _L['name'] in _arms and (_L['side'] in ('L', '') or not _L.get('mirror', True)):
                _c, _ = curve(_L['pts'], 64)
                _r = np.interp(np.linspace(0, 1, 64), np.linspace(0, 1, len(_L['r'])), np.array(_L['r'], float))
                _fp.append((_c[:, 1], _c[:, 2], _r))
        _fy = np.concatenate([f[0] for f in _fp])
        _fz = np.concatenate([f[1] for f in _fp])
        _fr = np.concatenate([f[2] for f in _fp])
        _zone = (
            (_co[:, 0] * _sg > 0.25 * _inner)
            & (_co[:, 0] * _sg < _inner + 0.15 * _hh)
            & (_co[:, 2] > _lo3[2] - 0.3 * _hh)
            & (_co[:, 2] < _hi3[2] + 1.0 * _hh)
        )
        for _L in limbs:
            if _L['name'] in _arms and (_L['side'] in ('L', '') or not _L.get('mirror', True)):
                _c3, _ = curve(_L['pts'], 64)
                _c3 = _c3 * np.array([_sg, 1.0, 1.0])
                _r3 = np.interp(np.linspace(0, 1, 64), np.linspace(0, 1, len(_L['r'])), np.array(_L['r'], float))
                _zone &= (np.linalg.norm(_co[:, None, :] - _c3[None], axis=2) - 1.4 * _r3[None]).min(1) > 0
        if _zone.sum() < 12:
            continue
        _zi = np.nonzero(_zone)[0]
        _d = np.sqrt((_pa[_zi, 1][:, None] - _fy[None]) ** 2 + (_pa[_zi, 2][:, None] - _fz[None]) ** 2) - _fr[None]
        _hit = (np.abs(_pn[_zi, 0]) > 0.6) & (_d.min(1) < 0.002)
        _share = float(_hit.mean())
        print(
            'creature: %s: %.0f%% of the flank beside it is painted from the side view where the arm lies (L940)'
            % (_ho.name, 100 * _share)
        )
        if _share > 0.12:
            raise SystemExit(
                'creature: %s: %.0f%% of the flank beside the hand is painted from the side view where the side art draws the arm and paw (L940): turn that flank to the front and back paintings (`paint_shift` with "n", read inside their outline) or paint the arm out of the side view and set "side_arm_out": true'
                % (_ho.name, 100 * _share)
            )
bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(out))
