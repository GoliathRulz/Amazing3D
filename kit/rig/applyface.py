"""rig/applyface.py - puts a baked face paint and an iris texture on a built human (L1311): the paint is laid over the
skin material by its own alpha, the base skin colour under it set from the paint's json, and the eyes take the new
iris picture. Run inside Blender's Python (bpy).

    python3 rig/applyface.py -- <built.blend> <face.png> <out.blend> [eyes.png]

face.png is tools/facebake.py's paint with face.png.json ({"skin": [r, g, b]}) beside it; eyes.png is
tools/irispaint.py's texture.
Flow: open the blend; on every material named skin*, the paint's colour and alpha mix over the base skin colour into
the principled shader's base colour (any old link there removed); on every material named eyes*, each image node takes
the new iris picture and loses its shine (L1391); save as out.blend.

Works with: tools/facebake.py, tools/irispaint.py, rig/human.py (builds the blend), rig/tunerender.py (renders it).
"""

import json
import os
import sys

import bpy
import numpy as np

EYE_SHINE = 0.0
SOCKET_SEED = (0.129, 0.590)
SOCKET = (205, 196, 190)
SOCKET_GLOW, SOCKET_GLOW_STRENGTH = (0.55, 0.32, 0.30), 0.6

a = sys.argv[sys.argv.index('--') + 1 :]
blend, tex, out = a[:3]
eye = a[3] if len(a) > 3 else None
bpy.ops.wm.open_mainfile(filepath=blend)
img = bpy.data.images.load(tex)
img.alpha_mode = 'STRAIGHT'
skin = json.load(open(tex + '.json'))['skin']


def lin(c):
    """An sRGB channel 0..255 as Blender's linear value."""
    return ((c / 255 + 0.055) / 1.055) ** 2.4 if c / 255 > 0.04045 else c / 255 / 12.92


for m in bpy.data.materials:
    if not m.use_nodes:
        continue
    nt = m.node_tree
    if m.name.startswith('skin'):
        bs = [n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED'][0]
        inp = bs.inputs['Base Color']
        for lk in list(inp.links):
            nt.links.remove(lk)
        ti = nt.nodes.new('ShaderNodeTexImage')
        ti.image = img
        uv = nt.nodes.new('ShaderNodeUVMap')
        uv.uv_map = 'UVMap'
        nt.links.new(uv.outputs[0], ti.inputs[0])
        mx = nt.nodes.new('ShaderNodeMix')
        mx.data_type = 'RGBA'
        mx.inputs[6].default_value = [lin(c) for c in skin] + [1]
        nt.links.new(ti.outputs['Alpha'], mx.inputs[0])
        nt.links.new(ti.outputs['Color'], mx.inputs[7])
        nt.links.new(mx.outputs[2], inp)
        print('applyface: face paint on', m.name)
    if eye and m.name.startswith('eyes'):
        for n in nt.nodes:
            if n.type == 'TEX_IMAGE':
                n.image = bpy.data.images.load(eye)
                print('applyface: iris picture on', m.name)
        for n in nt.nodes:
            if n.type == 'BSDF_PRINCIPLED':
                n.inputs['Specular IOR Level'].default_value = EYE_SHINE


def flooder(by_key, corner):
    def flood(start):
        """Every polygon reached from start through shared UV points."""
        seen, todo = {start}, [start]
        while todo:
            for k in corner[todo.pop()]:
                for j in by_key[k]:
                    if j not in seen:
                        seen.add(j)
                        todo.append(j)
        return seen

    return flood


def socket_faces(me):
    """The body's polygons of both eye sockets' inside walls: the UV island holding SOCKET_SEED (flooded through
    shared UV points) and the polygons made of the x-mirror of its points."""
    uv = me.uv_layers.active.data
    by_key, corner = {}, []
    for p in me.polygons:
        ks = [tuple(np.round(uv[li].uv, 5)) for li in p.loop_indices]
        corner.append(ks)
        for k in ks:
            by_key.setdefault(k, []).append(p.index)
    seed = None
    for p in me.polygons:
        q = np.array([uv[li].uv for li in p.loop_indices])
        if (q.min(0) <= SOCKET_SEED).all() and (q.max(0) >= SOCKET_SEED).all():
            seed = p.index
            break
    if seed is None:
        return set()

    flood = flooder(by_key, corner)

    one = flood(seed)
    co = np.array([v.co[:] for v in me.vertices])
    pts = {v for i in one for v in me.polygons[i].vertices}
    mirror = {int(np.argmin(((co - co[v] * [-1, 1, 1]) ** 2).sum(1))) for v in pts}
    other = [p.index for p in me.polygons if p.index not in one and all(v in mirror for v in p.vertices)]
    return one | (flood(other[0]) if other else set())


body = bpy.data.objects.get('body')
if body is not None and body.data.uv_layers.active:
    hit = socket_faces(body.data)
    if hit:
        sm = bpy.data.materials.new('socket')
        sm.use_nodes = True
        bs = [n for n in sm.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'][0]
        bs.inputs['Base Color'].default_value = [lin(c) for c in SOCKET] + [1]
        bs.inputs['Roughness'].default_value = 1.0
        bs.inputs['Specular IOR Level'].default_value = 0.0
        bs.inputs['Subsurface Weight'].default_value = 0.0
        bs.inputs['Emission Color'].default_value = list(SOCKET_GLOW) + [1]
        bs.inputs['Emission Strength'].default_value = SOCKET_GLOW_STRENGTH
        body.data.materials.append(sm)
        k = len(body.data.materials) - 1
        for i in hit:
            body.data.polygons[i].material_index = k
    print('applyface: %d socket faces given their own plain material' % len(hit))
for im_ in bpy.data.images:
    if im_.source == 'FILE' and not im_.packed_file and os.path.exists(bpy.path.abspath(im_.filepath)):
        im_.pack()
bpy.ops.wm.save_as_mainfile(filepath=out)
