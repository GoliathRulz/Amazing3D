import json
import struct
import sys
import re
import numpy as np


def q2m(q):
    x, y, z, w = q
    return np.array(
        [
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
        ]
    )


def load(f):
    raw = open(f, 'rb').read()
    jl = struct.unpack('<I', raw[12:16])[0]
    J = json.loads(raw[20 : 20 + jl])
    o = 20 + jl
    bl = struct.unpack('<I', raw[o : o + 4])[0]
    return J, raw[o + 8 : o + 8 + bl]


class Tree:
    def __init__(self, J):
        self.J = J
        self.nodes = J['nodes']
        self.par = {c: k for k, n in enumerate(self.nodes) for c in n.get('children', [])}

    def local(self, n):
        if 'matrix' in n:
            return np.array(n['matrix']).reshape(4, 4).T
        M = np.eye(4)
        M[:3, :3] = q2m(n.get('rotation', [0, 0, 0, 1])) * np.array(n.get('scale', [1, 1, 1]))
        M[:3, 3] = n.get('translation', [0, 0, 0])
        return M

    def world(self, k):
        M = self.local(self.nodes[k])
        p = k
        while p in self.par:
            p = self.par[p]
            M = self.local(self.nodes[p]) @ M
        return M

    def chain(self, k):
        out = []
        p = k
        while p in self.par:
            p = self.par[p]
            out.append(self.nodes[p].get('name') or '')
        return out


def m2q(R):
    t = np.trace(R)
    if t > 0:
        S_ = np.sqrt(t + 1) * 2
        return [(R[2, 1] - R[1, 2]) / S_, (R[0, 2] - R[2, 0]) / S_, (R[1, 0] - R[0, 1]) / S_, 0.25 * S_]
    i = int(np.argmax(np.diag(R)))
    if i == 0:
        S_ = np.sqrt(1 + R[0, 0] - R[1, 1] - R[2, 2]) * 2
        return [0.25 * S_, (R[0, 1] + R[1, 0]) / S_, (R[0, 2] + R[2, 0]) / S_, (R[2, 1] - R[1, 2]) / S_]
    if i == 1:
        S_ = np.sqrt(1 + R[1, 1] - R[0, 0] - R[2, 2]) * 2
        return [(R[0, 1] + R[1, 0]) / S_, 0.25 * S_, (R[1, 2] + R[2, 1]) / S_, (R[0, 2] - R[2, 0]) / S_]
    S_ = np.sqrt(1 + R[2, 2] - R[0, 0] - R[1, 1]) * 2
    return [(R[0, 2] + R[2, 0]) / S_, (R[1, 2] + R[2, 1]) / S_, 0.25 * S_, (R[1, 0] - R[0, 1]) / S_]


def check_prop(J, T, hands, k, n, near, res):
    if 'mesh' not in n or n.get('skin') is not None:
        return
    nm = (n.get('name') or '') + ' ' + (J['meshes'][n['mesh']].get('name') or '')
    if not re.search('prop|part', nm, re.I):
        return
    a = J['accessors'][J['meshes'][n['mesh']]['primitives'][0]['attributes']['POSITION']]
    c = (np.array(a['min']) + np.array(a['max'])) / 2
    wc = (T.world(k) @ np.append(c, 1))[:3]
    ch = T.chain(k)
    if any(re.match(r'^(palm|hand|finger|thumb)', x, re.I) for x in ch):
        return
    for h in hands:
        d = float(np.linalg.norm(wc - T.world(h)[:3, 3]))
        if d < near:
            res.append(
                '%s near %s (%.3f m) hangs from %s' % (n.get('name'), T.nodes[h].get('name'), d, ch[0] if ch else None)
            )


def scan(f, near=0.24):
    J, _ = load(f)
    T = Tree(J)
    hands = [k for k, n in enumerate(T.nodes) if re.match(r'^(palm|hand)', n.get('name') or '', re.I)]
    res = []
    for k, n in enumerate(T.nodes):
        check_prop(J, T, hands, k, n, near, res)
    return res


def main():
    if sys.argv[1] == '--scan':
        bad = 0
        for f in sys.argv[2:]:
            r = scan(f)
            bad += len(r)
            for x in r:
                print('%s: %s' % (f, x))
        sys.exit(1 if bad else 0)
    src, dst, prop, newp = sys.argv[1:5]
    J, BIN = load(src)
    T = Tree(J)
    idx = {n.get('name'): k for k, n in enumerate(T.nodes)}
    pk, nk = idx[prop], idx[newp]
    Wp, Wn = T.world(pk), T.world(nk)
    L = np.linalg.inv(Wn) @ Wp
    R = L[:3, :3]
    s = np.linalg.norm(R, axis=0)
    R = R / s
    n = T.nodes[pk]
    n.pop('matrix', None)
    n['translation'] = [float(v) for v in L[:3, 3]]
    n['rotation'] = [float(v) for v in m2q(R)]
    if np.allclose(s, 1, atol=1e-5):
        n.pop('scale', None)
    else:
        n['scale'] = [float(v) for v in s]
    T.nodes[T.par[pk]]['children'].remove(pk)
    T.nodes[nk].setdefault('children', []).append(pk)
    T.par[pk] = nk
    if not np.allclose(T.world(pk), Wp, atol=1e-5):
        raise SystemExit('glbreparent: the prop moved; nothing written')
    js = json.dumps(J, separators=(',', ':')).encode()
    while len(js) % 4:
        js += b' '
    out = (
        struct.pack('<III', 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(BIN))
        + struct.pack('<II', len(js), 0x4E4F534A)
        + js
        + struct.pack('<II', len(BIN), 0x004E4942)
        + BIN
    )
    open(dst, 'wb').write(out)
    print('glbreparent: %s now rides on %s; wrote %s' % (prop, newp, dst))


if __name__ == '__main__':
    main()
