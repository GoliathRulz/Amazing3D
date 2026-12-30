import json
import struct
import sys
import numpy as np

a = sys.argv[1:]
src, dst = a[0], a[1]
EPS = float(a[a.index('--eps') + 1]) if '--eps' in a else 5e-5
raw = open(src, 'rb').read()
n = struct.unpack('<I', raw[12:16])[0]
J = json.loads(raw[20 : 20 + n])
bo = 20 + n + 8
BIN = raw[bo : bo + struct.unpack('<I', raw[20 + n : 24 + n])[0]]
A, BV = J['accessors'], J['bufferViews']
DT = {5126: np.float32, 5123: np.uint16, 5125: np.uint32, 5121: np.uint8, 5122: np.int16, 5120: np.int8}
NC = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'MAT4': 16}


def view_bytes(i):
    v = BV[i]
    o = v.get('byteOffset', 0)
    return BIN[o : o + v['byteLength']]


def read(ai):
    x = A[ai]
    nc = NC[x['type']]
    dt = DT[x['componentType']]
    if 'bufferView' in x:
        v = BV[x['bufferView']]
        st = v.get('byteStride')
        o = v.get('byteOffset', 0) + x.get('byteOffset', 0)
        if st and st != np.dtype(dt).itemsize * nc:
            out = np.zeros((x['count'], nc), dt)
            for k in range(x['count']):
                out[k] = np.frombuffer(BIN, dt, nc, o + k * st)
        else:
            out = np.frombuffer(BIN, dt, x['count'] * nc, o).reshape(-1, nc).copy()
    else:
        out = np.zeros((x['count'], nc), dt)
    if 'sparse' in x:
        s = x['sparse']
        ix = s['indices']
        vl = s['values']
        idx = np.frombuffer(view_bytes(ix['bufferView']), DT[ix['componentType']], s['count'], ix.get('byteOffset', 0))
        val = np.frombuffer(view_bytes(vl['bufferView']), dt, s['count'] * nc, vl.get('byteOffset', 0)).reshape(-1, nc)
        out[idx] = val
    return out


new_views = {}
blobs = []


def add_view(data, target=None):
    BV.append({'buffer': 0, 'byteOffset': 0, 'byteLength': len(data)} | ({'target': target} if target else {}))
    blobs.append((len(BV) - 1, data))
    return len(BV) - 1


saved_idx = saved_morph = 0
for m in J.get('meshes', []):
    for p in m['primitives']:
        cnt = A[p['attributes']['POSITION']]['count']
        if 'indices' in p and A[p['indices']]['componentType'] == 5125 and cnt < 65536:
            ix = read(p['indices']).ravel().astype(np.uint16).tobytes()
            old = A[p['indices']]['count'] * 4
            A.append(
                {
                    'bufferView': add_view(ix, 34963),
                    'componentType': 5123,
                    'count': A[p['indices']]['count'],
                    'type': 'SCALAR',
                }
            )
            p['indices'] = len(A) - 1
            saved_idx += old - len(ix)
        for t in p.get('targets', []):
            for k, ai in list(t.items()):
                x = A[ai]
                if x['componentType'] != 5126:
                    continue
                d = read(ai).astype(np.float32)
                keep = np.nonzero(np.abs(d).max(1) > EPS)[0]
                dense = x['count'] * NC[x['type']] * 4 if 'bufferView' in x else 0
                cur = dense + ((x['sparse']['count'] * (NC[x['type']] * 4 + 4)) if 'sparse' in x else 0)
                it = 5123 if x['count'] < 65536 else 5125
                new = len(keep) * (NC[x['type']] * 4 + (2 if it == 5123 else 4))
                if new >= cur:
                    continue
                acc = {
                    'componentType': 5126,
                    'count': x['count'],
                    'type': x['type'],
                    'min': (d.min(0)).tolist(),
                    'max': (d.max(0)).tolist(),
                }
                if len(keep):
                    iv = add_view(keep.astype(np.uint16 if it == 5123 else np.uint32).tobytes())
                    vv = add_view(d[keep].astype(np.float32).tobytes())
                    acc['sparse'] = {
                        'count': int(len(keep)),
                        'indices': {'bufferView': iv, 'componentType': it},
                        'values': {'bufferView': vv},
                    }
                A.append(acc)
                t[k] = len(A) - 1
                saved_morph += cur - new

