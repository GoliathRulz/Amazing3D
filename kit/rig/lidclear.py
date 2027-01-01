"""rig/lidclear.py - keeps the lids outside the eye at the face's own pose and through a blink (L1481). Run inside
Blender's Python (bpy).

    python3 rig/lidclear.py -- <painted.blend> <values.json> <out.json> [--check]

rig/eyedome.py clears the lids from the raised iris at rest only. A lid shape (a blink, a squint) moves its points in
a straight line, so a lid that closes over the raised dome cuts through it: on a test head the pose's blink of .16 put
13 eye points out through the upper lid (.52 mm) and the iris's colour and catchlight showed through it; without the
blink, none. values.json holds the shape values the renders put on (the tune's dials and the pose, tools/facemake.py
lid_values). For each lid shape at its full value, then for the pose itself, every eye point standing outside the
skin is found (a ray from its ball's centre to it crosses a skin face whose outside looks the same way) and that
face's points are pushed out along the ray to stand LID_CLEAR past it, eased over the skin round it, the lashes riding
with it: into each lid shape (a full blink clears the eye), and into the shape key CLEAR_KEY for the pose (the pose
file puts it on at 1). --check only counts: the pose, and each lid shape at every step of COURSE, into out.json.

Half way through a blink the lid's straight line still cut the eye (L1482), so each lid shape also draws the eye
back toward its ball (retreat), the pose's share of that put back by the eyes' own CLEAR_KEY. A second run remakes
CLEAR_KEY, so it puts back the share of the eye's move the earlier run made too (L1486).
Flow: open the blend; the pose's push into CLEAR_KEY; per lid shape the eye drawn back, then the lid's push at full
into the shape; count every step of COURSE; save (not with --check); out.json holds the counts.
Exit 0 when written, 2 on bad input, 3 when a push would pass SHAPE_MOST or points are still out at the pose.
Works with: tools/facemake.py (step_gaze calls it after the eye turn; step_gate with --check), rig/eyedome.py (the
dome this clears the lids from).
"""

import json
import os
import sys

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from scipy.sparse import csr_matrix

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from eyedome import LID_CLEAR, STEP, ball, spread

LID_KEYS = ('eyeBlink', 'eyeSquint', 'eyeWide')
SHAPE_MOST = 0.005
CLEAR_KEY = 'lidclear'
FRONT = 50.0
FRONT_COS = float(np.cos(np.radians(FRONT)))
COURSE = (0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0)
COURSE_GAP = 0.05
NEAR_POSE = 0.15
BACK_MOST = 0.008
POKE_SEEN = 0.00005
COVER = 0.03
DEEP = 0.005
BACK_MARGIN = 0.0001
BACK_EASE = 0.002
ROUNDS = 3
PASSES = 5
SKIN = 'body'
EYES = 'eyes '
RIDERS = ('lashes',)
VIEWS = tuple(Vector((np.sin(np.radians(a)), -np.cos(np.radians(a)), 0.0)) for a in (0.0, 35.0, -35.0))
MOVED_PROP = 'lidclear eye keys'


def evaluated(o):
    """The mesh's points with its shape values on, as an (n, 3) array in its own space: each key's value times its
    move from its relative key, added to the basis, read straight from the key data (L1482: the depsgraph's copy
    kept the points from before a key's data changed, so the fixing run counted fewer points out than the gate)."""
    n = len(o.data.vertices)
    if not o.data.shape_keys:
        co = np.empty(n * 3)
        o.data.vertices.foreach_get('co', co)
        return co.reshape(-1, 3)
    keys = o.data.shape_keys.key_blocks
    out = key_co(keys[0], n)
    for k in keys[1:]:
        if k.value and not k.mute:
            out += k.value * (key_co(k, n) - key_co(k.relative_key, n))
    return out


def key_co(k, n):
    """A shape key's points as an (n, 3) array."""
    co = np.empty(n * 3)
    k.data.foreach_get('co', co)
    return co.reshape(-1, 3)


