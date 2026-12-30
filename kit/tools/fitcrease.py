"""Fitting a model to its drawings leaves no new crease in its skin (L1336).

A fitting step that slides parts sideways can move one band of skin much further than the band beside it. The outline
scores rise, no hole opens, and yet a sharp shelf runs across a neck or two thighs fold into each other.

    python tools/fitcrease.py <before.glb> <after.glb> [--most 0.30]
    python tools/fitcrease.py --self-test

Give it the build from before the fit and the build after it, with the same triangles. It lists every group of edges
that the fit bent sharply, how long the group is as a share of the model's height, and where it lies. Exit 0 when none
is longer than --most, 3 when one is, 2 when the two files do not have the same triangles.

Flow: weld both skins alike, bend of every edge before and after, keep the edges the fit made sharp, group near ones.
Works with: quadstance.py (the sideways fit), bodylength.py (the reader), bodyfloor.py (the outline score, blind to this)."""

import argparse
import sys

import numpy as np
from bodylength import read_shape
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

MOST = 0.28
SHARP, ADDED = 40, 25
NEAR = 0.018


def welded(points, faces):
    """The faces on shared points, whatever seams the paint cut, and the first copy of each point."""
    _, first, same = np.unique(np.round(points / 1e-5).astype(np.int64), axis=0, return_index=True, return_inverse=True)
    f = same.ravel()[faces]
    whole = (f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 0] != f[:, 2])
    return first, f[whole]


def bends(points, faces, left, right):
    """The angle in degrees between the two faces at each shared edge."""
    n = np.cross(points[faces[:, 1]] - points[faces[:, 0]], points[faces[:, 2]] - points[faces[:, 0]])
    n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-12
    return np.degrees(np.arccos(np.clip((n[left] * n[right]).sum(1), -1, 1)))


def new_creases(before, after, faces):
    """Groups of edges the fit made sharp, longest first: (length over height, middle, size)."""
    first, faces = welded(before, faces)
    before, after = before[first], after[first]
    e = np.sort(faces[:, [[0, 1], [1, 2], [2, 0]]].reshape(-1, 2), 1)
    owner = np.repeat(np.arange(len(faces)), 3)
    order = np.lexsort((e[:, 1], e[:, 0]))
    e, owner = e[order], owner[order]
    k = np.nonzero((e[1:] == e[:-1]).all(1))[0]
    e, left, right = e[k], owner[k], owner[k + 1]
    old, new = bends(before, faces, left, right), bends(after, faces, left, right)
    e = e[(new - old > ADDED) & (new > SHARP)]
    if not len(e):
        return []
    tall = np.ptp(before[:, 1])
    middle, length = after[e].mean(1), np.linalg.norm(after[e[:, 0]] - after[e[:, 1]], axis=1) / tall
    pairs = cKDTree(middle).query_pairs(NEAR * tall, output_type='ndarray')
    links = coo_matrix((np.ones(len(pairs)), (pairs[:, 0], pairs[:, 1])), shape=(len(e),) * 2)
    group = connected_components(links, directed=False)[1]
    total = np.bincount(group, length)
    return [(float(total[g]), middle[group == g].mean(0), np.ptp(middle[group == g], 0)) for g in np.argsort(-total)]


def self_test():
    """A tube leaned gently passes; the same tube with its upper half widened in one step fails."""
    turn, high = np.meshgrid(np.linspace(0, 2 * np.pi, 48, endpoint=False), np.linspace(0, 2, 80))
    tube = np.c_[0.2 * np.cos(turn).ravel(), high.ravel(), 0.2 * np.sin(turn).ravel()]
    i = np.arange(79 * 48)
    j = i // 48 * 48 + (i + 1) % 48
    faces = np.vstack([np.c_[i, i + 48, j], np.c_[j, i + 48, j + 48]])
    lean, shelf = tube.copy(), tube.copy()
    lean[:, 0] += 0.09 * np.clip(tube[:, 1] - 0.5, 0, 1)
    shelf[:, [0, 2]] *= np.where(tube[:, 1] > 1, 1.6, 1)[:, None]
    good, bad = new_creases(tube, lean, faces), new_creases(tube, shelf, faces)
    if good:
        raise AssertionError(good)
    if not (bad and bad[0][0] > MOST and abs(bad[0][1][1] - 1) < 0.05):
        raise AssertionError(bad)
    print('fitcrease self-test: ok')


def main():
    """Compare the two builds and say where the fit folded the skin."""
    if '--self-test' in sys.argv:
        return self_test()
    ask = argparse.ArgumentParser()
    ask.add_argument('before')
    ask.add_argument('after')
    ask.add_argument('--most', type=float, default=MOST)
    a = ask.parse_args()
    (v, f), (w, g) = read_shape(a.before), read_shape(a.after)
    if len(v) != len(w) or f.shape != g.shape or (f != g).any():
        print('fitcrease: the two files do not have the same triangles; build both from one skin')
        return 2
    found = new_creases(v, w, f)
    for size, at, _ in found[:5]:
        print(f'  new crease {size:.2f} of the height, at {at.round(2).tolist()}')
    bad = bool(found) and found[0][0] > a.most
    print('fitcrease:', 'FAIL, the fit folded the skin' if bad else 'pass')
    return 3 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
