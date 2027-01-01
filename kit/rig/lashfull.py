"""rig/lashfull.py - a built head's lashes made fuller: longer, thicker at the root, turned up and thinned out, each lid
by its own number, and coloured as the art's.

    $BPY rig/lashfull.py -- <in.blend> <out_dir> <lashes.json>

lashes.json (tools/lashfit.py writes it): {"upper": fullness, "lower": fullness, "colour": [sRGB 0..255]}. At 0 the lashes
stay as built. The CC0 sets' strands are a seventh of a millimetre wide, under a pixel in a portrait, and read as a grey
haze where the art draws fewer dark hairs, thick at the root.
Flow: the lashes split into strands (rig/lashlift.py); the upper ones are those that fall in a blink; in every shape key
each strand is widened about its middle and grown from its root, so a blink and a look carry it; some strands taken away;
the colour set. Writes <out_dir>/painted.blend and the build's files beside it.
Works with: tools/lashfit.py (measures and calls this), rig/lashlift.py (strands), tools/facemake.py (the tone step).
"""

import json
import os
import shutil
import sys

import bpy
import bmesh
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lashlift import strands

LONGER, WIDER, CURL, FEWER = 0.1, 3.6, 0.25, 0.45
FALLS = 0.25
RING_GAP = 0.05


def key_points(k, n):
    """A shape key's points, one row of x, y, z per vertex."""
    a = np.empty(n * 3)
    k.data.foreach_get('co', a)
    return a.reshape(-1, 3)


def describe(base, s, falls):
    """Each strand's vertices, root, share along its length, length, upper or not, and its rings."""
    ids = np.unique(s)
    drop = np.array([np.median(falls[s == i]) for i in ids])
    out = []
    for i, f in zip(ids, drop):
        v = np.where(s == i)[0]
        root = v[np.argsort(-base[v, 1])[:2]]
        d = np.linalg.norm(base[v] - base[root].mean(0), axis=1)
        t = d / max(d.max(), 1e-9)
        o = np.argsort(t)
        rings = [(v[p], 1 - t[p].mean()) for p in np.split(o, np.where(np.diff(t[o]) > RING_GAP)[0] + 1)]
        out.append((v, root, t, d.max(), f < drop.min() * FALLS, rings))
    return out


def grown(A, S, full):
    """One shape key's points with every strand widened and grown."""
    N = A.copy()
    for v, root, t, length, upper, rings in S:
        f = full[0 if upper else 1]
        for p, near in rings:
            m = N[p].mean(0)
            N[p] = m + (N[p] - m) * (1 + WIDER * f * near)
        c = N[root].mean(0)
        N[v] = c + (N[v] - c) * (1 + LONGER * f * t[:, None])
        if upper:
            N[v, 2] += CURL * f * length * t**2
    return N


def thin(me, S, full):
    """Takes strands away, evenly spread and the same ones each time."""
    rng = np.random.default_rng(7)
    gone = [v for v, _r, _t, _l, upper, _g in S if rng.random() < FEWER * min(full[0 if upper else 1], 1)]
    if not gone:
        return 0
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.verts.ensure_lookup_table()
    bmesh.ops.delete(bm, geom=[bm.verts[int(i)] for v in gone for i in v], context='VERTS')
    bm.to_mesh(me)
    bm.free()
    return len(gone)


def main(argv):
    """Grows the lashes and saves the blend."""
    blend, out, spec = argv[:3]
    J = json.load(open(spec, encoding='utf-8'))
    full = (float(J['upper']), float(J['lower']))
    bpy.ops.wm.open_mainfile(filepath=os.path.abspath(blend))
    o = bpy.data.objects.get('lashes')
    if o is None or not o.data.shape_keys:
        print('lashfull: no lashes with shape keys in %s' % blend)
        return 2
    me, keys = o.data, o.data.shape_keys.key_blocks
    pts = [key_points(k, len(me.vertices)) for k in keys]
    blinks = [p[:, 2] - pts[0][:, 2] for k, p in zip(keys, pts) if 'blink' in k.name.lower()]
    if not blinks:
        print('lashfull: the lashes have no blink to tell the upper lid from the lower by')
        return 2
    S = describe(pts[0], strands(me), np.min(blinks, axis=0))
    for i, (k, p) in enumerate(zip(keys, pts)):
        new = grown(p, S, full).ravel().astype(np.float32)
        k.data.foreach_set('co', new)
        if i == 0:
            me.vertices.foreach_set('co', new)
    gone = thin(me, S, full)
    c = np.array(J['colour'], float) / 255
    c = np.where(c > 0.04045, ((c + 0.055) / 1.055) ** 2.4, c / 12.92)
    for n in bpy.data.materials['lashes'].node_tree.nodes:
        if n.type == 'BSDF_PRINCIPLED':
            n.inputs['Base Color'].default_value = [*c.tolist(), 1.0]
    os.makedirs(out, exist_ok=True)
    here = os.path.dirname(os.path.abspath(blend))
    for f in os.listdir(here):
        if f.endswith(('.json', '.png')):
            shutil.copy(os.path.join(here, f), os.path.join(out, f))
    bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(os.path.join(out, 'painted.blend')), relative_remap=False)
    print('lashfull: upper %.2f, lower %.2f, %d of %d strands taken away' % (*full, gone, len(S)))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[sys.argv.index('--') + 1 :]))
