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
from mathutils.geometry import intersect_point_line as _ipl

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mend import mend_flaps as _mflap, close_ground as _cground, mend_degenerate as _mdeg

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
    return 'thigh.' + s if ('thigh.' + s) in J or ('leg1_1.' + s) not in J else 'leg1_1.' + s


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
HH_ = [] if flag('--hip-helper') == 'off' else [s_ for s_ in 'LR' if ('thigh.' + s_) in J and 'pelvis' in J]
for s_ in HH_:
    tb_ = arm.edit_bones['thigh.' + s_]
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
    c_.subtarget = 'thigh.' + s_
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
        for un_ in [n_ for n_ in J if re.match(r'^(upper_arm\.[LR]|arm[A-Za-z]*_1(\.[LR])?)$', n_)]:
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
        for un_ in [n_ for n_ in J if re.match(r'^(upper_arm\.[LR]|arm[A-Za-z]*_1(\.[LR])?)$', n_)]:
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
        for un_ in [n_ for n_ in J if re.match(r'^(upper_arm\.[LR]|arm[A-Za-z]*_1(\.[LR])?)$', n_)]:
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
        top = min([J[n][0][2] for n in J if n.startswith('upper_arm.')] or [0]) - 0.06
        low = (
            min([J[n][1][2] for n in J if n.startswith('hand.')] or [0]) - 0.04
        )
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
                            if nm.startswith('hand.'):
                                fused += 1
                                continue
                            give(vi, body_b)
                            fixed += 1
                else:
                    sd = 'L' if co_[r, 0].mean() > 0 else 'R'
                    chain = ['upper_arm.' + sd, 'forearm.' + sd, 'hand.' + sd]
                    if np.mean([names[near[vi]] in chain for vi in r]) < 0.5:
                        continue
                    ua_ = J.get('upper_arm.' + sd)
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
        tg_ = body.vertex_groups.get('thigh.' + s_)
        hg_ = body.vertex_groups.get('hip.' + s_) or body.vertex_groups.new(name='hip.' + s_)
        if not (tg_ and pg_):
            continue
        for v in body.data.vertices:
            if v.co.y < J['thigh.' + s_][0][1] - 0.03:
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
        H_ = J['thigh.' + s_][0]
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
for o in parts:
    bpy.ops.object.select_all(action='DESELECT')
    o.select_set(True)
    bpy.context.view_layer.objects.active = o
    for g in body.vertex_groups:
        if g.name not in o.vertex_groups:
            o.vertex_groups.new(name=g.name)

    def transfer(mapping):
        dt = o.modifiers.new('dt', 'DATA_TRANSFER')
        dt.object = body
        dt.use_vert_data = True
        dt.data_types_verts = {'VGROUP_WEIGHTS'}
        dt.vert_mapping = mapping
        dt.layers_vgroup_select_src = 'ALL'
        dt.layers_vgroup_select_dst = 'NAME'
        bpy.ops.object.modifier_apply(modifier='dt')
        return [{o.vertex_groups[g.group].name: g.weight for g in v.groups if g.weight > 1e-4} for v in o.data.vertices]

    if o.get('tight'):
        proj_ = transfer('POLYINTERP_VNORPROJ')
        for g in list(o.vertex_groups):
            o.vertex_groups.remove(g)
        for g in body.vertex_groups:
            o.vertex_groups.new(name=g.name)
    near_ = transfer('POLYINTERP_NEAREST')
    if o.get('tight'):
        Mw_ = o.matrix_world
        n_ = 0
        for v, wn, wp in zip(o.data.vertices, near_, proj_):
            xw = (Mw_ @ v.co).x
            other = '.R' if xw > 0.005 else '.L' if xw < -0.005 else None
            if not other or not wp:
                continue
            legs_ = lambda w: sum(
                x_ for k_, x_ in w.items() if k_.startswith(('thigh', 'shin', 'foot')) and k_.endswith(other)
            )
            if legs_(wn) > 0.05 and legs_(wp) < legs_(wn):
                for g in list(v.groups):
                    o.vertex_groups[g.group].remove([v.index])
                for k_, x_ in wp.items():
                    o.vertex_groups[k_].add([v.index], x_, 'REPLACE')
                n_ += 1
        if n_:
            report.append('%s: %d points off the other leg, weighted along their normal' % (o.name, n_))
    o.parent = ao
    am = o.modifiers.new('skel', 'ARMATURE')
    am.object = ao
    nov3 = sum(1 for v in o.data.vertices if not any(g.weight > 1e-3 for g in v.groups))
    report.append(
        '%s: %d vertices, weights from the body beneath, %d with no bone' % (o.name, len(o.data.vertices), nov3)
    )
