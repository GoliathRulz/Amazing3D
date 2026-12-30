import sys
import os
import json
import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from formula import formula

WEBP = '.webp'
BASE_COLOUR = 'Base Color'


argv = sys.argv[sys.argv.index('--') + 1 :]
src, spec, out = argv[0], json.load(open(argv[1])), argv[2]


def flag(n, d=None):
    return argv[argv.index(n) + 1] if n in argv else d


bpy.ops.wm.open_mainfile(filepath=os.path.abspath(src))
TEX = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'textures')
SRC = json.load(open(os.path.join(TEX, 'SOURCES.json')))
from PIL import Image

cd = flag('--carve')
PJ = json.load(open(os.path.join(cd, 'proj.json')))
H = PJ['H']
IM = {n: np.asarray(Image.open(os.path.join(cd, n + '.png')).convert('RGB')).astype(float) for n in ('front', 'back')}
VIEW = {
    'front': (PJ['front'][0], PJ['front'][1], np.array([0.0, -1.0, 0.0]), 1, 'vis_0'),
    'back': (PJ['back'][0], PJ['back'][1], np.array([0.0, 1.0, 0.0]), -1, 'vis_180'),
}


def attr(me, name, kind='FLOAT_VECTOR'):
    a = me.attributes.get(name)
    if a is None:
        return None
    n = len(me.vertices)
    v = np.zeros(n * (3 if kind == 'FLOAT_VECTOR' else 1))
    a.data.foreach_get('vector' if kind == 'FLOAT_VECTOR' else 'value', v)
    return v.reshape(n, 3) if kind == 'FLOAT_VECTOR' else v


