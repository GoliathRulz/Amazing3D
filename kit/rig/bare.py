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
from mathutils.bvhtree import BVHTree as _BV
from mathutils.bvhtree import BVHTree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from formula import formula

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
JS_ = json.load(open(JF_)) if JF_ else {}
lr_ = spec.get('limb_round')


def limb_slices(X, chain, cap, s0=0.0, s1=1.0, dz=0.01, side=0):
    segs = [(np.array(JS_[b][0]), np.array(JS_[b][1])) for b in chain]
    Lt = sum(np.linalg.norm(t - h) for h, t in segs)
    out = []
    acc = 0.0
    tr_ = [np.array(JS_[b][0]) for b in ('spine', 'chest') if b in JS_] + (
        [np.array(JS_['chest'][1])] if 'chest' in JS_ else []
    )
    dtr = np.full(len(X), 9.0)
    for h, t in zip(tr_, tr_[1:]):
        ab = t - h
        q = np.clip((X - h) @ ab / (ab @ ab), 0, 1)
        dtr = np.minimum(dtr, np.linalg.norm(X - h - np.outer(q, ab), axis=1))
    for si, (h, t) in enumerate(segs):
        ax = t - h
        ln = np.linalg.norm(ax)
        ax = ax / ln
        s = (X - h) @ ax
        r = np.linalg.norm(X - h - np.outer(s, ax), axis=1)
        mine = (r < cap) & (r / cap < dtr / 0.14)
        if side:
            mine &= (
                X[:, 0] * side > 0
            )
        for c in np.arange(dz / 2, ln, dz):
            g = (acc + c) / Lt
            if g < s0 or g > s1:
                continue
            m = np.nonzero(mine & (np.abs(s - c) < dz / 2))[0]
            if len(m) < 8:
                continue
            d = X[m] - h - np.outer(s[m], ax)
            ev, U = np.linalg.eigh(np.cov(d.T))
            a = U[:, 2]
            a = a - ax * (a @ ax)
            a /= np.linalg.norm(a)
            b = np.cross(ax, a)
            pa, pb = d @ a, d @ b
            W = np.ptp(pa)
            D = np.ptp(pb)
            mid = h + ax * c + a * (pa.max() + pa.min()) / 2 + b * (pb.max() + pb.min()) / 2
            out.append(dict(g=g, seg=si, c=c, ax=ax, h=h, a=a, b=b, W=W, D=D, mid=mid, idx=m))
        acc += ln
    return out


