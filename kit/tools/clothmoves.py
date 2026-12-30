"""Cloth in motion check: no skin comes through a worn piece in any move of a finished model (L1302).

tools/fitcheck.py reads a piece on a body at rest. A thigh that swings in a run or a rear can still push out through an
apron or a cloak that covers it well when the animal stands. This check poses the finished file by its own clips and
looks for skin that was hidden under cloth at rest and has come through it.

Usage: <Blender's python> tools/clothmoves.py <model.glb> [more.glb ...] [--frames 8]
       <Blender's python> tools/clothmoves.py --self-test
Exit 0 pass (also when nothing is worn), 1 fail, 2 the file has no skinned body or no moves.

What counts as skin through the cloth: a point covered at rest, with no cloth left outside it and the cloth's outer face
close behind it, in clear view of someone standing beside the model. Points already in view at rest, such as a chest in
an open coat, and tails, which hang outside the cloth, are left out. A fault is one patch of LIMIT or more. Clothes that are
part of the body mesh itself cannot be passed through and are not measured.
Flow: read the body and what it wears, find the covered points at rest, pose each clip and measure the largest patch.
Works with: tools/fitcheck.py (the same question at rest), tools/moveclash.py (parts through parts), tools/glbio.py.
"""

import copy
import os
import sys

import numpy as np

try:
    import bpy
except ImportError:
    sys.exit("clothmoves: run it with Blender's python (bpy)")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from glbio import GLB
from hindcheck import node_worlds

NOT_WORN = ('eye', 'lid', 'rim', 'shape_eye', 'horn')
REACH = 0.12
UNDER = 0.05
LIMIT = 250.0
FEW = 50
TAIL = 0.3
SIGHT = 3.0


def read(path):
    """Return the model, its largest skinned mesh and the skinned meshes worn over it."""
    g = GLB(path)
    parts = []
    for n in g.J['nodes']:
        if 'mesh' not in n or 'skin' not in n:
            continue
        s = g.J['skins'][n['skin']]
        inv = g.acc(s['inverseBindMatrices']).reshape(-1, 4, 4).transpose(0, 2, 1).astype(float)
        for p in g.J['meshes'][n['mesh']]['primitives']:
            a = p['attributes']
            points = g.acc(a['POSITION']).astype(float)
            parts.append(
                {
                    'name': n.get('name', ''),
                    'P': np.c_[points, np.ones(len(points))],
                    'T': g.acc(p['indices']).reshape(-1, 3).astype(int),
                    'jn': g.acc(a['JOINTS_0']).astype(int),
                    'W': g.acc(a['WEIGHTS_0']).astype(float),
                    'inv': inv,
                    'joints': s['joints'],
                }
            )
    if not parts:
        return g, None, []
    body = max(parts, key=lambda q: len(q['T']))
    return g, body, [q for q in parts if q is not body and not q['name'].startswith(NOT_WORN)]


def worlds(g, clip=None, t=0.0):
    """Return every node's world matrix at one moment of a clip, or at rest."""
    if clip is None:
        return node_worlds(g.J)
    J = {'nodes': copy.deepcopy(g.J['nodes'])}
    for c in clip['channels']:
        path, s = c['target']['path'], clip['samplers'][c['sampler']]
        keys, vals = g.acc(s['input'])[:, 0], g.acc(s['output']).astype(float)
        if path == 'weights' or len(vals) != len(keys):
            continue
        k = int(np.clip(np.searchsorted(keys, t) - 1, 0, max(len(keys) - 2, 0)))
        a, b = vals[k], vals[min(k + 1, len(vals) - 1)]
        gap = keys[min(k + 1, len(keys) - 1)] - keys[k]
        u = np.clip((t - keys[k]) / gap, 0, 1) if gap > 0 else 0.0
        if path == 'rotation' and a @ b < 0:
            b = -b
        v = a + (b - a) * u
        J['nodes'][c['target']['node']][path] = (v / np.linalg.norm(v) if path == 'rotation' else v).tolist()
    return node_worlds(J)


def posed(part, world):
    """Return a mesh's points where the bones put them."""
    K = np.array([world[j] @ part['inv'][i] for i, j in enumerate(part['joints'])])
    M = np.einsum('ij,ijkl->ikl', part['W'], K[part['jn']])
    return np.einsum('ikl,il->ik', M[:, :3], part['P'])


def normals(V, T):
    """Return each point's outward direction."""
    face = np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]])
    n = np.zeros_like(V)
    for k in range(3):
        np.add.at(n, T[:, k], face)
    return n / np.maximum(np.linalg.norm(n, axis=1), 1e-12)[:, None]


def tree(meshes):
    """Return one ray tree over several (points, triangles) pairs."""
    from mathutils.bvhtree import BVHTree

    P, T, base = [], [], 0
    for V, F in meshes:
        P.append(V)
        T.append(F + base)
        base += len(V)
    return BVHTree.FromPolygons(np.vstack(P).tolist(), np.vstack(T).tolist())


def in_view(p, d, trees):
    """Return whether someone standing beside the model has a clear line to a skin point."""
    from mathutils import Vector

    for a in np.arange(12) * np.pi / 6:
        for e in (0, 0.5):
            look = Vector((np.cos(a) * np.cos(e), np.sin(e), np.sin(a) * np.cos(e)))
            if look.dot(d) > 0.3 and all(t.ray_cast(p + d * 0.002, look, SIGHT)[0] is None for t in trees):
                return True
    return False


def covered(V, T, cloth):
    """Return which skin points lie under cloth and out of sight."""
    from mathutils import Vector

    N, over, both = normals(V, T), tree(cloth), tree([(V, T), *cloth])
    out = np.zeros(len(V), bool)
    for i in range(len(V)):
        p, d = Vector(V[i]), Vector(N[i])
        out[i] = over.ray_cast(p - d * 1e-4, d, REACH)[0] is not None and not in_view(p, d, [both])
    return out


