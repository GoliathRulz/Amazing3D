import json
import struct
import sys
import numpy as np
from scipy.spatial import cKDTree

NEAR, EDGE, HUG, RIM, LIP, LIP_K, SEAM, EAR_HUG = 0.3, 0.015, 0.03, 0.005, 0.1, 3.0, 0.02, 0.07
LIP_TAN = 0.012
CT = {5121: ('B', 1), 5123: ('H', 2), 5125: ('I', 4), 5126: ('f', 4)}
NC = {'SCALAR': 1, 'VEC3': 3, 'VEC4': 4, 'MAT4': 16}
DT = {'B': np.uint8, 'H': np.uint16, 'I': np.uint32, 'f': np.float32}


def drop_covered(CE, CN, CP, edge, log, m, near, read, write):
    if m['name'].startswith('part_') or any(w in m['name'].lower() for w in ('tail', 'hand', 'paw', 'ear', 'eye')):
        return
    for pr in m['primitives']:
        if 'indices' not in pr:
            continue
        P = read(pr['attributes']['POSITION']).astype(float)
        cov = np.zeros(len(P), bool)
        for Pc, Nc, Ec in zip(CP, CN, CE):
            d, k = cKDTree(Pc).query(P)
            side = ((P - Pc[k]) * Nc[k]).sum(1)
            de = cKDTree(Ec).query(P)[0] if len(Ec) else np.full(len(P), 9.0)
            tang = np.linalg.norm((P - Pc[k]) - side[:, None] * Nc[k], axis=1)
            cov |= (
                (P[:, 1] > Pc[:, 1].min())
                & (P[:, 1] < Pc[:, 1].max())
                & (d < near)
                & (side < -0.001)
                & (de > edge + np.maximum(-side, 0.0))
                & ((de - d > RIM) | ((tang < -LIP_K * side) & (tang < LIP_TAN) & (d < LIP)))
            )
        I = pr['indices']
        idx = read(I).reshape(-1, 3)
        keep = ~cov[idx.astype(int)].all(1)
        if keep.all() or not keep.any():
            continue
        new = idx[keep]
        out = np.concatenate([new, np.repeat(new[:1, :1].repeat(3, 1), len(idx) - len(new), 0)])
        write(I, out.reshape(-1, 1))
        log('clothfit: %s, %d of %d triangles under the clothes taken out' % (m['name'], len(idx) - len(new), len(idx)))


def drop_seams(CE, CP):
    if len(CP) > 1:
        trees = [cKDTree(Pc) for Pc in CP]
        for i, Ec in enumerate(CE):
            if not len(Ec):
                continue
            seam = np.zeros(len(Ec), bool)
            for j, t_ in enumerate(trees):
                if j != i:
                    seam |= t_.query(Ec)[0] < SEAM
            CE[i] = Ec[~seam]


def ride_ear(AJ, AT, AW, log, m, read, write):
    for pr in m['primitives']:
        if 'JOINTS_0' not in pr['attributes']:
            continue
        P = read(pr['attributes']['POSITION']).astype(float)
        d, k = AT.query(P)
        t = np.clip((EAR_HUG - d) / (EAR_HUG * 0.5), 0, 1)
        EJ = read(pr['attributes']['JOINTS_0']).astype(int)
        EW = read(pr['attributes']['WEIGHTS_0']).astype(float)
        ch = 0
        for i in np.nonzero(t > 0)[0]:
            w = {}
            for j, x in zip(EJ[i], EW[i]):
                w[j] = w.get(j, 0) + x * (1 - t[i])
            for j, x in zip(AJ[k[i]], AW[k[i]]):
                w[j] = w.get(j, 0) + x * t[i]
            top = sorted(w.items(), key=lambda q: -q[1])[:4]
            s_ = sum(q[1] for q in top) or 1
            EJ[i] = [q[0] for q in top] + [0] * (4 - len(top))
            EW[i] = [q[1] / s_ for q in top] + [0] * (4 - len(top))
            ch += 1
        write(pr['attributes']['JOINTS_0'], EJ)
        write(pr['attributes']['WEIGHTS_0'], EW)
        if ch:
            log('clothfit: %s, %d points lie on the clothes and ride them' % (m['name'], ch))


