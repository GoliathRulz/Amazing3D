"""tools/bandread.py - the colour of a braid's hair tie read from the art's side picture (L1458).

    python3 tools/bandread.py <side-crop.png> <side-hair.png> <side-marks.json> <left|right>

A band can be nearly the hair's own colour, so the most different colour near the tie finds the hair's edge instead,
and the smoothest strip finds the plain hair just below the tie. What finds it is a strip darker than the hair on both
sides of it: strips BAND_LONG long and BAND_THICK thick, tilted every TILT_STEP degrees within TILT, their middles
BAND_IN in from the hair's back edge at the tie's height and moved down from BAND_ROWS[0] to BAND_ROWS[1] below the eye
line; each strip's mean lightness over its hair pixels against a band of hair just above it and one just below it
(NEAR to FAR half thicknesses off), and the larger of the two shares is its score. The lowest score is the band, and
its median colour is the tie's; none when the lowest is above DARKER (no band). All in h, the eye corner (point 33) to
chin (point 152) height. Prints the r,g,b, or nothing.

Flow: the hair's back edge at the tie's height, then every strip's score, then the lowest strip's median colour.
Works with: tools/facemake.py (art_band passes it to rig/braid.py --band), tools/hairseg.py (the hair mask) and
tools/profilemarks.py (the side marks).
"""

import json
import sys

import numpy as np
from PIL import Image

BAND_LONG, BAND_THICK = 0.18, 0.036
TILT, TILT_STEP = 45, 5
BAND_ROWS, ROW_STEP = (0.28, 0.56), 0.012
BACK_ROWS = (0.37, 0.47)
BAND_IN = 0.13
REACH_BACK, REACH_IN = 0.1, 0.5
NEAR, FAR = 2.2, 4.0
ON_HAIR, LEAST = 0.6, 50
DARKER = 0.85


def window(mask, pts, facing):
    """The pixels read (as x, y arrays of the hair's pixels) and the strips' middle column; None with no hair."""
    h = max(1.0, pts['152'][1] - pts['33'][1])
    eye = pts['33'][1]
    back = 1 if facing == 'left' else -1
    rows = mask[int(eye + BACK_ROWS[0] * h) : int(eye + BACK_ROWS[1] * h)]
    cols = np.nonzero(rows.any(0))[0]
    if not len(cols):
        return None
    edge = cols.max() if back > 0 else cols.min()
    ys, xs = np.nonzero(mask)
    keep = (back * (xs - edge) <= REACH_BACK * h) & (back * (edge - xs) <= REACH_IN * h)
    return xs[keep], ys[keep], edge - back * BAND_IN * h, eye, h


def strip_score(lum, dx, dy, ang, half, total):
    """One strip's score (the larger of its lightness over its neighbours'), its pixels, and whether it counts."""
    u = (np.cos(np.radians(ang)), np.sin(np.radians(ang)))
    along = dx * u[0] + dy * u[1]
    across = -dx * u[1] + dy * u[0]
    near = np.abs(along) <= BAND_LONG * half / BAND_THICK
    on = near & (np.abs(across) <= half)
    above = near & (across <= -NEAR * half) & (across >= -FAR * half)
    below = near & (across >= NEAR * half) & (across <= FAR * half)
    if on.sum() < ON_HAIR * total or above.sum() < LEAST or below.sum() < LEAST:
        return np.inf, on
    s = lum[on].mean()
    return max(s / max(lum[above].mean(), 1e-3), s / max(lum[below].mean(), 1e-3)), on


def read_band(art, mask, pts, facing):
    """The band's colour as [r, g, b], or None: art the side picture (RGB array), mask its hair (bool array)."""
    win = window(mask, pts, facing)
    if win is None:
        return None
    xs, ys, mid_x, eye, h = win
    rgb = art[ys, xs].astype(float)
    lum = rgb.mean(1)
    half = BAND_THICK * h / 2
    total = BAND_LONG * h * BAND_THICK * h
    best, pick = np.inf, None
    for down in np.arange(BAND_ROWS[0], BAND_ROWS[1] + 1e-9, ROW_STEP):
        dx, dy = xs - mid_x, ys - (eye + down * h)
        for ang in range(-TILT, TILT + 1, TILT_STEP):
            score, on = strip_score(lum, dx, dy, ang, half, total)
            if score < best:
                best, pick = score, on
    if pick is None or best > DARKER:
        return None
    return [int(c) for c in np.median(rgb[pick], 0)]


def main():
    """Reads one side picture's band and prints it."""
    art, hair, marks, facing = sys.argv[1:5]
    pic = np.asarray(Image.open(art).convert('RGB'))
    mask = np.asarray(Image.open(hair).convert('L')) > 127
    band = read_band(pic, mask, json.load(open(marks))['pts'], facing)
    if band:
        print('%d,%d,%d' % tuple(band))


if __name__ == '__main__':
    main()
