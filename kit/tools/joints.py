import json
import argparse
import numpy as np

FOREARM = 'forearm.'
UPPER_ARM = 'upper_arm.'


ap = argparse.ArgumentParser()
ap.add_argument('src')
ap.add_argument('out')
ap.add_argument('--tail', default='')
ap.add_argument('--tail-bones', type=int, default=5)
ap.add_argument('--hips', type=float, default=0.0)
ap.add_argument('--hand-len', type=float, default=0.115)
ap.add_argument('--low-pit', action='store_true')
A = ap.parse_args()


def obj(p):
    V = np.array([[float(x) for x in l.split()[1:4]] for l in open(p) if l.startswith('v ')])
    return np.c_[V[:, 0], -V[:, 2], V[:, 1]]


V = obj(A.src + '/carve.obj')
H = V[:, 2].max()
band = 0.004


def runs(z, gap=0.015):
    s = V[np.abs(V[:, 2] - z) < band]
    if not len(s):
        return []
    o = s[np.argsort(s[:, 0])]
    cut = np.nonzero(np.diff(o[:, 0]) > gap)[0] + 1
    return [p for p in np.split(o, cut) if len(p) > 3]


def c3(p):
    return [round(float(p[:, 0].mean()), 3), round(float(p[:, 1].mean()), 3)]


def boxmid(p):
    return [round(float((p[:, 0].min() + p[:, 0].max()) / 2), 3), round(float((p[:, 1].min() + p[:, 1].max()) / 2), 3)]


zs = np.arange(0.04 * H, 0.7 * H, 0.005)
legs = []
for z in zs:
    s_ = V[np.abs(V[:, 2] - z) < band]
    ix_ = np.sort(s_[np.abs(s_[:, 0]) < 0.08, 0])
    if (ix_ < 0).any() and (ix_ > 0).any() and not (np.diff(ix_) > 0.008).any():
        break
    r = runs(z)
    L = [p for p in r if p[:, 0].mean() > 0]
    R = [p for p in r if p[:, 0].mean() < 0]
    if not L or not R:
        break
    legs.append((z, c3(min(L, key=lambda p: p[:, 0].mean())), c3(max(R, key=lambda p: p[:, 0].mean()))))
crotch = legs[-1][0] if legs else 0.5 * H
if A.hips:
    crotch = A.hips
elif crotch < 0.38 * H:
    print('the legs close at %.2f m, under clothes: hips set to %.2f m' % (crotch, 0.46 * H))
    crotch = 0.46 * H
if not legs:
    s_ = V[V[:, 2] < V[:, 2].min() + 0.05 * H]
    xm_ = float(np.abs(s_[:, 0]).max()) if len(s_) else 0.1 * H
    ym_ = float(s_[:, 1].mean()) if len(s_) else 0.0
    print('no parted legs (a robe to the floor): legs straight under each half of the hem, %.2f m apart' % (0.9 * xm_))
    legs = [(z, [round(0.45 * xm_, 3), round(ym_, 3)], [round(-0.45 * xm_, 3), round(ym_, 3)]) for z in zs]


def leg_at(z):
    i = int(np.argmin([abs(l[0] - z) for l in legs]))
    return legs[i]


ank = 0.06 * H
knee = ank + (crotch - ank) * 0.48
hip = crotch + 0.05
s0 = V[V[:, 2] < V[:, 2].min() + 0.03 * H]
J = {}
for side, sg, k in (('L', 1, 1), ('R', -1, 2)):
    a = leg_at(ank)[k]
    kn = leg_at(knee)[k]
    hp = leg_at(crotch - 0.01)[k]
    ft = s0[(s0[:, 0] * sg) > 0]
    if len(ft):
        toe = [round(float(ft[:, 0].mean()), 3), round(float(ft[:, 1].min() + 0.02), 3), 0.02]
    else:
        toe = [a[0], round(a[1] - 0.10, 3), 0.02]
    J['thigh.' + side] = [[round(hp[0] * 0.8, 3), hp[1], round(hip, 3)], [kn[0], kn[1], round(knee, 3)]]
    J['shin.' + side] = [[kn[0], kn[1], round(knee, 3)], [a[0], a[1], round(ank, 3)]]
    J['foot.' + side] = [[a[0], a[1], round(ank, 3)], toe]
