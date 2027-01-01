"""tools/hairside.py - the hair seen from the side (L1448, L1538): both hair masks, the art's and a render's, laid on
one frame by their own eye corner, nose tip and chin; how alike their outlines are; and the lift step, which raises
the picked hair's top where the art's stands higher.

    import hairside; hairside.shape(fm, P, w, blend, out); hairside.step(fm, P, w)

fm is tools/facemake.py (its names and runners), P the person, w the work folder's path maker. Flow: the lift
step: the picked head's hair scored (facemake score_style); the art's and the render's hair tops compared in bins
behind the eye corner; rig/hairlift.py raises the hair by the gap in each bin on a copy; the copy scored; it
replaces the picked hair only when its score is higher. One face's braided ponytail stood .2 of eye corner to chin
height under the art's roll over the forehead, fading to nothing .9 behind the eye, where the back already fitted.

Works with: tools/facemake.py (pick_hair, step_hair), rig/hairlift.py, rig/tunerender.py (the renders).
"""

import json
import os
import shutil
import subprocess

import numpy as np
from facetune import near_scale
from PIL import Image

SIDE_HAIR_GRID = ((-1.0, 3.5), (-2.0, 4.0), 96)
LIFT_BINS = np.arange(-0.1, 1.61, 0.1)
LIFT_MIN = 0.02
LIFT_MAX = 0.3
LIFTED = 'haired-lift'
HEAD = 'painted.blend'


def frame(mask, eye, nose, chin):
    """A hair mask's pixels as (back, down) from the eye corner, in eye corner to chin heights (L1448)."""
    h = max(1.0, chin[1] - eye[1])
    back = 1.0 if eye[0] > nose[0] else -1.0
    ys, xs = np.nonzero(mask)
    return back * (xs - eye[0]) / h, (ys - eye[1]) / h


def grid(u, v):
    """The hair's points on SIDE_HAIR_GRID, as a filled mask."""
    (u0, u1), (v0, v1), n = SIDE_HAIR_GRID
    g = np.zeros((int(n * (v1 - v0) / (u1 - u0)), n), bool)
    i = ((v - v0) / (v1 - v0) * g.shape[0]).astype(int)
    j = ((u - u0) / (u1 - u0) * n).astype(int)
    ok = (i >= 0) & (i < g.shape[0]) & (j >= 0) & (j < n)
    g[i[ok], j[ok]] = True
    return g


def frames(fm, P, w, blend, out):
    """The art's and a side render's hair as (back, down) points, or None when either has no hair."""
    env = dict(os.environ, POSE=w(fm.POSE_FILE), HAIR='1', SAMPLES=str(fm.PICK_VIEW[1]))
    tag, yaw = ('left', '270') if P['side']['facing'] == 'right' else ('side', '90')
    cmd = [P['bpy'], os.path.join(fm.KIT, 'rig', fm.TUNE_RENDERER), '--', blend, out, fm.PICK_VIEW[0], tag, yaw]
    p = subprocess.run(cmd + [w(fm.BEST_SET)], capture_output=True, text=True, env=env, check=False)
    own = os.path.join(out, '0', tag + '-hair.png')
    if p.returncode or not os.path.exists(own):
        return None
    rh = np.asarray(Image.open(own).convert('RGBA').getchannel('A')) > 127
    cam = json.load(open(os.path.join(out, '0', 'cam.json')))
    V, idx = np.load(os.path.join(out, '0', 'body_rest.npy')), json.load(open(w(fm.FIT_FILE)))['idx']
    c, px = np.array(cam['centre']), cam['res'] / cam['ortho']
    r = np.radians(cam['views'][tag]['yaw'])
    xa = np.array([np.cos(r), np.sin(r), 0.0])
    H, W = rh.shape
    near = near_scale(cam, r)
    rp = {
        k: ((V[idx[k]] - c) @ xa * px * near(V[idx[k]]) + W / 2, (c[2] - V[idx[k]][2]) * px * near(V[idx[k]]) + H / 2)
        for k in (33, 4, 152)
    }
    ap = json.load(open(w(fm.SIDE_MARKS)))['pts']
    ah = np.asarray(Image.open(w(fm.SIDE_HAIR))) > 127
    if not rh.any() or not ah.any():
        return None
    return frame(ah, ap['33'], ap['4'], ap['152']), frame(rh, rp[33], rp[4], rp[152])


