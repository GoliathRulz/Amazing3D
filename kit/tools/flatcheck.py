import sys
import os
import json
import struct
import io
import tempfile
import numpy as np
from PIL import Image

CT = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
NC = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'MAT4': 16}
SKIP = ('eye', 'pupil', 'iris', 'shine', 'glint', 'lens', 'glass', 'cornea', 'sclera')
NOT_EYE = ('lid', 'brow', 'lash', 'shine', 'socket', 'iris', 'pupil', 'glint', 'cornea', 'sclera')
FLAT = 3.0


def load(path):
    raw = open(path, 'rb').read()
    if raw[:4] != b'glTF':
        raise ValueError('not a .glb')
    jl = struct.unpack('<I', raw[12:16])[0]
    J = json.loads(raw[20 : 20 + jl])
    bo = 20 + jl
    bl = struct.unpack('<I', raw[bo : bo + 4])[0]
    return J, raw[bo + 8 : bo + 8 + bl]


def acc(J, b, i):
    a = J['accessors'][i]
    n = NC[a['type']]
    dt = np.dtype(CT[a['componentType']])
    cnt = a['count']
    if 'bufferView' not in a:
        return np.zeros((cnt, n), dt)
    bv = J['bufferViews'][a['bufferView']]
    off = bv.get('byteOffset', 0) + a.get('byteOffset', 0)
    st = bv.get('byteStride') or dt.itemsize * n
    arr = np.ndarray((cnt, n), dt, b, off, (st, dt.itemsize))
    out = arr.astype(np.float64)
    if a.get('normalized'):
        out /= float(np.iinfo(dt).max)
    return out


def picture(J, b, cache, tex):
    if tex is None:
        return None
    t = J['textures'][tex['index']]
    src = t.get('source')
    for e in (t.get('extensions') or {}).values():
        if 'source' in e:
            src = e['source']
    if src is None:
        return None
    if src not in cache:
        im = J['images'][src]
        bv = J['bufferViews'][im['bufferView']]
        o = bv.get('byteOffset', 0)
        cache[src] = np.asarray(Image.open(io.BytesIO(b[o : o + bv['byteLength']])).convert('RGB'), dtype=np.float64)
    return cache[src]


def sample(img, uv):
    h, w = img.shape[:2]
    x = np.mod(np.floor(uv[:, 0] * w), w).astype(int)
    y = np.mod(np.floor(uv[:, 1] * h), h).astype(int)
    return img[y, x]


def trs(n):
    if 'matrix' in n:
        return np.array(n['matrix'], dtype=np.float64).reshape(4, 4).T
    t = n.get('translation', [0, 0, 0])
    x, y, z, w = n.get('rotation', [0, 0, 0, 1])
    sc = n.get('scale', [1, 1, 1])
    R = np.array(
        [
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
        ]
    )
    M = np.eye(4)
    M[:3, :3] = R * np.array(sc)
    M[:3, 3] = t
    return M


def world(J, i, par):
    M = trs(J['nodes'][i])
    q = par.get(i)
    while q is not None:
        M = trs(J['nodes'][q]) @ M
        q = par.get(q)
    return M


def judge_eye(eyes, out, skins):
    for nm, c, r in eyes:
        ring, outer = [], []
        for P, T, uv, img in skins:
            T = T[(T[:, 0] != T[:, 1]) & (T[:, 1] != T[:, 2])]
            cen = P[T].mean(axis=1)
            d = np.linalg.norm(cen - c, axis=1)
            lum = sample(img, uv[T].mean(axis=1)) @ np.array([0.2126, 0.7152, 0.0722])
            ring.append(lum[(d > 1.05 * r) & (d < 2.0 * r)])
            outer.append(lum[(d >= 2.0 * r) & (d < 4.0 * r)])
        ring = np.concatenate(ring) if ring else np.zeros(0)
        outer = np.concatenate(outer) if outer else np.zeros(0)
        if len(ring) < 8 or len(outer) < 8:
            continue
        base = float(np.median(outer))
        p90 = float(np.percentile(ring, 90))
        bright = float((ring > base + 60).mean())
        if p90 > base + 60 and p90 > 120:
            out.append(
                {
                    'eye': nm,
                    'bright': round(bright, 2),
                    'around': round(base),
                    'ring90': round(p90),
                    'at': [round(float(v), 2) for v in c],
                }
            )


