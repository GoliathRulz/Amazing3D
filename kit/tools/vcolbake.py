import os
import sys
import json
import io
import numpy as np
from PIL import Image
from scipy.spatial import cKDTree

sys.path.insert(0, __import__('os').path.dirname(__file__))
from glbio import GLB

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'rig'))
from formula import formula

a = sys.argv[1:]


def opt(k, d):
    return a[a.index(k) + 1] if k in a else d


if len(a) < 3 or a[0].startswith('-'):
    print(__doc__ if __doc__ else open(__file__).read()[:1200])
    sys.exit(2)
IN, SRC, OUT = a[0], a[1], a[2]
REG = opt('--region', None)
MAT = opt('--mat', 'baked_body')
K = int(opt('--k', 4))
PAD = int(opt('--pad', 2))
IREG = opt('--icp-region', REG)
GAP = float(opt('--max-gap', 0.006))
SHIFT = np.array([float(v) for v in opt('--shift', '0,0,0').split(',')])
if not REG:
    sys.exit('vcolbake: --region is required')


def tri_of(G, pr):
    P = G.acc(pr['attributes']['POSITION']).astype(float)
    I = G.acc(pr['indices']).reshape(-1, 3).astype(np.int64) if 'indices' in pr else np.arange(len(P)).reshape(-1, 3)
    return P, I


def kitframe(P):
    return np.stack([P[:, 0], -P[:, 2], P[:, 1]], 1)


S = GLB(SRC)
SP, SC = [], []
for n in S.J['nodes']:
    if 'mesh' in n and any(k in n for k in ('matrix', 'rotation', 'scale')) and n.get('scale', [1, 1, 1]) != [1, 1, 1]:
        sys.exit('vcolbake: the source node %s carries a transform; bake it in first' % n.get('name'))
for me in S.J['meshes']:
    for pr in me['primitives']:
        if 'COLOR_0' not in pr['attributes']:
            continue
        SP.append(S.acc(pr['attributes']['POSITION']).astype(float))
        c = S.acc(pr['attributes']['COLOR_0']).astype(float)[:, :3]
        if S.J['accessors'][pr['attributes']['COLOR_0']]['componentType'] != 5126 and not S.J['accessors'][
            pr['attributes']['COLOR_0']
        ].get('normalized'):
            c = c / 255.0
        SC.append(c)
if not SP:
    sys.exit('vcolbake: the source has no COLOR_0')
SP = kitframe(np.concatenate(SP))
SC = np.concatenate(SC)
srgb = lambda c: np.where(c <= 0.0031308, 12.92 * c, 1.055 * np.power(np.clip(c, 0, 1), 1 / 2.4) - 0.055)
SC8 = np.clip(srgb(np.clip(SC, 0, 1)) * 255.0, 0, 255)

G = GLB(IN)
mat = next((m for m in G.J['materials'] if m.get('name') == MAT), None) or next(
    (m for m in G.J['materials'] if str(m.get('name', '')).startswith(MAT + '_')), None
)
if mat is None:
    sys.exit('vcolbake: no material named %s' % MAT)
mi = G.J['materials'].index(mat)
ti = mat['pbrMetallicRoughness']['baseColorTexture']['index']
T_ = G.J['textures'][ti]
ii = T_['source'] if 'source' in T_ else next(e['source'] for e in T_.get('extensions', {}).values() if 'source' in e)
im = G.J['images'][ii]
bv = G.J['bufferViews'][im['bufferView']]
raw = bytes(G.BIN[bv.get('byteOffset', 0) : bv.get('byteOffset', 0) + bv['byteLength']])
img = Image.open(io.BytesIO(raw)).convert('RGB')
A = np.asarray(img).astype(float).copy()
Hh, Ww = A.shape[:2]


def _trs(n):
    if 'matrix' in n:
        return np.array(n['matrix'], float).reshape(4, 4).T
    M = np.eye(4)
    x, y, z, w = n.get('rotation', [0, 0, 0, 1])
    M[:3, :3] = np.array(
        [
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
        ]
    ) * np.array(n.get('scale', [1, 1, 1]))
    M[:3, 3] = n.get('translation', [0, 0, 0])
    return M


_par = {c: i for i, n in enumerate(G.J['nodes']) for c in n.get('children', [])}


def _world(i):
    M = _trs(G.J['nodes'][i])
    while i in _par:
        i = _par[i]
        M = _trs(G.J['nodes'][i]) @ M
    return M


INST = []
for ni, n in enumerate(G.J['nodes']):
    if 'mesh' not in n:
        continue
    M = np.eye(4) if 'skin' in n else _world(ni)
    for pr in G.J['meshes'][n['mesh']]['primitives']:
        INST.append((pr, M))


def placed(pr, M):
    P, I = tri_of(G, pr)
    return kitframe(P @ M[:3, :3].T + M[:3, 3]), I


prims = [(pr, M) for pr, M in INST if pr.get('material') == mi and 'TEXCOORD_0' in pr['attributes']]
_am = next((k for k, m in enumerate(G.J['materials']) if m.get('name') == opt('--align-mat', 'baked_body')), mi)
TP = np.concatenate(
    [placed(pr, M)[0] for pr, M in INST if pr.get('material') == _am]
)


def inreg(expr, X):
    return np.asarray(formula(expr, {'np': np, 'x': X[:, 0], 'y': X[:, 1], 'z': X[:, 2]}), bool)


