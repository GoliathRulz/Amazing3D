import bmesh
import json
import numpy as np
import os
from creaturecut import PRE_, R, S, VIEW_MAP, _swell, body, sc, spec_f, src


CF_ = S.get('conform')
if CF_:
    from PIL import Image as _Im
    from scipy.ndimage import gaussian_filter1d as _g1

    cdir_ = CF_.get('carve') or next(
        (
            d_
            for d_ in (
                os.path.dirname(os.path.abspath(src)),
                os.path.join(os.path.dirname(os.path.abspath(src)), '..', 'carve'),
                os.path.join(os.path.dirname(os.path.abspath(spec_f)), 'carve'),
                os.path.dirname(os.path.abspath(spec_f)),
            )
            if os.path.exists(os.path.join(d_, VIEW_MAP))
        ),
        None,
    )
    if not cdir_:
        raise SystemExit('creature: conform finds no proj.json (give "carve": folder)')
    PNT_ = np.zeros((len(body.data.vertices), 3))
    PNT_[:] = np.nan
    PJ_ = json.load(open(os.path.join(cdir_, VIEW_MAP)))
    Hc_ = float(PJ_['H'])
    me = body.data
    Pc_ = np.zeros(len(me.vertices) * 3)
    me.vertices.foreach_get('co', Pc_)
    Pc_ = Pc_.reshape(-1, 3)
    P0_ = Pc_.copy()
    lo_, hi_ = CF_.get('clamp', [0.6, 1.8])
    sg_ = float(CF_.get('sigma', 0.015))
    am_ = float(CF_.get('amount', 1.0))
    if CF_.get('height'):
        ht_ = CF_['height']
        zb0_, zb1_ = float(Pc_[:, 2].min()), float(Pc_[:, 2].max())
        zt0_, zt1_ = (
            (0.0, Hc_)
            if ht_ is True
            else (zb0_ if ht_[0] is None else float(ht_[0]), zb1_ if ht_[1] is None else float(ht_[1]))
        )
        Pc_[:, 2] = zt0_ + (Pc_[:, 2] - zb0_) * (zt1_ - zt0_) / max(zb1_ - zb0_, 1e-6)
        print('creature: conform height %.4f to %.4f m stood %.4f to %.4f m' % (zb0_, zb1_, zt0_, zt1_))
    MASKS_ = {}
    for vw_ in CF_.get('views', 'fs'):
        nm_ = {'f': 'front', 's': 'side', 'b': 'back'}[vw_]
        pj_ = PJ_[nm_]
        k_, c_, w_, h_ = pj_[:4]
        sgn_ = (pj_[4] if len(pj_) > 4 else 1) if vw_ == 's' else 1
        ax_ = 1 if vw_ == 's' else 0
        z0_, z1_ = CF_.get('side_z' if vw_ == 's' else 'z', CF_.get('z', [0.0, Hc_]))
        ap_ = (CF_.get('art') or {}).get(nm_)
        im_ = np.asarray(_Im.open(ap_ if ap_ else os.path.join(cdir_, nm_ + '.png')).convert('RGBA'))
        if (im_[..., 3] < 128).mean() > 0.02:
            m_ = im_[..., 3] > 127
            rr_ = np.nonzero(m_.any(1))[0]
            cc_ = np.nonzero(m_.any(0))[0]
            m_ = m_[rr_[0] : rr_[-1] + 1, cc_[0] : cc_[-1] + 1]
            if vw_ == 's' and CF_.get('flip_side'):
                m_ = m_[:, ::-1]
            cv_ = np.asarray(_Im.open(os.path.join(cdir_, nm_ + '.png')).convert('RGB')).astype(float)
            bd_ = np.concatenate([cv_[0], cv_[-1], cv_[:, 0], cv_[:, -1]])
            x0_, y0_, x1_, y1_ = 0, 0, cv_.shape[1], cv_.shape[0]
            if bd_.std(0).max() < 14:
                fg_ = np.sqrt(((cv_ - np.median(bd_, 0)) ** 2).sum(2)) > 40
                rr2_ = np.nonzero(fg_.sum(1) >= 3)[0]
                cc2_ = np.nonzero(fg_.sum(0) >= 3)[0]
                if len(rr2_) and len(cc2_):
                    y0_, y1_, x0_, x1_ = rr2_[0], rr2_[-1] + 1, cc2_[0], cc2_[-1] + 1
            fm_ = np.zeros((int(h_), int(w_)), bool)
            fm_[y0_:y1_, x0_:x1_] = (
                np.asarray(
                    _Im.fromarray((m_ * 255).astype(np.uint8)).resize((int(x1_ - x0_), int(y1_ - y0_)), _Im.BILINEAR)
                )
                > 127
            )
        else:
            a_ = im_[..., :3].astype(float)
            bd_ = np.concatenate([a_[0], a_[-1], a_[:, 0], a_[:, -1]])
            fm_ = np.sqrt(((a_ - np.median(bd_, 0)) ** 2).sum(2)) > 40
        for bx_ in CF_.get('ignore', []):
            if bx_[0] != nm_:
                continue
            u0_, u1_ = sorted(int(round(v * k_ + c_)) for v in bx_[1:3])
            r0_, r1_ = sorted(int(round((1 - v / Hc_) * h_)) for v in bx_[3:5])
            fm_[max(0, r0_) : r1_ + 1, max(0, u0_) : u1_ + 1] = False
        MASKS_[nm_] = (fm_, k_, c_, h_)
        hz_ = Pc_[:, ax_] * (-1.0 if (vw_ == 's' and sgn_ < 0) else 1.0)
        dz_ = 1.0 / k_
        zs_ = np.arange(max(z0_, Pc_[:, 2].min()), min(z1_, Pc_[:, 2].max()), dz_ * 2)
        if len(zs_) < 3:
            continue
        AL_ = np.full(len(zs_), np.nan)
        AR_ = np.full(len(zs_), np.nan)
        mlo_ = np.zeros(len(zs_))
        mro_ = np.zeros(len(zs_))
        fl_ = np.ones(len(zs_))
        fr_ = np.ones(len(zs_))
        cm_ = np.zeros(len(zs_))
        ca_ = np.zeros(len(zs_))
        ok_ = np.zeros(len(zs_), bool)
        for i_, z_ in enumerate(zs_):
            r_ = int(round((1.0 - z_ / Hc_) * h_))
            if not 0 <= r_ < fm_.shape[0]:
                continue
            cols_ = np.nonzero(fm_[r_])[0]
            sel_ = np.abs(Pc_[:, 2] - z_) < dz_ * 1.5
            if len(cols_) < 3 or sel_.sum() < 6:
                continue
            ml_, mr_ = hz_[sel_].min(), hz_[sel_].max()
            br_ = np.nonzero(np.diff(cols_) > 1)[0]
            st_ = np.r_[cols_[0], cols_[br_ + 1]]
            en_ = np.r_[cols_[br_], cols_[-1]] + 1
            sm_, em_ = (st_ - c_) / k_, (en_ - c_) / k_
            tl_ = 0.25 * (mr_ - ml_)
            kp_ = (em_ > ml_ - tl_) & (sm_ < mr_ + tl_)
            if not kp_.any():
                continue
            al_, ar_ = sm_[kp_].min(), em_[kp_].max()
            AL_[i_], AR_[i_] = al_, ar_
            m0_ = (ml_ + mr_) / 2
            a0_ = (al_ + ar_) / 2
            if mr_ - ml_ < 0.005:
                continue
            fl_[i_] = np.clip((a0_ - al_) / max(m0_ - ml_, 1e-4), lo_, hi_)
            fr_[i_] = np.clip((ar_ - a0_) / max(mr_ - m0_, 1e-4), lo_, hi_)
            cm_[i_] = m0_
            ca_[i_] = a0_
            ok_[i_] = True
            mlo_[i_], mro_[i_] = ml_, mr_
            if os.environ.get('CONFORM_DEBUG') and i_ % 10 == 0:
                print('conform row z %.3f art %.3f %.3f model %.3f %.3f' % (z_, al_, ar_, ml_, mr_))
        if ok_.sum() < 3:
            continue
        idx_ = np.arange(len(zs_))
        for arr_ in (fl_, fr_, cm_, ca_, mlo_, mro_):
            arr_[~ok_] = np.interp(idx_[~ok_], idx_[ok_], arr_[ok_])
        mlo_, mro_ = (
            _g1(mlo_, max(1.0, sg_ / (dz_ * 2)), mode='nearest'),
            _g1(mro_, max(1.0, sg_ / (dz_ * 2)), mode='nearest'),
        )
        s_ = max(1.0, sg_ / (dz_ * 2))
        fl_, fr_, cm_, ca_ = (_g1(a, s_, mode='nearest') for a in (fl_, fr_, cm_, ca_))
        hold_ = None
        if vw_ == 's' and CF_.get('side_front') is False:
            hold_ = 'l' if sgn_ >= 0 else 'r'
            print(
                'creature: conform holds the face (side_front false): read the side overlay\'s face profile; bring it forward with an "ease": "dome" swell where it lags (L521)'
            )
        ee_ = max(float(CF_.get('ease', 0.04)), 2 * sg_)
        ezr_ = np.clip(np.minimum(Pc_[:, 2] - zs_[0] + ee_, zs_[-1] + ee_ - Pc_[:, 2]) / ee_, 0, 1)
        ez_ = ezr_ * ezr_ * (3 - 2 * ezr_) * am_
        Fl_ = np.interp(Pc_[:, 2], zs_, fl_)
        Fr_ = np.interp(Pc_[:, 2], zs_, fr_)
        Cm_ = np.interp(Pc_[:, 2], zs_, cm_)
        Ca_ = np.interp(Pc_[:, 2], zs_, ca_)
        d_ = hz_ - Cm_
        new_ = Ca_ + d_ * np.where(d_ < 0, Fl_, Fr_)
        if hold_:
            AL2_ = np.interp(
                Pc_[:, 2],
                zs_,
                _g1(
                    np.where(np.isnan(AL_), np.interp(idx_, idx_[~np.isnan(AL_)], AL_[~np.isnan(AL_)]), AL_),
                    s_,
                    mode='nearest',
                ),
            )
            AR2_ = np.interp(
                Pc_[:, 2],
                zs_,
                _g1(
                    np.where(np.isnan(AR_), np.interp(idx_, idx_[~np.isnan(AR_)], AR_[~np.isnan(AR_)]), AR_),
                    s_,
                    mode='nearest',
                ),
            )
            MLo_ = np.interp(Pc_[:, 2], zs_, mlo_)
            MRo_ = np.interp(Pc_[:, 2], zs_, mro_)
            if hold_ == 'l':
                t_ = (hz_ - MLo_) / np.maximum(MRo_ - MLo_, 1e-4)
                new_ = MLo_ + t_ * np.clip(AR2_ - MLo_, (MRo_ - MLo_) * lo_, (MRo_ - MLo_) * hi_)
            else:
                t_ = (MRo_ - hz_) / np.maximum(MRo_ - MLo_, 1e-4)
                new_ = MRo_ - t_ * np.clip(MRo_ - AL2_, (MRo_ - MLo_) * lo_, (MRo_ - MLo_) * hi_)
        hz2_ = hz_ + ez_ * (new_ - hz_)
        Pc_[:, ax_] = hz2_ * (-1.0 if (vw_ == 's' and sgn_ < 0) else 1.0)
        okr_ = ~np.isnan(AL_)
        if okr_.sum() >= 2:
            mg_ = 3.0 / k_
            aL_ = np.interp(Pc_[:, 2], zs_[okr_], AL_[okr_]) + mg_
            aR_ = np.interp(Pc_[:, 2], zs_[okr_], AR_[okr_]) - mg_
            ph_ = np.clip(hz2_, np.minimum(aL_, aR_), np.maximum(aL_, aR_)) * (
                -1.0 if (vw_ == 's' and sgn_ < 0) else 1.0
            )
            PNT_[:, ax_] = np.where(ez_ > 0, ph_, np.nan)
        print(
            'creature: conform %s, z %.2f to %.2f: widths x%.2f to x%.2f'
            % (nm_, zs_[0], zs_[-1], min(fl_.min(), fr_.min()), max(fl_.max(), fr_.max()))
        )
    for LM_ in CF_.get('limbs', []):
        if 'front' not in MASKS_:
            raise SystemExit('creature: conform limbs need the front view in "views"')
        fm_, k_, c_, h_ = MASKS_['front']
        r_l = float(LM_.get('r', 0.1))
        lo_l, hi_l = LM_.get('clamp', [0.7, 1.8])
        for sx_ in (1, -1) if LM_.get('mirror', True) else (1,):
            Q_ = np.array(LM_['pts'], float) * [sx_, 1]
            for _ in range(4):
                q0_ = Q_[:-1] * 0.75 + Q_[1:] * 0.25
                q1_ = Q_[:-1] * 0.25 + Q_[1:] * 0.75
                Q_ = np.vstack([Q_[:1], np.column_stack([q0_, q1_]).reshape(-1, 2), Q_[-1:]])
            sg_l = Q_[1:] - Q_[:-1]
            ln_l = np.linalg.norm(sg_l, axis=1)
            cu_l = np.r_[0, np.cumsum(ln_l)]
            TL_ = cu_l[-1]
            X_ = np.c_[Pc_[:, 0], Pc_[:, 2]]
            best_d = np.full(len(X_), 9.0)
            tt_ = np.zeros(len(X_))
            ss_ = np.zeros(len(X_))
            nrm_ = np.zeros((len(X_), 2))
            for j_ in range(len(ln_l)):
                d_j = sg_l[j_] / ln_l[j_]
                n_j = np.array([d_j[1], -d_j[0]]) * (1 if sx_ > 0 else -1)
                f_j = np.clip(((X_ - Q_[j_]) @ d_j) / ln_l[j_], 0, 1)
                cp_ = Q_[j_] + np.outer(f_j, sg_l[j_])
                dd_ = np.linalg.norm(X_ - cp_, axis=1)
                bt_ = dd_ < best_d
                best_d[bt_] = dd_[bt_]
                tt_[bt_] = (cu_l[j_] + f_j[bt_] * ln_l[j_]) / TL_
                ss_[bt_] = ((X_ - cp_) @ n_j)[bt_]
                nrm_[bt_] = n_j
            from scipy.ndimage import binary_closing as _bc

            MM_ = np.zeros(fm_.shape, bool)
            uq_ = np.round(Pc_[:, 0] * k_ + c_).astype(int)
            vq_ = np.round((1 - Pc_[:, 2] / Hc_) * h_).astype(int)
            okq_ = (uq_ >= 0) & (uq_ < MM_.shape[1]) & (vq_ >= 0) & (vq_ < MM_.shape[0])
            MM_[vq_[okq_], uq_[okq_]] = True
            MM_ = _bc(MM_, iterations=2)
            sel_l = (best_d < r_l) & (tt_ > 0.0) & (tt_ < 1.0)
            ts_ = np.linspace(0.02, 0.98, 49)
            fo_ = np.ones(len(ts_))
            fi_ = np.ones(len(ts_))
            okl_ = np.zeros(len(ts_), bool)
            mo_s_ = np.full(len(ts_), r_l)
            mi_s_ = np.full(len(ts_), -r_l)
            for i_, t_ in enumerate(ts_):
                s_t = t_ * TL_
                j_ = min(max(np.searchsorted(cu_l, s_t) - 1, 0), len(ln_l) - 1)
                p_ = Q_[j_] + sg_l[j_] * (s_t - cu_l[j_]) / ln_l[j_]
                d_j = sg_l[j_] / ln_l[j_]
                n_j = np.array([d_j[1], -d_j[0]]) * (1 if sx_ > 0 else -1)
                ss = np.linspace(-r_l, r_l, int(2 * r_l * k_) + 1)
                hh_ = p_[0] + ss * n_j[0]
                zz_ = p_[1] + ss * n_j[1]
                uu_ = np.round(hh_ * k_ + c_).astype(int)
                vv_ = np.round((1 - zz_ / Hc_) * h_).astype(int)
                ok_p = (uu_ >= 0) & (uu_ < fm_.shape[1]) & (vv_ >= 0) & (vv_ < fm_.shape[0])
                on_ = np.zeros(len(ss), bool)
                on_[ok_p] = fm_[vv_[ok_p], uu_[ok_p]]
                mid_ = np.argmin(np.abs(ss))
                if not on_[mid_]:
                    continue
                a0_ = mid_
                while a0_ > 0 and on_[a0_ - 1]:
                    a0_ -= 1
                a1_ = mid_
                while a1_ < len(ss) - 1 and on_[a1_ + 1]:
                    a1_ += 1
                on2_ = np.zeros(len(ss), bool)
                on2_[ok_p] = MM_[vv_[ok_p], uu_[ok_p]]
                if not on2_[mid_]:
                    continue
                b0_ = mid_
                while b0_ > 0 and on2_[b0_ - 1]:
                    b0_ -= 1
                b1_ = mid_
                while b1_ < len(ss) - 1 and on2_[b1_ + 1]:
                    b1_ += 1
                mi_, mo_ = ss[b0_], ss[b1_]
                mo_s_[i_], mi_s_[i_] = mo_, mi_
                if mo_ > 0.003:
                    fo_[i_] = np.clip(ss[a1_] / mo_, lo_l, hi_l)
                if mi_ < -0.003:
                    fi_[i_] = np.clip(ss[a0_] / mi_, lo_l, hi_l)
                okl_[i_] = True
            if okl_.sum() < 3:
                continue
            ix_ = np.arange(len(ts_))
            for a_ in (fo_, fi_):
                a_[~okl_] = np.interp(ix_[~okl_], ix_[okl_], a_[okl_])
            fo_ = _g1(fo_, 3.0, mode='nearest')
            fi_ = _g1(fi_, 3.0, mode='nearest')
            Mo_ = np.interp(tt_, ts_, mo_s_)
            Mi_ = np.interp(tt_, ts_, mi_s_)
            wrun_ = np.clip(1 - np.maximum(ss_ - Mo_, Mi_ - ss_) / 0.02, 0, 1)
            wrun_ = wrun_ * wrun_ * (3 - 2 * wrun_)
            Oo_ = np.interp(tt_, ts_, _g1(np.where(okl_, (fo_ - 1) * mo_s_, 0.0), 3.0, mode='nearest'))
            Oi_ = np.interp(tt_, ts_, _g1(np.where(okl_, (fi_ - 1) * -mi_s_, 0.0), 3.0, mode='nearest'))
            ein_ = np.clip(tt_ / 0.12, 0, 1)
            ein_ = ein_ * ein_ * (3 - 2 * ein_)
            eout_ = np.clip((r_l - best_d) / (0.25 * r_l), 0, 1)
            w_l = np.where(sel_l, ein_ * eout_ * wrun_, 0.0)
            sb_ = np.clip(0.5 + ss_ / np.maximum(Mo_ - Mi_, 1e-3), 0, 1)
            off_ = (Oi_ * (1 - sb_) + Oo_ * sb_) * w_l
            me.vertices.foreach_set('co', Pc_.ravel())
            me.update()
            Nv_ = np.zeros(len(Pc_) * 3)
            me.vertices.foreach_get('normal', Nv_)
            Nv_ = Nv_.reshape(-1, 3)
            if LM_.get('depth', 'same') != 'same':
                Nv_[:, 1] *= float(LM_['depth'])
            E_ = np.zeros(len(me.edges) * 2, int)
            me.edges.foreach_get('vertices', E_)
            E_ = E_.reshape(-1, 2)
            nb_ = np.zeros(len(Pc_))
            np.add.at(nb_, E_[:, 0], 1)
            np.add.at(nb_, E_[:, 1], 1)
            nb_ = np.maximum(nb_, 1)
            for _ in range(int(LM_.get('smooth', 8))):
                a_ = np.zeros(len(Pc_))
                np.add.at(a_, E_[:, 0], off_[E_[:, 1]])
                np.add.at(a_, E_[:, 1], off_[E_[:, 0]])
                off_ = 0.5 * off_ + 0.5 * a_ / nb_
                A3_ = np.zeros_like(Nv_)
                np.add.at(A3_, E_[:, 0], Nv_[E_[:, 1]])
                np.add.at(A3_, E_[:, 1], Nv_[E_[:, 0]])
                Nv_ = 0.5 * Nv_ + 0.5 * A3_ / nb_[:, None]
            Nv_ /= np.maximum(np.linalg.norm(Nv_, axis=1), 1e-9)[:, None]
            Pc_ += Nv_ * off_[:, None]
            msg_ = ''
            if LM_.get('tip') and sel_l.any():
                de_ = Q_[-1] - Q_[-4]
                de_ = de_ / np.linalg.norm(de_)
                X2_ = np.c_[Pc_[:, 0], Pc_[:, 2]]
                pr_ = np.where(sel_l, X2_ @ de_, -9.0)
                dl_ = float((np.array(LM_['tip'], float) * [sx_, 1]) @ de_ - pr_.max())
                wt_ = np.clip((tt_ - 0.45) / 0.55, 0, 1)
                wt_ = wt_ * wt_ * (3 - 2 * wt_) * np.where(sel_l, eout_, 0.0)
                Pc_[:, 0] += de_[0] * dl_ * wt_
                Pc_[:, 2] += de_[1] * dl_ * wt_
                msg_ = ', tip drawn %+.3f m' % dl_
            print(
                'creature: conform arm %s, pushed out up to %.3f m, %d points%s'
                % ('L' if sx_ > 0 else 'R', float(off_.max()), int((w_l > 0).sum()), msg_)
            )
    me.vertices.foreach_set('co', Pc_.ravel())
    me.update()
    if 'paint_at' in me.attributes and CF_.get('repaint', True):
        A_ = np.zeros(len(me.vertices) * 3)
        me.attributes['paint_at'].data.foreach_get('vector', A_)
        A_ = A_.reshape(-1, 3)
        A_ += Pc_ - P0_
        for ax_ in (0, 1):
            m_ = ~np.isnan(PNT_[:, ax_])
            A_[m_, ax_] = np.where(
                np.abs(Pc_[m_, ax_] - PNT_[m_, ax_]) > 1e-9, A_[m_, ax_] - (Pc_[m_, ax_] - PNT_[m_, ax_]), A_[m_, ax_]
            )
        me.attributes['paint_at'].data.foreach_set('vector', A_.ravel())
        me.update()
    D_ = Pc_ - P0_

    def _mv(c):
        i_ = np.argsort(((P0_ - np.array(c, float)) ** 2).sum(1))[:24]
        return D_[i_].mean(0)

    for Sh in S.get('shapes', []):
        if 'c' not in Sh or not (Sh.get('socket') or Sh.get('name') in CF_.get('follow', [])):
            continue
        c0 = np.array(Sh['c'], float)
        d = _mv(c0)
        if Sh.get('mirror'):
            dr = _mv(c0 * [-1, 1, 1])
            d = (d + dr * [-1, 1, 1]) / 2
        Sh['c'] = [float(v) for v in c0 + d]
    print(
        'creature: conform moved %d shapes with the skin'
        % sum(
            1
            for Sh in S.get('shapes', [])
            if 'c' in Sh and (Sh.get('socket') or Sh.get('name') in CF_.get('follow', []))
        )
    )