if lr_ and JS_:
    up_, el_, wr_ = float(lr_.get('upper', 0.85)), float(lr_.get('elbow', 0.8)), float(lr_.get('wrist', 0.7))
    f0_, f1_ = lr_.get('from', [0.12, 0.35])
    cap_ = float(lr_.get('cap', 0.075))
    P0_ = P.copy()
    wt_ = np.zeros(nV)
    lg_ = lr_.get('legs')
    jobs_ = [('arm', sd_) for sd_ in 'LR'] + ([('leg', sd_) for sd_ in 'LR'] if lg_ else [])
    for kind_, sd_ in jobs_:
        if kind_ == 'leg':
            ch_ = ['thigh.' + sd_, 'shin.' + sd_]
            if not all(b in JS_ for b in ch_):
                continue
            sl_ = limb_slices(P0_, ch_, float(lg_.get('cap', 0.1)), side=1 if sd_ == 'L' else -1)
            tgu_, tge_, tgw_ = float(lg_.get('thigh', 0.8)), float(lg_.get('knee', 0.8)), float(lg_.get('ankle', 0.75))
            g0_, g1_ = lg_.get('from', [0.15, 0.35])
            nu_ = sum(1 for q in sl_ if q['seg'] == 0)
            ks_ = []
            for i_, q in enumerate(sl_):
                if i_ and q['a'] @ sl_[i_ - 1]['a'] < 0:
                    q['a'] = -q['a']
                    q['b'] = -q['b']
                ln_ = np.linalg.norm(np.array(JS_[ch_[q['seg']]][1]) - np.array(JS_[ch_[q['seg']]][0]))
                f_ = q['c'] / ln_
                tg_ = tgu_ if q['seg'] == 0 else tge_ + (tgw_ - tge_) * f_
                fu_ = f_ if q['seg'] == 0 else 1.0
                rr_ = q['D'] / max(q['W'], 1e-6)
                k_ = math.sqrt(tg_ / rr_) if rr_ < tg_ else 1.0
                fd_ = min(1.0, max(0.0, (fu_ - g0_) / (g1_ - g0_)))
                fd_ = fd_ * fd_ * (3 - 2 * fd_)
                ks_.append(1 + (k_ - 1) * fd_)
            ks_ = np.array(ks_)
            if len(ks_) > 4:
                ks_ = np.convolve(np.pad(ks_, 2, mode='edge'), np.ones(5) / 5, 'valid')
            for q, k_ in zip(sl_, ks_):
                if k_ <= 1.0005:
                    continue
                m = q['idx']
                d = P0_[m] - q['mid']
                pa, pb = d @ q['a'], d @ q['b']
                P[m] = q['mid'] + np.outer(d @ q['ax'], q['ax']) + np.outer(pa / k_, q['a']) + np.outer(pb * k_, q['b'])
                wt_[m] = np.maximum(wt_[m], min(1.0, (k_ - 1) * 20))
            if sl_:
                print(
                    'leg %s: %d slices, the flattest %.2f deep for its width, rounded up to %.2fx'
                    % (sd_, len(sl_), min(q['D'] / q['W'] for q in sl_), float(ks_.max()) if len(ks_) else 1.0)
                )
            continue
        ch_ = ['upper_arm.' + sd_, 'forearm.' + sd_]
        if not all(b in JS_ for b in ch_):
            continue
        sl_ = limb_slices(P0_, ch_, cap_)
        nu_ = sum(1 for q in sl_ if q['seg'] == 0)
        for i_, q in enumerate(sl_):
            if i_ and q['a'] @ sl_[i_ - 1]['a'] < 0:
                q['a'] = -q['a']
                q['b'] = -q['b']
        fa_ = lr_.get('forearm', [0.85, 0.5])
        ss_ = []
        uw_ = [
            math.sqrt(q['W'] * q['D'])
            for q in sl_
            if q['seg'] == 0 and q['c'] > 0.4 * np.linalg.norm(np.array(JS_[ch_[0]][1]) - np.array(JS_[ch_[0]][0]))
        ]
        ref_ = float(np.median(uw_)) if uw_ and fa_ else 0.0
        for q in sl_:
            if q['seg'] == 0 or not ref_:
                ss_.append(1.0)
                continue
            fl_ = q['c'] / np.linalg.norm(np.array(JS_[ch_[1]][1]) - np.array(JS_[ch_[1]][0]))
            wt2_ = ref_ * (fa_[0] + (fa_[1] - fa_[0]) * fl_)
            ss_.append(max(1.0, wt2_ / max(math.sqrt(q['W'] * q['D']), 1e-6)))
        ss_ = np.array(ss_)
        if len(ss_) > 4:
            ss_ = np.convolve(np.pad(ss_, 2, mode='edge'), np.ones(5) / 5, 'valid')
        ks_ = []
        for q in sl_:
            if q['seg'] == 0:
                tg_ = up_
                fu_ = q['c'] / np.linalg.norm(np.array(JS_[ch_[0]][1]) - np.array(JS_[ch_[0]][0]))
            else:
                fl_ = q['c'] / np.linalg.norm(np.array(JS_[ch_[1]][1]) - np.array(JS_[ch_[1]][0]))
                tg_ = el_ + (wr_ - el_) * fl_
                fu_ = 1.0
            rr_ = q['D'] / max(q['W'], 1e-6)
            k_ = math.sqrt(tg_ / rr_) if rr_ < tg_ else 1.0
            fd_ = min(1.0, max(0.0, (fu_ - f0_) / (f1_ - f0_)))
            fd_ = fd_ * fd_ * (3 - 2 * fd_)
            ks_.append(1 + (k_ - 1) * fd_)
        ks_ = np.array(ks_)
        if len(ks_) > 4:
            ks_ = np.convolve(np.pad(ks_, 2, mode='edge'), np.ones(5) / 5, 'valid')
        for q, k_, g_ in zip(sl_, ks_, ss_):
            if k_ <= 1.0005 and g_ <= 1.0005:
                continue
            m = q['idx']
            d = P0_[m] - q['mid']
            pa, pb = d @ q['a'], d @ q['b']
            P[m] = (
                q['mid']
                + np.outer(d @ q['ax'], q['ax'])
                + np.outer(pa / k_ * g_, q['a'])
                + np.outer(pb * k_ * g_, q['b'])
            )
            wt_[m] = np.maximum(wt_[m], min(1.0, (k_ * g_ - 1) * 20))
        print(
            'arm %s: %d slices, the flattest %.2f deep for its width, rounded up to %.2fx, forearm grown up to %.2fx (upper arm %.1f cm thick)'
            % (
                sd_,
                len(sl_),
                min(q['D'] / q['W'] for q in sl_[nu_ // 3 :]),
                float(ks_.max()),
                float(ss_.max()),
                100 * ref_,
            )
        )
    if wt_.max() > 0:
        tw_ = np.clip(spread(wt_ > 0, 3) * 2, 0, 1)
        a2 = 1.0 + (2e-3 - 1.0) * tw_
        lu2 = spl.splu((sp_.diags(a2) + L.T @ L).tocsc())
        P = np.stack([lu2.solve(a2 * P[:, i]) for i in range(3)], 1)
        me.vertices.foreach_set('co', P.ravel())
        me.update()
        if ra is not None:
            ra.data.foreach_set('vector', P.ravel())
        print(
            'arms: %d points rounded, up to %.1f cm moved'
            % (int((wt_ > 0).sum()), 100 * float(np.linalg.norm(P - P0_, axis=1).max()))
        )

PA = getv('paint_at')
PN = getv('paint_n')
col = np.zeros((nV, 3))
face = np.zeros(nV)
for vn, (k, c, look_out, sgn, va) in VIEW.items():
    vis = getv(va, 'FLOAT')
    fct = np.clip(PN @ look_out, 0, 1) * (vis if vis is not None else 1)
    u = np.clip(np.round(PA[:, 0] * k * sgn + c).astype(int), 0, IM[vn].shape[1] - 1)
    v = np.clip(np.round((H - PA[:, 2]) * k).astype(int), 0, IM[vn].shape[0] - 1)
    tk = fct > face
    face[tk] = fct[tk]
    col[tk] = IM[vn][v[tk], u[tk]]
key = (col[:, 1] > col[:, 0] + 10) & (col[:, 1] > col[:, 2] + 10)
sq = (face > 0.75) & ~key


def samp(view, x, z):
    k, c, _, sgn, _ = VIEW[view]
    im = IM[view]
    u = int(round(x * k * sgn + c))
    v = int(round((H - z) * k))
    return np.median(im[max(0, v - 3) : v + 4, max(0, u - 3) : u + 4].reshape(-1, 3), axis=0)


x, y, z = P[:, 0], P[:, 1], P[:, 2]
fe = spec.get('face') or ('(z > %f) & (z < %f)' % (hd['z0'] - 0.2, hd['from'] + 0.04) if hd else 'z > 1e9')
inface = formula(fe, {'abs': np.abs}, {'x': x, 'y': y, 'z': z}) & ~cov
fur = (
    np.array(spec['fur'], float)
    if isinstance(spec.get('fur'), list)
    else np.median(col[sq & inface] if (sq & inface).sum() > 50 else col[sq], axis=0)
)
tol = float(spec.get('details', 45))
front = (
    PN @ np.array([0.0, -1.0, 0.0]) > float(spec.get('face_facing', 0.75))
) & ~key
side_ok = PN @ np.array([0.0, -1.0, 0.0]) > 0.3
det = ((inface & front) | (sq & inface & side_ok & (np.abs(col - fur).max(1) > tol))).astype(float)
det = np.clip(spread(det, 3), 0, 1)
cs_ = spec.get('coat')
if cs_:
    seen_ = (PN @ np.array([0.0, -1.0, 0.0]) > 0.2) | (np.abs(PN[:, 0]) > 0.5)
    fc_ = np.maximum(np.abs(PN[:, 1]), np.abs(PN[:, 0]))
    me.update()
    VNc_ = np.zeros(nV * 3)
    me.vertices.foreach_get('normal', VNc_)
    VNc_ = VNc_.reshape(-1, 3)
    sd_ = (np.abs(PN[:, 0]) > np.abs(PN[:, 1])) | (np.abs(VNc_[:, 0]) > np.abs(VNc_[:, 1]))
    wh_ = (
        formula(cs_['where'], {'abs': np.abs}, {'x': P[:, 0], 'y': P[:, 1], 'z': P[:, 2]})
        if cs_.get('where')
        else np.ones(nV, bool)
    )
    ck_ = (
        wh_
        & (fc_ > float(cs_.get('min', 0.5)))
        & (~key | sd_)
        & ~cov
        & ~inface
        & seen_
        & ((col.max(1) > float(cs_.get('dark', 70))) | sd_)
    )
    det = np.maximum(det, np.clip(spread(ck_.astype(float), 2), 0, 1) * ck_)
    print('coat: the painting kept on %d points' % int(ck_.sum()))

mz_ = spec.get('muzzle')
if mz_:
    sst_ = lambda t: (lambda c: c * c * (3 - 2 * c))(np.clip(t, 0, 1))
    z0m_, z1m_ = mz_['z']
    fd_ = float(mz_.get('fade', 0.03))
    fz_ = sst_((P[:, 2] - z0m_) / fd_) * sst_((z1m_ - P[:, 2]) / fd_)
    fy_ = sst_((float(mz_.get('front', -0.06)) - P[:, 1]) / 0.06)
    dy_ = (
        float(mz_.get('back', 0.07))
        * sst_((np.abs(P[:, 0]) - float(mz_.get('w', 0.04))) / float(mz_.get('span', 0.14)))
        * fz_
        * fy_
    )
    P = P.copy()
    P[:, 1] += dy_
    me.vertices.foreach_set('co', P.ravel())
    me.update()
    ra_ = me.attributes.get('rest')
    if ra_ is not None:
        ra_.data.foreach_set('vector', P.ravel())
    x, y, z = P[:, 0], P[:, 1], P[:, 2]
    print('muzzle: %d points of the face moved back, up to %.1f cm' % (int((dy_ > 1e-4).sum()), 100 * float(dy_.max())))
NV_ = np.zeros(nV * 3)
me.vertices.foreach_get('normal', NV_)
NV_ = NV_.reshape(-1, 3)
zw_ = np.zeros(nV)
zc_ = np.tile(np.array(fur, float), (nV, 1))
zover_ = np.zeros(nV)
for zn_ in spec.get('zones', []):
    m_ = (
        formula(
            zn_['where'],
            {'abs': np.abs, 'np': np, 'sqrt': np.sqrt, 'maximum': np.maximum, 'minimum': np.minimum},
            {'x': x, 'y': y, 'z': z, 'nx': NV_[:, 0], 'ny': NV_[:, 1], 'nz': NV_[:, 2]},
        )
        & ~cov
    )
    w_ = np.clip(spread(m_, int(zn_.get('soft', 4))), 0, 1)
    w_ = w_ * w_ * (3 - 2 * w_)
    zc_ = zc_ + (np.array(zn_['color'], float) - zc_) * w_[:, None]
    zw_ = np.maximum(zw_, w_)
    if zn_.get('over'):
        zover_ = np.maximum(zover_, w_)
    print('zone %s: %d points (%d softened in)' % (zn_.get('name', '?'), int(m_.sum()), int(((w_ > 0.02) & ~m_).sum())))
mo_ = spec.get('mouth')
if mo_:
    from mathutils.bvhtree import BVHTree as _BVm

    bvm_ = _BVm.FromPolygons([tuple(v) for v in P], [list(p_.vertices) for p_ in me.polygons], all_triangles=False)

    def cast_(o_, d_):
        h_ = bvm_.ray_cast(Vector(o_), Vector(d_), 2.0)
        return np.array(h_[0]) if h_[0] is not None else None

    pts_ = [np.array(bvm_.find_nearest(Vector(q))[0]) for q in mo_.get('points', [])]
    pts_ += [q for q in (cast_((a_[0], -1.0, a_[1]), (0, 1, 0)) for a_ in mo_.get('front', [])) if q is not None]
    pts_ += [q for q in (cast_((1.0, a_[0], a_[1]), (-1, 0, 0)) for a_ in mo_.get('side', [])) if q is not None]
    lines_ = [pts_] + ([[q * np.array([-1, 1, 1]) for q in pts_]] if any(q[0] > 1e-4 for q in pts_) else [])
    dm_ = np.full(nV, 1e9)
    for ln_ in lines_:
        for a_, b_ in zip(ln_[:-1], ln_[1:]):
            ab_ = b_ - a_
            t_ = np.clip(((P - a_) @ ab_) / max(ab_ @ ab_, 1e-12), 0, 1)
            dm_ = np.minimum(dm_, np.linalg.norm(P - (a_ + t_[:, None] * ab_), axis=1))
    mw_ = float(mo_.get('w', 0.0035))
    fm_ = np.clip(1 - dm_ / mw_, 0, 1)
    fm_ = fm_ * fm_ * (3 - 2 * fm_)
    P = P - NV_ * (float(mo_.get('depth', 0.002)) * fm_)[:, None]
    me.vertices.foreach_set('co', P.ravel())
    me.update()
    ra_ = me.attributes.get('rest')
    if ra_ is not None:
        ra_.data.foreach_set('vector', P.ravel())
    x, y, z = P[:, 0], P[:, 1], P[:, 2]
    zc_ = zc_ + (np.array(mo_.get('color', [70, 40, 36]), float) - zc_) * fm_[:, None]
    zw_ = np.maximum(zw_, fm_)
    zover_ = np.maximum(zover_, fm_)
    print(
        'mouth: %d points on a %.1f cm line, pressed %.1f mm'
        % (
            int((fm_ > 0.05).sum()),
            100 * sum(np.linalg.norm(b_ - a_) for a_, b_ in zip(pts_[:-1], pts_[1:])),
            1000 * float(mo_.get('depth', 0.002)),
        )
    )
    ma_ = me.attributes.get('bare_mouth') or me.attributes.new('bare_mouth', 'FLOAT', 'POINT')
    ma_.data.foreach_set('value', fm_)
det = det * (1 - zover_)
body['bare_fur'] = [float(c) for c in fur]
body['bare_zones'] = ','.join(z_.get('name', '?') for z_ in spec.get('zones', []))


bvh_head = _BV.FromPolygons([tuple(v) for v in P], [list(p_.vertices) for p_ in me.polygons], all_triangles=False)
ears = []
for e in spec.get('ears', []):
    ears.append(e)
    if e['base'][0] > 0:
        ears.append(dict(e, base=[-e['base'][0]] + e['base'][1:], tip=[-e['tip'][0]] + e['tip'][1:]))
inner_cols = []
for e in ears:
    B, T = Vector(e['base']), Vector(e['tip'])
    pth_ = [Vector(q) for q in e['path']] if e.get('path') else [B, T]
    if e.get('path') and e['base'][0] < 0 < e['path'][0][0]:
        pth_ = [Vector((-q.x, q.y, q.z)) for q in pth_]
    B, T = pth_[0], pth_[-1]
    cl_ = np.cumsum([0.0] + [(pth_[i + 1] - pth_[i]).length for i in range(len(pth_) - 1)])
    cl_ /= cl_[-1]

    def at_(s):
        i_ = int(min(np.searchsorted(cl_, s, side='right') - 1, len(pth_) - 2))
        f_ = (s - cl_[i_]) / max(cl_[i_ + 1] - cl_[i_], 1e-9)
        return pth_[i_].lerp(pth_[i_ + 1], f_), (pth_[i_ + 1] - pth_[i_]).normalized()

    def frame_(ax):
        ey = Vector((0, 1, 0))
        ex = ax.cross(ey).normalized()
        ey = ex.cross(ax).normalized()
        if ey.y < 0:
            ey = -ey
        if e.get(
            'turn'
        ):
            out_ = Vector((1.0 if B.x > 0 else -1.0, 0, 0))
            fw_ = Vector((0, 1.0, 0))
            ex = (fw_ - ax * fw_.dot(ax)).normalized()
            ey = (out_ - ax * out_.dot(ax) - ex * out_.dot(ex)).normalized()
        return ex, ey

    ax = at_(0.0)[1]
    ex, ey = frame_(ax)
    prof_ = e.get('profile')

    def wmul_(s):
        if not prof_:
            return (1 - s) ** 0.75
        return float(np.interp(s, [q[0] for q in prof_], [q[1] for q in prof_]))

    NR, NS = 24, (int(e.get('rings', 14)))
    bm = bmesh.new()
    rings = []
    inn = []
    sink = float(e.get('sink', 0.03))
    NB = 3
    for i in range(-NB, NS):
        s = max(i, 0) / NS
        if i >= 0:
            c_, axs_ = at_(s)
            ex, ey = frame_(axs_)
            tw_ = math.radians(float(e.get('twist', 0))) * s * (1 if B.x > 0 else -1)
            if tw_:
                ex, ey = ex * math.cos(tw_) - ey * math.sin(tw_), ey * math.cos(tw_) + ex * math.sin(tw_)
        else:
            c_ = B - ax * (sink * -i / NB)
        flare = 1 + 0.25 * max(0.0, 1 - s / 0.2)
        wd = e['w'] * wmul_(s) * flare
        dp = (e['d'] * ((1 - s) ** 0.65 if not prof_ else min(1.0, wmul_(s))) + 0.002) * flare
        ring = []
        for j in range(NR):
            th = 2 * math.pi * j / NR
            cs, sn = math.cos(th), math.sin(th)
            cup = float(e.get('cup', 0.35))
            yo = dp * sn if sn >= 0 else dp * (0.15 - cup * cs * cs) * (-sn) ** 0.5
            ring.append(bm.verts.new(c_ + ex * (wd * cs) + ey * yo))
            inn.append(1.0 if (sn < 0 and abs(cs) < 0.8 and 0.1 < s < 0.85) else 0.0)
        rings.append(ring)
    tip = bm.verts.new(T)
    inn.append(0.0)
    for i in range(NS + NB - 1):
        for j in range(NR):
            bm.faces.new((rings[i][j], rings[i][(j + 1) % NR], rings[i + 1][(j + 1) % NR], rings[i + 1][j]))
    for j in range(NR):
        bm.faces.new((rings[-1][j], rings[-1][(j + 1) % NR], tip))
    bm.faces.new(list(reversed(rings[0])))
    bmesh.ops.recalc_face_normals(
        bm, faces=bm.faces[:]
    )
    em = bpy.data.meshes.new('ear')
    bm.to_mesh(em)
    bm.free()
    em.materials.append(me.materials[0])
    em.polygons.foreach_set('use_smooth', [True] * len(em.polygons))
    nfill = 0
    for i_, v_ in enumerate(em.vertices):
        if i_ >= NR * (NB + 7):
            break
        loc, nrm, _, dd = bvh_head.find_nearest(v_.co, 0.02)
        if loc is not None and (v_.co - loc).dot(nrm) > 0:
            v_.co = loc - nrm * 0.0008
            nfill += 1
    em.update()
    a_ = em.attributes.new('bare_inner', 'FLOAT', 'POINT')
    a_.data.foreach_set('value', inn)
    eo = bpy.data.objects.new('ear_' + ('L' if B.x > 0 else 'R'), em)
    bpy.context.scene.collection.objects.link(eo)
    eo['bone'] = 'head'
    eo['attach'] = 'grown'
    ic = e.get('inner', 'auto')
    inner_cols.append(
        np.array(ic, float) if isinstance(ic, list) else samp('front', (B.x + T.x) / 2, B.z + 0.6 * (T.z - B.z))
    )
    ears[ears.index(e)] = (e, eo)
da = me.attributes.get('bare_detail') or me.attributes.new('bare_detail', 'FLOAT', 'POINT')
da.data.foreach_set('value', det)
ca_ = me.attributes.get('bare_cover') or me.attributes.new('bare_cover', 'FLOAT', 'POINT')
ca_.data.foreach_set('value', cov.astype(float))
if 'bare_inner' not in me.attributes:
    me.attributes.new('bare_inner', 'FLOAT', 'POINT')

inner = np.median(np.array(inner_cols), axis=0) if inner_cols else fur
pm = me.materials[0]
m = pm.copy()
m.name = 'painted_bare'
nt = m.node_tree
Nd = nt.nodes
Lk = nt.links
bs = next(n for n in Nd if n.type == 'BSDF_PRINCIPLED')
lk = bs.inputs['Base Color'].links
painted = lk[0].from_socket if lk else None
lin = lambda c: (*[float((q / 255.0) ** 2.2) for q in c], 1.0)
nz = Nd.new('ShaderNodeTexNoise')
nz.inputs['Scale'].default_value = 60.0
nz.inputs['Detail'].default_value = 4.0
mr = Nd.new('ShaderNodeMapRange')
Lk.new(nz.outputs['Fac'], mr.inputs['Value'])
mr.inputs['To Min'].default_value = 0.9
mr.inputs['To Max'].default_value = 1.1
fm = Nd.new('ShaderNodeMix')
fm.data_type = 'RGBA'
fm.blend_type = 'MULTIPLY'
fm.inputs['Factor'].default_value = 1.0
fm.inputs[6].default_value = lin(fur)
Lk.new(mr.outputs[0], fm.inputs[7])
fur_out = fm.outputs[2]
pt_ = spec.get('pattern')
if pt_:
    tcn_ = Nd.new('ShaderNodeTexCoord')
    for li_, ly_ in enumerate(pt_.get('layers', [])):
        if ly_.get('kind') == 'spots':
            vn_ = Nd.new('ShaderNodeTexNoise')
            vn_.inputs['Scale'].default_value = float(ly_.get('scale', 14)) * 0.6
            Lk.new(tcn_.outputs['Object'], vn_.inputs['Vector'])
            va_ = Nd.new('ShaderNodeVectorMath')
            va_.operation = 'MULTIPLY_ADD'
            Lk.new(vn_.outputs['Color'], va_.inputs[0])
            va_.inputs[1].default_value = [float(ly_.get('distortion', 0.6)) / float(ly_.get('scale', 14))] * 3
            Lk.new(tcn_.outputs['Object'], va_.inputs[2])
            vr_ = Nd.new('ShaderNodeTexVoronoi')
            vr_.inputs['Scale'].default_value = float(ly_.get('scale', 14))
            Lk.new(va_.outputs[0], vr_.inputs['Vector'])
            r0_, r1_ = ly_.get('ring', [0.28, 0.42])
            sf_ = float(ly_.get('soft', 0.04))
            ma_ = Nd.new('ShaderNodeMapRange')
            ma_.interpolation_type = 'SMOOTHSTEP'
            Lk.new(vr_.outputs['Distance'], ma_.inputs['Value'])
            ma_.inputs['From Min'].default_value = r0_ - sf_
            ma_.inputs['From Max'].default_value = r0_ + sf_
            if r0_ <= 0:
                ma_.inputs['From Min'].default_value, ma_.inputs['From Max'].default_value = -1.0, -0.5
            mb_ = Nd.new('ShaderNodeMapRange')
            mb_.interpolation_type = 'SMOOTHSTEP'
            Lk.new(vr_.outputs['Distance'], mb_.inputs['Value'])
            mb_.inputs['From Min'].default_value = r1_ - sf_
            mb_.inputs['From Max'].default_value = r1_ + sf_
            mb_.inputs['To Min'].default_value = float(ly_.get('strength', 0.85))
            mb_.inputs['To Max'].default_value = 0.0
            mm_ = Nd.new('ShaderNodeMath')
            mm_.operation = 'MULTIPLY'
            Lk.new(ma_.outputs['Result'], mm_.inputs[0])
            Lk.new(mb_.outputs['Result'], mm_.inputs[1])
            fac_ = mm_.outputs[0]
            if ly_.get('break'):
                bn_ = Nd.new('ShaderNodeTexNoise')
                bn_.inputs['Scale'].default_value = float(ly_.get('scale', 14)) * 2.5
                Lk.new(tcn_.outputs['Object'], bn_.inputs['Vector'])
                bm_ = Nd.new('ShaderNodeMapRange')
                bm_.interpolation_type = 'SMOOTHSTEP'
                Lk.new(bn_.outputs['Fac'], bm_.inputs['Value'])
                bk_ = 0.3 + 0.4 * float(ly_['break'])
                bm_.inputs['From Min'].default_value = bk_ - 0.05
                bm_.inputs['From Max'].default_value = bk_ + 0.05
                bx_ = Nd.new('ShaderNodeMath')
                bx_.operation = 'MULTIPLY'
                Lk.new(fac_, bx_.inputs[0])
                Lk.new(bm_.outputs['Result'], bx_.inputs[1])
                fac_ = bx_.outputs[0]
        else:
            fac_ = None
        if fac_ is not None and ly_.get('except'):
            ex_ = formula(ly_['except'], {'abs': np.abs, 'np': np, 'sqrt': np.sqrt}, {'x': x, 'y': y, 'z': z})
            ew_ = np.clip(spread(ex_, int(ly_.get('except_soft', 4))), 0, 1)
            ew_ = ew_ * ew_ * (3 - 2 * ew_)
            ea_ = me.attributes.get('pat_off_%d' % li_) or me.attributes.new('pat_off_%d' % li_, 'FLOAT', 'POINT')
            ea_.data.foreach_set('value', ew_)
            en_ = Nd.new('ShaderNodeAttribute')
            en_.attribute_name = 'pat_off_%d' % li_
            ei_ = Nd.new('ShaderNodeMath')
            ei_.operation = 'SUBTRACT'
            ei_.inputs[0].default_value = 1.0
            Lk.new(en_.outputs['Fac'], ei_.inputs[1])
            em_ = Nd.new('ShaderNodeMath')
            em_.operation = 'MULTIPLY'
            Lk.new(fac_, em_.inputs[0])
            Lk.new(ei_.outputs[0], em_.inputs[1])
            fac_ = em_.outputs[0]
        if fac_ is not None:
            lm_ = Nd.new('ShaderNodeMix')
            lm_.data_type = 'RGBA'
            lm_.blend_type = 'MULTIPLY'
            lm_.inputs['Factor'].default_value = 1.0
            lm_.inputs[6].default_value = lin(ly_['color'])
            Lk.new(mr.outputs[0], lm_.inputs[7])
            mxp_ = Nd.new('ShaderNodeMix')
            mxp_.data_type = 'RGBA'
            Lk.new(fac_, mxp_.inputs['Factor'])
            Lk.new(fur_out, mxp_.inputs[6])
            Lk.new(lm_.outputs[2], mxp_.inputs[7])
            fur_out = mxp_.outputs[2]
            continue
        wv_ = Nd.new('ShaderNodeTexWave')
        wv_.wave_type = 'BANDS'
        wv_.bands_direction = ly_.get('axis', 'Y')
        Lk.new(tcn_.outputs['Object'], wv_.inputs['Vector'])
        wv_.inputs['Scale'].default_value = float(ly_.get('scale', 7))
        wv_.inputs['Distortion'].default_value = float(ly_.get('distortion', 10))
        wv_.inputs['Detail'].default_value = 3.0
        wv_.inputs['Detail Scale'].default_value = 1.5
        wv_.inputs['Phase Offset'].default_value = 1.7 * li_
        mrw_ = Nd.new('ShaderNodeMapRange')
        mrw_.interpolation_type = 'SMOOTHSTEP'
        Lk.new(wv_.outputs['Fac'], mrw_.inputs['Value'])
        c_, sf_ = float(ly_.get('cut', 0.78)), float(ly_.get('soft', 0.06))
        mrw_.inputs['From Min'].default_value = c_ - sf_
        mrw_.inputs['From Max'].default_value = c_ + sf_
        mrw_.inputs['To Max'].default_value = float(ly_.get('strength', 0.85))
        lm_ = Nd.new('ShaderNodeMix')
        lm_.data_type = 'RGBA'
        lm_.blend_type = 'MULTIPLY'
        lm_.inputs['Factor'].default_value = 1.0
        lm_.inputs[6].default_value = lin(ly_['color'])
        Lk.new(mr.outputs[0], lm_.inputs[7])
        mxp_ = Nd.new('ShaderNodeMix')
        mxp_.data_type = 'RGBA'
        Lk.new(mrw_.outputs['Result'], mxp_.inputs['Factor'])
        Lk.new(fur_out, mxp_.inputs[6])
        Lk.new(lm_.outputs[2], mxp_.inputs[7])
        fur_out = mxp_.outputs[2]
    print('pattern: %d layers over the fur' % len(pt_.get('layers', [])))
ia = Nd.new('ShaderNodeAttribute')
ia.attribute_name = 'bare_inner'
im_ = Nd.new('ShaderNodeMix')
im_.data_type = 'RGBA'
Lk.new(ia.outputs['Fac'], im_.inputs['Factor'])
Lk.new(fur_out, im_.inputs[6])
im_.inputs[7].default_value = lin(inner)
res = im_.outputs[2]
if zw_.max() > 0:
    zca_ = me.attributes.get('bare_zone_col') or me.attributes.new('bare_zone_col', 'FLOAT_COLOR', 'POINT')
    zca_.data.foreach_set('color', np.concatenate([(zc_ / 255.0) ** 2.2, np.ones((nV, 1))], 1).ravel())
    zwa_ = me.attributes.get('bare_zone') or me.attributes.new('bare_zone', 'FLOAT', 'POINT')
    zwa_.data.foreach_set('value', zw_)
    zcn_ = Nd.new('ShaderNodeAttribute')
    zcn_.attribute_name = 'bare_zone_col'
    zwn_ = Nd.new('ShaderNodeAttribute')
    zwn_.attribute_name = 'bare_zone'
    zm_ = Nd.new('ShaderNodeMix')
    zm_.data_type = 'RGBA'
    zm_.blend_type = 'MULTIPLY'
    zm_.inputs['Factor'].default_value = 1.0
    Lk.new(zcn_.outputs['Color'], zm_.inputs[6])
    Lk.new(mr.outputs[0], zm_.inputs[7])
    zx_ = Nd.new('ShaderNodeMix')
    zx_.data_type = 'RGBA'
    Lk.new(zwn_.outputs['Fac'], zx_.inputs['Factor'])
    Lk.new(res, zx_.inputs[6])
    Lk.new(zm_.outputs[2], zx_.inputs[7])
    res = zx_.outputs[2]
if painted is not None and spec.get('face_front', True):
    fi = bpy.data.images.load(os.path.abspath(os.path.join(cd, 'front.png')))
    ft = Nd.new('ShaderNodeTexImage')
    ft.image = fi
    ft.extension = 'EXTEND'
    ft.interpolation = 'Cubic'
    fw = IM['front'].shape[1]
    fa = me.attributes.get('face_at') or me.attributes.new('face_at', 'FLOAT_VECTOR', 'POINT')
    fa.data.foreach_set('vector', P_in.ravel())
    pa_ = Nd.new('ShaderNodeAttribute')
    pa_.attribute_name = 'face_at'
    sp_x = Nd.new('ShaderNodeSeparateXYZ')
    Lk.new(pa_.outputs['Vector'], sp_x.inputs[0])

    def mth(op, a, b):
        n_ = Nd.new('ShaderNodeMath')
        n_.operation = op
        for i_, v_ in enumerate((a, b)):
            if isinstance(v_, (int, float)):
                n_.inputs[i_].default_value = v_
            else:
                Lk.new(v_, n_.inputs[i_])
        return n_.outputs[0]

    cx_ = Nd.new('ShaderNodeCombineXYZ')
    Lk.new(mth('ADD', mth('MULTIPLY', sp_x.outputs[0], VIEW['front'][0] / fw), VIEW['front'][1] / fw), cx_.inputs[0])
    Lk.new(mth('DIVIDE', sp_x.outputs[2], H), cx_.inputs[1])
    Lk.new(cx_.outputs[0], ft.inputs[0])
    painted = ft.outputs['Color']
if painted is not None:
    at = Nd.new('ShaderNodeAttribute')
    at.attribute_name = 'bare_detail'
    mx = Nd.new('ShaderNodeMix')
    mx.data_type = 'RGBA'
    Lk.new(at.outputs['Fac'], mx.inputs['Factor'])
    Lk.new(res, mx.inputs[6])
    Lk.new(painted, mx.inputs[7])
    res = mx.outputs[2]
for sock in ('Base Color', 'Emission Color'):
    if sock in bs.inputs:
        for l_ in list(bs.inputs[sock].links):
            Lk.remove(l_)
        Lk.new(res, bs.inputs[sock])
for i in range(len(me.materials)):
    me.materials[i] = m
for _, eo in ears:
    eo.data.materials[0] = m
tail = bpy.data.objects.get('tail')
if tail is not None and spec.get('tail', True):
    for i in range(len(tail.data.materials)):
        tail.data.materials[i] = m


def tipped_(o_, t_, tc_):
    a_ = o_.data.attributes.get('tip_t') or o_.data.attributes.new('tip_t', 'FLOAT', 'POINT')
    a_.data.foreach_set('value', [float(v) for v in t_])
    mt_ = m.copy()
    mt_.name = m.name + '_' + o_.name
    nd_ = mt_.node_tree.nodes
    lk_ = mt_.node_tree.links
    bs_ = next(n_ for n_ in nd_ if n_.type == 'BSDF_PRINCIPLED')
    src_ = bs_.inputs['Base Color'].links[0].from_socket
    at_ = nd_.new('ShaderNodeAttribute')
    at_.attribute_name = 'tip_t'
    mr_ = nd_.new('ShaderNodeMapRange')
    mr_.interpolation_type = 'SMOOTHSTEP'
    lk_.new(at_.outputs['Fac'], mr_.inputs['Value'])
    f0_ = float(tc_.get('from', 0.72))
    sf_ = float(tc_.get('soft', 0.08))
    mr_.inputs['From Min'].default_value = f0_ - sf_
    mr_.inputs['From Max'].default_value = f0_ + sf_
    mx_ = nd_.new('ShaderNodeMix')
    mx_.data_type = 'RGBA'
    lk_.new(mr_.outputs['Result'], mx_.inputs['Factor'])
    lk_.new(src_, mx_.inputs[6])
    mx_.inputs[7].default_value = (*[(c / 255.0) ** 2.2 for c in tc_['color']], 1.0)
    for sock in ('Base Color', 'Emission Color'):
        if sock in bs_.inputs:
            for l_ in list(bs_.inputs[sock].links):
                lk_.remove(l_)
            lk_.new(mx_.outputs[2], bs_.inputs[sock])
    for i in range(len(o_.data.materials)):
        o_.data.materials[i] = mt_


tip_ = spec.get('tip', {})
if tail is not None and tip_.get('tail'):
    tq_ = np.array([v.co[:] for v in tail.data.vertices])
    _bv = _BV.FromPolygons([tuple(v) for v in P], [list(p_.vertices) for p_ in me.polygons], all_triangles=False)
    r0_ = tq_[int(np.argmin([_bv.find_nearest(Vector(q))[3] for q in tq_]))]
    dd_ = np.linalg.norm(tq_ - r0_, axis=1)
    tipped_(tail, dd_ / max(dd_.max(), 1e-6), tip_['tail'])
    print('tip: the tail from %.0f%% along' % (100 * float(tip_['tail'].get('from', 0.72))))
if tip_.get('ears'):
    for e_, eo_ in ears:
        B_, T_ = np.array(e_['base']), np.array(e_['tip'])
        ax_ = T_ - B_
        q_ = np.array([v.co[:] for v in eo_.data.vertices])
        tipped_(eo_, np.clip((q_ - B_) @ ax_ / (ax_ @ ax_), 0, 1), tip_['ears'])
    print('tip: %d ears' % len(ears))

tight = spec.get('tight', {})
if tight:
    from mathutils.bvhtree import BVHTree as _BVH

    bvh0 = _BVH.FromPolygons([tuple(v) for v in P], [list(p_.vertices) for p_ in me.polygons], all_triangles=False)
    allp = [o for o in bpy.data.objects if o.type == 'MESH' and o.name.startswith('part_')]
    pts_, lab_ = [], []
    for k_, o in enumerate(allp):
        for v in o.data.vertices:
            pts_.append(v.co.copy())
            lab_.append(k_)
    kd2 = kdtree.KDTree(len(pts_))
    for i, c in enumerate(pts_):
        kd2.insert(c, i)
    kd2.balance()
    hits_ = [kd2.find(Vector(p)) for p in P]
    nl = np.array([lab_[h[1]] for h in hits_])
    nd = np.array([h[2] for h in hits_])
    hin_ = [kd2.find(Vector(p)) for p in P_in]
    ndi_ = np.array([h[2] for h in hin_])
    nli_ = np.array([lab_[h[1]] for h in hin_])
    tk_ = ndi_ < nd
    nl = np.where(tk_, nli_, nl)
    nd = np.minimum(nd, ndi_)
    Nb0 = np.zeros(nV * 3)
    me.vertex_normals.foreach_get('vector', Nb0)
    Nb0 = Nb0.reshape(-1, 3)
    battr = {a: getv(a) for a in ('paint_at', 'paint_n') if me.attributes.get(a) is not None}
    for nm, tk in tight.items():
        o = bpy.data.objects.get('part_' + nm)
        if o is None:
            continue
        k_ = allp.index(o)
        lift = float(tk.get('lift', 0.005))
        ins = (nl == k_) & (nd < cov_d)
        ins = (spread(ins, int(tk.get('grow', 6))) > 1e-3) & cov
        if 'neck_v' in tk:
            zb_, sl_ = tk['neck_v']
            vcut = (P[:, 2] > zb_ + sl_ * np.abs(P[:, 0])) & (P[:, 1] < 0.02) & (P[:, 2] < zb_ + 0.25)
            ins &= ~vcut
            cov[vcut & (nl == k_)] = False
        keep = [f for f in me.polygons if all(ins[v] for v in f.vertices)]
        used = sorted({v for f in keep for v in f.vertices})
        ix = {v: i for i, v in enumerate(used)}
        lv_ = np.full(len(used), lift)
        if 'hip_lift' in tk:
            hx_, hr_ = float(tk['hip_lift'][0]), float(tk['hip_lift'][1])
            Pu_ = P[used]
            for sd_ in 'LR':
                jt_ = JS_.get('thigh.' + sd_)
                if not jt_:
                    continue
                H_ = np.array(jt_[0], float)
                d_ = np.linalg.norm(Pu_ - H_, axis=1)
                u_ = np.clip(1 - d_ / hr_, 0, 1)
                u_ = u_ * u_ * (3 - 2 * u_) * (np.abs(Pu_[:, 0]) > abs(H_[0]) - 0.02)
                lv_ = np.maximum(lv_, lift + hx_ * u_)
        V_ = np.array([P[v] + Nb0[v] * lv_[i] for i, v in enumerate(used)])
        F_ = [[ix[v] for v in f.vertices] for f in keep]
        ec = {}
        for f in F_:
            for a_, b_ in zip(f, f[1:] + f[:1]):
                kk = (min(a_, b_), max(a_, b_))
                ec[kk] = ec.get(kk, 0) + 1
        be = np.array([kk for kk, c_ in ec.items() if c_ == 1])
        if len(be):
            for _ in range(int(tk.get('edge_smooth', 20))):
                acc = np.zeros_like(V_)
                cnt = np.zeros(len(V_))
                np.add.at(acc, be[:, 0], V_[be[:, 1]])
                np.add.at(acc, be[:, 1], V_[be[:, 0]])
                np.add.at(cnt, be[:, 0], 1)
                np.add.at(cnt, be[:, 1], 1)
                m_ = cnt > 0
                V_[m_] = 0.5 * V_[m_] + 0.5 * acc[m_] / cnt[m_, None]
            for i_ in np.unique(be.ravel()):
                loc, nrm, _, _ = bvh0.find_nearest(Vector(V_[i_]))
                if loc is not None:
                    V_[i_] = np.array(loc) + np.array(nrm) * lv_[i_]
        nm_ = bpy.data.meshes.new(nm)
        nm_.from_pydata([tuple(v) for v in V_], [], F_)
        nm_.update()
        for a, arr in battr.items():
            at_ = nm_.attributes.new(a, 'FLOAT_VECTOR', 'POINT')
            at_.data.foreach_set('vector', arr[used].ravel())
        for a, arr in (('rest', V_), ('restn', Nb0[used])):
            at_ = nm_.attributes.new(a, 'FLOAT_VECTOR', 'POINT')
            at_.data.foreach_set('vector', np.asarray(arr).ravel())
        for mt_ in o.data.materials:
            nm_.materials.append(mt_)
        old_ = o.data
        o.data = nm_
        bpy.data.meshes.remove(old_)
        sd_ = o.modifiers.new('thick', 'SOLIDIFY')
        sd_.thickness = float(tk.get('thick', 0.003))
        sd_.offset = 1.0
        bpy.ops.object.select_all(action='DESELECT')
        o.select_set(True)
        bpy.context.view_layer.objects.active = o
        bpy.ops.object.modifier_apply(modifier='thick')
        bpy.ops.object.shade_smooth()
        o['tight'] = True
        print('tight %s: rebuilt on the body, %d faces, %.1f mm off the skin' % (nm, len(keep), lift * 1000))

ca_.data.foreach_set('value', cov.astype(float))


def lin_(c):
    return (*[float((q / 255.0) ** 2.2) for q in c], 1.0)


def shell_piece(name, ins, lift, thick, color, rough, es=20, metal=0.0):
    """a piece built on the body's own surface where `ins` is true: lifted `lift`, its edge smoothed, `thick` thick"""
    from mathutils.bvhtree import BVHTree as _B

    Nb_ = np.zeros(nV * 3)
    me.vertex_normals.foreach_get('vector', Nb_)
    Nb_ = Nb_.reshape(-1, 3)
    keep = [f for f in me.polygons if all(ins[v] for v in f.vertices)]
    bv_ = _B.FromPolygons([tuple(v) for v in P], [list(p_.vertices) for p_ in keep], all_triangles=False)
    used = sorted({v for f in keep for v in f.vertices})
    ix = {v: i for i, v in enumerate(used)}
    lv_ = np.broadcast_to(np.asarray(lift, float), (nV,))
    V_ = np.array([P[v] + Nb_[v] * lv_[v] for v in used])
    F_ = [[ix[v] for v in f.vertices] for f in keep]
    ec = {}
    for f in F_:
        for a_, b_ in zip(f, f[1:] + f[:1]):
            kk = (min(a_, b_), max(a_, b_))
            ec[kk] = ec.get(kk, 0) + 1
    be = np.array([kk for kk, c_ in ec.items() if c_ == 1])
    if len(be):
        for _ in range(es):
            acc = np.zeros_like(V_)
            cnt = np.zeros(len(V_))
            np.add.at(acc, be[:, 0], V_[be[:, 1]])
            np.add.at(acc, be[:, 1], V_[be[:, 0]])
            np.add.at(cnt, be[:, 0], 1)
            np.add.at(cnt, be[:, 1], 1)
            m_ = cnt > 0
            V_[m_] = 0.5 * V_[m_] + 0.5 * acc[m_] / cnt[m_, None]
        ae_ = np.array([kk for kk in ec])
        bset = np.zeros(len(V_), bool)
        bset[np.unique(be.ravel())] = True
        ring = bset.copy()
        for _ in range(4):
            nx_ = ring.copy()
            nx_[ae_[:, 0][ring[ae_[:, 1]]]] = True
            nx_[ae_[:, 1][ring[ae_[:, 0]]]] = True
            ring = nx_
        inner_ = ring & ~bset
        for _ in range(es):
            acc = np.zeros_like(V_)
            cnt = np.zeros(len(V_))
            np.add.at(acc, ae_[:, 0], V_[ae_[:, 1]])
            np.add.at(acc, ae_[:, 1], V_[ae_[:, 0]])
            np.add.at(cnt, ae_[:, 0], 1)
            np.add.at(cnt, ae_[:, 1], 1)
            V_[inner_] = 0.5 * V_[inner_] + 0.5 * acc[inner_] / cnt[inner_, None]
        for i_ in np.nonzero(ring)[0]:
            loc, nrm, _, _ = bv_.find_nearest(Vector(V_[i_]))
            if loc is not None:
                V_[i_] = np.array(loc) + np.array(nrm) * lv_[used[i_]]
    pm = bpy.data.meshes.new(name)
    pm.from_pydata([tuple(v) for v in V_], [], F_)
    pm.update()
    for a, arr in (('rest', V_), ('restn', Nb_[used])):
        at_ = pm.attributes.new(a, 'FLOAT_VECTOR', 'POINT')
        at_.data.foreach_set('vector', np.asarray(arr).ravel())
    ob = bpy.data.objects.new('part_' + name, pm)
    bpy.context.scene.collection.objects.link(ob)
    sd_ = ob.modifiers.new('thick', 'SOLIDIFY')
    sd_.thickness = thick
    sd_.offset = 1.0
    bpy.ops.object.select_all(action='DESELECT')
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.modifier_apply(modifier='thick')
    bpy.ops.object.shade_smooth()
    mt = bpy.data.materials.new(name)
    pb_ = mt.node_tree.nodes['Principled BSDF']
    pb_.inputs['Base Color'].default_value = lin_(color)
    pb_.inputs['Roughness'].default_value = rough
    pb_.inputs['Metallic'].default_value = metal
    pm.materials.append(mt)
    ob['tight'] = True
    return ob, len(keep)


x_, y_, z_ = P[:, 0], P[:, 1], P[:, 2]
for bd in spec.get('bands', []):
    zlo, zhi = bd['z']
    pd_, phw = bd.get('point', [0, 1])
    lo = zlo - pd_ * np.clip(1 - np.abs(x_) / phw, 0, 1) * (y_ < 0.02)
    ins = (z_ > lo) & (z_ < zhi) & (np.abs(x_) < float(bd.get('maxx', 0.2)))
    if bd.get('open'):
        ov_ = bd.get('open_v')
        hw_ = np.maximum(float(bd['open']), (z_ - ov_[0]) / ov_[1]) if ov_ else float(bd['open'])
        ins &= ~((y_ < 0) & (np.abs(x_) < hw_))
    lf_ = float(bd.get('lift', 0.01))
    if bd.get('flare'):
        lf_ = lf_ + float(bd['flare']) * np.clip((z_ - zlo) / max(zhi - zlo, 1e-3), 0, 1) ** 1.5
    ob, nf = shell_piece(
        bd['name'],
        ins,
        lf_,
        float(bd.get('thick', 0.004)),
        bd.get('color', [50, 40, 45]),
        float(bd.get('rough', 0.5)),
        es=int(bd.get('edge_smooth', 20)),
    )
    cov |= ins & (spread((~ins).astype(float), 3) < 1e-3)
    print('band %s: %d faces round the trunk, z %.2f to %.2f' % (bd['name'], nf, zlo, zhi))
ca_.data.foreach_set('value', cov.astype(float))

for bk in spec.get('buckles', []):
    bo = bpy.data.objects.get('part_' + bk['on'])
    if bo is None:
        continue
    from mathutils.bvhtree import BVHTree as _B

    bb_ = _B.FromPolygons([tuple(v.co) for v in bo.data.vertices], [tuple(p_.vertices) for p_ in bo.data.polygons])
    bx, bz = bk['at']
    w_, h_ = bk['size']
    t_ = float(bk.get('bar', 0.0045))
    hit = None
    o_ = Vector((bx, 0.05, bz))
    for _ in range(6):
        h0 = bb_.ray_cast(o_, Vector((0, -1, 0)), 0.3)
        if h0[0] is None:
            break
        hit = h0[0]
        o_ = h0[0] + Vector((0, -1e-4, 0))
    if hit is None:
        continue
    yb = hit.y - t_ / 2 - 0.0015
    bmb = bmesh.new()

    def box(cx, cz, sx, sz):
        r_ = bmesh.ops.create_cube(bmb, size=1.0)
        bmesh.ops.scale(bmb, vec=(sx, t_, sz), verts=r_['verts'])
        bmesh.ops.translate(bmb, vec=(cx, yb, cz), verts=r_['verts'])

    x0 = bx - w_ / 2 + t_ / 2
    box(x0, bz, t_, h_)
    for zz, ww in ((bz + h_ / 2 - t_ / 2, w_), (bz, w_ * 0.8), (bz - h_ / 2 + t_ / 2, w_)):
        box(bx - w_ / 2 + ww / 2, zz, ww, t_)
    bmesh.ops.bevel(bmb, geom=bmb.edges[:], offset=t_ * 0.25, segments=2, affect='EDGES')
    pm = bpy.data.meshes.new(bk['name'])
    bmb.to_mesh(pm)
    bmb.free()
    ob = bpy.data.objects.new('part_' + bk['name'], pm)
    bpy.context.scene.collection.objects.link(ob)
    ob['attach'] = 'on'
    ob['tight'] = True
    mt = bpy.data.materials.new(bk['name'])
    pb_ = mt.node_tree.nodes['Principled BSDF']
    pb_.inputs['Base Color'].default_value = lin_(bk.get('color', [150, 140, 140]))
    pb_.inputs['Metallic'].default_value = 1.0
    pb_.inputs['Roughness'].default_value = 0.3
    pm.materials.append(mt)
    print('buckle %s: on %s at x %.2f z %.2f' % (bk['name'], bk['on'], bx, bz))

for nm, (zf_, zb_) in spec.get('crop', {}).items():
    o = bpy.data.objects.get('part_' + nm)
    if o is None:
        continue
    bm2 = bmesh.new()
    bm2.from_mesh(o.data)
    bm2.verts.ensure_lookup_table()
    cut = [v for v in bm2.verts if v.co.z < zf_ + (zb_ - zf_) * min(1.0, max(0.0, (v.co.y + 0.05) / 0.15))]
    bmesh.ops.delete(bm2, geom=cut, context='VERTS')
    bm2.to_mesh(o.data)
    bm2.free()
    o.data.update()
    print('crop %s: %d points below its hem taken off' % (nm, len(cut)))
for nm, (hw_, zt_) in spec.get('open', {}).items():
    o = bpy.data.objects.get('part_' + nm)
    if o is None:
        continue
    bm2 = bmesh.new()
    bm2.from_mesh(o.data)
    bm2.verts.ensure_lookup_table()
    cut = [v for v in bm2.verts if v.co.y < 0 and abs(v.co.x) < hw_ and v.co.z < zt_]
    bmesh.ops.delete(bm2, geom=cut, context='VERTS')
    bm2.to_mesh(o.data)
    bm2.free()
    o.data.update()
    print('open %s: %d points of its front taken off' % (nm, len(cut)))
    lp = spec.get('lapels')
    if lp:
        z0_, z1_, lw_ = float(lp['from']), float(lp['to']), float(lp['w'])
        tz = np.clip((P[:, 2] - z0_) / (z1_ - z0_), 0, 1)
        xo_ = hw_ + 0.012 + lw_ * tz
        if lp.get(
            'notch'
        ):
            zn_, nd_, nh_ = [float(v) for v in lp['notch']]
            xo_ = xo_ - nd_ * np.clip(1 - np.abs(P[:, 2] - zn_) / nh_, 0, 1)
        ins = (
            (P[:, 1] < -0.02)
            & (P[:, 2] > z0_)
            & (P[:, 2] < z1_)
            & (np.abs(P[:, 0]) > hw_ - 0.004)
            & (np.abs(P[:, 0]) < xo_)
        )
        ob, nf = shell_piece(
            'lapels',
            ins,
            float(lp.get('lift', 0.022)),
            float(lp.get('thick', 0.003)),
            lp.get('color', [70, 58, 62]),
            0.55,
            es=8,
        )
        print('lapels: %d faces' % nf)

hs_ = float(spec.get('hand_scale', 1.0))
hin_ = float(spec.get('hand_inflate', 0.0))
hd_ = float(spec.get('hand_depth', 1.0))
for o in (
    [o for o in bpy.data.objects if o.type == 'MESH' and o.name.startswith('hand_')]
    if (not math.isclose(hs_, 1.0) or hin_ or not math.isclose(hd_, 1.0))
    else []
):
    n_ = len(o.data.vertices)
    Q = np.zeros(n_ * 3)
    o.data.vertices.foreach_get('co', Q)
    Q = Q.reshape(-1, 3)
    if not math.isclose(hd_, 1.0):
        c0 = Q.mean(0)
        U, S_, Vt = np.linalg.svd(Q - c0, full_matrices=False)
        nx_ = Vt[2]
        Q = Q + np.outer((Q - c0) @ nx_, nx_) * (hd_ - 1)
    if not math.isclose(hs_, 1.0):
        c0 = Q.mean(0)
        U, S_, Vt = np.linalg.svd(Q - c0, full_matrices=False)
        ax0 = Vt[0]
        rel = Q - c0
        along = rel @ ax0
        Q = c0 + np.outer(along, ax0) + (rel - np.outer(along, ax0)) * hs_
    if hin_:
        Nh = np.zeros(n_ * 3)
        o.data.vertex_normals.foreach_get('vector', Nh)
        Q = Q + Nh.reshape(-1, 3) * hin_
    Eh = np.zeros(len(o.data.edges) * 2, int)
    o.data.edges.foreach_get('vertices', Eh)
    Eh = Eh.reshape(-1, 2)
    dgh = np.maximum(np.bincount(Eh.ravel(), minlength=n_), 1).astype(float)
    for _ in range(int(spec.get('hand_smooth', 2))):
        for lam in (0.5, -0.53):
            acc = np.zeros_like(Q)
            np.add.at(acc, Eh[:, 0], Q[Eh[:, 1]])
            np.add.at(acc, Eh[:, 1], Q[Eh[:, 0]])
            Q = Q + lam * (acc / dgh[:, None] - Q)
    o.data.vertices.foreach_set('co', Q.ravel())
    o.data.update()
    print('%s: %.2f times as full across, %.2f as thick, grown %.1f mm' % (o.name, hs_, hd_, 1000 * hin_))
wb_ = float(spec.get('wrist_blend', 0.0))
if wb_ > 0:
    from mathutils.bvhtree import BVHTree as _BVw

    bvw_ = _BVw.FromPolygons([tuple(v) for v in P], [list(p_.vertices) for p_ in me.polygons], all_triangles=False)
    for o in [o for o in bpy.data.objects if o.type == 'MESH' and o.name.startswith('hand_')]:
        n_ = len(o.data.vertices)
        Q = np.zeros(n_ * 3)
        o.data.vertices.foreach_get('co', Q)
        Q = Q.reshape(-1, 3)
        c0 = Q.mean(0)
        ax0 = np.linalg.svd(Q - c0, full_matrices=False)[2][0]
        if ax0[2] < 0:
            ax0 = -ax0
        al_ = (Q - c0) @ ax0
        top_ = al_.max()
        nmv_ = 0
        for i in np.nonzero(al_ > top_ - wb_)[0]:
            loc, nrm, _, dd = bvw_.find_nearest(Vector(Q[i]), 0.02)
            if loc is None or (Vector(Q[i]) - loc).dot(nrm) <= 0:
                continue
            u_ = 1 - (top_ - al_[i]) / wb_
            u_ = u_ * u_ * (3 - 2 * u_)
            Q[i] = Q[i] + (np.array(loc - nrm * 0.0008) - Q[i]) * u_
            nmv_ += 1
        sd_ = o.name[-1]
        jf_ = JS_.get('forearm.' + sd_)
        if jf_:
            h_, t_ = np.array(jf_[0], float), np.array(jf_[1], float)
            ax_ = (t_ - h_) / np.linalg.norm(t_ - h_)

            def prof(X):
                sv = (X - t_) @ ax_
                rv = X - t_ - np.outer(sv, ax_)
                return sv, rv, np.linalg.norm(rv, axis=1)

            sb_, _, rb_ = prof(P)
            sh_, rh_, nh_ = prof(Q)
            mb_ = (np.abs(sb_ + 0.02) < 0.005) & (rb_ < 0.06)
            mh_ = (np.abs(sh_ - 0.03) < 0.005) & (nh_ < 0.06)
            if not (mb_.sum() > 4 and mh_.sum() > 4):
                print('%s: no wrist to fill (%d forearm, %d palm points)' % (o.name, mb_.sum(), mh_.sum()))
            else:
                r0_, r1_ = float(np.median(rb_[mb_])), float(np.median(nh_[mh_]))
                ks_ = np.arange(-0.03, 0.0451, 0.0025)
                fs_ = np.ones(len(ks_))
                for n2_, k_ in enumerate(ks_):
                    m_ = (np.abs(sh_ - k_) < 0.004) & (nh_ < 0.06)
                    if m_.sum() < 4 or k_ < -0.02 or k_ > 0.03:
                        continue
                    want = r0_ * (1 - 0.15 * max(0.0, (k_ - 0.015) / 0.015))
                    fs_[n2_] = max(1.0, want / float(np.median(nh_[m_])))
                for _ in range(4):
                    fs_[1:-1] = 0.25 * fs_[:-2] + 0.5 * fs_[1:-1] + 0.25 * fs_[2:]
                fv_ = np.interp(sh_, ks_, fs_, left=1.0, right=1.0)
                Q = Q + rh_ * (fv_ - 1)[:, None]
                ng_ = int((fv_ > 1.001).sum())
                print(
                    '%s: the wrist filled from %.1f to %.1f cm across, %d points' % (o.name, 200 * r0_, 200 * r1_, ng_)
                )
            wk_ = float(spec.get('wrist_tuck', 0.0))
            if wk_ > 0:
                bh_ = _BVw.FromPolygons(
                    [tuple(v) for v in Q], [list(p_.vertices) for p_ in o.data.polygons], all_triangles=False
                )
                sb_, _, rb_ = prof(P)
                nt_ = 0
                for i in np.nonzero((sb_ > -wk_) & (sb_ < 0.04) & (rb_ < 1.3 * r0_))[
                    0
                ]:
                    loc, nrm, _, dd = bh_.find_nearest(Vector(P[i]), 0.012)
                    if loc is None or (Vector(P[i]) - loc).dot(nrm) <= -0.0015:
                        continue
                    u_ = min(1.0, (sb_[i] + wk_) / wk_)
                    u_ = u_ * u_ * (3 - 2 * u_)
                    P[i] = P[i] + (np.array(loc - nrm * 0.0015) - P[i]) * u_
                    nt_ += 1
                me.vertices.foreach_set('co', P.ravel())
                me.update()
                print('%s: %d forearm points tucked under the hand' % (o.name, nt_))
        o.data.vertices.foreach_set('co', Q.ravel())
        o.data.update()
        print('%s: %d wrist points eased into the forearm' % (o.name, nmv_))

gc_ = spec.get('glove_cuff')
for o in [o for o in bpy.data.objects if o.type == 'MESH' and o.name.startswith('hand_')] if gc_ else []:
    n_ = len(o.data.vertices)
    Q = np.zeros(n_ * 3)
    o.data.vertices.foreach_get('co', Q)
    Q = Q.reshape(-1, 3)
    c0 = Q.mean(0)
    ax0 = np.linalg.svd(Q - c0, full_matrices=False)[2][0]
    if ax0[2] < 0:
        ax0 = -ax0
    al_ = (Q - c0) @ ax0
    wr_ = c0 + ax0 * al_.max()
    L_ = float(gc_.get('len', 0.08))
    g_ = float(gc_.get('gap', 0.003))
    fl_ = float(gc_.get('flare', 0.005))
    s0 = -float(gc_.get('into', 0.07))
    Sb = (P - wr_) @ ax0
    Db = np.linalg.norm((P - wr_) - np.outer(Sb, ax0), axis=1)
    Sh = al_ - al_.max()
    Dh = np.linalg.norm((Q - wr_) - np.outer(Sh, ax0), axis=1)
    jfg_ = JS_.get('forearm.' + o.name[-1])
    if jfg_:
        fh_, ft_ = np.array(jfg_[0], float), np.array(jfg_[1], float)
        axf_ = (fh_ - ft_) / np.linalg.norm(fh_ - ft_)
    ss = np.linspace(s0, L_, 16)
    rr = []
    cc = []
    aa = []
    for s1 in ss:
        ak_ = axf_ if (jfg_ and s1 >= 0) else ax0
        if jfg_ and s1 >= 0:
            Sf_ = (P - ft_) @ axf_
            Df_ = np.linalg.norm((P - ft_) - np.outer(Sf_, axf_), axis=1)
            X_ = P[(np.abs(Sf_ - s1) < 0.006) & (Df_ < 0.05)]
        else:
            X_ = Q[(np.abs(Sh - s1) < 0.006) & (Dh < 0.05)] if s1 < 0 else P[(np.abs(Sb - s1) < 0.006) & (Db < 0.045)]
        if len(X_) > 5:
            c1 = X_.mean(0)
            d1 = np.linalg.norm((X_ - c1) - np.outer((X_ - c1) @ ak_, ak_), axis=1)
            if not (jfg_ and s1 >= 0):
                c1 = c1 - ax0 * ((c1 - wr_) @ ax0 - s1)
            rr.append(float(np.percentile(d1, 97)))
            cc.append(c1)
        else:
            rr.append(rr[-1] if rr else 0.03)
            cc.append((cc[-1] if cc else wr_) + ak_ * (ss[1] - ss[0]))
        aa.append(ak_)
    rr = (
        np.convolve(np.pad(rr, 2, mode='edge'), np.ones(5) / 5, 'valid')
        + g_
        + fl_ * np.clip((ss - s0) / (L_ - s0), 0, 1) ** 2
    )
    cc = np.array(cc)
    cc = np.array([np.convolve(np.pad(cc[:, k], 2, mode='edge'), np.ones(5) / 5, 'valid') for k in range(3)]).T
    aa = np.array(aa)
    aa = np.array([np.convolve(np.pad(aa[:, k], 2, mode='edge'), np.ones(5) / 5, 'valid') for k in range(3)]).T
    ns_ = 24
    th_ = 0.002
    u0_ = np.cross(ax0, [0, 0, 1.0])
    u0_ = u0_ / (np.linalg.norm(u0_) or 1)
    bg = bmesh.new()
    gco_ = []
    gci_ = []
    for c1, r1, ak_ in zip(cc, rr, aa):
        ak_ = ak_ / np.linalg.norm(ak_)
        u_ = u0_ - ak_ * (u0_ @ ak_)
        u_ /= np.linalg.norm(u_)
        v_ = np.cross(ak_, u_)
        gco_.append(
            [
                bg.verts.new(tuple(c1 + (u_ * math.cos(t) + v_ * math.sin(t)) * (r1 + th_)))
                for t in np.linspace(0, 2 * math.pi, ns_, endpoint=False)
            ]
        )
        gci_.append(
            [
                bg.verts.new(tuple(c1 + (u_ * math.cos(t) + v_ * math.sin(t)) * r1))
                for t in np.linspace(0, 2 * math.pi, ns_, endpoint=False)
            ]
        )
    for R_ in (gco_, gci_[::-1]):
        for i in range(len(R_) - 1):
            for j in range(ns_):
                bg.faces.new((R_[i][j], R_[i + 1][j], R_[i + 1][(j + 1) % ns_], R_[i][(j + 1) % ns_]))
    for a_, b_ in ((gco_[-1], gci_[-1]), (gci_[0], gco_[0])):
        for j in range(ns_):
            bg.faces.new((a_[j], b_[j], b_[(j + 1) % ns_], a_[(j + 1) % ns_]))
    gm_ = bpy.data.meshes.new('gcuff')
    bg.to_mesh(gm_)
    bg.free()
    go_ = bpy.data.objects.new('part_gcuff_' + o.name[5:], gm_)
    bpy.context.scene.collection.objects.link(go_)
    go_['tight'] = True
    if o.get('bone'):
        go_['bone'] = o['bone']
    if o.data.materials:
        gm_.materials.append(o.data.materials[0])
    for pg in gm_.polygons:
        pg.use_smooth = True
    Vg = np.zeros(len(gm_.vertices) * 3)
    gm_.vertices.foreach_get('co', Vg)
    gm_.attributes.new('rest', 'FLOAT_VECTOR', 'POINT').data.foreach_set('vector', Vg)
    print(
        'glove cuff %s: %.1f cm long, %.1f to %.1f cm across'
        % (o.name, 100 * (L_ - s0), 200 * rr.min(), 200 * rr.max())
    )

ts_ = spec.get('tail_shape')
tl_ = bpy.data.objects.get('tail')
if ts_ and tl_ is not None:
    import heapq

    tm = tl_.data
    n_ = len(tm.vertices)
    Q = np.zeros(n_ * 3)
    tm.vertices.foreach_get('co', Q)
    Q = Q.reshape(-1, 3)
    Et = np.zeros(len(tm.edges) * 2, int)
    tm.edges.foreach_get('vertices', Et)
    Et = Et.reshape(-1, 2)
    nb_ = [[] for _ in range(n_)]
    for a_, b_ in Et:
        w_ = float(np.linalg.norm(Q[a_] - Q[b_]))
        nb_[a_].append((b_, w_))
        nb_[b_].append((a_, w_))
    dB = np.array([bvh_head.find_nearest(Vector(q))[3] for q in Q])
    src = np.nonzero(dB < np.percentile(dB, 3))[0]
    dist = np.full(n_, np.inf)
    hq = [(0.0, int(i)) for i in src]
    for i in src:
        dist[i] = 0.0
    while hq:
        d0, i = heapq.heappop(hq)
        if d0 > dist[i]:
            continue
        for j, w_ in nb_[i]:
            if d0 + w_ < dist[j]:
                dist[j] = d0 + w_
                heapq.heappush(hq, (d0 + w_, j))
    L_ = float(dist[np.isfinite(dist)].max())
    t_ = np.clip(dist / L_, 0, 1)
    nb = 60
    bi = np.minimum((t_ * nb).astype(int), nb - 1)
    C_ = np.array([Q[bi == b].mean(0) if (bi == b).any() else np.nan * np.ones(3) for b in range(nb)])
    for b in range(nb):
        if np.isnan(C_[b]).any():
            C_[b] = C_[b - 1]
    for _ in range(3):
        C_[1:-1] = 0.25 * C_[:-2] + 0.5 * C_[1:-1] + 0.25 * C_[2:]
    R0 = float(ts_.get('r', 0.028))
    gr = float(ts_.get('grow', 1.4))
    Rend = R0 * gr
    seg_ = np.linalg.norm(np.diff(C_, axis=0), axis=1)
    cum = np.concatenate([[0], np.cumsum(seg_)])
    keep_ = cum <= cum[-1] - Rend
    Cl = C_[keep_] if keep_.sum() >= 2 else C_[:2]
    cl = cum[keep_] if keep_.sum() >= 2 else cum[:2]
    fl_, fll_ = float(ts_.get('flare', 1.0)), float(ts_.get('flare_len', 0.12))

    def rad(sv):
        u_ = np.clip(1 - sv / max(fll_ * cum[-1], 1e-6), 0, 1)
        u_ = u_ * u_ * (3 - 2 * u_)
        return (
            R0 * (1 + (gr - 1) * np.clip((sv / cum[-1] - 0.1) / 0.75, 0, 1)) * (1 + (fl_ - 1) * u_)
        )

    if not math.isclose(
        fl_, 1.0
    ):
        _l0, nI_, _i0, _dd0 = bvh_head.find_nearest(Vector(Cl[0]))
        nI_ = np.array(nI_)
        dT_ = Cl[min(3, len(Cl) - 1)] - Cl[0]
        dT_ = dT_ / max(np.linalg.norm(dT_), 1e-9)
        d0_ = dT_ * np.cos(np.radians(40)) + nI_ * np.sin(np.radians(40))
        d0_ = d0_ / np.linalg.norm(d0_)
        ex_ = 3.0 * R0 * fl_
        Cl = np.vstack([Cl[0] - d0_ * ex_, Cl])
        cl = np.concatenate([[cl[0] - ex_], cl])
    A_, B_ = Cl[:-1], Cl[1:]
    AB = B_ - A_
    L2 = np.maximum((AB * AB).sum(1), 1e-12)
    newQ = Q.copy()
    for i, q in enumerate(Q):
        tt = np.clip(((q - A_) * AB).sum(1) / L2, 0, 1)
        pr = A_ + AB * tt[:, None]
        dd = np.linalg.norm(q - pr, axis=1)
        k = int(np.argmin(dd))
        sv = cl[k] + tt[k] * np.sqrt(L2[k])
        dv = q - pr[k]
        n_d = np.linalg.norm(dv)
        if n_d < 1e-9:
            continue
        rr_ = rad(sv) if not (k == len(A_) - 1 and tt[k] >= 1) else Rend
        newQ[i] = pr[k] + dv / n_d * rr_
    blend = (
        np.ones((n_, 1)) if not math.isclose(fl_, 1.0) else np.clip(t_ / 0.08, 0, 1)[:, None]
    )
    Q = Q * (1 - blend) + newQ * blend
    fil_ = float(ts_.get('fillet', 0.025)) if not math.isclose(fl_, 1.0) else 0.0
    for i in np.nonzero(t_ < (0.25 if fil_ else 0.15))[0]:
        loc, nrm, _, dd = bvh_head.find_nearest(Vector(Q[i]), fil_ or 0.015)
        if loc is None or (Vector(Q[i]) - loc).dot(nrm) <= 0:
            continue
        if not fil_:
            Q[i] = np.array(loc - nrm * 0.0008)
            continue
        u_ = 1 - dd / fil_
        Q[i] = Q[i] + (np.array(loc - nrm * 0.0008) - Q[i]) * (u_ * u_ * (3 - 2 * u_))
    tm.vertices.foreach_set('co', Q.ravel())
    tm.update()
    print('tail: %.2f m long, %.1f cm thick at the root, a %.1f cm round end' % (L_, 200 * R0, 200 * Rend))


Fb = np.zeros(sum(len(p_.vertices) for p_ in me.polygons), int)
me.polygons.foreach_get('vertices', Fb)
loops = [list(p_.vertices) for p_ in me.polygons]
bvh = BVHTree.FromPolygons([tuple(v) for v in P], loops, all_triangles=False)
gap = float(spec.get('gap', 0.004))
fitrep = []
for o in [o for o in bpy.data.objects if o.type == 'MESH' and o.name.startswith('part_') and not o.get('tight')]:
    pm_ = o.data
    n_ = len(pm_.vertices)
    Q = np.zeros(n_ * 3)
    pm_.vertices.foreach_get('co', Q)
    Q = Q.reshape(-1, 3)
    Ep = np.zeros(len(pm_.edges) * 2, int)
    pm_.edges.foreach_get('vertices', Ep)
    Ep = Ep.reshape(-1, 2)
    dg = np.bincount(Ep.ravel(), minlength=n_).astype(float)
    dg[dg == 0] = 1
    from scipy.sparse import coo_matrix as _coo
    from scipy.sparse.csgraph import connected_components as _cc

    _, lab_ = _cc(_coo((np.ones(len(Ep)), (Ep[:, 0], Ep[:, 1])), shape=(n_, n_)), directed=False)
    cnt_ = np.bincount(lab_)
    small = cnt_[lab_] < 0.02 * n_
    if small.any():
        bm2 = bmesh.new()
        bm2.from_mesh(pm_)
        bm2.verts.ensure_lookup_table()
        bmesh.ops.delete(bm2, geom=[bm2.verts[i] for i in np.nonzero(small)[0]], context='VERTS')
        bm2.to_mesh(pm_)
        bm2.free()
        pm_.update()
        print('%s: %d loose scraps taken off (%d points)' % (o.name, int((cnt_ < 0.02 * n_).sum()), int(small.sum())))
        n_ = len(pm_.vertices)
        Q = np.zeros(n_ * 3)
        pm_.vertices.foreach_get('co', Q)
        Q = Q.reshape(-1, 3)
        Ep = np.zeros(len(pm_.edges) * 2, int)
        pm_.edges.foreach_get('vertices', Ep)
        Ep = Ep.reshape(-1, 2)
        dg = np.bincount(Ep.ravel(), minlength=n_).astype(float)
        dg[dg == 0] = 1
    for _ in range(int(spec.get('cloth_smooth', 12))):
        for lam in (0.5, -0.53):
            acc = np.zeros_like(Q)
            np.add.at(acc, Ep[:, 0], Q[Ep[:, 1]])
            np.add.at(acc, Ep[:, 1], Q[Ep[:, 0]])
            Q = Q + lam * (acc / dg[:, None] - Q)
    ec_ = {}
    for p_ in pm_.polygons:
        vs_ = list(p_.vertices)
        for a_, b_ in zip(vs_, vs_[1:] + vs_[:1]):
            kk = (min(a_, b_), max(a_, b_))
            ec_[kk] = ec_.get(kk, 0) + 1
    be_ = np.array([kk for kk, c_ in ec_.items() if c_ == 1], int).reshape(-1, 2)
    if len(be_):
        for _ in range(int(spec.get('edge_smooth', 15))):
            acc = np.zeros_like(Q)
            cn_ = np.zeros(n_)
            np.add.at(acc, be_[:, 0], Q[be_[:, 1]])
            np.add.at(acc, be_[:, 1], Q[be_[:, 0]])
            np.add.at(cn_, be_[:, 0], 1)
            np.add.at(cn_, be_[:, 1], 1)
            m_ = cn_ > 0
            Q[m_] = 0.5 * Q[m_] + 0.5 * acc[m_] / cn_[m_, None]
    cap_ = float(
        spec.get('cap', {}).get(o.name[5:], 0)
    )
    gp_ = gap * (
        1 + float(spec.get('layers', {}).get(o.name[5:], 0))
    )
    moved = 0
    for _ in range(3):
        push = np.zeros((n_, 3))
        short = np.zeros(n_)
        for i, q in enumerate(Q):
            loc, nrm, _, dd = bvh.find_nearest(Vector(q), 0.15)
            if loc is None:
                continue
            sd = (Vector(q) - loc).dot(nrm)
            if sd < gp_:
                short[i] = gp_ - sd
                push[i] = np.array(nrm) * short[i]
            elif cap_ and sd > cap_:
                short[i] = sd - cap_
                push[i] = -np.array(nrm) * short[i]
        if not short.any():
            break
        moved = max(moved, int((short > 0).sum()))
        for _ in range(4):
            acc = push.copy()
            np.add.at(acc, Ep[:, 0], push[Ep[:, 1]])
            np.add.at(acc, Ep[:, 1], push[Ep[:, 0]])
            sm = acc / (dg + 1)[:, None]
            big = np.linalg.norm(push, axis=1) >= np.linalg.norm(sm, axis=1)
            push = np.where(big[:, None], push, sm)
        Q += push
    pm_.vertices.foreach_set('co', Q.ravel())
    pm_.update()
    ra_ = pm_.attributes.get('rest')
    if ra_ is not None:
        ra_.data.foreach_set('vector', Q.ravel())
    fitrep.append('%s %d' % (o.name[5:], moved))
print('fit: points moved out over the body (%s)' % ', '.join(fitrep))

for nm, cfv_ in spec.get('cuffs', {}).items():
    rc_, mx_ = float(cfv_[0]), float(cfv_[1])
    zmn_ = float(cfv_[2]) if len(cfv_) > 2 else -1e9
    bare_ = cfv_[3] if len(cfv_) > 3 else True
    o = bpy.data.objects.get('part_' + nm)
    if o is None:
        continue
    pm_ = o.data
    n_ = len(pm_.vertices)
    Q = np.zeros(n_ * 3)
    pm_.vertices.foreach_get('co', Q)
    Q = Q.reshape(-1, 3)
    ec_ = {}
    for p_ in pm_.polygons:
        vs_ = list(p_.vertices)
        for a_, b_ in zip(vs_, vs_[1:] + vs_[:1]):
            kk = (min(a_, b_), max(a_, b_))
            ec_[kk] = ec_.get(kk, 0) + 1
    bv_ = sorted({v for (a_, b_), c_ in ec_.items() if c_ == 1 for v in (a_, b_)})
    rings = []
    for sg in (-1, 1):
        ix_ = [v for v in bv_ if Q[v][0] * sg > mx_ and Q[v][2] > zmn_]
        if len(ix_) < 12 and zmn_ > -1e8:
            sd_ix = np.nonzero((Q[:, 0] * sg > mx_) & (Q[:, 2] > zmn_))[0]
            if len(sd_ix):
                zt_ = Q[sd_ix, 2].max()
                ix_ = [int(v) for v in sd_ix if Q[v, 2] > zt_ - 0.012]
        if len(ix_) < 12:
            continue
        R0_ = Q[ix_]
        c0_ = R0_.mean(0)
        _, _, V0 = np.linalg.svd(R0_ - c0_)
        e1, e2 = V0[0], V0[1]
        ang = np.arctan2((R0_ - c0_) @ e2, (R0_ - c0_) @ e1)
        rings.append([ix_[i] for i in np.argsort(ang)])
    bmc = bmesh.new()
    nseg = 10
    for ring in rings:
        R_ = Q[ring]
        k_ = max(1, len(R_) // 48)
        R_ = R_[::k_]
        for _ in range(6):
            R_ = 0.25 * np.roll(R_, 1, 0) + 0.5 * R_ + 0.25 * np.roll(R_, -1, 0)
        cen = R_.mean(0)
        U_, S_, Vt_ = np.linalg.svd(R_ - cen)
        ax = Vt_[2]
        if ax @ cen < 0:
            ax = -ax
        grid = []
        for p in R_:
            rd = p - cen
            rd -= ax * (rd @ ax)
            rd /= max(np.linalg.norm(rd), 1e-9)
            c2 = p + rd * rc_ * 0.8 - ax * rc_ * 0.6
            grid.append(
                [
                    bmc.verts.new(tuple(c2 + (rd * math.cos(t) + ax * math.sin(t)) * rc_))
                    for t in np.linspace(0, 2 * math.pi, nseg, endpoint=False)
                ]
            )
        for i in range(len(grid)):
            for j in range(nseg):
                a_, b_ = grid[i], grid[(i + 1) % len(grid)]
                bmc.faces.new((a_[j], b_[j], b_[(j + 1) % nseg], a_[(j + 1) % nseg]))
    if not rings:
        bmc.free()
    else:
        cm_ = bpy.data.meshes.new('cuffs')
        bmc.to_mesh(cm_)
        bmc.free()
        ob = bpy.data.objects.new('part_cuffs' if nm == 'jacket' else 'part_%s_cuffs' % nm, cm_)
        bpy.context.scene.collection.objects.link(ob)
        ob['tight'] = True
        bpy.ops.object.select_all(action='DESELECT')
        ob.select_set(True)
        bpy.context.view_layer.objects.active = ob
        bpy.ops.object.shade_smooth()
        cm_.materials.append(o.data.materials[0])
        Vc = np.zeros(len(cm_.vertices) * 3)
        cm_.vertices.foreach_get('co', Vc)
        at_ = cm_.attributes.new('rest', 'FLOAT_VECTOR', 'POINT')
        at_.data.foreach_set('vector', Vc)
        for ring in rings if bare_ else []:
            R_ = Q[ring]
            cen = R_.mean(0)
            _, _, Vt_ = np.linalg.svd(R_ - cen)
            ax = Vt_[2]
            if ax @ cen < 0:
                ax = -ax
            past = (
                ((P - cen) @ ax > -float(spec.get('cuff_bare', 0.025)))
                & (np.linalg.norm(P - cen, axis=1) < 0.15)
                & (P[:, 0] * np.sign(cen[0]) > mx_)
            )
            cov[past] = False
        me.attributes['bare_cover'].data.foreach_set('value', cov.astype(float))
        print('cuffs %s: %d rolled round its sleeve ends' % (nm, len(rings)))


def _outer_bvh():
    from mathutils.bvhtree import BVHTree as _B

    out = []
    for o in [body_o] + [
        o for o in bpy.data.objects if o.type == 'MESH' and o.name.startswith('part_') and not o.get('attach')
    ]:
        mw = o.matrix_world
        out.append(
            (
                o is body_o,
                _B.FromPolygons(
                    [tuple(mw @ v.co) for v in o.data.vertices],
                    [tuple(p_.vertices) for p_ in o.data.polygons],
                    all_triangles=False,
                ),
            )
        )
    return out


def _depth(trees, p):
    """how deep p is inside the body (within 5 cm) or a piece of clothing (within 12 mm); 0 when outside them all"""
    dp = 0.0
    for isb, t in trees:
        loc, nrm, _, dd = t.find_nearest(p, 0.05 if isb else 0.012)
        if loc is not None and (p - loc).dot(nrm) < 0:
            dp = max(dp, dd)
    return dp


body_o = bpy.data.objects['body']
if spec.get('settle'):
    ob_ = _outer_bvh()
    for grp in spec['settle']:
        hf_ = grp.get('from') if isinstance(grp, dict) else None
        grp = grp['props'] if isinstance(grp, dict) else grp
        objs = [bpy.data.objects.get('prop_' + g) for g in grp]
        objs = [o for o in objs if o is not None]
        if not objs:
            continue
        bo_ = bpy.data.objects.get('part_' + hf_) if hf_ else None
        if bo_ is not None:
            from mathutils import Matrix as _M

            P1 = np.array([tuple(objs[0].matrix_world @ v.co) for v in objs[0].data.vertices])
            topz = P1[:, 2].max()
            tp = P1[P1[:, 2] > topz - 0.006].mean(0)
            bz_ = np.array([tuple(bo_.matrix_world @ v.co) for v in bo_.data.vertices])
            zb_ = float(np.median(bz_[:, 2]))
            dout = Vector((tp[0], tp[1] - 0.01, 0)).normalized()
            az_ = math.atan2(dout.y, dout.x)
            bsel = bz_[np.abs(bz_[:, 2] - zb_) < 0.012]
            dd_ = (np.arctan2(bsel[:, 1] - 0.01, bsel[:, 0]) - az_ + np.pi) % (2 * np.pi) - np.pi
            bsel = bsel[np.abs(dd_) < math.radians(12)]
            if not len(bsel):
                print('settle: no %s at that side' % hf_)
                continue
            rb_ = float(((bsel[:, :2] - [0, 0.01]) @ np.array([dout.x, dout.y])).max())
            hb_ = Vector((0, 0.01, zb_)) + dout * rb_
            din_ = float(((P1[:, :2] - [0, 0.01]) @ np.array([dout.x, dout.y])).min())
            mv0 = dout * (rb_ + float(spec.get('thread', -0.003)) - din_) + Vector((0, 0, zb_ - topz + 0.008))
            for o in objs:
                for v in o.data.vertices:
                    v.co += mv0
                o.data.update()
            piv = hb_ + dout * float(spec.get('thread', -0.003))
            tan_ = Vector((-dout.y, dout.x, 0))
            R_ = lambda a: _M.Rotation(a, 3, tan_)
            sg_ = 1.0 if (R_(0.1) @ Vector((0, 0, -1))).dot(dout) > 0 else -1.0
            V0 = [v.co.copy() for v in objs[0].data.vertices]
            smp0 = V0[:: max(1, len(V0) // 600)]
            ang = 0.0
            for k_ in range(0, 46):
                a_ = sg_ * math.radians(k_)
                Rk = R_(a_)
                if max((_depth(ob_, piv + Rk @ (p - piv)) for p in smp0 if p.z < zb_ - 0.03), default=0.0) <= 0.0003:
                    ang = a_
                    break
            else:
                ang = sg_ * math.radians(45)
            Rk = R_(ang)
            low0 = min(V0, key=lambda p: p.z)
            low1 = piv + Rk @ (low0 - piv)
            for v, p in zip(objs[0].data.vertices, V0):
                v.co = piv + Rk @ (p - piv)
            objs[0].data.update()
            for o in objs[1:]:
                for v in o.data.vertices:
                    v.co += low1 - low0
                o.data.update()
            for o in objs[1:]:
                Q_ = np.array([tuple(v.co) for v in o.data.vertices])
                cq = Q_.mean(0)
                H_ = Q_[:, :2] - cq[:2]
                ev_ = np.linalg.eigh(H_.T @ H_)[1][:, -1]
                want = np.array([-dout.y, dout.x])
                if abs(ev_ @ want) < 0.97 and np.linalg.norm(H_, axis=1).max() > 0.02:
                    an_ = math.atan2(want[1], want[0]) - math.atan2(ev_[1], ev_[0])
                    R2 = _M.Rotation(an_, 3, 'Z')
                    c3 = Vector(tuple(cq))
                    for v in o.data.vertices:
                        v.co = c3 + R2 @ (v.co - c3)
                    o.data.update()
            for o in objs[1:]:
                sm2 = [v.co.copy() for v in list(o.data.vertices)[:: max(1, len(o.data.vertices) // 300)]]
                mo_ = Vector()
                for _ in range(20):
                    dp_ = max((_depth(ob_, p + mo_) for p in sm2), default=0.0)
                    if dp_ <= 0.0003:
                        break
                    mo_ += dout * (dp_ + 0.001)
                if mo_.length:
                    for v in o.data.vertices:
                        v.co += mo_
                    o.data.update()
            tr_ = float(spec.get('tie', 0.016))
            tm_ = bpy.data.meshes.new('tie')
            bt_ = bmesh.new()
            Q0 = np.array([tuple(v.co) for v in objs[0].data.vertices])
            ttop = Vector(tuple(Q0[np.argmin(np.linalg.norm(Q0 - np.array(tuple(piv)), axis=1))]))
            off_ = (ttop - piv).dot(dout)
            tr_ = max(tr_, abs(off_) / 2 + 0.01)
            cen_t = ttop - dout * (off_ / 2) + Vector((0, 0, tr_ - 0.004))
            tor_ = []
            for i in range(24):
                a_ = 2 * math.pi * i / 24
                c_ = Vector((math.cos(a_), 0, math.sin(a_))) * tr_
                tor_.append(c_)
            rings = []
            for i, c_ in enumerate(tor_):
                a_ = 2 * math.pi * i / 24
                n_ = Vector((math.cos(a_), 0, math.sin(a_)))
                rr = []
                for j in range(8):
                    b2 = 2 * math.pi * j / 8
                    rr.append(bt_.verts.new(c_ + (n_ * math.cos(b2) + Vector((0, 1, 0)) * math.sin(b2)) * 0.003))
                rings.append(rr)
            for i in range(24):
                for j in range(8):
                    bt_.faces.new(
                        (rings[i][j], rings[(i + 1) % 24][j], rings[(i + 1) % 24][(j + 1) % 8], rings[i][(j + 1) % 8])
                    )
            Rt = _M(((dout.x, -dout.y, 0), (dout.y, dout.x, 0), (0, 0, 1)))
            for v in bt_.verts:
                v.co = cen_t + Rt @ v.co
            bt_.to_mesh(tm_)
            bt_.free()
            to_ = bpy.data.objects.new('prop_%s_tie' % objs[0].name[5:], tm_)
            bpy.context.scene.collection.objects.link(to_)
            to_['bone'] = objs[0].get('bone', 'pelvis')
            tm_.materials.append(bo_.data.materials[0] if bo_.data.materials else objs[0].data.materials[0])
            to_['attach'] = 'through:' + bo_.name
            objs[0]['attach'] = 'hang:' + to_.name
            for a_, b_ in zip(objs, objs[1:]):
                b_['attach'] = 'hang:' + a_.name
            print(
                'settle %s: tied to %s, turned %.0f deg out to lie on the hip'
                % ('+'.join(o.name[5:] for o in objs), hf_, abs(math.degrees(ang)))
            )
            continue
        pts = [o.matrix_world @ v.co for o in objs for v in o.data.vertices]
        smp = pts[:: max(1, len(pts) // 3000)]
        cen = sum(pts, Vector()) / len(pts)
        d_ = Vector((-cen.x, -cen.y + 0.01, 0)).normalized()
        best = None
        for p in smp:
            for _, t in ob_:
                hit = t.ray_cast(p, d_, 0.2)
                if hit[0] is not None and (best is None or hit[3] < best):
                    best = hit[3]
        if best is None:
            continue
        mv = d_ * max(0.0, best - 0.0015)
        deep = max(_depth(ob_, p) for p in smp)
        if best < 0.0015 or deep > 0:
            mv = Vector()
            for _ in range(20):
                deep = max(_depth(ob_, p + mv) for p in smp)
                if deep <= 0:
                    break
                mv -= d_ * (deep + 0.001)
        for o in objs:
            o.location += mv
        bpy.context.view_layer.update()
        for o in objs:
            o.data.transform(o.matrix_basis)
            o.matrix_basis.identity()
        objs[0]['attach'] = 'on'
        for a_, b_ in zip(objs, objs[1:]):
            b_['attach'] = 'hang:' + a_.name
        print('settle %s: moved %.1f cm onto the clothes' % ('+'.join(o.name[5:] for o in objs), 100 * mv.length))



cy_face = cy if hd else 0.0


def inpoly(poly, X):
    poly = np.asarray(poly, float)
    res = np.zeros(len(X), bool)
    xs, ys = X[:, 0], X[:, 1]
    for (x1, y1), (x2, y2) in zip(poly, np.roll(poly, -1, 0)):
        c_ = ((y1 > ys) != (y2 > ys)) & (xs < (x2 - x1) * (ys - y1) / ((y2 - y1) or 1e-12) + x1)
        res ^= c_
    return res


for pc in spec.get('pieces', []):
    ins = inpoly(pc['outline'], P[:, [0, 2]]) & (P[:, 1] < cy_face)
    for hx, hz, rx_, rz_ in pc.get('holes', []):
        ins &= ((P[:, 0] - hx) / rx_) ** 2 + ((P[:, 2] - hz) / rz_) ** 2 > 1
    if 'strap' in pc:
        zf, zb, hw = pc['strap']
        zl_ = zf + (zb - zf) * np.clip((P[:, 1] - cy_face) / 0.15, 0, 1)
        ins |= (np.abs(P[:, 2] - zl_) < hw) & (P[:, 1] >= cy_face - 0.03) & (np.abs(P[:, 0]) < 0.25)
    eg_ = float(pc.get('ear_gap', -1))
    for ee_ in ears if eg_ >= 0 else []:
        e0_ = ee_[0] if isinstance(ee_, tuple) else ee_
        ins &= (
            np.linalg.norm(P - np.array(e0_['base']), axis=1)
            > 0.5 * max(float(e0_.get('w', 0.06)), float(e0_.get('d', 0.05))) + eg_
        )
    k_op = int(pc.get('open_rings', 2))
    er_ = ins.copy()
    for _ in range(k_op):
        er_ = er_ & (spread((~er_).astype(float), 1) < 1e-3)
    for _ in range(k_op):
        er_ = (spread(er_.astype(float), 1) > 1e-3) & ins
    ins = er_
    keep = [f for f in me.polygons if all(ins[v] for v in f.vertices)]
    used = sorted({v for f in keep for v in f.vertices})
    ix = {v: i for i, v in enumerate(used)}
    Nb = np.zeros(nV * 3)
    me.vertex_normals.foreach_get('vector', Nb)
    Nb = Nb.reshape(-1, 3)
    pmesh = bpy.data.meshes.new(pc['name'])
    lift = float(pc.get('lift', 0.004))
    V_ = np.array([P[v] + Nb[v] * lift for v in used])
    F_ = [[ix[v] for v in f.vertices] for f in keep]
    ec = {}
    for f in F_:
        for a_, b_ in zip(f, f[1:] + f[:1]):
            k_ = (min(a_, b_), max(a_, b_))
            ec[k_] = ec.get(k_, 0) + 1
    be = np.array([k_ for k_, c_ in ec.items() if c_ == 1])
    if len(be):
        for _ in range(int(pc.get('edge_smooth', 25))):
            acc = np.zeros_like(V_)
            cnt = np.zeros(len(V_))
            np.add.at(acc, be[:, 0], V_[be[:, 1]])
            np.add.at(acc, be[:, 1], V_[be[:, 0]])
            np.add.at(cnt, be[:, 0], 1)
            np.add.at(cnt, be[:, 1], 1)
            m_ = cnt > 0
            V_[m_] = 0.5 * V_[m_] + 0.5 * acc[m_] / cnt[m_, None]
        ae_ = np.array([k_ for k_ in ec])
        near_ = np.zeros(len(V_), bool)
        near_[np.unique(be.ravel())] = True
        for _ in range(int(pc.get('edge_rings', 4))):
            nx_ = near_.copy()
            nx_[ae_[near_[ae_[:, 0]], 1]] = True
            nx_[ae_[near_[ae_[:, 1]], 0]] = True
            near_ = nx_
        onb_ = np.zeros(len(V_), bool)
        onb_[np.unique(be.ravel())] = True
        rel_ = near_ & ~onb_
        for _ in range(int(pc.get('edge_relax', 20))):
            acc = np.zeros_like(V_)
            cnt = np.zeros(len(V_))
            np.add.at(acc, ae_[:, 0], V_[ae_[:, 1]])
            np.add.at(acc, ae_[:, 1], V_[ae_[:, 0]])
            np.add.at(cnt, ae_[:, 0], 1)
            np.add.at(cnt, ae_[:, 1], 1)
            m_ = rel_ & (cnt > 0)
            V_[m_] = 0.5 * V_[m_] + 0.5 * acc[m_] / cnt[m_, None]
        for i_ in np.nonzero(near_)[0]:
            loc, nrm, _, _ = bvh.find_nearest(Vector(V_[i_]))
            if loc is not None:
                V_[i_] = np.array(loc) + np.array(nrm) * lift
    pmesh.from_pydata([tuple(v) for v in V_], [], F_)
    pmesh.update()
    po = bpy.data.objects.new('part_' + pc['name'], pmesh)
    bpy.context.scene.collection.objects.link(po)
    sd_ = po.modifiers.new('thick', 'SOLIDIFY')
    sd_.thickness = float(pc.get('thick', 0.003))
    sd_.offset = 1.0
    bpy.ops.object.select_all(action='DESELECT')
    po.select_set(True)
    bpy.context.view_layer.objects.active = po
    bpy.ops.object.modifier_apply(modifier='thick')
    bpy.ops.object.shade_smooth()
    mt = bpy.data.materials.new(pc['name'])
    pb_ = mt.node_tree.nodes['Principled BSDF']
    pb_.inputs['Base Color'].default_value = lin(pc.get('color', [60, 56, 66]))
    pb_.inputs['Roughness'].default_value = float(pc.get('rough', 0.45))
    pmesh.materials.append(mt)
    po['attach'] = 'on'
    if undress:
        po.hide_render = True
        po.hide_set(True)
        po['undressed'] = True
    print(
        'piece %s: %d faces on the head%s' % (pc['name'], len(keep), ', strap round the back' if 'strap' in pc else '')
    )


def outer_hit(org, d, objs, far=0.25):
    """the farthest surface of `objs` along d from org within far (the skin, or a top worn over it)"""
    best = None
    for b_ in objs:
        o_, k_ = Vector(org), 0
        while k_ < 6:
            loc, _, _, dd = b_.ray_cast(o_, d, far)
            if loc is None:
                break
            if best is None or (loc - Vector(org)).length > (best - Vector(org)).length:
                best = loc
            o_ = loc + d * 1e-4
            k_ += 1
    return best


tops = [bvh]
for o in bpy.data.objects:
    if o.type == 'MESH' and o.name in (
        'part_shirt',
        'part_collar',
    ):
        mw_ = o.matrix_world
        tops.append(
            BVHTree.FromPolygons(
                [tuple(mw_ @ v.co) for v in o.data.vertices], [tuple(p_.vertices) for p_ in o.data.polygons]
            )
        )
for n_, tk in enumerate(spec.get('trinkets', [])):
    kind = tk['kind']
    nm = tk.get('name', '%s%d' % (kind, n_))
    if kind == 'ring':
        r_ = float(tk.get('r', 0.014))
        axv = Vector(tk.get('axis', [0, 0.6, 0.8])).normalized()
        at = Vector(tk.get('at', (0, 0, 0)))
        if (
            'ear' in tk
        ):
            e_, eo_ = next((e, eo) for e, eo in ears if (eo.name == 'ear_' + tk['ear']))
            B_ = Vector(e_['base'])
            T_ = Vector(e_['tip'])
            ax_ = (T_ - B_).normalized()
            ex_ = ax_.cross(Vector((0, 1, 0))).normalized()
            if ex_.x * B_.x < 0:
                ex_ = -ex_
            s_ = float(tk.get('s', 0.25))
            edge = B_.lerp(T_, s_) + ex_ * (e_['w'] * (1 - s_) ** 0.75)
            u_ = (ex_ - axv * ex_.dot(axv)).normalized()
            at = edge + u_ * (r_ - float(tk.get('in', 0.003)))
            tk = dict(tk, bone='head', through=eo_.name)
        bpy.ops.mesh.primitive_torus_add(
            major_radius=r_, minor_radius=tk.get('t', 0.0025), major_segments=40, minor_segments=10, location=at
        )
        ob = bpy.context.active_object
        ob.rotation_mode = 'QUATERNION'
        ob.rotation_quaternion = Vector((0, 0, 1)).rotation_difference(axv)
    elif kind == 'gem':
        x_, z_ = tk['at']
        sx_, sy_, sz_ = tk['size']
        hit = outer_hit((x_, 0.05, z_), Vector((0, -1, 0)), tops)
        y_ = (
            hit.y if hit else -0.1
        ) - sy_ * 2.4
        bpy.ops.mesh.primitive_cylinder_add(
            vertices=8, radius=1, depth=1, location=(x_, y_, z_)
        )
        ob = bpy.context.active_object
        ob.rotation_euler = (math.pi / 2, 0, math.pi / 8)
        ob.scale = (sx_, sz_, sy_ * 2)
        bv = ob.modifiers.new('cut', 'BEVEL')
        bv.width = min(sx_, sy_) * 0.45
        bv.segments = 1
    elif kind == 'chain':
        zf_, zb_ = tk['front'], tk['back']
        c_ = Vector(tk.get('center', [0, 0, 0]))
        pts = []
        for j in range(64):
            th = 2 * math.pi * j / 64
            d = Vector((math.sin(th), -math.cos(th), 0))
            fz = ((1 + math.cos(th)) / 2) ** float(tk.get('drop', 3))
            zz = zb_ + (zf_ - zb_) * fz
            org = (c_.x, c_.y, zz)
            hit = outer_hit(org, d, tops)
            pts.append(
                (hit + d * (tk.get('t', 0.0012) + float(tk.get('clear', 0.0015)))) if hit else Vector(org) + d * 0.06
            )
        cu = bpy.data.curves.new(nm, 'CURVE')
        cu.dimensions = '3D'
        sp = cu.splines.new('POLY')
        sp.points.add(len(pts) - 1)
        for j, q in enumerate(pts):
            sp.points[j].co = (q.x, q.y, q.z, 1)
        sp.use_cyclic_u = True
        cu.bevel_depth = float(tk.get('t', 0.0012))
        cu.bevel_resolution = 2
        ob = bpy.data.objects.new(nm, cu)
        bpy.context.scene.collection.objects.link(ob)
        bpy.ops.object.select_all(action='DESELECT')
        ob.select_set(True)
        bpy.context.view_layer.objects.active = ob
        bpy.ops.object.convert(target='MESH')
        ob = bpy.context.active_object
    else:
        print('trinket %s: unknown kind %s' % (nm, kind))
        continue
    bpy.ops.object.select_all(action='DESELECT')
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.transform_apply(
        location=True, rotation=True, scale=True
    )
    for md in list(ob.modifiers):
        bpy.ops.object.modifier_apply(modifier=md.name)
    bpy.ops.object.shade_smooth() if kind != 'gem' else None
    if kind == 'ring':
        ob.name = 'prop_' + nm
        ob['bone'] = tk.get('bone', 'head')
    else:
        ob.name = 'part_' + nm
    ob.data.name = nm
    ob['attach'] = 'through:' + tk['through'] if 'through' in tk else 'on'
    mt = bpy.data.materials.new(nm)
    pb_ = mt.node_tree.nodes['Principled BSDF']
    pb_.inputs['Base Color'].default_value = lin(tk.get('color', [212, 165, 70]))
    pb_.inputs['Metallic'].default_value = float(tk.get('metal', 1.0))
    pb_.inputs['Roughness'].default_value = float(tk.get('rough', 0.3))
    ob.data.materials.clear()
    ob.data.materials.append(mt)
    print('trinket %s: %s on the %s, %d points' % (nm, kind, ob.get('bone', 'skin'), len(ob.data.vertices)))

if undress:
    for o in bpy.data.objects:
        if o.type == 'MESH' and (o.name.startswith('part_') or o.name.startswith('prop_')):
            o.hide_render = True
            o.hide_set(True)
            o['undressed'] = True
        if o.type == 'MESH' and o.name.startswith('hand_'):
            for mt in o.data.materials:
                b_ = (
                    next((n for n in mt.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
                    if mt and mt.node_tree
                    else None
                )
                for sock in ('Base Color', 'Emission Color'):
                    if b_ and sock in b_.inputs:
                        for l_ in list(b_.inputs[sock].links):
                            mt.node_tree.links.remove(l_)
                        b_.inputs[sock].default_value = lin(
                            spec.get('hand_color', fur)
                        )
                if b_:
                    b_.inputs['Roughness'].default_value = 0.75
for po_ in paws_:
    po_.data.materials.append(m)
print(
    'bare: fur %s, inner ear %s, %.1f%% under clothes, %.1f%% face detail, %d ears%s'
    % (
        [int(q) for q in fur],
        [int(q) for q in inner],
        100 * cov.mean(),
        100 * (det > 0.5).mean(),
        len(ears),
        ', undressed' if undress else '',
    )
)
if (
    cr_
):
    import bmesh as _bmc

    bmc_ = _bmc.new()
    bmc_.from_mesh(me)
    zt_ = float(cr_['z'])
    nsh_ = 0
    for e_ in bmc_.edges:
        c_ = (e_.verts[0].co + e_.verts[1].co) / 2
        if (
            len(e_.link_faces) == 2
            and abs(c_.x) < 0.12
            and zt_ - min(0.2, float(cr_.get('below', 0.2))) < c_.z < zt_ + 0.08
            and e_.calc_face_angle(0) > math.radians(35)
        ):
            nsh_ += 1
    bmc_.free()
    print('crotch: %d sharp edges round it' % nsh_)
    if nsh_ > 20:
        raise SystemExit(
            'bare: %d sharp edges round the crotch (a fold or a ledge); start seat_fair above the crotch' % nsh_
        )
    Pf_ = np.array([v.co[:] for v in me.vertices])
    wd_ = 0.0
    for zq_ in np.arange(zt_ - 0.10, zt_ - 0.005, 0.01):
        for yq_ in (-0.04, 0.0, 0.04):
            m_ = (np.abs(Pf_[:, 2] - zq_) < 0.004) & (np.abs(Pf_[:, 1] - yq_) < 0.006) & (np.abs(Pf_[:, 0]) < 0.12)
            a_ = np.abs(Pf_[m_ & (Pf_[:, 0] > -0.002), 0])
            b_ = np.abs(Pf_[m_ & (Pf_[:, 0] < 0.002), 0])
            if len(a_) and len(b_):
                wd_ = max(wd_, abs(a_.min() - b_.min()))
    print('crotch: inner thighs differ by at most %.1f mm' % (1000 * wd_))
    tol_ = float(cr_.get('tol', 0.006))
    if wd_ > tol_:
        raise SystemExit(
            'bare: the inner thighs differ by %.1f mm under the crotch (most %.0f)' % (1000 * wd_, 1000 * tol_)
        )
sf2_ = spec.get('seat_fair')
if sf2_ and sf2_.get(
    'arc'
):
    Pf_ = np.array([v.co[:] for v in me.vertices])
    za_, zb_ = sf2_['z']
    zs_ = np.arange(za_, zb_, 0.005)
    fr_ = []
    for sg_ in (1, -1):
        yb_ = [
            Pf_[(np.abs(Pf_[:, 2] - z_) < 0.003) & (Pf_[:, 0] * sg_ > 0) & (np.abs(Pf_[:, 0]) < 0.14), 1].max()
            for z_ in zs_
        ]
        fr_.append((zs_[int(np.argmax(yb_))] - za_) / (zb_ - za_))
    print('seat: fullest %.0f%% and %.0f%% of the way up' % (100 * fr_[0], 100 * fr_[1]))
    if min(fr_) < 0.35:
        raise SystemExit(
            'bare: the seat is fullest %.0f%% of the way up, a point low down (at least 35)' % (100 * min(fr_))
        )
if JS_:
    Pf_ = np.array([v.co[:] for v in me.vertices])
    fl_ = float((lr_ or {}).get('flat_limit', 0.7))
    bad_ = []
    ca_ = float((lr_ or {}).get('cap', 0.075))
    cl_ = float(((lr_ or {}).get('legs') or {}).get('cap', 0.09))
    for ch_, cp_, keep_ in (
        (['upper_arm.L', 'forearm.L'], ca_, lambda q: q['seg'] == 1 or q['g'] > 0.25),
        (['upper_arm.R', 'forearm.R'], ca_, lambda q: q['seg'] == 1 or q['g'] > 0.25),
        (['thigh.L', 'shin.L'], cl_, lambda q: 0.25 < q['g'] < 0.9),
        (['thigh.R', 'shin.R'], cl_, lambda q: 0.25 < q['g'] < 0.9),
    ):
        if not all(b in JS_ for b in ch_):
            continue
        sl_ = [q for q in limb_slices(Pf_, ch_, cp_) if keep_(q)]
        if not sl_:
            continue
        q_ = min(sl_, key=lambda q: q['D'] / q['W'])
        r_ = q_['D'] / q_['W']
        print('limb %s: at its flattest %.2f deep for its width (%.0f%% along)' % (ch_[0], r_, 100 * q_['g']))
        if r_ < fl_:
            bad_.append('%s %.2f at %.0f%%' % (ch_[0], r_, 100 * q_['g']))
        if ch_[0].startswith(
            'upper_arm'
        ):
            uw_ = [math.sqrt(q['W'] * q['D']) for q in sl_ if q['seg'] == 0 and q['g'] > 0.3]
            fw_ = [q for q in sl_ if q['seg'] == 1 and q['g'] < 0.97]
            if uw_ and fw_:
                th_ = min(math.sqrt(q['W'] * q['D']) for q in fw_) / float(np.median(uw_))
                print("limb %s: forearm at its thinnest %.2f of the upper arm's thickness" % (ch_[1], th_))
                if th_ < float((lr_ or {}).get('thin_limit', 0.4)):
                    bad_.append('%s %.2f of the upper arm thick' % (ch_[1], th_))
    if bad_:
        raise SystemExit(
            'bare: flat or thin limbs (depth under %.2f of width, forearm under thin_limit): %s'
            % (fl_, ', '.join(bad_))
        )
wsm_ = spec.get('wrist_seam')
if wsm_ and undress and JS_:
    from collections import deque
    from scipy.spatial import cKDTree as _KDw

    gw_ = float(wsm_.get('gap', 0.015))
    nc_w = int(wsm_.get('cuts', 3))
    aw_ = float(wsm_.get('arm', -0.03))
    for o in [o for o in bpy.data.objects if o.type == 'MESH' and o.name.startswith('hand_')]:
        sd_ = o.name[-1]
        jf_ = JS_.get('forearm.' + sd_)
        if not jf_:
            continue
        h_, t_ = np.array(jf_[0], float), np.array(jf_[1], float)
        ax_ = (t_ - h_) / np.linalg.norm(t_ - h_)
        Mh_ = np.array(o.matrix_world)
        Mhi_ = np.linalg.inv(Mh_)
        bmb_ = bmesh.new()
        bmb_.from_mesh(me)
        bmb_.verts.ensure_lookup_table()
        Pb_ = np.array([v.co[:] for v in bmb_.verts])
        sb_ = (Pb_ - t_) @ ax_
        rb_ = np.linalg.norm(Pb_ - t_ - np.outer(sb_, ax_), axis=1)
        past_ = sb_ > aw_
        seed_ = np.nonzero(past_ & (sb_ < aw_ + 0.01) & (rb_ < 0.05))[0]
        if not len(seed_):
            print('%s: no wrist found to join' % o.name)
            bmb_.free()
            continue
        gone_ = set(seed_.tolist())
        dq_ = deque(seed_.tolist())
        while dq_:
            v_ = bmb_.verts[dq_.popleft()]
            for e_ in v_.link_edges:
                u_ = e_.other_vert(v_).index
                if past_[u_] and u_ not in gone_:
                    gone_.add(u_)
                    dq_.append(u_)
        bmesh.ops.delete(bmb_, geom=[bmb_.verts[i_] for i_ in sorted(gone_)], context='VERTS')
        bd_ = [
            e_
            for e_ in bmb_.edges
            if e_.is_boundary
            and all(
                abs(float((np.array(w_.co) - t_) @ ax_) - aw_) < 0.03 and np.linalg.norm(np.array(w_.co) - t_) < 0.1
                for w_ in e_.verts
            )
        ]
        nb_ = {}
        for e_ in bd_:
            a_, b_ = e_.verts
            nb_.setdefault(a_, []).append(b_)
            nb_.setdefault(b_, []).append(a_)
        if not nb_ or any(len(x_) != 2 for x_ in nb_.values()):
            print("%s: the arm's cut edge is not one clean loop, left as it was" % o.name)
            bmb_.free()
            continue
        st_ = next(iter(nb_))
        loop_ = [st_]
        pv_ = None
        while True:
            nx_ = [x_ for x_ in nb_[loop_[-1]] if x_ is not pv_][0]
            if nx_ is st_:
                break
            pv_ = loop_[-1]
            loop_.append(nx_)
        if len(loop_) != len(nb_):
            print("%s: the arm's cut edge is more than one loop, left as it was" % o.name)
            bmb_.free()
            continue
        ring_ = np.array([v_.co[:] for v_ in loop_])
        bmh_ = bmesh.new()
        bmh_.from_mesh(o.data)
        bmh_.verts.ensure_lookup_table()
        Qh_ = np.array([v.co[:] for v in bmh_.verts]) @ Mh_[:3, :3].T + Mh_[:3, 3]
        sh_ = (Qh_ - t_) @ ax_
        bmesh.ops.delete(bmh_, geom=[bmh_.verts[i_] for i_ in np.nonzero(sh_ < gw_)[0]], context='VERTS')
        he_ = [e_ for e_ in bmh_.edges if e_.is_boundary]
        rl_ = (ring_ - Mh_[:3, 3]) @ Mhi_[:3, :3].T
        nv_ = [bmh_.verts.new(tuple(q_)) for q_ in rl_]
        ne_ = [bmh_.edges.new((nv_[i_], nv_[(i_ + 1) % len(nv_)])) for i_ in range(len(nv_))]
        try:
            br_ = bmesh.ops.bridge_loops(bmh_, edges=he_ + ne_)
        except Exception as ex_:
            print('%s: the hand would not bridge to the arm (%s), left as it was' % (o.name, ex_))
            bmh_.free()
            bmb_.free()
            continue
        rungs_ = [e_ for e_ in br_['edges'] if not (e_.verts[0] in nv_ and e_.verts[1] in nv_) and e_ not in he_]
        if nc_w > 0 and rungs_:
            sub_ = bmesh.ops.subdivide_edges(bmh_, edges=rungs_, cuts=nc_w, use_grid_fill=True)
            inner_ = [v_ for v_ in sub_['geom_inner'] if isinstance(v_, bmesh.types.BMVert)]
            bmesh.ops.triangulate(bmh_, faces=[f_ for f_ in bmh_.faces if len(f_.verts) > 4])
            for _ in range(6):
                bmesh.ops.smooth_vert(bmh_, verts=inner_, factor=0.5, use_axis_x=True, use_axis_y=True, use_axis_z=True)
        for f_ in bmh_.faces:
            f_.smooth = True
        bmh_.normal_update()
        bmh_.to_mesh(o.data)
        bmh_.free()
        o.data.update()
        bmb_.to_mesh(me)
        bmb_.free()
        me.update()
        Qn_ = np.array([v.co[:] for v in o.data.vertices]) @ Mh_[:3, :3].T + Mh_[:3, 3]
        dn_ = _KDw(ring_).query(Qn_)[0]
        st_a = np.clip(dn_ / (2 * (gw_ - aw_)), 0, 1)
        at_ = o.data.attributes.get('seam_t') or o.data.attributes.new('seam_t', 'FLOAT', 'POINT')
        at_.data.foreach_set('value', st_a)
        ra_ = o.data.attributes.get('rest')
        if ra_ is not None:
            ra_.data.foreach_set('vector', np.array([v.co[:] for v in o.data.vertices]).ravel())
        nH_ = len(o.data.vertices)
        Nh_ = np.zeros(nH_ * 3)
        o.data.vertex_normals.foreach_get('vector', Nh_)
        Nh_ = Nh_.reshape(-1, 3) @ Mhi_[:3, :3]
        Nb_ = np.zeros(len(me.vertices) * 3)
        me.vertex_normals.foreach_get('vector', Nb_)
        Nb_ = Nb_.reshape(-1, 3)
        Pb2_ = np.array([v.co[:] for v in me.vertices])
        db_, ib_ = _KDw(Pb2_).query(Qn_)
        fix_ = (db_ < 1e-5) | (st_a >= 1)
        Nh_[db_ < 1e-5] = Nb_[ib_[db_ < 1e-5]]
        Eh_ = np.zeros(len(o.data.edges) * 2, int)
        o.data.edges.foreach_get('vertices', Eh_)
        Eh_ = Eh_.reshape(-1, 2)
        dgh_ = np.maximum(np.bincount(Eh_.ravel(), minlength=nH_), 1)[:, None]
        for _ in range(int(wsm_.get('shade', 30))):
            acc_ = np.zeros_like(Nh_)
            np.add.at(acc_, Eh_[:, 0], Nh_[Eh_[:, 1]])
            np.add.at(acc_, Eh_[:, 1], Nh_[Eh_[:, 0]])
            Nh_ = np.where(fix_[:, None], Nh_, acc_ / dgh_)
        Nh_ = Nh_ @ Mh_[:3, :3].T
        Nh_ /= np.maximum(np.linalg.norm(Nh_, axis=1, keepdims=True), 1e-9)
        o.data.normals_split_custom_set_from_vertices([tuple(q_) for q_ in Nh_])
        print(
            '%s: joined to the forearm at one edge of %d points (%d arm points past the wrist cut away)'
            % (o.name, len(loop_), len(gone_))
        )
if any(isinstance(q_, tuple) for q_ in ears):
    from mathutils.bvhtree import BVHTree as _BVe

    Pe_ = [tuple(v.co) for v in me.vertices]
    bve_ = _BVe.FromPolygons(Pe_, [list(p_.vertices) for p_ in me.polygons], all_triangles=False)
    for q_ in ears:
        if not isinstance(q_, tuple):
            continue
        e_, eo_ = q_
        hug_ = float(e_.get('hug', 0.015))
        nh_ = 0
        if hug_ <= 0:
            continue
        for v_ in eo_.data.vertices:
            loc, nrm, _, dd = bve_.find_nearest(v_.co, hug_)
            if loc is not None and (v_.co - loc).dot(nrm) > 0.001:
                v_.co = loc + nrm * 0.0005
                nh_ += 1
        eo_.data.update()
        print('%s: %d points laid onto the skin they hung just off' % (eo_.name, nh_))
bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(out))
