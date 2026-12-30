"""Arm paint on the clothes: finds skin or fur colour painted on a clothed body's sides, and can paint it out (L1203, S153).

A model painted from art whose arms hang at its sides takes the arms' colour on the body behind them: fur or skin on a
dress's hips, a coat's flanks, a vest under the arms (twelve characters of one pack). In the game
the arms stand out in the rest pose and the patches show. The check reads the model file alone: each body triangle's
colour, the colours of the head and arms, and the garment's own colour at that height.

Usage: python3 tools/armpaint.py model.glb [--fix out.glb] [--mark marked.glb] [--json] [--share 0.004]
           [--above f] [--spare x,y,z,r ...] [--record] [--looked picture.png "what the picture shows"]
       python3 tools/armpaint.py --self-test
  Only the trunk beside a hanging arm is read: armpit to fingertips (from the arm's bones), and no further out in
  front or behind than the middle of the body at that height, so a tail, an ear or a wing is not read as a garment.
  A side triangle is flagged when its colour is far from the middle of the garment at that height (front and back) and
  near a head or arm colour the garment does not have; patches under 12 triangles are dropped.
  FAILS when flagged area is over --share of the body read.
  --mark  a copy with the patches magenta: look at it from every side BEFORE trusting a fix, as a stripe, a seam or a
          satchel the colour of the arm is marked too (white stripes, a lapel seam, a bag).
  --fix   a copy whose pictures have the patches filled from the garment round them; nothing else changes. Run the
          check again on the copy: a second pass picks up what the first fill left at the edges.
  --above f  reads only above f of the figure's height: a person's answer for bare legs or a belly whose colour the
          arm shares (legs below a vest).
  --spare x,y,z,r  leaves marks within r metres of (x, y, z) alone, as many as given: a part the arm's colour that
          the art draws there (a satchel the colour of the gloves).
  --record   writes <model>.arms.json with the file's sha256 and the result: glbcheck --deliver asks for it (S153).
  --looked   with --record, the answer to marks a person looked at and found are the design: the picture and the
          words go in the record, and the result is "looked", never "pass".
  Needs numpy, Pillow and scipy; no Blender.

Flow: read the glb, sort triangles by the bones that move them, sample the base colour at each, compare each side of
the body with the middle of the same garment at that height, keep patches of 12 or more, report, record, fix.
Works with: tools/glbcheck.mjs --deliver (S153), rig/paint.py (what put the paint there), tools/layover.py (stray paint).
"""

import hashlib
import io
import json
import os
import struct
import sys

import numpy as np
from PIL import Image, ImageDraw

ARM = (
    'upper_arm',
    'upperarm',
    'forearm',
    'lower_arm',
    'lowerarm',
    'hand',
    'finger',
    'thumb',
    'index',
    'middle',
    'ring',
    'pinky',
    'wrist',
    'elbow',
    'palm',
)
HEAD = ('head', 'neck', 'jaw', 'face', 'ear', 'cheek', 'snout', 'muzzle')


def load(path):
    """Return the glTF JSON and its binary chunk."""
    b = open(path, 'rb').read()
    n = struct.unpack('<I', b[12:16])[0]
    j = json.loads(b[20 : 20 + n])
    m = 20 + n
    bn = struct.unpack('<I', b[m : m + 4])[0]
    return j, bytearray(b[m + 8 : m + 8 + bn])


def acc(j, b, i):
    """Return accessor i as a numpy array of its own shape."""
    a = j['accessors'][i]
    v = j['bufferViews'][a['bufferView']]
    ct = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}[
        a['componentType']
    ]
    k = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'MAT4': 16}[a['type']]
    st = v.get('byteStride', 0) or np.dtype(ct).itemsize * k
    o = v.get('byteOffset', 0) + a.get('byteOffset', 0)
    raw = np.frombuffer(bytes(b[o : o + st * (a['count'] - 1) + np.dtype(ct).itemsize * k]), np.uint8)
    out = (
        np.lib.stride_tricks.as_strided(raw, (a['count'], np.dtype(ct).itemsize * k), (st, 1))
        .copy()
        .view(ct)
        .reshape(a['count'], k)
    )
    if a.get('normalized'):
        out = out.astype(float) / np.iinfo(ct).max
    return out


