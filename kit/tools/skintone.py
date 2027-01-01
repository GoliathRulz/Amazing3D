"""tools/skintone.py - brings a built person's skin to the art's colour, measured on the cheeks (L1325).

    $BPY tools/skintone.py <painted.blend> <parts.json> <out_dir> [--neck <art> <art marks> <render> <render marks>]

painted.blend is tools/facemake.py's painted body; parts.json is tools/frontcheck.py's answer on a front render of it,
whose "skin_art" and "skin_model" are the cheeks' mean sRGB colours in the art and in the render. Both are read under
the render's own light, so the gain that turns the render's cheeks into the art's is the gain the skin itself needs:
each colour channel of the skin is multiplied, in linear light, by art over model (held between GAIN_LIMITS in one pass, and
refused past WRONG_LIMITS, so a shadow misread as skin cannot repaint a face). The skin material's flat colour and its painted picture both move, so
the painted face and the unpainted body stay one tone (12-27: a test person's cheeks read 164, 139, 130 against the art's 177,
134, 120, skin colour 0.859 at the realistic bar of 0.95). The lashes move too: their colour is drawn toward the skin
until their line is as dark as the art's (a test person's built lashes read 0.61 dark against the art's 0.37, heavy and black
where hers are pale and fine).
Flow: the gain from parts.json, the skin material's mix colour scaled, its painted picture scaled and saved beside the
new blend, the blend saved. Writes <out_dir>/painted.blend, <out_dir>/<picture>-toned.png, the build's controls.json,
face.json and joints.json, and <out_dir>/tone.json (the gain). Exit 0 when written, 2 on bad input or a gain past WRONG_LIMITS.
Works with: tools/frontcheck.py (the measure, before and after), tools/eyegaze.py and tools/headgrow.py (the same
blend and files), tools/facebake.py (the painted picture).
"""

import json
import os
import shutil
import sys

import bpy
import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from frontcheck import lab

BESIDE = ('controls.json', 'face.json', 'joints.json')
GAIN_LIMITS = (0.7, 1.4)
WRONG_LIMITS = (0.5, 2.0)
LASH_KEEP = (0.2, 1.0)


def linear(c):
    """sRGB 0..1 to linear light."""
    c = np.asarray(c, float)
    return np.where(c > 0.04045, ((c + 0.055) / 1.055) ** 2.4, c / 12.92)


def srgb(c):
    """Linear light to sRGB 0..1."""
    c = np.clip(np.asarray(c, float), 0, 1)
    return np.where(c > 0.0031308, 1.055 * c ** (1 / 2.4) - 0.055, 12.92 * c)


def lash_tone(P, skin_mat):
    """Lightens or darkens the lashes toward the skin so their line is as dark as the art's (parts.json "lash_art" and
    "lash_model", the line's darkness against the cheeks); returns the share kept of the lashes' difference from the
    skin, or None when there is nothing to do."""
    la, lm = P.get('lash_art'), P.get('lash_model')
    mat = bpy.data.materials.get('lashes')
    if la is None or lm is None or mat is None or not mat.node_tree or lm <= 0:
        return None
    keep = float(np.clip(la / lm, *LASH_KEEP))
    flat = next(
        (
            np.array(i.default_value[:3])
            for n in skin_mat.node_tree.nodes
            if n.type == 'MIX'
            for i in n.inputs
            if i.type == 'RGBA' and not i.is_linked
        ),
        None,
    )
    for n in mat.node_tree.nodes:
        if n.type == 'BSDF_PRINCIPLED' and flat is not None:
            c = n.inputs['Base Color']
            v = np.array(c.default_value[:3])
            c.default_value = [*(flat + (v - flat) * keep).tolist(), 1.0]
    return round(keep, 3)


NECK_DOWN, NECK_WIDE = (0.06, 0.115), 0.12
NECK_LIKE, NECK_SURE = 22.0, 0.6
NECK_SHARE = 0.23
NECK_LIGHT = 0.1


def neck_colour(pic, marks):
    """The neck's middle colour (sRGB 0..1) in a picture, or None where it is not skin (a collar, hair, a beard)."""
    a = np.asarray(Image.open(pic).convert('RGB')).astype(np.float32)
    M = np.array(json.load(open(marks, encoding='utf-8'))['pts'], float)[:, :2]
    down = M[152] - M[10]
    h = float(np.linalg.norm(down))
    mid = M[152] + down * np.mean(NECK_DOWN)
    r = (int(NECK_WIDE * h), int((NECK_DOWN[1] - NECK_DOWN[0]) / 2 * h))
    x, y = int(mid[0]), int(mid[1])
    q = a[max(y - r[1], 0) : y + r[1], max(x - r[0], 0) : x + r[0]]
    if q.shape[0] < r[1] or q.shape[1] < r[0]:
        return None
    c = np.concatenate([a[int(v) - 6 : int(v) + 6, int(u) - 6 : int(u) + 6].reshape(-1, 3) for u, v in M[[50, 280]]])
    ab = lambda z: np.array([lab(p)[1:] for p in z.reshape(-1, 3)[::7]])
    like = np.linalg.norm(ab(q) - np.median(ab(c), 0), axis=1) < NECK_LIKE
    if like.mean() < NECK_SURE:
        return None
    return np.median(q.reshape(-1, 3)[::7][like], 0) / 255


