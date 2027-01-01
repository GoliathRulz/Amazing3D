"""rig/frontfit.py - the face's widths brought to the art's from the front, as a shape key, and the mouth's corners
sealed (L1526). Run inside Blender's Python (bpy).

    python3 rig/frontfit.py -- <painted.blend> <values.json> <art marks> <render marks> <fit.json> <out_dir>

The tune's dials draw a face's widths only as far as MakeHuman's targets reach: one lady's nose rendered 9% wider than
her art and her jaw 4%. Each face point's distance from the face's middle line is read in the art and in a front render
of the head (both levelled on the outer eye corners and measured in eye spans, the middle line fitted through the
nose, lips and chin points); the share the render is off is asked of the skin there, both sides alike, spread smoothly
over the skin and eased off round the eyes (the lid fit and the gaze set them) and the brow bone's outer corner (moved
out, it stood past the art at three quarters). The move goes into the shape key WIDTH_KEY; the lashes and brows ride
with the skin. With a mouthClose shape, its corner move less the corner's own goes into SEAL_KEY: put on a little, the
lips' dark corners close without the corner points moving and nothing past SEAL_REACH from the mouth moves.
Flow: open the blend; the shape values on; read both faces' points; ask, spread and ease the widths; write the keys;
save out_dir/painted.blend with the build's files beside it.
Exit 0 when written, 2 on bad input.
Works with: tools/facewidth.py (measures, calls this and keeps the result only when the front is better),
tools/facemake.py (step_match), rig/lidclear.py (evaluated, key_co, set_values), rig/eyedome.py (spread).
"""

import json
import os
import shutil
import sys

import bpy
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from eyedome import spread
from lidclear import evaluated, key_co, set_values

WIDTH_KEY = 'frontfit'
SEAL_KEY = 'cornerseal'
SKIN = 'body'
RIDERS = ('lashes', 'brows', 'eyebrows')
POINTS = 468
MIDDLE = (10, 151, 9, 8, 168, 6, 195, 5, 4, 1, 2, 0, 13, 14, 17, 152)
EYES = (
    (33, 7, 163, 144, 145, 153, 154, 155, 133, 173, 157, 158, 159, 160, 161, 246),
    (263, 249, 390, 373, 374, 380, 381, 382, 362, 398, 384, 385, 386, 387, 388, 466),
)
BROW_CORNERS = ((63, 70, 156, 143), (293, 300, 383, 372))
MIDDLE_NEAR = (0.13, 0.05)
ASK_MOST = 0.2
SPREAD_SCALE = np.array([1.0, 0.35, 1.0])
SPREAD_SIGMA = 0.009
SPREAD_DAMP = 0.15
HEAD_DOWN = 0.06
EYE_EASE = (0.017, 0.012)
BROW_EASE = (0.0105, 0.0195)
EYE_DEPTH = 0.5
LINE_STEPS = 8
SEAL_HOLD = 0.010
SEAL_REACH = (0.010, 0.012)
SEAL_SIDES = (0.55, 0.35)
MOUTH_CORNERS = (61, 291)
CHIN = 152
CHUNK = 2000


def smooth(t):
    """A 0 to 1 share eased at both ends."""
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3 - 2 * t)


def levelled(pts):
    """Face points levelled on the outer eye corners, centred between them, in eye spans, with the middle line fitted
    through MIDDLE taken off across."""
    a, b = pts[33], pts[263]
    t = np.arctan2(b[1] - a[1], b[0] - a[0])
    turn = np.array([[np.cos(t), np.sin(t)], [-np.sin(t), np.cos(t)]])
    q = (pts - (a + b) / 2) @ turn.T / np.hypot(*(b - a))
    line = np.polyfit(q[list(MIDDLE), 1], q[list(MIDDLE), 0], 1)
    q[:, 0] -= np.polyval(line, q[:, 1])
    return q


def marks(path):
    """A picture's face points, x and y."""
    with open(path, encoding='utf-8') as fi:
        return np.array(json.load(fi)['pts'], float)[:POINTS, :2]


def asked(art, model, pts):
    """Each face point's share of its width to move, both sides alike (mirror points averaged), and which points are
    asked at all (every eye point, asked for none)."""
    mirror = np.array(
        [np.argmin(np.hypot(pts[:, 0] + p[0], np.hypot(pts[:, 1] - p[1], pts[:, 2] - p[2]))) for p in pts]
    )
    use = (np.abs(model[:, 0]) > MIDDLE_NEAR[0]) & (np.abs(art[:, 0]) > MIDDLE_NEAR[1])
    share = np.where(use, np.abs(art[:, 0]) / np.maximum(np.abs(model[:, 0]), MIDDLE_NEAR[1]) - 1, 0)
    use &= use[mirror]
    share = np.clip((share + share[mirror]) / 2, -ASK_MOST, ASK_MOST)
    eyes = [i for ring in EYES for i in ring]
    share[eyes] = 0
    use[eyes] = True
    return share, use


def spread_share(skin, pts, share, use):
    """Each skin point's share of its width to move: the asked points' shares by nearness."""
    at, want = pts[use] * SPREAD_SCALE, share[use]
    out = np.zeros(len(skin))
    for i in range(0, len(skin), CHUNK):
        d = (((skin[i : i + CHUNK] * SPREAD_SCALE)[:, None] - at[None]) ** 2).sum(2)
        wt = np.exp(-d / (2 * SPREAD_SIGMA**2))
        out[i : i + CHUNK] = (wt @ want) / (wt.sum(1) + SPREAD_DAMP)
    return out


