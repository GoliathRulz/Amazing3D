import json
import struct
import sys
import copy

args = sys.argv[1:]
opt = {}
pos = []
i = 0
while i < len(args):
    if args[i].startswith('--'):
        if args[i] == '--report':
            opt['report'] = True
            i += 1
        else:
            opt[args[i][2:]] = args[i + 1]
            i += 2
    else:
        pos.append(args[i])
        i += 1
names = (opt.get('meshes') or 'body').split(',')


def load(f):
    raw = open(f, 'rb').read()
    jl = struct.unpack('<I', raw[12:16])[0]
    J = json.loads(raw[20 : 20 + jl])
    o = 20 + jl
    bl = struct.unpack('<I', raw[o : o + 4])[0]
    return J, bytearray(raw[o + 8 : o + 8 + bl])


CT = {5121: ('B', 1), 5123: ('H', 2), 5125: ('I', 4), 5126: ('f', 4)}
NC = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'MAT4': 16}


def acc(J, B, ai):
    a = J['accessors'][ai]
    v = J['bufferViews'][a['bufferView']]
    fm, sz = CT[a['componentType']]
    n = NC[a['type']]
    off = v.get('byteOffset', 0) + a.get('byteOffset', 0)
    st = v.get('byteStride', 0) or sz * n
    return [struct.unpack_from('<%d%s' % (n, fm), B, off + k * st) for k in range(a['count'])]


def joints(J):
    return [J['nodes'][j].get('name') for j in J['skins'][0]['joints']] if J.get('skins') else []


def degen(J, B, p):
    if 'indices' not in p:
        return 0
    I = [x[0] for x in acc(J, B, p['indices'])]
    return sum(1 for k in range(0, len(I) - 2, 3) if len({I[k], I[k + 1], I[k + 2]}) < 3)


def mesh(J, nm):
    return next((m for m in J['meshes'] if m.get('name') == nm), None)


def report(Jd, Bd, Jb, Bb):
    bad = 0
    for nm in names:
        md, mb = mesh(Jd, nm), mesh(Jb, nm)
        if not md or not mb:
            print('  %s: not in both builds' % nm)
            continue
        for k, (pd, pb) in enumerate(zip(md['primitives'], mb['primitives'])):
            nd, nb = (
                Jd['accessors'][pd['attributes']['POSITION']]['count'],
                Jb['accessors'][pb['attributes']['POSITION']]['count'],
            )
            dg = degen(Jd, Bd, pd)
            ok = nd >= nb and dg == 0
            bad += not ok
            print(
                '  %s[%d]: points %d of the bare %d, degenerate faces %d -> %s'
                % (nm, k, nd, nb, dg, 'ok' if ok else 'CUT')
            )
    return bad


def copy_view(Jd, Bd, Jb, Bb, vi, vmap):
    if vi in vmap:
        return vmap[vi]
    v = Jb['bufferViews'][vi]
    o = v.get('byteOffset', 0)
    data = Bb[o : o + v['byteLength']]
    while len(Bd) % 4:
        Bd.append(0)
    nv = dict(v)
    nv['buffer'] = 0
    nv['byteOffset'] = len(Bd)
    Bd += data
    Jd['bufferViews'].append(nv)
    vmap[vi] = len(Jd['bufferViews']) - 1
    return vmap[vi]


def copy_acc(Jd, Bd, Jb, Bb, ai, amap, vmap):
    if ai in amap:
        return amap[ai]
    a = dict(Jb['accessors'][ai])
    if 'bufferView' in a:
        a['bufferView'] = copy_view(
            Jd, Bd, Jb, Bb, a['bufferView'], vmap
        )
    if 'sparse' in a:
        sp = copy.deepcopy(a['sparse'])
        sp['indices']['bufferView'] = copy_view(Jd, Bd, Jb, Bb, sp['indices']['bufferView'], vmap)
        sp['values']['bufferView'] = copy_view(Jd, Bd, Jb, Bb, sp['values']['bufferView'], vmap)
        a['sparse'] = sp
    Jd['accessors'].append(a)
    amap[ai] = len(Jd['accessors']) - 1
    return amap[ai]


