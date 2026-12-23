"""compare.py - lay a built character over its painted views, for the eye check.

    python compare.py <character.blend> <out.jpg> <view.png>:<turn> [<view.png>:<turn> ...]

Part of the Character Rig Kit. Runs in a Python with bpy (or `blender -b -P compare.py -- ...`). For each painted view it
renders the model from that view's angle (`turn` degrees round the character: 0 front, 90 its left side, 180 back) with an
orthographic camera on a clear background, scales it to the view's height with the feet on the same row, and writes one
row of four panels: the painting, the render, the two blended half and half, and the render's outline drawn on the
painting. Under each row the outline overlap (intersection over union, 1.0 is a perfect match) is printed and written to
<out>.txt. This is the check every pass is shown with: a model is judged against its paintings, never alone."""

import os
import sys
import math
import bpy
from mathutils import Vector
from PIL import Image, ImageFilter
import numpy as np


def render(turn, path):
    sc = bpy.context.scene
    cam = sc.camera or bpy.data.objects.new('cmpcam', bpy.data.cameras.new('cmpcam'))
    if cam.name not in sc.collection.objects:
        sc.collection.objects.link(cam)
    sc.camera = cam
    if not any(o.type == 'LIGHT' for o in sc.objects):
        for rot, en in (((0.9, 0, -0.5), 3.0), ((1.2, 0, 2.6), 1.5)):
            l = bpy.data.objects.new('cmplight', bpy.data.lights.new('cmplight', 'SUN'))
            l.data.energy = en
            l.rotation_euler = rot
            sc.collection.objects.link(l)
    pts = [o.matrix_world @ Vector(c) for o in sc.objects if o.type == 'MESH' and o.visible_get() for c in o.bound_box]
    lo = Vector([min(p[i] for p in pts) for i in range(3)])
    hi = Vector([max(p[i] for p in pts) for i in range(3)])
    t = math.radians(turn)
    d = Vector((math.sin(t), -math.cos(t), 0))
    cam.data.type = 'ORTHO'
    cam.data.ortho_scale = (hi.z - lo.z) * 1.08
    cam.data.clip_end = 50
    cam.location = (lo + hi) / 2 + d * 6
    cam.rotation_euler = (-d).to_track_quat('-Z', 'Y').to_euler()
    sc.render.engine = 'CYCLES'
    sc.cycles.samples = 32
    sc.render.resolution_x = sc.render.resolution_y = 800
    sc.render.film_transparent = True
    sc.render.filepath = path
    bpy.ops.render.render(write_still=True)


def panels(paint, rend):
    P = Image.open(paint).convert('RGBA')
    R = Image.open(rend).convert('RGBA')
    pa = P.split()[3]
    pb = pa.point(lambda v: 255 if v > 128 else 0).getbbox()
    rb = R.split()[3].point(lambda v: 255 if v > 30 else 0).getbbox()
    k = (pb[3] - pb[1]) / (rb[3] - rb[1])
    R2 = R.crop(rb).resize((max(1, int((rb[2] - rb[0]) * k)), pb[3] - pb[1]))
    canvas = Image.new('RGBA', P.size, (0, 0, 0, 0))
    cx = (pb[0] + pb[2]) // 2
    canvas.paste(R2, (cx - R2.width // 2, pb[1]), R2)
    a = np.asarray(pa) > 128
    b = np.asarray(canvas.split()[3]) > 128
    iou = (a & b).sum() / max(1, (a | b).sum())
    bg = Image.new('RGBA', P.size, (40, 40, 46, 255))
    left = Image.alpha_composite(bg, P)
    right = Image.alpha_composite(bg, canvas)
    mix = Image.blend(left, right, 0.5)
    edge = canvas.split()[3].filter(ImageFilter.FIND_EDGES).point(lambda v: 255 if v > 60 else 0)
    ol = left.copy()
    ol.paste((0, 255, 255, 255), (0, 0), edge)
    row = Image.new('RGB', (P.width * 4, P.height))
    for i, x in enumerate((left, right, mix, ol)):
        row.paste(x.convert('RGB'), (i * P.width, 0))
    return row.resize((int(row.width * 600 / row.height), 600)), iou


def main():
    a = sys.argv[sys.argv.index('--') + 1 :] if '--' in sys.argv else sys.argv[1:]
    if len(a) < 3:
        print(__doc__)
        sys.exit(2)
    blend, out, views = a[0], a[1], a[2:]
    bpy.ops.wm.open_mainfile(filepath=os.path.abspath(blend))
    rows, notes = [], []
    for v in views:
        src, turn = v.rsplit(':', 1)
        tmp = os.path.abspath(out) + f'.{turn}.png'
        render(float(turn), tmp)
        row, iou = panels(src, tmp)
        os.remove(tmp)
        rows.append(row)
        notes.append(f'{os.path.basename(src)} at {turn} degrees: outline overlap {iou:.3f}')
    W = max(r.width for r in rows)
    sheet = Image.new('RGB', (W, 600 * len(rows)), (40, 40, 46))
    for i, r in enumerate(rows):
        sheet.paste(r, (0, 600 * i))
    sheet.save(out, quality=86)
    open(out + '.txt', 'w').write('\n'.join(notes) + '\n')
    print('\n'.join(notes))


main()
