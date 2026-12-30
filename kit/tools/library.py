import hashlib
import io
import json
import os
import shutil
import sys
import urllib.request
import zipfile
import datetime

WEBP = '.webp'
COLOUR_FILE = 'color.jpg'


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB = os.path.join(ROOT, 'library')
PICKS, CAT = os.path.join(LIB, 'picks.json'), os.path.join(LIB, 'catalogue.json')
PAINTED = os.path.join(LIB, 'painted.json')
MAPS, THUMBS = os.path.join(LIB, 'maps'), os.path.join(LIB, 'thumbs')
UA = 'CharacterRigKit-TextureLibrary/1.8'
RES = ('1k', '2k')

LIBRARIES = {
    'polyhaven': {
        'name': 'Poly Haven',
        'licence': 'CC0',
        'licence_page': 'https://polyhaven.com/license',
        'terms': 'https://polyhaven.com/our-api',
        'checked': '2026-11-12',
        'note': 'API: unique User-Agent; tell users the assets came from Poly Haven; no scraping of the site',
    },
    'ambientcg': {
        'name': 'ambientCG',
        'licence': 'CC0 1.0',
        'licence_page': 'https://docs.ambientcg.com/license/',
        'checked': '2026-11-12',
        'note': 'files and preview renders both CC0; credit optional',
    },
    '3dtextures': {
        'name': '3DTextures.me',
        'licence': 'CC0',
        'licence_page': 'https://3dtextures.me/about',
        'checked': '2026-11-12',
        'note': 'no API: pick and download by hand, one at a time',
    },
    'kit': {
        'name': 'Character Rig Kit',
        'licence': 'own work (MIT)',
        'licence_page': 'LICENSE',
        'checked': '2026-11-12',
        'note': 'painted by the project and made seamless here; the maps are derived',
    },
    'texturecan': {
        'name': 'TextureCan',
        'licence': 'CC0 1.0',
        'licence_page': 'https://texturecan.com/terms',
        'checked': '2026-11-12',
        'note': 'no API: pick and download by hand',
    },
}
PH_MAPS = {
    'color': ('Diffuse', 'coll1'),
    'normal': ('nor_gl',),
    'rough': ('Rough',),
    'ao': ('AO',),
    'height': ('Displacement',),
    'metal': ('Metal',),
}
ACG_MAPS = {
    'Color': 'color',
    'NormalGL': 'normal',
    'Roughness': 'rough',
    'AmbientOcclusion': 'ao',
    'Displacement': 'height',
    'Metalness': 'metal',
    'Opacity': 'opacity',
}


def get(url):
    if not url.startswith('https://'):
        sys.exit('library: only https addresses are read, not ' + url)
    req = urllib.request.Request(url, headers={'User-Agent': UA})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


def jget(url):
    return json.loads(get(url))


def load(p, default=None):
    return json.load(open(p)) if os.path.exists(p) else default


def save(p, data):
    with open(p, 'w') as f:
        json.dump(data, f, indent=1)
        f.write('\n')


def blur(a, sigma):
    import numpy as np

    h, w = a.shape
    fy, fx = np.fft.fftfreq(h)[:, None], np.fft.fftfreq(w)[None, :]
    return np.real(np.fft.ifft2(np.fft.fft2(a) * np.exp(-2 * (np.pi * sigma) ** 2 * (fx**2 + fy**2))))


def derive(src, out, size, rough, bump):
    import numpy as np
    from PIL import Image

    im = Image.open(src).convert('RGB').resize((size, size), Image.LANCZOS)
    im.save(os.path.join(out, COLOUR_FILE), quality=92)
    g = np.asarray(im).astype(np.float32).mean(2) / 255.0
    det = g - blur(g, size / 48)
    h = blur(det, 0.6)
    h = (h - h.min()) / (np.ptp(h) + 1e-6)
    k = bump * size / 1024
    gx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * k
    gy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * k
    n = np.dstack([-gx, gy, np.ones_like(h)])
    n /= np.linalg.norm(n, axis=2, keepdims=True)
    Image.fromarray(((n * 0.5 + 0.5) * 255).astype(np.uint8)).save(os.path.join(out, 'normal.jpg'), quality=92)
    Image.fromarray((h * 255).astype(np.uint8)).save(os.path.join(out, 'height.jpg'), quality=92)
    r = np.clip(rough - (h - 0.5) * 0.15, 0, 1)
    Image.fromarray((r * 255).astype(np.uint8)).save(os.path.join(out, 'rough.jpg'), quality=92)
    ao = np.clip(1 - np.maximum(blur(h, size / 256) - h, 0) * 2.5, 0, 1)
    Image.fromarray((ao * 255).astype(np.uint8)).save(os.path.join(out, 'ao.jpg'), quality=92)


