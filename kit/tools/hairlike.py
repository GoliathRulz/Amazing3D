"""tools/hairlike.py - how like the art a person's hair is from the front (L1415), with the hair on: every face check
renders the head with its hair hidden and cuts the art's hair out, so a hair cap with dark blotches, a hairline set
far too high and no loose strands passed every check at 0.95 or more.

    python3 tools/hairlike.py <art.png> <art_marks.json> <art_seg.npz> <render.png> <render_marks.json>
        <render_seg.npz> <out_dir> [--box x0,y0,x1,y1] [--bar 0.95]

--box is the art's front view on a sheet of several (pixels): the rest of the sheet is left out. The marks are tools/mpmarks.py's 478 points; the seg files tools/hairseg.py's classes and hair confidence. The
render is rig/tunerender.py's front with HAIR=1; its own hair mask, <render>-hair.png beside it, is used for the
render's hair when there (L1422). Both pictures are scaled so their outer eye corners lie the same
distance apart and cut to one square about the eyes (the frame's top above the crown, its sides past the ears).
Flow: four parts, each 1 when it matches the art:
  hair shape: the hair masks' overlap (intersection over union), with the hair's band out to the shoulders;
  hairline: the face skin's top at the middle of the brow, over the eye line to chin height, against the art's;
  hair colour: the hair's median colour against the art's (Lab difference);
  grey patches: the share of the hair with no colour (GREY_SPAN), past the art's own share (L1416);
  hair over face: the share of the art's face skin the render's hair covers, past the art's own (L1437).
Only where both pictures have pixels counts (a tail below the render's frame is not held against it).
Writes out_dir/hair.json ({"parts": {...}, "bar": b, "colour_art", "colour_render": the medians, sRGB}) and out_dir/hair.png (art and render, masks drawn) and prints
the parts. Exit 0 when every part reaches the bar, 1 when one does not, 2 when a file is missing.

Works with: rig/tunerender.py (HAIR=1), tools/mpmarks.py, tools/hairseg.py, tools/facemake.py (the gate).
"""

import json
import os
import sys

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from frontcheck import lab

SIZE = 800
CORNER_SPAN, EYE_ROW = 0.22, 0.42
HAIR_CUT = 0.5
HAIR_MASK_CUT = 127
CHIN, BROW_MID = 152, 9
HAIRLINE_K = 4.0
COLOUR_DE = 50.0
GREY_SPAN, GREY_K = 30.0, 5.0
COVER_K = 5.0


def frame(marks):
    """The points, and the scale and corner that put the outer eye corners where the square wants them."""
    P = np.array(json.load(open(marks))['pts'], dtype=float)[:, :2]
    a, b = P[33], P[263]
    s = SIZE * CORNER_SPAN / max(np.linalg.norm(b - a), 1e-6)
    m = (a + b) / 2
    return P, s, (m[0] * s - SIZE / 2, m[1] * s - SIZE * EYE_ROW)


def square(im, s, corner, resample=Image.LANCZOS):
    """The picture scaled by s and cut to the square at the corner (outside the picture is black, alpha 0)."""
    im = im.resize((max(1, int(im.size[0] * s)), max(1, int(im.size[1] * s))), resample)
    out = Image.new(im.mode, (SIZE, SIZE))
    out.paste(im, (-int(corner[0]), -int(corner[1])))
    return out


def masks(seg, s, corner):
    """The hair and face skin masks of a seg file, cut to the square."""
    d = np.load(seg)
    hair = Image.fromarray((np.squeeze(d['hair']) > HAIR_CUT).astype(np.uint8) * 255)
    face = Image.fromarray((np.squeeze(d['cat']) == 3).astype(np.uint8) * 255)
    return (np.asarray(square(m, s, corner, Image.NEAREST)) > 127 for m in (hair, face))


def hairline(face, P, s, corner):
    """The face skin's top at the middle of the brow, as a share of the eye line to chin height above the eye line."""
    q = (P - [corner[0] / s, corner[1] / s]) * s
    x, eye, chin = int(q[BROW_MID, 0]), (q[33, 1] + q[263, 1]) / 2, q[CHIN, 1]
    cols = face[:, max(0, x - 6) : x + 7].any(1)
    top = int(np.argmax(cols)) if cols.any() else int(eye)
    return (eye - top) / max(chin - eye, 1.0)


