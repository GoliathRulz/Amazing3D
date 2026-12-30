from mathutils import Vector
from scipy.spatial import cKDTree as _KDs
from mathutils.geometry import intersect_point_line as _ipl
import bpy
import json
import math
import numpy as np
import os
import re
import sys
from skelbones import (
    HAND,
    J,
    JAW_SPEC,
    KFP_,
    RIGGED_FILE,
    SHIN,
    THIGH,
    THN,
    ao,
    argv,
    arm,
    body,
    flag,
    out,
    parents,
    parts,
    report,
    sc,
)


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
    if HAND + side not in o.vertex_groups:
        o.vertex_groups.new(name=HAND + side)
    lone = [v.index for v in o.data.vertices if not any(g.weight > 1e-3 for g in v.groups)]
    o.vertex_groups[HAND + side].add(lone, 1.0, 'REPLACE')
    report.append(
        '%s: %d vertices, %d on the hand alone (bone heat missed them), %d finger bones'
        % (o.name, len(o.data.vertices), len(lone), len(own) - 1)
    )
    fs_ = [
        (n_, np.array(J[n_][0], float), np.array(J[n_][1], float))
        for n_ in sorted(own)
        if not n_.startswith('hand') and n_ in J
    ]
    hj_ = J.get(HAND + side)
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

        hg_ = o.vertex_groups[HAND + side]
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
        if (SHIN + s_) not in J:
            continue
        kz_ = J[SHIN + s_][0][2]
        sg_ = 1.0 if J[SHIN + s_][0][0] >= 0 else -1.0
        gs_ = [g for g in body.vertex_groups if g.name in (THIGH + s_, 'hip.' + s_)]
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
            _up = [x for x in (THIGH + _m.group(2), 'pelvis') if x in J]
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
            if ub_.startswith(THIGH) and 'pelvis' in _up and flag('--seat-thigh', '0.15') != 'off':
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
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(os.path.abspath(out), RIGGED_FILE))
if JAW_SPEC:
    import subprocess

    _jf = os.path.join(os.path.abspath(out), 'jaw-spec.json')
    json.dump({'jaw': JAW_SPEC}, open(_jf, 'w'))
    _rb = os.path.join(os.path.abspath(out), RIGGED_FILE)
    subprocess.run(
        [sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'jaw.py'), '--', _rb, _jf], check=True
    )
if '--no-face' not in argv:
    import subprocess

    _rb = os.path.join(os.path.abspath(out), RIGGED_FILE)
    _fa = [flag('--face')] if flag('--face') else []
    subprocess.run(
        [sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'face.py'), '--', _rb] + _fa,
        check=True,
    )
