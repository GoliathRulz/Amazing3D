"""tools/eyecheck.py - each eye of a render laid on the art's by its corners, part by part (L1475): the opening's
height, the iris's size and height in the opening, the pupil's share of the iris and the catchlight, and the two
pupils each at the art's height and level with each other (L1479).

    python3 tools/eyecheck.py <art.png> <art_marks.json> <render.png> <render_marks.json> <out.json>

Both marks files are tools/mpmarks.py's 478 points. The scores held at the gate were blind to the eyes: a front eye part
of .98 stood beside a pupil a quarter too wide, no catchlight and an iris sitting low, and a three-quarter eye with its
iris overlap at .29. Each eye is cut from both pictures by its two corners into one EYE_W wide patch, so the eyes are
compared at one size and turn; the opening is MediaPipe's lid ring, the iris its iris centre and edge points.

Flow: for each eye of both pictures, the patch and its marks; the opening's height, the iris's diameter and centre
height (shares of the eye's width), the dark pupil's share of the iris and the bright catchlight's share of it; each
model reading scored against the art's (1 less the relative miss, or COST_PLACE times a place's miss); both eyes
averaged; out.json holds the scores and the readings.
Works with: tools/mpmarks.py (the points), tools/facemake.py (the gate runs it on the front and each three-quarter).
"""

import json
import sys

import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import binary_opening, label

EYE_W = 240
PATCH = (400, 300)
EYES = {
    'right': (
        (33, 133),
        [33, 7, 163, 144, 145, 153, 154, 155, 133, 173, 157, 158, 159, 160, 161, 246],
        [468, 469, 470, 471, 472],
    ),
    'left': (
        (362, 263),
        [263, 249, 390, 373, 374, 380, 381, 382, 362, 398, 384, 385, 386, 387, 388, 466],
        [473, 474, 475, 476, 477],
    ),
}
PUPIL_CORE = 0.75
PUPIL_DARK = 0.5
PUPIL_FLOOR = (0.25, 10)
RING = (0.55, 1.0)
GLINT_K, GLINT_MIN = 1.5, 150.0
GLINT_GREY = 0.35
GLINT_SEEN = 0.003
FIND_NEAR = 1.5
FIND_DARK = (4, 6, 8, 10, 13, 16, 20)
FIND_SIZE = (0.15, 0.6)
FIND_RING = (1.25, 1.7)
FIND_STEP = 0.5
COST_PLACE = 2.0
HEIGHT = 'iris height'
LEVEL = 'pupil height'
READINGS = ('opening height', 'iris size', HEIGHT, 'pupil', 'catchlight')


def patch(im, P, eye):
    """The eye cut from im by its two corners into a PATCH sized picture EYE_W wide, and a function taking the
    picture's points into it."""
    (a, b), _, _ = EYES[eye]
    A, B = P[a], P[b]
    s = EYE_W / np.hypot(*(B - A))
    t = np.arctan2(*(B - A)[::-1])
    inv = np.array([[np.cos(t), -np.sin(t)], [np.sin(t), np.cos(t)]]) / s
    o = (A + B) / 2 - inv @ np.array(PATCH) / 2
    q = im.transform(PATCH, Image.AFFINE, (inv[0, 0], inv[0, 1], o[0], inv[1, 0], inv[1, 1], o[1]), Image.BICUBIC)
    fwd = np.linalg.inv(inv)
    return np.asarray(q.convert('RGB')).astype(np.float32), lambda z: (fwd @ (np.asarray(z) - o).T).T


def read(im, P, eye):
    """One eye's readings: opening height, iris diameter and centre height (shares of the eye's width, the centre
    from the corners' line, down positive), the pupil's radius as a share of the iris's and the catchlight's share of
    the seen iris."""
    q, to = patch(im, P, eye)
    _, ring, iris = EYES[eye]
    lid, ir = to(P[ring]), to(P[iris])
    c, r = ir[0], float(np.median(np.hypot(*(ir[1:] - ir[0]).T)))
    m = Image.new('1', PATCH)
    ImageDraw.Draw(m).polygon([tuple(x) for x in lid], fill=1)
    y, x = np.mgrid[: PATCH[1], : PATCH[0]]
    d = np.hypot(x - c[0], y - c[1]) / max(r, 1.0)
    seen = (d < 1) & np.asarray(m)
    L = q.mean(2)
    outer = L[seen & (d > RING[0]) & (d < RING[1])]
    lit = float(np.median(outer)) if outer.size else 1.0
    mid = L[seen & (d < PUPIL_FLOOR[0])]
    floor = float(np.percentile(mid, PUPIL_FLOOR[1])) if mid.size else 0.0
    dark = L < floor + PUPIL_DARK * (lit - floor)
    core = (d < PUPIL_CORE) & seen & dark
    found = find_pupil(L, np.asarray(m), x, y, c, r)
    pupil = found / r if found else np.sqrt(core.sum() / (np.pi * r * r))
    grey = np.ptp(q, 2) <= GLINT_GREY * q.max(2)
    glint = (seen & grey & (L > GLINT_K * lit) & (L > GLINT_MIN)).sum() / max(1, seen.sum())
    return {
        'opening height': float(np.ptp(lid[:, 1]) / EYE_W),
        'iris size': 2 * r / EYE_W,
        HEIGHT: float((c[1] - PATCH[1] / 2) / EYE_W),
        'pupil': float(pupil),
        'catchlight': float(glint),
        LEVEL: pupil_middle(core, y),
    }