newblob = dict(blobs)
named = set()


def walk(o):
    if isinstance(o, dict):
        for k, v in o.items():
            if k in (
                'indices',
                'POSITION',
                'NORMAL',
                'TANGENT',
                'inverseBindMatrices',
                'input',
                'output',
            ) and isinstance(v, int):
                named.add(v)
            elif isinstance(v, int) and (k.startswith(('TEXCOORD_', 'COLOR_', 'JOINTS_', 'WEIGHTS_', '_'))):
                named.add(v)
            else:
                walk(v)
    elif isinstance(o, list):
        for v in o:
            walk(v)


walk(J.get('meshes', []))
walk(J.get('skins', []))
walk(J.get('animations', []))
amap, A2 = {}, []
for i, x in enumerate(A):
    if i in named:
        amap[i] = len(A2)
        A2.append(x)


def remap(o):
    if isinstance(o, dict):
        for k, v in o.items():
            if isinstance(v, int) and (
                k in ('indices', 'POSITION', 'NORMAL', 'TANGENT', 'inverseBindMatrices', 'input', 'output')
                or k.startswith(('TEXCOORD_', 'COLOR_', 'JOINTS_', 'WEIGHTS_', '_'))
            ):
                o[k] = amap[v]
            else:
                remap(v)
    elif isinstance(o, list):
        for v in o:
            remap(v)


remap(J.get('meshes', []))
remap(J.get('skins', []))
remap(J.get('animations', []))
J['accessors'] = A2
saved_img = 0
seen = {}
for im in J.get('images', []):
    if 'bufferView' not in im:
        continue
    b = view_bytes(im['bufferView'])
    if b in seen and seen[b] != im['bufferView']:
        im['bufferView'] = seen[b]
        saved_img += len(b)
    else:
        seen.setdefault(b, im['bufferView'])
used = set()
for x in A2:
    if 'bufferView' in x:
        used.add(x['bufferView'])
    if 'sparse' in x:
        used.add(x['sparse']['indices']['bufferView'])
        used.add(x['sparse']['values']['bufferView'])
for im in J.get('images', []):
    if 'bufferView' in im:
        used.add(im['bufferView'])
vmap, V2, out = {}, [], bytearray()
for i, v in enumerate(BV):
    if i not in used:
        continue
    data = newblob.get(i) or view_bytes(i)
    while len(out) % 4:
        out.append(0)
    v2 = dict(v)
    v2['byteOffset'] = len(out)
    v2['byteLength'] = len(data)
    out += data
    vmap[i] = len(V2)
    V2.append(v2)
while len(out) % 4:
    out.append(0)
for x in A2:
    if 'bufferView' in x:
        x['bufferView'] = vmap[x['bufferView']]
    if 'sparse' in x:
        x['sparse']['indices']['bufferView'] = vmap[x['sparse']['indices']['bufferView']]
        x['sparse']['values']['bufferView'] = vmap[x['sparse']['values']['bufferView']]
for im in J.get('images', []):
    if 'bufferView' in im:
        im['bufferView'] = vmap[im['bufferView']]
J['bufferViews'] = V2
J['buffers'] = [{'byteLength': len(out)}]
js = json.dumps(J, separators=(',', ':')).encode()
while len(js) % 4:
    js += b' '
glb = (
    struct.pack('<III', 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(out))
    + struct.pack('<II', len(js), 0x4E4F534A)
    + js
    + struct.pack('<II', len(out), 0x004E4942)
    + bytes(out)
)
open(dst, 'wb').write(glb)
print(
    'glbslim: %s %.1f MB -> %.1f MB (indices -%.1f MB, morphs -%.1f MB, pictures -%.1f MB)'
    % (dst, len(raw) / 1e6, len(glb) / 1e6, saved_idx / 1e6, saved_morph / 1e6, saved_img / 1e6)
)
