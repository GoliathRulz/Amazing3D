"""What sits on a head moves with the head: a horn, a crest or a helmet never slides when the ears turn (L1353).

A horn carved in one with the body stands between the ears, and skin shares are given by nearness. So the horn is given to
the ear bones beside it, and slides over a still head each time an ear flicks. The skin stays closed and nothing
stretches far, so no other check sees it.

    python tools/hornride.py <model.glb> [more.glb ...] [--most 0.5]
    python tools/hornride.py --self-test

It poses the skin at moments of every move and compares each point with where the head bone alone would put it:
  horn   the slim end of what stands highest between the ears; a round brow or a flat forelock is not judged
  worn   every loose piece held by the head and its ears, unless one ear alone holds most of it wholly, as it does an ear ring or
         an ear built as a shell of its own, whose root blends into the head;
         the edge of an eyelid goes with the skin around the eye and is not judged
A model with no head bone or no ear bones passes: its horn has no ear to follow.
Exit 0 pass, 1 when a horn or a worn piece moves more than --most millimetres, 2 when the file has no skin.

Flow: gather the skin, find the horn and the loose pieces, pose them at moments of each move, measure against the head.
Works with: hornseat.mjs (a horn built as its own part), haunchcheck.py and taildrag.py (read and pose a file)."""

import os
import sys

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from haunchcheck import Animal
from taildrag import posed, welded

EAR_L = 'ear.L'
EAR_R = 'ear.R'


MOST = 0.5
FRAMES = 13
LINE = 0.03
DOWN, SLIM = 0.03, 0.022
LONG = 0.07
WORN = 0.9
EYE = 0.04


def pieces(V, faces):
    """The number of the loose piece each point belongs to."""
    a, b = faces[:, [0, 1, 2]].ravel('F'), faces[:, [1, 2, 0]].ravel('F')
    return connected_components(coo_matrix((np.ones(len(a)), (a, b)), shape=(len(V),) * 2), directed=False)[1]


def skins(animal):
    """Every skinned part of the file as (material name, points, joint shares, triangles)."""
    J, out = animal.g.J, []
    for n in J['nodes']:
        for p in J['meshes'][n['mesh']]['primitives'] if 'mesh' in n and 'skin' in n else []:
            V, who, much = (animal.g.acc(p['attributes'][k]) for k in ('POSITION', 'JOINTS_0', 'WEIGHTS_0'))
            W = np.zeros((len(V), len(animal.names)))
            np.add.at(W, (np.arange(len(V))[:, None], who.astype(int)), much.astype(float))
            W /= np.maximum(W.sum(1, keepdims=True), 1e-9)
            faces = animal.g.acc(p['indices']).reshape(-1, 3).astype(int)
            name = J['materials'][p['material']].get('name', '') if 'material' in p else ''
            out.append((name, *welded(V.astype(float), W, faces)))
    return out


def horn(V, at, tall):
    """The points of the slim end of what stands highest between the ears; none when that is no horn."""
    mid, out = (at[EAR_L] + at[EAR_R]) / 2, at[EAR_L] - at[EAR_R]
    off = np.abs((V - mid) @ (out / np.linalg.norm(out)))
    line = np.nonzero((off < LINE * tall) & (V[:, 1] > mid[1]) & (V[:, 2] > at['head'][2]))[0]
    if not len(line):
        return line
    away = np.linalg.norm(V - at['head'], axis=1)
    tip = V[line[np.argmax(away[line])]]
    down = (at['head'] - tip) / np.linalg.norm(at['head'] - tip)
    along = (V - tip) @ down
    wide = np.linalg.norm(V - tip - along[:, None] * down, axis=1)
    ring = (np.abs(along - DOWN * tall) < 0.012 * tall) & (wide < 0.1 * tall)
    if not ring.any() or wide[ring].max() > SLIM * tall:
        return line[:0]
    return np.nonzero((along > -0.01 * tall) & (along < LONG * tall) & (wide < SLIM * tall))[0]


def ears_own(share):
    """True when a loose piece is an ear, or hangs from one: most of its points are held wholly by a single ear."""
    return bool(np.median(share, 0).max() > 0.98)


def slide(animal, V, W):
    """The furthest any of these points moves against the head bone: (millimetres, move)."""
    head, best = animal.names.index('head'), (0.0, '')
    bind = animal.g.acc(animal.skin['inverseBindMatrices']).reshape(-1, 4, 4).transpose(0, 2, 1)
    P = np.c_[V, np.ones(len(V))]
    for m in animal.g.J.get('animations', []):
        end = max(float(animal.g.acc(s['input']).max()) for s in m['samplers'])
        for t in np.linspace(0, end, FRAMES):
            S = posed(animal, m, t) @ bind
            far = np.einsum('nj,jab,nb->na', W, S, P) - P @ S[head].T
            best = max(best, (float(np.linalg.norm(far[:, :3], axis=1).max()) * 1000, m.get('name', '')))
    return best


