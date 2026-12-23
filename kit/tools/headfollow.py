import sys
import numpy as np

sys.path.insert(0, __import__('os').path.dirname(__file__))
from glbio import GLB
import argparse

ap = argparse.ArgumentParser()
ap.add_argument('inp')
ap.add_argument('out')
ap.add_argument('--y0', type=float, default=0.58)
ap.add_argument('--z0', type=float, default=-0.06)
ap.add_argument('--x1', type=float, default=0.15)
ap.add_argument('--mesh', default='body')
o = ap.parse_args()
Y0 = o.y0
g = GLB(o.inp)
J = g.J
sk = J['skins'][0]
names = [J['nodes'][j].get('name', '') for j in sk['joints']]
head = names.index('head')
src = [names.index(n) for n in ('chest', 'neck', 'spine') if n in names]
for nd in J['nodes']:
    if 'mesh' not in nd or nd.get('skin') is None or nd.get('name', '') != o.mesh:
        continue
    for p in J['meshes'][nd['mesh']]['primitives']:
        if 'JOINTS_0' not in p['attributes']:
            continue
        P = g.acc(p['attributes']['POSITION']).astype(float)
        Jt = g.acc(p['attributes']['JOINTS_0']).astype(int).copy()
        Wt = g.acc(p['attributes']['WEIGHTS_0']).astype(float).copy()
        r = (
            np.clip((P[:, 1] - Y0) / 0.04, 0, 1)
            * np.clip((P[:, 2] - o.z0) / 0.06, 0, 1)
            * np.clip((o.x1 - np.abs(P[:, 0])) / 0.03, 0, 1)
        )
        on = np.isin(Jt, src) & (Wt > 0) & (r[:, None] > 0)
        vs = np.nonzero(on.any(1))[0]
        for v in vs:
            w = (Wt[v, on[v]] * r[v]).sum()
            Wt[v, on[v]] *= 1 - r[v]
            k = np.nonzero((Jt[v] == head) & (Wt[v] > 0))[0]
            if len(k):
                Wt[v, k[0]] += w
            else:
                s = np.argmin(np.where(on[v], 9, Wt[v])) if (Wt[v] == 0).any() else np.argmin(Wt[v])
                Jt[v, s] = head
                Wt[v, s] += w
        Wt /= Wt.sum(1, keepdims=True)
        acc = J['accessors'][p['attributes']['JOINTS_0']]
        dt = {5121: np.uint8, 5123: np.uint16}[acc['componentType']]
        g.put(p['attributes']['JOINTS_0'], Jt.astype(dt))
        g.put(p['attributes']['WEIGHTS_0'], Wt.astype(np.float32))
        print('%s: %d points moved toward the head' % (nd.get('name'), len(vs)))
g.save(o.out)
