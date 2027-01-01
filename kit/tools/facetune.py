"""tools/facetune.py - tunes a built face's profile to its art by measuring only (L1289): no AI, no hand moves. The
head is built once with a shape key per dial (rig/human.py spec "keys": {"tune:<target>": {"detail": {target:
base + 1}}}); each round renders every one-dial step in one Blender run (rig/tunerender.py), lays each render on
the art's profile by the marked profile points, scores it, keeps the best and halves the step when nothing helps.

    python3 tools/facetune.py <spec.json> <built.blend> <art_side.png> <side_marks.json> <fit.json> <out_dir>
        --box x0,y0,x1,y1 --facing left|right [--tag right] [--yaw 90] [--hair mask.png] [--pose pose.json]
        [--start start.json] [--step 0.4] [--rounds 8] [--size 768] [--samples 16] [--light] [--python python3]
        [--front art,marks,seg --mp python --landmarker task] [--quarter art,marks,seg,yaw ... --segmenter tflite]

spec.json is the spec the head was built from (its "tune:" keys are the dials); art_side.png is the art's profile, cut out (clear round the figure); side_marks.json is {"pts": {"4": [x, y], ...}}
(its profile points by MediaPipe number, in that picture's pixels, as for tools/facefit.py); fit.json is
tools/facefit.py's answer (its "idx" ties each face point to a body vertex); --box is the face on the art (fractions)
and --facing the way its nose points. --light adds the three light dials of rig/tunerender.py (and, with --front, the
front render's own three), set first to the art's light and shade and then held while the shape is tuned (L1379); --python runs Blender's Python (a python with the bpy module); --start begins from an
earlier answer's dials. Each --quarter (L1431) renders every set at that turn too and scores its parts and far
outline bands (tools/quartercheck.py, its points and classes read by tools/mpbatch.py): a set's score is the lowest
of its views', and each view's parts count in its value, so a side bought with a three-quarter cheek is refused.
Flow: start from --start (or no dials), then round by round. Scoring: tools/facelike.py --view side --skin-only --side-marks (features and profile points) is the score; the
outline must pass tools/faceshape.py --view side --tol 0.05 and every profile point must sit within POINT_LIMIT of the
art's, or the set is refused whatever its score; a refused set costs more the farther past the limit it lies, so a
start just outside is tuned in rather than given up.
Writes out_dir/laid.json (the fit on the art every set was laid by; --laid holds an earlier one, L1385),
out_dir/tune.json (each round: the dials, the score, the worst point, the seconds) and out_dir/best.json (the
best dials); prints one line a round. Exit 1 when a file is missing; exit 2 when no set found passes the limits.

Learning (--learn store.jsonl): a finished tune adds a line of numbers to the store (its start and end scores, the
dials it moved and the gain each move earned, tagged by the art's own bytes, no name or picture). Once the store holds
LEARN_RUNS tunes, a new one starts from the median of the dials most earlier tunes moved (only when that scores better
here), and its rounds try the LEARN_TOP dials that earned most, every EXPLORE_EVERY-th round and any round they find
nothing trying every dial, so a face unlike the others is still found.
Works with: rig/tunerender.py (the renders), tools/facefit.py (the fit and its face points), tools/facelike.py and
tools/faceshape.py (the checks), rig/human.py (builds the head with its dials), tools/quartercheck.py and
tools/mpbatch.py (the front and three-quarter views' points, one run a round).
"""

import argparse
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import binary_dilation, binary_erosion, binary_fill_holes, binary_opening, label

SETS_FILE = '/sets.json'
EYE_PLACE = 'eye place'
FRONT_ONLY = 'front:'
LIGHT = 'light:'
LIGHT_FILL = 'light:fill'
LIGHT_TILT = 'light:tilt'
LIGHT_YAW = 'light:yaw'
SIDE_ONLY = 'side:'


HERE = os.path.dirname(os.path.abspath(__file__))
RIG = os.path.join(HERE, '..', 'rig')
TUNERENDER = os.path.join(RIG, 'tunerender.py')
FRONT_MARKS = 'front-marks.json'
Q_MARKS, Q_SEG = '/marks.json', '/seg.npz'
sys.path.insert(0, HERE)
from tuneclock import CLOCK
import quartercheck

POINT_LIMIT = 0.04
PAST_WEIGHT = 10.0
MAX_TILT = 15.0
GAIN = 0.003
KEEP_WEIGHT = 3.0
SIDE_PARTS = (
    'likeness',
    'eye',
    EYE_PLACE,
    'forehead',
    'nose',
    'bridge',
    'lips',
    'mouth corner',
    'lip fold',
    'chin',
    'throat',
)
FOREHEAD_FROM, FOREHEAD_HAIR, FOREHEAD_TOP, FOREHEAD_ROWS = 0.25, 0.08, 0.70, 0.1
PROFILE_K = 4.0
FRONT_PARTS = ('features', 'outline', 'nose', 'mouth', 'upper lip', 'lower lip', 'mouth width', 'eyes', 'eye opening')
FRONT_PARTS += ('brows', 'chin width', 'jaw width', 'chin height', 'jaw line')
FRONT_PARTS += ('brow slope', 'brow height')
FRONT_PARTS += ('nose width',)
LIGHTS = [LIGHT_YAW, LIGHT_TILT, LIGHT_FILL]
LIGHT0 = {LIGHT_YAW: 0.333, LIGHT_TILT: 0.714, LIGHT_FILL: 0.2}
FRONT_LIGHTS = ['front:yaw', 'front:tilt', 'front:fill']
SIDE_GAZE = ['side:gaze-in']
EYE_DIALS = ['eye:forward']
SMALLEST = 0.05
HALF = 0.5
PART_DROP, TRADE_GAIN = 0.05, 0.05
JOINT_AIM, JOINT_COST, JOINT_GUARD, JOINT_SHARES = 0.015, 0.02, 0.01, (1.0, 0.6, 0.35)
JOINT_NOISE, JOINT_EYE = 0.005, 0.05
ROUND_GAIN, STALL_ROUNDS = 0.002, 2
TUNE_SECONDS = 7200
STUCK_GAIN, STUCK_ROUNDS = 0.01, 2
SPENT_FILE, STUCK_FILE = 'spent.json', 'stuck.json'
PAST_FILE = 'past-limit.json'
FINE_DIALS = {
    'tune:neck/neck-trans-backward': 0.25,
    'tune:fill': 0.5,
    'tune:mouth/mouth-trans-down': 0.15,
    'tune:mouth/mouth-trans-up': 0.15,
}
LIGHT_ROUNDS = 4
LIGHT_YAWS, LIGHT_FILLS = (0.0, 0.25, 0.5, 0.75, 1.0), (0.2, 0.6, 1.0)
LIGHT_TILTS = (0.714, 0.4)
LIGHT_BLIND = ('eye', EYE_PLACE)
TONE_GRID, TONE_CELL = 4, 200
LEARN_RUNS = 3
LEARN_TOP = 24
EXPLORE_EVERY = 3
WIDE_GAIN = 0.02
SEED_SHARE = 0.5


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
    p.add_argument('--seconds', type=int, default=TUNE_SECONDS, help='the most seconds of rounds (L1528)')
    p.add_argument('--size', type=int, default=768)
    p.add_argument('--samples', type=int, default=16)
    p.add_argument('--jobs', type=int, default=4)
    p.add_argument('--no-joint', dest='joint', action='store_false', help='no joint step after a round (L1439)')
    p.add_argument('--light', action='store_true')
    p.add_argument('--python', default=sys.executable)
    p.add_argument('--learn', help='a .jsonl store of finished tunes: read to steer this one, and this one added to it')
    p.add_argument(
        '--front', help='art.png,art_marks.json,seg.npz: also score a front render, the value the lower of both'
    )
    p.add_argument(
        '--quarter',
        action='append',
        default=[],
        help='art.png,art_marks.json,art_seg.npz,yaw: also score a three-quarter render at that turn (L1431); repeatable',
    )
    p.add_argument(
        '--segmenter', help='selfie_multiclass_256x256.tflite, for the three-quarter renders (with --quarter)'
    )
    p.add_argument('--mp', help='a python with mediapipe, for tools/mpbatch.py on the front renders (with --front)')
    p.add_argument('--landmarker', help='face_landmarker.task, for tools/mpbatch.py (with --front)')
    p.add_argument('--bar', type=float, default=0.95, help='the fit level every part is tuned toward (L1370)')
    p.add_argument('--laid', help="an earlier tune's laid.json: its fit on the art is held, so scores compare (L1385)")
    return p.parse_args(argv)


