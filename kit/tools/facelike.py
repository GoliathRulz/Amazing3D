"""tools/facelike.py - THE FACE LIKENESS CHECK (L1109): a built face against the art's face, close up, feature by feature,
because an outline score cannot see a face (a human character's build passed the layover at 0.96 in every view and its
face still did not read as the art's).

    python3 tools/facelike.py <art.png> <render.png> <out_dir> --box x0,y0,x1,y1 [--rbox x0,y0,x1,y1] [--view front]
        [--bar 0.80 | --level lite|normal|realistic] [--eye-move 0.05] [--eye-size 0.30] [--mouth-size 0.25] [--pupil 0.03] [--skin-only] [--size 256] [--json]
        [--marks art.json,render.json]

No bpy: it reads two pictures. <art.png> is the character's painting from one view; <render.png> is the model rendered
from the same view at the same scale (tools/layover.py writes those renders; orthoshot.py does too). --box is the face
in the art as fractions of the picture (left, top, right, bottom: eyebrows to chin, ear to ear); --rbox is the face in
the render when it is not at the same place (the layover lines the feet and height up, so usually it is).

Both crops are scaled to --size, their light evened out (each pixel against its neighbourhood, so paint shade and
render light do not count), and the FEATURES are what is markedly darker than its surroundings: eyes and lashes, brows,
nostrils, the mouth line. Four parts, each a FAIL line and a non-zero exit:
1. FEATURE MATCH: the share of the art's feature pixels with a model feature pixel within 2% of the face's width, and
   the share the other way; their mean must reach --bar (0.80). A face with eyes in the wrong place, a missing mouth or
   painted marks the art has none of falls under it.
2. EYES: the two biggest feature patches in the face's upper half, away from its sides, are the eyes (or eye and brow joined). Each eye's
   centre moved more than --eye-move (5%) of the face's width, or its size off by more than --eye-size (30%), fails.
3. MOUTH: the widest feature patch in the lower third, near the middle line; its width off by more than --mouth-size (25%) fails, and so does
   a mouth the art has and the model does not.
4. EYE SPACING (L1140): the two eyes' centres' spacing against the art's; off by more than --pupil (3%) of the face's
   width fails. Hair over the face's edge can hide a face too wide or narrow; the spacing of the eyes it cannot.
--marks (L1280): each picture's 478 MediaPipe face points (tools/mpmarks.py writes them, {"pts": [[x, y, z], ...]} in
the picture's pixels); with them the eyes (each eye's outline: its middle and the area it encloses) and the mouth
(corner to corner) are measured from the points, not from dark patches. On a lifelike face the lashes, the lid's crease
and the nose's shadow join the eye's dark patch, so the patch's size and middle said more about the light than the eye.
--side-marks art.json,render.json (L1282): a profile's own points, {"pts": {"name": [x, y], ...}} in each picture's
pixels (the eye's outer corner, the nose tip, under the nose, the lips, the chin), since MediaPipe finds no face in a
pure profile and the two-eyes and middle-line-mouth parts above are a front face's. With them, every named point in
both files is measured: moved more than --point-move (4%) of the face's height fails, and the eyes and mouth parts are
not run. The feature match still is.
--ignore mask.png (L1282): a picture the art's size, white where the art shows something the model leaves out on
purpose (her hair, when the render hides it); features there count on neither side.
--skin-only (L1140): only lines inside the art's skin count (each row's span from its first to its last skin-coloured
pixel), so hair the art draws over the face's edge is not held against a render with the hair hidden. --rbox places
the face where it sits in the render when the art's views disagree on its rows (side and three-quarter drawings).
<out_dir>/facelike-<view>.png puts the art, the model and their features laid over (art only red, model only blue, both
white) side by side at 3x; a patch that runs into the crop's edge is outline or hair and is never an eye or a mouth; for the person who looks next; the numbers go to facelike-<view>.json.

The bars are where the kit starts (2026-12-13) and are reset from the first faces a person approves and refuses: a
face passes this AND the person's look, never this alone (docs/LESSONS.md L1109).
"""

import sys
import os
import json
import numpy as np
from PIL import Image, ImageFilter


