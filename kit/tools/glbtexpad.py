import sys
import json
import struct
import io
import numpy as np
from PIL import Image, ImageDraw

a = sys.argv[1:]
src, dst = a[0], a[1]
PX = int(a[a.index('--px') + 1]) if '--px' in a else 16
b = open(src, 'rb').read()
jl = struct.unpack('<I', b[12:16])[0]
J = json.loads(b[20 : 20 + jl])
p = 20 + jl
bl = struct.unpack('<I', b[p : p + 4])[0]
BIN = b[p + 8 : p + 8 + bl]


def view(i):
    v = J['bufferViews'][i]
    o = v.get('byteOffset', 0)
    return BIN[o : o + v['byteLength']], v.get('byteStride')


CT = {5120: ('b', 1), 5121: ('B', 1), 5122: ('h', 2), 5123: ('H', 2), 5125: ('I', 4), 5126: ('f', 4)}
NC = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4}


def acc(i):
    A = J['accessors'][i]
    f, sz = CT[A['componentType']]
    n = NC[A['type']]
    raw, stride = view(A['bufferView'])
    o = A.get('byteOffset', 0)
    st = stride or sz * n
    arr = np.ndarray(
        (A['count'], n), dtype=np.dtype(f).newbyteorder('<'), buffer=raw, offset=o, strides=(st, sz)
    ).astype(np.float64)
    if A.get('normalized') and f != 'f':
        arr /= float(np.iinfo(np.dtype(f)).max)
    return arr


def tex_infos(m):
    out = []
    pbr = m.get('pbrMetallicRoughness', {})
    for k in ('baseColorTexture', 'metallicRoughnessTexture'):
        if k in pbr:
            out.append(pbr[k])
    for k in ('normalTexture', 'occlusionTexture', 'emissiveTexture'):
        if k in m:
            out.append(m[k])
    return out


masks = {}
for mesh in J.get('meshes', []):
    for pr in mesh['primitives']:
        if pr.get('mode', 4) != 4 or 'material' not in pr:
            continue
        for ti in tex_infos(J['materials'][pr['material']]):
            img = J['textures'][ti['index']].get('source')
            if img is None:
                continue
            key = 'TEXCOORD_%d' % ti.get('texCoord', 0)
            if key not in pr['attributes']:
                continue
            uv = acc(pr['attributes'][key])
            idx = acc(pr['indices'])[:, 0].astype(np.int64) if 'indices' in pr else np.arange(len(uv))
            masks.setdefault(img, []).append((uv, idx.reshape(-1, 3)))

changed = 0
newimg = {}
for img, parts in masks.items():
    I = J['images'][img]
    if 'bufferView' not in I:
        continue
    raw, _ = view(I['bufferView'])
    im = Image.open(io.BytesIO(raw))
    mode = im.mode
    W, H = im.size
    M = Image.new('L', (W, H), 0)
    D = ImageDraw.Draw(M)
    for uv, tri in parts:
        P = np.stack([uv[:, 0] * W - 0.5, uv[:, 1] * H - 0.5], 1)
        for t in tri:
            D.polygon([tuple(P[t[0]]), tuple(P[t[1]]), tuple(P[t[2]])], fill=255, outline=255)
    m = np.array(M) > 0
    if m.all() or not m.any():
        continue
    C = np.array(im.convert('RGBA') if 'A' in mode else im.convert('RGB')).astype(np.float64)
    filled = m.copy()
    C[~filled] = 0
    for _ in range(PX):
        acc_c = np.zeros_like(C)
        cnt = np.zeros(filled.shape)
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dx == 0 and dy == 0:
                    continue
                f = np.roll(np.roll(filled, dy, 0), dx, 1)
                c = np.roll(np.roll(C, dy, 0), dx, 1)
                acc_c += c * f[..., None]
                cnt += f
        grow = (~filled) & (cnt > 0)
        if not grow.any():
            break
        C[grow] = acc_c[grow] / cnt[grow][:, None]
        filled |= grow
    out = Image.fromarray(np.clip(np.round(C), 0, 255).astype(np.uint8), 'RGBA' if C.shape[2] == 4 else 'RGB')
    if mode not in ('RGB', 'RGBA'):
        out = out.convert(mode)
    bio = io.BytesIO()
    if I.get('mimeType') == 'image/jpeg':
        out.convert('RGB').save(bio, 'JPEG', quality=92)
    elif I.get('mimeType') == 'image/webp':
        out.save(bio, 'WEBP', lossless=True)
    else:
        out.save(bio, 'PNG', optimize=True)
    newimg[I['bufferView']] = bio.getvalue()
    changed += 1

nb = bytearray()
for i, v in enumerate(J['bufferViews']):
    data = newimg.get(i)
    if data is None:
        data, _ = view(i)
    while len(nb) % 4:
        nb += b'\0'
    v['byteOffset'] = len(nb)
    v['byteLength'] = len(data)
    nb += data
while len(nb) % 4:
    nb += b'\0'
J['buffers'][0]['byteLength'] = len(nb)
js = json.dumps(J, separators=(',', ':')).encode()
while len(js) % 4:
    js += b' '
total = 12 + 8 + len(js) + 8 + len(nb)
with open(dst, 'wb') as f:
    f.write(struct.pack('<III', 0x46546C67, 2, total))
    f.write(struct.pack('<II', len(js), 0x4E4F534A))
    f.write(js)
    f.write(struct.pack('<II', len(nb), 0x004E4942))
    f.write(nb)
print('glbtexpad: %d of %d images padded %d px, %s' % (changed, len(J.get('images', [])), PX, dst))
