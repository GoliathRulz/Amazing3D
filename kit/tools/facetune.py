"""tools/facetune.py - tunes a built face's profile to its art by measuring only (L1289): no AI, no hand moves. The
head is built once with a shape key per dial (rig/human.py spec "keys": {"tune:<target>": {"detail": {target:
base + 1}}}); each round renders every one-dial step in one Blender run (rig/tunerender.py), lays each render on
the art's profile by the marked profile points, scores it, keeps the best and halves the step when nothing helps.

    python3 tools/facetune.py <spec.json> <built.blend> <art_side.png> <side_marks.json> <fit.json> <out_dir>
        --box x0,y0,x1,y1 --facing left|right [--tag right] [--yaw 90] [--hair mask.png] [--pose pose.json]
        [--start start.json] [--step 0.4] [--rounds 8] [--size 768] [--samples 16] [--light] [--python python3]

spec.json is the spec the head was built from (its "tune:" keys are the dials); art_side.png is the art's profile, cut out (clear round the figure); side_marks.json is {"pts": {"4": [x, y], ...}}
(its profile points by MediaPipe number, in that picture's pixels, as for tools/facefit.py); fit.json is
tools/facefit.py's answer (its "idx" ties each face point to a body vertex); --box is the face on the art (fractions)
and --facing the way its nose points. --light adds the three light dials of rig/tunerender.py; --python runs Blender's
Python (a python with the bpy module); --start begins from an earlier answer's dials.
Flow: start from --start (or no dials), then round by round. Scoring: tools/facelike.py --view side --skin-only --side-marks (features and profile points) is the score; the
outline must pass tools/faceshape.py --view side --tol 0.05 and every profile point must sit within POINT_LIMIT of the
art's, or the set is refused whatever its score; a refused set costs more the farther past the limit it lies, so a
start just outside is tuned in rather than given up.
Writes out_dir/tune.json (each round: the dials, the score, the worst point, the seconds) and out_dir/best.json (the
best dials); prints one line a round. Exit 1 when a file is missing; exit 2 when no set found passes the limits.

Works with: rig/tunerender.py (the renders), tools/facefit.py (the fit and its face points), tools/facelike.py and
tools/faceshape.py (the checks), rig/human.py (builds the head with its dials).
"""

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import time

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
RIG = os.path.join(HERE, '..', 'rig')
POINT_LIMIT = 0.04
PAST_WEIGHT = 10.0
GAIN = 0.003
LIGHTS = ['light:yaw', 'light:tilt', 'light:fill']
LIGHT0 = {'light:yaw': 0.333, 'light:tilt': 0.714, 'light:fill': 0.2}
SMALLEST = 0.05


def parse(argv):
    """Reads the command line into its named options."""
    p = argparse.ArgumentParser(description='Tunes a built face profile to its art by rendering and measuring.')
    for n in ('spec', 'blend', 'art', 'marks', 'fit', 'out'):
        p.add_argument(n)
    p.add_argument('--box', required=True)
    p.add_argument('--facing', required=True, choices=('left', 'right'))
    p.add_argument('--tag', default='right')
    p.add_argument('--yaw', type=float, default=90.0)
    p.add_argument('--hair')
    p.add_argument('--pose')
    p.add_argument('--start')
    p.add_argument('--step', type=float, default=0.4)
    p.add_argument('--rounds', type=int, default=8)
    p.add_argument('--size', type=int, default=768)
    p.add_argument('--samples', type=int, default=16)
    p.add_argument('--light', action='store_true')
    p.add_argument('--python', default=sys.executable)
    return p.parse_args(argv)


def dials_of(spec):
    """The head's dial names: the "tune:" keys of the spec it was built from."""
    return sorted(k for k in json.load(open(spec)).get('keys', {}) if k.startswith('tune:'))