def level_bar(name):
    """A fit level's bar (tools/fitlevel.py, L1324): --level lite, normal or realistic in place of --bar."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from fitlevel import bar

    try:
        return bar(name)
    except KeyError:
        sys.exit('--level is lite, normal or realistic')


def read_named(argv, pos):
    def flag(n, d=None):
        return argv[argv.index(n) + 1] if n in argv else d

    def box(s):
        b = [float(x) for x in s.split(',')]
        if len(b) != 4 or not (0 <= b[0] < b[2] <= 1 and 0 <= b[1] < b[3] <= 1):
            sys.exit('a box is four fractions: left,top,right,bottom')
        return b

    if not flag('--box'):
        sys.exit('--box is required: the face in the art, as fractions of the picture')
    o = {
        'art': pos[0],
        'render': pos[1],
        'out': pos[2],
        'box': box(flag('--box')),
        'view': flag('--view', 'front'),
        'bar': float(flag('--bar', level_bar(flag('--level')) if flag('--level') else 0.80)),
        'eye_move': float(flag('--eye-move', 0.05)),
        'eye_size': float(flag('--eye-size', 0.30)),
        'mouth_size': float(flag('--mouth-size', 0.25)),
        'pupil': float(flag('--pupil', 0.03)),
        'size': int(flag('--size', 256)),
        'json': '--json' in argv,
        'skin_only': '--skin-only' in argv,
    }
    o['rbox'] = box(flag('--rbox')) if flag('--rbox') else o['box']
    o['marks'] = flag('--marks').split(',') if flag('--marks') else None
    if o['marks'] and len(o['marks']) != 2:
        sys.exit("--marks is two files: the art's points,the render's points")
    o['side_marks'] = flag('--side-marks').split(',') if flag('--side-marks') else None
    if o['side_marks'] and len(o['side_marks']) != 2:
        sys.exit("--side-marks is two files: the art's points,the render's points")
    o['point_move'] = float(flag('--point-move', 0.04))
    o['ignore'] = flag('--ignore')
    return o


def args(argv):
    """Reads the command line: three paths, then flags with their values."""
    pos = [
        a
        for i, a in enumerate(argv)
        if not a.startswith('--') and (i == 0 or not argv[i - 1].startswith('--') or argv[i - 1] == '--json')
    ]
    if len(pos) < 3:
        sys.exit(
            'usage: facelike.py <art.png> <render.png> <out_dir> --box x0,y0,x1,y1 [--rbox ...] [--view front] [--bar 0.80]'
        )

    return read_named(argv, pos)


EYE_RINGS = (
    [33, 7, 163, 144, 145, 153, 154, 155, 133, 173, 157, 158, 159, 160, 161, 246],
    [362, 382, 381, 380, 374, 373, 390, 249, 263, 466, 388, 387, 386, 385, 384, 398],
)
MOUTH_ENDS = (61, 291)


def marked(path, img, b, S):
    """From one picture's face points: its two eyes and its mouth as (area, centre x, centre y, width, height) in the
    face crop's frame (S x S), the same shape the dark patches give."""
    P = np.array(json.load(open(path))['pts'], float)[:, :2]
    W, H = Image.open(img).size
    Q = np.c_[(P[:, 0] - b[0] * W) / ((b[2] - b[0]) * W) * S, (P[:, 1] - b[1] * H) / ((b[3] - b[1]) * H) * S]
    eyes_ = []
    for ring in EYE_RINGS:
        R = Q[ring]
        x, y = R[:, 0], R[:, 1]
        area = 0.5 * abs(np.dot(x, np.roll(y, 1)) - np.dot(y, np.roll(x, 1)))
        eyes_.append((area, x.mean(), y.mean(), np.ptp(x) + 1, np.ptp(y) + 1))
    eyes_.sort(key=lambda e: e[1])
    a, c = Q[MOUTH_ENDS[0]], Q[MOUTH_ENDS[1]]
    return eyes_, (0, (a[0] + c[0]) / 2, (a[1] + c[1]) / 2, abs(c[0] - a[0]) + 1, 1)


def side_points(path, img, b, S):
    """A profile's named points in the face crop's frame (S x S)."""
    P = json.load(open(path))['pts']
    W, H = Image.open(img).size
    return {
        k: ((v[0] - b[0] * W) / ((b[2] - b[0]) * W) * S, (v[1] - b[1] * H) / ((b[3] - b[1]) * H) * S)
        for k, v in P.items()
    }


def crop(path, b, size):
    """The face crop of a picture as grey values 0..1 at size x size, with any transparent background made mid grey."""
    im = Image.open(path).convert('RGBA')
    W, H = im.size
    c = im.crop((round(b[0] * W), round(b[1] * H), round(b[2] * W), round(b[3] * H))).resize(
        (size, size), Image.LANCZOS
    )
    bg = Image.new('RGBA', c.size, (128, 128, 128, 255))
    bg.alpha_composite(c)
    return np.asarray(bg.convert('L'), dtype=np.float64) / 255.0, bg.convert('RGB')


