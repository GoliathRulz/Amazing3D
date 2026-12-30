"""Eye paint check: no painted eye is left on the skin round a built eye (L918).

The carve is painted from the art sheets, so the art's drawn eye (its white, its glow, its pupil ring) stays on the skin
wherever the built eye does not cover it exactly. For each built eye (a mesh named for an eye, not a pupil, iris, lid,
brow or shine), the skin points in a ring round it (`--ring` times the eye's own radius, from its middle) are read for
the colour the skin's texture gives them. A point is eye paint when it is much brighter than the ring's own middle
colour (`--lum`, 0 to 1), or within `--tol` of a colour the built eye shows (its own and its iris's, read on the side
facing its pupil) and nearer that than to the skin's own colour. More than `--share` of the ring fails. The points read
are the posed ones: a skinned body's own points are its bind pose, which can sit away from the eyes.
Calibrated against close-up renders with the built eyes hidden: it fails where the art's eye shows round the built one
and passes plain fur, white stripes and glossy skin. EYEPAINT_DEBUG=1 prints where the hits are.

Usage: $BPY tools/eyepaint.py -- model.glb [--ring 1.15,2.6] [--outer 5] [--outer-share 0.04] [--outer-dark 0.025]
           [--dark 0.35] [--lum 0.3] [--tol 0.22] [--share 0.04] [--hue 0.08] [--view-share 0.04] [--no-view]
           [--png out.png] [--visible out.npz] [--from left|right]

Flow: read the skin colours under each eye's ring, then a second, wider ring for a painted eye further out, then a front
render with and without the built eyes for paint left in view.
Works with: rig/creature.py `paint_flat` with `"eye_ok": true` (L917) to cover a painted eye, eyespec.py and eyetrace.py
to move a built eye onto the painted one, tools/eyesockets.py to turn painted eyes to sockets before the paint,
tools/eyegate.py and tools/eyeart.py (L1202), which read its --visible picture.
"""

import sys
import os
import bpy
import numpy as np
from mathutils import Vector

BASE_COLOUR = 'Base Color'


a = sys.argv[sys.argv.index('--') + 1 :]
src = a[0]


def flag(n, d):
    return type(d)(a[a.index(n) + 1]) if n in a else d


r0, r1 = (float(x) for x in flag('--ring', '1.15,2.6').split(','))
dlum, tol, share, png = flag('--lum', 0.3), flag('--tol', 0.22), flag('--share', 0.04), flag('--png', '')
hue = flag('--hue', 0.08)
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
SIDE = flag('--from', '')
if SIDE not in ('', 'left', 'right'):
    print('eyepaint: --from takes left or right')
    sys.exit(2)
if SIDE:
    from mathutils import Matrix

    for o in [o for o in bpy.data.objects if o.parent is None]:
        o.matrix_world = Matrix.Rotation(np.pi / 2 * (-1 if SIDE == 'left' else 1), 4, 'Z') @ o.matrix_world
    bpy.context.view_layer.update()
ms = [o for o in bpy.data.objects if o.type == 'MESH']
NOT = ('pupil', 'iris', 'lid', 'brow', 'shine', 'glint', 'lash', 'socket', 'goggle', 'spectacle', 'lens')
eyes = [o for o in ms if 'eye' in o.name.lower() and not any(k in o.name.lower() for k in NOT)]
skin = sorted(
    [
        o
        for o in ms
        if o not in eyes
        and 'eye' not in o.name.lower()
        and not any(k in o.name.lower() for k in NOT + ('fire', 'fluid'))
        and not o.name.lower().startswith('prop')
    ],
    key=lambda o: -len(o.data.vertices),
)
if not eyes or not skin:
    print('eyepaint: no built eyes or no skin, nothing to check')
    sys.exit(0)
UNREAD = []


