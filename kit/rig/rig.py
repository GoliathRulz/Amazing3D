import bpy
import bmesh
import math
import sys
import os
import json
import struct
import shutil
from mathutils import Vector, Matrix

ARGS = sys.argv[sys.argv.index('--') + 1 :] if '--' in sys.argv else []


def flag(name, default=None):
    if name in ARGS:
        i = ARGS.index(name)
        return ARGS[i + 1] if i + 1 < len(ARGS) and not ARGS[i + 1].startswith('--') else True
    return default


def _bsdf(m):
    return m.node_tree.nodes['Principled BSDF']


def _coord(nt, out='Object'):
    tc = nt.nodes.new('ShaderNodeTexCoord')
    return tc.outputs[out]


def _bump(m, tex_out, strength, dist):
    nt = m.node_tree
    bp = nt.nodes.new('ShaderNodeBump')
    bp.inputs['Strength'].default_value = strength
    bp.inputs['Distance'].default_value = dist
    nt.links.new(tex_out, bp.inputs['Height'])
    nt.links.new(bp.outputs['Normal'], _bsdf(m).inputs['Normal'])


def _noise_color(m, c1, c2, scale, lo=0.3, hi=0.7):
    nt = m.node_tree
    n = nt.nodes.new('ShaderNodeTexNoise')
    n.inputs['Scale'].default_value = scale
    n.inputs['Detail'].default_value = 8
    nt.links.new(_coord(nt), n.inputs['Vector'])
    r = nt.nodes.new('ShaderNodeValToRGB')
    e = r.color_ramp.elements
    e[0].color = (*c1, 1)
    e[1].color = (*c2, 1)
    e[0].position = lo
    e[1].position = hi
    nt.links.new(n.outputs['Fac'], r.inputs['Fac'])
    nt.links.new(r.outputs['Color'], _bsdf(m).inputs['Base Color'])
    return r


def material(name, d):
    """d: {preset, color, colors, rough, metal, coat, sheen, sss, scale, bump, count}. Presets:
    plain, glossy, metal, glass-free eye (eye), feather (fine scale bump), scales (scalloped feathers or fish scales),
    fur (streaky noise), cloth (fine weave), velvet, leather (mottled, worn), stripes (vertical stripes round the body)."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = _bsdf(m)
    nt = m.node_tree
    p = d.get('preset', 'plain')
    col = d.get('color', (0.6, 0.6, 0.6))
    cols = d.get('colors')
    b.inputs['Base Color'].default_value = (*col, 1)
    b.inputs['Roughness'].default_value = d.get(
        'rough', {'glossy': 0.3, 'metal': 0.25, 'eye': 0.1, 'leather': 0.6, 'velvet': 0.8}.get(p, 0.6)
    )
    if p == 'metal' or d.get('metal'):
        b.inputs['Metallic'].default_value = 1.0
    if d.get('coat') or p in ('glossy', 'eye'):
        b.inputs['Coat Weight'].default_value = d.get('coat', 0.3 if p == 'glossy' else 1.0)
    if d.get('sheen') or p in ('feather', 'scales', 'velvet', 'fur'):
        b.inputs['Sheen Weight'].default_value = d.get('sheen', 0.6)
    if d.get('spec') is not None:
        b.inputs['Specular IOR Level'].default_value = d['spec']
    if d.get('sheenTint'):
        b.inputs['Sheen Tint'].default_value = (*d['sheenTint'], 1)
    if d.get('sss'):
        b.inputs['Subsurface Weight'].default_value = d['sss']
        b.inputs['Subsurface Scale'].default_value = d.get('sss_mm', 3) / 1000
    if p == 'feather':
        v = nt.nodes.new('ShaderNodeTexVoronoi')
        v.inputs['Scale'].default_value = d.get('scale', 140)
        nt.links.new(_coord(nt), v.inputs['Vector'])
        _bump(m, v.outputs['Distance'], d.get('bump', 0.05), 0.003)
    elif p == 'scales':
        v = nt.nodes.new('ShaderNodeTexVoronoi')
        v.feature = 'DISTANCE_TO_EDGE'
        v.inputs['Scale'].default_value = d.get('scale', 38)
        nt.links.new(_coord(nt), v.inputs['Vector'])
        _bump(m, v.outputs['Distance'], d.get('bump', 0.7), 0.01)
        if cols:
            r = nt.nodes.new('ShaderNodeValToRGB')
            e = r.color_ramp.elements
            e[0].color = (*cols[1], 1)
            e[0].position = 0.0
            e[1].color = (*cols[0], 1)
            e[1].position = d.get('edge', 0.06)
            nt.links.new(v.outputs['Distance'], r.inputs['Fac'])
            nt.links.new(r.outputs['Color'], b.inputs['Base Color'])
    elif p == 'fur':
        n = nt.nodes.new('ShaderNodeTexNoise')
        n.inputs['Scale'].default_value = d.get('scale', 60)
        n.inputs['Detail'].default_value = 10
        mp = nt.nodes.new('ShaderNodeMapping')
        mp.inputs['Scale'].default_value = (1, 1, 6)
        nt.links.new(_coord(nt), mp.inputs['Vector'])
        nt.links.new(mp.outputs[0], n.inputs['Vector'])
        _bump(m, n.outputs['Fac'], d.get('bump', 0.3), 0.004)
        if cols:
            _noise_color(m, cols[0], cols[1], d.get('scale', 60) / 6)
    elif p in ('cloth', 'velvet'):
        n = nt.nodes.new('ShaderNodeTexNoise')
        n.inputs['Scale'].default_value = d.get('scale', 500)
        nt.links.new(_coord(nt), n.inputs['Vector'])
        _bump(m, n.outputs['Fac'], d.get('bump', 0.06), 0.002)
        if cols:
            _noise_color(m, cols[0], cols[1], 4)
    elif p == 'leather':
        if cols:
            _noise_color(m, cols[0], cols[1], d.get('scale', 7))
        n = nt.nodes.new('ShaderNodeTexNoise')
        n.inputs['Scale'].default_value = 45
        nt.links.new(_coord(nt), n.inputs['Vector'])
        _bump(m, n.outputs['Fac'], d.get('bump', 0.3), 0.002)
    elif p == 'stripes':
        sx = nt.nodes.new('ShaderNodeSeparateXYZ')
        nt.links.new(_coord(nt), sx.inputs[0])
        at = nt.nodes.new('ShaderNodeMath')
        at.operation = 'ARCTAN2'
        nt.links.new(sx.outputs['X'], at.inputs[0])
        nt.links.new(sx.outputs['Y'], at.inputs[1])
        mu = nt.nodes.new('ShaderNodeMath')
        mu.operation = 'MULTIPLY'
        mu.inputs[1].default_value = d.get('count', 26) / (2 * math.pi)
        nt.links.new(at.outputs[0], mu.inputs[0])
        fr = nt.nodes.new('ShaderNodeMath')
        fr.operation = 'FRACT'
        nt.links.new(mu.outputs[0], fr.inputs[0])
        r = nt.nodes.new('ShaderNodeValToRGB')
        r.color_ramp.interpolation = 'CONSTANT'
        e = r.color_ramp.elements
        e[0].color = (*cols[0], 1)
        e[1].position = d.get('split', 0.55)
        e[1].color = (*cols[1], 1)
        nt.links.new(fr.outputs[0], r.inputs['Fac'])
        nt.links.new(r.outputs['Color'], b.inputs['Base Color'])
        n = nt.nodes.new('ShaderNodeTexNoise')
        n.inputs['Scale'].default_value = 500
        nt.links.new(_coord(nt), n.inputs['Vector'])
        _bump(m, n.outputs['Fac'], 0.06, 0.002)
    elif p == 'vane':
        uv = nt.nodes.new('ShaderNodeUVMap')
        uv.uv_map = 'vane'
        sp = nt.nodes.new('ShaderNodeSeparateXYZ')
        nt.links.new(uv.outputs[0], sp.inputs[0])

        def M(op, a, b=None, v=None):
            n = nt.nodes.new('ShaderNodeMath')
            n.operation = op
            for i, x in enumerate((a, b)):
                if x is None:
                    continue
                if isinstance(x, (int, float)):
                    n.inputs[i].default_value = x
                else:
                    nt.links.new(x, n.inputs[i])
            return n.outputs[0]

        across = M('ABSOLUTE', M('SUBTRACT', sp.outputs['X'], 0.5))
        across = M('MULTIPLY', across, 2.0)
        tipv = sp.outputs['Y']
        outline = M('MAXIMUM', across, tipv)
        rim = M('GREATER_THAN', outline, 1.0 - d.get('rim', 0.12))
        shaft = M('LESS_THAN', across, d.get('shaft', 0.06))
        base = (*col, 1)
        edge = (*d.get('edge', [c * 1.6 for c in col]), 1)
        sh = (*d.get('shaftColor', [c * 0.6 for c in col]), 1)
        m1 = nt.nodes.new('ShaderNodeMix')
        m1.data_type = 'RGBA'
        m1.inputs[6].default_value = base
        m1.inputs[7].default_value = edge
        nt.links.new(rim, m1.inputs['Factor'])
        m2 = nt.nodes.new('ShaderNodeMix')
        m2.data_type = 'RGBA'
        nt.links.new(m1.outputs[2], m2.inputs[6])
        m2.inputs[7].default_value = sh
        nt.links.new(shaft, m2.inputs['Factor'])
        nt.links.new(m2.outputs[2], b.inputs['Base Color'])
        if d.get('edgeMetal'):
            nt.links.new(rim, b.inputs['Metallic'])
        barb = M('ADD', M('MULTIPLY', across, 1.0), M('MULTIPLY', tipv, d.get('slant', 1.6)))
        w = nt.nodes.new('ShaderNodeTexWave')
        w.wave_type = 'BANDS'
        w.inputs['Scale'].default_value = d.get('barbs', 60)
        w.inputs['Distortion'].default_value = 1.5
        cx = nt.nodes.new('ShaderNodeCombineXYZ')
        nt.links.new(barb, cx.inputs['X'])
        nt.links.new(cx.outputs[0], w.inputs['Vector'])
        _bump(m, w.outputs['Fac'], d.get('bump', 0.25), 0.0015)
    elif p == 'scutes':
        mp = nt.nodes.new('ShaderNodeMapping')
        k = 1.0 / d.get('plate', 0.005)
        mp.inputs['Scale'].default_value = (k, k, k * d.get('rows', 0.8))
        nt.links.new(_coord(nt), mp.inputs['Vector'])
        v = nt.nodes.new('ShaderNodeTexVoronoi')
        v.feature = 'DISTANCE_TO_EDGE'
        v.inputs['Randomness'].default_value = 0.6
        nt.links.new(mp.outputs[0], v.inputs['Vector'])
        r = nt.nodes.new('ShaderNodeValToRGB')
        e = r.color_ramp.elements
        crease = d.get('crease', [c * 0.55 for c in col])
        e[0].color = (*crease, 1)
        e[0].position = 0.0
        e[1].color = (*col, 1)
        e[1].position = d.get('edge', 0.12)
        nt.links.new(v.outputs['Distance'], r.inputs['Fac'])
        nt.links.new(r.outputs['Color'], b.inputs['Base Color'])
        _bump(m, v.outputs['Distance'], d.get('bump', 0.6), 0.004)
    elif p == 'tex':
        tex_mat(m, d)
    elif cols:
        _noise_color(m, cols[0], cols[1], d.get('scale', 6))
    if d.get('detail'):
        detail_normal(m, d['detail'])
    if d.get('zones'):
        zones(m, d['zones'])
    if p not in ('metal', 'eye') and not d.get('clean'):
        grime(m, d.get('grime', 0.35))
    if p == 'leather' and d.get('wear', 0.5):
        scuff(m, d.get('wear', 0.5))
    return m


TEXDIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'textures')


def tex_mat(m, d):
    nt = m.node_tree
    b = _bsdf(m)
    mp = nt.nodes.new('ShaderNodeMapping')
    k = 1.0 / d.get('tile', 0.3)
    mp.inputs['Scale'].default_value = (k, k, k * d.get('stretch', 1.0))
    nt.links.new(_coord(nt), mp.inputs['Vector'])

    def img(name, colour):
        t = nt.nodes.new('ShaderNodeTexImage')
        t.image = bpy.data.images.load(os.path.join(TEXDIR, name + '.webp'), check_existing=True)
        t.image.colorspace_settings.name = 'sRGB' if colour else 'Non-Color'
        t.projection = 'BOX'
        t.projection_blend = d.get('blend', 0.35)
        nt.links.new(mp.outputs[0], t.inputs['Vector'])
        return t

    c = img(d['src'], True)
    if d.get('tint'):
        mx = nt.nodes.new('ShaderNodeMix')
        mx.data_type = 'RGBA'
        mx.blend_type = 'MULTIPLY'
        mx.inputs['Factor'].default_value = 1.0
        nt.links.new(c.outputs['Color'], mx.inputs[6])
        mx.inputs[7].default_value = (*d['tint'], 1)
        nt.links.new(mx.outputs[2], b.inputs['Base Color'])
    else:
        nt.links.new(c.outputs['Color'], b.inputs['Base Color'])
    if os.path.exists(os.path.join(TEXDIR, d['src'] + '-n.webp')):
        n = img(d['src'] + '-n', False)
        nm = nt.nodes.new('ShaderNodeNormalMap')
        nm.inputs['Strength'].default_value = d.get('bump', 1.0)
        nt.links.new(n.outputs['Color'], nm.inputs['Color'])
        nt.links.new(nm.outputs['Normal'], b.inputs['Normal'])


def zones(m, Z):
    """An animal's markings painted where they lie on the body: each zone `{color, at, r, scale, soft, sym}` is a soft
    ellipsoid in metres (world position) where the colour changes (a fox's cream throat and muzzle, the black backs of
    its ears, a white tail tip). Baked into the colour map on export like any other colour."""
    nt = m.node_tree
    b = _bsdf(m)
    inp = b.inputs['Base Color']
    if inp.is_linked:
        cur = inp.links[0].from_socket
    else:
        rgb = nt.nodes.new('ShaderNodeRGB')
        rgb.outputs[0].default_value = inp.default_value
        cur = rgb.outputs[0]
    an = nt.nodes.new('ShaderNodeAttribute')
    an.attribute_type = 'GEOMETRY'
    an.attribute_name = 'rest'
    pos = an.outputs['Vector']

    def V(op, a, v):
        n = nt.nodes.new('ShaderNodeVectorMath')
        n.operation = op
        nt.links.new(a, n.inputs[0])
        n.inputs[1].default_value = v
        return n.outputs['Vector'] if op != 'LENGTH' else n.outputs['Value']

    for z in Z:
        for sx in (1, -1) if z.get('sym') else (1,):
            at = (z['at'][0] * sx, z['at'][1], z['at'][2])
            sc = z.get('scale', (1, 1, 1))
            r = z['r']
            q = V('SUBTRACT', pos, at)
            q = V('DIVIDE', q, (sc[0] * r, sc[1] * r, sc[2] * r))
            ln = V('LENGTH', q, (0, 0, 0))
            mr = nt.nodes.new('ShaderNodeMapRange')
            mr.clamp = True
            nt.links.new(ln, mr.inputs['Value'])
            mr.inputs['From Min'].default_value = 1.0 - z.get('soft', 0.4)
            mr.inputs['From Max'].default_value = 1.0
            mr.inputs['To Min'].default_value = 1.0
            mr.inputs['To Max'].default_value = 0.0
            mx = nt.nodes.new('ShaderNodeMix')
            mx.data_type = 'RGBA'
            nt.links.new(mr.outputs['Result'], mx.inputs['Factor'])
            nt.links.new(cur, mx.inputs[6])
            mx.inputs[7].default_value = (*z['color'], 1)
            cur = mx.outputs[2]
    nt.links.new(cur, inp)


def detail_normal(m, d):
    """The surface's fine grain (a weave, leather grain, feather barbs) from a library normal map tiled at its real size:
    `detail: {src, tile, bump}`. The game lays the same map, tiled the same way, at run time (char-model.js)."""
    nt = m.node_tree
    b = _bsdf(m)
    mp = nt.nodes.new('ShaderNodeMapping')
    k = 1.0 / d.get('tile', 0.3)
    mp.inputs['Scale'].default_value = (k, k, k)
    nt.links.new(_coord(nt), mp.inputs['Vector'])
    t = nt.nodes.new('ShaderNodeTexImage')
    t.image = bpy.data.images.load(os.path.join(TEXDIR, d['src'] + '-n.webp'), check_existing=True)
    t.image.colorspace_settings.name = 'Non-Color'
    t.projection = 'BOX'
    t.projection_blend = 0.3
    nt.links.new(mp.outputs[0], t.inputs['Vector'])
    nm = nt.nodes.new('ShaderNodeNormalMap')
    nm.inputs['Strength'].default_value = d.get('bump', 1.0)
    nt.links.new(t.outputs['Color'], nm.inputs['Color'])
    nt.links.new(nm.outputs['Normal'], b.inputs['Normal'])


def detail_of(d):
    """What fine grain a spec material carries into the game: its own `detail`, else a `tex` surface's own normal map."""
    if d.get('detail'):
        return d['detail']
    if d.get('preset') == 'tex' and os.path.exists(os.path.join(TEXDIR, d['src'] + '-n.webp')):
        return {'src': d['src'], 'tile': d.get('tile', 0.3), 'bump': d.get('bump', 1.0)}
    return None