def line_distance(skin, line):
    """Each skin point's distance to a line of points."""
    seg = [line[a] + (line[a + 1] - line[a]) * t for a in range(len(line) - 1) for t in np.linspace(0, 1, LINE_STEPS)]
    return np.min([np.linalg.norm(skin - p, axis=1) for p in seg], 0)


def eased(skin, pts, share):
    """The share eased off round each eye and the brow bone's outer corners, and under the head."""
    eye_mid = [pts[list(ring)].mean(0) for ring in EYES]
    d_eye = np.min(
        [np.hypot(np.hypot(skin[:, 0] - c[0], skin[:, 2] - c[2]), EYE_DEPTH * (skin[:, 1] - c[1])) for c in eye_mid], 0
    )
    d_brow = np.min([line_distance(skin, pts[list(c)]) for c in BROW_CORNERS], 0)
    head = skin[:, 2] > pts[CHIN][2] - HEAD_DOWN
    eye = np.clip((d_eye - EYE_EASE[0]) / EYE_EASE[1], 0, 1)
    return share * eye * smooth((d_brow - BROW_EASE[0]) / BROW_EASE[1]) * head


def add_key(o, name, move):
    """A shape key of name on o: its basis plus move, put on at 0 (the pose sets its value)."""
    keys = o.data.shape_keys.key_blocks
    if name in keys:
        o.shape_key_remove(keys[name])
    n = len(o.data.vertices)
    k = o.shape_key_add(name=name, from_mix=False)
    k.data.foreach_set('co', (key_co(keys[0], n) + move).ravel())
    k.value = 0.0


def seal(o, idx):
    """The mouth corners' seal (SEAL_KEY): mouthClose's move, less each corner's own move near it, only round the
    mouth's corners. False when the skin has no mouthClose."""
    keys = o.data.shape_keys.key_blocks
    if 'mouthClose' not in keys:
        return False
    n = len(o.data.vertices)
    base = key_co(keys[0], n)
    p, q = base[idx[MOUTH_CORNERS[0]]], base[idx[MOUTH_CORNERS[1]]]
    mid, half = (p[0] + q[0]) / 2, abs(q[0] - p[0]) / 2
    move = key_co(keys['mouthClose'], n) - base
    near = base[:, 0] > mid
    left, right = (
        (idx[MOUTH_CORNERS[0]], idx[MOUTH_CORNERS[1]]) if p[0] > mid else (idx[MOUTH_CORNERS[1]], idx[MOUTH_CORNERS[0]])
    )
    own = np.where(near[:, None], move[left], move[right])
    corner = np.where(near[:, None], base[left], base[right])
    move = move - own * np.exp(-((np.linalg.norm(base - corner, axis=1) / SEAL_HOLD) ** 2))[:, None]
    off = np.hypot(np.maximum(np.abs(base[:, 0] - mid) - half, 0), base[:, 2] - (p[2] + q[2]) / 2)
    move *= (1 - smooth((off - SEAL_REACH[0]) / SEAL_REACH[1]))[:, None]
    move *= smooth((np.abs(base[:, 0] - mid) / half - SEAL_SIDES[0]) / SEAL_SIDES[1])[:, None]
    add_key(o, SEAL_KEY, move)
    return True


def save(blend, out):
    """The blend saved in out with the build's files beside it."""
    os.makedirs(out, exist_ok=True)
    here = os.path.dirname(os.path.abspath(blend))
    for f in os.listdir(here):
        if f.endswith('.json'):
            shutil.copy(os.path.join(here, f), out)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(os.path.join(out, 'painted.blend')), relative_remap=False)


def main(argv):
    """Writes the width key and the seal; exit 0 when saved, 2 on bad input."""
    if len(argv) < 6:
        print(__doc__)
        return 2
    blend, values, art_marks, render_marks, fit, out = argv[:6]
    bpy.ops.wm.open_mainfile(filepath=os.path.abspath(blend))
    skin = bpy.data.objects.get(SKIN)
    if skin is None or not skin.data.shape_keys:
        print('frontfit: no %s with shape keys in %s' % (SKIN, blend))
        return 2
    with open(values, encoding='utf-8') as fi:
        set_values(json.load(fi))
    with open(fit, encoding='utf-8') as fi:
        idx = np.array(json.load(fi)['idx'])[:POINTS]
    S = evaluated(skin)
    pts = S[idx]
    share, use = asked(levelled(marks(art_marks)), levelled(marks(render_marks)), pts)
    f = eased(S, pts, spread_share(S, pts, share, use))
    move = np.zeros_like(S)
    move[:, 0] = S[:, 0] * f
    add_key(skin, WIDTH_KEY, move)
    for o in bpy.data.objects:
        if o.type == 'MESH' and o.name in RIDERS and o.data.shape_keys:
            add_key(o, WIDTH_KEY, spread(evaluated(o), S, move))
    sealed = seal(skin, idx)
    print(
        'frontfit: widths moved up to %.1f mm, corners %s' % (1000 * np.abs(move).max(), 'sealed' if sealed else 'left')
    )
    save(blend, out)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[sys.argv.index('--') + 1 :] if '--' in sys.argv else []))
