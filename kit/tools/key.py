"""key.py - lift a painted view off its chroma key and trim it: python3 key.py in.png out.png [--key green|magenta] [--split a,b,c]

Part of the Character Rig Kit (views.mjs calls it). The image models never paint a perfectly flat key, so the backdrop is
found by flood fill from the frame's edges through pixels that lean toward the key's hue, plus any pixel that is
unmistakably key (a gap between an arm and the body the fill cannot reach). A soft band turns the edge into alpha, the
key's spill is pulled out of the kept pixels, and the picture is trimmed to the character with a small margin.
With --split, a turnaround sheet (several views side by side) is cut into one file per view, left to right, named
<out stem>-<name>.png: the figures are the largest connected pieces, each keeping the small pieces nearest it.
Needs Pillow and numpy."""

import sys
from collections import deque
import numpy as np
from PIL import Image


def main():
    a = sys.argv[1:]
    if len(a) < 2 or '--help' in a:
        print(__doc__.splitlines()[0])
        sys.exit(0 if '--help' in a else 2)
    src, out = a[0], a[1]
    key = a[a.index('--key') + 1] if '--key' in a else 'green'
    if key not in ('green', 'magenta'):
        print('--key is green or magenta')
        sys.exit(2)
    im = np.asarray(Image.open(src).convert('RGB')).astype(np.float32)
    r, g, b = im[..., 0], im[..., 1], im[..., 2]
    lean = g - np.maximum(r, b) if key == 'green' else np.minimum(r, b) - g
    h, w = lean.shape
    bg = np.zeros((h, w), bool)
    q = deque()
    for y in range(h):
        for x in (0, w - 1):
            if lean[y, x] > 40:
                bg[y, x] = True
                q.append((y, x))
    for x in range(w):
        for y in (0, h - 1):
            if lean[y, x] > 40 and not bg[y, x]:
                bg[y, x] = True
                q.append((y, x))
    while q:
        y, x = q.popleft()
        for yy, xx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
            if (
                0 <= yy < h
                and 0 <= xx < w
                and not bg[yy, xx]
                and lean[yy, xx] > 40
                and abs(lean[yy, xx] - lean[y, x]) < 60
            ):
                bg[yy, xx] = True
                q.append((yy, xx))
    bg |= lean > 120
    alpha = np.where(bg, 0.0, 1.0)
    edge = ~bg & (np.roll(bg, 1, 0) | np.roll(bg, -1, 0) | np.roll(bg, 1, 1) | np.roll(bg, -1, 1))
    alpha[edge] = np.clip(1.0 - (lean[edge] - 10) / 60.0, 0.0, 1.0)
    o = im.copy()
    if key == 'green':
        o[..., 1] = np.minimum(g, np.maximum(r, b) + 10)
    else:
        excess = np.clip(np.minimum(r, b) - (g + 10), 0, None)
        o[..., 0] = r - excess
        o[..., 2] = b - excess
    rgba = np.dstack([o.clip(0, 255), (alpha * 255)]).astype(np.uint8)
    ys, xs = np.nonzero(alpha > 0.5)
    if not len(ys):
        print(f'{src}: nothing left after the key')
        sys.exit(1)
    pad = 8
    if '--split' in a:
        names = a[a.index('--split') + 1].split(',')
        fg = alpha > 0.5
        lab = np.zeros((h, w), np.int32)
        sizes = [0]
        n_ = 0
        for y0_, x0_ in zip(*np.nonzero(fg)):
            if lab[y0_, x0_]:
                continue
            n_ += 1
            lab[y0_, x0_] = n_
            q = deque([(y0_, x0_)])
            c = 0
            while q:
                y, x = q.popleft()
                c += 1
                for yy in (y - 1, y, y + 1):
                    for xx in (x - 1, x, x + 1):
                        if 0 <= yy < h and 0 <= xx < w and fg[yy, xx] and not lab[yy, xx]:
                            lab[yy, xx] = n_
                            q.append((yy, xx))
            sizes.append(c)
        order = sorted(range(1, n_ + 1), key=lambda i: -sizes[i])
        big = order[: len(names)]
        if len(big) == len(names) and sizes[big[-1]] > 0.2 * sizes[big[0]]:
            cx = {i: np.nonzero(lab == i)[1].mean() for i in order if sizes[i] >= 50}
            big.sort(key=lambda i: cx[i])
            own = {i: [i] for i in big}
            for i in cx:
                if i not in own:
                    own[min(big, key=lambda b: abs(cx[b] - cx[i]))].append(i)
            masks = [np.isin(lab, own[b]) for b in big]
        else:
            print(f'{src}: found {len(big)} separate figures, wanted {len(names)}: cutting equal columns')
            n = len(names)
            masks = []
            for i in range(n):
                m_ = np.zeros((h, w), bool)
                m_[:, w * i // n : w * (i + 1) // n] = True
                masks.append(m_)
        stem = out[:-4] if out.endswith('.png') else out
        for m_, nm in zip(masks, names):
            part = rgba.copy()
            part[~m_, 3] = 0
            rows = part[..., 3].max(1) > 127
            bands = []
            y = 0
            while y < len(rows):
                if rows[y]:
                    b0 = y
                    while y < len(rows) and rows[y]:
                        y += 1
                    if bands and b0 - bands[-1][1] < 6:
                        bands[-1] = (bands[-1][0], y)
                    else:
                        bands.append((b0, y))
                y += 1
            keep = max(bands, key=lambda r: r[1] - r[0])
            part[: keep[0], :, 3] = 0
            part[keep[1] :, :, 3] = 0
            ys, xs = np.nonzero(part[..., 3] > 127)
            cut = part[max(0, ys.min() - pad) : ys.max() + pad, max(0, xs.min() - pad) : xs.max() + pad]
            Image.fromarray(cut).save(f'{stem}-{nm}.png')
            print(f'keyed  {src} -> {stem}-{nm}.png ({cut.shape[1]}x{cut.shape[0]})')
        return
    y0, y1, x0, x1 = max(0, ys.min() - pad), min(h, ys.max() + pad), max(0, xs.min() - pad), min(w, xs.max() + pad)
    Image.fromarray(rgba[y0:y1, x0:x1]).save(out)
    print(f'keyed  {src} -> {out} ({x1 - x0}x{y1 - y0})')


if __name__ == '__main__':
    main()
