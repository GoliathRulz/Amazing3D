import sys
import os
import json
import math
import bpy
import bmesh
import numpy as np
from mathutils import Vector
from types import SimpleNamespace
from scipy.spatial import cKDTree
from PIL import Image
import re as _re

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hair as HAIR
from formula import formula

argv = sys.argv[sys.argv.index('--') + 1 :]
src, ofile, out = argv[0], argv[1], argv[2]


def flag(n, d=None):
    return argv[argv.index(n) + 1] if n in argv else d


OF = json.load(open(ofile))
os.makedirs(os.path.join(out, 'tex'), exist_ok=True)
KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB = os.path.join(KIT, 'library')
CAT = json.load(open(os.path.join(LIB, 'catalogue.json')))['items']
bpy.ops.wm.open_mainfile(filepath=os.path.abspath(src))
sc = bpy.context.scene
body = bpy.data.objects['body']
skel = bpy.data.objects['skel']
J = {b.name: (np.array(b.head_local), np.array(b.tail_local)) for b in skel.data.bones}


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


PB, NB, WB = mesh_arrays(body)
kdB = cKDTree(PB)
BAL_ = OF.get('bones', {})
for a_, b_ in BAL_.items():
    for k_ in list(J):
        if k_.startswith(b_) and k_[len(b_) :] in ('', '.L', '.R'):
            J.setdefault(a_ + k_[len(b_) :], J[k_])
    for k_ in list(WB):
        if k_.startswith(b_) and k_[len(b_) :] in ('', '.L', '.R'):
            WB.setdefault(a_ + k_[len(b_) :], WB[k_])
BTRI = np.array(
    [
        [p.vertices[0], p.vertices[i], p.vertices[i + 1]]
        for p in body.data.polygons
        for i in range(1, len(p.vertices) - 1)
    ]
)
HELPS = {'knee': 'shin', 'elbow': 'forearm'}


def wsum(W, n):
    def f(*pre):
        s = np.zeros(n)
        for k, v in W.items():
            h = next((b + k[len(a) :] for a, b in HELPS.items() if k.startswith(a)), k)
            if k.startswith(pre) or h.startswith(pre):
                s += v
        return s

    return f


hv = WB.get('head', np.zeros(len(PB))) > 0.5
mid = hv & (np.abs(PB[:, 0]) < 0.006)
nose_i = np.nonzero(mid)[0][np.argmin(PB[mid, 1])]
nz, ny = PB[nose_i, 2], PB[nose_i, 1]
cm = (np.abs(PB[:, 0]) < 0.02) & (PB[:, 1] < ny + 0.035) & (PB[:, 2] < nz) & (PB[:, 2] > nz - 0.15)
chin = float(PB[cm, 2].min())
fz = nz - chin
L = SimpleNamespace(
    nose=float(nz),
    nose_y=float(ny),
    chin=chin,
    mouth=float(nz - 0.4 * fz),
    brow=float(nz + 0.75 * fz),
    top=float(PB[:, 2].max()),
    back_y=float(PB[hv, 1].max()),
    hx=float(np.abs(PB[hv & (PB[:, 2] > nz), 0]).max()),
)
hb = hv & (PB[:, 2] > L.brow)
if not hb.any():
    hb = hv & (
        PB[:, 2] > L.nose
    )
L.cy = float((PB[hb, 1].min() + PB[hb, 1].max()) / 2)
L.rx = float(np.abs(PB[hb, 0]).max())
L.ry = float((PB[hb, 1].max() - PB[hb, 1].min()) / 2)
L.rz = L.top - L.brow
print(
    'landmarks: nose %.3f chin %.3f mouth %.3f brow %.3f top %.3f, head %.3f to %.3f deep, %.3f half wide'
    % (L.nose, L.chin, L.mouth, L.brow, L.top, L.nose_y, L.back_y, L.hx)
)


