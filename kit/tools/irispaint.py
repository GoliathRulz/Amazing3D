"""tools/irispaint.py - paints a human's irises from the art's own eyes (L1311): each ring's colour from the pupil's
edge to the limbus is read off the art, and the stock eye texture's fibres are kept as light and shade round it.
A stock brown or blue iris beside art with hazel eyes read as someone else's eyes.

    python3 tools/irispaint.py <art.png> <art_marks.json> <out.png> --data <MakeHuman data folder> [--eyes brown]

art_marks.json is tools/mpmarks.py's 478 points on the art's front face (468 and 473 are the iris centres, 469 to 472
and 474 to 477 their edges); --eyes names the stock texture (eyes/materials/<eyes>_eye.png) whose layout and fibres
are kept.
Flow: for each art eye, each of NR rings from 0.30 of the iris radius (the pupil's edge) to 1.05 (past the limbus) is
sampled on the iris's sides only (no lid over them), the brightest quarter dropped (catchlights), and the median kept;
both eyes are averaged; each stock iris pixel takes the colour of its ring, times its own light against its ring's
mean (the fibres), darkened toward the limbus (every real iris has a dark ring); the pupil is near black, as wide as
the art's own (L1471), its edge soft.
Writes out.png (the eye texture, same size as the stock one) and prints the colour at the pupil's edge, the middle
and the limbus. Exit 1 when a file is missing.

Works with: tools/mpmarks.py (the art's points), rig/human.py (spec "eyes"; the texture swapped onto the eyes
material), tools/facebake.py (the skin).
"""

import json
import os
import sys

import numpy as np
from PIL import Image

NR = 64
STOCK = {'size': 1024, 'pupil': 38.0, 'limbus': 118.0, 'centres': ((722, 302), (294, 724))}
IRIS_SIDES = np.radians(np.r_[np.arange(-35, 36, 3), np.arange(145, 216, 3)])
IRIS_LOW = np.radians(np.arange(55, 126, 3))
LOW_GAIN = (1.0, 1.5)
GLINT_K, GLINT_MIN = 1.3, 170.0
GLINT_TOP, GLINT_IN = 3.0, 0.8
GLINT_AGREE = (0.35, 0.2)
GLINT_FILE = '-glint.png'
GLINT_R = (0.10, 0.25)
GLINT_HIGH = 0.16
GLINT_EDGE = 0.15
PUPIL_CORE, PUPIL_DARK = 0.75, 0.45
PUPIL_SHARE = (0.15, 0.45)
PUPIL_RENDER = 1.12
PUPIL_FIT = (0.9, 1.6)
PUPIL_STEEP = 1.73
PUPIL_SLOPES = (0.3, 3.0)
PUPIL_EDGE = 2.0


def art_profile(art, A):
    """The iris colour ring by ring (NR x 3), both art eyes averaged."""
    prof = []
    for c, ring in ((468, (469, 470, 471, 472)), (473, (474, 475, 476, 477))):
        r = np.mean([np.linalg.norm(A[k] - A[c]) for k in ring])
        cx, cy = A[c]
        rows = []
        for k in range(NR):
            rr = (0.30 + 0.75 * k / (NR - 1)) * r
            xs, ys = cx + rr * np.cos(IRIS_SIDES), cy + rr * np.sin(IRIS_SIDES)
            yi = np.clip(ys.round().astype(int), 0, art.shape[0] - 1)
            xi = np.clip(xs.round().astype(int), 0, art.shape[1] - 1)
            px = art[yi, xi]
            L = px.sum(1)
            rows.append(np.median(px[L <= np.percentile(L, 75)], 0))
        prof.append(np.array(rows))
    return np.mean(prof, 0)


def low_gain(art, A):
    """How much lighter the art's irises are below the pupil than at their sides (L1412), both eyes, within LOW_GAIN."""
    gains = []
    for c, ring in ((468, (469, 470, 471, 472)), (473, (474, 475, 476, 477))):
        r = np.mean([np.linalg.norm(A[k] - A[c]) for k in ring])
        cx, cy = A[c]
        light = []
        for angles in (IRIS_SIDES, IRIS_LOW):
            vals = []
            for rr in np.linspace(0.4, 0.9, 6) * r:
                yi = np.clip((cy + rr * np.sin(angles)).round().astype(int), 0, art.shape[0] - 1)
                xi = np.clip((cx + rr * np.cos(angles)).round().astype(int), 0, art.shape[1] - 1)
                vals.extend(art[yi, xi].mean(1))
            light.append(np.median(vals))
        gains.append(light[1] / max(light[0], 1.0))
    return float(np.clip(np.mean(gains), *LOW_GAIN))


