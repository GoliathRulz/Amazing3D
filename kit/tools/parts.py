import sys
import json
import argparse
import os
import numpy as np
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'rig'))
from formula import formula

ap = argparse.ArgumentParser()
ap.add_argument('src')
ap.add_argument('spec')
ap.add_argument('--joints', default='')
ap.add_argument('--iters', type=int, default=6)
A = ap.parse_args()
P = json.load(open(os.path.join(A.src, 'proj.json')))
H = P['H']
S = json.load(open(A.spec))['parts']
out = os.path.join(A.src, 'parts')
os.makedirs(out, exist_ok=True)
V = []
F = []
for l in open(os.path.join(A.src, 'carve.obj')):
    if l.startswith('v '):
        V.append([float(t) for t in l.split()[1:4]])
    elif l.startswith('f '):
        F.append([int(t.split('/')[0]) - 1 for t in l.split()[1:4]])
Vo = np.array(V)
F = np.array(F)
X = np.c_[Vo[:, 0], -Vo[:, 2], Vo[:, 1]]
E = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
for rx in json.load(open(A.spec)).get('relax', []):
    m = np.broadcast_to(
        formula(rx['when'], {'x': X[:, 0], 'y': X[:, 1], 'z': X[:, 2], 'abs': np.abs, 'np': np}),
        len(X),
    ).copy()
    w = m.astype(float)
    for _ in range(4):
        acc = w.copy()
        c_ = np.ones(len(X))
        np.add.at(acc, E[:, 0], w[E[:, 1]])
        np.add.at(acc, E[:, 1], w[E[:, 0]])
        np.add.at(c_, E[:, 0], 1)
        np.add.at(c_, E[:, 1], 1)
        w = np.maximum(w, acc / c_)
    for it in range(int(rx.get('iters', 60)) * 2):
        acc = np.zeros_like(X)
        c_ = np.zeros(len(X))
        np.add.at(acc, E[:, 0], X[E[:, 1]])
        np.add.at(acc, E[:, 1], X[E[:, 0]])
        np.add.at(c_, E[:, 0], 1)
        np.add.at(c_, E[:, 1], 1)
        L_ = acc / np.maximum(c_, 1)[:, None] - X
        X = X + (0.5 if it % 2 == 0 else -0.53) * w[:, None] * L_
    print('relaxed %d points (%s)' % (int(m.sum()), rx['when']))
fn = np.cross(X[F[:, 1]] - X[F[:, 0]], X[F[:, 2]] - X[F[:, 0]])
N = np.zeros_like(X)
for i in range(3):
    np.add.at(N, F[:, i], fn)
N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-12)


def img(n):
    return np.asarray(Image.open(os.path.join(A.src, n + '.png')).convert('RGB')).astype(float)


kf, cf, wf, hf = P['front']
ks, cs, ws, hs, sg = P['side']
kb, cb, wb, hb = P['back']
st = 270 if sg < 0 else 90
views = [
    ('front', kf, cf, 0, False),
    ('back', kb, cb, 180, False),
    ('side', ks, cs, st, False),
    ('side', ks, cs, (st + 180) % 360, True),
]
best = np.full(len(X), -1.0)
col = np.zeros((len(X), 3))
cell = 0.012
for nm, k, c, t, mir in views:
    a = np.radians(t)
    look = np.array([np.sin(a), -np.cos(a), 0])
    right = np.array([np.cos(a), np.sin(a), 0])
    Sp = np.concatenate([X, (X[E[:, 0]] + X[E[:, 1]]) / 2])
    ds = Sp @ look
    su = np.floor(Sp @ right / cell).astype(int)
    sv = np.floor(Sp[:, 2] / cell).astype(int)
    su -= su.min()
    sv -= sv.min()
    Z = np.full((su.max() + 1, sv.max() + 1), -1e9)
    np.maximum.at(Z, (su, sv), ds)
    seen = ds[: len(X)] >= Z[su[: len(X)], sv[: len(X)]] - 0.025
    face = N @ look
    score = np.where(seen, face, -1)
    im = img(nm)
    u = np.clip(np.round((X @ right) * k * (-1 if mir else 1) + c).astype(int), 0, im.shape[1] - 1)
    v = np.clip(np.round((H - X[:, 2]) * k).astype(int), 0, im.shape[0] - 1)
    take = score > best
    best[take] = score[take]
    col[take] = im[v[take], u[take]]
src = np.where(best > 0.2, np.arange(len(X)), -1)
while (src < 0).any():
    a_ = np.concatenate([E[:, 0], E[:, 1]])
    b_ = np.concatenate([E[:, 1], E[:, 0]])
    m_ = (src[a_] >= 0) & (src[b_] < 0)
    if not m_.any():
        break
    src[b_[m_]] = src[a_[m_]]
src[src < 0] = np.nonzero(src < 0)[0]
col = col[src]
bone = np.array([''] * len(X), dtype=object)
if A.joints:
    J = json.load(open(A.joints))
    J.pop('parent', None)
    J.pop('head_zone', None)
    names = list(J)
    a_ = np.array([J[n][0] for n in names])
    b_ = np.array([J[n][1] for n in names])
    d_ = b_ - a_
    t_ = np.clip(np.einsum('vbk,bk->vb', X[:, None] - a_[None], d_) / np.maximum((d_ * d_).sum(1), 1e-9), 0, 1)
    bone = np.array(names, dtype=object)[
        np.linalg.norm(X[:, None] - (a_[None] + t_[..., None] * d_[None]), axis=2).argmin(1)
    ]
