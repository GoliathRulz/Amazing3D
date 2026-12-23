import sys
import os
import json
import math
import bpy
import bmesh
import numpy as np
from mathutils.bvhtree import BVHTree

argv = sys.argv[sys.argv.index('--') + 1 :]
if len(argv) < 2:
    print('usage: gameready.py -- <in.glb|obj> <out.glb> [options]', file=sys.stderr)
    sys.exit(2)
src, out = argv[0], argv[1]


def flag(k, d=None):
    return argv[argv.index(k) + 1] if k in argv else d


TRIS = int(flag('--tris', 60000))
QUAD = '--quad' in argv
KEEP = None if '--keep-none' in argv else float(flag('--keep-above', 0.86))
MAPS = int(flag('--maps', 2048))
SAMPLES = int(flag('--samples', 16))
MAXDEV = float(flag('--max-dev', 0.004))
UV = flag('--uv', 'xatlas')
if QUAD and KEEP is not None:
    print(
        'gameready: --quad rebuilds every face, the head too (the face rule): give --keep-none to remesh a model with no face',
        file=sys.stderr,
    )
    sys.exit(2)
if MAPS not in (512, 1024, 2048, 4096):
    print('gameready: --maps is 512, 1024, 2048 or 4096', file=sys.stderr)
    sys.exit(2)

bpy.ops.wm.read_factory_settings(use_empty=True)
if src.lower().endswith('.obj'):
    bpy.ops.wm.obj_import(filepath=os.path.abspath(src))
else:
    bpy.ops.import_scene.gltf(filepath=os.path.abspath(src))
sc = bpy.context.scene
meshes = [o for o in sc.objects if o.type == 'MESH']
if not meshes:
    print('gameready: %s has no mesh' % src, file=sys.stderr)
    sys.exit(2)
for o in meshes:
    for m in [m for m in o.modifiers if m.type == 'ARMATURE']:
        o.modifiers.remove(m)
    if o.data.shape_keys:
        o.shape_key_clear()
    mw = o.matrix_world.copy()
    o.parent = None
    o.matrix_world = mw
for o in list(sc.objects):
    if o.type != 'MESH':
        bpy.data.objects.remove(o, do_unlink=True)
bpy.ops.object.select_all(action='DESELECT')
for o in meshes:
    o.select_set(True)
bpy.context.view_layer.objects.active = meshes[0]
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
if len(meshes) > 1:
    bpy.ops.object.join()
hi = bpy.context.view_layer.objects.active
hi.name = 'high'
for p in hi.data.polygons:
    p.use_smooth = True
P = np.array([v.co[:] for v in hi.data.vertices])
zmin, zmax = P[:, 2].min(), P[:, 2].max()
H = zmax - zmin


def tri_count(o):
    return sum(len(p.vertices) - 2 for p in o.data.polygons)


T0 = tri_count(hi)
lo = hi.copy()
lo.data = hi.data.copy()
lo.name = 'body'
sc.collection.objects.link(lo)
bpy.ops.object.select_all(action='DESELECT')
lo.select_set(True)
bpy.context.view_layer.objects.active = lo
cut = zmin + KEEP * H if KEEP is not None else None
HEAD0 = None


def head_points(o):
    return np.array([v.co[:] for v in o.data.vertices if v.co.z >= cut]) if cut is not None else np.zeros((0, 3))


def head_tris(o):
    return (
        sum(len(p.vertices) - 2 for p in o.data.polygons if all(o.data.vertices[i].co.z >= cut for i in p.vertices))
        if cut is not None
        else 0
    )


