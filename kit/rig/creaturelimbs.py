from mathutils import Matrix
from mathutils import Vector
import bmesh
import bpy
import math
import numpy as np
from creaturecut import (
    HANDS_,
    J,
    NOT_JOINED,
    PM_,
    S,
    VIS_,
    WELDTO_,
    _handed,
    _perp,
    _toward,
    _unit,
    body,
    curve,
    limbs,
    mat,
    mirror_name,
    paint_part,
    parent,
    sc,
    skip,
)

Rm = None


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
                % (nm, len(bnd_), 'joined' if ok_ else NOT_JOINED)
            )
        if not ok_:
            ok_, nb1_ = _union(keep_.copy(), True)
            print('creature: limb %s weld retried hole tolerant: %s' % (nm, 'joined' if ok_ else NOT_JOINED))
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
                        % (nm, near_.sum(), kf_, 'joined' if ok_ else NOT_JOINED)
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