def accessor_tools(BIN, acc):
    def read(i):
        a, off, st, f, s, n = acc(i)
        if st == s * n:
            return np.frombuffer(bytes(BIN[off : off + st * a['count']]), dtype=DT[f]).reshape(a['count'], n).copy()
        return np.array([struct.unpack_from('<' + f * n, BIN, off + k * st) for k in range(a['count'])])

    def write(i, arr):
        a, off, st, f, s, n = acc(i)
        arr = np.asarray(arr).astype(DT[f]).reshape(-1, n)
        if st == s * n:
            BIN[off : off + arr.nbytes] = arr.tobytes()
            return
        for k, row in enumerate(arr):
            struct.pack_into('<' + f * n, BIN, off + k * st, *row.tolist())

    def welded(P, F):
        key = np.round(P * 2000).astype(np.int64)
        _, wid, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
        inv = inv.ravel()
        Fw = inv[F]
        E = np.sort(np.concatenate([Fw[:, [0, 1]], Fw[:, [1, 2]], Fw[:, [2, 0]]]), 1)
        u, c = np.unique(E, axis=0, return_counts=True)
        ed = np.zeros(len(wid), bool)
        ed[u[c == 1].ravel()] = True
        N = np.zeros_like(P)
        fn = np.cross(P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]])
        for k in range(3):
            np.add.at(N, F[:, k], fn)
        Nw = np.zeros((len(wid), 3))
        np.add.at(Nw, inv, N)
        if ed.any() and (~ed).any():
            Nw[ed] = Nw[~ed][cKDTree(P[wid[~ed]]).query(P[wid[ed]])[1]]
        N = Nw[inv]
        N /= np.linalg.norm(N, axis=1, keepdims=True) + 1e-12
        return N, P[wid[ed]]

    return read, welded, write


def blend_weights(BJ, BW, CJ, CW, i, k, t, w):
    for j, x in zip(CJ[i], CW[i]):
        w[j] = w.get(j, 0) + x * (1 - t[i])
    for j, x in zip(BJ[k[i]], BW[k[i]]):
        w[j] = w.get(j, 0) + x * t[i]
    top = sorted(w.items(), key=lambda q: -q[1])[:4]
    s = sum(q[1] for q in top) or 1
    CJ[i] = [q[0] for q in top] + [0] * (4 - len(top))
    CW[i] = [q[1] / s for q in top] + [0] * (4 - len(top))


def drop_hidden_skin(CE, CN, CP, J, edge, log, near, read, write):
    if CP:
        for _mi, m in enumerate(J['meshes']):
            drop_covered(CE, CN, CP, edge, log, m, near, read, write)


def ride_ears(J, WC, bi, log, node_of, read, write):
    if WC:
        AP = np.concatenate([w[0] for w in WC])
        AJ = np.concatenate([w[1] for w in WC])
        AW = np.concatenate([w[2] for w in WC])
        AT = cKDTree(AP)
        for mi, m in enumerate(J['meshes']):
            if not m['name'].lower().startswith('ear') or node_of.get(mi, {}).get('skin') != node_of.get(bi, {}).get(
                'skin'
            ):
                continue
            ride_ear(AJ, AT, AW, log, m, read, write)


def read_body(J, bi, node_of, read):
    cloth = [
        mi
        for mi, m in enumerate(J['meshes'])
        if m['name'].startswith('part_')
        and (node_of.get(mi, {}).get('extras') or {}).get('kind', 'skin') not in ('tube', 'ellipsoid')
    ]
    bp = J['meshes'][bi]['primitives'][0]
    BP = read(bp['attributes']['POSITION']).astype(float)
    BT = cKDTree(BP)
    BJ = read(bp['attributes']['JOINTS_0']).astype(int) if 'JOINTS_0' in bp['attributes'] else None
    BW = read(bp['attributes']['WEIGHTS_0']).astype(float) if BJ is not None else None
    return BJ, BT, BW, cloth


