import os
import json
import argparse
import numpy as np
from PIL import Image
from scipy import ndimage
from skimage import measure

ap = argparse.ArgumentParser()
ap.add_argument('front')
ap.add_argument('side')
ap.add_argument('back')
ap.add_argument('out')
ap.add_argument('--height', type=float, default=1.72)
ap.add_argument('--res', type=float, default=None)
ap.add_argument('--power', type=float, default=2.2)
ap.add_argument('--back-tol', type=float, default=0.02)
ap.add_argument('--side-faces', default='left')
ap.add_argument('--consist', type=float, default=0.0)
ap.add_argument('--tail-below', type=float, default=0.0)
ap.add_argument('--consist-above', type=float, default=0.6)
ap.add_argument('--extra', nargs='*', default=[])
ap.add_argument('--extra-tol', type=float, default=0.015)
ap.add_argument('--keep', nargs='*', default=[])
ap.add_argument('--register', action='store_true')
ap.add_argument('--limb', type=float, default=1.15)
ap.add_argument('--loose', type=float, default=0.0)
ap.add_argument('--limb-mid', type=float, default=0.0)
ap.add_argument('--link', action='store_true')
ap.add_argument('--loose-tall', type=float, default=0.08)
ap.add_argument('--sigma', type=float, default=1.0)
ap.add_argument('--zsigma', type=float, default=0.0)
ap.add_argument('--fur', default='')
ap.add_argument('--fur-tol', type=float, default=40.0)
ap.add_argument('--tail-carve', action='store_true')
ap.add_argument('--crumb', type=float, default=0.02)
ap.add_argument('--tail-above', type=float, default=0.0)
ap.add_argument('--tail-views', default='fs')
ap.add_argument('--tail-behind', type=float, default=0.0)
ap.add_argument('--tail-tip', nargs=2, default=None)
ap.add_argument('--tail-grow', default='15,9')
ap.add_argument('--votes', type=int, default=2)
ap.add_argument('--narrow', action='append', default=[])
ap.add_argument('--narrow-ease', type=float, default=0.0)
ap.add_argument('--hollow', action='append', default=[])
ap.add_argument('--pad-top', action='append', default=[])
ap.add_argument('--barrel', action='append', default=[])
ap.add_argument('--spikes', type=float, default=0.0)
ap.add_argument('--leg-xmax', type=float, default=0.0)
ap.add_argument('--body-from', default='')
ap.add_argument('--tail-round', default='')
ap.add_argument('--mid', action='append', default=[])
ap.add_argument('--body-dump', default='')
A = ap.parse_args()
NARROW_EASE = A.narrow_ease or 0.06
RES_PER_H = 230
if A.res is None:
    A.res = min(0.004, A.height / RES_PER_H)
os.makedirs(A.out, exist_ok=True)
H = A.height


def nearest_leg(run, lo, hi, was):
    k = int(abs(was[1] - run[0]) < abs(was[0] - run[0]))
    legs = [None, None]
    legs[k] = run
    if lo - 0.02 <= was[1 - k] <= hi + 0.02:
        legs[1 - k] = run
    return legs


def load(p, name):
    a = np.asarray(Image.open(p).convert('RGBA'))
    m = a[..., 3] > 128
    lab, n = ndimage.label(m)
    if n > 1:
        sz = ndimage.sum(m, lab, range(1, n + 1))
        big = 1 + int(np.argmax(sz))
        bx = np.nonzero((lab == big).any(0))[0]
        ok = [
            i
            for i, sl in enumerate(ndimage.find_objects(lab), 1)
            if i == big
            or (
                sl[1].start > 0
                and sl[1].stop < m.shape[1]
                and sl[1].start >= bx.min()
                and sl[1].stop - 1 <= bx.max()
                and sz[i - 1] >= sz.max() * 0.002
            )
        ]
        m = np.isin(lab, ok)
    ys, xs = np.nonzero(m)
    a = a[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]
    m = m[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]
    x0_ = int(xs.min())
    for pt_ in A.pad_top:
        v_, px_ = pt_.split(':')
        if v_ == name:
            px_ = int(px_)
            a = np.concatenate([np.zeros((px_,) + a.shape[1:], a.dtype), a])
            m = np.concatenate([np.zeros((px_, m.shape[1]), bool), m])
    idx = ndimage.distance_transform_edt(~m, return_distances=False, return_indices=True)
    rgb = a[..., :3][idx[0], idx[1]]
    Image.fromarray(np.dstack([rgb, np.full(m.shape, 255, np.uint8)])).save(os.path.join(A.out, name + '.png'))
    k = m.shape[0] / H
    t = m[int(m.shape[0] * 0.33) : int(m.shape[0] * 0.55)]
    c = float(np.mean([np.mean(np.nonzero(r)[0]) for r in t if r.any()]))
    for md_ in A.mid:
        if md_.split(':')[0] == name:
            c = float(md_.split(':')[1]) - x0_
    return m, k, c, rgb.astype(np.int16)


Mf, kf, cf, Cf = load(A.front, 'front')
Ms, ks, cs, Cs = load(A.side, 'side')
Mb, kb, cb, Cb = load(A.back, 'back')


def tailmask(F_, low, behind=None):
    """the tail: the biggest piece of fur in the low part of the view (hands hanging there are smaller pieces, kept).
    In the side view (`behind`, a mask of what lies behind the body's middle) the piece with most of itself behind:
    a hound's white paw hangs lower and bigger than its thin tail (a hound, 2026-11-10)"""
    f = F_ & low
    lab, n = ndimage.label(f)
    if n == 0:
        return f
    sz = ndimage.sum(f, lab, range(1, n + 1))
    if behind is not None:
        sz = ndimage.sum(f & behind, lab, range(1, n + 1))
    return lab == (1 + int(np.argmax(sz)))


FUR = [tuple(float(v) for v in c.split(',')) for c in A.fur.split(';') if c.strip()]


def furry(C, loose=False):
    if FUR:
        tol = A.fur_tol * (1.3 if loose else 1.0)
        return np.min([np.sqrt(((C - np.array(c)) ** 2).sum(-1)) for c in FUR], axis=0) < tol
    return (C[..., 2] - C[..., 0] > (8 if loose else 18)) & (C[..., 2] > (35 if loose else 55))


