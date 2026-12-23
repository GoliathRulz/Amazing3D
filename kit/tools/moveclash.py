import sys
import json
import re
import numpy as np

sys.path.insert(0, __import__('os').path.dirname(__file__))
from glbio import GLB
from scipy.spatial import cKDTree
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

a = sys.argv[1:]


def flag(n, d=None):
    return a[a.index(n) + 1] if n in a else d


g = GLB(a[0])
J = g.J
STEPS = int(flag('--steps', 16))
ONLY = flag('--clips')
BODY = flag('--body', 'body,chand_L,chand_R,limb_tail').split(',')
LIM = {
    'tool-in-body': 0.003,
    'tool-in-hand': 0.004,
    'body-in-tool': 0.003,
    'arm-in-body': 0.004,
    'leg-in-leg': 0.004,
    'coin-float': 0.010,
    'below-ground': 0.010,
}
for k_ in LIM:
    if flag('--' + k_):
        LIM[k_] = float(flag('--' + k_))


def q2m(q):
    x, y, z, w = q
    return np.array(
        [
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
        ]
    )


def trs(t, r, s):
    M = np.eye(4)
    M[:3, :3] = q2m(r) * np.array(s)
    M[:3, 3] = t
    return M


NODES = J['nodes']
par = {c: i for i, n in enumerate(NODES) for c in n.get('children', [])}
REST = [(n.get('translation', [0, 0, 0]), n.get('rotation', [0, 0, 0, 1]), n.get('scale', [1, 1, 1])) for n in NODES]
order = []


def walk(i):
    order.append(i)
    for c in NODES[i].get('children', []):
        walk(c)


for r_ in J['scenes'][J.get('scene', 0)]['nodes']:
    walk(r_)


def worlds(T):
    W = [None] * len(NODES)
    for i in order:
        L = trs(*T[i]) if 'matrix' not in NODES[i] else np.array(NODES[i]['matrix']).reshape(4, 4).T
        W[i] = W[par[i]] @ L if i in par else L
    return W


def sample(anim, t):
    T = [list(x) for x in REST]
    for ch in anim['channels']:
        sm = anim['samplers'][ch['sampler']]
        ti = g.acc(sm['input']).ravel()
        vo = g.acc(sm['output'])
        n = ch['target']['node']
        p = ch['target']['path']
        if sm.get('interpolation') == 'CUBICSPLINE':
            vo = vo.reshape(len(ti), 3, -1)[:, 1]
        k = np.searchsorted(ti, t)
        k0 = max(min(k - 1, len(ti) - 1), 0)
        k1 = min(k, len(ti) - 1)
        f = 0.0 if k1 == k0 or sm.get('interpolation') == 'STEP' else (t - ti[k0]) / (ti[k1] - ti[k0])
        v = vo[k0] * (1 - f) + vo[k1] * f
        if p == 'rotation':
            if np.dot(vo[k0], vo[k1]) < 0:
                v = vo[k0] * (1 - f) - vo[k1] * f
            v = v / np.linalg.norm(v)
        T[n][{'translation': 0, 'rotation': 1, 'scale': 2}[p]] = list(v)
    return T


MESH = []
for i, n in enumerate(NODES):
    if 'mesh' not in n:
        continue
    for pr in J['meshes'][n['mesh']]['primitives']:
        m = {
            'node': i,
            'name': n.get('name') or '',
            'P': g.acc(pr['attributes']['POSITION']).astype(float),
            'I': (
                g.acc(pr['indices']).reshape(-1, 3)
                if 'indices' in pr
                else np.arange(J['accessors'][pr['attributes']['POSITION']]['count']).reshape(-1, 3)
            ).astype(int),
        }
        if 'skin' in n:
            sk = J['skins'][n['skin']]
            m['joints'] = sk['joints']
            m['ibm'] = g.acc(sk['inverseBindMatrices']).reshape(-1, 4, 4).transpose(0, 2, 1)
            m['J'] = g.acc(pr['attributes']['JOINTS_0']).astype(int)
            m['W'] = g.acc(pr['attributes']['WEIGHTS_0']).astype(float)
        nm = m['name']
        up_ = i
        while up_ in par and not NODES[up_].get('name'):
            up_ = par[up_]
        m['label'] = NODES[up_].get('name') or nm
        m['kind'] = (
            'body'
            if nm in BODY
            else 'coin'
            if nm.startswith(('prop_coins', 'prop_pauld', 'prop_skirt'))
            else 'tool'
            if (not nm or nm.startswith(tuple((flag('--tools') or 'tool_').split(','))))
            else 'deco'
        )
        MESH.append(m)