for o in parts:
    if o.get('attach') != 'on':
        continue
    cw = o.matrix_world @ (sum((v.co for v in o.data.vertices), Vector()) / max(1, len(o.data.vertices)))

    def gap(t):
        ok_, loc_, _, _ = t.closest_point_on_mesh(t.matrix_world.inverted() @ cw)
        return (t.matrix_world @ loc_ - cw).length if ok_ else 1e9

    host = min((t for t in parts if t is not o and (t.get('tight') or not t.get('attach'))), key=gap, default=None)
    if host is not None and gap(host) < gap(body) - 0.002:
        bpy.ops.object.select_all(action='DESELECT')
        o.select_set(True)
        bpy.context.view_layer.objects.active = o
        for g in list(o.vertex_groups):
            o.vertex_groups.remove(g)
        for g in host.vertex_groups:
            o.vertex_groups.new(name=g.name)
        dt = o.modifiers.new('dt', 'DATA_TRANSFER')
        dt.object = host
        dt.use_vert_data = True
        dt.data_types_verts = {'VGROUP_WEIGHTS'}
        dt.vert_mapping = 'POLYINTERP_NEAREST'
        dt.layers_vgroup_select_src = 'ALL'
        dt.layers_vgroup_select_dst = 'NAME'
        bpy.ops.object.modifier_apply(modifier='dt')
        report.append('%s: weights from %s, the piece it sits on' % (o.name, host.name))
    elif abs(cw.x) < 0.12:
        arm_g = {
            g.index for g in o.vertex_groups if g.name.startswith(('upper_arm', 'forearm', 'hand', 'finger', 'thumb'))
        }
        for v in o.data.vertices:
            ws = [(g.group, g.weight) for g in v.groups if g.group not in arm_g]
            tot = sum(w for _, w in ws)
            if tot < 1e-6:
                continue
            for g in list(v.groups):
                if g.group in arm_g:
                    o.vertex_groups[g.group].remove([v.index])
            for gi_, w in ws:
                o.vertex_groups[gi_].add([v.index], w / tot, 'REPLACE')
        report.append('%s: on the trunk, no arm weights' % o.name)
for side in 'LR':
    o = sc.objects.get('hand_' + side)
    if not o:
        continue
    bpy.ops.object.select_all(action='DESELECT')
    o.select_set(True)
    ao.select_set(True)
    bpy.context.view_layer.objects.active = ao
    bpy.ops.object.parent_set(type='ARMATURE_AUTO')
    own = {n for n in J if n.endswith('.' + side) and (n.startswith(('hand', 'finger', 'thumb')))}
    for vg in list(o.vertex_groups):
        if vg.name not in own:
            o.vertex_groups.remove(vg)
    if 'hand.' + side not in o.vertex_groups:
        o.vertex_groups.new(name='hand.' + side)
    lone = [v.index for v in o.data.vertices if not any(g.weight > 1e-3 for g in v.groups)]
    o.vertex_groups['hand.' + side].add(lone, 1.0, 'REPLACE')
    report.append(
        '%s: %d vertices, %d on the hand alone (bone heat missed them), %d finger bones'
        % (o.name, len(o.data.vertices), len(lone), len(own) - 1)
    )
    fs_ = [
        (n_, np.array(J[n_][0], float), np.array(J[n_][1], float))
        for n_ in sorted(own)
        if not n_.startswith('hand') and n_ in J
    ]
    hj_ = J.get('hand.' + side)
    Mw_ = o.matrix_world
    if hj_ and fs_:
        h0_ = np.array(hj_[0], float)
        hd_ = np.array(hj_[1], float) - h0_
        hd_ /= max(np.linalg.norm(hd_), 1e-9)
        kn_ = min(
            float((a_ - h0_) @ hd_) for n_, a_, b_ in fs_ if n_.startswith('finger') and n_.split('.')[0].endswith('_1')
        )

        def seg_d(p_, a_, b_):
            d_ = b_ - a_
            t_ = float(np.clip((p_ - a_) @ d_ / max(d_ @ d_, 1e-12), 0, 1))
            return float(np.linalg.norm(p_ - a_ - t_ * d_))

        hg_ = o.vertex_groups['hand.' + side]
        nk_ = 0
        for v in o.data.vertices:
            p_ = np.array(Mw_ @ v.co)
            f_ = float(np.clip(((p_ - h0_) @ hd_ - kn_) / 0.015, 0, 1))
            wh_ = next((g.weight for g in v.groups if g.group == hg_.index), 0.0)
            if f_ <= 0 or wh_ < 1e-4:
                continue
            best_ = min(fs_, key=lambda x: seg_d(p_, x[1], x[2]))[0]
            if best_ not in o.vertex_groups:
                o.vertex_groups.new(name=best_)
            g2_ = o.vertex_groups[best_]
            w2_ = next((g.weight for g in v.groups if g.group == g2_.index), 0.0)
            hg_.add([v.index], wh_ * (1 - f_), 'REPLACE')
            g2_.add([v.index], w2_ + wh_ * f_, 'REPLACE')
            nk_ += 1
        report.append('%s: %d points past the knuckles moved off the hand bone' % (o.name, nk_))
    sa_ = o.data.attributes.get('seam_t')
    bo_ = sc.objects.get('body')
    if sa_ is not None and bo_ is not None:
        from mathutils import kdtree as _kdw

        st_ = np.zeros(len(o.data.vertices))
        sa_.data.foreach_get('value', st_)
        Mb_ = bo_.matrix_world
        kb_ = _kdw.KDTree(len(bo_.data.vertices))
        for v in bo_.data.vertices:
            kb_.insert(Mb_ @ v.co, v.index)
        kb_.balance()
        Mw_ = o.matrix_world
        nsw_ = 0
        for v in o.data.vertices:
            u_ = float(st_[v.index])
            if u_ >= 1:
                continue
            u_ = u_ * u_ * (3 - 2 * u_)
            bv_ = bo_.data.vertices[kb_.find(Mw_ @ v.co)[1]]
            wb_ = {bo_.vertex_groups[g.group].name: g.weight for g in bv_.groups if g.weight > 1e-4}
            wo_ = {o.vertex_groups[g.group].name: g.weight for g in v.groups if g.weight > 1e-4}
            sb_ = sum(wb_.values()) or 1.0
            so_ = sum(wo_.values()) or 1.0
            mix_ = {n_: (1 - u_) * wb_.get(n_, 0) / sb_ + u_ * wo_.get(n_, 0) / so_ for n_ in set(wb_) | set(wo_)}
            for g in list(v.groups):
                o.vertex_groups[g.group].remove([v.index])
            for n_, w_ in mix_.items():
                if w_ < 1e-4:
                    continue
                if n_ not in o.vertex_groups:
                    o.vertex_groups.new(name=n_)
                o.vertex_groups[n_].add([v.index], w_, 'REPLACE')
            nsw_ += 1
        report.append("%s: %d points by the wrist edge take the arm's weights" % (o.name, nsw_))
