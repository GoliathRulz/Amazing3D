import sys
import numpy as np
from PIL import Image

src, out, H, side, zc, zt, gap = (
    sys.argv[1],
    sys.argv[2],
    float(sys.argv[3]),
    sys.argv[4],
    float(sys.argv[5]),
    float(sys.argv[6]),
    float(sys.argv[7]),
)
zw = float(sys.argv[8]) if len(sys.argv) > 8 else 1.0
a = np.asarray(Image.open(src).convert('RGBA')).copy()
m = a[..., 3] > 128
ys, xs = np.nonzero(m)
bot = ys.max()
s = (bot - ys.min()) / H
W = m.shape[1]


def runs(row):
    d = np.diff(np.r_[0, row.astype(int), 0])
    return list(zip(np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]))


cx = np.mean(
    [
        np.mean(max(runs(m[r]), key=lambda q: q[1] - q[0]))
        for r in range(int(bot - (zw + 0.03) * s), int(bot - (zw - 0.03) * s))
    ]
)
print('middle %.1f px, %.0f px a metre' % (cx, s))
X = np.arange(W)
clean = (X > cx) if side == 'R' else (X < cx)
other = ~clean
rc = bot - zc * s
cut = 0
for r in range(int(np.ceil(rc)), bot + 1):
    xm = np.round(2 * cx - X).astype(int)
    ok = (xm >= 0) & (xm < W)
    src_ = np.zeros(W, bool)
    src_[ok] = m[r, xm[ok]]
    new = m[r].copy()
    new[other] = src_[other]
    g = 0.5 * gap * s * ((r - rc) / max(bot - rc, 1)) ** 0.5
    new[np.abs(X - cx) < g] = False
    cut += (m[r] & ~new).sum()
    a[r, ~new, 3] = 0
    fill = new & ~m[r] | (new & other)
    a[r, fill, :3] = a[r, np.clip(xm[fill], 0, W - 1), :3]
    a[r, new, 3] = 255
for r in range(int(bot - zt * s), int(np.ceil(rc))):
    rs = [q for q in runs(m[r]) if (q[0] < cx < q[1])]
    if not rs:
        continue
    b0, b1 = rs[0]
    edge = 2 * cx - (b1 if side == 'R' else b0)
    far = 0.15 * s
    drop = m[r] & (((X < edge - 2) & (X > edge - far)) if side == 'R' else ((X > edge + 2) & (X < edge + far)))
    cut += drop.sum()
    a[r, drop, 3] = 0
print('cut %d pixels' % cut)
Image.fromarray(a).save(out)
