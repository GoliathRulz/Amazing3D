import sys
import os
import json
import math
import bpy
import bmesh
import numpy as np
from mathutils import Vector, Matrix

argv = sys.argv[sys.argv.index('--') + 1 :]
src, jfile, out, jout = argv[0], argv[1], argv[2], argv[3]


def flag(n, d=None):
    return argv[argv.index(n) + 1] if n in argv else d


bpy.ops.wm.open_mainfile(filepath=os.path.abspath(src))
J = json.load(open(jfile))
par = J.pop('parent', {})
names = list(J)
A_ = np.array([J[n][0] for n in names])
B_ = np.array([J[n][1] for n in names])
D_ = B_ - A_
meshes = [o for o in bpy.data.objects if o.type == 'MESH' and 'rest' in o.data.attributes]


def rest(o):
    a = np.zeros(len(o.data.vertices) * 3)
    o.data.attributes['rest'].data.foreach_get('vector', a)
    return a.reshape(-1, 3)


def nearest(P):
    t = np.clip(np.einsum('vbk,bk->vb', P[:, None] - A_[None], D_) / np.maximum((D_ * D_).sum(1), 1e-9), 0, 1)
    return np.linalg.norm(P[:, None] - (A_[None] + t[..., None] * D_[None]), axis=2).argmin(1)


spread = float(flag('--spread', 1.0))
curl = math.radians(float(flag('--curl', 12)))
FRONT = None
if flag('--carve'):
    from PIL import Image

    PJ = json.load(open(os.path.join(flag('--carve'), 'proj.json')))
    FRONT = (
        np.asarray(Image.open(os.path.join(flag('--carve'), 'front.png')).convert('RGB')).astype(float) / 255,
        PJ['front'],
        PJ['H'],
    )
