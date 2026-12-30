"""Face marks: where the art puts each eye, each brow, the nose and the mouth, and how far the model's own sit from
there (L1240).

A likeness score of dark lines (tools/facelike.py) says that a face is off, not which feature is, and it loses a brow
the colour of the skin, a glowing eye or a mouth full of teeth. Here each feature is marked once on the art as a box.
The picture inside the box is then looked for on the model's render round the same place, at a few sizes and tilts, so
the answer is per feature: found or missing, how far it has moved, how much bigger or smaller it is, how it is tilted.

Usage: python3 tools/facemarks.py <art.png> <render.png> <out dir> --marks marks.json [--view front] [--json]
           [--match 0.45] [--move 0.05] [--whole 0.06] [--grow 0.30] [--tilt 12]
       python3 tools/facemarks.py <art.png> --propose marks.json --box x0,y0,x1,y1 [--view front]
       python3 tools/facemarks.py --self-test
  <render.png>  the model from the same view, laid on the art's own canvas (tools/facegate.py --marks does it all)
  --marks       {"front": {"face": [x0,y0,x1,y1], "marks": {"eye_l": [...], "eye_r": [...], "brow_l": [...],
                "brow_r": [...], "nose": [...], "mouth": [...]}}}: boxes as fractions of the art, left, top, right,
                bottom; _l and _r are the picture's left and right. A feature the art hides is left out.
  --propose     writes a first set of marks from the art's dark lines, for a person to look at and correct: it draws
                them on <marks>.png. Marks nobody has looked at are not to be trusted.
  --match       the least likeness (0 to 1) at which a feature counts as found
  --move        the most a feature may sit from its place, as a share of the face's width, once the whole face's own
                shift is taken off; --whole is the most the whole face may be shifted
  --grow        the most a feature may be bigger or smaller than the art's; --tilt the most degrees it may be turned
Needs only numpy and Pillow. Writes facemarks-<view>.png (the art and the model with every box) and
facemarks-<view>.json. Exit 0 when every mark holds, 1 when one fails, 2 on bad input. A pass is not a look: a person
still looks at the picture.

Flow: crop both faces to one size, even out their light, find each mark's best place, size and tilt on the model, take
the whole face's shift off, hold each to its bar, draw and write.
Works with: tools/facegate.py (--marks renders the model, runs this and keeps the answer in the delivery record),
tools/facelike.py (the dark lines that --propose starts from), tools/layover.py (the render laid on the art).
"""

import math
import json
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

NAMES = ('eye_l', 'eye_r', 'brow_l', 'brow_r', 'nose', 'mouth')
WIDE, CLOSE = 80, 200
REACH = 0.16
FAR = 0.5
SIZES, TILTS = (0.6, 0.72, 0.85, 1.0, 1.18, 1.4, 1.65), (-24, -16, -8, 0, 8, 16, 24)
BARS = {'match': 0.45, 'move': 0.05, 'whole': 0.06, 'grow': 0.30, 'tilt': 12.0}


def flag(argv, name, default=None):
    """Return the value given after a flag, or the default."""
    return argv[argv.index(name) + 1] if name in argv and argv.index(name) + 1 < len(argv) else default


def face_crop(path, box, width, pad):
    """Return the face as an RGB picture `width` pixels across, with `pad` (a share of its width) more on every side."""
    im = Image.open(path).convert('RGBA')
    x0, x1 = box[0] * im.width, box[2] * im.width
    y0, y1 = box[1] * im.height, box[3] * im.height
    more = pad * (x1 - x0)
    k = width / (x1 - x0)
    edge = int(more) + 2
    ground = Image.new('RGBA', (im.width + 2 * edge, im.height + 2 * edge), (128, 128, 128, 255))
    ground.alpha_composite(im, (edge, edge))
    size = (round((x1 - x0 + 2 * more) * k), round((y1 - y0 + 2 * more) * k))
    area = (x0 - more + edge, y0 - more + edge, x1 + more + edge, y1 + more + edge)
    return ground.convert('RGB').resize(size, Image.LANCZOS, box=area)


def evened(im, width):
    """Return the picture as three layers with its light taken out: brightness against its surroundings, and colour."""
    a = np.asarray(im, dtype=np.float32)
    near = np.asarray(im.filter(ImageFilter.GaussianBlur(width / 6)), dtype=np.float32)
    grey, base = a.mean(axis=2), near.mean(axis=2)
    light = (grey - base) / (base + 24)
    warm = (a[..., 0] - a[..., 2]) / (a.sum(axis=2) + 48)
    green = (a[..., 1] - (a[..., 0] + a[..., 2]) / 2) / (a.sum(axis=2) + 48)
    return np.stack([light, 1.5 * warm, 1.5 * green], axis=2)