def roundest_dark(L, near, x, y, r):
    """The darkest round patch in near: for each bound of FIND_DARK, each dark patch of a pupil's size scored by how
    round it is times how much darker than the ring round it; the best one's middle and radius, or None."""
    best = (-1.0, None)
    for t in np.percentile(L[near], FIND_DARK):
        lb, n = label(binary_opening(near & (L < t), iterations=max(1, int(0.06 * r))))
        for i in range(1, n + 1):
            b = lb == i
            R = np.sqrt(b.sum() / np.pi)
            if not FIND_SIZE[0] < R / r < FIND_SIZE[1]:
                continue
            cx, cy = x[b].mean(), y[b].mean()
            d = np.hypot(x - cx, y - cy)
            round_share = (b & (d < R)).sum() / (b | (d < R)).sum()
            ring = (d > FIND_RING[0] * R) & (d < FIND_RING[1] * R) & near
            dark_share = (np.median(L[ring]) - np.median(L[b])) / max(np.median(L[ring]), 1) if ring.any() else 0
            if round_share * dark_share > best[0]:
                best = (round_share * dark_share, (cx, cy, R))
    return best[1]


def edge_radius(L, seen, x, y, mid):
    """The pupil's edge: the first ring outward from its middle whose light (its lower half, out of the lid's shade)
    stands half way from the pupil's floor to the iris beyond it."""
    cx, cy, R = mid
    d = np.hypot(x - cx, y - cy)
    lower = seen & (y >= cy - 0.2 * R)
    ks = np.arange(0.4 * R, 2.2 * R, FIND_STEP)
    v = np.array([np.median(L[(np.abs(d - k) < 1) & lower]) if ((np.abs(d - k) < 1) & lower).any() else 0 for k in ks])
    floor, lit = np.median(L[d < 0.5 * R]), np.median(v[ks > 1.5 * R])
    j = np.nonzero(v > (floor + lit) / 2)[0]
    return float(ks[j[0]]) if len(j) else float(R)


def find_pupil(L, seen, x, y, c, r):
    """The pupil's radius in pixels, found as the roundest dark patch near the iris points (None when none is)."""
    mid = roundest_dark(L, seen & (np.hypot(x - c[0], y - c[1]) < FIND_NEAR * r), x, y, r)
    return edge_radius(L, seen, x, y, mid) if mid else None


def pupil_middle(core, y):
    """The dark pupil's middle below the corners' line, a share of the eye's width (0 when none is seen)."""
    return float((y[core].mean() - PATCH[1] / 2) / EYE_W) if core.any() else 0.0


def score(name, art, model):
    """One reading's score: 1 less the relative miss; a place, 1 less COST_PLACE times its miss; a catchlight, 1 when
    both or neither have one (GLINT_SEEN), else 0."""
    if name == HEIGHT:
        return max(0.0, 1 - COST_PLACE * abs(model - art))
    if name == 'catchlight':
        return float((art >= GLINT_SEEN) == (model >= GLINT_SEEN))
    return max(0.0, 1 - abs(model / max(art, 1e-6) - 1))


def check(art, A, ren, R):
    """Both eyes read in the art and the render: the readings per eye and each reading's score, both eyes averaged."""
    rows = {e: (read(art, A, e), read(ren, R, e)) for e in EYES}
    scores = {n: float(np.mean([score(n, a[n], m[n]) for a, m in rows.values()])) for n in READINGS}
    (aR, mR), (aL, mL) = ((a[LEVEL], m[LEVEL]) for a, m in rows.values())
    scores['pupils level'] = max(0.0, 1 - COST_PLACE * abs((mR - mL) - (aR - aL)))
    scores[LEVEL] = float(np.mean([max(0.0, 1 - COST_PLACE * abs(m - a)) for a, m in ((aR, mR), (aL, mL))]))
    return {'scores': scores, 'eyes': {e: {'art': a, 'model': m} for e, (a, m) in rows.items()}}


def main(argv):
    """Reads the pictures and points, checks both eyes, writes out.json and prints the scores."""
    if len(argv) != 5:
        print('usage: eyecheck.py <art.png> <art_marks.json> <render.png> <render_marks.json> <out.json>')
        return 1
    pts = [np.array(json.load(open(p))['pts'], dtype=float)[:, :2] for p in (argv[1], argv[3])]
    rep = check(Image.open(argv[0]).convert('RGB'), pts[0], Image.open(argv[2]).convert('RGB'), pts[1])
    with open(argv[4], 'w', encoding='utf-8') as fo:
        json.dump(rep, fo, indent=1)
    print('eyecheck: ' + ', '.join('%s %.3f' % kv for kv in rep['scores'].items()))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
