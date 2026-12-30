import bpy
import bmesh
import bisect
import math
import os
from mathutils import Vector


SPEC_PATH = '.'


def outline_step(P, dr, du, r, reach, res, u):
    ins = P[r, u]
    step = 1 if ins else -1
    d = None
    for q in range(1, reach):
        uu, rr = int(u + du * q * step), int(r + dr * q * step)
        if not (0 <= uu < res and 0 <= rr < res):
            break
        if P[rr, uu] != ins:
            d = q * step
            break
    return d


def smooth_push(D, F, o, vs):
    nb = [[] for _ in vs]
    for e in o.data.edges:
        a_, b_ = e.vertices
        nb[a_].append(b_)
        nb[b_].append(a_)
    for _ in range(F.get('smooth', 4)):
        D = [
            (D[i] + sum((D[j] for j in nb[i]), Vector())) / (1 + len(nb[i])) if nb[i] else D[i] for i in range(len(vs))
        ]
    return D


def read_fit_mask(Image, np, vw):
    src = vw['src']
    for base in (os.path.dirname(os.path.abspath(SPEC_PATH)), os.getcwd()):
        if os.path.exists(os.path.join(base, src)):
            src = os.path.join(base, src)
            break
    vw['mask'] = np.asarray(Image.open(src).convert('RGBA'))[..., 3] > 128


def sample_outline(P, c, mpp, n, near, reach, res, right, samples, upv, w):
    u = int(c.x * res)
    r = int((1 - c.y) * res)
    if not (0 <= u < res and 0 <= r < res) or not near[r, u]:
        return
    du, dr = n.dot(right), -n.dot(upv)
    L = math.hypot(du, dr)
    if L < 1e-3:
        return
    du, dr = du / L, dr / L
    d = outline_step(P, dr, du, r, reach, res, u)
    if d is None:
        return
    samples.append((w, (right * du - upv * dr) * (d * mpp)))


def fit_pieces(sc):
    meshes = [o for o in sc.objects if o.type == 'MESH' and o.visible_get() and o.name != 'fitcam']
    pts = [o.matrix_world @ Vector(c) for o in meshes for c in o.bound_box]
    lo = Vector([min(p[i] for p in pts) for i in range(3)])
    hi = Vector([max(p[i] for p in pts) for i in range(3)])
    return meshes, lo, hi


def render_mask(Image, cam, ctr, height, np, sc, tmp, vd):
    cam.data.type = 'ORTHO'
    cam.data.ortho_scale = height * 1.1
    cam.data.clip_end = 50
    cam.location = ctr + vd * 6
    cam.rotation_euler = (-vd).to_track_quat('-Z', 'Y').to_euler()
    sc.render.filepath = tmp
    bpy.ops.render.render(write_still=True)
    return np.asarray(Image.open(tmp).convert('RGBA'))[..., 3] > 128


def lay_mask(np, pm, res, rows, k, top, at, middle):
    first, last = rows
    yy, xx = np.mgrid[0:res, 0:res]
    across = (xx - at) / k + middle
    sy = np.clip(((yy - first) / k + top).astype(int), 0, pm.shape[0] - 1)
    sx = np.clip(across.astype(int), 0, pm.shape[1] - 1)
    inside = (yy >= first - 2) & (yy <= last + 2)
    return pm[sy, sx] & inside & (across >= 0) & (across < pm.shape[1])


def push_piece(F, field, o):
    mw = o.matrix_world
    iw = mw.inverted()
    vs = o.data.vertices
    if len(vs) < F.get('rigid_below', 400):
        c = sum((mw @ v.co for v in vs), Vector()) / max(1, len(vs))
        dv = iw.to_3x3() @ field(c)
        for v in vs:
            v.co += dv
        return
    D = smooth_push([iw.to_3x3() @ field(mw @ v.co) for v in vs], F, o, vs)
    for v, dv in zip(vs, D):
        v.co += dv


