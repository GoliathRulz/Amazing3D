import bpy
import bmesh
import math
from mathutils import Vector, Matrix


def cowl(d, nm, self):
    z0 = d['z']
    x0 = d.get('x', 0.15)
    h = d.get('drop', 0.07)
    out = d.get('out', 0.012)
    sl = d.get('slack', 1.35)
    b = math.sqrt(max(0.0, (sl - 1) * (2 * x0) ** 2 * 3 / 8))
    nu, nv = 40, 10
    bm = bmesh.new()
    G = []
    for j in range(nv + 1):
        v = j / nv
        row = []
        for i in range(nu + 1):
            u = i / nu * 2 - 1
            x = u * x0
            z = z0 - v * h
            row.append(bm.verts.new((x, self.front(x, z) - out - b * (1 - u * u) * (1 - 0.5 * v), z)))
        G.append(row)
    for j in range(nv):
        for i in range(nu):
            bm.faces.new((G[j][i], G[j][i + 1], G[j + 1][i + 1], G[j + 1][i]))
    me = bpy.data.meshes.new(nm)
    bm.to_mesh(me)
    bm.free()
    o = self._obj(nm, me, d['mat'])
    vg = o.vertex_groups.new(name='pin')
    for j in range(nv + 1):
        for i in range(nu + 1):
            u = abs(i / nu * 2 - 1)
            w = max(0.0, min(1.0, (u - 0.82) / 0.12))
            if w > 0:
                vg.add([j * (nu + 1) + i], w, 'REPLACE')
    self._mod(o, 'SOLIDIFY', thickness=d.get('thick', 0.005))
    self._mod(o, 'SUBSURF', levels=1, render_levels=1)
    return o


def arm_line(d, s, self):
    AP, AR = self.paths[d['on'] + ('' if s == 1 else '@m')]
    segl = [(AP[i + 1] - AP[i]).length for i in range(len(AP) - 1)]
    tot = sum(segl)
    bk = Vector(d.get('back', (0, 1, 0)))
    bk = Vector((bk.x * s, bk.y, bk.z)).normalized()

    def along(u):
        u = max(0.0, min(1.0, u)) * tot
        for i, sl in enumerate(segl):
            if u <= sl or i == len(segl) - 1:
                f = u / sl if sl else 0
                r = AR[i] + (AR[i + 1] - AR[i]) * f
                return AP[i].lerp(AP[i + 1], f) + bk * r * d.get('off', 0.5)
            u -= sl

    return along


def bill_half(X, d, s, self, station):
    def mandible(name, lower, umax):
        bm = bmesh.new()
        R = []
        for j in range(25):
            u = umax * j / 24
            R.append([bm.verts.new(v) for v in station(u, lower)])
        n = len(R[0])
        for j in range(24):
            for i in range(n):
                bm.faces.new((R[j][i], R[j][(i + 1) % n], R[j + 1][(i + 1) % n], R[j + 1][i]))
        bm.faces.new(R[0][::-1])
        bm.faces.new(R[-1])
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        me = bpy.data.meshes.new(name)
        bm.to_mesh(me)
        bm.free()
        o = self._obj(name, me, d['mat'])
        self._mod(o, 'SUBSURF', levels=2, render_levels=2)
        for pl in o.data.polygons:
            pl.use_smooth = True
        o.location = X(d['at'])
        o.rotation_euler = (d.get('tilt', 0), 0, d.get('turn', 0) * s)
        return o

    return mandible


def bead_strands(d, self):
    for si, z in enumerate(d['z']):
        cy, rx, ry = self.at_z(z)
        rr = d.get('r', 0.008)
        out = d.get('out', 0.004) + rr
        mats = d['mats'][si % len(d['mats'])] if isinstance(d['mats'][0], list) else d['mats']
        n = max(8, int(2 * math.pi * math.sqrt(((rx + out) ** 2 + (ry + out) ** 2) / 2) / (rr * 2.1)))
        for i in range(n):
            a = 2 * math.pi * i / n
            self.ball(
                'bead',
                rr,
                (math.sin(a) * (rx + out), cy - math.cos(a) * (ry + out), z),
                mats[i % len(mats)],
                seg=12,
            )
    if d.get('drop'):
        z = d['z'][-1]
        cy, rx, ry = self.at_z(z)
        dd = d['drop']
        self.ball(
            'drop',
            dd['r'],
            (0, cy - ry - d.get('out', 0.004) - dd['r'] * 0.9, z - dd['r'] * 1.6),
            dd['mat'],
            (0.85, 0.85, 1.25),
            seg=16,
        )
    return None


