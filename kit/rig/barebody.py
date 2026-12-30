import sys
import os
import json
import math
import bpy
import bmesh
import numpy as np
from mathutils import Vector, kdtree
from PIL import Image
import scipy.sparse as sp_
import scipy.sparse.linalg as spl

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

cy = None
ft_ = None

BASE_COLOUR = 'Base Color'
GLOW_COLOUR = 'Emission Color'
FROM_MAX = 'From Max'
FROM_MIN = 'From Min'
SHADER = 'Principled BSDF'
TO_MAX = 'To Max'
FOREARM = 'forearm.'
HANGS_ON = 'hang:'
PATCH_OFFSET = 'pat_off_%d'


argv = sys.argv[sys.argv.index('--') + 1 :]
src, spec, out = argv[0], json.load(open(argv[1])), argv[2]


def flag(n, d=None):
    return argv[argv.index(n) + 1] if n in argv else d


bpy.ops.wm.open_mainfile(filepath=os.path.abspath(src))

cd = flag('--carve')
PJ = json.load(open(os.path.join(cd, 'proj.json')))
H = PJ['H']
IM = {n: np.asarray(Image.open(os.path.join(cd, n + '.png')).convert('RGB')).astype(float) for n in ('front', 'back')}
VIEW = {
    'front': (PJ['front'][0], PJ['front'][1], np.array([0.0, -1.0, 0.0]), 1, 'vis_0'),
    'back': (PJ['back'][0], PJ['back'][1], np.array([0.0, 1.0, 0.0]), -1, 'vis_180'),
}
undress = '--undress' in argv
body = bpy.data.objects['body']
me = body.data
nV = len(me.vertices)
pw_ = spec.get('paws')
paws_ = []
cuts_ = []
if pw_ and (undress or not any(o.name == 'part_boots' for o in bpy.data.objects)):
    Pb = np.zeros(nV * 3)
    me.vertices.foreach_get('co', Pb)
    Pb = Pb.reshape(-1, 3)
    rb_ = float(pw_.get('r', 0.036))
    sq_ = float(pw_.get('squash', 0.8))
    toe_ = float(pw_.get('toes', 0.006))
    cut_ = float(pw_.get('cut', 1.3))
    bmp = bmesh.new()
    bmp.from_mesh(me)
    bmp.verts.ensure_lookup_table()
    gone = set()
    cuts_ = []
    for sd, nm in ((1, 'L'), (-1, 'R')):
        m_ = (Pb[:, 2] < 0.15) & (Pb[:, 0] * sd > 0)
        if m_.sum() < 50:
            continue
        z0_ = float(Pb[m_, 2].min())
        low = m_ & (Pb[:, 2] < z0_ + 0.02)
        fx = float(np.median(Pb[low, 0]))
        yh = float(np.percentile(Pb[low, 1], 98))
        yt = float(np.percentile(Pb[low, 1], 2))
        ry = (yh - yt) / 2 * float(pw_.get('length', 0.92))
        rz = rb_ * sq_
        cy_ = (yh + yt) / 2
        zc_ = z0_ + rz
        cutz = z0_ + cut_ * rz
        gone |= set(np.nonzero(m_ & (Pb[:, 2] < cutz))[0].tolist())
        cuts_.append((sd, cutz, rb_))
        bp = bmesh.new()
        bmesh.ops.create_uvsphere(bp, u_segments=40, v_segments=24, radius=1.0)
        for v in bp.verts:
            x_, y_, z_ = v.co
            front = np.clip(-y_, 0, 1)
            wx = rb_ * (0.78 + 0.22 * (1 - y_) / 2)
            X = fx + x_ * wx
            Y = cy_ + y_ * ry
            Z = zc_ + z_ * rz
            if z_ < -0.35:
                Z = zc_ - rz * (0.35 + (1 - 0.35) * 0.25 * ((-z_ - 0.35) / 0.65))
            if toe_ and front > 0.4 and z_ > -0.3:
                ang = math.atan2(x_, z_ + 0.3)
                pad = sum(math.exp(-(((ang - a0) / 0.3) ** 2)) for a0 in (-0.75, 0.0, 0.75)) - 0.45
                k_ = math.sin(math.pi / 2 * min((front - 0.4) / 0.5, 1))
                X += x_ * toe_ * pad * k_ * 1.2
                Z += max(z_ + 0.3, 0) * toe_ * pad * k_ * 1.2
            v.co = (X, Y, Z)
        pm = bpy.data.meshes.new('paw_' + nm)
        bp.to_mesh(pm)
        bp.free()
        for pg in pm.polygons:
            pg.use_smooth = True
        po_ = bpy.data.objects.new('paw_' + nm, pm)
        bpy.context.scene.collection.objects.link(po_)
        po_['bone'] = 'foot.' + nm
        Vp = np.zeros(len(pm.vertices) * 3)
        pm.vertices.foreach_get('co', Vp)
        pm.attributes.new('rest', 'FLOAT_VECTOR', 'POINT').data.foreach_set('vector', Vp)
        paws_.append(po_)
    if gone:
        bmesh.ops.delete(bmp, geom=[bmp.verts[i] for i in sorted(gone)], context='VERTS')
        bmesh.ops.holes_fill(
            bmp, edges=[e_ for e_ in bmp.edges if e_.is_boundary and all(v_.co.z < 0.25 for v_ in e_.verts)], sides=0
        )
    bmp.to_mesh(me)
    bmp.free()
    me.update()
    nV = len(me.vertices)
    an_, anl_ = float(pw_.get('ankle', 0.0)), float(pw_.get('ankle_len', 0.07))
    if an_ > 0:
        Pc = np.zeros(nV * 3)
        me.vertices.foreach_get('co', Pc)
        Pc = Pc.reshape(-1, 3)
        for sd, cutz, rb_ in cuts_:
            sl_ = (Pc[:, 0] * sd > 0) & (Pc[:, 2] < cutz + 0.012) & (Pc[:, 2] >= cutz - 1e-4)
            if sl_.sum() < 6:
                continue
            c0_ = np.array([np.median(Pc[sl_, 0]), np.median(Pc[sl_, 1])])
            hw_ = np.ptp(Pc[sl_, 0]) / 2
            hd_ = np.ptp(Pc[sl_, 1]) / 2
            kx_ = max(an_ * rb_ / max(hw_, 1e-4), 1.0)
            ky_ = min(max(an_ * rb_ / max(hd_, 1e-4), 1.0), 1.35)
            lg_ = (Pc[:, 0] * sd > 0) & (Pc[:, 2] < cutz + anl_)
            u_ = np.clip(1 - (Pc[lg_, 2] - cutz) / anl_, 0, 1)
            u_ = u_ * u_ * (3 - 2 * u_)
            Pc[lg_, 0] = c0_[0] + (Pc[lg_, 0] - c0_[0]) * (1 + (kx_ - 1) * u_)
            Pc[lg_, 1] = c0_[1] + (Pc[lg_, 1] - c0_[1]) * (1 + (ky_ - 1) * u_)
            print(
                'paw %s: the leg end widened %.0f%% across, %.0f%% front to back, into the paw'
                % ('L' if sd > 0 else 'R', 100 * (kx_ - 1), 100 * (ky_ - 1))
            )
        me.vertices.foreach_set('co', Pc.ravel())
        me.update()
    print('paws: %d leg points below the ankles cut away, %d paws built' % (len(gone), len(paws_)))
