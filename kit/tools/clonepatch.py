import sys
import numpy as np
from PIL import Image

a = sys.argv[1:]
im = np.asarray(Image.open(a[0]).convert('RGBA')).astype(float)
cx, cy, rx, ry, dx, dy = [float(v) for v in a[2:8]]
fe = float(a[8]) if len(a) > 8 else 0.25
H, W = im.shape[:2]
Y, X = np.mgrid[:H, :W]
r = np.sqrt(((X - cx) / rx) ** 2 + ((Y - cy) / ry) ** 2)
w = np.clip((1 - r) / fe, 0, 1)[..., None]
src = np.roll(np.roll(im, -int(dy), 0), -int(dx), 1)
out = im * (1 - w) + src * w
Image.fromarray(out.clip(0, 255).astype(np.uint8)).save(a[1])
print('clonepatch: %d px replaced' % (w[..., 0] > 0).sum())
