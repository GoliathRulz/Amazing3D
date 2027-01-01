"""rig/eyedome.py - brings each eye's iris and pupil out onto the clear dome the build leaves off, and eases the lids out
to clear it (L1470). Run inside Blender's Python (bpy).

    python3 rig/eyedome.py -- <built.blend>

The MakeHuman eye's iris is a dished disc 14.6 to 16.4 mm ahead of the ball's centre, under a clear dome that reaches
18.6 mm. rig/human.py drops the dome's faces (its 512 points stay in the mesh, loose), so from the side only 1.5 to 2 mm
of iris showed: a thin upright sliver where the art draws a broad iris. Every iris and pupil point within IRIS_EDGE of
the ball's front is moved straight forward to the dome's depth at its distance from the ball's axis, so the front sees
the iris and pupil as wide as before (L1472), eased off over IRIS_EASE so the white keeps its place. Raised in full
the iris came through the lower lid in front and three-quarter views, so every skin point the dome would pass is pushed out to clear it by LID_CLEAR, eased off over LID_EASE, and
the lashes ride with the skin; skin behind the eye's surface as built (the socket's lining) is never seen and stays. No
raised iris point may pass through the skin on its way out, or the step fails.

Flow: open the blend; per eye fit the ball, read the dome's height by angle from the loose points, move the iris;
push the lids and lashes out where the dome would pass them; check no iris point is left outside the skin; save.
Works with: tools/facemake.py (step_build calls this after rig/eyefront.py), rig/human.py (builds the eye).
"""

import sys

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from scipy.spatial import cKDTree

IRIS_EDGE = 34.0
IRIS_EASE = 6.0
RHO_BIN = 0.0005
LID_MOST = 0.003
BIN = 3.0
LID_REACH = 1.6
LID_CLEAR = 0.0006
LID_EASE = 0.003
LID_SIDE = 4.0
STEP = 1e-5
SKIN = 'body'
RIDERS = ('lashes',)


def coords(o):
    """A mesh's basis points as an (n, 3) array (its vertices when it has no shape keys)."""
    co = np.empty(len(o.data.vertices) * 3)
    src = o.data.shape_keys.key_blocks[0].data if o.data.shape_keys else o.data.vertices
    src.foreach_get('co', co)
    return co.reshape(-1, 3)


def shift(o, D):
    """Adds D to every point of o: its vertices and every shape key alike, so the dials still work on top."""
    blocks = [k.data for k in o.data.shape_keys.key_blocks] if o.data.shape_keys else []
    for src in blocks + [o.data.vertices]:
        co = np.empty(len(o.data.vertices) * 3)
        src.foreach_get('co', co)
        src.foreach_set('co', (co.reshape(-1, 3) + D).ravel())


def ball(P):
    """The least squares sphere through P: its centre and radius."""
    q = np.linalg.lstsq(np.c_[2 * P, np.ones(len(P))], (P**2).sum(1), rcond=None)[0]
    return q[:3], float(np.sqrt(q[3] + q[:3] @ q[:3]))


def angles(P, c):
    """Each point's line from c (unit rows), its distance and its angle from the face's forward (-y) in degrees."""
    d = P - c
    r = np.linalg.norm(d, axis=1)
    u = d / np.maximum(r, 1e-9)[:, None]
    return u, r, np.degrees(np.arccos(np.clip(-u[:, 1], -1, 1)))


def profile(a, r):
    """A function giving the highest r at an angle, read in BIN-wide bins of the points (a, r)."""
    b = np.arange(0.0, IRIS_EDGE + LID_SIDE + BIN, BIN)
    top = np.array(
        [r[(a >= x - BIN) & (a < x + BIN)].max() if ((a >= x - BIN) & (a < x + BIN)).any() else np.nan for x in b]
    )
    ok = ~np.isnan(top)
    return lambda z: np.interp(z, b[ok], top[ok])


def raise_iris(E, used, side):
    """One side's (x sign) eye: each iris point's move straight forward (-y) to the dome's depth at its distance from
    the ball's axis, the ball's centre, and the eye's surface height by angle before and after the move. Raised out
    along lines from the centre instead, the pupil spread with them, .40 to .48 of the iris in front (L1472)."""
    m = (E[:, 0] * side) > 0
    c, _ = ball(E[m & used])
    _, r, a = angles(E, c)
    rho, depth = np.hypot(E[:, 0] - c[0], E[:, 2] - c[2]), c[1] - E[:, 1]
    dome = reach(rho[m & ~used], depth[m & ~used])
    iris = m & used & (a < IRIS_EDGE)
    w = np.clip((IRIS_EDGE - a[iris]) / IRIS_EASE, 0, 1)
    D = np.zeros_like(E)
    D[iris, 1] = -np.maximum(dome(rho[iris]) - depth[iris], 0) * w
    _, r2, a2 = angles(E + D, c)
    return D, c, (profile(a[m & used], r[m & used]), profile(a2[m & used], r2[m & used]))