def learned(store, dials):
    """What earlier tunes in store teach: (runs, each dial's mean gain per run, a seed of the dials most tunes moved)."""
    lines = []
    if store and os.path.exists(store):
        with open(store, encoding='utf-8') as f:
            lines = [json.loads(line) for line in f if line.strip()]
    by = {}
    for r in lines:
        if r['run'] in by:
            q = by[r['run']]
            q['gains'] = {k: q['gains'].get(k, 0.0) + r['gains'].get(k, 0.0) for k in {**q['gains'], **r['gains']}}
            q['dials'], q['end'] = r['dials'], r['end']
        else:
            by[r['run']] = dict(r)
    rows = list(by.values())
    gain = {k: sum(r['gains'].get(k, 0.0) for r in rows) / max(1, len(rows)) for k in dials}
    seed = {}
    for k in dials:
        vals = sorted(r['dials'][k] for r in rows if k in r['dials'])
        if rows and len(vals) >= SEED_SHARE * len(rows) and not k.startswith((LIGHT, FRONT_ONLY, SIDE_ONLY)):
            seed[k] = vals[len(vals) // 2]
    return len(rows), gain, seed


def remember(store, a, log):
    """Adds this tune to store: its start and end scores, the dials it moved and the gain each round's move earned
    (shared among the dials that moved). Numbers only, and a tag from the art's own bytes: no name, no picture."""
    gains = {}
    for b, c in zip(log, log[1:]):
        moved = [k for k in c['x'] if c['x'][k] != b['x'].get(k, 0)]
        for k in moved:
            gains[k] = gains.get(k, 0.0) + (c.get('value', c['score']) - b.get('value', b['score'])) / len(moved)
    with open(a.art, 'rb') as f:
        tag = hashlib.sha256(f.read()).hexdigest()[:12]
    row = {'run': tag, 'start': log[0]['score'], 'end': log[-1]['score'], 'dials': {}, 'gains': gains}
    row['dials'] = {k: v for k, v in log[-1]['x'].items() if not k.startswith((LIGHT, FRONT_ONLY, SIDE_ONLY)) and v}
    with open(store, 'a', encoding='utf-8') as f:
        f.write(json.dumps(row) + '\n')


OPPOSITE = {'incr': 'decr', 'up': 'down', 'in': 'out', 'forward': 'backward', 'convex': 'concave'}
OPPOSITE.update({v: k for k, v in OPPOSITE.items()})


def other_end(k):
    """The dial at the other end of k's slider (mouth-upperlip-volume-incr's is -decr), or None (L1373)."""
    head, _, end = k.rpartition('-')
    return head + '-' + OPPOSITE[end] if head and end in OPPOSITE else None


def one_end(x):
    """The dials with each slider's two ends netted, as MakeHuman's own sliders do: an incr of 0.4 and a decr of 0.4
    on together cancel out and waste the tries that set them, so only their difference is kept, on its own end (L1373)."""
    y = dict(x)
    for k in list(y):
        o = other_end(k)
        if o and o in y and y.get(k, 0) > 0 and y[o] > 0:
            m = min(y[k], y[o])
            y[k], y[o] = round(y[k] - m, 3), round(y[o] - m, 3)
    return y


def dials_of(spec):
    """The head's dial names: the "tune:" keys of the spec it was built from."""
    return sorted(k for k in json.load(open(spec)).get('keys', {}) if k.startswith('tune:'))


def near_scale(cam, r):
    """A function giving how much larger than at the head's centre a body point is drawn by the render's camera
    (L1466): 1 for the flat camera; d over its distance from the camera for one d metres from the centre."""
    d, c = cam.get('dist', 0), np.array(cam['centre'])
    u = np.array([math.sin(r), -math.cos(r), 0.0])
    return (lambda p: d / (d - float((np.asarray(p) - c) @ u))) if d else (lambda p: 1.0)


def lay(a, rdir, idx, art, pts):
    """Lays the render in rdir on the art's canvas by the marked profile points (least squares scale, turn and place);
    returns the laid model (RGBA) and the model's points in the art's pixels, or None when the render is missing."""
    pic = os.path.join(rdir, a.tag + '.png')
    if not os.path.exists(pic):
        return None
    cam = json.load(open(os.path.join(rdir, 'cam.json')))
    V = np.load(os.path.join(rdir, 'body_rest.npy'))
    c, px, res = np.array(cam['centre']), cam['res'] / cam['ortho'], cam['res']
    r = math.radians(cam['views'][a.tag]['yaw'])
    xa = np.array([math.cos(r), math.sin(r), 0.0])

    near = near_scale(cam, r)

    def proj(p):
        """A body point in the render's pixels."""
        k = near(p)
        return np.array([(p - c) @ xa * px * k + res / 2, (c[2] - p[2]) * px * k + res / 2])

    ks = sorted(pts)
    held = [k for k in ks if k not in LAY_SKIP] or ks
    Pm = np.array([proj(V[idx[int(k)]]) for k in held])
    Pa = np.array([pts[k] for k in held], float)
    if getattr(a, 'laid', None) is None:
        mc, ac = Pm.mean(0), Pa.mean(0)
        zm, za = (Pm - mc) @ (1, 1j), (Pa - ac) @ (1, 1j)
        g = np.sum(za * np.conj(zm)) / np.sum(np.abs(zm) ** 2)
        t = float(np.clip(np.angle(g), -math.radians(MAX_TILT), math.radians(MAX_TILT)))
        a.laid = (float(abs(g)), t, mc, ac)
    s, t, mc, ac = a.laid
    rot = np.array([[math.cos(t), -math.sin(t)], [math.sin(t), math.cos(t)]])

    def place(p):
        """A render pixel's place on the art's canvas."""
        return rot @ ((np.asarray(p, float) - mc) * s) + ac

    im = np.asarray(Image.open(pic).convert('RGB')).astype(np.int16)
    m = np.abs(im - im[5, 5]).sum(2) > 18
    rgba = Image.fromarray(np.dstack([im.astype(np.uint8), (m * 255).astype(np.uint8)]))
    inv = rot.T / s
    off = mc - inv @ ac
    can = rgba.transform(
        art.size,
        Image.AFFINE,
        (inv[0, 0], inv[0, 1], off[0], inv[1, 0], inv[1, 1], off[1]),
        resample=Image.BICUBIC,
    )

    def at(k):
        """The body point a mark stands for: most are one face point, a few the middle of two (MODEL_MID)."""
        return V[[idx[i] for i in MODEL_MID.get(k, (int(k),))]].mean(0)

    return can, {k: [float(v) for v in place(proj(at(k)))] for k in ks}


EYE_BOX = (0.30, 0.15, 0.12, 0.10)
EYE_EDGE, EYE_HUE, EYE_LIGHT, EYE_OPEN = 6, 0.60, 0.45, 2
EYE_DARK_HUE, EYE_DARK_TINT, EYE_BLUE = 0.25, 0.15, 0.85
EYE_WALK_ROWS, EYE_WALK_CAP, EYE_SKIN_LIGHT, EYE_MIN_PATCH = (0.45, 0.85), 1.1, 0.60, 12
EYE_DARK_COLOUR, EYE_WHITE = 0.18, 0.66
EYE_DARK_BLUE = 1.1
MODEL_MID = {'61': (61, 57)}
CORNER_REACH = 0.08
LAY_SKIP = ('33', '61')
LIDS, LID_CAP = ('eyefold', 'eye-height', 'chin-prognathism'), 0.4
CHIN_UNDER = 0.08
BRIDGE_CUT, BRIDGE_K = 90, 6.0
THROAT = 0.15


def eye_window(pts, facing, size):
    """The box (x0, y0, x1, y1, in pixels) round the profile's eye corner that the side eye is looked for in."""
    x, y = pts['33']
    h = max(1.0, pts['152'][1] - y)
    fwd, back, up, down = EYE_BOX
    x0, x1 = (x - fwd * h, x + back * h) if facing == 'left' else (x - back * h, x + fwd * h)
    return int(max(0, x0)), int(max(0, y - up * h)), int(min(size[0], x1)), int(min(size[1], y + down * h))


def side_eye(im, pts, facing):
    """The profile's eye opening, its white and iris between the lids: the largest patch round the eye corner far less
    red than the skin and not as dark as the lashes, as (top, bottom, front, back) in pixels, or None when the eye is
    shut (L1374; the opening, not the lashes, since L1376: a shut, bulging eye kept its lashes and scored 0.98). A
    white and an iris split by the lashes' shadow count as one."""
    a = np.asarray(im).astype(float)
    x0, y0, x1, y1 = eye_window(pts, facing, im.size)
    inside = binary_erosion(binary_fill_holes(a[..., 3] > 128), iterations=EYE_EDGE)[y0:y1, x0:x1]
    w = a[y0:y1, x0:x1, :3]
    R, G, B = w[..., 0], w[..., 1], w[..., 2]
    if not inside.any():
        return None
    skin_rg = np.median((R - G)[inside])
    L = w.mean(2)
    blue = B > EYE_BLUE * R
    dark_ok = (blue & (B > EYE_DARK_BLUE * G)) | (
        ((R - G) < EYE_DARK_HUE * np.maximum(R, 1)) & ((R - B) > EYE_DARK_TINT * np.maximum(R, 1))
    )
    skin = np.median(L[inside])
    dark_ok &= np.ptp(w, 2) > EYE_DARK_COLOUR * skin
    pale = (L > EYE_WHITE * skin) | ((L > EYE_LIGHT * skin) & (np.ptp(w, 2) > EYE_DARK_COLOUR * skin))
    seen = inside & (((R - G) < EYE_HUE * skin_rg) | blue) & (pale | dark_ok)
    seen = binary_opening(binary_fill_holes(seen), iterations=EYE_OPEN)
    near, n = label(binary_dilation(seen, iterations=2))
    if not n:
        return None
    groups = [g for g in range(1, n + 1) if (seen & (near == g)).sum() >= EYE_MIN_PATCH] or [1]
    groups = inner(groups, near, seen) or groups
    pick = max(groups, key=lambda g: float((L[seen & (near == g)] ** 2).sum()))
    ys, xs = np.nonzero(seen & (near == pick))
    top, foot = ys.min(), ys.max()
    front, rear = (xs.min(), xs.max()) if facing == 'left' else (xs.max(), xs.min())
    front = iris_front(w, L, inside, skin_rg, top, foot, front, facing, (R, G, B))
    return top + y0, foot + y0, front + x0, rear + x0


def inner(groups, near, seen):
    """The patches that touch no edge of the eye's window (L1533): on a toned head two patches of pale skin behind the
    eye passed the hue and light tests and, larger and brighter, outweighed the eye; both ran into the window's edge,
    and the eye's own patch never did, on the art, the gazed head or the toned head."""
    rim = np.ones(seen.shape, bool)
    rim[1:-1, 1:-1] = False
    return [g for g in groups if not (rim & seen & (near == g)).any()]


def iris_front(w, L, inside, skin_rg, top, foot, front, facing, rgb):
    """The opening's front (L1389): a brown iris is as red as the lashes, so no colour test keeps it; from the white's
    front edge, in the rows between EYE_WALK_ROWS of its height (under the upper lashes), the walk goes forward until
    two pixels in a row are lit skin, and the front is the middle of those rows' ends, at most EYE_WALK_CAP of the
    white's height from where it began."""
    R, G, B = rgb
    lit = inside & (L > EYE_SKIN_LIGHT * np.median(L[inside])) & ((R - G) > EYE_HUE * skin_rg) & (B <= EYE_BLUE * R)
    step = -1 if facing == 'left' else 1
    span = max(1, foot - top + 1)
    cap = int(EYE_WALK_CAP * span)
    ends = []
    for y in range(top + int(EYE_WALK_ROWS[0] * span), top + int(EYE_WALK_ROWS[1] * span) + 1):
        x, run = front, 0
        for _ in range(cap):
            x += step
            if not 0 <= x < w.shape[1]:
                break
            run = run + 1 if lit[y, x] else 0
            if run == 2:
                x -= step
                break
        ends.append(x - step)
    return int(np.median(ends)) if ends else front


def bridge_bend(A, M, pts, facing, h):
    """The bridge, eye corner to the nose's tip, scored by its bend against the art's (L1383): each row's signed gap
    between the two outlines, less a straight line fitted through them (a bridge set back or tipped, which the nose
    part scores, is taken out), and the BRIDGE_CUT percentile of what is left, so a hump or a dip shows."""
    ys, gaps = [], []
    for y in range(int(pts['33'][1]), min(int(pts['4'][1]), A.shape[0] - 1) + 1):
        xa, xm = np.nonzero(A[y])[0], np.nonzero(M[y])[0]
        if len(xa) and len(xm):
            ys.append(y)
            gaps.append(float(xa.min() - xm.min()) if facing == 'left' else float(xa.max() - xm.max()))
    if len(ys) < 3:
        return 0.0
    left = np.array(gaps) - np.polyval(np.polyfit(ys, gaps, 1), ys)
    return round(max(0.0, 1 - BRIDGE_K * float(np.percentile(np.abs(left), BRIDGE_CUT)) / h), 3)


def row_gaps(A, M, facing, gaps, k0, pts, y1):
    for y in range(int(pts[k0][1]), min(y1, A.shape[0] - 1) + 1):
        xa, xm = np.nonzero(A[y])[0], np.nonzero(M[y])[0]
        if len(xa) and len(xm):
            gaps.append(abs((xa.min() - xm.min()) if facing == 'left' else (xa.max() - xm.max())))


def score_spans(A, M, facing, h, out, pts, spans):
    for name, k0, k1, under in spans:
        if k0 not in pts or (k1 and k1 not in pts):
            continue
        gaps = []
        y1 = int(pts[k1 or k0][1] + under * h)
        row_gaps(A, M, facing, gaps, k0, pts, y1)
        out[name] = round(max(0.0, 1 - PROFILE_K * float(np.mean(gaps)) / h), 3) if gaps else 0.0


def forehead_gap(A, M, pts, facing, h, hair):
    """The forehead's score (L1445): the mean gap of the two outlines' front edges over its rows, from FOREHEAD_FROM
    above the eye corner up to the art's hairline, on the scale of the nose and chin; None with too few rows."""
    gaps, deep = [], max(1, int(FOREHEAD_HAIR * h))
    top = max(0, int(pts['33'][1] - FOREHEAD_TOP * h))
    for y in range(int(pts['33'][1] - FOREHEAD_FROM * h), top - 1, -1):
        xa, xm = np.nonzero(A[y])[0], np.nonzero(M[y])[0]
        if not (len(xa) and len(xm)):
            break
        fa, fm = (xa.min(), xm.min()) if facing == 'left' else (xa.max(), xm.max())
        x0, x1 = (fa, fa + deep) if facing == 'left' else (fa - deep + 1, fa + 1)
        if hair is not None and hair[y, max(0, x0) : max(0, x1)].any():
            break
        gaps.append(abs(float(fa - fm)))
    if len(gaps) < FOREHEAD_ROWS * h:
        return None
    return round(max(0.0, 1 - PROFILE_K * float(np.mean(gaps)) / h), 3)


def profile_parts(art, mod, pts, facing, mpts=None, hair=None):
    """The nose (eye corner to under the nose), the lips (under the nose to the lower lip's foot, L1371) and the chin
    (lower lip's foot to the chin's foot) scored on their own
    outline: each row's front-most point in the art and in the laid model, their mean gap over eye to chin height, so
    a stepped bridge or a chin out of the art's line shows though the whole outline passes (L1342)."""
    A, M = np.asarray(art)[..., 3] > 128, np.asarray(mod)[..., 3] > 128
    h = max(1.0, pts['152'][1] - pts['33'][1])
    out = {}
    spans = [('nose', '33', '2', 0), ('lips', '2', '17', 0), ('chin', '17', '152', CHIN_UNDER)]
    if '17' in pts and '152' in pts:
        spans.append(('lip fold', '17', None, (pts['152'][1] - pts['17'][1]) / 2 / h))
        spans.append(('throat', '152', None, THROAT))
    score_spans(A, M, facing, h, out, pts, spans)
    if (
        mpts and '61' in pts and '61' in mpts
    ):
        gap = np.hypot(*(np.array(mpts['61']) - pts['61']))
        out['mouth corner'] = round(max(0.0, 1 - PROFILE_K * float(gap) / h), 3)
    if '4' in pts:
        out['bridge'] = bridge_bend(A, M, pts, facing, h)
    fh = forehead_gap(A, M, pts, facing, h, hair)
    if fh is not None:
        out['forehead'] = fh
    ea, em = side_eye(art, pts, facing), side_eye(mod, pts, facing)
    if ea:
        ha, la = ea[1] - ea[0] + 1, abs(ea[3] - ea[2]) + 1
        if em:
            hm, lm = em[1] - em[0] + 1, abs(em[3] - em[2]) + 1
            out['eye'] = round(max(0.0, 1 - (abs(hm - ha) / ha + abs(lm - la) / la) / 2), 3)
            off = np.mean([abs((em[0] + em[1]) - (ea[0] + ea[1])) / 2, abs((em[2] + em[3]) - (ea[2] + ea[3])) / 2])
            out[EYE_PLACE] = round(max(0.0, 1 - PROFILE_K * float(off) / h), 3)
        else:
            out['eye'] = out[EYE_PLACE] = 0.0
    return out


def same_corner(mod, mpts, pts, facing):
    """The model's eye corner (33) read the way the art's is (L1531): tools/profilemarks.py eye_corner puts the art's
    at the back edge of its side eye's opening, at mid height, while the model's was MediaPipe's landmark on the upper
    lid, about 23 px higher on one face and past the point limit with the eye in place. Kept as it was when the
    model's opening is not found, or is found past CORNER_REACH of the landmark (L1532: on a toned head it found a 13
    by 7 px patch in the iris, or a spot well behind the eye, and the worst point read .173)."""
    box = side_eye(mod, pts, facing)
    if box is None or '33' not in mpts:
        return
    top, foot, _front, rear = box
    at = [float(rear), float(0.5 * (top + foot))]
    h = max(1.0, pts['152'][1] - pts['33'][1]) if '152' in pts else 1.0
    if np.hypot(at[0] - mpts['33'][0], at[1] - mpts['33'][1]) <= CORNER_REACH * h:
        mpts['33'] = at


def score(a, rdir, work, idx, art, pts):
    """Scores one render: {"score", "worst_point", "shape_ok"} (score 0 and not ok when it could not be laid)."""
    laid = lay(a, rdir, idx, art, pts)
    if laid is None:
        return {'score': 0.0, 'worst_point': 1.0, 'shape_ok': False}
    mod, mpts = laid
    same_corner(mod, mpts, pts, a.facing)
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
    p = subprocess.run(fs, capture_output=True, text=True, check=False)
    lines = p.stdout.strip().splitlines()
    ok = bool(lines) and 'PASS' in lines[-1]
    fl = [sys.executable, os.path.join(HERE, 'facelike.py'), files['grey-art'], files['grey-mod'], work + '/fl']
    fl += ['--view', 'side', '--box', a.box, '--skin-only', '--side-marks', am + ',' + mm]
    ig = Image.open(a.hair).convert('L') if a.hair else Image.new('L', art.size, 0)
    ImageDraw.Draw(ig).rectangle(eye_window(pts, a.facing, art.size), fill=255)
    ig.save(os.path.join(work, 'ignore.png'))
    fl += ['--ignore', os.path.join(work, 'ignore.png')]
    subprocess.run(fl, capture_output=True, text=True, check=False)
    rj = os.path.join(work, 'fl', 'facelike-side.json')
    if not os.path.exists(rj):
        return {'score': 0.0, 'worst_point': 1.0, 'shape_ok': False}
    r = json.load(open(rj))
    pp = r.get('points', {})
    hair = np.asarray(Image.open(a.hair).convert('L')) > 128 if a.hair else None
    parts = profile_parts(art, mod, pts, a.facing, mpts, hair)
    tone = tone_gap(art, mod, np.asarray(ig) > 128, a.box)
    res = {
        'tone': tone,
        'score': min(r['score'], *parts.values()),
        'worst_point': max(pp.values()) if pp else 1.0,
        'past': {k: round(v, 3) for k, v in pp.items() if v >= POINT_LIMIT},
        'shape_ok': ok,
    }
    return {**res, 'likeness': r['score'], **parts}


def tone_gap(art, mod, ignore, box):
    """How far the laid model's skin is from the art's in lightness, and in where it is lit and shaded (L1379): the
    mean gap of their mean lightness over a TONE_GRID by TONE_GRID grid of the face box's skin where both have it (the
    hair and the eye's window left out), as a share of 255; 1 when they share too little skin to measure."""
    A, M = np.asarray(art).astype(float), np.asarray(mod).astype(float)
    H, W = ignore.shape
    x0, y0, x1, y1 = (float(v) for v in box.split(','))
    both = np.zeros((H, W), bool)
    both[int(y0 * H) : int(y1 * H), int(x0 * W) : int(x1 * W)] = True
    both &= ~ignore & (A[..., 3] > 128) & (M[..., 3] > 128)
    if not both.any():
        return 1.0
    la, lm = A[..., :3].mean(2), M[..., :3].mean(2)
    ys, xs = np.nonzero(both)
    yl = np.linspace(ys.min(), ys.max() + 1, TONE_GRID + 1).astype(int)
    xl = np.linspace(xs.min(), xs.max() + 1, TONE_GRID + 1).astype(int)
    gaps = []
    for r in range(TONE_GRID):
        for c in range(TONE_GRID):
            cell = both[yl[r] : yl[r + 1], xl[c] : xl[c + 1]]
            if cell.sum() >= TONE_CELL:
                ga, gm = la[yl[r] : yl[r + 1], xl[c] : xl[c + 1]], lm[yl[r] : yl[r + 1], xl[c] : xl[c + 1]]
                gaps.append(abs(ga[cell].mean() - gm[cell].mean()))
    return round(float(np.mean(gaps)) / 255, 4) if gaps else 1.0


def refused(r):
    """0 for a set inside the limits; else 1, plus how far past them it is, so a start just outside is walked in."""
    if r['shape_ok'] and r['worst_point'] < POINT_LIMIT:
        return 0.0
    return 1.0 + PAST_WEIGHT * max(0.0, r['worst_point'] - POINT_LIMIT) + (0.0 if r['shape_ok'] else 0.5)


def front_score(a, rdir, work):
    """One front render's parts that the dials move (its points read by the round's one tools/mpbatch.py run, then
    tools/frontcheck.py); {} when it fails."""
    art, marks, seg = a.front.split(',')
    pic, rm = os.path.join(rdir, 'front.png'), os.path.join(work, FRONT_MARKS)
    if not os.path.exists(pic) or not os.path.exists(rm):
        return {}
    cmd = [sys.executable, os.path.join(HERE, 'frontcheck.py'), art, marks, pic, rm, work + '/fc', '--hairseg', seg]
    subprocess.run(cmd + ['--despill'], capture_output=True, check=False)
    rj = os.path.join(work, 'fc', 'parts.json')
    if not os.path.exists(rj):
        return {}
    r = json.load(open(rj))
    return {
        k: float(r[k]) for k in FRONT_PARTS + ('skin colour',)
    }


def shortfall(parts, bar, kept=()):
    """How far, all told, the parts fall short of the bar (L1370): a set is better when the sum is smaller, so a step
    that lifts one part by losing more on another is refused, and parts above the worst still count. A part in kept,
    one that has passed during the tune, costs KEEP_WEIGHT times as much below the bar (L1381)."""
    return sum((KEEP_WEIGHT if k in kept else 1.0) * max(0.0, bar - v) for k, v in parts.items())


def weigh_light(a, r, skin):
    if a.tone:
        r['value'] += -r.get('tone', 1.0) - (max(0.0, a.bar - skin) if a.front else 0.0)


QUARTER_ART = {}


def quarter_renders(a, sets, work, env):
    """Each set rendered at each --quarter turn (one Blender run a view, the set's view:yaw). Returns each view's
    work folder and the renders whose points and classes the round's one MediaPipe run reads."""
    dirs, items = [], []
    for j, q in enumerate(a.quarter):
        qw = os.path.join(work, 'q%d' % j)
        os.makedirs(qw)
        with open(os.path.join(qw, 'sets.json'), 'w', encoding='utf-8') as fo:
            json.dump([{**s, 'view:yaw': float(q.split(',')[3])} for s in sets], fo)
        cmd = [a.python, TUNERENDER, '--', a.blend, qw, str(a.size), 'quarter', '0']
        subprocess.run(cmd + [os.path.join(qw, 'sets.json')], env=env, capture_output=True, check=False)
        dirs.append(qw)
        for i in range(len(sets)):
            d = os.path.join(qw, str(i))
            items.append({'pic': d + '/quarter.png', 'marks': d + Q_MARKS, 'seg': d + Q_SEG})
    return dirs, items


def read_marks(a, work, items):
    """Every front and three-quarter render's points (and the three-quarter ones' classes) in one MediaPipe run
    (tools/mpbatch.py, L1441): a run started once a front render spent a few seconds each loading MediaPipe."""
    items = [it for it in items if os.path.exists(it['pic'])]
    if not items:
        return
    with open(os.path.join(work, 'marks.json'), 'w', encoding='utf-8') as fo:
        json.dump(items, fo)
    cmd = [a.mp, os.path.join(HERE, 'mpbatch.py'), os.path.join(work, 'marks.json'), '--landmarker', a.landmarker]
    cmd += ['--segmenter', a.segmenter] if a.quarter else []
    subprocess.run(cmd, capture_output=True, check=False)


def quarter_art(q):
    """A three-quarter art's points and classes, read once a tune."""
    art, marks, seg = q.split(',')[:3]
    if art not in QUARTER_ART:
        QUARTER_ART[art] = (np.array(json.load(open(marks))['pts'], float), np.squeeze(np.load(seg)['cat']))
    return QUARTER_ART[art]


def quarter_score(a, dirs, i):
    """One set's three-quarter parts and outline bands (tools/quartercheck.py at each view's fixed turn), named
    "3/4 <view> <part>"; a view whose render has no face points or classes scores 0."""
    out = {}
    for j, q in enumerate(a.quarter):
        A, acat = quarter_art(q)
        d = os.path.join(dirs[j], str(i))
        if not (os.path.exists(d + Q_MARKS) and os.path.exists(d + Q_SEG)):
            out['3/4 %d' % j] = 0.0
            continue
        Rp = np.array(json.load(open(d + Q_MARKS))['pts'], float)
        fit = quartercheck.steady_miss(A, Rp)[1]
        res = quartercheck.measure(A, acat, Rp, np.squeeze(np.load(d + Q_SEG)['cat']), fit)[0]
        out.update({'3/4 %d %s' % (j, k): v for k, v in res.items()})
    return out


def hold_quarters(a, r, held, qdirs, i):
    """Each three-quarter view's parts held with the set's others (L1431): the set's score is its views' lowest."""
    qp = quarter_score(a, qdirs, i)
    r['quarter'] = min(qp.values()) if qp else 0.0
    r['score'] = min(r['score'], r['quarter'])
    held.update(qp or {'3/4': 0.0})


def render(a, sets, work, idx, art, pts):
    """Renders every set of dials in one Blender run and scores each. A set's value is less the more its parts fall
    short of the bar, all told (L1370), and a refused set's is lower still. With --front each set is rendered from the
    front too: its score is the lower of the side's and the front's, and the front's parts count in its value."""
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work)
    json.dump(sets, open(work + SETS_FILE, 'w'))
    env = dict(os.environ, SAMPLES=str(a.samples), **({'POSE': a.pose} if a.pose else {}))
    cmd = [a.python, TUNERENDER, '--', a.blend, work, str(a.size), a.tag, str(a.yaw)]
    subprocess.run(cmd + [work + SETS_FILE], env=env, capture_output=True, check=False)
    fwork, items = os.path.join(work, 'front'), []
    if a.front:
        cmd = [a.python, TUNERENDER, '--', a.blend, fwork, str(a.size), 'front', '0']
        subprocess.run(cmd + [work + SETS_FILE], env=env, capture_output=True, check=False)
        for i in range(len(sets)):
            os.makedirs(os.path.join(work, 's%d' % i), exist_ok=True)
            pic, rm = os.path.join(fwork, str(i), 'front.png'), os.path.join(work, 's%d' % i, FRONT_MARKS)
            items.append({'pic': pic, 'marks': rm})
    qdirs, qitems = quarter_renders(a, sets, work, env) if a.quarter else ([], [])
    read_marks(a, work, items + qitems)
    for q in a.quarter:
        quarter_art(q)

    def one(i):
        """Scores set i of this render."""
        return score_set(a, i, work, fwork, qdirs, (idx, art, pts))

    first = [one(0)] if sets and getattr(a, 'laid', None) is None else []
    with ThreadPoolExecutor(max(1, a.jobs)) as pool:
        return first + list(pool.map(one, range(len(first), len(sets))))


