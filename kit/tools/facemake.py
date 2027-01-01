"""tools/facemake.py - one command from a person's art to a built, painted and tuned realistic face that has passed the
face gate (L1315): every step of the face route in order, each step's answer kept so a rerun starts where the last
stopped, and a report that says what passed and what is owed.

    python3 tools/facemake.py <person.json> <work_dir> [--from step] [--rounds n, the level's most] [--no-tune]

person.json: {"spec": the base spec (rig/human.py: gender, age, skin, hair, lashes; "auto" for the hair's style or
colour, or the skin tone, reads them from the art), or {"female": spec, "male": spec} picked by "readme" (the
person's README, which names man or woman and the age), "front": {"art": picture,
"box": [x0, y0, x1, y1] (the front face on it, pixels; optional)}, "side": {"box": the profile's head on the same
picture (pixels), "facing": "left" or "right", "marks": hand-marked side_marks.json in the box's own pixels (optional:
tools/profilemarks.py finds them)}, "quarters": [{"art": a three-quarter picture, "box": its face (pixels; optional)},
...] (optional: each is held to the bar at the gate by tools/quartercheck.py, L1429), "sides": [{"art": another
profile, the other side's (or the same side's again), "facing", "box" and "marks" as "side" has them}, ...] (optional:
each is scored at the gate as the side is, and the side's score is the lowest of all of them, L1432),
"bpy": a python with Blender's bpy and scipy, "mp": a python with mediapipe, "landmarker": face_landmarker.task,
"segmenter": selfie_multiclass_256x256.tflite, "data": MakeHuman's data folder}. Paths are as given (absolute is best).
Flow: the steps (STEPS, each writes into work_dir and is skipped when its answer is there): marks (the art's 478 face
points and hair masks, and the profile cut out of the same picture: the segmenter's background made clear), look (the
spec's "auto" values from the art: HAIRS by the hair's height, length and how much is gathered behind the ear; the
README's gender and age; written as look.json, which every later step builds from), base (the
unfitted body built and rendered from the front, its points), profile (the side points: given, or found; a refused
find stops here and asks for hand marks), fit (tools/facefit.py, front and profile), build (the fitted spec with a
tune:<target> shape key per specs/face-dials.json target, built), paint (tools/facebake.py, tools/hairspot.py must
pass, tools/irispaint.py, rig/applyface.py), pose (the art's expression from the blendshape scores, art less render,
over POSE_MIN), camera (the art's camera distance from the front parts, L1466), tune (tools/facetune.py on the side
and the front, with the light), match (tools/profilematch.py sculpts the side profile onto the art's own outline,
L1460; tools/quartermatch.py the far cheek onto each three-quarter art's, kept when the front holds, L1462), gaze
(tools/eyegaze.py turns the eyes to the art's gaze), brow (tools/facebrow.py moves the drawn brows' paint to the art's
on the shaped head, L1497), tone (tools/skintone.py brings the skin to the art's colour),
gate (the best dials set on
the newest blend, a front render, every part of tools/frontcheck.py, each three-quarter art's parts and outline
bands from tools/quartercheck.py, and the side score from the tuner).
Writes work_dir/report.json: {"front", "side", "bars", "pass", "owed", "steps"} and prints a line a step. Exit 0 when
the gate passes (every front and three-quarter part and the side at the person's fit level, "level" in person.json, LEVEL when
none), 1 when a step fails, 3 when the face misses a bar or the profile points need hand marks.

A spec with no lashes gets a CC0 lash set in the look step, darker than the hair: every real face has them, and a bare
lid lost the side score's eye line (the first close-up test person). The set is the one whose lash line reads nearest the
art's (specs/lash-styles.json, L1347); LASHES when the art's eyes cannot be read.
Works with: tools/mpmarks.py, tools/hairseg.py, tools/profilemarks.py, tools/facefit.py, rig/human.py,
rig/tunerender.py, tools/facebake.py, tools/hairspot.py, tools/irispaint.py, rig/applyface.py, tools/facetune.py,
tools/frontcheck.py, tools/quartercheck.py, tools/eyecheck.py, rig/eyedome.py, rig/lidclear.py, tools/facebrow.py.
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from types import SimpleNamespace

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import facebrow
import facesettle
import facewidth
import facewing
import irispaint
import lashfit
from facetune import SIDE_PARTS, near_scale

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fitlevel import bar as level_bar, rounds as level_rounds
from bandread import read_band
from quartercheck import TURN_NEAR, facing as quarter_facing, steady_miss

JSON = '.json'
ART_MARKS = 'art-marks.json'
EYES_PNG = 'eyes.png'
BASE_MARKS = 'base-marks.json'
BEST_SET = 'best-set.json'
HEAD = '/painted.blend'
PAINTED_FILE = 'build' + HEAD
BUILT_FILE = 'build/rigged.blend'
FACE_FILE = 'face.png'
FIT_FILE = 'fit.json'
FRONT_FILE = 'front.png'
HAIR_TOOL = 'hairseg.py'
HUMAN_TOOL = 'human.py'
RENDER_MARKS = 'marks.json'
LOOK_FILE = 'look.json'
MARKS_TOOL = 'mpmarks.py'
PAINTED_NAME = 'painted.blend'
POSE_FILE = 'pose.json'
HAIR_MAP = 'seg.npz'
TUNE_TOOL = 'facetune.py'
SIDE_CROP = 'side-crop.png'
SIDE_HAIR = 'side-hair.png'
SIDE_MARKS = 'side-marks.json'
SIDE_FILE = 'side.png'
FITTED_SPEC = 'spec-t.json'
BEST_FILE = 'tune/best.json'
TUNE_LAID = 'tune/laid.json'
CAMERA_FILE = 'camera.json'
CAM_TRY = (0.7, 0.85, 1.0, 1.2, 1.5, 2.0)
MATCHED = 'matched'
MATCHED_SCORES = MATCHED + '/profilematch.json'
FRONT_SLACK = 0.005
SET_LATER = ('eye opening', 'gaze', 'skin colour', 'iris colour', 'eye white colour', *facebrow.LATER)
SHAPED = ('gazed', MATCHED)
TUNE_RENDERER = 'tunerender.py'


KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STEPS = 'marks look base profile fit build paint pose camera tune match gaze brow tone hair gate'.split()
HAIR_TALL, HAIR_LONG, HAIR_BOB, HAIR_TIED, HAIR_TAIL = 0.7, 0.6, -0.15, 0.12, 0.28
LASHES = 'mindfront_eyelashes_05'
HAIRS = {'tall': 'afro01', 'long': 'long01', 'bob': 'bob01', 'gathered': 'ponytail01', 'short': 'short02'}
LEVEL = 'realistic'
TONE_PASSES = 2
EYE_TONE_PASSES = 1
HAIR_PASSES = 2
PICK_VIEW = ('512', 4)
HAIR_LICENCES = ('CC0', 'CC-BY')
GAZE_PASSES = 2
BEARD_DARK, BEARD_SHARE = 0.6, 0.4
BEARD_ROUGH = 2.0
LID_SIDES = ('Right', 'Left')
LID_GAIN = ((-0.33, -0.15), (-0.15, -0.33))
LID_WIDE = 3.3
LID_RANGE = (-0.3, 0.8)
LID_SLACK = 0.01
LID_PASSES = 4
LID_VALUES = 'lid-values.json'
LIDCLEAR_FILE = 'lidclear.json'
CLEAR_KEY = 'lidclear'
LIDS_FILE = 'lids.json'
POSE_MIN = 0.05
TUNE_BACK, TUNE_UP = 1.27, 0.63
FIT_FRONT, FIT_BACK, FIT_UP, FIT_DOWN = 0.1, 1.5, 0.9, 0.25
QUARTER_TURNS, QUARTER_FINE = tuple(range(10, 55, 5)), (-2, -1, 1, 2)
QUARTER_HALF = (-1.5, -0.5, 0.5, 1.5)
QUARTER_REPORT = os.path.join('check', 'quarter.json')
QUARTER_GROW = 0.5


class Stop(Exception):
    """A step that cannot go on: its message, and the exit code it asks for."""

    def __init__(self, msg, code=1):
        """Keeps the message and the exit code the route ends with."""
        super().__init__(msg)
        self.code = code


def run(cmd, cwd=None):
    """Runs one tool; stops the route with its last lines when it fails. Returns its exit code and its output."""
    p = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, cwd=cwd, check=False)
    return p.returncode, (p.stdout + p.stderr).strip()


def must(cmd, what, cwd=None, ok=(0,)):
    """Runs one tool that has to succeed."""
    code, out = run(cmd, cwd)
    if code not in ok:
        raise Stop('%s failed (exit %d): %s' % (what, code, '\n'.join(out.splitlines()[-4:])))
    return out


def tool(name):
    """The path of one of the kit's tools."""
    return os.path.join(KIT, 'tools', name)


def side_box(pts, size, facing):
    """The tuner's box (fractions of the side picture) and the fit's box (pixels) from the profile's points."""
    (xn, yn), D = pts['4'], pts['152'][1] - pts['4'][1]
    back = 1 if facing == 'left' else -1
    W, H = size
    tx = sorted([xn, xn + back * TUNE_BACK * D])
    tune = [max(0, tx[0] / W), max(0, (yn - TUNE_UP * D) / H), min(1, tx[1] / W), min(1, pts['152'][1] / H)]
    fx = sorted([xn - back * FIT_FRONT * D, xn + back * FIT_BACK * D])
    fit = {
        'x': [max(0, int(fx[0])), min(W, int(fx[1]))],
        'y': [max(0, int(yn - FIT_UP * D)), min(H, int(pts['152'][1] + FIT_DOWN * D))],
    }
    return tune, fit


BG_EVEN, BG_NEAR, BG_PIECE = 12.0, 30.0, 0.02


