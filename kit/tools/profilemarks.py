"""tools/profilemarks.py - a profile's named face points found from its outline (L1312), so a new person's side view
needs no hand marks: MediaPipe finds no face in a pure profile, and the fit (tools/facefit.py --side) and the tuner
(tools/facetune.py) need the nose tip, under the nose, the lips, the chin and the eye corner.

    python3 tools/profilemarks.py <side_cut.png> <out.json> --facing left|right [--sheet]

side_cut.png is the art's profile cut out (clear round the head), the face toward --facing. Writes out.json as
{"pts": {"4": [x, y], "2": ..., "0": ..., "13": ..., "17": ..., "152": ..., "33": ...}, "estimated": ["33"]} in the
picture's pixels, with MediaPipe's numbers: 4 nose tip, 2 under the nose, 0 the upper lip, 13 the lip line, 17 the
lower lip's foot, 152 the chin's foot (under it), 33 the eye corner. --sheet draws them on the picture (out.json's name, .png).
Flow: only the largest piece of the cut is kept, and the face ends at the neck (the narrowest row in the lower three
fifths); the front-most point of each row is the profile; it is smoothed over three rows; the nose tip is the front-
most row above the neck; from there the profile is walked feature by feature, each turn where it stops going back or
forward (a step of STEP_END pixels ends a run; closed lips flush in profile turn by about a pixel, so a profile with a
point off is walked again with each STEP_FINER step and the first with no point off is kept): under the nose, the upper
lip, the lip line, the lower lip, the fold under it, the chin. 152 is the first row past the chin where the outline
turns back faster than 45 degrees, searched 0.85 to 1.2 of the chin height that the lip line gives (SHARE). 2 is where
the nose's underside has gone 70% of the way back; 17 where the lower lip has gone a quarter of the way back to the
fold. 33 lies inside the outline: it is the back of the art's eye opening at mid height, found round a first guess from
the face's own proportions (EYE_BACK and EYE_UP of the nose tip to chin height, L1398); when no opening is found the
guess is kept and listed as estimated: give it a low weight. Measured on three hand-marked profiles (12-26): the outline
points within 6% of the nose-to-chin distance on two of them; on the third, small and with thin lips, the lips were off
by up to 11%. Each point is then held to the proportions of a face (SHARE): one further than SHARE_OFF from its share is
listed under "off", and so is 152 when nose tip to chin is outside HEAD_SHARE of crown to chin (a set squeezed whole
keeps its shares, L1425); the tool exits 3, so a beard or hair that misleads the outline asks for hand marks instead of
handing on wrong points. Exit 1 when the file is missing or no profile is found.

Works with: tools/facefit.py (--side "pts"), tools/facetune.py (side_marks.json), tools/facelike.py (--side-marks).
"""

import json
import os
import sys

import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import gaussian_filter, label, uniform_filter1d

SHARE = {
    '2': 0.15,
    '0': 0.36,
    '13': 0.48,
    '17': 0.62,
}
SHARE_OFF = 0.1
STEP_END = 1.5
STEP_FINER = (1.0, 0.75, 0.5)
FOOT_BACK, FOOT_RUN, FOOT_SLOPE = 0.4, 4, 0.34
MOUTH_BAND, MOUTH_DARK, MOUTH_REACH = 0.03, 0.82, 0.45
HEAD_SHARE = (0.19, 0.5)
EYE_BACK, EYE_UP = 0.62, 0.41


def profile(a, facing):
    """Each row's front-most point (larger = further forward) and the rows that hold the figure."""
    rows = np.nonzero(a.any(1))[0]
    f = np.full(a.shape[0], -1e9)
    for y in rows:
        xs = np.nonzero(a[y])[0]
        f[y] = xs.max() if facing == 'right' else -xs.min()
    fs = f.copy()
    fs[rows] = uniform_filter1d(f[rows], 3)
    return f, fs, rows


