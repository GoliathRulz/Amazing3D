"""Make the model's shape: a locked set of seven views becomes a measured 3D shape on this machine's graphics card (L1230).

Usage: python tools/makeshape.py <out_dir> --art front=f.png side=s.png back=b.png q045=.. q315=.. q135=.. q225=..
           [--from front] [--seeds 42,7] [--height 1.75] [--faces 60000] [--steps 50] [--guidance 7.0]
           [--lock views.lock.json] [--allow-missing] [--min-free 8] [--min-gpu 7] [--busy-cmd "<command>"] [--wait 0]
           [--code DIR] [--weights DIR] [--python EXE] [--bpy EXE] [--verify] [--check]
  --from      the view the shape is made from. TripoSG reads ONE picture: the others lock the set and pick the best seed
              (a four-legged animal is made from a three-quarter view on all fours)
  --lock      a lock file from an earlier run: a view changed since then is refused
  --min-free  GB of the computer's own memory that must be free; --min-gpu the same for the graphics card
  --busy-cmd  a command that exits 0 only when no other heavy job runs. Any other exit, or no answer, counts as busy
  --wait      minutes to wait for room (looks once a minute); 0 stops at once
  --bpy       the Python that has bpy, for tools/layover.py; the one running this tool unless named
  --verify    hash the weights again even when their files have not changed since the last good check
  --check     check the views, the code, the weights and the room, then stop before making anything
  The folders, the Pythons and the busy command may come from MAKESHAPE_CODE, MAKESHAPE_WEIGHTS, MAKESHAPE_PYTHON,
  MAKESHAPE_BPY and MAKESHAPE_BUSY_CMD.

Flow: check every view is a cut-out and matches its lock, hold the code and weights to their pinned hashes, wait for or
refuse on memory and other jobs, start tools/triposgrun.py for the seeds, fit them to the front, side and back with
tools/shapepick.py, stand every seed with its own fit (tools/meshprep.py), score each with tools/layover.py and keep the
one with the highest mean layover (L1232). Writes <out>/carve.obj (what the rig tools read), <out>/shape.glb (in metres,
feet on the floor), raw-s<seed>.glb (never changed), stand-s<seed>/ (each seed stood and scored), views.lock.json and
makeshape.json (both scores of every seed).
Exit 0 made, 1 a step failed, 2 bad input or a hash that does not match, 4 no room or another job is running.
Works with: tools/triposgrun.py, tools/shapepick.py, tools/meshprep.py, tools/layover.py, tools/recipe.py (its step).
"""

import argparse
import ctypes
import hashlib
import json
import os
import platform
import re
import shlex
import shutil
import subprocess
import sys
import time

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
VIEWS = ('front', 'side', 'back', 'q045', 'q315', 'q135', 'q225')
CODE = {
    'source': 'https://github.com/VAST-AI-Research/TripoSG',
    'commit': 'fc5c40990181e2a756c4e0b1c2f4d6b5202faf8c',
    'licence': 'MIT',
    'sha256': '067b1d335ed80c2db9d576b98ce74652e4b5db7f170f9981289a9eacfa36e3d2',
}
WEIGHTS = {
    'source': 'https://huggingface.co/VAST-AI/TripoSG',
    'revision': '2c1c516d22d58db486a058d98d31bb6177344e06',
    'licence': 'MIT',
    'files': {
        'transformer/diffusion_pytorch_model.safetensors': (
            '9192b5923f7b605b394192809aa2ceb73bf0f4009674d8e3b999b45bb97d4bf2'
        ),
        'image_encoder_dinov2/model.safetensors': '399fba97a95f22c36834418bc69373364a99af3a1153da1c0fb31db567c92e23',
        'vae/diffusion_pytorch_model.safetensors': 'a2e667c24927a5a35e5f19fcb4c75890e9399aa966b6db8131d7df733a750c8b',
        'feature_extractor_dinov2/preprocessor_config.json': '14e780d86fa1861f8751f868d7f45425b5feb55c38ca26f152ca5097ab30f828',
        'image_encoder_dinov2/config.json': '8ed81b0d5ffd2c8b2cecd7dc1326d3eefa409bc9d525537b6b2a3c70a992fd02',
        'model_index.json': '750af638d10fc67a5f43d19ef0a0d1d3d446174e24b73bddd0a49226016c80c2',
        'scheduler/scheduler_config.json': 'ea7c9b4d502dcaba97cd85291cfd7dbd3c6c82cbc4c775af5c6d9224864279c9',
        'transformer/config.json': '54ad779e68f9bc7303122cdf291f6db48dec7c67e41d28c05ac359daf914128a',
        'vae/config.json': '2fb6ba9b364d42c9681879dca0f7edcb978f2db974a1ca4b15d28f9b15a5baed',
    },
}
STAMP = os.path.join(os.path.expanduser('~'), '.cache', 'character-rig-kit', 'makeshape-weights.json')
GUEST_FREE = 4.5


