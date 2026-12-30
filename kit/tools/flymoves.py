"""A character with wings can fly: it has a flying loop and a flying attack, and they really leave the ground (L1351).

Wings that only flutter beside a standing body make a bird that walks up to its foe. Every other check passes such a
model, because each move it has is sound: what is wrong is the move it does not have.
Wings whose skin all hangs from the root joint swing as stiff boards, while the joints further out turn with nothing on
them. So every wing joint must carry skin, and each one past the root must bend against the one before it (L1354).

    python tools/flymoves.py <model.glb> [more.glb ...]
    python tools/flymoves.py --self-test

It poses the skin at moments of two moves, which must be named so, and reads them as shares of the standing height:
  fly        a loop: the lowest point of the whole body stays off the ground, the wings beat, the end meets the start
  flyattack  one blow: it starts and ends as the idle move stands, climbs above that, and drops again at the foe
It also adds up the skin on every wing joint, over all the meshes of the file.
Exit 0 pass, 1 fail, 2 when the file has no wing joints, or no moves in it at all (its game moves it live).

Flow: name the wing joints, pose skin and joints at frames of a move, compare the heights and the turns with the limits.
Works with: taildrag.py (poses a file at a moment), haunchcheck.py (reads the file), wingfold.py (wings at rest)."""

import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from haunchcheck import Animal
from taildrag import posed

WING_1 = 'wing1.L'
WING_2 = 'wing2.L'


ALOFT = 0.12
CLIMB, DROP = 0.20, 0.10
BEAT = 25
BEND = 5
SKIN = 1
MEET = 0.04
FRAMES = 33


def beat(turns):
    """The widest angle in degrees between the first and any other of one wing's turns against the body."""
    cos = (np.einsum('ij,kij->k', turns[0], turns) - 1) / 2
    return float(np.degrees(np.arccos(np.clip(cos, -1, 1))).max())


def carried(animal):
    """How many points of skin each joint carries, over every mesh that hangs on the joints."""
    J, much = animal.g.J, {}
    for n in J['nodes']:
        if 'mesh' not in n or 'skin' not in n:
            continue
        names = [J['nodes'][j].get('name', '') for j in J['skins'][n['skin']]['joints']]
        for p in J['meshes'][n['mesh']]['primitives']:
            who, share = (animal.g.acc(p['attributes'][k]) for k in ('JOINTS_0', 'WEIGHTS_0'))
            share = share / np.maximum(share.sum(1, keepdims=True), 1e-9)
            total = np.bincount(who.astype(int).ravel(), share.ravel(), minlength=len(names))
            for name, points in zip(names, total):
                much[name] = much.get(name, 0) + float(points)
    return much


def judge_skin(much, wings):
    """What is wrong with how a wing's skin hangs on its joints: the joints that carry none."""
    bare = [n for n in wings if much.get(n, 0) < SKIN]
    return [f'no skin follows {", ".join(bare)}, the wing is a stiff board'] if bare else []


def judge_bend(bends):
    """What is wrong with how a wing bends in a move, from the degrees each joint past the root turns."""
    stiff = [f'{n} {d:.0f}' for n, d in bends.items() if d < BEND]
    return [f'the wing does not bend at {", ".join(stiff)} degrees, it must turn at least {BEND}'] if stiff else []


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


def chain(animal, wings):
    """Each wing joint that hangs from another wing joint, with the joint it hangs from."""
    nodes, joints = animal.g.J['nodes'], animal.skin['joints']
    above = {c: i for i, n in enumerate(nodes) for c in n.get('children', [])}
    return {
        k: joints.index(above[joints[k]])
        for k in wings
        if above.get(joints[k]) in joints and joints.index(above[joints[k]]) in wings
    }


