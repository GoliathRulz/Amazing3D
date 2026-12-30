import sys
import json
import math
import numpy as np
from PIL import Image
from scipy import ndimage as nd

a = sys.argv[1:]
spec, front, projf, H = a[0], a[1], a[2], float(a[3])
opt = lambda k, d: a[a.index(k) + 1] if k in a else d
d = json.load(open(spec))
pj = json.load(open(projf))
k, cf = pj['front'][0], pj['front'][1]
im = Image.open(front)
A = np.array(im.convert('RGBA')).astype(float)
al = A[..., 3] > 40
x0, y0, x1, y1 = Image.fromarray(al.astype(np.uint8) * 255).getbbox()
nm = opt('--names', 'eye')
fit = float(opt('--fit', 1.03))
bx = float(opt('--box', 2.2))
NB = 48
for s in d.get('shapes', []):
    if not (s['name'].startswith(nm) and s.get('kind', 'ball') == 'ball' and s['name'][len(nm) :].isdigit()):
        continue
    rx_ = math.radians(s.get('rot', [0, 0, 0])[0])
    rz_ = math.radians(s.get('rot', [0, 0, 0])[2])
    g = np.array(
        [math.sin(rz_) * math.cos(rx_), -math.cos(rz_) * math.cos(rx_), -math.sin(rx_)]
    )
    if -g[1] < 1 - float(opt('--side', 0.5)):
        print('eyetrace: %s faces aside (gaze %s), left as it was' % (s['name'], g.round(2)))
        continue
    px, py = x0 + cf + s['c'][0] * k, y0 + (H - s['c'][2]) * k
    hw = max(3.0, s['r'][0] * k)
    hh = max(3.0, s['r'][2] * k)
    bx0, bx1 = int(max(0, px - bx * hw)), int(min(A.shape[1], px + bx * hw))
    by0, by1 = int(max(0, py - bx * hh)), int(min(A.shape[0], py + bx * hh))
    sub = A[by0:by1, bx0:bx1, :3]
    if '--unsat' in a:
        mx_ = sub.max(axis=2)
        mn_ = sub.min(axis=2)
        m = ((mx_ - mn_) < float(opt('--unsat', 0.3)) * np.maximum(mx_, 1)) | (mx_ < 60)
    elif '--seed' in a:
        cy_, cx_ = int(py - by0), int(px - bx0)
        sd = np.median(sub[max(0, cy_ - 2) : cy_ + 3, max(0, cx_ - 2) : cx_ + 3].reshape(-1, 3), axis=0)
        if '--color' in a:
            sd = np.array(
                [float(v) for v in opt('--color', '').split(',')]
            )
        m = np.linalg.norm(sub - sd, axis=2) < float(opt('--seed', 60))
    else:
        edge = np.concatenate([sub[0], sub[-1], sub[:, 0], sub[:, -1]])
        sk = np.median(edge, axis=0)
        m = np.linalg.norm(sub - sk, axis=2) > float(opt('--tol', 70))
    m &= al[by0:by1, bx0:bx1]
    lab, _ = nd.label(
        nd.binary_fill_holes(nd.binary_opening(nd.binary_closing(m, iterations=2), iterations=int(opt('--open', 1))))
    )
    cy, cx = int(py - by0), int(px - bx0)
    if (
        '--move' in a
    ):
        best = None
        for q in range(1, lab.max() + 1):
            yy, xx = np.nonzero(lab == q)
            if len(yy) < 0.15 * math.pi * hw * hh:
                continue
            dd = np.min(np.hypot(yy - cy, xx - cx))
            if best is None or dd < best[0]:
                best = (dd, q, yy.mean(), xx.mean())
        if best is None or best[0] > max(hw, hh):
            print('eyetrace: %s: no spot near it to move to, left as it was' % s['name'])
            continue
        cy, cx = int(round(best[2])), int(round(best[3]))
        ks = [best[1]]
        ox_, oz_ = s['c'][0], s['c'][2]
        s['c'][0] = round((cx + bx0 - x0 - cf) / k, 4)
        s['c'][2] = round(H - (cy + by0 - y0) / k, 4)
        for b_ in d.get('bones', []):
            if b_['name'] == s.get('bone'):
                for e_ in ('head', 'tail'):
                    b_[e_][0] = round(b_[e_][0] + s['c'][0] - ox_, 4)
                    b_[e_][2] = round(b_[e_][2] + s['c'][2] - oz_, 4)
        print('eyetrace: %s moved onto its spot, now at x %.3f z %.3f' % (s['name'], s['c'][0], s['c'][2]))
    else:
        inb = np.zeros(lab.shape, bool)
        inb[max(0, int(cy - hh / 2)) : int(cy + hh / 2) + 1, max(0, int(cx - hw / 2)) : int(cx + hw / 2) + 1] = True
        ks = [q for q in np.unique(lab[inb & (lab > 0)])]
    if not ks:
        print('eyetrace: %s: no spot round it in the art, left as it was' % s['name'])
        continue
    M = nd.binary_fill_holes(np.isin(lab, ks))
    if not (0 <= cy < M.shape[0] and 0 <= cx < M.shape[1] and M[cy, cx]):
        print('eyetrace: %s: its middle is outside the spot, left as it was' % s['name'])
        continue
    OL = []
    for b in range(NB):
        th = b * 2 * math.pi / NB
        dx, dy = math.cos(th), -math.sin(th)
        r = 0.0
        last = 0.0
        while True:
            r += 0.5
            qx, qy = int(round(cx + dx * r)), int(round(cy + dy * r))
            if not (0 <= qy < M.shape[0] and 0 <= qx < M.shape[1]) or r > 4 * max(hw, hh):
                break
            if M[qy, qx]:
                last = r
            elif r - last > 3:
                break
        OL.append(max(last + 0.5, 1.0) / k)
    OL = [round(float(np.median([OL[(b - 1) % NB], OL[b], OL[(b + 1) % NB]])), 4) for b in range(NB)]
    if max(OL) > 3 * max(s['r'][0], s['r'][2]):
        print('eyetrace: %s: the spot runs %.3f m out, three times the eye; left as it was' % (s['name'], max(OL)))
        continue
    s['outline'] = OL
    s['fit'] = fit
    print('eyetrace: %s traced, %.3f..%.3f m round its middle' % (s['name'], min(OL), max(OL)))
if (
    '--mirror' in a
):
    tr = [
        s for s in d.get('shapes', []) if 'outline' in s and s['name'].startswith(nm) and s['name'][len(nm) :].isdigit()
    ]
    for L_ in [s for s in tr if s['c'][0] < 0]:
        R_ = min(
            [s for s in tr if s['c'][0] > 0],
            key=lambda q: math.hypot(q['c'][0] + L_['c'][0], q['c'][2] - L_['c'][2]),
            default=None,
        )
        if R_ is None or math.hypot(R_['c'][0] + L_['c'][0], R_['c'][2] - L_['c'][2]) > max(L_['r']):
            continue
        n_ = len(L_['outline'])
        m_ = [min(L_['outline'][b], R_['outline'][(n_ // 2 - b) % n_]) for b in range(n_)]
        L_['outline'] = m_
        R_['outline'] = [m_[(n_ // 2 - b) % n_] for b in range(n_)]
        print('eyetrace: %s and %s share one shape' % (L_['name'], R_['name']))
if '--dry' not in a:
    json.dump(d, open(spec, 'w'), indent=1)
