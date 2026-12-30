import json
import struct
import numpy as np

CT = {5126: np.float32, 5123: np.uint16, 5121: np.uint8, 5125: np.uint32, 5122: np.int16, 5120: np.int8}
NC = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'MAT4': 16}


class GLB:
    def __init__(s, path):
        raw = open(path, 'rb').read()
        jl = struct.unpack('<I', raw[12:16])[0]
        s.J = json.loads(raw[20 : 20 + jl])
        o = 20 + jl
        bl = struct.unpack('<I', raw[o : o + 4])[0]
        s.BIN = bytearray(raw[o + 8 : o + 8 + bl])

    def acc(s, i):
        a = s.J['accessors'][i]
        bv = s.J['bufferViews'][a['bufferView']]
        n = NC[a['type']]
        dt = np.dtype(CT[a['componentType']])
        off = bv.get('byteOffset', 0) + a.get('byteOffset', 0)
        stride = bv.get('byteStride', 0) or n * dt.itemsize
        if stride == n * dt.itemsize:
            arr = np.frombuffer(s.BIN, dt, a['count'] * n, off).reshape(a['count'], n)
        else:
            arr = np.stack([np.frombuffer(s.BIN, dt, n, off + k * stride) for k in range(a['count'])])
        arr = arr.copy()
        if a.get('normalized'):
            arr = arr.astype(np.float32) / np.iinfo(dt).max
        return arr

    def put(s, i, arr):
        a = s.J['accessors'][i]
        bv = s.J['bufferViews'][a['bufferView']]
        dt = np.dtype(CT[a['componentType']])
        n = NC[a['type']]
        if not (not bv.get('byteStride') or bv['byteStride'] == n * dt.itemsize):
            raise AssertionError("not bv.get('byteStride') or bv['byteStride'] == n * dt.itemsize does not hold")
        if a.get('normalized'):
            arr = np.round(np.clip(arr, 0, 1) * np.iinfo(dt).max)
        b = np.ascontiguousarray(arr.astype(dt)).tobytes()
        off = bv.get('byteOffset', 0) + a.get('byteOffset', 0)
        if not (len(b) == a['count'] * n * dt.itemsize):
            raise AssertionError("len(b) == a['count'] * n * dt.itemsize does not hold")
        s.BIN[off : off + len(b)] = b
        if 'min' in a and a['componentType'] == 5126:
            a['min'] = arr.min(0).tolist()
            a['max'] = arr.max(0).tolist()

    def add(s, arr, ctype=5126, typ=None, target=None):
        while len(s.BIN) % 4:
            s.BIN.append(0)
        dt = np.dtype(CT[ctype])
        arr = np.asarray(arr)
        b = np.ascontiguousarray(arr.astype(dt)).tobytes()
        off = len(s.BIN)
        s.BIN += b
        bv = {'buffer': 0, 'byteOffset': off, 'byteLength': len(b)}
        if target:
            bv['target'] = target
        s.J['bufferViews'].append(bv)
        n = arr.shape[1] if arr.ndim > 1 else 1
        a = {
            'bufferView': len(s.J['bufferViews']) - 1,
            'componentType': ctype,
            'count': arr.shape[0],
            'type': typ or {1: 'SCALAR', 2: 'VEC2', 3: 'VEC3', 4: 'VEC4'}[n],
        }
        if ctype == 5126:
            a['min'] = arr.reshape(arr.shape[0], -1).min(0).tolist()
            a['max'] = arr.reshape(arr.shape[0], -1).max(0).tolist()
        s.J['accessors'].append(a)
        return len(s.J['accessors']) - 1

    def node(s, name):
        return next(k for k, n in enumerate(s.J['nodes']) if n.get('name') == name)

    def save(s, path):
        while len(s.BIN) % 4:
            s.BIN.append(0)
        s.J['buffers'][0]['byteLength'] = len(s.BIN)
        js = json.dumps(s.J, separators=(',', ':')).encode()
        while len(js) % 4:
            js += b' '
        open(path, 'wb').write(
            struct.pack('<III', 0x46546C67, 2, 28 + len(js) + len(s.BIN))
            + struct.pack('<II', len(js), 0x4E4F534A)
            + js
            + struct.pack('<II', len(s.BIN), 0x004E4942)
            + s.BIN
        )
