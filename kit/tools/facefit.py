"""tools/facefit.py - fits a human's face to its art (L1288): MakeHuman's face targets (head, nose, mouth, eyes, chin,
cheeks, brows, forehead) weighted so the base body's face lands on the art's face points, front and profile, by
bounded least squares. The weights go into the spec's "detail", so rig/human.py builds the fitted face with every
talking-face shape still working.

    python3 tools/facefit.py <spec.json> <render_dir> <render_marks.json> <art_marks.json> <out.json>
        [--side side.json] [--lam 0.02] [--pair 0.3] [--expr smile+...]

render_dir is a front render of the unfitted body (body_rest.npy and cam.json, as tools/facetune.py and rig/human.py
renders write them); render_marks.json and art_marks.json are tools/mpmarks.py's 478 face points on that render and
on the art's front face. side.json adds the profile: {"art": picture, "facing": 1 or -1 (the nose points right or
left), "x": [x0, x1], "y": [y0, y1] (the face's box on the picture, pixels), "weight": 2, "pts": {"4": [x, y], ...}
(hand-marked profile points by MediaPipe number: 4 nose tip, 33 eye corner, 2 under the nose, 0 upper lip, 13 lip
line, 17 lower lip, 152 chin), "pts_weight": 6, "pts_w": {"33": 3}, "rows_w": 4}.

Flow: each face point of the render is tied to the front-most body vertex under it; the unknowns are one weight per
target (0..1, a left and right pair as one), and the art's scale and place. The front terms hold every point, the
face's oval three times over. With a profile, a first pass sets the scale, then each row of the art's profile pulls
the front-most middle vertex at that height, and each marked profile point pulls its depth (and height, with rows_w)
behind the nose tip. Opposite targets (incr and decr) both used at once are penalised by --pair. An --expr the art
wears (a smile) is fitted beside the face and left out of it.
Writes out.json: {"detail": {target: weight}, "idx": [vertex per face point], "err", "base_err"} (errors as shares
of the eye spacing), and with --side "s1", "side_ty", "side_off" and "side" (the profile picture's own scale and
height, found from its marked points' heights since a profile shot or drawn apart from the front is seldom at the
front's scale, the profile's depth offset and the side.json itself, for tools/facebake.py). Exit 1 when a file is
missing or the render does not match the spec's body.

Works with: rig/mhbody.py (the body and targets), tools/mpmarks.py (the face points), tools/facetune.py (tunes the
profile further by rendering), rig/human.py (builds the spec).
"""

import argparse
import hashlib
import json
import os
import sys

import numpy as np
from PIL import Image
from scipy.optimize import lsq_linear

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'rig'))
import mhbody

EXPRESSION = 'expr:'


FACE_DIRS = ('head', 'nose', 'mouth', 'eyes', 'chin', 'cheek', 'eyebrows', 'forehead')
NECK_TARGETS = ('neck/neck-trans-forward', 'neck/neck-trans-backward')
LEFT_OUT = (
    'head-trans',
    'head-age',
    'head-angle',
    'head-fat',
    'head-scale-vert',
    'head-scale-depth',
    'r-eye',
    'r-cheek',
)
FIT_CAPS = {'nose/nose-volume-decr': 0.5}
OVAL = [
    10,
    338,
    297,
    332,
    284,
    251,
    389,
    356,
    454,
    323,
    361,
    288,
    397,
    365,
    379,
    378,
    400,
    377,
    152,
    148,
    176,
    149,
    150,
    136,
    172,
    58,
    132,
    93,
    234,
    127,
    162,
    21,
    54,
    103,
    67,
    109,
]
OVAL_WEIGHT = 3.0
OPPOSITE = [
    ('-decr', '-incr'),
    ('-in', '-out'),
    ('-down', '-up'),
    ('-backward', '-forward'),
    ('-concave', '-convex'),
    ('-compress', '-uncompress'),
]
TIE = 0.0025
FRONT_NEAR, FRONT_DEEP = 0.012, 0.012
ROW_OFF = 0.12
SIDE_PASSES = 2
SMALL = 0.02


def face_targets(data):
    """Every face target's name, a left and right pair written once with `{s}`."""
    names = []
    root = os.path.join(data, 'targets')
    for d in FACE_DIRS:
        for f in sorted(os.listdir(os.path.join(root, d))):
            n = d + '/' + f[:-7]
            if f.endswith('.target') and not any(k in n for k in LEFT_OUT):
                names.append(n.replace('/l-', '/{s}-'))
    return names + [n for n in NECK_TARGETS if os.path.exists(os.path.join(root, n + '.target'))]


