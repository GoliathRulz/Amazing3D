import sys
import os
import json
import math
import re
import bpy
import numpy as np
from mathutils import Vector

BROW = 'brow.'
CHEEK = 'cheek.'
LIP_CORNER = 'lip_corner.'


argv = sys.argv[sys.argv.index('--') + 1 :]
src = argv[0]
rest_ = argv[1:]
spec_f = next((a for a in rest_ if a.endswith('.json')), None)
out = next((a for a in rest_ if a.endswith('.blend')), src)
FS = (json.load(open(spec_f)).get('face') or {}) if spec_f and os.path.exists(spec_f) else {}
SKIP = set(FS.get('skip', []))
bpy.ops.wm.open_mainfile(filepath=os.path.abspath(src))
sc = bpy.context.scene
body = sc.objects.get('body')
ao = next((o for o in sc.objects if o.type == 'ARMATURE'), None)
if body is None or ao is None or 'head' not in ao.data.bones:
    print('face: no head to rig (no body, armature or head bone)')
    sys.exit(0)
JOIN_ = [
    o
    for o in sc.objects
    if o.type == 'MESH'
    and o.parent == ao
    and o.parent_type == 'BONE'
    and o.parent_bone in ('head', 'jaw')
    and o.name.startswith('shape_')
    and not re.search(r'eye|lid|socket|pupil|iris|ear|horn|tooth|teeth|tusk|crown|hat|beak|bill', o.name, re.I)
    and o.data.materials
    and all(m in list(body.data.materials) for m in o.data.materials if m)
]
for o in JOIN_:
    bn_ = o.parent_bone
    mw_ = o.matrix_world.copy()
    o.parent = None
    o.matrix_world = mw_
    g_ = o.vertex_groups.new(name=bn_)
    g_.add(list(range(len(o.data.vertices))), 1.0, 'REPLACE')
    for m_ in list(o.modifiers):
        o.modifiers.remove(m_)
if JOIN_:
    bpy.ops.object.select_all(action='DESELECT')
    for o in JOIN_:
        o.select_set(True)
    body.select_set(True)
    bpy.context.view_layer.objects.active = body
    nm_ = [o.name for o in JOIN_]
    bpy.ops.object.join()
    body = bpy.context.view_layer.objects.active
    print('face: built head joined into the body as skin: %s (L653)' % ', '.join(nm_))
EB = {b.name: (ao.matrix_world @ b.head_local, ao.matrix_world @ b.tail_local) for b in ao.data.bones}
eyes = sorted([n for n in EB if n.startswith('eyeball')], key=lambda n: -EB[n][0].x)
if not eyes and 'jaw' not in EB:
    print('face: no eyes and no jaw on the head: nothing to rig')
    sys.exit(0)
FW, UP = Vector((0, -1, 0)), Vector((0, 0, 1))
sm = lambda t: np.clip(t, 0, 1) ** 2 * (3 - 2 * np.clip(t, 0, 1))
me = body.data
mw = body.matrix_world
P = np.array([tuple(mw @ v.co) for v in me.vertices])
NV = len(P)
gi = {g.index: g.name for g in body.vertex_groups}


def gw(name):
    w = np.zeros(NV)
    g = body.vertex_groups.get(name)
    if g is None:
        return w
    for v in me.vertices:
        for x in v.groups:
            if x.group == g.index:
                w[v.index] = x.weight
    return w


Wh, Wj = gw('head'), gw('jaw')
face_ = (Wh + Wj) > 1e-4


def nearest_skin(p, mask=None):
    m = face_ if mask is None else (face_ & mask)
    i = np.nonzero(m)[0]
    if not len(i):
        return None
    return Vector(P[i[np.argmin(((P[i] - np.array(p)) ** 2).sum(1))]])


def side_of(n):
    return ('L' if n.endswith('L') else 'R') if n[-1:] in ('L', 'R') else ('L' if EB[n][0].x > 0 else 'R')


found, missing, B = {}, [], []


def over(nm):
    o = FS.get(nm)
    return (Vector(o['at']), float(o.get('r', 0))) if isinstance(o, dict) and 'at' in o else (None, 0)


