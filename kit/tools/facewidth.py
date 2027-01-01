"""tools/facewidth.py - the face route's width step (L1526): the matched head's widths brought to the art's from the
front (rig/frontfit.py) and its mouth corners sealed, kept only when the front is better for it.

    import facewidth; facewidth.step(R)

R holds tools/facemake.py's runners: P (the person), w (the work folder's path maker), must, kit (the kit's folder),
head (the matched head's folder), art (the art's face points), fit, pose (the pose file), values() (the renders' shape
values written to a file), check(blend, out) (a front check's parts) and worst(parts) (the front's worst shape part).
Flow: a front check of the head; rig/frontfit.py writes the keys on a copy; the pose puts them on at WIDTH_ON and
SEAL_ON; a front check again; the copy replaces the head only when the worst shape part drops no more than SLACK and
the shape parts' mean rises, else the pose is put back. Returns (the mean before, the mean after, kept).
Works with: tools/facemake.py (step_match), rig/frontfit.py.
"""

import json
import os
import shutil

import numpy as np

WIDTH_KEY, SEAL_KEY = 'frontfit', 'cornerseal'
WIDTH_ON, SEAL_ON = 0.8, 0.15
SLACK = 0.005
NEW = '-width'
HEAD_FILE = 'painted.blend'
RENDER_MARKS = 'marks.json'


def mean_shape(R, parts):
    """The mean of the front's shape parts (the ones the width can change: tools/facemake.py shape_worst's)."""
    return float(np.mean(list(R.shape(parts).values())))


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
    new = head + NEW
    shutil.rmtree(new, ignore_errors=True)
    rig = [R.P['bpy'], os.path.join(R.kit, 'rig', 'frontfit.py'), '--', os.path.join(head, HEAD_FILE), R.values()]
    R.must(rig + [R.art, w('width-0/' + RENDER_MARKS), R.fit, new], 'face widths')
    old = put_on(R.pose, {WIDTH_KEY: WIDTH_ON, SEAL_KEY: SEAL_ON})
    after = R.check(os.path.join(new, HEAD_FILE), w('width-1'))
    was, now = mean_shape(R, before), mean_shape(R, after)
    kept = R.worst(after) >= R.worst(before) - SLACK and now > was
    if kept:
        shutil.rmtree(head)
        os.rename(new, head)
    else:
        with open(R.pose, 'w', encoding='utf-8') as fo:
            json.dump(old, fo)
        shutil.rmtree(new, ignore_errors=True)
    return was, now, kept