def turned(im, box, size, tilt):
    """Return the part of a picture inside a pixel box as it would look `size` times as big and turned by `tilt`."""
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    w, h = max(5, round((box[2] - box[0]) * size)), max(5, round((box[3] - box[1]) * size))
    c, s = np.cos(np.radians(tilt)) / size, np.sin(np.radians(tilt)) / size
    spin = (c, s, cx - c * w / 2 - s * h / 2, -s, c, cy + s * w / 2 - c * h / 2)
    return im.transform((w, h), Image.AFFINE, spin, resample=Image.BICUBIC)


def likeness(layers, patch, centre, reach, width):
    """Slide a patch over the layers round a centre and return the best likeness (-1 to 1) and where it was found."""
    h, w = patch.shape[:2]
    p = patch - patch.mean(axis=(0, 1))
    size = float(np.sqrt((p * p).sum())) + 1e-6
    top, left = int(round(centre[1] - h / 2 - reach)), int(round(centre[0] - w / 2 - reach))
    y0, x0 = max(0, top), max(0, left)
    y1 = min(layers.shape[0] - h, top + 2 * reach)
    x1 = min(layers.shape[1] - w, left + 2 * reach)
    if y1 < y0 or x1 < x0:
        return -1.0, centre
    area = layers[y0 : y1 + h, x0 : x1 + w]
    views = np.lib.stride_tricks.sliding_window_view(area, (h, w), axis=(0, 1))
    dot = np.einsum('yxlhw,hwl->yx', views, p, optimize=True)
    mean = views.mean(axis=(3, 4))
    power = np.einsum('yxlhw,yxlhw->yx', views, views, optimize=True) - (mean * mean).sum(axis=2) * h * w
    score = dot / (size * np.sqrt(np.maximum(power, 1e-9)) + 1e-6)
    score[power < 0.04 * size * size] = -1.0
    rows, cols = np.mgrid[: score.shape[0], : score.shape[1]]
    away = np.hypot(x0 + cols + w / 2 - centre[0], y0 + rows + h / 2 - centre[1]) / width
    y, x = np.unravel_index(int((score - FAR * away).argmax()), score.shape)
    return float(score[y, x]), (x0 + x + w / 2, y0 + y + h / 2)


def best_place(home, layers, planes, px, reach, sizes, start, tilts, width):
    found = {'match': -1.0, 'rank': -9.0}
    for size in sizes:
        for tilt in tilts:
            patch = np.stack([np.asarray(turned(p, px, size, tilt)) for p in planes], axis=2)
            got, at = likeness(layers, patch, start, max(2, round(reach * width)), width)
            rank = (
                got
                - 0.06 * abs(np.log(size))
                - 0.001 * abs(tilt)
                - FAR * np.hypot(at[0] - home[0], at[1] - home[1]) / width
            )
            if got > -1.0 and rank > found['rank']:
                off = ((at[0] - home[0]) / width, (at[1] - home[1]) / width)
                found = {'match': got, 'rank': rank, 'at': off, 'size': size, 'tilt': tilt}
    return found


def find(art, model, face, box, place=(0.0, 0.0), wide=REACH):
    """Find one mark on the model within `wide` of a place (its own on the art, moved by `place`): a wide search over
    sizes and tilts, then a close one round the best of them. Distances are shares of the face's width."""
    best = {'match': -1.0, 'at': None, 'size': 1.0, 'tilt': 0.0}
    for width, reach, near in ((WIDE, wide, None), (CLOSE, 0.03, best)):
        a, m = (face_crop(p, face, width, 0.5) for p in (art, model))
        layers = evened(m, width)
        tall = (face[3] - face[1]) / (face[2] - face[0]) * Image.open(art).height / Image.open(art).width * width
        more = 0.12 * width / 2
        px = [
            0.5 * width + (box[0] - face[0]) / (face[2] - face[0]) * width - more / 2,
            0.5 * width + (box[1] - face[1]) / (face[3] - face[1]) * tall - more / 2,
            0.5 * width + (box[2] - face[0]) / (face[2] - face[0]) * width + more / 2,
            0.5 * width + (box[3] - face[1]) / (face[3] - face[1]) * tall + more / 2,
        ]
        home = ((px[0] + px[2]) / 2, (px[1] + px[3]) / 2)
        to = place if near is None else best['at']
        start = (home[0] + to[0] * width, home[1] + to[1] * width)
        sizes = SIZES if near is None else [best['size'] * s for s in (0.92, 1.0, 1.08)]
        tilts = TILTS if near is None else [best['tilt'] + t for t in (-4, 0, 4)]
        layer_art = evened(a, width)
        planes = [Image.fromarray(layer_art[..., i]) for i in range(3)]
        found = best_place(home, layers, planes, px, reach, sizes, start, tilts, width)
        if found['rank'] <= -9.0:
            return best
        best = found
    return best


