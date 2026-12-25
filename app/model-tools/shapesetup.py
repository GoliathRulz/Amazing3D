# app/model-tools/shapesetup.py - sets up the shape tools: the libraries, TripoSG's code and its weights.
# Flow: main() checks the room on the drive, makes a Python environment and installs the locked libraries (each file held
# to its SHA-256), fetches TripoSG's code at its pinned commit, then its weights file by file. The code and every weight
# are checked against the fingerprints in the rules pack's makeshape.py before they are kept. Last it starts the tools once.
# Run again after a stop, it keeps what is already whole and goes on from there.
# Works with: shape.rs (runs it with the model tools' Python), shapesteps.py, kit/tools/makeshape.py (the fingerprints).
# Usage: shapesetup.py <kit folder> <lock file> <shape folder>. The last line printed is what the person reads.
#        shapesetup.py --room <shape folder> prints, as JSON, that drive's free space and a roomier drive if it is short.
#        shapesetup.py --check <kit folder> <lock file> <shape folder> fetches nothing; exit 0 when what is there is
#        whole.
# Exit 0 set up, 3 it cannot be set up here or was stopped, 1 anything else.
import ctypes
import hashlib
import json
import os
import shutil
import sys
import tarfile
import urllib.error
import urllib.request

from shapesteps import leave, run, say, stop_asked

# Free space the setup needs on the drive, in GB: the tools come to about 13, and downloads need room while they unpack.
ROOM = 22
# A drive with less room than this, in GB, is called short, and a roomier one is offered.
CROWDED = 60
# What Windows calls a drive that is built in.
FIXED = 3
# The longest the libraries may take to install, and to start once, in seconds.
INSTALL_SECONDS = 2 * 60 * 60
START_SECONDS = 10 * 60
# How much of a download is read at a time, and how long a silent connection is waited for, in seconds.
PIECE = 1 << 22
QUIET = 60
# What proves the libraries work: the graphics card adds two numbers.
PROOF = 'import torch, diffusers, transformers, cv2; t = torch.ones(2, device="cuda"); assert float(t.sum()) == 2.0'


def mark_of(folder, path):
    """Returns where the fingerprint a weight file was checked against is noted, outside the weights folder."""
    return os.path.join(folder, 'marks', os.path.relpath(path, folder) + '.sha256')


def kept(folder, path, want, name):
    """Whether a weight file already there is the one wanted. Its fingerprint is worked out once and noted, so a later
    setup or check reads the note; a file from other pins is not the one wanted, and is fetched again."""
    if not os.path.isfile(path):
        return False
    mark = mark_of(folder, path)
    if os.path.isfile(mark) and open(mark).read().strip() == want:
        return True
    say(folder, 'Checking ' + name)
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while piece := f.read(PIECE):
            h.update(piece)
    if h.hexdigest() != want:
        return False
    note(mark, want)
    return True


def note(mark, want):
    """Notes the fingerprint a weight file was checked against."""
    os.makedirs(os.path.dirname(mark), exist_ok=True)
    with open(mark, 'w') as f:
        f.write(want)