lp_ = spec.get('lumps', {})
if lp_ is not False:
    import scipy.sparse as sp0_
    import scipy.sparse.linalg as spl0_
    from scipy.spatial import cKDTree as _KD0
    from scipy.sparse.csgraph import connected_components as _cc0

    _jq0 = json.load(open(flag('--joints'))) if flag('--joints') else {}
    _parts0 = [o for o in bpy.data.objects if o.type == 'MESH' and o.name.startswith('part_')]
    _pv0 = np.array([v.co[:] for o in _parts0 for v in o.data.vertices]) if _parts0 else np.zeros((0, 3))
    for rd_ in range(int(lp_.get('rounds', 2))):
        nV = len(me.vertices)
        X0 = np.zeros(nV * 3)
        me.vertices.foreach_get('co', X0)
        X0 = X0.reshape(-1, 3)
        E0 = np.zeros(len(me.edges) * 2, int)
        me.edges.foreach_get('vertices', E0)
        E0 = E0.reshape(-1, 2)
        A0 = sp0_.coo_matrix(
            (np.ones(2 * len(E0)), (np.r_[E0[:, 0], E0[:, 1]], np.r_[E0[:, 1], E0[:, 0]])), shape=(nV, nV)
        ).tocsr()
        A0.data[:] = 1
        dg0 = np.maximum(np.asarray(A0.sum(1)).ravel(), 1)
        cv0 = (_KD0(_pv0).query(X0)[0] < float(spec.get('cover', 0.03))) if len(_pv0) else np.zeros(nV, bool)
        w0 = cv0.astype(float)
        for _ in range(4):
            w0 = w0 + (A0 @ w0) / dg0 - w0
        w0 = np.clip(w0, 0, 1)
        ac0 = float(spec.get('smooth', 0.002))
        a0 = 1.0 + (ac0 - 1.0) * w0
        z0h = float(spec.get('head', {}).get('z0', 1e9)) - 0.12
        if spec.get('head'):
            a0[X0[:, 2] < z0h] = ac0
        L0 = sp0_.identity(nV, format='csr') - sp0_.diags(1 / dg0) @ A0
        lu0 = spl0_.splu((sp0_.diags(a0) + L0.T @ L0).tocsc())
        Y0 = np.stack([lu0.solve(a0 * X0[:, i]) for i in range(3)], 1)
        pp0 = np.array(list(_KD0(Y0).query_pairs(0.0002)), int).reshape(-1, 2)
        sq0 = np.zeros(nV, bool)
        sq0[pp0.ravel()] = True
        sq0 &= (w0 > 0.5) & (X0[:, 2] < z0h) & (X0[:, 2] > max([c_[1] for c_ in cuts_], default=X0[:, 2].min()) + 0.03)
        for _hn in ('hand.L', 'hand.R'):
            if _hn in _jq0:
                _h0, _h1 = (np.array(v, float) for v in _jq0[_hn][:2])
                _hd = _h1 - _h0
                _hd = _hd * (1 + 0.15 / np.linalg.norm(_hd))
                _t = np.clip((X0 - _h0) @ _hd / (_hd @ _hd), 0, 1)
                sq0 &= np.linalg.norm(X0 - (_h0 + _t[:, None] * _hd), axis=1) > 0.08
        nc_, lab_ = _cc0(A0[sq0][:, sq0], directed=False)
        big_ = np.bincount(lab_, minlength=nc_) >= int(lp_.get('least', 8))
        ct_ = np.zeros(nV, bool)
        ct_[np.nonzero(sq0)[0][big_[lab_]]] = True
        if not ct_.any():
            print('lumps: round %d, no skin packs together under the clothes' % (rd_ + 1))
            break
        for _ in range(int(lp_.get('grow', 2)) + rd_):
            ct_ |= (A0 @ ct_.astype(float)) > 0
        el0 = float(np.median(np.linalg.norm(X0[E0[:, 0]] - X0[E0[:, 1]], axis=1)[ct_[E0[:, 0]]]))
        nk_, lk_ = _cc0(
            A0[~ct_][:, ~ct_], directed=False
        )
        if nk_ > 1:
            ct_[np.nonzero(~ct_)[0][lk_ != np.argmax(np.bincount(lk_))]] = True
        npl_, plb_ = _cc0(A0[ct_][:, ct_], directed=False)
        ci_ = np.nonzero(ct_)[0]
        done_ = []
        skip_ = []
        for k_ in range(npl_):
            Xc_ = np.zeros(len(me.vertices) * 3)
            me.vertices.foreach_get('co', Xc_)
            kdc_ = _KD0(Xc_.reshape(-1, 3))
            dd_, ix_ = kdc_.query(X0[ci_[plb_ == k_]])
            ix_ = ix_[dd_ < 1e-7]
            bm0 = bmesh.new()
            bm0.from_mesh(me)
            FL0 = bm0.faces.layers.int.new('lump_old')
            bm0.verts.ensure_lookup_table()
            bm0.edges.ensure_lookup_table()
            b_open0 = sum(1 for e_ in bm0.edges if e_.is_boundary)
            b_nm0 = sum(1 for e_ in bm0.edges if len(e_.link_faces) > 2)
            cut_ = set(ix_.tolist())
            for _ in range(8):
                cv_ = {bm0.verts[i_] for i_ in cut_}
                ring_ = {n_ for v_ in cv_ for e_ in v_.link_edges for n_ in e_.verts} - cv_
                ch_ = {
                    v_.index
                    for e_ in bm0.edges
                    if e_.verts[0] in ring_
                    and e_.verts[1] in ring_
                    and not any(u_ in cv_ for f_ in e_.link_faces for u_ in f_.verts)
                    for v_ in e_.verts
                }
                pin_ = {
                    v_.index
                    for v_ in ring_
                    if sum(
                        1
                        for e_ in v_.link_edges
                        if (e_.other_vert(v_) in ring_) and any(u_ in cv_ for f_ in e_.link_faces for u_ in f_.verts)
                    )
                    > 2
                }
                if not ch_ and not pin_:
                    break
                cut_ |= ch_ | pin_
            for v_ in bm0.verts:
                v_.tag = False
            bmesh.ops.delete(bm0, geom=[bm0.verts[i_] for i_ in sorted(cut_)], context='VERTS')
            for v_ in ring_:
                v_.tag = True
            for f_ in bm0.faces:
                f_[FL0] = 1
            be0 = [e_ for e_ in bm0.edges if e_.is_boundary and e_.verts[0].tag and e_.verts[1].tag]
            fl_ = bmesh.ops.holes_fill(bm0, edges=be0, sides=0)['faces']
            for f_ in fl_:
                f_[FL0] = 0

            def _pf():
                return [f_ for f_ in {f_ for v_ in bm0.verts if v_.tag for f_ in v_.link_faces} if f_[FL0] == 0]

            bmesh.ops.triangulate(bm0, faces=_pf(), quad_method='BEAUTY', ngon_method='BEAUTY')
            nw_ = []
            for _ in range(12):
                es_ = list(
                    {
                        e_
                        for f_ in _pf()
                        for e_ in f_.edges
                        if all(g_[FL0] == 0 for g_ in e_.link_faces) and e_.calc_length() > 1.4 * el0
                    }
                )
                if not es_:
                    break
                for v_ in bmesh.ops.subdivide_edges(bm0, edges=es_, cuts=1, use_grid_fill=False)['geom_inner']:
                    if isinstance(v_, bmesh.types.BMVert):
                        v_.tag = True
                        nw_.append(v_)
                bmesh.ops.triangulate(bm0, faces=_pf(), quad_method='BEAUTY', ngon_method='BEAUTY')
                fs_ = _pf()
                bmesh.ops.beautify_fill(
                    bm0,
                    faces=fs_,
                    edges=list({e_ for f_ in fs_ for e_ in f_.edges if all(g_[FL0] == 0 for g_ in e_.link_faces)}),
                )
            nw_ = [v_ for v_ in nw_ if v_.is_valid]
            bmesh.ops.delete(bm0, geom=[v_ for v_ in bm0.verts if not v_.link_faces], context='VERTS')
            nw_ = [v_ for v_ in nw_ if v_.is_valid]
            for _ in range(30):
                bmesh.ops.smooth_vert(bm0, verts=nw_, factor=0.5, use_axis_x=True, use_axis_y=True, use_axis_z=True)
            b_open = sum(1 for e_ in bm0.edges if e_.is_boundary)
            b_nm = sum(1 for e_ in bm0.edges if len(e_.link_faces) > 2)
            ctr_ = X0[ci_[plb_ == k_]].mean(0)
            if len(fl_) != 1 or b_open > b_open0 or b_nm > b_nm0:
                skip_.append(ctr_)
                bm0.free()
                continue
            bm0.faces.layers.int.remove(FL0)
            bm0.to_mesh(me)
            bm0.free()
            me.update()
            done_.append((ctr_, len(cut_), len(nw_)))
        for c_, nc0_, nn_ in done_:
            print(
                'lumps: round %d, skin rebuilt at (%.3f, %.3f, %.3f): %d points cut away, %d new'
                % (rd_ + 1, c_[0], c_[1], c_[2], nc0_, nn_)
            )
        for c_ in skip_:
            print(
                'lumps: round %d, left as it was at (%.3f, %.3f, %.3f): its hole touches itself'
                % (rd_ + 1, c_[0], c_[1], c_[2])
            )
        if not done_:
            break
    nV = len(me.vertices)


