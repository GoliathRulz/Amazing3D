"""tools/threefit.py - THE THREE-VIEW FIT (L1242): a whole shape bent smoothly until its outline is the art's from the
front, the side and the back at once.

tools/outlinefit.py brings a carve's rim the last few millimetres out to the art. This does the big moves before it: a
finished body or a generated shape whose arms, coat or muzzle sit in another place than the art's.

    python3 tools/threefit.py <shape.obj|glb> <out_dir> --art front=f.png side=s.png back=b.png [--height 1.75]
        [--cells 4,7,11,16] [--rounds 4] [--stiff 1.0] [--side-faces left|right] [--carve DIR]
  --cells       how fine the bending grid is, coarse to fine, in cells over the figure's height
  --rounds      fits on each grid
  --stiff       how strongly the grid resists bending: higher keeps the shape's own form, lower follows the art closer
  --side-faces  the way the side art's nose points
  --carve       a carve folder of the same views: the fit stands where that carve does and takes its cut pictures along,
                so tools/outlinefit.py and rig/paint.py go on from it

Flow: read the art's outlines at one height, stand the shape, then on each grid, coarse to fine: draw the shape's outline
in every view, pair each point of it with the art's outline there and back, and bend the grid so that all three views'
pairs close together. A view says nothing about depth, so each view moves points only within its own picture and the
others settle the rest. The fit with the best score of any round is kept, never a worse one than the start.
Works with: tools/shapematch.py (reads, stands and draws), tools/bodystart.py and tools/practice.py (run it).
Writes <out_dir>/carve.obj (the kit's frame) and threefit.json (every view's overlap before and after).
Exit 0, 2 on a view that is missing or empty.
"""

import argparse
import json
import os
import shutil
import sys

import numpy as np
import scipy.sparse as sp
from PIL import Image
from scipy import ndimage as nd
from scipy.sparse.linalg import spsolve
from scipy.spatial import cKDTree

import shapematch as sm

TALL = 360
FACING = 40.0
PULL = 0.12
HOLD = 0.002


def read_art(paths, side_faces='left'):
    """Reads the cut-out views as true-or-false pictures of one height, the side one facing left."""
    art = {}
    for name in sm.VIEWS:
        if name not in paths or not os.path.exists(paths[name]):
            print('threefit: the %s view is missing' % name, file=sys.stderr)
            sys.exit(2)
        im = Image.open(paths[name]).convert('RGBA').getchannel('A')
        box = im.point(lambda a: 255 if a > 128 else 0).getbbox()
        if not box:
            print('threefit: the %s view is empty' % name, file=sys.stderr)
            sys.exit(2)
        im = im.crop(box)
        im = im.resize((max(1, round(im.width * TALL / im.height)), TALL), Image.LANCZOS)
        a = np.asarray(im) > 128
        art[name] = a[:, ::-1] if name == 'side' and side_faces == 'right' else a
    return art


def shape_outline(v, f, name):
    """Draws the shape in one view at the art's scale: the picture, and where across, in metres, its left edge lies."""
    a = sm.outline(v, f, sm.VIEWS[name], TALL, margin=0.0)
    return a, (v @ sm.look(sm.VIEWS[name])[0]).min()


def overlap(drawn, art):
    """Returns each view's overlap: what both outlines share over what either covers, laid middle on middle."""
    out = {}
    for name, a in art.items():
        b, _ = drawn[name]
        wide, tall = max(a.shape[1], b.shape[1]) + 4, max(a.shape[0], b.shape[0])
        frames = []
        for m in (a, b):
            frame = np.zeros((tall, wide), bool)
            x = (wide - m.shape[1]) // 2
            frame[: m.shape[0], x : x + m.shape[1]] = m
            frames.append(frame)
        out[name] = float((frames[0] & frames[1]).sum() / max(1, (frames[0] | frames[1]).sum()))
    return out


