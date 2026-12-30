import sys
import os
import json
import math
import re
import bpy
import numpy as np
from mathutils import Vector
from scipy.spatial import cKDTree as _KDs
import bmesh as _bmd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mend import mend_flaps as _mflap, close_ground as _cground, mend_degenerate as _mdeg

ARM_ROOT = r'^(upper_arm\.[LR]|arm[A-Za-z]*_1(\.[LR])?)$'
HAND = 'hand.'
RIGGED_FILE = 'rigged.blend'
SHIN = 'shin.'
THIGH = 'thigh.'
UPPER_ARM = 'upper_arm.'


argv = sys.argv[sys.argv.index('--') + 1 :]
src, jfile, out = argv[0], argv[1], argv[2]


def flag(n, d=None):
    return argv[argv.index(n) + 1] if n in argv else d


os.makedirs(out, exist_ok=True)
bpy.ops.wm.open_mainfile(filepath=os.path.abspath(src))
J = json.load(open(jfile))
parents = J.pop('parent', {})
HZ = J.pop('head_zone', None)
TZ = J.pop('trunk_zone', None)


def THN(s):
    return THIGH + s if (THIGH + s) in J or ('leg1_1.' + s) not in J else 'leg1_1.' + s


BODY_SKIP = set(J.pop('body_skip', []))
JAW_SPEC = J.pop('jaw_spec', None)
_tn = sorted((n for n in J if re.fullmatch(r'tail\d+', n)), key=lambda n: int(n[4:]))
for _i, _n in enumerate(_tn):
    parents.setdefault(_n, _tn[_i - 1] if _i else ('pelvis' if 'pelvis' in J else None))
parents = {k: v for k, v in parents.items() if v}
sc = bpy.context.scene
body = sc.objects['body']
tail = sc.objects.get('tail')
bpy.ops.object.select_all(action='DESELECT')
if tail:
    bpy.context.view_layer.objects.active = tail
    tail.select_set(True)
    bpy.ops.object.convert(target='MESH')
    tail.select_set(False)
body.select_set(True)
bpy.context.view_layer.objects.active = body
dm = body.modifiers.new('dec', 'DECIMATE')
dm.ratio = ratio = min(1.0, int(flag('--tris', 60000)) / max(1, len(body.data.polygons)))
KF_ = body.vertex_groups.get('keep_fine')
if KF_:
    dm.vertex_group = 'keep_fine'
    dm.invert_vertex_group = True
    dm.vertex_group_factor = 1000.0
_cs = np.zeros(len(body.data.vertices) * 3)
body.data.vertices.foreach_get('co', _cs)
_cs = _cs.reshape(-1, 3)
_sm = _cs[np.random.default_rng(1).choice(len(_cs), min(3000, len(_cs)), replace=False)] * np.array([-1.0, 1.0, 1.0])

_sym = float(np.mean(_KDs(_cs).query(_sm)[0] < 0.005 * float(max(body.dimensions))))
if ('--dec-sym' in argv or _sym >= 0.9) and '--no-dec-sym' not in argv:
    dm.use_symmetry = True
    dm.symmetry_axis = 'X'
    print('body: decimated mirror-alike (%d%% of points have a mirror)' % round(100 * _sym))
bpy.ops.object.modifier_apply(modifier='dec')
KFP_ = None
if KF_ and flag('--tris-after'):
    _kg = body.vertex_groups.get('keep_fine')
    _ki = [
        v.index for v in body.data.vertices if _kg and any(g.group == _kg.index and g.weight > 0.5 for g in v.groups)
    ]
    KFP_ = np.array([tuple(body.data.vertices[i].co) for i in _ki]) if _ki else None
if flag('--tris-after'):
    print(
        'body: %s spared points kept by place for the decimation after weighting (L776)'
        % (0 if KFP_ is None else len(KFP_))
    )
if KF_:
    body.vertex_groups.remove(body.vertex_groups['keep_fine'])

_bd = _bmd.new()
_bd.from_mesh(body.data)
_seen = set()
_small = []

_ndeg = _mdeg(_bd)
_nflap = _mflap(_bd)
for _e in _bd.edges:
    if not _e.is_boundary or _e.index in _seen:
        continue
    _st = [_e]
    _cp = []
    _seen.add(_e.index)
    while _st:
        _a = _st.pop()
        _cp.append(_a)
        for _v in _a.verts:
            for _e2 in _v.link_edges:
                if _e2.is_boundary and _e2.index not in _seen:
                    _seen.add(_e2.index)
                    _st.append(_e2)
    if len(_cp) <= 24:
        _small.append(_cp)
    elif max(_v.co.z for _a in _cp for _v in _a.verts) < 0.03:
        _small.append(_cp)
        _nsole = globals().get('_nsole', 0) + 1
_uvl = _bd.loops.layers.uv.active
for _cp in _small:
    _nf = _bmd.ops.holes_fill(_bd, edges=_cp, sides=0)['faces']
    _tf = _bmd.ops.triangulate(_bd, faces=_nf)['faces']
    if _uvl is not None:
        for _f in _tf:
            for _l in _f.loops:
                _src = next((_l2 for _l2 in _l.vert.link_loops if _l2.face not in _tf), None)
                if _src is not None:
                    _l[_uvl].uv = _src[_uvl].uv.copy()
_nsole2 = _cground(_bd)
_nflap += _mflap(_bd)
if _small or _nflap or _nsole2 or _ndeg:
    _bd.to_mesh(body.data)
    body.data.update()
    print(
        'body: closed %d small holes the decimation tore, %d open soles (L694), %d faces with no area collapsed, %d flap faces off and %d soles closed flat (L696)'
        % (len(_small) - globals().get('_nsole', 0), globals().get('_nsole', 0), _ndeg, _nflap, _nsole2)
    )
_bd.free()
for o in [o for o in sc.objects if o.type == 'MESH' and o.name.startswith('rigid_')]:
    bpy.ops.object.select_all(action='DESELECT')
    o.select_set(True)
    bpy.context.view_layer.objects.active = o
    dm = o.modifiers.new('dec', 'DECIMATE')
    dm.ratio = ratio
    bpy.ops.object.modifier_apply(modifier='dec')
parts = [o for o in sc.objects if o.type == 'MESH' and o.name.startswith('part_')]
for o in parts:
    if o.get('attach') or len(o.data.polygons) < 3000:
        continue
    bpy.ops.object.select_all(action='DESELECT')
    o.select_set(True)
    bpy.context.view_layer.objects.active = o
    dm = o.modifiers.new('dec', 'DECIMATE')
    dm.ratio = ratio
    bpy.ops.object.modifier_apply(modifier='dec')


def fair_rims(o):
    """each open edge (a neckline, a hem, a cuff) smoothed along itself: the decimation left the jacket's and the
    collar's necklines wavy and ragged (a character, seen from above)"""
    n = int(flag('--rim-fair', 6))
    import bmesh

    bm = bmesh.new()
    bm.from_mesh(o.data)
    bm.verts.ensure_lookup_table()
    nb = {}
    for e in bm.edges:
        if e.is_boundary:
            a_, b_ = e.verts[0].index, e.verts[1].index
            nb.setdefault(a_, []).append(b_)
            nb.setdefault(b_, []).append(a_)
    rim = [v for v, ns in nb.items() if len(ns) == 2]
    for _ in range(n):
        new = {v: bm.verts[v].co * 0.5 + (bm.verts[nb[v][0]].co + bm.verts[nb[v][1]].co) * 0.25 for v in rim}
        for v, c in new.items():
            bm.verts[v].co = c
    bm.to_mesh(o.data)
    bm.free()
    o.data.update()
    return len(rim)