Ff, Fs = furry(Cf), furry(Cs)
if A.tail_below > 0:
    TM = {}
    sgn_ = -1 if A.side_faces == 'right' else 1
    cols = np.arange(Ms.shape[1])[None, :]
    behind = np.broadcast_to((cols - cs) * sgn_ > 0.03 * ks, Ms.shape)
    tg = A.tail_grow.split(',')
    gf, gs = int(tg[0]), int(tg[1])
    gsl, zl = (int(tg[2]), float(tg[3])) if len(tg) > 3 else (gs, 0.0)
    for nm_, M, C, grow in (('f', Mf, Cf, gf), ('s', Ms, Cs, gs), ('b', Mb, Cb, 0)):
        cut = int(M.shape[0] * (1 - A.tail_below))
        low = np.zeros_like(M)
        low[cut : int(M.shape[0] * (1 - A.tail_above))] = True
        TM[nm_] = tailmask(furry(C, True) & M, low, behind if nm_ == 's' else None)
        TM[nm_ + 'body'] = M.copy()
        if A.tail_behind > 0 and nm_ == 's':
            TM['s'] = M & low & np.broadcast_to((cols - cs) * sgn_ > A.tail_behind * ks, Ms.shape)
            lab_, n_ = ndimage.label(TM['s'])
            if n_ > 1:
                TM['s'] = lab_ == 1 + int(np.argmax(ndimage.sum(TM['s'], lab_, range(1, n_ + 1))))
        if not grow or nm_ not in A.tail_views:
            continue
        cutm = ndimage.binary_dilation(TM[nm_], iterations=grow)
        if nm_ == 's' and gsl > grow:
            row = int(round((H - zl) * ks))
            big = ndimage.binary_dilation(TM[nm_], iterations=gsl)
            cutm[row:] |= big[row:]
        M &= ~(low & cutm)
        M[:] = ndimage.binary_opening(M, iterations=1)
if A.tail_tip:
    T_ = np.array(json.load(open(A.tail_tip[0])))[-int(A.tail_tip[1]) - 1 :]
    cleared = 0
    for M, k_, c_, sx_ in ((Mf, kf, cf, 1), (Mb, kb, cb, -1)):
        yy, xx = np.mgrid[0 : M.shape[0], 0 : M.shape[1]]
        for (x0, _, z0, r0), (x1, _, z1, r1) in zip(T_[:-1], T_[1:]):
            for t in np.linspace(0, 1, 12):
                x, z, rr = x0 + (x1 - x0) * t, z0 + (z1 - z0) * t, r0 + (r1 - r0) * t
                d = (xx - (sx_ * x * k_ + c_)) ** 2 + (yy - (H - z) * k_) ** 2 < (rr * k_ + 2) ** 2
                cleared += int((M & d).sum())
                M &= ~d
    print('tail tip cleared %d pixels from the front and back' % cleared)
sgn = (
    -1 if A.side_faces == 'right' else 1
)


def runs(M):
    """per row, for every filled pixel: its run's middle and half width"""
    mid = np.full(M.shape, np.nan)
    half = np.full(M.shape, np.nan)
    for r in range(M.shape[0]):
        row = M[r]
        if not row.any():
            continue
        d = np.diff(np.concatenate([[0], row.astype(np.int8), [0]]))
        st = np.nonzero(d == 1)[0]
        en = np.nonzero(d == -1)[0]
        for a, b in zip(st, en):
            mid[r, a:b] = (a + b - 1) / 2
            half[r, a:b] = max((b - a) / 2, 0.5)
    return mid, half