E = {}
for n in eyes:
    C = EB[n][0].copy()
    balls = [o for o in sc.objects if o.type == 'MESH' and o.parent == ao and o.parent_bone == n]
    r = 0.0
    for o in balls:
        bb = [o.matrix_world @ Vector(c) for c in o.bound_box]
        d = max((Vector(c) - C).length for c in bb) / math.sqrt(3)
        r = max(r, d)
    if r <= 0:
        r = (EB[n][1] - EB[n][0]).length
    pup = [o for o in balls if re.search('pupil|iris', o.name)]
    near = np.nonzero(face_ & (np.linalg.norm(P - np.array(C), axis=1) < 1.5 * r))[0]
    if pup:
        nrm = Vector(np.array([tuple(o.matrix_world @ v.co) for o in pup for v in o.data.vertices]).mean(0)) - C
    else:
        nrm = (Vector(P[near].mean(0)) - C) if len(near) else (EB[n][1] - EB[n][0])
    if nrm.length < 1e-9:
        nrm = FW.copy()
    nrm.normalize()
    ue = UP - nrm * UP.dot(nrm)
    ue = ue.normalized() if ue.length > 1e-6 else FW.cross(nrm).normalized()
    E[side_of(n)] = dict(C=C, r=r, n=nrm, up=ue, bone=n)
for sd in ('L', 'R'):
    if sd in E:
        continue
    C, r = over('eye.' + sd)
    if C is None or r <= 0:
        continue
    near = np.nonzero(face_ & (np.linalg.norm(P - np.array(C), axis=1) < 1.5 * r))[0]
    nrm = (Vector(P[near].mean(0)) - C) if len(near) else FW.copy()
    if nrm.length < 1e-9 or nrm.dot(FW) < 0:
        nrm = FW.copy()
    nrm.normalize()
    ue = UP - nrm * UP.dot(nrm)
    ue = ue.normalized() if ue.length > 1e-6 else FW.cross(nrm).normalized()
    E[sd] = dict(C=C, r=r, n=nrm, up=ue, bone=None)
cut = np.zeros(NV, bool)
if 'jaw' in EB and (Wj > 0.5).any():
    lo_ = np.nonzero(Wj > 0.5)[0]
    hi_ = np.nonzero(face_ & (Wj < 0.5))[0]
    if len(hi_):
        from mathutils.kdtree import KDTree

        kd = KDTree(len(hi_))
        for k, i in enumerate(hi_):
            kd.insert(Vector(P[i]), k)
        kd.balance()
        for i in lo_:
            if kd.find(Vector(P[i]))[2] < 1e-5:
                cut[i] = True
LCM = None
try:
    _a = body.data.attributes.get('lip_cut')
    if _a is not None and len(_a.data) == NV:
        LCM = np.zeros(NV, int)
        _a.data.foreach_get('value', LCM)
        LCM = LCM.astype(bool)
except Exception:
    LCM = None
M = {}
if LCM is not None and LCM.sum() >= 4:
    Q = P[LCM]
    f_ = Q[np.argmin(np.abs(Q[:, 0]) + 0.5 * (Q[:, 1] - Q[:, 1].min()))]
    M['front'] = Vector(f_)
    hw_ = np.abs(Q[:, 0]).max()
    for sd, sg in (('L', 1), ('R', -1)):
        q_ = Q[(Q[:, 0] * sg) > 0]
        if len(q_):
            M[sd] = Vector(q_[np.argmax(q_[:, 0] * sg)])
    M['w'] = float(hw_)
elif cut.sum() >= 4:
    ci = np.nonzero(cut)[0]
    Q = P[ci]
    f_ = Q[np.argmin(Q[:, 1])]
    M['front'] = Vector(f_)
    hw_ = np.abs(Q[:, 0]).max()
    for sd, sg in (('L', 1), ('R', -1)):
        q_ = Q[(Q[:, 0] * sg) > 0.3 * hw_]
        if len(q_):
            M[sd] = Vector(q_[np.argmax(q_[:, 1])])
    M['w'] = float(hw_)
elif 'jaw' in EB:
    h_, t_ = EB['jaw']
    M['front'] = t_.copy()
    M['w'] = 0.25 * (t_ - h_).length
for sd in ('L', 'R'):
    cp_h, _ = over(LIP_CORNER + sd)
    if cp_h is not None:
        M[sd] = cp_h
        if 'front' in M:
            M['w'] = max(float(M.get('w', 0.0)), abs(cp_h.x - M['front'].x))
