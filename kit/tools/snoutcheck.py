import bpy
import sys
import numpy as np

a = sys.argv[sys.argv.index('--') + 1 :]
opt = lambda k, d: a[a.index(k) + 1] if k in a else d
EY, EZ = map(float, opt('--eye', '0,0').split(','))
MAX = float(opt('--max', 1.25))
MESH = opt('--mesh', 'body')
PNG = opt('--png', '')
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=a[0])
S = []
for o in [o for o in bpy.data.objects if o.type == 'MESH' and o.name.startswith(MESH)]:
    P = np.array([tuple(o.matrix_world @ v.co) for v in o.data.vertices])
    E = np.array([tuple(e.vertices) for e in o.data.edges])
    A, B = P[E[:, 0]], P[E[:, 1]]
    m = (A[:, 0] * B[:, 0] <= 0) & (A[:, 0] != B[:, 0])
    t = (-A[m, 0] / (B[m, 0] - A[m, 0]))[:, None]
    S.append(A[m] + (B[m] - A[m]) * t)
S = np.concatenate(S)
fr = S[(S[:, 2] < EZ + 0.02) & (S[:, 2] > EZ - 0.25) & (S[:, 1] < EY)]
if not len(fr):
    print('snoutcheck: FAIL no skin ahead of the eye on the midline (check --eye)')
    sys.exit(1)
yf = fr[:, 1].min()
L = EY - yf
ym = EY - 0.6 * L
col = S[np.abs(S[:, 1] - ym) < 0.012]
col = col[(col[:, 2] > EZ - 0.3) & (col[:, 2] < EZ + 0.08)]
D = col[:, 2].max() - col[:, 2].min() if len(col) > 1 else 0.0
ratio = L / D if D > 1e-6 else 99.0
if PNG:
    from PIL import Image, ImageDraw

    im = Image.new('RGB', (600, 600), 'white')
    d = ImageDraw.Draw(im)
    k = 600 / 0.5
    for p in S:
        u, v = (p[1] - (EY - 0.35)) * k, (EZ + 0.15 - p[2]) * k
        if 0 <= u < 600 and 0 <= v < 600:
            d.point((u, v), fill='black')
    im.save(PNG)
ok = ratio <= MAX
print(
    'snoutcheck: %s (muzzle %.3f m ahead of the eye, %.3f m deep at 60%%: length/depth %.2f, at most %.2f%s)'
    % (
        'pass' if ok else 'FAIL',
        L,
        D,
        ratio,
        MAX,
        '' if ok else '; L913: a long thin bill, round it onto a deeper, shorter ellipsoid as the art draws it',
    )
)
sys.exit(0 if ok else 1)
