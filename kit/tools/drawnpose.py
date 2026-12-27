"""A drawing that shows a character in another pose is scored in that pose (L1330).

A side sheet often shows a flier banking or an animal mid-step, turned a little to the viewer. Held against the standing
model, its outline score says nothing about the shape: a bee scored 0.40 that way and 0.81 in the drawn pose. This tool
turns the model's own joints and the camera until its outline meets the drawing, and writes that pose as a file of its
own for tools/layover.py to score. Points, weights and paint are never touched, and the shipped file stays as it is.

    python tools/drawnpose.py <model.glb> <out.glb> --art side.png --joints joints.json [--rounds 2] [--search small.glb]
    python tools/drawnpose.py --self-test

joints.json: {"yaw": [90, 35], "pitch": 15, "roll": 15, "turn": {"head": [40, 30, 20], "leg1_1": [30, 0, 10]},
              "each": ["leg1_1"], "start": {"cam:yaw": -20}}
  yaw: the view the drawing is meant to be, and how far it may really be off; pitch and roll likewise, all degrees
  turn: the most each joint may turn about x, y and z; a name matches every joint that starts with it, and a left and a
  right one turn as mirror images unless the name is in "each"
A model needs limits a body can hold: a wide limit lets a wrong shape hide behind a strange pose, so a joint may turn 60
degrees at most, a wing 110 and the camera 45, and the printed turns are read before the score is believed.

Flow: read the model (or a lighter one of the same joints, --search), search camera and joints for the best outline,
write the posed file, print the turns.
Works with: flatfit.py (outline and search), layover.py (the score itself)."""

import argparse
import hashlib
import json
import struct
import sys

import numpy as np
from flatfit import Drawing, outline, read_skin, search
from glbio import GLB
from scipy.spatial.transform import Rotation

MOST_JOINT, MOST_WING, MOST_VIEW = 60, 110, 45


def free_turns(cfg):
    """List what may turn as (name, axis, most degrees): the camera's three first, then the joints."""
    free = [('cam', 'yaw', cfg['yaw'][1]), ('cam', 'pitch', cfg.get('pitch', 0)), ('cam', 'roll', cfg.get('roll', 0))]
    if max(f[2] for f in free) > MOST_VIEW:
        sys.exit('drawnpose: the camera may turn %d degrees at most' % MOST_VIEW)
    for key, most in cfg['turn'].items():
        limit = MOST_WING if 'wing' in key else MOST_JOINT
        if max(most) > limit:
            sys.exit('drawnpose: %s may turn %d degrees at most' % (key, limit))
        for side in ('.L', '.R') if key in cfg.get('each', []) else ('',):
            free += [(key + side, axis, m) for axis, m in enumerate(most) if m]
    return free


def joint_turns(names, free, x):
    """Each joint's own rotation for the values x, in degrees."""
    e = np.zeros((len(names), 3))
    for (key, axis, _), v in zip(free[3:], x[3:]):
        base, side = (key[:-2], key[-2:]) if key.endswith(('.L', '.R')) else (key, '')
        for k, n in enumerate(names):
            if n.startswith(base) and n.endswith(side):
                e[k, axis] += v * (-1 if n.endswith('.R') and axis and not side else 1)
    return Rotation.from_euler('xyz', e, degrees=True)


def camera(yaw, x):
    """The turn that brings the drawing's own view to face the reader."""
    return Rotation.from_euler('zxy', [x[2], x[1], -(yaw + x[0])], degrees=True).as_matrix()


def order(parent):
    """Joint numbers with every parent before its children."""
    out = []
    while len(out) < len(parent):
        out += [k for k in range(len(parent)) if k not in out and (parent[k] < 0 or parent[k] in out)]
    return out


def posed(points, weights, parent, place, turns):
    """The points with every joint turned about its own place, children carried along."""
    r, whole = turns.as_matrix(), {}
    out = np.zeros_like(points)
    for k in order(parent):
        a = np.eye(4)
        a[:3, :3], a[:3, 3] = r[k], place[k] - (place[parent[k]] if parent[k] >= 0 else 0)
        whole[k] = whole[parent[k]] @ a if parent[k] >= 0 else a
        q = weights[:, k] > 0
        if q.any():
            out[q] += weights[q, k][:, None] * ((points[q] - place[k]) @ whole[k][:3, :3].T + whole[k][:3, 3])
    return out


def fit(model, art, cfg, rounds):
    """Search for the pose; returns the free turns, their values, and the outline score before and after."""
    names, parent, place, points, weights, faces = read_skin(model)
    free, d = free_turns(cfg), Drawing(art)
    most = np.array([max(f[2], 1e-9) for f in free], float)

    def shape(x):
        """Outline of the model posed with these turns, seen by the camera."""
        q = posed(points, weights, parent, place, joint_turns(names, free, x)) @ camera(cfg['yaw'][0], x).T
        return outline(q[:, 0], q[:, 1], faces, d.width)

    def cost(u, soft):
        """Lower is better: poor fit, poor cover and large turns all cost."""
        m = shape(u * most)
        return -d.score(m, soft) - 0.5 * d.cover(m) + 0.04 * (u[3:] ** 2).mean()

    first = np.array([cfg.get('start', {}).get('%s:%s' % f[:2], 0) for f in free]) / most
    best = None
    for go in range(rounds):
        begin = np.clip(first[:3] + (np.random.default_rng(go).uniform(-0.6, 0.6, 3) if go else 0), -1, 1)
        eye = search(lambda u: cost(np.r_[u, first[3:]], 2.5), begin, 0.3, 25, go + 1)
        got = (0, np.r_[eye[1], first[3:]])
        for soft, step, tries in ((2.5, 0.2, 50), (0.9, 0.12, 80), (0.4, 0.06, 90)):
            got = search(lambda u: cost(u, soft), got[1], step, tries, 11 * go + 1)
        best = got if best is None or got[0] < best[0] else best
        print('drawnpose: round %d of %d, outline %.3f' % (go + 1, rounds, d.score(shape(got[1] * most))), flush=True)
    x = best[1] * most
    return names, free, x, d.score(shape(0 * x)), d.score(shape(x)), d.picture(shape(x))


