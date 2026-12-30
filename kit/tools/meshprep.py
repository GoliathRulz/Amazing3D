"""tools/meshprep.py (L1070) - ANY MODEL INTO THE KIT: a model the kit did not carve (a TripoSG shape, a download, a
sculpt) is stood in the kit's frame and written as a carve folder, so tools/joints.py, rig/skel.py and the rest of the
rig run on it as on a carve.

the owner 2026-12-02 (queued), approved 2026-12-11 12:51Z as phase 3 of the Amazing3D scope plan: a rigging studio that
"rigs any Amazing3D model", down to the fingers, with added bones and moves. Every rigging tool in the kit read
carve.obj, written by tools/carve.py in one frame; a model from anywhere else could not be rigged. This is step one.

    python3 tools/meshprep.py <model.glb|obj> <out_dir> [--height 1.75] [--up y|z] [--faces +z|-z|+x|-x|-y|+y]
        [--keep-scale] [--weld 0.0005] [--pitch 0] [--yaw 0]

The model is joined into one mesh (every node at its place), turned so its up axis is up and it faces the kit's front,
scaled to --height metres (unless --keep-scale), stood with its lowest point on the floor and its middle on the centre
line, its close points welded, and written as <out_dir>/carve.obj (the kit's carve file: x, z, -y, as tools/joints.py
reads it) with <out_dir>/meshprep.json (the turn, the scale, the move, the size, the counts). glTF and TripoSG are Y up
facing +Z: the defaults. --pitch and --yaw (degrees, for a Y up model facing +Z only) turn it first, by the fit
tools/shapepick.py found, so a shape that leans stands as the art does (L1231). Needs numpy, trimesh. Exit 0, 2 on bad arguments or an empty model.
"""

import os
import sys
import json
import argparse
import numpy as np
import trimesh

ap = argparse.ArgumentParser(description='Stand any model in the kit frame as a carve folder (L1070).')
ap.add_argument('model')
ap.add_argument('out')
ap.add_argument('--height', type=float, default=1.75)
ap.add_argument('--up', choices=('y', 'z'), default='y')
ap.add_argument('--faces', choices=('+z', '-z', '+x', '-x', '+y', '-y'), default='+z')
ap.add_argument('--keep-scale', action='store_true')
ap.add_argument('--weld', type=float, default=0.0005)
ap.add_argument('--pitch', type=float, default=0.0)
ap.add_argument('--yaw', type=float, default=0.0)
A = ap.parse_args()
if (A.pitch or A.yaw) and (A.up, A.faces) != ('y', '+z'):
    print('--pitch and --yaw need a Y up model facing +Z', file=sys.stderr)
    sys.exit(2)

m = trimesh.load(A.model, force='mesh', process=False)
V = np.asarray(m.vertices, float)
F = np.asarray(m.faces, int)
if not len(V) or not len(F):
    print('the model has no faces', file=sys.stderr)
    sys.exit(2)
ax = {'x': 0, 'y': 1, 'z': 2}
up = ax[A.up]
fa = ax[A.faces[1]]
fs = 1.0 if A.faces[0] == '+' else -1.0
if fa == up:
    print('--faces cannot be the up axis', file=sys.stderr)
    sys.exit(2)
U = np.zeros(3)
U[up] = 1.0
Fd = np.zeros(3)
Fd[fa] = fs
Lx = np.cross(
    U, Fd
)
R = np.stack([Lx, -Fd, U])
if np.linalg.det(R) <= 0:
    print(
        'meshprep: the turn mirrors the model (det %.0f): a mirror swaps left and right and turns every face inside out'
        % np.linalg.det(R),
        file=sys.stderr,
    )
    sys.exit(2)
cx, sx, cy, sy = (f(np.radians(a)) for a in (A.pitch, A.yaw) for f in (np.cos, np.sin))
R = (
    R @ np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]]) @ np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
)
P = V @ R.T
H0 = np.ptp(P[:, 2])
s = 1.0 if A.keep_scale else A.height / max(1e-9, H0)
P *= s
mv = np.array([-(P[:, 0].min() + P[:, 0].max()) / 2, -(P[:, 1].min() + P[:, 1].max()) / 2, -P[:, 2].min()])
P += mv
if A.weld > 0:
    key = np.round(P / A.weld).astype(np.int64)
    _, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
    P = P[first]
    F = inv.reshape(-1)[F]
    F = F[(F[:, 0] != F[:, 1]) & (F[:, 1] != F[:, 2]) & (F[:, 0] != F[:, 2])]
os.makedirs(A.out, exist_ok=True)
with open(os.path.join(A.out, 'carve.obj'), 'w') as o:
    o.write('# tools/meshprep.py from %s\n' % os.path.basename(A.model))
    o.write(''.join('v %.6f %.6f %.6f\n' % (x, z, -y) for x, y, z in P))
    o.write(''.join('f %d %d %d\n' % (a + 1, b + 1, c + 1) for a, b, c in F))
look = None
try:
    src_scene = trimesh.load(A.model, process=False)
    parts = src_scene.dump() if isinstance(src_scene, trimesh.Scene) else [src_scene]
    out_scene = trimesh.Scene()
    for i, g in enumerate(parts):
        if not hasattr(g, 'faces') or not len(g.faces):
            continue
        g = g.copy()
        K = (np.asarray(g.vertices, float) @ R.T) * s + mv
        g.vertices = np.c_[
            K[:, 0], K[:, 2], -K[:, 1]
        ]
        out_scene.add_geometry(g, geom_name='part%03d' % i)
    if len(out_scene.geometry):
        look = os.path.join(A.out, 'look.glb')
        out_scene.export(look)
except (
    Exception
) as err:
    print('meshprep: no look.glb (%s): tools/meshblend.py will use a plain material' % err)
rep = dict(
    model=A.model,
    look=os.path.basename(look) if look else None,
    up=A.up,
    faces=A.faces,
    pitch=A.pitch,
    yaw=A.yaw,
    turn=R.tolist(),
    scale=round(s, 6),
    move=np.round(mv, 6).tolist(),
    size=np.round(np.ptp(P, 0), 4).tolist(),
    points=int(len(P)),
    faces_count=int(len(F)),
)
json.dump(rep, open(os.path.join(A.out, 'meshprep.json'), 'w'), indent=1)
print(
    '%s: %d points, %d faces, %.3f x %.3f x %.3f m (scale %.4f)'
    % (os.path.join(A.out, 'carve.obj'), len(P), len(F), *np.ptp(P, 0), s)
)