def getv(name, kind='FLOAT_VECTOR'):
    a = me.attributes.get(name)
    if a is None:
        return None
    v = np.zeros(nV * (3 if kind == 'FLOAT_VECTOR' else 1))
    a.data.foreach_get('vector' if kind == 'FLOAT_VECTOR' else 'value', v)
    return v.reshape(nV, 3) if kind == 'FLOAT_VECTOR' else v


P = np.zeros(nV * 3)
me.vertices.foreach_get('co', P)
P = P.reshape(-1, 3)
P_in = P.copy()
E = np.zeros(len(me.edges) * 2, int)
me.edges.foreach_get('vertices', E)
E = E.reshape(-1, 2)
deg = np.bincount(E.ravel(), minlength=nV).astype(float)
deg[deg == 0] = 1


def lap(X):
    acc = np.zeros_like(X)
    np.add.at(acc, E[:, 0], X[E[:, 1]])
    np.add.at(acc, E[:, 1], X[E[:, 0]])
    return acc / deg[:, None] - X


def spread(m, n=2):
    m = m.astype(float)
    for _ in range(n):
        m = m + lap(m[:, None])[:, 0]
    return m


ff_ = spec.get('front_fair')
if ff_:
    fz0_, fz1_ = [float(v) for v in ff_['z']]
    fw_ = float(ff_.get('w', 0.12))
    fs_ = float(ff_.get('soft', 0.03))
    cols_ = np.linspace(-fw_ - fs_, fw_ + fs_, 29)
    ya_, yb_ = [], []
    for xc_ in cols_:
        for z_, acc_ in ((fz0_, ya_), (fz1_, yb_)):
            m_ = (np.abs(P[:, 2] - z_) < 0.008) & (np.abs(P[:, 0] - xc_) < 0.012) & (P[:, 1] < 0)
            acc_.append(P[m_, 1].min() if m_.any() else np.nan)
    ya_, yb_ = np.array(ya_), np.array(yb_)
    ok_ = ~np.isnan(ya_) & ~np.isnan(yb_)
    if ok_.sum() > 3:
        sel_ = (P[:, 2] > fz0_) & (P[:, 2] < fz1_) & (np.abs(P[:, 0]) < fw_ + fs_) & (P[:, 1] < 0)
        t_ = (P[sel_, 2] - fz0_) / (fz1_ - fz0_)
        lim_ = np.interp(P[sel_, 0], cols_[ok_], ya_[ok_]) * (1 - t_) + np.interp(P[sel_, 0], cols_[ok_], yb_[ok_]) * t_
        fall_ = np.clip((fw_ + fs_ - np.abs(P[sel_, 0])) / max(fs_, 1e-6), 0, 1)
        fall_ = fall_ * fall_ * (3 - 2 * fall_)
        ex_ = np.maximum(lim_ - P[sel_, 1], 0) * fall_
        P[sel_, 1] += ex_
        print(
            'front_fair: %d points taken back to the line from %.2f to %.2f m, at most %.1f cm'
            % ((ex_ > 1e-4).sum(), fz0_, fz1_, 100 * ex_.max())
        )