def hat(at, bw, d, h, nm, r, s, self):
    st = d.get('style', 'top')
    ry = d.get('ry', r)
    rot = Matrix.Rotation(d.get('tilt', 0), 3, 'X') @ Matrix.Rotation(d.get('roll', 0) * s, 3, 'Y')
    nseg, nr = 64, 8
    bm = bmesh.new()
    rings = []
    for j in range(nr + 1):
        t = j / nr
        row = []
        for i in range(nseg):
            a = 2 * math.pi * i / nseg
            if st == 'tricorn':
                k3 = 0.5 + 0.5 * math.cos(3 * (a + math.pi / 2))
                out = bw * (0.75 + 0.45 * k3)
                rr = r + out * t
                z = d.get('up', 0.06) * (t**1.3) * (1 - 0.65 * k3)
            else:
                rr = r + bw * t
                z = d.get('curl', 0.012) * (t**2) * abs(math.cos(a))
            row.append(bm.verts.new(tuple(at + rot @ Vector((math.cos(a) * rr, math.sin(a) * rr * ry / r, z)))))
        rings.append(row)
    for j in range(nr):
        for i in range(nseg):
            bm.faces.new((rings[j][i], rings[j][(i + 1) % nseg], rings[j + 1][(i + 1) % nseg], rings[j + 1][i]))
    me = bpy.data.meshes.new(nm + '-brim')
    bm.to_mesh(me)
    bm.free()
    o = self._obj(nm + '-brim', me, d['mat'])
    self._mod(o, 'SOLIDIFY', thickness=d.get('thick', 0.004))
    self._mod(o, 'SUBSURF', levels=1, render_levels=1)
    ctop = r * d.get('taper', 1.0)
    cr = [
        ((0, 0, -0.01), r, ry),
        ((0, 0, h * 0.5), (r + ctop) / 2, (ry + ctop * ry / r) / 2),
        ((0, 0, h), ctop, ctop * ry / r),
    ]
    co = self.loft(nm + '-crown', cr, d['mat'], n=40, sub=1, caps=(False, True))
    co.location = at
    co.rotation_euler = rot.to_euler()
    if d.get('band'):
        bo = self.loft(
            nm + '-band',
            [((0, 0, 0.002), r + 0.002, ry + 0.002), ((0, 0, d.get('bandH', 0.025)), r + 0.002, ry + 0.002)],
            d['band'],
            n=40,
            sub=1,
            caps=(False, False),
        )
        bo.location = at
        bo.rotation_euler = rot.to_euler()
    return None


def width_reader(ws):
    def width(z):
        for (za, wa), (zb, wb) in zip(ws, ws[1:]):
            if min(za, zb) <= z <= max(za, zb):
                t = (z - za) / ((zb - za) or 1)
                return wa + (wb - wa) * t
        return ws[0][1] if z > ws[0][0] else ws[-1][1]

    return width


def front_cloth(d, nm, s, self):
    zs = d['z']
    ws = d['w']
    hang = d.get('hang', -1)
    out = d.get('out', 0.022)
    cx = d.get('x', 0.0) * s

    width = width_reader(ws)

    bm = bmesh.new()
    nx, nz = d.get('nx', 16), d.get('nz', 32)
    grid = []
    for j in range(nz + 1):
        z = zs[0] + (zs[1] - zs[0]) * j / nz
        wz = width(z)
        row = []
        for i in range(nx + 1):
            x = cx + (i / nx - 0.5) * wz
            y = self.front(x, max(z, hang)) - out - (0.0 if z >= hang else (hang - z) * d.get('flare', 0.06))
            row.append(bm.verts.new((x, y, z)))
        grid.append(row)
    for j in range(nz):
        for i in range(nx):
            bm.faces.new((grid[j][i], grid[j][i + 1], grid[j + 1][i + 1], grid[j + 1][i]))
    me = bpy.data.meshes.new(nm)
    bm.to_mesh(me)
    bm.free()
    o = self._obj(nm, me, d['mat'])
    self._mod(o, 'SOLIDIFY', thickness=d.get('thick', 0.007), offset=1)
    self._mod(o, 'SUBSURF', levels=1, render_levels=1)
    return o


def ear(at, d, nm, self, side, up):
    fw = side.cross(up).normalized()
    h, w, cup = d['h'], d['w'], d.get('cup', 0.35)
    nu, nv = 18, 24
    bm = bmesh.new()
    grid = []
    for j in range(nv + 1):
        v = j / nv
        wv = w * min(1.0, 0.55 + v * 3) * (1 - v) ** d.get('taper', 0.85)
        row = []
        for i in range(nu + 1):
            u = -1 + 2 * i / nu
            row.append(
                bm.verts.new(tuple(at + up * (h * v) + side * (u * wv / 2) - fw * (cup * wv * 0.5 * (1 - u * u))))
            )
        grid.append(row)
    for j in range(nv):
        for i in range(nu):
            bm.faces.new((grid[j][i], grid[j][i + 1], grid[j + 1][i + 1], grid[j + 1][i]))
    me = bpy.data.meshes.new(nm)
    bm.to_mesh(me)
    bm.free()
    o = self._obj(nm, me, d.get('inner', d['mat']))
    o.data.materials.append(self.mat(d['mat']))
    for pl in o.data.polygons:
        pl.material_index = 0
    self._mod(o, 'SOLIDIFY', thickness=d.get('thick', 0.008), offset=-1, material_offset=1, material_offset_rim=1)
    self._mod(o, 'SUBSURF', levels=2, render_levels=2)
    for t in range(d.get('tufts', 0)):
        u = (t / max(d['tufts'] - 1, 1) - 0.5) * 0.7
        b0 = at + up * (h * 0.08) + side * (u * w * 0.45) - fw * (cup * w * 0.3)
        tip = b0 + up * (h * (0.38 - abs(u) * 0.2)) + fw * (h * 0.06) - side * (u * w * 0.2)
        self.loft(
            nm + '-tuft',
            [
                (tuple(b0), w * 0.07, w * 0.03),
                (tuple(b0.lerp(tip, 0.55)), w * 0.05, w * 0.02),
                (tuple(tip), 0.0008, 0.0008),
            ],
            d.get('tuftMat', d.get('inner', d['mat'])),
            n=10,
            sub=1,
        )
    return None


