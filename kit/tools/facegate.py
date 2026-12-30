"""Face gate: one command that decides whether a model's face is the art's face, and writes the record delivery asks
for (L1204).

The outline of a whole figure can pass while the face inside it is wrong: a veil, a hat brim or a mane fills the
art's outline where the model's snout is short, and a jaw sunk into the chin hides under a collar line (two
characters, 12-21: both passed the side layover at .94 to .99 with the snout a third short and the chin sunk). Here the
model is rendered from the side (and the front when given) with its hair, hats and props left out, laid on the art at
the art's own scale by tools/layover.py, and the face's edge is read row by row, brow to chin, by tools/faceshape.py.
The record beside the model carries the file's own sha256, so one made for another build counts for nothing.

Usage: $BPY tools/facegate.py model.glb [model.pc.glb model.phone.glb] --side side.png --band x0,y0,x1,y1
           --facing left|right [--turn 90] [--front front.png --fband x0,y0,x1,y1] [--hide REGEX] [--size 900]
           [--marks marks.json [--mhide REGEX]] [--looked picture.png "what the picture shows"]
       $BPY tools/facegate.py --self-test
  --side     the art's side figure, cut from its sheet (RGBA, the background clear)
  --band     the face on that picture as fractions: brow line to chin, back of the jaw to the nose tip
  --facing   which way the face points in that picture; --turn the side render's angle (90 or 270) to match it
  --front    the art's front figure and --fband its face (brow to chin, ear to ear): also checked when given
  --hide     meshes left out of the render: by default hair, manes, hats, veils, glasses and props
  --marks    the front art's eyes, brows, nose and mouth as boxes (tools/facemarks.py --propose writes a first set): each
             is looked for on the model, with nothing hidden but what --mhide names (a prop shown only in its acts)
  --looked   a person's answer to a fail the outline cannot read (hair or a veil across the art's profile): the picture
             and the words go in the record and the result is "looked", never "pass". Never for a short snout or a
             sunk chin: those are rebuilt.
  Runs in Blender's python (bpy), as tools/layover.py does; tools/faceshape.py needs only numpy and Pillow.

Flow: layover renders each view and lays it on the art, faceshape reads the face rows (--align on the side), facemarks
finds each marked feature on the front when marks are given, the
answers are read strictly, <model>.face.json is written for each file, exit 1 when any file fails.
Works with: tools/layover.py (L1047), tools/faceshape.py (L1130, L1140, L1141), tools/snoutcheck.py (L913),
tools/facemarks.py (L1240),
tools/glbcheck.mjs --deliver (S154, refuses a character without a passed record).
"""

import hashlib
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
HIDE = '(?i)hair|mane|fringe|bang|hat|cap|veil|bonnet|crown|glasses|goggle|monocle|prop_'


def opt(a, key, default=None):
    """Return the value given after an option, or the default."""
    return a[a.index(key) + 1] if key in a and a.index(key) + 1 < len(a) else default


def lay(model, view, art, turn, hide, size, out):
    """Draw one view with tools/layover.py and return the render laid on the art's canvas, saved as a picture."""
    from PIL import Image

    cmd = [
        sys.executable,
        os.path.join(HERE, 'layover.py'),
        '--',
        model,
        out,
        '--art',
        '%s=%s' % (view, art),
        '--turn',
        '%s=%s' % (view, turn),
        '--size',
        str(size),
        '--hide',
        hide,
    ]
    p = subprocess.run(cmd, capture_output=True, text=True, check=False)
    ren = os.path.join(out, 'render-%s.png' % view)
    if not os.path.exists(ren):
        raise SystemExit('facegate: layover made no render of %s (exit %d): %s' % (view, p.returncode, p.stdout[-400:]))
    sys.path.insert(0, HERE)
    import layover

    _, B, _ = layover.laid(art, ren)
    path = os.path.join(out, 'laid-%s.png' % view)
    Image.fromarray(B.clip(0, 255).astype('uint8'), 'RGBA').save(path)
    return path


def flat(path, out):
    """Write the picture's figure as one flat colour on black and return its path: the side profile is the outline's
    front edge, so a spotted or striped coat cannot break the edge the way it breaks a skin colour."""
    import numpy as np
    from PIL import Image

    im = np.asarray(Image.open(path).convert('RGBA'))
    flat_ = np.zeros(im.shape[:2] + (3,), np.uint8)
    flat_[im[..., 3] > 128] = (200, 160, 130)
    Image.fromarray(flat_).save(out)
    return out