def hug_skin(BJ, BW, CJ, CW, ch, k, t):
    for i in np.nonzero(t > 0)[0]:
        w = {}
        blend_weights(BJ, BW, CJ, CW, i, k, t, w)
        ch += 1
    return ch


def fit(src, dst, near=NEAR, edge=EDGE, hug=HUG, log=print):
    B = open(src, 'rb').read()
    if not (B[:4] == b'glTF'):
        raise AssertionError("B[:4] == b'glTF' does not hold")
    jl = struct.unpack('<I', B[12:16])[0]
    J = json.loads(B[20 : 20 + jl])
    bo = 20 + jl
    bl = struct.unpack('<I', B[bo : bo + 4])[0]
    BIN = bytearray(B[bo + 8 : bo + 8 + bl])

    def acc(i):
        a = J['accessors'][i]
        v = J['bufferViews'][a['bufferView']]
        f, s = CT[a['componentType']]
        n = NC[a['type']]
        return a, v.get('byteOffset', 0) + a.get('byteOffset', 0), v.get('byteStride', s * n), f, s, n

    read, welded, write = accessor_tools(BIN, acc)

    nodes = J['nodes']
    names = [m['name'] for m in J['meshes']]
    node_of = {nd['mesh']: nd for nd in nodes if 'mesh' in nd}
    if 'body' not in names:
        log('clothfit: no body mesh, nothing to do')
        open(dst, 'wb').write(B)
        return
    bi = names.index('body')
    BJ, BT, BW, cloth = read_body(J, bi, node_of, read)
    CP, CN, CE, WC = [], [], [], []
    for mi in cloth:
        for pr in J['meshes'][mi]['primitives']:
            if 'indices' not in pr:
                continue
            P = read(pr['attributes']['POSITION']).astype(float)
            if len(P) < 800:
                continue
            F = read(pr['indices']).reshape(-1, 3).astype(int)
            N, EP = welded(P, F)
            CP.append(P)
            CN.append(N)
            CE.append(EP)
            if (
                BJ is None
                or 'JOINTS_0' not in pr['attributes']
                or node_of.get(mi, {}).get('skin') != node_of.get(bi, {}).get('skin')
            ):
                continue
            db, k = BT.query(P)
            t = np.clip((hug - db) / (hug * 0.4), 0, 1)
            CJ = read(pr['attributes']['JOINTS_0']).astype(int)
            CW = read(pr['attributes']['WEIGHTS_0']).astype(float)
            ch = 0
            ch = hug_skin(BJ, BW, CJ, CW, ch, k, t)
            write(pr['attributes']['JOINTS_0'], CJ)
            write(pr['attributes']['WEIGHTS_0'], CW)
            WC.append((P, CJ, CW))
            log('clothfit: %s, %d points hug the skin and move with it' % (names[mi], ch))
    ride_ears(J, WC, bi, log, node_of, read, write)
    drop_seams(CE, CP)
    drop_hidden_skin(CE, CN, CP, J, edge, log, near, read, write)
    jb = json.dumps(J, separators=(',', ':')).encode()
    jb += b' ' * ((4 - len(jb) % 4) % 4)
    open(dst, 'wb').write(
        b'glTF'
        + struct.pack('<II', 2, 12 + 8 + len(jb) + 8 + len(BIN))
        + struct.pack('<I', len(jb))
        + b'JSON'
        + jb
        + struct.pack('<I', len(BIN))
        + b'BIN\x00'
        + bytes(BIN)
    )


if __name__ == '__main__':
    a = sys.argv[sys.argv.index('--') + 1 :] if '--' in sys.argv else sys.argv[1:]
    opt = lambda f, d: float(a[a.index(f) + 1]) if f in a else d
    fit(a[0], a[1], opt('--near', NEAR), opt('--edge', EDGE), opt('--hug', HUG))
