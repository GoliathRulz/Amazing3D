import sys
import os
import json
import shutil
import argparse
import numpy as np
import trimesh
import scipy.sparse as sp
from scipy import ndimage as nd
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'rig'))
from formula import formula

CARVE_FILE = 'carve.obj'


ap = argparse.ArgumentParser()
ap.add_argument('src')
ap.add_argument('out')
ap.add_argument('--views', default='front,side,back')
ap.add_argument('--rim', type=float, default=0.45)
ap.add_argument('--most', type=float, default=0.025)
ap.add_argument('--art', nargs='+', required=True, help="view=path: the carve's own input pictures (RGBA)")
ap.add_argument('--smooth', type=int, default=6)
ap.add_argument('--rounds', type=int, default=2)
ap.add_argument('--near', type=float, default=4.0)
ap.add_argument('--keep')
A = ap.parse_args()
P = json.load(open(os.path.join(A.src, 'proj.json')))
H = P['H']
ART = dict(a_.split('=', 1) for a_ in A.art)
m = trimesh.load(os.path.join(A.src, CARVE_FILE), process=False)
Vo = m.vertices.copy()
V = np.stack([Vo[:, 0], -Vo[:, 2], Vo[:, 1]], 1)
F = m.faces
n = len(V)
E = m.edges_unique
Adj = sp.coo_matrix((np.ones(2 * len(E)), (np.r_[E[:, 0], E[:, 1]], np.r_[E[:, 1], E[:, 0]])), shape=(n, n)).tocsr()
deg = np.asarray(Adj.sum(1)).ravel()
deg[deg == 0] = 1
keep = np.zeros(n, bool)
if A.keep:
    keep = np.broadcast_to(
        formula(A.keep, {'x': V[:, 0], 'y': V[:, 1], 'z': V[:, 2], 'abs': np.abs, 'np': np}), (n,)
    ).copy()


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
    if nl > 1:
        sz = nd.sum(a_, lab, range(1, nl + 1))
        big = 1 + int(np.argmax(sz))
        bx = np.nonzero((lab == big).any(0))[0]
        ok = [
            i
            for i, sl in enumerate(nd.find_objects(lab), 1)
            if i == big
            or (sl[1].start > 0 and sl[1].stop < a_.shape[1] and sl[1].start >= bx.min() and sl[1].stop - 1 <= bx.max())
        ]
        a_ = np.isin(lab, ok)
    ys, xs = np.nonzero(a_)
    art = a_[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]
    if art.shape != (int(h), int(w)):
        raise SystemExit(
            "outlinefit: %s is %dx%d cropped, the carve read %dx%d: give the carve's own input"
            % (name, art.shape[1], art.shape[0], w, h)
        )
    a = np.radians(t)
    right = np.array([np.cos(a), np.sin(a), 0.0])
    look = np.array([np.sin(a), -np.cos(a), 0.0])
    return k, c, art, right, look


def project(Vb, k, c, right, art):
    hh = art.shape[0]
    u = Vb @ right * k + c
    r = hh * (1.0 - Vb[:, 2] / H)
    return u, r


def silhouette(Vb, k, c, right, art):
    """the carve's own outline in the picture: its triangles filled"""
    from PIL import ImageDraw

    u, r = project(Vb, k, c, right, art)
    im = Image.new('L', (art.shape[1], art.shape[0]))
    d = ImageDraw.Draw(im)
    for f in F:
        d.polygon([(u[i], r[i]) for i in f], fill=255)
    return np.asarray(im) > 0


def layover(sil, art):
    ea = art & ~nd.binary_erosion(art)
    eb = sil & ~nd.binary_erosion(sil)
    ys = np.nonzero(art)[0]
    tol = 0.01 * (ys.max() - ys.min())
    return float((nd.distance_transform_edt(~eb)[ea] <= tol).mean()), float(
        (nd.distance_transform_edt(~ea)[eb] <= tol).mean()
    )


rep = {}
names = [v for v in A.views.split(',') if v]
for nm in names:
    k, c, art, right, look = view(nm)
    rep[nm] = {'before': layover(silhouette(V, k, c, right, art), art)}
for _rnd in range(A.rounds):
    for nm in names:
        k, c, art, right, look = view(nm)
        sd = nd.distance_transform_edt(art) - nd.distance_transform_edt(~art)
        gy, gx = np.gradient(nd.gaussian_filter(sd, 1.5))
        N = trimesh.Trimesh(np.stack([V[:, 0], V[:, 2], -V[:, 1]], 1), F, process=False).vertex_normals
        N = np.stack([N[:, 0], -N[:, 2], N[:, 1]], 1)
        side = 1.0 - np.abs(N @ look) / A.rim
        side = np.clip(side, 0, 1)
        u, r = project(V, k, c, right, art)
        sil = silhouette(V, k, c, right, art)
        eg = sil & ~nd.binary_erosion(sil)
        dm = nd.distance_transform_edt(~eg)
        ui = np.clip(np.round(u).astype(int), 0, art.shape[1] - 1)
        ri = np.clip(np.round(r).astype(int), 0, art.shape[0] - 1)
        nu = N @ right
        nr = -N[:, 2]
        L_ = np.hypot(nu, nr) + 1e-9
        nu, nr = nu / L_, nr / L_
        d = sd[ri, ui] / k
        near = np.clip(1.0 - dm[ri, ui] / A.near, 0, 1)
        mv = np.clip(d, -A.most, A.most) * side * side * (3 - 2 * side) * near
        mv[keep] = 0.0
        step = np.outer(np.sign(nu) * np.minimum(1.0, np.abs(nu) / 0.5), right) * mv[:, None]
        for _ in range(A.smooth):
            step = 0.5 * step + 0.5 * (Adj @ step) / deg[:, None]
        V = V + step
for nm in names:
    k, c, art, right, look = view(nm)
    rep[nm]['after'] = layover(silhouette(V, k, c, right, art), art)
os.makedirs(A.out, exist_ok=True)
for f in os.listdir(A.src):
    if f != CARVE_FILE and os.path.isfile(os.path.join(A.src, f)):
        shutil.copy2(os.path.join(A.src, f), os.path.join(A.out, f))
trimesh.Trimesh(np.stack([V[:, 0], V[:, 2], -V[:, 1]], 1), F, process=False).export(os.path.join(A.out, CARVE_FILE))
json.dump(rep, open(os.path.join(A.out, 'outlinefit.json'), 'w'), indent=1)
for nm in names:
    print(
        'outlinefit: %s layover at 1%% %.3f/%.3f -> %.3f/%.3f'
        % ((nm,) + tuple(rep[nm]['before']) + tuple(rep[nm]['after']))
    )
