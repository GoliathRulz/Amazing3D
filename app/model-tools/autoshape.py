# app/model-tools/autoshape.py - Make the model: front, side and back art in, the 3D shape that lies best on them out.
# Flow: main() runs the rules pack's makeshape.py, which makes two shapes on the graphics card, scores each against the
# three views and keeps the better one. It then gathers that shape and its three comparison pictures in the out folder
# with fixed names, and says how close it came.
# Works with: shape.rs (runs it with the model tools' Python), shapesteps.py, kit/tools/makeshape.py (does the work).
# Usage: autoshape.py <kit folder> <shape tools folder> <art folder> <height in metres> <out folder>
# Writes shape.glb, front.png, side.png, back.png and side.json (which side of the figure the side view shows). The last
# line printed is what the person reads.
# Exit 0 made, 3 it cannot be made from this art or on this machine now, 1 anything else.
import json
import os
import shutil
import sys

from shapesteps import leave, run, say

# The three views the shape is made from and measured against.
VIEWS = ('front', 'side', 'back')
# The longest the whole job may take, in seconds.
MOST_SECONDS = 45 * 60
# The share of the outline a view must match to pass the rules pack's own art check.
BAR = 0.96
# makeshape.py's own exit codes for bad input and for no room to run.
BAD_INPUT, NO_ROOM = 2, 4


def main():
    """Makes the shape and says in one line how well it matches."""
    kit, tools, art, height, out = sys.argv[1:6]
    work = os.path.join(tools, 'work')
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work)
    os.makedirs(out, exist_ok=True)
    say(tools, 'Making two shapes and measuring each against your art')
    venv = os.path.join(tools, 'venv')
    py = os.path.join(venv, 'Scripts', 'python.exe') if os.name == 'nt' else os.path.join(venv, 'bin', 'python')
    # makeshape.py remembers its weight check in the home folder: here that is the shape tools' own folder
    env = dict(os.environ, HOME=tools, USERPROFILE=tools)
    args = [sys.executable, os.path.join(kit, 'tools', 'makeshape.py'), work, '--allow-missing', '--height', height]
    args += ['--code', os.path.join(tools, 'code'), '--weights', os.path.join(tools, 'weights'), '--python', py]
    args += ['--bpy', sys.executable, '--art'] + ['%s=%s' % (v, os.path.join(art, v + '.png')) for v in VIEWS]
    got, said = run(tools, args, MOST_SECONDS, env)
    lines = [x.strip() for x in said.splitlines() if x.strip()]
    why = next((x for x in reversed(lines) if x.startswith('makeshape:')), lines[-1] if lines else 'no reason given')
    why = why.removeprefix('makeshape:').strip().removeprefix('not started: ')
    if got == NO_ROOM:
        leave('Not enough free memory just now: %s. Close other programs and try again.' % why)
    if got == BAD_INPUT:
        leave('This art cannot be used: %s. Each view needs the figure alone on a clear background.' % why)
    if got:
        # a worker's own fault comes with its whole trail, and the last line of that is the one that names the fault
        print(lines[-1].removeprefix('makeshape:').strip() if lines else why)
        sys.exit(1)
    with open(os.path.join(work, 'makeshape.json'), encoding='utf-8') as f:
        report = json.load(f)
    best = next(s for s in report['seeds'] if s['seed'] == report['picked'])
    shutil.copyfile(os.path.join(work, 'shape.glb'), os.path.join(out, 'shape.glb'))
    for v in VIEWS:
        shown = os.path.join(work, 'stand-s%d' % best['seed'], 'layover', 'layover-%s.png' % v)
        shutil.copyfile(shown, os.path.join(out, v + '.png'))
    # a side view seen from 270 degrees round shows the figure's right side: the checks need to know which it was
    with open(os.path.join(out, 'side.json'), 'w', encoding='utf-8') as f:
        json.dump({'right': report['orders']['side_turn'] == 270}, f)
    match = best['layover']['views']
    words = ', '.join('%s %.0f%%' % (v, 100 * match[v]) for v in VIEWS)
    low = [v for v in VIEWS if match[v] < BAR]
    verdict = 'Every view passes the art check.' if not low else 'Below the art check: %s.' % ', '.join(low)
    print('Match with your art: %s. %s It has no paint yet.' % (words, verdict))


if __name__ == '__main__':
    main()
