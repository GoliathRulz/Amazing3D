import sys
import os
import json
import itertools
import numpy as np

a = sys.argv[1:]
mn = 0.012
sf = 0.4
files = []
i = 0
while i < len(a):
    if a[i] == '--min':
        mn = float(a[i + 1])
        i += 2
        continue
    if a[i] == '--same-family':
        sf = float(a[i + 1])
        i += 2
        continue
    if os.path.isdir(a[i]):
        for r, _, fs in os.walk(a[i]):
            files += [os.path.join(r, f) for f in fs if f == 'headfit.json']
    else:
        files.append(a[i])
    i += 1
H = [(f, json.load(open(f))) for f in sorted(set(files))]
if not H:
    print('headcheck: no heads')
    sys.exit(2)
bad = 0
for (fa, a_), (fb, b_) in itertools.combinations(H, 2):
    sa, sb = np.array(a_['signature']), np.array(b_['signature'])
    if sa.shape != sb.shape:
        print('headcheck: %s and %s have signatures of different sizes (refit both)' % (fa, fb))
        bad += 1
        continue
    d = float(np.sqrt(np.mean((sa - sb) ** 2)))
    if d < mn:
        print(
            'headcheck: %s and %s are the same face (%.4f, least %.3f): pick another base shape or settings from the art'
            % (fa, fb, d, mn)
        )
        bad += 1
fam = {}
for f, h in H:
    fam.setdefault(h['family'], []).append(f)
if len(H) >= 5:
    for k, v in fam.items():
        if len(v) / len(H) > sf:
            print('headcheck: %d of %d heads are %s (most %d%%)' % (len(v), len(H), k, round(100 * sf)))
            bad += 1
print(
    'headcheck: %d heads, %s; %s'
    % (
        len(H),
        ', '.join('%s %d' % (k, len(v)) for k, v in sorted(fam.items())),
        'all differ' if not bad else '%d faults' % bad,
    )
)
sys.exit(1 if bad else 0)