for side in flag('--sides', 'L,R').split(','):
    sg = 1 if side == 'L' else -1
    hb = 'hand.' + side
    hi = names.index(hb)
    W = np.array(J[hb][0])
    T = np.array(J[hb][1])
    d = (T - W) / np.linalg.norm(T - W)
    out_ = np.array([sg, 0.0, 0.0])
    a = np.cross(d, out_)
    a /= np.linalg.norm(a)
    if a[1] > 0:
        a = -a
    n = np.cross(a, d)
    n /= np.linalg.norm(n)
    if n[0] * sg > 0:
        n = -n
    pts = []
    cols = []
    for o in meshes:
        if o.name.startswith('tail'):
            continue
        R = rest(o)
        m = nearest(R) == hi
        tq = np.clip((R - W) @ (T - W) / max(float((T - W) @ (T - W)), 1e-9), 0, 1)
        m &= np.linalg.norm(R - (W + tq[:, None] * (T - W)), axis=1) < float(flag('--hand-reach', 0.08))
        if m.any():
            pts.append((o, np.nonzero(m)[0], R[m]))
    allp = np.concatenate([p for _, _, p in pts])
    rel = allp - W
    t = rel @ d
    Lh = max(float(np.percentile(t, 99)), 0.06)
    w = float(np.percentile(rel @ a, 95) - np.percentile(rel @ a, 5))
    th = float(np.percentile(rel @ n, 95) - np.percentile(rel @ n, 5))
    w = max(w, 0.05)
    th = max(min(th, w * 0.6), 0.025)
    for o, idx, R in pts:
        me = o.data
        rr = R - W
        tt = rr @ d
        perp = rr - np.outer(tt, d)
        rmax = 0.6 * min(0.4 * w, 0.45 * min(th, 0.32 * w))
        new = (
            W
            + np.outer(np.clip(tt, -0.03, 0.0), d)
            + perp * np.clip(rmax / np.maximum(np.linalg.norm(perp, axis=1, keepdims=True), 1e-6), 0, 0.3)
        )
        for k, vi in enumerate(idx):
            me.vertices[int(vi)].co = Vector(new[k])
        ra = me.attributes['rest']
        for k, vi in enumerate(idx):
            ra.data[int(vi)].vector = Vector(new[k])
    bm = bmesh.new()

    def blob(c, ax, sx, sy, sz):
        ax0 = np.array(ax[0])
        ax1 = np.array(ax[1])
        ax2 = np.cross(ax0, ax1)
        M = Matrix(
            [
                [ax0[0] * sx, ax1[0] * sy, ax2[0] * sz, c[0]],
                [ax0[1] * sx, ax1[1] * sy, ax2[1] * sz, c[1]],
                [ax0[2] * sx, ax1[2] * sy, ax2[2] * sz, c[2]],
                [0, 0, 0, 1],
            ]
        )
        bmesh.ops.create_uvsphere(bm, u_segments=16, v_segments=10, radius=1.0, matrix=M)

    th = min(th, 0.32 * w)
    pth = float(flag('--palm-th', 0.4))
    for off in (-0.22, 0.0, 0.22):
        blob(W + d * 0.3 * Lh + a * off * w, (d, a), 0.25 * Lh, 0.3 * w, pth * th)
    blob(W - d * 0.02, (d, a), 0.14 * Lh + 0.02, 0.4 * w, 0.45 * th)
    r = float(flag('--finger-r', 0.13)) * w
    bones = {}
    TIPS = []
    beads = '--finger-beads' in argv

    def finger_flesh(p, q, dj, side_, L, rr, radius, j, tip):
        if beads:
            blob((p + q) / 2, (dj, side_), L / 2 + rr * 0.7, rr, rr * 0.9)
            return
        r2 = rr * 0.92 if tip else radius * (1 - 0.12 * (j + 1))
        k_ = max(3, int(math.ceil(L / (0.25 * rr))))
        for t_ in np.linspace(0.0, 1.0, k_ + 1)[(1 if j else 0) :]:
            rt = rr + (r2 - rr) * t_
            blob(p + dj * L * t_, (dj, side_), rt, rt, rt * 0.9)

    def finger(base, dir0, lens, radius, name):
        p = np.array(base)
        dd = np.array(dir0) / np.linalg.norm(dir0)
        segs = []
        for j, L in enumerate(lens):
            ang = curl * (j + 1)
            dj = dd * math.cos(ang) + n * math.sin(ang)
            dj /= np.linalg.norm(dj)
            q = p + dj * L
            rr = radius * (1 - 0.12 * j)
            side_ = np.cross(n, dj)
            side_ /= np.linalg.norm(side_)
            finger_flesh(p, q, dj, side_, L, rr, radius, j, j == len(lens) - 1)
            if j == len(lens) - 1:
                TIPS.append((p.copy(), q.copy()))
            segs.append([[round(float(v), 4) for v in p], [round(float(v), 4) for v in q]])
            p = q
        return segs

    FINGER_SET = {4: ((0.32, 0.11, -0.1, -0.3), (0.42, 0.46, 0.43, 0.34)), 3: ((0.27, 0.0, -0.27), (0.44, 0.46, 0.4))}[
        int(flag('--fingers', 4))
    ]
    for i, (off, L) in enumerate(zip(*FINGER_SET)):
        base = W + d * 0.52 * Lh + a * off * w * spread
        Lf = L * Lh * 1.05
        dir0 = d + a * off * 0.35 * spread
        for j, s in enumerate(finger(base, dir0, (Lf * 0.45, Lf * 0.3, Lf * 0.25), r, 'finger%d' % (i + 1))):
            bones['finger%d_%d.%s' % (i + 1, j + 1, side)] = s
    tb = W + d * 0.22 * Lh + a * 0.33 * w + n * 0.15 * th
    for j, s in enumerate(finger(tb, d * 0.8 + a * 0.45 + n * 0.3, (0.22 * Lh, 0.18 * Lh), r * 1.15, 'thumb')):
        bones['thumb%d.%s' % (j + 1, side)] = s
    hm = bpy.data.meshes.new('hand_' + side)
    bm.to_mesh(hm)
    bm.free()
    ho = bpy.data.objects.new('hand_' + side, hm)
    bpy.context.scene.collection.objects.link(ho)
    bpy.ops.object.select_all(action='DESELECT')
    ho.select_set(True)
    bpy.context.view_layer.objects.active = ho
    rm = ho.modifiers.new('rm', 'REMESH')
    rm.mode = 'VOXEL'
    rm.voxel_size = float(flag('--voxel', 0.0022))
    bpy.ops.object.modifier_apply(modifier='rm')
    sm = ho.modifiers.new('sm', 'CORRECTIVE_SMOOTH')
    sm.iterations = 6
    sm.use_only_smooth = True
    bpy.ops.object.modifier_apply(modifier='sm')
    hm = ho.data
    e1 = np.cross(d, [0.0, 1.0, 0.0])
    e1 /= max(np.linalg.norm(e1), 1e-9)
    e2 = np.cross(e1, d)
    e2 /= np.linalg.norm(e2)
    mitt = allp[(allp - W) @ d > 0.25 * Lh]
    co_ = np.zeros(len(hm.vertices) * 3)
    hm.vertices.foreach_get('co', co_)
    co_ = co_.reshape(-1, 3)

    def span(P_, e_):
        q_ = (P_ - W) @ e_
        return float(np.percentile(q_, 98) - np.percentile(q_, 2)) if len(q_) > 10 else 0.0

    want = [span(mitt, e1), span(mitt, e2)]
    got = [span(co_[(co_ - W) @ d > 0.25 * Lh], e1), span(co_[(co_ - W) @ d > 0.25 * Lh], e2)]
    fit_ = float(flag('--fit', 0.9))
    grow = [
        min(float(flag('--fit-max', 2.5)), w_ / g_) if g_ > 0 and w_ > 0 and g_ < fit_ * w_ else 1.0
        for w_, g_ in zip(want, got)
    ]

    def widen(P_):
        P_ = np.asarray(P_, float)
        r_ = P_ - W
        a1 = r_ @ e1
        a2 = r_ @ e2
        return (
            P_ + np.outer(a1 * (grow[0] - 1), e1) + np.outer(a2 * (grow[1] - 1), e2)
            if P_.ndim == 2
            else P_ + a1 * (grow[0] - 1) * e1 + a2 * (grow[1] - 1) * e2
        )

    if grow != [1.0, 1.0]:
        co_ = widen(co_)
        hm.vertices.foreach_set('co', co_.ravel())
        hm.update()
        for k in bones:
            bones[k] = [[round(float(v), 4) for v in widen(pt)] for pt in bones[k]]
        TIPS = [(widen(a_), widen(b_)) for a_, b_ in TIPS]
    after = [span(co_[(co_ - W) @ d > 0.25 * Lh], e1), span(co_[(co_ - W) @ d > 0.25 * Lh], e2)]
    ratio = [g_ / w_ if w_ > 0 else 1.0 for g_, w_ in zip(after, want)]
    print(
        'hand.%s against the painting: front %.2f, side %.2f (widened %.2f, %.2f)'
        % (side, ratio[0], ratio[1], grow[0], grow[1])
    )
    if min(ratio) < float(flag('--size-min', 0.8)):
        raise SystemExit(
            'hands: hand.%s is %.0f%% as broad as the painted one (most --size-min)' % (side, 100 * min(ratio))
        )
    if flag('--color'):
        c = [float(v) for v in flag('--color').split(',')]
    elif FRONT is not None:
        im, (k_, c_, _, _), H_ = FRONT
        far = allp[(allp - W) @ d > 0.3 * Lh]
        u = np.clip(np.round(far[:, 0] * k_ + c_).astype(int), 0, im.shape[1] - 1)
        v = np.clip(np.round((H_ - far[:, 2]) * k_).astype(int), 0, im.shape[0] - 1)
        px = im[v, u]
        ok = ~((px[:, 1] > px[:, 0] + 0.04) & (px[:, 1] > px[:, 2] + 0.04))
        c = list(np.median(px[ok] if ok.sum() > 10 else px, axis=0) ** 2.2)
    else:
        c = [0.06, 0.045, 0.05]
    cuff = float(flag('--cuff', 0.03))
    if FRONT is not None and cuff > 0:
        im, (k_, c_, _, _), H_ = FRONT
        tgt = np.array(c) ** (1 / 2.2)
        best_ = None
        for tq in np.linspace(0.1, 0.9, 17):
            for oq in np.linspace(-0.4, 0.4, 9):
                q = W + d * tq * Lh + a * oq * w
                u = int(round(q[0] * k_ + c_))
                v = int(round((H_ - q[2]) * k_))
                if 0 <= v < im.shape[0] and 0 <= u < im.shape[1]:
                    e_ = float(np.abs(im[v, u] - tgt).sum())
                    if best_ is None or e_ < best_[0]:
                        best_ = (e_, q)
        fi = names.index('forearm.' + side) if 'forearm.' + side in names else None
        for o in meshes:
            if 'paint_at' not in o.data.attributes or o.name.startswith('tail'):
                continue
            R = rest(o)
            tt = (R - W) @ d
            nb_ = nearest(R)
            m = ((nb_ == hi) | ((nb_ == fi) & (tt > -cuff))) & (
                np.linalg.norm((R - W) - np.outer(tt, d), axis=1) < float(flag('--hand-reach', 0.08))
            )
            if not m.any():
                continue
            for nm_ in ['paint_at', 'paint_n'] + [x.name for x in o.data.attributes if x.name.startswith('vis_')]:
                at_ = o.data.attributes[nm_]
                for vi in np.nonzero(m)[0]:
                    if nm_ == 'paint_at':
                        at_.data[int(vi)].vector = Vector(best_[1])
                    elif nm_ == 'paint_n':
                        at_.data[int(vi)].vector = Vector((0.0, -1.0, 0.0))
                    else:
                        at_.data[int(vi)].value = 1.0 if nm_ == 'vis_0' else 0.0
    mt = bpy.data.materials.new('hand_' + side)
    mt.use_nodes = True
    bs = mt.node_tree.nodes['Principled BSDF']
    bs.inputs['Base Color'].default_value = (*c, 1)
    bs.inputs['Roughness'].default_value = 0.45
    hm.materials.append(mt)
    bs.inputs['Emission Color'].default_value = (*c, 1)
    bs.inputs['Emission Strength'].default_value = 0.3
    if flag('--tip-color') and TIPS:
        tcol = [float(v) ** 2.2 for v in flag('--tip-color').split(',')]
        mt2 = bpy.data.materials.new('tips_' + side)
        mt2.use_nodes = True
        b2 = mt2.node_tree.nodes['Principled BSDF']
        b2.inputs['Base Color'].default_value = (*tcol, 1)
        b2.inputs['Roughness'].default_value = 0.6
        b2.inputs['Emission Color'].default_value = (*tcol, 1)
        b2.inputs['Emission Strength'].default_value = 0.3
        hm.materials.append(mt2)
        cen = np.array([p_.center for p_ in hm.polygons])
        best = np.full(len(cen), 1e9)
        tip = np.zeros(len(cen), bool)
        segs_all = [(a_, b_, True) for a_, b_ in TIPS] + [
            (np.array(a_), np.array(b_), False) for a_, b_ in bones.values()
        ]
        for a_, b_, is_tip in segs_all:
            dd = b_ - a_
            tt = np.clip((cen - a_) @ dd / max(dd @ dd, 1e-12), 0, 1)
            dist = np.linalg.norm(cen - (a_ + tt[:, None] * dd), axis=1)
            closer = dist < best - 1e-6
            best[closer] = dist[closer]
            tip[closer] = is_tip & (tt[closer] > 0.15)
        for p_, t_ in zip(hm.polygons, tip):
            p_.material_index = 1 if t_ else 0
    for p_ in hm.polygons:
        p_.use_smooth = True
    ra = hm.attributes.new('rest', 'FLOAT_VECTOR', 'POINT')
    co = np.zeros(len(hm.vertices) * 3)
    hm.vertices.foreach_get('co', co)
    ra.data.foreach_set('vector', co)
    for k, v in bones.items():
        J[k] = v
        stem, num = k.split('.')[0].rsplit('_', 1) if '_' in k else ('thumb', k.split('.')[0][5:])
        par[k] = (
            hb
            if num == '1'
            else ('%s_%d.%s' % (stem, int(num) - 1, side) if stem != 'thumb' else 'thumb%d.%s' % (int(num) - 1, side))
        )
    print(
        'hand.%s: length %.3f m, width %.3f m, %d vertices, %d finger bones'
        % (side, Lh, w, len(hm.vertices), len(bones))
    )
J['parent'] = par
json.dump(J, open(jout, 'w'), indent=1)
bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(out))
