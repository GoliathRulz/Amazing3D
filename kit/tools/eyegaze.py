"""tools/eyegaze.py - turns a built person's eyes so each iris sits across its eye where the art's does (L1324).

    $BPY tools/eyegaze.py <painted.blend> <fit.json> <parts.json> <out_dir>

painted.blend is tools/facemake.py's built and painted body; fit.json is tools/facefit.py's answer (its "idx" ties the
face points to body points, so the eye's width is read from the model); parts.json is tools/frontcheck.py's answer,
whose "gaze_art" and "gaze_model" give each iris's place across its own eye (0 the outer corner, 1 the inner), the
subject's right eye first. A model whose irises sit nearer the nose than the art's looks cross-eyed however well the
rest matches (12-27: a test person's front passed the feature score at 0.812 with each iris about 6% of the eye's width too
near the nose; the old placing by the irises scaled the whole face 7% to hide it).
Each eye turns about its eyeball bone's joint, round the head's up axis, by the angle that moves its front the missing
share of the eye's width: asin(share x eye width / eyeball radius), at most MAX_TURN degrees. Every key block of the
eyes mesh turns the same way (a blink and the look shapes still work), so the rest pose itself looks where the art does.
Flow: the gaze read from parts.json, the eyes' joints and widths from the blend and fit.json, each eye turned, the
blend saved. Writes <out_dir>/painted.blend, with the build's controls.json, face.json and joints.json copied beside it, and
<out_dir>/gaze.json (each eye's turn in degrees). Exit 0 when written, 2 on bad input.
Works with: tools/frontcheck.py (the gaze measure, before and after), tools/headgrow.py (the same blend and files).
"""

import json
import math
import os
import shutil
import sys

import bpy
import numpy as np

BESIDE = ('controls.json', 'face.json', 'joints.json')
MAX_TURN = 15.0
EYES = (('eyeball.R', 33, 133), ('eyeball.L', 263, 362))


def basis(o):
    """A mesh's resting points (its first key block)."""
    me = o.data
    co = np.empty(len(me.vertices) * 3)
    (me.shape_keys.key_blocks[0].data if me.shape_keys else me.vertices).foreach_get('co', co)
    return co.reshape(-1, 3)


def turn_eye(o, bone, pivot, up, ang):
    """Turns every key block of the eye tied to bone by ang radians round up through pivot; returns points moved."""
    me = o.data
    gi = o.vertex_groups[bone].index
    w = np.zeros(len(me.vertices))
    for v in me.vertices:
        for g in v.groups:
            if g.group == gi:
                w[v.index] = g.weight
    sel = w > 0.5
    k = up / np.linalg.norm(up)
    K = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
    R = np.eye(3) + math.sin(ang) * K + (1 - math.cos(ang)) * K @ K
    blocks = list(me.shape_keys.key_blocks) if me.shape_keys else []
    for kb in blocks:
        co = np.empty(len(me.vertices) * 3)
        kb.data.foreach_get('co', co)
        co = co.reshape(-1, 3)
        co[sel] = (co[sel] - pivot) @ R.T + pivot
        kb.data.foreach_set('co', co.ravel())
    if blocks:
        co = np.empty(len(me.vertices) * 3)
        blocks[0].data.foreach_get('co', co)
        me.vertices.foreach_set('co', co)
    me.update()
    return int(sel.sum())


def pack_pictures(blend, out):
    for f in BESIDE:
        src = os.path.join(os.path.dirname(blend), f)
        if os.path.exists(src):
            shutil.copy(src, os.path.join(out, f))
    for im_ in bpy.data.images:
        if im_.source == 'FILE' and not im_.packed_file and os.path.exists(bpy.path.abspath(im_.filepath)):
            im_.pack()


def main(argv):
    """Measures each eye's missing turn and turns it."""
    if len(argv) < 4 or not all(os.path.exists(f) for f in argv[:3]):
        print(__doc__)
        return 2
    blend, fit, parts, out = argv[:4]
    P = json.load(open(parts))
    if 'gaze_art' not in P or 'gaze_model' not in P:
        print('eyegaze: %s has no gaze_art and gaze_model (tools/frontcheck.py writes them)' % parts)
        return 2
    idx = json.load(open(fit))['idx']
    bpy.ops.wm.open_mainfile(filepath=os.path.abspath(blend))
    bpy.ops.file.make_paths_absolute()
    arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
    eyes, body = bpy.data.objects.get('eyes'), bpy.data.objects.get('body')
    if eyes is None or body is None:
        print('eyegaze: no eyes or body mesh in %s' % blend)
        return 2
    V, E = basis(body), basis(eyes)
    head = np.array(arm.data.bones['head'].head_local)
    up = np.array(arm.data.bones['head'].tail_local) - head
    piv = {b: np.array(arm.data.bones[b].head_local) for b, _, _ in EYES}
    mid = (piv['eyeball.R'] + piv['eyeball.L']) / 2
    fwd = V[idx[4]] - mid
    fwd -= up * (fwd @ up) / (up @ up)
    turns = {}
    for (bone, o_, i_), ga, gm in zip(EYES, P['gaze_art'], P['gaze_model']):
        width = np.linalg.norm(V[idx[o_]] - V[idx[i_]])
        gi = eyes.vertex_groups[bone].index
        pts = np.array(
            [E[v.index] for v in eyes.data.vertices if any(g.group == gi and g.weight > 0.5 for g in v.groups)]
        )
        radius = np.linalg.norm(pts - piv[bone], axis=1).max()
        share = gm - ga
        ang = math.asin(max(-1.0, min(1.0, share * width / radius)))
        if abs(math.degrees(ang)) > MAX_TURN:
            print(
                'eyegaze: %s would turn %.1f degrees, past %.0f: a wrong measure' % (bone, math.degrees(ang), MAX_TURN)
            )
            return 2
        out_dir = piv[bone] - mid
        out_dir -= up * (out_dir @ up) / (up @ up)
        side = np.cross(up, fwd)
        sign = 1.0 if side @ out_dir > 0 else -1.0
        turns[bone] = round(math.degrees(sign * ang), 3)
        turn_eye(eyes, bone, piv[bone], up, sign * ang)
    os.makedirs(out, exist_ok=True)
    pack_pictures(blend, out)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(os.path.join(out, 'painted.blend')))
    with open(os.path.join(out, 'gaze.json'), 'w', encoding='utf-8') as fo:
        json.dump(turns, fo, indent=1)
    print("eyegaze: turned (degrees, signed about the head's up axis) %s" % turns)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
