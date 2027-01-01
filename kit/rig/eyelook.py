"""rig/eyelook.py - checks that a built head's eyes look about with the head still and wink one at a time (L1505), and
with --fix sets each eye's joint on its ball's centre and remakes its look shapes as true turns. Run inside Blender's
Python (bpy).

    python3 rig/eyelook.py -- <painted.blend> <values.json> <out.json> [--fix]

A game turns each eye on its eyeball bone (rig/kit-moves.js eyesOn) or drives the eye's look shapes (eyeLook*, the
face tracking names). On a test head the bone's joint sat 9 mm ahead of the ball's centre, so a 25 degree look swung
the ball 4 mm sideways into the lids, and each look shape moved the ball's centre 1.7 mm as it turned. values.json
holds the shape values the renders put on (tools/facemake.py lid_values). For each look of LOOKS, the eye turned on
its joint and, apart, on its look shapes: how far its ball's centre moves, and how many eye points come out through
the skin (rig/lidclear.py's count); the skin must not move with the eye (no skin point tied to an eye bone). For a
wink of each eye, its blink at full alone: the shut eye covered from the front, the other as open as before, and no
eye point out through either.
The lids follow a bone look (L1508): with lids still, the iris came through the lower lid looking down and the upper
lid hid the pupil looking up. --fix makes each side's follow keys (FOLLOW_KEY + Up, Down, Out, In + Left or Right) on
the skin and the lashes, the lids turned with the eye about its centre, then clears them of the turned eye in every
look; a game puts them on with each look (rig/kit-moves.js lidFollow), and the bone looks are counted with them on.
Flow: open the blend; the values on; per eye its ball (fitted to its drawn points) and its joint; with --fix the joint
moved onto the centre (the bone's rest only: nothing the mesh shows moves), each look shape remade as the turn it was
meant to be, about the centre (kept as it was where that brings the eye out), and the follow keys made and cleared,
then saved; every look and wink scored into out.json ("scores", each 0 to 1; the bone looks a game turns apart from
the look shapes only face tracking puts on).
Exit 0 when written, 2 on bad input.
Works with: tools/facemake.py (step_gaze fixes, step_gate scores), rig/lidclear.py (the eye point count),
rig/kit-moves.js (eyesLook, eyesWink and eyesTrack turn the same bones).
"""

import json
import os
import sys
from types import SimpleNamespace

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lidclear import (
    CLEAR_KEY,
    COVER,
    FRONT_COS,
    PASSES,
    RIDERS,
    STEP,
    evaluated,
    eye_parts,
    key_co,
    out_points,
    own_side,
    push_of,
    seen,
    set_values,
    store,
)

LOOKS = (
    (25.0, 0.0),
    (-25.0, 0.0),
    (0.0, 15.0),
    (0.0, -15.0),
    (18.0, 10.0),
    (-18.0, -10.0),
    (30.0, 0.0),
    (0.0, 20.0),
    (0.0, -20.0),
)
DRIFT_DEV = 0.0003
JOINT_NEAR = 0.0002
SHUT = 0.97
OPEN_KEEP = 0.05
LOOK_SHAPES = ('eyeLookOut', 'eyeLookIn', 'eyeLookUp', 'eyeLookDown')
BLINK = 'eyeBlink'
FRONT = Vector((0.0, -1.0, 0.0))
FOLLOW_KEY = 'lidFollow'
LID_TURN = 15.0
YAW_TURN = 25.0
LID_NEAR = 0.003
LID_REACH = 0.008
LOWER_SHARE = 1.0
FOLLOW_ROUNDS = 3
FOLLOW_MOST = 0.005


def turn(yaw, pitch):
    """The turn matrix for a look: pitch up round the side axis (x), then yaw round up (z), toward +x at a positive
    yaw (the character's left, whose side is +x)."""
    y, p = np.radians(yaw), np.radians(pitch)
    Rz = np.array([[np.cos(y), -np.sin(y), 0], [np.sin(y), np.cos(y), 0], [0, 0, 1]])
    Rx = np.array([[1, 0, 0], [0, np.cos(p), np.sin(p)], [0, -np.sin(p), np.cos(p)]])
    return Rz @ Rx


