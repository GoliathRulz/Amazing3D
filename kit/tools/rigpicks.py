import sys
import os
import json
import re
import numpy as np

if len(sys.argv) != 4:
    print(__doc__ or 'usage: rigpicks.py <carve_dir> <picks.json> <out_dir>', file=sys.stderr)
    sys.exit(2)
carve, picks_f, out = sys.argv[1:4]
try:
    MP = json.load(open(os.path.join(carve, 'meshprep.json')))
    PK = json.load(open(picks_f))
except Exception as e:
    print('rigpicks: %s' % e, file=sys.stderr)
    sys.exit(2)
if PK.get('space', 'model') != 'model':
    print('rigpicks: picks must be in the model frame ("space": "model")', file=sys.stderr)
    sys.exit(2)
R = np.array(MP['turn'], float)
s = float(MP['scale'])
mv = np.array(MP['move'], float)


def to_kit(p):
    v = np.array(p, float)
    if v.shape != (3,) or not np.all(np.isfinite(v)):
        raise ValueError('a point is not three numbers: %r' % (p,))
    return (v @ R.T) * s + mv


NAME = re.compile(r'^[A-Za-z][A-Za-z0-9_.]{0,40}$')
V = []
for ln in open(os.path.join(carve, 'carve.obj')):
    if ln.startswith('v '):
        x, y, z = map(float, ln.split()[1:4])
        V.append((x, -z, y))
V = np.array(V)
H = float(np.ptp(V[:, 2]))
TOL = 0.02 * H
try:
    from scipy.spatial import cKDTree

    KD = cKDTree(V)
    gap = lambda p: float(KD.query(p)[0])
except Exception:
    gap = lambda p: float(np.linalg.norm(V - p, axis=1).min())
bad, face, strokes = [], {}, []
try:
    for nm, o in (PK.get('face') or {}).items():
        if not NAME.match(nm) or not isinstance(o, dict) or 'at' not in o:
            raise ValueError('face pick %r' % nm)
        at = to_kit(o['at'])
        e = {'at': [round(float(c), 5) for c in at]}
        if float(o.get('r', 0)) > 0:
            e['r'] = round(float(o['r']) * s, 5)
        if 'tip' in o:
            tp = to_kit(o['tip'])
            e['tip'] = [round(float(c), 5) for c in tp]
            if gap(tp) > TOL:
                bad.append('%s tip %.1f mm off the skin' % (nm, 1000 * gap(tp)))
        d = gap(at) - (e.get('r', 0) if nm.startswith('eye.') else 0)
        if d > TOL:
            bad.append('%s %.1f mm off the skin' % (nm, 1000 * d))
        face[nm] = e
    skip = [k for k in (PK.get('skip') or []) if NAME.match(str(k))]
    if skip:
        face['skip'] = skip
    for i, o in enumerate(PK.get('strokes') or []):
        if not isinstance(o, dict) or not NAME.match(str(o.get('bone', ''))):
            raise ValueError('stroke %d has no bone' % i)
        at = to_kit(o['at'])
        r = float(o.get('r', 0)) * s
        a = float(o.get('amount', 0.5))
        md = o.get('mode', 'add')
        if not (r > 0 and 0 < a <= 1 and md in ('add', 'remove')):
            raise ValueError('stroke %d: r > 0, 0 < amount <= 1, mode add|remove' % i)
        if gap(at) > TOL:
            bad.append('stroke %d %.1f mm off the skin' % (i, 1000 * gap(at)))
        strokes.append(
            {
                'at': [round(float(c), 5) for c in at],
                'r': round(r, 5),
                'bone': o['bone'],
                'amount': round(a, 3),
                'mode': md,
            }
        )
except (ValueError, TypeError, KeyError) as e:
    print('rigpicks: %s' % e, file=sys.stderr)
    sys.exit(2)
if bad:
    print('rigpicks: off the skin (most %.1f mm): %s' % (1000 * TOL, '; '.join(bad)), file=sys.stderr)
    sys.exit(3)
os.makedirs(out, exist_ok=True)
if face:
    json.dump({'face': face}, open(os.path.join(out, 'face.json'), 'w'), indent=1)
if strokes:
    json.dump({'strokes': strokes}, open(os.path.join(out, 'strokes.json'), 'w'), indent=1)
print(
    'rigpicks: %d face points%s, %d strokes, into the carve frame (scale %.4f)'
    % (
        len([k for k in face if k != 'skip']),
        (', %d skipped' % len(face.get('skip', []))) if face.get('skip') else '',
        len(strokes),
        s,
    )
)
