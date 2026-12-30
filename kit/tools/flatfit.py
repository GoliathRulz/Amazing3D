"""The flat side of fitting a finished model to its drawings: read a skinned glb, draw its outline from any side, and score
that outline against a drawing the way tools/layover.py does, fast enough to try thousands of small changes.

Flow: read_skin() gives points, weights and faces; outline() fills the figure's shape in a picture as tall as the
drawing's; Drawing.score() slides it across to its best place and compares the two rims.
Works with: quadstance.py and drawnpose.py, which search with it, and layover.py, which has the last word on a score.
Frame: x to the model's left, y up, z forward, metres."""

import numpy as np
from glbio import GLB
from PIL import Image, ImageDraw
from scipy import ndimage as nd

TALL, ROOM = 400, 170
NEAR = 0.02


def note_parents(g, ids, parent):
    for k, n in enumerate(g.J['nodes']):
        for c in n.get('children', []):
            if c in ids and k in ids:
                parent[ids.index(c)] = ids.index(k)


def read_skin(path):
    """Read a skinned glb: joint names, each joint's parent and rest place, then all points, weights and faces as one."""
    g = GLB(path)
    ids = g.J['skins'][0]['joints']
    names = [g.J['nodes'][k].get('name', '') for k in ids]
    parent = [-1] * len(ids)
    note_parents(g, ids, parent)
    bind = np.linalg.inv(
        g.acc(g.J['skins'][0]['inverseBindMatrices']).reshape(-1, 4, 4).transpose(0, 2, 1).astype(float)
    )
    points, weights, faces, seen = [], [], [], 0
    for m in g.J['meshes']:
        for p in m['primitives']:
            if 'JOINTS_0' not in p['attributes']:
                continue
            v = g.acc(p['attributes']['POSITION']).astype(float)
            w = np.zeros((len(v), len(ids)))
            j = g.acc(p['attributes']['JOINTS_0']).astype(int)
            np.add.at(w, (np.arange(len(v))[:, None], j), g.acc(p['attributes']['WEIGHTS_0']).astype(float))
            f = g.acc(p['indices']).reshape(-1, 3).astype(int) if 'indices' in p else np.arange(len(v)).reshape(-1, 3)
            points.append(v)
            weights.append(w)
            faces.append(f + seen)
            seen += len(v)
    return names, parent, bind[:, :3, 3], np.vstack(points), np.vstack(weights), np.vstack(faces)


def outline(across, up, faces, width):
    """Fill the figure's shape: points given across and up in metres, drawn TALL pixels high in the middle of a picture."""
    lo, hi = np.array([across.min(), up.min()]), np.array([across.max(), up.max()])
    k = TALL / max(hi[1] - lo[1], 1e-9)
    x = (across - (lo[0] + hi[0]) / 2) * k + width / 2
    y = 20 + (hi[1] - up) * k
    t = np.stack([x, y], 1)[faces]
    a, b = t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]
    near = a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0] < 0
    im = Image.new('1', (width, TALL + 40))
    pen = ImageDraw.Draw(im)
    for q in np.round(t[near]).astype(int).reshape(-1, 6).tolist():
        pen.polygon(q, fill=1, outline=1)
    return np.asarray(im)


def rim(m):
    """The outline's own pixels: filled ones with an empty neighbour."""
    return m & ~nd.binary_erosion(m)