HT0 = head_tris(lo)
HEAD0 = head_points(lo)
rep = {
    'source': os.path.basename(src),
    'tris_before': T0,
    'budget': TRIS,
    'quad': QUAD,
    'head_tris_before': HT0,
    'keep_above': KEEP,
}
if T0 > TRIS:
    if QUAD:
        def weld():
            bm = bmesh.new()
            bm.from_mesh(lo.data)
            bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-4 * H)
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            bm.to_mesh(lo.data)
            bm.free()

        weld()
        r_ = bpy.ops.object.quadriflow_remesh(
            target_faces=max(100, TRIS // 2), use_preserve_sharp=False, use_mesh_symmetry=False, smooth_normals=True
        )
        if 'FINISHED' not in r_:
            lo.data.remesh_voxel_size = 0.004 * H
            bpy.ops.object.voxel_remesh()
            rep['voxel_closed'] = True
            weld()
            r_ = bpy.ops.object.quadriflow_remesh(
                target_faces=max(100, TRIS // 2), use_preserve_sharp=False, use_mesh_symmetry=False, smooth_normals=True
            )
        if 'FINISHED' not in r_:
            print(
                "gameready: Blender's QuadriFlow refused this shape (it reads it as not manifold); run without --quad",
                file=sys.stderr,
            )
            sys.exit(3)
    else:
        if cut is not None:
            vg = lo.vertex_groups.new(name='body_only')
            vg.add([v.index for v in lo.data.vertices if v.co.z < cut], 1.0, 'REPLACE')
        body_t = T0 - HT0
        want_body = TRIS - HT0
        if want_body < 0.1 * body_t:
            print(
                'gameready: the head alone has %d triangles: the budget %d leaves the body too few' % (HT0, TRIS),
                file=sys.stderr,
            )
            sys.exit(3)
        md = lo.modifiers.new('dec', 'DECIMATE')
        md.decimate_type = 'COLLAPSE'
        md.use_collapse_triangulate = True
        if cut is not None:
            md.vertex_group = 'body_only'
            md.vertex_group_factor = 1.0

        def count_at(r):
            md.ratio = r
            dg = bpy.context.evaluated_depsgraph_get()
            ev = lo.evaluated_get(dg)
            return sum(len(p.vertices) - 2 for p in ev.data.polygons)

        a_, b_ = (
            0.0005,
            1.0,
        )
        for _ in range(14):
            m_ = 0.5 * (a_ + b_)
            n_ = count_at(m_)
            if n_ > TRIS:
                b_ = m_
            else:
                a_ = m_
                if n_ >= 0.97 * TRIS:
                    break
        count_at(a_)
        bpy.ops.object.modifier_apply(modifier='dec')
T1 = tri_count(lo)
HT1 = head_tris(lo)
rep.update(tris_after=T1, head_tris_after=HT1)
lo.data.uv_layers.clear() if hasattr(lo.data.uv_layers, 'clear') else None
while lo.data.uv_layers:
    lo.data.uv_layers.remove(lo.data.uv_layers[0])
uvl = lo.data.uv_layers.new(name='UVMap')
used = 'blender'
if UV == 'xatlas':
    try:
        import xatlas

        bm = bmesh.new()
        bm.from_mesh(lo.data)
        bmesh.ops.triangulate(bm, faces=bm.faces[:])
        bm.to_mesh(lo.data)
        bm.free()
        V = np.array([v.co[:] for v in lo.data.vertices], np.float32)
        F = np.array([p.vertices[:] for p in lo.data.polygons], np.uint32)
        atlas = xatlas.Atlas()
        atlas.add_mesh(V, F)
        po = xatlas.PackOptions()
        po.resolution = MAPS
        po.padding = 4
        atlas.generate(pack_options=po)
        vmap, idx, uvs = atlas[0]
        uvl = lo.data.uv_layers.active or lo.data.uv_layers.new(name='UVMap')
        for p, tri in zip(lo.data.polygons, idx):
            for li, k in zip(p.loop_indices, tri):
                uvl.data[li].uv = tuple(uvs[k])
        used = 'xatlas'
    except Exception as e:
        print('gameready: xatlas not used (%s), Smart UV Project instead' % e)
if used == 'blender':
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.004)
    bpy.ops.uv.pack_islands(margin=0.004)
    bpy.ops.object.mode_set(mode='OBJECT')
rep['uv'] = used
bvh = BVHTree.FromObject(hi, bpy.context.evaluated_depsgraph_get())
gaps = [bvh.find_nearest(v.co)[3] for v in lo.data.vertices]
rep['max_gap_mm'] = round(1000 * max(gaps), 2)
rep['max_gap_share'] = round(max(gaps) / H, 5)
sc.render.engine = 'CYCLES'
sc.cycles.device = 'CPU'
sc.cycles.samples = SAMPLES
bk = sc.render.bake
bk.use_selected_to_active = True
bk.cage_extrusion = 0.01 * H
bk.max_ray_distance = 0.03 * H
bk.margin = 8


def img(name, srgb):
    im = bpy.data.images.new(name, MAPS, MAPS, alpha=False, float_buffer=False)
    im.colorspace_settings.name = 'sRGB' if srgb else 'Non-Color'
    return im


mat = bpy.data.materials.new('gameready')
mat.use_nodes = True
nt = mat.node_tree
bsdf = nt.nodes['Principled BSDF']
lo.data.materials.clear()
lo.data.materials.append(mat)


def target(im):
    for n in [n for n in nt.nodes if n.type == 'TEX_IMAGE' and n.label == 'bake']:
        nt.nodes.remove(n)
    t = nt.nodes.new('ShaderNodeTexImage')
    t.image = im
    t.label = 'bake'
    nt.nodes.active = t
    return t


def select_for_bake():
    bpy.ops.object.select_all(action='DESELECT')
    hi.select_set(True)
    lo.select_set(True)
    bpy.context.view_layer.objects.active = lo


def with_metal_emission(fn):
    kept = []
    for m in hi.data.materials:
        if not m or not m.use_nodes:
            continue
        n = next((x for x in m.node_tree.nodes if x.type == 'BSDF_PRINCIPLED'), None)
        o = next((x for x in m.node_tree.nodes if x.type == 'OUTPUT_MATERIAL'), None)
        if not n or not o:
            continue
        em = m.node_tree.nodes.new('ShaderNodeEmission')
        src_ = n.inputs['Metallic']
        if src_.is_linked:
            m.node_tree.links.new(src_.links[0].from_socket, em.inputs['Color'])
        else:
            em.inputs['Color'].default_value = (src_.default_value,) * 3 + (1,)
        old = o.inputs['Surface'].links[0].from_socket if o.inputs['Surface'].is_linked else None
        m.node_tree.links.new(em.outputs['Emission'], o.inputs['Surface'])
        kept.append((m, em, o, old))
    try:
        fn()
    finally:
        for m, em, o, old in kept:
            if old:
                m.node_tree.links.new(old, o.inputs['Surface'])
            m.node_tree.nodes.remove(em)


maps = {}
for name, kind, srgb in (
    ('basecolor', 'DIFFUSE', True),
    ('normal', 'NORMAL', False),
    ('roughness', 'ROUGHNESS', False),
    ('metal', 'EMIT', False),
):
    im = img(name, srgb)
    target(im)
    select_for_bake()
    if kind == 'DIFFUSE':
        bk.use_pass_direct = False
        bk.use_pass_indirect = False
        bk.use_pass_color = True
    if kind == 'EMIT':
        with_metal_emission(lambda: bpy.ops.object.bake(type='EMIT'))
    else:
        bpy.ops.object.bake(type=kind)
    maps[name] = im
for n in [n for n in nt.nodes if n.type == 'TEX_IMAGE']:
    nt.nodes.remove(n)


def tex(im, x, y):
    t = nt.nodes.new('ShaderNodeTexImage')
    t.image = im
    t.location = (x, y)
    return t


nt.links.new(tex(maps['basecolor'], -600, 300).outputs['Color'], bsdf.inputs['Base Color'])
nm = nt.nodes.new('ShaderNodeNormalMap')
nt.links.new(tex(maps['normal'], -600, -300).outputs['Color'], nm.inputs['Color'])
nt.links.new(nm.outputs['Normal'], bsdf.inputs['Normal'])
nt.links.new(tex(maps['roughness'], -600, 0).outputs['Color'], bsdf.inputs['Roughness'])
nt.links.new(tex(maps['metal'], -600, -150).outputs['Color'], bsdf.inputs['Metallic'])
for im in maps.values():
    im.pack()
rep['maps'] = MAPS
bpy.data.objects.remove(hi, do_unlink=True)
bpy.ops.object.select_all(action='DESELECT')
lo.select_set(True)
bpy.ops.export_scene.gltf(filepath=os.path.abspath(out), export_format='GLB', use_selection=True, export_apply=True)
fails = []
if T1 > TRIS:
    fails.append('%d triangles over the budget %d' % (T1, TRIS))
if cut is not None:
    from scipy.spatial import cKDTree

    hp = head_points(lo)
    lost = int((cKDTree(hp).query(HEAD0)[0] > 1e-6).sum()) if len(hp) else len(HEAD0)
    rep['head_points_moved'] = lost
    if lost or HT1 < HT0:
        fails.append('the head lost %d points (%d to %d triangles): the face rule keeps them' % (lost, HT0, HT1))
if max(gaps) > MAXDEV * H:
    fails.append('a low point stands %.1f mm off the original (most %.1f)' % (1000 * max(gaps), 1000 * MAXDEV * H))
rep['fails'] = fails
rep['ready'] = not fails
json.dump(rep, open(os.path.splitext(out)[0] + '-gameready.json', 'w'), indent=1)
print('gameready: ' + json.dumps(rep))
sys.exit(3 if fails else 0)
