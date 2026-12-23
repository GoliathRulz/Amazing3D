import sys
import os
import json
import bpy
import numpy as np
from PIL import Image

argv = sys.argv[sys.argv.index('--') + 1 :]
src, specp, cd = argv[:3]


def flag(n, d=None):
    return argv[argv.index(n) + 1] if n in argv else d


tol = float(flag('--tol', 0.3))
band = float(flag('--band', 0.04))
share = float(flag('--share', 0.3))
spec = json.load(open(specp))
PJ = json.load(open(os.path.join(cd, 'proj.json')))
H = PJ['H']
bpy.ops.wm.open_mainfile(filepath=os.path.abspath(src))
body = bpy.data.objects['body']
me = body.data
nV = len(me.vertices)
P = np.zeros(nV * 3)
me.vertices.foreach_get('co', P)
P = P.reshape(-1, 3)
N = np.zeros(nV * 3)
me.vertices.foreach_get('normal', N)
N = N.reshape(-1, 3)


def att(n, w=1, d=0.0):
    a = me.attributes.get(n)
    if a is None:
        return np.full((nV, w), d) if w > 1 else np.full(nV, d)
    if w == 1:
        v = np.zeros(nV)
        a.data.foreach_get('value', v)
        return v
    v = np.zeros(nV * w)
    a.data.foreach_get('color' if a.data_type in ('FLOAT_COLOR', 'BYTE_COLOR') else 'vector', v)
    return v.reshape(-1, w)


fails = []

zones = [z for z in (body.get('bare_zones') or '').split(',') if z]
feats = spec.get('features', ['mouth'] if spec.get('head') or spec.get('face') else [])
mouth = att('bare_mouth')
for f in feats:
    HP = {'bill': ['bill_upper'], 'mouth': ['bill_lower'], 'eyes': ['eye.L', 'eye.R'], 'nostrils': ['bill_upper']}
    if (
        f in HP
        and all(n in bpy.data.objects for n in HP[f])
        and (f != 'nostrils' or (spec.get('bill') or {}).get('nostril'))
    ):
        ok = True
    elif f == 'mouth':
        ok = (mouth > 0.5).sum() >= 20
    else:
        ok = f in zones
    print('facecheck required %-8s %s' % (f, 'ok' if ok else '<- FAIL, not built'))
    if not ok:
        fails.append('required ' + f)

mo = spec.get('mouth') or {}
for view, d_, ax, key in (('front', np.array([0, -1.0, 0]), 0, 'front'), ('side', np.array([1.0, 0, 0]), 1, 'side')):
    tr = mo.get(key)
    if not tr:
        continue
    art = (max(abs(q[0]) for q in tr) * 2) if view == 'front' else (max(q[0] for q in tr) - min(q[0] for q in tr))
    seen = (mouth > 0.5) & (N @ d_ > 0.25) & ((P[:, 0] > 0) if view == 'side' else True)
    got = float(np.ptp(P[seen, ax])) if seen.sum() > 3 else 0.0
    ok = got >= 0.75 * art
    print(
        'facecheck mouth %-5s painted %.1f cm, model %.1f cm seen  %s'
        % (view, 100 * art, 100 * got, 'ok' if ok else '<- FAIL, too short from this side')
    )
    if not ok:
        fails.append('mouth ' + view)

fur = np.array(body.get('bare_fur') or [0, 0, 0], float)
zw = att('bare_zone')
zc = att('bare_zone_col', 4)[:, :3]
zc = np.where(zw[:, None] > 0, np.clip(zc, 0, 1) ** (1 / 2.2) * 255, fur)
col = fur * (1 - zw[:, None]) + zc * zw[:, None]
mod = (mouth > 0.05) | (att('bare_detail') > 0.3) | (att('bare_cover') > 0.5)
from mathutils.bvhtree import BVHTree
from mathutils import Vector


def bvh_(objs):
    vs, fs = [], []
    for o in objs:
        b0 = len(vs)
        vs += [(o.matrix_world @ v.co)[:] for v in o.data.vertices]
        fs += [[b0 + i for i in p_.vertices] for p_ in o.data.polygons]
    return BVHTree.FromPolygons(vs, fs) if fs else None


