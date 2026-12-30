import json
import struct
import sys
import re
import math

inp, outp, oldf, newf = sys.argv[1:5]
args = sys.argv[5:]
opt = {}
i = 0
while i < len(args):
    if args[i] == '--ramp':
        opt['ramp'] = True
        i += 1
    else:
        opt[args[i][2:]] = args[i + 1]
        i += 2
raw = open(inp, 'rb').read()
jl = struct.unpack('<I', raw[12:16])[0]
J = json.loads(raw[20 : 20 + jl])
o = 20 + jl
bl = struct.unpack('<I', raw[o : o + 4])[0]
BIN = bytearray(raw[o + 8 : o + 8 + bl])
san = lambda n: re.sub(r'[\[\]\.:/]', '', re.sub(r'\s', '_', n or ''))
old, new = json.load(open(oldf)), json.load(open(newf))


def qmul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return [
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
        aw * bw - ax * bx - ay * by - az * bz,
    ]


def qinv(a):
    return [-a[0], -a[1], -a[2], a[3]]


def norm(q):
    l = math.sqrt(sum(x * x for x in q))
    return [x / l for x in q]


def ang(a, b):
    return 2 * math.degrees(math.acos(min(1, abs(sum(x * y for x, y in zip(norm(a), norm(b)))))))


def slerp(a, b, t):
    d = sum(x * y for x, y in zip(a, b))
    if d < 0:
        b = [-x for x in b]
        d = -d
    if d > 0.9995:
        return norm([x + (y - x) * t for x, y in zip(a, b)])
    th = math.acos(d)
    s = math.sin(th)
    return [(math.sin((1 - t) * th) * x + math.sin(t * th) * y) / s for x, y in zip(a, b)]


delta = {
    k: norm(qmul(qinv(norm(old[k]['r'])), norm(new[k]['r']))) for k in new if k in old and not k.startswith('prop')
}


def acc_read(ai):
    a = J['accessors'][ai]
    v = J['bufferViews'][a['bufferView']]
    n = {'SCALAR': 1, 'VEC3': 3, 'VEC4': 4}[a['type']]
    off = v.get('byteOffset', 0) + a.get('byteOffset', 0)
    return list(struct.unpack_from('<%df' % (a['count'] * n), BIN, off)), n


def acc_new(vals, typ):
    global BIN
    while len(BIN) % 4:
        BIN.append(0)
    off = len(BIN)
    BIN += struct.pack('<%df' % len(vals), *vals)
    J['bufferViews'].append({'buffer': 0, 'byteOffset': off, 'byteLength': len(vals) * 4})
    J['accessors'].append(
        {'bufferView': len(J['bufferViews']) - 1, 'componentType': 5126, 'count': len(vals) // 4, 'type': typ}
    )
    return len(J['accessors']) - 1


def track(A, nm):
    for c in A['channels']:
        if c['target']['path'] == 'rotation' and san(J['nodes'][c['target']['node']].get('name')) == nm:
            S = A['samplers'][c['sampler']]
            T, _ = acc_read(S['input'])
            Q, _ = acc_read(S['output'])
            return T, [norm(Q[k : k + 4]) for k in range(0, len(Q), 4)]


def at(T, Q, t):
    if t <= T[0]:
        return Q[0]
    for k in range(1, len(T)):
        if t <= T[k]:
            return slerp(Q[k - 1], Q[k], (t - T[k - 1]) / ((T[k] - T[k - 1]) or 1))
    return Q[-1]


def acc_time(vals):
    global BIN
    while len(BIN) % 4:
        BIN.append(0)
    off = len(BIN)
    BIN += struct.pack('<%df' % len(vals), *vals)
    J['bufferViews'].append({'buffer': 0, 'byteOffset': off, 'byteLength': len(vals) * 4})
    J['accessors'].append(
        {
            'bufferView': len(J['bufferViews']) - 1,
            'componentType': 5126,
            'count': len(vals),
            'type': 'SCALAR',
            'min': [min(vals)],
            'max': [max(vals)],
        }
    )
    return len(J['accessors']) - 1


fol = opt.get('follow')
if fol and fol not in old:
    sys.exit('glbdelta: --follow %s needs its view rotation in old.json' % fol)
clips = set(opt['clips'].split(','))
near = float(opt['near']) if 'near' in opt else None
done = []
for A in J.get('animations', []):
    if A['name'] not in clips:
        continue
    for c in A['channels']:
        nm = san(J['nodes'][c['target']['node']].get('name'))
        if c['target']['path'] != 'rotation' or nm not in delta:
            continue
        S = A['samplers'][c['sampler']]
        T, _ = acc_read(S['input'])
        Q, _ = acc_read(S['output'])
        end = max(T) or 1
        out = []
        if fol:
            FT, FQ = track(A, fol)
            fa = [ang(q, old[fol]['r']) for q in FQ]
            amax = max(fa) or 1
            Qs = [at(T, [norm(Q[k : k + 4]) for k in range(0, len(Q), 4)], t) for t in FT]
            for f, q in enumerate(Qs):
                u = max(0.0, 1 - fa[f] / amax)
                w = u * u * (3 - 2 * u)
                out += norm(qmul(q, slerp([0, 0, 0, 1], delta[nm], w)))
            S['input'] = acc_time(FT)
            S['output'] = acc_new(out, 'VEC4')
            done.append(A['name'] + ':' + nm + '~' + fol)
            continue
        for f in range(len(Q) // 4):
            q = norm(Q[f * 4 : f * 4 + 4])
            w = 1.0
            if near is not None:
                a = ang(q, old[nm]['r'])
                w = 1.0 if a <= near else max(0.0, 1 - (a - near) / (2 * near))
            elif opt.get('ramp'):
                u = T[min(f, len(T) - 1)] / end
                w = u * u * (3 - 2 * u)
            out += norm(qmul(q, slerp([0, 0, 0, 1], delta[nm], w)))
        S['output'] = acc_new(out, 'VEC4')
        done.append(A['name'] + ':' + nm)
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
print('glbdelta:', outp, done, len(outb))