def read(animal, V, W, bind, move, wings, tall):
    """One move's lowest points, widest wing beat, skin at its first and last moment over the height, and wing bends."""
    end = max(float(animal.g.acc(s['input']).max()) for s in move['samplers'])
    low, turns, ends, past = [], [], [], chain(animal, wings)
    bends = {k: [] for k in past}
    body = animal.names.index('pelvis') if 'pelvis' in animal.names else 0
    for t in np.linspace(0, end, FRAMES):
        joints = posed(animal, move, t)
        Q = np.einsum('vj,jab,vb->va', W, joints @ bind, np.c_[V, np.ones(len(V))])[:, :3] / tall
        low.append(Q[:, 1].min())
        turns.append(joints[body][:3, :3].T @ joints[wings][:, :3, :3])
        for k, up in past.items():
            bends[k].append(joints[up][:3, :3].T @ joints[k][:3, :3])
        ends = [Q] if not ends else [ends[0], Q]
    turns = np.array(turns)
    return (
        np.array(low),
        max(beat(turns[:, k]) for k in range(len(wings))),
        ends,
        {animal.names[k]: beat(np.array(b)) for k, b in bends.items()},
    )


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
    bad += judge_skin(carried(animal), [animal.names[k] for k in wings])
    V, W = animal.body()
    bind = animal.g.acc(animal.skin['inverseBindMatrices']).reshape(-1, 4, 4).transpose(0, 2, 1)
    at = lambda move: read(animal, V, W, bind, moves[move], wings, np.ptp(V[:, 1]))
    if 'fly' in moves:
        low, wing, ends, bends = at('fly')
        bad += ['fly: ' + b for b in judge_fly(low, wing, apart(*ends)) + judge_bend(bends)]
    if 'flyattack' in moves:
        low, wing, ends, bends = at('flyattack')
        rest = at('idle')[2][0] if 'idle' in moves else ends[0]
        said = judge_attack(low, wing, max(apart(rest, q) for q in ends)) + judge_bend(bends)
        bad += ['flyattack: ' + b for b in said]
    print(f'{name}: {"FAIL" if bad else "pass"}  {"; ".join(bad) or "it flies, and it strikes from the air"}')
    return 1 if bad else 0


def self_test():
    """A body held aloft on beating wings is sound; a hop, still wings, a jump at the seam and a missing dive are not."""
    spun = lambda d: np.array([[np.cos(d), -np.sin(d), 0], [np.sin(d), np.cos(d), 0], [0, 0, 1]])
    if not (abs(beat(np.array([spun(np.radians(d)) for d in (0, 40, -10)])) - 40) < 0.01):
        raise AssertionError('the widest turn is the beat')
    if judge_skin({WING_1: 40, WING_2: 30}, [WING_1, WING_2]):
        raise AssertionError('skin on both joints is sound')
    if WING_2 not in judge_skin({WING_1: 70}, [WING_1, WING_2])[0]:
        raise AssertionError('a joint with no skin is named')
    if judge_bend({WING_2: 20}):
        raise AssertionError('a wing that bends at its middle is sound')
    if 'wing3.L' not in judge_bend({WING_2: 20, 'wing3.L': 1})[0]:
        raise AssertionError('a stiff tip is named')
    if judge_fly(np.full(9, 0.4), 60, 0.0):
        raise AssertionError('a body held aloft on beating wings is sound')
    if not (len(judge_fly(np.array([0, 0.2, 0]), 5, 0.2)) == 3):
        raise AssertionError('a hop on still wings with a jump fails three ways')
    dive = np.array([0, 0.3, 0.6, 0.2, 0.0])
    if judge_attack(dive, 60, 0.0):
        raise AssertionError('a climb, a dive and a landing are sound')
    if judge_attack(dive + 0.3, 60, 0.0):
        raise AssertionError('an animal that hovers at rest may climb and dive from there')
    if 'climbs' not in judge_attack(dive / 4, 60, 0.0)[0]:
        raise AssertionError('a hop is no climb')
    if 'drops' not in judge_attack(np.array([0, 0.3, 0.6, 0.58]), 60, 0.0)[0]:
        raise AssertionError('one that stays up never strikes')
    if 'idle' not in judge_attack(dive, 60, 0.3)[0]:
        raise AssertionError('an attack that starts elsewhere jumps in a game')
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
