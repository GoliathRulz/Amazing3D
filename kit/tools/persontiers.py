"""tools/persontiers.py - a tuned person's three versions: the Original, a PC game version and a Phone game version,
each a GLB with its skin, its rig and every face shape it was built with (L1320).

    $BPY tools/persontiers.py <painted.blend> <best.json> <out_dir> [--name person] [--pc 60000] [--phone 20000]

painted.blend is tools/facemake.py's built and painted body (work_dir/build/painted.blend), best.json the tuner's dials
(work_dir/tune/best.json). The dials are set into the shape (each tune:<target> key folded into the basis and every
other key, then taken out), the light dials are left out, and the expression is not set: the versions stand at rest.

The three versions (the kit's standing rule S46 and the device rule): the Original keeps every triangle; the PC and
Phone versions are thinned to their budgets (PC_TRIS, PHONE_TRIS for a character) with the head kept as built: below
HEAD_SHARE of the height the body is thinned by collapse, the hair and the clothes thinned whole, and the head's own
points never move. Each thinned piece keeps its shape keys: a key's move at a kept point is the move at the nearest
point it had before, so a blink and a viseme move the head exactly as before. Strand lashes are too heavy for a phone
(about 30,000 triangles a set), so the Phone version wears lash cards instead: a strip along each lid, LASH_BINS
segments long, from the strands' roots to their tips, painted with strands (LASH_STRANDS of them) in the lashes' own
colour, taking each key's move and each bone's weight from the nearest strand point.

Flow: for each version the blend is opened, the dials folded in, helpers hidden, the skin's paint baked into one
picture, the lash cards made (Phone), the pieces thinned to the budget, and the GLB written.
Writes <out_dir>/<name>.glb, <name>.pc.glb, <name>.phone.glb and <name>.tiers.json: each version's triangles, its
budget, the head's triangles and how far any head point moved (0 by this rule). Exit 0 when each version is under its
budget with the head unmoved, 3 when not, 2 on bad input.
Works with: tools/facemake.py, rig/tunerender.py (the same tune keys), tools/facegate.py and tools/eyegate.py (they
read the three files).
"""

import json
import os
import sys

import bpy
import numpy as np
from mathutils import kdtree

BASE_COLOUR = 'Base Color'
TUNED = 'tune:'


PC_TRIS, PHONE_TRIS = 60000, 20000
HEAD_SHARE = 0.84
HEAD_EPS = 1e-6
LASH_BINS = 14
LASH_STRANDS = 220
LASH_LINE = 0.14
LASH_TEX = (512, 128)
WHOLE = ('eyes', 'teeth_upper', 'teeth_lower', 'tongue')


def tris_of(o):
    """Counts the triangles of one object."""
    return sum(len(p.vertices) - 2 for p in o.data.polygons)


def keys_of(o):
    """An object's shape keys as (name, value, positions) with its basis first; [] when it has none."""
    sk = o.data.shape_keys
    if not sk:
        return []
    n = len(o.data.vertices)
    out = []
    for kb in sk.key_blocks:
        co = np.empty(n * 3)
        kb.data.foreach_get('co', co)
        out.append((kb.name, kb.value, co.reshape(-1, 3)))
    return out


def set_keys(o, keys):
    """Writes (name, value, positions) back as the object's shape keys, the first as its basis."""
    o.shape_key_clear()
    for name, value, co in keys:
        kb = o.shape_key_add(name=name, from_mix=False)
        kb.data.foreach_set('co', co.ravel())
        kb.value = value
    o.data.vertices.foreach_set('co', keys[0][2].ravel())
    o.data.update()


def fold_dials(o, best):
    """Folds each tune:<target> key into the basis at its best value and drops every tune key."""
    keys = keys_of(o)
    if not keys:
        return
    base = keys[0][2]
    move = sum((best.get(name, 0.0) * (co - base) for name, _, co in keys if name.startswith(TUNED)), 0)
    kept = [(name, value, co + move) for name, value, co in keys if not name.startswith(TUNED)]
    set_keys(o, kept)


def head_cut(body):
    """The height (world z) above which the body is the head."""
    z = np.array([(body.matrix_world @ v.co).z for v in body.data.vertices])
    return z.min() + HEAD_SHARE * (z.max() - z.min())


