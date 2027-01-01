"""tools/frontcheck.py - a built face's front likeness against its art (L1313): the art and a front render of the model
cut to the same square, placed and scaled by the irises, then measured by tools/facelike.py with the face points, the
skin only, and the art's hair left out.

    python3 tools/frontcheck.py <art.png> <art_marks.json> <render.png> <render_marks.json> <out_dir>
        [--hairseg seg.npz] [--despill] [--bar 0.8]

art_marks.json and render_marks.json are tools/mpmarks.py's 478 points on each picture; seg.npz is tools/hairseg.py's
masks of the art (its "hair" is left out of the score). --despill takes a green ground's spill off the art's skin
before the score (a green-screen sheet leaves the face's edge green). The render is a front view of the built head
(rig/tunerender.py with yaw 0 renders one with the tuned dials).
Flow: each picture is scaled so its iris centres (points 468 and 473) lie IRIS_SPAN of SIZE apart, and cut to a SIZE
square with the irises' middle at the middle across and EYE_ROW down; the points move with it. The box for the score is
the art's face oval from just above the brows to the chin. Writes out_dir/art.png, render.png, hair.png, the moved
points (art.json, render.json) and facelike's own files under out_dir/facelike; prints facelike's lines and exits
with its code (0 pass, 1 fail). Exit 2 when a file is missing or a picture has no iris points.

Works with: tools/mpmarks.py (the points), tools/hairseg.py (the hair), tools/facelike.py (the score),
rig/tunerender.py (the render).
"""

import json
import os
import subprocess
import sys

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter

SIZE = 600
CORNER_SPAN, EYE_ROW = 0.36, 0.40
OVAL = [10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288, 397, 365, 379, 378, 400, 377, 152, 148, 176, 149]
OVAL += [150, 136, 172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109]
BROWS, CHIN = (105, 334), 152
HAIR_CUT, HAIR_SOFT = 0.25, 3
EYES = ((33, 133, 468), (263, 362, 473))
PARTS = {
    'outline': OVAL,
    'nose': [1, 2, 4, 5, 6, 48, 64, 94, 98, 168, 195, 197, 278, 294, 327, 331, 102],
    'mouth': [0, 13, 14, 17, 37, 39, 40, 61, 78, 81, 84, 87, 91, 146, 181, 185, 267, 269, 270, 291, 308, 311, 314, 317],
    'eyes': [7, 33, 133, 144, 145, 153, 154, 155, 157, 158, 159, 160, 161, 163, 173, 246, 249, 263, 362, 373, 374, 380],
    'brows': [46, 52, 53, 55, 63, 65, 66, 70, 105, 107, 276, 282, 283, 285, 293, 295, 296, 300, 334, 336],
}
OPENING = 'eye opening'
LIPS = {
    'upper lip': ((37, 82), (0, 13), (267, 312)),
    'lower lip': ((84, 87), (17, 14), (314, 317)),
    'mouth width': ((61, 291),),
    OPENING: ((159, 145), (386, 374)),
    'chin width': ((176, 400), (148, 377)),
    'jaw width': ((172, 397),),
    'chin height': ((17, 152),),
    'nose width': ((48, 278), (64, 294)),
}
JAW_LINE = ((172, 397), (136, 365), (150, 379), (149, 378))
BROW_ENDS = (((107, 55), (70, 46), 133), ((336, 285), (300, 276), 362))
BROW_TILT_DEV = 4.0
LIP_DEV = 0.10
PART_DEV = 0.02
GAZE_DEV = 0.05
SKIN_DE = 6.0
LASH_LINE = (157, 158, 159, 160, 161, 384, 385, 386, 387, 388)
CHEEKS = (50, 280, 101, 330)


def place(marks):
    """The scale and the top left corner that put a picture's outer eye corners where the square wants them, and its
    points. The corners, not the irises: eyes turned in or out would move the irises and scale the whole face wrong."""
    P = np.array(json.load(open(marks))['pts'], dtype=float)
    if len(P) < 474:
        return None
    a, b = P[33, :2], P[263, :2]
    s = SIZE * CORNER_SPAN / max(np.linalg.norm(b - a), 1e-6)
    m = (a + b) / 2
    return s, (m[0] * s - SIZE / 2, m[1] * s - SIZE * EYE_ROW), P