def make_follow(skin, c, r, side):
    """Makes (or remakes) one side's lid follow keys on a mesh (the skin, then the lashes): its points in front of the
    ball, near it, turned about its centre c (radius r) as the eye turns up or down, the lower lid by LOWER_SHARE,
    whole up to LID_NEAR past the ball's surface and fading out LID_REACH past that; Out and In as no move."""
    keys, n = skin.data.shape_keys.key_blocks, len(skin.data.vertices)
    B = key_co(keys[0], n)
    d = B - c
    w = np.clip(1 - (np.linalg.norm(d, axis=1) - r - LID_NEAR) / LID_REACH, 0, 1)
    w = w * w * (3 - 2 * w) * np.where(d[:, 2] < 0, LOWER_SHARE, 1.0)
    w[(d[:, 1] > 0) | ((B[:, 0] > 0) != (side == 'Left'))] = 0
    for way, sign in (('Up', 1.0), ('Down', -1.0), ('Out', 0.0), ('In', 0.0)):
        k = keys.get(FOLLOW_KEY + way + side) or skin.shape_key_add(name=FOLLOW_KEY + way + side, from_mix=False)
        k.value = 0.0
        a = np.radians(sign * LID_TURN) * w
        y = c[1] + np.cos(a) * d[:, 1] + np.sin(a) * d[:, 2]
        z = c[2] - np.sin(a) * d[:, 1] + np.cos(a) * d[:, 2]
        k.data.foreach_set('co', np.c_[B[:, 0], y, z].ravel())


def turned(arm, E0, eyes_of, yaw, pitch):
    """The eyes' points with each eye turned on its bone's joint by a look."""
    R, E = turn(yaw, pitch), E0.copy()
    for bone, (mine, _) in eyes_of.items():
        j = np.array(arm.matrix_world @ arm.data.bones[bone].head_local)
        E[mine] = (E0[mine] - j) @ R.T + j
    return E


def clearing(E, S, faces, parts):
    """The skin's push that clears the eye points standing out through it (rig/lidclear.py's), pass on pass."""
    total = np.zeros_like(S)
    for _ in range(PASSES):
        found = out_points(E, S + total, faces, parts)
        if not found:
            break
        total += push_of(S + total, faces, found)
    return total


def clear_follow(arm, eyes, skin, faces, parts, eyes_of):
    """The follow keys cleared of the turned eye: in each look of LOOKS, the skin's push that clears the eye points out,
    shared over the keys the look puts on (each by its value, so together they give the push), on each side; the most
    any key moved a point, in metres."""
    E0, S0, moved = evaluated(eyes), evaluated(skin), {}
    for _ in range(FOLLOW_ROUNDS):
        for yaw, pitch in LOOKS:
            S = lids_following(skin, S0, yaw, pitch)
            total, vals = clearing(turned(arm, E0, eyes_of, yaw, pitch), S, faces, parts), follow_values(yaw, pitch)
            for name, v in vals.items():
                d = (
                    total
                    * own_side(name, S)
                    * v
                    / sum(x * x for k, x in vals.items() if k.endswith('Left') == name.endswith('Left'))
                )
                store(skin, name, d)
                moved[name] = moved.get(name, 0) + d
    return max([float(np.linalg.norm(m, axis=1).max()) for m in moved.values()] + [0.0])


def follow_values(yaw, pitch):
    """The follow keys' values for a look (yaw toward +x, pitch up), each side's own: toward +x is Out for the Left
    eye (the +x one) and In for the Right."""
    out = {}
    for side, ways in (('Left', ('Out', 'In')), ('Right', ('In', 'Out'))):
        if pitch:
            out[FOLLOW_KEY + ('Up' if pitch > 0 else 'Down') + side] = abs(pitch) / LID_TURN
        if yaw:
            out[FOLLOW_KEY + ways[yaw < 0] + side] = abs(yaw) / YAW_TURN
    return out


def lids_following(skin, S0, yaw, pitch):
    """The skin's points in a look: S0 with the lid follow keys on for it (none on a head without them)."""
    keys, n, S = skin.data.shape_keys.key_blocks if skin.data.shape_keys else {}, len(S0), S0.copy()
    for name, v in follow_values(yaw, pitch).items():
        k = keys.get(name)
        if k is not None:
            S += v * (key_co(k, n) - key_co(k.relative_key, n))
    return S


