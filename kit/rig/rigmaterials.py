import bpy
import math
import os


RELIEF_FILE = '-n.webp'


BASE_COLOUR = 'Base Color'


FROM_MAX = 'From Max'


FROM_MIN = 'From Min'


TO_MAX = 'To Max'


TO_MIN = 'To Min'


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
    nt.links.new(r.outputs['Color'], _bsdf(m).inputs[BASE_COLOUR])
    return r


def set_values(b, d, p):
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


def feather_vane(b, col, d, m, nt):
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
    nt.links.new(m2.outputs[2], b.inputs[BASE_COLOUR])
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


def stripe_pattern(b, cols, d, m, nt):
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
    nt.links.new(r.outputs['Color'], b.inputs[BASE_COLOUR])
    n = nt.nodes.new('ShaderNodeTexNoise')
    n.inputs['Scale'].default_value = 500
    nt.links.new(_coord(nt), n.inputs['Vector'])
    _bump(m, n.outputs['Fac'], 0.06, 0.002)


def scute_pattern(b, col, d, m, nt):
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
    nt.links.new(r.outputs['Color'], b.inputs[BASE_COLOUR])
    _bump(m, v.outputs['Distance'], d.get('bump', 0.6), 0.004)


def scale_pattern(b, cols, d, m, nt):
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
        nt.links.new(r.outputs['Color'], b.inputs[BASE_COLOUR])


def leather_pattern(cols, d, m, nt):
    if cols:
        _noise_color(m, cols[0], cols[1], d.get('scale', 7))
    n = nt.nodes.new('ShaderNodeTexNoise')
    n.inputs['Scale'].default_value = 45
    nt.links.new(_coord(nt), n.inputs['Vector'])
    _bump(m, n.outputs['Fac'], d.get('bump', 0.3), 0.002)


def set_pattern(b, col, cols, d, m, nt, p):
    if p == 'feather':
        v = nt.nodes.new('ShaderNodeTexVoronoi')
        v.inputs['Scale'].default_value = d.get('scale', 140)
        nt.links.new(_coord(nt), v.inputs['Vector'])
        _bump(m, v.outputs['Distance'], d.get('bump', 0.05), 0.003)
    elif p == 'scales':
        scale_pattern(b, cols, d, m, nt)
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
        leather_pattern(cols, d, m, nt)
    elif p == 'stripes':
        stripe_pattern(b, cols, d, m, nt)
    elif p == 'vane':
        feather_vane(b, col, d, m, nt)
    elif p == 'scutes':
        scute_pattern(b, col, d, m, nt)
    elif p == 'tex':
        tex_mat(m, d)
    elif cols:
        _noise_color(m, cols[0], cols[1], d.get('scale', 6))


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
    b.inputs[BASE_COLOUR].default_value = (*col, 1)
    b.inputs['Roughness'].default_value = d.get(
        'rough', {'glossy': 0.3, 'metal': 0.25, 'eye': 0.1, 'leather': 0.6, 'velvet': 0.8}.get(p, 0.6)
    )
    set_values(b, d, p)
    set_pattern(b, col, cols, d, m, nt, p)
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
        nt.links.new(mx.outputs[2], b.inputs[BASE_COLOUR])
    else:
        nt.links.new(c.outputs['Color'], b.inputs[BASE_COLOUR])
    if os.path.exists(os.path.join(TEXDIR, d['src'] + RELIEF_FILE)):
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
    inp = b.inputs[BASE_COLOUR]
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
            mr.inputs[FROM_MIN].default_value = 1.0 - z.get('soft', 0.4)
            mr.inputs[FROM_MAX].default_value = 1.0
            mr.inputs[TO_MIN].default_value = 1.0
            mr.inputs[TO_MAX].default_value = 0.0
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
    t.image = bpy.data.images.load(os.path.join(TEXDIR, d['src'] + RELIEF_FILE), check_existing=True)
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
    if d.get('preset') == 'tex' and os.path.exists(os.path.join(TEXDIR, d['src'] + RELIEF_FILE)):
        return {'src': d['src'], 'tile': d.get('tile', 0.3), 'bump': d.get('bump', 1.0)}
    return None


def grime(m, amount):
    """MAKE IT REAL: no colour is flat in life. A soft breakup of the colour and darker dirt where light cannot reach."""
    nt = m.node_tree
    b = _bsdf(m)
    src = b.inputs[BASE_COLOUR]
    link = src.links[0].from_socket if src.links else None
    rgb = nt.nodes.new('ShaderNodeRGB')
    rgb.outputs[0].default_value = src.default_value
    base = link or rgb.outputs[0]
    n = nt.nodes.new('ShaderNodeTexNoise')
    n.inputs['Scale'].default_value = 3.0
    n.inputs['Detail'].default_value = 6
    nt.links.new(_coord(nt), n.inputs['Vector'])
    br = nt.nodes.new('ShaderNodeMapRange')
    br.inputs[TO_MIN].default_value = 0.9
    br.inputs[TO_MAX].default_value = 1.06
    nt.links.new(n.outputs['Fac'], br.inputs['Value'])
    ao = nt.nodes.new('ShaderNodeAmbientOcclusion')
    ao.inputs['Distance'].default_value = 0.04
    ao.samples = 8
    dr = nt.nodes.new('ShaderNodeMapRange')
    dr.inputs[TO_MIN].default_value = 1.0 - amount
    dr.inputs[TO_MAX].default_value = 1.0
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
    rn.inputs[TO_MIN].default_value = max(0.05, r0 - 0.15)
    rn.inputs[TO_MAX].default_value = min(1.0, r0 + 0.1)
    n2 = nt.nodes.new('ShaderNodeTexNoise')
    n2.inputs['Scale'].default_value = 25
    nt.links.new(_coord(nt), n2.inputs['Vector'])
    nt.links.new(n2.outputs['Fac'], rn.inputs['Value'])
    nt.links.new(rn.outputs['Result'], b.inputs['Roughness'])


def scuff(m, amount):
    """MAKE IT REAL for leather: edges and raised places rubbed pale, flat places stained darker."""
    nt = m.node_tree
    b = _bsdf(m)
    src = b.inputs[BASE_COLOUR]
    base = src.links[0].from_socket
    g = nt.nodes.new('ShaderNodeNewGeometry')
    pr = nt.nodes.new('ShaderNodeMapRange')
    pr.inputs[FROM_MIN].default_value = 0.5
    pr.inputs[FROM_MAX].default_value = 0.56
    nt.links.new(g.outputs['Pointiness'], pr.inputs['Value'])
    n = nt.nodes.new('ShaderNodeTexNoise')
    n.inputs['Scale'].default_value = 14
    n.inputs['Detail'].default_value = 10
    nt.links.new(_coord(nt), n.inputs['Vector'])
    st = nt.nodes.new('ShaderNodeMapRange')
    st.inputs[FROM_MIN].default_value = 0.55
    st.inputs[FROM_MAX].default_value = 0.7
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
