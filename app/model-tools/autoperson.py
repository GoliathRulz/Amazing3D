# app/model-tools/autoperson.py - Make a person: a face picture and a side picture in, a realistic person out in three
# versions (Original, PC, Phone), with a face that talks and blinks, held to the fit level the person picked.
# Flow: main() lays the two pictures side by side as one sheet, writes the kit's person file and base spec (woman or
# man, age, the person tools' data), and runs the rules pack's facemake.py: face points, look, base, profile, fit,
# build, paint, pose, tune, gaze, tone and gate, saying which step it is on. A face that passes its level is made into
# its three versions by persontiers.py. A face that is short of its level keeps its work: Make again goes on tuning
# from where it stopped. Nothing is sent anywhere.
# Works with: person.rs (runs it with the model tools' Python), personsetup.py (where the person tools are),
# shapesteps.py (progress, Stop and running a program), kit/tools/facemake.py and kit/tools/persontiers.py.
# Usage: autoperson.py <kit folder> <person tools folder> <art folder> <woman|man> <age> <level> <left|right> <out>
# The art folder holds face.png (the face from the front) and side.png (the head from the side, facing left or right),
# and may hold quarter-left.png and quarter-right.png (the face turned a little either way) and side-other.png (the head
# from its other side): the face is held to each one given, and tuned against the three-quarter views.
# Writes person.glb, person.pc.glb, person.phone.glb, compare.png (the art, the model and where they differ) and
# report.json in out. The last line printed is what the person reads.
# Exit 0 made, 3 not made: short of the level, a picture it cannot read, or stopped; 1 anything else.
import glob
import hashlib
import json
import os
import shutil
import sys

from personsetup import where
from PIL import Image
from shapesteps import leave, run, say

# The height both pictures are brought to on the sheet, in pixels.
SHEET_HEIGHT = 1536
# The longest one Make may take, in seconds: a first run builds and tunes the face, which takes hours on a laptop.
MOST_SECONDS = 10 * 60 * 60
# The fit levels a person can be held to (the rules pack's specs/fit-levels.json).
LEVELS = ('lite', 'normal', 'realistic')
# The youngest and oldest age the base bodies take: an adult only.
AGES = (18, 90)
# What each of facemake.py's steps is called on the page.
STEP_WORDS = {
    'marks': 'Reading the face in your pictures',
    'look': 'Reading the hair, skin and lashes',
    'base': 'Building the base body',
    'profile': 'Reading the side view',
    'fit': 'Fitting the face to the pictures',
    'build': 'Building the fitted face',
    'paint': 'Painting the face from the pictures',
    'pose': 'Matching the expression',
    'tune': 'Tuning the face: the longest part',
    'gaze': 'Turning the eyes to look where the pictures do',
    'tone': 'Matching the skin and lash colour',
    'hair': 'Picking the hairstyle and matching its colour',
    'gate': 'Checking the face against your level',
}


# The pictures a person may add: three-quarter views (facemake.py "quarters") and the other profile ("sides").
QUARTERS = ('quarter-left.png', 'quarter-right.png')
OTHER_SIDE = 'side-other.png'

# what a person sets by hand in person.json, kept when Make writes it again: the braid's tie colour (rules L1457)
KEPT_KEYS = ('band',)
# The face steps whose head persontiers.py takes, newest first: the order of kit/tools/facemake.py blend_of.
HEAD_STEPS = ('haired', 'toned', 'browed', 'gazed', 'matched', 'build')
SHEET_KIND = 'clear'  # how the sheet is laid: a face made on the older black sheet is made again