def figure(art, box, cat):
    """The figure in art's box, as a bool mask (L1454): the picture's own cut-out where it has one (an alpha
    channel with clear pixels), else the segmenter's not-background (cat != 0) less the picture's plain ground
    colour, keeping only the figure's main pieces. The segmenter alone took 142,075 pixels of one art's cleared
    ground under her chin as body, and her throat read 0."""
    from scipy.ndimage import label

    crop = Image.open(art).crop(box)
    if 'A' in crop.getbands():
        alpha = np.asarray(crop.getchannel('A'))
        if alpha.min() < 128:
            return alpha > 127
    rgb = np.asarray(crop.convert('RGB')).astype(float)
    keep = cat != 0
    edge = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]])
    if edge.std(0).max() < BG_EVEN:
        keep &= np.linalg.norm(rgb - np.median(edge, 0), axis=-1) > BG_NEAR
    parts, n = label(keep)
    if n > 1:
        size = np.bincount(parts.ravel())[1:]
        keep = np.isin(parts, 1 + np.nonzero(size >= BG_PIECE * size.max())[0])
    return keep


def step_marks(P, w):
    """The art's front face points and its hair masks, front and side."""
    box = ['--box', ','.join(str(int(v)) for v in P['front']['box'])] if P['front'].get('box') else []
    must(
        [P['mp'], tool(MARKS_TOOL), P['front']['art'], w(ART_MARKS), '--model', P['landmarker']] + box,
        'front points',
    )
    must(
        [P['mp'], tool(HAIR_TOOL), P['front']['art'], w(HAIR_MAP), '--model', P['segmenter']]
        + box
        + ['--box', ','.join(str(int(v)) for v in P['side']['box'])],
        'front hair mask',
    )
    x0, y0, x1, y1 = (int(v) for v in P['side']['box'])
    Image.open(P['front']['art']).convert('RGB').crop((x0, y0, x1, y1)).save(w(SIDE_CROP))
    must(
        [P['mp'], tool(HAIR_TOOL), w(SIDE_CROP), w('seg-side.npz'), '--model', P['segmenter']],
        'side hair mask',
    )
    S = np.load(w('seg-side.npz'))
    h = np.squeeze(S['hair']) > 0.25
    Image.fromarray((h * 255).astype(np.uint8)).save(w(SIDE_HAIR))
    im = np.asarray(Image.open(w(SIDE_CROP)))
    keep = figure(P['front']['art'], (x0, y0, x1, y1), np.squeeze(S['cat']))
    Image.fromarray(np.dstack([im, keep.astype(np.uint8) * 255])).save(w(SIDE_FILE))


def lash_style(art, marks):
    """The CC0 lash set whose lash line reads nearest the art's own (specs/lash-styles.json), and the art's reading;
    LASHES when the art's points have no eyes to read. Fine light lashes had the heaviest set, a dark fringe the
    art lacks (L1347)."""
    import frontcheck as F

    table = json.load(open(os.path.join(KIT, 'specs', 'lash-styles.json')))['styles']
    pl = F.place(marks)
    if not pl:
        return LASHES, None
    s, corner, pts = pl
    seen = F.lash_dark(F.cut(Image.open(art).convert('RGB'), s, corner), F.moved(pts, s, corner))
    return min(table, key=lambda k: abs(table[k] - seen)), round(seen, 3)


def read_hair(S, art, back, drop, ear_y, hs, sy, tall):
    gathered = ((sy > ear_y) & back).mean() if len(sy) else 0.0
    if tall > HAIR_TALL:
        kind = 'tall'
    elif gathered > HAIR_TAIL or (drop <= HAIR_BOB and gathered > HAIR_TIED):
        kind = 'gathered'
    else:
        kind = 'long' if drop > HAIR_LONG else 'bob' if drop > HAIR_BOB else 'short'
    core = hs & (gaussian_filter(hs.astype(np.float32), 3) > 0.95)
    c = np.median(art[core], 0) if core.sum() > 50 else np.array([40.0, 30, 25])
    hair_hex = '#%02X%02X%02X' % tuple(int(v) for v in c)
    print(
        'facemake: look: hair %s (above %.2f, below %.2f, gathered %.2f), %s' % (kind, tall, drop, gathered, hair_hex)
    )
    hst = S.get('hair_style') or {}
    if hst.get('style') == 'auto':
        hst['style'] = HAIRS[kind]
    if hst.get('colour') == 'auto':
        hst['colour'] = hair_hex
    return hair_hex


def read_person(P, spec):
    gender, age = None, None
    if P.get('readme') and os.path.exists(P['readme']):
        m = re.search(r'\b(man|woman)\b[^0-9]{0,40}?(\d{2})', open(P['readme'], encoding='utf-8').read(), re.I)
        if m:
            gender, age = (1.0 if m.group(1).lower() == 'man' else 0.0), int(m.group(2))
    if isinstance(spec, dict):
        if gender is None:
            raise Stop('the look step needs a README naming man or woman to pick from %s' % sorted(spec))
        spec = spec['male' if gender else 'female']
    S = json.load(open(spec))
    if gender is not None:
        S['gender'], S['age'] = gender, age
    return S


