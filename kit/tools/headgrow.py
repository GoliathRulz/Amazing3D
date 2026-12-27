"""tools/headgrow.py - grows (or shrinks) a built person's head evenly, keeping the face its tune already matched to
the art (L1322).

    $BPY tools/headgrow.py <painted.blend> <out_dir> (--scale S | --size size.json)

painted.blend is tools/facemake.py's built and painted body (work_dir/build/painted.blend); S is the head's new size
against its old (tools/headsize.py writes it as "scale" in its size.json). Every point of every mesh moves away from
the head joint by S, as much as the skin ties it to the head (its weights to the head bone and the bones under it), so
the face, the eyes, the teeth, the lashes and the hair grow together and the neck eases into the shoulders as the skin
already does. Every shape key moves the same way (a blink and a viseme still move the grown face as before), and the
bones under the head move with it. The face's shape is not touched: the tune's likeness holds, where adding the
head-scale targets to the spec and building again refits the face and loses it (12-27: a refit tuned for
hours stayed at side 0.875; the passed head grown by 1.067 scored 0.897 before any tuning).

Writes <out_dir>/painted.blend, with the build's controls.json, face.json and joints.json copied beside it (the
render and the tiers read them; the head joint itself does not move). Exit 0 when written, 2 on bad input.
Flow: the head's bones gathered, each mesh's weights to them read, every key block moved, the bones moved, saved.
Works with: tools/headsize.py (the scale), tools/facetune.py and rig/tunerender.py (the score after),
tools/persontiers.py (the three versions).
"""

import json
import os
import shutil
import sys

import bpy
import numpy as np

BESIDE = ('controls.json', 'face.json', 'joints.json')
LIMITS = (0.8, 1.25)


def parse(argv):
    """Reads the command line into the blend, the out dir and the scale (None when missing or out of LIMITS)."""
    if len(argv) < 4:
        print(__doc__)
        sys.exit(2)
    flag = {argv[i]: argv[i + 1] for i in range(2, len(argv) - 1) if argv[i].startswith('--')}
    if '--scale' in flag:
        s = float(flag['--scale'])
    elif '--size' in flag and os.path.exists(flag['--size']):
        s = float(json.load(open(flag['--size']))['scale'])
    else:
        s = None
    return argv[0], argv[1], (s if s is not None and LIMITS[0] <= s <= LIMITS[1] else None)


def head_bones(arm):
    """The head bone's name and every bone under it."""
    names, todo = set(), [arm.data.bones['head']]
    while todo:
        b = todo.pop()
        names.add(b.name)
        todo.extend(b.children)
    return names


def grow_mesh(o, bones, pivot, s):
    """Moves every key block of one mesh away from pivot by s, as much as each point is tied to the head; returns how
    many points moved."""
    me = o.data
    n = len(me.vertices)
    names = {g.index: g.name for g in o.vertex_groups}
    w = np.zeros(n)
    for v in me.vertices:
        w[v.index] = min(1.0, sum(g.weight for g in v.groups if names.get(g.group) in bones))
    k = ((s - 1.0) * w)[:, None]
    blocks = list(me.shape_keys.key_blocks) if me.shape_keys else []
    for kb in blocks:
        co = np.empty(n * 3)
        kb.data.foreach_get('co', co)
        co = co.reshape(-1, 3)
        kb.data.foreach_set('co', (co + k * (co - pivot)).ravel())
    co = np.empty(n * 3)
    if blocks:
        blocks[0].data.foreach_get('co', co)
    else:
        me.vertices.foreach_get('co', co)
        co = (co.reshape(-1, 3) + k * (co.reshape(-1, 3) - pivot)).ravel()
    me.vertices.foreach_set('co', co)
    me.update()
    return int((w > 0).sum())


def grow_bones(arm, bones, pivot, s):
    """Moves the bones under the head away from pivot by s (the head bone's own joint stays)."""
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode='EDIT')
    for eb in arm.data.edit_bones:
        if eb.name not in bones:
            continue
        if eb.name != 'head':
            eb.head = pivot + s * (eb.head - pivot)
        eb.tail = pivot + s * (eb.tail - pivot)
    bpy.ops.object.mode_set(mode='OBJECT')


def main(argv):
    """Grows the head and writes the blend beside the build's files."""
    blend, out, s = parse(argv)
    if s is None or not os.path.exists(blend):
        print('headgrow: needs an existing blend and a scale between %.2f and %.2f' % LIMITS)
        return 2
    bpy.ops.wm.open_mainfile(filepath=os.path.abspath(blend))
    bpy.ops.file.make_paths_absolute()
    arms = [o for o in bpy.data.objects if o.type == 'ARMATURE' and 'head' in o.data.bones]
    if not arms:
        print('headgrow: no skeleton with a head bone in %s' % blend)
        return 2
    arm = arms[0]
    bones = head_bones(arm)
    pivot = arm.data.bones['head'].head_local.copy()
    moved = {o.name: grow_mesh(o, bones, np.array(pivot), s) for o in bpy.data.objects if o.type == 'MESH'}
    grow_bones(arm, bones, pivot, s)
    os.makedirs(out, exist_ok=True)
    for f in BESIDE:
        src = os.path.join(os.path.dirname(blend), f)
        if os.path.exists(src):
            shutil.copy(src, os.path.join(out, f))
    bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(os.path.join(out, 'painted.blend')))
    print('headgrow: head grown by %.4f, points moved %s' % (s, moved))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