if 'front' not in M and 'L' in M and 'R' in M:
    lu_, _ = over('lip_up')
    M['front'] = lu_.copy() if lu_ is not None else (M['L'] + M['R']) * 0.5
    M['w'] = 0.5 * abs(M['L'].x - M['R'].x)


def ball(c, R):
    return sm((R - np.linalg.norm(P - np.array(c), axis=1)) / max(0.5 * R, 1e-6))


def add(nm, par, h, t, f, srcs):
    if nm in SKIP:
        return
    if f is None or (f > 1e-3).sum() < 3:
        missing.append(nm)
        return
    B.append((nm, par, h, t, f, srcs))
    found[nm] = int((f > 1e-3).sum())


LIDS, LID_SKIN = {}, 0.15
for o in sc.objects:
    m_ = re.search(r'_lid(up|low)\.([LR])$', o.name) if o.type == 'MESH' else None
    if m_:
        LIDS.setdefault(m_.group(2), []).append(
            (o, 'lid_' + ('up' if m_.group(1) == 'up' else 'low') + '.' + m_.group(2))
        )
for sd in ('L', 'R'):
    e = E.get(sd)
    if not e:
        for nm in ('lid_up', 'lid_low', 'brow'):
            missing.append(nm + '.' + sd)
        continue
    C, r, n, ue = e['C'], e['r'], e['n'], e['up']
    if LIDS.get(sd):
        n = (EB[e['bone']][1] - EB[e['bone']][0]).normalized()
        ue = UP - n * UP.dot(n)
        ue = ue.normalized() if ue.length > 1e-6 else FW.cross(n).normalized()
    D = P - np.array(C)
    d = np.linalg.norm(D, axis=1)
    h = D @ np.array(ue)
    fr = D @ np.array(n)
    shell = sm((1.45 * r - d) / (0.35 * r)) * (fr > -0.2 * r)
    if LIDS.get(sd):
        shell = shell * LID_SKIN
    add('lid_up.' + sd, 'head', C, C + n * r, shell * sm(h / (0.35 * r)), ['head'])
    add('lid_low.' + sd, 'head', C, C + n * r, shell * sm(-h / (0.35 * r)), ['head'])
    bp, bR = over(BROW + sd)
    if bp is None:
        bp = nearest_skin(C + ue * 1.5 * r + n * 0.6 * r)
        bR = 1.25 * r
    if bp is not None:
        hb = (P - np.array(C)) @ np.array(ue)
        add(BROW + sd, 'head', bp, bp + FW * r, ball(bp, bR) * sm((hb - 0.9 * r) / (0.4 * r)), ['head'])
    else:
        missing.append(BROW + sd)
    cp_ = M.get(sd)
    if cp_ is not None:
        mw_ = M.get('w', 2.0 * r)
        add(
            LIP_CORNER + sd,
            'head',
            cp_,
            cp_ + FW * mw_ * 0.5,
            ball(cp_, max(0.6 * mw_, 1.5 * r)),
            ['head', 'jaw'],
        )
        kp, kR = over(CHEEK + sd)
        if kp is None:
            m_ = (C + cp_) / 2
            out_ = Vector((1 if sd == 'L' else -1, 0, 0))
            kp = nearest_skin(m_ + out_ * 2 * r)
            kR = 0.45 * (C - cp_).length
        hk = (P - np.array(C)) @ np.array(ue)
        add(CHEEK + sd, 'head', kp, kp + FW * r, ball(kp, kR) * sm((-hk - 0.7 * r) / (0.4 * r)), ['head'])
    else:
        missing += [LIP_CORNER + sd, CHEEK + sd]
if 'front' in M:
    F_ = M['front']
    w_ = M['w']
    up_ = P[:, 2] - F_.z
    lipR = max(0.9 * w_, 0.01)
    add(
        'lip_up',
        'head',
        F_ + UP * 0.3 * lipR,
        F_ + UP * 0.3 * lipR + FW * 0.5 * lipR,
        ball(F_, lipR) * sm(up_ / (0.15 * lipR) + 0.5) * (Wj < 0.5),
        ['head'],
    )
    add(
        'lip_low',
        'jaw' if 'jaw' in EB else 'head',
        F_ - UP * 0.3 * lipR,
        F_ - UP * 0.3 * lipR + FW * 0.5 * lipR,
        ball(F_, lipR) * ((Wj > 0.5) if 'jaw' in EB else sm(-up_ / (0.15 * lipR) + 0.5)),
        ['jaw'] if 'jaw' in EB else ['head'],
    )