for Sw in S.get('swell', []):
    if Sw.get('after') == 'conform':
        _swell(Sw)


def judge_flat_cut(A_, C_, N_, bi_, bm_, bx_, nt_, out_):
    if bi_ in S.get('flat_cut_ok', []):
        return
    lo_ = np.array(bx_[0::2], float)
    hi_ = np.array(bx_[1::2], float)
    on_ = np.zeros(nt_, bool)
    for ax_ in range(3):
        o1_, o2_ = [k for k in range(3) if k != ax_]
        inr_ = (C_[:, o1_] > lo_[o1_]) & (C_[:, o1_] < hi_[o1_]) & (C_[:, o2_] > lo_[o2_]) & (C_[:, o2_] < hi_[o2_])
        for pl_, sg_ in ((lo_[ax_], -1.0), (hi_[ax_], 1.0)):
            on_ |= (
                inr_ & (np.abs(C_[:, ax_] - pl_) < 0.002) & (N_[:, ax_] * -sg_ > 0.9)
            )
    if not on_.any():
        return
    rim_ = 0.0
    at_ = np.zeros(3)
    nr_ = 0
    for e_ in bm_.edges:
        if len(e_.link_faces) != 2:
            continue
        f0_, f1_ = e_.link_faces
        if on_[f0_.index] == on_[f1_.index] or f0_.normal.dot(f1_.normal) > 0.819:
            continue
        rim_ += e_.calc_length()
        at_ += np.array((e_.verts[0].co + e_.verts[1].co) / 2)
        nr_ += 1
    if rim_ > float(S.get('flat_cut_max', 0.02)):
        out_.append((bi_, float(A_[on_].sum()), rim_, at_ / max(nr_, 1)))


