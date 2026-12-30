"""tools/facemake.py - one command from a person's art to a built, painted and tuned realistic face that has passed the
face gate (L1315): every step of the face route in order, each step's answer kept so a rerun starts where the last
stopped, and a report that says what passed and what is owed.

    python3 tools/facemake.py <person.json> <work_dir> [--from step] [--rounds n, the level's most] [--no-tune]

person.json: {"spec": the base spec (rig/human.py: gender, age, skin, hair, lashes; "auto" for the hair's style or
colour, or the skin tone, reads them from the art), or {"female": spec, "male": spec} picked by "readme" (the
person's README, which names man or woman and the age), "front": {"art": picture,
"box": [x0, y0, x1, y1] (the front face on it, pixels; optional)}, "side": {"box": the profile's head on the same
picture (pixels), "facing": "left" or "right", "marks": hand-marked side_marks.json in the box's own pixels (optional:
tools/profilemarks.py finds them)},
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
over POSE_MIN), tune (tools/facetune.py on the side and the front, with the light), gaze (tools/eyegaze.py turns
the eyes to the art's gaze), tone (tools/skintone.py brings the skin to the art's colour), gate (the best dials set on
the newest blend, a front render, every part of tools/frontcheck.py, and the side score from the tuner).
Writes work_dir/report.json: {"front", "side", "bars", "pass", "owed", "steps"} and prints a line a step. Exit 0 when
the gate passes (every front part and the side at the person's fit level, "level" in person.json, LEVEL when
none), 1 when a step fails, 3 when the face misses a bar or the profile points need hand marks.

A spec with no lashes gets a CC0 lash set in the look step, darker than the hair: every real face has them, and a bare
lid lost the side score's eye line (the first close-up test person). The set is the one whose lash line reads nearest the
art's (specs/lash-styles.json, L1347); LASHES when the art's eyes cannot be read.
Works with: tools/mpmarks.py, tools/hairseg.py, tools/profilemarks.py, tools/facefit.py, rig/human.py,
rig/tunerender.py, tools/facebake.py, tools/hairspot.py, tools/irispaint.py, rig/applyface.py, tools/facetune.py,
tools/frontcheck.py.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import zipfile

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fitlevel import bar as level_bar, rounds as level_rounds

KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STEPS = [
    'marks',
    'look',
    'base',
    'profile',
    'fit',
    'build',
    'paint',
    'pose',
    'tune',
    'gaze',
    'tone',
    'hair',
    'gate',
]
HAIR_TALL, HAIR_LONG, HAIR_BOB, HAIR_TIED, HAIR_TAIL = 0.7, 0.6, -0.15, 0.12, 0.28
LASHES = 'mindfront_eyelashes_05'
HAIRS = {'tall': 'afro01', 'long': 'long01', 'bob': 'bob01', 'gathered': 'ponytail01', 'short': 'short02'}
LEVEL = 'realistic'
TONE_PASSES = 2
HAIR_PASSES = 2
PICK_VIEW = ('512', 4)
HAIR_LICENCES = ('CC0', 'CC-BY')
GAZE_PASSES = 2
BEARD_DARK, BEARD_SHARE = 0.6, 0.4
BEARD_ROUGH = 2.0
POSE_MIN = 0.05
TUNE_BACK, TUNE_UP = 1.27, 0.63
FIT_FRONT, FIT_BACK, FIT_UP, FIT_DOWN = 0.1, 1.5, 0.9, 0.25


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


def step_marks(P, w):
    """The art's front face points and its hair masks, front and side."""
    box = ['--box', ','.join(str(int(v)) for v in P['front']['box'])] if P['front'].get('box') else []
    must(
        [P['mp'], tool('mpmarks.py'), P['front']['art'], w('art-marks.json'), '--model', P['landmarker']] + box,
        'front points',
    )
    must(
        [P['mp'], tool('hairseg.py'), P['front']['art'], w('seg.npz'), '--model', P['segmenter']]
        + box
        + ['--box', ','.join(str(int(v)) for v in P['side']['box'])],
        'front hair mask',
    )
    x0, y0, x1, y1 = (int(v) for v in P['side']['box'])
    Image.open(P['front']['art']).convert('RGB').crop((x0, y0, x1, y1)).save(w('side-crop.png'))
    must(
        [P['mp'], tool('hairseg.py'), w('side-crop.png'), w('seg-side.npz'), '--model', P['segmenter']],
        'side hair mask',
    )
    S = np.load(w('seg-side.npz'))
    h = np.squeeze(S['hair']) > 0.25
    Image.fromarray((h * 255).astype(np.uint8)).save(w('side-hair.png'))
    im = np.asarray(Image.open(w('side-crop.png')))
    keep = (np.squeeze(S['cat']) != 0).astype(np.uint8) * 255
    Image.fromarray(np.dstack([im, keep])).save(w('side.png'))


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


