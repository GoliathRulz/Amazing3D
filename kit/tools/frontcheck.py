"""tools/frontcheck.py - a built face's front likeness against its art (L1313): the art and a front render of the model
cut to the same square, placed and scaled by the irises, then measured by tools/facelike.py with the face points, the
skin only, and the art's hair left out.

    python3 tools/frontcheck.py <art.png> <art_marks.json> <render.png> <render_marks.json> <out_dir>
        [--hairseg seg.npz] [--despill] [--bar 0.8]

art_marks.json and render_marks.json are tools/mpmarks.py's 478 points on each picture; seg.npz is tools/hairseg.py's
masks of the art (its "hair" is left out of the score). --despill takes a green ground's spill off the art's skin
before the score (a green-screen sheet leaves the face's edge green). The render is a front view of the built head
(rig/tunerender.py with yaw 0 renders one with the tuned dials).
Flow: each picture is scaled so its iris centres (points 468 and 473) lie IRIS_SPAN of SIZE apart, and cut to a SIZE
square with the irises' middle at the middle across and EYE_ROW down; the points move with it. The box for the score is
the art's face oval from just above the brows to the chin. Writes out_dir/art.png, render.png, hair.png, the moved
points (art.json, render.json) and facelike's own files under out_dir/facelike; prints facelike's lines and exits
with its code (0 pass, 1 fail). Exit 2 when a file is missing or a picture has no iris points.

Works with: tools/mpmarks.py (the points), tools/hairseg.py (the hair), tools/facelike.py (the score),
rig/tunerender.py (the render).
"""

import json
import os
import subprocess
import sys

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter

SIZE = 600
IRIS_SPAN, EYE_ROW = 0.26, 0.40
OVAL = [10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288, 397, 365, 379, 378, 400, 377, 152, 148, 176, 149]
OVAL += [150, 136, 172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109]
BROWS, CHIN = (105, 334), 152
HAIR_CUT, HAIR_SOFT = 0.25, 3


def place(marks):
    """The scale and the top left corner that put a picture's irises where the square wants them, and its points."""
    P = np.array(json.load(open(marks))['pts'], dtype=float)
    if len(P) < 474:
        return None
    a, b = P[468, :2], P[473, :2]
    s = SIZE * IRIS_SPAN / max(np.linalg.norm(b - a), 1e-6)
    m = (a + b) / 2
    return s, (m[0] * s - SIZE / 2, m[1] * s - SIZE * EYE_ROW), P


def cut(im, s, corner, resample=Image.LANCZOS):
    """The picture scaled by s and cut to the square at the corner."""
    im = im.resize((max(1, int(im.size[0] * s)), max(1, int(im.size[1] * s))), resample)
    x0, y0 = int(corner[0]), int(corner[1])
    return im.crop((x0, y0, x0 + SIZE, y0 + SIZE))


def moved(P, s, corner):
    """The points in the square's pixels."""
    Q = P.copy()
    Q[:, 0] = P[:, 0] * s - int(corner[0])
    Q[:, 1] = P[:, 1] * s - int(corner[1])
    Q[:, 2:] = P[:, 2:] * s
    return Q


def despill(im):
    """Takes a green ground's spill off a picture: green held to no more than red and blue suggest for skin."""
    a = np.asarray(im.convert('RGB')).astype(np.float32)
    R, G, B = a[..., 0], a[..., 1], a[..., 2]
    a[..., 1] = np.minimum(G, np.maximum(B + 0.45 * (R - B) + 6, np.minimum(R, B)))
    return Image.fromarray(a.clip(0, 255).astype(np.uint8))


def main(argv):
    """Reads the arguments, cuts both faces to the square and runs the score."""
    pos = [
        x
        for i, x in enumerate(argv)
        if not x.startswith('--') and (i == 0 or argv[i - 1] not in ('--hairseg', '--bar'))
    ]
    if len(pos) != 5:
        print(
            'usage: frontcheck.py <art.png> <art_marks.json> <render.png> <render_marks.json> <out_dir> '
            '[--hairseg seg.npz] [--despill] [--bar 0.8]'
        )
        return 2
    art, artj, ren, renj, out = pos
    seg = argv[argv.index('--hairseg') + 1] if '--hairseg' in argv else None
    for f in [art, artj, ren, renj] + ([seg] if seg else []):
        if not os.path.exists(f):
            print('frontcheck: no file %s' % f)
            return 2
    A, R = place(artj), place(renj)
    if not A or not R:
        print('frontcheck: a marks file has no iris points (468, 473)')
        return 2
    os.makedirs(out, exist_ok=True)
    ai = cut(Image.open(art).convert('RGB'), A[0], A[1])
    if '--despill' in argv:
        ai = despill(ai)
    ai.save(os.path.join(out, 'art.png'))
    cut(Image.open(ren).convert('RGB'), R[0], R[1]).save(os.path.join(out, 'render.png'))
    QA, QR = moved(A[2], A[0], A[1]), moved(R[2], R[0], R[1])
    for name, Q in (('art', QA), ('render', QR)):
        with open(os.path.join(out, name + '.json'), 'w', encoding='utf-8') as fo:
            json.dump({'pts': Q.tolist()}, fo)
    cmd = [sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'facelike.py')]
    cmd += [os.path.join(out, 'art.png'), os.path.join(out, 'render.png'), os.path.join(out, 'facelike')]
    if seg:
        h = np.squeeze(np.load(seg)['hair'])
        m = gaussian_filter((h > HAIR_CUT).astype(np.float32), HAIR_SOFT) > 0.05
        cut(Image.fromarray((m * 255).astype(np.uint8)), A[0], A[1], Image.NEAREST).save(os.path.join(out, 'hair.png'))
        cmd += ['--ignore', os.path.join(out, 'hair.png')]
    y0 = min(QA[BROWS[0], 1], QA[BROWS[1], 1]) - 10
    box = (QA[OVAL, 0].min() / SIZE, y0 / SIZE, QA[OVAL, 0].max() / SIZE, QA[CHIN, 1] / SIZE)
    cmd += [
        '--box',
        '%.3f,%.3f,%.3f,%.3f' % box,
        '--skin-only',
        '--bar',
        argv[argv.index('--bar') + 1] if '--bar' in argv else '0.8',
    ]
    cmd += ['--marks', os.path.join(out, 'art.json') + ',' + os.path.join(out, 'render.json')]
    p = subprocess.run(cmd, capture_output=True, text=True)
    print((p.stdout + p.stderr).strip())
    return p.returncode


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
