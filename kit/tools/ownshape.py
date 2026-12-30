"""tools/ownshape.py - A SHAPE FROM OUR OWN MODELS (L1249): front, side and back art becomes a 3D shape with no AI model
and no graphics card, from the art's outlines and the finished models already in the library.

    python3 tools/ownshape.py <out_dir> --art front=f.png side=s.png back=b.png [--from <folder|file> ...]
        [--lessons lessons.jsonl ...] [--height 1.75] [--side-faces left|right] [--top 3] [--cache DIR]
  --from      finished models to begin from (.glb); without any, only the outlines are used
  --lessons   what practice taught on this machine (tools/learn.py), read beside the lessons that come with the kit
  --top       how many of the closest finished models are bent to the art

Flow: tries() builds the shape several ways: cut out of the three outlines (tools/carve.py) and corrected with what
finished models taught about real bodies (tools/bodysense.py), and bent from each of the closest finished models
(tools/bodystart.py). It reads the signs of each: how much of the art it covers, how far it was bent, how much it agrees
with the cut. main() asks tools/experience.py which to keep and writes it. More finished models mean closer ones to
begin from, and more lessons mean better choices.
Works with: tools/carve.py, tools/bodysense.py, tools/bodystart.py, tools/threefit.py, tools/shapematch.py,
tools/experience.py, tools/learn.py (runs tries() on finished models).
Writes <out_dir>/carve.obj, shape.glb (in metres, feet on the floor, glTF's y up and facing +z), the same two for every
try in try-0, try-1 and so on, so that a person can keep another, and ownshape.json (each try with its signs, the one
kept, and the proof of the choice). What comes out is a first shape to work on: a cut has no face or fingers, and a bent
model keeps the clothes and face of the one it began from. Exit 0, 2 on bad input.
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile

import numpy as np
import trimesh

import bodysense as sense
import bodystart as bs
import experience as ex
import shapematch as sm
import threefit as tf

HERE = os.path.dirname(os.path.abspath(__file__))
CUT = ['--limb', '1.4', '--sigma', '1.4', '--loose', '1.5', '--limb-mid', '3', '--link']
CUT_SECONDS = 900


def cut(art, height, side_faces, folder):
    """Cuts a shape out of the three outlines with tools/carve.py; returns its points and faces, or None and why not."""
    args = [sys.executable, os.path.join(HERE, 'carve.py'), art['front'], art['side'], art['back'], folder]
    args += ['--height', str(height), '--side-faces', side_faces, *CUT]
    said = subprocess.run(args, capture_output=True, text=True, timeout=CUT_SECONDS, check=False)
    if said.returncode:
        return None, (said.stderr.strip().splitlines() or ['no reason given'])[-1][:200]
    v, f = sm.read(os.path.join(folder, 'carve.obj'))
    low, tall = max(0.0, float(v[:, 2].min())), min(height, np.ptp(v[:, 2]))
    return (sm.stand(v, tall) + [0, 0, min(low, height - tall)], f), ''


def bulk(v, f, height):
    """Returns a shape's surface and its volume, for a figure one unit tall."""
    t = v[f] / height
    normal = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    return {
        'area': round(float(np.linalg.norm(normal, axis=1).sum() / 2), 4),
        'vol': round(abs(float(np.einsum('ij,ij->i', t[:, 0], np.cross(t[:, 1], t[:, 2])).sum() / 6)), 6),
    }


def covers(v, f, views):
    """Returns how much of each view's outline a shape shares."""
    drawn = {n: tf.shape_outline(v, f, n) for n in views}
    return {k: round(s, 4) for k, s in tf.overlap(drawn, views).items()}


def score_agreement(first, height, rows):
    skin = first and sm.seen(*first['mesh'], height)
    for r in rows:
        r.update(bulk(*r['mesh'], height))
        r['cut'] = round(sum(first['over'].values()) / len(first['over']), 4) if first else 0.0
        same = r is first or not first
        r['agree'] = 0.0 if same else sm.match(sm.seen(*r['mesh'], height), skin, height)['near']
    if first and len(rows) > 1:
        first['agree'] = max(r['agree'] for r in rows if r is not first)


