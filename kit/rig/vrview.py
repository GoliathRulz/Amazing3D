"""rig/vrview.py - a built person as a headset shows her to someone standing beside her: life size, at her own eye
height, each eye's picture rendered with the headset's lens angle and pixels, so a face that only passed its close-up
checks can be judged where the player meets it. Run inside Blender's Python (bpy).

    python3 rig/vrview.py -- <painted.blend> <out_dir> [--far 1.0] [--near 0.4] [--samples 32]

The headset is HEADSET (per-eye pixels and lens angle; the default is a current standalone headset's published
figures). Flow: the viewer's eyes stand IPD apart at the person's eye height, FAR metres in front of her face, looking
at it; each eye is rendered, cut to the head. The person's height is measured from the posed body, and each skin
triangle of the head is projected at NEAR (a viewer leaning in) to give the skin picture's texels per screen pixel.
Writes out_dir/left.png, right.png (the head's crop of each eye), pair.png (the two side by side, ZOOM times),
the same with -near from NEAR, and vr.json
({"height_m", "eye_height_m", "face_px", "texels_per_px": {"median", "p10"}, "triangles": {object: n}}), and prints it.
The art's expression (POSE, a json of shape key values) is held when given.

Works with: rig/human.py (builds the person), rig/tunerender.py (the same light), tools/facemake.py (the gate).
"""

import json
import math
import os
import sys

import bpy
import numpy as np
from PIL import Image

HEADSET = {'px': (2064, 2208), 'fov': (110.0, 96.0)}
IPD = 0.063
HEAD_BOX = 0.32
KEY_E, FILL = 1.6, 0.8
ZOOM = 3

a = sys.argv[sys.argv.index('--') + 1 :]
blend, out = a[0], a[1]


def opt(name, default):
    """A --name value from the command line, or default."""
    return float(a[a.index(name) + 1]) if name in a else default


far, near, samples = opt('--far', 1.0), opt('--near', 0.4), int(opt('--samples', 32))
os.makedirs(out, exist_ok=True)
bpy.ops.wm.open_mainfile(filepath=blend)
sc = bpy.context.scene
for k, v in (json.load(open(os.environ['POSE'])) if os.environ.get('POSE') else {}).items():
    for o in sc.objects:
        if o.type == 'MESH' and o.data.shape_keys and k in o.data.shape_keys.key_blocks:
            o.data.shape_keys.key_blocks[k].value = v
dg = bpy.context.evaluated_depsgraph_get()


def area(Q):
    """The area of a flat polygon from its corners (the shoelace sum)."""
    return 0.5 * abs(np.dot(Q[:, 0], np.roll(Q[:, 1], 1)) - np.dot(Q[:, 1], np.roll(Q[:, 0], 1)))


def points(o):
    """An object's posed points in world space."""
    e = o.evaluated_get(dg)
    m = e.to_mesh()
    p = np.array([tuple(o.matrix_world @ v.co) for v in m.vertices])
    e.to_mesh_clear()
    return p


body, eyes = sc.objects['body'], sc.objects.get('eyes')
B = points(body)
E = points(eyes) if eyes else B[B[:, 2] > np.percentile(B[:, 2], 95)]
eye_z = float(E[:, 2].mean())
face_y = float(B[B[:, 2] > eye_z - 0.12][:, 1].min())
sc.render.engine = 'CYCLES'
sc.cycles.samples, sc.cycles.device = samples, 'CPU'
sc.view_settings.view_transform, sc.view_settings.look = 'Standard', 'None'
w = bpy.data.worlds.new('w')
sc.world = w
w.use_nodes = True
w.node_tree.nodes['Background'].inputs[0].default_value = (0.5, 0.5, 0.5, 1)
w.node_tree.nodes['Background'].inputs[1].default_value = FILL
ld = bpy.data.lights.new('key', 'SUN')
ld.energy, ld.angle = KEY_E, 0.5
lo = bpy.data.objects.new('key', ld)
sc.collection.objects.link(lo)
lo.rotation_euler = (math.radians(70), 0, math.radians(-30))
cd = bpy.data.cameras.new('eye')
cd.sensor_fit, cd.sensor_width = 'HORIZONTAL', 36.0
cd.lens = 18.0 / math.tan(math.radians(HEADSET['fov'][0] / 2))
cam = bpy.data.objects.new('eye', cd)
sc.collection.objects.link(cam)
sc.camera = cam
cam.rotation_euler = (math.radians(90), 0, 0)
W, H = HEADSET['px']
sc.render.resolution_x, sc.render.resolution_y = W, H
px_per_m = W / (2 * far * math.tan(math.radians(HEADSET['fov'][0] / 2)))
sc.render.use_border, sc.render.use_crop_to_border = True, True