def score_hair(argv, bar, pos):
    out = pos[6]
    os.makedirs(out, exist_ok=True)
    pics, hairs, lines, seen, faces = [], [], [], [], []
    box = [int(v) for v in argv[argv.index('--box') + 1].split(',')] if '--box' in argv else None
    for k, (pic, mk, seg) in enumerate((pos[0:3], pos[3:6])):
        P, s, corner = frame(mk)
        whole = Image.open(pic).convert('RGB')
        keep = Image.new('L', whole.size, 255)
        if box and k == 0:
            keep = Image.new('L', whole.size, 0)
            keep.paste(255, tuple(box))
        im = np.asarray(square(whole, s, corner)).astype(float)
        inside = np.asarray(square(keep, s, corner, Image.NEAREST)) > 127
        hair, face = masks(seg, s, corner)
        own = pic[: -len('.png')] + '-hair.png'
        if k == 1 and os.path.exists(own):
            alpha = Image.open(own).convert('RGBA').getchannel('A')
            hair = (np.asarray(square(alpha, s, corner, Image.NEAREST)) > HAIR_MASK_CUT) & np.asarray(
                square(Image.new('L', alpha.size, 255), s, corner, Image.NEAREST)
            ).astype(bool)
        hair, face = hair & inside, face & inside
        im[~inside] = 0
        seen.append(inside & (np.asarray(square(Image.new('L', whole.size, 255), s, corner, Image.NEAREST)) > 127))
        pics.append(im)
        hairs.append(hair)
        lines.append(hairline(face, P, s, corner))
        faces.append(face)
    both = seen[0] & seen[1]
    (ia, ir), (ha, hr) = pics, [h & both for h in hairs]
    if not ha.any() or not hr.any():
        same = float(ha.any() == hr.any())
        parts = {
            'hair shape': same,
            'hairline': same,
            'hair colour': same,
            'grey patches': same,
            'hair over face': same,
        }
    else:
        grey = [float((np.ptp(im[h], 1) < GREY_SPAN).mean()) for im, h in ((ia, ha), (ir, hr))]
        skin = faces[0] & both
        cover = [float((h & skin).sum() / max(skin.sum(), 1)) for h in (ha, hr)]
        de = float(np.linalg.norm(lab(np.median(ia[ha], 0)) - lab(np.median(ir[hr], 0))))
        parts = {
            'hair shape': float((ha & hr).sum() / (ha | hr).sum()),
            'hairline': max(0.0, 1 - HAIRLINE_K * abs(lines[1] - lines[0])),
            'hair colour': max(0.0, 1 - de / COLOUR_DE),
            'grey patches': max(0.0, 1 - GREY_K * max(0.0, grey[1] - grey[0])),
            'hair over face': max(0.0, 1 - COVER_K * max(0.0, cover[1] - cover[0])),
        }
    parts = {k: round(v, 3) for k, v in parts.items()}
    sheet = Image.new('RGB', (SIZE * 2, SIZE))
    for i, (im, h) in enumerate(zip(pics, hairs)):
        p = Image.fromarray(im.astype(np.uint8))
        edge = h ^ np.roll(h, 1, 0) | h ^ np.roll(h, 1, 1)
        a = np.asarray(p).copy()
        a[edge] = (0, 255, 255)
        sheet.paste(Image.fromarray(a), (i * SIZE, 0))
    ImageDraw.Draw(sheet).text((10, 10), 'art | render: ' + ', '.join('%s %.2f' % kv for kv in parts.items()))
    sheet.save(os.path.join(out, 'hair.png'))
    with open(os.path.join(out, 'hair.json'), 'w', encoding='utf-8') as fo:
        med = [np.median(im[h], 0).round(1).tolist() if h.any() else [0.0, 0.0, 0.0] for im, h in zip(pics, hairs)]
        json.dump(
            {'parts': parts, 'bar': bar, 'hairline': [round(v, 3) for v in lines]}
            | dict(zip(('colour_art', 'colour_render'), med)),
            fo,
        )
    print('hairlike: ' + ', '.join('%s %.3f' % kv for kv in parts.items()))
    return 0 if min(parts.values()) >= bar else 1


def main(argv):
    """Reads the arguments, scores the hair and writes the answers."""
    pos = [
        x for i, x in enumerate(argv) if not x.startswith('--') and (i == 0 or argv[i - 1] not in ('--bar', '--box'))
    ]
    if len(pos) != 7:
        print(
            'usage: hairlike.py <art.png> <art_marks.json> <art_seg.npz> <render.png> <render_marks.json> '
            '<render_seg.npz> <out_dir> [--box x0,y0,x1,y1] [--bar 0.95]'
        )
        return 2
    for f in pos[:6]:
        if not os.path.exists(f):
            print('hairlike: no file %s' % f)
            return 2
    bar = float(argv[argv.index('--bar') + 1]) if '--bar' in argv else 0.95
    return score_hair(argv, bar, pos)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