torso_half = []
seen = {'L': [], 'R': []}
for z in np.arange(0.3 * H, 0.9 * H, 0.005):
    r = runs(z)
    if not r:
        continue
    mid = min(r, key=lambda p: abs(p[:, 0].mean()))
    if z >= crotch:
        torso_half.append((z, (mid[:, 0].max() - mid[:, 0].min()) / 2))
    for p in r:
        if p is mid:
            continue
        seen['L' if p[:, 0].mean() > 0 else 'R'].append((z, c3(p)))
tops = {'L': None, 'R': None}
for sd, zs_ in seen.items():
    best = []
    cur_ = []
    for z, c in zs_:
        if cur_ and z - cur_[-1][0] > 0.012:
            cur_ = []
        cur_.append((z, c))
        if len(cur_) > len(best):
            best = list(cur_)
    if best:
        tops[sd] = best[-1]
arm = {}
for side, sg in (('L', 1), ('R', -1)):
    if not tops[side]:
        continue
    z, cur = tops[side]
    pts = [(z, cur)]
    while z > 0.2 * H:
        z -= 0.005
        r = [p for p in runs(z) if p[:, 0].mean() * sg > 0]
        if not r:
            break
        near_ = [p for p in r if abs(boxmid(p)[0] - cur[0]) < 0.06]
        if not near_:
            break
        best = np.concatenate(near_)
        if abs(boxmid(best)[0]) < 0.06:
            break
        cur = boxmid(best)
        pts.append((z, cur))
    arm[side] = pts
    pit_z, top = pts[0]
    tip_z, tip = pts[-1]
    shoulder = [
        round(sg * max(abs(top[0]) - 0.05, 0.08), 3),
        top[1],
        round(pit_z + 0.06, 3),
    ]
    path = (
        [np.array(shoulder)] + [np.array([c[0], c[1], z]) for z, c in pts] + [np.array([tip[0], tip[1], tip_z - 0.01])]
    )
    seg = np.cumsum([0] + [np.linalg.norm(path[i] - path[i - 1]) for i in range(1, len(path))])
    Lt = seg[-1]
    at = lambda f: [round(float(v), 3) for v in path[int(np.searchsorted(seg, f * Lt).clip(0, len(path) - 1))]]
    wf = float(np.clip(1 - A.hand_len * H / Lt, 0.6, 0.85))
    ef = min(0.45, wf - 0.15)
    if wf - ef < 0.5 * (1 - wf):
        ef = 0.55 * wf
    J[UPPER_ARM + side] = [shoulder, at(ef)]
    J[FOREARM + side] = [at(ef), at(wf)]
    J['hand.' + side] = [at(wf), at(1.0)]
pit = max([arm[k][0][0] for k in arm] or [0.75 * H])
nz = [(z, w) for z, w in torso_half if pit + 0.03 < z < pit + 0.25 * H] or [(pit + 0.1, 0)]
neck = min(nz, key=lambda t: t[1])[0]
c = lambda z: c3(min(runs(z) or [V[:1]], key=lambda p: abs(p[:, 0].mean())))
for s_ in 'LR':
    if UPPER_ARM + s_ in J:
        J[UPPER_ARM + s_][0][2] = round(pit + 0.4 * (neck - pit), 3)
for s_, _sg in (('L', 1), ('R', -1)):
    if UPPER_ARM + s_ not in J or s_ not in arm:
        continue
    sh_ = np.array(J[UPPER_ARM + s_][0], float)
    wr_ = np.array(J[FOREARM + s_][1], float)
    pp_ = [sh_] + [np.array([c_[0], c_[1], z_]) for z_, c_ in arm[s_] if z_ > wr_[2]] + [wr_]
    sg2_ = np.cumsum([0] + [np.linalg.norm(pp_[i] - pp_[i - 1]) for i in range(1, len(pp_))])
    k_ = int(np.searchsorted(sg2_, 0.55 * sg2_[-1]).clip(1, len(pp_) - 1))
    f_ = (0.55 * sg2_[-1] - sg2_[k_ - 1]) / max(sg2_[k_] - sg2_[k_ - 1], 1e-9)
    el_ = [round(float(v), 3) for v in pp_[k_ - 1] + f_ * (pp_[k_] - pp_[k_ - 1])]
    J[UPPER_ARM + s_][1] = el_
    J[FOREARM + s_][0] = list(el_)
