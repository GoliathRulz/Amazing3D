"""tools/hairspot.py - checks a painted face for stray hair (L1310): thin, long marks darker or redder than the skin
round them, or broad paint far from the skin's own colour (a lock, a hair cap), anywhere on the painted skin outside
the brows, eyes and mouth (and, for strands, the ears, whose folds are thin dark lines). The owner's ask: no hair paint on the skin.

    python3 tools/hairspot.py <fit.json> <face.png> <out.jpg> --data <MakeHuman data folder> [--beard]

fit.json is tools/facefit.py's answer (its face points place the brows, eyes and mouth on the UV map); face.png is
tools/facebake.py's paint (RGBA). The kept features are the brow, eye and mouth rings grown out (a brow's tail runs
past its points) and softened. --beard (L1315) keeps the lower face too, for art whose face wears a beard: its paint
there is the beard, not stray hair (tools/facemake.py passes it when the art's hair mask covers the lower face).
Flow: the skin is the paint's solid area, off its own soft edge and the kept features; a mark is darker (6 to 1.2
pixel blurs, more than 7 levels) or redder (more than 0.035) than the skin round it; a mark longer than 45 texels (at
4096) and over five times as long as wide fails, and so does more than 0.4% of the skin far from its median colour,
counted in patches of PATCH_MIN texels or more.
Writes out.jpg (the paint, far texels green, each failing mark boxed) and prints PASS or FAIL. Exit 0 on a pass, 3
on a fail, 1 when a file is missing.

Works with: tools/facebake.py (makes the paint), tools/facefit.py (the face points), rig/mhbody.py (not needed: the
UV map is read from the data folder's base mesh).
"""

import json
import os
import sys

import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import find_objects, gaussian_filter, label, maximum_filter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from facebake import SOCKET

KEEP_RINGS = (
    [70, 63, 105, 66, 107, 55, 65, 52, 53, 46],
    [300, 293, 334, 296, 336, 285, 295, 282, 283, 276],
    [33, 160, 158, 133, 153, 144, 163, 7],
    [263, 387, 385, 362, 380, 373, 390, 249],
    [61, 40, 37, 0, 267, 270, 291, 321, 314, 17, 84, 91],
)
BEARD_RING = [234, 93, 132, 58, 172, 136, 150, 149, 176, 148, 152, 377, 400, 378, 379, 365, 397, 288, 361, 323, 454]
BEARD_RING += [352, 280, 164, 50, 123]
BEARD_GROW = 1.25
NOSTRILS = [48, 115, 220, 45, 4, 275, 440, 344, 278, 294, 327, 326, 2, 97, 98, 64]
NOSE_GROW, NOSE_REACH = 1.15, 0.12
SMILE_LINES = ([203, 206, 216, 212], [423, 426, 436, 432])
FOLD_WIDTH = 0.2
FAR_SHARE = 0.004
PATCH_MIN = 30
EAR_SIDE = 0.95
EAR_GROW = 33


def uv_of(data):
    """Each skin vertex's first UV point, and the UV points, from the base mesh; with them its vertices and the body's
    faces (vertex and UV point pairs)."""
    T, first, g, V, F = [], {}, None, [], []
    with open(os.path.join(data, '3dobjs', 'base.obj'), encoding='utf-8') as f:
        for ln in f:
            if ln.startswith('v '):
                V.append([float(x) for x in ln.split()[1:4]])
            elif ln.startswith('vt '):
                T.append([float(x) for x in ln.split()[1:3]])
            elif ln.startswith('g '):
                g = ln.split()[1]
            elif ln.startswith('f ') and g == 'body':
                F.append([tuple(int(q) - 1 for q in w.split('/')[:2]) for w in ln.split()[1:]])
                for v, t in F[-1]:
                    first.setdefault(v, t)
    return first, np.array(T), np.array(V), F


def ear_mask(idx, T, V, F, N):
    """The ears on the UV map, grown out (L1344): the base mesh's vertices beside and behind the face's side points
    (MediaPipe's 234 and 454), at their height. An ear's fold is a thin dark line in any lit paint, never a strand."""
    a, b = V[int(idx[234])], V[int(idx[454])]
    side, back = EAR_SIDE * min(abs(a[0]), abs(b[0])), max(a[2], b[2])
    ear = (np.abs(V[:, 0]) > side) & (V[:, 2] < back + 0.05) & (V[:, 2] > back - 0.75)
    ear &= (V[:, 1] > a[1] - 0.35) & (V[:, 1] < a[1] + 0.45)
    m = Image.new('L', (N, N), 0)
    d = ImageDraw.Draw(m)
    for f in F:
        if all(ear[v] for v, _ in f):
            d.polygon([(T[t][0] * N, (1 - T[t][1]) * N) for _, t in f], fill=255)
    return gaussian_filter((np.asarray(m) > 0).astype(np.float32), EAR_GROW * N / 4096.0) > 0.03


def nose_and_folds(idx, first, T, N):
    """The nostrils and the smile lines on the UV map (L1501): the nostrils' ring grown NOSE_GROW from its middle and
    then by NOSE_REACH of the mouth's width, kept out of both tests (their shadows read far from the skin's colour);
    each smile line a band FOLD_WIDTH of the mouth's width wide, kept out of the strand test only (a crease from the
    nose's wing to the mouth's corner is a long dark line on any face that has one)."""

    def uv(i):
        """A face point's place on the UV map."""
        t = T[first[int(idx[i])]]
        return t[0] * N, (1 - t[1]) * N

    mw = float(np.hypot(*np.subtract(uv(61), uv(291))))
    nose, folds = Image.new('L', (N, N), 0), Image.new('L', (N, N), 0)
    P = np.array([uv(i) for i in NOSTRILS])
    c = P.mean(0)
    ImageDraw.Draw(nose).polygon([tuple(c + (p - c) * NOSE_GROW) for p in P], fill=255)
    for line in SMILE_LINES:
        ImageDraw.Draw(folds).line([uv(i) for i in line], fill=255, width=max(1, round(FOLD_WIDTH * mw)))
    r = max(1, round(NOSE_REACH * mw))
    return maximum_filter(np.asarray(nose) > 0, size=2 * r + 1), np.asarray(folds) > 0


