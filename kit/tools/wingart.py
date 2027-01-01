"""tools/wingart.py - reads the nostril wing from a side view (L1505): the dark crease that runs from under the wing up
behind it, written as places behind and below the nose tip, in shares of the height from the eye corner to the chin.

    python3 tools/wingart.py <side.png> <side-marks.json> <wing.json>

A dark ridge filter at the crease's own width (SOFT) marks the nostril and the crease as one hooked patch behind the
tip. Its lowest place is the wing's foot; from there up, the darkest place of each row, near the row below's, is the
crease, until it fades or turns forward over the wing (the tip's groove, HOOK). It traced a crease on all six side
pictures of four faces it was tried on.
Flow: read the picture and its marks; filter; take the largest dark patch in the wing's box; follow the crease up.
Exits 2 and writes {"crease": []} when the art shows no such crease: nothing is then cut into the head.
Works with: rig/wingcut.py (cuts the shape), tools/facewing.py (runs both).
"""

import json
import sys

import numpy as np
from PIL import Image
from scipy.ndimage import binary_erosion, gaussian_filter, label, map_coordinates

SOFT = 0.011
BACK, DOWN = (0.05, 0.36), (-0.045, 0.2)
FLOOR, FAINT = 1.5, 0.8
STEP = 0.02
HOOK = 0.03
TALL = 0.05
GREY = (0.3, 0.59, 0.11)


def darkness(art, pts):
    """The crease filter round the tip, its rows and columns (behind the tip, in pixels) and the face's height."""
    a = np.asarray(art.convert('RGBA')).astype(float)
    h, (tx, ty) = pts['152'][1] - pts['33'][1], pts['4']
    f = 1 if pts['33'][0] > tx else -1
    x, y = np.arange(0, int(0.45 * h)), np.arange(int(-0.25 * h), int(0.25 * h))
    at = [np.add.outer(y, 0 * x) + ty, np.add.outer(0 * y, f * x) + tx]
    grey = map_coordinates(a[..., :3] @ GREY, at, order=1, mode='nearest')
    solid = binary_erosion(map_coordinates(a[..., 3], at, order=1) > 200, iterations=max(1, int(3 * SOFT * h)))
    dark = gaussian_filter(grey, 2.2 * SOFT * h) - gaussian_filter(grey, SOFT * h)
    dark[~solid | (x[None] < BACK[0] * h) | (x[None] > BACK[1] * h)] = 0
    dark[(y < DOWN[0] * h) | (y > DOWN[1] * h)] = 0
    return dark, x, y, h


def follow(dark, hook, x, y, h):
    """The crease from the hook's foot up: [[back, down], ...] in shares, and its darkness at each place."""
    rows = np.nonzero(hook.any(1))[0]
    low = rows[-1] - int(SOFT * h)
    at_x = int(np.argmax(np.where(hook[low], dark[low], 0)))
    out, depth = [], []
    for r in range(low, -1, -1):
        lo, hi = max(0, at_x - int(0.25 * STEP * h)), at_x + int(STEP * h) + 1
        k = lo + int(np.argmax(dark[r, lo:hi]))
        if dark[r, k] < FAINT or (out and max(o[0] for o in out) - x[k] / h > HOOK):
            break
        at_x = k
        out.append([x[k] / h, y[r] / h])
        depth.append(dark[r, k])
    return out, depth


def read(art, pts):
    """The crease from the wing's foot up, [[back, down], ...] in shares, and how dark it is in grey levels."""
    dark, x, y, h = darkness(art, pts)
    parts, n = label(dark > FLOOR)
    if not n:
        return [], 0.0
    hook = parts == 1 + int(np.argmax([dark[parts == i + 1].sum() for i in range(n)]))
    out, depth = follow(dark, hook, x, y, h)
    if len(out) < TALL * h:
        return [], 0.0
    c = np.array(out)
    c[:, 0] = gaussian_filter(c[:, 0], SOFT * h, mode='nearest')
    return c[:: max(1, len(c) // 24)].round(4).tolist(), float(np.median(depth))


def main(argv):
    """Writes the crease; exits 2 when there is none."""
    with open(argv[1], encoding='utf-8') as fi:
        pts = json.load(fi)['pts']
    crease, depth = read(Image.open(argv[0]), pts)
    with open(argv[2], 'w', encoding='utf-8') as fo:
        json.dump({'crease': crease, 'depth': round(depth, 2)}, fo)
    if not crease:
        print('wingart: no crease behind the nostril in this view')
        return 2
    c = np.array(crease)
    print(
        'wingart: crease back %.3f to %.3f, down %.3f to %.3f, %.1f grey levels dark'
        % (c[:, 0].min(), c[:, 0].max(), c[:, 1].min(), c[:, 1].max(), depth)
    )
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
