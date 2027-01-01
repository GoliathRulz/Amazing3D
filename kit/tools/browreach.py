"""tools/browreach.py - how far each drawn brow reaches from the face's middle (L1491), read by its contrast with the
skin beside it, so a short painted brow is seen whatever its colour.

    import browreach; browreach.reach(im, Q)  # im a PIL picture, Q the 478 MediaPipe points (x, y) on it

Flow: the outer eye corners (33, 263) give the axis, the middle and the unit W (their distance). For each side a
strip from STRIP_OUT[0] to STRIP_OUT[1] W out and STRIP_UP above the eye line is sampled; each column's contrast is
1 less its green over the column's SKIN_PCT percentile of green (the skin beside the brow); the brow's row is the
most contrasting one in ROW_ZONE at START W out, and from there it is followed column by column within FOLLOW rows,
outward and inward, ending after MISSES columns under CUT. Light red brows have faint tails that a fixed darkness lost.
reach() returns, per side (the character's right first), the brow's inner and outer ends as shares of W from the
middle. read() adds the brow's centre line (L1497): at PLACES places between the ends (or at another brow's places)
the contrast weighted middle of the followed rows, in W above the eye line; moves() turns the art's and a render's
lines into the paint's move, so the drawn brow is put where the art's is, on any face.
Works with: tools/frontcheck.py (the 'brow length' and 'brow place' scores), tools/facebake.py (paints the brow),
tools/facebrow.py (the brow step).
"""

import numpy as np
from scipy.ndimage import gaussian_filter, map_coordinates, median_filter

STRIP_OUT, STRIP_UP, STEP = (0.06, 0.74), (0.04, 0.40), 0.002
START, ROW_ZONE = 0.38, (0.10, 0.34)
SKIN_PCT = 75
FOLLOW, MISSES, CUT = 6, 8, 0.12
SMOOTH, BAND = 0.002, 5
BROW_UPPER = {1: (70, 63, 105, 66, 107), -1: (300, 293, 334, 296, 336)}
BROW_LOWER = {1: (46, 53, 52, 65, 55), -1: (276, 283, 282, 295, 285)}
NEAR = 0.06
PLACES = 9
PLACE_DEV = 0.03
SHIFT_MOST = 0.08
WAVE_DEV = 0.01
ACROSS_GAIN = 0.7


def strip(im, Q, side):
    """The strip's outward and upward steps and its sRGB samples on one side (side 1 the character's right)."""
    W = float(np.linalg.norm(Q[33] - Q[263]))
    u = (Q[263] - Q[33]) / W
    v = np.array([u[1], -u[0]])
    mid = (Q[33] + Q[263]) / 2
    out, up = np.arange(*STRIP_OUT, STEP), np.arange(*STRIP_UP, STEP)
    q = mid + out[None, :, None] * W * -side * u + up[:, None, None] * W * v
    a = np.asarray(im.convert('RGB')).astype(float)
    z = [
        map_coordinates(gaussian_filter(a[..., k], W * SMOOTH), [q[..., 1], q[..., 0]], order=1, mode='nearest')
        for k in range(3)
    ]
    return out, up, np.stack(z, -1)


def follow(band, row, k0, d):
    """The last column, going d from k0, where the brow's contrast stays over CUT, and the brow's row at each column
    it was seen in."""
    y, k, miss, last, rows = row, k0, 0, k0, {k0: row}
    while 0 <= k + d < band.shape[1] and miss < MISSES:
        k += d
        lo, hi = max(0, y - FOLLOW), min(band.shape[0], y + FOLLOW + 1)
        j = lo + int(np.argmax(band[lo:hi, k]))
        if band[j, k] > CUT:
            last, miss, y = k, 0, j
            rows[k] = j
        else:
            miss += 1
    return last, rows


def guide(Q, side, out):
    """MediaPipe's brow middle (its upper and lower brow points' halfway line) on one side, as heights in W above the
    eye line at the strip's columns out."""
    W = float(np.linalg.norm(Q[33] - Q[263]))
    u = (Q[263] - Q[33]) / W
    v = np.array([u[1], -u[0]])
    rel = (Q[list(BROW_UPPER[side])] + Q[list(BROW_LOWER[side])]) / 2 - (Q[33] + Q[263]) / 2
    x, h = rel @ (-side * u) / W, rel @ v / W
    order = np.argsort(x)
    return np.interp(out, x[order], h[order])


def side_band(im, Q, side):
    """One side's strip steps, its contrast (only within NEAR of MediaPipe's brow) and the brow's row at the START
    column."""
    out, up, z = strip(im, Q, side)
    g = z[..., 1]
    band = median_filter(1 - g / np.maximum(np.percentile(g, SKIN_PCT, axis=0)[None], 1), size=(BAND, BAND))
    band = np.where(np.abs(up[:, None] - guide(Q, side, out)[None]) < NEAR, band, 0)
    k0 = int((START - STRIP_OUT[0]) / STEP)
    zone = (up > ROW_ZONE[0]) & (up < ROW_ZONE[1])
    return out, up, band, int(np.argmax(np.where(zone, band[:, k0 - 10 : k0 + 10].mean(1), -9))), k0


