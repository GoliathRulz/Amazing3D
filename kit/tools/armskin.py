"""Arm skin: clothes paint laid on a bare arm becomes the arm's own skin colour (L1187).

In a painting a bare arm often hangs in front of the clothes (an apron string, a strap, a skirt), and projecting the
painting onto the model lays those clothes on the arm. This tool finds the bare arm on the body (forearm and hand
weight, the upper arm past --up of its length, and points within --near of the upper arm's line past --up), masks those
faces in the paint UV map, and repaints every pixel there farther than --far from the arm's median skin colour with
that skin colour, keeping the pixel's own lightness.

Usage: blender --background --python tools/armskin.py -- in.blend out.blend [--far 0.18] [--up 0.6] [--near 0.085]
    [--mesh body] [--skel skel] [--uv paint]

Flow: open the blend, score each point as bare arm, draw the arm faces into a UV mask, repaint off-skin pixels, write
the texture beside out.blend as <out>-body.png, pack it into a new image (a packed image's edited pixels are lost on
save), save out.blend.
Works with: rig/paint.py (the projection that lays the clothes on), tools/armclean.py (weights, not paint).
"""

import os
import sys

import numpy as np
from PIL import Image, ImageDraw

UPPER_ARM = 'upper_arm.'


FAR = 0.18
UP = 0.6
NEAR = 0.085


def flag(a, name, default):
    """Read the value after a --name flag in the argument list a, or the default."""
    return type(default)(a[a.index(name) + 1]) if name in a else default


def score_vertex(along, cut, gi, near, o, score, seg, up, v):
    p = o.matrix_world @ v.co
    w = sum(e.weight for e in v.groups if gi[e.group].split('.')[0] in ('forearm', 'hand'))
    if v.index in along:
        s, f, r = along[v.index]
        if f > 0.3 and r < cut[s]:
            w += 1
    for s in 'LR':
        h, t = seg[s]
        d = t - h
        f = (p - h).dot(d) / d.length_squared
        if up < f < 1.05 and (p - (h + d * f)).length < near:
            w += 1
    for e in v.groups:
        n = gi[e.group]
        if n.startswith(UPPER_ARM) and e.weight > 0.15:
            h, t = seg[n[-1]]
            d = t - h
            if (p - h).dot(d) / d.length_squared > up:
                w += 1
    score[v.index] = w


def arm_score(o, sk, up, near):
    """Score every point of mesh object o; a score over 0.5 means bare arm."""
    gi = {g.index: g.name for g in o.vertex_groups}
    seg = {}
    for s in 'LR':
        b = sk.data.bones[UPPER_ARM + s]
        seg[s] = (sk.matrix_world @ b.head_local, sk.matrix_world @ b.tail_local)
    along, radii = {}, {'L': [], 'R': []}
    for v in o.data.vertices:
        for e in v.groups:
            n = gi[e.group]
            if n.startswith(UPPER_ARM) and e.weight > 0.5:
                h, t = seg[n[-1]]
                p = o.matrix_world @ v.co
                d = t - h
                f = (p - h).dot(d) / d.length_squared
                r = (p - (h + d * f)).length
                along[v.index] = (n[-1], f, r)
                radii[n[-1]].append((f, r))
    cut = {}
    for s, rows in radii.items():
        if not rows:
            continue
        rows = np.array(rows)
        sleeve = np.median(rows[(rows[:, 0] > 0.1) & (rows[:, 0] < 0.25), 1])
        bare = np.median(rows[(rows[:, 0] > 0.7) & (rows[:, 0] < 0.85), 1])
        cut[s] = 0.5 * (sleeve + bare)
    score = np.zeros(len(o.data.vertices))
    for v in o.data.vertices:
        score_vertex(along, cut, gi, near, o, score, seg, up, v)
    return score


def repaint(me, score, far, uvname):
    """Repaint off-skin pixels inside the bare-arm faces; returns (pixels, count, image)."""
    img = [n.image for n in me.materials[0].node_tree.nodes if n.type == 'TEX_IMAGE'][0]
    W, H = img.size
    px = np.array(img.pixels[:], dtype=np.float32).reshape(H, W, 4)
    mask = Image.new('L', (W, H), 0)
    d = ImageDraw.Draw(mask)
    uv = me.uv_layers[uvname].data
    for p in me.polygons:
        if score[list(p.vertices)].min() > 0.5:
            d.polygon([(uv[li].uv[0] * W, (1 - uv[li].uv[1]) * H) for li in p.loop_indices], fill=255)
    m = np.asarray(mask)[::-1] > 0
    rgb = px[..., :3]
    sel = rgb[m]
    skinlike = (sel[:, 0] > sel[:, 1]) & (sel[:, 1] > sel[:, 2]) & (sel[:, 0] - sel[:, 2] > 0.08)
    skin = np.median(sel[skinlike], 0)
    bad = m & (np.linalg.norm(rgb - skin, axis=2) > far)
    lum = rgb[bad].mean(1, keepdims=True)
    rgb[bad] = np.clip(skin * np.clip(lum / skin.mean(), 0.6, 1.15), 0, 1)
    px[..., :3] = rgb
    return px, int(bad.sum()), img


def main():
    """Repaint the bare arms of the blend named on the command line and save the result."""
    import bpy

    a = sys.argv[sys.argv.index('--') + 1 :]
    src, dst = a[0], a[1]
    bpy.ops.wm.open_mainfile(filepath=src)
    sc = bpy.context.scene
    o = sc.objects[flag(a, '--mesh', 'body')]
    score = arm_score(o, sc.objects[flag(a, '--skel', 'skel')], flag(a, '--up', UP), flag(a, '--near', NEAR))
    px, n, img = repaint(o.data, score, flag(a, '--far', FAR), flag(a, '--uv', 'paint'))
    print('armskin: repainted %d px' % n)
    W, H = img.size
    out = os.path.splitext(dst)[0] + '-body.png'
    ni = bpy.data.images.new(img.name + '_arm', W, H, alpha=True)
    ni.pixels[:] = px.ravel()
    ni.filepath_raw = out
    ni.file_format = 'PNG'
    ni.save()
    li = bpy.data.images.load(out)
    li.pack()
    for node in o.data.materials[0].node_tree.nodes:
        if node.type == 'TEX_IMAGE' and node.image == img:
            node.image = li
    name = img.name
    bpy.data.images.remove(img)
    bpy.data.images.remove(ni)
    li.name = name
    bpy.ops.wm.save_as_mainfile(filepath=dst)


if __name__ == '__main__':
    main()
