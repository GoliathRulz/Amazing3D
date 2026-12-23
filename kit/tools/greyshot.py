import bpy
import sys
from mathutils import Vector

a = sys.argv[sys.argv.index('--') + 1 :]
f, out = a[0], a[1]


def flag(n, d):
    return a[a.index(n) + 1] if n in a else d


bpy.ops.wm.read_factory_settings(use_empty=True)
if f.endswith('.blend'):
    bpy.ops.wm.open_mainfile(filepath=f)
else:
    bpy.ops.import_scene.gltf(filepath=f)
g = bpy.data.materials.new('grey')
g.use_nodes = True
g.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value = (0.6, 0.6, 0.6, 1)
ms = [o for o in bpy.data.objects if o.type == 'MESH']
for o in ms:
    o.data.materials.clear()
    o.data.materials.append(g)
dg = bpy.context.evaluated_depsgraph_get()
pts = []
for o in ms:
    e = o.evaluated_get(dg)
    me = e.to_mesh()
    pts += [o.matrix_world @ v.co for v in me.vertices]
    e.to_mesh_clear()
import numpy as np

Pa = np.array([p[:] for p in pts])
lo = Vector(np.percentile(Pa, 0.5, 0))
hi = Vector(np.percentile(Pa, 99.5, 0))
c = Vector(map(float, flag('--c', '').split(','))) if flag('--c', '') else (lo + hi) / 2
sz = float(flag('--size', max(hi - lo) * 1.05))
print('greyshot: middle', [round(v, 3) for v in c], 'size', round(sz, 3))
sc = bpy.context.scene
sc.render.engine = 'CYCLES'
sc.cycles.samples = 16
sc.render.resolution_x = sc.render.resolution_y = 640
w = bpy.data.worlds.new('w')
w.use_nodes = True
bg = w.node_tree.nodes['Background']
bg.inputs[1].default_value = 1.0
bg.inputs[0].default_value = (0.05, 0.07, 0.05, 1)
sc.world = w
for o in list(sc.objects):
    if o.type in ('LIGHT', 'CAMERA'):
        bpy.data.objects.remove(o)
L = bpy.data.lights.new('sun', 'SUN')
L.energy = 3.5
lo_ = bpy.data.objects.new('sun', L)
sc.collection.objects.link(lo_)
lo_.rotation_euler = (0.7, 0.5, -0.2)
sc.view_settings.view_transform = 'Standard'
shots = []
for i, d in enumerate([(1, 0, 0), (0, -1, 0), (0.6, -0.8, 0.15)]):
    cam = bpy.data.cameras.new('c')
    cam.type = 'ORTHO'
    cam.ortho_scale = sz
    cam.clip_end = 50
    co = bpy.data.objects.new('c', cam)
    sc.collection.objects.link(co)
    co.location = c + Vector(d).normalized() * 5
    co.rotation_euler = (c - co.location).to_track_quat('-Z', 'Y').to_euler()
    sc.camera = co
    sc.render.filepath = out + '.%d.png' % i
    bpy.ops.render.render(write_still=True)
    shots.append(sc.render.filepath)
W = sc.render.resolution_x
im = bpy.data.images.new('grey', W * 3, W)
px = [0.0] * (W * 3 * W * 4)
for k, p in enumerate(shots):
    s = bpy.data.images.load(p)
    sp = list(s.pixels)
    for y in range(W):
        row = sp[y * W * 4 : (y + 1) * W * 4]
        at = (y * W * 3 + k * W) * 4
        px[at : at + W * 4] = row
im.pixels = px
im.filepath_raw = out
im.file_format = 'PNG'
im.save()
print('greyshot: wrote %s (side, front, three quarters)' % out)
import numpy as np
from PIL import Image as _I
from scipy.ndimage import gaussian_filter as _G, binary_erosion as _E

rs = []
for p in shots:
    im = np.asarray(_I.open(p).convert('RGB')).astype(float) / 255
    bgc = np.median(np.concatenate([im[0], im[-1]]), 0)
    m = _E(np.sqrt(((im - bgc) ** 2).sum(2)) > 0.04, iterations=6)
    L = im @ np.array([0.299, 0.587, 0.114])
    hp = L - _G(L, 4)
    gy = np.abs(np.diff(hp, axis=0))[:, :-1]
    gx = np.abs(np.diff(hp, axis=1))[:-1, :]
    mm = m[:-1, :-1]
    rs.append(float(gy[mm].mean() / max(gx[mm].mean(), 1e-6)) if mm.sum() > 100 else 1.0)
mxr = float(flag('--max', 1.35))
sc_ = sum(rs) / len(rs)
msg = 'level ridging %.2f (side %.2f, front %.2f, three quarters %.2f; a smooth body reads about 1)' % (
    sc_,
    rs[0],
    rs[1],
    rs[2],
)
if sc_ > mxr:
    print('greyshot: FAIL ' + msg + ': stacked layers, smooth them with a "shell" swell after the conform (L919)')
    sys.exit(1)
print('greyshot: pass ' + msg)
