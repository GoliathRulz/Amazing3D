import argparse
import json
import math
import os
import sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ITEMS_SHEET = 'accessories and props'
ART_FILE = 'art.png'
UPPER_ARM = 'upper arm'
AUDIT_FILE = 'x.audit.json'


def ground_mask(rgb, tol=40.0):
    """the figure: its alpha where the art is cut out (the sheets' views are), else every pixel far from the ground
    colour (the median of the border). The cut-out views lie on a near-black ground that the colour test took as the
    figure (L470)"""
    if rgb.ndim == 3 and rgb.shape[2] == 4:
        al = rgb[:, :, 3]
        if (al < 128).mean() > 0.02:
            from scipy import ndimage

            m = al > 127
            lab, n = ndimage.label(m)
            if n > 1:
                sz = ndimage.sum(m, lab, range(1, n + 1))
                m = np.isin(lab, [i + 1 for i, v in enumerate(sz) if v >= 0.02 * sz.max()])
            return m
        rgb = rgb[:, :, :3]
    a = rgb.astype(float)
    b = np.concatenate([a[0], a[-1], a[:, 0], a[:, -1]])
    g = np.median(b, axis=0)
    m = np.sqrt(((a - g) ** 2).sum(2)) > tol
    return m


def bbox(m, minpx=3):
    rows = np.nonzero(m.sum(1) >= minpx)[0]
    cols = np.nonzero(m.sum(0) >= minpx)[0]
    if not len(rows) or not len(cols):
        raise SystemExit('artmeasure: no figure found')
    return cols[0], rows[0], cols[-1], rows[-1]


class Shot:
    """the model's flat picture: pixel <-> metres"""

    def __init__(self, prefix):
        self.meta = json.load(open(prefix + '.json'))
        im = Image.open(prefix + '.png').convert('RGBA')
        self.rgba = np.asarray(im)
        self.mask = self.rgba[:, :, 3] > 127
        M = self.meta
        self.mpp = M['mpp']
        self.W, self.H = M['w'], M['h']
        self.c = M['c']

    def to_m(self, u, v):
        return (self.c[0] + (u - self.W / 2) * self.mpp, self.c[1] - (v - self.H / 2) * self.mpp)

    def to_px(self, h, z):
        return (self.W / 2 + (h - self.c[0]) / self.mpp, self.H / 2 - (z - self.c[1]) / self.mpp)


def fit_art(art_rgb, shot, align='centre', flip=False, mmask=None):
    """the art resampled onto the shot's pixels: its figure as tall as the model's, on the same ground line. `mmask`: the
    model's figure to size and place the art by (L770: the model less the parts the art's view leaves out), else all of it"""
    if flip:
        art_rgb = art_rgb[:, ::-1]
    am = ground_mask(art_rgb)
    if art_rgb.shape[2] == 4:
        al = art_rgb[:, :, 3:4] / 255.0
        art_rgb = (art_rgb[:, :, :3] * al + np.array([232, 228, 222]) * (1 - al)).astype(np.uint8)
        a0, at, a1, ab = bbox(am)
        m0, mt, m1, mb = bbox(shot.mask if mmask is None else mmask)
    k = (ab - at) / max(1, (mb - mt))
    if align == 'front':
        ox = a0 - m0 * k
    elif align == 'back':
        ox = a1 - m1 * k
    else:
        ox = (a0 + a1) / 2 - (m0 + m1) / 2 * k
    oy = ab - mb * k
    vv, uu = np.mgrid[0 : shot.H, 0 : shot.W]
    au = np.round(ox + uu * k).astype(int)
    av = np.round(oy + vv * k).astype(int)
    ok = (au >= 0) & (au < art_rgb.shape[1]) & (av >= 0) & (av < art_rgb.shape[0])
    out = np.zeros((shot.H, shot.W, 3), np.uint8)
    outm = np.zeros((shot.H, shot.W), bool)
    out[ok] = art_rgb[av[ok], au[ok]]
    outm[ok] = am[av[ok], au[ok]]
    e = 2
    cut = [
        nm
        for nm, band in (('left', am[:, :e]), ('right', am[:, -e:]), ('top', am[:e, :]))
        if band.sum() > 0.01 * am.shape[0]
    ]
    return (
        out,
        outm,
        {
            'art_px_per_shot_px': float(k),
            'metres_per_art_px': float(shot.mpp / k),
            'cropped': cut,
            'known': ok if cut else None,
        },
    )


