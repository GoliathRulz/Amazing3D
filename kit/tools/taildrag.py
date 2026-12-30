"""A tail hangs from its root: no hind leg pulls the hair along in the walk or the run (L1350).

A drawing often shows the tail lying against the hind legs, and a shape made from it joins the two. While the animal
stands nothing shows. When it runs, the leg that swings forward pulls a sheet of skin out between itself and the tail.
The rump check cannot see it: this hair hangs well below the rump.

    python tools/taildrag.py <model.glb> [more.glb ...] [--most 0.035]
    python tools/taildrag.py --self-test

It reads two things from the file's own weights and moves, for the skin below the tail's root:
  tied   edges of the skin with the tail's hair at one end and a hind leg's skin at the other: a sound animal has none
  drawn  how much longer such an edge, or one of hair that holds any share of a leg, grows in the walk and the run, as a
         share of the animal's height
Exit 0 pass, 1 fail, 2 when the file has no tail, no hind legs or no walk or run to read.

Flow: weld the skin by place, name the edges between hair and leg, pose the skin at frames of each move, measure them.
Works with: haunchcheck.py (reads the file; the rump and the thigh), moveclash.py (parts that hit each other)."""

import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from haunchcheck import FRAMES, MOVES, Animal, spin, turned

MOST = 0.035
BELOW = 0.10
HAIR, LEG = 0.5, 0.4
SOME = 0.05


def edges_between(V, faces, tail, leg, top):
    """The skin's edges below a height: those with hair at one end and leg at the other, and all that hold some of each."""
    e = np.sort(np.vstack([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]]), 1)
    e = np.unique(e, axis=0)
    e = e[(V[e, 1] < top).all(1) & (e[:, 0] != e[:, 1])]
    a, b = e.T
    tied = ((tail[a] > HAIR) & (leg[b] > LEG)) | ((tail[b] > HAIR) & (leg[a] > LEG))
    some = (np.minimum(tail[a], tail[b]) > SOME) & (np.maximum(leg[a], leg[b]) > SOME)
    return e[tied], e[tied | some]


def welded(V, W, faces):
    """The same skin with points of one place made one, as a paint seam splits them."""
    _, first, one = np.unique(np.round(V / 1e-5).astype(np.int64), axis=0, return_index=True, return_inverse=True)
    return V[first], W[first], one.reshape(-1)[faces]


def posed(animal, move, at):
    """Every joint's place and turn in the world at one moment of a move, as 4 by 4 matrices."""
    J, held, moved = animal.g.J, {}, {}
    for c in move['channels']:
        s, node, path = move['samplers'][c['sampler']], c['target']['node'], c['target']['path']
        times, values = animal.g.acc(s['input'])[:, 0], animal.g.acc(s['output'])
        if path == 'rotation':
            held[node] = turned(times, values, at)
        elif path == 'translation':
            moved[node] = [np.interp(at, times, values[:, k]) for k in range(3)]
    done = {}

    def world(node):
        """One joint in the world: its own turn and place inside its parent's."""
        if node not in done:
            n, M = J['nodes'][node], np.eye(4)
            M[:3, :3] = spin(held.get(node, n.get('rotation', [0, 0, 0, 1]))) * np.asarray(n.get('scale', [1, 1, 1]))
            M[:3, 3] = moved.get(node, n.get('translation', [0, 0, 0]))
            done[node] = world(animal.up[node]) @ M if node in animal.up else M
        return done[node]

    return np.array([world(k) for k in animal.skin['joints']])


def growth(V, W, bind, frames, e):
    """The most any edge grows over the frames, in metres, with the edge and the frame: (metres, edge, frame)."""
    who = np.unique(e)
    P, S = np.c_[V[who], np.ones(len(who))], W[who]
    a, b = np.searchsorted(who, e).T
    still, best = np.linalg.norm(V[e[:, 0]] - V[e[:, 1]], axis=1), (0.0, 0, 0)
    for k, joints in enumerate(frames):
        Q = np.einsum('vj,jab,vb->va', S, joints @ bind, P)[:, :3]
        more = np.linalg.norm(Q[a] - Q[b], axis=1) - still
        i = int(more.argmax())
        best = max(best, (float(more[i]), i, k))
    return best


