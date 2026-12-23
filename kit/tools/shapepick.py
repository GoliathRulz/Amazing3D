"""tools/shapepick.py (L1066) - SCORED RETRIES: several shape references made for one character (TripoSG runs with other
seeds or other input views) are each fitted to the art and scored against it, before anyone builds on one, and only the
best few are shown, beside the art.

the owner 2026-12-11 12:51Z approved the Amazing3D scope plan (Hyper3D's "Free Retry" and batch of results, done our way):
"Retries, partial redo, then rigging". One run of a shape model is a coin toss: a character's front-view seeds read his brow
shadow as sunglasses and the q045 run did not (12-10), and nothing compared the runs; a person opened each one. This
reads them all, with the same outline the checks use, and picks.

    python3 tools/shapepick.py <shape.glb|obj> [<shape> ...] --art front=f.png side=s.png back=b.png
        [--out <dir>] [--top 3] [--tol 0.012] [--down 4] [--head-frac 0.30] [--rank all|head]
        [--w-profile 1.0] [--w-stray 4.0] [--no-refine] [--side-faces left|right|auto]

A shape is in TripoSG's frame (Y up, the figure faces +Z, the viewer's right +X); a folder in the list adds every .glb
and .obj in it. A head file beside a body from the same run (`*-head80k-<run>.glb` beside `*-body60k-<run>.glb`) is not a
candidate of its own: the head is read as the top --head-frac of its body's figure, so it is scored in the body's fit.

Each candidate is fitted to each cut-out view height to height and centre to centre (the side view tried facing both
ways; a run fed a three-quarter view, named q045 and so on, also tried turned by that angle either way), then a small
search over pitch and yaw (the turn tools/bodyalign.py found on a character), and scored in each view:
  iou      outline overlap with the art (shape and art over shape or art)
  profile  row by row, the shape's width against the art's (the sum of |shape - art| over the sum of the art's widths):
           an arm a fifth thinner than the art costs here even when the overlap is high
  stray    the share of the shape's points outside the art's outline by more than --tol of the figure's height
           (tools/shapetrim.py's test: a part the art does not draw)
  head     the same overlap read only in the top --head-frac of the figure
score = mean iou - w_profile * mean profile - w_stray * worst stray (or the head overlap alone with --rank head).
`clean` is true when no point is stray in any view (the bar tools/shapetrim.py --check holds before a shape is shown).

Writes <out>/shapepick.json (every candidate, best first, with its fit and readings) and <out>/shapepick.png: the art
in the first column, then each of the --top best as front, side and back overlays (grey where both agree, red where the
shape is past the art, blue where the art is not filled), with its score. Exit 0 when the best is clean, 3 when none is
clean (trim the best with tools/shapetrim.py or make more runs), 2 on bad arguments. Needs numpy, scipy, Pillow, trimesh.
"""

import os
import re
import sys
import json
import argparse
import numpy as np
import trimesh
from PIL import Image, ImageDraw
from scipy import ndimage as nd, optimize

ap = argparse.ArgumentParser(description='Rank shape references against the art (L1066).')
ap.add_argument('shapes', nargs='+')
ap.add_argument('--art', nargs='+', required=True)
ap.add_argument('--out', default='shapepick')
ap.add_argument('--top', type=int, default=3)
ap.add_argument('--tol', type=float, default=0.012)
ap.add_argument('--down', type=int, default=4)
ap.add_argument('--head-frac', type=float, default=0.30)
ap.add_argument('--rank', choices=('all', 'head'), default='all')
ap.add_argument('--w-profile', type=float, default=1.0)
ap.add_argument('--w-stray', type=float, default=4.0)
ap.add_argument('--no-refine', action='store_true')
ap.add_argument('--side-faces', choices=('left', 'right', 'auto'), default='auto')
A = ap.parse_args()
ART = dict(a.split('=', 1) for a in A.art)
if not {'front', 'side'} <= set(ART) or not set(ART) <= {'front', 'side', 'back'}:
    print('--art needs front= and side= (and back=)', file=sys.stderr)
    sys.exit(2)

files = []
for s in A.shapes:
    if os.path.isdir(s):
        files += sorted(os.path.join(s, f) for f in os.listdir(s) if f.lower().endswith(('.glb', '.obj')))
    elif os.path.isfile(s):
        files.append(s)
    else:
        print('no such shape: ' + s, file=sys.stderr)
        sys.exit(2)
