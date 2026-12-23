"""tools/meshblend.py (L1151) - ANY MODEL, ITS OWN LOOK, READY FOR THE RIG: the model tools/meshprep.py stood in the kit
frame becomes the blend rig/hands.py and rig/skel.py read (carved.blend: one mesh named `body` with its `rest` and
`restn` points, lights and a camera), wearing its own materials and textures, so a model with no art views can be
rigged to the fingers and skinned.

the owner 2026-12-14 13:19Z ("Get all the gaps closed"): the Rig workspace (the studio) gave the Rig Kit commands for
any model, but rig/hands.py and rig/skel.py read only rig/paint.py's carved.blend, and paint.py needs the art views and
tools/carve.py's proj.json. A download, a sculpt or a TripoSG shape had neither, so its chain stopped after
tools/addbones.py.

    <bpy python> tools/meshblend.py -- <carve_dir> [<out.blend>] [--plain] [--views 330,0,90,180] [--samples 16]

<carve_dir> is tools/meshprep.py's folder: carve.obj, meshprep.json and look.glb, the model's own parts with their
materials, UVs and textures, moved by meshprep exactly as carve.obj was (trimesh reads the model once for both, so a
part hung on a bone stands where the carve has it). look.glb is joined into one mesh; without it, or with --plain,
carve.obj takes a plain material. Any skeleton, shape key and animation is dropped: the Rig Kit gives it its own. The points are then
checked against carve.obj: the two must stand in the same place (within 1 mm of the height, the welded points
included), or it exits 3, because joints.py measured carve.obj. Writes <out.blend> (default <carve_dir>/carved.blend)
with the textures packed and view-NNN.png renders from --views, for a person to look at before rigging.
Exit 0, 3 when the joined model does not stand where carve.obj does, 2 on bad arguments.
"""

import os
import sys
import json
import math
import numpy as np
import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index('--') + 1 :] if '--' in sys.argv else []
pos = [
    a for i, a in enumerate(argv) if not a.startswith('--') and (i == 0 or argv[i - 1] not in ('--views', '--samples'))
]
if not pos:
    print(__doc__.split('\n\n')[2], file=sys.stderr)
    sys.exit(2)
src = os.path.abspath(pos[0])
out = os.path.abspath(pos[1]) if len(pos) > 1 else os.path.join(src, 'carved.blend')


def flag(n, d=None):
    return argv[argv.index(n) + 1] if n in argv else d


mpj = os.path.join(src, 'meshprep.json')
if not os.path.exists(mpj) or not os.path.exists(os.path.join(src, 'carve.obj')):
    print('%s needs carve.obj and meshprep.json: run tools/meshprep.py first' % src, file=sys.stderr)
    sys.exit(2)
M = json.load(open(mpj))
model = os.path.join(src, M['look']) if M.get('look') else ''


def obj(p):
    V = np.array([[float(x) for x in l.split()[1:4]] for l in open(p) if l.startswith('v ')])
    return np.c_[V[:, 0], -V[:, 2], V[:, 1]]


CV = obj(os.path.join(src, 'carve.obj'))
H = float(np.ptp(CV[:, 2]))

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
look = '--plain' not in argv and bool(model) and os.path.exists(model)
if look:
    bpy.ops.import_scene.gltf(filepath=model)
    meshes = [o for o in sc.objects if o.type == 'MESH']
    for o in meshes:
        for m in list(o.modifiers):
            if m.type == 'ARMATURE':
                o.modifiers.remove(m)
        if o.data.shape_keys:
            o.shape_key_clear()
        mw = o.matrix_world.copy()
        o.parent = None
        o.matrix_world = mw
    for o in [o for o in sc.objects if o.type != 'MESH']:
        bpy.data.objects.remove(o, do_unlink=True)
    for a in list(bpy.data.actions):
        bpy.data.actions.remove(a)
    bpy.ops.object.select_all(action='DESELECT')
    for o in meshes:
        o.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    if len(meshes) > 1:
        bpy.ops.object.join()
    body = bpy.context.view_layer.objects.active
    n = len(body.data.vertices)
    co = np.zeros(n * 3)
    body.data.vertices.foreach_get('co', co)
    P = co.reshape(-1, 3)
