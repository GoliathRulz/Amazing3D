"""tools/headwrap.py (L1074) - a finer head run joined onto a whole-body run of the same shape model, with no seam.

One character (2026-12-11): TripoSG's whole-body run (60k faces) has a soft, coarse face; its head-only run (80k
faces on the top third) has the face. Joining them with a voxel remesh broke the body. What held: subdivide the body
once, then pull every body point above the cut onto the head run's nearest surface, eased in over a band so the neck
has no step. Both runs must be the same model's, in its own frame (TripoSG: Y up, faces +Z).

    python tools/headwrap.py -- <body.glb|obj> <head.glb|obj> <out.obj> <cut_y> [--band 0.04] [--levels 1] [--margin 0.03]

cut_y is in the runs' own units (a character: 0.39), at least --margin over the head run's own bottom (L1107); --band the height over which the pull eases in. Writes out.obj in the
same frame (feed tools/meshprep.py or tools/bodyalign.py next). Needs bpy and trimesh.
"""

import sys
import numpy as np
import bpy
import trimesh

a = sys.argv[sys.argv.index('--') + 1 :]
if len(a) < 4:
    print(__doc__)
    sys.exit(2)
body, head, out, cut = a[0], a[1], a[2], float(a[3])


def opt(k, d):
    return float(a[a.index(k) + 1]) if k in a else d


BAND, LEVELS = opt('--band', 0.04), int(opt('--levels', 1))
bpy.ops.wm.read_factory_settings(use_empty=True)


def load(p, name):
    m = trimesh.load(p, force='mesh', process=False)
    me = bpy.data.meshes.new(name)
    me.from_pydata(np.asarray(m.vertices).tolist(), [], np.asarray(m.faces).tolist())
    me.update()
    ob = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(ob)
    return ob


B = load(body, 'body')
H = load(head, 'head')
hmin = min(v.co.y for v in H.data.vertices)
MARGIN = opt('--margin', 0.03)
if cut < hmin + MARGIN:
    sys.exit(
        "headwrap: the cut y %.3f is under the head run's own bottom (y %.3f) plus --margin %.2f: points there would fold onto its cut cap; cut at %.3f or higher (L1107)"
        % (cut, hmin, MARGIN, hmin + MARGIN)
    )
bpy.context.view_layer.objects.active = B
if LEVELS:
    m = B.modifiers.new('r', 'SUBSURF')
    m.subdivision_type = 'SIMPLE'
    m.levels = LEVELS
    bpy.ops.object.modifier_apply(modifier='r')
vg = B.vertex_groups.new(name='h')
n = 0
for v in B.data.vertices:
    w = min(1.0, max(0.0, (v.co.y - cut) / BAND))
    if w > 0:
        vg.add([v.index], w, 'REPLACE')
        n += 1
s = B.modifiers.new('s', 'SHRINKWRAP')
s.target = H
s.wrap_method = 'NEAREST_SURFACEPOINT'
s.vertex_group = 'h'
bpy.ops.object.modifier_apply(modifier='s')
P = np.array([v.co[:] for v in B.data.vertices])
F = [list(p.vertices) for p in B.data.polygons]
trimesh.Trimesh(P, F, process=False).export(out)
print('headwrap: %d body points pulled onto the head run above y %.3f; %d points written to %s' % (n, cut, len(P), out))
