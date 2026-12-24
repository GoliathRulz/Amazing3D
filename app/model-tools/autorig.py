# app/model-tools/autorig.py - Rig it: one unrigged standing figure in, the same figure with a skeleton out.
# Flow: main() stands the model up (meshprep), finds its bones from its shape (joints, find_arms, addbones), and works out
# how each bone pulls a working copy of its skin (meshblend, skel). wear() then puts those bones and pulls on the model itself, so
# its own shape and paint stay as they were, and writes it. draw() pictures it at rest and posed for a person to look at.
# Works with: armfind.py (the arms), tools.rs (runs it with the model tools' Python), the rules pack's kit/tools and kit/rig (does the work).
# Usage: autorig.py <kit folder> <model.glb> <out folder>. Writes rigged.glb, rest.png and posed.png in the out folder.
# The last line printed is what the person reads. Exit 0 rigged, 3 the figure cannot be rigged this way, 1 anything else.
import json
import math
import os
import struct
import subprocess
import sys
import time

from armfind import find_arms

# The most triangles of the working copy the pulls are worked out on. The model itself is never thinned.
MOST_TRIS = 60000
# The working copy's helper bones and the two bones each stands halfway between. A game does not drive helpers, so each
# one's pull is shared between its two.
HELPERS = {'hip': ('pelvis', 'thigh'), 'knee': ('thigh', 'shin'), 'elbow': ('upper_arm', 'forearm')}
# The most bones that may pull one point, as every game engine takes.
MOST_PULLS = 4
# The hip weights tried in turn, each a different share of the hip given to the pelvis. The kit's own limits judge them.
HIP_TRIES = (
    [],
    ['--seat-below', '0.12', '--seat-side', '0.16'],
    ['--seat-below', '0.12', '--seat-side', '0.16', '--seat-back', '0.02'],
)
# The longest the whole job may take, in seconds: past it, it stops and says so.
MOST_SECONDS = 20 * 60
# The pose of the second picture: bone, turn in degrees about its own x axis. One knee up, both arms swung.
POSE = (('thigh.L', -60), ('shin.L', 60), ('upper_arm.L', 35), ('upper_arm.R', -35), ('head', 10))

# The least share of a hand's points that must follow their own arm for the rig to be kept.
HAND_FOLLOWS = 0.9
# When this run began.
STARTED = time.monotonic()


def glb_facts(path):
    """Returns a model's triangle count and whether it already has a skeleton, read from its JSON alone."""
    with open(path, 'rb') as f:
        head = f.read(20)
        doc = json.loads(f.read(struct.unpack('<I', head[12:16])[0]))
    tris = 0
    for mesh in doc.get('meshes', []):
        for part in mesh['primitives']:
            index = part.get('indices', part['attributes']['POSITION'])
            tris += doc['accessors'][index]['count'] // 3
    return tris, bool(doc.get('skins'))


