"""tools/layover.py - THE LAYOVER SCORE (L1047): a built character laid over its art from every view, scored the way a
person checks it by eye, so a build can be judged with no one looking.


    python tools/layover.py -- <model.glb | model.blend> <out_dir> --art front=f.png side=s.png back=b.png
        [--turn side=90] [--quarters q045=q045.png q315=q315.png] [--bar 0.96] [--level lite] [--tol 0.02] [--size 800] [--hide REGEX]

Runs in a Python with bpy. For each view the model is rendered from that view's angle (front 0, side 90, back 180,
q045 45, q315 315 by default: degrees round the character, 90 its left; `--turn side=270` for a side painted facing the
other way) with an orthographic camera, scaled to the art's height with the feet on the same row (as tools/compare.py).

The outline views (front, side, back) are scored by the LAYOVER: the share of the art's outline that lies within `--tol`
(2%) of the figure's height of the model's outline, and the share of the model's outline within that of the art's;
their mean is the view's score and the bar is `--bar` (0.96) in every view (the rule's average). `--level` names the model's fit level (tools/fitlevel.py):
its floor raises a lower bar and never lowers a higher one (L1333). The outline overlap
(intersection over union) is reported beside it, as compare.py gives it; each view's picture has art only in red,
model only in blue, both grey.

The three-quarter views (q045, q315) are checked for what an outline cannot see: a GHOST FACE (a dark eye, brow or
mouth mark on the model's head where the art has none near it: a second painting's face laid beside the first, L1045)
and STRAY PAINT (a patch whose colour is in no part of the art near it: skin on a collar, a hand on a coat). Both are
read on a grid of cells 1% of the figure's height after each picture's light is evened out, and a cell counts only when
the art has nothing like it within `--tol` of it, so a model a little off the art is not flagged for being off. The
biggest connected patch of each is reported as a share of the figure, and fails over `--ghost` (0.0015) on the head or
`--stray` (0.004) anywhere. `--hide REGEX` leaves matching meshes out (a prop shown only in its acts, L1092). Each three-quarter's picture marks ghost cells yellow and stray cells magenta.

Writes <out_dir>/layover.json ({sha256 of the model, posed_from: the file a posed copy was made from, views: {front: {layover, art_in, model_in, iou}, ...}, quarters: {q045: {ghost,
stray, ...}}, fails: [...], pass}) and the pictures; prints one line a view. Exit 0 pass, 3 a bar missed, 2 bad input.
The bars were first set on one built character (12-09) and are the kit's to tune, each change with its lesson."""

import os
import sys
import json
import re
import math
import hashlib
import struct
import bpy
from mathutils import Vector
from PIL import Image
import numpy as np
from scipy import ndimage as nd

TURNS = {'front': 0.0, 'side': 90.0, 'back': 180.0, 'q045': 45.0, 'q315': 315.0, 'q135': 135.0, 'q225': 225.0}


def args():
    a = sys.argv[sys.argv.index('--') + 1 :] if '--' in sys.argv else sys.argv[1:]
    if len(a) < 3 or '--art' not in a:
        print(__doc__)
        sys.exit(2)
    o = {
        'model': a[0],
        'out': a[1],
        'art': {},
        'quarters': {},
        'turn': {},
        'bar': 0.96,
        'tol': 0.02,
        'size': 800,
        'ghost': 0.0015,
        'stray': 0.004,
        'hide': None,
        'level': None,
    }
    key = None
    for t in a[2:]:
        if t.startswith('--'):
            key = t[2:]
            continue
        if key in ('art', 'quarters', 'turn'):
            k, v = t.split('=', 1)
            o[key][k] = float(v) if key == 'turn' else v
        elif key in ('bar', 'tol', 'ghost', 'stray'):
            o[key] = float(t)
        elif key == 'size':
            o[key] = int(t)
        elif key == 'hide':
            o[key] = t
        elif key == 'level':
            o[key] = t
        else:
            print('layover: unknown argument --%s' % key)
            sys.exit(2)
    return o


def made_from(path):
    """The model's own sha256, and the sha256 of the file it was posed from when tools/drawnpose.py wrote it (L1333)."""
    raw = open(path, 'rb').read()
    out = {'sha256': hashlib.sha256(raw).hexdigest()}
    if raw[:4] == b'glTF':
        head = json.loads(raw[20 : 20 + struct.unpack('<I', raw[12:16])[0]])
        src = head.get('asset', {}).get('extras', {}).get('posed_from')
        if src:
            out['posed_from'] = src
    return out


