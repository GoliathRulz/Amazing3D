"""Back leg check: a four-legged model's hind legs have the right form, are joined to the body and move with it (L1206).

A builder that has only the front half of an animal copies the front legs back and lays blobs over the join. The outline
still fits the art, so every outline score passes, while the rump is a separate ball and the legs hang under a shelf.
This check reads the skinned file itself, three ways, for each hind leg and for the front legs as a comparison:

  attachment  the skin of the leg and the skin of the trunk are ONE surface (welded by position), not shells that overlap
  form        the leg is cut across every 1% of the height from the ankle to the hip: it never gets much thinner above
              the shin (a pinch), and the back of the thigh runs smoothly up into the rump (no ledge)
  movement    each leg is swung 25 degrees forward and back from the hip and the knee with the file's own weights:
              skins that touch at rest stay together, and no skin edge near the hip tears long

Usage: python3 tools/hindcheck.py <model.glb> [more.glb ...] [--record] [--hind REGEX] [--front REGEX] [--every]
           [--looked PICTURE "what the back legs show"] [--worn MESH[,MESH]]
       python3 tools/hindcheck.py --self-test
  --record  write <model>.hind.json beside the file, with its sha256: glbcheck --deliver asks for it (S155)
  --looked  the back leg sheet (tools/hindshots.py) and what a person or agent saw on it. A record needs it, because the
            numbers cannot tell a rump that is one skin but the wrong shape; it never answers a failed number
  --every   a many-legged model (an insect, a spider, L1222): every leg chain leg1_*, leg2_*, leg3_* ... is checked
            for attachment and movement only, since a thin jointed leg has no thigh or rump to read
  --worn    meshes that are worn, by name: a cloak hanging to the hooves holds more trunk skin than the animal, and would
            be read as its body. They are left out and written in the record. What stays must still hold a whole trunk
            (one skin from pelvis to chest), so naming the body itself fails (L1290)
  --hind    the hind leg bones, hip first (default leg2_1.L, leg2_2.L ... and .R); --front the same for the front legs
Exit 0 pass, 1 fail, 2 the file has no hind leg bones by that name.

Flow: read the skinned skin, weld it, name its pieces, then cut and swing each leg and compare with the limits.
The limits come from 20 models read on 2026-12-22: ten accepted four-legged animals and ten griffins, six of
them with the fault. Sound legs: thinnest place 0.78 of the shin or more, skin near the hip growing 0.028 of the height
or less. Faulty: down to 0.13, and 0.036 or more.
Works with: tools/loosecheck.py (pieces standing clear), tools/gaitcheck.mjs (smooth clips), tools/glbio.py,
tools/limbjoin.py (joins a separate leg into the body).
"""

import hashlib
import json
import os
import re
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from glbio import GLB

LEG_BONE = 'leg%d_%d.%s'


SWING = 25
STEP = 0.01
PINCH = 0.70
LEDGE = 0.15
PARTS = 0.02
STRETCH = 0.032


