import itertools
import json
import struct
import sys
import re
import math

inp, outp, carryf = sys.argv[1:4]
args = sys.argv[4:]


def joined(lists):
    return list(itertools.chain.from_iterable(lists))


opt = {}
i = 0
while i < len(args):
    if args[i] == '--pose':
        opt['pose'] = True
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
carry = json.load(open(carryf))


def acc(vals, typ, minmax=False):
    global BIN
    while len(BIN) % 4:
        BIN.append(0)
    off = len(BIN)
    BIN += struct.pack('<%df' % len(vals), *vals)
    J['bufferViews'].append({'buffer': 0, 'byteOffset': off, 'byteLength': len(vals) * 4})
    n = {'SCALAR': 1, 'VEC3': 3, 'VEC4': 4}[typ]
    a = {'bufferView': len(J['bufferViews']) - 1, 'componentType': 5126, 'count': len(vals) // n, 'type': typ}
    if minmax:
        a['min'] = [min(vals)]
        a['max'] = [max(vals)]
    J['accessors'].append(a)
    return len(J['accessors']) - 1


def norm(q):
    l = math.sqrt(sum(x * x for x in q))
    return [x / l for x in q]


prop = next(k for k in carry if k.startswith('prop'))
pk = byname[prop]
P0 = J['nodes'][pk]
orig = {'rotation': P0.get('rotation', [0, 0, 0, 1]), 'translation': P0.get('translation', [0, 0, 0])}
carried = set((opt.get('clips') or '').split(',')) - {''}
walk = json.load(open(opt['walk'])) if 'walk' in opt else None
kept = set((opt.get('keep') or '').split(',')) - {''}
for A in J.get('animations', []):
    if A['name'] in kept:
        continue
    end = max(J['accessors'][s['input']]['max'][0] for s in A['samplers'])
    t2 = acc([0.0, end], 'SCALAR', True)
    keep = []
    use_carry = A['name'] in carried or (walk and A['name'] == 'walk')
    for c in A['channels']:
        nn = san(J['nodes'][c['target']['node']].get('name'))
        if walk and A['name'] == 'walk' and c['target']['path'] in ('rotation', 'translation') and nn in walk['names']:
            continue
        if use_carry and nn in carry and c['target']['path'] == 'rotation':
            continue
        if c['target']['node'] == pk:
            continue
        keep.append(c)

    def add(node, path, vals, inacc):
        A['samplers'].append(
            {'input': inacc, 'output': acc(vals, 'VEC4' if path == 'rotation' else 'VEC3'), 'interpolation': 'LINEAR'}
        )
        keep.append({'sampler': len(A['samplers']) - 1, 'target': {'node': node, 'path': path}})

    if walk and A['name'] == 'walk':
        nf = len(walk['frames'])
        ti = acc([end * f / (nf - 1) for f in range(nf)], 'SCALAR', True)
        for bi, nm in enumerate(walk['names']):
            if nm not in byname:
                continue
            add(byname[nm], 'rotation', joined(norm(fr[bi][0]) for fr in walk['frames']), ti)
            add(byname[nm], 'translation', joined(fr[bi][1] for fr in walk['frames']), ti)
    if use_carry:
        for nm, v in carry.items():
            if nm == prop or nm not in byname:
                continue
            if walk and A['name'] == 'walk' and nm in walk['names']:
                continue
            add(byname[nm], 'rotation', norm(v['r']) * 2, t2)
        add(pk, 'rotation', norm(carry[prop]['r']) * 2, t2)
        add(pk, 'translation', carry[prop]['t'] * 2, t2)
    else:
        add(pk, 'rotation', orig['rotation'] * 2, t2)
        add(pk, 'translation', orig['translation'] * 2, t2)
    A['channels'] = keep
if 'add' in opt:
    an, af = opt['add'].split('=', 1)
    F = json.load(open(af))
    nf = len(F['frames'])
    fps = F.get('fps', 30)
    if not (an not in [a['name'] for a in J.get('animations', [])]):
        raise AssertionError('clip exists: ' + an)
    ti = acc([f / fps for f in range(nf)], 'SCALAR', True)
    A = {'name': an, 'samplers': [], 'channels': []}

    def addc(node, path, vals):
        A['samplers'].append(
            {'input': ti, 'output': acc(vals, 'VEC4' if path == 'rotation' else 'VEC3'), 'interpolation': 'LINEAR'}
        )
        A['channels'].append({'sampler': len(A['samplers']) - 1, 'target': {'node': node, 'path': path}})

    for bi, nm in enumerate(F['names']):
        if nm not in byname:
            continue
        addc(byname[nm], 'rotation', joined(norm(fr[bi][0]) for fr in F['frames']))
        addc(byname[nm], 'translation', joined(fr[bi][1] for fr in F['frames']))
    if 'root' in F:
        rk = J['scenes'][J.get('scene', 0)]['nodes'][0]
        addc(rk, 'rotation', joined(norm(q) for q, _ in F['root']))
        addc(rk, 'translation', joined(p for _, p in F['root']))
    J.setdefault('animations', []).append(A)
if opt.get('pose'):
    for nm, v in carry.items():
        if nm not in byname:
            continue
        n = J['nodes'][byname[nm]]
        if not ('matrix' not in n):
            raise AssertionError(nm)
        n['rotation'] = norm(v['r'])
        if 't' in v:
            n['translation'] = v['t']
while len(BIN) % 4:
    BIN.append(0)
J['buffers'][0]['byteLength'] = len(BIN)
js = json.dumps(J, separators=(',', ':')).encode()
while len(js) % 4:
    js += b' '
out = (
    struct.pack('<III', 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(BIN))
    + struct.pack('<II', len(js), 0x4E4F534A)
    + js
    + struct.pack('<II', len(BIN), 0x004E4942)
    + BIN
)
open(outp, 'wb').write(out)
print(
    'glbcarry:',
    outp,
    'carried',
    sorted(carried),
    'walk' if walk else '',
    'pose' if opt.get('pose') else '',
    'kept ' + ','.join(sorted(kept)) if kept else '',
    'added ' + opt['add'].split('=')[0] if 'add' in opt else '',
    len(out),
)