def grow_gap(H, W, g, pts, seen, st):
    y, x = st.pop()
    pts.append((y, x))
    for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        yy, xx = y + dy, x + dx
        if 0 <= yy < H and 0 <= xx < W and g[yy, xx] and not seen[yy, xx]:
            seen[yy, xx] = True
            st.append((yy, xx))


def gaps(artm, mask, shot, known=None, close_frac=0.012, min_frac=0.00004):
    """(L890) background inside the model where the art is solid: a toe standing free of its foot, an ear off its skull
    . The model's
    outline is closed by a small disc (`close_frac` of its height): what that closing fills but the model leaves empty,
    and the art has solid, is a gap. Returns [(area m2, h, z, width m)] largest first, each over `min_frac` of the figure's
    height squared."""
    ht = max(1, int(mask.any(1).sum()))
    k = max(3, int(ht * close_frac) | 1)
    im = Image.fromarray((mask * 255).astype(np.uint8))
    cl = np.asarray(im.filter(ImageFilter.MaxFilter(k)).filter(ImageFilter.MinFilter(k))) > 127
    g = cl & ~mask & artm
    if known is not None:
        g &= known
    out = []
    seen = np.zeros_like(g)
    H, W = g.shape
    ys, xs = np.nonzero(g)
    for y0, x0 in zip(ys, xs):
        if seen[y0, x0]:
            continue
        st = [(y0, x0)]
        seen[y0, x0] = True
        pts = []
        while st:
            grow_gap(H, W, g, pts, seen, st)
        if len(pts) < min_frac * ht * ht:
            continue
        P = np.array(pts)
        h, z = shot.to_m(P[:, 1].mean(), P[:, 0].mean())
        out.append((len(pts) * shot.mpp**2, h, z, (np.ptp(P[:, 1]) + 1) * shot.mpp))
    return sorted(out, reverse=True)


def run_along(mask, shot, p, q):
    """the longest unbroken run of the figure along the segment p-q (metres), in metres"""
    (u0, v0), (u1, v1) = shot.to_px(*p), shot.to_px(*q)
    n = int(max(abs(u1 - u0), abs(v1 - v0))) + 1
    us = np.round(np.linspace(u0, u1, n)).astype(int)
    vs = np.round(np.linspace(v0, v1, n)).astype(int)
    ok = (us >= 0) & (us < mask.shape[1]) & (vs >= 0) & (vs < mask.shape[0])
    on = np.zeros(n, bool)
    on[ok] = mask[vs[ok], us[ok]]
    best = cur = 0
    for x in on:
        cur = cur + 1 if x else 0
        best = max(best, cur)
    return best * math.hypot(q[0] - p[0], q[1] - p[1]) / max(1, n - 1)


def run_span(mask, shot, p, q):
    """the figure's span along p-q (metres): first to last figure pixel, gaps counted; a hand whose fingers part (L823)"""
    (u0, v0), (u1, v1) = shot.to_px(*p), shot.to_px(*q)
    n = int(max(abs(u1 - u0), abs(v1 - v0))) + 1
    us = np.round(np.linspace(u0, u1, n)).astype(int)
    vs = np.round(np.linspace(v0, v1, n)).astype(int)
    ok = (us >= 0) & (us < mask.shape[1]) & (vs >= 0) & (vs < mask.shape[0])
    on = np.zeros(n, bool)
    on[ok] = mask[vs[ok], us[ok]]
    i = np.nonzero(on)[0]
    return 0.0 if not len(i) else (i[-1] - i[0] + 1) * math.hypot(q[0] - p[0], q[1] - p[1]) / max(1, n - 1)


