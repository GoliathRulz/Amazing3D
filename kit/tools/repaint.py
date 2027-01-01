"""tools/repaint.py - puts a new face picture on a finished head (L1497): the brow step bakes the face paint again
with its brows moved (tools/facebake.py --brow-shift) and the head, its shape and eyes already set, takes it whole.

    $BPY tools/repaint.py <painted.blend> <face.png> <out_dir>

Flow: every picture the head reads packed into it (as tools/eyetone.py does), each skin material's face picture (a
picture named FACE_NAME..., as rig/applyface.py loaded it) replaced by face.png, the blend saved as
<out_dir>/painted.blend with every other file of its folder copied beside it. Exit 0 when a picture was replaced, 2 on
bad input or none.
Works with: tools/facebake.py (the picture), tools/facebrow.py (the brow step), rig/applyface.py (the first paint).
"""

import os
import shutil
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from eyetone import keep_pictures

FACE_NAME = 'face'
BLEND = 'painted.blend'


def swap(path):
    """Every skin material's face picture replaced by the picture at path; how many."""
    k = 0
    for m in bpy.data.materials:
        if m.name.startswith('skin') and m.node_tree:
            for nd in m.node_tree.nodes:
                if nd.type == 'TEX_IMAGE' and nd.image and nd.image.name.startswith(FACE_NAME):
                    old = nd.image
                    nd.image = bpy.data.images.load(path)
                    nd.image.alpha_mode = old.alpha_mode
                    nd.image.colorspace_settings.name = old.colorspace_settings.name
                    nd.image.pack()
                    k += 1
    return k


def main(argv):
    """Replaces the face picture and saves the head with its folder's files beside it."""
    if len(argv) < 3 or not all(os.path.exists(f) for f in argv[:2]):
        print(__doc__)
        return 2
    blend, face, out = argv[:3]
    os.makedirs(out, exist_ok=True)
    bpy.ops.wm.open_mainfile(filepath=os.path.abspath(blend))
    keep_pictures()
    k = swap(os.path.abspath(face))
    here = os.path.dirname(os.path.abspath(blend))
    for f in os.listdir(here):
        if f != BLEND and os.path.isfile(os.path.join(here, f)):
            shutil.copy(os.path.join(here, f), os.path.join(out, f))
    bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(os.path.join(out, BLEND)), relative_remap=False)
    print('repaint: %d face pictures replaced' % k)
    return 0 if k else 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
