import sys
import os
import json
import math
import bpy
import numpy as np

argv = sys.argv[sys.argv.index('--') + 1 :]
src, jfile, pfile, out = argv[0], argv[1], argv[2], argv[3]


def flag(n, d=None):
    return argv[argv.index(n) + 1] if n in argv else d


bpy.ops.wm.open_mainfile(filepath=os.path.abspath(src))
J = json.load(open(jfile))
J.pop('parent', None)
PR = json.load(open(pfile))['props']
P_ = []
for o in bpy.data.objects:
    if o.type == 'MESH' and 'rest' in o.data.attributes and not o.name.startswith(('hand_', 'tail')):
        a = np.zeros(len(o.data.vertices) * 3)
        o.data.attributes['rest'].data.foreach_get('vector', a)
        P_.append(a.reshape(-1, 3))
P = np.concatenate(P_)
yc = float(np.median(P[:, 1]))
FRONT = None
if flag('--carve'):
    from PIL import Image

    PJ = json.load(open(os.path.join(flag('--carve'), 'proj.json')))
    FRONT = (
        np.asarray(Image.open(os.path.join(flag('--carve'), 'front.png')).convert('RGB')).astype(float) / 255,
        PJ['front'],
        PJ['H'],
    )


def surface(z, az):
    """the outermost painted point at height z in direction az, and that direction"""
    d = np.array([math.sin(math.radians(az)), -math.cos(math.radians(az)), 0.0])
    s = P[np.abs(P[:, 2] - z) < 0.01]
    rel = s - np.array([0, yc, 0])
    along = rel @ d
    side = np.linalg.norm(rel[:, :2] - np.outer(along, d[:2]), axis=1)
    k = (side < 0.025) & (along > 0)
    r = float(along[k].max()) if k.any() else float(along.max())
    return np.array([0, yc, z]) + d * r, d


def mat(name, col, metal):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes['Principled BSDF']
    c = [float(v) ** 2.2 for v in col]
    b.inputs['Base Color'].default_value = (*c, 1)
    b.inputs['Metallic'].default_value = 0.85 if metal else 0.0
    b.inputs['Roughness'].default_value = 0.35 if metal else 0.75
    b.inputs['Emission Color'].default_value = (*c, 1)
    b.inputs['Emission Strength'].default_value = 0.25
    return m


def sample(c):
    if FRONT is None:
        return [0.3, 0.3, 0.3]
    im, (k_, c_, _, _), H_ = FRONT
    u = int(round(c[0] * k_ + c_))
    v = int(round((H_ - c[2]) * k_))
    win = im[max(v - 6, 0) : v + 7, max(u - 6, 0) : u + 7].reshape(-1, 3)
    return list(np.median(win, axis=0)) if len(win) else [0.3, 0.3, 0.3]


def tube(name, pts, r, cyclic=False):
    cu = bpy.data.curves.new(name, 'CURVE')
    cu.dimensions = '3D'
    cu.bevel_depth = r
    cu.bevel_resolution = 3
    cu.use_fill_caps = True
    sp = cu.splines.new('POLY')
    sp.points.add(len(pts) - 1)
    sp.use_cyclic_u = cyclic
    for i, p in enumerate(pts):
        sp.points[i].co = (*p, 1)
    o = bpy.data.objects.new(name, cu)
    bpy.context.scene.collection.objects.link(o)
    return o


def twisted(name, pts, r, cyclic=False, strands=3):
    """a laid rope: `strands` strands twisted round the path, each a tube; a plain tube read as a hose, not a rope (the owner
    11-11 08:06Z: "The rope is not really looking like a wrap of rope")"""
    P_ = np.array(pts, float)
    if cyclic:
        P_ = np.vstack([P_, P_[:1]])
    seg = np.linalg.norm(np.diff(P_, axis=0), axis=1)
    L = float(seg.sum())
    n = max(16, int(L / (r * 0.6)))
    t_ = np.concatenate([[0], np.cumsum(seg)]) / L
    u = np.linspace(0, 1, n, endpoint=not cyclic)
    C = np.stack([np.interp(u, t_, P_[:, i]) for i in range(3)], 1)
    T = np.gradient(C, axis=0)
    T /= np.maximum(np.linalg.norm(T, axis=1, keepdims=True), 1e-9)
    a = np.cross(T, [0, 0, 1.0])
    a[np.linalg.norm(a, axis=1) < 1e-6] = [1, 0, 0]
    N1 = a / np.linalg.norm(a, axis=1, keepdims=True)
    N2 = np.cross(T, N1)
    turns = L / (r * 5.0)
    out = []
    for k in range(strands):
        ph = 2 * math.pi * (k / strands + u * turns)
        Sp = C + (N1 * np.cos(ph)[:, None] + N2 * np.sin(ph)[:, None]) * (r * 0.5)
        out.append(tube('%s_s%d' % (name, k), [tuple(q) for q in Sp], r * 0.56, cyclic))
    return out


def knot(name, c, r):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=r, location=tuple(c), segments=16, ring_count=10)
    o = bpy.context.active_object
    o.name = name
    o.scale = (1, 1, 1.4)
    return o


def to_mesh(objs, name):
    bpy.ops.object.select_all(action='DESELECT')
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    bpy.ops.object.convert(target='MESH')
    if len(objs) > 1:
        bpy.ops.object.join()
    o = bpy.context.view_layer.objects.active
    o.name = name
    bpy.ops.object.shade_smooth()
    return o


