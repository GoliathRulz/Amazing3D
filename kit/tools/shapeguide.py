import sys
import os
import json
import numpy as np
import trimesh
from scipy import ndimage

a = sys.argv[1:]


def opt(k, d=None):
    return a[a.index(k) + 1] if k in a else d


if len(a) < 3 or a[0] not in ('make', 'fit'):
    print(open(__file__).read().split('import sys')[0])
    sys.exit(2)


def load(p, frame):
    if os.path.isdir(p):
        p, frame = os.path.join(p, 'carve.obj'), 'carveobj'
    if p.lower().endswith(
        '.obj'
    ):
        V, F = [], []
        for ln in open(p):
            if ln.startswith('v '):
                V.append([float(x) for x in ln.split()[1:4]])
            elif ln.startswith('f '):
                F.append([int(x.split('/')[0]) - 1 for x in ln.split()[1:4]])
        V = np.array(V, float).reshape(-1, 3)
        F = np.array(F, int).reshape(-1, 3)
    else:
        m = trimesh.load(p, force='mesh', process=False)
        V = np.asarray(m.vertices, float)
        F = np.asarray(m.faces, int)
    if not len(V) or not len(F):
        print('shapeguide: %s has no faces' % p, file=sys.stderr)
        sys.exit(2)
    if frame in ('gltf', 'carveobj'):
        V = np.stack([V[:, 0], -V[:, 2], V[:, 1]], 1)
    return V, F


def stand(V):
    c = np.array([(V[:, 0].min() + V[:, 0].max()) / 2, (V[:, 1].min() + V[:, 1].max()) / 2, V[:, 2].min()])
    return V - c


if a[0] == 'make':
    src, out = a[1], a[2]
    cell = float(opt('--cell', 0.03))
    V, F = load(src, opt('--frame', 'kit'))
    V = stand(V)
    m = trimesh.Trimesh(V, F, process=False)
    box = np.ptp(V, axis=0)
    if not (0.002 <= cell <= 0.5 * box.max()):
        print('shapeguide: --cell %.4f does not fit a %.2f m figure' % (cell, box.max()), file=sys.stderr)
        sys.exit(2)
    org = V.min(0) - cell
    dims = np.ceil((V.max(0) + cell - org) / cell).astype(int)
    occ = np.zeros(dims, bool)
    pts = np.concatenate([V, m.sample(max(20000, int(m.area / (cell * cell) * 8)))])
    ijk = np.clip(((pts - org) / cell).astype(int), 0, dims - 1)
    occ[ijk[:, 0], ijk[:, 1], ijk[:, 2]] = True
    occ = ndimage.binary_fill_holes(occ)
    g = {
        'frame': 'kit',
        'box': [round(float(x), 4) for x in box],
        'cell': cell,
        'origin': [round(float(x), 5) for x in org],
        'dims': [int(x) for x in dims],
        'fill': np.packbits(occ.transpose(2, 1, 0).ravel()).tobytes().hex(),
        'from': os.path.basename(os.path.normpath(src)),
    }
    json.dump(g, open(out, 'w'))
    print(
        'shapeguide: %s, box %.2f x %.2f x %.2f m, %d of %d cells (%.0f mm)'
        % (out, *box, int(occ.sum()), occ.size, cell * 1000)
    )
    sys.exit(0)

src, gf, out = a[1], a[2], a[3] if len(a) > 3 and not a[3].startswith('--') else None
CHECK = '--check' in a
if not CHECK and not out:
    print('shapeguide: fit needs <out.obj> (or --check)', file=sys.stderr)
    sys.exit(2)
TOL = float(opt('--tol', 0.01))
MAXS = float(opt('--max-stretch', 0.25))
MISS = float(opt('--miss-max', 0.05))
try:
    G = json.load(open(gf))
    box = np.array(G['box'], float)
    cell = float(G['cell'])
    org = np.array(G['origin'], float)
    dims = np.array(G['dims'], int)
    bits = np.unpackbits(np.frombuffer(bytes.fromhex(G['fill']), np.uint8))[: int(np.prod(dims))]
    occ = bits.reshape(dims[2], dims[1], dims[0]).transpose(2, 1, 0).astype(bool)
    if not (G.get('frame') == 'kit' and box.shape == (3,) and (box > 0).all() and occ.any()):
        raise AssertionError(
            "G.get('frame') == 'kit' and box.shape == (3,) and (box > 0).all() and occ.any() does not hold"
        )
except Exception as e:
    print('shapeguide: bad guide %s (%s)' % (gf, e), file=sys.stderr)
    sys.exit(2)
V, F = load(src, opt('--frame', 'gltf'))
V = stand(V)
size = np.ptp(V, axis=0)
k = box / np.maximum(size, 1e-9)
u = float(np.exp(np.log(k).mean()))
stretch = k / u - 1
rep = {
    'shape': os.path.basename(src),
    'guide': os.path.basename(gf),
    'scale': [round(float(x), 4) for x in k],
    'stretch': [round(float(x), 4) for x in stretch],
}
if np.abs(stretch).max() > MAXS:
    rep['refused'] = 'stretched %.0f%% on %s (most %.0f%%): the wrong shape for this figure, not a wrong build' % (
        100 * np.abs(stretch).max(),
        'xyz'[int(np.abs(stretch).argmax())],
        100 * MAXS,
    )
    print(json.dumps(rep))
    print('shapeguide: ' + rep['refused'], file=sys.stderr)
    sys.exit(3)