def step_look(P, w):
    """What the spec leaves to the art ("auto"): the hair's style and colour from the hair masks, the skin tone from the
    cheek; the person's README (P["readme"]) gives gender and age. Writes look.json, the spec every later step uses."""
    spec = P['spec']
    S = read_person(P, spec)
    A = np.array(json.load(open(w(ART_MARKS)))['pts'])[:, :2]
    art = np.asarray(Image.open(P['front']['art']).convert('RGB')).astype(np.float32)
    hair = np.squeeze(np.load(w(HAIR_MAP))['hair']) > 0.5
    hs = hair.copy()
    if P['front'].get('box'):
        x0, y0, x1, y1 = (int(v) for v in P['front']['box'])
        hs[:, :x0], hs[:, x1:] = False, False
    fh = float(np.linalg.norm(A[152] - A[10]))
    hw = abs(A[454, 0] - A[234, 0])
    near = hs.copy()
    near[:, : max(0, int(A[234, 0] - 0.6 * hw))], near[:, max(0, int(A[454, 0] + 0.6 * hw)) :] = False, False
    ys = np.nonzero(near.any(1))[0]
    hair_hex = None
    if len(ys):
        tall, drop = (A[10, 1] - ys.min()) / fh, (ys.max() - A[152, 1]) / fh
        sh = np.asarray(Image.open(w(SIDE_HAIR))) > 127
        ear_y = (A[234, 1] + A[454, 1]) / 2 - P['side']['box'][1]
        sy, sx = np.nonzero(sh)
        back = sx > np.median(sx) if P['side'].get('facing', 'left') == 'left' else sx < np.median(sx)
        hair_hex = read_hair(S, art, back, drop, ear_y, hs, sy, tall)
    if not S.get('lashes'):
        dark = '#%02X%02X%02X' % tuple(int(hair_hex[i : i + 2], 16) * 2 // 5 for i in (1, 3, 5)) if hair_hex else None
        style, seen = lash_style(P['front']['art'], w(ART_MARKS))
        S['lashes'] = {'style': style, 'colour': dark or '#1E1410'}
        print('facemake: look: lashes %s (the art reads %s), %s' % (style, seen, S['lashes']['colour']))
    if S.get('skin_tone') == 'auto' and S.get('skin_tones'):
        q = 0.25 * (A[1, 0] - A[234, 0])
        cheek = np.median(
            art[int(A[1, 1]) - 5 : int(A[1, 1]) + 5, int(A[234, 0] + q) : int(A[1, 0] - q)].reshape(-1, 3), 0
        )
        tones = [(t['id'], np.array([int(t['hex'][i : i + 2], 16) for i in (1, 3, 5)])) for t in S['skin_tones']]
        S['skin_tone'] = min(tones, key=lambda t: np.abs(t[1] - cheek).sum())[0]
        print('facemake: look: skin tone %s (cheek %s)' % (S['skin_tone'], cheek.round()))
    with open(w(LOOK_FILE), 'w', encoding='utf-8') as fo:
        json.dump(S, fo, indent=1)


def step_base(P, w):
    """The unfitted body built and rendered from the front, with its face points."""
    must([P['bpy'], HUMAN_TOOL, '--', P['spec'], w('base'), '--views', ''], 'base build', cwd=os.path.join(KIT, 'rig'))
    with open(w('none.json'), 'w', encoding='utf-8') as fo:
        json.dump([{}], fo)
    must(
        [
            P['bpy'],
            os.path.join(KIT, 'rig', TUNE_RENDERER),
            '--',
            w('base/rigged.blend'),
            w('base-front'),
            1024,
            'front',
            0,
            w('none.json'),
        ],
        'base render',
    )
    must(
        [P['mp'], tool(MARKS_TOOL), w('base-front/0/front.png'), w(BASE_MARKS), '--model', P['landmarker']],
        'base points',
    )


def step_profile(P, w):
    """The side points: the hand marks given, or found from the outline."""
    if P['side'].get('marks'):
        with open(P['side']['marks'], encoding='utf-8') as fi, open(w(SIDE_MARKS), 'w', encoding='utf-8') as fo:
            fo.write(fi.read())
        return
    code, out = run([P['bpy'], tool('profilemarks.py'), w(SIDE_FILE), w(SIDE_MARKS), '--facing', P['side']['facing']])
    if code == 3:
        os.remove(w(SIDE_MARKS))
        raise Stop('the profile points need hand marks (side.marks), or a closer profile: ' + out.splitlines()[-1], 3)
    if code:
        raise Stop('profile points failed: ' + out)


def step_fit(P, w):
    """The face fitted to the art, front and profile."""
    x0, y0 = P['side']['box'][:2]
    pts = {k: [v[0] + x0, v[1] + y0] for k, v in json.load(open(w(SIDE_MARKS)))['pts'].items()}
    _, box = side_box(pts, Image.open(P['front']['art']).size, P['side']['facing'])
    side = {'art': P['front']['art'], 'facing': -1 if P['side']['facing'] == 'left' else 1, 'weight': 2.0, 'pts': pts}
    side.update(box, pts_w={'33': 3}, rows_w=4, sha=hashlib.sha256(open(P['front']['art'], 'rb').read()).hexdigest())
    with open(w('side.json'), 'w', encoding='utf-8') as fo:
        json.dump(side, fo, indent=1)
    fit = [P['bpy'], tool('facefit.py'), P['spec'], w('base-front/0'), w(BASE_MARKS), w(ART_MARKS), w(FIT_FILE)]
    must(fit + ['--side', w('side.json')], 'fit')


def step_build(P, w):
    """The fitted spec, with a tune:<target> shape key one step past each dial's fitted weight, built, and tune:fill
    (L1393) under the chin, tune:lash-lift (L1396) on the upper lashes, tune:eye-front (L1399) round the eyes and the
    tune:quarter-<band>-out and -in keys (L1430) where the three-quarter outline is; the irises raised onto the eye's
    dome with the lids cleared (L1470)."""
    S = json.load(open(P['spec']))
    F = json.load(open(w(FIT_FILE)))['detail']
    S['detail'] = {**S.get('detail', {}), **F}
    keys = dict(S.get('keys', {}))
    for t in json.load(open(os.path.join(KIT, 'specs', 'face-dials.json')))['targets']:
        keys['tune:' + t] = {'detail': {t: S['detail'].get(t, 0.0) + 1}}
    dials_spec = json.load(open(os.path.join(KIT, 'specs', 'face-dials.json')))
    for name, step in dials_spec.get('pairs', {}).items():
        keys['tune:' + name] = {'detail': {t: S['detail'].get(t, 0.0) + v for t, v in step.items()}}
    keys['tune:fill'] = {'detail': {}}
    keys['tune:lash-lift'] = {'detail': {}}
    keys['tune:eye-front'] = {'detail': {}}
    keys['tune:nose-wing'] = {'detail': {}}
    for band in ('orbit', 'cheek', 'jaw'):
        for way in ('out', 'in'):
            keys['tune:quarter-%s-%s' % (band, way)] = {'detail': {}}
    for name in ('brow-ridge-out', 'nose-root-out', 'nose-root-in', 'forehead-out', 'forehead-in'):
        keys['tune:%s' % name] = {'detail': {}}
    S['keys'] = keys
    with open(w(FITTED_SPEC), 'w', encoding='utf-8') as fo:
        json.dump(S, fo, indent=1)
    must([P['bpy'], HUMAN_TOOL, '--', w(FITTED_SPEC), w('build'), '--views', ''], 'build', cwd=os.path.join(KIT, 'rig'))
    must(
        [P['bpy'], os.path.join(KIT, 'rig', 'throatfill.py'), '--', w(BUILT_FILE), w(FIT_FILE)],
        'throat fill',
    )
    must([P['bpy'], os.path.join(KIT, 'rig', 'lashlift.py'), '--', w(BUILT_FILE)], 'lash lift')
    must([P['bpy'], os.path.join(KIT, 'rig', 'eyefront.py'), '--', w(BUILT_FILE)], 'eye front')
    must([P['bpy'], os.path.join(KIT, 'rig', 'eyedome.py'), '--', w(BUILT_FILE)], 'eye dome')
    must([P['bpy'], os.path.join(KIT, 'rig', 'nosewing.py'), '--', w(BUILT_FILE), w(FIT_FILE)], 'nose wing')
    quarter = [P['bpy'], os.path.join(KIT, 'rig', 'quarterfill.py'), '--', w(BUILT_FILE), w(FIT_FILE)]
    must(quarter, 'three-quarter outline keys')
    profile = [P['bpy'], os.path.join(KIT, 'rig', 'profilefill.py'), '--', w(BUILT_FILE), w(FIT_FILE)]
    must(profile, 'brow, nose root and forehead keys')


def beard(P, w):
    """['--beard'] when the art's chin (lower lip to chin, between the mouth's corners) is mostly far darker than its
    cheek (more than BEARD_SHARE under BEARD_DARK of the cheek's light) or more than BEARD_ROUGH times as rough (grey
    stubble): a beard, whose paint is kept. The hair segmenter is no help here: it calls a beard skin."""
    A = np.array(json.load(open(w(ART_MARKS)))['pts'])[:, :2]
    L = np.asarray(Image.open(P['front']['art']).convert('L')).astype(np.float32)
    chin = L[int(A[17, 1]) : int(A[152, 1]), int(A[61, 0]) : int(A[291, 0])]
    q = 0.25 * (A[1, 0] - A[234, 0])
    cheek = L[int(A[1, 1]) - 5 : int(A[1, 1]) + 5, int(A[234, 0] + q) : int(A[1, 0] - q)]
    if not chin.size or not cheek.size:
        return []
    fine = np.abs(L - gaussian_filter(L, 2))
    rough = fine[int(A[17, 1]) : int(A[152, 1]), int(A[61, 0]) : int(A[291, 0])].mean() / max(
        1e-3, fine[int(A[1, 1]) - 5 : int(A[1, 1]) + 5, int(A[234, 0] + q) : int(A[1, 0] - q)].mean()
    )
    dark = (chin < BEARD_DARK * np.median(cheek)).mean() > BEARD_SHARE
    return ['--beard'] if dark or rough > BEARD_ROUGH else []


def face_paint(P, w, out):
    """The face paint command (tools/facebake.py) writing out."""
    hm = ['--hairmesh'] if json.load(open(w(FITTED_SPEC))).get('hair_style') else []
    cmd = [P['bpy'], tool('facebake.py'), w(FITTED_SPEC), w(FIT_FILE), P['front']['art'], w(ART_MARKS), out]
    return cmd + ['--hairseg', w(HAIR_MAP), '--data', P['data']] + hm


def step_paint(P, w):
    """The face painted from the art's skin, checked for stray hair, the irises painted, both put on the body."""
    must(face_paint(P, w, w(FACE_FILE)), 'face paint')
    code, out = run(
        [P['bpy'], tool('hairspot.py'), w(FIT_FILE), w(FACE_FILE), w('hairspot.jpg'), '--data', P['data']] + beard(P, w)
    )
    if code:
        raise Stop('stray hair on the face paint (see hairspot.jpg): ' + out.splitlines()[-1])
    must(
        [P['bpy'], tool('irispaint.py'), P['front']['art'], w(ART_MARKS), w(EYES_PNG), '--data', P['data']],
        'iris paint',
    )
    must(
        [
            P['bpy'],
            os.path.join(KIT, 'rig', 'applyface.py'),
            '--',
            w(BUILT_FILE),
            w(FACE_FILE),
            w(PAINTED_FILE),
            w(EYES_PNG),
        ],
        'paint on the body',
    )


def step_pose(P, w):
    """The art's expression: each blendshape the art wears more than the base render."""
    a = json.load(open(w(ART_MARKS))).get('blend', {})
    m = json.load(open(w(BASE_MARKS))).get('blend', {})
    pose = {
        k: round(v - m.get(k, 0), 3)
        for k, v in a.items()
        if k != '_neutral' and not k.startswith('eyeLook') and v - m.get(k, 0) > POSE_MIN
    }
    with open(w(POSE_FILE), 'w', encoding='utf-8') as fo:
        json.dump(pose, fo)


def step_camera(P, w):
    """The art's camera distance (L1466): the art is drawn as a photo is taken, nearer parts larger, so the painted
    head is rendered from the front at each of CAM_TRY metres (and flat) and the distance whose front parts score best
    on the mean is kept in work_dir/camera.json; every later render (tune, match, gate) stands there. person.json
    "camera" (metres, 0 for flat) skips the search."""
    if 'camera' in P:
        found = {'dist': float(P['camera']), 'given': True}
    else:
        tried = {}
        for d in (0.0,) + CAM_TRY:
            os.environ['CAM_DIST'] = str(d)
            scores = gate_scores(front_check(P, w, blend_of(w), w('camera-%g' % d)))
            tried[str(d)] = round(float(np.mean(list(scores.values()))), 4)
            print('facemake: camera %s m, front parts mean %.4f' % (d or 'flat', tried[str(d)]), flush=True)
        found = {'dist': float(max(tried, key=tried.get)), 'tried': tried}
    os.environ['CAM_DIST'] = str(found['dist'])
    with open(w(CAMERA_FILE), 'w', encoding='utf-8') as fo:
        json.dump(found, fo, indent=1)


def step_tune(P, w, rounds):
    """The profile tuned: tools/facetune.py over the dials and the light, on a head whose eyes already look where the
    art's do (L1428): the bare build's eyes look straight ahead, so from the side no iris showed and the side eye was
    tuned on a white wedge that the later gaze step then changed. Each three-quarter art (L1431) is scored every round
    at its own turn (quarter_args)."""
    if not os.path.exists(w(BEST_FILE)) and not os.path.exists(w('gazed/painted.blend')):
        step_gaze(P, w)
    pts = json.load(open(w(SIDE_MARKS)))['pts']
    box, _ = side_box(pts, Image.open(w(SIDE_FILE)).size, P['side']['facing'])
    cmd = [
        sys.executable,
        tool(TUNE_TOOL),
        w(FITTED_SPEC),
        blend_of(w),
        w(SIDE_FILE),
        w(SIDE_MARKS),
        w(FIT_FILE),
        w('tune'),
    ]
    cmd += ['--box', ','.join('%.3f' % v for v in box), '--facing', P['side']['facing'], '--hair', w(SIDE_HAIR)]
    cmd += ['--pose', w(POSE_FILE), '--light', '--rounds', rounds, '--python', P['bpy']]
    cmd += ['--bar', str(P['bar'])]
    cmd += ['--front', ','.join((P['front']['art'], w(ART_MARKS), w(HAIR_MAP)))]
    cmd += ['--mp', P['mp'], '--landmarker', P['landmarker']]
    if P.get('learn'):
        cmd += ['--learn', P['learn']]
    if P['side']['facing'] == 'right':
        cmd += ['--tag', 'left', '--yaw', '270']
    if os.path.exists(w(BEST_FILE)):
        cmd += ['--start', w(BEST_FILE)]
    must(cmd + quarter_args(P, w), 'tune', ok=(0, 2))


def quarter_args(P, w):
    """facetune's --quarter for each three-quarter art (L1431), at the turn quarter_check finds on the head before the
    tune (once: its answer is kept), and the segmenter they need."""
    out = []
    for i, q in enumerate(P.get('quarters', [])):
        d = w('quarter-%d' % i)
        if not os.path.exists(os.path.join(d, QUARTER_REPORT)):
            quarter_check(P, w, blend_of(w), i, q)
        rep = json.load(open(os.path.join(d, QUARTER_REPORT)))
        yaw = rep['yaw'] if rep['facing'] == 'left' else -rep['yaw']
        out += ['--quarter', ','.join((q['art'], d + '/art-marks.json', d + '/art-seg.npz', str(yaw)))]
    return out + (['--segmenter', P['segmenter']] if out else [])


def front_check(P, w, blend, out):
    """A front render of blend with the tuned dials and the pose, its face points and tools/frontcheck.py's parts in
    out/parts.json (the bar P['bar']). Returns the parts."""
    tuned = w(BEST_FILE)
    best = json.load(open(tuned)) if os.path.exists(tuned) else {}
    with open(w(BEST_SET), 'w', encoding='utf-8') as fo:
        json.dump([best], fo)
    env = dict(os.environ, POSE=w(POSE_FILE))
    cmd = [
        P['bpy'],
        os.path.join(KIT, 'rig', TUNE_RENDERER),
        '--',
        blend,
        out,
        '1024',
        'front',
        '0',
        w(BEST_SET),
    ]
    p = subprocess.run(cmd, capture_output=True, text=True, env=env, check=False)
    if p.returncode:
        raise Stop('front render failed: ' + (p.stdout + p.stderr).strip().splitlines()[-1])
    marks = os.path.join(out, RENDER_MARKS)
    must(
        [P['mp'], tool(MARKS_TOOL), os.path.join(out, '0', FRONT_FILE), marks, '--model', P['landmarker']],
        'front points',
    )
    cmd = [P['bpy'], tool('frontcheck.py'), P['front']['art'], w(ART_MARKS), os.path.join(out, '0', FRONT_FILE)]
    cmd += [marks, os.path.join(out, 'check'), '--hairseg', w(HAIR_MAP), '--despill', '--bar', str(P['bar'])]
    must(cmd, 'front check', ok=(0, 1))
    return json.load(open(os.path.join(out, 'check', 'parts.json')))


def blend_of(w):
    """The blend the gate shows: the newest of the toned hair, the toned skin, the turned eyes and the painted build."""
    for d in ('haired', 'toned', facebrow.BROWED) + SHAPED:
        if os.path.exists(w(d + HEAD)):
            return w(d + HEAD)
    return w(PAINTED_FILE)


def step_match(P, w):
    """The profile sculpted onto the art's own outline (tools/profilematch.py, L1460) on the tuned head: the dials
    cannot draw every profile, so the side's edge is moved to the art's, the eyes, teeth and tongue riding whole.
    Its brow line and chin line scores (profilematch.json) go to the gate. The later steps (gaze, tone, hair) build
    on it, so they are made again."""
    for d in ('haired', 'toned', facebrow.BROWED, 'gazed', MATCHED):
        shutil.rmtree(w(d), ignore_errors=True)
    cmd = [sys.executable, tool('profilematch.py'), blend_of(w), w(SIDE_FILE), w(SIDE_MARKS), w(FIT_FILE)]
    cmd += [w(BEST_FILE), w('match'), w(MATCHED), '--facing', P['side']['facing'], '--python', P['bpy']]
    cmd += ['--hair', w(SIDE_HAIR), '--pose', w(POSE_FILE)]
    if os.path.exists(w(TUNE_LAID)):
        cmd += ['--laid', w(TUNE_LAID)]
    for i, sd in enumerate(P.get('sides', [])):
        d = w('match-profile-%d' % i)
        shutil.rmtree(d, ignore_errors=True)
        os.makedirs(d)
        cmd += ['--other', ','.join((*profile_cut(P, d, sd), sd['facing']))]
    must(cmd, 'profile match')
    if P.get('quarters'):
        quarter_match(P, w)
    if os.path.exists(w(MATCHED + HEAD)):
        R = SimpleNamespace(P=P, w=w, must=must, kit=KIT, head=w(MATCHED), art=w(ART_MARKS), fit=w(FIT_FILE))
        R.pose, R.values, R.check = w(POSE_FILE), lambda: lid_values(w), lambda b, o: front_check(P, w, b, o)
        R.worst, R.shape = shape_worst, lambda p: {k: v for k, v in gate_scores(p).items() if k not in SET_LATER}
        print('facemake: widths %.3f to %.3f, kept %s' % facewidth.step(R))


def quarter_match(P, w):
    """The far cheek's outline brought onto each three-quarter art (tools/quartermatch.py, L1462), kept only when
    the front's worst part holds within FRONT_SLACK: an outline met by widening a face the front art shows narrower
    is not the better face. A fit the front refuses is tried again moving inward only (L1465), so a brow standing out
    is still brought in when the cheek could not be pushed out."""
    before = shape_worst(front_check(P, w, blend_of(w), w('match-front-0')))
    for n, extra in enumerate(([], ['--inward'])):
        cmd = [P['bpy'], tool('quartermatch.py'), blend_of(w), w(BEST_FILE), w('match-quarter')] + extra
        tune_args = quarter_args(P, w)[:-2]
        for i in range(1, len(tune_args), 2):
            cmd += ['--quarter', tune_args[i].split(',', 1)[1]]
        cmd += ['--mp', P['mp'], '--landmarker', P['landmarker'], '--segmenter', P['segmenter']]
        must(cmd + ['--pose', w(POSE_FILE)], 'three-quarter match')
        after = front_worst(P, w, w('match-front-%d' % (n + 1)))
        print(
            'facemake: three-quarter match%s, front worst %.3f before, %.3f after'
            % (' '.join([''] + extra), before, after)
        )
        if after >= before - FRONT_SLACK:
            shutil.rmtree(w(MATCHED))
            os.rename(w('match-quarter'), w(MATCHED))
            return


def front_worst(P, w, out):
    """The front's worst part on the three-quarter match's head."""
    return shape_worst(front_check(P, w, w('match-quarter/painted.blend'), out))


def shape_worst(parts):
    """The worst of the front's parts that the three-quarter match's shape can change: not the ones later steps
    set again (SET_LATER)."""
    return min(v for k, v in gate_scores(parts).items() if k not in SET_LATER)


def lid_pose(pose, c):
    """The pose with each eye's lid control set: above 0 it is that side's blink, below 0 that side's widening (times
    LID_WIDE, the widening moving the lid about a third as far)."""
    out = dict(pose)
    for side, x in zip(LID_SIDES, c):
        out['eyeBlink' + side] = round(max(float(x), 0.0), 3)
        out['eyeWide' + side] = round(min(1.0, max(-float(x), 0.0) * LID_WIDE), 3)
    return out


def lid_render(P, w, pose, c, n):
    """Pass n: the pose with the lid controls c written, a front render, and each eye's opening."""
    with open(w(POSE_FILE), 'w', encoding='utf-8') as fo:
        json.dump(lid_pose(pose, c), fo)
    front_check(P, w, blend_of(w), w('lids-%s' % n))
    return np.array(facesettle.eye_open(w('lids-%s/%s' % (n, RENDER_MARKS))))


def fit_lids(P, w, aim=None):
    """Each eye's lids set until its opening, lid to lid at the middle, is the art's (L1480), on every person: the
    pose read squint and blink against the bare build, whose eyes open wider than the art's, and the tune's own lid
    dials then closed them again, so a test head's eyes stood at 90 to 94% of the art's opening, the two unequal;
    another head stood 4% too open. Each eye has one control (its blink, or below 0 its widening); each pass renders
    the front and solves both eyes' misses together (the face points pull one eye a little with the other), the
    gains corrected by each pass. The best pass's pose is kept in pose.json; work_dir/lids.json holds every pass. aim,
    when given, is the opening fitted to in place of the art's (tools/facesettle.py aims past a miss, L1510)."""
    pose = json.load(open(w(POSE_FILE)))
    want = np.array(facesettle.eye_open(w(ART_MARKS)) if aim is None else aim)
    J, log, last, c = np.array(LID_GAIN, dtype=float), [], None, facesettle.lid_controls(pose, LID_SIDES, LID_WIDE)
    for n in range(LID_PASSES + 1):
        got = lid_render(P, w, pose, c, n)
        miss = facesettle.lid_miss(got, want)
        log.append({'control': c.round(3).tolist(), 'open': got.round(4).tolist(), 'worst': miss})
        if log[-1]['worst'] <= LID_SLACK:
            break
        J = facesettle.lid_gains(J, last, c, got)
        last, c = (c, got), np.clip(c + np.linalg.solve(J, want - got), *LID_RANGE)
    best = min(log, key=lambda e: e['worst'])
    with open(w(POSE_FILE), 'w', encoding='utf-8') as fo:
        json.dump(lid_pose(pose, best['control']), fo)
    with open(w(LIDS_FILE), 'w', encoding='utf-8') as fo:
        json.dump({'art': want.round(4).tolist(), 'kept': log.index(best), 'passes': log}, fo, indent=1)


def step_gaze(P, w):
    """The eyes turned to look where the art's do (tools/eyegaze.py), measured from a front render each pass, once
    the lids are open as the art's are (fit_lids)."""
    for d in ('gazed', facebrow.BROWED, 'toned'):
        shutil.rmtree(w(d), ignore_errors=True)
    if os.path.exists(w(BEST_FILE)):
        fit_lids(P, w)
    for n in range(GAZE_PASSES):
        parts = front_check(P, w, blend_of(w), w('gaze-%d' % n))
        if parts['gaze'] >= P['bar'] and n:
            break
        src = blend_of(w)
        tmp = w('gazed-new')
        must([P['bpy'], tool('eyegaze.py'), src, w(FIT_FILE), w('gaze-%d/check/parts.json' % n), tmp], 'eye turn')
        shutil.rmtree(w('gazed'), ignore_errors=True)
        os.rename(tmp, w('gazed'))
    clear_lids(P, w)
    if os.path.exists(w(BEST_FILE)):
        fit_lids(P, w)
        clear_lids(P, w)
    eye_look(P, w, '--fix')
    R = SimpleNamespace(
        P=P, w=w, must=must, tool=tool, kit=KIT, side=w(SIDE_FILE), marks=w(SIDE_MARKS), fit=w(FIT_FILE)
    )
    R.pose, R.values = w(POSE_FILE), lambda: lid_values(w)
    print('facemake: nose wing %s' % ('cut' if facewing.step(R, blend_of(w)) else 'not drawn in the side art'))
    aim = [P['bpy'], os.path.join(KIT, 'rig', 'pupilaim.py'), '--', blend_of(w), lid_values(w), w('pupil-aim.json')]
    must(aim + [blend_of(w)], 'pupil aim', ok=(0, 2))


def lid_values(w):
    """work_dir/lid-values.json: every shape value the renders put on, the tune's dials and the pose."""
    tuned = w(BEST_FILE)
    vals = {**(json.load(open(tuned)) if os.path.exists(tuned) else {}), **json.load(open(w(POSE_FILE)))}
    with open(w(LID_VALUES), 'w', encoding='utf-8') as fo:
        json.dump(vals, fo)
    return w(LID_VALUES)


def clear_lids(P, w):
    """The lids kept outside the eye at the pose and through a blink (rig/lidclear.py, L1481): the pose's own
    clearance is a shape key the pose puts on."""
    rig = os.path.join(KIT, 'rig', 'lidclear.py')
    must([P['bpy'], rig, '--', blend_of(w), lid_values(w), w(LIDCLEAR_FILE)], 'lids cleared')
    pose = json.load(open(w(POSE_FILE)))
    pose[CLEAR_KEY] = 1.0
    with open(w(POSE_FILE), 'w', encoding='utf-8') as fo:
        json.dump(pose, fo)


def eye_look(P, w, *fix):
    """The eyes' looks and winks (rig/eyelook.py, L1504): with '--fix' the joints set first. Returns the scores."""
    out = w('eye-look.json')
    must([P['bpy'], os.path.join(KIT, 'rig', 'eyelook.py'), '--', blend_of(w), lid_values(w), out, *fix], 'eye looks')
    return json.load(open(out))['scores']


def lids_clear(P, w):
    """The gate's lid part (L1481): 1 when no eye point stands outside the skin at the pose nor at any step of a lid
    shape on top of it (L1482: half way through a blink the eye came through on two faces whose full blink was clean),
    else 0."""
    out = w('gate-lids.json')
    rig = os.path.join(KIT, 'rig', 'lidclear.py')
    must([P['bpy'], rig, '--', blend_of(w), lid_values(w), out, '--check'], 'lids check')
    n = json.load(open(out))['out']
    return {'eyes clear of the lids': 0.0 if any(n.values()) else 1.0}


def step_brow(P, w):
    """The drawn brows met to the art's on the shaped head (tools/facebrow.py, L1497)."""
    src = next(w(d + HEAD) for d in SHAPED + ('build',) if os.path.exists(w(d + HEAD)))
    R = SimpleNamespace(P=P, w=w, must=must, tool=tool, paint=lambda out: face_paint(P, w, out))
    R.check = lambda blend, out: front_check(P, w, blend, out)
    print('facemake: brow scores %.3f, kept %.3f' % facebrow.step(R, src))


def step_tone(P, w):
    """The skin brought to the art's colour on the cheeks (tools/skintone.py), then the eyes' colours to the art's
    (tools/eyetone.py, L1488), each measured from a front render."""
    shutil.rmtree(w('toned'), ignore_errors=True)
    for n in range(TONE_PASSES):
        front_check(P, w, blend_of(w), w('tone-%d' % n))
        tmp = w('toned-new')
        seen = [w('tone-%d/%s' % (n, f)) for f in ('0/' + FRONT_FILE, RENDER_MARKS)]
        neck = ['--neck', P['front']['art'], w(ART_MARKS), *seen]
        must([P['bpy'], tool('skintone.py'), blend_of(w), w('tone-%d/check/parts.json' % n), tmp, *neck], 'skin tone')
        shutil.rmtree(w('toned'), ignore_errors=True)
        os.rename(tmp, w('toned'))
    for n in range(EYE_TONE_PASSES):
        front_check(P, w, blend_of(w), w('eyetone-%d' % n))
        fit_pupil(P, w, w('eyetone-%d' % n))
        tmp = w('toned-new')
        cmd = [P['bpy'], tool('eyetone.py'), blend_of(w), w('eyetone-%d/check/parts.json' % n), w(EYES_PNG), tmp]
        must(cmd, 'eye tone')
        shutil.rmtree(w('toned'), ignore_errors=True)
        os.rename(tmp, w('toned'))
    if json.load(open(w(FITTED_SPEC))).get('lashes'):
        lashfit.step(SimpleNamespace(P=P, w=w, must=must, check=front_check, blend=blend_of(w)))
    if os.path.exists(w(BEST_FILE)):
        R = SimpleNamespace(w=w, art=lambda: facesettle.eye_open(w(ART_MARKS)), fit=lambda aim: fit_lids(P, w, aim))
        R.clear, R.pose_file, R.lids = lambda: clear_lids(P, w), w(POSE_FILE), (LID_SIDES, LID_WIDE, LID_SLACK)
        R.render = lambda pose, c, tag: lid_render(P, w, pose, c, tag)
        facesettle.step(R)
        eye_look(P, w, '--fix')


def side_check(P, w):
    """The finished head scored from the side (L1386): tools/facetune.py with no rounds on the toned and gazed head,
    at the tune's best dials and light and laid by the tune's own fit, so what the gaze and tone steps changed in
    profile is seen. Returns its score, or None for a tune with no saved fit (an older one)."""
    if not os.path.exists(w(TUNE_LAID)):
        return None
    pts = json.load(open(w(SIDE_MARKS)))['pts']
    box, _ = side_box(pts, Image.open(w(SIDE_FILE)).size, P['side']['facing'])
    cmd = [sys.executable, tool(TUNE_TOOL), w(FITTED_SPEC), blend_of(w), w(SIDE_FILE), w(SIDE_MARKS)]
    cmd += [w(FIT_FILE), w('gate-side'), '--box', ','.join('%.3f' % v for v in box), '--facing', P['side']['facing']]
    cmd += ['--hair', w(SIDE_HAIR), '--pose', w(POSE_FILE), '--rounds', '0', '--python', P['bpy']]
    cmd += ['--bar', str(P['bar']), '--start', w(BEST_FILE), '--laid', w(TUNE_LAID)]
    if P['side']['facing'] == 'right':
        cmd += ['--tag', 'left', '--yaw', '270']
    shutil.rmtree(w('gate-side'), ignore_errors=True)
    must(cmd, 'side check', ok=(0, 2))
    return held_side(w, json.load(open(w('gate-side/tune.json')))[-1])


def profile_cut(P, d, sd):
    """Another profile's picture cut out (L1432): its box (or the whole picture), the segmenter's hair mask and its
    background made clear, as step_marks does for the side, and its points (given, or found). Returns the folder's
    side picture, points and hair mask."""
    x0, y0, x1, y1 = (int(v) for v in sd.get('box') or (0, 0, *Image.open(sd['art']).size))
    crop, seg = os.path.join(d, 'crop.png'), os.path.join(d, HAIR_MAP)
    Image.open(sd['art']).convert('RGB').crop((x0, y0, x1, y1)).save(crop)
    must([P['mp'], tool(HAIR_TOOL), crop, seg, '--model', P['segmenter']], 'other profile hair mask')
    S = np.load(seg)
    hair, side, marks = os.path.join(d, 'hair.png'), os.path.join(d, 'side.png'), os.path.join(d, 'marks.json')
    Image.fromarray(((np.squeeze(S['hair']) > 0.25) * 255).astype(np.uint8)).save(hair)
    keep = figure(sd['art'], (x0, y0, x1, y1), np.squeeze(S['cat']))
    Image.fromarray(np.dstack([np.asarray(Image.open(crop)), keep.astype(np.uint8) * 255])).save(side)
    if sd.get('marks'):
        shutil.copy(sd['marks'], marks)
        return side, marks, hair
    code, out = run([P['bpy'], tool('profilemarks.py'), side, marks, '--facing', sd['facing']])
    if code:
        raise Stop(
            'the other profile %s needs hand marks ("marks"): %s' % (sd['art'], out.strip().splitlines()[-1:]), 3
        )
    return side, marks, hair


def other_side(P, w, i, sd):
    """Another profile scored as the side is at the gate (L1432): tools/facetune.py with no rounds on the finished head
    at the tune's best dials, turned to face the way that picture does. A face built from one profile can pass it and
    miss the other: no face is the same on both sides. Returns its score."""
    d = w('profile-%d' % i)
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    side, marks, hair = profile_cut(P, d, sd)
    box, _ = side_box(json.load(open(marks))['pts'], Image.open(side).size, sd['facing'])
    cmd = [sys.executable, tool(TUNE_TOOL), w(FITTED_SPEC), blend_of(w), side, marks, w(FIT_FILE)]
    cmd += [os.path.join(d, 'check'), '--box', ','.join('%.3f' % v for v in box), '--facing', sd['facing']]
    cmd += ['--hair', hair, '--pose', w(POSE_FILE), '--rounds', '0', '--python', P['bpy']]
    cmd += ['--bar', str(P['bar']), '--start', w(BEST_FILE)]
    if sd['facing'] == 'right':
        cmd += ['--tag', 'left', '--yaw', '270']
    must(cmd, 'other profile check', ok=(0, 2))
    return held_side(w, json.load(open(os.path.join(d, 'check', 'tune.json')))[-1])


def held_side(w, row):
    """A profile check's score, with each part where the profiles clash (profilematch.json "clash", L1467) held to
    the halfway line's score instead of that picture's: the owner's choice where two profiles of an even head cannot
    both be met. The others, and the likeness, stay as scored."""
    path = w(MATCHED_SCORES)
    clash = json.load(open(path))['scores'].get('clash', {}) if os.path.exists(path) else {}
    if not clash:
        return row['score']
    kept = [v for k, v in row.items() if k in SIDE_PARTS and k not in clash and isinstance(v, float)]
    return min(kept + [row.get('likeness', row['score'])] + [c['halfway'] for c in clash.values()])


def quarter_render(P, w, blend, d, A, turns):
    """The finished head rendered at each of turns (degrees from the front, toward the art's side) with the best dials
    (rig/tunerender.py, one set per turn by its view:yaw) and each render's face points. Returns the renders' rows."""
    tuned = w(BEST_FILE)
    best = json.load(open(tuned)) if os.path.exists(tuned) else {}
    sign = 1 if quarter_facing(A) == 'left' else -1
    sub = os.path.join(d, 'turns-%d' % len(os.listdir(d)))
    os.makedirs(sub)
    with open(os.path.join(sub, 'sets.json'), 'w', encoding='utf-8') as fo:
        json.dump([{**best, 'view:yaw': sign * t} for t in turns], fo)
    env = dict(os.environ, POSE=w(POSE_FILE))
    cmd = [P['bpy'], os.path.join(KIT, 'rig', TUNE_RENDERER), '--', blend, sub, '1024', 'quarter', '0']
    p = subprocess.run(cmd + [os.path.join(sub, 'sets.json')], capture_output=True, text=True, env=env, check=False)
    if p.returncode:
        raise Stop('three-quarter render failed: ' + (p.stdout + p.stderr).strip().splitlines()[-1])
    rows = [
        {'yaw': t, 'pic': os.path.join(sub, str(k), 'quarter.png'), 'marks': os.path.join(sub, str(k), RENDER_MARKS)}
        for k, t in enumerate(turns)
    ]
    mp_batch(P, rows, os.path.join(sub, 'points.json'))
    return rows


def mp_batch(P, rows, listed):
    """The points and classes each row names ("marks", "seg") read in one MediaPipe run (tools/mpbatch.py, L1431)."""
    with open(listed, 'w', encoding='utf-8') as fo:
        json.dump(rows, fo)
    cmd = [P['mp'], tool('mpbatch.py'), listed, '--landmarker', P['landmarker'], '--segmenter', P['segmenter']]
    must(cmd, 'three-quarter points and classes')


def quarter_check(P, w, blend, i, q):
    """The finished head against a three-quarter art (L1429): the art's points and classes, the head rendered at
    QUARTER_TURNS, then QUARTER_FINE and QUARTER_HALF round the turn whose steady points fit best, the classes of
    the renders within TURN_NEAR of it, and tools/quartercheck.py's parts and bands, with the eyes of the nearest
    render part by part (L1475). Returns its quarter.json and the eyes' scores."""
    d = w('quarter-%d' % i)
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    art, am, aseg = q['art'], os.path.join(d, 'art-marks.json'), os.path.join(d, 'art-seg.npz')
    box = ['--box', ','.join(str(int(v)) for v in q['box'])] if q.get('box') else []
    must([P['mp'], tool(MARKS_TOOL), art, am, '--model', P['landmarker']] + box, 'three-quarter art points')
    A = np.array(json.load(open(am))['pts'], dtype=float)
    if not box:
        lo, hi = A[:, :2].min(0), A[:, :2].max(0)
        g = (hi - lo) * QUARTER_GROW
        W, H = Image.open(art).size
        x0, y0 = max(0, int(lo[0] - g[0])), max(0, int(lo[1] - g[1]))
        box = ['--box', '%d,%d,%d,%d' % (x0, y0, min(W, int(hi[0] + g[0])), min(H, int(hi[1] + g[1])))]
    must([P['mp'], tool(HAIR_TOOL), art, aseg, '--model', P['segmenter']] + box, 'three-quarter art classes')

    def fit_of(r):
        """The render's steady miss against the art (L1429), or None for a render with no face found."""
        if not os.path.exists(r['marks']):
            return None
        return steady_miss(A, np.array(json.load(open(r['marks']))['pts'], dtype=float))[0]

    rows = [r for r in quarter_render(P, w, blend, d, A, QUARTER_TURNS) if fit_of(r) is not None]
    if not rows:
        raise Stop('no face found in any three-quarter render of %s' % art)
    near = min(rows, key=fit_of)['yaw']
    rows += [r for r in quarter_render(P, w, blend, d, A, [near + f for f in QUARTER_FINE]) if fit_of(r) is not None]
    near = min(rows, key=fit_of)['yaw']
    rows += [r for r in quarter_render(P, w, blend, d, A, [near + f for f in QUARTER_HALF]) if fit_of(r) is not None]
    close = [r for r in rows if abs(r['yaw'] - near) <= TURN_NEAR]
    for r in close:
        r['seg'] = os.path.join(os.path.dirname(r['pic']), HAIR_MAP)
    mp_batch(P, [{'pic': r['pic'], 'seg': r['seg']} for r in close], os.path.join(d, 'classes.json'))
    with open(os.path.join(d, 'renders.json'), 'w', encoding='utf-8') as fo:
        json.dump(rows, fo)
    cmd = [P['bpy'], tool('quartercheck.py'), art, am, aseg, os.path.join(d, 'renders.json'), os.path.join(d, 'check')]
    must(cmd + ['--bar', str(P['bar'])], 'three-quarter check', ok=(0, 1))
    rep = json.load(open(os.path.join(d, QUARTER_REPORT)))
    best = min(rows, key=fit_of)
    eyes = eye_check(P, art, am, best['pic'], best['marks'], os.path.join(d, 'eyes.json'))
    rep.update(eyes)
    rep['scores'] = list(rep['scores']) + list(eyes)
    return rep


def hair_check(P, w, blend, out, res='1024', samples=None):
    """The hair scored with it on (L1415): a front render of blend with the hair kept (rig/tunerender.py HAIR=1), its
    face points and hair (tools/mpmarks.py, tools/hairseg.py), and tools/hairlike.py's parts against the art's."""
    env = dict(os.environ, POSE=w(POSE_FILE), HAIR='1', **({'SAMPLES': str(samples)} if samples else {}))
    cmd = [P['bpy'], os.path.join(KIT, 'rig', TUNE_RENDERER), '--', blend, out, res, 'front', '0']
    p = subprocess.run(cmd + [w(BEST_SET)], capture_output=True, text=True, env=env, check=False)
    if p.returncode:
        raise Stop('hair render failed: ' + (p.stdout + p.stderr).strip().splitlines()[-1])
    pic, marks, seg = os.path.join(out, '0', FRONT_FILE), os.path.join(out, RENDER_MARKS), os.path.join(out, HAIR_MAP)
    must([P['mp'], tool(MARKS_TOOL), pic, marks, '--model', P['landmarker']], 'hair render points')
    must([P['mp'], tool(HAIR_TOOL), pic, seg, '--model', P['segmenter']], 'hair render hair')
    cmd = [P['bpy'], tool('hairlike.py'), P['front']['art'], w(ART_MARKS), w(HAIR_MAP), pic, marks, seg]
    box = ['--box', ','.join(str(int(v)) for v in P['front']['box'])] if P['front'].get('box') else []
    cmd += [os.path.join(out, 'check'), '--bar', str(P['bar'])] + box
    must(cmd, 'hair check', ok=(0, 1))
    return json.load(open(os.path.join(out, 'check', 'hair.json')))['parts']


def hair_side(P, w, blend, out):
    """The hair's median colour from the side, art and render (L1417), as hairtone.py reads it: a side render with the
    hair on (rig/tunerender.py HAIR=1, turned as side_check turns it), its hair (tools/hairseg.py), and the art's side
    under its own hair mask (side-crop.png, side-hair.png). Writes out/hair.json and returns its path."""
    env = dict(os.environ, POSE=w(POSE_FILE), HAIR='1')
    tag, yaw = ('left', '270') if P['side']['facing'] == 'right' else ('side', '90')
    cmd = [P['bpy'], os.path.join(KIT, 'rig', TUNE_RENDERER), '--', blend, out, '1024', tag, yaw]
    p = subprocess.run(cmd + [w(BEST_SET)], capture_output=True, text=True, env=env, check=False)
    if p.returncode:
        raise Stop('side hair render failed: ' + (p.stdout + p.stderr).strip().splitlines()[-1])
    pic, seg = os.path.join(out, '0', tag + '.png'), os.path.join(out, HAIR_MAP)
    must([P['mp'], tool(HAIR_TOOL), pic, seg, '--model', P['segmenter']], 'side render hair')
    ren = np.asarray(Image.open(pic).convert('RGB')).astype(float)
    own = os.path.join(out, '0', tag + '-hair.png')
    rh = (
        np.asarray(Image.open(own).convert('RGBA').getchannel('A')) > 127
        if os.path.exists(own)
        else np.squeeze(np.load(seg)['hair']) > 0.5
    )
    art = np.asarray(Image.open(w(SIDE_CROP)).convert('RGB')).astype(float)
    ah = np.asarray(Image.open(w(SIDE_HAIR))) > 127
    if not rh.any() or not ah.any():
        return None
    f = os.path.join(out, 'hair.json')
    with open(f, 'w', encoding='utf-8') as fo:
        json.dump({'colour_art': np.median(art[ah], 0).tolist(), 'colour_render': np.median(ren[rh], 0).tolist()}, fo)
    return f


def styles_in_pack(S, found, packs, zn):
    with zipfile.ZipFile(os.path.join(packs, zn)) as z:
        names = z.namelist()
        info = {}
        for n in names:
            if n.startswith('packs/') and n.endswith(JSON):
                info.update(json.loads(z.read(n)))
        for st in sorted({n.split('/')[1] for n in names if n.startswith('hair/') and n.count('/') > 1}):
            lic = (info.get(st) or {}).get('license', 'CC0' if zn == S['hair_style']['pack'] else '')
            if lic in HAIR_LICENCES:
                found.append((zn, st, (info.get(st) or {}).get('author', '') if lic == 'CC-BY' else ''))


def hair_styles(S):
    """Every hairstyle the person tools hold (L1424): (pack, style, credit) for each folder under hair/ in each pack zip
    beside the spec's own, those whose pack list marks them CC0 or CC-BY (credit: the author to name for CC-BY)."""
    packs = S.get('packs', os.path.join(KIT, 'third_party', 'makehuman', 'packs'))
    found = []
    for zn in sorted(f for f in os.listdir(packs) if f.endswith('.zip')):
        styles_in_pack(S, found, packs, zn)
    return found


SIDE_HAIR_GRID = ((-1.0, 3.5), (-2.0, 4.0), 96)


def hair_frame(mask, eye, nose, chin):
    """A hair mask's pixels as (back, down) from the eye corner, in eye corner to chin heights (L1448)."""
    h = max(1.0, chin[1] - eye[1])
    back = 1.0 if eye[0] > nose[0] else -1.0
    ys, xs = np.nonzero(mask)
    return back * (xs - eye[0]) / h, (ys - eye[1]) / h


def hair_grid(u, v):
    """The hair's points on SIDE_HAIR_GRID, as a filled mask."""
    (u0, u1), (v0, v1), n = SIDE_HAIR_GRID
    g = np.zeros((int(n * (v1 - v0) / (u1 - u0)), n), bool)
    i = ((v - v0) / (v1 - v0) * g.shape[0]).astype(int)
    j = ((u - u0) / (u1 - u0) * n).astype(int)
    ok = (i >= 0) & (i < g.shape[0]) & (j >= 0) & (j < n)
    g[i[ok], j[ok]] = True
    return g


def hair_side_shape(P, w, blend, out):
    """How alike the hair's outline is from the side, art and render (L1448): both hair masks laid on one grid by
    their own eye corner, nose tip and chin, and their overlap over their union; 0 when either has no hair. The front
    alone picked short spikes over a long tail down the back."""
    env = dict(os.environ, POSE=w(POSE_FILE), HAIR='1', SAMPLES=str(PICK_VIEW[1]))
    tag, yaw = ('left', '270') if P['side']['facing'] == 'right' else ('side', '90')
    cmd = [P['bpy'], os.path.join(KIT, 'rig', TUNE_RENDERER), '--', blend, out, PICK_VIEW[0], tag, yaw]
    p = subprocess.run(cmd + [w(BEST_SET)], capture_output=True, text=True, env=env, check=False)
    own = os.path.join(out, '0', tag + '-hair.png')
    if p.returncode or not os.path.exists(own):
        return 0.0
    rh = np.asarray(Image.open(own).convert('RGBA').getchannel('A')) > 127
    cam = json.load(open(os.path.join(out, '0', 'cam.json')))
    V, idx = np.load(os.path.join(out, '0', 'body_rest.npy')), json.load(open(w(FIT_FILE)))['idx']
    c, px = np.array(cam['centre']), cam['res'] / cam['ortho']
    r = np.radians(cam['views'][tag]['yaw'])
    xa = np.array([np.cos(r), np.sin(r), 0.0])
    H, W = rh.shape
    near = near_scale(cam, r)
    rp = {
        k: ((V[idx[k]] - c) @ xa * px * near(V[idx[k]]) + W / 2, (c[2] - V[idx[k]][2]) * px * near(V[idx[k]]) + H / 2)
        for k in (33, 4, 152)
    }
    ap = json.load(open(w(SIDE_MARKS)))['pts']
    ah = np.asarray(Image.open(w(SIDE_HAIR))) > 127
    if not rh.any() or not ah.any():
        return 0.0
    ga = hair_grid(*hair_frame(ah, ap['33'], ap['4'], ap['152']))
    gr = hair_grid(*hair_frame(rh, rp[33], rp[4], rp[152]))
    return round(float((ga & gr).sum() / max(1, (ga | gr).sum())), 3)


BRAID_FROM, BRAIDED = ('ponytail01',), ' braided'
BRAID_LOOK = 'braided'


def score_style(P, w, d, on, st):
    """One style's hair score on the finished head: the mean of its shape, hairline and hair over the face from the
    front (L1437) and its outline from the side (L1448)."""
    tag = 'check' if not st.endswith(BRAIDED) else 'check-braided'
    parts = hair_check(P, w, os.path.join(on, PAINTED_NAME), os.path.join(d, tag), *PICK_VIEW)
    over = parts.get('hair over face', 1.0)
    side = hair_side_shape(P, w, os.path.join(on, PAINTED_NAME), os.path.join(d, tag.replace('check', 'side')))
    print(
        'facemake: hair style %s: shape %.3f, hairline %.3f, over face %.3f, side %.3f'
        % (st, parts['hair shape'], parts['hairline'], over, side)
    )
    return (parts['hair shape'] + parts['hairline'] + over + side) / 4


BRAID_TIE, BRAID_WIDE, BRAID_LONG = 0.44, 0.47, 2.9
BRAID_LENGTHS = (1.5, 4.5)
BRAID_FOOT = 0.015
BRAID_ROWS, BRAID_PIXELS = 0.25, 200


def braid_size(w):
    """The braid's tie, length and width for rig/braid.py, in eye line to chin heights (L1451): its length from the
    art's side hair, the lowest hair below the tie, unless that hair runs off the picture's foot."""
    pts = json.load(open(w(SIDE_MARKS)))['pts']
    mask = np.asarray(Image.open(w(SIDE_HAIR))) > 127
    rows = np.nonzero(mask.any(1))[0]
    h = max(1.0, pts['152'][1] - pts['33'][1])
    long_ = BRAID_LONG
    if len(rows) and rows.max() < mask.shape[0] * (1 - BRAID_FOOT):
        long_ = float(np.clip((rows.max() - pts['33'][1]) / h - BRAID_TIE, *BRAID_LENGTHS))
    out = ['--tie', '%.3f' % BRAID_TIE, '--length', '%.3f' % long_, '--width', '%.3f' % BRAID_WIDE]
    return out + braid_colours(w, mask, pts['33'][1] + (BRAID_TIE + 0.4) * h, rows)


def braid_colours(w, mask, top, rows):
    """The art braid's colour near its tie (from top, BRAID_ROWS high) and at its tip (its lowest BRAID_ROWS of hair
    rows), the medians of the art's side picture under its hair mask (L1453: a braid fading from mauve to pink came
    out one dark mauve); none when either part has too few hair pixels."""
    art = np.asarray(Image.open(w(SIDE_CROP)).convert('RGB'))
    if art.shape[:2] != mask.shape or not len(rows):
        return []
    y = np.arange(mask.shape[0])[:, None]
    span = max(1.0, BRAID_ROWS * (rows.max() - top))
    near = mask & (y >= top) & (y < top + span)
    tip = mask & (y >= rows.max() - span)
    if near.sum() < BRAID_PIXELS or tip.sum() < BRAID_PIXELS:
        return []
    return ['--root', median_rgb(art, near), '--tip', median_rgb(art, tip)]


def median_rgb(art, mask):
    """The median colour of art's pixels under mask, as r,g,b."""
    return ','.join('%d' % c for c in np.median(art[mask], 0))


def art_band(P, w):
    """The braid's tie colour read from the art's side picture (tools/bandread.py, L1458), or None."""
    art = np.asarray(Image.open(w(SIDE_CROP)).convert('RGB'))
    mask = np.asarray(Image.open(w(SIDE_HAIR)).convert('L')) > 127
    if art.shape[:2] != mask.shape:
        return None
    band = read_band(art, mask, json.load(open(w(SIDE_MARKS)))['pts'], P['side']['facing'])
    print("facemake: the braid's band read from the art: %s" % (band or 'none'))
    return band


def plait(P, w, d, on, st):
    """The style on the head in on/ with its tail plaited into one braid (rig/braid.py, L1450), in d/braided/, or
    None when it would not plait."""
    bon = os.path.join(d, 'braided')
    os.makedirs(bon, exist_ok=True)
    for f in os.listdir(on):
        if f.endswith(JSON):
            shutil.copy(os.path.join(on, f), bon)
    cmd = [P['bpy'], os.path.join(KIT, 'rig', 'braid.py'), '--', os.path.join(on, PAINTED_NAME)]
    cmd += [os.path.join(bon, PAINTED_NAME), '--fit', w(FIT_FILE)] + braid_size(w)
    band = P.get('band') or art_band(P, w)
    if band:
        cmd += ['--band', ','.join(str(int(c)) for c in band)]
    code, said = run(cmd)
    if code:
        print('facemake: hair style %s not braided: %s' % (st, said.strip().splitlines()[-1:]))
        return None
    return bon


def style_on(P, S, src, d, pack, st):
    """One style built once with the spec (rig/human.py) and its hair put on the finished head src (rig/hairswap.py),
    in d/on/; None when the style did not build."""
    if not os.path.exists(os.path.join(d, 'build', 'rigged.blend')):
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, 'spec.json'), 'w', encoding='utf-8') as fo:
            json.dump({**S, 'hair_style': {**S['hair_style'], 'pack': pack, 'style': st}}, fo)
        cmd = [P['bpy'], HUMAN_TOOL, '--', os.path.join(d, 'spec.json'), os.path.join(d, 'build'), '--views', '']
        code, said = run(cmd, os.path.join(KIT, 'rig'))
        if code:
            print('facemake: hair style %s left out, it did not build: %s' % (st, said.strip().splitlines()[-1:]))
            return None
    on = os.path.join(d, 'on')
    os.makedirs(on, exist_ok=True)
    for f in os.listdir(os.path.dirname(src)):
        if f.endswith(JSON):
            shutil.copy(os.path.join(os.path.dirname(src), f), on)
    swap = [P['bpy'], os.path.join(KIT, 'rig', 'hairswap.py'), '--', src, os.path.join(d, 'build', 'rigged.blend')]
    must(swap + [os.path.join(on, PAINTED_NAME)], 'hair swap %s' % st)
    return on