def thin(o, ratio, cut=None):
    """Thins an object to ratio of its triangles by collapse, every point above cut (world z) kept; its shape keys
    carried over from the nearest point before. Returns how far the farthest kept head point moved."""
    keys = keys_of(o)
    before = np.array([v.co[:] for v in o.data.vertices])
    if keys:
        o.shape_key_clear()
    head0 = None
    if cut is not None:
        mw = o.matrix_world
        low = [v.index for v in o.data.vertices if (mw @ v.co).z < cut]
        head0 = before[[v.index for v in o.data.vertices if (mw @ v.co).z >= cut]]
        vg = o.vertex_groups.new(name='thin_only')
        vg.add(low, 1.0, 'REPLACE')
    md = o.modifiers.new('thin', 'DECIMATE')
    md.decimate_type = 'COLLAPSE'
    md.use_collapse_triangulate = True
    md.ratio = ratio
    if cut is not None:
        md.vertex_group = 'thin_only'
        md.vertex_group_factor = 1.0
    bpy.context.view_layer.objects.active = o
    while o.modifiers[0].name != 'thin':
        bpy.ops.object.modifier_move_up(modifier='thin')
    bpy.ops.object.modifier_apply(modifier='thin')
    if cut is not None:
        o.vertex_groups.remove(o.vertex_groups['thin_only'])
    after = np.array([v.co[:] for v in o.data.vertices])
    tree = kdtree.KDTree(len(before))
    for i, p in enumerate(before):
        tree.insert(p, i)
    tree.balance()
    near = np.array([tree.find(p)[1] for p in after])
    if keys:
        base = keys[0][2]
        set_keys(o, [(name, value, after + (co[near] - base[near])) for name, value, co in keys])
    moved = 0.0
    if head0 is not None and len(head0):
        t2 = kdtree.KDTree(len(after))
        for i, p in enumerate(after):
            t2.insert(p, i)
        t2.balance()
        moved = max(t2.find(p)[2] for p in head0)
    return moved


def lash_picture(path, colour, seed=7):
    """Paints the lash card's picture: strands from the root edge, curling out, in the lashes' colour."""
    w, h = LASH_TEX
    rng = np.random.default_rng(seed)
    a = np.zeros((h, w), np.float32)
    for _ in range(LASH_STRANDS):
        x0 = rng.uniform(0.02, 0.98) * w
        ln = rng.uniform(0.55, 0.95) * h
        lean = rng.uniform(-0.25, 0.25) * ln
        for t in np.linspace(0, 1, 160):
            x = x0 + lean * t * t
            y = t * ln
            r = 3.0 * (1 - 0.7 * t)
            xi, yi = int(x), int(y)
            for dx in range(-2, 3):
                if 0 <= xi + dx < w and 0 <= yi < h:
                    a[yi, xi + dx] = max(a[yi, xi + dx], 0.0, 1 - abs(x - xi - dx) / max(r, 0.4))
    a[: int(LASH_LINE * h)] = np.maximum(a[: int(LASH_LINE * h)], 0.9)
    img = bpy.data.images.new('lash_card', w, h, alpha=True)
    px = np.zeros((h, w, 4), np.float32)
    px[..., :3] = colour
    px[..., 3] = np.clip(a, 0, 1)
    img.pixels.foreach_set(px.ravel())
    img.filepath_raw = path
    img.file_format = 'PNG'
    img.save()
    return img


def follow_lashes(P, lashes, ob, verts):
    tree = kdtree.KDTree(len(P))
    for i, p in enumerate(P):
        tree.insert(p, i)
    tree.balance()
    V = np.array(verts)
    near = np.array([tree.find(p)[1] for p in V])
    keys = keys_of(lashes)
    if keys:
        base = keys[0][2]
        set_keys(ob, [(name, value, V + (co[near] - base[near])) for name, value, co in keys])
    weights = {}
    for g in lashes.vertex_groups:
        weights[g.index] = (g.name, ob.vertex_groups.new(name=g.name))
    for i, j in enumerate(near):
        for ge in lashes.data.vertices[int(j)].groups:
            weights[ge.group][1].add([i], ge.weight, 'REPLACE')
    for m in lashes.modifiers:
        if m.type == 'ARMATURE':
            ma = ob.modifiers.new('Armature', 'ARMATURE')
            ma.object = m.object


def add_lash_card(ang, d, faces, q, uvs, verts):
    edges = np.linspace(ang.min(), ang.max(), LASH_BINS + 2)
    row0, row1 = [], []
    for i in range(LASH_BINS + 1):
        m = (ang >= edges[i]) & (ang <= edges[i + 1])
        if m.sum() < 3:
            continue
        qq, dd = q[m], d[m]
        row0.append(qq[dd <= np.quantile(dd, 0.1)].mean(0))
        row1.append(qq[dd >= np.quantile(dd, 0.9)].mean(0))
    k = len(verts)
    n = len(row0)
    for i in range(n):
        verts += [tuple(row0[i]), tuple(row1[i])]
    for i in range(n - 1):
        a_, b_ = k + 2 * i, k + 2 * i + 2
        faces.append((a_, b_, b_ + 1, a_ + 1))
        u0, u1 = i / (n - 1), (i + 1) / (n - 1)
        uvs.append([(u0, 0), (u1, 0), (u1, 1), (u0, 1)])
    return n, verts


