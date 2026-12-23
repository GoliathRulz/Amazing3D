import sys
import os
import json
import bpy
import numpy as np

argv = sys.argv[sys.argv.index('--') + 1 :]
if len(argv) < 2:
    print('usage: paintweights.py -- rigged.blend strokes.json [out.blend]', file=sys.stderr)
    sys.exit(2)
src, sf = argv[0], argv[1]
out = argv[2] if len(argv) > 2 else src
ST = json.load(open(sf)).get('strokes') or []
bpy.ops.wm.open_mainfile(filepath=os.path.abspath(src))
sc = bpy.context.scene
body = sc.objects.get('body')
ao = next((o for o in sc.objects if o.type == 'ARMATURE'), None)
if body is None or ao is None:
    print('paintweights: no body or armature in %s' % src, file=sys.stderr)
    sys.exit(2)
DEF = [b.name for b in ao.data.bones if b.use_deform]
miss = sorted({o['bone'] for o in ST} - set(DEF))
if miss:
    print('paintweights: the rig has no bone %s' % ', '.join(miss), file=sys.stderr)
    sys.exit(3)
NV = len(body.data.vertices)
mw = body.matrix_world
P = np.array([tuple(mw @ v.co) for v in body.data.vertices])
gi = {g.index: g.name for g in body.vertex_groups if g.name in DEF}
W = {n: np.zeros(NV) for n in DEF}
for v in body.data.vertices:
    for g in v.groups:
        if g.group in gi:
            W[gi[g.group]][v.index] = g.weight
sm = lambda t: np.clip(t, 0, 1) ** 2 * (3 - 2 * np.clip(t, 0, 1))
touched = np.zeros(NV, bool)
for o in ST:
    f = sm((o['r'] - np.linalg.norm(P - np.array(o['at']), axis=1)) / max(0.5 * o['r'], 1e-6)) * float(o['amount'])
    w = W[o['bone']]
    W[o['bone']] = w + f * (1 - w) if o['mode'] == 'add' else w * (1 - f)
    touched |= f > 1e-4
tot = np.sum([W[n] for n in DEF], axis=0)
left = int(((tot < 1e-6) & touched).sum())
if left:
    print(
        'paintweights: %d points would be left on no bone (a remove stroke took their only weight)' % left,
        file=sys.stderr,
    )
    sys.exit(3)
idx = np.nonzero(touched)[0]
for n in DEF:
    grp = body.vertex_groups.get(n) or body.vertex_groups.new(name=n)
    w = W[n][idx] / tot[idx]
    for i, x in zip(idx, w):
        if x > 1e-4:
            grp.add([int(i)], float(x), 'REPLACE')
        else:
            grp.remove([int(i)])
bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(out))
print('paintweights: %d strokes, %d points repainted, none left on no bone; saved %s' % (len(ST), len(idx), out))
