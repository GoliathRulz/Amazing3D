"""key.py - lift a painted view off its chroma key and trim it: python3 key.py in.png out.png [--key green|magenta] [--split a,b,c]

Part of the Character Rig Kit (views.mjs calls it). The image models never paint a perfectly flat key, so the backdrop is
found by flood fill from the frame's edges through pixels that lean toward the key's hue, plus any pixel that is
unmistakably key (a gap between an arm and the body the fill cannot reach). A soft band turns the edge into alpha, the
key's spill is pulled out of the kept pixels, and the picture is trimmed to the character with a small margin.
With --split, a turnaround sheet (several views side by side) is cut into one file per view, left to right, named
<out stem>-<name>.png: the figures are the largest connected pieces, each keeping the small pieces nearest it. A ground
line drawn under all of them is taken away first when it joins them. Figures that still touch are never cut apart: it
exits 3 and writes nothing, and the caller paints each view by itself (L1334).
Needs Pillow and numpy."""

import sys
from collections import deque
import numpy as np
from PIL import Image


def label_row(fg, h, lab, n, q, w, x, yy):
    for xx in (x - 1, x, x + 1):
        if 0 <= yy < h and 0 <= xx < w and fg[yy, xx] and not lab[yy, xx]:
            lab[yy, xx] = n
            q.append((yy, xx))


def pieces(fg):
    """Number the connected pieces of a mask, corners included: the numbered picture, and each piece's size by number."""
    h, w = fg.shape
    lab = np.zeros((h, w), np.int32)
    sizes = [0]
    for y0, x0 in zip(*np.nonzero(fg)):
        if lab[y0, x0]:
            continue
        n = len(sizes)
        lab[y0, x0] = n
        q = deque([(y0, x0)])
        c = 0
        while q:
            y, x = q.popleft()
            c += 1
            for yy in (y - 1, y, y + 1):
                label_row(fg, h, lab, n, q, w, x, yy)
        sizes.append(c)
    return lab, sizes


def apart(sizes, n):
    """Whether the sheet holds n separate figures of like size (sizes from pieces())."""
    top = sorted(sizes[1:], reverse=True)[:n]
    return len(top) == n and top[-1] > 0.2 * top[0]


def runs(m, n):
    """The parts of a mask that lie in a run of at least n pixels down each column."""
    c = np.cumsum(np.vstack([np.zeros((1, m.shape[1]), int), m]), 0)
    if len(m) < n:
        return np.zeros_like(m)
    full = c[n:] - c[:-n] == n
    s = np.cumsum(np.vstack([np.zeros((1, m.shape[1]), int), full]), 0)
    y = np.arange(len(m))
    return s[np.minimum(y + 1, len(full))] - s[np.clip(y - n + 1, 0, len(full))] > 0


