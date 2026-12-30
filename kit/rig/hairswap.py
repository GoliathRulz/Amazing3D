"""rig/hairswap.py - a built person's hair replaced by the hair of another build of her (L1423): the same spec built
with another hairstyle gives a hair fitted to the same head, so the style can be chosen by how like the art each one
scores without rebuilding, painting and tuning the face again. Run inside Blender's Python (bpy).

    python3 rig/hairswap.py -- <finished.blend> <other.blend> <out.blend>

Flow: the finished blend's hair is removed (its armature, material and shape key values noted); the other blend's
"hair" object is appended with its own material, bound to the same armature, and its shape keys set to the old
values by name (the hair tone step colours it after). Every picture the head uses is packed into out.blend (L1436):
the paint is saved relative to the finished blend's folder, and out.blend is copied to another folder after.
Writes out.blend; stops with a plain message if a picture is missing.

Works with: rig/human.py (builds both), tools/facemake.py (the hair step's style pick), rig/hairtone.py.
"""

import os
import sys

import bpy


def pack_pictures():
    """Packs every picture read from a file into the blend, so it keeps its paint wherever it is copied (L1436)."""
    for pic in bpy.data.images:
        if pic.source != 'FILE' or pic.packed_file or not pic.filepath:
            continue
        path = bpy.path.abspath(pic.filepath)
        if not os.path.exists(path):
            sys.exit('hairswap: the picture %s of the head is missing (%s)' % (pic.name, path))
        pic.pack()


a = sys.argv[sys.argv.index('--') + 1 :]
finished, other, out = a[:3]
bpy.ops.wm.open_mainfile(filepath=finished)
old = bpy.data.objects.get('hair')
arm = next((o for o in bpy.data.objects if o.type == 'ARMATURE'), None)
values = {}
if old is not None:
    arm = old.parent or arm
    if old.data.shape_keys:
        values = {k.name: k.value for k in old.data.shape_keys.key_blocks}
    bpy.data.objects.remove(old)
with bpy.data.libraries.load(other) as (src, dst):
    dst.objects = ['hair']
hair = dst.objects[0]
if hair is None:
    sys.exit('hairswap: %s has no hair' % other)
bpy.context.scene.collection.objects.link(hair)
hair.parent = arm
for m in hair.modifiers:
    if m.type == 'ARMATURE':
        m.object = arm
for k in hair.data.shape_keys.key_blocks if hair.data.shape_keys else []:
    k.value = values.get(k.name, k.value)
print('hairswap: %d faces from %s' % (len(hair.data.polygons), other))
pack_pictures()
bpy.ops.wm.save_as_mainfile(filepath=out)