def edge(mask):
    """Returns an outline's points (across, down) with the direction each faces, outwards."""
    m = np.pad(mask, 2)
    rim = m & ~nd.binary_erosion(m)
    gy, gx = np.gradient(nd.gaussian_filter(m.astype(float), 2.0))
    r, c = np.nonzero(rim)
    n = -np.stack([gx[r, c], gy[r, c]], 1)
    n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-9
    return np.stack([c - 2.0, r - 2.0], 1), n


def pulls(v, drawn, name, art, height):
    """Pairs the shape's outline with the art's in one view: which points to move, and how far across and up."""
    right, _ = sm.look(sm.VIEWS[name])
    mask, left = drawn
    metre = TALL / height
    across, up = v @ right, v[:, 2]
    pts = np.stack([(across - left) * metre, (height - up) * metre], 1)
    mine, mine_n = edge(mask)
    theirs, theirs_n = edge(art)
    theirs = theirs + [(mask.shape[1] - art.shape[1]) / 2, 0]
    far, near = cKDTree(mine).query(pts)
    rim = np.nonzero(far < 1.2)[0]
    p, n = pts[rim], mine_n[near[rim]]
    tree = cKDTree(np.c_[theirs, theirs_n * FACING / 2])
    _, hit = tree.query(np.c_[p, n * FACING / 2])
    ids, move = [rim], [theirs[hit] - p]
    _, back = cKDTree(np.c_[p, n * FACING / 2]).query(np.c_[theirs, theirs_n * FACING / 2])
    ids.append(rim[back])
    move.append(theirs - p[back])
    ids, move = np.concatenate(ids), np.concatenate(move) / metre
    size = np.linalg.norm(move, axis=1)
    move *= np.minimum(1, PULL * height / np.maximum(size, 1e-9))[:, None]
    trust = 1 / (1 + (size / (0.03 * height)) ** 2)
    return ids, np.c_[move[:, 0], -move[:, 1]], trust / len(ids), right


def grid(v, height, cells):
    """Returns how much each grid corner moves each point, and the matrix that measures how far the grid is bent."""
    step = height / cells
    low = v.min(0) - step * 0.51
    count = np.ceil((v.max(0) - low) / step).astype(int) + 2
    q = (v - low) / step
    base = np.floor(q).astype(int)
    frac = q - base
    rows, cols, vals = [], [], []
    for corner in np.ndindex(2, 2, 2):
        at = base + corner
        w = np.prod(np.where(corner, frac, 1 - frac), axis=1)
        rows.append(np.arange(len(v)))
        cols.append(at[:, 0] * count[1] * count[2] + at[:, 1] * count[2] + at[:, 2])
        vals.append(w)
    total = int(np.prod(count))
    weight = sp.csr_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))), (len(v), total))
    used = np.nonzero(np.asarray(weight.sum(0)).ravel() > 0)[0]
    index = np.full(total, -1)
    index[used] = np.arange(len(used))
    pairs = []
    at = np.stack(np.unravel_index(used, count), 1)
    for ax in range(3):
        nxt = at.copy()
        nxt[:, ax] += 1
        ok = nxt[:, ax] < count[ax]
        other = np.full(len(used), -1)
        other[ok] = index[np.ravel_multi_index(nxt[ok].T, count)]
        pairs.append(np.stack([np.nonzero(other >= 0)[0], other[other >= 0]], 1))
    pairs = np.concatenate(pairs)
    m = len(pairs)
    ends = (np.r_[np.arange(m), np.arange(m)], np.r_[pairs[:, 0], pairs[:, 1]])
    diff = sp.csr_matrix((np.r_[np.ones(m), -np.ones(m)], ends), (m, len(used)))
    return weight[:, used], diff.T @ diff / m