def stop(message, code):
    """Print why the run ends and leave with that exit code."""
    print('makeshape: ' + message, flush=True)
    sys.exit(code)


def digest(path):
    """Return the SHA-256 of a file, read in pieces so a large one takes little memory."""
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 22), b''):
            h.update(block)
        if hasattr(os, 'posix_fadvise'):
            os.posix_fadvise(f.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
    return h.hexdigest()


def code_digest(folder):
    """Return one SHA-256 over TripoSG's Python files, the same whichever line endings the checkout has."""
    names = [os.path.join('scripts', 'image_process.py')]
    for base, _, files in os.walk(os.path.join(folder, 'triposg')):
        names += [os.path.relpath(os.path.join(base, f), folder) for f in files if f.endswith('.py')]
    h = hashlib.sha256()
    for name in sorted(n.replace(os.sep, '/') for n in names):
        body = open(os.path.join(folder, name), 'rb').read().replace(b'\r\n', b'\n')
        h.update(name.encode() + b'\0' + hashlib.sha256(body).digest())
    return h.hexdigest()


def check_view(name, path):
    """Return what is wrong with a view as a cut-out picture, or None when it can be used."""
    if not os.path.isfile(path):
        return '%s: no such file: %s' % (name, path)
    with Image.open(path) as im:
        if im.mode != 'RGBA':
            return '%s is %s, not a cut-out (RGBA with a clear ground)' % (name, im.mode)
        a = np.asarray(im)[..., 3]
    if (a < 13).mean() < 0.01 or (a > 242).mean() < 0.01:
        return '%s has no clear ground or no solid figure' % name
    return None


def check_views(o, art):
    """Hold the view set to its seven names, the cut-out rule and its lock, and return the SHA-256 of each view."""
    if set(art) - set(VIEWS):
        stop('unknown view: %s (views: %s)' % (', '.join(sorted(set(art) - set(VIEWS))), ', '.join(VIEWS)), 2)
    missing = [v for v in VIEWS if v not in art]
    if missing and not o.allow_missing:
        stop('the set lacks %s: seven views first, or --allow-missing' % ', '.join(missing), 2)
    if not {'front', 'side', o.view} <= set(art):
        stop('front, side and the --from view are always needed', 2)
    wrong = [w for w in (check_view(k, p) for k, p in art.items()) if w]
    if wrong:
        stop('; '.join(wrong), 2)
    now = {k: digest(p) for k, p in art.items()}
    if o.lock:
        held = json.load(open(o.lock))['views']
        changed = sorted(k for k in set(held) | set(now) if held.get(k) != now.get(k))
        if changed:
            stop('changed since the set was locked: ' + ', '.join(changed), 2)
    return now


def check_model(o):
    """Hold TripoSG's code and weights to their pins; a weight file unchanged since a good check is not read again."""
    for label, folder in (('--code', o.code), ('--weights', o.weights)):
        if not folder or not os.path.isdir(folder):
            stop('%s is not a folder: %s' % (label, folder), 2)
    got = code_digest(o.code)
    if got != CODE['sha256']:
        stop('the TripoSG code is not commit %s unchanged (digest %s)' % (CODE['commit'][:8], got), 2)
    seen = {}
    for name in WEIGHTS['files']:
        path = os.path.realpath(os.path.join(o.weights, name))
        if not os.path.isfile(path):
            stop('the weights lack %s (revision %s)' % (name, WEIGHTS['revision'][:8]), 2)
        s = os.stat(path)
        seen[name] = [path, s.st_size, s.st_mtime_ns, WEIGHTS['files'][name]]
    try:
        known = json.load(open(STAMP))
    except (OSError, ValueError):
        known = {}
    for name, now in sorted(seen.items(), key=lambda row: row[1][1]):
        if o.verify or known.get(name) != now:
            got = digest(now[0])
            if got != WEIGHTS['files'][name]:
                stop('%s does not match its pinned SHA-256 (got %s)' % (name, got), 2)
    os.makedirs(os.path.dirname(STAMP), exist_ok=True)
    json.dump(seen, open(STAMP, 'w'), indent=1)


def linux_free():
    """Return this Linux system's available memory in GB."""
    text = open('/proc/meminfo').read()
    return int(re.search(r'MemAvailable:\s+(\d+)', text).group(1)) / 2**20


def windows_free():
    """Return the free memory of the Windows this Python runs on, in GB."""

    class Status(ctypes.Structure):
        """The record Windows fills in with its memory counts."""

        _fields_ = [('length', ctypes.c_ulong), ('load', ctypes.c_ulong)]
        _fields_ += [(n, ctypes.c_ulonglong) for n in ('total', 'free', 'ptotal', 'pfree', 'vtotal', 'vfree', 'ext')]

    s = Status()
    s.length = ctypes.sizeof(s)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)):
        raise OSError('Windows gave no memory reading')
    return s.free / 2**30


