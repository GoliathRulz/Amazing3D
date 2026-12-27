"""tools/bodysense.py - HOW DEEP A BODY IS (L1274): corrects a shape cut from the art's outlines with what finished
models taught about real bodies, with no AI service and no graphics card.

    python3 tools/bodysense.py <out.obj> --cut carve.obj --art front=f.png side=s.png back=b.png
        [--height 1.75] [--side-faces left|right]

An outline says how wide and how deep a body is at each height, never what lies between: a cut has to fill every slice
with an oval, so a griffin's wings become a slab and a unicorn's neck a barrel. Finished models know better. From them
tools/bodyteach.py grew a few hundred small decision trees that guess, for any point inside the outlines, how far it
lies from the real surface, from numbers alone: where the point lies in each outline, how the outline goes on above and
below, and what the cut says there. They are kept as plain numbers in tools/learned-bodies.npz.

Flow: join() draws the front and side outlines and the cut on one grid, moves the cut to where the outlines are, asks
the trees at every second grid point, fills in between, takes the middle of their answer and the cut, and puts back
what the outlines show and that middle lost. The middle wins over either alone: the trees are right about wings and
necks, the cut is steadier on bodies they never met.
Where three finished models have been bent to the same art, a second set of trees (tools/learned-company.npz) reads them
too: where a model is alike, its wings and legs show how the new one's stand apart.
Works with: tools/ownshape.py (its first way of building goes through join()), tools/bodyteach.py (makes the trees with
the same grid and signs), tools/shapematch.py, tools/threefit.py.
Exit 0, 2 on bad input.
"""

import argparse
import os
import sys

import numpy as np
from PIL import Image
from scipy import ndimage as nd
from skimage import measure

import shapematch as sm
import threefit as tf

TREES = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'learned-bodies.npz')
COMPANY = os.path.join(os.path.dirname(TREES), 'learned-company.npz')
FRIENDS, TRUST = 3, 2 / 3
ALIKE = 0.6
CELLS = 206
BESIDE, BELOW = 6, 4
LAYERS = CELLS + BELOW + 6
FAR = 3.0
STEPS = (-24, -10, -4, 4, 10, 24)
PUT_BACK = 1.5
RIM = 4
CRUMB = 0.0005
GAP = 6
AT_ONCE = 100000


def runs(mask):
    """Returns, for every filled cell, the middle and half the length of the unbroken stretch across that holds it."""
    mid, half = np.zeros(mask.shape, np.float32), np.ones(mask.shape, np.float32)
    for z in range(mask.shape[1]):
        change = np.diff(np.r_[0, mask[:, z].astype(np.int8), 0])
        for a, b in zip(np.nonzero(change == 1)[0], np.nonzero(change == -1)[0], strict=True):
            mid[a:b, z], half[a:b, z] = (a + b - 1) / 2, max((b - a) / 2, 0.5)
    return mid, half


def slid(a, by):
    """Moves a picture up or down by so many cells, with nothing coming in at the end."""
    out = np.zeros_like(a)
    if by > 0:
        out[:, by:] = a[:, :-by]
    else:
        out[:, :by] = a[:, -by:]
    return out


def view_signs(mask):
    """Reads one outline (across, up): what each of its cells tells about the body there."""
    mid, half = runs(mask)
    tall_mid, tall_half = (a.T for a in runs(mask.T))
    across, up = np.arange(mask.shape[0])[:, None], np.arange(mask.shape[1])[None, :]
    m = mask.astype(np.float32)
    centre = (across * m).sum() / m.sum()
    signs = [(across - mid) / half, half, (up - tall_mid) / tall_half, tall_half, nd.distance_transform_edt(mask)]
    signs += [across - centre + 0 * m, mid - centre] + [nd.gaussian_filter(m, s) for s in (3, 8, 20)]
    signs += [slid(np.where(mask, half, 0), by) for by in STEPS]
    starts = (np.diff(m, axis=0, prepend=0) == 1).sum(0)
    signs += [np.broadcast_to(m.sum(0), m.shape), np.broadcast_to(starts, m.shape)]
    return np.stack([np.asarray(s, np.float32) for s in signs], -1)


