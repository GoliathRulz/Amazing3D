import math
import os
import sys
import json
import struct
import io
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'rig'))
from formula import formula

a = sys.argv[1:]


def opt(k, d):
    return a[a.index(k) + 1] if k in a else d


IN, OUT = a[0], a[1]
REG = opt('--region', None)
if not REG:
    sys.exit('furclump: --region is required (where the fur is)')
AMP, SIZE, SEED, SHADE, MAT = (
    float(opt('--amp', 0.010)),
    float(opt('--size', 0.035)),
    int(opt('--seed', 7)),
    float(opt('--shade', 0.25)),
    opt('--mat', 'baked_body'),
)
SINK = float(opt('--sink', 0.5))
STRANDS = float(opt('--strands', 'nan'))
STRANDS = None if math.isnan(STRANDS) else STRANDS

b = open(IN, 'rb').read()
jl = struct.unpack('<I', b[12:16])[0]
J = json.loads(b[20 : 20 + jl])
o = 20 + jl
bl = struct.unpack('<I', b[o : o + 4])[0]
BIN = bytearray(b[o + 8 : o + 8 + bl])
mat = next((m for m in J['materials'] if m.get('name') == MAT), None)
if mat is None:
    sys.exit('furclump: no material named %s' % MAT)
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
if not prims:
    sys.exit('furclump: material %s has no primitive with normals' % MAT)
rng = np.random.default_rng(SEED)
moved = 0
Fmaps = []
for pr in prims:
    P = read(pr['attributes']['POSITION']).astype(float)
    N = read(pr['attributes']['NORMAL']).astype(float)
    I = read(pr['indices']).reshape(-1, 3).astype(np.int64) if 'indices' in pr else np.arange(len(P)).reshape(-1, 3)
    x, y, z = P[:, 0], -P[:, 2], P[:, 1]
    nx, ny, nz = N[:, 0], -N[:, 2], N[:, 1]
    ok = np.asarray(formula(REG, {'np': np, 'x': x, 'y': y, 'z': z, 'nx': nx, 'ny': ny, 'nz': nz}), bool)
    if not ok.any():
        continue
    key = np.round(P * 1e5).astype(np.int64)
    uk, inv = np.unique(key, axis=0, return_inverse=True)
    inv = inv.reshape(-1)
    UP = np.zeros((len(uk), 3))
    np.add.at(UP, inv, P)
    UP /= np.bincount(inv, minlength=len(uk))[:, None]
    uok = np.zeros(len(uk), bool)
    uok[inv[ok]] = True

    def unormals(Q):
        fn = np.cross(Q[inv[I[:, 1]]] - Q[inv[I[:, 0]]], Q[inv[I[:, 2]]] - Q[inv[I[:, 0]]])
        Nn = np.zeros_like(Q)
        for c in range(3):
            np.add.at(Nn, inv[I[:, c]], fn)
        return Nn / np.maximum(np.linalg.norm(Nn, axis=1, keepdims=True), 1e-12)

    UN = unormals(UP)
    pts = UP[uok]
    cell = np.floor(pts / SIZE).astype(np.int64)
    _, first = np.unique(cell, axis=0, return_index=True)
    C = pts[first] + rng.uniform(-0.35, 0.35, (len(first), 3)) * SIZE
    H = rng.uniform(0.4, 1.0, len(C)) * AMP
    R = rng.uniform(0.8, 1.25, len(C)) * SIZE * 0.75
    from scipy.spatial import cKDTree

    tr = cKDTree(C)
    dd, ii = tr.query(pts, k=min(8, len(C)))
    dd = dd.reshape(len(pts), -1)
    ii = ii.reshape(len(pts), -1)
    bump = H[ii] * np.clip(1 - (dd / R[ii]) ** 2, 0, 1) ** 2
    F = bump.max(1)
    if STRANDS is not None:
        rad = np.hypot(pts[:, 0], pts[:, 1] - STRANDS)
        arc = np.arctan2(pts[:, 0], pts[:, 1] - STRANDS) * np.maximum(rad, 1e-6)
        wav = 0.2 * SIZE * np.sin(pts[:, 2] * 2 * np.pi / (10 * SIZE) + rng.uniform(0, 6.28))
        F = AMP * (0.5 + 0.5 * np.cos(2 * np.pi * (arc + wav) / SIZE)) ** 2
    Fraw = F.copy()
    F = F - SINK * AMP
    out_ = UP[~uok]
    if len(out_):
        de, _ = cKDTree(out_).query(pts)
        F *= np.clip(de / 0.02, 0, 1)
    UF = np.zeros(len(uk))
    UF[uok] = F
    UR = np.zeros(len(uk))
    UR[uok] = Fraw
    NP = UP + UN * UF[:, None]
    NN = unormals(NP)
    P2 = NP[inv]
    N2 = np.where(uok[inv][:, None], NN[inv], N)
    if STRANDS is not None:
        N2 = N
    P2[~uok[inv]] = P[~uok[inv]]
    pa = J['accessors'][pr['attributes']['POSITION']]
    write(pr['attributes']['POSITION'], np.stack([P2[:, 0], P2[:, 1], P2[:, 2]], 1))
    write(pr['attributes']['NORMAL'], N2)
    pa['min'] = [float(v) for v in P2.min(0)]
    pa['max'] = [float(v) for v in P2.max(0)]
    moved += int(uok[inv].sum())
    if 'TEXCOORD_0' in pr['attributes']:
        Fmaps.append((read(pr['attributes']['TEXCOORD_0']).astype(float), I, UR[inv] / max(AMP, 1e-9), uok[inv], P))
    print(
        'furclump: %d tufts, %d vertices moved %.1f to %.1f mm (mean %.1f mm)'
        % (len(C), int(uok[inv].sum()), 1000 * UF[uok].min(), 1000 * UF.max(), 1000 * UF[uok].mean())
    )
