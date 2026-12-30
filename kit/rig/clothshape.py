import math
import bpy
import numpy as np
from mathutils import Vector
from scipy.spatial import cKDTree


def mesh_arrays(o):
    me = o.data
    n = len(me.vertices)
    P = np.zeros(n * 3)
    N = np.zeros(n * 3)
    me.vertices.foreach_get('co', P)
    me.vertices.foreach_get('normal', N)
    W = {g.name: np.zeros(n) for g in o.vertex_groups}
    gi = {g.index: g.name for g in o.vertex_groups}
    for v in me.vertices:
        for g in v.groups:
            W[gi[g.group]][v.index] = g.weight
    return P.reshape(-1, 3), N.reshape(-1, 3), W


def sm(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


def lin(c):
    c = np.asarray(c, float) / 255
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def uv_metres(o, tile):
    """UVs at the same scale everywhere, `tile` metres to one copy of the picture (the library's surfaces repeat)"""
    bpy.ops.object.select_all(action='DESELECT')
    o.select_set(True)
    bpy.context.view_layer.objects.active = o
    if not o.data.uv_layers:
        o.data.uv_layers.new(name='UVMap')
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.uv.smart_project(angle_limit=math.radians(60), island_margin=0.0)
    bpy.ops.uv.average_islands_scale()
    bpy.ops.object.mode_set(mode='OBJECT')
    me = o.data
    uv = me.uv_layers.active.data
    a3 = auv = 0.0
    for p in me.polygons:
        a3 += p.area
        q = [uv[li].uv for li in p.loop_indices]
        auv += abs(sum(q[i].x * q[i - 1].y - q[i - 1].x * q[i].y for i in range(len(q)))) / 2
    f = math.sqrt(a3 / max(auv, 1e-12)) / tile
    for d in uv:
        d.uv = d.uv * f


PUSH_MAX = 0.03


def follow_weights(o, pc):
    if pc.get('over') and pc.get('follow'):
        so_ = bpy.data.objects['part_' + pc['over']]
        SP_ = np.array([v.co for v in so_.data.vertices])
        _, jn_ = cKDTree(SP_).query(np.array([v.co for v in o.data.vertices]))
        sg_ = {g.index: g.name for g in so_.vertex_groups}
        for g in list(o.vertex_groups):
            o.vertex_groups.remove(g)
        for g in so_.vertex_groups:
            o.vertex_groups.new(name=g.name)
        for i, j in enumerate(jn_):
            for x in so_.data.vertices[j].groups:
                o.vertex_groups[sg_[x.group]].add([i], x.weight, 'REPLACE')


def move_weights(o, pc):
    for pre, to in pc['reweight'].items():
        tg = o.vertex_groups.get(to) or o.vertex_groups.new(name=to)
        for g in [g for g in o.vertex_groups if g.name.startswith(pre)]:
            for v in o.data.vertices:
                w = next((x.weight for x in v.groups if x.group == g.index), 0)
                if w:
                    tg.add([v.index], w + next((x.weight for x in v.groups if x.group == tg.index), 0), 'REPLACE')
                    g.remove([v.index])


def edge_table(bm):
    rows, cols, rim, rnb = [], [], set(), {}
    for e in bm.edges:
        a, b = e.verts[0].index, e.verts[1].index
        if len(e.link_faces) == 1:
            rim |= {a, b}
            rnb.setdefault(a, []).append(b)
            rnb.setdefault(b, []).append(a)
        rows += [a, b]
        cols += [b, a]
    keep = np.array([(i not in rim) or (r in rnb.get(i, ())) for i, r in zip(rows, cols)])
    return cols, keep, rows


def vn(P, F):
    n = np.zeros_like(P)
    fn = np.cross(P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]])
    for i in range(3):
        np.add.at(n, F[:, i], fn)
    return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)


def lay_spikes(A, NS, PS, Q, kd_, lift, lone, pc):
    thr_ = float(pc.get('spike_mm', 3)) / 1000
    for _ in range(int(pc.get('despike', 6) if pc.get('smooth', 6) else pc.get('despike', 0))):
        M_ = A @ Q
        dS_, j0_ = kd_.query(Q)
        sp_ = (np.linalg.norm(Q - M_, axis=1) > thr_) & ~lone
        if not sp_.any():
            break
        Q[sp_] = M_[sp_]
        _, j0_ = kd_.query(Q)
        d1_ = ((Q - PS[j0_]) * NS[j0_]).sum(1)
        Q += NS[j0_] * np.maximum(0, lift - d1_)[:, None]