def cut_signs(cut, at):
    """Reads what the cut says at each point and around it."""
    x = tuple(at.T)
    wide = [cut] + [nd.gaussian_filter(cut, s) for s in (3, 8)] + [np.roll(cut, by, 2) for by in (-8, 8)]
    return np.stack([w[x] for w in wide], 1)


def friend_signs(friends, at):
    """Reads what each bent model says at each point, how far it can be believed, and how far they agree."""
    x = tuple(at.T)
    says = np.stack([f['field'][x] for f in friends], 1).astype(np.float32)
    rows = []
    for k, f in enumerate(friends):
        rows += [says[:, k]] + [np.full(len(at), n, np.float32) for n in f['trust']]
    rows += [np.clip(says, -4, 4).mean(1), np.median(says, 1), says.max(1), says.min(1)]
    return np.stack(rows, 1).astype(np.float32)


def friends_of(rows, front, side, height):
    """Puts bent models (rows of tools/ownshape.py) on the grid, with what tells how far each can be believed."""
    out = []
    for r in rows[:FRIENDS]:
        there = field(*r['mesh'], height, (front.shape[0], side.shape[0], LAYERS))
        over = list(r['over'].values())
        trust = (r['alike'], sum(over) / len(over), min(over), r['moved'])
        out.append({'field': np.clip(placed(there, front, side), -16, 16), 'trust': trust})
    return out


def signs(front, side, cut, at, friends=()):
    """
    Returns one row of numbers for each point (x, y, z in cells): both outlines there, both together, the cut, and the
    bent models where there are any.
    """
    x, y, z = at.T
    a, b = view_signs(front)[x, z], view_signs(side)[y, z]
    off_a, off_b = np.abs(a[:, 0]), np.abs(b[:, 0])
    both = [z / LAYERS, a[:, 1] / b[:, 1], off_a, off_b, off_a**2.2 + off_b**2.2]
    both += [np.minimum(a[:, 4], b[:, 4]), a[:, 1] - b[:, 1]]
    both += [np.full(len(z), n) for n in cut.shape[:2]]
    more = [friend_signs(friends, at)] if friends else []
    return np.concatenate([a, b, np.stack(both, 1), cut_signs(cut, at), *more], 1).astype(np.float32)


def outline(mask):
    """Puts one view (rows down, columns across) on the grid: across by up, the figure in the middle of its cells."""
    tall = CELLS / mask.shape[0]
    size = (max(1, round(mask.shape[1] * tall)), CELLS)
    small = np.asarray(Image.fromarray(mask.astype(np.uint8) * 255).resize(size, Image.BOX)) > 127
    return np.pad(small[::-1].T, ((BESIDE, BESIDE), (BELOW, LAYERS - CELLS - BELOW)))