def load(path, hide=None):
    if path.lower().endswith('.blend'):
        bpy.ops.wm.open_mainfile(filepath=os.path.abspath(path))
    else:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=os.path.abspath(path))
    sc = bpy.context.scene
    for o in list(
        sc.objects
    ):
        if o.type in ('CAMERA', 'LIGHT'):
            bpy.data.objects.remove(o, do_unlink=True)
        elif hide and o.type == 'MESH' and re.search(hide, o.name):
            bpy.data.objects.remove(o, do_unlink=True)


def render(turn, path, size):
    sc = bpy.context.scene
    cam = bpy.data.objects.new('laycam', bpy.data.cameras.new('laycam'))
    sc.collection.objects.link(cam)
    sc.camera = cam
    lights = []
    for rot, en in (((0.9, 0, -0.5 + math.radians(turn)), 3.0), ((1.2, 0, 2.6 + math.radians(turn)), 1.5)):
        l = bpy.data.objects.new('laylight', bpy.data.lights.new('laylight', 'SUN'))
        l.data.energy = en
        l.rotation_euler = rot
        sc.collection.objects.link(l)
        lights.append(l)
    if sc.world is None:
        sc.world = bpy.data.worlds.new('layworld')
    sc.world.color = (0.35, 0.35, 0.37)
    pts = [o.matrix_world @ Vector(c) for o in sc.objects if o.type == 'MESH' and o.visible_get() for c in o.bound_box]
    lo = Vector([min(p[i] for p in pts) for i in range(3)])
    hi = Vector([max(p[i] for p in pts) for i in range(3)])
    t = math.radians(turn)
    d = Vector((math.sin(t), -math.cos(t), 0))
    cam.data.type = 'ORTHO'
    cam.data.ortho_scale = max(hi.z - lo.z, hi.x - lo.x, hi.y - lo.y) * 1.08
    cam.data.clip_end = 50
    cam.location = (lo + hi) / 2 + d * 6
    cam.rotation_euler = (-d).to_track_quat('-Z', 'Y').to_euler()
    sc.render.engine = 'CYCLES'
    sc.cycles.samples = 24
    sc.cycles.use_denoising = False
    sc.render.resolution_x = sc.render.resolution_y = size
    sc.render.film_transparent = True
    sc.view_settings.view_transform = 'Standard'
    sc.render.filepath = path
    bpy.ops.render.render(write_still=True)
    for l in lights:
        bpy.data.objects.remove(l, do_unlink=True)
    bpy.data.objects.remove(cam, do_unlink=True)


def bbox(m):
    ys, xs = np.nonzero(m)
    return xs.min(), ys.min(), xs.max(), ys.max()


def laid(art_path, rend_path):
    """The render scaled to the art's figure height, feet on the art's row, centred on it: (art RGBA, model RGBA)."""
    P = Image.open(art_path).convert('RGBA')
    R = Image.open(rend_path).convert('RGBA')
    pa = np.asarray(P)[..., 3] > 128
    ra = np.asarray(R)[..., 3] > 30
    if not pa.any() or not ra.any():
        raise SystemExit('layover: an empty picture (%s or its render)' % art_path)
    pb, rb = bbox(pa), bbox(ra)
    k = (pb[3] - pb[1]) / max(1, rb[3] - rb[1])
    R2 = R.crop((rb[0], rb[1], rb[2] + 1, rb[3] + 1))
    R2 = R2.resize((max(1, int(round(R2.width * k))), pb[3] - pb[1] + 1), Image.LANCZOS)
    r2a = np.asarray(R2)[..., 3] > 128
    rows = pa[pb[1] : pb[1] + r2a.shape[0]]
    cx = (pb[0] + pb[2]) // 2 - R2.width // 2
    best = (-1.0, cx)
    span = int(0.12 * (pb[2] - pb[0]))
    for x0 in range(cx - span, cx + span + 1, 2):
        lo_, hi_ = max(0, x0), min(pa.shape[1], x0 + r2a.shape[1])
        if hi_ <= lo_:
            continue
        m_ = r2a[: rows.shape[0], lo_ - x0 : hi_ - x0]
        a_ = rows[: m_.shape[0], lo_:hi_]
        inter = (m_ & a_).sum()
        score = inter / max(1, m_.sum() + rows.sum() - inter)
        if score > best[0]:
            best = (score, x0)
    can = Image.new('RGBA', P.size)
    can.paste(R2, (best[1], pb[1]), R2)
    return np.asarray(P).astype(float), np.asarray(can).astype(float), pb


