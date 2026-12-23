import sys

sys.path.insert(0, sys.path[0])
from glbio import GLB
import numpy as np

a = sys.argv
g = GLB(a[1])
c = np.array(list(map(float, a[3:6])))
r = np.array(list(map(float, a[6:9])))
band = float(a[9])
J = g.J
bi = g.node('body')
pr = J['meshes'][J['nodes'][bi]['mesh']]['primitives'][0]
sk = J['skins'][J['nodes'][bi]['skin']]
names = [J['nodes'][j]['name'] for j in sk['joints']]
H = names.index('head')
JW = names.index('jaw')
P = g.acc(pr['attributes']['POSITION'])
Jt = g.acc(pr['attributes']['JOINTS_0']).astype(int)
W = g.acc(pr['attributes']['WEIGHTS_0']).astype(np.float64)
d = np.sqrt((((P - c) / r) ** 2).sum(1))
t = np.clip((1 + band - d) / band, 0, 1)
n = len(P)
full = np.zeros((n, len(names)))
for k in range(4):
    np.add.at(full, (np.arange(n), Jt[:, k]), W[:, k])
jaw = full[:, JW].copy()
rig = np.zeros_like(full)
rig[:, JW] = jaw
rig[:, H] = 1 - jaw
new = full * (1 - t[:, None]) + rig * t[:, None]
idx = np.argsort(-new, 1)[:, :4]
w4 = np.take_along_axis(new, idx, 1)
w4 /= w4.sum(1, keepdims=True)
g.put(pr['attributes']['JOINTS_0'], idx)
g.put(pr['attributes']['WEIGHTS_0'], w4)
g.save(a[2])
print('headrigid: rigid', int((t >= 1).sum()), 'blend', int(((t > 0) & (t < 1)).sum()), 'of', n)
