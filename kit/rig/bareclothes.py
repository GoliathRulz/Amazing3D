from mathutils.bvhtree import BVHTree
from mathutils import Vector
import bmesh
import bpy
import math
import numpy as np
from barebody import FOREARM, HANGS_ON, ft_, me, spec
from bareface import JS_, P, bvh_head, cov, r0_, shell_piece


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
        jf_ = JS_.get(FOREARM + sd_)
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
    jfg_ = JS_.get(FOREARM + o.name[-1])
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
            objs[0]['attach'] = HANGS_ON + to_.name
            for a_, b_ in zip(objs, objs[1:]):
                b_['attach'] = HANGS_ON + a_.name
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
            b_['attach'] = HANGS_ON + a_.name
        print('settle %s: moved %.1f cm onto the clothes' % ('+'.join(o.name[5:] for o in objs), 100 * mv.length))
