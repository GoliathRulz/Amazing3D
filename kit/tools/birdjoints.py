import json
import argparse
import os
import numpy as np

ap = argparse.ArgumentParser()
ap.add_argument('src')
ap.add_argument('out')
ap.add_argument(
    '--spec',
    default='',
    help="the bird's spec: with a `bill` traced on the views, the bill's joints come from it (a carve made after partmask.py took the bill out has none)",
)
ap.add_argument(
    '--template', default=os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'specs', 'template-bird.json')
)
A = ap.parse_args()
T = json.load(open(A.template))
S = T['shares']


def obj(p):
    V = np.array([[float(x) for x in l.split()[1:4]] for l in open(p) if l.startswith('v ')])
    return np.c_[V[:, 0], -V[:, 2], V[:, 1]]


V = obj(A.src + '/carve.obj')
H = float(V[:, 2].max())
band = 0.004 * H / 1.8


def sl(z):
    return V[np.abs(V[:, 2] - z) < band]


def r3(p):
    return [round(float(v), 3) for v in p]


top = V[V[:, 2] > 0.7 * H]
tip = top[np.argmin(top[:, 1])]
SB = json.load(open(A.spec)).get('bill') if A.spec else None
if SB:
    tip = np.array([0.0, float(SB['tip']), float(np.interp(SB['tip'], *zip(*sorted(SB.get('mouth', SB['bottom'])))))])
bz = tip[2]
row = V[(np.abs(V[:, 2] - bz) < 0.02 * H)]
ys = np.arange(tip[1], tip[1] + 0.3 * H, 0.004)
wid = [np.ptp(row[np.abs(row[:, 1] - y) < 0.004][:, 0]) if (np.abs(row[:, 1] - y) < 0.004).sum() > 3 else 0 for y in ys]
headw = max(wid) if wid else 0.1
root_y = next((y for y, w in zip(ys, wid) if w > 0.6 * headw), tip[1] + 0.08 * H)
if SB:
    root_y = float(SB['cut'])
crown = float(V[:, 2].max())
skull_base = bz - 0.06 * H
ext = []
for z in np.arange(0.35 * H, skull_base, 0.01 * H):
    s = sl(z)
    if len(s) > 10:
        ext.append((z, float(np.ptp(s[:, 1])), float(np.ptp(s[:, 0])), float(s[:, 1].mean())))
breast = max((e for e in ext if e[0] < 0.7 * H), key=lambda e: e[1])
neckmin = min(e[2] for e in ext if e[0] > breast[0])
base = next((e for e in ext if e[0] > breast[0] and e[2] < 1.4 * neckmin), ext[-1])
nz = np.linspace(base[0], skull_base, 5)


def mid(z):
    s = sl(z)
    s = s[np.abs(s[:, 0]) < 0.6 * neckmin + 0.01]
    return [0.0, float(s[:, 1].mean()) if len(s) else base[3], float(z)]


NK = [mid(z) for z in nz]
J = {}
for i, nm in enumerate(['neck1', 'neck2', 'neck3', 'neck']):
    J[nm] = [r3(NK[i]), r3(NK[i + 1])]
hy = float(top[top[:, 2] > skull_base][:, 1].mean())
J['head'] = [r3(NK[-1]), r3([0, NK[-1][1], crown - 0.01 * H])]
J['bill'] = [r3([0, root_y, bz + 0.005 * H]), r3([0, tip[1], bz])]
J['jaw'] = [r3([0, root_y + 0.01 * H, bz - 0.012 * H]), r3([0, tip[1] + 0.02 * H, bz - 0.015 * H])]


def cy(z):
    s = sl(z)
    s = s[np.abs(s[:, 0]) < 0.1 * H]
    return float((s[:, 1].min() + s[:, 1].max()) / 2) if len(s) else 0.0


hip_z = S['hip'] * H
sh_z = min(S['shoulder'] * H, base[0] - 0.02 * H)
J['pelvis'] = [r3([0, cy(hip_z), hip_z]), r3([0, cy(hip_z + 0.08 * H), hip_z + 0.08 * H])]
J['spine'] = [J['pelvis'][1], r3([0, cy(hip_z + 0.17 * H), hip_z + 0.17 * H])]
J['chest'] = [J['spine'][1], r3([0, NK[0][1] + 0.02 * H, base[0]])]
J['neck1'][0] = J['chest'][1]