def cut(im, s, corner, resample=Image.LANCZOS):
    """The picture scaled by s and cut to the square at the corner."""
    im = im.resize((max(1, int(im.size[0] * s)), max(1, int(im.size[1] * s))), resample)
    x0, y0 = int(corner[0]), int(corner[1])
    return im.crop((x0, y0, x0 + SIZE, y0 + SIZE))


def moved(P, s, corner):
    """The points in the square's pixels."""
    Q = P.copy()
    Q[:, 0] = P[:, 0] * s - int(corner[0])
    Q[:, 1] = P[:, 1] * s - int(corner[1])
    Q[:, 2:] = P[:, 2:] * s
    return Q


def despill(im):
    """Takes a green ground's spill off a picture: green held to no more than red and blue suggest for skin."""
    a = np.asarray(im.convert('RGB')).astype(np.float32)
    R, G, B = a[..., 0], a[..., 1], a[..., 2]
    a[..., 1] = np.minimum(G, np.maximum(B + 0.45 * (R - B) + 6, np.minimum(R, B)))
    return Image.fromarray(a.clip(0, 255).astype(np.uint8))


def gaze(P):
    """Each iris's place across its own eye: 0 at the outer corner, 1 at the inner."""
    return [float((P[i, 0] - P[o, 0]) / (P[n, 0] - P[o, 0])) for o, n, i in EYES]


def rise(P):
    """Each iris's height in its own eye: its centre below the middle of its corners, a share of the eye's width."""
    return [float((P[i, 1] - (P[o, 1] + P[n, 1]) / 2) / np.hypot(*(P[n, :2] - P[o, :2]))) for o, n, i in EYES]


def lab(rgb):
    """sRGB 0..255 to CIE Lab (D65)."""
    c = np.asarray(rgb, float) / 255
    c = np.where(c > 0.04045, ((c + 0.055) / 1.055) ** 2.4, c / 12.92)
    xyz = c @ np.array([[0.4124, 0.2126, 0.0193], [0.3576, 0.7152, 0.1192], [0.1805, 0.0722, 0.9505]])
    xyz /= (0.95047, 1.0, 1.08883)
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.array([116 * f[1] - 16, 500 * (f[0] - f[1]), 200 * (f[1] - f[2])])


def cheeks(im, Q):
    """The cheeks' mean sRGB colour (0..255), read in a small square round each cheek point."""
    a = np.asarray(im.convert('RGB'), float)
    r = 6
    px = [a[int(Q[k, 1]) - r : int(Q[k, 1]) + r, int(Q[k, 0]) - r : int(Q[k, 0]) + r].reshape(-1, 3) for k in CHEEKS]
    return np.concatenate(px).mean(0)


def lash_dark(im, Q):
    """How dark the upper lash line is against the cheeks: 1 less the line's mean light over the cheeks' (0 none)."""
    a = np.asarray(im.convert('L'), float)
    r = 3
    line = [a[int(Q[k, 1]) - 2 * r : int(Q[k, 1]), int(Q[k, 0]) - r : int(Q[k, 0]) + r].ravel() for k in LASH_LINE]
    return float(1 - np.concatenate(line).mean() / max(cheeks(im, Q).mean(), 1.0))


def skin(im, Q):
    """The cheeks' mean colour in Lab."""
    return lab(cheeks(im, Q))


def lip_sizes(Q):
    """Each lip measure's mean length, over the face's height from the eye line's middle to the chin's foot."""
    h = np.linalg.norm((Q[33, :2] + Q[263, :2]) / 2 - Q[CHIN, :2])
    return {k: float(np.mean([np.linalg.norm(Q[a, :2] - Q[b, :2]) for a, b in pairs])) / h for k, pairs in LIPS.items()}


def lips(QA, QR):
    """The upper lip's height, the lower lip's, the mouth's width (L1371), the eyes' opening (L1372) and the chin's
    and jaw's sizes (L1377), and the jaw's line (L1387), each scored against the art's on its own."""
    a, r = lip_sizes(QA), lip_sizes(QR)
    out = {k: 1 - 0.1 * abs(r[k] - a[k]) / max(a[k], 1e-6) / LIP_DEV for k in LIPS}
    each = [1 - 0.1 * abs(x - y) / max(y, 1e-6) / LIP_DEV for x, y in zip(eye_sizes(QR), eye_sizes(QA))]
    out[OPENING] = min(each)
    err = np.mean([abs(x - y) / max(y, 1e-6) for x, y in zip(jaw_line(QR), jaw_line(QA))])
    out['jaw line'] = 1 - 0.1 * float(err) / LIP_DEV
    return out


