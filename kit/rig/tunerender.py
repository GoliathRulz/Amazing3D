"""rig/tunerender.py - renders one side view of a built head once for each set of dial values (L1289), for
tools/facetune.py: the head's "tune:<target>" shape keys (rig/human.py spec "keys") and the light dials set per
set, the hair and loose parts hidden, the art's expression held. Run inside Blender's Python (bpy).

    python3 rig/tunerender.py -- <built.blend> <out_dir> <size> <tag> <yaw> <sets.json>

sets.json is a list of {dial: value 0..1}; the light dials are light:yaw (the key light's turn round the head,
-90 to 90 degrees), light:tilt (its height, 20 to 90 degrees) and light:fill (the soft light from all round);
front:yaw, front:tilt and front:fill, when a set has them, stand in for the three in a front render (and in a
"quarter" one, L1429); view:yaw, when a set has it, is that set's own camera turn in degrees.
Environment: POSE (a json of shape key values the art's face wears), SAMPLES (Cycles samples, 24).
Flow: open the blend once, set the camera and lights, then per set: dials, render, mixed skin.
Writes <out_dir>/<i>/<tag>.png, body_rest.npy (the skin's mixed vertices, MakeHuman's frame as built) and cam.json
({"centre", "ortho", "res", "views": {tag: {"yaw"}}}) for each set.

Works with: tools/facetune.py (the search that calls this), rig/human.py (builds the blend and joints.json).
"""

import json
import math
import os
import sys

import bpy
import numpy as np
from mathutils import Vector

CAM_DIST = float(os.environ.get('CAM_DIST') or 0)
ORTHO_STAND = 3
ORTHO = 0.30
KEY_E, RIM_E = 1.6, 0.8
LIGHT0 = {'light:yaw': 1 / 3, 'light:tilt': 5 / 7, 'light:fill': 0.2}
SIDE_GAZE = 10.0
EYE_FORWARD = 0.0005

a = sys.argv[sys.argv.index('--') + 1 :]
blend, out, res, tag, yaw, sets = a[0], a[1], int(a[2]), a[3], float(a[4]), a[5]
bpy.ops.wm.open_mainfile(filepath=blend)
for pic in bpy.data.images:
    if pic.source == 'FILE' and not pic.packed_file and pic.filepath:
        if not os.path.exists(bpy.path.abspath(pic.filepath)):
            sys.exit('tunerender: %s reads the picture %s, which is missing' % (blend, bpy.path.abspath(pic.filepath)))
sc = bpy.context.scene
J = json.load(
    open(os.path.join(os.path.dirname(blend), 'joints.json'))
)
h, t = Vector(J['head'][0]), Vector(J['head'][1])
c = h + (t - h) * 0.3
ORTHO_HAIR, HAIR_TOP = 0.6, 0.05
TALL = 1.0
if os.environ.get('HAIR'):
    top, low = t.z + HAIR_TOP, J['upper_arm.L'][0][2]
    ORTHO, TALL, c = ORTHO_HAIR, (top - low) / ORTHO_HAIR, Vector((c.x, c.y, (top + low) / 2))
sc.render.engine = 'CYCLES'
sc.cycles.samples = int(os.environ.get('SAMPLES', '24'))
sc.cycles.device = 'CPU'
sc.view_settings.view_transform = 'Standard'
sc.view_settings.look = 'None'
sc.render.resolution_x, sc.render.resolution_y = res, max(1, round(res * TALL))
w = bpy.data.worlds.new('w')
sc.world = w
w.use_nodes = True
BG = w.node_tree.nodes['Background']
BG.inputs[0].default_value = (0.5, 0.5, 0.5, 1)
LT = []
for ang, e in ((-30, KEY_E), (30, RIM_E)):
    ld = bpy.data.lights.new('k%d' % ang, 'SUN')
    ld.energy, ld.angle = e, 0.5
    lo = bpy.data.objects.new('k%d' % ang, ld)
    sc.collection.objects.link(lo)
    lo.rotation_euler = (math.radians(70), 0, math.radians(ang))
    LT.append(lo)


def light(d):
    """Sets the key light's turn and height and the fill's strength from the light dials (0..1 each)."""
    v = {**LIGHT0, **{k: x for k, x in d.items() if k.startswith('light:')}}
    LT[0].rotation_euler = (math.radians(20 + 70 * v['light:tilt']), 0, math.radians(-90 + 180 * v['light:yaw']))
    BG.inputs[1].default_value = 0.3 + 1.5 * v['light:fill']


ARM = next((o for o in bpy.data.objects if o.type == 'ARMATURE'), None)


def gaze(v, fwd=0.0):
    """Turns both eyeballs toward the camera by v times SIDE_GAZE degrees, round the world's
    up axis: each eye bone points forward (-y) with its z up, so a turn round its own z is a turn round the world's."""
    if ARM is None:
        return
    toward = 1.0 if math.sin(math.radians(yaw)) >= 0 else -1.0
    for n in ('eyeball.L', 'eyeball.R'):
        pb = ARM.pose.bones.get(n)
        if pb is not None:
            pb.rotation_mode = 'XYZ'
            pb.rotation_euler = (0.0, 0.0, math.radians(SIDE_GAZE * v) * toward)
            pb.location = (0.0, EYE_FORWARD * fwd, 0.0)


