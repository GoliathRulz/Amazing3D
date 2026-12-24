"""tools/shapepaint.py - PAINT FROM THE ART (L1246): a finished shape with no paint gets its texture from its front,
side and back pictures, with no AI and no graphics card.

    python tools/shapepaint.py <shape.glb> <out folder> --art front=F.png side=S.png back=B.png
                               [--side auto|left|right] [--maps 2048]

The shape stands the way tools/makeshape.py leaves it (glTF: y up, facing +z). Each picture is a cut-out (RGBA, a clear
ground) of the same standing figure. One side picture paints both sides.

Flow: charts() and unfold() flatten the skin into pieces, each seen square on from one of six directions and none lying
over itself, and pack() lays them on the texture. see() stands the model in each picture's own pixels and keeps how
near its nearest skin is at every pixel, so a hand held before the coat paints the hand and never the coat behind it.
Every texel then takes the colour of the pictures that see it, the squarest one most, and the side view only where the
front and back do not see it well. What no picture sees takes the paint of the nearest seen skin, along the skin.

Works with: tools/makeshape.py (makes the shape), tools/threefit.py and tools/outlinefit.py (a shape that lies on the
art's outline takes its paint more exactly), the Amazing3D app (Paint it).

Writes painted.glb, view-front.png, view-side.png, view-back.png, view-corner.png (the art beside the painted model;
the corner has no art) and shapepaint.json. Exit 0 painted, 2 bad input.
"""

import argparse
import json
import os
import sys

import numpy as np
import trimesh
from PIL import Image
from scipy import ndimage, sparse
from scipy.sparse import csgraph
from scipy.spatial import cKDTree

AXES = np.vstack([np.eye(3), -np.eye(3)])
EVEN = 6
CRUMB, ROUNDS = 0.0015, 8
GUTTER = 6
FOLD, FOLDS = 2.5, 5
SHARP, SIDE_SHARE = 4, 0.6
GRAZE = 0.2
SHADOW = 0.016
JUMP = 0.03
SURE = 0.06
PLAIN = {'front': (0.15, 0.4), 'back': (0.4, 0.85)}
CALM = 8
SOFT = 60
PULL, FADE = 0.02, 0.012
EDGE = 0.004


def stop(message):
    """Say what is wrong with the input and end."""
    print('shapepaint: ' + message, file=sys.stderr)
    sys.exit(2)


def spread(corners, step):
    """Cover every triangle with points at most step apart. Returns each point's triangle and its corner shares."""
    longest = np.sqrt((np.diff(corners[:, [0, 1, 2, 0]], axis=1) ** 2).sum(-1)).max(1)
    cuts = np.maximum(1, np.ceil(longest / step)).astype(int)
    faces, shares = [], []
    for n in np.unique(cuts):
        i, j = np.meshgrid(np.arange(n + 1), np.arange(n + 1), indexing='ij')
        inside = i + j <= n
        grid = np.stack([i[inside], j[inside], n - i[inside] - j[inside]], 1) / n
        of = np.flatnonzero(cuts == n)
        faces.append(np.repeat(of, len(grid)))
        shares.append(np.tile(grid, (len(of), 1)).astype(np.float32))
    return np.concatenate(faces), np.concatenate(shares)


def at(values, face, share):
    """The value at each point of its triangle, from the values at the triangle's three corners."""
    return sum(share[:, k, None] * values[:, k][face] for k in range(3))


