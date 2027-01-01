"""tools/eyetone.py - brings a built person's rendered eyes to the art's colour (L1488): the painted eye texture is
scaled, in linear light and channel by channel, by the art's colour over the render's, the iris's sides, its lower
half and the white each on their own.

    $BPY tools/eyetone.py <painted.blend> <parts.json> <eyes.png> <out_dir>

parts.json is tools/frontcheck.py's answer on a front render of the blend; its "eye_art" and "eye_model" are
tools/eyecolour.py's readings of the art and the render. eyes.png is tools/irispaint.py's texture as painted (the gain
always goes on it, never on an earlier toning), its catchlight map (eyes-glint.png) beside it. skintone.py brings the
skin to the art but no step did the eyes: the render's light made one lady's light grey-green irises read .72 as
light as the art's, dull and grey, and another's whites grey-green where the art's are pink.
Flow: the gains (any earlier pass's, from eyetone.json beside the blend, times art over render, held to GAIN_LIMITS);
the texture's irises (tools/irispaint.py STOCK) take the sides' gain blended into the lower half's by how far below
the centre a pixel lies, fading into the white's gain past the limbus; the catchlight kept as painted; the eye
materials' iris picture replaced. Writes <out_dir>/painted.blend, eyes-toned.png, eyetone.json and the build's
files beside them. Exit 0 when written, 2 on bad input.
Works with: tools/frontcheck.py and tools/eyecolour.py (the measure), tools/irispaint.py (the texture),
tools/skintone.py (the skin's toning, the same idea), tools/facemake.py (step_tone).
"""

import json
import os
import shutil
import sys

import bpy
import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from irispaint import GLINT_FILE, STOCK
from skintone import BESIDE, linear, srgb

GAIN_LIMITS = (0.5, 2.5)
IRIS_FADE = (-2.0, 8.0)
KEEP_CORNER = 850
TONE_FILE = 'eyetone.json'
TONED = 'eyes-toned.png'


def gains(P, before):
    """Each part's gain: the earlier pass's times the art's linear colour over the render's, held to GAIN_LIMITS."""
    art, model = P['eye_art'], P['eye_model']
    out = {}
    for k in art:
        g = np.array(before.get(k, (1.0, 1.0, 1.0))) * linear(np.array(art[k]) / 255)
        out[k] = np.clip(g / np.maximum(linear(np.array(model[k]) / 255), 1e-4), *GAIN_LIMITS)
    return out


def toned(T0, glint, G):
    """The painted texture T0 (RGBA 0..255) scaled by the gains G part by part, the catchlight left as painted."""
    n = T0.shape[0]
    ys, xs = np.mgrid[:n, :n]
    scale = np.ones((n, n, 3)) * G.get('white', 1.0)
    keep = (xs > KEEP_CORNER) & (ys > KEEP_CORNER)
    scale[keep] = 1.0
    for cx, cy in STOCK['centres']:
        d = np.hypot(xs - cx, ys - cy)
        below = np.clip((ys - cy) / np.maximum(d, 1), 0, 1)[..., None]
        iris = G['side'] * (1 - below) + G.get('low', G['side']) * below
        a = np.clip((STOCK['limbus'] + IRIS_FADE[1] - d) / (IRIS_FADE[1] - IRIS_FADE[0]), 0, 1)[..., None]
        scale = scale * (1 - a) + iris * a
    T = T0.copy()
    new = 255 * srgb(linear(T0[..., :3] / 255) * scale)
    g = glint[..., None]
    T[..., :3] = np.clip(new * (1 - g) + T0[..., :3] * g, 0, 255)
    return T


def keep_pictures():
    """Every picture the head reads put inside the blend (L1492): the skin step leaves its toned face picture beside
    its blend, and the toned folder this one replaces was deleted with it, so the gate could not render."""
    for im in bpy.data.images:
        if not im.packed_file and im.filepath and os.path.exists(bpy.path.abspath(im.filepath)):
            im.pack()


def swap(path):
    """Every eye material's iris picture (not its catchlight's) replaced by the picture at path; how many."""
    k = 0
    for m in bpy.data.materials:
        if m.name.startswith('eyes') and m.node_tree:
            for nd in m.node_tree.nodes:
                if nd.type == 'TEX_IMAGE' and nd.image and 'glint' not in nd.image.name.lower():
                    space = nd.image.colorspace_settings.name
                    nd.image = bpy.data.images.load(path)
                    nd.image.colorspace_settings.name = space
                    nd.image.pack()
                    k += 1
    return k


def main(argv):
    """Reads the readings, tones the texture and saves the blend beside the build's files."""
    if len(argv) < 4 or not all(os.path.exists(f) for f in argv[:3]):
        print(__doc__)
        return 2
    blend, parts, eyes, out = argv[:4]
    P = json.load(open(parts))
    if not P.get('eye_art') or not P.get('eye_model') or 'side' not in P['eye_art']:
        print('eyetone: %s has no eye_art and eye_model (tools/frontcheck.py writes them)' % parts)
        return 2
    prior = os.path.join(os.path.dirname(blend), TONE_FILE)
    before = json.load(open(prior))['gain'] if os.path.exists(prior) else {}
    G = gains(P, before)
    T0 = np.asarray(Image.open(eyes).convert('RGBA')).astype(float)
    gpath = os.path.splitext(eyes)[0] + GLINT_FILE
    glint = np.asarray(Image.open(gpath).convert('L')).astype(float) / 255 if os.path.exists(gpath) else 0 * T0[..., 0]
    os.makedirs(out, exist_ok=True)
    path = os.path.abspath(os.path.join(out, TONED))
    Image.fromarray(toned(T0, glint, G).astype(np.uint8), 'RGBA').save(path)
    bpy.ops.wm.open_mainfile(filepath=os.path.abspath(blend))
    keep_pictures()
    k = swap(path)
    for f in BESIDE:
        src = os.path.join(os.path.dirname(blend), f)
        if os.path.exists(src):
            shutil.copy(src, os.path.join(out, f))
    bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(os.path.join(out, 'painted.blend')), relative_remap=False)
    with open(os.path.join(out, TONE_FILE), 'w', encoding='utf-8') as fo:
        json.dump({'gain': {q: v.round(4).tolist() for q, v in G.items()}, 'pictures': k}, fo, indent=1)
    print('eyetone: %d pictures; gains %s' % (k, {q: v.round(3).tolist() for q, v in G.items()}))
    return 0 if k else 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