heads = {f for f in files if re.search(r'head\d*k?', os.path.basename(f), re.I)}
bodies = [f for f in files if f not in heads] or files
if not bodies:
    print('no shapes', file=sys.stderr)
    sys.exit(2)


def load_art(p):
    a = np.asarray(Image.open(p).convert('RGBA'))[..., 3] > 128
    lab, n = nd.label(a)
    if n > 1:
        a = lab == 1 + int(np.argmax(nd.sum(a, lab, range(1, n + 1))))
    ys, xs = np.nonzero(a)
    a = a[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]
    a = a[:: A.down, :: A.down]
    return a, nd.distance_transform_edt(~a)


VIEWS = {k: load_art(ART[k]) for k in ('front', 'side', 'back') if k in ART}


def axes(
    view, side_sign
):
    if view == 'front':
        return np.array([1.0, 0, 0])
    if view == 'back':
        return np.array([-1.0, 0, 0])
    return np.array([0, 0, side_sign])


def rot(rx, ry):
    cx, sx, cy, sy = np.cos(rx), np.sin(rx), np.cos(ry), np.sin(ry)
    return np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]]) @ np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])


def raster(V, F, view, side_sign, shape):
    h, w = shape
    u = V @ axes(view, side_sign)
    y = V[:, 1]
    y0, y1 = y.min(), y.max()
    k = (h - 1) / max(1e-9, y1 - y0)
    cu = (u.min() + u.max()) / 2.0
    fx = (w - 1) / 2.0 + (u - cu) * k
    fy = (y1 - y) * k
    im = Image.new('L', (w, h))
    d = ImageDraw.Draw(im)
    for t in F:
        d.polygon([(fx[t[0]], fy[t[0]]), (fx[t[1]], fy[t[1]]), (fx[t[2]], fy[t[2]])], fill=255)
    return np.asarray(im) > 0, (np.round(fx).astype(int), np.round(fy).astype(int))


def readings(V, F, side_sign):
    out = {}
    for view, (art, dist) in VIEWS.items():
        h, w = art.shape
        pad = w // 2
        big = np.zeros((h, w + 2 * pad), bool)
        big[:, pad : pad + w] = art
        m, (px, py) = raster(V, F, view, side_sign, big.shape)
        inter = (m & big).sum()
        uni = max(1, (m | big).sum())
        rows = big.any(1)
        wa = big.sum(1)[rows].astype(float)
        ws = m.sum(1)[rows].astype(float)
        hb = int(round(A.head_frac * h))
        hi = (m[:hb] & big[:hb]).sum() / max(1, (m[:hb] | big[:hb]).sum())
        dbig = np.full(big.shape, 1e9)
        dbig[:, pad : pad + w] = dist
        ok = (px >= 0) & (px < big.shape[1]) & (py >= 0) & (py < h)
        far = np.ones(len(px), bool)
        far[ok] = dbig[py[ok], px[ok]] > A.tol * h
        out[view] = dict(
            iou=round(float(inter / uni), 4),
            profile=round(float(np.abs(ws - wa).sum() / max(1.0, wa.sum())), 4),
            stray=round(float(far.mean()), 5),
            head=round(float(hi), 4),
            _m=m,
            _a=big,
        )
    return out


def total(r):
    v = [x for x in r.values()]
    if A.rank == 'head':
        return float(np.mean([x['head'] for x in v]))
    return float(
        np.mean([x['iou'] for x in v])
        - A.w_profile * np.mean([x['profile'] for x in v])
        - A.w_stray * max(x['stray'] for x in v)
    )


def run_tag(p):
    return re.sub(r'(body|head)\d*k?-?', '', os.path.splitext(os.path.basename(p))[0], flags=re.I)