for nm_ in spec.get('drop', []):
    ob_ = bpy.data.objects.get(nm_ if nm_.startswith(('part_', 'prop_')) else 'part_' + nm_)
    if ob_ is not None:
        print('dropped %s' % ob_.name)
        bpy.data.objects.remove(ob_, do_unlink=True)
parts = [o for o in bpy.data.objects if o.type == 'MESH' and o.name.startswith('part_')]
tv = [v.co.copy() for o in parts for v in o.data.vertices]
kd = kdtree.KDTree(len(tv))
for i, c in enumerate(tv):
    kd.insert(c, i)
kd.balance()
cov_d = float(spec.get('cover', 0.03))
cov = np.array([kd.find(Vector(p))[2] < cov_d for p in P]) if tv else np.zeros(nV, bool)
w = np.clip(spread(cov, 4), 0, 1)
hd = spec.get('head')
if hd:
    band = P[(P[:, 2] > hd['z0'] - 0.01) & (P[:, 2] < hd['z0'] + 0.01) & (np.abs(P[:, 0]) < hd['rx'] + 0.05)]
    cx, cy = float(np.median(band[:, 0])), float(np.median(band[:, 1]))
    n_ = float(hd.get('n', 3))
    if 'cx' in hd:
        cx = float(hd['cx'])
    if 'cy' in hd:
        cy = float(hd['cy'])
    kf_ = np.ones(nV) if 'keep_front' not in hd else np.clip((P[:, 1] - float(hd['keep_front'])) / 0.04, 0, 1)
    rz = hd['top'] - hd['z0']
    d = P - np.array([cx, cy, hd['z0']])
    nz_ = float(hd.get('nz', 2))

    def F(dd):
        return ((np.abs(dd[:, 0]) / hd['rx']) ** n_ + (np.abs(dd[:, 1]) / hd['ry']) ** n_) ** (nz_ / n_) + (
            np.clip(dd[:, 2], 0, None) / rz
        ) ** nz_

    up = (P[:, 2] > hd['from']) & (F(d) > 1)
    lo, hi = (
        np.zeros(up.sum()),
        np.ones(up.sum()),
    )
    for _ in range(30):
        mid = (lo + hi) / 2
        ins = F(d[up] * mid[:, None]) <= 1
        lo[ins] = mid[ins]
        hi[~ins] = mid[~ins]
    P[up] = P[up] + kf_[up, None] * (np.array([cx, cy, hd['z0']]) + d[up] * lo[:, None] - P[up])
    if hd.get('shell'):
        d = P - np.array([cx, cy, hd['z0']])
        ws_ = (
            np.clip((P[:, 2] - hd['from']) / 0.06, 0, 1)
            * np.clip((d[:, 1] + 0.9 * hd['ry']) / (0.8 * hd['ry']), 0, 1) ** 2
        )
        ws_ *= (np.abs(d[:, 0]) < hd['rx'] + 0.05) & (np.abs(d[:, 1]) < hd['ry'] + 0.05)
        ws_ *= kf_
        sh_ = ws_ > 0
        lo, hi = np.zeros(sh_.sum()), np.full(sh_.sum(), 3.0)
        for _ in range(30):
            mid = (lo + hi) / 2
            ins = F(d[sh_] * mid[:, None]) <= 1
            lo[ins] = mid[ins]
            hi[~ins] = mid[~ins]
        P[sh_] += ws_[sh_, None] * (d[sh_] * (lo[:, None] - 1))
        print('head: %d points put on the dome (shell)' % sh_.sum())
    cr = np.clip((P[:, 2] - hd['from'] + 0.02) / 0.04, 0, 1) * (np.abs(P[:, 0]) < hd['rx'] + 0.05)
    for _ in range(12):
        P += 0.5 * cr[:, None] * lap(P)
        P -= 0.53 * cr[:, None] * lap(P)
    hs_ = hd.get('sym')
    if hs_:
        zs0, zs1 = float(hs_[0]), float(hs_[1])
        reg_ = np.nonzero((P[:, 2] > zs0 - 0.02) & (P[:, 2] < zs1) & (np.abs(P[:, 0] - cx) < hd['rx'] + 0.05))[0]
        kds_ = kdtree.KDTree(len(reg_))
        for j_, i_ in enumerate(reg_):
            kds_.insert(Vector((2 * cx - P[i_, 0], P[i_, 1], P[i_, 2])), j_)
        kds_.balance()
        P2 = P.copy()
        nmv_ = 0
        for i_ in reg_:
            q_, j_, dq_ = kds_.find(Vector(P[i_]))
            if dq_ > 0.03:
                continue
            dxy = P[i_, :2] - [cx, cy]
            r0_ = np.linalg.norm(dxy)
            rm_ = np.hypot(q_[0] - cx, q_[1] - cy)
            wz_ = np.clip((P[i_, 2] - zs0 + 0.02) / 0.02, 0, 1)
            if rm_ > r0_ + 0.001 and r0_ > 1e-4:
                P2[i_, :2] = [cx, cy] + dxy * (1 + wz_ * (rm_ - r0_) / r0_)
                nmv_ += 1
        P = P2
        print('head: %d points brought out to match the other side' % nmv_)
    np_ = hd.get('nape')
    if np_:
        z0n, z1n = float(np_[0]), float(np_[1])

        def back_(z):
            m_ = (np.abs(P[:, 2] - z) < 0.01) & (np.abs(P[:, 0] - cx) < 0.03)
            return float(P[m_, 1].max()) if m_.any() else cy

        yb0, yb1 = back_(z0n), back_(z1n)
        nm_ = 0
        reg_ = (P[:, 2] > z0n) & (P[:, 2] < z1n) & (P[:, 1] > cy)
        for zb in np.arange(z0n, z1n, 0.01):
            m_ = reg_ & (P[:, 2] >= zb) & (P[:, 2] < zb + 0.01)
            if not m_.any():
                continue
            t_ = (zb + 0.005 - z0n) / (z1n - z0n)
            tgt_ = yb0 + (yb1 - yb0) * (3 * t_ * t_ - 2 * t_**3)
            hw_ = float(np.abs(P[m_, 0] - cx).max())
            w_ = np.sqrt(np.clip(1 - ((P[m_, 0] - cx) / max(hw_, 1e-3)) ** 2, 0, 1))
            yt_ = cy + (tgt_ - cy) * w_
            up_ = P[m_, 1] < yt_
            idx_ = np.nonzero(m_)[0][up_]
            P[idx_, 1] = yt_[up_]
            nm_ += len(idx_)
        nr_ = np.clip(np.minimum(P[:, 2] - z0n + 0.03, z1n + 0.03 - P[:, 2]) / 0.03, 0, 1) * (P[:, 1] > cy)
        for _ in range(8):
            P += 0.5 * nr_[:, None] * lap(P)
            P -= 0.53 * nr_[:, None] * lap(P)
        print('head: nape filled, %d points brought back (%.3f to %.3f)' % (nm_, yb0, yb1))

