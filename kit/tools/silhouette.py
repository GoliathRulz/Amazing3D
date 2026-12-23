import sys
import os
import json
import bpy
import numpy as np
from PIL import Image

argv = sys.argv[sys.argv.index('--') + 1 :]
src, cd, vbase, out = argv[:4]


def flag(n, d=None):
    return argv[argv.index(n) + 1] if n in argv else d


tol = float(flag('--tol', 0.06))
bands = json.load(open(flag('--bands'))) if flag('--bands') else {}
PJ = json.load(open(os.path.join(cd, 'proj.json')))
H = PJ['H']
bpy.ops.wm.open_mainfile(filepath=os.path.abspath(src))
sc = bpy.context.scene
for o in list(sc.objects):
    if o.type in ('CAMERA', 'LIGHT'):
        bpy.data.objects.remove(o, do_unlink=True)
sc.render.engine = 'CYCLES'
sc.cycles.samples = 1
sc.cycles.use_denoising = False
sc.render.film_transparent = True
flat = bpy.data.materials.new('sil')
flat.use_nodes = True
bpy.context.view_layer.material_override = flat
for o in sc.objects:
    if o.type == 'MESH' and (o.hide_render or o.get('undressed')):
        o.hide_render = True
sc.render.image_settings.file_format = 'PNG'
sc.render.image_settings.color_mode = 'RGBA'
cam = bpy.data.objects.new('silcam', bpy.data.cameras.new('silcam'))
sc.collection.objects.link(cam)
sc.camera = cam
cam.data.type = 'ORTHO'
cam.data.clip_end = 20


def render(view):
    k, c, w, h = PJ[view][:4]
    sgn = PJ[view][4] if len(PJ[view]) > 4 else 1
    sc.render.resolution_x, sc.render.resolution_y = int(w), int(h)
    sc.render.resolution_percentage = 100
    cam.data.ortho_scale = max(w, h) / k
    cam.data.sensor_fit = 'AUTO'
    a = (w / 2 - c) / k
    zc = H - (h / 2) / k
    if view == 'front':
        cam.location = (a, -5, zc)
        cam.rotation_euler = (np.pi / 2, 0, 0)
    else:
        cam.location = (5, a * sgn, zc)
        cam.rotation_euler = (np.pi / 2, 0, np.pi / 2)
    p = os.path.join(os.path.dirname(os.path.abspath(out)), '_sil_%s.png' % view)
    sc.render.filepath = p
    bpy.ops.render.render(write_still=True)
    m = np.asarray(Image.open(p))[:, :, 3] > 128
    os.remove(p)
    return m


def paint_mask(view, shape):
    im = np.asarray(Image.open('%s-%s.png' % (vbase, view)).convert('RGBA'))[:, :, 3] > 128
    ys = np.nonzero(im.any(1))[0]
    im = im[ys.min() : ys.max() + 1]
    hh, ww = shape
    out_ = np.zeros(shape, bool)
    out_[: min(hh, im.shape[0]), : min(ww, im.shape[1])] = im[:hh, :ww]
    return out_


def span(row, cx):
    """the run of figure pixels through column cx (or the nearest run to it)"""
    xs = np.nonzero(row)[0]
    if not len(xs):
        return None
    runs = np.split(xs, np.nonzero(np.diff(xs) > 1)[0] + 1)
    best = min(runs, key=lambda r: 0 if r[0] <= cx <= r[-1] else min(abs(r[0] - cx), abs(r[-1] - cx)))
    return best[0], best[-1], len(runs)


rep, fail, panels = {}, 0, []
for view in ('front', 'side'):
    k, c = PJ[view][:2]
    M = render(view)
    Pm = paint_mask(view, M.shape)
    cx = int(round(c)) if view == 'front' else int(np.median(np.nonzero(Pm[int(0.45 * len(Pm))])[0]))
    over = M & ~Pm
    under = Pm & ~M
    iou = (M & Pm).sum() / max(1, (M | Pm).sum())
    webs = []
    for v in range(len(M)):
        sp, sm = span(Pm[v], cx), span(M[v], cx)
        if sp and sm and sp[2] > sm[2] and over[v].sum() > 3:
            webs.append(round(H - v / k, 3))
    r = {
        'iou': round(float(iou), 3),
        'web_rows': len(webs),
        'web_z': [min(webs), max(webs)] if webs else None,
        'bands': {},
    }
    for nm, z in bands.items():
        v = int(round((H - z) * k))
        sp, sm = span(Pm[v], cx), span(M[v], cx)
        if not (sp and sm):
            continue
        wp, wm = (sp[1] - sp[0]) / k, (sm[1] - sm[0]) / k
        ratio = wm / max(wp, 1e-6)
        ok = abs(ratio - 1) <= tol
        fail += 0 if ok else 1
        r['bands'][nm] = {
            'z': z,
            'painting_cm': round(100 * wp, 1),
            'model_cm': round(100 * wm, 1),
            'ratio': round(ratio, 3),
            'pass': ok,
        }
    rep[view] = r
    print(
        'silhouette %-5s outline overlap %.3f, %d rows where the model fills a gap in the painting%s'
        % (view, iou, len(webs), (' (z %.2f to %.2f)' % tuple(r['web_z'])) if webs else '')
    )
    for nm, b in r['bands'].items():
        print(
            '    %-8s z %.2f  painting %5.1f cm  model %5.1f cm  x%.2f %s'
            % (nm, b['z'], b['painting_cm'], b['model_cm'], b['ratio'], 'ok' if b['pass'] else '<- FAIL')
        )
    img = np.asarray(Image.open('%s-%s.png' % (vbase, view)).convert('RGB'))
    ys = np.nonzero(
        np.asarray(Image.open('%s-%s.png' % (vbase, view)))[:, :, 3].any(1)
        if False
        else (np.asarray(Image.open('%s-%s.png' % (vbase, view)).convert('RGBA'))[:, :, 3] > 128).any(1)
    )[0]
    img = img[ys.min() : ys.min() + M.shape[0], : M.shape[1]].astype(float) * 0.6
    img[over[: img.shape[0], : img.shape[1]]] = [230, 40, 40]
    img[under[: img.shape[0], : img.shape[1]]] = [60, 110, 240]
    panels.append(Image.fromarray(img.astype(np.uint8)))
    fail += 0
Wd = sum(p.width for p in panels)
Hd = max(p.height for p in panels)
sheet = Image.new('RGB', (Wd, Hd), (20, 20, 24))
x0 = 0
for p in panels:
    sheet.paste(p, (x0, 0))
    x0 += p.width
sheet.save(out, quality=90)
if flag('--json'):
    json.dump(rep, open(flag('--json'), 'w'), indent=1)
print('silhouette: %s' % ('PASS' if fail == 0 else 'FAIL, %d bands off by more than %d%%' % (fail, round(100 * tol))))
sys.exit(0 if fail == 0 else 1)
