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
mean (the fibres), darkened toward the limbus (every real iris has a dark ring); the pupil stays near black.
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


def paint(E, P):
    """The stock texture E with each iris recoloured by the profile P, its fibres and a limbal ring kept."""
    T = E.copy()
    n = STOCK['size']
    ys, xs = np.mgrid[:n, :n]
    RP, RI = STOCK['pupil'], STOCK['limbus']
    L = E[..., :3].mean(2)
    for cx, cy in STOCK['centres']:
        d = np.hypot(xs - cx, ys - cy)
        m = (d > RP - 2) & (d < RI + 6)
        rr = 0.30 + (d[m] - RP) / (RI - RP) * 0.70
        k = np.clip((rr - 0.30) / 0.75 * (NR - 1), 0, NR - 1)
        k0 = np.floor(k).astype(int)
        k1 = np.minimum(k0 + 1, NR - 1)
        f = (k - k0)[:, None]
        col = P[k0] * (1 - f) + P[k1] * f
        db = np.clip(np.round(d).astype(int), 0, 200)
        sums, cnt = np.bincount(db[m], L[m], 201), np.bincount(db[m], None, 201)
        rel = np.clip(L[m] / np.maximum(sums[db[m]] / np.maximum(cnt[db[m]], 1), 1), 0.6, 1.5)[:, None]
        lim = 1 - 0.45 * np.clip((d[m] - (RI - 16)) / 16, 0, 1)[:, None]
        new = np.clip(col * (0.55 + 0.45 * rel) * lim, 0, 255)
        new[d[m] < RP + 1] = (12, 10, 10)
        a = (np.clip((d[m] - RP + 2) / 4, 0, 1) * np.clip((RI + 6 - d[m]) / 8, 0, 1))[:, None]
        T[m, :3] = a * new + (1 - a) * E[m, :3]
    return T


def main(argv):
    """Reads the arguments, paints the irises and writes the texture."""
    pos = [
        x for i, x in enumerate(argv) if not x.startswith('--') and (i == 0 or argv[i - 1] not in ('--data', '--eyes'))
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
    T = paint(np.asarray(Image.open(stock).convert('RGBA')).astype(np.float32), P)
    Image.fromarray(T.astype(np.uint8), 'RGBA').save(pos[2])
    print('irispaint: pupil edge, middle, limbus:', P[[0, NR // 2, int(NR * 0.93)]].round().tolist())
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
