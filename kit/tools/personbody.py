"""tools/personbody.py - a person's body brought to the full-body art's proportions, the head and neck left exactly as
they were tuned (L1323).

    $BPY tools/personbody.py <painted.blend> <fit.json> <art_marks.json> <front.png> <side.png> <out_dir>

painted.blend is tools/facemake.py's built and painted body (or tools/headgrow.py's), fit.json tools/facefit.py's answer
(its "idx" ties MediaPipe point 152, the chin, to a body vertex), art_marks.json tools/mpmarks.py's points on the
front picture. front.png and side.png are the full-body front and side figures (RGBA, the ground clear), cut from one
sheet at one scale, standing on the same row as the sheet has them.

A face built from close-ups stands on the base body, and the base body is not the person's: one woman's art had
fuller hips and thighs and a softer waist than the body she was built on. Here the body's own sliders (BODY_KEYS, the
spec's shape keys) are set so the body's width (front) and depth (side) match the art's at every ROWS height between
the soles and the chin, each as a share of the chin's height over the soles; the arms are left out of both (their skin
on the model, the runs apart from the body in the picture), and the side is read only where the arms hang clear of
the body (SIDE_ROWS). The sliders are found by a bounded least squares with a small pull to zero (PULL), then folded
into the shape of every mesh with the head and the neck held where they were (the face keeps its tune), each key set
back to 0 so a game reads the body with no slider values.
Writes <out_dir>/painted.blend with the build's controls.json, face.json and joints.json beside it, and
<out_dir>/body.json: the sliders, and the misfit before and after (root mean square, as a share of the chin's height).
Exit 0 when written, 2 on bad input.
Flow: the art read row by row, the body's sliders and skin read, the sliders solved, folded in with the head kept, saved.
Works with: tools/facemake.py (the build), tools/headgrow.py (the head first), tools/persontiers.py (the three versions),
tools/headsize.py (the head checked again after).
"""

import json
import os
import shutil
import sys

import bpy
import numpy as np
from PIL import Image

BODY_KEYS = ('weight', 'ribcage', 'bust', 'buttocks', 'hips', 'waist', 'belly', 'thighs', 'calves', 'shoulders')
ROWS = np.round(np.arange(0.04, 0.81, 0.02), 2)
SIDE_ROWS = ((0.0, 0.40), (0.74, 1.0))
BAND = 0.006
ARM_SKIN = 0.3
KEPT = ('head', 'neck')
PULL = 0.01
BESIDE = ('controls.json', 'face.json', 'joints.json')
TUNE = 'tune:'


def runs_at(row, cx):
    """The figure's width on one picture row about the centre cx: the run holding cx, or from the nearest run on its
    left to the nearest on its right (two legs); None when the row has no body there."""
    edges = np.flatnonzero(np.diff(np.r_[0, row.astype(np.int8), 0])).reshape(-1, 2)
    hold = [e for e in edges if e[0] <= cx < e[1]]
    if hold:
        return hold[0][1] - hold[0][0]
    left = [e for e in edges if e[1] <= cx]
    right = [e for e in edges if e[0] > cx]
    return right[0][1] - left[-1][0] if left and right else None


def art_rows(png, chin_y):
    """The figure's width at each of ROWS, as a share of the chin's height over its soles: {row: share}."""
    a = np.asarray(Image.open(png).convert('RGBA'))[..., 3] > 128
    sole = np.flatnonzero(a.any(1)).max()
    h = sole - chin_y
    mid = np.flatnonzero(a[int(round(sole - 0.5 * h))])
    cx = float(np.median(mid))
    out = {}
    for f in ROWS:
        w = runs_at(a[int(round(sole - f * h))], cx)
        if w:
            out[float(f)] = w / h
    return out


def weights(o, bones):
    """Each point's skin weight to the named bones, at most 1."""
    names = {g.index: g.name for g in o.vertex_groups}
    w = np.zeros(len(o.data.vertices))
    for v in o.data.vertices:
        w[v.index] = min(1.0, sum(g.weight for g in v.groups if names.get(g.group, '') in bones))
    return w


def coords(kb, n):
    """One key block's points as an n by 3 array."""
    a = np.empty(n * 3)
    kb.data.foreach_get('co', a)
    return a.reshape(-1, 3)


def kept_bones(arm):
    """The KEPT bones and every bone under them."""
    out, todo = set(), [arm.data.bones[b] for b in KEPT if b in arm.data.bones]
    while todo:
        b = todo.pop()
        out.add(b.name)
        todo.extend(b.children)
    return out


def profile(X, body, chin):
    """The model's width (x) and depth (y) at each of ROWS, body points only, as shares of the chin's height."""
    sole = X[:, 2].min()
    h = X[chin, 2] - sole
    f = (X[:, 2] - sole) / h
    front, side = {}, {}
    for r in ROWS:
        m = body & (np.abs(f - r) < BAND)
        if m.sum() > 5:
            front[float(r)] = np.ptp(X[m, 0]) / h
            side[float(r)] = np.ptp(X[m, 1]) / h
    return front, side