Adj = sp_.coo_matrix((np.ones(2 * len(E)), (np.r_[E[:, 0], E[:, 1]], np.r_[E[:, 1], E[:, 0]])), shape=(nV, nV)).tocsr()
L = sp_.identity(nV, format='csr') - sp_.diags(1 / deg) @ Adj
a_cov = float(spec.get('smooth', 0.002))
a = 1.0 + (a_cov - 1.0) * w
if hd_ := spec.get(
    'head'
):
    a[P[:, 2] < hd_['z0'] - 0.12] = a_cov
Nrm = np.zeros(nV * 3)
me.vertex_normals.foreach_get('vector', Nrm)
Nrm = Nrm.reshape(-1, 3)
hdw = (P[:, 2] > float(spec.get('head', {}).get('z0', 1e9)) - 0.1) & (Nrm @ np.array([0.0, -1.0, 0.0]) < 0.5)
a[hdw] = np.minimum(a[hdw], float(spec.get('head_smooth', 0.05)))
hf = (P[:, 2] > float(spec.get('head', {}).get('z0', 1e9)) - 0.12) & ~hdw
a[hf] = np.minimum(a[hf], float(spec.get('face_smooth', 0.05)))
M = (sp_.diags(a) + L.T @ L).tocsc()
lu = spl.splu(M)
P = np.stack([lu.solve(a * P[:, i]) for i in range(3)], 1)
for _ in range(int(spec.get('ease', 0))):
    P += 0.5 * w[:, None] * lap(P)

me.vertices.foreach_set('co', P.ravel())
me.update()
ra = me.attributes.get('rest')
if ra is not None:
    ra.data.foreach_set('vector', P.ravel())
