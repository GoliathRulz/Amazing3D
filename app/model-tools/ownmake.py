# app/model-tools/ownmake.py - First shape: front, side and back art in, a first 3D shape out, with no graphics card and
# no AI model, from the art's outlines and the finished models already in the library.
# Flow: main() runs the rules pack's ownshape.py, which builds the shape up to four ways and marks the one to keep. It
# then draws each try over the three views and once from the front corner, and says how close the kept one came.
# Works with: learn.rs (runs it with the model tools' Python), shapesteps.py, kit/tools/ownshape.py (does the work),
# kit/tools/threefit.py (reads the art and draws a shape's outline).
# Usage: ownmake.py <kit folder> <learning folder> <models folder> <height in metres> <left|right> <out folder>
# The art is <learning folder>/art/front.png, side.png and back.png; left or right is where the side view's face points.
# Writes try-0, try-1 and so on, each with shape.glb, front.png, side.png, back.png and corner.png, and made.json (each
# try's match with the art, and the one kept). The last line printed is what the person reads.
# Exit 0 made, 3 it cannot be made from this art, 1 anything else.
import json
import os
import shutil
import sys

import numpy as np
from PIL import Image

from shapesteps import leave, run, say

# The three views the shape is built from.
VIEWS = ('front', 'side', 'back')
# The longest the building may take, in seconds.
MOST_SECONDS = 25 * 60
# ownshape.py's own exit code for input it cannot use.
BAD_INPUT = 2
# The most of a picture a figure on a clear background can cover.
MOST_SEEN = 0.97
# The colours of an outline picture: the ground, art and shape together, art alone, shape alone.
GROUND, BOTH, ART, SHAPE = (24, 24, 28), (170, 170, 176), (214, 64, 56), (70, 120, 235)
# The corner picture: the degrees round the figure it is seen from, its height in pixels, how many points of the skin are drawn, and where the light comes from.
CORNER, TALL, POINTS, LIGHT = 45, 560, 2_000_000, (0.4, 0.5, 0.77)


def over_art(path, art, drawn, flip):
    """Draws one view, both outlines middle on middle: grey where they agree, red for art alone, blue for shape alone."""
    wide, tall = max(art.shape[1], drawn.shape[1]) + 40, max(art.shape[0], drawn.shape[0]) + 20
    a, b = (np.zeros((tall, wide), bool) for _ in range(2))
    for frame, mask in ((a, art), (b, drawn)):
        x = (wide - mask.shape[1]) // 2
        frame[10 : 10 + mask.shape[0], x : x + mask.shape[1]] = mask
    pic = np.zeros((tall, wide, 3), np.uint8)
    for where, colour in ((~a & ~b, GROUND), (a & b, BOTH), (a & ~b, ART), (~a & b, SHAPE)):
        pic[where] = colour
    Image.fromarray(pic[:, ::-1] if flip else pic).save(path)


def corner(path, v, f, axes):
    """Draws the shape from the front corner in plain clay, by lighting points spread over its skin. The
    axes are the picture's own: across, up and towards the eye."""
    tri = v[f]
    normal = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    size = np.linalg.norm(normal, axis=1)
    rng = np.random.default_rng(1)
    pick = rng.choice(len(f), POINTS, p=size / size.sum())
    a, b = rng.random((2, POINTS, 1))
    over = a + b > 1
    a, b = np.where(over, 1 - a, a), np.where(over, 1 - b, b)
    t = tri[pick]
    p = t[:, 0] + a * (t[:, 1] - t[:, 0]) + b * (t[:, 2] - t[:, 0])
    n = normal[pick] / size[pick, None]
    p, n = p @ axes.T, n @ axes.T
    low, high = p.min(0), p.max(0)
    scale = (TALL - 20) / (high[1] - low[1])
    x = ((p[:, 0] - low[0]) * scale + 10).astype(int)
    y = (TALL - 11 - (p[:, 1] - low[1]) * scale).astype(int)
    order = np.argsort(p[:, 2])
    pic = np.full((TALL, x.max() + 11), 26, np.uint8)
    pic[y[order], x[order]] = (60 + 180 * np.clip(n[order] @ np.array(LIGHT), 0, 1)).astype(np.uint8)
    Image.fromarray(pic).save(path)


