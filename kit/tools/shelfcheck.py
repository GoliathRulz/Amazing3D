"""Stacked shelf check: a body must not read as level shelves stacked one on another (L885, L1250).

A body carved from three views with too little smoothing up the body comes out as a stack of level slices: every row of
the pictures carves its own terrace, and a bare-grey turntable shows horizontal lines all the way down. No outline score
sees it, since the shelves sit inside the outline. This check measures it on the model itself: on the biggest skin mesh,
in its rest pose and scaled to height 1, every edge where the two faces bend more than 20 degrees adds its length times
its bend, sorted by direction into level (within 15 degrees of flat), upright and other. A smooth character creases
every way (a coat's folds, a muzzle, fingers); a shelved one creases level. The level share of all creasing fails over
--limit (0.6) when there is enough creasing to judge (--floor, 10).

Usage: python3 tools/shelfcheck.py model.glb [more.glb ...] [--limit 0.6] [--floor 10] [--looked "why"] [--json]
  --looked "why": a model whose level creasing is honest (a stack of boxes, a barrel's hoops, a stepped roof), with
  the reason, passes and says so; the reason goes into the model's record for review.

Flow: read each file's glTF JSON and binary chunk, take the mesh node with most points that is not an eye or a prop,
place its points in the world (node transforms, rest pose), weld points that share a place, then sum each folded
edge's length times its bend by direction and print one line per file. Exit 1 when any file fails.
Works with: carve.py `--zsigma` (smoothing up the body, which melts the terraces; L203, L885), the done check in
docs/LESSONS.md, tools/sheetcheck.py and tools/tipcheck.py (other carve faults a score does not see); not
tools/layercheck.py, which checks worn layers against the body.
"""

import json
import struct
import sys

import numpy as np

BEND_MIN_DEG = 20.0
LEVEL_RISE = 0.26
UPRIGHT_RISE = 0.97
NOT_SKIN = ('eye', 'pupil', 'iris', 'lid', 'brow', 'shine', 'prop', 'tooth', 'teeth', 'tongue')
DTYPES = {5126: '<f4', 5125: '<u4', 5123: '<u2', 5121: 'u1'}
WIDTHS = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4}


def read_glb(path):
    """Read a .glb file and return its glTF JSON and its binary chunk as bytes."""
    b = open(path, 'rb').read()
    jl = struct.unpack('<I', b[12:16])[0]
    return json.loads(b[20 : 20 + jl]), b[20 + jl + 8 :]


def accessor(gltf, binc, k):
    """Return accessor k as a numpy array, one row per item (points as rows of three)."""
    a = gltf['accessors'][k]
    bv = gltf['bufferViews'][a['bufferView']]
    w = WIDTHS[a['type']]
    off = bv.get('byteOffset', 0) + a.get('byteOffset', 0)
    dt = np.dtype(DTYPES[a['componentType']])
    stride = bv.get('byteStride', 0)
    if stride and stride != w * dt.itemsize:
        rows = np.frombuffer(binc, np.uint8, (a['count'] - 1) * stride + w * dt.itemsize, off)
        rows = np.lib.stride_tricks.as_strided(rows, (a['count'], w * dt.itemsize), (stride, 1))
        arr = np.ascontiguousarray(rows).view(dt).reshape(a['count'], w)
        return arr if w > 1 else arr.ravel()
    arr = np.frombuffer(binc, dt, a['count'] * w, off)
    return arr.reshape(-1, w) if w > 1 else arr


def quat_matrix(q):
    """Turn a glTF rotation quaternion (x, y, z, w) into a 3 by 3 rotation matrix."""
    x, y, z, w = q
    return np.array(
        [
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
        ]
    )


def node_world(nodes, parent, i):
    """Return node i's 4 by 4 world matrix: its own transform under every parent's."""
    m = np.eye(4)
    while i is not None:
        n = nodes[i]
        loc = np.eye(4)
        if 'matrix' in n:
            loc = np.array(n['matrix']).reshape(4, 4).T
        else:
            loc[:3, :3] = quat_matrix(n.get('rotation', [0, 0, 0, 1])) * np.array(n.get('scale', [1, 1, 1]))
            loc[:3, 3] = n.get('translation', [0, 0, 0])
        m = loc @ m
        i = parent.get(i)
    return m


