"""tools/regionredo.py (L1068) - PARTIAL REDO: one region of a shape (a hand, a glove, a hat, a face part) is taken out and
a new part put in its place, and nothing outside that region moves.

the owner 2026-12-11 12:51Z approved the Amazing3D scope plan, phase 2 (Hyper3D's Partial Edit / Partial Redo, done our
way). a character's TripoSG gloves came out as mittens; the build PC's one-off glove_swap.py cut her right glove out of the front
view, ran that one picture through TripoSG, scaled it to the art, mirrored it for the left hand, cut the old gloves away
and set the new ones on the old cuffs (12-11). a character's head graft and back graft (tools/graft.py, tools/graftback.py)
were the same idea by hand. This is that, once, for any part and any shape.

    python3 tools/regionredo.py <base.glb|obj> <part.glb|obj> <out.glb> --region "<expr over x, y, z>"
        [--fit top|bottom|centre|none] [--size height|box|none] [--mirror x] [--clear 0.012] [--keep-near "<expr>"]
        [--json out.json]

Everything is in the base's own frame (TripoSG: Y up, the figure faces +Z, the viewer's right +X). The region is a
numpy expression over the base's points (x, y, z and np only), for example a character's right glove
"(x < -0.44) & (y < 0.099)". The steps:
  1. cut: every base face with a point in the region goes; then every face within --clear of the new part (a piece of
     the old shape left inside or against it), unless --keep-near says to keep it (a pouch beside a glove).
  2. fit (unless --fit none): the part is sized to the cut region (--size height: its height to the region's height;
     box: its three sizes to the region's box; none: as it is) and placed on the region (--fit top: tops level and
     centred on the ring of points in the region's top 15%, as a glove's cuff meets its old cuff; bottom: soles level
     and centred on the bottom ring; centre: box centres on each other). A part already in place takes --fit none.
  3. --mirror x: the part is also put, mirrored across x = 0, on the mirrored region (the other hand), the same way.
  4. the check: every base point outside the region and the cleared faces is in the result unchanged, to the last bit.
     A point moved fails (exit 3): a partial redo never touches what was not asked.
Writes <out> as one scene with two nodes, `base` (the base after the cut) and `part` (the new part or parts), and
--json (default beside <out>): the cut and kept counts, the fit, and the check. Run tools/shapepick.py or
tools/shapetrim.py --check on the result before showing it. Exit 0 passed, 3 the check failed, 2 bad arguments.
Needs numpy, scipy, trimesh.
"""

import os
import sys
import json
import argparse
import numpy as np
import trimesh
from scipy.spatial import cKDTree

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'rig'))
from formula import formula

ap = argparse.ArgumentParser(description='Redo one region of a shape (L1068).')
ap.add_argument('base')
ap.add_argument('part')
ap.add_argument('out')
ap.add_argument('--region', required=True)
ap.add_argument('--fit', choices=('top', 'bottom', 'centre', 'none'), default='top')
ap.add_argument('--size', choices=('height', 'box', 'none'), default='height')
ap.add_argument('--mirror', choices=('x',), default=None)
ap.add_argument('--clear', type=float, default=0.012)
ap.add_argument('--keep-near', default=None)
ap.add_argument('--json', default=None)
A = ap.parse_args()


def load(p):
    m = trimesh.load(p, force='mesh', process=False)
    return np.asarray(m.vertices, float), np.asarray(m.faces, int)


def where(expr, V):
    try:
        r = formula(expr, {'x': V[:, 0], 'y': V[:, 1], 'z': V[:, 2], 'np': np})
    except Exception as e:
        print('bad expression %r: %s' % (expr, e), file=sys.stderr)
        sys.exit(2)
    r = np.broadcast_to(np.asarray(r, bool), (len(V),))
    return r.copy()


BV, BF = load(A.base)
PV, PF = load(A.part)
inR = where(A.region, BV)
if not inR.any():
    print('the region holds no point of the base', file=sys.stderr)
    sys.exit(2)
regions = [inR]
if A.mirror == 'x':
    regions.append(
        where(A.region, BV * [-1, 1, 1])
    )


