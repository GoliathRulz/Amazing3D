"""tools/hairseg.py - the hair, face skin and body skin of a person's picture (L1310), for tools/facebake.py's
--hairseg: MediaPipe's selfie multiclass segmenter, so no strand of hair is painted onto the skin.

    python3 tools/hairseg.py <picture.png> <out.npz> --model selfie_multiclass_256x256.tflite [--box x0,y0,x1,y1 ...]

Each --box (pixels, any number) is segmented on its own and laid back in place, the most confident kept where boxes
overlap: on a sheet of several views the model sees each face at its own size (a whole sheet at the model's 256
pixels loses the strands over a small face). With no box the whole picture is one.
Flow: the model's SHA-256 is checked, the picture is read as RGB, the segmenter gives a class per pixel (0 ground,
1 hair, 2 body skin, 3 face skin, 4 clothes, 5 other) and a confidence for each class; it reads the figure again on
grey for the hair, and grows the hair by colour from what it is sure of (L1452: a purple head of hair read as
"other"); out.npz holds "cat" (the classes) and the "hair", "face" and "body" confidences (0..1, the picture's own
size).
The model is MediaPipe's selfie_multiclass_256x256.tflite (Apache 2.0), float32 version 1, from
https://storage.googleapis.com/mediapipe-models/image_segmenter/selfie_multiclass_256x256/float32/1/selfie_multiclass_256x256.tflite
(checked on 2026-12-26). This tool fetches nothing: it refuses a model file whose SHA-256 is not MODEL_SHA256.
Needs Python packages mediapipe, numpy and Pillow, outside Blender. Exit 1 when a file is missing.

Works with: tools/facebake.py (reads out.npz), tools/mpmarks.py (the same MediaPipe install).
"""

import hashlib
import os
import sys

MODEL_SHA256 = 'c6748b1253a99067ef71f7e26ca71096cd449baefa8f101900ea23016507e0e0'
SURE = 0.8
GROUND = (190, 190, 190)
LAB_WEIGHT = (0.35, 1.0, 1.0)
NEAR = 22.0
GROW_SIZE = 768
OPEN, CLOSE = 3, 8


def sha256(path):
    """The SHA-256 of a file, read in parts, as hex."""
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def lab(rgb):
    """sRGB 0..255 (any shape, last axis RGB) to CIE Lab (D65)."""
    import numpy as np

    c = np.asarray(rgb, np.float32) / 255
    c = np.where(c > 0.04045, ((c + 0.055) / 1.055) ** 2.4, c / 12.92)
    xyz = c @ np.array([[0.4124, 0.2126, 0.0193], [0.3576, 0.7152, 0.1192], [0.1805, 0.0722, 0.9505]], np.float32)
    xyz /= np.array([0.95047, 1.0, 1.08883], np.float32)
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


def morph(mask, size, grow):
    """A bool mask grown (grow True) or shrunk by a square of size pixels across."""
    import numpy as np
    from PIL import Image, ImageFilter

    im = Image.fromarray(mask.astype(np.uint8) * 255)
    f = ImageFilter.MaxFilter(size) if grow else ImageFilter.MinFilter(size)
    return np.asarray(im.filter(f)) > 127


def reach(seed, allowed):
    """The pixels of allowed joined to seed through allowed (a flood from the seed, a pixel at a time)."""
    out = seed & allowed
    while True:
        nxt = morph(out, 3, True) & allowed
        if (nxt == out).all():
            return out
        out = nxt


def filled(mask):
    """mask with its holes filled: every pixel the picture's edge cannot reach without crossing it."""
    import numpy as np

    edge = np.zeros_like(mask)
    edge[0, :] = edge[-1, :] = edge[:, 0] = edge[:, -1] = True
    return ~reach(edge & ~mask, ~mask)


def wide(n):
    """A square's size across for a radius of n pixels."""
    return 2 * n + 1


