import bpy
import sys
import os
import json
import math
import numpy as np
from mathutils import Vector, Matrix
from mathutils.bvhtree import BVHTree

argv = sys.argv[sys.argv.index('--') + 1 :]
src, specf, out = argv[0], argv[1], argv[2]


def flag(n, d=None):
    return argv[argv.index(n) + 1] if n in argv else d


os.makedirs(out, exist_ok=True)
bpy.ops.wm.open_mainfile(filepath=os.path.abspath(src))
spec = json.load(open(specf))
FS = spec.get('wings', {}).get('fold', {})
ao = [o for o in bpy.data.objects if o.type == 'ARMATURE'][0]
body = bpy.data.objects['body']
MW = ao.matrix_world
wings = [o for o in bpy.data.objects if o.type == 'MESH' and o.name.split('.')[0] in ('wing', 'feathers')]
if not wings:
    raise SystemExit('wingfold: no wing parts (wing.L, feathers.L ...) in %s' % src)
DROP, DROPP = float(FS.get('drop', 0.5)), float(FS.get('drop_primary', 0.3))
GAP = float(FS.get('gap', 0.006))
dg = bpy.context.evaluated_depsgraph_get()
cover = [
    o
    for o in bpy.data.objects
    if o.type == 'MESH'
    and o not in wings
    and o.visible_get()
    and not o.name.split('.')[0].replace('part_', '', 1).startswith(('bill', 'eye', 'foot', 'glasses', 'bow', 'wing'))
]
_vs, _fs = [], []
for o in cover:
    _e = o.evaluated_get(dg)
    _m = _e.to_mesh()
    b0 = len(_vs)
    _vs += [(_e.matrix_world @ v.co)[:] for v in _m.vertices]
    _fs += [tuple(b0 + i for i in p.vertices) for p in _m.polygons]
    _e.to_mesh_clear()
BPV = np.array(_vs)
BV = BVHTree.FromPolygons([Vector(p) for p in _vs], _fs)
Hh = BPV[:, 2].max()


def surface(sg, y, z):
    hit = BV.ray_cast(Vector((sg * 2.0, y, z)), Vector((-sg, 0, 0)))
    return (hit[0], hit[1]) if hit[0] is not None else None


panels = []
if FS.get('panel') == 'painted':
    for o in cover:
        for s_ in ('L', 'R'):
            par = ao.data.bones['upper_arm.' + s_].parent
            tgt = par.name if par else None
            if not tgt:
                continue
            names = [
                b.name
                for b in ao.data.bones
                if b.name.endswith('.' + s_)
                and (b.name.startswith(('upper_arm', 'forearm', 'hand', 'wing', 'finger', 'prim')))
            ]
            gs = [o.vertex_groups[n] for n in names if n in o.vertex_groups]
            if not gs:
                continue
            tg = o.vertex_groups.get(tgt) or o.vertex_groups.new(name=tgt)
            moved = 0
            for v in o.data.vertices:
                w_ = sum(g.weight for g in v.groups if o.vertex_groups[g.group] in gs)
                if w_ <= 0:
                    continue
                old_ = next((g.weight for g in v.groups if g.group == tg.index), 0.0)
                tg.add([v.index], min(1.0, old_ + w_), 'REPLACE')
                moved += 1
            for g in gs:
                o.vertex_groups.remove(g)
            if moved:
                print('wingfold: %s, %d points off the %s wing bones onto %s' % (o.name, moved, s_, tgt))


def add_slab_faces(B_, C_, F_, R_, shade):
    def face(vs, sh_):
        try:
            f = bm.faces.new(vs)
        except ValueError:
            return
        for lp in f.loops:
            c = shade(sh_)
            lp[col] = (base[0] * c, base[1] * c, base[2] * c, 1.0)

    for i in range(R_ - 1):
        for j in range(C_ - 1):
            for VV, rev in ((F_, False), (B_, True)):
                q = [VV[i, j], VV[i + 1, j], VV[i + 1, j + 1], VV[i, j + 1]]
                face(list(reversed(q)) if rev else q, (i, j))
    ring = (
        [(0, j) for j in range(C_)]
        + [(i, C_ - 1) for i in range(1, R_)]
        + [(R_ - 1, j) for j in range(C_ - 2, -1, -1)]
        + [(i, 0) for i in range(R_ - 2, 0, -1)]
    )
    for a0, b0 in zip(ring, ring[1:] + ring[:1]):
        face([F_[a0], F_[b0], B_[b0], B_[a0]], a0)