def glint(art, A):
    """The art's catchlight as (dx, dy, radius, colour) in shares of the iris radius (L1412), or None when the art
    has none or the two eyes' do not agree (a light patch in one eye only is paint, not a reflection)."""
    found = []
    for c, ring in ((468, (469, 470, 471, 472)), (473, (474, 475, 476, 477))):
        r = np.mean([np.linalg.norm(A[k] - A[c]) for k in ring])
        cx, cy = A[c]
        ys, xs = np.mgrid[int(cy - r) : int(cy + r) + 1, int(cx - r) : int(cx + r) + 1]
        px = art[ys.clip(0, art.shape[0] - 1), xs.clip(0, art.shape[1] - 1)]
        d, L = np.hypot(xs - cx, ys - cy) / r, px.mean(2)
        inside = d < GLINT_IN
        top = np.percentile(L[inside], 100 - GLINT_TOP)
        hot = inside & (L >= top) & (L > max(GLINT_K * np.median(L[(d > 0.35) & (d < 0.9)]), GLINT_MIN))
        if not hot.any():
            return None
        found.append(
            ((xs[hot].mean() - cx) / r, (ys[hot].mean() - cy) / r, np.sqrt(hot.sum() / np.pi) / r, px[hot].mean(0))
        )
    (x0, y0, r0, c0), (x1, y1, r1, c1) = found
    if abs(x0 - x1) > GLINT_AGREE[0] or abs(y0 - y1) > GLINT_AGREE[1]:
        return None
    return (x0 + x1) / 2, max((y0 + y1) / 2, -GLINT_HIGH), float(np.clip((r0 + r1) / 2, *GLINT_R)), (c0 + c1) / 2


def pupil_share(art, A, render=PUPIL_RENDER):
    """The pupil radius to paint, as a share of the iris radius: the art's (L1471), both eyes averaged, the area of the
    dark core taken as a disc, over render (PUPIL_RENDER, L1474, or the person's own, L1519), within PUPIL_SHARE."""
    shares = []
    for c, ring in ((468, (469, 470, 471, 472)), (473, (474, 475, 476, 477))):
        r = np.mean([np.linalg.norm(A[k] - A[c]) for k in ring])
        cx, cy = A[c]
        ys, xs = np.mgrid[int(cy - r) : int(cy + r) + 1, int(cx - r) : int(cx + r) + 1]
        L = art[ys.clip(0, art.shape[0] - 1), xs.clip(0, art.shape[1] - 1)].mean(2)
        d = np.hypot(xs - cx, ys - cy) / r
        dark = (d < PUPIL_CORE) & (L < PUPIL_DARK * np.median(L[(d > 0.55) & (d < 1.0)]))
        shares.append(np.sqrt(dark.sum() / (np.pi * r * r)))
    return float(np.clip(np.mean(shares) / render, *PUPIL_SHARE))


def pupil_ratio(check):
    """The model's pupils over the art's, both eyes together, from a front eye check (tools/eyecheck.py's json); None
    when no pupil was read."""
    both = [(e['art']['pupil'], e['model']['pupil']) for e in json.load(open(check))['eyes'].values()]
    both = [(a, m) for a, m in both if a and m]
    return sum(m for _, m in both) / sum(a for a, _ in both) if both else None


def fitted_render(ratio, now=PUPIL_RENDER, past=None):
    """The person's own pupil render (L1519): now times the pupil ratio to the power 1 / the slope, within PUPIL_FIT.
    The slope is PUPIL_STEEP (L1541), or with past, an earlier (render, ratio) reading, the person's own slope between
    the two (L1545) within PUPIL_SLOPES."""
    steep = PUPIL_STEEP
    if past and past[0] != now and past[1] != ratio:
        steep = float(np.clip(np.log(past[1] / ratio) / np.log(now / past[0]), *PUPIL_SLOPES))
    return float(np.clip(now * ratio ** (1 / steep), *PUPIL_FIT))


def glint_map(shine):
    """Where the catchlight is painted on the texture, 0 to 1, its edge GLINT_EDGE of its radius each way (none when
    shine is None): rig/applyface.py lights it from within (L1478)."""
    n, RI = STOCK['size'], STOCK['limbus']
    ys, xs = np.mgrid[:n, :n]
    out = np.zeros((n, n))
    if shine is not None:
        gx, gy, gr = shine[:3]
        for cx, cy in STOCK['centres']:
            dist = np.hypot(xs - cx - gx * RI, ys - cy - gy * RI)
            out = np.maximum(out, np.clip((1 + GLINT_EDGE - dist / (gr * RI)) / (2 * GLINT_EDGE), 0, 1))
    return out


