"""The whole body reaches its fit level from the front, the side and the back, or the owner signs for it (L1333, S157).

The level's number comes from specs/fit-levels.json through fitlevel.py and is a floor for each view by itself: a fine
side never makes up for a poor front. It takes the scores tools/layover.py wrote for this very file and keeps them in
<model>.fit.json, which glbcheck --deliver asks for. Its level, sha256 and scores are the "fit" a library row carries.

    python tools/bodyfloor.py <model.glb> --level lite|normal|realistic --layover <layover.json> [<layover.json> ...]
        [--kind "realistic human"] [--exception signed.json]
    python tools/bodyfloor.py --self-test

A view drawn in another pose is scored on a posed copy (drawnpose.py) and handed in as one more layover.json, after the
first: it replaces that view's score, counts only when the copy was posed from this very file, and is named in the
record. A realistic human is held to realistic whatever --level says.

signed.json is the sign-off of the owner named in specs/owner.json, for this build and never written for them: {"by",
"at": ISO time, "sha256", "gaps": [every view that is short, by name], "evidence": the side by side, "decision": their
words and where they said them}. A new build needs a new one.

Exit 0 when every view reaches the floor or is signed for, 3 when not, 2 on bad input.
Flow: read the scores, take the level's floor, list the views under it, look for a sign-off, write the record.
Works with: layover.py (the scores), fitlevel.py (the floor), drawnpose.py, glbcheck.mjs --deliver (S157)."""

import argparse
import hashlib
import json
import os
import re
import sys

from fitlevel import bar

VIEWS = ('front', 'side', 'back')
OWNER_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'specs', 'owner.json')


