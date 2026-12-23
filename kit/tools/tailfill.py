"""Keeps the art's tail to the built tail in the paint pictures, so no tail paint lands on the seat or legs (L1192).

A back view paints the tail where the art draws it; where the built tail (the spec's `tail*` limbs) does not cover
the art's tail, the tail's colour is painted on the seat and the inner legs behind it. The front view shows the tail
only where it hangs between the legs, and the inner thighs took it from there. rig/paint.py `--zone-tail` (L1191)
keeps the back painting off the body the built tail hides; this tool clears the rest before paint runs:

  python tools/tailfill.py <fit/of> <creature.json> [--views back,front] [--tol 40] [--pad 1.0] [--ratio 1.0]
      [--show out.png]

Flow: the back picture first: the art's tail is the pixels of the tail's own colour (sampled along the built tail's
line, within `--tol`) joined to that line; what of it lies outside the built tail's outline (grown by `--pad` radii) is
filled from what is round it. Its colours inside the outline, and those of a band round it (the pants, the fur), are
kept as two palettes. In the front picture, a pixel inside the built tail's outline whose colour is nearer the tail
palette than `--ratio` times the other is the tail; its solid pieces are filled. A tail the colour of the body round it
cannot show on the seat and is left alone (a fill that big would repaint the body). `--show` writes each picture with
the filled pixels in red.

Works with: rig/paint.py (`--zone-tail`, reads the filled pictures), rig/creature.py (the tail limbs),
tools/outlinefit.py (writes fit/of and its proj.json).
"""

import json
import os
import sys

import numpy as np
from PIL import Image
from scipy import ndimage
from scipy.spatial import cKDTree

ARGS = sys.argv[1:]


def opt(key, default=None):
    """Return the value after the flag `key` on the command line, or `default` when it is absent."""
    return ARGS[ARGS.index(key) + 1] if key in ARGS else default


OF, SPEC = ARGS[0], ARGS[1]
VIEWS = opt('--views', 'back,front').split(',')
TOL = float(opt('--tol', 40))
PAD = float(opt('--pad', 1.0))
RATIO = float(opt('--ratio', 1.0))
BIG = 2.5


def project(proj, view, p):
    """Return the pixel (u, v) of kit point `p` in `view` and that view's pixels a metre."""
    pr = proj[view]
    s, cx, h = pr[0], pr[1], pr[3]
    if view == 'side':
        u = cx + (pr[4] if len(pr) > 4 else 1) * p[1] * s
    else:
        u = cx + (p[0] if view == 'front' else -p[0]) * s
    return u, h - p[2] * s, s


def outline(proj, tails, view, shape, pad, core=False):
    """Return the mask of the built tails in `view`: radii grown by `pad`, or a thin line along them with `core`."""
    hh, ww = shape
    yy, xx = np.mgrid[:hh, :ww]
    m = np.zeros((hh, ww), bool)
    for limb in tails:
        pts = np.array(limb['pts'], float)
        r = limb.get('r', 0.05)
        rr = (
            np.interp(np.linspace(0, 1, len(pts)), np.linspace(0, 1, len(r)), r)
            if isinstance(r, list)
            else np.full(len(pts), r)
        )
        for i in range(len(pts) - 1):
            for t in np.linspace(0, 1, 12):
                u, v, s = project(proj, view, pts[i] + t * (pts[i + 1] - pts[i]))
                rad = (rr[i] + t * (rr[i + 1] - rr[i])) * s
                rad = max(2.0, rad * 0.35) if core else rad * (1 + pad)
                m |= (xx - u) ** 2 + (yy - v) ** 2 < rad * rad
    return m


def fill(a, m, avoid):
    """Fill mask `m` of picture array `a` from a ring round it that leaves out the tail itself (`avoid`)."""
    rgb = a[..., :3].astype(float)
    ring = ndimage.binary_dilation(m, iterations=8) & ~m & ~avoid
    if a.shape[2] == 4:
        ring &= a[..., 3] > 100
    _, (iy, ix) = ndimage.distance_transform_edt(~ring, return_indices=True)
    f = rgb[iy, ix]
    for c in range(3):
        f[..., c] = ndimage.gaussian_filter(f[..., c], 3)
    a[m, :3] = np.clip(f[m], 0, 255).astype(np.uint8)