def eye_sizes(Q):
    """Each eye's opening, lid to lid at its middle, over the face's height from the eye line's middle to the chin."""
    h = np.linalg.norm((Q[33, :2] + Q[263, :2]) / 2 - Q[CHIN, :2])
    return [float(np.linalg.norm(Q[a, :2] - Q[b, :2])) / h for a, b in LIPS[OPENING]]


def jaw_line(Q):
    """The jaw's width at each of JAW_LINE's heights, over the face's height from the eye line's middle to the chin."""
    h = np.linalg.norm((Q[33, :2] + Q[263, :2]) / 2 - Q[CHIN, :2])
    return [float(np.linalg.norm(Q[a, :2] - Q[b, :2])) / h for a, b in JAW_LINE]


def brow_shape(Q):
    """Each brow's slope in degrees (its outer end above its inner end is positive) and its inner end's height above
    its eye's inner corner, over the face's height from the eye line's middle to the chin."""
    h = np.linalg.norm((Q[33, :2] + Q[263, :2]) / 2 - Q[CHIN, :2])
    tilt, rise = [], []
    for inner, outer, corner in BROW_ENDS:
        a, b = Q[list(inner), :2].mean(0), Q[list(outer), :2].mean(0)
        tilt.append(float(np.degrees(np.arctan2(a[1] - b[1], abs(b[0] - a[0])))))
        rise.append(float(Q[corner, 1] - a[1]) / h)
    return tilt, rise


def brows(QA, QR):
    """The brows' slope and their inner ends' height (L1449), each scored against the art's on its own."""
    (ta, ra), (tr, rr) = brow_shape(QA), brow_shape(QR)
    tilt = max(abs(x - y) for x, y in zip(tr, ta))
    rise = max(abs(x - y) / max(abs(y), 1e-6) for x, y in zip(rr, ra))
    return {'brow slope': 1 - 0.1 * tilt / BROW_TILT_DEV, 'brow height': 1 - 0.1 * rise / LIP_DEV}


def parts(QA, QR, ai, ri):
    """Each part's own score, 1 for a perfect match and 0.90 at its limit: the points of each part, the gaze, the
    skin's colour. Shown one by one, never averaged, so a good mouth cannot hide a bad eye."""
    width = QA[OVAL, 0].max() - QA[OVAL, 0].min()
    out = {}
    for name, ids in PARTS.items():
        d = np.linalg.norm(QA[ids, :2] - QR[ids, :2], axis=1).mean() / width
        out[name] = 1 - 0.1 * d / PART_DEV
    out.update(lips(QA, QR))
    out.update(brows(QA, QR))
    g = max(abs(x - y) for x, y in zip(gaze(QA) + rise(QA), gaze(QR) + rise(QR)))
    out['gaze'] = 1 - 0.1 * g / GAZE_DEV
    out['skin colour'] = 1 - 0.1 * float(np.linalg.norm((skin(ai, QA) - skin(ri, QR)) * (0.5, 1, 1))) / SKIN_DE
    return {k: round(max(0.0, float(v)), 3) for k, v in out.items()}