def score_set(a, i, work, fwork, qdirs, side):
    """One rendered set's score: the side's parts, the front's and each three-quarter view's held together; its value
    is less the more they fall short of the bar, all told, and a refused set's is lower still."""
    r = score(a, os.path.join(work, str(i)), os.path.join(work, 's%d' % i), *side)
    held = {k: r[k] for k in SIDE_PARTS if k in r} or {'side': r['score']}
    if a.tone:
        held = {k: v for k, v in held.items() if k not in LIGHT_BLIND} or {'side': r['score']}
    skin = 0.0
    if a.front:
        r['side'] = r['score']
        fp = front_score(a, os.path.join(fwork, str(i)), os.path.join(work, 's%d' % i))
        skin = fp.pop('skin colour', 0.0)
        r['front'] = min(fp.values()) if fp else 0.0
        r['score'] = min(r['side'], r['front'])
        held.update({'front ' + k: v for k, v in fp.items()} if fp else {'front': 0.0})
    if a.quarter:
        hold_quarters(a, r, held, qdirs, i)
    r['parts'] = {k: round(v, 4) for k, v in held.items()}
    r['short'] = round(shortfall(held, a.bar, a.kept), 4)
    r['passing'] = sorted(k for k, v in held.items() if v >= a.bar)
    r['refused'] = refused(r)
    r['value'] = -r['short'] - r['refused']
    weigh_light(a, r, skin)
    return r