class Drawing:
    """One drawing's shape, ready to be compared with many outlines."""

    def __init__(self, path):
        """Read the drawing's solid area, cropped to its own bounds."""
        a = np.asarray(Image.open(path).convert('RGBA'))[..., 3] > 128
        y, x = np.nonzero(a)
        im = Image.fromarray(a[y.min() : y.max() + 1, x.min() : x.max() + 1])
        im = im.convert('L').resize((max(1, round(im.width * TALL / im.height)), TALL), Image.BOX)
        self.shape = np.zeros((TALL + 40, im.width + 2 * ROOM), bool)
        self.shape[20 : 20 + TALL, ROOM : ROOM + im.width] = np.asarray(im) > 127
        self.width = self.shape.shape[1]
        self.rim = rim(self.shape)
        self.far = nd.distance_transform_edt(~self.rim)

    def slid(self, m):
        """The outline moved across to where it covers the drawing best."""
        a, b = self.shape.sum(0).astype(float), None
        shifts = range(-ROOM // 3, ROOM // 3 + 1, 3)
        b = [(np.roll(m, s, 1) & self.shape).sum() for s in shifts]
        return np.roll(m, shifts[int(np.argmax(b))], 1) if a.any() else m

    def score(self, m, soft=0.0):
        """The share of each rim that lies near the other one; soft above 0 blurs the limit so a search can feel its way."""
        m = self.slid(m)
        e = rim(m)
        if not e.any():
            return 0.0
        far, t = nd.distance_transform_edt(~e), NEAR * TALL
        if soft:
            near = lambda q: (1 / (1 + np.exp(np.clip((q - t * 0.92) / (soft * t), -30, 30)))).mean()
        else:
            near = lambda q: (q <= t).mean()
        return float(near(self.far[e]) + near(far[self.rim])) / 2

    def cover(self, m):
        """The share of both shapes together that they have in common."""
        m = self.slid(m)
        return float((m & self.shape).sum() / max(1, (m | self.shape).sum()))

    def picture(self, m):
        """Both shapes in one picture: grey in both, red in the drawing only, blue in the model only."""
        m = self.slid(m)
        g = np.zeros(m.shape + (3,), np.uint8)
        g[self.shape & m], g[self.shape & ~m], g[m & ~self.shape] = 170, (255, 60, 60), (60, 140, 255)
        return Image.fromarray(g)


def search(f, start, step, rounds, seed):
    """A covariance search (CMA-ES): try a batch round the present best, keep the better half, and learn which moves
    belong together. f takes values from -1 to 1 and returns a cost; gives back the lowest cost and its values."""
    rng, n = np.random.default_rng(seed), len(start)
    lot = 8 + int(3 * np.log(n))
    half = lot // 2
    w = np.log(half + 0.5) - np.log(np.arange(1, half + 1))
    w /= w.sum()
    eff = 1 / (w**2).sum()
    cs, cc = (eff + 2) / (n + eff + 5), (4 + eff / n) / (n + 4 + 2 * eff / n)
    c1 = 2 / ((n + 1.3) ** 2 + eff)
    cm = min(1 - c1, 2 * (eff - 2 + 1 / eff) / ((n + 2) ** 2 + eff))
    damp = 1 + cs + 2 * max(0, np.sqrt((eff - 1) / (n + 1)) - 1)
    usual = np.sqrt(n) * (1 - 1 / (4 * n) + 1 / (21 * n * n))
    m, spread, ps, pc = np.array(start, float), np.eye(n), np.zeros(n), np.zeros(n)
    best = (f(np.clip(m, -1, 1)), np.clip(m, -1, 1))
    for go in range(rounds):
        e, q = np.linalg.eigh((spread + spread.T) / 2)
        e = np.sqrt(np.clip(e, 1e-12, None))
        y = rng.standard_normal((lot, n)) * e @ q.T
        x = m + step * y
        c = np.array([f(np.clip(v, -1, 1)) + 0.5 * (np.clip(np.abs(v) - 1, 0, None) ** 2).sum() for v in x])
        o = np.argsort(c)
        if c[o[0]] < best[0]:
            best = (float(c[o[0]]), np.clip(x[o[0]], -1, 1))
        yw = w @ y[o[:half]]
        m = m + step * yw
        ps = (1 - cs) * ps + np.sqrt(cs * (2 - cs) * eff) * (q @ ((q.T @ yw) / e))
        size = np.linalg.norm(ps)
        h = size < (1.4 + 2 / (n + 1)) * usual * np.sqrt(1 - (1 - cs) ** (2 * go + 2))
        pc = (1 - cc) * pc + h * np.sqrt(cc * (2 - cc) * eff) * yw
        spread = (1 - c1 - cm) * spread + c1 * np.outer(pc, pc) + cm * (y[o[:half]].T * w) @ y[o[:half]]
        step *= np.exp(cs / damp * (size / usual - 1))
        if step < 1e-3:
            break
    return best
