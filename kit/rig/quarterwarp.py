"""rig/quarterwarp.py - moves the far cheek's outline onto a three-quarter art's by the moves tools/quartermatch.py
measured (L1462). Run inside Blender's Python (bpy).

    python3 rig/quarterwarp.py -- <in.blend> <out.blend> <quarter-moves.json>

quarter-moves.json holds the camera's sideways line toward the far cheek ("out", world, for the view's own side),
heights ("z", metres, top down) and the outline's move at each ("d", metres, more than 0 outward). Both cheeks move
alike, the second by the line mirrored across the face's middle. A point moves in full within NEAR of the far
outline at its height, eased to nothing EASE further in, and not at all within MID of the face's middle line, so the
profile the side step fitted stays. Above the eyes the move goes straight back instead (L1495), so the painted brow
keeps its place seen from the front. Eyes, teeth and tongue (RIGID) move whole by their points' mean move. Every
shape key moves the same.

Flow: open the blend, find the body's far outline at each height, weigh each point by its depth behind it, move.
Works with: tools/quartermatch.py (measures and runs this), tools/facemake.py (step_match).
"""

import json
import sys

import bpy
import numpy as np
from mathutils import Vector

NEAR = 0.004
EASE = 0.018
MID = 0.004
MID_EASE = 0.014
BAND = 0.004
RIGID = ('eyes', 'teeth', 'tongue')
BODY = 'body'
BROW_EASE = 0.006
DEPTH_MOST = 0.008
EYES = 'eyes'


def smoothstep(t):
    """A soft 0 to 1 ease of t, held within 0 and 1."""
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3 - 2 * t)


def reach(B, o, side, zs):
    """The far outline's depth along o at each height zs: the body's furthest point on that side near that height."""
    u = B @ o
    on = B[:, 0] * side > 0
    out = np.full(len(zs), -9.0)
    for i, z in enumerate(zs):
        near = on & (np.abs(B[:, 2] - z) < BAND)
        if near.any():
            out[i] = u[near].max()
    return out


def field(P, B, m, brow=None):
    """The move (metres, world) of each world point in P, both cheeks alike; points above height brow (the eyeballs'
    top) go straight back (L1495), the outline's move along the sideways line the same."""
    o = np.asarray(m['out'], float)
    t = np.zeros(len(P)) if brow is None else smoothstep((P[:, 2] - brow + BROW_EASE) / BROW_EASE)
    zs, d = np.asarray(m['z'], float), np.asarray(m['d'], float)
    lo = np.argsort(zs)
    D = np.zeros_like(P)
    for side in (1.0, -1.0):
        os_ = o if np.sign(o[0]) == side else o * np.array([-1.0, 1.0, 1.0])
        U = reach(B, os_, side, zs)
        top = np.interp(P[:, 2], zs[lo], U[lo])
        w = smoothstep(1 - (top - P @ os_ - NEAR) / EASE)
        w = w * smoothstep((P[:, 0] * side - MID) / MID_EASE)
        s = np.interp(P[:, 2], zs[lo], d[lo], left=0.0, right=0.0) * w
        back = np.clip(s * t / max(abs(os_[1]), 0.1), -DEPTH_MOST, DEPTH_MOST)
        D += np.outer(s * (1 - t), os_) + np.outer(back, [0.0, np.sign(os_[1]), 0.0])
    return D


def warp(ob, B, m, brow=None):
    """Every point of one mesh, and every shape key, moved; returns the most any point moved (metres)."""
    if not len(ob.data.vertices):
        return 0.0
    P = np.array([ob.matrix_world @ v.co for v in ob.data.vertices])
    D = field(P, B, m, brow)
    if ob.name.startswith(RIGID):
        D[:] = D.mean(0)
    inv = ob.matrix_world.to_3x3().inverted()
    keys = ob.data.shape_keys.key_blocks if ob.data.shape_keys else []
    for v, d in zip(ob.data.vertices, D):
        if not d.any():
            continue
        step = inv @ Vector(d)
        v.co += step
        for k in keys:
            k.data[v.index].co += step
    return float(np.linalg.norm(D, axis=1).max())


def main():
    """Opens the blend, warps every mesh by the moves and saves it."""
    a = sys.argv[sys.argv.index('--') + 1 :]
    bpy.ops.wm.open_mainfile(filepath=a[0])
    m = json.load(open(a[2]))
    body = bpy.data.objects[BODY]
    B = np.array([body.matrix_world @ v.co for v in body.data.vertices])
    eyes = bpy.data.objects.get(EYES)
    brow = max((eyes.matrix_world @ v.co)[2] for v in eyes.data.vertices) if eyes and eyes.data.vertices else None
    most = max(warp(ob, B, m, brow) for ob in bpy.data.objects if ob.type == 'MESH')
    print('quarterwarp: the most a point moved %.4f m' % most)
    bpy.ops.wm.save_as_mainfile(filepath=a[1])


main()