def image_of(j, b, mat):
    """Return (image index, PIL image) of a material's base colour picture, or (None, None)."""
    t = j['materials'][mat].get('pbrMetallicRoughness', {}).get('baseColorTexture')
    if t is None:
        return None, None
    tx = j['textures'][t['index']]
    im = (
        tx['source']
        if 'source' in tx
        else next(e['source'] for e in tx.get('extensions', {}).values() if 'source' in e)
    )
    v = j['bufferViews'][j['images'][im]['bufferView']]
    o = v.get('byteOffset', 0)
    return im, Image.open(io.BytesIO(bytes(b[o : o + v['byteLength']]))).convert('RGB')


def group(names, keys):
    """Return a mask of which joint names hold any of the keys."""
    return np.array([any(k in n.lower() for k in keys) for n in names])


def scan(path, share_max=0.004, above=None, spare=None):
    """Find skin-coloured patches on each skinned mesh's clothed trunk: returns the report and what the fix needs."""
    j, b = load(path)
    rep = {'file': path, 'meshes': [], 'fails': []}
    work = []
    meshes = []
    for _ni, nd in enumerate(j.get('nodes', [])):
        if 'mesh' not in nd or 'skin' not in nd:
            continue
        names = [j['nodes'][x].get('name', '') for x in j['skins'][nd['skin']]['joints']]
        for _pi, pr in enumerate(j['meshes'][nd['mesh']]['primitives']):
            at = pr['attributes']
            if 'TEXCOORD_0' not in at or 'JOINTS_0' not in at or pr.get('material') is None:
                continue
            imi, img = image_of(j, b, pr['material'])
            if img is None:
                continue
            P = acc(j, b, at['POSITION']).astype(float)
            UV = acc(j, b, at['TEXCOORD_0']).astype(float)
            J = acc(j, b, at['JOINTS_0']).astype(int)
            W = acc(j, b, at['WEIGHTS_0']).astype(float)
            T = acc(j, b, pr['indices']).reshape(-1, 3) if 'indices' in pr else np.arange(len(P)).reshape(-1, 3)
            part = lambda keys: (W * group(names, keys)[J]).sum(1) / np.maximum(W.sum(1), 1e-9)
            arm, head = part(ARM), part(HEAD)
            px = np.array(img)
            h, w = px.shape[:2]
            c = UV[T].mean(1)
            col = px[
                np.clip((c[:, 1] % 1) * (h - 1), 0, h - 1).astype(int),
                np.clip((c[:, 0] % 1) * (w - 1), 0, w - 1).astype(int),
            ].astype(float)
            cen = P[T].mean(1)
            area = 0.5 * np.linalg.norm(np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]]), axis=1)
            tail = part(('tail',))
            meshes.append(
                dict(
                    node=nd.get('name'),
                    imi=imi,
                    img=img,
                    T=T,
                    UV=UV,
                    col=col,
                    cen=cen,
                    area=area,
                    body=(arm[T].max(1) < 0.3) & (head[T].max(1) < 0.3) & (tail[T].max(1) < 0.3),
                    limb=(arm[T].max(1) > 0.5) | (head[T].min(1) > 0.6),
                )
            )
    if not meshes:
        rep['fails'].append('no skinned, textured mesh with arm bones: nothing could be judged')
        return rep, None
    allc = np.concatenate([m['cen'] for m in meshes])
    reach = arm_reach(j)
    lo, hi = allc.min(0), allc.max(0)
    H = hi[1] - lo[1]
    skin = np.concatenate([m['col'][m['limb']] for m in meshes])
    allref = (
        kmeans(skin[np.random.RandomState(2).choice(len(skin), min(len(skin), 20000), replace=False)], 12)
        if len(skin)
        else np.zeros((0, 3))
    )
    for m in meshes:
        bd = m['body']
        if bd.sum() < 50:
            continue
        col, cen = m['col'], m['cen']
        band = ((cen[:, 1] - lo[1]) / max(H, 1e-6) * 25).astype(int)
        flag = np.zeros(len(col), bool)
        if reach:
            top, bottom = reach
            bd = bd & (cen[:, 1] < top) & (cen[:, 1] > bottom)
        for bb in np.unique(band[bd]):
            sel = bd & (np.abs(band - bb) <= 1)
            x0 = np.median(cen[sel, 0])
            half = max(np.percentile(np.abs(cen[sel, 0] - x0), 95), 1e-6)
            mid = sel & (np.abs(cen[:, 0] - x0) < 0.3 * half)
            if mid.sum() < 6:
                continue
            zc = np.median(cen[mid, 2])
            gar = [np.median(col[mid & (cen[:, 2] >= zc)], 0), np.median(col[mid & (cen[:, 2] < zc)], 0)]
            gar = [g for g in gar if np.all(np.isfinite(g))]
            ref = allref[np.min([np.linalg.norm(allref - g, axis=1) for g in gar], 0) > 60]
            if not len(ref):
                continue
            zf, zb = np.percentile(cen[mid, 2], 98), np.percentile(cen[mid, 2], 2)
            pad = 0.15 * (zf - zb)
            side = (
                (band == bb)
                & bd
                & (np.abs(cen[:, 0] - x0) > 0.55 * half)
                & (cen[:, 2] < zf + pad)
                & (cen[:, 2] > zb - pad)
            )
            dg = np.min([np.linalg.norm(col - g, axis=1) for g in gar], 0)
            ds = np.min(np.linalg.norm(col[:, None, :] - ref[None], axis=2), 1)
            flag |= side & (dg > 60) & (ds < 45) & (ds < 0.5 * dg)
        if above is not None:
            flag &= cen[:, 1] > lo[1] + above * H
        for sp in spare or []:
            flag &= np.linalg.norm(cen - np.array(sp[:3]), axis=1) > sp[3]
        flag = keep_patches(flag, m['T'], 12)
        a = float(m['area'][flag].sum()) / float(max(m['area'][bd].sum(), 1e-9))
        rep['meshes'].append(
            {'mesh': m['node'], 'bodyTris': int(bd.sum()), 'flagged': int(flag.sum()), 'share': round(a, 4)}
        )
        if a > share_max:
            rep['fails'].append(
                '%s: %.2f%% of the body below the head is skin or fur coloured on its sides where the garment is not'
                % (m['node'], 100 * a)
            )
        m['flag'] = flag
        m['trunk'] = bd
        work.append(m)
    return rep, (j, b, work)