def light_text(x):
    """The light dials' values, for the log line."""
    return ', '.join('%s %.3f' % (k, v) for k, v in sorted(x.items()) if k.startswith((LIGHT, FRONT_ONLY, SIDE_ONLY)))


def trades_away(r, best):
    """True when a set drops one part by more than PART_DROP for a value gain under TRADE_GAIN (L1411)."""
    was = best.get('parts', {})
    drop = max((was[k] - v for k, v in r.get('parts', {}).items() if k in was), default=0.0)
    return drop > PART_DROP and r['value'] - best['value'] < TRADE_GAIN


def note_moves(c, moved, x):
    for k, v in c.items():
        if x.get(k) != v and k not in moved:
            moved[k] = v


def one_dial_moves(best, sets, res, x):
    """The round's sets that move one dial, are refused no more than the best (L1530) and have every part: (dial, its move, parts change)."""
    names, b, moves = sorted(best.get('parts', {})), best.get('parts', {}), []
    for c, r in zip(sets, res):
        d = {k: c.get(k, 0) - x.get(k, 0) for k in set(c) | set(x) if c.get(k, 0) != x.get(k, 0)}
        if len(d) == 1 and r['refused'] <= best['refused'] and all(p in r.get('parts', {}) for p in names):
            k, v = next(iter(d.items()))
            moves.append((k, v, np.array([r['parts'][p] - b[p] for p in names])))
    return names, moves