def ground_line(fg):
    """A thin level line the figures stand on: up to 8 pixels thick, in runs of a fortieth of the sheet or more."""
    thin = fg & ~runs(fg, 9)
    thin |= np.roll(thin, 1, 0) | np.roll(thin, -1, 0)
    line = runs(thin.T, max(20, fg.shape[1] // 40)).T
    return line | np.roll(line, 1, 0) | np.roll(line, -1, 0)


def self_test():
    """Three figures split, also on one ground line; two that touch are refused, not sliced."""
    import os
    import subprocess
    import tempfile

    sheet = np.zeros((300, 600, 3), np.uint8)
    sheet[:] = (0, 255, 0)
    for x in (60, 260, 460):
        sheet[40:260, x : x + 80] = (150, 90, 60)
    line, touch = sheet.copy(), sheet.copy()
    line[260:263, 20:580] = 20
    touch[100:140, 140:260] = (150, 90, 60)
    bad = []
    with tempfile.TemporaryDirectory() as d:
        for name, im, want in (('plain', sheet, 0), ('line', line, 0), ('touch', touch, 3)):
            f = os.path.join(d, name)
            Image.fromarray(im).save(f + '-in.png')
            cmd = [sys.executable, os.path.abspath(__file__), f + '-in.png', f + '.png', '--split', 'a,b,c']
            code = subprocess.run(cmd, stdout=subprocess.DEVNULL, check=False).returncode
            made = [f'{f}-{v}.png' for v in 'abc' if os.path.exists(f'{f}-{v}.png')]
            wide = [Image.open(m).width for m in made]
            if code != want or len(made) != (0 if want else 3) or any(abs(q - 96) > 4 for q in wide):
                bad.append(f'{name}: exit {code}, widths {wide}')
    print('key: self-test ' + ('FAIL: ' + '; '.join(bad) if bad else 'pass'))
    return 1 if bad else 0


def keep_figure_band(h, m_, nm, part, src, w):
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
    at = np.nonzero(m_[keep[0] : keep[1]].any(0))[0]
    if at[0] == 0 or at[-1] == w - 1 or keep[0] == 0 or keep[1] == h:
        print(f'{src}: the {nm} view runs off the sheet: what is missing cannot be scored, ask for a new one')
    part[: keep[0], :, 3] = 0
    part[keep[1] :, :, 3] = 0


def flood_screen(bg, h, lean, q, w):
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


def join_nearest(big, cx, own):
    for i in cx:
        if i not in own:
            own[min(big, key=lambda b: abs(cx[b] - cx[i]))].append(i)


def seed_sides(bg, lean, q, w, y):
    for x in (0, w - 1):
        if lean[y, x] > 40:
            bg[y, x] = True
            q.append((y, x))


def check_arguments(a):
    if '--self-test' in a:
        sys.exit(self_test())
    if len(a) < 2 or '--help' in a:
        print(__doc__.splitlines()[0])
        sys.exit(0 if '--help' in a else 2)


def check_key(key):
    if key not in ('green', 'magenta'):
        print('--key is green or magenta')
        sys.exit(2)


def check_not_empty(src, ys):
    if not len(ys):
        print(f'{src}: nothing left after the key')
        sys.exit(1)


def main():
    a = sys.argv[1:]
    check_arguments(a)
    src, out = a[0], a[1]
    key = a[a.index('--key') + 1] if '--key' in a else 'green'
    check_key(key)
    im = np.asarray(Image.open(src).convert('RGB')).astype(np.float32)
    r, g, b = im[..., 0], im[..., 1], im[..., 2]
    lean = g - np.maximum(r, b) if key == 'green' else np.minimum(r, b) - g
    h, w = lean.shape
    bg = np.zeros((h, w), bool)
    q = deque()
    for y in range(h):
        seed_sides(bg, lean, q, w, y)
    flood_screen(bg, h, lean, q, w)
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
    check_not_empty(src, ys)
    pad = 8
    if '--split' in a:
        names = a[a.index('--split') + 1].split(',')
        fg = alpha > 0.5
        lab, sizes = pieces(fg)
        if not apart(sizes, len(names)):
            fg &= ~ground_line(fg)
            alpha[~fg] = 0
            rgba[~fg, 3] = 0
            lab, sizes = pieces(fg)
        order = sorted(range(1, len(sizes)), key=lambda i: -sizes[i])
        big = order[: len(names)]
        if apart(sizes, len(names)):
            cx = {i: np.nonzero(lab == i)[1].mean() for i in order if sizes[i] >= 50}
            big.sort(key=lambda i: cx[i])
            own = {i: [i] for i in big}
            join_nearest(big, cx, own)
            masks = [np.isin(lab, own[b]) for b in big]
        else:
            print(f'{src}: the {len(names)} figures touch each other: not split, paint each view by itself')
            sys.exit(3)
        stem = out[:-4] if out.endswith('.png') else out
        for m_, nm in zip(masks, names):
            part = rgba.copy()
            part[~m_, 3] = 0
            keep_figure_band(h, m_, nm, part, src, w)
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
