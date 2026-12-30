"""Solid hands: finger and thumb weights on a one-piece hand move to the hand bone (L1186).

A shape run makes each hand one solid piece (a mitten, glove or gauntlet with no gaps between the fingers). The kit
person skeleton's finger and thumb weights then bend that piece into stretched slabs in every move. This tool moves
every finger, thumb and f_ weight on the body mesh to the hand bone of the same side, so the solid hand moves whole.

Usage: blender --background --python tools/handsolid.py -- rigged.blend [--mesh body]
The file is saved in place.

Flow: open the rigged blend, collect the finger and thumb weights of every point, move them to hand.L or hand.R, save;
then export as usual (rig/export.py) and run tools/stretchcheck.py on the export.
Works with: rig/export.py (after), tools/stretchcheck.py (the check that finds stretched hands).
"""

import re
import sys

FINGER = re.compile(r'(finger|thumb|f_)[^.]*\.?([LR])$')


def finger_weights(names, plan, v):
    add, rm = {}, []
    for e in v.groups:
        m = FINGER.match(names[e.group])
        if m and e.weight > 0:
            add[m.group(2)] = add.get(m.group(2), 0) + e.weight
            rm.append(e.group)
    if rm:
        plan.append((v.index, rm, add))
    return add, rm


def handsolid(o):
    """Move every finger and thumb weight of mesh object o to its side's hand bone; returns how many moved."""
    names = {vg.index: vg.name for vg in o.vertex_groups}
    groups = {vg.name: vg for vg in o.vertex_groups}
    plan = []
    for v in o.data.vertices:
        add, rm = finger_weights(names, plan, v)
    moved = 0
    for vi, rm, add in plan:
        for gi in rm:
            o.vertex_groups[names[gi]].remove([vi])
            moved += 1
        for side, w in add.items():
            name = 'hand.' + side
            if name not in groups:
                groups[name] = o.vertex_groups.new(name=name)
            groups[name].add([vi], w, 'ADD')
    return moved


def main():
    """Open the blend named on the command line, make its hands solid and save it in place."""
    import bpy

    a = sys.argv[sys.argv.index('--') + 1 :]
    mesh = a[a.index('--mesh') + 1] if '--mesh' in a else 'body'
    bpy.ops.wm.open_mainfile(filepath=a[0])
    print('handsolid: moved %d weights' % handsolid(bpy.context.scene.objects[mesh]))
    bpy.ops.wm.save_as_mainfile(filepath=a[0])


if __name__ == '__main__':
    main()