for o in parts:
    if not o.get('attach'):
        fair_rims(o)
if tail:
    dm = tail.modifiers.new('dec', 'DECIMATE')
    dm.ratio = 0.5
    bpy.context.view_layer.objects.active = tail
    bpy.ops.object.modifier_apply(modifier='dec')
arm = bpy.data.armatures.new('skel')
ao = bpy.data.objects.new('skel', arm)
sc.collection.objects.link(ao)
bpy.ops.object.select_all(action='DESELECT')
bpy.context.view_layer.objects.active = ao
ao.select_set(True)
bpy.ops.object.mode_set(mode='EDIT')
for nm, (h, t) in J.items():
    b = arm.edit_bones.new(nm)
    b.head = Vector(h)
    b.tail = Vector(t)
for nm, p in parents.items():
    if nm not in arm.edit_bones or p not in arm.edit_bones:
        continue
    arm.edit_bones[nm].parent = arm.edit_bones[p]
    arm.edit_bones[nm].use_connect = (arm.edit_bones[nm].head - arm.edit_bones[p].tail).length < 1e-4
HH_ = [] if flag('--hip-helper') == 'off' else [s_ for s_ in 'LR' if (THIGH + s_) in J and 'pelvis' in J]
for s_ in HH_:
    tb_ = arm.edit_bones[THIGH + s_]
    hb_ = arm.edit_bones.new('hip.' + s_)
    hb_.head = tb_.head.copy()
    hb_.tail = tb_.head + (tb_.tail - tb_.head) * 0.5
    hb_.roll = tb_.roll
    hb_.parent = arm.edit_bones['pelvis']
    hb_.use_connect = False
    hb_.use_deform = False
JH_ = (
    []
    if flag('--joint-helper') == 'off'
    else [
        (hn_ + '.' + s_, lo_ + '.' + s_, up_ + '.' + s_, float(flag('--' + hn_ + '-band', bd0_)), rr_)
        for hn_, lo_, up_, bd0_, rr_ in (
            ('knee', 'shin', 'thigh', 0.06, 0.12),
            ('elbow', 'forearm', 'upper_arm', 0.05, 0.08),
        )
        for s_ in 'LR'
        if (lo_ + '.' + s_) in J and (up_ + '.' + s_) in J
    ]
)
for hn_, lo_, up_, _bd, _rr in JH_:
    lb_ = arm.edit_bones[lo_]
    hb_ = arm.edit_bones.new(hn_)
    hb_.head = lb_.head.copy()
    hb_.tail = lb_.head + (lb_.tail - lb_.head) * 0.5
    hb_.roll = lb_.roll
    hb_.parent = arm.edit_bones[up_]
    hb_.use_connect = False
    hb_.use_deform = False
bpy.ops.object.mode_set(mode='OBJECT')
for hn_, lo_, _up, _bd, _rr in JH_:
    c_ = ao.pose.bones[hn_].constraints.new('COPY_ROTATION')
    c_.target = ao
    c_.subtarget = lo_
    c_.owner_space = 'LOCAL'
    c_.target_space = 'LOCAL'
    c_.mix_mode = 'REPLACE'
    c_.influence = 0.5
for s_ in HH_:
    c_ = ao.pose.bones['hip.' + s_].constraints.new('COPY_ROTATION')
    c_.target = ao
    c_.subtarget = THIGH + s_
    c_.owner_space = 'LOCAL'
    c_.target_space = 'LOCAL'
    c_.mix_mode = 'REPLACE'
    c_.influence = 0.5
