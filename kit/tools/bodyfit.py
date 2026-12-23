import sys
import os
import json
import numpy as np
import bpy
from mathutils import Vector

a = sys.argv[sys.argv.index('--') + 1 :]
RB, FIG, OUT = a[:3]


def flag(n, d=None):
    return a[a.index(n) + 1] if n in a else d


H = float(flag('--height', 1.65))
CLOTH = float(flag('--cloth', 0.015))
ARMMAX = float(flag('--armmax', 1.6))
WMAX = float(flag('--waist-max', 1.3))
TMAX = float(flag('--thigh-max', 1.4))
REPORT = flag('--report', os.path.splitext(OUT)[0] + '-bodyfit.json')

import trimesh

fm = trimesh.load(FIG, force='mesh')
F = np.array(fm.vertices)[:, [0, 2, 1]]
F[:, 1] *= -1
F[:, 2] -= F[:, 2].min()
s_ = H / F[:, 2].max()
F *= s_
F[:, 0] -= (F[:, 0].max() + F[:, 0].min()) / 2
fm.vertices = F


def bands(mesh_or_pts, zs, sel):
    """half width (x) and depth (y, front to back) of the part that `sel(poly_centre)` picks, at each height"""
    out = []
    for z in zs:
        s = mesh_or_pts.section(plane_origin=[0, 0, z], plane_normal=[0, 0, 1])
        if s is None:
            out.append(None)
            continue
        best = None
        for e in s.discrete:
            P = np.asarray(e)[:, :2]
            c = P.mean(0)
            if sel(c, P) and (best is None or len(P) > len(best)):
                best = P
        out.append(None if best is None else (best[:, 0].min(), best[:, 0].max(), best[:, 1].min(), best[:, 1].max()))
    return out


zs = np.linspace(0.02, 0.98, 97) * H


def centre_hit(z):
    s = fm.section(plane_origin=[0, 0, z], plane_normal=[0, 0, 1])
    if s is None:
        return False
    for e in s.discrete:
        P = np.asarray(e)[:, :2]
        if P[:, 0].min() < 0 < P[:, 0].max() and abs(P[:, 0].mean()) < 0.05 * H:
            return True
    return False


gap = [not centre_hit(z) for z in zs]
zc = max((z for z, g in zip(zs, gap) if g and z < 0.6 * H), default=0.45 * H)
torso_sel = lambda c, P: P[:, 0].min() < 0 < P[:, 0].max()
TB = bands(fm, zs, torso_sel)
hw = np.array([np.nan if b is None else min(-b[0], b[1]) for b in TB])
top_ = [i for i in range(len(zs) - 1, -1, -1) if zs[i] > 0.6 * H and not np.isnan(hw[i])]
w_ = hw[top_]
j_ = None
for i in range(
    2, len(w_) - 3
):
    if w_[i] < 0.9 * w_[:i].max() and w_[i + 1 : i + 4].max() > 1.3 * w_[i]:
        j_ = i + int(np.argmin(w_[i : i + 2]))
        break
zn = zs[top_[j_]] if j_ is not None else 0.8 * H
if flag('--neck-z'):
    zn = float(flag('--neck-z'))
print('profile', ' '.join('%.2f:%.3f' % (zs[i] / H, hw[i]) for i in top_[:40]))
CR = flag('--crotch-ratio')
if CR or zc < 0.3 * zn:
    zc0 = zc
    zc = float(CR or 0.38) * zn
    print('crotch hidden (gap opens at %.3f): set at %.3f' % (zc0, zc))
print('figure: crotch %.3f neck %.3f of %.2f m' % (zc, zn, H))

bpy.ops.wm.open_mainfile(filepath=os.path.abspath(RB))
sc = bpy.context.scene
body = sc.objects['body']
skel = next(o for o in sc.objects if o.type == 'ARMATURE')
for o in [o for o in sc.objects if o.type == 'MESH' and o.data.shape_keys]:
    kb_ = o.shape_key_add(name='mix', from_mix=True)
    co_ = [tuple(d.co) for d in kb_.data]
    o.shape_key_clear()
    for v, q in zip(o.data.vertices, co_):
        v.co = q
