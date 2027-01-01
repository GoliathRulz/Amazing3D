"""tools/eyegaze.py - turns a built person's eyes so each iris sits across its eye where the art's does (L1324).

    $BPY tools/eyegaze.py <painted.blend> <fit.json> <parts.json> <out_dir>

painted.blend is tools/facemake.py's built and painted body; fit.json is tools/facefit.py's answer (its "idx" ties the
face points to body points, so the eye's width is read from the model); parts.json is tools/frontcheck.py's answer,
whose "gaze_art" and "gaze_model" give each iris's place across its own eye (0 the outer corner, 1 the inner), the
subject's right eye first, and "rise_art" and "rise_model" the iris's height (below the corners' middle, shares of
the eye's width): both eyes also turn up or down together by the render's mean miss (L1479), its pupil (found by its texture place) raised
that share of the width, so an iris sitting low stares no more (L1476, L1478).
Each eye turns about its ball's centre (a sphere fitted to its drawn points), round the head's up axis, by the angle
that moves its pupil the missing share of the eye's width: asin(share x eye width / the pupil's reach from the centre),
at most MAX_TURN degrees. Every key block of the eyes mesh turns the same way (a blink and the look shapes still work),
so the rest pose itself looks where the art does.
Flow: the gaze read from parts.json, the eyes' centres and widths from the blend and fit.json, each eye turned, the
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
PUPIL_UV = (np.array((722 / 1024, 1 - 302 / 1024)), np.array((294 / 1024, 1 - 724 / 1024)))
PUPIL_HIDDEN = 0.85
UV_NEAR = 3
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


def drawn(o, bone):
    """The texture place of each drawn point (one on a face: the loose points the build leaves are never seen) of the
    eye tied to bone, by point."""
    gi = o.vertex_groups[bone].index
    uv = o.data.uv_layers.active.data
    out = {}
    for lp in o.data.loops:
        v = o.data.vertices[lp.vertex_index]
        if any(g.group == gi and g.weight > 0.5 for g in v.groups):
            out[v.index] = np.array(uv[lp.index].uv)
    return out


def ball(P):
    """The least squares sphere through P: its centre (the eye turns about it, L1476: the eyeball bone's joint sits
    7 mm ahead of it on a test head, so a turn about the joint swung the iris on a third of the ball's reach)."""
    q = np.linalg.lstsq(np.c_[2 * P, np.ones(len(P))], (P**2).sum(1), rcond=None)[0]
    return q[:3]


def pupil(o, bone, E, uvc):
    """The pupil's centre on the eye tied to bone: its texture centre uvc, found among that eye's drawn points by their
    texture places (the nearest UV_NEAR, weighted by nearness). A point of the eye itself, so it turns with it."""
    near = {k: float(np.hypot(*(t - uvc))) for k, t in drawn(o, bone).items()}
    ids = sorted(near, key=near.get)[:UV_NEAR]
    wt = 1 / (np.array([near[k] for k in ids]) + 1e-6)
    return (E[ids] * wt[:, None]).sum(0) / wt.sum()


def lift(o, bone, E, uvc, miss, frame):
    """The eye's turn up in radians, round side through its ball's centre, that raises its pupil by miss (the render's
    iris height less the art's, shares of the eye's width, below positive), or None past MAX_TURN. frame: the ball's
    centre, the eye's width, the up and side units. The miss is the render's, as the gate reads it (L1478): set from
    the mesh, one head's irises still read 0.04 of the width low in front."""
    piv, width, upu, side = frame
    p = pupil(o, bone, E, uvc) - piv
    need = p @ upu + miss * width
    flat = p - side * (p @ side)
    lever = np.linalg.norm(flat)
    ang = math.asin(max(-1.0, min(1.0, need / lever))) - math.asin(max(-1.0, min(1.0, (p @ upu) / lever)))
    if abs(math.degrees(ang)) > MAX_TURN:
        print(
            'eyegaze: %s would turn up %.1f degrees, past %.0f: a wrong measure' % (bone, math.degrees(ang), MAX_TURN)
        )
        return None
    return ang


def outward(away, up, fwd):
    """The sign of a turn round up that swings the eye's front away from the nose's line (away: from the eyes' middle
    to this eye): a turn by +ang round up moves fwd toward up x fwd."""
    away = away - up * (away @ up) / (up @ up)
    return 1.0 if np.cross(up, fwd) @ away > 0 else -1.0


def both_up(P):
    """The one miss both eyes turn up (or down) by, shares of the eye's width (L1479): the mean of the two pupils'
    heights in the render less the art's (the pupil is what reads; the face points' iris centre sat low under a lid
    and the eyes were turned until the pupils passed the art's), else the irises'. Eyes move up together. A pupil seen
    PUPIL_HIDDEN smaller than the art's is under its lid, so the eyes then turn up no more."""
    if 'pupil_art' in P and 'pupil_model' in P:
        miss = float(np.mean(np.array(P['pupil_model']) - np.array(P['pupil_art'])))
        hidden = min(m / max(a, 1e-6) for m, a in zip(P['pupil_size_model'], P['pupil_size_art'])) < PUPIL_HIDDEN
        return min(miss, 0.0) if hidden else miss
    return float(np.mean(np.array(P['rise_model']) - np.array(P['rise_art'])))


def raise_eye(eyes, bone, miss, frame, turns):
    """Turns the eye tied to bone up (or down) by the render's iris height miss, noting the turn in turns; False past
    MAX_TURN. frame: the ball's centre, the eye's width, the head's up and forward."""
    centre, width, up, fwd = frame
    k = [b for b, _, _ in EYES].index(bone)
    upu, side = up / np.linalg.norm(up), np.cross(fwd, up) / np.linalg.norm(np.cross(fwd, up))
    ang_up = lift(eyes, bone, basis(eyes), PUPIL_UV[k], miss, (centre, width, upu, side))
    if ang_up is None:
        return False
    turns[bone + ' up'] = round(math.degrees(ang_up), 3)
    turn_eye(eyes, bone, centre, side, ang_up)
    return True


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
        k = [b for b, _, _ in EYES].index(bone)
        centre = ball(E[sorted(drawn(eyes, bone))])
        radius = np.linalg.norm(pupil(eyes, bone, E, PUPIL_UV[k]) - centre)
        share = gm - ga
        ang = math.asin(max(-1.0, min(1.0, share * width / radius)))
        if abs(math.degrees(ang)) > MAX_TURN:
            print(
                'eyegaze: %s would turn %.1f degrees, past %.0f: a wrong measure' % (bone, math.degrees(ang), MAX_TURN)
            )
            return 2
        sign = outward(piv[bone] - mid, up, fwd)
        turns[bone] = round(math.degrees(sign * ang), 3)
        turn_eye(eyes, bone, centre, up, sign * ang)
        if 'rise_art' in P and 'rise_model' in P:
            frame = (centre, width, up, fwd)
            if not raise_eye(eyes, bone, both_up(P), frame, turns):
                return 2
    os.makedirs(out, exist_ok=True)
    pack_pictures(blend, out)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(os.path.join(out, 'painted.blend')))
    with open(os.path.join(out, 'gaze.json'), 'w', encoding='utf-8') as fo:
        json.dump(turns, fo, indent=1)
    print("eyegaze: turned (degrees, signed about the head's up axis) %s" % turns)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