def joint_solve(a, best, names, moves, miss=None):
    """Each move's share (0 to 1) of the mix with the least weighted shortfall, as straight lines predict it (plus
    miss, the last mix's real scores less its lines, when given), each dial's shares summing to no more than 1, no
    part at the bar falling under it and no other part falling by more than JOINT_GUARD; None when scipy is missing
    or nothing is solved."""
    try:
        from scipy.optimize import linprog
    except ImportError:
        print('facetune: no scipy here, so no joint step (L1439)')
        return None
    b = np.array([best['parts'][p] for p in names])
    w = np.array([KEEP_WEIGHT if p in a.kept else 1.0 for p in names])
    n, m = len(moves), len(names)
    M = np.array([q[2] for q in moves]).T
    dials = sorted({q[0] for q in moves})
    D = np.zeros((len(dials), n + m))
    for j, q in enumerate(moves):
        D[dials.index(q[0]), j] = 1.0
    floor = np.where(b >= a.bar, a.bar, b - JOINT_GUARD)
    start = b if miss is None else b + miss
    A = np.vstack([np.c_[-M, -np.eye(m)], np.c_[-M, np.zeros((m, m))], D])
    u = np.concatenate([start - (a.bar + JOINT_AIM), start - floor, np.ones(len(dials))])
    c = np.r_[np.full(n, JOINT_COST), w]
    sol = linprog(c, A_ub=A, b_ub=u, bounds=[(0, 1)] * n + [(0, None)] * m, method='highs')
    return sol.x[:n] if sol.success else None


