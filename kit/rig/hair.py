import math
from types import SimpleNamespace
import numpy as np

HAIR_BONE = 'hair.%d.%d'


def sm(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


def hairline_z(P, L, hl=None):
    """the hairline's height at each point's angle round the head (0 at the face, 180 at the nape)"""
    hl = hl or {}
    rz = max(L.top - L.brow, 0.05)
    ph = np.degrees(np.arctan2(np.abs(P[:, 0]), -(P[:, 1] - L.cy)))
    A = [0, 35, 62, 80, 100, 118, 145, 180]
    Z = [
        L.brow + hl.get('front', 0.55) * rz,
        L.brow + hl.get('front', 0.55) * rz * 0.9,
        L.brow + hl.get('temple', 0.3) * rz,
        L.brow + 0.12 * rz,
        L.brow + 0.08 * rz,
        L.nose,
        L.mouth,
        L.chin - 0.015,
    ]
    return np.interp(ph, A, Z)


def scalp_mask(P, L, Wf, hl=None, N=None):
    """the points of the skin hair grows from: above the hairline (front over the forehead, lower at the temples, over
    the ears, down to the nape), on the head or the neck's top. Used by the builder and the check alike"""
    zl = hairline_z(P, L, hl)
    head = Wf('head', 'neck') > 0.5
    C = np.array([0.0, L.cy, L.brow])
    D = P - C
    dd = np.linalg.norm(D, axis=1)
    out = (
        (dd > 0.75 * min(L.rx, L.ry)) & ((N * D).sum(1) > 0.2 * dd) if N is not None else (dd > 0.75 * min(L.rx, L.ry))
    )
    return head & (P[:, 2] > zl) & (P[:, 2] > L.chin - 0.04) & out


def strand_texture(path, root, tip, shine, seed, n=(512, 1024), root_shade=0.35):
    """a lock's picture (RGBA): fine strands running its length (v), each its own shade and length, see-through between
    them and at the wispy tip, darker at the root, with a soft highlight band where light catches the lock's curve.
    Real hair reads as strands, not a solid noodle (the reference photo)"""
    from PIL import Image

    rng = np.random.default_rng(seed)
    w, h = n
    v = np.linspace(0, 1, h)[:, None]
    u = np.arange(w)[None, :]
    A = np.zeros((h, w))
    S = np.zeros((h, w))
    for _k in range(int(w * 0.32)):
        x0 = rng.normal(0.5, 0.2) * w
        sway = rng.normal(0, 0.012 * w)
        f = rng.uniform(2, 5)
        ph = rng.uniform(0, 6.28)
        L_ = rng.uniform(0.55, 1.0)
        wd = rng.uniform(1.0, 3.2) * (w / 512)
        xc = (
            x0 + sway * np.sin(v * f + ph) + (v**2) * rng.normal(0, 0.03 * w)
        )
        prof = np.exp(-(((u - xc) / wd) ** 2)) * np.clip((L_ - v) / 0.18, 0, 1)
        A = np.maximum(A, prof * rng.uniform(0.75, 1.0))
        S += prof * rng.normal(0, 1)
    A = np.maximum(
        A, np.clip(1.0 - v / 0.22, 0, 1) * np.exp(-(((u - w / 2) / (0.36 * w)) ** 6))
    )
    edge = np.exp(-(((u - w / 2) / (0.47 * w)) ** 8))
    A *= edge
    base = np.array(root, float) * (1 - v[..., None]) + np.array(tip, float) * v[..., None]
    sh = np.clip(S / (np.abs(S).max() + 1e-6), -1, 1)
    c = base * (1 + 0.22 * sh[..., None])
    band = np.exp(-(((v - 0.3 - 0.04 * np.sin(u / w * 9 + 1)) / 0.08) ** 2)) * (0.55 + 0.45 * (sh > 0))
    c = c * (1 - 0.5 * band[..., None]) + np.array(shine, float) * 0.5 * band[..., None]
    c *= (1 - root_shade * np.exp(-v / 0.08))[..., None]
    rgba = np.dstack([np.clip(c, 0, 255), np.clip(A * 255, 0, 255)]).astype(np.uint8)
    Image.fromarray(rgba, 'RGBA').save(path)


def turn_lock(bang, d, fall, p, s, tgt, tie, tied):
    if tie and not tied:
        dv = tgt - p
        if np.linalg.norm(dv) < 0.02:
            tied = True
            d = np.array([0, 0.45, -0.9])
            d /= np.linalg.norm(d)
        else:
            d = 0.7 * d + 0.3 * dv / np.linalg.norm(dv)
    else:
        g = min(0.2, 0.02 + s * (0.9 if not bang else 2.0))
        d = d * (1 - g) + fall * g
    return d, tied


def scatterer(NB, PB, ar, rng, tri):
    def scatter(n, mind):
        k = rng.choice(len(tri), size=n * 8, p=ar / ar.sum())
        a_ = rng.random((n * 8, 2))
        fl = a_.sum(1) > 1
        a_[fl] = 1 - a_[fl]
        T = np.array(tri)[k]
        P_ = PB[T[:, 0]] * (1 - a_.sum(1))[:, None] + PB[T[:, 1]] * a_[:, :1] + PB[T[:, 2]] * a_[:, 1:]
        N_ = NB[T[:, 0]] * (1 - a_.sum(1))[:, None] + NB[T[:, 1]] * a_[:, :1] + NB[T[:, 2]] * a_[:, 1:]
        N_ /= np.linalg.norm(N_, axis=1)[:, None]
        pick = []
        for i in range(len(P_)):
            if not pick or np.min(np.linalg.norm(P_[pick] - P_[i], axis=1)) > mind:
                pick.append(i)
            if len(pick) >= n:
                break
        return P_[pick], N_[pick]

    return scatter


def cap_weights(L, Pv, ob):
    wh = sm((Pv[:, 2] - (L.chin - 0.03)) / 0.07)
    wc = sm(((L.chin - 0.06) - Pv[:, 2]) / 0.06)
    wn = np.clip(1 - wh - wc, 0, 1)
    for bn, w in (('head', wh), ('neck', wn), ('chest', wc)):
        g = ob.vertex_groups.new(name=bn)
        for i in np.nonzero(w > 0.001)[0]:
            g.add([int(i)], float(w[i]), 'REPLACE')


def lock_weights(V, VL, VS, lines, lock_chain, nb, ob, seg):
    W_ = {}

    def wadd(bn, i, w):
        if w > 0.001:
            W_.setdefault(bn, []).append((i, w))

    for i in range(len(V)):
        li = VL[i]
        d = VS[i]
        if li >= len(lines) or lock_chain[li] not in seg:
            wadd('head', i, 1.0)
            continue
        c = lock_chain[li]
        sL_ = seg[c]
        wr = sm(d / 0.03)
        f = np.interp(d, sL_, np.arange(len(sL_)))
        k = int(min(nb - 1, max(0, math.floor(f))))
        fr = float(np.clip(f - k, 0, 1))
        wadd('head', i, 1 - wr)
        if k + 1 < nb:
            wadd(HAIR_BONE % (c, k), i, wr * (1 - fr))
            wadd(HAIR_BONE % (c, k + 1), i, wr * fr)
        else:
            wadd(HAIR_BONE % (c, k), i, wr)
    for bn, lst in W_.items():
        g = ob.vertex_groups.new(name=bn)
        for i, w in lst:
            g.add([int(i)], float(w), 'REPLACE')


def add_chains(Vector, bpy, nb, paths, sk):
    prev_mode = sk.mode
    bpy.ops.object.mode_set(mode='EDIT')
    eb = sk.data.edit_bones
    inv = sk.matrix_world.inverted()
    for c, P_ in enumerate(paths):
        if P_ is None:
            continue
        par = eb['head']
        for k in range(nb + 1):
            b = eb.new(HAIR_BONE % (c, k))
            h_ = Vector(P_[k])
            tl = Vector(P_[k + 1]) if k < nb else h_ + (h_ - Vector(P_[k - 1])) * 0.35
            b.head, b.tail = inv @ h_, inv @ tl
            b.parent = par
            b.use_connect = False
            b.use_deform = k < nb
            par = b
    bpy.ops.object.mode_set(mode='OBJECT' if prev_mode != 'EDIT' else prev_mode)
    seg = {
        c: np.r_[0, np.cumsum(np.linalg.norm(np.diff(P_, axis=0), axis=1))]
        for c, P_ in enumerate(paths)
        if P_ is not None
    }
    return seg


def write_uvs(UV, me, uvl):
    for p_ in me.polygons:
        for li_ in p_.loop_indices:
            u_, v_ = UV[me.loops[li_].vertex_index]
            uvl.data[li_].uv = (u_, v_)


def cap_uvs(L, o):
    uvc = o.data.uv_layers.new(name='hair') if 'hair' not in o.data.uv_layers else o.data.uv_layers['hair']
    o.data.uv_layers.active = uvc
    for p_ in o.data.polygons:
        for li_ in p_.loop_indices:
            q_ = o.data.vertices[o.data.loops[li_].vertex_index].co
            uvc.data[li_].uv = (
                math.atan2(q_.x, -(q_.y - L.cy)) / math.pi * 5.0,
                0.3 + 0.5 * (L.top - q_.z) / 0.3,
            )
    for u_ in list(o.data.uv_layers):
        if u_.name != 'hair':
            o.data.uv_layers.remove(u_)


def add_card(F, Q, UV, V, VL, VS, edge_, frames, li, rng, width):
    dQ = np.r_[0, np.cumsum(np.linalg.norm(np.diff(Q, axis=0), axis=1))]
    b0 = len(V)
    m = len(Q)
    A, O, X = frames(Q)
    w0 = width * (0.8 + 0.4 * rng.random())
    rng.random()
    for k in range(m):
        t = k / (m - 1)
        w_ = w0 * (0.8 + 0.2 * sm(t / 0.15)) * (1 - 0.55 * t**2)
        if edge_[li]:
            w_ *= 0.25 + 0.75 * sm(dQ[k] / 0.03)
        for j, (cx, up) in enumerate(((-1, 0), (0, 0.22), (1, 0))):
            V.append(Q[k] + X[k] * cx * w_ + O[k] * up * w_)
            UV.append((j / 2, t))
            VL.append(li)
            VS.append(dQ[k])
    F += [
        [b0 + i * 3 + j, b0 + i * 3 + j + 1, b0 + (i + 1) * 3 + j + 1, b0 + (i + 1) * 3 + j]
        for i in range(m - 1)
        for j in range(2)
    ]
    return F


def under_hair(bpy, pc):
    offm = [
        m_
        for o_ in bpy.data.objects
        if o_.type == 'MESH'
        for m_ in o_.modifiers
        if m_.type == 'ARMATURE' and m_.show_viewport
    ]
    for m_ in offm:
        m_.show_viewport = False
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    vs, fs = [], []
    for o_ in bpy.data.objects:
        if o_.type == 'MESH' and (
            o_.name == 'body'
            or (
                o_.name.startswith('part_')
                and not o_.get('hair')
                and not o_.name.startswith(tuple('part_' + h for h in pc.get('skip', [])))
            )
        ):
            e_ = o_.evaluated_get(dg)
            me_ = e_.to_mesh()
            b0 = len(vs)
            vs += [(o_.matrix_world @ v.co)[:] for v in me_.vertices]
            fs += [[b0 + i for i in q.vertices] for q in me_.polygons]
            e_.to_mesh_clear()
    for m_ in offm:
        m_.show_viewport = True
    return fs, vs


def cap_material(bpy, pc, tex0):
    mc = bpy.data.materials.new(pc['name'] + '_cap')
    mc.use_nodes = True
    bc = mc.node_tree.nodes['Principled BSDF']
    bc.inputs['Roughness'].default_value = 0.6
    capimg = bpy.data.images.load(tex0, check_existing=False)
    capimg.name = pc['name'] + '-cap-strands'
    capimg.alpha_mode = 'CHANNEL_PACKED'
    tc = mc.node_tree.nodes.new('ShaderNodeTexImage')
    tc.image = capimg
    mc.node_tree.links.new(tc.outputs['Color'], bc.inputs['Base Color'])
    return mc


def standoff(h, p):
    """how far a lock stands off what it lies on at p: tight at the crown (under a hat), full below the hat line"""
    return h.crown + (h.vol - h.crown) * float(sm((h.hatline - p[2]) / (0.6 * h.rz)))


def keep_out(h, p, bang=False, hug=True):
    """take p out of the skin, the clothes and the face"""
    loc, nrm, _, _ = h.bt.find_nearest(h.vector(p), 0.3)
    if loc is not None:
        loc, nrm = np.array(loc), np.array(nrm)
        off = float(np.dot(p - loc, nrm))
        need = standoff(h, p)
        if off < need or (hug and p[2] > h.L.brow + 0.3 * h.rz and off < need + 0.03):
            p = loc + nrm * need
    yb = h.L.nose_y + 0.55 * (h.L.cy - h.L.nose_y)
    if (not bang) and abs(p[0]) < h.L.hx + 0.04 and h.L.chin - 0.03 < p[2] < h.L.brow + 0.02 and p[1] < yb:
        p = p.copy()
        p[1] = yb
        if abs(p[0]) < h.fx:
            p[0] = math.copysign(h.fx, p[0] if abs(p[0]) > 1e-4 else 1.0)
    if bang and abs(p[0]) < h.fx and p[2] < h.L.brow + 0.004 and p[1] < h.L.cy:
        p = p.copy()
        p[2] = h.L.brow + 0.004
    return p


def reach(h, r):
    """how far below the chin a lock from root r falls: the back's length behind, the sides', the face-framing's in front; shorter at the crown (layers)"""
    ph = math.degrees(math.atan2(abs(r[0]), -(r[1] - h.L.cy)))
    base = float(np.interp(ph, [0, 50, 100, 180], [h.front_l, h.front_l * 0.5 + h.sides_l * 0.5, h.sides_l, h.length]))
    up = float(sm((r[2] - h.L.brow) / h.rz))
    return base * (1 - h.layers * 0.5 * up) + (r[2] - h.L.chin)


def start_dir(h, r, n):
    """the way a lock leaves its root: away from the parting, down the head, combed back at the front"""
    if h.tie:
        d = np.asarray(h.ev(h.tie['at']), float) - r
    else:
        if h.part == 'none':
            side = np.array([0.0, 0.6, 0.0])
        else:
            x0 = 0.0 if h.part == 'middle' else h.px
            side = np.array(
                [
                    math.copysign(1.0, r[0] - x0 if abs(r[0] - x0) > 0.004 else (1 if h.rng.random() > 0.5 else -1)),
                    0,
                    0,
                ]
            )
        front = float(sm((h.L.cy - r[1]) / (0.6 * h.L.ry)))
        d = (
            side * 0.9 + np.array([0, 0.55 * front + 0.3, -0.45 * (1 - 0.5 * front) - 0.7 * (1 - max(n[2], 0))])
        )
    d = d - n * np.dot(d, n)
    return d / (np.linalg.norm(d) + 1e-9)


def grow(h, r, n, ln, bang=False):
    """a lock's line from root r (normal n), `ln` metres long, laid over the scalp and falling under its weight,
    then smoothed (a stepped line read as a zigzag on every lock, 11-14) and kept out again"""
    st = 0.006
    P = [r + n * 0.002]
    d = start_dir(h, r, n) if not bang else np.array([math.copysign(0.3, r[0] - h.px), -0.9, -0.2])
    tied = False
    s = 0.0
    tgt = np.asarray(h.ev(h.tie['at']), float) if h.tie else None
    fall = np.array([0, 0.3 * float(sm((h.L.cy + 0.02 - r[1]) / 0.06)), -1.0])
    fall /= np.linalg.norm(fall)
    while s < ln:
        p = P[-1]
        d, tied = turn_lock(bang, d, fall, p, s, tgt, h.tie, tied)
        d /= np.linalg.norm(d)
        q = p + d * st
        if not (h.tie and not tied and np.linalg.norm(q - tgt) < 0.03):
            q = keep_out(h, q, bang)
        d = (q - p) / (np.linalg.norm(q - p) + 1e-9)
        P.append(q)
        s += st
    P = np.array(P)
    for _it in range(6):
        P[1:-1] = 0.25 * P[:-2] + 0.5 * P[1:-1] + 0.25 * P[2:]
        P[1:] = np.array([keep_out(h, q, bang) for q in P[1:]])
    return P


def resample(P, m):
    sL = np.r_[0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]
    t = np.linspace(0, sL[-1], m)
    return np.stack([np.interp(t, sL, P[:, k]) for k in range(3)], 1), sL[-1]


def frames(h, Q):
    """a twist-free frame down the line: tangent, the way out of the head (from the skin beneath), and across"""
    A = np.gradient(Q, axis=0)
    A /= np.linalg.norm(A, axis=1)[:, None] + 1e-9
    O = []
    for q in Q:
        c_ = h.head_c if q[2] > h.L.chin else np.array([0.0, h.L.cy + 0.02, q[2]])
        O.append((q - c_) / (np.linalg.norm(q - c_) + 1e-9))
    O = np.array(O)
    for _it in range(4):
        O[1:-1] = 0.25 * O[:-2] + 0.5 * O[1:-1] + 0.25 * O[2:]
    O -= A * np.sum(O * A, 1)[:, None]
    O /= np.linalg.norm(O, axis=1)[:, None] + 1e-9
    return A, O, np.cross(A, O)


def lead(h, Q):
    a_ = Q[1] - Q[0]
    a_ /= np.linalg.norm(a_) + 1e-9
    return np.vstack([keep_out(h, Q[0] - a_ * 0.02), Q])


def make_cap(K, L, pc, sel, soft_hl, tex0):
    bpy, bmesh, PB = K['bpy'], K['bmesh'], K['PB']
    o = K['body'].copy()
    o.data = K['body'].data.copy()
    o.name = o.data.name = 'part_' + pc['name'] + '_cap'
    K['sc'].collection.objects.link(o)
    for k in list(o.keys()):
        del o[k]
    bm = bmesh.new()
    bm.from_mesh(o.data)
    bm.verts.ensure_lookup_table()
    csel = sel.copy()
    if (
        soft_hl > 0
    ):
        ph_c = np.degrees(np.arctan2(np.abs(PB[:, 0]), -(PB[:, 1] - L.cy)))
        csel &= ~((PB[:, 2] - hairline_z(PB, L, pc.get('hairline')) < soft_hl) & (ph_c < 100))
    bmesh.ops.delete(
        bm,
        geom=[f for f in bm.faces if not all(csel[v.index] for v in f.verts)]
        if soft_hl > 0
        else [f for f in bm.faces if not any(sel[v.index] for v in f.verts)],
        context='FACES',
    )
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context='VERTS')
    for v in bm.verts:
        v.co += v.normal * 0.0035
    bm.to_mesh(o.data)
    bm.free()
    o.data.update()
    cap_uvs(L, o)
    mc = cap_material(bpy, pc, tex0)
    o.data.materials.clear()
    o.data.materials.append(mc)
    K['bind'](o)
    o['hair'] = 1
    for m_ in [m_ for m_ in o.modifiers if m_.type != 'ARMATURE']:
        o.modifiers.remove(m_)
    return o


