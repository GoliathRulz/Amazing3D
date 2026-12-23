import sys
import numpy as np
from PIL import Image

src, out, H, z0, z1, side = (
    sys.argv[1],
    sys.argv[2],
    float(sys.argv[3]),
    float(sys.argv[4]),
    float(sys.argv[5]),
    sys.argv[6],
)
a = np.asarray(Image.open(src).convert('RGBA')).copy()
m = a[..., 3] > 128
ys, xs = np.nonzero(m)
bot = ys.max()
s = (bot - ys.min()) / H
r0, r1 = int(bot - z1 * s), int(bot - z0 * s)
hip = [r for r in range(int(bot - 0.80 * s), int(bot - 0.74 * s))]
cx = np.mean([(np.nonzero(m[r])[0].min() + np.nonzero(m[r])[0].max()) / 2 for r in hip])
print('hips middle', cx)


def runs(row):
    d = np.diff(np.r_[0, row.astype(int), 0])
    return list(zip(np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]))


W = m.shape[1]
cut = 0
for r in range(r0, r1):
    rs = (
        [q for q in runs(m[r]) if (q[0] + q[1]) / 2 > cx]
        if side == 'R'
        else [q for q in runs(m[r]) if (q[0] + q[1]) / 2 < cx]
    )
    if not rs:
        continue
    b0, b1 = max(rs, key=lambda q: q[1] - q[0])
    k = np.zeros(W, bool)
    k[b0:b1] = True
    xm = np.nonzero(k)[0]
    xo = np.round(2 * cx - xm).astype(int)
    xo = xo[(xo >= 0) & (xo < W)]
    k[xo] = True
    drop = m[r] & ~k
    cut += drop.sum()
    a[r, drop, 3] = 0
    other = k & (
        (np.arange(W) < cx) if side == 'R' else (np.arange(W) > cx)
    )
    a[r, other, 3] = 255
    a[r, other, :3] = a[r, np.clip(np.round(2 * cx - np.nonzero(other)[0]).astype(int), 0, W - 1), :3]
print('cut %d pixels' % cut)
Image.fromarray(a).save(out)
if len(sys.argv) > 7:
    zc = float(sys.argv[7])
    a2 = np.asarray(Image.open(out)).copy()
    m2 = a2[..., 3] > 128
    rr = int(bot - z1 * s) + 3
    row = np.nonzero(m2[rr])[0]
    g0 = (
        min(abs(row[row < cx].max() - cx), abs(row[row > cx].min() - cx))
        if (row < cx).any() and (row > cx).any()
        else 0
    )
    print('gap at z1 %.1f px' % g0)
    n = 0
    for r in range(int(np.ceil(bot - zc * s)), rr):
        g = g0 * ((r - (bot - zc * s)) / (rr - (bot - zc * s))) ** 0.5 if r >= bot - zc * s else 0.0
        x0, x1 = int(np.ceil(cx - g)), int(np.floor(cx + g)) + 1
        n += m2[r, x0:x1].sum()
        a2[r, x0:x1, 3] = 0
    print('wedge cut %d pixels' % n)
    Image.fromarray(a2).save(out)
