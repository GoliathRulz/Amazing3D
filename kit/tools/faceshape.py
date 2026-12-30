"""tools/faceshape.py - THE FACE SHAPE CHECK (L1130): the face's own edges against the art's, row by row, brow to chin,
with the hair out of the way, because an outline score with the hair on cannot see a face (a human character's layover passed at 0.94 to 0.96
while the nose was too small, the forehead caved in from the side and the jaw too wide: the hair covered the forehead and
the jaw's sides, so the outline matched while the face under it did not).

    python3 tools/faceshape.py <art.png> <render.png> <out_dir> --view front|side --band x0,y0,x1,y1
        [--facing left|right] [--edge left|right --mid f] [--from f] [--align] [--skin r,g,b] [--tol 0.03] [--bad 0.15] [--json]
    python3 tools/faceshape.py --self-test

No bpy: it reads two pictures at the same scale and place (tools/layover.py renders do; render the model with its hair
left out, `--hide 'hair'`, so the hair cannot hood the face). --band is the face in the art as fractions of the picture
(left, top, right, bottom: brow line to chin, ear to ear in front, back of the jaw to the nose tip on the side). The
face is found by its skin colour (--skin, or the middle of the band's own colour in each picture) and measured on
every row of the band:
- front: the skin's width on the row (the jaw, the cheeks, the temples);
- side: the skin's front edge on the row (forehead, brow, nose, lips, chin: the profile), --facing says which way
  the face points in the picture.
--edge (front, L1140) measures each row's half width from the face's middle column (--mid, a fraction of the
picture's width; the band's middle if left out) to that side's skin edge only: the side the art does not cover with
hair. --from f reads only the rows from f of the band's height down (from the eyes, where hair covers the temples).
--align (side, L1141) slides the model's profile by the median gap to the art's first, so a head placed a few pixels
off on the canvas is read by its shape: a caved brow or a short nose is a third of the rows, not the median.
A row whose model measure is off the art's by more than --tol (3%) of the band's height is a bad row; more than --bad
(15%) bad rows fails, and the rows are named in thirds (upper: forehead and brow; middle: eyes to nose tip; lower:
mouth, jaw, chin) so the fix goes where the fault is. <out_dir>/faceshape-<view>.png draws the art's edge (cyan) and
the model's (red) over the art, side by side with the render; numbers in faceshape-<view>.json. Like L1109, a PASS here
is not a look: the person still looks at the close-ups.
"""

import sys
import os
import json
import numpy as np
from PIL import Image, ImageDraw


def flag(argv, name, default=None):
    """Returns the value given after a flag, or the default."""
    return argv[argv.index(name) + 1] if name in argv and argv.index(name) + 1 < len(argv) else default


def skin_mask(rgb, ref):
    """Marks the pixels whose colour is the skin's, by hue share and a floor on brightness."""
    s = rgb.sum(axis=2, keepdims=True) + 1e-6
    ch = rgb / s
    rs = np.array(ref, dtype=float)
    rc = rs / (rs.sum() + 1e-6)
    d = np.sqrt(((ch - rc) ** 2).sum(axis=2))
    br = rgb.mean(axis=2)
    return (d < 0.045) & (br > 0.30 * rs.mean()) & (br < 1.6 * rs.mean() + 40)


def band_ref(rgb, box):
    """The band's own skin colour: the median of a small patch at the cheek, below the eyes and off the nose."""
    x0, y0, x1, y1 = box
    h, w = y1 - y0, x1 - x0
    p = rgb[y0 + int(0.55 * h) : y0 + int(0.70 * h), x0 + int(0.25 * w) : x0 + int(0.40 * w)].reshape(-1, 3)
    return np.median(p, axis=0)


def measure(rgb, box, view, facing, ref, edge=None, mid=None):
    """Measures every row of the band: the skin's width (front) or its front edge (side), as pixels. With edge
    (front only, L1140) the row's measure is the half width from the face's middle column to that side's skin edge."""
    m = skin_mask(rgb, ref)
    x0, y0, x1, y1 = box
    out = []
    for y in range(y0, y1):
        xs = np.nonzero(m[y, x0:x1])[0]
        if len(xs) < 2:
            out.append(None)
            continue
        if view == 'front' and edge == 'left':
            out.append(float(mid - (x0 + xs[0])))
        elif view == 'front' and edge == 'right':
            out.append(float(x0 + xs[-1] - mid))
        elif view == 'front':
            out.append(float(xs[-1] - xs[0] + 1))
        else:
            out.append(float(x0 + (xs[0] if facing == 'left' else xs[-1])))
    return out