def outline_samples(F, P, cam, meshes, np, res, rm, sc, vd, world_to_camera_view):
    edge = rm & ~(np.roll(rm, 1, 0) & np.roll(rm, -1, 0) & np.roll(rm, 1, 1) & np.roll(rm, -1, 1))
    near = edge.copy()
    for _ in range(2):
        near = near | np.roll(near, 1, 0) | np.roll(near, -1, 0) | np.roll(near, 1, 1) | np.roll(near, -1, 1)
    mpp = cam.data.ortho_scale / res
    reach = F.get('reach', 30)
    right = cam.matrix_world.to_3x3() @ Vector((1, 0, 0))
    upv = cam.matrix_world.to_3x3() @ Vector((0, 1, 0))
    samples = []
    for o in meshes:
        mw = o.matrix_world
        nm3 = mw.to_3x3().inverted().transposed()
        for v in o.data.vertices:
            w = mw @ v.co
            n = (nm3 @ v.normal).normalized()
            if abs(n.dot(vd)) > F.get('edgecos', 0.3):
                continue
            c = world_to_camera_view(sc, cam, w)
            sample_outline(P, c, mpp, n, near, reach, res, right, samples, upv, w)
    return samples


def push_field(F, KDTree, samples, vw):
    kd = KDTree(len(samples))
    for i, (w, _) in enumerate(samples):
        kd.insert(w, i)
    kd.balance()
    R = F.get('radius', 0.03)
    st = F.get('strength', 0.7)
    lim = vw.get('below', F.get('below'))

    def field(w):
        acc = Vector()
        tw = 0.0
        for _co, i, dist in kd.find_range(w, R):
            g = math.exp(-((dist / (R * 0.5)) ** 2))
            acc += samples[i][1] * g
            tw += g
        if tw <= 1e-6:
            return Vector()
        fade = 1.0 if lim is None else max(0.0, min(1.0, (lim - w.z) / 0.06 + 0.5))
        return acc / max(tw, 1.0) * st * fade

    return field


def fit_outline(F, Image, KDTree, cam, logs, np, res, sc, tmp, views, world_to_camera_view):
    npass = F.get('iters', 3) * len(views)
    for it in range(npass + len(views)):
        vw = views[it % len(views)]
        pm = vw['mask']
        t = math.radians(vw.get('turn', 0))
        vd = Vector((math.sin(t), -math.cos(t), 0))
        bpy.context.view_layer.update()
        meshes, lo, hi = fit_pieces(sc)
        rm = render_mask(Image, cam, (lo + hi) / 2, hi.z - lo.z, np, sc, tmp, vd)
        ys, xs = np.nonzero(rm)
        ry0, ry1, rx0, rx1 = ys.min(), ys.max(), xs.min(), xs.max()
        ys2, xs2 = np.nonzero(pm)
        py0, py1, px0, px1 = ys2.min(), ys2.max(), xs2.min(), xs2.max()
        k = (ry1 - ry0) / max(1, (py1 - py0))
        P = lay_mask(np, pm, res, (ry0, ry1), k, py0, (rx0 + rx1) / 2, (px0 + px1) / 2)
        iou = (P & rm).sum() / max(1, (P | rm).sum())
        logs.append('pass %d, view %s: outline overlap %.3f' % (it, vw.get('turn', 0), iou))
        if it >= npass:
            continue
        samples = outline_samples(F, P, cam, meshes, np, res, rm, sc, vd, world_to_camera_view)
        if not samples:
            continue
        field = push_field(F, KDTree, samples, vw)
        for o in meshes:
            push_piece(F, field, o)
        logs.append('  %d outline points pushed' % len(samples))


def compare_run(a, b, dy, i, mpp, right, side, sx, sy):
    if not a or not b:
        return
    wa, wb = a[1] - a[0] + 1, b[1] - b[0] + 1
    if wa < 4:
        return
    ratio = wb / wa
    if side:
        sy[i].append(ratio)
        shift = ((b[0] + b[1]) / 2 - (a[0] + a[1]) / 2) * mpp
        dy[i].append(shift * (right.y if abs(right.y) > 0.5 else 0))
    else:
        sx[i].append(ratio)


def run_finder():
    def run_at(row, c):
        """the run of filled pixels in `row` through column c (or the nearest filled column within 15 px)"""
        if not row[c]:
            near = [c + d for d in range(-15, 16) if 0 <= c + d < len(row) and row[c + d]]
            if not near:
                return None
            c = min(near, key=lambda x: abs(x - c))
        a = c
        while a > 0 and row[a - 1]:
            a -= 1
        b = c
        while b < len(row) - 1 and row[b + 1]:
            b += 1
        return a, b

    return run_at


def move_curve(iw, m, mw, o):
    for sp in o.data.splines:
        for bp in sp.bezier_points:
            bp.co, bp.handle_left, bp.handle_right = (
                (iw @ m(mw @ bp.co)),
                (iw @ m(mw @ bp.handle_left)),
                (iw @ m(mw @ bp.handle_right)),
            )


