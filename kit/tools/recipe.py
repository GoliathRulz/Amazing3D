"""tools/recipe.py - THE RECIPE RUNNER (L1047): one JSON recipe builds a character from its art views to its game file and
scores it against the art, with no one at the keyboard.
Every step a person ran by hand for a
model (carve, head fitter, outline fit, side rounder, paint, spec script, creature, skeleton, export, layover, limbs) is a line
in the recipe, so the next model of its kind starts from it and a self-run loop can try its settings without an agent.

    python tools/recipe.py <recipe.json> [--work <dir>] [--settings <settings.json>] [--set tool.--flag=value ...]
        [--from <step>] [--to <step>] [--timeout 1800] [--dry] [--keep-work]

Run it with the Python that has bpy (the Blender steps run in it, as `python rig/paint.py -- ...`). The recipe:

    {"piece": "merc-ferris", "family": "coated-biped", "height": 1.75,
     "views": {"front": "views/f.png", "side": "views/s.png", "back": "views/b.png", "q045": "...", "q315": "..."},
     "turns": {"side": 270},                       // the views' angles where they differ from layover.py's
     "start": {"carve": "carve"},                  // optional: begin from a saved carve folder instead of the carve step
     "steps": [
       {"tool": "carve", "args": ["--register", "--votes", "1"]},
       {"tool": "headfit", "args": ["--chin", "1.39", "--eyes", "1.548"]},
       {"tool": "outlinefit", "args": ["--rounds", "5"]},   // --art is the recipe's front, side and back views
       {"tool": "roundsides", "args": []},
       {"tool": "paint", "args": ["--joints", "{recipe}/joints.json"]},
       {"tool": "run", "script": "src/gen.py"},              // a script beside the recipe (the creature spec's generator)
       {"tool": "creature", "spec": "src/creature.json"},
       {"tool": "skel", "args": ["--tris", "60000"]},
       {"tool": "export", "args": []},
       {"tool": "layover", "args": ["--bar", "0.96"]}]}

A recipe may begin with {"tool": "makeshape", "args": []} in place of the carve step: tools/makeshape.py makes the shape
from the recipe's views on the local graphics card (L1230). It leaves a carve folder for tools/joints.py and a .glb the
layover can score; the fitters that read a carve's own cut pictures (headfit, outlinefit, roundsides, paint) need `carve`.
Or with {"tool": "bodystart", "args": ["--from", "<folder of approved models>"]}: the closest approved model, bent to the
views (L1243); after a `carve` step it keeps that carve's cut pictures, which the fitters and the paint need. {"tool": "threefit", "args": []} after any start bends its shape to all three views (L1242), and
{"tool": "partstart", "args": ["--from", "<folder>"]} after a bodystart gives it an approved model's hands and feet (L1245).

Each step reads what the one before it made (a carve folder, then a .blend, then the .glb) and writes its own folder
under the work directory (default <recipe dir>/out/<piece>): 01-carve/, 02-headfit/, ... In args, {recipe} is the
recipe's folder, {work} the work folder, {kit} this kit, {view:NAME} a view's path. Paths in the recipe are read from the
recipe's folder.

`--settings` (a JSON object {tool: {flag: value}}) and `--set tool.--flag=value` change a step's flags without editing the
recipe: a flag already there takes the new value, a new one is added, `null` removes it with its value, `true` makes it
a bare switch. This is how a self-run try changes a setting (Amazing3D's self-run `build` stage).

Writes <work>/recipe-run.json: each step's command, seconds, exit code and the report it left (headfit.json,
outlinefit.json, roundsides.json, layover.json), the settings used and the verdict; each step's log is
<work>/logs/NN-tool.log. A recipe that exports always runs `repair` right after it (tools/repair.py, L1220: each failed
check met with its known fix, the rest named in recipe-run.json's repair.fixes for the self-run), and `limbs` (tools/limbcheck.py, L1059: forearms and hands against
the art, front and side), added after the export when the recipe leaves it out. Exit 0: built, the layover, the limbs and
the checks passed. 3: built, a layover bar, a limb reading or a check missed. 1: a step failed (its
log's last lines are printed). 2: a bad recipe. A script step runs only a .py file inside the recipe's folder.

Clean-up is part of every run (L1225): each step's temporary files go to <work>/tmp, removed when the run ends,
whatever its verdict. A whole run that built (exit 0 or 3) then keeps only what it made: every model (.glb), the logs,
recipe-run.json and each step's reports and pictures. The carve, paint and rig working files (.blend, .obj and the
rest) are removed, and recipe-run.json says how much ("tidied"); a script step's folder is left as it is. A failed run, or a
part run (--from or --to), keeps its working files so a --from run can carry on from them. --keep-work keeps them
always."""

