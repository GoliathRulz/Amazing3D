"""
tools/skin.py - a SKIN for a finished model: its painted pictures recoloured by one recipe, never its shape (L1052).

    python3 tools/skin.py <recipe.json> <model.glb> <out dir> [--sprite <in.png> <out.png>] [--sheet <out.png>]

A skin is a colour recipe, not a new model. It reads the model's painted pictures (the glTF's images), recolours the
COAT in each one and writes them beside the model as <out dir>/<recipe id>.<image name>.webp, with skin.json naming
what it read (the model's bytes and each picture's) and the recipe it used. It never writes a .glb: the carve, the
skeleton, the UVs, the weights and every clip stay exactly as built, and a game swaps the picture on the materials at
load. --sprite recolours a 2D painting of the same character by the same recipe, so the board and the model agree.

The recipe (JSON):
    id        the skin's id, used in the file names
    coat      [[hue lo, hue hi, sat lo, sat hi, val lo, val hi], ...] the paint that is the coat (hue in degrees, a band
              may wrap past 360: [330, 25, ...]); a soft edge fades in so the coat's border never shows a seam
    protect   bands that stay as painted even inside a coat band (gold trim, a gem, a badge)
    stops     four colours "#RRGGBB" the coat's own lightness maps through (dark, mid, light, highlight): every stroke,
              shadow and highlight stays where it was painted
    lift      0..0.3, raised highlights (a rarer grade shines more); sheen 0..0.3, a pearl tint on the brightest quarter
    norm      [lo, hi] the coat's lightness range; left out, the 2nd to 98th percentile of the coat on the first picture
              (give the same norm to the sprite and the model so the same paint maps to the same colour)
    skip      a regular expression of picture names never recoloured (default: the face parts, eye, lash, mouth, tongue,
              teeth, tooth, pupil, eyeball and fang, and a model's own glow map, glow_*: they keep their own paint, L1053)
    glow      [sat min, val min] (optional): a bright, saturated pixel (a creature's glowing eyes and cracks, its master's
              light) is never coat, whatever band it falls in (L1053; [0.45, 0.78] for one game's horde)
    byRank    true for a PAINTED skin (stops measured on a new painting at ranks 5, 35, 70 and 97 per cent of its coat's
              lightness): each coat pixel takes the stop colour at its rank of lightness in the model's coat, every
              picture counted alike (a picture's size says nothing of how much of the model it covers), so a dark bake
              wears the painting's whole range (L1054)
    brighten  with byRank: how much lighter the painting's coat is than the original's (mean lightness); the rank is
              raised to a power fitted so the model changes as much, capped at 1.6 and a mean of 0.8 (a bake is lit
              again in 3D: past that a gold reads as pale cream, L1054)
    keepEnclosed  0..1 (default 0.0005): a coat island smaller than this share of the biggest, ringed by other paint (an
              iris, a gem in its setting), stays as painted
Needs Pillow and numpy only.
"""

import hashlib
import io
import json
import re
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image

HUE_SOFT, SAT_SOFT, VAL_SOFT = 6.0, 0.06, 0.04


def hsv(a):
    rgb = a[..., :3].astype(np.float32) / 255.0
    mx, mn = rgb.max(-1), rgb.min(-1)
    d = mx - mn + 1e-9
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    h = np.where(mx == r, ((g - b) / d) % 6, np.where(mx == g, (b - r) / d + 2, (r - g) / d + 4)) * 60.0
    return h, np.where(mx > 0, (mx - mn) / (mx + 1e-9), 0), mx


def ramp(x, lo, hi, soft):
    return np.clip(np.minimum(x - lo + soft, hi - x + soft) / soft, 0, 1)


def hue_weight(h, lo, hi):
    if lo == 0 and hi == 360:
        return np.ones_like(h)
    if lo <= hi:
        return ramp(h, lo, hi, HUE_SOFT)
    return np.maximum(ramp(h, lo, 360 + HUE_SOFT, HUE_SOFT), ramp(h, -HUE_SOFT, hi, HUE_SOFT))


def bands(h, s, v, bs):
    w = np.zeros(h.shape, np.float32)
    for lo, hi, smin, smax, vmin, vmax in bs:
        w = np.maximum(w, hue_weight(h, lo, hi) * ramp(s, smin, smax, SAT_SOFT) * ramp(v, vmin, vmax, VAL_SOFT))
    return w


def label(mask):
    H, W = mask.shape
    big = np.int64(H * W + 1)
    lab = np.where(mask, np.arange(H * W, dtype=np.int64).reshape(H, W), big)
    while True:
        p = np.pad(lab, 1, constant_values=big)
        m = lab.copy()
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dy or dx:
                    m = np.minimum(m, p[1 + dy : 1 + dy + H, 1 + dx : 1 + dx + W])
        m = np.where(mask, m, big)
        if np.array_equal(m, lab):
            return lab, big
        lab = m


