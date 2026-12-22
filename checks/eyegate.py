"""Eye gate: one command that decides whether a model's eyes are done, and writes the record delivery asks for (L1202).

It holds two faults. Leftover paint: the drawn eye still on the skin beside, under or round the built one. Shape: the
part of each built eye a player sees from the front is not the eye the art draws, or sits off it. What a check could not
judge (no part named for an eye, too little skin round one, an eye with no eye in the art) is a fail here, and the
number of eyes must be the art's. The record beside the model carries the file's own sha256, so one made for another
build counts for nothing.

Usage: python3 tools/eyegate.py model.glb [model.pc.glb model.phone.glb] --art front.png --outline eyes.json
           [--proj proj.json] [--py blender-python] [--looked picture.png "what the picture shows"]
       python3 tools/eyegate.py model.glb --none "why the art has no eyes"
       python3 tools/eyegate.py --self-test
  --art      the ORIGINAL straight front painting, eyes still drawn in (never the copy with its eyes painted out)
  --outline  {"eyes": [[[x, y], ...], ...]}: each eye traced whole on that painting, its white included, in its pixels
  --looked   a close-up and what it shows, for a glow or a glossy rim that is no eye: it answers one of the two paint
             signs (the skin round an eye, or the front view), never both at once and never a second eye further out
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
    judged = set(re.findall(r'([\w.]+): [\d.]+% of \d+ ring points', text))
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
    p = subprocess.run(cmd, capture_output=True, text=True)
    return p.returncode, p.stdout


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
        ('no eyes measured fails', read_shape(0, '{"eyes": 0, "fails": []}', 2)),
        ('a shape crash fails', read_shape(1, '', 2)),
    ]
    bad = [name for name, ok in tests if not ok]
    print('eyegate: self-test ' + ('passes' if not bad else 'FAILS: ' + '; '.join(bad)))
    return 1 if bad else 0


def main(a):
    """Check every file on the command line, write its record, and return the exit code."""
    if '--self-test' in a:
        return self_test()

    def opt(k):
        """Return the value that follows an option on the command line, or None."""
        return a[a.index(k) + 1] if k in a else None

    files = [f for f in a if re.search(r'\.(glb|gltf)$', f)]
    art, none, outline, looked = opt('--art'), opt('--none'), opt('--outline'), None
    want = len(json.load(open(outline))['eyes']) if outline else 0
    if '--looked' in a:
        i = a.index('--looked')
        looked = {'picture': a[i + 1], 'shows': a[i + 2] if len(a) > i + 2 else ''}
        if not os.path.exists(looked['picture']) or len(looked['shows']) < 20:
            print('eyegate: --looked needs a picture that exists and a sentence saying what it shows')
            return 2
    if not files or (none is None and (not art or want < 1)) or (none is not None and len(none) < 20):
        print(
            'usage: python3 tools/eyegate.py model.glb ... --art front.png --outline eyes.json | --none "why the art has no eyes"'
        )
        return 2
    worst = 0
    for f in files:
        rec = {'sha256': hashlib.sha256(open(f, 'rb').read()).hexdigest(), 'eyes': want, 'fails': []}
        if none is not None:
            rec['none'] = none
            if eye_parts(f):
                rec['fails'].append('--none was given, but the model has eyes: ' + ', '.join(eye_parts(f)[:4]))
        else:
            seen = os.path.join(tempfile.mkdtemp(), 'seen.npz')
            code, text = run(
                [opt('--py') or sys.executable, os.path.join(HERE, 'eyepaint.py'), '--', f, '--visible', seen]
            )
            rec['fails'] += read_paint(code, text, want, looked)
            proj = ['--proj', opt('--proj')] if opt('--proj') else []
            cmd = [
                sys.executable,
                os.path.join(HERE, 'eyeart.py'),
                '--visible',
                seen,
                '--art',
                art,
                '--outline',
                outline,
            ]
            code, text = run(cmd + proj + ['--png', re.sub(r'\.(glb|gltf)$', '.eyes.png', f)])
            rec['fails'] += read_shape(code, text, want)
            rec['art'] = {'file': os.path.basename(art), 'sha256': hashlib.sha256(open(art, 'rb').read()).hexdigest()}
            if looked:
                rec['looked'] = looked
        rec['result'] = 'fail' if rec['fails'] else 'pass'
        with open(re.sub(r'\.(glb|gltf)$', '.eyes.json', f), 'w', encoding='utf-8') as out:
            json.dump(rec, out, indent=1)
        print(
            'eyegate: %s: %s' % (os.path.basename(f), 'pass' if not rec['fails'] else 'FAIL ' + '; '.join(rec['fails']))
        )
        worst = max(worst, 1 if rec['fails'] else 0)
    return worst


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
