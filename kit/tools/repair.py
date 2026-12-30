"""Repair: each failed check of a finished model is met with its known fix, and the fix is kept only when it helps (L1220).

A self-run that builds a model and only scores it stops at the first fault a person has already fixed a hundred times:
a leg left as a mesh of its own, a hole in the skin. Each check names its fix in its own words; this runs the checks on
a finished .glb, applies the known fix of every one that fails and can be fixed on the file, runs the checks again, and
keeps the fixed file only when that check passes and no check that passed before now fails. A fault with no fix on
the file (it is fixed earlier, in the build) is listed with the step that fixes it, for the self-run or a person.

Usage (the Python with bpy): python tools/repair.py <in.glb> <out.glb> [--checks hind,holes,loose,stretch]
    [--record repair.json] [--timeout 900]
  --checks   which checks to run, in this order (default: all of them, as FIXES lists them)
  --record   where to write what was found and done (default: <out>.repair.json)
  --timeout  seconds for each check or fix
The input is never written over. Exit 0: every check passed or does not apply. 3: a fault is left (its fix is named
in the record). 1: a check or fix could not run. 2: bad input.

Flow: run each check in order on the current file; on a fault whose words match a file fix, run the fix to a new file,
run that check and every check that passed before on it, and take it as the current file when it passes and nothing
went back; then copy the current file to out.glb and write the record.
Works with: tools/recipe.py (its repair step runs this after the export), tools/hindcheck.py (and --every), tools/limbjoin.py,
tools/skinholes.py, tools/glbfix.mjs, tools/loosecheck.py, tools/stretchcheck.py.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile

MODEL_IN = '{glb}'
MODEL_OUT = '{out}'


KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable

FIXES = {
    'hind': {
        'run': [PY, 'tools/hindcheck.py', MODEL_IN],
        'fixes': [
            {
                'when': 'separate piece',
                'run': [PY, 'tools/limbjoin.py', '--', MODEL_OUT, '{in}', '--limbs', 'auto'],
                'tries': [[], ['--band', '0.24', '--smooth', '80']],
                'lesson': 'L1210',
                'after': 'cut the PC and Phone versions again keeping the hip ring (lod.mjs --keep-join)',
            },
            {'when': '', 'step': 'rebuild the back legs from a sound shape on all fours', 'lesson': 'L1206'},
        ],
    },
    'legs': {
        'run': [PY, 'tools/hindcheck.py', MODEL_IN, '--every'],
        'fixes': [
            {
                'when': 'separate piece',
                'run': [
                    PY,
                    'tools/limbjoin.py',
                    '--',
                    MODEL_OUT,
                    '{in}',
                    '--limbs',
                    'auto',
                    '--limb-bones',
                    r'^leg\d+_',
                ],
                'tries': [[], ['--sink', '0.006'], ['--sink', '0.006', '--band', '0.10']],
                'lesson': 'L1222',
                'after': 'cut the PC and Phone versions again keeping each leg ring (lod.mjs --keep-join)',
            },
            {'when': '', 'step': 'rebuild the legs as one skin with the body', 'lesson': 'L1222'},
        ],
    },
    'holes': {
        'run': [PY, 'tools/skinholes.py', MODEL_IN, '--skin', 'auto'],
        'fixes': [
            {'when': 'hole', 'run': ['node', 'tools/glbfix.mjs', '{in}', MODEL_OUT], 'lesson': 'L242'},
            {'when': '', 'step': 'tools/holefill.py on the carve before paint', 'lesson': 'L1163'},
        ],
    },
    'loose': {
        'run': [PY, 'tools/loosecheck.py', '--', MODEL_IN],
        'fixes': [{'when': '', 'step': 'tools/dropbits.py on the carve after holefill', 'lesson': 'L1193'}],
    },
    'stretch': {
        'run': [PY, 'tools/stretchcheck.py', '--', MODEL_IN],
        'fixes': [{'when': '', 'step': 'tools/handsolid.py on rigged.blend, then export again', 'lesson': 'L1186'}],
    },
}
VERDICT = {0: 'pass', 2: 'n/a'}


def fail(msg, code=2):
    """Print why and stop with the exit code."""
    print('repair: ' + msg)
    sys.exit(code)


def opt(args, key, default):
    """Return the value after a switch, or its default."""
    return args[args.index(key) + 1] if key in args and args.index(key) + 1 < len(args) else default


def run(cmd, timeout):
    """Run a kit command from the kit's folder; return (exit code or None, its output)."""
    try:
        p = subprocess.run(cmd, cwd=KIT, capture_output=True, text=True, errors='replace', timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        return None, 'took longer than %d s' % timeout
    except OSError as e:
        return None, str(e)
    return p.returncode, (p.stdout + p.stderr).strip()


def check(name, glb, timeout):
    """Run one check on a file; return (pass, n/a, fault or error, its words)."""
    code, said = run([x.replace(MODEL_IN, glb) for x in FIXES[name]['run']], timeout)
    if code is None or 'Traceback (most recent call last)' in said:
        return 'error', said[-600:]
    return VERDICT.get(code, 'fault'), said[-600:]


def try_fix(name, fix, cur, passed, work, timeout):
    """Apply a file fix, each of its tries in turn; return (the first new file that passes, how it went)."""
    how = ''
    for extra in fix.get('tries', [[]]):
        new, how = try_once(name, fix['run'] + extra, cur, passed, work, timeout)
        if new:
            return new, how + (' with ' + ' '.join(extra) if extra else '')
    return None, how


def try_once(name, cmd, cur, passed, work, timeout):
    """Apply one file fix; return the new file when its check passes and no passed check fails on it, else None."""
    new = os.path.join(work, '%s-%d.glb' % (name, len(os.listdir(work))))
    code, said = run([x.replace('{in}', cur).replace(MODEL_OUT, new) for x in cmd], timeout)
    if code != 0 or not os.path.isfile(new):
        return None, 'the fix did not run: ' + said[-300:]
    got, words = check(name, new, timeout)
    if got != 'pass':
        return None, 'the fix ran, the check still says: ' + words[-300:]
    back = [p for p in passed if check(p, new, timeout)[0] not in ('pass', 'n/a')]
    if back:
        return None, 'the fix broke ' + ', '.join(back)
    return new, 'fixed'


def fix_fault(cur, n, passed, row, said, timeout, work):
    for fix in FIXES[n]['fixes']:
        if fix['when'] not in said:
            continue
        if 'step' in fix:
            row.update({'after': 'fault', 'fix': fix['step'], 'lesson': fix['lesson'], 'applied': False})
            break
        new, how = try_fix(n, fix, cur, passed, work, timeout)
        row.update(
            {
                'fix': next(x for x in fix['run'] if x.endswith(('.py', '.mjs'))),
                'lesson': fix['lesson'],
                'result': how,
            }
        )
        if new:
            cur = new
            row.update({'after': 'pass', 'applied': True})
            if fix.get('after'):
                row['then'] = fix['after']
            break
    return cur


def repair_model(args, out, src):
    if os.path.realpath(src) == os.path.realpath(out):
        fail('the output must be a new file: the input is never written over')
    names = [x for x in opt(args, '--checks', ','.join(FIXES)).split(',') if x]
    for n in names:
        if n not in FIXES:
            fail('no such check: %s (checks: %s)' % (n, ', '.join(FIXES)))
    timeout = int(opt(args, '--timeout', '900'))
    record = os.path.abspath(opt(args, '--record', os.path.splitext(out)[0] + '.repair.json'))
    rows, passed, cur, broke = [], [], src, False
    with tempfile.TemporaryDirectory(prefix='repair-') as work:
        for n in names:
            got, said = check(n, cur, timeout)
            row = {'check': n, 'before': got, 'said': said.splitlines()[-4:]}
            if got == 'fault':
                cur = fix_fault(cur, n, passed, row, said, timeout, work)
            row.setdefault('after', got)
            broke = broke or got == 'error'
            if row['after'] in ('pass', 'n/a'):
                passed.append(n)
            rows.append(row)
            print('repair: %-8s %-6s -> %-6s %s' % (n, got, row['after'], row.get('fix', '')))
        os.makedirs(os.path.dirname(out) or '.', exist_ok=True)
        shutil.copyfile(cur, out)
    left = [r for r in rows if r['after'] not in ('pass', 'n/a')]
    with open(record, 'w', encoding='utf-8') as f:
        json.dump(
            {'in': src, 'out': out, 'changed': cur != src, 'checks': rows, 'left': [r['check'] for r in left]},
            f,
            indent=1,
        )
    print('repair: %s (%s)' % ('clear' if not left else 'left: ' + ', '.join(r['check'] for r in left), record))
    sys.exit(1 if broke else 3 if left else 0)


def main():
    """Check, fix what has a file fix, check again, write out.glb and the record; exit as the usage says."""
    args = sys.argv[1:]
    if len(args) < 2 or args[0].startswith('--'):
        print(__doc__)
        sys.exit(2)
    src, out = os.path.abspath(args[0]), os.path.abspath(args[1])
    if not os.path.isfile(src) or not src.lower().endswith('.glb'):
        fail('no such .glb: ' + args[0])
    repair_model(args, out, src)


if __name__ == '__main__':
    main()