import os
import sys
import json
import time
import shlex
import shutil
import subprocess
from types import SimpleNamespace

NAMED = '%s=%s'


KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = {
    'carve': ('tools/carve.py', False, 'views', 'carve'),
    'makeshape': ('tools/makeshape.py', False, 'views', 'glb'),
    'bodystart': ('tools/bodystart.py', False, 'views', 'carve'),
    'threefit': ('tools/threefit.py', False, 'carve', 'carve'),
    'partstart': ('tools/partstart.py', False, 'carve', 'carve'),
    'headfit': ('tools/headfit.py', False, 'carve', 'carve'),
    'outlinefit': ('tools/outlinefit.py', False, 'carve', 'carve'),
    'roundsides': ('tools/roundsides.py', False, 'carve', 'carve'),
    'paint': ('rig/paint.py', True, 'carve', 'blend'),
    'run': (None, False, None, None),
    'creature': ('rig/creature.py', True, 'blend', 'blend'),
    'skel': ('rig/skel.py', True, 'blend', 'blend'),
    'export': ('rig/export.py', True, 'blend', 'glb'),
    'repair': ('tools/repair.py', False, 'glb', 'glb'),
    'layover': ('tools/layover.py', True, 'glb', None),
    'limbs': ('tools/limbcheck.py', True, 'glb', None),
}
REPORTS = (
    'makeshape.json',
    'bodystart.json',
    'threefit.json',
    'partstart.json',
    'headfit.json',
    'outlinefit.json',
    'roundsides.json',
    'layover.json',
    'limbcheck.json',
    'repair.json',
)


def die(msg, code=2):
    print('recipe: ' + msg)
    sys.exit(code)


def read_argument(f, o, v):
    if f == '--work':
        o['work'] = v
    elif f == '--settings':
        merge(o['settings'], json.load(open(v)))
    elif f == '--set':
        if '=' not in v or '.' not in v.split('=', 1)[0]:
            die('--set takes tool.--flag=value, not %s' % v)
        k, val = v.split('=', 1)
        tool, flag = k.split('.', 1)
        try:
            val = json.loads(val)
        except ValueError:
            pass
        merge(o['settings'], {tool: {flag: val}})
    elif f in ('--from', '--to'):
        o[f[2:]] = v
    elif f == '--timeout':
        o['timeout'] = int(v)
    else:
        die('unknown argument ' + f)


def parse():
    a = sys.argv[1:]
    if not a or a[0].startswith('--'):
        print(__doc__)
        sys.exit(2)
    o = {
        'recipe': a[0],
        'work': None,
        'settings': {},
        'from': None,
        'to': None,
        'timeout': 1800,
        'dry': False,
        'keep': False,
    }
    i = 1
    while i < len(a):
        f = a[i]
        if f == '--dry':
            o['dry'] = True
            i += 1
            continue
        if f == '--keep-work':
            o['keep'] = True
            i += 1
            continue
        if i + 1 >= len(a):
            die('%s needs a value' % f)
        v = a[i + 1]
        read_argument(f, o, v)
        i += 2
    return o


def merge(into, more):
    if not isinstance(more, dict):
        die('settings must be an object {tool: {flag: value}}')
    for tool, flags in more.items():
        if not isinstance(flags, dict):
            die('settings for %s must be an object {flag: value}' % tool)
        into.setdefault(tool, {}).update(flags)