def guide_waves(h, guides, curl, wave):
    GW = []
    amp, wl = float(wave.get('amp', 0.0)), float(wave.get('len', 0.1))
    for g in guides:
        Qg, lg = resample(g, 40)
        A, O, X = frames(h, Qg)
        sL = np.linspace(0, lg, 40)
        ph0 = h.rng.random() * 6.283
        ramp = sm((sL - 0.03) / 0.1) * np.where(Qg[:, 2] < h.hatline, 1.0, 0.25)
        w_ = 2 * np.pi * sL / wl + ph0
        GW.append(X * (amp * ramp * np.sin(w_))[:, None] + O * (curl * amp * ramp * np.cos(w_))[:, None])
    return GW


def follow_guide(h, GR, GW, clump, guides, nrm, root, tip_spread):
    gi = int(np.argmin(np.linalg.norm(GR - root, axis=1)))
    g = guides[gi]
    m = min(len(g), max(8, int(len(g) * (0.78 + 0.22 * h.rng.random()))))
    Q = g[:m].copy()
    off = root + nrm * 0.0015 - Q[0]
    t = np.linspace(0, 1, m)[:, None]
    Q = Q + off * (1 - clump * sm(t * 1.3) * (1 - tip_spread * sm((t - 0.6) / 0.4)))
    Q, _ = resample(Q, 40)
    Q = Q + GW[gi][:40] * (m / len(g))
    Q[1:] = np.array([keep_out(h, q) for q in Q[1:]])
    for _it in range(2):
        Q[1:-1] = 0.25 * Q[:-2] + 0.5 * Q[1:-1] + 0.25 * Q[2:]
        Q[1:] = np.array([keep_out(h, q) for q in Q[1:]])
    return Q