def edge(m):
    return m & ~nd.binary_erosion(m)


def outline_score(A, B, pb, tol, pic):
    pa = A[..., 3] > 128
    b = B[..., 3] > 128
    h = pb[3] - pb[1]
    ea, eb = edge(pa), edge(b)
    t = tol * h
    da = nd.distance_transform_edt(~eb)
    db = nd.distance_transform_edt(~ea)
    art_in = float((da[ea] <= t).mean())
    model_in = float((db[eb] <= t).mean())
    img = np.zeros(pa.shape + (3,), np.uint8)
    img[pa & b] = 170
    img[pa & ~b] = (255, 60, 60)
    img[b & ~pa] = (60, 140, 255)
    Image.fromarray(img).save(pic)
    return {
        'layover': round((art_in + model_in) / 2, 4),
        'art_in': round(art_in, 4),
        'model_in': round(model_in, 4),
        'iou': round(float((pa & b).sum() / max(1, (pa | b).sum())), 4),
    }


def cells(img, mask, c):
    """Mean colour of each c by c cell over the masked pixels, and the cell's coverage."""
    H, W = mask.shape
    gh, gw = H // c, W // c
    m = mask[: gh * c, : gw * c].reshape(gh, c, gw, c).astype(float)
    x = img[: gh * c, : gw * c, :3].reshape(gh, c, gw, c, 3) * m[..., None]
    cov = m.mean((1, 3))
    col = x.sum((1, 3)) / np.maximum(m.sum((1, 3)), 1)[..., None]
    return col, cov


def quarter_check(A, B, pb, tol, pic):
    h = pb[3] - pb[1]
    c = max(2, int(round(0.01 * h)))
    pa = A[..., 3] > 128
    b = B[..., 3] > 128
    ca, cova = cells(A, pa, c)
    cb, covb = cells(B, b, c)
    both = (cova > 0.6) & (covb > 0.6)
    if both.sum() < 50:
        return {'ghost': 1.0, 'stray': 1.0, 'note': 'the model and the art hardly overlap here'}

    def norm(col):
        lum = col.mean(2)
        k = np.median(lum[both])
        return col / max(k, 1.0), lum / max(k, 1.0)

    na, la = norm(ca)
    nb, lb = norm(cb)
    r = max(1, int(round(tol * h / c)))
    foot = np.ones((2 * r + 1, 2 * r + 1), bool)

    def dark(l, cov):
        ok = cov > 0.6
        loc = nd.median_filter(np.where(ok, l, np.nan_to_num(np.median(l[ok]))), size=2 * r + 3)
        return ok & (l < 0.55 * loc)

    da, db = dark(la, cova), dark(lb, covb)
    near_dark = nd.binary_dilation(da, structure=foot)
    top = pb[1] // c
    head_rows = np.zeros_like(both)
    head_rows[top : top + int(round(0.22 * h / c)) + 1] = True
    ghost = db & ~near_dark & head_rows & (covb > 0.6)

    def chroma(col, l):
        return col / np.maximum(col.mean(2, keepdims=True), 1.0) - 1.0, l > 0.3

    qa, lit_a = chroma(ca, la)
    qb, lit_b = chroma(cb, lb)
    best = np.full(both.shape, np.inf)
    gh, gw = both.shape
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            sa = np.zeros_like(qa)
            ys0, ys1 = max(0, dy), gh + min(0, dy)
            xs0, xs1 = max(0, dx), gw + min(0, dx)
            sa[ys0:ys1, xs0:xs1] = qa[ys0 - dy : ys1 - dy, xs0 - dx : xs1 - dx]
            okc = np.zeros(both.shape, bool)
            okc[ys0:ys1, xs0:xs1] = (cova > 0.6)[ys0 - dy : ys1 - dy, xs0 - dx : xs1 - dx]
            best = np.minimum(best, np.where(okc, np.linalg.norm(sa - qb, axis=2), np.inf))
    stray = both & lit_b & (best > 0.3)

    def biggest(m):
        lab, n = nd.label(m)
        if not n:
            return 0.0, None
        sz = nd.sum(m, lab, range(1, n + 1))
        i = int(np.argmax(sz))
        ys, xs = np.nonzero(lab == i + 1)
        return float(sz[i]) / max(1, int(both.sum())), round(float((ys.mean() * c - pb[1]) / h), 3)

    g, gat = biggest(ghost)
    s, sat = biggest(stray)
    img = (B[..., :3] * 0.6 + 40).clip(0, 255).astype(np.uint8)
    for m_, col in ((ghost, (255, 230, 0)), (stray, (255, 0, 200))):
        big = np.kron(m_, np.ones((c, c), bool))
        hh, ww = big.shape
        img[:hh, :ww][big] = col
    Image.fromarray(img).save(pic)
    return {'ghost': round(g, 5), 'ghost_at': gat, 'stray': round(s, 5), 'stray_at': sat, 'cell_px': c}


