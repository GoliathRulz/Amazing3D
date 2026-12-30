from mathutils import Vector
import bmesh
import bpy
import math
import numpy as np
from creaturecut import J, S, SHAPE_NAME, WELDTO_, body, mat, paint_part, parent, sc, skip
from creaturelimbs import mats


def lid_place(OLs_, lid_, r_, rho_, rq_, t_):
    sh_ = 1.06 * rq_
    tl_ = math.sqrt(max(sh_ * sh_ - rho_ * rho_, 0.0)) * (r_ / rq_ if OLs_ else 1.0)
    w_ = max(0.0, 1.0 - (rho_ - 0.95 * rq_) / ((lid_ - 0.95) * rq_ + (0.35 * (lid_ - 1) * r_ if OLs_ else 0.0)))
    tn_ = t_ + (tl_ - t_) * (w_ if tl_ >= t_ else min(1.0, w_ * 2.5) ** 2)
    return tl_, tn_, w_


def socket_bone(Sh, pa_, sd):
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
    return bn_


def cut_finer(Cc, Sh, bm_, lid_, r_):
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


def socket_centre(C0, Sh, VV_, c0, n_, near_, r_, sd):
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
    return Cc, n_


def bring_to_skin(C0, Sh, VV_, c0, r_):
    nv_ = min(VV_, key=lambda v: (v.co - C0).length) if VV_ else None
    if nv_ is None or (nv_.co - C0).length > 6 * r_:
        raise SystemExit('creature: eye %s: no skin within 6 r of %s for its socket' % (Sh['name'], c0))
    print('creature: eye %s set %.3f m off the skin, brought onto it' % (Sh['name'], (nv_.co - C0).length))
    C0 = nv_.co.copy()
    near_ = [v for v in VV_ if (v.co - C0).length < 1.5 * r_]
    return C0, near_


def socket_outline(Sh, r_, sd):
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

    return OLs_, rad_


def oval_socket_point(Cc, Sh, bv_, d_, lid_, pa_, sgx_, v):
    Rx_, Ry_, Rz_ = (float(q_) for q_ in Sh['r'])
    dx_ = d_.x * sgx_
    q_ = math.hypot(d_.y / Ry_, d_.z / Rz_)
    if q_ >= lid_ or dx_ < -1.2 * Rx_ or dx_ > 1.5 * max(Ry_, Rz_):
        return 0
    if q_ < 0.95:
        k_ = 0.95 / max(q_, 1e-6)
        if q_ < 1e-6:
            d_ = Vector((d_.x, 0.95 * Ry_, 0.0))
            k_ = 1.0
        v.co = Vector((Cc.x + sgx_ * Rx_ * math.sqrt(1.06**2 - 0.95**2), Cc.y + d_.y * k_, Cc.z + d_.z * k_))
        if v in bv_:
            pa_[v.index] = (v.co.x, Cc.y + d_.y * 1.35 / max(q_, 0.05), Cc.z + d_.z * 1.35 / max(q_, 0.05))
        return 1
    tl_ = Rx_ * math.sqrt(max(1.06**2 - q_ * q_, 0.0))
    w_ = max(0.0, 1.0 - (q_ - 0.95) / (lid_ - 0.95))
    tn_ = dx_ + (tl_ - dx_) * (w_ if tl_ >= dx_ else min(1.0, w_ * 2.5) ** 2)
    if abs(tn_ - dx_) > 1e-6:
        v.co = Vector((Cc.x + sgx_ * tn_, v.co.y, v.co.z))
        return 1
    return 0


def round_socket_point(Cc, OLs_, d_, lid_, n_, r_, rad_, v):
    t_ = d_.dot(n_)
    rho_ = (d_ - n_ * t_).length
    if rho_ >= lid_ * r_ or t_ < -1.2 * r_ or t_ > 1.5 * r_:
        return 0
    if OLs_:
        rq_ = rad_(d_ - n_ * t_)
        if rho_ >= lid_ * rq_ + 0.35 * (lid_ - 1) * r_:
            return 0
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
        return 1
    _, tn_, _ = lid_place(OLs_, lid_, r_, rho_, rq_, t_)
    if abs(tn_ - t_) > 1e-6:
        v.co = v.co + n_ * (tn_ - t_)
        return 1
    return 0


