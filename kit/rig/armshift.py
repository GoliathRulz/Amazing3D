import sys
import os
import json
import bpy
import numpy as np

argv = sys.argv[sys.argv.index('--') + 1 :]
src, jp, out, jout = argv[:4]


def flag(n, d=None):
    return argv[argv.index(n) + 1] if n in argv else d


dy = float(flag('--dy', 0.0))
ramp = float(flag('--ramp', 0.08))
rr = float(flag('--r', 0.09))
J = json.load(open(jp))
bpy.ops.wm.open_mainfile(filepath=os.path.abspath(src))


def segd(P, a, b):
    a, b = np.array(a, float), np.array(b, float)
    ab = b - a
    t = np.clip((P - a) @ ab / (ab @ ab), 0, 1)
    return np.linalg.norm(P - (a + t[:, None] * ab), axis=1), t * np.linalg.norm(ab)


def shift_of(P, sd):
    ua, fa, hd = J['upper_arm.' + sd], J['forearm.' + sd], J['hand.' + sd]
    d1, s1 = segd(P, *ua)
    d2, s2 = segd(P, *fa)
    d3, s3 = segd(P, *hd)
    lu = float(np.linalg.norm(np.subtract(ua[1], ua[0])))
    lf = float(np.linalg.norm(np.subtract(fa[1], fa[0])))
    along = np.where(d1 <= np.minimum(d2, d3), s1, np.where(d2 <= d3, lu + s2, lu + lf + s3))
    near = np.minimum(np.minimum(d1, d2), d3) < rr
    side = np.abs(P[:, 0]) > abs(ua[0][0]) - 0.02
    side &= (P[:, 0] > 0) if sd == 'L' else (P[:, 0] < 0)
    return np.where(near & side, dy * np.clip(along / ramp, 0, 1), 0.0)


body = bpy.data.objects['body']
me = body.data
P = np.zeros(len(me.vertices) * 3)
me.vertices.foreach_get('co', P)
P = P.reshape(-1, 3)
mv = shift_of(P, 'L') + shift_of(P, 'R')
P[:, 1] += mv
me.vertices.foreach_set('co', P.ravel())
me.update()
print('armshift: %d body points moved, %.1f cm at the most' % (int((mv != 0).sum()), 100 * float(np.abs(mv).max())))
for o in bpy.data.objects:
    if o.type == 'MESH' and o.name.startswith(('hand_', 'paw_')):
        for v in o.data.vertices:
            v.co.y += dy
        o.data.update()
        print('armshift: %s moved' % o.name)
for k, v in J.items():
    if k.split('.')[-1] in ('L', 'R') and any(
        k.startswith(p) for p in ('upper_arm', 'forearm', 'hand', 'finger', 'thumb')
    ):
        sd = k.split('.')[-1]
        q = np.array(v, float)
        q[:, 1] += shift_of(q, sd) if k.startswith(('upper_arm', 'forearm')) else dy
        J[k] = q.round(4).tolist()
json.dump(J, open(jout, 'w'), indent=1)
bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(out))