def node_worlds(J, turn=None):
    """Return every node's world matrix; turn maps a node to an extra rotation about the model's side axis at its joint."""
    local = []
    for n in J['nodes']:
        if 'matrix' in n:
            local.append(np.array(n['matrix'], float).reshape(4, 4).T)
            continue
        x, y, z, w = n.get('rotation', [0, 0, 0, 1])
        M = np.eye(4)
        M[:3, :3] = np.array(
            [
                [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
            ]
        ) @ np.diag(n.get('scale', [1, 1, 1]))
        M[:3, 3] = n.get('translation', [0, 0, 0])
        local.append(M)
    parent = {c: i for i, n in enumerate(J['nodes']) for c in n.get('children', [])}
    world = {}

    def get(i):
        """Return one node's world matrix, its parents first."""
        if i not in world:
            M = get(parent[i]) @ local[i] if i in parent else local[i]
            if turn and i in turn:
                a, p = np.radians(turn[i]), M[:3, 3]
                R = np.eye(4)
                R[1:3, 1:3] = [[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]]
                R[:3, 3] = p - R[:3, :3] @ p
                M = R @ M
            world[i] = M
        return world[i]

    return np.array([get(i) for i in range(len(J['nodes']))])


def read_skin(path, worn=()):
    """Return a model's skinned skin without the worn meshes: rest points, triangles, joints, weights, a pose function."""
    g = GLB(path)
    J = g.J
    parts, base = [], 0
    for n in J['nodes']:
        if 'mesh' not in n or 'skin' not in n or n.get('name', '') in worn:
            continue
        s = J['skins'][n['skin']]
        inv = g.acc(s['inverseBindMatrices']).reshape(-1, 4, 4).transpose(0, 2, 1).astype(float)
        for p in J['meshes'][n['mesh']]['primitives']:
            a = p['attributes']
            P = g.acc(a['POSITION']).astype(float)
            I = g.acc(p['indices']).reshape(-1, 3).astype(int) if 'indices' in p else np.arange(len(P)).reshape(-1, 3)
            W = g.acc(a['WEIGHTS_0']).astype(float)
            W /= np.maximum(W.sum(1, keepdims=True), 1e-9)
            parts.append(
                (
                    P,
                    I + base,
                    np.array(s['joints'])[g.acc(a['JOINTS_0']).astype(int)],
                    W,
                    inv,
                    s['joints'],
                    n.get('name', ''),
                )
            )
            base += len(P)
    if not parts:
        return None

    def pose(turn=None):
        """Return every point where the bones put it, with some joints turned."""
        M = node_worlds(J, turn)
        out = []
        for P, _, jn, W, inv, joints, _ in parts:
            slot = {j: k for k, j in enumerate(joints)}
            K = np.array([M[j] @ inv[slot[j]] for j in joints])
            T = K[np.vectorize(slot.get)(jn)]
            H = np.c_[P, np.ones(len(P))]
            out.append(np.einsum('vk,vkij,vj->vi', W, T, H)[:, :3])
        return np.concatenate(out)

    return {
        'J': J,
        'pose': pose,
        'T': np.concatenate([p[1] for p in parts]),
        'jn': np.concatenate([p[2] for p in parts]),
        'W': np.concatenate([p[3] for p in parts]),
        'names': [n.get('name', '') for n in J['nodes']],
    }


def weld(P, T):
    """Return each point's welded index and the triangles on them (an exporter splits a point at every paint seam)."""
    size = np.ptp(P, axis=0).max()
    _, w = np.unique(np.round(P / size, 5), axis=0, return_inverse=True)
    w = w.reshape(-1)
    t = w[T]
    keep = (t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 0] != t[:, 2])
    return w, t[keep], keep


def pieces(T, count):
    """Return one label a welded point, the same for all points joined by triangles."""
    lab = np.arange(count)
    ends = np.concatenate([T[:, [0, 1]], T[:, [1, 2]]])
    while True:
        a, b = lab[ends[:, 0]], lab[ends[:, 1]]
        if (a == b).all():
            return lab
        low = np.minimum(a, b)
        np.minimum.at(lab, a, low)
        np.minimum.at(lab, b, low)
        while (lab[lab] != lab).any():
            lab = lab[lab]


def closed_rows(wind):
    """Fill each row of a level cut between its crossings; a row left open, where the tail's skin is out, ends at its last one."""
    solid = np.cumsum(wind, axis=1)
    for r in np.nonzero(solid[:, -1])[0]:
        solid[r, np.nonzero(wind[r])[0][-1] :] = 0
    return solid


