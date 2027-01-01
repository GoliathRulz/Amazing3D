"""The skin of a face lies flat, never folded back on itself (L1358).

Adding fine triangles to a small face can snap two points onto one spot. The skin round the eyes, nose and mouth then
folds over itself in dozens of small flaps and looks torn close up, while the outline scores stay high and the skin
counts as whole.

    python tools/facefold.py <model.glb> [more.glb ...] [--most 0.05]
    python tools/facefold.py --self-test

Reads the skin within one and a half eye gaps of the point between two built eyes, and counts the edges where one
triangle is turned back over its neighbour although the skin round them lies flat. A lock of hair, a quill or a lid rim
turns back too, but the skin round it points many ways, so it is left out. Exit 0 when the folds are at most --most of
the face's triangles, 3 when a face has more, 2 when a file has no pair of built eyes to measure from.

Flow: find the two eyes and the skin, weld the face's points, find the turned edges, keep those on flat skin, count.
Works with: skinholes.py (holes, blind to folds), eyegate.py (the eyes themselves), fitcrease.py (folds a fit makes)."""

import argparse
import sys

import numpy as np
from glbio import GLB
from scipy.spatial import cKDTree

MOST = 0.05
REACH = 1.5
TURNED = -0.2
FLAT = 0.8
ROUND = 0.18
NOT_EYES = ('lid', 'brow', 'lash', 'socket')


def node_places(J):
    """Each node's place in the model as a 4 by 4 matrix, its parents' turns and sizes included."""
    above = {c: i for i, n in enumerate(J['nodes']) for c in n.get('children', [])}

    def own(n):
        """One node's own matrix, from its matrix or its move, turn and size."""
        if 'matrix' in n:
            return np.array(n['matrix'], float).reshape(4, 4).T
        x, y, z, w = n.get('rotation', (0, 0, 0, 1))
        turn = [
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
        ]
        m = np.eye(4)
        m[:3, :3] = np.array(turn) * np.array(n.get('scale', (1, 1, 1)))
        m[:3, 3] = n.get('translation', (0, 0, 0))
        return m

    def whole(i):
        """A node's matrix with every parent's in front of it."""
        m = own(J['nodes'][i])
        return whole(above[i]) @ m if i in above else m

    return [whole(i) for i in range(len(J['nodes']))]


def mesh_pieces(g, places):
    """Every indexed mesh piece: its lower-case name, its points placed in the model and its faces."""
    for i, n in enumerate(g.J['nodes']):
        if 'mesh' not in n:
            continue
        mesh = g.J['meshes'][n['mesh']]
        name = (n.get('name', '') + ' ' + mesh.get('name', '')).lower()
        for p in mesh['primitives']:
            if 'indices' not in p:
                continue
            points = g.acc(p['attributes']['POSITION']).astype(float)
            if 'skin' not in n:
                points = points @ places[i][:3, :3].T + places[i][:3, 3]
            yield name, points, p


def read_model(path):
    """The middle of every eyeball, and the biggest skin (the one named body when there is one): points and faces."""
    g = GLB(path)
    eyes, skins = [], []
    for name, points, p in mesh_pieces(g, node_places(g.J)):
        if 'eye' in name and not any(w in name for w in NOT_EYES):
            eyes.append((points.min(0) + points.max(0)) / 2)
        else:
            skins.append(('body' in name, len(points), points, g.acc(p['indices']).reshape(-1, 3).astype(int)))
    best = max(skins, key=lambda s: s[:2])
    return eyes, best[2], best[3]


def face_folds(points, faces, middle, gap):
    """How many triangles the face has, and where the edges lie that fold back on skin that is otherwise flat."""
    spot = np.unique(np.round(points / 1e-6).astype(np.int64), axis=0, return_inverse=True)[1].reshape(-1)
    v = np.zeros((spot.max() + 1, 3))
    v[spot] = points
    t = spot[faces]
    t = t[(t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 0] != t[:, 2])]
    t = t[np.linalg.norm(v[t].mean(1) - middle, axis=1) < REACH * gap]
    way = np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]])
    size = np.linalg.norm(way, axis=1)
    unit = way / np.maximum(size, 1e-15)[:, None]
    edge = np.sort(np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]), 1)
    owner = np.tile(np.arange(len(t)), 3)
    order = np.lexsort(edge.T)
    edge, owner = edge[order], owner[order]
    pair = np.flatnonzero((edge[1:] == edge[:-1]).all(1))
    pair = pair[(unit[owner[pair]] * unit[owner[pair + 1]]).sum(1) < TURNED]
    at = v[edge[pair]].mean(1)
    if not len(at):
        return len(t), at
    near = cKDTree(v[t].mean(1)).query_ball_point(at, ROUND * gap)
    alike = np.array([np.linalg.norm(way[k].sum(0)) / max(size[k].sum(), 1e-15) for k in near])
    return len(t), at[alike > FLAT]


def check(path, most):
    """Print one file's count and give its exit code."""
    eyes, points, faces = read_model(path)
    if len(eyes) != 2:
        print(f'facefold: {path}: {len(eyes)} built eyes, not two: not measured, look at the face up close')
        return 2
    total, at = face_folds(points, faces, (eyes[0] + eyes[1]) / 2, np.linalg.norm(eyes[0] - eyes[1]))
    share = len(at) / max(total, 1)
    bad = share > most
    where = f', thickest at {np.median(at, 0).round(3).tolist()}' if len(at) else ''
    print(f'facefold: {path}: {len(at)} folds on {total} triangles ({share:.3f}){where}:', 'FAIL' if bad else 'pass')
    return 3 if bad else 0


def self_test():
    """A gently domed face passes, also with a row of quills on it; the same face with points snapped over fails."""
    n = 60
    x, y = (k.ravel() for k in np.meshgrid(np.linspace(-1, 1, n), np.linspace(-1, 1, n)))
    face = np.c_[x, y, -0.2 * (x * x + y * y)]
    i = (np.arange(n - 1)[:, None] * n + np.arange(n - 1)).ravel()
    faces = np.vstack([np.c_[i, i + 1, i + n], np.c_[i + 1, i + n + 1, i + n]])
    inner = np.flatnonzero((abs(x) < 0.9) & (abs(y) < 0.9))
    torn, quills = face.copy(), face.copy()
    torn[inner[::7], 0] += 2.6 / n
    quills[inner[::9], 2] += 0.5
    share = []
    for points in (face, quills, torn):
        total, at = face_folds(points, faces, np.zeros(3), 0.6)
        share.append(len(at) / total)
    if share[0] or share[1] > MOST or share[2] <= MOST:
        raise AssertionError(share)
    print('facefold self-test: ok')
    return 0


def main():
    """Measure every file given; the worst exit code wins."""
    if '--self-test' in sys.argv:
        return self_test()
    ask = argparse.ArgumentParser()
    ask.add_argument('model', nargs='+')
    ask.add_argument('--most', type=float, default=MOST)
    a = ask.parse_args()
    return max(check(p, a.most) for p in a.model)


if __name__ == '__main__':
    sys.exit(main())
