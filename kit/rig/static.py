import sys
import os
import json
import math
import struct
import bpy
import numpy as np
from mathutils import Vector
import addon_utils
from PIL import Image

argv = sys.argv[sys.argv.index('--') + 1 :]
src, out = argv[0], argv[1]


def flag(n, d=None):
    return argv[argv.index(n) + 1] if n in argv else d


sid = flag('--id', 'character')
size = int(flag('--size', 1024))
tris = int(flag('--tris', 40000))
keep = tuple(flag('--keep', 'part_,prop_,hand_,body,tail,ear_,paw_').split(','))
os.makedirs(out, exist_ok=True)
bpy.ops.wm.open_mainfile(filepath=os.path.abspath(src))

addon_utils.enable('cycles')
sc = bpy.context.scene
dg = bpy.context.evaluated_depsgraph_get()

frozen = []
for o in [o for o in sc.objects if o.type == 'MESH']:
    if o.hide_render or o.get('undressed') or not o.name.startswith(keep):
        continue
    me = bpy.data.meshes.new_from_object(o.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg)
    me.transform(o.matrix_world)
    import bmesh as _bm

    b_ = _bm.new()
    b_.from_mesh(me)
    if b_.faces and all(e.is_manifold for e in b_.edges):
        c_ = sum((f.calc_center_median() for f in b_.faces), Vector()) / len(b_.faces)
        if sum(1 for f in b_.faces if (f.calc_center_median() - c_).dot(f.normal) > 0) < 0.3 * len(b_.faces):
            _bm.ops.reverse_faces(b_, faces=b_.faces[:])
            b_.to_mesh(me)
            print('static: %s was inside out, turned' % o.name)
    b_.free()
    no = bpy.data.objects.new('frz_' + o.name, me)
    sc.collection.objects.link(no)
    frozen.append(no)
for o in list(sc.objects):
    if o not in frozen:
        bpy.data.objects.remove(o, do_unlink=True)
bpy.ops.object.select_all(action='DESELECT')
for o in frozen:
    o.select_set(True)
bpy.context.view_layer.objects.active = frozen[0]
bpy.ops.object.join()
ob = bpy.context.object
ob.name = sid
zmin = min(v.co.z for v in ob.data.vertices)
top = max(v.co.z for v in ob.data.vertices)
height = float(flag('--height', top - zmin))
for v in ob.data.vertices:
    v.co.z -= zmin
hi = ob.copy()
hi.data = ob.data.copy()
hi.name = sid + '_full'
sc.collection.objects.link(hi)
n0 = sum(len(p.vertices) - 2 for p in ob.data.polygons)
if n0 > tris:
    bpy.ops.object.select_all(action='DESELECT')
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    dm = ob.modifiers.new('dec', 'DECIMATE')
    dm.ratio = tris / n0
    bpy.ops.object.modifier_apply(modifier='dec')

uvb = ob.data.uv_layers.new(name='bake')
ob.data.uv_layers.active = uvb
bpy.ops.object.mode_set(mode='EDIT')
bpy.ops.mesh.select_all(action='SELECT')
bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.003)
bpy.ops.uv.pack_islands(margin=0.002)
bpy.ops.object.mode_set(mode='OBJECT')
img = {}
for kind in ('color', 'ao', 'normal'):
    im = bpy.data.images.new(kind, size, size, float_buffer=False)
    im.colorspace_settings.name = 'sRGB' if kind == 'color' else 'Non-Color'
    img[kind] = im


def target(im):
    for m in ob.data.materials:
        if m is None or not m.use_nodes:
            continue
        nt = m.node_tree
        n = nt.nodes.get('bake') or nt.nodes.new('ShaderNodeTexImage')
        n.name = 'bake'
        n.image = im
        for x in nt.nodes:
            x.select = False
        n.select = True
        nt.nodes.active = n


for (
    m
) in ob.data.materials:
    b = m.node_tree.nodes.get('Principled BSDF') if m and m.use_nodes else None
    if b:
        for l in list(b.inputs['Metallic'].links):
            m.node_tree.links.remove(l)
        b.inputs['Metallic'].default_value = 0.0