def add_argument(args, bare, flag, val):
    if val is None:
        return args
    args += [flag] if bare else [flag, val if isinstance(val, str) else json.dumps(val)]
    return args


def apply(args, flags):
    """A step's args with the settings applied: replace a flag's value, add a new flag, null removes, true is bare."""
    args = list(args)
    for flag, val in flags.items():
        if not flag.startswith('--'):
            die('a setting names a flag with its dashes: %s' % flag)
        at = [i for i, x in enumerate(args) if x == flag]
        bare = val is True
        for i in reversed(at):
            has_val = i + 1 < len(args) and not (args[i + 1].startswith('--') and not args[i + 1][2:3].isdigit())
            del args[i : i + (2 if has_val else 1)]
        args = add_argument(args, bare, flag, val)
    return args


def fill(x, ctx):
    x = str(x).replace('{recipe}', ctx['recipe']).replace('{work}', ctx['work']).replace('{kit}', KIT)
    while '{view:' in x:
        s = x.index('{view:')
        e = x.index('}', s)
        name = x[s + 6 : e]
        if name not in ctx['views']:
            die('no view %s in the recipe' % name)
        x = x[:s] + ctx['views'][name] + x[e + 1 :]
    return x


BUILT = ('built', 'layover-missed', 'limbs-missed', 'checks-missed')
WORKING = (
    'carve',
    'makeshape',
    'bodystart',
    'threefit',
    'partstart',
    'headfit',
    'outlinefit',
    'roundsides',
    'paint',
    'creature',
    'skel',
    'export',
)
KEEP = ('.glb', '.json', '.png', '.jpg', '.txt', '.log')


def size(path):
    """Bytes under a file or folder."""
    if os.path.isfile(path):
        return os.path.getsize(path)
    return sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(path) for f in fs)


def tidy_path(gone, mb, name, work):
    p = os.path.join(work, name)
    step = name.split('-', 1)[-1].split('.', 1)[0].replace('-joints', '')
    if not (name[:2].isdigit() and step in WORKING):
        return gone, mb
    if os.path.isfile(p):
        if not name.endswith(KEEP):
            mb += size(p)
            gone += 1
            os.remove(p)
        return gone, mb
    for d, _, fs in os.walk(p):
        for f in fs:
            fp = os.path.join(d, f)
            if not f.endswith(KEEP):
                mb += os.path.getsize(fp)
                gone += 1
                os.remove(fp)
    for d, _, _ in sorted(os.walk(p), reverse=True):
        if not os.listdir(d):
            os.rmdir(d)
    return gone, mb


def tidy(work):
    """Removes a built run's working files (.blend, .obj and the like) from the working steps' folders and files,
    keeping every model, log, report and picture (L1225). Returns the files and megabytes removed."""
    gone, mb = 0, 0.0
    for name in sorted(os.listdir(work)):
        gone, mb = tidy_path(gone, mb, name, work)
    return {'files': gone, 'mb': round(mb / 1e6, 1)}


def read_reports(out, rec):
    for rp in REPORTS:
        f = os.path.join(out, rp)
        if os.path.exists(f):
            rec[rp[:-5]] = json.load(open(f))


def art_of(j, names):
    return [NAMED % (v, j.views[v]) for v in names if v in j.views]


def carve_command(j):
    return [j.views['front'], j.views['side'], j.views['back'], j.out] + j.args


def makeshape_command(j):
    high = ['--height', str(j.R['height'])] if j.R.get('height') else []
    return [j.out, '--art'] + art_of(j, j.views) + high + j.args


def start_command(j):
    carved = j.state['carve'] or ''
    cmd = [] if j.tool == 'bodystart' else [os.path.join(carved, 'carve.obj')]
    cmd += [j.out, '--art'] + [NAMED % (v, j.views[v]) for v in ('front', 'side', 'back')]
    if j.R.get('height'):
        cmd += ['--height', str(j.R['height'])]
    if os.path.exists(os.path.join(carved, 'proj.json')) and '--carve' not in j.args:
        cmd += ['--carve', j.state['carve']]
    return cmd + j.args