def body_mesh(gltf, binc):
    """Return the biggest skin mesh's world points and triangles (glTF y up), or None when the file has none."""
    nodes = gltf.get('nodes', [])
    parent = {c: i for i, n in enumerate(nodes) for c in n.get('children', [])}
    best = None
    for i, n in enumerate(nodes):
        if 'mesh' not in n or any(k in n.get('name', '').lower() for k in NOT_SKIN):
            continue
        prims = gltf['meshes'][n['mesh']]['primitives']
        count = sum(gltf['accessors'][p['attributes']['POSITION']]['count'] for p in prims)
        if best is None or count > best[0]:
            best = (count, i)
    if best is None:
        return None
    i = best[1]
    w = node_world(nodes, parent, i)
    pts, tris, base = [], [], 0
    for p in gltf['meshes'][nodes[i]['mesh']]['primitives']:
        if p.get('mode', 4) != 4:
            continue
        v = accessor(gltf, binc, p['attributes']['POSITION']).astype(float) @ w[:3, :3].T + w[:3, 3]
        f = (
            accessor(gltf, binc, p['indices']).astype(np.int64).reshape(-1, 3)
            if 'indices' in p
            else np.arange(len(v)).reshape(-1, 3)
        )
        pts.append(v)
        tris.append(f + base)
        base += len(v)
    return np.concatenate(pts), np.concatenate(tris)


def measure(pts, tris):
    """Sum each folded edge's length times bend into level, upright and other; return them and the level share."""
    h = max(float(np.ptp(pts[:, 1])), 1e-9)
    v = pts / h
    _, first, inv = np.unique(np.round(v * 2e4).astype(np.int64), axis=0, return_index=True, return_inverse=True)
    u = v[first]
    f = inv.ravel()[tris]
    f = f[(f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 0] != f[:, 2])]
    n = np.cross(u[f[:, 1]] - u[f[:, 0]], u[f[:, 2]] - u[f[:, 0]])
    ln = np.linalg.norm(n, axis=1)
    f, n = f[ln > 1e-12], n[ln > 1e-12] / ln[ln > 1e-12, None]
    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    face = np.tile(np.arange(len(f)), 3)
    e = np.sort(e, axis=1)
    order = np.lexsort((e[:, 1], e[:, 0]))
    e, face = e[order], face[order]
    _, at, count = np.unique(e, axis=0, return_index=True, return_counts=True)
    pair = at[count == 2]
    a, b = face[pair], face[pair + 1]
    bend = np.arccos(np.clip(np.sum(n[a] * n[b], axis=1), -1, 1))
    keep = bend > np.radians(BEND_MIN_DEG)
    d = u[e[pair[keep], 0]] - u[e[pair[keep], 1]]
    length = np.linalg.norm(d, axis=1)
    rise = np.abs(d[:, 1]) / np.maximum(length, 1e-12)
    wgt = length * bend[keep]
    level = float(wgt[rise < LEVEL_RISE].sum())
    upright = float(wgt[rise > UPRIGHT_RISE].sum())
    total = float(wgt.sum())
    return {
        'level': round(level, 2),
        'upright': round(upright, 2),
        'other': round(total - level - upright, 2),
        'share': round(level / total, 2) if total > 0 else 0.0,
    }


def check_file(argv, bad, floor, limit, looked, out, path):
    body = body_mesh(*read_glb(path))
    if body is None:
        r = {'file': path, 'result': 'fail', 'why': 'no skin mesh found'}
    else:
        r = {'file': path, **measure(*body)}
        shelved = r['share'] > limit and r['level'] + r['upright'] + r['other'] >= floor
        r['result'] = 'looked' if shelved and looked else ('fail' if shelved else 'pass')
        if r['result'] == 'looked':
            r['looked'] = looked
    bad += r['result'] == 'fail'
    out.append(r)
    if '--json' not in argv:
        why = (
            ': the body reads as stacked level shelves; carve it again with more --zsigma (L885)'
            if r['result'] == 'fail'
            else ''
        )
        print(
            'shelfcheck: %s: %s (level share %s of creasing; level %s, upright %s, other %s)%s'
            % (path, r['result'].upper(), r.get('share'), r.get('level'), r.get('upright'), r.get('other'), why)
        )
    return bad


def main(argv):
    """Check each model file named on the command line; print one line (or JSON) each; return the exit code."""

    def opt(k, d=None):
        return argv[argv.index(k) + 1] if k in argv else d

    limit, floor, looked = float(opt('--limit', 0.6)), float(opt('--floor', 10)), opt('--looked')
    files = [x for i, x in enumerate(argv) if x.endswith('.glb') and (i == 0 or argv[i - 1] != '--looked')]
    if not files or '--help' in argv:
        print(__doc__)
        return 2
    bad, out = 0, []
    for path in files:
        bad = check_file(argv, bad, floor, limit, looked, out, path)
    if '--json' in argv:
        print(json.dumps(out, indent=1))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
