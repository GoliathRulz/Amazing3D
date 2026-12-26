"""tools/bodyteach.py - TEACHES tools/bodysense.py HOW DEEP BODIES ARE (L1274), from finished models alone.

    python3 tools/bodyteach.py <work_dir> --models <folder|file ...> [--write tools/learned-bodies.npz] [--prove 5]
        [--workers 4]
  <work_dir>  keeps what was read of each model, so a second run is quick
  --write     where the trees go; without it nothing is kept
  --prove     test first: the models are dealt into this many lots, and each lot is judged by trees that saw none of it

Flow: a finished model is its own right answer. read_one() draws its outlines, has the kit cut a shape from them
(tools/ownshape.py), and keeps signs and true depths for a few thousand points inside the outlines. grow() fits small
decision trees to them. prove() rebuilds every model with trees that never met it or its twins (another version of the
same character), scores the cut alone and the corrected cut against the real one in 3D, and prints both. pack() turns
the trees into plain numbers. Teach again whenever the cut's settings change.
Works with: tools/bodysense.py (signs, grid and use of the trees), tools/ownshape.py, tools/practice.py,
tools/bodystart.py (finds the models), tools/shapematch.py. Needs scikit-learn, which using the trees does not.
What is written holds numbers only: no name, no picture, no model. Exit 0, 2 on bad input.
"""

import argparse
import hashlib
import json
import multiprocessing
import os
import sys
import tempfile

import numpy as np
from scipy.spatial import cKDTree
from sklearn.ensemble import HistGradientBoostingRegressor

import bodysense as sense
import bodystart as bs
import ownshape as own
import practice as pr
import shapematch as sm
import threefit as tf

HEIGHT = 1.75
POINTS = 6000
TWIN_POINTS = 2500


def read_one(job):
    """Reads one model into <work>/<tag>.npz: signs and depths for learning, outlines, cut and surface for the test."""
    path, work = job
    with open(path, 'rb') as f:
        out = os.path.join(work, hashlib.file_digest(f, 'sha256').hexdigest()[:16] + '.npz')
    if os.path.isfile(out):
        return out, ''
    try:
        v, f = sm.read(path)
        v = sm.stand(v, HEIGHT)
        with tempfile.TemporaryDirectory(prefix='bodyteach-') as folder:
            art = pr.draw_art(v, f, folder)
            views = tf.read_art(art)
            made, why = own.cut(art, HEIGHT, 'left', os.path.join(folder, 'cut'))
        if not made:
            return None, why
        front, side = sense.outline(views['front']), sense.outline(views['side'])
        dim = (front.shape[0], side.shape[0], sense.LAYERS)
        truth = sense.field(v, f, HEIGHT, dim)
        cut = np.clip(sense.placed(sense.field(*made, HEIGHT, dim), front, side), -16, 16)
        at = np.argwhere(front[:, None, :] & side[None])
        rng = np.random.default_rng(0)
        near = np.nonzero(np.abs(truth[tuple(at.T)]) < 4)[0]
        at = at[np.r_[rng.choice(near, min(POINTS, len(near)), False), rng.choice(len(at), POINTS)]]
        depth = np.clip(truth[tuple(at.T)], -4, 4)
        kept = {'signs': sense.signs(front, side, cut, at), 'depth': depth, 'front': front, 'side': side}
        kept['cut'] = np.round(cut * 7).astype(np.int8)
        real = sm.seen(v, f, HEIGHT)
        plain = sm.match(sm.seen(*made, HEIGHT), real, HEIGHT)['near']
        np.savez_compressed(out, real=real.astype(np.float32), plain=plain, **kept)
        return out, ''
    except (ValueError, OSError, RuntimeError, IndexError) as fault:
        return None, repr(fault)[:200]


def lots(files, count):
    """Deals the models into lots, twins always into the same one; returns each model's lot."""
    real = [np.load(p)['real'] for p in files]
    trees = [cKDTree(q) for q in real]
    lead = list(range(len(files)))
    near = sm.NEAR * HEIGHT
    for i, q in enumerate(real):
        for j in range(i):
            there = (trees[j].query(q[:TWIN_POINTS], distance_upper_bound=near)[0] <= near).mean()
            if (there + 1) / 2 < pr.TWIN:
                continue
            back = (trees[i].query(real[j][:TWIN_POINTS], distance_upper_bound=near)[0] <= near).mean()
            if (there + back) / 2 >= pr.TWIN:
                old, new = lead[i], lead[j]
                lead = [new if k == old else k for k in lead]
    order = {k: n % count for n, k in enumerate(sorted(set(lead)))}
    return [order[k] for k in lead]


