import sys
import numpy as np
import trimesh
import scipy.sparse as sp

src, ref, out = sys.argv[1:4]
z0, z1, xh, ymin = map(float, sys.argv[4:8])
it = int(sys.argv[8])
m = trimesh.load(src, process=False)
V = np.stack([m.vertices[:, 0], -m.vertices[:, 2], m.vertices[:, 1]], 1)
r = trimesh.load(ref, process=False)
R = np.stack([r.vertices[:, 0], -r.vertices[:, 2], r.vertices[:, 1]], 1)
zb = np.floor(R[:, 2] / 0.01).astype(int)
xb = np.floor(R[:, 0] / 0.02).astype(int)
prof = {}
for a, b, y in zip(zb, xb, R[:, 1]):
    prof[(a, b)] = max(prof.get((a, b), -9), y)
k = np.array([prof.get((int(np.floor(z / 0.01)), int(np.floor(x / 0.02))), 9) for x, z in zip(V[:, 0], V[:, 2])])
reg = (V[:, 2] > z0) & (V[:, 2] < z1) & (np.abs(V[:, 0]) < xh) & (V[:, 1] > ymin)
cl = reg & (V[:, 1] > k + 0.003)
V[cl, 1] = k[cl] + 0.003
print('clamped', cl.sum(), 'region', reg.sum())
E = m.edges_unique
n = len(V)
A = sp.coo_matrix((np.ones(2 * len(E)), (np.r_[E[:, 0], E[:, 1]], np.r_[E[:, 1], E[:, 0]])), shape=(n, n)).tocsr()
d = np.asarray(A.sum(1)).ravel()
d[d == 0] = 1
w = reg.astype(float)
for _ in range(3):
    w = np.maximum(w, (A @ w) / d * 0.9)
for _ in range(it):
    V += 0.5 * w[:, None] * ((A @ V) / d[:, None] - V)
trimesh.Trimesh(np.stack([V[:, 0], V[:, 2], -V[:, 1]], 1), m.faces, process=False).export(out)