def through(V, T, cloth, points):
    """Return which of these skin points have come out through the cloth, where someone can see them."""
    from mathutils import Vector

    N, over, skin = normals(V, T), tree(cloth), tree([(V, T)])
    out = np.zeros(len(V), bool)
    for i in points:
        p, d = Vector(V[i]), Vector(N[i])
        if over.ray_cast(p - d * 1e-4, d, REACH)[0] is not None:
            continue
        hit = over.ray_cast(p, -d, UNDER)
        out[i] = hit[0] is not None and hit[1].dot(d) > 0.3 and in_view(p, d, [over, skin])
    return out


def largest(out, T, area):
    """Return the size of the largest patch of these points that hang together, and which points it holds."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components

    if not out.any():
        return 0.0, out
    e = np.vstack([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]])
    e = e[out[e].all(1)]
    label = connected_components(coo_matrix((np.ones(len(e)), (e[:, 0], e[:, 1])), shape=(len(out),) * 2), False)[1]
    size = np.bincount(label[out], area[out])
    return float(size.max()), out & (label == size.argmax())


def point_areas(V, T):
    """Return the skin each point stands for, in square centimetres."""
    face = np.linalg.norm(np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]]), axis=1) / 2 * 1e4
    return np.bincount(T.ravel(), np.repeat(face / 3, 3), minlength=len(V))


def check(path, frames):
    """Print each move's largest patch of skin through the cloth and return the exit code."""
    g, body, worn = read(path)
    name = os.path.basename(path)
    if body is None or not g.J.get('animations'):
        print(f'clothmoves: {name}: does not apply, ' + ('no skinned body' if body is None else 'no moves'))
        return 2
    if not worn:
        print(f'clothmoves: {name}: pass (nothing worn)')
        return 0
    _, first, weld = np.unique(np.round(body['P'][:, :3], 5), axis=0, return_index=True, return_inverse=True)
    T = weld.reshape(-1)[body['T']]
    tail = [i for i, j in enumerate(body['joints']) if g.J['nodes'][j].get('name', '').startswith('tail')]
    on_tail = (body['W'] * np.isin(body['jn'], tail)).sum(1)[first] > TAIL

    def scene(world):
        """Return the welded skin and the cloth in one pose."""
        return posed(body, world)[first], [(posed(q, world), q['T']) for q in worn]

    V, cloth = scene(worlds(g))
    points = np.nonzero(covered(V, T, cloth) & ~on_tail)[0]
    area, bad = point_areas(V, T), 0
    for clip in g.J['animations']:
        end = max(float(g.acc(s['input'])[-1, 0]) for s in clip['samplers'])
        worst = (0.0, 0.0, '')
        for t in np.linspace(0, end, frames):
            V, cloth = scene(worlds(g, clip, t))
            size, patch = largest(through(V, T, cloth, points), T, area)
            if size > worst[0]:
                worst = (size, t, ' at ' + ', '.join(f'{x:.2f}' for x in V[patch].mean(0)))
        bad += worst[0] >= LIMIT
        word = 'FAIL' if worst[0] >= LIMIT else 'pass'
        print(f'  {clip.get("name", "?"):8} {word} largest patch {worst[0]:.0f} cm2 at {worst[1]:.2f} s{worst[2]}')
    few = ', too few to judge the cloth by' if len(points) < FEW else ''
    print(
        f'clothmoves: {name}:',
        f'FAIL, {bad} moves show skin' if bad else 'pass',
        f'({len(points)} covered points{few})',
    )
    return int(bad > 0)


def self_test():
    """A ball under a larger ball is covered; pushed out through one side, that side is one large patch."""
    a, b = np.meshgrid(np.linspace(0, np.pi, 25), np.linspace(0, 2 * np.pi, 49)[:-1], indexing='ij')
    ball = np.stack([np.sin(a) * np.cos(b), np.cos(a), np.sin(a) * np.sin(b)], -1).reshape(-1, 3)
    i = np.arange(24 * 48).reshape(24, 48)
    j = np.roll(i, -1, 1)
    T = np.vstack([np.stack([i, i + 48, j], -1).reshape(-1, 3), np.stack([j, i + 48, j + 48], -1).reshape(-1, 3)])
    T = T if (normals(ball, T) * ball).sum() > 0 else T[:, ::-1]
    skin, cloth = ball * 0.3, [(ball * 0.32, T)]
    hidden, bad = covered(skin, T, cloth), []
    if hidden.mean() < 0.95:
        bad.append(f'only {hidden.mean():.2f} of a covered ball reads as covered')
    points, area = np.nonzero(hidden)[0], point_areas(skin, T)
    if through(skin, T, cloth, points).any():
        bad.append('skin shows at rest')
    size, _ = largest(through(skin + [0.05, 0, 0], T, cloth, points), T, area)
    if size < LIMIT:
        bad.append(f'a ball pushed out of its cover shows only {size:.0f} cm2')
    print('clothmoves self-test:', 'FAIL ' + '; '.join(bad) if bad else 'pass')
    return bool(bad)


def main(argv):
    """Check each file named and return the worst exit code."""
    argv = [a for a in argv if a != '--']
    if '--self-test' in argv:
        return int(self_test())
    frames = int(argv.pop(argv.index('--frames') + 1)) if '--frames' in argv else 8
    files = [a for a in argv if not a.startswith('--')]
    if not files:
        print('usage: clothmoves.py <model.glb> [more.glb ...] [--frames 8] | --self-test')
        return 2
    codes = [check(f, frames) for f in files]
    return 1 if 1 in codes else max(codes)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