results = []
for f in bodies:
    msh = trimesh.load(f, force='mesh', process=False)
    V0 = np.asarray(msh.vertices, float)
    E = np.asarray(msh.faces)
    ctr = V0.mean(0)

    def tf(p):
        s, tx, ty, tz, rx, ry = p
        return (V0 - ctr) @ rot(np.radians(rx), np.radians(ry)).T * s + ctr + [tx, ty, tz]

    signs = (-1.0, 1.0) if A.side_faces == 'auto' else ((-1.0,) if A.side_faces == 'left' else (1.0,))
    qa = re.search(r'q(\d{3})', os.path.basename(f))
    yaws = (0.0,) if not qa else (0.0, float(qa.group(1)), -float(qa.group(1)))
    best = None
    for sg in signs:
        for y0 in yaws:
            p0 = np.array([1, 0, 0, 0, 0, y0])
            r0 = readings(tf(p0), E, sg)
            sc0 = total(r0)
            if best is None or sc0 > best[0]:
                best = (sc0, sg, p0, r0)
    sc, sg, p, r = best
    if not A.no_refine:
        y0 = p[5]
        fun = lambda q: -total(readings(tf(np.array([1, 0, 0, 0, q[0], y0 + q[1]])), E, sg))
        o = optimize.minimize(
            fun,
            np.zeros(2),
            method='Powell',
            bounds=[(-15, 15), (-15, 15)],
            options=dict(xtol=0.05, ftol=1e-4, maxfev=40),
        )
        p2 = np.array([1, 0, 0, 0, o.x[0], y0 + o.x[1]])
        r2 = readings(tf(p2), E, sg)
        if total(r2) > sc:
            sc, p, r = total(r2), p2, r2
    tag = run_tag(f)
    head = next((h for h in heads if run_tag(h) == tag and os.path.dirname(h) == os.path.dirname(f)), None)
    results.append(
        dict(
            file=f,
            run=tag,
            head_file=head,
            score=round(sc, 4),
            side_sign=sg,
            fit=dict(pitch=round(float(p[4]), 2), yaw=round(float(p[5]), 2)),
            clean=all(v['stray'] == 0 for v in r.values()),
            views=r,
        )
    )
    print(
        '%-40s score %.4f  %s'
        % (
            os.path.basename(f),
            sc,
            '  '.join(
                '%s iou %.3f prof %.3f stray %.4f' % (k[0], v['iou'], v['profile'], v['stray']) for k, v in r.items()
            ),
        ),
        flush=True,
    )

results.sort(key=lambda x: -x['score'])
os.makedirs(A.out, exist_ok=True)
json.dump(
    dict(
        rank=A.rank,
        tol=A.tol,
        head_frac=A.head_frac,
        weights=dict(profile=A.w_profile, stray=A.w_stray),
        art=ART,
        candidates=[
            {
                k: (
                    v
                    if k != 'views'
                    else {n: {a: b for a, b in x.items() if not a.startswith('_')} for n, x in v.items()}
                )
                for k, v in c.items()
            }
            for c in results
        ],
    ),
    open(os.path.join(A.out, 'shapepick.json'), 'w'),
    indent=1,
)

top = results[: max(1, A.top)]
cell = 260
names = list(VIEWS)
sheet = Image.new('RGB', (cell * len(names), (len(top) + 1) * (cell + 44)), (32, 32, 36))
d = ImageDraw.Draw(sheet)


def fit_cell(img):
    img.thumbnail((cell - 10, cell - 10))
    c = Image.new('RGB', (cell, cell), (32, 32, 36))
    c.paste(img, ((cell - img.width) // 2, (cell - img.height) // 2))
    return c


for j, n in enumerate(names):
    a = Image.open(ART[n]).convert('RGBA')
    bg = Image.new('RGBA', a.size, (32, 32, 36, 255))
    bg.alpha_composite(a)
    sheet.paste(fit_cell(bg.convert('RGB')), (j * cell, 0))
    d.text((j * cell + 6, cell + 6), 'art ' + n, fill=(230, 230, 230))
for i, c in enumerate(top):
    y = (i + 1) * (cell + 44)
    for j, n in enumerate(names):
        m, a = c['views'][n]['_m'], c['views'][n]['_a']
        im = np.full(m.shape + (3,), 32, np.uint8)
        im[m & a] = (200, 200, 200)
        im[m & ~a] = (230, 60, 50)
        im[~m & a] = (60, 110, 230)
        cols = np.nonzero((m | a).any(0))[0]
        im = im[:, cols.min() : cols.max() + 1]
        sheet.paste(fit_cell(Image.fromarray(im)), (j * cell, y))
        v = c['views'][n]
        d.text(
            (j * cell + 6, y + cell + 4),
            'iou %.3f  prof %.3f  stray %.4f' % (v['iou'], v['profile'], v['stray']),
            fill=(230, 230, 230),
        )
    d.text(
        (6, y + cell + 22),
        '%d. %s  score %.4f%s' % (i + 1, os.path.basename(c['file']), c['score'], '  clean' if c['clean'] else ''),
        fill=(255, 220, 120),
    )
sheet.save(os.path.join(A.out, 'shapepick.png'))
print(
    'best: %s (score %.4f, %s)'
    % (top[0]['file'], top[0]['score'], 'clean' if top[0]['clean'] else 'not clean: trim it with tools/shapetrim.py')
)
sys.exit(0 if top[0]['clean'] else 3)
