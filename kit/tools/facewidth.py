"""tools/facewidth.py - the face route's width step (L1526): the matched head's widths brought to the art's from the
front (rig/frontfit.py) and its mouth corners sealed, kept only when the front is better for it.

    import facewidth; facewidth.step(R)

R holds tools/facemake.py's runners: P (the person), w (the work folder's path maker), must, kit (the kit's folder),
head (the matched head's folder), art (the art's face points), fit, pose (the pose file), values() (the renders' shape
values written to a file), check(blend, out) (a front check's parts), worst(parts) (the front's worst shape part), and
for the three-quarter views (L1561) quarters (each view's folder, its art-marks.json, art-seg.npz and check/quarter.json
kept from the tune), render(blend, d, A, turns) (the head at those turns with its points) and batch(rows, listed) (the
renders' points and classes).
Flow: a front check and a three-quarter score of the head; rig/frontfit.py writes the keys on a copy; the pose puts
them on at WIDTH_ON and SEAL_ON; both again; the copy replaces the head only when the front's worst shape part drops no
more than SLACK, the shape parts' mean rises and no three-quarter view's worst part or band drops more than SLACK,
else the pose is put back. A width met from the front alone moved the cheek and the jaw where the three-quarter art
sees them: on one head the chin band fell .931 to .900 and the eye band .955 to .916 after the tune, with no check
between (L1561). Returns (the mean before, the mean after, kept).
Works with: tools/facemake.py (step_match), rig/frontfit.py, tools/quartercheck.py (the three-quarter parts and bands).
"""

import json
import os
import shutil

import numpy as np

import quartercheck

WIDTH_KEY, SEAL_KEY = 'frontfit', 'cornerseal'
WIDTH_ON, SEAL_ON = 0.8, 0.15
SLACK = 0.005
NEW = '-width'
HEAD_FILE = 'painted.blend'
RENDER_MARKS = 'marks.json'
QUARTER_REPORT = os.path.join('check', 'quarter.json')
QUARTER_SEG = 'seg.npz'


def mean_shape(R, parts):
    """The mean of the front's shape parts (the ones the width can change: tools/facemake.py shape_worst's)."""
    return float(np.mean(list(R.shape(parts).values())))


def quarter_worst(R, blend, out):
    """The lowest three-quarter part or band over every view, each at the turn the tune scored it at (its
    check/quarter.json), or None when the person has no three-quarter art."""
    worst = None
    for i, q in enumerate(getattr(R, 'quarters', [])):
        A = np.array(json.load(open(os.path.join(q, 'art-marks.json')))['pts'], dtype=float)
        acat = np.squeeze(np.load(os.path.join(q, 'art-seg.npz'))['cat'])
        yaw = json.load(open(os.path.join(q, QUARTER_REPORT)))['yaw']
        d = os.path.join(out, str(i))
        os.makedirs(d, exist_ok=True)
        row = R.render(blend, d, A, [yaw])[0]
        row['seg'] = os.path.join(os.path.dirname(row['pic']), QUARTER_SEG)
        R.batch([row], os.path.join(d, 'classes.json'))
        if not os.path.exists(row['marks']):
            return 0.0
        Rp = np.array(json.load(open(row['marks']))['pts'], dtype=float)
        rcat = np.squeeze(np.load(row['seg'])['cat'])
        res = quartercheck.measure(A, acat, Rp, rcat, quartercheck.steady_miss(A, Rp)[1])[0]
        worst = min(res.values()) if worst is None else min(worst, *res.values())
    return worst


def put_on(pose_file, keys):
    """The pose file with keys (name to value) set; returns the pose as it was."""
    with open(pose_file, encoding='utf-8') as fi:
        pose = json.load(fi)
    with open(pose_file, 'w', encoding='utf-8') as fo:
        json.dump({**pose, **keys}, fo)
    return pose


def step(R):
    """The width step on the matched head; the copy is kept only when the front is better."""
    w, head = R.w, R.head
    before = R.check(os.path.join(head, HEAD_FILE), w('width-0'))
    q_before = quarter_worst(R, os.path.join(head, HEAD_FILE), w('width-0/quarter'))
    new = head + NEW
    shutil.rmtree(new, ignore_errors=True)
    rig = [R.P['bpy'], os.path.join(R.kit, 'rig', 'frontfit.py'), '--', os.path.join(head, HEAD_FILE), R.values()]
    R.must(rig + [R.art, w('width-0/' + RENDER_MARKS), R.fit, new], 'face widths')
    old = put_on(R.pose, {WIDTH_KEY: WIDTH_ON, SEAL_KEY: SEAL_ON})
    after = R.check(os.path.join(new, HEAD_FILE), w('width-1'))
    q_after = quarter_worst(R, os.path.join(new, HEAD_FILE), w('width-1/quarter'))
    was, now = mean_shape(R, before), mean_shape(R, after)
    kept = R.worst(after) >= R.worst(before) - SLACK and now > was
    kept = kept and (q_before is None or q_after >= q_before - SLACK)
    if kept:
        shutil.rmtree(head)
        os.rename(new, head)
    else:
        with open(R.pose, 'w', encoding='utf-8') as fo:
            json.dump(old, fo)
        shutil.rmtree(new, ignore_errors=True)
    return was, now, kept
