import bpy
import sys
import os
import json
import math
import re
import numpy as np
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import artmeasure as AM
from PIL import Image, ImageDraw

a = sys.argv[sys.argv.index('--') + 1 :] if '--' in sys.argv else sys.argv[1:]
src, out = a[0], a[1]
os.makedirs(out, exist_ok=True)


def opt(n, d=None):
    return a[a.index(n) + 1] if n in a else d


ART = {}
if '--art' in a:
    for t in a[a.index('--art') + 1 :]:
        if t.startswith('--'):
            break
        k, v = t.split('=', 1)
        ART[k] = v
TOL = float(opt('--tol', 0.05))
HTOL = float(opt('--hand-tol', 0.05))
HIDE = opt('--hide')
TURN = {
    'front': 0.0,
    'side': 90.0,
}
if '--turn' in a:
    for t in a[a.index('--turn') + 1 :]:
        if t.startswith('--'):
            break
        k, v = t.split('=', 1)
        TURN[k] = float(v)
if 'front' not in ART:
    raise SystemExit('limbcheck: --art front=... is needed')

bpy.ops.wm.read_factory_settings(use_empty=True)
for o_ in list(bpy.data.objects):
    bpy.data.objects.remove(o_, do_unlink=True)
bpy.ops.import_scene.gltf(filepath=os.path.abspath(src))
sc = bpy.context.scene
for o in list(sc.objects):
    if o.animation_data:
        o.animation_data.action = None
    if o.type == 'ARMATURE':
        for pb in o.pose.bones:
            pb.location = (0, 0, 0)
            pb.rotation_quaternion = (1, 0, 0, 0)
            pb.rotation_euler = (0, 0, 0)
            pb.scale = (1, 1, 1)
shapes_ = {pb.custom_shape for o in sc.objects if o.type == 'ARMATURE' for pb in o.pose.bones if pb.custom_shape}
for o in list(sc.objects):
    if o in shapes_ or (o.type == 'MESH' and HIDE and re.search(HIDE, o.name)):
        bpy.data.objects.remove(o, do_unlink=True)
bpy.context.view_layer.update()
arm = next((o for o in sc.objects if o.type == 'ARMATURE'), None)
if arm is None:
    print('limbcheck: does not apply: no skeleton in ' + src)
    sys.exit(2)
B = {b.name: (arm.matrix_world @ b.head_local, arm.matrix_world @ b.tail_local) for b in arm.data.bones}
dg = bpy.context.evaluated_depsgraph_get()
lo = Vector((1e9,) * 3)
hi = Vector((-1e9,) * 3)
for o in sc.objects:
    if o.type != 'MESH':
        continue
    me = o.evaluated_get(dg).to_mesh()
    for v in me.vertices:
        p = o.matrix_world @ v.co
        lo = Vector(map(min, lo, p))
        hi = Vector(map(max, hi, p))
    o.evaluated_get(dg).to_mesh_clear()
HANDV = {
    'L': [],
    'R': [],
}
for o in sc.objects:
    if o.type != 'MESH' or not o.vertex_groups:
        continue
    gs = {}
    for g in o.vertex_groups:
        m_ = re.match(r'^(hand|palm|finger|thumb)\w*?\.?([LR])$', g.name)
        if m_:
            gs[g.index] = m_.group(2)
    if not gs:
        continue
    for v in o.data.vertices:
        for ge in v.groups:
            if ge.group in gs and ge.weight >= 0.5:
                HANDV[gs[ge.group]].append(o.matrix_world @ v.co)
                break
PX = 1200
sc.render.engine = 'CYCLES'
sc.cycles.device = 'CPU'
sc.cycles.samples = 16
sc.cycles.use_denoising = False
wd = bpy.data.worlds.new('w')
sc.world = wd
wd.use_nodes = True
bg = wd.node_tree.nodes.get('Background')
bg.inputs[0].default_value = (1, 1, 1, 1)
bg.inputs[1].default_value = 1.0
sc.view_settings.view_transform = 'Standard'
sc.render.film_transparent = True
sc.render.resolution_x = sc.render.resolution_y = PX
cam = bpy.data.cameras.new('c')
cam.type = 'ORTHO'
co = bpy.data.objects.new('c', cam)
sc.collection.objects.link(co)
sc.camera = co
mid = (lo + hi) / 2
ext = hi - lo
RGT = {}
for v in [v for v in ('front', 'side') if v in ART]:
    t_ = math.radians(TURN[v])
    d = Vector((math.sin(t_), -math.cos(t_), 0))
    rg = (-d).cross(Vector((0, 0, 1))).normalized()
    RGT[v] = rg
    cam.ortho_scale = max(ext.z, ext.x, ext.y) * 1.08
    co.location = mid + d * 20
    co.rotation_euler = (-d).to_track_quat('-Z', 'Y').to_euler()
    pre = os.path.join(out, 'lc-shot')
    sc.render.filepath = os.path.abspath(pre + '-' + v + '.png')
    bpy.ops.render.render(write_still=True)
    json.dump(
        {'view': v, 'mpp': cam.ortho_scale / PX, 'w': PX, 'h': PX, 'c': [mid.dot(rg), mid.z], 'turn': TURN[v]},
        open(pre + '-' + v + '.json', 'w'),
    )


