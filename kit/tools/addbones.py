"""tools/addbones.py (L1150) - ADD BONES, BY MENU OR BY WORDS: a skeleton guessed by tools/joints.py gets the bones the
character needs and the body plan did not give it (a tail, ears, a jaw, wings, a second pair of arms), and a side the
guess got wrong is mirrored from the side it got right.

the owner 2026-12-02 (queued) and 2026-12-11 (phase 3 of the approved Amazing3D scope plan): the rigging studio rigs any
model and lets bones be added, such as a tail, as Hyper3D's prompt-edited skeletons do. Ours reads words offline from a
fixed list (no AI is asked), so the same words always give the same bones and anything it does not know is said back.

    python3 tools/addbones.py <carve_dir> <joints.json> <out.json> [--add tail:5] [--add ears] [--add jaw]
        [--add wings:3] [--add arms2] [--say "add a long tail and ears"] [--mirror L|R] [--sym-tol 0.03]

<carve_dir>/carve.obj is the model in the kit frame (tools/carve.py or tools/meshprep.py: z up, facing -y, its left at
+x); <joints.json> is tools/joints.py's skeleton. Each bone is placed from the model's own points where it has them (a
tail's points behind the hips, an ear's tip above the head, the chin) and from the body's proportions where it does not.
  tail[:N]   a chain of N bones (default 5) from the pelvis, following the model's points behind the hips if there are
             any, else hanging back and down a fifth of the height; named tail1..tailN (the chain rig/skel.py builds)
  ears       ear.L and ear.R from the head's top sides toward the highest point on each side, the two kept mirrored
  jaw        jaw from under the ear line to the chin (the front-most low point of the head)
  wings[:N]  wing chains of N bones (default 3) from the back of the chest, out to each side
  arms2      a second pair of arms (upper_arm2, forearm2, hand2 on each side) a tenth of the height under the first
--say reads plain words for the same items ("tail", "ears", "jaw"/"mouth", "wings", "four arms"/"extra arms", and a
number next to "tail", as in "a tail with 6 bones"); it prints what it understood and every word it did not, and adds nothing it did not.
--mirror R copies the right arm and leg onto the left, mirrored (L the other way): the guess on a figure whose arm
touches a pouch or a coat often finds one side and not the other. Without it the pairs are compared and each one more
than --sym-tol of the height off its mirror is reported (exit 3) so a person looks before skinning.
Writes <out.json> in tools/joints.py's form (the parent map updated) and prints each bone added. Exit 0, 3 when a pair
is still out of mirror, 2 on bad arguments. Needs numpy.
"""

import re
import sys
import json
import argparse
import numpy as np

ap = argparse.ArgumentParser(description='Add bones to a guessed skeleton (L1150).')
ap.add_argument('carve')
ap.add_argument('joints')
ap.add_argument('out')
ap.add_argument('--add', action='append', default=[])
ap.add_argument('--say', default='')
ap.add_argument('--mirror', choices=('L', 'R'), default=None)
ap.add_argument('--sym-tol', type=float, default=0.03)
A = ap.parse_args()


def obj(p):
    V = np.array([[float(x) for x in l.split()[1:4]] for l in open(p) if l.startswith('v ')])
    return np.c_[V[:, 0], -V[:, 2], V[:, 1]]


V = obj(A.carve + '/carve.obj')
H = float(V[:, 2].max())
J = json.load(open(A.joints))
P = J.pop('parent', {})


def r3(p):
    return [round(float(c), 3) for c in p]


def bone(n, a, b, parent):
    J[n] = [r3(a), r3(b)]
    if parent:
        P[n] = parent
    print('  + %-14s %s -> %s  (parent %s)' % (n, r3(a), r3(b), parent))


WORDS = {
    'tail': 'tail',
    'tails': 'tail',
    'ear': 'ears',
    'ears': 'ears',
    'jaw': 'jaw',
    'mouth': 'jaw',
    'chin': 'jaw',
    'wing': 'wings',
    'wings': 'wings',
}
FILL = {
    'add',
    'a',
    'an',
    'the',
    'and',
    'with',
    'give',
    'it',
    'him',
    'her',
    'them',
    'some',
    'long',
    'short',
    'big',
    'small',
    'bones',
    'bone',
    'please',
    'also',
    'two',
    'pair',
    'of',
    'to',
    'on',
}
items = list(A.add)
if A.say:
    w = re.findall(r'[a-z]+|\d+', A.say.lower())
    got, unknown = [], []
    if re.search(r'\b(four|extra|second|more)\s+arms\b', A.say.lower()):
        got.append('arms2')
        w = [x for x in w if x not in ('four', 'extra', 'second', 'more', 'arms')]
    for i, x in enumerate(w):
        if x in WORDS:
            it = WORDS[x]
            if it == 'tail':
                near = ([w[i - 1]] if i else []) + w[i + 1 : i + 4]
                num = next((x for x in near if x.isdigit()), None)
                if num:
                    it = 'tail:' + num
            if not any(g.split(':')[0] == it.split(':')[0] for g in got):
                got.append(it)
        elif x not in FILL and not x.isdigit():
            unknown.append(x)
    print(
        'understood: %s%s'
        % (', '.join(got) or 'nothing', ('; not understood: ' + ', '.join(unknown)) if unknown else '')
    )
    items += got