def own():
    import numpy as np
    from PIL import Image

    src = os.path.join(LIB, 'painted-src')
    os.makedirs(os.path.join(LIB, 'own'), exist_ok=True)
    n = 0
    t = np.abs(np.linspace(-1, 1, 2048))
    m = np.clip(t * 2.2 - 1.2, 0, 1)
    m = m * m * (3 - 2 * m)
    for sp in load(PAINTED)['surfaces']:
        f = os.path.join(src, sp['id'] + '.png')
        o = os.path.join(LIB, 'own', sp['id'] + WEBP)
        if not os.path.exists(f) or (os.path.exists(o) and '--force' not in sys.argv):
            continue
        a = np.asarray(Image.open(f).convert('RGB').resize((2048, 2048), Image.LANCZOS)).astype(np.float32)
        a = a * (1 - m[None, :, None]) + np.roll(a, 1024, 1) * m[None, :, None]
        a = a * (1 - m[:, None, None]) + np.roll(a, 1024, 0) * m[:, None, None]
        lum = a.mean(2)
        wide = blur(lum, 2048 / 10)
        a = a * (lum.mean() / np.maximum(wide, 1))[..., None]
        Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).save(o, quality=80)
        n += 1
        print('made own', sp['id'])
    print(n, 'surfaces made seamless into library/own/')


def add_painted(items, old):
    for sp in load(PAINTED, {'surfaces': []})['surfaces']:
        own = f'own/{sp["id"]}.webp'
        if not os.path.exists(os.path.join(LIB, own)):
            print('not painted yet', sp['id'])
            continue
        if sp['id'] in items:
            sys.exit(f'library.py: {sp["id"]} is both picked and painted')
        lib = LIBRARIES['kit']
        items[sp['id']] = {
            'cat': sp['cat'],
            'library': lib['name'],
            'lib': 'kit',
            'asset': own,
            'licence': lib['licence'],
            'licence_page': lib['licence_page'],
            'name': sp['subject'][:1].upper() + sp['subject'][1:].split(',')[0],
            'page': own,
            'size_m': None,
            'tags': [],
            'method': 'painted close-up, made seamless',
            'maps': {r: {'own': {'file': own, 'rough': sp['rough'], 'bump': sp['bump']}} for r in RES},
        }
        if sp.get('note'):
            items[sp['id']]['note'] = sp['note']
        prev = old.get(sp['id'], {})
        for k in ('thumb', 'eye_checked'):
            if k in prev:
                items[sp['id']][k] = prev[k]
        print('painted', sp['id'])


def describe_ambientcg(a, it, p):
    if not a:
        sys.exit(f'library.py: ambientCG has no asset {p["asset"]}')
    zips = {
        d['attribute']: d for d in a['downloadFolders']['default']['downloadFiletypeCategories']['zip']['downloads']
    }
    it.update(
        name=a['displayName'],
        page=a.get('shortLink') or f'https://ambientcg.com/a/{p["asset"]}',
        size_m=round(a['dimensionX'] / 100, 3) if a.get('dimensionX') else None,
        tags=a.get('tags', [])[:8],
        method=a.get('creationMethod'),
        maps={},
    )
    return zips


def describe_polyhaven(info, it, p):
    if info.get('type') != 1:
        sys.exit(f'library.py: {p["asset"]} is not a Poly Haven texture')
    mm = info.get('dimensions') or [0, 0]
    it.update(
        name=info['name'],
        page=f'https://polyhaven.com/a/{p["asset"]}',
        size_m=round(mm[0] / 1000, 3) or None,
        tags=info.get('tags', [])[:8],
        authors=sorted(info.get('authors', {})),
        maps={},
    )


def add_ambientcg(acg, it, p):
    a = acg.get(p['asset'])
    zips = describe_ambientcg(a, it, p)
    for res in RES:
        z = zips.get(res.upper() + '-JPG')
        if z:
            it['maps'][res] = {'zip': {'url': z['fullDownloadPath'], 'bytes': z['size']}}


def keep_earlier(it, old, p):
    for k in ('note',):
        if p.get(k):
            it[k] = p[k]
    prev = old.get(p['id'], {})
    for k in ('thumb', 'eye_checked'):
        if k in prev:
            it[k] = prev[k]


def add_polyhaven(it, p):
    info, files = (
        jget(f'https://api.polyhaven.com/info/{p["asset"]}'),
        jget(f'https://api.polyhaven.com/files/{p["asset"]}'),
    )
    describe_polyhaven(info, it, p)
    for res in RES:
        it['maps'][res] = {}
        for k, names in PH_MAPS.items():
            v = next((n for n in names if res in files.get(n, {})), None)
            if v:
                it['maps'][res][k] = {
                    'url': files[v][res]['jpg']['url'],
                    'md5': files[v][res]['jpg']['md5'],
                    'bytes': files[v][res]['jpg']['size'],
                }
        if 'color' not in it['maps'][res]:
            sys.exit(f'library.py: {p["asset"]} has no colour map at {res}')


