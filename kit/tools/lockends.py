"""A mane's locks end in points, never as a row of round fingers side by side (L1355).

A mane built from separate locks can come out as a hand laid on the neck: several slim ends of one thickness, round at
the tip, side by side at one height. Each is closed, smooth and inside the outline, so no other check sees it.

    python tools/lockends.py <original.glb> [more.glb ...]
    python tools/lockends.py --self-test

A free end that hangs down is a finger when it is slim, nearly round across, and about as wide just above its tip as
further up. One such end is a wisp, and two are a parting; three or more side by side at one height fail.
Fix: widen the locks until they merge, let each narrow to its tip, or end them behind what is worn over them.
Judge the finest size: a thinned one has too few points at a tip to tell round from pointed.
Exit 0 pass, 1 when a model has such a row, 2 when the file has no skinned body.

Flow: weld the body's skin, walk along it from the trunk to find the free ends, measure each across at two places, then
look for three round ones side by side.
Works with: haunchcheck.py (reads the file), hornride.py (its skinned parts), tipcheck.py (the opposite fault, a point
the art does not draw)."""

import os
import sys

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import dijkstra

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from haunchcheck import Animal
from hornride import skins

TIP, UP = (0.010, 0.022), (0.034, 0.046)
REACH, FREE = 0.05, 0.012
SLIM = 0.03
STRAIGHT = 0.72
ROUND = 0.5
DOWN = 0.5
LOW = 0.3
ASIDE, LEVEL = 0.2, 0.1
ROW = 3


def weld(V, F):
    """The skin with points at one place joined, so a paint seam is no edge."""
    V, one = np.unique(np.round(V, 5), axis=0, return_inverse=True)
    return V, one.ravel()[F]


def ways(V, F):
    """The skin as a net of ways between neighbouring points, each as long as its edge."""
    e = np.unique(np.sort(np.vstack([F[:, :2], F[:, 1:], F[:, [0, 2]]]), 1), axis=0)
    e = e[e[:, 0] != e[:, 1]]
    long = np.linalg.norm(V[e[:, 0]] - V[e[:, 1]], axis=1)
    both = (np.r_[long, long], (np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]]))
    return coo_matrix(both, shape=(len(V),) * 2).tocsr()


def furthest(V, net, tall):
    """The points no neighbour of which lies further from the trunk, with every point's way from it."""
    trunk = np.argmin(np.linalg.norm(V - [0, V[:, 1].min() + 0.62 * tall, V[:, 2].mean()], axis=1))
    way = dijkstra(net, indices=trunk)
    way[~np.isfinite(way)] = -1
    held = np.nonzero(np.diff(net.indptr) > 0)[0]
    most = np.maximum.reduceat(way[net.indices], net.indptr[held])
    return held[(way[held] > most) & (way[held] > 0)], way


def across(P, axis):
    """The width and the thickness of some skin points, square to an axis."""
    Q = P - P.mean(0)
    Q = Q - (Q @ axis)[:, None] * axis
    turned = Q @ np.linalg.svd(Q, full_matrices=False)[2].T
    return np.sort(np.ptp(turned, axis=0))[:0:-1]


def finger(V, net, way, tip, tall):
    """True when the free end at this tip hangs, is slim, round across and does not narrow to a point."""
    walk = dijkstra(net, indices=tip, limit=REACH * tall)
    near = np.nonzero(np.isfinite(walk))[0]
    if way[near].max() > way[tip] or V[tip, 1] - V[:, 1].min() < LOW * tall:
        return False
    low, high = (V[near[(walk[near] >= a * tall) & (walk[near] < b * tall)]] for a, b in (TIP, UP))
    if min(len(low), len(high)) < 6:
        return False
    axis = low.mean(0) - high.mean(0)
    free = np.linalg.norm(axis)
    if free < FREE * tall or -axis[1] < DOWN * free:
        return False
    (wide, thick), (above, _) = across(low, axis / free), across(high, axis / free)
    return bool(above < SLIM * tall and wide > STRAIGHT * above and thick > ROUND * wide)


