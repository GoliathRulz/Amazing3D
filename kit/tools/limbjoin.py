"""Limb join: loose leg (or tail) meshes of a skinned model joined into its body as one skin (L1206, L1210).

A builder that lays a leg on as its own tube leaves a model that rides apart at the hip: tools/hindcheck.py reports
"the leg is a separate piece". This repairs the file in place, keeping its shape, paint, rig and baked clips: each
named limb mesh is joined into the body with a boolean union, the old paint is baked onto one new map, every point
takes its bone weights from the nearest old surface, and the weights are eased in a band round each hip so the joint
bends as flesh. The head, eyes and every other mesh keep their own triangles.

Usage (bpy): python tools/limbjoin.py -- out.glb in.glb --limbs limb_leg2.L,limb_leg2.R|auto [--body body] [--tex 2048]
    [--band 0.14] [--smooth 40] [--also bone,...] [--sink D] [--sink-reach R] [--emit 0.45] [--limb-bones REGEX]
  --limbs       the limb meshes to join (comma list), or `auto`: every mesh but the body whose weights go mostly to
                bones matching --limb-bones (default ^leg2_, the hind legs), as tools/repair.py runs it (L1220)
  --body        the body mesh they join (default body)
  --band        metres round each hip bone (leg2_1.*, and any --also bone) where the weights are eased
  --smooth      easing passes in that band
  --sink        a limb whose top stands off the body has that top pulled D metres into it first, the pull fading
                down the limb over R of its length (--sink-reach, default 0.35). Keep D to millimetres: a long pull
                squeezes a leg into a stub, and a leg hanging centimetres off needs its own fix (L1210)
  --emit        emission of the baked map, as the kit's other bakes (0.45)
Then cut the PC and Phone versions again keeping the hip ring (lod.mjs --keep-join) and run hindcheck on all three.

Flow: load the file, put the rig at rest, copy body and limbs, pull limb tops in, turn mirrored limbs right side out,
union them into the body, bake the paint, copy and ease the weights, swap the new body in and write the file.
Works with: tools/hindcheck.py (which names this tool as the fix), tools/lod.mjs (the PC and Phone cuts),
tools/hindshots.py (the sheet to look at before and after).
"""

import re
import sys

import bpy
import bmesh
import mathutils
import numpy as np
from mathutils.bvhtree import BVHTree

LIMB_SHARE = 0.5
ARGS = sys.argv[sys.argv.index('--') + 1 :] if '--' in sys.argv else []


def opt(key, default):
    """Return the value given after a command line switch, or its default."""
    return ARGS[ARGS.index(key) + 1] if key in ARGS else default


def note_limb(bodyname, found, name, obj, rx):
    if obj.type != 'MESH' or name == bodyname or not obj.vertex_groups:
        return
    names = {g.index: g.name for g in obj.vertex_groups}
    total = hit = 0.0
    for v in obj.data.vertices:
        for g in v.groups:
            total += g.weight
            hit += g.weight if rx.search(names.get(g.group, '')) else 0.0
    if total and hit / total > LIMB_SHARE:
        found.append(name)


def limb_meshes(objs, bodyname, pattern):
    """Return the meshes other than the body whose bone weights go more than half to bones matching the pattern."""
    rx = re.compile(pattern)
    found = []
    for name, obj in objs.items():
        note_limb(bodyname, found, name, obj, rx)
    return sorted(found)


def copy_object(obj):
    """Return an unparented copy of a mesh object with its own data and no modifiers, at the same place."""
    c = obj.copy()
    c.data = obj.data.copy()
    bpy.context.collection.objects.link(c)
    for m in list(c.modifiers):
        c.modifiers.remove(m)
    c.parent = None
    c.matrix_world = obj.matrix_world.copy()
    return c


def select_only(obj):
    """Select one object and make it the active one, for the operators that follow."""
    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj


def rest_pose(arm):
    """Put the armature at rest (no clip, every bone at its rest place) so copies are taken unposed."""
    if arm.animation_data:
        arm.animation_data.action = None
    for b in arm.pose.bones:
        b.location = (0, 0, 0)
        b.rotation_quaternion = (1, 0, 0, 0)
        b.scale = (1, 1, 1)
    bpy.context.view_layer.update()


def sink_tops(body, limbs, depth, reach):
    """Pull each limb's top (its point nearest the body) depth metres into the body, fading down the limb."""
    bmb = bmesh.new()
    bmb.from_mesh(body.data)
    bmb.transform(body.matrix_world)
    tree = BVHTree.FromBMesh(bmb)
    for c in limbs:
        ws = [c.matrix_world @ v.co for v in c.data.vertices]
        near = [tree.find_nearest(w) for w in ws]
        k = min(range(len(ws)), key=lambda i: near[i][3])
        top = ws[k]
        move = near[k][0] - top
        move = move + move.normalized() * depth if move.length > 1e-6 else near[k][1] * -depth
        span = max((w - top).length for w in ws) * reach
        inv = c.matrix_world.inverted()
        for v, w in zip(c.data.vertices, ws):
            f = max(0.0, 1.0 - (w - top).length / span)
            if f > 0:
                v.co = inv @ (w + move * f)
    bmb.free()