bones = {b.name: (np.array(b.head_local), np.array(b.tail_local)) for b in skel.data.bones}
bc = bones['thigh.L'][0][2]
bn = bones['neck'][0][2]
BV = np.array([v.co[:] for v in body.data.vertices])
btop = BV[:, 2].max()
bt = trimesh.Trimesh(
    BV,
    np.array(
        [p.vertices[:] for p in body.data.polygons if len(p.vertices) == 3]
        + [
            [p.vertices[0], p.vertices[i], p.vertices[i + 1]]
            for p in body.data.polygons
            if len(p.vertices) > 3
            for i in range(1, len(p.vertices) - 1)
        ]
    ),
    process=False,
)
print('body: crotch %.3f neck %.3f top %.3f' % (bc, bn, btop))

s0 = (zn - zc) / (bn - bc)
sL = zc / bc
cy = float(np.median(BV[np.abs(BV[:, 2] - (bc + bn) / 2) < 0.05][:, 1]))


def G(p):
    p = np.asarray(p, float)
    z = zc + (p[2] - bc) * s0 if p[2] >= bc else p[2] * sL
    return np.array([p[0] * s0, cy + (p[1] - cy) * s0, z])


nb = 9
zb = np.linspace(bc + 0.25 * (bn - bc), bc + 0.55 * (bn - bc), nb)
BB = bands(bt, zb, torso_sel)
FB = bands(fm, [G([0, 0, z])[2] for z in zb], torso_sel)
rx = [(min(-f[0], f[1]) - CLOTH) / (s0 * min(-b[0], b[1])) for b, f in zip(BB, FB) if b and f]
ry = [((f[3] - f[2]) - 2 * CLOTH) / (s0 * (b[3] - b[2])) for b, f in zip(BB, FB) if b and f]
gx = float(np.clip(np.median(rx), 0.85, WMAX)) if rx else 1.0
gy = float(np.clip(np.median(ry), 0.85, WMAX)) if ry else 1.0
leg_sel = lambda c, P: c[0] > 0.02 * H
lb = bands(bt, [bc * 0.75], leg_sel)[0]
lf = bands(fm, [zc * 0.75], leg_sel)[0]
gl = float(np.clip(((lf[1] - lf[0]) / 2 - CLOTH) / (s0 * (lb[1] - lb[0]) / 2), 0.85, TMAX)) if lb and lf else 1.0
reach_f = float(F[(F[:, 2] > 0.3 * H) & (F[:, 2] < 0.7 * H)][:, 0].max())
hb = bones['hand.L']
sh = bones['upper_arm.L'][0]
reach_b = float(BV[BV[:, 0] > sh[0]][:, 0].max())
la = float(np.clip((reach_f - s0 * sh[0]) / max(1e-3, reach_b - sh[0]), 0.6 * s0, s0))
ra = float(np.clip(s0 * gx, la, 1.6 * la))
print(
    'scales: body %.2f legs z %.2f waist x %.2f y %.2f thigh %.2f arm length %.2f thickness %.2f'
    % (s0, sL, gx, gy, gl, la, ra)
)


def torso_extra(q, wl):
    f = 1 - wl
    return np.array([q[0] * (1 + f * (gx - 1)), cy + (q[1] - cy) * (1 + f * (gy - 1)), q[2]])


def leg_map(p):
    side = '.L' if p[0] > 0 else '.R'
    hip = bones['thigh' + side][0]
    end = bones['shin' + side][1]
    A = G(hip)
    d = sL * (end - hip)
    q = A + sL * (p - hip)
    u = np.clip(np.dot(q - A, d) / np.dot(d, d), 0, 1)
    c = A + u * d
    q = c + (q - c) * (s0 * gl / sL)
    if p[2] < end[2]:
        q[2] = (A + d)[2] * p[2] / end[2]
    return q