def tie_points(rest, verts, cam, marks):
    """The body vertex under each render face point: the front-most one within TIE of it, or else the nearest, only
    ever on the front skin there (the face looks along -y)."""
    c, osc, res = cam['centre'], cam['ortho'], cam['res']
    kx = c[0] + (marks[:, 0] / res - 0.5) * osc
    kz = c[2] - (marks[:, 1] / res - 0.5) * osc
    head = np.nonzero(rest[:, 2] > c[2] - 0.15)[0]
    out = []
    for x, z in zip(kx, kz):
        d = np.hypot(rest[head, 0] - x, rest[head, 2] - z)
        by = d < max(FRONT_NEAR, np.sort(d)[2] * 1.001)
        front = by & (rest[head, 1] < rest[head[by], 1].min() + FRONT_DEEP)
        near = head[front & (d < TIE)]
        if len(near):
            out.append(verts[near[np.argmin(rest[near, 1])]])
        else:
            out.append(verts[head[front][np.argmin(d[front])]])
    return np.array(out)


EDGE_SHARE = 0.5


def own_art(side):
    """The profile's picture, opened only when it is still the one the person's side.json was made from (L1513): a
    saved face folder refitted later read the app's shared work picture, by then another person's, without a word."""
    if side.get('sha') and hashlib.sha256(open(side['art'], 'rb').read()).hexdigest() != side['sha']:
        sys.exit('facefit: %s is no longer the picture side.json was made from; write side.json again' % side['art'])
    return Image.open(side['art'])


def profile_rows(side):
    """The art's profile, row by row: the furthest figure pixel on the face's side, from alpha or a green screen."""
    im = own_art(side)
    a = np.asarray(im.convert('RGBA')).astype(int)
    if (a[..., 3] < 13).mean() > 0.01:
        figure = a[..., 3] > 128
    else:
        figure = ~((a[..., 1] > a[..., 0] + 25) & (a[..., 1] > a[..., 2] + 25))
    (x0, x1), rows = side['x'], {}
    for y in range(side['y'][0], side['y'][1]):
        xs = np.nonzero(figure[y, x0:x1])[0]
        if len(xs):
            rows[y] = x0 + (xs.max() if side['facing'] > 0 else xs.min())
    edge = x1 - 1 if side['facing'] > 0 else x0
    if rows and sum(v == edge for v in rows.values()) > EDGE_SHARE * len(rows):
        sys.exit(
            'facefit: the profile runs to the side box edge on most rows: give a cut-out (clear ground) or green side picture'
        )
    return rows


def pair_rows(names, n):
    """One penalty row for each pair of opposite targets."""
    out = []
    for i, a in enumerate(names):
        for x, y in OPPOSITE:
            if a.endswith(x) and a[: -len(x)] + y in names:
                row = np.zeros(n)
                row[i] = row[names.index(a[: -len(x)] + y)] = 0.5
                out.append(row)
    return out


def side_place(side, Vw, idx):
    """The profile picture's own scale and height (the body's y = -y * scale + ty), by least squares over its marked
    points' heights: a profile shot apart from the front, or drawn on its own, is seldom at the front's scale."""
    ks = [k for k in side.get('pts', {}) if int(k) < len(idx)]
    if len(ks) < 3:
        return None
    ya = np.array([side['pts'][k][1] for k in ks], float)
    ym = np.array([Vw[int(idx[int(k)]), 1] for k in ks])
    sc, ty = np.linalg.lstsq(np.c_[-ya, np.ones(len(ks))], ym, rcond=None)[0]
    return (float(sc), float(ty)) if sc > 0 else None