fm, fh = runs(Mf)
sm, sh = runs(Ms)
Mbd = ndimage.binary_dilation(Mb, iterations=max(1, int(A.back_tol * kb)))
r = A.res
xs = np.arange(-(cf + 2) / kf, (Mf.shape[1] - cf + 2) / kf, r)
ys = np.arange(-(max(cs, Ms.shape[1] - cs) + 2) / ks, (max(cs, Ms.shape[1] - cs) + 2) / ks, r)
zs = np.arange(-2 * r, H + 2 * r, r)
BARREL = []
for bb_ in A.barrel:
    q_ = bb_.split(',')
    y0, y1, zr, qq = [float(x_) for x_ in q_[:4]]
    pr = np.array([float(x_) for x_ in q_[4].split(':')])
    cw_ = float(q_[5]) if len(q_) > 5 else 0.0
    tw_ = float(q_[6]) if len(q_) > 6 else 0.0
    lg_ = (
        float(q_[7]) if len(q_) > 7 else 0.0
    )
    wc_ = (
        float(q_[8]) if len(q_) > 8 else 0.0
    )
    ht_ = (
        float(q_[9]) if len(q_) > 9 else 0.0
    )
    rr = int((H - zr) * kf)
    W = fh[rr][Mf[rr]].max() / kf if Mf[rr].any() else 0.2
    csy_ = np.round(sgn * ys * ks + cs).astype(int)
    top = np.full(len(ys), np.nan)
    bot = np.full(len(ys), np.nan)
    rz = int((H - zr) * ks)
    for j, c_ in enumerate(csy_):
        if not (0 <= c_ < Ms.shape[1]) or not Ms[rz, c_]:
            continue
        col = Ms[:, c_]
        r0 = rz
        r1 = rz
        while r0 > 0 and col[r0 - 1]:
            r0 -= 1
        while r1 < len(col) - 1 and col[r1 + 1]:
            r1 += 1
        top[j] = H - r0 / ks
        bz = H - r1 / ks
        if bz > 0.6 * zr:
            bot[j] = bz
    leg = np.isfinite(top) & ~np.isfinite(bot)
    leg = ndimage.binary_dilation(
        leg, iterations=max(1, int(0.05 / r))
    )
    mid_ = (ys >= y0 + 0.3 * (y1 - y0)) & (ys <= y0 + 0.7 * (y1 - y0)) & np.isfinite(top)
    neck = np.isfinite(top) & (
        top > (np.percentile(top[mid_], 20) if mid_.any() else H) + 0.06
    )
    okt = np.isfinite(top) & ~neck & (ys >= y0) & (ys <= y1)
    if okt.sum() >= 2:
        top = np.where(neck, np.interp(ys, ys[okt], top[okt]), top)
    ok = np.isfinite(bot) & (ys >= y0) & (ys <= y1)
    if ok.sum() >= 2:
        bot = np.where(np.isfinite(top), np.interp(ys, ys[ok], bot[ok]), np.nan)
    n_ = max(1, int(0.05 / r))
    qy = ndimage.uniform_filter1d(np.where(leg, 6.0, qq), 2 * n_ + 1, mode='nearest')
    ew_ = 2 * max(1, int(0.06 / r)) + 1
    neckw = ndimage.uniform_filter1d(neck.astype(float), ew_, mode='nearest')
    legw = ndimage.uniform_filter1d(leg.astype(float), ew_, mode='nearest')
    r40_ = max(0, int((H - 0.4) * ks))
    rg_ = min(int((H - 0.05) * ks), Ms.shape[0] - 1)
    lab_, _ = ndimage.label(Ms[r40_:])
    gl_ = np.setdiff1d(np.unique(lab_[rg_ - r40_ :]), [0])
    gc_ = np.nonzero(np.isin(lab_, gl_).any(0))[0]
    hy_ = list(sgn * (gc_ - cs) / ks)
    hy_ = np.sort(hy_) if len(hy_) else np.array([y0, y1])
    ly0_, ly1_ = float(hy_[0]) - 0.06, float(hy_[-1]) + 0.06
    okb_ = np.isfinite(bot)
    botx = bot.copy()
    if okb_.any():
        botx = np.interp(ys, ys[okb_], bot[okb_])
    wm_ = np.inf
    if (
        wc_ > 0
    ):
        jm_ = np.nonzero(np.isfinite(top) & np.isfinite(bot) & (ys >= y0) & (ys <= y1))[0]
        if len(jm_):
            zt_, zb_ = np.nanmedian(top[jm_]), np.nanmedian(bot[jm_])
            ws_ = []
            for zq_ in np.linspace(zb_, zt_, 12):
                rq_ = int((H - zq_) * kf)
                if 0 <= rq_ < Mf.shape[0] and Mf[rq_].any():
                    cq_ = np.nonzero(Mf[rq_])[0]
                    ws_.append(max(abs(cq_[0] - cf), abs(cq_[-1] - cf)) / kf)
            if ws_:
                wm_ = wc_ * float(np.median(ws_))
    LT = None
    if lg_ != 0:
        LT = np.full((len(zs), 4, 4), np.nan)
        ym_ = (y0 + y1) / 2
        csy_ = np.round(sgn * ys * ks + cs).astype(int)
        oks_ = (csy_ >= 0) & (csy_ < Ms.shape[1])
        ccs_ = np.clip(csy_, 0, Ms.shape[1] - 1)
        cfx_ = np.round(xs * kf + cf).astype(int)
        okf_ = (cfx_ >= 0) & (cfx_ < Mf.shape[1])
        cbx_ = np.round(-xs * kb + cb).astype(int)
        okb2_ = (cbx_ >= 0) & (cbx_ < Mb.shape[1])

        def runs_(m_):
            d2_ = np.diff(np.r_[0, m_.astype(int), 0])
            return list(zip(np.nonzero(d2_ == 1)[0], np.nonzero(d2_ == -1)[0]))

        def pick_(inside_, sd_):
            m_ = inside_ & sd_
            d2_ = np.diff(np.r_[0, m_.astype(int), 0])
            a2_ = np.nonzero(d2_ == 1)[0]
            b2_ = np.nonzero(d2_ == -1)[0]
            if not len(a2_):
                return None
            w_ = int(np.argmax(b2_ - a2_))
            return ((xs[a2_[w_]] + xs[b2_[w_] - 1]) / 2, max((xs[b2_[w_] - 1] - xs[a2_[w_]]) / 2 + r / 2, r))

        RAW_ = []
        for iz_, z_ in enumerate(zs):
            rs2_ = int((H - z_) * ks)
            rf2_ = int((H - z_) * kf)
            rb2_ = int((H - z_) * kb)
            RAW_.append(None)
            if not (0 <= rs2_ < Ms.shape[0] and 0 <= rf2_ < Mf.shape[0]):
                continue
            lz_ = (ys >= ly0_) & (ys <= ly1_) & np.isfinite(botx) & (z_ < botx - 0.01) & oks_ & Ms[rs2_, ccs_]
            if not lz_.any():
                continue
            d_ = np.diff(np.r_[0, lz_.astype(int), 0])
            st_ = np.nonzero(d_ == 1)[0]
            en_ = np.nonzero(d_ == -1)[0]
            fin_ = okf_ & Mf[rf2_, np.clip(cfx_, 0, Mf.shape[1] - 1)]
            bin_ = (
                (okb2_ & Mb[rb2_, np.clip(cbx_, 0, Mb.shape[1] - 1)])
                if 0 <= rb2_ < Mb.shape[0]
                else np.zeros(len(xs), bool)
            )
            hh_ = []
            for hind_ in (0, 1):
                rr_ = sorted(
                    [
                        (a_, b_)
                        for a_, b_ in zip(st_, en_)
                        if int((ys[a_] + ys[b_ - 1]) / 2 >= ym_) == hind_ and ys[b_ - 1] - ys[a_] >= 0.03
                    ],
                    key=lambda r_: r_[1] - r_[0],
                    reverse=True,
                )[:2]
                hh_.append([(a_, b_, Cs[rs2_, ccs_[a_:b_]].sum(1).mean()) for a_, b_ in rr_])
            RAW_[iz_] = (hh_, fin_, bin_)
        for hind_ in (0, 1):
            dd_ = [ys[max(q_[:2]) - 1] - ys[min(q_[:2])] for R_ in RAW_ if R_ is not None for q_ in R_[0][hind_][:1]]
            if not dd_:
                continue
            dm_ = 0.45 * float(np.median(dd_))
            for R_ in RAW_:
                if R_ is not None:
                    R_[0][hind_] = [q_ for q_ in R_[0][hind_] if ys[q_[1] - 1] - ys[q_[0]] >= dm_]
        for hind_ in (0, 1):
            two_ = [iz_ for iz_ in range(len(zs)) if RAW_[iz_] is not None and len(RAW_[iz_][0][hind_]) == 2]
            vote_ = 0
            for iz_ in two_:
                (a0_, b0_, l0_), (a1_, b1_, l1_) = sorted(RAW_[iz_][0][hind_])
                vote_ += 1 if l0_ >= l1_ else -1
            nlo_ = vote_ >= 0

            def seg_(iz_, prev_):
                rr_ = sorted((a_, b_) for a_, b_, _ in RAW_[iz_][0][hind_])
                out_ = [None, None]
                ab_ = lambda a_, b_: ((ys[a_] + ys[b_ - 1]) / 2, max((ys[b_ - 1] - ys[a_]) / 2 + r / 2, r))
                if len(rr_) == 2:
                    lo_, hi_ = ab_(*rr_[0]), ab_(*rr_[1])
                    out_ = [lo_, hi_] if nlo_ else [hi_, lo_]
                elif prev_[0] is not None and prev_[1] is not None:
                    a_, b_ = rr_[0]
                    lo_, hi_ = ys[a_], ys[b_ - 1]
                    pl_, ph_ = min(prev_), max(prev_)
                    spans_ = lo_ <= pl_ + 0.02 and hi_ >= ph_ - 0.02
                    if ph_ - pl_ > 0.04 and spans_:
                        md_ = (pl_ + ph_) / 2
                        sl_ = ((lo_ + md_) / 2, (md_ - lo_) / 2 + r / 2)
                        sh_ = ((md_ + hi_) / 2, (hi_ - md_) / 2 + r / 2)
                        out_ = [sl_, sh_] if prev_[0] <= prev_[1] else [sh_, sl_]
                    else:
                        out_ = nearest_leg(ab_(a_, b_), lo_, hi_, prev_)
                else:
                    c_ = ab_(*rr_[0])
                    out_ = [c_, c_]
                return out_

            iz2_ = [iz_ for iz_ in range(len(zs)) if RAW_[iz_] is not None and RAW_[iz_][0][hind_]]
            if not iz2_:
                continue
            low_ = [iz_ for iz_ in two_ if 0.08 <= zs[iz_] <= 0.3]
            anc_ = low_[len(low_) // 4] if low_ else (two_[len(two_) // 2] if two_ else iz2_[0])
            ia_ = iz2_.index(anc_)
            for order_ in (iz2_[ia_:], iz2_[: ia_ + 1][::-1]):
                prev_ = [None, None]
                for iz_ in order_:
                    hh_, fin_, bin_ = RAW_[iz_]
                    sg_ = seg_(iz_, prev_)
                    for k_ in (0, 1):
                        if sg_[k_] is None:
                            continue
                        yc_, yw_ = sg_[k_]
                        if prev_[k_] is not None and abs(yc_ - prev_[k_]) > 0.06:
                            continue
                        sx_ = lg_ if k_ == 0 else -lg_
                        xr_ = pick_(bin_ if (hind_ and bin_.any()) else fin_, (xs * sx_) > 0)
                        if hind_:
                            ri_ = runs_(fin_ & ((xs * sx_) > 0))
                            if len(ri_) >= 2:
                                ri_ = sorted(ri_, key=lambda q_: abs(xs[q_[0]] + xs[q_[1] - 1]))[0]
                                if xs[ri_[1] - 1] - xs[ri_[0]] >= 0.035 and abs(xs[ri_[0]] + xs[ri_[1] - 1]) / 2 > 0.05:
                                    xr_ = (
                                        (xs[ri_[0]] + xs[ri_[1] - 1]) / 2,
                                        max((xs[ri_[1] - 1] - xs[ri_[0]]) / 2 + r / 2, r),
                                    )
                        if xr_ is None:
                            continue
                        if len(hh_[hind_]) == 2 or prev_[1 - k_] is not None:
                            prev_[k_] = yc_
                        xw2_ = min(xr_[1], 1.25 * yw_)
                        xo_ = xr_[0] + np.sign(xr_[0]) * (xr_[1] - xw2_)
                        LT[iz_, 2 * hind_ + k_] = (xo_, xw2_, yc_, yw_)
        anyz_ = np.nonzero(np.isfinite(LT[:, :, 0]).any(1))[0]
        wn_ = max(1, int(0.04 / r))
        PX_ = np.array([np.nan] * 4)
        for lgi_ in range(4):
            q_ = LT[:, lgi_, 0]
            q_ = q_[np.isfinite(q_) & (zs < 0.3)]
            if len(q_):
                PX_[lgi_] = float(np.median(q_))
        for lgi_ in range(4):
            okz_ = np.nonzero(np.isfinite(LT[:, lgi_, 0]))[0]
            if len(okz_) < 6 or not len(anyz_) or zs[okz_[0]] > 0.15:
                p_ = lgi_ ^ 1
                okp_ = np.isfinite(LT[:, p_, 0])
                LT[:, lgi_] = np.nan
                LT[okp_, lgi_] = LT[okp_, p_]
                if okp_.any():
                    LT[okp_, lgi_, 0] = PX_[lgi_] if np.isfinite(PX_[lgi_]) else -LT[okp_, p_, 0]
                okz_ = np.nonzero(np.isfinite(LT[:, lgi_, 0]))[0]
                if len(okz_) < 6:
                    LT[:, lgi_] = np.nan
                    continue
            ztop_ = np.nanmax(np.where((ys >= ly0_) & (ys <= ly1_), botx, np.nan)) + 0.02
            izt_ = int(np.searchsorted(zs, ztop_)) if np.all(np.diff(zs) > 0) else anyz_[-1]
            rows_ = np.arange(anyz_[0], max(anyz_[-1], min(izt_, len(zs) - 1)) + 1)
            zz_ = zs[okz_]
            new_ = np.full((len(rows_), 4), np.nan)
            for c_ in (0, 2):
                vv_ = LT[okz_, lgi_, c_]
                cf_ = np.polyfit(zz_, vv_, 2)
                res_ = np.abs(np.polyval(cf_, zz_) - vv_)
                keep_ = res_ <= max(2.5 * np.median(res_), r)
                if keep_.sum() >= 6:
                    cf_ = np.polyfit(zz_[keep_], vv_[keep_], 2)
                new_[:, c_] = np.polyval(cf_, np.clip(zs[rows_], zz_.min(), zz_.max()))
                res_ = np.abs(np.polyval(cf_, zz_) - vv_)
                gd_ = res_ <= max(2.5 * np.median(res_), 2 * r)
                new_[okz_[gd_] - rows_[0], c_] = vv_[gd_]
            for c_ in (1, 3):
                col_ = LT[:, lgi_, c_]
                for k_, iz_ in enumerate(rows_):
                    w__ = col_[max(0, iz_ - wn_) : iz_ + wn_ + 1]
                    new_[k_, c_] = np.nanmedian(w__) if np.isfinite(w__).any() else np.nanmedian(col_)
                new_[:, c_] = np.maximum(new_[:, c_], 0.7 * np.nanmedian(col_))
            LT[:, lgi_] = np.nan
            LT[rows_, lgi_] = new_
        for a_, b_ in ((0, 1), (2, 3)):
            for c_ in (3,):
                m_ = np.fmax(LT[:, a_, c_], LT[:, b_, c_])
                LT[:, a_, c_] = np.where(np.isfinite(LT[:, a_, 0]), m_, np.nan)
                LT[:, b_, c_] = np.where(np.isfinite(LT[:, b_, 0]), m_, np.nan)
        if ht_ > 0:
            FT_ = np.array(
                [
                    [0, 1.45, 1.35, -0.25],
                    [0.07, 1.3, 1.2, -0.2],
                    [0.13, 1.0, 0.95, -0.1],
                    [0.2, 0.82, 0.78, 0],
                    [0.27, 1.12, 0.95, 0.12],
                    [0.35, 0.9, 0.72, 0.05],
                    [0.6, 0.9, 0.72, 0],
                    [0.68, 1.12, 0.95, -0.05],
                    [0.76, 1.05, 0.9, 0],
                    [0.86, 1.3, 1.05, 0],
                    [1.0, 1.7, 1.3, 0],
                    [1.3, 2.1, 1.55, 0],
                ]
            )
            HT_ = np.array(
                [
                    [0, 1.45, 1.35, -0.25],
                    [0.07, 1.3, 1.2, -0.2],
                    [0.13, 1.0, 0.95, -0.1],
                    [0.2, 0.82, 0.78, 0],
                    [0.27, 1.12, 0.95, 0.12],
                    [0.35, 0.9, 0.7, 0.08],
                    [0.56, 0.92, 0.7, 0.15],
                    [0.63, 1.3, 0.85, 0.35],
                    [0.7, 1.35, 0.9, 0.3],
                    [0.8, 1.45, 1.0, 0.1],
                    [1.0, 1.9, 1.3, 0],
                    [1.3, 2.3, 1.55, -0.1],
                ]
            )
            for lgi_ in range(4):
                ok_ = np.nonzero(np.isfinite(LT[:, lgi_, 0]))[0]
                if len(ok_) < 6:
                    continue
                zz_ = zs[ok_]
                yc0_ = float(np.median(LT[ok_[: max(3, len(ok_) // 6)], lgi_, 2]))
                zb_ = float(np.interp(yc0_, ys, botx)) if np.isfinite(botx).any() else float(zz_.max())
                mid_ = (zz_ > 0.3 * zb_) & (zz_ < 0.62 * zb_)
                c_ = float(np.clip(np.nanmedian(LT[ok_[mid_], lgi_, 3]) if mid_.any() else 0.04, 0.028, 0.06))
                T_ = HT_ if lgi_ >= 2 else FT_
                t_ = np.clip(zz_ / max(zb_, 0.2), 0, 1.3)
                fy_ = np.polyfit(zz_, LT[ok_, lgi_, 2], 1)
                fx_ = np.polyfit(zz_, LT[ok_, lgi_, 0], 1)
                LT[ok_, lgi_, 3] = 1.15 * c_ * np.interp(t_, T_[:, 0], T_[:, 1])
                LT[ok_, lgi_, 1] = 1.15 * c_ * np.interp(t_, T_[:, 0], T_[:, 2])
                LT[ok_, lgi_, 2] = np.polyval(fy_, zz_) + c_ * np.interp(t_, T_[:, 0], T_[:, 3])
                LT[ok_, lgi_, 0] = np.polyval(fx_, zz_)
                if A.leg_xmax > 0:
                    LT[ok_, lgi_, 0] = np.clip(LT[ok_, lgi_, 0], -A.leg_xmax, A.leg_xmax)
    BARREL.append((y0, y1, qy, pr, W, top, bot, neckw, legw, cw_, tw_, lg_, ly0_, ly1_, botx, wm_, LT))
LOOSE = np.zeros(Ms.shape, bool)
if A.loose > 0:
    LOOSE = Ms & (np.nan_to_num(sh) < np.nan_to_num(sh).max(1, keepdims=True) * 0.5)
    lab_, n_ = ndimage.label(LOOSE)
    for i_, sl_ in enumerate(ndimage.find_objects(lab_), 1):
        me_ = lab_ == i_
        t_, b_ = sl_[0].start, sl_[0].stop
        above = t_ > 0 and (Ms[t_ - 1] & me_[t_]).any()
        below = b_ < Ms.shape[0] and (Ms[b_] & me_[b_ - 1]).any()
        tall = b_ - t_
        foot = b_ > Ms.shape[0] - 0.02 * H * ks
        flat = sl_[1].stop - sl_[1].start > 2 * tall
        if foot or below or not above or flat or tall > A.loose_tall * H * ks:
            LOOSE[me_] = False
    print('loose ends: %d pixels of the side view' % LOOSE.sum())
F = np.full((len(xs), len(ys), len(zs)), -1.0, np.float32)
for iz, z in enumerate(zs):
    rf = int((H - z) * kf)
    rs = int((H - z) * ks)
    rb = int((H - z) * kb)
    if not (0 <= rf < Mf.shape[0] and 0 <= rs < Ms.shape[0]):
        continue
    cfx = np.round(xs * kf + cf).astype(int)
    okf = (cfx >= 0) & (cfx < Mf.shape[1])
    u = np.full(len(xs), np.inf)
    cc = np.clip(cfx, 0, Mf.shape[1] - 1)
    inn = okf & Mf[rf, cc]
    u[inn] = (cfx[inn] - fm[rf, cc[inn]]) / fh[rf, cc[inn]]
    if 0 <= rb < Mb.shape[0]:
        cbx = np.round(-xs * kb + cb).astype(int)
        okb = (cbx >= 0) & (cbx < Mb.shape[1])
        u[~(okb & Mbd[rb, np.clip(cbx, 0, Mb.shape[1] - 1)])] = np.inf
    csy = np.round(sgn * ys * ks + cs).astype(int)
    oks = (csy >= 0) & (csy < Ms.shape[1])
    v = np.full(len(ys), np.inf)
    cc = np.clip(csy, 0, Ms.shape[1] - 1)
    inn = oks & Ms[rs, cc]
    v[inn] = (csy[inn] - sm[rs, cc[inn]]) / sh[rs, cc[inn]]
    fhm = np.full(len(xs), np.inf)
    inn_f = np.isfinite(u)
    ccf = np.clip(cfx, 0, Mf.shape[1] - 1)
    fhm[inn_f] = fh[rf, ccf[inn_f]] / kf
    shm = np.full(len(ys), np.nan)
    inn_s = np.isfinite(v)
    ccs = np.clip(csy, 0, Ms.shape[1] - 1)
    shm[inn_s] = sh[rs, ccs[inn_s]] / ks
    dsm = np.full(len(ys), np.nan)
    dsm[inn_s] = (csy[inn_s] - sm[rs, ccs[inn_s]]) / ks
    U = np.abs(u)[:, None] ** A.power
    V = np.abs(v)[None, :] ** A.power
    for nb_ in A.narrow:
        q_ = [q if (':' in q or '^' in q) else float(q) for q in nb_.split(',')]
        y0, y1, z0, z1, w = q_[:5]
        if isinstance(w, str) and '^' in w:
            w0_, w1_ = (float(v) for v in w.split('^'))
            w = w0_ + (w1_ - w0_) * float(np.clip((z - z0) / max(z1 - z0, 1e-6), 0, 1))
        elif isinstance(w, str):
            w0_, w1_ = (float(v) for v in w.split(':'))
            w = w0_ + (w1_ - w0_) * np.clip((ys - y0) / max(y1 - y0, 1e-6), 0, 1)
        sz = 1 - np.clip(max(z0 - z, z - z1, 0) / NARROW_EASE, 0, 1)
        if sz <= 0:
            continue
        sy = (1 - np.clip(np.maximum(np.maximum(y0 - ys, ys - y1), 0) / NARROW_EASE, 0, 1)) * sz
        cap = w / np.maximum(sy, 1e-3) if A.narrow_ease else w + (1 - sy) * 10.0
        fin = np.isfinite(u)
        dx = np.full(len(xs), np.inf)
        dx[fin] = (cfx[fin] - fm[rf, np.clip(cfx, 0, Mf.shape[1] - 1)[fin]]) / kf
        if len(q_) > 5:
            dx[fin] = (
                xs[fin] - q_[5]
            )
        hh = np.minimum(np.where(fin, fh[rf, np.clip(cfx, 0, Mf.shape[1] - 1)] / kf, np.inf)[:, None], cap[None, :])
        U = np.maximum(
            np.broadcast_to(U, (len(xs), len(ys))),
            np.where((sy > 0)[None, :], np.abs(dx[:, None] / hh) ** A.power, 0.0),
        )
    for bb_ in BARREL:
        y0, y1, q, pr, W, top, bot, neck, legc, cw, tw, lg, ly0, ly1, botx, wm, LT = bb_
        t = (ys - y0) / max(y1 - y0, 1e-3)
        inb = (t >= 0) & (t <= 1) & np.isfinite(top) & np.isfinite(bot)
        wy = np.clip((t - 0.2) / 0.2, 0, 1) if cw > 0 else np.zeros(len(ys))
        wy = wy * wy * (3 - 2 * wy)
        neck = neck * (1 - wy)
        if not inb.any():
            continue
        pm = np.interp(np.clip(t, 0, 1), np.linspace(0, 1, len(pr)), pr)
        zm = (top + bot) / 2
        hz = np.maximum((top - bot) / 2, 1e-3)
        f = np.clip(1 - np.abs((z - zm) / hz) ** q, 0, 1) ** (1 / q)
        f = f + (1 - f) * np.where(z > zm, neck, legc)
        fin = np.isfinite(u)
        if not fin.any():
            continue
        W = np.abs(xs[fin]).max()
        W = min(W, wm)
        on = inb & (z >= bot - 0.005) & (z <= top + 0.005)
        rt = np.where(on[None, :], np.abs(xs)[:, None] / np.maximum(np.where(on, W * pm * f, 1.0)[None, :], 1e-4), 0.0)
        U = np.maximum(np.broadcast_to(U, (len(xs), len(ys))), rt**A.power)
        V = np.where(on[None, :], np.abs(v)[None, :] ** 6.0, V)
        if cw > 0:
            up_ = inb & (z > top - 0.005) & (wy > 0)
            cap_ = cw / np.maximum(wy, 1e-3)
            rt = np.where(up_[None, :], np.abs(xs)[:, None] / np.where(up_, cap_, 1.0)[None, :], 0.0)
            U = np.maximum(np.broadcast_to(U, (len(xs), len(ys))), rt**A.power)
        i_ = np.nonzero(inb)[0]
        i0, i1 = i_[0], i_[-1]
        lz0, lz1 = (
            ly0,
            ly1,
        )
        if lg != 0 and LT is not None:
            if np.isfinite(LT[iz, :2, 2]).any():
                lz0 = max(ly0, float(np.nanmin(LT[iz, :2, 2] - LT[iz, :2, 3])) - 0.03)
            if np.isfinite(LT[iz, 2:, 2]).any():
                lz1 = min(ly1, float(np.nanmax(LT[iz, 2:, 2] + LT[iz, 2:, 3])) + 0.03)
        for ie, side_, pe in ((i1, 1, pr[-1]), (i0, -1, pr[0])):
            d_ = (ys - ys[ie]) * side_
            zt = H if side_ > 0 else top[ie]
            if not ((-1.0 if (side_ > 0 and tw > 0) else bot[ie] - 0.005) <= z <= zt):
                continue
            out_ = (d_ > 0) & ((d_ < 0.3) | ((side_ > 0) & (tw > 0)))
            if side_ > 0 and tw > 0 and lg != 0 and z < bot[ie] - 0.005:
                out_ &= ys > lz1
            hw_ = (
                W * pe * np.sqrt(np.clip(1 - (d_ / 0.16) ** 2, 0.12, 1))
            )
            if (
                side_ > 0 and tw > 0
            ):
                hw_ = np.maximum(W * pe * np.sqrt(np.clip(1 - (d_ / 0.16) ** 2, 0, 1)), min(tw, W * pe))
            rt = np.where(out_[None, :], np.abs(xs)[:, None] / np.maximum(hw_[None, :], 1e-4), 0.0)
            U = np.maximum(np.broadcast_to(U, (len(xs), len(ys))), rt**A.power)
        if lg != 0 and LT is not None:
            lz = (ys >= lz0) & (ys <= lz1) & np.isfinite(botx) & (z < botx - 0.01)
            if lz.any():
                UL = np.full((len(xs), len(ys)), 2.0)
                for xc_, xw_, yc_, yw_ in LT[iz]:
                    if np.isfinite(xc_):
                        UL = np.minimum(UL, ((xs[:, None] - xc_) / xw_) ** 2 + ((ys[None, :] - yc_) / yw_) ** 2)
                U = np.where(lz[None, :], UL, np.broadcast_to(U, (len(xs), len(ys))))
                V = np.where(lz[None, :], 0.0, np.broadcast_to(V, (len(xs), len(ys))))
    if A.limb > 0:
        lim = fhm[:, None] * A.limb
        narrow = lim < shm[None, :] * 0.75
        if A.limb_mid > 0:
            midr = np.zeros(len(xs), bool)
            midr[inn_f] = np.abs(fm[rf, ccf[inn_f]] - cf) < fh[rf, ccf[inn_f]]
            lim = np.where(midr[:, None], fhm[:, None] * A.limb_mid, lim)
            narrow = lim < shm[None, :] * 0.75
        V = np.where(narrow, np.abs(dsm[None, :] / np.maximum(lim, 1e-4)) ** A.power, V)
    if A.loose > 0 and LOOSE[rs].any():
        lim = shm[None, :] * A.loose
        thin = inn_f[:, None] & (lim < fhm[:, None] * 0.75) & (inn_s & LOOSE[rs, ccs])[None, :]
        off = ((cfx - fm[rf, ccf]) / kf)[:, None]
        with np.errstate(invalid='ignore', divide='ignore'):
            U = np.where(thin, np.abs(off / np.maximum(lim, 1e-4)) ** A.power, U)
    sl = np.clip(1 - (U + V), -1, 1)
    if A.consist > 0:
        a = Ff[rf, np.clip(cfx, 0, Mf.shape[1] - 1)][:, None]
        b = Fs[rs, np.clip(csy, 0, Ms.shape[1] - 1)][None, :]
        if z > H * A.consist_above:
            sl = np.where((~a) & b, np.minimum(sl, -0.2 * A.consist), sl)
    F[:, :, iz] = sl
for hb_ in A.hollow:
    x0, x1, y0, y1, z0, z1 = [float(q) for q in hb_.split(',')]
    F[np.ix_((xs >= x0) & (xs <= x1), (ys >= y0) & (ys <= y1), (zs >= z0) & (zs <= z1))] = -1.0
OCC = np.argwhere(F > 0)
OCC = OCC[:: max(1, len(OCC) // 400000)]
OX, OY, OZ = xs[OCC[:, 0]], ys[OCC[:, 1]], zs[OCC[:, 2]]


def register(m, k, c, ang):
    g = 0.008
    nr = int(H / g) + 2
    nq = int(1.4 / g)
    rows = np.clip(((H - OZ) / g).astype(int), 0, nr - 1)
    sm = np.asarray(Image.fromarray(m.astype(np.uint8) * 255).resize((max(1, int(m.shape[1] / (k * g))), nr - 2))) > 127
    best = (-1, ang, 0)
    for a in np.arange(ang - 20, ang + 20.1, 2.0):
        t = np.radians(a)
        q = OX * np.cos(t) + OY * np.sin(t)
        P = np.zeros((nr, nq), bool)
        P[rows, np.clip((q / g + nq / 2).astype(int), 0, nq - 1)] = True
        for sh in range(-25, 26):
            I = np.zeros((nr, nq), bool)
            off = int(nq / 2 - c / (k * g)) + sh
            x0 = max(0, off)
            x1 = min(nq, off + sm.shape[1])
            if x1 <= x0:
                continue
            I[: sm.shape[0], x0:x1] = sm[:, x0 - off : x1 - off]
            iou = (P & I).sum() / max(1, (P | I).sum())
            if iou > best[0]:
                best = (iou, a, sh)
    iou, a, sh = best
    print('registered %.0f -> %.1f degrees, shift %+.3f m, outline %.3f' % (ang, a, -sh * g, iou))
    return np.radians(a), c - sh * g * k


EXTRAS = []
X3, Y3 = np.meshgrid(xs, ys, indexing='ij')
OUTV = np.zeros(F.shape, np.int8)
ap_votes = 2
for ev in A.extra:
    pth, ang = ev.rsplit(':', 1)
    t = np.radians(float(ang))
    a = np.asarray(Image.open(pth).convert('RGBA'))
    m = a[..., 3] > 128
    yy, xx = np.nonzero(m)
    a = a[yy.min() : yy.max() + 1, xx.min() : xx.max() + 1]
    m = m[yy.min() : yy.max() + 1, xx.min() : xx.max() + 1]
    if A.tail_below > 0:
        cut = int(m.shape[0] * (1 - A.tail_below))
        low = np.zeros_like(m)
        low[cut : int(m.shape[0] * (1 - A.tail_above))] = True
        m &= ~(low & ndimage.binary_dilation(tailmask(furry(a[..., :3].astype(np.int16), True) & m, low), iterations=9))
        m = ndimage.binary_opening(m, iterations=1)
    k = m.shape[0] / H
    tb = m[int(m.shape[0] * 0.33) : int(m.shape[0] * 0.55)]
    c = float(np.mean([np.mean(np.nonzero(rw)[0]) for rw in tb if rw.any()]))
    if A.register:
        t, c = register(m, k, c, float(ang))
        ang = '%.1f' % np.degrees(t)
    full = np.asarray(Image.open(pth).convert('RGBA'))
    m0 = full[..., 3] > 128
    y0_, x0_ = np.nonzero(m0)
    full = full[y0_.min() : y0_.max() + 1, x0_.min() : x0_.max() + 1]
    m0 = full[..., 3] > 128
    ix = ndimage.distance_transform_edt(~m0, return_distances=False, return_indices=True)
    Image.fromarray(np.dstack([full[..., :3][ix[0], ix[1]], np.full(m0.shape, 255, np.uint8)])).save(
        os.path.join(A.out, 'x%03d.png' % int(round(float(ang))))
    )
    EXTRAS.append(['x%03d' % int(round(float(ang))), k, c, m0.shape[1], m0.shape[0], float(ang)])
    sd = (ndimage.distance_transform_edt(m) - ndimage.distance_transform_edt(~m)) / k + A.extra_tol
    col = np.round((X3 * np.cos(t) + Y3 * np.sin(t)) * k + c).astype(int)
    okc = (col >= 0) & (col < m.shape[1])
    col = np.clip(col, 0, m.shape[1] - 1)
    for iz, z in enumerate(zs):
        rw = int((H - z) * k)
        e = np.where(okc, sd[rw, col], -1.0) if 0 <= rw < m.shape[0] else np.full(col.shape, -1.0)
        OUTV[:, :, iz] += e < 0
    print('carved by', os.path.basename(pth), ang)
for kb_ in A.keep:
    x0, x1, y0, y1, z0, z1 = [float(v) for v in kb_.split(',')]
    OUTV[np.ix_((xs >= x0) & (xs <= x1), (ys >= y0) & (ys <= y1), (zs >= z0) & (zs <= z1))] = 0
if A.extra:
    F = np.where(OUTV >= min(A.votes, len(A.extra)), np.minimum(F, -0.5), F)
F0 = F
F = ndimage.gaussian_filter(F, (A.sigma, A.sigma, A.zsigma if A.zsigma > 0 else A.sigma))
if A.spikes > 0:
    Fs_ = ndimage.gaussian_filter(F0, (A.sigma, A.sigma, A.spikes))
    lost = (Fs_ > 0) & (F <= 0)
    core = ndimage.binary_opening(lost, iterations=2)
    part = ndimage.binary_propagation(core, mask=lost)
    part = ndimage.binary_dilation(part, iterations=1) & (Fs_ > -0.5)
    F = np.where(part, np.maximum(F, Fs_), F)
    print('spikes kept: %d voxels' % int(part.sum()))
if A.link:
    ball_ = np.ones((3, 3, 3), bool)
    solid_, n_ = ndimage.label(F > 0, ball_)
    raw_ = F0 > 0
    big_ = np.bincount(solid_.ravel())
    big_[0] = 0
    main_ = int(np.argmax(big_))
    tied = 0
    fr_, sd_ = (solid_ == main_).any(1), (solid_ == main_).any(0)
    fr_, sd_ = ndimage.binary_dilation(fr_, iterations=2), ndimage.binary_dilation(sd_, iterations=2)
    boxes_ = ndimage.find_objects(solid_)
    reach_ = int(0.08 * H / r)
    for c_ in np.argsort(-big_)[1:40]:
        if big_[c_] < 100:
            break
        sl_ = boxes_[c_ - 1]
        pc_ = solid_[sl_] == c_
        a_, b_ = pc_.any(1), pc_.any(0)
        new_ = max((a_ & ~fr_[sl_[0], sl_[2]]).sum() / a_.sum(), (b_ & ~sd_[sl_[1], sl_[2]]).sum() / b_.sum())
        if new_ < 0.5:
            continue
        wide_ = tuple(slice(max(0, s_.start - reach_), s_.stop + reach_) for s_ in sl_)
        lab_ = solid_[wide_]
        hit_ = None
        for way_ in (raw_[wide_] | (lab_ == c_) | (lab_ == main_), np.ones(lab_.shape, bool)):
            if hit_ is not None:
                break
            step_ = np.full(lab_.shape, -1, np.int32)
            now_ = lab_ == c_
            step_[now_] = 0
            for k_ in range(1, reach_ + 1):
                nxt_ = ndimage.binary_dilation(now_, ball_) & way_ & (step_ < 0)
                if not nxt_.any():
                    break
                step_[nxt_] = k_
                now_ = nxt_
                at_ = np.argwhere(nxt_ & (lab_ == main_))
                if len(at_):
                    hit_ = at_[len(at_) // 2]
                    break
        if hit_ is None:
            continue
        path_ = np.zeros(lab_.shape, bool)
        p_ = hit_
        path_[tuple(p_)] = True
        while step_[tuple(p_)] > 0:
            lo_ = np.maximum(p_ - 1, 0)
            box_ = step_[tuple(slice(l_, q_ + 2) for l_, q_ in zip(lo_, p_))]
            q_ = np.argwhere(box_ == step_[tuple(p_)] - 1)
            p_ = lo_ + q_[np.argmin(np.abs(q_ + lo_ - p_).sum(1))]
            path_[tuple(p_)] = True
        stem_ = (
            ndimage.gaussian_filter((ndimage.binary_dilation(path_, ball_, iterations=2)).astype(np.float32), 0.8) - 0.5
        )
        F[wide_] = np.maximum(F[wide_], stem_)
        tied += 1
    print('links: %d parts tied to the body' % tied)
if A.tail_round:
    tr_ = [float(v) for v in A.tail_round.split(',')]
    rmx_ = tr_[3] if len(tr_) > 3 else 0.3
    XX_, ZZ_ = np.meshgrid(xs, zs, indexing='ij')
    nr_ = 0
    for iy_, y_ in enumerate(ys):
        if y_ < tr_[0]:
            continue
        occ_ = (F[:, iy_, :] > 0) & (ZZ_ >= tr_[1]) & (ZZ_ <= tr_[2])
        zz_ = ZZ_[occ_]
        if zz_.size < 4:
            continue
        zc_ = 0.5 * (zz_.min() + zz_.max())
        rz_ = min(rmx_, 0.5 * (zz_.max() - zz_.min()))
        xc_ = 0.5 * (XX_[occ_].min() + XX_[occ_].max())
        fl_ = np.clip((rz_ - np.hypot(XX_ - xc_, ZZ_ - zc_)) / (2 * r), -1, 1) * np.clip((y_ - tr_[0]) / 0.04, 0, 1)
        fl_ = np.where((ZZ_ >= tr_[1]) & (ZZ_ <= tr_[2]), fl_, -1.0)
        F[:, iy_, :] = np.maximum(F[:, iy_, :], fl_)
        nr_ += 1
    print('tail round: %d slices' % nr_)
if A.body_dump:
    np.savez_compressed(A.body_dump, F=F.astype(np.float32), xs=xs, ys=ys, zs=zs)
if A.body_from:
    from scipy.interpolate import RegularGridInterpolator

    bf_ = A.body_from.split(',')
    D_ = np.load(bf_[0])
    zt_, zn_, yn_, yr_ = [float(v) for v in bf_[1:5]] if len(bf_) > 4 else [1.05, 0.9, -0.3, 0.55]
    e_ = (
        float(bf_[5]) if len(bf_) > 5 else 0.04
    )
    gi_ = RegularGridInterpolator((D_['xs'], D_['ys'], D_['zs']), D_['F'], bounds_error=False, fill_value=-1.0)
    Y_, Z_ = np.meshgrid(ys, zs, indexing='ij')
    zc_ = np.interp(Y_, [yn_ - 0.1, yn_ + 0.05], [zn_, zt_])
    w_ = np.clip((zc_ - Z_) / e_ + 0.5, 0, 1) * np.clip((yr_ - Y_) / e_ + 0.5, 0, 1)
    if len(bf_) > 6:
        w_ = w_ * np.where(Y_ < yn_, np.clip((float(bf_[6]) - Z_) / 0.03 + 0.5, 0, 1), 1.0)
    for ix_, x_ in enumerate(xs):
        FD_ = gi_(np.stack([np.full(Y_.size, x_), Y_.ravel(), Z_.ravel()], 1)).reshape(Y_.shape)
        F[ix_] = F[ix_] * (1 - w_) + FD_ * w_
    print('body from %s' % bf_[0])
    for hb_ in A.hollow:
        x0, x1, y0, y1, z0, z1 = [float(q) for q in hb_.split(',')]
        F[np.ix_((xs >= x0) & (xs <= x1), (ys >= y0) & (ys <= y1), (zs >= z0) & (zs <= z1))] = -1.0
lab, nl = ndimage.label(F > 0)
sz = ndimage.sum(np.ones_like(F), lab, range(1, nl + 1))
if nl > 1:
    F = np.where(np.isin(lab, 1 + np.nonzero(sz < sz.max() * A.crumb)[0]), -1.0, F)
print(
    'pieces', nl, 'kept', int((sz >= sz.max() * A.crumb).sum()), 'sizes', sorted((sz / sz.max()).round(4).tolist())[-5:]
)
lost_ = sorted((sz[(sz < sz.max() * A.crumb) & (sz >= sz.max() * 0.03)] / sz.max()).round(4).tolist()) if nl > 1 else []
if lost_:
    print(
        'carve: WARNING dropped %d pieces of %s of the body: a limb cut off by a crack in the outline, not a crumb (L803)'
        % (len(lost_), lost_)
    )
vs, fs, ns, _ = measure.marching_cubes(np.pad(F, 1, constant_values=-1.0), 0.0, spacing=(r, r, r))
vs = vs + np.array([xs[0] - r, ys[0] - r, zs[0] - r])
lab = np.zeros(len(vs), int)
with open(os.path.join(A.out, 'carve.obj'), 'w') as o:
    o.write(''.join('v %.5f %.5f %.5f\n' % (p[0], p[2], -p[1]) for p in vs))
    o.write(''.join('f %d %d %d\n' % (a + 1, c + 1, b + 1) for a, b, c in fs))
json.dump(
    {
        'H': H,
        'front': [kf, cf, Mf.shape[1], Mf.shape[0]],
        'side': [ks, cs, Ms.shape[1], Ms.shape[0], sgn],
        'back': [kb, cb, Mb.shape[1], Mb.shape[0]],
        'extras': EXTRAS,
    },
    open(os.path.join(A.out, 'proj.json'), 'w'),
)
print('verts', len(vs), 'faces', len(fs))

if A.tail_carve and A.tail_below > 0:
    def clean(T):
        T = ndimage.binary_fill_holes(T)
        To = ndimage.binary_opening(T, iterations=max(2, T.shape[0] // 300))
        lab_, n_ = ndimage.label(To)
        return lab_ == 1 + int(np.argmax(ndimage.sum(To, lab_, range(1, n_ + 1)))) if n_ else T

    Tb, Ts = clean(TM['b']), ndimage.binary_dilation(clean(TM['s']), iterations=3)
    Fok = TM['f'] | TM['fbody']
    bm, bh = runs(Tb)
    tsm, tsh = runs(Ts)
    G = np.full(F.shape, -1.0, np.float32)
    for iz, z in enumerate(zs):
        rf = int((H - z) * kf)
        rs = int((H - z) * ks)
        rb = int((H - z) * kb)
        if not (0 <= rf < Mf.shape[0] and 0 <= rs < Ms.shape[0] and 0 <= rb < Mb.shape[0]):
            continue
        cbx = np.round(-xs * kb + cb).astype(int)
        ok = (cbx >= 0) & (cbx < Mb.shape[1])
        cc = np.clip(cbx, 0, Mb.shape[1] - 1)
        u = np.full(len(xs), np.inf)
        inn = ok & Tb[rb, cc]
        u[inn] = (cbx[inn] - bm[rb, cc[inn]]) / bh[rb, cc[inn]]
        cfx = np.round(xs * kf + cf).astype(int)
        okf = (cfx >= 0) & (cfx < Mf.shape[1])
        u[~(okf & Fok[rf, np.clip(cfx, 0, Mf.shape[1] - 1)])] = np.inf
        csy = np.round(sgn * ys * ks + cs).astype(int)
        oks = (csy >= 0) & (csy < Ms.shape[1])
        cs_ = np.clip(csy, 0, Ms.shape[1] - 1)
        v = np.full(len(ys), np.inf)
        inn = oks & Ts[rs, cs_]
        v[inn] = (csy[inn] - tsm[rs, cs_[inn]]) / tsh[rs, cs_[inn]]
        G[:, :, iz] = np.clip(1 - (np.abs(u)[:, None] ** A.power + np.abs(v)[None, :] ** A.power), -1, 1)
    G = ndimage.gaussian_filter(G, A.sigma * 1.5)
    if (G > 0).any():
        lab_, n_ = ndimage.label(G > 0)
        szt = ndimage.sum(np.ones_like(G), lab_, range(1, n_ + 1))
        G = np.where(lab_ == 1 + int(np.argmax(szt)), G, -1.0)
        tv, tf, _, _ = measure.marching_cubes(G, 0.0, spacing=(r, r, r))
        tv = tv + np.array([xs[0], ys[0], zs[0]])
        with open(os.path.join(A.out, 'tail.obj'), 'w') as o:
            o.write(''.join('v %.5f %.5f %.5f\n' % (p[0], p[2], -p[1]) for p in tv))
            o.write(''.join('f %d %d %d\n' % (a + 1, c + 1, b + 1) for a, b, c in tf))
        print('tail verts', len(tv))
    else:
        print('tail: nothing carved (the back view shows no tail?)')