def _flat_cuts():
    me_ = body.data
    nt_ = len(me_.polygons)
    if not nt_ or not R.get('boxes'):
        return []
    C_ = np.zeros(nt_ * 3)
    me_.polygons.foreach_get('center', C_)
    C_ = C_.reshape(-1, 3)
    N_ = np.zeros(nt_ * 3)
    me_.polygons.foreach_get('normal', N_)
    N_ = N_.reshape(-1, 3)
    A_ = np.zeros(nt_)
    me_.polygons.foreach_get('area', A_)
    bm_ = bmesh.new()
    bm_.from_mesh(me_)
    bm_.edges.ensure_lookup_table()
    out_ = []
    for bi_, bx_ in enumerate(R.get('boxes', [])):
        judge_flat_cut(A_, C_, N_, bi_, bm_, bx_, nt_, out_)
    bm_.free()
    return out_


for bi_, a_, rim_, at_ in _flat_cuts():
    print(
        'creature: WARNING flat cut (L906): remove box %d left %.1f cm2 of flat skin with %.1f cm of hard rim round it (about [%.3f, %.3f, %.3f]): a slab with corners that reads as bumps; round it with a swell "onto" (or list it in "flat_cut_ok")'
        % (bi_, a_ * 1e4, rim_ * 100, *at_)
    )