def cut(P, T, y, box, cell):
    """Return the solid inside of the model at height y as a grid over box (x0, x1, z0, z1): overlapping shells count once."""
    x0, x1, z0, z1 = box
    nx, nz = int((x1 - x0) / cell) + 1, int((z1 - z0) / cell) + 1
    wind = np.zeros((nz, nx + 1))
    Q = P[T]
    side = Q[:, :, 1] > y
    for t, s in zip(*(v[side.any(1) & ~side.all(1)] for v in (Q, side))):
        ends = []
        for a, b in ((0, 1), (1, 2), (2, 0)):
            if s[a] != s[b]:
                k = (y - t[a, 1]) / (t[b, 1] - t[a, 1])
                ends.append((t[a] + k * (t[b] - t[a]), s[a]))
        (p, up), (q, _) = ends
        if not up:
            p, q = q, p
        lo, hi = sorted((p[2], q[2]))
        rows = np.arange(max(0, int(np.ceil((lo - z0) / cell - 0.5))), min(nz, int(np.ceil((hi - z0) / cell - 0.5))))
        if not len(rows):
            continue
        zc = z0 + (rows + 0.5) * cell
        x = p[0] + (zc - p[2]) / (q[2] - p[2]) * (q[0] - p[0])
        col = np.clip(np.ceil((x - x0) / cell - 0.5), 0, nx).astype(int)
        np.add.at(wind, (rows, col), 1 if q[2] > p[2] else -1)
    return closed_rows(wind)[:, :nx] != 0


def blob_at(grid, row, col):
    """Return the joined part of a grid that holds (or lies nearest to) one cell."""
    if not grid.any():
        return grid
    if not grid[row, col]:
        r, c = np.nonzero(grid)
        k = np.argmin((r - row) ** 2 + (c - col) ** 2)
        row, col = r[k], c[k]
    got = np.zeros_like(grid)
    got[row, col] = True
    while True:
        g = got.copy()
        g[1:] |= got[:-1]
        g[:-1] |= got[1:]
        g[:, 1:] |= got[:, :-1]
        g[:, :-1] |= got[:, 1:]
        g &= grid
        if (g == got).all():
            return got
        got = g


def chain(names, pattern, side):
    """Return a leg's bone nodes from the hip down, for one side."""
    rx = re.compile(pattern)
    found = [(n, i) for i, n in enumerate(names) if rx.search(n) and re.search(r'[._]?%s$' % side, n)]
    return [i for n, i in sorted(found)]