def paint(E, P, gain=1.0, shine=None, pupil=None):
    """The stock texture E with each iris recoloured by the profile P, its fibres and a limbal ring kept, its lower
    half lifted by gain, the art's catchlight painted on (L1412) and the pupil sized as pupil, a share of the iris radius
    (L1471; the stock one when None), the fibres stretched to fill the iris it leaves. The texture's up is the eye's
    up."""
    T = E.copy()
    n = STOCK['size']
    ys, xs = np.mgrid[:n, :n]
    RS, RI = STOCK['pupil'], STOCK['limbus']
    RP = RI * pupil if pupil else RS
    L = E[..., :3].mean(2)
    G = glint_map(shine)
    for cx, cy in STOCK['centres']:
        d = np.hypot(xs - cx, ys - cy)
        m = (d > RP - 2) & (d < RI + 6)
        rr = 0.30 + (d[m] - RP) / (RI - RP) * 0.70
        k = np.clip((rr - 0.30) / 0.75 * (NR - 1), 0, NR - 1)
        k0 = np.floor(k).astype(int)
        k1 = np.minimum(k0 + 1, NR - 1)
        f = (k - k0)[:, None]
        col = P[k0] * (1 - f) + P[k1] * f
        src = np.where(d[m] < RI, RS + (d[m] - RP) * (RI - RS) / (RI - RP), d[m])
        t = src / np.maximum(d[m], 1e-6)
        Lm = L[
            np.clip(cy + (ys[m] - cy) * t, 0, n - 1).astype(int), np.clip(cx + (xs[m] - cx) * t, 0, n - 1).astype(int)
        ]
        db = np.clip(np.round(src).astype(int), 0, 200)
        sums, cnt = np.bincount(db, Lm, 201), np.bincount(db, None, 201)
        rel = np.clip(Lm / np.maximum(sums[db] / np.maximum(cnt[db], 1), 1), 0.6, 1.5)[:, None]
        lim = 1 - 0.45 * np.clip((d[m] - (RI - 16)) / 16, 0, 1)[:, None]
        below = np.clip((ys[m] - cy) / np.maximum(d[m], 1), 0, 1)[:, None]
        new = np.clip(col * (0.55 + 0.45 * rel) * lim * (1 + (gain - 1) * below), 0, 255)
        if shine is not None:
            g = G[m][:, None]
            new = g * shine[3] + (1 - g) * new
        dark = np.clip((RP + PUPIL_EDGE / 2 - d[m]) / PUPIL_EDGE, 0, 1)[:, None]
        if shine is not None:
            dark = dark * (g == 0)
        new = dark * np.array((12.0, 10.0, 10.0)) + (1 - dark) * new
        a = (np.clip((d[m] - RP + 2) / 4, 0, 1) * np.clip((RI + 6 - d[m]) / 8, 0, 1))[:, None]
        T[m, :3] = a * new + (1 - a) * E[m, :3]
    if shine is not None:
        T[..., :3] = G[..., None] * shine[3] + (1 - G[..., None]) * T[..., :3]
    return T


def main(argv):
    """Reads the arguments, paints the irises and writes the texture."""
    pos = [
        x
        for i, x in enumerate(argv)
        if not x.startswith('--') and (i == 0 or argv[i - 1] not in ('--data', '--eyes', '--pupil-render'))
    ]
    if len(pos) != 3 or '--data' not in argv:
        print('usage: irispaint.py <art.png> <art_marks.json> <out.png> --data <MakeHuman data folder> [--eyes brown]')
        return 1
    data = argv[argv.index('--data') + 1]
    eyes = argv[argv.index('--eyes') + 1] if '--eyes' in argv else 'brown'
    stock = os.path.join(data, 'eyes', 'materials', eyes + '_eye.png')
    for f in (pos[0], pos[1], stock):
        if not os.path.exists(f):
            print('irispaint: no file %s' % f)
            return 1
    A = np.array(json.load(open(pos[1]))['pts'])[:, :2]
    P = art_profile(np.asarray(Image.open(pos[0]).convert('RGB')).astype(np.float32), A)
    art = np.asarray(Image.open(pos[0]).convert('RGB')).astype(np.float32)
    render = float(argv[argv.index('--pupil-render') + 1]) if '--pupil-render' in argv else PUPIL_RENDER
    gain, shine, pupil = low_gain(art, A), glint(art, A), pupil_share(art, A, render)
    T = paint(np.asarray(Image.open(stock).convert('RGBA')).astype(np.float32), P, gain, shine, pupil)
    Image.fromarray(T.astype(np.uint8), 'RGBA').save(pos[2])
    Image.fromarray((255 * glint_map(shine)).astype(np.uint8), 'L').save(os.path.splitext(pos[2])[0] + GLINT_FILE)
    print('irispaint: pupil edge, middle, limbus:', P[[0, NR // 2, int(NR * 0.93)]].round().tolist())
    where = 'none' if shine is None else 'at (%.2f, %.2f), radius %.2f' % shine[:3]
    print('irispaint: lower half x%.2f, catchlight %s, pupil %.2f of the iris' % (gain, where, pupil))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
