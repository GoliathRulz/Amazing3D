"""tools/learn.py - LEARNING WHILE NOTHING ELSE RUNS (L1249): every finished model teaches the maker one lesson.

    python3 tools/learn.py <store_dir> --models <folder|file ...> [--minutes 30] [--status]
  <store_dir>  where the lessons are kept: lessons.jsonl, learned.json, and the outlines already drawn
  --models     the finished models (.glb); lighter copies are left out, and each is learned from once
  --minutes    no new lesson is begun after this long
  --status     teach nothing, only say what has been learned

Flow: a finished model is its own right answer. main() takes the next model with no lesson yet, draws its three outlines,
has tools/ownshape.py rebuild it every way from those and the other finished models, measures every rebuild against the
real one in 3D, and adds the signs and scores to lessons.jsonl. Then tools/experience.py proves what all lessons, the
kit's own included, are worth on models they did not come from, and learned.json says it: what the maker picks now,
against the plain rule.
A model's twin (another version of the same character) is never used to rebuild it: that would be copying the answer.
Works with: tools/ownshape.py, tools/experience.py, tools/shapematch.py, tools/practice.py (draws the outlines).
Lessons hold numbers and a tag made from the file's fingerprint: no name, no picture, no model. Nothing leaves this
machine, and deleting lessons.jsonl forgets everything. Exit 0, 2 on bad input.
"""

import argparse
import hashlib
import json
import os
import sys
import tempfile
import time

import bodystart as bs
import experience as ex
import ownshape as own
import practice as pr
import shapematch as sm

HEIGHT = 1.75


def tag(path):
    """Names a model by its content, so a changed model is a new lesson and no name is kept."""
    with open(path, 'rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()[:16]


def lesson(path, others, cache):
    """Rebuilds one finished model every way and returns the lesson: each try's signs with its true 3D score."""
    begun = time.time()
    v, f = sm.read(path)
    v = sm.stand(v, HEIGHT)
    truth = sm.seen(v, f, HEIGHT)
    twins = []

    def twin(other, points, faces):
        """Says whether another model is this one under another name, and remembers it."""
        same = sm.match(sm.seen(points, faces, HEIGHT), truth, HEIGHT)['near'] >= pr.TWIN
        if same:
            twins.append(tag(other))
        return same

    with tempfile.TemporaryDirectory(prefix='learn-') as work:
        art = pr.draw_art(v, f, work)
        rows, _ = own.tries(art, others, HEIGHT, cache=cache, twin=twin)
    shapes = []
    for r in rows:
        score = sm.match(sm.seen(*r['mesh'], HEIGHT), truth, HEIGHT)['near']
        shapes.append({**{k: r[k] for k in r if k not in ('mesh', 'with', 'shows')}, 'near': score})
    return {'tag': tag(path), 'shapes': shapes, 'twins': twins, 'seconds': round(time.time() - begun, 1)}


def book_of(store):
    """Returns the path of the lessons kept in a store."""
    return os.path.join(store, 'lessons.jsonl')


def report(store):
    """Proves what all lessons are worth, writes learned.json and returns it."""
    mine = ex.read([book_of(store)])
    said = {'own': len(mine), **ex.prove(ex.read([ex.SEED, book_of(store)]))}
    path = os.path.join(store, 'learned.json')
    with open(path + '.new', 'w', encoding='utf-8') as f:
        json.dump(said, f, indent=1)
    os.replace(path + '.new', path)
    return said


def main():
    """Learns from the finished models not learned from yet, until the time is up."""
    ap = argparse.ArgumentParser(description='Learn from every finished model (L1249).')
    ap.add_argument('store')
    ap.add_argument('--models', nargs='*', default=[])
    ap.add_argument('--minutes', type=float, default=30)
    ap.add_argument('--status', action='store_true')
    o = ap.parse_args()
    os.makedirs(o.store, exist_ok=True)
    book = book_of(o.store)
    done = {r['tag'] for r in ex.read([ex.SEED, book])}
    end = time.time() + 60 * o.minutes
    paths, new, left = bs.models(o.models), 0, 0
    for path in [] if o.status else paths:
        try:
            if tag(path) in done:
                continue
            if time.time() >= end:
                left += 1
                continue
            others = [p for p in paths if p != path]
            row = sm.shielded(lesson, path, others, os.path.join(o.store, 'outlines'))
        except Exception as e:
            print('learn: one model could not be learned from: %s' % str(e)[:200], file=sys.stderr)
            continue
        with open(book, 'a', encoding='utf-8') as f:
            f.write(json.dumps(row) + '\n')
        done.add(row['tag'])
        new += 1
        print('learn: lesson %d, %d tries in %.0f s' % (new, len(row['shapes']), row['seconds']), flush=True)
    print('learn: ' + json.dumps({'new': new, 'left': left, **report(o.store)}))


if __name__ == '__main__':
    main()