def sm(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


GARM = {}


def front(z, x=0.0, back=False, on=None):
    """the skin's front-most (or back-most) y at height z and across x, the body alone (an arm at that height is
    skipped); `on` a piece made before this one (a knee pad on the trousers), its surface instead"""
    P_ = GARM[on] if on else PB
    r_ = 0.03 if on else 0.012
    m_ = (np.abs(P_[:, 0] - x) < r_) & (np.abs(P_[:, 2] - z) < r_)
    if not on:
        m_ &= WB_arm < 0.3
    if not m_.any():
        sys.exit('dress: nothing of %s at x %.3f, z %.3f' % (on or 'the skin', x, z))
    return float(P_[m_, 1].max() if back else P_[m_, 1].min())


WB_arm = wsum(WB, len(PB))('upper_arm', 'forearm', 'hand', 'finger', 'thumb')


def BB(bone, w=0.5):
    """the box round the skin a bone holds by more than `w`: [[low x, y, z], [high x, y, z]] (a boot's foot)"""
    m_ = WB.get(bone, np.zeros(len(PB))) > w
    return np.array([PB[m_].min(0), PB[m_].max(0)])


OBB = {}
for o_ in (
    bpy.data.objects
):
    if o_.type == 'MESH':
        Pw_ = np.array([o_.matrix_world @ v.co for v in o_.data.vertices])
        OBB[o_.name] = np.array([Pw_.min(0), Pw_.max(0)])


def OB(name):
    return OBB[name]


BASE = {
    'BB': BB,
    'OB': OB,
    'L': L,
    'J': J,
    'np': np,
    'clip': np.clip,
    'sm': sm,
    'abs': np.abs,
    'min': np.minimum,
    'max': np.maximum,
    'front': front,
}


def ev(x, extra=None):
    """a number, a list of them, or an expression string over the landmarks (and a piece's points)"""
    if isinstance(x, str):
        return formula(x, {**BASE, **(extra or {})})
    if isinstance(x, list):
        return np.array([ev(i, extra) for i in x], float)
    return x


def lin(c):
    c = np.asarray(c, float) / 255
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def surface_maps(sid):
    d = os.path.join(LIB, 'maps', sid, '1k')
    if not os.path.isdir(d):
        sys.exit('dress: %s has no maps here: python3 tools/library.py fetch %s' % (sid, sid))
    return {
        k: os.path.join(d, k + '.jpg')
        for k in ('color', 'normal', 'rough')
        if os.path.exists(os.path.join(d, k + '.jpg'))
    }


MATS = {}
TEXN = int(flag('--tex', 512))


def material(name, m):
    key = json.dumps(m, sort_keys=True)
    if key in MATS:
        return MATS[key]
    mt = bpy.data.materials.new(name)
    mt.use_nodes = True
    mt.use_backface_culling = False
    nt = mt.node_tree
    b = nt.nodes['Principled BSDF']
    b.inputs['Roughness'].default_value = m.get('rough', 0.7)
    b.inputs['Metallic'].default_value = m.get('metal', 0.0)
    col = None
    maps = {}
    if m.get('surface'):
        maps = surface_maps(m['surface'])
        im = Image.open(maps['color']).convert('RGB')
        if m.get('tint'):
            a = np.asarray(im).astype(float)
            mean = a.reshape(-1, 3).mean(0)
            a = np.clip(a * (np.array(m['tint'], float) / np.maximum(mean, 1)), 0, 255)
            im = Image.fromarray(a.astype(np.uint8))
        col = os.path.join(out, 'tex', name + '.jpg')
        im.resize((TEXN, TEXN), Image.LANCZOS).save(col, quality=86)
    elif m.get(
        'plaid'
    ):
        cs = np.array(m['plaid'], float)
        n = 512
        w = m.get('band', [0.34, 0.08, 0.08, 0.16, 0.08, 0.26])
        edges = np.cumsum([0] + w) / sum(w) * n
        idx = np.zeros(n, int)
        for i in range(len(w)):
            idx[int(edges[i]) : int(edges[i + 1])] = i % len(cs)
        A = cs[idx][None, :, :]
        B = cs[idx][:, None, :]
        tw = ((np.arange(n)[:, None] + np.arange(n)[None, :]) // 2 % 2)[..., None]
        a = np.where(tw, A, B) * 0.62 + (A + B) * 0.19
        if m.get('stripes'):
            a = np.broadcast_to(A, (n, n, 3)) * (0.94 + 0.06 * tw)
            if m['stripes'] == 'across':
                a = a.transpose(1, 0, 2)
        a *= 0.92 + 0.08 * np.random.default_rng(7).random((n, n, 1))
        col = os.path.join(out, 'tex', name + '.jpg')
        Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).save(col, quality=90)
    if col:
        t = nt.nodes.new('ShaderNodeTexImage')
        t.image = bpy.data.images.load(col)
        nt.links.new(t.outputs['Color'], b.inputs['Base Color'])
    else:
        b.inputs['Base Color'].default_value = (*lin(m.get('colour', [120, 110, 100])), 1)
    if maps.get('normal'):
        nf = os.path.join(out, 'tex', m['surface'] + '-normal.jpg')
        if not os.path.exists(nf):
            Image.open(maps['normal']).convert('RGB').resize((TEXN, TEXN), Image.LANCZOS).save(nf, quality=90)
        t = nt.nodes.new('ShaderNodeTexImage')
        t.image = bpy.data.images.load(nf, check_existing=True)
        t.image.colorspace_settings.name = 'Non-Color'
        nm = nt.nodes.new('ShaderNodeNormalMap')
        nm.inputs['Strength'].default_value = m.get('bump', 1.0)
        nt.links.new(t.outputs['Color'], nm.inputs['Color'])
        nt.links.new(nm.outputs['Normal'], b.inputs['Normal'])
    mt['tile'] = m.get('tile') or (CAT.get(m.get('surface'), {}).get('size_m') or 0.4)
    MATS[key] = mt
    return mt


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


def bind(o, bone=None):
    if bone:
        for g in list(o.vertex_groups):
            o.vertex_groups.remove(g)
        o.vertex_groups.new(name=bone).add(list(range(len(o.data.vertices))), 1.0, 'REPLACE')
    o.parent = skel
    if not any(m.type == 'ARMATURE' for m in o.modifiers):
        am = o.modifiers.new('skel', 'ARMATURE')
        am.object = skel
    o.data.polygons.foreach_set('use_smooth', [True] * len(o.data.polygons))


def along(P):
    """T('forearm'): each point's fraction along that bone, the left one for x > 0 and the right one for x < 0"""

    def f(b):
        t = np.zeros(len(P))
        for sd, sg in (('L', 1), ('R', -1)):
            h_, t_ = J[b + '.' + sd]
            d_ = t_ - h_
            m_ = P[:, 0] * sg >= 0
            t[m_] = ((P[m_] - h_) @ d_) / d_.dot(d_)
        return t

    return f


PUSH_MAX = 0.03


def skin_piece(pc):
    n = len(PB)
    Wf = wsum(WB, n)
    sel = np.asarray(
        ev(
            pc['where'],
            {
                'x': PB[:, 0],
                'y': PB[:, 1],
                'z': PB[:, 2],
                'nx': NB[:, 0],
                'ny': NB[:, 1],
                'nz': NB[:, 2],
                'W': Wf,
                'T': along(PB),
            },
        ),
        bool,
    )
    if MOUTH_FRONT is not None and not pc.get('span'):
        mf_ = MOUTH_FRONT
        near_ = np.linalg.norm(PB - mf_, axis=1) < 0.008
        if near_.any() and sel[near_].mean() > 0.8:
            sys.exit(
                'dress: %s covers the mouth at %s but has no `span` to close the lip cut: the cloth would sink into the mouth and show it as a slit (L953)'
                % (pc['name'], [round(float(c_), 3) for c_ in mf_])
            )
    o = body.copy()
    o.data = body.data.copy()
    o.name = o.data.name = 'part_' + pc['name']
    sc.collection.objects.link(o)
    for k in list(o.keys()):
        del o[k]
    bm = bmesh.new()
    bm.from_mesh(o.data)
    bm.verts.ensure_lookup_table()
    allf = pc.get('faces', 'any') == 'all'
    oid_ = bm.verts.layers.int.new('oid_')
    for v in bm.verts:
        v[oid_] = v.index
    kill = [f for f in bm.faces if not ((all if allf else any)(sel[v.index] for v in f.verts))]
    bmesh.ops.delete(bm, geom=kill, context='FACES')
    if pc.get('span'):
        V_ = {
            'x': PB[:, 0],
            'y': PB[:, 1],
            'z': PB[:, 2],
            'nx': NB[:, 0],
            'ny': NB[:, 1],
            'nz': NB[:, 2],
            'W': Wf,
            'T': along(PB),
        }
        if pc.get('span_drop'):
            dr_ = np.asarray(ev(pc['span_drop'], V_), bool)
            bmesh.ops.delete(bm, geom=[f for f in bm.faces if any(dr_[v[oid_]] for v in f.verts)], context='FACES')
            bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context='VERTS')
        sp_ = np.asarray(ev(pc['span'], V_), bool)
        rim_ = [e for e in bm.edges if e.is_boundary and sp_[e.verts[0][oid_]] and sp_[e.verts[1][oid_]]]
        nf_ = len(bm.faces)
        bmesh.ops.holes_fill(bm, edges=rim_, sides=0)
        if len(bm.faces) == nf_:
            sys.exit('dress: %s spans nothing (no hole of the piece has its rim inside `span`, L953)' % pc['name'])
        print('%s: spans %d holes (%d rim edges)' % (pc['name'], len(bm.faces) - nf_, len(rim_)))
    bm.verts.layers.int.remove(oid_)
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    for c in pc.get('cuts', []):
        sides = [('L', 1), ('R', -1)] if '{s}' in json.dumps(c) else [('', 0)]
        for sd, sg in sides:
            cc = json.loads(json.dumps(c).replace('{s}', sd))
            if 'z' in cc:
                co = (0, 0, ev(cc['z']))
                no = (0, 0, 1 if cc.get('keep', 'below') == 'below' else -1)
            elif 'bone' in cc:
                h_, t_ = J[cc['bone']]
                d_ = (t_ - h_) / np.linalg.norm(t_ - h_)
                co = h_ + (t_ - h_) * ev(cc['at'])
                no = d_ if cc.get('keep', 'head') == 'head' else -d_
            else:
                co, no = ev(cc['co'], {'SX': sg or 1}), ev(cc['no'], {'SX': sg or 1})
            geom = bm.verts[:] + bm.edges[:] + bm.faces[:]
            if sg:
                geom = [
                    e
                    for e in geom
                    if (e.co.x if isinstance(e, bmesh.types.BMVert) else sum(v.co.x for v in e.verts) / len(e.verts))
                    * sg
                    > 0
                ]
            if cc.get(
                'within'
            ):
                def _at(e):
                    return (
                        e.co
                        if isinstance(e, bmesh.types.BMVert)
                        else sum((v.co for v in e.verts), Vector()) / len(e.verts)
                    )

                geom = [
                    e
                    for e in geom
                    if bool(ev(cc['within'], {'x': _at(e).x, 'y': _at(e).y, 'z': _at(e).z, 'SX': sg or 1}))
                ]
            bmesh.ops.bisect_plane(bm, geom=geom, plane_co=tuple(co), plane_no=tuple(no), clear_outer=True)
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context='VERTS')
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bm.verts.ensure_lookup_table()
    bm.verts.index_update()
    bm.normal_update()
    if not bm.verts:
        sys.exit('dress: %s has no faces' % pc['name'])
    Q0 = np.array([v.co for v in bm.verts])
    N0 = np.array([v.normal for v in bm.verts])
    m = len(Q0)
    dl = bm.verts.layers.deform.active
    gn = {g.index: g.name for g in o.vertex_groups}
    Wg = {nm: np.zeros(m) for nm in gn.values()}
    for i, v in enumerate(bm.verts):
        for gi, w in v[dl].items():
            Wg[gn[gi]][i] = w
    lift = np.broadcast_to(
        np.asarray(
            ev(
                pc.get('lift', 0.006),
                {
                    'x': Q0[:, 0],
                    'y': Q0[:, 1],
                    'z': Q0[:, 2],
                    'nx': N0[:, 0],
                    'ny': N0[:, 1],
                    'nz': N0[:, 2],
                    'W': wsum(Wg, m),
                    'T': along(Q0),
                },
            ),
            float,
        ),
        (m,),
    ).copy()
    import scipy.sparse as sp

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
    A = sp.csr_matrix((np.ones(keep.sum()), (np.array(rows)[keep], np.array(cols)[keep])), shape=(m, m))
    deg = np.asarray(A.sum(1)).ravel()
    A = sp.diags(1 / np.maximum(deg, 1)) @ A
    lone = deg == 0
    tri = np.array([[v.index for v in f.verts] for f in bm.faces if len(f.verts) == 3])

    def vn(P, F):
        n = np.zeros_like(P)
        fn = np.cross(P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]])
        for i in range(3):
            np.add.at(n, F[:, i], fn)
        return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)

    def fit(Q0_, PS, NS):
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
        if pc.get('hang'):
            col_ = np.round(Q[:, 0] / 0.01).astype(int)
            for c_ in np.unique(col_):
                ix_ = np.nonzero(col_ == c_)[0]
                ix_ = ix_[np.argsort(-Q[ix_, 2])]
                Q[ix_, 1] = np.minimum.accumulate(Q[ix_, 1])
            for _ in range(int(pc.get('hang_smooth', 4))):
                Q[:, 1] = np.where(lone, Q[:, 1], 0.5 * Q[:, 1] + 0.5 * (A @ Q)[:, 1])
        return Q

    bm.faces.ensure_lookup_table()
    bm.verts.ensure_lookup_table()

    def over(
        Q, kdS
    ):
        if not pc.get('over'):
            return Q
        G_ = GARM[pc['over']]
        kdG_ = cKDTree(G_)
        gap_ = float(pc.get('over_gap', 0.003))
        nQ_ = vn(Q, tri)
        for _ in range(3):
            dq_, _ = kdS.query(Q)
            _, jg_ = kdG_.query(Q)
            dg_, _ = kdB.query(G_[jg_])
            Q = Q + nQ_ * np.maximum(0, dg_ + gap_ - dq_)[:, None]
        return Q

    lays = bm.verts.layers.shape
    bkey = body.data.shape_keys
    for lay in lays.values():
        PS = np.array([d.co for d in bkey.key_blocks[lay.name].data]) if bkey and lay.name in bkey.key_blocks else PB
        Qk = over(fit(np.array([v[lay] for v in bm.verts]), PS, vn(PS, BTRI)), cKDTree(PS) if pc.get('over') else None)
        for i, v in enumerate(bm.verts):
            v[lay] = Vector(Qk[i])
    Q = over(fit(Q0, PB, NB), kdB)
    for i, v in enumerate(bm.verts):
        v.co = Vector(Q[i])
    bm.to_mesh(o.data)
    bm.free()
    if pc.get('reweight'):
        for pre, to in pc['reweight'].items():
            tg = o.vertex_groups.get(to) or o.vertex_groups.new(name=to)
            for g in [g for g in o.vertex_groups if g.name.startswith(pre)]:
                for v in o.data.vertices:
                    w = next((x.weight for x in v.groups if x.group == g.index), 0)
                    if w:
                        tg.add([v.index], w + next((x.weight for x in v.groups if x.group == tg.index), 0), 'REPLACE')
                        g.remove([v.index])
    o.data.materials.clear()
    mt = material(pc['name'], pc['material'])
    o.data.materials.append(mt)
    bind(o, pc.get('rigid'))
    uv_metres(o, mt['tile'])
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
    print('%s: %d points from the skin, %.1f to %.1f mm off it' % (o.name, m, 1000 * lift.min(), 1000 * lift.max()))
    return o