def parts_on_head(animal):
    """The horn and the worn pieces of a file as (name, points, joint shares)."""
    at, names, out = animal.at, animal.names, []
    ears = [names.index(EAR_L), names.index(EAR_R)]
    held = [names.index('head'), *ears]
    eyes = [at[n] for n in names if n.startswith('eyeball')]
    all_ = skins(animal)
    tall = max(V[:, 1].max() for _, V, _, _ in all_)
    body = max(range(len(all_)), key=lambda k: len(all_[k][1]))
    for k, (name, V, W, faces) in enumerate(all_):
        piece = pieces(V, faces)
        main = np.bincount(piece).argmax() if k == body else -1
        spike = horn(V, at, tall)
        spike = spike[W[spike][:, held].sum(1) > 0.98]
        if len(spike):
            out.append((f'horn ({name})', V[spike], W[spike]))
        for p in np.unique(piece[W[:, ears].sum(1) > 1e-3]):
            on = np.nonzero(piece == p)[0]
            centre, wide = (V[on].min(0) + V[on].max(0)) / 2, np.ptp(V[on], 0).max()
            lid = wide < 0.1 * tall and any(np.linalg.norm(centre - e) < EYE * tall for e in eyes)
            if p == main or lid or ears_own(W[on][:, ears]):
                continue
            firm = on[W[on][:, held].sum(1) > 0.98]
            if len(firm) > WORN * len(on):
                out.append((f'worn piece ({name}, {len(on)} points)', V[firm], W[firm]))
    return out


def check(path, most):
    """Read one file and say whether what sits on its head moves with it."""
    name = os.path.basename(path)
    try:
        animal = Animal(path)
    except ValueError as e:
        print(f'{name}: not read, {e}')
        return 2
    if not {'head', EAR_L, EAR_R} <= set(animal.names):
        print(f'{name}: pass  no ear bones beside a head')
        return 0
    found = [(slide(animal, V, W), what) for what, V, W in parts_on_head(animal)]
    bad = [f'the {what} moves {mm:.1f} mm against the head in {move}' for (mm, move), what in found if mm > most]
    print(f'{name}: ' + ('FAIL ' + '; '.join(bad) if bad else f'pass  {len(found)} things on the head keep still'))
    return 1 if bad else 0


def self_test():
    """A slim cone between two ears is a horn and a round brow is not; loose pieces are told apart."""
    at = {'head': np.array([0, 1.0, 0.0]), EAR_L: np.array([0.08, 1.1, 0.05]), EAR_R: np.array([-0.08, 1.1, 0.05])}
    turn = np.linspace(0, 2 * np.pi, 24, endpoint=False)
    rise = np.linspace(0, 1, 40)
    ring = lambda r, y: np.c_[r * np.cos(turn), np.full(24, y), 0.1 + r * np.sin(turn)]
    cone = np.vstack([ring(0.03 * (1 - t), 1.12 + 0.3 * t) for t in rise])
    brow = np.vstack([ring(0.15 * np.sqrt(1 - t * t), 1.0 + 0.15 * t) for t in rise])
    if not (len(horn(cone, at, 1.4))):
        raise AssertionError('a cone between the ears is a horn')
    if len(horn(brow, at, 1.4)):
        raise AssertionError('a round brow is no horn')
    two = pieces(np.zeros((6, 3)), np.array([[0, 1, 2], [3, 4, 5]]))
    if not (two[0] == two[2] != two[3]):
        raise AssertionError('two loose pieces are told apart')
    root = np.linspace(0, 1, 5)
    ear = np.r_[np.c_[root, 0 * root], np.tile([1.0, 0.0], (20, 1))]
    if not (ears_own(ear)):
        raise AssertionError('an ear whose root blends into the head is an ear')
    if ears_own(np.tile([0.6, 0.0], (20, 1))):
        raise AssertionError('a horn that leans on an ear is no ear')
    print('hornride self-test: ok')
    return 0


def main(args):
    """Check every file named; the worst answer is the exit code."""
    if '--self-test' in args:
        return self_test()
    most = MOST
    if '--most' in args:
        k = args.index('--most')
        most = float(args[k + 1])
        args = args[:k] + args[k + 2 :]
    if not args:
        print(__doc__)
        return 2
    codes = [check(f, most) for f in args]
    return 1 if 1 in codes else max(codes)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
