# app/model-tools/armfind.py - finds a standing figure's two arms by going through its body, for Rig it.
# Flow: find_arms() fills the figure with small cells, walks from the chest through the filled cells to the farthest
# point out at each side (the fingertips), and reads the shoulder, elbow and wrist off the middle of that walk.
# Works with: autorig.py (the only caller), the carve.obj and joints.json the rules pack's meshprep and joints write.
import json

import numpy as np
from scipy import ndimage
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import dijkstra

# How many cells high the figure is filled with.
CELLS = 110
# An arm's length from shoulder to fingertips, as shares of the figure's height: shorter or longer was not an arm.
ARM_SHARE = (0.2, 0.6)
# The most one arm may be longer than the other, as a share of the longer.
MOST_UNEVEN = 0.3
# The hand's share of the arm, and where the elbow lies between the shoulder and the wrist.
HAND_SHARE = 0.22
ELBOW_SHARE = 0.48


def read_shape(path):
    """Reads carve.obj's points (x to the figure's left, y back, z up) and triangles."""
    points, faces = [], []
    with open(path) as f:
        for line in f:
            if line.startswith('v '):
                x, y, z = (float(n) for n in line.split()[1:4])
                points.append((x, -z, y))
            elif line.startswith('f '):
                faces.append([int(n.split('/')[0]) - 1 for n in line.split()[1:4]])
    return np.array(points), np.array(faces)


def fill(points, faces, size):
    """Returns the figure as a solid grid of cells, and where the grid starts."""
    corners = points[faces]
    longest = np.linalg.norm(corners - np.roll(corners, 1, axis=1), axis=2).max(axis=1)
    parts = np.ceil(longest / (size * 0.6)).astype(int).clip(1, 200)
    samples = [points]
    for n in np.unique(parts):
        some = corners[parts == n]
        i, j = np.meshgrid(range(n + 1), range(n + 1))
        inside = i + j <= n
        a, b = (i[inside] / n)[:, None, None], (j[inside] / n)[:, None, None]
        samples.append((some[None, :, 0] * (1 - a - b) + some[None, :, 1] * a + some[None, :, 2] * b).reshape(-1, 3))
    samples = np.concatenate(samples)
    start = samples.min(axis=0) - 2 * size
    cells = ((samples - start) / size).astype(int)
    solid = np.zeros(cells.max(axis=0) + 3, bool)
    solid[tuple(cells.T)] = True
    # filled layer by layer from the floor up, so an open sole or neck does not leave the figure hollow
    return np.stack([ndimage.binary_fill_holes(solid[:, :, k]) for k in range(solid.shape[2])], axis=2), start


def walks(solid, places, start):
    """Walks from one cell to every other: returns the plain distances, and each cell's step back along its middle."""
    number = -np.ones(solid.shape, int)
    number[solid] = np.arange(len(places))
    depth = ndimage.distance_transform_edt(solid)[solid]
    ends, plain, middle = [], [], []
    steps = [(x, y, z) for x in (-1, 0, 1) for y in (-1, 0, 1) for z in (-1, 0, 1) if (x, y, z) > (0, 0, 0)]
    for step in steps:
        other = number[tuple((places + step).T)]
        here = np.nonzero(other >= 0)[0]
        there = other[here]
        length = np.linalg.norm(step)
        ends.append((here, there))
        plain.append(np.full(len(here), length))
        # a step near the skin costs more, so the walk keeps to the middle of the limb
        middle.append(length / np.minimum(depth[here], depth[there]) ** 1.5)
    ends = np.concatenate(ends, axis=1)
    shape = (len(places), len(places))
    far = dijkstra(coo_matrix((np.concatenate(plain), ends), shape).tocsr(), False, start)
    _, back = dijkstra(coo_matrix((np.concatenate(middle), ends), shape).tocsr(), False, start, return_predecessors=True)
    return far, back, depth


def one_arm(where, far, back, depth, sign, neck, height):
    """Returns one side's shoulder, elbow, wrist and fingertips with the arm's length, or None when no arm is there."""
    out = where[:, 0] * sign
    ok = np.isfinite(far) & (out > 0.03 * height) & (where[:, 2] < neck + 0.03 * height) & (where[:, 2] > 0.3 * height)
    if not ok.any():
        return None
    # the fingertips: of the points well out to the side, the longest walk from the chest
    ok &= out > 0.75 * out[ok].max()
    path = [int(np.where(ok, far, -1).argmax())]
    while back[path[-1]] >= 0:
        path.append(back[path[-1]])
    line, thick = where[path], depth[path]
    along = np.r_[0, np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))]
    limb = np.median(thick[(along > 0.1 * along[-1]) & (along < 0.5 * along[-1])])
    # the shoulder: walking in from the hand, where the arm widens into the body
    inside = np.nonzero((along > 0.4 * along[-1]) & (thick > 1.5 * limb))[0]
    top = inside[0] if len(inside) else len(line) - 1
    length = along[top]
    point = lambda share: np.array([np.interp(share * length, along, line[:, k]) for k in range(3)])
    # shares run from the fingertips (0) to the shoulder (1)
    elbow = 1 - ELBOW_SHARE * (1 - HAND_SHARE)
    # the walk dips toward the chest at its end, so the joint is put on the upper arm's own line, at the same reach
    shoulder, near, down = point(1), point(0.88), point(0.62)
    if abs(near[0] - down[0]) > 0.01 * height:
        rise = (near[2] - down[2]) / abs(near[0] - down[0])
        shoulder[2] = min(near[2] + rise * abs(near[0] - shoulder[0]), neck)
    return [shoulder, point(elbow), point(HAND_SHARE), point(0)], length


def find_arms(shape_file, joints_file):
    """Puts both arms' bones, measured through the body, into joints.json. Returns None, or why the arms were not found."""
    points, faces = read_shape(shape_file)
    with open(joints_file) as f:
        joints = json.load(f)
    height = points[:, 2].max()
    size = height / CELLS
    solid, start = fill(points, faces, size)
    places = np.argwhere(solid)
    where = start + (places + 0.5) * size
    neck = joints['neck'][0]
    chest = int(np.linalg.norm(where - [0, neck[1], neck[2] - 0.06 * height], axis=1).argmin())
    far, back, depth = walks(solid, places, chest)
    arms = {s: one_arm(where, far, back, depth, sign, neck[2], height) for s, sign in (('L', 1), ('R', -1))}
    if not all(arms.values()):
        return 'no arm stands out at one side'
    lengths = [arms[s][1] / height for s in 'LR']
    if min(lengths) < ARM_SHARE[0] or max(lengths) > ARM_SHARE[1]:
        return 'the arms could not be told from the body or its clothes'
    if min(lengths) < (1 - MOST_UNEVEN) * max(lengths):
        return 'the two arms came out at different lengths'
    for side in 'LR':
        spots = [[round(float(x), 4) for x in p] for p in arms[side][0]]
        for k, bone in enumerate(('upper_arm', 'forearm', 'hand')):
            joints[bone + '.' + side] = [spots[k], spots[k + 1]]
    with open(joints_file, 'w') as f:
        json.dump(joints, f)
    return None
