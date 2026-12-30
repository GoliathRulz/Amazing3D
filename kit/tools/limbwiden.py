import json
import struct
import sys
import re
import math

inp, outp = sys.argv[1:3]
args = sys.argv[3:]
opt = {}
i = 0
while i < len(args):
    opt[args[i][2:]] = args[i + 1]
    i += 2
raw = open(inp, 'rb').read()
jl = struct.unpack('<I', raw[12:16])[0]
J = json.loads(raw[20 : 20 + jl])
o = 20 + jl
bl = struct.unpack('<I', raw[o : o + 4])[0]
BIN = bytearray(raw[o + 8 : o + 8 + bl])
san = lambda n: re.sub(r'[\[\]\.:/]', '', re.sub(r'\s', '_', n or ''))
CT = {5126: ('f', 4), 5121: ('B', 1), 5123: ('H', 2), 5125: ('I', 4)}
NC = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'MAT4': 16}


def read(ai):
    a = J['accessors'][ai]
    v = J['bufferViews'][a['bufferView']]
    fmt, sz = CT[a['componentType']]
    n = NC[a['type']]
    off = v.get('byteOffset', 0) + a.get('byteOffset', 0)
    st = v.get('byteStride', 0) or sz * n
    out = []
    for k in range(a['count']):
        vals = list(struct.unpack_from('<%d%s' % (n, fmt), BIN, off + k * st))
        if a.get('normalized'):
            vals = [x / {1: 255.0, 2: 65535.0, 4: 4294967295.0}[sz] for x in vals]
        out.append(vals)
    return out


def write_new(vals):
    global BIN
    while len(BIN) % 4:
        BIN.append(0)
    flat = [x for v in vals for x in v]
    off = len(BIN)
    BIN += struct.pack('<%df' % len(flat), *flat)
    J['bufferViews'].append({'buffer': 0, 'byteOffset': off, 'byteLength': len(flat) * 4, 'target': 34962})
    mn = [min(v[c] for v in vals) for c in range(3)]
    mx = [max(v[c] for v in vals) for c in range(3)]
    J['accessors'].append(
        {
            'bufferView': len(J['bufferViews']) - 1,
            'componentType': 5126,
            'count': len(vals),
            'type': 'VEC3',
            'min': mn,
            'max': mx,
        }
    )
    return len(J['accessors']) - 1


def inv_pos(m):
    R = [[m[0], m[4], m[8]], [m[1], m[5], m[9]], [m[2], m[6], m[10]]]
    t = [m[12], m[13], m[14]]
    det = (
        R[0][0] * (R[1][1] * R[2][2] - R[1][2] * R[2][1])
        - R[0][1] * (R[1][0] * R[2][2] - R[1][2] * R[2][0])
        + R[0][2] * (R[1][0] * R[2][1] - R[1][1] * R[2][0])
    )
    inv = [
        [
            (
                R[(c + 1) % 3][(r + 1) % 3] * R[(c + 2) % 3][(r + 2) % 3]
                - R[(c + 1) % 3][(r + 2) % 3] * R[(c + 2) % 3][(r + 1) % 3]
            )
            / det
            for c in range(3)
        ]
        for r in range(3)
    ]
    return [-sum(inv[r][c] * t[c] for c in range(3)) for r in range(3)]


byname = {}
for k, n in enumerate(J['nodes']):
    byname.setdefault(san(n.get('name')), k)
skin = J['skins'][0]
ibm = read(skin['inverseBindMatrices'])
joints = skin['joints']
jidx = {j: k for k, j in enumerate(joints)}
width = float(opt['width'])
lo = float(opt.get('from', 0.15))
hi = float(opt.get('to', 1.0))
cap = float(opt.get('max', 1.6))
segs = []
for b in opt['bones'].split(','):
    bn = byname[b]
    ch = [c for c in J['nodes'][bn].get('children', []) if c in jidx]
    tail = next(
        (c for c in ch if 'forearm' in san(J['nodes'][c].get('name')) or 'shin' in san(J['nodes'][c].get('name'))),
        ch[0],
    )
    h, t = inv_pos(ibm[jidx[bn]]), inv_pos(ibm[jidx[tail]])
    d = [t[c] - h[c] for c in range(3)]
    L = math.sqrt(sum(x * x for x in d))
    u = [x / L for x in d]
    lat = [u[1], -u[0], 0.0]
    ll = math.sqrt(lat[0] ** 2 + lat[1] ** 2)
    lat = [x / ll for x in lat]
    helpers = [jidx[c] for c in ch if c != tail and san(J['nodes'][c].get('name')).startswith(('elbow', 'knee'))]
    segs.append({'name': b, 'js': [jidx[bn]] + helpers, 'j': jidx[bn], 'h': h, 'u': u, 'L': L, 'lat': lat})