def run_through(mask, shot, p, q):
    """the run of the figure along p-q that holds the segment's middle (metres): an arm measured across itself, not the
    longest run, which takes the body too where the arm lies against it; 0 when the middle is off the figure"""
    (u0, v0), (u1, v1) = shot.to_px(*p), shot.to_px(*q)
    n = int(max(abs(u1 - u0), abs(v1 - v0))) + 1
    us = np.round(np.linspace(u0, u1, n)).astype(int)
    vs = np.round(np.linspace(v0, v1, n)).astype(int)
    ok = (us >= 0) & (us < mask.shape[1]) & (vs >= 0) & (vs < mask.shape[0])
    on = np.zeros(n, bool)
    on[ok] = mask[vs[ok], us[ok]]
    m = n // 2
    if not on[m]:
        return 0.0
    a = m
    while a > 0 and on[a - 1]:
        a -= 1
    b = m
    while b < n - 1 and on[b + 1]:
        b += 1
    return (b - a + 1) * math.hypot(q[0] - p[0], q[1] - p[1]) / max(1, n - 1)


def across(mask, shot, j0, j1, reach):
    """the figure's width at right angles to the bone j0-j1, through its middle"""
    mx, mz = (j0[0] + j1[0]) / 2, (j0[1] + j1[1]) / 2
    dx, dz = j1[0] - j0[0], j1[1] - j0[1]
    L = math.hypot(dx, dz) or 1.0
    nx, nz = -dz / L, dx / L
    return run_through(mask, shot, (mx - nx * reach, mz - nz * reach), (mx + nx * reach, mz + nz * reach))


def figure(mask, shot):
    """the figure's middle (h) and ground (z) and height in metres, from its mask"""
    rows = np.nonzero(mask.any(1))[0]
    cols = np.nonzero(mask.any(0))[0]
    if not len(rows):
        return 0.0, 0.0, 1.0
    top = shot.to_m(0, rows[0])[1]
    bot = shot.to_m(0, rows[-1] + 1)[1]
    mid = (shot.to_m(cols[0], 0)[0] + shot.to_m(cols[-1] + 1, 0)[0]) / 2
    return mid, bot, max(1e-6, top - bot)


