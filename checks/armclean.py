"""Arm skin off the trunk: a rigged body's arm points lose any spine, chest, pelvis or neck weight.

Usage: blender --background --python tools/armclean.py -- rigged.blend [--hand-r 0.18] [--x-min 0.25]

Two kinds of point move (L1178):
1. a point an arm already holds (forearm, hand, palm, finger, thumb or elbow weight 0.3 or more) drops its trunk weight;
2. a point within --hand-r of a hand bone's head and farther than --x-min from the middle line, still on the trunk,
   gives that trunk weight to the hand. These are the carved hand's points left round a built wrist (fewer than L934's
   limit of 150 a side): bone heat hands them to the spine, and when the arm lifts they stay behind as fans of skin.
The file is saved in place.

Flow: open the rigged blend, move the weights, save it; then export as usual (rig/export.py).
Works with: rig/skel.py (the weights it fixes), rig/creature.py (built hands, L934), tools/limbcheck.py.
"""

import argparse
import sys

import bpy

HAND = 'hand.'


ARM = ('forearm', 'hand', 'palm', 'finger', 'thumb', 'elbow')
TRUNK = ('spine', 'chest', 'pelvis', 'neck')

ap = argparse.ArgumentParser()
ap.add_argument('blend')
ap.add_argument('--hand-r', type=float, default=0.18)
ap.add_argument('--x-min', type=float, default=0.25)
a = ap.parse_args(sys.argv[sys.argv.index('--') + 1 :])
bpy.ops.wm.open_mainfile(filepath=a.blend)
o = bpy.data.objects['body']
gi = {g.index: g.name for g in o.vertex_groups}
arm = o.find_armature()


def renorm(v):
    """Scale a point's remaining weights so they add up to one."""

    s = sum(g.weight for g in v.groups)
    for g in v.groups:
        g.weight /= s or 1.0


n = 0
for v in o.data.vertices:
    w = {gi[g.group]: g.weight for g in v.groups}
    if sum(x for k, x in w.items() if k.startswith(ARM)) < 0.3:
        continue
    tr = [k for k, x in w.items() if k.startswith(TRUNK) and x > 0]
    if not tr:
        continue
    for k in tr:
        o.vertex_groups[k].remove([v.index])
    renorm(v)
    n += 1
m = 0
for sd in 'LR':
    hb = arm.data.bones.get(HAND + sd)
    if not hb or HAND + sd not in o.vertex_groups:
        continue
    h0 = arm.matrix_world @ hb.head_local
    for v in o.data.vertices:
        if (v.co - h0).length > a.hand_r or abs(v.co.x) < a.x_min:
            continue
        w = {gi[g.group]: g.weight for g in v.groups}
        tr = sum(x for k, x in w.items() if k.startswith(TRUNK))
        if tr < 0.05:
            continue
        for k in [k for k in w if k.startswith(TRUNK)]:
            o.vertex_groups[k].remove([v.index])
        o.vertex_groups[HAND + sd].add([v.index], tr, 'ADD')
        m += 1
print(
    'armclean: %d arm points lost their trunk weight, %d points by the wrists went from the trunk to the hand (L1178)'
    % (n, m)
)
bpy.ops.wm.save_mainfile(filepath=a.blend)