def feather_half_width(W, d, v):
    if d.get('round'):
        half = (
            W
            * 0.5
            * min(1.0, (v / 0.12) ** 0.5)
            * (math.sqrt(max(0.0, 1 - ((v - 0.5) / 0.5) ** 2)) if v > 0.5 else 1.0)
        )
    else:
        half = W * 0.5 * (math.sin(math.pi * min(v * 1.15, 1.0)) ** 0.55) * (1 - 0.25 * v)
    return half


def jointed_limb(d, nm, s, self):
    P = [Vector(p[:3]) for p in d['pts']]
    P = [Vector((p.x * s, p.y, p.z)) for p in P]
    R = [p[3] for p in d['pts']]
    a = 0
    for seg in d['segs']:
        b = seg['to']
        rings = [(P[i], R[i], R[i] * seg.get('flat', 1.0)) for i in range(a, b + 1)]
        self.loft(
            seg.get('name', f'{nm}-{d["segs"].index(seg)}'),
            rings,
            seg['mat'],
            n=24,
            caps=(a == 0 or not seg.get('open'), True),
        )
        if seg.get('cuff'):
            tg = (P[b] - P[max(b - 1, 0)]).normalized()
            self.torus('cuff', R[b] * 1.0, seg['cuff'], P[b], seg['mat'], tg.to_track_quat('Z', 'Y').to_euler())
        a = b
    return None


def strap(d, nm, s, self):
    z = d['z']
    cy, rx, ry = self.at_z(z)
    out = d.get('out', 0.02)
    a0, a1 = d.get('a', (0.6, math.pi))
    pts = []
    for i in range(17):
        a = a0 + (a1 - a0) * i / 16
        pts.append(
            (
                math.sin(a) * (rx + out) * s,
                cy - math.cos(a) * (ry + out),
                z + d.get('sag', 0.0) * math.sin(math.pi * i / 16),
            )
        )
    self.tube(nm, pts, d.get('r', 0.007), d['mat'])
    if d.get('knot') and s == 1:
        self.ball('knot', d['knot'], pts[-1], d['mat'], (1.3, 0.8, 1.0))
    return None


def bill_nostrils(H, L, Mx, W, Wt, d, inn, self, up):
    if d.get('nostril'):
        u = d.get('nostrilAt', 0.33)
        w = W + (Wt - W) * u
        y = inn - u * (L + inn)
        h = H * (1 - 0.62 * u)
        for sx in (-1, 1):
            o = self.ball('nostril', 1.0, (0, 0, 0), d['nostril'], seg=16)
            o.matrix_world = (
                Mx
                @ Matrix.Translation((sx * w * 0.42, y, h * 0.82))
                @ Matrix.Rotation(sx * 0.5, 4, 'Y')
                @ Matrix.Diagonal((0.0025, L * 0.07, 0.0016, 1))
            )
    return up


def webbed_foot(Lm, M, at, bm, d, grid, nu, nv, sc, self):
    for j in range(nv):
        for i in range(nu):
            bm.faces.new((grid[j][i], grid[j][i + 1], grid[j + 1][i + 1], grid[j + 1][i]))
    me = bpy.data.meshes.new('foot')
    bm.to_mesh(me)
    bm.free()
    o = self._obj('foot', me, d['mat'])
    self._mod(o, 'SOLIDIFY', thickness=0.008 * sc, offset=1)
    self._mod(o, 'SUBSURF', levels=1, render_levels=2)
    for t in (-1, 0, 1):
        w = 0.09
        tip = Vector((t * w, -Lm, 0.006)) * sc
        tip.rotate(M)
        dirn = Vector((t * 0.25, -1, -0.2)).normalized()
        dirn.rotate(M)
        self.loft(
            'claw',
            [
                (at + tip, 0.006 * sc, 0.004 * sc),
                (at + tip + dirn * 0.012 * sc, 0.003 * sc, 0.002 * sc),
                (at + tip + dirn * 0.018 * sc, 0.0006, 0.0006),
            ],
            d.get('claw', d['mat']),
            n=10,
        )
    return None


