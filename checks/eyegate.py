"""Eye gate: one command that decides whether a model's eyes are done, and writes the record delivery asks for (L1202).

It holds two faults. Leftover paint: the drawn eye still on the skin beside, under or round the built one. Shape: the
part of each built eye a player sees from the front is not the eye the art draws, or sits off it. What a check could not
judge (no part named for an eye, too little skin round one, an eye with no eye in the art) is a fail here, and the
number of eyes must be the art's. The record beside the model carries the file's own sha256, so one made for another
build counts for nothing.

Usage: python3 tools/eyegate.py model.glb [model.pc.glb model.phone.glb] --art front.png --outline eyes.json
           [--proj proj.json] [--py blender-python] [--looked picture.png "what the picture shows"] [--worn MESH[,MESH]]
           [--sheer MESH[,MESH]]
       python3 tools/eyegate.py model.glb --side side.png --faces left|right --outline eyes.json [--proj proj.json]
       python3 tools/eyegate.py model.glb --none "why the art has no eyes"
       python3 tools/eyegate.py --self-test
  --art      the ORIGINAL straight front painting, eyes still drawn in (never the copy with its eyes painted out)
  --outline  {"eyes": [[[x, y], ...], ...]}: each eye traced whole on that painting, its white included, in its pixels
  --side     an animal with its eyes on the sides of its head (a horse): the painting seen from the side it faces to in
             the picture. Each eye is judged from its own side, the far one on the mirrored painting; both must pass
  --looked   a close-up and what it shows, for a glow or a glossy rim that is no eye: it answers one of the two paint
             signs (the skin round an eye, or the front view), never both at once and never a second eye further out
  --worn     worn pieces beside an eye, by name (a bridle): the paint is judged with them taken off, so a brown strap on
             a white coat is not read as eye white. The eye's shape is still judged with them on, and the record names them
  --sheer    pieces a player sees the eye through, by name (a beekeeper's net): the eye's shape is judged with these
             taken off, as threads across an eye are not a missing part of it. The record names them. Never a solid piece
  Needs numpy, Pillow and Blender's python (bpy), as the two checks it runs do.

Flow: run tools/eyepaint.py on each file (paint, and the seen part of each eye), lay that part on the outline with
tools/eyeart.py --visible, read both answers strictly, write <model>.eyes.json, exit 1 when any file fails.
Works with: tools/eyepaint.py (S141), tools/eyeart.py (S149), tools/eyesockets.py (the fix), tools/glbcheck.mjs
--deliver (S152, refuses a character without a passed record).
"""

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile

from wornoff import take_off

MODEL_FILE = r'\.(glb|gltf)$'
OUTLINE_FILE = 'e.json'


HERE = os.path.dirname(os.path.abspath(__file__))


def read_paint(code, text, want, looked):
    """Return why the paint check's answer is not a clean pass, as a list, empty when it is one."""
    bad = []
    if 'nothing to check' in text:
        return ['no built eye was found: name each eyeball part for an eye']
    if not re.search(r'^eyepaint: .*: (pass|FAIL)', text, re.M):
        return ['the paint check gave no answer (exit %d)' % code]
    ring, view = bool(code) or 'FAIL' in text, 'WARN' in text
    if 'could not read' in text:
        bad.append('the skin picture could not be read')
    elif '(second eye)' in text:
        bad.append('a second painted eye shows on the skin further out')
    elif ring and view:
        bad.append('painted eye is left on the skin, and it shows from the front')
    elif ring and not looked:
        bad.append('eye-coloured paint lies on the skin round an eye: clean it, or answer it with --looked')
    elif view and not looked:
        bad.append('the front view shows eye paint beside an eye: clean it, or answer it with --looked')
    words = text.split()
    judged = {
        w[:-1] for w, of, ring_ in zip(words, words[2:], words[4:]) if w[-1] == ':' and (of, ring_) == ('of', 'ring')
    }
    if len(judged) != want:
        bad.append('%d eyes judged for paint, the art has %d' % (len(judged), want))
    if 'not judged' in text:
        bad.append('an eye has too little skin round it to judge: check a finer version of the head')
    return bad