def score_front(A, R, argv, art, out, ren, seg):
    if not A or not R:
        print('frontcheck: a marks file has no iris points (468, 473)')
        return 2
    os.makedirs(out, exist_ok=True)
    ai = cut(Image.open(art).convert('RGB'), A[0], A[1])
    if '--despill' in argv:
        ai = despill(ai)
    ai.save(os.path.join(out, 'art.png'))
    ri = cut(Image.open(ren).convert('RGB'), R[0], R[1])
    ri.save(os.path.join(out, 'render.png'))
    QA, QR = moved(A[2], A[0], A[1]), moved(R[2], R[0], R[1])
    for name, Q in (('art', QA), ('render', QR)):
        with open(os.path.join(out, name + '.json'), 'w', encoding='utf-8') as fo:
            json.dump({'pts': Q.tolist()}, fo)
    cmd = [sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'facelike.py')]
    cmd += [os.path.join(out, 'art.png'), os.path.join(out, 'render.png'), os.path.join(out, 'facelike')]
    if seg:
        h = np.squeeze(np.load(seg)['hair'])
        m = gaussian_filter((h > HAIR_CUT).astype(np.float32), HAIR_SOFT) > 0.05
        cut(Image.fromarray((m * 255).astype(np.uint8)), A[0], A[1], Image.NEAREST).save(os.path.join(out, 'hair.png'))
        cmd += ['--ignore', os.path.join(out, 'hair.png')]
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from fitlevel import bar as level_bar

    level = argv[argv.index('--level') + 1] if '--level' in argv else 'realistic'
    bar = argv[argv.index('--bar') + 1] if '--bar' in argv else '%.2f' % level_bar(level)
    y0 = min(QA[BROWS[0], 1], QA[BROWS[1], 1]) - 10
    box = (QA[OVAL, 0].min() / SIZE, y0 / SIZE, QA[OVAL, 0].max() / SIZE, QA[CHIN, 1] / SIZE)
    cmd += [
        '--box',
        '%.3f,%.3f,%.3f,%.3f' % box,
        '--skin-only',
        '--bar',
        bar,
    ]
    cmd += ['--marks', os.path.join(out, 'art.json') + ',' + os.path.join(out, 'render.json')]
    p = subprocess.run(cmd, capture_output=True, text=True, check=False)
    print((p.stdout + p.stderr).strip())
    sc = parts(QA, QR, ai, ri)
    import eyecolour

    ea, em = eyecolour.read(ai, QA), eyecolour.read(ri, QR)
    sc['iris colour'] = eyecolour.score(ea['side'], em['side'])
    if 'white' in ea and 'white' in em:
        sc['eye white colour'] = eyecolour.score(ea['white'], em['white'])
    import browreach

    la = browreach.read(ai, QA)
    lm = browreach.read(ri, QR, [[p[0] for p in s['line']] for s in la])
    ba, bm = [s['ends'] for s in la], [s['ends'] for s in lm]
    sc['brow length'] = round(max(0.0, min(1 - 0.1 * abs(m[1] - a[1]) / (LIP_DEV * a[1]) for a, m in zip(ba, bm))), 3)
    sc['brow place'] = browreach.place_score(la, lm)
    sc['brow wave'] = browreach.wave_score(la, lm)
    sc['brow worst place'] = browreach.worst_place(la, lm)
    rj = os.path.join(out, 'facelike', 'facelike-front.json')
    feat = json.load(open(rj))['score'] if os.path.exists(rj) else 0.0
    tones = {'skin_art': cheeks(ai, QA).round(2).tolist(), 'skin_model': cheeks(ri, QR).round(2).tolist()}
    tones.update(lash_art=round(lash_dark(ai, QA), 4), lash_model=round(lash_dark(ri, QR), 4))
    tones.update(eye_art=ea, eye_model=em, brow_reach_art=ba, brow_reach_model=bm, brow_line_art=la, brow_line_model=lm)
    import eyecheck

    for who, im, Q in (('art', ai, QA), ('model', ri, QR)):
        seen = [eyecheck.read(im, Q[:, :2], e) for e in ('right', 'left')]
        tones['pupil_' + who] = [r[eyecheck.LEVEL] for r in seen]
        tones['pupil_size_' + who] = [r['pupil'] for r in seen]
    with open(os.path.join(out, 'parts.json'), 'w', encoding='utf-8') as fo:
        json.dump(
            {
                'features': feat,
                **sc,
                'bar': float(bar),
                'scores': ['features', *sc],
                'gaze_art': gaze(QA),
                'gaze_model': gaze(QR),
                'rise_art': rise(QA),
                'rise_model': rise(QR),
                **tones,
            },
            fo,
            indent=1,
        )
    low = [k for k, v in sc.items() if v < float(bar)]
    for k, v in sc.items():
        print('%s %s %.3f (bar %s)' % ('FAIL' if v < float(bar) else 'PASS', k, v, bar))
    return 1 if low else p.returncode


def main(argv):
    """Reads the arguments, cuts both faces to the square and runs the score."""
    pos = [
        x
        for i, x in enumerate(argv)
        if not x.startswith('--') and (i == 0 or argv[i - 1] not in ('--hairseg', '--bar', '--level'))
    ]
    if len(pos) != 5:
        print(
            'usage: frontcheck.py <art.png> <art_marks.json> <render.png> <render_marks.json> <out_dir> '
            '[--hairseg seg.npz] [--despill] [--bar 0.95 | --level lite|normal|realistic]'
        )
        return 2
    art, artj, ren, renj, out = pos
    seg = argv[argv.index('--hairseg') + 1] if '--hairseg' in argv else None
    for f in [art, artj, ren, renj] + ([seg] if seg else []):
        if not os.path.exists(f):
            print('frontcheck: no file %s' % f)
            return 2
    A, R = place(artj), place(renj)
    return score_front(A, R, argv, art, out, ren, seg)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