def face(art, laid, view, band, facing, out):
    """Run tools/faceshape.py on the art and the laid render and return its result."""
    if view == 'side':
        art, laid = (
            flat(art, os.path.join(out, 'flat-art-side.png')),
            flat(laid, os.path.join(out, 'flat-model-side.png')),
        )
    cmd = [sys.executable, os.path.join(HERE, 'faceshape.py'), art, laid, out, '--view', view, '--band', band, '--json']
    cmd += ['--facing', facing, '--align', '--tol', '0.05'] if view == 'side' else []
    p = subprocess.run(cmd, capture_output=True, text=True, check=False)
    for line in p.stdout.splitlines():
        if line.startswith('{'):
            return json.loads(line)
    return {'pass': False, 'why': 'faceshape gave no answer (exit %d)' % p.returncode}


def marks(model, a, size, out):
    """Look for the front art's marked features on the model with tools/facemarks.py and return its answer."""
    art = opt(a, '--front')
    if not art:
        return {'pass': False, 'fails': ['--marks needs --front, the art they are drawn on']}
    laid = lay(model, 'front', art, '0', opt(a, '--mhide', '(?!)'), size, out)
    cmd = [sys.executable, os.path.join(HERE, 'facemarks.py'), art, laid, out, '--marks', opt(a, '--marks'), '--json']
    p = subprocess.run(cmd, capture_output=True, text=True, check=False)
    for line in p.stdout.splitlines():
        if line.startswith('{'):
            return json.loads(line)
    return {'pass': False, 'fails': ['facemarks gave no answer (exit %d): %s' % (p.returncode, p.stdout[-200:])]}


def gate(model, a):
    """Check one file and write its record; return the record."""
    out = tempfile.mkdtemp(prefix='facegate-')
    hide, size = opt(a, '--hide', HIDE), int(opt(a, '--size', 900))
    views = {'side': (opt(a, '--side'), opt(a, '--band'), opt(a, '--turn', '90'))}
    if opt(a, '--front'):
        views['front'] = (opt(a, '--front'), opt(a, '--fband'), '0')
    rec = {'sha256': hashlib.sha256(open(model, 'rb').read()).hexdigest(), 'views': {}, 'fails': []}
    for v, (art, band, turn) in views.items():
        if not band:
            rec['fails'].append('%s: no face band given' % v)
            continue
        r = face(art, lay(model, v, art, turn, hide, size, out), v, band, opt(a, '--facing', 'right'), out)
        rec['views'][v] = {k: r.get(k) for k in ('rows', 'bad_rows', 'bad_share', 'by_third', 'pass', 'why')}
        rec['views'][v]['band'] = band
        if not r.get('pass'):
            rec['fails'].append(
                '%s: %s'
                % (
                    v,
                    r.get('why')
                    or '%s of %s face rows off the art (%s)'
                    % (
                        r.get('bad_rows'),
                        r.get('rows'),
                        ', '.join('%s %d' % kv for kv in (r.get('by_third') or {}).items() if kv[1]),
                    ),
                )
            )
    if '--marks' in a:
        r = marks(model, a, size, out)
        rec['marks'] = {'pass': r['pass'], 'whole': r.get('whole'), 'marks': r.get('marks')}
        rec['fails'] += ['front mark, ' + f for f in r['fails']]
    looked = a[a.index('--looked') + 1 : a.index('--looked') + 3] if '--looked' in a else None
    rec['result'] = (
        'pass'
        if not rec['fails']
        else 'looked'
        if looked and len(looked) == 2 and os.path.exists(looked[0])
        else 'fail'
    )
    if looked:
        rec['looked'] = {'picture': os.path.basename(looked[0]), 'shows': looked[-1]}
    rec['pictures'] = out
    with open(model[: model.rindex('.')] + '.face.json', 'w', encoding='utf-8') as f:
        json.dump(rec, f, indent=1)
    return rec


def self_test():
    """Check the option reader and the record's refusal of a missing band without rendering anything."""
    if opt(['--side', 's.png', '--band'], '--band') is not None:
        raise AssertionError("opt(['--side', 's.png', '--band'], '--band') is None does not hold")
    if not (opt(['--turn', '270'], '--turn', '90') == '270'):
        raise AssertionError("opt(['--turn', '270'], '--turn', '90') == '270' does not hold")
    if not (HIDE.startswith('(?i)') and 'veil' in HIDE):
        raise AssertionError("HIDE.startswith('(?i)') and 'veil' in HIDE does not hold")
    print('facegate: self-test passes')


def main(a):
    """Run the gate on every file named and return the exit code."""
    if '--self-test' in a:
        self_test()
        return 0
    files = [x for i, x in enumerate(a) if x.endswith('.glb') and (i == 0 or not a[i - 1].startswith('--'))]
    if not files or not opt(a, '--side'):
        print(__doc__.split('\n\n')[2])
        return 2
    bad = 0
    for f in files:
        r = gate(f, a)
        print('facegate: %s: %s %s' % (os.path.basename(f), r['result'].upper(), '; '.join(r['fails'])))
        bad += r['result'] == 'fail'
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[sys.argv.index('--') + 1 :] if '--' in sys.argv else sys.argv[1:]))
