"""Clears the art's painted eyes out of the paint pictures before paint runs, and checks none is left (L1190).

Every character with built eyes is painted from the art views, and every view paints its own eyes: the white, the
iris, the lashes and the lid shadow. Erasing only under the built eye pulls the ring round it in, lashes and brows
included, and leaves blotches; a side view paints its eye on the side of the head behind the built one. This tool
fills each art eye in the fitted pictures (fit/of/front.png, side.png) with the skin round it.

  python tools/eyefill.py <fit/of> <creature.json> [--views front,side] [--at view:eye=u,v,rx,ry ...] [--ellipse]
      [--grow 1.0] [--tol 45] [--skin-tol 30] [--search 2.5] [--dilate 3] [--feather 5] [--eye-tol 0.01] [--face-tol 0.01]
  python tools/eyefill.py <fit/of> <creature.json> --check

Flow: each eye shape (`shapes` named eye*) is projected into each view with fit/of/proj.json (the side picture holds
only the +x eye). `--at view:eyeN=u,v,rx,ry` marks the art eye by hand (pixels of that picture): the most reliable way,
and the one to use when glasses, a monocle or a dark mask sit over the eye. With no mark, the art eye is found: the
iris blob of the shape's iris colour nearest the projection sets the centre, then the most eye-like piece standing out
of the local skin near it (white, iris, pupil, lashes, lid line; the local skin is a median over five eye radii) is
taken with the lash wings and lid lines beside it. `--ellipse` fills the marked or projected ellipse instead. The fill
is the ring round the area, only the ring pixels near its median colour (no lashes or brows), spread in, blurred and
feathered at the edge. With `--at` marks the tool also measures how far each built eye sits from the art eye it marks
and warns past `--eye-tol` metres: built eyes go where the art draws them. With both front eyes marked it also warns
when the carved muzzle's middle sits more than `--face-tol` metres from the art face's middle (L1205). `--check` changes nothing and fails (exit 1)
when sharp detail (lash lines, an iris rim, a pupil) is left inside any eye's area.

Works with: rig/paint.py (reads the filled pictures), rig/creature.py (the eye shapes), tools/outlinefit.py (writes
fit/of and its proj.json), tools/lod/shot.cjs (face close-ups to look at after the build).
"""

import json
import math
import os
import sys

import numpy as np
from PIL import Image
from scipy import ndimage

ARGS = sys.argv[1:]


def opt(key, default=None):
    """Return the value after the flag `key` on the command line, or `default` when it is absent."""
    return ARGS[ARGS.index(key) + 1] if key in ARGS else default


OF, SPEC = ARGS[0], ARGS[1]
VIEWS = opt('--views', 'front,side').split(',')
TOL = float(opt('--tol', 45))
GROW = float(opt('--grow', 1.0))
CHECK = '--check' in ARGS
ELLIPSE = '--ellipse' in ARGS
SKIN_TOL = float(opt('--skin-tol', 30))
DIL = int(opt('--dilate', 3))
SEARCH = float(opt('--search', 2.5))
FEATHER = float(opt('--feather', 5))
EYE_TOL = float(opt('--eye-tol', 0.01))
SHARP_SHARE = 0.03
AT = {
    ARGS[i + 1].split('=')[0]: [float(q) for q in ARGS[i + 1].split('=')[1].split(',')]
    for i, t in enumerate(ARGS)
    if t == '--at'
}


def project(proj, view, c):
    """Return the pixel (u, v) of kit point `c` in `view` and that view's pixels a metre (front, side and back)."""
    pr = proj[view]
    s, cx, h = pr[0], pr[1], pr[3]
    if view == 'side':
        u = cx + (pr[4] if len(pr) > 4 else 1) * c[1] * s
    else:
        u = cx + (c[0] if view == 'front' else -c[0]) * s
    return u, h - c[2] * s, s