def lash_cards(lashes, eyes, img):
    """Builds lash cards from the strand lashes: per eye and lid a strip from the strands' roots to their tips, its
    keys and bone weights from the nearest strand point; returns the new object."""
    mw = lashes.matrix_world
    P = np.array([v.co[:] for v in lashes.data.vertices])
    E = np.array([v.co[:] for v in eyes.data.vertices])
    verts, faces, uvs = [], [], []
    for side in (1, -1):
        e = E[E[:, 0] * side > 0]
        c = e.mean(0)
        own = P[P[:, 0] * side > 0]
        for lid in (1, -1):
            q = own[(own[:, 2] - c[2]) * lid > 0]
            if len(q) < LASH_BINS * 4:
                continue
            ang = np.arctan2(q[:, 2] - c[2], (q[:, 0] - c[0]) * side)
            d = np.linalg.norm(q - c, axis=1)
            n, verts = add_lash_card(ang, d, faces, q, uvs, verts)
    me = bpy.data.meshes.new('lash_cards')
    me.from_pydata(verts, [], faces)
    uv = me.uv_layers.new(name='UVMap')
    for f, quad in zip(me.polygons, uvs):
        for li, (u, v) in zip(f.loop_indices, quad):
            uv.data[li].uv = (u, v)
    ob = bpy.data.objects.new('lash_cards', me)
    bpy.context.scene.collection.objects.link(ob)
    ob.matrix_world = mw
    ob.parent = lashes.parent
    ob.matrix_parent_inverse = lashes.matrix_parent_inverse.copy()
    mat = bpy.data.materials.new('lash_cards')
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
    tex = nt.nodes.new('ShaderNodeTexImage')
    tex.image = img
    nt.links.new(tex.outputs['Color'], bsdf.inputs[BASE_COLOUR])
    nt.links.new(tex.outputs['Alpha'], bsdf.inputs['Alpha'])
    bsdf.inputs['Roughness'].default_value = 1.0
    bsdf.inputs['Specular IOR Level'].default_value = 0.0
    mat.blend_method = 'BLEND'
    me.materials.append(mat)
    follow_lashes(P, lashes, ob, verts)
    return ob


