"""Leg joint check: a four-legged model's leg joints sit where its legs really bend (L1301).

A hock or a front knee placed half way down the shin does nothing wrong while the animal stands, so every check of the
standing model passes. In a run the leg then folds in the middle of a bone, like rubber. This check reads each joint's
place at rest and measures it against the animal itself: the hock against the hip, the shoulder against the back, and
the front knee against the front ankle.

Usage: python3 tools/legjoints.py <model.glb> [more.glb ...] [--low]
       python3 tools/legjoints.py --self-test
  --low   a low-slung animal (a pig, a hare) whose hock and front knee really are near the floor: only the shoulder is
          measured, and its run is looked at by eye
Exit 0 pass, 1 fail, 2 the file has no four legs by the kit's names (leg1_1.L, leg2_1.L and so on, with chest).

Flow: read the joints' places at rest, measure each leg, name the joint that is out of place.
The limits come from the 32 four-legged game troops read on 2026-12-26, three of them with the fault.
Works with: tools/hindcheck.py (the legs' form and joins), tools/gaitcheck.mjs (smooth clips), tools/glbio.py.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from glbio import GLB
from hindcheck import node_worlds

HOCK = 0.36
SHOULDER = 1.16
KNEE = 0.095
NEEDED = [f'leg{k}.{s}' for s in 'LR' for k in ('1_1', '1_2', '1_3', '2_1', '2_3')] + ['chest']


def heights(path):
    """Return each named joint's height at rest."""
    J = GLB(path).J
    world = node_worlds(J)
    return {n.get('name', ''): float(world[i][1, 3]) for i, n in enumerate(J['nodes'])}


def faults(at, low=False):
    """Return what is wrong with the leg joints at these heights, in plain words."""
    out, back = [], at['chest']
    for s in 'LR':
        hock = at['leg2_3.' + s] / at['leg2_1.' + s]
        shoulder = at['leg1_1.' + s] / back
        shin = (at['leg1_2.' + s] - at['leg1_3.' + s]) / back
        if hock < HOCK and not low:
            out.append(f'hock {s} at {hock:.2f} of the hip, needs {HOCK}')
        if shoulder > SHOULDER:
            out.append(f'shoulder {s} at {shoulder:.2f} of the back, at most {SHOULDER}')
        if shin < KNEE and not low:
            out.append(f'front knee and ankle {s} only {shin:.2f} of the back apart, needs {KNEE}')
    return out


def self_test():
    """Sound legs pass; a hock on the shin, a shoulder above the back and a knee at the ankle each fail."""
    sound = {'chest': 1.0}
    for s in 'LR':
        sound.update(
            {f'leg1_1.{s}': 1.0, f'leg1_2.{s}': 0.5, f'leg1_3.{s}': 0.2, f'leg2_1.{s}': 1.0, f'leg2_3.{s}': 0.45}
        )
    bad = ['sound legs fail'] if faults(sound) else []
    for name, joint, height in (
        ('hock', 'leg2_3.L', 0.2),
        ('shoulder', 'leg1_1.L', 1.3),
        ('front knee', 'leg1_2.L', 0.25),
    ):
        said = faults({**sound, joint: height})
        if len(said) != 1 or not said[0].startswith(name):
            bad.append(f'a misplaced {name} is not named: {said}')
    if faults({**sound, 'leg2_3.L': 0.2}, low=True):
        bad.append('--low still measures the hock')
    print('legjoints self-test:', 'FAIL ' + '; '.join(bad) if bad else 'pass')
    return bool(bad)


def main(argv):
    """Check each file named and return the exit code."""
    if '--self-test' in argv:
        return int(self_test())
    files = [a for a in argv if not a.startswith('--')]
    if not files:
        print('usage: legjoints.py <model.glb> [more.glb ...] [--low] | --self-test')
        return 2
    code = 0
    for f in files:
        at = heights(f)
        lost = [n for n in NEEDED if n not in at]
        if lost:
            print(f'legjoints: {os.path.basename(f)}: does not apply, no joint named {lost[0]}')
            code = max(code, 2)
            continue
        why = faults(at, '--low' in argv)
        print(f'legjoints: {os.path.basename(f)}:', 'FAIL ' + '; '.join(why) if why else 'pass')
        code = 1 if why else code
    return code


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