report = []
for o in [body] + ([tail] if tail else []):
    bpy.ops.object.select_all(action='DESELECT')
    o.select_set(True)
    ao.select_set(True)
    bpy.context.view_layer.objects.active = ao
    bpy.ops.object.parent_set(type='ARMATURE_AUTO')
    heat_miss = sum(1 for v in o.data.vertices if not any(g.weight > 1e-3 for g in v.groups))
    if heat_miss > 0.2 * len(o.data.vertices):
        vs0_ = float(flag('--proxy-voxel', 0.008 * max(1.0, max(o.dimensions) / 1.7) ** 0.5))
        px = None
        for vs_ in (vs0_, vs0_ * 1.5, vs0_ * 0.7, vs0_ * 2, vs0_ * 3):
            if px is not None:
                bpy.data.objects.remove(px, do_unlink=True)
            bpy.ops.object.select_all(action='DESELECT')
            o.select_set(True)
            bpy.context.view_layer.objects.active = o
            bpy.ops.object.duplicate()
            px = bpy.context.active_object
            px.parent = None
            for m_ in list(px.modifiers):
                px.modifiers.remove(m_)
            import bmesh as _bmh

            bmx_ = _bmh.new()
            bmx_.from_mesh(px.data)
            _bmh.ops.holes_fill(bmx_, edges=[e_ for e_ in bmx_.edges if e_.is_boundary], sides=0)
            bmx_.to_mesh(px.data)
            bmx_.free()
            px.data.update()
            px.vertex_groups.clear()
            rm = px.modifiers.new('vox', 'REMESH')
            rm.mode = 'VOXEL'
            rm.voxel_size = vs_
            bpy.ops.object.modifier_apply(modifier='vox')
            bpy.ops.object.select_all(action='DESELECT')
            px.select_set(True)
            ao.select_set(True)
            bpy.context.view_layer.objects.active = ao
            bpy.ops.object.parent_set(type='ARMATURE_AUTO')
            pmiss_ = sum(1 for v in px.data.vertices if not any(g.weight > 1e-3 for g in v.groups)) / max(
                1, len(px.data.vertices)
            )
            if pmiss_ < 0.2:
                break
            report.append(
                '%s: bone heat missed %d%% of a %.1f mm voxel copy, trying coarser' % (o.name, 100 * pmiss_, 1000 * vs_)
            )
        o.vertex_groups.clear()
        for g in px.vertex_groups:
            o.vertex_groups.new(name=g.name)
        bpy.ops.object.select_all(action='DESELECT')
        o.select_set(True)
        bpy.context.view_layer.objects.active = o
        dt = o.modifiers.new('dt', 'DATA_TRANSFER')
        dt.object = px
        dt.use_vert_data = True
        dt.data_types_verts = {'VGROUP_WEIGHTS'}
        dt.vert_mapping = 'POLYINTERP_NEAREST'
        dt.layers_vgroup_select_src = 'ALL'
        dt.layers_vgroup_select_dst = 'NAME'
        bpy.ops.object.modifier_move_to_index(modifier='dt', index=0)
        bpy.ops.object.modifier_apply(modifier='dt')
        bpy.data.objects.remove(px, do_unlink=True)
        report.append(
            '%s: bone heat missed %d of %d points, so it ran on a voxel copy'
            % (o.name, heat_miss, len(o.data.vertices))
        )
    tb_ = {n for n in J if n.startswith('tail')}
    for vg in list(o.vertex_groups):
        if tail and (o is tail) != (vg.name in tb_) or vg.name in BODY_SKIP:
            o.vertex_groups.remove(vg)
    if o is tail and 'pelvis' in J and 'tail1' in J and flag('--tail-root', '0.06') != 'off':
        th_ = Vector(J['tail1'][0])
        tr_ = float(flag('--tail-root', 0.06))
        pgt_ = o.vertex_groups.get('pelvis') or o.vertex_groups.new(name='pelvis')
        for v in o.data.vertices:
            u_ = max(0.0, min(1.0, ((v.co - th_).length - 0.03) / tr_))
            f_ = 1 - u_ * u_ * (3 - 2 * u_)
            if f_ <= 1e-3:
                continue
            for g in v.groups:
                if o.vertex_groups[g.group].name != 'pelvis':
                    o.vertex_groups[g.group].add([v.index], g.weight * (1 - f_), 'REPLACE')
            pgt_.add([v.index], f_, 'REPLACE')
    nov = sum(1 for v in o.data.vertices if not any(g.weight > 1e-3 for g in v.groups))
    if flag('--weights') == 'distance' and o is body:
        for g in list(o.vertex_groups):
            o.vertex_groups.remove(g)
        nov = len(o.data.vertices)
    if nov > 0.5 * len(o.data.vertices):
        tb = [n for n in J if (not tail or n.startswith('tail') == (o is tail)) and n not in BODY_SKIP]
        co_ = np.array([v.co[:] for v in o.data.vertices])
        A_ = np.array([J[n][0] for n in tb], float)
        D_ = np.array([J[n][1] for n in tb], float) - A_
        dd_ = np.empty((len(co_), len(tb)))
        for k_ in range(len(tb)):
            t_ = np.clip(((co_ - A_[k_]) @ D_[k_]) / max(float(D_[k_] @ D_[k_]), 1e-9), 0, 1)
            dd_[:, k_] = np.linalg.norm(A_[k_] + t_[:, None] * D_[k_] - co_, axis=1)
        hh_ = float(max(o.dimensions))
        dm_ = dd_.min(1, keepdims=True)
        W_ = np.where(dd_ <= dm_ * 1.35 + 0.01 * hh_, 1.0 / np.maximum(dd_, 1e-4) ** 4, 0.0)
        W_ /= W_.sum(1, keepdims=True)
        ed_ = np.zeros(len(o.data.edges) * 2, int)
        o.data.edges.foreach_get('vertices', ed_)
        ed_ = ed_.reshape(-1, 2)
        dg_ = np.bincount(ed_.ravel(), minlength=len(co_)).astype(float)[:, None]
        for _ in range(6):
            Sm_ = np.zeros_like(W_)
            np.add.at(Sm_, ed_[:, 0], W_[ed_[:, 1]])
            np.add.at(Sm_, ed_[:, 1], W_[ed_[:, 0]])
            W_ = np.where(dg_ > 0, 0.5 * W_ + 0.5 * Sm_ / np.maximum(dg_, 1), W_)
        top_ = np.argsort(-W_, axis=1)[:, :4]
        for g in list(o.vertex_groups):
            o.vertex_groups.remove(g)
        VG_ = {n: o.vertex_groups.new(name=n) for n in tb}
        for i_ in range(len(co_)):
            ws_ = W_[i_, top_[i_]]
            ws_ = np.where(ws_ > 0.02, ws_, 0.0)
            sm_ = ws_.sum() or 1.0
            for k_, w_ in zip(top_[i_], ws_):
                if w_ > 0:
                    VG_[tb[k_]].add([i_], float(w_ / sm_), 'REPLACE')
        report.append(
            '%s: bone heat missed %d of %d points, so every point is weighed by its distance to the bones near it'
            % (o.name, nov, len(co_))
        )
        nov = 0
    if nov:
        tb = [n for n in J if (not tail or n.startswith('tail') == (o is tail)) and n not in BODY_SKIP]
        for v in o.data.vertices:
            if any(g.weight > 1e-3 for g in v.groups):
                continue

            def dseg(n, c=v.co):
                a, b = Vector(J[n][0]), Vector(J[n][1])
                d = b - a
                t = max(0.0, min(1.0, (c - a).dot(d) / max(d.dot(d), 1e-9)))
                return (a + d * t - c).length

            best = min(tb, key=dseg)
            o.vertex_groups.get(best, None) or o.vertex_groups.new(name=best)
            o.vertex_groups[best].add([v.index], 1.0, 'REPLACE')
    if o is body:
        def dsb_(c, n):
            a, b = Vector(J[n][0]), Vector(J[n][1])
            d = b - a
            t = max(0.0, min(1.0, (c - a).dot(d) / max(d.dot(d), 1e-9)))
            return (a + d * t - c).length

        armb_ = [n for n in J if n.startswith(('upper_arm', 'forearm', 'hand'))]
        legb_ = [n for n in J if n.startswith(('thigh', 'shin', 'foot', 'pelvis'))]
        arm_g = {
            g.index
            for g in o.vertex_groups
            if g.name.startswith(('upper_arm', 'forearm', 'hand', 'finger', 'thumb'))
            or re.match(r'^arm[A-Za-z]*_\d', g.name)
        }
        nl_ = 0
        if armb_ and legb_:
            for v in o.data.vertices:
                if not any(g.group in arm_g and g.weight > 1e-3 for g in v.groups):
                    continue
                f_ = min(
                    1.0, max(0.0, (min(dsb_(v.co, n) for n in armb_) - min(dsb_(v.co, n) for n in legb_) - 0.01) / 0.03)
                )
                if f_ <= 0:
                    continue
                if not any(
                    g.group not in arm_g and g.weight > 1e-3 for g in v.groups
                ):
                    lb_ = min(legb_, key=lambda n: dsb_(v.co, n))
                    o.vertex_groups.get(lb_, None) or o.vertex_groups.new(name=lb_)
                    o.vertex_groups[lb_].add([v.index], 1e-3, 'REPLACE')
                ws = [(g.group, g.weight * (1 - f_) if g.group in arm_g else g.weight) for g in v.groups]
                tot = sum(w for _, w in ws)
                if tot - sum(w for g_, w in ws if g_ in arm_g) < 1e-6:
                    continue
                for gi_, w in ws:
                    o.vertex_groups[gi_].add([v.index], w / tot, 'REPLACE')
                nl_ += 1
        if nl_:
            report.append('%s: %d points nearer a leg than an arm let go of their arm weights' % (o.name, nl_))
        ta_ = float(flag('--trunk-arm', 0.7))
        nt_ = 0
        for un_ in [n_ for n_ in J if re.match(ARM_ROOT, n_)]:
            if un_ not in o.vertex_groups:
                continue
            hx_ = abs(J[un_][0][0])
            hz_ = J[un_][0][2]
            sg_ = 1.0 if J[un_][0][0] > 0 else -1.0
            tr_ = [n for n in ('chest', 'spine') if n in o.vertex_groups]
            if not tr_:
                continue
            ug_ = o.vertex_groups[un_].index
            for v in o.data.vertices:
                if v.co.x * sg_ < 0 or v.co.z > hz_ + 0.08:
                    continue
                f_ = min(1.0, max(0.0, (ta_ * hx_ - abs(v.co.x)) / (0.25 * hx_))) * min(
                    1.0, max(0.0, (hz_ + 0.08 - v.co.z) / 0.08)
                )
                if f_ <= 0:
                    continue
                ws = {g.group: g.weight for g in v.groups}
                aw_ = sum(w for g_, w in ws.items() if g_ in arm_g)
                if aw_ <= 1e-3:
                    continue
                ws = {g_: (w * (1 - f_) if g_ in arm_g else w) for g_, w in ws.items()}
                tn_ = min(tr_, key=lambda n: dsb_(v.co, n))
                tg_ = o.vertex_groups[tn_].index
                ws[tg_] = ws.get(tg_, 0.0) + aw_ * f_
                tot = sum(ws.values())
                for gi_, w in ws.items():
                    o.vertex_groups[gi_].add([v.index], w / tot, 'REPLACE')
                nt_ += 1
        if nt_:
            report.append('%s: %d trunk points inside the shoulders let go of their arm weights' % (o.name, nt_))
        if flag('--arm-reach'):
            ar_ = float(flag('--arm-reach'))
            nr_ = 0
            tr_ = [n for n in ('chest', 'spine', 'neck', 'pelvis') if n in o.vertex_groups]
            for sd_ in ('L', 'R'):
                ab_ = [
                    n_
                    for n_ in J
                    if re.match(r'^(upper_arm|forearm|arm[A-Za-z]*_\d)\.' + sd_ + '$', n_) and n_ in o.vertex_groups
                ]
                if not ab_ or not tr_:
                    continue
                sg_ = {o.vertex_groups[n_].index for n_ in ab_} | {
                    g.index
                    for g in o.vertex_groups
                    if re.match(r'^(hand|palm|finger|thumb)', g.name) and g.name.endswith('.' + sd_)
                }

                def sgd_(c, n_):
                    a_, b_ = Vector(J[n_][0]), Vector(J[n_][1])
                    d_ = b_ - a_
                    t_ = max(0.0, min(1.0, (c - a_).dot(d_) / max(d_.length_squared, 1e-12)))
                    return (c - (a_ + d_ * t_)).length

                for v in o.data.vertices:
                    ws = {g.group: g.weight for g in v.groups}
                    aw_ = sum(w for g_, w in ws.items() if g_ in sg_)
                    if aw_ <= 1e-3:
                        continue
                    f_ = min(1.0, max(0.0, (min(sgd_(v.co, n_) for n_ in ab_) - ar_) / (0.5 * ar_)))
                    if f_ <= 0:
                        continue
                    ws = {g_: (w * (1 - f_) if g_ in sg_ else w) for g_, w in ws.items()}
                    tn_ = min(tr_, key=lambda n: dsb_(v.co, n))
                    tg_ = o.vertex_groups[tn_].index
                    ws[tg_] = ws.get(tg_, 0.0) + aw_ * f_
                    tot = sum(ws.values())
                    for gi_, w in ws.items():
                        o.vertex_groups[gi_].add([v.index], w / tot, 'REPLACE')
                    nr_ += 1
            if nr_:
                report.append('%s: %d points beyond --arm-reach of the arm let go of it (L951)' % (o.name, nr_))
        if flag('--tail-reach'):
            tq_ = float(flag('--tail-reach'))
            nq_ = 0
            tb_ = [n_ for n_ in J if re.match(r'^tail\d*$', n_) and n_ in o.vertex_groups]
            tr2_ = [n for n in ('pelvis', 'spine', 'chest') if n in o.vertex_groups]
            if tb_ and tr2_:
                tg2_ = {o.vertex_groups[n_].index for n_ in tb_}

                def tsd_(c, n_):
                    a_, b_ = Vector(J[n_][0]), Vector(J[n_][1])
                    d_ = b_ - a_
                    t_ = max(0.0, min(1.0, (c - a_).dot(d_) / max(d_.length_squared, 1e-12)))
                    return (c - (a_ + d_ * t_)).length

                for v in o.data.vertices:
                    ws = {g.group: g.weight for g in v.groups}
                    tw_ = sum(w for g_, w in ws.items() if g_ in tg2_)
                    if tw_ <= 1e-3:
                        continue
                    f_ = min(1.0, max(0.0, (min(tsd_(v.co, n_) for n_ in tb_) - tq_) / (0.5 * tq_)))
                    if f_ <= 0:
                        continue
                    ws = {g_: (w * (1 - f_) if g_ in tg2_ else w) for g_, w in ws.items()}
                    tn_ = min(tr2_, key=lambda n: dsb_(v.co, n))
                    tg_ = o.vertex_groups[tn_].index
                    ws[tg_] = ws.get(tg_, 0.0) + tw_ * f_
                    tot = sum(ws.values())
                    for gi_, w in ws.items():
                        o.vertex_groups[gi_].add([v.index], w / tot, 'REPLACE')
                    nq_ += 1
            if nq_:
                report.append('%s: %d points beyond --tail-reach of the tail let go of it (L1174)' % (o.name, nq_))
        au_ = float(flag('--arm-under', 0.6))
        nu_ = 0
        for un_ in [n_ for n_ in J if re.match(ARM_ROOT, n_)]:
            if un_ not in o.vertex_groups:
                continue
            a_, b_ = Vector(J[un_][0]), Vector(J[un_][1])
            L_ = (b_ - a_).length
            if L_ < 1e-4 or abs(b_.z - a_.z) > 0.5 * L_:
                continue
            fn_ = (
                un_.replace('upper_arm', 'forearm')
                if un_.startswith('upper_arm')
                else re.sub(r'_1(?=(\.[LR])?$)', '_2', un_)
            )
            tr_ = [n for n in ('chest', 'spine', 'pelvis') if n in o.vertex_groups]
            if not tr_:
                continue
            R_ = max(
                L_, (Vector(J[fn_][1]) - Vector(J[fn_][0])).length if fn_ in J else 0.0
            )
            sg_ = 1.0 if a_.x > 0 else -1.0
            lo_ = min(a_.x * sg_, b_.x * sg_)
            hi_ = max(a_.x * sg_, b_.x * sg_)
            for v in o.data.vertices:
                if v.co.x * sg_ < lo_ - 0.25 * L_ or v.co.x * sg_ > hi_:
                    continue
                t_ = max(0.0, min(1.0, (v.co.x - a_.x) / ((b_.x - a_.x) or 1e-9)))
                zl_ = a_.z + (b_.z - a_.z) * t_
                f_ = min(1.0, max(0.0, (zl_ - v.co.z - au_ * R_) / (0.25 * R_)))
                if fn_ in J:
                    f_ *= min(1.0, max(0.0, (dsb_(v.co, fn_) - 0.65 * R_) / (0.25 * R_)))
                if f_ <= 0:
                    continue
                ws = {g.group: g.weight for g in v.groups}
                aw_ = sum(w for g_, w in ws.items() if g_ in arm_g)
                if aw_ <= 1e-3:
                    continue
                ws = {g_: (w * (1 - f_) if g_ in arm_g else w) for g_, w in ws.items()}
                tn_ = min(tr_, key=lambda n: dsb_(v.co, n))
                tg_ = o.vertex_groups[tn_].index
                ws[tg_] = ws.get(tg_, 0.0) + aw_ * f_
                tot = sum(ws.values())
                for gi_, w in ws.items():
                    o.vertex_groups[gi_].add([v.index], w / tot, 'REPLACE')
                nu_ += 1
        if nu_:
            report.append(
                '%s: %d trunk points under a level upper arm let go of their arm weights (L886)' % (o.name, nu_)
            )
        nb_ = None
        for un_ in [n_ for n_ in J if re.match(ARM_ROOT, n_)]:
            if un_ not in o.vertex_groups:
                continue
            h_ = np.array(J[un_][0])
            L_ = float(np.linalg.norm(np.array(J[un_][1]) - h_))
            co_ = np.array([v.co[:] for v in o.data.vertices]) if nb_ is None else co_
            dd_ = np.linalg.norm(co_ - h_, axis=1)
            np_ = int(flag('--shoulder-points', 300))
            rr_ = max(
                0.6 * L_,
                min(float(flag('--shoulder-reach', 1.5)) * L_, float(np.sort(dd_)[min(np_ - 1, len(dd_) - 1)])),
            )
            sel_ = np.nonzero(dd_ < rr_)[0]
            if not len(sel_):
                continue
            s5_ = sel_[np.linalg.norm(co_[sel_] - h_, axis=1) < 0.5 * L_]
            aw_ = (
                np.array([sum(g.weight for g in o.data.vertices[int(i)].groups if g.group in arm_g) for i in s5_])
                if len(s5_)
                else np.zeros(1)
            )
            if (
                un_.startswith('upper_arm')
                and ((aw_ > 0.1) & (aw_ < 0.9)).mean() >= 0.12
                and (aw_ >= 0.5).any()
                and (aw_ < 0.5).any()
            ):
                continue
            if nb_ is None:
                nb_ = [[] for _ in range(len(o.data.vertices))]
                for e_ in o.data.edges:
                    a_, b_ = e_.vertices
                    nb_[a_].append(b_)
                    nb_[b_].append(a_)
            W_ = {int(i): {g.group: g.weight for g in o.data.vertices[int(i)].groups} for i in sel_}
            tr2_ = [n for n in ('chest', 'spine') if n in o.vertex_groups]
            if not un_.startswith('upper_arm') and tr2_:
                u_ = (np.array(J[un_][1]) - h_) / max(L_, 1e-6)
                tg2_ = o.vertex_groups[tr2_[0]].index
                for i in W_:
                    t_ = float((co_[i] - h_) @ u_) / max(L_, 1e-6)
                    fd_ = float(flag('--shoulder-fade', 0.3))
                    f_ = min(
                        1.0, max(0.0, (t_ + fd_ / 2) / fd_)
                    )
                    if f_ >= 1.0:
                        continue
                    ws = W_[i]
                    aw2_ = sum(w for g_, w in ws.items() if g_ in arm_g)
                    if aw2_ <= 1e-3:
                        continue
                    ws = {g_: (w * f_ if g_ in arm_g else w) for g_, w in ws.items()}
                    ws[tg2_] = ws.get(tg2_, 0.0) + aw2_ * (1 - f_)
                    W_[i] = ws

            def wof_(i):
                return W_[i] if i in W_ else {g.group: g.weight for g in o.data.vertices[i].groups}

            for _ in range(int(flag('--shoulder-ease', 8))):
                N_ = {}
                for i in W_:
                    acc_ = {}
                    for j in nb_[i]:
                        for g_, w_ in wof_(j).items():
                            acc_[g_] = acc_.get(g_, 0.0) + w_ / max(1, len(nb_[i]))
                    m_ = {g_: 0.5 * W_[i].get(g_, 0.0) + 0.5 * acc_.get(g_, 0.0) for g_ in set(W_[i]) | set(acc_)}
                    t_ = sum(m_.values()) or 1.0
                    N_[i] = {g_: w_ / t_ for g_, w_ in m_.items() if w_ / t_ > 1e-4}
                W_ = N_
            for i, ws in W_.items():
                for g in list(o.data.vertices[i].groups):
                    if g.group not in ws:
                        o.vertex_groups[g.group].remove([i])
                for g_, w_ in ws.items():
                    o.vertex_groups[g_].add([i], w_, 'REPLACE')
            report.append('%s: the skin round %s blended, %d points' % (o.name, un_, len(W_)))
    if o is body and flag('--shell'):
        sh_ = [float(x) for x in str(flag('--shell')).split(',')]
        sz_ = sh_[0]
        sx_ = sh_[1] if len(sh_) > 1 else 1e9
        sz2_ = (
            sh_[2] if len(sh_) > 2 else 1e9
        )
        tr3_ = [n for n in ('chest', 'spine') if n in o.vertex_groups]
        ns3_ = 0
        if tr3_:
            tg3_ = o.vertex_groups[tr3_[0]].index
            for v in o.data.vertices:
                f_ = max(
                    min(1.0, max(0.0, (v.co.z - sz_) / 0.04)) * min(1.0, max(0.0, (sx_ - abs(v.co.x)) / 0.04)),
                    min(1.0, max(0.0, (v.co.z - sz2_) / 0.04)),
                )
                if f_ <= 0:
                    continue
                ws = {g.group: g.weight for g in v.groups}
                aw_ = sum(w for g_, w in ws.items() if g_ in arm_g)
                if aw_ <= 1e-3:
                    continue
                ws = {g_: (w * (1 - f_) if g_ in arm_g else w) for g_, w in ws.items()}
                ws[tg3_] = ws.get(tg3_, 0.0) + aw_ * f_
                for g in list(v.groups):
                    if g.group not in ws:
                        o.vertex_groups[g.group].remove([v.index])
                tot = sum(ws.values())
                for g_, w_ in ws.items():
                    o.vertex_groups[g_].add([v.index], w_ / tot, 'REPLACE')
                ns3_ += 1
            report.append('%s: the shell above %.2f m holds still, %d points let go of the arms' % (o.name, sz_, ns3_))
    if o is body and 'pelvis' in J and flag('--seat-thigh', '0.15') != 'off':
        keep_ = float(flag('--seat-thigh', 0.15))
        pg_ = o.vertex_groups.get('pelvis') or o.vertex_groups.new(name='pelvis')
        ns_ = 0
        for sd_ in ('L', 'R'):
            tn_ = THN(sd_)
            if tn_ not in J or tn_ not in o.vertex_groups:
                continue
            H_ = Vector(J[tn_][0])
            tg_ = o.vertex_groups[tn_]
            sg_ = 1.0 if H_.x >= 0 else -1.0
            for v in o.data.vertices:
                c = v.co
                if c.x * sg_ < -0.01 or abs(c.x) > abs(H_.x) + 0.16 or c.z > H_.z + 0.40:
                    continue
                by_ = min(1.0, max(0.0, (c.y - H_.y) / float(flag('--seat-back', 0.04))))
                hz_ = min(
                    1.0, max(0.0, (c.z - H_.z + float(flag('--seat-below', 0.04))) / float(flag('--seat-up', 0.10)))
                )
                up_ = min(
                    1.0, max(0.0, (c.z - H_.z - 0.04) / float(flag('--seat-up', 0.10)))
                )
                lx_ = min(
                    1.0,
                    max(
                        0.0,
                        (abs(H_.x) + float(flag('--seat-side', 0.10)) - abs(c.x))
                        / float(flag('--seat-side-fade', 0.05)),
                    ),
                )
                f_ = (
                    max((by_ * by_ * (3 - 2 * by_)) * (hz_ * hz_ * (3 - 2 * hz_)), up_ * up_ * (3 - 2 * up_))
                    * (1 - keep_)
                    * lx_
                    * lx_
                    * (3 - 2 * lx_)
                )
                bt_ = max(
                    min(1.0, max(0.0, (c.y - H_.y + 0.01) / 0.03)),
                    min(1.0, max(0.0, (abs(c.x) - abs(H_.x) - 0.06) / 0.04))
                    * min(1.0, max(0.0, (c.y - H_.y + 0.06) / 0.03)),
                )
                bs_ = bt_ * bt_ * (3 - 2 * bt_)
                tz_ = float(flag('--thigh-top', 0.10)) * (1 - bs_) + float(flag('--thigh-top-back', -0.03)) * bs_
                tt_ = min(1.0, max(0.0, (c.z - H_.z - tz_) / 0.08))
                f_ = max(f_, tt_ * tt_ * (3 - 2 * tt_))
                if f_ <= 1e-3:
                    continue
                w_ = next((g.weight for g in v.groups if g.group == tg_.index), 0.0)
                if w_ <= 1e-3:
                    continue
                wp_ = next((g.weight for g in v.groups if g.group == pg_.index), 0.0)
                tg_.add([v.index], w_ * (1 - f_), 'REPLACE')
                pg_.add([v.index], wp_ + w_ * f_, 'REPLACE')
                ns_ += 1
        if ns_:
            report.append('%s: %d seat points moved from the thigh to the pelvis' % (o.name, ns_))
    fixed = fused = 0
    if o is body:
        import numpy as np

        names = [n for n in J if not n.startswith('tail')]
        A_ = np.array([J[n][0] for n in names])
        B_ = np.array([J[n][1] for n in names])
        D_ = B_ - A_
        co_ = np.zeros(len(o.data.vertices) * 3)
        o.data.vertices.foreach_get('co', co_)
        co_ = co_.reshape(-1, 3)
        t_ = np.clip(np.einsum('vbk,bk->vb', co_[:, None, :] - A_[None], D_) / np.maximum((D_ * D_).sum(1), 1e-9), 0, 1)
        dist_ = np.linalg.norm(co_[:, None, :] - (A_[None] + t_[..., None] * D_[None]), axis=2)
        near = dist_.argmin(1)
        gi = {vg.index: vg.name for vg in o.vertex_groups}

        def give(vi, keep, nm_=None):
            vi = int(vi)
            v = o.data.vertices[vi]
            ws = {gi[g.group]: g.weight for g in v.groups if gi[g.group] in keep and g.weight > 1e-3}
            for g in list(v.groups):
                o.vertex_groups[g.group].remove([vi])
            if not ws:
                ws = {nm_ or min(keep, key=lambda n: dist_[vi, names.index(n)]): 1.0}
            tot = sum(ws.values())
            for n, w in ws.items():
                (o.vertex_groups.get(n) or o.vertex_groups.new(name=n)).add([vi], w / tot, 'REPLACE')

        gap = float(flag('--part-gap', 0.012))
        band = 0.006
        legx = max(
            [abs(J[n][e][0]) for n in J if n.split('.')[0] in ('thigh', 'shin', 'foot') for e in (0, 1)] or [0.1]
        )
        top = min([J[n][0][2] for n in J if n.startswith(UPPER_ARM)] or [0]) - 0.06
        low = min([J[n][1][2] for n in J if n.startswith(HAND)] or [0]) - 0.04
        body_b = [n for n in names if n.split('.')[0] not in ('upper_arm', 'forearm', 'hand')]
        zb = np.floor(co_[:, 2] / band).astype(int)
        for z in np.unique(zb[(co_[:, 2] < top) & (co_[:, 2] > low)]):
            ix = np.nonzero(zb == z)[0]
            o_ = ix[np.argsort(co_[ix, 0])]
            cut = np.nonzero(np.diff(co_[o_, 0]) > gap)[0] + 1
            runs_ = np.split(o_, cut)
            mids = [r for r in runs_ if co_[r, 0].min() <= 0 <= co_[r, 0].max() or abs(co_[r, 0].mean()) <= legx + 0.05]
            for r in runs_:
                if any(r is m_ for m_ in mids):
                    for vi in map(int, r):
                        nm = names[near[vi]]
                        if nm.split('.')[0] not in ('forearm', 'hand'):
                            continue
                        if any(
                            gi[g.group].split('.')[0] in ('forearm', 'hand') and g.weight > 1e-3
                            for g in o.data.vertices[vi].groups
                        ):
                            if nm.startswith(HAND):
                                fused += 1
                                continue
                            give(vi, body_b)
                            fixed += 1
                else:
                    sd = 'L' if co_[r, 0].mean() > 0 else 'R'
                    chain = [UPPER_ARM + sd, 'forearm.' + sd, HAND + sd]
                    if np.mean([names[near[vi]] in chain for vi in r]) < 0.5:
                        continue
                    ua_ = J.get(UPPER_ARM + sd)
                    hxa_ = abs(ua_[0][0]) * (float(flag('--trunk-arm', 0.7)) + 0.25) if ua_ else 0.0
                    for vi in map(int, r):
                        v = o.data.vertices[vi]
                        if abs(v.co.x) < hxa_ and v.co.z < ua_[0][2]:
                            continue
                        if any(gi[g.group] not in chain and g.weight > 1e-3 for g in v.groups):
                            give(vi, chain)
                            fixed += 1
    nov2 = sum(1 for v in o.data.vertices if not any(g.weight > 1e-3 for g in v.groups))
    if flag('--chain', '') and o is body:
        ch_ = [n for n in flag('--chain', '').split(',') if n in J]
        BL_ = 0.25
        nch_ = 0
        A_ = [Vector(J[n][0]) for n in ch_]
        D_ = [Vector(J[n][1]) - Vector(J[n][0]) for n in ch_]
        gch_ = {n: (o.vertex_groups.get(n) or o.vertex_groups.new(name=n)) for n in ch_}
        for v in o.data.vertices:
            wo_ = sum(g.weight for g in v.groups if o.vertex_groups[g.group].name not in gch_)
            if wo_ >= 0.5:
                continue
            best_ = None
            for k_ in range(len(ch_)):
                t_ = max(0.0, min(1.0, (v.co - A_[k_]).dot(D_[k_]) / max(D_[k_].dot(D_[k_]), 1e-9)))
                d_ = (A_[k_] + D_[k_] * t_ - v.co).length
                if best_ is None or d_ < best_[0]:
                    best_ = (d_, k_, t_)
            _, k_, t_ = best_
            w_ = {k_: 1.0}
            if t_ < BL_ and k_ > 0:
                w_[k_ - 1] = 0.5 * (1 - t_ / BL_)
                w_[k_] = 1 - w_[k_ - 1]
            elif t_ > 1 - BL_ and k_ < len(ch_) - 1:
                w_[k_ + 1] = 0.5 * (1 - (1 - t_) / BL_)
                w_[k_] = 1 - w_[k_ + 1]
            for n in ch_:
                gch_[n].remove([v.index])
            for kk_, ww_ in w_.items():
                if ww_ > 1e-4:
                    gch_[ch_[kk_]].add([v.index], ww_ * (1 - wo_), 'REPLACE')
            nch_ += 1
        report.append('%s: %d points weighted along the chain %s (L344)' % (o.name, nch_, ','.join(ch_)))
    if HZ and o is body and 'head' in J:
        c_ = Vector(HZ['c'])
        r_ = HZ['r']
        gh_ = o.vertex_groups.get('head') or o.vertex_groups.new(name='head')
        nhz_ = 0
        for v in o.data.vertices:
            q_ = (
                ((v.co.x - c_.x) / r_[0]) ** 2 + ((v.co.y - c_.y) / r_[1]) ** 2 + ((v.co.z - c_.z) / r_[2]) ** 2
            ) ** 0.5
            if q_ >= 1:
                continue
            t_ = min(1.0, (1 - q_) / float(HZ.get('blend', 0.35)))
            f_ = t_ * t_ * (3 - 2 * t_)
            old_ = {g.group: g.weight for g in v.groups}
            hi_ = gh_.index
            for gi_, w_ in old_.items():
                if gi_ != hi_:
                    o.vertex_groups[gi_].add([v.index], w_ * (1 - f_), 'REPLACE')
            gh_.add([v.index], min(1.0, old_.get(hi_, 0.0) * (1 - f_) + f_), 'REPLACE')
            nhz_ += 1
        report.append('%s: %d points inside the head zone ride the head (L447)' % (o.name, nhz_))
    if TZ and o is body:
        c_ = Vector(TZ['c'])
        r_ = TZ['r']
        pz_ = float(TZ.get('p', 2))
        bl_ = float(TZ.get('blend', 0.3))
        ntz_ = 0
        LG_ = r'|thigh|shin|leg[A-Za-z0-9]*_\d' if TZ.get('legs') else ''
        armz_ = {
            g.index
            for g in o.vertex_groups
            if re.match(r'^(upper_arm|forearm|hand|arm[A-Za-z]*_\d' + LG_ + ')', g.name)
        }
        trz_ = [n for n in ('chest', 'spine', 'pelvis') if n in J]
        kp_ = float(TZ.get('keep', 0))
        armn_ = [n for n in J if re.match(r'^(upper_arm|forearm|arm[A-Za-z]*_\d' + LG_ + ')', n)] or ['pelvis']

        def dsz_(c, n):
            a, b = Vector(J[n][0]), Vector(J[n][1])
            d = b - a
            t = max(0.0, min(1.0, (c - a).dot(d) / max(d.dot(d), 1e-9)))
            return (a + d * t - c).length

        for v in o.data.vertices:
            q_ = sum(abs((v.co[i] - c_[i]) / r_[i]) ** pz_ for i in range(3)) ** (1 / pz_)
            if q_ >= 1 or not trz_:
                continue
            da_ = min(dsz_(v.co, n) for n in armn_) if kp_ else 1.0
            if da_ < kp_:
                continue
            ws = {g.group: g.weight for g in v.groups}
            aw_ = sum(w for g_, w in ws.items() if g_ in armz_)
            if aw_ <= 1e-4:
                continue
            t_ = min(1.0, (1 - q_) / bl_) * (min(1.0, (da_ - kp_) / 0.012) if kp_ else 1.0)
            f_ = t_ * t_ * (3 - 2 * t_)
            tn_ = min(trz_, key=lambda n: dsz_(v.co, n))
            tg_ = (o.vertex_groups.get(tn_) or o.vertex_groups.new(name=tn_)).index
            ws = {g_: (w * (1 - f_) if g_ in armz_ else w) for g_, w in ws.items()}
            ws[tg_] = ws.get(tg_, 0.0) + aw_ * f_
            tot = sum(ws.values())
            for gi_, w in ws.items():
                o.vertex_groups[gi_].add([v.index], w / tot, 'REPLACE')
            ntz_ += 1
        report.append(
            '%s: %d points inside the trunk zone let go of the arms%s (L733)'
            % (o.name, ntz_, ' and legs (L860)' if LG_ else '')
        )
    report.append(
        '%s: %d vertices, %d missed by bone heat and given their nearest bone, %d points parted between arm and body, %d paw points fused to the body, %d with no bone'
        % (o.name, len(o.data.vertices), nov, fixed, fused, nov2)
    )
