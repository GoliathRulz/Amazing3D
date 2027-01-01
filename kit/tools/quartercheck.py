"""tools/quartercheck.py - a built face against a three-quarter picture of its art (L1429): the face's points part by
part and its far outline band by band, at the render's turn that fits the art best. A face built and tuned from the
front and one profile can pass both and still miss at three-quarters: one tuned head kept its eyes, nose and mouth
within 1% of the face's height of a 24 degree art while its far cheek cut in 4.6% at the temple, 2.7% beside the eye
and 2.7% between the mouth and the chin, and stood out 2.7% beside the nose base.

    python3 tools/quartercheck.py <art.png> <art_marks.json> <art_seg.npz> <renders.json> <out_dir> [--bar 0.95]
    python3 tools/quartercheck.py --self-test

art_marks.json is tools/mpmarks.py's 478 points on the art, art_seg.npz tools/hairseg.py's classes. renders.json is
[{"yaw": degrees, "marks": the render's points, "seg": its classes (needed within TURN_NEAR of the points' best
turn), "pic": the render}, ...]: the built head turned to several angles (rig/tunerender.py, each set's view:yaw).
Flow: each render's steady points (STEADY) are laid on the art's by the least-squares scale, turn in the picture's
plane and shift; the render whose steady points then miss least is near the art's turn, and of the renders within
TURN_NEAR degrees of it that have classes, the one whose far outline misses least is taken. On it:
- points: each part's mean point miss (tools/frontcheck.py's PARTS but its outline) over the face's height (forehead
  point 10 to chin point 152), scored as frontcheck scores a part: PART_DEV scores 0.90, none 1.
- sizes (L1477): the lips' heights, the far and near brows' heights over their eyes and the far and near eyes'
  openings (L1543), read up the face, each against the art's own: SIZE_DEV of it scores 0.90.
- far outline: the side the nose points to. The face skin (hairseg class 3, its holes filled: eyes and brows are
  inside the face) is read row by row from point 10 down to the chin, its outermost pixel on the far side in each row,
  the render's laid on the art's by the same fit. A row where the art's hair lies against the edge is left out (hair
  is no shape). Each row goes to the band of its nearest midline point (BANDS); each band's mean miss over the face's
  height is scored like a part, so a notch between the mouth and the chin is never hidden by a good forehead. A band
  with fewer than MIN_ROWS rows left is not seen and not scored. "outline notch" holds the worst stretch NOTCH of the
  face's height tall the same way, so a notch narrower than its band is seen too.
Writes out_dir/quarter.json: {"yaw", "facing", "turns": {yaw: steady miss}, part and band scores, "scores" (the
names held to the bar), "bands" (each band's signed mean miss, % of the face's height, more than 0 when the model
stands out past the art), "worst" (the largest row miss, %), "bar"} and out_dir/quarter.png (the art with its outline
blue and the model's red). Exit 0 when every score meets the bar, 1 when one misses, 2 for missing or unreadable
input.

Works with: tools/mpmarks.py, tools/hairseg.py (the points and classes on both sides), rig/tunerender.py (the turned
renders), tools/facemake.py (the gate runs this for each picture in person.json "quarters").
"""

import json
import os
import sys

import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import binary_fill_holes, label

TURN_NEAR = 1.5
PART_DEV = 0.02
NOTCH = 0.03
MIN_ROWS = 4
HAIR_NEAR = 3
FACE, HAIR = 3, 1
TOP, CHIN = 10, 152
STEADY = [33, 133, 362, 263, 168, 1, 2, 61, 291, 0, 17]
PARTS = {
    'nose': [1, 2, 4, 5, 6, 48, 64, 94, 98, 168, 195, 197, 278, 294, 327, 331, 102],
    'mouth': [0, 13, 14, 17, 37, 39, 40, 61, 78, 81, 84, 87, 91, 146, 181, 185, 267, 269, 270, 291, 308, 311, 314, 317],
    'eyes': [7, 33, 133, 144, 145, 153, 154, 155, 157, 158, 159, 160, 161, 163, 173, 246, 249, 263, 362, 373, 374, 380],
    'brows': [46, 52, 53, 55, 63, 65, 66, 70, 105, 107, 276, 282, 283, 285, 293, 295, 296, 300, 334, 336],
}
LIP_SPANS = {'upper lip height': (0, 13), 'lower lip height': (14, 17)}
BROW_PTS = {
    'right': ([46, 53, 52, 65, 55, 70, 63, 105, 66, 107], 159),
    'left': ([276, 283, 282, 295, 285, 300, 293, 334, 296, 336], 386),
}
OPENING_PTS = {'right': (159, 145), 'left': (386, 374)}
SIZE_DEV = 0.10
BANDS = {
    'forehead': 151,
    'brow': 9,
    'eye': 168,
    'under eye': 6,
    'cheek': 5,
    'nose base': 2,
    'mouth': 13,
    'lip foot': 17,
    'chin': 175,
}