def bill_ring(d, u, lower):
    L, W, H = d['len'], d['w'], d['h']
    Wt = d.get('tipw', W * 0.7)
    pw = 2.0 / d.get('flat', 2.6)
    hook = d.get('hook', 0.006)
    dip = d.get('dip', 0.0)
    inn = d.get('into', 0.02)
    N = 22
    w = W + (Wt - W) * u
    if u > 0.82:
        w *= math.sqrt(max(0.0, 1 - ((u - 0.82) / 0.18) ** 2)) * 0.9 + 0.1
    h = H * (1 - 0.62 * u) * (d.get('lower', 0.45) if lower else 1)
    if u > 0.86:
        h *= math.sqrt(max(0.0, 1 - ((u - 0.86) / 0.14) ** 2)) * 0.8 + 0.2
    edge = -hook * max(0.0, (u - 0.8) / 0.2) ** 2 - (0.15 * H * u * (1 - u) * 0.6 if not lower else 0.0)
    y = inn - u * (L + inn)
    ring = []
    for i in range(N):
        a = math.pi * i / (N - 1)
        ca, sa = math.cos(a), math.sin(a)
        z = h * (abs(sa) ** pw) - (dip * math.sin(math.pi * u) if not lower else 0.0) * sa
        ring.append(Vector((w * ca, y, edge + (-z if lower else z))))
    for i in range(1, 6):
        x = w * (1 - 2 * i / 6)
        ring.append(Vector((-x, y, edge + (0.002 if lower else -0.002))))
    return ring


def bill_part(X, d, nm, s, self):
    L = d['len']
    W = d['w']
    H = d['h']
    Wt = d.get('tipw', W * 0.7)
    hook = d.get('hook', 0.006)
    inn = d.get('into', 0.02)

    def station(u, lower=False):
        return bill_ring(d, u, lower)

    mandible = bill_half(X, d, s, self, station)

    up = mandible(nm, False, 1.0)
    lo = mandible(nm + '-low', True, 0.94)
    lo.location = Vector(X(d['at'])) + Vector((0, 0, -d.get('gap', 0.001)))
    if d.get('lowerMat'):
        lo.data.materials[0] = self.mat(d['lowerMat'])
    Mx = Matrix.Translation(Vector(X(d['at']))) @ Matrix.Rotation(d.get('tilt', 0), 4, 'X')
    if d.get('nail'):
        u = 0.93
        w = (W + (Wt - W) * u) * 0.55
        y = inn - u * (L + inn)
        o = self.ball('nail', 1.0, (0, 0, 0), d['nail'], (w, L * 0.075, H * 0.12))
        o.matrix_world = (
            Mx
            @ Matrix.Translation((0, y, H * (1 - 0.62 * u) * 0.35 - hook * 0.7))
            @ Matrix.Rotation(-0.25, 4, 'X')
            @ Matrix.Diagonal((w, L * 0.075, H * 0.12, 1))
        )
    return bill_nostrils(H, L, Mx, W, Wt, d, inn, self, up)


def liner_and_lashes(back, c, d, edge, self, up):
    if d.get('liner'):
        L = d['liner']
        pts = [tuple(edge(u)) for u in (-1, -0.5, 0, 0.5, 1)]
        tip = Vector(pts[-1] if back.dot(Vector(pts[-1]) - c) > 0 else pts[0])
        wing = tip + back * L.get('wing', 0.012) + up * L.get('lift', 0.006)
        if back.dot(Vector(pts[-1]) - c) <= 0:
            pts = pts[::-1]
        self.tube('liner', pts + [tuple(wing)], L.get('r', 0.0016), L.get('mat', 'pupil'))
    if d.get('lashes'):
        L = d['lashes']
        nl = L.get('n', 7)
        ln = L.get('len', 0.012)
        for i in range(nl):
            u = -0.2 + 1.2 * i / max(nl - 1, 1)
            u = u if back.dot(edge(1) - c) > 0 else -u
            p0 = edge(u)
            out = (p0 - c).normalized()
            w = 0.4 + 0.6 * (abs(u) if back.dot(p0 - c) > 0 else 0.2)
            tip = p0 + (out * 0.5 + up * 0.6 + back * 0.5 * w).normalized() * ln * w
            self.tube(
                'lash',
                [tuple(p0), tuple((p0 + tip) / 2 + up * ln * 0.15), tuple(tip)],
                L.get('r', 0.0009),
                L.get('mat', 'pupil'),
            )