def grime(m, amount):
    """MAKE IT REAL: no colour is flat in life. A soft breakup of the colour and darker dirt where light cannot reach."""
    nt = m.node_tree
    b = _bsdf(m)
    src = b.inputs['Base Color']
    link = src.links[0].from_socket if src.links else None
    rgb = nt.nodes.new('ShaderNodeRGB')
    rgb.outputs[0].default_value = src.default_value
    base = link or rgb.outputs[0]
    n = nt.nodes.new('ShaderNodeTexNoise')
    n.inputs['Scale'].default_value = 3.0
    n.inputs['Detail'].default_value = 6
    nt.links.new(_coord(nt), n.inputs['Vector'])
    br = nt.nodes.new('ShaderNodeMapRange')
    br.inputs['To Min'].default_value = 0.9
    br.inputs['To Max'].default_value = 1.06
    nt.links.new(n.outputs['Fac'], br.inputs['Value'])
    ao = nt.nodes.new('ShaderNodeAmbientOcclusion')
    ao.inputs['Distance'].default_value = 0.04
    ao.samples = 8
    dr = nt.nodes.new('ShaderNodeMapRange')
    dr.inputs['To Min'].default_value = 1.0 - amount
    dr.inputs['To Max'].default_value = 1.0
    nt.links.new(ao.outputs['AO'], dr.inputs['Value'])
    m1 = nt.nodes.new('ShaderNodeMix')
    m1.data_type = 'RGBA'
    m1.blend_type = 'MULTIPLY'
    m1.inputs['Factor'].default_value = 1.0
    nt.links.new(base, m1.inputs[6])
    nt.links.new(br.outputs['Result'], m1.inputs[7])
    m2 = nt.nodes.new('ShaderNodeMix')
    m2.data_type = 'RGBA'
    m2.blend_type = 'MULTIPLY'
    m2.inputs['Factor'].default_value = 1.0
    nt.links.new(m1.outputs[2], m2.inputs[6])
    nt.links.new(dr.outputs['Result'], m2.inputs[7])
    nt.links.new(m2.outputs[2], src)
    rn = nt.nodes.new('ShaderNodeMapRange')
    r0 = b.inputs['Roughness'].default_value
    rn.inputs['To Min'].default_value = max(0.05, r0 - 0.15)
    rn.inputs['To Max'].default_value = min(1.0, r0 + 0.1)
    n2 = nt.nodes.new('ShaderNodeTexNoise')
    n2.inputs['Scale'].default_value = 25
    nt.links.new(_coord(nt), n2.inputs['Vector'])
    nt.links.new(n2.outputs['Fac'], rn.inputs['Value'])
    nt.links.new(rn.outputs['Result'], b.inputs['Roughness'])


def scuff(m, amount):
    """MAKE IT REAL for leather: edges and raised places rubbed pale, flat places stained darker."""
    nt = m.node_tree
    b = _bsdf(m)
    src = b.inputs['Base Color']
    base = src.links[0].from_socket
    g = nt.nodes.new('ShaderNodeNewGeometry')
    pr = nt.nodes.new('ShaderNodeMapRange')
    pr.inputs['From Min'].default_value = 0.5
    pr.inputs['From Max'].default_value = 0.56
    nt.links.new(g.outputs['Pointiness'], pr.inputs['Value'])
    n = nt.nodes.new('ShaderNodeTexNoise')
    n.inputs['Scale'].default_value = 14
    n.inputs['Detail'].default_value = 10
    nt.links.new(_coord(nt), n.inputs['Vector'])
    st = nt.nodes.new('ShaderNodeMapRange')
    st.inputs['From Min'].default_value = 0.55
    st.inputs['From Max'].default_value = 0.7
    nt.links.new(n.outputs['Fac'], st.inputs['Value'])
    mx = nt.nodes.new('ShaderNodeMix')
    mx.data_type = 'RGBA'
    mx.blend_type = 'SCREEN'
    nt.links.new(pr.outputs['Result'], mx.inputs['Factor'])
    mx.inputs[7].default_value = (0.75 * amount, 0.55 * amount, 0.35 * amount, 1)
    nt.links.new(base, mx.inputs[6])
    my = nt.nodes.new('ShaderNodeMix')
    my.data_type = 'RGBA'
    my.blend_type = 'MULTIPLY'
    nt.links.new(st.outputs['Result'], my.inputs['Factor'])
    my.inputs[7].default_value = (0.55, 0.45, 0.4, 1)
    nt.links.new(mx.outputs[2], my.inputs[6])
    nt.links.new(my.outputs[2], src)


