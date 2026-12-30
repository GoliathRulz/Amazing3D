"""tools/shapefinish.py - finishes one stood shape against the art and keeps a finish only when it lies better (L1234).

Usage: python tools/shapefinish.py <stood folder> <out_dir> --art front=f.png side=s.png [back=b.png] --side-turn 90|270
           [--bpy EXE] [--raw raw.glb --head-from 0.68]
  <stood folder>  what tools/meshprep.py wrote: look.glb, in metres, feet on the floor, and meshprep.json
  --side-turn     the turn tools/layover.py shows the side art's side at (270 the figure's right, 90 its left)
  --bpy           a Python with bpy, for tools/layover.py and tools/headwrap.py; the one running this tool unless named
  --raw           the same run's shape before it was thinned: its top part, from --head-from of the height up, is put
                  back on the best finish by tools/headwrap.py

Flow: main() scores the shape as it stands, then each finish: `fit` (tools/outlinefit.py), `trim`
(tools/shapetrim.py), `bend` (tools/threefit.py) and one after another. A finish that tears the skin open, folds it over or scores no higher than the shape it came from
is dropped (faults()). The head's detail goes on last, and stays only when it brings the head nearer to the raw shape
and costs the score nothing. Writes <out>/<finish>/ (carve.obj, look.glb, layover/) and <out>/finish.json (every
finish, its score, its faults, and the one kept). Exit 0 done, also when nothing beat the shape as it stood; 1 a step
failed; 2 bad input.
Works with: tools/makeshape.py (calls it with --finish), outlinefit.py, shapetrim.py, threefit.py, headwrap.py,
layover.py.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys

import numpy as np
import trimesh
from PIL import Image, ImageDraw
from scipy import ndimage as nd
from scipy.spatial import cKDTree

CARVE_FILE = 'carve.obj'
LOOK_FILE = 'look.glb'


HERE = os.path.dirname(os.path.abspath(__file__))
FLIPPED = 0.002
BEND_CELLS = '7,11,16'
GAIN = 0.0005


def stop(message, code):
    """Print why the finish ends and leave with that exit code."""
    print('shapefinish: ' + message, flush=True)
    sys.exit(code)


def tool(o, name, args, log, good=(0,), python=None):
    """Run one of the kit's tools, keep what it said in <out>/<log>.log, and stop when it fails."""
    said = subprocess.run(
        [python or sys.executable, os.path.join(HERE, name)] + args, capture_output=True, text=True, check=False
    )
    with open(os.path.join(o.out, log + '.log'), 'w', encoding='utf-8') as f:
        f.write(said.stdout + said.stderr)
    if said.returncode not in good:
        stop('%s failed (exit %d): %s' % (name, said.returncode, (said.stdout + said.stderr)[-700:]), 1)


def load(path):
    """Read a model as one mesh with its close points joined, so an open edge is a real one."""
    m = trimesh.load(path, force='mesh', process=False)
    m = trimesh.Trimesh(np.asarray(m.vertices, float), np.asarray(m.faces), process=False)
    m.merge_vertices()
    return m


def save(mesh, folder):
    """Stand a mesh on the floor and write it as carve.obj and look.glb, which share one frame (y up, facing +z)."""
    os.makedirs(folder, exist_ok=True)
    mesh.apply_translation([0, -float(mesh.vertices[:, 1].min()), 0])
    mesh.export(os.path.join(folder, CARVE_FILE))
    mesh.export(os.path.join(folder, LOOK_FILE))


def open_edges(mesh):
    """Count the edges that only one face holds: the rims of holes."""
    return int((np.bincount(mesh.edges_unique_inverse) == 1).sum())