def _ear_check():
    if S.get('ears_ok') or not any(Sh.get('socket') for Sh in S.get('shapes', [])):
        return
    P_ = np.zeros(len(body.data.vertices) * 3)
    body.data.vertices.foreach_get('co', P_)
    P_ = P_.reshape(-1, 3)
    top_ = float(P_[:, 2].max())
    z_ = top_ - 0.02 * float(S.get('height', 1.0)) / 1.75
    B_ = P_[np.abs(P_[:, 2] - z_) < 0.004 * max(float(S.get('height', 1.0)) / 1.75, 0.2)]
    if len(B_) < 20 or (np.abs(B_[:, 0]) < 0.15 * np.abs(B_[:, 0]).max()).any():
        return
    for sg_ in (1.0, -1.0):
        E_ = B_[B_[:, 0] * sg_ > 0]
        if len(E_) < 8:
            continue
        w_ = float(np.ptp(E_[:, 0]))
        d_ = float(np.ptp(E_[:, 1]))
        print('creature: ear %s at z %.3f: %.3f wide, %.3f deep (L935)' % ('left' if sg_ > 0 else 'right', z_, w_, d_))
        if w_ > 0 and d_ > float(S.get('ear_depth', 0.6)) * w_:
            raise SystemExit(
                'creature: the %s ear is a fin %.0f%% as deep as it is wide (L935): thin it front to back with a swell ("scale": [1, 0.5, 1]) and paint it from the front and back (paint_shift with "n"), or "ears_ok": "why"'
                % ('left' if sg_ > 0 else 'right', 100 * d_ / w_)
            )


