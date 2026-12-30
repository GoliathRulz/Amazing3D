"""A four-legged model stands as its front and back drawings show it (L1331).

A shape made from pictures often stands with its legs closer together, or wider, than the drawings do, with a thinner
neck, a flat mane or a tail beside its place. Seen from the side nothing is wrong, so it goes unnoticed until the outline
is scored from the front: an animal at 0.97 from the side scored 0.83 and 0.79 from the front and back, and 0.96 and
0.95 after this fit. The fit moves whole parts sideways only, so every joint, stride and side view stays as it was.

    python tools/quadstance.py <model.glb> --art front=front.png back=back.png --out stance.json [--png fit.png]
    python tools/quadstance.py --self-test

The model is a skinned one with joints named leg1* (front), leg2* (hind), tail*, neck* and head. The drawings must look
straight on; a three-quarter view teaches it a crooked stance. stance.json holds the moves, and a builder applies them
with moved() to the points of every part, worn pieces too, and to the joints, before any move is keyed.

A tail or a mane that hangs in front of the body does not show in the outline, so a change there that hardly helps is
dropped again: left in, it swung a straight tail out to one side for nothing. Legs may come closer together, never so
close that they meet in a stride: each pair keeps a gap at every height (--room).

Flow: read the model, measure what the moves are taken from (plan), search for the best worst score, thin the result out.
Works with: flatfit.py (outline and search), fitcrease.py (run after it: the score cannot see a fold), layover.py (the last word on the score), moveclash.py after the rebuild: if
legs still meet in a run or a pounce, fit again with more --room."""

import argparse
import json
import sys

import numpy as np
from flatfit import Drawing, outline, read_skin, search

MOST = {
    'fore_foot': 0.16,
    'fore_top': 0.06,
    'hind_foot': 0.16,
    'hind_top': 0.06,
    'trunk_low': 0.16,
    'trunk_mid': 0.16,
    'trunk_top': 0.16,
    'neck': 0.10,
    'tail_swing': 0.7,
    'tail_side': 0.15,
    'tail_wide': 0.6,
    'mane_side': 0.09,
    'mane_wide': 0.6,
}
HIDDEN, WORTH = (('tail_swing', 'tail_side', 'tail_wide'), ('mane_side', 'mane_wide')), 0.02
ROOM, MEET = 0.012, 40.0

STAGES = ((2.0, 0.25, 40), (0.9, 0.12, 60), (0.4, 0.06, 60))


def ease(t):
    """A soft step from 0 to 1."""
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


def shares(names, weights):
    """Each point's share of every part. The head has none, so a face and its eyes stay on their drawing."""

    def of(*start):
        """The weight of all joints whose names start this way."""
        return weights[:, [k for k, n in enumerate(names) if n.startswith(start)]].sum(1)

    p = {'fore': of('leg1'), 'hind': of('leg2'), 'tail': of('tail'), 'neck': of('neck')}
    p['trunk'] = np.clip(1 - sum(p.values()) - of('head', 'jaw', 'ear', 'eye', 'lid', 'horn'), 0, 1)
    return p


def plan(points, part):
    """What the moves are measured from: floor, hip height, the tail's top, and the neck's back and front edge by height."""
    floor = points[:, 1].min()
    legs = part['fore'] + part['hind'] > 0.5
    if not legs.any():
        sys.exit('quadstance: no points belong to joints named leg1* or leg2*')
    hip = np.percentile(points[legs][:, 1], 97) - floor
    tail = points[part['tail'] > 0.6]
    out = {'floor': float(floor), 'hip': float(hip), 'tail_top': float(tail[:, 1].max() if len(tail) else hip)}
    neck = points[part['neck'] > 0.5]
    rows = []
    if len(neck):
        for y in np.linspace(neck[:, 1].min(), neck[:, 1].max(), 24):
            near = neck[np.abs(neck[:, 1] - y) < 0.04 * np.ptp(points[:, 1])]
            rows.append([float(y), *map(float, np.percentile(near[:, 2], [1, 99]))])
    return {**out, 'neck_rows': rows}