def eyes_part(X, d, nm, s, self):
    ex = d['x'] * s
    ez = d['z']
    ey = self.front(d['x'], ez) + d.get('sink', 0.022)
    r = d['r']
    ir = d.get('iris', r * 0.58)
    look = d.get('look', -0.006)
    aim = d.get('aim', 0.0) * s
    sq = d.get('squash', 1.0)
    c = Vector((ex, ey, ez))
    Rz = Matrix.Rotation(aim, 3, 'Z')
    f = Rz @ Vector((0, -1, 0))
    side = Rz @ Vector((s, 0, 0))
    up = Vector((0, 0, 1))
    back = side if side.y > 0 or (abs(side.y) < 1e-6 and side.x * s > 0) else -side
    at = lambda fw, sd=0.0, hz=0.0: tuple(c + f * fw + side * sd + up * hz)
    self.ball('eye', r, tuple(c), d.get('white', 'eyewhite'), (1, 1, sq), (0, 0, aim))
    self.ball('iris', ir, at(r * 0.72, look, -0.003), d.get('irisMat', 'iris'), (1, 0.42, sq), (0, 0, aim))
    self.ball('pupil', ir * 0.52, at(r * 0.93, look, -0.003), d.get('pupilMat', 'pupil'), (1, 0.35, sq), (0, 0, aim))
    self.ball('glint', r * 0.11, at(r, 0, r * 0.17 * sq), d.get('white', 'eyewhite'), (1, 0.5, 1), (0, 0, aim))
    lid = d.get('lid')
    if lid is not None:
        self.ball(
            'lid',
            r * d.get('lidR', 1.08),
            tuple(c),
            d.get('lidMat', d.get('skin', 'skin')),
            (1, 1, sq),
            (lid, 0, aim),
            cut_below=0.002,
        )
    edge = lambda u: (
        c
        + f * (r * 1.08 * math.cos(u * 1.35) * 1.0)
        + side * (r * 1.1 * math.sin(u * 1.35))
        + up * (-r * 1.08 * math.sin(lid or 0) * sq * math.cos(u * 1.35) + r * 0.08)
    )
    liner_and_lashes(back, c, d, edge, self, up)
    if d.get('brow'):
        bw = d['brow']
        self.tube(
            'brow',
            [
                at(r * 0.55, -r * 0.85, r * 1.25 * sq),
                at(r * 0.83, 0.002, r * 1.7 * sq + bw.get('raise', 0)),
                at(r * 0.33, r, r * 1.4 * sq),
            ],
            bw.get('r', 0.007),
            bw['mat'],
        )
    return None


def glasses_part(X, d, nm, s, self):
    ex = d['x'] * s
    ey = self.front(d['x'], d['z']) - d.get('out', 0.032)
    self.torus('rim', d['r'], d.get('wire', 0.0024), (ex, ey, d['z']), d['mat'], (math.pi / 2 - 0.1, 0, 0))
    z = d['z']
    cy, hx, hy = self.at_z(z)
    gap = d.get('gap', 0.004)
    self.tube(
        'arm',
        [
            (ex + d['r'] * s, ey + 0.002, z),
            ((hx + gap) * s, cy - hy * 0.45, z + 0.004),
            ((hx + gap * 0.7) * s, cy + hy * 0.2, z + 0.002),
            ((hx * 0.9) * s, cy + hy * 0.6, z - 0.012),
        ],
        0.0018,
        d['mat'],
    )
    if s == 1:
        xb = d['x'] - d['r']
        self.tube(
            'bridge',
            [
                (xb, self.front(xb, d['z']) - d.get('out', 0.032) + 0.01, d['z'] + 0.003),
                (0, self.front(0, d['z']) - d.get('out', 0.032) - 0.008, d['z'] + 0.012),
                (-xb, self.front(xb, d['z']) - d.get('out', 0.032) + 0.01, d['z'] + 0.003),
            ],
            0.0022,
            d['mat'],
        )
    return None


def shell_part(X, d, nm, s, self):
    z0, z1 = d['z']
    rings = [
        ((0, cy, z), rx + d.get('grow', 0.012), ry + d.get('grow', 0.012))
        for z, cy, rx, ry in self.profile
        if z0 <= z <= z1
    ]
    if d.get('to'):
        rings.append((tuple(d['to'][0]), d['to'][1], d['to'][2]))
    if d.get('from'):
        rings.insert(0, (tuple(d['from'][0]), d['from'][1], d['from'][2]))
    o = self.loft(nm, rings, d['mat'], n=40, caps=(False, False), level=self.spec.get('body', {}).get('level', False))
    if d.get('open'):
        O = d['open']
        bm = bmesh.new()
        bm.from_mesh(o.data)
        kill = []
        for f in bm.faces:
            c = f.calc_center_median()
            if c.z < O['z']:
                cy = self.at_z(min(max(c.z, self.profile[0][0]), self.profile[-1][0]))[0]
                a = abs(math.atan2(c.x, -(c.y - cy)))
                g = O.get('gap', 0.5) + O.get('flare', 0.0) * (O['z'] - c.z)
                if a < g / 2:
                    kill.append(f)
        bmesh.ops.delete(bm, geom=kill, context='FACES')
        bm.to_mesh(o.data)
        bm.free()
    self._mod(o, 'SOLIDIFY', thickness=d.get('thick', 0.006))
    return o


def hat_part(X, d, nm, s, self):
    at = Vector(X(d['at']))
    r, h, bw = d['r'], d['h'], d.get('brim', 0.05)
    return hat(at, bw, d, h, nm, r, s, self)