def ball(P):
    """The least squares sphere through P: its centre."""
    q = np.linalg.lstsq(np.c_[2 * P, np.ones(len(P))], (P**2).sum(1), rcond=None)[0]
    return q[:3]


def eye_points(eyes, bone):
    """The eye's own points (tied to bone at over half) and its drawn ones (on a face), as boolean masks."""
    gi = eyes.vertex_groups[bone].index
    mine = np.array([any(g.group == gi and g.weight > 0.5 for g in v.groups) for v in eyes.data.vertices])
    drawn = np.zeros(len(mine), bool)
    for p in eyes.data.polygons:
        drawn[list(p.vertices)] = True
    return mine, mine & drawn


def kabsch(A, B):
    """The turn that best carries the points A onto B (both centred on their own middles)."""
    U, _, Vt = np.linalg.svd((A - A.mean(0)).T @ (B - B.mean(0)))
    D = np.diag([1.0, 1.0, np.sign(np.linalg.det(Vt.T @ U.T))])
    return Vt.T @ D @ U.T


def fix_joint(arm, bone, c):
    """Moves the bone's rest (head and tail alike) so its joint stands on c; returns the move in metres."""
    inv = arm.matrix_world.inverted()
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode='EDIT')
    eb = arm.data.edit_bones[bone]
    d = (inv @ Vector(c)) - eb.head
    eb.head, eb.tail = eb.head + d, eb.tail + d
    bpy.ops.object.mode_set(mode='OBJECT')
    return float(d.length)


def fix_shapes(eyes, mine, drawn, side, turns):
    """Each look shape of the eye remade as a true turn about its resting ball's centre, without its slide, and the
    turn it makes kept in turns[name] as (yaw, pitch) in degrees for its lids (L1514: kept only where no more points
    came out, the old sliding shapes stayed, with lids that did not follow, and a turn about the posed centre on the
    resting points slid the eye .4 to .6 mm; face tracking's look shapes scored .348 centred and 0 clear)."""
    keys, n = eyes.data.shape_keys.key_blocks, len(eyes.data.vertices)
    for name in LOOK_SHAPES:
        k = keys.get(name + side)
        if k is None:
            continue
        B, K = key_co(k.relative_key, n), key_co(k, n)
        at, R = ball(B[drawn]), kabsch(B[mine], K[mine])
        K[mine] = (B[mine] - at) @ R.T + at
        k.data.foreach_set('co', K.ravel())
        x, y, z = R @ np.array([0.0, -1.0, 0.0])
        turns[k.name] = (float(np.degrees(np.arctan2(x, -y))), float(np.degrees(np.arcsin(np.clip(z, -1.0, 1.0)))))


def with_follow(o, name, yaw, pitch):
    """The look shape name on o made its relative key plus the lid follow keys' moves for its turn, own side only."""
    keys, n = o.data.shape_keys.key_blocks, len(o.data.vertices)
    k = keys.get(name)
    if k is None:
        return
    K = key_co(k.relative_key, n)
    for key, v in follow_values(yaw, pitch).items():
        f = keys.get(key)
        if f is not None and key.endswith('Left') == name.endswith('Left'):
            K += v * (key_co(f, n) - key_co(f.relative_key, n))
    k.data.foreach_set('co', K.ravel())
    o.data.update()


def lids_with_shapes(H, turns):
    """Each face tracking look shape's lids made to follow its eye (the follow keys for its turn) and cleared of the
    eye at full, FOLLOW_ROUNDS times (L1514)."""
    for name, (yaw, pitch) in turns.items():
        for o in [H.skin] + [bpy.data.objects.get(r) for r in RIDERS]:
            if o is not None and o.data.shape_keys:
                with_follow(o, name, yaw, pitch)
        for _ in range(FOLLOW_ROUNDS):
            set_values({**H.vals, name: 1.0})
            S = evaluated(H.skin)
            store(H.skin, name, clearing(evaluated(H.eyes), S, H.faces, H.parts) * own_side(name, S))
        set_values(H.vals)


def covered(E, rows, tree):
    """The share of an eye's front points that skin covers from the front viewer."""
    hit = [tree.ray_cast(Vector(E[i]) + FRONT * STEP, FRONT, COVER)[0] is not None for i in rows]
    return float(np.mean(hit)) if hit else 0.0