def facing(P):
    """'left' when the face is turned so its nose points to the picture's left (the far cheek is then on the left)."""
    return 'left' if P[1, 0] < (P[33, 0] + P[263, 0]) / 2 else 'right'


def lay(src, dst):
    """The scale, turn and shift (s, R, t) that best lay the points src on dst (least squares, Umeyama)."""
    ms, md = src.mean(0), dst.mean(0)
    a, b = src - ms, dst - md
    U, S, Vt = np.linalg.svd(b.T @ a / len(src))
    D = np.diag([1.0, np.sign(np.linalg.det(U @ Vt))])
    R = U @ D @ Vt
    s = float(np.trace(np.diag(S) @ D) / max((a**2).sum() / len(src), 1e-12))
    return s, R, md - s * R @ ms


def apply(fit, X):
    """Points X moved by a fit from lay()."""
    s, R, t = fit
    return (s * (R @ np.asarray(X, float).T)).T + t


def height(P):
    """The face's height: forehead top to chin foot."""
    return float(np.linalg.norm(P[TOP, :2] - P[CHIN, :2]))


def steady_miss(A, Rp):
    """The render's steady points laid on the art's, and their mean miss over the face's height, with the fit."""
    fit = lay(Rp[STEADY, :2], A[STEADY, :2])
    d = np.linalg.norm(apply(fit, Rp[STEADY, :2]) - A[STEADY, :2], axis=1).mean()
    return float(d / height(A)), fit


def sizes(P, far):
    """The lips' heights, each brow's height over its eye and each eye's opening (L1543), up the face (forehead top less chin foot), over the face's
    height; far is the eye ('right' or 'left') on the far side, the other brow is the near one."""
    up = P[TOP, :2] - P[CHIN, :2]
    h = float(np.linalg.norm(up))
    u = up / h
    out = {k: float((P[a, :2] - P[b, :2]) @ u) / h for k, (a, b) in LIP_SPANS.items()}
    for eye, (ids, lid) in BROW_PTS.items():
        out[('far' if eye == far else 'near') + ' brow height'] = float((P[ids, :2].mean(0) - P[lid, :2]) @ u) / h
    for eye, (top, foot) in OPENING_PTS.items():
        out[('far' if eye == far else 'near') + ' eye opening'] = float((P[top, :2] - P[foot, :2]) @ u) / h
    return out


def size_scores(A, Rp):
    """Each size's score against the art's, 1 less a tenth of its relative miss over SIZE_DEV."""
    far = 'right' if facing(A) == 'left' else 'left'
    a, r = sizes(A, far), sizes(Rp, far)
    return {k: round(max(0.0, 1 - 0.1 * abs(r[k] - a[k]) / max(abs(a[k]), 1e-6) / SIZE_DEV), 3) for k in a}


def face_mask(cat):
    """The face's skin with its holes filled (eyes, brows and lips sit inside it), its largest piece only."""
    m = binary_fill_holes(cat == FACE)
    lab, n = label(m)
    if not n:
        return m
    sizes = np.bincount(lab.ravel())[1:]
    return lab == (1 + int(np.argmax(sizes)))


def edge(mask, side):
    """The outermost face pixel of each row on the side ('left' or 'right'): {row: x}."""
    out = {}
    for y in np.nonzero(mask.any(1))[0]:
        xs = np.nonzero(mask[y])[0]
        out[int(y)] = float(xs[0] if side == 'left' else xs[-1])
    return out


def hair_against(cat, y, x, side):
    """Whether the art's hair lies within HAIR_NEAR pixels beyond the face's edge at (x, y)."""
    x = int(round(x))
    lo, hi = (x - HAIR_NEAR, x) if side == 'left' else (x + 1, x + 1 + HAIR_NEAR)
    row = cat[y, max(lo, 0) : max(hi, 0)]
    return bool((row == HAIR).any())


