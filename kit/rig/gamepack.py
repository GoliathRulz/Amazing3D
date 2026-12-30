import sys
import os
import json
import bpy
from PIL import Image

argv = sys.argv[sys.argv.index('--') + 1 :]
pfile, out = os.path.abspath(argv[0]), os.path.abspath(argv[1])
P = json.load(open(pfile))
base = os.path.dirname(pfile)
rel = lambda p: p if os.path.isabs(p) else os.path.join(base, p)
TEX = int(P.get('tex', 256))
RATIO = float(P.get('ratio', 0.5))
KEEP = int(P.get('keep', 1500))
tdir = os.path.splitext(out)[0] + '-tex'
os.makedirs(tdir, exist_ok=True)

src = rel(P['body'])
bpy.ops.wm.open_mainfile(filepath=src)
bpy.ops.file.make_paths_absolute()
for (
    im
) in bpy.data.images:
    if im.filepath and not os.path.exists(bpy.path.abspath(im.filepath)):
        alt = os.path.join(os.path.dirname(src), 'tex', os.path.basename(im.filepath))
        if os.path.exists(alt):
            im.filepath = alt
sc = bpy.context.scene
sk = bpy.data.objects['skel']
for pb in sk.pose.bones:
    pb.rotation_mode = 'XYZ'
    pb.rotation_euler = (0, 0, 0)
    pb.location = (0, 0, 0)
shown = [o for o in sc.objects if o.type == 'MESH' and not o.hide_render and o.visible_get()]
for o in [o for o in sc.objects if o.type == 'MESH' and o not in shown]:
    bpy.data.objects.remove(o)


def active(o):
    bpy.ops.object.select_all(action='DESELECT')
    o.select_set(True)
    bpy.context.view_layer.objects.active = o


tris = 0
for o in shown:
    if o.data.shape_keys:
        o.shape_key_add(name='worn', from_mix=True)
        keys = o.data.shape_keys.key_blocks
        for k in [k for k in keys if k.name != 'worn']:
            o.shape_key_remove(k)
        o.shape_key_remove(o.data.shape_keys.key_blocks['worn'])
    n = sum(len(p.vertices) - 2 for p in o.data.polygons)
    if (
        n > KEEP and RATIO < 1 and o.name not in P.get('whole', [])
    ):
        active(o)
        d = o.modifiers.new('thin', 'DECIMATE')
        d.ratio = float(
            P.get('ratios', {}).get(o.name, RATIO)
        )
        hv = [
            g
            for g in o.vertex_groups
            if g.name.lower() in ('head', 'jaw', 'neck') or g.name.lower().startswith(('eye', 'brow', 'lip', 'ear'))
        ]
        if hv:
            keep = o.vertex_groups.new(name='keep_face')
            for v in o.data.vertices:
                w = max((g.weight for g in v.groups if o.vertex_groups[g.group] in hv), default=0)
                if w > 0:
                    keep.add([v.index], min(1.0, w * 2), 'REPLACE')
            d.vertex_group = 'keep_face'
            d.invert_vertex_group = True
            d.vertex_group_factor = 10
        while o.modifiers[0] != d:
            bpy.ops.object.modifier_move_up(modifier='thin')
        bpy.ops.object.modifier_apply(modifier='thin')
    tris += sum(len(p.vertices) - 2 for p in o.data.polygons)