def reach(im, Q):
    """Each brow's inner and outer ends, shares of the eye corner span from the middle, the character's right first."""
    return [s['ends'] for s in read(im, Q)]


def centre(band, up, rows, k):
    """The brow's height at column k: the contrast weighted middle of the rows round the nearest followed row."""
    r = rows[min(rows, key=lambda c: abs(c - k))]
    lo, hi = max(0, r - FOLLOW), min(band.shape[0], r + FOLLOW + 1)
    wt = np.clip(band[lo:hi, min(max(k, 0), band.shape[1] - 1)] - CUT / 2, 0, None)
    return float(up[r]) if wt.sum() <= 0 else float(np.sum(wt * up[lo:hi]) / wt.sum())


def read(im, Q, places=None):
    """Each brow's ends and its centre line, [share out, height, inside its ends] at PLACES places between its ends,
    or at places (one list a side) when given, the character's right first."""
    Q = np.asarray(Q, float)[:, :2]
    sides = []
    for n, side in enumerate((1, -1)):
        out, up, band, row, k0 = side_band(im, Q, side)
        (lo, inner), (hi, outer) = follow(band, row, k0, -1), follow(band, row, k0, 1)
        rows = {**inner, **outer}
        at = places[n] if places is not None else np.linspace(out[lo], out[hi], PLACES)
        line = []
        for x in at:
            k = int(round((x - STRIP_OUT[0]) / STEP))
            line.append([round(float(x), 4), round(centre(band, up, rows, k), 4), bool(lo <= k <= hi)])
        sides.append({'ends': [round(float(out[lo]), 3), round(float(out[hi]), 3)], 'line': line})
    return sides


def place_score(art, model):
    """The 'brow place' score: 1 less 0.1 for each PLACE_DEV the worse brow's line sits off the art's on average."""
    miss = []
    for a, m in zip(art, model):
        d = [abs(q[1] - p[1]) for p, q in zip(a['line'], m['line']) if q[2]]
        miss.append(float(np.mean(d)) if d else PLACE_DEV * 10)
    return round(max(0.0, 1 - 0.1 * max(miss) / PLACE_DEV), 3)


def eased(dy):
    """dy along the brow eased over each place's neighbours (1, 2, 1, the ends kept as their own neighbour, L1503):
    the height read place by place carries the reader's own noise, and moved as read, one brow came out wavy
    (neighbouring places .03 W apart, in turn up and down); a curve through all of it lost the tail's own move."""
    p = np.pad(np.asarray(dy, float), 1, mode='edge')
    return (p[:-2] + 2 * p[1:-1] + p[2:]) / 4


def rough(h):
    """How much a line bends place to place: the root mean square of its second differences."""
    return float(np.sqrt(np.mean(np.diff(np.asarray(h, float), 2) ** 2))) if len(h) > 2 else 0.0


def wave_score(art, model):
    """The 'brow wave' score (L1503): 1 less 0.1 for each WAVE_DEV the worse brow's line is rougher than the art's."""
    extra = [0.0]
    for a, m in zip(art, model):
        both = [(p[1], q[1]) for p, q in zip(a['line'], m['line']) if q[2]]
        if len(both) > 2:
            extra.append(rough([q for _, q in both]) - rough([p for p, _ in both]))
    return round(max(0.0, 1 - 0.1 * max(extra) / WAVE_DEV), 3)


def moves(art, model, before=None):
    """The brow step's paint move at each of the art's line places, in W out and up (L1497): the render's place less
    the art's, the height at each place, across eased from the inner end's miss to the outer end's (ACROSS_GAIN of it); added to the
    moves before, the total held to SHIFT_MOST."""
    sides = []
    for n, (a, m) in enumerate(zip(art, model)):
        dy = np.array([q[1] - p[1] if q[2] else np.nan for p, q in zip(a['line'], m['line'])])
        ok = np.flatnonzero(~np.isnan(dy))
        dy = eased(np.interp(np.arange(len(dy)), ok, dy[ok])) if len(ok) else np.zeros(len(dy))
        t = np.linspace(0, 1, len(dy))
        dx = ACROSS_GAIN * ((1 - t) * (m['ends'][0] - a['ends'][0]) + t * (m['ends'][1] - a['ends'][1]))
        if before:
            dx, dy = dx + before[n]['dx'], dy + before[n]['dy']
        size = np.maximum(np.hypot(dx, dy) / SHIFT_MOST, 1)
        sides.append(
            {
                'x': [p[0] for p in a['line']],
                'h': [p[1] for p in a['line']],
                'dx': np.round(dx / size, 4).tolist(),
                'dy': np.round(dy / size, 4).tolist(),
            }
        )
    return sides
