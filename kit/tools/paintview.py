import os
import bpy
import sys
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'rig'))
from formula import formula

a = sys.argv[sys.argv.index('--') + 1 :]
blend, expr, view = a[0], a[1], int(a[2])
reread = '--reread' in a
shift = np.array([float(v) for v in a[a.index('--shift') + 1].split(',')]) if '--shift' in a else np.zeros(3)
only = a[a.index('--only') + 1].split(',') if '--only' in a else None
bpy.ops.wm.open_mainfile(filepath=blend)
for ob in [
    o
    for o in bpy.data.objects
    if o.type == 'MESH' and 'paint_at' in o.data.attributes and (only is None or o.name in only)
]:
    me = ob.data
    n = len(me.vertices)
    P = np.zeros(n * 3)
    me.vertices.foreach_get('co', P)
    P = P.reshape(-1, 3)
    N = np.zeros(n * 3)
    me.vertices.foreach_get('normal', N)
    N = N.reshape(-1, 3)
    A = np.zeros(n * 3)
    me.attributes['paint_at'].data.foreach_get('vector', A)
    A = A.reshape(-1, 3)
    Q = P if reread else A
    m = np.asarray(
        formula(
            expr,
            {'np': np, 'abs': np.abs},
            {'x': Q[:, 0], 'y': Q[:, 1], 'z': Q[:, 2], 'nx': N[:, 0], 'ny': N[:, 1], 'nz': N[:, 2]},
        ),
        bool,
    )
    if not m.any():
        continue
    if reread:
        A[m] = P[m] + shift
        me.attributes['paint_at'].data.foreach_set('vector', A.ravel())
    if 'paint_n' in me.attributes:
        B = np.zeros(n * 3)
        me.attributes['paint_n'].data.foreach_get('vector', B)
        B = B.reshape(-1, 3)
        r = np.radians(view)
        B[m] = (np.sin(r), 0.0, 0.0) if view in (90, 270) else (0.0, -np.cos(r), 0.0)
        me.attributes['paint_n'].data.foreach_set('vector', B.ravel())
    for t in (0, 90, 180, 270, 330):
        nm = 'vis_%d' % t
        if nm in me.attributes:
            V = np.zeros(n)
            me.attributes[nm].data.foreach_get('value', V)
            V[m] = 1.0 if t == view else 0.0
            me.attributes[nm].data.foreach_set('value', V)
    me.update()
    print(
        'paintview: %s, %d of %d points from view %d alone%s'
        % (ob.name, m.sum(), n, view, ', re-read at their place' if reread else '')
    )
bpy.ops.wm.save_mainfile(filepath=blend)