for s_ in 'LR':
    if s_ not in arm:
        continue
    share_ = arm[s_][0][0] / H
    print(
        'armpit.%s: the arm stands apart from %.2f m, %.0f%% of the height (at least 60%%)'
        % (s_, arm[s_][0][0], 100 * share_)
    )
    if share_ < 0.6 and not A.low_pit:
        raise SystemExit(
            'joints: the %s arm is joined to the body down to %.2f m: paint the views again with the arms out (L96)'
            % ('left' if s_ == 'L' else 'right', arm[s_][0][0])
        )
for b_ in ('thigh', 'shin', 'foot'):
    if b_ + '.L' in J and b_ + '.R' in J:
        for e in (0, 1):
            left, right = J[b_ + '.L'][e], J[b_ + '.R'][e]
            m = round((left[0] - right[0]) / 2, 3)
            left[0], right[0] = m, -m
for nm, z0, z1 in (
    ('pelvis', hip, hip + (neck - hip) * 0.25),
    ('spine', hip + (neck - hip) * 0.25, hip + (neck - hip) * 0.55),
    ('chest', hip + (neck - hip) * 0.55, neck - 0.04),
    ('neck', neck - 0.04, neck + 0.04),
    ('head', neck + 0.04, H * 0.97),
):
    J[nm] = [[0.0, c(z0)[1], round(z0, 3)], [0.0, c(z1)[1], round(z1, 3)]]
J['head'][1][1] = J['head'][0][1]
par = {'spine': 'pelvis', 'chest': 'spine', 'neck': 'chest', 'head': 'neck'}
for s in 'LR':
    par.update(
        {
            f'upper_arm.{s}': 'chest',
            f'forearm.{s}': f'upper_arm.{s}',
            f'hand.{s}': f'forearm.{s}',
            f'thigh.{s}': 'pelvis',
            f'shin.{s}': f'thigh.{s}',
            f'foot.{s}': f'shin.{s}',
        }
    )
T = []
if A.tail:
    T = [p[:3] for p in json.load(open(A.tail))]
else:
    try:
        TV = obj(A.src + '/tail.obj')
    except FileNotFoundError:
        TV = None
    if TV is not None and len(TV):
        g = 0.02
        key = np.round(TV / g).astype(int)
        cells = {}
        for k_, p in zip(map(tuple, key), TV):
            cells.setdefault(k_, []).append(p)
        cen = {k_: np.mean(v, axis=0) for k_, v in cells.items()}
        root = min(cen, key=lambda k_: np.linalg.norm(cen[k_] - np.array([0, 0, hip + 0.05])))
        from collections import deque

        dist = {root: 0}
        q = deque([root])
        while q:
            k_ = q.popleft()
            for d in [(a, b, c_) for a in (-1, 0, 1) for b in (-1, 0, 1) for c_ in (-1, 0, 1)]:
                n_ = (k_[0] + d[0], k_[1] + d[1], k_[2] + d[2])
                if n_ in cen and n_ not in dist:
                    dist[n_] = dist[k_] + 1
                    q.append(n_)
        mx = max(dist.values())
        for i in range(A.tail_bones + 1):
            t_ = round(i * mx / A.tail_bones)
            ring = [cen[k_] for k_, v in dist.items() if abs(v - t_) <= 1]
            T.append([round(float(v), 3) for v in np.mean(ring, axis=0)])
if T:
    ix = np.linspace(0, len(T) - 1, A.tail_bones + 1).round().astype(int)
    for i in range(A.tail_bones):
        J[f'tail{i + 1}'] = [T[ix[i]], T[ix[i + 1]]]
        par[f'tail{i + 1}'] = 'pelvis' if i == 0 else f'tail{i}'
J['parent'] = par
json.dump(J, open(A.out, 'w'), indent=1)
print('hips %.2f, armpits %.2f, neck %.2f, height %.2f; %d bones' % (crotch, pit, neck, H, len(J) - 1))