def partstart_command(j):
    if not j.state.get('body'):
        die('step %d (partstart) needs a bodystart step before it, for its bones' % j.n)
    art = [NAMED % (v, j.views[v]) for v in ('front', 'side', 'back')]
    return [j.state['carve'], j.state['body'], j.out, '--art'] + art + j.args


def shape_command(j):
    cmd = [j.state['carve'] or '', j.out] + j.args
    if j.tool == 'outlinefit' and '--art' not in j.args:
        cmd += ['--art'] + art_of(j, ('front', 'side', 'back'))
    return cmd


def paint_command(j):
    return ['--', j.state['carve'] or '', j.out] + j.args


def creature_command(j):
    spec = os.path.join(j.rdir, j.step['spec'])
    return ['--', j.state['blend'] or '', spec, j.out + '.blend', j.out + '-joints.json'] + j.args


def skel_command(j):
    return ['--', j.state['blend'] or '', j.state['joints'] or '', j.out] + j.args


def export_command(j):
    os.makedirs(j.out, exist_ok=True)
    return ['--', j.state['blend'] or '', os.path.join(j.out, j.R['piece'] + '.glb')] + j.args


def repair_command(j):
    os.makedirs(j.out, exist_ok=True)
    made, record = os.path.join(j.out, j.R['piece'] + '.glb'), os.path.join(j.out, 'repair.json')
    return [j.state['glb'] or '', made, '--record', record] + j.args


def limbs_command(j):
    side = j.R.get('turns', {}).get('side')
    turn = ['--turn', 'side=%s' % side] if side else []
    return ['--', j.state['glb'] or '', j.out, '--art'] + art_of(j, ('front', 'side')) + turn + j.args


def layover_command(j):
    cmd = ['--', j.state['glb'] or '', j.out, '--art'] + art_of(j, ('front', 'side', 'back'))
    quarters = [v for v in j.views if v in ('q045', 'q315', 'q135', 'q225')]
    if quarters:
        cmd += ['--quarters'] + art_of(j, quarters)
    if j.R.get('turns'):
        cmd += ['--turn'] + [NAMED % kv for kv in j.R['turns'].items()]
    return cmd + j.args


COMMANDS = {
    'carve': carve_command,
    'makeshape': makeshape_command,
    'bodystart': start_command,
    'threefit': start_command,
    'partstart': partstart_command,
    'headfit': shape_command,
    'outlinefit': shape_command,
    'roundsides': shape_command,
    'paint': paint_command,
    'creature': creature_command,
    'skel': skel_command,
    'export': export_command,
    'repair': repair_command,
    'limbs': limbs_command,
    'layover': layover_command,
}


def step_command(j):
    if j.tool != 'run':
        return [sys.executable, os.path.join(KIT, TOOLS[j.tool][0])] + COMMANDS[j.tool](j)
    sp = os.path.realpath(os.path.join(j.rdir, j.step.get('script', '')))
    if not sp.endswith('.py') or not sp.startswith(os.path.realpath(j.rdir) + os.sep):
        die('a run step takes a .py script inside the recipe folder')
    return [sys.executable, sp] + j.args


def run_step(j, cmd, rec, work, limit, env):
    reads = TOOLS[j.tool][2]
    if reads and reads != 'views' and not j.state[reads]:
        die(
            'step %d (%s) has nothing to read: no %s before it (give "start" or run from earlier)'
            % (j.n, j.tool, reads)
        )
    t0 = time.time()
    log = os.path.join(work, 'logs', '%02d-%s.log' % (j.n, j.tool))
    with open(log, 'w') as lf:
        try:
            code = subprocess.run(
                cmd, cwd=j.rdir, stdout=lf, stderr=subprocess.STDOUT, timeout=limit, env=env, check=False
            ).returncode
        except subprocess.TimeoutExpired:
            code = 'timeout'
    rec.update({'seconds': round(time.time() - t0, 1), 'exit': code, 'log': os.path.relpath(log, work)})
    read_reports(j.out, rec)
    print('%02d %-10s %6.1f s  exit %s' % (j.n, j.tool, rec['seconds'], code))
    return code


