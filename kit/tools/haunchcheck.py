"""A running animal's rump goes with its thigh and is not left hanging over it (L1337).

A back leg can be sound while the animal stands and still go wrong when it runs. The leg solver lifts a foot by turning
a short thigh almost level, the skin round the hip cannot follow that far, and the rump stays behind as a hard shell
over the leg. Nothing stretches, so no stretch check sees it, and a check of the standing leg cannot.

    python tools/haunchcheck.py <model.glb> [more.glb ...] [--most 74] [--tail 0.15]
    python tools/haunchcheck.py --self-test

It reads three things from the file's own joints, moves and weights, for each hind leg:
  swing  the furthest the thigh turns from its standing place, against the hips, in the walk and the run
  blend  how far up the haunch the skin takes to go from the leg's to the body's, as a share of the height (told only)
  tail   how much of the rump's skin, ahead of the open gap to the hanging tail, is held by the tail's bones; hair that
         comes loose from the body once the dock is taken out is not rump (L1343)
Exit 0 pass, 1 fail, 2 when the file has no hind legs named leg2_1 or no walk or run to read.

A bird has no front legs (leg1_1) and is not read: its short leg turns far without a rump to leave behind.
Flow: read joints and moves, turn the joints at frames of each move, compare; then find the gap behind the rump by height.
Works with: hindcheck.py (the standing leg), bodylength.py (names of joints), moveclash.py (parts that hit each other)."""

import os
import sys

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from glbio import GLB

HIND_THIGH = 'leg2_1.'


MOST = 74
TAIL = 0.15
DOCK = 0.11
FRAMES = 24
MOVES = ('walk', 'run')


def spin(q):
    """The turn a quaternion stands for, as a matrix."""
    x, y, z, w = np.asarray(q, float) / np.linalg.norm(q)
    return np.array(
        [
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
        ]
    )


def turned(times, turns, at):
    """The turn a move holds at one moment, between its two nearest keys."""
    k = int(np.clip(np.searchsorted(times, at) - 1, 0, max(len(times) - 2, 0)))
    if len(times) == 1:
        return turns[0]
    f = np.clip((at - times[k]) / max(times[k + 1] - times[k], 1e-9), 0, 1)
    near = turns[k + 1] if turns[k] @ turns[k + 1] >= 0 else -turns[k + 1]
    return turns[k] * (1 - f) + near * f


class Animal:
    """The joints, moves and largest skin of one file."""

    def __init__(self, path):
        """Read the file's joints, moves and skin once."""
        self.g = GLB(path)
        J = self.g.J
        if not J.get('skins'):
            raise ValueError('no skin')
        self.skin = J['skins'][0]
        self.names = [J['nodes'][k].get('name', '') for k in self.skin['joints']]
        self.up = {c: k for k, n in enumerate(J['nodes']) for c in n.get('children', [])}
        bind = self.g.acc(self.skin['inverseBindMatrices']).reshape(-1, 4, 4).transpose(0, 2, 1)
        self.at = {n: np.linalg.inv(b)[:3, 3] for n, b in zip(self.names, bind)}

    def turn(self, name, held):
        """How a joint is turned in the world, with the turns a move holds."""
        node, M = self.skin['joints'][self.names.index(name)], np.eye(3)
        while node is not None:
            M = spin(held.get(node, self.g.J['nodes'][node].get('rotation', [0, 0, 0, 1]))) @ M
            node = self.up.get(node)
        return M

    def swing(self, side):
        """The furthest one thigh turns against the hips from its standing place: (degrees, move, second)."""
        best = (0.0, '', 0.0)
        lean = lambda held: self.turn('pelvis', held).T @ self.turn(HIND_THIGH + side, held)
        still = lean({})
        for a in self.g.J.get('animations', []):
            if a.get('name') not in MOVES:
                continue
            keys = [
                (c['target']['node'], a['samplers'][c['sampler']])
                for c in a['channels']
                if c['target']['path'] == 'rotation'
            ]
            keys = [(n, self.g.acc(s['input'])[:, 0], self.g.acc(s['output'])) for n, s in keys]
            for t in np.linspace(0, max(k[1][-1] for k in keys), FRAMES, endpoint=False):
                M = lean({n: turned(times, turns, t) for n, times, turns in keys}) @ still.T
                angle = abs(np.degrees(np.arctan2(M[2, 1], M[1, 1])))
                best = max(best, (float(angle), a['name'], round(float(t), 2)))
        return best

    def body(self):
        """The points and joint shares of the skin with the most points."""
        J, most = self.g.J, None
        for n in J['nodes']:
            for p in J['meshes'][n['mesh']]['primitives'] if 'mesh' in n and 'skin' in n else []:
                if most is None or J['accessors'][p['attributes']['POSITION']]['count'] > len(most[0]):
                    V, who, much = (self.g.acc(p['attributes'][k]) for k in ('POSITION', 'JOINTS_0', 'WEIGHTS_0'))
                    most = V.astype(float), who.astype(int), much.astype(float)
                    self.faces = self.g.acc(p['indices']).reshape(-1, 3).astype(int)
        V, who, much = most
        W = np.zeros((len(V), len(self.names)))
        np.add.at(W, (np.arange(len(V))[:, None], who), much)
        return V, W / np.maximum(W.sum(1, keepdims=True), 1e-9)