parts = [o for o in bpy.data.objects if o.type == 'MESH' and o.name.startswith('part_')]
bp_ = bvh_(parts)
if bp_:
    mod |= np.array([bp_.find_nearest(Vector(q), 0.02)[0] is not None for q in P])
occ_ = bvh_(
    [
        o
        for o in bpy.data.objects
        if o.type == 'MESH' and (o.name.startswith(('ear_', 'hand_', 'paw_')) or o.name == 'tail')
    ]
)


def hs_(c):
    mx, mn = c.max(-1), c.min(-1)
    d = np.maximum(mx - mn, 1e-6)
    r, g, b = c[..., 0], c[..., 1], c[..., 2]
    h = np.where(mx == r, ((g - b) / d) % 6, np.where(mx == g, (b - r) / d + 2, (r - g) / d + 4)) * 60
    return h, (mx - mn) / np.maximum(mx, 1)


def off_(a, b):
    ha, sa = hs_(a)
    hb, sb = hs_(b)
    dh = np.abs((ha - hb + 180) % 360 - 180)
    dark = (a.max(-1) < 70) & (b.max(-1) < 70)
    return ((np.abs(sa - sb) > tol) | ((dh > 30) & (np.minimum(sa, sb) > 0.3))) & ~dark


if not body.get('bare_fur'):
    for o in [
        o for o in bpy.data.objects if o.type == 'MESH' and o.name.startswith(('bill_', 'foot.')) and o.data.materials
    ]:
        nt = o.data.materials[0].node_tree
        bc = nt.nodes['Principled BSDF'].inputs['Base Color']
        lk = bc.links[0].from_node if bc.is_linked else None
        lin = np.array((lk.inputs['A'].default_value if lk and 'A' in lk.inputs else bc.default_value)[:3])
        mc = np.where(lin <= 0.0031308, lin * 12.92, 1.055 * lin ** (1 / 2.4) - 0.055) * 255
        Q = np.array([(o.matrix_world @ v.co)[:] for v in o.data.vertices])
        view = 'side'
        k, c = PJ[view][0], PJ[view][1]
        sgn = PJ[view][4] if len(PJ[view]) > 4 else 1
        im = np.asarray(Image.open(os.path.join(cd, view + '.png')).convert('RGB')).astype(float)
        if flag('--art-side'):
            from scipy import ndimage

            a_ = np.asarray(Image.open(flag('--art-side')).convert('RGBA'))
            m_ = a_[..., 3] > 128
            lab, n_ = ndimage.label(m_)
            if n_ > 1:
                m_ = lab == 1 + int(np.argmax(ndimage.sum(m_, lab, range(1, n_ + 1))))
            ys_, xs_ = np.nonzero(m_)
            a_ = a_[ys_.min() : ys_.max() + 1, xs_.min() : xs_.max() + 1]
            m_ = m_[ys_.min() : ys_.max() + 1, xs_.min() : xs_.max() + 1]
            t_ = m_[int(m_.shape[0] * 0.33) : int(m_.shape[0] * 0.55)]
            c = float(np.mean([np.mean(np.nonzero(r)[0]) for r in t_ if r.any()]))
            im = a_[..., :3].astype(float)
        ui = np.clip(np.round(Q[:, 1] * k * sgn + c).astype(int), 0, im.shape[1] - 1)
        vi = np.clip(np.round((H - Q[:, 2]) * k).astype(int), 0, im.shape[0] - 1)
        px = im[vi, ui]
        px = px[(px[:, 0] - px[:, 2] > 60)]
        if len(px) < 20:
            print('facecheck colour %-10s not seen in the side painting' % o.name)
            continue
        bad = off_(mc[None, :], px).mean()
        print(
            'facecheck colour %-10s %s vs painting %s: %.0f%% off  %s'
            % (
                o.name,
                [int(q) for q in mc],
                [int(q) for q in np.median(px, 0)],
                100 * bad,
                'ok' if bad <= share else '<- FAIL',
            )
        )
        if bad > share:
            fails.append('colour ' + o.name)
    print('facecheck: %s' % ('ok' if not fails else 'FAIL, ' + '; '.join(fails)))
    sys.exit(1 if fails else 0)