if not moved:
    sys.exit('furclump: --region took no vertex of %s' % MAT)

NEWV = {}
if SHADE > 0 and Fmaps and 'baseColorTexture' in mat.get('pbrMetallicRoughness', {}):
    from PIL import Image, ImageDraw

    ti = mat['pbrMetallicRoughness']['baseColorTexture']['index']
    T_ = J['textures'][ti]
    ii_ = (
        T_['source']
        if 'source' in T_
        else next(e['source'] for e in T_.get('extensions', {}).values() if 'source' in e)
    )
    im = J['images'][ii_]
    bv = J['bufferViews'][im['bufferView']]
    raw = bytes(BIN[bv.get('byteOffset', 0) : bv.get('byteOffset', 0) + bv['byteLength']])
    img = Image.open(io.BytesIO(raw)).convert('RGB')
    A = np.asarray(img).astype(float)
    S = Image.new('L', img.size, 0)
    dr = ImageDraw.Draw(S)
    ph_ = rng.uniform(0, 6.28)
    for UV, I, f, okv, PP in Fmaps:
        if STRANDS is not None:
            Sa = np.asarray(S).astype(float)
            for t in I[okv[I].all(1)]:
                q = UV[t] * [img.width, img.height]
                x0, y0 = np.floor(q.min(0)).astype(int)
                x1, y1 = np.ceil(q.max(0)).astype(int)
                gx, gy = np.meshgrid(
                    np.arange(max(x0, 0), min(x1 + 1, img.width)), np.arange(max(y0, 0), min(y1 + 1, img.height))
                )
                if not gx.size:
                    continue
                px = np.stack([gx.ravel() + 0.5, gy.ravel() + 0.5], 1)
                d = q[1:] - q[0]
                den = d[0, 0] * d[1, 1] - d[0, 1] * d[1, 0]
                if abs(den) < 1e-12:
                    continue
                r = px - q[0]
                b1 = (r[:, 0] * d[1, 1] - r[:, 1] * d[1, 0]) / den
                b2 = (d[0, 0] * r[:, 1] - d[0, 1] * r[:, 0]) / den
                b0 = 1 - b1 - b2
                ins = (b0 >= -0.02) & (b1 >= -0.02) & (b2 >= -0.02)
                if not ins.any():
                    continue
                Q = b0[ins, None] * PP[t[0]] + b1[ins, None] * PP[t[1]] + b2[ins, None] * PP[t[2]]
                rad = np.hypot(Q[:, 0], Q[:, 1] - STRANDS)
                arc = np.arctan2(Q[:, 0], Q[:, 1] - STRANDS) * rad
                wav = 0.2 * SIZE * np.sin(Q[:, 2] * 2 * np.pi / (10 * SIZE) + ph_) + 0.1 * SIZE * np.sin(
                    Q[:, 2] * 2 * np.pi / (3.7 * SIZE) + 2 * ph_
                )
                Sa[gy.ravel()[ins], gx.ravel()[ins]] = 255 * (
                    1 - (0.5 + 0.5 * np.cos(2 * np.pi * (arc + wav) / SIZE)) ** 2
                )
            S = Image.fromarray(Sa.astype(np.uint8))
            dr = ImageDraw.Draw(S)
            continue
        for t in I[okv[I].all(1)]:
            v = int(255 * float(np.clip(1 - f[t].mean(), 0, 1)))
            dr.polygon([(UV[k, 0] * img.width, UV[k, 1] * img.height) for k in t], fill=v)
    from scipy.ndimage import gaussian_filter

    Sm = gaussian_filter(np.asarray(S).astype(float) / 255, 0.6 if STRANDS is not None else 1.2)
    A = A * (1 - SHADE * Sm)[:, :, None]
    buf = io.BytesIO()
    mime = im.get('mimeType', 'image/png')
    fmt = 'JPEG' if 'jpeg' in mime else 'WEBP' if 'webp' in mime else 'PNG'
    Image.fromarray(np.clip(A, 0, 255).astype(np.uint8)).save(
        buf, fmt, **({'quality': 92} if fmt == 'JPEG' else {'lossless': True} if fmt == 'WEBP' else {})
    )
    NEWV[im['bufferView']] = buf.getvalue()
    print('furclump: creases shaded up to %d%% (--shade)' % round(100 * SHADE))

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