if flag('--head-rigid') and 'head' in J:
    hr2_ = [float(t) for t in str(flag('--head-rigid')).split(',')]
    hr_ = 1.0
    hx_, hy_ = hr2_[0], hr2_[-1]
    h0_ = Vector(J['head'][0])
    h1_ = Vector(J['head'][1])
    ax_ = h1_ - h0_
    L_ = ax_.length
    ax_ = ax_ / max(L_, 1e-6)
    hg_ = body.vertex_groups.get('head') or body.vertex_groups.new(name='head')
    nhr_ = 0
    for v in body.data.vertices:
        q_ = v.co - h0_
        t_ = q_.dot(ax_)
        if t_ < -0.02 or t_ > L_ + 0.3:
            continue
        r_ = q_ - ax_ * t_
        d_ = math.hypot(r_.x / hx_, r_.y / hy_)
        f_ = 1.0 if d_ <= hr_ else max(0.0, 1.0 - (d_ - hr_) * min(hx_, hy_) / 0.08)
        if t_ < 0:
            f_ *= max(0.0, 1.0 + t_ / 0.02)
        if f_ <= 0:
            continue
        for g in list(v.groups):
            if body.vertex_groups[g.group].name != 'head':
                body.vertex_groups[g.group].add([v.index], g.weight * (1.0 - f_), 'REPLACE')
        w0_ = next((g.weight for g in v.groups if g.group == hg_.index), 0.0)
        hg_.add([v.index], w0_ * (1.0 - f_) + f_, 'REPLACE')
        nhr_ += 1
    report.append('head: %d points ride the head bone whole within %.2f by %.2f m of it (L346)' % (nhr_, hx_, hy_))

