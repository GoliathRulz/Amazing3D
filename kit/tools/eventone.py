import os
import sys
import json
import struct
import io
import numpy as np
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'rig'))
from formula import formula

a = sys.argv[1:]


def opt(k, d):
    return a[a.index(k) + 1] if k in a else d


IN, OUT = a[0], a[1]
COL = np.array([float(v) for v in opt('--color', '92,136,126').split(',')])
TOL, KEEP, SIG, MAT = (
    float(opt('--tol', 38)),
    float(opt('--keep', 0.3)),
    float(opt('--sigma', 24)),
    opt('--mat', 'baked_body'),
)

b = open(IN, 'rb').read()
jl = struct.unpack('<I', b[12:16])[0]
J = json.loads(b[20 : 20 + jl])
o = 20 + jl
bl = struct.unpack('<I', b[o : o + 4])[0]
BIN = b[o + 8 : o + 8 + bl]
mat = next((m for m in J['materials'] if m.get('name') == MAT), None)
if mat is None:
    sys.exit('eventone: no material named %s' % MAT)
ti = mat['pbrMetallicRoughness']['baseColorTexture']['index']
T_ = J['textures'][ti]
ii = T_['source'] if 'source' in T_ else next(e['source'] for e in T_.get('extensions', {}).values() if 'source' in e)
im = J['images'][ii]
bv = J['bufferViews'][im['bufferView']]
raw = BIN[bv.get('byteOffset', 0) : bv.get('byteOffset', 0) + bv['byteLength']]
img = Image.open(io.BytesIO(raw)).convert('RGB')
A = np.asarray(img).astype(float)
o_ = np.argsort(COL)
lo_, hi1_, hi2_ = o_[0], o_[2], o_[1]
LEAD = float(opt('--lead', 14))
lead_ = np.minimum(A[:, :, hi1_], A[:, :, hi2_]) - A[:, :, lo_]
d = np.where(lead_ > LEAD, 0.0, TOL * 2)
d = np.maximum(d, TOL * np.clip((LEAD + 10 - lead_) / 10, 0, 1) * 0.0)
d = np.where(lead_ > LEAD, np.clip((LEAD + 12 - lead_) / 12, 0, 1) * TOL * 0.9, TOL * 2)
m = (d < TOL).astype(float)
if '--neutral' in a:
    NS_ = float(opt('--neutral', 14))
    m = ((A.max(2) - A.min(2)) < NS_).astype(float)
    d = np.where(m > 0, 0.0, TOL * 2)
    print('eventone: --neutral %g took %.1f%% of the picture (L1094)' % (NS_, 100 * m.mean()))
REG = opt('--region', None)
if REG:
    from PIL import ImageDraw

    def acc(k):
        A_ = J['accessors'][k]
        v_ = J['bufferViews'][A_['bufferView']]
        n_ = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4}[A_['type']]
        dt = {5126: np.float32, 5125: np.uint32, 5123: np.uint16, 5121: np.uint8}[A_['componentType']]
        st = v_.get('byteStride', 0)
        o2 = v_.get('byteOffset', 0) + A_.get('byteOffset', 0)
        isz = np.dtype(dt).itemsize * n_
        if st and st != isz:
            rows = np.frombuffer(BIN, np.uint8, A_['count'] * st, o2).reshape(-1, st)[:, :isz].copy()
            return rows.view(dt).reshape(-1, n_)
        return np.frombuffer(BIN, dt, A_['count'] * n_, o2).reshape(-1, n_)

    mi = J['materials'].index(mat)
    R = Image.new('L', img.size, 0)
    dr = ImageDraw.Draw(R)
    nt_ = 0
    FM_ = np.zeros((img.height, img.width), bool)
    for me in J['meshes']:
        for pr in me['primitives']:
            if pr.get('material') != mi or 'TEXCOORD_0' not in pr['attributes']:
                continue
            P_ = acc(pr['attributes']['POSITION']).astype(float)
            UV = acc(pr['attributes']['TEXCOORD_0']).astype(float)
            I_ = acc(pr['indices']).reshape(-1, 3) if 'indices' in pr else np.arange(len(P_)).reshape(-1, 3)
            x, y, z = P_[:, 0], -P_[:, 2], P_[:, 1]
            env_ = {'np': np, 'x': x, 'y': y, 'z': z}
            if 'NORMAL' in pr['attributes']:
                N_ = acc(pr['attributes']['NORMAL']).astype(float)
                env_.update(nx=N_[:, 0], ny=-N_[:, 2], nz=N_[:, 1])
            ok = np.asarray(formula(REG, env_), bool)
            for t in I_[ok[I_].all(1)]:
                dr.polygon([(UV[k, 0] * img.width, UV[k, 1] * img.height) for k in t], fill=255)
                nt_ += 1
            if '--fine' in a:
                Nv_ = N_ if 'NORMAL' in pr['attributes'] else np.zeros_like(P_)
                Pf = np.c_[x, y, z]
                Nf = np.c_[Nv_[:, 0], -Nv_[:, 2], Nv_[:, 1]]
                for t in I_[ok[I_].any(1) & ~ok[I_].all(1)]:
                    uv = UV[t] * [img.width, img.height]
                    x0, y0 = np.floor(uv.min(0)).astype(int)
                    x1, y1 = np.ceil(uv.max(0)).astype(int) + 1
                    gx, gy = np.meshgrid(
                        np.arange(max(x0, 0), min(x1, img.width)) + 0.5,
                        np.arange(max(y0, 0), min(y1, img.height)) + 0.5,
                    )
                    if not gx.size:
                        continue
                    (ax, ay), (bx, by), (cx, cy) = uv
                    den = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
                    if abs(den) < 1e-12:
                        continue
                    l0 = ((by - cy) * (gx - cx) + (cx - bx) * (gy - cy)) / den
                    l1 = ((cy - ay) * (gx - cx) + (ax - cx) * (gy - cy)) / den
                    l2 = 1 - l0 - l1
                    ins = (l0 > -0.02) & (l1 > -0.02) & (l2 > -0.02)
                    if not ins.any():
                        continue
                    W_ = np.stack([l0[ins], l1[ins], l2[ins]], 1)
                    Pp = W_ @ Pf[t]
                    Np = W_ @ Nf[t]
                    okp = np.asarray(
                        formula(
                            REG,
                            {
                                'np': np,
                                'x': Pp[:, 0],
                                'y': Pp[:, 1],
                                'z': Pp[:, 2],
                                'nx': Np[:, 0],
                                'ny': Np[:, 1],
                                'nz': Np[:, 2],
                            },
                        ),
                        bool,
                    )
                    FM_[(gy[ins][okp]).astype(int), (gx[ins][okp]).astype(int)] = True
    from scipy.ndimage import binary_dilation

    Rm = binary_dilation((np.asarray(R) > 0) | FM_, iterations=2)
    d = np.where(Rm, 0.0, d)
    m = np.maximum(m, Rm.astype(float))
    if '--only' in a:
        if '--skin' in a:
            Rm = (
                Rm & (A[:, :, 0] - A[:, :, 2] > 40) & (A.mean(2) > float(opt('--skin-min', 120)))
            )
        if '--skin-rg' in a:
            Rm = Rm & (A[:, :, 0] - A[:, :, 1] > float(opt('--skin-rg', 45)))
        if '--not-skin' in a:
            Sk_ = (
                (A[:, :, 0] - A[:, :, 2] > 40)
                & (A.mean(2) > float(opt('--skin-min', 120)))
                & (A[:, :, 0] - A[:, :, 1] > float(opt('--skin-rg', 45)))
            )
            Rm = binary_dilation((np.asarray(R) > 0) | FM_, iterations=2) & ~Sk_
        if '--clean' in a:
            from scipy.ndimage import binary_opening, binary_closing

            CN_ = int(opt('--clean', 4))
            Rg_ = binary_dilation((np.asarray(R) > 0) | FM_, iterations=2)
            Rm = binary_closing(binary_opening(Rm, iterations=CN_), iterations=CN_) & Rg_
        d = np.where(Rm, 0.0, TOL * 2)
        m = Rm.astype(
            float
        )
    print('eventone: --region took %d triangles, %.1f%% of the picture (L1056)' % (nt_, 100 * Rm.mean()))
