"""tools/mpbatch.py - the face points and the classes of many renders in one run (L1431): tools/mpmarks.py's points
and tools/hairseg.py's classes, the two MediaPipe models loaded and checked once, not once a picture. The tuner reads
both on every render of every round from each three-quarter view; one process a picture spent several seconds on
each, most of it starting MediaPipe.

    python3 tools/mpbatch.py <list.json> --landmarker face_landmarker.task [--segmenter selfie_multiclass_256x256.tflite]

list.json is [{"pic": picture, "marks": out.json, "seg": out.npz}, ...]: "marks" (optional) gets the points as
tools/mpmarks.py writes them (a picture with no face gets none), "seg" (optional) the classes as tools/hairseg.py
writes them for the whole picture; --segmenter is needed only when an item has "seg" (L1441: the front renders
want points alone). Flow: both models' SHA-256 checked, each model opened once, then each picture.
Exit 0 when every picture was read, 1 for a missing file, a missing segmenter or a model that is not the one the
two tools take.
Needs mediapipe, numpy and Pillow, outside Blender.

Works with: tools/mpmarks.py and tools/hairseg.py (the same models, points and files), tools/facetune.py (the front
and three-quarter renders of each round).
"""

import contextlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hairseg
import mpmarks


def write_marks(det, pic, path):
    """One picture's face points and expression scores written as tools/mpmarks.py writes them; an older file is
    removed when the picture has no face."""
    import mediapipe as mp
    import numpy as np
    from PIL import Image

    im, scale = pic, 1.0
    if max(im.size) < mpmarks.MIN_SIDE:
        scale = mpmarks.MIN_SIDE / max(im.size)
        im = im.resize((int(im.size[0] * scale), int(im.size[1] * scale)), Image.LANCZOS)
    r = det.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.array(im)))
    if r.face_landmarks:
        pts = mpmarks.to_picture(r.face_landmarks[0], im.size, scale, (0, 0))
        blend = {b.category_name: round(b.score, 3) for b in (r.face_blendshapes or [[]])[0]}
        with open(path, 'w', encoding='utf-8') as fo:
            json.dump({'pts': pts, 'blend': blend}, fo)
    elif os.path.exists(path):
        os.remove(path)


def run(items, landmarker, segmenter):
    """Reads every picture's points and classes with the models opened once."""
    import mediapipe as mp
    import numpy as np
    from mediapipe.tasks import python as mpt
    from mediapipe.tasks.python import vision
    from PIL import Image

    if mpmarks.sha256(landmarker) != mpmarks.MODEL_SHA256 or (
        segmenter and hairseg.sha256(segmenter) != hairseg.MODEL_SHA256
    ):
        print('mpbatch: a model file is not the one tools/mpmarks.py or tools/hairseg.py takes (its SHA-256 differs)')
        return 1
    lo = vision.FaceLandmarkerOptions(
        base_options=mpt.BaseOptions(model_asset_path=landmarker), output_face_blendshapes=True, num_faces=1
    )
    so = segmenter and vision.ImageSegmenterOptions(
        base_options=mpt.BaseOptions(model_asset_path=segmenter),
        output_category_mask=True,
        output_confidence_masks=True,
    )
    with (
        vision.FaceLandmarker.create_from_options(lo) as det,
        vision.ImageSegmenter.create_from_options(so) if so else contextlib.nullcontext() as seg,
    ):
        for it in items:
            pic = Image.open(it['pic']).convert('RGB')
            if it.get('marks'):
                write_marks(det, pic, it['marks'])
            if it.get('seg'):
                r = seg.segment(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(np.array(pic))))
                cm = [np.squeeze(m.numpy_view()) for m in r.confidence_masks]
                conf = {k: cm[i].astype(np.float32) for k, i in (('hair', 1), ('face', 3), ('body', 2))}
                np.savez_compressed(it['seg'], cat=np.squeeze(r.category_mask.numpy_view()).astype(np.uint8), **conf)
    print('mpbatch: %d pictures read' % len(items))
    return 0


def main(argv):
    """Reads the arguments and runs the batch."""
    pos = [x for i, x in enumerate(argv) if not x.startswith('--') and (i == 0 or not argv[i - 1].startswith('--'))]
    if len(pos) != 1 or '--landmarker' not in argv:
        print('usage: mpbatch.py <list.json> --landmarker face_landmarker.task [--segmenter selfie_multiclass.tflite]')
        return 1
    lm = argv[argv.index('--landmarker') + 1]
    sg = argv[argv.index('--segmenter') + 1] if '--segmenter' in argv else None
    for f in (pos[0], lm, *([sg] if sg else [])):
        if not os.path.exists(f):
            print('mpbatch: no file %s' % f)
            return 1
    items = json.load(open(pos[0]))
    if not sg and any(it.get('seg') for it in items):
        print('mpbatch: an item wants classes ("seg"), so --segmenter is needed')
        return 1
    missing = [it['pic'] for it in items if not os.path.exists(it['pic'])]
    if missing:
        print('mpbatch: no picture %s' % missing[0])
        return 1
    return run(items, lm, sg)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
