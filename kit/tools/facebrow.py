"""tools/facebrow.py - the face route's brow step (L1497): the drawn brows put where the art's are on the finished
shape, for any face. The paint is baked on the bare build, and the fits that come after it (the eye corners' warp, the
three-quarter and profile matches, the lids) left one lady's brows .03 eye corner spans low all along and others'
tails short; MediaPipe's brow points did not see it. So the drawn brow itself is measured and moved.

    import facebrow; facebrow.step(R, src)

R holds tools/facemake.py's runners: P (the person), w (the work folder's path maker), check(blend, out) (its
front_check: a front render and tools/frontcheck.py's parts), paint(out) (its face paint command writing out), must
and tool; src is the shaped head (the gazed one).
Flow: the shaped head scored; then up to PASSES times the brow's paint move (tools/browreach.py moves(), the render's
brow line less the art's, added to the move before) baked into a new face picture (tools/facebake.py --brow-shift),
put on the shaped head (tools/repaint.py) and scored again; a pass is kept only when its worse brow score ('brow
place', 'brow length') rises, and the kept head is <work>/browed. Then the lift pass (L1520): the kept brows raised by
LIFT_GAINS shares of each inner end's height miss over its eye (frontcheck.brow_shape), kept only when the worst of
LIFT_SCORES rises. Then the fill pass: the brows drawn as thick and as dark as the art's.
Returns the scores, first and kept.
Works with: tools/facemake.py (step_brow), tools/browreach.py, tools/facebake.py, tools/repaint.py.
"""

import json
import os
import shutil

import browreach
import numpy as np
from frontcheck import brow_shape
from PIL import Image

PASSES = 2
BROWED = 'browed'
SHIFT = 'brow-shift.json'
HEAD_FILE = 'painted.blend'
SCORES = ('brow place', 'brow length', 'brow wave')
LATER = SCORES + ('brow worst place',)
LIFT_SCORES = SCORES + ('brow height', 'brow slope')
LIFT_GAINS = (0.8, 1.1)
LIFT_STEP = 0.012
LIFT_TAIL = 0.4
ART_MARKS, RENDER_MARKS = 'art-marks.json', 'marks.json'


def worst(parts):
    """The worse of the brow's scores."""
    return min(parts.get(k, 0.0) for k in SCORES)


def lowest(parts):
    """The worst of the lift pass's scores."""
    return min(parts.get(k, 0.0) for k in LIFT_SCORES)


