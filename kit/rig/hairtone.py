"""rig/hairtone.py - brings a person's hair to the art's colour (L1416): its picture's colour multiplied, channel by
channel, by the art hair's median over the render hair's (tools/hairlike.py measures both from the front, the hair
on). A copper head of hair rendered brown (colour 0.60): the spec's colour is the art's, but the strands' own shade and
the light take it darker. Run inside Blender's Python (bpy).

    python3 rig/hairtone.py -- <painted.blend> <hair.json> <out.blend>

hair.json is tools/hairlike.py's answer, with "colour_art" and "colour_render" (sRGB medians). Flow: the gain per
channel is their ratio within GAIN; every TEX_IMAGE picture of the "hair" material is multiplied by it (clipped to 1,
its alpha kept) and packed in; the blend is saved as out.blend. A blend with no hair material is saved unchanged.

Works with: tools/hairlike.py, tools/facemake.py (the hair step), rig/human.py (builds the hair).
"""

import json
import sys

import bpy
import numpy as np

GAIN = (0.5, 2.5)

a = sys.argv[sys.argv.index('--') + 1 :]
blend, measure, out = a[:3]
bpy.ops.wm.open_mainfile(filepath=blend)
m = json.load(open(measure))


def lin(c):
    """sRGB 0..1 to linear light."""
    c = np.asarray(c, np.float64)
    return np.where(c > 0.04045, ((c + 0.055) / 1.055) ** 2.4, c / 12.92)


def srgb(c):
    """Linear light to sRGB 0..1."""
    c = np.clip(c, 0, 1)
    return np.where(c > 0.0031308, 1.055 * c ** (1 / 2.4) - 0.055, 12.92 * c)


art, ren = np.asarray(m['colour_art']) / 255, np.asarray(m['colour_render']) / 255
gain = np.clip(lin(art) / np.maximum(lin(ren), 1e-4), *GAIN)
done = 0
for mat in bpy.data.materials:
    if mat.name.split('.')[0] != 'hair' or not mat.node_tree:
        continue
    for n in mat.node_tree.nodes:
        if n.type == 'TEX_IMAGE' and n.image:
            px = np.empty(len(n.image.pixels), np.float32)
            n.image.pixels.foreach_get(px)
            px = px.reshape(-1, 4)
            px[:, :3] = srgb(lin(px[:, :3]) * gain)
            n.image.pixels.foreach_set(px.ravel())
            n.image.pack()
            done += 1
print('hairtone: gain %s on %d hair pictures' % (np.round(gain, 3).tolist(), done))
bpy.ops.wm.save_as_mainfile(filepath=out)