for o in [o for o in sc.objects if o.type == 'MESH' and o.get('own_weights')]:
    mw = o.matrix_world.copy()
    o.parent = ao
    o.matrix_world = mw
    am = o.modifiers.new('skel', 'ARMATURE')
    am.object = ao
    report.append(
        '%s: %d vertices on their own weights (%s)'
        % (o.name, len(o.data.vertices), ', '.join(g.name for g in o.vertex_groups))
    )
open(os.path.join(out, 'weights.txt'), 'w').write('\n'.join(report) + '\n')
print('\n'.join(report))
bpy.context.view_layer.update()
EF_ = float(flag('--ear-follow', 0.02))
ears_ = []
if EF_ > 0 and body is not None:
    from mathutils.bvhtree import BVHTree as _BVf
    from mathutils.kdtree import KDTree as _KDf

    bvf_ = _BVf.FromPolygons(
        [tuple(v.co) for v in body.data.vertices], [list(p_.vertices) for p_ in body.data.polygons], all_triangles=False
    )
    kdf_ = _KDf(len(body.data.vertices))
    for v in body.data.vertices:
        kdf_.insert(v.co, v.index)
    kdf_.balance()
    gn_ = {g.index: g.name for g in body.vertex_groups}
    for o in [
        o
        for o in sc.objects
        if o.type == 'MESH'
        and 'bone' in o.keys()
        and (
            (o.name.startswith('ear_') and o.get('attach') == 'grown')
            or (o.name.startswith('prop_') and o.get('follow'))
        )
    ]:
        bn = o.get('bone', 'head')
        hg_ = o.vertex_groups.get(bn) or o.vertex_groups.new(name=bn)
        nf_ = 0
        EFo_ = float(o.get('follow') or EF_)
        for v in o.data.vertices:
            co_ = o.matrix_world @ v.co
            loc, nrm, fi_, d_ = bvf_.find_nearest(co_)
            f_ = 0.0 if loc is None else max(0.0, min(1.0, (EFo_ - d_) / max(EFo_ - 0.004, 1e-6)))
            f_ = f_ * f_ * (3 - 2 * f_)
            hg_.add([v.index], 1.0 - f_, 'REPLACE')
            if f_ <= 1e-3:
                continue
            nf_ += 1
            _c, bi_, _d = kdf_.find(co_)
            for g in body.data.vertices[bi_].groups:
                if g.weight <= 1e-4:
                    continue
                gg_ = o.vertex_groups.get(gn_[g.group]) or o.vertex_groups.new(name=gn_[g.group])
                if gg_ is hg_:
                    hg_.add([v.index], (1.0 - f_) + f_ * g.weight, 'REPLACE')
                else:
                    gg_.add([v.index], f_ * g.weight, 'REPLACE')
        mw = o.matrix_world.copy()
        o.parent = ao
        o.parent_type = 'OBJECT'
        o.matrix_world = mw
        md_ = o.modifiers.new('Armature', 'ARMATURE')
        md_.object = ao
        del o['bone']
        ears_.append(o.name)
        report.append('%s: follows the skin at %d points, the rest on %s' % (o.name, nf_, bn))
