"""tools/shapematch.py - THE TRUE MATCH (L1241): how close a rebuilt shape is to the finished model it was rebuilt from.

An outline score can't see a hollow back, a flat face or a limb at the wrong depth. When the finished model is known
(practice on the library's own models), the two surfaces are measured against each other in 3D instead.

    python3 tools/shapematch.py <rebuilt.obj|glb> <finished.obj|glb> [--height 1.75]

Flow: read each file as one mesh in the kit's frame, stand both at one height with their feet on the floor and their
middles together, take points on the surface that can be seen from outside, and measure each set against the other.
Works with: tools/practice.py and tools/bodystart.py (use its functions), tools/meshprep.py (writes the carve.obj files).
Prints one JSON line: near (the share of both surfaces within 1% of the height of the other), wide (within 2%), and gap
(the mean distance, in % of the height). Exit 0, 2 on a file with no faces.
"""

import argparse
import json
import os
import re
import sys

import numpy as np
import trimesh
from PIL import Image, ImageDraw
from scipy.spatial import cKDTree

from glbio import GLB

NEAR, WIDE = 0.01, 0.02
THROWN, MEASURED = 400000, 40000
CELL, SKIN = 0.004, 0.008
VIEWS = {'front': 0, 'side': 90, 'back': 180}


class StopsAsFaults:
    """Inside it, a tool that would stop the whole program raises a plain fault with the same words instead."""

    def __enter__(self):
        """Starts the guarded step; nothing needs to be set up."""
        return self

    def __exit__(self, kind, stop, trace):
        """Turns the program's stop into a fault the caller can note; anything else goes on as it was."""
        if kind is SystemExit:
            raise RuntimeError(str(stop)) from stop


def shielded(work, *given):
    """Runs one step of a long night's work, so that a tool's stop costs that step and never the night."""
    with StopsAsFaults():
        return work(*given)


def read(path):
    """Reads a file as one mesh: points with z up and the figure facing -y, and faces."""
    m = trimesh.load(path, force='mesh', process=False)
    v, f = np.asarray(m.vertices, float), np.asarray(m.faces, int)
    if not len(f):
        print('shapematch: %s has no faces' % path, file=sys.stderr)
        sys.exit(2)
    return np.stack([v[:, 0], -v[:, 2], v[:, 1]], 1), f


def bone_name(name):
    """Returns a bone's kit name: a game export writes hand.L as handL."""
    return re.sub(r'(?<=[a-z0-9])([LR])$', r'.\1', name)


def bones(path):
    """Returns where each bone of a rigged .glb begins, in the kit's frame, by name; empty for a model with no rig."""
    g = GLB(path)
    out = {}
    for skin in g.J.get('skins', []):
        if 'inverseBindMatrices' not in skin:
            continue
        binds = g.acc(skin['inverseBindMatrices']).reshape(-1, 4, 4).transpose(0, 2, 1)
        for node, bind in zip(skin['joints'], binds):
            x, y, z = np.linalg.inv(bind)[:3, 3]
            out.setdefault(bone_name(g.J['nodes'][node].get('name', '')), [x, -z, y])
    return out


def stand(v, height):
    """Returns the points at one height, feet on the floor and the middle on the centre line."""
    v = v * (height / max(1e-9, np.ptp(v[:, 2])))
    low, high = v.min(0), v.max(0)
    return v - [(low[0] + high[0]) / 2, (low[1] + high[1]) / 2, low[2]]


def look(degrees):
    """Returns the picture's right hand and the way the camera looks, for a camera that many degrees round the figure."""
    a = np.radians(degrees)
    return np.array([np.cos(a), np.sin(a), 0.0]), np.array([-np.sin(a), np.cos(a), 0.0])