def outline(A, acat, Rp, rcat, fit, side):
    """The far outline's rows: [(art row, signed miss over the face's height)], more than 0 where the model stands out."""
    h = height(A)
    ae = edge(face_mask(acat), side)
    re = edge(face_mask(rcat), side)
    if not ae or not re:
        return []
    ry = np.array(sorted(re))
    pts = apply(fit, np.c_[[re[y] for y in ry], ry])
    order = np.argsort(pts[:, 1])
    u, v = pts[order, 0], pts[order, 1]
    out_sign = -1.0 if side == 'left' else 1.0
    rows = []
    for y in range(int(np.ceil(A[TOP, 1])), int(A[CHIN, 1]) + 1):
        if y not in ae or y < v[0] or y > v[-1] or hair_against(acat, y, ae[y], side):
            continue
        rows.append((y, out_sign * (float(np.interp(y, v, u)) - ae[y]) / h))
    return rows


def score(miss):
    """A mean miss (share of the face's height) as a score: 1 for none, 0.90 at PART_DEV."""
    return round(max(0.0, 1 - 0.1 * miss / PART_DEV), 3)


def measure(A, acat, Rp, rcat, fit):
    """Every part's and band's score, the bands' signed misses (%), the worst row (%), and the outline's rows."""
    h, side = height(A), facing(A)
    res = {}
    for name, ids in PARTS.items():
        res[name] = score(np.linalg.norm(apply(fit, Rp[ids, :2]) - A[ids, :2], axis=1).mean() / h)
    res.update(size_scores(A, Rp))
    rows = outline(A, acat, Rp, rcat, fit, side)
    mids = {b: A[i, 1] for b, i in BANDS.items()}
    bands, signed = {}, {}
    for b in BANDS:
        mine = [d for y, d in rows if min(mids, key=lambda k: abs(mids[k] - y)) == b]
        if len(mine) >= MIN_ROWS:
            res['outline ' + b] = score(float(np.mean(np.abs(mine))))
            signed[b] = round(100 * float(np.mean(mine)), 2)
        bands[b] = len(mine)
    worst = round(100 * max((abs(d) for _, d in rows), default=0.0), 2)
    notch = notch_miss(rows, NOTCH * h)
    if notch is not None:
        res['outline notch'] = score(notch)
    return res, signed, worst, rows


def notch_miss(rows, span):
    """The largest mean miss over any stretch of rows span pixels tall (signed misses averaged, so noise cancels and
    a dent or a bulge does not), or None when no stretch holds MIN_ROWS rows."""
    ys = np.array([y for y, _ in rows], float)
    ds = np.array([d for _, d in rows], float)
    best = None
    for y0 in ys:
        m = (ys >= y0) & (ys < y0 + span)
        if m.sum() >= MIN_ROWS:
            v = abs(float(ds[m].mean()))
            best = v if best is None else max(best, v)
    return best


def draw(art, A, acat, Rp, rcat, fit, rows, path):
    """The art with its far outline blue and the model's red, for a person to see what the scores say."""
    side = facing(A)
    im = Image.open(art).convert('RGB')
    dr = ImageDraw.Draw(im)
    ae = edge(face_mask(acat), side)
    h = height(A)
    sign = -1.0 if side == 'left' else 1.0
    for y, d in rows:
        dr.point((ae[y], y), fill=(0, 160, 255))
        dr.point((ae[y] + sign * d * h, y), fill=(255, 0, 0))
    im.save(path)


def candidates(A, renders):
    """Each render a face was found in, as (steady miss against the art, its row, its points, its fit)."""
    out = []
    for r in renders:
        if not os.path.exists(r['marks']):
            continue
        Rp = np.array(json.load(open(r['marks']))['pts'], float)
        if len(Rp) < 468:
            continue
        miss, fit = steady_miss(A, Rp)
        out.append((miss, r, Rp, fit))
    return out