def eye_pair(dist, tag):
    """Both eyes' pictures from dist metres, each cut to HEAD_BOX round the face (L1421: at 1 m that crop is about
    230 pixels, so a second pair at NEAR shows what leaning in shows). Returns the two files."""
    half = HEAD_BOX * W / (2 * dist * math.tan(math.radians(HEADSET['fov'][0] / 2))) / 2
    sc.render.border_min_x, sc.render.border_max_x = max(0.0, 0.5 - half / W), min(1.0, 0.5 + half / W)
    sc.render.border_min_y, sc.render.border_max_y = max(0.0, 0.5 - half / H), min(1.0, 0.5 + half / H)
    got = []
    for side, dx in (('left', -IPD / 2), ('right', IPD / 2)):
        cam.location = (dx, face_y - dist, eye_z)
        sc.render.filepath = os.path.join(out, side + tag + '.png')
        bpy.ops.render.render(write_still=True)
        got.append(sc.render.filepath)
    return got


pics = {'': eye_pair(far, ''), '-near': eye_pair(near, '-near')}

me = body.evaluated_get(dg).to_mesh()
uv = me.uv_layers.active.data
tex = next(
    (
        n.image.size[0]
        for m in body.data.materials
        if m and m.node_tree
        for n in m.node_tree.nodes
        if n.type == 'TEX_IMAGE' and n.image
    ),
    0,
)
f_px = W / (2 * math.tan(math.radians(HEADSET['fov'][0] / 2)))
ratios = []
for p in me.polygons:
    P = np.array([tuple(body.matrix_world @ me.vertices[v].co) for v in p.vertices])
    if P[:, 2].mean() < eye_z - 0.14 or P[:, 1].mean() > face_y + 0.06:
        continue
    d = P[:, 1] - (face_y - near)
    if (d <= 0).any():
        continue
    S = np.c_[P[:, 0] * f_px / d, P[:, 2] * f_px / d]
    U = np.array([tuple(uv[i].uv) for i in p.loop_indices]) * tex

    s = area(S)
    if s > 1e-6:
        ratios.append(math.sqrt(area(U) / s))
body.evaluated_get(dg).to_mesh_clear()
tri = {
    o.name: sum(len(p.vertices) - 2 for p in o.data.polygons)
    for o in sc.objects
    if o.type == 'MESH' and o.visible_get()
}
r = np.array(ratios) if ratios else np.zeros(1)
res = {
    'headset': HEADSET,
    'far_m': far,
    'near_m': near,
    'height_m': round(float(B[:, 2].max() - B[:, 2].min()), 3),
    'eye_height_m': round(eye_z - float(B[:, 2].min()), 3),
    'face_px': round(float(np.ptp(B[B[:, 2] > eye_z - 0.12][:, 0])) * px_per_m, 1),
    'texels_per_px': {'median': round(float(np.median(r)), 2), 'p10': round(float(np.percentile(r, 10)), 2)},
    'triangles': tri,
}
for tag, files in pics.items():
    L, R = (Image.open(p).convert('RGB') for p in files)
    k = ZOOM if not tag else 1
    L, R = (im.resize((im.size[0] * k, im.size[1] * k), Image.NEAREST) for im in (L, R))
    pair = Image.new('RGB', (L.size[0] * 2, L.size[1]))
    pair.paste(L, (0, 0))
    pair.paste(R, (L.size[0], 0))
    pair.save(os.path.join(out, 'pair' + tag + '.png'))
json.dump(res, open(os.path.join(out, 'vr.json'), 'w'), indent=1)
print('vrview: ' + json.dumps(res))