def union_limbs(body, limbs):
    """Join the limb copies into the body copy with exact boolean unions, mirrored limbs turned right side out."""
    for c in limbs:
        if c.matrix_world.determinant() >= 0:
            continue
        select_only(c)
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
        bm = bmesh.new()
        bm.from_mesh(c.data)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(c.data)
        bm.free()
    for c in limbs:
        md = body.modifiers.new('u', 'BOOLEAN')
        md.operation = 'UNION'
        md.solver = 'EXACT'
        md.object = c
        select_only(body)
        bpy.ops.object.modifier_apply(modifier=md.name)
    for c in limbs:
        bpy.data.objects.remove(c, do_unlink=True)
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)


def bake_paint(new, old, tex, emit):
    """Give the joined body new UVs and one material, its map baked from the old meshes' paint; return it."""
    select_only(new)
    uvl = new.data.uv_layers.new(name='joined')
    new.data.uv_layers.active = uvl
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.uv.smart_project(angle_limit=1.15, island_margin=0.002)
    bpy.ops.object.mode_set(mode='OBJECT')
    img = bpy.data.images.new('baked_body', tex, tex)
    mat = bpy.data.materials.new('baked_body')
    nt = mat.node_tree
    bsdf = nt.nodes['Principled BSDF']
    tn = nt.nodes.new('ShaderNodeTexImage')
    tn.image = img
    uvn = nt.nodes.new('ShaderNodeUVMap')
    uvn.uv_map = 'joined'
    nt.links.new(uvn.outputs['UV'], tn.inputs['Vector'])
    nt.links.new(tn.outputs['Color'], bsdf.inputs['Base Color'])
    nt.links.new(tn.outputs['Color'], bsdf.inputs['Emission Color'])
    bsdf.inputs['Emission Strength'].default_value = emit
    bsdf.inputs['Roughness'].default_value = old_roughness(old)
    sc = bpy.context.scene
    sc.render.engine = 'CYCLES'
    sc.cycles.samples = 4
    sc.cycles.device = 'CPU'
    bk = sc.render.bake
    bk.use_pass_direct = False
    bk.use_pass_indirect = False
    bk.use_pass_color = True
    bk.use_selected_to_active = True
    bk.cage_extrusion = 0.01
    bk.max_ray_distance = 0.03
    bk.margin = 8
    new.data.materials.clear()
    new.data.materials.append(mat)
    for poly in new.data.polygons:
        poly.material_index = 0
    nt.nodes.active = tn
    bpy.ops.object.select_all(action='DESELECT')
    old.select_set(True)
    new.select_set(True)
    bpy.context.view_layer.objects.active = new
    bpy.ops.object.bake(type='DIFFUSE')
    img.pack()
    while len(new.data.uv_layers) > 1:
        new.data.uv_layers.remove(new.data.uv_layers[0])
    return mat


def old_roughness(old):
    """Return the roughness of the old body's first material, so the baked one shines the same (0.8 if none)."""
    for m in old.data.materials:
        if m and m.node_tree:
            for n in m.node_tree.nodes:
                if n.type == 'BSDF_PRINCIPLED':
                    return n.inputs['Roughness'].default_value
    return 0.8


def copy_nearest(mw, new, trees, v):
    co = mw @ v.co
    best = None
    for p, bm, t in trees:
        hit = t.find_nearest(co)
        if hit[0] is not None and (best is None or hit[3] < best[0]):
            best = (hit[3], p, bm, hit[2], hit[0])
    _, p, bm, fi, loc = best
    f = bm.faces[fi]
    share = mathutils.interpolate.poly_3d_calc([x.co for x in f.verts], loc)
    acc = {}
    for vert, w in zip(f.verts, share):
        for g in p.data.vertices[vert.index].groups:
            nm = p.vertex_groups[g.group].name
            acc[nm] = acc.get(nm, 0) + g.weight * w
    tot = sum(acc.values()) or 1
    for nm, w in acc.items():
        if w / tot > 0.002:
            new.vertex_groups[nm].add([v.index], w / tot, 'REPLACE')


def copy_weights(new, parts):
    """Give every point of the joined body the bone weights of the nearest old surface (body or limb)."""
    groups = sorted({g.name for p in parts for g in p.vertex_groups})
    new.vertex_groups.clear()
    for g in groups:
        new.vertex_groups.new(name=g)
    trees = []
    for p in parts:
        bm = bmesh.new()
        bm.from_mesh(p.data)
        bm.transform(p.matrix_world)
        bm.verts.ensure_lookup_table()
        bm.faces.ensure_lookup_table()
        trees.append((p, bm, BVHTree.FromBMesh(bm)))
    mw = new.matrix_world
    for v in new.data.vertices:
        copy_nearest(mw, new, trees, v)