if flag('--leg-chain'):
    from mathutils.geometry import intersect_point_line as _ipl2

    def _sd2(p_, h_, t_):
        q_, f_ = _ipl2(p_, Vector(h_), Vector(t_))
        f_ = min(1.0, max(0.0, f_))
        return (p_ - (Vector(h_) + (Vector(t_) - Vector(h_)) * f_)).length

    def _above2(p_, h_, t_):
        a_ = Vector(t_) - Vector(h_)
        L_ = a_.length
        if L_ < 1e-6:
            return 1.0
        u_ = (p_ - Vector(h_)).dot(a_) / L_
        return max(0.0, min(1.0, 1.0 + u_ / 0.03))

    lcv_ = str(flag('--leg-chain')).split(',')
    lr0_, lr1_ = (float(lcv_[0]), float(lcv_[1])) if len(lcv_) > 1 else (0.10, 0.16)
    nlc_ = 0
    nsw_ = 0
    nlb_ = 0
    gi2_ = {g.index: g.name for g in body.vertex_groups}
    for v in body.data.vertices:
        if abs(v.co.x) < 0.03:
            continue
        own_, oth_ = ('.L', '.R') if v.co.x > 0 else ('.R', '.L')
        for gx_, gw_ in [(g.group, g.weight) for g in v.groups]:
            n_ = gi2_[gx_]
            if gw_ > 1e-4 and re.match(r'^leg\d+_\d+' + re.escape(oth_) + '$', n_):
                m_ = n_[:-2] + own_
                gm_ = body.vertex_groups.get(m_) or body.vertex_groups.new(name=m_)
                gi2_[gm_.index] = m_
                w0_ = next((h.weight for h in v.groups if h.group == gm_.index), 0.0)
                body.vertex_groups[gx_].remove([v.index])
                gm_.add([v.index], w0_ + gw_, 'REPLACE')
                nsw_ += 1
    for rn_ in [n for n in J if re.match(r'^leg\d+_1(\.[LR])?$', n)]:
        pre_ = rn_.split('_1')[0]
        sd_ = rn_[len(pre_) + 2 :]
        ch_ = sorted(
            [n for n in J if re.fullmatch(re.escape(pre_) + r'_\d+' + re.escape(sd_), n)],
            key=lambda n: int(n[len(pre_) + 1 :].split('.')[0]),
        )
        if len(ch_) < 4:
            continue
        gs_ = [body.vertex_groups.get(n) or body.vertex_groups.new(name=n) for n in ch_]
        idx_ = {g.index for g in gs_}
        par_ = parents.get(rn_)
        pg_ = (body.vertex_groups.get(par_) or body.vertex_groups.new(name=par_)) if par_ else None
        for v in body.data.vertices:
            T_ = sum(g.weight for g in v.groups if g.group in idx_)
            if T_ <= 1e-3:
                continue
            if pg_ is not None:
                dm_ = min(_sd2(v.co, *J[n][:2]) for n in ch_)
                if dm_ > lr0_:
                    f_ = min(1.0, (dm_ - lr0_) / max(1e-6, lr1_ - lr0_))
                    f_ = f_ * f_ * (3 - 2 * f_)
                    w0_ = next((g.weight for g in v.groups if g.group == pg_.index), 0.0)
                    pg_.add([v.index], w0_ + T_ * f_, 'REPLACE')
                    for g in [(h.group, h.weight) for h in v.groups if h.group in idx_]:
                        body.vertex_groups[g[0]].add([v.index], g[1] * (1 - f_), 'REPLACE')
                    T_ *= 1 - f_
                    nlb_ += 1
                    if T_ <= 1e-3:
                        continue
            ww_ = [
                1.0 / (_sd2(v.co, *J[n][:2]) + 0.005) ** 4 * (1.0 if k_ == 0 else _above2(v.co, *J[n][:2]))
                for k_, n in enumerate(ch_)
            ]
            s_ = sum(ww_)
            if s_ <= 0:
                continue
            for g_, w_ in zip(gs_, ww_):
                g_.add([v.index], T_ * w_ / s_, 'REPLACE')
            nlc_ += 1
    report.append(
        'body: %d leg points shared along their chains by distance, %d moved to their own side (L690), %d body points off the legs (L692, %.2f to %.2f m)'
        % (nlc_, nsw_, nlb_, lr0_, lr1_)
    )