def field(v, f, height, dim):
    """Returns how far each cell lies inside (over 0) or outside a shape, in cells; the shape stands on the middle."""
    p = v * (CELLS / height) + [dim[0] / 2, dim[1] / 2, BELOW]
    tri = p[f]
    size = np.linalg.norm(tri - np.roll(tri, 1, axis=1), axis=2).max(1)
    skin = np.zeros(dim, bool)
    parts = np.maximum(1, np.ceil(size / 0.7)).astype(int)
    for n in np.unique(parts):
        spread = np.array([(i, j, n - i - j) for i in range(n + 1) for j in range(n + 1 - i)]) / n
        some = tri[parts == n]
        for k in range(0, len(some), max(1, 2000000 // len(spread))):
            q = np.einsum('kb,tbd->tkd', spread, some[k : k + max(1, 2000000 // len(spread))]).reshape(-1, 3)
            q = np.floor(q).astype(int)
            skin[tuple(q[((q >= 0) & (q < dim)).all(1)].T)] = True
    air, _ = nd.label(~nd.binary_dilation(skin))
    solid = ~nd.binary_dilation(air == air[0, 0, 0]) | skin
    return (nd.distance_transform_edt(solid) - nd.distance_transform_edt(~solid) - 0.5).astype(np.float32)


def placed(cut, front, side):
    """Moves the cut sideways and in depth to where its outlines lie best on the art's: a cut that lost a part leans."""
    by = []
    for axis, art in ((0, front), (1, side)):
        drawn = (cut > 0).any(1 - axis)
        shared = [(np.roll(drawn, k, 0) & art).sum() for k in range(-BESIDE * 4, BESIDE * 4 + 1)]
        best = np.nonzero(np.array(shared) == max(shared))[0] - BESIDE * 4
        by.append(int(best[np.argmin(np.abs(best))]))
    return np.roll(cut, by, (0, 1))


def ask(trees, rows):
    """Adds up what every tree says for each row of signs. The rows walk down a tree in groups, which is quick."""
    total = np.full(len(rows), trees['base'], np.float32)
    column = np.asfortranarray(rows)
    sign, limit, left, right, says = (trees[k].tolist() for k in ('sign', 'limit', 'left', 'right', 'says'))
    every = np.arange(len(rows), dtype=np.int32)
    for root in trees['root'].tolist():
        waiting = [(root, every)]
        while waiting:
            node, group = waiting.pop()
            if left[node] == node:
                total[group] += says[node]
                continue
            low = column[group, sign[node]] <= limit[node]
            waiting += [(left[node], group[low]), (right[node], group[~low])]
    return total


def guess(tell, front, side, cut, friends=()):
    """Has the trees (tell, a function from signs to answers) judge every second cell, and fills in between."""
    inside = front[:, None, :] & side[None]
    want = nd.binary_dilation(inside[::2, ::2, ::2])
    at = np.argwhere(want) * 2
    at = at[inside[tuple(at.T)]]
    rows = signs(front, side, cut, at, friends)
    said = np.concatenate([tell(rows[k : k + AT_ONCE]) for k in range(0, len(rows), AT_ONCE)])
    out = np.full(want.shape, -FAR, np.float32)
    out[tuple((at // 2).T)] = np.clip(said, -FAR, FAR)
    for axis, n in enumerate(inside.shape):
        x = np.minimum(np.arange(n) / 2, out.shape[axis] - 1)
        low = np.floor(x).astype(int)
        w = (x - low).astype(np.float32).reshape([-1 if k == axis else 1 for k in range(3)])
        high = np.minimum(low + 1, out.shape[axis] - 1)
        out = np.take(out, low, axis) * (1 - w) + np.take(out, high, axis) * w
    return np.where(inside, out, np.minimum(out, -0.5))


def solid_of(field_):
    """Says which cells are filled once the surface is softened, as surface() will draw it."""
    return nd.gaussian_filter(field_, 1.0) > 0


def put_back(body, cut, front, side):
    """Fills in what an outline shows and the shape has nothing for (a paper-thin wing, a horn's tip), at the likeliest
    depth."""
    inside = front[:, None, :] & side[None]
    likely = np.where(inside, body, -np.inf)
    drawn = solid_of(body)
    lost = np.zeros(body.shape, bool)
    for axis, art in ((1, front), (0, side)):
        shown = drawn.any(axis)
        gone = art & ~nd.binary_dilation(shown) & inside.any(axis)
        gone = nd.binary_propagation(gone & ~nd.binary_dilation(shown, iterations=RIM), mask=gone)
        across, up = np.nonzero(gone)
        deep = likely.argmax(axis)[gone]
        lost[(across, deep, up) if axis == 1 else (deep, across, up)] = True
    body = np.where(nd.binary_dilation(lost, np.ones((3, 3, 3), bool)) & inside, np.maximum(body, PUT_BACK), body)
    return joined(body, cut)


def joined(body, cut):
    """Ties a loose piece back on where the cut had it joined, and takes off crumbs that no outline needs."""
    around = np.ones((3, 3, 3), bool)
    piece, _ = nd.label(solid_of(body), around)
    size = np.bincount(piece.ravel())
    size[0] = 0
    main = piece == size.argmax()
    reach = nd.distance_transform_edt(~main) <= GAP
    shown = [nd.binary_dilation(main.any(axis)) for axis in (1, 0)]
    for n in np.argsort(-size)[1 : (size > 0).sum()]:
        this = piece == n
        new = max((this.any(axis) & ~s).sum() / this.any(axis).sum() for axis, s in zip((1, 0), shown, strict=True))
        if size[n] < size.max() * CRUMB and new < 0.5:
            body = np.where(nd.binary_dilation(this), -FAR, body)
        elif (this & reach).any() or nd.binary_dilation(this, iterations=GAP)[main].any():
            tie = nd.binary_dilation(this, around, iterations=GAP) & reach & (cut > 0)
            body = np.where(tie, np.maximum(body, PUT_BACK), body)
    return body


def middle(said, cut, front, side, trust=0.5):
    """Weighs what the trees said against the cut, with everything the outlines show still there."""
    return put_back(said * trust + np.clip(cut, -FAR, FAR) * (1 - trust), cut, front, side)


def surface(solid, height):
    """Turns the grid back into points and faces, in metres, standing on the middle of the floor."""
    soft = nd.gaussian_filter(solid, 1.0).astype(np.float32)
    v, f, _, _ = measure.marching_cubes(np.pad(soft, 1, constant_values=-FAR), 0.0)
    centre = [solid.shape[0] / 2 + 0.5, solid.shape[1] / 2 + 0.5, BELOW + 0.5]
    return (v - centre) * (height / CELLS), f[:, ::-1]


def load(path=TREES):
    """Reads the trees, or returns None where they are not there."""
    if not os.path.isfile(path):
        return None
    with np.load(path, allow_pickle=False) as kept:
        return {k: kept[k] for k in kept.files}


def join(v, f, views, height, trees, bent=()):
    """
    Returns the cut corrected by the trees: points and faces. views are the outlines tools/threefit.py reads; bent are
    the rows of the bent models, for trees that read them.
    """
    front, side = outline(views['front']), outline(views['side'])
    cut = field(v, f, height, (front.shape[0], side.shape[0], LAYERS))
    cut = np.clip(placed(cut, front, side), -16, 16)
    friends = friends_of(bent, front, side, height)
    said = guess(lambda rows: ask(trees, rows), front, side, cut, friends)
    return surface(middle(said, cut, front, side, TRUST if friends else 0.5), height)


def main():
    """Corrects one cut and writes it."""
    ap = argparse.ArgumentParser(description='Corrects a cut with what finished models taught (L1274).')
    ap.add_argument('out')
    ap.add_argument('--cut', required=True)
    ap.add_argument('--art', nargs='+', required=True)
    ap.add_argument('--height', type=float, default=1.75)
    ap.add_argument('--side-faces', choices=('left', 'right'), default='left')
    o = ap.parse_args()
    trees = load()
    if not trees or not os.path.isfile(o.cut):
        print('bodysense: there is no ' + (o.cut if trees else TREES), file=sys.stderr)
        sys.exit(2)
    views = tf.read_art(dict(a.split('=', 1) for a in o.art if '=' in a), o.side_faces)
    v, f = sm.read(o.cut)
    v = sm.stand(v, min(o.height, np.ptp(v[:, 2])))
    tf.write(o.out, *join(v, f, views, o.height, trees))


if __name__ == '__main__':
    main()