def score(o, folder):
    """Lay a shape over the art with tools/layover.py and return each view's score and their mean."""
    out = os.path.join(folder, 'layover')
    read = os.path.join(out, 'layover.json')
    if os.path.exists(read):
        os.remove(read)
    args = ['--', os.path.join(folder, LOOK_FILE), out, '--art'] + o.art + ['--turn', 'side=%d' % o.side_turn]
    tool(o, 'layover.py', args, 'layover-' + os.path.basename(folder), good=(0, 3), python=o.bpy)
    with open(read, encoding='utf-8') as f:
        read = json.load(f)['views']
    views = {k: v['layover'] for k, v in read.items()}
    close = round(sum(v['iou'] for v in read.values()) / len(read), 4)
    return {'mean': round(sum(views.values()) / len(views), 4), 'views': views, 'close': close}


def better(a, b):
    """Say whether one layover beats another: the higher mean, and between equal means the closer outlines."""
    return (a['mean'], a['close']) > (b['mean'], b['close'])


def art_crop(path):
    """Cut the figure out of an art view by the rule tools/outlinefit.py reads it with, and return its outline mask."""
    a = np.asarray(Image.open(path).convert('RGBA'))[..., 3] > 128
    lab, n = nd.label(a)
    if n > 1:
        big = 1 + int(np.argmax(nd.sum(a, lab, range(1, n + 1))))
        cols = np.nonzero((lab == big).any(0))[0]
        spans = [s[1] for s in nd.find_objects(lab)]
        inside = [
            s.start > 0 and s.stop < a.shape[1] and s.start >= cols.min() and s.stop - 1 <= cols.max() for s in spans
        ]
        a = np.isin(lab, [i for i, ok in enumerate(inside, 1) if ok or i == big])
    ys, xs = np.nonzero(a)
    return a[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]


def projection(mesh, art, side_turn):
    """Return proj.json for a shape that was not carved: each view's scale, and the column where it covers the art best."""
    V, F = np.asarray(mesh.vertices), np.asarray(mesh.faces)
    H = float(np.ptp(V[:, 1]))
    proj = {'H': H}
    across = {'front': V[:, 0], 'back': -V[:, 0], 'side': -V[:, 2] if side_turn == 90 else V[:, 2]}
    for name, path in art.items():
        crop = art_crop(path)
        h, w = crop.shape
        k = h / H
        pad = w
        fx = across[name] * k + w / 2 + pad
        fy = h * (1 - V[:, 1] / H)
        im = Image.new('L', (w + 2 * pad, h))
        d = ImageDraw.Draw(im)
        for t in F:
            d.polygon([(fx[i], fy[i]) for i in t], fill=255)
        got = np.asarray(im) > 0
        best = (-1, 0)
        for x in range(-int(0.12 * w) - 1, int(0.12 * w) + 2):
            best = max(best, (int((got[:, pad - x : pad - x + w] & crop).sum()), x))
        proj[name] = [k, w / 2 + best[1], w, h]
    proj['side'].append(-1 if side_turn == 270 else 1)
    return proj


def turned_over(before, after):
    """Return the share of faces that look the other way after a move that kept every face."""
    a, b = (np.cross(*edges_of(trimesh.load(p, force='mesh', process=False))) for p in (before, after))
    if len(a) != len(b):
        stop('a finish changed the faces it was to move: %d before, %d after' % (len(a), len(b)), 1)
    return float((np.einsum('ij,ij->i', a, b) < 0).mean())


def fit(o, src, folder):
    """Bring the shape's rim to the art's outline with tools/outlinefit.py, and return the share of faces it turned over."""
    base = load(os.path.join(src, LOOK_FILE))
    ready = folder + '-in'
    save(base, ready)
    with open(os.path.join(ready, 'proj.json'), 'w', encoding='utf-8') as f:
        json.dump(projection(base, o.views, o.side_turn), f)
    args = [ready, folder, '--views', ','.join(o.views), '--art'] + o.art
    tool(o, 'outlinefit.py', args, os.path.basename(folder))
    turned = turned_over(os.path.join(ready, CARVE_FILE), os.path.join(folder, CARVE_FILE))
    save(load(os.path.join(folder, CARVE_FILE)), folder)
    shutil.rmtree(ready)
    return turned