def plain_tries(art, models, height, side_faces='left', top=3, cache=None, twin=None):
    """
    Builds the shape every plain way and returns one row for each: its signs, and its points and faces under `mesh`.
    twin, given a model's path, points and faces, says whether it is the figure itself under another name: it is passed over.
    """
    views = tf.read_art(art, side_faces)
    rows, faults = [], []
    with tempfile.TemporaryDirectory(prefix='ownshape-') as work:
        made, why = cut(art, height, side_faces, os.path.join(work, 'cut'))
        if made:
            rows.append({'way': 'cut', 'with': 'outlines', 'over': covers(*made, views), 'mesh': made})
        else:
            faults.append(why)
        close = bs.rank(views, models, cache or os.path.join(work, 'outlines')) if models else []
    used = 0
    for near in close:
        if used == top:
            break
        v, f = sm.read(near['model'])
        v = sm.stand(v, height)
        if twin and twin(near['model'], v, f):
            continue
        used += 1
        now, _, after = tf.fit(v, f, views, height)
        row = {'way': 'body', 'with': near['model'], 'alike': near['alike'], 'mesh': (sm.stand(now, height), f)}
        row['over'] = {k: round(s, 4) for k, s in after.items()}
        row['moved'] = round(float(np.linalg.norm(now - v, axis=1).mean() / height), 4)
        rows.append(row)
    first = next((r for r in rows if r['way'] == 'cut'), None)
    score_agreement(first, height, rows)
    return rows, faults


def tries(art, models, height, side_faces='left', top=3, cache=None, twin=None):
    """
    Builds the shape every way there is: plain_tries(), and its cut corrected by what finished models taught. The signs
    stay the plain cut's: corrected, a cut is truer to the body and a little further from the outline, and would lose
    against a badly bent model that follows the outline better.
    """
    rows, faults = plain_tries(art, models, height, side_faces, top, cache, twin)
    first = next((r for r in rows if r['way'] == 'cut'), None)
    bent = [r for r in rows if r['way'] == 'body']
    near = len(bent) >= sense.FRIENDS and max(r['alike'] for r in bent) >= sense.ALIKE
    company = sense.load(sense.COMPANY) if near else None
    trees = company or sense.load()
    if first and trees:
        views = tf.read_art(art, side_faces)
        first['mesh'] = sense.join(*first['mesh'], views, height, trees, bent if company else ())
        first['shows'] = covers(*first['mesh'], views)
        first['company'] = bool(company)
    return rows, faults


def write(folder, mesh):
    """Writes the shape as carve.obj for the kit's tools and shape.glb for the app."""
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, 'carve.obj')
    tf.write(path, *mesh)
    made = trimesh.load(path, force='mesh', process=False)
    made.export(os.path.join(folder, 'shape.glb'))


def main():
    """Builds the shape every way, keeps the one the lessons or the art speak for, and says which and why."""
    ap = argparse.ArgumentParser(description='A shape from the art and our own finished models (L1249).')
    ap.add_argument('out')
    ap.add_argument('--art', nargs='+', required=True)
    ap.add_argument('--from', dest='places', nargs='*', default=[])
    ap.add_argument('--lessons', nargs='*', default=[])
    ap.add_argument('--height', type=float, default=1.75)
    ap.add_argument('--side-faces', choices=('left', 'right'), default='left')
    ap.add_argument('--top', type=int, default=3)
    ap.add_argument('--cache')
    o = ap.parse_args()
    art = dict(a.split('=', 1) for a in o.art if '=' in a)
    gone = [n for n in sm.VIEWS if not os.path.isfile(art.get(n, ''))]
    if gone:
        print('ownshape: no picture for: ' + ', '.join(gone), file=sys.stderr)
        sys.exit(2)
    rows, faults = tries(art, bs.models(o.places), o.height, o.side_faces, o.top, o.cache)
    if not rows:
        print('ownshape: no shape could be made: ' + '; '.join(faults), file=sys.stderr)
        sys.exit(2)
    place, proof = ex.choose(rows, ex.read([ex.SEED, *o.lessons]))
    kept = rows[place]
    write(o.out, kept['mesh'])
    for i, r in enumerate(rows):
        write(os.path.join(o.out, 'try-%d' % i), r['mesh'])
    said = [{k: v for k, v in r.items() if k not in ('mesh', 'shows')} for r in rows]
    for told, r in zip(said, rows, strict=True):
        told['over'] = r.get('shows', r['over'])
    with open(os.path.join(o.out, 'ownshape.json'), 'w', encoding='utf-8') as f:
        json.dump({'kept': place, 'tries': said, 'faults': faults, 'proof': proof}, f, indent=1)
    begun = 'the outlines' if kept['way'] == 'cut' else os.path.basename(kept['with'])
    print('ownshape: kept the one from %s, best of %d: %s' % (begun, len(rows), said[place]['over']))


if __name__ == '__main__':
    main()