_ear_check()


def judge_thighs(T_, hw_, p1_, zt_):
    for sg_ in (1.0, -1.0):
        X_ = np.sort(T_[T_[:, 0] * sg_ > 0][:, 0] * sg_)
        if len(X_) < 5:
            continue
        rs_ = np.split(X_, np.nonzero(np.diff(X_) > 0.02)[0] + 1)
        lx_ = abs(float(p1_[0]))
        run_ = min(rs_, key=lambda r_: 0.0 if r_[0] <= lx_ <= r_[-1] else min(abs(r_[0] - lx_), abs(r_[-1] - lx_)))
        tw_ = float(run_[-1] - run_[0])
        print(
            'creature: thigh %s at z %.3f is %.3f wide, %.0f%% of the hips (%.3f) (L936)'
            % ('left' if sg_ > 0 else 'right', zt_, tw_, 100 * tw_ / hw_, hw_)
        )
        if tw_ < float(S.get('thigh_share', 0.33)) * hw_:
            raise SystemExit(
                'creature: the %s thigh is %.0f%% of the hips\' width (L936): fill it with a swell ("scale" over 1, "move" toward the middle), or "thigh_ok": "why"'
                % ('left' if sg_ > 0 else 'right', 100 * tw_ / hw_)
            )


def _thigh_check():
    if S.get('thigh_ok') or not S.get('hands'):
        return
    lg_ = [L_ for L_ in S.get('limbs', []) if L_.get('name') == 'leg' and L_.get('carved')]
    if not lg_:
        return
    p0_, p1_ = lg_[0]['pts'][0], lg_[0]['pts'][1]
    P_ = np.zeros(len(body.data.vertices) * 3)
    body.data.vertices.foreach_get('co', P_)
    P_ = P_.reshape(-1, 3)
    H_ = P_[np.abs(P_[:, 2] - p0_[2]) < 0.006]
    zt_ = 0.5 * (p0_[2] + p1_[2])
    T_ = P_[np.abs(P_[:, 2] - zt_) < 0.006]
    if len(H_) < 10 or len(T_) < 10:
        return
    hx_ = np.sort(H_[:, 0])
    hr_ = np.split(hx_, np.nonzero(np.diff(hx_) > 0.02)[0] + 1)
    hr_ = [r_ for r_ in hr_ if r_[0] <= 0 <= r_[-1]] or [hx_]
    hw_ = float(hr_[0][-1] - hr_[0][0])
    judge_thighs(T_, hw_, p1_, zt_)