def pick_hair(P, w):
    """The hairstyle most like the art's (L1423): the spec built once with each style of its pack, each hair put on
    the finished head (rig/hairswap.py) and scored with it on (hair_check), and the best by hair shape and hairline
    kept in w('haired') and written into spec-t.json. The look step's style from the hair's height and length chose a
    slicked tail for loose waves (shape .32 where a long style scored .60)."""
    S = json.load(open(w(FITTED_SPEC)))
    if not S.get('hair_style'):
        return
    src, rows = blend_of(w), []
    for pack, st, credit in hair_styles(S):
        d = os.path.join(w('hairpick'), st)
        on = style_on(P, S, src, d, pack, st)
        if not on:
            continue
        rows.append((score_style(P, w, d, on, st), st, on, pack, credit))
        bon = plait(P, w, d, on, st) if st in BRAID_FROM else None
        if bon:
            rows.append((score_style(P, w, d, bon, st + BRAIDED), st + BRAIDED, bon, pack, credit))
    shown = bool(P.get('band') or art_band(P, w))
    value, st, on, pack, credit = max([r for r in rows if r[1].endswith(BRAIDED) == shown] or rows)
    others = [r for r in rows if r[1].endswith(BRAIDED) != st.endswith(BRAIDED)]
    shutil.rmtree(w('haired'), ignore_errors=True)
    shutil.copytree(on, w('haired'))
    shutil.rmtree(w(BRAID_LOOK), ignore_errors=True)
    if others:
        shutil.copytree(max(others)[2], w(BRAID_LOOK))
    braid, st = st.endswith(BRAIDED), st.removesuffix(BRAIDED)
    S['hair_style'].update(pack=pack, style=st, braid=braid, second=BRAID_LOOK if others else None)
    if credit:
        S['hair_style']['credit'] = '%s by %s (CC-BY)' % (st, credit)
    with open(w(FITTED_SPEC), 'w', encoding='utf-8') as fo:
        json.dump(S, fo, indent=1)
    print('facemake: hair style %s picked (%.3f)' % (st, value))


