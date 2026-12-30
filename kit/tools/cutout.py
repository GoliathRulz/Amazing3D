import argparse
import os
import numpy as np
from PIL import Image
from scipy import ndimage

ap = argparse.ArgumentParser()
ap.add_argument('carve')
ap.add_argument('out')
for v in ('front', 'side', 'back'):
    ap.add_argument('--' + v, default=None)
ap.add_argument('--edge', type=int, default=3, help='pixels of the figure edge that take the colour from further in')
A = ap.parse_args()
os.makedirs(A.out, exist_ok=True)
for f in os.listdir(A.carve):
    d = os.path.join(A.out, f)
    if not os.path.exists(d):
        os.symlink(os.path.abspath(os.path.join(A.carve, f)), d)
for v in ('front', 'side', 'back'):
    src = getattr(A, v)
    cp = os.path.join(A.carve, v + '.png')
    if not src or not os.path.exists(cp):
        continue
    a = np.asarray(Image.open(src).convert('RGBA'))
    c = np.asarray(Image.open(cp).convert('RGB')).astype(int)
    al = a[..., 3] > 128
    ys, xs = np.nonzero(al)
    h, w = c.shape[:2]
    cr = a[ys.min() : ys.min() + h, xs.min() : xs.min() + w]
    if cr.shape[:2] != (h, w):
        print('cutout: %s size differs, left alone' % v)
        continue
    err = np.abs(cr[..., :3].astype(int) - c)[cr[..., 3] > 128].mean()
    if err > 3:
        print('cutout: %s does not line up (%.1f), left alone' % (v, err))
        continue
    ins = ndimage.binary_erosion(cr[..., 3] > 250, iterations=A.edge)
    _, (iy, ix) = ndimage.distance_transform_edt(~ins, return_indices=True)
    keep = ndimage.binary_erosion(cr[..., 3] > 128, iterations=A.edge)
    c = np.where(keep[..., None], c, c[iy, ix])
    p = os.path.join(A.out, v + '.png')
    if os.path.islink(p):
        os.unlink(p)
    Image.fromarray(np.dstack([c.astype(np.uint8), cr[..., 3]]), 'RGBA').save(p)
    print('cutout: %s alpha put back, %.1f%% screen' % (v, 100 * (cr[..., 3] < 128).mean()))