MISSES = {'layover': 'layover-missed', 'limbs': 'limbs-missed', 'repair': 'checks-missed'}


def judge_step(tool, code, verdict):
    if code == 0:
        return verdict, True
    if tool in MISSES and code == 3:
        return (MISSES[tool] if tool == 'layover' or verdict == 'built' else verdict), True
    return ('no-room' if tool == 'makeshape' and code == 4 else 'failed'), False


def read_recipe(rpath, rdir):
    R = json.load(open(rpath))
    for k in ('piece', 'views', 'steps'):
        if k not in R:
            die('the recipe has no "%s"' % k)
    if not str(R['piece']).replace('-', '').replace('_', '').isalnum():
        die('piece must be a plain id')
    views = {k: os.path.join(rdir, v) for k, v in R['views'].items()}
    for k, v in views.items():
        if not os.path.exists(v):
            die('view %s not found: %s' % (k, v))
    return R, views


def note_made(made, out, state, tool):
    if tool == 'makeshape':
        made, state['carve'] = ('glb', os.path.join(out, 'shape.glb')), out
    if made:
        state[made[0]] = made[1]
    if tool == 'bodystart':
        state['body'] = out
    if tool == 'creature':
        state['joints'] = out + '-joints.json'
    return made


def close_run(o, run, state, tmp, verdict, work):
    run['verdict'] = 'dry' if o['dry'] else verdict
    run['glb'] = state['glb']
    lim = next((s.get('limbcheck') for s in run['steps'] if s.get('limbcheck')), None)
    if lim:
        run['limbs'] = {'readings': len(lim.get('rows', [])), 'fails': lim.get('fails', [])}
    rep = next((s.get('repair') for s in run['steps'] if s.get('repair')), None)
    if rep:
        run['repair'] = {
            'changed': rep.get('changed'),
            'left': rep.get('left', []),
            'fixes': [r for r in rep.get('checks', []) if r.get('fix')],
        }
    lay = next((s.get('layover') for s in run['steps'] if s.get('layover')), None)
    if lay:
        run['layover'] = {
            'views': {k: v['layover'] for k, v in lay['views'].items()},
            'mean': lay.get('mean'),
            'fails': lay.get('fails', []),
        }
    shutil.rmtree(tmp, ignore_errors=True)
    if not (o['dry'] or o['keep'] or o['from'] or o['to']) and verdict in BUILT:
        run['tidied'] = tidy(work)


def complete_steps(R, rdir):
    if 'export' in [s['tool'] for s in R['steps']] and 'limbs' not in [s['tool'] for s in R['steps']]:
        last = max(i for i, s in enumerate(R['steps']) if s['tool'] == 'export')
        R['steps'].insert(last + 1, {'tool': 'limbs', 'args': [], 'auto': 'L1059'})
    if 'export' in [s['tool'] for s in R['steps']] and 'repair' not in [s['tool'] for s in R['steps']]:
        last = max(i for i, s in enumerate(R['steps']) if s['tool'] == 'export')
        R['steps'].insert(last + 1, {'tool': 'repair', 'args': [], 'auto': 'L1220'})
    spec_ = next((os.path.join(rdir, s['spec']) for s in R['steps'] if s['tool'] == 'creature' and s.get('spec')), None)
    if (
        spec_
        and os.path.exists(spec_)
        and any(str(l_.get('name', '')).startswith('arm') for l_ in json.load(open(spec_)).get('limbs', []))
    ):
        for s in R['steps']:
            if s['tool'] == 'paint' and '--zone-arms' not in s.get('args', []) and '--joints' not in s.get('args', []):
                s['args'] = list(s.get('args', [])) + ['--zone-arms', spec_]
                s['auto'] = 'L1199'
                print(
                    'recipe: paint gets --zone-arms %s: the model has carved arms (L1199)'
                    % os.path.relpath(spec_, rdir)
                )
    names = [s['tool'] for s in R['steps']]
    return names


