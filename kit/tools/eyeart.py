import sys
import json
import math
import numpy as np
from PIL import Image

sys.path.insert(0, __import__('os').path.dirname(__file__))
from flatcheck import load, acc, world, NOT_EYE


def _dil(m, n=1):
    for _ in range(n):
        o = m.copy()
        o[1:] |= m[:-1]
        o[:-1] |= m[1:]
        o[:, 1:] |= m[:, :-1]
        o[:, :-1] |= m[:, 1:]
        m = o
    return m


def _grow(seed, allowed):
    m = seed & allowed
    while True:
        n = _dil(m) & allowed
        if n.sum() == m.sum():
            return m
        m = n


def _label(m):
    lab = np.zeros(m.shape, int)
    n = 0
    for y, x in zip(*np.nonzero(m)):
        if lab[y, x]:
            continue
        n += 1
        st = [(y, x)]
        lab[y, x] = n
        while st:
            a, b = st.pop()
            for c, d in ((a + 1, b), (a - 1, b), (a, b + 1), (a, b - 1)):
                if 0 <= c < m.shape[0] and 0 <= d < m.shape[1] and m[c, d] and not lab[c, d]:
                    lab[c, d] = n
                    st.append((c, d))
    return lab


def _hull(q):
    q = sorted(set(map(tuple, np.round(q, 2))))
    if len(q) < 3:
        return np.array(q)
    cr = lambda o, a, b: (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo, up = [], []
    for p in q:
        while len(lo) >= 2 and cr(lo[-2], lo[-1], p) <= 0:
            lo.pop()
        lo.append(p)
    for p in reversed(q):
        while len(up) >= 2 and cr(up[-2], up[-1], p) <= 0:
            up.pop()
        up.append(p)
    return np.array(lo[:-1] + up[:-1])


def _fill(poly, shape):
    from PIL import ImageDraw

    im = Image.new('L', (shape[1], shape[0]), 0)
    ImageDraw.Draw(im).polygon([tuple(p) for p in poly], fill=1)
    return np.asarray(im).astype(bool)


def _fill_holes(fg):
    bd = np.zeros_like(fg)
    bd[0] = bd[-1] = True
    bd[:, 0] = bd[:, -1] = True
    return ~_grow(bd & ~fg, ~fg)


def eyes_of(J, b):
    par = {c: i for i, n in enumerate(J.get('nodes', [])) for c in n.get('children', [])}
    eyes, allp = [], []
    for i, n in enumerate(J.get('nodes', [])):
        if 'mesh' not in n:
            continue
        nm = (n.get('name') or J['meshes'][n['mesh']].get('name') or '').lower()
        for pr in J['meshes'][n['mesh']]['primitives']:
            P = acc(J, b, pr['attributes']['POSITION'])
            if 'skin' not in n:
                M = world(J, i, par)
                P = P @ M[:3, :3].T + M[:3, 3]
            if any(s in nm for s in ('fire', 'flame', 'fluid', 'smoke', 'energy')):
                continue
            allp.append(P)
            if 'eye' in nm and not any(
                s in nm for s in NOT_EYE + ('pupil', 'iris', 'shine', 'glint', 'lash', 'brow', 'lid', 'socket')
            ):
                eyes.append((nm, P))
    return eyes, np.concatenate(allp) if allp else np.zeros((0, 3))


def figure(im):
    a = np.asarray(im.convert('RGBA')).astype(float)
    rgb = a[..., :3]
    if (a[..., 3] < 40).mean() > 0.01:
        fg = a[..., 3] > 40
    else:
        bd = np.concatenate(
            [rgb[:4].reshape(-1, 3), rgb[-4:].reshape(-1, 3), rgb[:, :4].reshape(-1, 3), rgb[:, -4:].reshape(-1, 3)]
        )
        bg = np.median(bd, 0)
        fg = np.abs(rgb - bg).max(2) > 40
    fg = _fill_holes(fg)
    return rgb, fg


def check(glb, front, proj=None, max_off=0.15, png=None):
    J, b = load(glb)
    eyes, allp = eyes_of(J, b)
    im = Image.open(front)
    rgb, fg = figure(im)
    if not eyes or not len(allp):
        return {'file': glb, 'eyes': 0, 'fails': []}
    ys, xs = np.nonzero(fg)
    x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
    lo, hi = allp.min(0), allp.max(0)
    if proj:
        k, c = json.load(open(proj))['front'][:2]
        H = hi[1]
        U = lambda P: P[:, 0] * k + c
        Vf = lambda P: (H - P[:, 1]) * k
    else:
        k = (y1 - y0) / max(hi[1] - lo[1], 1e-6)
        cx = (x0 + x1) / 2
        mx = (lo[0] + hi[0]) / 2
        U = lambda P: cx + (P[:, 0] - mx) * k
        Vf = lambda P: y1 - (P[:, 1] - lo[1]) * k
    lum = rgb @ np.array([0.2126, 0.7152, 0.0722])
    out, fails = [], []
    ov = rgb.copy()
    for nm, P in eyes:
        front_ = P[P[:, 2] >= np.percentile(P[:, 2], 40)]
        q = np.stack([U(front_), Vf(front_)], 1)
        if len(q) < 4:
            continue
        hull = _hull(q)
        if len(hull) < 3:
            continue
        em = _fill(hull, fg.shape)
        if em.sum() < 6:
            continue
        rr, cc = np.nonzero(em)
        r0, r1, c0, c1 = rr.min(), rr.max(), cc.min(), cc.max()
        h, w = r1 - r0 + 1, c1 - c0 + 1
        R0, R1, C0, C1 = max(0, r0 - h), min(fg.shape[0], r1 + h + 1), max(0, c0 - w), min(fg.shape[1], c1 + w + 1)
        emw, fgw, lw = em[R0:R1, C0:C1], fg[R0:R1, C0:C1], lum[R0:R1, C0:C1]
        ring = fgw & ~_dil(emw, max(2, int(0.3 * max(h, w))))
        face = float(np.median(lw[ring])) if ring.any() else 128.0
        rgbw = rgb[R0:R1, C0:C1]
        fc = np.median(rgbw[ring], 0) if ring.any() else np.array([128.0, 128, 128])
        dark = fgw & ((lw < min(70.0, 0.5 * face)) | (np.abs(rgbw - fc).max(2) > 90))
        lab = _label(dark)
        best = (0.0, 0, 0, 0)
        st = max(1, max(h, w) // 20)
        for dy in range(-int(0.6 * h), int(0.6 * h) + 1, st):
            for dx in range(-int(0.6 * w), int(0.6 * w) + 1, st):
                es = np.roll(np.roll(emw, dy, 0), dx, 1)
                for lb in set(np.unique(lab[es])) - {0}:
                    sp = lab == lb
                    iou = float((sp & es).sum()) / float((sp | es).sum())
                    if iou > best[0]:
                        best = (iou, dy, dx, lb)
        if not best[3]:
            out.append({'eye': nm, 'spot': 0})
            continue
        iou, dy, dx, lb = best
        sp = lab == lb
        es = np.roll(np.roll(emw, dy, 0), dx, 1)
        skin = np.abs(rgbw - fc).max(2) < 40
        showing = float((sp & ~es).sum()) / float(sp.sum())
        onskin = float((es & ~sp & skin).sum()) / float(es.sum())
        r = {
            'eye': nm,
            'iou': round(iou, 2),
            'spotShowing': round(showing, 2),
            'eyeOnSkin': round(onskin, 2),
            'slid_px': [int(dx), int(dy)],
        }
        out.append(r)
        if showing > max_off or onskin > max_off:
            fails.append(r)
        sub = ov[R0:R1, C0:C1]
        sub[sp] = 0.5 * sub[sp] + 0.5 * np.array([255, 0, 255])
        sub[es & _dil(~es)] = [0, 255, 255]
    if png:
        Image.fromarray(ov.astype(np.uint8)).save(png)
    return {'file': glb, 'eyes': len(out), 'measured': out, 'fails': fails}


def same_place(centres, radii):
    """For each eye, the eyes that lie over it as seen here, itself included (L1338).

    Two animals side by side show one eye from the side. Their eyes lie closer than half the smaller radius, which two
    eyes of one head never do, and then what shows belongs to both and is not shared out between them.
    """
    return [
        [j for j, d in enumerate(centres) if i == j or math.dist(c, d) < 0.5 * min(radii[i], radii[j])]
        for i, c in enumerate(centres)
    ]


def seen_check(seen, front, outline, proj=None, max_off=0.15, png=None):
    """Compare the part of each built eye that shows from the front with the eye outlines traced on the art (L1202).

    seen is what tools/eyepaint.py --visible kept, outline a file {"eyes": [[[x, y], ...], ...]} in the art's own pixels,
    each eye traced whole, its white included. The spot search in check() finds only the iris of an eye with a white.
    """
    v = np.load(seen)
    rgb, fg = figure(Image.open(front))
    eyes = json.load(open(outline))['eyes']
    ys, xs = np.nonzero(fg)
    lo, hi, m = v['low'], v['high'], float(v['metres'])
    n = v['seen'].shape[0]
    if proj:
        k, c = json.load(open(proj))['front'][:2]
        X = lambda u: (u - c) / k
        Z = lambda w: hi[2] - w / k
    else:
        k = (ys.max() - ys.min()) / max(hi[2] - lo[2], 1e-6)
        cx = (xs.min() + xs.max()) / 2
        X = lambda u: (lo[0] + hi[0]) / 2 + (u - cx) / k
        Z = lambda w: lo[2] + (ys.max() - w) / k
    art = [
        _fill([(n / 2 + (X(u) - v['mid'][0]) / m, n / 2 - (Z(w) - v['mid'][1]) / m) for u, w in e], (n, n))
        for e in eyes
    ]
    yy, xx = np.mgrid[0:n, 0:n]
    px = [(n / 2 + (e[0] - v['mid'][0]) / m, n / 2 - (e[1] - v['mid'][1]) / m) for e in v['eyes']]
    own = np.argmin([np.hypot(xx - x, yy - y) for x, y in px], axis=0)
    out, fails, left = [], [], list(range(len(art)))
    over = same_place(v['eyes'].tolist(), v['r'].tolist())
    for i, name in enumerate(v['names']):
        built = v['seen'] & np.isin(own, over[i])
        r = {'eye': str(name)}
        out.append(r)
        if len(over[i]) > 1:
            r['shares'] = [str(v['names'][j]) for j in over[i] if j != i]
        if not built.any() or not left:
            r['spot'] = 0
            continue
        size = max(np.ptp(np.nonzero(built)[0]), np.ptp(np.nonzero(built)[1])) + 1
        best = (0.0, 0, 0, left[0])
        st = max(1, size // 20)
        for q in left:
            for dy in range(-int(0.6 * size), int(0.6 * size) + 1, st):
                for dx in range(-int(0.6 * size), int(0.6 * size) + 1, st):
                    b = np.roll(np.roll(built, dy, 0), dx, 1)
                    iou = float((art[q] & b).sum()) / float(max(1, (art[q] | b).sum()))
                    if iou > best[0]:
                        best = (iou, dy, dx, q)
        iou, dy, dx, q = best
        if not iou:
            r['spot'] = 0
            continue
        left.remove(q)
        b = np.roll(np.roll(built, dy, 0), dx, 1)
        off = math.hypot(dx, dy) / size
        r.update(
            iou=round(iou, 2),
            spotShowing=round(float((art[q] & ~b).sum()) / float(art[q].sum()), 2),
            eyeOnSkin=round(float((b & ~art[q]).sum()) / float(b.sum()), 2),
            off=round(off, 2),
        )
        r['why'] = [
            w
            for w, bad in (
                ('leaves too much of the drawn eye uncovered', r['spotShowing'] > max_off),
                ('reaches past the drawn eye', r['eyeOnSkin'] > max_off),
                ('sits off the drawn eye', off > 0.3),
            )
            if bad
        ]
        if r['why']:
            fails.append(r)
    if png:
        Image.fromarray(np.stack([v['seen'] * 255, np.any(art, 0) * 255, v['seen'] * 0], 2).astype(np.uint8)).save(png)
    return {'file': seen, 'eyes': len(out), 'measured': out, 'fails': fails}


def self_test():
    yy, xx = np.mgrid[0:200, 0:260]
    e = (yy - 100) ** 2 + (xx - 100) ** 2 < 900
    m = e | _fill(np.array([[100, 70], [220, 100], [100, 130]]), (200, 260)[:2] if False else e.shape)
    sh = (m & ~e).sum() / m.sum()
    bad = [] if sh > 0.15 else ['a round eye on a teardrop spot must fail (spot showing %.2f)' % sh]
    if (e & ~e).sum():
        bad.append("an eye the spot's own shape must pass")
    pair = [[0.30, 0.90], [0.303, 0.90], [0.30, 0.94]]
    if same_place(pair, [0.02, 0.02, 0.02]) != [[0, 1], [0, 1], [2]]:
        bad.append('two eyes in one place must be judged together, a third one apart by itself')
    if same_place(pair[::2], [0.02, 0.02]) != [[0], [1]]:
        bad.append('eyes that only touch must be judged each by itself')
    print('eyeart: self-test ' + ('passes' if not bad else 'FAILS: ' + '; '.join(bad)))
    return 0 if not bad else 1


if __name__ == '__main__':
    a = sys.argv[1:]
    if '--self-test' in a:
        sys.exit(self_test())
    opt = lambda k, d=None: a[a.index(k) + 1] if k in a else d
    pos = [
        x
        for i, x in enumerate(a)
        if not x.startswith('--') and not (i and a[i - 1] in ('--proj', '--png', '--max-off'))
    ]
    if (
        '--visible' in a
    ):
        r = seen_check(
            opt('--visible'), opt('--art'), opt('--outline'), opt('--proj'), float(opt('--max-off', 0.15)), opt('--png')
        )
        print(json.dumps(r, indent=1))
        sys.exit(1 if r['fails'] else 0)
    r = check(pos[0], pos[1], opt('--proj'), float(opt('--max-off', 0.15)), opt('--png'))
    if '--json' in a:
        print(json.dumps(r, indent=1))
    else:
        print(
            pos[0]
            + ': '
            + (
                'FAIL S149, %d of %d eyes are not the shape the art gives them' % (len(r['fails']), r['eyes'])
                if r['fails']
                else 'S149 pass (%d eyes)' % r['eyes']
            )
        )
        for m in r.get('measured', []):
            if 'iou' in m:
                print(
                    "  %s: at best (slid %s px) overlaps the art's eye spot %d%%, leaves %d%% of the spot showing, %d%% of the eye on the skin round it"
                    % (m['eye'], m['slid_px'], 100 * m['iou'], 100 * m['spotShowing'], 100 * m['eyeOnSkin'])
                )
            else:
                print('  %s: no dark eye spot under it in the painting' % m['eye'])
    sys.exit(1 if r['fails'] else 0)