def check(art, artj, aseg, renders, out, bar):
    """Picks the turn, measures it and writes quarter.json and quarter.png. Returns the exit code."""
    A = np.array(json.load(open(artj))['pts'], float)
    acat = np.squeeze(np.load(aseg)['cat'])
    cands = candidates(A, renders)
    if not cands:
        print('quartercheck: no render has face points')
        return 2
    turns = {str(r['yaw']): round(100 * miss, 3) for miss, r, _, _ in cands}
    yaw = min(cands, key=lambda c: c[0])[1]['yaw']
    near = [c[1:] for c in cands if abs(c[1]['yaw'] - yaw) <= TURN_NEAR and c[1].get('seg')]
    near = [c for c in near if os.path.exists(c[0]['seg'])]
    if not near:
        print('quartercheck: no render within %.1f degrees of turn %s has a classes file' % (TURN_NEAR, yaw))
        return 2
    pick = []
    for r, Rp, fit in near:
        rcat = np.squeeze(np.load(r['seg'])['cat'])
        res, signed, worst, rows = measure(A, acat, Rp, rcat, fit)
        pick.append((float(np.mean([abs(d) for _, d in rows])) if rows else 1.0, r['yaw'], r, res, signed, worst, rows))
    _, _, r, res, signed, worst, rows = min(pick, key=lambda x: x[:2])
    Rp, fit = next((Rp, fit) for q, Rp, fit in near if q is r)
    rcat = np.squeeze(np.load(r['seg'])['cat'])
    os.makedirs(out, exist_ok=True)
    rep = {'yaw': r['yaw'], 'facing': facing(A), 'turns': turns, **res, 'scores': sorted(res), 'bands': signed}
    rep.update(worst=worst, bar=bar)
    with open(os.path.join(out, 'quarter.json'), 'w', encoding='utf-8') as fo:
        json.dump(rep, fo, indent=1)
    draw(art, A, acat, Rp, rcat, fit, rows, os.path.join(out, 'quarter.png'))
    say(bar, r, res, signed, worst)
    return 1 if min(res.values()) < bar else 0


def say(bar, r, res, signed, worst):
    """Prints each score against the bar, then the turn it was read at and the outline's bands."""
    for k in sorted(res):
        print('%s %s %.3f (bar %.2f)' % ('FAIL' if res[k] < bar else 'PASS', k, res[k], bar))
    print('quartercheck: turn %s, bands %s, worst row %.2f%%' % (r['yaw'], signed, worst))


def expect(ok, what):
    """Fails the self-test with what when ok is false."""
    if not ok:
        raise AssertionError(what)


def self_test():
    """A drawn face: the same face scores 1 everywhere; one pushed out 2% of its height in one band scores 0.90 there
    and stays 1 elsewhere; hair against a band's edge leaves it unscored; the turn with the least steady miss wins."""
    rng = np.random.default_rng(1)
    A = np.c_[rng.uniform(150, 250, (478, 2)), np.zeros(478)]
    A[TOP, :2], A[CHIN, :2] = (200, 100), (200, 300)
    A[1, :2], A[33, :2], A[263, :2] = (170, 200), (180, 150), (240, 150)
    for k, i in enumerate(BANDS.values()):
        A[i, :2] = (200, 110 + 22 * k)
    cat = np.zeros((400, 400), np.uint8)
    cat[100:301, 120:280] = FACE
    cat[140:146, 170:190] = 5
    fit = lay(A[STEADY, :2], A[STEADY, :2])
    res, signed, worst, _ = measure(A, cat, A, cat, fit)
    expect(np.allclose(list(res.values()), 1.0) and np.isclose(worst, 0.0), (res, worst))
    pushed = cat.copy()
    y0, y1 = 110 + 22 * 6 - 10, 110 + 22 * 6 + 11
    pushed[y0:y1, 116:120] = FACE
    res, signed, _, _ = measure(A, cat, A, pushed, fit)
    expect(abs(res['outline mouth'] - 0.9) < 0.006 and signed['mouth'] > 1.9, (res, signed))
    expect(abs(res['outline notch'] - 0.9) < 0.006, res)
    expect(np.allclose([res['outline forehead'], res['outline chin']], 1.0), res)
    haired = cat.copy()
    haired[y0:y1, 117:120] = HAIR
    res, _, _, _ = measure(A, haired, A, pushed, fit)
    expect('outline mouth' not in res, res)
    off = A.copy()
    off[STEADY, 0] += np.linspace(-6, 6, len(STEADY))
    expect(steady_miss(A, A)[0] < 1e-9 < steady_miss(A, off)[0], 'the shifted points miss no more than the same ones')
    expect(facing(A) == 'left', 'a nose to the left is not read as facing left')
    print('quartercheck: self-test passed')
    return 0


def main(argv):
    """Reads the arguments and runs the check."""
    if '--self-test' in argv:
        return self_test()
    pos = [x for i, x in enumerate(argv) if not x.startswith('--') and (i == 0 or argv[i - 1] != '--bar')]
    if len(pos) != 5:
        print('usage: quartercheck.py <art.png> <art_marks.json> <art_seg.npz> <renders.json> <out_dir> [--bar 0.95]')
        return 2
    art, artj, aseg, rj, out = pos
    for f in (art, artj, aseg, rj):
        if not os.path.exists(f):
            print('quartercheck: no file %s' % f)
            return 2
    bar = float(argv[argv.index('--bar') + 1]) if '--bar' in argv else 0.95
    return check(art, artj, aseg, json.load(open(rj)), out, bar)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
