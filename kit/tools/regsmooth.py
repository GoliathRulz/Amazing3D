import os
import sys
import numpy as np
import trimesh
import scipy.sparse as sp

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'rig'))
from formula import formula

m = trimesh.load(sys.argv[1], process=False)
V = m.vertices.copy()
x, y, z = V[:, 0], -V[:, 2], V[:, 1]
reg = formula(sys.argv[3], {'x': x, 'y': y, 'z': z, 'abs': np.abs, 'np': np})
E = m.edges_unique
n = len(V)
A = sp.coo_matrix((np.ones(2 * len(E)), (np.r_[E[:, 0], E[:, 1]], np.r_[E[:, 1], E[:, 0]])), shape=(n, n)).tocsr()
d = np.asarray(A.sum(1)).ravel()
d[d == 0] = 1
w = reg.astype(float)
for _ in range(4):
    w = np.maximum(w, (A @ w) / d * 0.8)
for _ in range(int(sys.argv[4])):
    V += 0.5 * w[:, None] * ((A @ V) / d[:, None] - V)
print('regsmooth: %d points' % reg.sum())
trimesh.Trimesh(V, m.faces, process=False).export(sys.argv[2])
