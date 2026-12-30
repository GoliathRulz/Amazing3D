import sys
import os
import math
import bpy
import bmesh
import re as re_

BASE_COLOUR = 'Base Color'
GLOW_COLOUR = 'Emission Color'
GLOW_STRENGTH = 'Emission Strength'


argv = sys.argv[sys.argv.index('--') + 1 :]
src, out = argv[0], argv[1]


def flag(n, d=None):
    return argv[argv.index(n) + 1] if n in argv else d


bpy.ops.wm.open_mainfile(filepath=os.path.abspath(src))
sc = bpy.context.scene
sc.render.engine = 'CYCLES'
sc.cycles.samples = 1
sc.cycles.device = 'CPU'
glow = float(flag('--glow', 0))
gv = float(flag('--glow-v', 0.7))
gs = float(flag('--glow-s', 0.45))
gh = [[float(q) for q in r_.split(',')] for r_ in flag('--glow-hue', '').split(';') if r_.strip()]
lit = float(flag('--lit', 0.45))
size = int(flag('--size', 2048))
psize = int(flag('--part-size', 1024))
tsize = int(flag('--tex-size', 256))
margin = int(flag('--margin', 4))
if '--scale-to' in argv:
    from mathutils import Vector as _V

    ms_ = [o for o in sc.objects if o.type == 'MESH' and not o.hide_get()]
    zs_ = [(o.matrix_world @ _V(c)).z for o in ms_ for c in o.bound_box]
    k_ = float(flag('--scale-to', 0)) / max(1e-6, max(zs_) - min(0.0, *zs_))
    tops_ = [o for o in sc.objects if o.parent is None]
    for o in tops_:
        o.scale = o.scale * k_
        o.location = o.location * k_
    bpy.context.view_layer.update()
    bp_ = [(o, o.matrix_world.copy()) for o in sc.objects if o.parent is not None and o.parent_type == 'BONE']
    bps_ = set(o for o, _ in bp_)
    bpy.ops.object.select_all(action='DESELECT')
    for o in sc.objects:
        if o.type in ('MESH', 'ARMATURE', 'EMPTY') and o not in bps_:
            o.hide_set(False)
            o.select_set(True)
    bpy.context.view_layer.objects.active = (
        next(o for o in tops_ if o.type == 'ARMATURE') if any(o.type == 'ARMATURE' for o in tops_) else tops_[0]
    )
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True, properties=False)
    bpy.context.view_layer.update()
    for o, m in bp_:
        o.matrix_world = m
    bpy.context.view_layer.update()
    if bp_:
        bpy.ops.object.select_all(action='DESELECT')
        for o, _ in bp_:
            if o.type == 'MESH':
                o.hide_set(False)
                o.select_set(True)
        if any(o.type == 'MESH' for o, _ in bp_):
            bpy.context.view_layer.objects.active = next(o for o, _ in bp_ if o.type == 'MESH')
            bpy.ops.object.transform_apply(location=False, rotation=False, scale=True, properties=False)
        bpy.context.view_layer.update()
        off_ = max((o.matrix_world.translation - m.translation).length for o, m in bp_)
        print('export: %d bone parts kept in place (moved at most %.4f m, L558)' % (len(bp_), off_))
    print('export: scaled %.4f to stand %.2f m (L343)' % (k_, float(flag('--scale-to', 0))))
if sc.get('machine'):
    nr_ = 0
    for o in [
        o
        for o in sc.objects
        if o.type == 'MESH' and o.vertex_groups and any(md.type == 'ARMATURE' for md in o.modifiers)
    ]:
        for v in o.data.vertices:
            gs_ = [(g.group, g.weight) for g in v.groups if g.weight > 0]
            if not gs_:
                continue
            top = max(gs_, key=lambda g: g[1])[0]
            for gi, _w in gs_:
                if gi == top:
                    o.vertex_groups[gi].add([v.index], 1.0, 'REPLACE')
                else:
                    o.vertex_groups[gi].remove([v.index])
            nr_ += 1
    print('export: machine, %d points made rigid on one bone each (L290)' % nr_)

grp_ = {}
for o in list(sc.objects):
    if (
        o.type == 'MESH'
        and o.parent_type == 'BONE'
        and o.data.materials
        and all(m and m.name.startswith('painted_tex_') for m in o.data.materials)
    ):
        mt = re_.match(r'^(prop_.+?)_\d+(\.[LR])?$', o.name)
        if mt:
            grp_.setdefault((mt.group(1) + (mt.group(2) or ''), o.parent.name, o.parent_bone), []).append(o)