def grow(files):
    """Fits the trees to the points of these models."""
    rows, depth = [], []
    for p in files:
        with np.load(p) as d:
            rows.append(d['signs'])
            depth.append(d['depth'])
    grown = HistGradientBoostingRegressor(
        max_iter=300, max_leaf_nodes=63, learning_rate=0.1, l2_regularization=1, min_samples_leaf=200, random_state=0
    )
    return grown.fit(np.concatenate(rows), np.concatenate(depth))


def pack(grown):
    """Turns the fitted trees into plain arrays tools/bodysense.py can ask without the library that grew them."""
    trees = [p[0].nodes for p in grown._predictors]
    start = np.cumsum([0] + [len(t) for t in trees])
    node = np.concatenate(trees)
    base = np.repeat(start[:-1], [len(t) for t in trees])
    leaf, here = node['is_leaf'].astype(bool), np.arange(len(node))
    return {
        'root': start[:-1].astype(np.int32),
        'sign': np.where(leaf, 0, node['feature_idx']).astype(np.int16),
        'limit': np.where(leaf, 0, node['num_threshold']).astype(np.float32),
        'left': np.where(leaf, here, node['left'] + base).astype(np.int32),
        'right': np.where(leaf, here, node['right'] + base).astype(np.int32),
        'says': np.where(leaf, node['value'], 0).astype(np.float32),
        'base': np.float32(np.ravel(grown._baseline_prediction)[0]),
    }


def judge(job):
    """Rebuilds one model with trees that never met it; returns its tag, the cut's score and the corrected cut's."""
    path, trees = job
    with np.load(path) as d:
        front, side, cut = d['front'], d['side'], d['cut'].astype(np.float32) / 7
        real, plain = d['real'], float(d['plain'])
    said = sense.guess(lambda rows: sense.ask(trees, rows), front, side, cut)
    made = sense.surface(sense.middle(said, cut, front, side), HEIGHT)
    score = sm.match(sm.seen(*made, HEIGHT), real, HEIGHT)['near']
    return os.path.basename(path)[:-4], plain, score


def prove(files, count, workers):
    """Tests every model with trees grown without it and its twins, prints the scores and returns them."""
    lot = lots(files, count)
    rows = []
    for n in range(count):
        trees = pack(grow([p for p, k in zip(files, lot, strict=True) if k != n]))
        jobs = [(p, trees) for p, k in zip(files, lot, strict=True) if k == n]
        with multiprocessing.get_context('spawn').Pool(workers) as pool:
            rows += pool.map(judge, jobs, 1)
        plain, joined = (float(np.mean([r[k] for r in rows])) for k in (1, 2))
        print(
            'lot %d of %d: %d models, cut %.4f, corrected %.4f' % (n + 1, count, len(rows), plain, joined), flush=True
        )
    change = np.array([r[2] - r[1] for r in rows])
    print('better %d, worse %d, worst %.3f' % ((change > 0.002).sum(), (change < -0.002).sum(), change.min()))
    return rows


def main():
    """Reads the models, tests what they teach if asked to, and writes the trees."""
    ap = argparse.ArgumentParser(description='Teaches how deep bodies are, from finished models (L1274).')
    ap.add_argument('work')
    ap.add_argument('--models', nargs='+', required=True)
    ap.add_argument('--write')
    ap.add_argument('--prove', type=int, default=0)
    ap.add_argument('--workers', type=int, default=4)
    o = ap.parse_args()
    os.makedirs(o.work, exist_ok=True)
    with multiprocessing.get_context('spawn').Pool(o.workers, maxtasksperchild=8) as pool:
        read = pool.map(read_one, [(p, o.work) for p in bs.models(o.models)], 1)
    for _, why in read:
        if why:
            print('bodyteach: one model was passed over: ' + why, file=sys.stderr)
    files = sorted({p for p, _ in read if p})
    if len(files) < 12:
        print('bodyteach: %d models are too few to learn from' % len(files), file=sys.stderr)
        sys.exit(2)
    if o.prove:
        with open(os.path.join(o.work, 'proof.json'), 'w', encoding='utf-8') as f:
            json.dump(prove(files, o.prove, o.workers), f)
    if o.write:
        np.savez_compressed(o.write, **pack(grow(files)))
        print('bodyteach: %d models taught %s, %d KB' % (len(files), o.write, os.path.getsize(o.write) // 1024))


if __name__ == '__main__':
    main()