arm_names = ('upper_arm', 'elbow', 'forearm', 'hand', 'finger', 'thumb')
leg_names = ('thigh', 'knee', 'shin', 'foot', 'toe')


def arm_map(p, wts=None):
    side = '.L' if p[0] > 0 else '.R'
    sh = bones['upper_arm' + side][0]
    best = None
    acc = np.zeros(3)
    wsum_ = 0.0
    for n in ('upper_arm', 'elbow', 'forearm', 'hand'):
        if n + side not in bones:
            continue
        A, B = bones[n + side]
        d = B - A
        u = np.clip(np.dot(p - A, d) / np.dot(d, d), 0, 1)
        c = A + u * d
        r = np.linalg.norm(p - c)
        if n != 'elbow' and (best is None or r < best[0]):
            best = (r, c)
        if wts:
            w_ = wts.get(n + side, 0.0) + (
                sum(v_ for k_, v_ in wts.items() if k_.startswith(('finger', 'thumb'))) if n == 'hand' else 0.0
            )
            acc += w_ * c
            wsum_ += w_
    c = acc / wsum_ if wsum_ > 0.2 else best[1]
    return G(sh) + la * (c - sh) + ra * (p - c)


def warp(p, wa, wl, wts=None):
    q = torso_extra(G(p), wl)
    if wl > 0:
        q = leg_map(p) * wl + q * (1 - wl)
    return q if wa <= 0 else arm_map(p, wts) * wa + q * (1 - wa)


for o in [o for o in sc.objects if o.type == 'MESH' and (o.parent == skel or o.name == 'body')]:
    gio = {g.index: g.name for g in o.vertex_groups}
    for v in o.data.vertices:
        p = np.array((o.matrix_world @ v.co)[:])
        wa = min(1.0, sum(g.weight for g in v.groups if gio.get(g.group, '').startswith(arm_names)))
        wl = min(1.0, sum(g.weight for g in v.groups if gio.get(g.group, '').startswith(leg_names)))
        wts = {gio.get(g.group, ''): g.weight for g in v.groups} if wa > 0 else None
        v.co = o.matrix_world.inverted() @ Vector(warp(p, wa, wl, wts))
    o.data.update()
bpy.context.view_layer.objects.active = skel
bpy.ops.object.mode_set(mode='EDIT')
new_ends = {}
for eb in skel.data.edit_bones:
    for end in ('head', 'tail'):
        p = np.array(getattr(eb, end)[:])
        if eb.name.startswith(arm_names):
            q = arm_map(p)
        elif eb.name.startswith(leg_names):
            q = warp(p, 0.0, 1.0)
        else:
            q = warp(p, 0.0, 0.0)
        new_ends[(eb.name, end)] = Vector(q)
for eb in skel.data.edit_bones:
    eb.head = new_ends[(eb.name, 'head')]
    eb.tail = new_ends[(eb.name, 'tail')]
bpy.ops.object.mode_set(mode='OBJECT')
bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(OUT))
BV2 = np.array([v.co[:] for v in body.data.vertices])
rep = {
    'figure': FIG,
    'height': H,
    'cloth': CLOTH,
    'figure_crotch': round(float(zc), 4),
    'figure_neck': round(float(zn), 4),
    'body_crotch': round(float(bc), 4),
    'body_neck': round(float(bn), 4),
    'body': round(float(s0), 3),
    'legs_z': round(float(sL), 3),
    'waist': [round(float(gx), 3), round(float(gy), 3)],
    'thigh': round(float(gl), 3),
    'arm_length': round(float(la), 3),
    'arm_thickness': round(float(ra), 3),
    'body_top_after': round(float(BV2[:, 2].max()), 4),
}
json.dump(rep, open(REPORT, 'w'), indent=1)
print('bodyfit ->', OUT)
