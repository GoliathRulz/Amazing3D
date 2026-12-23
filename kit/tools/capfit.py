import sys
import numpy as np
import trimesh
from PIL import Image
from scipy.ndimage import gaussian_filter1d

head, ref, fp, sp, bp, out = sys.argv[1:7]
rv = trimesh.load(ref, force='mesh', process=False).vertices
y1 = rv[:, 1].max()
HU = y1 - rv[:, 1].min()
xc = (rv[:, 0].max() + rv[:, 0].min()) / 2
zc = (rv[:, 2].max() + rv[:, 2].min()) / 2


def art(p):
    im = np.array(Image.open(p).convert('RGBA')).astype(int)
    A = im[:, :, 3] > 128
    ys, xs = np.nonzero(A)
    top, bot = ys.min(), ys.max()
    sc = (bot - top) / HU
    cx = (xs.min() + xs.max()) / 2
    T = A & (im[:, :, 1] > im[:, :, 0] + 12) & (im[:, :, 2] > im[:, :, 0] + 5)
    T[int(top + 0.2 * (bot - top)) :] = False
    from scipy import ndimage

    L, n = ndimage.label(ndimage.binary_opening(T, iterations=2))
    ys_, xs_ = np.nonzero(L)
    i = ys_.argmin()
    T = (
        L == L[ys_[i], xs_[i]]
    )
    return T, top, sc, cx


F, ftop, fsc, fcx = art(fp)
S, stop, ssc, scx = art(sp)
B, btop, bsc, bcx = art(bp)
r_, c_ = np.nonzero(S)
Y = y1 - (r_ - stop) / ssc
Z = (c_ - scx) / ssc + zc
H0 = trimesh.load(head, force='mesh', process=False)
P = H0.vertices
zb = np.linspace(Z.min(), Z.max(), 40)
edge = []
for i in range(len(zb) - 1):
    s = (Z >= zb[i]) & (Z < zb[i + 1])
    if s.sum():
        edge.append((Z[s].mean(), Y[s].min()))
edge = np.array(edge)
k = np.polyfit(edge[:, 0], edge[:, 1], 1)[0]
th = np.arctan(k)
print('brim tilt %.1f degrees (front %s)' % (np.degrees(th), 'up' if k > 0 else 'down'))
c, s = np.cos(th), np.sin(th)


def to_uw(y, z):
    return y * c - z * s, y * s + z * c


def from_uw(u, w):
    return u * c + w * s, -u * s + w * c


U, W = to_uw(Y, Z)
u0 = np.percentile(U, 1)
u1 = U.max()
us = np.linspace(u1, u0, 50)
rings = []


def width(yy):
    w = []
    for T, top, sc in ((F, ftop, fsc), (B, btop, bsc)):
        row = int(round(top + (y1 - yy) * sc))
        t = np.nonzero(T[row])[0] if 0 <= row < T.shape[0] else []
        if len(t) > 3:
            w.append((t.max() - t.min()) / 2 / sc)
    return max(w) if w else None


for uu in us[1:]:
    sel = np.abs(U - uu) < (u1 - u0) / 60
    if sel.sum() < 3:
        continue
    w0, w1 = W[sel].min(), W[sel].max()
    yy, _ = from_uw(uu, (w0 + w1) / 2)
    a = width(yy)
    if a is None:
        a = rings[-1][1] if rings else None
    if a:
        rings.append([uu, a, (w0 + w1) / 2, (w1 - w0) / 2])
R = np.array(rings)
for j in (1, 2, 3):
    R[:, j] = gaussian_filter1d(R[:, j], 2.5, mode='nearest')
R[:, 1] = np.maximum.accumulate(R[:, 1])
R[:, 3] = np.maximum.accumulate(R[:, 3])
x0 = xc
N = 72
t = np.linspace(0, 2 * np.pi, N, endpoint=False)
e = 2.3
sx = np.sign(np.cos(t)) * np.abs(np.cos(t)) ** (2 / e)
sw = np.sign(np.sin(t)) * np.abs(np.sin(t)) ** (2 / e)
yt, zt = from_uw(u1, R[0, 2])
V = [[x0, yt, zt]]
Fc = []
for uu, a, wm, b in R:
    yy, zz = from_uw(uu, wm + b * sw)
    V += [[x0 + a * sx[i], yy[i], zz[i]] for i in range(N)]
for i in range(N):
    Fc.append([0, 1 + (i + 1) % N, 1 + i])
for r in range(len(R) - 1):
    o, p = 1 + r * N, 1 + (r + 1) * N
    for i in range(N):
        j = (i + 1) % N
        Fc += [[o + i, o + j, p + j], [o + i, p + j, p + i]]
V = np.array(V)
last = 1 + (len(R) - 1) * N
cen = V[last : last + N].mean(0)
V = np.vstack([V, cen])
ci = len(V) - 1
for i in range(N):
    Fc.append([last + i, last + (i + 1) % N, ci])
cap = trimesh.Trimesh(V, np.array(Fc), process=True)
cap.fix_normals()
pu, pw = to_uw(P[:, 1], P[:, 2])
kill = pu > u1
idx = np.clip(np.searchsorted(-R[:, 0], -pu), 0, len(R) - 1)
rr = R[idx]
inside = (np.abs((P[:, 0] - x0) / (rr[:, 1] * 1.15)) ** e + np.abs((pw - rr[:, 2]) / (rr[:, 3] * 1.15)) ** e) <= 1
kill |= (pu >= u0 - 0.003) & inside
H2 = trimesh.Trimesh(P, H0.faces[~kill[H0.faces].any(1)], process=True)
H2.remove_unreferenced_vertices()
parts = H2.split(only_watertight=False)
parts = [q for q in parts if len(q.faces) > 0.002 * len(H0.faces)]
H2 = trimesh.util.concatenate(parts)
print('head faces', len(H0.faces), '->', len(H2.faces), 'cap faces', len(cap.faces), 'cap rows', len(R))
trimesh.util.concatenate([H2, cap]).export(out)
cap.export(out.replace('.obj', '-cap.obj'))
