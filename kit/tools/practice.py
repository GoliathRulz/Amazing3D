"""tools/practice.py - PRACTICE ON OUR OWN MODELS (L1244): the kit teaches itself on models that are already finished.

A new character has no right answer to compare with, so a build could only be judged by its outline. A finished model is
its own right answer: its outlines are drawn, it is rebuilt from those alone, and the rebuild is measured against the real
surface in 3D. Repeated over many models and settings, that shows which way of starting and which settings truly work.

    python3 tools/practice.py <work_dir> --models <models.json | folder | file.glb ...> [--hours 8] [--tries N]
        [--jobs 2] [--starts carve,body,shape] [--practice 24] [--test 12] [--height 1.75] [--busy-cmd "<command>"] [--report]
  --models    a list of {"id", "file"} or folders of approved .glb files; lighter copies are left out
  --hours     stop starting new work after this long; --tries stops after so many settings instead
  --practice  how many models settings are tried on; --test how many others the winners must also be better on
  --starts    carve cuts the shape out of the outlines, body bends the closest approved model, shape has
              tools/makeshape.py make it on the graphics card from colour pictures of the model (once a model; its
              folders and Python come from the MAKESHAPE_ variables). Default: carve,body
  --busy-cmd  a command that exits 0 only when no other heavy job runs; asked before each setting
  --report    only read the trials already done and write the results again

Flow: split the models into a practice group and a test group by name, the same way every time. Try each start's present
settings, then change one setting at a time and keep a change that raises the practice group's score. Last, run the
winners on the test group, which no setting was chosen on, and keep them only when they win there too. Every rebuild is
written to trials.jsonl as it ends, so a stopped run goes on where it was. A model's twin (another version of the same
character) is never used as its start: that would be copying the answer.
Works with: tools/shapematch.py (the 3D score), tools/carve.py, tools/bodystart.py and tools/threefit.py (the ways to
start), tools/makeshape.py and tools/orthoshot.py (the graphics card's start), tools/recipe.py (reads learned.json with --settings).
Writes in <work_dir>: trials.jsonl, practice.json (every result) and learned.json (only settings that won the test).
Exit 0, 2 on bad input. Nothing leaves this machine.
"""

import argparse
import hashlib
import json
import os
import random
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from multiprocessing import Pool

import numpy as np
from PIL import Image

import bodystart as bs
import shapematch as sm
import threefit as tf

HERE = os.path.dirname(os.path.abspath(__file__))
KNOBS = {
    'carve': {
        'carve.--power': [2.2, 2.0, 2.6, 3.0],
        'carve.--sigma': [1.0, 0.7, 1.4],
        'carve.--votes': [2, 1],
        'carve.--limb': [1.15, 1.0, 1.4],
    },
    'body': {
        'bodystart.--stiff': [1.0, 0.1, 0.3, 3.0, 10.0],
        'bodystart.--cells': ['4,7,11,16', '4,7,11', '3,5,8', '4,7,11,16,22'],
        'bodystart.--rounds': [4, 2, 7],
        'bodystart.--top': [3, 1, 6],
        'bodystart.--bent': [0.05, 0.0, 0.15],
    },
    'shape': {
        'threefit.--cells': ['none', '4,7', '4,7,11', '4,7,11,16', '7,11,16'],
        'threefit.--stiff': [1.0, 0.1, 0.3, 3.0, 10.0],
        'threefit.--rounds': [4, 2, 7],
    },
}
ART_TALL = 1000
TWIN = 0.7
GAIN = 0.003
CARVE_SECONDS = 600
SHAPE_SECONDS = 3600


def group(models, practice, test):
    """Splits the models into the practice and the test group by a fingerprint of their names."""
    order = sorted(models, key=lambda m: hashlib.sha256(m['id'].encode()).hexdigest())
    return order[:practice], order[practice : practice + test]


def draw_art(v, f, folder):
    """Draws the finished model's three outlines as cut-out pictures and returns their paths."""
    paths = {}
    for name, degrees in sm.VIEWS.items():
        mask = sm.outline(v, f, degrees, ART_TALL)
        im = np.zeros(mask.shape + (4,), np.uint8)
        im[mask] = (150, 140, 130, 255)
        paths[name] = os.path.join(folder, name + '.png')
        Image.fromarray(im).save(paths[name])
    return paths


