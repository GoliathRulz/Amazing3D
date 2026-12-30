import sys
import json
import struct
import re
import numpy as np

inp, outp, clip, bone = sys.argv[1:5]
passes = int(sys.argv[5]) if len(sys.argv) > 5 else 2
only = [int(x) for x in sys.argv[6].split(',')] if len(sys.argv) > 6 else None
raw = open(inp, 'rb').read()
jl = struct.unpack('<I', raw[12:16])[0]
J = json.loads(raw[20 : 20 + jl])
o = 20 + jl
bl = struct.unpack('<I', raw[o : o + 4])[0]
BIN = bytearray(raw[o + 8 : o + 8 + bl])
san = lambda n: re.sub(r'[\.]', '', n or '')
for A in J['animations']:
    if A['name'] != clip:
        continue
    for ch in A['channels']:
        t = ch['target']
        if t['path'] != 'rotation' or san(J['nodes'][t['node']].get('name')) != bone:
            continue
        acc = J['accessors'][A['samplers'][ch['sampler']]['output']]
        bv = J['bufferViews'][acc['bufferView']]
        off = bv.get('byteOffset', 0) + acc.get('byteOffset', 0)
        n = acc['count']
        Q = np.frombuffer(bytes(BIN[off : off + n * 16]), '<f4').reshape(n, 4).astype(float).copy()
        for i in range(1, n):
            if np.dot(Q[i], Q[i - 1]) < 0:
                Q[i] = -Q[i]
        loop = np.allclose(np.abs(np.dot(Q[0], Q[-1])), 1, atol=1e-4)
        m = n - 1 if loop else n
        sel = [i for i in range(m) if only is None or min(min(abs(i - f), m - abs(i - f)) for f in only) <= 2]
        for _ in range(passes):
            R = Q.copy()
            for i in sel:
                if not loop and i in (0, n - 1):
                    continue
                a, b = Q[(i - 1) % m], Q[(i + 1) % m]
                if np.dot(a, Q[i]) < 0:
                    a = -a
                if np.dot(b, Q[i]) < 0:
                    b = -b
                v = 0.25 * a + 0.5 * Q[i] + 0.25 * b
                R[i] = v / np.linalg.norm(v)
            Q = R
        if loop:
            Q[-1] = Q[0]
        print('clipblur: %s %s %d keys, %d passes' % (clip, bone, len(sel), passes))
        BIN[off : off + n * 16] = Q.astype('<f4').tobytes()
js = json.dumps(J, separators=(',', ':')).encode()
js += b' ' * ((4 - len(js) % 4) % 4)
out = (
    struct.pack('<III', 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(BIN))
    + struct.pack('<II', len(js), 0x4E4F534A)
    + js
    + struct.pack('<II', len(BIN), 0x004E4942)
    + bytes(BIN)
)
open(outp, 'wb').write(out)