def judge_marks(bars, fails, seen, whole):
    for name, r in seen.items():
        dx, dy = r['at'][0] - whole[0], r['at'][1] - whole[1]
        r['moved'] = float(np.hypot(dx, dy))
        if r['moved'] > bars['move']:
            across = '%.1f%% %s' % (100 * abs(dx), 'right' if dx > 0 else 'left')
            down = '%.1f%% %s' % (100 * abs(dy), 'low' if dy > 0 else 'high')
            fails.append('%s: the nearest likeness stands %s, %s of its place on the art' % (name, across, down))
        if abs(r['size'] - 1) > bars['grow'] and abs(1 / r['size'] - 1) > bars['grow']:
            fails.append('%s: %.0f%% of the size the art draws' % (name, 100 * r['size']))
        if abs(r['tilt']) > bars['tilt'] and name != 'nose':
            fails.append('%s: turned %.0f degrees from the art' % (name, abs(r['tilt'])))


def check(art, model, view, bars):
    """Hold every mark of one view to its bar; return the answer with a line for each that fails."""
    face, rows, fails = view['face'], {}, []
    for name, box in view['marks'].items():
        rows[name] = find(art, model, face, box)
    seen = {k: r for k, r in rows.items() if r['match'] >= bars['match']}
    for name in rows:
        if name not in seen:
            fails.append('%s: the model has nothing like the art here (likeness %.2f)' % (name, rows[name]['match']))
    whole = [float(np.median([r['at'][i] for r in seen.values()])) if seen else 0.0 for i in (0, 1)]
    if np.hypot(*whole) > bars['whole']:
        fails.append('the whole face sits %.1f%% of its width off the art' % (100 * np.hypot(*whole)))
    for name, r in list(seen.items()):
        if np.hypot(r['at'][0] - whole[0], r['at'][1] - whole[1]) > bars['move']:
            near = find(art, model, face, view['marks'][name], whole, 0.6 * bars['move'])
            if near['match'] >= max(bars['match'], r['match'] - 0.15):
                rows[name] = seen[name] = near
    judge_marks(bars, fails, seen, whole)
    return {'marks': rows, 'whole': whole, 'bars': bars, 'fails': fails, 'pass': bool(rows) and not fails}


def draw(art, model, view, answer, path):
    """Draw the art with its marks beside the model with where each was found (green holds, red fails)."""
    face, width = view['face'], 640
    pics = [face_crop(p, face, width, 0.2) for p in (art, model)]
    pens = [ImageDraw.Draw(p) for p in pics]
    size = Image.open(art).size
    k = width / ((face[2] - face[0]) * size[0])
    for name, box in view['marks'].items():
        px = [0.2 * width + (box[i] - face[i % 2]) * size[i % 2] * k for i in range(4)]
        pens[0].rectangle(px, outline=(60, 220, 255), width=2)
        r = answer['marks'][name]
        if r['at'] is None:
            continue
        bad = any(f.startswith(name + ':') for f in answer['fails'])
        cx, cy = (px[0] + px[2]) / 2 + r['at'][0] * width, (px[1] + px[3]) / 2 + r['at'][1] * width
        w, h = (px[2] - px[0]) * r['size'] / 2, (px[3] - px[1]) * r['size'] / 2
        pens[1].rectangle(px, outline=(60, 220, 255), width=1)
        pens[1].rectangle([cx - w, cy - h, cx + w, cy + h], outline=(240, 60, 60) if bad else (60, 230, 90), width=3)
        pens[1].text((cx - w + 3, cy - h + 2), '%s %.2f' % (name, r['match']), fill=(255, 255, 0))
    sheet = Image.new('RGB', (pics[0].width * 2 + 12, pics[0].height), (20, 16, 40))
    sheet.paste(pics[0], (0, 0))
    sheet.paste(pics[1], (pics[0].width + 12, 0))
    sheet.save(path)


