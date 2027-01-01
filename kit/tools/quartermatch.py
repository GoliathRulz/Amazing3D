"""tools/quartermatch.py - the far cheek's outline brought onto each three-quarter art's (L1462), as a modelling step
after tools/profilematch.py.

    python3 tools/quartermatch.py <blend> <best.json> <out_dir> --quarter <art_marks.json>,<art_seg.npz>,<yaw> ...
        --mp <python with mediapipe> --landmarker <face_landmarker.task> --segmenter <selfie_multiclass.tflite>
        [--pose pose.json]

Run with a python that has bpy and scipy. A tuned and profile-matched head still stood out past the art's far cheek
beside the nose and mouth, and cut in at the temple and outer brow (a hollow temple under a jutting outer brow), and
no dial moves the far outline alone. Each pass renders the head at each art's turn (rig/tunerender.py, the tune's best
dials), finds its points and classes (tools/mpmarks.py, tools/hairseg.py) and reads the far outline's miss row by row
as tools/quartercheck.py does. The misses are turned into metres at each height, averaged over the arts, smoothed
over SMOOTH, held to nothing from EYE_BELOW under the lower lid to EYE_ABOVE over the upper lid (the lids stay) and
below the chin's foot, capped at MOST, and rig/quarterwarp.py moves both cheeks alike along the camera's sideways
line. PASSES passes; a pass that lowers the outline's mean score is undone and the passes stop (a fit that pinches
looks worse, L1461). Writes out_dir/painted.blend and out_dir/quartermatch.json ({"passes": each pass's scores}).

Flow: render each turn, read its far outline against the art, average the moves by height, warp, again.
Works with: tools/quartercheck.py (outline, measure, steady_miss), rig/tunerender.py, tools/mpmarks.py,
tools/hairseg.py, rig/quarterwarp.py (the warp), tools/facemake.py (step_match runs this after the profile).
"""

import argparse
import json
import os
import shutil
import subprocess
import sys

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from quartercheck import CHIN, edge, face_mask, facing, height, measure, steady_miss

RIG = os.path.join(HERE, '..', 'rig')
SIZE = 768
PASSES = 2
STEP = 0.0005
SPAN = 0.30
SMOOTH = 0.004
MOST = 0.004
EYE_ABOVE, EYE_BELOW = 0.004, 0.006
EYE_EASE = (0.006, 0.010)
CHIN_EASE = 0.004
UPPER_LID, LOWER_LID = 159, 145
KEPT = '.kept'
MEAN = 'outline mean'
MOVES_FILE = 'quarter-moves.json'


def args():
    """Reads the command line: the blend, the dials, the arts and the tools to find points and classes with."""
    p = argparse.ArgumentParser()
    for k in ('blend', 'best', 'out'):
        p.add_argument(k)
    p.add_argument('--quarter', action='append', required=True)
    for k in ('mp', 'landmarker', 'segmenter'):
        p.add_argument('--' + k, required=True)
    p.add_argument('--pose')
    p.add_argument('--inward', action='store_true')
    return p.parse_args()


def render(a, blend, d, yaw):
    """The head turned to yaw at the best dials, its points and classes; returns (picture, points, classes, cam)."""
    os.makedirs(d, exist_ok=True)
    sets = os.path.join(d, 'sets.json')
    json.dump([{**json.load(open(a.best)), 'view:yaw': yaw}], open(sets, 'w'))
    env = dict(os.environ, **({'POSE': a.pose} if a.pose else {}))
    cmd = [sys.executable, os.path.join(RIG, 'tunerender.py'), '--', blend, d, str(SIZE), 'quarter', '0', sets]
    subprocess.run(cmd, env=env, capture_output=True, check=False)
    pic, marks, seg = os.path.join(d, '0', 'quarter.png'), os.path.join(d, 'marks.json'), os.path.join(d, 'seg.npz')
    jobs = [[a.mp, os.path.join(HERE, 'mpmarks.py'), pic, marks, '--model', a.landmarker]]
    jobs.append([a.mp, os.path.join(HERE, 'hairseg.py'), pic, seg, '--model', a.segmenter])
    for p in [subprocess.Popen(c, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) for c in jobs]:
        p.wait()
    if not os.path.exists(marks) or not os.path.exists(seg):
        sys.exit('quartermatch: no face found in the render at turn %s' % yaw)
    cam = json.load(open(os.path.join(d, '0', 'cam.json')))
    Rp = np.array(json.load(open(marks))['pts'], float)
    return pic, Rp, np.squeeze(np.load(seg)['cat']), cam


def heights(cam, pic):
    """A function from a render pixel's row to its height in metres, and the metres in one render pixel."""
    k = cam['res'] / Image.open(pic).size[1]
    px = cam['res'] / cam['ortho']
    return (lambda y: cam['centre'][2] - (y * k - cam['res'] / 2) / px), k / px