jname = lambda j: NODES[j].get('name', '')


def pose(m, W):
    if 'J' in m:
        Mj = np.stack([W[j] @ m['ibm'][k] for k, j in enumerate(m['joints'])])
        S = np.einsum('vk,vkij->vij', m['W'], Mj[m['J']])
        return np.einsum('vij,vj->vi', S[:, :3, :3], m['P']) + S[:, :3, 3]
    M = W[m['node']]
    return m['P'] @ M[:3, :3].T + M[:3, 3]


def vnormals(P, I):
    fn = np.cross(P[I[:, 1]] - P[I[:, 0]], P[I[:, 2]] - P[I[:, 0]])
    N = np.zeros_like(P)
    for k in range(3):
        np.add.at(N, I[:, k], fn)
    return N / np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-12)


def depth_in(
    Q, P, N, kd, reach=0.03
):
    d, k = kd.query(Q, distance_upper_bound=reach)
    ok = np.isfinite(d)
    out = np.zeros(len(Q))
    kk = k[ok]
    s = ((Q[ok] - P[kk]) * N[kk]).sum(1)
    out[ok] = np.maximum(-s, 0) * (np.abs(s) > 0.6 * d[ok])
    return out


def winding(Q, P, I):
    A = P[I[:, 0]][None] - Q[:, None]
    B = P[I[:, 1]][None] - Q[:, None]
    C = P[I[:, 2]][None] - Q[:, None]
    a_, b_, c_ = (np.linalg.norm(X, axis=2) for X in (A, B, C))
    num = np.einsum('qti,qti->qt', A, np.cross(B, C))
    den = (
        a_ * b_ * c_
        + np.einsum('qti,qti->qt', A, B) * c_
        + np.einsum('qti,qti->qt', A, C) * b_
        + np.einsum('qti,qti->qt', B, C) * a_
    )
    return np.abs(np.arctan2(num, den).sum(1)) / (2 * np.pi)


_BW = np.array([(i / 6, j / 6) for i in range(7) for j in range(7 - i)])


def surf(P, I):
    A, B, C = P[I[:, 0]], P[I[:, 1]], P[I[:, 2]]
    return (A[:, None] + _BW[None, :, :1] * (B - A)[:, None] + _BW[None, :, 1:] * (C - A)[:, None]).reshape(-1, 3)


def tri_dist(
    Q, P, I
):
    A, B, C = P[I[:, 0]], P[I[:, 1]], P[I[:, 2]]
    out = np.full(len(Q), np.inf)
    for i in range(0, len(Q), 64):
        q = Q[i : i + 64][:, None, :]
        ab, ac, ap = B - A, C - A, q - A
        d1, d2 = (ab * ap).sum(-1), (ac * ap).sum(-1)
        bp = q - B
        d3, d4 = (ab * bp).sum(-1), (ac * bp).sum(-1)
        cp = q - C
        d5, d6 = (ab * cp).sum(-1), (ac * cp).sum(-1)
        va, vb, vc = d3 * d6 - d5 * d4, d5 * d2 - d1 * d6, d1 * d4 - d3 * d2
        den = np.where(np.abs(va + vb + vc) < 1e-18, 1e-18, va + vb + vc)
        v, w = vb / den, vc / den
        X = A + v[..., None] * ab + w[..., None] * ac

        def seg(U, V):
            t = np.clip(((q - U) * (V - U)).sum(-1) / np.maximum(((V - U) ** 2).sum(-1), 1e-18), 0, 1)
            return U + t[..., None] * (V - U)

        cands = [X, seg(A, B), seg(B, C), seg(C, A)]
        inside = (va >= 0) & (vb >= 0) & (vc >= 0)
        dd = np.stack([np.linalg.norm(c - q, axis=-1) for c in cands])
        dd[0] = np.where(inside, dd[0], np.inf)
        out[i : i + 64] = dd.min(0).min(-1)
    return out


bodyM = [m for m in MESH if m['kind'] == 'body']
coins = [m for m in MESH if m['kind'] == 'coin']
tools = [m for m in MESH if m['kind'] == 'tool']