def joint_sets(x, moves, t):
    """The joint mix at each of JOINT_SHARES of its solved size, each dial kept within 0 to 1 and a lid's cap."""
    out = []
    for f in JOINT_SHARES:
        y = dict(x)
        for (k, v, _), tj in zip(moves, t):
            if tj > 0.05:
                y[k] = min(max(y.get(k, 0) + f * tj * v, 0.0), 1.0)
                if any(w in k for w in LIDS):
                    y[k] = min(y[k], LID_CAP)
        y = one_end({k: round(float(v), 3) for k, v in y.items()})
        if y != x and y not in out:
            out.append(y)
    return out


def guarded(a, r, best):
    """True when no part at the bar fell more than JOINT_NOISE under it and no other part fell by more than
    JOINT_GUARD, the side eye by JOINT_EYE (L1439, L1443)."""
    was = best.get('parts', {})
    for k, v in r.get('parts', {}).items():
        if k not in was:
            continue
        if was[k] >= a.bar:
            floor = a.bar - JOINT_NOISE
        else:
            floor = was[k] - (JOINT_EYE if k == 'eye' else JOINT_GUARD)
        if v < floor:
            return False
    return True


def joint_miss(best, names, moves, t, r):
    """The full share's real scores less its straight lines' prediction, part by part (L1443)."""
    b = np.array([best['parts'][p] for p in names])
    M = np.array([q[2] for q in moves]).T
    real = np.array([r.get('parts', {}).get(p, np.nan) for p in names])
    return np.nan_to_num(real - (b + M @ t))