def neck_gain(gain, neck):
    """The flat colour's own gain: the neck's hue met, its light held near the cheeks' gain; the cheeks' gain when a neck
    cannot be read."""
    art, model = (neck_colour(*neck[:2]), neck_colour(*neck[2:])) if neck else (None, None)
    if art is None or model is None:
        return gain
    w = np.array([0.2126, 0.7152, 0.0722])
    g = np.clip(linear(art) / np.maximum(linear(model), 1e-4), *GAIN_LIMITS)
    light, own = float(gain @ w), float((linear(art) @ w) / max(linear(model) @ w, 1e-4))
    g = g / own * np.clip(own, light * (1 - NECK_LIGHT), light * (1 + NECK_LIGHT))
    g = gain * (g / gain) ** NECK_SHARE
    seen = (art * 255).round(), (model * 255).round(), g.round(3)
    print('skintone: neck art %s, render %s: the body toned by %s' % seen)
    return g


def tone_node(gain, n, out, flat=None):
    if n.type == 'MIX' and getattr(n, 'data_type', '') == 'RGBA':
        for i in n.inputs:
            if i.type == 'RGBA' and not i.is_linked:
                v = list(i.default_value)
                i.default_value = [*(np.array(v[:3]) * (gain if flat is None else flat)).tolist(), v[3]]
    if n.type == 'TEX_IMAGE' and n.image is not None and n.image.size[0] > 0:
        im = n.image
        px = np.empty(im.size[0] * im.size[1] * 4, np.float32)
        im.pixels.foreach_get(px)
        px = px.reshape(-1, 4)
        px[:, :3] = srgb(linear(px[:, :3]) * gain)
        name = os.path.splitext(os.path.basename(im.filepath or im.name))[0] + '-toned.png'
        new = bpy.data.images.new(name, im.size[0], im.size[1], alpha=True)
        new.pixels.foreach_set(px.ravel())
        new.filepath_raw = os.path.abspath(os.path.join(out, name))
        new.file_format = 'PNG'
        new.save()
        new.filepath = '//' + name
        n.image = new


def tone_skin(P, blend, out, neck=None):
    gain = linear(np.array(P['skin_art']) / 255) / np.maximum(linear(np.array(P['skin_model']) / 255), 1e-4)
    if (gain < WRONG_LIMITS[0]).any() or (gain > WRONG_LIMITS[1]).any():
        print('skintone: gain %s is outside %s: a wrong measure, not a skin to tone' % (gain.round(3), WRONG_LIMITS))
        return 2
    if (gain < GAIN_LIMITS[0]).any() or (gain > GAIN_LIMITS[1]).any():
        print('skintone: gain %s held to %s for this pass' % (gain.round(3), GAIN_LIMITS))
        gain = np.clip(gain, *GAIN_LIMITS)
    bpy.ops.wm.open_mainfile(filepath=os.path.abspath(blend))
    bpy.ops.file.make_paths_absolute()
    mat = bpy.data.materials.get('skin')
    if mat is None or not mat.use_nodes:
        print('skintone: no skin material with nodes in %s' % blend)
        return 2
    os.makedirs(out, exist_ok=True)
    flat = neck_gain(gain, neck)
    for n in mat.node_tree.nodes:
        tone_node(gain, n, out, flat)
    lashes = lash_tone(P, mat)
    for f in BESIDE:
        src = os.path.join(os.path.dirname(blend), f)
        if os.path.exists(src):
            shutil.copy(src, os.path.join(out, f))
    for im_ in bpy.data.images:
        if im_.source == 'FILE' and not im_.packed_file and os.path.exists(bpy.path.abspath(im_.filepath)):
            im_.pack()
    bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(os.path.join(out, 'painted.blend')), relative_remap=False)
    with open(os.path.join(out, 'tone.json'), 'w', encoding='utf-8') as fo:
        json.dump({'gain': gain.round(4).tolist(), 'lashes': lashes}, fo, indent=1)
    print('skintone: skin toned by %s (linear red, green, blue); lashes %s' % (gain.round(3).tolist(), lashes))
    return 0


def main(argv):
    """Reads the gain, tones the skin and saves the blend beside the build's files."""
    if len(argv) < 3 or not all(os.path.exists(f) for f in argv[:2]):
        print(__doc__)
        return 2
    blend, parts, out = argv[:3]
    P = json.load(open(parts))
    if 'skin_art' not in P or 'skin_model' not in P:
        print('skintone: %s has no skin_art and skin_model (tools/frontcheck.py writes them)' % parts)
        return 2
    return tone_skin(P, blend, out, argv[argv.index('--neck') + 1 :][:4] if '--neck' in argv else None)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