def set_values(vals):
    """Every mesh's shape keys set: the named ones to their value, every lid shape and CLEAR_KEY to 0 unless named."""
    for o in bpy.data.objects:
        if o.type == 'MESH' and o.data.shape_keys:
            for k in o.data.shape_keys.key_blocks[1:]:
                if k.name in vals or k.name.startswith(LID_KEYS) or k.name == CLEAR_KEY:
                    k.slider_max = max(1.0, float(vals.get(k.name, 0.0)))
                    k.value = float(vals.get(k.name, 0.0))
    bpy.context.view_layer.update()


def eye_parts(eyes):
    """Each eye, by side of the head (x sign): its sample matrix (each drawn point, each face's centre and each edge's
    middle as a mix of points, rows of a sparse matrix over the eye's points: the surface between points came out of
    a lower lid with no point out, L1484) and its ball's centre."""
    used = np.zeros(len(eyes.data.vertices), bool)
    for p in eyes.data.polygons:
        used[list(p.vertices)] = True
    E = evaluated(eyes)
    out = []
    for side in (1, -1):
        mine = used & (E[:, 0] * side > 0)
        rows = [[(int(i), 1.0)] for i in np.nonzero(mine)[0]]
        for p in eyes.data.polygons:
            vs = list(p.vertices)
            if mine[vs].all():
                rows.append([(v, 1.0 / len(vs)) for v in vs])
                rows += [[(a, 0.5), (b, 0.5)] for a, b in zip(vs, vs[1:] + vs[:1]) if a < b]
        out.append((samples(rows, len(E)), ball(E[mine])[0], int(mine.sum()), neighbours(eyes, mine)))
    return out


def neighbours(eyes, mine):
    """Each of the eye's own points' rows (the first rows of its sample matrix, in point order): the rows of the
    points an edge joins it to."""
    row = np.full(len(mine), -1)
    row[mine] = np.arange(int(mine.sum()))
    near = [[] for _ in range(int(mine.sum()))]
    for e in eyes.data.edges:
        a, b = (int(row[v]) for v in e.vertices)
        if a >= 0 and b >= 0:
            near[a].append(b)
            near[b].append(a)
    return near


def apart(hits, P, tree, near):
    """The rows standing past the skin (hits not None) in a patch that no viewer's opening touches (L1498): a patch
    joined by an edge to a row that stands past no skin and that some viewer (VIEWS) sees is the eye at the opening's
    edge, the lid's tucked rim behind it, which no picture shows; a patch on its own is the eye through the lid."""
    out = {r for r, h in hits.items() if h is not None}
    shown = {
        r
        for r, h in hits.items()
        if h is None and any(tree.ray_cast(Vector(P[r]) + v * STEP, v, COVER)[0] is None for v in VIEWS)
    }
    keep, done = set(), set()
    for r in sorted(out):
        if r not in done:
            patch = grow(r, out, near)
            done |= patch
            if not any(q in shown for p in patch for q in near[p]):
                keep |= patch
    return keep


def grow(r, rows, near):
    """The rows joined to row r by edges through rows."""
    patch, todo = {r}, [r]
    while todo:
        for q in near[todo.pop()]:
            if q in rows and q not in patch:
                patch.add(q)
                todo.append(q)
    return patch


def samples(rows, n):
    """A sparse matrix whose rows are the given mixes [(point, weight)] of n points."""
    r = [i for i, row in enumerate(rows) for _ in row]
    c = [v for row in rows for v, _ in row]
    w = [x for row in rows for _, x in row]
    return csr_matrix((w, (r, c)), shape=(len(rows), n))


def out_points(E, S, faces, parts, bare=False, alone=False):
    """The eye samples standing outside the skin (L1484): a sample is covered when a ray outward along its line from
    the ball's centre meets any skin within COVER; else the first skin face a ray inward meets within DEEP, if its
    outside looks outward, is the surface it stands past (the first outward face from the centre was a fold inside
    the lid: covered samples read out, and depths ran to 4.6 mm). Per sample (the face, the push along its line that
    puts that face LID_CLEAR past it, its side, its row). bare: the eye's own points only (L1485); alone: only those in
    a patch apart from the opening (apart(), L1498)."""
    tree = BVHTree.FromPolygons([Vector(v) for v in S], faces)
    found = []
    for side, (M, c, n, near) in enumerate(parts):
        P = (M[:n] if bare else M) @ E
        d = P - c
        u = d / np.maximum(np.linalg.norm(d, axis=1), 1e-9)[:, None]
        hits = {row: past(tree, Vector(P[row]), Vector(u[row])) for row in np.nonzero(-u[:, 1] > FRONT_COS)[0]}
        rows = apart(hits, P, tree, near) if alone else {r for r, h in hits.items() if h is not None}
        found += [(hits[r][0], u[r] * (hits[r][1] + LID_CLEAR), side, r) for r in sorted(rows)]
    return found


