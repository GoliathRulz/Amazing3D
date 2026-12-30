import sys
import json
import math
import numpy as np
from PIL import Image

a = sys.argv[1:]
spec, ptsf, front, H, eyes = a[0], a[1], a[2], float(a[3]), a[4]
opt = lambda k, d: a[a.index(k) + 1] if k in a else d
P = np.load(ptsf)
im = Image.open(front)
bb = im.getbbox() if im.mode == 'RGBA' else (0, 0) + im.size
x0, y0, x1, y1 = Image.fromarray((np.array(im.convert('RGBA'))[:, :, 3] > 40).astype(np.uint8) * 255).getbbox()
k = (y1 - y0) / H
cf = None
pj = json.load(open(opt('--proj', ''))) if '--proj' in a else None
if pj:
    k, cf = pj['front'][0], pj['front'][1]
else:
    cf = (x1 - x0) / 2
par = opt('--parent', 'head')
white = [int(v) for v in opt('--white', '204,212,182').split(',')]
pup = [int(v) for v in opt('--pupil', '14,18,10').split(',')]
slit = float(opt('--slit', 0.17))
sink = float(opt('--sink', 0.3))
glow = opt('--glow', None)
nm = opt('--names', 'eye')
d = json.load(open(spec))
SH = None
isS = np.zeros(len(P), bool)
deep = float(opt('--deep', 0.7))
if '--shape' in a:
    SH = [s for s in d['shapes'] if s['name'] == opt('--shape', 'head')][0]
    SH['sockets'] = []
    th, ph = np.meshgrid(np.linspace(0, np.pi, 400), np.linspace(-np.pi, np.pi, 800))
    U = np.stack([np.sin(th) * np.cos(ph), np.sin(th) * np.sin(ph), np.cos(th)], -1).reshape(-1, 3)
    Q = U * np.array(SH['r'])
    if SH.get('rot'):
        rx, ry_, rz = [math.radians(t) for t in SH['rot']]
        Rx = np.array([[1, 0, 0], [0, math.cos(rx), -math.sin(rx)], [0, math.sin(rx), math.cos(rx)]])
        Ry = np.array([[math.cos(ry_), 0, math.sin(ry_)], [0, 1, 0], [-math.sin(ry_), 0, math.cos(ry_)]])
        Rz = np.array([[math.cos(rz), -math.sin(rz), 0], [math.sin(rz), math.cos(rz), 0], [0, 0, 1]])
        RR = Rz @ Ry @ Rx
        Q = Q @ RR.T
    else:
        RR = np.eye(3)
    Q = Q + np.array(SH['c'])
    if '--shape-only' in a:
        P = Q
        isS = np.ones(len(Q), bool)
    else:
        P = np.vstack([P, Q])
        isS = np.concatenate([isS, np.ones(len(Q), bool)])