sc.render.engine = 'CYCLES'
sc.cycles.samples = 16
sc.render.bake.margin = 6
bpy.ops.object.select_all(action='DESELECT')
hi.select_set(True)
ob.select_set(True)
bpy.context.view_layer.objects.active = ob
sc.render.bake.use_selected_to_active = True
sc.render.bake.cage_extrusion = float(flag('--cage', 0.01))
sc.render.bake.max_ray_distance = float(
    flag('--ray', 0.03)
)
target(img['color'])
sc.render.bake.use_pass_direct = False
sc.render.bake.use_pass_indirect = False
sc.render.bake.use_pass_color = True
bpy.ops.object.bake(type='DIFFUSE')
target(img['ao'])
sc.cycles.samples = 32
bpy.ops.object.bake(type='AO')
target(img['normal'])
bpy.ops.object.bake(type='NORMAL', normal_space='TANGENT')
bpy.data.objects.remove(hi, do_unlink=True)

px = lambda im: np.array(im.pixels[:]).reshape(size, size, 4)[::-1, :, :3]
col, ao, nor = px(img['color']), px(img['ao']), px(img['normal'])
ao = 0.35 + 0.65 * ao
Image.fromarray((np.clip(col * ao, 0, 1) * 255).astype('uint8')).save(os.path.join(out, f'{sid}.webp'), quality=88)
Image.fromarray((np.clip(nor, 0, 1) * 255).astype('uint8')).save(os.path.join(out, f'{sid}-n.webp'), quality=90)

me = ob.data
me.calc_loop_triangles()
uvl = me.uv_layers.active.data
cn = np.zeros(len(me.loops) * 3)
me.corner_normals.foreach_get('vector', cn) if hasattr(me, 'corner_normals') else None
cn = cn.reshape(-1, 3)
key = {}
P, N, U = [], [], []
I = []
for tri in me.loop_triangles:
    for li in tri.loops:
        l = me.loops[li]
        c = me.vertices[l.vertex_index].co
        uv = uvl[li].uv
        nrm = cn[li]
        k2 = (
            l.vertex_index,
            round(uv.x, 5),
            round(uv.y, 5),
            round(float(nrm[0]), 2),
            round(float(nrm[1]), 2),
            round(float(nrm[2]), 2),
        )
        if k2 not in key:
            key[k2] = len(P)
            P.append((c.x, c.z, -c.y))
            N.append((nrm[0], nrm[2], -nrm[1]))
            U.append((uv.x, uv.y))
        I.append(key[k2])
with open(os.path.join(out, f'{sid}.bin'), 'wb') as f:
    for p in P:
        f.write(struct.pack('<3f', *p))
    for n in N:
        f.write(struct.pack('<4b', *(max(-127, min(127, int(round(float(c) * 127)))) for c in n), 0))
    for u in U:
        f.write(struct.pack('<2H', *(max(0, min(65535, int(round(c * 65535)))) for c in u)))
    for _ in U:
        f.write(struct.pack('<2f', 0.0, 0.0))
    for i in I:
        f.write(struct.pack('<I', i))
nv = len(P)
meta = {
    'id': sid,
    'name': flag('--name', sid.title()),
    'height': round(height, 4),
    'verts': nv,
    'tris': len(I) // 3,
    'layout': {
        'position': [0, nv * 12],
        'normal': [nv * 12, nv * 4],
        'uv': [nv * 16, nv * 4],
        'uv1': [nv * 20, nv * 8],
        'index': [nv * 28, len(I) * 4],
    },
    'map': f'{sid}.webp',
    'normalMap': f'{sid}-n.webp',
    'size': size,
    'groups': [{'start': 0, 'count': len(I), 'detail': None}],
    'axes': 'y up, faces +z (three.js)',
    'rig': 'character-rig-kit static.py '
    + open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'VERSION.json'))
    .read()
    .split('"version": "')[1]
    .split('"')[0]
    if os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'VERSION.json'))
    else 'character-rig-kit static.py',
}
json.dump(meta, open(os.path.join(out, f'{sid}.json'), 'w'), indent=1)
print(f'static {sid}: {nv} verts, {len(I) // 3} tris, {height:.2f} m tall, {size}px colour and normal maps')
