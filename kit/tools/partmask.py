import argparse
import numpy as np
from PIL import Image
from scipy import ndimage

ap = argparse.ArgumentParser()
ap.add_argument('src')
ap.add_argument('out')
ap.add_argument('--top', type=float, default=0.25)
ap.add_argument('--erase', action='store_true')
ap.add_argument('--min-rb', type=int, default=90)
ap.add_argument('--min-r', type=int, default=150)
A = ap.parse_args()
a = np.array(Image.open(A.src).convert('RGBA'))
al = a[..., 3] > 40
rows = np.nonzero(al.any(1))[0]
top, bot = rows[0], rows[-1]
r, b = a[..., 0].astype(int), a[..., 2].astype(int)
part = al & (r >= A.min_r) & (r - b >= A.min_rb)
part[int(top + A.top * (bot - top)) :] = False
part = ndimage.binary_dilation(part, iterations=2) & al
keep = al & ~part
idx = ndimage.distance_transform_edt(~keep, return_distances=False, return_indices=True)
a[..., :3] = np.where(part[..., None], a[..., :3][idx[0], idx[1]], a[..., :3])
if A.erase:
    a[..., 3] = np.where(part, 0, a[..., 3])
    lab, n = ndimage.label(a[..., 3] > 128)
    if n > 1:
        sz = ndimage.sum(np.ones_like(lab), lab, range(1, n + 1))
        big = 1 + int(np.argmax(sz))
        a[..., 3] = np.where((lab > 0) & (lab != big), 0, a[..., 3])
Image.fromarray(a).save(A.out)
ys, xs = np.nonzero(part)
print(
    '%s: %d px of the part %s%s'
    % (
        A.src.split('/')[-1],
        part.sum(),
        'erased' if A.erase else 'painted over',
        ', rows %d to %d' % (ys.min(), ys.max()) if len(ys) else '',
    )
)