def read_shape(code, text, want):
    """Return why the shape check's answer is not a clean pass, as a list, empty when it is one."""
    try:
        r = json.loads(text)
    except ValueError:
        return ['the shape check gave no answer (exit %d)' % code]
    seen = [m for m in r.get('measured', []) if 'iou' in m]
    bad = ['%s %s' % (m['eye'], ' and '.join(m['why'])) for m in r.get('fails', [])]
    if len(seen) != want:
        bad.append('%d eyes matched to an eye in the art, the art has %d' % (len(seen), want))
    return bad


def eye_parts(path):
    """Return the names of a model's parts that are named for an eye, read from its file."""
    b = open(path, 'rb').read()
    j = json.loads(b[20 : 20 + int.from_bytes(b[12:16], 'little')] if b[:4] == b'glTF' else b)
    names = [n.get('name') or '' for n in j.get('nodes', []) if 'mesh' in n]
    return [n for n in names if re.search('eye|pupil|iris', n, re.I)]


def run(cmd):
    """Run one check and return its exit code and everything it printed that is an answer."""
    p = subprocess.run(cmd, capture_output=True, text=True, check=False)
    return p.returncode, p.stdout


def mirrored(art, outline, proj, folder):
    """Write the mirror image of a side painting, its eye outline and its placing, and return the three paths."""
    from PIL import Image, ImageOps

    im = Image.open(art)
    out = [os.path.join(folder, n) for n in ('art.png', 'eyes.json', 'proj.json')]
    ImageOps.mirror(im).save(out[0])
    eyes = [[[im.width - x, y] for x, y in e] for e in json.load(open(outline))['eyes']]
    with open(out[1], 'w', encoding='utf-8') as f:
        json.dump({'eyes': eyes}, f)
    if not proj:
        return out[0], out[1], None
    place = json.load(open(proj))['front']
    with open(out[2], 'w', encoding='utf-8') as f:
        json.dump({'front': [place[0], im.width - place[1], *place[2:]]}, f)
    return out


def views(a, opt, mirror=None):
    """Return each view to judge: its eyepaint words, art, outline and placing. One from the front, two for --side."""
    here = (opt('--side') or opt('--art'), opt('--outline'), opt('--proj'))
    if '--side' not in a:
        return [([], *here)]
    other = 'left' if opt('--faces') == 'right' else 'right'
    return [
        (['--from', opt('--faces')], *here),
        (['--from', other], *(mirror(*here) if mirror else mirrored(*here, tempfile.mkdtemp()))),
    ]


def refused(worn):
    """Return whether taking these pieces off a tiny made-up model is refused."""
    size = {'body': 90, 'bridle': 9, 'eye_L': 9}
    j = {
        'nodes': [{'name': k, 'mesh': i} for i, k in enumerate(size)],
        'meshes': [{'primitives': [{'attributes': {'POSITION': i}}]} for i in range(len(size))],
        'accessors': [{'count': n} for n in size.values()],
    }
    text, folder = json.dumps(j).encode(), tempfile.mkdtemp()
    text += b' ' * (-len(text) % 4)
    made, out = os.path.join(folder, 'a.glb'), os.path.join(folder, 'b.glb')
    with open(made, 'wb') as f:
        f.write(b'glTF' + (2).to_bytes(4, 'little') + (20 + len(text)).to_bytes(4, 'little'))
        f.write(len(text).to_bytes(4, 'little') + b'JSON' + text)
    try:
        take_off(made, out, worn)
    except ValueError:
        return True
    return sorted(set(size) - set(worn)) != sorted(eye_parts(out) + ['body'])