def flags(settings, tool):
    """Turns {'tool.--flag': value} into one tool's own settings, by flag name."""
    return {k.split('.--')[1]: v for k, v in settings.items() if k.startswith(tool + '.--')}


def by_carve(art, settings, height, folder):
    """Rebuilds by cutting the shape out of the three outlines."""
    args = [sys.executable, os.path.join(HERE, 'carve.py'), art['front'], art['side'], art['back'], folder]
    args += ['--height', str(height)]
    for k, value in flags(settings, 'carve').items():
        args += ['--' + k, str(value)]
    said = subprocess.run(args, capture_output=True, text=True, timeout=CARVE_SECONDS, check=False)
    if said.returncode:
        raise RuntimeError('carve.py: ' + (said.stderr.strip().splitlines() or ['no reason'])[-1][:200])
    v, f = sm.read(os.path.join(folder, 'carve.obj'))
    return v, f, {}


def by_body(art, settings, height, truth, others, cache):
    """Rebuilds from the closest approved models, leaving out any that is the finished model under another name."""
    s = flags(settings, 'bodystart')
    views = tf.read_art(art)
    rows, top = [], int(s['top'])
    for row in bs.rank(views, others, cache):
        v, f = sm.read(row['model'])
        if sm.match(sm.seen(sm.stand(v, height), f, height), truth, height)['near'] < TWIN:
            rows.append(row)
        if len(rows) == top:
            break
    cells = [int(c) for c in s['cells'].split(',')]
    v, f, used, _ = bs.begin(
        views, rows, height, top, float(s['bent']), cells=cells, rounds=int(s['rounds']), stiff=float(s['stiff'])
    )
    return v, f, {'used': os.path.basename(used['model']), 'alike': used['alike']}


def by_shape(settings, art, height, made):
    """Rebuilds from the shape made on the graphics card, bent to the three outlines unless the setting is none."""
    v, f = sm.read(made)
    s = flags(settings, 'threefit')
    if s['cells'] == 'none':
        return v, f, {}
    cells = [int(c) for c in s['cells'].split(',')]
    v, _, _ = tf.fit(v, f, tf.read_art(art), height, cells=cells, rounds=int(s['rounds']), stiff=float(s['stiff']))
    return v, f, {}


def make_shape(o, model):
    """Pictures one finished model in colour and has makeshape.py make its shape from that; returns its file or None."""
    folder = os.path.join(o.work, 'shapes', model['id'])
    made = os.path.join(folder, 'shape.glb')
    if os.path.exists(os.path.join(folder, 'makeshape.json')) and os.path.exists(made):
        return made
    os.makedirs(folder, exist_ok=True)
    shot = os.path.join(folder, 'art')
    steps = [
        [sys.executable, os.path.join(HERE, 'orthoshot.py'), '--', model['file'], shot, '--px', str(ART_TALL)],
        [sys.executable, os.path.join(HERE, 'makeshape.py'), folder, '--allow-missing', '--height', str(o.height)]
        + ['--art']
        + ['%s=%s-%s.png' % (n, shot, n) for n in sm.VIEWS],
    ]
    for args in steps:
        said = subprocess.run(args, capture_output=True, text=True, timeout=SHAPE_SECONDS, check=False)
        if said.returncode:
            why = (said.stdout + said.stderr).strip().splitlines() or ['no reason given']
            print('practice: no shape for %s: %s' % (model['id'], why[-1][:200]), flush=True)
            return None
    return made


def rebuild(model, start, settings, height, others, cache, folder):
    """Rebuilds one model from drawings of itself and scores the rebuild against the model."""
    v, f = sm.read(model['file'])
    v = sm.stand(v, height)
    truth = sm.seen(v, f, height)
    art = draw_art(v, f, folder)
    if start == 'carve':
        v, f, more = by_carve(art, settings, height, folder)
    elif start == 'shape':
        v, f, more = by_shape(settings, art, height, model['shape'])
    else:
        v, f, more = by_body(art, settings, height, truth, others, cache)
    return {**more, **sm.match(sm.seen(sm.stand(v, height), f, height), truth, height)}