def foot(a, front, ym, y1, facing, D):
    """The chin's foot, MediaPipe's 152: under the chin where its underside has levelled out, never on its front curve
    (L1340). From the row where the outline turns back, each column behind the chin's front is read down to the
    underside; the foot is the first column whose underside falls less than FOOT_SLOPE a column over the next FOOT_RUN
    columns. The model's 152 sits there, under the chin: marked on the front curve, it drew the chin forward and left
    the jaw short."""
    bottom = []
    for k in range(int(FOOT_BACK * D)):
        x = int(front - k if facing == 'right' else -(front - k))
        if not 0 <= x < a.shape[1] or a[ym:y1, x].all():
            break
        col = a[ym:y1, x]
        bottom.append(ym + (int(np.argmin(col)) if col[0] else 0))
    for k in range(len(bottom) - FOOT_RUN):
        if bottom[k + FOOT_RUN] - bottom[k] <= FOOT_SLOPE * FOOT_RUN:
            x = front - k if facing == 'right' else -(front - k)
            return [float(x), float(bottom[k] - 1)]
    return [float(front if facing == 'right' else -front), float(ym)]


def walk(fs, y, y1, forward, step=STEP_END):
    """From row y, follows the profile while it keeps going forward (or back); returns the row where it turns."""
    best = y
    for yy in range(y + 1, y1):
        if (fs[yy] > fs[best]) if forward else (fs[yy] < fs[best]):
            best = yy
        elif abs(fs[yy] - fs[best]) > step:
            break
    return best


def find(path, facing):
    """The named points of the profile in the picture, or None when there is none; when a point is off, the walk is
    tried again with each finer STEP_FINER step and the first answer with no point off is kept."""
    pts = find_at(path, facing, STEP_END)
    for step in STEP_FINER:
        if not pts or not pts['off']:
            break
        finer = find_at(path, facing, step)
        if not finer['off']:
            pts = finer
    return pts


def find_at(path, facing, step):
    """The named points of the profile with runs ending at turns of step pixels, or None when there is none."""
    a = np.asarray(Image.open(path).convert('RGBA'))[..., 3] > 128
    if not a.any():
        return None
    lab, n = label(a)
    a = lab == 1 + int(np.argmax(np.bincount(lab.ravel())[1:]))
    f, fs, rows = profile(a, facing)
    y0, y1 = rows.min(), rows.max()
    width = a.sum(1)
    low = np.arange(y0 + int(0.4 * (y1 - y0)), y1)
    neck = int(low[np.argmin(width[low])]) if len(low) else y1
    y1 = min(y1, neck + int(0.1 * (y1 - y0)))
    band = np.arange(y0, max(y0 + 1, neck))
    yn = int(band[np.argmax(fs[band])])
    ysub = walk(fs, yn, y1, False, step)
    yup = walk(fs, ysub, y1, True, step)
    y13 = walk(fs, yup, y1, False, step)
    ylo = walk(fs, y13, y1, True, step)
    yfold = walk(fs, ylo, y1, False, step)
    ych = walk(fs, yfold, y1, True, step)
    y2 = next(y for y in range(yn, ysub + 1) if fs[y] <= fs[ysub] + 0.3 * (fs[yn] - fs[ysub]))
    y17 = next(y for y in range(ylo, yfold + 1) if fs[y] <= fs[ylo] - 0.25 * (fs[ylo] - fs[yfold]))
    guess = (y13 - yn) / SHARE['13']
    lo, hi = int(yn + 0.85 * guess), min(y1 - 2, int(yn + 1.2 * guess))
    ym = next((y for y in range(max(lo, ych), hi) if fs[y + 2] - fs[y] < -2), hi)
    P = {'4': yn, '2': y2, '0': yup, '13': y13, '17': y17, '152': ym}
    pts = {k: [float(f[y] if facing == 'right' else -f[y]), float(y)] for k, y in P.items()}
    D = pts['152'][1] - pts['4'][1]
    pts['152'] = foot(a, f[ym], ym, y1, facing, D)
    pts['off'] = [k for k, v in SHARE.items() if D <= 0 or abs((P[k] - yn) / D - v) > SHARE_OFF]
    crown = pts['152'][1] - y0
    if crown <= 0 or not HEAD_SHARE[0] <= D / crown <= HEAD_SHARE[1]:
        pts['off'].append('152')
    back = EYE_BACK * D * (1 if facing == 'left' else -1)
    pts['33'] = [pts['4'][0] + back, pts['4'][1] - EYE_UP * D]
    return pts