bases = {}
for name, sp in spec.items():
    o = bpy.data.objects.get(name)
    if o is None or o.type != 'MESH':
        print('no object', name)
        continue
    if sp.get('hide'):
        o.hide_render = True
        o.hide_set(True)
        o['undressed'] = True
        print('%s: left out' % name)
        continue
    me = o.data
    P = attr(me, 'rest')
    Nn = attr(me, 'restn')
    PA = attr(me, 'paint_at')
    PN = attr(me, 'paint_n')
    plain = PA is None and (isinstance(sp.get('color'), list) or sp.get('like') in bases)
    if not plain and (P is None or PA is None):
        print('not painted', name)
        continue
    if plain and P is None:
        n_ = len(me.vertices)
        P = np.zeros(n_ * 3)
        me.vertices.foreach_get('co', P)
        P = P.reshape(-1, 3)
    if plain:
        sp = dict(
            sp,
            color=list(sp['color']) if isinstance(sp.get('color'), list) else [float(x) for x in bases[sp['like']]],
            details=0,
        )
    col = np.zeros((len(P), 3))
    face = np.zeros(len(P))
    for vn, (k, c, look_out, sgn, va) in [] if plain else VIEW.items():
        vis = attr(me, va, 'FLOAT')
        f = np.clip(PN @ look_out, 0, 1) * (vis if vis is not None else 1)
        u = np.clip(np.round(PA[:, 0] * k * sgn + c).astype(int), 0, IM[vn].shape[1] - 1)
        v = np.clip(np.round((H - PA[:, 2]) * k).astype(int), 0, IM[vn].shape[0] - 1)
        tk = f > face
        face[tk] = f[tk]
        col[tk] = IM[vn][v[tk], u[tk]]
    sq = face > 0.75
    key = (col[:, 1] > col[:, 0] + 10) & (col[:, 1] > col[:, 2] + 10)
    base = (
        np.array(sp['color'], float)
        if isinstance(sp.get('color'), list)
        else np.median(col[sq & ~key] if (sq & ~key).sum() > 20 else col, axis=0)
    )
    tol = float(sp.get('details', 60))
    det = (sq & ~key & (np.abs(col - base).max(1) > tol)).astype(float) if tol > 0 else np.zeros(len(P))
    if sp.get(
        'details_where'
    ):
        det *= formula(sp['details_where'], {'abs': np.abs}, {'x': P[:, 0], 'y': P[:, 1], 'z': P[:, 2]}).astype(float)
    E = np.zeros(len(me.edges) * 2, int)
    me.edges.foreach_get('vertices', E)
    E = E.reshape(-1, 2)
    for _ in range(2):
        acc = det.copy()
        cnt = np.ones(len(det))
        np.add.at(acc, E[:, 0], det[E[:, 1]])
        np.add.at(acc, E[:, 1], det[E[:, 0]])
        np.add.at(cnt, E[:, 0], 1)
        np.add.at(cnt, E[:, 1], 1)
        det = acc / cnt
    da = me.attributes.get('detail') or me.attributes.new('detail', 'FLOAT', 'POINT')
    da.data.foreach_set('value', det)
    pm = me.materials[0]
    m = pm.copy()
    m.name = 'painted_' + name
    nt = m.node_tree
    Nd = nt.nodes
    Lk = nt.links
    bs = next(n for n in Nd if n.type == 'BSDF_PRINCIPLED')
    lk = bs.inputs[BASE_COLOUR].links
    painted = lk[0].from_socket if lk else None
    lin = [float((x / 255.0) ** 2.2) for x in base]
    own = Nd.new('ShaderNodeRGB')
    own.outputs[0].default_value = (*lin, 1)
    ownc = own.outputs[0]
    surf = sp.get('surface')
    if surf and os.path.exists(os.path.join(TEX, surf + WEBP)):
        if 'grain' not in me.uv_layers:
            me.uv_layers.new(name='grain')
        me.uv_layers.active = me.uv_layers['grain']
        bpy.ops.object.select_all(action='DESELECT')
        o.select_set(True)
        bpy.context.view_layer.objects.active = o
        bpy.ops.object.mode_set(mode='EDIT')
        bpy.ops.mesh.select_all(action='SELECT')
        size = float(SRC.get(surf, {}).get('size_m') or 0.3)
        bpy.ops.uv.cube_project(cube_size=size, scale_to_bounds=False, correct_aspect=False)
        bpy.ops.object.mode_set(mode='OBJECT')
        uvn = Nd.new('ShaderNodeUVMap')
        uvn.uv_map = 'grain'
        tx = Nd.new('ShaderNodeTexImage')
        tx.image = bpy.data.images.load(os.path.join(TEX, surf + WEBP))
        Lk.new(uvn.outputs[0], tx.inputs[0])
        bw = Nd.new('ShaderNodeRGBToBW')
        Lk.new(tx.outputs['Color'], bw.inputs[0])
        im_ = np.asarray(Image.open(os.path.join(TEX, surf + WEBP)).convert('L')).astype(float) / 255
        mid = float(np.mean(im_**2.2)) or 0.2
        sc = Nd.new('ShaderNodeMath')
        sc.operation = 'DIVIDE'
        Lk.new(bw.outputs[0], sc.inputs[0])
        sc.inputs[1].default_value = mid
        g = Nd.new('ShaderNodeMath')
        g.operation = 'POWER'
        Lk.new(sc.outputs[0], g.inputs[0])
        g.inputs[1].default_value = float(sp.get('grain', 0.6))
        mul = Nd.new('ShaderNodeMix')
        mul.data_type = 'RGBA'
        mul.blend_type = 'MULTIPLY'
        mul.inputs['Factor'].default_value = 1.0
        mul.inputs[6].default_value = (*lin, 1)
        Lk.new(g.outputs[0], mul.inputs[7])
        ownc = mul.outputs[2]
        me.uv_layers.active = me.uv_layers[0]
    if painted is not None and tol > 0:
        at = Nd.new('ShaderNodeAttribute')
        at.attribute_name = 'detail'
        mx = Nd.new('ShaderNodeMix')
        mx.data_type = 'RGBA'
        Lk.new(at.outputs['Fac'], mx.inputs['Factor'])
        Lk.new(ownc, mx.inputs[6])
        Lk.new(painted, mx.inputs[7])
        res = mx.outputs[2]
    else:
        res = ownc
    for sock in (BASE_COLOUR, 'Emission Color'):
        if sock in bs.inputs:
            for l_ in list(bs.inputs[sock].links):
                Lk.remove(l_)
            Lk.new(res, bs.inputs[sock])
    if 'rough' in sp:
        bs.inputs['Roughness'].default_value = float(sp['rough'])
    for i in range(min(len(me.materials), int(sp.get('slots', len(me.materials))))):
        me.materials[i] = m
    print(
        '%s: colour %s, %s, %.1f%% detail'
        % (name, [int(x) for x in base], surf or 'no grain', 100 * (det > 0.5).mean())
    )
    if name.startswith('part_'):
        bases[name] = base
