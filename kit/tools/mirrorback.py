import sys
import numpy as np
from PIL import Image
from scipy import ndimage

F = np.asarray(Image.open(sys.argv[1]).convert('RGBA'))
Bi = Image.open(sys.argv[2]).convert('RGBA')
fm = F[..., 3] > 128
fm = fm[:, ::-1]
ys, xs = np.nonzero(fm)
y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
Ba = np.asarray(Bi)
lab_, n_ = ndimage.label(Ba[..., 3] > 128)
if n_ > 1:
    big_ = 1 + int(np.argmax(ndimage.sum(np.ones(lab_.shape), lab_, range(1, n_ + 1))))
    Ba = Ba.copy()
    Ba[lab_ != big_] = 0
    Bi = Image.fromarray(Ba)
bb = Bi.getbbox()
Bc = Bi.crop(bb).resize((x1 - x0, y1 - y0), Image.LANCZOS)
B = np.asarray(Bc)
out = np.zeros_like(F)
reg = np.zeros(F.shape[:2] + (4,), np.uint8)
reg[y0:y1, x0:x1] = B
r_, g_, b_ = [reg[..., k].astype(int) for k in range(3)]
green = (g_ > r_ + 25) & (g_ > b_ + 25)
have = ndimage.binary_erosion((reg[..., 3] > 128) & ~green, iterations=4)
_, (iy, ix) = ndimage.distance_transform_edt(~have, return_indices=True)
col = reg[iy, ix]
out[..., :3] = col[..., :3]
out[..., 3] = np.where(fm, 255, 0)
Image.fromarray(out).save(sys.argv[3])
print('filled', int((fm & ~have).sum()), 'cut', int((have & ~fm).sum()))
