import sys
import numpy as np
from PIL import Image, ImageFilter

a = sys.argv[1:]
src, dst = a[0], a[1]
grow = float(a[a.index('--grow') + 1]) if '--grow' in a else 1.12
fe = float(a[a.index('--feather') + 1]) if '--feather' in a else 3.0
fill = (
    '--fill' in a
)
eyes = [[float(q) for q in s.split(',')] for s in a[2:] if s.count(',') == 3]
im = Image.open(src).convert('RGBA')
px = np.array(im).astype(float)
H, W = px.shape[:2]
yy, xx = np.mgrid[0:H, 0:W]
mask = np.zeros((H, W), float)
for x, y, hw, hh in eyes:
    d = ((xx - x) / (hw * grow)) ** 2 + ((yy - y) / (hh * grow)) ** 2
    ring = (d > 1.3) & (d < 2.6) & (px[..., 3] > 200)
    col = (
        (np.median(px[ring][:, :3], axis=0) if fill else np.percentile(px[ring][:, :3], 10, axis=0) * 0.5)
        if ring.any()
        else np.array([20.0, 18.0, 18.0])
    )
    e = np.zeros((H, W), float)
    e[d <= 1] = 1
    e = np.array(Image.fromarray((e * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(fe))) / 255.0
    px[..., :3] = px[..., :3] * (1 - e[..., None]) + col * e[..., None]
    mask = np.maximum(mask, e)
Image.fromarray(px.clip(0, 255).astype(np.uint8)).save(dst)
print('eyesockets: %s, %d eyes darkened (%.0f px)' % (dst, len(eyes), (mask > 0.5).sum()))
