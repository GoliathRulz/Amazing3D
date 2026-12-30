import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from skinholes import load, acc


def widths(P, at, band, bin_):
    S = [p for p in P if abs(p[1] - at) <= band]
    if not S:
        return []
    z1 = max(p[2] for p in S)
    out = []
    k = 0
    while True:
        lo, hi = z1 - (k + 1) * bin_, z1 - k * bin_
        B = [p for p in S if lo < p[2] <= hi]
        if not B or k > 40:
            break
        out.append((round(hi, 4), round(2 * max(abs(p[0]) for p in B), 4)))
        k += 1
    return out


def steps(W, mx):
    if not W:
        return []
    head = max(w for _, w in W)
    return [
        (W[i][0], W[i - 1][1], W[i][1])
        for i in range(1, len(W))
        if W[i - 1][1] > 0 and W[i][1] > mx * W[i - 1][1] and W[i - 1][1] < 0.5 * head
    ]


if __name__ == '__main__':
    a = sys.argv[1:]
    if not a or a[0].startswith('--'):
        print(__doc__ if __doc__ else 'usage: facestep.py model.glb --at y')
        sys.exit(2)

    def fl(n, d):
        return float(a[a.index(n) + 1]) if n in a else d

    ats = [float(a[i + 1]) for i, x in enumerate(a) if x == '--at']
    skin = a[a.index('--skin') + 1] if '--skin' in a else None
    J, bins = load(a[0])
    P = []
    for m in J.get('meshes', []):
        if m.get('name') != (skin or ('body' if any(n.get('name') == 'body' for n in J['meshes']) else 'carve')):
            continue
        for pr in m['primitives']:
            P += acc(J, bins, pr['attributes']['POSITION'])
    if not P:
        print('facestep: no skin mesh (%s)' % (skin or 'body or carve'))
        sys.exit(2)
    bad = 0
    for at in ats or [max(p[1] for p in P) * 0.77]:
        W = widths(P, at, fl('--band', 0.003), fl('--bin', 0.005))
        St = steps(W, fl('--max', 1.8))
        print('facestep: y %.3f widths %s' % (at, ' '.join('%.3f@%.3f' % (w, z) for z, w in W[:12])))
        for z, w0, w1 in St:
            print(
                '  STEP at z %.3f: %.3f m wide in front, %.3f m behind (a muzzle standing out of a flat face)'
                % (z, w0, w1)
            )
            bad += 1
    print('facestep: %s' % ('the face tapers' if not bad else '%d step(s)' % bad))
    sys.exit(1 if bad else 0)