_thigh_check()

PFL_ = S.get('prop_follow') or []
if PFL_:
    if len(body.data.vertices) != len(PRE_):
        raise SystemExit(
            'creature: prop_follow cannot read how the skin moved: a "shell" swell merged points (L919); give the props their places after the shell'
        )
    Pn_ = np.zeros(len(body.data.vertices) * 3)
    body.data.vertices.foreach_get('co', Pn_)
    Dn_ = Pn_.reshape(-1, 3) - PRE_

    def _mvp(c):
        i_ = np.argsort(((PRE_ - np.array(c, float)) ** 2).sum(1))[:24]
        return Dn_[i_].mean(0)

    nf_ = 0
    for Pr in S.get('props', []):
        if Pr['name'] not in PFL_:
            continue
        for Pt in Pr['parts']:
            if 'pts' in Pt:
                Q_ = np.array(Pt['pts'], float)
                M_ = np.array([_mvp(q) for q in Q_])
                for _ in range(6):
                    if Pt.get('closed'):
                        M_ = 0.5 * M_ + 0.25 * (np.roll(M_, 1, 0) + np.roll(M_, -1, 0))
                    elif len(M_) > 2:
                        M_[1:-1] = 0.5 * M_[1:-1] + 0.25 * (M_[:-2] + M_[2:])
                Pt['pts'] = (Q_ + M_).tolist()
            if 'c' in Pt:
                Pt['c'] = [float(v) for v in np.array(Pt['c'], float) + _mvp(Pt['c'])]
        nf_ += 1
    print('creature: %d props follow the reshaped body' % nf_)