def past(tree, p, u):
    """The skin face a point stands past and how far, or None when skin covers it or none is near. Covered means
    covered both along its own line and from every viewer (VIEWS, L1493): in an upper lid's crease the line outward
    met the fold above, while from the front the eye showed through."""
    if tree.ray_cast(p + u * STEP, u, COVER)[0] is not None and all(
        tree.ray_cast(p + v * STEP, v, COVER)[0] is not None for v in VIEWS
    ):
        return None
    hit, normal, f, dist = tree.ray_cast(p - u * STEP, -u, DEEP)
    if hit is None or normal.dot(u) <= 0:
        return None
    return f, dist + STEP


def push_of(S, faces, found):
    """Each skin point's push: the largest of the faces it belongs to, spread over the skin round it."""
    push = np.zeros_like(S)
    for f, d, _, _ in found:
        for v in faces[f]:
            if d @ d > push[v] @ push[v]:
                push[v] = d
    return spread(S, S, push)


def clearance(vals, skin, eyes, parts, faces, bare=False):
    """The skin's push that clears the eye with vals on, read again after each push (PASSES), and the points left."""
    set_values(vals)
    E, S0 = evaluated(eyes), evaluated(skin)
    total = np.zeros_like(S0)
    for _ in range(PASSES):
        found = out_points(E, S0 + total, faces, parts, bare, bare)
        if not found:
            break
        total += push_of(S0 + total, faces, found)
    return total, len(out_points(E, S0 + total, faces, parts, bare, bare))


def add_to(o, name, D):
    """Adds D to the shape key name of o (made from the basis when missing)."""
    keys = o.data.shape_keys.key_blocks
    k = keys.get(name) or o.shape_key_add(name=name, from_mix=False)
    co = np.empty(len(o.data.vertices) * 3)
    k.data.foreach_get('co', co)
    k.data.foreach_set('co', (co.reshape(-1, 3) + D).ravel())
    o.data.update()


def store(skin, name, D):
    """The skin's push into its shape name, the lashes riding with it."""
    add_to(skin, name, D)
    for rider in RIDERS:
        o = bpy.data.objects.get(rider)
        if o is not None and o.data.shape_keys:
            add_to(o, name, spread(evaluated(o), evaluated(skin) - D, D))


def counts(vals, lids, skin, eyes, parts, faces):
    """The eye samples truly out through the skin (past it, not only inside LID_CLEAR of it) at the pose, and for each
    lid shape on top of it, both eyes together, at every step of COURSE from the pose's own value to full: there the
    eye's own points only (L1485: the upper lid's inner rim tucks 1.2 to 1.7 mm into the eye half way through a blink,
    unseen, and the samples between points found it, so the lid was pushed past its limit and the gate failed heads
    whose pictures were clean)."""
    out = {'pose': seen(look(vals, skin, eyes), faces, parts)}
    for k in lids:
        for v in COURSE:
            if v > vals.get(k, 0.0):
                out['%s %g' % (k, v)] = seen(look(blink(vals, k, v), skin, eyes), faces, parts, bare=True)
    return out


def seen(pts, faces, parts, bare=False):
    """How many eye points stand past the skin by more than POKE_SEEN: their push is more than LID_CLEAR and that."""
    found = out_points(*pts, faces, parts, bare, bare)
    return sum(1 for _, d, _, _ in found if np.linalg.norm(d) > LID_CLEAR + POKE_SEEN)