if flag('--leg-top'):
    lt_ = [float(q) for q in str(flag('--leg-top')).split(',')]
    dz_, fd_ = lt_[0], (lt_[1] if len(lt_) > 1 else 0.08)
    nlt_ = 0
    for o in [body] + ([tail] if tail else []):
        gi_ = {g.index: g.name for g in o.vertex_groups}
        for rn_ in [n for n in J if re.match(r'^leg\d+_1(\.[LR])?$', n)]:
            pre_ = rn_.split('_1')[0]
            sd_ = rn_[len(pre_) + 2 :]
            ch_ = {n for n in J if n.startswith(pre_ + '_') and n.endswith(sd_)}
            par_ = parents.get(rn_)
            if not par_:
                continue
            pg_ = o.vertex_groups.get(par_) or o.vertex_groups.new(name=par_)
            z0_ = J[rn_][0][2] + dz_
            for v in o.data.vertices:
                if v.co.z <= z0_:
                    continue
                f_ = min(1.0, (v.co.z - z0_) / fd_)
                f_ = f_ * f_ * (3 - 2 * f_)
                mv_ = 0.0
                for g in list(v.groups):
                    if gi_[g.group] in ch_ and g.weight > 1e-4:
                        mv_ += g.weight * f_
                        o.vertex_groups[g.group].add([v.index], g.weight * (1 - f_), 'REPLACE')
                if mv_ > 1e-4:
                    w0_ = next((g.weight for g in v.groups if g.group == pg_.index), 0.0)
                    pg_.add([v.index], w0_ + mv_, 'REPLACE')
                    nlt_ += 1
    report.append("body: %d points above the legs' roots gave their leg weight to the trunk (L690)" % nlt_)