if body is not None:
    SKIPE_ = ('eyeball', 'lid', 'eyelid', 'brow')
    pts_ = []
    for o in sc.objects:
        if (
            o.type != 'MESH'
            or (o.name.startswith('prop_') and 'bone' not in o.keys())
            or str(o.get('bone', '')).startswith(SKIPE_)
        ):
            continue
        if 'bone' in o.keys():
            w1_ = {o['bone']: 1.0}
            pts_ += [
                (o.matrix_world @ v.co, w1_) for v in list(o.data.vertices)[::4]
            ]
        elif o.vertex_groups:
            gn_ = {g.index: g.name for g in o.vertex_groups}
            pts_ += [
                (
                    o.matrix_world @ v.co,
                    {
                        gn_[g.group]: g.weight
                        for g in v.groups
                        if g.weight > 1e-4 and not gn_[g.group].startswith(SKIPE_)
                    },
                )
                for v in o.data.vertices
            ]
    bpy.context.view_layer.objects.active = ao
    bpy.ops.object.mode_set(mode='EDIT')
    ebs_ = ao.data.edit_bones
    split_ = []
    for eb in [b for b in ebs_ if b.name.startswith('eyeball')]:
        ce_ = ao.matrix_world @ eb.head
        ds_ = [(p_ - ce_).length for p_, _ in pts_]
        if not ds_:
            continue
        re_ = min(ds_) + eb.length
        tot_ = {}
        for d_, (_p, w_) in zip(ds_, pts_):
            if d_ <= re_:
                for n_, x_ in w_.items():
                    tot_[n_] = tot_.get(n_, 0.0) + x_
        T_ = sum(tot_.values())
        if T_ <= 0:
            continue
        par_ = eb.parent.name if eb.parent else None
        sh_ = tot_.get(par_, 0.0) / T_
        if sh_ >= 0.6:
            report.append('%s: socket skin %.0f%% on %s, rides it' % (eb.name, 100 * sh_, par_))
            print(report[-1])
            continue
        top_ = max(tot_, key=tot_.get)
        if tot_[top_] / T_ >= 0.6 and top_ in ebs_:
            eb.use_connect = False
            eb.parent = ebs_[top_]
            report.append(
                '%s: socket skin %.0f%% on %s (only %.0f%% on %s): now hangs from %s'
                % (eb.name, 100 * tot_[top_] / T_, top_, 100 * sh_, par_, top_)
            )
            print(report[-1])
        elif flag('--socket-weld', 0) and top_ in ebs_ and body.vertex_groups.get(top_):
            bw_ = body.matrix_world
            inv_ = bw_.inverted()
            c0_ = inv_ @ ce_
            tg_ = body.vertex_groups[top_]
            nw_ = 0
            for v in body.data.vertices:
                d_ = (v.co - c0_).length
                if d_ > 1.5 * re_:
                    continue
                f_ = 1.0 if d_ <= re_ else 1.0 - (d_ - re_) / (0.5 * re_)
                for g in list(v.groups):
                    if g.group != tg_.index:
                        body.vertex_groups[g.group].add([v.index], g.weight * (1.0 - f_), 'REPLACE')
                w0_ = next((g.weight for g in v.groups if g.group == tg_.index), 0.0)
                tg_.add([v.index], w0_ * (1.0 - f_) + f_, 'REPLACE')
                nw_ += 1
            eb.use_connect = False
            eb.parent = ebs_[top_]
            report.append(
                '%s: socket skin split (%s %.0f%%), %d points welded to %s with the eye (L515)'
                % (eb.name, top_, 100 * tot_[top_] / T_, nw_, top_)
            )
            print(report[-1])
        else:
            split_.append(
                '%s (%s)'
                % (
                    eb.name,
                    ', '.join(
                        '%s %.0f%%' % (k, 100 * v / T_) for k, v in sorted(tot_.items(), key=lambda kv: -kv[1])[:3]
                    ),
                )
            )
    bpy.ops.object.mode_set(mode='OBJECT')
    if split_ and not flag('--eye-split-ok', 0):
        raise SystemExit(
            'skel: S1132: the skin round these eyes is split between bones, so the eye cannot ride it: %s. Weight the socket to one bone (a shell holds still: weight it to the body, not the arms) (L545)'
            % '; '.join(split_)
        )
for o in [
    o
    for o in sc.objects
    if o.type == 'MESH' and (o.name.startswith('prop_') or 'bone' in o.keys()) and o.name not in ears_
]:
    bn = o.get('bone', 'pelvis')
    if bn not in J:
        bn = 'pelvis' if 'pelvis' in J else next(iter(J))
    mw = o.matrix_world.copy()
    o.parent = ao
    o.parent_type = 'BONE'
    o.parent_bone = bn
    o.matrix_world = mw
    report.append('%s: on %s' % (o.name, bn))
