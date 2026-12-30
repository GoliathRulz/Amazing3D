import sys
import os
import json
import math
import bpy
import bmesh
import numpy as np

argv = sys.argv[sys.argv.index('--') + 1 :]
mode = argv[0]


def flag(n, d=None):
    return argv[argv.index(n) + 1] if n in argv else d


bpy.ops.wm.open_mainfile(filepath=os.path.abspath(argv[1]))
spec = json.load(open(argv[2]))
B = spec.get('bill') or spec.get('snout')
body = bpy.data.objects['body']


WHITES = {}


def body_white(ob=None):
    """The body's own white: the mean of the light, unsaturated tenth of its painted pictures (display values, 0..255),
    or None when the body has no painted picture (the lightest tenth: the painting's shading is not the colour). Wings and folded panels are matched to it (L151)."""
    ob = ob or body
    if ob.name in WHITES:
        return WHITES[ob.name]
    px = []
    for mt in ob.data.materials:
        for n in mt.node_tree.nodes if mt and mt.use_nodes else []:
            if n.type == 'TEX_IMAGE' and n.image and n.image.size[0]:
                w, h = n.image.size
                px.append(np.array(n.image.pixels[:]).reshape(-1, n.image.channels)[:, :3] * 255)
    if not px:
        WHITES[ob.name] = None
        return None
    px = np.concatenate(px)
    l = px.mean(-1)
    ch = px.max(-1) - px.min(-1)
    ok = ch < 40
    if ok.sum() < 100:
        WHITES[ob.name] = None
        return None
    WHITES[ob.name] = px[ok & (l > np.percentile(l[ok], 90))].mean(0)
    return WHITES[ob.name]


def srgb(c):
    return [((v / 255) / 12.92 if v / 255 <= 0.04045 else ((v / 255 + 0.055) / 1.055) ** 2.4) for v in c] + [1]


def mat(name, rgb, rough=0.42, coat=0.25, bump=0.25):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bs = nt.nodes['Principled BSDF']
    bs.inputs['Base Color'].default_value = srgb(rgb)
    bs.inputs['Roughness'].default_value = rough
    bs.inputs['Coat Weight'].default_value = coat
    bs.inputs['Subsurface Weight'].default_value = 0.12
    bs.inputs['Subsurface Radius'].default_value = (0.6, 0.3, 0.15)
    tc = nt.nodes.new('ShaderNodeTexCoord')
    nz = nt.nodes.new('ShaderNodeTexNoise')
    nz.inputs['Scale'].default_value = 140
    nz.inputs['Detail'].default_value = 6
    nt.links.new(tc.outputs['Object'], nz.inputs['Vector'])
    bp = nt.nodes.new('ShaderNodeBump')
    bp.inputs['Strength'].default_value = bump
    bp.inputs['Distance'].default_value = 0.0006
    nt.links.new(nz.outputs['Fac'], bp.inputs['Height'])
    nt.links.new(bp.outputs['Normal'], bs.inputs['Normal'])
    mx = nt.nodes.new('ShaderNodeMix')
    mx.data_type = 'RGBA'
    mx.inputs['Factor'].default_value = 0.12
    mx.inputs['A'].default_value = srgb(rgb)
    mx.inputs['B'].default_value = srgb([max(0, v - 40) for v in rgb])
    gm = nt.nodes.new('ShaderNodeMath')
    gm.operation = 'MULTIPLY'
    gm.inputs[1].default_value = 0.45
    nt.links.new(nz.outputs['Fac'], gm.inputs[0])
    nt.links.new(gm.outputs[0], mx.inputs['Factor'])
    nt.links.new(mx.outputs[2], bs.inputs['Base Color'])
    m.name = 'painted_tex_' + name
    return m


