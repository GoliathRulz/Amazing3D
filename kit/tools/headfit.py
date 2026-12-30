import os
import json
import shutil
import argparse
import numpy as np
import trimesh
import scipy.sparse as sp

CARVE_FILE = 'carve.obj'


FAMILIES = {
    'round': (2.0, 0.55, 0.55, 0.60),
    'long': (2.2, 0.50, 0.50, 0.55),
    'square': (3.0, 0.40, 0.40, 0.35),
    'heart': (2.2, 0.45, 0.50, 0.75),
    'broad': (3.4, 0.35, 0.35, 0.40),
}
ap = argparse.ArgumentParser()
ap.add_argument('src')
ap.add_argument('out')
ap.add_argument('--chin', type=float, required=True)
ap.add_argument('--eyes', type=float, required=True)
ap.add_argument('--family', default='auto')
ap.add_argument('--brow', type=float)
ap.add_argument('--cheek', type=float)
ap.add_argument('--jaw', type=float)
ap.add_argument('--power', type=float)
ap.add_argument('--nose')
ap.add_argument('--nose-w', type=float, default=0.02)
ap.add_argument('--back', type=float, default=0.35)
ap.add_argument('--res', type=float, default=0.004)
ap.add_argument('--smooth', type=int, default=4)
A = ap.parse_args()

m = trimesh.load(os.path.join(A.src, CARVE_FILE), process=False)
V = m.vertices.copy()
top = V[:, 1].max()
p = A.res
lo = np.array([-0.4, A.chin - 0.04, V[:, 2].min() - 0.01])
hi = np.array([0.4, top + p, V[:, 2].max() + 0.01])
xs = np.arange(lo[0], hi[0], p) + p / 2
ys = np.arange(lo[1], hi[1], p) + p / 2
zs = np.arange(lo[2], hi[2], p) + p / 2

X, Y = np.meshgrid(xs, ys, indexing='ij')
org = np.stack([X.ravel(), Y.ravel(), np.full(X.size, lo[2] - 0.05)], 1)
loc, ir, _ = m.ray.intersects_location(org, np.tile([0, 0, 1.0], (len(org), 1)), multiple_hits=True)
G = np.zeros((len(xs), len(ys), len(zs)), bool)
o_ = np.lexsort((loc[:, 2], ir))
ir = ir[o_]
lz = loc[o_, 2]
st = np.r_[0, np.flatnonzero(np.diff(ir)) + 1, len(ir)]
for a, b in zip(st[:-1], st[1:]):
    i, j = divmod(ir[a], len(ys))
    zz = np.unique(np.round(lz[a:b], 6))
    for k in range(0, len(zz) - 1, 2):
        G[i, j, (zs > zz[k]) & (zs < zz[k + 1])] = True
mid = np.abs(xs) < 0.006
F = np.full(len(ys), np.nan)
B = np.full(len(ys), np.nan)
W = np.full(len(ys), np.nan)
for j in range(len(ys)):
    c = G[mid, j, :].any(0)
    if not c.any():
        continue
    zi = np.flatnonzero(c)
    F[j] = zs[zi[-1]]
    B[j] = zs[zi[0]]
    fr = G[:, j, zs > F[j] - 0.05].any(1)
    if fr.any():
        xi = np.flatnonzero(fr)
        W[j] = max(-xs[xi[0]], xs[xi[-1]]) + p / 2
ok = ~np.isnan(F)


def at(arr, h):
    return float(np.interp(h, ys[ok], arr[ok]))


if A.nose:
    n1, n0 = [float(v) for v in A.nose.split(',')]
else:
    band = ok & (ys > A.chin + 0.02) & (ys < A.eyes - 0.01)
    hb = ys[band]
    fb = F[band]
    base = np.interp(hb, [hb[0], hb[-1]], [fb[0], fb[-1]])
    bump = fb - base
    k = int(np.argmax(bump))
    if bump[k] < 0.008:
        n0 = n1 = None
    else:
        a = k
        b = k
        while a > 0 and bump[a - 1] > 0.25 * bump[k]:
            a -= 1
        while b < len(hb) - 1 and bump[b + 1] > 0.25 * bump[k]:
            b += 1
        n0, n1 = float(hb[a]), float(hb[b])
P = F.copy()
if n0 is not None:
    nb = (ys >= n0) & (ys <= n1)
    P[nb] = np.interp(ys[nb], [n0, n1], [at(F, n0), at(F, n1)])