def joint_world(j):
    """Return {joint name: world position} for the first skin's joints, from the nodes' rest transforms."""
    par = {c: p for p, n in enumerate(j['nodes']) for c in n.get('children', [])}

    def local(n):
        """Return node n's local matrix."""
        if 'matrix' in n:
            return np.array(n['matrix'], float).reshape(4, 4).T
        x, y, z, w = n.get('rotation', [0, 0, 0, 1])
        R = np.array(
            [
                [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
            ]
        )
        L = np.eye(4)
        L[:3, :3] = R * np.array(n.get('scale', [1, 1, 1]))
        L[:3, 3] = n.get('translation', [0, 0, 0])
        return L

    out = {}
    for i in (j.get('skins') or [{}])[0].get('joints', []):
        M, k = np.eye(4), i
        while k is not None:
            M = local(j['nodes'][k]) @ M
            k = par.get(k)
        out[j['nodes'][i].get('name', '')] = M[:3, 3]
    return out


def arm_reach(j):
    """Return (armpit height, fingertip height, half shoulder width) of an arm hanging straight down, or None."""
    p = joint_world(j)
    for s in ('L', 'R'):
        up, fo, ha = ('upper_arm.' + s, 'forearm.' + s, 'hand.' + s)
        if up in p and fo in p and ha in p:
            ln = np.linalg.norm(p[fo] - p[up]) + np.linalg.norm(p[ha] - p[fo])
            ln *= 1.25
            return p[up][1] - 0.1 * ln, p[up][1] - 1.1 * ln
    return None


def kmeans(x, k, it=12):
    """Return up to k colour centres of x."""
    if len(x) == 0:
        return np.zeros((0, 3))
    rs = np.random.RandomState(1)
    c = x[rs.choice(len(x), min(k, len(x)), replace=False)].astype(float)
    for _ in range(it):
        lab = np.argmin(np.linalg.norm(x[:, None] - c[None], axis=2), 1)
        c = np.array([x[lab == i].mean(0) if (lab == i).any() else c[i] for i in range(len(c))])
    return c


def keep_patches(flag, T, least):
    """Return flag with patches of fewer than least triangles (joined by a shared point) taken off."""
    idx = np.nonzero(flag)[0]
    if not len(idx):
        return flag
    par = {int(i): int(i) for i in idx}

    def find(a):
        """The root of a point's group, halving the path on the way up."""
        while par[a] != a:
            par[a] = par[par[a]]
            a = par[a]
        return a

    by = {}
    for i in idx:
        for v in T[i]:
            by.setdefault(int(v), []).append(int(i))
    for lst in by.values():
        for t in lst[1:]:
            par[find(t)] = find(lst[0])
    roots = {}
    for i in idx:
        roots.setdefault(find(int(i)), []).append(int(i))
    out = np.zeros_like(flag)
    for r in roots.values():
        if len(r) >= least:
            out[r] = True
    return out


def fix(j, b, work, out, magenta=False):
    """Write a copy of the model whose pictures have the marked patches filled from the garment beside them (or magenta)."""
    from scipy import ndimage as nd

    pics = {}
    for m in work:
        if not m['flag'].any():
            continue
        img = pics.setdefault(m['imi'], np.array(m['img']).copy())
        h, w = img.shape[:2]
        bad = Image.new('L', (w, h), 0)
        good = Image.new('L', (w, h), 0)
        db, dg = ImageDraw.Draw(bad), ImageDraw.Draw(good)
        for i, t in enumerate(m['T']):
            q = [((u % 1) * (w - 1), (v % 1) * (h - 1)) for u, v in m['UV'][t]]
            if m['flag'][i]:
                db.polygon(q, fill=1)
            elif m['trunk'][i]:
                dg.polygon(q, fill=1)
        bm = nd.binary_dilation(np.array(bad, bool), iterations=2)
        if magenta:
            img[np.array(bad, bool)] = [255, 0, 255]
            continue
        gm = np.array(good, bool) & ~bm
        _, (iy, ix) = nd.distance_transform_edt(~gm, return_indices=True)
        img[bm] = img[iy[bm], ix[bm]]
        soft = nd.gaussian_filter(img.astype(float), (1.2, 1.2, 0))
        img[bm] = soft[bm].astype(np.uint8)
    for imi, px in pics.items():
        im = j['images'][imi]
        buf = io.BytesIO()
        fmt = {'image/jpeg': 'JPEG', 'image/webp': 'WEBP'}.get(
            im.get('mimeType'), 'PNG'
        )
        Image.fromarray(px).save(buf, fmt, **({'quality': 92} if fmt in ('JPEG', 'WEBP') else {'optimize': True}))
        b = put_view(j, b, im['bufferView'], buf.getvalue())
    write(j, b, out)


def put_view(j, b, vi, data):
    """Return the binary chunk with buffer view vi holding data, every view after it moved to stay 4-byte aligned."""
    views = j['bufferViews']
    order = sorted(range(len(views)), key=lambda i: views[i].get('byteOffset', 0))
    out = bytearray()
    for i in order:
        v = views[i]
        o = v.get('byteOffset', 0)
        piece = data if i == vi else bytes(b[o : o + v['byteLength']])
        while len(out) % 4:
            out.append(0)
        v['byteOffset'] = len(out)
        v['byteLength'] = len(piece)
        out += piece
    while len(out) % 4:
        out.append(0)
    j['buffers'][0]['byteLength'] = len(out)
    return out


def write(j, b, out):
    """Write the glTF JSON and binary chunk as one glb file."""
    js = json.dumps(j, separators=(',', ':')).encode()
    js += b' ' * (-len(js) % 4)
    total = 12 + 8 + len(js) + 8 + len(b)
    with open(out, 'wb') as f:
        f.write(
            struct.pack('<III', 0x46546C67, 2, total)
            + struct.pack('<I', len(js))
            + b'JSON'
            + js
            + struct.pack('<I', len(b))
            + b'BIN\x00'
            + bytes(b)
        )


def marks(work, png):
    """Save each picture with the marked patches in magenta, to look at before trusting a fix."""
    for m in work:
        px = np.array(m['img']).copy()
        h, w = px.shape[:2]
        mk = Image.new('L', (w, h), 0)
        d = ImageDraw.Draw(mk)
        for i in np.nonzero(m['flag'])[0]:
            d.polygon([((u % 1) * (w - 1), (v % 1) * (h - 1)) for u, v in m['UV'][m['T'][i]]], fill=1)
        px[np.array(mk, bool)] = [255, 0, 255]
        Image.fromarray(px).save(png)
        return


def record(a, rep):
    """Write <model>.arms.json: the file's sha256, the result, and a person's answer when one was given."""
    looked = a[a.index('--looked') + 1 : a.index('--looked') + 3] if '--looked' in a else None
    res = (
        'pass'
        if not rep['fails']
        else 'looked'
        if looked and len(looked) == 2 and os.path.exists(looked[0])
        else 'fail'
    )
    rec = {
        'sha256': hashlib.sha256(open(a[0], 'rb').read()).hexdigest(),
        'result': res,
        'fails': rep['fails'],
        'meshes': rep['meshes'],
        'above': rep.get('above'),
        'spare': rep.get('spare'),
    }
    if looked:
        rec['looked'] = {'picture': os.path.basename(looked[0]), 'shows': looked[-1]}
    with open(a[0][: a[0].rindex('.')] + '.arms.json', 'w', encoding='utf-8') as f:
        json.dump(rec, f, indent=1)


def self_test():
    """Check the patch filter, the colour centres and the buffer rewrite on made-up data."""
    T = np.array([[0, 1, 2], [1, 2, 3], [10, 11, 12]])
    if not (keep_patches(np.array([True, True, True]), T, 2).tolist() == [True, True, False]):
        raise AssertionError(
            'keep_patches(np.array([True, True, True]), T, 2).tolist() == [True, True, False] does not hold'
        )
    c = kmeans(np.array([[0, 0, 0]] * 20 + [[200, 0, 0]] * 20, float), 2)
    if not (sorted(round(x) for x in c[:, 0]) == [0, 200]):
        raise AssertionError('sorted((round(x) for x in c[:, 0])) == [0, 200] does not hold')
    j = {
        'bufferViews': [{'byteOffset': 0, 'byteLength': 3}, {'byteOffset': 4, 'byteLength': 4}],
        'buffers': [{'byteLength': 8}],
    }
    b = put_view(j, bytearray(b'abc\x00defg'), 0, b'xyzw1')
    if not (
        j['bufferViews'][1]['byteOffset'] % 4 == 0 and bytes(b[j['bufferViews'][1]['byteOffset'] :][:4]) == b'defg'
    ):
        raise AssertionError(
            "j['bufferViews'][1]['byteOffset'] % 4 == 0 and bytes(b[j['bufferViews'][1]['byteOffset']:] does not hold"
        )
    print('armpaint: self-test passes')


def main(a):
    """Check one model, optionally fix it, and return the exit code."""

    def opt(k):
        """Return the value after an option, or None."""
        return a[a.index(k) + 1] if k in a else None

    if '--self-test' in a:
        self_test()
        return 0
    spare = [[float(v) for v in a[i + 1].split(',')] for i, x in enumerate(a) if x == '--spare']
    rep, w = scan(a[0], float(opt('--share') or 0.004), float(opt('--above')) if opt('--above') else None, spare)
    rep['spare'] = spare or None
    rep['above'] = float(opt('--above')) if opt('--above') else None
    if opt('--png') and w and w[2]:
        marks(w[2], opt('--png'))
    if opt('--mark') and w:
        fix(json.loads(json.dumps(w[0])), bytearray(w[1]), w[2], opt('--mark'), magenta=True)
    if opt('--fix') and w:
        fix(w[0], w[1], w[2], opt('--fix'))
        rep['fixed'] = opt('--fix')
    if '--record' in a:
        record(a, rep)
    if '--json' in a:
        print(json.dumps(rep, indent=1))
    else:
        print(
            'armpaint: %s: %s' % (a[0].split('/')[-1], 'FAIL ' + '; '.join(rep['fails']) if rep['fails'] else 'pass')
            + ' '
            + json.dumps(rep['meshes'])
        )
    return 1 if rep['fails'] and not ('--looked' in a and '--record' in a) else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