def step_output(R, makes, out, tool):
    made = {
        'carve': ('carve', out),
        'blend': (
            'blend',
            out + '.blend'
            if tool == 'creature'
            else os.path.join(out, 'carved.blend' if tool == 'paint' else 'rigged.blend'),
        ),
        'glb': ('glb', os.path.join(out, R['piece'] + '.glb')),
    }.get(makes)
    return made


def check_settings(names, o):
    for t in o['settings']:
        if t not in names:
            die('settings name a step the recipe does not have: %s' % t)


def steps_to_run(R, names, o, rdir):
    lo = names.index(o['from']) if o['from'] else 0
    hi = names.index(o['to']) if o['to'] else len(names) - 1
    state = {
        'carve': os.path.join(rdir, R['start']['carve']) if R.get('start', {}).get('carve') else None,
        'blend': None,
        'joints': None,
        'glb': None,
    }
    return hi, lo, state


def main():
    o = parse()
    rpath = os.path.abspath(o['recipe'])
    rdir = os.path.dirname(rpath)
    R, views = read_recipe(rpath, rdir)
    work = os.path.abspath(o['work'] or os.path.join(rdir, 'out', R['piece']))
    os.makedirs(os.path.join(work, 'logs'), exist_ok=True)
    ctx = {'recipe': rdir, 'work': work, 'views': views}
    names = complete_steps(R, rdir)
    for n in names:
        if n not in TOOLS:
            die('no such tool: %s (tools: %s)' % (n, ', '.join(TOOLS)))
    check_settings(names, o)
    hi, lo, state = steps_to_run(R, names, o, rdir)
    run = {
        'piece': R['piece'],
        'family': R.get('family'),
        'recipe': os.path.relpath(rpath, rdir),
        'kit': KIT,
        'settings': o['settings'],
        'steps': [],
        'started': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
    }
    tmp = os.path.join(work, 'tmp')
    os.makedirs(tmp, exist_ok=True)
    env = dict(os.environ, TMPDIR=tmp, TEMP=tmp, TMP=tmp)
    verdict = 'built'
    for n, step in enumerate(R['steps'], 1):
        tool = step['tool']
        out = os.path.join(work, '%02d-%s' % (n, tool))
        args = [fill(x, ctx) for x in apply(step.get('args', []), o['settings'].get(tool, {}))]
        j = SimpleNamespace(R=R, args=args, n=n, out=out, rdir=rdir, state=state, step=step, tool=tool, views=views)
        cmd = step_command(j)
        made = step_output(R, TOOLS[tool][3], out, tool)
        rec = {'step': n, 'tool': tool, 'cmd': ' '.join(shlex.quote(c) for c in cmd)}
        if n - 1 < lo or n - 1 > hi:
            rec['skipped'] = True
        elif o['dry']:
            print(rec['cmd'])
        else:
            code = run_step(j, cmd, rec, work, o['timeout'], env)
            verdict, on = judge_step(tool, code, verdict)
            if not on:
                rec['tail'] = open(os.path.join(work, rec['log']), errors='replace').read()[-1500:]
                print(rec['tail'])
                run['steps'].append(rec)
                break
        made = note_made(made, out, state, tool)
        run['steps'].append(rec)
    close_run(o, run, state, tmp, verdict, work)
    run['finished'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    json.dump(run, open(os.path.join(work, 'recipe-run.json'), 'w'), indent=1)
    print('recipe: %s (%s)' % (run['verdict'], os.path.join(work, 'recipe-run.json')))
    sys.exit({'built': 0, 'dry': 0, 'layover-missed': 3, 'limbs-missed': 3, 'checks-missed': 3}.get(verdict, 1))


main()