def read_part(J, b, cache, eyes, i, n, nm, par, skins):
    for pr in J['meshes'][n['mesh']]['primitives']:
        P = acc(J, b, pr['attributes']['POSITION'])
        if 'skin' not in n:
            M = world(J, i, par)
            P = P @ M[:3, :3].T + M[:3, 3]
        if 'eye' in nm and not any(s in nm for s in NOT_EYE):
            lo, hi = P.min(axis=0), P.max(axis=0)
            eyes.append((nm, (lo + hi) / 2, float((hi - lo).max()) / 2))
        elif 'skin' in n and 'indices' in pr and 'TEXCOORD_0' in pr['attributes']:
            mat = (J.get('materials') or [{}])[pr.get('material', 0)] if 'material' in pr else {}
            img = picture(J, b, cache, mat.get('pbrMetallicRoughness', {}).get('baseColorTexture'))
            if img is not None:
                skins.append(
                    (
                        P,
                        acc(J, b, pr['indices']).astype(np.int64).reshape(-1, 3),
                        acc(J, b, pr['attributes']['TEXCOORD_0'])[:, :2],
                        img,
                    )
                )


def painted_eyes(J, b, cache):
    """S141's paint half: around each built eye, the body's own paint must not show a second, painted eye (a bright ring
    of eye white beside the built one). FAILS when the brightest tenth of the paint in a ring one to two eye radii from
    the eye's middle is over 60 (of 255) brighter than the paint two to four radii out, and over 120. A painted eye left
    where no built eye is, is not found here: the look review finds it (S231)."""
    par = {c: i for i, n in enumerate(J.get('nodes', [])) for c in n.get('children', [])}
    eyes = []
    skins = []
    for i, n in enumerate(J.get('nodes', [])):
        if 'mesh' not in n:
            continue
        nm = (n.get('name') or J['meshes'][n['mesh']].get('name') or '').lower()
        read_part(J, b, cache, eyes, i, n, nm, par, skins)
    out = []
    judge_eye(eyes, out, skins)
    return out, len(eyes)


def pieces(P, T):
    key = np.round(P / 1e-5).astype(np.int64)
    _, wid = np.unique(key, axis=0, return_inverse=True)
    wid = wid.reshape(-1)
    par = np.arange(wid.max() + 1)

    def find(x):
        while par[x] != x:
            par[x] = par[par[x]]
            x = par[x]
        return x

    for a, b2, c in wid[T]:
        ra, rb, rc = find(a), find(b2), find(c)
        if ra != rb:
            par[rb] = ra
        if ra != rc:
            par[find(rc)] = ra
    roots = np.array([find(x) for x in wid[T[:, 0]]])
    return roots


def spread(cols):
    lum = cols @ np.array([0.2126, 0.7152, 0.0722])
    return float(lum.std()), cols.mean(axis=0)


def join_flat(find, first, mean, par, t, v):
    o = first.get(int(v))
    if o is None:
        first[int(v)] = int(t)
        return
    if np.abs(mean[o] - mean[t]).max() < FLAT:
        ra, rb = find(o), find(int(t))
        par[rb] = ra if ra != rb else par[rb]


def triangle_colours(T, W, at_pts, base, bf, ef, glow, uv, vc):
    col = np.broadcast_to(bf * 255, (len(T), len(W), 3)).copy()
    if base is not None:
        col = sample(base, at_pts(uv).reshape(-1, 2)).reshape(len(T), len(W), 3) * bf
    if vc is not None:
        col = col * at_pts(vc)
    if ef.any():
        col = np.clip(
            col
            + (sample(glow, at_pts(uv).reshape(-1, 2)).reshape(len(T), len(W), 3) if glow is not None else 255) * ef,
            0,
            255,
        )
    return col