def lock_material(bpy, pc, tex):
    mt = bpy.data.materials.new(pc['name'])
    mt.use_nodes = True
    mt.use_backface_culling = False
    nt = mt.node_tree
    b = nt.nodes['Principled BSDF']
    b.inputs['Roughness'].default_value = float(pc.get('rough', 0.5))
    tn = nt.nodes.new('ShaderNodeTexImage')
    tn.image = bpy.data.images.load(tex)
    nt.links.new(tn.outputs['Color'], b.inputs['Base Color'])
    cut = nt.nodes.new('ShaderNodeMath')
    cut.operation = 'GREATER_THAN'
    cut.inputs[1].default_value = 0.4
    nt.links.new(tn.outputs['Alpha'], cut.inputs[0])
    nt.links.new(cut.outputs[0], b.inputs['Alpha'])
    return mt


def add_hair_chains(K, GR, V, VL, VS, chains, guides, lines, ob, pc, rng):
    bpy, Vector = K['bpy'], K['Vector']
    nb = int(pc.get('chain_bones', 4))
    GRn = np.array(GR)
    nc = min(chains, len(GRn))
    cen = GRn[rng.choice(len(GRn), nc, replace=False)]
    for _it in range(12):
        lab = np.argmin(np.linalg.norm(GRn[:, None] - cen[None], axis=2), axis=1)
        cen = np.array([GRn[lab == c].mean(0) if np.any(lab == c) else cen[c] for c in range(nc)])
    paths = []
    for c in range(nc):
        gs = [resample(guides[i], 24)[0] for i in np.nonzero(lab == c)[0]]
        if not gs:
            paths.append(None)
            continue
        P_, lp = resample(np.mean(gs, axis=0), nb + 1)
        paths.append(P_)
    sk = K['skel']
    bpy.context.view_layer.objects.active = sk
    seg = add_chains(Vector, bpy, nb, paths, sk)
    lock_chain = [int(lab[int(np.argmin(np.linalg.norm(GRn - Q[0], axis=1)))]) for Q in lines]
    lock_weights(V, VL, VS, lines, lock_chain, nb, ob, seg)
    ob['hair_chains'] = nc
    print('%s: %d chains of %d bones' % (ob.name, nc, nb))


