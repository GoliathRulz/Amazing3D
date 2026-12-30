import argparse
import os
import shutil
import numpy as np

CARVE_FILE = 'carve.obj'


ap = argparse.ArgumentParser()
ap.add_argument('src')
ap.add_argument('out')
ap.add_argument('--box', action='append', default=[])
ap.add_argument('--smooth', action='append', default=[])
ap.add_argument('--ease', type=float, default=0.1)
A = ap.parse_args()
os.makedirs(A.out, exist_ok=True)
for f in os.listdir(A.src):
    if f != CARVE_FILE and os.path.isfile(os.path.join(A.src, f)):
        shutil.copy(os.path.join(A.src, f), A.out)
lines = open(os.path.join(A.src, CARVE_FILE)).read().split('\n')
vi = [i for i, l in enumerate(lines) if l.startswith('v ')]
V = np.array([[float(t) for t in lines[i].split()[1:4]] for i in vi])
x = V[:, 0].copy()
y = -V[:, 2]
z = V[:, 1]
for b in A.box:
    q = [float(t) for t in b.split(',')]
    y0, y1, z0, z1, w = q[:5]
    cx = q[5] if len(q) > 5 else 0.0
    dy = np.maximum(np.maximum(y0 - y, y - y1), 0)
    dz = np.maximum(np.maximum(z0 - z, z - z1), 0)
    s = (1 - np.clip(dy / max(A.ease, 1e-6), 0, 1)) * (1 - np.clip(dz / max(A.ease, 1e-6), 0, 1))
    near = s > 0
    if not near.any():
        continue
    iy = np.floor(y / 0.01).astype(int)
    iz = np.floor(z / 0.01).astype(int)
    key = iy * 100000 + iz
    hw = {}
    for k_, v_ in zip(key[near], np.abs(x[near] - cx)):
        hw[k_] = max(hw.get(k_, 0.0), v_)
    h = np.array([hw.get(k_, 0.0) for k_ in key[near]])
    f = np.where(h > w, w / np.maximum(h, 1e-9), 1.0)
    f = 1 - s[near] * (1 - f)
    x[near] = cx + (x[near] - cx) * f
    print('squeeze: %d points in %s narrowed (widest slice %.3f m, held to %.3f)' % ((f < 0.999).sum(), b, h.max(), w))
if A.smooth:
    import scipy.sparse as sp_

    fi = [i for i, l in enumerate(lines) if l.startswith('f ')]
    F = np.array([[int(t.split('/')[0]) - 1 for t in lines[i].split()[1:4]] for i in fi])
    r_ = np.concatenate([F[:, 0], F[:, 1], F[:, 2], F[:, 1], F[:, 2], F[:, 0]])
    c_ = np.concatenate([F[:, 1], F[:, 2], F[:, 0], F[:, 0], F[:, 1], F[:, 2]])
    M = sp_.csr_matrix((np.ones(len(r_)), (r_, c_)), shape=(len(V), len(V)))
    M.data[:] = 1.0
    deg = np.asarray(M.sum(1)).ravel()
    Pm = np.column_stack([x, V[:, 1], V[:, 2]])
    for b in A.smooth:
        q = [float(t) for t in b.split(',')]
        x0, x1, y0, y1, z0, z1, n = q
        d_ = np.max([x0 - x, x - x1, y0 - y, y - y1, z0 - z, z - z1], axis=0)
        wgt = 1 - np.clip(d_ / max(A.ease, 1e-6), 0, 1)
        for _ in range(int(n)):
            avg = (M @ Pm) / np.maximum(deg, 1)[:, None]
            Pm = Pm + wgt[:, None] * 0.5 * (avg - Pm)
        print('squeeze: %d points smoothed %d times in %s' % ((wgt > 0).sum(), int(n), b))
    x = Pm[:, 0]
    V[:, 1] = Pm[:, 1]
    V[:, 2] = Pm[:, 2]
for j, i in enumerate(vi):
    lines[i] = 'v %.6f %.6f %.6f' % (x[j], V[j, 1], V[j, 2])
open(os.path.join(A.out, CARVE_FILE), 'w').write('\n'.join(lines))
print('squeeze: wrote', os.path.join(A.out, CARVE_FILE))