def charts(mesh):
    """Cut the skin into pieces that lie flat from one direction each. Returns each triangle's piece and direction."""
    pairs, area, normal = mesh.face_adjacency, mesh.area_faces, mesh.face_normals
    n = len(area)
    both = np.vstack([pairs, pairs[:, ::-1]])
    beside = sparse.csr_matrix((np.ones(len(both)), (both[:, 0], both[:, 1])), (n, n))
    even = normal * area[:, None]
    for _ in range(EVEN):
        even = even + beside @ even
    way = (even @ AXES.T).argmax(1)
    for _ in range(ROUNDS):
        same = pairs[way[pairs[:, 0]] == way[pairs[:, 1]]]
        links = sparse.coo_matrix((np.ones(len(same)), (same[:, 0], same[:, 1])), (n, n))
        count, piece = csgraph.connected_components(links, False)
        crumbs = np.bincount(piece, area, count) < CRUMB * area.sum()
        edge = both[piece[both[:, 0]] != piece[both[:, 1]]]
        edge = edge[crumbs[piece[edge[:, 0]]]]
        if not len(edge):
            break
        votes = sparse.csr_matrix((np.ones(len(edge)), (piece[edge[:, 0]], way[edge[:, 1]])), (count, 6)).toarray()
        moved = votes.any(1) & crumbs
        way = np.where(moved[piece], votes.argmax(1)[piece], way)
    return piece, way


def flatten(points, way):
    """Lay points flat as seen from their piece's direction."""
    return np.where(
        (way % 3 == 0)[:, None],
        points[:, [2, 1]],
        np.where((way % 3 == 1)[:, None], points[:, [0, 2]], points[:, [0, 1]]),
    )


def unfold(mesh, piece, way, maps):
    """
    Split a piece where it lies over itself (a wrist running up inside its cuff), so no two spots of skin share a texel.
    What lies under becomes a piece of its own, over and over until nothing does. Returns each triangle's piece.
    """
    points, pairs, n = mesh.triangles, mesh.face_adjacency, len(way)
    fine = 0.7 * maps / np.sqrt(mesh.area)
    flat = np.stack([flatten(points[:, k], way) for k in range(3)], 1) * fine
    sign, axis = np.where(way < 3, 1, -1), way % 3
    depth = points[np.arange(n), :, axis] * sign[:, None] * fine
    lean = np.abs(mesh.face_normals[np.arange(n), axis])
    allow = FOLD * (1 + np.sqrt(1 - np.minimum(lean, 1) ** 2) / np.maximum(lean, 0.1))
    face, share = spread(np.dstack([flat, np.zeros(flat.shape[:2])]), 0.7)
    spot = np.floor(at(flat, face, share)).astype(np.int64)
    spot -= spot.min(0)
    high = (share * depth[face]).sum(1)
    middle = np.floor(flat.mean(1)).astype(np.int64) - np.floor(flat.reshape(-1, 2).min(0)).astype(np.int64)
    wide = max(spot.max(), middle.max()) + 1
    for _ in range(FOLDS):
        key = (piece[face] * wide + spot[:, 0]) * wide + spot[:, 1]
        order = np.lexsort((high, key))
        last = np.flatnonzero(np.diff(key[order], append=-1))
        keys, tops = key[order][last], high[order][last]
        mine = (piece * wide + middle[:, 0]) * wide + middle[:, 1]
        found = np.minimum(np.searchsorted(keys, mine), len(keys) - 1)
        under = (keys[found] == mine) & (tops[found] - depth.mean(1) > allow)
        if not under.any():
            break
        kind = piece * 2 + under
        same = pairs[kind[pairs[:, 0]] == kind[pairs[:, 1]]]
        links = sparse.coo_matrix((np.ones(len(same)), (same[:, 0], same[:, 1])), (n, n))
        piece = csgraph.connected_components(links, False)[1]
    return piece


def shelves(sizes, side):
    """Lay boxes on shelves, tallest first. Returns their corners, or None when they do not fit in the square."""
    spot, x, y, tall = np.zeros_like(sizes), 0, 0, 0
    for k in np.argsort(-sizes[:, 1]):
        wide, high = sizes[k]
        if x + wide > side:
            x, y, tall = 0, y + tall, 0
        if x + wide > side or y + high > side:
            return None
        spot[k] = x, y
        x, tall = x + wide, max(tall, high)
    return spot