def picture_behind(b, img):
    if b and b.inputs[BASE_COLOUR].is_linked:
        todo, seen = [b.inputs[BASE_COLOUR].links[0].from_node], set()
        while todo and img is None:
            nd = todo.pop(0)
            if nd.name in seen:
                continue
            seen.add(nd.name)
            if nd.type == 'TEX_IMAGE' and nd.image is not None:
                img = nd.image
                break
            todo += [l.from_node for i in nd.inputs if i.is_linked for l in i.links]
    return img


def skin_samples(o):
    """Each skin point's world place and texture colour, from the first picture the base colour reads."""
    m = o.active_material
    b = next((n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None) if m and m.use_nodes else None
    img = None
    img = picture_behind(b, img)
    me = o.data
    uv = me.uv_layers.active
    P = world_points(o)
    if img is None or uv is None:
        if b and b.inputs[BASE_COLOUR].is_linked:
            UNREAD.append(o.name)
        base = np.array(b.inputs[BASE_COLOUR].default_value[:3]) if b else np.array([0.5, 0.5, 0.5])
        col = np.tile(
            np.array(me.attributes['COLOR_0'].data[0].color[:3]) if 'COLOR_0' in me.attributes else base, (len(P), 1)
        )
        return P, col
    W, H = img.size
    px = np.array(img.pixels[:]).reshape(H, W, 4)[:, :, :3]
    UV = np.zeros((len(me.vertices), 2))
    for poly in me.polygons:
        for li in poly.loop_indices:
            UV[me.loops[li].vertex_index] = uv.data[li].uv
    x = np.clip((UV[:, 0] % 1.0) * (W - 1), 0, W - 1).astype(int)
    y = np.clip((UV[:, 1] % 1.0) * (H - 1), 0, H - 1).astype(int)
    col = px[y, x]
    return P, col


dg = bpy.context.evaluated_depsgraph_get()


def world_points(o):
    """The posed points of a mesh: a skinned mesh's own points are its bind pose, which can sit far from the eyes."""
    e = o.evaluated_get(dg)
    me = e.to_mesh()
    P = np.array([(o.matrix_world @ v.co)[:] for v in me.vertices])
    e.to_mesh_clear()
    return P


S = [skin_samples(o) for o in skin]
P = np.concatenate([s[0] for s in S])
C = np.concatenate([s[1] for s in S])
FAR = []
if SIDE:
    far = [e for e in eyes if world_points(e)[:, 1].mean() > np.mean([world_points(o)[:, 1].mean() for o in eyes])]
    FAR = [world_points(e) for e in far]
    for e in far:
        ms.remove(e)
        eyes.remove(e)
        bpy.data.objects.remove(e)
lum = C @ np.array([0.299, 0.587, 0.114])
bad = []
report = []
for e in eyes:
    V = world_points(e)
    c = V.mean(0)
    r = float(np.linalg.norm(V - c, axis=1).max())
    d = np.linalg.norm(P - c, axis=1)
    ring = (d > r0 * r) & (d < r1 * r)
    if ring.sum() < 20:
        report.append('%s: %d skin points in its ring, not judged' % (e.name, int(ring.sum())))
        continue
    mid = np.median(C[ring], 0)
    mlum = float(np.median(lum[ring]))
    near = [
        o
        for o in ms
        if o is not e
        and any(k in o.name.lower() for k in ('pupil', 'iris'))
        and np.linalg.norm(world_points(o).mean(0) - c) < r
    ]
    pu = [o for o in near if 'pupil' in o.name.lower()]
    n = world_points(pu[0]).mean(0) - c if pu else np.array([0.0, -1.0, 0.0])
    n = n / (np.linalg.norm(n) or 1.0)
    refs = []
    for o in [e] + [o for o in near if 'iris' in o.name.lower()]:
        Po, Co = skin_samples(o)
        Po = np.asarray(Po)
        oc = Po.mean(0)
        front = ((Po - c) @ n) > 0.3 * float(np.linalg.norm(Po - oc, axis=1).max())
        if front.sum():
            refs.append(np.median(Co[front], 0))
    refs = [
        q for q in refs if np.linalg.norm(q - mid) > 2 * tol * 0.75
    ]
    ec = refs[0] if refs else None
    chr_ = C / np.maximum(C.sum(1, keepdims=True), 1e-6)
    chm_ = mid / max(float(mid.sum()), 1e-6)
    hl = ring & (lum > mlum + dlum) & (np.linalg.norm(chr_ - chm_, axis=1) > hue)
    hc = np.zeros(len(P), bool)
    for q in refs:
        dq = np.linalg.norm(C - q, axis=1)
        hc |= ring & (dq < tol) & (dq < 0.5 * np.linalg.norm(C - mid, axis=1))
    hit = hl | hc
    sh = float(hit.sum()) / float(ring.sum())
    report.append(
        '%s: %.1f%% of %d ring points look like eye paint (bright %.1f%%, eye colour %.1f%%; ring %s, eye %s)'
        % (
            e.name,
            100 * sh,
            int(ring.sum()),
            100 * hl.sum() / ring.sum(),
            100 * hc.sum() / ring.sum(),
            mid.round(2).tolist(),
            None if ec is None else ec.round(2).tolist(),
        )
    )
    if sh > share:
        bad.append((e.name, sh, P[hit].mean(0)))
    o1 = flag('--outer', 5.0)
    osh = flag('--outer-share', 0.04)
    odk = flag('--outer-dark', 0.025)
    dk = flag('--dark', 0.35)
    outer = (d > r1 * r) & (d < o1 * r)
    for e2 in eyes:
        if e2 is e:
            continue
        V2 = world_points(e2)
        c2 = V2.mean(0)
        r2 = float(np.linalg.norm(V2 - c2, axis=1).max())
        outer &= np.linalg.norm(P - c2, axis=1) > r1 * r2
    for V2 in FAR:
        c2 = V2.mean(0)
        outer &= np.linalg.norm(P - c2, axis=1) > r1 * float(np.linalg.norm(V2 - c2, axis=1).max())
    if outer.sum() >= 40:
        ho = np.zeros(len(P), bool)
        for q in refs:
            dq = np.linalg.norm(C - q, axis=1)
            ho |= outer & (dq < tol) & (dq < 0.5 * np.linalg.norm(C - mid, axis=1))
        hd = outer & (lum < dk * mlum)
        so = float((ho | hd).sum()) / float(outer.sum())
        sc_ = float(ho.sum()) / float(outer.sum())
        sd_ = float(hd.sum()) / float(outer.sum())
        report.append(
            '%s: %.1f%% of %d points out to %.0f eye radii look like a second painted eye (eye colour %.1f%%, pupil-dark %.1f%%)'
            % (e.name, 100 * so, int(outer.sum()), o1, 100 * ho.sum() / outer.sum(), 100 * hd.sum() / outer.sum())
        )
        if hd.sum():
            Q_ = P[hd]
            spread_ = float(np.linalg.norm(Q_ - Q_.mean(0), axis=1).max()) / r
            if spread_ > 1.5:
                sd_ = 0.0
        if ho.sum():
            Q_ = P[ho]
            spread_ = float(np.linalg.norm(Q_ - Q_.mean(0), axis=1).max()) / r
            if spread_ > 1.5:
                sc_ = 0.0
        if sc_ > osh or sd_ > odk:
            bad.append((e.name + ' (second eye)', so, P[ho | hd].mean(0)))
    if os.environ.get('EYEPAINT_DEBUG'):
        for nm, hh in (('bright', hl), ('colour', hc)):
            if hh.sum():
                q = P[hh] - c
                print(
                    '  dbg %s %s n=%d off/r mean %s, dist/r %.2f..%.2f, cols %s'
                    % (
                        e.name,
                        nm,
                        hh.sum(),
                        (q.mean(0) / r).round(2).tolist(),
                        (np.linalg.norm(q, axis=1) / r).min(),
                        (np.linalg.norm(q, axis=1) / r).max(),
                        np.median(C[hh], 0).round(2).tolist(),
                    )
                )
vwarn = []
if '--no-view' not in a:
    vshare = flag('--view-share', 0.04)
    vr1 = flag('--view-ring', 1.8)
    eyeall = [o for o in ms if any(k in o.name.lower() for k in ('eye', 'pupil', 'iris', 'lid', 'shine', 'glint'))]
    EC = [(e, world_points(e)) for e in eyes]
    cen = np.array([V.mean(0) for _, V in EC])
    Rr = [float(np.linalg.norm(V - V.mean(0), axis=1).max()) for _, V in EC]
    vc = Vector(cen.mean(0))
    vsz = max(float(np.ptp(cen[:, 0])) + 8 * max(Rr), 10 * max(Rr))
    RES = 400
    sc = bpy.context.scene
    sc.render.engine = 'CYCLES'
    sc.cycles.samples = 12
    sc.render.resolution_x = sc.render.resolution_y = RES
    sc.view_settings.view_transform = 'Standard'
    w = bpy.data.worlds.new('w')
    w.use_nodes = True
    w.node_tree.nodes['Background'].inputs[1].default_value = 1.0
    w.node_tree.nodes['Background'].inputs[0].default_value = (1, 1, 1, 1)
    sc.world = w
    for o in list(sc.objects):
        if o.type in ('LIGHT', 'CAMERA'):
            bpy.data.objects.remove(o)
    cam = bpy.data.cameras.new('c')
    cam.type = 'ORTHO'
    cam.ortho_scale = vsz
    co = bpy.data.objects.new('c', cam)
    sc.collection.objects.link(co)
    co.location = vc + Vector((0, -3, 0))
    co.rotation_euler = (vc - co.location).to_track_quat('-Z', 'Y').to_euler()
    sc.camera = co
    for mt in bpy.data.materials:
        bs = next((n for n in mt.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None) if mt.use_nodes else None
        if bs is None:
            continue
        for k, v in (
            ('Specular IOR Level', 0.0),
            ('Roughness', 1.0),
            ('Transmission Weight', 0.0),
            ('Coat Weight', 0.0),
            ('Sheen Weight', 0.0),
        ):
            if k in bs.inputs and not bs.inputs[k].is_linked:
                bs.inputs[k].default_value = v
            elif k in bs.inputs:
                for l in list(bs.inputs[k].links):
                    mt.node_tree.links.remove(l)
                bs.inputs[k].default_value = v
    import tempfile
    from PIL import Image as _I

    td = tempfile.mkdtemp()
    pics = []
    for k, hide in enumerate((False, True)):
        for o in eyeall:
            o.hide_render = hide
        sc.render.filepath = os.path.join(td, '%d.png' % k)
        bpy.ops.render.render(write_still=True)
        pics.append(np.asarray(_I.open(sc.render.filepath).convert('RGB')).astype(float) / 255)
    for o in eyeall:
        o.hide_render = False
    if '--visible' in a:
        mg = bpy.data.materials.new('mg')
        mg.use_nodes = True
        nt = mg.node_tree
        nt.nodes.clear()
        em = nt.nodes.new('ShaderNodeEmission')
        em.inputs[0].default_value = (1, 0, 1, 1)
        nt.links.new(em.outputs[0], nt.nodes.new('ShaderNodeOutputMaterial').inputs[0])
        kept = []
        for o in eyeall:
            if any(k_ in o.name.lower() for k_ in ('lid', 'lash', 'brow')):
                continue
            for sl in o.material_slots:
                kept.append((sl, sl.material))
                sl.material = mg
        sc.render.filepath = os.path.join(td, 'v.png')
        bpy.ops.render.render(write_still=True)
        for sl, mt in kept:
            sl.material = mt
        Q = np.asarray(_I.open(sc.render.filepath).convert('RGB')).astype(float) / 255
        BB = np.concatenate(
            [world_points(o) for o in ms if not o.name.startswith('Icosphere')]
        )
        np.savez(
            a[a.index('--visible') + 1],
            seen=(Q[..., 0] > 0.8) & (Q[..., 1] < 0.2) & (Q[..., 2] > 0.8),
            metres=vsz / RES,
            mid=np.array(vc)[[0, 2]],
            eyes=cen[:, [0, 2]],
            r=np.array(Rr),
            names=[e.name for e in eyes],
            low=BB.min(0),
            high=BB.max(0),
        )
    A_, B_ = pics
    same = np.abs(A_ - B_).max(2) < 0.04
    Lb = B_ @ np.array([0.299, 0.587, 0.114])
    yy, xx = np.mgrid[0:RES, 0:RES]
    ppm = RES / vsz
    for (e, _V), c3, r in zip(EC, cen, Rr):
        u = RES / 2 + (c3[0] - vc[0]) * ppm
        v = RES / 2 - (c3[2] - vc[2]) * ppm
        d = np.hypot(xx - u, yy - v) / (r * ppm)
        cov = ~same & (d < 1.6)
        ring = same & (d < vr1) & (np.abs(B_ - 1).max(2) > 0.02)
        if ring.sum() < 50:
            report.append('%s: front view, %d skin pixels round it, not judged' % (e.name, int(ring.sum())))
            continue
        mL = float(np.median(Lb[ring]))
        mC = np.median(B_[ring], 0)
        ecol = np.median(A_[cov], 0) if cov.sum() > 20 else None
        hb = ring & (Lb > mL + dlum)
        hit = hb.copy()
        if ecol is not None and np.linalg.norm(ecol - mC) > 2 * tol * 0.75:
            dq = np.linalg.norm(B_ - ecol, axis=2)
            hit |= ring & (dq < tol) & (dq < 0.5 * np.linalg.norm(B_ - mC, axis=2))
        sh = float(hit.sum()) / float(ring.sum())
        report.append(
            '%s: front view %.1f%% of %d skin pixels round it look like eye paint (bright %.1f%%, eye colour %.1f%%)'
            % (e.name, 100 * sh, int(ring.sum()), 100 * hb.sum() / ring.sum(), 100 * (hit & ~hb).sum() / ring.sum())
        )
        if sh > vshare:
            vwarn.append('%s %.0f%%' % (e.name, 100 * sh))
    try:
        _I.fromarray((np.concatenate([A_, B_], 1) * 255).astype(np.uint8)).save(png) if png else None
    except Exception as why:
        print('eyepaint: the picture for --png could not be written: %s' % why)
name = 'eyepaint: ' + src.split('/')[-1]
ring_unread = [n for n in UNREAD if n in [o.name for o in skin]]
if ring_unread:
    print(
        name
        + ': FAIL could not read the skin picture of '
        + ', '.join(sorted(set(ring_unread)))
        + ' (L924: the check cannot judge it, so it fails)'
    )
    sys.exit(1)
if vwarn:
    print(
        name
        + ': WARN painted eye may show beside a built eye from the front: '
        + ', '.join(vwarn)
        + ' (look at the --png picture with and without the eyes, L918)'
    )
if bad:
    print(
        name
        + ': FAIL '
        + '; '.join(
            '%s has painted eye on the skin round it, %.0f%% of its ring, about %s'
            % (n, 100 * s, [round(float(v), 3) for v in p])
            for n, s, p in bad
        )
        + ' (L918: cover it with a paint_flat that moves with the eye, or put the built eye on the painted one)'
    )
    for t in report:
        print('  ' + t)
    sys.exit(1)
print(name + ': pass (' + '; '.join(report) + ')')