def swing_leg(H, S, bones, e, foot, hip, lab, rest, share):
    first = S['first']
    d0 = np.linalg.norm(rest[first[e[:, 0]]] - rest[first[e[:, 1]]], axis=1)
    near = np.linalg.norm(rest[first] - hip, axis=1) < 0.25 * H
    e_near = near[e].any(1) & (d0 > 1e-4 * H)
    other = lab != foot
    A = np.nonzero(near & ~other & (share[first] > 0.3))[0]
    B = np.nonzero(near & other)[0]
    pairs = None
    if len(A) and len(B):
        A = A[:: max(1, len(A) // 600)]
        D = np.linalg.norm(rest[first[A]][:, None] - rest[first[B]][None], axis=2)
        j = D.argmin(1)
        ok = D[np.arange(len(A)), j] < 0.02 * H
        pairs = (A[ok], B[j[ok]]) if ok.sum() > 5 else None
    part = stretch = 0.0
    for bone in bones[:2]:
        for a in (-SWING, SWING):
            Q = S['pose']({bone: a})[first]
            d = np.linalg.norm(Q[e[:, 0]] - Q[e[:, 1]], axis=1)[e_near]
            grow = (d - d0[e_near]) / H
            stretch = max(stretch, float(np.percentile(grow, 99.9)) if len(grow) else 0)
            if pairs:
                r0 = np.linalg.norm(rest[first[pairs[0]]] - rest[first[pairs[1]]], axis=1)
                part = max(part, float(np.percentile(np.linalg.norm(Q[pairs[0]] - Q[pairs[1]], axis=1) - r0, 90)) / H)
    return part, stretch


def read_leg(S, bones, rest, W2, T2, lab, trunk, skip):
    """Measure one leg: attachment, form and movement. Returns the numbers."""
    J0 = node_worlds(S['J'])[:, :3, 3]
    H = np.ptp(rest[:, 1])
    lo = rest.min(0)
    share = (np.isin(S['jn'], bones) * S['W']).sum(1)
    low = (np.isin(S['jn'], bones[1:]) * S['W']).sum(1)
    out = {}
    w = S['w']
    mine = np.unique(lab[w[low > 0.8]])
    size = np.bincount(lab[w], minlength=len(lab))
    foot = mine[np.argmax(size[mine])] if len(mine) else -1
    out['joined'] = bool(foot == trunk)
    hip, ankle = J0[bones[0]], J0[bones[-1]]
    line = J0[bones]
    y0, y1 = max(ankle[1], lo[1] + 0.06 * H), hip[1]
    cell = H / 160
    P = S['P2']
    box = (rest[:, 0].min(), rest[:, 0].max(), rest[:, 2].min(), rest[:, 2].max())
    area, back = [], []
    for y in np.arange(y0, y1, STEP * H):
        k = np.clip(np.searchsorted(-line[:, 1], -y), 1, len(line) - 1)
        a, b = line[k - 1], line[k]
        t = np.clip((y - a[1]) / (b[1] - a[1] or 1), 0, 1)
        c = a + t * (b - a)
        g = cut(P, T2[~skip], y, box, cell)
        r, q = int((c[2] - box[2]) / cell), int((c[0] - box[0]) / cell)
        g = blob_at(g, min(max(r, 0), g.shape[0] - 1), min(max(q, 0), g.shape[1] - 1))
        area.append(g.sum() * (cell / H) ** 2)
        near = g[:, max(q - 3, 0) : q + 4]
        rows = np.nonzero(near.any(1))[0]
        back.append((rows.min() if len(rows) else np.nan) * cell / H)
    area, back = np.array(area), np.array(back)
    n = len(area)
    shin = np.median(area[: max(3, n // 3)])
    out['pinch'] = round(float(area[n // 3 :].min() / shin), 3) if n > 5 else 1.0
    out['ledge'] = round(float(np.nanmax(np.abs(back[2:] - back[:-2]))), 3) if n > 5 else 0.0
    e = np.unique(np.sort(np.concatenate([T2[:, [0, 1]], T2[:, [1, 2]], T2[:, [2, 0]]]), axis=1), axis=0)
    part, stretch = swing_leg(H, S, bones, e, foot, hip, lab, rest, share)
    out['parts'] = round(float(part), 3)
    out['stretch'] = round(stretch, 3)
    return out


def measure(path, hind, front, every=False, worn=()):
    """Return {'hind L': numbers, ...} for a file (every leg chain, 'leg3 L', with every), or None when none is there."""
    S = read_skin(path, worn)
    if not S:
        return None
    legs = {}
    kinds = (('hind', hind), ('front', front))
    if every:
        nums = sorted({int(m.group(1)) for n in S['names'] for m in [re.match(EVERY, n)] if m})
        kinds = tuple(('leg%d' % k, r'^leg%d_\d' % k) for k in nums)
    for kind, rx in kinds:
        for side in 'LR':
            c = chain(S['names'], rx, side)
            if len(c) > 1:
                legs[kind + ' ' + side] = c
    if not legs or not (every or any(k.startswith('hind') for k in legs)):
        return None
    rest = S['pose']()
    w, T2, _ = weld(rest, S['T'])
    S['w'] = w
    first = np.zeros(w.max() + 1, int)
    first[w[::-1]] = np.arange(len(w))[::-1]
    S['first'], S['P2'] = first, rest[first]
    lab = pieces(T2, len(first))
    named = lambda rx: [i for i, n in enumerate(S['names']) if re.search(rx, n, re.I)]
    body = (np.isin(S['jn'], named(r'^(pelvis|hips?|spine|chest)')) * S['W']).sum(1) > 0.6
    trunk = np.argmax(np.bincount(lab[w[body]], minlength=len(first))) if body.any() else -1
    if worn:
        held = [(np.isin(S['jn'], named(rx)) * S['W']).sum(1) > 0.3 for rx in (r'^(pelvis|hips?)', r'^chest')]
        if not all((lab[w[h]] == trunk).any() for h in held):
            trunk = -1
    off = ((np.isin(S['jn'], named(r'^(tail|wing|hair|mane)')) * S['W']).sum(1) > 0.5)[first]
    skip = off[T2].all(1)
    return {k: read_leg(S, c, rest, w, T2, lab, trunk, skip) for k, c in legs.items()}


def judge_leg(every, k, m, out):
    if not (every or k.startswith('hind')):
        return
    if not m['joined']:
        out.append(k + ': the leg is a separate piece, not one skin with the body (fix: tools/limbjoin.py, L1210)')
    if every:
        if m['parts'] > PARTS:
            out.append(
                k + ': comes %.3f of the height away from the body when it moves (most %.3f)' % (m['parts'], PARTS)
            )
        return
    if m['pinch'] < PINCH:
        out.append(k + ': pinched to %.2f of the shin on the way up to the hip (least %.2f)' % (m['pinch'], PINCH))
    if m['ledge'] > LEDGE:
        out.append(k + ': a ledge of %.2f of the height behind the thigh (most %.2f)' % (m['ledge'], LEDGE))
    if m['parts'] > PARTS:
        out.append(k + ': comes %.3f of the height away from the body when it swings (most %.3f)' % (m['parts'], PARTS))
    if m['stretch'] > STRETCH:
        out.append(
            k
            + ': the skin at the hip tears %.3f of the height long when it swings (most %.3f)' % (m['stretch'], STRETCH)
        )


def faults(legs, every=False):
    """Return what is wrong with the hind legs (every leg, attachment and movement only, with every), in words."""
    out = []
    for k, m in legs.items():
        judge_leg(every, k, m, out)
    return out


def write_block(P, T, at, broken, cloak, names, path):
    joints, weights = np.zeros((len(P), 4), np.uint16), np.zeros((len(P), 4), np.float32)
    for i, p in enumerate(P):
        n, s = (1, 2)[int(p[2] < 0)], 'LR'[int(p[0] < 0)]
        leg = np.clip((0.75 - p[1]) / 0.5, 0, 1)
        if p[1] > 0.44:
            leg *= min(1, abs(p[0]) / 0.15) * min(1, abs(p[2]) / 0.2)
        if broken and n == 2 and p[1] < 0.49:
            leg = 1
        shin = np.clip((0.4 - p[1]) / 0.2, 0, 1)
        joints[i, :3] = [
            names.index(b) for b in (('chest', 'pelvis')[n - 1], 'leg%d_1.%s' % (n, s), 'leg%d_2.%s' % (n, s))
        ]
        weights[i, :3] = [1 - leg, leg * (1 - shin), leg * shin]
    g = GLB.__new__(GLB)
    g.BIN = bytearray()
    nodes = [{'name': n, 'translation': list(map(float, at[n]))} for n in names]
    for s in 'LR':
        for n in (1, 2):
            for k in (1, 2):
                a, b = (names.index(LEG_BONE % (n, q, s)) for q in (k, k + 1))
                nodes[a]['children'] = [b]
                nodes[b]['translation'] = [float(v) for v in np.subtract(at[names[b]], at[names[a]])]
    g.J = {'asset': {'version': '2.0'}, 'nodes': nodes, 'buffers': [{}], 'bufferViews': [], 'accessors': []}
    inv = []
    for n in names:
        M = np.eye(4)
        M[:3, 3] = -np.array(at[n])
        inv.append(M.T.ravel())
    ids = [g.add(P), g.add(joints, 5123, 'VEC4'), g.add(weights), g.add(T.reshape(-1, 1), 5125)]
    g.J['skins'] = [{'joints': list(range(len(names))), 'inverseBindMatrices': g.add(np.array(inv), typ='MAT4')}]
    prim = {'attributes': {'POSITION': ids[0], 'JOINTS_0': ids[1], 'WEIGHTS_0': ids[2]}, 'indices': ids[3]}
    g.J['meshes'] = [{'primitives': [prim]}]
    nodes.append({'name': 'body', 'mesh': 0, 'skin': 0})
    if cloak:
        Q = np.concatenate([P * 1.04 + [0, 0.004 * k, 0] for k in range(3)])
        U = np.concatenate([T + len(P) * k for k in range(3)])
        top = np.array([np.isin(t, np.nonzero(np.tile(P[:, 1], 3) > 0.47)[0]).all() for t in U])
        hold = np.zeros((len(Q), 4), np.float32)
        hold[:, 0] = 1
        ids = [g.add(Q), g.add(np.tile(joints, (3, 1)), 5123, 'VEC4'), g.add(hold), g.add(U[top].reshape(-1, 1), 5125)]
        prim = {'attributes': {'POSITION': ids[0], 'JOINTS_0': ids[1], 'WEIGHTS_0': ids[2]}, 'indices': ids[3]}
        g.J['meshes'].append({'primitives': [prim]})
        nodes.append({'name': 'cloak', 'mesh': 1, 'skin': 0})
    g.save(path)


def add_open_sides(P, T, c, g, loose, solid):
    for ax in range(3):
        for d in (0, 1):
            n = list(g)
            n[ax] += 2 * d - 1
            if tuple(n) in solid:
                continue
            u, v = [(ax + 1) % 3, (ax + 2) % 3]
            quad = []
            for a, b in ((0, 0), (1, 0), (1, 1), (0, 1))[:: 1 if d else -1]:
                q = list(g)
                q[ax] += d
                q[u] += a
                q[v] += b
                quad.append(np.array(q) * c + [0, 0.6 + 0.004 * loose, 0])
            k = len(P)
            P += quad
            T += [(k, k + 1, k + 2), (k, k + 2, k + 3)]
    return P, T


def add_legs(X, broken, shells):
    for x in (0.15, -0.15):
        for z in (0.3, -0.3):
            thin = np.where((X[:, 1] > 0.3) & broken & (z < 0), 0.026, 0.075)
            leg = (np.abs(X[:, 0] - x) < thin) & (np.abs(X[:, 2] - z) < thin) & (X[:, 1] > 0) & (X[:, 1] < 0.5)
            shells.append([leg]) if broken and z < 0 else shells[0].append(leg)


def block_animal(path, broken, cloak=False):
    """Write a small block animal as a skinned glb: one skin, or (broken) hind legs as loose thin pieces, for the self test."""
    names = ['pelvis', 'chest'] + [LEG_BONE % (n, k, s) for n in (1, 2) for s in 'LR' for k in (1, 2, 3)]
    at = {'pelvis': (0, 0.6, -0.3), 'chest': (0, 0.6, 0.3)}
    for n, z in ((1, 0.3), (2, -0.3)):
        for s, x in (('L', 0.15), ('R', -0.15)):
            for k, y in ((1, 0.55), (2, 0.3), (3, 0.08)):
                at[LEG_BONE % (n, k, s)] = (x, y, z)
    c = 0.025
    G = np.stack(np.meshgrid(*(np.arange(-24, 24),) * 3, indexing='ij'), -1).reshape(-1, 3)
    X = (G + 0.5) * c + [0, 0.6, 0]
    shells = [[(np.abs(X[:, 0]) < 0.25) & (np.abs(X[:, 1] - 0.65) < 0.2) & (np.abs(X[:, 2]) < 0.45)]]
    add_legs(X, broken, shells)
    P, T = [], []
    for loose, shell in enumerate(shells):
        solid = {tuple(g) for g in G[np.any(shell, axis=0)]}
        for g in solid:
            P, T = add_open_sides(P, T, c, g, loose, solid)
    P, T = np.array(P), np.array(T)
    write_block(P, T, at, broken, cloak, names, path)


HIND, FRONT = r'^leg2_\d', r'^leg1_\d'
EVERY = r'^leg(\d+)_\d'


def test_animal(bad, broken, d, name):
    f = os.path.join(d, name + '.glb')
    block_animal(f, broken)
    got = faults(measure(f, HIND, FRONT))
    if broken and not ('separate piece' in ' '.join(got) and 'pinched' in ' '.join(got)):
        bad.append('the broken animal was not caught: ' + ('; '.join(got) or 'passed'))
    if not broken and got:
        bad.append('the sound animal failed: ' + '; '.join(got))
    if not broken:
        cloaked, only = os.path.join(d, 'cloaked.glb'), {'worn': ('cloak',)}
        block_animal(cloaked, False, cloak=True)
        if not faults(measure(cloaked, HIND, FRONT)):
            bad.append('the cloak was not in the way: the test proves nothing')
        if faults(measure(cloaked, HIND, FRONT, **only)):
            bad.append('the cloaked animal failed with its cloak named')
        left = measure(cloaked, HIND, FRONT, worn=('body',))
        if left and not faults(left):
            bad.append('naming the body as worn passed')


def test_open_cut(bad):
    """A block's level cut is filled when whole; with one side missing behind, nothing past its last crossing is filled."""
    ring = [(-1, 1), (-1, -1), (1, -1), (1, 0), (1, 1)]
    P = np.array([(x, y, z) for y in (-1.0, 1.0) for x, z in ring], float)
    sides = [[(a, b, b + 5), (a, b + 5, a + 5)] for a, b in ((0, 1), (1, 2), (2, 3), (3, 4), (4, 0))]
    box, cell = (-2, 4, -2, 2), 0.25
    whole = cut(P, np.array(sum(sides, [])), 0.0, box, cell)
    torn = cut(P, np.array(sum(sides[:3] + sides[4:], [])), 0.0, box, cell)
    if whole.sum() != 64:
        bad.append('a whole block is not filled as a block')
    if torn[:, 12:].any() or torn.sum() != 32:
        bad.append('an open row is filled past its last crossing')


def self_test():
    """Prove the check on two block animals: one skin passes, loose pinched hind legs fail on attachment and on form."""
    import tempfile

    d = tempfile.mkdtemp()
    bad = []
    test_open_cut(bad)
    for name, broken in (('sound', False), ('broken', True)):
        test_animal(bad, broken, d, name)
    print('hindcheck self-test: ' + ('; '.join(bad) or 'pass'))
    return 1 if bad else 0


def report_file(every, f, hind, legs, looked, record, worn, worst):
    if not legs:
        print(
            'hindcheck: %s: no %s leg bones by %s'
            % (os.path.basename(f), 'jointed' if every else 'hind', EVERY if every else hind)
        )
        worst = max(worst, 2)
        return worst
    bad = faults(legs, every)
    print('hindcheck: %s: %s' % (os.path.basename(f), 'FAIL' if bad else 'pass the numbers'))
    for line in bad:
        print('   ' + line)
    if record:
        if not looked:
            bad.append('nobody looked: make the sheet with tools/hindshots.py and pass it with --looked')
            print('   ' + bad[-1])
        sha = hashlib.sha256(open(f, 'rb').read()).hexdigest()
        rec = {'sha256': sha, 'result': 'fail' if bad else 'pass', 'fails': bad, 'legs': legs, 'looked': looked}
        if worn:
            rec['worn'] = list(worn)
        with open(re.sub(r'\.(glb|gltf)$', '.hind.json', f), 'w', encoding='utf-8') as out:
            json.dump(rec, out, indent=1)
    worst = max(worst, 1 if bad else 0)
    return worst


def check_files(every, files, front, hind, looked, record, worn):
    if not files or (looked and not os.path.exists(looked['picture'])):
        print('hindcheck: no model named' if not files else 'hindcheck: no such picture: ' + looked['picture'])
        return 2
    worst = 0
    for f in files:
        here = {n.get('name') for n in GLB(f).J['nodes'] if 'mesh' in n}
        if set(worn) - here:
            print('hindcheck: %s: no mesh named %s' % (os.path.basename(f), ', '.join(sorted(set(worn) - here))))
            worst = max(worst, 2)
            continue
        legs = measure(f, hind, front, every, worn)
        worst = report_file(every, f, hind, legs, looked, record, worn, worst)
    return worst


def main(argv):
    """Check each file, print the verdict and keep the record when asked. Returns the exit code."""
    if '--self-test' in argv:
        return self_test()
    hind, front, looked, files, record, every, worn = HIND, FRONT, None, [], False, False, ()
    a = list(argv)
    while a:
        x = a.pop(0)
        if x == '--hind':
            hind = a.pop(0)
        elif x == '--front':
            front = a.pop(0)
        elif x == '--looked':
            looked = {'picture': a.pop(0), 'shows': a.pop(0)}
        elif x == '--worn':
            worn = tuple(a.pop(0).split(','))
        elif x == '--record':
            record = True
        elif x == '--every':
            every = True
        else:
            files.append(x)
    return check_files(every, files, front, hind, looked, record, worn)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
