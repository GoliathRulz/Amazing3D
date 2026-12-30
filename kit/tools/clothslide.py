import json
import os
import struct
import sys
import numpy as np

REACH, DEPTH, CLEAR = 0.05, 0.001, 0.004
ROUND_PASSES = 6
REST_LIFT_MAX = 0.006
SPIKE = 0.006
HEM_CLEAR = 0.004
BRIDGE_PASSES = 10
NORMAL_PASSES = 6
LIFT_ROUNDS = 0
HEM_PASSES = 12
WEIGHT_SMOOTH = 8
CT = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
NC = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'MAT4': 16}


def load(path):
    raw = open(path, 'rb').read()
    if raw[:4] == b'glTF':
        jl = struct.unpack('<I', raw[12:16])[0]
        J = json.loads(raw[20 : 20 + jl])
        bo = 20 + jl
        bl = struct.unpack('<I', raw[bo : bo + 4])[0]
        return J, [bytearray(raw[bo + 8 : bo + 8 + bl])]
    J = json.loads(raw)
    return J, [bytearray(open(os.path.join(os.path.dirname(path), b['uri']), 'rb').read()) for b in J['buffers']]


def view(J, bins, bvi, ct, count, nc, off=0):
    bv = J['bufferViews'][bvi]
    dt = np.dtype(CT[ct])
    st = bv.get('byteStride') or dt.itemsize * nc
    b = bins[bv.get('buffer', 0)]
    o = bv.get('byteOffset', 0) + off
    if st == dt.itemsize * nc:
        return np.frombuffer(bytes(b[o : o + st * count]), dt).reshape(count, nc).astype(np.float64)
    return np.array(
        [np.frombuffer(bytes(b[o + k * st : o + k * st + dt.itemsize * nc]), dt) for k in range(count)], np.float64
    )


def acc(J, bins, i):
    a = J['accessors'][i]
    nc = NC[a['type']]
    X = (
        view(J, bins, a['bufferView'], a['componentType'], a['count'], nc, a.get('byteOffset', 0))
        if 'bufferView' in a
        else np.zeros((a['count'], nc))
    )
    if 'sparse' in a:
        sp = a['sparse']
        ix = view(
            J,
            bins,
            sp['indices']['bufferView'],
            sp['indices']['componentType'],
            sp['count'],
            1,
            sp['indices'].get('byteOffset', 0),
        ).astype(int)[:, 0]
        X = X.copy()
        X[ix] = view(
            J, bins, sp['values']['bufferView'], a['componentType'], sp['count'], nc, sp['values'].get('byteOffset', 0)
        )
    return X


def read_mesh(J, m, mi, self):
    p = m['primitives'][0]
    names = (m.get('extras') or {}).get('targetNames') or []
    P = acc(J, self.bins, p['attributes']['POSITION'])
    I = acc(J, self.bins, p['indices']).astype(int).reshape(-1, 3)
    T = [acc(J, self.bins, t['POSITION']) for t in p.get('targets', [])]
    W = np.zeros((len(P), max(1, len(self.joints))))
    if 'JOINTS_0' in p['attributes']:
        jj = acc(J, self.bins, p['attributes']['JOINTS_0']).astype(int)
        ww = acc(J, self.bins, p['attributes']['WEIGHTS_0'])
        if ww.max() > 1.5:
            ww = ww / 255.0
        for c in range(4):
            np.add.at(W, (np.arange(len(P)), jj[:, c]), ww[:, c])
    self.meshes[m['name']] = dict(index=mi, P=P, I=I, T=T, names=list(names), W=W)


class Model:
    def __init__(self, path):
        self.path = path
        self.J, self.bins = load(path)
        J = self.J
        self.joints = [J['nodes'][i].get('name', str(i)) for i in J['skins'][0]['joints']] if J.get('skins') else []
        self.meshes = {}
        for mi, m in enumerate(J['meshes']):
            read_mesh(J, m, mi, self)
        kit = None
        for m in J['meshes']:
            kit = kit or (m.get('extras') or {}).get('kit')
        if isinstance(kit, str):
            try:
                kit = json.loads(kit)
            except ValueError:
                kit = None
        if kit is None:
            cp = os.path.join(os.path.dirname(path), 'controls.json')
            kit = json.load(open(cp)) if os.path.exists(cp) else {'sliders': []}
        self.sliders = [s for s in kit.get('sliders', [])]

    def worn(self):
        return [n for n in self.meshes if n.startswith('part_')]

    def at(self, name, w):
        m = self.meshes[name]
        X = m['P'].copy()
        for k, v in w.items():
            if v and k in m['names']:
                X += v * m['T'][m['names'].index(k)]
        return X

    def shapes(self):
        start = {s['id']: s.get('start', 0) for s in self.sliders}
        out = [('start', start)]
        for s in self.sliders:
            for end in ('min', 'max'):
                if s[end] != s.get('start', 0):
                    out.append(('%s=%g' % (s['id'], s[end]), dict(start, **{s['id']: s[end]})))
        out.append(('all at min', {s['id']: s['min'] for s in self.sliders}))
        out.append(('all at max', {s['id']: s['max'] for s in self.sliders}))
        return out


def normals(X, I):
    n = np.zeros_like(X)
    f = np.cross(X[I[:, 1]] - X[I[:, 0]], X[I[:, 2]] - X[I[:, 0]])
    for c in range(3):
        np.add.at(n, I[:, c], f)
    return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)


