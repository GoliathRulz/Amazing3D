"""tools/facesettle.py - the face route's last lid fit (L1510): the lids set again on the finished, toned head, so each
eye opens as the art's does in the head that is shipped, for any face. The gaze step fits the lids within .1% of the
art's opening, but the tone step then colours the skin and lashes, and the same lids read 5% and 8% more closed on one
head; nothing measured them again.

    import facesettle; facesettle.step(R)

R holds tools/facemake.py's runners: w (the work folder's path maker), art() (each eye's opening in the art), fit(aim)
(the lid fit aimed at aim), clear() (the lids kept outside the eye), render(pose, c, tag) (a front render with the lid
controls c on the pose, giving each eye's opening), lids (the lid shapes' sides, the widening's ratio and the lid
fit's own tolerance) and pose_file. lid_controls and lid_miss serve tools/facemake.py's fit too.
Flow: fit and clear, render the cleared head, and while the worse eye misses the art by more than slack, aim the fit
past the miss by as much and go again, at most SETTLE_ROUNDS times; the nearest round's pose is kept, its clearance
made again when it was not the last. Returns every round, which the work folder's lids-settled.json holds.
Works with: tools/facemake.py (step_tone runs it last, then rig/eyelook.py --fix again).
"""

import json

import numpy as np

SETTLE_ROUNDS = 4
SETTLE_GAIN = 0.005
SETTLED_FILE = 'lids-settled.json'


def eye_open(path):
    """Each eye's opening (MediaPipe 159 to 145, then 386 to 374) over its own width (its corners)."""
    Q = np.array(json.load(open(path))['pts'], dtype=float)[:, :2]
    pairs = ((159, 145, 33, 133), (386, 374, 263, 362))
    return [float(np.linalg.norm(Q[a] - Q[b]) / np.linalg.norm(Q[c] - Q[d])) for a, b, c, d in pairs]


def lid_gains(J, last, c, got):
    """The gains J corrected by what the last step did (Broyden): each eye's opening per unit of each control."""
    if last is None or np.dot(c - last[0], c - last[0]) < 1e-9:
        return J
    dx, dy = c - last[0], got - last[1]
    return J + np.outer(dy - J @ dx, dx) / np.dot(dx, dx)


def lid_controls(pose, sides, wide):
    """Each eye's lid control in the pose: its blink, less its widening over wide."""
    return np.array([pose.get('eyeBlink' + s, 0) - pose.get('eyeWide' + s, 0) / wide for s in sides])


def lid_miss(got, want):
    """The worse eye's miss, as a share of the art's same eye."""
    return round(float(np.max(np.abs(got - want) / np.maximum(want, 1e-6))), 4)


def step(R):
    """Settles the lids on the finished head; returns the rounds."""
    art, (sides, wide, slack) = np.array(R.art()), R.lids
    aim, rounds = art, []
    for n in range(SETTLE_ROUNDS):
        R.fit(aim)
        R.clear()
        pose = json.load(open(R.pose_file))
        got = np.array(R.render(pose, lid_controls(pose, sides, wide), 'settled-%d' % n))
        rounds.append(
            {'aim': aim.round(4).tolist(), 'open': got.round(4).tolist(), 'worst': lid_miss(got, art), 'pose': pose}
        )
        if rounds[-1]['worst'] <= slack:
            break
        aim = aim + (art - got)
    best = rounds[0]
    for e in rounds[1:]:
        if e['worst'] < best['worst'] - SETTLE_GAIN:
            best = e
    if best is not rounds[-1]:
        with open(R.pose_file, 'w', encoding='utf-8') as fo:
            json.dump(best['pose'], fo)
        R.clear()
    with open(R.w(SETTLED_FILE), 'w', encoding='utf-8') as fo:
        json.dump({'art': art.round(4).tolist(), 'kept': rounds.index(best), 'rounds': rounds}, fo, indent=1)
    print('facemake: lids after clearing, off the art by %s' % ', '.join('%.1f%%' % (100 * e['worst']) for e in rounds))
    return rounds
