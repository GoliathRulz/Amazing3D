"""tools/mpmarks.py - a face picture's 478 face points (L1280), for the likeness check's --marks: MediaPipe's Face
Landmarker run on the art or on a render, its points written in the picture's own pixels.

    python3 tools/mpmarks.py <picture.png> <out.json> --model face_landmarker.task [--box x0,y0,x1,y1]
    python3 tools/mpmarks.py --self-test

Flow: the picture is read (cut to --box when given, in pixels) and scaled up to 800 pixels on its long side when
smaller, the face model finds one face, and its points go back into the whole picture's pixels as
{"pts": [[x, y, z], ...], "blend": {name: score}}; the 52 blendshape scores say what expression the face wears
(a smile, raised brows), so the render can be posed the same way before it is compared. No face found exits 1: a
pure profile has none, and tools/facelike.py --side-marks measures a profile by its own named points instead.

The model is MediaPipe's face_landmarker.task (Apache 2.0), float16 version 1, from
https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task
(checked on 2026-12-26). This tool fetches nothing: it refuses a model file whose SHA-256 is not MODEL_SHA256.
Needs Python packages mediapipe and Pillow, outside Blender.

Each read is the average over STEADY copies of the picture (L1534).

Works with: tools/facelike.py (--marks reads these files), rig/human.py's face shapes (the blendshape names).
"""

import hashlib
import json
import sys
from types import SimpleNamespace

MODEL_SHA256 = '64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff'
MIN_SIDE = 800
STEADY = (
    (0, 0, 1.0),
    (2, -1, 1.01),
    (-2, 1, 0.99),
    (1, 2, 1.0),
    (-1, -2, 1.02),
    (3, 0, 0.98),
    (0, -3, 1.0),
    (-3, 2, 1.01),
)


def sha256(path):
    """The SHA-256 of a file, read in parts, as hex."""
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def to_picture(points, size, scale, origin):
    """Turns the model's 0..1 points into the whole picture's pixels: x, y and a depth in the same pixels."""
    w, h = size
    return [[origin[0] + p.x * w / scale, origin[1] + p.y * h / scale, p.z * w / scale] for p in points]


def copy_of(im, dx, dy, size):
    """The picture resized by size and moved by dx, dy on a canvas of its own size and corner colour; returns the
    copy and where the picture's top left and size landed in it."""
    from PIL import Image

    w, h = im.size
    w2, h2 = round(w * size), round(h * size)
    ox, oy = (w - w2) // 2 + dx, (h - h2) // 2 + dy
    out = Image.new('RGB', (w, h), im.getpixel((0, 0)))
    out.paste(im.resize((w2, h2), Image.BICUBIC), (ox, oy))
    return out, (ox, oy, w2, h2)


def steady(det, im):
    """One face's points read on the picture and on each STEADY copy and averaged in the picture's own 0..1 frame
    (L1534), with the picture's own blendshape scores; None when the picture itself shows no face."""
    import mediapipe as mp
    import numpy as np

    w, h = im.size
    reads, first = [], None
    for dx, dy, size in STEADY:
        pic, (ox, oy, w2, h2) = copy_of(im, dx, dy, size) if (dx, dy, size) != (0, 0, 1.0) else (im, (0, 0, w, h))
        r = det.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.array(pic)))
        if not r.face_landmarks:
            if first is None:
                return None
            continue
        first = first or r
        q = np.array([[p.x * w, p.y * h, p.z * w] for p in r.face_landmarks[0]])
        reads.append((q - [ox, oy, 0]) * [w / w2, h / h2, w / w2] / [w, h, w])
    mean = np.mean(reads, 0)
    return [SimpleNamespace(x=x, y=y, z=z) for x, y, z in mean], first.face_blendshapes


def marks(picture, model, box=None):
    """Finds one face in a picture and returns its points and blendshape scores, or None when there is no face."""
    from mediapipe.tasks import python as mpt
    from mediapipe.tasks.python import vision
    from PIL import Image

    if sha256(model) != MODEL_SHA256:
        sys.exit('mpmarks: the model file is not face_landmarker.task float16 version 1 (its SHA-256 differs)')
    im = Image.open(picture).convert('RGB')
    origin = (0, 0)
    if box:
        im = im.crop(box)
        origin = (box[0], box[1])
    scale = 1.0
    if max(im.size) < MIN_SIDE:
        scale = MIN_SIDE / max(im.size)
        im = im.resize((int(im.size[0] * scale), int(im.size[1] * scale)), Image.LANCZOS)
    opts = vision.FaceLandmarkerOptions(
        base_options=mpt.BaseOptions(model_asset_path=model), output_face_blendshapes=True, num_faces=1
    )
    det = vision.FaceLandmarker.create_from_options(opts)
    try:
        got = steady(det, im)
    finally:
        det.close()
    if got is None:
        return None
    pts = to_picture(got[0], im.size, scale, origin)
    blend = {b.category_name: round(b.score, 3) for b in got[1][0]} if got[1] else {}
    return {'pts': pts, 'blend': blend}


def self_test():
    """Checks the point conversion back into the whole picture's pixels, with no model and no picture."""

    class P:
        """One stand-in model point."""

        def __init__(self, x, y, z):
            """Holds the 0..1 position and depth."""
            self.x, self.y, self.z = x, y, z

    got = to_picture([P(0.5, 0.25, -0.1)], (800, 400), 2.0, (10, 20))[0]
    want = [210.0, 70.0, -40.0]
    if any(abs(a - b) > 1e-9 for a, b in zip(got, want)):
        sys.exit('mpmarks self-test: %r is not %r' % (got, want))
    print('mpmarks self-test: PASS')


def main(argv):
    """Reads the command line, finds the points and writes them; exits 1 when the picture has no face."""
    if '--self-test' in argv:
        self_test()
        return 0
    pos = [a for i, a in enumerate(argv) if not a.startswith('--') and (i == 0 or not argv[i - 1].startswith('--'))]
    if len(pos) < 2 or '--model' not in argv:
        sys.exit('usage: mpmarks.py <picture.png> <out.json> --model face_landmarker.task [--box x0,y0,x1,y1]')
    model = argv[argv.index('--model') + 1]
    box = [int(v) for v in argv[argv.index('--box') + 1].split(',')] if '--box' in argv else None
    res = marks(pos[0], model, box)
    if res is None:
        print('mpmarks: no face found in', pos[0])
        return 1
    with open(pos[1], 'w') as f:
        json.dump(res, f)
    print('mpmarks: %d points written to %s' % (len(res['pts']), pos[1]))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