for it in items:
    if it.split(':')[0] not in ('tail', 'ears', 'jaw', 'wings', 'arms2'):
        print('unknown item ' + it, file=sys.stderr)
        sys.exit(2)


def mid(n):
    return np.array(J[n][0], float), np.array(J[n][1], float)


if A.mirror:
    src, dst = A.mirror, 'L' if A.mirror == 'R' else 'R'
    for n in list(J):
        if n.endswith('.' + src):
            a, b = (np.array(p, float) * [-1, 1, 1] for p in J[n])
            J[n[:-1] + dst] = [r3(a), r3(b)]
            if n in P:
                P[n[:-1] + dst] = P[n][:-1] + dst if P[n].endswith('.' + src) else P[n]
    print('mirrored the %s side onto the %s side' % (src, dst))

if 'pelvis' in J and 'head' in J:
    pel0, pel1 = mid('pelvis')
    hd0, hd1 = mid('head')
    ch0, ch1 = mid('chest') if 'chest' in J else (pel1, hd0)
    for it in items:
        k, _, n = it.partition(':')
        n = int(n) if n else None
        if k == 'tail':
            n = n or 5
            hip = V[(np.abs(V[:, 2] - pel0[2]) < 0.05 * H) & (np.abs(V[:, 0]) < 0.08 * H)]
            root = np.array(
                [0.0, (hip[:, 1].max() - 0.02 * H) if len(hip) else pel0[1] + 0.06 * H, pel0[2]]
            )
            back = V[
                (V[:, 1] > root[1] + 0.04 * H)
                & (V[:, 2] > 0.10 * H)
                & (V[:, 2] < ch0[2])
                & (np.abs(V[:, 0]) < 0.12 * H)
            ]
            if len(back) > 30:
                d = np.linalg.norm(back - root, axis=1)
                order = np.argsort(d)
                far = back[order[-max(1, len(order) // 20) :]].mean(0)
                path = [root + (far - root) * t for t in np.linspace(0, 1, n + 1)]
            else:
                tip = root + np.array([0.0, 0.14 * H, -0.12 * H])
                path = [root + (tip - root) * t for t in np.linspace(0, 1, n + 1)]
            for i in range(n):
                bone('tail%d' % (i + 1), path[i], path[i + 1], 'pelvis' if i == 0 else 'tail%d' % i)
        elif k == 'ears':
            top = V[V[:, 2] > hd0[2]]
            tips = []
            for sg in (1, -1):
                side = top[top[:, 0] * sg > 0.02 * H]
                t = (
                    side[np.argmax(side[:, 2] + 0.5 * np.abs(side[:, 0]))]
                    if len(side)
                    else hd1 + [sg * 0.05 * H, 0, 0.03 * H]
                )
                tips.append(np.array([abs(t[0]), t[1], t[2]]))
            tip = np.mean(tips, 0)
            for s, sg in (('L', 1), ('R', -1)):
                base = np.array([sg * 0.035 * H, hd0[1], hd0[2] + 0.6 * (hd1[2] - hd0[2])])
                bone('ear.' + s, base, tip * [sg, 1, 1], 'head')
        elif k == 'jaw':
            face = V[(V[:, 2] > hd0[2] - 0.03 * H) & (V[:, 2] < hd0[2] + 0.04 * H) & (np.abs(V[:, 0]) < 0.04 * H)]
            chin = face[np.argmin(face[:, 1])] * [0, 1, 1] if len(face) else hd0 + [0, -0.06 * H, 0]
            bone('jaw', [0.0, hd0[1] + 0.01 * H, hd0[2] + 0.02 * H], chin, 'head')
        elif k == 'wings':
            n = n or 3
            for s, sg in (('L', 1), ('R', -1)):
                a = np.array([sg * 0.06 * H, ch0[1] + 0.06 * H, ch0[2] + 0.7 * (ch1[2] - ch0[2])])
                tip = a + np.array([sg * 0.45 * H, 0.08 * H, 0.10 * H])
                path = [a + (tip - a) * t for t in np.linspace(0, 1, n + 1)]
                for i in range(n):
                    bone('wing%d.%s' % (i + 1, s), path[i], path[i + 1], 'chest' if i == 0 else 'wing%d.%s' % (i, s))
        elif k == 'arms2':
            dz = np.array([0, 0, -0.10 * H])
            for s in ('L', 'R'):
                for b_, par in (('upper_arm', 'chest'), ('forearm', 'upper_arm2.' + s), ('hand', 'forearm2.' + s)):
                    if b_ + '.' + s in J:
                        a, b = mid(b_ + '.' + s)
                        bone(b_ + '2.' + s, a + dz, b + dz, par)
elif items:
    print('the skeleton has no pelvis or head: run tools/joints.py first', file=sys.stderr)
    sys.exit(2)

off = []
for n in J:
    if n.endswith('.L') and n[:-1] + 'R' in J:
        a = np.array(J[n], float)
        b = np.array(J[n[:-1] + 'R'], float) * [-1, 1, 1]
        d = float(np.abs(a - b).max()) / H
        if d > A.sym_tol:
            off.append((n[:-2], round(d, 3)))
J['parent'] = P
json.dump(J, open(A.out, 'w'), indent=1)
if off:
    print(
        'out of mirror (share of the height): '
        + ', '.join('%s %.3f' % o for o in off)
        + '; look, or run with --mirror L|R'
    )
print('%s: %d bones' % (A.out, len(J) - 1))
sys.exit(3 if off else 0)
