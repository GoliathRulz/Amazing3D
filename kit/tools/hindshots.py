"""The back leg sheet: a four-legged model from the side, both rear corners, behind and below, grey and painted (L1206).

A crushed rump hides under paint and from the front. In plain grey, from behind and from below, it is plain to see.

Usage: $BPY tools/hindshots.py -- sheet.png model.glb [more.glb ...] [--px 400]
One row a model: side, rear left, back, rear right, from behind and below, first in grey and then in its paint.
Flow: import each file alone, frame it, draw the five views grey and painted, paste them in one row.
Works with: tools/hindcheck.py (the numbers), tools/greyshot.py (front, side and corner in grey).
Look for: a rump that is a ball of its own, a shelf or gap over the legs, a thigh thinner than the shin, a knee or hock
bent the wrong way, more or fewer than two hind legs, two tails. Then pass the sheet to tools/hindcheck.py --looked.
"""

import math
import os
import sys

import bpy
from mathutils import Vector
from PIL import Image, ImageDraw

VIEWS = [(90, 0), (135, 10), (180, 0), (225, 10), (155, -40)]


def shoot(path, px, tmp):
    """Return one model's ten pictures, grey first, then painted."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=path)
    scene = bpy.context.scene
    for o in [o for o in scene.objects if o.name.startswith('Icosphere')]:
        bpy.data.objects.remove(o)
    pts = [o.matrix_world @ Vector(c) for o in scene.objects if o.type == 'MESH' for c in o.bound_box]
    lo, hi = Vector(map(min, zip(*pts))), Vector(map(max, zip(*pts)))
    mid, size = (lo + hi) / 2, max(hi - lo)
    scene.render.engine = 'BLENDER_WORKBENCH'
    scene.render.resolution_x = scene.render.resolution_y = px
    scene.view_settings.view_transform = 'Standard'
    shade = scene.display.shading
    shade.light, shade.show_cavity, shade.single_color = 'STUDIO', True, (0.6, 0.6, 0.6)
    cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam'))
    scene.collection.objects.link(cam)
    scene.camera = cam
    cam.data.type, cam.data.ortho_scale, cam.data.clip_end = 'ORTHO', size * 1.1, size * 9
    out = []
    for colour in ('SINGLE', 'TEXTURE'):
        shade.color_type = colour
        for turn, up in VIEWS:
            a, e = math.radians(turn), math.radians(up)
            way = Vector((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)))
            cam.location = mid + way * size * 3
            cam.rotation_euler = (-way).to_track_quat('-Z', 'Y').to_euler()
            scene.render.filepath = tmp
            bpy.ops.render.render(write_still=True)
            out.append(Image.open(tmp).convert('RGB'))
    return out


def main(argv):
    """Write the sheet for every model named."""
    px = int(argv[argv.index('--px') + 1]) if '--px' in argv else 400
    if '--px' in argv:
        del argv[argv.index('--px') : argv.index('--px') + 2]
    out, files = argv[0], argv[1:]
    sheet = Image.new('RGB', (px * len(VIEWS) * 2, px * len(files)))
    tmp = out + '.tmp.png'
    for row, f in enumerate(files):
        for col, pic in enumerate(shoot(f, px, tmp)):
            sheet.paste(pic, (px * col, px * row))
        ImageDraw.Draw(sheet).text((6, px * row + 6), os.path.basename(f), fill='white')
    sheet.save(out)
    os.remove(tmp)
    print('hindshots: ' + out)


if __name__ == '__main__':
    main(sys.argv[sys.argv.index('--') + 1 :])
