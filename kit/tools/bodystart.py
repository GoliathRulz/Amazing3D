"""tools/bodystart.py - THE BODY START (L1243): a new character begun from the approved models closest to its art.

A shape cut from three outlines guesses everything the outlines do not show. An approved model already has it right: the
form of the back, the depth of the face, legs that stand apart. The closest ones are picked by outline, bent to the art
(tools/threefit.py), and the best is kept.

    python3 tools/bodystart.py <out_dir> --art front=f.png side=s.png back=b.png --from <folder|file> [...]
        [--height 1.75] [--top 3] [--except REGEX] [--cells 4,7,11,16] [--rounds 4] [--stiff 1.0]
        [--bent 0.05] [--side-faces left|right] [--carve DIR] [--cache DIR]
  --from    approved models to begin from: .glb files, or folders searched for them (PC and Phone versions left out)
  --top     how many of the closest are bent to the art before the best is kept
  --bent    what bending costs a model when the best is chosen (see BENT)
  --carve   a carve folder of the same views: the start stands where that carve does and takes its cut pictures along
  --except  leave out models whose path matches (the character itself, when a finished one is built again)

Flow: draw each approved model's outline from the front and the side once (kept in <out_dir>/../bodystart-outlines),
rank them by how much of the art's outline they share, bend the closest few to all three views, and keep the one that
fits best and had to be bent least.
Works with: tools/threefit.py (the fit), tools/shapematch.py (reads and draws), tools/practice.py (runs it).
Writes <out_dir>/carve.obj (the kit's frame, for tools/joints.py and the paint), and bodystart.json (the ranking, each
fit, which model was used, and where its bones ended up). Exit 0, 2 on bad input or when no model can be read.
"""

import argparse
import hashlib
import json
import os
import re
import sys

import numpy as np

import shapematch as sm
import threefit as tf

SMALL = 120
BENT = 0.05
LIGHTER = re.compile(r'[.-](pc|phone|lod\d?|light)\.glb$|(^|/)(pc|phone|lod|light)/[^/]+$', re.I)


def models(places, leave_out=None):
    """Lists the approved .glb files named, or found in the folders named, without lighter copies or those left out."""
    found = []
    for place in places:
        if os.path.isfile(place):
            found.append(place)
        for folder, _, names in os.walk(place):
            found += [os.path.join(folder, n) for n in names if n.endswith('.glb')]
    keep = [p for p in sorted(set(map(os.path.abspath, found))) if not LIGHTER.search(p.replace(os.sep, '/'))]
    return [p for p in keep if not (leave_out and re.search(leave_out, p))]


def small(mask):
    """Puts an outline on a small square ground: its height fills it, its middle on the middle."""
    rows = (np.arange(SMALL) + 0.5) * mask.shape[0] / SMALL
    wide = SMALL * 3
    cols = (np.arange(wide) + 0.5 - wide / 2) * mask.shape[0] / SMALL + mask.shape[1] / 2
    ok = (cols >= 0) & (cols < mask.shape[1])
    out = np.zeros((SMALL, wide), bool)
    out[:, ok] = mask[rows.astype(int)][:, cols[ok].astype(int)]
    return out


def outlines(path, cache):
    """Returns a model's small front and side outlines, drawn once and kept; None when it can't be read."""
    os.makedirs(cache, exist_ok=True)
    mark = '%s:%d:%d' % (path, os.path.getsize(path), int(os.path.getmtime(path)))
    kept = os.path.join(cache, hashlib.sha256(mark.encode()).hexdigest()[:20] + '.npy')
    if os.path.exists(kept):
        return np.load(kept)
    try:
        v, f = sm.read(path)
    except (ValueError, KeyError, IndexError, TypeError, OSError):
        return None
    v = sm.stand(v, 1.0)
    pair = np.stack([small(sm.outline(v, f, sm.VIEWS[n], SMALL * 2, margin=0.0)) for n in ('front', 'side')])
    half = '%s.%d.npy' % (kept[:-4], os.getpid())
    np.save(half, pair)
    os.replace(half, kept)
    return pair


def rank(art, paths, cache):
    """Orders the models by the share of the front and side outlines they have in common with the art."""
    want = [small(art[n]) for n in ('front', 'side')]
    rows = []
    for path in paths:
        have = outlines(path, cache)
        if have is None:
            continue
        shares = [float((a & b).sum() / (a | b).sum()) for a, b in zip(want, have)]
        rows.append({'model': path, 'alike': round(sum(shares) / 2, 4)})
    return sorted(rows, key=lambda r: -r['alike'])


def begin(art, rows, height, top=3, bent=BENT, **settings):
    """Bends the closest models to the art and returns the best: its points, faces, row and bones."""
    best = None
    for row in rows[:top]:
        v, f = sm.read(row['model'])
        names, places = zip(*sm.bones(row['model']).items() or [('', None)])
        count = len(v)
        if names != ('',):
            v = np.r_[v, np.clip(places, v.min(0), v.max(0))]
        v = sm.stand(v, height)
        now, _, after = tf.fit(v, f, art, height, **settings)
        row['fit'] = {k: round(s, 4) for k, s in after.items()}
        row['moved'] = round(float(np.linalg.norm(now - v, axis=1)[:count].mean() / height), 4)
        row['score'] = round(sum(after.values()) / len(after) - bent * row['moved'] / 0.1, 4)
        if best is None or row['score'] > best[2]['score']:
            best = now[:count], f, row, dict(zip(names, now[count:].tolist()))
    return best


def main():
    """Picks, bends and writes the start for one character."""
    ap = argparse.ArgumentParser(description='Begin a character from the closest approved model (L1243).')
    ap.add_argument('out')
    ap.add_argument('--art', nargs='+', required=True)
    ap.add_argument('--from', dest='places', nargs='+', required=True)
    ap.add_argument('--height', type=float, default=1.75)
    ap.add_argument('--top', type=int, default=3)
    ap.add_argument('--except', dest='leave_out')
    ap.add_argument('--cells', default='4,7,11,16')
    ap.add_argument('--rounds', type=int, default=4)
    ap.add_argument('--stiff', type=float, default=1.0)
    ap.add_argument('--bent', type=float, default=BENT)
    ap.add_argument('--side-faces', choices=('left', 'right'), default='left')
    ap.add_argument('--cache')
    ap.add_argument('--carve')
    o = ap.parse_args()
    art = tf.read_art(dict(a.split('=', 1) for a in o.art), o.side_faces)
    cache = o.cache or os.path.join(os.path.dirname(os.path.abspath(o.out)), 'bodystart-outlines')
    rows = rank(art, models(o.places, o.leave_out), cache)
    if not rows:
        print('bodystart: no approved model could be read', file=sys.stderr)
        sys.exit(2)
    cells = [int(c) for c in o.cells.split(',')]
    v, f, used, joints = begin(art, rows, o.height, o.top, o.bent, cells=cells, rounds=o.rounds, stiff=o.stiff)
    if o.carve:
        both = tf.in_carve(np.r_[v, np.reshape(list(joints.values()), (-1, 3))], o.carve, o.out)
        v, joints = both[: len(v)], dict(zip(joints, both[len(v) :].tolist()))
    tf.write(os.path.join(o.out, 'carve.obj'), v, f)
    with open(os.path.join(o.out, 'bodystart.json'), 'w') as out:
        json.dump({'used': used, 'bones': joints, 'ranked': rows[:20]}, out, indent=1)
    print('bodystart: from %s (alike %.3f): %s' % (os.path.basename(used['model']), used['alike'], used['fit']))


if __name__ == '__main__':
    main()