def side_terms(side, body, names, cols_full, Vb, idx, first, n, place=None):
    """The profile's rows and points as least-squares rows over the weights and the side picture's own offset; place
    is the profile's own (scale, ty) from side_place, else the front's."""
    Vw = Vb + sum(first[j] * cols_full[j] for j in range(n) if first[j] > 1e-4)
    s1, ty1 = place if place else (first[n], first[n + 2])
    skin = np.array(sorted({i for f, g in body.faces if g == 'body' for i in f}))
    eye_y = Vw[body.group('helper-l-eye'), 1].mean()
    mid = np.intersect1d(np.nonzero((Vw[:, 1] > eye_y - 2.2) & (np.abs(Vw[:, 0]) < 0.03))[0], skin)
    rows = []
    for y, xa in profile_rows(side).items():
        band = mid[np.abs(Vw[mid, 1] - (-y * s1 + ty1)) < 0.02]
        if len(band):
            rows.append((band[np.argmax(Vw[band, 2])], xa))
    f = side['facing']
    off = np.median([Vw[i, 2] - f * xa * s1 for i, xa in rows])
    rows = [(i, xa) for i, xa in rows if abs(Vw[i, 2] - f * xa * s1 - off) < ROW_OFF]
    ws = side.get('weight', 2.0)
    A, b = [], []
    for i, xa in rows:
        r = np.zeros(n + 4)
        r[:n] = [C[i, 2] * ws for C in cols_full]
        r[n + 3] = -ws
        A.append(r)
        b.append((f * xa * s1 - Vb[i, 2]) * ws)
    pts, wp = side.get('pts', {}), side.get('pts_weight', 6.0)
    if '4' in pts:
        xt, yt = pts['4']
        i4 = int(idx[4])
        for key, (xa, ya) in pts.items():
            if key == '4':
                continue
            i, wk = int(idx[int(key)]), wp * side.get('pts_w', {}).get(key, 1.0)
            r = np.zeros(n + 4)
            r[:n] = [(C[i, 2] - C[i4, 2]) * wk for C in cols_full]
            A.append(r)
            b.append((f * (xa - xt) * s1 - (Vb[i, 2] - Vb[i4, 2])) * wk)
            if side.get('rows_w'):
                wr = side['rows_w']
                r = np.zeros(n + 4)
                r[:n] = [(C[i, 1] - C[i4, 1]) * wr for C in cols_full]
                A.append(r)
                b.append((-(ya - yt) * s1 - (Vb[i, 1] - Vb[i4, 1])) * wr)
    return np.array(A), np.array(b), len(rows)


def add_expressions(a, body, cols_full, names):
    if a.expr:
        packs = body.face_packs(
            os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'third_party', 'makehuman', 'face')
        )
        for e in a.expr.split(','):
            names.append(EXPRESSION + e)
            cols_full.append(sum(packs[k] for k in e.split('+')))


def hold_caps(A, b, reg, names, lo, hi, r):
    """Fits again wherever the fit took both sides of a capped pair, with the pair held at its net move."""
    for nm in FIT_CAPS:
        j, k = (names.index(x) if x in names else None for x in (nm, nm.replace('-decr', '-incr')))
        if j is not None and k is not None and min(r.x[j], r.x[k]) > SMALL:
            net = r.x[j] - r.x[k]
            lo[j], lo[k] = min(max(net, 0.0), FIT_CAPS[nm]), max(-net, 0.0)
            hi[j], hi[k] = lo[j] + 1e-9, lo[k] + 1e-9
            r = lsq_linear(np.r_[A, reg], np.r_[b, np.zeros(len(reg))], bounds=(lo, hi), method='bvls')
    return r