L = A.mean(2)


def blur(x):
    from scipy.ndimage import gaussian_filter

    return gaussian_filter(x.astype(np.float32), SIG)


Lb = blur(L * m) / np.maximum(blur(m), 1e-4)
if REG:
    Lb = np.where(Rm, blur(L * Rm) / np.maximum(blur(Rm.astype(float)), 1e-4), Lb)
    L = np.where(Rm, np.clip(L, Lb - 18, Lb + 18), L)
Lnew = Lb + KEEP * (L - Lb)
if '--flat' in a:
    Lnew = np.full_like(
        L, float(COL.mean())
    )
scale = Lnew / max(COL.mean(), 1)
Cn = np.clip(COL[None, None, :] * scale[:, :, None], 0, 255)
w = np.clip((TOL - d) / (0.35 * TOL), 0, 1)[:, :, None]
if opt('--into', None) is not None:
    TGT = np.array([float(v) for v in opt('--into', '0,0,0').split(',')])
    Cn = np.clip(TGT[None, None, :] * (1 + KEEP * (L - Lb) / np.maximum(Lb, 1))[:, :, None], 0, 255)
OUTA = A * (1 - w) + Cn * w


def enc(arr, im_):
    buf = io.BytesIO()
    mime = im_.get('mimeType', 'image/png')
    fmt = 'JPEG' if 'jpeg' in mime else 'WEBP' if 'webp' in mime else 'PNG'
    Image.fromarray(arr.astype(np.uint8)).save(
        buf, fmt, **({'quality': 92} if fmt == 'JPEG' else {'lossless': True} if fmt == 'WEBP' else {})
    )
    return buf.getvalue()


NEWV = {im['bufferView']: enc(OUTA, im)}
views = J['bufferViews']
parts = []
off = 0
for k, v in enumerate(views):
    data = NEWV[k] if k in NEWV else BIN[v.get('byteOffset', 0) : v.get('byteOffset', 0) + v['byteLength']]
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
if opt('--rough', None) is not None:
    mat['pbrMetallicRoughness']['roughnessFactor'] = float(opt('--rough', None))
js = json.dumps(J, separators=(',', ':')).encode()
js += b' ' * ((-len(js)) % 4)
out = (
    struct.pack('<III', 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(NB))
    + struct.pack('<II', len(js), 0x4E4F534A)
    + js
    + struct.pack('<II', len(NB), 0x004E4942)
    + NB
)
open(OUT, 'wb').write(out)
print(
    'eventone: %s cloth texels %.1f%% of the %dx%d picture evened (keep %.2f, sigma %g)'
    % (MAT, 100 * (w > 0.5).mean(), img.width, img.height, KEEP, SIG)
)
