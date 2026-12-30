# app/model-tools/personsetup.py - sets up the person tools: MediaPipe's libraries, its two models and MakeHuman's data.
# Flow: main() checks the room on the drive, makes a Python environment with the locked libraries (each file held to
# its SHA-256, through shapesetup.py's libraries()), fetches the face points model and the picture segmenter,
# MakeHuman's CC0 body data at its pinned commit and MakeHuman's CC0 system assets (the hair), each checked against
# the fingerprint below before it is kept, and last starts the libraries once. Run again after a stop, it keeps what
# is already whole.
# Every source and fingerprint is fixed here: nothing the window sends can name another.
# Works with: person.rs (runs it with the model tools' Python), shapesetup.py and shapesteps.py (fetching, installing,
# progress and Stop), autoperson.py (reads the same folder through where()).
# Usage: personsetup.py <lock file> <person folder>. The last line printed is what the person reads.
#        personsetup.py --check <lock file> <person folder> fetches nothing; exit 0 when what is there is whole.
# Exit 0 set up, 3 it cannot be set up here or was stopped, 1 anything else.
import hashlib
import os
import shutil
import sys
import tarfile
import urllib.request

from shapesetup import QUIET, fetch, kept, last, libraries
from shapesteps import leave, run, say

# Free space the setup needs on the drive, in GB: the tools come to about 1, and downloads need room while they unpack.
ROOM = 3
# The longest the libraries may take to start once, in seconds.
START_SECONDS = 10 * 60
# What proves the libraries work: MediaPipe's picture tasks load.
PROOF = 'from mediapipe.tasks.python import vision; import cv2, numpy'
# The two MediaPipe models (Apache 2.0, Google's model cards), each at its numbered version, by the name it is kept as.
MODELS = {
    'face_landmarker.task': (
        'https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/'
        'face_landmarker.task',
        '64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff',
    ),
    'selfie_multiclass_256x256.tflite': (
        'https://storage.googleapis.com/mediapipe-models/image_segmenter/selfie_multiclass_256x256/float32/1/'
        'selfie_multiclass_256x256.tflite',
        'c6748b1253a99067ef71f7e26ca71096cd449baefa8f101900ea23016507e0e0',
    ),
}
# MakeHuman's body data at one commit: only the folders its LICENSE.ASSETS.md releases CC0 that the kit reads, and that
# licence. The program itself is AGPL and none of it is kept. sha256 is data_digest() of what is kept.
DATA = {
    'repo': 'makehumancommunity/makehuman',
    'commit': 'a8bc2d54ff0ac92e78ff71431b1023eda42bf482',
    'keep': ('makehuman/data/3dobjs/', 'makehuman/data/targets/', 'makehuman/data/rigs/', 'makehuman/data/eyes/'),
    'licence': 'LICENSE.ASSETS.md',
    'sha256': '533aec0f2aeedadf7a41116999f1fc46f3865229650f36478dfdc0a9a881ec7b',
}
# The hair the kit puts on a person, kept as downloaded (the kit reads each zip itself): MakeHuman's system assets
# (every one of its 94 assets marked CC0 in the pack's own list) and the community hair packs hair01 (25 styles, all
# marked CC0) and hair02 (21 styles by Elvaerwyn, all marked CC-BY: a person wearing one names the author, see NOTICE).
# The kit's hair step tries every style and keeps the one most like the art.
PACKS = (
    (
        'https://files.makehumancommunity.org/asset_packs/makehuman_system_assets/makehuman_system_assets_cc0.zip',
        'b542127a8e25547c7c29c19f2d1d2adb9a664c80396ecd694095dbc8028a0107',
    ),
    (
        'https://files.makehumancommunity.org/asset_packs/hair01/hair01_cc0.zip',
        '49445d69848a313ec41a9970f6a0fe4bcf925c9f1c6ef40a76f119c2e07940c9',
    ),
    (
        'https://files.makehumancommunity.org/asset_packs/hair02/hair02_ccby.zip',
        'c681e5efd37df4007a52253a8d071aedbfe3b614f199d8dae4ae76d5bd7d95c9',
    ),
)