V = V * k
H = box[2]
tol = max(TOL * H, 0.5 * cell)
from scipy.ndimage import gaussian_filter, map_coordinates

FLD = gaussian_filter(np.pad(occ, 3).astype(float), 1.0)
GR = np.gradient(FLD, cell)
O3 = org - 3 * cell


def at(P, A):
    return map_coordinates(A, ((P - O3) / cell - 0.5).T, order=1, mode='nearest')


dist, near = ndimage.distance_transform_edt(~occ, return_indices=True)


def cells(P):
    return np.clip(np.floor((P - org) / cell).astype(int), 0, dims - 1)


def outside(P):
    """How far each point lies past the block-out's cells (0 in a filled cell), and where it lands pulled back: on the
    smooth surface by Newton steps where the distance field reaches it, else into the nearest filled cell (a thin part)."""
    c = cells(P)
    inside = occ[c[:, 0], c[:, 1], c[:, 2]]
    n = np.stack([near[i][c[:, 0], c[:, 1], c[:, 2]] for i in range(3)], 1)
    lo = org + n * cell
    box = np.clip(P, lo, lo + cell)
    d = np.where(inside, 0.0, np.linalg.norm(P - box, axis=1))
    Q = P.copy()
    o = ~inside
    if o.any():
        q = Q[o]
        for _ in range(12):
            f2 = at(q, FLD)
            g = np.stack([at(q, GR[i]) for i in range(3)], 1)
            gn = np.maximum(np.linalg.norm(g, axis=1), 1e-6)
            step = np.clip((0.505 - f2) / gn, 0, cell)
            q = q + (g / gn[:, None]) * step[:, None]
        ok = at(q, FLD) >= 0.5
        ok &= np.linalg.norm(q - P[o], axis=1) <= np.linalg.norm(box[o] - P[o], axis=1) + 2 * cell
        Q[o] = np.where(ok[:, None], q, box[o])
    return d, Q, box


d0, q0, _ = outside(V)
out0 = d0 > tol
rep['outside_before'] = round(float(out0.mean()), 5)
rep['worst_mm'] = round(float(d0.max() * 1000), 1)
outer = occ & ~ndimage.binary_erosion(occ)
oc = np.argwhere(outer)
centres = org + (oc + 0.5) * cell
from scipy.spatial import cKDTree

m = trimesh.Trimesh(V, F, process=False)
S = np.concatenate([V, m.sample(min(200000, max(20000, len(V) * 2)))])
gap = cKDTree(S).query(centres)[0]
miss = gap > 1.5 * cell
rep['missing_outer'] = round(float(miss.mean()), 5)
if miss.any():
    mg = np.zeros(dims, bool)
    mo = oc[miss]
    mg[mo[:, 0], mo[:, 1], mo[:, 2]] = True
    lab, nl = ndimage.label(mg, np.ones((3, 3, 3)))
    sz = np.bincount(lab.ravel())[1:]
    top = np.argsort(-sz)[:3] + 1
    rep['missing_where'] = [
        {
            'cells': int(sz[t - 1]),
            'at': [round(float(x), 3) for x in org + (np.argwhere(lab == t).mean(0) + 0.5) * cell],
        }
        for t in top
    ]
if CHECK:
    rep['passes'] = bool(rep['outside_before'] == 0 and rep['missing_outer'] <= MISS)
    print(json.dumps(rep))
    sys.exit(0 if rep['passes'] else 3)
P = V.copy()
moved = out0.copy()
if moved.any():
    P[moved] = q0[moved]
    E = m.edges_unique
    nb = [[] for _ in range(len(P))]
    for i, j in E:
        nb[i].append(j)
        nb[j].append(i)
    ring = moved.copy()
    for _ in range(2):
        ring = ring | np.isin(np.arange(len(P)), E[np.isin(E, np.nonzero(ring)[0]).any(1)].ravel())
    idx = np.nonzero(ring)[0]
    for _ in range(int(opt('--smooth', 6))):
        Q = P.copy()
        for i in idx:
            if nb[i]:
                Q[i] = 0.5 * P[i] + 0.5 * P[nb[i]].mean(0)
        P = Q
        d1, q1, _ = outside(P)
        o1 = d1 > tol
        P[o1] = q1[o1]
d2, _, b2 = outside(P)
o2 = d2 > tol
P[o2] = b2[o2]
d2, _, _ = outside(P)
rep['outside_after'] = round(float((d2 > tol).mean()), 5)
rep['pulled'] = int(moved.sum())
rep['passes'] = bool(rep['outside_after'] == 0 and rep['missing_outer'] <= MISS)
Wv = np.stack([P[:, 0], P[:, 2], -P[:, 1]], 1) if opt('--frame', 'gltf') == 'gltf' else P
trimesh.Trimesh(Wv, F, process=False).export(out)
json.dump(rep, open(os.path.splitext(out)[0] + '-guide.json', 'w'), indent=1)
print(json.dumps(rep))
sys.exit(0 if rep['passes'] else 3)
