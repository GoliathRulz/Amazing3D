import sys
import json
import os
import glob
import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from artmeasure import Shot

a = [x for x in sys.argv[1:]]
mx = 2.0
if '--max' in a:
    i = a.index('--max')
    mx = float(a[i + 1])
    del a[i : i + 2]
pre, pj, view = a[:3]
z0, z1, st = map(float, a[3:6])
S = Shot(pre)
PJ = json.load(open(pj))
k_, c_, w_, h_ = PJ[view][:4]
sg = (PJ[view][4] if len(PJ[view]) > 4 else 1) * S.meta.get('sign', 1) if view == 'side' else 1
vp = glob.glob(os.path.join(os.path.dirname(os.path.abspath(pj)), '..', 'views', '*-' + view + '.png'))
al = (
    np.asarray(Image.open(vp[0] if vp else os.path.join(os.path.dirname(pj), view + '.png')).convert('RGBA'))[..., 3]
    > 127
)
rr = np.nonzero(al.any(1))[0]
cc = np.nonzero(al.any(0))[0]
fg = (
    np.asarray(
        Image.fromarray((al[rr[0] : rr[-1] + 1, cc[0] : cc[-1] + 1] * 255).astype(np.uint8)).resize(
            (int(w_), int(h_)), Image.BILINEAR
        )
    )
    > 127
)
bad = 0
for z in np.arange(z0, z1 + 1e-9, st):
    v = int(round(S.to_px(0, z)[1]))
    xs = np.nonzero(S.mask[v])[0] if 0 <= v < S.H else []
    V = int(round(h_ - z * k_))
    us = np.nonzero(fg[V])[0] if 0 <= V < fg.shape[0] else []
    if not len(xs) or not len(us):
        continue
    e = sorted([(us.min() - c_) / k_ * sg, (us.max() - c_) / k_ * sg])
    mr, ml = S.to_m(xs.max(), 0)[0], S.to_m(xs.min(), 0)[0]
    dr, dl = (mr - e[1]) * 1000, (e[0] - ml) * 1000
    off = max(abs(dr), abs(dl)) > mx
    bad += off
    print(
        'z %.3f  +edge art %.4f model %.4f (%+.1f mm)   -edge art %.4f model %.4f (%+.1f mm)%s'
        % (z, e[1], mr, dr, e[0], ml, dl, '  OFF' if off else '')
    )
print('edgecheck: %d rows over %.1f mm (+ is the model outside the art)' % (bad, mx))
sys.exit(1 if bad else 0)
