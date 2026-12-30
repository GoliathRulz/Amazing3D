import sys
import os
import json
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from flatcheck import load, acc, picture, sample, world

ARMISH = ('arm', 'hand', 'finger', 'thumb', 'wrist', 'paw', 'claw', 'forearm', 'elbow')


def keep_body(J, T, b, body, n, part, pr):
    if 'JOINTS_0' in pr['attributes'] and 'skin' in n:
        jn = [(J['nodes'][j].get('name') or '').lower() for j in J['skins'][n['skin']]['joints']]
        Jt = acc(J, b, pr['attributes']['JOINTS_0']).astype(int)
        Wt = acc(J, b, pr['attributes']['WEIGHTS_0'])
        armw = sum(
            np.where(np.array([any(a in jn[j] for a in ARMISH) for j in range(len(jn))])[Jt[:, k]], Wt[:, k], 0)
            for k in range(Jt.shape[1])
        )
        part['armw'] = armw[T].mean(axis=1)
    if body is None or len(T) > len(body['T']):
        body = part
    return body


def name_joints(J, joint_names):
    for sk in J.get('skins', []):
        for k, j in enumerate(sk['joints']):
            joint_names.setdefault(id(sk), {})[k] = (J['nodes'][j].get('name') or '').lower()


def part_colours(J, T, b, cache, pr):
    uv = acc(J, b, pr['attributes']['TEXCOORD_0'])[:, :2]
    mat = (J.get('materials') or [{}])[pr['material']] if 'material' in pr else {}
    pbr = mat.get('pbrMetallicRoughness', {})
    img = picture(J, b, cache, pbr.get('baseColorTexture'))
    bf = np.array(pbr.get('baseColorFactor', [1, 1, 1, 1])[:3])
    col = (sample(img, uv[T].mean(axis=1)) if img is not None else np.broadcast_to(np.full(3, 255.0), (len(T), 3))) * bf
    return col


def read_node(J, b, body, cache, claws, hands, i, n, par):
    if 'mesh' not in n:
        return body
    nm = (n.get('name') or J['meshes'][n['mesh']].get('name') or '').lower()
    for pr in J['meshes'][n['mesh']]['primitives']:
        if pr.get('mode', 4) != 4 or 'indices' not in pr or 'TEXCOORD_0' not in pr['attributes']:
            continue
        P = acc(J, b, pr['attributes']['POSITION'])
        if 'skin' not in n:
            M = world(J, i, par)
            P = P @ M[:3, :3].T + M[:3, 3]
        T = acc(J, b, pr['indices']).astype(np.int64).reshape(-1, 3)
        T = T[(T[:, 0] != T[:, 1]) & (T[:, 1] != T[:, 2]) & (T[:, 0] != T[:, 2])]
        col = part_colours(J, T, b, cache, pr)
        part = dict(name=nm, P=P, T=T, col=col)
        if nm == 'body' or nm.startswith('body'):
            body = keep_body(J, T, b, body, n, part, pr)
        elif 'hand' in nm and 'handle' not in nm:
            hands.append(part)
        elif 'claw' in nm or 'nail' in nm:
            claws.append(part)
    return body


def _parts(J, b, cache):
    par = {c: i for i, n in enumerate(J.get('nodes', [])) for c in n.get('children', [])}
    joint_names = {}
    name_joints(J, joint_names)
    hands, claws, body = [], [], None
    for i, n in enumerate(J.get('nodes', [])):
        body = read_node(J, b, body, cache, claws, hands, i, n, par)
    return body, hands, claws


def painted_share(ref, near_, apart, near_hand, middle, at):
    """The share of the flank painted in `ref` (within near_ of it, clearly nearer it than the flank's own colour), and
    the same share on the body's middle at that height (front and back): a stripe or a shade the art paints there is
    the body's own colour, so the flank fails only well over what the middle carries."""
    flank, fc, fa = near_hand
    if ref is None or np.linalg.norm(ref - flank) < apart:
        return 0.0, 0.0, None
    bc, ba = middle

    def is_ref(colours):
        d = np.linalg.norm(colours - ref, axis=1)
        return (d < near_) & (d + 20 < np.linalg.norm(colours - flank, axis=1))

    m_ = is_ref(fc)
    s_ = float(fa[m_].sum() / fa.sum())
    b_ = float(ba[is_ref(bc)].sum() / ba.sum()) if len(bc) >= 12 else 0.0
    return s_, b_, (at[m_].mean(axis=0) if m_.any() else None)