def row(ends, tall):
    """The most round ends that hang side by side at one height."""
    best = []
    for p in ends:
        off = np.abs(ends - p) / tall
        beside = ends[(np.hypot(off[:, 0], off[:, 2]) < ASIDE) & (off[:, 1] < LEVEL)]
        best = beside if len(beside) > len(best) else best
    return best


def fingers(V, F):
    """The longest row of round ends on a skin, as places in metres."""
    V, F = weld(V, F)
    tall, net = np.ptp(V[:, 1]), ways(V, F)
    tips, way = furthest(V, net, tall)
    ends = [V[t] for t in tips if finger(V, net, way, t, tall)]
    return row(np.array(ends), tall) if ends else []


def judge(path):
    """Print one file's answer. True when it passes, None when it has no skinned body."""
    parts = [(n, V, F) for n, V, _, F in skins(Animal(path))]
    if not parts:
        print(f'{path}: no skinned body')
        return None
    named = [p for p in parts if 'body' in p[0].lower()] or [max(parts, key=lambda p: len(p[1]))]
    found = max((fingers(np.asarray(V, float), np.asarray(F).reshape(-1, 3)) for _, V, F in named), key=len)
    if len(found) < ROW:
        print(f'{path}: pass, {len(found)} round ends side by side')
        return True
    where = ', '.join(str(p.round(2).tolist()) for p in found)
    print(f'{path}: FAIL (L1355): {len(found)} round ends side by side like fingers, at {where}: merge or point them')
    return False


def tube(at, end):
    """A closed lock that hangs from a place and is this wide at its end against its root."""
    turn, down = np.linspace(0, 2 * np.pi, 16, endpoint=False), np.linspace(0, 1, 40)
    wide = 0.016 * (1 + (end - 1) * down) * np.sqrt(np.clip(1 - np.clip((down - 0.94) / 0.06, 0, 1) ** 2, 0.02, 1))
    ring = np.stack([np.cos(turn), 0 * turn, np.sin(turn)], 1)
    V = np.concatenate([np.array(at) + [0, -0.3 * d, 0] + ring * w for d, w in zip(down, wide, strict=True)])
    i, j = (k.ravel() for k in np.meshgrid(np.arange(39), np.arange(16), indexing='ij'))
    a, b = i * 16 + j, i * 16 + (j + 1) % 16
    V, k = np.vstack([V, np.array(at) + [0, -0.302, 0]]), np.arange(16)
    last = np.c_[39 * 16 + k, 39 * 16 + (k + 1) % 16, 0 * k + 40 * 16]
    return V, np.vstack([np.c_[a, b, a + 16], np.c_[b, b + 16, a + 16], last])


def neck(ends, gap=0.09):
    """A plain standing block, two metres tall, with one lock for each named end width."""
    V = [np.array([[x, y, z] for x in (-0.1, 0.1) for y in (0, 2) for z in (-0.5, 0.5)] + [[0, 1.24, 0]], float)]
    F = [np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6], [2, 3, 8]])]
    for k, end in enumerate(ends):
        v, f = tube([0.3, 1.5, (k - (len(ends) - 1) / 2) * gap], end)
        at = sum(len(p) for p in V)
        V, F = [*V, v], [*F, f + at, [[3, at, at + 1]]]
    return np.vstack(V), np.vstack(F)


def self_test():
    """Three fingers in a row fail; pointed locks, a pair, and ends far apart pass."""
    cases = [((1, 1, 1), 0.09, 3), ((0.2, 0.2, 0.2), 0.09, 0), ((1, 1), 0.09, 2), ((1, 1, 1), 0.45, 1)]
    for ends, gap, want in cases:
        got = len(fingers(*neck(ends, gap)))
        if got != want:
            sys.exit(f'lockends self-test: {ends} at {gap} m gave {got} side by side, not {want}')
    print('lockends self-test: ok')


def main(args):
    """Judge every named file and return the exit code."""
    if '--self-test' in args:
        self_test()
        return 0
    if not args:
        print(__doc__)
        return 2
    said = [judge(p) for p in args]
    return 2 if None in said else int(False in said)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
