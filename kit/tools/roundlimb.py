import os
import sys
import json
import struct
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'rig'))
from formula import formula

a = sys.argv[1:]
if '--' in a:
    a = a[a.index('--') + 1 :]


def opt(k, d):
    return a[a.index(k) + 1] if k in a else d


IN, OUT = a[0], a[1]
AX = [float(v) for v in opt('--axis', '').split(',')]
R0, R1 = (float(v) for v in opt('--r', '0.1,0.1').split(','))
T0, T1 = (float(v) for v in opt('--t', '0,1').split(','))
REG = opt('--region', None)
BL = float(opt('--blend', 0.03))
MAT = opt('--mat', 'baked_body')


def _round(Q):
    NQ = Q.copy()
    hit = np.zeros(len(Q), bool)
    for sx in (1, -1) if '--mirror-x' in a else (1,):
        p0 = np.array([sx * AX[0], AX[1], AX[2]])
        p1 = np.array([sx * AX[3], AX[4], AX[5]])
        L = np.linalg.norm(p1 - p0)
        d = (p1 - p0) / L
        t = (Q - p0) @ d
        rv = Q - p0 - np.outer(t, d)
        r = np.linalg.norm(rv, axis=1)
        u = t / L
        tgt = R0 + (R1 - R0) * np.clip((u - T0) / max(T1 - T0, 1e-9), 0, 1)
        ok = (
            (r < float(opt('--rmax', 1.6 * max(R0, R1))))
            & (r > float(opt('--rmin', 0.0)))
            & (u > T0 - BL / L)
            & (u < T1 + BL / L)
        )
        if REG:
            ok &= np.asarray(formula(REG, {'np': np, 'x': Q[:, 0], 'y': Q[:, 1], 'z': Q[:, 2]}), bool)
        w = np.clip(np.minimum(u - T0, T1 - u) * L / BL + 1, 0, 1)
        nr = r + (tgt - r) * w
        mv = ok & (r > 1e-6)
        NQ[mv] = p0 + np.outer(t[mv], d) + rv[mv] * (nr[mv] / r[mv])[:, None]
        hit |= mv
        full = mv & (w >= 1)
        print(
            'roundlimb: %s side %d vertices to r %.3f..%.3f (they were %.3f..%.3f)'
            % (
                'L' if sx > 0 else 'R',
                int(mv.sum()),
                R0,
                R1,
                r[full].min() if full.any() else 0,
                r[full].max() if full.any() else 0,
            )
        )
    return NQ, hit


if IN.endswith('.blend'):
    import bpy
    from mathutils import Vector

    bpy.ops.wm.open_mainfile(filepath=IN)
    ob = max((o for o in bpy.data.objects if o.type == 'MESH'), key=lambda o: len(o.data.vertices))
    mw = ob.matrix_world
    mi_ = mw.inverted()
    Q = np.array([tuple(mw @ v.co) for v in ob.data.vertices])
    NQ, hit = _round(Q)
    if not hit.any():
        sys.exit('roundlimb: no vertex of %s near the axis' % ob.name)
    for i in np.nonzero(hit)[0]:
        ob.data.vertices[i].co = mi_ @ Vector(NQ[i])
    ob.data.update()
    bpy.ops.wm.save_as_mainfile(filepath=OUT)
    print('roundlimb: %s rounded, saved %s' % (ob.name, OUT))
    sys.exit(0)
b = open(IN, 'rb').read()
jl = struct.unpack('<I', b[12:16])[0]
J = json.loads(b[20 : 20 + jl])
o = 20 + jl
bl = struct.unpack('<I', b[o : o + 4])[0]
BIN = bytearray(b[o + 8 : o + 8 + bl])
mat = next((m for m in J['materials'] if m.get('name') == MAT), None)
if mat is None:
    sys.exit('roundlimb: no material named %s' % MAT)
mi = J['materials'].index(mat)


def view(k):
    A_ = J['accessors'][k]
    v_ = J['bufferViews'][A_['bufferView']]
    n_ = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4}[A_['type']]
    dt = {5126: np.float32, 5125: np.uint32, 5123: np.uint16, 5121: np.uint8}[A_['componentType']]
    st = v_.get('byteStride', 0)
    o2 = v_.get('byteOffset', 0) + A_.get('byteOffset', 0)
    isz = np.dtype(dt).itemsize * n_
    return dt, n_, st or isz, o2, isz, A_['count']


def read(k):
    dt, n_, st, o2, isz, cnt = view(k)
    rows = (
        np.frombuffer(bytes(BIN[o2 : o2 + cnt * st]) + b'\0' * (st - isz), np.uint8)[: cnt * st]
        .reshape(cnt, st)[:, :isz]
        .copy()
    )
    return rows.view(dt).reshape(cnt, n_)