cd = bpy.data.cameras.new('c')
cd.type, cd.ortho_scale = 'ORTHO', ORTHO
if CAM_DIST:
    cd.type, cd.angle = 'PERSP', 2 * math.atan(ORTHO / 2 / CAM_DIST)
cam = bpy.data.objects.new('c', cd)
sc.collection.objects.link(cam)
sc.camera = cam
for o in sc.objects:
    if not os.environ.get('HAIR') and (o.name.startswith('part_') or o.name == 'hair'):
        o.hide_render = True


def hair_mask(path):
    """The hair's own mask (L1422): the same view with everything but the hair held out, its alpha the visible hair.
    The segmenter read a render's slab-like hair as skin in places (one style's hair shape .24 with the hair framing the
    face), so the render's side of the hair score is taken from the render itself."""
    keep = (sc.render.film_transparent, sc.cycles.samples, sc.render.filepath)
    held = [o for o in sc.objects if o.type == 'MESH' and o.name != 'hair' and not o.hide_render]
    for o in held:
        o.is_holdout = True
    hair = sc.objects.get('hair')
    if hair is not None:
        sc.render.film_transparent, sc.cycles.samples, sc.render.filepath = True, HAIR_MASK_SAMPLES, path
        bpy.ops.render.render(write_still=True)
    for o in held:
        o.is_holdout = False
    sc.render.film_transparent, sc.cycles.samples, sc.render.filepath = keep


HAIR_MASK_SAMPLES = 4


PZ = json.load(open(os.environ['POSE'])) if os.environ.get('POSE') else {}


def eye_depth():
    """How far ahead of the head's centre the eyes sit, in metres along the face's forward (-y): the eyeball bones'
    mean, else the eyes' own mesh, else 0."""
    bones = [ARM.matrix_world @ b.head_local for b in ARM.data.bones if b.name.startswith('eyeball')] if ARM else []
    eyes = sc.objects.get('eyes')
    if not bones and eyes is not None:
        bones = [eyes.matrix_world @ Vector(v) for v in eyes.bound_box]
    return max(0.0, c.y - sum(p.y for p in bones) / len(bones)) if bones else 0.0


LEVEL = math.degrees(math.asin(min(1.0, eye_depth() / CAM_DIST))) if CAM_DIST else 0.0


def level(deg):
    """A pure side turn (90 or 270) moved toward the face by LEVEL; any other turn as it is."""
    s = math.sin(math.radians(deg))
    return deg - LEVEL * s if abs(s) > SIDE_ONLY else deg


SIDE_ONLY = 0.99


def turn(deg):
    """Puts the camera round the head at deg (0 the front, 90 the head's left side, its nose to the picture's left)."""
    r = math.radians(deg)
    far = CAM_DIST or ORTHO_STAND
    cam.location = c + Vector((math.sin(r) * far, -math.cos(r) * far, 0))
    cam.rotation_euler = (math.pi / 2, 0, r)


yaw = level(yaw)
turn(yaw)
KB = sc.objects['body'].data.shape_keys.key_blocks
basis = np.array([v.co[:] for v in KB['Basis'].data])
for i, d in enumerate(json.load(open(sets))):
    vals = {**PZ, **d}
    view_yaw = d.get('view:yaw', yaw)
    turn(view_yaw)
    light(
        {**d, **{'light:' + k[6:]: v for k, v in d.items() if k.startswith('front:')}}
        if tag in ('front', 'quarter')
        else d
    )
    gaze(0.0 if tag in ('front', 'quarter') else d.get('side:gaze-in', 0.0), d.get('eye:forward', 0.0))
    for o in sc.objects:
        if o.type == 'MESH' and o.data.shape_keys:
            for k in o.data.shape_keys.key_blocks:
                if k.name.startswith('tune:') or k.name in PZ:
                    k.slider_max = max(1.0, vals.get(k.name, 0.0))
                    k.value = vals.get(k.name, 0.0)
    missing = sorted(n for n in d if n.startswith('tune:') and n not in KB)
    if missing:
        print('tunerender: set %d asks for dials the head does not carry: %s' % (i, ', '.join(missing)))
    dd = os.path.join(out, str(i))
    os.makedirs(dd, exist_ok=True)
    sc.render.filepath = os.path.join(dd, tag + '.png')
    bpy.ops.render.render(write_still=True)
    if os.environ.get('HAIR'):
        hair_mask(os.path.join(dd, tag + '-hair.png'))
    mix = basis.copy()
    for k in KB:
        if k.name != 'Basis' and k.value:
            mix += k.value * (np.array([v.co[:] for v in k.data]) - basis)
    np.save(os.path.join(dd, 'body_rest.npy'), mix)
    cj = {'centre': list(c), 'ortho': ORTHO, 'res': res, 'views': {tag: {'yaw': view_yaw}}}
    cj['dist'] = CAM_DIST
    json.dump(cj, open(os.path.join(dd, 'cam.json'), 'w'))
