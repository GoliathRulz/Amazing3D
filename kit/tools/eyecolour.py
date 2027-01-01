"""tools/eyecolour.py - reads an eye's colours off a front picture by its face points (L1488): the iris ring's sides,
its lower half and the eye's white, so a render can be held to its art and its eye texture toned to match.

    import eyecolour; eyecolour.read(im, Q)  # im a PIL picture, Q the 478 MediaPipe points (x, y) on it

Flow: for each eye, its iris centre (468, 473) and radius (the mean sideways distance to its edge points, which no lid
moves); the ring from RING of the radius, its sides (within SIDE_DEG of level) and its lower half (LOW_DEG, straight
down at 90); the white from just outside the iris to each corner (33, 133 and 362, 263), in a band round the iris's
middle row, the part next to the corner dropped and of the rest the less red half (lid skin and shadow are redder),
its lighter half (out of the lid's shade);
each the median sRGB colour, the two eyes averaged. score() holds a model's colour to the art's.
Works with: tools/frontcheck.py (the readings and scores), tools/eyetone.py (the toning), tools/irispaint.py (the
texture these colours come from).
"""

import numpy as np
from PIL import Image, ImageDraw

EYES = ((468, (469, 471), (33, 133)), (473, (474, 476), (362, 263)))
RING = (0.5, 0.85)
SIDE_DEG, LOW_DEG = 30.0, (55.0, 125.0)
WHITE_OUT = 1.12
WHITE_ROW, WHITE_BAND = 0.1, 0.35
CORNER_DROP = 0.25
WHITE_LEAST = 20
WHITE_LIGHT = 50
COLOUR_DE = 6.0
LIDS = (
    (33, 7, 163, 144, 145, 153, 154, 155, 133, 173, 157, 158, 159, 160, 161, 246),
    (263, 249, 390, 373, 374, 380, 381, 382, 362, 398, 384, 385, 386, 387, 388, 466),
)
LID_CLEAR = 0.15
LOW_LEAST = 20


def lab(rgb):
    """sRGB 0..255 to CIE Lab (D65)."""
    c = np.asarray(rgb, float) / 255
    c = np.where(c > 0.04045, ((c + 0.055) / 1.055) ** 2.4, c / 12.92)
    xyz = c @ np.array([[0.4124, 0.2126, 0.0193], [0.3576, 0.7152, 0.1192], [0.1805, 0.0722, 0.9505]])
    xyz /= (0.95047, 1.0, 1.08883)
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.array([116 * f[1] - 16, 500 * (f[0] - f[1]), 200 * (f[1] - f[2])])


def white(a, Q, x0, y0, R, d, corners):
    """The white's colours between the iris and each corner: the less red half of the band's pixels, a median each."""
    y, x = np.mgrid[: a.shape[0], : a.shape[1]]
    band = (d > WHITE_OUT) & (np.abs(y - y0 - WHITE_ROW * R) < WHITE_BAND * R)
    out = []
    for k in corners:
        X = Q[k][0]
        lo, hi = min(x0, X), max(x0, X)
        cut = CORNER_DROP * abs(X - x0)
        px = a[band & (x > lo + (cut if X < x0 else 0)) & (x < hi - (cut if X > x0 else 0))]
        if len(px) > WHITE_LEAST:
            red = px[:, 0] / np.maximum(px[:, 1], 1)
            clean = px[red < np.percentile(red, 50)]
            light = clean.sum(1)
            out.append(np.median(clean[light >= np.percentile(light, WHITE_LIGHT)], 0))
    return out


def clear_of_lids(shape, Q, lids, gap):
    """The pixels inside the lid ring lids and more than gap from its edge (L1515: the lower half ran onto the lower
    lid's skin, read the iris pink and the toning lifted it to a hot pink)."""
    m = Image.new('L', (shape[1], shape[0]))
    pts = [tuple(Q[k][:2]) for k in lids]
    d = ImageDraw.Draw(m)
    d.polygon(pts, fill=1)
    d.line(pts + pts[:1], fill=0, width=max(1, int(round(2 * gap))))
    return np.asarray(m) > 0


def read(im, Q):
    """The eyes' colours on picture im with points Q: {'side', 'low', 'white'}, each a median sRGB (0..255)."""
    a = np.asarray(im.convert('RGB')).astype(float)
    Q = np.asarray(Q, float)
    got = {'side': [], 'low': [], 'white': []}
    for (c, edge, corners), lids in zip(EYES, LIDS):
        x0, y0 = Q[c][:2]
        R = max(float(np.mean([abs(Q[i][0] - x0) for i in edge])), 1.0)
        y, x = np.mgrid[: a.shape[0], : a.shape[1]]
        d = np.hypot(x - x0, y - y0) / R
        g = np.degrees(np.arctan2(y - y0, x - x0))
        ring = (d > RING[0]) & (d < RING[1])
        side = ring & ((np.abs(g) < SIDE_DEG) | (np.abs(g) > 180 - SIDE_DEG))
        got['side'].append(np.median(a[side], 0))
        low = ring & (g > LOW_DEG[0]) & (g < LOW_DEG[1]) & clear_of_lids(d.shape, Q, lids, LID_CLEAR * R)
        if low.sum() >= LOW_LEAST:
            got['low'].append(np.median(a[low], 0))
        got['white'] += white(a, Q, x0, y0, R, d, corners)
    return {k: np.mean(v, 0).round(2).tolist() for k, v in got.items() if v}


def score(art, model):
    """The model's colour against the art's: 1 matched, 0.90 at COLOUR_DE apart (Lab, lightness halved)."""
    de = float(np.linalg.norm((lab(art) - lab(model)) * (0.5, 1, 1)))
    return round(max(0.0, 1 - 0.1 * de / COLOUR_DE), 3)