def step_hair(P, w):
    """The hair most like the art's: its style picked by score (pick_hair, L1423), then brought to the art's colour
    (L1416): measured with it on, from the front (hair_check) and the side (hair_side, L1417), and toned
    (rig/hairtone.py) by the gain both views allow."""
    shutil.rmtree(w('haired'), ignore_errors=True)
    pick_hair(P, w)
    for n in range(HAIR_PASSES):
        src = blend_of(w)
        hair_check(P, w, src, w('hair-%d' % n))
        side = hair_side(P, w, src, w('hair-side-%d' % n))
        tmp = w('haired-new')
        shutil.rmtree(tmp, ignore_errors=True)
        os.makedirs(tmp)
        for f in os.listdir(os.path.dirname(src)):
            if f.endswith(JSON):
                shutil.copy(os.path.join(os.path.dirname(src), f), tmp)
        cmd = [P['bpy'], os.path.join(KIT, 'rig', 'hairtone.py'), '--', src, w('hair-%d/check/hair.json' % n)]
        must(cmd + [os.path.join(tmp, PAINTED_NAME)] + ([side] if side else []), 'hair tone')
        shutil.rmtree(w('haired'), ignore_errors=True)
        os.rename(tmp, w('haired'))


def step_gate(P, w):
    """The gate: every front part (tools/frontcheck.py), the hair (hair_check) and each three-quarter art's parts and
    outline bands (quarter_check, L1429) on the finished head, and its side (side_check, L1386; the tuner's last row
    for an older tune), the lowest of it and each other profile's (other_side, L1432). Returns the worst part, the
    side score and the parts."""
    parts = front_check(P, w, blend_of(w), w('gate'))
    shutil.rmtree(w('front'), ignore_errors=True)
    shutil.copytree(w('gate/check'), w('front'))
    side = side_check(P, w)
    if side is None:
        rounds = json.load(open(w('tune/tune.json')))
        rows = rounds if isinstance(rounds, list) else rounds.get('rounds', [])
        side = rows[-1].get('side', rows[-1]['score'])
    shown = gate_scores(parts)
    shown['jaw curve'] = jaw_check(P, w)
    front = (P['front']['art'], w(ART_MARKS), w('gate/0/' + FRONT_FILE), w('gate/' + RENDER_MARKS))
    shown.update(eye_check(P, *front, w('gate/eyes.json')))
    shown.update(lids_clear(P, w))
    shown.update(eye_look(P, w))
    path = w(MATCHED_SCORES)
    for part, c in (json.load(open(path))['scores'].get('clash', {}) if os.path.exists(path) else {}).items():
        shown['side %s, halfway (profiles %.1f%% apart)' % (part, 100 * c['clash'])] = c[
            'halfway'
        ]
    lines = w(MATCHED_SCORES)
    if os.path.exists(lines):
        shown.update({'side ' + k: v for k, v in json.load(open(lines))['scores'].items() if 'line' in k and v})
    shown.update(hair_check(P, w, blend_of(w), w('gate-hair')))
    for i, sd in enumerate(P.get('sides', [])):
        other = other_side(P, w, i, sd)
        shown['profile %d (%s)' % (i, sd['facing'])] = other
        side = min(side, other)
    for i, q in enumerate(P.get('quarters', [])):
        rep = quarter_check(P, w, blend_of(w), i, q)
        name = '3/4 %s' % rep['facing'] + (' %d' % i if any('3/4 %s ' % rep['facing'] in k for k in shown) else '')
        shown.update({'%s %s' % (name, k): float(rep[k]) for k in rep['scores']})
    return min(shown.values()), side, shown