def add_pick(acg, items, old, p, seen):
    if p['id'] in seen:
        sys.exit(f'library.py: pick id {p["id"]} is listed twice')
    seen.add(p['id'])
    if p['lib'] not in LIBRARIES:
        sys.exit(f'library.py: {p["id"]} names library {p["lib"]}, not in LIBRARIES')
    lib = LIBRARIES[p['lib']]
    it = {
        'cat': p['cat'],
        'library': lib['name'],
        'lib': p['lib'],
        'asset': p['asset'],
        'licence': lib['licence'],
        'licence_page': lib['licence_page'],
    }
    if p['lib'] == 'polyhaven':
        add_polyhaven(it, p)
    elif p['lib'] == 'ambientcg':
        add_ambientcg(acg, it, p)
    else:
        sys.exit(
            f"library.py: {p['lib']} has no API; add its record to catalogue.json by hand through picks.json 'manual'"
        )
    keep_earlier(it, old, p)
    items[p['id']] = it
    print('picked', p['id'].ljust(24), it['library'], p['asset'])


def build():
    picks = load(PICKS)
    old = load(CAT, {'items': {}})['items']
    acg = {}
    want = [p['asset'] for p in picks['picks'] if p['lib'] == 'ambientcg']
    for i in range(0, len(want), 40):
        q = ','.join(want[i : i + 40])
        d = jget(
            f'https://ambientcg.com/api/v2/full_json?id={q}&include=tagData,displayData,dimensionsData,downloadData'
        )
        acg.update({a['assetId']: a for a in d['foundAssets']})
    items, seen = {}, set()
    for p in picks['picks']:
        add_pick(acg, items, old, p, seen)
    add_painted(items, old)
    save(
        CAT,
        {
            'about': 'Written by tools/library.py build from picks.json; do not edit by hand.',
            'built': datetime.date.today().isoformat(),
            'libraries': LIBRARIES,
            'gaps': picks.get('gaps', []),
            'items': dict(sorted(items.items())),
        },
    )
    print(len(items), 'surfaces in library/catalogue.json')


def fetched(i, res):
    return os.path.exists(os.path.join(MAPS, i, res, COLOUR_FILE))


def fetch_maps(i, m, rec, res, tmp):
    for k, f in m.items():
        data = get(f['url'])
        if hashlib.md5(data, usedforsecurity=False).hexdigest() != f['md5']:
            sys.exit(f'library.py: {i} {res} {k} does not match its checksum')
        with open(os.path.join(tmp, k + '.jpg'), 'wb') as fh:
            fh.write(data)
        rec['files'][k] = os.path.basename(f['url'])


def unpack_maps(rec, tmp, z):
    for n in z.namelist():
        base = os.path.basename(n)
        stem, ext = os.path.splitext(base)
        if ext.lower() not in ('.jpg', '.png'):
            continue
        key = next((v for k, v in ACG_MAPS.items() if stem.endswith('_' + k)), None)
        if not key:
            continue
        with open(os.path.join(tmp, key + ext.lower()), 'wb') as f:
            f.write(z.read(n))
        rec['files'][key] = base


def fetch_one(i, it, res):
    out = os.path.join(MAPS, i, res)
    m = it['maps'].get(res)
    if not m:
        print('  no', res, 'for', i)
        return
    if fetched(i, res):
        return
    tmp = out + '.part'
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    rec = {
        'asset': it['asset'],
        'library': it['library'],
        'licence': it['licence'],
        'date': datetime.date.today().isoformat(),
        'files': {},
    }
    if 'own' in m:
        derive(os.path.join(LIB, m['own']['file']), tmp, int(res[0]) * 1024, m['own']['rough'], m['own']['bump'])
        rec['files'] = {k: k + '.jpg' for k in ('color', 'normal', 'rough', 'ao', 'height')}
    elif 'zip' in m:
        data = get(m['zip']['url'])
        if len(data) != m['zip']['bytes']:
            sys.exit(f'library.py: {i} {res} zip is {len(data)} bytes, the catalogue says {m["zip"]["bytes"]}')
        rec['zip_sha256'] = hashlib.sha256(data).hexdigest()
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            unpack_maps(rec, tmp, z)
    else:
        fetch_maps(i, m, rec, res, tmp)
    if 'color' not in rec['files']:
        sys.exit(f'library.py: {i} {res} came with no colour map')
    save(os.path.join(tmp, 'source.json'), rec)
    shutil.rmtree(out, ignore_errors=True)
    os.replace(tmp, out)
    print('  fetched', i, res, ', '.join(sorted(rec['files'])))