def propose(art, face):
    """Return first marks for a face from its dark lines: eyes with the brows over them, the mouth, the nose between."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import facelike

    size = 256
    dark = facelike.features(facelike.crop(art, face, size)[0])
    marks = {}

    def add(name, cx, cy, w, h):
        """Keep one box, given in crop pixels, as fractions of the art."""
        at = [cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2]
        marks[name] = [
            round(face[i % 2] + max(0, min(size, at[i])) / size * (face[2 + i % 2] - face[i % 2]), 4) for i in range(4)
        ]

    eyes = []
    for name, low, high in (('l', 0.1, 0.45), ('r', 0.55, 0.9)):
        side = [
            p
            for p in facelike.patches(dark)
            if p[0] >= 0.0012 * dark.size and low <= p[1] / size <= high and p[2] <= 0.45 * size
        ]
        if not side:
            continue
        eye = max(side, key=lambda p: p[2])
        over = [p for p in side if eye[2] - p[2] > 0.06 * size]
        eyes.append(eye)
        add('eye_' + name, eye[1], eye[2], max(0.2 * size, 1.15 * eye[3]), max(0.13 * size, 1.15 * eye[4]))
        brow = max(over, key=lambda p: p[2]) if over else (0, eye[1], eye[2] - 0.14 * size, 0, 0)
        add('brow_' + name, brow[1], brow[2], max(0.24 * size, 1.1 * brow[3]), max(0.09 * size, 1.1 * brow[4]))
    mouth = facelike.mouth(dark)
    if mouth:
        add('mouth', mouth[1], mouth[2], max(0.2 * size, mouth[3] * 1.1), max(0.1 * size, mouth[4] * 1.2))
    if mouth and len(eyes) == 2:
        mid, top = (eyes[0][1] + eyes[1][1]) / 2, (eyes[0][2] + eyes[1][2]) / 2
        add('nose', mid, top + 0.62 * (mouth[2] - top), 0.2 * size, 0.2 * size)
    return marks


def read_marks(path, name):
    """Read one view's marks and refuse any that are not four fractions in order, or name no known feature."""
    view = json.load(open(path)).get(name)
    if not view or not view.get('marks'):
        raise ValueError('%s holds no marks for the %s view' % (path, name))
    for key, box in [('face', view.get('face')), *view['marks'].items()]:
        if key != 'face' and key not in NAMES:
            raise ValueError('no such feature: %s (one of %s)' % (key, ', '.join(NAMES)))
        if not isinstance(box, list) or len(box) != 4 or not (0 <= box[0] < box[2] <= 1 and 0 <= box[1] < box[3] <= 1):
            raise ValueError('%s: a box is four fractions, left, top, right, bottom' % key)
    return view


def face_painter():
    def paint(parts, path, light=1.0):
        """Draw the face with each part at its place, size and tilt."""
        im = Image.new('RGBA', (400, 400), (0, 0, 0, 0))
        ImageDraw.Draw(im).ellipse((90, 90, 310, 350), fill=(224, 172, 140, 255))
        for name, (x, y, k, tilt) in parts.items():
            tile = Image.new('RGBA', (120, 80), (0, 0, 0, 0))
            pen = ImageDraw.Draw(tile)
            if name.startswith('eye'):
                pen.ellipse((60 - 24 * k, 40 - 13 * k, 60 + 24 * k, 40 + 13 * k), fill=(245, 245, 240, 255))
                pen.ellipse((60 - 10 * k, 40 - 10 * k, 60 + 10 * k, 40 + 10 * k), fill=(70, 40, 20, 255))
            elif name.startswith('brow'):
                pen.rounded_rectangle((60 - 30 * k, 34, 60 + 30 * k, 46), 5, fill=(80, 50, 35, 255))
            elif name == 'nose':
                pen.ellipse((60 - 14 * k, 40 - 16 * k, 60 + 14 * k, 40 + 16 * k), fill=(204, 118, 98, 255))
            else:
                pen.ellipse((60 - 36 * k, 40 - 10 * k, 60 + 36 * k, 40 + 10 * k), fill=(140, 40, 45, 255))
            tile = tile.rotate(-tilt, resample=Image.BICUBIC)
            im.alpha_composite(tile, (round(x - 60), round(y - 40)))
        a = np.asarray(im).astype(float)
        a[..., :3] *= light * np.linspace(1.1, 0.8, 400)[None, :, None] if not math.isclose(light, 1.0) else 1.0
        Image.fromarray(a.clip(0, 255).astype('uint8'), 'RGBA').save(path)

    return paint


