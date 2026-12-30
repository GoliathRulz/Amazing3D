import sys
import json
import struct
import numpy as np

a = sys.argv[1:]
src, dst = a[0], a[1]
DEG = float(a[a.index('--deg') + 1]) if '--deg' in a else 8.0
FROM = a[a.index('--from') + 1] if '--from' in a else 'attack'
b = open(src, 'rb').read()
jl = struct.unpack('<I', b[12:16])[0]
J = json.loads(b[20 : 20 + jl])
p = 20 + jl
bl = struct.unpack('<I', b[p : p + 4])[0]
BIN = bytearray(b[p + 8 : p + 8 + bl])


def qmul(q, r):
    x1, y1, z1, w1 = q
    x2, y2, z2, w2 = r
    return np.array(
        [
            w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
            w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2,
            w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2,
            w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2,
        ]
    )


def qinv(q):
    return np.array([-q[0], -q[1], -q[2], q[3]])


def acc(i):
    A = J['accessors'][i]
    v = J['bufferViews'][A['bufferView']]
    o = v.get('byteOffset', 0) + A.get('byteOffset', 0)
    n = {'SCALAR': 1, 'VEC3': 3, 'VEC4': 4}[A['type']]
    if not (A['componentType'] == 5126 and not v.get('byteStride')):
        raise AssertionError("A['componentType'] == 5126 and (not v.get('byteStride')) does not hold")
    return o, np.frombuffer(bytes(BIN[o : o + 4 * n * A['count']]), '<f4').reshape(A['count'], n).astype(np.float64)


jaw = [i for i, n in enumerate(J['nodes']) if n.get('name') == 'jaw']
if not jaw:
    sys.exit('glbjawrest: no jaw bone')
jn = jaw[0]
N = J['nodes'][jn]
q0 = np.array(N.get('rotation', [0, 0, 0, 1]), float)
chans = [
    (an, ch)
    for an in J.get('animations', [])
    for ch in an['channels']
    if ch['target'].get('node') == jn and ch['target']['path'] == 'rotation'
]
src_ = [(an, ch) for an, ch in chans if an.get('name') == FROM]
if not src_:
    sys.exit('glbjawrest: clip %s has no jaw keys' % FROM)
an, ch = src_[0]
_, K = acc(an['samplers'][ch['sampler']]['output'])
d = [qmul(qinv(q0), k) for k in K]
ang = [2 * np.degrees(np.arccos(min(1, abs(x[3])))) for x in d]
i = int(np.argmax(ang))
dq = d[i] * (1 if d[i][3] >= 0 else -1)
axis = dq[:3] / np.linalg.norm(dq[:3])
h = np.radians(DEG) / 2
off = np.array([*(axis * np.sin(h)), np.cos(h)])
N['rotation'] = [float(x) for x in qmul(q0, off)]
done = set()
for an, ch in chans:
    s = an['samplers'][ch['sampler']]['output']
    if s in done:
        continue
    done.add(s)
    o, K = acc(s)
    K2 = np.array([qmul(k, off) for k in K], '<f4')
    BIN[o : o + K2.nbytes] = K2.tobytes()
js = json.dumps(J, separators=(',', ':')).encode()
while len(js) % 4:
    js += b' '
with open(dst, 'wb') as f:
    f.write(struct.pack('<III', 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(BIN)))
    f.write(struct.pack('<II', len(js), 0x4E4F534A))
    f.write(js)
    f.write(struct.pack('<II', len(BIN), 0x004E4942))
    f.write(BIN)
print(
    'glbjawrest: jaw rests %.0f deg open (widest %s key %.0f deg), %d clips moved with it, %s'
    % (DEG, FROM, ang[i], len(done), dst)
)