def look(vals, skin, eyes):
    """The eyes' and skin's points with vals on."""
    set_values(vals)
    return evaluated(eyes), evaluated(skin)


def pair(k):
    """The same lid shape on the other eye."""
    return k.replace('Left', 'Right') if k.endswith('Left') else k.replace('Right', 'Left')


def own_side(k, S):
    """The skin points on the lid shape's own side: Left at x above 0 (the shape's points measured there)."""
    return ((S[:, 0] > 0) == k.endswith('Left'))[:, None]


def fresh(objs):
    """CLEAR_KEY made again from the basis on each mesh, so a second run does not add to the first."""
    for o in objs:
        if o is not None and o.data.shape_keys:
            if o.data.shape_keys.key_blocks.get(CLEAR_KEY) is not None:
                o.shape_key_remove(o.data.shape_keys.key_blocks[CLEAR_KEY])
            o.shape_key_add(name=CLEAR_KEY, from_mix=False)


def eye_move(eyes, k):
    """The eye's move an earlier run made in lid shape k, zeros where none did (only shapes MOVED_PROP names count, so
    a move the head came with is never taken for this one's)."""
    n = len(eyes.data.vertices)
    key = eyes.data.shape_keys.key_blocks.get(k)
    if key is None or k not in eyes.data.get(MOVED_PROP, '').split(','):
        return np.zeros((n, 3))
    return key_co(key, n) - key_co(key.relative_key, n)


def blink(vals, k, v):
    """vals with lid shape k and its other eye's at v, neither below the pose's own value."""
    return {**vals, k: max(v, vals.get(k, 0.0)), pair(k): max(v, vals.get(pair(k), 0.0))}


def retreat(vals, k, skin, eyes, parts, faces, done):
    """The eye's own move in lid shape k (L1482): each eye point drawn toward its ball's centre by an amount that
    depends only on its distance from the eye's axis, so the iris stays round (each point by its own amount pinched the
    iris to a point half way through a blink; straight back along the face's forward, the eye's corner slid along the
    skin and stayed out). Each eye sample that stands past the closing lid at any step v of COURSE above the pose's
    value v0 needs its depth per unit of v less v0; the eye takes the most needed at its distance or further out,
    eased to nothing over BACK_EASE beyond, the total held to BACK_MOST (done holds what earlier rounds gave). Shut,
    the lid hides it. Returns the move and the pose's share of it (v0 times), put back by CLEAR_KEY."""
    v0 = vals.get(k, 0.0)
    on = {**vals, CLEAR_KEY: 1.0}
    need = [np.zeros(M.shape[0]) for M, *_ in parts]
    for v in COURSE:
        if v > v0 + COURSE_GAP:
            for _, d, side, row in out_points(*look(blink(on, k, v), skin, eyes), faces, parts, bare=True):
                depth = np.linalg.norm(d) - LID_CLEAR
                if depth > 0:
                    need[side][row] = max(need[side][row], (depth + BACK_MARGIN) / (v - v0))
    E = evaluated(eyes)
    D = np.zeros_like(E)
    for (M, c, *_), want in zip(parts, need):
        idx = np.unique(M.indices)
        rho = np.hypot(E[idx, 0] - c[0], E[idx, 2] - c[2])
        P = M @ E
        at = np.hypot(P[:, 0] - c[0], P[:, 2] - c[2])
        amount = np.zeros(len(idx))
        for j in np.nonzero(want)[0]:
            amount = np.maximum(amount, want[j] * np.clip(1 - np.maximum(rho - at[j], 0) / BACK_EASE, 0, 1))
        amount = np.minimum(amount, BACK_MOST - done[idx]) * own_side(k, E[idx])[:, 0]
        d = E[idx] - c
        D[idx] = -amount[:, None] * d / np.maximum(np.linalg.norm(d, axis=1), 1e-9)[:, None]
    return D, -v0 * D