def fitted(PV, reg, flip):
    P = PV * ([-1, 1, 1] if flip else [1, 1, 1])
    if A.fit == 'none':
        return P, None
    R = BV[reg]
    rlo, rhi = R.min(0), R.max(0)
    plo, phi = P.min(0), P.max(0)
    if A.size == 'height':
        s = np.full(3, (rhi[1] - rlo[1]) / max(1e-9, phi[1] - plo[1]))
    elif A.size == 'box':
        s = (rhi - rlo) / np.maximum(1e-9, phi - plo)
    else:
        s = np.ones(3)
    pc = (plo + phi) / 2
    rc = (rlo + rhi) / 2
    Q = (P - pc) * s
    qlo, qhi = Q.min(0), Q.max(0)
    t = rc.copy()
    band = 0.15 * (rhi[1] - rlo[1])
    if A.fit == 'top':
        ring = R[R[:, 1] > rhi[1] - band]
        t[[0, 2]] = ring[:, [0, 2]].mean(0)
        t[1] = rhi[1] - qhi[1]
    elif A.fit == 'bottom':
        ring = R[R[:, 1] < rlo[1] + band]
        t[[0, 2]] = ring[:, [0, 2]].mean(0)
        t[1] = rlo[1] - qlo[1]
    return Q + t, dict(scale=np.round(s, 4).tolist(), centre=np.round(t, 4).tolist())


parts, fits = [], []
for i, reg in enumerate(regions):
    P, f = fitted(PV, reg, i == 1)
    parts.append(P)
    fits.append(f)

cutV = np.zeros(len(BV), bool)
for reg in regions:
    cutV |= reg
cutF = cutV[BF].any(1)
tree = cKDTree(np.concatenate(parts))
cen = BV[BF].mean(1)
near = tree.query(cen, k=1, distance_upper_bound=A.clear)[0] < A.clear
if A.keep_near:
    near &= ~where(A.keep_near, cen)
cutF |= near
keepF = BF[~cutF]
used = np.unique(keepF)
remap = -np.ones(len(BV), int)
remap[used] = np.arange(len(used))
NV = BV[used]
NF = remap[keepF]

PVall = np.concatenate(parts)
PFall = np.concatenate([PF + i * len(PV) for i in range(len(parts))])
scene = trimesh.Scene()
scene.add_geometry(trimesh.Trimesh(NV, NF, process=False), node_name='base', geom_name='base')
scene.add_geometry(trimesh.Trimesh(PVall, PFall, process=False), node_name='part', geom_name='part')
os.makedirs(os.path.dirname(os.path.abspath(A.out)), exist_ok=True)
scene.export(A.out)

back = trimesh.load(A.out, process=False)
g = back.geometry.get('base') if hasattr(back, 'geometry') else back
OV = np.asarray(g.vertices, float)
OF = np.asarray(g.faces, int)
d, ix = cKDTree(OV).query(BV[used], k=1)
touched = int((d > 0).sum())


def rows(F):
    F = np.sort(F, 1)
    return F[np.lexsort(F.T[::-1])]


faces_same = touched == 0 and len(OF) == len(NF) and bool(np.array_equal(rows(ix[NF]), rows(OF)))
same = touched == 0 and faces_same
rep = dict(
    base=A.base,
    part=A.part,
    out=A.out,
    region=A.region,
    mirror=A.mirror,
    fit=A.fit,
    size=A.size,
    base_faces=int(len(BF)),
    cut_in_region=int(cutV[BF].any(1).sum()),
    cut_near_part=int((near & ~cutV[BF].any(1)).sum()),
    kept_faces=int(len(NF)),
    part_faces=int(len(PFall)),
    fits=fits,
    outside_unchanged=same,
    moved_points=touched,
    faces_same=faces_same,
)
jp = A.json or os.path.splitext(A.out)[0] + '.regionredo.json'
json.dump(rep, open(jp, 'w'), indent=1)
print(
    'cut %d faces in the region and %d near the part; kept %d; part %d faces; outside the region: %s'
    % (
        rep['cut_in_region'],
        rep['cut_near_part'],
        rep['kept_faces'],
        rep['part_faces'],
        'unchanged' if rep['outside_unchanged'] else '%d points MOVED' % touched,
    )
)
sys.exit(0 if rep['outside_unchanged'] else 3)