def fetch(folder, url, path, want, name):
    """Downloads one file, going on from what an earlier try left, and keeps it only when its SHA-256 is the one wanted."""
    if kept(folder, path, want, name):
        return
    if os.path.isfile(path):
        os.remove(path)
    part = path + '.part'
    os.makedirs(os.path.dirname(path), exist_ok=True)
    have = os.path.getsize(part) if os.path.exists(part) else 0
    ask = urllib.request.Request(url, headers={'User-Agent': 'Amazing3D', 'Range': 'bytes=%d-' % have})
    try:
        with urllib.request.urlopen(ask, timeout=QUIET) as r:
            have = have if r.status == 206 else 0
            whole = have + int(r.headers.get('Content-Length') or 0)
            with open(part, 'ab' if have else 'wb') as f:
                while piece := r.read(PIECE):
                    f.write(piece)
                    have += len(piece)
                    say(folder, 'Downloading %s: %.1f of %.1f GB' % (name, have / 1e9, whole / 1e9))
                    stop_asked(folder)
        # a connection that closes early gives no error: what came is kept, and the next try goes on from it
        if have < whole:
            leave('The download of %s was cut off. Set up again goes on from here.' % name)
    except urllib.error.HTTPError as e:
        # 416: the earlier try already holds every byte, and only the check below is left
        if e.code != 416:
            leave('%s could not be downloaded (%s). Set up again goes on from here.' % (name, e))
    except OSError as e:
        leave('%s could not be downloaded (%s). Set up again goes on from here.' % (name, e))
    say(folder, 'Checking ' + name)
    h = hashlib.sha256()
    with open(part, 'rb') as f:
        while piece := f.read(PIECE):
            h.update(piece)
    if h.hexdigest() != want:
        os.remove(part)
        leave('%s did not match its fingerprint, so it was thrown away. Set up again fetches it afresh.' % name)
    os.replace(part, path)
    note(mark_of(folder, path), want)


def code(folder, kit):
    """Fetches TripoSG's code at its pinned commit and keeps only its own Python files, checked against their fingerprint."""
    home = os.path.join(folder, 'code')
    if os.path.isdir(home) and kit.code_digest(home) == kit.CODE['sha256']:
        return
    say(folder, "Downloading the shape maker's code")
    fresh = os.path.join(folder, 'code-new')
    shutil.rmtree(fresh, ignore_errors=True)
    repo = kit.CODE['source'].removeprefix('https://github.com/')
    url = 'https://codeload.github.com/%s/tar.gz/%s' % (repo, kit.CODE['commit'])
    try:
        with (
            urllib.request.urlopen(url, timeout=QUIET) as r,
            tarfile.open(fileobj=r, mode='r|gz') as pack,
        ):
            for item in pack:
                inner = item.name.partition('/')[2]
                if item.isfile() and (inner.startswith('triposg/') or inner in ('scripts/image_process.py', 'LICENSE')):
                    item.name = inner
                    pack.extract(item, fresh, filter='data')
    except (OSError, tarfile.TarError) as e:
        leave("The shape maker's code could not be downloaded (%s). Set up again to retry." % e)
    if kit.code_digest(fresh) != kit.CODE['sha256']:
        shutil.rmtree(fresh, ignore_errors=True)
        leave("The shape maker's code did not match its fingerprint, so it was thrown away.")
    shutil.rmtree(home, ignore_errors=True)
    os.replace(fresh, home)


def libraries(folder, lock):
    """Makes the shape tools' own Python environment with exactly the locked libraries, unless it is already whole."""
    venv = os.path.join(folder, 'venv')
    py = os.path.join(venv, 'Scripts', 'python.exe') if os.name == 'nt' else os.path.join(venv, 'bin', 'python')
    mark = os.path.join(folder, 'libraries.sha256')
    with open(lock, 'rb') as f:
        now = hashlib.sha256(f.read()).hexdigest()
    if os.path.isfile(py) and os.path.isfile(mark) and open(mark).read() == now:
        return py
    shutil.rmtree(venv, ignore_errors=True)
    say(folder, 'Installing the libraries: this is the longest quiet part')
    got, said = run(folder, [sys.executable, '-m', 'venv', venv], START_SECONDS)
    if not got:
        flags = '--disable-pip-version-check --no-input --no-cache-dir --require-hashes --no-deps --only-binary :all: -r'
        got, said = run(folder, [py, '-m', 'pip', 'install', *flags.split(), lock], INSTALL_SECONDS)
    if got:
        leave('The libraries could not be installed: ' + last(said))
    with open(mark, 'w') as f:
        f.write(now)
    return py