def lay(a, rdir, idx, art, pts):
    """Lays the render in rdir on the art's canvas by the marked profile points (least squares scale and place);
    returns the laid model (RGBA) and the model's points in the art's pixels, or None when the render is missing."""
    pic = os.path.join(rdir, a.tag + '.png')
    if not os.path.exists(pic):
        return None
    cam = json.load(open(os.path.join(rdir, 'cam.json')))
    V = np.load(os.path.join(rdir, 'body_rest.npy'))
    c, px, res = np.array(cam['centre']), cam['res'] / cam['ortho'], cam['res']
    r = math.radians(cam['views'][a.tag]['yaw'])
    xa = np.array([math.cos(r), math.sin(r), 0.0])

    def proj(p):
        """A body point in the render's pixels."""
        return np.array([(p - c) @ xa * px + res / 2, (c[2] - p[2]) * px + res / 2])

    ks = sorted(pts)
    Pm = np.array([proj(V[idx[int(k)]]) for k in ks])
    Pa = np.array([pts[k] for k in ks], float)
    mc, ac = Pm.mean(0), Pa.mean(0)
    s = float(np.sum((Pm - mc) * (Pa - ac)) / np.sum((Pm - mc) ** 2))
    ox, oy = int(round(ac[0] - s * mc[0])), int(round(ac[1] - s * mc[1]))
    im = np.asarray(Image.open(pic).convert('RGB')).astype(np.int16)
    m = np.abs(im - im[5, 5]).sum(2) > 18
    rgba = Image.fromarray(np.dstack([im.astype(np.uint8), (m * 255).astype(np.uint8)]))
    R = rgba.resize((int(res * s), int(res * s)), Image.LANCZOS)
    can = Image.new('RGBA', art.size, (0, 0, 0, 0))
    can.paste(R, (ox, oy), R)
    return can, {k: [float(v) for v in proj(V[idx[int(k)]]) * s + (ox, oy)] for k in ks}


def score(a, rdir, work, idx, art, pts):
    """Scores one render: {"score", "worst_point", "shape_ok"} (score 0 and not ok when it could not be laid)."""
    laid = lay(a, rdir, idx, art, pts)
    if laid is None:
        return {'score': 0.0, 'worst_point': 1.0, 'shape_ok': False}
    mod, mpts = laid
    os.makedirs(work, exist_ok=True)
    files = {}
    for k, im in (('art', art), ('mod', mod)):
        al = np.asarray(im)[..., 3] > 128
        flat = np.zeros(al.shape + (3,), np.uint8)
        flat[al] = (200, 160, 130)
        files['flat-' + k] = os.path.join(work, 'flat-%s.png' % k)
        Image.fromarray(flat).save(files['flat-' + k])
        g = Image.new('RGB', im.size, (128, 128, 128))
        g.paste(im, (0, 0), im)
        files['grey-' + k] = os.path.join(work, 'grey-%s.png' % k)
        g.save(files['grey-' + k])
    am, mm = os.path.join(work, 'art-marks.json'), os.path.join(work, 'mod-marks.json')
    json.dump({'pts': pts}, open(am, 'w'))
    json.dump({'pts': mpts}, open(mm, 'w'))
    fs = [sys.executable, os.path.join(HERE, 'faceshape.py'), files['flat-art'], files['flat-mod'], work + '/fs']
    fs += ['--view', 'side', '--band', a.box, '--facing', a.facing, '--align', '--tol', '0.05']
    p = subprocess.run(fs, capture_output=True, text=True)
    lines = p.stdout.strip().splitlines()
    ok = bool(lines) and 'PASS' in lines[-1]
    fl = [sys.executable, os.path.join(HERE, 'facelike.py'), files['grey-art'], files['grey-mod'], work + '/fl']
    fl += ['--view', 'side', '--box', a.box, '--skin-only', '--side-marks', am + ',' + mm]
    if a.hair:
        fl += ['--ignore', a.hair]
    subprocess.run(fl, capture_output=True, text=True)
    rj = os.path.join(work, 'fl', 'facelike-side.json')
    if not os.path.exists(rj):
        return {'score': 0.0, 'worst_point': 1.0, 'shape_ok': False}
    r = json.load(open(rj))
    pp = r.get('points', {})
    return {'score': r['score'], 'worst_point': max(pp.values()) if pp else 1.0, 'shape_ok': ok}