def fit_pupil(P, w, d):
    """The pupils painted again for the person's own render size (L1519), read off the front check in d."""
    out = os.path.join(d, 'pupil.json')
    eye_check(P, P['front']['art'], w(ART_MARKS), os.path.join(d, '0', FRONT_FILE), os.path.join(d, RENDER_MARKS), out)
    render = irispaint.fitted_render(out)
    cmd = [P['bpy'], tool('irispaint.py'), P['front']['art'], w(ART_MARKS), w(EYES_PNG), '--data', P['data']]
    if render:
        must(cmd + ['--pupil-render', '%.3f' % render], 'pupil size')


def eye_check(P, art, art_marks, pic, marks, out):
    """Each eye of a render against the art's (tools/eyecheck.py, L1475): the opening's height, the iris's size and
    height, the pupil and the catchlight, as gate parts named 'eyes <reading>'."""
    must([P['bpy'], tool('eyecheck.py'), art, art_marks, pic, marks, out], 'eye check')
    return {'eyes ' + k: v for k, v in json.load(open(out))['scores'].items()}


def jaw_check(P, w):
    """The gate's front render against the art's jaw line (tools/jawcheck.py, L1464): its classes, then the score."""
    seg, out = w('gate/front-seg.npz'), w('gate/jaw.json')
    must([P['mp'], tool(HAIR_TOOL), w('gate/0/' + FRONT_FILE), seg, '--model', P['segmenter']], 'front classes')
    must([P['bpy'], tool('jawcheck.py'), w(ART_MARKS), w(HAIR_MAP), w('gate/' + RENDER_MARKS), seg, out], 'jaw check')
    return json.load(open(out))['jaw curve']