def last(said):
    """Returns the line that names the fault: the last one marked ERROR, else the last with words on it."""
    lines = [x.strip() for x in said.splitlines() if x.strip()]
    marked = [x for x in lines if x.startswith('ERROR:')]
    return (marked or lines or ['no reason given'])[-1]


def drives():
    """Lists this computer's own drives, by their root. Drives that can be pulled out and network drives are left out."""
    if os.name != 'nt':
        return []
    kind = ctypes.windll.kernel32.GetDriveTypeW
    return [root for root in os.listdrives() if kind(root) == FIXED]


def free_gb(path):
    """Returns the free space, in GB, of the drive a path is on, whether or not the path exists yet."""
    while not os.path.isdir(path) and os.path.dirname(path) != path:
        path = os.path.dirname(path)
    return shutil.disk_usage(path).free / 1e9


def room(folder, roots):
    """
    Tells how much room the folder's drive has, and names a roomier drive when that one is short: it cannot hold the
    tools, or it is a small system drive they would crowd.
    """
    here = free_gb(folder)
    said = {'free': round(here)}
    others = []
    for root in roots:
        try:
            others.append((free_gb(root), root))
        except OSError:
            continue
    best = max(others, default=(0, ''))
    if here < CROWDED and best[0] >= ROOM and best[0] > here:
        said['better'] = {'drive': best[1], 'free': round(best[0])}
    return said


def whole(folder, kit, lock):
    """Whether the libraries, code and weights already there are the ones the app and rules pack want. Fetches nothing."""
    venv = os.path.join(folder, 'venv')
    py = os.path.join(venv, 'Scripts', 'python.exe') if os.name == 'nt' else os.path.join(venv, 'bin', 'python')
    mark = os.path.join(folder, 'libraries.sha256')
    with open(lock, 'rb') as f:
        now = hashlib.sha256(f.read()).hexdigest()
    if not (os.path.isfile(py) and os.path.isfile(mark) and open(mark).read() == now):
        return False
    home = os.path.join(folder, 'code')
    if not (os.path.isdir(home) and kit.code_digest(home) == kit.CODE['sha256']):
        return False
    files = kit.WEIGHTS['files'].items()
    return all(kept(folder, os.path.join(folder, 'weights', *n.split('/')), w, 'the shape model') for n, w in files)


def main():
    """Sets up what is missing, in the order that finds a problem soonest, and starts the tools once."""
    if sys.argv[1] == '--room':
        print(json.dumps(room(os.path.abspath(sys.argv[2]), drives())))
        return
    check = sys.argv[1] == '--check'
    if check:
        del sys.argv[1]
    kit_folder, lock, folder = (os.path.abspath(p) for p in sys.argv[1:4])
    os.makedirs(folder, exist_ok=True)
    sys.path.insert(0, os.path.join(kit_folder, 'tools'))
    import makeshape as kit

    if check:
        if not whole(folder, kit, lock):
            leave('The shape tools need setting up again.')
        print('The shape tools you have are whole.')
        return
    done = os.path.isfile(os.path.join(folder, 'libraries.sha256'))
    free = shutil.disk_usage(folder).free / 1e9
    if not done and free < ROOM:
        leave('The shape tools need %d GB free on that drive and it has %.0f GB. Pick another folder.' % (ROOM, free))
    code(folder, kit)
    py = libraries(folder, lock)
    say(folder, 'Starting the tools once')
    got, said = run(folder, [py, '-c', PROOF], START_SECONDS)
    if got:
        leave('The shape tools do not start on this machine: ' + last(said))
    base = '%s/resolve/%s/' % (kit.WEIGHTS['source'], kit.WEIGHTS['revision'])
    for i, (name, want) in enumerate(kit.WEIGHTS['files'].items(), 1):
        label = 'the shape model, file %d of %d' % (i, len(kit.WEIGHTS['files']))
        fetch(folder, base + name, os.path.join(folder, 'weights', *name.split('/')), want, label)
    print('The shape tools are set up.')


if __name__ == '__main__':
    main()