tr = spec.get('trunk', [0.47, 0.62, 0.03])
if tr and spec.get('head'):
    zl, zu = tr[0] * hd['z0'], tr[1] * hd['z0']
    zp = P[:, 2]
    band = (zp > zl - 0.03) & (zp < zu + 0.03) & (np.abs(P[:, 0]) < 0.3)
    cxy = np.median(P[band][:, :2], axis=0)
    d2 = P[:, :2] - cxy
    th = np.arctan2(d2[:, 1], d2[:, 0])
    rr = np.linalg.norm(d2, axis=1)
    NT, dz = 48, 0.01
    zs = np.arange(zl, zu + dz, dz)
    NZ = len(zs)
    it = ((th + np.pi) / (2 * np.pi) * NT).astype(int) % NT
    iz = np.clip(np.round((zp - zl) / dz).astype(int), 0, NZ - 1)
    inb = (zp >= zl) & (zp <= zu) & (np.abs(P[:, 0]) < 0.3)
    R = np.full((NZ, NT), np.nan)
    np.fmax.at(R, (iz[inb], it[inb]), rr[inb])
    for j in range(NT):
        c_ = R[:, j]
        ok = ~np.isnan(c_)
        if ok.any():
            R[:, j] = np.interp(np.arange(NZ), np.arange(NZ)[ok], c_[ok])
    R = np.nan_to_num(R, nan=np.nanmedian(R))
    k_ = np.exp(-0.5 * (np.arange(-int(3 * tr[2] / dz), int(3 * tr[2] / dz) + 1) * dz / tr[2]) ** 2)
    k_ /= k_.sum()
    Rs = np.stack([np.convolve(np.pad(R[:, j], len(k_) // 2, mode='edge'), k_, 'valid') for j in range(NT)], 1)
    Rs = np.minimum(Rs, R)
    for _ in range(3):
        Rs = 0.25 * np.roll(Rs, 1, 1) + 0.5 * Rs + 0.25 * np.roll(Rs, -1, 1)
    sc_ = np.ones(nV)
    sc_[inb] = np.minimum(1.0, Rs[iz[inb], it[inb]] / np.maximum(rr[inb], 1e-6))
    sc_ = 1 - np.clip(spread(1 - sc_, 8), 0, 1)
    P[:, :2] = cxy + d2 * sc_[:, None]
    tw = np.clip(spread(sc_ < 0.999, 6) * 2, 0, 1)
    a2 = 1.0 + (1e-4 - 1.0) * tw
    lu2 = spl.splu((sp_.diags(a2) + L.T @ L).tocsc())
    P = np.stack([lu2.solve(a2 * P[:, i]) for i in range(3)], 1)
    me.vertices.foreach_set('co', P.ravel())
    me.update()
    if ra is not None:
        ra.data.foreach_set('vector', P.ravel())
    print(
        'trunk: %d points brought in to the smoothed outline, up to %.1f cm'
        % ((sc_ < 0.999).sum(), 100 * ((1 - sc_) * rr).max())
    )

hs_ = spec.get('hips_sym')
if hs_:
    from scipy.ndimage import gaussian_filter as _gfh

    z1_, z2_ = hs_['z']
    mx_ = float(hs_.get('maxx', 0.24))
    dz_ = 0.01
    NT_ = 96
    bnd_ = (P[:, 2] > z1_ - 0.04) & (P[:, 2] < z2_ + 0.04) & (np.abs(P[:, 0]) < mx_)
    cy_ = float(np.median(P[bnd_, 1]))
    dxy_ = np.c_[P[:, 0], P[:, 1] - cy_]
    rr_ = np.linalg.norm(dxy_, axis=1)
    th_ = np.arctan2(dxy_[:, 0], dxy_[:, 1])
    zs_ = np.arange(z1_ - 0.04, z2_ + 0.04 + dz_, dz_)
    NZ_ = len(zs_)
    it_ = np.clip(((th_ + np.pi) / (2 * np.pi) * NT_).astype(int), 0, NT_ - 1)
    iz_ = np.clip(np.round((P[:, 2] - zs_[0]) / dz_).astype(int), 0, NZ_ - 1)
    R_ = np.full((NZ_, NT_), np.nan)
    np.fmax.at(R_, (iz_[bnd_], it_[bnd_]), rr_[bnd_])
    for j in range(NT_):
        c_ = R_[:, j]
        ok = ~np.isnan(c_)
        if ok.sum() > 1:
            R_[:, j] = np.interp(np.arange(NZ_), np.arange(NZ_)[ok], c_[ok])
    R_ = np.where(np.isnan(R_), np.nanmedian(R_), R_)
    Rm_ = np.minimum(R_, R_[:, ::-1])
    S_ = np.clip(Rm_ / np.maximum(R_, 1e-6), 0, 1)
    S_ = _gfh(S_, sigma=float(hs_.get('soft', 2)), mode=('nearest', 'wrap'))
    S_ = np.minimum(S_, 1)
    wz_ = np.clip(np.minimum(P[:, 2] - z1_, z2_ - P[:, 2]) / 0.04, 0, 1)
    wz_ = wz_ * wz_ * (3 - 2 * wz_)
    k_ = (1 - S_[iz_, it_]) * wz_ * bnd_
    pe_ = np.clip(1.0 / np.maximum(k_, 1e-6) - 1.05, 0.3, float(hs_.get('inner', 2)))
    rin_ = np.clip(rr_ / np.maximum(R_[iz_, it_], 1e-6), 0, 1) ** pe_
    sc_ = 1 - k_ * rin_
    P0_ = P.copy()
    P[:, :2] = np.c_[0, cy_] + dxy_ * sc_[:, None]
    tw_ = np.clip(spread(sc_ < 0.999, 4) * 2, 0, 1)
    a2 = 1.0 + (1e-4 - 1.0) * tw_
    lu2 = spl.splu((sp_.diags(a2) + L.T @ L).tocsc())
    P = np.stack([lu2.solve(a2 * P[:, i]) for i in range(3)], 1)
    me.vertices.foreach_set('co', P.ravel())
    me.update()
    if ra is not None:
        ra.data.foreach_set('vector', P.ravel())
    print(
        'hips: %d points taken in to the mirrored outline, up to %.1f cm'
        % ((sc_ < 0.999).sum(), 100 * float(np.linalg.norm(P - P0_, axis=1).max()))
    )

cr_ = spec.get('crotch')
if cr_:
    zt_ = float(cr_['z'])
    w_ = float(cr_.get('w', 0.07))
    bl_ = float(cr_.get('below', 0.12))
    zh_ = float(cr_.get('top', zt_ + 0.09))
    mid_ = (np.abs(P[:, 0]) < 0.01) & (P[:, 2] > 0.25 * zt_)
    z0_ = float(P[mid_, 2].min()) if mid_.any() else zt_
    if zt_ > z0_ + 0.005:
        zl_ = z0_ - bl_
        zz_ = P[:, 2]
        wa_ = w_
        VN_ = np.zeros(nV * 3)
        me.vertices.foreach_get('normal', VN_)
        VN_ = VN_.reshape(-1, 3)
        hd_ = (
            (np.abs(P[:, 0]) < 0.015) & (zz_ < zt_) & (zz_ > 0.25 * zt_) & (VN_[:, 2] < -0.3)
        )
        an_ = (np.abs(P[:, 0]) > wa_) | (zz_ < zl_) | (zz_ > zh_)
        fr_ = ~(hd_ | an_)
        K_ = (L.T @ L).tocsr()
        fi_ = np.nonzero(fr_)[0]
        ci_ = np.nonzero(~fr_)[0]
        Pc_ = P.copy()
        off_ = 0.0
        for _pass in range(
            int(cr_.get('passes', 3))
        ):
            dz_ = np.zeros(nV)
            dz_[hd_] = zt_ + off_ - zz_[hd_]
            dz_[fi_] = spl.spsolve(K_[fi_][:, fi_].tocsc(), -(K_[fi_][:, ci_] @ dz_[ci_]))
            P = Pc_.copy()
            P[:, 2] = zz_ + dz_
            tw_ = np.clip(spread((np.abs(dz_) > 1e-4), int(cr_.get('spread', 3))) * 2, 0, 1)
            a2 = 1.0 + (float(cr_.get('fair', 1e-2)) - 1.0) * tw_
            lu2 = spl.splu((sp_.diags(a2) + L.T @ L).tocsc())
            P = np.stack([lu2.solve(a2 * P[:, i]) for i in range(3)], 1)
            z1_ = float(
                P[(np.abs(P[:, 0]) < 0.004) & (P[:, 2] > 0.25 * zt_), 2].min()
            )
            if abs(z1_ - zt_) < 0.004:
                break
            off_ += zt_ - z1_
        print('crotch: %d points moved' % (np.abs(dz_) > 1e-4).sum())
        me.vertices.foreach_set('co', P.ravel())
        me.update()
        if ra is not None:
            ra.data.foreach_set('vector', P.ravel())
        print('crotch: raised from %.3f to %.3f m (asked %.3f)' % (z0_, z1_, zt_))
        if abs(z1_ - zt_) > 0.015:
            raise SystemExit('bare: crotch at %.3f m, the painting puts it at %.3f m' % (z1_, zt_))

ls_ = spec.get('legs_sym')
if ls_:
    from scipy.ndimage import gaussian_filter as _gfl

    z1_, z2_ = ls_['z']
    dz_ = 0.01
    NT_ = 72
    zs_ = np.arange(z1_ - 0.04, z2_ + 0.04 + dz_, dz_)
    NZ_ = len(zs_)
    inb_ = (P[:, 2] > z1_ - 0.04) & (P[:, 2] < z2_ + 0.04) & (np.abs(P[:, 0]) < float(ls_.get('maxx', 0.3)))
    sd_ = np.where(P[:, 0] >= 0, 1.0, -1.0)
    iz_ = np.clip(np.round((P[:, 2] - zs_[0]) / dz_).astype(int), 0, NZ_ - 1)
    cx_ = np.zeros(NZ_)
    cy_ = np.zeros(NZ_)
    for k in range(NZ_):
        a_ = inb_ & (iz_ == k)
        l_, r_ = a_ & (sd_ > 0), a_ & (sd_ < 0)
        if l_.sum() > 5 and r_.sum() > 5:
            cx_[k] = 0.5 * (P[l_, 0].mean() - P[r_, 0].mean())
            cy_[k] = 0.5 * (P[l_, 1].mean() + P[r_, 1].mean())
    ok_ = cx_ > 0
    if ok_.any():
        cx_ = np.interp(np.arange(NZ_), np.nonzero(ok_)[0], cx_[ok_])
        cy_ = np.interp(np.arange(NZ_), np.nonzero(ok_)[0], cy_[ok_])
        dx_ = (P[:, 0] - sd_ * cx_[iz_]) * sd_
        dy_ = P[:, 1] - cy_[iz_]
        rr_ = np.hypot(dx_, dy_)
        ph_ = np.arctan2(dx_, dy_)
        it_ = np.clip(((ph_ + np.pi) / (2 * np.pi) * NT_).astype(int), 0, NT_ - 1)
        R_ = {}
        for k_, m_ in ((1, inb_ & (sd_ > 0)), (-1, inb_ & (sd_ < 0))):
            Rk = np.full((NZ_, NT_), np.nan)
            np.fmax.at(Rk, (iz_[m_], it_[m_]), rr_[m_])
            for j in range(NT_):
                c_ = Rk[:, j]
                o_ = ~np.isnan(c_)
                if o_.sum() > 1:
                    Rk[:, j] = np.interp(np.arange(NZ_), np.nonzero(o_)[0], c_[o_])
            R_[k_] = np.where(np.isnan(Rk), np.nanmedian(Rk), Rk)
        Rm_ = np.minimum(R_[1], R_[-1])
        S_ = {
            k_: np.minimum(
                1,
                _gfl(
                    np.clip(Rm_ / np.maximum(R_[k_], 1e-6), 0, 1),
                    sigma=float(ls_.get('soft', 2)),
                    mode=('nearest', 'wrap'),
                ),
            )
            for k_ in (1, -1)
        }
        wz_ = np.clip(np.minimum(P[:, 2] - z1_, z2_ - P[:, 2]) / 0.04, 0, 1)
        wz_ = wz_ * wz_ * (3 - 2 * wz_)
        sc_ = np.ones(nV)
        for k_ in (1, -1):
            m_ = inb_ & (sd_ == k_)
            sc_[m_] = 1 - (1 - S_[k_][iz_[m_], it_[m_]]) * wz_[m_]
        P0_ = P.copy()
        P[:, 0] = sd_ * cx_[iz_] + sd_ * dx_ * sc_
        P[:, 1] = cy_[iz_] + dy_ * sc_
        P[~inb_] = P0_[~inb_]
        tw_ = np.clip(spread(sc_ < 0.999, 4) * 2, 0, 1)
        a2 = 1.0 + (1e-4 - 1.0) * tw_
        lu2 = spl.splu((sp_.diags(a2) + L.T @ L).tocsc())
        P = np.stack([lu2.solve(a2 * P[:, i]) for i in range(3)], 1)
        me.vertices.foreach_set('co', P.ravel())
        me.update()
        if ra is not None:
            ra.data.foreach_set('vector', P.ravel())
        print(
            "legs: %d points taken in to the other leg's mirror, up to %.1f cm"
            % ((sc_ < 0.999).sum(), 100 * float(np.linalg.norm(P - P0_, axis=1).max()))
        )

if cr_ and spec.get('crotch_sym', True):
    zt_ = float(cr_['z'])
    dzb_, dyb_ = 0.005, 0.01
    rg_ = (P[:, 2] > zt_ - 0.10) & (P[:, 2] < zt_ + 0.02) & (np.abs(P[:, 0]) < 0.10)
    if rg_.sum() > 50:
        iz_ = np.round((P[:, 2] - (zt_ - 0.10)) / dzb_).astype(int)
        iy_ = np.round(P[:, 1] / dyb_).astype(int)
        inn_ = {}
        for k_ in np.nonzero(rg_)[0]:
            sd_ = 1 if P[k_, 0] >= 0 else -1
            key_ = (iz_[k_], iy_[k_], sd_)
            ax_ = abs(P[k_, 0])
            if ax_ < inn_.get(key_, 9):
                inn_[key_] = ax_
        dx_ = np.zeros(nV)
        for k_ in np.nonzero(rg_)[0]:
            sd_ = 1 if P[k_, 0] >= 0 else -1
            a_ = inn_.get((iz_[k_], iy_[k_], sd_))
            b_ = inn_.get((iz_[k_], iy_[k_], -sd_))
            if a_ is None or b_ is None or b_ <= a_ + 1e-4:
                continue
            fd_ = max(0.0, 1 - (abs(P[k_, 0]) - a_) / 0.04)
            ft_ = min(1.0, (zt_ + 0.02 - P[k_, 2]) / 0.01)
            dx_[k_] = sd_ * (b_ - a_) * fd_ * fd_ * (3 - 2 * fd_) * max(ft_, 0.0)
        if np.abs(dx_).max() > 1e-4:
            P0_ = P.copy()
            P[:, 0] += dx_
            tw_ = np.clip(spread(np.abs(dx_) > 1e-4, 3) * 2, 0, 1)
            a2 = 1.0 + (1e-3 - 1.0) * tw_
            lu2 = spl.splu((sp_.diags(a2) + L.T @ L).tocsc())
            P = np.stack([lu2.solve(a2 * P[:, i]) for i in range(3)], 1)
            me.vertices.foreach_set('co', P.ravel())
            me.update()
            if ra is not None:
                ra.data.foreach_set('vector', P.ravel())
            print(
                'crotch: inner thighs matched, %d points, up to %.1f cm'
                % ((np.abs(dx_) > 1e-4).sum(), 100 * float(np.abs(dx_).max()))
            )

sf_ = spec.get('seat_fair')
if sf_ and spec.get('head'):
    z1_, z2_ = sf_['z']
    hs_deg = np.radians(float(sf_.get('span', 140)) / 2)
    bandz = (P[:, 2] > z1_ - 0.06) & (P[:, 2] < z2_ + 0.06) & (np.abs(P[:, 0]) < 0.3)
    c_ = np.median(P[bandz][:, :2], axis=0)
    d2 = P[:, :2] - c_
    th_ = np.arctan2(d2[:, 0], d2[:, 1])
    rr_ = np.linalg.norm(d2, axis=1)
    Nn_ = np.zeros(nV * 3)
    me.vertex_normals.foreach_get('vector', Nn_)
    Nn_ = Nn_.reshape(-1, 3)
    radial = np.c_[d2 / np.maximum(rr_, 1e-9)[:, None], np.zeros(nV)]
    outw = (Nn_ * radial).sum(1) > 0.3
    reg = (P[:, 2] > z1_) & (P[:, 2] < z2_) & (np.abs(th_) < hs_deg) & (rr_ > 0.02)
    NT, NZ = 72, 40
    tg = np.linspace(-hs_deg * 1.4, hs_deg * 1.4, NT)
    zg = np.linspace(z1_ - 0.05, z2_ + 0.05, NZ)
    src = bandz & outw & (np.abs(th_) < hs_deg * 1.4)
    it_ = np.clip(np.round((th_ - tg[0]) / (tg[1] - tg[0])).astype(int), 0, NT - 1)
    iz_ = np.clip(np.round((P[:, 2] - zg[0]) / (zg[1] - zg[0])).astype(int), 0, NZ - 1)
    R_ = np.full((NZ, NT), np.nan)
    np.fmax.at(R_, (iz_[src], it_[src]), rr_[src])
    for j in range(NT):
        cc = R_[:, j]
        ok = ~np.isnan(cc)
        if ok.sum() > 1:
            R_[:, j] = np.interp(np.arange(NZ), np.arange(NZ)[ok], cc[ok])
    R_ = np.where(np.isnan(R_), np.nanmedian(R_), R_)
    from scipy.ndimage import gaussian_filter as _gf

    R_ = _gf(R_, sigma=(float(sf_.get('soft', 3)), 2), mode='nearest')
    R_ = 0.5 * (R_ + R_[:, ::-1])
    ar_ = sf_.get('arc')
    if ar_:
        k0_ = int(np.argmin(np.abs(zg - z1_)))
        k1_ = int(np.argmin(np.abs(zg - z2_)))
        u_ = (zg[k0_ : k1_ + 1] - zg[k0_]) / max(zg[k1_] - zg[k0_], 1e-6)
        up_ = float(ar_.get('peak', 0.4))
        kk_ = math.log(0.5) / math.log(min(max(up_, 0.05), 0.95))
        f_ = np.sin(np.pi * u_**kk_) ** np.where(u_ > up_, float(ar_.get('full', 0.7)), float(ar_.get('under', 1.3)))
        lin_ = R_[k0_][None, :] + u_[:, None] * (R_[k1_] - R_[k0_])[None, :]
        B_ = np.clip((R_[k0_ : k1_ + 1] - lin_).max(0), 0, None)
        R_[k0_ : k1_ + 1] = lin_ + f_[:, None] * B_[None, :]
    lb_ = sf_.get('lobes')
    if lb_:
        TG_, ZG_ = np.meshgrid(tg, zg)
        th0_ = np.radians(float(lb_.get('deg', 28)))
        sth_ = np.radians(float(lb_.get('sdeg', 20)))
        zl_ = float(lb_.get('z', (z1_ + z2_) / 2))
        szu_ = float(lb_.get('sz_up', 0.07))
        szd_ = float(lb_.get('sz_down', 0.04))
        gz_ = np.exp(-0.5 * ((ZG_ - zl_) / np.where(ZG_ > zl_, szu_, szd_)) ** 2)
        R_ = R_ + float(lb_.get('a', 0.012)) * gz_ * (
            np.exp(-0.5 * ((TG_ - th0_) / sth_) ** 2) + np.exp(-0.5 * ((TG_ + th0_) / sth_) ** 2)
        )
        R_ = R_ - float(lb_.get('cleft', 0.006)) * gz_ * np.exp(
            -0.5 * (TG_ / np.radians(float(lb_.get('cleft_deg', 6)))) ** 2
        )
    idx_ = np.nonzero(reg)[0]
    if len(idx_) > 50:
        pos = {int(v): k for k, v in enumerate(idx_)}
        UV = np.c_[th_[idx_], P[idx_, 2]]
        nb_ = [[] for _ in idx_]
        bnd = np.zeros(len(idx_), bool)
        for e0, e1 in E:
            i0, i1 = pos.get(int(e0)), pos.get(int(e1))
            if i0 is not None and i1 is not None:
                nb_[i0].append(i1)
                nb_[i1].append(i0)
            elif i0 is not None:
                bnd[i0] = True
            elif i1 is not None:
                bnd[i1] = True
        rows, cols = [], []
        for k, ns in enumerate(nb_):
            if bnd[k] or not ns:
                continue
            for j in ns:
                rows.append(k)
                cols.append(j)
        n_ = len(idx_)
        W_ = sp_.coo_matrix((np.ones(len(rows)), (rows, cols)), shape=(n_, n_)).tocsr()
        dg_ = np.asarray(W_.sum(1)).ravel()
        fixed = bnd | (dg_ == 0)
        A_ = sp_.identity(n_, format='csr') - sp_.diags(np.where(fixed, 0, 1 / np.maximum(dg_, 1))) @ W_
        UV2 = np.stack([spl.spsolve(A_.tocsc(), np.where(fixed, UV[:, i], 0)) for i in range(2)], 1)
        from scipy.interpolate import RegularGridInterpolator as _RGI

        Rf = _RGI((zg, tg), R_, bounds_error=False, fill_value=None)
        rnew = Rf(np.c_[UV2[:, 1], UV2[:, 0]])
        P0_ = P.copy()
        Pn_ = np.c_[c_[0] + np.sin(UV2[:, 0]) * rnew, c_[1] + np.cos(UV2[:, 0]) * rnew, UV2[:, 1]]
        ez_ = np.minimum(UV2[:, 1] - z1_, z2_ - UV2[:, 1]) / float(sf_.get('blend_z', 0.03))
        et_ = (hs_deg - np.abs(UV2[:, 0])) / np.radians(float(sf_.get('blend_deg', 15)))
        wb_ = np.clip(np.minimum(ez_, et_), 0, 1)
        wb_ = wb_ * wb_ * (3 - 2 * wb_)
        P[idx_] = P[idx_] * (1 - wb_[:, None]) + Pn_ * wb_[:, None]
        sw_ = np.clip(spread(reg.astype(float), 4) * 2, 0, 1) * (1 - reg)
        a3 = 1.0 + (1e-5 - 1.0) * sw_
        lu3 = spl.splu((sp_.diags(a3) + L.T @ L).tocsc())
        P = np.stack([lu3.solve(a3 * P[:, i]) for i in range(3)], 1)
        me.vertices.foreach_set('co', P.ravel())
        me.update()
        if ra is not None:
            ra.data.foreach_set('vector', P.ravel())
        print(
            'seat: %d points rebuilt as a smooth surface (%d held at its edge), up to %.1f cm moved'
            % (n_, int(fixed.sum()), 100 * float(np.linalg.norm(P - P0_, axis=1).max()))
        )


JF_ = flag('--joints')