def ear_part(X, d, nm, s, self):
    at = Vector(X(d['at']))
    up = Vector((d['dir'][0] * s, d['dir'][1], d['dir'][2])).normalized()
    fc = d.get('face', (0, -1, 0))
    fw = Vector((fc[0] * s, fc[1], fc[2]))
    side = up.cross(fw).normalized()
    return ear(at, d, nm, self, side, up)


def arm_part(X, d, nm, s, self):
    P = [Vector((p[0] * s, p[1], p[2])) for p in d['pts']]
    R = [p[3] for p in d['pts']]
    V, RR = [], []
    for i in range(len(P) - 1):
        for q in range(6):
            V.append(P[i].lerp(P[i + 1], q / 6))
            RR.append(R[i] + (R[i + 1] - R[i]) * q / 6)
    V.append(P[-1])
    RR.append(R[-1])
    me = bpy.data.meshes.new(nm)
    me.from_pydata([tuple(v) for v in V], [(i, i + 1) for i in range(len(V) - 1)], [])
    o = self._obj(nm, me, d.get('mat', self.spec['body']['mat']))
    o.modifiers.new('skin', 'SKIN')
    for i, r in enumerate(RR):
        o.data.skin_vertices[0].data[i].radius = (r, r * d.get('flat', 1.0))
    o.data.skin_vertices[0].data[0].use_root = True
    self._mod(o, 'SUBSURF', levels=2, render_levels=2)
    self.paths[d.get('name', 'arm') + ('' if s == 1 else '@m')] = (P, R)
    self.fused.append((o, P, R, d.get('glove')))
    return None


def webfoot_part(X, d, nm, s, self):
    at = Vector(X(d['at']))
    turn = d.get('turn', 0) * s
    sc = d.get('scale', 1.0)
    M = Matrix.Rotation(turn, 3, 'Z')
    Lm, nu, nv = 0.17, 24, 16
    bm = bmesh.new()
    grid = []
    for j in range(nv + 1):
        v = j / nv
        w = 0.03 + 0.062 * v**0.6
        row = []
        for i in range(nu + 1):
            u = i / nu * 2 - 1
            L = Lm * (0.83 + 0.17 * math.cos(2 * math.pi * u))
            ridge = sum(math.exp(-(((u - t) / 0.13) ** 2)) for t in (-1, 0, 1))
            zt = 0.004 + 0.016 * (1 - v) ** 1.5 + 0.011 * ridge * (1 - 0.5 * v)
            p = Vector((u * w, -v * L, zt)) * sc
            p.rotate(M)
            row.append(bm.verts.new(at + p))
        grid.append(row)
    return webbed_foot(Lm, M, at, bm, d, grid, nu, nv, sc, self)


def hand_solid(E, RR, V, d, nm, node, s, self, w):
    if d.get('arm'):
        key = d['arm'] + ('' if s == 1 else '@m')
        AP, AR = self.paths[key]
        ent = next(f for f in self.fused if f[1] is AP)
        g = ent[3] or {'from': len(AP) - 2}
        j0 = g['from']
        prev = None
        for i in range(j0, len(AP) - 1):
            for q in range(6):
                n2 = node(AP[i].lerp(AP[i + 1], q / 6), AR[i] + (AR[i + 1] - AR[i]) * q / 6)
                if prev is not None:
                    E.append((prev, n2))
                prev = n2
        n2 = node(AP[-1], AR[-1])
        E.append((prev, n2))
        E.append((n2, w))
        ao = ent[0]
        bm = bmesh.new()
        bm.from_mesh(ao.data)
        bm.verts.ensure_lookup_table()
        cut = [v for v in bm.verts if v.index > j0 * 6 + 1]
        bmesh.ops.delete(bm, geom=cut, context='VERTS')
        bm.to_mesh(ao.data)
        bm.free()
    me = bpy.data.meshes.new(nm)
    me.from_pydata([tuple(v) for v in V], E, [])
    o = self._obj(nm, me, d['mat'])
    o.modifiers.new('skin', 'SKIN')
    for i, r in enumerate(RR):
        o.data.skin_vertices[0].data[i].radius = (r, r)
    o.data.skin_vertices[0].data[0].use_root = True
    self._mod(o, 'SUBSURF', levels=2, render_levels=2)
    bpy.context.view_layer.objects.active = o
    for m in list(o.modifiers):
        bpy.ops.object.modifier_apply(modifier=m.name)
    return o