def eye_socket(c0, Sh, sd=''):
    r_ = float(max(Sh['r']))
    C0 = Vector(c0)
    VV_ = [v for o_ in [body] + FUSED_ for v in o_.data.vertices]
    near_ = [v for v in VV_ if (v.co - C0).length < 1.5 * r_]
    if not near_:
        C0, near_ = bring_to_skin(C0, Sh, VV_, c0, r_)
    n_ = Vector((0, 0, 0))
    for v in near_:
        n_ += v.normal
    n_.normalize()
    Cc, n_ = socket_centre(C0, Sh, VV_, c0, n_, near_, r_, sd)
    lid_ = float(Sh.get('lid', 1.35))
    moved_ = 0
    bm_ = bmesh.new()
    bm_.from_mesh(body.data)
    bm_.edges.ensure_lookup_table()
    cut_finer(Cc, Sh, bm_, lid_, r_)
    bm_.to_mesh(body.data)
    bm_.free()
    body.data.update()
    VV_ = [v for o_ in [body] + FUSED_ for v in o_.data.vertices]
    kf_ = body.vertex_groups.get('keep_fine') or body.vertex_groups.new(
        name='keep_fine'
    )
    kf_.add([v.index for v in body.data.vertices if (v.co - Cc).length < (lid_ + 0.4) * r_], 1.0, 'REPLACE')
    OLs_, rad_ = socket_outline(Sh, r_, sd)

    sgx_ = math.copysign(1.0, Cc.x)
    bv_ = set(body.data.vertices) if Sh.get('hold') == 'yz' and 'paint_at' in body.data.attributes else set()
    pa_ = {}
    for v in VV_:
        d_ = v.co - Cc
        if Sh.get('hold') == 'yz':
            moved_ += oval_socket_point(Cc, Sh, bv_, d_, lid_, pa_, sgx_, v)
            continue
        moved_ += round_socket_point(Cc, OLs_, d_, lid_, n_, r_, rad_, v)
    bn_ = socket_bone(Sh, pa_, sd)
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


def make_lid(Li, NB_, Sh, ae_, bm, c_, part_, sd, sh_):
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
        mats[kl_] = mat(SHAPE_NAME % len(mats), list(kl_[0]), 0.8, None, 0.0, None, 'hide')
    mats[kl_].use_backface_culling = False
    mp.materials.append(mats[kl_])
    op['bone'] = 'head'
    op['lid_shut'] = sh_ if part_ == 'lidup' else float(Li.get('shut_low', ae_ + 3.0))
    Ln_ = Li.get('liner') if part_ == 'lidup' else None
    if Ln_:
        kn_ = (tuple(Ln_.get('color', [24, 18, 16])), 0.6, (), None, None)
        if kn_ not in mats:
            mats[kn_] = mat(SHAPE_NAME % len(mats), list(kn_[0]), 0.6, None, 0.0, None, None)
        mats[kn_].use_backface_culling = False
        mp.materials.append(mats[kn_])
        nrow_ = int(Ln_.get('rows', 2)) * (NB_ - 1)
        mp.polygons.foreach_set('material_index', [1 if k_ < nrow_ else 0 for k_ in range(len(mp.polygons))])
    return nm


def rim_ring(Ev_, Rq, cr_, mw_, n_, rr_, sl_):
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
    return bm


def add_lid_pair(Li, Sh, bm, c_, g_, nm, rr_, sd, ue_):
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
                bm.faces.new((rows_[i_][j_], rows_[i_][j_ + 1], rows_[i_ + 1][j_ + 1], rows_[i_ + 1][j_]))
        bm.normal_update()
        nm = make_lid(Li, NB_, Sh, ae_, bm, c_, part_, sd, sh_)
    return bm, nm


def shape_solid(Sh, bm, kd_):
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
        u_, v_ = (24, 16)
        if Sh.get('sockets'):
            u_, v_ = (96, 64)
        elif Sh.get('socket'):
            u_, v_ = (64, 40)
        bmesh.ops.create_uvsphere(bm, u_segments=u_, v_segments=v_, radius=1.0)


