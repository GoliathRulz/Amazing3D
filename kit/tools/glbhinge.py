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
    if args[i] in ('--pose', '--report'):
        opt[args[i][2:]] = True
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
byname = {}
for k, n in enumerate(J['nodes']):
    byname.setdefault(san(n.get('name')), k)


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


def rot(q, v):
    return qmul(qmul(q, [v[0], v[1], v[2], 0]), qinv(q))[:3]


def ry(a):
    return [0, math.sin(a / 2), 0, math.cos(a / 2)]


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


def mat_q(m):
    c = [[m[0], m[1], m[2]], [m[4], m[5], m[6]], [m[8], m[9], m[10]]]
    c = [[x / math.sqrt(sum(y * y for y in col)) for x in col] for col in c]
    r = [[c[j][i] for j in range(3)] for i in range(3)]
    tr = r[0][0] + r[1][1] + r[2][2]
    if tr > 0:
        s = 0.5 / math.sqrt(tr + 1)
        return norm([(r[2][1] - r[1][2]) * s, (r[0][2] - r[2][0]) * s, (r[1][0] - r[0][1]) * s, 0.25 / s])
    if r[0][0] > r[1][1] and r[0][0] > r[2][2]:
        s = 2 * math.sqrt(1 + r[0][0] - r[1][1] - r[2][2])
        return norm([0.25 * s, (r[0][1] + r[1][0]) / s, (r[0][2] + r[2][0]) / s, (r[2][1] - r[1][2]) / s])
    if r[1][1] > r[2][2]:
        s = 2 * math.sqrt(1 + r[1][1] - r[0][0] - r[2][2])
        return norm([(r[0][1] + r[1][0]) / s, 0.25 * s, (r[1][2] + r[2][1]) / s, (r[0][2] - r[2][0]) / s])
    s = 2 * math.sqrt(1 + r[2][2] - r[0][0] - r[1][1])
    return norm([(r[0][2] + r[2][0]) / s, (r[1][2] + r[2][1]) / s, 0.25 * s, (r[1][0] - r[0][1]) / s])


def acc_read(ai):
    a = J['accessors'][ai]
    v = J['bufferViews'][a['bufferView']]
    n = {'SCALAR': 1, 'VEC3': 3, 'VEC4': 4, 'MAT4': 16}[a['type']]
    off = v.get('byteOffset', 0) + a.get('byteOffset', 0)
    f = struct.unpack_from('<%df' % (a['count'] * n), BIN, off)
    return [list(f[k * n : (k + 1) * n]) for k in range(a['count'])]


def acc_new(vals, typ):
    global BIN
    while len(BIN) % 4:
        BIN.append(0)
    flat = [x for v in vals for x in (v if isinstance(v, list) else [v])]
    off = len(BIN)
    BIN += struct.pack('<%df' % len(flat), *flat)
    J['bufferViews'].append({'buffer': 0, 'byteOffset': off, 'byteLength': len(flat) * 4})
    a = {'bufferView': len(J['bufferViews']) - 1, 'componentType': 5126, 'count': len(vals), 'type': typ}
    if typ == 'SCALAR':
        a['min'] = [min(vals)]
        a['max'] = [max(vals)]
    J['accessors'].append(a)
    return len(J['accessors']) - 1


skin = J['skins'][0]
ibm = acc_read(skin['inverseBindMatrices'])
jidx = {j: k for k, j in enumerate(skin['joints'])}


def inv_rigid(m):
    return mat_q(m)


def bind_local(child, parent):
    return norm(qmul(mat_q(ibm[jidx[parent]]), qinv(mat_q(ibm[jidx[child]]))))


Y = [0, 1, 0]


def az(d):
    return math.atan2(d[0], d[2])


def bend(d):
    return math.degrees(math.acos(max(-1, min(1, d[1]))))


def fix(qu, qf, b0, a0):
    d = rot(qf, Y)
    bd = bend(d)
    w = 0 if bd <= 8 else 1 if bd >= 20 else (bd - 8) / 12
    w = w * w * (3 - 2 * w)
    e = az(d) - a0
    e = (e + math.pi) % (2 * math.pi) - math.pi
    phi = e * w
    return norm(qmul(qu, ry(phi))), norm(qmul(ry(-phi), qf)), math.degrees(e) if bd > 8 else 0.0