def back_pass(proj, tails, rgb, alpha):
    """Return (fill mask, art tail mask, palettes) of the back picture: the art's tail off the built tail."""
    shape = rgb.shape[:2]
    line = outline(proj, tails, 'back', shape, 0, core=True) & alpha
    if line.sum() < 5:
        return None, None, None
    med = np.median(rgb[line], axis=0)
    tl = ndimage.binary_closing(np.linalg.norm(rgb - med, axis=2) < TOL, iterations=1)
    lab, _ = ndimage.label(tl)
    keep = np.unique(lab[line & tl])
    art = np.isin(lab, keep[keep > 0])
    built = outline(proj, tails, 'back', shape, PAD)
    inner, outer = outline(proj, tails, 'back', shape, 0), outline(proj, tails, 'back', shape, 0.3)
    band = ndimage.binary_dilation(outer, iterations=25) & ~outer & alpha
    pal = (cKDTree(rgb[inner & alpha][::3]), cKDTree(rgb[band][::3]))
    return ndimage.binary_dilation(art & ~built, iterations=2) & ~built & alpha, art, pal


def front_pass(proj, tails, rgb, alpha, view, pal):
    """Return (fill mask, art tail mask) of a picture where the tail shows only between the legs, read by colour."""
    zone = outline(proj, tails, view, rgb.shape[:2], 0.3) & alpha
    dt, _ = pal[0].query(rgb[zone])
    db, _ = pal[1].query(rgb[zone])
    art = np.zeros(zone.shape, bool)
    art[zone] = dt < db * RATIO
    art = ndimage.binary_opening(art, iterations=2)
    lab, nl = ndimage.label(art)
    sizes = ndimage.sum(art, lab, range(1, nl + 1))
    big = [k + 1 for k, n in enumerate(sizes) if n > max(150, 0.02 * zone.sum())]
    art = ndimage.binary_fill_holes(np.isin(lab, big))
    return ndimage.binary_dilation(art, iterations=4) & alpha, art


def run():
    """Clear the art's tail off the body in every picture named; print what was filled."""
    proj = json.load(open(os.path.join(OF, 'proj.json')))
    tails = [limb for limb in json.load(open(SPEC)).get('limbs', []) if limb.get('name', '').startswith('tail')]
    if not tails:
        print('tailfill: no tail limbs in', SPEC)
        return 0
    pal = None
    for view in sorted(VIEWS, key=lambda v: v != 'back'):
        pth = os.path.join(OF, view + '.png')
        if not os.path.exists(pth) or view not in proj:
            continue
        img = Image.open(pth)
        a = np.array(img)
        rgb = a[..., :3].astype(float)
        alpha = a[..., 3] > 100 if a.shape[2] == 4 else np.ones(rgb.shape[:2], bool)
        if view == 'back':
            m, art, pal = back_pass(proj, tails, rgb, alpha)
            if m is None:
                print('tailfill: back: the built tail is not in the picture')
                continue
        elif pal is None:
            print('tailfill: %s: no back picture to read the tail colours from' % view)
            continue
        else:
            m, art = front_pass(proj, tails, rgb, alpha, view, pal)
        if m.sum() < 10:
            print('tailfill: %s: the art tail stays on the built tail' % view)
            continue
        if m.sum() > BIG * outline(proj, tails, view, rgb.shape[:2], PAD).sum():
            print(
                'tailfill: %s: the tail is the colour of the body round it (%d px matched): left alone'
                % (view, m.sum())
            )
            continue
        fill(a, m, art)
        Image.fromarray(a, img.mode).save(pth)
        if opt('--show'):
            sh = rgb.copy()
            sh[m] = sh[m] * 0.4 + np.array([255, 0, 0]) * 0.6
            Image.fromarray(sh.astype(np.uint8)).save(opt('--show').replace('.png', '-%s.png' % view))
        print('tailfill: %s: %d px of the art tail off the built tail filled' % (view, m.sum()))
    return 0


if __name__ == '__main__':
    sys.exit(run())