if mode == 'bill':
    out = argv[3]
    carve = flag('--carve')
    T = np.array(B['top'], float)
    Bo = np.array(B['bottom'], float)
    W = np.array(B['w'], float)
    M = np.array(B.get('mouth', [[t[0], (t[1] + b[1]) / 2] for t, b in zip(B['top'], B['bottom'])]), float)
    it = lambda A_, y: float(
        np.interp(y, A_[np.argsort(A_[:, 0]), 0], A_[np.argsort(A_[:, 0]), 1])
    )
    tip, cut = float(B['tip']), float(B['cut'])
    rnd = float(B.get('round', 0.03))
    n = float(B.get('n', 2.4))
    gap = float(B.get('gape', 0.0008))
    tp = float(B.get('taper', 0.45))
    col = B.get('color')
    if not col and carve:
        from PIL import Image

        P = json.load(open(os.path.join(carve, 'proj.json')))
        ks, cs = P['side'][0], P['side'][1]
        H = P['H']
        im = np.asarray(Image.open(os.path.join(carve, 'side.png')).convert('RGB')).astype(int)
        pts = []
        for y in np.linspace(tip + 0.02, cut - 0.01, 12):
            zt_, zb_ = it(T, y), it(Bo, y)
            for z in np.linspace(zb_ + 0.3 * (zt_ - zb_), zt_ - 0.3 * (zt_ - zb_), 4):
                px, py = int(y * ks + cs), int((H - z) * ks)
                if 0 <= py < im.shape[0] and 0 <= px < im.shape[1]:
                    c_ = im[py, px]
                    if c_[0] - c_[2] > 100:
                        pts.append(c_)
        col = [int(v) for v in np.median(np.array(pts), axis=0)] if pts else [235, 130, 40]
    print('bird: bill colour', col)
    me = body.data
    P_ = np.zeros(len(me.vertices) * 3)
    me.vertices.foreach_get('co', P_)
    P_ = P_.reshape(-1, 3)
    yq = np.clip(P_[:, 1], tip, cut)
    ztq = np.array([it(T, y) for y in yq])
    zbq = np.array([it(Bo, y) for y in yq])
    hwq = np.array([it(W, y) for y in yq])
    sel = (P_[:, 1] < cut) & (P_[:, 2] > zbq - 0.015) & (P_[:, 2] < ztq + 0.01)
    zlo, zhi = float(Bo[:, 1].min()), float(T[:, 1].max())
    if sel.sum() < 2000:
        print('bird: no carved bill to cut (%d points in front of the face): the views had it taken out' % sel.sum())
        sel[:] = False
    if sel.any():
        bm = bmesh.new()
        bm.from_mesh(me)
        bm.verts.ensure_lookup_table()
        bmesh.ops.delete(bm, geom=[bm.verts[i] for i in np.nonzero(sel)[0]], context='VERTS')
        rim = [e_ for e_ in bm.edges if e_.is_boundary]
        made = bmesh.ops.holes_fill(bm, edges=rim, sides=0)['faces']
        cap = bmesh.ops.triangulate(bm, faces=made)['faces']
        sub = bmesh.ops.subdivide_edges(
            bm, edges=list({e_ for f_ in cap for e_ in f_.edges}), cuts=3, use_grid_fill=True
        )
        capv = {v for f_ in cap for v in f_.verts} | {g for g in sub['geom_inner'] if isinstance(g, bmesh.types.BMVert)}
        rimv = {v for e_ in rim if e_.is_valid for v in e_.verts}
        inner = [v for v in capv if v.is_valid and v not in rimv]
        for _ in range(40):
            bmesh.ops.smooth_vert(bm, verts=inner, factor=0.8, use_axis_x=True, use_axis_y=True, use_axis_z=True)
        for v in inner:
            v.co.y -= 0.01
        near = [v for v in bm.verts if v.co.y < cut + 0.03 and zlo - 0.03 < v.co.z < zhi + 0.03]
        for _ in range(int(B.get('blend', 6))):
            bmesh.ops.smooth_vert(bm, verts=near, factor=0.5, use_axis_x=True, use_axis_y=True, use_axis_z=True)
        rc = np.array([v.co[:] for v in rimv if v.is_valid])
        if len(rc):
            band_ = [v for v in bm.verts if np.min(np.linalg.norm(rc - np.array(v.co[:]), axis=1)) < 0.02]
            for _ in range(25):
                bmesh.ops.smooth_vert(bm, verts=band_, factor=0.5, use_axis_x=True, use_axis_y=True, use_axis_z=True)
        bm.to_mesh(me)
        bm.free()
        me.update()
        P_ = np.zeros(len(me.vertices) * 3)
        me.vertices.foreach_get('co', P_)
        P_ = P_.reshape(-1, 3)
        Hb = float(P_[:, 2].max())
        nk = P_[(P_[:, 2] > 0.69 * Hb) & (P_[:, 2] < 0.77 * Hb)]
        face = (P_[:, 1] < cut + 0.025) & (P_[:, 2] > zlo - 0.02) & (P_[:, 2] < zhi + 0.02)
        for nm in ('paint_at', 'rest'):
            if nm in me.attributes and len(nk):
                A_ = np.zeros(len(me.vertices) * 3)
                me.attributes[nm].data.foreach_get('vector', A_)
                A_ = A_.reshape(-1, 3)
                if nm == 'paint_at':
                    A_[face] = [0.0, float(nk[:, 1].mean()), 0.73 * Hb]
                else:
                    A_[face] = P_[face]
                me.attributes[nm].data.foreach_set('vector', A_.ravel())
        print('bird: %d carved bill points cut away, the face closed over %d' % (sel.sum(), len(inner)))
    D_ = B.get('chin')
    if D_:
        me = body.data
        P_ = np.zeros(len(me.vertices) * 3)
        me.vertices.foreach_get('co', P_)
        P_ = P_.reshape(-1, 3)
        z0, z1, hw_ = float(D_['z0']), float(D_['z1']), float(D_['hw'])
        moved = 0
        for xc in np.arange(-hw_, hw_ + 1e-6, 0.005):
            col_ = np.abs(P_[:, 0] - xc) < 0.004
            a_ = P_[col_ & (np.abs(P_[:, 2] - z1) < 0.004)]
            b_ = P_[col_ & (np.abs(P_[:, 2] - z0) < 0.004)]
            if not len(a_) or not len(b_):
                continue
            ya, yb = a_[:, 1].min(), b_[:, 1].min()
            sel_ = col_ & (P_[:, 2] > z0) & (P_[:, 2] < z1) & (P_[:, 1] < max(ya, yb) + 0.012)
            t_ = (P_[sel_, 2] - z0) / (z1 - z0)
            line = yb + (ya - yb) * t_
            wx = np.clip((hw_ - abs(xc)) / 0.03, 0, 1)
            P_[sel_, 1] = P_[sel_, 1] + (line - P_[sel_, 1]) * wx
            moved += int(sel_.sum())
        me.vertices.foreach_set('co', P_.ravel())
        me.update()
        yf = (
            float(P_[(P_[:, 2] > z0) & (P_[:, 2] < z1) & (np.abs(P_[:, 0]) < hw_), 1].min()) + 0.08
        )
        bm = bmesh.new()
        bm.from_mesh(me)
        bm.verts.ensure_lookup_table()
        vs = [v for v in bm.verts if z0 - 0.01 < v.co.z < z1 + 0.01 and abs(v.co.x) < hw_ + 0.02 and v.co.y < yf]
        for _ in range(6):
            bmesh.ops.smooth_vert(bm, verts=vs, factor=0.5, use_axis_x=True, use_axis_y=True, use_axis_z=True)
        bm.to_mesh(me)
        bm.free()
        me.update()
        print('bird: the face under the bill run straight over %d points' % moved)

    def loft(name, upper):
        bm = bmesh.new()
        NC = 28
        ys = np.linspace(cut + 0.05, tip, 46)
        rings = []
        for y in ys:
            yy = min(max(y, tip + rnd), cut)
            hw = it(W, yy)
            zt_, zb_, zm = it(T, yy), it(Bo, yy), it(M, yy)
            a, b = (zt_, zm + gap) if upper else (zm - gap, zb_)
            zc, hh = (a + b) / 2, max((a - b) / 2, 0.002)
            s = 1.0 if y <= cut + 0.015 else 1 - 0.45 * (y - cut - 0.015) / 0.035
            if y < tip + rnd:
                s = math.sqrt(max(0.0, 1 - ((tip + rnd - y) / rnd) ** 2))
            ring = []
            for j in range(NC):
                t = 2 * math.pi * j / NC
                c, sn = math.cos(t), math.sin(t)
                tw = 1 - (tp * (sn + 1) / 2 if upper else 0.15 * (1 - sn) / 2)
                x = hw * s * tw * np.sign(c) * abs(c) ** (2 / n)
                z = hh * s * np.sign(sn) * abs(sn) ** (2 / (n + 0.6 if upper else n))
                ring.append(bm.verts.new((x, y, zc + z)))
            rings.append(ring)
        for i in range(len(rings) - 1):
            for j in range(NC):
                bm.faces.new((rings[i][j], rings[i][(j + 1) % NC], rings[i + 1][(j + 1) % NC], rings[i + 1][j]))
        tv = bm.verts.new((0, tip, sum(v.co.z for v in rings[-1]) / NC))
        for j in range(NC):
            bm.faces.new((rings[-1][j], rings[-1][(j + 1) % NC], tv))
        bm.faces.new(list(reversed(rings[0])))
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        if upper and B.get('nostril'):
            ny, nzz = B['nostril']
            for v in bm.verts:
                for sx in (-1, 1):
                    d = (
                        math.hypot(
                            (v.co.x - sx * 0.35 * it(W, ny)) / 0.009, (v.co.y - ny) / 0.016, (v.co.z - nzz) / 0.01
                        )
                        if hasattr(math, 'hypot')
                        else 9
                    )
                    if d < 1:
                        v.co.z -= 0.003 * (1 - d) ** 2
        mm = bpy.data.meshes.new(name)
        bm.to_mesh(mm)
        bm.free()
        o = bpy.data.objects.new(name, mm)
        bpy.context.scene.collection.objects.link(o)
        mm.polygons.foreach_set('use_smooth', [True] * len(mm.polygons))
        mm.materials.append(mat(name, col if upper else [max(0, c - 12) for c in col]))
        o['bone'] = 'bill' if upper else 'jaw'
        sub = o.modifiers.new('sub', 'SUBSURF')
        sub.levels = 1
        sub.render_levels = 2
        return o

    def loft_path(name, path, prof, upper):
        """A mandible lofted along its own centre line (`path`, [[y, z], ...] root to tip, on the side painting) with
        rounded sections square to it, `prof` [[t, half width, half height], ...] by the share of its length t: a
        hooked bill (an owl's, a hawk's, a parrot's) curls down and back under itself, which a section per y cannot
        draw (a bird's beak came out a vertical lump with a flat plate under it, 2026-11-14, L272)."""
        Pp = np.array(path, float)
        seg_ = np.linalg.norm(np.diff(Pp, axis=0), axis=1)
        s_ = np.r_[0, np.cumsum(seg_)] / max(seg_.sum(), 1e-6)
        Pr = np.array(prof, float)
        NC = int(B.get('around', 24))
        NR = int(B.get('rings', 40))
        bm = bmesh.new()
        rings = []
        for k in range(NR + 1):
            t = k / NR
            y = float(np.interp(t, s_, Pp[:, 0]))
            z = float(np.interp(t, s_, Pp[:, 1]))
            t0, t1 = max(t - 0.02, 0), min(t + 0.02, 1)
            tg = np.array(
                [
                    np.interp(t1, s_, Pp[:, 0]) - np.interp(t0, s_, Pp[:, 0]),
                    np.interp(t1, s_, Pp[:, 1]) - np.interp(t0, s_, Pp[:, 1]),
                ]
            )
            tg /= max(np.linalg.norm(tg), 1e-9)
            nm_ = np.array([-tg[1], tg[0]])
            if nm_[1] < 0:
                nm_ = -nm_
            hw = float(np.interp(t, Pr[:, 0], Pr[:, 1]))
            hh = float(np.interp(t, Pr[:, 0], Pr[:, 2]))
            if t > 1 - 0.08:
                f_ = math.sqrt(max(0.0, 1 - ((t - 0.92) / 0.08) ** 2))
                hw *= max(f_, 0.15)
                hh *= max(f_, 0.15)
            ring = []
            for j in range(NC):
                a = 2 * math.pi * j / NC
                c, sn = math.cos(a), math.sin(a)
                tw = 1 - (tp * (sn + 1) / 2 if upper else 0.1)
                x = hw * tw * np.sign(c) * abs(c) ** (2 / n)
                h_ = hh * np.sign(sn) * abs(sn) ** (2 / n)
                ring.append(bm.verts.new((x, y + nm_[0] * h_, z + nm_[1] * h_)))
            rings.append(ring)
        for i in range(len(rings) - 1):
            for j in range(NC):
                bm.faces.new((rings[i][j], rings[i][(j + 1) % NC], rings[i + 1][(j + 1) % NC], rings[i + 1][j]))
        e_ = Pp[-1]
        tv = bm.verts.new((0, float(e_[0]), float(e_[1])))
        for j in range(NC):
            bm.faces.new((rings[-1][j], rings[-1][(j + 1) % NC], tv))
        bm.faces.new(list(reversed(rings[0])))
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        mm = bpy.data.meshes.new(name)
        bm.to_mesh(mm)
        bm.free()
        o = bpy.data.objects.new(name, mm)
        bpy.context.scene.collection.objects.link(o)
        mm.polygons.foreach_set('use_smooth', [True] * len(mm.polygons))
        mm.materials.append(mat(name, col if upper else [max(0, c - 12) for c in col]))
        o['bone'] = 'bill' if upper else 'jaw'
        if int(B.get('subsurf', 1)) > 0:
            sub = o.modifiers.new('sub', 'SUBSURF')
            sub.levels = int(B.get('subsurf', 1))
            sub.render_levels = 2
        return o

    if B.get('path'):
        up = loft_path('bill_upper', B['path'], B['profile'], True)
        lo = loft_path('bill_lower', B['lower_path'], B['lower_profile'], False) if B.get('lower_path') else None
    else:
        up, lo = loft('bill_upper', True), loft('bill_lower', False)
    print(
        'bird: bill %.0f mm long, %.0f mm wide at the face; mandibles on bill and jaw'
        % (1000 * (cut - tip), 2000 * it(W, cut))
    )
    E = B.get('eyes') or {}
    if carve and not E.get('off'):
        from PIL import Image
        from scipy import ndimage
        from mathutils import Vector

        P = json.load(open(os.path.join(carve, 'proj.json')))
        kf, cf = P['front'][0], P['front'][1]
        H = P['H']
        im = np.asarray(Image.open(os.path.join(carve, 'front.png')).convert('RGB')).astype(int)
        hd = im[: int(0.14 * im.shape[0])]
        lab, n_ = ndimage.label(hd.sum(2) < 200)
        found = []
        for i in range(1, n_ + 1):
            ys_, xs_ = np.nonzero(lab == i)
            if len(ys_) >= 30 and hd[ys_, xs_].sum(1).mean() < 110:
                found.append(((xs_.mean() - cf) / kf, H - ys_.mean() / kf, (np.ptp(xs_) + 1) / kf))
        L_ = [f for f in found if f[0] > 0]
        R_ = [f for f in found if f[0] < 0]
        if all(k in E for k in ('x', 'z', 'r')):
            L_ = R_ = [
                (E['x'], E['z'], E['r'])
            ]
        if L_ and R_:
            l, r_ = max(L_, key=lambda f: f[2]), max(R_, key=lambda f: f[2])
            ex, ez, er = (
                E.get('x', (l[0] - r_[0]) / 2),
                E.get('z', (l[1] + r_[1]) / 2),
                E.get('r', 0.8 * (l[2] + r_[2]) / 2),
            )
            me = body.data
            P_ = np.zeros(len(me.vertices) * 3)
            me.vertices.foreach_get('co', P_)
            P_ = P_.reshape(-1, 3)
            N_ = np.zeros(len(me.vertices) * 3)
            me.vertices.foreach_get('normal', N_)
            N_ = N_.reshape(-1, 3)
            iris = srgb(E.get('iris', [96, 52, 26]))
            eh = 128
            lat = (np.arange(eh)[::-1] + 0.5) / eh * 180 - 90
            z_ = np.sin(np.radians(lat))[:, None]
            ir = np.array(E.get('iris', [96, 52, 26]), float)
            rgb = np.where(
                z_ > float(E.get('pupil_at', 0.93)),
                np.array(E.get('pupil', [8, 6, 5.0]), float),
                np.where(
                    z_ > float(E.get('iris_at', 0.78)),
                    ir * (0.75 + 0.25 * (0.93 - z_) / 0.15),
                    np.array(E.get('white', [238, 236, 230.0]), float),
                ),
            )
            rgb = np.repeat(rgb[:, None, :] if rgb.ndim == 2 else rgb.reshape(eh, 1, 3), 16, axis=1)
            img = bpy.data.images.new('eye', 16, eh)
            img.pixels = np.dstack([rgb / 255, np.ones((eh, 16))])[::-1].ravel().tolist()
            img.pack()
            em = bpy.data.materials.new('eyes')
            em.use_nodes = True
            nt = em.node_tree
            bs = nt.nodes['Principled BSDF']
            bs.inputs['Roughness'].default_value = 0.08
            bs.inputs['Coat Weight'].default_value = 1.0
            tx = nt.nodes.new('ShaderNodeTexImage')
            tx.image = img
            nt.links.new(tx.outputs['Color'], bs.inputs['Base Color'])
            for sx, nm in ((1, 'eye.L'), (-1, 'eye.R')):
                near_ = np.nonzero((np.abs(P_[:, 0] - sx * ex) < 0.012) & (np.abs(P_[:, 2] - ez) < 0.012))[0]
                if not len(near_):
                    continue
                j = near_[np.argmin(P_[near_, 1])]
                nv = Vector(N_[j]).normalized()
                cen = Vector(P_[j]) - nv * float(E.get('sink', 0.4)) * er
                bm = bmesh.new()
                bm.loops.layers.uv.new('UVMap')
                bmesh.ops.create_uvsphere(bm, u_segments=32, v_segments=24, radius=er, calc_uvs=True)
                m2 = bpy.data.meshes.new(nm)
                bm.to_mesh(m2)
                bm.free()
                m2.polygons.foreach_set('use_smooth', [True] * len(m2.polygons))
                o = bpy.data.objects.new(nm, m2)
                bpy.context.scene.collection.objects.link(o)
                m2.materials.append(em)
                o.location = cen
                o.rotation_mode = 'QUATERNION'
                o.rotation_quaternion = Vector((0, 0, 1)).rotation_difference(nv)
                o['bone'] = 'head'
            print('bird: eyes %.0f mm across, %.0f mm out from the middle, %.2f m up' % (2000 * er, 1000 * ex, ez))
        else:
            print(
                'bird: no eyes found in the front view (dark spots above the bill): set "eyes" {"x", "z", "r"} in the spec'
            )
    bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(out))

