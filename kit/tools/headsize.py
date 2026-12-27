"""tools/headsize.py - the head's size against the body, from a full-body picture: a face fitted to a close-up
has the close-up's shape at the base body's head size, and a head a few percent small or large reads wrong on the
whole figure (the head size check fails past 5%) (L1321).

    python3 tools/headsize.py <art_marks.json> <art.png> <model_marks.json> <model.png> <out.json>

art.png is the full-body front art (a clear or a plain ground) and model.png a full-body front render of the model at
rest with its hair left out (tools/facegate.py writes one laid on the art, laid-front.png); each marks file is
tools/mpmarks.py's points on that picture. The face is measured on both as its width (points 234 to 454) and its
height (10 to 152), each against the chin's height over the soles (the hair on top is no measure), the same way on
both, so the finder's own habits cancel. The scale that would match is shared out over MakeHuman's head-scale targets
(SCALE_PER, each target's scale at full weight), the same in every direction, so the face keeps its shape. Writes
out.json: {"scale", "off", "pass", "art", "model", "detail"}, detail being the targets to add to the spec's. Exit 0
within LIMIT, 3 past it, 2 on bad input.
Flow: each picture's soles found (its alpha, or the ground's colour), each face measured, the two compared, the scale
shared out over the targets.
Works with: tools/facegate.py (the render), tools/mpmarks.py (the points), tools/facemake.py (the spec's detail).
A head that already passed likeness is grown with tools/headgrow.py by the scale, never refitted (L1322).
"""

import json
import os
import sys

import numpy as np
from PIL import Image


SCALE_PER = {'vert': 0.166, 'horiz': 0.182, 'depth': 0.128}
KEEP = 0.01
LIMIT = 0.05
GROUND = 40


def sole_row(pic):
    """The lowest row of the figure in a full-body picture: its alpha, or its distance from the border's colour."""
    im = np.asarray(Image.open(pic).convert('RGBA')).astype(int)
    if (im[..., 3] < 128).mean() > 0.05:
        fg = im[..., 3] >= 128
    else:
        rgb = im[..., :3]
        border = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]])
        fg = np.abs(rgb - np.median(border, 0)).sum(-1) > GROUND
    rows = np.nonzero(fg.mean(1) > 0.002)[0]
    return float(rows.max())


def measure(pts, sole):
    """The face's width and height, each over the chin's height above the soles."""
    p = np.asarray(pts)[:, :2]
    up = abs(sole - p[152, 1])
    return {
        'width': float(np.linalg.norm(p[454] - p[234]) / up),
        'height': float(np.linalg.norm(p[152] - p[10]) / up),
    }


def main(argv):
    """Measures both, writes the scale and the targets."""
    if len(argv) != 5:
        print(__doc__)
        return 2
    for f in argv[:4]:
        if not os.path.exists(f):
            print('headsize: no file %s' % f)
            return 2
    art = measure(json.load(open(argv[0]))['pts'], sole_row(argv[1]))
    model = measure(json.load(open(argv[2]))['pts'], sole_row(argv[3]))
    scale = float(np.sqrt(art['width'] / model['width'] * art['height'] / model['height']))
    detail = {}
    if abs(scale - 1) > KEEP:
        way = 'incr' if scale > 1 else 'decr'
        for ax, per in SCALE_PER.items():
            detail['head/head-scale-%s-%s' % (ax, way)] = round(abs(scale - 1) / per, 3)
    off = {k: round(model[k] / art[k] - 1, 4) for k in art}
    rep = {
        'scale': round(scale, 4),
        'off': off,
        'pass': max(abs(v) for v in off.values()) <= LIMIT,
        'art': art,
        'model': model,
        'detail': detail,
    }
    with open(argv[4], 'w', encoding='utf-8') as fo:
        json.dump(rep, fo, indent=1)
    print(
        "headsize: face width %+.1f%%, height %+.1f%% of the art's (limit %d%%): %s; to match, %s"
        % (
            100 * off['width'],
            100 * off['height'],
            round(100 * LIMIT),
            'PASS' if rep['pass'] else 'FAIL',
            detail or 'nothing',
        )
    )
    return 0 if rep['pass'] else 3


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