def shape(fm, P, w, blend, out):
    """How alike the hair's outline is from the side, art and render (L1448): their overlap on one grid over their
    union; 0 when either has no hair. The front alone picked short spikes over a long tail down the back."""
    got = frames(fm, P, w, blend, out)
    if got is None:
        return 0.0
    ga, gr = grid(*got[0]), grid(*got[1])
    return round(float((ga & gr).sum() / max(1, (ga | gr).sum())), 3)


def tops(u, v):
    """The hair's top (the least down) in each LIFT_BINS bin behind the eye corner; nan where a bin has none."""
    out = np.full(len(LIFT_BINS) - 1, np.nan)
    for i, (a, b) in enumerate(zip(LIFT_BINS[:-1], LIFT_BINS[1:])):
        inside = (u >= a) & (u < b)
        if inside.any():
            out[i] = v[inside].min()
    return out


def lifts(art, mod):
    """How much higher the art's hair stands than the render's in each bin (eye corner to chin heights): 0 where it
    does not, the gap is under LIFT_MIN, or a bin is empty; at most LIFT_MAX. Returns 'u:lift,...' at bin middles."""
    gap = tops(*mod) - tops(*art)
    gap = np.where(np.isnan(gap) | (gap < LIFT_MIN), 0.0, np.minimum(gap, LIFT_MAX))
    mids = (LIFT_BINS[:-1] + LIFT_BINS[1:]) / 2
    return ','.join('%.3f:%.3f' % (m, g) for m, g in zip(mids, gap)), float(gap.max())


def copy_beside(src, dst):
    """A new folder dst holding the joints and controls (.json) the renders read beside the blend in src."""
    shutil.rmtree(dst, ignore_errors=True)
    os.makedirs(dst)
    for f in os.listdir(src):
        if f.endswith('.json'):
            shutil.copy(os.path.join(src, f), dst)


def grey_of(d, style):
    """The grey patches part (tools/hairlike.py) of a style's front hair check in d (facemake score_style's folder);
    1 when it was not read."""
    tag = 'check-braided' if style.endswith(' braided') else 'check'
    path = os.path.join(d, tag, 'check', 'hair.json')
    return json.load(open(path))['parts'].get('grey patches', 1.0) if os.path.exists(path) else 1.0


def step(fm, P, w, style):
    """The picked hair raised to the art's top from the side (L1538), kept only when it scores higher. Returns the
    score before and after (the same when nothing was raised) and whether the raised copy was kept."""
    head = w('haired')
    got = frames(fm, P, w, os.path.join(head, HEAD), w('hair-lift-0'))
    if got is None:
        return 0.0, 0.0, False
    plan, most = lifts(*got)
    if most <= 0:
        print("facemake: the hair top is as high as the art's from the side: nothing to raise")
        return 0.0, 0.0, False
    copy_beside(head, w(LIFTED))
    cmd = [P['bpy'], os.path.join(fm.KIT, 'rig', 'hairlift.py'), '--', os.path.join(head, HEAD)]
    fm.must(cmd + [os.path.join(w(LIFTED), HEAD), w(fm.FIT_FILE), plan], 'hair lift')
    was = fm.score_style(P, w, w('hair-lift-was'), head, style)
    now = fm.score_style(P, w, w('hair-lift-now'), w(LIFTED), style)
    grey = [grey_of(w('hair-lift-%s' % k), style) for k in ('was', 'now')]
    kept = now > was and grey[1] >= grey[0]
    if kept:
        shutil.rmtree(head)
        os.rename(w(LIFTED), head)
    else:
        shutil.rmtree(w(LIFTED), ignore_errors=True)
    print(
        'facemake: hair raised up to %.3f: %.3f to %.3f, grey patches %.3f to %.3f, kept %s'
        % (most, was, now, *grey, kept)
    )
    return was, now, kept