def hand_part(X, d, nm, s, self):
    at = Vector(X(d['at']))
    fw = Vector((d['dir'][0] * s, d['dir'][1], d['dir'][2])).normalized()
    pn = Vector((d['palm'][0] * s, d['palm'][1], d['palm'][2]))
    side = fw.cross(pn).normalized()
    pn = side.cross(fw).normalized()
    if s < 0:
        side = -side
    sz = d.get('size', 1.0)
    curl = d.get('curl', 0.3)
    curls = curl if isinstance(curl, list) else [curl] * 5
    V, RR, E = [], [], []

    def node(p, r):
        V.append(p.copy())
        RR.append(r)
        return len(V) - 1

    w = node(at - fw * 0.012 * sz, 0.016 * sz)
    fingers = []
    for i, (off, ln) in enumerate(((-0.024, 0.08), (-0.008, 0.088), (0.008, 0.082), (0.023, 0.066))):
        m = node(at + fw * 0.03 * sz + side * off * 0.62 * sz, 0.013 * sz)
        E.append((w, m))
        m2 = node(at + fw * 0.056 * sz + side * off * 0.85 * sz, 0.0105 * sz)
        E.append((m, m2))
        k0 = node(at + fw * 0.078 * sz + side * off * sz, 0.0088 * sz)
        E.append((m2, k0))
        c = curls[i + 1]
        dirv = fw.copy()
        prev = k0
        pts = [V[k0]]
        for j, bone in enumerate((ln * 0.45 * sz, ln * 0.32 * sz, ln * 0.23 * sz)):
            ax = dirv.cross(pn)
            if ax.length > 1e-6:
                dirv = (Matrix.Rotation(c * 0.75, 3, ax.normalized()) @ dirv).normalized()
            nxt = node(V[prev] + dirv * bone, (0.0074 - 0.0011 * j) * sz)
            E.append((prev, nxt))
            prev = nxt
            pts.append(V[nxt])
        fingers.append(pts)
    index = fingers[0]
    c = curls[0]
    t0 = node(at + fw * 0.012 * sz - side * 0.022 * sz + pn * 0.008 * sz, 0.012 * sz)
    E.append((w, t0))
    tdir = (fw * 0.6 - side * 0.55 + pn * 0.55).normalized()
    prev = t0
    pts = [V[t0]]
    for j, bone in enumerate((0.034 * sz, 0.028 * sz, 0.022 * sz)):
        tdir = (
            (Matrix.Rotation(c * 0.6, 3, fw) @ tdir).normalized()
            if s > 0
            else (Matrix.Rotation(-c * 0.6, 3, fw) @ tdir).normalized()
        )
        nxt = node(V[prev] + tdir * bone, (0.0095 - 0.0013 * j) * sz)
        E.append((prev, nxt))
        prev = nxt
        pts.append(V[nxt])
    o = hand_solid(E, RR, V, d, nm, node, s, self, w)
    rm = o.modifiers.new('one', 'REMESH')
    rm.mode = 'VOXEL'
    rm.voxel_size = 0.0016 * sz
    bpy.ops.object.modifier_apply(modifier=rm.name)
    sm = o.modifiers.new('soft', 'SMOOTH')
    sm.factor = 0.5
    sm.iterations = 6
    bpy.ops.object.modifier_apply(modifier=sm.name)
    for pl in o.data.polygons:
        pl.use_smooth = True
    if d.get('hold'):
        H = d['hold']
        grip = (pts[-1] + index[2]) / 2
        hd = Vector((H['dir'][0] * s, H['dir'][1], H['dir'][2])).normalized()
        hl = H.get('len', 0.14)
        hr = H.get('r', 0.005)
        a2, b2 = grip - hd * hl * 0.35, grip + hd * hl * 0.65
        self.loft(
            nm + '-held',
            [(a2, hr * 0.9, hr * 0.9), (a2 + hd * 0.004, hr, hr), (b2, hr, hr)],
            H['mat'],
            n=16,
            sub=1,
        )
        if H.get('nib'):
            nb = H['nib']
            self.loft(
                nm + '-nib',
                [(b2, hr * 0.85, hr * 0.85), (b2 + hd * nb.get('len', 0.022), 0.0006, 0.0006)],
                nb['mat'],
                n=16,
                sub=1,
            )
    return None


def feather_blade(L, W, bm, d, fdv, fside, root, up):
    rows = []
    for j in range(13):
        v = j / 12
        half = feather_half_width(W, d, v)
        c = root + fdv * (L * v) + up * (d.get('curl', 0.02) * L * v * v)
        row = []
        for q in (-1, -0.5, 0, 0.5, 1):
            lift = (0.0025 if q == 0 else 0.0) + 0.002 * (1 - q * q)
            row.append(bm.verts.new(c + fside * (half * q * (1 if q <= 0 else d.get('trail', 1.25))) + up * lift))
        rows.append(row)
    uvl = bm.loops.layers.uv.new('vane')
    for j in range(12):
        for q in range(4):
            f = bm.faces.new((rows[j][q], rows[j][q + 1], rows[j + 1][q + 1], rows[j + 1][q]))
            for lp, (qq, jj) in zip(f.loops, ((q, j), (q + 1, j), (q + 1, j + 1), (q, j + 1))):
                lp[uvl].uv = (qq / 4, jj / 12)