def main():
    o = args()
    os.makedirs(o['out'], exist_ok=True)
    for v, f in {**o['art'], **o['quarters']}.items():
        if v not in TURNS and v not in o['turn']:
            print('layover: no turn known for view %s (give --turn %s=deg)' % (v, v))
            sys.exit(2)
        if not os.path.exists(f):
            print('layover: not found: %s' % f)
            sys.exit(2)
    if o['level']:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from fitlevel import bar as level_bar

        try:
            o['bar'] = max(o['bar'], level_bar(o['level']))
        except KeyError:
            print('layover: no fit level %s' % o['level'])
            sys.exit(2)
    load(o['model'], o['hide'])
    rep = {
        'model': os.path.basename(o['model']),
        **made_from(o['model']),
        'hide': o['hide'],
        'bar': o['bar'],
        'tol': o['tol'],
        'views': {},
        'quarters': {},
        'fails': [],
    }
    for group, views in (('views', o['art']), ('quarters', o['quarters'])):
        for v, f in views.items():
            turn = o['turn'].get(v, TURNS.get(v))
            tmp = os.path.join(o['out'], 'render-%s.png' % v)
            render(turn, tmp, o['size'])
            A, B, pb = laid(f, tmp)
            if group == 'views':
                r = outline_score(A, B, pb, o['tol'], os.path.join(o['out'], 'layover-%s.png' % v))
                r['turn'] = turn
                if r['layover'] < o['bar']:
                    rep['fails'].append('%s layover %.3f < %.2f' % (v, r['layover'], o['bar']))
                print(
                    '%-6s layover %.3f (art in %.3f, model in %.3f), overlap %.3f'
                    % (v, r['layover'], r['art_in'], r['model_in'], r['iou'])
                )
            else:
                r = quarter_check(A, B, pb, o['tol'], os.path.join(o['out'], 'quarter-%s.png' % v))
                r['turn'] = turn
                if r['ghost'] > o['ghost']:
                    rep['fails'].append(
                        '%s ghost face %.4f of the figure at %s of the height > %.4f'
                        % (v, r['ghost'], r.get('ghost_at'), o['ghost'])
                    )
                if r['stray'] > o['stray']:
                    rep['fails'].append(
                        '%s stray paint %.4f of the figure at %s of the height > %.4f'
                        % (v, r['stray'], r.get('stray_at'), o['stray'])
                    )
                print(
                    '%-6s ghost %.4f at %s, stray %.4f at %s'
                    % (v, r['ghost'], r.get('ghost_at'), r['stray'], r.get('stray_at'))
                )
            rep[group][v] = r
    sc = [r['layover'] for r in rep['views'].values()]
    rep['mean'] = round(sum(sc) / len(sc), 4) if sc else None
    rep['pass'] = not rep['fails']
    json.dump(rep, open(os.path.join(o['out'], 'layover.json'), 'w'), indent=1)
    print('layover: %s' % ('pass' if rep['pass'] else 'FAIL: ' + '; '.join(rep['fails'])))
    sys.exit(0 if rep['pass'] else 3)


if __name__ == '__main__':
    main()