def eye_corner(path, pts, facing):
    """Moves 33 onto the art's own eye (L1398): the proportions' guess sat 1.5 to 8.8 mm low on three ladies and the
    fit, weighting it, set the model's side eye and brow low by as much. The side eye's opening (tools/facetune.py
    side_eye), looked for round the guess, gives its back edge at mid height. Returns the marks still estimated: none
    when the opening is found, ['33'] (the guess kept) when it is not."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import facetune

    box = facetune.side_eye(Image.open(path).convert('RGBA'), pts, facing)
    if box is None:
        return ['33']
    top, foot, _front, rear = box
    pts['33'] = [float(rear), float(0.5 * (top + foot))]
    return []


def mouth_corner(path, pts, facing):
    """The mouth's corner in profile (L1401): from the lip line (13) the dark line between the lips is followed back
    into the face, row by row, its darkest pixel within MOUTH_BAND of the nose tip to chin height kept while it is
    under MOUTH_DARK of the skin round the mouth; the corner is where it fades (more than a few columns with none), at
    most MOUTH_REACH back. Returns [x, y], or None when the outline has no lip line."""
    if not all(k in pts for k in ('13', '4', '152')):
        return None
    a = np.asarray(Image.open(path).convert('RGBA')).astype(float)
    inside = a[..., 3] > 128
    L = gaussian_filter(a[..., :3].mean(-1), 0.8)
    (x13, y13), D = pts['13'], pts['152'][1] - pts['4'][1]
    back = 1 if facing == 'left' else -1
    y0, y1 = int(y13 - 0.25 * D), int(y13 + 0.25 * D)
    xs = sorted((int(x13), int(x13 + back * 0.5 * D)))
    box = (slice(max(y0, 0), y1), slice(max(xs[0], 0), xs[1]))
    if not inside[box].any():
        return None
    skin = float(np.median(L[box][inside[box]]))
    band = int(MOUTH_BAND * D) + 1
    x, y, miss, last = x13 + back * 3, float(y13), 0, None
    while abs(x - x13) < MOUTH_REACH * D and band <= int(y) < a.shape[0] - band and 0 <= int(x) < a.shape[1]:
        col = L[int(y) - band : int(y) + band + 1, int(x)]
        j = int(np.argmin(col))
        if col[j] < MOUTH_DARK * skin and inside[int(y) - band + j, int(x)]:
            y, miss = 0.7 * y + 0.3 * (int(y) - band + j), 0
            last = [float(x), float(y)]
        else:
            miss += 1
            if miss > max(2, int(0.01 * D)):
                break
        x += back
    return last


def main(argv):
    """Reads the arguments, finds the points and writes them."""
    pos = [x for i, x in enumerate(argv) if not x.startswith('--') and (i == 0 or argv[i - 1] != '--facing')]
    if len(pos) != 2 or '--facing' not in argv:
        print('usage: profilemarks.py <side_cut.png> <out.json> --facing left|right [--sheet]')
        return 1
    facing = argv[argv.index('--facing') + 1]
    if not os.path.exists(pos[0]):
        print('profilemarks: no file %s' % pos[0])
        return 1
    pts = find(pos[0], facing)
    if not pts:
        print('profilemarks: %s has no figure (no clear ground round a profile)' % pos[0])
        return 1
    off = pts.pop('off')
    est = eye_corner(pos[0], pts, facing)
    out = {'pts': pts, 'estimated': est, 'off': off}
    mc = mouth_corner(pos[0], pts, facing)
    if mc:
        out['extra'] = {'61': mc}
    with open(pos[1], 'w', encoding='utf-8') as fo:
        json.dump(out, fo, indent=1)
    if '--sheet' in argv:
        im = Image.open(pos[0]).convert('RGBA')
        d = ImageDraw.Draw(im)
        for k, (x, y) in pts.items():
            d.ellipse([x - 3, y - 3, x + 3, y + 3], outline=(255, 0, 0, 255), width=2)
            d.text((x + 5, y - 6), k, fill=(255, 0, 0, 255))
        im.save(os.path.splitext(pos[1])[0] + '.png')
    print('profilemarks: %d points, nose tip to chin %.0f px' % (len(pts), pts['152'][1] - pts['4'][1]))
    if off:
        print("profilemarks: points %s sit outside a face's proportions: mark this profile by hand" % ', '.join(off))
        return 3
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