for side, sg in (('L', 1), ('R', -1)):
    pb = {nm: ao.pose.bones[nm + '.' + side] for nm in ('upper_arm', 'forearm', 'hand')}
    arm = [MW @ pb['upper_arm'].head, MW @ pb['forearm'].head, MW @ pb['hand'].head, MW @ pb['hand'].tail]
    A2 = [np.array([p.x, p.z]) for p in arm]
    seg = [np.linalg.norm(A2[k + 1] - A2[k]) for k in range(3)]
    LA = sum(seg)
    sh = arm[0]
    rows = BPV[(BPV[:, 2] > 0.3 * Hh) & (BPV[:, 2] < sh.z)]
    y0, y1 = sh.y - 0.02, rows[:, 1].max() - float(FS.get('short_of_tail', 0.06))
    yg = np.arange(y0 - 0.05, y1 + 0.1, 0.01)
    zg = []
    for y in yg:
        m = (
            (np.abs(BPV[:, 1] - y) < 0.02)
            & (np.abs(BPV[:, 0]) < 0.06)
            & (BPV[:, 2] < sh.z + 0.02)
            & (BPV[:, 2] > 0.3 * Hh)
        )
        zg.append(min(BPV[m, 2].max(), sh.z) if m.any() else np.nan)
    zg = np.array(zg)
    ok_ = ~np.isnan(zg)
    zg = np.interp(yg, yg[ok_], zg[ok_])
    zg = np.convolve(np.pad(zg, 4, mode='edge'), np.ones(9) / 9, 'valid')
    ztop = lambda y: float(np.interp(y, yg, zg)) - float(FS.get('below_back', 0.03))
    BW = np.array([(o.matrix_world @ v.co)[:] for o in wings if o.name == 'wing.' + side for v in o.data.vertices])
    span = max(np.abs(BW[:, 0] - sh.x).max(), np.abs(arm[3].x - sh.x))
    xb = np.arange(0, span + 0.011, 0.01)
    lz = []
    for xv in xb:
        m = np.abs(np.abs(BW[:, 0] - sh.x) - xv) < 0.01
        lz.append(BW[m, 2].max() if m.any() else np.nan)
    lz = np.array(lz)
    ok_ = ~np.isnan(lz)
    lz = np.interp(xb, xb[ok_], lz[ok_])
    lz = np.convolve(np.pad(lz, 3, mode='edge'), np.ones(7) / 7, 'valid')

    def place(px, pz, layer, t, drop):
        xo = abs(px - sh.x)
        sv = min(1.0, xo / span)
        c = max(0.0, float(np.interp(xo, xb, lz)) - pz)
        y = y0 + sv * (y1 - y0)
        z = ztop(y) - c * drop
        hit = surface(sg, y, z)
        if hit is None:
            yb = y
            while hit is None and yb > y0:
                yb -= 0.01
                hit = surface(sg, yb, z)
            if hit is None:
                return Vector((sg * 0.1, y, z))
            p, n = hit
            p = Vector((p.x * max(0.4, 1 - (y - yb) * 3), y, z))
            n = Vector((sg, 0, 0))
        else:
            p, n = hit
        return p + n * (GAP + layer + t)

    for o in [w for w in wings if w.name.endswith('.' + side)]:
        me = o.data
        if not me.shape_keys:
            o.shape_key_add(name='Basis')
        src_k = me.shape_keys.key_blocks.get('fold')
        P = np.array([(o.matrix_world @ (src_k.data[i].co if src_k else v.co))[:] for i, v in enumerate(me.vertices)])
        kb = src_k or o.shape_key_add(name='fold')
        feathers = o.name.startswith('feathers')
        per = int(o.get('feather_points', 0))
        prim = list(o.get('feather_primary', []))
        groups = {}
        for i, p in enumerate(P):
            key = ((i // per) if feathers and per else -1, round(p[0], 4), round(p[2], 4))
            groups.setdefault(key, []).append(i)
        mid = np.zeros(len(P))
        for _key, ix in groups.items():
            mid[ix] = P[ix, 1].mean()
        for i, p in enumerate(P):
            t = mid[i] - p[1]
            if feathers and per:
                f = i // per
                pr = f < len(prim) and prim[f]
                layer = (0.012 + 0.0012 * f) if pr else (0.003 + 0.0006 * f)
                drop = DROPP if pr else DROP
            else:
                layer, drop = 0.008, DROP
            w = place(p[0], p[2], layer, t, drop)
            kb.data[i].co = o.matrix_world.inverted() @ w
        print('wingfold: %s folded, %d points' % (o.name, len(P)))
    import bmesh

    y0 = y0 + float(FS.get('behind_shoulder', 0.03))
    Hp = float(FS.get('panel_height', 0.17)) * Hh
    yE = y1 + float(FS.get('past_tail', 0.08))
    PG = float(FS.get('panel_gap', 0.008))

    def vmax(u):
        return (
            0.32 + 0.68 * math.sin(math.pi / 2 * u / 0.35)
            if u < 0.35
            else max(0.0, math.cos(math.pi / 2 * (u - 0.35) / 0.65)) ** 0.8
        )

    last = {}

    def onside(u, v, lift):
        y = y0 + u * (yE - y0)
        z = min(ztop(min(y, y1)), sh.z - float(FS.get('below_shoulder', 0.06))) - v * Hp
        if y > y1:
            z = ztop(y1) - v * Hp + (y - y1) * 0.35
        hit = surface(sg, y, z) if y <= y1 else None
        if hit is None:
            hb = None
            yb = min(y, y1)
            while hb is None and yb > y0:
                hb = surface(sg, yb, z)
                yb -= 0.01
            if hb is None:
                return Vector((sg * 0.08, y, z)), Vector((sg, 0, 0))
            p0, n0 = hb
            k_ = max(0.35, 1 - max(0.0, y - yb) * 2.5)
            return Vector((p0.x * k_ + sg * (PG + lift), y, z)), Vector((sg, 0, 0))
        p0, n0 = hit
        return p0 + n0 * (PG + lift), n0

    bm = bmesh.new()
    col = bm.loops.layers.color.new('Col')
    WHITE = FS.get('panel_colour', 'body')
    if WHITE == 'body':
        px_ = []
        for mt in body.data.materials:
            for n in mt.node_tree.nodes if mt and mt.use_nodes else []:
                if n.type == 'TEX_IMAGE' and n.image and n.image.size[0]:
                    px_.append(np.array(n.image.pixels[:]).reshape(-1, n.image.channels)[:, :3] * 255)
        px_ = np.concatenate(px_) if px_ else np.zeros((0, 3))
        l_ = px_.mean(-1)
        ok_ = (px_.max(-1) - px_.min(-1)) < 40
        WHITE = list(px_[ok_ & (l_ > np.percentile(l_[ok_], 90))].mean(0)) if ok_.sum() > 100 else [236, 234, 230]
        print('wingfold: panel colour', [round(c) for c in WHITE])
    base = [c / 255.0 for c in WHITE]

    def slab(UV, shade, lift, th):
        R_, C_ = len(UV), len(UV[0])
        F_, B_ = {}, {}
        PP = np.zeros((R_, C_, 3))
        NN = np.zeros((R_, C_, 3))
        for i in range(R_):
            for j in range(C_):
                u, v = UV[i][j]
                p, n = onside(u, v, lift)
                PP[i, j] = p[:]
                NN[i, j] = n[:]
        for _ in range(int(FS.get('panel_smooth', 3))):
            Q = PP[..., 0].copy()
            Q[1:-1] = (PP[:-2, :, 0] + 2 * PP[1:-1, :, 0] + PP[2:, :, 0]) / 4
            Q[:, 1:-1] = (Q[:, :-2] + 2 * Q[:, 1:-1] + Q[:, 2:]) / 4
            PP[..., 0] = Q
            M = NN.copy()
            M[1:-1] = (NN[:-2] + 2 * NN[1:-1] + NN[2:]) / 4
            NN = M / np.linalg.norm(M, axis=-1, keepdims=True)
        for i in range(R_):
            for j in range(C_):
                p = Vector(PP[i, j])
                n = Vector(NN[i, j])
                loc, nor, _, _ = BV.find_nearest(p)
                if loc is not None and (p - loc).dot(nor) < PG + lift * 0.5:
                    p = loc + nor * (PG + lift)
                F_[i, j] = bm.verts.new(p + n * th)
                B_[i, j] = bm.verts.new(p)

        add_slab_faces(B_, C_, F_, R_, shade)

    PAINTED = FS.get('panel') == 'painted'
    if PAINTED:
        from PIL import Image as _Im
        from PIL import ImageDraw as _Dr

        cdir = flag('--carve')
        PJ = json.load(open(os.path.join(cdir, 'proj.json')))
        ks_, cs_ = PJ['side'][0], PJ['side'][1]
        H_ = PJ['H']
        SI = np.asarray(_Im.open(os.path.join(cdir, 'side.png')).convert('RGB')).astype(float) / 255
        OL = np.array(FS['outline'], float)
        OLm = np.c_[(OL[:, 0] - cs_) / ks_, H_ - OL[:, 1] / ks_]
        st_ = float(FS.get('panel_step', 0.008))
        LIFT = float(FS.get('panel_lift', 0.014))
        TH = float(FS.get('panel_thick', 0.005))
        ys_ = np.arange(OLm[:, 0].min(), OLm[:, 0].max() + st_, st_)
        zs_ = np.arange(OLm[:, 1].min(), OLm[:, 1].max() + st_, st_)
        GY, GZ = np.meshgrid(ys_, zs_, indexing='ij')
        _m = _Im.new('L', (len(zs_), len(ys_)), 0)
        _Dr.Draw(_m).polygon([((z - zs_[0]) / st_, (y - ys_[0]) / st_) for y, z in OLm], fill=1)
        inside_ = np.asarray(_m) > 0
        from scipy import ndimage as _nd

        edge_ = _nd.distance_transform_edt(inside_) * st_
        ring_ = _nd.binary_dilation(inside_) & ~inside_
        SA, SB = OLm, np.roll(OLm, -1, axis=0)

        def snap(y, z):
            p_ = np.array([y, z])
            d_ = SB - SA
            t_ = np.clip(((p_ - SA) * d_).sum(1) / np.maximum((d_ * d_).sum(1), 1e-12), 0, 1)
            c_ = SA + d_ * t_[:, None]
            k_ = np.argmin(((c_ - p_) ** 2).sum(1))
            return c_[k_]

        V_ = {}
        MS_ = float(FS.get('panel_min_side', 0.35))
        for i in range(GY.shape[0]):
            for j in range(GY.shape[1]):
                if not (inside_[i, j] or ring_[i, j]):
                    continue
                if ring_[i, j]:
                    GY[i, j], GZ[i, j] = snap(GY[i, j], GZ[i, j])
                hit = surface(sg, GY[i, j], GZ[i, j])
                if hit is None:
                    continue
                p0, n0 = hit
                if abs(n0.x) < MS_:
                    continue
                f_ = min(1.0, edge_[i, j] / 0.035)
                f_ = f_ * f_ * (3 - 2 * f_)
                o_ = p0 + n0 * (PG + LIFT * f_ + 0.001)
                q_ = p0 + n0 * (PG + max(0.0, LIFT * f_ - TH))
                px_, py_ = int(round(GY[i, j] * ks_ + cs_)), int(round((H_ - GZ[i, j]) * ks_))
                c_ = SI[
                    min(max(py_, 0), SI.shape[0] - 1), min(max(px_, 0), SI.shape[1] - 1)
                ]
                uv_ = ((GY[i, j] * ks_ + cs_) / SI.shape[1], 1.0 - (H_ - GZ[i, j]) * ks_ / SI.shape[0])
                V_[i, j] = (bm.verts.new(o_), bm.verts.new(q_), c_, uv_)
        uvl = bm.loops.layers.uv.new('UVMap')

        def pface(ks):
            try:
                f = bm.faces.new([V_[k][0 if ks is q_f else 1] for k in ks])
            except ValueError:
                return
            for lp, k in zip(f.loops, ks):
                c_ = V_[k][2]
                lp[col] = (c_[0], c_[1], c_[2], 1.0)
                lp[uvl].uv = V_[k][3]

        for i, j in list(V_.keys()):
            if (i + 1, j) in V_ and (i, j + 1) in V_ and (i + 1, j + 1) in V_:
                q_f = [(i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1)]
                pface(q_f)
                pface(list(reversed(q_f)))
        print('wingfold: painted panel %s, %d points from the side painting' % (side, 2 * len(V_)))
    NR = 0 if PAINTED else int(FS.get('rows', 4))
    for r in range(NR - 1, -1, -1):
        nf = 8 + 3 * (NR - 1 - r)
        NU, NV = nf * 8 + 1, 7
        tip = 0.035 * (1.2 - 0.1 * (NR - 1 - r)) / Hp
        UV = []
        for i in range(NU):
            u = i / (NU - 1) * (y1 - y0) / (yE - y0)
            su = (u * (yE - y0) / (y1 - y0) * nf) % 1.0
            bump = math.sqrt(max(0.0, 1 - (2 * su - 1) ** 2))
            vb = vmax(u * (yE - y0) / (y1 - y0)) * (r + 1) / NR + tip * bump
            uu = u * (yE - y0) / (y1 - y0)
            vs = 0.3 * max(0.0, 1 - uu / 0.1) ** 2
            UV.append([(u, vs + (vb - vs) * j / (NV - 1)) for j in range(NV)])

        def shade(ij, UV=UV, NV=NV):
            return 1.0 - 0.1 * (ij[1] / (NV - 2)) ** 3

        slab(UV, shade, 0.004 * (NR - r), 0.004)
    NP = 0 if PAINTED else int(FS.get('primaries', 7))
    for k in range(NP):
        u0 = 0.48 + 0.02 * k
        v0 = 0.32 - 0.03 * k
        NU = 24
        W_ = 0.045 / Hp
        UV = []
        for i in range(NU):
            t = i / (NU - 1)
            u = u0 + t * (1.0 - u0) * (0.97 - 0.02 * k)
            vc = v0 * (1 - 0.6 * t)
            hw = W_ * (1.0 if t < 0.75 else max(0.12, math.sqrt(max(0.0, 1 - ((t - 0.75) / 0.25) ** 2))))
            UV.append([(u, vc - hw), (u, vc), (u, vc + hw)])
        slab(UV, lambda ij: 0.97 - 0.12 * (ij[0] / 23) ** 2, 0.020 + 0.003 * k, 0.003)
    me = bpy.data.meshes.new('wingfold.' + side)
    bm.normal_update()
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.to_mesh(me)
    bm.free()
    pn = bpy.data.objects.new('wingfold.' + side, me)
    bpy.context.scene.collection.objects.link(pn)
    me.polygons.foreach_set('use_smooth', [True] * len(me.polygons))
    mt = bpy.data.materials.new('wingfold')
    mt.use_nodes = True
    nt = mt.node_tree
    bsdf = nt.nodes['Principled BSDF']
    ca = nt.nodes.new('ShaderNodeVertexColor')
    ca.layer_name = 'Col'
    nt.links.new(ca.outputs['Color'], bsdf.inputs['Base Color'])
    bsdf.inputs[
        'Roughness'
    ].default_value = 0.6
    if PAINTED:
        _bm = next(
            (m for o in cover if o.name.split('.')[0] == 'body' for m in o.data.materials if m and m.use_nodes), None
        )
        _bp = next((n for n in _bm.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None) if _bm else None
        _es = float(FS.get('panel_emit', _bp.inputs['Emission Strength'].default_value if _bp else 0.0))
        tx = nt.nodes.new('ShaderNodeTexImage')
        tx.image = bpy.data.images.load(os.path.join(flag('--carve'), 'side.png'), check_existing=True)
        nt.links.new(tx.outputs['Color'], bsdf.inputs['Base Color'])
        if _es > 0:
            nt.links.new(tx.outputs['Color'], bsdf.inputs['Emission Color'])
            bsdf.inputs['Emission Strength'].default_value = _es
    me.materials.append(mt)
    from scipy.spatial import cKDTree

    owner = [(o, i) for o in cover for i in range(len(o.data.vertices))]
    kd = cKDTree(BPV)
    _, nn = kd.query(np.array([(pn.matrix_world @ v.co)[:] for v in me.vertices]))
    G = {}
    for vi, bi in enumerate(nn):
        o, i = owner[bi]
        for g in o.data.vertices[i].groups:
            nm_ = o.vertex_groups[g.group].name
            if g.weight > 1e-3:
                if nm_ not in G:
                    G[nm_] = pn.vertex_groups.new(name=nm_)
                G[nm_].add([vi], g.weight, 'REPLACE')
    pn.parent = ao
    md = pn.modifiers.new('Armature', 'ARMATURE')
    md.object = ao
    pn['own_weights'] = 1
    panels.append(pn)
    print('wingfold: wingfold.%s built, %d points' % (side, len(me.vertices)))
for o in wings:
    o.data.shape_keys.key_blocks['fold'].value = 1.0
dg.update()


def pts(o):
    e = o.evaluated_get(dg)
    m = e.to_mesh()
    P = np.array([(e.matrix_world @ v.co)[:] for v in m.vertices])
    e.to_mesh_clear()
    return P


W = np.vstack([pts(o) for o in panels])
SH = [np.array((MW @ ao.pose.bones['upper_arm.' + s].head)[:]) for s in ('L', 'R')]
n = k = 0
for p in W[::3]:
    if min(np.linalg.norm(p - q) for q in SH) < 0.06:
        continue
    loc, nor, i, dist = BV.find_nearest(Vector(p))
    n += 1
    k += loc is not None and (Vector(p) - loc).dot(nor) < -0.01
sh_ = k / max(n, 1)
band = BPV[(BPV[:, 2] > W[:, 2].min()) & (BPV[:, 2] < W[:, 2].max())]
stand = (np.abs(W[:, 0]).max() - np.abs(band[:, 0]).max()) / Hh
low = W[:, 2].min() / Hh
fails = []
if sh_ > float(FS.get('inside', 0.03)):
    fails.append('%.0f%% of the folded wing inside the body' % (100 * sh_))
if stand > float(FS.get('out_max', 0.06)):
    fails.append('a folded wing stands %.2f of the height out from the side' % stand)
if low < float(FS.get('low_min', 0.2)):
    fails.append('a folded wing comes down to %.2f of the height' % low)
print('wingfold: %.1f%% inside the body, stands out %.3f of the height, lowest at %.2f' % (100 * sh_, stand, low))
json.dump({'morph': 'fold', 'panel': 'wingfold'}, open(os.path.join(out, 'fold.json'), 'w'), indent=1)
for o in wings:
    o.data.shape_keys.key_blocks['fold'].value = 0.0
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(os.path.abspath(out), 'open.blend'), copy=True)
for o in wings:
    o.data.shape_keys.key_blocks['fold'].value = 1.0
for o in wings:
    bpy.data.objects.remove(o)
if flag('--bill-open') and 'jaw' in ao.pose.bones:
    bpy.context.view_layer.objects.active = ao
    bpy.ops.object.mode_set(mode='POSE')
    j = ao.pose.bones['jaw']
    j.rotation_mode = 'QUATERNION'
    hd = j.head.copy()
    R = Matrix.Rotation(math.radians(float(flag('--bill-open'))), 4, 'X')
    tip = j.tail - j.head
    sgn = 1 if (R.to_3x3() @ tip).z < tip.z else -1
    R = Matrix.Rotation(sgn * math.radians(float(flag('--bill-open'))), 4, 'X')
    j.matrix = Matrix.Translation(hd) @ R @ Matrix.Translation(-hd) @ j.matrix
    bpy.context.view_layer.update()
    j.keyframe_insert('rotation_quaternion', frame=1)
    bpy.ops.object.mode_set(mode='OBJECT')
sc = bpy.context.scene
sc.cycles.samples = int(flag('--samples', 16))
ao.hide_render = True
cam = sc.camera
for a in [int(v) for v in flag('--views', '0,90,150,180').split(',') if v.strip()]:
    t = math.radians(a)
    d = Vector((math.sin(t), -math.cos(t), 0.12))
    aim = Vector((0, 0, Hh * 0.52))
    cam.location = aim + d.normalized() * (Hh * 1.5)
    cam.rotation_euler = (aim - cam.location).to_track_quat('-Z', 'Y').to_euler()
    sc.render.filepath = os.path.join(os.path.abspath(out), 'fold-%03d.png' % a)
    bpy.ops.render.render(write_still=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(os.path.abspath(out), 'folded.blend'))
print('wingfold: %s' % ('ok' if not fails else 'FAIL, ' + '; '.join(fails)))
sys.exit(1 if fails else 0)