def hv(p, view):
    return (p.dot(RGT[view]), p.z)


def unit(x, z):
    L = math.hypot(x, z) or 1.0
    return x / L, z / L


def run_ends(mask, shot, p, q):
    """the run of the figure along p-q that holds its middle: (metres, touches p's end, touches q's end, p-side end, q-side end)"""
    (u0, v0), (u1, v1) = shot.to_px(*p), shot.to_px(*q)
    n = int(max(abs(u1 - u0), abs(v1 - v0))) + 1
    us = np.round(np.linspace(u0, u1, n)).astype(int)
    vs = np.round(np.linspace(v0, v1, n)).astype(int)
    ok = (us >= 0) & (us < mask.shape[1]) & (vs >= 0) & (vs < mask.shape[0])
    on = np.zeros(n, bool)
    on[ok] = mask[vs[ok], us[ok]]
    m = n // 2
    if not on[m]:
        return 0.0, False, False, None, None
    a = m
    while a > 0 and on[a - 1]:
        a -= 1
    b = m
    while b < n - 1 and on[b + 1]:
        b += 1
    L = math.hypot(q[0] - p[0], q[1] - p[1])
    f = lambda i: (p[0] + (q[0] - p[0]) * i / max(1, n - 1), p[1] + (q[1] - p[1]) * i / max(1, n - 1))
    return (b - a + 1) * L / max(1, n - 1), a == 0, b == n - 1, f(a), f(b)


def line_across(mask, shot, c, dvec, reach):
    nx, nz = -dvec[1], dvec[0]
    p, q = (c[0] - nx * reach, c[1] - nz * reach), (c[0] + nx * reach, c[1] + nz * reach)
    return run_ends(mask, shot, p, q), (p, q)


def hand_region(rgb, mask, shot, W, dvec, R, seed_c, ref=None):
    """the hand as a region of its own colour, not a line: the figure's pixels within R of the wrist, beyond the wrist line
    (at right angles to wrist->fingertip), whose colour is the hand's (chroma within 0.045, brightness 0.5 to 1.7 times;
    the reference is the median of the model's pixels around the palm's middle `seed_c`), the piece joined to that middle.
    A dark cuff, a sleeve, trousers behind the hand all fall away, so the side view gives the hand's thickness. Returns
    (length along the hand, width across it, area m2, reference colour, clipped) - clipped when the piece reaches the
    disc's edge (the colour runs on into a bare arm or a leg: not measurable here)."""
    from scipy import ndimage

    H_, W_ = mask.shape
    vv, uu = np.mgrid[0:H_, 0:W_]
    x = shot.c[0] + (uu - shot.W / 2) * shot.mpp
    z = shot.c[1] - (vv - shot.H / 2) * shot.mpp
    t = (x - W[0]) * dvec[0] + (z - W[1]) * dvec[1]
    s = -(x - W[0]) * dvec[1] + (z - W[1]) * dvec[0]
    rr = np.hypot(x - W[0], z - W[1])
    near = mask & (np.hypot(x - seed_c[0], z - seed_c[1]) < 0.03)
    c = rgb[:, :, :3].astype(float)
    sm = c.sum(2) + 1e-6
    ch_ = c / sm[:, :, None]
    if ref is None:
        if not near.any():
            return 0.0, 0.0, 0.0, None, False
        ref = np.median(c[near], 0)
    rc = ref / (ref.sum() + 1e-6)
    rb = ref.sum()
    like = mask & (np.abs(ch_ - rc).max(2) < 0.045) & (sm > 0.5 * rb) & (sm < 1.7 * rb)
    reg = like & (t > -0.01) & (rr < R)
    lab, _ = ndimage.label(reg)
    ids = [i for i in np.unique(lab[reg & (np.hypot(x - seed_c[0], z - seed_c[1]) < 0.05)]) if i]
    if not ids:
        return 0.0, 0.0, 0.0, ref, False
    piece = np.isin(lab, ids)
    if piece.sum() * shot.mpp**2 < 2e-4:
        return 0.0, 0.0, 0.0, ref, False
    clipped = bool((piece & (rr > 0.95 * R)).any())
    PIECES.append(piece)
    return (
        float(t[piece].max() - max(0.0, t[piece].min())),
        float(s[piece].max() - s[piece].min()),
        float(piece.sum() * shot.mpp**2),
        ref,
        clipped,
    )


