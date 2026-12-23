import sys
import argparse
import numpy as np
from PIL import Image

ap = argparse.ArgumentParser()
ap.add_argument('src')
ap.add_argument('body')
ap.add_argument('wing')
ap.add_argument('--spread', type=float, default=1.5)
ap.add_argument('--side', default='')
ap.add_argument('--faces', default='left')
A = ap.parse_args()
im = Image.open(A.src).convert('RGBA')
a = np.array(im)
al = a[:, :, 3] > 40
H, W = al.shape
rows = np.nonzero(al.any(1))[0]
top, bot = rows[0], rows[-1]
if A.side:
    r0, r1 = [int(v) for v in A.side.split(',')]
    r0 -= 20
    r1 += 30
    back = (lambda r: np.nonzero(al[r])[0].max()) if A.faces == 'left' else (lambda r: np.nonzero(al[r])[0].min())
    kn = [r for r in list(range(max(top, r0 - 80), r0)) + list(range(r1, min(bot, r1 + 120))) if al[r].any()]
    pb = np.polyfit(np.array(kn, float), np.array([back(r) for r in kn], float), 3)
    body = al.copy()
    for r in range(r0, r1):
        if not al[r].any():
            continue
        e = int(round(np.polyval(pb, r)))
        xs = np.arange(W)
        body[r] &= (xs <= e) if A.faces == 'left' else (xs >= e)
    wing = al & ~body
    b = a.copy()
    b[:, :, 3] = np.where(body, a[:, :, 3], 0)
    Image.fromarray(b).save(A.body)
    w = a.copy()
    w[:, :, 3] = np.where(wing, a[:, :, 3], 0)
    Image.fromarray(w).save(A.wing)
    print(
        '%s: the back carried through rows %d to %d; %d px of wing taken out'
        % (A.src.split('/')[-1], r0, r1, wing.sum())
    )
    sys.exit(0)
cx = int(
    np.median(np.nonzero(al[int(top + 0.75 * (bot - top))])[0])
)


def run(r):
    xs = np.nonzero(al[r])[0]
    if not len(xs) or not al[r, cx]:
        return None
    l = cx
    rr = cx
    while l > 0 and al[r, l - 1]:
        l -= 1
    while rr < W - 1 and al[r, rr + 1]:
        rr += 1
    return l, rr, xs.min(), xs.max()


info = {r: run(r) for r in range(top, bot + 1)}
bw = np.median([v[1] - v[0] for v in info.values() if v and v[2] >= v[0] and v[3] <= v[1] and v[1] - v[0] > 5]) or W / 6
body = al.copy()
n = 0
wingrows = [
    r
    for r in info
    if (lambda xs: len(xs) and xs.max() - xs.min() > A.spread * max(bw, 1))(np.nonzero(al[r])[0])
    and r < top + 0.8 * (bot - top)
]
if wingrows:
    w0, w1 = min(wingrows), max(wingrows)
    kn = [r for r in range(max(top, w0 - 60), w0) if info[r]] + [
        r
        for r in range(w1 + 1, min(bot, w1 + 160))
        if info[r] and info[r][2] >= info[r][0] and info[r][3] <= info[r][1]
    ]
    if len(kn) >= 8:
        kr = np.array(kn, float)
        L = np.array([info[r][0] for r in kn], float)
        R = np.array([info[r][1] for r in kn], float)
        pl, pr = np.polyfit(kr, L, 3), np.polyfit(kr, R, 3)
        for r in wingrows:
            keep = np.zeros(W, bool)
            l = int(np.floor(np.polyval(pl, r)))
            rr = int(np.ceil(np.polyval(pr, r)))
            keep[max(l, 0) : min(rr, W - 1) + 1] = True
            body[r] = al[r] & keep
            n += 1
wing = al & ~body
b = a.copy()
b[:, :, 3] = np.where(body, a[:, :, 3], 0)
Image.fromarray(b).save(A.body)
w = a.copy()
w[:, :, 3] = np.where(wing, a[:, :, 3], 0)
Image.fromarray(w).save(A.wing)
ys, xs = np.nonzero(wing)
print(
    '%s: %d rows had wing taken out; body %.0f px wide; wing %d px%s'
    % (A.src.split('/')[-1], n, bw, wing.sum(), ', rows %d to %d' % (ys.min(), ys.max()) if len(ys) else '')
)