def frame(axis):
    a = np.asarray(axis, float)
    a = a / np.linalg.norm(a)
    t = np.array([1.0, 0, 0]) if abs(a[0]) < 0.9 else np.array([0, 1.0, 0])
    u = np.cross(a, t)
    u /= np.linalg.norm(u)
    return a, u, np.cross(a, u)


def solid(name, verts, faces, pc):
    me = bpy.data.meshes.new('part_' + name)
    me.from_pydata([tuple(v) for v in verts], [], faces)
    me.validate()
    o = bpy.data.objects.new('part_' + name, me)
    sc.collection.objects.link(o)
    mt = material(name, pc['material'])
    me.materials.append(mt)
    bind(o, None if (pc.get('skin') or pc.get('chain')) else pc.get('bone'))
    if pc.get('chain'):
        P_ = np.array([v.co[:] for v in me.vertices])
        bs_ = [J[b_] for b_ in pc['chain']]
        D_ = []
        for h_, t_ in bs_:
            d_ = t_ - h_
            u_ = np.clip(((P_ - h_) @ d_) / max(d_.dot(d_), 1e-12), 0, 1)
            D_.append(np.linalg.norm(P_ - (h_ + u_[:, None] * d_), axis=1))
        D_ = np.array(D_).T
        Wt_ = 1.0 / np.maximum(D_, 1e-5) ** 4
        o2_ = np.argsort(D_, axis=1)[:, 2:]
        np.put_along_axis(Wt_, o2_, 0.0, axis=1)
        Wt_ /= Wt_.sum(1, keepdims=True)
        gs_ = [o.vertex_groups.new(name=b_) for b_ in pc['chain']]
        for i_ in range(len(P_)):
            for k_, g_ in enumerate(gs_):
                if Wt_[i_, k_] > 0.01:
                    g_.add([i_], float(Wt_[i_, k_]), 'REPLACE')
    if pc.get('skin'):
        gs_ = {}
        for v in me.vertices:
            _, ni_ = kdB.query(tuple(v.co))
            for b_, w_ in WB.items():
                if w_[ni_] > 0.01:
                    g_ = gs_.get(b_) or o.vertex_groups.new(name=b_)
                    gs_[b_] = g_
                    g_.add([v.index], float(w_[ni_]), 'REPLACE')
    if pc.get(
        'thick'
    ):
        so_ = o.modifiers.new('thick', 'SOLIDIFY')
        so_.thickness = float(ev(pc['thick']))
        so_.offset = -1
    uv_metres(o, mt['tile'])
    print('%s: %d points on %s' % (o.name, len(verts), pc.get('bone', 'its own weights')))
    return o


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