def bend(o, src, folder):
    """Bend the whole shape to all three outlines at once with tools/threefit.py (L1242), and return the faces turned."""
    came = os.path.join(src, CARVE_FILE)
    tall = float(np.ptp(load(came).vertices[:, 1]))
    args = [came, folder, '--height', '%.6f' % tall, '--cells', BEND_CELLS, '--art'] + o.art
    args += ['--side-faces', 'left' if o.side_turn == 90 else 'right']
    tool(o, 'threefit.py', args, os.path.basename(folder))
    turned = turned_over(came, os.path.join(folder, CARVE_FILE))
    save(load(os.path.join(folder, CARVE_FILE)), folder)
    return turned


def edges_of(mesh):
    """Return two edges of every face, whose cross product is the way the face looks."""
    P = np.asarray(mesh.vertices)[np.asarray(mesh.faces)]
    return P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]


def trim(o, src, folder):
    """Cut off what stands outside the art's outline with tools/shapetrim.py."""
    os.makedirs(folder, exist_ok=True)
    look, cut = os.path.join(src, LOOK_FILE), os.path.join(folder, 'cut.obj')
    tool(o, 'shapetrim.py', [look, cut, '--ref', look, '--art'] + o.art, os.path.basename(folder))
    save(load(cut), folder)
    return 0.0


def faults(row, base):
    """Say why a finish cannot be kept, or return an empty list."""
    out = []
    if row['open_edges'] > base['open_edges']:
        out.append('holes: %d open edges, %d before' % (row['open_edges'], base['open_edges']))
    if row['turned'] > FLIPPED:
        out.append('folds: %.2f%% of the faces turned over' % (100 * row['turned']))
    if row['layover']['mean'] < base['layover']['mean'] + GAIN:
        out.append('no better: %.4f against %.4f' % (row['layover']['mean'], base['layover']['mean']))
    return out


def raw_head(o, stood):
    """Return the raw shape's top part, stood by the turn, scale and move meshprep.json holds, and the height it starts."""
    with open(os.path.join(o.src, 'meshprep.json'), encoding='utf-8') as f:
        how = json.load(f)
    m = load(o.raw)
    K = m.vertices @ np.array(how['turn']).T * how['scale'] + how['move']
    V = np.c_[K[:, 0], K[:, 2], -K[:, 1]]
    lo, hi = stood.bounds[:, 1]
    start = lo + o.head_from * (hi - lo)
    keep = (V[:, 1] > start)[m.faces].all(1)
    top = trimesh.Trimesh(V, m.faces[keep], process=False)
    top.remove_unreferenced_vertices()
    return top, start