def fade(t):
    if t < lo - 0.1 or t > hi + 0.1:
        return 0.0
    a = min(1.0, (t - lo + 0.1) / 0.1) if t < lo else 1.0
    b = min(1.0, (hi + 0.1 - t) / 0.1) if t > hi else 1.0
    return max(0.0, min(a, b))


NB = 12
mf = [x for x in (opt.get('meshes') or '').split(',') if x]
prims = [
    (mi, p)
    for mi, m in enumerate(J['meshes'])
    for p in m['primitives']
    if 'JOINTS_0' in p['attributes'] and (not mf or any(x in (m.get('name') or '') for x in mf))
]
ears = set(jidx[k] for k, n in enumerate(J['nodes']) if k in jidx and re.search('ear', san(n.get('name')), re.I))
ymin, ymax = 9e9, -9e9
for m in J['meshes']:
    for p in m['primitives']:
        if 'JOINTS_0' not in p['attributes'] or re.search('prop|gun', m.get('name') or '', re.I):
            continue
        for v, ji, w in zip(
            read(p['attributes']['POSITION']), read(p['attributes']['JOINTS_0']), read(p['attributes']['WEIGHTS_0'])
        ):
            if ji[w.index(max(w))] in ears:
                continue
            ymin = min(ymin, v[1])
            ymax = max(ymax, v[1])
H = ymax - ymin
cache = {}
for mi, p in prims:
    at = p['attributes']
    P = read(at['POSITION'])
    JI = read(at['JOINTS_0'])
    W = read(at['WEIGHTS_0'])
    cache[(mi, id(p))] = (P, JI, W)
rep = []
for s in segs:
    ext = [[0.0, 0.0] for _ in range(NB)]
    for (_mi, _pid), (P, JI, W) in cache.items():
        for v, ji, w in zip(P, JI, W):
            if sum(w[q] for q in range(4) if ji[q] in s['js']) < 0.5:
                continue
            r = [v[c] - s['h'][c] for c in range(3)]
            t = sum(r[c] * s['u'][c] for c in range(3)) / s['L']
            if not 0 <= t < 1.2:
                continue
            x = sum(r[c] * s['lat'][c] for c in range(3))
            b = min(NB - 1, int(t * NB / 1.2))
            ext[b][0] = min(ext[b][0], x)
            ext[b][1] = max(ext[b][1], x)
    s['wid'] = [e[1] - e[0] for e in ext]
    s['scale'] = [min(cap, max(1.0, width / w)) if w > 1e-4 else 1.0 for w in s['wid']]
    s['ctr'] = [(e[1] + e[0]) / 2 for e in ext]
for (_mi, pid), (P, JI, W) in cache.items():
    changed = False
    for k, (v, ji, w) in enumerate(zip(P, JI, W)):
        for s in segs:
            wt = sum(w[q] for q in range(4) if ji[q] in s['js'])
            if wt <= 0:
                continue
            r = [v[c] - s['h'][c] for c in range(3)]
            t = sum(r[c] * s['u'][c] for c in range(3)) / s['L']
            f = fade(t)
            if f <= 0 or wt <= 0:
                continue
            b = min(NB - 1, max(0, int(t * NB / 1.2)))
            sc = 1 + (s['scale'][b] - 1) * f * wt
            x = sum(r[c] * s['lat'][c] for c in range(3)) - s['ctr'][b]
            P[k] = [P[k][c] + s['lat'][c] * x * (sc - 1) for c in range(3)]
            changed = True
    if changed:
        for m in J['meshes']:
            for p in m['primitives']:
                if id(p) == pid:
                    p['attributes']['POSITION'] = write_new(P)
for s in segs:
    after = [min(cap, max(1.0, width / w)) * w if w > 1e-4 else 0 for w in s['wid']]
    rep.append(
        'height %.3f; ' % H
        + '%s widths %s -> %s'
        % (s['name'], ' '.join('%.3f' % w for w in s['wid']), ' '.join('%.3f' % w for w in after))
    )
while len(BIN) % 4:
    BIN.append(0)
J['buffers'][0]['byteLength'] = len(BIN)
js = json.dumps(J, separators=(',', ':')).encode()
while len(js) % 4:
    js += b' '
outb = (
    struct.pack('<III', 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(BIN))
    + struct.pack('<II', len(js), 0x4E4F534A)
    + js
    + struct.pack('<II', len(BIN), 0x004E4942)
    + BIN
)
open(outp, 'wb').write(outb)
print('limbwiden:', outp, len(outb))
[print(' ', r) for r in rep]
