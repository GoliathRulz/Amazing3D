"""tools/lashfit.py - how full the art's lashes are beside a render's, and how full to make the model's.

read(im, Q) gives the lash ink of each lid: strokes darker and finer than the skin round them, summed over the band
beside the lid's edge, along its outer two thirds, both eyes. fit(art, seen) takes the art's ink and the ink seen at
some fullnesses (rig/lashfull.py) and gives each lid's fullness; colour(im, Q) is the art's own lash colour.
The art is first brought to the render's size (art_as): ink falls as a picture shrinks, and an art four times the size
asked for lashes no render could show.
Flow: step() renders the toned head, reads the art's ink and colour, renders the lashes at each of TRIED fullnesses,
fits each lid's fullness and makes the lashes at it in place of the toned head (L1525).
Works with: rig/lashfull.py (makes the lashes), tools/facemake.py (the tone step), tools/mpmarks.py (the points).
"""

import json
import os
import shutil

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter, map_coordinates

GROW = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'rig', 'lashfull.py')
LIDS = {
    'upper': ((33, 246, 161, 160, 159, 158, 157, 173, 133), (263, 466, 388, 387, 386, 385, 384, 398, 362)),
    'lower': ((33, 7, 163, 144, 145, 153, 154, 155, 133), (263, 249, 390, 373, 374, 380, 381, 382, 362)),
}
EYE = 150
BAND = np.arange(0.02, 0.23, 0.02)
SPAN = np.linspace(0, 0.66, 120)
LEAN = 0.8
SKIN = 9
DARKEST = 8
TRIED = (0.0, 0.3, 0.6)
MOST = 0.6


def art_as(im, Q, Qr):
    """The art and its points at the size the render shows the face (outer eye corners apart alike)."""
    f = np.linalg.norm(Qr[33] - Qr[263]) / np.linalg.norm(Q[33] - Q[263])
    return im.convert('RGB').resize((round(im.width * f), round(im.height * f)), Image.LANCZOS), Q * f


def read(im, Q):
    """{'upper': ink, 'lower': ink}, in eye widths."""
    wide = np.mean([np.linalg.norm(Q[a] - Q[b]) for a, b in ((33, 133), (263, 362))])
    f = EYE / wide
    im = im.convert('L')
    a = np.asarray(im.resize((round(im.width * f), round(im.height * f)), Image.LANCZOS), float)
    skin = gaussian_filter(a, SKIN)
    ink = np.clip(skin - a, 0, None) / np.maximum(skin, 1)
    out = {}
    for lid, eyes in LIDS.items():
        got = []
        for ids in eyes:
            p = Q[list(ids)] * f
            d = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
            at = np.c_[np.interp(SPAN * d[-1], d, p[:, 0]), np.interp(SPAN * d[-1], d, p[:, 1])]
            along = (p[-1] - p[0]) / np.linalg.norm(p[-1] - p[0])
            off = np.array([along[1], -along[0]])
            off = off if (off[1] < 0) == (lid == 'upper') else -off
            way = off - along * LEAN * (1 - SPAN / SPAN[-1])[:, None]
            way /= np.linalg.norm(way, axis=1)[:, None]
            g = at[None] + BAND[:, None, None] * EYE * way[None]
            got.append(map_coordinates(ink, [g[..., 1], g[..., 0]], order=1, mode='nearest').mean())
        out[lid] = round(float(np.mean(got)) * len(BAND) * (BAND[1] - BAND[0]), 5)
    return out


def colour(im, Q):
    """The art's lash colour, sRGB 0..255: the darkest pixels at the upper lid's edge, its outer half."""
    a = np.asarray(im.convert('RGB'), float)
    u = np.linalg.norm(Q[33] - Q[263]) / 100
    px = [
        a[int(p[1] - 3 * u) : int(p[1]) + 1, int(p[0] - 2 * u) : int(p[0] + 2 * u) + 1].reshape(-1, 3)
        for ids in LIDS['upper']
        for p in Q[list(ids[1:5])]
    ]
    px = np.concatenate(px)
    light = px.mean(1)
    return px[light <= np.percentile(light, DARKEST)].mean(0).round(1).tolist()


def fit(art, seen):
    """Each lid's fullness: where the ink seen at each fullness ({fullness: read()}) meets the art's. Never thinner than
    built, and never past MOST."""
    full = sorted(seen)
    out = {}
    for lid in LIDS:
        ink = np.maximum.accumulate([seen[f][lid] for f in full])
        if art[lid] <= ink[0]:
            out[lid] = 0.0
        elif art[lid] <= ink[-1]:
            out[lid] = float(np.interp(art[lid], ink, full))
        else:
            rise = (ink[-1] - ink[-2]) / (full[-1] - full[-2])
            out[lid] = min(MOST, full[-1] + (art[lid] - ink[-1]) / max(rise, 1e-6))
        out[lid] = round(out[lid], 3)
    return out


def points(path):
    """A picture's marked face points."""
    return np.array(json.load(open(path, encoding='utf-8'))['pts'], float)[:, :2]


def step(R):
    """The lashes of the toned head made as full and as dark as the art's (R.P, R.w, R.must and R.check are
    tools/facemake.py's person, path maker, program runner and front check; R.blend is the toned head)."""
    w, toned = R.w, os.path.dirname(R.blend)

    def shoot(blend, tag):
        """A front render's picture and points."""
        d = w('lash-see-%s' % tag)
        R.check(R.P, w, blend, d)
        return Image.open(os.path.join(d, '0', 'front.png')).convert('RGB'), points(os.path.join(d, 'marks.json'))

    def made(upper, lower, tag):
        """The lashes at these fullnesses, in their own folder."""
        out, spec = w('lash-%s' % tag), w('lash-%s.json' % tag)
        shutil.rmtree(out, ignore_errors=True)
        with open(spec, 'w', encoding='utf-8') as fo:
            json.dump({'upper': upper, 'lower': lower, 'colour': dark}, fo)
        R.must([R.P['bpy'], GROW, '--', R.blend, out, spec], 'lashes')
        return out

    _, Qr = shoot(R.blend, 'built')
    im, Q = art_as(Image.open(R.P['front']['art']), points(w('art-marks.json')), Qr)
    art, dark = read(im, Q), colour(im, Q)
    seen = {f: read(shoot(os.path.join(made(f, f, 'try'), 'painted.blend'), 'try')[0], Qr) for f in TRIED}
    full = fit(art, seen)
    print('lashfit: the art %s, the model %s: %s, colour %s' % (art, seen, full, dark))
    done = made(full['upper'], full['lower'], 'done')
    shutil.rmtree(toned)
    os.rename(done, toned)