def sheet(art, work):
    """Lays the face picture and the side picture side by side at one height. Returns the sheet and both boxes."""
    pics = []
    for name in ('face.png', 'side.png'):
        p = os.path.join(art, name)
        if not os.path.isfile(p):
            leave('Give the %s picture first.' % ('face' if name == 'face.png' else 'side'))
        im = Image.open(p).convert('RGBA')  # cleared ground stays clear: on RGB it was black, read as the figure
        pics.append(im.resize((max(1, round(im.width * SHEET_HEIGHT / im.height)), SHEET_HEIGHT), Image.LANCZOS))
    front, side = pics
    # clear between and round the pictures: the fit reads the profile's edge from where the figure meets the clear
    # ground, and on a black sheet every row's edge was the picture's own edge, so the side paint sat far back
    out = Image.new('RGBA', (front.width + side.width, SHEET_HEIGHT), (0, 0, 0, 0))
    out.paste(front, (0, 0))
    out.paste(side, (front.width, 0))
    path = os.path.join(work, 'sheet.png')
    out.save(path)
    return path, [0, 0, front.width, SHEET_HEIGHT], [front.width, 0, front.width + side.width, SHEET_HEIGHT]


def person_file(kit, tools, art, work, gender, age, level, facing):
    """Writes the base spec and the person file facemake.py reads, and returns the person file's path."""
    have = where(tools)
    base = 'base-%s-human.json' % ('female' if gender == 'woman' else 'male')
    with open(os.path.join(kit, 'specs', base), encoding='utf-8') as f:
        spec = json.load(f)
    spec.update(data=have['data'], packs=have['packs'], gender=0.0 if gender == 'woman' else 1.0, age=age)
    spec['hair_style'] = {'pack': 'makehuman_system_assets_cc0.zip', 'style': 'auto', 'colour': 'auto'}
    spec['skin_tone'] = 'auto'  # read from the art's cheek by facemake.py, never the base spec's fixed tone
    with open(os.path.join(work, 'spec.json'), 'w', encoding='utf-8') as f:
        json.dump(spec, f, indent=1)
    pic, front, side = sheet(art, work)
    person = {
        'spec': os.path.join(work, 'spec.json'),
        'front': {'art': pic, 'box': front},
        'side': {'box': side, 'facing': facing},
        'bpy': sys.executable,
        'mp': have['mp'],
        'landmarker': have['landmarker'],
        'segmenter': have['segmenter'],
        'data': have['data'],
        'level': level,
        'learn': os.path.join(tools, 'learned-faces.jsonl'),
    }
    person.update(more_views(art, work, facing))
    path = os.path.join(work, 'person.json')
    person.update(kept(path))
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(person, f, indent=1)
    return path


def kept(path):
    """The hand-set settings (KEPT_KEYS) of the person file already at path, so Make does not drop them."""
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding='utf-8') as f:
            old = json.load(f)
    except (OSError, ValueError):
        return {}
    return {k: old[k] for k in KEPT_KEYS if k in old}


def read(path):
    """One text file's words."""
    with open(path, encoding='utf-8') as f:
        return f.read()


