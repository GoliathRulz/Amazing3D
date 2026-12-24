# app/model-tools/autoshape.py - Make the model: front, side and back art in, the 3D shape that lies best on them out.
# Flow: main() runs the rules pack's makeshape.py, which makes two shapes on the graphics card, scores each against the
# three views, bends each closer to them on the processor, and keeps the best. It then gathers that shape and its three
# comparison pictures in the out folder with fixed names, and says how close it came. A rules pack from before
# shapefinish.py leaves the bending out.
# Works with: shape.rs (runs it with the model tools' Python), shapesteps.py, kit/tools/makeshape.py (does the work).
# Usage: autoshape.py <kit folder> <shape tools folder> <art folder> <height in metres> <out folder>
# Writes shape.glb, front.png, side.png, back.png and side.json (which side of the figure the side view shows). The last
# line printed is what the person reads.
# Exit 0 made, 3 it cannot be made from this art or on this machine now, 1 anything else.
import json
import math
import os
import shutil
import sys
import time

from shapesteps import leave, run, say

# The three views the shape is made from and measured against.
VIEWS = ('front', 'side', 'back')
# The longest the whole job may take, in seconds.
MOST_SECONDS = 45 * 60
# The share of the outline a view must match to pass the rules pack's own art check.
BAR = 0.96
# makeshape.py's own exit codes: bad input, no room to run, and the shape tools themselves missing or not as pinned.
BAD_INPUT, NO_ROOM, TOOLS_FAULT = 2, 4, 5
# Words in makeshape's reason that mean its tools are at fault, not the art: rules packs from before TOOLS_FAULT
# existed gave these problems the bad-input code.
TOOLS_WORDS = ('the weights', 'triposg code', 'not commit', 'bpy', 'is not a folder', 'pinned sha-256')
# What PyTorch says when the graphics card's memory runs out during a run.
OUT_OF_MEMORY = ('OutOfMemoryError', 'CUDA out of memory')


def fresh(work):
    """Empties the work folder. Windows can hold a file of a run just stopped for a moment, so it tries a few times."""
    for _ in range(5):
        shutil.rmtree(work, ignore_errors=True)
        if not os.path.exists(work):
            break
        time.sleep(1)
    if os.path.exists(work):
        leave('The last shape\'s files are still in use. Wait a moment and try again.')
    os.makedirs(work, exist_ok=True)


def percent(share):
    """A share as a percentage that never rounds up past what was measured: 0.9596 is 95.9%, not 96%."""
    return '%.1f%%' % (math.floor(share * 1000) / 10)


def main():
    """Makes the shape and says in one line how well it matches."""
    kit, tools, art, height, out = sys.argv[1:6]
    work = os.path.join(tools, 'work')
    fresh(work)
    os.makedirs(out, exist_ok=True)
    say(tools, 'Making two shapes and fitting each to your art')
    venv = os.path.join(tools, 'venv')
    py = os.path.join(venv, 'Scripts', 'python.exe') if os.name == 'nt' else os.path.join(venv, 'bin', 'python')
    # makeshape.py remembers its weight check in the home folder: here that is the shape tools' own folder
    env = dict(os.environ, HOME=tools, USERPROFILE=tools)
    args = [sys.executable, os.path.join(kit, 'tools', 'makeshape.py'), work, '--allow-missing', '--height', height]
    args += ['--code', os.path.join(tools, 'code'), '--weights', os.path.join(tools, 'weights'), '--python', py]
    args += ['--bpy', sys.executable, '--art'] + ['%s=%s' % (v, os.path.join(art, v + '.png')) for v in VIEWS]
    if os.path.isfile(os.path.join(kit, 'tools', 'shapefinish.py')):
        args.append('--finish')
    got, said = run(tools, args, MOST_SECONDS, env)
    lines = [x.strip() for x in said.splitlines() if x.strip()]
    why = next((x for x in reversed(lines) if x.startswith('makeshape:')), lines[-1] if lines else 'no reason given')
    why = why.removeprefix('makeshape:').strip().removeprefix('not started: ')
    if got == NO_ROOM or (got and any(w in said for w in OUT_OF_MEMORY)):
        if got != NO_ROOM:
            why = 'the graphics card ran out of memory'
        leave('Not enough free memory just now: %s. Close other programs and try again.' % why)
    if got == TOOLS_FAULT or (got == BAD_INPUT and any(w in why.lower() for w in TOOLS_WORDS)):
        leave('The shape tools need setting up again (%s). Press Set up in Make the model: it fetches only what is '
              'missing.' % why)
    if got == BAD_INPUT:
        leave('This art cannot be used: %s. Each view needs the figure alone on a clear background.' % why)
    if got:
        # a worker's own fault comes with its whole trail, and the last line of that is the one that names the fault
        print(lines[-1].removeprefix('makeshape:').strip() if lines else why)
        sys.exit(1)
    with open(os.path.join(work, 'makeshape.json'), encoding='utf-8') as f:
        report = json.load(f)
    best = next(s for s in report['seeds'] if s['seed'] == report['picked'])
    # where the shape kept lies, finished or as it stood; packs from before finishing do not say
    kept = report.get('kept') or {'folder': os.path.join(work, 'stand-s%d' % best['seed']), 'layover': best['layover']}
    shutil.copyfile(os.path.join(work, 'shape.glb'), os.path.join(out, 'shape.glb'))
    for v in VIEWS:
        shown = os.path.join(kept['folder'], 'layover', 'layover-%s.png' % v)
        shutil.copyfile(shown, os.path.join(out, v + '.png'))
    # a side view seen from 270 degrees round shows the figure's right side: the checks need to know which it was
    with open(os.path.join(out, 'side.json'), 'w', encoding='utf-8') as f:
        json.dump({'right': report['orders']['side_turn'] == 270}, f)
    match = kept['layover']['views']
    words = ', '.join('%s %s' % (v, percent(match[v])) for v in VIEWS)
    low = [v for v in VIEWS if match[v] < BAR]
    verdict = 'Every view passes the art check.' if not low else 'Below the art check: %s.' % ', '.join(low)
    print('Match with your art: %s. %s It has no paint yet.' % (words, verdict))


if __name__ == '__main__':
    main()