if HH_:
    nh_ = 0
    pg_ = body.vertex_groups.get('pelvis')
    for s_ in HH_:
        arm.bones['hip.' + s_].use_deform = True
        tg_ = body.vertex_groups.get(THIGH + s_)
        hg_ = body.vertex_groups.get('hip.' + s_) or body.vertex_groups.new(name='hip.' + s_)
        if not (tg_ and pg_):
            continue
        for v in body.data.vertices:
            if v.co.y < J[THIGH + s_][0][1] - 0.03:
                continue
            w_ = {g.group: g.weight for g in v.groups}
            t_ = w_.get(tg_.index, 0.0)
            q_ = w_.get(pg_.index, 0.0)
            m_ = min(t_, q_)
            if m_ < 0.02:
                continue
            tg_.add([v.index], t_ - m_, 'REPLACE')
            pg_.add([v.index], q_ - m_, 'REPLACE')
            hg_.add([v.index], w_.get(hg_.index, 0.0) + 2 * m_, 'REPLACE')
            nh_ += 1
        H_ = J[THIGH + s_][0]
        bd_ = float(flag('--hip-band', 0.07))
        for v in body.data.vertices:
            c = v.co
            if (c.x - H_[0]) * (1 if H_[0] >= 0 else -1) < -0.5 * abs(H_[0]) or (Vector(H_) - c).length > 0.20:
                continue
            if c.y > H_[1] + 0.02 and abs(c.x) < abs(H_[0]) + float(flag('--cheek-side', 0.04)):
                continue
            if c.y < H_[1] - 0.03:
                continue
            b_ = 1.0 - abs(c.z - H_[2]) / bd_
            if b_ <= 0:
                continue
            b_ = b_ * b_ * (3 - 2 * b_)
            w_ = {g.group: g.weight for g in v.groups}
            t_ = w_.get(tg_.index, 0.0)
            q_ = w_.get(pg_.index, 0.0)
            if t_ + q_ < 0.02:
                continue
            tg_.add([v.index], t_ * (1 - b_), 'REPLACE')
            pg_.add([v.index], q_ * (1 - b_), 'REPLACE')
            hg_.add([v.index], w_.get(hg_.index, 0.0) + (t_ + q_) * b_, 'REPLACE')
            nh_ += 1
    report.append('body: %d points shared by pelvis and thigh moved to the hip helpers' % nh_)