def self_test():
    """Hold the strict reading: each answer the checks let through must fail here, and a clean one must pass."""
    ring = 'eyepaint: a.glb: pass (eye1: 0.0% of 90 ring points look; eye2: 0.1% of 88 ring points look)'
    shape = json.dumps({'measured': [{'eye': 'eye1', 'iou': 0.9}, {'eye': 'eye2', 'iou': 0.9}], 'fails': []})
    lost = json.dumps({'measured': [{'eye': 'eye1', 'iou': 0.9}, {'eye': 'eye2', 'spot': 0}], 'fails': []})
    tests = [
        ('a clean paint answer passes', not read_paint(0, ring, 2, False)),
        ('no built eye fails', read_paint(0, 'eyepaint: no built eyes or no skin, nothing to check', 2, False)),
        ('an eye not judged fails', read_paint(0, 'eyepaint: a.glb: pass (eye1: 3 skin points, not judged)', 1, False)),
        ('a front view warning fails', read_paint(0, 'eyepaint: a.glb: WARN painted eye\n' + ring, 2, False)),
        ('a warning looked at passes', not read_paint(0, 'eyepaint: a.glb: WARN painted eye\n' + ring, 2, True)),
        ('ring paint fails', read_paint(1, ring.replace('pass', 'FAIL'), 2, False)),
        ('ring paint looked at passes', not read_paint(1, ring.replace('pass', 'FAIL'), 2, True)),
        ('both signs fail, looked at or not', read_paint(1, 'WARN\n' + ring.replace('pass', 'FAIL'), 2, True)),
        (
            'a second eye fails, looked at or not',
            read_paint(1, ring.replace('pass', 'FAIL eye1 (second eye)'), 2, True),
        ),
        ('a missing eye fails', read_paint(0, ring, 3, False)),
        ('a crash fails', read_paint(1, '', 2, False)),
        ('a clean shape answer passes', not read_shape(0, shape, 2)),
        ('an eye with no spot in the art fails', read_shape(0, lost, 2)),
        ('an eye is never worn', refused(['eye_L'])),
        ('the body is never worn', refused(['body'])),
        ('a name the model lacks is refused', refused(['hat'])),
        ('a strap comes off', not refused(['bridle'])),
        ('a net before the eyes comes off by name, an eye never does', not refused(['bridle']) and refused(['lid_L'])),
        ('no eyes measured fails', read_shape(0, '{"eyes": 0, "fails": []}', 2)),
        ('a shape crash fails', read_shape(1, '', 2)),
    ]
    both = {'--side': 's.png', '--faces': 'right', '--outline': OUTLINE_FILE}.get
    one = {'--art': 'f.png', '--outline': OUTLINE_FILE}.get
    pair = views(['--side'], both, lambda *here: ('m.png', 'm.json', None))
    tests += [
        ('a front painting is judged once, from the front', views([], one) == [([], 'f.png', OUTLINE_FILE, None)]),
        ('a side painting judges both sides', [v[0] for v in pair] == [['--from', 'right'], ['--from', 'left']]),
        ('the far side is judged on the mirrored painting', [v[1] for v in pair] == ['s.png', 'm.png']),
    ]
    bad = [name for name, ok in tests if not ok]
    print('eyegate: self-test ' + ('passes' if not bad else 'FAILS: ' + '; '.join(bad)))
    return 1 if bad else 0


def check_eye_shapes(a, bare, f, looked, opt, rec, through, want, worn):
    for words, pic, trace, place in views(a, opt):
        seen = os.path.join(tempfile.mkdtemp(), 'seen.npz')
        paint = [
            opt('--py') or sys.executable,
            os.path.join(HERE, 'eyepaint.py'),
            '--',
            through,
            '--visible',
            seen,
        ]
        code, text = run(paint + words)
        if worn:
            code, text = run([bare if p == through else p for p in paint[:-2]] + words)
        side = ' '.join(words[1:] + ['side: ']) if words else ''
        rec['fails'] += [side + why for why in read_paint(code, text, want, looked)]
        shape = [sys.executable, os.path.join(HERE, 'eyeart.py'), '--visible', seen, '--art', pic]
        shape += ['--outline', trace] + (['--proj', place] if place else [])
        png = re.sub(MODEL_FILE, ('.' + words[1] if words else '') + '.eyes.png', f)
        code, text = run(shape + ['--png', png])
        rec['fails'] += [side + why for why in read_shape(code, text, want)]
    if '--side' in a:
        rec['seen'] = 'each eye from its own side'