elif mode == 'feet':
    out = argv[3]
    F = spec.get('feet', {})
    col = F.get('color') or (B or {}).get('color') or [238, 124, 40]
    me = body.data
    P_ = np.zeros(len(me.vertices) * 3)
    me.vertices.foreach_get('co', P_)
    P_ = P_.reshape(-1, 3)
    zc = float(F.get('cut', 0.06))
    built = []
    for side, sg in (('L', 1), ('R', -1)):
        sh_ = P_[(P_[:, 0] * sg > 0.01) & (P_[:, 2] > zc + 0.005) & (P_[:, 2] < zc + 0.03)]
        dk = P_[(P_[:, 0] * sg > 0.01) & (P_[:, 2] < 0.02)]
        if not len(sh_) or not len(dk):
            print('bird: no %s foot found' % side)
            continue
        c0 = np.array([(sh_[:, 0].min() + sh_[:, 0].max()) / 2, (sh_[:, 1].min() + sh_[:, 1].max()) / 2])
        rel = dk[:, :2] - c0
        far = rel[np.linalg.norm(rel, axis=1) > 0.05]
        d = far.mean(0)
        d /= np.linalg.norm(d)
        along = rel @ d
        L = float(np.percentile(along, 99)) * float(F.get('length', 0.95))
        ang = np.degrees(np.arctan2(rel @ np.array([-d[1], d[0]]), np.maximum(along, 1e-3)))[along > 0.4 * L]
        spread = float(np.clip(np.percentile(np.abs(ang), 90), 15, 35)) if len(ang) else 25.0
        built.append((side, sg, c0, d, L, spread))
    cut_ = P_[:, 2] < zc
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.verts.ensure_lookup_table()
    bmesh.ops.delete(bm, geom=[bm.verts[i] for i in np.nonzero(cut_)[0]], context='VERTS')
    rim = [e_ for e_ in bm.edges if e_.is_boundary]
    capf = bmesh.ops.holes_fill(bm, edges=rim, sides=0)['faces']
    bmesh.ops.triangulate(bm, faces=capf)
    bm.to_mesh(me)
    bm.free()
    me.update()
    fm = mat('feet', col, rough=0.55, coat=0.1, bump=0.4)
    for side, sg, c0, d, L, spread in built:
        bm = bmesh.new()
        n_ = np.array([-d[1], d[0]])
        heel = c0 - 0.005 * d
        tips = []
        for a in (-spread, 0.0, spread):
            r = math.radians(a)
            dd = d * math.cos(r) + n_ * math.sin(r)
            tips.append(heel + dd * L * (1.0 if a == 0 else 0.86))
        web = F.get('web', True)
        if not web:
            tips.append(heel - d * L * float(F.get('hind', 0.45)))
        NS = 10
        top, bot = [], []

        def wv(p2, z):
            return bm.verts.new((float(p2[0]), float(p2[1]), z))

        outline = []
        for i in range(2):
            a_, b_ = tips[i], tips[i + 1]
            for k in range(NS + (1 if i == 1 else 0)):
                t = k / NS
                p2 = a_ + (b_ - a_) * t
                p2 = p2 + (heel - p2) * 0.22 * math.sin(math.pi * t)
                outline.append(p2)
        if web:
            hv_t = wv(heel, zc + 0.008)
            hv_b = wv(heel, 0.004)
            ot = [wv(p2, 0.008) for p2 in outline]
            ob = [wv(p2, 0.002) for p2 in outline]
            for i in range(len(outline) - 1):
                bm.faces.new((hv_t, ot[i], ot[i + 1]))
                bm.faces.new((hv_b, ob[i + 1], ob[i]))
                bm.faces.new((ot[i], ob[i], ob[i + 1], ot[i + 1]))
            for e_ in ((hv_t, ot[0], ob[0], hv_b), (hv_t, hv_b, ob[-1], ot[-1])):
                bm.faces.new(e_)
        else:
            pr = float(F.get('pad', 0.022))
            bmesh.ops.create_uvsphere(
                bm,
                u_segments=16,
                v_segments=10,
                radius=pr,
                matrix=__import__('mathutils').Matrix.Translation((float(heel[0]), float(heel[1]), pr * 0.8))
                @ __import__('mathutils').Matrix.Diagonal((1, 1, max(1.0, (zc + 0.01) / (1.6 * pr)), 1)),
            )
        claws = []
        tr = float(F.get('toe', 0.011))
        for tp in tips:
            ring_n = 10
            rings = []
            for k in range(13):
                t = k / 12
                c_ = heel + (tp - heel) * t
                r_ = tr * (1 - 0.55 * t) + 0.012 * max(0.0, 1 - t / 0.25)
                zc_ = 0.009 + (zc - 0.004) * max(0.0, 1 - t / 0.3) ** 2
                if not web:
                    zc_ = (
                        max(r_ * 0.7, 0.004) + (zc - 0.004) * max(0.0, 1 - t / 0.3) ** 2
                    )
                ax = (tp - heel) / np.linalg.norm(tp - heel)
                sd = np.array([-ax[1], ax[0]])
                rings.append(
                    [
                        bm.verts.new(
                            (
                                float(c_[0] + sd[0] * r_ * math.cos(2 * math.pi * j / ring_n)),
                                float(c_[1] + sd[1] * r_ * math.cos(2 * math.pi * j / ring_n)),
                                zc_ + 0.7 * r_ * math.sin(2 * math.pi * j / ring_n),
                            )
                        )
                        for j in range(ring_n)
                    ]
                )
            for k in range(len(rings) - 1):
                for j in range(ring_n):
                    bm.faces.new(
                        (rings[k][j], rings[k][(j + 1) % ring_n], rings[k + 1][(j + 1) % ring_n], rings[k + 1][j])
                    )
            cv = bm.verts.new((float(tp[0] + ax[0] * 0.01), float(tp[1] + ax[1] * 0.01), 0.006))
            for j in range(ring_n):
                bm.faces.new((rings[-1][j], rings[-1][(j + 1) % ring_n], cv))
            bm.faces.new(list(reversed(rings[0])))
            if not web:
                claws.append((tp, ax, sd))
        cl = float(F.get('claw_len', 0.03))
        for tp, ax, sd in claws:
            cring = []
            base = tp - ax * 0.004
            for k in range(9):
                t = k / 8
                ang = t * 1.25
                r_ = 0.0065 * (1 - t) + 0.0006
                cen = base + ax * cl * 0.6 * math.sin(ang)
                z_ = 0.012 + cl * 0.6 * (math.cos(ang) - 1) * 0.9
                cring.append(
                    [
                        bm.verts.new(
                            (
                                float(cen[0] + sd[0] * r_ * math.cos(2 * math.pi * j / 8)),
                                float(cen[1] + sd[1] * r_ * math.cos(2 * math.pi * j / 8)),
                                max(0.0008, z_) + r_ * math.sin(2 * math.pi * j / 8),
                            )
                        )
                        for j in range(8)
                    ]
                )
            nf = []
            for k in range(len(cring) - 1):
                for j in range(8):
                    nf.append(
                        bm.faces.new((cring[k][j], cring[k][(j + 1) % 8], cring[k + 1][(j + 1) % 8], cring[k + 1][j]))
                    )
            nf.append(bm.faces.new(list(reversed(cring[0]))))
            nf.append(bm.faces.new(cring[-1]))
            for f_ in nf:
                f_.material_index = 1
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        mm = bpy.data.meshes.new('foot.' + side)
        bm.to_mesh(mm)
        bm.free()
        mm.polygons.foreach_set('use_smooth', [True] * len(mm.polygons))
        o = bpy.data.objects.new('foot.' + side, mm)
        bpy.context.scene.collection.objects.link(o)
        mm.materials.append(fm)
        if not web:
            mm.materials.append(mat('claw', F.get('claw', [62, 60, 66]), rough=0.3, coat=0.5, bump=0.1))
        o['bone'] = 'foot.' + side
        print(
            'bird: foot.%s %.0f mm long, toes spread %.0f degrees, pointing %.0f degrees out'
            % (side, 1000 * L, 2 * spread, sg * math.degrees(math.atan2(d[0], -d[1])))
        )
    print('bird: %d carved foot points cut away under %.0f mm' % (cut_.sum(), 1000 * zc))
    bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(out))