def read(a, blend, d, q):
    """One art's outline at its turn: its scores, the move (metres, outward) at each height, the lids and chin."""
    am, aseg, yaw = q.split(',')
    A = np.array(json.load(open(am))['pts'], float)
    acat = np.squeeze(np.load(aseg)['cat'])
    pic, Rp, rcat, cam = render(a, blend, d, float(yaw))
    fit = steady_miss(A, Rp)[1]
    res, _, _, rows = measure(A, acat, Rp, rcat, fit)
    side = facing(A)
    ae = edge(face_mask(acat), side)
    s, R, t = fit
    zof, metre = heights(cam, pic)
    z, mv = [], []
    for y, miss in rows:
        p = R.T @ (np.array([ae[y], y]) - t) / s
        z.append(zof(p[1]))
        mv.append(-miss * height(A) / s * metre)
    r = np.radians(cam['views']['quarter']['yaw'])
    out = (-1.0 if side == 'left' else 1.0) * np.array([np.cos(r), np.sin(r), 0.0])
    marks = {n: zof(Rp[i, 1]) for n, i in (('lid', UPPER_LID), ('low', LOWER_LID), ('chin', CHIN))}
    return res, np.array(z), np.array(mv), out, marks


def moves(reads, inward=False):
    """The arts' moves averaged on one height scale, smoothed, held at the eye and under the chin, and capped."""
    top = max(float(z.max()) for _, z, _, _, _ in reads if len(z))
    zs = np.arange(top, top - SPAN, -STEP)
    d = np.mean([np.interp(-zs, -z, m, left=0.0, right=0.0) for _, z, m, _, _ in reads if len(z)], 0)
    k = max(1, int(SMOOTH / STEP))
    bell = np.exp(-0.5 * (np.arange(-3 * k, 3 * k + 1) / k) ** 2)
    d = np.convolve(np.pad(d, 3 * k, mode='edge'), bell / bell.sum(), 'valid')
    lid = np.mean([r[4]['lid'] for r in reads])
    low = np.mean([r[4]['low'] for r in reads])
    chin = np.mean([r[4]['chin'] for r in reads])
    hold = np.clip((zs - (lid + EYE_ABOVE)) / EYE_EASE[0], 0, 1) + np.clip(((low - EYE_BELOW) - zs) / EYE_EASE[1], 0, 1)
    d = d * np.clip(hold, 0, 1) * np.clip((zs - chin) / CHIN_EASE, 0, 1)
    d = np.clip(d, -MOST, 0.0 if inward else MOST)
    return {'out': reads[0][3].tolist(), 'z': zs.tolist(), 'd': d.tolist()}


def outline_mean(reads):
    """The mean of every art's outline scores, the number a pass must not lower."""
    return float(np.mean([v for r in reads for k, v in r[0].items() if k.startswith('outline')]))


def main():
    """Measures each art's far outline and warps the head toward it, PASSES times, undoing a pass that made it worse."""
    a = args()
    shutil.rmtree(a.out, ignore_errors=True)
    os.makedirs(a.out)
    for f in os.listdir(os.path.dirname(a.blend)):
        if f.endswith('.json'):
            shutil.copy(os.path.join(os.path.dirname(a.blend), f), a.out)
    out, log = os.path.join(a.out, 'painted.blend'), []
    shutil.copy(a.blend, out)
    for n in range(PASSES + 1):
        reads = [read(a, out, os.path.join(a.out, 'pass-%d-%d' % (n, i)), q) for i, q in enumerate(a.quarter)]
        score = {MEAN: round(outline_mean(reads), 4), 'arts': [r[0] for r in reads]}
        print('quartermatch: pass %d, outline mean %.4f' % (n, score[MEAN]), flush=True)
        if log and score[MEAN] < log[-1][MEAN]:
            shutil.copy(out + KEPT, out)
            print('quartermatch: pass %d made the outline worse, undone' % n, flush=True)
            break
        log.append(score)
        if n == PASSES:
            break
        json.dump(moves(reads, a.inward), open(os.path.join(a.out, MOVES_FILE), 'w'))
        shutil.copy(out, out + KEPT)
        cmd = [sys.executable, os.path.join(RIG, 'quarterwarp.py'), '--', out, out, os.path.join(a.out, MOVES_FILE)]
        done = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if done.returncode:
            sys.exit('quartermatch: the warp failed: ' + done.stderr.strip()[-400:])
    for left in (out + KEPT, out + '1'):
        if os.path.exists(left):
            os.remove(left)
    json.dump({'passes': log}, open(os.path.join(a.out, 'quartermatch.json'), 'w'), indent=1)


if __name__ == '__main__':
    main()