def pack(flat, piece, side):
    """Place every piece on the texture at one common scale, the largest that fits. Returns each corner's texel."""
    count = piece.max() + 1
    low, high = np.full((count, 2), np.inf), np.full((count, 2), -np.inf)
    for k in range(3):
        np.minimum.at(low, piece, flat[:, k])
        np.maximum.at(high, piece, flat[:, k])
    size, least, most, best = high - low, 0.0, side / (high - low).max(), None
    for _ in range(24):
        scale = (least + most) / 2
        spot = shelves(np.ceil(size * scale).astype(int) + 2 * GUTTER, side)
        if spot is None:
            most = scale
        else:
            least, best = scale, spot
    return (flat - low[piece][:, None]) * least + best[piece][:, None] + GUTTER


def turned(points, turn):
    """Points as a camera that many degrees round the figure sees them: across, up and towards the camera."""
    t = np.radians(turn)
    across = points[:, 0] * np.cos(t) - points[:, 2] * np.sin(t)
    towards = points[:, 0] * np.sin(t) + points[:, 2] * np.cos(t)
    return np.stack([across, points[:, 1], towards], 1)


def nearest(col, row, depth, shape):
    """The nearest skin to the camera at every pixel, minus infinity where there is none."""
    ok = (col >= 0) & (col < shape[1]) & (row >= 0) & (row < shape[0])
    seen = np.full(shape[0] * shape[1], -np.inf, np.float32)
    np.maximum.at(seen, row[ok] * shape[1] + col[ok], depth[ok].astype(np.float32))
    return seen.reshape(shape)


def box(mask):
    """The first and last row and column of a mask."""
    rows, cols = np.flatnonzero(mask.any(1)), np.flatnonzero(mask.any(0))
    return rows[0], rows[-1], cols[0], cols[-1]