else:
    missing += ['lip_up', 'lip_low', 'lip_corner.L', 'lip_corner.R', 'cheek.L', 'cheek.R']
noses = [o for o in sc.objects if o.type == 'MESH' and re.search(r'(^|_)nose', o.name) and o.parent == ao]
npt, nR = over('nose')
if noses:
    V_ = np.array([tuple(o.matrix_world @ v.co) for o in noses for v in o.data.vertices])
    c_ = Vector(V_.mean(0))
    ext_ = float(np.abs(V_ - np.array(c_)).max())
    npt = npt or c_
    nR = nR or 1.6 * ext_
elif npt is None and 'front' in M:
    m_ = face_ & (P[:, 2] > M['front'].z + 0.2 * M['w']) & (np.abs(P[:, 0]) < M['w'])
    if m_.any():
        i_ = np.nonzero(m_)[0]
        npt = Vector(P[i_[np.argmin(P[i_, 1])]])
        nR = 1.2 * M['w']
if npt is not None:
    add('nose', 'head', npt + (-FW) * 0.5 * nR, npt + FW * 0.3 * nR, ball(npt, nR) * (Wj < 0.5), ['head'])
else:
    missing.append('nose')
ears = {}
for o in sc.objects:
    if o.type == 'MESH' and re.search(r'(^|_)ears?([._\d]|$)', o.name) and o.parent == ao and o.parent_bone == 'head':
        V_ = np.array([tuple(o.matrix_world @ v.co) for v in o.data.vertices])
        ears.setdefault('L' if V_[:, 0].mean() > 0 else 'R', []).append((o, V_))
for sd in ('L', 'R'):
    if ('ear.' + sd) in SKIP:
        continue
    if sd not in ears:
        rt_, rr_ = over('ear.' + sd)
        o_ = FS.get('ear.' + sd) or {}
        if rt_ is not None and isinstance(o_.get('tip'), list) and len(o_['tip']) == 3:
            tp_ = Vector(o_['tip'])
            ax_ = tp_ - rt_
            L_ = ax_.length
            if L_ > 1e-4:
                ax_ = ax_ / L_
                R_ = rr_ if rr_ > 0 else 0.6 * L_
                D_ = P - np.array(rt_)
                s_ = D_ @ np.array(ax_)
                off_ = np.linalg.norm(D_ - np.outer(np.clip(s_, 0, L_), np.array(ax_)), axis=1)
                add(
                    'ear.' + sd,
                    'head',
                    rt_,
                    tp_,
                    sm(s_ / (0.15 * L_)) * sm((R_ - off_) / (0.5 * R_)) * (Wj < 0.5),
                    ['head'],
                )
                continue
        missing.append('ear.' + sd)
        continue
    V_ = np.concatenate([v for _, v in ears[sd]])
    fi_ = np.nonzero(face_)[0]
    from mathutils.kdtree import KDTree

    kd2 = KDTree(len(fi_))
    for k, i in enumerate(fi_):
        kd2.insert(Vector(P[i]), k)
    kd2.balance()
    dd_ = np.array([kd2.find(Vector(v))[2] for v in V_])
    root_ = Vector(V_[np.argmin(dd_)])
    tip_ = Vector(V_[np.argmax(np.linalg.norm(V_ - np.array(root_), axis=1))])
    B.append(('ear.' + sd, 'head', root_, tip_, None, []))
    found['ear.' + sd] = len(ears[sd])
bpy.context.view_layer.objects.active = ao
ao.select_set(True)
bpy.ops.object.mode_set(mode='EDIT')
inv = ao.matrix_world.inverted()
for nm, par, h, t, _f, _srcs in B:
    eb = ao.data.edit_bones.get(nm) or ao.data.edit_bones.new(nm)
    eb.head = inv @ h
    eb.tail = inv @ t
    if (eb.tail - eb.head).length < 1e-4:
        eb.tail = eb.head + Vector((0, -0.005, 0))
    eb.parent = ao.data.edit_bones[par if par in ao.data.edit_bones else 'head']
    eb.use_connect = False
    eb.use_deform = True