if '--hidden-thigh' in argv:
    pg_ = body.vertex_groups.get('pelvis') or body.vertex_groups.new(name='pelvis')
    nh_ = 0
    for s_ in 'LR':
        if ('shin.' + s_) not in J:
            continue
        kz_ = J['shin.' + s_][0][2]
        sg_ = 1.0 if J['shin.' + s_][0][0] >= 0 else -1.0
        gs_ = [g for g in body.vertex_groups if g.name in ('thigh.' + s_, 'hip.' + s_)]
        for v in body.data.vertices:
            if v.co.x * sg_ < -0.01:
                continue
            f_ = min(1.0, max(0.0, (v.co.z - kz_ + 0.02) / 0.06))
            if f_ <= 0:
                continue
            mv_ = 0.0
            for g in gs_:
                w_ = next((x.weight for x in v.groups if x.group == g.index), 0.0)
                if w_ > 0:
                    g.add([v.index], w_ * (1 - f_), 'REPLACE')
                    mv_ += w_ * f_
            if mv_ > 0:
                w0_ = next((x.weight for x in v.groups if x.group == pg_.index), 0.0)
                pg_.add([v.index], w0_ + mv_, 'REPLACE')
                nh_ += 1
    report.append('body: %d points above the knees moved to the pelvis (the thighs are inside the body)' % nh_)
if any(o.get('bone') == 'jaw' for o in sc.objects if o.type == 'MESH') and body.vertex_groups.get('jaw'):
    gj_ = body.vertex_groups['jaw']
    gh_ = body.vertex_groups.get('head') or body.vertex_groups.new(name='head')
    nj_ = 0
    for v in body.data.vertices:
        w_ = next((x.weight for x in v.groups if x.group == gj_.index), 0.0)
        if w_ <= 0:
            continue
        w0_ = next((x.weight for x in v.groups if x.group == gh_.index), 0.0)
        gh_.add([v.index], w0_ + w_, 'REPLACE')
        gj_.remove([v.index])
        nj_ += 1
    report.append('body: %d points moved from the jaw to the head (the lower jaw is a part of its own)' % nj_)
    print(report[-1])


def _segd(p_, h_, t_):
    q_, f_ = _ipl(p_, Vector(h_), Vector(t_))
    f_ = min(1.0, max(0.0, f_))
    return (p_ - (Vector(h_) + (Vector(t_) - Vector(h_)) * f_)).length


_lw = 0
if body is not None:
    _gi = {g.index: g.name for g in body.vertex_groups}
    for _n in list(J):
        _m = re.fullmatch(r'(leg\d*)_(\d+)\.([LR])', _n) or re.fullmatch(r'(shin|foot|toe)\.([LR])', _n)
        if not _m:
            continue
        if _m.re.pattern.startswith('(leg'):
            if int(_m.group(2)) < 2:
                continue
            _up = [x for x in ('%s_1.%s' % (_m.group(1), _m.group(3)), 'pelvis') if x in J]
        else:
            _up = [x for x in ('thigh.' + _m.group(2), 'pelvis') if x in J]
        if not _up or not body.vertex_groups.get(_n):
            continue
        _gl = body.vertex_groups[_n]
        _lo = [
            x for x in J if x == _n or (x.startswith(_n.split('_')[0] + '_') and x.endswith(_n[-2:]) and x not in _up)
        ]
        for v in body.data.vertices:
            w_ = next((x.weight for x in v.groups if x.group == _gl.index), 0.0)
            if w_ <= 1e-4:
                continue
            dl_ = min(_segd(v.co, *J[x][:2]) for x in _lo)
            du_ = {x: _segd(v.co, *J[x][:2]) for x in _up}
            ub_ = min(du_, key=du_.get)
            k_ = dl_ / max(du_[ub_], 1e-6)
            if k_ <= 1.2:
                continue
            if ub_.startswith('thigh.') and 'pelvis' in _up and flag('--seat-thigh', '0.15') != 'off':
                _h = J[ub_][0]
                _seat = v.co.y - _h[1] > float(flag('--seat-back', 0.04)) and v.co.z > _h[2] - float(
                    flag('--seat-below', 0.04)
                )
                if _seat or v.co.z > _h[2] + float(flag('--thigh-top', 0.10)):
                    ub_ = 'pelvis'
            f_ = min(1.0, (k_ - 1.2) / 0.8)
            f_ = f_ * f_ * (3 - 2 * f_)
            mv_ = w_ * f_
            _gl.add([v.index], w_ - mv_, 'REPLACE')
            gu_ = body.vertex_groups.get(ub_) or body.vertex_groups.new(name=ub_)
            gu_.add([v.index], next((x.weight for x in v.groups if x.group == gu_.index), 0.0) + mv_, 'REPLACE')
            _lw += 1
    report.append('body: %d points handed from a shin or foot to the thigh or pelvis they lie nearer (L623)' % _lw)
    print(report[-1])