def moved(points, part, by, m):
    """The points moved sideways; by holds the moves by name, m the plan. Heights and depths never change."""
    q = {k: by.get(k, 0) for k in MOST}
    x0, y = points[:, 0], points[:, 1] - m['floor']
    hip, x = m['hip'], x0.copy()
    for k in ('fore', 'hind'):
        t = np.clip(1 - y / hip, 0, 1)
        by_ = q[k + '_foot'] * t + q[k + '_top'] * (1 - t)
        wide = np.maximum(
            0.03, 3 * np.clip(-by_, 0, None)
        )
        x += part[k] * np.sign(x0) * ease(np.abs(x0) / wide) * by_
    rows = [hip * 0.75, hip * 1.1, hip * 1.45]
    x += part['trunk'] * x0 * np.interp(y, rows, [q['trunk_low'], q['trunk_mid'], q['trunk_top']])
    if m['neck_rows']:
        r = np.array(m['neck_rows'])
        back, front = (np.interp(points[:, 1], r[:, 0], r[:, k]) for k in (1, 2))
        deep = (points[:, 2] - back) / np.maximum(front - back, 1e-6)
        mane = part['neck'] * (1 - ease((deep - 0.05) / 0.85))
        x += part['neck'] * x0 * q['neck'] + mane * (x0 * q['mane_wide'] + q['mane_side'])
    down = np.clip(m['tail_top'] - points[:, 1], 0, None)
    swing = np.sin(q['tail_swing']) * down + q['tail_side'] * ease(down / (0.25 * hip))
    x += part['tail'] * (x0 * q['tail_wide'] + swing)
    return np.c_[x, points[:, 1], points[:, 2]]


def leg_bands(points, part, m):
    """The points of each pair of legs, height by height: eight bands from the floor to near the hip."""
    up, out = (points[:, 1] - m['floor']) / m['hip'], []
    for k in ('fore', 'hind'):
        for low in np.arange(0, 0.8, 0.1):
            out.append(np.nonzero((part[k] > 0.8) & (up > low) & (up <= low + 0.1))[0])
    return out


def leg_gaps(across, home, bands):
    """The free room between the left and the right leg in every band; below 0 they are in each other. home holds the
    points' first places, which say whose leg each is. A band without both legs counts as wide open."""
    out = np.full(len(bands), 9.0)
    for n, band in enumerate(bands):
        x, side = across[band], home[band]
        left, right = x[side > 0.004], x[side < -0.004]
        if len(left) > 5 and len(right) > 5:
            out[n] = np.percentile(left, 3) - np.percentile(right, 97)
    return out


def drop_idle_turns(keys, scores, u, worth):
    for group in HIDDEN:
        for some in (group, *[(k,) for k in group]):
            less = u.copy()
            less[[keys.index(k) for k in some]] = 0
            if (less != u).any() and worth(scores(u)) - worth(scores(less)) < WORTH * len(some) ** 0.5:
                u = less
    return u


def fit(points, part, faces, arts, rounds, room=ROOM, stages=STAGES):
    """Search for the moves; returns them with the plan and the scores before and after, and a picture of each view."""
    m, keys = plan(points, part), list(MOST)
    size = np.ptp(points[:, 1]) / 2
    most = np.array(
        [MOST[k] * (size if k.endswith(('_foot', '_top', '_side')) and 'trunk' not in k else 1) for k in keys]
    )

    bands, tall = leg_bands(points, part, m), np.ptp(points[:, 1])
    need = np.minimum(leg_gaps(points[:, 0], points[:, 0], bands), room * tall)

    def cost(u, soft):
        """What the search makes small: a poor outline, big moves, and legs that come too close."""
        x = moved(points, part, dict(zip(keys, u * most)), m)[:, 0]
        lost = np.clip(need - leg_gaps(x, points[:, 0], bands), 0, None).sum() / tall
        return 0.01 * (u**2).mean() - worth(scores(u, soft)) + MEET * lost

    def shape(u, view):
        """The outline of the moved points from the front or from behind."""
        x = moved(points, part, dict(zip(keys, u * most)), m)
        return outline(x[:, 0] * (-1 if view == 'back' else 1), x[:, 1], faces[view], arts[view].width)

    def scores(u, soft=0.0):
        """Every view's score for the moves u."""
        return [arts[v].score(shape(u, v), soft) for v in arts]

    def worth(s):
        """One number for a set of scores: the worst view counts most."""
        return min(s) + 0.4 * sum(s)

    best = None
    for go in range(rounds):
        got = (0, np.zeros(len(keys)))
        for soft, step, tries in stages:
            got = search(lambda u: cost(u, soft), got[1], step, tries, 7 * go + 1)
        best = got if best is None or got[0] < best[0] else best
    u = best[1].copy()
    u = drop_idle_turns(keys, scores, u, worth)
    was, now = (dict(zip(arts, np.round(scores(q), 3).tolist())) for q in (0 * u, u))
    pics = [arts[v].picture(shape(u, v)) for v in arts]
    return {**dict(zip(keys, np.round(u * most, 5).tolist())), **m, 'was': was, 'now': now}, pics