for T_ in S.get('toes', []):
    me = body.data
    me.update()
    Pt_ = np.zeros(len(me.vertices) * 3)
    me.vertices.foreach_get('co', Pt_)
    Pt_ = Pt_.reshape(-1, 3)
    Nt_ = np.zeros(len(me.vertices) * 3)
    me.vertices.foreach_get('normal', Nt_)
    Nt_ = Nt_.reshape(-1, 3)
    n_t = int(T_.get('n', 4))
    dp_ = float(T_.get('depth', 0.008))
    gw_ = float(T_.get('w', 0.004))
    moved_ = 0
    for sx_ in (1, -1) if T_.get('mirror', True) else (1,):
        c_ = np.array(T_['c'], float) * [sx_, 1, 1]
        r_ = np.array(T_['r'], float)
        q_ = np.sqrt((((Pt_ - c_) / r_) ** 2).sum(1))
        e_ = np.clip(1 - q_, 0, 1)
        e_ = e_ * e_ * (3 - 2 * e_)
        gx_ = c_[0] + r_[0] * (2 * np.arange(1, n_t) / n_t - 1)
        dx_ = np.min(np.abs(Pt_[:, 0][:, None] - gx_[None, :]), axis=1)
        push_ = dp_ * np.exp(-((dx_ / gw_) ** 2)) * e_
        push_ = push_ * np.clip((Nt_[:, 2] + 0.7) / 0.5, 0.0, 1.0)
        Pt_ = Pt_ - Nt_ * push_[:, None]
        moved_ += int((push_ > 1e-4).sum())
    me.vertices.foreach_set('co', Pt_.ravel())
    me.update()
    print('creature: toes, %d grooves a foot, %d points pressed' % (n_t - 1, moved_))

for Pm in S.get('paint_smooth', []):
    me = body.data
    if 'paint_at' not in me.attributes:
        raise SystemExit('creature: paint_smooth needs a body painted per point (paint_at)')
    nv_ = len(me.vertices)
    Pp_ = np.zeros(nv_ * 3)
    me.vertices.foreach_get('co', Pp_)
    Pp_ = Pp_.reshape(-1, 3)
    q_ = np.sqrt((((Pp_ - np.array(Pm['c'], float)) / np.array(Pm['r'], float)) ** 2).sum(1))
    f_ = np.clip((1.0 - q_) * 3.0, 0.0, 1.0)[:, None]
    E_ = np.zeros(len(me.edges) * 2, int)
    me.edges.foreach_get('vertices', E_)
    E_ = E_.reshape(-1, 2)
    on_ = (f_[E_[:, 0], 0] > 0) | (f_[E_[:, 1], 0] > 0)
    E_ = E_[on_]
    A_ = np.zeros(nv_ * 3)
    me.attributes['paint_at'].data.foreach_get('vector', A_)
    A_ = A_.reshape(-1, 3)
    deg_ = np.bincount(E_.ravel(), minlength=nv_).astype(float)[:, None]
    for _ in range(int(Pm.get('iters', 30))):
        S_ = np.zeros_like(A_)
        np.add.at(S_, E_[:, 0], A_[E_[:, 1]])
        np.add.at(S_, E_[:, 1], A_[E_[:, 0]])
        M_ = np.where(deg_ > 0, S_ / np.maximum(deg_, 1), A_)
        A_ = A_ + 0.5 * f_ * (M_ - A_)
    me.attributes['paint_at'].data.foreach_set('vector', A_.ravel())
    me.update()
    if Pm.get('normals') and 'paint_n' in me.attributes:
        N_ = np.zeros(nv_ * 3)
        me.attributes['paint_n'].data.foreach_get('vector', N_)
        N_ = N_.reshape(-1, 3)
        for _ in range(int(Pm.get('iters', 30))):
            S_ = np.zeros_like(N_)
            np.add.at(S_, E_[:, 0], N_[E_[:, 1]])
            np.add.at(S_, E_[:, 1], N_[E_[:, 0]])
            M_ = np.where(deg_ > 0, S_ / np.maximum(deg_, 1), N_)
            N_ = N_ + 0.5 * f_ * (M_ - N_)
            N_ /= np.maximum(np.linalg.norm(N_, axis=1), 1e-9)[:, None]
        me.attributes['paint_n'].data.foreach_set('vector', N_.ravel())
        me.update()
    if Pm.get(
        'skin'
    ):
        for _ in range(int(Pm.get('skin_iters', 6))):
            S_ = np.zeros_like(Pp_)
            np.add.at(S_, E_[:, 0], Pp_[E_[:, 1]])
            np.add.at(S_, E_[:, 1], Pp_[E_[:, 0]])
            M_ = np.where(deg_ > 0, S_ / np.maximum(deg_, 1), Pp_)
            Pp_ = Pp_ + 0.5 * f_ * (M_ - Pp_)
        me.vertices.foreach_set('co', Pp_.ravel())
        me.update()
    print(
        'creature: paint_smooth at %s smoothed the painting%s of %d points'
        % (Pm['c'], ' and skin' if Pm.get('skin') else '', int((f_[:, 0] > 0).sum()))
    )