def sha_of(path):
    """The sha256 of a file."""
    with open(path, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()


def owner():
    """The project owner's name; a missing or empty one stops the check instead of letting anyone sign."""
    with open(OWNER_FILE, encoding='utf-8') as f:
        name = str(json.load(f).get('owner') or '').strip()
    if not name:
        raise ValueError('specs/owner.json names no owner')
    return name


def gather(reports, sha):
    """The three views' scores from layover reports of this file or of posed copies of it, and what does not count."""
    scores, posed, hidden, fails = {}, [], [], []
    for r in reports:
        copy = r.get('posed_from') == sha
        if r.get('sha256') != sha and not copy:
            fails.append('a layover of another build (%s): score this one again' % r.get('model'))
            continue
        for v in VIEWS:
            if v in r.get('views', {}):
                scores[v] = r['views'][v]['layover']
                posed = [p for p in posed if p != v] + ([v] if copy else [])
        if r.get('hide'):
            hidden.append(r['hide'])
    fails += ['no score from the %s' % v for v in VIEWS if v not in scores]
    return scores, posed, hidden, fails


def sign_fails(x, sha, short):
    """Why a sign-off does not count, as a list; empty when it does. The same questions as the studio's artExceptionCheck."""
    if not isinstance(x, dict):
        return ['the sign-off is not a record']
    out = []
    if x.get('by') != owner():
        out.append("the sign-off is not the project owner's: only the owner signs for a build under its floor")
    if not re.match(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}', str(x.get('at') or '')):
        out.append('the sign-off has no time (at)')
    if x.get('sha256') != sha:
        out.append('the sign-off is for another build')
    gaps = x.get('gaps') if isinstance(x.get('gaps'), list) else []
    out += ['the sign-off does not name the %s' % v for v in short if not any(v in str(g).lower() for g in gaps)]
    out += ['the sign-off has no %s' % k for k in ('evidence', 'decision') if not str(x.get(k) or '').strip()]
    return out


def judge(sha, level, reports, kind='', signed=None):
    """The record for a file with this sha256: its scores, its floor, and why it fails if it does."""
    level = 'realistic' if 'realistic human' in kind.lower() else level
    floor = bar(level)
    scores, posed, hidden, fails = gather(reports, sha)
    short = [v for v in VIEWS if v in scores and not scores[v] >= floor - 1e-9]
    rec = {'sha256': sha, 'level': level, 'floor': floor, 'scores': scores}
    if posed:
        rec['posed'] = posed
    if hidden:
        rec['hidden'] = hidden
    if short:
        why = sign_fails(signed, sha, short) if signed is not None else ['no sign-off by the project owner']
        if why:
            under = ', '.join('%s %.3f' % (v, scores[v]) for v in short)
            fails.append('under the %s floor %.2f: %s (%s)' % (level, floor, under, '; '.join(why)))
        else:
            rec['fitException'] = signed
    return {**rec, 'fails': fails, 'result': 'fail' if fails else 'pass'}


def self_test():
    """Every way through the floor, and every way round it that must stay shut."""
    lite = bar('lite')

    def lay(sha='a', **views):
        """A layover report with these views' scores."""
        return {'sha256': sha, 'model': sha, 'views': {v: {'layover': s} for v, s in views.items()}}

    good, low = lay(front=lite, side=0.99, back=0.9), lay(front=lite - 0.001, side=0.99, back=0.99)
    posed = {**lay('p', side=0.9), 'posed_from': 'a'}
    sign = {'by': owner(), 'at': '2026-01-01T10:00', 'sha256': 'a', 'gaps': ['front'], 'evidence': 'e', 'decision': 'd'}

    others = ('Claude', 'coordinator', 'AI', '', None)

    def passes(*reports, level='lite', **more):
        """Whether this evidence passes for the file 'a'."""
        return judge('a', level, list(reports), **more)['result'] == 'pass'

    cases = (
        ('every view at the floor passes', passes(good)),
        ('one view a hair under fails', not passes(low)),
        ('a higher level has a higher floor', not passes(good, level='normal')),
        ('a realistic human is held to realistic', not passes(good, kind='Realistic human')),
        ('a missing view fails', not passes(lay(front=0.9, side=0.9))),
        ('another build fails', not passes(lay('b', front=1, side=1, back=1))),
        ('a posed copy of this file counts', passes(lay(front=0.9, side=0.4, back=0.9), posed)),
        ('a posed copy of another does not', not passes(good, {**posed, 'posed_from': 'b'})),
        ('the owner may sign', passes(low, signed=sign)),
        ('no one else may', not any(passes(low, signed={**sign, 'by': n}) for n in others)),
        ('not for another build', not passes(low, signed={**sign, 'sha256': 'b'})),
        ('not without naming the view', not passes(low, signed={**sign, 'gaps': ['side']})),
        ('not without their decision', not passes(low, signed={**sign, 'decision': ' '})),
        ('a sign-off does not stand in for a missing view', not passes(lay(front=0.1), signed=sign)),
    )
    bad = [name for name, ok in cases if not ok]
    print('bodyfloor: self-test %s' % ('pass' if not bad else 'FAIL: ' + '; '.join(bad)))
    return 1 if bad else 0


def main():
    """Read the command line, judge the model, write its record and say how it went."""
    if '--self-test' in sys.argv:
        return self_test()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('model')
    ap.add_argument('--level', required=True)
    ap.add_argument('--layover', nargs='+', required=True)
    ap.add_argument('--kind', default='')
    ap.add_argument('--exception')
    a = ap.parse_args()
    try:
        reports = [json.load(open(f, encoding='utf-8')) for f in a.layover]
        signed = json.load(open(a.exception, encoding='utf-8')) if a.exception else None
        rec = judge(sha_of(a.model), a.level, reports, a.kind, signed)
    except KeyError as e:
        print('bodyfloor: no such level or score: %s' % e)
        return 2
    except (OSError, ValueError) as e:
        print('bodyfloor: %s' % e)
        return 2
    with open(re.sub(r'\.(glb|gltf)$', '.fit.json', a.model), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(rec, f, indent=1)
    posed = rec.get('posed', [])
    said = ', '.join('%s %.3f%s' % (v, s, ' (posed)' if v in posed else '') for v, s in rec['scores'].items())
    name = os.path.basename(a.model)
    print('bodyfloor: %s: %s at %s %.2f: %s' % (name, rec['result'], rec['level'], rec['floor'], said))
    for f in rec['fails']:
        print('  FAIL ' + f)
    return 3 if rec['fails'] else 0


if __name__ == '__main__':
    sys.exit(main())
