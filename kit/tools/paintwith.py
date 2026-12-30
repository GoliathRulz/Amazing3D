import sys
import os
import json
import shutil
import numpy as np
from PIL import Image
from scipy import ndimage

src, out = sys.argv[1], sys.argv[2]
os.makedirs(out, exist_ok=True)
for f in os.listdir(src):
    shutil.copy(os.path.join(src, f), out)
P = json.load(open(os.path.join(src, 'proj.json')))


def crop(p):
    a = np.asarray(Image.open(p).convert('RGBA'))
    m = a[..., 3] > 128
    lab, n = ndimage.label(m)
    if n > 1:
        sz = ndimage.sum(m, lab, range(1, n + 1))
        big = 1 + int(np.argmax(sz))
        bx = np.nonzero((lab == big).any(0))[0]
        ok = [
            i
            for i, sl in enumerate(ndimage.find_objects(lab), 1)
            if i == big
            or (
                sl[1].start > 0
                and sl[1].stop < m.shape[1]
                and sl[1].start >= bx.min()
                and sl[1].stop - 1 <= bx.max()
                and sz[i - 1] >= sz.max() * 0.002
            )
        ]
        m = np.isin(lab, ok)
    ys, xs = np.nonzero(m)
    return a, m, ys.min(), ys.max(), xs.min(), xs.max()


for arg in sys.argv[3:]:
    v, pair = arg.split('=')
    old, new = pair.split(',')
    _, _, oy0, oy1, ox0, ox1 = crop(old)
    a, m, y0, y1, x0, x1 = crop(new)
    if not ((y0, y1) == (oy0, oy1)):
        raise AssertionError((v, oy0, oy1, y0, y1))
    a = a[y0 : y1 + 1, x0 : x1 + 1]
    m = m[y0 : y1 + 1, x0 : x1 + 1]
    idx = ndimage.distance_transform_edt(~m, return_distances=False, return_indices=True)
    Image.fromarray(np.dstack([a[..., :3][idx[0], idx[1]], np.full(m.shape, 255, np.uint8)])).save(
        os.path.join(out, v + '.png')
    )
    pv = P[v]
    pv[1] = pv[1] + (ox0 - x0)
    pv[2] = m.shape[1]
    print(v, 'crop x', ox0, '->', x0, 'width', pv[2], 'middle', round(pv[1], 1))
json.dump(P, open(os.path.join(out, 'proj.json'), 'w'))