def read_band_mask(Image, np, vw):
    src = vw['src']
    for base in (os.path.dirname(os.path.abspath(SPEC_PATH)), os.getcwd()):
        if os.path.exists(os.path.join(base, src)):
            src = os.path.join(base, src)
            break
    vw['mask'] = np.asarray(Image.open(src).convert('RGBA'))[..., 3] > 128


def foot_column(np, m, y0, y1):
    row = m[int(y1 - (y1 - y0) * 0.04)]
    return int(np.mean(np.nonzero(row)[0])) if np.any(row) else m.shape[1] // 2


def compare_view(F, P, at, bands, cam, ctr, mpp, res, rm, rows, run_at, t, vw):
    zs, sx, sy, dy = bands
    side = abs(math.sin(t)) > 0.7
    right = cam.matrix_world.to_3x3() @ Vector((1, 0, 0))
    lim = vw.get('below', F.get('below'))
    for i, z in enumerate(zs):
        r = int(res / 2 - (z - ctr.z) / mpp)
        if not (rows[0] <= r <= rows[1]):
            continue
        if lim is not None and z > lim:
            (sy if side else sx)[i].append(1.0)
            continue
        compare_run(run_at(rm[r], at), run_at(P[r], at), dy, i, mpp, right, side, sx, sy)


