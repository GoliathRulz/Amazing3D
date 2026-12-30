import sys
import bpy
import numpy as np
import re

a = sys.argv[sys.argv.index('--') + 1 :]
src = a[0]


def flag(n, d):
    return type(d)(a[a.index(n) + 1]) if n in a else d


want, cover = flag('--ears', 2), flag('--cover', 0.35)
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
dg = bpy.context.evaluated_depsgraph_get()


def pts(o):
    e = o.evaluated_get(dg)
    me = e.to_mesh()
    P = np.array([(o.matrix_world @ v.co)[:] for v in me.vertices])
    e.to_mesh_clear()
    return P


ms = [o for o in bpy.data.objects if o.type == 'MESH']
EAR = re.compile(r'(^|[^a-z])[Ee]ars?(in|_in|inner|outer)?([^a-z]|$)')
ears = [o for o in ms if EAR.search(o.name)]
bodies = {o.name.lower().split('body')[0]: pts(o) for o in ms if o.name.lower().endswith('body')} or {
    '': pts(max(ms, key=lambda o: len(o.data.vertices)))
}
groups = {}
for o in ears:
    P = pts(o)
    k = 'L' if P[:, 0].mean() > 0 else 'R'
    pre = o.name.split('prop_')[0].lower()
    groups.setdefault(pre + k, []).append(P)
name = 'earcheck: ' + src.split('/')[-1]
fails = []
rep = []
n_ = len(groups)
creatures = sorted(bodies)
for cr_ in creatures:
    if sum(1 for k in groups if k[:-1] == cr_) < want:
        fails.append(
            '%s%d built ears where %d are wanted: carved ears are never shipped'
            % (cr_ and cr_ + ': ', sum(1 for k in groups if k[:-1] == cr_), want)
        )
if False:
    fails.append('%d built ears where %d are wanted: carved ears are never shipped' % (n_, want * len(creatures)))
bm = None
for k, Ps in sorted(groups.items()):
    B = bodies.get(k[:-1].lower(), next(iter(bodies.values())))
    P = np.concatenate(Ps)
    c = P.mean(0)
    U, S_, Vt = np.linalg.svd(P - c, full_matrices=False)
    nrm = Vt[2]
    e1, e2 = Vt[0], Vt[1]
    q = (P - c) @ np.stack([e1, e2]).T
    R = float(np.linalg.norm(q, axis=1).max())
    ang = np.arctan2(q[:, 1], q[:, 0])
    bins = np.linspace(-np.pi, np.pi, 25)
    rad = np.array(
        [
            np.linalg.norm(q[(ang >= bins[i]) & (ang < bins[i + 1])], axis=1).max()
            if ((ang >= bins[i]) & (ang < bins[i + 1])).any()
            else R
            for i in range(24)
        ]
    )
    near = np.abs((B - c) @ nrm) < 0.4 * R
    bq = (B[near] - c) @ np.stack([e1, e2]).T
    ba = np.arctan2(bq[:, 1], bq[:, 0])
    bi = np.clip(np.digitize(ba, bins) - 1, 0, 23)
    inside = np.linalg.norm(bq, axis=1) < rad[bi] * 0.95
    G = 16
    gx = np.clip(((bq[inside] / R + 1) / 2 * G).astype(int), 0, G - 1)
    cov = np.zeros((G, G), bool)
    cov[gx[:, 0], gx[:, 1]] = True
    yy, xx = np.mgrid[0:G, 0:G]
    cxy = np.stack([(xx + 0.5) / G * 2 - 1, (yy + 0.5) / G * 2 - 1], -1) * R
    ca = np.arctan2(cxy[..., 1], cxy[..., 0])
    ci = np.clip(np.digitize(ca, bins) - 1, 0, 23)
    disc = np.linalg.norm(cxy, axis=-1) < rad[ci] * 0.95
    share = float((cov.T & disc).sum()) / max(1, disc.sum())
    d_ = float(np.linalg.norm(B - c, axis=1).min())
    rep.append(
        '%s: radius %.3f m, body skin covers %.0f%% of its disc, middle %.1f radii off the skin'
        % (k, R, 100 * share, d_ / R)
    )
    if share > cover:
        fails.append(
            "%s: the body skin fills %.0f%% of the built ear's disc (a carved ear behind it, or the ear lies flat on the skin), at most %.0f%%"
            % (k, 100 * share, 100 * cover)
        )
    if d_ < 0.25 * R:
        fails.append(
            "%s: the ear's middle is %.1f radii off the skin, it lies on the head like a cup stuck on (at least 0.25)"
            % (k, d_ / R)
        )
print(name + (': FAIL ' + '; '.join(fails) if fails else ': pass') + ' (' + '; '.join(rep) + ')')
sys.exit(1 if fails else 0)