def reach(rho, depth):
    """A function giving the dome's depth ahead of the ball's centre at a distance from its axis: the deepest point in
    each RHO_BIN-wide bin."""
    b = np.arange(0.0, rho.max() + RHO_BIN, RHO_BIN)
    top = np.array(
        [
            depth[(rho >= x - RHO_BIN) & (rho < x + RHO_BIN)].max()
            if ((rho >= x - RHO_BIN) & (rho < x + RHO_BIN)).any()
            else np.nan
            for x in b
        ]
    )
    ok = ~np.isnan(top)
    return lambda z: np.interp(z, b[ok], top[ok])


def lid_push(S, c, heights):
    """The push of each skin point S out along its line from c to stand LID_CLEAR outside the raised iris: only skin
    in front of the eye as built (skin behind its surface, the socket's lining, is never seen)."""
    u, r, a = angles(S, c)
    before, after = heights
    near = (a < IRIS_EDGE + LID_SIDE) & (r > before(a))
    need = np.zeros(len(S))
    need[near] = np.maximum(after(a[near]) + LID_CLEAR - r[near], 0)
    return u * need[:, None]


def spread(P, src, push):
    """Each point of P takes the push of the nearest pushed point in src, eased to nothing over LID_EASE."""
    on = np.linalg.norm(push, axis=1) > 0
    if not on.any():
        return np.zeros_like(P)
    d, j = cKDTree(src[on]).query(P)
    return push[on][j] * np.clip(1 - d / LID_EASE, 0, 1)[:, None]


def pokes(E, D, S, faces):
    """The raised iris points that pass out through the skin on the way out: a ray along each one's move crosses a skin
    face whose outside looks the way the ray goes. A face looking back at the eye is the lid's lining: passing it puts
    the iris inside the lid, behind its own skin, unseen. Each as (the skin face it passes, the push along the move
    that would put that face LID_CLEAR past the raised point)."""
    tree = BVHTree.FromPolygons([Vector(v) for v in S], faces)
    out = []
    for p, d in zip(E, D):
        if d @ d > 0:
            hit = crossing(tree, Vector(p), Vector(d))
            if hit is not None:
                u = d / np.linalg.norm(d)
                out.append((hit[0], u * (np.linalg.norm(d) - hit[1] + LID_CLEAR)))
    return out


def crossing(tree, p, d):
    """The first skin face whose outside looks along d that the segment p to p + d (plus half LID_CLEAR) crosses, and
    how far along d it lies; None when none."""
    u, left, gone = d.normalized(), d.length + LID_CLEAR / 2, 0.0
    while left > 0:
        hit, normal, f, dist = tree.ray_cast(p, u, left)
        if hit is None:
            return None
        if normal.dot(u) > 0:
            return f, gone + dist
        p, left, gone = hit + u * STEP, left - dist - STEP, gone + dist + STEP
    return None


def held_back(E, DE, S, faces):
    """Each raised iris point's move cut short to stop LID_CLEAR behind the first skin face it would pass outward
    (L1472): those points lie under the lid, unseen, and pushing the lid on past them instead tore it open (7.8 mm on
    a finished head) and, round by round, stretched its neighbours across the iris in turn."""
    tree = BVHTree.FromPolygons([Vector(v) for v in S], faces)
    out = DE.copy()
    for i in np.nonzero((DE**2).sum(1) > 0)[0]:
        hit = crossing(tree, Vector(E[i]), Vector(DE[i]))
        if hit is not None:
            out[i] = DE[i] / np.linalg.norm(DE[i]) * max(hit[1] - LID_CLEAR, 0.0)
    return out


def main(argv):
    """Raises both irises, clears the lids, checks and saves; exits 2 without an eyes mesh, 3 if an iris pokes out or a
    lid would move past LID_MOST."""
    bpy.ops.wm.open_mainfile(filepath=argv[0])
    eyes, skin = bpy.data.objects.get('eyes'), bpy.data.objects.get(SKIN)
    if eyes is None or skin is None:
        print('eyedome: no eyes or skin mesh in %s' % argv[0])
        return 2
    E, S = coords(eyes), coords(skin)
    used = np.zeros(len(E), bool)
    for p in eyes.data.polygons:
        used[list(p.vertices)] = True
    DE, DS = np.zeros_like(E), np.zeros_like(S)
    for side in (1, -1):
        D, c, heights = raise_iris(E, used, side)
        DE += D
        DS += spread(S, S, lid_push(S, c, heights))
    faces = [tuple(p.vertices) for p in skin.data.polygons]
    DE = held_back(E, DE, S + DS, faces)
    left = len(pokes(E, DE, S + DS, faces))
    print(
        'eyedome: iris raised %.1f mm at most, lids pushed %.1f mm at most, %d iris points through the skin'
        % (1000 * np.linalg.norm(DE, axis=1).max(), 1000 * np.linalg.norm(DS, axis=1).max(), left)
    )
    if left or np.linalg.norm(DS, axis=1).max() > LID_MOST:
        return 3
    shift(eyes, DE)
    shift(skin, DS)
    for name in RIDERS:
        o = bpy.data.objects.get(name)
        if o is not None:
            shift(o, spread(coords(o), S, DS))
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_mainfile()
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[sys.argv.index('--') + 1 :]))