def joint_step(a, art, best, idx, pts, sets, res, work, x):
    """The joint step's best set and result (L1439), or None when it found nothing guarded."""
    names, moves = one_dial_moves(best, sets, res, x)
    t = joint_solve(a, best, names, moves) if len(moves) > 1 and names else None
    tries = joint_sets(x, moves, t) if t is not None else []
    if not tries:
        return None
    res = render(a, tries, work, idx, art, pts)
    t2 = joint_solve(a, best, names, moves, joint_miss(best, names, moves, t, res[0]))
    again = [c for c in (joint_sets(x, moves, t2) if t2 is not None else []) if c not in tries]
    if again:
        res, tries = res + render(a, again, work, idx, art, pts), tries + again
    got = [(r, c) for r, c in zip(res, tries) if r['refused'] <= best['refused'] and guarded(a, r, best)]
    return max(got, key=lambda q: q[0]['value']) if got else None


def best_of_round(a, art, best, idx, pts, sets, work, x):
    res = render(a, sets, work, idx, art, pts)
    pick = pick_of_round(a, art, best, idx, pts, sets, res, work, x)
    joint = joint_step(a, art, best, idx, pts, sets, res, work, x) if a.joint and not a.tone else None
    if joint and joint[0]['value'] > max(pick[1]['value'], best['value'] + GAIN):
        print("facetune: joint step %.3f against the round's pick %.3f" % (joint[0]['value'], pick[1]['value']))
        return joint[1], joint[0], True
    return pick


def pick_of_round(a, art, best, idx, pts, sets, res, work, x):
    top = [
        q
        for q in sorted(zip(res, sets), key=lambda q: -q[0]['value'])
        if q[0]['value'] > best['value'] + GAIN and not trades_away(q[0], best)
    ]
    if not top:
        return x, best, False
    moved = {}
    for _, c in top[:3]:
        note_moves(c, moved, x)
    if len(moved) > 1:
        both = one_end({**x, **moved})
        rb = render(a, [both], work, idx, art, pts)[0]
        if rb['value'] > top[0][0]['value']:
            return both, rb, True
    return top[0][1], top[0][0], True


def dial_steps(k, sets, step, x):
    f = FINE_DIALS.get(k, 1.0)
    tries = (step * f, -step * f) + ((step * f * HALF, -step * f * HALF) if x.get(k, 0) else ())
    for s in tries:
        v = round(x.get(k, 0) + s, 3)
        o = other_end(k)
        if s > 0 and any(w in k for w in LIDS) and x.get(k, 0) + s > LID_CAP + 1e-6:
            continue
        if s > 0 and o and x.get(o, 0) > 0:
            c = one_end({**x, k: v})
        elif 0 <= v <= 1 and v != x.get(k, 0):
            c = {**x, k: v}
        else:
            continue
        if c != x and c not in sets:
            sets.append(c)


def step_round(a, x, best, step, dials, work, idx, art, pts):
    """One round: every one-dial step either way (half steps too on a moved dial), then the best three together;
    returns the new dials and best."""
    sets = []
    for k in dials:
        dial_steps(k, sets, step, x)
    return best_of_round(a, art, best, idx, pts, sets, work, x)


def start_dials(a):
    lights = (LIGHTS + (FRONT_LIGHTS if a.front else [])) if a.light else []
    dials = dials_of(a.spec) + lights + SIDE_GAZE + EYE_DIALS
    front0 = {FRONT_ONLY + k[6:]: v for k, v in LIGHT0.items()} if a.light and a.front else {}
    x = one_end({**(LIGHT0 if a.light else {}), **front0, **(json.load(open(a.start)) if a.start else {})})
    return dials, lights, x


def report_round(a, before, best, flat, rnd, step):
    if a.laid:
        s, t, mc, ac = a.laid
        fit = {'scale': s, 'turn': t, 'model': [float(v) for v in mc], 'art': [float(v) for v in ac]}
        json.dump(fit, open(os.path.join(a.out, 'laid.json'), 'w'), indent=1)
    both = ' (side %.3f, front %.3f)' % (best['side'], best['front']) if a.front else ''
    both += ', 3/4 %.3f' % best['quarter'] if a.quarter else ''
    both += ', short of the bar by %.3f in all' % best['short']
    print(
        'facetune: round %d score %.3f%s worst point %.3f step %.2f'
        % (rnd, best['score'], both, best['worst_point'], step),
        flush=True,
    )
    flat = flat + 1 if best['value'] - before < ROUND_GAIN else 0
    return flat


def finish(a, best, log):
    if a.learn and not best['refused'] and len(log) > 1:
        remember(a.learn, a, log)
    if best['refused']:
        past = best.get('past', {})
        text = ', '.join('%s at %.3f' % kv for kv in sorted(past.items())) or 'the outline'
        print('facetune: no set inside the outline and the %.2f point limit: %s' % (POINT_LIMIT, text))
        json.dump(past, open(os.path.join(a.out, PAST_FILE), 'w'), indent=1)
        return 2
    return 0


def report_start(a, best, dials, gain, log, steer):
    top = sorted(dials, key=lambda k: -gain[k])[:LEARN_TOP] if steer else dials
    a.kept = tuple(best.get('passing', ()))
    parts = ', '.join('%s %.3f' % (k, best[k]) for k in SIDE_PARTS if k in best)
    print('facetune: start %.3f (%s), worst point %.3f' % (best['score'], parts, best['worst_point']), flush=True)
    zero = [k for k in SIDE_PARTS if best.get(k) == 0]
    if zero:
        print("facetune: %s score exactly 0: check the art's cut-out and marks before trusting them" % ', '.join(zero))
    if best['refused']:
        print('facetune: the start fails the outline or a profile point is past %.2f: tuning it in' % POINT_LIMIT)
    if not a.rounds:
        json.dump(log, open(os.path.join(a.out, 'tune.json'), 'w'), indent=1)
    return top


def tune_light(a, art, idx, lights, log, pts, step, work, x):
    a.tone = True
    looks = [x] + [
        {**x, LIGHT_YAW: yw, LIGHT_FILL: fl, LIGHT_TILT: tl}
        for tl in LIGHT_TILTS
        for yw in LIGHT_YAWS
        for fl in LIGHT_FILLS
    ]
    front, a.front, quarter, a.quarter = a.front, False, a.quarter, []
    res = render(a, looks, work, idx, art, pts)
    a.front, a.quarter = front, quarter
    x = looks[max(range(len(looks)), key=lambda j: res[j]['value'])]
    best = render(a, [x], work, idx, art, pts)[0]
    for _rnd in range(LIGHT_ROUNDS):
        x, best, moved = step_round(a, x, best, step, lights, work, idx, art, pts)
        step = step if moved else round(step / 2, 3)
        if step < SMALLEST:
            break
    a.tone, step = False, a.step
    best = render(a, [x], work, idx, art, pts)[0]
    log.append({'round': 'light', 'step': step, 'x': x, **best})
    print('facetune: light set (%s), lightness gap %.3f' % (light_text(x), best['tone']), flush=True)
    return x, best, step


def tuned_out(step, flat):
    if step < SMALLEST:
        return True
    if flat >= STALL_ROUNDS:
        print('facetune: %d rounds in a row gained under %.3f: stopping' % (flat, ROUND_GAIN), flush=True)
        return True
    return False


def spent_wide(wide, gain):
    return wide and gain < WIDE_GAIN


def explores(rnd, wide_done):
    return rnd % EXPLORE_EVERY == EXPLORE_EVERY - 1 and not wide_done