def sha(path):
    """One file's SHA-256, as hex."""
    with open(path, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()


def more_views(art, work, facing):
    """The added pictures in the person file: each three-quarter view, and the other profile facing the other way.
    Each is copied into this person's work folder first: the art folder is shared, so the next person's Make writes
    over it, and a saved face must still be held to its own pictures."""
    more = {}
    own = os.path.join(work, 'art')
    os.makedirs(own, exist_ok=True)

    def kept_copy(name):
        """This person's copy of one added picture, or None when it was not given."""
        given = os.path.join(art, name)
        if not os.path.isfile(given):
            return None
        shutil.copyfile(given, os.path.join(own, name))
        return os.path.join(own, name)

    quarters = [p for p in map(kept_copy, QUARTERS) if p]
    if quarters:
        more['quarters'] = [{'art': p} for p in quarters]
    other = kept_copy(OTHER_SIDE)
    if other:
        more['sides'] = [{'art': other, 'facing': 'left' if facing == 'right' else 'right'}]
    return more


def where_now(said):
    """Tells the page the step facemake.py printed last."""
    steps = [x.split(':', 1)[1].strip() for x in said.splitlines() if x.startswith('facemake: ')]
    words = [STEP_WORDS[s] for s in steps if s in STEP_WORDS]
    return words[-1] if words else None


def main():
    """Checks what was asked, runs the face route (going on from an earlier Make of the same pictures), and makes the
    three versions of a face that passed."""
    kit, tools, art, gender, age, level, facing, out = sys.argv[1:9]
    age = int(age)
    if gender not in ('woman', 'man') or level not in LEVELS or facing not in ('left', 'right'):
        leave('Pick woman or man, a fit level, and which way the side view faces.')
    if not AGES[0] <= age <= AGES[1]:
        leave('The age is {} to {}.'.format(*AGES))
    work = os.path.join(tools, 'work')
    os.makedirs(work, exist_ok=True)
    os.makedirs(out, exist_ok=True)
    pics = [os.path.join(art, n) for n in ('face.png', 'side.png', *QUARTERS, OTHER_SIDE)]
    # the pictures are named by what is in them: the page writes both again on every Make, so a time would always
    # differ and throw the finished tuning away
    # an added picture, or one taken away, starts a new face: the tune is held to every picture given
    pics = [os.path.basename(p) + sha(p) for p in pics if os.path.isfile(p)]
    # a new rules pack can find other marks and scores, so its tools are part of what was asked
    made = sorted(glob.glob(os.path.join(kit, 'tools', '*.py')))
    rules = hashlib.sha256(''.join(sha(p) for p in made).encode()).hexdigest()
    asked = json.dumps([gender, age, level, facing] + pics + [rules, SHEET_KIND])
    mark = os.path.join(work, 'asked.json')
    if not (os.path.isfile(mark) and read(mark) == asked):
        # other pictures or choices start a new face; the same ones go on from where the last Make stopped
        shutil.rmtree(work, ignore_errors=True)
        os.makedirs(work)
        with open(mark, 'w', encoding='utf-8') as f:
            f.write(asked)
    person = person_file(kit, tools, art, work, gender, age, level, facing)
    # only a face that was built and painted goes on from the tune: a run that stopped earlier writes its report too,
    # and its next Make keeps the steps it finished and does the rest
    again = ['--from', 'tune'] if os.path.isfile(os.path.join(work, 'face', 'build', 'painted.blend')) else []
    cmd = [sys.executable, os.path.join(kit, 'tools', 'facemake.py'), person, os.path.join(work, 'face')]
    say(tools, STEP_WORDS['marks'])

    def tell(said):
        """Tells the page where facemake.py is."""
        now = where_now(said)
        if now:
            say(tools, now)

    code, said = run(tools, cmd + again, MOST_SECONDS, each=tell)
    face = os.path.join(work, 'face')
    rep = {}
    if os.path.isfile(os.path.join(face, 'report.json')):
        rep = json.loads(read(os.path.join(face, 'report.json')))
        shutil.copyfile(os.path.join(face, 'report.json'), os.path.join(out, 'report.json'))
    look = os.path.join(face, 'front', 'facelike', 'facelike-front.png')
    if os.path.isfile(look):
        shutil.copyfile(look, os.path.join(out, 'compare.png'))
    if code == 3 and 'front' in rep:
        leave(
            f'The face is short of the {level} level (worst part {rep["front"]:.2f}, side {rep["side"]:.2f} against '
            f'{rep["bars"]["front"]:.2f}). Make again goes on tuning.'
        )
    if code != 0:
        owed = (rep.get('owed') or [said.strip().splitlines()[-1] if said.strip() else 'no reason given'])[-1]
        leave('The face could not be made from these pictures: ' + owed)
    say(tools, 'Making the Original, PC and Phone versions')
    blend = next(
        os.path.join(face, d, 'painted.blend')
        for d in HEAD_STEPS
        if os.path.isfile(os.path.join(face, d, 'painted.blend'))
    )
    cmd = [sys.executable, os.path.join(kit, 'tools', 'persontiers.py'), blend, os.path.join(face, 'tune', 'best.json')]
    pose = os.path.join(face, 'pose.json')
    if os.path.isfile(pose):
        cmd += ['--pose', pose]  # the resting face the gate scored, folded into all three versions (L1518)
    code, said = run(tools, cmd + [out, '--name', 'person'], MOST_SECONDS)
    if code != 0:
        leave('The three versions could not be made: ' + (said.strip().splitlines() or ['no reason given'])[-1])
    print(f'Made: the face passed the {level} level (worst part {rep["front"]:.2f}, side {rep["side"]:.2f}).')


if __name__ == '__main__':
    main()