class Rig:
    def __init__(self, spec):
        self.spec = spec
        self.sc = bpy.context.scene
        self.mats = {}
        for k, d in spec.get('materials', {}).items():
            self.mats[k] = material(k, d)
        self.profile = None
        self.fused = []
        self.paths = {}

    def mat(self, name):
        if name not in self.mats:
            self.mats[name] = material(name, {'color': (0.6, 0.6, 0.6)})
        return self.mats[name]

    def _obj(self, name, me, mat):
        o = bpy.data.objects.new(name, me)
        self.sc.collection.objects.link(o)
        if mat:
            o.data.materials.append(self.mat(mat))
        for p in getattr(me, 'polygons', []):
            p.use_smooth = True
        return o

    def _mod(self, o, kind, **kw):
        m = o.modifiers.new(kind.lower(), kind)
        for k, v in kw.items():
            setattr(m, k, v)
        return m

    def loft(self, name, rings, mat, n=32, sub=2, caps=(True, True), level=False):
        """rings: [(centre, rx, ry)] along a path; each ring lies across the path (rx across, ry front to back)."""
        bm = bmesh.new()
        R = []
        pts = [Vector(r[0]) for r in rings]
        for i, r in enumerate(rings):
            c, rx, ry = Vector(r[0]), r[1], r[2]
            t = pts[min(i + 1, len(pts) - 1)] - pts[max(i - 1, 0)]
            t = t.normalized() if t.length > 1e-9 else Vector((0, 0, 1))
            ref = Vector((0, -1, 0)) if abs(t.y) < 0.9 else Vector((0, 0, 1))
            u = ref.cross(t).normalized()
            v = t.cross(u).normalized()
            if level:
                u, v = (
                    Vector((1, 0, 0)),
                    Vector((0, -1, 0)),
                )
            R.append(
                [
                    bm.verts.new(
                        c + u * (rx * math.cos(2 * math.pi * k / n)) + v * (ry * math.sin(2 * math.pi * k / n))
                    )
                    for k in range(n)
                ]
            )
        for i in range(len(R) - 1):
            for k in range(n):
                bm.faces.new((R[i][k], R[i][(k + 1) % n], R[i + 1][(k + 1) % n], R[i + 1][k]))
        if caps[0]:
            bm.faces.new(R[0][::-1])
        if caps[1]:
            bm.faces.new(R[-1])
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        me = bpy.data.meshes.new(name)
        bm.to_mesh(me)
        bm.free()
        o = self._obj(name, me, mat)
        if sub:
            self._mod(o, 'SUBSURF', levels=sub, render_levels=sub)
        return o

    def ball(self, name, r, at, mat, scale=(1, 1, 1), rot=(0, 0, 0), seg=32, cut_below=None):
        bpy.ops.mesh.primitive_uv_sphere_add(radius=r, location=at, segments=seg, ring_count=seg // 2, rotation=rot)
        o = bpy.context.object
        o.name = name
        o.scale = scale
        bpy.ops.object.shade_smooth()
        if cut_below is not None:
            bm = bmesh.new()
            bm.from_mesh(o.data)
            bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.co.z < cut_below], context='VERTS')
            bm.to_mesh(o.data)
            bm.free()
        o.data.materials.append(self.mat(mat))
        return o

    def tube(self, name, pts, r, mat, res=12):
        cu = bpy.data.curves.new(name, 'CURVE')
        cu.dimensions = '3D'
        cu.bevel_depth = r
        cu.bevel_resolution = 4
        cu.resolution_u = res
        cu.use_fill_caps = True
        sp = cu.splines.new('BEZIER')
        sp.bezier_points.add(len(pts) - 1)
        for bp, p in zip(sp.bezier_points, pts):
            bp.co = p
            bp.handle_left_type = bp.handle_right_type = 'AUTO'
        o = bpy.data.objects.new(name, cu)
        self.sc.collection.objects.link(o)
        o.data.materials.append(self.mat(mat))
        return o

    def torus(self, name, R, r, at, mat, rot=(0, 0, 0), scale=(1, 1, 1)):
        bpy.ops.mesh.primitive_torus_add(
            major_radius=R, minor_radius=r, location=at, rotation=rot, major_segments=48, minor_segments=12
        )
        o = bpy.context.object
        o.name = name
        o.scale = scale
        o.data.materials.append(self.mat(mat))
        bpy.ops.object.shade_smooth()
        return o

    def cylinder(self, name, r, h, at, mat, rot=(0, 0, 0), r2=None):
        bpy.ops.mesh.primitive_cone_add(
            radius1=r, radius2=r if r2 is None else r2, depth=h, location=at, rotation=rot, vertices=20
        )
        o = bpy.context.object
        o.name = name
        o.data.materials.append(self.mat(mat))
        bpy.ops.object.shade_smooth()
        return o

    def box(self, name, size, at, mat, rot=(0, 0, 0), bevel=0.003):
        bpy.ops.mesh.primitive_cube_add(size=1, location=at, rotation=rot)
        o = bpy.context.object
        o.name = name
        o.scale = size
        o.data.materials.append(self.mat(mat))
        if bevel:
            self._mod(o, 'BEVEL', width=bevel, segments=2)
        return o

    def body(self, d):
        self.profile = [tuple(p) for p in d['profile']]
        o = self.loft(
            d.get('name', 'body'),
            [((0, cy, z), rx, ry) for z, cy, rx, ry in self.profile],
            d['mat'],
            n=d.get('n', 40),
            level=d.get('level', False),
        )
        if d.get('sculpt'):
            bpy.context.view_layer.objects.active = o
            for m in list(o.modifiers):
                bpy.ops.object.modifier_apply(modifier=m.name)
            me = o.data
            me.update()
            ks = []
            for k in d['sculpt']:
                ks.append((Vector(k['at']), k['r'], k['amount'], Vector(k.get('scale', (1, 1, 1)))))
                if k.get('sym'):
                    ks.append(
                        (
                            Vector((-k['at'][0], k['at'][1], k['at'][2])),
                            k['r'],
                            k['amount'],
                            Vector(k.get('scale', (1, 1, 1))),
                        )
                    )
            moves = []
            for v in me.vertices:
                dv = 0.0
                for c, r, a, sc in ks:
                    q = v.co - c
                    q = Vector((q.x / sc.x, q.y / sc.y, q.z / sc.z))
                    dv += a * math.exp(-((q.length / r) ** 2))
                moves.append(v.normal * dv)
            for v, mv in zip(me.vertices, moves):
                v.co += mv
            self._mod(o, 'SUBSURF', levels=1, render_levels=1)
        return o

    def at_z(self, z):
        P = self.profile
        if z <= P[0][0]:
            return P[0][1:]
        for (z0, *a), (z1, *b) in zip(P, P[1:]):
            if z0 <= z <= z1:
                t = (z - z0) / (z1 - z0)
                return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))
        return P[-1][1:]

    def front(self, x, z):
        cy, rx, ry = self.at_z(z)
        q = min(abs(x) / rx, 0.985) if rx > 0 else 0
        return cy - ry * math.sqrt(1 - q * q) * 0.97

    def part(self, d, s=1):
        k = d['kind']
        X = lambda p: (p[0] * s, p[1], p[2])
        nm = d.get('name', k)
        if k == 'loft':
            return self.loft(
                nm,
                [(X(r[0]), r[1], r[2]) for r in d['rings']],
                d['mat'],
                n=d.get('n', 24),
                sub=d.get('sub', 2),
                caps=tuple(d.get('caps', (True, True))),
            )
        if k == 'ball':
            rot = d.get('rot', (0, 0, 0))
            rot = (rot[0], rot[1] * s, rot[2] * s)
            return self.ball(
                nm,
                d['r'],
                X(d['at']),
                d['mat'],
                tuple(d.get('scale', (1, 1, 1))),
                rot,
                d.get('seg', 32),
                d.get('cut_below'),
            )
        if k == 'tube':
            return self.tube(nm, [X(p) for p in d['pts']], d['r'], d['mat'])
        if k == 'torus':
            rot = d.get('rot', (0, 0, 0))
            return self.torus(
                nm,
                d['R'],
                d['r'],
                X(d['at']),
                d['mat'],
                (rot[0], rot[1] * s, rot[2] * s),
                tuple(d.get('scale', (1, 1, 1))),
            )
        if k == 'cylinder':
            rot = d.get('rot', (0, 0, 0))
            return self.cylinder(
                nm, d['r'], d['h'], X(d['at']), d['mat'], (rot[0], rot[1] * s, rot[2] * s), d.get('r2')
            )
        if k == 'box':
            rot = d.get('rot', (0, 0, 0))
            return self.box(
                nm, d['size'], X(d['at']), d['mat'], (rot[0], rot[1] * s, rot[2] * s), d.get('bevel', 0.003)
            )
        if k == 'beak':
            rg = [(r[0], r[1], r[2], r[3] if len(r) > 3 else 0.0) for r in d['rings']]
            o = self.loft(nm, [((0, -dd, dz), rx, ry) for dd, rx, ry, dz in rg], d['mat'], n=24)
            o.location = X(d['at'])
            o.rotation_euler = (d.get('tilt', 0), 0, d.get('turn', 0) * s)
            if d.get('lower'):
                L = d['lower']
                lo = self.loft(
                    nm + '-low',
                    [((0, -dd, dz * 0.4), rx * L.get('w', 0.9), ry * L.get('h', 0.7)) for dd, rx, ry, dz in rg[:-1]],
                    L.get('mat', d['mat']),
                    n=24,
                )
                lo.location = X(L['at'])
                lo.rotation_euler = (L.get('tilt', 0), 0, 0)
            return o
        if k == 'bill':
            L = d['len']
            W = d['w']
            H = d['h']
            Wt = d.get('tipw', W * 0.7)
            pw = 2.0 / d.get('flat', 2.6)
            hook = d.get('hook', 0.006)
            dip = d.get('dip', 0.0)
            inn = d.get('into', 0.02)
            N = 22

            def station(u, lower=False):
                w = W + (Wt - W) * u
                if u > 0.82:
                    w *= math.sqrt(max(0.0, 1 - ((u - 0.82) / 0.18) ** 2)) * 0.9 + 0.1
                h = H * (1 - 0.62 * u) * (d.get('lower', 0.45) if lower else 1)
                if u > 0.86:
                    h *= math.sqrt(max(0.0, 1 - ((u - 0.86) / 0.14) ** 2)) * 0.8 + 0.2
                edge = -hook * max(0.0, (u - 0.8) / 0.2) ** 2 - (0.15 * H * u * (1 - u) * 0.6 if not lower else 0.0)
                y = inn - u * (L + inn)
                ring = []
                for i in range(N):
                    a = math.pi * i / (N - 1)
                    ca, sa = math.cos(a), math.sin(a)
                    z = h * (abs(sa) ** pw) - (dip * math.sin(math.pi * u) if not lower else 0.0) * sa
                    ring.append(Vector((w * ca, y, edge + (-z if lower else z))))
                for i in range(1, 6):
                    x = w * (1 - 2 * i / 6)
                    ring.append(Vector((-x, y, edge + (0.002 if lower else -0.002))))
                return ring

            def mandible(name, lower, umax):
                bm = bmesh.new()
                R = []
                for j in range(25):
                    u = umax * j / 24
                    R.append([bm.verts.new(v) for v in station(u, lower)])
                n = len(R[0])
                for j in range(24):
                    for i in range(n):
                        bm.faces.new((R[j][i], R[j][(i + 1) % n], R[j + 1][(i + 1) % n], R[j + 1][i]))
                bm.faces.new(R[0][::-1])
                bm.faces.new(R[-1])
                bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
                me = bpy.data.meshes.new(name)
                bm.to_mesh(me)
                bm.free()
                o = self._obj(name, me, d['mat'])
                self._mod(o, 'SUBSURF', levels=2, render_levels=2)
                for pl in o.data.polygons:
                    pl.use_smooth = True
                o.location = X(d['at'])
                o.rotation_euler = (d.get('tilt', 0), 0, d.get('turn', 0) * s)
                return o

            up = mandible(nm, False, 1.0)
            lo = mandible(nm + '-low', True, 0.94)
            lo.location = Vector(X(d['at'])) + Vector((0, 0, -d.get('gap', 0.001)))
            if d.get('lowerMat'):
                lo.data.materials[0] = self.mat(d['lowerMat'])
            Mx = Matrix.Translation(Vector(X(d['at']))) @ Matrix.Rotation(d.get('tilt', 0), 4, 'X')
            if d.get('nail'):
                u = 0.93
                w = (W + (Wt - W) * u) * 0.55
                y = inn - u * (L + inn)
                o = self.ball('nail', 1.0, (0, 0, 0), d['nail'], (w, L * 0.075, H * 0.12))
                o.matrix_world = (
                    Mx
                    @ Matrix.Translation((0, y, H * (1 - 0.62 * u) * 0.35 - hook * 0.7))
                    @ Matrix.Rotation(-0.25, 4, 'X')
                    @ Matrix.Diagonal((w, L * 0.075, H * 0.12, 1))
                )
            if d.get('nostril'):
                u = d.get('nostrilAt', 0.33)
                w = W + (Wt - W) * u
                y = inn - u * (L + inn)
                h = H * (1 - 0.62 * u)
                for sx in (-1, 1):
                    o = self.ball('nostril', 1.0, (0, 0, 0), d['nostril'], seg=16)
                    o.matrix_world = (
                        Mx
                        @ Matrix.Translation((sx * w * 0.42, y, h * 0.82))
                        @ Matrix.Rotation(sx * 0.5, 4, 'Y')
                        @ Matrix.Diagonal((0.0025, L * 0.07, 0.0016, 1))
                    )
            return up
        if k == 'eyes':
            ex = d['x'] * s
            ez = d['z']
            ey = self.front(d['x'], ez) + d.get('sink', 0.022)
            r = d['r']
            ir = d.get('iris', r * 0.58)
            look = d.get('look', -0.006)
            aim = d.get('aim', 0.0) * s
            sq = d.get('squash', 1.0)
            c = Vector((ex, ey, ez))
            Rz = Matrix.Rotation(aim, 3, 'Z')
            f = Rz @ Vector((0, -1, 0))
            side = Rz @ Vector((s, 0, 0))
            up = Vector((0, 0, 1))
            back = side if side.y > 0 or (abs(side.y) < 1e-6 and side.x * s > 0) else -side
            at = lambda fw, sd=0.0, hz=0.0: tuple(c + f * fw + side * sd + up * hz)
            self.ball('eye', r, tuple(c), d.get('white', 'eyewhite'), (1, 1, sq), (0, 0, aim))
            self.ball('iris', ir, at(r * 0.72, look, -0.003), d.get('irisMat', 'iris'), (1, 0.42, sq), (0, 0, aim))
            self.ball(
                'pupil', ir * 0.52, at(r * 0.93, look, -0.003), d.get('pupilMat', 'pupil'), (1, 0.35, sq), (0, 0, aim)
            )
            self.ball('glint', r * 0.11, at(r, 0, r * 0.17 * sq), d.get('white', 'eyewhite'), (1, 0.5, 1), (0, 0, aim))
            lid = d.get('lid')
            if lid is not None:
                self.ball(
                    'lid',
                    r * d.get('lidR', 1.08),
                    tuple(c),
                    d.get('lidMat', d.get('skin', 'skin')),
                    (1, 1, sq),
                    (lid, 0, aim),
                    cut_below=0.002,
                )
            edge = lambda u: (
                c
                + f * (r * 1.08 * math.cos(u * 1.35) * 1.0)
                + side * (r * 1.1 * math.sin(u * 1.35))
                + up * (-r * 1.08 * math.sin(lid or 0) * sq * math.cos(u * 1.35) + r * 0.08)
            )
            if d.get('liner'):
                L = d['liner']
                pts = [tuple(edge(u)) for u in (-1, -0.5, 0, 0.5, 1)]
                tip = Vector(pts[-1] if back.dot(Vector(pts[-1]) - c) > 0 else pts[0])
                wing = tip + back * L.get('wing', 0.012) + up * L.get('lift', 0.006)
                if back.dot(Vector(pts[-1]) - c) <= 0:
                    pts = pts[::-1]
                self.tube('liner', pts + [tuple(wing)], L.get('r', 0.0016), L.get('mat', 'pupil'))
            if d.get('lashes'):
                L = d['lashes']
                nl = L.get('n', 7)
                ln = L.get('len', 0.012)
                for i in range(nl):
                    u = -0.2 + 1.2 * i / max(nl - 1, 1)
                    u = u if back.dot(edge(1) - c) > 0 else -u
                    p0 = edge(u)
                    out = (p0 - c).normalized()
                    w = 0.4 + 0.6 * (abs(u) if back.dot(p0 - c) > 0 else 0.2)
                    tip = p0 + (out * 0.5 + up * 0.6 + back * 0.5 * w).normalized() * ln * w
                    self.tube(
                        'lash',
                        [tuple(p0), tuple((p0 + tip) / 2 + up * ln * 0.15), tuple(tip)],
                        L.get('r', 0.0009),
                        L.get('mat', 'pupil'),
                    )
            if d.get('brow'):
                bw = d['brow']
                self.tube(
                    'brow',
                    [
                        at(r * 0.55, -r * 0.85, r * 1.25 * sq),
                        at(r * 0.83, 0.002, r * 1.7 * sq + bw.get('raise', 0)),
                        at(r * 0.33, r, r * 1.4 * sq),
                    ],
                    bw.get('r', 0.007),
                    bw['mat'],
                )
            return None
        if k == 'glasses':
            ex = d['x'] * s
            ey = self.front(d['x'], d['z']) - d.get('out', 0.032)
            self.torus('rim', d['r'], d.get('wire', 0.0024), (ex, ey, d['z']), d['mat'], (math.pi / 2 - 0.1, 0, 0))
            z = d['z']
            cy, hx, hy = self.at_z(z)
            gap = d.get('gap', 0.004)
            self.tube(
                'arm',
                [
                    (ex + d['r'] * s, ey + 0.002, z),
                    ((hx + gap) * s, cy - hy * 0.45, z + 0.004),
                    ((hx + gap * 0.7) * s, cy + hy * 0.2, z + 0.002),
                    ((hx * 0.9) * s, cy + hy * 0.6, z - 0.012),
                ],
                0.0018,
                d['mat'],
            )
            if s == 1:
                xb = d['x'] - d['r']
                self.tube(
                    'bridge',
                    [
                        (xb, self.front(xb, d['z']) - d.get('out', 0.032) + 0.01, d['z'] + 0.003),
                        (0, self.front(0, d['z']) - d.get('out', 0.032) - 0.008, d['z'] + 0.012),
                        (-xb, self.front(xb, d['z']) - d.get('out', 0.032) + 0.01, d['z'] + 0.003),
                    ],
                    0.0022,
                    d['mat'],
                )
            return None
        if k == 'shell':
            z0, z1 = d['z']
            rings = [
                ((0, cy, z), rx + d.get('grow', 0.012), ry + d.get('grow', 0.012))
                for z, cy, rx, ry in self.profile
                if z0 <= z <= z1
            ]
            if d.get('to'):
                rings.append((tuple(d['to'][0]), d['to'][1], d['to'][2]))
            if d.get('from'):
                rings.insert(0, (tuple(d['from'][0]), d['from'][1], d['from'][2]))
            o = self.loft(
                nm, rings, d['mat'], n=40, caps=(False, False), level=self.spec.get('body', {}).get('level', False)
            )
            if d.get('open'):
                O = d['open']
                bm = bmesh.new()
                bm.from_mesh(o.data)
                kill = []
                for f in bm.faces:
                    c = f.calc_center_median()
                    if c.z < O['z']:
                        cy = self.at_z(min(max(c.z, self.profile[0][0]), self.profile[-1][0]))[0]
                        a = abs(math.atan2(c.x, -(c.y - cy)))
                        g = O.get('gap', 0.5) + O.get('flare', 0.0) * (O['z'] - c.z)
                        if a < g / 2:
                            kill.append(f)
                bmesh.ops.delete(bm, geom=kill, context='FACES')
                bm.to_mesh(o.data)
                bm.free()
            self._mod(o, 'SOLIDIFY', thickness=d.get('thick', 0.006))
            return o
        if k in ('sheet', 'patch'):
            zs = d['z']
            ws = d['w']
            hang = d.get('hang', -1)
            out = d.get('out', 0.022)
            cx = d.get('x', 0.0) * s

            def width(z):
                for (za, wa), (zb, wb) in zip(ws, ws[1:]):
                    if min(za, zb) <= z <= max(za, zb):
                        t = (z - za) / ((zb - za) or 1)
                        return wa + (wb - wa) * t
                return ws[0][1] if z > ws[0][0] else ws[-1][1]

            bm = bmesh.new()
            nx, nz = d.get('nx', 16), d.get('nz', 32)
            grid = []
            for j in range(nz + 1):
                z = zs[0] + (zs[1] - zs[0]) * j / nz
                wz = width(z)
                row = []
                for i in range(nx + 1):
                    x = cx + (i / nx - 0.5) * wz
                    y = self.front(x, max(z, hang)) - out - (0.0 if z >= hang else (hang - z) * d.get('flare', 0.06))
                    row.append(bm.verts.new((x, y, z)))
                grid.append(row)
            for j in range(nz):
                for i in range(nx):
                    bm.faces.new((grid[j][i], grid[j][i + 1], grid[j + 1][i + 1], grid[j + 1][i]))
            me = bpy.data.meshes.new(nm)
            bm.to_mesh(me)
            bm.free()
            o = self._obj(nm, me, d['mat'])
            self._mod(o, 'SOLIDIFY', thickness=d.get('thick', 0.007), offset=1)
            self._mod(o, 'SUBSURF', levels=1, render_levels=1)
            return o
        if k == 'hat':
            at = Vector(X(d['at']))
            r, h, bw = d['r'], d['h'], d.get('brim', 0.05)
            st = d.get('style', 'top')
            ry = d.get('ry', r)
            rot = Matrix.Rotation(d.get('tilt', 0), 3, 'X') @ Matrix.Rotation(d.get('roll', 0) * s, 3, 'Y')
            nseg, nr = 64, 8
            bm = bmesh.new()
            rings = []
            for j in range(nr + 1):
                t = j / nr
                row = []
                for i in range(nseg):
                    a = 2 * math.pi * i / nseg
                    if st == 'tricorn':
                        k3 = 0.5 + 0.5 * math.cos(3 * (a + math.pi / 2))
                        out = bw * (0.75 + 0.45 * k3)
                        rr = r + out * t
                        z = d.get('up', 0.06) * (t**1.3) * (1 - 0.65 * k3)
                    else:
                        rr = r + bw * t
                        z = d.get('curl', 0.012) * (t**2) * abs(math.cos(a))
                    row.append(bm.verts.new(tuple(at + rot @ Vector((math.cos(a) * rr, math.sin(a) * rr * ry / r, z)))))
                rings.append(row)
            for j in range(nr):
                for i in range(nseg):
                    bm.faces.new((rings[j][i], rings[j][(i + 1) % nseg], rings[j + 1][(i + 1) % nseg], rings[j + 1][i]))
            me = bpy.data.meshes.new(nm + '-brim')
            bm.to_mesh(me)
            bm.free()
            o = self._obj(nm + '-brim', me, d['mat'])
            self._mod(o, 'SOLIDIFY', thickness=d.get('thick', 0.004))
            self._mod(o, 'SUBSURF', levels=1, render_levels=1)
            ctop = r * d.get('taper', 1.0)
            cr = [
                ((0, 0, -0.01), r, ry),
                ((0, 0, h * 0.5), (r + ctop) / 2, (ry + ctop * ry / r) / 2),
                ((0, 0, h), ctop, ctop * ry / r),
            ]
            co = self.loft(nm + '-crown', cr, d['mat'], n=40, sub=1, caps=(False, True))
            co.location = at
            co.rotation_euler = rot.to_euler()
            if d.get('band'):
                bo = self.loft(
                    nm + '-band',
                    [((0, 0, 0.002), r + 0.002, ry + 0.002), ((0, 0, d.get('bandH', 0.025)), r + 0.002, ry + 0.002)],
                    d['band'],
                    n=40,
                    sub=1,
                    caps=(False, False),
                )
                bo.location = at
                bo.rotation_euler = rot.to_euler()
            return None
        if k == 'ear':
            at = Vector(X(d['at']))
            up = Vector((d['dir'][0] * s, d['dir'][1], d['dir'][2])).normalized()
            fc = d.get('face', (0, -1, 0))
            fw = Vector((fc[0] * s, fc[1], fc[2]))
            side = up.cross(fw).normalized()
            fw = side.cross(up).normalized()
            h, w, cup = d['h'], d['w'], d.get('cup', 0.35)
            nu, nv = 18, 24
            bm = bmesh.new()
            grid = []
            for j in range(nv + 1):
                v = j / nv
                wv = w * min(1.0, 0.55 + v * 3) * (1 - v) ** d.get('taper', 0.85)
                row = []
                for i in range(nu + 1):
                    u = -1 + 2 * i / nu
                    row.append(
                        bm.verts.new(
                            tuple(at + up * (h * v) + side * (u * wv / 2) - fw * (cup * wv * 0.5 * (1 - u * u)))
                        )
                    )
                grid.append(row)
            for j in range(nv):
                for i in range(nu):
                    bm.faces.new((grid[j][i], grid[j][i + 1], grid[j + 1][i + 1], grid[j + 1][i]))
            me = bpy.data.meshes.new(nm)
            bm.to_mesh(me)
            bm.free()
            o = self._obj(nm, me, d.get('inner', d['mat']))
            o.data.materials.append(self.mat(d['mat']))
            for pl in o.data.polygons:
                pl.material_index = 0
            sl = self._mod(
                o, 'SOLIDIFY', thickness=d.get('thick', 0.008), offset=-1, material_offset=1, material_offset_rim=1
            )
            self._mod(o, 'SUBSURF', levels=2, render_levels=2)
            for t in range(d.get('tufts', 0)):
                u = (t / max(d['tufts'] - 1, 1) - 0.5) * 0.7
                b0 = at + up * (h * 0.08) + side * (u * w * 0.45) - fw * (cup * w * 0.3)
                tip = b0 + up * (h * (0.38 - abs(u) * 0.2)) + fw * (h * 0.06) - side * (u * w * 0.2)
                self.loft(
                    nm + '-tuft',
                    [
                        (tuple(b0), w * 0.07, w * 0.03),
                        (tuple(b0.lerp(tip, 0.55)), w * 0.05, w * 0.02),
                        (tuple(tip), 0.0008, 0.0008),
                    ],
                    d.get('tuftMat', d.get('inner', d['mat'])),
                    n=10,
                    sub=1,
                )
            return None
        if k == 'arm':
            P = [Vector((p[0] * s, p[1], p[2])) for p in d['pts']]
            R = [p[3] for p in d['pts']]
            V, RR = [], []
            for i in range(len(P) - 1):
                for q in range(6):
                    V.append(P[i].lerp(P[i + 1], q / 6))
                    RR.append(R[i] + (R[i + 1] - R[i]) * q / 6)
            V.append(P[-1])
            RR.append(R[-1])
            me = bpy.data.meshes.new(nm)
            me.from_pydata([tuple(v) for v in V], [(i, i + 1) for i in range(len(V) - 1)], [])
            o = self._obj(nm, me, d.get('mat', self.spec['body']['mat']))
            o.modifiers.new('skin', 'SKIN')
            for i, r in enumerate(RR):
                o.data.skin_vertices[0].data[i].radius = (r, r * d.get('flat', 1.0))
            o.data.skin_vertices[0].data[0].use_root = True
            self._mod(o, 'SUBSURF', levels=2, render_levels=2)
            self.paths[d.get('name', 'arm') + ('' if s == 1 else '@m')] = (P, R)
            self.fused.append((o, P, R, d.get('glove')))
            return None
        if k == 'limb':
            P = [Vector(p[:3]) for p in d['pts']]
            P = [Vector((p.x * s, p.y, p.z)) for p in P]
            R = [p[3] for p in d['pts']]
            a = 0
            for seg in d['segs']:
                b = seg['to']
                rings = [(P[i], R[i], R[i] * seg.get('flat', 1.0)) for i in range(a, b + 1)]
                self.loft(
                    seg.get('name', f'{nm}-{d["segs"].index(seg)}'),
                    rings,
                    seg['mat'],
                    n=24,
                    caps=(a == 0 or not seg.get('open'), True),
                )
                if seg.get('cuff'):
                    tg = (P[b] - P[max(b - 1, 0)]).normalized()
                    self.torus('cuff', R[b] * 1.0, seg['cuff'], P[b], seg['mat'], tg.to_track_quat('Z', 'Y').to_euler())
                a = b
            return None
        if k == 'webfoot':
            at = Vector(X(d['at']))
            turn = d.get('turn', 0) * s
            sc = d.get('scale', 1.0)
            M = Matrix.Rotation(turn, 3, 'Z')
            Lm, nu, nv = 0.17, 24, 16
            bm = bmesh.new()
            grid = []
            for j in range(nv + 1):
                v = j / nv
                w = 0.03 + 0.062 * v**0.6
                row = []
                for i in range(nu + 1):
                    u = i / nu * 2 - 1
                    L = Lm * (0.83 + 0.17 * math.cos(2 * math.pi * u))
                    ridge = sum(math.exp(-(((u - t) / 0.13) ** 2)) for t in (-1, 0, 1))
                    zt = 0.004 + 0.016 * (1 - v) ** 1.5 + 0.011 * ridge * (1 - 0.5 * v)
                    p = Vector((u * w, -v * L, zt)) * sc
                    p.rotate(M)
                    row.append(bm.verts.new(at + p))
                grid.append(row)
            for j in range(nv):
                for i in range(nu):
                    bm.faces.new((grid[j][i], grid[j][i + 1], grid[j + 1][i + 1], grid[j + 1][i]))
            me = bpy.data.meshes.new('foot')
            bm.to_mesh(me)
            bm.free()
            o = self._obj('foot', me, d['mat'])
            self._mod(o, 'SOLIDIFY', thickness=0.008 * sc, offset=1)
            self._mod(o, 'SUBSURF', levels=1, render_levels=2)
            for t in (-1, 0, 1):
                w = 0.09
                tip = Vector((t * w, -Lm, 0.006)) * sc
                tip.rotate(M)
                dirn = Vector((t * 0.25, -1, -0.2)).normalized()
                dirn.rotate(M)
                self.loft(
                    'claw',
                    [
                        (at + tip, 0.006 * sc, 0.004 * sc),
                        (at + tip + dirn * 0.012 * sc, 0.003 * sc, 0.002 * sc),
                        (at + tip + dirn * 0.018 * sc, 0.0006, 0.0006),
                    ],
                    d.get('claw', d['mat']),
                    n=10,
                )
            return None
        if k == 'hand':
            at = Vector(X(d['at']))
            fw = Vector((d['dir'][0] * s, d['dir'][1], d['dir'][2])).normalized()
            pn = Vector((d['palm'][0] * s, d['palm'][1], d['palm'][2]))
            side = fw.cross(pn).normalized()
            pn = side.cross(fw).normalized()
            if s < 0:
                side = -side
            sz = d.get('size', 1.0)
            curl = d.get('curl', 0.3)
            curls = curl if isinstance(curl, list) else [curl] * 5
            V, RR, E = [], [], []

            def node(p, r):
                V.append(p.copy())
                RR.append(r)
                return len(V) - 1

            w = node(at - fw * 0.012 * sz, 0.016 * sz)
            fingers = []
            for i, (off, ln) in enumerate(((-0.024, 0.08), (-0.008, 0.088), (0.008, 0.082), (0.023, 0.066))):
                m = node(at + fw * 0.03 * sz + side * off * 0.62 * sz, 0.013 * sz)
                E.append((w, m))
                m2 = node(at + fw * 0.056 * sz + side * off * 0.85 * sz, 0.0105 * sz)
                E.append((m, m2))
                k0 = node(at + fw * 0.078 * sz + side * off * sz, 0.0088 * sz)
                E.append((m2, k0))
                c = curls[i + 1]
                dirv = fw.copy()
                prev = k0
                pts = [V[k0]]
                for j, bone in enumerate((ln * 0.45 * sz, ln * 0.32 * sz, ln * 0.23 * sz)):
                    ax = dirv.cross(pn)
                    if ax.length > 1e-6:
                        dirv = (Matrix.Rotation(c * 0.75, 3, ax.normalized()) @ dirv).normalized()
                    nxt = node(V[prev] + dirv * bone, (0.0074 - 0.0011 * j) * sz)
                    E.append((prev, nxt))
                    prev = nxt
                    pts.append(V[nxt])
                fingers.append(pts)
            index = fingers[0]
            c = curls[0]
            t0 = node(at + fw * 0.012 * sz - side * 0.022 * sz + pn * 0.008 * sz, 0.012 * sz)
            E.append((w, t0))
            tdir = (fw * 0.6 - side * 0.55 + pn * 0.55).normalized()
            prev = t0
            pts = [V[t0]]
            for j, bone in enumerate((0.034 * sz, 0.028 * sz, 0.022 * sz)):
                tdir = (
                    (Matrix.Rotation(c * 0.6, 3, fw) @ tdir).normalized()
                    if s > 0
                    else (Matrix.Rotation(-c * 0.6, 3, fw) @ tdir).normalized()
                )
                nxt = node(V[prev] + tdir * bone, (0.0095 - 0.0013 * j) * sz)
                E.append((prev, nxt))
                prev = nxt
                pts.append(V[nxt])
            if d.get('arm'):
                key = d['arm'] + ('' if s == 1 else '@m')
                AP, AR = self.paths[key]
                ent = next(f for f in self.fused if f[1] is AP)
                g = ent[3] or {'from': len(AP) - 2}
                j0 = g['from']
                prev = None
                for i in range(j0, len(AP) - 1):
                    for q in range(6):
                        n2 = node(AP[i].lerp(AP[i + 1], q / 6), AR[i] + (AR[i + 1] - AR[i]) * q / 6)
                        if prev is not None:
                            E.append((prev, n2))
                        prev = n2
                n2 = node(AP[-1], AR[-1])
                E.append((prev, n2))
                E.append((n2, w))
                ao = ent[0]
                bm = bmesh.new()
                bm.from_mesh(ao.data)
                bm.verts.ensure_lookup_table()
                cut = [v for v in bm.verts if v.index > j0 * 6 + 1]
                bmesh.ops.delete(bm, geom=cut, context='VERTS')
                bm.to_mesh(ao.data)
                bm.free()
            me = bpy.data.meshes.new(nm)
            me.from_pydata([tuple(v) for v in V], E, [])
            o = self._obj(nm, me, d['mat'])
            o.modifiers.new('skin', 'SKIN')
            for i, r in enumerate(RR):
                o.data.skin_vertices[0].data[i].radius = (r, r)
            o.data.skin_vertices[0].data[0].use_root = True
            self._mod(o, 'SUBSURF', levels=2, render_levels=2)
            bpy.context.view_layer.objects.active = o
            for m in list(o.modifiers):
                bpy.ops.object.modifier_apply(modifier=m.name)
            rm = o.modifiers.new('one', 'REMESH')
            rm.mode = 'VOXEL'
            rm.voxel_size = 0.0016 * sz
            bpy.ops.object.modifier_apply(modifier=rm.name)
            sm = o.modifiers.new('soft', 'SMOOTH')
            sm.factor = 0.5
            sm.iterations = 6
            bpy.ops.object.modifier_apply(modifier=sm.name)
            for pl in o.data.polygons:
                pl.use_smooth = True
            if d.get('hold'):
                H = d['hold']
                grip = (pts[-1] + index[2]) / 2
                hd = Vector((H['dir'][0] * s, H['dir'][1], H['dir'][2])).normalized()
                hl = H.get('len', 0.14)
                hr = H.get('r', 0.005)
                a2, b2 = grip - hd * hl * 0.35, grip + hd * hl * 0.65
                self.loft(
                    nm + '-held',
                    [(a2, hr * 0.9, hr * 0.9), (a2 + hd * 0.004, hr, hr), (b2, hr, hr)],
                    H['mat'],
                    n=16,
                    sub=1,
                )
                if H.get('nib'):
                    nb = H['nib']
                    self.loft(
                        nm + '-nib',
                        [(b2, hr * 0.85, hr * 0.85), (b2 + hd * nb.get('len', 0.022), 0.0006, 0.0006)],
                        nb['mat'],
                        n=16,
                        sub=1,
                    )
            return None
        if k == 'beads':
            for si, z in enumerate(d['z']):
                cy, rx, ry = self.at_z(z)
                rr = d.get('r', 0.008)
                out = d.get('out', 0.004) + rr
                mats = d['mats'][si % len(d['mats'])] if isinstance(d['mats'][0], list) else d['mats']
                n = max(8, int(2 * math.pi * math.sqrt(((rx + out) ** 2 + (ry + out) ** 2) / 2) / (rr * 2.1)))
                for i in range(n):
                    a = 2 * math.pi * i / n
                    self.ball(
                        'bead',
                        rr,
                        (math.sin(a) * (rx + out), cy - math.cos(a) * (ry + out), z),
                        mats[i % len(mats)],
                        seg=12,
                    )
            if d.get('drop'):
                z = d['z'][-1]
                cy, rx, ry = self.at_z(z)
                dd = d['drop']
                self.ball(
                    'drop',
                    dd['r'],
                    (0, cy - ry - d.get('out', 0.004) - dd['r'] * 0.9, z - dd['r'] * 1.6),
                    dd['mat'],
                    (0.85, 0.85, 1.25),
                    seg=16,
                )
            return None
        if k == 'featherrow':
            P0, P1 = (Vector(X(d['from'])), Vector(X(d['to']))) if 'from' in d else (None, None)
            dv = Vector((d['dir'][0] * s, d['dir'][1], d['dir'][2])).normalized()
            along = None
            if d.get('on'):
                AP, AR = self.paths[d['on'] + ('' if s == 1 else '@m')]
                segl = [(AP[i + 1] - AP[i]).length for i in range(len(AP) - 1)]
                tot = sum(segl)
                bk = Vector(d.get('back', (0, 1, 0)))
                bk = Vector((bk.x * s, bk.y, bk.z)).normalized()

                def along(u):
                    u = max(0.0, min(1.0, u)) * tot
                    for i, sl in enumerate(segl):
                        if u <= sl or i == len(segl) - 1:
                            f = u / sl if sl else 0
                            r = AR[i] + (AR[i + 1] - AR[i]) * f
                            return AP[i].lerp(AP[i + 1], f) + bk * r * d.get('off', 0.5)
                        u -= sl

            n = d.get('n', 5)
            L0, L1 = d.get('len', (0.15, 0.22))
            W = d.get('width', 0.04)
            up = Vector(d.get('up', (0, -1, 0)))
            up = Vector((up.x * s, up.y, up.z))
            side = dv.cross(up).normalized()
            up = side.cross(dv).normalized()
            for i in range(n):
                t = i / max(n - 1, 1)
                sp0, sp1 = d.get('span', (0.0, 1.0))
                root = (along(sp0 + (sp1 - sp0) * t) if along else P0.lerp(P1, t)) + up * (d.get('stack', 0.004) * i)
                L = L0 + (L1 - L0) * t
                Rf = Matrix.Rotation((t - 0.5) * d.get('spread', 0.0) * s, 3, up)
                fdv = (Rf @ dv).normalized()
                fside = (Rf @ side).normalized()
                bm = bmesh.new()
                rows = []
                for j in range(13):
                    v = j / 12
                    if d.get('round'):
                        half = (
                            W
                            * 0.5
                            * min(1.0, (v / 0.12) ** 0.5)
                            * (math.sqrt(max(0.0, 1 - ((v - 0.5) / 0.5) ** 2)) if v > 0.5 else 1.0)
                        )
                    else:
                        half = W * 0.5 * (math.sin(math.pi * min(v * 1.15, 1.0)) ** 0.55) * (1 - 0.25 * v)
                    c = root + fdv * (L * v) + up * (d.get('curl', 0.02) * L * v * v)
                    row = []
                    for q in (-1, -0.5, 0, 0.5, 1):
                        lift = (0.0025 if q == 0 else 0.0) + 0.002 * (1 - q * q)
                        row.append(
                            bm.verts.new(c + fside * (half * q * (1 if q <= 0 else d.get('trail', 1.25))) + up * lift)
                        )
                    rows.append(row)
                uvl = bm.loops.layers.uv.new('vane')
                for j in range(12):
                    for q in range(4):
                        f = bm.faces.new((rows[j][q], rows[j][q + 1], rows[j + 1][q + 1], rows[j + 1][q]))
                        for lp, (qq, jj) in zip(f.loops, ((q, j), (q + 1, j), (q + 1, j + 1), (q, j + 1))):
                            lp[uvl].uv = (qq / 4, jj / 12)
                me = bpy.data.meshes.new(nm)
                bm.to_mesh(me)
                bm.free()
                o = self._obj(nm, me, d['mat'])
                self._mod(o, 'SOLIDIFY', thickness=d.get('thick', 0.003))
                self._mod(o, 'SUBSURF', levels=1, render_levels=2)
                for pl in o.data.polygons:
                    pl.use_smooth = True
            return None
        if k == 'cowl':
            z0 = d['z']
            x0 = d.get('x', 0.15)
            h = d.get('drop', 0.07)
            out = d.get('out', 0.012)
            sl = d.get('slack', 1.35)
            b = math.sqrt(max(0.0, (sl - 1) * (2 * x0) ** 2 * 3 / 8))
            nu, nv = 40, 10
            bm = bmesh.new()
            G = []
            for j in range(nv + 1):
                v = j / nv
                row = []
                for i in range(nu + 1):
                    u = i / nu * 2 - 1
                    x = u * x0
                    z = z0 - v * h
                    row.append(bm.verts.new((x, self.front(x, z) - out - b * (1 - u * u) * (1 - 0.5 * v), z)))
                G.append(row)
            for j in range(nv):
                for i in range(nu):
                    bm.faces.new((G[j][i], G[j][i + 1], G[j + 1][i + 1], G[j + 1][i]))
            me = bpy.data.meshes.new(nm)
            bm.to_mesh(me)
            bm.free()
            o = self._obj(nm, me, d['mat'])
            vg = o.vertex_groups.new(name='pin')
            for j in range(nv + 1):
                for i in range(nu + 1):
                    u = abs(i / nu * 2 - 1)
                    w = max(0.0, min(1.0, (u - 0.82) / 0.12))
                    if w > 0:
                        vg.add([j * (nu + 1) + i], w, 'REPLACE')
            self._mod(o, 'SOLIDIFY', thickness=d.get('thick', 0.005))
            self._mod(o, 'SUBSURF', levels=1, render_levels=1)
            return o
        if k == 'band':
            z = d['z']
            cy, rx, ry = self.at_z(z)
            out = d.get('out', 0.02)
            a0, a1 = d.get('a', (0.6, math.pi))
            pts = []
            for i in range(17):
                a = a0 + (a1 - a0) * i / 16
                pts.append(
                    (
                        math.sin(a) * (rx + out) * s,
                        cy - math.cos(a) * (ry + out),
                        z + d.get('sag', 0.0) * math.sin(math.pi * i / 16),
                    )
                )
            self.tube(nm, pts, d.get('r', 0.007), d['mat'])
            if d.get('knot') and s == 1:
                self.ball('knot', d['knot'], pts[-1], d['mat'], (1.3, 0.8, 1.0))
            return None
        if k == 'bow':
            z = d['z']
            y = self.front(0, z) - d.get('out', 0.035)
            w = d.get('w', 1.0)
            for ss in (1, -1):
                o = self.loft(
                    'bow',
                    [
                        ((0.008 * ss * w, 0, 0), 0.012 * w, 0.01),
                        ((0.035 * ss * w, 0, 0), 0.035 * w, 0.018),
                        ((0.06 * ss * w, 0, 0), 0.04 * w, 0.02),
                        ((0.07 * ss * w, 0, 0), 0.02 * w, 0.012),
                    ],
                    d['mat'],
                    n=16,
                )
                o.location = (0, y, z)
            self.ball('knot', 0.018 * w, (0, y - 0.015, z), d['mat'], (1.1, 0.7, 1.0))
            return None
        if k == 'group':
            e = bpy.data.objects.new(nm, None)
            self.sc.collection.objects.link(e)
            for c in d['parts']:
                o = self.part(c)
                if o is not None:
                    o.parent = e
            e.location = X(d['at'])
            r = d.get('rot', (0, 0, 0))
            e.rotation_euler = (r[0], r[1] * s, r[2] * s)
            return e
        raise ValueError('unknown part kind ' + k)

    def build(self):
        S = self.spec
        if 'body' in S:
            self.body(S['body'])
        for d in S.get('parts', []):
            before = set(self.sc.objects)
            self.part(d, 1)
            if d.get('sym'):
                self.part(d, -1)
            if d.get('with'):
                for o in self.sc.objects:
                    if o not in before:
                        o['with'] = d['with']
            if d.get('fuse'):
                self.fused += [(o, None, None, None) for o in self.sc.objects if o not in before and o.type == 'MESH']
        if self.fused:
            self.fuse()
        self.rest()
        if S.get('pose'):
            self.pose(S['pose'])
        if S.get('proportion'):
            self.proportion(S['proportion'])
        if S.get('bands') and not flag('--nofit'):
            self.bands(S['bands'])
        if S.get('fit') and not flag('--nofit'):
            self.fit(S['fit'])
        if S.get('real') and not flag('--toy'):
            self.real(S['real'])

    def fit(self, F):
        """HOLD IT TO THE PAINTING: the character seen from the painting's angle, its outline laid on the painting's own
        outline (the painting's clear background), and every point on the outline pushed along its normal to the painted
        edge, the push spread softly to the surface round it; `iters` passes, each measured (`fit.log` in the output).
        `src` the painting (a path from the spec's folder or the working folder), `turn` the painting's angle in degrees,
        `reach` how far in pixels an edge is looked for, `radius` metres the push spreads, `strength` 0 to 1."""
        import numpy as np
        from PIL import Image
        from mathutils.kdtree import KDTree
        from bpy_extras.object_utils import world_to_camera_view

        views = F.get('views') or [{'src': F['src'], 'turn': F.get('turn', 0)}]
        for vw in views:
            src = vw['src']
            for base in (os.path.dirname(os.path.abspath(SPEC_PATH)), os.getcwd()):
                if os.path.exists(os.path.join(base, src)):
                    src = os.path.join(base, src)
                    break
            vw['mask'] = np.asarray(Image.open(src).convert('RGBA'))[..., 3] > 128
        sc = self.sc
        res = 800
        cam = bpy.data.objects.get('fitcam') or bpy.data.objects.new('fitcam', bpy.data.cameras.new('fitcam'))
        if cam.name not in sc.collection.objects:
            sc.collection.objects.link(cam)
        old = (
            sc.camera,
            sc.render.engine,
            sc.render.resolution_x,
            sc.render.resolution_y,
            sc.render.film_transparent,
            sc.render.filepath,
        )
        old += (sc.cycles.samples, sc.cycles.use_denoising)
        sc.camera = cam
        sc.render.engine = 'CYCLES'
        sc.cycles.samples = 1
        sc.cycles.use_denoising = False
        sc.render.resolution_x = sc.render.resolution_y = res
        sc.render.film_transparent = True
        tmp = os.path.join(OUT_DIR, '_fit.png')
        logs = []
        npass = F.get('iters', 3) * len(views)
        for it in range(npass + len(views)):
            vw = views[it % len(views)]
            pm = vw['mask']
            t = math.radians(vw.get('turn', 0))
            vd = Vector((math.sin(t), -math.cos(t), 0))
            bpy.context.view_layer.update()
            meshes = [o for o in sc.objects if o.type == 'MESH' and o.visible_get() and o.name != 'fitcam']
            pts = [o.matrix_world @ Vector(c) for o in meshes for c in o.bound_box]
            lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
            hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
            ctr = (lo + hi) / 2
            h = hi.z - lo.z
            cam.data.type = 'ORTHO'
            cam.data.ortho_scale = h * 1.1
            cam.data.clip_end = 50
            cam.location = ctr + vd * 6
            cam.rotation_euler = (-vd).to_track_quat('-Z', 'Y').to_euler()
            sc.render.filepath = tmp
            bpy.ops.render.render(write_still=True)
            rm = np.asarray(Image.open(tmp).convert('RGBA'))[..., 3] > 128
            ys, xs = np.nonzero(rm)
            ry0, ry1, rx0, rx1 = ys.min(), ys.max(), xs.min(), xs.max()
            ys2, xs2 = np.nonzero(pm)
            py0, py1, px0, px1 = ys2.min(), ys2.max(), xs2.min(), xs2.max()
            k = (ry1 - ry0) / max(1, (py1 - py0))
            pcx = (px0 + px1) / 2
            rcx = (rx0 + rx1) / 2
            yy, xx = np.mgrid[0:res, 0:res]
            sy = np.clip(((yy - ry0) / k + py0).astype(int), 0, pm.shape[0] - 1)
            sx = np.clip(((xx - rcx) / k + pcx).astype(int), 0, pm.shape[1] - 1)
            inside_rows = (yy >= ry0 - 2) & (yy <= ry1 + 2)
            P = pm[sy, sx] & inside_rows & ((xx - rcx) / k + pcx >= 0) & ((xx - rcx) / k + pcx < pm.shape[1])
            iou = (P & rm).sum() / max(1, (P | rm).sum())
            logs.append('pass %d, view %s: outline overlap %.3f' % (it, vw.get('turn', 0), iou))
            if it >= npass:
                continue
            edge = rm & ~(np.roll(rm, 1, 0) & np.roll(rm, -1, 0) & np.roll(rm, 1, 1) & np.roll(rm, -1, 1))
            near = edge.copy()
            for _ in range(2):
                near = near | np.roll(near, 1, 0) | np.roll(near, -1, 0) | np.roll(near, 1, 1) | np.roll(near, -1, 1)
            mpp = cam.data.ortho_scale / res
            reach = F.get('reach', 30)
            right = cam.matrix_world.to_3x3() @ Vector((1, 0, 0))
            upv = cam.matrix_world.to_3x3() @ Vector((0, 1, 0))
            samples = []
            for o in meshes:
                mw = o.matrix_world
                nm3 = mw.to_3x3().inverted().transposed()
                for v in o.data.vertices:
                    w = mw @ v.co
                    n = (nm3 @ v.normal).normalized()
                    if abs(n.dot(vd)) > F.get('edgecos', 0.3):
                        continue
                    c = world_to_camera_view(sc, cam, w)
                    u = int(c.x * res)
                    r = int((1 - c.y) * res)
                    if not (0 <= u < res and 0 <= r < res) or not near[r, u]:
                        continue
                    du, dr = n.dot(right), -n.dot(upv)
                    L = math.hypot(du, dr)
                    if L < 1e-3:
                        continue
                    du, dr = du / L, dr / L
                    ins = P[r, u]
                    step = 1 if ins else -1
                    d = None
                    for q in range(1, reach):
                        uu, rr = int(u + du * q * step), int(r + dr * q * step)
                        if not (0 <= uu < res and 0 <= rr < res):
                            break
                        if P[rr, uu] != ins:
                            d = q * step
                            break
                    if d is None:
                        continue
                    samples.append((w, (right * du - upv * dr) * (d * mpp)))
            if not samples:
                continue
            kd = KDTree(len(samples))
            for i, (w, _) in enumerate(samples):
                kd.insert(w, i)
            kd.balance()
            R = F.get('radius', 0.03)
            st = F.get('strength', 0.7)

            def field(w):
                acc = Vector()
                tw = 0.0
                for _co, i, dist in kd.find_range(w, R):
                    g = math.exp(-((dist / (R * 0.5)) ** 2))
                    acc += samples[i][1] * g
                    tw += g
                if tw <= 1e-6:
                    return Vector()
                lim = vw.get(
                    'below', F.get('below')
                )
                fade = 1.0 if lim is None else max(0.0, min(1.0, (lim - w.z) / 0.06 + 0.5))
                return acc / max(tw, 1.0) * st * fade

            for o in meshes:
                mw = o.matrix_world
                iw = mw.inverted()
                vs = o.data.vertices
                if len(vs) < F.get('rigid_below', 400):
                    c = sum((mw @ v.co for v in vs), Vector()) / max(1, len(vs))
                    dv = iw.to_3x3() @ field(c)
                    for v in vs:
                        v.co += dv
                    continue
                D = [iw.to_3x3() @ field(mw @ v.co) for v in vs]
                nb = [[] for _ in vs]
                for e in o.data.edges:
                    a_, b_ = e.vertices
                    nb[a_].append(b_)
                    nb[b_].append(a_)
                for _ in range(F.get('smooth', 4)):
                    D = [
                        (D[i] + sum((D[j] for j in nb[i]), Vector())) / (1 + len(nb[i])) if nb[i] else D[i]
                        for i in range(len(vs))
                    ]
                for v, dv in zip(vs, D):
                    v.co += dv
            logs.append('  %d outline points pushed' % len(samples))
        (
            sc.camera,
            sc.render.engine,
            sc.render.resolution_x,
            sc.render.resolution_y,
            sc.render.film_transparent,
            sc.render.filepath,
            sc.cycles.samples,
            sc.cycles.use_denoising,
        ) = old
        bpy.data.objects.remove(cam)
        if os.path.exists(tmp):
            os.remove(tmp)
        open(os.path.join(OUT_DIR, 'fit.log'), 'a').write('\n'.join(logs) + '\n')
        print('\n'.join(logs))

    def bands(self, F):
        """HOLD IT TO THE VIEWS, SMOOTHLY: the character rendered from each painted view's angle, and in every height band
        (`band` metres) the body's painted width (front and back views) and depth and forward lean (side view) read
        against the render's, on the run of the outline through the body's middle so an arm held out or a tail beside
        the legs never counts. The ratios are smoothed over height (`smooth` metres), held to `clamp`, and the whole
        character is reshaped by them: a lattice-like change that cannot crease a face (the vertex `push` fit can).
        Small parts (eyes, lenses, buttons) ride it whole. `iters` rounds, each measured in `fit.log`. Above `below` (metres, per view or for all) the shape is kept as built."""
        import numpy as np
        from PIL import Image

        views = F.get('views') or [{'src': F['src'], 'turn': F.get('turn', 0)}]
        for vw in views:
            src = vw['src']
            for base in (os.path.dirname(os.path.abspath(SPEC_PATH)), os.getcwd()):
                if os.path.exists(os.path.join(base, src)):
                    src = os.path.join(base, src)
                    break
            vw['mask'] = np.asarray(Image.open(src).convert('RGBA'))[..., 3] > 128
        sc = self.sc
        res = 600
        logs = []
        cam = bpy.data.objects.get('fitcam') or bpy.data.objects.new('fitcam', bpy.data.cameras.new('fitcam'))
        if cam.name not in sc.collection.objects:
            sc.collection.objects.link(cam)
        old = (
            sc.camera,
            sc.render.engine,
            sc.render.resolution_x,
            sc.render.resolution_y,
            sc.render.film_transparent,
            sc.render.filepath,
            sc.cycles.samples,
            sc.cycles.use_denoising,
        )
        sc.camera = cam
        sc.render.engine = 'CYCLES'
        sc.cycles.samples = 1
        sc.cycles.use_denoising = False
        sc.render.resolution_x = sc.render.resolution_y = res
        sc.render.film_transparent = True
        tmp = os.path.join(OUT_DIR, '_fit.png')
        band = F.get('band', 0.02)
        lo_c, hi_c = F.get('clamp', [0.75, 1.35])

        def run_at(row, c):
            """the run of filled pixels in `row` through column c (or the nearest filled column within 15 px)"""
            if not row[c]:
                near = [c + d for d in range(-15, 16) if 0 <= c + d < len(row) and row[c + d]]
                if not near:
                    return None
                c = min(near, key=lambda x: abs(x - c))
            a = c
            while a > 0 and row[a - 1]:
                a -= 1
            b = c
            while b < len(row) - 1 and row[b + 1]:
                b += 1
            return a, b

        for it in range(F.get('iters', 2) + 1):
            bpy.context.view_layer.update()
            meshes = [o for o in sc.objects if o.type == 'MESH' and o.visible_get() and o.name != 'fitcam']
            pts = [o.matrix_world @ Vector(c) for o in meshes for c in o.bound_box]
            lo = Vector([min(p[i] for p in pts) for i in range(3)])
            hi = Vector([max(p[i] for p in pts) for i in range(3)])
            ctr = (lo + hi) / 2
            H = hi.z - lo.z
            nb = int(H / band) + 1
            zs = [lo.z + (i + 0.5) * band for i in range(nb)]
            sx = [[] for _ in range(nb)]
            sy = [[] for _ in range(nb)]
            dy = [[] for _ in range(nb)]
            ious = []
            for vw in views:
                pm = vw['mask']
                t = math.radians(vw.get('turn', 0))
                vd = Vector((math.sin(t), -math.cos(t), 0))
                cam.data.type = 'ORTHO'
                cam.data.ortho_scale = H * 1.1
                cam.data.clip_end = 50
                cam.location = Vector((0, 0, ctr.z)) + Vector((ctr.x, ctr.y, 0)) + vd * 6
                cam.rotation_euler = (-vd).to_track_quat('-Z', 'Y').to_euler()
                sc.render.filepath = tmp
                bpy.ops.render.render(write_still=True)
                rm = np.asarray(Image.open(tmp).convert('RGBA'))[..., 3] > 128
                ys, xs = np.nonzero(rm)
                ry0, ry1 = ys.min(), ys.max()
                ys2, xs2 = np.nonzero(pm)
                py0, py1 = ys2.min(), ys2.max()
                k = (ry1 - ry0) / max(1, (py1 - py0))
                mpp = cam.data.ortho_scale / res
                foot = lambda m, y0, y1: (
                    int(np.mean(np.nonzero(m[int(y1 - (y1 - y0) * 0.04)])[0]))
                    if np.any(m[int(y1 - (y1 - y0) * 0.04)])
                    else m.shape[1] // 2
                )
                rc = foot(rm, ry0, ry1)
                pc = foot(pm, py0, py1)
                yy, xx = np.mgrid[0:res, 0:res]
                sy_ = np.clip(((yy - ry0) / k + py0).astype(int), 0, pm.shape[0] - 1)
                sx_ = np.clip(((xx - rc) / k + pc).astype(int), 0, pm.shape[1] - 1)
                P = (
                    pm[sy_, sx_]
                    & (yy >= ry0 - 2)
                    & (yy <= ry1 + 2)
                    & ((xx - rc) / k + pc >= 0)
                    & ((xx - rc) / k + pc < pm.shape[1])
                )
                ious.append('%s %.3f' % (vw.get('turn', 0), (P & rm).sum() / max(1, (P | rm).sum())))
                if it == F.get('iters', 2):
                    continue
                side = abs(math.sin(t)) > 0.7
                right = cam.matrix_world.to_3x3() @ Vector((1, 0, 0))
                for i, z in enumerate(zs):
                    r = int(res / 2 - (z - ctr.z) / mpp)
                    if not (ry0 <= r <= ry1):
                        continue
                    lim = vw.get('below', F.get('below'))
                    if (
                        lim is not None and z > lim
                    ):
                        (sy if side else sx)[i].append(1.0)
                        continue
                    a = run_at(rm[r], rc)
                    b = run_at(P[r], rc)
                    if not a or not b:
                        continue
                    wa, wb = a[1] - a[0] + 1, b[1] - b[0] + 1
                    if wa < 4:
                        continue
                    ratio = wb / wa
                    if side:
                        sy[i].append(ratio)
                        shift = ((b[0] + b[1]) / 2 - (a[0] + a[1]) / 2) * mpp
                        dy[i].append(shift * (right.y if abs(right.y) > 0.5 else 0))
                    else:
                        sx[i].append(ratio)
            logs.append('round %d: outline overlap %s' % (it, ', '.join(ious)))
            if it == F.get('iters', 2):
                break

            def smooth(vals, default):
                raw = np.array([np.mean(v) if v else np.nan for v in vals])
                if np.all(np.isnan(raw)):
                    return np.full(nb, default)
                idx = np.arange(nb)
                good = ~np.isnan(raw)
                raw = np.interp(idx, idx[good], raw[good])
                sg = max(1.0, F.get('smooth', 0.06) / band)
                ker = np.exp(-0.5 * (np.arange(-3 * int(sg), 3 * int(sg) + 1) / sg) ** 2)
                ker /= ker.sum()
                out = np.convolve(np.pad(raw, len(ker) // 2, mode='edge'), ker, mode='valid')
                return out

            gx = np.clip(smooth(sx, 1.0), lo_c, hi_c)
            gy = np.clip(smooth(sy, 1.0), lo_c, hi_c)
            gd = smooth(dy, 0.0)
            st = F.get('strength', 0.8)
            gx = 1 + (gx - 1) * st
            gy = 1 + (gy - 1) * st
            gd = gd * st * F.get('lean', 1.0)
            body = self.sc.objects.get(self.spec.get('body', {}).get('name', 'body'))
            py = np.zeros(nb)
            cnt = np.zeros(nb)
            if body:
                mw = body.matrix_world
                for v in body.data.vertices:
                    w = mw @ v.co
                    i = int((w.z - lo.z) / band)
                    if 0 <= i < nb:
                        py[i] += w.y
                        cnt[i] += 1
            py = np.where(cnt > 0, py / np.maximum(cnt, 1), np.nan)
            idx = np.arange(nb)
            good = ~np.isnan(py)
            py = np.interp(idx, idx[good], py[good]) if good.any() else np.zeros(nb)

            def m(w):
                f = (w.z - lo.z) / band - 0.5
                i = int(max(0, min(nb - 2, math.floor(f))))
                u = max(0.0, min(1.0, f - i))
                L = lambda g: g[i] * (1 - u) + g[i + 1] * u
                return Vector((w.x * L(gx), L(py) + (w.y - L(py)) * L(gy) + L(gd), w.z))

            for o in list(sc.objects):
                if o.name == 'fitcam':
                    continue
                if o.type == 'CURVE':
                    mw = o.matrix_world.copy()
                    iw = mw.inverted()
                    for sp in o.data.splines:
                        for bp in sp.bezier_points:
                            bp.co, bp.handle_left, bp.handle_right = (
                                (iw @ m(mw @ bp.co)),
                                (iw @ m(mw @ bp.handle_left)),
                                (iw @ m(mw @ bp.handle_right)),
                            )
                    continue
                if o.type != 'MESH':
                    continue
                mw = o.matrix_world.copy()
                iw = mw.inverted()
                vs = o.data.vertices
                if len(vs) < F.get('rigid_below', 400):
                    c = sum((mw @ v.co for v in vs), Vector()) / max(1, len(vs))
                    dv = iw.to_3x3() @ (m(c) - c)
                    for v in vs:
                        v.co += dv
                else:
                    for v in vs:
                        v.co = iw @ m(mw @ v.co)
        (
            sc.camera,
            sc.render.engine,
            sc.render.resolution_x,
            sc.render.resolution_y,
            sc.render.film_transparent,
            sc.render.filepath,
            sc.cycles.samples,
            sc.cycles.use_denoising,
        ) = old
        bpy.data.objects.remove(cam)
        if os.path.exists(tmp):
            os.remove(tmp)
        open(os.path.join(OUT_DIR, 'fit.log'), 'a').write('\n'.join(logs) + '\n')
        print('\n'.join(logs))

    def rest(self):
        """each surface remembers where it was built (`rest`), so markings painted by position (material `zones`) stay
        where they belong after the head is turned or the proportions are changed"""
        bpy.context.view_layer.update()
        for o in self.sc.objects:
            if o.type != 'MESH' or 'rest' in o.data.attributes:
                continue
            mw = o.matrix_world
            at = o.data.attributes.new('rest', 'FLOAT_VECTOR', 'POINT')
            for i, v in enumerate(o.data.vertices):
                at.data[i].vector = mw @ v.co

    def proportion(self, P):
        """the painting's proportions laid over a believable build: everything below the `neck` height is squashed in
        height by `body` (a shorter, stockier figure), everything above it scaled by `head` about the neck and set on the
        lowered neck (a storybook head), blended over `blend` metres so the throat never tears. Taken off the overlay
        of the render on its painting (tools: match render, overlay)."""
        z0, fb, fh, bl = P['neck'], P.get('body', 1.0), P.get('head', 1.0), P.get('blend', 0.04)
        base = Vector((0, P.get('y', 0.0), z0))
        top = Vector((0, P.get('y', 0.0), z0 * fb))

        def m(v):
            a = Vector((v.x, v.y, v.z * fb))
            b = top + (v - base) * fh
            t = max(0.0, min(1.0, (v.z - (z0 - bl)) / (2 * bl)))
            t = t * t * (3 - 2 * t)
            return a.lerp(b, t)

        bpy.context.view_layer.update()
        for o in list(self.sc.objects):
            if o.type == 'CURVE':
                mw = o.matrix_world.copy()
                iw = mw.inverted()
                hi = False
                w = o.get('with')
                mm = (
                    m
                    if not w
                    else (
                        (lambda v: top + (v - base) * fh) if w == 'head' else (lambda v: Vector((v.x, v.y, v.z * fb)))
                    )
                )
                for sp in o.data.splines:
                    for bp in sp.bezier_points:
                        hi = hi or (mw @ bp.co).z > z0 if not w else w == 'head'
                        bp.co, bp.handle_left, bp.handle_right = (
                            (iw @ mm(mw @ bp.co)),
                            (iw @ mm(mw @ bp.handle_left)),
                            (iw @ mm(mw @ bp.handle_right)),
                        )
                if hi:
                    o.data.bevel_depth *= fh
                continue
            if o.type != 'MESH':
                continue
            mw = o.matrix_world.copy()
            iw = mw.inverted()
            if o.name.startswith(self.spec.get('body', {}).get('name', 'body')):
                for v in o.data.vertices:
                    w = mw @ v.co
                    v.co = iw @ (Vector((w.x, w.y, w.z * fb)) if w.z > z0 - bl and self.held(w) else m(w))
                continue
            ctr = sum((mw @ Vector(b) for b in o.bound_box), Vector()) / 8
            hd = o.get('with', 'head' if ctr.z > z0 else 'body') == 'head'
            whole = (lambda v: top + (v - base) * fh) if hd else (lambda v: Vector((v.x, v.y, v.z * fb)))
            for v in o.data.vertices:
                v.co = iw @ whole(mw @ v.co)
            for md in o.modifiers:
                if md.type == 'SOLIDIFY' and (mw @ Vector(o.bound_box[0])).z > z0:
                    md.thickness *= fh
        self.spec['height_m'] = self.spec.get('height_m', 1.8)

    def fuse(self):
        """the arms grown into the body: every `arm` joined to the body and the whole remade as one surface (a voxel remesh,
        `body.voxel` metres, then smoothed), so a shoulder is a shoulder, never a seam; each glove keeps its own material"""
        B = self.spec['body']
        body = self.sc.objects[B.get('name', 'body')]
        bpy.ops.object.select_all(action='DESELECT')
        for o in [body] + [f[0] for f in self.fused]:
            bpy.context.view_layer.objects.active = o
            o.select_set(True)
            for m in list(o.modifiers):
                bpy.ops.object.modifier_apply(modifier=m.name)
        self.keep = [(P, R) for o, P, R, g in self.fused if P and o.get('with') == 'body']
        bpy.context.view_layer.objects.active = body
        bpy.ops.object.join()
        rm = body.modifiers.new('fuse', 'REMESH')
        rm.mode = 'VOXEL'
        rm.voxel_size = B.get('voxel', 0.004)
        rm.adaptivity = 0.0
        bpy.ops.object.modifier_apply(modifier=rm.name)
        sm = body.modifiers.new('soft', 'SMOOTH')
        sm.factor = 0.5
        sm.iterations = B.get('soften', 4)
        bpy.ops.object.modifier_apply(modifier=sm.name)
        me = body.data
        while len(me.materials) > 1:
            me.materials.pop()
        slots = {}
        for _o, _P, _R, g in self.fused:
            if g and g['mat'] not in slots:
                me.materials.append(self.mat(g['mat']))
                slots[g['mat']] = len(me.materials) - 1
        for pl in me.polygons:
            pl.use_smooth = True
            c = pl.center
            best = None
            for _o, P, R, g in self.fused:
                if not g:
                    continue
                for i in range(len(P) - 1):
                    a, b = P[i], P[i + 1]
                    ab = b - a
                    f = max(0.0, min(1.0, (c - a).dot(ab) / ab.length_squared))
                    dd = (c - a.lerp(b, f)).length
                    r = R[i] + (R[i + 1] - R[i]) * f
                    if dd < r * 1.7 and (best is None or dd < best[0]):
                        best = (dd, slots[g['mat']] if i >= g['from'] else 0)
            if best:
                pl.material_index = best[1]
        for _o, P, R, g in self.fused:
            if g and g.get('hem', 0.0025):
                i = g['from']
                tg = (P[min(i + 1, len(P) - 1)] - P[max(i - 1, 0)]).normalized()
                h = self.torus(
                    'hem',
                    R[i] * 1.0 + g.get('hem', 0.0025) * 0.4,
                    g.get('hem', 0.0025),
                    tuple(P[i]),
                    g['mat'],
                    tg.to_track_quat('Z', 'Y').to_euler(),
                )
                if h is not None and any(P is K[0] for K in getattr(self, 'keep', [])):
                    h['with'] = 'body'
            if g and g.get('cuff'):
                C = g['cuff']
                tg = (P[-1] - P[-2]).normalized()
                at = P[-1] - tg * C.get('w', 0.03) * 0.5
                cf = self.loft(
                    'cuff',
                    [
                        (tuple(at - tg * C.get('w', 0.03) * 0.5), R[-1] + 0.004, R[-1] + 0.004),
                        (tuple(at + tg * C.get('w', 0.03) * 0.5), R[-1] + C.get('r', 0.012), R[-1] + C.get('r', 0.012)),
                    ],
                    C.get('mat', g['mat']),
                    n=24,
                    sub=1,
                    caps=(False, False),
                )
                if cf is not None and any(P is K[0] for K in getattr(self, 'keep', [])):
                    cf['with'] = 'body'
        self.fused = []

    def held(self, w):
        """a point of the body that belongs to an arm held with the body (see `fuse`)"""
        for P, R in getattr(self, 'keep', []):
            for i in range(len(P) - 1):
                a, b = P[i], P[i + 1]
                ab = b - a
                f = max(0.0, min(1.0, (w - a).dot(ab) / ab.length_squared))
                if (w - a.lerp(b, f)).length < (R[i] + (R[i + 1] - R[i]) * f) * 1.9:
                    return True
        return False

    def drape(self, D):
        """REAL CLOTH: the named clothing is let fall onto the body under gravity with Blender's cloth simulation, held
        where it is worn (`pin`: the band below its top edge, metres) and hugging by `shrink`, for `frames`; the folds
        form where cloth really folds (gathered at a neckline, pulled across a bust, hanging from the hips), then the
        result is kept as the garment's shape and given its thickness back. `soft` is its bending stiffness (a light fabric 0.05,
        satin 0.5, denim 5), `weight` its mass in kg per vertex"""
        src = [o for o in self.sc.objects if o.type == 'MESH' and o.name.startswith(D['part'])]
        body = self.sc.objects[self.spec['body'].get('name', 'body')]
        proxy = body.copy()
        proxy.data = body.data.copy()
        self.sc.collection.objects.link(proxy)
        proxy.hide_render = True
        bpy.context.view_layer.objects.active = proxy
        for m in list(proxy.modifiers):
            bpy.ops.object.modifier_apply(modifier=m.name)
        dm = proxy.modifiers.new('lite', 'DECIMATE')
        dm.ratio = min(1.0, 30000 / max(1, len(proxy.data.polygons)))
        bpy.ops.object.modifier_apply(modifier=dm.name)
        proxy.modifiers.new('col', 'COLLISION')
        proxy.collision.thickness_outer = D.get('gap', 0.003)
        proxy.collision.cloth_friction = 5
        sc = self.sc
        for o in src:
            bpy.context.view_layer.objects.active = o
            for m in [m for m in o.modifiers if m.type in ('SOLIDIFY',)]:
                o.modifiers.remove(m)
            if D.get('fine', 2):
                sub = o.modifiers.new('fine', 'SUBSURF')
                sub.levels = D.get('fine', 2)
                bpy.ops.object.modifier_apply(modifier=sub.name)
            if 'pin' not in o.vertex_groups:
                ra = o.data.attributes.get('rest')
                zs = (
                    [ra.data[v.index].vector[2] for v in o.data.vertices]
                    if ra
                    else [(o.matrix_world @ v.co).z for v in o.data.vertices]
                )
                top = max(zs)
                vg = o.vertex_groups.new(name='pin')
                for v, z in zip(o.data.vertices, zs):
                    ref = D['fit'] if D.get('fit') is not None else top
                    w = 1.0 if z >= ref else max(0.0, min(1.0, 1 - (ref - z) / D.get('pin', 0.03)))
                    if w > 0:
                        vg.add([v.index], w, 'REPLACE')
            cl = o.modifiers.new('Cloth', 'CLOTH')
            st = cl.settings
            st.quality = D.get('quality', 6)
            st.mass = D.get('weight', 0.3)
            st.air_damping = 1.0
            st.tension_stiffness = st.compression_stiffness = D.get('stiff', 15)
            st.bending_stiffness = D.get('soft', 0.5)
            st.shrink_min = D.get('shrink', 0.0)
            st.vertex_group_mass = 'pin'
            st.pin_stiffness = 1.0
            cl.collision_settings.distance_min = D.get('gap', 0.003)
            cl.collision_settings.use_self_collision = D.get('self', False)
            cl.point_cache.frame_start = 1
            cl.point_cache.frame_end = D.get('frames', 40)
        sc.frame_start = 1
        sc.frame_end = D.get('frames', 40)
        for f in range(1, D.get('frames', 40) + 1):
            sc.frame_set(f)
        for o in src:
            bpy.context.view_layer.objects.active = o
            bpy.ops.object.modifier_apply(modifier='Cloth')
            o.vertex_groups.clear()
            self._mod(o, 'SOLIDIFY', thickness=D.get('thick', 0.006))
            self._mod(o, 'SUBSURF', levels=1, render_levels=1)
            for pl in o.data.polygons:
                pl.use_smooth = True
        bpy.data.objects.remove(proxy, do_unlink=True)
        sc.frame_set(1)

    def real(self, R):
        """MAKE IT REAL (every character passes this stage: believable, never a toy):
        cloth gets folds (`folds`), feathered or furred skin gets layers of real feathers or tufts (`cards`)."""
        import random

        for D in R.get('drape', []):
            self.drape(D)
        for f in R.get('folds', []):
            for o in [o for o in self.sc.objects if o.type == 'MESH' and o.name.startswith(f['part'])]:
                if not any(m.type == 'SUBSURF' for m in o.modifiers):
                    self._mod(o, 'SUBSURF', levels=2, render_levels=2)
                tx = bpy.data.textures.new(o.name + '-folds', 'CLOUDS')
                tx.noise_scale = 1.0
                tx.noise_depth = 2
                tx.noise_basis = 'ORIGINAL_PERLIN'
                e = bpy.data.objects.new(o.name + '-foldspace', None)
                self.sc.collection.objects.link(e)
                e.scale = tuple(f.get('size', (0.05, 0.05, 0.35)))
                dm = self._mod(
                    o,
                    'DISPLACE',
                    texture=tx,
                    strength=f.get('amp', 0.008),
                    mid_level=0.5,
                    texture_coords='OBJECT',
                    texture_coords_object=e,
                )
                if f.get('zmax') is not None:
                    vg = o.vertex_groups.new(name='folds')
                    zt = f['zmax']
                    fade = f.get('fade', 0.1)
                    for v in o.data.vertices:
                        w = max(0.0, min(1.0, (zt - (o.matrix_world @ v.co).z) / fade))
                        if w > 0:
                            vg.add([v.index], w, 'REPLACE')
                    dm.vertex_group = 'folds'
        for c in R.get('cards', []):
            rnd = random.Random(c.get('seed', 7))
            dg = bpy.context.evaluated_depsgraph_get()
            src = [o for o in self.sc.objects if o.type == 'MESH' and o.name.startswith(c['on'])]
            bm = bmesh.new()
            L, W = c.get('size', (0.06, 0.035))
            cup = c.get('cup', 0.25)
            rests = []
            for o in src:
                me = o.evaluated_get(dg).to_mesh()
                mw = o.matrix_world.copy()
                tris = []
                total = 0.0
                me.calc_loop_triangles()
                ra_ = me.attributes.get('rest')
                for t in me.loop_triangles:
                    a, b2, c2 = (mw @ me.vertices[i].co for i in t.vertices)
                    rv = tuple(Vector(ra_.data[i].vector) for i in t.vertices) if ra_ else (a, b2, c2)
                    ctr = (a + b2 + c2) / 3
                    if c.get('z') and not (c['z'][0] <= ctr.z <= c['z'][1]):
                        continue
                    ar = ((b2 - a).cross(c2 - a)).length / 2
                    total += ar
                    tris.append((total, a, b2, c2, rv))
                n_cards = int(c.get('density', 900) * total)
                import bisect

                keys = [t[0] for t in tris]
                for _ in range(n_cards):
                    k = bisect.bisect(keys, rnd.random() * total)
                    _, a, b2, c2, rv = tris[min(k, len(tris) - 1)]
                    u, v = rnd.random(), rnd.random()
                    if u + v > 1:
                        u, v = 1 - u, 1 - v
                    p = a + (b2 - a) * u + (c2 - a) * v
                    nrm = ((b2 - a).cross(c2 - a)).normalized()
                    prest = rv[0] + (rv[1] - rv[0]) * u + (rv[2] - rv[0]) * v
                    if any(
                        (prest - Vector((ax * sx, ay, az))).length < ar
                        for ax, ay, az, ar in c.get('avoid', ())
                        for sx in (1, -1)
                    ):
                        continue
                    flow = Vector(c.get('flow', (0, 0, -1)))
                    d = flow - nrm * flow.dot(nrm)
                    if d.length < 1e-4:
                        continue
                    d.normalize()
                    side = nrm.cross(d)
                    sc = 1 + rnd.uniform(-0.25, 0.25)
                    l, w = L * sc, W * sc
                    tw = rnd.uniform(-1, 1) * c.get('twist', 0.12)
                    d2 = d * math.cos(tw) + side * math.sin(tw)
                    side2 = nrm.cross(d2)
                    lift = c.get('lift', 0.35)
                    rows = 5
                    cols = 3
                    vs = []
                    for i in range(rows + 1):
                        t = i / rows
                        half = w * 0.5 * math.sin(math.pi * min(1, t * 1.15 + 0.08)) ** 0.8
                        row = []
                        for j in range(cols):
                            sj = (j / (cols - 1)) * 2 - 1
                            q = (
                                p
                                + d2 * (l * t)
                                + side2 * (half * sj)
                                + nrm
                                * (0.002 + l * lift * t * t - cup * half * sj * sj * 0.5 - (0.004 if t == 0 else 0))
                            )
                            row.append(bm.verts.new(q))
                            rests.append(prest)
                        vs.append(row)
                    for i in range(rows):
                        for j in range(cols - 1):
                            bm.faces.new((vs[i][j], vs[i][j + 1], vs[i + 1][j + 1], vs[i + 1][j]))
                o.evaluated_get(dg).to_mesh_clear()
            me2 = bpy.data.meshes.new(c['on'] + '-cards')
            bm.to_mesh(me2)
            bm.free()
            at2 = me2.attributes.new(
                'rest', 'FLOAT_VECTOR', 'POINT'
            )
            for i, r in enumerate(rests[: len(me2.vertices)]):
                at2.data[i].vector = r
            ob = self._obj(c['on'] + '-cards', me2, c['mat'])
            self._mod(ob, 'SOLIDIFY', thickness=c.get('thick', 0.0015))

    def pose(self, p):
        """the head turned whole (tilt round x, turn round z, about `pivot`); the body bends into it from `from_z`."""
        piv = Vector(p['pivot'])
        HM = (
            Matrix.Translation(piv)
            @ Matrix.Rotation(p.get('turn', 0), 4, 'Z')
            @ Matrix.Rotation(p.get('tilt', 0), 4, 'X')
            @ Matrix.Translation(-piv)
        )
        bpy.context.view_layer.update()
        z0, band, above = p['from_z'], p.get('band', 0.16), p['head_above']
        for o in list(self.sc.objects):
            if o.type not in ('MESH', 'CURVE') or o.parent:
                continue
            if o.name.startswith(self.spec.get('body', {}).get('name', 'body')) and o.type == 'MESH':
                for v in o.data.vertices:
                    if v.co.z > z0 and not self.held(o.matrix_world @ v.co):
                        t = min(1.0, (v.co.z - z0) / band)
                        t = t * t * (3 - 2 * t)
                        v.co = v.co.lerp(HM @ v.co, t)
                continue
            c = sum((o.matrix_world @ Vector(b) for b in o.bound_box), Vector()) / 8
            if o.get('with', 'head' if c.z > above else 'body') == 'head':
                o.matrix_world = HM @ o.matrix_world


def stage(height):
    sc = bpy.context.scene
    sc.render.engine = 'CYCLES'
    sc.cycles.samples = int(flag('--samples', 48))
    sc.cycles.use_denoising = True
    sc.render.resolution_x, sc.render.resolution_y = 540, 900
    sc.view_settings.view_transform = 'Standard'
    sc.view_settings.look = 'Medium High Contrast'
    sc.view_settings.exposure = -0.2
    w = bpy.data.worlds.new('w')
    sc.world = w
    w.use_nodes = True
    w.node_tree.nodes['Background'].inputs['Color'].default_value = (0.2, 0.2, 0.22, 1)
    w.node_tree.nodes['Background'].inputs['Strength'].default_value = 0.35
    k = height / 1.8
    aim = Vector((0, 0, 0.9 * k))
    for nm, loc, en, sz in [
        ('key', (-1.8, -2.6, 2.6), 190, 1.6),
        ('fill', (2.4, -2.2, 1.4), 60, 2.5),
        ('rim', (1.2, 2.4, 2.4), 200, 1.2),
    ]:
        L = bpy.data.lights.new(nm, 'AREA')
        L.energy = en * k * k
        L.size = sz * k
        o = bpy.data.objects.new(nm, L)
        o.location = Vector(loc) * k
        sc.collection.objects.link(o)
        o.rotation_euler = (aim - o.location).to_track_quat('-Z', 'Y').to_euler()
    cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam'))
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.lens = 55
    return cam


def turntable(out, height, views, head_z=None):
    sc = bpy.context.scene
    cam = stage(height)
    k = height / 1.8
    for a in views:
        t = math.radians(float(a))
        d = (1.0 if head_z else 4.0) * k
        cz = head_z + 0.04 if head_z else 1.0 * k
        az = head_z if head_z else 0.92 * k
        cam.location = (math.sin(t) * d, -math.cos(t) * d, cz)
        cam.rotation_euler = (Vector((0, 0, az)) - cam.location).to_track_quat('-Z', 'Y').to_euler()
        sc.render.filepath = os.path.join(out, f'{"head" if head_z else "view"}-{int(float(a)):03d}.png')
        bpy.ops.render.render(write_still=True)


def export(spec, out, size=1024, tris=30000):
    """One mesh, one texture: every part joined, modifiers applied, thinned to `tris` triangles, unwrapped, and its
    colour (with ambient occlusion) and its bumps baked into <id>.webp and <id>-n.webp. <id>.bin holds positions
    (float32 x3), normals (int8 x3 + pad), uvs (uint16 x2) and triangle indices (uint32); <id>.json says where."""
    from PIL import Image
    import numpy as np

    sc = bpy.context.scene
    sid = spec['id']
    bpy.ops.object.select_all(action='DESELECT')
    for o in list(sc.objects):
        if o.type == 'CURVE':
            bpy.context.view_layer.objects.active = o
            o.select_set(True)
            bpy.ops.object.convert(target='MESH')
            o.select_set(False)
    meshes = [o for o in sc.objects if o.type == 'MESH']
    for o in meshes:
        bpy.context.view_layer.objects.active = o
        o.select_set(True)
        for m in list(o.modifiers):
            bpy.ops.object.modifier_apply(modifier=m.name)
        o.select_set(False)
    for o in meshes:
        o.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    bpy.ops.object.parent_clear(type='CLEAR_KEEP_TRANSFORM')
    bpy.ops.object.join()
    ob = bpy.context.object
    ob.name = sid
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    n0 = sum(len(p.vertices) - 2 for p in ob.data.polygons)
    if n0 > tris:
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
            nt = m.node_tree
            n = nt.nodes.get('bake') or nt.nodes.new('ShaderNodeTexImage')
            n.name = 'bake'
            n.image = im
            for x in nt.nodes:
                x.select = False
            n.select = True
            nt.nodes.active = n

    sc.render.engine = 'CYCLES'
    sc.cycles.samples = 16
    sc.render.bake.margin = 6
    for o in list(sc.objects):
        o.select_set(o == ob)
    bpy.context.view_layer.objects.active = ob
    for m in ob.data.materials:
        b = m.node_tree.nodes.get('Principled BSDF')
        if b:
            for l in list(b.inputs['Metallic'].links):
                m.node_tree.links.remove(l)
            b.inputs['Metallic'].default_value = 0.0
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
    px = lambda im: np.array(im.pixels[:]).reshape(size, size, 4)[::-1, :, :3]
    col, ao, nor = px(img['color']), px(img['ao']), px(img['normal'])
    ao = 0.35 + 0.65 * ao
    Image.fromarray((np.clip(col * ao, 0, 1) * 255).astype('uint8')).save(os.path.join(out, f'{sid}.webp'), quality=88)
    Image.fromarray((np.clip(nor, 0, 1) * 255).astype('uint8')).save(os.path.join(out, f'{sid}-n.webp'), quality=90)
    mats = []
    for m in me_mats(ob):
        base = m.name.split('.')[0]
        dd = detail_of(spec.get('materials', {}).get(base, {})) if m else None
        mats.append(dd)
    details = sorted({dd['src'] for dd in mats if dd})
    me = ob.data
    me.calc_loop_triangles()
    uvl = me.uv_layers.active.data
    key = {}
    P, N, U, U1 = [], [], [], []
    tris = {}
    for tri in me.loop_triangles:
        poly = me.polygons[tri.polygon_index]
        mi = poly.material_index
        dd = mats[mi] if mi < len(mats) else None
        ax = max(range(3), key=lambda i: abs(poly.normal[i]))
        tile = dd['tile'] if dd else 1.0
        for li in tri.loops:
            l = me.loops[li]
            v = me.vertices[l.vertex_index]
            uv = uvl[li].uv
            nrm = poly.normal if not poly.use_smooth else v.normal
            c = v.co
            u1 = ((c.y, c.z) if ax == 0 else (c.x, c.z) if ax == 1 else (c.x, c.y)) if dd else (0.0, 0.0)
            u1 = (round(u1[0] / tile, 4), round(u1[1] / tile, 4))
            k2 = (l.vertex_index, round(uv.x, 5), round(uv.y, 5), round(nrm.x, 2), round(nrm.y, 2), round(nrm.z, 2), u1)
            if k2 not in key:
                key[k2] = len(P)
                P.append((c.x, c.z, -c.y))
                N.append((nrm.x, nrm.z, -nrm.y))
                U.append((uv.x, uv.y))
                U1.append(u1)
            tris.setdefault(dd['src'] if dd else '', []).append(key[k2])
    I = []
    groups = []
    for name in [''] + details:
        ix = tris.get(name, [])
        if ix:
            groups.append({'start': len(I), 'count': len(ix), 'detail': name or None})
            I += ix
    for g in groups:
        if g['detail']:
            dd = next(x for x in mats if x and x['src'] == g['detail'])
            g['bump'] = dd.get('bump', 1.0)
            shutil.copyfile(os.path.join(TEXDIR, g['detail'] + '-n.webp'), os.path.join(out, g['detail'] + '-n.webp'))
    with open(os.path.join(out, f'{sid}.bin'), 'wb') as f:
        for p in P:
            f.write(struct.pack('<3f', *p))
        for n in N:
            f.write(struct.pack('<4b', *(max(-127, min(127, int(round(c * 127)))) for c in n), 0))
        for u in U:
            f.write(struct.pack('<2H', *(max(0, min(65535, int(round(c * 65535)))) for c in u)))
        for u in U1:
            f.write(struct.pack('<2f', *u))
        for i in I:
            f.write(struct.pack('<I', i))
    nv = len(P)
    meta = {
        'id': sid,
        'name': spec.get('name', sid),
        'height': spec.get('height_m'),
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
        'groups': groups,
        'axes': 'y up, faces +z (three.js)',
        'rig': RIG_VERSION,
    }
    with open(os.path.join(out, f'{sid}.json'), 'w') as f:
        json.dump(meta, f, indent=1)
    print(f'exported {sid}: {nv} verts, {len(I) // 3} tris, {size}px, detail {", ".join(details) or "none"}')


def me_mats(ob):
    return list(ob.data.materials)


RIG_VERSION = '1.4.0'

SPEC_PATH = '.'
OUT_DIR = '.'


def main():
    global SPEC_PATH, OUT_DIR
    spec_path, out = ARGS[0], ARGS[1]
    SPEC_PATH, OUT_DIR = spec_path, out
    spec = json.load(open(spec_path))
    os.makedirs(out, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    import addon_utils

    addon_utils.enable('cycles')
    Rig(spec).build()
    h = spec.get('height_m', 1.8)
    views = str(flag('--views', '330,0,90')).split(',') if flag('--views', '330,0,90') not in (True, 'none') else []
    if views:
        turntable(out, h, views)
    if flag('--head'):
        turntable(out, h, views or ['330'], head_z=spec.get('head_z', h * 0.93))
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, f'{spec["id"]}.blend'))
    if flag('--export'):
        export(spec, out, int(flag('--size', 1024)), int(flag('--tris', 30000)))
    print('done', spec['id'])


if __name__ == '__main__':
    main()