def judge_hand(ccol, flank, h, hcol, most, out, painted, sel):
    hue = lambda c_: np.degrees(np.arctan2(np.sqrt(3) * (c_[1] - c_[2]), 2 * c_[0] - c_[1] - c_[2])) % 360
    dhue = abs((hue(hcol) - hue(flank) + 180) % 360 - 180)
    share, base, at = painted(hcol, 45, 40) if dhue > 20 else (0.0, 0.0, None)
    cshare, cbase, cat = painted(ccol, 40, 80)
    r = {
        'hand': h['name'],
        'handColour': [int(v) for v in hcol],
        'flankColour': [int(v) for v in flank],
        'hueApart': round(float(dhue)),
        'flank': int(sel.sum()),
        'pawPainted': round(share, 3),
        'middle': round(base, 3),
    }
    if ccol is not None:
        r.update({'clawColour': [int(v) for v in ccol], 'clawPainted': round(cshare, 3), 'clawMiddle': round(cbase, 3)})
    if at is not None or cat is not None:
        r['at'] = [round(float(v), 3) for v in (at if at is not None else cat)]
    r['fail'] = bool(share > max(most, 3 * base) or cshare > max(most / 3, 3 * cbase))
    out['fail'] |= r['fail']
    out['hands'].append(r)


def check(path, most=0.03):
    J, b = load(path)
    body, hands, claws = _parts(J, b, {})
    out = {'file': path, 'hands': [], 'fail': False}
    if body is None or not hands:
        out['note'] = 'no body or no built hand: nothing to check'
        return out
    P, T = body['P'], body['T']
    C = P[T].mean(axis=1)
    col = body['col']
    up = 2 if (P[:, 2].max() - P[:, 2].min()) > (P[:, 1].max() - P[:, 1].min()) else 1
    fwd = 1 if up == 2 else 2
    area = 0.5 * np.linalg.norm(np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]]), axis=1)
    mid = np.median(C[:, 0])
    for h in hands:
        Q = h['P'][np.unique(h['T'])]
        lo, hi = Q.min(axis=0), Q.max(axis=0)
        hc = (lo + hi) / 2
        hh = float(hi[up] - lo[up])
        side = 1.0 if hc[0] >= mid else -1.0
        hcol = np.median(h['col'], axis=0)
        near = [c['col'] for c in claws if np.linalg.norm(c['P'].mean(axis=0) - hc) < 2 * hh]
        ccol = np.median(np.concatenate(near), axis=0) if near else None
        inner = min(abs(lo[0] - mid), abs(hi[0] - mid))
        z0, z1 = lo[up] - 0.3 * hh, hi[up] + 1.0 * hh
        y0, y1 = lo[fwd] - 0.5 * hh, hi[fwd] + 0.5 * hh
        sel = (
            ((C[:, 0] - mid) * side > 0.25 * inner)
            & ((C[:, 0] - mid) * side < inner + 0.15 * hh)
            & (C[:, up] > z0)
            & (C[:, up] < z1)
            & (C[:, fwd] > y0)
            & (C[:, fwd] < y1)
        )
        if 'armw' in body:
            sel &= body['armw'] < 0.5
        if sel.sum() < 12:
            out['hands'].append(
                {'hand': h['name'], 'flank': int(sel.sum()), 'note': 'too little flank beside it to judge'}
            )
            continue
        fc = col[sel]
        fa = area[sel]
        flank = np.median(fc, axis=0)
        band = (np.abs(C[:, 0] - mid) < 0.25 * inner) & (C[:, up] > z0) & (C[:, up] < z1)
        if 'armw' in body:
            band &= body['armw'] < 0.5

        band_col, band_area, spot = col[band], area[band], C[sel]

        def painted(ref, near_, apart, near_hand=(flank, fc, fa), middle=(band_col, band_area), at=spot):
            return painted_share(ref, near_, apart, near_hand, middle, at)

        judge_hand(ccol, flank, h, hcol, most, out, painted, sel)
    return out


def report_self_test(a, b_):
    ok = (not a['fail']) and b_['fail']
    print('pawpaint self-test:', 'pass' if ok else 'FAIL', json.dumps([a['hands'], b_['hands']]))
    return 0 if ok else 1