def region(m):
    if 'J' not in m:
        return np.array(['other'] * len(m['P']))
    nm = np.array([jname(m['joints'][j]) for j in range(len(m['joints']))])
    top = nm[m['J'][np.arange(len(m['P'])), m['W'].argmax(1)]]
    R = np.array(['torso'] * len(top), object)
    for i_, s in enumerate(top):
        side = 'L' if re.search(r'(\.|_)?L$', s) else 'R' if re.search(r'(\.|_)?R$', s) else ''
        if re.match(r'(arm_?[23]|forearm|hand|palm|finger|thumb|claw|wrist|elbow)', s, re.I):
            R[i_] = 'arm' + side
        elif re.match(r'(arm_?1|upper_?arm|clavicle|shoulder)', s, re.I):
            R[i_] = 'shoulder' + side
        elif re.match(r'(leg|thigh|shin|calf|foot|toe|ankle)', s, re.I):
            R[i_] = 'leg' + side
        elif re.match(r'tail', s, re.I):
            R[i_] = 'tail'
    return R


REG = np.concatenate([region(m) for m in bodyM])
HAND = np.concatenate([np.full(len(m['P']), m['name'].startswith('chand')) for m in bodyM])
off = np.cumsum([0] + [len(m['P']) for m in bodyM])
IB = np.concatenate([m['I'] + o for m, o in zip(bodyM, off)])
IH = IB[HAND[IB].all(1)] if HAND.any() else IB[:0]
IB_nh = IB[~HAND[IB].any(1)]


def REG_C(q):
    return 'coin over %s at %s' % (REG[np.nonzero(~HAND)[0][kd0.query(q)[1]]], np.round(q, 2).tolist())


coinlab = []
for m in coins:
    k = np.unique(np.round(m['P'] / 1e-5).astype(np.int64), axis=0, return_inverse=True)[1].ravel()
    T = k[m['I'].ravel()].reshape(-1, 3)
    n_ = k.max() + 1
    coinlab.append(
        connected_components(
            coo_matrix((np.ones(T.size), (np.repeat(T[:, 0], 3), T.ravel())), shape=(n_, n_)), directed=False
        )[1][k]
    )
W0 = worlds(REST)


def bind(m):
    return m['P'] if 'J' in m else pose(m, W0)


PB0 = np.concatenate([bind(m) for m in bodyM])
kd0 = cKDTree(PB0[~HAND])
for m, lab in zip(coins, coinlab):
    Q = bind(m)
    n_ = lab.max() + 1
    cen = np.zeros((n_, 3))
    np.add.at(cen, lab, Q)
    cen /= np.bincount(lab)[:, None]
    m['rest_d'] = kd0.query(cen)[0]
    m['rest_c'] = cen
SEAM = np.zeros(len(REG), bool)
_lL, _lR = np.nonzero(REG == 'legL')[0], np.nonzero(REG == 'legR')[0]
if len(_lL) and len(_lR):
    SEAM[_lL[cKDTree(PB0[_lR]).query(PB0[_lL])[0] < float(flag('--seam', 0.02))]] = True
