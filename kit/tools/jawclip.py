import bpy
import sys
import json
import math
import numpy as np

a = sys.argv[sys.argv.index('--') + 1 :]


def flag(n, d):
    return a[a.index(n) + 1] if n in a else d


bpy.ops.wm.open_mainfile(filepath=a[0])
S = json.load(open(a[1]))
DEG = float(flag('--deg', 35))
STEP = float(flag('--step', 1))
jb = [b for b in S.get('bones', []) if b['name'] == 'jaw']
if not jb:
    print('jawclip: no jaw bone in the spec')
    sys.exit(0)
H = np.array(jb[0]['head'], float)
jaw_names = {Sh['name'] for Sh in S.get('shapes', []) if Sh.get('bone') == 'jaw'} | {
    Sh.get('fuse') for Sh in S.get('shapes', []) if Sh.get('bone') == 'jaw' and Sh.get('fuse')
}
jaw_props = {P['name'] for P in S.get('props', []) if P.get('bone') == 'jaw'}
other_props = {P['name'] for P in S.get('props', []) if P.get('bone') not in ('jaw', 'head', None)}


def verts(o):
    return np.array([o.matrix_world @ v.co for v in o.data.vertices])


J, O = [], {}
for o in bpy.data.objects:
    if o.type != 'MESH':
        continue
    nm = o.name
    if any(nm == 'shape_' + n or nm.startswith('shape_' + n + '.') for n in jaw_names if n) or any(
        nm.startswith('prop_' + n + '_') for n in jaw_props
    ):
        J.append(verts(o))
    for n in other_props:
        if nm.startswith('prop_' + n + '_'):
            O.setdefault(n, []).append(verts(o))
if not J:
    print('jawclip: no jaw meshes found')
    sys.exit(0)
J = np.concatenate(J)
worst = 1e9
for n, L in O.items():
    T = np.concatenate(L)
    lo, hi = T.min(0) - 0.3, T.max(0) + 0.3
    best = (1e9, 0)
    for deg in np.arange(0, DEG + 1e-6, STEP):
        t = math.radians(deg)
        d = J - H
        W = np.stack(
            [
                J[:, 0],
                d[:, 1] * math.cos(t) - d[:, 2] * math.sin(t) + H[1],
                d[:, 1] * math.sin(t) + d[:, 2] * math.cos(t) + H[2],
            ],
            1,
        )
        W = W[np.all((W > lo) & (W < hi), 1)]
        if not len(W):
            continue
        g = min(np.sqrt(((W[i : i + 3000, None, :] - T[None]) ** 2).sum(2)).min() for i in range(0, len(W), 3000))
        if g < best[0]:
            best = (g, deg)
    if best[0] < 1e8:
        print('jawclip: %s, least gap %.3f m at %.0f deg' % (n, best[0], best[1]))
    worst = min(worst, best[0])
print('jawclip: %s, the jaw opened to %.0f deg' % ('CLIPS' if worst < 0.003 else 'clear', DEG))
sys.exit(1 if worst < 0.003 else 0)