def gate_scores(parts):
    """The scores in a parts.json that the gate holds to the bar: the ones it names under "scores". An older file
    names none: then every number but the bar and the readings (skin_art, lash_model and the like), which are colours
    and darknesses for the tone step and never scores (a lash darkness of 0.37 is not a part at 0.37)."""
    names = parts.get('scores') or [
        k for k, v in parts.items() if isinstance(v, float) and k != 'bar' and not k.endswith(('_art', '_model'))
    ]
    return {k: float(parts[k]) for k in names}


def check_bar(P, code, rep):
    if 'front' in rep:
        rep['pass'] = rep['front'] >= P['bar'] and rep['side'] >= P['bar']
        if not rep['pass']:
            rep['owed'].append(
                'worst part %.3f, side %.3f against bars %.2f and %.2f; parts %s'
                % (rep['front'], rep['side'], P['bar'], P['bar'], rep['parts'])
            )
            code = 3
    return code


def run_step(P, rep, rounds, s, w):
    """Runs one step of the face by its name."""
    if s == 'tune':
        step_tune(P, w, rounds)
        for name, key in (('stuck', 'tune stuck'), ('past-limit', 'tune past limit')):
            if os.path.exists(w('tune/%s.json' % name)):
                rep[key] = json.load(open(w('tune/%s.json' % name)))
    elif s == 'gate':
        rep['front'], rep['side'], rep['parts'] = step_gate(P, w)
    else:
        globals()['step_' + s](P, w)
    if s == 'look':
        P['spec'] = w(LOOK_FILE)


