import os
import sys
import numpy as np
import trimesh
import scipy.sparse as sp

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'rig'))
from formula import formula

src, dst, ex = sys.argv[1:4]
lim = float(sys.argv[4]) if len(sys.argv) > 4 else 0.010
it = int(sys.argv[5]) if len(sys.argv) > 5 else 40
m = trimesh.load(src, process=False)
Vo = m.vertices.copy()
x, y, z = Vo[:, 0], -Vo[:, 2], Vo[:, 1]
reg = formula(ex, {'x': x, 'y': y, 'z': z, 'abs': np.abs, 'np': np})
E = m.edges_unique
n = len(Vo)
A = sp.coo_matrix((np.ones(2 * len(E)), (np.r_[E[:, 0], E[:, 1]], np.r_[E[:, 1], E[:, 0]])), shape=(n, n)).tocsr()
d = np.asarray(A.sum(1)).ravel()
d[d == 0] = 1
S = Vo.copy()
for _ in range(it):
    S = 0.5 * S + 0.5 * (A @ S) / d[:, None]
off = np.linalg.norm(Vo - S, axis=1)
bad = reg & (off > lim)
w = bad.astype(float)
for _ in range(3):
    w = np.maximum(w, (A @ w) / d * 0.8)
w = np.where(reg, w, 0)
V = Vo + (S - Vo) * w[:, None]
print('deflap: %d points off the skin by more than %.0f mm set back' % (bad.sum(), lim * 1000))
trimesh.Trimesh(V, m.faces, process=False).export(dst)
