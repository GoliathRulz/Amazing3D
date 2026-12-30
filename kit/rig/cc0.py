import json
import os
import sys
import datetime
import urllib.request
import io
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'textures')
REC = os.path.join(OUT, 'SOURCES.json')


def get(url):
    if not url.startswith('https://'):
        sys.exit('cc0: only https addresses are read, not ' + url)
    req = urllib.request.Request(url, headers={'User-Agent': 'char-rig/1.0'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def record():
    return json.load(open(REC)) if os.path.exists(REC) else {}


def save(rec):
    with open(REC, 'w') as f:
        json.dump(dict(sorted(rec.items())), f, indent=1)
        f.write('\n')


def polyhaven(asset, name, res='2k'):
    files = json.loads(get(f'https://api.polyhaven.com/files/{asset}'))
    info = json.loads(get(f'https://api.polyhaven.com/info/{asset}'))
    maps = {}
    for key, out in (('Diffuse', ''), ('nor_gl', '-n')):
        url = files[key][res]['jpg']['url']
        im = Image.open(io.BytesIO(get(url))).convert('RGB').resize((1024, 1024), Image.LANCZOS)
        im.save(os.path.join(OUT, name + out + '.webp'), quality=88)
        maps[key] = url
    mm = info.get('dimensions') or [1000, 1000]
    rec = record()
    rec[name] = {
        'library': 'Poly Haven',
        'asset': asset,
        'page': f'https://polyhaven.com/a/{asset}',
        'licence': 'CC0',
        'size_m': round(mm[0] / 1000, 3),
        'files': maps,
        'date': datetime.date.today().isoformat(),
    }
    save(rec)
    print('made', name, 'from', asset, '(CC0),', rec[name]['size_m'], 'm across')


if __name__ == '__main__':
    a = sys.argv[1:]
    if a and a[0] == 'polyhaven' and len(a) >= 3:
        polyhaven(a[1], a[2], a[a.index('--res') + 1] if '--res' in a else '2k')
    elif a and a[0] == 'list':
        rec = record()
        for f in sorted(os.listdir(OUT)):
            if f.endswith('.webp') and not f.endswith('-n.webp'):
                n = f[:-5]
                r = rec.get(n)
                print(n.ljust(22), (r['library'] + ' ' + r.get('asset', '') + ' ' + r['licence']) if r else 'NO RECORD')
    else:
        sys.exit(__doc__ if __doc__ else 'see the head of cc0.py')