def looks(arm, eyes, skin, faces, parts, eyes_of):
    """Every look by bone, the lids following it (L1508): the worst centre move and the eye points out."""
    E0, S0 = evaluated(eyes), evaluated(skin)
    drift, out = {}, {}
    for yaw, pitch in LOOKS:
        R, E, S = turn(yaw, pitch), turned(arm, E0, eyes_of, yaw, pitch), lids_following(skin, S0, yaw, pitch)
        for bone, (_, drawn) in eyes_of.items():
            j = np.array(arm.matrix_world @ arm.data.bones[bone].head_local)
            c = ball(E0[drawn])
            drift['%s %+g %+g' % (bone, yaw, pitch)] = float(np.linalg.norm((c - j) @ R.T + j - c))
        out['bone %+g %+g' % (yaw, pitch)] = seen((E, S), faces, parts)
    return drift, out


def shape_looks(vals, eyes, skin, faces, parts, eyes_of):
    """Every look shape at full (on the eyes and the skin alike): the worst centre move and the points out."""
    drift, out = {}, {}
    for name in LOOK_SHAPES:
        for side in ('Left', 'Right'):
            set_values({**vals, name + side: 1.0})
            E, S = evaluated(eyes), evaluated(skin)
            for _, drawn in eyes_of.values():
                if (E[drawn][:, 0].mean() > 0) == (side == 'Left'):
                    set_values(vals)
                    c0 = ball(evaluated(eyes)[drawn])
                    drift[name + side] = float(np.linalg.norm(ball(E[drawn]) - c0))
            out[name + side] = seen((E, S), faces, parts)
    set_values(vals)
    return drift, out


def winks(vals, eyes, skin, faces, parts):
    """Each eye's blink at full alone: the shut eye's covered share, the other's change, and the points out."""
    rows = []
    for M, c, n, _ in parts:
        d = M[:n] @ evaluated(eyes) - c
        rows.append(np.nonzero(-d[:, 1] / np.maximum(np.linalg.norm(d, axis=1), 1e-9) > FRONT_COS)[0])

    def shares():
        """Each eye's covered share from the front with the values now on, and the points read."""
        E, S = evaluated(eyes), evaluated(skin)
        tree = BVHTree.FromPolygons([Vector(v) for v in S], faces)
        return [covered(M[:n] @ E, r, tree) for (M, _, n, _), r in zip(parts, rows)], (E, S)

    base, _ = shares()
    rep = {}
    for k, side in enumerate(('Right', 'Left')):
        set_values({**vals, BLINK + side: 1.0})
        cov, pts = shares()
        mine = 1 - k
        rep[side] = {'shut': cov[mine], 'other': abs(cov[k] - base[k]), 'out': seen(pts, faces, parts, bare=True)}
    set_values(vals)
    return rep


def centre(drift):
    """A centre score from the worst drift of the looks read: 1 when it does not move, 0.90 at DRIFT_DEV."""
    return round(max(0.0, 1 - 0.1 * max(list(drift.values()) + [0.0]) / DRIFT_DEV), 3)


def scored(rep):
    """The scores the gate holds from the readings: the bone looks a game turns, and apart from them the eyes' own look
    shapes, which only face tracking puts on (L1508)."""
    w = rep['winks'].values()
    return {
        'eye look centre': centre(rep['bone drift']),
        'eye looks clear of the lids': 0.0 if any(rep['bone out'].values()) else 1.0,
        'lids follow a look': 1.0 if rep['lids follow'] and rep.get('follow push mm', 0) <= 1000 * FOLLOW_MOST else 0.0,
        'look shapes centre': centre(rep['shape drift']),
        'look shapes clear of the lids': 0.0 if any(rep['shape out'].values()) else 1.0,
        'head still in a look': 0.0 if rep['skin tied'] else 1.0,
        'winks': 1.0 if all(x['shut'] >= SHUT and x['other'] <= OPEN_KEEP and not x['out'] for x in w) else 0.0,
    }