def blend(animal, V, W, side):
    """The height the leg's share takes to rise from a quarter to three quarters under the hip, over the animal's height."""
    hip, tall = animal.at[HIND_THIGH + side], np.ptp(V[:, 1])
    leg = W[:, [k for k, n in enumerate(animal.names) if n.startswith('leg2') and n.endswith(side)]].sum(1)
    near = (abs(V[:, 2] - hip[2]) < 0.06 * tall) & (V[:, 0] * np.sign(hip[0]) > 0.5 * abs(hip[0]))
    steps = np.arange(hip[1] + 0.12 * tall, hip[1] - 0.3 * tall, -0.01 * tall)
    share = [leg[near & (abs(V[:, 1] - y) < 0.012 * tall)] for y in steps]
    share = np.maximum.accumulate([s.mean() if len(s) else 0 for s in share])
    return float(0.01 * ((share > 0.25) & (share < 0.75)).sum())


def hanging(V, faces, root):
    """Which points are hair hanging from the tail's root: skin that comes loose once the dock is taken out.

    Hair that is joined to a leg or the rump anywhere below the dock does not come loose, and is not named here.
    """
    _, one = np.unique(np.round(V / 1e-5).astype(np.int64), axis=0, return_inverse=True)
    one, away = one.reshape(-1), np.linalg.norm(V - root, axis=1) > DOCK * np.ptp(V[:, 1])
    n, loose = one.max() + 1, np.zeros(one.max() + 1, bool)
    loose[one] = away
    e = one[np.vstack([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]])]
    e = e[loose[e].all(1)]
    joined = coo_matrix((np.ones(len(e)), (e[:, 0], e[:, 1])), shape=(n, n))
    piece = connected_components(joined, directed=False)[1][one]
    body = np.bincount(piece[away]).argmax()
    return away & (piece != body)


def tail_hold(animal, V, W, hair):
    """The share of the rump's skin the tail's bones hold (None without an open gap), and the hair points left out."""
    tails = [k for k, n in enumerate(animal.names) if n.startswith('tail')]
    if not tails:
        return None, 0
    tall, root, hip = np.ptp(V[:, 1]), animal.at[animal.names[tails[0]]], animal.at['leg2_1.L'][2]
    gaps = []
    for y in np.arange(root[1], 0.5 * root[1], -0.015 * tall):
        z = np.sort(V[(abs(V[:, 1] - y) < 0.012 * tall) & (abs(V[:, 0]) < 0.06 * tall) & (V[:, 2] < hip), 2])
        if len(z) > 3:
            k = np.diff(z).argmax()
            if z[k + 1] - z[k] > 0.02 * tall and z[k + 1] < hip - 0.01 * tall:
                gaps.append((y, (z[k] + z[k + 1]) / 2))
    if len(gaps) < 4:
        return None, 0
    gaps = np.array(gaps)[::-1]
    ahead = (V[:, 2] < hip) & (V[:, 2] > np.interp(V[:, 1], *gaps.T))
    span = ahead & (V[:, 1] > gaps[0, 0]) & (V[:, 1] < gaps[-1, 0])
    rump, left = ~hair & span, int((hair & span).sum())
    return (float(W[rump][:, tails].sum(1).mean()) if rump.sum() > 20 else None), left


def judge(swings, held, most=MOST, tail=TAIL):
    """The faults of one animal, in words."""
    bad = [
        f'the {s} thigh turns {d:.0f} degrees in the {m} at {t} s, at most {most}: lift the hind foot less or shorten '
        'the stride'
        for s, (d, m, t) in swings.items()
        if d > most
    ]
    if held is not None and held > tail:
        bad.append(
            f'the tail holds {held:.2f} of the skin of the rump, at most {tail}: give that skin to the hips and thighs'
        )
    return bad


def check(path, most, tail):
    """Read one file and say what is wrong with it."""
    name = os.path.basename(path)
    try:
        animal = Animal(path)
    except ValueError as e:
        print(f'{name}: not read, {e}')
        return 2
    sides = [s for s in 'LR' if HIND_THIGH + s in animal.at and 'leg2_3.' + s in animal.at]
    moves = {a.get('name') for a in animal.g.J.get('animations', [])} & set(MOVES)
    if not sides or 'pelvis' not in animal.at or 'leg1_1.L' not in animal.at or not moves:
        print(f'{name}: not read, it is not four-legged or has no walk or run')
        return 2
    V, W = animal.body()
    tail_root = next((animal.at[n] for n in animal.names if n.startswith('tail')), None)
    hair = np.zeros(len(V), bool) if tail_root is None else hanging(V, animal.faces, tail_root)
    swings, (held, left) = {s: animal.swing(s) for s in sides}, tail_hold(animal, V, W, hair)
    bad = judge(swings, held, most, tail)
    told = ', '.join(f'{s} {d:.0f}' for s, (d, _, _) in swings.items())
    wide = min(blend(animal, V, W, s) for s in sides)
    print(
        f'{name}: {"FAIL" if bad else "pass"}  thigh swing {told} degrees; blend {wide:.2f}; tail on the rump '
        f'{"no open gap" if held is None else format(held, ".2f")} ({left} points ahead of the gap left out as hair)'
    )
    for b in bad:
        print('  ' + b)
    return 1 if bad else 0