def slide(fit, shot, frac=0.12, mmask=None):
    """the art moved sideways (up to frac of the model's length) to where its outline meets the model's most: a tail or
    a mane wider in the art than on the model put the box centres apart and every measure along with them"""
    art, artm, info = fit
    m0, _, m1, _ = bbox(shot.mask if mmask is None else mmask)
    lim = int(frac * (m1 - m0))
    kn = info.get('known')
    best = (iou(artm, shot.mask, kn), 0)
    for dx in range(-lim, lim + 1, max(1, lim // 30)):
        if dx:
            best = max(best, (iou(np.roll(artm, dx, 1), shot.mask, None if kn is None else np.roll(kn, dx, 1)), dx))
    dx = best[1]
    if dx:
        art = np.roll(art, dx, 1)
        artm = np.roll(artm, dx, 1)
        if kn is not None:
            info = dict(info, known=np.roll(kn, dx, 1))
        if dx > 0:
            art[:, :dx] = 0
            artm[:, :dx] = False
        else:
            art[:, dx:] = 0
            artm[:, dx:] = False
    info = dict(info, slide_m=round(dx * shot.mpp, 4))
    return best[0], (art, artm, info)


def iou(a, b, known=None):
    if known is not None:
        a = a & known
        b = b & known
    return float((a & b).sum()) / max(1, float((a | b).sum()))


def breadth(artm, shot, grid, tol=0.12):
    """[(z, art, model)] at each grid height where the figure's breadth (its outer edges) differs by more than tol"""
    out = []
    h0, z1 = shot.to_m(0, 0)
    h1, z0 = shot.to_m(shot.W, shot.H)
    for k in range(int(math.ceil(z0 / grid)), int(math.floor(z1 / grid)) + 1):
        v = int(round(shot.to_px(0, k * grid)[1]))
        if not 0 <= v < shot.H:
            continue
        w = []
        for m in (artm, shot.mask):
            c = np.nonzero(m[v])[0]
            w.append((c[-1] - c[0] + 1) * shot.mpp if len(c) > 2 else 0.0)
        if w[0] > 0.02 and w[1] > 0 and abs(w[1] / w[0] - 1) > tol:
            out.append((k * grid, w[0], w[1]))
    return out


def outline(m):
    e = np.zeros_like(m)
    e[1:-1, 1:-1] = m[1:-1, 1:-1] & ~(m[:-2, 1:-1] & m[2:, 1:-1] & m[1:-1, :-2] & m[1:-1, 2:])
    return e


def draw_grid(H, W, d, grid, shot):
    h0, z1 = shot.to_m(0, 0)
    h1, z0 = shot.to_m(W, H)
    for k in range(int(math.floor(h0 / grid)), int(math.ceil(h1 / grid)) + 1):
        u = shot.to_px(k * grid, 0)[0]
        d.line([(u, 0), (u, H)], fill=(255, 255, 255) if k else (255, 220, 0), width=1)
        if k % 2 == 0:
            d.text((u + 2, H - 12), '%.2f' % (k * grid), fill=(200, 0, 160))
    for k in range(int(math.floor(z0 / grid)), int(math.ceil(z1 / grid)) + 1):
        v = shot.to_px(0, k * grid)[1]
        d.line([(0, v), (W, v)], fill=(255, 255, 255), width=1)
        if k % 2 == 0:
            d.text((2, v - 12), '%.2f' % (k * grid), fill=(200, 0, 160))


def sheet(art, artm, shot, grid, out, lines=()):
    W, H = shot.W, shot.H
    panels = []
    model = np.asarray(Image.new('RGB', (W, H), (232, 228, 222))).copy()
    a = shot.rgba[:, :, 3:4] / 255.0
    model = (model * (1 - a) + shot.rgba[:, :, :3] * a).astype(np.uint8)
    both = (art * 0.75 + 64).astype(np.uint8)
    both[outline(artm)] = (0, 220, 255)
    both[outline(shot.mask)] = (255, 40, 40)
    for im_ in (art, model, both):
        im = Image.fromarray(im_)
        d = ImageDraw.Draw(im)
        draw_grid(H, W, d, grid, shot)
        for p, q, col in lines:
            d.line([shot.to_px(*p), shot.to_px(*q)], fill=col, width=3)
        panels.append(im)
    T = Image.new('RGB', (W * 3 + 20, H + 24), 'white')
    dd = ImageDraw.Draw(T)
    for i, (im, cap) in enumerate(
        zip(panels, ("art, on the model's scale", 'model', 'art with outlines: model red, art cyan'))
    ):
        T.paste(im, (i * (W + 10), 24))
        dd.text((i * (W + 10) + 4, 6), cap + ' (grid %g m)' % grid, fill='black')
    T.save(out + '-overlay.jpg', quality=90)
    return out + '-overlay.jpg'


PARTKEY = {
    'arms': 'widths',
    'hands': 'dims',
    'legs and feet': 'dims',
    'clothing': 'items',
    ITEMS_SHEET: 'items',
}


def measure_width(art_m, p, res, s, shot):
    for cnt in ('fingers', 'toes'):
        if cnt in s:
            res.append((p, cnt, dict(s[cnt])))
    if 'line' not in s:
        return
    ra = run_span if s.get('span') else run_along
    mv = ra(shot.mask, shot, *s['line'])
    av = s['art'] if isinstance(s.get('art'), (int, float)) else ra(art_m, shot, *(s.get('art_line') or s['line']))
    e = {'art': round(float(av), 4), 'model': round(float(mv), 4)}
    if s.get('by'):
        e['by'] = s['by']
    elif s.get('span'):
        e['by'] = 'span, first to last figure pixel along the line'
    if PARTKEY.get(p) == 'items':
        e = {'name': s['name'], **e}
    else:
        e = {'at': s['at'], **e}
    res.append((p, PARTKEY.get(p, 'dims'), e))


def measure_spec(art_m, res, s, shot, view):
    if s.get('view') != view:
        return
    p = s['part']
    if 'length' in s:
        L = s['length']
        res.append((p, 'length', {'art': round(math.dist(*L['art']), 4), 'model': round(math.dist(*L['model']), 4)}))
        return
    if 'joints' in s:
        J = s['joints']
        sd = s.get('side', 'R')
        fig = {'model': figure(shot.mask, shot), 'art': figure(art_m, shot)}
        M = {'model': shot.mask, 'art': art_m}
        reach = 0.25 * fig['model'][2]
        for seg, a_, b_ in ((UPPER_ARM, 'shoulder', 'elbow'), ('forearm', 'elbow', 'wrist')):
            if not all(k in J[w] for w in ('art', 'model') for k in (a_, b_)):
                continue
            L = {w: round(math.dist(J[w][a_], J[w][b_]), 4) for w in ('art', 'model')}
            res.append((p, 'segs', {'side': sd, 'seg': seg, **L, 'share': {w: round(L[w] / fig[w][2], 4) for w in L}}))
            W_ = {w: round(float(across(M[w], shot, J[w][a_], J[w][b_], reach)), 4) for w in ('art', 'model')}
            res.append((p, 'widths', {'at': seg, **W_, 'by': 'across', 'side': sd}))
        if 'hand' in J['art'] and 'hand' in J['model']:
            res.append(
                (
                    p,
                    'hands_at',
                    {
                        'side': sd,
                        **{
                            w: [
                                round((J[w]['hand'][0] - fig[w][0]) / fig[w][2], 4),
                                round((J[w]['hand'][1] - fig[w][1]) / fig[w][2], 4),
                            ]
                            for w in ('art', 'model')
                        },
                    },
                )
            )
        return
    measure_width(art_m, p, res, s, shot)


def measure(spec, view, art_m, shot):
    """each measure for this view: [(row part, field, entry)]"""
    res = []
    for s in spec:
        measure_spec(art_m, res, s, shot, view)
    return res


def write_measures(overlap, overlay, path, res, row, side_parts):
    for part, field, e in res:
        r = row(part)
        if field in ('length', 'fingers', 'toes'):
            r[field] = e
            continue
        if field in ('segs', 'hands_at'):
            same = lambda x: x.get('side') == e.get('side') and x.get('seg') == e.get('seg')
            r[field] = [x for x in r.get(field, []) if not same(x)] + [e]
            continue
        key = 'name' if field == 'items' else 'at'
        L = [x for x in r.get(field, []) if not (x.get(key) == e[key] and x.get('side') == e.get('side'))]
        L.append(e)
        r[field] = L
    if overlap is not None:
        row('silhouette')['overlap'] = round(float(overlap), 3)
    if overlay:
        for part in side_parts:
            row(part)['overlay'] = os.path.relpath(overlay, os.path.dirname(os.path.abspath(path)))


def write_audit(path, view, res, overlay=None, side_parts=(), overlap=None):
    A = json.load(open(path))
    rows = A.setdefault('rows', [])

    def row(part):
        for r in rows:
            if r.get('view') == view and r.get('part') == part:
                return r
        r = {'view': view, 'part': part, 'art': '', 'model': '', 'verdict': 'mismatch', 'evidence': ''}
        rows.append(r)
        return r

    write_measures(overlap, overlay, path, res, row, side_parts)
    json.dump(A, open(path, 'w'), indent=1)


def report_measures(o, ov, res, sc_, view):
    for part, field, e in res:
        r_ = (
            (' %d%%' % round(100 * e['model'] / e['art']))
            if isinstance(e, dict)
            and isinstance(e.get('art'), (int, float))
            and e['art'] > 0
            and isinstance(e.get('model'), (int, float))
            else ''
        )
        print('artmeasure: %s / %s %s %s%s' % (view, part, field, json.dumps(e), r_))
    if o.max_off is not None:
        off_ = [
            (part, e)
            for part, field, e in res
            if field in ('dims', 'widths')
            and part in ('arms', 'legs and feet', 'hands', 'legs', 'head')
            and isinstance(e, dict)
            and isinstance(e.get('art'), (int, float))
            and e['art'] > 0
            and abs(e['model'] / e['art'] - 1) > o.max_off
        ]
        for part, e in off_:
            print(
                'artmeasure: FAIL %s / %s %s: model %.3f against the art %.3f m (%d%%, --max-off %d%%)'
                % (
                    view,
                    part,
                    e.get('at', ''),
                    e['model'],
                    e['art'],
                    round(100 * e['model'] / e['art']),
                    round(100 * o.max_off),
                )
            )
        if off_:
            sys.exit(1)
        print('artmeasure: %s limb and head widths within %d%% of the art' % (view, round(100 * o.max_off)))
    if o.audit:
        from_side = (
            ['head shape', 'face', 'face profile', 'ears', 'arms', 'expression and look'] if view == 'side' else ()
        )
        write_audit(o.audit, view, res, ov if view == 'side' else None, from_side, sc_)


def report_gaps(bad_, gp_, ht_, view):
    for a_, h_, z_, w_ in gp_:
        mir_ = any(
            abs(h2_ + h_) < 0.01 * ht_ and abs(z2_ - z_) < 0.01 * ht_
            for a2_, h2_, z2_, w2_ in gp_
            if (h2_, z2_) != (h_, z_)
        )
        fail_ = a_ > 2e-4 * ht_**2 or (a_ > 8e-5 * ht_**2 and mir_)
        if fail_:
            bad_.append(h_)
        print(
            'artmeasure: %s %s at h %.3f z %.3f m, %.1f mm across (%.1f mm2)%s'
            % (
                view,
                'GAP' if fail_ else 'gap (look)',
                h_,
                z_,
                w_ * 1000,
                a_ * 1e6,
                ': the art is solid there'
                if fail_
                else (': both sides' if mir_ else ": one side only, where the art's two sides differ"),
            )
        )


def report_view(fits, o, out, shot, view):
    sc_, flip_, (art, artm, info) = max(fits, key=lambda t: t[0])
    print(
        'artmeasure: %s outlines overlap %.0f%%%s%s'
        % (
            view,
            100 * sc_,
            ' (art flipped)' if flip_ else '',
            (
                ' (the art is cut off at its frame, %s: compared inside the frame only, L531)'
                % ', '.join(info['cropped'])
            )
            if info.get('cropped')
            else '',
        )
    )
    for z_, a_, m_ in breadth(artm, shot, o.grid):
        print(
            'artmeasure: %s breadth at %.2f m: art %.3f, model %.3f m, %d%%' % (view, z_, a_, m_, round(100 * m_ / a_))
        )
    gp_ = gaps(artm, shot.mask, shot, info.get('known'))
    ht_ = shot.mask.any(1).sum() * shot.mpp
    bad_ = []
    report_gaps(bad_, gp_, ht_, view)
    if not gp_:
        print('artmeasure: %s no gaps the art does not have' % view)
    gp_ = bad_
    spec = json.load(open(o.measure)) if o.measure else []
    res = measure(spec, view, artm, shot)
    lines = [(s['line'][0], s['line'][1], (255, 0, 255)) for s in spec if s.get('view') == view and 'line' in s]
    ov = sheet(art, artm, shot, o.grid, out, lines)
    report_measures(o, ov, res, sc_, view)
    print('artmeasure: %s (%.4f m an art pixel)' % (ov, info['metres_per_art_px']))
    if gp_:
        return 1


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--art')
    ap.add_argument('--shot')
    ap.add_argument('--out')
    ap.add_argument('--flip', nargs='?', const='yes', default='no')
    ap.add_argument('--align', default='centre')
    ap.add_argument('--grid', type=float, default=0)
    ap.add_argument('--measure')
    ap.add_argument('--audit')
    ap.add_argument('--exclude', default='')
    ap.add_argument('--self-test', action='store_true')
    ap.add_argument('--max-off', type=float, default=None)
    o = ap.parse_args(argv)
    if o.self_test:
        return self_test()
    shot = Shot(o.shot)
    view = shot.meta['view']
    out = o.out or o.shot
    art_rgb = np.asarray(Image.open(o.art).convert('RGBA'))
    if o.grid <= 0:
        ht = (shot.mask.any(1).sum()) * shot.mpp
        o.grid = min((g for g in (0.01, 0.02, 0.05, 0.1, 0.2, 0.25, 0.5, 1.0) if ht / g <= 20), default=1.0)
    ways = [False, True] if o.flip == 'auto' else [o.flip in ('yes', 'true', '1')]
    EX = [[float(q) for q in b.split(',')] for b in o.exclude.split(';') if b.strip()]
    if EX:
        vv_, uu_ = np.mgrid[0 : shot.H, 0 : shot.W]
        hh_ = shot.c[0] + (uu_ - shot.W / 2) * shot.mpp
        zz_ = shot.c[1] - (vv_ - shot.H / 2) * shot.mpp
        keep_ = np.ones((shot.H, shot.W), bool)
        for h0_, z0_, h1_, z1_ in EX:
            keep_ &= ~(
                (hh_ >= min(h0_, h1_)) & (hh_ <= max(h0_, h1_)) & (zz_ >= min(z0_, z1_)) & (zz_ <= max(z0_, z1_))
            )
        print(
            'artmeasure: %s overlap leaves out %s (model metres, --exclude: the art view was cut there)'
            % (view, o.exclude)
        )
    fm_ = (shot.mask & keep_) if EX else None

    def _fit(w_):
        f_ = fit_art(art_rgb, shot, o.align, w_, fm_)
        if EX:
            kn_ = f_[2].get('known')
            f_[2]['known'] = keep_ if kn_ is None else (kn_ & keep_)
        return f_

    fits = [slide(f, shot, mmask=fm_) + (w_,) for w_ in ways for f in [_fit(w_)]]
    fits = [(a_, w_, f_) for a_, f_, w_ in fits]
    return report_view(fits, o, out, shot, view)


def check_arm_measures(bad, r, w):
    if not (abs(w['model'] - 0.10) < 0.012 and abs(w['art'] - 0.12) < 0.012):
        bad.append('arm widths %s, wanted model 0.10 art 0.12' % w)
    if abs(r['arms']['length']['model'] - 0.4) > 1e-6:
        bad.append('arm length %s' % r['arms']['length'])
    acr = {x['at']: x for x in r['arms']['widths'] if x.get('by') == 'across'}
    if not (
        UPPER_ARM in acr and abs(acr[UPPER_ARM]['model'] - 0.10) < 0.012 and abs(acr[UPPER_ARM]['art'] - 0.12) < 0.012
    ):
        bad.append('arm across %s, wanted model 0.10 art 0.12' % acr.get(UPPER_ARM))
    sg = {x['seg']: x for x in r['arms'].get('segs', [])}
    if not (
        'forearm' in sg
        and abs(sg['forearm']['model'] - 0.18) < 1e-6
        and abs(sg['forearm']['share']['model'] - 0.18) < 0.01
    ):
        bad.append('forearm length %s' % sg.get('forearm'))
    ha = (r['arms'].get('hands_at') or [{}])[0]
    if not (ha.get('model') and abs(ha['model'][0] - 0.225) < 0.02 and abs(ha['model'][1] - 0.41) < 0.02):
        bad.append('hand at %s' % ha)


def self_test():
    """a figure drawn twice at different sizes on different grounds measures the same"""
    import tempfile

    d = tempfile.mkdtemp()
    bad = []
    try:
        W = 400
        mpp = 0.005
        rgba = np.zeros((W, W, 4), np.uint8)

        def px(h, z):
            return int(W / 2 + h / mpp), int(W / 2 - (z - 0.5) / mpp)

        u0, v0 = px(-0.2, 1.0)
        u1, v1 = px(0.2, 0.0)
        rgba[v0:v1, u0:u1] = (90, 160, 60, 255)
        a0, b0 = px(0.25, 0.8)
        a1, b1 = px(0.35, 0.4)
        rgba[b0:b1, a0:a1] = (90, 160, 60, 255)
        Image.fromarray(rgba).save(os.path.join(d, 's-front.png'))
        json.dump(
            {'view': 'front', 'mpp': mpp, 'w': W, 'h': W, 'c': [0.0, 0.5]}, open(os.path.join(d, 's-front.json'), 'w')
        )
        art = np.zeros((500, 600, 3), np.uint8)
        s = 300
        ox, oy = 300, 450

        def apx(h, z):
            return int(ox + h * s), int(oy - z * s)

        p0, q0 = apx(-0.2, 1.0)
        p1, q1 = apx(0.2, 0.0)
        art[q0:q1, p0:p1] = (200, 170, 120)
        p0, q0 = apx(0.25, 0.8)
        p1, q1 = apx(0.37, 0.4)
        art[q0:q1, p0:p1] = (200, 170, 120)
        Image.fromarray(art).save(os.path.join(d, ART_FILE))
        spec = [
            {'part': 'arms', 'view': 'front', 'at': 'elbow', 'line': [[0.22, 0.6], [0.45, 0.6]]},
            {
                'part': 'arms',
                'view': 'front',
                'length': {'model': [[0.3, 0.8], [0.3, 0.4]], 'art': [[0.31, 0.8], [0.31, 0.4]]},
            },
            {'part': ITEMS_SHEET, 'view': 'front', 'name': 'body', 'line': [[-0.3, 0.5], [0.22, 0.5]]},
            {
                'part': 'arms',
                'view': 'front',
                'side': 'L',
                'joints': {
                    'model': {'shoulder': [0.3, 0.8], 'elbow': [0.3, 0.6], 'wrist': [0.3, 0.42], 'hand': [0.3, 0.41]},
                    'art': {'shoulder': [0.31, 0.8], 'elbow': [0.31, 0.6], 'wrist': [0.31, 0.42], 'hand': [0.31, 0.41]},
                },
            },
        ]
        json.dump(spec, open(os.path.join(d, 'm.json'), 'w'))
        json.dump({'rows': []}, open(os.path.join(d, AUDIT_FILE), 'w'))
        main(
            [
                '--art',
                os.path.join(d, ART_FILE),
                '--shot',
                os.path.join(d, 's-front'),
                '--measure',
                os.path.join(d, 'm.json'),
                '--audit',
                os.path.join(d, AUDIT_FILE),
            ]
        )
        A = json.load(open(os.path.join(d, AUDIT_FILE)))
        r = {x['part']: x for x in A['rows']}
        w = r['arms']['widths'][0]
        check_arm_measures(bad, r, w)
        it = r[ITEMS_SHEET]['items'][0]
        if not (abs(it['model'] - 0.4) < 0.015 and abs(it['art'] - 0.4) < 0.015):
            bad.append('item size %s' % it)
        if not os.path.exists(os.path.join(d, 's-front-overlay.jpg')):
            bad.append('no overlay written')
        u0, v0 = px(-0.02, 1.5)
        u1, v1 = px(0.02, 1.0)
        rgba[v0:v1, u0:u1] = (90, 160, 60, 255)
        Image.fromarray(rgba).save(os.path.join(d, 'r-front.png'))
        json.dump(
            {'view': 'front', 'mpp': mpp, 'w': W, 'h': W, 'c': [0.0, 0.5]}, open(os.path.join(d, 'r-front.json'), 'w')
        )
        import io
        import contextlib
        import re as _re

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            main(
                [
                    '--art',
                    os.path.join(d, ART_FILE),
                    '--shot',
                    os.path.join(d, 'r-front'),
                    '--exclude=-0.1,1.02,0.1,1.6',
                ]
            )
        ov_ = _re.search(r'outlines overlap (\d+)%', buf.getvalue())
        if not (ov_ and int(ov_.group(1)) >= 90):
            bad.append(
                'an excluded part above the head still sizes the art (overlap %s, wanted 90%% or more, L770)'
                % (ov_ and ov_.group(1))
            )
    finally:
        import shutil

        shutil.rmtree(d, ignore_errors=True)
    if bad:
        print('artmeasure self-test FAILED: ' + '; '.join(bad))
        sys.exit(1)
    print('artmeasure self-test: ok')


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]) or 0)
