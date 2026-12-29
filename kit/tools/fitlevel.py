"""tools/fitlevel.py - the fit levels a build is held to (L1324), read from specs/fit-levels.json: lite 0.80, normal 0.90,
realistic 0.95. A level is a floor, not an aim: every likeness check of the build must reach it, and a run keeps trying
to go above it while a round still gains.

    python3 tools/fitlevel.py [level]      prints the level's bar (the default level's with no name); exit 2 on a bad name

Flow: bar() reads the file and returns the named level's number, rounds() its most tuning rounds; main() prints the bar.
Works with: tools/facemake.py (a person's "level", realistic when not given), tools/frontcheck.py and tools/facelike.py
(--level in place of --bar).
"""

import json
import os
import sys

LEVELS = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), '..', 'specs', 'fit-levels.json'
)


def bar(level=None):
    """The bar of a level by name (the file's default with None); raises KeyError for a name it does not know."""
    d = json.load(open(LEVELS))
    return float(d['levels'][level or d['default']])


def rounds(level=None):
    """The most tuning rounds a face gets at a level (L1410), 4 for a level the file gives none."""
    d = json.load(open(LEVELS))
    return int(d.get('rounds', {}).get(level or d['default'], 4))


def main(argv):
    """Prints the bar of the level named on the command line."""
    try:
        print('%.2f' % bar(argv[0] if argv else None))
    except KeyError:
        print('fitlevel: no level %s; the levels are %s' % (argv[0], ', '.join(json.load(open(LEVELS))['levels'])))
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