def rump_and_tail(joined):
    """A sheet of rump with flanks and a sheet of tail hung from its top edge: what reads as hair, and all points.

    joined: the tail is also tied to the rump at its lower end, as a tail carved into the rump is.
    """
    rows, cols = 21, 7
    across, down = np.meshgrid(np.linspace(-0.1, 0.1, cols), np.linspace(1.0, 0.0, rows))
    rump = np.c_[across.ravel(), down.ravel(), np.full(rows * cols, -0.3)]
    tail = np.c_[across.ravel(), down.ravel(), np.interp(down.ravel(), [0.9, 1.0], [-0.6, -0.3])]
    k = np.arange(rows * cols).reshape(rows, cols)
    a, b, c, d = (q.ravel() for q in (k[:-1, :-1], k[:-1, 1:], k[1:, 1:], k[1:, :-1]))
    sheet = np.r_[np.c_[a, b, c], np.c_[a, c, d]]
    faces = np.r_[sheet, sheet + rows * cols]
    if joined:
        faces = np.r_[faces, [[k[-1, 0], k[-1, 1], k[-1, 0] + rows * cols]]]
    more = np.array([[x, y, z] for x in (-0.1, 0.1) for y in np.linspace(0, 1, 40) for z in np.linspace(-0.2, 0.5, 9)])
    grid = np.arange(len(more)).reshape(2, 40, 9)
    p, q, r, t = (w.ravel() for w in (grid[:, :-1, :-1], grid[:, 1:, :-1], grid[:, 1:, 1:], grid[:, :-1, 1:]))
    ties = [[k[5, e], k[6, e], 2 * rows * cols + grid[e, 20, 0]] for e in (0, -1)]
    faces = np.r_[faces, np.r_[np.c_[p, q, r], np.c_[p, r, t]] + 2 * rows * cols, ties]
    V = np.r_[rump, tail, more]
    return hanging(V, faces.astype(int), np.array([0.0, 1.0, -0.3])), V


def self_test():
    """Known turns are read back, a move is read between its keys, and each fault is named by itself."""
    half = np.radians(60) / 2
    M = spin([np.sin(half), 0, 0, np.cos(half)])
    if not (abs(np.degrees(np.arctan2(M[2, 1], M[1, 1])) - 60) < 1e-6):
        raise AssertionError('abs(np.degrees(np.arctan2(M[2, 1], M[1, 1])) - 60) < 1e-06 does not hold')
    keys = np.array([[0, 0, 0, 1], [np.sin(half), 0, 0, np.cos(half)]])
    M = spin(turned(np.array([0.0, 1.0]), keys, 0.5))
    if not (abs(np.degrees(np.arctan2(M[2, 1], M[1, 1])) - 30) < 0.1):
        raise AssertionError('abs(np.degrees(np.arctan2(M[2, 1], M[1, 1])) - 30) < 0.1 does not hold')
    if judge({'L': (66, 'run', 0.4)}, 0.01):
        raise AssertionError("not judge({'L': (66, 'run', 0.4)}, 0.01) does not hold")
    if not (len(judge({'L': (97, 'run', 0.4), 'R': (66, 'run', 0.1)}, None)) == 1):
        raise AssertionError("len(judge({'L': (97, 'run', 0.4), 'R': (66, 'run', 0.1)}, None)) == 1 does not hold")
    if 'tail' not in judge({'L': (50, 'run', 0.4)}, 0.4)[0]:
        raise AssertionError("'tail' in judge({'L': (50, 'run', 0.4)}, 0.4)[0] does not hold")
    hair, V = rump_and_tail(joined=False)
    if not (hair[V[:, 2] < -0.5].any()):
        raise AssertionError('hair that hangs free is hair')
    if hair[V[:, 2] > -0.4].any():
        raise AssertionError('the rump is not hair')
    if rump_and_tail(joined=True)[0].any():
        raise AssertionError('hair joined to the rump below the dock still counts as rump')
    print('haunchcheck self-test: ok')
    return 0


def main(args):
    """Check every file named; the worst answer is the exit code."""
    if '--self-test' in args:
        return self_test()
    most, tail = MOST, TAIL
    if '--most' in args:
        k = args.index('--most')
        most, args = float(args[k + 1]), args[:k] + args[k + 2 :]
    if '--tail' in args:
        k = args.index('--tail')
        tail, args = float(args[k + 1]), args[:k] + args[k + 2 :]
    if not args:
        print(__doc__)
        return 2
    codes = [check(f, most, tail) for f in args]
    return 1 if 1 in codes else max(codes)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