anims = [an for an in J.get('animations', []) if not ONLY or an['name'] in ONLY.split(',')]
rows = []
fail = False
for an in anims:
    tmax = max(float(g.acc(s['input']).max()) for s in an['samplers'])
    worst = {k_: (0.0, 0.0) for k_ in LIM}
    why = {}
    for t in np.linspace(0, tmax, STEPS + 1):
        W = worlds(sample(an, t))
        PB = np.concatenate([pose(m, W) for m in bodyM])
        NB = vnormals(PB, IB)

        def kd_of(sel):
            return (cKDTree(PB[sel]), PB[sel], NB[sel])

        nonhand = ~HAND

        def note(k_, v, w_=''):
            if v > worst[k_][0]:
                worst[k_] = (float(v), float(t))
                why[k_] = w_

        ib_ = PB[:, 1].argmin()
        note('below-ground', -PB[ib_, 1], REG[ib_] + ' at %s' % np.round(PB[ib_], 2).tolist())
        kdN = kd_of(nonhand)
        for m in tools:
            Q = pose(m, W)
            if np.ptp(Q, 0).max() < 1e-3:
                continue
            dq_ = depth_in(Q, kdN[1], kdN[2], kdN[0])
            note(
                'tool-in-body',
                dq_.max(),
                m['label']
                + ' in '
                + (REG[np.nonzero(~HAND)[0][kdN[0].query(Q[dq_.argmax()])[1]]] if dq_.max() > 0 else '')
                + ' at %s' % np.round(Q[dq_.argmax()], 2).tolist(),
            )
            if HAND.any():
                kh = kd_of(HAND)
                dh_ = depth_in(Q, kh[1], kh[2], kh[0])
                c_ = np.nonzero(dh_ > 0.001)[0]
                if len(c_):
                    dh_[c_] = np.minimum(
                        dh_[c_], tri_dist(Q[c_], PB, IH)
                    )
                note('tool-in-hand', dh_.max(), m['label'] + ' at %s' % np.round(Q[dh_.argmax()], 2).tolist())
            lo, hi = Q.min(0) - 0.002, Q.max(0) + 0.002
            sel = np.nonzero(((PB > lo) & (PB < hi)).all(1) & ~HAND)[0]
            if len(sel):
                wn = np.concatenate([winding(PB[sel[i : i + 400]], Q, m['I']) for i in range(0, len(sel), 400)])
                ins = sel[wn > 0.5]
                if len(ins):
                    d_ = tri_dist(PB[ins], Q, m['I'])
                    note(
                        'body-in-tool',
                        d_.max(),
                        REG[ins[d_.argmax()]]
                        + ' in '
                        + m['label']
                        + ' at %s' % np.round(PB[ins[d_.argmax()]], 2).tolist(),
                    )
        for sd in ('L', 'R'):
            arm = REG == 'arm' + sd
            rest = np.isin(REG, ['torso', 'legL', 'legR', 'tail']) & nonhand
            if arm.any() and rest.any():
                k3 = kd_of(rest)
                da_ = depth_in(PB[arm], k3[1], k3[2], k3[0], 0.02)
                note(
                    'arm-in-body',
                    da_.max(),
                    'arm'
                    + sd
                    + ' in '
                    + (REG[np.nonzero(rest)[0][k3[0].query(PB[arm][da_.argmax()])[1]]] if da_.max() > 0 else '')
                    + ' at %s' % np.round(PB[arm][da_.argmax()], 2).tolist(),
                )
        lL, lR = (REG == 'legL') & ~SEAM, REG == 'legR'
        if lL.any() and lR.any():
            k4 = kd_of(lR)
            dl_ = depth_in(PB[lL], k4[1], k4[2], k4[0], 0.02)
            note('leg-in-leg', dl_.max(), 'legL in legR at %s' % np.round(PB[lL][dl_.argmax()], 2).tolist())
        if coins:
            kdA = cKDTree(PB[~HAND])
            for m, lab in zip(coins, coinlab):
                Q = pose(m, W)
                n_ = lab.max() + 1
                cen = np.zeros((n_, 3))
                np.add.at(cen, lab, Q)
                cen /= np.bincount(lab)[:, None]
                d_, _ = kdA.query(cen)
                lift = d_ - m['rest_d']
                c_ = np.nonzero(lift > 0.005)[0]
                if len(
                    c_
                ):
                    lift[c_] = tri_dist(cen[c_], PB, IB_nh) - tri_dist(m['rest_c'][c_], PB0, IB_nh)
                note('coin-float', lift.max(), REG_C(cen[lift.argmax()]))
    bad = [k_ for k_ in LIM if worst[k_][0] > LIM[k_]]
    fail |= bool(bad)
    rows.append(
        {
            'clip': an['name'],
            'worst': {k_: [round(v[0], 4), round(v[1], 3), why.get(k_, '')] for k_, v in worst.items()},
            'faults': bad,
        }
    )
    print(
        '%-8s %s %s'
        % (
            an['name'],
            'FAIL' if bad else 'pass',
            '  '.join(
                '%s %.1fmm@%.2fs%s'
                % (k_, worst[k_][0] * 1000, worst[k_][1], ('!(' + why.get(k_, '') + ')') if k_ in bad else '')
                for k_ in LIM
            ),
        )
    )
if flag('--json'):
    json.dump(rows, open(flag('--json'), 'w'), indent=1)
print('moveclash: %s (%d clips, %d frames each)' % ('FAIL' if fail else 'pass', len(anims), STEPS + 1))
sys.exit(1 if fail else 0)
