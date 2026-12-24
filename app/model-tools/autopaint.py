# app/model-tools/autopaint.py - Paint it: a model with no paint in, the same model painted from its art out.
# Flow: main() runs the rules pack's shapepaint.py, which lays the front, side and back art on the skin each one sees and
# gives the hidden skin the paint next to it. It then gathers the pictures under fixed names and says how it went.
# Works with: autorig.py (reads a model's facts), tools.rs (runs it with the model tools' Python),
# kit/tools/shapepaint.py (does the work).
# Usage: autopaint.py <kit folder> <model.glb> <art folder> <out folder>
# Writes painted.glb, front.png, side.png, back.png (the art beside the model) and corner.png in the out folder. The last
# line printed is what the person reads. Exit 0 painted, 3 it cannot be painted from this art, 1 anything else.
import json
import os
import subprocess
import sys

from autorig import glb_facts

# The three views it is painted from.
VIEWS = ('front', 'side', 'back')
# The least the outlines of the art and the model must overlap for the paint to land where it belongs.
LEAST_OVERLAP = 0.7
# The longest the painting may take, in seconds.
MOST_SECONDS = 15 * 60
# shapepaint.py's own exit code for input it cannot use.
BAD_INPUT = 2


def stop(said):
    """Says why it was not painted and ends with the code for it."""
    print(said)
    sys.exit(3)


def main():
    """Paints the model and says in one line how much of it the art showed."""
    kit, model, art, out = (os.path.abspath(p) for p in sys.argv[1:5])
    if glb_facts(model)[1]:
        stop('This model already has a skeleton. Paint it first, then Rig it.')
    args = [sys.executable, os.path.join(kit, 'tools', 'shapepaint.py'), model, out, '--art']
    args += ['%s=%s' % (v, os.path.join(art, v + '.png')) for v in VIEWS]
    try:
        run = subprocess.run(args, capture_output=True, text=True, errors='replace', timeout=MOST_SECONDS)
    except subprocess.TimeoutExpired:
        stop('It was stopped after %d minutes: this model is too heavy to paint here.' % (MOST_SECONDS // 60))
    lines = [x.strip() for x in (run.stdout + '\n' + run.stderr).splitlines() if x.strip()]
    said = lines[-1].removeprefix('shapepaint:').strip() if lines else 'no reason given'
    if run.returncode == BAD_INPUT:
        stop('This art cannot be used: %s. Each view needs the figure alone on a clear background.' % said)
    if run.returncode:
        print(said)
        sys.exit(1)
    with open(os.path.join(out, 'shapepaint.json'), encoding='utf-8') as f:
        report = json.load(f)
    off = [v for v in VIEWS if report['overlap'][v] < LEAST_OVERLAP]
    if off:
        stop('Not painted: the model and your art do not match closely enough from the %s.' % ' and '.join(off))
    for name in (*VIEWS, 'corner'):
        os.replace(os.path.join(out, 'view-%s.png' % name), os.path.join(out, name + '.png'))
    print(
        'Painted. Your art shows %.0f%% of the skin; the rest took the paint beside it. '
        'Look under the chin, inside sleeves and between fingers before you keep it.' % (100 * report['seen'])
    )


if __name__ == '__main__':
    main()