def host_free():
    """Return the computer's own free memory in GB: a Linux guest on Windows (WSL) asks Windows, not itself."""
    if os.name == 'nt':
        return windows_free()
    if 'microsoft' not in platform.release().lower():
        return linux_free()
    shell = shutil.which('powershell.exe') or '/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe'
    ask = '(Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory'
    said = subprocess.run(
        [shell, '-NoProfile', '-Command', ask], capture_output=True, text=True, timeout=60, cwd='/mnt/c', check=True
    )
    return int(said.stdout.strip()) / 2**20


def gpu_free():
    """Return the graphics card's free memory in GB, as its driver tells it."""
    said = subprocess.run(
        ['nvidia-smi', '--query-gpu=memory.free', '--format=csv,noheader,nounits'],
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )
    return int(said.stdout.split()[0]) / 1024


def no_room(o):
    """Return why a shape cannot start now, or None. A reading that fails counts as no room."""
    try:
        free, gpu = host_free(), gpu_free()
        if free < o.min_free:
            return 'only %.1f GB of memory free, %.1f needed' % (free, o.min_free)
        if platform.system() == 'Linux' and linux_free() < GUEST_FREE:
            return 'only %.1f GB free inside this Linux guest, %.1f needed' % (linux_free(), GUEST_FREE)
        if gpu < o.min_gpu:
            return 'only %.1f GB free on the graphics card, %.1f needed' % (gpu, o.min_gpu)
        if o.busy_cmd:
            said = subprocess.run(shlex.split(o.busy_cmd), capture_output=True, text=True, timeout=90)
            if said.returncode:
                return 'another job is running: ' + ((said.stdout.strip() or said.stderr.strip())[:160] or 'no answer')
    except (OSError, ValueError, IndexError, subprocess.SubprocessError) as e:
        return 'no reading (%s)' % e
    return None


def wait_for_room(o):
    """Return once there is room, looking once a minute; stop with exit 4 when the waiting time is over."""
    end = time.time() + o.wait * 60
    while True:
        why = no_room(o)
        if not why:
            return
        if time.time() >= end:
            stop('not started: ' + why, 4)
        print('makeshape: waiting: ' + why, flush=True)
        time.sleep(min(60, max(1, end - time.time())))


