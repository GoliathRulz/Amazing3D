"""tools/facewing.py - the face route's nostril wing (L1505): the crease behind each nostril that the side art draws,
read from it and cut into the finished head, for any face. MakeHuman's nose runs flat into the cheek and its skin
there is too coarse for a 1.2 mm crease; the missing crease was most of one lady's unmatched side likeness.

    import facewing; facewing.step(R, blend)

R holds tools/facemake.py's runners: P (the person), w (the work folder's path maker), must, tool, kit (the kit's
folder), side and marks (the side picture and its points), fit, pose (the pose file) and values() (the renders' shape
values written to a file).
Flow: tools/wingart.py reads the crease from the side art; with one, rig/wingcut.py cuts it into blend in place and
the pose puts its key on at 1; with none (exit 2) the head is left as it is. Returns True when a wing was cut.
Works with: tools/facemake.py (step_gaze), tools/wingart.py, rig/wingcut.py.
"""

import json
import os

WING_FILE = 'wing.json'
WING_KEY = 'wingcut'


def step(R, blend):
    """Reads the crease and cuts it in; False when the art shows none."""
    out = R.w(WING_FILE)
    print(R.must([R.P['bpy'], R.tool('wingart.py'), R.side, R.marks, out], 'nose wing read', ok=(0, 2)), flush=True)
    with open(out, encoding='utf-8') as fi:
        if not json.load(fi)['crease']:
            return False
    rig = os.path.join(R.kit, 'rig', 'wingcut.py')
    R.must([R.P['bpy'], rig, '--', blend, R.fit, R.values(), out], 'nose wing cut')
    with open(R.pose, encoding='utf-8') as fi:
        pose = json.load(fi)
    pose[WING_KEY] = 1.0
    with open(R.pose, 'w', encoding='utf-8') as fo:
        json.dump(pose, fo)
    return True