bpy.ops.object.mode_set(mode='OBJECT')
for nm, _par, _h, _t, _f, _srcs in B:
    for o in [o for o, _ in ears.get(nm[-1], [])] if nm.startswith('ear.') else noses if nm == 'nose' else []:
        m_ = o.matrix_world.copy()
        o.parent_bone = nm
        o.matrix_world = m_
for _sd, L_ in LIDS.items():
    for o, nm in L_:
        if nm not in ao.data.bones:
            continue
        m_ = o.matrix_world.copy()
        o.parent = ao
        o.parent_type = 'BONE'
        o.parent_bone = nm
        o.matrix_world = m_
        ao.data.bones[nm]['shut'] = float(o.get('lid_shut', 75.0))
        found[nm + ':shell'] = len(o.data.vertices)
F_all = [(nm, f, srcs) for nm, par, h, t, f, srcs in B if f is not None]
tot = np.sum([f for _, f, _ in F_all], axis=0) if F_all else np.zeros(NV)
sc_ = np.where(tot > 1, 1 / np.maximum(tot, 1e-9), 1.0)
W0 = {'head': Wh, 'jaw': Wj}
take = {g: np.zeros(NV) for g in W0}
for nm, f, srcs in F_all:
    f = f * sc_
    nw = np.zeros(NV)
    for g in srcs:
        nw += W0[g] * f
        take[g] += f
    grp = body.vertex_groups.get(nm) or body.vertex_groups.new(name=nm)
    for i in np.nonzero(nw > 1e-4)[0]:
        grp.add([int(i)], float(nw[i]), 'REPLACE')
for g, tk in take.items():
    grp = body.vertex_groups.get(g)
    if grp is None:
        continue
    for i in np.nonzero((tk > 1e-6) & (W0[g] > 0))[0]:
        grp.add([int(i)], float(W0[g][i] * max(0.0, 1 - tk[i])), 'REPLACE')
bpy.context.view_layer.update()
dg = bpy.context.evaluated_depsgraph_get()


def posed():
    ev = body.evaluated_get(dg)
    m2 = ev.to_mesh()
    Q = np.array([tuple(mw @ v.co) for v in m2.vertices])
    ev.to_mesh_clear()
    return Q


for nm, *_ in B:
    ao.pose.bones[nm].rotation_mode = 'QUATERNION'
Q0 = posed()
off0 = float(np.linalg.norm(Q0 - P, axis=1).max()) if len(Q0) == NV else 1.0
moved = {}
for nm, _par, _h, _t, f, _srcs in B:
    if f is None:
        continue
    pb = ao.pose.bones[nm]
    q0 = pb.rotation_quaternion.copy()
    pb.rotation_quaternion = (math.cos(0.087), math.sin(0.087), 0, 0)
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    Q1 = posed()
    pb.rotation_quaternion = q0
    dv = np.linalg.norm(Q1 - Q0, axis=1)
    moved[nm] = int((dv > 1e-5).sum())
bpy.context.view_layer.update()
rep = {
    'bones': found,
    'moved': moved,
    'missing': sorted(set(missing) - SKIP),
    'skipped': sorted(SKIP),
    'rest_offset': off0,
}
json.dump(rep, open(os.path.join(os.path.dirname(os.path.abspath(out)), 'face.json'), 'w'), indent=1)
print(
    'face: %d bones (%s), rest pose off by %.2e m, missing %s'
    % (len(B), ', '.join('%s %d' % kv for kv in found.items()), off0, rep['missing'] or 'none')
)
if off0 > 1e-5:
    raise SystemExit('face: S1140: the face rig moved the art pose by %.2e m at rest (L621)' % off0)
dead = [nm for nm, c in moved.items() if c < 3]
if dead:
    raise SystemExit('face: S1140: these face bones move no skin: %s (L621)' % ', '.join(dead))
if rep['missing'] and not FS.get('partial'):
    raise SystemExit(
        'face: S1140: no landmark for %s: give it in face.json ({"face": {"<bone>": {"at": xyz, "r": m}}}) or skip it there when the art has none (L621)'
        % ', '.join(rep['missing'])
    )
bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(out))
