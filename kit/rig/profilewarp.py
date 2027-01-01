"""rig/profilewarp.py - moves the face's profile onto the art's outline by the moves tools/profilematch.py measured
(L1460). Run inside Blender's Python (bpy).

    python3 rig/profilewarp.py -- <in.blend> <out.blend> <profile-gaps.json>

profile-gaps.json holds the head's profile edge points ("points": [along the side view's axis, height], metres), each
one's move to the art's nearest edge ("moves", metres), the view's turn ("axis_yaw", 90 or 270, or a few degrees off
it when the camera stands level with the eyes) and eye corner to chin height ("h"). Every vertex of every mesh takes
the moves of the edge points near it in the side view (a bell SIGMA wide, eased to nothing farther off), in full on
the face's middle line and eased off to the sides (SPREAD): the profile, the chin's underside included, moves as one soft sheet and nothing behind it, and the front view keeps its
width. An up or down move (under the jaw) eases off over the narrower UP_SPREAD, so
only the chin's middle is lifted and the jaw line seen from the front stays one curve (L1463). The eyes, teeth and tongue (RIGID) move whole by their own points' mean move, so they keep their shape; the
lashes follow the skin. Every shape key moves the same, so the dials still work on top.

Flow: open the blend, weigh each point's move from the edge points near it, move every mesh, save.
Works with: tools/profilematch.py (measures the moves and runs this), tools/facemake.py (step_match).
"""

import json
import sys

import bpy
import numpy as np
from mathutils import Vector

SPREAD = 0.55
UP_SPREAD = 0.2
SIGMA = 0.07
CHUNK = 4096
RIGID = ('eyes', 'teeth', 'tongue')


def field(P, gaps):
    """The move (metres, world) of each world point in P."""
    h, r = gaps['h'], np.radians(gaps['axis_yaw'])
    xa = np.array([np.cos(r), np.sin(r), 0.0])
    E, mv = np.asarray(gaps['points']), np.asarray(gaps['moves'])
    out = np.zeros_like(P)
    for i in range(0, len(P), CHUNK):
        q = np.stack([P[i : i + CHUNK] @ xa, P[i : i + CHUNK, 2]], 1)
        d2 = ((q[:, None, :] - E[None, :, :]) ** 2).sum(2)
        w = np.exp(-d2 / (2 * (SIGMA * h) ** 2))
        m = (w @ mv) / np.maximum(w.sum(1), 1.0)[:, None]
        x = np.abs(P[i : i + CHUNK, 0])
        wx = np.exp(-((x / (SPREAD * h)) ** 2))[:, None]
        wz = np.exp(-((x / (UP_SPREAD * h)) ** 2))[:, None]
        out[i : i + CHUNK] = m[:, :1] * xa[None, :] * wx + m[:, 1:] * np.array([0.0, 0.0, 1.0]) * wz
    return out


def warp(ob, gaps):
    """Every point of one mesh, and every shape key, moved; returns the most any point moved (metres)."""
    if not len(ob.data.vertices):
        return 0.0
    P = np.array([ob.matrix_world @ v.co for v in ob.data.vertices])
    D = field(P, gaps)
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
    gaps = json.load(open(a[2]))
    most = max(warp(ob, gaps) for ob in bpy.data.objects if ob.type == 'MESH')
    print('profilewarp: the most a point moved %.4f m' % most)
    bpy.ops.wm.save_as_mainfile(filepath=a[1])


main()