def open_head(path, values):
    """The head's parts with the pose's values on (the look and blink shapes not named held at 0), or None."""
    bpy.ops.wm.open_mainfile(filepath=path)
    skin, eyes = bpy.data.objects.get('body'), bpy.data.objects.get('eyes')
    arm = next((o for o in bpy.data.objects if o.type == 'ARMATURE'), None)
    if skin is None or eyes is None or arm is None or not eyes.vertex_groups:
        return None
    vals = {**json.load(open(values)), CLEAR_KEY: 1.0}
    vals.update({n + s: 0.0 for n in LOOK_SHAPES + (BLINK,) for s in ('Left', 'Right') if n + s not in vals})
    set_values(vals)
    eyes_of = {g.name: eye_points(eyes, g.name) for g in eyes.vertex_groups if g.name in arm.data.bones}
    faces = [tuple(p.vertices) for p in skin.data.polygons]
    return SimpleNamespace(
        skin=skin, eyes=eyes, arm=arm, vals=vals, eyes_of=eyes_of, faces=faces, parts=eye_parts(eyes)
    )


def fix_eye(H, bone, rep, fix, turns):
    """One eye: its joint read (and with fix set on its centre), its look shapes remade and its lid follow keys made."""
    mine, drawn = H.eyes_of[bone]
    c = ball(evaluated(H.eyes)[drawn])
    rep['joint_mm'][bone] = round(
        1000 * float(np.linalg.norm(np.array(H.arm.matrix_world @ H.arm.data.bones[bone].head_local) - c)), 2
    )
    if not fix:
        return
    if rep['joint_mm'][bone] > 1000 * JOINT_NEAR:
        rep['moved_mm'][bone] = round(1000 * fix_joint(H.arm, bone, c), 2)
    if H.eyes.data.shape_keys:
        fix_shapes(H.eyes, mine, drawn, 'Left' if c[0] > 0 else 'Right', turns)
    E = evaluated(H.eyes)[drawn]
    for o in [H.skin] + [bpy.data.objects.get(n) for n in RIDERS]:
        if o is not None and o.data.shape_keys:
            make_follow(o, c, float(np.median(np.linalg.norm(E - c, axis=1))), 'Left' if c[0] > 0 else 'Right')


def read_all(H, rep):
    """Every look and wink read into rep, with its scores."""
    rep['skin tied'] = sorted(g.name for g in H.skin.vertex_groups if g.name in H.eyes_of)
    keys = H.skin.data.shape_keys.key_blocks if H.skin.data.shape_keys else []
    rep['lids follow'] = sorted(k.name for k in keys if k.name.startswith(FOLLOW_KEY))
    rep['bone drift'], rep['bone out'] = looks(H.arm, H.eyes, H.skin, H.faces, H.parts, H.eyes_of)
    rep['shape drift'], rep['shape out'] = shape_looks(H.vals, H.eyes, H.skin, H.faces, H.parts, H.eyes_of)
    rep['winks'] = winks(H.vals, H.eyes, H.skin, H.faces, H.parts)
    rep['scores'] = scored(rep)


def main(argv):
    """Fixes (with --fix) and scores every look and wink into out.json."""
    fix = '--fix' in argv
    argv = [a for a in argv if a != '--fix']
    H = open_head(argv[0], argv[1])
    if H is None:
        print('eyelook: no skin, eyes or armature in %s' % argv[0])
        return 2
    rep, turns = {'joint_mm': {}, 'moved_mm': {}}, {}
    for bone in H.eyes_of:
        fix_eye(H, bone, rep, fix, turns)
    set_values(H.vals)
    if fix and H.skin.data.shape_keys:
        rep['follow push mm'] = round(1000 * clear_follow(H.arm, H.eyes, H.skin, H.faces, H.parts, H.eyes_of), 2)
        lids_with_shapes(H, turns)
        rep['shape turns'] = {k: [round(float(a), 1) for a in v] for k, v in turns.items()}
    read_all(H, rep)
    with open(argv[2], 'w', encoding='utf-8') as fo:
        json.dump(rep, fo, indent=1)
    print('eyelook: joints %s mm, moved %s, scores %s' % (rep['joint_mm'], rep['moved_mm'], rep['scores']))
    if fix:
        set_values({})
        bpy.context.preferences.filepaths.save_version = 0
        bpy.ops.wm.save_mainfile()
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[sys.argv.index('--') + 1 :]))