def fit(a):
    """Runs the fit and returns the result written to out.json."""
    spec, body, Vb = mhbody.load_spec(a.spec, a.data)
    skin = np.array(sorted({i for f, g in body.faces if g == 'body' for i in f}))
    rest = np.load(os.path.join(a.render, 'body_rest.npy'))
    if len(rest) != len(skin):
        sys.exit(
            "facefit: the render has %d skin points, the spec's body %d: render the same spec" % (len(rest), len(skin))
        )
    with open(os.path.join(a.render, 'cam.json'), encoding='utf-8') as f:
        cam = json.load(f)
    with open(a.render_marks, encoding='utf-8') as f:
        mod = np.array(json.load(f)['pts'])[:, :2]
    with open(a.art_marks, encoding='utf-8') as f:
        art = np.array(json.load(f)['pts'])[:, :2]
    idx = tie_points(rest, skin, cam, mod)
    names = face_targets(spec['data'])
    cols_full = [body.dense(nm) for nm in names]
    add_expressions(a, body, cols_full, names)
    n, P = len(names), len(idx)
    wt = np.ones(P)
    wt[OVAL] = OVAL_WEIGHT
    A = np.zeros((2 * P, n + 3))
    for j, C in enumerate(cols_full):
        A[:P, j], A[P:, j] = C[idx, 0], C[idx, 1]
    A[:P, n], A[:P, n + 1], A[P:, n], A[P:, n + 2] = -art[:, 0], -1, art[:, 1], -1
    b = np.r_[-Vb[idx, 0], -Vb[idx, 1]]
    W = np.r_[wt, wt]
    A, b = A * W[:, None], b * W
    reg = np.c_[np.eye(n) * a.lam, np.zeros((n, 3))]
    pairs = pair_rows(names, n)
    if pairs and a.pair:
        reg = np.r_[reg, np.c_[np.array(pairs) * a.pair, np.zeros((len(pairs), 3))]]
    lo, hi = np.r_[np.zeros(n), [-np.inf] * 3], np.r_[[FIT_CAPS.get(nm, 1.0) for nm in names], [np.inf] * 3]
    base = lsq_linear(A[:, n:], b, method='bvls')
    base_err = np.sqrt(np.mean((A[:, n:] @ base.x - b) ** 2))
    side = None
    if a.side:
        with open(a.side, encoding='utf-8') as f:
            side = json.load(f)
        first = lsq_linear(np.r_[A, reg], np.r_[b, np.zeros(len(reg))], bounds=(lo, hi), method='bvls').x
        A0, b0, W0, reg0 = np.c_[A, np.zeros(len(A))], b, W, np.c_[reg, np.zeros(len(reg))]
        lo, hi = np.r_[lo, -np.inf], np.r_[hi, np.inf]
        place = None
        for _ in range(SIDE_PASSES):
            Vw = Vb + sum(first[j] * cols_full[j] for j in range(n) if first[j] > 1e-4)
            place = side_place(side, Vw, idx) or place
            As, bs, nrows = side_terms(side, body, names, cols_full, Vb, idx, first, n, place)
            A, b = np.r_[A0, As], np.r_[b0, bs]
            nw = np.r_[np.full(nrows, side.get('weight', 2.0)), np.full(len(As) - nrows, side.get('pts_weight', 6.0))]
            W, reg = np.r_[W0, nw], reg0
            first = lsq_linear(np.r_[A, reg], np.r_[b, np.zeros(len(reg))], bounds=(lo, hi), method='bvls').x
    r = lsq_linear(np.r_[A, reg], np.r_[b, np.zeros(len(reg))], bounds=(lo, hi), method='bvls')
    r = hold_caps(A, b, reg, names, lo, hi, r)
    err = np.sqrt(np.mean(((A @ r.x - b) / W) ** 2))
    ipd = np.linalg.norm(Vb[body.group('helper-l-eye')].mean(0) - Vb[body.group('helper-r-eye')].mean(0))
    detail = {k: round(float(v), 3) for k, v in zip(names, r.x[:n]) if v > SMALL and not k.startswith(EXPRESSION)}
    return {
        'detail': detail,
        'idx': idx.tolist(),
        'err': float(err / ipd),
        'base_err': float(base_err / ipd),
        'expr': {k[5:]: round(float(v), 3) for k, v in zip(names, r.x[:n]) if k.startswith(EXPRESSION)},
        's1': (place[0] if place else float(r.x[n])) if side else None,
        'side_ty': place[1] if side and place else None,
        'side_off': float(r.x[n + 3]) if side else None,
        'side': side,
    }


def main():
    """Reads the arguments, fits and writes out.json."""
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    for name in ('spec', 'render', 'render_marks', 'art_marks', 'out'):
        ap.add_argument(name)
    ap.add_argument('--side', help='the profile: art, facing, box and marked points (see the header)')
    ap.add_argument('--data', help='the CC0 MakeHuman data folder, when not the one the spec names')
    ap.add_argument('--lam', type=float, default=0.02, help='how much each weight is held towards 0')
    ap.add_argument('--pair', type=float, default=0.3, help='the penalty on opposite targets used at once')
    ap.add_argument('--expr', default='', help='talking-face shapes the art wears, a+b for one made of two')
    a = ap.parse_args()
    res = fit(a)
    with open(a.out, 'w', encoding='utf-8') as f:
        json.dump(res, f, indent=1)
    print(
        'facefit: %d targets; face points off by %.3f of the eye spacing (the base face: %.3f)'
        % (len(res['detail']), res['err'], res['base_err'])
    )


if __name__ == '__main__':
    main()