def step(script, *args):
    """Runs one kit script with this Python and returns its exit code and the last line it printed."""
    left = MOST_SECONDS - (time.monotonic() - STARTED)
    try:
        run = subprocess.run(
            [sys.executable, script, *args], capture_output=True, text=True, errors='replace', timeout=max(1, left)
        )
    except subprocess.TimeoutExpired:
        stop('It was stopped after %d minutes: this model is too heavy to rig on this machine.' % (MOST_SECONDS // 60))
    lines = [x.strip() for x in (run.stdout + '\n' + run.stderr).splitlines() if x.strip()]
    said = next((x for x in reversed(lines) if x.startswith(('skel:', 'joints:'))), lines[-1] if lines else '')
    return run.returncode, said


def stop(said):
    """Says why the figure cannot be rigged and ends with the code for it."""
    print(said)
    sys.exit(3)


def share_helpers(mesh):
    """Hands each helper bone's pull on a mesh to the two bones it stands between, and removes the helper's group."""
    for helper, pair in HELPERS.items():
        for side in ('.L', '.R'):
            group = mesh.vertex_groups.get(helper + side)
            if group is None:
                continue
            names = [n if n == 'pelvis' else n + side for n in pair]
            to = [mesh.vertex_groups.get(n) or mesh.vertex_groups.new(name=n) for n in names]
            for v in mesh.data.vertices:
                pull = next((g.weight for g in v.groups if g.group == group.index), 0)
                for t in to if pull > 0 else ():
                    t.add([v.index], pull / 2, 'ADD')
            mesh.vertex_groups.remove(group)


def hands_follow(parts, rig):
    """Tells whether the points round each hand bone are pulled by that arm and not by a leg or the body beside it."""
    import numpy as np

    for side in ('.L', '.R'):
        bone = rig.data.bones['hand' + side]
        root, tip = np.array(bone.head_local), np.array(bone.tail_local)
        reach = np.linalg.norm(tip - root)
        near = follows = 0
        for o in parts:
            arm = {o.vertex_groups[b + side].index for b in ('hand', 'forearm')}
            for v in o.data.vertices:
                if np.linalg.norm(np.array(v.co) - (root + tip) / 2) < 0.6 * reach:
                    near += 1
                    follows += sum(g.weight for g in v.groups if g.group in arm) > 0.5
        if near == 0 or follows < HAND_FOLLOWS * near:
            return False
    return True


def wear(rigged, model, stood, out):
    """
    Puts the working copy's bones and pulls on the model itself and writes it as a .glb file. stood is what meshprep did
    to the copy ({ scale, move }): it is undone on the copy, so the model keeps its own size and place.
    """
    import bpy
    from mathutils import Matrix

    bpy.ops.wm.open_mainfile(filepath=rigged)
    scene = bpy.context.scene
    copy, rig = scene.objects['body'], next(o for o in scene.objects if o.type == 'ARMATURE')
    copy.modifiers.clear()
    copy.parent = None
    share_helpers(copy)
    back = Matrix.Scale(1 / stood['scale'], 4) @ Matrix.Translation([-x for x in stood['move']])
    copy.data.transform(back)
    before = set(scene.objects)
    bpy.ops.import_scene.gltf(filepath=model)
    parts = [o for o in scene.objects if o not in before and o.type == 'MESH']
    for o in parts:
        # each part stands where it stood, with no parent but the skeleton
        place = o.matrix_world.copy()
        o.parent = None
        o.data = o.data.copy()
        o.data.transform(place)
        o.matrix_world = Matrix.Identity(4)
        for g in copy.vertex_groups:
            o.vertex_groups.new(name=g.name)
        bpy.context.view_layer.objects.active = o
        pull = o.modifiers.new('pull', 'DATA_TRANSFER')
        pull.object = copy
        pull.use_vert_data = True
        pull.data_types_verts = {'VGROUP_WEIGHTS'}
        pull.vert_mapping = 'POLYINTERP_NEAREST'
        bpy.ops.object.modifier_apply(modifier='pull')
        for v in o.data.vertices:
            most = sorted(((g.weight, g.group) for g in v.groups), reverse=True)
            total = sum(w for w, _ in most[:MOST_PULLS])
            if total <= 0:
                stop('Part of the model is out of reach of every bone, so it was not kept.')
            for k, (w, g) in enumerate(most):
                o.vertex_groups[g].add([v.index], w / total if k < MOST_PULLS else 0, 'REPLACE')
        o.parent = rig
        o.modifiers.new('skeleton', 'ARMATURE').object = rig
    for o in list(scene.objects):
        if o is not rig and o not in parts:
            bpy.data.objects.remove(o)
    bpy.context.view_layer.objects.active = rig
    rig.animation_data_clear()
    bpy.ops.object.mode_set(mode='EDIT')
    for bone in list(rig.data.edit_bones):
        if bone.name.split('.')[0] in HELPERS:
            rig.data.edit_bones.remove(bone)
        else:
            bone.use_deform = True
    rig.data.transform(back)
    bpy.ops.object.mode_set(mode='OBJECT')
    if not hands_follow(parts, rig):
        stop('A skeleton was found, but the hands did not follow the arms, so it was not kept.')
    bpy.ops.export_scene.gltf(filepath=out, export_format='GLB', export_animations=False, export_yup=True)


def draw(glb, out):
    """Draws the rigged model from the front corner, at rest and posed, as rest.png and posed.png."""
    import bpy
    from mathutils import Matrix, Vector

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=glb)
    scene = bpy.context.scene
    rig = next(o for o in scene.objects if o.type == 'ARMATURE')
    meshes = [o for o in scene.objects if o.type == 'MESH' and o.name != 'Icosphere']
    corners = [o.matrix_world @ Vector(c) for o in meshes for c in o.bound_box]
    low = Vector(min(c[k] for c in corners) for k in range(3))
    high = Vector(max(c[k] for c in corners) for k in range(3))
    size = max(high - low)
    middle = (low + high) / 2
    scene.world = bpy.data.worlds.new('sky')
    scene.world.use_nodes = True
    scene.world.node_tree.nodes['Background'].inputs['Color'].default_value = (0.8, 0.8, 0.85, 1)
    lens = bpy.data.cameras.new('view')
    lens.type = 'ORTHO'
    lens.ortho_scale = size * 1.35
    lens.clip_end = size * 20
    view = bpy.data.objects.new('view', lens)
    view.location = middle + Vector((0.6, -1, 0.15)).normalized() * size * 4
    view.rotation_euler = (middle - view.location).to_track_quat('-Z', 'Y').to_euler()
    scene.collection.objects.link(view)
    scene.camera = view
    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.samples = 12
    scene.render.resolution_x = scene.render.resolution_y = 512
    for name in ('rest', 'posed'):
        if name == 'posed':
            for bone, turn in POSE:
                b = rig.pose.bones.get(bone)
                if b is None:
                    continue
                # the turn is about the figure's own left to right line, through the bone's root
                root = b.matrix.translation.copy()
                spin = Matrix.Rotation(math.radians(turn), 4, 'X')
                b.matrix = Matrix.Translation(root) @ spin @ Matrix.Translation(-root) @ b.matrix
                bpy.context.view_layer.update()
        scene.render.filepath = os.path.join(out, name + '.png')
        bpy.ops.render.render(write_still=True)


def main():
    """Runs the chain on one model, trying each hip setting until the kit's own checks pass."""
    kit, model, out = (os.path.abspath(p) for p in sys.argv[1:4])
    tools, rig = os.path.join(kit, 'tools'), os.path.join(kit, 'rig')
    at = lambda name: os.path.join(out, name)
    os.makedirs(out, exist_ok=True)
    tris, skinned = glb_facts(model)
    if skinned:
        stop('This model already has a skeleton, so it was left as it is.')
    code, said = step(os.path.join(tools, 'meshprep.py'), model, at('carve'))
    if code:
        stop('It could not be stood up: ' + said)
    with open(at('carve/meshprep.json')) as f:
        stood = json.load(f)
    code, said = step(os.path.join(tools, 'joints.py'), at('carve'), at('joints.json'))
    if code:
        stop(
            'No skeleton could be read from its shape. Rig it needs a figure standing on two legs with both arms held '
            'away from the body. (' + said + ')'
        )
    why = find_arms(at('carve/carve.obj'), at('joints.json'))
    if why:
        stop('No skeleton could be read from its shape: ' + why + '. Rig it needs both arms held away from the body.')
    code, said = step(os.path.join(tools, 'meshblend.py'), '--', at('carve'), at('carved.blend'))
    if code:
        stop('Its own look could not be carried over: ' + said)
    # the guess as it is, then each side copied on to the other when the two do not match
    code, said = step(os.path.join(tools, 'addbones.py'), at('carve'), at('joints.json'), at('bones.json'))
    sides = [[]] if code == 0 else [[], ['--mirror', 'L'], ['--mirror', 'R']]
    if code not in (0, 3):
        stop('Its bones could not be placed: ' + said)
    for side in sides:
        placed, _ = step(os.path.join(tools, 'addbones.py'), at('carve'), at('joints.json'), at('bones.json'), *side)
        # a side that could not be copied over is skipped: its bones would be the last try's, not this one's
        if side and placed not in (0, 3):
            continue
        for hips in HIP_TRIES:
            args = ['--', at('carved.blend'), at('bones.json'), at('skel'), '--views', '0', '--samples', '1']
            args += ['--tris', str(min(tris, MOST_TRIS)), *hips]
            code, said = step(os.path.join(rig, 'skel.py'), *args)
            if code == 0:
                break
        if code == 0:
            break
    if code:
        stop('A skeleton was found, but the body does not bend cleanly with it, so it was not kept. (' + said + ')')
    wear(at('skel/rigged.blend'), model, stood, at('rigged.glb'))
    draw(at('rigged.glb'), out)
    print('Rigged: look at both pictures before you keep it. The fingers of each hand move as one.')


if __name__ == '__main__':
    main()
