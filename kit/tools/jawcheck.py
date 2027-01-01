"""tools/jawcheck.py - whether the jaw line seen from the front is one curve, scored against the art's own (L1464).

    python3 tools/jawcheck.py <art_marks.json> <art_seg.npz> <render_marks.json> <render_seg.npz> <out.json>

A head whose profile step lifted the skin beside the chin and not the chin's foot showed, from the front, a jaw line
that dropped to a notch on each side with the chin hanging below as a narrow knob, while its chin width and jaw line
parts rose: a width or a point fit cannot see a notch. The face's skin (tools/hairseg.py's face class, its holes
filled, tools/quartercheck.py face_mask) is read against the neck along rays from the face's middle line, ORIGIN
below the eye corners, each side from FIRST to LAST degrees below level, STEP apart: the first pixel off the face on
each ray is the jaw line there. The radii are smoothed over SMOOTH rays, and the dent is how far that line falls
inside the convex hull of itself and the rays' start, as a share of eye corner to chin height (h): a smooth jaw is
convex and its dent is about 0. Each side is read and the smaller kept, since the head is even and a real notch is
on both (a patch of cheek the segmenter calls not-face on one side does not fail the head). The score is 1 less
COST times the model's dent beyond the art's (in % of h): .87 for the notched head this was written for, .98 before.

Writes out.json: {"jaw curve": score, "dent": [model's, art's] in % of h}. Exit 0.

Flow: each picture's face mask, the jaw line along rays, its dent inside its hull, the score.
Works with: tools/hairseg.py and tools/mpmarks.py (the classes and points), tools/quartercheck.py (face_mask),
tools/facemake.py (the gate runs this on its front render).
"""

import json
import os
import sys

import numpy as np
from scipy.spatial import ConvexHull

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from quartercheck import face_mask

ORIGIN = 0.55
FIRST, LAST, STEP = 8, 88, 1
SMOOTH = 2
COST = 0.1
EYES, CHIN = (33, 263), 152


def jaw_dent(cat, P):
    """The smaller of the two sides' jaw line dents, as a % of eye corner to chin height."""
    mask = face_mask(np.squeeze(cat))
    eye = (P[EYES[0], :2] + P[EYES[1], :2]) / 2
    h = abs(P[CHIN, 1] - eye[1])
    o = np.array([eye[0], eye[1] + ORIGIN * h])
    return min(side_dent(mask, o, s, h) for s in (-1, 1))


def side_dent(mask, o, s, h):
    """One side's jaw line along the rays and how far it falls inside its convex hull (% of h)."""
    angles = np.radians(np.arange(FIRST, LAST + STEP, STEP))
    radii = np.array([reach(mask, o, np.array([s * np.cos(a), np.sin(a)])) for a in angles])
    k = np.ones(2 * SMOOTH + 1) / (2 * SMOOTH + 1)
    radii = np.convolve(np.pad(radii, SMOOTH, mode='edge'), k, 'valid')
    line = o + radii[:, None] * np.stack([s * np.cos(angles), np.sin(angles)], 1)
    hull = ConvexHull(np.vstack([line, o]))
    inside = -(line @ hull.equations[:, :2].T + hull.equations[:, 2])
    return float(inside.min(1).max() / h * 100)


def reach(mask, o, d):
    """How far along d from o the face mask goes before its first pixel off the face."""
    H, W = mask.shape
    for r in range(1, max(H, W)):
        x, y = (o + r * d).round().astype(int)
        if not (0 <= x < W and 0 <= y < H) or not mask[y, x]:
            return float(r)
    return float(max(H, W))


def main(argv):
    """Reads both pictures' points and classes and writes the jaw curve score."""
    am, aseg, rm, rseg, out = argv
    art = jaw_dent(np.load(aseg)['cat'], np.array(json.load(open(am))['pts'], float))
    mod = jaw_dent(np.load(rseg)['cat'], np.array(json.load(open(rm))['pts'], float))
    rep = {'jaw curve': round(max(0.0, 1 - COST * max(0.0, mod - art)), 3), 'dent': [round(mod, 3), round(art, 3)]}
    json.dump(rep, open(out, 'w'), indent=1)
    print('jawcheck: jaw curve %.3f (dent %.2f%% of h, the art %.2f%%)' % (rep['jaw curve'], mod, art))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
