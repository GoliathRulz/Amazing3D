import sys
import numpy as np

sys.path.insert(0, __import__('os').path.dirname(__file__))
from glbio import GLB


def mat(n):
    t = n.get('translation', [0, 0, 0])
    r = n.get('rotation', [0, 0, 0, 1])
    s = n.get('scale', [1, 1, 1])
    x, y, z, w = r
    R = np.array(
        [
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
        ]
    )
    m = np.eye(4)
    m[:3, :3] = R * np.array(s)
    m[:3, 3] = t
    return m


def loose(J):
    up = {c: k for k, n in enumerate(J['nodes']) for c in n.get('children', [])}
    bones = set(j for s in J.get('skins', []) for j in s['joints'])

    def on(i):
        k = up.get(i)
        while k is not None:
            if k in bones:
                return True
            k = up.get(k)
        return False

    return [
        n.get('name', '?')
        for i, n in enumerate(J['nodes'])
        if n.get('mesh') is not None and n.get('skin') is None and not on(i)
    ]


if '--check' in sys.argv:
    L = loose(GLB(sys.argv[1]).J)
    print('toolbone: %d loose pieces%s' % (len(L), (': ' + ', '.join(L[:8])) if L else ''))
    sys.exit(1 if L else 0)
g = GLB(sys.argv[1])
J = g.J
N = J['nodes']
up = {c: k for k, n in enumerate(N) for c in n.get('children', [])}
sk, tl = g.node('skel'), g.node('tools')
moved = set(c.get('target', {}).get('node') for a in J.get('animations', []) for c in a['channels'])
if not (up.get(sk) == up.get(tl)):
    raise AssertionError('skel and tools must share a parent')
if not (sk not in moved and tl not in moved):
    raise AssertionError('skel and tools must have no keys')
if not (all(not N[x].get(k) for x in (sk, tl) for k in ('translation', 'rotation', 'scale', 'matrix'))):
    raise AssertionError('skel and tools must have no transform')
W = np.eye(4)
k = sk
while k is not None:
    W = mat(N[k]) @ W
    k = up.get(k)
ib = np.linalg.inv(W).T.reshape(16)
done = {}
for s in J['skins']:
    if sk in s['joints']:
        continue
    a = s['inverseBindMatrices']
    if a not in done:
        done[a] = g.add(np.vstack([g.acc(a), ib[None, :]]), typ='MAT4')
    s['inverseBindMatrices'] = done[a]
    s['joints'].append(sk)
pa = N[up[tl]]
pa['children'] = [c for c in pa['children'] if c != tl]
N[sk].setdefault('children', []).append(tl)
g.save(sys.argv[2])
L = loose(g.J)
print('toolbone: skel is a joint of %d skins, tools under it; %d loose pieces left' % (len(J['skins']), len(L)))
