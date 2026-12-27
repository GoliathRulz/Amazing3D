"""An animal is as long as its side drawing shows it (L1335).

A shape made from pictures can come out longer, nose to tail, than the drawing at the same height. The outline scores
still look fair, but whatever is placed by the drawing lands beside its spot: an eye ends up off the painted eye.

    python tools/bodylength.py <model.glb> --side side.png [--faces left|right] [--by 0.02]
    python tools/bodylength.py --self-test

Prints how long the model is against the drawing and what to multiply every depth (z) by, before the first full build:
points, joints, eyes and worn parts alike. Exit 0 within --by (2%), 3 when it is off by more, 2 on bad input. --faces is
the way the nose points in the drawing. Measure an animal whose tail and head stand as drawn; for another pose use
drawnpose.py first.

Flow: draw the model's side outline at many lengths, score each against the drawing, take the best.
Works with: flatfit.py (outline and score), quadstance.py (the sideways fit, run after this one)."""

import argparse
import sys

import numpy as np
from flatfit import Drawing, outline
from glbio import GLB

COARSE, FINE = np.arange(0.80, 1.201, 0.01), np.arange(-0.01, 0.0101, 0.002)


def read_shape(path):
    """Every triangle of a glb whose nodes hold no moves of their own: points and faces, skinned or plain."""
    g, points, faces, seen = GLB(path), [], [], 0
    for m in g.J['meshes']:
        for p in m['primitives']:
            v = g.acc(p['attributes']['POSITION']).astype(float)
            f = g.acc(p['indices']).reshape(-1, 3).astype(int) if 'indices' in p else np.arange(len(v)).reshape(-1, 3)
            points.append(v)
            faces.append(f + seen)
            seen += len(v)
    return np.vstack(points), np.vstack(faces)


def best_length(points, faces, art, faces_left=True):
    """The share of its present length at which the model's side outline meets the drawing best, with both scores."""
    across = -points[:, 2] if faces_left else points[:, 2]
    wound = faces if faces_left else faces[:, ::-1]

    def shape(k):
        """The side outline at k times the length."""
        return outline(across * k, points[:, 1], wound, art.width)

    def close(k):
        """The score, and the shared area with it: the score alone is full marks for every length within its 2%."""
        m = shape(k)
        return art.score(m) + art.cover(m)

    k = max(COARSE, key=close)
    k = max(k + FINE, key=close)
    return round(float(k), 3), round(art.score(shape(1.0)), 3), round(art.score(shape(k)), 3)


def self_test():
    """A box animal stretched by 6% must be told to shrink by the same, and the true one left as it is."""
    from PIL import Image
    from quadstance import box

    points, faces = [], []
    for x, y, z in (
        ((-0.2, 0.2), (0.8, 1.4), (-0.8, 0.7)),
        ((-0.1, 0.1), (1.2, 2.0), (0.5, 0.9)),
        ((-0.2, 0.2), (0, 0.9), (0.4, 0.6)),
        ((-0.2, 0.2), (0, 0.9), (-0.7, -0.5)),
    ):
        p, f = box(x, y, z)
        faces.append(f + 8 * len(points))
        points.append(p)
    points, faces = np.vstack(points), np.vstack(faces)
    m = outline(-points[:, 2], points[:, 1], faces, 900)
    import os
    import tempfile

    with tempfile.TemporaryDirectory() as d:
        f = os.path.join(d, 'side.png')
        Image.fromarray(np.dstack([np.zeros(m.shape + (3,), np.uint8), m.astype(np.uint8) * 255])).save(f)
        art = Drawing(f)
    long = points * [1, 1, 1.06]
    k, was, now = best_length(long, faces, art)
    same = best_length(points, faces, art)[0]
    turned = best_length(long * [1, 1, -1], faces[:, ::-1], art, faces_left=False)[0]
    ok = abs(k * 1.06 - 1) < 0.006 and now >= was and abs(same - 1) < 0.006 and abs(turned * 1.06 - 1) < 0.006
    print('bodylength: self-test %s (%s, %s, %s)' % ('pass' if ok else 'FAIL', k, same, turned))
    return 0 if ok else 1


def main():
    """Read the command line, measure, and say what to do."""
    if '--self-test' in sys.argv:
        return self_test()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('model')
    ap.add_argument('--side', required=True)
    ap.add_argument('--faces', choices=('left', 'right'), default='left')
    ap.add_argument('--by', type=float, default=0.02)
    a = ap.parse_args()
    k, was, now = best_length(*read_shape(a.model), Drawing(a.side), a.faces == 'left')
    off = abs(k - 1) > a.by
    print('bodylength: %s, side %.3f as it is, %.3f at %.3f times its length' % ('OFF' if off else 'ok', was, now, k))
    if off:
        print('bodylength: multiply every z by %.3f: points, joints, eyes and worn parts, before the next build' % k)
    return 3 if off else 0


if __name__ == '__main__':
    sys.exit(main())