def main():
    """Makes the first shape and says in one line how well the kept try matches."""
    kit, home, models, height, faces, out = sys.argv[1:7]
    tools = os.path.join(kit, 'tools')
    if not os.path.isfile(os.path.join(tools, 'ownshape.py')):
        leave('This needs a newer rules pack: press Updates, then Check now.')
    art = {v: os.path.join(home, 'art', v + '.png') for v in VIEWS}
    for v, path in art.items():
        # a picture with no clear ground would be read as one solid block
        seen = np.asarray(Image.open(path).convert('RGBA').getchannel('A')) > 128
        if seen.mean() > MOST_SEEN:
            leave('The %s picture has no clear background: cut the figure out first, so only it is left.' % v)
    work = os.path.join(home, 'work')
    shutil.rmtree(work, ignore_errors=True)
    say(home, 'Building the shape several ways from your art and your finished models')
    args = [sys.executable, os.path.join(tools, 'ownshape.py'), work, '--height', height, '--side-faces', faces]
    args += ['--cache', os.path.join(home, 'store', 'outlines'), '--art'] + ['%s=%s' % x for x in art.items()]
    args += ['--from', models, '--lessons', os.path.join(home, 'store', 'lessons.jsonl')]
    got, said = run(home, args, MOST_SECONDS)
    lines = [x.strip() for x in said.splitlines() if x.strip()]
    why = lines[-1].removeprefix('ownshape:').strip() if lines else 'no reason given'
    if got == BAD_INPUT:
        leave('This art cannot be used: %s. Each view needs the figure alone on a clear background.' % why)
    if got:
        print(why)
        sys.exit(1)
    say(home, 'Drawing each try over your art')
    sys.path.insert(0, tools)
    import shapematch as sm
    import threefit as tf

    views = tf.read_art(art, faces)
    with open(os.path.join(work, 'ownshape.json'), encoding='utf-8') as f:
        report = json.load(f)
    tries = []
    for i, row in enumerate(report['tries']):
        put = os.path.join(out, 'try-%d' % i)
        os.makedirs(put)
        shutil.copyfile(os.path.join(work, 'try-%d' % i, 'shape.glb'), os.path.join(put, 'shape.glb'))
        v, f = sm.read(os.path.join(work, 'try-%d' % i, 'carve.obj'))
        for name in VIEWS:
            drawn = tf.shape_outline(v, f, name)[0]
            over_art(os.path.join(put, name + '.png'), views[name], drawn, name == 'side' and faces == 'right')
        across, away = sm.look(CORNER)
        corner(os.path.join(put, 'corner.png'), v, f, np.stack([across, [0.0, 0.0, 1.0], -away]))
        began = os.path.splitext(os.path.basename(row['with']))[0]
        if row['way'] == 'cut':
            began = 'your art and your closest finished models' if row.get('company') else 'your art alone'
        tries.append({'from': began, 'match': row['over']})
    with open(os.path.join(out, 'made.json'), 'w', encoding='utf-8') as f:
        json.dump({'kept': report['kept'], 'tries': tries}, f)
    shutil.rmtree(work, ignore_errors=True)
    best = tries[report['kept']]
    words = ', '.join('%s %.1f%%' % (v, int(1000 * best['match'][v]) / 10) for v in VIEWS)
    print('Best of %d, begun from %s. Outline shared with your art: %s. '
          'That compares outlines only: a first shape has no face or fingers of its own.' % (len(tries), best['from'], words))


if __name__ == '__main__':
    main()