else:
    bpy.ops.wm.obj_import(filepath=os.path.join(src, 'carve.obj'))
    body = bpy.context.selected_objects[0]
    bpy.context.view_layer.objects.active = body
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    mat = bpy.data.materials.new('plain')
    mat.use_nodes = True
    mat.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value = (0.62, 0.58, 0.55, 1)
    body.data.materials.clear()
    body.data.materials.append(mat)
    n = len(body.data.vertices)
    co = np.zeros(n * 3)
    body.data.vertices.foreach_get('co', co)
    P = co.reshape(-1, 3)
body.name = 'body'
body.data.name = 'body'

try:
    from scipy.spatial import cKDTree

    d = cKDTree(CV).query(P)[0]
except ImportError:
    idx = np.linspace(0, len(P) - 1, min(len(P), 4000)).astype(int)
    d = np.array([np.min(np.linalg.norm(CV - p, axis=1)) for p in P[idx]])
far = float(d.max()) / H if len(d) else 1.0
print(
    'meshblend: %d points from %s, farthest %.2f mm from carve.obj (%.3f%% of the height)'
    % (len(P), os.path.basename(model) if look else 'carve.obj', far * H * 1000, far * 100)
)
if far > 0.001:
    print(
        'meshblend: the joined model does not stand where carve.obj does: run tools/meshprep.py again on this model',
        file=sys.stderr,
    )
    sys.exit(3)

bpy.ops.object.select_all(action='DESELECT')
body.select_set(True)
bpy.context.view_layer.objects.active = body
bpy.ops.object.shade_smooth()
me = body.data
ra = me.attributes.new('rest', 'FLOAT_VECTOR', 'POINT')
rn = me.attributes.new('restn', 'FLOAT_VECTOR', 'POINT')
co = np.zeros(len(me.vertices) * 3)
me.vertices.foreach_get('co', co)
ra.data.foreach_set('vector', co)
nn = np.zeros(len(me.vertices) * 3)
me.vertices.foreach_get('normal', nn)
rn.data.foreach_set('vector', nn)

sc.render.engine = 'CYCLES'
sc.cycles.samples = int(flag('--samples', 16))
sc.cycles.use_denoising = False
sc.render.resolution_x = 640
sc.render.resolution_y = 800
sc.render.film_transparent = False
w = bpy.data.worlds.new('world')
sc.world = w
w.use_nodes = True
w.node_tree.nodes['Background'].inputs['Color'].default_value = (0.2, 0.2, 0.22, 1)
w.node_tree.nodes['Background'].inputs['Strength'].default_value = 0.35
k = H / 1.8
for nm, loc, en, sz in [
    ('key', (-1.8, -2.6, 2.6), 120, 1.6),
    ('fill', (2.4, -2.2, 1.4), 40, 2.5),
    ('rim', (1.2, 2.4, 2.4), 120, 1.2),
]:
    Lt = bpy.data.lights.new(nm, 'AREA')
    Lt.energy = en * k * k
    Lt.size = sz * k
    lo = bpy.data.objects.new(nm, Lt)
    lo.location = Vector(loc) * k
    sc.collection.objects.link(lo)
    lo.rotation_euler = (-lo.location + Vector((0, 0, 0.9 * k))).to_track_quat('-Z', 'Y').to_euler()
cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam'))
sc.collection.objects.link(cam)
sc.camera = cam
cam.data.lens = 50
odir = os.path.dirname(out)
os.makedirs(odir, exist_ok=True)
for a in [int(v) for v in flag('--views', '330,0,90,180').split(',') if v.strip()]:
    t = math.radians(a)
    dv = Vector((math.sin(t), -math.cos(t), 0.12))
    aim = Vector((0, 0, H * 0.52))
    cam.location = aim + dv.normalized() * (H * 1.55)
    cam.rotation_euler = (aim - cam.location).to_track_quat('-Z', 'Y').to_euler()
    sc.render.filepath = os.path.join(odir, 'view-%03d.png' % a)
    bpy.ops.render.render(write_still=True)
bpy.ops.file.pack_all()
bpy.ops.wm.save_as_mainfile(filepath=out)
print('meshblend: wrote %s (%s)' % (out, 'its own materials' if look else 'a plain material'))
