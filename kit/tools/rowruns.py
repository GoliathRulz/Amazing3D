import sys
import os
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import artmeasure as AM
from PIL import Image

art, pre, fl = sys.argv[1:4]
h0, h1, z0, z1, st = map(float, sys.argv[4:9])
shot = AM.Shot(pre)
A = np.asarray(Image.open(art).convert('RGBA'))
sc, (a, am, info) = AM.slide(AM.fit_art(A, shot, 'centre', fl == 'flip'), shot)
mm = shot.rgba[:, :, 3] > 127


def runs(m, z):
    u0, v = shot.to_px(h0, z)
    u1, _ = shot.to_px(h1, z)
    v = int(round(v))
    us = np.arange(int(round(min(u0, u1))), int(round(max(u0, u1))) + 1)
    d = np.diff(np.r_[0, m[v, us].astype(int), 0])
    st_ = np.nonzero(d == 1)[0]
    en_ = np.nonzero(d == -1)[0] - 1
    return ' '.join(
        '%.1f-%.1f' % (shot.to_m(us[a_], v)[0] * 1000, shot.to_m(us[b_], v)[0] * 1000) for a_, b_ in zip(st_, en_)
    )


z = z1
while z >= z0 - 1e-9:
    print('z %.1f  art %-28s model %s' % (z * 1000, runs(am, z), runs(mm, z)))
    z -= st
