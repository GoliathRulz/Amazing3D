"""Drops the loose bits a shape run leaves in the carve, so nothing floats when the model moves (L1193).

A shape run (TripoSG) leaves small loose pieces in a fitted carve: a sliver of a quill, a speck by a hand, a chip of
a hat brim. Painted and rigged, each floats beside the body. Every piece of the carve under `--min` points is dropped;
a part built on purpose as its own shell (a tail tube, a tuft) is bigger, or is kept with `--keep`.

  python tools/dropbits.py carve.obj [out.obj] [--min 60] [--keep "x,y,z,r;..."]

Flow: read the OBJ (y up, +z forward), join its faces into pieces, drop every piece under `--min` points whose middle
is not within r of a `--keep` point (kit frame: x, y forward negative, z up, metres), write the rest (in place when no
out.obj is given) and list what was dropped.

Works with: tools/outlinefit.py (writes the carve), tools/holefill.py (run before it), rig/paint.py (reads the carve),
tools/glbcheck.mjs S1133 (floating parts on the finished model).
"""

import sys

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

ARGS = sys.argv[1:]


def opt(key, default=None):
    """Return the value after the flag `key` on the command line, or `default` when it is absent."""
    return ARGS[ARGS.index(key) + 1] if key in ARGS else default


SRC = ARGS[0]
OUT = ARGS[1] if len(ARGS) > 1 and not ARGS[1].startswith('--') else SRC
MIN = int(opt('--min', 60))
KEEP = [[float(q) for q in s.split(',')] for s in opt('--keep', '').split(';') if s.strip()]


def read(path):
    """Return the points (N x 3) and the faces (lists of point indices) of an OBJ."""
    pts, faces = [], []
    for line in open(path):
        if line.startswith('v '):
            pts.append([float(t) for t in line.split()[1:4]])
        elif line.startswith('f '):
            faces.append([int(t.split('/')[0]) - 1 for t in line.split()[1:]])
    return np.array(pts), faces


def pieces(n, faces):
    """Return (piece count, piece label of every point, which points any face uses) for the joined faces."""
    rows = [f[i] for f in faces for i in range(len(f))]
    cols = [f[(i + 1) % len(f)] for f in faces for i in range(len(f))]
    k, lab = connected_components(coo_matrix((np.ones(len(rows)), (rows, cols)), shape=(n, n)), directed=False)
    used = np.zeros(n, bool)
    used[np.array(rows)] = True
    return k, lab, used


def kept(p):
    """True when OBJ point `p` lies inside a `--keep` sphere (given in the kit frame)."""
    q = np.array([p[0], -p[2], p[1]])
    return any(np.linalg.norm(q - np.array(s[:3])) < s[3] for s in KEEP)


def run():
    """Drop the loose bits of the carve and write it; print what went."""
    pts, faces = read(SRC)
    k, lab, used = pieces(len(pts), faces)
    sizes = np.bincount(lab, minlength=k)
    drop = np.array([sizes[i] < MIN and used[lab == i].any() and not kept(pts[lab == i].mean(0)) for i in range(k)])
    gone = drop[lab]
    if not gone.any():
        print('dropbits: %d pieces, none loose under %d points' % (k, MIN))
        return 0
    new = np.cumsum(~gone) - 1
    txt = ['v %.6f %.6f %.6f' % tuple(p) for p in pts[~gone]]
    txt += ['f ' + ' '.join(str(new[i] + 1) for i in f) for f in faces if not gone[f].any()]
    open(OUT, 'w').write('\n'.join(txt) + '\n')
    where = [
        '%d pts at %s' % (sizes[i], np.round(pts[lab == i].mean(0)[[0, 2, 1]] * [1, -1, 1], 3).tolist())
        for i in np.nonzero(drop)[0][:8]
    ]
    print('dropbits: %d loose pieces dropped (%d points): %s' % (drop.sum(), gone.sum(), ', '.join(where)))
    return 0


if __name__ == '__main__':
    sys.exit(run())