def bend(v, drawn, art, height, cells, stiff):
    """Moves the shape once on one grid toward all the views together."""
    weight, bent = grid(v, height, cells)
    m = weight.shape[1]
    left = sp.kron(sp.eye(3), stiff * bent + HOLD / m * sp.eye(m)).tolil().tocsr()
    want = np.zeros(3 * m)
    for name in art:
        ids, move, trust, right = pulls(v, drawn[name], name, art[name], height)
        w = weight[ids]
        for axis, way in ((right, 0), (np.array([0, 0, 1.0]), 1)):
            a = sp.hstack([w * axis[k] for k in range(3)]).tocsr()
            scaled = a.multiply(trust[:, None]).tocsr()
            left = left + a.T @ scaled
            want += scaled.T @ move[:, way]
    d = spsolve(left.tocsc(), want).reshape(3, m).T
    return sm.stand(v + weight @ d, height)


def fit(v, f, art, height, cells=(4, 7, 11, 16), rounds=4, stiff=1.0):
    """Fits a shape to the art's outlines, coarse grid to fine, and returns the best round and its overlaps."""
    best = now = sm.stand(v, height)
    drawn = {name: shape_outline(now, f, name) for name in art}
    start = score = overlap(drawn, art)
    for c in cells:
        for _ in range(rounds):
            now = bend(now, drawn, art, height, c, stiff)
            drawn = {name: shape_outline(now, f, name) for name in art}
            got = overlap(drawn, art)
            if sum(got.values()) > sum(score.values()):
                best, score = now, got
    return best, start, score


def in_carve(v, carve, out):
    """Moves a fitted shape to where a carve of the same views stands, and copies the carve's cut pictures beside it."""
    with open(os.path.join(carve, 'proj.json')) as p:
        proj = json.load(p)
    k, c, w = proj['front'][:3]
    ks, cs, ws, _, way = proj['side']
    middle = [(w / 2 - c) / k, (ws / 2 - cs) / ks * (1 if way >= 0 else -1), 0]
    os.makedirs(out, exist_ok=True)
    for name in os.listdir(carve):
        path = os.path.join(carve, name)
        if name != 'carve.obj' and os.path.isfile(path):
            shutil.copyfile(path, os.path.join(out, name))
    return sm.stand(v, proj['H']) + middle


def write(path, v, f):
    """Writes a carve.obj: y up, the figure facing +z."""
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    with open(path, 'w') as o:
        o.write(''.join('v %.6f %.6f %.6f\n' % (x, z, -y) for x, y, z in v))
        o.write(''.join('f %d %d %d\n' % (a + 1, b + 1, c + 1) for a, b, c in f))


def main():
    """Fits one shape to its art and writes it as a carve folder."""
    ap = argparse.ArgumentParser(description='Bend a shape until its outline is the art from three sides (L1242).')
    ap.add_argument('shape')
    ap.add_argument('out')
    ap.add_argument('--art', nargs='+', required=True)
    ap.add_argument('--height', type=float, default=1.75)
    ap.add_argument('--cells', default='4,7,11,16')
    ap.add_argument('--rounds', type=int, default=4)
    ap.add_argument('--stiff', type=float, default=1.0)
    ap.add_argument('--side-faces', choices=('left', 'right'), default='left')
    ap.add_argument('--carve')
    o = ap.parse_args()
    art = read_art(dict(a.split('=', 1) for a in o.art), o.side_faces)
    v, f = sm.read(o.shape)
    cells = [int(c) for c in o.cells.split(',')]
    v, before, after = fit(v, f, art, o.height, cells, o.rounds, o.stiff)
    if o.carve:
        v = in_carve(v, o.carve, o.out)
    write(os.path.join(o.out, 'carve.obj'), v, f)
    with open(os.path.join(o.out, 'threefit.json'), 'w') as out:
        json.dump({'before': before, 'after': after, 'settings': vars(o)}, out, indent=1)
    print('threefit: ' + ', '.join('%s %.3f -> %.3f' % (n, before[n], after[n]) for n in art))


if __name__ == '__main__':
    main()