env = {
    'r': col[:, 0],
    'g': col[:, 1],
    'b': col[:, 2],
    'x': X[:, 0],
    'y': X[:, 1],
    'z': X[:, 2],
    'bone': bone,
    'isin': lambda a, l: np.isin(a.astype(str), l),
    'abs': np.abs,
    'np': np,
}
lab = np.full(len(X), len(S) - 1)
for i in reversed(range(len(S))):
    w = S[i].get('when', '1')
    m = np.broadcast_to(formula(w, env), len(X))
    lab[m] = i
for _ in range(A.iters):
    cnt = np.zeros((len(X), len(S)))
    np.add.at(cnt, (E[:, 0], lab[E[:, 1]]), 1)
    np.add.at(cnt, (E[:, 1], lab[E[:, 0]]), 1)
    cnt[np.arange(len(X)), lab] += 1.5
    lab = cnt.argmax(1)


def wobj(p, P_, F_):
    with open(p, 'w') as f:
        for q in P_:
            f.write('v %.5f %.5f %.5f\n' % (q[0], q[2], -q[1]))
        for t in F_:
            f.write('f %d %d %d\n' % tuple(t + 1))


th = np.array([0.0 if s_.get('body') else float(s_.get('thick', 0)) for s_ in S])
body = X - N * th[lab][:, None]
pull = th[lab].copy()
for _ in range(3):
    acc = pull.copy()
    c_ = np.ones(len(X))
    np.add.at(acc, E[:, 0], pull[E[:, 1]])
    np.add.at(acc, E[:, 1], pull[E[:, 0]])
    np.add.at(c_, E[:, 0], 1)
    np.add.at(c_, E[:, 1], 1)
    pull = np.maximum(pull, acc / c_)
body = X - N * pull[:, None]
wobj(os.path.join(out, 'body.obj'), body, F)
rep = []
for i, s_ in enumerate(S):
    n_ = int((lab == i).sum())
    rep.append('%-10s %6d points (%.1f%%)' % (s_['name'], n_, 100 * n_ / len(X)))
    tk = float(s_.get('thick', 0))
    if tk <= 0:
        continue
    fm = (lab[F] == i).sum(1) >= 2
    if not fm.any():
        continue
    Fi = F[fm]
    used = np.unique(Fi)
    remap = -np.ones(len(X), int)
    remap[used] = np.arange(len(used))
    outer = X[used] + N[used] * 0.001
    inner = X[used] - N[used] * tk
    nU = len(used)
    Fo = remap[Fi]
    ed = np.sort(np.concatenate([Fo[:, [0, 1]], Fo[:, [1, 2]], Fo[:, [2, 0]]]), axis=1)
    u_, ct = np.unique(ed, axis=0, return_counts=True)
    rim = u_[ct == 1]
    oriented = {}
    for t in Fo:
        for a_, b_ in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
            oriented[(a_, b_)] = 1
    side = []
    for a_, b_ in rim:
        if (a_, b_) not in oriented:
            a_, b_ = b_, a_
        side += [[b_, a_, a_ + nU], [b_, a_ + nU, b_ + nU]]
    Fall = np.concatenate([Fo, Fo[:, ::-1] + nU] + ([np.array(side)] if side else []))
    wobj(os.path.join(out, s_['name'] + '.obj'), np.concatenate([outer, inner]), Fall)
pal = np.array(
    [
        [230, 60, 60],
        [60, 200, 90],
        [70, 110, 240],
        [240, 200, 50],
        [200, 80, 220],
        [60, 210, 220],
        [250, 140, 40],
        [150, 150, 150],
        [255, 255, 255],
        [120, 60, 30],
    ]
)
tiles = []
for t in (0, 90, 180):
    a = np.radians(t)
    look = np.array([np.sin(a), -np.cos(a), 0])
    right = np.array([np.cos(a), np.sin(a), 0])
    s = 300
    u = np.round((X @ right + 0.9) * s).astype(int)
    v = np.round((H + 0.05 - X[:, 2]) * s).astype(int)
    d = X @ look
    o = np.argsort(d)
    im = np.full((int((H + 0.1) * s), int(1.8 * s), 3), 40, np.uint8)
    ok = (u >= 0) & (u < im.shape[1]) & (v >= 0) & (v < im.shape[0])
    o = o[ok[o]]
    im[v[o], u[o]] = pal[lab[o] % len(pal)]
    tiles.append(im)
Image.fromarray(np.concatenate(tiles, 1)).save(os.path.join(out, 'labels.png'))
rep.append('colours: ' + ', '.join('%s %s' % (s_['name'], tuple(pal[i % len(pal)])) for i, s_ in enumerate(S)))
open(os.path.join(out, 'parts.txt'), 'w').write('\n'.join(rep) + '\n')
print('\n'.join(rep))