def run_steps(P, argv, done, rep, rounds, start, w):
    """Runs every step from the start, keeping the ones whose answer is already in the work folder."""
    for i, s in enumerate(STEPS):
        if s == 'tune' and '--no-tune' in argv:
            break
        if i < start or (s in done and os.path.exists(w(done[s])) and '--from' not in argv):
            rep['steps'][s] = 'kept'
            if s == 'look' and os.path.exists(w(LOOK_FILE)):
                P['spec'] = w(LOOK_FILE)
            continue
        print('facemake: %s' % s, flush=True)
        run_step(P, rep, rounds, s, w)
        rep['steps'][s] = 'done'


def main(argv):
    """Reads the person and runs the steps from --from (or the first one with no answer) to the gate."""
    pos = [
        x
        for i, x in enumerate(argv)
        if not x.startswith('--') and (i == 0 or argv[i - 1] not in ('--from', '--rounds'))
    ]
    if len(pos) != 2:
        print('usage: facemake.py <person.json> <work_dir> [--from step] [--rounds n] [--no-tune]')
        return 1
    P = json.load(open(pos[0]))
    work = os.path.abspath(pos[1])
    os.makedirs(work, exist_ok=True)

    def w(name):
        """A path in the work folder."""
        return os.path.join(work, name)

    done = {
        'marks': SIDE_HAIR,
        'look': LOOK_FILE,
        'base': BASE_MARKS,
        'profile': SIDE_MARKS,
        'fit': FIT_FILE,
    }
    done.update(build=BUILT_FILE, paint=PAINTED_FILE, pose=POSE_FILE, camera=CAMERA_FILE, tune=BEST_FILE)
    if os.path.exists(w(CAMERA_FILE)):
        os.environ['CAM_DIST'] = str(json.load(open(w(CAMERA_FILE)))['dist'])
    elif 'camera' in P:
        os.environ['CAM_DIST'] = str(float(P['camera']))
    start = STEPS.index(argv[argv.index('--from') + 1]) if '--from' in argv else 0
    rounds = (
        argv[argv.index('--rounds') + 1] if '--rounds' in argv else str(level_rounds(P.get('level', LEVEL)))
    )
    P['bar'] = level_bar(P.get('level', LEVEL))
    rep = {
        'level': P.get('level', LEVEL),
        'bars': {'front': P['bar'], 'side': P['bar']},
        'steps': {},
        'owed': [],
        'pass': False,
    }
    code = 0
    try:
        run_steps(P, argv, done, rep, rounds, start, w)
        code = check_bar(P, code, rep)
    except Stop as e:
        rep['owed'].append(str(e))
        code = e.code
    with open(w('report.json'), 'w', encoding='utf-8') as fo:
        json.dump(rep, fo, indent=1)
    print(
        'facemake: %s'
        % (
            'PASS front %.3f side %.3f' % (rep['front'], rep['side'])
            if rep['pass']
            else '; '.join(rep['owed']) or 'stopped before the gate'
        )
    )
    return code


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
