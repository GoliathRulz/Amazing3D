"""tools/facemake.py - one command from a person's art to a built, painted and tuned realistic face that has passed the
face gate (L1315): every step of the face route in order, each step's answer kept so a rerun starts where the last
stopped, and a report that says what passed and what is owed.

    python3 tools/facemake.py <person.json> <work_dir> [--from step] [--rounds 4] [--no-tune]

person.json: {"spec": the base spec (rig/human.py: gender, age, skin, hair, lashes), "front": {"art": picture,
"box": [x0, y0, x1, y1] (the front face on it, pixels; optional)}, "side": {"box": the profile's head on the same
picture (pixels), "facing": "left" or "right", "marks": hand-marked side_marks.json in the box's own pixels (optional:
tools/profilemarks.py finds them)},
"bpy": a python with Blender's bpy and scipy, "mp": a python with mediapipe, "landmarker": face_landmarker.task,
"segmenter": selfie_multiclass_256x256.tflite, "data": MakeHuman's data folder}. Paths are as given (absolute is best).
Flow: the steps (STEPS, each writes into work_dir and is skipped when its answer is there): marks (the art's 478 face
points and hair masks, and the profile cut out of the same picture: the segmenter's background made clear), base (the
unfitted body built and rendered from the front, its points), profile (the side points: given, or found; a refused
find stops here and asks for hand marks), fit (tools/facefit.py, front and profile), build (the fitted spec with a
tune:<target> shape key per specs/face-dials.json target, built), paint (tools/facebake.py, tools/hairspot.py must
pass, tools/irispaint.py, rig/applyface.py), pose (the art's expression from the blendshape scores, art less render,
over POSE_MIN), tune (tools/facetune.py on the side, with the light), gate (the best dials set on the blend, a front
render, tools/frontcheck.py, and the side score from the tuner).
Writes work_dir/report.json: {"front", "side", "bars", "pass", "owed", "steps"} and prints a line a step. Exit 0 when
the gate passes (front FRONT_BAR, side SIDE_BAR), 1 when a step fails, 3 when the face misses a bar or the profile
points need hand marks.

Works with: tools/mpmarks.py, tools/hairseg.py, tools/profilemarks.py, tools/facefit.py, rig/human.py,
rig/tunerender.py, tools/facebake.py, tools/hairspot.py, tools/irispaint.py, rig/applyface.py, tools/facetune.py,
tools/frontcheck.py.
"""

import json
import os
import subprocess
import sys

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter

KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STEPS = ['marks', 'base', 'profile', 'fit', 'build', 'paint', 'pose', 'tune', 'gate']
FRONT_BAR, SIDE_BAR = 0.80, 0.90
BEARD_DARK, BEARD_SHARE = 0.6, 0.4
BEARD_ROUGH = 2.0
POSE_MIN = 0.05
TUNE_BACK, TUNE_UP = 1.27, 0.63
FIT_FRONT, FIT_BACK, FIT_UP, FIT_DOWN = 0.1, 1.5, 0.9, 0.05


class Stop(Exception):
    """A step that cannot go on: its message, and the exit code it asks for."""

    def __init__(self, msg, code=1):
        """Keeps the message and the exit code the route ends with."""
        super().__init__(msg)
        self.code = code


def run(cmd, cwd=None):
    """Runs one tool; stops the route with its last lines when it fails. Returns its exit code and its output."""
    p = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, cwd=cwd)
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
    """The fitted spec, with a tune:<target> shape key one step past each dial's fitted weight, built."""
    S = json.load(open(P['spec']))
    F = json.load(open(w('fit.json')))['detail']
    S['detail'] = {**S.get('detail', {}), **F}
    keys = dict(S.get('keys', {}))
    for t in json.load(open(os.path.join(KIT, 'specs', 'face-dials.json')))['targets']:
        keys['tune:' + t] = {'detail': {t: S['detail'].get(t, 0.0) + 1}}
    S['keys'] = keys
    with open(w('spec-t.json'), 'w', encoding='utf-8') as fo:
        json.dump(S, fo, indent=1)
    must(
        [P['bpy'], 'human.py', '--', w('spec-t.json'), w('build'), '--views', ''], 'build', cwd=os.path.join(KIT, 'rig')
    )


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
    """The profile tuned: tools/facetune.py over the dials and the light."""
    pts = json.load(open(w('side-marks.json')))['pts']
    box, _ = side_box(pts, Image.open(w('side.png')).size, P['side']['facing'])
    cmd = [
        sys.executable,
        tool('facetune.py'),
        w('spec-t.json'),
        w('build/painted.blend'),
        w('side.png'),
        w('side-marks.json'),
        w('fit.json'),
        w('tune'),
    ]
    cmd += ['--box', ','.join('%.3f' % v for v in box), '--facing', P['side']['facing'], '--hair', w('side-hair.png')]
    cmd += ['--pose', w('pose.json'), '--light', '--rounds', rounds, '--python', P['bpy']]
    if os.path.exists(w('tune/best.json')):
        cmd += ['--start', w('tune/best.json')]
    must(cmd, 'tune')


