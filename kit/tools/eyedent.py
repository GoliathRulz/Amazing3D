import bpy
import sys
import json
import os
import shutil
import numpy as np

a = sys.argv[sys.argv.index('--') + 1 :]
bf, cd, H, eyes = a[0], a[1], float(a[2]), a[3]
deep = float(a[a.index('--deep') + 1]) if '--deep' in a else 0.7
if not os.path.exists(bf + '.orig'):
    shutil.copy(bf, bf + '.orig')
bpy.ops.wm.open_mainfile(filepath=bf)
ob = bpy.data.objects['body']
me = ob.data
pj = json.load(open(os.path.join(cd, 'proj.json')))
k, cf = pj['front'][0], pj['front'][1]
L = np.zeros(len(me.vertices) * 3)
me.vertices.foreach_get('co', L)
L = L.reshape(-1, 3)
M = np.array(ob.matrix_world)
P = L @ M[:3, :3].T + M[:3, 3]
for e in [q for q in eyes.split(';') if q]:
    px, py, hw, hh = [float(v) for v in e.split(',')]
    w = hw / k
    h = hh / k
    x = (px - cf) / k
    z = H - py / k
    s = (np.abs(P[:, 0] - x) < max(0.01, w * 0.3)) & (np.abs(P[:, 2] - z) < max(0.01, h * 0.3))
    r = 0.01
    while s.sum() < 5:
        r *= 1.5
        s = (np.abs(P[:, 0] - x) < r) & (np.abs(P[:, 2] - z) < r)
    p = P[s][np.argmin(P[s, 1])]
    nb = P[np.linalg.norm(P - p, axis=1) < max(w, h) * 1.2]
    q = nb - nb.mean(0)
    n = np.linalg.svd(q, full_matrices=False)[2][2]
    if n[1] > 0:
        n = -n
    n /= np.linalg.norm(n)
    u = np.cross([0, 0, 1], n)
    u /= np.linalg.norm(u)
    v = np.cross(n, u)
    d = P - p
    rr = ((d @ u) / (w * 1.5)) ** 2 + ((d @ v) / (h * 1.5)) ** 2
    m = (rr < 1) & (d @ n > -max(w, h) * 1.2)
    f = (1 - rr[m]) ** 2
    P[m] -= np.outer(f * deep * w, n)
    print(
        'dentb: %d points sunk up to %.3f m at %s n %s'
        % (m.sum(), deep * w, np.round(p, 3).tolist(), np.round(n, 2).tolist())
    )
Mi = np.linalg.inv(M)
L = P @ Mi[:3, :3].T + Mi[:3, 3]
me.vertices.foreach_set('co', L.ravel())
me.update()
for im in bpy.data.images:
    if im.packed_file and os.path.exists(bpy.path.abspath(im.filepath)):
        im.unpack(method='USE_ORIGINAL')
        im.reload()
        im.pack()
        print('dentb: %s taken again from disk' % im.name)
bpy.ops.wm.save_mainfile(filepath=bf)
