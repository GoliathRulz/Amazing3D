"""A character with wings can fly: it has a flying loop and a flying attack, and they really leave the ground (L1351).

Wings that only flutter beside a standing body make a bird that walks up to its foe. Every other check passes such a
model, because each move it has is sound: what is wrong is the move it does not have.

    python tools/flymoves.py <model.glb> [more.glb ...]
    python tools/flymoves.py --self-test

It poses the skin at moments of two moves, which must be named so, and reads them as shares of the standing height:
  fly        a loop: the lowest point of the whole body stays off the ground, the wings beat, the end meets the start
  flyattack  one blow: it starts and ends as the idle move stands, climbs above that, and drops again at the foe
Exit 0 pass, 1 fail, 2 when the file has no wing joints, or no moves in it at all (its game moves it live).

Flow: name the wing joints, pose skin and joints at frames of a move, compare the heights and the turns with the limits.
Works with: taildrag.py (poses a file at a moment), haunchcheck.py (reads the file), wingfold.py (wings at rest)."""

import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from haunchcheck import Animal
from taildrag import posed

ALOFT = 0.12
CLIMB, DROP = 0.20, 0.10
BEAT = 25
MEET = 0.04
FRAMES = 33


def beat(turns):
    """The widest angle in degrees between the first and any other of one wing's turns against the body."""
    cos = (np.einsum('ij,kij->k', turns[0], turns) - 1) / 2
    return float(np.degrees(np.arccos(np.clip(cos, -1, 1))).max())


def judge_fly(low, wing, apart):
    """What is wrong with a flying loop, from its lowest points, its wing beat and the gap between its ends."""
    bad = []
    if low.min() < ALOFT:
        bad.append(f'the body comes down to {low.min():.2f} of its height, it must stay above {ALOFT}')
    if wing < BEAT:
        bad.append(f'the wings turn {wing:.0f} degrees, they must beat at least {BEAT}')
    if apart > MEET:
        bad.append(f'the end stands {apart:.2f} of the height away from the start, the loop jumps')
    return bad


def judge_attack(low, wing, apart):
    """What is wrong with a flying attack, from its lowest points, its wing beat and its gap to the idle move."""
    bad, top = [], int(low.argmax())
    if low[top] - low[0] < CLIMB:
        bad.append(f'it climbs {low[top] - low[0]:.2f} of its height, it must climb at least {CLIMB}')
    elif low[top] - low[top:].min() < DROP:
        bad.append(f'it never drops at the foe, it must come down at least {DROP}')
    if wing < BEAT:
        bad.append(f'the wings turn {wing:.0f} degrees, they must beat at least {BEAT}')
    if apart > MEET:
        bad.append(f'it starts or ends {apart:.2f} of the height away from the idle move, the game would jump')
    return bad


def read(animal, V, W, bind, move, wings, tall):
    """One move's lowest points, its widest wing beat, and the skin at its first and last moment, over the height."""
    end = max(float(animal.g.acc(s['input']).max()) for s in move['samplers'])
    low, turns, ends = [], [], []
    body = animal.names.index('pelvis') if 'pelvis' in animal.names else 0
    for t in np.linspace(0, end, FRAMES):
        joints = posed(animal, move, t)
        Q = np.einsum('vj,jab,vb->va', W, joints @ bind, np.c_[V, np.ones(len(V))])[:, :3] / tall
        low.append(Q[:, 1].min())
        turns.append(joints[body][:3, :3].T @ joints[wings][:, :3, :3])
        ends = [Q] if not ends else [ends[0], Q]
    turns = np.array(turns)
    return np.array(low), max(beat(turns[:, k]) for k in range(len(wings))), ends


def apart(a, b):
    """The furthest any point of the skin stands from its own place in another moment."""
    return float(np.linalg.norm(a - b, axis=1).max())


def check(path):
    """Read one file and say whether it can fly."""
    name = os.path.basename(path)
    try:
        animal = Animal(path)
    except ValueError as e:
        print(f'{name}: not read, {e}')
        return 2
    wings = [k for k, n in enumerate(animal.names) if 'wing' in n.lower()]
    moves = {a.get('name'): a for a in animal.g.J.get('animations', [])}
    if not wings or not moves:
        print(f'{name}: not read, it has no {"moves" if wings else "wing joints"}')
        return 2
    bad = [f'no move named {k}' for k in ('fly', 'flyattack') if k not in moves]
    V, W = animal.body()
    bind = animal.g.acc(animal.skin['inverseBindMatrices']).reshape(-1, 4, 4).transpose(0, 2, 1)
    at = lambda move: read(animal, V, W, bind, moves[move], wings, np.ptp(V[:, 1]))
    if 'fly' in moves:
        low, wing, ends = at('fly')
        bad += ['fly: ' + b for b in judge_fly(low, wing, apart(*ends))]
    if 'flyattack' in moves:
        low, wing, ends = at('flyattack')
        rest = at('idle')[2][0] if 'idle' in moves else ends[0]
        bad += ['flyattack: ' + b for b in judge_attack(low, wing, max(apart(rest, q) for q in ends))]
    print(f'{name}: {"FAIL" if bad else "pass"}  {"; ".join(bad) or "it flies, and it strikes from the air"}')
    return 1 if bad else 0


def self_test():
    """A body held aloft on beating wings is sound; a hop, still wings, a jump at the seam and a missing dive are not."""
    spun = lambda d: np.array([[np.cos(d), -np.sin(d), 0], [np.sin(d), np.cos(d), 0], [0, 0, 1]])
    assert abs(beat(np.array([spun(np.radians(d)) for d in (0, 40, -10)])) - 40) < 0.01, 'the widest turn is the beat'
    assert not judge_fly(np.full(9, 0.4), 60, 0.0), 'a body held aloft on beating wings is sound'
    assert len(judge_fly(np.array([0, 0.2, 0]), 5, 0.2)) == 3, 'a hop on still wings with a jump fails three ways'
    dive = np.array([0, 0.3, 0.6, 0.2, 0.0])
    assert not judge_attack(dive, 60, 0.0), 'a climb, a dive and a landing are sound'
    assert not judge_attack(dive + 0.3, 60, 0.0), 'an animal that hovers at rest may climb and dive from there'
    assert 'climbs' in judge_attack(dive / 4, 60, 0.0)[0], 'a hop is no climb'
    assert 'drops' in judge_attack(np.array([0, 0.3, 0.6, 0.58]), 60, 0.0)[0], 'one that stays up never strikes'
    assert 'idle' in judge_attack(dive, 60, 0.3)[0], 'an attack that starts elsewhere jumps in a game'
    print('flymoves self-test: ok')
    return 0


def main(args):
    """Check every file named; the worst answer is the exit code."""
    if '--self-test' in args:
        return self_test()
    if not args:
        print(__doc__)
        return 2
    codes = [check(f) for f in args]
    return 1 if 1 in codes else max(codes)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