for view in ('front', 'side'):
    k, c = PJ[view][0], PJ[view][1]
    sgn = PJ[view][4] if len(PJ[view]) > 4 else 1
    im = np.asarray(Image.open(os.path.join(cd, view + '.png')).convert('RGBA')).astype(float)
    if view == 'front':
        u, dv = P[:, 0] * k + c, np.array([0, -1.0, 0])
    else:
        u, dv = P[:, 1] * k * sgn + c, np.array([1.0, 0, 0])
    v = (H - P[:, 2]) * k
    ui = np.clip(np.round(u).astype(int), 0, im.shape[1] - 1)
    vi = np.clip(np.round(v).astype(int), 0, im.shape[0] - 1)
    px = im[vi, ui]
    green = (px[:, 1] > px[:, 0] + 10) & (px[:, 1] > px[:, 2] + 10)
    use = (N @ dv > 0.8) & ~mod & (px[:, 3] > 200) & ~green & (P[:, 2] > 0.05)
    if occ_:
        for i_ in np.nonzero(use)[0]:
            use[i_] = occ_.ray_cast(Vector(P[i_] - dv * 0.002), Vector(-dv), 3.0)[0] is None
    for o in parts:
        Q_ = np.array([(o.matrix_world @ v.co)[:] for v in o.data.vertices])
        NQ_ = np.array([v.normal[:] for v in o.data.vertices])
        uq_ = Q_[:, 0] * k + c if view == 'front' else Q_[:, 1] * k * sgn + c
        vq_ = (H - Q_[:, 2]) * k
        f_ = NQ_ @ dv > 0.5
        if f_.sum() < 50:
            continue
        pc_ = np.median(
            im[
                np.clip(np.round(vq_[f_]).astype(int), 0, im.shape[0] - 1),
                np.clip(np.round(uq_[f_]).astype(int), 0, im.shape[1] - 1),
                :3,
            ],
            0,
        )
        use &= np.linalg.norm(px[:, :3] - pc_, axis=1) > 40
    if view == 'side':
        use &= P[:, 0] > 0
    dep = P[:, 1] if view == 'front' else -P[:, 0]
    cs_ = max(1, int(round(0.005 * k)))
    kc_ = (ui // cs_) * 100000 + (vi // cs_)
    _, inv_ = np.unique(kc_, return_inverse=True)
    md_ = np.full(inv_.max() + 1, np.inf)
    np.minimum.at(md_, inv_, dep)
    use &= dep <= md_[inv_] + 0.006
    bad = use & off_(col, px[:, :3])
    zs = np.arange(0.05, H, band)
    nbad = 0
    for z0 in zs:
        m = use & (P[:, 2] >= z0) & (P[:, 2] < z0 + band)
        if m.sum() < 30:
            continue
        sh = (bad & m).sum() / m.sum()
        if sh > share:
            art_c = np.median(px[bad & m, :3], 0).astype(int)
            mod_c = np.median(col[bad & m], 0).astype(int)
            wh_ = P[bad & m]
            ax_ = 1 if view == 'side' else 0
            print(
                'facecheck colour %-5s z %.2f-%.2f  %3.0f%% of %4d points off (%s %.2f to %.2f): painting %s, model %s  <- FAIL'
                % (
                    view,
                    z0,
                    z0 + band,
                    100 * sh,
                    m.sum(),
                    'xy'[ax_],
                    np.percentile(wh_[:, ax_], 10),
                    np.percentile(wh_[:, ax_], 90),
                    [int(q) for q in art_c],
                    [int(q) for q in mod_c],
                )
            )
            fails.append('colour %s z %.2f' % (view, z0))
            nbad += 1
    print('facecheck colour %-5s %d points against the painting, %d bands off' % (view, use.sum(), nbad))
print('facecheck: %s' % ('PASS' if not fails else 'FAIL, ' + '; '.join(fails)))
sys.exit(1 if fails else 0)
