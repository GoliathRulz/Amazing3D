import sys
import os
import json
import struct
from collections import defaultdict

CT = {5120: ('b', 1), 5121: ('B', 1), 5122: ('h', 2), 5123: ('H', 2), 5125: ('I', 4), 5126: ('f', 4)}
NC = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4}


def load(path):
    """Return the glTF JSON and its binary buffers, from a .glb or a .gltf beside its files."""
    raw = open(path, 'rb').read()
    if raw[:4] == b'glTF':
        jl = struct.unpack('<I', raw[12:16])[0]
        J = json.loads(raw[20 : 20 + jl])
        bo = 20 + jl
        bl = struct.unpack('<I', raw[bo : bo + 4])[0]
        bins = [raw[bo + 8 : bo + 8 + bl]]
    else:
        J = json.loads(raw)
        bins = [open(os.path.join(os.path.dirname(path), b['uri']), 'rb').read() for b in J['buffers']]
    return J, bins


def acc(J, bins, i):
    """Return the elements of one accessor as tuples of numbers."""
    a = J['accessors'][i]
    bv = J['bufferViews'][a['bufferView']]
    f, s = CT[a['componentType']]
    n = NC[a['type']]
    st = bv.get('byteStride') or s * n
    off = bv.get('byteOffset', 0) + a.get('byteOffset', 0)
    b = bins[bv.get('buffer', 0)]
    return [struct.unpack_from('<%d%s' % (n, f), b, off + k * st) for k in range(a['count'])]


def biggest(J):
    """Return the mesh with the most points as a one-item list, or an empty list when the file has none."""
    size = lambda m: sum(
        J['accessors'][p['attributes']['POSITION']]['count']
        for p in m.get('primitives', [])
        if 'POSITION' in p.get('attributes', {})
    )
    meshes = J.get('meshes', [])
    return [max(meshes, key=size)] if meshes else []


def open_rings(P, adj, open_):
    for u, v in open_:
        adj[u].add(v)
        adj[v].add(u)
    seen = set()
    out = []
    for s in adj:
        if s in seen:
            continue
        st = [s]
        seen.add(s)
        pts = []
        while st:
            u = st.pop()
            pts.append(u)
            for w in adj[u]:
                if w not in seen:
                    seen.add(w)
                    st.append(w)
        ne = sum(1 for u, v in open_ if u in set(pts))
        c = [sum(P[p][k] for p in pts) / len(pts) for k in range(3)]
        out.append({'edges': ne, 'at': [round(x, 3) for x in c]})
    return sorted(out, key=lambda h: -h['edges'])


def count_edges(J, bins, edges, m, vid):
    for pr in m['primitives']:
        if pr.get('mode', 4) != 4:
            continue
        pos = acc(J, bins, pr['attributes']['POSITION'])
        ids = [vid(p) for p in pos]
        ix = [t[0] for t in acc(J, bins, pr['indices'])] if 'indices' in pr else list(range(len(pos)))
        for t in range(0, len(ix) - 2, 3):
            a, b, c = ids[ix[t]], ids[ix[t + 1]], ids[ix[t + 2]]
            if a == b or b == c or a == c:
                continue
            for u, v in ((a, b), (b, c), (c, a)):
                edges[(min(u, v), max(u, v))] += 1


def holes(J, bins, skin='body', tol=1e-5):
    """Return the skin's holes (edge count and middle of each), or None when there is no such mesh."""
    meshes = [m for m in J.get('meshes', []) if m.get('name') == skin]
    if skin == 'auto':
        meshes = [m for m in J.get('meshes', []) if m.get('name') == 'body'] or biggest(J)
    if not meshes:
        return None
    key = {}
    edges = defaultdict(int)
    P = []

    def vid(p):
        """Return one id for every point at the same position."""
        k = tuple(round(c / tol) for c in p)
        if k not in key:
            key[k] = len(P)
            P.append(p)
        return key[k]

    for m in meshes:
        count_edges(J, bins, edges, m, vid)
    open_ = [e for e, n in edges.items() if n == 1]
    adj = defaultdict(set)
    return open_rings(P, adj, open_)


if __name__ == '__main__':
    a = sys.argv[1:]
    skin = a[a.index('--skin') + 1] if '--skin' in a else 'body'
    J, bins = load(a[0])
    H = holes(J, bins, skin)
    if H is None:
        print('skinholes: %s has no mesh named %s' % (a[0], skin))
        sys.exit(2)
    if not H:
        print('skinholes: %s: the skin is whole' % os.path.basename(a[0]))
        sys.exit(0)
    print(
        'skinholes: %s: %d hole(s) in the skin, a body handed over has none (L242)' % (os.path.basename(a[0]), len(H))
    )
    for h in H:
        print('  %d open edges at x %.3f, y %.3f, z %.3f' % (h['edges'], *h['at']))
    sys.exit(1)