def gap(top, mesh, start):
    """Return how far the raw head lies from a shape's skin on average, in metres, read at the shape's own points."""
    points, _ = trimesh.sample.sample_surface(mesh, 200000, seed=1)
    points = points[points[:, 1] > start - 0.02]
    some = top.vertices[:: max(1, len(top.vertices) // 20000)]
    some = some[some[:, 1] > start + 0.06]
    return float(cKDTree(points).query(some)[0].mean())


def head(o, base, folder):
    """Put the raw shape's head detail on the best finish, and return its row with the gap before and after."""
    stood = load(os.path.join(base['folder'], LOOK_FILE))
    thin = load(os.path.join(o.src, LOOK_FILE))
    top, start = raw_head(o, thin)
    os.makedirs(folder, exist_ok=True)
    piece = os.path.join(folder, 'raw-head.glb')
    top.export(piece)
    out = os.path.join(folder, 'joined.obj')
    args = ['--', os.path.join(base['folder'], CARVE_FILE), piece, out, '%.4f' % (start + 0.035)]
    tool(o, 'headwrap.py', args, 'head', python=o.bpy)
    save(load(out), folder)
    done = load(os.path.join(folder, LOOK_FILE))
    return {'gap_before': round(gap(top, stood, start), 6), 'gap': round(gap(top, done, start), 6)}


def row(o, name, folder, turned):
    """Read one finish: its score, its open edges, its size."""
    m = load(os.path.join(folder, LOOK_FILE))
    return {
        'finish': name,
        'folder': folder,
        'layover': score(o, folder),
        'open_edges': open_edges(m),
        'turned': round(turned, 5),
        'faces': len(m.faces),
        'volume': round(float(m.volume), 6),
    }


def options():
    """Read the command line and check the inputs are there."""
    ap = argparse.ArgumentParser(description='Finish a stood shape against the art (L1234).')
    ap.add_argument('src')
    ap.add_argument('out')
    ap.add_argument('--art', nargs='+', required=True)
    ap.add_argument('--side-turn', type=int, choices=(90, 270), required=True)
    ap.add_argument('--bpy', default=sys.executable)
    ap.add_argument('--raw')
    ap.add_argument('--head-from', type=float, default=0.68)
    o = ap.parse_args()
    if any('=' not in a for a in o.art):
        stop('--art takes name=file pairs', 2)
    o.views = dict(a.split('=', 1) for a in o.art)
    if not {'front', 'side'} <= set(o.views) <= {'front', 'side', 'back'}:
        stop('--art needs front= and side= (and back=)', 2)
    need = [os.path.join(o.src, LOOK_FILE)] + list(o.views.values()) + ([o.raw] if o.raw else [])
    gone = [p for p in need if not os.path.isfile(p)]
    if gone:
        stop('no such file: ' + ', '.join(gone), 2)
    return o


def main():
    """Score the shape as it stands, try each finish on it, and keep the best that beats it."""
    o = options()
    os.makedirs(o.out, exist_ok=True)
    plain = os.path.join(o.out, 'none')
    save(load(os.path.join(o.src, LOOK_FILE)), plain)
    base = row(o, 'none', plain, 0.0)
    rows, best = [base], base
    plans = [('fit', fit, 'none'), ('trim', trim, 'none'), ('trim-fit', fit, 'trim')]
    if 'back' in o.views:
        plans += [('bend', bend, 'none'), ('bend-fit', fit, 'bend')]
    for name, make, came in plans:
        folder = os.path.join(o.out, name)
        r = row(o, name, folder, make(o, os.path.join(o.out, came), folder))
        r['faults'] = faults(r, base)
        rows.append(r)
        if not r['faults'] and better(r['layover'], best['layover']):
            best = r
    if o.raw:
        folder = os.path.join(o.out, 'head')
        read = head(o, best, folder)
        r = {**row(o, best['finish'] + '+head', folder, 0.0), **read}
        r['faults'] = [x for x in faults(r, {**best, 'layover': {'mean': best['layover']['mean'] - GAIN}})]
        if read['gap'] >= read['gap_before']:
            r['faults'].append('the head is no nearer to the raw shape')
        if r['layover']['close'] < best['layover']['close'] - GAIN:
            r['faults'].append('outline lost: %.4f against %.4f' % (r['layover']['close'], best['layover']['close']))
        rows.append(r)
        if not r['faults']:
            best = r
    report = {'kept': best['finish'], 'folder': best['folder'], 'layover': best['layover'], 'finishes': rows}
    with open(os.path.join(o.out, 'finish.json'), 'w', encoding='utf-8') as f:
        json.dump(report, f, indent=1)
    for r in rows:
        why = '; '.join(r.get('faults', []))
        read = (r['finish'], r['layover']['mean'], r['layover']['close'], '  dropped: ' + why if why else '')
        print('%-14s layover %.4f outlines %.4f%s' % read)
    print(
        'shapefinish: kept %s, %.4f (as it stood %.4f)'
        % (best['finish'], best['layover']['mean'], base['layover']['mean'])
    )


if __name__ == '__main__':
    main()