def self_test():
    """Draw a face, move, shrink, tilt and drop its features one at a time, and see that each is named and no other."""
    import tempfile

    base = {
        'eye_l': (150, 190, 1, 0),
        'eye_r': (250, 190, 1, 0),
        'brow_l': (150, 150, 1, -6),
        'brow_r': (250, 150, 1, 6),
        'nose': (200, 235, 1, 0),
        'mouth': (200, 290, 1, 0),
    }

    paint = face_painter()

    half = {'eye': (26, 15), 'brow': (32, 11), 'nose': (17, 19), 'mouth': (38, 13)}
    marks = {}
    for name, (x, y, _, _) in base.items():
        w, h = half[name.split('_')[0]]
        marks[name] = [(x - w) / 400, (y - h) / 400, (x + w) / 400, (y + h) / 400]
    view = {'face': [90 / 400, 100 / 400, 310 / 400, 350 / 400], 'marks': marks}
    cases = [
        ('the same face in another light', {}, None, 0.85),
        ('an eye 9% across', {'eye_l': (170, 190, 1, 0)}, 'eye_l', 1.0),
        ('a mouth 10% low', {'mouth': (200, 312, 1, 0)}, 'mouth', 1.0),
        ('a brow turned 24 degrees', {'brow_r': (250, 150, 1, 30)}, 'brow_r', 1.0),
        ('a mouth half as big', {'mouth': (200, 290, 0.55, 0)}, 'mouth', 1.0),
        ('no brow', {'brow_l': None}, 'brow_l', 1.0),
    ]
    bad = 0
    with tempfile.TemporaryDirectory() as tmp:
        art, model = os.path.join(tmp, 'art.png'), os.path.join(tmp, 'model.png')
        paint(base, art)
        for what, change, want, light in cases:
            paint({k: v for k, v in {**base, **change}.items() if v}, model, light)
            fails = check(art, model, view, BARS)['fails']
            named = {f.split(':')[0] for f in fails}
            ok = named == ({want} if want else set())
            bad += not ok
            print('%s %s: %s' % ('ok  ' if ok else 'FAIL', what, '; '.join(fails) or 'holds'))
    return 1 if bad else 0


def check_face(argv, name):
    if len(argv) < 3 or not flag(argv, '--marks'):
        print(__doc__)
        return 2
    art, model, out = argv[:3]
    try:
        view = read_marks(flag(argv, '--marks'), name)
    except (OSError, ValueError) as why:
        print('facemarks: %s' % why)
        return 2
    bars = {k: float(flag(argv, '--' + k, v)) for k, v in BARS.items()}
    answer = check(art, model, view, bars)
    os.makedirs(out, exist_ok=True)
    draw(art, model, view, answer, os.path.join(out, 'facemarks-%s.png' % name))
    with open(os.path.join(out, 'facemarks-%s.json' % name), 'w') as f:
        json.dump(answer, f, indent=1)
    if '--json' in argv:
        print(json.dumps(answer))
        return 0 if answer['pass'] else 1
    for key, r in answer['marks'].items():
        if 'moved' in r:
            print(
                '%-7s like %.2f, moved %.1f%%, size %.0f%%, turned %.0f'
                % (key, r['match'], 100 * r['moved'], 100 * r['size'], r['tilt'])
            )
    for f in answer['fails']:
        print('FAIL %s' % f)
    print('PASS' if answer['pass'] else 'FAIL: %d of the face marks are off the art' % len(answer['fails']))
    return 0 if answer['pass'] else 1


def main(argv):
    """Run the self-test, propose marks, or check one view of a model."""
    if '--self-test' in argv:
        return self_test()
    name = flag(argv, '--view', 'front')
    if '--propose' in argv:
        if not flag(argv, '--box'):
            print('facemarks: --propose needs --box, the face on the art: brows to chin, ear to ear')
            return 2
        path, face = flag(argv, '--propose'), [float(v) for v in flag(argv, '--box').split(',')]
        doc = json.load(open(path)) if os.path.exists(path) else {}
        doc[name] = {'face': face, 'marks': propose(argv[0], face)}
        if not doc[name]['marks']:
            print('facemarks: no eyes or mouth stood out; mark them by hand')
            return 1
        with open(path, 'w') as f:
            json.dump(doc, f, indent=1)
        same = {'marks': {k: {'at': (0, 0), 'size': 1, 'match': 1} for k in doc[name]['marks']}, 'fails': []}
        draw(argv[0], argv[0], doc[name], same, path + '.png')
        print('facemarks: wrote %s (%s); look at %s.png and correct it' % (path, ', '.join(doc[name]['marks']), path))
        return 0
    return check_face(argv, name)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