def write_record(f, rec, worst):
    rec['result'] = 'fail' if rec['fails'] else 'pass'
    with open(re.sub(MODEL_FILE, '.eyes.json', f), 'w', encoding='utf-8') as out:
        json.dump(rec, out, indent=1)
    print('eyegate: %s: %s' % (os.path.basename(f), 'pass' if not rec['fails'] else 'FAIL ' + '; '.join(rec['fails'])))
    worst = max(worst, 1 if rec['fails'] else 0)
    return worst


def without_worn(f, rec, worn, sheer):
    bare = through = f
    if worn:
        bare, rec['worn'] = os.path.join(tempfile.mkdtemp(), 'bare.glb'), worn
        take_off(f, bare, worn)
    if sheer:
        through, rec['sheer'] = os.path.join(tempfile.mkdtemp(), 'through.glb'), sheer
        take_off(f, through, sheer)
    return bare, through


def check_files(a, art, files, looked, none, opt, sheer, want, worn, worst):
    for f in files:
        rec = {'sha256': hashlib.sha256(open(f, 'rb').read()).hexdigest(), 'eyes': want, 'fails': []}
        if none is not None:
            rec['none'] = none
            if eye_parts(f):
                rec['fails'].append('--none was given, but the model has eyes: ' + ', '.join(eye_parts(f)[:4]))
        else:
            try:
                bare, through = without_worn(f, rec, worn, sheer)
            except ValueError as e:
                print('eyegate: %s: %s' % (os.path.basename(f), e))
                return 2
            check_eye_shapes(a, bare, f, looked, opt, rec, through, want, worn)
            rec['art'] = {'file': os.path.basename(art), 'sha256': hashlib.sha256(open(art, 'rb').read()).hexdigest()}
            if looked:
                rec['looked'] = looked
        worst = write_record(f, rec, worst)
    return worst


def read_parts(a, art, files, looked, none, opt, want):
    if '--side' in a and opt('--faces') not in ('left', 'right'):
        print('eyegate: --side needs --faces left or right, the way the painting faces')
        return 2
    worst, worn = 0, (opt('--worn') or '').split(',') if '--worn' in a else []
    sheer = (opt('--sheer') or '').split(',') if '--sheer' in a else []
    return check_files(a, art, files, looked, none, opt, sheer, want, worn, worst)


def check_usage(a, art, files, looked, none, opt, want):
    if not files or (none is None and (not art or want < 1)) or (none is not None and len(none) < 20):
        print(
            'usage: python3 tools/eyegate.py model.glb ... --art front.png --outline eyes.json | --none "why the art has no eyes"'
        )
        return 2
    return read_parts(a, art, files, looked, none, opt, want)


def read_looked(a, art, files, looked, none, opt, want):
    if '--looked' in a:
        i = a.index('--looked')
        looked = {'picture': a[i + 1], 'shows': a[i + 2] if len(a) > i + 2 else ''}
        if not os.path.exists(looked['picture']) or len(looked['shows']) < 20:
            print('eyegate: --looked needs a picture that exists and a sentence saying what it shows')
            return 2
    return check_usage(a, art, files, looked, none, opt, want)


def main(a):
    """Check every file on the command line, write its record, and return the exit code."""
    if '--self-test' in a:
        return self_test()

    def opt(k):
        """Return the value that follows an option on the command line, or None."""
        return a[a.index(k) + 1] if k in a else None

    files = [f for f in a if re.search(MODEL_FILE, f)]
    art, none, outline, looked = opt('--side') or opt('--art'), opt('--none'), opt('--outline'), None
    want = len(json.load(open(outline))['eyes']) if outline else 0
    return read_looked(a, art, files, looked, none, opt, want)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