def scale_side(qf, a0, frac):
    if frac >= 1:
        return qf
    d = rot(qf, Y)
    n = [math.cos(a0), 0.0, -math.sin(a0)]
    k = d[0] * n[0] + d[2] * n[2]
    p = [d[0] - k * n[0], d[1], d[2] - k * n[2]]
    L = math.sqrt(sum(x * x for x in p)) or 1
    p = [x / L for x in p]
    off = math.asin(min(1.0, abs(k)))
    if off < 1e-6:
        return qf
    t = 1 - frac
    tg = [d[i] * (1 - t) + p[i] * t for i in range(3)]
    L = math.sqrt(sum(x * x for x in tg))
    tg = [x / L for x in tg]
    ax = [d[1] * tg[2] - d[2] * tg[1], d[2] * tg[0] - d[0] * tg[2], d[0] * tg[1] - d[1] * tg[0]]
    sa = math.sqrt(sum(x * x for x in ax))
    if sa < 1e-9:
        return qf
    h = math.atan2(sa, sum(d[i] * tg[i] for i in range(3))) / 2
    ax = [x / sa for x in ax]
    return norm(qmul([ax[0] * math.sin(h), ax[1] * math.sin(h), ax[2] * math.sin(h), math.cos(h)], qf))


def side_err(qf, a0):
    d = rot(qf, Y)
    n = [math.cos(a0), 0.0, -math.sin(a0)]
    return math.degrees(math.asin(min(1.0, abs(d[0] * n[0] + d[2] * n[2]))))


def off_plane(
    qf, a0
):
    d = rot(qf, Y)
    return abs(math.degrees(math.asin(max(-1, min(1, d[0] * math.cos(a0) - d[2] * math.sin(a0))))))


def roll(qu, qb):
    r = qmul(qinv(qb), qu)
    a = math.degrees(2 * math.atan2(r[1], r[3]))
    return abs((a + 180) % 360 - 180)


arms = []
pairs = []
for s in (opt['arms'] if 'arms' in opt else 'L,R').split(','):
    if opt.get('bones'):
        un_, fn_, en_ = [x.replace('{s}', s) for x in (opt['bones'].split(',') + ['elbow{s}'])[:3]]
        if un_ not in byname:
            un_, fn_, en_ = [x.replace('.', '') for x in (un_, fn_, en_)]
        pairs.append((s, un_, fn_, en_))
        continue
    if 'upper_arm' + s in byname and 'forearm' + s in byname:
        pairs.append((s, 'upper_arm' + s, 'forearm' + s, 'elbow' + s))
        continue
    ch_ = [k_ for k_ in range(1, 9) if '%s_%d%s' % (opt.get('chain', 'arm'), k_, s) in byname]
    for k_ in ch_[:-1]:
        pairs.append(
            (
                '%s%s%d' % (s, ' joint ' if s else 'joint ', k_),
                '%s_%d%s' % (opt.get('chain', 'arm'), k_, s),
                '%s_%d%s' % (opt.get('chain', 'arm'), k_ + 1, s),
                '',
            )
        )
for s, un, fn, en in pairs:
    if un not in byname or fn not in byname:
        continue
    U, F = byname[un], byname[fn]
    E = byname.get(en)
    if U not in jidx or F not in jidx:
        continue
    qbf = bind_local(F, U)
    d0 = rot(qbf, Y)
    a0 = az(d0)
    par = next(k for k, n in enumerate(J['nodes']) if U in n.get('children', []))
    qbu = bind_local(U, par) if par in jidx else J['nodes'][U].get('rotation', [0, 0, 0, 1])
    qbe = bind_local(E, U) if E is not None and E in jidx else None
    st = bend(d0) < 8
    if st:
        best = -1.0
        for A_ in J.get('animations', []):
            for c_ in A_['channels']:
                if c_['target']['node'] == F and c_['target']['path'] == 'rotation':
                    for q_ in acc_read(A_['samplers'][c_['sampler']]['output']):
                        d_ = rot(norm(q_), Y)
                        if bend(d_) > best:
                            best = bend(d_)
                            a0 = az(d_)
    arms.append({'s': s, 'U': U, 'F': F, 'E': E, 'a0': a0, 'qbf': qbf, 'qbu': qbu, 'qbe': qbe, 'st': st})


def helper(a, qf):
    return norm(qmul(a['qbe'], slerp([0, 0, 0, 1], norm(qmul(qinv(a['qbe']), qf)), 0.5)))