P = {}
for side, sg in (('L', 1), ('R', -1)):
    low = V[(V[:, 0] * sg > 0.01) & (V[:, 2] < 0.16 * H)]
    if not len(low):
        low = V[V[:, 2] < 0.16 * H]
    ank_z = S['ankle'] * H
    a = low[np.abs(low[:, 2] - ank_z) < 0.01 * H]
    ankle = [float(a[:, 0].mean()), float(a[:, 1].mean()), ank_z] if len(a) else [sg * 0.08 * H, 0.0, ank_z]
    floor = low[low[:, 2] < 0.03 * H]
    toe = floor[np.argmin(floor[:, 1])] if len(floor) else np.array([ankle[0], ankle[1] - 0.1 * H, 0])
    ball = [ankle[0], ankle[1] - 0.02 * H, S['ball'] * H]
    knee = [ankle[0] * 0.9, ankle[1] - 0.04 * H, S['knee'] * H]
    hip = [ankle[0] * 0.7, J['pelvis'][0][1] + 0.01 * H, hip_z]
    J['thigh.' + side] = [r3(hip), r3(knee)]
    J['shin.' + side] = [r3(knee), r3(ankle)]
    J['tarsus.' + side] = [r3(ankle), r3(ball)]
    J['foot.' + side] = [r3(ball), r3([toe[0], toe[1], 0.01 * H])]
    body = V[(V[:, 2] > hip_z) & (V[:, 2] < sh_z)]
    zs = np.arange(hip_z, sh_z, 0.01 * H)
    bw = []
    for z in zs:
        s = body[np.abs(body[:, 2] - z) < band]
        s = s[s[:, 0] * sg > 0]
        if len(s) < 5:
            continue
        o = np.sort(s[:, 0] * sg)
        gaps = np.nonzero(np.diff(o) > 0.015)[0]
        bw.append(o[gaps[0]] if len(gaps) else None)
    inner = [b for b in bw if b is not None]
    shoulder = [sg * max(0.05 * H, (np.median(inner) if inner else S['wing_out'] * H) * 0.8), cy(sh_z), sh_z]
    out = V[
        (V[:, 0] * sg > (np.median(inner) if inner else S['wing_out'] * H) + 0.01)
        & (V[:, 2] > hip_z - 0.1 * H)
        & (V[:, 2] < sh_z + 0.05 * H)
    ]
    if len(out) > 50:
        d = np.linalg.norm(out - np.array(shoulder), axis=1)
        wt = out[np.argmax(d)]
        P[side] = 'measured'
    else:
        wt = np.array([sg * (S['wing_out'] * H + 0.02 * H), shoulder[1] + 0.03 * H, hip_z])
        P[side] = 'from the template (no wing stands apart from the body: paint the views with the wings out)'
    sv, wv = np.array(shoulder), np.array(wt)
    J['upper_arm.' + side] = [r3(sv), r3(sv + 0.38 * (wv - sv))]
    J['forearm.' + side] = [J['upper_arm.' + side][1], r3(sv + 0.7 * (wv - sv))]
    J['hand.' + side] = [J['forearm.' + side][1], r3(wv)]
for b in ('thigh', 'shin', 'tarsus', 'foot', 'upper_arm', 'forearm', 'hand'):
    for e in (0, 1):
        m = round((J[b + '.L'][e][0] - J[b + '.R'][e][0]) / 2, 3)
        J[b + '.L'][e][0] = m
        J[b + '.R'][e][0] = -m
        for k in (1, 2):
            a_ = round((J[b + '.L'][e][k] + J[b + '.R'][e][k]) / 2, 3)
            J[b + '.L'][e][k] = a_
            J[b + '.R'][e][k] = a_
back = V[(V[:, 2] > 0.12 * H) & (V[:, 2] < sh_z) & (np.abs(V[:, 0]) < 0.06 * H)]
tt = back[np.argmax(back[:, 1])]
tr = [0, J['pelvis'][0][1] + 0.08 * H, S['tail_root'] * H]
J['tail1'] = [r3(tr), r3((np.array(tr) + tt) / 2)]
J['tail2'] = [J['tail1'][1], r3(tt)]

par = {}
for nm, b in T['bones'].items():
    if b['parent']:
        par[nm] = b['parent']
    if nm.endswith('.L'):
        r = nm[:-2] + '.R'
        p = b['parent']
        par[r] = p[:-2] + '.R' if p and p.endswith('.L') else p
J['parent'] = par
missing = [b for b in par if b not in J]
if missing:
    raise SystemExit('birdjoints: no joint for ' + ', '.join(missing))
json.dump(J, open(A.out, 'w'), indent=1)
print(
    'bird %.2f m: bill tip %.2f m up and %.2f m forward, neck from %.2f to %.2f m, ankle %.2f m; wings L %s, R %s; %d bones'
    % (H, bz, -tip[1], base[0], skull_base, S['ankle'] * H, P['L'], P['R'], len(J) - 1)
)