def ease_hips(new, arm, band, passes, also):
    """Average the weights of the points within band metres of each hip bone over the skin's edges, passes times."""
    mw = new.matrix_world
    hips = [b for b in arm.data.bones if b.name.startswith('leg2_1') or b.name in also]
    heads = [arm.matrix_world @ b.head_local for b in hips]
    sel = sorted(v.index for v in new.data.vertices if any(((mw @ v.co) - h).length < band for h in heads))
    if not sel:
        return
    nv = len(new.data.vertices)
    names = [g.name for g in new.vertex_groups]
    wm = np.zeros((nv, len(names)))
    for v in new.data.vertices:
        for g in v.groups:
            wm[v.index, g.group] = g.weight
    edges = np.array([e.vertices[:] for e in new.data.edges])
    idx = np.array(sel)
    mask = np.zeros(nv, bool)
    mask[idx] = True
    deg = np.bincount(edges.ravel(), minlength=nv).astype(float)
    for _ in range(passes):
        acc = np.zeros_like(wm)
        np.add.at(acc, edges[:, 0], wm[edges[:, 1]])
        np.add.at(acc, edges[:, 1], wm[edges[:, 0]])
        wm[mask] = 0.5 * wm[mask] + 0.5 * (acc / np.maximum(deg, 1)[:, None])[mask]
    for i in idx:
        row = wm[i]
        top = np.argsort(row)[::-1][:4]
        t = row[top].sum() or 1
        for gi in range(len(names)):
            new.vertex_groups[gi].remove([int(i)])
        for gi in top:
            if row[gi] > 0.002:
                new.vertex_groups[int(gi)].add([int(i)], float(row[gi] / t), 'REPLACE')
    select_only(new)
    bpy.ops.object.mode_set(mode='WEIGHT_PAINT')
    bpy.ops.object.vertex_group_limit_total(group_select_mode='ALL', limit=4)
    bpy.ops.object.vertex_group_normalize_all(lock_active=False)
    bpy.ops.object.mode_set(mode='OBJECT')


def main():
    """Join the named limbs into the body of in.glb and write out.glb with the rig and clips kept."""
    out, src = ARGS[0], ARGS[1]
    limbs = [x for x in opt('--limbs', '').split(',') if x]
    if not limbs:
        sys.exit('limbjoin: name the limb meshes with --limbs')
    bodyname = opt('--body', 'body')
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=src)
    objs = {o.name: o for o in bpy.data.objects}
    if limbs == ['auto']:
        limbs = limb_meshes(objs, bodyname, opt('--limb-bones', r'^leg2_'))
        if not limbs:
            sys.exit('limbjoin: no mesh but the body is weighted to the limb bones: nothing to join')
        print('limbjoin: joining', ', '.join(limbs))
    body = objs[bodyname]
    parts = [body] + [objs[n] for n in limbs]
    arm = body.parent
    rest_pose(arm)
    copies = [copy_object(p) for p in parts]
    bpy.ops.object.select_all(action='DESELECT')
    for c in copies:
        c.select_set(True)
    bpy.context.view_layer.objects.active = copies[0]
    bpy.ops.object.join()
    old = bpy.context.active_object
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    new = copy_object(body)
    limb_copies = [copy_object(p) for p in parts[1:]]
    depth = float(opt('--sink', '0'))
    if depth:
        sink_tops(new, limb_copies, depth, float(opt('--sink-reach', '0.35')))
    union_limbs(new, limb_copies)
    mat = bake_paint(new, old, int(opt('--tex', '2048')), float(opt('--emit', '0.45')))
    copy_weights(new, parts)
    also = [x for x in opt('--also', '').split(',') if x]
    ease_hips(new, arm, float(opt('--band', '0.14')), int(opt('--smooth', '40')), also)
    for p in parts:
        bpy.data.objects.remove(p, do_unlink=True)
    bpy.data.objects.remove(old, do_unlink=True)
    for m in list(bpy.data.materials):
        if m.name == 'baked_body' and m != mat:
            m.name = 'baked_body_old'
    mat.name = 'baked_body'
    new.name = bodyname
    new.parent = arm
    md = new.modifiers.new('Armature', 'ARMATURE')
    md.object = arm
    for poly in new.data.polygons:
        poly.use_smooth = True
    bpy.ops.export_scene.gltf(
        filepath=out,
        export_format='GLB',
        export_animations=True,
        export_skins=True,
        export_apply=False,
        export_yup=True,
        export_image_format='JPEG',
        export_jpeg_quality=90,
    )
    print('limbjoin:', out, len(new.data.polygons), 'faces')


if __name__ == '__main__':
    main()