def step_look(P, w):
    """What the spec leaves to the art ("auto"): the hair's style and colour from the hair masks, the skin tone from the
    cheek; the person's README (P["readme"]) gives gender and age. Writes look.json, the spec every later step uses."""
    spec = P['spec']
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
    A = np.array(json.load(open(w('art-marks.json')))['pts'])[:, :2]
    art = np.asarray(Image.open(P['front']['art']).convert('RGB')).astype(np.float32)
    hair = np.squeeze(np.load(w('seg.npz'))['hair']) > 0.5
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
        sh = np.asarray(Image.open(w('side-hair.png'))) > 127
        ear_y = (A[234, 1] + A[454, 1]) / 2 - P['side']['box'][1]
        sy, sx = np.nonzero(sh)
        back = sx > np.median(sx) if P['side'].get('facing', 'left') == 'left' else sx < np.median(sx)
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
            'facemake: look: hair %s (above %.2f, below %.2f, gathered %.2f), %s'
            % (kind, tall, drop, gathered, hair_hex)
        )
        hst = S.get('hair_style') or {}
        if hst.get('style') == 'auto':
            hst['style'] = HAIRS[kind]
        if hst.get('colour') == 'auto':
            hst['colour'] = hair_hex
    if not S.get('lashes'):
        dark = '#%02X%02X%02X' % tuple(int(hair_hex[i : i + 2], 16) * 2 // 5 for i in (1, 3, 5)) if hair_hex else None
        style, seen = lash_style(P['front']['art'], w('art-marks.json'))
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
    with open(w('look.json'), 'w', encoding='utf-8') as fo:
        json.dump(S, fo, indent=1)


def step_base(P, w):
    """The unfitted body built and rendered from the front, with its face points."""
    must([P['bpy'], 'human.py', '--', P['spec'], w('base'), '--views', ''], 'base build', cwd=os.path.join(KIT, 'rig'))
    with open(w('none.json'), 'w', encoding='utf-8') as fo:
        json.dump([{}], fo)
    must(
        [
            P['bpy'],
            os.path.join(KIT, 'rig', 'tunerender.py'),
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
        [P['mp'], tool('mpmarks.py'), w('base-front/0/front.png'), w('base-marks.json'), '--model', P['landmarker']],
        'base points',
    )


def step_profile(P, w):
    """The side points: the hand marks given, or found from the outline."""
    if P['side'].get('marks'):
        with open(P['side']['marks'], encoding='utf-8') as fi, open(w('side-marks.json'), 'w', encoding='utf-8') as fo:
            fo.write(fi.read())
        return
    code, out = run(
        [P['bpy'], tool('profilemarks.py'), w('side.png'), w('side-marks.json'), '--facing', P['side']['facing']]
    )
    if code == 3:
        os.remove(w('side-marks.json'))
        raise Stop('the profile points need hand marks (side.marks), or a closer profile: ' + out.splitlines()[-1], 3)
    if code:
        raise Stop('profile points failed: ' + out)


def step_fit(P, w):
    """The face fitted to the art, front and profile."""
    x0, y0 = P['side']['box'][:2]
    pts = {k: [v[0] + x0, v[1] + y0] for k, v in json.load(open(w('side-marks.json')))['pts'].items()}
    _, box = side_box(pts, Image.open(P['front']['art']).size, P['side']['facing'])
    side = {'art': P['front']['art'], 'facing': -1 if P['side']['facing'] == 'left' else 1, 'weight': 2.0, 'pts': pts}
    side.update(box, pts_w={'33': 3}, rows_w=4)
    with open(w('side.json'), 'w', encoding='utf-8') as fo:
        json.dump(side, fo, indent=1)
    must(
        [
            P['bpy'],
            tool('facefit.py'),
            P['spec'],
            w('base-front/0'),
            w('base-marks.json'),
            w('art-marks.json'),
            w('fit.json'),
            '--side',
            w('side.json'),
        ],
        'fit',
    )


def step_build(P, w):
    """The fitted spec, with a tune:<target> shape key one step past each dial's fitted weight, built, and tune:fill
    (L1393) under the chin, tune:lash-lift (L1396) on the upper lashes and tune:eye-front (L1399) round the eyes."""
    S = json.load(open(P['spec']))
    F = json.load(open(w('fit.json')))['detail']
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
    S['keys'] = keys
    with open(w('spec-t.json'), 'w', encoding='utf-8') as fo:
        json.dump(S, fo, indent=1)
    must(
        [P['bpy'], 'human.py', '--', w('spec-t.json'), w('build'), '--views', ''], 'build', cwd=os.path.join(KIT, 'rig')
    )
    must(
        [P['bpy'], os.path.join(KIT, 'rig', 'throatfill.py'), '--', w('build/rigged.blend'), w('fit.json')],
        'throat fill',
    )
    must([P['bpy'], os.path.join(KIT, 'rig', 'lashlift.py'), '--', w('build/rigged.blend')], 'lash lift')
    must([P['bpy'], os.path.join(KIT, 'rig', 'eyefront.py'), '--', w('build/rigged.blend')], 'eye front')
    must([P['bpy'], os.path.join(KIT, 'rig', 'nosewing.py'), '--', w('build/rigged.blend'), w('fit.json')], 'nose wing')


def beard(P, w):
    """['--beard'] when the art's chin (lower lip to chin, between the mouth's corners) is mostly far darker than its
    cheek (more than BEARD_SHARE under BEARD_DARK of the cheek's light) or more than BEARD_ROUGH times as rough (grey
    stubble): a beard, whose paint is kept. The hair segmenter is no help here: it calls a beard skin."""
    A = np.array(json.load(open(w('art-marks.json')))['pts'])[:, :2]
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


def step_paint(P, w):
    """The face painted from the art's skin, checked for stray hair, the irises painted, both put on the body."""
    S = json.load(open(w('spec-t.json')))
    hm = ['--hairmesh'] if S.get('hair_style') else []
    must(
        [
            P['bpy'],
            tool('facebake.py'),
            w('spec-t.json'),
            w('fit.json'),
            P['front']['art'],
            w('art-marks.json'),
            w('face.png'),
            '--hairseg',
            w('seg.npz'),
            '--data',
            P['data'],
        ]
        + hm,
        'face paint',
    )
    code, out = run(
        [P['bpy'], tool('hairspot.py'), w('fit.json'), w('face.png'), w('hairspot.jpg'), '--data', P['data']]
        + beard(P, w)
    )
    if code:
        raise Stop('stray hair on the face paint (see hairspot.jpg): ' + out.splitlines()[-1])
    must(
        [P['bpy'], tool('irispaint.py'), P['front']['art'], w('art-marks.json'), w('eyes.png'), '--data', P['data']],
        'iris paint',
    )
    must(
        [
            P['bpy'],
            os.path.join(KIT, 'rig', 'applyface.py'),
            '--',
            w('build/rigged.blend'),
            w('face.png'),
            w('build/painted.blend'),
            w('eyes.png'),
        ],
        'paint on the body',
    )


def step_pose(P, w):
    """The art's expression: each blendshape the art wears more than the base render."""
    a = json.load(open(w('art-marks.json'))).get('blend', {})
    m = json.load(open(w('base-marks.json'))).get('blend', {})
    pose = {
        k: round(v - m.get(k, 0), 3)
        for k, v in a.items()
        if k != '_neutral' and not k.startswith('eyeLook') and v - m.get(k, 0) > POSE_MIN
    }
    with open(w('pose.json'), 'w', encoding='utf-8') as fo:
        json.dump(pose, fo)


def step_tune(P, w, rounds):
    """The profile tuned: tools/facetune.py over the dials and the light, on a head whose eyes already look where the
    art's do (L1428): the bare build's eyes look straight ahead, so from the side no iris showed and the side eye was
    tuned on a white wedge that the later gaze step then changed."""
    if not os.path.exists(w('tune/best.json')) and not os.path.exists(w('gazed/painted.blend')):
        step_gaze(P, w)
    pts = json.load(open(w('side-marks.json')))['pts']
    box, _ = side_box(pts, Image.open(w('side.png')).size, P['side']['facing'])
    cmd = [
        sys.executable,
        tool('facetune.py'),
        w('spec-t.json'),
        blend_of(w),
        w('side.png'),
        w('side-marks.json'),
        w('fit.json'),
        w('tune'),
    ]
    cmd += ['--box', ','.join('%.3f' % v for v in box), '--facing', P['side']['facing'], '--hair', w('side-hair.png')]
    cmd += ['--pose', w('pose.json'), '--light', '--rounds', rounds, '--python', P['bpy']]
    cmd += ['--bar', str(P['bar'])]
    cmd += ['--front', ','.join((P['front']['art'], w('art-marks.json'), w('seg.npz')))]
    cmd += ['--mp', P['mp'], '--landmarker', P['landmarker']]
    if P.get('learn'):
        cmd += ['--learn', P['learn']]
    if P['side']['facing'] == 'right':
        cmd += ['--tag', 'left', '--yaw', '270']
    if os.path.exists(w('tune/best.json')):
        cmd += ['--start', w('tune/best.json')]
    must(cmd, 'tune')


def front_check(P, w, blend, out):
    """A front render of blend with the tuned dials and the pose, its face points and tools/frontcheck.py's parts in
    out/parts.json (the bar P['bar']). Returns the parts."""
    tuned = w('tune/best.json')
    best = json.load(open(tuned)) if os.path.exists(tuned) else {}
    with open(w('best-set.json'), 'w', encoding='utf-8') as fo:
        json.dump([best], fo)
    env = dict(os.environ, POSE=w('pose.json'))
    cmd = [
        P['bpy'],
        os.path.join(KIT, 'rig', 'tunerender.py'),
        '--',
        blend,
        out,
        '1024',
        'front',
        '0',
        w('best-set.json'),
    ]
    p = subprocess.run(cmd, capture_output=True, text=True, env=env, check=False)
    if p.returncode:
        raise Stop('front render failed: ' + (p.stdout + p.stderr).strip().splitlines()[-1])
    marks = os.path.join(out, 'marks.json')
    must(
        [P['mp'], tool('mpmarks.py'), os.path.join(out, '0', 'front.png'), marks, '--model', P['landmarker']],
        'front points',
    )
    cmd = [P['bpy'], tool('frontcheck.py'), P['front']['art'], w('art-marks.json'), os.path.join(out, '0', 'front.png')]
    cmd += [marks, os.path.join(out, 'check'), '--hairseg', w('seg.npz'), '--despill', '--bar', str(P['bar'])]
    must(cmd, 'front check', ok=(0, 1))
    return json.load(open(os.path.join(out, 'check', 'parts.json')))


def blend_of(w):
    """The blend the gate shows: the newest of the toned hair, the toned skin, the turned eyes and the painted build."""
    for d in ('haired', 'toned', 'gazed', 'build'):
        if os.path.exists(w(d + '/painted.blend')):
            return w(d + '/painted.blend')
    return w('build/painted.blend')


def step_gaze(P, w):
    """The eyes turned to look where the art's do (tools/eyegaze.py), measured from a front render each pass."""
    for d in ('gazed', 'toned'):
        shutil.rmtree(w(d), ignore_errors=True)
    for n in range(GAZE_PASSES):
        parts = front_check(P, w, blend_of(w), w('gaze-%d' % n))
        if parts['gaze'] >= P['bar'] and n:
            break
        src = blend_of(w)
        tmp = w('gazed-new')
        must([P['bpy'], tool('eyegaze.py'), src, w('fit.json'), w('gaze-%d/check/parts.json' % n), tmp], 'eye turn')
        shutil.rmtree(w('gazed'), ignore_errors=True)
        os.rename(tmp, w('gazed'))


def step_tone(P, w):
    """The skin brought to the art's colour on the cheeks (tools/skintone.py), measured from a front render."""
    shutil.rmtree(w('toned'), ignore_errors=True)
    for n in range(TONE_PASSES):
        front_check(P, w, blend_of(w), w('tone-%d' % n))
        tmp = w('toned-new')
        must([P['bpy'], tool('skintone.py'), blend_of(w), w('tone-%d/check/parts.json' % n), tmp], 'skin tone')
        shutil.rmtree(w('toned'), ignore_errors=True)
        os.rename(tmp, w('toned'))


def side_check(P, w):
    """The finished head scored from the side (L1386): tools/facetune.py with no rounds on the toned and gazed head,
    at the tune's best dials and light and laid by the tune's own fit, so what the gaze and tone steps changed in
    profile is seen. Returns its score, or None for a tune with no saved fit (an older one)."""
    if not os.path.exists(w('tune/laid.json')):
        return None
    pts = json.load(open(w('side-marks.json')))['pts']
    box, _ = side_box(pts, Image.open(w('side.png')).size, P['side']['facing'])
    cmd = [sys.executable, tool('facetune.py'), w('spec-t.json'), blend_of(w), w('side.png'), w('side-marks.json')]
    cmd += [w('fit.json'), w('gate-side'), '--box', ','.join('%.3f' % v for v in box), '--facing', P['side']['facing']]
    cmd += ['--hair', w('side-hair.png'), '--pose', w('pose.json'), '--rounds', '0', '--python', P['bpy']]
    cmd += ['--bar', str(P['bar']), '--start', w('tune/best.json'), '--laid', w('tune/laid.json')]
    if P['side']['facing'] == 'right':
        cmd += ['--tag', 'left', '--yaw', '270']
    shutil.rmtree(w('gate-side'), ignore_errors=True)
    must(cmd, 'side check', ok=(0, 2))
    return json.load(open(w('gate-side/tune.json')))[-1]['score']


def hair_check(P, w, blend, out, res='1024', samples=None):
    """The hair scored with it on (L1415): a front render of blend with the hair kept (rig/tunerender.py HAIR=1), its
    face points and hair (tools/mpmarks.py, tools/hairseg.py), and tools/hairlike.py's parts against the art's."""
    env = dict(os.environ, POSE=w('pose.json'), HAIR='1', **({'SAMPLES': str(samples)} if samples else {}))
    cmd = [P['bpy'], os.path.join(KIT, 'rig', 'tunerender.py'), '--', blend, out, res, 'front', '0']
    p = subprocess.run(cmd + [w('best-set.json')], capture_output=True, text=True, env=env, check=False)
    if p.returncode:
        raise Stop('hair render failed: ' + (p.stdout + p.stderr).strip().splitlines()[-1])
    pic, marks, seg = os.path.join(out, '0', 'front.png'), os.path.join(out, 'marks.json'), os.path.join(out, 'seg.npz')
    must([P['mp'], tool('mpmarks.py'), pic, marks, '--model', P['landmarker']], 'hair render points')
    must([P['mp'], tool('hairseg.py'), pic, seg, '--model', P['segmenter']], 'hair render hair')
    cmd = [P['bpy'], tool('hairlike.py'), P['front']['art'], w('art-marks.json'), w('seg.npz'), pic, marks, seg]
    box = ['--box', ','.join(str(int(v)) for v in P['front']['box'])] if P['front'].get('box') else []
    cmd += [os.path.join(out, 'check'), '--bar', str(P['bar'])] + box
    must(cmd, 'hair check', ok=(0, 1))
    return json.load(open(os.path.join(out, 'check', 'hair.json')))['parts']


def hair_side(P, w, blend, out):
    """The hair's median colour from the side, art and render (L1417), as hairtone.py reads it: a side render with the
    hair on (rig/tunerender.py HAIR=1, turned as side_check turns it), its hair (tools/hairseg.py), and the art's side
    under its own hair mask (side-crop.png, side-hair.png). Writes out/hair.json and returns its path."""
    env = dict(os.environ, POSE=w('pose.json'), HAIR='1')
    tag, yaw = ('left', '270') if P['side']['facing'] == 'right' else ('side', '90')
    cmd = [P['bpy'], os.path.join(KIT, 'rig', 'tunerender.py'), '--', blend, out, '1024', tag, yaw]
    p = subprocess.run(cmd + [w('best-set.json')], capture_output=True, text=True, env=env, check=False)
    if p.returncode:
        raise Stop('side hair render failed: ' + (p.stdout + p.stderr).strip().splitlines()[-1])
    pic, seg = os.path.join(out, '0', tag + '.png'), os.path.join(out, 'seg.npz')
    must([P['mp'], tool('hairseg.py'), pic, seg, '--model', P['segmenter']], 'side render hair')
    ren = np.asarray(Image.open(pic).convert('RGB')).astype(float)
    own = os.path.join(out, '0', tag + '-hair.png')
    rh = (
        np.asarray(Image.open(own).convert('RGBA').getchannel('A')) > 127
        if os.path.exists(own)
        else np.squeeze(np.load(seg)['hair']) > 0.5
    )
    art = np.asarray(Image.open(w('side-crop.png')).convert('RGB')).astype(float)
    ah = np.asarray(Image.open(w('side-hair.png'))) > 127
    if not rh.any() or not ah.any():
        return None
    f = os.path.join(out, 'hair.json')
    with open(f, 'w', encoding='utf-8') as fo:
        json.dump({'colour_art': np.median(art[ah], 0).tolist(), 'colour_render': np.median(ren[rh], 0).tolist()}, fo)
    return f


def hair_styles(S):
    """Every hairstyle the person tools hold (L1424): (pack, style, credit) for each folder under hair/ in each pack zip
    beside the spec's own, those whose pack list marks them CC0 or CC-BY (credit: the author to name for CC-BY)."""
    packs = S.get('packs', os.path.join(KIT, 'third_party', 'makehuman', 'packs'))
    found = []
    for zn in sorted(f for f in os.listdir(packs) if f.endswith('.zip')):
        with zipfile.ZipFile(os.path.join(packs, zn)) as z:
            names = z.namelist()
            info = {}
            for n in names:
                if n.startswith('packs/') and n.endswith('.json'):
                    info.update(json.loads(z.read(n)))
            for st in sorted({n.split('/')[1] for n in names if n.startswith('hair/') and n.count('/') > 1}):
                lic = (info.get(st) or {}).get('license', 'CC0' if zn == S['hair_style']['pack'] else '')
                if lic in HAIR_LICENCES:
                    found.append((zn, st, (info.get(st) or {}).get('author', '') if lic == 'CC-BY' else ''))
    return found


def pick_hair(P, w):
    """The hairstyle most like the art's (L1423): the spec built once with each style of its pack, each hair put on
    the finished head (rig/hairswap.py) and scored with it on (hair_check), and the best by hair shape and hairline
    kept in w('haired') and written into spec-t.json. The look step's style from the hair's height and length chose a
    slicked tail for loose waves (shape .32 where a long style scored .60)."""
    S = json.load(open(w('spec-t.json')))
    if not S.get('hair_style'):
        return
    src, rows = blend_of(w), []
    for pack, st, credit in hair_styles(S):
        d = w('hairpick', st)
        if not os.path.exists(os.path.join(d, 'build', 'rigged.blend')):
            os.makedirs(d, exist_ok=True)
            with open(os.path.join(d, 'spec.json'), 'w', encoding='utf-8') as fo:
                json.dump({**S, 'hair_style': {**S['hair_style'], 'pack': pack, 'style': st}}, fo)
            cmd = [P['bpy'], 'human.py', '--', os.path.join(d, 'spec.json'), os.path.join(d, 'build'), '--views', '']
            code, said = run(cmd, os.path.join(KIT, 'rig'))
            if code:
                print('facemake: hair style %s left out, it did not build: %s' % (st, said.strip().splitlines()[-1:]))
                continue
        on = os.path.join(d, 'on')
        os.makedirs(on, exist_ok=True)
        for f in os.listdir(os.path.dirname(src)):
            if f.endswith('.json'):
                shutil.copy(os.path.join(os.path.dirname(src), f), on)
        swap = [P['bpy'], os.path.join(KIT, 'rig', 'hairswap.py'), '--', src, os.path.join(d, 'build', 'rigged.blend')]
        must(swap + [os.path.join(on, 'painted.blend')], 'hair swap %s' % st)
        parts = hair_check(P, w, os.path.join(on, 'painted.blend'), os.path.join(d, 'check'), *PICK_VIEW)
        rows.append(((parts['hair shape'] + parts['hairline']) / 2, st, on, pack, credit))
        print('facemake: hair style %s: shape %.3f, hairline %.3f' % (st, parts['hair shape'], parts['hairline']))
    value, st, on, pack, credit = max(rows)
    shutil.rmtree(w('haired'), ignore_errors=True)
    shutil.copytree(on, w('haired'))
    S['hair_style'].update(pack=pack, style=st)
    if credit:
        S['hair_style']['credit'] = '%s by %s (CC-BY)' % (st, credit)
    with open(w('spec-t.json'), 'w', encoding='utf-8') as fo:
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
            if f.endswith('.json'):
                shutil.copy(os.path.join(os.path.dirname(src), f), tmp)
        cmd = [P['bpy'], os.path.join(KIT, 'rig', 'hairtone.py'), '--', src, w('hair-%d/check/hair.json' % n)]
        must(cmd + [os.path.join(tmp, 'painted.blend')] + ([side] if side else []), 'hair tone')
        shutil.rmtree(w('haired'), ignore_errors=True)
        os.rename(tmp, w('haired'))


def step_gate(P, w):
    """The gate: every front part (tools/frontcheck.py) and the hair (hair_check) on the finished head, and its side (side_check, L1386; the
    tuner's last row for an older tune). Returns the worst front part, the side score and the parts."""
    parts = front_check(P, w, blend_of(w), w('gate'))
    shutil.rmtree(w('front'), ignore_errors=True)
    shutil.copytree(w('gate/check'), w('front'))
    side = side_check(P, w)
    if side is None:
        rounds = json.load(open(w('tune/tune.json')))
        rows = rounds if isinstance(rounds, list) else rounds.get('rounds', [])
        side = rows[-1].get('side', rows[-1]['score'])
    shown = gate_scores(parts)
    shown.update(hair_check(P, w, blend_of(w), w('gate-hair')))
    return min(shown.values()), side, shown


def gate_scores(parts):
    """The scores in a parts.json that the gate holds to the bar: the ones it names under "scores". An older file
    names none: then every number but the bar and the readings (skin_art, lash_model and the like), which are colours
    and darknesses for the tone step and never scores (a lash darkness of 0.37 is not a part at 0.37)."""
    names = parts.get('scores') or [
        k for k, v in parts.items() if isinstance(v, float) and k != 'bar' and not k.endswith(('_art', '_model'))
    ]
    return {k: float(parts[k]) for k in names}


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
        'marks': 'side-hair.png',
        'look': 'look.json',
        'base': 'base-marks.json',
        'profile': 'side-marks.json',
        'fit': 'fit.json',
    }
    done.update(build='build/rigged.blend', paint='build/painted.blend', pose='pose.json', tune='tune/best.json')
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
        for i, s in enumerate(STEPS):
            if s == 'tune' and '--no-tune' in argv:
                break
            if i < start or (s in done and os.path.exists(w(done[s])) and '--from' not in argv):
                rep['steps'][s] = 'kept'
                if s == 'look' and os.path.exists(w('look.json')):
                    P['spec'] = w('look.json')
                continue
            print('facemake: %s' % s, flush=True)
            if s == 'tune':
                step_tune(P, w, rounds)
            elif s == 'gate':
                rep['front'], rep['side'], rep['parts'] = step_gate(P, w)
            else:
                globals()['step_' + s](P, w)
            if s == 'look':
                P['spec'] = w('look.json')
            rep['steps'][s] = 'done'
        if 'front' in rep:
            rep['pass'] = rep['front'] >= P['bar'] and rep['side'] >= P['bar']
            if not rep['pass']:
                rep['owed'].append(
                    'worst front part %.3f, side %.3f against bars %.2f and %.2f; parts %s'
                    % (rep['front'], rep['side'], P['bar'], P['bar'], rep['parts'])
                )
                code = 3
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
