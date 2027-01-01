"""rig/pupilaim.py - records where each eye's painted pupil points at rest, so a look or a tracked target aims the pupil
itself (L1509). Run inside Blender's Python (bpy), after rig/eyelook.py --fix.

    python3 rig/pupilaim.py -- <in.blend> <values.json> <out.json> [<out.blend>]

An eye fitted to its art seldom rests straight ahead: one head's left pupil pointed 10.6 degrees out and its right 3.6
out the other way, so a look asked of the bone missed by that much. The pupil is the dark middle of the eye's picture:
every front face is read at nine places, and the dark ones' directions from the ball's centre averaged by the face's
size (the eye's bulge is no measure of it: on the same two heads it stood up to 7 degrees above the pupil). Each eye
bone gets the custom property 'gaze', [degrees toward the character's left, degrees up]; the GLB carries it as the
bone's extras and rig/kit-moves.js aims with it, and brings a pair's pupils to one rest look between darts.
Flow: open the blend; the values on; per eye bone, its ball's centre and the dark places in front of it; their mean
direction is its gaze; out.json holds each gaze and how far apart the pair's are; with out.blend the gazes are saved
on the bones. Without out.blend it only measures. Exit 0, 2 on bad input or an eye with no dark middle.
Works with: rig/lidclear.py (the points with the pose's values on), rig/eyelook.py (the joints on the centres),
tools/facemake.py (step_gaze runs it last).
"""

import json
import os
import sys

import bpy
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lidclear import CLEAR_KEY, evaluated, set_values

DARK = 90 / 765
FRONT = 0.006
FEWEST = 20
SPOTS = np.array(
    [[0.8, 0.1, 0.1], [0.1, 0.8, 0.1], [0.1, 0.1, 0.8], [0.34, 0.33, 0.33], [0.5, 0.4, 0.1]]
    + [[0.4, 0.1, 0.5], [0.1, 0.5, 0.4], [0.6, 0.2, 0.2], [0.2, 0.6, 0.2]]
)
GAZE = 'gaze'


def image_of(node):
    """The colour picture feeding a shader node, searched back through its inputs, as (rows, columns, 3), or None."""
    todo, seen = [node.inputs['Base Color']], set()
    while todo:
        for k in todo.pop().links:
            a = k.from_node
            if a.type == 'TEX_IMAGE' and a.image:
                w, h = a.image.size
                px = np.empty(w * h * a.image.channels, np.float32)
                a.image.pixels.foreach_get(px)
                return px.reshape(h, w, -1)[:, :, :3]
            if a.name not in seen:
                seen.add(a.name)
                todo += list(a.inputs)
    return None


def picture(o):
    """The eyes' colour picture (rows from the bottom) from its first principled shader that has one."""
    for m in o.data.materials:
        for n in m.node_tree.nodes if m and m.node_tree else ():
            if n.type == 'BSDF_PRINCIPLED' and image_of(n) is not None:
                return image_of(n)
    return None


def dark_places(E, tris, uv, img, centre, side):
    """The places read on the eye's front faces (one side of the head), their faces' sizes and which are dark."""
    V = E[tris]
    ok = (V[:, 0, 0] * side > 0) & (centre[1] - V[:, 0, 1] > FRONT)
    V, U = V[ok], uv[ok]
    size = np.linalg.norm(np.cross(V[:, 1] - V[:, 0], V[:, 2] - V[:, 0]), axis=1)
    P, T = np.einsum('sk,fkc->fsc', SPOTS, V), np.einsum('sk,fkc->fsc', SPOTS, U)
    h, w = img.shape[:2]
    c = img[np.clip((T[..., 1] * h).astype(int), 0, h - 1), np.clip((T[..., 0] * w).astype(int), 0, w - 1)]
    return P, size, c.mean(-1) < DARK


def gaze(E, tris, uv, img, centre, side):
    """[yaw, up] in degrees of the eye's pupil from its ball's centre (None when too few places are dark), and how many
    dark places it was read from."""
    P, size, dark = dark_places(E, tris, uv, img, centre, side)
    if dark.sum() < FEWEST:
        return None, int(dark.sum())
    d = P - centre
    d = (d / np.linalg.norm(d, axis=-1)[..., None] * size[:, None, None])[dark].sum(0)
    yaw, up = np.degrees(np.arctan2(d[0], -d[1])), np.degrees(np.arctan2(d[2], np.hypot(d[0], d[1])))
    return [round(float(yaw), 2), round(float(up), 2)], int(dark.sum())


def triangles(me):
    """The mesh's triangles: their points' numbers and their corners' places in the picture (UV)."""
    me.calc_loop_triangles()
    n = len(me.loop_triangles)
    tris, loops = np.empty(n * 3, int), np.empty(n * 3, int)
    me.loop_triangles.foreach_get('vertices', tris)
    me.loop_triangles.foreach_get('loops', loops)
    uv = np.empty(len(me.loops) * 2)
    me.uv_layers.active.data.foreach_get('uv', uv)
    return tris.reshape(-1, 3), uv.reshape(-1, 2)[loops.reshape(-1, 3)]


def measure(eyes, arm, img):
    """Each eye bone's gaze, with the count it was read from, by bone name."""
    tris, uv = triangles(eyes.data)
    W, A = np.array(eyes.matrix_world), np.array(arm.matrix_world)
    E = evaluated(eyes) @ W[:3, :3].T + W[:3, 3]
    rep = {}
    for name in [g.name for g in eyes.vertex_groups if g.name in arm.data.bones]:
        c = A[:3, :3] @ np.array(arm.pose.bones[name].head) + A[:3, 3]
        g, count = gaze(E, tris, uv, img, c, np.sign(c[0]))
        rep[name] = {GAZE: g, 'read from': count}
    return rep


def main(argv):
    """Measures both eyes, writes out.json, and puts the gaze on the eye bones of out.blend."""
    bpy.ops.wm.open_mainfile(filepath=argv[0])
    eyes = bpy.data.objects.get('eyes')
    arm = next((o for o in bpy.data.objects if o.type == 'ARMATURE'), None)
    img = picture(eyes) if eyes is not None else None
    if arm is None or img is None or not eyes.data.uv_layers.active:
        print('pupilaim: no eyes with a colour picture, or no skeleton, in %s' % argv[0])
        return 2
    set_values({**json.load(open(argv[1])), CLEAR_KEY: 1.0})
    bones = measure(eyes, arm, img)
    found = [r[GAZE] for r in bones.values() if r[GAZE] is not None]
    rep = {**bones, 'apart': [round(abs(found[0][i] - found[1][i]), 2) for i in (0, 1)] if len(found) == 2 else None}
    with open(argv[2], 'w', encoding='utf-8') as fo:
        json.dump(rep, fo, indent=1)
    print('pupilaim: %s' % json.dumps(rep))
    if not bones or len(found) < len(bones):
        return 2
    if len(argv) > 3:
        for name, r in bones.items():
            arm.pose.bones[name][GAZE] = r[GAZE]
            arm.data.bones[name][GAZE] = r[GAZE]
        set_values({})
        bpy.context.preferences.filepaths.save_version = 0
        bpy.ops.wm.save_as_mainfile(filepath=argv[3], relative_remap=False)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[sys.argv.index('--') + 1 :]))