PIECES = []
HANDPX = {}
rows = []
fails = []
skipped = []
draw = {}
for view in [v for v in ('front', 'side') if v in ART]:
    shot = AM.Shot(os.path.join(out, 'lc-shot-' + view))
    A_ = np.asarray(Image.open(ART[view]).convert('RGBA'))
    fit = AM.fit_art(A_, shot)
    _, fit = AM.slide(fit, shot)
    artm = fit[1]
    artc = fit[0]
    mm = shot.mask
    draw[view] = (artm, mm, shot, [])
    for sd in ('L', 'R'):
        ch = {
            k: B.get(k + '.' + sd) or B.get(k + sd)
            for k in ('upperarm', 'forearm', 'hand', 'palm_1', 'finger2_4', 'finger2_3')
        }
        ch['upperarm'] = (
            ch['upperarm'] or B.get('upper_arm.' + sd) or B.get('upper_arm' + sd)
        )
        if not ch['upperarm'] or not ch['forearm']:
            continue
        segs = [('upper arm', ch['upperarm'])] + [('forearm', ch['forearm'])] if view == 'front' else []
        for nm, (h_, t_) in segs:
            p0, p1 = hv(h_, view), hv(t_, view)
            dvec = unit(p1[0] - p0[0], p1[1] - p0[1])
            L = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
            for f in (0.3, 0.5, 0.7):
                c = (p0[0] + (p1[0] - p0[0]) * f, p0[1] + (p1[1] - p0[1]) * f)
                (wa, ea0, ea1, pa0, pa1), ln = line_across(artm, shot, c, dvec, 0.35)
                (wm, em0, em1, pm0, pm1), _ = line_across(mm, shot, c, dvec, 0.35)
                if wa <= 0 or wm <= 0:
                    skipped.append('%s %s %s %.0f%%: the line is off the figure' % (view, sd, nm, 100 * f))
                    continue
                inner = (
                    abs(ch['upperarm'][0].x) - 0.02
                )
                body = (
                    any(e for e in (ea0, ea1, em0, em1))
                    or min(abs(pa0[0]), abs(pa1[0]), abs(pm0[0]), abs(pm1[0])) < inner
                )
                if body:
                    skipped.append(
                        '%s %s %s %.0f%%: the arm lies against the body there (art %.3f, model %.3f m)'
                        % (view, sd, nm, 100 * f, wa, wm)
                    )
                    continue
                r = dict(
                    view=view,
                    side=sd,
                    part=nm,
                    at='%.0f%%' % (100 * f),
                    what='width',
                    art=round(wa, 4),
                    model=round(wm, 4),
                    share=round(wm / wa, 3),
                )
                rows.append(r)
                draw[view][3].append(ln)
                if abs(wm / wa - 1) > TOL:
                    fails.append(r)
        if not ch['hand']:
            continue
        W_ = hv(ch['hand'][0], view)
        tip = ch['finger2_4'] or ch['finger2_3'] or ch['palm_1'] or ch['hand']
        T_ = hv(tip[1], view)
        dvec = unit(T_[0] - W_[0], T_[1] - W_[1])
        HLm = math.hypot(T_[0] - W_[0], T_[1] - W_[1])
        if HLm < 0.01:
            continue
        R = 2.5 * HLm + 0.1
        sc_ = (W_[0] + dvec[0] * 0.5 * HLm, W_[1] + dvec[1] * 0.5 * HLm)
        lm, wm, am_, ref, cm = hand_region(shot.rgba, mm, shot, W_, dvec, R, sc_)
        la, wa, aa, _, ca = hand_region(artc, artm, shot, W_, dvec, R, sc_, ref)
        if ref is None or cm or ca or lm <= 0 or la <= 0:
            skipped.append(
                '%s %s hand: its colour does not stand apart in this view (art %s, model %s)'
                % (
                    view,
                    sd,
                    'runs on' if ca else ('found' if la > 0 else 'not found'),
                    'runs on' if cm else ('found' if lm > 0 else 'not found'),
                )
            )
            continue
        ln_len = (W_, (W_[0] + dvec[0] * la, W_[1] + dvec[1] * la))
        cc = (W_[0] + dvec[0] * 0.5 * la, W_[1] + dvec[1] * 0.5 * la)
        ln_w = (
            (cc[0] + dvec[1] * wa / 2, cc[1] - dvec[0] * wa / 2),
            (cc[0] - dvec[1] * wa / 2, cc[1] + dvec[0] * wa / 2),
        )
        if view == 'side' and HANDV[sd]:
            from scipy import ndimage

            own = np.zeros(mm.shape, bool)
            for p_ in HANDV[sd]:
                u_, v_ = shot.to_px(*hv(p_, view))
                u_, v_ = int(round(u_)), int(round(v_))
                if 0 <= v_ < own.shape[0] and 0 <= u_ < own.shape[1]:
                    own[v_, u_] = True
            k_ = max(1, int(round(0.01 / shot.mpp)))
            own = ndimage.binary_fill_holes(ndimage.binary_dilation(own, iterations=k_))
            pm_ = PIECES[-2]
            off = float((pm_ & ~own).sum()) / max(1, int(pm_.sum()))
            if off >= 0.15:
                skipped.append(
                    '%s %s hand: it lies over same-coloured armour in this view (%.0f%% of its colour piece is off the hand itself)'
                    % (view, sd, 100 * off)
                )
                continue
        HANDPX.setdefault(view, []).extend(PIECES[-2:])
        if view == 'side':
            wnm = 'thickness'
        else:
            wnm = 'width'
        for what, va, vm, l_, tl in (
            ('length', la, lm, ln_len, HTOL),
            (wnm, wa, wm, ln_w, HTOL),
            ('area', math.sqrt(aa), math.sqrt(am_), None, HTOL),
        ):
            if va <= 0.01 or vm <= 0.01:
                skipped.append('%s %s hand %s: off the figure' % (view, sd, what))
                continue
            r = dict(
                view=view,
                side=sd,
                part='hand',
                at={'length': 'wrist on', 'width': 'widest', 'thickness': 'thickest', 'area': 'sqrt area'}[what],
                what=what,
                art=round(va, 4),
                model=round(vm, 4),
                share=round(vm / va, 3),
            )
            rows.append(r)
            if l_:
                draw[view][3].append(l_)
            if (vm / va < 1 - tl) if what == 'area' else (abs(vm / va - 1) > tl):
                fails.append(
                    r
                )