def read_pictures(J, at, b, cache, mat, pbr):
    uv = acc(J, b, at['TEXCOORD_0'])[:, :2] if 'TEXCOORD_0' in at else None
    base = picture(J, b, cache, pbr.get('baseColorTexture')) if uv is not None else None
    glow = picture(J, b, cache, mat.get('emissiveTexture')) if uv is not None else None
    return base, glow, uv


def read_material(J, n, pr):
    mat = (J.get('materials') or [{}])[pr['material']] if 'material' in pr else {}
    pbr = mat.get('pbrMetallicRoughness', {})
    name = n.get('name') or J['meshes'][n['mesh']].get('name') or '?'
    return mat, name, pbr


def flat_groups(T, flat, mean, wid):
    idx = np.nonzero(flat)[0]
    par = {int(t): int(t) for t in idx}

    def find(x):
        while par[x] != x:
            par[x] = par[par[x]]
            x = par[x]
        return x

    first = {}
    for t in idx:
        for v in wid[T[t]]:
            join_flat(find, first, mean, par, t, v)
    groups = {}
    for t in idx:
        groups.setdefault(find(int(t)), []).append(int(t))
    return groups


def check_parts(J, b, big, cache, found, least, prims, tested):
    for n, pr, P, T in prims:
        mat, name, pbr = read_material(J, n, pr)
        if any(s in (name + ' ' + mat.get('name', '')).lower() for s in SKIP):
            continue
        at = pr['attributes']
        base, glow, uv = read_pictures(J, at, b, cache, mat, pbr)
        bf = np.array(pbr.get('baseColorFactor', [1, 1, 1, 1])[:3])
        ef = np.array(mat.get('emissiveFactor', [0, 0, 0])) * (
            mat.get('extensions', {}).get('KHR_materials_emissive_strength', {}).get('emissiveStrength', 1)
        )
        vc = acc(J, b, at['COLOR_0'])[:, :3] if 'COLOR_0' in at else None
        W = np.array(
            [
                [1 / 3, 1 / 3, 1 / 3],
                [2 / 3, 1 / 6, 1 / 6],
                [1 / 6, 2 / 3, 1 / 6],
                [1 / 6, 1 / 6, 2 / 3],
                [1 / 2, 1 / 2, 0],
                [0, 1 / 2, 1 / 2],
                [1 / 2, 0, 1 / 2],
            ]
        )

        def at_pts(v):
            return np.einsum('sk,tkc->tsc', W, v[T])

        col = triangle_colours(T, W, at_pts, base, bf, ef, glow, uv, vc)
        areas = 0.5 * np.linalg.norm(np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]]), axis=1)
        mean = col.mean(axis=1)
        flat = (col.max(axis=1) - col.min(axis=1)).max(axis=1) < FLAT
        key = np.round(P / 1e-5).astype(np.int64)
        _, wid = np.unique(key, axis=0, return_inverse=True)
        wid = wid.reshape(-1)
        groups = flat_groups(T, flat, mean, wid)
        for g in groups.values():
            pts = P[T[g].reshape(-1)]
            size = float((pts.max(axis=0) - pts.min(axis=0)).max())
            area = float(areas[g].sum())
            if size < least or area < big:
                continue
            tested += 1
            if spread(col[g].reshape(-1, 3))[0] >= FLAT:
                continue
            found.append(
                {
                    'part': name,
                    'material': mat.get('name', ''),
                    'size': round(size, 3),
                    'triangles': len(g),
                    'area': round(area, 4),
                    'colour': [int(c) for c in mean[g].mean(axis=0)],
                    'textured': base is not None,
                    'at': [round(float(c), 2) for c in pts.mean(axis=0)],
                }
            )
    return tested