def trial(job):
    """Rebuilds one model with one start and one set of settings and returns its 3D score."""
    model, start, settings, height, others, cache = job
    begun, row = time.time(), {'id': model['id'], 'start': start, 'settings': settings}
    folder = tempfile.mkdtemp(prefix='practice-')
    try:
        row.update(sm.shielded(rebuild, model, start, settings, height, others, cache, folder))
    except Exception as e:
        row.update({'near': 0.0, 'wide': 0.0, 'gap': None, 'fault': str(e)[:300]})
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    row['seconds'] = round(time.time() - begun, 1)
    return row


def key(model_id, start, settings):
    """Names one trial, so that it is never run twice."""
    return json.dumps([model_id, start, settings], sort_keys=True)


class Book:
    """The trials done so far, kept in trials.jsonl, and the workers that add to it."""

    def __init__(self, o, models):
        """Reads the trials an earlier run left."""
        self.o, self.models = o, models
        self.path = os.path.join(o.work, 'trials.jsonl')
        self.done = {}
        self.end = time.time() + o.hours * 3600
        if os.path.exists(self.path):
            for line in open(self.path):
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                self.done[key(row['id'], row['start'], row['settings'])] = row

    def busy(self):
        """Says whether other heavy work is running, by the command given; no answer counts as busy."""
        if not self.o.busy_cmd:
            return False
        try:
            return (
                subprocess.run(shlex.split(self.o.busy_cmd), capture_output=True, timeout=60, check=False).returncode
                != 0
            )
        except (OSError, subprocess.SubprocessError):
            return True

    def run(self, models, start, settings):
        """Runs what is missing of one setting over a group; returns its rows, or None when the time is up."""
        missing = [m for m in models if key(m['id'], start, settings) not in self.done]
        if missing and self.o.report:
            return None
        while missing and self.busy() and time.time() < self.end:
            time.sleep(60)
        if missing and time.time() >= self.end:
            return None
        cache = os.path.join(self.o.work, 'outlines')
        jobs = []
        for m in missing:
            others = [x['file'] for x in self.models if x['file'] != m['file']]
            jobs.append((m, start, settings, self.o.height, others, cache))
        if jobs:
            with Pool(min(self.o.jobs, len(jobs))) as pool, open(self.path, 'a') as out:
                for row in pool.imap_unordered(trial, jobs):
                    self.done[key(row['id'], start, settings)] = row
                    out.write(json.dumps(row) + '\n')
                    out.flush()
        return [self.done[key(m['id'], start, settings)] for m in models]


def with_shapes(book, models):
    """Makes each model's shape, one at a time on the one graphics card, and returns the models that have one."""
    out = []
    for m in models:
        while book.busy() and time.time() < book.end:
            time.sleep(60)
        made = make_shape(book.o, m) if time.time() < book.end else None
        if made:
            out.append({**m, 'shape': made})
    return out


def mean(rows, what='near'):
    """Returns a group's mean score."""
    return round(float(np.mean([r[what] for r in rows])), 4)


def practise(book, start, models, tries):
    """Changes one setting at a time from today's, keeps what scores better, and returns the winners and the story."""
    today = {k: values[0] for k, values in KNOBS[start].items()}
    best = dict(today)
    rows = book.run(models, start, best)
    if rows is None:
        return today, best, []
    score, story = mean(rows), [{'settings': today, 'near': mean(rows)}]
    order = [(k, value) for k, values in KNOBS[start].items() for value in values[1:]]
    random.Random(1).shuffle(order)
    order.sort(key=lambda kv: not kv[0].endswith('--cells'))
    for k, value in order[:tries]:
        if best.get('threefit.--cells') == 'none' and not k.endswith('--cells'):
            continue
        rows = book.run(models, start, {**best, k: value})
        if rows is None:
            break
        story.append({'changed': k, 'to': value, 'near': mean(rows), 'kept': mean(rows) > score})
        print('practice: %s %s=%s: %.4f (best %.4f)' % (start, k, value, mean(rows), score), flush=True)
        if mean(rows) > score:
            best, score = {**best, k: value}, mean(rows)
    return today, best, story


def when_body(pairs):
    """Finds how alike the closest approved model must be for the body start to beat the carve, from (alike, gain) pairs."""
    cuts = [0.0] + sorted(a for a, _ in pairs) + [1.01]
    return max(cuts, key=lambda c: (sum(g for a, g in pairs if a >= c), c))