made = {}
for pr in PR:
    nm = pr['name']
    ty = pr['type']
    s = float(pr.get('size', 0.1))
    parts = []
    if pr.get('from'):
        top = made[pr['from']]['bottom']
        d = made[pr['from']]['out']
        c = top - np.array([0, 0, s * 0.55]) + d * 0.004
    else:
        c, d = surface(float(pr['z']), float(pr['azimuth']))
    up = np.array([0, 0, 1.0])
    sd = np.cross(up, d)
    if ty == 'rope':
        rr = float(pr.get('thick', 0.0065))
        n = int(pr.get('loops', 4))
        top = c + up * s * 0.5
        for i in range(n):
            off = d * (rr * 1.1 * (i + 1))
            sw = sd * (0.004 * (i - n / 2))
            tilt = (i - n / 2) * float(pr.get('fan', 0.05))
            ls = 1 + 0.05 * ((i * 7) % 3 - 1)
            pts = []
            for t in np.linspace(0, 2 * math.pi, 40, endpoint=False):
                y_ = math.sin(t) * s * float(pr.get('round', 0.23)) * ls
                z_ = -(1 - math.cos(t)) * s * 0.5 * ls
                pts.append(top + off + sw + sd * (y_ + z_ * tilt) + up * z_)
            parts += twisted('%s_%d' % (nm, i), pts, rr, True)
        bind = [
            top
            + d * (rr * 1.1 * (n + 1) / 2)
            + (sd * math.cos(t) + d * math.sin(t)) * (rr * 1.1 * (n + 1) / 2 + rr)
            - up * 0.012
            for t in np.linspace(0, 2 * math.pi, 24, endpoint=False)
        ]
        parts += twisted(nm + '_bind', bind, rr * 0.8, True)
        bottom = top - up * s + d * rr * 1.1 * (n + 1) / 2
    elif ty == 'cord':
        L = float(pr.get('length', s))
        a_ = c + up * s * 0.55 - d * 0.004
        rc = float(pr.get('thick', 0.0025))
        parts += twisted(nm, [a_ - up * L * q for q in np.linspace(0, 1, 12)], rc)
        for q in pr.get('knots', []):
            parts.append(knot('%s_k%.2f' % (nm, q), a_ - up * L * q, rc * 1.9))
        bottom = a_ - up * L
    elif ty == 'anchor':
        rt = s * 0.12
        o_ = (made[pr['from']]['bottom'] - up * (s * 0.5 + rt - 0.004)) if pr.get('from') else c + d * 0.012
        parts.append(
            tube(
                nm + '_ring',
                [
                    o_ + up * (s * 0.5) + (sd * math.cos(t) + up * math.sin(t)) * rt
                    for t in np.linspace(0, 2 * math.pi, 20, endpoint=False)
                ],
                s * 0.025,
                True,
            )
        )
        parts.append(tube(nm + '_shank', [o_ + up * (s * 0.5 - rt), o_ - up * s * 0.5], s * 0.04))
        parts.append(
            tube(nm + '_stock', [o_ + up * s * 0.28 - sd * s * 0.22, o_ + up * s * 0.28 + sd * s * 0.22], s * 0.03)
        )
        arc = [
            o_ - up * s * 0.12 + (sd * math.sin(t) - up * math.cos(t)) * s * 0.38 for t in np.linspace(-1.2, 1.2, 16)
        ]
        parts.append(tube(nm + '_arms', arc, s * 0.035))
        for e, sg in ((arc[0], -1), (arc[-1], 1)):
            parts.append(tube(nm + '_fluke%d' % sg, [e, e + (up * 0.8 + sd * sg * 0.5) * s * 0.16], s * 0.05))
        bottom = o_ - up * s * 0.5
    elif ty == 'keys':
        o_ = c + d * 0.01
        rr = s * 0.2
        parts.append(
            tube(
                nm + '_ring',
                [
                    o_ + (sd * math.cos(t) + up * math.sin(t)) * rr
                    for t in np.linspace(0, 2 * math.pi, 24, endpoint=False)
                ],
                0.0022,
                True,
            )
        )
        for i, ang in enumerate((-0.35, 0.0, 0.3)):
            hd = o_ - up * rr + sd * (ang * rr)
            dirk = -(up * math.cos(ang) - sd * math.sin(ang))
            br = s * 0.1
            bc = hd + dirk * br
            parts.append(
                tube(
                    '%s_bow%d' % (nm, i),
                    [
                        bc + (sd * math.cos(t) + dirk * math.sin(t)) * br
                        for t in np.linspace(0, 2 * math.pi, 16, endpoint=False)
                    ],
                    s * 0.025,
                    True,
                )
            )
            sh0 = bc + dirk * br
            sh1 = sh0 + dirk * s * 0.55
            parts.append(tube('%s_shaft%d' % (nm, i), [sh0, sh1], s * 0.022))
            parts.append(
                tube(
                    '%s_bit%d' % (nm, i),
                    [sh1 - dirk * s * 0.06, sh1 - dirk * s * 0.06 + np.cross(d, dirk) * s * 0.12],
                    s * 0.03,
                )
            )
        bottom = o_ - up * s
    else:
        raise SystemExit('unknown prop type %s' % ty)
    o = to_mesh(parts, 'prop_' + nm)
    col = pr.get('color') or sample(c + d * 0.01)
    o.data.materials.clear()
    o.data.materials.append(mat('prop_' + nm, col, bool(pr.get('metal'))))
    o['bone'] = pr.get('bone', 'pelvis')
    made[nm] = {'bottom': bottom, 'out': d}
    print(
        'prop %s (%s): at %s, %d vertices, colour %s, on %s'
        % (nm, ty, np.round(c, 3).tolist(), len(o.data.vertices), np.round(col, 2).tolist(), o['bone'])
    )
bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(out))