def self_test():
    import tempfile
    import struct

    def glb(paw):
        tex = np.zeros((8, 8, 3), np.uint8)
        tex[:] = (200, 110, 60)
        tex[0, 0] = (110, 70, 90)
        from PIL import Image
        import io

        bio = io.BytesIO()
        Image.fromarray(tex).save(bio, 'PNG')
        png = bio.getvalue()
        g = np.mgrid[0:21, 0:21].reshape(2, -1).T / 20.0
        Pb = np.c_[np.full(len(g), 0.05), -0.04 + 0.08 * g[:, 0], 0.08 + 0.12 * g[:, 1]].astype(np.float32)
        corners = [i * 21 + j for i in range(20) for j in range(20)]
        Tb = np.array([t for a in corners for t in ([a, a + 1, a + 22], [a, a + 22, a + 21])], np.uint32)
        uv = np.full((len(Pb), 2), 0.5, np.float32)
        if paw:
            uv[(Pb[:, 2] > 0.12) & (Pb[:, 2] < 0.16) & (np.abs(Pb[:, 1]) < 0.02)] = (0.01, 0.01)
        n0 = len(Pb)
        Pb = np.vstack([Pb, Pb * np.array([-1, 1, 1], np.float32)])
        Tb = np.vstack([Tb, Tb[:, ::-1] + n0]).astype(np.uint32)
        uv = np.vstack([uv, np.full((n0, 2), 0.5, np.float32)])
        Ph = np.array(
            [
                [0.07, -0.02, 0.10],
                [0.10, -0.02, 0.10],
                [0.10, 0.02, 0.10],
                [0.07, 0.02, 0.10],
                [0.07, -0.02, 0.16],
                [0.10, -0.02, 0.16],
                [0.10, 0.02, 0.16],
                [0.07, 0.02, 0.16],
            ],
            np.float32,
        )
        Th = np.array(
            [[0, 1, 2], [0, 2, 3], [4, 5, 6], [4, 6, 7], [0, 1, 5], [0, 5, 4], [2, 3, 7], [2, 7, 6]], np.uint32
        )
        uvh = np.full((8, 2), 0.01, np.float32)
        blobs = [Pb.tobytes(), Tb.tobytes(), uv.tobytes(), Ph.tobytes(), Th.tobytes(), uvh.tobytes(), png]
        bvs, accs, bin_ = [], [], b''
        for _k, bl in enumerate(blobs):
            while len(bin_) % 4:
                bin_ += b'\0'
            bvs.append({'buffer': 0, 'byteOffset': len(bin_), 'byteLength': len(bl)})
            bin_ += bl

        def A(bv, ct, cnt, typ, mn=None):
            a = {'bufferView': bv, 'componentType': ct, 'count': cnt, 'type': typ}
            accs.append(a)
            return len(accs) - 1

        a0 = A(0, 5126, len(Pb), 'VEC3')
        a1 = A(1, 5125, Tb.size, 'SCALAR')
        a2 = A(2, 5126, len(Pb), 'VEC2')
        a3 = A(3, 5126, 8, 'VEC3')
        a4 = A(4, 5125, Th.size, 'SCALAR')
        a5 = A(5, 5126, 8, 'VEC2')
        J = {
            'asset': {'version': '2.0'},
            'buffers': [{'byteLength': len(bin_)}],
            'bufferViews': bvs,
            'accessors': accs,
            'images': [{'bufferView': 6, 'mimeType': 'image/png'}],
            'textures': [{'source': 0}],
            'materials': [{'pbrMetallicRoughness': {'baseColorTexture': {'index': 0}}}],
            'meshes': [
                {'primitives': [{'attributes': {'POSITION': a0, 'TEXCOORD_0': a2}, 'indices': a1, 'material': 0}]},
                {'primitives': [{'attributes': {'POSITION': a3, 'TEXCOORD_0': a5}, 'indices': a4, 'material': 0}]},
            ],
            'nodes': [{'name': 'body', 'mesh': 0}, {'name': 'chand_L', 'mesh': 1}],
            'scenes': [{'nodes': [0, 1]}],
        }
        js = json.dumps(J).encode()
        while len(js) % 4:
            js += b' '
        while len(bin_) % 4:
            bin_ += b'\0'
        f = tempfile.NamedTemporaryFile(suffix='.glb', delete=False)
        f.write(
            struct.pack('<III', 0x46546C67, 2, 28 + len(js) + len(bin_))
            + struct.pack('<II', len(js), 0x4E4F534A)
            + js
            + struct.pack('<II', len(bin_), 0x004E4942)
            + bin_
        )
        f.close()
        return f.name

    clean, painted = glb(False), glb(True)
    a, b_ = check(clean), check(painted)
    os.unlink(clean)
    os.unlink(painted)
    return report_self_test(a, b_)


def print_hands(argv, f, r):
    if '--json' not in argv:
        for h in r['hands']:
            if 'pawPainted' not in h:
                print('%s: %s %s' % (f, h['hand'], h['note']))
                continue
            print(
                '%s: %s %s, paw paint on %.1f%% of the flank beside it (hand %s, flank %s%s)'
                % (
                    f,
                    h['hand'],
                    'FAIL L940' if h['fail'] else 'ok',
                    100 * h['pawPainted'],
                    h['handColour'],
                    h['flankColour'],
                    ', at %s' % h['at'] if h.get('at') else '',
                )
            )
        if r.get('note'):
            print('%s: %s' % (f, r['note']))


def main(argv):
    if '--self-test' in argv:
        return self_test()
    most = float(argv[argv.index('--max') + 1]) if '--max' in argv else 0.03
    files = [a for i, a in enumerate(argv) if a.endswith('.glb') and (i == 0 or argv[i - 1] not in ('--max', '--png'))]
    if not files:
        print(__doc__ or 'usage: python3 tools/pawpaint.py model.glb')
        return 2
    bad = False
    res = []
    for f in files:
        try:
            r = check(f, most)
        except Exception as e:
            print('%s: cannot read (%s)' % (f, e))
            return 2
        res.append(r)
        bad |= r['fail']
        print_hands(argv, f, r)
    if '--json' in argv:
        print(json.dumps(res))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