def smooth_bands(F, band, default, nb, np, vals):
    raw = np.array([np.mean(v) if v else np.nan for v in vals])
    if np.all(np.isnan(raw)):
        return np.full(nb, default)
    idx = np.arange(nb)
    good = ~np.isnan(raw)
    raw = np.interp(idx, idx[good], raw[good])
    sg = max(1.0, F.get('smooth', 0.06) / band)
    ker = np.exp(-0.5 * (np.arange(-3 * int(sg), 3 * int(sg) + 1) / sg) ** 2)
    ker /= ker.sum()
    return np.convolve(np.pad(raw, len(ker) // 2, mode='edge'), ker, mode='valid')


def band_middles(band, body, lo, nb, np):
    py = np.zeros(nb)
    cnt = np.zeros(nb)
    for w in [body.matrix_world @ v.co for v in body.data.vertices] if body else []:
        i = int((w.z - lo.z) / band)
        if 0 <= i < nb:
            py[i] += w.y
            cnt[i] += 1
    py = np.where(cnt > 0, py / np.maximum(cnt, 1), np.nan)
    idx = np.arange(nb)
    good = ~np.isnan(py)
    return np.interp(idx, idx[good], py[good]) if good.any() else np.zeros(nb)


def move_piece(F, m, o):
    if o.name == 'fitcam' or o.type not in ('CURVE', 'MESH'):
        return
    mw = o.matrix_world.copy()
    iw = mw.inverted()
    if o.type == 'CURVE':
        move_curve(iw, m, mw, o)
        return
    vs = o.data.vertices
    if len(vs) < F.get('rigid_below', 400):
        c = sum((mw @ v.co for v in vs), Vector()) / max(1, len(vs))
        dv = iw.to_3x3() @ (m(c) - c)
        for v in vs:
            v.co += dv
        return
    for v in vs:
        v.co = iw @ m(mw @ v.co)


def fit_bands(F, Image, cam, logs, np, res, sc, self, tmp, views):
    band = F.get('band', 0.02)
    lo_c, hi_c = F.get('clamp', [0.75, 1.35])
    last = F.get('iters', 2)
    run_at = run_finder()
    for it in range(last + 1):
        bpy.context.view_layer.update()
        _, lo, hi = fit_pieces(sc)
        ctr = (lo + hi) / 2
        H = hi.z - lo.z
        nb = int(H / band) + 1
        zs = [lo.z + (i + 0.5) * band for i in range(nb)]
        sx, sy, dy = ([[] for _ in range(nb)] for _ in range(3))
        ious = []
        for vw in views:
            pm = vw['mask']
            t = math.radians(vw.get('turn', 0))
            rm = render_mask(Image, cam, ctr, H, np, sc, tmp, Vector((math.sin(t), -math.cos(t), 0)))
            ys = np.nonzero(rm)[0]
            ry0, ry1 = ys.min(), ys.max()
            ys2 = np.nonzero(pm)[0]
            py0, py1 = ys2.min(), ys2.max()
            k = (ry1 - ry0) / max(1, (py1 - py0))
            rc = foot_column(np, rm, ry0, ry1)
            P = lay_mask(np, pm, res, (ry0, ry1), k, py0, rc, foot_column(np, pm, py0, py1))
            ious.append('%s %.3f' % (vw.get('turn', 0), (P & rm).sum() / max(1, (P | rm).sum())))
            if it < last:
                mpp = cam.data.ortho_scale / res
                compare_view(F, P, rc, (zs, sx, sy, dy), cam, ctr, mpp, res, rm, (ry0, ry1), run_at, t, vw)
        logs.append('round %d: outline overlap %s' % (it, ', '.join(ious)))
        if it == last:
            break
        st = F.get('strength', 0.8)
        gx = 1 + (np.clip(smooth_bands(F, band, 1.0, nb, np, sx), lo_c, hi_c) - 1) * st
        gy = 1 + (np.clip(smooth_bands(F, band, 1.0, nb, np, sy), lo_c, hi_c) - 1) * st
        gd = smooth_bands(F, band, 0.0, nb, np, dy) * st * F.get('lean', 1.0)
        py = band_middles(band, self.sc.objects.get(self.spec.get('body', {}).get('name', 'body')), lo, nb, np)

        def m(w, foot=lo.z, last_band=nb - 2, tables=(gx, gy, gd, py)):
            f = (w.z - foot) / band - 0.5
            i = int(max(0, min(last_band, math.floor(f))))
            u = max(0.0, min(1.0, f - i))
            wide, deep, lean, mid = (g[i] * (1 - u) + g[i + 1] * u for g in tables)
            return Vector((w.x * wide, mid + (w.y - mid) * deep + lean, w.z))

        for o in list(sc.objects):
            move_piece(F, m, o)


def scale_curve(base, fb, fh, iw, m, mw, o, top, z0):
    hi = False
    w = o.get('with')
    mm = (
        m if not w else ((lambda v: top + (v - base) * fh) if w == 'head' else (lambda v: Vector((v.x, v.y, v.z * fb))))
    )
    for sp in o.data.splines:
        for bp in sp.bezier_points:
            hi = hi or (mw @ bp.co).z > z0 if not w else w == 'head'
            bp.co, bp.handle_left, bp.handle_right = (
                (iw @ mm(mw @ bp.co)),
                (iw @ mm(mw @ bp.handle_left)),
                (iw @ mm(mw @ bp.handle_right)),
            )
    if hi:
        o.data.bevel_depth *= fh
    return w


def scale_thickness(fh, mw, o, z0):
    for md in o.modifiers:
        if md.type == 'SOLIDIFY' and (mw @ Vector(o.bound_box[0])).z > z0:
            md.thickness *= fh


def scale_piece(base, bl, fb, fh, m, o, self, top, z0):
    if o.type == 'CURVE':
        mw = o.matrix_world.copy()
        iw = mw.inverted()
        w = scale_curve(base, fb, fh, iw, m, mw, o, top, z0)
        return
    if o.type != 'MESH':
        return
    mw = o.matrix_world.copy()
    iw = mw.inverted()
    if o.name.startswith(self.spec.get('body', {}).get('name', 'body')):
        for v in o.data.vertices:
            w = mw @ v.co
            v.co = iw @ (Vector((w.x, w.y, w.z * fb)) if w.z > z0 - bl and self.held(w) else m(w))
        return
    ctr = sum((mw @ Vector(b) for b in o.bound_box), Vector()) / 8
    hd = o.get('with', 'head' if ctr.z > z0 else 'body') == 'head'
    whole = (lambda v: top + (v - base) * fh) if hd else (lambda v: Vector((v.x, v.y, v.z * fb)))
    for v in o.data.vertices:
        v.co = iw @ whole(mw @ v.co)
    scale_thickness(fh, mw, o, z0)


def glove_hems(self):
    for _o, P, R, g in self.fused:
        if g and g.get('hem', 0.0025):
            i = g['from']
            tg = (P[min(i + 1, len(P) - 1)] - P[max(i - 1, 0)]).normalized()
            h = self.torus(
                'hem',
                R[i] * 1.0 + g.get('hem', 0.0025) * 0.4,
                g.get('hem', 0.0025),
                tuple(P[i]),
                g['mat'],
                tg.to_track_quat('Z', 'Y').to_euler(),
            )
            if h is not None and any(P is K[0] for K in getattr(self, 'keep', [])):
                h['with'] = 'body'
        if g and g.get('cuff'):
            C = g['cuff']
            tg = (P[-1] - P[-2]).normalized()
            at = P[-1] - tg * C.get('w', 0.03) * 0.5
            cf = self.loft(
                'cuff',
                [
                    (tuple(at - tg * C.get('w', 0.03) * 0.5), R[-1] + 0.004, R[-1] + 0.004),
                    (tuple(at + tg * C.get('w', 0.03) * 0.5), R[-1] + C.get('r', 0.012), R[-1] + C.get('r', 0.012)),
                ],
                C.get('mat', g['mat']),
                n=24,
                sub=1,
                caps=(False, False),
            )
            if cf is not None and any(P is K[0] for K in getattr(self, 'keep', [])):
                cf['with'] = 'body'


def glove_face(pl, self, slots):
    pl.use_smooth = True
    c = pl.center
    best = None
    for _o, P, R, g in self.fused:
        if not g:
            continue
        for i in range(len(P) - 1):
            a, b = P[i], P[i + 1]
            ab = b - a
            f = max(0.0, min(1.0, (c - a).dot(ab) / ab.length_squared))
            dd = (c - a.lerp(b, f)).length
            r = R[i] + (R[i + 1] - R[i]) * f
            if dd < r * 1.7 and (best is None or dd < best[0]):
                best = (dd, slots[g['mat']] if i >= g['from'] else 0)
    if best:
        pl.material_index = best[1]


def pin_cloth(D, o):
    if D.get('fine', 2):
        sub = o.modifiers.new('fine', 'SUBSURF')
        sub.levels = D.get('fine', 2)
        bpy.ops.object.modifier_apply(modifier=sub.name)
    if 'pin' not in o.vertex_groups:
        ra = o.data.attributes.get('rest')
        zs = (
            [ra.data[v.index].vector[2] for v in o.data.vertices]
            if ra
            else [(o.matrix_world @ v.co).z for v in o.data.vertices]
        )
        top = max(zs)
        vg = o.vertex_groups.new(name='pin')
        for v, z in zip(o.data.vertices, zs):
            ref = D['fit'] if D.get('fit') is not None else top
            w = 1.0 if z >= ref else max(0.0, min(1.0, 1 - (ref - z) / D.get('pin', 0.03)))
            if w > 0:
                vg.add([v.index], w, 'REPLACE')


def card_ground(c, me, mw):
    tris = []
    total = 0.0
    me.calc_loop_triangles()
    ra_ = me.attributes.get('rest')
    for t in me.loop_triangles:
        a, b2, c2 = (mw @ me.vertices[i].co for i in t.vertices)
        rv = tuple(Vector(ra_.data[i].vector) for i in t.vertices) if ra_ else (a, b2, c2)
        ctr = (a + b2 + c2) / 3
        if c.get('z') and not (c['z'][0] <= ctr.z <= c['z'][1]):
            continue
        total += ((b2 - a).cross(c2 - a)).length / 2
        tris.append((total, a, b2, c2, rv))
    return total, tris


def in_avoid(c, prest):
    return any(
        (prest - Vector((ax * sx, ay, az))).length < ar for ax, ay, az, ar in c.get('avoid', ()) for sx in (1, -1)
    )


def add_card(bm, c, d, nrm, p, prest, rests, rnd):
    L, W = c.get('size', (0.06, 0.035))
    cup = c.get('cup', 0.25)
    side = nrm.cross(d)
    sc = 1 + rnd.uniform(-0.25, 0.25)
    l, w = L * sc, W * sc
    tw = rnd.uniform(-1, 1) * c.get('twist', 0.12)
    d2 = d * math.cos(tw) + side * math.sin(tw)
    side2 = nrm.cross(d2)
    lift = c.get('lift', 0.35)
    rows = 5
    cols = 3
    vs = []
    for i in range(rows + 1):
        t = i / rows
        half = w * 0.5 * math.sin(math.pi * min(1, t * 1.15 + 0.08)) ** 0.8
        row = []
        for j in range(cols):
            sj = (j / (cols - 1)) * 2 - 1
            q = (
                p
                + d2 * (l * t)
                + side2 * (half * sj)
                + nrm * (0.002 + l * lift * t * t - cup * half * sj * sj * 0.5 - (0.004 if t == 0 else 0))
            )
            row.append(bm.verts.new(q))
            rests.append(prest)
        vs.append(row)
    for i in range(rows):
        for j in range(cols - 1):
            bm.faces.new((vs[i][j], vs[i][j + 1], vs[i + 1][j + 1], vs[i + 1][j]))


def card_piece(c, random, self):
    rnd = random.Random(c.get('seed', 7))
    dg = bpy.context.evaluated_depsgraph_get()
    src = [o for o in self.sc.objects if o.type == 'MESH' and o.name.startswith(c['on'])]
    bm = bmesh.new()
    rests = []
    for o in src:
        total, tris = card_ground(c, o.evaluated_get(dg).to_mesh(), o.matrix_world.copy())
        keys = [t[0] for t in tris]
        for _ in range(int(c.get('density', 900) * total)):
            k = bisect.bisect(keys, rnd.random() * total)
            _, a, b2, c2, rv = tris[min(k, len(tris) - 1)]
            u, v = rnd.random(), rnd.random()
            if u + v > 1:
                u, v = 1 - u, 1 - v
            p = a + (b2 - a) * u + (c2 - a) * v
            nrm = ((b2 - a).cross(c2 - a)).normalized()
            prest = rv[0] + (rv[1] - rv[0]) * u + (rv[2] - rv[0]) * v
            if in_avoid(c, prest):
                continue
            flow = Vector(c.get('flow', (0, 0, -1)))
            d = flow - nrm * flow.dot(nrm)
            if d.length < 1e-4:
                continue
            d.normalize()
            add_card(bm, c, d, nrm, p, prest, rests, rnd)
        o.evaluated_get(dg).to_mesh_clear()
    me2 = bpy.data.meshes.new(c['on'] + '-cards')
    bm.to_mesh(me2)
    bm.free()
    at2 = me2.attributes.new('rest', 'FLOAT_VECTOR', 'POINT')
    for i, r in enumerate(rests[: len(me2.vertices)]):
        at2.data[i].vector = r
    ob = self._obj(c['on'] + '-cards', me2, c['mat'])
    self._mod(ob, 'SOLIDIFY', thickness=c.get('thick', 0.0015))


def add_cards(R, random, self):
    for c in R.get('cards', []):
        card_piece(c, random, self)


def add_folds(f, self):
    for o in [o for o in self.sc.objects if o.type == 'MESH' and o.name.startswith(f['part'])]:
        if not any(m.type == 'SUBSURF' for m in o.modifiers):
            self._mod(o, 'SUBSURF', levels=2, render_levels=2)
        tx = bpy.data.textures.new(o.name + '-folds', 'CLOUDS')
        tx.noise_scale = 1.0
        tx.noise_depth = 2
        tx.noise_basis = 'ORIGINAL_PERLIN'
        e = bpy.data.objects.new(o.name + '-foldspace', None)
        self.sc.collection.objects.link(e)
        e.scale = tuple(f.get('size', (0.05, 0.05, 0.35)))
        dm = self._mod(
            o,
            'DISPLACE',
            texture=tx,
            strength=f.get('amp', 0.008),
            mid_level=0.5,
            texture_coords='OBJECT',
            texture_coords_object=e,
        )
        if f.get('zmax') is not None:
            vg = o.vertex_groups.new(name='folds')
            zt = f['zmax']
            fade = f.get('fade', 0.1)
            for v in o.data.vertices:
                w = max(0.0, min(1.0, (zt - (o.matrix_world @ v.co).z) / fade))
                if w > 0:
                    vg.add([v.index], w, 'REPLACE')
            dm.vertex_group = 'folds'


def tilt_piece(HM, above, band, o, self, z0):
    if o.type not in ('MESH', 'CURVE') or o.parent:
        return
    if o.name.startswith(self.spec.get('body', {}).get('name', 'body')) and o.type == 'MESH':
        for v in o.data.vertices:
            if v.co.z > z0 and not self.held(o.matrix_world @ v.co):
                t = min(1.0, (v.co.z - z0) / band)
                t = t * t * (3 - 2 * t)
                v.co = v.co.lerp(HM @ v.co, t)
        return
    c = sum((o.matrix_world @ Vector(b) for b in o.bound_box), Vector()) / 8
    if o.get('with', 'head' if c.z > above else 'body') == 'head':
        o.matrix_world = HM @ o.matrix_world