if body is not None and flag('--coat-hem', None) is not None and 'pelvis' in J:
    hem_ = float(flag('--coat-hem', 0))
    keepc_ = float(flag('--coat-thigh', 0.35))
    fd_ = float(flag('--coat-fade', 0.06))
    apw_ = float(flag('--apron', 0) or 0)
    aph_ = float(flag('--apron-hem', hem_) or hem_)
    na_ = 0
    pgc_ = body.vertex_groups.get('pelvis') or body.vertex_groups.new(name='pelvis')
    nc_ = 0
    lg_ = set()
    for sd_ in ('L', 'R'):
        tn_ = THN(sd_)
        if tn_ not in J:
            continue
        k_ = tn_
        while True:
            lg_.add(k_)
            ch_ = [n for n, p_ in parents.items() if p_ == k_]
            if not ch_:
                break
            k_ = ch_[0]
    lg_ |= {
        'hip.' + s_ for s_ in 'LR'
    }
    lgi_ = {body.vertex_groups[n].index for n in lg_ if n in body.vertex_groups}
    Hz_ = max(J[THN(s_)][0][2] for s_ in 'LR' if THN(s_) in J)
    Hy_ = sum(J[THN(s_)][0][1] for s_ in 'LR' if THN(s_) in J) / 2
    for v in body.data.vertices:
        c = v.co
        if c.z < min(hem_, aph_ if apw_ > 0 else hem_) - 0.01 or c.z > Hz_ + 0.03:
            continue
        ws = {body.vertex_groups[g.group].name: g.weight for g in v.groups}
        lw_ = sum(w for n, w in ws.items() if body.vertex_groups[n].index in lgi_)
        if lw_ <= 1e-3:
            continue
        b_ = min(1.0, max(0.0, (c.y - Hy_) / fd_))
        b_ = b_ * b_ * (3 - 2 * b_)
        u_ = min(1.0, max(0.0, (c.z - hem_ + 0.01) / 0.04))
        u_ = u_ * u_ * (3 - 2 * u_)
        if apw_ > 0 and c.y < Hy_ and c.z >= aph_ - 0.01:
            a_ = min(1.0, max(0.0, (apw_ - abs(c.x)) / 0.04))
            a_ = a_ * a_ * (3 - 2 * a_)
            ua_ = min(1.0, max(0.0, (c.z - aph_ + 0.01) / 0.04))
            ua_ = ua_ * ua_ * (3 - 2 * ua_)
            if a_ * ua_ > b_ * u_:
                b_, u_ = a_, ua_
                na_ += 1
        t_ = min(1.0, max(0.0, (Hz_ + 0.03 - c.z) / 0.03))
        t_ = t_ * t_ * (3 - 2 * t_)
        f_ = b_ * u_ * t_ * (1 - keepc_)
        if f_ <= 1e-3:
            continue
        ws = {n: (w * (1 - f_) if body.vertex_groups[n].index in lgi_ else w) for n, w in ws.items()}
        ws['pelvis'] = ws.get('pelvis', 0.0) + lw_ * f_
        tot = sum(ws.values())
        for n, w in ws.items():
            body.vertex_groups[n].add([v.index], w / tot, 'REPLACE')
        nc_ += 1
    report.append(
        'body: %d coat points behind the thighs ride the pelvis (hem %.2f m, thigh keeps %d%%)'
        % (nc_, hem_, round(100 * keepc_))
    )
    print(report[-1])
    if apw_ > 0:
        report.append(
            'body: %d apron points in front ride the pelvis (%.2f m either side, hem %.2f m) (L1062)'
            % (na_, apw_, aph_)
        )
        print(report[-1])