def check_bpy(o):
    """Refuse a --bpy Python without bpy now, not after the shapes are made."""
    ask = "import importlib.util as u, sys; sys.exit(0 if u.find_spec('bpy') else 9)"
    try:
        code = subprocess.run([o.bpy, '-c', ask], capture_output=True, timeout=60).returncode
    except (OSError, subprocess.SubprocessError) as e:
        code = e
    if code:
        stop('%s has no bpy, which scores the shapes (--bpy or MAKESHAPE_BPY): %s' % (o.bpy, code), 2)


def step(o, name, args, good=(0,), python=None, tag=''):
    """Run one tool in TripoSG's Python or the one named, keep its log, and return its output; stop when it fails."""
    said = subprocess.run([python or o.python, os.path.join(HERE, name)] + args, capture_output=True, text=True)
    open(os.path.join(o.out, name[:-3] + tag + '.log'), 'w').write(said.stdout + said.stderr)
    if said.returncode not in good:
        stop('%s failed (exit %d): %s' % (name, said.returncode, (said.stdout + said.stderr)[-900:]), 1)
    return said.stdout


def stand(o, seed, body, fit, outline, side_turn):
    """Stand one seed with its own fit in stand-s<seed>/ and return its layover: each view's score and their mean."""
    folder = os.path.join(o.out, 'stand-s%d' % seed)
    tag = '-s%d' % seed
    turn = ['--pitch=%s' % fit['pitch'], '--yaw=%s' % fit['yaw']]
    step(o, 'meshprep.py', [body, folder, '--height', str(o.height)] + turn, tag=tag)
    look = os.path.join(folder, 'look.glb')
    if not os.path.exists(look):
        stop('meshprep.py wrote no look.glb for seed %d' % seed, 1)
    scored = os.path.join(folder, 'layover')
    read = os.path.join(scored, 'layover.json')
    if os.path.exists(read):
        os.remove(read)
    args = ['--', look, scored, '--art'] + outline + ['--turn', 'side=%d' % side_turn]
    step(o, 'layover.py', args, good=(0, 3), python=o.bpy, tag=tag)
    views = {k: v['layover'] for k, v in json.load(open(read))['views'].items()}
    return {'mean': round(sum(views.values()) / len(views), 4), 'views': views}


def choose(o, art, made):
    """Score every seed by the picker and by the layover, put the best in <out>, and return its seed and both orders."""
    outline = ['%s=%s' % (v, art[v]) for v in ('front', 'side', 'back') if v in art]
    picked = os.path.join(o.out, 'pick')
    step(o, 'shapepick.py', [m['body'] for m in made] + ['--art'] + outline + ['--out', picked], good=(0, 3))
    ranked = json.load(open(os.path.join(picked, 'shapepick.json')))['candidates']
    by_name = {os.path.basename(m['body']): m for m in made}
    ranked = [(by_name[os.path.basename(c['file'])], c) for c in ranked]
    side_turn = 270 if ranked[0][1]['side_sign'] > 0 else 90
    for m, c in ranked:
        m['pick'] = {k: c[k] for k in ('score', 'clean', 'fit', 'views')}
        m['layover'] = stand(o, m['seed'], m['body'], c['fit'], outline, side_turn)
    order = [m['seed'] for m, _ in ranked]
    by_layover = [m['seed'] for m, _ in sorted(ranked, key=lambda row: -row[0]['layover']['mean'])]
    best = by_layover[0]
    folder = os.path.join(o.out, 'stand-s%d' % best)
    for src, dst in (('carve.obj',) * 2, ('meshprep.json',) * 2, ('look.glb',) * 2, ('look.glb', 'shape.glb')):
        shutil.copyfile(os.path.join(folder, src), os.path.join(o.out, dst))
    for m, _ in ranked:
        print('makeshape: seed %d: picker %.4f, layover %.4f' % (m['seed'], m['pick']['score'], m['layover']['mean']))
    if order != by_layover:
        print(
            'makeshape: the orders disagree: picker %s, layover %s; the layover decides (L1232)' % (order, by_layover)
        )
    return best, {'shapepick': order, 'layover': by_layover, 'agree': order == by_layover, 'side_turn': side_turn}