rep = []
if opt.get('pose'):
    for a in arms:
        nu, nf = J['nodes'][a['U']], J['nodes'][a['F']]
        qu = nu.get('rotation', [0, 0, 0, 1])
        qf = nf.get('rotation', [0, 0, 0, 1])
        before = side_err(qf, a['a0'])
        if a['st']:
            rep.append('pose %s side %.0f (straight at bind: plane from the clips, left as it is)' % (a['s'], before))
            continue
        qu2, qf2, _ = fix(qu, qf, None, a['a0'])
        nu['rotation'], nf['rotation'] = qu2, qf2
        if a['E'] is not None and a['qbe']:
            J['nodes'][a['E']]['rotation'] = helper(a, qf2)
        rep.append(
            'pose %s side %.0f -> %.0f, roll %.0f' % (a['s'], before, side_err(qf2, a['a0']), roll(qu2, a['qbu']))
        )
want = opt.get('clips')
for A in J.get('animations', []):
    if not want or (want != 'all' and A['name'] not in want.split(',')):
        continue
    ch = {}
    for c in A['channels']:
        if c['target']['path'] == 'rotation':
            ch[c['target']['node']] = c
    for a in arms:
        cu, cf = ch.get(a['U']), ch.get(a['F'])
        if not cu or not cf:
            continue
        su, sf = A['samplers'][cu['sampler']], A['samplers'][cf['sampler']]
        tu, qu = [x[0] for x in acc_read(su['input'])], acc_read(su['output'])
        tf, qf = [x[0] for x in acc_read(sf['input'])], acc_read(sf['output'])
        T = sorted(set(round(x, 5) for x in tu + tf))
        if a['st'] and not opt.get('clamp'):
            rep.append(
                '%s %s side %.0f (straight at bind: plane from the clips, left as it is)'
                % (A['name'], a['s'], max([side_err(norm(q_), a['a0']) for q_ in qf] or [0]))
            )
            continue

        def at(ts, qs, t):
            if t <= ts[0]:
                return norm(qs[0])
            for k in range(1, len(ts)):
                if t <= ts[k]:
                    return slerp(norm(qs[k - 1]), norm(qs[k]), (t - ts[k - 1]) / ((ts[k] - ts[k - 1]) or 1))
            return norm(qs[-1])

        CL = float(opt['clamp']) if opt.get('clamp') else None
        mo = max([side_err(at(tf, qf, t_), a['a0']) for t_ in T] or [0]) if CL else 0
        FR = min(1.0, CL / mo) if CL and mo > 0 else 1.0
        U2, F2, E2 = [], [], []
        worst = 0
        after = 0
        rmax = 0
        op0 = 0
        op1 = 0
        for t in T:
            a_u, a_f = at(tu, qu, t), at(tf, qf, t)
            worst = max(worst, side_err(a_f, a['a0']))
            op0 = max(op0, off_plane(a_f, a['a0']))
            u2, f2 = (a_u, scale_side(a_f, a['a0'], FR)) if CL else fix(a_u, a_f, None, a['a0'])[:2]
            after = max(after, side_err(f2, a['a0']))
            rmax = max(rmax, roll(u2, a['qbu']))
            op1 = max(op1, off_plane(f2, a['a0']))
            U2.append(u2)
            F2.append(f2)
            if a['E'] is not None and a['qbe'] and not CL:
                E2.append(helper(a, f2))
        ti = acc_new(T, 'SCALAR')
        su2 = {'input': ti, 'output': acc_new(U2, 'VEC4'), 'interpolation': 'LINEAR'}
        A['samplers'].append(su2)
        cu['sampler'] = len(A['samplers']) - 1
        sf2 = {'input': ti, 'output': acc_new(F2, 'VEC4'), 'interpolation': 'LINEAR'}
        A['samplers'].append(sf2)
        cf['sampler'] = len(A['samplers']) - 1
        if E2:
            se = {'input': ti, 'output': acc_new(E2, 'VEC4'), 'interpolation': 'LINEAR'}
            A['samplers'].append(se)
            if a['E'] in ch:
                ch[a['E']]['sampler'] = len(A['samplers']) - 1
            else:
                A['channels'].append(
                    {'sampler': len(A['samplers']) - 1, 'target': {'node': a['E'], 'path': 'rotation'}}
                )
        rep.append(
            '%s %s side %.0f -> %.0f, off plane %.0f -> %.0f, roll %.0f'
            % (A['name'], a['s'], worst, after, op0, op1, rmax)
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
print('glbhinge:', outp, len(outb))
[print(' ', r) for r in rep] if opt.get('report') else None
if opt.get('report') and not arms:
    print('  no arm found (name its bones with --bones): nothing was measured')