def lifted(base, art, model, gain):
    """The paint moves base with each brow raised by gain of its inner end's height miss (art and model are the face
    points), the lift easing to LIFT_TAIL at the outer end, and no place running off from its neighbour by more than
    LIFT_STEP (an inner end that did drew the eye corner's paint)."""
    (_, ra), (_, rm) = brow_shape(art), brow_shape(model)
    face_w = np.linalg.norm(art[33, :2] - art[263, :2])
    face_h = np.linalg.norm((art[33, :2] + art[263, :2]) / 2 - art[152, :2])
    out = []
    for side, a, m in zip(base, ra, rm):
        dy = np.array(side['dy']) - gain * (a - m) * face_h / face_w * np.linspace(1, LIFT_TAIL, len(side['dy']))
        for k in range(len(dy) // 2, 0, -1):
            dy[k - 1] = np.clip(dy[k - 1], dy[k] - LIFT_STEP, dy[k] + LIFT_STEP)
        out.append(dict(side, dy=np.round(dy, 4).tolist()))
    return out


def try_moves(R, src, moved, d):
    """The paint moves baked, put on src and scored from the front in d: the new head's folder and its parts."""
    with open(os.path.join(d, SHIFT), 'w', encoding='utf-8') as fo:
        json.dump(moved, fo)
    face, tmp = os.path.join(d, 'face.png'), R.w('browed-new')
    R.must(R.paint(face) + ['--brow-shift', os.path.join(d, SHIFT)], 'brow paint')
    shutil.rmtree(tmp, ignore_errors=True)
    R.must([R.P['bpy'], R.tool('repaint.py'), src, face, tmp], 'brow repaint')
    return tmp, R.check(os.path.join(tmp, HEAD_FILE), d)


def lift_step(R, src, before):
    """The kept brows raised by a share of the inner ends' height miss over the eye (L1520); returns the worst brow
    score. before is the last kept pass's move (none kept: src is the unmoved head, so no move)."""
    w = R.w
    head = os.path.join(w(BROWED), HEAD_FILE)
    parts = R.check(head if os.path.exists(head) else src, w('brow-lift-0'))
    best = lowest(parts)
    art, model = (np.array(json.load(open(p))['pts'], float) for p in (w(ART_MARKS), w('brow-lift-0/' + RENDER_MARKS)))
    base = before or browreach.moves(parts['brow_line_art'], parts['brow_line_art'])
    for n, gain in enumerate(LIFT_GAINS, 1):
        d = w('brow-lift-%d' % n)
        os.makedirs(d, exist_ok=True)
        tmp, parts = try_moves(R, src, lifted(base, art, model, gain), d)
        print('facebrow: lift %.1f' % gain, {k: round(parts.get(k, 0.0), 3) for k in LIFT_SCORES}, flush=True)
        if lowest(parts) > best:
            best = lowest(parts)
            shutil.rmtree(w(BROWED), ignore_errors=True)
            os.rename(tmp, w(BROWED))
            shutil.copy(os.path.join(d, SHIFT), w(SHIFT))
    shutil.rmtree(w('browed-new'), ignore_errors=True)
    return best


FILL_PASSES = 3
THIN_RANGE, DARK_RANGE = (0.5, 1.4), (1.0, 1.9)
TAIL_IN = 0.3
OUTER_GAIN = 0.8
TAPER = 1.3
OFF_MOST = 0.03
FILL_LOSS = 0.01


def fill_miss(art, got):
    """The mean miss of the thickness and of the contrast, each as a share of the art's, and of the outer half's height
    as a share of the art's thickness, summed: the worse brow's."""
    out = []
    for a, g in zip(art, got):
        half = len(a) // 2
        high = np.mean(np.abs(g[half:, 2] - a[half:, 2])) / np.mean(a[:, 0])
        out.append(float(np.mean(np.abs(g[:, 0] / a[:, 0] - 1)) + np.mean(np.abs(g[:, 1] / a[:, 1] - 1)) + high))
    return max(out)


def refill(base, art, got):
    """The paint moves base with each brow's thickness, dark and outer half brought nearer the art's."""
    out = []
    for s, a, g in zip(base, art, got):
        t = np.linspace(0, 1, len(s['dy']))
        off = np.clip(np.pad(g[:, 2] - a[:, 2], (1, 0), mode='edge'), -OFF_MOST, OFF_MOST)
        dy = np.array(s['dy']) + OUTER_GAIN * np.clip((t - 0.4) / 0.25, 0, 1) * off
        ratio = np.polyval(np.polyfit(t[1:], g[:, 0] / a[:, 0], 2), np.maximum(t, t[1]))
        raw = np.clip(np.array(s.get('raw', np.ones(len(t)))) * ratio, *THIN_RANGE)
        thin = raw + (TAPER - raw) * np.clip((t - 0.6) / 0.4, 0, 1)
        dark = float(np.clip(s.get('dark', 1.0) * a[:, 1].mean() / g[:, 1].mean(), *DARK_RANGE))
        more = {'dy': dy.round(4).tolist(), 'raw': raw.round(3).tolist(), 'thin': thin.round(3).tolist()}
        out.append(dict(s, **more, dark=round(dark, 3)))
    return out


def fill_step(R, src):
    """The kept brows drawn as thick and as dark as the art's; the pass that misses least is kept."""
    w = R.w
    head = os.path.join(w(BROWED), HEAD_FILE)
    parts = R.check(head if os.path.exists(head) else src, w('brow-fill-0'))
    line = parts['brow_line_art']
    base = json.load(open(w(SHIFT))) if os.path.exists(w(SHIFT)) else browreach.moves(line, line)
    places = [s['x'][1:-1] + [s['x'][-1] - TAIL_IN * (s['x'][-1] - s['x'][-2])] for s in base]

    def read(pic, marks):
        """Each brow's thickness, contrast and height at the places."""
        return browreach.fill(Image.open(pic), np.array(json.load(open(marks))['pts'], float), places)

    def front(d):
        """The same, from the front check's render in d."""
        return read(os.path.join(d, '0', 'front.png'), os.path.join(d, RENDER_MARKS))

    art, got = read(R.P['front']['art'], w(ART_MARKS)), front(w('brow-fill-0'))
    best, floor = fill_miss(art, got), lowest(parts) - FILL_LOSS
    for n in range(1, FILL_PASSES + 1):
        d = w('brow-fill-%d' % n)
        os.makedirs(d, exist_ok=True)
        base = refill(base, art, got)
        tmp, parts = try_moves(R, src, base, d)
        got = front(d)
        miss = fill_miss(art, got)
        print('facebrow: fill %d misses by %.3f (%.3f before)' % (n, miss, best), flush=True)
        if miss < best and lowest(parts) >= floor:
            best = miss
            shutil.rmtree(w(BROWED), ignore_errors=True)
            os.rename(tmp, w(BROWED))
            shutil.copy(os.path.join(d, SHIFT), w(SHIFT))
    shutil.rmtree(w('browed-new'), ignore_errors=True)


def step(R, src):
    """The brow passes on the shaped head src; the kept head goes to <work>/browed."""
    w, must = R.w, R.must
    shutil.rmtree(w(BROWED), ignore_errors=True)
    if os.path.exists(w(SHIFT)):
        os.remove(w(SHIFT))
    parts = R.check(src, w('brow-0'))
    first = best = worst(parts)
    before = None
    for n in range(PASSES):
        d = w('brow-%d' % n)
        moved = browreach.moves(parts['brow_line_art'], parts['brow_line_model'], before)
        with open(os.path.join(d, SHIFT), 'w', encoding='utf-8') as fo:
            json.dump(moved, fo)
        face = os.path.join(d, 'face.png')
        must(R.paint(face) + ['--brow-shift', os.path.join(d, SHIFT)], 'brow paint')
        tmp = w('browed-new')
        shutil.rmtree(tmp, ignore_errors=True)
        must([R.P['bpy'], R.tool('repaint.py'), src, face, tmp], 'brow repaint')
        parts = R.check(os.path.join(tmp, HEAD_FILE), w('brow-%d' % (n + 1)))
        print('facebrow: pass %d brow scores %s' % (n, {k: parts.get(k) for k in SCORES}), flush=True)
        if worst(parts) <= best:
            shutil.rmtree(tmp, ignore_errors=True)
            break
        best, before = worst(parts), moved
        shutil.rmtree(w(BROWED), ignore_errors=True)
        os.rename(tmp, w(BROWED))
        shutil.copy(os.path.join(d, SHIFT), w(SHIFT))
    best = lift_step(R, src, before)
    fill_step(R, src)
    return first, best