def rays(O, D, X, I, reach):
    """For each ray (O + t D), the nearest hit 0 < t < reach on the triangles X[I]: (t, triangle, u, v), t = inf for none."""
    A = X[I[:, 0]]
    E1 = X[I[:, 1]] - A
    E2 = X[I[:, 2]] - A
    T = np.full(len(O), np.inf)
    F = np.full(len(O), -1)
    U = np.zeros(len(O))
    V = np.zeros(len(O))
    if not len(I):
        return T, F, U, V
    for s in range(0, len(O), max(1, 2000000 // len(I))):
        o = O[s : s + 2000000 // len(I) or 1][:, None, :]
        d = D[s : s + o.shape[0]][:, None, :]
        p = np.cross(d, E2[None])
        det = (E1[None] * p).sum(-1)
        inv = 1 / np.where(np.abs(det) < 1e-12, 1e-12, det)
        tv = o - A[None]
        u = (tv * p).sum(-1) * inv
        q = np.cross(tv, E1[None])
        v = (d * q).sum(-1) * inv
        t = (E2[None] * q).sum(-1) * inv
        ok = (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 1e-6) & (t < reach) & (np.abs(det) > 1e-12)
        t = np.where(ok, t, np.inf)
        k = t.argmin(1)
        r = np.arange(len(k))
        T[s : s + len(k)] = t[r, k]
        F[s : s + len(k)] = np.where(np.isfinite(t[r, k]), k, -1)
        U[s : s + len(k)] = u[r, k]
        V[s : s + len(k)] = v[r, k]
    return T, F, U, V


def under(M, piece):
    """The body triangles a worn piece is worn on: in its height band (plus REACH), moved mostly by the bones it rides."""
    b, c = M.meshes['body'], M.meshes[piece]
    rides = c['W'].max(0) > 0.05
    own = b['W'][:, rides].sum(1) >= 0.5
    return own


def through(M, piece, w, depth=DEPTH, reach=REACH):
    """Points through: [(kind, index, depth m, (x, y, z))]: kind 'skin' (a body point outside the piece) or 'cloth' (a
    point of the piece inside the body)."""
    b, c = M.meshes['body'], M.meshes[piece]
    Xb = M.at('body', w)
    Xc = M.at(piece, w)
    Nb = normals(Xb, b['I'])
    Nc = normals(Xc, c['I'])
    own = under(M, piece)
    lo, hi = Xc.min(0) - reach, Xc.max(0) + reach
    inbox = own & np.all((Xb > lo) & (Xb < hi), 1)
    tri = b['I'][own[b['I']].all(1) & inbox[b['I']].any(1)]
    out = []
    idx = np.nonzero(inbox)[0]
    fn = lambda X, I, f: np.cross(X[I[f, 1]] - X[I[f, 0]], X[I[f, 2]] - X[I[f, 0]])
    t, f, _, _ = rays(Xb[idx], -Nb[idx], Xc, c['I'], reach)
    for i, d, ff, nb_ in zip(idx, t, f, -Nb[idx]):
        if np.isfinite(d) and d > depth and (fn(Xc, c['I'], ff) * nb_).sum() < 0:
            out.append(('skin', int(i), float(d), tuple(float(x) for x in np.round(Xb[i], 3))))
    t, f, _, _ = rays(Xc, Nc, Xb, tri, reach)
    for i, (d, ff) in enumerate(zip(t, f)):
        if np.isfinite(d) and d > depth and (fn(Xb, tri, ff) * Nc[i]).sum() > 0:
            out.append(('cloth', int(i), float(d), tuple(float(x) for x in np.round(Xc[i], 3))))
    return out


def check(path, depth=DEPTH, quiet=False):
    M = Model(path)
    report = []
    for piece in M.worn():
        for label, w in M.shapes():
            hits = through(M, piece, w, depth)
            if hits:
                worst = max(hits, key=lambda h: h[2])
                report.append(
                    {
                        'piece': piece,
                        'shape': label,
                        'points': len(hits),
                        'worst_mm': round(worst[2] * 1000, 1),
                        'at': worst[3],
                    }
                )
    if not quiet:
        for r in report:
            print('THROUGH %(piece)s at %(shape)s: %(points)d points, worst %(worst_mm)s mm at %(at)s' % r)
        print(
            'clothslide: %s: %s'
            % (
                os.path.basename(path),
                'every worn piece follows the body at every slider (L280)'
                if not report
                else '%d shapes where skin comes through' % len(report),
            )
        )
    return report


def open_edge(P, I):
    """Which points lie on an open edge (a hem, a band, a neckline): an edge of one face only, points at one place as one."""
    key = {}
    wid = np.array([key.setdefault(tuple(np.round(x * 2000).astype(int)), i) for i, x in enumerate(P)])
    ec = {}
    for f in wid[np.asarray(I)]:
        for u, v in ((f[0], f[1]), (f[1], f[2]), (f[2], f[0])):
            k = (min(u, v), max(u, v))
            ec[k] = ec.get(k, 0) + 1
    e = np.zeros(len(P), bool)
    for (u, v), k in ec.items():
        if k == 1:
            e[u] = e[v] = True
    return e[wid]


def hem_line(P, I, passes=HEM_PASSES):
    """A HEM RUNS STRAIGHT (L382): every open edge (a waistband, a leg hem, a strap) is rounded along itself only, Taubin so
    it does not shrink, until the cut no longer zigzags. The male's boxers came with a waistband that stepped 2 cm at the hip
    and leg hems that read as torn. Points at one place (a picture seam) move as one; a point where three hems meet holds."""
    key = {}
    wid = np.array([key.setdefault(tuple(np.round(x * 2000).astype(int)), i) for i, x in enumerate(P)])
    ec = {}
    for f in wid[np.asarray(I)]:
        for u, v in ((f[0], f[1]), (f[1], f[2]), (f[2], f[0])):
            k = (min(u, v), max(u, v))
            ec[k] = ec.get(k, 0) + 1
    nb = {}
    for (u, v), k in ec.items():
        if k == 1:
            nb.setdefault(u, []).append(v)
            nb.setdefault(v, []).append(u)
    ring = {u: np.array(v) for u, v in nb.items() if len(v) == 2}
    if not ring:
        return P
    P = P.copy()
    for _ in range(passes):
        for lam in (0.5, -0.53):
            Q = P.copy()
            for u, v in ring.items():
                Q[u] = P[u] + lam * (P[v].mean(0) - P[u])
            P = Q[wid]
    return P


def neighbours(I, n):
    nb = [set() for _ in range(n)]
    for a, b_, c in I:
        nb[a].update((b_, c))
        nb[b_].update((a, c))
        nb[c].update((a, b_))
    return [np.array(sorted(s)) for s in nb]


def heads(M):
    """Each joint's head in the body's bind space, from the skin's inverse bind matrices."""
    s = M.J['skins'][0]
    X = acc(M.J, M.bins, s['inverseBindMatrices']).reshape(-1, 4, 4).transpose(0, 2, 1)
    return {nm: np.linalg.inv(m)[:3, 3] for nm, m in zip(M.joints, X)}


def hips(M, log=print):
    """0. THE HIPS RIDE THE PELVIS (L281): skin below the spine's head rides the pelvis, not the spine. The automatic
    weights gave the base bodies' crotch over half its weight on the spine, which starts above the hips, so in every
    stride, squat and seat the crotch went with the waist and came out through the underwear. Between the pelvis's
    head and the spine's the spine's weight goes over to the pelvis by a smooth ramp; below the pelvis's head all of it."""
    b = M.meshes['body']
    if 'spine' not in M.joints or 'pelvis' not in M.joints or not b['W'].any():
        return 0
    H = heads(M)
    lo, hi = H['pelvis'][1], H['spine'][1]
    if hi <= lo:
        return 0
    si, pi = M.joints.index('spine'), M.joints.index('pelvis')
    t = np.clip((hi - b['P'][:, 1]) / (hi - lo), 0, 1)
    f = t * t * (3 - 2 * t)
    mv = b['W'][:, si] * f
    k = int((mv > 1e-3).sum())
    if not k:
        return 0
    W = b['W'].copy()
    W[:, si] -= mv
    W[:, pi] += mv
    top = np.argsort(-W, 1)[:, :4]
    tw = np.take_along_axis(W, top, 1)
    tw = np.where(tw < 1e-3, 0, tw)
    tw /= np.maximum(tw.sum(1, keepdims=True), 1e-9)
    b['J4'], b['W4'] = top.astype(np.uint16), tw.astype(np.float32)
    Wf = np.zeros_like(W)
    np.put_along_axis(Wf, top, tw, 1)
    b['W'] = Wf
    log("clothslide: %d body points under the spine's head ride the pelvis now (L281)" % k)
    return k


def round_points(F, P, edge, nbs, wid):
    roots = np.unique(wid)
    nbl = {r: np.array(sorted(q for q in nbs[r] if edge[q])) if edge[r] else np.array(sorted(nbs[r])) for r in roots}
    P1 = P.copy()
    N1 = normals(P1, np.array(F))
    for _ in range(ROUND_PASSES):
        for lam in (0.5, -0.53):
            Q = P.copy()
            for r in roots:
                if not len(nbl[r]):
                    continue
                Q[r] = P[r] + lam * (P[nbl[r]].mean(0) - P[r])
            P = Q[wid]
    D = P - P1
    dn = (D * N1).sum(1)
    P = P1 + D - np.minimum(dn, 0)[:, None] * N1
    return P


def refine_piece(J, M, done, log, piece, put, under):
    c = M.meshes[piece]
    n = len(c['P'])
    if n >= under:
        return
    prim = J['meshes'][c['index']]['primitives'][0]
    I = c['I']
    mid = {}
    extra = []

    def m(a, b):
        k = (min(a, b), max(a, b))
        if k not in mid:
            mid[k] = n + len(extra)
            extra.append(k)
        return mid[k]

    F = []
    for a, b, cc in I:
        ab, bc, ca = m(a, b), m(b, cc), m(cc, a)
        F += [(a, ab, ca), (ab, b, bc), (ca, bc, cc), (ab, bc, ca)]
    E = np.array(extra)
    lerp = lambda X: np.concatenate([X, (X[E[:, 0]] + X[E[:, 1]]) / 2])
    attrs = {}
    P = lerp(c['P'])
    key = {}
    wid = np.array([key.setdefault(tuple(np.round(x * 2000).astype(int)), i) for i, x in enumerate(P)])
    Fw = wid[np.array(F)]
    nbs = [set() for _ in range(len(P))]
    ec = {}
    for a_, b_, c_ in Fw:
        for u, v in ((a_, b_), (b_, c_), (c_, a_)):
            nbs[u].add(v)
            nbs[v].add(u)
            k = (min(u, v), max(u, v))
            ec[k] = ec.get(k, 0) + 1
    edge = np.zeros(len(P), bool)
    for (u, v), k in ec.items():
        if k == 1:
            edge[u] = edge[v] = True
    P = round_points(F, P, edge, nbs, wid)
    P = P.astype(np.float32)
    attrs['POSITION'] = put(P, 5126, 'VEC3', 34962, True)
    if 'NORMAL' in prim['attributes']:
        Nn = lerp(acc(J, M.bins, prim['attributes']['NORMAL']))
        Nn /= np.maximum(np.linalg.norm(Nn, axis=1, keepdims=True), 1e-9)
        attrs['NORMAL'] = put(Nn.astype(np.float32), 5126, 'VEC3', 34962)
    if 'TEXCOORD_0' in prim['attributes']:
        attrs['TEXCOORD_0'] = put(
            lerp(acc(J, M.bins, prim['attributes']['TEXCOORD_0'])).astype(np.float32), 5126, 'VEC2', 34962
        )
    W = lerp(c['W'])
    top = np.argsort(-W, 1)[:, :4]
    tw = np.take_along_axis(W, top, 1)
    tw /= np.maximum(tw.sum(1, keepdims=True), 1e-9)
    attrs['JOINTS_0'] = put(top.astype(np.uint16), 5123, 'VEC4', 34962)
    attrs['WEIGHTS_0'] = put(tw.astype(np.float32), 5126, 'VEC4', 34962)
    prim['attributes'] = attrs
    Fa = np.array(F, dtype=np.uint32 if len(P) > 65535 else np.uint16).reshape(-1)
    prim['indices'] = put(Fa, 5125 if len(P) > 65535 else 5123, 'SCALAR', 34963)
    for ti, T in enumerate(c['T']):
        prim['targets'][ti]['POSITION'] = put(lerp(T).astype(np.float32), 5126, 'VEC3', None, True)
    c['P'] = P
    done.append(piece)
    log('clothslide: %s refined from %d to %d points' % (piece, n, len(P)))


def refine(path, under=1200, log=print):
    """FINE ENOUGH TO BEND (L382): a worn piece of fewer than `under` points has every triangle split in four (a point
    at each edge's middle, its position, normal, picture place, bone weights and every target the mean of the edge's
    two ends), so in a deep squat it bends in small steps, not in broad flat facets. Run `fix` after: it rebinds the new
    points to the body and pushes out any that a curve put under the skin."""
    M = Model(path)
    J = M.J
    buf = M.bins[0]
    done = []

    def put(arr, ct, typ, target=None, mm=False):
        while len(buf) % 4:
            buf.append(0)
        data = arr.tobytes()
        off = len(buf)
        buf.extend(data)
        bv = {'buffer': 0, 'byteOffset': off, 'byteLength': len(data)}
        if target:
            bv['target'] = target
        J['bufferViews'].append(bv)
        a = {'bufferView': len(J['bufferViews']) - 1, 'componentType': ct, 'count': len(arr), 'type': typ}
        if mm:
            a['min'] = [float(x) for x in arr.min(0)]
            a['max'] = [float(x) for x in arr.max(0)]
        J['accessors'].append(a)
        return len(J['accessors']) - 1

    for piece in M.worn():
        refine_piece(J, M, done, log, piece, put, under)
    if done:
        write(M, {})
    return done


def together(M, near=0.0025, log=print):
    """POINTS AT ONE PLACE MOVE AS ONE (L382): the male's crotch had three skin points within 2 mm of each other on its middle
    line, and a buttocks shape moved two of them 5.6 mm across each other, so the skin folded over itself and no cloth
    could cover it at every slider. Middle-line points closer than `near` take the mean of their shapes."""
    b = M.meshes['body']
    P = b['P']
    idx = np.nonzero(np.abs(P[:, 0]) < near)[0]
    groups = 0
    seen = set()
    for i in idx:
        if i in seen:
            continue
        g = idx[np.linalg.norm(P[idx] - P[i], axis=1) < near]
        if len(g) < 2:
            continue
        seen.update(int(x) for x in g)
        groups += 1
        for D in b['T']:
            D[g] = D[g].mean(0)
    if groups:
        log('clothslide: %d places on the middle line move as one (L382)' % groups)
    return groups


def soften(M, lo, hi, half=0.03, passes=4, log=print):
    """A CREASE'S SHAPES ARE SMOOTH (L382): with every slider at its least the male's skin at the crotch went 2.1 mm into
    itself, because neighbouring points there took very different slider moves, so no cloth could cover it. Within `half`
    of the middle line between heights lo and hi, every slider shape is evened over its neighbours (points at one place as
    one); the shapes elsewhere are untouched."""
    b = M.meshes['body']
    P = b['P']
    key = {}
    wid = np.array([key.setdefault(tuple(np.round(x * 2000).astype(int)), i) for i, x in enumerate(P)])
    reg = np.nonzero((np.abs(P[:, 0]) < half) & (P[:, 1] > lo) & (P[:, 1] < hi))[0]
    nb = neighbours(wid[b['I']], len(P))
    for T in b['T']:
        for _ in range(passes):
            Q = T.copy()
            for i in reg:
                q = nb[wid[i]]
                if len(q):
                    Q[i] = 0.5 * T[i] + 0.5 * T[q].mean(0)
            T[:] = Q[wid]
    log('clothslide: the slider shapes of %d skin points in the crease evened out (L382)' % len(reg))
    return len(reg)


def lift_at_shape(Fn, I, M, lift, piece, w):
    Xc = M.at(piece, w)
    for kind, i, d, _ in through(M, piece, w, 0.0):
        if kind == 'cloth':
            lift[i] = max(lift[i], d + 0.0005)
        else:
            Xb = M.at('body', w)
            Nb = normals(Xb, I)
            t, f, u, vv = rays(Xb[i : i + 1], -Nb[i : i + 1], Xc, Fn, REACH)
            if f[0] >= 0:
                for q in Fn[f[0]]:
                    lift[q] = max(lift[q], d + 0.0005)


def settle_shell(Fn, Nk, Pm, nk, off, wl):
    for _ in range(NORMAL_PASSES):
        Nk = 0.5 * Nk + 0.5 * np.array([Nk[q].mean(0) if len(q) else Nk[i] for i, q in enumerate(nk)])
        Nk /= np.maximum(np.linalg.norm(Nk, axis=1, keepdims=True), 1e-9)
    N = Nk[wl]
    P = Pm + N * off
    P0 = P.copy()
    e = open_edge(P, Fn)
    nbs = [set() for _ in range(len(P))]
    for f in wl[Fn]:
        for u_, v_ in ((f[0], f[1]), (f[1], f[2]), (f[2], f[0])):
            nbs[u_].add(v_)
            nbs[v_].add(u_)
    first = {}
    for i, k in enumerate(wl):
        first.setdefault(k, i)
    rep = np.array([first[k] for k in range(wl.max() + 1)])
    ew = e[rep]
    ring = [np.array(sorted(q for q in nbs[k] if ew[q] == ew[k] or not ew[k])) for k in range(len(rep))]
    for _ in range(BRIDGE_PASSES):
        Q = P[rep].copy()
        for k in range(len(rep)):
            if len(ring[k]):
                Q[k] = 0.5 * Q[k] + 0.5 * P[rep][ring[k]].mean(0)
        P = Q[wl]
        dn = ((P - P0) * N).sum(1)
        P = (
            P0 + np.maximum(dn, 0)[:, None] * N
        )
    return N, P


def fan_triangles(ids, tris):
    for j in range(1, len(ids) - 1):
        if len({ids[0], ids[j], ids[j + 1]}) == 3:
            tris.append((ids[0], ids[j], ids[j + 1]))


def array_writer(J, buf):
    def put(arr, ct, typ, target=None, mm=False):
        while len(buf) % 4:
            buf.append(0)
        data = arr.tobytes()
        o = len(buf)
        buf.extend(data)
        bv = {'buffer': 0, 'byteOffset': o, 'byteLength': len(data)}
        if target:
            bv['target'] = target
        J['bufferViews'].append(bv)
        a = {'bufferView': len(J['bufferViews']) - 1, 'componentType': ct, 'count': len(arr), 'type': typ}
        if mm:
            a['min'] = [float(x) for x in arr.min(0)]
            a['max'] = [float(x) for x in arr.max(0)]
        J['accessors'].append(a)
        return len(J['accessors']) - 1

    return put


def join_neighbours(Fn, nk, wl):
    for f in wl[Fn]:
        for u_, v_ in ((f[0], f[1]), (f[1], f[2]), (f[2], f[0])):
            nk[u_].add(v_)
            nk[v_].add(u_)


def lift_shell(Fn, I, M, N, P, c, piece, wl):
    for _ in range(LIFT_ROUNDS):
        lift = np.zeros(len(P))
        for _label, w in M.shapes():
            lift_at_shape(Fn, I, M, lift, piece, w)
        if not lift.any():
            break
        lift = np.minimum(lift, REST_LIFT_MAX)
        lk = np.zeros(wl.max() + 1)
        np.maximum.at(lk, wl, lift)
        c['P'] = c['P'] + lk[wl][:, None] * N


def write_shell_mesh(Fn, P, R, b, c, prim, put):
    big32 = len(P) > 65535
    prim['indices'] = put(
        Fn.astype(np.uint32 if big32 else np.uint16).reshape(-1), 5125 if big32 else 5123, 'SCALAR', 34963
    )
    names = [n for n in c['names']]
    prim['targets'] = [
        {
            'POSITION': put(
                (R @ b['T'][b['names'].index(n)] if n in b['names'] else np.zeros_like(P)).astype(np.float32),
                5126,
                'VEC3',
                None,
                True,
            )
        }
        for n in names
    ]


def cut_faces(B, I, b, bottom, limb, top):
    away = b['W'][:, limb].sum(1) > 0.5 if limb else np.zeros(len(B), bool)
    F = I[((B[I, 1] <= top) & (B[I, 1] >= bottom)).any(1) & ~away[I].any(1)]
    mixes = []
    mid = {}

    def vert(m):
        k = tuple(sorted((int(i), round(float(w), 6)) for i, w in m.items() if w > 1e-9))
        if k not in mid:
            mid[k] = len(mixes)
            mixes.append(k)
        return mid[k]

    return F, mixes, vert


def band_clipper(B, bottom, top):
    def clip(poly, keep):
        out = []
        for j in range(len(poly)):
            u, v = poly[j], poly[(j + 1) % len(poly)]
            yu = sum(w * B[i, 1] for i, w in u.items())
            yv = sum(w * B[i, 1] for i, w in v.items())
            if keep(yu):
                out.append(u)
            if keep(yu) != keep(yv):
                h = top if (yu > top) != (yv > top) else bottom
                t = (h - yu) / (yv - yu)
                m = {}
                for i, w in u.items():
                    m[i] = m.get(i, 0) + w * (1 - t)
                for i, w in v.items():
                    m[i] = m.get(i, 0) + w * t
                out.append(m)
        return out

    return clip


def shell(path, piece, top, bottom, off=0.003, log=print):
    """CLOTH FROM THE SKIN (L382): a close-fitting piece (briefs, boxers, a vest) is made again from the body itself: the skin
    between the heights `top` and `bottom` (metres), on the trunk and legs only, copied out by `off` along the skin, its open
    edges laid on those heights so the waistband and the leg hems run level, with the skin's own bone weights and slider
    shapes. It follows the body at every slider and in every move by construction, and it is as fine as the skin, so a squat
    bends it in small steps. The male's first boxers were 397 points cut by hand: torn-looking hems, a flap at the hip and a
    crotch that came through. Run `fix` after: it lifts what a curve still puts under the skin."""
    M = Model(path)
    J = M.J
    buf = M.bins[0]
    b = M.meshes['body']
    c = M.meshes[piece]
    B, I = b['P'], b['I']
    joined = together(M, log=log) + soften(M, bottom - 0.005, bottom + 0.095, log=log)
    limb = [
        i
        for i, n in enumerate(M.joints)
        if any(k in n for k in ('arm', 'elbow', 'hand', 'finger', 'thumb', 'neck', 'head', 'knee', 'shin', 'foot'))
    ]
    F, mixes, vert = cut_faces(B, I, b, bottom, limb, top)

    clip = band_clipper(B, bottom, top)

    tris = []
    for f in F:
        poly = clip(clip([{int(i): 1.0} for i in f], lambda y: y <= top + 1e-9), lambda y: y >= bottom - 1e-9)
        ids = [vert(m) for m in poly]
        fan_triangles(ids, tris)
    Fn = np.array(tris)
    R = np.zeros((len(mixes), len(B)))
    for r, k in enumerate(mixes):
        for i, w in k:
            R[r, i] = w
    mix = lambda X: R @ X
    Pm = mix(B)
    key = {}
    wid = np.array([key.setdefault(tuple(np.round(x * 2000).astype(int)), i) for i, x in enumerate(Pm)])
    par = np.arange(len(Pm))

    def root(x):
        while par[x] != x:
            par[x] = par[par[x]]
            x = par[x]
        return x

    for f in wid[Fn]:
        r0 = root(f[0])
        for q in f[1:]:
            par[root(q)] = r0
    lab = np.array([root(wid[f[0]]) for f in Fn])
    Fn = Fn[lab == np.bincount(lab).argmax()]
    used = np.unique(Fn)
    remap = -np.ones(len(Pm), int)
    remap[used] = np.arange(len(used))
    Fn = remap[Fn]
    R = R[used]
    Pm = Pm[used]
    wu = wid[used]
    _, wl = np.unique(wu, return_inverse=True)
    N = normals(np.array([Pm[wl == k].mean(0) for k in range(wl.max() + 1)]), wl[Fn])[wl]
    Nk = normals(np.array([Pm[wl == k].mean(0) for k in range(wl.max() + 1)]), wl[Fn])
    nk = [set() for _ in range(len(Nk))]
    join_neighbours(Fn, nk, wl)
    nk = [np.array(sorted(q)) for q in nk]
    N, P = settle_shell(Fn, Nk, Pm, nk, off, wl)
    P = P.astype(np.float32)

    put = array_writer(J, buf)

    prim = J['meshes'][c['index']]['primitives'][0]
    W = R @ b['W']
    top4 = np.argsort(-W, 1)[:, :4]
    tw = np.take_along_axis(W, top4, 1)
    tw /= np.maximum(tw.sum(1, keepdims=True), 1e-9)
    prim['attributes'] = {
        'POSITION': put(P, 5126, 'VEC3', 34962, True),
        'NORMAL': put(N.astype(np.float32), 5126, 'VEC3', 34962),
        'JOINTS_0': put(top4.astype(np.uint16), 5123, 'VEC4', 34962),
        'WEIGHTS_0': put(tw.astype(np.float32), 5126, 'VEC4', 34962),
    }
    write_shell_mesh(Fn, P, R, b, c, prim, put)
    T = [(R @ b['T'][b['names'].index(nm)] if nm in b['names'] else np.zeros_like(Pm)) for nm in c['names']]
    c.update(P=P.astype(np.float64), I=Fn, T=T, W=W)
    lift_shell(Fn, I, M, N, P, c, piece, wl)
    P = c['P'].astype(np.float32)
    prim['attributes']['POSITION'] = put(P, 5126, 'VEC3', 34962, True)
    J['meshes'][c['index']].setdefault('extras', {})['fromSkin'] = True
    c['P'] = P
    log('clothslide: %s made from the skin, %d points, from %.3f to %.3f m (L382)' % (piece, len(P), bottom, top))
    write(M, {'body': b['T']} if joined else {})
    return len(P)


def out_dir(nb, nc):
    """Which way a piece point is pushed off a skin point that comes through it: along the skin's normal, unless that
    normal runs along the cloth (a crease's wall: in the cleft of the seat the skin looks sideways, and the two walls
    pushed the cloth to and fro across the crease without ever clearing it, L1281); then along the cloth's own normal,
    out of the crease."""
    return nb if float(nb @ nc) > 0.5 else nc


def ride_bones(b, c, k3, n, skin, w3):
    if b['W'].any():
        Wn = c['W'].copy() if skin else (b['W'][k3] * w3[..., None]).sum(1)
        nbw = neighbours(c['I'], n)
        for _ in range(WEIGHT_SMOOTH):
            Wn = 0.5 * Wn + 0.5 * np.array([Wn[q].mean(0) if len(q) else Wn[i] for i, q in enumerate(nbw)])
        top = np.argsort(-Wn, 1)[:, :4]
        tw = np.take_along_axis(Wn, top, 1)
        tw = np.where(tw < 1e-3, 0, tw)
        tw /= np.maximum(tw.sum(1, keepdims=True), 1e-9)
        c['J4'], c['W4'] = top.astype(np.uint16), tw.astype(np.float32)
        Wf = np.zeros_like(c['W'])
        np.put_along_axis(Wf, top, tw, 1)
        c['W'] = Wf


def flatten_spike(Nr, c, hem, i, q, skin):
    if skin or not len(q) or hem[i]:
        return
    off = c['P'][i] - c['P'][q].mean(0)
    if np.linalg.norm(off) > SPIKE and off @ Nr[i] > 0:
        c['P'][i] = c['P'][q].mean(0)


def ride_shape(b, c, k3, name, newT, skin, ti, w3):
    if name in b['names'] and not skin:
        D = b['T'][b['names'].index(name)]
        newT.append((D[k3] * w3[..., None]).sum(1))
    else:
        newT.append(c['T'][ti].copy())


def clear_hems(Bp, Nh, c, hem):
    for i in np.nonzero(hem)[0]:
        d = np.sqrt(((Bp - c['P'][i]) ** 2).sum(1)).min()
        if d < HEM_CLEAR:
            c['P'][i] = c['P'][i] + Nh[i] * (HEM_CLEAR - d)


def share_push(mv, nb, push, sm):
    for i in np.nonzero(mv)[0]:
        for q in nb[i]:
            if not mv[q]:
                sm[q] += push[i] * 0.5 / max(1, len(nb[i]))


def deepest_push(Nb, Nc, c, clear, d, f, i, push):
    for q in c['I'][f[0]]:
        e = min(
            d + clear, REST_LIFT_MAX
        )
        if e > np.linalg.norm(push[q]):
            push[q] = (
                out_dir(Nb[i], Nc[q]) * e
            )


def lift_one_shape(M, b, c, clear, moved, n, nb, piece, w):
    hits = through(M, piece, w, 0.0)
    if not hits:
        return moved
    Xc = M.at(piece, w)
    Nc = normals(Xc, c['I'])
    Xb = M.at('body', w)
    Nb = normals(Xb, b['I'])
    push = np.zeros((n, 3))
    for kind, i, d, _ in hits:
        if kind == 'cloth':
            push[i] += Nc[i] * min(d + clear, REST_LIFT_MAX)
        else:
            t, f, u, vv = rays(Xb[i : i + 1], -Nb[i : i + 1], Xc, c['I'], REACH)
            if f[0] >= 0:
                deepest_push(Nb, Nc, c, clear, d, f, i, push)
    mv = np.linalg.norm(push, axis=1) > 0
    sm = push.copy()
    share_push(mv, nb, push, sm)
    c['P'] = c['P'] + sm
    moved = True
    return moved


def lift_all_shapes(M, b, c, clear, moved, n, nb, piece):
    for _label, w in M.shapes():
        moved = lift_one_shape(M, b, c, clear, moved, n, nb, piece, w)
    return moved


def lift_rest(M, b, c, clear, n, nb, piece):
    for _ in range(8):
        moved = False
        moved = lift_all_shapes(M, b, c, clear, moved, n, nb, piece)
        if not moved:
            break


def push_of_hits(M, b, c, piece, w, hits, clear, n):
    Xc = M.at(piece, w)
    Nc = normals(Xc, c['I'])
    Xb = M.at('body', w)
    Nb = normals(Xb, b['I'])
    push = np.zeros((n, 3))
    for kind, i, d, _ in hits:
        if kind == 'cloth':
            push[i] += Nc[i] * (d + clear)
        else:
            t, f, u, vv = rays(Xb[i : i + 1], -Nb[i : i + 1], Xc, c['I'], REACH)
            if f[0] >= 0:
                tri = c['I'][f[0]]
                for q, bw in zip(tri, (1 - u[0] - vv[0], u[0], vv[0])):
                    push[q] += out_dir(Nb[i], Nc[q]) * (d + clear) * max(bw, 0.34)
    return push


def shared_push(push, nb):
    moved = np.linalg.norm(push, axis=1) > 0
    sm = push.copy()
    share_push(moved, nb, push, sm)
    return sm


def push_slider_end(M, b, c, clear, n, nb, piece, s, start, ti, v):
    for _ in range(6):
        w = dict(start, **{s['id']: v})
        hits = through(M, piece, w, 0.0)
        if not hits:
            break
        sm = shared_push(push_of_hits(M, b, c, piece, w, hits, clear, n), nb)
        c['T'][ti] = c['T'][ti] + sm / (v - start.get(s['id'], 0) if v != start.get(s['id'], 0) else v)


def push_through(Bp, M, b, c, clear, n, piece, skin):
    nb = neighbours(c['I'], n)
    start = {s['id']: s.get('start', 0) for s in M.sliders}
    for s in [] if skin else M.sliders:
        if s['id'] not in c['names']:
            continue
        ti = c['names'].index(s['id'])
        for end in ('max', 'min'):
            if s[end]:
                push_slider_end(M, b, c, clear, n, nb, piece, s, start, ti, s[end])
    Nr = normals(c['P'], c['I'])
    hem = open_edge(c['P'], c['I'])
    for i, q in enumerate(nb):
        flatten_spike(Nr, c, hem, i, q, skin)
    lift_rest(M, b, c, clear, n, nb, piece)
    hem = open_edge(c['P'], c['I'])
    Nh = normals(c['P'], c['I'])
    clear_hems(Bp, Nh, c, hem)


def fix_piece(M, b, changed, clear, log, piece):
    c = M.meshes[piece]
    skin = (M.J['meshes'][c['index']].get('extras') or {}).get('fromSkin')
    if skin:
        return
    c['P'] = hem_line(c['P'], c['I'])
    P = c['P']
    n = len(P)
    skin = (M.J['meshes'][c['index']].get('extras') or {}).get('fromSkin')
    own = under(M, piece)
    cand = np.nonzero(own)[0]
    Bp = b['P'][cand]
    k3 = np.zeros((n, 3), int)
    w3 = np.zeros((n, 3))
    for s in range(0, n, 400):
        d = ((P[s : s + 400, None, :] - Bp[None]) ** 2).sum(-1)
        k = np.argsort(d, 1)[:, :3]
        dd = np.sqrt(np.take_along_axis(d, k, 1))
        ww = 1 / np.maximum(dd, 1e-4)
        ww /= ww.sum(1, keepdims=True)
        k3[s : s + 400] = cand[k]
        w3[s : s + 400] = ww
    ride_bones(b, c, k3, n, skin, w3)
    newT = []
    for ti, name in enumerate(c['names']):
        ride_shape(b, c, k3, name, newT, skin, ti, w3)
    c['T'] = newT
    push_through(Bp, M, b, c, clear, n, piece, skin)
    changed[piece] = c['T']
    log('clothslide: %s rides the body on %d targets' % (piece, len(c['T'])))


def fix(path, clear=CLEAR, log=print):
    M = Model(path)
    b = M.meshes['body']
    changed = {}
    if hips(M, log):
        changed['body'] = None
    for piece in M.worn():
        fix_piece(M, b, changed, clear, log, piece)
    write(M, changed)
    return check(path)


def pack_buffer(J, accs, buf, usedv):
    for im in J.get('images', []):
        if 'bufferView' in im:
            usedv.add(im['bufferView'])
    keepv = sorted(usedv)
    vmap = {o: n for n, o in enumerate(keepv)}
    nbuf = bytearray()
    views = []
    for o in keepv:
        bv = dict(J['bufferViews'][o])
        s0 = bv.get('byteOffset', 0)
        while len(nbuf) % 4:
            nbuf.append(0)
        bv['byteOffset'] = len(nbuf)
        nbuf.extend(buf[s0 : s0 + bv['byteLength']])
        views.append(bv)
    J['bufferViews'] = views
    for a in accs:
        if 'bufferView' in a:
            a['bufferView'] = vmap[a['bufferView']]
        if 'sparse' in a:
            a['sparse']['indices']['bufferView'] = vmap[a['sparse']['indices']['bufferView']]
            a['sparse']['values']['bufferView'] = vmap[a['sparse']['values']['bufferView']]
    for im in J.get('images', []):
        if 'bufferView' in im:
            im['bufferView'] = vmap[im['bufferView']]
    while len(nbuf) % 4:
        nbuf.append(0)
    return nbuf


def write_model(J, M, accs, buf, remap):
    for s in J.get('skins', []):
        if 'inverseBindMatrices' in s:
            s['inverseBindMatrices'] = remap(s['inverseBindMatrices'])
    for a in J.get('animations', []):
        for sm in a['samplers']:
            sm['input'] = remap(sm['input'])
            sm['output'] = remap(sm['output'])
    J['accessors'] = accs
    usedv = set()
    for a in accs:
        if 'bufferView' in a:
            usedv.add(a['bufferView'])
        if 'sparse' in a:
            usedv.add(a['sparse']['indices']['bufferView'])
            usedv.add(a['sparse']['values']['bufferView'])
    nbuf = pack_buffer(J, accs, buf, usedv)
    if M.path.endswith('.gltf'):
        J['buffers'][0]['byteLength'] = len(nbuf)
        open(os.path.join(os.path.dirname(M.path), J['buffers'][0]['uri']), 'wb').write(bytes(nbuf))
        open(M.path, 'w').write(json.dumps(J, separators=(',', ':')))
    else:
        J['buffers'][0]['byteLength'] = len(nbuf)
        js = json.dumps(J, separators=(',', ':')).encode()
        while len(js) % 4:
            js += b' '
        out = (
            b'glTF'
            + struct.pack('<II', 2, 12 + 8 + len(js) + 8 + len(nbuf))
            + struct.pack('<I', len(js))
            + b'JSON'
            + js
            + struct.pack('<I', len(nbuf))
            + b'BIN\0'
            + bytes(nbuf)
        )
        open(M.path, 'wb').write(out)


def mark_used(J, mark):
    for s in J.get('skins', []):
        if 'inverseBindMatrices' in s:
            mark(s['inverseBindMatrices'])
    for a in J.get('animations', []):
        for sm in a['samplers']:
            mark(sm['input'])
            mark(sm['output'])


def write_targets(J, M, T, buf, data, off, piece, prim):
    for ti, D in enumerate(T):
        if ti in M.meshes[piece].get('keep', ()):
            continue
        while len(buf) % 4:
            buf.append(0)
        data = D.astype(np.float32).tobytes()
        off = len(buf)
        buf.extend(data)
        J['bufferViews'].append({'buffer': 0, 'byteOffset': off, 'byteLength': len(data)})
        J['accessors'].append(
            {
                'bufferView': len(J['bufferViews']) - 1,
                'componentType': 5126,
                'count': len(D),
                'type': 'VEC3',
                'min': [float(x) for x in D.min(0)],
                'max': [float(x) for x in D.max(0)],
            }
        )
        prim['targets'][ti]['POSITION'] = len(J['accessors']) - 1
    return data, off


def write_piece(J, M, T, buf, piece):
    prim = J['meshes'][M.meshes[piece]['index']]['primitives'][0]
    P = M.meshes[piece]['P']
    if T is None:
        for key, arr, ct in (('JOINTS_0', M.meshes[piece]['J4'], 5123), ('WEIGHTS_0', M.meshes[piece]['W4'], 5126)):
            while len(buf) % 4:
                buf.append(0)
            data = arr.tobytes()
            off = len(buf)
            buf.extend(data)
            J['bufferViews'].append({'buffer': 0, 'byteOffset': off, 'byteLength': len(data), 'target': 34962})
            J['accessors'].append(
                {'bufferView': len(J['bufferViews']) - 1, 'componentType': ct, 'count': len(arr), 'type': 'VEC4'}
            )
            prim['attributes'][key] = len(J['accessors']) - 1
        return
    while len(buf) % 4:
        buf.append(0)
    data = P.astype(np.float32).tobytes()
    off = len(buf)
    buf.extend(data)
    J['bufferViews'].append({'buffer': 0, 'byteOffset': off, 'byteLength': len(data), 'target': 34962})
    J['accessors'].append(
        {
            'bufferView': len(J['bufferViews']) - 1,
            'componentType': 5126,
            'count': len(P),
            'type': 'VEC3',
            'min': [float(x) for x in P.min(0)],
            'max': [float(x) for x in P.max(0)],
        }
    )
    prim['attributes']['POSITION'] = len(J['accessors']) - 1
    if 'J4' in M.meshes[piece]:
        for key, arr, ct in (('JOINTS_0', M.meshes[piece]['J4'], 5123), ('WEIGHTS_0', M.meshes[piece]['W4'], 5126)):
            while len(buf) % 4:
                buf.append(0)
            data = arr.tobytes()
            off = len(buf)
            buf.extend(data)
            J['bufferViews'].append({'buffer': 0, 'byteOffset': off, 'byteLength': len(data), 'target': 34962})
            J['accessors'].append(
                {'bufferView': len(J['bufferViews']) - 1, 'componentType': ct, 'count': len(arr), 'type': 'VEC4'}
            )
            prim['attributes'][key] = len(J['accessors']) - 1
    data, off = write_targets(J, M, T, buf, data, off, piece, prim)


def mark_mesh_entries(J, mark):
    for p in (p for m in J['meshes'] for p in m['primitives']):
        for v in p['attributes'].values():
            mark(v)
        if 'indices' in p:
            mark(p['indices'])
        for t in p.get('targets', []):
            for v in t.values():
                mark(v)


def renumber_meshes(J, remap):
    for p in (p for m in J['meshes'] for p in m['primitives']):
        p['attributes'] = {k: remap(v) for k, v in p['attributes'].items()}
        if 'indices' in p:
            p['indices'] = remap(p['indices'])
        if p.get('targets') is not None:
            p['targets'] = [{k: remap(v) for k, v in t.items()} for t in p['targets']]


def write(M, changed):
    J = M.J
    buf = M.bins[0]
    for piece, T in changed.items():
        write_piece(J, M, T, buf, piece)
    used = set()

    def mark(i):
        used.add(i)

    mark_mesh_entries(J, mark)
    mark_used(J, mark)
    keep = sorted(used)
    amap = {o: n for n, o in enumerate(keep)}
    accs = [J['accessors'][i] for i in keep]

    def remap(x):
        return amap[x]

    renumber_meshes(J, remap)
    write_model(J, M, accs, buf, remap)


def push(path, pushes, log=print):
    """Moves each worn piece's rest points by the given pushes ({piece: [[point, dx, dy, dz], ...]}, metres, from a moves
    fit such as Amazing3D's tools/amazing3d-clothmoves.mjs), smoothed half onto their neighbours, then checks every slider."""
    M = Model(path)
    changed = {}
    for piece, rows in pushes.items():
        if piece not in M.meshes:
            continue
        c = M.meshes[piece]
        n = len(c['P'])
        d = np.zeros((n, 3))
        for r in rows:
            d[int(r[0])] += r[1:4]
        Nr = normals(c['P'], c['I'])
        d = Nr * np.maximum((d * Nr).sum(1), 0)[:, None]
        nb = neighbours(c['I'], n)
        sm = d.copy()
        moved = np.linalg.norm(d, axis=1) > 0
        for i in np.nonzero(moved)[0]:
            for q in nb[i]:
                if not moved[q]:
                    sm[q] += d[i] * 0.5 / max(1, len(nb[i]))
        c['P'] = c['P'] + sm
        changed[piece] = c['T']
        log('clothslide: %s: %d points pushed out for the moves' % (piece, int(moved.sum())))
    write(M, changed)
    return check(path)


BEND_CAP = 0.05


def store_bend(c, key, mesh, n, prim, sm):
    if key == 'rest':
        c['P'] = c['P'] + sm
    else:
        name = 'bend_' + key
        if name not in c['names']:
            c['names'].append(name)
            c['T'].append(np.zeros((n, 3)))
            prim.setdefault('targets', []).append({'POSITION': 0})
            ex = mesh.setdefault('extras', {})
            ex['targetNames'] = list(c['names'])
            if 'weights' in mesh:
                mesh['weights'] = list(mesh['weights']) + [0]
        ti = c['names'].index(name)
        t = c['T'][ti] + sm
        ln = np.linalg.norm(t, axis=1)
        far = ln > BEND_CAP
        t[far] *= (BEND_CAP / ln[far])[:, None]
        c['T'][ti] = t


def share_bend(d, i, moved, nb, sm):
    for q in nb[i]:
        if not moved[q]:
            sm[q] += d[i] * 0.5 / max(1, len(nb[i]))


def bend_piece(M, by, changed, log, piece):
    if piece not in M.meshes:
        return
    c = M.meshes[piece]
    n = len(c['P'])
    nb = neighbours(c['I'], n)
    mesh = M.J['meshes'][c['index']]
    prim = mesh['primitives'][0]
    if piece == 'body':
        c['keep'] = {
            i for i, nm in enumerate(c['names']) if not nm.startswith('bend_')
        }
    for key, rows in by.items():
        d = np.zeros((n, 3))
        for r in rows:
            d[int(r[0])] += r[1:4]
        if key == 'rest':
            Nr = normals(c['P'], c['I'])
            dn = (d * Nr).sum(1)
            d = Nr * (np.minimum(dn, 0) if piece == 'body' else np.maximum(dn, 0))[:, None]
        moved = np.linalg.norm(d, axis=1) > 0
        sm = d.copy()
        for i in np.nonzero(moved)[0]:
            share_bend(d, i, moved, nb, sm)
        store_bend(c, key, mesh, n, prim, sm)
        log('clothslide: %s %s: %d points lifted for the moves' % (piece, key, int(moved.sum())))
    changed[piece] = c['T']


def bend(path, fit, log=print):
    """THE BEND SHAPES (L380): takes a moves fit ({mesh: {bone or 'rest': [[point, dx, dy, dz], ...]}}, rest metres, from
    Amazing3D's tools/amazing3d-clothmoves.mjs) and adds each bone's move to the mesh's bend_<bone> target (made when
    missing), which kit-moves turns on as that bone bends: the body's skin pressed in under its clothes in a deep fold.
    'rest' moves go on the rest shape, the body's inward only and a worn piece's outward only. Each lift is
    smoothed half onto its neighbours. Then every slider is checked (the bend targets are 0 there)."""
    M = Model(path)
    changed = {}
    for piece, by in fit.items():
        bend_piece(M, by, changed, log, piece)
    write(M, changed)
    return check(path)


if __name__ == '__main__':
    a = sys.argv[1:]
    if len(a) >= 3 and a[0] == 'bend':
        sys.exit(1 if bend(a[1], json.load(open(a[2]))) else 0)
    if len(a) >= 5 and a[0] == 'shell':
        shell(a[1], a[2], float(a[3]), float(a[4]))
        sys.exit(1 if fix(a[1]) else 0)
    if len(a) >= 2 and a[0] == 'refine':
        refine(a[1])
        sys.exit(1 if fix(a[1]) else 0)
    if len(a) >= 3 and a[0] == 'push':
        sys.exit(1 if push(a[1], json.load(open(a[2]))) else 0)
    if len(a) < 2 or a[0] not in ('check', 'fix'):
        sys.exit(__doc__ or 'usage: clothslide.py check|fix|push model.gltf [push.json]')
    opt = lambda k, d: float(a[a.index(k) + 1]) if k in a else d
    if a[0] == 'check':
        r = check(a[1], opt('--depth', DEPTH), '--json' in a)
        if '--json' in a:
            print(json.dumps(r))
        sys.exit(1 if r else 0)
    r = fix(a[1], opt('--clear', CLEAR))
    sys.exit(1 if r else 0)