def colour_hair(pic, cat, conf):
    """The hair grown by colour (L1452): from the sure hair, every figure pixel whose colour is near the sure hair's
    and nearer it than the sure skin's, specks opened away, kept only where joined to the sure hair, gaps closed and
    holes filled, all inside the figure. None when too little is sure to go by."""
    import numpy as np
    from PIL import Image, ImageFilter

    W, H = pic.size
    k = min(1.0, GROW_SIZE / max(W, H))
    size = (max(1, round(W * k)), max(1, round(H * k)))
    small = lambda a: np.asarray(Image.fromarray(a.astype(np.uint8) * 255).resize(size, Image.NEAREST)) > 127
    figure = morph(morph(small(cat != 0), 5, False), 5, True)
    seed = small(conf['hair'] > SURE) & figure
    skin = small((conf['face'] > SURE) | (conf['body'] > SURE)) & figure
    if seed.sum() < 50:
        return None
    L = lab(np.asarray(pic.resize(size, Image.BILINEAR).filter(ImageFilter.GaussianBlur(2)))) * LAB_WEIGHT
    d_hair = np.linalg.norm(L - np.median(L[seed], 0), axis=-1)
    d_skin = np.linalg.norm(L - np.median(L[skin], 0), axis=-1) if skin.any() else np.full(d_hair.shape, np.inf)
    took = figure & (d_hair < NEAR) & (d_hair < d_skin)
    took = morph(morph(took, wide(OPEN), False), wide(OPEN), True)
    took = reach(seed, took | seed)
    took = filled(morph(morph(took, wide(CLOSE), True), wide(CLOSE), False)) & figure
    return np.asarray(Image.fromarray(took.astype(np.uint8) * 255).resize((W, H), Image.BILINEAR)) > 127


def read_boxes(seg, pic, boxes, cat, conf):
    """Runs the segmenter on each box of pic, keeping the most confident reading of each class where they meet."""
    import mediapipe as mp
    import numpy as np

    for x0, y0, x1, y1 in boxes:
        im = np.ascontiguousarray(np.array(pic.crop((x0, y0, x1, y1))))
        r = seg.segment(mp.Image(image_format=mp.ImageFormat.SRGB, data=im))
        cat[y0:y1, x0:x1] = np.squeeze(r.category_mask.numpy_view())
        cm = [np.squeeze(m.numpy_view()) for m in r.confidence_masks]
        for k, i in (('hair', 1), ('face', 3), ('body', 2)):
            conf[k][y0:y1, x0:x1] = np.maximum(conf[k][y0:y1, x0:x1], cm[i])


def segment(picture, model, out, boxes):
    """Runs the segmenter on each box of the picture and writes the classes and confidences."""
    import numpy as np
    from mediapipe.tasks import python as mpt
    from mediapipe.tasks.python import vision
    from PIL import Image

    if sha256(model) != MODEL_SHA256:
        sys.exit('hairseg: the model file is not selfie_multiclass_256x256 float32 version 1 (its SHA-256 differs)')
    pic = Image.open(picture).convert('RGB')
    W, H = pic.size
    boxes = boxes or [(0, 0, W, H)]
    cat = np.zeros((H, W), np.uint8)
    conf = {k: np.zeros((H, W), np.float32) for k in ('hair', 'face', 'body')}
    opts = vision.ImageSegmenterOptions(
        base_options=mpt.BaseOptions(model_asset_path=model), output_category_mask=True, output_confidence_masks=True
    )
    with vision.ImageSegmenter.create_from_options(opts) as seg:
        read_boxes(seg, pic, boxes, cat, conf)
        grey = np.where((cat == 0)[..., None], np.array(GROUND, np.uint8), np.asarray(pic))
        cat2, conf2 = np.zeros_like(cat), {k: np.zeros_like(v) for k, v in conf.items()}
        read_boxes(seg, Image.fromarray(grey), boxes, cat2, conf2)
        conf['hair'] = np.maximum(conf['hair'], conf2['hair'])
    grown = colour_hair(pic, cat, conf)
    if grown is not None:
        cat[grown] = 1
        conf['hair'][grown] = 1.0
    np.savez_compressed(out, cat=cat, **conf)
    print('hairseg: %s: %s' % (os.path.basename(picture), {k: int((cat == k).sum()) for k in range(6)}))


def main(argv):
    """Reads the arguments and segments the picture."""
    pos = [
        x for i, x in enumerate(argv) if not x.startswith('--') and (i == 0 or argv[i - 1] not in ('--model', '--box'))
    ]
    boxes = [tuple(int(v) for v in argv[i + 1].split(',')) for i, x in enumerate(argv) if x == '--box']
    if len(pos) != 2 or '--model' not in argv:
        print('usage: hairseg.py <picture.png> <out.npz> --model selfie_multiclass_256x256.tflite')
        return 1
    model = argv[argv.index('--model') + 1]
    for f in (pos[0], model):
        if not os.path.exists(f):
            print('hairseg: no file %s' % f)
            return 1
    segment(pos[0], model, pos[1], boxes)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