fam = A.family
cheekW = at(W, A.eyes - 0.02)
jawW = at(W, A.chin + 0.25 * (A.eyes - A.chin))
length = top - A.chin
if fam == 'auto':
    r = jawW / cheekW
    fam = (
        'heart'
        if r < 0.75
        else 'long'
        if length / (2 * cheekW) > 1.45
        else ('broad' if 2 * cheekW > 0.8 * length else 'square')
        if r > 0.92
        else 'round'
    )
pw, kb, kc, kj = FAMILIES[fam]
pw = A.power if A.power is not None else pw
kb = A.brow if A.brow is not None else kb
kc = A.cheek if A.cheek is not None else kc
kj = A.jaw if A.jaw is not None else kj


def kfall(
    h,
):
    return float(np.interp(h, [A.chin, (n0 or A.chin + 0.04), A.eyes, A.eyes + 0.06], [kj, kj, kc, kb]))


moved = np.zeros(len(V), bool)
fr_ = np.zeros(len(V))
bk_ = np.zeros(len(V))
for vi, (x, y, z) in enumerate(V):
    if y < A.chin - 0.02 or y > top:
        continue
    w = min(1.0, max(0.0, (y - (A.chin - 0.02)) / 0.03))
    w = w * w * (3 - 2 * w)
    Wh = at(W, y)
    Ph = at(P, y)
    Fh = at(F, y)
    Bh = at(B, y)
    if Wh <= 0.01:
        continue
    u = min(1.8, abs(x) / Wh)
    front = Ph - kfall(y) * Wh * u**pw
    if n0 is not None and n0 <= y <= n1 and abs(x) < A.nose_w:
        front = max(front, Fh - (Fh - Ph) * (abs(x) / A.nose_w) ** 2)
    back = Bh + A.back * Wh * min(u, 1.0) ** 2
    if z > front:
        V[vi, 2] = z - w * (z - front)
        moved[vi] = True
    elif z < back and z < 0:
        V[vi, 2] = z + w * (back - z)
        moved[vi] = True

E = m.edges_unique
n = len(V)
Adj = sp.coo_matrix((np.ones(2 * len(E)), (np.r_[E[:, 0], E[:, 1]], np.r_[E[:, 1], E[:, 0]])), shape=(n, n)).tocsr()
sel = moved | (Adj @ moved.astype(float) > 0)
deg = np.asarray(Adj.sum(1)).ravel()
deg[deg == 0] = 1
for _ in range(A.smooth):
    avg = (Adj @ V) / deg[:, None]
    V[sel] = 0.5 * V[sel] + 0.5 * avg[sel]

os.makedirs(A.out, exist_ok=True)
for f in os.listdir(A.src):
    if f != CARVE_FILE and os.path.isfile(os.path.join(A.src, f)):
        shutil.copy2(os.path.join(A.src, f), os.path.join(A.out, f))
trimesh.Trimesh(V, m.faces, process=False).export(os.path.join(A.out, CARVE_FILE))

sig = []
for t in np.linspace(0.05, 0.75, 12):
    h = A.chin + t * length
    Wh = at(W, h)
    Ph = at(P, h)
    sig.append(round(Wh / length, 4))
    for u in np.linspace(0, 1, 7):
        sig.append(round((Ph - kfall(h) * Wh * u**pw - at(B, h)) / length, 4))
rep = {
    'family': fam,
    'auto': A.family == 'auto',
    'power': pw,
    'brow': kb,
    'cheek': kc,
    'jaw': kj,
    'nose': [n0, n1],
    'nose_w': A.nose_w,
    'back': A.back,
    'chin': A.chin,
    'eyes': A.eyes,
    'top': round(float(top), 4),
    'jaw_to_cheek': round(jawW / cheekW, 3),
    'length_to_width': round(length / (2 * cheekW), 3),
    'moved': int(moved.sum()),
    'signature': sig,
}
json.dump(rep, open(os.path.join(A.out, 'headfit.json'), 'w'), indent=1)
print(
    "headfit: %s head (jaw/cheek %.2f, length/width %.2f), nose %s, %d points moved onto the face's curve"
    % (fam, rep['jaw_to_cheek'], rep['length_to_width'], 'none' if n0 is None else '%.3f-%.3f' % (n0, n1), rep['moved'])
)
