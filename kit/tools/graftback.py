import bpy
import bmesh
import sys

a = sys.argv[sys.argv.index('--') + 1 :]
z0, z1, xh, y0, pad = map(float, a[3:8])
bpy.ops.wm.read_factory_settings(use_empty=True)


def load(p):
    bpy.ops.wm.obj_import(filepath=p)
    return bpy.context.selected_objects[0]


B = load(a[0])
C = load(a[1])


def inreg(v, p):
    return z0 - p < v.co.y < z1 + p and abs(v.co.x) < xh + p and -v.co.z > y0 - p


for o, p, keep_in in ((B, 0.0, False), (C, pad, True)):
    bm = bmesh.new()
    bm.from_mesh(o.data)
    kill = (
        [
            f
            for f in bm.faces
            if (all(inreg(v, p) for v in f.verts) != keep_in) and (keep_in or any(inreg(v, p) for v in f.verts))
        ]
        if not keep_in
        else [f for f in bm.faces if not all(inreg(v, p) for v in f.verts)]
    )
    bmesh.ops.delete(bm, geom=kill, context='FACES')
    bmesh.ops.holes_fill(bm, edges=bm.edges, sides=0)
    bm.to_mesh(o.data)
    bm.free()
bpy.ops.object.select_all(action='DESELECT')
B.select_set(True)
C.select_set(True)
bpy.context.view_layer.objects.active = B
bpy.ops.object.join()
m = B.modifiers.new('r', 'REMESH')
m.mode = 'VOXEL'
m.voxel_size = 0.004
bpy.ops.object.modifier_apply(modifier='r')
m = B.modifiers.new('s', 'SMOOTH')
m.iterations = 2
bpy.ops.object.modifier_apply(modifier='s')
bpy.ops.wm.obj_export(
    filepath=a[2], export_selected_objects=True, export_materials=False, export_uv=False, export_normals=False
)
print('graftback verts', len(B.data.vertices))
