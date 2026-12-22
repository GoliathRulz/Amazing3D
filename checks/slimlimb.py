import sys
import numpy as np
import trimesh

a_ = sys.argv[1:]


def opt(n, d=None):
    return a_[a_.index(n) + 1] if n in a_ else d


src, dst = a_[0], a_[1]
A, B = [np.array([float(v) for v in s.split(',')]) for s in a_[2:4]]
R, F = float(a_[4]), float(a_[5])
END = float(opt('--ends', 0.15))
side = np.array([float(v) for v in opt('--side').split(',')]) if opt('--side') else None
m = trimesh.load(src, process=False)
V = np.stack([m.vertices[:, 0], -m.vertices[:, 2], m.vertices[:, 1]], 1)
d = B - A
L = np.linalg.norm(d)
d = d / L
t = (V - A) @ d / L
foot = A + np.outer(t * L, d)
off = V - foot
r = np.linalg.norm(off, axis=1)


def ss(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


w = ss(t / END) * ss((1 - t) / END) * ss((R - r) / (0.25 * R))
if side is not None:
    s_ = side - d * (side @ d)
    s_ = s_ / (np.linalg.norm(s_) or 1)
    w = w * ss((off @ s_) / np.maximum(r, 1e-9) / 0.7)
V = foot + off * (1 + (F - 1) * w)[:, None]
print('slimlimb: %d points moved, most %.1f mm' % ((w > 0.01).sum(), 1000 * float((np.abs(F - 1) * w * r).max())))
trimesh.Trimesh(np.stack([V[:, 0], V[:, 2], -V[:, 1]], 1), m.faces, process=False).export(dst)