def spent_before(a):
    """The rounds and seconds an earlier run of this tune spent (L1528): only a tune taken up from its best counts
    them."""
    f = os.path.join(a.out, SPENT_FILE)
    if not (a.start and os.path.exists(f)):
        return {'rounds': 0, 'seconds': 0}
    with open(f, encoding='utf-8') as fi:
        return json.load(fi)


def keep_spent(a, spent):
    """The rounds and seconds spent so far, written for a later run of this tune."""
    with open(os.path.join(a.out, SPENT_FILE), 'w', encoding='utf-8') as fo:
        json.dump(spent, fo)


def out_of_time(a, spent, took):
    """Whether the next round would run past the tune's seconds, guessed at the longest round so far (L1530): a
    steered round that finds nothing tries every dial again, so one guessed at 695 s took 3,324."""
    if spent['seconds'] + max(took.values(), default=0) <= a.seconds:
        return False
    print('facetune: %d of %d seconds spent: stopping' % (spent['seconds'], a.seconds), flush=True)
    return True


def moved_under_bar(a, was, now):
    """The parts under the bar before a round that rose by STUCK_GAIN in it."""
    old, new = was.get('parts', {}), now.get('parts', {})
    return [k for k, v in old.items() if v < a.bar and new.get(k, v) - v >= STUCK_GAIN]


def report_stuck(a, first, best):
    """The parts under the bar that never rose by STUCK_GAIN over the whole tune, printed and kept in STUCK_FILE."""
    start, end = first.get('parts', {}), best.get('parts', {})
    stuck = {k: [start[k], end.get(k, start[k])] for k in start if end.get(k, start[k]) < a.bar}
    stuck = {k: v for k, v in stuck.items() if v[1] - v[0] < STUCK_GAIN}
    with open(os.path.join(a.out, STUCK_FILE), 'w', encoding='utf-8') as fo:
        json.dump(stuck, fo, indent=1)
    if stuck:
        text = ', '.join('%s at %.3f' % (k, v[1]) for k, v in sorted(stuck.items(), key=lambda kv: kv[1][1]))
        print('facetune: tuning cannot move: %s' % text, flush=True)


def counted(a, S, was, best, wide, t0):
    """A finished round counted (L1528): its seconds and the tune's spent kept for a later run, and whether it
    lifted a part under the bar. True when the tune is stuck."""
    S.took[wide] = round(CLOCK.now() - t0)
    S.spent = {'rounds': S.spent['rounds'] + 1, 'seconds': S.spent['seconds'] + S.took[wide]}
    keep_spent(a, S.spent)
    S.stuck = 0 if moved_under_bar(a, was, best) else S.stuck + 1
    return stuck_out(a, S.stuck)


def saved(a, log, x):
    """The tune's rows and its best dials written after a round."""
    json.dump(log, open(os.path.join(a.out, 'tune.json'), 'w'), indent=1)
    json.dump(x, open(os.path.join(a.out, 'best.json'), 'w'), indent=1)


def stuck_out(a, stuck):
    """Whether STUCK_ROUNDS rounds in a row lifted no part under the bar."""
    if stuck < STUCK_ROUNDS:
        return False
    print('facetune: %d rounds in a row lifted no part under %.2f by %.2f: stopping' % (stuck, a.bar, STUCK_GAIN))
    return True


def next_step(a, best, step, moved):
    """The next round's step (halved when this one moved nothing), with the parts now passing held (L1381)."""
    a.kept = tuple(sorted(set(a.kept) | set(best.get('passing', ()))))
    return step if moved else round(step / 2, 3)


def lit(a, art, best, dials, idx, lights, log, pts, step, work, x):
    """The light first, then held (L1379): the shape's rounds never move it. Returns x, best, step and the shape's
    dials."""
    if not lights:
        return x, best, step, dials
    x, best, step = tune_light(a, art, idx, lights, log, pts, step, work, x)
    return x, best, step, [k for k in dials if k not in lights]


def tune_rounds(a, art, best, dials, gain, idx, lights, pts, steer, work, x):
    log, step = [{'round': -1, 'step': a.step, 'x': x, **best}], a.step
    x, best, step, dials = lit(a, art, best, dials, idx, lights, log, pts, step, work, x)
    top = report_start(a, best, dials, gain, log, steer)
    flat, last_wide = 0, False
    wide_done = False
    S, first = SimpleNamespace(spent=spent_before(a), took={}, stuck=0), best
    for rnd in range(S.spent['rounds'], a.rounds):
        t0, before, was = CLOCK.start().now(), best['value'], best
        wide = not steer or explores(rnd, wide_done)
        if out_of_time(a, S.spent, S.took):
            break
        x, best, moved = step_round(a, x, best, step, dials if wide else top, work, idx, art, pts)
        was_wide, last_wide = last_wide, wide
        if not moved and not wide and not was_wide:
            x, best, moved = step_round(a, x, best, step, dials, work, idx, art, pts)
        step = next_step(a, best, step, moved)
        log.append({'round': rnd, 'step': step, 'x': x, **best, 'seconds': round(CLOCK.now() - t0)})
        saved(a, log, x)
        flat = report_round(a, before, best, flat, rnd, step)
        wide_done = wide_done or spent_wide(steer and wide, best['value'] - before)
        if counted(a, S, was, best, wide, t0) or tuned_out(step, flat):
            break
    if a.rounds:
        report_stuck(a, first, best)
    shutil.rmtree(work, ignore_errors=True)
    return finish(a, best, log)


def tune_face(a, art, idx):
    mk = json.load(open(a.marks))
    pts = {**mk['pts'], **mk.get('extra', {})}
    dials, lights, x = start_dials(a)
    work = os.path.join(a.out, 'work')
    runs, gain, seed = learned(a.learn, dials)
    steer = runs >= LEARN_RUNS
    if steer and seed and not a.start:
        starts = [x, {**x, **seed}]
        res = render(a, starts, work, idx, art, pts)
        kept = res[1]['value'] > res[0]['value']
        best, x = res[int(kept)], starts[int(kept)]
        print('facetune: learned from %d tunes; the learned start %s' % (runs, 'kept' if kept else 'not better, left'))
    else:
        best = render(a, [x], work, idx, art, pts)[0]
    return tune_rounds(a, art, best, dials, gain, idx, lights, pts, steer, work, x)


def main(argv):
    """Runs the search and writes its answers."""
    a = parse(argv)
    held_fit = json.load(open(a.laid)) if a.laid else None
    a.tone, a.kept, a.laid = False, (), None
    if held_fit:
        a.laid = (held_fit['scale'], held_fit['turn'], np.array(held_fit['model']), np.array(held_fit['art']))
    if a.quarter and not (a.mp and a.landmarker and a.segmenter):
        print('facetune: --quarter needs --mp, --landmarker and --segmenter')
        return 1
    qfiles = tuple(f for q in a.quarter for f in q.split(',')[:3])
    for f in (a.spec, a.blend, a.art, a.marks, a.fit) + ((a.hair,) if a.hair else ()) + qfiles:
        if not os.path.exists(f):
            print('facetune: no file %s' % f)
            return 1
    os.makedirs(a.out, exist_ok=True)
    idx = json.load(open(a.fit))['idx']
    art = Image.open(a.art).convert('RGBA')
    return tune_face(a, art, idx)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