def facing(faces):
    """The same faces wound for each view: seen from behind, left and right change places."""
    return {'front': faces, 'back': faces[:, ::-1]}


def box(x, y, z):
    """Points and faces of a plain box between the given ends."""
    p = np.array([(a, b, c) for a in x for b in y for c in z], float)
    f = [[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6], [0, 2, 6], [0, 6, 4]]
    return p, np.array([*f, [1, 5, 7], [1, 7, 3]])


def self_test():
    """A box animal drawn with its feet further apart must get them there, and keep its height and depth."""
    from PIL import Image

    names, parts = ['body', 'leg1_1.L', 'leg1_1.R', 'leg2_1.L', 'leg2_1.R'], []
    parts.append((0, *box((-0.25, 0.25), (0.9, 1.5), (-0.7, 0.7))))
    for k, (x, z) in enumerate(((0.12, 0.5), (-0.12, 0.5), (0.12, -0.5), (-0.12, -0.5))):
        for y in np.linspace(0, 0.8, 9):
            parts.append((k + 1, *box((x - 0.05, x + 0.05), (y, y + 0.1), (z - 0.05, z + 0.05))))
    points = np.vstack([p for _, p, _ in parts])
    weights = np.vstack([np.eye(5)[[k] * len(p)] for k, p, _ in parts])
    faces = np.vstack([f + 8 * n for n, (_, _, f) in enumerate(parts)])
    part = shares(names, weights)
    m = plan(points, part)
    wide = moved(points, part, {'fore_foot': 0.08, 'hind_foot': 0.08}, m)
    if np.abs(wide[:, 1:] - points[:, 1:]).max() > 1e-9 or np.abs(wide[:8] - points[:8]).max() > 1e-9:
        sys.exit('quadstance self-test: a leg move changed a height, a depth or the body')
    bands = leg_bands(points, part, m)
    near = leg_gaps(points[:, 0] - 0.13 * np.sign(points[:, 0]), points[:, 0], bands)
    if near.min() > 0 or leg_gaps(points[:, 0], points[:, 0], bands).min() < 0.1:
        sys.exit('quadstance self-test: legs pushed into each other still count as apart')
    import os
    import tempfile

    with tempfile.TemporaryDirectory() as t:
        f = os.path.join(t, 'a.png')
        a = np.zeros((440, 500, 4), np.uint8)
        a[outline(wide[:, 0], wide[:, 1], faces, 500)] = 255
        Image.fromarray(a).save(f)
        got, _ = fit(
            points, part, facing(faces), {'front': Drawing(f), 'back': Drawing(f)}, 1, stages=((0.9, 0.2, 14),)
        )
    feet = got['fore_foot'] + got['fore_top'] * 0.05
    if min(got['now'].values()) < 0.95 or abs(feet - 0.08) > 0.025:
        sys.exit('quadstance self-test: feet moved %.3f instead of 0.080, scores %s' % (feet, got['now']))
    print('quadstance: self-test ok')


def main():
    """Read the command line, fit the stance, write it and print the scores."""
    if '--self-test' in sys.argv:
        return self_test()
    ap = argparse.ArgumentParser()
    ap.add_argument('model')
    ap.add_argument('--art', nargs=2, required=True, help='front=front.png back=back.png')
    ap.add_argument('--out', required=True)
    ap.add_argument('--png')
    ap.add_argument('--rounds', type=int, default=3)
    ap.add_argument('--room', type=float, default=ROOM, help='gap kept between a pair of legs, share of the height')
    a = ap.parse_args()
    arts = {k: Drawing(v) for k, v in (q.split('=', 1) for q in a.art)}
    if sorted(arts) != ['back', 'front']:
        sys.exit('quadstance: --art needs front= and back=')
    names, _, _, points, weights, faces = read_skin(a.model)
    got, pics = fit(points, shares(names, weights), facing(faces), arts, a.rounds, a.room)
    json.dump(got, open(a.out, 'w'), indent=1)
    if a.png:
        from PIL import Image

        both = Image.new('RGB', (sum(p.width for p in pics), pics[0].height))
        both.paste(pics[0], (0, 0))
        both.paste(pics[1], (pics[0].width, 0))
        both.save(a.png)
    print('quadstance: ' + ', '.join('%s %.3f -> %.3f' % (v, got['was'][v], got['now'][v]) for v in arts))


if __name__ == '__main__':
    main()