def lay_on_ball(E_, c_, cap_, g_, q_, rr_, v):
    L_ = q_.length
    if L_ < 1e-9:
        return
    sup_ = float((E_ @ np.array(q_[:], float)).max()) / L_ if len(E_) else rr_
    if L_ > sup_ * cap_:
        v.co = Vector(c_) + q_ * (
            sup_ * cap_ / L_
        )
    elif q_.dot(g_) > 0.3 * L_ and L_ < sup_ * cap_:
        v.co = Vector(c_) + q_ * (sup_ * cap_ / L_)


def add_rim(Sh, c_, mm, sd):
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
        bm = rim_ring(Ev_, Rq, cr_, mw_, n_, rr_, sl_)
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
            mats[kr] = mat(SHAPE_NAME % len(mats), list(kr[0]), kr[1], None, 0.0)
        mr_.materials.append(mats[kr])
        orr_['bone'] = 'head'


def art_share(paint):
    if paint == 'middle':
        return 0.5
    return 1.0 if paint in ('views', 'side') or isinstance(paint, bool) else float(paint)


def colour_shape(Sh, c_, mm, o, sd):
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
        Sh.get('paint') and paint_part(o, Sh, [c_] * len(mm.vertices), art_share(Sh['paint']))
    ):
        if key not in mats:
            mats[key] = mat(
                SHAPE_NAME % len(mats),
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


def colour_layer(Pu, ln_, mp):
    em_ = Pu.get('emit', [255, 255, 255] if ln_ == 'shine' else None)
    kp = (
        tuple(Pu.get('color', [255, 255, 255] if ln_ == 'shine' else [12, 10, 10])),
        0.1,
        tuple(em_ or ()),
        None,
        'eye',
    )
    if kp not in mats:
        mats[kp] = mat(SHAPE_NAME % len(mats), list(kp[0]), kp[1], em_, 0.3, None, 'eye')
    mp.materials.append(mats[kp])


def fill_bins(nb_, rm_):
    for k_ in range(nb_):
        if rm_[k_] <= 1e-6:
            rm_[k_] = max(rm_[(k_ - 1) % nb_], rm_[(k_ + 1) % nb_])


def add_lids(Sh, bm, c_, nm, sd):
    if Sh.get('socket') and Sh.get('lids'):
        Li = Sh['lids'] if isinstance(Sh['lids'], dict) else {}
        rr_ = float(max(Sh['r']))
        n_ = Sh['_n' + sd]
        g_ = n_.normalized()
        ue_ = Vector((0, 0, 1)) - g_ * g_.z
        ue_ = ue_.normalized() if ue_.length > 1e-6 else Vector((0, -1, 0)).cross(g_).normalized()
        bm, nm = add_lid_pair(Li, Sh, bm, c_, g_, nm, rr_, sd, ue_)


def eye_layers(Sh, lay_, rr_, sg):
    if Sh.get('ring'):
        lay_.append(('irisring', Sh['ring'], 1.006, Vector()))
    if Sh.get('iris'):
        lay_.append(('iris', Sh['iris'], 1.012, Vector()))
    lay_.append(('pupil', Sh['pupil'], 1.022, Vector()))
    if Sh.get('shine'):
        at_ = Sh['shine'].get('at', [0.3, 0.35])
        lay_.append(('shine', Sh['shine'], 1.034, Vector((sg * at_[0] * rr_, 0, at_[1] * rr_))))


def add_eye_layers(Sh, bm, c_, mm, nm, o, sd, sg):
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
    eye_layers(Sh, lay_, rr_, sg)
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
            lay_on_ball(E_, c_, cap_, g_, q_, rr_, v)
        nm = 'shape_%s_%s%s' % (Sh['name'], ln_, ('.' + sd) if sd else '')
        mp = bpy.data.meshes.new(nm)
        bm.to_mesh(mp)
        bm.free()
        mp.polygons.foreach_set('use_smooth', [True] * len(mp.polygons))
        op = bpy.data.objects.new(nm, mp)
        sc.collection.objects.link(op)
        colour_layer(Pu, ln_, mp)
        op['bone'] = o['bone']
    return bm, nm


def shape_to_outline(Sh, bm, c_, sg):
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
        fill_bins(nb_, rm_)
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


def move_to_hit(Sh, ax_, bm, foot_, hit_):
    if hit_ is not None:
        mv_ = (hit_ - foot_) - ax_ * float(Sh.get('sink', 0.5 * Sh['r'][2]))
        for v in bm.verts:
            v.co += mv_


def shape_centre(Sh, c_, sd):
    if sd == 'R' and Sh.get('c_R'):
        c_ = list(map(float, Sh['c_R']))
    if Sh.get('socket'):
        c_ = eye_socket(c_, Sh, sd)
    return c_


def make_shape(Sh, bm, c_, kd_, sd, sg):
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
    colour_shape(Sh, c_, mm, o, sd)
    if Sh.get('socket') and Sh.get('pupil'):
        bm, nm = add_eye_layers(Sh, bm, c_, mm, nm, o, sd, sg)
    add_lids(Sh, bm, c_, nm, sd)
    add_rim(Sh, c_, mm, sd)


def close_petal_end(bm, grid_, iv_, nu_):
    for iu in range(nu_ - 1):
        q_ = (grid_[iv_][iu], grid_[iv_][iu + 1], grid_[iv_][nu_ + iu + 1], grid_[iv_][nu_ + iu])
        bm.faces.new(q_ if iv_ else q_[::-1])


def petal_faces(bm, grid_, nu_, nv_):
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


def add_petal(GA_, NP_, bm, k_):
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
    petal_faces(bm, grid_, nu_, nv_)
    for iv_ in (0, nv_ - 1):
        close_petal_end(bm, grid_, iv_, nu_)


def rose_solid():
    bm = bmesh.new()
    NP_ = 19
    GA_ = math.radians(137.5)
    for k_ in range(NP_):
        add_petal(GA_, NP_, bm, k_)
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
    return bm


def draw_to_point(bm, kd_):
    narrow, curl, tall = (0.9, 0.45, 3.0) if kd_ == 'flame' else (0.92, 0.0, 2.0)
    for v in bm.verts:
        if v.co.z > 0:
            t_ = v.co.z
            k_ = 1.0 - narrow * t_
            v.co = Vector((v.co.x * k_, v.co.y * k_ + curl * t_ * t_, t_ * tall))


def seat_flame(Sh, bm, c_, Rm):
    global _sbvh
    if _sbvh is None:
        from mathutils.bvhtree import BVHTree as _BT

        _sbvh = _BT.FromObject(body, bpy.context.evaluated_depsgraph_get())
    ax_ = Vector((0, 0, 1))
    if Rm is not None:
        ax_ = Rm @ ax_
    foot_ = Vector(c_) - ax_ * float(Sh['r'][2])
    hit_ = _sbvh.ray_cast(foot_ + ax_ * 2.0, -ax_, 4.0)[0]
    move_to_hit(Sh, ax_, bm, foot_, hit_)


def one_shape(Sh, sd, sg):
    c_ = [sg * Sh['c'][0]] + list(Sh['c'][1:])
    c_ = shape_centre(Sh, c_, sd)
    bm = bmesh.new()
    kd_ = Sh.get('kind', 'ball')
    shape_solid(Sh, bm, kd_)
    if kd_ == 'rose':
        bm.free()
        bm = rose_solid()
    if kd_ in ('flame', 'claw'):
        draw_to_point(bm, kd_)
    for v in bm.verts:
        v.co = Vector((v.co.x * Sh['r'][0], v.co.y * Sh['r'][1], v.co.z * Sh['r'][2]))
    Rm = None
    if Sh.get('rot'):
        from mathutils import Euler

        Rm = Euler([math.radians(a_) * (sg if i_ != 0 else 1) for i_, a_ in enumerate(Sh['rot'])]).to_matrix()
        for v in bm.verts:
            v.co = Rm @ v.co
    for v in bm.verts:
        v.co += Vector(c_)
    if kd_ == 'flame' and Sh.get('seat'):
        seat_flame(Sh, bm, c_, Rm)
    shape_to_outline(Sh, bm, c_, sg)
    return make_shape(Sh, bm, c_, kd_, sd, sg)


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
            mats[key] = mat(SHAPE_NAME % len(mats), list(key[0]), key[1], None, 0.0)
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
