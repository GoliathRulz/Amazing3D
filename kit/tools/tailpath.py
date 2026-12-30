import json
import argparse
from collections import deque
import numpy as np
from PIL import Image
from scipy import ndimage
from skimage.morphology import skeletonize

ap = argparse.ArgumentParser()
ap.add_argument('src')
ap.add_argument('front')
ap.add_argument('side')
ap.add_argument('back')
ap.add_argument('out')
ap.add_argument('--tail-below', type=float, default=0.55)
ap.add_argument('--points', type=int, default=16)
ap.add_argument('--fur', default='')
ap.add_argument('--fur-tol', type=float, default=40.0)
ap.add_argument('--root-in', type=float, default=0.07)
ap.add_argument('--tail-above', type=float, default=0.0)
A = ap.parse_args()
P = json.load(open(A.src + '/proj.json'))
H = P['H']
FUR = [tuple(float(v) for v in c.split(',')) for c in A.fur.split(';') if c.strip()]


def furry(C, loose=True):
    if FUR:
        tol = A.fur_tol * (1.3 if loose else 1.0)
        return np.min([np.sqrt(((C - np.array(c)) ** 2).sum(-1)) for c in FUR], axis=0) < tol
    return (C[..., 2] - C[..., 0] > (8 if loose else 18)) & (C[..., 2] > (35 if loose else 55))


def tail(path, below):
    a = np.asarray(Image.open(path).convert('RGBA'))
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
    f = ndimage.binary_opening(furry(a[..., :3].astype(np.int16)) & m, iterations=1)
    low = np.zeros_like(f)
    low[int(f.shape[0] * (1 - below)) : int(f.shape[0] * (1 - A.tail_above))] = True
    lab, n = ndimage.label(f & low)
    sz = ndimage.sum(f & low, lab, range(1, n + 1))
    return lab == 1 + int(np.argmax(sz))


def walker(on):
    def bfs(s):
        prev = {s: None}
        q = deque([s])
        last = s
        while q:
            last = p = q.popleft()
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    nb = (p[0] + dy, p[1] + dx)
                    if nb in on and nb not in prev:
                        prev[nb] = p
                        q.append(nb)
        return last, prev

    return bfs


def line(T):
    """the longest path through the mask's skeleton, as (row, col, radius px) from end to end. The mask is filled and
    smoothed first: a ragged fur edge grows skeleton spurs, and the longest path then ran along the edge (a character)"""
    T = ndimage.binary_fill_holes(T)
    To = ndimage.binary_opening(T, iterations=max(4, T.shape[0] // 150))
    lab, n = ndimage.label(To)
    if n:
        T = lab == 1 + int(np.argmax(ndimage.sum(To, lab, range(1, n + 1))))
    T = ndimage.gaussian_filter(T.astype(float), max(3.0, T.shape[0] / 300)) > 0.5
    on = set(zip(*np.nonzero(skeletonize(T))))

    bfs = walker(on)

    e0, _ = bfs(next(iter(on)))
    e1, prev = bfs(e0)
    out = []
    while e1 is not None:
        out.append(e1)
        e1 = prev[e1]
    dt = ndimage.distance_transform_edt(T)
    return [(r, c, dt[r, c]) for r, c in out]


kf, cf, wf, hf = P['front']
ks, cs, ws, hs, sg = P['side']
kb, cb, wb, hb = P['back']
TF, TS, TB = tail(A.front, A.tail_below), tail(A.side, 0.62), tail(A.back, 0.62)
F = [((c - cf) / kf, (TF.shape[0] - r) / kf, d / kf) for r, c, d in line(TF)]
B = [(-(c - cb) / kb, (TB.shape[0] - r) / kb, d / kb) for r, c, d in line(TB)]
if B[0][1] < B[-1][1]:
    B.reverse()
if abs(F[0][0]) > abs(F[-1][0]):
    F.reverse()
pts = [p for p in B if p[1] > F[0][1] + 0.04 and abs(p[0]) < abs(F[0][0]) + 0.02]
cut_at = next((i for i in range(1, len(pts)) if pts[i][1] > pts[i - 1][1] + 0.01), len(pts))
pts = pts[:cut_at] + F
L = np.cumsum([0] + [np.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]) for i in range(1, len(pts))])
out = []
for s in np.linspace(0, L[-1], A.points):
    i = int(np.searchsorted(L, s).clip(0, len(pts) - 1))
    x, z, r = pts[i]
    sr = int(round(TS.shape[0] - z * ks))
    band = TS[max(0, sr - 3) : sr + 4]
    yc = np.nonzero(band)[1]
    y = (
        sg * (yc.mean() - cs) / ks if len(yc) else None
    )
    out.append([round(x, 3), y, round(z, 3), round(max(0.026, r), 3)])
ys_ = [p[1] for p in out if p[1] is not None]
for i, p in enumerate(out):
    if p[1] is None:
        p[1] = ys_[min(len(ys_) - 1, i)] if ys_ else 0.2
    p[1] = round(p[1], 3)
r0 = out[0]
out.insert(0, [r0[0], round(r0[1] - A.root_in, 3), round(r0[2] + A.root_in * 0.4, 3), r0[3]])
out[-2][3] = min(out[-2][3], 0.02)
out[-1][3] = 0.004
json.dump(out, open(A.out, 'w'))
print(json.dumps(out))