def enclosed(coat, ground, share):
    """Small coat islands whose ring is at least 85% other paint (decided at half size on a big picture)."""
    if coat.size > 600000:
        H, W = coat.shape
        c2 = coat[: H // 2 * 2, : W // 2 * 2].reshape(H // 2, 2, W // 2, 2).any(axis=(1, 3))
        g2 = ground[: H // 2 * 2, : W // 2 * 2].reshape(H // 2, 2, W // 2, 2).any(axis=(1, 3))
        return np.repeat(np.repeat(enclosed(c2, g2, share), 2, 0), 2, 1)[:H, :W] & coat
    lab, big = label(coat)
    ids, counts = np.unique(lab[coat], return_counts=True)
    keep = np.zeros_like(coat)
    if not len(ids):
        return keep
    H, W = coat.shape
    for cid, n in zip(ids, counts):
        if n > share * counts.max():
            continue
        ys, xs = np.nonzero(lab == cid)
        y0, y1, x0, x1 = max(0, ys.min() - 1), min(H, ys.max() + 2), max(0, xs.min() - 1), min(W, xs.max() + 2)
        win = lab[y0:y1, x0:x1] == cid
        g = win.copy()
        g[1:] |= win[:-1]
        g[:-1] |= win[1:]
        g[:, 1:] |= g[:, :-1].copy()
        g[:, :-1] |= g[:, 1:].copy()
        ring = g & ~win
        painted = ground[y0:y1, x0:x1][ring]
        if painted.sum() and ((~coat[y0:y1, x0:x1][ring]) & painted).sum() >= 0.85 * painted.sum():
            keep[y0:y1, x0:x1] |= win
    return keep


def lum(a):
    rgb = a[..., :3].astype(np.float32) / 255.0
    return 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]


def coat_weight(a, R, ground):
    h, s, v = hsv(a)
    w = bands(h, s, v, R['coat']) * ground
    if R.get('protect'):
        w = w * (1 - bands(h, s, v, R['protect']))
    if R.get('glow'):
        gs, gv = R['glow']
        lit = (s >= gs) & (v >= gv)
        grown = lit.copy()
        grown[1:] |= lit[:-1]
        grown[:-1] |= lit[1:]
        grown[:, 1:] |= lit[:, :-1]
        grown[:, :-1] |= lit[:, 1:]
        w = np.where(grown, 0, w)
    w[enclosed(w > 0.5, ground, float(R.get('keepEnclosed', 0.0005)))] = 0
    return w


def gradient(stops, t):
    xs = np.array([0, 0.35, 0.7, 1.0])
    cs = np.array([[int(c[i : i + 2], 16) for i in (1, 3, 5)] for c in stops], np.float32)
    return np.stack([np.interp(t, xs, cs[:, i]) for i in range(3)], -1)


def recolour(a, w, R, norm):
    lo, hi = norm
    t = np.clip((lum(a) - lo) / max(hi - lo, 1e-3), 0, 1)
    t = np.clip(t + float(R.get('lift', 0)) * t * t, 0, 1)
    col = gradient(R['stops'], t)
    k = float(R.get('sheen', 0)) * np.clip((t - 0.7) / 0.3, 0, 1)[..., None]
    col = col * (1 - k) + np.array([240, 246, 255], np.float32) * k
    out = a.astype(np.float32).copy()
    out[..., :3] = out[..., :3] * (1 - w[..., None]) + col * w[..., None]
    return np.clip(out + 0.5, 0, 255).astype(np.uint8)


def fit_power(R, Lsorted, ratio):
    ranks = (np.arange(len(Lsorted)) + 0.5) / max(1, len(Lsorted))
    target = min(0.8, float(Lsorted.mean()) * min(ratio, 1.6))
    lo, hi = 0.25, 12.0
    for _ in range(30):
        g = (lo * hi) ** 0.5
        t = np.clip(ranks**g + float(R.get('lift', 0)) * ranks ** (2 * g), 0, 1)
        m = float((gradient(R['stops'], t) @ np.array([0.2126, 0.7152, 0.0722], np.float32)).mean() / 255.0)
        if m > target:
            lo = g
        else:
            hi = g
    return (lo * hi) ** 0.5


def recolour_rank(a, w, R, Lsorted, g):
    t = (np.searchsorted(Lsorted, lum(a)) / max(1, len(Lsorted))) ** g
    t = np.clip(t + float(R.get('lift', 0)) * t * t, 0, 1)
    col = gradient(R['stops'], t)
    k = float(R.get('sheen', 0)) * np.clip((t - 0.7) / 0.3, 0, 1)[..., None]
    col = col * (1 - k) + np.array([240, 246, 255], np.float32) * k
    out = a.astype(np.float32).copy()
    out[..., :3] = out[..., :3] * (1 - w[..., None]) + col * w[..., None]
    return np.clip(out + 0.5, 0, 255).astype(np.uint8)


def glb_images(b):
    n = struct.unpack('<I', b[12:16])[0]
    j = json.loads(b[20 : 20 + n])
    off = 20 + n + 8
    out = {}
    for k, img in enumerate(j.get('images', [])):
        if 'bufferView' not in img:
            continue
        bv = j['bufferViews'][img['bufferView']]
        s = off + bv.get('byteOffset', 0)
        n = img.get('name') or f'image{k}'
        out[n if n not in out else f'{n}.{k}'] = b[s : s + bv['byteLength']]
    return out


def check_recipe(R):
    bad = [k for k in ('id', 'coat', 'stops') if k not in R]
    if bad or len(R.get('stops', [])) != 4 or not re.fullmatch(r'[a-z0-9_-]+', str(R.get('id', ''))):
        raise SystemExit('skin.py: a recipe needs id (a-z, 0-9, - or _), coat bands and four stops (L1052)')


def main(argv):
    if len(argv) < 3:
        raise SystemExit(__doc__)
    R = json.loads(Path(argv[0]).read_text())
    check_recipe(R)
    glb = Path(argv[1]).read_bytes()
    out = Path(argv[2])
    out.mkdir(parents=True, exist_ok=True)
    skip = re.compile(R.get('skip', r'eye|lash|mouth|tongue|teeth|tooth|pupil|fang|^glow_'), re.I)
    imgs = {n: b for n, b in glb_images(glb).items() if not skip.search(n)}
    if not imgs:
        raise SystemExit('skin.py: the model has no painted picture to recolour')
    norm = R.get('norm')
    made = {
        'id': R['id'],
        'model': hashlib.sha256(glb).hexdigest(),
        'pictures': {},
        'from': {},
        'recipe': hashlib.sha256(json.dumps(R, sort_keys=True).encode()).hexdigest(),
    }
    pics = {}
    for n, b in imgs.items():
        a = np.asarray(Image.open(io.BytesIO(b)).convert('RGBA')).copy()
        a[..., 3] = 255
        ground = lum(a) > 0.025
        pics[n] = (a, coat_weight(a, R, ground))
    Lsorted, g = None, None
    if R.get('byRank'):
        Ls = [np.quantile(lum(a)[w > 0.5], np.linspace(0, 1, 4096)) for a, w in pics.values() if (w > 0.5).any()]
        Lsorted = np.sort(np.concatenate(Ls)) if Ls else np.array([0.0, 1.0])
        g = fit_power(R, Lsorted, float(R.get('brighten', 1.0)))
        made['rankPower'] = round(g, 3)
    for n, (a, w) in pics.items():
        if norm is None:
            L = lum(a)[w > 0.5]
            norm = [float(np.percentile(L, 2)), float(np.percentile(L, 98))] if L.size else [0.0, 1.0]
        dest = out / f'{R["id"]}.{n}.webp'
        res = recolour_rank(a, w, R, Lsorted, g) if Lsorted is not None else recolour(a, w, R, norm)
        Image.fromarray(res[..., :3]).save(dest, 'WEBP', quality=88, method=6)
        made['pictures'][n] = {
            'file': dest.name,
            'bytes': dest.stat().st_size,
            'coat': round(float((w > 0.5).mean()), 4),
        }
        made['from'][n] = hashlib.sha256(imgs[n]).hexdigest()
    made['norm'] = [round(norm[0], 4), round(norm[1], 4)]
    if '--sprite' in argv:
        i = argv.index('--sprite')
        a = np.asarray(Image.open(argv[i + 1]).convert('RGBA'))
        Image.fromarray(
            recolour(a, coat_weight(a, {**R, 'keepEnclosed': R.get('keepEnclosed', 0.02)}, a[..., 3] > 0), R, norm)
        ).save(argv[i + 2])
        made['sprite'] = Path(argv[i + 2]).name
    (out / f'{R["id"]}.skin.json').write_text(json.dumps(made, indent=1) + '\n')
    print(f'{R["id"]}: {len(imgs)} picture(s) recoloured, norm {norm[0]:.2f}..{norm[1]:.2f}; the model is unchanged')


if __name__ == '__main__':
    main(sys.argv[1:])
