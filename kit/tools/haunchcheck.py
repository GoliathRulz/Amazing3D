"""A running animal's rump goes with its thigh and is not left hanging over it (L1337).

A back leg can be sound while the animal stands and still go wrong when it runs. The leg solver lifts a foot by turning
a short thigh almost level, the skin round the hip cannot follow that far, and the rump stays behind as a hard shell
over the leg. Nothing stretches, so no stretch check sees it, and a check of the standing leg cannot.

    python tools/haunchcheck.py <model.glb> [more.glb ...] [--most 74] [--tail 0.15]
    python tools/haunchcheck.py --self-test

It reads three things from the file's own joints, moves and weights, for each hind leg:
  swing  the furthest the thigh turns from its standing place, against the hips, in the walk and the run
  blend  how far up the haunch the skin takes to go from the leg's to the body's, as a share of the height (told only)
  tail   how much of the rump's skin, ahead of the open gap to the hanging tail, is held by the tail's bones
Exit 0 pass, 1 fail, 2 when the file has no hind legs named leg2_1 or no walk or run to read.

A bird has no front legs (leg1_1) and is not read: its short leg turns far without a rump to leave behind.
Flow: read joints and moves, turn the joints at frames of each move, compare; then find the gap behind the rump by height.
Works with: hindcheck.py (the standing leg), bodylength.py (names of joints), moveclash.py (parts that hit each other)."""

import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from glbio import GLB

MOST = 74
TAIL = 0.15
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
        lean = lambda held: self.turn('pelvis', held).T @ self.turn('leg2_1.' + side, held)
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
        V, who, much = most
        W = np.zeros((len(V), len(self.names)))
        np.add.at(W, (np.arange(len(V))[:, None], who), much)
        return V, W / np.maximum(W.sum(1, keepdims=True), 1e-9)


def blend(animal, V, W, side):
    """The height the leg's share takes to rise from a quarter to three quarters under the hip, over the animal's height."""
    hip, tall = animal.at['leg2_1.' + side], np.ptp(V[:, 1])
    leg = W[:, [k for k, n in enumerate(animal.names) if n.startswith('leg2') and n.endswith(side)]].sum(1)
    near = (abs(V[:, 2] - hip[2]) < 0.06 * tall) & (V[:, 0] * np.sign(hip[0]) > 0.5 * abs(hip[0]))
    steps = np.arange(hip[1] + 0.12 * tall, hip[1] - 0.3 * tall, -0.01 * tall)
    share = [leg[near & (abs(V[:, 1] - y) < 0.012 * tall)] for y in steps]
    share = np.maximum.accumulate([s.mean() if len(s) else 0 for s in share])
    return float(0.01 * ((share > 0.25) & (share < 0.75)).sum())


def tail_hold(animal, V, W):
    """The share of the rump's skin that hangs on the tail's bones, or None when no open gap parts the two."""
    tails = [k for k, n in enumerate(animal.names) if n.startswith('tail')]
    if not tails:
        return None
    tall, root, hip = np.ptp(V[:, 1]), animal.at[animal.names[tails[0]]], animal.at['leg2_1.L'][2]
    gaps = []
    for y in np.arange(root[1], 0.5 * root[1], -0.015 * tall):
        z = np.sort(V[(abs(V[:, 1] - y) < 0.012 * tall) & (abs(V[:, 0]) < 0.06 * tall) & (V[:, 2] < hip), 2])
        if len(z) > 3:
            k = np.diff(z).argmax()
            if z[k + 1] - z[k] > 0.02 * tall and z[k + 1] < hip - 0.01 * tall:
                gaps.append((y, (z[k] + z[k + 1]) / 2))
    if len(gaps) < 4:
        return None
    gaps = np.array(gaps)[::-1]
    rump = (V[:, 1] > gaps[0, 0]) & (V[:, 1] < gaps[-1, 0]) & (V[:, 2] < hip) & (V[:, 2] > np.interp(V[:, 1], *gaps.T))
    return float(W[rump][:, tails].sum(1).mean()) if rump.sum() > 20 else None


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
    sides = [s for s in 'LR' if 'leg2_1.' + s in animal.at and 'leg2_3.' + s in animal.at]
    moves = {a.get('name') for a in animal.g.J.get('animations', [])} & set(MOVES)
    if not sides or 'pelvis' not in animal.at or 'leg1_1.L' not in animal.at or not moves:
        print(f'{name}: not read, it is not four-legged or has no walk or run')
        return 2
    V, W = animal.body()
    swings, held = {s: animal.swing(s) for s in sides}, tail_hold(animal, V, W)
    bad = judge(swings, held, most, tail)
    told = ', '.join(f'{s} {d:.0f}' for s, (d, _, _) in swings.items())
    wide = min(blend(animal, V, W, s) for s in sides)
    print(
        f'{name}: {"FAIL" if bad else "pass"}  thigh swing {told} degrees; blend {wide:.2f}; tail on the rump '
        f'{"no open gap" if held is None else format(held, ".2f")}'
    )
    for b in bad:
        print('  ' + b)
    return 1 if bad else 0


def self_test():
    """Known turns are read back, a move is read between its keys, and each fault is named by itself."""
    half = np.radians(60) / 2
    M = spin([np.sin(half), 0, 0, np.cos(half)])
    assert abs(np.degrees(np.arctan2(M[2, 1], M[1, 1])) - 60) < 1e-6
    keys = np.array([[0, 0, 0, 1], [np.sin(half), 0, 0, np.cos(half)]])
    M = spin(turned(np.array([0.0, 1.0]), keys, 0.5))
    assert abs(np.degrees(np.arctan2(M[2, 1], M[1, 1])) - 30) < 0.1
    assert not judge({'L': (66, 'run', 0.4)}, 0.01)
    assert len(judge({'L': (97, 'run', 0.4), 'R': (66, 'run', 0.1)}, None)) == 1
    assert 'tail' in judge({'L': (50, 'run', 0.4)}, 0.4)[0]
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