def hang_cloth(A, Q, lone, pc):
    col_ = np.round(Q[:, 0] / 0.01).astype(int)
    for c_ in np.unique(col_):
        ix_ = np.nonzero(col_ == c_)[0]
        ix_ = ix_[np.argsort(-Q[ix_, 2])]
        Q[ix_, 1] = np.minimum.accumulate(Q[ix_, 1])
    for _ in range(int(pc.get('hang_smooth', 4))):
        Q[:, 1] = np.where(lone, Q[:, 1], 0.5 * Q[:, 1] + 0.5 * (A @ Q)[:, 1])


def lay_cloth(Q0_, PS, NS, A, lift, lone, pc, tri):
    """the cloth over one shape of the skin: off it by `lift`, smoothed `smooth` times so it bridges the hollows (it
    is stretched over the skin, not shrunk onto it), pushed back out wherever it came nearer than its lift"""
    kd_ = cKDTree(PS)
    Q = Q0_ + vn(Q0_, tri) * lift[:, None]
    for _ in range(pc.get('smooth', 6)):
        Q = np.where(lone[:, None], Q, 0.5 * Q + 0.5 * (A @ Q))
        for _ in range(2):
            _, j = kd_.query(Q, k=6)
            d = ((Q[:, None, :] - PS[j]) * NS[j]).sum(2).min(1)
            Q += NS[j[:, 0]] * np.clip(lift - d, 0, PUSH_MAX)[:, None]
    lay_spikes(A, NS, PS, Q, kd_, lift, lone, pc)
    if pc.get('hang'):
        hang_cloth(A, Q, lone, pc)
    return Q


def frame(axis):
    a = np.asarray(axis, float)
    a = a / np.linalg.norm(a)
    t = np.array([1.0, 0, 0]) if abs(a[0]) < 0.9 else np.array([0, 1.0, 0])
    u = np.cross(a, t)
    u /= np.linalg.norm(u)
    return a, u, np.cross(a, u)


def ring_faces(nr, ns, cap0=True, cap1=True, nv0=0):
    F = [
        [i * ns + k, i * ns + (k + 1) % ns, (i + 1) * ns + (k + 1) % ns, (i + 1) * ns + k]
        for i in range(nr - 1)
        for k in range(ns)
    ]
    if cap0:
        F.append([k for k in range(ns)][::-1])
    if cap1:
        F.append([(nr - 1) * ns + k for k in range(ns)])
    return F


def surfaces_under(dg_, fs_, pc, vs_):
    for o_ in bpy.data.objects:
        if o_.type == 'MESH' and (
            (o_.name.startswith('part_') and o_.name[5:].startswith(tuple(pc['onto'])))
            or (o_.name == 'body' and 'body' in pc['onto'])
        ):
            e_ = o_.evaluated_get(dg_)
            me_ = e_.to_mesh()
            b0_ = len(vs_)
            vs_ += [(o_.matrix_world @ v.co)[:] for v in me_.vertices]
            fs_ += [[b0_ + i for i in q.vertices] for q in me_.polygons]
            e_.to_mesh_clear()
    return fs_, vs_


def shown_armatures():
    mods = [m_ for o_ in bpy.data.objects if o_.type == 'MESH' for m_ in o_.modifiers]
    return [m_ for m_ in mods if m_.type == 'ARMATURE' and m_.show_viewport]


def lift_line(Cc, LN_, bt_, flat_r, gp_, keep):
    moved_ = 0
    for i_ in range(len(Cc)):
        loc_, nrm_, _, _ = bt_.find_nearest(Vector(Cc[i_]), 0.15)
        if loc_ is None:
            continue
        if keep:
            LN_[i_] = np.array(nrm_)
        need_ = flat_r[i_] + gp_
        if np.dot(Cc[i_] - np.array(loc_), np.array(nrm_)) < need_:
            Cc[i_] = np.array(loc_) + np.array(nrm_) * need_
            moved_ += 1
    return moved_