def fill(img, m):
    """Fill mask `m` of the picture with the skin of a ring round it (lashes, brows and shine left out), feathered."""
    a = np.array(img)
    rgb = a[..., :3].astype(float)
    ring = ndimage.binary_dilation(m, iterations=10) & ~m
    if 'A' in img.getbands():
        ring &= a[..., 3] > 100
    med = np.median(rgb[ring], axis=0)
    d = np.linalg.norm(rgb - med, axis=2)
    src = ring & (d <= np.percentile(d[ring], 70))
    _, (iy, ix) = ndimage.distance_transform_edt(~src, return_indices=True)
    f = rgb[iy, ix]
    for c in range(3):
        f[..., c] = ndimage.gaussian_filter(f[..., c], 6)
    w = np.clip(ndimage.distance_transform_edt(m) / FEATHER, 0, 1)[..., None] if FEATHER > 0 else m[..., None] * 1.0
    a[..., :3] = np.clip(rgb * (1 - w) + f * w, 0, 255).astype(np.uint8)
    return Image.fromarray(a, img.mode)


def local_out(arr, box, rr):
    """Return the mask, inside `box`, of pixels standing out of the local skin (lightness or colour) by SKIN_TOL."""
    y0, y1, x0, x1 = box
    c = arr[y0:y1, x0:x1].astype(float)
    light = c.mean(2)
    sat = c.max(2) - c.min(2)
    size = int(5 * rr) | 1
    step = max(1, int(rr / 6))

    def median(q):
        """Median over five eye radii, taken at about six pixels a radius so big eyes stay fast."""
        sm = ndimage.median_filter(q[::step, ::step], size=max(3, size // step) | 1)
        return np.kron(sm, np.ones((step, step)))[: q.shape[0], : q.shape[1]] if step > 1 else sm

    return (np.abs(light - median(light)) > SKIN_TOL) | (sat - median(sat) > SKIN_TOL + 5), light


def find_eye(arr, uc, vc, rr):
    """Return (mask, box) of the most eye-like piece near (uc, vc) with the lash wings and lid lines beside it."""
    hh, ww = arr.shape[:2]
    pad = int(6 * rr + 30)
    box = (max(0, int(vc) - pad), min(hh, int(vc) + pad), max(0, int(uc) - pad), min(ww, int(uc) + pad))
    out, light = local_out(arr, box, rr)
    lab, _ = ndimage.label(ndimage.binary_closing(out, iterations=1))
    cu, cv = uc - box[2], vc - box[0]
    cand = []
    for k, sl in enumerate(ndimage.find_objects(lab), 1):
        b = lab[sl] == k
        n = int(b.sum())
        if n < 20 or sl[0].stop - sl[0].start > 3 * rr + 6 or sl[1].stop - sl[1].start > 6 * rr + 10:
            continue
        yc, xc = ndimage.center_of_mass(b)
        dist = math.hypot(xc + sl[1].start - cu, yc + sl[0].start - cv)
        if dist > SEARCH * rr:
            continue
        lb = light[sl][b]
        cand.append(((lb.max() - lb.min()) * math.sqrt(n) / (1 + dist / rr), k, sl))
    mask = np.zeros_like(out)
    if cand:
        _, _, s0 = max(cand)
        m = max(2, int(0.4 * rr))
        for _, k, sl in cand:
            if (
                sl[0].start < s0[0].stop + m
                and sl[0].stop > s0[0].start - m
                and sl[1].start < s0[1].stop + m
                and sl[1].stop > s0[1].start - m
            ):
                mask |= lab == k
    return mask, box


def iris_centre(arr, eye, u0, v0, r0):
    """Return (u, v, iris radius) of the shape's iris colour blob nearest the projection, or the projection itself."""
    iris = (eye.get('iris') or {}).get('color')
    if iris is None:
        return u0, v0, None
    yy, xx = np.mgrid[: arr.shape[0], : arr.shape[1]]
    win = (np.abs(xx - u0) < 2 * r0 + 12) & (np.abs(yy - v0) < 2 * r0 + 12)
    near = win & (np.linalg.norm(arr - np.array(iris), axis=2) < TOL)
    if near.sum() <= 15:
        return u0, v0, None
    lab, nl = ndimage.label(ndimage.binary_closing(near, iterations=2))
    best = min(range(1, nl + 1), key=lambda k: np.hypot(*(np.array(ndimage.center_of_mass(lab == k))[::-1] - [u0, v0])))
    blob = lab == best
    cy, cx = ndimage.center_of_mass(blob)
    return cx, cy, math.sqrt(blob.sum() / math.pi)


def sharp(arr, uc, vc, rx, ry):
    """Return (count, limit) of sharp detail (lash lines, iris rims, pupils) inside the eye's ellipse: a cleared eye
    is smooth skin, a painted one is not. Sharp is a pixel off the median of its 7-pixel window by SKIN_TOL."""
    hh, ww = arr.shape[:2]
    y0, y1 = max(0, int(vc - ry)), min(hh, int(vc + ry) + 1)
    x0, x1 = max(0, int(uc - rx)), min(ww, int(uc + rx) + 1)
    light = arr[y0:y1, x0:x1].astype(float).mean(2)
    yy, xx = np.mgrid[y0:y1, x0:x1]
    inner = ((xx - uc) / (0.85 * rx)) ** 2 + ((yy - vc) / (0.85 * ry)) ** 2 < 1
    edge = np.abs(light - ndimage.median_filter(light, size=7)) > SKIN_TOL
    return int((edge & inner).sum()), int(SHARP_SHARE * inner.sum())


def eye_off(view, eye, s, u0, v0, uc, vc):
    """Warn when a built eye sits farther than EYE_TOL metres from the art eye marked for it; return 1 if it does.
    The side view's depth is left out: a side painting often turns the head a little towards the viewer, and the
    front decides across and up; the side's depth offset is printed for a look."""
    du, dv = (uc - u0) / s, -(vc - v0) / s
    off = math.hypot(du, dv) if view == 'front' else abs(dv)
    if view == 'side' and abs(du) > EYE_TOL:
        print(
            'eyefill: side:%s the art eye is %+.3f m deep of the built one (look: a turned head in the side art?)'
            % (eye['name'], du)
        )
    if off <= EYE_TOL:
        return 0
    across = 'x' if view == 'front' else 'y'
    print(
        'eyefill: %s:%s the built eye is %+.3f m in %s and %+.3f m in z off the art eye: move it'
        % (view, eye['name'], du, across, dv)
    )
    return 1


def face_off(proj, eyes):
    """Return how far (m) the carved muzzle's middle sits from the art face's middle, when both front eyes are marked.

    The art face's middle is halfway between the two marked front eyes; the carved face's middle is the x of the
    front-most carved points between the eyes' height and 15 cm below it. Past `--face-tol` (1 cm) the art's nose,
    mouth and eyes are painted beside the carved ones (L1205); 0 when they agree or cannot be measured.
    """
    marks = [AT[k] for k in AT if k.startswith('front:')]
    obj = os.path.join(OF, 'carve.obj')
    if len(marks) < 2 or 'front' not in proj or not os.path.exists(obj):
        return 0.0
    k, c = proj['front'][0], proj['front'][1]
    art_x = (sum(m[0] for m in marks[:2]) / 2 - c) / k
    ez = sum(e['c'][2] for e in eyes) / len(eyes)
    v = np.array([[float(t) for t in ln.split()[1:4]] for ln in open(obj) if ln.startswith('v ')])
    band = v[(v[:, 1] < ez) & (v[:, 1] > ez - 0.15)]
    if len(band) < 20:
        return 0.0
    front = band[band[:, 2] >= np.percentile(band[:, 2], 99)]
    d = abs(float(np.median(front[:, 0])) - art_x)
    print('eyefill: art face middle x %.3f, carved muzzle x %.3f' % (art_x, float(np.median(front[:, 0]))))
    return d if d > float(opt('--face-tol', 0.01)) else 0.0


def report(bad, eyes, off, proj):
    if CHECK:
        print('eyefill check: %s' % ('FAIL: an art eye is left in %d place(s) (L1190)' % bad if bad else 'pass'))
        return 1 if bad else 0
    if off:
        print('eyefill: %d built eye(s) off the art eyes (L1190): move them in the spec, then build again' % off)
    off_face = face_off(proj, eyes)
    if off_face:
        print(
            'eyefill: the carved face is %.3f m off the art face (L1205): move the face under the art, then build again'
            % off_face
        )
    return 0


def art_eye_area(area, arr, how, key, r0, rx, ry, uc, vc):
    if not (ELLIPSE or key in AT):
        found, (y0, y1, x0, x1) = find_eye(arr, uc, vc, max(r0, max(rx, ry) / 1.4, 8.0))
        if found.sum() > 20:
            found = ndimage.binary_dilation(ndimage.binary_fill_holes(found), iterations=DIL)
            area = np.zeros_like(area)
            area[y0:y1, x0:x1] = found
            how = 'art eye %d px' % found.sum()
    return area, how


def fill_view(bad, eyes, off, proj, pth, view):
    img = Image.open(pth)
    arr = np.array(img.convert('RGB')).astype(int)
    hh, ww = arr.shape[:2]
    yy, xx = np.mgrid[:hh, :ww]
    total = np.zeros((hh, ww), bool)
    done = []
    for e in eyes:
        if view == 'side' and e['c'][0] < 0 and any(q['c'][0] > 0 for q in eyes):
            continue
        u0, v0, s = project(proj, view, e['c'])
        r = e.get('r', 0.03)
        r = r if isinstance(r, list) else [r, r, r]
        r0 = max(r) * s
        key = '%s:%s' % (view, e['name'])
        if key in AT:
            uc, vc, rx, ry = AT[key]
            off += eye_off(view, e, s, u0, v0, uc, vc)
        else:
            uc, vc, ri = iris_centre(arr, e, u0, v0, r0)
            rx = max((ri or 0) * 2.3, r[0] * s * 1.4) * GROW
            ry = max((ri or 0) * 1.8, r[2] * s * 1.25) * GROW
        area = ((xx - uc) / rx) ** 2 + ((yy - vc) / ry) ** 2 < 1
        how = 'ellipse'
        if CHECK:
            n, lim = sharp(arr, uc, vc, rx, ry)
            print('eyefill check: %s %d sharp art-eye pixels in the eye (limit %d)' % (key, n, lim))
            bad += n > lim
            continue
        area, how = art_eye_area(area, arr, how, key, r0, rx, ry, uc, vc)
        total |= area
        done.append('%s at %.0f,%.0f %.0fx%.0f px %s' % (key, uc, vc, rx, ry, how))
    if not CHECK and total.any():
        fill(img, total).save(pth)
        print('eyefill: %s: %s' % (view, '; '.join(done)))
    return bad, off


def run():
    """Clear (or check) every eye in every view; exit 1 on a failed check."""
    proj = json.load(open(os.path.join(OF, 'proj.json')))
    spec = json.load(open(SPEC))
    eyes = [s for s in spec.get('shapes', []) if s.get('name', '').startswith('eye') and 'c' in s]
    if not eyes:
        print('eyefill: no built eyes in', SPEC)
        return 0
    bad = off = 0
    for view in VIEWS:
        pth = os.path.join(OF, view + '.png')
        if not os.path.exists(pth) or view not in proj:
            continue
        bad, off = fill_view(bad, eyes, off, proj, pth, view)
    return report(bad, eyes, off, proj)


if __name__ == '__main__':
    sys.exit(run())