nj_ = 0
for (nm_, _, _), os_ in grp_.items():
    if len(os_) < 2:
        continue
    bpy.ops.object.select_all(action='DESELECT')
    for o in os_:
        o.hide_set(False)
        o.select_set(True)
    bpy.context.view_layer.objects.active = os_[0]
    bpy.ops.object.join()
    os_[0].name = os_[0].data.name = nm_
    nj_ += len(os_) - 1
    os_[0]['joined'] = len(os_)
if nj_:
    print('export: %d prop parts joined into their props before baking' % nj_)
painted = [
    o
    for o in sc.objects
    if o.type == 'MESH' and not o.get('undressed') and any(m and m.name.startswith('painted') for m in o.data.materials)
]
for o in painted:
    bpy.ops.object.select_all(action='DESELECT')
    o.hide_render = False
    o.select_set(True)
    bpy.context.view_layer.objects.active = o
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    if flag('--unwrap', 'smart') == 'cube' and o.name == 'body':
        import bmesh as _bmc

        _b = _bmc.from_edit_mesh(o.data)
        _uv = _b.loops.layers.uv.verify()
        _ax = ((0, 1), (1, 2), (0, 2))
        for f_ in _b.faces:
            n_ = f_.normal
            k_ = max(range(3), key=lambda i_: abs(n_[i_]))
            g_ = 2 * k_ + (n_[k_] < 0)
            a_, b_ = ((1, 2), (0, 2), (0, 1))[k_]
            ox_, oy_ = (g_ % 3) * 3.0, (g_ // 3) * 3.0
            for l_ in f_.loops:
                l_[_uv].uv = (ox_ + l_.vert.co[a_] * (1 if g_ % 2 == 0 else -1), oy_ + l_.vert.co[b_])
        _bmc.update_edit_mesh(o.data)
        bpy.ops.uv.select_all(action='SELECT')
        bpy.ops.uv.pack_islands(rotate=True, margin=0.003)
    else:
        bpy.ops.uv.smart_project(angle_limit=1.15, island_margin=0.003)
    _ts = bpy.context.scene.tool_settings
    _sync = _ts.use_uv_select_sync
    _ts.use_uv_select_sync = True
    for _r in range(4):
        bpy.ops.mesh.select_all(action='DESELECT')
        bpy.ops.uv.select_overlap(extend=False)
        _bm = bmesh.from_edit_mesh(o.data)
        _nov = sum(1 for f_ in _bm.faces if f_.select)
        if not _nov:
            break
        print('export: %s: %d faces with overlapping UVs unwrapped again (L1179, round %d)' % (o.name, _nov, _r + 1))
        bpy.ops.uv.smart_project(angle_limit=0.8 - 0.15 * _r, island_margin=0.003)
        bpy.ops.mesh.select_all(action='SELECT')
        bpy.ops.uv.select_all(action='SELECT')
        bpy.ops.uv.pack_islands(rotate=True, margin=0.003)
    _ts.use_uv_select_sync = _sync
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.object.mode_set(mode='OBJECT')
    ft_ = float(flag('--face-texel', 3))
    arm_ = next((a_ for a_ in sc.objects if a_.type == 'ARMATURE' and 'head' in a_.data.bones), None)
    if o.name == 'body' and ft_ > 1 and arm_ is not None:
        import bmesh as _bm

        hz_ = (arm_.matrix_world @ arm_.data.bones['head'].head_local).z
        bm_ = _bm.new()
        bm_.from_mesh(o.data)
        uvl_ = bm_.loops.layers.uv.active
        mw_ = o.matrix_world
        nf_ = 0
        for f_ in bm_.faces:
            if all((mw_ @ v_.co).z >= hz_ for v_ in f_.verts):
                for l_ in f_.loops:
                    l_[uvl_].uv = l_[uvl_].uv * ft_
                nf_ += 1
        bm_.to_mesh(o.data)
        bm_.free()
        bpy.ops.object.mode_set(mode='EDIT')
        bpy.ops.mesh.select_all(action='SELECT')
        bpy.ops.uv.select_all(action='SELECT')
        bpy.ops.uv.pack_islands(rotate=True, margin=0.003)
        bpy.ops.object.mode_set(mode='OBJECT')
        print('export: %d head faces given %.0fx the texture (faces first, L1044)' % (nf_, ft_))
    n = (
        size
        if o.name in ('body',)
        else (tsize if all(m and m.name.startswith('painted_tex_') for m in o.data.materials) else psize)
    )
    if n == tsize and o.get('joined', 1) > 1:
        n = min(psize, tsize * 2 ** math.ceil(math.log2(math.sqrt(o['joined']))))
    img = bpy.data.images.new('bake_' + o.name, n, n)
    metal_ = bool(o.data.materials) and all(m_ is not None and m_.get('tex_kind') == 'metal' for m_ in o.data.materials)
    rough_src_ = [
        next((n_.inputs['Roughness'].default_value for n_ in m_.node_tree.nodes if n_.type == 'BSDF_PRINCIPLED'), 0.5)
        for m_ in o.data.materials
        if m_ and m_.use_nodes
    ]
    cp_ = {}
    for i in range(len(o.data.materials)):
        m0_ = o.data.materials[i]
        if m0_.name not in cp_:
            m = m0_.copy()
            cp_[m0_.name] = m
            nt = m.node_tree
            tex = nt.nodes.new('ShaderNodeTexImage')
            tex.image = img
            nt.nodes.active = tex
            bs = next(n_ for n_ in nt.nodes if n_.type == 'BSDF_PRINCIPLED')
            outn = next(n_ for n_ in nt.nodes if n_.type == 'OUTPUT_MATERIAL')
            em = nt.nodes.new('ShaderNodeEmission')
            lk = bs.inputs[BASE_COLOUR].links
            if lk:
                nt.links.new(lk[0].from_socket, em.inputs['Color'])
            else:
                em.inputs['Color'].default_value = bs.inputs[BASE_COLOUR].default_value
            if (
                (o.name == 'body' or o.name.startswith('chand')) and sc.get('body_mottle') and lk
            ):
                a_ = float(sc['body_mottle'])
                tc_ = nt.nodes.new('ShaderNodeTexCoord')
                nz_ = nt.nodes.new('ShaderNodeTexNoise')
                nz_.inputs['Scale'].default_value = float(sc.get('body_mottle_scale', 9.0))
                nz_.inputs['Detail'].default_value = 4.0
                nt.links.new(tc_.outputs['Object'], nz_.inputs['Vector'])
                gr_ = bool(sc.get('body_grain'))
                if gr_:
                    nz_.inputs['Detail'].default_value = 1.0
                mr_ = nt.nodes.new('ShaderNodeMapRange')
                mr_.inputs['From Min'].default_value = 0.4 if gr_ else 0.3
                mr_.inputs['From Max'].default_value = 0.6 if gr_ else 0.7
                mr_.inputs['To Min'].default_value = 1.0 - a_
                mr_.inputs['To Max'].default_value = 1.0 + a_
                nt.links.new(nz_.outputs['Fac'], mr_.inputs['Value'])
                mx_ = nt.nodes.new('ShaderNodeMix')
                mx_.data_type = 'RGBA'
                mx_.blend_type = 'MULTIPLY'
                mx_.inputs[0].default_value = 1.0
                nt.links.new(lk[0].from_socket, mx_.inputs[6])
                nt.links.new(mr_.outputs[0], mx_.inputs[7])
                nt.links.new(mx_.outputs[2], em.inputs['Color'])
                print('body_mottle: %s mottled +-%.0f%% (L970)' % (m0_.name, 100 * a_))
            nt.links.new(em.outputs[0], outn.inputs[0])
        o.data.materials[i] = cp_[m0_.name]
    m = o.data.materials[0]
    sc.render.bake.margin = margin
    bpy.ops.object.bake(type='EMIT')
    if o.name == 'body' and sc.get('body_iron'):
        import numpy as np

        ir_ = list(sc['body_iron'])
        px_ = np.array(img.pixels[:], dtype=np.float32).reshape(-1, 4)
        mx_ = px_[:, :3].max(1)
        mn_ = px_[:, :3].min(1)
        hs_ = float(ir_[4]) if len(ir_) > 4 else 0.35
        hot_ = (mx_ > 0.45) & ((mx_ - mn_) / np.maximum(mx_, 1e-4) > hs_)
        tgt_ = np.array(ir_[:3], np.float32) / 255.0
        k_ = float(ir_[3])
        px_[~hot_, :3] = px_[~hot_, :3] * (1 - k_) + tgt_ * k_
        img.pixels.foreach_set(px_.ravel())
        print('body_iron: %.1f%% of the skin kept as glowing cracks' % (100.0 * hot_.mean()))
    img.pack()
    pm = bpy.data.materials.new('baked_' + o.name)
    pm.use_nodes = True
    pn = pm.node_tree
    pb = pn.nodes['Principled BSDF']
    t2 = pn.nodes.new('ShaderNodeTexImage')
    t2.image = img
    pn.links.new(t2.outputs['Color'], pb.inputs[BASE_COLOUR])
    pn.links.new(t2.outputs['Color'], pb.inputs[GLOW_COLOUR])
    pb.inputs[GLOW_STRENGTH].default_value = lit
    pb.inputs['Roughness'].default_value = 0.6
    if o.name == 'body' and 'body_rough' in sc:
        pb.inputs['Roughness'].default_value = float(sc['body_rough'])
    is_tex_ = m.name.startswith('painted_tex_')
    if metal_:
        pb.inputs['Metallic'].default_value = 0.9
        pb.inputs[GLOW_STRENGTH].default_value = 0.0
        pb.inputs['Roughness'].default_value = min(0.6, max(0.25, sum(rough_src_) / max(1, len(rough_src_))))
        pm['metal'] = 1
    if (
        glow > lit and not is_tex_ and not metal_
    ):
        import numpy as np

        px = np.array(img.pixels[:], dtype=np.float32).reshape(-1, 4)
        mx = px[:, :3].max(1)
        mn = px[:, :3].min(1)
        sat = (mx - mn) / np.maximum(mx, 1e-4)
        hot = (mx > gv) & (sat > gs)
        if gh:
            r_, g_, b_ = px[:, 0], px[:, 1], px[:, 2]
            d_ = np.maximum(mx - mn, 1e-6)
            hu = (
                np.where(mx == r_, ((g_ - b_) / d_) % 6, np.where(mx == g_, (b_ - r_) / d_ + 2, (r_ - g_) / d_ + 4))
                * 60
            )
            inh = np.zeros(len(px), bool)
            for h0, h1 in gh:
                inh |= ((hu >= h0) & (hu <= h1)) if h0 <= h1 else ((hu >= h0) | (hu <= h1))
            hot &= inh
        ep = px.copy()
        lin = np.where(ep[~hot, :3] <= 0.04045, ep[~hot, :3] / 12.92, ((ep[~hot, :3] + 0.055) / 1.055) ** 2.4) * (
            lit / glow
        )
        ep[~hot, :3] = np.where(lin <= 0.0031308, lin * 12.92, 1.055 * np.power(np.maximum(lin, 0), 1 / 2.4) - 0.055)
        hp_ = ep[hot, :3]
        gm_ = hp_.mean(1, keepdims=True)
        ep[hot, :3] = np.clip(gm_ + (hp_ - gm_) * 2.2, 0, 1)
        eimg = bpy.data.images.new('glow_' + o.name, n, n)
        eimg.pixels.foreach_set(ep.ravel())
        eimg.pack()
        t3 = pn.nodes.new('ShaderNodeTexImage')
        t3.image = eimg
        pn.links.new(t3.outputs['Color'], pb.inputs[GLOW_COLOUR])
        pb.inputs[GLOW_STRENGTH].default_value = glow
        print('glow %s: %.1f%% of the painting shines' % (o.name, 100.0 * hot.mean()))
    if o.name == 'body' and sc.get('body_metal'):
        pb.inputs['Metallic'].default_value = float(
            sc['body_metal']
        )
    if o.name == 'body' and sc.get('body_metal_grey'):
        import numpy as np

        mg_ = [float(v) for v in sc['body_metal_grey']]
        px_ = np.array(img.pixels[:], dtype=np.float32).reshape(-1, 4)
        mx_ = px_[:, :3].max(1)
        mn_ = px_[:, :3].min(1)
        sat_ = (mx_ - mn_) / np.maximum(mx_, 1e-4)
        k_ = np.clip((mg_[1] - sat_) / max(0.25 * mg_[1], 1e-4), 0.0, 1.0) * np.clip((mx_ - 0.08) / 0.06, 0.0, 1.0)
        r0_ = float(sc.get('body_rough', 0.6))
        mr_ = np.ones_like(px_)
        mr_[:, 1] = r0_ + (0.35 - r0_) * k_
        mr_[:, 2] = mg_[0] * k_
        mimg_ = bpy.data.images.new('metal_' + o.name, n, n)
        mimg_.colorspace_settings.name = 'Non-Color'
        mimg_.pixels.foreach_set(mr_.ravel())
        mimg_.pack()
        tm_ = pn.nodes.new('ShaderNodeTexImage')
        tm_.image = mimg_
        sp_ = pn.nodes.new('ShaderNodeSeparateColor')
        pn.links.new(tm_.outputs['Color'], sp_.inputs['Color'])
        pn.links.new(sp_.outputs['Green'], pb.inputs['Roughness'])
        pn.links.new(sp_.outputs['Blue'], pb.inputs['Metallic'])
        ep_ = px_.copy()
        ep_[:, :3] *= (1.0 - 0.75 * k_)[:, None]
        eimg_ = bpy.data.images.new('glowm_' + o.name, n, n)
        eimg_.pixels.foreach_set(ep_.ravel())
        eimg_.pack()
        te_ = pn.nodes.new('ShaderNodeTexImage')
        te_.image = eimg_
        pn.links.new(te_.outputs['Color'], pb.inputs[GLOW_COLOUR])
        print('body_metal_grey: %.1f%% of the skin is metal (L997)' % (100.0 * (k_ > 0.5).mean()))
    o.data.materials.clear()
    o.data.materials.append(pm)
    print('baked %s: %d x %d, %d vertices' % (o.name, n, n, len(o.data.vertices)))
for o in sc.objects:
    if o.type == 'MESH' and o.get('glow'):
        for m in o.data.materials:
            b_ = m and m.use_nodes and next((n_ for n_ in m.node_tree.nodes if n_.type == 'BSDF_PRINCIPLED'), None)
            if not b_:
                continue
            lk = b_.inputs[BASE_COLOUR].links
            if lk:
                m.node_tree.links.new(lk[0].from_socket, b_.inputs[GLOW_COLOUR])
            else:
                b_.inputs[GLOW_COLOUR].default_value = b_.inputs[BASE_COLOUR].default_value
            b_.inputs[GLOW_STRENGTH].default_value = float(o['glow'])
        print('glow part %s x%.1f' % (o.name, float(o['glow'])))
for o in sc.objects:
    if o.type == 'MESH' and (o.hide_render or o.get('undressed')):
        o.hide_set(True)
bpy.ops.export_scene.gltf(
    filepath=os.path.abspath(out),
    export_format='GLB',
    use_visible=True,
    export_skins=True,
    export_animations=False,
    export_apply=False,
    export_yup=True,
    export_image_format=flag('--image', 'WEBP'),
    export_rest_position_armature=False,
    export_morph_normal=False,
    export_try_sparse_sk=True,
    export_extras=True,
)
print('wrote %s (%.1f MB)' % (out, os.path.getsize(out) / 1e6))
UNDERWEAR_ = ('part_top', 'part_underwear')
if any(
    o.type == 'MESH' and o.name.startswith('part_') and o.name not in UNDERWEAR_ and o.visible_get() for o in sc.objects
):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import clothfit

    clothfit.fit(out, out)
elif any(o.type == 'MESH' and o.name in UNDERWEAR_ for o in sc.objects):
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tools'))
    import skinholes

    import clothslide

    if clothslide.fix(out, log=print):
        os.remove(out)
        raise SystemExit(
            'export: skin comes through the underwear at some slider value (L280); see tools/clothslide.py check'
        )
    H_ = skinholes.holes(*skinholes.load(out))
    if H_:
        os.remove(out)
        raise SystemExit(
            'export: %d hole(s) in the skin (%s); a body handed over has none (L242)'
            % (len(H_), '; '.join('%d edges at %s' % (h['edges'], h['at']) for h in H_[:5]))
        )
    print('export: the skin is whole (L242)')
if (
    '--gltf' in argv
):
    import json as _js
    import struct as _st

    g = os.path.splitext(out)[0] + '.gltf'
    raw_ = open(out, 'rb').read()
    jl_ = _st.unpack('<I', raw_[12:16])[0]
    J_ = _js.loads(raw_[20 : 20 + jl_])
    bo_ = 20 + jl_
    bl_ = _st.unpack('<I', raw_[bo_ : bo_ + 4])[0]
    open(os.path.splitext(g)[0] + '.bin', 'wb').write(raw_[bo_ + 8 : bo_ + 8 + bl_])
    J_['buffers'] = [{'byteLength': bl_, 'uri': os.path.basename(os.path.splitext(g)[0] + '.bin')}]
    open(g, 'w').write(_js.dumps(J_, separators=(',', ':')))
    print('wrote %s' % g)
if '--b64' in argv:
    import base64
    import gzip

    raw = open(out, 'rb').read()
    if '--gz' in argv:
        with open(out + '.gz.b64.txt', 'w') as g_:
            g_.write(base64.b64encode(gzip.compress(raw, 9, mtime=0)).decode('ascii'))
        print('wrote %s.gz.b64.txt (%.1f MB)' % (out, os.path.getsize(out + '.gz.b64.txt') / 1e6))
    else:
        with open(out + '.b64.txt', 'w') as g_:
            g_.write(base64.b64encode(raw).decode('ascii'))
        print('wrote %s.b64.txt' % out)