def check(path, minfrac=0.02):
    J, b = load(path)
    cache = {}
    found = []
    lo = np.full(3, 1e9)
    hi = np.full(3, -1e9)
    prims = []
    for n in J.get('nodes', []):
        if 'mesh' not in n:
            continue
        for pr in J['meshes'][n['mesh']]['primitives']:
            if pr.get('mode', 4) != 4 or 'indices' not in pr:
                continue
            P = acc(J, b, pr['attributes']['POSITION'])
            T = acc(J, b, pr['indices']).astype(np.int64).reshape(-1, 3)
            T = T[(T[:, 0] != T[:, 1]) & (T[:, 1] != T[:, 2]) & (T[:, 0] != T[:, 2])]
            if not len(T):
                continue
            lo = np.minimum(lo, P[T.reshape(-1)].min(axis=0))
            hi = np.maximum(hi, P[T.reshape(-1)].max(axis=0))
            prims.append((n, pr, P, T))
    height = float(hi[1] - lo[1]) if prims else 0
    least = max(0.015, minfrac * height)
    big = (2 * least) ** 2
    tested = 0
    tested = check_parts(J, b, big, cache, found, least, prims, tested)
    painted, neyes = painted_eyes(J, b, cache)
    return {
        'file': path,
        'height': round(height, 3),
        'tested': tested,
        'flat': found,
        'eyes': neyes,
        'paintedEyes': painted,
    }


def self_test():
    flat = np.tile([[120.0, 120, 120]], (400, 1))
    painted = flat + np.random.default_rng(2).normal(0, 12, flat.shape)
    bad = []
    if spread(flat)[0] >= FLAT:
        bad.append('a flat grey piece must read flat')
    if spread(painted)[0] < FLAT:
        bad.append('a painted piece must not read flat')
    print('flatcheck: self-test ' + ('passes' if not bad else 'FAILS: ' + '; '.join(bad)))
    return 0 if not bad else 1


if __name__ == '__main__':
    a = sys.argv[1:]
    if '--self-test' in a:
        sys.exit(self_test())
    js = '--json' in a
    quiet = '--quiet' in a
    mf = float(a[a.index('--min') + 1]) if '--min' in a else 0.02
    worn = a[a.index('--worn') + 1].split(',') if '--worn' in a else []
    files = [x for i, x in enumerate(a) if not x.startswith('--') and not (i and a[i - 1] in ('--min', '--worn'))]
    worst = 0
    out = []
    for f in files:
        try:
            r = check(f, mf)
            if worn:
                from wornoff import take_off

                bare = os.path.join(tempfile.mkdtemp(), 'bare.glb')
                take_off(f, bare, worn)
                r['paintedEyes'] = check(bare, mf)['paintedEyes']
        except Exception as e:
            print(f + ': cannot read (' + str(e) + ')', file=sys.stderr if js else sys.stdout)
            worst = max(worst, 2)
            continue
        out.append(r)
        if r['flat'] or r['paintedEyes']:
            worst = max(worst, 1)
        if js:
            continue
        print(
            f
            + ': '
            + ('FAIL S140, ' + str(len(r['flat'])) + ' flat patches' if r['flat'] else 'S140 pass')
            + (
                ', FAIL S141, painted eyes show beside '
                + str(len(r['paintedEyes']))
                + ' of '
                + str(r['eyes'])
                + ' built eyes'
                if r['paintedEyes']
                else ''
            )
        )
        if not quiet:
            for e in r['paintedEyes']:
                print(
                    '  PAINTED EYE beside '
                    + e['eye']
                    + ' (the ring round it reaches '
                    + str(e['ring90'])
                    + ' bright where the skin round that is '
                    + str(e['around'])
                    + ': eye-white paint shows)'
                )
        if not quiet:
            for p in r['flat']:
                print(
                    '  FLAT '
                    + p['part']
                    + ' ('
                    + (p['material'] or '-')
                    + ', '
                    + str(p['size'])
                    + ' m across, '
                    + str(p['triangles'])
                    + ' triangles, rgb '
                    + ','.join(map(str, p['colour']))
                    + ', at '
                    + ','.join(map(str, p['at']))
                    + (', painted flat' if p['textured'] else ', no texture')
                    + ')'
                )
    if js:
        print(json.dumps(out, indent=1))
    sys.exit(worst)