def lid_course(on, k, skin, eyes, parts, faces):
    """What the eye's own move left out (held at BACK_MOST, or at the eye's corner, where the skin follows the eye
    in): at each step v of COURSE above the pose's value v0, the lid's push there into shape k, over v less v0, so
    the shape clears that step; a step within NEAR_POSE of v0 goes into CLEAR_KEY whole (L1496). Returns the shape's
    whole push and the pose's."""
    v0, total, pose = on.get(k, 0.0), 0, 0
    for v in COURSE:
        if v > v0 + COURSE_GAP:
            D, _ = clearance(blink(on, k, v), skin, eyes, parts, faces, bare=True)
            if not D.any():
                continue
            D = D * own_side(k, evaluated(skin))
            if v - v0 < NEAR_POSE:
                store(skin, CLEAR_KEY, D)
                pose = pose + D
                continue
            D = D / (v - v0)
            store(skin, k, D)
            total = total + D
    return total, pose


def fix(vals, lids, skin, eyes, parts, faces):
    """The pose's clearance into CLEAR_KEY; each lid shape's eye drawn back (retreat), the pose's share put back by
    CLEAR_KEY on the eyes; then each lid shape cleared at its full value on top of the pose, both eyes together as in
    a blink, its own side's push into it; ROUNDS times. Returns the most each shape's points moved in all, mm."""
    fresh([skin, eyes] + [bpy.data.objects.get(r) for r in RIDERS])
    on = {**vals, CLEAR_KEY: 1.0}
    moved = {}
    for k in lids:
        moved[EYES + k] = eye_move(eyes, k)
        add_to(eyes, CLEAR_KEY, -vals.get(k, 0.0) * moved[EYES + k])
    for _ in range(ROUNDS):
        D, _ = clearance(on, skin, eyes, parts, faces)
        store(skin, CLEAR_KEY, D)
        moved[CLEAR_KEY] = moved.get(CLEAR_KEY, 0) + D
        for k in lids:
            done = np.linalg.norm(moved[EYES + k], axis=1)
            D, back = retreat(vals, k, skin, eyes, parts, faces, done)
            add_to(eyes, k, D)
            add_to(eyes, CLEAR_KEY, back)
            moved[EYES + k] = moved[EYES + k] + D
        for k in lids:
            D, pose = lid_course(on, k, skin, eyes, parts, faces)
            moved[k] = moved.get(k, 0) + D
            moved[CLEAR_KEY] = moved[CLEAR_KEY] + pose
    eyes.data[MOVED_PROP] = ','.join(lids)
    return {k: round(1000 * float(np.linalg.norm(m, axis=1).max()), 2) for k, m in moved.items() if np.ndim(m) == 2}


def main(argv):
    """Clears the lids (or only counts with --check) and writes out.json."""
    check = '--check' in argv
    argv = [a for a in argv if a != '--check']
    bpy.ops.wm.open_mainfile(filepath=argv[0])
    skin, eyes = bpy.data.objects.get(SKIN), bpy.data.objects.get('eyes')
    if skin is None or eyes is None or not skin.data.shape_keys:
        print('lidclear: no skin with shape keys, or no eyes, in %s' % argv[0])
        return 2
    vals = json.load(open(argv[1]))
    lids = [k.name for k in skin.data.shape_keys.key_blocks if k.name.startswith(LID_KEYS)]
    faces = [tuple(p.vertices) for p in skin.data.polygons]
    set_values({k: v for k, v in vals.items() if not k.startswith(LID_KEYS) and k != CLEAR_KEY})
    parts = eye_parts(eyes)
    rep = {}
    if not check:
        rep['pushed_mm'] = fix(vals, lids, skin, eyes, parts, faces)
    rep['out'] = counts({**vals, CLEAR_KEY: 1.0}, lids, skin, eyes, parts, faces)
    with open(argv[2], 'w', encoding='utf-8') as fo:
        json.dump(rep, fo, indent=1)
    print('lidclear: %s' % json.dumps(rep))
    if check:
        return 0
    lids_moved = [v for k, v in rep['pushed_mm'].items() if not k.startswith(EYES)]
    if max(lids_moved) > 1000 * SHAPE_MOST or rep['out']['pose']:
        return 3
    bpy.context.preferences.filepaths.save_version = 0
    set_values({})
    bpy.ops.wm.save_mainfile()
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[sys.argv.index('--') + 1 :]))
