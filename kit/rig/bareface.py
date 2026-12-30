from mathutils import Vector
from mathutils.bvhtree import BVHTree as _BV
import bmesh
import bpy
from formula import formula
import json
from mathutils import kdtree
import math
import numpy as np
import os
import scipy.sparse as sp_
import scipy.sparse.linalg as spl
from barebody import (
    BASE_COLOUR,
    FOREARM,
    FROM_MAX,
    FROM_MIN,
    GLOW_COLOUR,
    H,
    IM,
    JF_,
    L,
    P,
    PATCH_OFFSET,
    P_in,
    SHADER,
    TO_MAX,
    VIEW,
    body,
    cd,
    cov,
    cov_d,
    getv,
    hd,
    me,
    nV,
    ra,
    spec,
    spread,
)

r0_ = None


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
        ch_ = ['upper_arm.' + sd_, FOREARM + sd_]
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
lk = bs.inputs[BASE_COLOUR].links
painted = lk[0].from_socket if lk else None
lin = lambda c: (*[float((q / 255.0) ** 2.2) for q in c], 1.0)
nz = Nd.new('ShaderNodeTexNoise')
nz.inputs['Scale'].default_value = 60.0
nz.inputs['Detail'].default_value = 4.0
mr = Nd.new('ShaderNodeMapRange')
Lk.new(nz.outputs['Fac'], mr.inputs['Value'])
mr.inputs['To Min'].default_value = 0.9
mr.inputs[TO_MAX].default_value = 1.1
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
            ma_.inputs[FROM_MIN].default_value = r0_ - sf_
            ma_.inputs[FROM_MAX].default_value = r0_ + sf_
            if r0_ <= 0:
                ma_.inputs[FROM_MIN].default_value, ma_.inputs[FROM_MAX].default_value = -1.0, -0.5
            mb_ = Nd.new('ShaderNodeMapRange')
            mb_.interpolation_type = 'SMOOTHSTEP'
            Lk.new(vr_.outputs['Distance'], mb_.inputs['Value'])
            mb_.inputs[FROM_MIN].default_value = r1_ - sf_
            mb_.inputs[FROM_MAX].default_value = r1_ + sf_
            mb_.inputs['To Min'].default_value = float(ly_.get('strength', 0.85))
            mb_.inputs[TO_MAX].default_value = 0.0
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
                bm_.inputs[FROM_MIN].default_value = bk_ - 0.05
                bm_.inputs[FROM_MAX].default_value = bk_ + 0.05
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
            ea_ = me.attributes.get(PATCH_OFFSET % li_) or me.attributes.new(PATCH_OFFSET % li_, 'FLOAT', 'POINT')
            ea_.data.foreach_set('value', ew_)
            en_ = Nd.new('ShaderNodeAttribute')
            en_.attribute_name = PATCH_OFFSET % li_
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
        mrw_.inputs[FROM_MIN].default_value = c_ - sf_
        mrw_.inputs[FROM_MAX].default_value = c_ + sf_
        mrw_.inputs[TO_MAX].default_value = float(ly_.get('strength', 0.85))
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
for sock in (BASE_COLOUR, GLOW_COLOUR):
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
    src_ = bs_.inputs[BASE_COLOUR].links[0].from_socket
    at_ = nd_.new('ShaderNodeAttribute')
    at_.attribute_name = 'tip_t'
    mr_ = nd_.new('ShaderNodeMapRange')
    mr_.interpolation_type = 'SMOOTHSTEP'
    lk_.new(at_.outputs['Fac'], mr_.inputs['Value'])
    f0_ = float(tc_.get('from', 0.72))
    sf_ = float(tc_.get('soft', 0.08))
    mr_.inputs[FROM_MIN].default_value = f0_ - sf_
    mr_.inputs[FROM_MAX].default_value = f0_ + sf_
    mx_ = nd_.new('ShaderNodeMix')
    mx_.data_type = 'RGBA'
    lk_.new(mr_.outputs['Result'], mx_.inputs['Factor'])
    lk_.new(src_, mx_.inputs[6])
    mx_.inputs[7].default_value = (*[(c / 255.0) ** 2.2 for c in tc_['color']], 1.0)
    for sock in (BASE_COLOUR, GLOW_COLOUR):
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


def smooth_edge(V_, be, bv_, ec, es, lv_, used):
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
        smooth_edge(V_, be, bv_, ec, es, lv_, used)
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
    pb_ = mt.node_tree.nodes[SHADER]
    pb_.inputs[BASE_COLOUR].default_value = lin_(color)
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
    pb_ = mt.node_tree.nodes[SHADER]
    pb_.inputs[BASE_COLOUR].default_value = lin_(bk.get('color', [150, 140, 140]))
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