if 'pelvis' in J and all(THN(s_) in J for s_ in 'LR'):
    import numpy as np

    def bpts_():
        dg_ = bpy.context.evaluated_depsgraph_get()
        e_ = body.evaluated_get(dg_)
        m_ = e_.to_mesh()
        q_ = np.zeros(len(m_.vertices) * 3)
        m_.vertices.foreach_get('co', q_)
        e_.to_mesh_clear()
        return q_.reshape(-1, 3)

    bpy.context.view_layer.update()
    B0_ = bpts_()
    worst_ = 0.0
    hi_ = 0.0
    for s_ in 'LR':
        H_ = J[THN(s_)][0]
        sg_ = 1.0 if H_[0] >= 0 else -1.0
        m_ = (
            (B0_[:, 0] * sg_ > 0.02)
            & (np.abs(B0_[:, 0]) < abs(H_[0]) + 0.07)
            & (B0_[:, 2] > H_[2] + 0.02)
            & (B0_[:, 2] < H_[2] + 0.17)
            & (B0_[:, 1] > H_[1] + 0.01)
        )
        pb_ = ao.pose.bones[THN(s_)]
        rm_ = pb_.rotation_mode
        pb_.rotation_mode = 'XYZ'
        for a_ in (25, -25):
            pb_.rotation_euler = (math.radians(a_), 0, 0)
            bpy.context.view_layer.update()
            worst_ = max(worst_, float((bpts_()[m_, 1] - B0_[m_, 1]).max()) if m_.any() else 0.0)
        tl_ = float(np.linalg.norm(np.array(J[THN(s_)][1]) - np.array(J[THN(s_)][0])))
        dn_ = min(0.16, 0.4 * tl_)
        mh_ = (
            (B0_[:, 0] * sg_ > 0.0)
            & (np.abs(B0_[:, 0]) < abs(H_[0]) + 0.10)
            & (B0_[:, 2] > H_[2] - dn_)
            & (B0_[:, 2] < H_[2] + 0.17)
            & (B0_[:, 1] > H_[1] + 0.02)
        )
        pb_.rotation_euler = (math.radians(-float(flag('--knee-up', 70))), 0, 0)
        bpy.context.view_layer.update()
        d_ = bpts_() - B0_
        hi_ = max(hi_, float((np.maximum(d_[mh_, 1], 0) + np.maximum(-d_[mh_, 2], 0)).max()) if mh_.any() else 0.0)
        if os.environ.get('SKEL_DEBUG'):
            sc_ = (np.maximum(d_[:, 1], 0) + np.maximum(-d_[:, 2], 0)) * mh_
            ix_ = int(sc_.argmax())
            vv_ = body.data.vertices[ix_]
            print(
                'DEBUG',
                s_,
                ix_,
                B0_[ix_],
                d_[ix_],
                'H',
                H_,
                {body.vertex_groups[g.group].name: round(g.weight, 2) for g in vv_.groups},
            )
        pb_.rotation_euler = (0, 0, 0)
        pb_.rotation_mode = rm_
        bpy.context.view_layer.update()
    report.append(
        'seat: moves back at most %.1f mm with a thigh turned 25 degrees, %.1f mm with a knee up %s'
        % (1000 * worst_, 1000 * hi_, flag('--knee-up', 70))
    )
    print(report[-1])
    if worst_ > float(flag('--seat-max', 0.015)):
        raise SystemExit('skel: the seat juts %.1f mm as a leg steps (most 15)' % (1000 * worst_))
    if hi_ > float(flag('--seat-high-max', 0.03)):
        raise SystemExit('skel: the seat juts %.1f mm with a knee up (most 30): the butt stays together' % (1000 * hi_))
if flag('--tris-after'):
    _n0 = len(body.data.polygons)
    bpy.ops.object.select_all(action='DESELECT')
    body.select_set(True)
    bpy.context.view_layer.objects.active = body
    da_ = body.modifiers.new('dec2', 'DECIMATE')
    da_.ratio = min(1.0, int(flag('--tris-after')) / max(1, _n0))
    if KFP_ is not None:
        _cs2 = np.zeros(len(body.data.vertices) * 3)
        body.data.vertices.foreach_get('co', _cs2)
        if '--tris-after-jaw' in argv and JAW_SPEC:
            _b = JAW_SPEC['box']
            KFP_ = KFP_[
                (KFP_[:, 0] > _b[0] - 0.03)
                & (KFP_[:, 0] < _b[1] + 0.03)
                & (KFP_[:, 1] > _b[2] - 0.03)
                & (KFP_[:, 1] < _b[3] + 0.03)
                & (KFP_[:, 2] > _b[4] - 0.03)
                & (KFP_[:, 2] < _b[5] + 0.03)
            ]
        _d2, _ix2 = _KDs(_cs2.reshape(-1, 3)).query(KFP_)
        kf2_ = body.vertex_groups.new(name='keep_fine2')
        kf2_.add([int(i) for i in _ix2[_d2 < 1e-5]], 1.0, 'REPLACE')
        da_.vertex_group = 'keep_fine2'
        da_.invert_vertex_group = True
        da_.vertex_group_factor = float(flag('--tris-after-keep', 1000.0))
        print(
            'body: %d of %d spared points found again for the decimation after weighting (L776)'
            % (int(np.sum(_d2 < 1e-5)), len(KFP_))
        )
    bpy.ops.object.modifier_move_to_index(modifier='dec2', index=0)
    bpy.ops.object.modifier_apply(modifier='dec2')
    if body.vertex_groups.get('keep_fine2'):
        body.vertex_groups.remove(body.vertex_groups['keep_fine2'])
    bpy.ops.object.mode_set(mode='OBJECT')
    bpy.ops.object.vertex_group_clean(group_select_mode='BONE_DEFORM', limit=0.01, keep_single=True)
    bpy.ops.object.vertex_group_limit_total(group_select_mode='BONE_DEFORM', limit=4)
    bpy.ops.object.vertex_group_normalize_all(group_select_mode='BONE_DEFORM', lock_active=False)
    _nb = 0
    for v in body.data.vertices:
        if not any(g.weight > 0.0 for g in v.groups):
            _nb += 1
    report.append(
        'body: weighed at %d faces, then decimated to %d (L776), %d points with no bone'
        % (_n0, len(body.data.polygons), _nb)
    )
    print(report[-1])
    if _nb:
        raise SystemExit('skel: %d points lost their bones in the decimation after weighting' % _nb)