for view, (artm, mm, shot, lines) in draw.items():
    im = np.full(artm.shape + (3,), 255, np.uint8)
    im[artm & ~mm] = (230, 60, 60)
    im[mm & ~artm] = (60, 110, 230)
    im[artm & mm] = (170, 170, 170)
    I = Image.fromarray(im)
    dr = ImageDraw.Draw(I)
    if view in HANDPX:
        for pc in HANDPX[view]:
            im2 = np.asarray(I).copy()
            im2[pc] = (im2[pc] * 0.5 + np.array([0, 160, 0]) * 0.5).astype(np.uint8)
            I = Image.fromarray(im2)
            dr = ImageDraw.Draw(I)
    for p, q in lines:
        dr.line([shot.to_px(*p), shot.to_px(*q)], fill=(0, 0, 0), width=2)
    I.save(os.path.join(out, 'limbcheck-%s.png' % view))
for r in rows:
    print(
        'limbcheck: %-5s %s %-9s %-11s %-6s art %.3f model %.3f m  %3.0f%%%s'
        % (
            r['view'],
            r['side'],
            r['part'],
            r['at'],
            r['what'],
            r['art'],
            r['model'],
            100 * r['share'],
            '  FAIL' if r in fails else '',
        )
    )
for s in skipped:
    print('limbcheck: skipped ' + s)
rep = dict(
    model=os.path.basename(src),
    tol=TOL,
    hand_tol=HTOL,
    rows=rows,
    skipped=skipped,
    fails=[
        '%s %s %s %s %s: model %.3f, art %.3f m (%.0f%%)'
        % (r['view'], r['side'], r['part'], r['at'], r['what'], r['model'], r['art'], 100 * r['share'])
        for r in fails
    ],
)
json.dump(rep, open(os.path.join(out, 'limbcheck.json'), 'w'), indent=1)
if not rows:
    print(
        'limbcheck: FAIL: nothing measured (no arm bones upperarm or upper_arm/forearm/hand .L/.R, or every line off the figure)'
    )
    sys.exit(3)
if fails:
    thin = sum(1 for r in fails if r['share'] < 1)
    print(
        'limbcheck: FAIL: %d of %d readings off the art by more than %.0f%% (arms) / %.0f%% (hands), %d of them thin or short (L1059)'
        % (len(fails), len(rows), 100 * TOL, 100 * HTOL, thin)
    )
    sys.exit(3)
print(
    'limbcheck: pass: %d readings within %.0f%% (arms) / %.0f%% (hands) of the art (L1059)'
    % (len(rows), 100 * TOL, 100 * HTOL)
)