def flatten_skin():
    """Bakes a material's flat colour and painted picture, mixed by the picture's alpha, into one picture: a glTF base
    colour is one picture, and the mix alone reads the unpainted skin as black."""
    for m in bpy.data.materials:
        if not (m and m.use_nodes):
            continue
        nt = m.node_tree
        bs = next((n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED'), None)
        mix = bs and bs.inputs[BASE_COLOUR].is_linked and bs.inputs[BASE_COLOUR].links[0].from_node
        if not mix or mix.type != 'MIX' or not mix.inputs['B'].is_linked or mix.inputs['A'].is_linked:
            continue
        tex = mix.inputs['B'].links[0].from_node
        if tex.type != 'TEX_IMAGE' or not tex.image:
            continue
        im = tex.image
        w, h = im.size
        px = np.empty(w * h * 4, np.float32)
        im.pixels.foreach_get(px)
        px = px.reshape(-1, 4)
        lin = np.array(mix.inputs['A'].default_value[:3], np.float32)
        flat = np.where(lin <= 0.0031308, 12.92 * lin, 1.055 * np.power(lin, 1 / 2.4) - 0.055)
        al = px[:, 3:4]
        px[:, :3] = px[:, :3] * al + flat * (1 - al)
        px[:, 3] = 1.0
        out = bpy.data.images.new(im.name + '_flat', w, h, alpha=False)
        out.pixels.foreach_set(px.ravel())
        out.pack()
        tex.image = out
        nt.links.new(tex.outputs['Color'], bs.inputs[BASE_COLOUR])
        nt.nodes.remove(mix)


def total():
    """Triangles of every mesh shown."""
    return sum(tris_of(o) for o in bpy.data.objects if o.type == 'MESH' and not o.hide_render)


def shape_to(budget, cut, body, others):
    """Thins the body below the head and the others whole so the whole model lands under budget; returns the head's
    largest move."""
    over = total() - budget
    if over <= 0:
        return 0.0
    head_t = sum(
        len(p.vertices) - 2
        for p in body.data.polygons
        if min((body.matrix_world @ body.data.vertices[i].co).z for i in p.vertices) >= cut
    )
    pool = [(body, tris_of(body) - head_t)] + [(o, tris_of(o)) for o in others]
    room = sum(t for _, t in pool)
    keep = max(0.05, (room - over * 1.04) / room)
    moved = 0.0
    for o, t in pool:
        whole = tris_of(o)
        if o is body:
            moved = thin(o, (head_t + t * keep) / whole, cut)
        elif whole > 200:
            thin(o, keep)
    return moved


def export(path):
    """Writes the scene's shown meshes and rig as a GLB with skins and shape keys."""
    bpy.ops.export_scene.gltf(
        filepath=os.path.abspath(path),
        export_format='GLB',
        use_visible=True,
        export_skins=True,
        export_animations=False,
        export_apply=False,
        export_yup=True,
        export_morph_normal=False,
        export_try_sparse_sk=True,
    )


def parse(argv):
    """Reads the command line into its parts."""
    if len(argv) < 3:
        print(__doc__)
        sys.exit(2)
    flag = {argv[i]: argv[i + 1] for i in range(3, len(argv) - 1) if argv[i].startswith('--')}
    return (
        argv[0],
        argv[1],
        argv[2],
        flag.get('--name', 'person'),
        int(flag.get('--pc', PC_TRIS)),
        int(flag.get('--phone', PHONE_TRIS)),
    )


def make_tier(budget, meshes, name, out, rep, tier):
    body = bpy.data.objects['body']
    cut = head_cut(body)
    moved = 0.0
    if tier == 'phone' and 'lashes' in bpy.data.objects:
        lashes = bpy.data.objects['lashes']
        col = np.array([0.08, 0.05, 0.04])
        for m in lashes.data.materials:
            bs = m and m.use_nodes and next((n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
            if bs:
                col = np.array(bs.inputs[BASE_COLOUR].default_value[:3])
        img = lash_picture(os.path.join(out, name + '.lash-card.png'), col)
        lc = lash_cards(lashes, bpy.data.objects['eyes'], img)
        print('persontiers: lash cards', len(lc.data.vertices), 'points', len(lc.data.polygons), 'quads')
        lashes.hide_render = lashes.hide_viewport = True
        lashes.hide_set(True)
    if budget:
        others = [o for o in meshes if o is not body and o.name not in WHOLE and not o.hide_render]
        if tier == 'pc':
            others = [o for o in others if o.name != 'lashes']
        moved = shape_to(budget, cut, body, others)
    path = os.path.join(out, name + ('.glb' if tier == 'original' else '.%s.glb' % tier))
    export(path)
    rep['versions'][tier] = {
        'file': os.path.basename(path),
        'triangles': total(),
        'budget': budget,
        'head_moved_m': round(float(moved), 7),
        'lash_cards': tier == 'phone',
    }
    print('persontiers: %s %d triangles%s' % (tier, total(), '' if not budget else ' (budget %d)' % budget))


def main(argv):
    """Makes and writes the three versions."""
    blend, bestf, out, name, pc, phone = parse(argv)
    for f in (blend, bestf):
        if not os.path.exists(f):
            print('persontiers: no file %s' % f)
            return 2
    os.makedirs(out, exist_ok=True)
    best = {k: v for k, v in json.load(open(bestf)).items() if k.startswith(TUNED)}
    rep = {'versions': {}}
    for tier, budget in (('original', None), ('pc', pc), ('phone', phone)):
        bpy.ops.wm.open_mainfile(filepath=os.path.abspath(blend))
        bpy.ops.file.make_paths_absolute()
        meshes = [o for o in bpy.data.objects if o.type == 'MESH']
        for o in meshes:
            fold_dials(o, best)
        for o in meshes:
            if not o.data.shape_keys:
                o.hide_render = o.hide_viewport = True
                o.hide_set(True)
        meshes = [o for o in meshes if o.data.shape_keys]
        flatten_skin()
        make_tier(budget, meshes, name, out, rep, tier)
    fails = [
        '%s: %d triangles over %d' % (t, r['triangles'], r['budget'])
        for t, r in rep['versions'].items()
        if r['budget'] and r['triangles'] > r['budget']
    ]
    fails += [
        '%s: a head point moved %.6f m' % (t, r['head_moved_m'])
        for t, r in rep['versions'].items()
        if r['head_moved_m'] > HEAD_EPS
    ]
    rep['pass'], rep['fails'] = not fails, fails
    json.dump(rep, open(os.path.join(out, name + '.tiers.json'), 'w'), indent=1)
    print('persontiers: %s' % ('PASS' if not fails else 'FAIL: ' + '; '.join(fails)))
    return 0 if not fails else 3


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