def keep_mask(idx, first, T, N, beard=False):
    """The brows, eyes and mouth on the UV map, grown out and softened; with beard, the lower face too."""
    keep = Image.new('L', (N, N), 0)
    d = ImageDraw.Draw(keep)
    if beard:
        P = np.array([(T[first[int(idx[i])]][0] * N, (1 - T[first[int(idx[i])]][1]) * N) for i in BEARD_RING])
        c = P.mean(0)
        d.polygon([tuple(c + (p - c) * BEARD_GROW) for p in P], fill=255)
    for k, grp in enumerate(KEEP_RINGS):
        P = np.array([(T[first[int(idx[i])]][0] * N, (1 - T[first[int(idx[i])]][1]) * N) for i in grp])
        c = P.mean(0)
        d.polygon([tuple(c + (p - c) * (1.9 if k < 2 else 1.5)) for p in P], fill=255)
    return gaussian_filter((np.asarray(keep) > 0).astype(np.float32), 22 * N / 4096.0) > 0.03


def check(fitj, texp, outp, data, beard=False):
    """Finds the stray marks and the far paint; writes the picture and returns True on a pass."""
    idx = np.array(json.load(open(fitj))['idx'])
    tex = np.asarray(Image.open(texp).convert('RGBA')).astype(np.float32)
    N = tex.shape[0]
    s = N / 4096.0
    first, T, V, F = uv_of(data)
    nose, folds = nose_and_folds(idx, first, T, N)
    keep = keep_mask(idx, first, T, N, beard) | nose
    ears = ear_mask(idx, T, V, F, N) | folds
    a, rgb = tex[..., 3] / 255, tex[..., :3]
    a = np.where((np.abs(rgb - SOCKET) < 1).all(-1), 0, a)
    L, red = rgb.mean(-1), (rgb[..., 0] - rgb[..., 1]) / np.maximum(rgb[..., 0], 1)
    skin = (gaussian_filter((a > 0.5).astype(np.float32), 8 * s) > 0.98) & ~keep
    dark = (gaussian_filter(L, 6 * s) - gaussian_filter(L, 1.2 * s)) > 7
    redder = (gaussian_filter(red, 1.2 * s) - gaussian_filter(red, 6 * s)) > 0.035
    lab, _ = label((dark | redder) & skin & ~ears)
    bad = []
    for k, sl in enumerate(find_objects(lab), 1):
        if sl is None:
            continue
        ys, xs = np.nonzero(lab[sl] == k)
        if len(ys) < 30 * s * s:
            continue
        ev = np.sort(np.linalg.eigvalsh(np.cov(np.stack([xs, ys]))))[::-1]
        length, width = 4 * np.sqrt(max(ev[0], 0)), 4 * np.sqrt(max(ev[1], 1e-6))
        if length > 45 * s and length / width > 5:
            bad.append((sl[1].start, sl[0].start, sl[1].stop, sl[0].stop))
    SK = np.median(rgb[(a > 0.9) & ~keep], 0)
    far = (np.abs(rgb - SK).sum(-1) > 110) & (a > 0.5) & ~keep
    flab, _ = label(far)
    fsz = np.bincount(flab.ravel())
    fsz[0] = 0
    far = (fsz >= PATCH_MIN * s * s)[flab]
    fr = far.sum() / max(1, ((a > 0.5) & ~keep).sum())
    if fr > FAR_SHARE:
        print(
            'hairspot: %.1f%% of the painted skin is far from its own colour (most %.1f%%)'
            % (100 * fr, 100 * FAR_SHARE)
        )
    v = Image.fromarray(np.where(far[..., None], [0, 255, 0], rgb).clip(0, 255).astype(np.uint8))
    dv = ImageDraw.Draw(v)
    for x0, y0, x1, y1 in bad:
        dv.rectangle([x0 - 6, y0 - 6, x1 + 6, y1 + 6], outline=(0, 255, 0), width=4)
    ys, xs = np.nonzero(a > 0.1)
    v.crop((xs.min(), ys.min(), xs.max(), ys.max())).save(outp, quality=85)
    ok = not bad and fr <= FAR_SHARE
    print(
        'hairspot: %s: %d strand-like marks on the skin %s'
        % (os.path.basename(texp), len(bad), 'PASS' if ok else 'FAIL')
    )
    return ok


def main(argv):
    """Reads the arguments and runs the check."""
    pos = [x for i, x in enumerate(argv) if not x.startswith('--') and (i == 0 or argv[i - 1] != '--data')]
    if len(pos) != 3 or '--data' not in argv:
        print('usage: hairspot.py <fit.json> <face.png> <out.jpg> --data <MakeHuman data folder>')
        return 1
    data = argv[argv.index('--data') + 1]
    for f in (pos[0], pos[1], os.path.join(data, '3dobjs', 'base.obj')):
        if not os.path.exists(f):
            print('hairspot: no file %s' % f)
            return 1
    return 0 if check(pos[0], pos[1], pos[2], data, '--beard' in argv) else 3


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
