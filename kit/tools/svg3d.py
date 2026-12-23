import sys
import os
import json
import math
import bpy

argv = sys.argv[sys.argv.index('--') + 1 :]
if len(argv) < 2:
    print('usage: svg3d.py -- <in.svg> <out.glb> [options]', file=sys.stderr)
    sys.exit(2)
src, out = argv[0], argv[1]


def flag(k, d):
    return float(argv[argv.index(k) + 1]) if k in argv else d


W, D, BV, FLAT = flag('--width', 0.5), flag('--depth', 0.03), flag('--bevel', 0.003), '--flat' in argv
if not (0.001 <= W <= 100 and 0.0002 <= D <= W and 0 <= BV < D / 2):
    print('svg3d: --width, --depth and --bevel do not fit together', file=sys.stderr)
    sys.exit(2)
head = open(src, 'rb').read(4096).lower()
if b'<svg' not in head:
    print('svg3d: %s is not an SVG drawing' % src, file=sys.stderr)
    sys.exit(2)
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_curve.svg(filepath=os.path.abspath(src))
curves = [o for o in bpy.context.scene.objects if o.type == 'CURVE']
solid = []
for o in curves:
    cu = o.data
    if not any(sp.use_cyclic_u for sp in cu.splines):
        bpy.data.objects.remove(o, do_unlink=True)
        continue
    cu.dimensions = '2D'
    cu.fill_mode = 'BOTH'
    solid.append(o)
if not solid:
    print('svg3d: no filled shape in %s (only open lines)' % src, file=sys.stderr)
    sys.exit(3)
from mathutils import Vector

xs = [(o.matrix_world @ Vector(c)).x for o in solid for c in o.bound_box]
span = max(xs) - min(xs) if xs else 0
if span <= 0:
    print('svg3d: the drawing has no width', file=sys.stderr)
    sys.exit(3)
k = (
    (W - 2 * BV) / span
)
for o in solid:
    o.data.extrude = max(D / 2 - BV, 0.0001) / k
    o.data.bevel_depth = BV / k
    o.data.bevel_resolution = 2 if BV > 0 else 0
bpy.ops.object.select_all(action='DESELECT')
for o in solid:
    o.select_set(True)
bpy.context.view_layer.objects.active = solid[0]
bpy.ops.object.convert(target='MESH')
meshes = [o for o in bpy.context.scene.objects if o.type == 'MESH']
for o in meshes:
    for p in o.data.polygons:
        p.use_smooth = False
bpy.ops.object.select_all(action='DESELECT')
for o in meshes:
    o.select_set(True)
bpy.context.view_layer.objects.active = meshes[0]
if len(meshes) > 1:
    bpy.ops.object.join()
ob = bpy.context.view_layer.objects.active
ob.name = os.path.splitext(os.path.basename(out))[0] or 'drawing'
ob.scale = (k, k, k)
bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
if not FLAT:
    ob.rotation_euler = (math.radians(90), 0, 0)
bpy.ops.object.transform_apply(location=False, rotation=True, scale=False)
bpy.ops.object.mode_set(mode='EDIT')
bpy.ops.mesh.select_all(action='SELECT')
bpy.ops.mesh.normals_make_consistent(inside=False)
bpy.ops.object.mode_set(mode='OBJECT')
P = [ob.matrix_world @ v.co for v in ob.data.vertices]
mn = [min(p[i] for p in P) for i in range(3)]
mx = [max(p[i] for p in P) for i in range(3)]
ob.location = (ob.location.x - (mn[0] + mx[0]) / 2, ob.location.y - (mn[1] + mx[1]) / 2, ob.location.z - mn[2])
bpy.ops.object.transform_apply(location=True, rotation=False, scale=False)
for m in ob.data.materials:
    if not m:
        continue
    col = tuple(m.diffuse_color)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    bs = nt.nodes.new('ShaderNodeBsdfPrincipled')
    mo = nt.nodes.new('ShaderNodeOutputMaterial')
    nt.links.new(bs.outputs['BSDF'], mo.inputs['Surface'])
    bs.inputs['Base Color'].default_value = col
    bs.inputs['Roughness'].default_value = 0.6
    bs.inputs['Metallic'].default_value = 0.0
tris = sum(len(p.vertices) - 2 for p in ob.data.polygons)
bpy.ops.export_scene.gltf(filepath=os.path.abspath(out), export_format='GLB', use_selection=False, export_apply=True)
rep = {
    'source': os.path.basename(src),
    'shapes': len(solid),
    'triangles': tris,
    'size_m': [round(mx[i] - mn[i], 4) for i in range(3)],
    'materials': [m.name for m in ob.data.materials if m],
    'standing': not FLAT,
}
json.dump(rep, open(os.path.splitext(out)[0] + '-svg3d.json', 'w'), indent=1)
print('svg3d: ' + json.dumps(rep))
