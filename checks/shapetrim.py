import sys
import numpy as np
import trimesh
from PIL import Image
from scipy import ndimage

a = sys.argv[1:]
if len(a) < 2 or '--art' not in a or '--ref' not in a:
    print(__doc__ if __doc__ else open(__file__).read()[:1500])
    sys.exit(2)


def opt(k, d=None):
    return a[a.index(k) + 1] if k in a else d


SRC, OUT = a[0], a[1]
REF = opt('--ref')
TOL = float(opt('--tol', 0.012))
CHECK = '--check' in a
KEEP = float(opt('--keep-frac', 0.002))
SMOOTH = int(opt('--smooth', 12))
ART = {}
i = a.index('--art') + 1
while i < len(a) and '=' in a[i] and not a[i].startswith('--'):
    k, p = a[i].split('=', 1)
    ART[k] = p
    i += 1


def load(p):
    m = trimesh.load(p, force='mesh', process=False)
    return m


S = load(SRC)
R = load(REF)
rv = R.vertices
y0, y1 = rv[:, 1].min(), rv[:, 1].max()
HU = y1 - y0


def view(name, path):
    im = np.array(Image.open(path).convert('RGBA'))[:, :, 3] > 128
    ys, xs = np.nonzero(im)
    top, bot = ys.min(), ys.max()
    sc = (bot - top) / HU
    out = ndimage.distance_transform_edt(~im)
    tolp = TOL * (bot - top)

    def proj(v, axis, sgn):
        u = v[:, 0] if axis == 'x' else v[:, 2] * sgn
        if name == 'back':
            u = -v[:, 0]
        ur = rv[:, 0] if axis == 'x' else rv[:, 2] * sgn
        if name == 'back':
            ur = -rv[:, 0]
        cx_art = (xs.min() + xs.max()) / 2.0
        cu = (ur.min() + ur.max()) / 2.0
        px = np.clip(np.round(cx_art + (u - cu) * sc).astype(int), 0, im.shape[1] - 1)
        py = np.clip(np.round(bot - (v[:, 1] - y0) * sc).astype(int), 0, im.shape[0] - 1)
        return px, py

    def score(axis, sgn):
        px, py = proj(rv, axis, sgn)
        return (out[py, px] <= tolp).mean()

    if name == 'side':
        sgn = max((1, -1), key=lambda s_: score('z', s_))
        axis = 'z'
    else:
        sgn, axis = 1, 'x'
    px, py = proj(S.vertices, axis, sgn)
    return out[py, px] > tolp, score(axis, sgn)


bad = np.zeros(len(S.vertices), bool)
rep = []
for k, p in ART.items():
    b, fit = view(k, p)
    bad |= b
    rep.append('%s %.2f%% of points outside (reference fit %.3f)' % (k, 100 * b.mean(), fit))
print('shapetrim: ' + '; '.join(rep))
if CHECK:
    if bad.any():
        print(
            "shapetrim: FAIL: %d points of the shape lie past the art's outline by more than %.1f%% of the height (L1065)"
            % (bad.sum(), 100 * TOL)
        )
        sys.exit(3)
    print('shapetrim: pass (L1065)')
    sys.exit(0)
F = S.faces
keep = ~bad[F].any(1)
M = trimesh.Trimesh(S.vertices, F[keep], process=True)
parts = M.split(only_watertight=False)
big = [p for p in parts if len(p.faces) >= KEEP * len(F)]
M = trimesh.util.concatenate(big) if big else M
M.merge_vertices()
trimesh.repair.fill_holes(M)
if SMOOTH:
    trimesh.smoothing.filter_taubin(M, iterations=SMOOTH)
M.export(OUT)
print(
    'shapetrim: cut %d of %d points (%d faces), kept %d pieces, wrote %s (L1065)'
    % (bad.sum(), len(bad), (~keep).sum(), len(big), OUT)
)