def fine_starts(L, R0, count, pc, soft_hl):
    edge_ = np.zeros(len(R0), bool)
    if soft_hl <= 0:
        return edge_
    ph_ = np.degrees(np.arctan2(np.abs(R0[:, 0]), -(R0[:, 1] - L.cy)))
    edge_ = (R0[:, 2] - hairline_z(R0, L, pc.get('hairline')) < soft_hl) & (ph_ < 100)
    edge_[count:] = False
    print('%s: %d locks at the hairline start fine' % ('part_' + pc['name'], int(edge_.sum())))
    return edge_


def build(pc, K):
    """pc: the piece; K: dress.py's world (bpy, bmesh, body, skel, PB, NB, WB, wsum, L, J, ev, lin, sc, out, bind)"""
    bpy, Vector = K['bpy'], K['Vector']
    from mathutils.bvhtree import BVHTree
    import os

    L, PB, NB, ev = K['L'], K['PB'], K['NB'], K['ev']
    Wf = K['wsum'](K['WB'], len(PB))
    rng = np.random.default_rng(int(pc.get('seed', 3)))
    root_c = pc.get('colour', [92, 52, 30])
    tip_c = pc.get('tip', [int(c * 1.35) for c in root_c])
    shine_c = pc.get('shine', [min(255, int(c * 1.9) + 30) for c in root_c])
    length, sides_l, front_l = float(pc.get('length', 0.36)), float(pc.get('sides', 0.28)), float(pc.get('front', 0.16))
    bangs = float(pc.get('bangs', 0.0))
    part = pc.get('part', 'side')
    px = float(pc.get('part_x', 0.025))
    vol, crown = float(pc.get('volume', 0.022)), float(pc.get('crown', 0.008))
    wave = pc.get('wave', {'amp': 0.010, 'len': 0.09})
    curl = float(pc.get('curl', 0.0))
    NL, NG = int(pc.get('locks', 240)), int(pc.get('guides', 44))
    clump = float(pc.get('clump', 0.35))
    width, layers = float(pc.get('width', 0.026)), float(pc.get('layers', 0.35))
    tie = pc.get('tie')
    rz = max(L.top - L.brow, 0.05)
    tip_spread, soft_hl = float(pc.get('tip_spread', 0.0)), float(pc.get('soft_hairline', 0.0))
    hatline = L.brow + 0.25 * rz

    sel = outside(
        PB,
        NB,
        scalp_mask(PB, L, Wf, pc.get('hairline'), NB),
        BVHTree.FromObject(K['body'], bpy.context.evaluated_depsgraph_get()),
        Vector,
    )
    tex0 = os.path.join(K['out'], 'tex', pc['name'] + '-strands.png')
    strand_texture(tex0, root_c, tip_c, shine_c, int(pc.get('seed', 3)), root_shade=float(pc.get('root_shade', 0.35)))
    cap = make_cap(K, L, pc, sel, soft_hl, tex0)

    fs, vs = under_hair(bpy, pc)
    bpy.context.view_layer.update()
    bt = BVHTree.FromPolygons(vs, fs)
    fx = 0.8 * L.hx + width
    h = SimpleNamespace(L=L, bt=bt, crown=crown, ev=ev, front_l=front_l, hatline=hatline, layers=layers, length=length)
    h.fx, h.part, h.px, h.rng, h.rz, h.sides_l, h.tie, h.vol = fx, part, px, rng, rz, sides_l, tie, vol
    h.head_c, h.vector = np.array([0, L.cy, L.brow]), Vector

    tri = [
        t for t in K['BTRI'] if sel[t].sum() >= 2
    ]
    ar = np.array([np.linalg.norm(np.cross(PB[t[1]] - PB[t[0]], PB[t[2]] - PB[t[0]])) / 2 for t in tri])
    scalp_area = float(ar.sum())

    scatter = scatterer(NB, PB, ar, rng, tri)

    GP, GN = scatter(NG, math.sqrt(scalp_area / NG) * 0.7)
    RP, RN = scatter(NL, math.sqrt(scalp_area / NL) * 0.6)
    guides = [grow(h, GP[i], GN[i], max(reach(h, GP[i]) * (0.9 + 0.2 * rng.random()), 0.04)) for i in range(len(GP))]
    bang_lines = []
    if bangs > 0:
        fr = [i for i in range(len(RP)) if RP[i][1] < L.cy - 0.55 * L.ry and abs(RP[i][0]) < 0.65 * L.hx]
        bang_lines = [grow(h, RP[i], RN[i], bangs * (0.8 + 0.4 * rng.random()), bang=True) for i in fr]

    GW = guide_waves(h, guides, curl, wave)
    GR = np.array([g[0] for g in guides])
    lines = [follow_guide(h, GR, GW, clump, guides, RN[i], RP[i], tip_spread) for i in range(len(RP))]
    bang_lines = [resample(b, 24)[0] for b in bang_lines]

    V, F, UV = [], [], []

    VL, VS = [], []
    allq = lines + bang_lines
    R0 = np.array([q[0] for q in allq])
    edge_ = fine_starts(L, R0, len(lines), pc, soft_hl)
    for li, Q in enumerate([lead(h, q) for q in allq]):
        F = add_card(F, Q, UV, V, VL, VS, edge_, lambda q: frames(h, q), li, rng, width)
    me = bpy.data.meshes.new('part_' + pc['name'])
    me.from_pydata([tuple(v) for v in V], [], F)
    me.validate()
    uvl = me.uv_layers.new(name='UVMap')
    write_uvs(UV, me, uvl)
    ob = bpy.data.objects.new('part_' + pc['name'], me)
    K['sc'].collection.objects.link(ob)
    me.materials.append(lock_material(bpy, pc, tex0))
    Pv = np.array(V)
    chains = int(pc.get('chains', 12 if length >= 0.2 else 0))
    if chains and K.get('skel') is not None:
        add_hair_chains(K, GR, V, VL, VS, chains, guides, lines, ob, pc, rng)
    else:
        cap_weights(L, Pv, ob)
    K['bind'](ob)
    ob['hair'] = 1
    print(
        '%s: %d locks (%d bangs) over %d scalp points, %d points'
        % (ob.name, len(lines) + len(bang_lines), len(bang_lines), int(sel.sum()), len(V))
    )
    return ob, cap


def outside(P, N, sel, tree, Vector):
    """only the scalp points seen from outside: a ray out along the normal meets no skin (the mouth's inside, the
    tongue and the back of the throat ride the head bone and passed every test of place, 11-14)"""
    keep = sel.copy()
    for i in np.nonzero(sel)[0]:
        if tree.ray_cast(Vector(P[i] + N[i] * 0.002), Vector(N[i]), 0.4)[0] is not None:
            keep[i] = False
    return keep


def coverage(P, N, sel, objs, bpy, Vector, reach=0.09):
    """the share of the scalp points `sel` with hair over them: a ray straight out from the skin meets a hair mesh
    within `reach`. Returns (share, missed points)"""
    from mathutils.bvhtree import BVHTree

    dg = bpy.context.evaluated_depsgraph_get()
    trees = [BVHTree.FromObject(o, dg) for o in objs]
    miss = []
    for i in np.nonzero(sel)[0]:
        p, n = Vector(P[i] - N[i] * 0.0005), Vector(N[i])
        if not any(t.ray_cast(p, n, reach)[0] is not None for t in trees):
            miss.append(i)
    tot = int(sel.sum())
    return (1 - len(miss) / max(tot, 1)), np.array(miss, int)