tsel = TP[inreg(IREG, TP)]
if len(tsel) < 100:
    sys.exit('vcolbake: the icp region holds %d model points' % len(tsel))
s0 = np.ptp(TP[:, 2]) / np.ptp(SP[:, 2])
t0 = np.array([TP[:, 0].mean(), TP[:, 1].mean(), TP[:, 2].min()]) - s0 * np.array(
    [SP[:, 0].mean(), SP[:, 1].mean(), SP[:, 2].min()]
)
X = SP * s0 + t0
R = np.eye(3)
s = 1.0
t = np.zeros(3)
kt = cKDTree(tsel)
rng = np.random.default_rng(1)
for _it in range(40):
    Y = X @ R.T * s + t
    m = inreg(IREG, Y)
    idx = np.nonzero(m)[0]
    idx = idx if len(idx) < 40000 else rng.choice(idx, 40000, replace=False)
    d, j = kt.query(Y[idx])
    keep = d < max(0.02, np.percentile(d, 80))
    p, q = X[idx][keep], tsel[j[keep]]
    mp, mq = p.mean(0), q.mean(0)
    pc, qc = p - mp, q - mq
    U, sv, Vt = np.linalg.svd(qc.T @ pc)
    D = np.diag([1, 1, np.sign(np.linalg.det(U @ Vt))])
    R = U @ D @ Vt
    s = float((sv * np.diag(D)).sum() / (pc**2).sum())
    t = mq - s * (R @ mp)
SW = X @ R.T * s + t
md = float(np.median(kt.query(SW[inreg(IREG, SW)])[0]))
print('vcolbake: source lined up (scale %.4f after %.4f), median gap %.1f mm in the icp region' % (s, s0, 1000 * md))

kd = cKDTree(SW)
nt = n_all = n_miss = 0
done = np.zeros((Hh, Ww), bool)
NEW = A.copy()
for pr, M in prims:
    P, I = placed(pr, M)
    UV = G.acc(pr['attributes']['TEXCOORD_0']).astype(float)
    ok = inreg(REG, P)
    for tri in I[ok[I].all(1)]:
        uv = UV[tri] * [Ww, Hh]
        x0, y0 = np.floor(uv.min(0) - PAD).astype(int)
        x1, y1 = np.ceil(uv.max(0) + PAD).astype(int)
        x0, y0 = max(x0, 0), max(y0, 0)
        x1, y1 = min(x1, Ww - 1), min(y1, Hh - 1)
        if x1 < x0 or y1 < y0:
            continue
        gx, gy = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
        Mx = np.array([[uv[0, 0] - uv[2, 0], uv[1, 0] - uv[2, 0]], [uv[0, 1] - uv[2, 1], uv[1, 1] - uv[2, 1]]])
        if abs(np.linalg.det(Mx)) < 1e-12:
            continue
        b = np.linalg.solve(Mx, np.stack([gx.ravel() - uv[2, 0], gy.ravel() - uv[2, 1]]))
        bc = np.vstack([b, 1 - b.sum(0)]).T
        ed = PAD / max(1.0, np.abs(Mx).max())
        inside = (bc >= -ed).all(1)
        if not inside.any():
            continue
        bc = np.clip(bc[inside], 0, None)
        bc /= bc.sum(1, keepdims=True)
        px = gx.ravel()[inside].astype(int)
        py = gy.ravel()[inside].astype(int)
        firm = ~done[py, px] | (bc.min(1) > 0)
        px, py, bc = px[firm], py[firm], bc[firm]
        pts = bc @ P[tri] - SHIFT
        d, j = kd.query(pts, k=K)
        d = np.atleast_2d(d)
        j = np.atleast_2d(j)
        w = 1.0 / np.maximum(d, 1e-5)
        col = (SC8[j] * w[..., None]).sum(1) / w.sum(1, keepdims=True)
        good = d[:, 0] <= GAP
        n_all += len(px)
        n_miss += int((~good).sum())
        NEW[py[good], px[good]] = col[good]
        done[py[good], px[good]] = True
        nt += 1
miss = n_miss / max(1, n_all)
print(
    'vcolbake: %d triangles, %d texels painted from the source, %d (%.1f%%) further than %.0f mm kept their colour'
    % (nt, int(done.sum()), n_miss, 100 * miss, 1000 * GAP)
)
buf = io.BytesIO()
mime = im.get('mimeType', 'image/png')
fmt = 'JPEG' if 'jpeg' in mime else 'WEBP' if 'webp' in mime else 'PNG'
Image.fromarray(NEW.astype(np.uint8)).save(
    buf, fmt, **({'quality': 92} if fmt == 'JPEG' else {'lossless': True} if fmt == 'WEBP' else {})
)
nb = buf.getvalue()
while len(G.BIN) % 4:
    G.BIN.append(0)
off = len(G.BIN)
G.BIN += nb
G.J['bufferViews'].append({'buffer': 0, 'byteOffset': off, 'byteLength': len(nb)})
im['bufferView'] = len(G.J['bufferViews']) - 1
G.save(OUT)
rep = {
    'triangles': nt,
    'texels': int(done.sum()),
    'miss_share': round(miss, 4),
    'icp_scale': s,
    'median_gap_mm': round(1000 * md, 2),
}
if opt('--report', None):
    json.dump(rep, open(opt('--report', None), 'w'), indent=1)
if miss > 0.05:
    print(
        'vcolbake: %.1f%% of the region missed the source: it does not belong to this model' % (100 * miss),
        file=sys.stderr,
    )
    sys.exit(3)