def where(folder):
    """The paths autoperson.py hands the kit: the person tools' Python, the two models, the data and the packs."""
    venv = os.path.join(folder, 'venv')
    py = os.path.join(venv, 'Scripts', 'python.exe') if os.name == 'nt' else os.path.join(venv, 'bin', 'python')
    return {
        'mp': py,
        'landmarker': os.path.join(folder, 'models', 'face_landmarker.task'),
        'segmenter': os.path.join(folder, 'models', 'selfie_multiclass_256x256.tflite'),
        'data': os.path.join(folder, 'makehuman', 'makehuman', 'data'),
        'packs': os.path.join(folder, 'packs'),
    }


def data_digest(home):
    """One fingerprint for a folder: each file's path and SHA-256, in path order."""
    h = hashlib.sha256()
    for top, dirs, files in os.walk(home):
        dirs.sort()
        for name in sorted(files):
            p = os.path.join(top, name)
            with open(p, 'rb') as f:
                one = hashlib.sha256(f.read()).hexdigest()
            h.update(('%s %s\n' % (os.path.relpath(p, home).replace(os.sep, '/'), one)).encode())
    return h.hexdigest()


def data(folder):
    """Fetches MakeHuman's CC0 body data at its pinned commit, keeping its licence and the folders the kit reads."""
    home = os.path.join(folder, 'makehuman')
    if os.path.isdir(home) and data_digest(home) == DATA['sha256']:
        return
    say(folder, "Downloading MakeHuman's body data")
    fresh = os.path.join(folder, 'makehuman-new')
    shutil.rmtree(fresh, ignore_errors=True)
    url = 'https://codeload.github.com/%s/tar.gz/%s' % (DATA['repo'], DATA['commit'])
    try:
        with (
            urllib.request.urlopen(url, timeout=QUIET) as r,
            tarfile.open(fileobj=r, mode='r|gz') as pack,
        ):
            for item in pack:
                inner = item.name.partition('/')[2]
                if item.isfile() and (inner.startswith(DATA['keep']) or inner == DATA['licence']):
                    item.name = inner
                    pack.extract(item, fresh, filter='data')
    except (OSError, tarfile.TarError) as e:
        leave("MakeHuman's body data could not be downloaded (%s). Set up again to retry." % e)
    if data_digest(fresh) != DATA['sha256']:
        shutil.rmtree(fresh, ignore_errors=True)
        leave("MakeHuman's body data did not match its fingerprint, so it was thrown away.")
    shutil.rmtree(home, ignore_errors=True)
    os.replace(fresh, home)


def whole(folder, lock):
    """Whether the libraries, models, data and pack already there are the ones wanted. Fetches nothing."""
    py = where(folder)['mp']
    mark = os.path.join(folder, 'libraries.sha256')
    with open(lock, 'rb') as f:
        now = hashlib.sha256(f.read()).hexdigest()
    if not (os.path.isfile(py) and os.path.isfile(mark) and open(mark).read() == now):
        return False
    home = os.path.join(folder, 'makehuman')
    if not (os.path.isdir(home) and data_digest(home) == DATA['sha256']):
        return False
    files = [(os.path.join(folder, 'models', n), w) for n, (_, w) in MODELS.items()]
    files += [(os.path.join(folder, 'packs', os.path.basename(url)), want) for url, want in PACKS]
    return all(kept(folder, p, w, os.path.basename(p)) for p, w in files)


def main():
    """Sets up what is missing, in the order that finds a problem soonest, and starts the libraries once."""
    check = sys.argv[1] == '--check'
    if check:
        del sys.argv[1]
    lock, folder = (os.path.abspath(p) for p in sys.argv[1:3])
    os.makedirs(folder, exist_ok=True)
    if check:
        if not whole(folder, lock):
            leave('The person tools need setting up again.')
        print('The person tools you have are whole.')
        return
    done = os.path.isfile(os.path.join(folder, 'libraries.sha256'))
    free = shutil.disk_usage(folder).free / 1e9
    if not done and free < ROOM:
        leave('The person tools need %d GB free on that drive and it has %.0f GB.' % (ROOM, free))
    py = libraries(folder, lock)
    say(folder, 'Starting the tools once')
    got, said = run(folder, [py, '-I', '-c', PROOF], START_SECONDS)
    if got:
        leave('The person tools do not start on this machine: ' + last(said))
    for name, (url, want) in MODELS.items():
        fetch(folder, url, os.path.join(folder, 'models', name), want, 'the face model ' + name)
    data(folder)
    for url, want in PACKS:
        name = os.path.basename(url)
        fetch(folder, url, os.path.join(folder, 'packs', name), want, 'the hair pack ' + name)
    print('The person tools are set up.')


if __name__ == '__main__':
    main()