def settle_line(Cc, flat_r, bt_, gp_, pc):
    LN_ = {}
    moved_ = 0
    for it_ in range(3):
        moved_ += lift_line(Cc, LN_, bt_, flat_r, gp_, it_ == 2)
        if it_ < 2:
            Cc[1:-1] = 0.25 * Cc[:-2] + 0.5 * Cc[1:-1] + 0.25 * Cc[2:]
    for _ in range(int(pc.get('fair', 0)) if pc.get('lay') else 0):
        Cc[1:-1] = 0.25 * Cc[:-2] + 0.5 * Cc[1:-1] + 0.25 * Cc[2:]
        lift_line(Cc, LN_, bt_, flat_r, gp_, True)
    return LN_, moved_


def eased_normals(N0_):
    out = []
    for i_ in range(len(N0_)):
        m_ = N0_[max(0, i_ - 3) : i_ + 4].sum(0)
        out.append(m_ / max(np.linalg.norm(m_), 1e-9))
    return out


def lay_tube(C, flat, lay_n_, pc):
    from mathutils.bvhtree import BVHTree

    offm_ = shown_armatures()
    for m_ in offm_:
        m_.show_viewport = False
    bpy.context.view_layer.update()
    dg_ = bpy.context.evaluated_depsgraph_get()
    vs_, fs_ = [], []
    fs_, vs_ = surfaces_under(dg_, fs_, pc, vs_)
    if fs_:
        bt_ = BVHTree.FromPolygons(vs_, fs_)
        gp_ = float(pc.get('gap', 0.004))
        Cc = np.array([c for c, _ in C])
        Cr = np.array([r for _, r in C])
        LN_, moved_ = settle_line(Cc, Cr * min(1.0, float(flat)), bt_, gp_, pc)
        C = [(Cc[i_], Cr[i_]) for i_ in range(len(Cc))]
        if pc.get('lay') and float(flat) < 1.0 and len(LN_) == len(Cc):
            lay_n_ = eased_normals(np.array([LN_[i_] for i_ in range(len(Cc))]))
        print('%s: laid onto %s, %d points taken out to their surface' % (pc['name'], ', '.join(pc['onto']), moved_))
    for m_ in offm_:
        m_.show_viewport = True
    bpy.context.view_layer.update()
    return C, lay_n_


def share_skirt(gl, gp, gr, kw_, lg_, v, w_):
    tot = w_['L'] + w_['R'] + (kw_['L'] + kw_['R'] if lg_ else 0.0)
    if tot > 0.95:
        sc_ = 0.95 / tot
        w_ = {k: w * sc_ for k, w in w_.items()}
        kw_ = {k: w * sc_ for k, w in kw_.items()}
        tot = 0.95
    gp.add([v.index], 1 - tot, 'REPLACE')
    if w_['L'] > 0:
        gl.add([v.index], w_['L'], 'REPLACE')
    if w_['R'] > 0:
        gr.add([v.index], w_['R'], 'REPLACE')
    return kw_, w_


def panel_faces(base, nc, nr, side):
    F = []
    for i in range(nr - 1):
        for k in range(nc):
            a, b = base + i * (nc + 1) + k, base + i * (nc + 1) + k + 1
            q = [a, b, b + nc + 1, a + nc + 1]
            F.append(q if side < 0 else q[::-1])
    return F


def gown_weights(fol, lg_, rmp, t, th, v, zkn_):
    fr_ = 0.5 * (1 + math.cos(th))
    rb_ = float(lg_.get('ramp_back', 1.8))
    sb_ = float(lg_.get('split_back', 0.15))
    rmv_ = rb_ + (rmp - rb_) * fr_
    spv_ = sb_ + (float(lg_.get('split', 0.06)) - sb_) * fr_
    sL_ = float(sm((v.co.x + spv_) / (2 * spv_)))
    leg_ = fol * float(sm(t * rmv_))
    w_ = {'L': leg_ * sL_, 'R': leg_ * (1 - sL_)}
    kw_ = {}
    for s_ in 'LR':
        k_ = float(lg_.get('knee', 1.0)) * float(sm((zkn_[s_] - v.co.z) / float(lg_.get('band', 0.1))))
        kw_[s_] = w_[s_] * k_
        w_[s_] *= 1 - k_
    return kw_, w_