def featherrow_part(X, d, nm, s, self):
    P0, P1 = (Vector(X(d['from'])), Vector(X(d['to']))) if 'from' in d else (None, None)
    dv = Vector((d['dir'][0] * s, d['dir'][1], d['dir'][2])).normalized()
    along = None
    if d.get('on'):
        along = arm_line(d, s, self)

    n = d.get('n', 5)
    L0, L1 = d.get('len', (0.15, 0.22))
    W = d.get('width', 0.04)
    up = Vector(d.get('up', (0, -1, 0)))
    up = Vector((up.x * s, up.y, up.z))
    side = dv.cross(up).normalized()
    up = side.cross(dv).normalized()
    for i in range(n):
        t = i / max(n - 1, 1)
        sp0, sp1 = d.get('span', (0.0, 1.0))
        root = (along(sp0 + (sp1 - sp0) * t) if along else P0.lerp(P1, t)) + up * (d.get('stack', 0.004) * i)
        L = L0 + (L1 - L0) * t
        Rf = Matrix.Rotation((t - 0.5) * d.get('spread', 0.0) * s, 3, up)
        fdv = (Rf @ dv).normalized()
        fside = (Rf @ side).normalized()
        bm = bmesh.new()
        feather_blade(L, W, bm, d, fdv, fside, root, up)
        me = bpy.data.meshes.new(nm)
        bm.to_mesh(me)
        bm.free()
        o = self._obj(nm, me, d['mat'])
        self._mod(o, 'SOLIDIFY', thickness=d.get('thick', 0.003))
        self._mod(o, 'SUBSURF', levels=1, render_levels=2)
        for pl in o.data.polygons:
            pl.use_smooth = True
    return None


def bow_part(X, d, nm, s, self):
    z = d['z']
    y = self.front(0, z) - d.get('out', 0.035)
    w = d.get('w', 1.0)
    for ss in (1, -1):
        o = self.loft(
            'bow',
            [
                ((0.008 * ss * w, 0, 0), 0.012 * w, 0.01),
                ((0.035 * ss * w, 0, 0), 0.035 * w, 0.018),
                ((0.06 * ss * w, 0, 0), 0.04 * w, 0.02),
                ((0.07 * ss * w, 0, 0), 0.02 * w, 0.012),
            ],
            d['mat'],
            n=16,
        )
        o.location = (0, y, z)
    self.ball('knot', 0.018 * w, (0, y - 0.015, z), d['mat'], (1.1, 0.7, 1.0))
    return None


def group_part(X, d, nm, s, self):
    e = bpy.data.objects.new(nm, None)
    self.sc.collection.objects.link(e)
    for c in d['parts']:
        o = self.part(c)
        if o is not None:
            o.parent = e
    e.location = X(d['at'])
    r = d.get('rot', (0, 0, 0))
    e.rotation_euler = (r[0], r[1] * s, r[2] * s)
    return e


OWN_PARTS = {
    'bill': bill_part,
    'eyes': eyes_part,
    'glasses': glasses_part,
    'shell': shell_part,
    'sheet': lambda X, d, nm, s, self: front_cloth(d, nm, s, self),
    'patch': lambda X, d, nm, s, self: front_cloth(d, nm, s, self),
    'hat': hat_part,
    'ear': ear_part,
    'arm': arm_part,
    'limb': lambda X, d, nm, s, self: jointed_limb(d, nm, s, self),
    'webfoot': webfoot_part,
    'hand': hand_part,
    'beads': lambda X, d, nm, s, self: bead_strands(d, self),
    'featherrow': featherrow_part,
    'cowl': lambda X, d, nm, s, self: cowl(d, nm, self),
    'band': lambda X, d, nm, s, self: strap(d, nm, s, self),
    'bow': bow_part,
    'group': group_part,
}


def make_other_part(X, d, k, nm, s, self):
    if k not in OWN_PARTS:
        raise ValueError('unknown part kind ' + k)
    return OWN_PARTS[k](X, d, nm, s, self)


def make_part(X, d, k, nm, s, self):
    if k == 'beak':
        rg = [(r[0], r[1], r[2], r[3] if len(r) > 3 else 0.0) for r in d['rings']]
        o = self.loft(nm, [((0, -dd, dz), rx, ry) for dd, rx, ry, dz in rg], d['mat'], n=24)
        o.location = X(d['at'])
        o.rotation_euler = (d.get('tilt', 0), 0, d.get('turn', 0) * s)
        if d.get('lower'):
            L = d['lower']
            lo = self.loft(
                nm + '-low',
                [((0, -dd, dz * 0.4), rx * L.get('w', 0.9), ry * L.get('h', 0.7)) for dd, rx, ry, dz in rg[:-1]],
                L.get('mat', d['mat']),
                n=24,
            )
            lo.location = X(L['at'])
            lo.rotation_euler = (L.get('tilt', 0), 0, 0)
        return o
    return make_other_part(X, d, k, nm, s, self)


def add_parts(S, self):
    for d in S.get('parts', []):
        before = set(self.sc.objects)
        self.part(d, 1)
        if d.get('sym'):
            self.part(d, -1)
        if d.get('with'):
            for o in self.sc.objects:
                if o not in before:
                    o['with'] = d['with']
        if d.get('fuse'):
            self.fused += [(o, None, None, None) for o in self.sc.objects if o not in before and o.type == 'MESH']