def features(g):
    """The dark feature mask: pixels well under their neighbourhood's light, measured against the face's own spread."""
    im = Image.fromarray((g * 255).astype(np.uint8))
    r = max(3, g.shape[0] // 24)
    local = np.asarray(im.filter(ImageFilter.GaussianBlur(r)), dtype=np.float64) / 255.0
    d = local - g
    s = d.std() or 1e-6
    m = d > 1.2 * s
    pad = np.pad(m, 1)
    n = sum(
        pad[1 + dy : pad.shape[0] - 1 + dy, 1 + dx : pad.shape[1] - 1 + dx] for dy in (-1, 0, 1) for dx in (-1, 0, 1)
    )
    return m & (n >= 4)


def near(a, b, r):
    """Where mask a has a pixel of mask b within r pixels (a square neighbourhood, grown one step at a time)."""
    g = b.copy()
    for _ in range(r):
        p = np.pad(g, 1)
        g = p[1:-1, 1:-1] | p[:-2, 1:-1] | p[2:, 1:-1] | p[1:-1, :-2] | p[1:-1, 2:]
    return a & g


def grow_patch(H, W, m, seen, stack, xs, ys):
    y, x = stack.pop()
    ys.append(y)
    xs.append(x)
    for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        v, u = y + dy, x + dx
        if 0 <= v < H and 0 <= u < W and m[v, u] and not seen[v, u]:
            seen[v, u] = True
            stack.append((v, u))


def patches(m):
    """Connected patches of a mask that stay off the crop's edge, each as (pixel count, centre x, centre y, width, height), biggest first."""
    seen = np.zeros_like(m)
    out = []
    H, W = m.shape
    for y0, x0 in zip(*np.nonzero(m)):
        if seen[y0, x0]:
            continue
        stack = [(y0, x0)]
        seen[y0, x0] = True
        ys = []
        xs = []
        while stack:
            grow_patch(H, W, m, seen, stack, xs, ys)
        ys = np.array(ys)
        xs = np.array(xs)
        if xs.min() <= 2 or ys.min() <= 2 or xs.max() >= W - 3 or ys.max() >= H - 3:
            continue
        out.append((len(ys), xs.mean(), ys.mean(), xs.max() - xs.min() + 1, ys.max() - ys.min() + 1))
    return sorted(out, key=lambda p: -p[0])


SPECK = 20


def side_lines(m):
    """A side view's feature mask with its specks (under SPECK pixels) and the lines its crop cuts (patches that run
    into the crop's edge) left out (L1444): on one profile they cost the match about .10, and neither is a feature."""
    seen = np.zeros_like(m)
    out = np.zeros_like(m)
    H, W = m.shape
    for y0, x0 in zip(*np.nonzero(m)):
        if seen[y0, x0]:
            continue
        stack, ys, xs = [(y0, x0)], [], []
        seen[y0, x0] = True
        while stack:
            grow_patch(H, W, m, seen, stack, xs, ys)
        ys, xs = np.array(ys), np.array(xs)
        cut = xs.min() <= 0 or ys.min() <= 0 or xs.max() >= W - 1 or ys.max() >= H - 1
        if len(ys) >= SPECK and not cut:
            out[ys, xs] = True
    return out


def eyes(m):
    """The two biggest patches in the upper half, off the sides, left one first; fewer when the face has fewer."""
    H = m.shape[0]
    top = m.copy()
    top[H // 2 :] = False
    W = m.shape[1]
    ps = [
        p
        for p in patches(top)
        if p[0] >= 0.0008 * m.size and 0.12 * W <= p[1] <= 0.88 * W and abs(p[1] - W / 2) >= 0.08 * W
    ]
    wide = [p for p in ps if p[3] >= p[4]]
    pairs = [
        (a[0] + b[0], a, b)
        for a in wide
        if a[1] < W / 2
        for b in wide
        if b[1] >= W / 2 and abs(a[2] - b[2]) <= 0.06 * H
    ]
    if pairs:
        _, a, b = max(pairs, key=lambda q: q[0])
        return [a, b]
    left = [p for p in ps if p[1] < W / 2][:1]
    right = [p for p in ps if p[1] >= W / 2][:1]
    return left + right


def mouth(m):
    """The widest patch in the lower third near the middle line, or None."""
    H = m.shape[0]
    low = m.copy()
    low[: int(H * 0.62)] = False
    W = m.shape[1]
    ps = [p for p in patches(low) if p[0] >= 0.0005 * m.size and 0.3 * W <= p[1] <= 0.7 * W]
    return max(ps, key=lambda p: p[3]) if ps else None


def skin_span(rgb):
    """The art's skin, row by row (L1140): the span from the first to the last pixel of the skin's colour (the median of
    a cheek patch, by hue share) on each row, so eyes, brows and mouth inside it count and hair beside or over the
    face's edge does not."""
    a = np.asarray(rgb, dtype=np.float64)
    H, W = a.shape[:2]
    ref = np.median(a[int(0.55 * H) : int(0.70 * H), int(0.25 * W) : int(0.40 * W)].reshape(-1, 3), axis=0)
    ch = a / (a.sum(axis=2, keepdims=True) + 1e-6)
    rc = ref / (ref.sum() + 1e-6)
    sk = (np.sqrt(((ch - rc) ** 2).sum(axis=2)) < 0.045) & (a.mean(axis=2) > 0.3 * ref.mean())
    out = np.zeros((H, W), bool)
    for y in range(H):
        xs = np.nonzero(sk[y])[0]
        if len(xs) > 1:
            out[y, xs[0] : xs[-1] + 1] = True
    return out


def check_eyes(S, ea, em, eye_rows, fails, o):
    for i, (a, b) in enumerate(zip(ea, em)):
        mv = float(np.hypot(a[1] - b[1], a[2] - b[2]) / S)
        sz = float(b[0] / a[0])
        eye_rows.append({'eye': 'left' if i == 0 else 'right', 'moved': round(mv, 3), 'size': round(sz, 2)})
        if mv > o['eye_move']:
            fails.append(
                f"{o['view']}: {eye_rows[-1]['eye']} eye sits {mv:.1%} of the face's width from the art's (most {o['eye_move']:.0%})"
            )
        if abs(sz - 1) > o['eye_size']:
            fails.append(
                f"{o['view']}: {eye_rows[-1]['eye']} eye is {sz:.0%} of the art's size (within {o['eye_size']:.0%})"
            )
    pupils = None
    if len(ea) == 2 and len(em) == 2:
        sa, sm_ = ea[1][1] - ea[0][1], em[1][1] - em[0][1]
        pupils = {
            'art': round(float(sa / S), 3),
            'model': round(float(sm_ / S), 3),
            'off': round(float(abs(sm_ - sa) / S), 3),
        }
        if abs(sm_ - sa) / S > o['pupil']:
            fails.append(
                f"{o['view']}: the eyes are {abs(sm_ - sa) / S:.1%} of the face's width {'further apart' if sm_ > sa else 'closer'} than the art's (most {o['pupil']:.0%})"
            )
    return pupils


def check_points(S, fails, o, pa, pm, pts):
    for k in sorted(set(pa) & set(pm)):
        mv = float(np.hypot(pa[k][0] - pm[k][0], pa[k][1] - pm[k][1]) / S)
        pts[k] = round(mv, 3)
        if mv > o['point_move']:
            fails.append(
                f"{o['view']}: point {k} sits {mv:.1%} of the face's height from the art's (most {o['point_move']:.0%})"
            )


def kept_lines(o, fa, fm, ca):
    """The two feature masks with what never counts left out: outside the art's skin (--skin-only), the --ignore
    picture's white and, in a profile, specks and cut lines."""
    S = o['size']
    if o[
        'skin_only'
    ]:
        span = skin_span(ca)
        fa = fa & span
        fm = fm & span
    if o['ignore']:
        ig = (
            np.asarray(
                Image.open(o['ignore'])
                .convert('L')
                .crop(
                    tuple(
                        round(v)
                        for v in (
                            o['box'][0] * Image.open(o['ignore']).size[0],
                            o['box'][1] * Image.open(o['ignore']).size[1],
                            o['box'][2] * Image.open(o['ignore']).size[0],
                            o['box'][3] * Image.open(o['ignore']).size[1],
                        )
                    )
                )
                .resize((S, S))
            )
            > 127
        )
        fa = fa & ~ig
        fm = fm & ~ig
    if o['side_marks']:
        fa, fm = side_lines(fa), side_lines(fm)
    return fa, fm


def check(o):
    """Runs the three parts and returns (result, fails, the three pictures for the sheet)."""
    S = o['size']
    ga, ca = crop(o['art'], o['box'], S)
    gm, cm = crop(o['render'], o['rbox'], S)
    fa, fm = features(ga), features(gm)
    r = max(1, round(0.02 * S))
    fa, fm = kept_lines(o, fa, fm, ca)
    a_share = near(fa, fm, r).sum() / max(1, fa.sum())
    m_share = near(fm, fa, r).sum() / max(1, fm.sum())
    score = round((a_share + m_share) / 2, 3)
    fails = []
    if score < o['bar']:
        fails.append(
            f"{o['view']}: the face's features match {score} of the art's (bar {o['bar']}): art kept {a_share:.2f}, model's own {m_share:.2f}"
        )
    if o[
        'side_marks'
    ]:
        pa = side_points(o['side_marks'][0], o['art'], o['box'], S)
        pm = side_points(o['side_marks'][1], o['render'], o['rbox'], S)
        pts = {}
        check_points(S, fails, o, pa, pm, pts)
        lay = np.zeros((S, S, 3), np.uint8)
        lay[fa & ~fm] = (230, 60, 60)
        lay[fm & ~fa] = (70, 110, 240)
        lay[fa & fm] = (255, 255, 255)
        res = {
            'view': o['view'],
            'score': score,
            'art_kept': round(float(a_share), 3),
            'model_own': round(float(m_share), 3),
            'bar': o['bar'],
            'eyes': [],
            'pupils': None,
            'mouth': None,
            'points': pts,
            'pass': not fails,
            'fails': fails,
        }
        return res, fails, (ca, cm, Image.fromarray(lay))
    if o['marks']:
        (ea, ma_), (em, mm_) = (
            marked(o['marks'][0], o['art'], o['box'], S),
            marked(o['marks'][1], o['render'], o['rbox'], S),
        )
    else:
        ea, em = eyes(fa), eyes(fm)
    eye_rows = []
    if len(ea) == 2 and len(em) < 2:
        fails.append(f'{o["view"]}: the art has two eyes; the model shows {len(em)}')
    pupils = check_eyes(S, ea, em, eye_rows, fails, o)
    ma, mm = (ma_, mm_) if o['marks'] else (mouth(fa), mouth(fm))
    mrow = None
    if ma and not mm:
        fails.append(f'{o["view"]}: the art has a mouth; the model shows none')
    elif ma and mm:
        w = float(mm[3] / ma[3])
        mrow = {'width': round(w, 2), 'moved': round(float(np.hypot(ma[1] - mm[1], ma[2] - mm[2]) / S), 3)}
        if abs(w - 1) > o['mouth_size']:
            fails.append(f"{o['view']}: the mouth is {w:.0%} of the art's width (within {o['mouth_size']:.0%})")
    lay = np.zeros((S, S, 3), np.uint8)
    lay[fa & ~fm] = (230, 60, 60)
    lay[fm & ~fa] = (70, 110, 240)
    lay[fa & fm] = (255, 255, 255)
    res = {
        'view': o['view'],
        'score': score,
        'art_kept': round(float(a_share), 3),
        'model_own': round(float(m_share), 3),
        'bar': o['bar'],
        'eyes': eye_rows,
        'pupils': pupils,
        'mouth': mrow,
        'pass': not fails,
        'fails': fails,
    }
    return res, fails, (ca, cm, Image.fromarray(lay))


def sheet(pics, path):
    """Art, model and overlay side by side at three times the crop size."""
    S = pics[0].size[0] * 3
    out = Image.new('RGB', (S * 3 + 40, S + 20), (20, 16, 40))
    for i, p in enumerate(pics):
        out.paste(p.resize((S, S), Image.LANCZOS), (10 + i * (S + 10), 10))
    out.save(path)


def main(argv):
    """Checks one view and writes its sheet and numbers; exits 1 on any FAIL."""
    o = args(argv)
    os.makedirs(o['out'], exist_ok=True)
    res, fails, pics = check(o)
    sheet(pics, os.path.join(o['out'], f'facelike-{o["view"]}.png'))
    json.dump(res, open(os.path.join(o['out'], f'facelike-{o["view"]}.json'), 'w'), indent=1)
    if o['json']:
        print(json.dumps(res))
    else:
        print(
            f'{o["view"]}: features {res["score"]} (bar {o["bar"]})'
            + ''.join(f'; {e["eye"]} eye moved {e["moved"]:.1%} size {e["size"]:.0%}' for e in res['eyes'])
            + (f'; mouth width {res["mouth"]["width"]:.0%}' if res['mouth'] else '')
            + (f'; eye spacing off {res["pupils"]["off"]:.1%}' if res['pupils'] else '')
            + ''.join(f'; {k} moved {v:.1%}' for k, v in res.get('points', {}).items())
        )
        for f in fails:
            print('FAIL ' + f)
        print('PASS' if not fails else 'FAIL: not shown to anyone until it passes and a person has looked (L1109)')
    return 0 if not fails else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