def outline(v, f, degrees, tall, margin=0.06):
    """Draws the figure's filled outline from one side: a true-or-false picture with the figure `tall` pixels high."""
    right, _ = look(degrees)
    scale = tall / np.ptp(v[:, 2])
    pad = int(tall * margin)
    u = (v @ right - (v @ right).min()) * scale + pad
    r = (v[:, 2].max() - v[:, 2]) * scale + pad
    im = Image.new('L', (int(np.ceil(u.max())) + pad + 1, int(np.ceil(r.max())) + pad + 1))
    draw = ImageDraw.Draw(im)
    fu, fr = u[f], r[f]
    size = np.maximum(np.ptp(fu, axis=1), np.ptp(fr, axis=1))
    for c in np.stack([fu[size > 4], fr[size > 4]], 2).reshape(int((size > 4).sum()), 6).tolist():
        draw.polygon(c, fill=255)
    mask = np.array(im) > 0
    for low, high in ((-1, 1), (1, 2), (2, 4)):
        some = (size > low) & (size <= high)
        spread = np.array([(i, j, high - i - j) for i in range(high + 1) for j in range(high + 1 - i)]) / high
        x, y = fu[some] @ spread.T, fr[some] @ spread.T
        mask[np.round(y).astype(int), np.round(x).astype(int)] = True
    return mask


def directions():
    """Returns fourteen directions to look from: the faces and the corners of a cube."""
    ways = [np.eye(3)[i] * s for i in range(3) for s in (1, -1)]
    ways += [np.array([x, y, z]) / np.sqrt(3) for x in (1, -1) for y in (1, -1) for z in (1, -1)]
    return ways


def seen(v, f, height, seed=1):
    """Returns points spread over the part of the surface that can be seen from outside."""
    tri = v[f]
    area = np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1)
    rng = np.random.default_rng(seed)
    pick = rng.choice(len(f), THROWN, p=area / area.sum())
    a, b = rng.random(THROWN), rng.random(THROWN)
    flip = a + b > 1
    a[flip], b[flip] = 1 - a[flip], 1 - b[flip]
    t = tri[pick]
    p = t[:, 0] + a[:, None] * (t[:, 1] - t[:, 0]) + b[:, None] * (t[:, 2] - t[:, 0])
    out = np.zeros(THROWN, bool)
    cell, skin = CELL * height, SKIN * height
    for way in directions():
        side = np.cross(way, [0, 0, 1.0] if abs(way[2]) < 0.9 else [1.0, 0, 0])
        side /= np.linalg.norm(side)
        up = np.cross(side, way)
        i, j = (np.floor((p @ ax) / cell).astype(int) for ax in (side, up))
        i, j = i - i.min(), j - j.min()
        where = i * (j.max() + 1) + j
        depth = p @ way
        front = np.full(where.max() + 1, -np.inf)
        np.maximum.at(front, where, depth)
        out |= depth > front[where] - skin
    p = p[out]
    return p[rng.permutation(len(p))[:MEASURED]]


def match(p, q, height):
    """Measures two sets of surface points against each other: near, wide and gap (see the top of the file)."""
    pq, qp = cKDTree(q).query(p)[0] / height, cKDTree(p).query(q)[0] / height

    def share(tol):
        """Joins both ways round into one score, the harmonic mean, so neither missing nor extra surface hides."""
        a, b = (pq <= tol).mean(), (qp <= tol).mean()
        return round(float(2 * a * b / max(1e-9, a + b)), 4)

    return {'near': share(NEAR), 'wide': share(WIDE), 'gap': round(float(50 * (pq.mean() + qp.mean())), 3)}


def main():
    """Scores one rebuilt file against the finished one."""
    ap = argparse.ArgumentParser(description='Measure a rebuilt shape against the finished model in 3D (L1241).')
    ap.add_argument('rebuilt')
    ap.add_argument('finished')
    ap.add_argument('--height', type=float, default=1.75)
    o = ap.parse_args()
    points = []
    for path in (o.rebuilt, o.finished):
        v, f = read(path)
        points.append(seen(stand(v, o.height), f, o.height))
    print(json.dumps({'rebuilt': os.path.basename(o.rebuilt), **match(points[0], points[1], o.height)}))


if __name__ == '__main__':
    main()
