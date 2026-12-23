import bpy
import bmesh
import sys
import numpy as np

a = sys.argv[sys.argv.index('--') + 1 :]
body, head, out, cut, hx, cx, cz = a[0], a[1], a[2], float(a[3]), float(a[4]), float(a[5]), float(a[6])
bpy.ops.wm.read_factory_settings(use_empty=True)


def load(p):
    bpy.ops.wm.obj_import(filepath=p)
    return bpy.context.selected_objects[0]


B = load(body)
H = load(head)
N = load(a[7])
co = np.array([v.co[:] for v in B.data.vertices])
wy = np.clip((co[:, 1] - cut) / 0.06, 0, 1)
wx = np.clip((hx - np.abs(co[:, 0] - cx)) / 0.05, 0, 1)
f = 1 - float(a[9]) * wy * wx
co[:, 0] = cx + (co[:, 0] - cx) * f
co[:, 2] = cz + (co[:, 2] - cz) * f
B.data.vertices.foreach_set('co', co.ravel())
B.data.update()
bm = bmesh.new()
bm.from_mesh(H.data)
kill = [f_ for f_ in bm.faces if any(v.co.y < cut - 0.03 for v in f_.verts)]
bmesh.ops.delete(bm, geom=kill, context='FACES')
for v in bm.verts:
    v.co.y = min(v.co.y, 1.716)
bmesh.ops.holes_fill(bm, edges=bm.edges, sides=0)
bm.to_mesh(H.data)
bm.free()
bm = bmesh.new()
bm.from_mesh(N.data)
lo = float(a[8])
kill = [f_ for f_ in bm.faces if any(v.co.y < lo or v.co.y > cut + 0.03 or abs(v.co.x - cx) > hx for v in f_.verts)]
bmesh.ops.delete(bm, geom=kill, context='FACES')
bmesh.ops.holes_fill(bm, edges=bm.edges, sides=0)
bm.to_mesh(N.data)
bm.free()
bpy.ops.object.select_all(action='DESELECT')
B.select_set(True)
H.select_set(True)
N.select_set(True)
bpy.context.view_layer.objects.active = B
bpy.ops.object.join()
m = B.modifiers.new('r', 'REMESH')
m.mode = 'VOXEL'
m.voxel_size = 0.004
bpy.ops.object.modifier_apply(modifier='r')
bpy.ops.wm.obj_export(
    filepath=out, export_selected_objects=True, export_materials=False, export_uv=False, export_normals=False
)
print('graft verts', len(B.data.vertices))