def select(cat, which):
    items = cat['items']
    if which == 'all':
        return list(items)
    if which in items:
        return [which]
    hit = [i for i, it in items.items() if it['cat'] == which]
    if not hit:
        sys.exit(f'library.py: no surface or category {which}')
    return hit


def thumbs():
    from PIL import Image

    cat = load(CAT)
    os.makedirs(THUMBS, exist_ok=True)
    n = 0
    for i, it in cat['items'].items():
        src = next(
            (
                os.path.join(MAPS, i, r, f)
                for r in RES
                for f in (COLOUR_FILE, 'color.png')
                if os.path.exists(os.path.join(MAPS, i, r, f))
            ),
            None,
        )
        if not src:
            continue
        im = Image.open(src).convert('RGB')
        w, h = im.size
        im = im.crop((w // 4, h // 4, w * 3 // 4, h * 3 // 4))
        im.thumbnail((256, 256), Image.LANCZOS)
        im.save(os.path.join(THUMBS, i + WEBP), quality=80)
        it['thumb'] = f'thumbs/{i}.webp'
        n += 1
    save(CAT, cat)
    print(n, 'previews in library/thumbs/')


def gallery():
    cat = load(CAT)
    data = json.dumps(
        {'items': cat['items'], 'gaps': cat['gaps'], 'libraries': cat['libraries'], 'built': cat['built']},
        separators=(',', ':'),
    ).replace('</', '<\\/')
    page = open(os.path.join(LIB, 'gallery.template.html')).read().replace('/*DATA*/null', data)
    with open(os.path.join(LIB, 'gallery.html'), 'w') as f:
        f.write(page)
    print('wrote library/gallery.html,', len(cat['items']), 'surfaces')


def use(i, name):
    from PIL import Image

    cat = load(CAT)
    it = cat['items'].get(i)
    if not it:
        sys.exit(f'library.py: no surface {i}')
    res = next((r for r in RES if fetched(i, r)), None)
    if not res:
        sys.exit(f'library.py: fetch {i} first')
    d = os.path.join(MAPS, i, res)
    tex = os.path.join(ROOT, 'rig', 'textures')
    for k, suffix in (('color', ''), ('normal', '-n')):
        src = next((os.path.join(d, k + e) for e in ('.jpg', '.png') if os.path.exists(os.path.join(d, k + e))), None)
        if not src:
            sys.exit(f'library.py: {i} has no {k} map')
        Image.open(src).convert('RGB').resize((1024, 1024), Image.LANCZOS).save(
            os.path.join(tex, name + suffix + WEBP), quality=88
        )
    recp = os.path.join(tex, 'SOURCES.json')
    rec = load(recp, {})
    rec[name] = {
        'library': it['library'],
        'asset': it['asset'],
        'page': it['page'],
        'licence': it['licence'],
        'size_m': it.get('size_m'),
        'from_library': i,
        'date': datetime.date.today().isoformat(),
    }
    with open(recp, 'w') as f:
        json.dump(dict(sorted(rec.items())), f, indent=1)
        f.write('\n')
    print('made', name, 'in rig/textures from', i, f'({it["licence"]})')


if __name__ == '__main__':
    a = sys.argv[1:]
    res = a[a.index('--res') + 1] if '--res' in a else '1k'
    if res not in RES:
        sys.exit('library.py: --res is 1k or 2k')
    if a[:1] == ['build']:
        build()
    elif a[:1] == ['fetch'] and len(a) >= 2:
        cat = load(CAT)
        missed = []
        for i in select(cat, a[1]):
            try:
                fetch_one(i, cat['items'][i], res)
            except OSError as e:
                missed.append(i)
                print('  could not fetch', i, '-', getattr(e, 'reason', e))
        if missed:
            sys.exit(f'library.py: {len(missed)} not fetched: ' + ' '.join(missed))
    elif a[:1] == ['own']:
        own()
    elif a[:1] == ['thumbs']:
        thumbs()
    elif a[:1] == ['gallery']:
        gallery()
    elif a[:1] == ['use'] and len(a) >= 3:
        use(a[1], a[2])
    elif a[:1] == ['list']:
        for i, it in load(CAT)['items'].items():
            print(
                i.ljust(24),
                it['cat'].ljust(15),
                it['library'].ljust(11),
                ' '.join(r for r in RES if fetched(i, r)) or '-',
            )
    else:
        sys.exit(__doc__ if __doc__ else 'see the head of tools/library.py')
