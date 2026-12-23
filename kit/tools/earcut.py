import sys
import numpy as np
from PIL import Image

p, H, z0, half = sys.argv[1], float(sys.argv[2]), float(sys.argv[3]), float(sys.argv[4])
a = np.asarray(Image.open(p).convert('RGBA')).copy()
m = a[..., 3] > 128
ys, xs = np.nonzero(m)
bot = ys.max()
s = (bot - ys.min()) / H
r1 = int(bot - z0 * s)
cx = np.median(xs[(ys > r1 - 0.03 * s) & (ys < r1 + 0.03 * s)])
x = np.arange(m.shape[1])
out = np.abs(x - cx) > half * s
n = (m[:r1] & out[None]).sum()
a[:r1, out, 3] = 0
print('ears: %d pixels cut above %.2f m, centre %.0f' % (n, z0, cx))
Image.fromarray(a).save(p)
