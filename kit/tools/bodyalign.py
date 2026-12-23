import json
import argparse
import numpy as np
import trimesh
from scipy import ndimage as nd, optimize
from PIL import Image, ImageDraw

ap = argparse.ArgumentParser()
ap.add_argument('cdir')
ap.add_argument('mesh')
ap.add_argument('out')
ap.add_argument('--art', nargs='+')
ap.add_argument('--down', type=int, default=3)
A = ap.parse_args()
P = json.load(open(A.cdir + '/proj.json'))
H = P['H']
ART = dict(a.split('=', 1) for a in A.art)
m = trimesh.load(A.mesh, process=False)
Vo = m.vertices.copy()
F = m.faces
V0 = np.stack([Vo[:, 0], -Vo[:, 2], Vo[:, 1]], 1)


def view(name):
    if name == 'front':
        k, c, w, h = P['front'][:4]
        t = 0.0
    elif name == 'back':
        k, c, w, h = P['back'][:4]
        t = 180.0
    else:
        k, c, w, h, sg = P['side']
        t = 270.0 if sg < 0 else 90.0
    a_ = np.asarray(Image.open(ART[name]).convert('RGBA'))[..., 3] > 128
    lab, nl = nd.label(a_)
    sz = nd.sum(a_, lab, range(1, nl + 1))
    a_ = lab == 1 + int(np.argmax(sz))
    ys, xs = np.nonzero(a_)
    art = a_[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]
    a = np.radians(t)
    right = np.array([np.cos(a), np.sin(a), 0.0])
    d = A.down
    return k / d, c / d, art[::d, ::d], right


VW = {n: view(n) for n in ('front', 'side', 'back')}


def sil(V, k, c, art, right):
    u = V @ right * k + c
    r = art.shape[0] * (1.0 - V[:, 2] / H)
    im = Image.new('L', (art.shape[1], art.shape[0]))
    d = ImageDraw.Draw(im)
    for f in F:
        d.polygon([(u[i], r[i]) for i in f], fill=255)
    return np.asarray(im) > 0


def rot(rx, ry, rz):
    cx, sx, cy, sy, cz, sz = np.cos(rx), np.sin(rx), np.cos(ry), np.sin(ry), np.cos(rz), np.sin(rz)
    return (
        np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
        @ np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
        @ np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    )


ctr = V0.mean(0)


def tf(p):
    s, tx, ty, tz, rx, ry, rz = p
    return (V0 - ctr) @ rot(np.radians(rx), np.radians(ry), np.radians(rz)).T * s + ctr + [tx, ty, tz]


def score(p, each=False):
    V = tf(p)
    out = {}
    for n, (k, c, art, right) in VW.items():
        s_ = sil(V, k, c, art, right)
        out[n] = (s_ & art).sum() / max(1, (s_ | art).sum())
    return out if each else -np.mean(list(out.values()))


p0 = np.array([1, 0, 0, 0, 0, 0, 0.0])
print('before', score(p0, True), flush=True)
r = optimize.minimize(score, p0, method='Powell', options=dict(xtol=1e-3, ftol=1e-4, maxfev=400))
print('params', np.round(r.x, 4).tolist(), 'after', score(r.x, True), flush=True)
V = tf(r.x)
Vout = np.stack([V[:, 0], V[:, 2], -V[:, 1]], 1)
trimesh.Trimesh(Vout, F, process=False).export(A.out)