meta = {'clips': {}, 'props': {}}
props = {}
for name, f in P['clips'].items():
    want = P.get('props', {}).get(name, [])
    with bpy.data.libraries.load(rel(f), link=False) as (src_d, dst_d):
        dst_d.objects = [
            n for n in src_d.objects if n == 'skel' or n in want or any(n.startswith(w + '-') for w in want)
        ]
    got = {o.name: o for o in dst_d.objects if o}
    other = got.pop('skel', None) or got.pop('skel.001', None)
    tr = other.animation_data.nla_tracks[0]
    act = tr.strips[0].action
    act.name = name
    act.use_fake_user = True
    ad = sk.animation_data or sk.animation_data_create()
    t = ad.nla_tracks.new()
    t.name = name
    s = t.strips.new(name, 0, act)
    meta['clips'][name] = {'frames': int(round(act.frame_range[1])) + 1, 'fps': sc.render.fps}
    bpy.data.objects.remove(other)
    for o in got.values():
        if o.type == 'ARMATURE':
            bpy.data.objects.remove(o)
            continue
        sc.collection.objects.link(o)
        root = o.name.split('-')[0].split('.')[0]
        if '-' not in o.name and o.animation_data and o.animation_data.nla_tracks:
            pa = o.animation_data.nla_tracks[0].strips[0].action
            pa.name = name + '-' + root
            hide = P.get('hide', {}).get(root, [])
            fr = int(round(pa.frame_range[1]))
            o.animation_data.nla_tracks.remove(o.animation_data.nla_tracks[0])
            o.animation_data.action = pa
            pref = bpy.context.preferences.edit
            was = pref.keyframe_new_interpolation_type
            pref.keyframe_new_interpolation_type = 'CONSTANT'
            for f2 in range(0, fr + 1):
                gone = any(a <= f2 <= b for a, b in hide)
                o.scale = (0, 0, 0) if gone else (1, 1, 1)
                o.keyframe_insert('scale', frame=f2)
            pref.keyframe_new_interpolation_type = was
            o.animation_data.action = None
            t2 = o.animation_data.nla_tracks.new()
            t2.name = name
            t2.strips.new(name, 0, pa)
            props[root] = o
            meta['props'][root] = {'clip': name, 'hidden': hide}
for root, o in props.items():
    for name in P['clips']:
        if name == meta['props'][root]['clip']:
            continue
        a = bpy.data.actions.new(name + '-' + root)
        o.animation_data.action = a
        o.scale = (0, 0, 0)
        o.keyframe_insert('scale', frame=0)
        o.keyframe_insert('scale', frame=1)
        o.animation_data.action = None
        t2 = o.animation_data.nla_tracks.new()
        t2.name = name
        t2.strips.new(name, 0, a)
if sk.animation_data:
    sk.animation_data.action = None

for m in bpy.data.materials:
    if not m.node_tree:
        continue
    for n in list(m.node_tree.nodes):
        if n.type == 'NORMAL_MAP':
            m.node_tree.nodes.remove(n)
        elif n.type == 'TEX_IMAGE' and n.image and n.image.colorspace_settings.name == 'Non-Color':
            m.node_tree.nodes.remove(n)
    for n in m.node_tree.nodes:
        if n.type == 'TEX_IMAGE' and n.image and n.image.filepath:
            p = os.path.join(tdir, m.name.replace('/', '_') + '.jpg')
            Image.open(bpy.path.abspath(n.image.filepath)).convert('RGB').resize((TEX, TEX), Image.LANCZOS).save(
                p, quality=84
            )
            n.image = bpy.data.images.load(p)

bpy.ops.object.select_all(action='DESELECT')
for o in sc.objects:
    if o.type in ('MESH', 'ARMATURE'):
        o.select_set(True)
bpy.ops.export_scene.gltf(
    filepath=out,
    export_format='GLB',
    use_selection=True,
    export_animations=True,
    export_animation_mode='NLA_TRACKS',
    export_force_sampling=True,
    export_skins=True,
    export_morph=False,
    export_image_format='JPEG',
    export_yup=True,
    export_extras=False,
    export_normals=True,
    export_texcoords=True,
)
meta['triangles'] = tris
meta['bytes'] = os.path.getsize(out)
json.dump(meta, open(os.path.splitext(out)[0] + '.meta.json', 'w'), indent=1)
print(
    'gamepack: wrote %s (%.2f MB, %d triangles, clips %s)'
    % (out, os.path.getsize(out) / 1e6, tris, ', '.join(P['clips']))
)
