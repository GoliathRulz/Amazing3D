"""tools/experience.py - WHAT PRACTICE TAUGHT (L1248): picks the best of several rebuilds with no right answer at hand.

A new character has no finished model to compare with. A finished one has, so rebuilding finished models shows which
signs go with a good rebuild: how much of the art's outline it covers, how alike the model it began from is, how far it
had to be bent, how much it agrees with the shape cut from the outlines. Each rebuild of a finished model is one lesson:
its signs, and its true 3D score. From all lessons a plain weighted sum is fitted (ridge regression, no AI model), which
guesses the score of a rebuild from its signs.

    python3 tools/experience.py <lessons.jsonl> [...]        prints how well the lessons choose, and against what

Flow: signs() reads one rebuild's signs; learn() fits the weights to all lessons; prove() tests them the honest way: each
finished model is judged only by lessons from other models, and its twins (other versions of the same character) are left
out with it. choose() uses the weights only when prove() says they pick better than the plain rule, the best outline.
Works with: tools/ownshape.py (makes the rebuilds and asks choose()), tools/learn.py (adds lessons).
A lesson holds numbers and an anonymous tag only: no picture, no name, no model. Nothing leaves this machine.
"""

import json
import os
import sys

import numpy as np

CALM = 3.0
ENOUGH = 12
GAIN = 0.003
SEED = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'learned-shapes.jsonl')
VIEWS = ('front', 'side', 'back')


def signs(shape):
    """Turns what is known of one rebuild into numbers: the same list for every way of building."""
    over = [shape['over'][v] for v in VIEWS]
    body = float(shape['way'] == 'body')
    alike, moved, agree = (float(shape.get(k) or 0.0) for k in ('alike', 'moved', 'agree'))
    slim = shape['vol'] / max(1e-6, shape['area'] ** 1.5)
    cut = shape['cut']
    return [1.0, body, sum(over) / 3, min(over), body * alike, body * moved, agree, slim, cut, body * cut, body * agree]


def read(paths):
    """Reads the lessons of one or more files; a broken line is passed over, and a model counts once."""
    rows, seen = [], set()
    for path in paths:
        if not os.path.isfile(path):
            continue
        with open(path, encoding='utf-8') as f:
            for line in f:
                try:
                    row = json.loads(line)
                    row['x'] = signs_of(row)
                    if row['tag'] not in seen:
                        seen.add(row['tag'])
                        rows.append(row)
                except (ValueError, KeyError, TypeError, AttributeError):
                    continue
    return rows


def signs_of(row):
    """Returns a lesson's shapes as a table of signs, checked to be plain numbers."""
    x = np.array([signs(s) for s in row['shapes']], float)
    named = all(isinstance(t, str) for t in [row['tag'], *row.get('twins', [])])
    sure = all(0 <= n <= 1 for s in row['shapes'] for n in (s['near'], *(s['over'][v] for v in VIEWS)))
    if not named or not sure or not len(x) or not np.isfinite(x).all():
        raise ValueError('not a lesson')
    return x


def learn(rows):
    """Fits the weights to the lessons: within each finished model, what set its better rebuilds apart."""
    x = np.concatenate([r['x'] - r['x'].mean(0) for r in rows])
    y = np.concatenate([near(r) - near(r).mean() for r in rows])
    scale = x.std(0) + 1e-6
    x = x / scale
    return np.linalg.solve(x.T @ x + CALM * np.eye(x.shape[1]), x.T @ y) / scale


def near(row):
    """Returns the true 3D scores of a lesson's shapes."""
    return np.array([s['near'] for s in row['shapes']])


def plain(shapes):
    """
    The plain rule: the cut that was corrected with the bent models in view, since it already holds what they know;
    without one, the rebuild that covers the most of the art's outlines.
    """
    for n, s in enumerate(shapes):
        if s.get('company') is True:
            return n
    return int(np.argmax([sum(s['over'][v] for v in VIEWS) for s in shapes]))


def prove(rows):
    """Scores the weights and the plain rule on finished models neither has seen. Returns the mean true score of each."""
    if len(rows) < ENOUGH:
        return {'models': len(rows), 'won': False}
    got = {'learned': [], 'plain': [], 'best': []}
    for r in rows:
        family = {r['tag'], *r.get('twins', [])}
        others = [q for q in rows if q['tag'] not in family and not family & set(q.get('twins', []))]
        if len(others) < ENOUGH // 2:
            continue
        true = near(r)
        got['learned'].append(true[int(np.argmax(r['x'] @ learn(others)))])
        got['plain'].append(true[plain(r['shapes'])])
        got['best'].append(true.max())
    if not got['plain']:
        return {'models': len(rows), 'won': False}
    out = {k: round(float(np.mean(v)), 4) for k, v in got.items()}
    return {'models': len(rows), **out, 'won': bool(out['learned'] >= out['plain'] + GAIN)}


def choose(shapes, rows):
    """Picks the rebuild to keep. Returns its place in the list and the proof the choice rests on."""
    proof = prove(rows)
    if not proof['won']:
        return plain(shapes), proof
    return int(np.argmax(np.array([signs(s) for s in shapes]) @ learn(rows))), proof


def main():
    """Prints what the lessons are worth."""
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    print('experience: ' + json.dumps(prove(read(sys.argv[1:]))))


if __name__ == '__main__':
    main()
