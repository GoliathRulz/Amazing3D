import sys
import os
import json
import math
import bpy
import bmesh
import numpy as np
from mathutils import Vector

BASE_COLOUR = 'Base Color'
GLOW_COLOUR = 'Emission Color'
FROM_MAX = 'From Max'
FROM_MIN = 'From Min'
SHADER = 'Principled BSDF'
TO_MAX = 'To Max'
TO_MIN = 'To Min'
NOT_JOINED = 'not joined'
VIEW_MAP = 'proj.json'
SHAPE_NAME = 'shape%d'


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
        src_ = bs_.inputs[BASE_COLOUR].links[0].from_socket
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
        mr_.inputs[FROM_MIN].default_value = float(F_.get('edge', 0.7))
        mr_.inputs[FROM_MAX].default_value = 1.0
        mr_.inputs[TO_MIN].default_value = 1.0
        mr_.inputs[TO_MAX].default_value = 0.0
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
            st_.inputs[FROM_MIN].default_value = float(F_.get('d', 0.0))
            st_.inputs[FROM_MAX].default_value = float(F_.get('d', 0.0)) + float(F_.get('soft', 0.002))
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
            mm_.inputs[FROM_MIN].default_value = 0.3
            mm_.inputs[FROM_MAX].default_value = 0.7
            mm_.inputs[TO_MIN].default_value = 1.0 - float(F_['mottle'])
            mm_.inputs[TO_MAX].default_value = 1.0 + float(F_['mottle'])
            Lk_.new(nz_.outputs['Fac'], mm_.inputs['Value'])
            sc_ = N_.new('ShaderNodeVectorMath')
            sc_.operation = 'SCALE'
            sc_.inputs[0].default_value = _srgb2(F_['color'])[:3]
            Lk_.new(mm_.outputs['Result'], sc_.inputs['Scale'])
            Lk_.new(sc_.outputs['Vector'], mx_.inputs[7])
        for k_ in (BASE_COLOUR, GLOW_COLOUR):
            for l_ in list(bs_.inputs[k_].links):
                Lk_.remove(l_)
            if k_ == BASE_COLOUR or bs_.inputs[k_].links is not None:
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
    src_ = bs_.inputs[BASE_COLOUR].links[0].from_socket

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
        mr_.inputs[FROM_MIN].default_value = 0.8
        mr_.inputs[FROM_MAX].default_value = 1.0
        mr_.inputs[TO_MIN].default_value = 1.0
        mr_.inputs[TO_MAX].default_value = 0.0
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
    ln_.inputs[FROM_MIN].default_value = 0.0
    ln_.inputs[FROM_MAX].default_value = float(CK_.get('width', 0.04))
    ln_.inputs[TO_MIN].default_value = 1.0
    ln_.inputs[TO_MAX].default_value = 0.0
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
        ks_.inputs[FROM_MIN].default_value = float(CK_['keep_sat']) - 0.08
        ks_.inputs[FROM_MAX].default_value = float(CK_['keep_sat'])
        ks_.inputs[TO_MIN].default_value = 1.0
        ks_.inputs[TO_MAX].default_value = 0.0
        Lk_.new(hs_.outputs[1], ks_.inputs['Value'])
        msk_ = _m('MULTIPLY', msk_, ks_.outputs['Result'])
    mm_ = N_.new('ShaderNodeMix')
    mm_.data_type = 'RGBA'
    Lk_.new(msk_, mm_.inputs['Factor'])
    Lk_.new(src_, mm_.inputs[6])
    Lk_.new(mc_.outputs[2], mm_.inputs[7])
    for k_ in (BASE_COLOUR, GLOW_COLOUR):
        for l_ in list(bs_.inputs[k_].links):
            Lk_.remove(l_)
        Lk_.new(mm_.outputs[2], bs_.inputs[k_])
    print('creature: crackle drawn in %d places' % len(CK_.get('where', [])))


def show_views(me_, n_, only_):
    for vn_ in VIS_:
        me_.attributes.new(vn_, 'FLOAT', 'POINT').data.foreach_set('value', np.full(n_, float(vn_ in only_)))


def paint_from_views(Pp, me_, n_, spec_):
    if spec_.get('paint') == 'views':
        Nn_ = np.zeros(n_ * 3)
        me_.vertices.foreach_get('normal', Nn_)
        me_.attributes.new('paint_n', 'FLOAT_VECTOR', 'POINT').data.foreach_set('vector', Nn_)
        PV_ = spec_.get('paint_views')
        only_ = VIS_ if PV_ is None else ['vis_%d' % int(v) for v in PV_]
        show_views(me_, n_, only_)
    elif spec_.get('paint') == 'side':
        Pq_ = Pp.reshape(-1, 3)
        Nn_ = np.zeros((n_, 3))
        Nn_[:, 0] = np.where(Pq_[:, 0] >= 0, 1.0, -1.0)
        me_.attributes.new('paint_n', 'FLOAT_VECTOR', 'POINT').data.foreach_set('vector', Nn_.ravel())
        show_views(me_, n_, VIS_)
    else:
        me_.attributes.new('paint_n', 'FLOAT_VECTOR', 'POINT').data.foreach_set('vector', np.tile([0.0, -1.0, 0.0], n_))
        show_views(me_, n_, ['vis_0'])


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
    paint_from_views(Pp, me_, n_, spec_)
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


def grain_shade(Lk, N, P, kind, noise):
    def ramp(fac, a, b, lo=(0.35, 0.65)):
        r_ = N.new('ShaderNodeMapRange')
        r_.inputs[FROM_MIN].default_value = lo[0]
        r_.inputs[FROM_MAX].default_value = lo[1]
        r_.inputs[TO_MIN].default_value = a
        r_.inputs[TO_MAX].default_value = b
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
    return k


def surface_tex(m, rgb, kind):
    nt = m.node_tree
    N = nt.nodes
    Lk = nt.links
    bs = N[SHADER]
    tc = N.new('ShaderNodeTexCoord')
    P = tc.outputs['Object']
    if not math.isclose(TEX_SCALE, 1.0):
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

    k = grain_shade(Lk, N, P, kind, noise)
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
    if kind == 'metal':
        m['tex_kind'] = 'metal'
        bs.inputs['Metallic'].default_value = 0.9


def mat(name, rgb, rough=0.5, emit=None, coat=0.2, alpha=None, tex=None, glowtex=False):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bs = m.node_tree.nodes[SHADER]
    bs.inputs[BASE_COLOUR].default_value = srgb(rgb)
    bs.inputs['Roughness'].default_value = rough
    tex = TEX_DEFAULT if tex is None else tex
    if tex and (not emit or glowtex) and (alpha is None or alpha >= 1):
        surface_tex(m, rgb, tex)
    bs.inputs[
        'Coat Weight'
    ].default_value = coat
    if emit:
        bs.inputs[GLOW_COLOUR].default_value = srgb(emit)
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
                'creature: limb %s leans %.1f degrees out from plumb between points %d and %d, seen from the front: legs stand straight up and down (STRAIGHT LEGS, L983); put hip, knee and ankle on one upright line, or `"splay": "why"` for a sprawling crawler the art draws so'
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


def close_copy(cp_):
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


def settle_swell(Ps_, Sw, f_, me, q_):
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
        close_copy(cp_)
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
    settle_swell(Ps_, Sw, f_, me, q_)


for Sw in S.get('swell', []):
    if Sw.get('after') != 'conform':
        _swell(Sw)