def check(path, most):
    """Read one file and say whether a leg pulls its tail."""
    name = os.path.basename(path)
    try:
        animal = Animal(path)
    except ValueError as e:
        print(f'{name}: not read, {e}')
        return 2
    is_tail = np.array([n.startswith('tail') for n in animal.names])
    is_leg = np.array([n.startswith('leg2') for n in animal.names])
    moves = [a for a in animal.g.J.get('animations', []) if a.get('name') in MOVES]
    if not is_tail.any() or not is_leg.any() or not moves:
        print(f'{name}: not read, it has no tail, no hind legs or no walk or run')
        return 2
    V, W = animal.body()
    V, W, faces = welded(V, W, animal.faces)
    tall, root = np.ptp(V[:, 1]), animal.at[animal.names[int(is_tail.argmax())]]
    tied, near = edges_between(V, faces, W[:, is_tail].sum(1), W[:, is_leg].sum(1), root[1] - BELOW * tall)
    far, told = 0.0, ''
    if len(near):
        bind = animal.g.acc(animal.skin['inverseBindMatrices']).reshape(-1, 4, 4).transpose(0, 2, 1)
        for m in moves:
            end = max(float(animal.g.acc(s['input']).max()) for s in m['samplers'])
            times = np.linspace(0, end, FRAMES, endpoint=False)
            grew, i, k = growth(V, W, bind, [posed(animal, m, t) for t in times], near)
            if grew / tall > far:
                spot = ', '.join(f'{x:.2f}' for x in V[near[i, 0]])
                far, told = grew / tall, f' ({1000 * grew:.0f} mm in the {m["name"]} at {times[k]:.2f} s, at [{spot}])'
    bad = len(tied) > 0 or far > most
    print(f'{name}: {"FAIL" if bad else "pass"}  tail tied to a leg by {len(tied)} edges; drawn out {far:.3f}{told}')
    if bad:
        print('  part the tail from the leg below its root, close both sides, and give the hair to the tail alone')
    return 1 if bad else 0


def self_test():
    """A strip from tail to leg is found and grows with the leg; the same strip held by the tail alone is sound."""
    V = np.array(
        [[0, 0.5, -0.4], [0, 0.4, -0.4], [0, 0.5, -0.3], [0, 0.4, -0.3], [0, 0.5, -0.2], [0, 0.4, -0.2]], float
    )
    faces = np.array([[0, 1, 2], [1, 3, 2], [2, 3, 4], [3, 5, 4]])
    leg = np.array([0, 0, 0, 0, 1, 1.0])
    tied, near = edges_between(V, faces, 1 - leg, leg, 0.9)
    if not (len(tied) == 3 and len(near) == 3):
        raise AssertionError('three edges join the hair to the leg')
    if len(edges_between(V, faces, 1 - leg, leg, 0.35)[0]):
        raise AssertionError('skin above the reading height is left out')
    if len(edges_between(V, faces, np.ones(6), np.zeros(6), 0.9)[1]):
        raise AssertionError('hair of the tail alone has nothing to pull')
    ahead = np.eye(4)
    ahead[2, 3] = 0.3
    still = np.array([np.eye(4), np.eye(4)])
    frames = [still, np.array([np.eye(4), ahead])]
    grew, _, k = growth(V, np.c_[1 - leg, leg], still, frames, near)
    if not (k == 1 and 0.25 < grew < 0.31):
        raise AssertionError('a leg 30 cm ahead draws the strip out by that much')
    soft = np.array([0, 0, 0.1, 0.1, 1, 1.0])
    if not (len(edges_between(V, faces, 1 - soft, soft, 0.9)[1]) >= 3):
        raise AssertionError('hair with a small share of a leg is measured')
    twice, _, joined = welded(np.r_[V, V[4:]], np.zeros((8, 1)), np.array([[6, 7, 3]]))
    if not (len(twice) == 6 and len(np.unique(joined)) == 3):
        raise AssertionError('points of one place are one')
    print('taildrag self-test: ok')
    return 0


def main(args):
    """Check every file named; the worst answer is the exit code."""
    if '--self-test' in args:
        return self_test()
    most = MOST
    if '--most' in args:
        k = args.index('--most')
        most, args = float(args[k + 1]), args[:k] + args[k + 2 :]
    if not args:
        print(__doc__)
        return 2
    codes = [check(f, most) for f in args]
    return 1 if 1 in codes else max(codes)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