def tube(pc):
    P = ev(pc['points'])
    R = np.broadcast_to(ev(pc['radii']), (len(P),))
    ns = pc.get('sides', 12)
    st = pc.get('steps', 4)
    C = []
    Pp = np.vstack([2 * P[0] - P[1], P, 2 * P[-1] - P[-2]])
    Rr = np.concatenate([[R[0]], R, [R[-1]]])
    for i in range(1, len(Pp) - 2):
        for s in range(st):
            t = s / st
            p0, p1, p2, p3 = Pp[i - 1 : i + 3]
            c = 0.5 * (
                (2 * p1)
                + (-p0 + p2) * t
                + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t
                + (-p0 + 3 * p1 - 3 * p2 + p3) * t**3
            )
            C.append((c, Rr[i] + (Rr[i + 1] - Rr[i]) * t))
    C.append((P[-1], R[-1]))
    V = []
    prev = None
    flat = ev(pc.get('flat', 1.0))
    lay_n_ = None
    if pc.get('onto'):
        from mathutils.bvhtree import BVHTree

        offm_ = [
            m_
            for o_ in bpy.data.objects
            if o_.type == 'MESH'
            for m_ in o_.modifiers
            if m_.type == 'ARMATURE' and m_.show_viewport
        ]
        for m_ in offm_:
            m_.show_viewport = False
        bpy.context.view_layer.update()
        dg_ = bpy.context.evaluated_depsgraph_get()
        vs_, fs_ = [], []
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
        if fs_:
            bt_ = BVHTree.FromPolygons(vs_, fs_)
            gp_ = float(pc.get('gap', 0.004))
            moved_ = 0
            LN_ = {}
            Cc = np.array([c for c, _ in C])
            Cr = np.array([r for _, r in C])
            flat_r = Cr * min(1.0, float(flat))
            for it_ in range(3):
                for i_ in range(len(Cc)):
                    loc_, nrm_, _, d_ = bt_.find_nearest(Vector(Cc[i_]), 0.15)
                    if loc_ is None:
                        continue
                    if it_ == 2:
                        LN_[i_] = np.array(nrm_)
                    off_ = np.dot(Cc[i_] - np.array(loc_), np.array(nrm_))
                    need_ = flat_r[i_] + gp_
                    if off_ < need_:
                        Cc[i_] = np.array(loc_) + np.array(nrm_) * need_
                        moved_ += 1
                if it_ < 2:
                    Cc[1:-1] = 0.25 * Cc[:-2] + 0.5 * Cc[1:-1] + 0.25 * Cc[2:]
            for _ in range(int(pc.get('fair', 0)) if pc.get('lay') else 0):
                Cc[1:-1] = 0.25 * Cc[:-2] + 0.5 * Cc[1:-1] + 0.25 * Cc[2:]
                for i_ in range(len(Cc)):
                    loc_, nrm_, _, d_ = bt_.find_nearest(Vector(Cc[i_]), 0.15)
                    if loc_ is None:
                        continue
                    LN_[i_] = np.array(nrm_)
                    off_ = np.dot(Cc[i_] - np.array(loc_), np.array(nrm_))
                    need_ = flat_r[i_] + gp_
                    if off_ < need_:
                        Cc[i_] = np.array(loc_) + np.array(nrm_) * need_
            C = [(Cc[i_], Cr[i_]) for i_ in range(len(Cc))]
            if pc.get('lay') and float(flat) < 1.0 and len(LN_) == len(Cc):
                N0_ = np.array([LN_[i_] for i_ in range(len(Cc))])
                lay_n_ = []
                for i_ in range(len(Cc)):
                    m_ = N0_[max(0, i_ - 3) : i_ + 4].sum(0)
                    lay_n_.append(m_ / max(np.linalg.norm(m_), 1e-9))
            print(
                '%s: laid onto %s, %d points taken out to their surface' % (pc['name'], ', '.join(pc['onto']), moved_)
            )
        for m_ in offm_:
            m_.show_viewport = True
        bpy.context.view_layer.update()
    if pc.get('beads'):
        Cc = np.array([c for c, _ in C])
        Cr = np.array([r for _, r in C])
        L_ = np.r_[0, np.cumsum(np.linalg.norm(np.diff(Cc, axis=0), axis=1))]
        V, F, s_ = [], [], 0.0
        nu_, nv_ = max(6, ns // 2), max(4, ns // 3)
        while s_ <= L_[-1] + 1e-6:
            c_ = np.array([np.interp(s_, L_, Cc[:, k]) for k in range(3)])
            r_ = float(np.interp(s_, L_, Cr))
            b0_ = len(V)
            for i in range(nv_ + 1):
                ph = math.pi * i / nv_ - math.pi / 2
                for k in range(nu_):
                    th = 2 * math.pi * k / nu_
                    V.append(
                        c_ + r_ * np.array([math.cos(ph) * math.cos(th), math.cos(ph) * math.sin(th), math.sin(ph)])
                    )
            F += [[b0_ + q for q in f] for f in ring_faces(nv_ + 1, nu_)]
            s_ += 2 * r_ * float(pc.get('spacing', 1.0))
        print('%s: %d beads' % (pc['name'], len(V) // ((nv_ + 1) * nu_)))
        return solid(pc['name'], V, F, pc)
    lay_ = float(flat) < 1.0 and (pc.get('skin') or pc.get('onto'))
    for i, (c, r) in enumerate(C):
        a = C[min(i + 1, len(C) - 1)][0] - C[max(i - 1, 0)][0]
        a /= np.linalg.norm(a)
        if lay_:
            _, j_ = kdB.query(c)
            w = NB[j_] - a * NB[j_].dot(a)
            if np.linalg.norm(w) < 1e-6:
                w = frame(a)[2]
            w = w / np.linalg.norm(w)
            u = np.cross(w, a)
            if prev is not None and u.dot(prev) < 0:
                u = -u
            w = np.cross(a, u)
        elif prev is None:
            _, u, w = frame(a)
        else:
            u = prev - a * prev.dot(a)
            u /= np.linalg.norm(u)
            w = np.cross(a, u)
        if lay_n_ is not None:
            w = lay_n_[i] - a * lay_n_[i].dot(a)
            if np.linalg.norm(w) > 1e-6:
                w /= np.linalg.norm(w)
                u = np.cross(w, a)
        prev = u
        for k in range(ns):
            th = 2 * math.pi * k / ns
            V.append(c + (u * math.cos(th) + w * math.sin(th) * flat) * max(r, 1e-4))
    return solid(pc['name'], V, ring_faces(len(C), ns), pc)


def ellipsoid(pc):
    c = ev(pc['center'])
    r = ev(pc['radii'])
    ax = ev(pc.get('axes', [[1, 0, 0], [0, 1, 0]]))
    a0 = ax[0] / np.linalg.norm(ax[0])
    a1 = ax[1] - a0 * ax[1].dot(a0)
    a1 /= np.linalg.norm(a1)
    a2 = np.cross(a0, a1)
    nu, nv = pc.get('sides', 16), pc.get('rings', 10)
    V = []
    lo = pc.get('half', False)
    e = pc.get('power', 1.0)
    pw = lambda t: math.copysign(abs(t) ** e, t)
    for i in range(nv + 1):
        ph = (math.pi / 2 if lo else math.pi) * i / nv - (0 if lo else math.pi / 2)
        for k in range(nu):
            th = 2 * math.pi * k / nu
            V.append(
                c
                + a0 * r[0] * pw(math.cos(ph)) * pw(math.cos(th))
                + a1 * r[1] * pw(math.cos(ph)) * pw(math.sin(th))
                + a2 * r[2] * pw(math.sin(ph))
            )
    return solid(pc['name'], V, ring_faces(nv + 1, nu, not pc.get('open'), not lo), pc)


def cyl(pc):
    c = ev(pc['center'])
    a, u, w = frame(ev(pc['axis']))
    r = ev(pc['radius'])
    d = ev(pc['depth'])
    ns = pc.get('sides', 16)
    V = []
    rot = math.radians(pc.get('turn', 0))
    sq = ev(pc.get('square', 1.0))
    for z in (-d / 2, d / 2):
        for k in range(ns):
            th = 2 * math.pi * k / ns + rot
            V.append(c + a * z + (u * math.cos(th) * sq + w * math.sin(th)) * r)
    return solid(pc['name'], V, ring_faces(2, ns, not pc.get('open'), not pc.get('open')), pc)


def lathe(pc):
    c = ev(pc['center'])
    up = ev(pc['up'])
    up /= np.linalg.norm(up)
    fw = np.array([0, -1.0, 0])
    fw -= up * fw.dot(up)
    fw /= np.linalg.norm(fw)
    sd = np.cross(fw, up)
    prof = ev(pc['profile'])
    ns = pc.get('sides', 48)
    V = []
    sx, sy, curl, pinch = (
        ev(pc.get('sx', 1.0)),
        ev(pc.get('sy', 1.0)),
        ev(pc.get('curl', 0.0)),
        ev(pc.get('pinch', 0.0)),
    )
    tri = ev(pc.get('tricorn', 0.0))
    r0 = prof[:, 0][prof[:, 1].argmax()] if pc.get('crown') is None else ev(pc['crown'])
    if pc.get('fit'):
        hm_ = WB.get(pc['fit'], np.zeros(len(PB))) > 0.5
        Q_ = PB[hm_] - c
        Q_ = Q_[
            (Q_ @ fw) < float(ev(pc.get('fit_front', 0.12)))
        ]
        hq_ = Q_ @ up
        rq_ = np.hypot((Q_ @ sd) / sx, (Q_ @ fw) / sy)
        rc_ = max(r for r, h in prof if h >= prof[:, 1].max() * 0.15)
        hi_ = hq_ > -0.005
        grow_ = 1.0
        if hi_.any():
            grow_ = max(1.0, float((rq_[hi_] / (rc_ * 0.96)).max()))
        if grow_ > 1.0:
            sx, sy = sx * grow_, sy * grow_
            rq_ = rq_ / grow_
        cr_ = np.array(sorted([(r, h) for r, h in prof if h >= prof[:, 1].max() * 0.15]))
        inn_ = rq_ < rc_ * 0.96
        lift_ = 0.0
        if inn_.any():
            lift_ = max(0.0, float((hq_[inn_] - np.interp(rq_[inn_], cr_[:, 0], cr_[:, 1]) + 0.006).max()))
        c = c + up * lift_
        print(
            '%s: fitted over the %s, crown %.0f%% wider, %.1f cm higher'
            % (pc['name'], pc['fit'], 100 * (grow_ - 1), 100 * lift_)
        )
    for r, h in prof:
        for k in range(ns):
            th = 2 * math.pi * k / ns
            s_, f_ = math.sin(th), math.cos(th)
            hh = (
                h
                + curl * max(0.0, r - r0 * 1.15) * abs(s_) ** 1.5
                - curl * 0.35 * max(0.0, r - r0 * 1.15) * max(0, f_) ** 2
            )
            rr = r * (
                1 - pinch * max(0.0, f_) ** 3 * min(1.0, h / max(prof[:, 1].max(), 1e-6)) if r <= r0 * 1.05 else 1
            )
            if (
                tri
            ):
                b_ = max(0.0, r - r0 * 1.05)
                c3 = math.cos(3 * th)
                hh += tri * b_ * (1.0 - max(0.0, c3) ** 2)
                rr *= 1 + 0.18 * max(0.0, c3) * min(1.0, b_ / 0.03)
            V.append(c + up * hh + sd * s_ * rr * sx + fw * f_ * rr * sy)
    shut = len(prof) > 2 and np.allclose(prof[0], prof[-1])
    F_ = ring_faces(len(prof), ns, cap0=not shut, cap1=not shut)
    if pc.get(
        'open'
    ):
        hw_ = math.radians(float(ev(pc['open']))) / 2

        def _front(f):
            ks_ = [i % ns for i in f]
            a_ = math.atan2(
                sum(math.sin(2 * math.pi * k / ns) for k in ks_), sum(math.cos(2 * math.pi * k / ns) for k in ks_)
            )
            return abs(a_) < hw_

        F_ = [f for f in F_ if len(f) == 4 and not _front(f)]
    if pc.get(
        'only'
    ):
        on_ = pc['only']
        if isinstance(on_, list):
            lo_, hi_ = float(ev(on_[0])), float(ev(on_[1]))
            nk_ = max(8, ns // 4)
            V = []
            for ri_, (r, h) in enumerate(prof):
                hw_ = math.radians(lo_ + (hi_ - lo_) * ri_ / max(1, len(prof) - 1)) / 2
                for k in range(nk_ + 1):
                    th = -hw_ + 2 * hw_ * k / nk_
                    s_, f_ = math.sin(th), math.cos(th)
                    V.append(c + up * h + sd * s_ * r * sx + fw * f_ * r * sy)
            F_ = [
                (a_ * (nk_ + 1) + k, a_ * (nk_ + 1) + k + 1, (a_ + 1) * (nk_ + 1) + k + 1, (a_ + 1) * (nk_ + 1) + k)
                for a_ in range(len(prof) - 1)
                for k in range(nk_)
            ]
        else:
            hw_ = math.radians(float(ev(on_))) / 2

            def _in(f):
                ks_ = [i % ns for i in f]
                a_ = math.atan2(
                    sum(math.sin(2 * math.pi * k / ns) for k in ks_), sum(math.cos(2 * math.pi * k / ns) for k in ks_)
                )
                return abs(a_) < hw_

            F_ = [f for f in F_ if len(f) == 4 and _in(f)]
    return solid(pc['name'], V, F_, pc)


def skirt(pc):
    """a coat's tails or a skirt hanging from `top` to `hem` (heights): each ring is the body's outline at its height,
    never in from the ring above (it hangs over both legs, not round each), `lift` off it and flared `flare` at the
    hem; open at the front by `open` degrees each side at the top and at the hem ([top, hem]) and, below `vent`
    ({"top": z, "w": degrees}), at the back (a tail comes out there). Its weights go from the pelvis at the top to
    the thigh it hangs over at the hem (`follow`, `spread`), so it follows a stride without splitting"""
    z0, z1 = float(ev(pc['top'])), float(ev(pc['hem']))
    nr = pc.get('rings', 18)
    nc = pc.get('cols', 24)
    NB_ = 96
    lift = float(ev(pc.get('lift', 0.02)))
    flare = float(ev(pc.get('flare', 0.03)))
    op = ev(pc.get('open', [12, 30]))
    fpw = float(pc.get('flare_pow', 1.5))
    vt = pc.get('vent')
    vtop = float(ev(vt['top'])) if vt else -1e9
    vw = math.radians(float(vt['w'])) if vt else 0.0
    vbot = (
        float(ev(vt.get('bottom', -1e9))) if vt else -1e9
    )
    arm = WB_arm < 0.3
    band = arm & (np.abs(PB[:, 2] - z0) < 0.015)
    reach = float(ev(pc.get('reach', 0.26)))
    cx, cy = 0.0, float(PB[band, 1].mean())

    def outline(z):
        m_ = arm & (np.abs(PB[:, 2] - z) < 0.012)
        d_ = PB[m_, :2] - [cx, cy]
        th_ = np.arctan2(d_[:, 0], -d_[:, 1]) % (2 * math.pi)
        r_ = np.hypot(d_[:, 0], d_[:, 1])
        k_ = r_ < reach
        th_, r_ = th_[k_], r_[k_]
        R_ = np.full(NB_, np.nan)
        b_ = (th_ / (2 * math.pi) * NB_).astype(int) % NB_
        for k in range(NB_):
            if (b_ == k).any():
                R_[k] = r_[b_ == k].max()
        ok_ = ~np.isnan(R_)
        idx_ = np.arange(NB_)
        if not ok_.any():
            return np.zeros(NB_)
        R_ = np.interp(idx_, np.r_[idx_[ok_] - NB_, idx_[ok_], idx_[ok_] + NB_], np.r_[R_[ok_], R_[ok_], R_[ok_]])
        for _ in range(3):
            R_ = 0.25 * np.roll(R_, 1) + 0.5 * R_ + 0.25 * np.roll(R_, -1)
        return R_

    zs = np.linspace(z0, z1, nr)
    Rs = []
    prev = None
    for z in zs:
        R_ = outline(z)
        R_ = R_ if prev is None else np.maximum(R_, prev)
        prev = R_
        Rs.append(R_)

    def rad(i, th):
        return np.interp(th / (2 * math.pi) * NB_, np.arange(NB_ + 1), np.r_[Rs[i], Rs[i][:1]])

    V, F = [], []
    for side in (1, -1):
        base = len(V)
        for i, z in enumerate(zs):
            t = (z0 - z) / max(z0 - z1, 1e-6)
            a0 = math.radians(op[0] + (op[1] - op[0]) * t)
            a1 = math.pi - (vw * min(1.0, (vtop - z) / 0.04, (z - vbot) / 0.04) if vbot < z < vtop else 0.0)
            if pc.get(
                'only'
            ):
                on_ = ev(pc['only'])
                a1 = math.radians(on_[0] + (on_[1] - on_[0]) * t)
            for k in range(nc + 1):
                th = a0 + (a1 - a0) * k / nc
                r = rad(i, th if side > 0 else 2 * math.pi - th) + lift + flare * t**fpw
                V.append((cx + side * r * math.sin(th), cy - r * math.cos(th), z))
        for i in range(nr - 1):
            for k in range(nc):
                a, b = base + i * (nc + 1) + k, base + i * (nc + 1) + k + 1
                q = [a, b, b + nc + 1, a + nc + 1]
                F.append(q if side < 0 else q[::-1])
    o = solid(pc['name'], V, F, pc)
    bm = bmesh.new()
    bm.from_mesh(o.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-5)
    bm.to_mesh(o.data)
    bm.free()
    gp = o.vertex_groups.new(name='pelvis')
    gl = o.vertex_groups.new(name='thigh.L')
    gr = o.vertex_groups.new(name='thigh.R')
    fol = float(pc.get('follow', 0.95))
    spr = float(pc.get('spread', 0.13))
    rmp = float(pc.get('ramp', 1.8))
    xh = {s_: float(J['thigh.' + s_][0][0]) for s_ in 'LR'}
    lg_ = pc.get('legs')
    kw_ = {'L': 0.0, 'R': 0.0}
    if lg_:
        lsp_ = float(lg_.get('split', 0.06))
        lkn_ = float(lg_.get('knee', 1.0))
        lbd_ = float(lg_.get('band', 0.1))
        zkn_ = {s_: float(J['knee.' + s_][0][2]) for s_ in 'LR'}
        gk_ = {s_: o.vertex_groups.new(name='knee.' + s_) for s_ in 'LR'}
    for v in o.data.vertices:
        t = (z0 - v.co.z) / max(z0 - z1, 1e-6)
        d_ = np.array([v.co.x - cx, v.co.y - cy])
        th = math.atan2(abs(d_[0]), -d_[1])
        s_t = sm(t * rmp)
        side_w = 0.5 * s_t * math.sin(th) ** 0.5
        w_ = {s_: fol * s_t * max(0.0, 1 - abs(v.co.x - xh[s_]) / spr) for s_ in 'LR'}
        w_['L' if v.co.x > 0 else 'R'] = max(w_['L' if v.co.x > 0 else 'R'], side_w)
        sf_ = pc.get('skin_follow', True)
        if sf_ is True:
            _, ni_ = kdB.query(
                tuple(v.co)
            )
            for s_ in 'LR':
                w_[s_] = max(w_[s_], float(WB.get('thigh.' + s_, np.zeros(len(PB)))[ni_]))
        elif sf_:
            ix_ = kdB.query_ball_point(tuple(v.co), float(sf_) + kdB.query(tuple(v.co))[0])
            for s_ in 'LR':
                wt_ = WB.get('thigh.' + s_)
                if wt_ is not None and ix_:
                    w_[s_] = max(w_[s_], float(pc.get('skin_scale', 0.8)) * float(np.mean(wt_[ix_])))
        if lg_:
            fr_ = 0.5 * (1 + math.cos(th))
            rb_ = float(lg_.get('ramp_back', 1.8))
            sb_ = float(lg_.get('split_back', 0.15))
            rmv_ = rb_ + (rmp - rb_) * fr_
            spv_ = sb_ + (lsp_ - sb_) * fr_
            sL_ = float(sm((v.co.x + spv_) / (2 * spv_)))
            leg_ = fol * float(sm(t * rmv_))
            w_ = {'L': leg_ * sL_, 'R': leg_ * (1 - sL_)}
            for s_ in 'LR':
                k_ = lkn_ * float(sm((zkn_[s_] - v.co.z) / lbd_))
                kw_[s_] = w_[s_] * k_
                w_[s_] *= 1 - k_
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
        if lg_:
            for s_ in 'LR':
                if kw_[s_] > 0:
                    gk_[s_].add([v.index], kw_[s_], 'REPLACE')
    o.data.polygons.foreach_set('use_smooth', [True] * len(o.data.polygons))
    if pc.get('thick'):
        so = o.modifiers.new('thick', 'SOLIDIFY')
        so.thickness = float(pc['thick'])
        so.offset = -1
    print('%s: tails from %.2f to %.2f m, %.0f to %.0f degrees open at the front' % (o.name, z0, z1, op[0], op[1]))
    return o


def glove(pc):
    """a glove over a hand object (`object`: "hand_{s}"): the hand's own mesh copied, grown `lift` out along its
    normals and weighted as the hand is, so it bends with the fingers; the faces the `bare` bones hold by more than half
    are left out (a fingerless glove leaves the last joints bare: a character, 11-13)"""
    src = bpy.data.objects.get(pc['object'])
    if not src:
        sys.exit('dress: no %s to put %s on' % (pc['object'], pc['name']))
    o = src.copy()
    o.data = src.data.copy()
    o.name = o.data.name = 'part_' + pc['name']
    sc.collection.objects.link(o)
    o.modifiers.clear()
    o.data.materials.clear()
    P_, N_, W_ = mesh_arrays(o)
    bw = wsum(W_, len(P_))(*pc.get('bare', []))
    bm_ = bmesh.new()
    bm_.from_mesh(o.data)
    bm_.verts.ensure_lookup_table()
    gone_ = [f for f in bm_.faces if sum(bw[v.index] > 0.5 for v in f.verts) * 2 > len(f.verts)]
    bmesh.ops.delete(bm_, geom=gone_, context='FACES')
    bmesh.ops.delete(bm_, geom=[v for v in bm_.verts if not v.link_faces], context='VERTS')
    hs_ = int(pc.get('hem_smooth', 0))
    if hs_:
        from mathutils.bvhtree import BVHTree

        bt_ = BVHTree.FromBMesh(bm_)
        ed_ = [v for v in bm_.verts if v.is_boundary]
        nb_ = {v.index: [e.other_vert(v) for e in v.link_edges if e.is_boundary] for v in ed_}
        for _ in range(hs_):
            nw_ = {
                v.index: (v.co * 0.5 + (nb_[v.index][0].co + nb_[v.index][1].co) * 0.25)
                if len(nb_[v.index]) == 2
                else v.co.copy()
                for v in ed_
            }
            for v in ed_:
                hit_ = bt_.find_nearest(nw_[v.index])
                v.co = hit_[0] if hit_[0] is not None else nw_[v.index]
        bm_.normal_update()
    lf = float(pc.get('lift', 0.002))
    for v in bm_.verts:
        v.co += v.normal * lf
    bm_.to_mesh(o.data)
    bm_.free()
    o.data.update()
    mt = material(pc['name'], pc['material'])
    o.data.materials.append(mt)
    bind(o)
    uv_metres(o, mt['tile'])
    print('%s: %d points over %s, %d faces left bare' % (o.name, len(o.data.vertices), src.name, len(gone_)))
    return o


_nb = []
for pc in OF['pieces']:
    for sd in ['L', 'R'] if pc.get('mirror') else [None]:
        for b_ in ([pc['bone']] if pc.get('bone') else []) + list(pc.get('chain') or []):
            b_ = b_.replace('{s}', sd) if sd else b_
            if b_ not in J:
                _nb.append('%s: %s' % (pc['name'], b_))
if _nb:
    raise SystemExit('dress: pieces name bones the rig does not have (L952): ' + ', '.join(_nb))

_fw = [
    pc['name']
    for pc in OF['pieces']
    if _re.match(r'^(boots?|shoes?|socks?|gloves?|mitts?|mittens?)(\.[LR])?$', pc['name'])
    and pc.get('type', 'skin') not in ('skin', 'glove')
]
if _fw:
    raise SystemExit(
        'dress: footwear and gloves are laid on the skin they cover (type skin or glove), not built round a bone (L957): '
        + ', '.join(_fw)
    )
_mo = bpy.data.objects.get('shape_mouth')
MOUTH_FRONT = None
if _mo is not None and len(_mo.data.vertices):
    _mp = np.array([v.co for v in _mo.data.vertices])
    MOUTH_FRONT = _mp[_mp[:, 1] < _mp[:, 1].min() + 0.003].mean(0)
for nm in OF.get('hide', []):
    o = bpy.data.objects.get(nm)
    if o:
        bpy.data.objects.remove(o)
made = []


def hair_piece(pc):
    ob, cap = HAIR.build(
        pc,
        {
            'bpy': bpy,
            'bmesh': bmesh,
            'Vector': Vector,
            'body': body,
            'PB': PB,
            'NB': NB,
            'WB': WB,
            'wsum': wsum,
            'L': L,
            'J': J,
            'ev': ev,
            'sc': sc,
            'out': out,
            'bind': bind,
            'material': material,
            'BTRI': BTRI,
            'skel': skel,
        },
    )
    made.append(cap)
    cap['kind'] = 'hair'
    return ob


for pc in OF['pieces']:
    for sd, sg in [('L', 1), ('R', -1)] if pc.get('mirror') else [(None, 0)]:
        p_ = pc
        if sd:
            p_ = json.loads(json.dumps(pc).replace('{s}', sd).replace('SX', str(sg)))
            p_['name'] = pc['name'] + '.' + sd
        made.append(
            {
                'skin': skin_piece,
                'tube': tube,
                'ellipsoid': ellipsoid,
                'cyl': cyl,
                'lathe': lathe,
                'skirt': skirt,
                'glove': glove,
                'hair': hair_piece,
            }[p_.get('type', 'skin')](p_)
        )
        made[-1]['kind'] = p_.get('type', 'skin')
        if p_.get('type', 'skin') == 'skin':
            am_ = [
                m_ for m_ in made[-1].modifiers if m_.type == 'ARMATURE' and m_.show_viewport
            ]
            for m_ in am_:
                m_.show_viewport = False
            made[-1].data.update()
            bpy.context.view_layer.update()
            dg = bpy.context.evaluated_depsgraph_get()
            e_ = made[-1].evaluated_get(dg)
            me_ = e_.to_mesh()
            GARM[p_['name']] = GARM[pc['name']] = np.array([v.co for v in me_.vertices])
            e_.to_mesh_clear()
            for m_ in am_:
                m_.show_viewport = True
if OF.get('skin_hide'):
    sel_ = np.asarray(
        ev(
            OF['skin_hide'],
            {
                'x': PB[:, 0],
                'y': PB[:, 1],
                'z': PB[:, 2],
                'nx': NB[:, 0],
                'ny': NB[:, 1],
                'nz': NB[:, 2],
                'W': wsum(WB, len(PB)),
                'T': along(PB),
            },
        ),
        bool,
    )
    bm_ = bmesh.new()
    bm_.from_mesh(body.data)
    bm_.verts.ensure_lookup_table()
    gone_ = [f for f in bm_.faces if all(sel_[v.index] for v in f.verts)]
    bmesh.ops.delete(bm_, geom=gone_, context='FACES')
    bm_.to_mesh(body.data)
    bm_.free()
    body.data.update()
    print('dress: %d skin faces under the clothes taken out' % len(gone_))
if OF.get('skin_under'):
    zc_ = float(ev(OF['skin_under']['z']))
    bm_ = bmesh.new()
    bm_.from_mesh(body.data)
    gone_ = [f for f in bm_.faces if all(v.co.z < zc_ for v in f.verts)]
    bmesh.ops.delete(bm_, geom=gone_, context='FACES')
    bm_.to_mesh(body.data)
    bm_.free()
    body.data.update()
    print('dress: %d skin faces under %.2f m taken out (inside the boots)' % (len(gone_), zc_))
for o_ in made:
    for a_, b_ in BAL_.items():
        for g_ in list(o_.vertex_groups):
            if g_.name.startswith(a_) and g_.name[len(a_) :] in ('', '.L', '.R'):
                nn_ = b_ + g_.name[len(a_) :]
                if nn_ in o_.vertex_groups:
                    continue
                g_.name = nn_
OUTFIT = {'pieces': [o.name for o in made], 'outfit': os.path.basename(ofile)}
body.data['outfit'] = json.dumps(OUTFIT)
bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(os.path.join(out, 'dressed.blend')))

views = [int(x) for x in flag('--views', '0,90,180,270').split(',') if x]
if views:
    sc.render.engine = 'CYCLES'
    sc.cycles.samples = int(flag('--samples', 24))
    sc.cycles.device = 'CPU'
    sc.cycles.transparent_max_bounces = 128
    sc.render.resolution_x, sc.render.resolution_y = 640, 960
    w = bpy.data.worlds.new('w')
    sc.world = w
    w.use_nodes = True
    w.node_tree.nodes['Background'].inputs[1].default_value = 0.6
    ld = bpy.data.lights.new('key', 'SUN')
    ld.energy = 3.5
    lo = bpy.data.objects.new('key', ld)
    sc.collection.objects.link(lo)
    lo.rotation_euler = (math.radians(50), 0, math.radians(-30))
    cd = bpy.data.cameras.new('cam')
    cd.type = 'ORTHO'
    cam = bpy.data.objects.new('cam', cd)
    sc.collection.objects.link(cam)
    sc.camera = cam
    shots = [('view', a, L.top * 1.12, L.top / 2) for a in views]
    if flag('--close') == 'head':
        shots += [('head', a, 0.42, (L.chin + L.top) / 2) for a in views]
    for kind, a, size, zc in shots:
        cd.ortho_scale = size
        r = math.radians(a)
        cam.location = (math.sin(r) * 6, -math.cos(r) * 6, zc)
        cam.rotation_euler = (math.pi / 2, 0, r)
        sc.render.filepath = os.path.join(out, '%s-%03d.png' % (kind, a))
        bpy.ops.render.render(write_still=True)
print('dress: wrote %s' % out)