d['shapes'] = [s for s in d.get('shapes', []) if not s['name'].startswith((nm, 'pupil'))]
d['bones'] = [b for b in d['bones'] if not b['name'].startswith('eyeball')]
for i, e in enumerate([q for q in eyes.split(';') if q], 1):
    px, py, hw, hh = [float(v) for v in e.split(',')]
    x = (px - x0 - cf) / k
    z = H - (py - y0) / k
    w = hw / k
    h = hh / k
    ry = 0.8 * w
    OL = None
    if '--no-outline' not in a:
        from scipy import ndimage as nd_

        A_ = np.array(im.convert('RGBA')).astype(float)
        al = A_[..., 3] > 40
        bx0, bx1 = int(max(0, px - 2.2 * hw)), int(min(A_.shape[1], px + 2.2 * hw))
        by0, by1 = int(max(0, py - 2.2 * hh)), int(min(A_.shape[0], py + 2.2 * hh))
        sub = A_[by0:by1, bx0:bx1, :3]
        edge_ = np.concatenate([sub[0], sub[-1], sub[:, 0], sub[:, -1]])
        sk_ = np.median(edge_, axis=0)
        mask_ = (np.linalg.norm(sub - sk_, axis=2) > float(opt('--tol', 70))) & al[by0:by1, bx0:bx1]
        if (
            '--unsat' in a
        ):
            mx3_ = sub.max(axis=2)
            mn3_ = sub.min(axis=2)
            mask_ = (((mx3_ - mn3_) < float(opt('--unsat', 0.3)) * np.maximum(mx3_, 1)) | (mx3_ < 60)) & al[
                by0:by1, bx0:bx1
            ]
        lab, _ = nd_.label(
            nd_.binary_fill_holes(nd_.binary_opening(nd_.binary_closing(mask_, iterations=2), iterations=1))
        )
        cy_, cx_ = int(py - by0), int(px - bx0)
        inb_ = np.zeros(lab.shape, bool)
        inb_[max(0, int(cy_ - hh)) : int(cy_ + hh) + 1, max(0, int(cx_ - hw)) : int(cx_ + hw) + 1] = True
        ks_ = [q for q in np.unique(lab[inb_ & (lab > 0)])]
        if ks_:
            ys_, xs_ = np.nonzero(nd_.binary_fill_holes(np.isin(lab, ks_)))
            if len(ys_) > 20:
                mx_, my_ = xs_.mean(), ys_.mean()
                Cv = np.cov(np.vstack([xs_ - mx_, -(ys_ - my_)]))
                ev, evec = np.linalg.eigh(Cv)
                A2, B2 = 2 * np.sqrt(np.maximum(ev[::-1], 1e-6))
                phi = math.atan2(evec[1, 1], evec[0, 1])
                A2 = min(max(A2, 0.6 * max(hw, hh)), 1.5 * max(hw, hh))
                B2 = min(max(B2, 0.5 * min(hw, hh)), 1.5 * max(hw, hh))
                px, py = bx0 + mx_, by0 + my_
                x = (px - x0 - cf) / k
                z = H - (py - y0) / k
                OL = []
                if '--ellipse' in a:
                    for b_ in range(24):
                        th_ = b_ * math.pi / 12 - phi
                        OL.append(round(1.0 / math.sqrt((math.cos(th_) / A2) ** 2 + (math.sin(th_) / B2) ** 2) / k, 4))
                else:
                    Mk_ = np.zeros(lab.shape, bool)
                    Mk_[ys_, xs_] = True
                    NB_ = 48
                    for b_ in range(NB_):
                        th_ = b_ * 2 * math.pi / NB_
                        dx_, dy_ = math.cos(th_), -math.sin(th_)
                        r_ = 0.0
                        last_ = 0.0
                        while True:
                            r_ += 0.5
                            qx_, qy_ = int(round(mx_ + dx_ * r_)), int(round(my_ + dy_ * r_))
                            if not (0 <= qy_ < Mk_.shape[0] and 0 <= qx_ < Mk_.shape[1]) or r_ > 4 * max(hw, hh):
                                break
                            if Mk_[qy_, qx_]:
                                last_ = r_
                            elif r_ - last_ > 3:
                                break
                        OL.append(max(last_ + 0.5, 1.0) / k)
                    OL = [
                        round(float(np.median([OL[(b_ - 1) % NB_], OL[b_], OL[(b_ + 1) % NB_]])), 4)
                        for b_ in range(NB_)
                    ]
                w = max(abs(A2 * math.cos(phi)), abs(B2 * math.sin(phi))) / k
                h = max(abs(A2 * math.sin(phi)), abs(B2 * math.cos(phi))) / k
                ry = 0.8 * w
    s = (np.abs(P[:, 0] - x) < max(0.01, w * 0.3)) & (np.abs(P[:, 2] - z) < max(0.01, h * 0.3))
    r = 0.01
    while s.sum() < 5:
        r *= 1.5
        s = (np.abs(P[:, 0] - x) < r) & (np.abs(P[:, 2] - z) < r)
    ii = np.nonzero(s)[0][np.argmin(P[s, 1])]
    p = P[ii]
    p = np.array(
        [x, p[1], z]
    )
    nb = P[np.linalg.norm(P - p, axis=1) < max(w, h) * 1.2]
    q = nb - nb.mean(0)
    n = np.linalg.svd(q, full_matrices=False)[2][2]
    if isS[ii]:
        loc = RR.T @ (p - np.array(SH['c']))
        n = RR @ (loc / np.array(SH['r']) ** 2)
    if n[1] > 0:
        n = -n
    n = n / np.linalg.norm(n)
    if isS[ii]:
        SH['sockets'].append([round(float(t), 4) for t in list(p) + list(n) + [w, h, deep * w]])
    c = p - n * (sink + 0.3) * ry
    pd = 0.18 * ry
    g = np.array([0.0, -1.0, 0.0]) + float(opt('--splay', 0.25)) * (n - np.array([0.0, -1.0, 0.0]))
    g = g / np.linalg.norm(g)
    n_skin = n
    n = g
    fr = c + n * (ry * 1.03 - pd)
    rot = [
        round(-math.degrees(math.asin(max(-1, min(1, n[2])))), 2),
        0,
        round(math.degrees(math.atan2(n[0], -n[1])), 2),
    ]
    bn = 'eyeball%d' % i
    R3 = lambda v: [round(float(t), 4) for t in v]
    d['bones'].append({'name': bn, 'head': R3(c), 'tail': R3(c + n * 0.1), 'parent': par, 'skin': False})
    ew = {
        'name': '%s%d' % (nm, i),
        'kind': 'ball',
        'c': R3(c),
        'r': [round(w * 1.22, 4), round(ry, 4), round(h * 1.22, 4)],
        'rot': rot,
        'bone': bn,
        'color': white,
        'rough': 0.15,
        'tex': 'eye',
        'fitted': True,
    }
    if glow:
        ew['emit'] = [int(v) for v in glow.split(',')]
    if OL:
        ew['outline'] = OL
        ew['fit'] = float(opt('--fit', 1.12))
    d['shapes'].append(ew)
    om_ = min(OL) if OL else min(w, h)
    d['shapes'].append(
        {
            'name': 'pupil%d' % i,
            'kind': 'ball',
            'c': R3(fr),
            'r': [round(min(w * slit, 0.45 * om_), 4), round(pd, 4), round(min(h * 0.78, 0.9 * om_), 4)],
            'rot': rot,
            'bone': bn,
            'color': pup,
            'rough': 0.1,
            'tex': 'eye',
        }
    )
    print(
        bn,
        R3(c),
        'gaze',
        R3(n),
        'skin normal',
        R3(n_skin),
        'rot',
        rot,
        'outline %s' % ('%.3f..%.3f m' % (min(OL), max(OL)) if OL else 'none (ellipse)'),
        'on the built head' if isS[ii] else 'on the carve',
    )
json.dump(d, open(spec, 'w'), indent=1)