def write(k, arr):
    dt, n_, st, o2, isz, cnt = view(k)
    arr = np.ascontiguousarray(arr.astype(dt)).view(np.uint8).reshape(cnt, isz)
    for i in range(cnt):
        BIN[o2 + i * st : o2 + i * st + isz] = arr[i].tobytes()


prims = [
    pr for me in J['meshes'] for pr in me['primitives'] if pr.get('material') == mi and 'NORMAL' in pr['attributes']
]
moved = 0
for pr in prims:
    P = read(pr['attributes']['POSITION']).astype(float)
    N = read(pr['attributes']['NORMAL']).astype(float)
    I = read(pr['indices']).reshape(-1, 3).astype(np.int64) if 'indices' in pr else np.arange(len(P)).reshape(-1, 3)
    key = np.round(P * 1e5).astype(np.int64)
    uk, inv = np.unique(key, axis=0, return_inverse=True)
    inv = inv.reshape(-1)
    UP = np.zeros((len(uk), 3))
    np.add.at(UP, inv, P)
    UP /= np.bincount(inv, minlength=len(uk))[:, None]
    Q = np.c_[UP[:, 0], -UP[:, 2], UP[:, 1]]
    NQ = Q.copy()
    hit = np.zeros(len(Q), bool)
    for sx in (1, -1) if '--mirror-x' in a else (1,):
        p0 = np.array([sx * AX[0], AX[1], AX[2]])
        p1 = np.array([sx * AX[3], AX[4], AX[5]])
        L = np.linalg.norm(p1 - p0)
        d = (p1 - p0) / L
        t = (Q - p0) @ d
        rv = Q - p0 - np.outer(t, d)
        r = np.linalg.norm(rv, axis=1)
        u = t / L
        tgt = R0 + (R1 - R0) * np.clip((u - T0) / max(T1 - T0, 1e-9), 0, 1)
        ok = (
            (r < float(opt('--rmax', 1.6 * max(R0, R1))))
            & (r > float(opt('--rmin', 0.0)))
            & (u > T0 - BL / L)
            & (u < T1 + BL / L)
        )
        if REG:
            ok &= np.asarray(formula(REG, {'np': np, 'x': Q[:, 0], 'y': Q[:, 1], 'z': Q[:, 2]}), bool)
        w = np.clip(np.minimum(u - T0, T1 - u) * L / BL + 1, 0, 1)
        nr = r + (tgt - r) * w
        mv = ok & (r > 1e-6)
        NQ[mv] = p0 + np.outer(t[mv], d) + rv[mv] * (nr[mv] / r[mv])[:, None]
        hit |= mv
        print(
            'roundlimb: %s side %d vertices to r %.3f..%.3f (they were %.3f..%.3f)'
            % (
                'L' if sx > 0 else 'R',
                int(mv.sum()),
                R0,
                R1,
                r[mv & (w >= 1)].min() if (mv & (w >= 1)).any() else 0,
                r[mv & (w >= 1)].max() if (mv & (w >= 1)).any() else 0,
            )
        )
    NP = np.c_[NQ[:, 0], NQ[:, 2], -NQ[:, 1]]

    def unormals(X):
        fn = np.cross(X[inv[I[:, 1]]] - X[inv[I[:, 0]]], X[inv[I[:, 2]]] - X[inv[I[:, 0]]])
        Nn = np.zeros_like(X)
        for c in range(3):
            np.add.at(Nn, inv[I[:, c]], fn)
        return Nn / np.maximum(np.linalg.norm(Nn, axis=1, keepdims=True), 1e-12)

    NN = unormals(NP)
    P2 = NP[inv]
    N2 = np.where(hit[inv][:, None], NN[inv], N)
    pa = J['accessors'][pr['attributes']['POSITION']]
    write(pr['attributes']['POSITION'], P2)
    write(pr['attributes']['NORMAL'], N2)
    pa['min'] = [float(v) for v in P2.min(0)]
    pa['max'] = [float(v) for v in P2.max(0)]
    moved += int(hit.sum())
if not moved:
    sys.exit('roundlimb: no vertex of %s near the axis' % MAT)
NEWV = {}
views = J['bufferViews']
parts = []
off = 0
for k, v in enumerate(views):
    data = NEWV[k] if k in NEWV else bytes(BIN[v.get('byteOffset', 0) : v.get('byteOffset', 0) + v['byteLength']])
    pad = (-off) % 4
    parts.append(b'\0' * pad)
    off += pad
    v['byteOffset'] = off
    v['byteLength'] = len(data)
    parts.append(data)
    off += len(data)
NB = b''.join(parts)
NB += b'\0' * ((-len(NB)) % 4)
J['buffers'][0]['byteLength'] = len(NB)
js = json.dumps(J, separators=(',', ':')).encode()
js += b' ' * ((-len(js)) % 4)
open(OUT, 'wb').write(
    struct.pack('<III', 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(NB))
    + struct.pack('<II', len(js), 0x4E4F534A)
    + js
    + struct.pack('<II', len(NB), 0x004E4942)
    + NB
)