def refused(r):
    """0 for a set inside the limits; else 1, plus how far past them it is, so a start just outside is walked in."""
    if r['shape_ok'] and r['worst_point'] < POINT_LIMIT:
        return 0.0
    return 1.0 + PAST_WEIGHT * max(0.0, r['worst_point'] - POINT_LIMIT) + (0.0 if r['shape_ok'] else 0.5)


def render(a, sets, work, idx, art, pts):
    """Renders every set of dials in one Blender run and scores each; a refused set's value is its score less 1."""
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work)
    json.dump(sets, open(work + '/sets.json', 'w'))
    env = dict(os.environ, SAMPLES=str(a.samples), **({'POSE': a.pose} if a.pose else {}))
    cmd = [a.python, os.path.join(RIG, 'tunerender.py'), '--', a.blend, work, str(a.size), a.tag, str(a.yaw)]
    subprocess.run(cmd + [work + '/sets.json'], env=env, capture_output=True)
    out = []
    for i in range(len(sets)):
        r = score(a, os.path.join(work, str(i)), os.path.join(work, 's%d' % i), idx, art, pts)
        r['value'] = r['score'] - refused(r)
        out.append(r)
    return out


def step_round(a, x, best, step, dials, work, idx, art, pts):
    """One round: every one-dial step either way, then the best three together; returns the new dials and best."""
    sets = []
    for k in dials:
        for s in (step, -step):
            v = round(x.get(k, 0) + s, 3)
            if 0 <= v <= 1 and v != x.get(k, 0):
                sets.append({**x, k: v})
    res = render(a, sets, work, idx, art, pts)
    top = [q for q in sorted(zip(res, sets), key=lambda q: -q[0]['value']) if q[0]['value'] > best['value'] + GAIN]
    if not top:
        return x, best, False
    moved = {}
    for _, c in top[:3]:
        for k, v in c.items():
            if x.get(k) != v and k not in moved:
                moved[k] = v
    if len(moved) > 1:
        both = {**x, **moved}
        rb = render(a, [both], work, idx, art, pts)[0]
        if rb['value'] > top[0][0]['value']:
            return both, rb, True
    return top[0][1], top[0][0], True


def main(argv):
    """Runs the search and writes its answers."""
    a = parse(argv)
    for f in (a.spec, a.blend, a.art, a.marks, a.fit) + ((a.hair,) if a.hair else ()):
        if not os.path.exists(f):
            print('facetune: no file %s' % f)
            return 1
    os.makedirs(a.out, exist_ok=True)
    idx = json.load(open(a.fit))['idx']
    art = Image.open(a.art).convert('RGBA')
    pts = json.load(open(a.marks))['pts']
    dials = dials_of(a.spec) + (LIGHTS if a.light else [])
    x = {**(LIGHT0 if a.light else {}), **(json.load(open(a.start)) if a.start else {})}
    work = os.path.join(a.out, 'work')
    best = render(a, [x], work, idx, art, pts)[0]
    log, step = [{'round': -1, 'step': a.step, 'x': x, **best}], a.step
    print('facetune: start %.3f, worst point %.3f' % (best['score'], best['worst_point']), flush=True)
    if best['value'] < 0:
        print('facetune: the start fails the outline or a profile point is past %.2f: tuning it in' % POINT_LIMIT)
    for rnd in range(a.rounds):
        t0 = time.time()
        x, best, moved = step_round(a, x, best, step, dials, work, idx, art, pts)
        step = step if moved else round(step / 2, 3)
        log.append({'round': rnd, 'step': step, 'x': x, **best, 'seconds': round(time.time() - t0)})
        json.dump(log, open(os.path.join(a.out, 'tune.json'), 'w'), indent=1)
        json.dump(x, open(os.path.join(a.out, 'best.json'), 'w'), indent=1)
        print(
            'facetune: round %d score %.3f worst point %.3f step %.2f' % (rnd, best['score'], best['worst_point'], step)
        )
        if step < SMALLEST:
            break
    shutil.rmtree(work, ignore_errors=True)
    if best['value'] < 0:
        print('facetune: no set inside the outline and the %.2f point limit' % POINT_LIMIT)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