def step_gate(P, w):
    """The best dials on the blend, a front render and its check; the side score from the tuner. Returns both scores."""
    best = json.load(open(w('tune/best.json')))
    with open(w('best-set.json'), 'w', encoding='utf-8') as fo:
        json.dump([best], fo)
    env = dict(os.environ, POSE=w('pose.json'))
    p = subprocess.run(
        [
            P['bpy'],
            os.path.join(KIT, 'rig', 'tunerender.py'),
            '--',
            w('build/painted.blend'),
            w('gate'),
            '1024',
            'front',
            '0',
            w('best-set.json'),
        ],
        capture_output=True,
        text=True,
        env=env,
    )
    if p.returncode:
        raise Stop('gate render failed: ' + (p.stdout + p.stderr).strip().splitlines()[-1])
    must(
        [P['mp'], tool('mpmarks.py'), w('gate/0/front.png'), w('gate-marks.json'), '--model', P['landmarker']],
        'gate points',
    )
    must(
        [
            P['bpy'],
            tool('frontcheck.py'),
            P['front']['art'],
            w('art-marks.json'),
            w('gate/0/front.png'),
            w('gate-marks.json'),
            w('front'),
            '--hairseg',
            w('seg.npz'),
            '--despill',
        ],
        'front check',
        ok=(0, 1),
    )
    front = json.load(open(w('front/facelike/facelike-front.json')))['score']
    rounds = json.load(open(w('tune/tune.json')))
    side = max(r['score'] for r in (rounds if isinstance(rounds, list) else rounds.get('rounds', [])))
    return front, side


def main(argv):
    """Reads the person and runs the steps from --from (or the first one with no answer) to the gate."""
    pos = [
        x
        for i, x in enumerate(argv)
        if not x.startswith('--') and (i == 0 or argv[i - 1] not in ('--from', '--rounds'))
    ]
    if len(pos) != 2:
        print('usage: facemake.py <person.json> <work_dir> [--from step] [--rounds 4] [--no-tune]')
        return 1
    P = json.load(open(pos[0]))
    work = os.path.abspath(pos[1])
    os.makedirs(work, exist_ok=True)

    def w(name):
        """A path in the work folder."""
        return os.path.join(work, name)

    done = {'marks': 'side-hair.png', 'base': 'base-marks.json', 'profile': 'side-marks.json', 'fit': 'fit.json'}
    done.update(build='build/rigged.blend', paint='build/painted.blend', pose='pose.json', tune='tune/best.json')
    start = STEPS.index(argv[argv.index('--from') + 1]) if '--from' in argv else 0
    rounds = argv[argv.index('--rounds') + 1] if '--rounds' in argv else '4'
    rep = {'bars': {'front': FRONT_BAR, 'side': SIDE_BAR}, 'steps': {}, 'owed': [], 'pass': False}
    code = 0
    try:
        for i, s in enumerate(STEPS):
            if s == 'tune' and '--no-tune' in argv:
                break
            if i < start or (s in done and os.path.exists(w(done[s])) and '--from' not in argv):
                rep['steps'][s] = 'kept'
                continue
            print('facemake: %s' % s, flush=True)
            if s == 'tune':
                step_tune(P, w, rounds)
            elif s == 'gate':
                rep['front'], rep['side'] = step_gate(P, w)
            else:
                globals()['step_' + s](P, w)
            rep['steps'][s] = 'done'
        if 'front' in rep:
            rep['pass'] = rep['front'] >= FRONT_BAR and rep['side'] >= SIDE_BAR
            if not rep['pass']:
                rep['owed'].append(
                    'front %.3f, side %.3f against bars %.2f and %.2f'
                    % (rep['front'], rep['side'], FRONT_BAR, SIDE_BAR)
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