def copy_mat(Jd, Bd, Jb, Bb, mi, maps):
    if mi in maps['mat']:
        return maps['mat'][mi]
    m = copy.deepcopy(Jb['materials'][mi])

    def fix_tex(
        o,
    ):
        if isinstance(o, dict):
            for k, v in o.items():
                if k.endswith('Texture') and isinstance(v, dict) and isinstance(v.get('index'), int):
                    v['index'] = copy_tex(v['index'])
                fix_tex(v)
        elif isinstance(o, list):
            for v in o:
                fix_tex(v)

    def copy_tex(ti):
        if ti in maps['tex']:
            return maps['tex'][ti]
        t = dict(Jb['textures'][ti])
        if 'source' in t:
            si = t['source']
            if si not in maps['img']:
                im = dict(Jb['images'][si])
                if 'bufferView' in im:
                    im['bufferView'] = copy_view(Jd, Bd, Jb, Bb, im['bufferView'], maps['view'])
                Jd.setdefault('images', []).append(im)
                maps['img'][si] = len(Jd['images']) - 1
            t['source'] = maps['img'][si]
        if 'sampler' in t:
            sa = t['sampler']
            if sa not in maps['smp']:
                Jd.setdefault('samplers', []).append(dict(Jb['samplers'][sa]))
                maps['smp'][sa] = len(Jd['samplers']) - 1
            t['sampler'] = maps['smp'][sa]
        Jd.setdefault('textures', []).append(t)
        maps['tex'][ti] = len(Jd['textures']) - 1
        return maps['tex'][ti]

    fix_tex(m)
    m['name'] = (m.get('name') or 'body') + '_whole'
    Jd['materials'].append(m)
    maps['mat'][mi] = len(Jd['materials']) - 1
    return maps['mat'][mi]


def main():
    if len(pos) < 2:
        raise SystemExit(
            __doc__ if __doc__ else 'usage: glbbody.py dressed.glb bare.glb out.glb [--meshes body] [--report]'
        )
    Jd, Bd = load(pos[0])
    Jb, Bb = load(pos[1])
    if joints(Jd) != joints(Jb):
        raise SystemExit('glbbody: the dressed and bare builds have different skeletons; nothing written')
    print('glbbody:', pos[0])
    bad = report(Jd, Bd, Jb, Bb)
    if opt.get('report'):
        sys.exit(1 if bad else 0)
    maps = {'acc': {}, 'view': {}, 'mat': {}, 'tex': {}, 'img': {}, 'smp': {}}
    for nm in names:
        md, mb = mesh(Jd, nm), mesh(Jb, nm)
        if not md or not mb:
            continue
        prims = []
        for pb in mb['primitives']:
            p = copy.deepcopy(pb)
            p['attributes'] = {
                k: copy_acc(Jd, Bd, Jb, Bb, v, maps['acc'], maps['view']) for k, v in pb['attributes'].items()
            }
            if 'indices' in pb:
                p['indices'] = copy_acc(Jd, Bd, Jb, Bb, pb['indices'], maps['acc'], maps['view'])
            if 'targets' in pb:
                p['targets'] = [
                    {k: copy_acc(Jd, Bd, Jb, Bb, v, maps['acc'], maps['view']) for k, v in t.items()}
                    for t in pb['targets']
                ]
            if 'material' in pb:
                p['material'] = copy_mat(Jd, Bd, Jb, Bb, pb['material'], maps)
            prims.append(p)
        md['primitives'] = prims
        if 'weights' in mb:
            md['weights'] = list(mb['weights'])
        if 'extras' in mb:
            md['extras'] = copy.deepcopy(mb['extras'])
    while len(Bd) % 4:
        Bd.append(0)
    Jd['buffers'][0]['byteLength'] = len(Bd)
    js = json.dumps(Jd, separators=(',', ':')).encode()
    while len(js) % 4:
        js += b' '
    out = (
        struct.pack('<III', 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(Bd))
        + struct.pack('<II', len(js), 0x4E4F534A)
        + js
        + struct.pack('<II', len(Bd), 0x004E4942)
        + bytes(Bd)
    )
    open(pos[2], 'wb').write(out)
    print('glbbody: wrote', pos[2], len(out), 'bytes; whole:', ', '.join(names))
    Jo, Bo = load(pos[2])
    left = report(Jo, Bo, Jb, Bb)
    if left:
        raise SystemExit('glbbody: still cut after the copy')


if __name__ == '__main__':
    main()