body = bpy.data.objects.get('body')
if (
    body is not None
    and bases
    and body.data.attributes.get('bare_cover') is not None
    and spec.get('under_colour') is not False
):
    from mathutils import kdtree

    bme = body.data
    nB = len(bme.vertices)
    Pb = np.zeros(nB * 3)
    bme.vertices.foreach_get('co', Pb)
    Pb = Pb.reshape(-1, 3)
    pts, lab = [], []
    for k_, (nm_, _b) in enumerate(bases.items()):
        ob_ = bpy.data.objects[nm_]
        if ob_.get('undressed'):
            continue
        for v in ob_.data.vertices:
            pts.append(v.co.copy())
            lab.append(k_)
    if pts:
        kd = kdtree.KDTree(len(pts))
        for i, c in enumerate(pts):
            kd.insert(c, i)
        kd.balance()
        cols = np.array([[(x / 255.0) ** 2.2 for x in b_] for b_ in bases.values()])
        fd = [kd.find(Vector(p)) for p in Pb]
        uc = np.array([cols[lab[f[1]]] for f in fd])
        ua = bme.attributes.get('under_col') or bme.attributes.new('under_col', 'FLOAT_COLOR', 'POINT')
        ua.data.foreach_set('color', np.c_[uc, np.ones(nB)].ravel())
        cv_ = np.zeros(nB)
        bme.attributes['bare_cover'].data.foreach_get('value', cv_)
        lim_ = np.array(
            [
                0.0
                if spec.get(nm_, {}).get('under') is False
                else 0.012
                if bpy.data.objects[nm_].get('tight')
                else 0.025
                for nm_ in bases
            ]
        )
        lab_ = np.array([lab[f[1]] for f in fd])
        dd_ = np.array([f[2] for f in fd])
        lm_ = lim_[lab_]
        um = cv_ * np.clip((lm_ - dd_) / np.maximum(0.4 * lm_, 1e-6), 0, 1)
        ma_ = bme.attributes.get('under_mask') or bme.attributes.new('under_mask', 'FLOAT', 'POINT')
        ma_.data.foreach_set('value', um)
        m = bme.materials[0]
        nt = m.node_tree
        Nd = nt.nodes
        Lk = nt.links
        bs = next(n for n in Nd if n.type == 'BSDF_PRINCIPLED')
        src_ = bs.inputs[BASE_COLOUR].links[0].from_socket
        ca_ = Nd.new('ShaderNodeAttribute')
        ca_.attribute_name = 'under_mask'
        cc_ = Nd.new('ShaderNodeAttribute')
        cc_.attribute_name = 'under_col'
        mx = Nd.new('ShaderNodeMix')
        mx.data_type = 'RGBA'
        Lk.new(ca_.outputs['Fac'], mx.inputs['Factor'])
        Lk.new(src_, mx.inputs[6])
        Lk.new(cc_.outputs['Color'], mx.inputs[7])
        for sock in (BASE_COLOUR, 'Emission Color'):
            if sock in bs.inputs:
                for l_ in list(bs.inputs[sock].links):
                    Lk.remove(l_)
                Lk.new(mx.outputs[2], bs.inputs[sock])
        print('body: the skin under the clothes takes their colours (%d points)' % nB)
bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(out))