def misfit(X, body, chin, art):
    """Every row's difference from the art, front and side, as one vector."""
    front, side = profile(X, body, chin)
    out = [front[r] - art['front'][r] for r in sorted(art['front']) if r in front]
    for r in sorted(art['side']):
        if r in side and any(lo <= r <= hi for lo, hi in SIDE_ROWS):
            out.append(side[r] - art['side'][r])
    return np.array(out)


def solve(X0, D, body, chin, art):
    """Bounded least squares for the sliders (each -1 to 1, pulled to 0 by PULL): a damped Gauss-Newton with the slope
    found by small steps. Returns the sliders and the misfit before and after."""
    v = np.zeros(len(D))
    rms = lambda e: float(np.sqrt(np.mean(e**2)))
    shape = lambda v: X0 + np.tensordot(v, D, 1)
    res = lambda v: np.r_[misfit(shape(v), body, chin, art), PULL * v]
    before = rms(misfit(X0, body, chin, art))
    lam = 1e-3
    for _ in range(40):
        r = res(v)
        J = np.stack([(res(np.clip(v + 0.05 * np.eye(len(v))[i], -1, 1)) - r) / 0.05 for i in range(len(v))], 1)
        step = np.linalg.solve(J.T @ J + lam * np.eye(len(v)), -J.T @ r)
        nv = np.clip(v + step, -1, 1)
        if (res(nv) ** 2).sum() < (r**2).sum():
            v, lam = nv, lam / 3
        else:
            lam *= 4
        if np.abs(step).max() < 1e-3:
            break
    return v, before, rms(misfit(shape(v), body, chin, art))


def fold(solved):
    """Folds the solved sliders into every mesh with the KEPT bones' points held, and any slider already set as it
    stands (its move is in the head already), every key then set to 0."""
    arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
    kept = kept_bones(arm)
    for o in bpy.data.objects:
        if o.type != 'MESH' or not o.data.shape_keys:
            continue
        kb = o.data.shape_keys.key_blocks
        n = len(o.data.vertices)
        base = coords(kb[0], n)
        free = (1 - weights(o, kept))[:, None]
        add = np.zeros_like(base)
        for k in kb[1:]:
            if k.name in solved and solved[k.name]:
                add += solved[k.name] * (coords(k, n) - base) * free
            elif k.value and not k.name.startswith(TUNE):
                add += k.value * (coords(k, n) - base)
            else:
                continue
            k.value = 0.0
        if np.abs(add).max() > 0:
            for k in kb:
                k.data.foreach_set('co', (coords(k, n) + add).ravel())
            o.data.vertices.foreach_set('co', coords(kb[0], n).ravel())


def main(argv):
    """Fits the body to the art and writes the blend and the report."""
    if len(argv) < 6:
        print(__doc__)
        return 2
    blend, fitf, marksf, front, side, out = argv[:6]
    for f in (blend, fitf, marksf, front, side):
        if not os.path.exists(f):
            print('personbody: no file %s' % f)
            return 2
    chin_v = json.load(open(fitf))['idx'][152]
    chin_y = json.load(open(marksf))['pts'][152][1]
    art = {'front': art_rows(front, chin_y), 'side': art_rows(side, chin_y)}
    bpy.ops.wm.open_mainfile(filepath=os.path.abspath(blend))
    bpy.ops.file.make_paths_absolute()
    body_o = bpy.data.objects['body']
    kb = body_o.data.shape_keys.key_blocks
    n = len(body_o.data.vertices)
    base = coords(kb[0], n)
    X0 = base + sum(k.value * (coords(k, n) - base) for k in kb[1:] if k.value)
    keys = [k for k in BODY_KEYS if k in kb]
    arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
    free = (1 - weights(body_o, kept_bones(arm)))[None, :, None]
    D = np.stack([coords(kb[k], n) - base for k in keys]) * free
    limbs = {b.name for b in arm.data.bones if any(t in b.name for t in ('arm', 'hand', 'thumb', 'finger', 'elbow'))}
    body = weights(body_o, limbs) < ARM_SKIN
    v, before, after = solve(X0, D, body, chin_v, art)
    values = {k: float(x) for k, x in zip(keys, v)}
    fold(values)
    os.makedirs(out, exist_ok=True)
    for f in BESIDE:
        src = os.path.join(os.path.dirname(blend), f)
        if os.path.exists(src):
            shutil.copy(src, os.path.join(out, f))
    bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(os.path.join(out, 'painted.blend')))
    rep = {'sliders': {k: round(values[k], 3) for k in keys}, 'misfit_before': round(before, 4)}
    rep['misfit_after'] = round(after, 4)
    json.dump(rep, open(os.path.join(out, 'body.json'), 'w'), indent=1)
    print('personbody: misfit %.4f -> %.4f, sliders %s' % (before, after, rep['sliders']))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
