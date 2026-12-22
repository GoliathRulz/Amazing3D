import bpy
import sys
import json
import os
from mathutils import Vector

a = sys.argv[sys.argv.index('--') + 1 :]
src, out = a[0], a[1]


def flag(n, d):
    return a[a.index(n) + 1] if n in a else d


PX = int(flag('--px', 1000))
VIEWS = flag('--views', 'front,side,back').split(',')
if src.endswith('.blend'):
    bpy.ops.wm.open_mainfile(filepath=os.path.abspath(src))
    for o_ in list(bpy.data.objects):
        if o_.type not in ('MESH', 'ARMATURE') or o_.hide_get() or o_.hide_render:
            bpy.data.objects.remove(o_, do_unlink=True)
else:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for o_ in list(bpy.data.objects):
        bpy.data.objects.remove(o_, do_unlink=True)
    bpy.ops.import_scene.gltf(filepath=os.path.abspath(src))
sc = bpy.context.scene
for o in sc.objects:
    if o.animation_data:
        o.animation_data.action = None
    if o.type == 'ARMATURE':
        for pb in o.pose.bones:
            pb.location = (0, 0, 0)
            pb.rotation_quaternion = (1, 0, 0, 0)
            pb.rotation_euler = (0, 0, 0)
            pb.scale = (1, 1, 1)
shapes_ = {pb.custom_shape for o in sc.objects if o.type == 'ARMATURE' for pb in o.pose.bones if pb.custom_shape}
for o in list(sc.objects):
    if o in shapes_:
        bpy.data.objects.remove(o, do_unlink=True)
bpy.context.view_layer.update()
dg = bpy.context.evaluated_depsgraph_get()
lo = Vector((1e9,) * 3)
hi = Vector((-1e9,) * 3)
for o in sc.objects:
    if o.type != 'MESH' or o.hide_render:
        continue
    me = o.evaluated_get(dg).to_mesh()
    for v in me.vertices:
        p = o.matrix_world @ v.co
        lo = Vector(map(min, lo, p))
        hi = Vector(map(max, hi, p))
    o.evaluated_get(dg).to_mesh_clear()
sc.render.engine = 'CYCLES'
sc.cycles.device = 'CPU'
sc.cycles.samples = int(flag('--samples', 8))
sc.cycles.use_denoising = False
w = bpy.data.worlds.new('w')
sc.world = w
w.use_nodes = True
w.node_tree.nodes['Background'].inputs[1].default_value = 1.6
sc.render.film_transparent = True
sc.render.resolution_x = PX
sc.render.resolution_y = PX
cam = bpy.data.cameras.new('c')
cam.type = 'ORTHO'
co = bpy.data.objects.new('c', cam)
sc.collection.objects.link(co)
sc.camera = co
mid = (lo + hi) / 2
ext = hi - lo
SET = {'front': ((0, -1, 0), 'x', 1), 'side': ((1, 0, 0), 'y', 1), 'back': ((0, 1, 0), 'x', -1)}
for v in VIEWS:
    d, ax, sg = SET[v]
    d = Vector(d)
    horiz = ext.x if ax == 'x' else ext.y
    cam.ortho_scale = max(ext.z, horiz) * 1.08
    co.location = mid + d * 20
    co.rotation_euler = d.to_track_quat('Z', 'Y').to_euler()
    sc.render.filepath = os.path.abspath(out + '-' + v + '.png')
    bpy.ops.render.render(write_still=True)
    hc = mid.x if ax == 'x' else mid.y
    json.dump(
        {
            'view': v,
            'mpp': cam.ortho_scale / PX,
            'w': PX,
            'h': PX,
            'c': [hc, mid.z],
            'axis': ax,
            'sign': sg,
            'bbox': [list(lo), list(hi)],
        },
        open(out + '-' + v + '.json', 'w'),
    )
    print('orthoshot: %s-%s.png, %.4f m a pixel' % (out, v, cam.ortho_scale / PX))