def see(corners, art, turn):
    """
    Stand the model in a picture: the same height, feet on the same row, slid to where the outlines agree best. Returns
    the view: its place, its depth at every pixel and how much of the two outlines overlaps.
    """
    mask = art[..., 3] > 127
    top, bottom, left, right = box(mask)
    span = np.ptp(corners[..., 1])
    scale = (bottom - top) / span
    face, share = spread(corners * scale, 0.9)
    p = turned(at(corners, face, share), turn)
    row = np.rint(bottom - (p[:, 1] - corners[..., 1].min()) * scale).astype(int)
    middle = (p[:, 0].min() + p[:, 0].max()) / 2
    best = (-1.0, 0)
    reach = int(0.12 * (right - left)) + 1
    col = np.rint((p[:, 0] - middle) * scale).astype(int)
    wide = mask.shape[1] + 2 * reach
    own = np.zeros((mask.shape[0], wide), bool)
    c = np.clip(col + (left + right) // 2 + reach, 0, wide - 1)
    own[np.clip(row, 0, mask.shape[0] - 1), c] = True
    for slide in range(-reach, reach + 1):
        laid = own[:, reach - slide : reach - slide + mask.shape[1]]
        score = (laid & mask).sum() / (laid | mask).sum()
        best = max(best, (score, slide))
    place = {'turn': turn, 'scale': scale, 'foot': bottom, 'low': corners[..., 1].min(), 'overlap': float(best[0])}
    place['centre'] = (left + right) // 2 + best[1] - middle * scale
    place['depth'] = nearest(col + (left + right) // 2 + best[1], row, p[:, 2], mask.shape)
    place['aside'] = meet(place['depth'], mask, bottom - top)
    return place


def meet(depth, mask, height):
    """
    How far each pixel of the model must look aside in the picture so that the two outlines meet: at the model's outline
    the way to the art's nearest outline, evened out between. Returns the way down and the way across for every pixel.
    """
    own = np.isfinite(depth)
    own_edge = own & ~ndimage.binary_erosion(own)
    art_edge = mask & ~ndimage.binary_erosion(mask)
    far, near = ndimage.distance_transform_edt(~art_edge, return_indices=True)
    use = own_edge & (far < PULL * height)
    size = FADE * height
    weight = ndimage.gaussian_filter(use.astype(np.float32), size) + 1e-6
    grid = np.indices(depth.shape)
    return [
        ndimage.gaussian_filter(np.where(use, near[k] - grid[k], 0).astype(np.float32), size) / np.maximum(weight, 0.02)
        for k in (0, 1)
    ]


def colours(art):
    """The picture's colours, the ground painted over by the figure's nearest colour from well inside its edge."""
    mask = art[..., 3] > 127
    top, bottom, _, _ = box(mask)
    inside = ndimage.binary_erosion(mask, iterations=max(1, round(EDGE * (bottom - top))))
    near = ndimage.distance_transform_edt(~inside, return_distances=False, return_indices=True)
    return art[near[0], near[1], :3].astype(np.float32)


def look(view, paint, points, normals):
    """What one view gives each point: its colour, and how much it counts (0 where it cannot be seen)."""
    p, n = turned(points, view['turn']), turned(normals, view['turn'])[:, 2]
    col = p[:, 0] * view['scale'] + view['centre']
    row = view['foot'] - (p[:, 1] - view['low']) * view['scale']
    depth, pixel = view['depth'], 1 / view['scale']
    reach = max(1, round(SHADOW * np.ptp(np.flatnonzero(np.isfinite(depth).any(1)))))
    front = ndimage.maximum_filter(
        depth, footprint=np.hypot(*np.ogrid[-reach : reach + 1, -reach : reach + 1]) <= reach
    )
    r = np.clip(np.rint(row).astype(int), 0, depth.shape[0] - 1)
    c = np.clip(np.rint(col).astype(int), 0, depth.shape[1] - 1)
    slope = np.minimum(1 / np.maximum(n, GRAZE), 5) * pixel
    shade = np.maximum((reach + 2) * slope, JUMP * reach / SHADOW * pixel)
    seen = (n > GRAZE) & (p[:, 2] > depth[r, c] - 2.5 * slope) & (p[:, 2] > front[r, c] - shade)
    row, col = row + view['aside'][0][r, c], col + view['aside'][1][r, c]
    colour = np.stack(
        [ndimage.map_coordinates(paint[..., k], [row, col], order=1, mode='nearest') for k in range(3)], 1
    )
    return colour, np.where(seen, np.maximum(n, 0) ** SHARP, 0)


def ease(x, low, high):
    """0 below low, 1 above high, and a smooth rise between."""
    t = np.clip((x - low) / (high - low), 0, 1)
    return t * t * (3 - 2 * t)


def weigh(views, pictures, points, facing):
    """The colour all views together give each point, and how well they see it."""
    total, colour, plain = np.zeros(len(points)), np.zeros((len(points), 3)), np.zeros(len(points))
    for view, name in views:
        c, w = look(view, pictures[name], points, facing)
        if view['turn'] % 180 == 0:
            plain = np.maximum(plain, ease(w ** (1 / SHARP), *PLAIN[name]))
        else:
            w = w * SIDE_SHARE * (1 - plain)
        colour += c * w[:, None]
        total += w
    return colour / np.maximum(total, 1e-9)[:, None], total


def beside_each(mesh):
    """Which points of the skin are joined by an edge, and how long each edge is."""
    a, b = mesh.edges_unique.T
    n = len(mesh.vertices)
    long = np.maximum(mesh.edges_unique_length, 1e-9)
    return sparse.csr_matrix((np.r_[long, long], (np.r_[a, b], np.r_[b, a])), (n, n))


def hidden(edges, points, colour, sure):
    """
    The paint of the skin no picture sees: each point takes the colour of the nearest well seen point, measured along
    the skin, so the neck paints the chin's underside and the collar beside it does not. Then it is evened out.
    """
    known = sure > 0.5
    _, _, source = csgraph.dijkstra(edges, indices=np.flatnonzero(known), min_only=True, return_predecessors=True)
    loose = np.flatnonzero(source < 0)
    source[loose] = np.flatnonzero(known)[cKDTree(points[known]).query(points[loose], workers=-1)[1]]
    out = colour[source]
    links = sparse.csr_matrix((np.ones(len(edges.data)), edges.indices, edges.indptr), edges.shape)
    many = np.maximum(links.sum(1).A1 if hasattr(links.sum(1), 'A1') else np.asarray(links.sum(1)).ravel(), 1)[:, None]
    for _ in range(SOFT):
        out = np.where(known[:, None], colour, (links @ out) / many)
    return out


def picture(corners, texel, image, turn, tall):
    """Draw the painted model flat from one side, on a clear ground, tall pixels high."""
    scale = tall / np.ptp(corners[..., 1])
    face, share = spread(corners * scale, 0.8)
    p = turned(at(corners, face, share), turn) * scale
    col, row = np.rint(p[:, 0] - p[:, 0].min()).astype(int), np.rint(p[:, 1].max() - p[:, 1]).astype(int)
    uv = np.rint(at(texel, face, share)).astype(int)
    out = np.zeros((row.max() + 1, col.max() + 1, 4), np.uint8)
    order = np.argsort(p[:, 2], kind='stable')
    out[row[order], col[order], :3] = image[uv[order, 1], uv[order, 0]]
    out[row, col, 3] = 255
    return out


def beside(art, drawn):
    """The art's figure and the painted model next to each other, the same height."""
    top, bottom, left, right = box(art[..., 3] > 127)
    a = Image.fromarray(art[top : bottom + 1, left : right + 1])
    a = a.resize((round(a.width * drawn.shape[0] / a.height), drawn.shape[0]), Image.LANCZOS)
    b = Image.fromarray(drawn)
    sheet = Image.new('RGBA', (a.width + b.width + 24, b.height), (236, 236, 240, 255))
    sheet.alpha_composite(a, (0, 0))
    sheet.alpha_composite(b, (a.width + 24, 0))
    return sheet


def paint(mesh, corners, texel, pictures, side, maps):
    """Paint the texture. Returns it with the views used and the share of the skin that a picture really saw."""
    views = [(see(corners, pictures['front'], 0), 'front'), (see(corners, pictures['back'], 180), 'back')]
    sides = {t: see(corners, pictures['side'], t) for t in (90, 270)}
    if side == 'auto':
        side = 'left' if sides[90]['overlap'] >= sides[270]['overlap'] else 'right'
    shown = 90 if side == 'left' else 270
    views += [(sides[shown], 'side'), (see(corners, pictures['side'][:, ::-1], 360 - shown), 'far')]
    pictures['far'] = pictures['side'][:, ::-1]
    paints = {name: colours(art) for name, art in pictures.items()}
    edges = beside_each(mesh)
    calm = np.asarray(mesh.vertex_normals)
    links = (edges > 0).astype(np.float32)
    for _ in range(CALM):
        calm = calm + links @ calm
        calm = calm / (np.linalg.norm(calm, axis=1, keepdims=True) + 1e-9)
    own, total = weigh(views, paints, np.asarray(mesh.vertices), calm)
    under = hidden(edges, np.asarray(mesh.vertices), own, ease(total, 0, SURE))
    face, share = spread(np.dstack([texel, np.zeros(texel.shape[:2])]), 0.7)
    spot = np.rint(at(texel, face, share)).astype(int)
    _, first = np.unique(spot[:, 1] * maps + spot[:, 0], return_index=True)
    face, share, spot = face[first], share[first], spot[first]
    facing = at(calm[mesh.faces], face, share)
    facing /= np.linalg.norm(facing, axis=1, keepdims=True) + 1e-9
    colour, total = weigh(views, paints, at(corners, face, share), facing)
    sure = ease(total, 0, SURE)[:, None]
    colour = colour * sure + at(under[mesh.faces], face, share) * (1 - sure)
    image, filled = np.zeros((maps, maps, 3), np.uint8), np.zeros((maps, maps), bool)
    image[spot[:, 1], spot[:, 0]] = np.clip(np.rint(colour), 0, 255)
    filled[spot[:, 1], spot[:, 0]] = True
    near = ndimage.distance_transform_edt(~filled, return_distances=False, return_indices=True)
    return image[near[0], near[1]], views, side, float(sure.mean())


def main():
    """Read the shape and its art, paint it, and write the model, the comparison pictures and the report."""
    ask = argparse.ArgumentParser(prog='shapepaint')
    ask.add_argument('shape')
    ask.add_argument('out')
    ask.add_argument('--art', nargs='+', required=True)
    ask.add_argument('--side', choices=('auto', 'left', 'right'), default='auto')
    ask.add_argument('--maps', type=int, choices=(1024, 2048, 4096), default=2048)
    o = ask.parse_args()
    pictures = {}
    for name, path in (a.split('=', 1) for a in o.art):
        with Image.open(path) as im:
            if im.mode != 'RGBA' or np.asarray(im)[..., 3].min() > 12:
                stop('%s is not a cut-out picture (RGBA with a clear ground)' % name)
            pictures[name] = np.asarray(im).copy()
    if set(pictures) != {'front', 'side', 'back'}:
        stop('the art is front, side and back')
    mesh = trimesh.load(o.shape, force='mesh')
    if not len(mesh.faces):
        stop('the shape holds no triangles')
    mesh = trimesh.Trimesh(mesh.vertices, mesh.faces)
    corners, normals = mesh.triangles, mesh.vertex_normals[mesh.faces]
    piece, way = charts(mesh)
    piece = unfold(mesh, piece, way, o.maps)
    flat = np.stack([flatten(corners[:, k], way) for k in range(3)], 1)
    texel = pack(flat, piece, o.maps)
    image, views, side, seen = paint(mesh, corners, texel, pictures, o.side, o.maps)
    os.makedirs(o.out, exist_ok=True)
    key = mesh.faces.reshape(-1).astype(np.int64) * (piece.max() + 1) + np.repeat(piece, 3)
    _, first, index = np.unique(key, return_index=True, return_inverse=True)
    uv = (texel.reshape(-1, 2)[first] + 0.5) / o.maps
    uv[:, 1] = 1 - uv[:, 1]
    look_ = trimesh.visual.material.PBRMaterial(
        name='painted', baseColorTexture=Image.fromarray(image), metallicFactor=0.0, roughnessFactor=0.9
    )
    made = trimesh.Trimesh(
        mesh.vertices[mesh.faces.reshape(-1)[first]],
        index.reshape(-1, 3),
        process=False,
        vertex_normals=normals.reshape(-1, 3)[first],
        visual=trimesh.visual.TextureVisuals(uv=uv, material=look_),
    )
    with open(os.path.join(o.out, 'painted.glb'), 'wb') as f:
        f.write(trimesh.exchange.gltf.export_glb(trimesh.Scene({'body': made}), include_normals=True))
    for view, name in views[:3]:
        beside(pictures[name], picture(corners, texel, image, view['turn'], 900)).save(
            os.path.join(o.out, 'view-%s.png' % name)
        )
    Image.fromarray(picture(corners, texel, image, 40, 900)).save(os.path.join(o.out, 'view-corner.png'))
    report = {'seen': round(seen, 4), 'side': side, 'pieces': int(piece.max() + 1), 'triangles': len(corners)}
    report['overlap'] = {name: round(view['overlap'], 4) for view, name in views[:3]}
    with open(os.path.join(o.out, 'shapepaint.json'), 'w', encoding='utf-8') as f:
        json.dump(report, f, indent=1)
    print(
        'shapepaint: %d triangles in %d pieces, %.0f%% of the skin seen by the art, outline overlap %s'
        % (len(corners), piece.max() + 1, 100 * seen, ', '.join('%s %.2f' % kv for kv in report['overlap'].items()))
    )


if __name__ == '__main__':
    main()
