import os
import json
import shutil
import argparse
import numpy as np
import trimesh

ap = argparse.ArgumentParser()
ap.add_argument('src')
ap.add_argument('out')
ap.add_argument('--from', dest='z0', type=float, default=1.40)
ap.add_argument('--to', dest='z1', type=float, default=1.64)
ap.add_argument('--face', type=float, default=38.0)
ap.add_argument('--order', type=int, default=5)
ap.add_argument('--blend', type=float, default=15.0)
ap.add_argument('--most', type=float, default=0.0)
ap.add_argument('--width', type=float, default=0.2, help='half width (m) of the head looked at round the middle line')
A = ap.parse_args()
if A.z1 <= A.z0:
    raise SystemExit('roundsides: --to must be above --from')
face, blend, order = np.radians(A.face), np.radians(A.blend), A.order

m = trimesh.load(os.path.join(A.src, 'carve.obj'), force='mesh', process=False)
V = m.vertices.copy()
X, Hh, F = V[:, 0], V[:, 1], V[:, 2]
band = (Hh > A.z0 - 0.02) & (Hh < A.z1 + 0.02)
bins = np.arange(A.z0 - 0.02, A.z1 + 0.03, 0.01)
cen = []
for b in bins:
    k = (np.abs(Hh - b) < 0.006) & (np.abs(X) < A.width)
    cen.append((F[k].min() + F[k].max()) / 2 if k.sum() > 20 else np.nan)
cen = np.array(cen)
if np.isnan(cen).all():
    raise SystemExit('roundsides: no head found between %.2f and %.2f m' % (A.z0, A.z1))
ok = ~np.isnan(cen)
cen = np.interp(bins, bins[ok], cen[ok])
fc = np.interp(Hh, bins, cen)
th = np.arctan2(X, F - fc)
r = np.hypot(X, F - fc)


def basis(t):
    return np.column_stack([np.ones_like(t)] + [f(k * t) for k in range(1, order + 1) for f in (np.cos, np.sin)])


fitR = np.full(len(V), np.nan)
for b in bins:
    k = band & (np.abs(Hh - b) < 0.008) & (np.abs(th) > face) & (np.abs(X) < A.width)
    if k.sum() < 3 * (2 * order + 1):
        continue
    c, *_ = np.linalg.lstsq(basis(th[k]), r[k], rcond=None)
    on = band & (np.abs(Hh - b) <= 0.005) & (np.abs(X) < A.width)
    fitR[on] = basis(th[on]) @ c
w = np.clip((np.abs(th) - face) / blend, 0, 1) * np.clip((Hh - A.z0) / 0.02, 0, 1) * np.clip((A.z1 - Hh) / 0.02, 0, 1)
w[np.isnan(fitR)] = 0
fitR = np.where(np.isnan(fitR), r, fitR)
raw = w * (fitR - r)
step = np.clip(raw, -A.most, A.most) if A.most > 0 else raw
capped = int((np.abs(raw) > A.most).sum()) if A.most > 0 else 0
nr = r + step
V[:, 0] = np.where(w > 0, nr * np.sin(th), X)
V[:, 2] = np.where(w > 0, fc + nr * np.cos(th), F)
d = np.linalg.norm(V - m.vertices, axis=1)
moved = d > 1e-5
rep = {
    'tool': 'roundsides',
    'from': A.z0,
    'to': A.z1,
    'face_deg': A.face,
    'order': order,
    'blend_deg': A.blend,
    'moved': int(moved.sum()),
    'most_mm': round(1000 * float(d.max()), 2),
    'mean_mm': round(1000 * float(d[w > 0].mean()) if (w > 0).any() else 0.0, 2),
    'capped': capped,
}
print(
    'roundsides: %d points moved, most %.1f mm, mean %.1f mm%s'
    % (rep['moved'], rep['most_mm'], rep['mean_mm'], (', %d held at --most' % capped) if capped else '')
)
if os.path.abspath(A.src) != os.path.abspath(A.out):
    if os.path.exists(A.out):
        shutil.rmtree(A.out)
    shutil.copytree(A.src, A.out)
m.vertices = V
m.export(os.path.join(A.out, 'carve.obj'))
json.dump(rep, open(os.path.join(A.out, 'roundsides.json'), 'w'), indent=1)
