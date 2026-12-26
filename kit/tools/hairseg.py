"""tools/hairseg.py - the hair, face skin and body skin of a person's picture (L1310), for tools/facebake.py's
--hairseg: MediaPipe's selfie multiclass segmenter, so no strand of hair is painted onto the skin.

    python3 tools/hairseg.py <picture.png> <out.npz> --model selfie_multiclass_256x256.tflite [--box x0,y0,x1,y1 ...]

Each --box (pixels, any number) is segmented on its own and laid back in place, the most confident kept where boxes
overlap: on a sheet of several views the model sees each face at its own size (a whole sheet at the model's 256
pixels loses the strands over a small face). With no box the whole picture is one.
Flow: the model's SHA-256 is checked, the picture is read as RGB, the segmenter gives a class per pixel (0 ground,
1 hair, 2 body skin, 3 face skin, 4 clothes, 5 other) and a confidence for each class; out.npz holds "cat" (the
classes) and the "hair", "face" and "body" confidences (0..1, the picture's own size).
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


def sha256(path):
    """The SHA-256 of a file, read in parts, as hex."""
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def segment(picture, model, out, boxes):
    """Runs the segmenter on each box of the picture and writes the classes and confidences."""
    import mediapipe as mp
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
        for x0, y0, x1, y1 in boxes:
            im = np.ascontiguousarray(np.array(pic.crop((x0, y0, x1, y1))))
            r = seg.segment(mp.Image(image_format=mp.ImageFormat.SRGB, data=im))
            cat[y0:y1, x0:x1] = np.squeeze(r.category_mask.numpy_view())
            cm = [np.squeeze(m.numpy_view()) for m in r.confidence_masks]
            for k, i in (('hair', 1), ('face', 3), ('body', 2)):
                conf[k][y0:y1, x0:x1] = np.maximum(conf[k][y0:y1, x0:x1], cm[i])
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
