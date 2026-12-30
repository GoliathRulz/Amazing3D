from mathutils import Vector
from mathutils import Euler as _Eu
from mathutils import Matrix as _Mx
import bmesh
import bpy
import colorsys
import json
import math
import numpy as np
import os
import sys
from creaturecut import (
    J,
    PF_,
    PM_,
    S,
    SHADER,
    VIEW_MAP,
    body,
    curve,
    jout,
    limbs,
    mat,
    out,
    paint_part,
    parent,
    sc,
    skip,
    spec_f,
)
from creaturelimbs import Rm, mats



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
        if _P is None and os.path.exists(os.path.join(d_, VIEW_MAP)):
            _P = json.load(open(os.path.join(d_, VIEW_MAP)))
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
        mt.node_tree.nodes[SHADER].inputs['Metallic'].default_value = Sc.get(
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


def show_from_views(me_, nv_, tot_, vns_):
    for vn_ in vns_:
        if vn_ not in me_.attributes:
            continue
        vv_ = np.zeros(nv_)
        me_.attributes[vn_].data.foreach_get('value', vv_)
        vv_ = np.maximum(vv_, tot_)
        me_.attributes[vn_].data.foreach_set('value', vv_)


def flank_views():
    view_ = S.get('flank_view', 'auto')
    nb_ = np.array([0.0, 1.0, 0.0] if view_ == 'back' else [0.0, -1.0, 0.0])
    vns_ = ['vis_0', 'vis_180'] if view_ == 'auto' else ['vis_180' if view_ == 'back' else 'vis_0']
    return nb_, view_, vns_


def paint_flanks(co_, ins_, me_, nb_, nv_, pa_, pn_, tot_, view_, vns_):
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
    show_from_views(me_, nv_, tot_, vns_)
    me_.update()
    print(
        'creature: %d flank points beside the arms painted from the %s painting, not the arm the side art draws over them (L941)'
        % (int(on_.sum()), view_)
    )


def flank_reach(arms_, co_, ho_, mg_, nv_, pa_, pn_, soft_, tot_):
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
    return tot_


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
    nb_, view_, vns_ = flank_views()
    arms_ = {H['arm'] for H in S.get('hands', [])} | {L_['name'] for L_ in S.get('limbs', []) if L_.get('flank')}
    tot_ = np.zeros(nv_)
    for ho_ in [o for o in bpy.data.objects if o.type == 'MESH' and o.name.startswith('chand_')] or [None]:
        tot_ = flank_reach(arms_, co_, ho_, mg_, nv_, pa_, pn_, soft_, tot_)
    return paint_flanks(co_, ins_, me_, nb_, nv_, pa_, pn_, tot_, view_, vns_)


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