open(os.path.join(out, 'weights.txt'), 'w').write('\n'.join(report) + '\n')
if flag('--pose'):
    from mathutils import Matrix

    Pz = json.load(open(flag('--pose')))
    bpy.context.view_layer.objects.active = ao
    bpy.ops.object.mode_set(mode='POSE')
    order = [b.name for b in arm.bones]
    for nm in order:
        if nm not in Pz:
            continue
        bpy.context.view_layer.update()
        pb = ao.pose.bones[nm]
        hd = pb.head.copy()
        cur = (pb.tail - pb.head).normalized()
        rd = cur.rotation_difference(Vector(Pz[nm]).normalized())
        pb.matrix = Matrix.Translation(hd) @ rd.to_matrix().to_4x4() @ Matrix.Translation(-hd) @ pb.matrix
    bpy.context.view_layer.update()
    for pb in ao.pose.bones:
        pb.keyframe_insert('rotation_quaternion', frame=1)
    bpy.ops.object.mode_set(mode='OBJECT')
if flag('--coin'):
    bn = flag('--coin')
    bpy.context.view_layer.update()
    pb = ao.pose.bones[bn]
    cr = float(flag('--coin-size', 0.03))
    bpy.ops.mesh.primitive_cylinder_add(
        radius=cr,
        depth=0.005,
        vertices=48,
        location=ao.matrix_world @ (pb.tail - (pb.tail - pb.head).normalized() * 0.008),
    )
    co = bpy.context.object
    co.name = 'coin'
    co.rotation_euler = (math.radians(90), 0, math.radians(-15))
    gm = bpy.data.materials.new('gold')
    gm.use_nodes = True
    gb = gm.node_tree.nodes['Principled BSDF']
    gb.inputs['Base Color'].default_value = (0.9, 0.62, 0.22, 1)
    gb.inputs['Metallic'].default_value = 1.0
    gb.inputs['Roughness'].default_value = 0.28
    co.data.materials.append(gm)
    bpy.context.view_layer.update()
    mw = co.matrix_world.copy()
    co.parent = ao
    co.parent_type = 'BONE'
    co.parent_bone = bn
    co.matrix_world = mw
cam = sc.camera
H = max((body.matrix_world @ Vector(c)).z for c in body.bound_box)
sc.cycles.samples = int(flag('--samples', 24))
ao.hide_render = True
for a in [int(v) for v in flag('--views', '0,45,90').split(',') if v.strip()]:
    t = math.radians(a)
    d = Vector((math.sin(t), -math.cos(t), 0.12))
    aim = Vector((0, 0, H * 0.52))
    cam.location = aim + d.normalized() * (H * float(flag('--dist', 1.5)))
    cam.rotation_euler = (aim - cam.location).to_track_quat('-Z', 'Y').to_euler()
    sc.render.filepath = os.path.join(os.path.abspath(out), 'pose-%03d.png' % a)
    bpy.ops.render.render(write_still=True)
if '--under' in argv:
    for nm, loc, tgt in (
        ('under-L', (0.95, -0.95, 0.12), (0.16, 0, 0.64)),
        ('under-R', (-0.95, -0.95, 0.12), (-0.16, 0, 0.64)),
        ('under-legs', (0.0, -1.2, 0.02), (0, 0, 0.42)),
    ):
        cam.location = Vector(loc) * H
        cam.rotation_euler = (Vector(tgt) * H - cam.location).to_track_quat('-Z', 'Y').to_euler()
        sc.render.filepath = os.path.join(os.path.abspath(out), nm + '.png')
        bpy.ops.render.render(write_still=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(os.path.abspath(out), 'rigged.blend'))
if JAW_SPEC:
    import subprocess

    _jf = os.path.join(os.path.abspath(out), 'jaw-spec.json')
    json.dump({'jaw': JAW_SPEC}, open(_jf, 'w'))
    _rb = os.path.join(os.path.abspath(out), 'rigged.blend')
    subprocess.run(
        [sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'jaw.py'), '--', _rb, _jf], check=True
    )
if '--no-face' not in argv:
    import subprocess

    _rb = os.path.join(os.path.abspath(out), 'rigged.blend')
    _fa = [flag('--face')] if flag('--face') else []
    subprocess.run(
        [sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'face.py'), '--', _rb] + _fa,
        check=True,
    )