def add_row(hgt, i, rows, start, va, vr):
    if va is None or i < start * hgt:
        return
    off = (hgt if vr is None else abs(vr - va)) / hgt
    rows.append((i, va, vr, off))


def score_rows(a, align, bad, edge, hgt, r, start, tol, view):
    shift = 0.0
    if align and view == 'side':
        gaps = [
            vr - va for i, (va, vr) in enumerate(zip(a, r)) if va is not None and vr is not None and i >= start * hgt
        ]
        shift = float(np.median(gaps)) if gaps else 0.0
        r = [None if vr is None else vr - shift for vr in r]
    rows = []
    for i, (va, vr) in enumerate(zip(a, r)):
        add_row(hgt, i, rows, start, va, vr)
    if not rows:
        return {'pass': False, 'why': 'no skin found in the art band (give --skin r,g,b)'}, a, r
    badr = [x for x in rows if x[3] > tol]
    thirds = {'upper (forehead, brow)': 0, 'middle (eyes to nose tip)': 0, 'lower (mouth, jaw, chin)': 0}
    for i, _, _, _ in badr:
        thirds[list(thirds)[min(2, 3 * i // max(1, hgt))]] += 1
    share = len(badr) / len(rows)
    res = {
        'view': view,
        'rows': len(rows),
        'bad_rows': len(badr),
        'bad_share': round(share, 3),
        'tol': tol,
        'bar': bad,
        'by_third': thirds,
        'worst_off': round(max(x[3] for x in rows), 3),
        'pass': share <= bad,
    }
    if edge:
        res['edge'] = edge
        res['from'] = start
    if align and view == 'side':
        res['aligned_by_px'] = round(shift, 1)
    if view == 'front':
        wid = [(x[2] or 0) / x[1] for x in rows if x[1]]
        res['width_ratio_mean'] = round(float(np.mean(wid)), 3)
    return res, a, r


def compare(art, ren, box, view, facing, skin, tol, bad, edge=None, mid=None, start=0.0, align=False):
    """Compares the model's rows with the art's and returns the verdict with the bad rows by third."""
    ra = skin or band_ref(art, box)
    rr = skin or band_ref(ren, box)
    mid = mid if mid is not None else (box[0] + box[2]) / 2
    a = measure(art, box, view, facing, ra, edge, mid)
    r = measure(ren, box, view, facing, rr, edge, mid)
    hgt = box[3] - box[1]
    return score_rows(a, align, bad, edge, hgt, r, start, tol, view)


def sheet(art_img, ren_img, box, a, r, view, facing, out):
    """Draws the art's edge (cyan) and the model's (red) over the art, beside the render."""
    W, H = art_img.size
    s = Image.new('RGB', (2 * W, H), 'white')
    s.paste(art_img, (0, 0))
    s.paste(ren_img, (W, 0))
    d = ImageDraw.Draw(s)
    cx = (box[0] + box[2]) / 2
    for i, (va, vr) in enumerate(zip(a, r)):
        y = box[1] + i
        for v, c in ((va, (0, 220, 255)), (vr, (255, 40, 40))):
            if v is None:
                continue
            if view == 'front':
                d.point([(cx - v / 2, y), (cx + v / 2, y)], fill=c)
            else:
                d.point([(v, y)], fill=c)
    d.rectangle(box, outline=(255, 200, 0))
    s.save(out)


def drawn_faces():
    def face(jaw=1.0):
        im = np.full((200, 200, 3), 30, np.uint8)
        for y in range(40, 180):
            t = (y - 40) / 140
            hw = 40 * (1 - 0.35 * t) * (jaw if t > 0.66 else 1)
            im[y, int(100 - hw) : int(100 + hw)] = (220, 170, 140)
        return im.astype(float)

    def side(brow=0, nose=0):
        im = np.full((200, 200, 3), 30, np.uint8)
        for y in range(40, 180):
            t = (y - 40) / 140
            fx = 150 + (brow if t < 0.33 else 0) + (nose if 0.4 < t < 0.6 else 0) - int(10 * t)
            im[y, 60:fx] = (220, 170, 140)
        return im.astype(float)

    return face, side


def self_test():
    """Builds synthetic faces and checks that a match passes and a wide jaw and a caved forehead fail."""

    face, side = drawn_faces()

    box = (50, 40, 150, 180)
    ok = compare(face(), face(), box, 'front', 'right', None, 0.03, 0.15)[0]
    wide = compare(face(), face(jaw=1.25), box, 'front', 'right', None, 0.03, 0.15)[0]
    sbox = (55, 40, 195, 180)
    same_s = compare(side(), side(), sbox, 'side', 'right', None, 0.03, 0.15)[0]
    caved = compare(side(), side(brow=-12), sbox, 'side', 'right', None, 0.03, 0.15)[0]
    short = compare(side(nose=12), side(), sbox, 'side', 'right', None, 0.03, 0.15)[0]
    if not (not short['pass'] and short['by_third']['middle (eyes to nose tip)'] > 0):
        raise AssertionError(short)
    if not (ok['pass'] and same_s['pass']):
        raise AssertionError((ok, same_s))
    if not (not wide['pass'] and wide['by_third']['lower (mouth, jaw, chin)'] > 0):
        raise AssertionError(wide)
    if not (not caved['pass'] and caved['by_third']['upper (forehead, brow)'] > 0):
        raise AssertionError(caved)
    lone = face()
    lone[40:120, 40:70] = (150, 120, 200)
    one = compare(lone, face(), box, 'front', 'right', None, 0.03, 0.15, 'right', 100, 0.0)[0]
    one_wide = compare(face(), face(jaw=1.25), box, 'front', 'right', None, 0.03, 0.15, 'right', 100, 0.5)[0]
    if not (one['pass'] and not one_wide['pass']):
        raise AssertionError((one, one_wide))
    moved = np.roll(side(), 6, axis=1)
    m_off = compare(side(), moved, sbox, 'side', 'right', None, 0.03, 0.15)[0]
    m_al = compare(side(), moved, sbox, 'side', 'right', None, 0.03, 0.15, align=True)[0]
    c_al = compare(side(), side(brow=-12), sbox, 'side', 'right', None, 0.03, 0.15, align=True)[0]
    s_al = compare(side(nose=12), side(), sbox, 'side', 'right', None, 0.03, 0.15, align=True)[0]
    if not (not m_off['pass'] and m_al['pass'] and not c_al['pass'] and not s_al['pass']):
        raise AssertionError((m_off, m_al, c_al, s_al))
    print(
        'faceshape self-test: ok (match passes; wide jaw, caved forehead and short nose fail; --edge reads one side; --align reads a moved profile by its shape)'
    )


def main(argv):
    """Runs the check on two pictures and writes the sheet and the numbers."""
    if '--self-test' in argv:
        self_test()
        return 0
    pos = [
        x
        for i, x in enumerate(argv)
        if not x.startswith('--') and (i == 0 or not argv[i - 1].startswith('--') or argv[i - 1] == '--json')
    ]
    if len(pos) < 3 or not flag(argv, '--band'):
        print(__doc__.split('\n\n')[1])
        return 2
    art_img = Image.open(pos[0]).convert('RGB')
    ren_img = Image.open(pos[1]).convert('RGB').resize(art_img.size)
    W, H = art_img.size
    f = [float(v) for v in flag(argv, '--band').split(',')]
    box = (int(f[0] * W), int(f[1] * H), int(f[2] * W), int(f[3] * H))
    view = flag(argv, '--view', 'front')
    facing = flag(argv, '--facing', 'right')
    skin = [float(v) for v in flag(argv, '--skin').split(',')] if flag(argv, '--skin') else None
    edge = flag(argv, '--edge')
    mid = float(flag(argv, '--mid')) * W if flag(argv, '--mid') else None
    A_, R_ = np.asarray(art_img, float), np.asarray(ren_img, float)
    res, a, r = compare(
        A_,
        R_,
        box,
        view,
        facing,
        skin,
        float(flag(argv, '--tol', 0.03)),
        float(flag(argv, '--bad', 0.15)),
        edge,
        mid,
        float(flag(argv, '--from', 0.0)),
        '--align' in argv,
    )
    os.makedirs(pos[2], exist_ok=True)
    sheet(art_img, ren_img, box, a, r, view, facing, os.path.join(pos[2], 'faceshape-%s.png' % view))
    json.dump(res, open(os.path.join(pos[2], 'faceshape-%s.json' % view), 'w'), indent=1)
    if '--json' in argv:
        print(json.dumps(res))
    if res.get('pass'):
        print('faceshape: %s PASS (%d of %d rows off)' % (view, res['bad_rows'], res['rows']))
        return 0
    print(
        'faceshape: %s FAIL %s'
        % (
            view,
            res.get('why')
            or '%d of %d rows off by more than %d%% of the face height: %s'
            % (
                res['bad_rows'],
                res['rows'],
                round(100 * res['tol']),
                ', '.join('%s %d' % kv for kv in res['by_third'].items() if kv[1]),
            ),
        )
    )
    return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