def by_tool(settings):
    """Writes settings the way recipe.py reads them: {tool: {flag: value}}."""
    out = {}
    for k, value in settings.items():
        tool, flag = k.split('.', 1)
        out.setdefault(tool, {})[flag] = str(value)
    return out


def practise_start(book, learn, learned, o, report, start, test, tested):
    tries_on, proof = learn, test
    if start == 'shape':
        tries_on, proof = (with_shapes(book, g) for g in (learn, test))
        if not tries_on or not proof:
            print('practice: too few shapes were made to practise on them')
            return
    today, best, story = practise(book, start, tries_on, o.tries)
    row = {'today': today, 'best': best, 'story': story}
    before = book.run(proof, start, today)
    after = book.run(proof, start, best) if before else None
    if after:
        row['test'] = {'today': mean(before), 'best': mean(after), 'won': mean(after) >= mean(before) + GAIN}
        use = best if row['test']['won'] else today
        tested[start] = use
        if row['test']['won']:
            learned.update(by_tool({k: v for k, v in best.items() if v != today[k]}))
    report['starts'][start] = row


def main():
    """Practises, tests the winners on models they were not chosen on, and writes what was learned."""
    ap = argparse.ArgumentParser(description='Learn from rebuilding finished models (L1244).')
    ap.add_argument('work')
    ap.add_argument('--models', nargs='+', required=True)
    ap.add_argument('--hours', type=float, default=8.0)
    ap.add_argument('--tries', type=int, default=1000)
    ap.add_argument('--jobs', type=int, default=2)
    ap.add_argument('--starts', default='carve,body')
    ap.add_argument('--practice', type=int, default=24)
    ap.add_argument('--test', type=int, default=12)
    ap.add_argument('--height', type=float, default=1.75)
    ap.add_argument('--busy-cmd')
    ap.add_argument('--report', action='store_true')
    o = ap.parse_args()
    o.work = os.path.abspath(o.work)
    os.makedirs(o.work, exist_ok=True)
    if o.models[0].endswith('.json'):
        models = json.load(open(o.models[0]))
    else:
        models = [{'id': os.path.basename(p)[:-4], 'file': p} for p in bs.models(o.models)]
    starts = o.starts.split(',')
    if len(models) < 4 or any(s not in KNOBS for s in starts):
        print('practice: give at least four models, and starts from: %s' % ', '.join(KNOBS), file=sys.stderr)
        sys.exit(2)
    o.test = min(o.test, len(models) // 3)
    learn, test = group(models, min(o.practice, len(models) - o.test), o.test)
    book = Book(o, models)
    report, learned, tested = {'practice': len(learn), 'test': len(test), 'starts': {}}, {}, {}
    for start in starts:
        practise_start(book, learn, learned, o, report, start, test, tested)
    if set(tested) == {'carve', 'body'}:
        report['choose'] = choose(book, tested, learn, test)
    for name, what in (('practice.json', report), ('learned.json', learned)):
        with open(os.path.join(o.work, name), 'w') as out:
            json.dump(what, out, indent=1)
    show = {k: v.get('test') for k, v in report['starts'].items()}
    print('practice: on the test models: %s; choose: %s' % (json.dumps(show), json.dumps(report.get('choose'))))


def choose(book, tested, learn, test):
    """Learns from the practice group when to start from a body, and checks the rule on the test group."""

    def both(models):
        """Returns (how alike, the body's score, the carve's score) for every model; None when time ran out."""
        body, cut = book.run(models, 'body', tested['body']), book.run(models, 'carve', tested['carve'])
        return body and cut and [(b.get('alike', 0.0), b['near'], c['near']) for b, c in zip(body, cut)]

    known, fresh = both(learn), both(test)
    if not known or not fresh:
        return None
    cut = when_body([(a, b - c) for a, b, c in known])
    return {
        'body_when_alike': round(cut, 4),
        'test_always_carve': round(float(np.mean([c for _, _, c in fresh])), 4),
        'test_always_body': round(float(np.mean([b for _, b, _ in fresh])), 4),
        'test_by_rule': round(float(np.mean([b if a >= cut else c for a, b, c in fresh])), 4),
        'test_best_possible': round(float(np.mean([max(b, c) for _, b, c in fresh])), 4),
    }


if __name__ == '__main__':
    main()