elif mode == 'wings':
    from PIL import Image
    from scipy import ndimage

    jfile, out = argv[3], argv[4]
    carve = flag('--carve')
    J = json.load(open(jfile))
    P = json.load(open(os.path.join(carve, 'proj.json')))
    H = P['H']
    WS = spec.get('wings', {})
    step = int(WS.get('step', 6))

    def crop(view):
        al_ = np.asarray(Image.open(view).convert('RGBA'))[..., 3] > 128
        lab, n_ = ndimage.label(al_)
        if n_ > 1:
            al_ = lab == 1 + int(np.argmax(ndimage.sum(al_, lab, range(1, n_ + 1))))
        ys_, xs_ = np.nonzero(al_)
        return xs_.min(), ys_.min()

    fx0, fy0 = crop(flag('--view-front'))
    bx0, by0 = crop(flag('--view-back'))
    kf, cf = P['front'][0], P['front'][1]
    kb, cb = P['back'][0], P['back'][1]
    wf = np.asarray(Image.open(flag('--wing-front')).convert('RGBA'))
    m = wf[..., 3] > 100
    m = ndimage.binary_opening(m, iterations=2)
    Hp, Wp = m.shape
    X = lambda px: (px - fx0 - cf) / kf
    Z = lambda py: H - (py - fy0) / kf
    imgs = {}
    for nm_, fl in (('front', '--wing-front'), ('back', '--wing-back')):
        a_ = np.array(Image.open(flag(fl)).convert('RGBA'))
        keep_ = a_[..., 3] > 200
        ii = ndimage.distance_transform_edt(~keep_, return_distances=False, return_indices=True)
        a_[..., :3] = a_[..., :3][ii[0], ii[1]]
        a_[..., 3] = 255
        wt_ = WS.get('white', 'body')
        tgt_ = (
            np.array(wt_, float) if isinstance(wt_, list) else (body_white() if wt_ == 'body' else None)
        )
        if tgt_ is not None:
            px_ = a_[..., :3][keep_].astype(float)
            l_ = px_.mean(-1)
            ch_ = px_.max(-1) - px_.min(-1)
            sel_ = (ch_ < 40) & (l_ > np.percentile(l_[ch_ < 40], 90))
            g3 = tgt_ / np.maximum(px_[sel_].mean(0), 1)
            a_[..., :3] = np.clip(a_[..., :3].astype(float) * g3, 0, 255).astype(np.uint8)
            print('bird: wing white x', g3.round(3))
            lf_ = float(WS.get('white_lift', 0.45))
            c_ = a_[..., :3].astype(float)
            grey_ = (c_.max(-1) - c_.min(-1)) < 40
            c_[grey_] += (tgt_ - c_[grey_]).clip(0) * lf_
            a_[..., :3] = np.clip(c_, 0, 255).astype(np.uint8)
        elif wt_ and not isinstance(wt_, list) and wt_ != 'body':
            lum_ = a_[..., :3][keep_].mean(-1)
            g_ = float(wt_) / max(np.percentile(lum_, 80), 1)
            if g_ > 1:
                a_[..., :3] = np.clip(a_[..., :3].astype(float) * g_, 0, 255).astype(np.uint8)
        tmp_ = os.path.abspath(out) + '.%s-wing.png' % nm_
        Image.fromarray(a_).save(tmp_)
        im_ = bpy.data.images.load(tmp_)
        im_.pack()
        imgs[nm_] = im_
        os.remove(tmp_)
    body_m = body.data
    Pb = np.zeros(len(body_m.vertices) * 3)
    body_m.vertices.foreach_get('co', Pb)
    Pb = Pb.reshape(-1, 3)

    def wmat(name, im_):
        mt = bpy.data.materials.new(name)
        mt.use_nodes = True
        nt = mt.node_tree
        bs = nt.nodes['Principled BSDF']
        tx = nt.nodes.new('ShaderNodeTexImage')
        tx.image = im_
        tx.interpolation = 'Cubic'
        nt.links.new(tx.outputs['Color'], bs.inputs['Base Color'])
        bs.inputs['Roughness'].default_value = 0.6
        bs.inputs['Sheen Weight'].default_value = 0.15
        return mt

    mf, mb = wmat('wing_front', imgs['front']), wmat('wing_back', imgs['back'])
    for side, sg in (('L', 1), ('R', -1)):
        ms = m & ((np.arange(Wp)[None, :] - fx0 - cf) * sg > 0)
        lab, n_ = ndimage.label(ms)
        if not n_:
            print('bird: no %s wing in the front view' % side)
            continue
        ms = lab == 1 + int(np.argmax(ndimage.sum(ms, lab, range(1, n_ + 1))))
        ys, xs = np.nonzero(ms)
        inner = xs[np.argmin(np.abs(X(xs)))]
        rootc = ys[np.abs(xs - inner) < 4]
        sh = np.array([X(inner), 0.0, Z(rootc.min() + 0.3 * (rootc.max() - rootc.min()))])
        bz = Pb[np.abs(Pb[:, 2] - sh[2]) < 0.02]
        sh[1] = float((bz[:, 1].min() + bz[:, 1].max()) / 2) if len(bz) else 0.0
        sh[0] = sg * max(abs(sh[0]) - 0.03, 0.04)
        d2 = (X(xs) - sh[0]) ** 2 + (Z(ys) - sh[2]) ** 2
        ti = int(np.argmax(d2))
        tip = np.array([X(xs[ti]), 0.0, Z(ys[ti])])
        span = float(np.sqrt(d2.max()))
        r0_, r1_ = int(rootc.min()), int(rootc.max())
        dx_ = int(0.04 * kf)
        for r in range(r0_, r1_ + 1):
            row_ = np.nonzero(ms[r])[0]
            if len(row_):
                e_ = row_.min() if sg > 0 else row_.max()
                ms[r, (e_ - dx_ if sg > 0 else e_) : (e_ if sg > 0 else e_ + dx_) + 1] = True
        ys, xs = np.nonzero(ms)

        def lead(xm):
            px = int(round(xm * kf + fx0 + cf))
            col = np.nonzero(ms[:, max(0, min(Wp - 1, px))])[0]
            return Z(col.min()) - 0.02 if len(col) else sh[2]

        ex = sh[0] + 0.36 * (tip[0] - sh[0])
        wx = sh[0] + 0.68 * (tip[0] - sh[0])
        sweep = float(WS.get('sweep', 0.10))
        Yof = lambda x: sh[1] + sweep * min(1.0, abs(x - sh[0]) / max(span, 0.1))
        el = np.array([ex, Yof(ex), lead(ex)])
        wr = np.array([wx, Yof(wx), lead(wx)])
        tp_ = np.array([tip[0], Yof(tip[0]), tip[2]])
        J['upper_arm.' + side] = [[round(float(v), 3) for v in sh], [round(float(v), 3) for v in el]]
        J['forearm.' + side] = [J['upper_arm.' + side][1], [round(float(v), 3) for v in wr]]
        J['hand.' + side] = [J['forearm.' + side][1], [round(float(v), 3) for v in tp_]]
        cam_ = float(WS.get('camber', 0.07))
        cov = float(WS.get('coverts', 0.5))
        Ysurf = lambda x, z: Yof(x) + cam_ * np.clip((lead(x) + 0.02 - z) / 0.3, 0, 1) ** 1.5
        gy, gx = np.mgrid[ys.min() : ys.max() + 1 : step, xs.min() : xs.max() + 1 : step]
        colb = {c: np.nonzero(ms[:, c])[0] for c in np.unique(gx)}
        frac = np.zeros(gy.shape)
        for (r, c), _ in np.ndenumerate(gy):
            cc = colb[gx[r, c]]
            if len(cc):
                frac[r, c] = (gy[r, c] - cc.min()) / max(cc.max() - cc.min(), 1)
        tg = np.clip(np.abs(X(gx) - sh[0]) / max(span, 0.1), 0, 1)
        inside = ms[gy, gx] & ((frac < cov) | (tg < 0.08)) if cov < 1 else ms[gy, gx]
        lab2, n2 = ndimage.label(inside)
        if n2 > 1:
            inside = lab2 == 1 + int(np.argmax(ndimage.sum(inside, lab2, range(1, n2 + 1))))
        idx = -np.ones(gy.shape, int)
        idx[inside] = np.arange(inside.sum())
        px_, py_ = gx[inside], gy[inside]
        x_ = X(px_)
        z_ = Z(py_)
        fr_ = frac[inside]
        t_ = np.clip(np.abs(x_ - sh[0]) / max(span, 0.1), 0, 1)
        th = float(WS.get('thick', 0.05)) * (1 - 0.6 * t_) * np.sqrt(np.clip(1 - fr_ / max(cov, 0.05), 0.08, 1)) + 0.004
        yf = np.array([Ysurf(x, z) for x, z in zip(x_, z_)]) - th / 2
        yb = yf + th
        bm = bmesh.new()
        uvl = bm.loops.layers.uv.new('UVMap')
        VF = [bm.verts.new((float(a), float(b), float(c))) for a, b, c in zip(x_, yf, z_)]
        VB = [bm.verts.new((float(a), float(b), float(c))) for a, b, c in zip(x_, yb, z_)]
        uvf = lambda i: (px_[i] / Wp, 1 - py_[i] / Hp)
        uvb = lambda i: ((bx0 + cb - x_[i] * kb) / Wp, 1 - (py_[i] - fy0 + by0) / Hp)
        R_, C_ = idx.shape
        for r in range(R_ - 1):
            for c in range(C_ - 1):
                q = [idx[r, c], idx[r, c + 1], idx[r + 1, c + 1], idx[r + 1, c]]
                if min(q) < 0:
                    continue
                f1 = bm.faces.new([VF[i] for i in q])
                f1.material_index = 0
                for lp, i in zip(f1.loops, q):
                    lp[uvl].uv = uvf(i)
                f2 = bm.faces.new([VB[i] for i in reversed(q)])
                f2.material_index = 1
                for lp, i in zip(f2.loops, reversed(q)):
                    lp[uvl].uv = uvb(i)
        bm.verts.ensure_lookup_table()
        fi = {v: i for i, v in enumerate(VF)}
        rim = [e_ for e_ in bm.edges if e_.is_boundary and e_.verts[0] in fi and e_.verts[1] in fi]
        for e_ in rim:
            a_, b_ = fi[e_.verts[0]], fi[e_.verts[1]]
            f3 = bm.faces.new([VF[a_], VF[b_], VB[b_], VB[a_]])
            f3.material_index = 0
            for lp, i in zip(f3.loops, (a_, b_, b_, a_)):
                lp[uvl].uv = uvf(i)
        nb = {}
        for e_ in rim:
            a_, b_ = fi[e_.verts[0]], fi[e_.verts[1]]
            nb.setdefault(a_, []).append(b_)
            nb.setdefault(b_, []).append(a_)
        for _ in range(int(WS.get('rim_smooth', 12))):
            new_ = {}
            for i, js in nb.items():
                if len(js) != 2 or abs(VF[i].co.x - sh[0]) < 0.05:
                    continue
                new_[i] = (
                    0.5 * VF[i].co.x + 0.25 * (VF[js[0]].co.x + VF[js[1]].co.x),
                    0.5 * VF[i].co.z + 0.25 * (VF[js[0]].co.z + VF[js[1]].co.z),
                )
            for i, (x1, z1) in new_.items():
                for V_ in (VF[i], VB[i]):
                    V_.co.x, V_.co.z = x1, z1
        loose = [v for v in bm.verts if not v.link_faces]
        bmesh.ops.delete(bm, geom=loose, context='VERTS')
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        mw_ = bpy.data.meshes.new('wing.' + side)
        bm.to_mesh(mw_)
        bm.free()
        o = bpy.data.objects.new('wing.' + side, mw_)
        bpy.context.scene.collection.objects.link(o)
        mw_.materials.append(mf)
        mw_.materials.append(mb)
        mw_.polygons.foreach_set('use_smooth', [True] * len(mw_.polygons))
        for _ in range(2):
            sm = o.modifiers.new('sm', 'SMOOTH')
            sm.factor = 0.5
            sm.iterations = 3
        segs = [
            (nm_, np.array(J[nm_ + '.' + side][0]), np.array(J[nm_ + '.' + side][1]))
            for nm_ in ('upper_arm', 'forearm', 'hand')
        ]
        cuts = [abs(el[0] - sh[0]), abs(wr[0] - sh[0])]

        def wts(s_):
            w = np.array(
                [1.0 if s_ < cuts[0] else 0.0, 1.0 if cuts[0] <= s_ < cuts[1] else 0.0, 1.0 if s_ >= cuts[1] else 0.0]
            )
            for k_, c_ in enumerate(cuts):
                f_ = np.clip((s_ - c_ + 0.03) / 0.06, 0, 1)
                if 0 < f_ < 1:
                    w[:] = 0
                    w[k_] = 1 - f_
                    w[k_ + 1] = f_
            return w

        def weigh(ob, sfor):
            G = {nm_: ob.vertex_groups.new(name=nm_ + '.' + side) for nm_, _, _ in segs}
            gch = ob.vertex_groups.new(name='chest')
            for v in ob.data.vertices:
                s_ = sfor(v)
                w = wts(s_)
                for (nm_, _, _), wi in zip(segs, w):
                    if wi > 1e-3:
                        G[nm_].add([v.index], float(wi), 'REPLACE')
                if s_ < 0.04:
                    gch.add([v.index], float(1 - s_ / 0.04) * 0.5, 'REPLACE')
            ob['own_weights'] = 1

        weigh(o, lambda v: abs(v.co.x - sh[0]))
        FS = WS.get('feathers', {})
        if FS is not False:
            arm = [np.array([q[0], q[2]]) for q in (sh, el, wr, tp_)]
            segl = [np.linalg.norm(arm[k + 1] - arm[k]) for k in range(3)]
            LA = sum(segl)

            def along(u):
                d_ = u * LA
                for k in range(3):
                    if d_ <= segl[k] or k == 2:
                        a_ = (arm[k + 1] - arm[k]) / max(segl[k], 1e-6)
                        return arm[k] + a_ * min(d_, segl[k]), a_
                    d_ -= segl[k]

            topx = lambda x: x * kf + fx0 + cf
            topy = lambda z: fy0 + (H - z) * kf

            def inmask(x, z):
                c, r = int(round(topx(x))), int(round(topy(z)))
                return 0 <= r < Hp and 0 <= c < Wp and ms[r, c]

            ns, npr = int(FS.get('secondaries', 10)), int(FS.get('primaries', 9))
            plan = [(0.10 + 0.50 * k / max(ns - 1, 1), 8 + 22 * k / max(ns - 1, 1), 0, k) for k in range(ns)]
            plan += [(0.62 + 0.30 * k / max(npr - 1, 1), 32 + 52 * k / max(npr - 1, 1), 1, ns + k) for k in range(npr)]
            Ws = float(FS.get('width', 1.0)) * 0.5 * LA / max(ns, 1)
            bm2 = bmesh.new()
            uv2 = bm2.loops.layers.uv.new('UVMap')
            roots = []
            folds = []
            prims_ = []
            NT, NS = 12, 5
            for u, ang, prim, k in plan:
                c0, a_ = along(u)
                p_ = np.array([a_[1], -a_[0]])
                if p_[1] > 0:
                    p_ = -p_
                th_ = np.radians(ang)
                d_ = np.cos(th_) * p_ + np.sin(th_) * a_
                n_ = np.array([-d_[1], d_[0]])
                if np.dot(n_, a_) < 0:
                    n_ = -n_
                r0 = c0 + p_ * 0.025
                L, miss, st = 0.0, 0, 0.5 / kf
                while miss < int(0.02 * kf) and L < 1.5 * span:
                    L += st
                    q = r0 + d_ * L
                    miss = 0 if inmask(q[0], q[1]) else miss + 1
                L = L - miss * st + 0.012
                if L < 0.04:
                    continue
                W = Ws * (0.8 if prim else 1.0)
                FV, BV = {}, {}
                for i in range(NT + 1):
                    t = i / NT
                    hw = (
                        W * (0.6 + 0.4 * min(t / 0.3, 1))
                        if t < 0.72
                        else W * max(np.sqrt(max(0.0, 1 - ((t - 0.72) / 0.28) ** 2)), 0.08)
                    )
                    for j in range(NS):
                        sv = -1 + 2 * j / (NS - 1)
                        w_ = hw * (0.55 if (prim and sv > 0) else 1.0)
                        q = r0 + d_ * L * t + n_ * sv * w_
                        yc = (
                            float(Ysurf(q[0], q[1]))
                            + 0.0035 * k
                            + float(FS.get('curl', 0.04)) * t * t
                            - 0.006 * (1 - sv * sv)
                        )
                        thk = (0.006 * (1 - 0.6 * t)) * (1 - 0.75 * sv * sv) + 0.0012
                        FV[i, j] = bm2.verts.new((float(q[0]), yc - thk / 2, float(q[1])))
                        BV[i, j] = bm2.verts.new((float(q[0]), yc + thk / 2, float(q[1])))
                uvF = lambda v: (topx(v.co.x) / Wp, 1 - topy(v.co.z) / Hp)
                uvB = lambda v: ((bx0 + cb - v.co.x * kb) / Wp, 1 - (topy(v.co.z) - fy0 + by0) / Hp)

                def face(vs, mi, uvf_):
                    f = bm2.faces.new(vs)
                    f.material_index = mi
                    for lp in f.loops:
                        lp[uv2].uv = uvf_(lp.vert)

                for i in range(NT):
                    for j in range(NS - 1):
                        face([FV[i, j], FV[i, j + 1], FV[i + 1, j + 1], FV[i + 1, j]], 0, uvF)
                        face([BV[i + 1, j], BV[i + 1, j + 1], BV[i, j + 1], BV[i, j]], 1, uvB)
                ring = (
                    [(0, j) for j in range(NS)]
                    + [(i, NS - 1) for i in range(1, NT + 1)]
                    + [(NT, j) for j in range(NS - 2, -1, -1)]
                    + [(i, 0) for i in range(NT - 1, 0, -1)]
                )
                for a0, b0 in zip(ring, ring[1:] + ring[:1]):
                    face([FV[a0], BV[a0], BV[b0], FV[b0]], 0, uvF)
                roots.append(abs(r0[0] - sh[0]))
                prims_.append(int(prim))
                tg = (a_ * 0.6 + p_ * 0.8) if not prim else (a_ * 1.0 + p_ * 0.2)
                tg = tg / np.linalg.norm(tg)
                folds.append((r0, float(np.arctan2(tg[1], tg[0]) - np.arctan2(d_[1], d_[0])), 0.003 * k))
            bmesh.ops.recalc_face_normals(bm2, faces=bm2.faces[:])
            mf2 = bpy.data.meshes.new('feathers.' + side)
            bm2.to_mesh(mf2)
            bm2.free()
            of = bpy.data.objects.new('feathers.' + side, mf2)
            bpy.context.scene.collection.objects.link(of)
            mf2.materials.append(mf)
            mf2.materials.append(mb)
            mf2.polygons.foreach_set('use_smooth', [True] * len(mf2.polygons))
            per = 2 * (NT + 1) * NS
            of['feather_points'] = per
            of['feather_primary'] = prims_
            of.shape_key_add(name='Basis')
            kf_ = of.shape_key_add(name='fold')
            for v in mf2.vertices:
                r0, ang, dy = folds[v.index // per]
                ang = (ang + np.pi) % (2 * np.pi) - np.pi
                ox, oz = v.co.x - r0[0], v.co.z - r0[1]
                ca, sa = np.cos(ang), np.sin(ang)
                kf_.data[v.index].co = (r0[0] + ca * ox - sa * oz, v.co.y + dy, r0[1] + sa * ox + ca * oz)
            weigh(of, lambda v: roots[v.index // per])
            print('bird: feathers.%s %d flight feathers' % (side, len(roots)))
        print(
            'bird: wing.%s %d points, span %.2f m, shoulder at %.2f m, elbow %.2f, wrist %.2f out'
            % (side, len(mw_.vertices), span, sh[2], abs(el[0]), abs(wr[0]))
        )
    json.dump(J, open(jfile, 'w'), indent=1)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(out))