for Ps in S.get('paint_shift', []):
    me = body.data
    if 'paint_at' not in me.attributes or me.attributes['paint_at'].domain != 'POINT':
        raise SystemExit('creature: paint_shift needs a body painted per point (paint_at)')
    Pp_ = np.zeros(len(me.vertices) * 3)
    me.vertices.foreach_get('co', Pp_)
    Pp_ = Pp_.reshape(-1, 3)
    q_ = np.sqrt((((Pp_ - np.array(Ps['c'], float)) / np.array(Ps['r'], float)) ** 2).sum(1))
    t_ = np.clip(1.0 - q_, 0.0, 1.0)
    f_ = np.clip(t_ * 3.0, 0.0, 1.0)[:, None]
    A_ = np.zeros(len(me.vertices) * 3)
    me.attributes['paint_at'].data.foreach_get('vector', A_)
    A_ = A_.reshape(-1, 3)
    A_ = A_ + f_ * np.array(Ps.get('by', [0, 0, 0]), float)
    me.attributes['paint_at'].data.foreach_set('vector', A_.ravel())
    me.update()
    if Ps.get('n') and 'paint_n' in me.attributes:
        N_ = np.zeros(len(me.vertices) * 3)
        me.attributes['paint_n'].data.foreach_get('vector', N_)
        N_ = N_.reshape(-1, 3)
        n_ = np.array(Ps['n'], float)
        n_ /= np.linalg.norm(n_)
        N_ = N_ * (1 - f_) + f_ * n_
        N_ /= np.maximum(np.linalg.norm(N_, axis=1), 1e-9)[:, None]
        me.attributes['paint_n'].data.foreach_set('vector', N_.ravel())
        me.update()
    print('creature: paint_shift at %s moved the painting of %d points' % (Ps['c'], int((f_[:, 0] > 0).sum())))

_meb = body.data
if 'paint_n' in _meb.attributes:
    _N = np.zeros(len(_meb.vertices) * 3)
    _meb.attributes['paint_n'].data.foreach_get('vector', _N)
    _N = _N.reshape(-1, 3)
    _hz = np.hypot(_N[:, 0], _N[:, 1])
    _up = _hz < 0.12
    if _up.any():
        _P = np.zeros(len(_meb.vertices) * 3)
        _meb.vertices.foreach_get('co', _P)
        _P = _P.reshape(-1, 3)
        _d = _P[:, :2] - _P[:, :2].mean(0)
        _d = np.where(np.linalg.norm(_d, axis=1)[:, None] > 1e-6, _d, np.array([0.0, -1.0]))
        _d /= np.linalg.norm(_d, axis=1)[:, None]
        _h = np.where(_hz[:, None] > 1e-3, _N[:, :2] / np.maximum(_hz, 1e-9)[:, None], _d)
        _N[_up, :2] = 0.12 * _h[_up]
        _N[_up, 2] = np.sign(_N[_up, 2] + 1e-9) * np.sqrt(1 - 0.12**2)
        _meb.attributes['paint_n'].data.foreach_set('vector', _N.ravel())
        _meb.update()
        print('creature: %d points painted as facing straight up or down turned toward their side' % int(_up.sum()))

for Rg in S.get('rigid', []):
    me = body.data
    Pr_ = np.zeros(len(me.vertices) * 3)
    me.vertices.foreach_get('co', Pr_)
    Pr_ = Pr_.reshape(-1, 3)
    cy = Rg['cyl']
    ax_ = 'xyz'.index(cy.get('axis', 'x'))
    d_ = Pr_ - np.array(cy['c'], float)
    rad = np.sqrt((d_**2).sum(1) - d_[:, ax_] ** 2)
    sel = (rad < cy['r']) & (np.abs(d_[:, ax_]) < cy['half'])
    if 'above' in Rg:
        sel &= Pr_[:, 2] > float(Rg['above'])
    if not sel.any():
        raise SystemExit('creature: rigid part %s holds no carved point' % Rg['name'])
    o = body.copy()
    o.data = body.data.copy()
    o.name = 'rigid_' + Rg['name']
    o.data.name = o.name
    sc.collection.objects.link(o)
    for ob_, drop in ((o, ~sel), (body, sel)):
        bm = bmesh.new()
        bm.from_mesh(ob_.data)
        bm.verts.ensure_lookup_table()
        bmesh.ops.delete(bm, geom=[bm.verts[i] for i in np.nonzero(drop)[0]], context='VERTS')
        rim = [e_ for e_ in bm.edges if e_.is_boundary]
        if rim:
            bmesh.ops.triangulate(bm, faces=bmesh.ops.holes_fill(bm, edges=rim, sides=0)['faces'])
        bm.to_mesh(ob_.data)
        bm.free()
        ob_.data.update()
    for g in list(o.vertex_groups):
        o.vertex_groups.remove(g)
    o['bone'] = Rg['bone']
    print('creature: rigid part %s, %d points on %s' % (o.name, int(sel.sum()), Rg['bone']))
