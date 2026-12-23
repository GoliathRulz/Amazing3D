import bpy
import sys
import json
import os
import numpy as np
from PIL import Image
from scipy import ndimage as nd
from scipy.cluster.vq import kmeans2
import scipy.sparse as sp

a = sys.argv[sys.argv.index('--') + 1 :]
src, out, vdir, pre, pj = a[:5]


def opt(n, d):
    return a[a.index(n) + 1] if n in a else d


K = int(opt('--k', 12))
KEEP = opt('--keep', None)
SM = int(opt('--smooth', 6))
bpy.ops.wm.open_mainfile(filepath=src)
ob = bpy.data.objects['body']
me = ob.data
n = len(me.vertices)
P = np.zeros(n * 3)
me.vertices.foreach_get('co', P)
P = P.reshape(-1, 3)
N = np.zeros(n * 3)
me.vertices.foreach_get('normal', N)
N = N.reshape(-1, 3)
J = json.load(open(pj))
H = J['H']
ANG = {
    'front': 0,
    'side': 270 if J['side'][4] < 0 else 90,
    'back': 180,
    'q045': int(opt('--q045', 45)),
    'q315': int(opt('--q315', 315)),
    'q135': int(opt('--q135', 135)),
    'q225': int(opt('--q225', 225)),
}
views = []
USE = opt('--views', 'front,side,back,mside').split(',')
ANG['mside'] = (ANG['side'] + 180) % 360
for nm in USE:
    t = ANG[nm]
    fn = 'side' if nm == 'mside' else nm
    im_ = Image.open(os.path.join(vdir, '%s-%s.png' % (pre, fn))).convert('RGBA')
    if nm == 'mside':
        im_ = im_.transpose(Image.FLIP_LEFT_RIGHT)
    im = np.asarray(im_).astype(float)
    al = im[..., 3] > 128
    lab, nl = nd.label(al)
    al = lab == 1 + int(np.argmax(nd.sum(al, lab, range(1, nl + 1))))
    ys, xs = np.nonzero(al)
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    rgb = im[y0:y1, x0:x1, :3]
    al = al[y0:y1, x0:x1]
    h, w = al.shape
    r_ = np.radians(t)
    right = np.array([np.cos(r_), np.sin(r_), 0])
    look = np.array([np.sin(r_), -np.cos(r_), 0])
    k = h / H
    u = P @ right * k
    c = (w - 1) / 2 - (u.min() + u.max()) / 2
    if nm in ('front', 'side', 'back'):
        k, c = J[nm][0], J[nm][1]
        u = P @ right * k
    if nm == 'mside':
        k = J['side'][0]
        c = (w - 1) - J['side'][1]
        u = P @ right * k
    u = u + c
    rr = h * (1 - P[:, 2] / H)
    iu = np.clip(np.round(u).astype(int), 0, w - 1)
    ir = np.clip(np.round(rr).astype(int), 0, h - 1)
    cs = max(1, int(round(float(opt('--cell', 0.008)) * k)))
    gu, gr = iu // cs, ir // cs
    d = P @ look
    buf = np.full((h // cs + 2, w // cs + 2), -9.0)
    np.maximum.at(buf, (gr, gu), d)
    buf = nd.grey_dilation(buf, size=3)
    vis = d >= buf[gr, gu] - 0.015
    edge = nd.distance_transform_edt(al)[ir, iu]
    col = rgb[ir, iu]
    green = (col[:, 1] > col[:, 0] + 15) & (col[:, 1] > col[:, 2] + 15)
    f = np.clip(N @ look, 0, 1)
    wgt = np.where(vis & al[ir, iu] & ~green & (f > 0.15), f * f, 0.0) * np.clip(edge / 4, 0.2, 1)
    for spec in [a[i + 1] for i in range(len(a) - 1) if a[i] == '--only']:
        ex, vl = spec.rsplit('@', 1)
        if nm not in vl.split(','):
            msk = eval(
                ex,
                {'__builtins__': {}},
                {
                    'x': P[:, 0],
                    'y': P[:, 1],
                    'z': P[:, 2],
                    'nx': N[:, 0],
                    'ny': N[:, 1],
                    'nz': N[:, 2],
                    'np': np,
                    'abs': np.abs,
                },
            )
            wgt = np.where(msk, 0.0, wgt)
    views.append((nm, col, wgt, rgb[al]))
    print('partpaint: %s %.0f%% of points vote' % (nm, 100 * (wgt > 0).mean()))
pix = np.concatenate([v[3][::37] for v in views])
pix = pix[~((pix[:, 1] > pix[:, 0] + 15) & (pix[:, 1] > pix[:, 2] + 15))]
LW = float(opt('--lw', 0.35))


def feat(c_):
    sm_ = c_.sum(-1, keepdims=True) + 30.0
    return np.concatenate([c_ / sm_ * 255 * 3, c_.mean(-1, keepdims=True) * LW], -1)


np.random.seed(1)
C2, l0 = kmeans2(feat(pix), K, minit='++', seed=1)
C = np.array([pix[l0 == i].mean(0) if (l0 == i).any() else np.zeros(3) for i in range(K)])
V = np.zeros((n, K))
lab_ = []
for nm, col, wgt, _ in views:
    l_ = np.argmin(((feat(col)[:, None, :] - C2[None]) ** 2).sum(2), 1)
    lab_.append(l_)
    V[np.arange(n), l_] += wgt
E = set()
for p_ in me.polygons:
    vs = list(p_.vertices)
    for i in range(len(vs)):
        E.add((vs[i], vs[(i + 1) % len(vs)]))
E = np.array(list(E))
CR = float(opt('--crease', 0.0))
ew = np.exp(-(1 - (N[E[:, 0]] * N[E[:, 1]]).sum(1)) / CR) if CR > 0 else np.ones(len(E))
A = sp.coo_matrix((np.r_[ew, ew], (np.r_[E[:, 0], E[:, 1]], np.r_[E[:, 1], E[:, 0]])), shape=(n, n)).tocsr()
dg = np.asarray(A.sum(1)).ravel()
dg[dg == 0] = 1
if '--probe' in a:
    x_, y_, z_ = P[:, 0], P[:, 1], P[:, 2]
    pm = eval(opt('--probe', 'x>9'), {'__builtins__': {}}, {'x': x_, 'y': y_, 'z': z_, 'abs': np.abs})
    for (nm, col, wgt, _), l_ in zip(views, lab_):
        vv = pm & (wgt > 0)
        print('probe', nm, vv.sum(), np.bincount(l_[vv], weights=wgt[vv], minlength=K).round(1).tolist())
SKIN = (C[:, 0] - C[:, 2] > 50) & (C[:, 0] > 120)
for spec in [a[i + 1] for i in range(len(a) - 1) if a[i] == '--favor']:
    ex, fa = spec.rsplit('@', 1)
    msk = eval(
        ex,
        {'__builtins__': {}},
        {
            'x': P[:, 0],
            'y': P[:, 1],
            'z': P[:, 2],
            'nx': N[:, 0],
            'ny': N[:, 1],
            'nz': N[:, 2],
            'np': np,
            'abs': np.abs,
        },
    )
    V[np.ix_(msk, SKIN)] *= float(fa)
for _ in range(SM):
    V = 0.4 * V + 0.6 * (A @ V) / dg[:, None]
win = V.argmax(1)
none = V.max(1) <= 0
for _ in range(30):
    if not none.any():
        break
    nb = A @ np.eye(K)[win] * (~none)[:, None]
    ok = none & (nb.sum(1) > 0)
    win[ok] = nb[ok].argmax(1)
    none &= ~ok
S = np.zeros((n, 3))
Wt = np.zeros(n)
for (nm, col, wgt, _), l_ in zip(views, lab_):
    m_ = (l_ == win) * wgt
    S += col * m_[:, None]
    Wt += m_
colr = np.where(Wt[:, None] > 0, S / np.maximum(Wt, 1e-9)[:, None], C[win])
same = sp.diags(np.ones(n)) @ A
same = A.multiply(win[A.nonzero()[0]] == win[A.nonzero()[1]]) if False else A
M = A.tocoo()
keep = win[M.row] == win[M.col]
B = sp.coo_matrix((np.ones(keep.sum()), (M.row[keep], M.col[keep])), shape=(n, n)).tocsr()
db = np.asarray(B.sum(1)).ravel()
for _ in range(int(opt('--csmooth', 20))):
    colr = np.where(db[:, None] > 0, 0.5 * colr + 0.5 * (B @ colr) / np.maximum(db, 1)[:, None], colr)


def _isgrey(c):
    c = np.asarray(c, float)
    return (c.max(-1) - c.min(-1) < 28) & (c.mean(-1) < 120)


def _armhole(crop, kf, cf, hh, sgn):
    rgb = crop
    br = rgb.mean(-1)
    g_ = _isgrey(rgb) & ~(rgb[..., 1] > rgb[..., 0] + 10)
    skin = (rgb[..., 0] - rgb[..., 2] > 40) & (br > 110)
    bg = (rgb[..., 1] > rgb[..., 0] + 8) | (br < 18)
    out = np.full(hh, -1.0)
    c0 = int(round(cf))
    w = crop.shape[1]
    for r in range(hh):
        e = None
        seen = False
        for c in range(c0, w) if sgn > 0 else range(c0, -1, -1):
            if g_[r, c]:
                e = c
                seen = True
            elif seen and (bg[r, c] or skin[r, c]):
                break
        if e is not None:
            out[r] = sgn * (e - cf) / kf
    return out


for spec in [a[i + 1] for i in range(len(a) - 1) if a[i] == '--limb']:
    pts_, rad, zmin = spec.split('@')
    Q = np.array([[float(v) for v in q.split(',')] for q in pts_.split(';')])
    rad = float(rad)
    zmin = float(zmin)
    fr = [v for v in views if v[0] == 'front'][0]
    imf = np.asarray(Image.open(os.path.join(vdir, '%s-front.png' % pre)).convert('RGBA')).astype(float)
    alf = imf[..., 3] > 128
    ys_, xs_ = np.nonzero(alf)
    crop = imf[ys_.min() : ys_.max() + 1, xs_.min() : xs_.max() + 1, :3].copy()
    hh = crop.shape[0]
    ina = nd.binary_erosion(alf[ys_.min() : ys_.max() + 1, xs_.min() : xs_.max() + 1], iterations=5)
    crop[~ina] = 0
    kf, cf = J['front'][0], J['front'][1]
    for sgn in (1, -1):
        Qs = Q * [sgn, 1, 1]
        best = np.full(n, 9.0)
        ax = np.zeros((n, 3))
        for q0, q1 in zip(Qs[:-1], Qs[1:]):
            dv = q1 - q0
            t = np.clip(((P - q0) @ dv) / (dv @ dv), 0, 1)
            F_ = q0 + t[:, None] * dv
            dd = np.linalg.norm(P - F_, axis=1)
            b_ = dd < best
            best[b_] = dd[b_]
            ax[b_] = F_[b_]
        sel = (
            (best < rad)
            & (P[:, 2] > zmin)
            & (np.sign(P[:, 0]) == sgn)
            & (np.abs(P[:, 0]) > float(opt('--limb-x', 0.30)))
        )
        if '--armhole' in a:
            ah = _armhole(crop, kf, cf, hh, sgn)
            zr = np.clip(np.round(hh * (1 - P[:, 2] / H)).astype(int), 0, hh - 1)
            sel &= sgn * P[:, 0] > ah[zr] + float(opt('--armhole', 0.01))
        own = '--armhole' in a
        src_ = np.where(own, 1, 0)
        uu = np.clip(np.round((P[sel, 0] if own else ax[sel, 0]) * kf + cf).astype(int), 2, crop.shape[1] - 3)
        rr_ = np.clip(np.round(hh * (1 - (P[sel, 2] if own else ax[sel, 2]) / H)).astype(int), 2, hh - 3)
        stk = np.stack(
            [
                crop[np.clip(rr_ + i, 0, hh - 1), np.clip(uu + j, 0, crop.shape[1] - 1)]
                for i in (-4, -2, 0, 2, 4)
                for j in (-4, -2, 0, 2, 4)
            ]
        )
        bad = (
            (stk[..., 1] > stk[..., 0] + 10)
            | (stk.sum(-1) < 60)
            | ((stk[..., 1] > stk[..., 0] - 28) & (stk[..., 0] > 100))
        )
        stk = np.where(bad[..., None], np.nan, stk)
        smp = np.nanmedian(stk, 0)
        if own:
            ua = np.clip(np.round(ax[sel, 0] * kf + cf).astype(int), 2, crop.shape[1] - 3)
            ra = np.clip(np.round(hh * (1 - ax[sel, 2] / H)).astype(int), 2, hh - 3)
            sa = np.stack(
                [
                    crop[np.clip(ra + i, 0, hh - 1), np.clip(ua + j, 0, crop.shape[1] - 1)]
                    for i in (-4, -2, 0, 2, 4)
                    for j in (-4, -2, 0, 2, 4)
                ]
            )
            ba = (
                (sa[..., 1] > sa[..., 0] + 10)
                | (sa.sum(-1) < 60)
                | ((sa[..., 1] > sa[..., 0] - 28) & (sa[..., 0] > 100))
            )
            sa = np.nanmedian(np.where(ba[..., None], np.nan, sa), 0)
            nogo = np.isnan(smp).any(1) | (_isgrey(smp) & ~_isgrey(np.nan_to_num(sa)))
            smp[nogo] = sa[nogo]
        smp = np.where(np.isnan(smp), colr[sel], smp)
        colr[sel] = smp
        print('partpaint: limb %+d %d points from its axis' % (sgn, sel.sum()))
for spec in [a[i + 1] for i in range(len(a) - 1) if a[i] == '--set']:
    ex, rgb_ = spec.rsplit('@', 1)
    msk = eval(
        ex,
        {'__builtins__': {}},
        {
            'x': P[:, 0],
            'y': P[:, 1],
            'z': P[:, 2],
            'nx': N[:, 0],
            'ny': N[:, 1],
            'nz': N[:, 2],
            'np': np,
            'abs': np.abs,
        },
    )
    colr[msk] = [float(v) for v in rgb_.split(',')]
    print('partpaint: set %d points' % msk.sum())
for spec in [
    a[i + 1] for i in range(len(a) - 1) if a[i] == '--recolor'
]:
    ex, rgb_ = spec.rsplit('@', 1)
    msk = eval(
        ex,
        {'__builtins__': {}},
        {
            'x': P[:, 0],
            'y': P[:, 1],
            'z': P[:, 2],
            'nx': N[:, 0],
            'ny': N[:, 1],
            'nz': N[:, 2],
            'r': colr[:, 0],
            'g': colr[:, 1],
            'b': colr[:, 2],
            'np': np,
            'abs': np.abs,
        },
    )
    colr[msk] = [float(v) for v in rgb_.split(',')]
    print('partpaint: recolored %d points' % msk.sum())
for spec in [a[i + 1] for i in range(len(a) - 1) if a[i] == '--unify']:
    ex, rg = spec.rsplit('@', 1)
    lo, hi = [float(v) for v in rg.split(',')]
    msk = eval(
        ex,
        {'__builtins__': {}},
        {
            'x': P[:, 0],
            'y': P[:, 1],
            'z': P[:, 2],
            'nx': N[:, 0],
            'ny': N[:, 1],
            'nz': N[:, 2],
            'np': np,
            'abs': np.abs,
        },
    )
    br = colr.mean(1)
    msk &= (br >= lo) & (br <= hi) & (colr.max(1) - colr.min(1) < 45)
    tone = np.median(colr[msk], 0)
    L = br.copy()
    for _ in range(60):
        L = np.where(msk, 0.5 * L + 0.5 * (A @ L) / dg, L)
    f_ = np.clip(L / max(1.0, tone.mean()), 0.9, 1.1)
    colr[msk] = tone[None] * f_[msk, None]
    print('partpaint: unified %d points to %s' % (msk.sum(), np.round(tone).astype(int).tolist()))
pw = np.ones(n)
if KEEP:
    x, y, z = P[:, 0], P[:, 1], P[:, 2]
    kp = eval(
        KEEP,
        {'__builtins__': {}},
        {'x': x, 'y': y, 'z': z, 'nx': N[:, 0], 'ny': N[:, 1], 'nz': N[:, 2], 'np': np, 'abs': np.abs},
    ).astype(float)
    for _ in range(4):
        kp = np.maximum(kp, (A @ kp) / dg * 0.8)
    pw = 1 - kp
    fc = [v for v in views if v[0] == 'front'][0][1]
    gr = (fc[:, 1] > fc[:, 0] + 5) & (fc[:, 1] > fc[:, 2] + 5) & (kp > 0)
    gw = gr.astype(float)
    for _ in range(2):
        gw = np.maximum(gw, (A @ gw) / dg)
    pw = np.maximum(pw, np.clip(gw, 0, 1))
    print('partpaint: %d green face points take the part colour' % gr.sum())
print('partpaint: parts', np.bincount(win, minlength=K).tolist(), 'colours', np.round(C).astype(int).tolist())
for nm_, dt in (('part_col', 'FLOAT_VECTOR'), ('part_w', 'FLOAT')):
    if nm_ in me.attributes:
        me.attributes.remove(me.attributes[nm_])
me.attributes.new('part_col', 'FLOAT_VECTOR', 'POINT').data.foreach_set('vector', (colr / 255.0).ravel())
me.attributes.new('part_w', 'FLOAT', 'POINT').data.foreach_set('value', pw)
nt = me.materials[0].node_tree
outn = [nd_ for nd_ in nt.nodes if nd_.type == 'OUTPUT_MATERIAL'][0]
bsdf = [nd_ for nd_ in nt.nodes if nd_.type == 'BSDF_PRINCIPLED'][0]
for sock in ('Base Color', 'Emission Color'):
    if sock not in bsdf.inputs or not bsdf.inputs[sock].links:
        continue
    src_ = bsdf.inputs[sock].links[0].from_socket
    ac = nt.nodes.new('ShaderNodeAttribute')
    ac.attribute_name = 'part_col'
    aw = nt.nodes.new('ShaderNodeAttribute')
    aw.attribute_name = 'part_w'
    mx = nt.nodes.new('ShaderNodeMix')
    mx.data_type = 'RGBA'
    gm = nt.nodes.new('ShaderNodeGamma')
    gm.inputs[1].default_value = 2.2
    nt.links.new(ac.outputs['Vector'], gm.inputs[0])
    nt.links.new(aw.outputs['Fac'], mx.inputs['Factor'])
    nt.links.new(src_, mx.inputs[6])
    nt.links.new(gm.outputs[0], mx.inputs[7])
    nt.links.new(mx.outputs[2], bsdf.inputs[sock])
bpy.ops.wm.save_as_mainfile(filepath=out)
