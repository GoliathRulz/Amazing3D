import bpy
import bmesh
import sys
import os
import math
import numpy as np
from mathutils import Vector

argv = sys.argv[sys.argv.index('--') + 1 :]
src, out = argv[0], argv[1]


def flag(n, d=None):
    return argv[argv.index(n) + 1] if n in argv else d


bpy.ops.wm.open_mainfile(filepath=os.path.abspath(src))
ao = [o for o in bpy.data.objects if o.type == 'ARMATURE'][0]
MW = ao.matrix_world
MWi = MW.inverted()
FL = [float(x) for x in flag('--finger', '0.075,0.065,0.055').split(',')]
WID = float(flag('--width', 0.032))
SPREAD = float(flag('--spread', 10))
white = (0.92, 0.91, 0.89)
for nm in ('wingfold.L', 'wingfold.R'):
    o = bpy.data.objects.get(nm)
    if o and o.data.color_attributes:
        ca = o.data.color_attributes[0]
        c = np.zeros(len(ca.data) * 4)
        ca.data.foreach_get('color', c)
        c = c.reshape(-1, 4)[:, :3]
        white = tuple(np.percentile(c, 80, axis=0))
        break
if flag('--colour'):
    white = tuple(
        float(x) / 255 for x in flag('--colour').split(',')
    )
MAT = bpy.data.materials.new('wingtip')
MAT.use_nodes = True
_b = MAT.node_tree.nodes['Principled BSDF']
_b.inputs['Base Color'].default_value = (*[x**2.2 for x in white], 1.0)
_b.inputs['Roughness'].default_value = 0.6
if 'Sheen Weight' in _b.inputs:
    _b.inputs['Sheen Weight'].default_value = 0.15


def feather(bm, base, d, w_ax, t_ax, w, t, length, tip):
    n, rows = 8, 6
    rings = []
    for i in range(rows + 1):
        u = i / rows
        p = base + d * (length * u)
        k = max(0.1, math.sqrt(max(0.0, 1 - u**2.5))) if tip else 1.0
        rings.append(
            [
                bm.verts.new(
                    p + w_ax * (w * k * math.cos(2 * math.pi * j / n)) + t_ax * (t * k * math.sin(2 * math.pi * j / n))
                )
                for j in range(n)
            ]
        )
    c0 = bm.verts.new(base - d * (0.2 * length))
    c1 = bm.verts.new(base + d * (length * (1.04 if tip else 1.02)))
    for j in range(n):
        k = (j + 1) % n
        bm.faces.new((c0, rings[0][k], rings[0][j]))
        bm.faces.new((c1, rings[-1][j], rings[-1][k]))
        for i in range(rows):
            bm.faces.new((rings[i][j], rings[i][k], rings[i + 1][k], rings[i + 1][j]))
    return [c0, c1] + [v for r in rings for v in r]


for side in ('L', 'R'):
    hb = ao.data.bones['hand.' + side]
    W = MW @ hb.head_local
    T = MW @ hb.tail_local
    d = (T - W).normalized()
    Lh = (T - W).length
    front = Vector((0, -1, 0))
    pn = (front - d * front.dot(d)).normalized()
    fw = pn.cross(d).normalized()
    if fw.z > 0:
        fw = -fw
    wing = bpy.data.objects.get('wing.' + side)
    bpy.context.view_layer.objects.active = ao
    bpy.ops.object.mode_set(mode='EDIT')
    eb = ao.data.edit_bones
    names = []

    def chain(prefix, root, dk, lens):
        parent = eb['hand.' + side]
        p = root.copy()
        for j, ln in enumerate(lens):
            nm = prefix % (j + 1)
            b = eb.new(nm)
            b.head = MWi @ p
            b.tail = MWi @ (p + dk * ln)
            b.align_roll(MWi.to_3x3() @ pn)
            b.parent = parent
            b.use_connect = j > 0
            b.use_deform = True
            names.append((nm, p.copy(), dk.copy(), ln, j == len(lens) - 1))
            parent = b
            p = p + dk * ln

    for k in range(4):
        ang = math.radians(SPREAD * (k + 0.5))
        dk = (math.cos(ang) * d + math.sin(ang) * fw).normalized()
        root = W + d * (Lh * (0.55 + 0.12 * k)) + fw * (0.012 * k)
        chain('finger%d_%%d.%s' % (k + 1, side), root, dk, [x * (1.0 - 0.06 * k) for x in FL])
    ang = math.radians(-22)
    dt = (math.cos(ang) * d + math.sin(ang) * fw).normalized()
    chain('thumb%%d.%s' % side, W + d * 0.02 - fw * 0.008, dt, [FL[0] * 0.8, FL[1] * 0.7])
    bpy.ops.object.mode_set(mode='OBJECT')
    bm = bmesh.new()
    groups = {}
    for nm, p, dk, ln, last in names:
        wa = (pn.cross(dk)).normalized()
        w = WID * (0.8 if nm.startswith('thumb') else 1.0)
        groups[nm] = feather(bm, p, dk, wa, pn, w * 0.5, 0.0035, ln, last)
    me = bpy.data.meshes.new('wingtip.' + side)
    bm.normal_update()
    bm.to_mesh(me)
    vix = {v: i for i, v in enumerate(bm.verts)}
    bm.free()
    o = bpy.data.objects.new('wingtip.' + side, me)
    bpy.context.scene.collection.objects.link(o)
    me.polygons.foreach_set('use_smooth', [True] * len(me.polygons))
    me.materials.append(MAT)
    for nm, vs in groups.items():
        g = o.vertex_groups.new(name=nm)
        g.add([vix[v] for v in vs], 1.0, 'REPLACE')
    o.parent = ao
    md = o.modifiers.new('Armature', 'ARMATURE')
    md.object = ao
    o['own_weights'] = 1
    if wing and wing.data.shape_keys and wing.data.shape_keys.key_blocks.get('fold'):
        from scipy.spatial import cKDTree

        kb = wing.data.shape_keys.key_blocks
        B = np.array([(wing.matrix_world @ v.co)[:] for v in kb['Basis'].data])
        F = np.array([(wing.matrix_world @ v.co)[:] for v in kb['fold'].data])
        _, nn = cKDTree(B).query(np.array([v.co[:] for v in me.vertices]))
        o.shape_key_add(name='Basis')
        kf = o.shape_key_add(name='fold')
        for i, v in enumerate(me.vertices):
            kf.data[i].co = Vector(np.array(v.co[:]) + F[nn[i]] - B[nn[i]])
    print('winghand: %s, %d joints' % (o.name, len(names)))
bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(out))
print('winghand: ok, wrote %s' % out)