if JH_:
    nj_ = 0
    for hn_, lo_, up_, bd_, rr_ in JH_:
        arm.bones[hn_].use_deform = True
        lg_ = body.vertex_groups.get(lo_)
        ug_ = body.vertex_groups.get(up_)
        hg_ = body.vertex_groups.get(hn_) or body.vertex_groups.new(name=hn_)
        if not (lg_ and ug_):
            continue
        K_ = Vector(J[lo_][0])
        ax_ = (Vector(J[lo_][1]) - K_).normalized()
        au_ = (K_ - Vector(J[up_][0])).normalized()
        for v in body.data.vertices:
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
            nj_ += 1
    report.append('body: %d points round the knees and elbows moved to their helpers' % nj_)
npw_ = 0
for s_ in 'LR':
    po_ = bpy.data.objects.get('paw_' + s_)
    fg_ = body.vertex_groups.get('foot.' + s_)
    if po_ is None or fg_ is None:
        continue
    bb_ = [po_.matrix_world @ Vector(c) for c in po_.bound_box]
    ztop_ = max(c.z for c in bb_)
    cx_ = sum(c.x for c in bb_) / 8
    cy_ = sum(c.y for c in bb_) / 8
    pbl_ = max(
        float(flag('--paw-blend', 0.04)), J['foot.' + s_][0][2] + 0.03 - ztop_
    )
    for v in body.data.vertices:
        c = v.co
        if c.z > ztop_ + pbl_ or abs(c.x - cx_) > 0.09 or abs(c.y - cy_) > 0.15:
            continue
        f_ = min(1.0, max(0.0, (ztop_ + pbl_ - c.z) / pbl_))
        f_ = f_ * f_ * (3 - 2 * f_)
        for g in v.groups:
            if g.group != fg_.index:
                g.weight *= 1 - f_
        w0_ = next((g.weight for g in v.groups if g.group == fg_.index), 0.0)
        fg_.add([v.index], w0_ * (1 - f_) + f_, 'REPLACE')
        npw_ += 1
if npw_:
    report.append('body: %d leg-end points ride their paws' % npw_)