def options():
    """Read the command line, with folders, Python and busy command also taken from the environment."""
    env = os.environ.get
    ap = argparse.ArgumentParser(description='Make a 3D shape from a locked view set (L1230).')
    ap.add_argument('out')
    ap.add_argument('--art', nargs='+', required=True)
    ap.add_argument('--from', dest='view', default='front', choices=VIEWS)
    ap.add_argument('--seeds', default='42,7')
    ap.add_argument('--height', type=float, default=1.75)
    ap.add_argument('--faces', type=int, default=60000)
    ap.add_argument('--steps', type=int, default=50)
    ap.add_argument('--guidance', type=float, default=7.0)
    ap.add_argument('--lock')
    ap.add_argument('--allow-missing', action='store_true')
    ap.add_argument('--min-free', type=float, default=8.0)
    ap.add_argument('--min-gpu', type=float, default=7.0)
    ap.add_argument('--busy-cmd', default=env('MAKESHAPE_BUSY_CMD'))
    ap.add_argument('--wait', type=float, default=0.0)
    ap.add_argument('--code', default=env('MAKESHAPE_CODE'))
    ap.add_argument('--weights', default=env('MAKESHAPE_WEIGHTS'))
    ap.add_argument('--python', default=env('MAKESHAPE_PYTHON') or sys.executable)
    ap.add_argument('--bpy', default=env('MAKESHAPE_BPY') or sys.executable)
    ap.add_argument('--verify', action='store_true')
    ap.add_argument('--check', action='store_true')
    return ap.parse_args()


def main():
    """Check, wait, make the seeds, and keep the one that lies best on the art, stood in the kit's frame."""
    o = options()
    if any('=' not in a for a in o.art) or not re.fullmatch(r'\d+(,\d+)*', o.seeds):
        stop('--art takes name=file pairs and --seeds whole numbers', 2)
    art = {k: os.path.abspath(p) for k, p in (a.split('=', 1) for a in o.art)}
    o.out = os.path.abspath(o.out)
    views = check_views(o, art)
    check_bpy(o)
    check_model(o)
    wait_for_room(o)
    if o.check:
        stop('ready: %d views, code and weights as pinned, room to run' % len(views), 0)
    os.makedirs(o.out, exist_ok=True)
    json.dump({'views': views}, open(os.path.join(o.out, 'views.lock.json'), 'w'), indent=1)
    seeds = [int(s) for s in o.seeds.split(',')]
    job = {k: getattr(o, k) for k in ('code', 'weights', 'out', 'steps', 'guidance', 'faces')}
    job.update({'image': art[o.view], 'seeds': seeds, 'crumb': 0.04})
    job_path = os.path.join(o.out, 'job.json')
    json.dump(job, open(job_path, 'w'), indent=1)
    lines = [x for x in step(o, 'triposgrun.py', [job_path]).splitlines() if x.startswith('{"seed"')]
    made = [json.loads(x) for x in lines]
    if [m['seed'] for m in made] != seeds:
        stop('the worker made %d of %d shapes' % (len(made), len(seeds)), 1)
    best, orders = choose(o, art, made)
    shape = os.path.join(o.out, 'shape.glb')
    report = {
        'from': o.view,
        'views': views,
        'code': CODE,
        'weights': WEIGHTS,
        'settings': {'steps': o.steps, 'guidance': o.guidance, 'faces': o.faces, 'height': o.height},
        'seeds': made,
        'picked': best,
        'orders': orders,
        'shape': {'file': shape, 'sha256': digest(shape)},
    }
    json.dump(report, open(os.path.join(o.out, 'makeshape.json'), 'w'), indent=1)
    print('makeshape: %s from the %s view, seed %d of %s' % (shape, o.view, best, o.seeds))


if __name__ == '__main__':
    main()