def write(model, out, names, yaw, free, x):
    """Write the model in the found pose, its moves taken out, turned so that layover.py's plain view is the drawing's."""
    g = GLB(model)
    turns = joint_turns(names, free, x).as_quat()
    ids = g.J['skins'][0]['joints']
    if [g.J['nodes'][n].get('name', '') for n in ids] != names:
        sys.exit('drawnpose: the searched file and the model do not have the same joints')
    for n, q in zip(ids, turns):
        if any(k in g.J['nodes'][n] for k in ('rotation', 'matrix', 'scale')):
            sys.exit('drawnpose: joint %s already carries a turn or a scale at rest' % g.J['nodes'][n].get('name'))
        g.J['nodes'][n]['rotation'] = q.tolist()
    g.J.pop('animations', None)
    with open(model, 'rb') as f:
        g.J['asset'].setdefault('extras', {})['posed_from'] = hashlib.sha256(f.read()).hexdigest()
    back = Rotation.from_euler('y', yaw, degrees=True).as_matrix() @ camera(yaw, x)
    scene = g.J['scenes'][g.J.get('scene', 0)]
    g.J['nodes'].append(
        {'name': 'drawn_pose', 'children': scene['nodes'], 'rotation': Rotation.from_matrix(back).as_quat().tolist()}
    )
    scene['nodes'] = [len(g.J['nodes']) - 1]
    j = json.dumps(g.J, separators=(',', ':')).encode()
    j += b' ' * (-len(j) % 4)
    b = bytes(g.BIN) + b'\0' * (-len(g.BIN) % 4)
    with open(out, 'wb') as f:
        f.write(struct.pack('<4sII', b'glTF', 2, 28 + len(j) + len(b)))
        f.write(struct.pack('<I4s', len(j), b'JSON') + j + struct.pack('<I4s', len(b), b'BIN\0') + b)


def self_test():
    """A two-boned bar drawn bent must be found bent; a limit past what a body holds is refused."""
    import os
    import tempfile

    from PIL import Image, ImageDraw

    place, parent = np.array([[0, 0, 0], [0, 0.5, 0.0]]), [-1, 0]
    grid = [(x, y, z) for y in np.linspace(0, 1, 21) for x in (-0.05, 0.05) for z in (-0.05, 0.05)]
    points = np.array(grid, float)
    w = np.clip((points[:, 1] - 0.45) / 0.1, 0, 1)
    weights = np.c_[1 - w, w]
    bent = posed(points, weights, parent, place, Rotation.from_euler('xyz', [[0, 0, 0], [40, 0, 0]], degrees=True))
    if not (bent[-1, 2] > 0.25 and np.allclose(bent[:8], points[:8])):
        sys.exit('drawnpose self-test: a turned joint does not carry its points')
    view = bent @ camera(90, [0, 0, 0]).T
    if abs(view[-1, 0]) < 0.25:
        sys.exit('drawnpose self-test: the side view does not show a forward bend')
    try:
        free_turns({'yaw': [90, 10], 'turn': {'arm': [120, 0, 0]}})
        sys.exit('drawnpose self-test: a 120 degree joint was let through')
    except SystemExit as e:
        if '120' in str(e) and 'let through' in str(e):
            raise
    with tempfile.TemporaryDirectory() as t:
        im = Image.new('RGBA', (200, 400))
        ImageDraw.Draw(im).rectangle([60, 20, 140, 380], fill=(9, 9, 9, 255))
        im.save(os.path.join(t, 'bar.png'))
        d = Drawing(os.path.join(t, 'bar.png'))
        if d.score(d.shape) < 0.999 or d.score(np.roll(d.shape, 21, 1)) < 0.9:
            sys.exit('drawnpose self-test: a drawing does not match itself')
    best = search(lambda u: float(((u - [0.4, -0.3]) ** 2).sum()), np.zeros(2), 0.3, 60, 1)
    if np.abs(best[1] - [0.4, -0.3]).max() > 0.02:
        sys.exit('drawnpose self-test: the search does not find a plain low point')
    print('drawnpose: self-test ok')


def main():
    """Read the command line, find the pose, write it and say what was turned."""
    if '--self-test' in sys.argv:
        return self_test()
    ap = argparse.ArgumentParser()
    ap.add_argument('model')
    ap.add_argument('out')
    ap.add_argument('--art', required=True)
    ap.add_argument('--joints', required=True)
    ap.add_argument('--rounds', type=int, default=2)
    ap.add_argument('--search', help='a lighter version with the same joints to search on')
    ap.add_argument('--png')
    a = ap.parse_args()
    cfg = json.load(open(a.joints))
    names, free, x, was, now, pic = fit(a.search or a.model, a.art, cfg, a.rounds)
    write(a.model, a.out, names, cfg['yaw'][0], free, x)
    if a.png:
        pic.save(a.png)
    print(
        'drawnpose: outline %.3f as it stands, %.3f in the drawn pose (tools/layover.py has the last word)' % (was, now)
    )
    print(
        'turned: '
        + ', '.join('%s %s %+.0f' % (n, 'xyz'[k] if isinstance(k, int) else k, v) for (n, k, _), v in zip(free, x))
    )


if __name__ == '__main__':
    main()
