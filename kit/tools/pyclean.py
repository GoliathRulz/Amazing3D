"""tools/pyclean.py - the two rules a code scanner holds Python to that Ruff does not have, over the whole kit.

    python3 tools/pyclean.py [file.py ...]        (no file: every Python file in the repository)
    python3 tools/pyclean.py --self-test

1. No function is harder to follow than LIMIT: SonarQube's cognitive complexity (its rule S3776). Each if, loop, except
   and conditional value adds one, and one more for every such block it sits in; each else, elif and run of "and" or
   "or" adds one. A function inside another counts as part of it, but not when
   making it is all the outer one does.
2. No text is written out REPEATS times or more in one file (rule S1192): it gets a named constant. Only texts of
   SHORTEST characters or more with more in them than letters, digits, "_" and "-" count, and never a docstring.
Exit 0 pass, 1 with a line for each fault.

Flow: list the files, read each one's syntax tree, weigh its functions, count its texts, print each fault.
Works with: package.json (`npm run check` runs it), docs/CODE-STANDARD.md (the standard), ruff.toml (every other rule).
"""

import ast
import collections
import os
import re
import subprocess
import sys

LIMIT, REPEATS, SHORTEST = 15, 3, 5
NAME_LIKE, PATTERN_LIKE = re.compile(r'[_\-\w]+'), re.compile(r'[_\-\w.%]+')
INNER = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)
BLOCKS = (ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.IfExp)
GIT = next((p for p in ('/usr/bin/git', '/usr/local/bin/git', '/opt/homebrew/bin/git') if os.path.exists(p)), 'git')


def weigh_all(nodes, deep):
    """The weight of several pieces of code at one depth."""
    return sum(weigh(n, deep) for n in nodes)


def weigh_if(node, deep, chained=False):
    """An if with its elifs and else: the first costs its depth, each elif and the else cost one."""
    cost = (1 if chained else 1 + deep) + weigh(node.test, deep) + weigh_all(node.body, deep + 1)
    if len(node.orelse) == 1 and isinstance(node.orelse[0], ast.If):
        return cost + weigh_if(node.orelse[0], deep, True)
    return cost + (1 + weigh_all(node.orelse, deep + 1) if node.orelse else 0)


def weigh(node, deep):
    """The weight of one piece of code that sits in deep blocks."""
    if isinstance(node, ast.If):
        return weigh_if(node, deep)
    inside = list(ast.iter_child_nodes(node))
    if isinstance(node, BLOCKS):
        other = 1 if isinstance(node, (ast.For, ast.AsyncFor, ast.While)) and node.orelse else 0
        return 1 + deep + other + weigh_all(inside, deep + 1)
    if isinstance(node, ast.BoolOp):
        return 1 + weigh_all(inside, deep)
    return weigh_all(inside, deep + 1 if isinstance(node, INNER) else deep)


def functions(tree):
    """The outermost functions, a class's own among them: one inside another is weighed with it."""
    for node in ast.iter_child_nodes(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            yield node
        else:
            yield from functions(node)


def is_name(text):
    """Whether a text is only a name, or the pattern a name is made by."""
    return bool(NAME_LIKE.fullmatch(text) or ('%' in text and PATTERN_LIKE.fullmatch(text)))


def repeats(tree):
    """Each text written REPEATS times or more, with the line it is first on and how often it comes."""
    said = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Expr)}
    said |= {id(p) for n in ast.walk(tree) if isinstance(n, ast.JoinedStr) for p in n.values}
    lines = collections.defaultdict(list)
    for n in ast.walk(tree):
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in said:
            if len(n.value) >= SHORTEST and not is_name(n.value):
                lines[n.value].append(n.lineno)
    return [(min(at), text, len(at)) for text, at in lines.items() if len(at) >= REPEATS]


def faults(code):
    """Every fault in one file's code, as (line, words)."""
    tree = ast.parse(code)
    out = []
    for f in functions(tree):
        makes_one = len(f.body) == 2 and isinstance(f.body[0], ast.FunctionDef) and isinstance(f.body[1], ast.Return)
        cost = weigh_all(f.body[0].body if makes_one else f.body, 0)
        if cost > LIMIT:
            out.append((f.lineno, '%s() weighs %d (%d at most): split it into named steps' % (f.name, cost, LIMIT)))
    for line, text, n in repeats(tree):
        out.append((line, '%r is written %d times: give it a named constant' % (text[:60], n)))
    return sorted(out)


def self_test():
    """A function one over the limit, a chain of elifs and a text written three times each give the right answer."""
    nest = 'def f(a):\n' + ''.join('%sif a:\n' % ('    ' * (k + 1)) for k in range(5)) + '    ' * 6 + 'g(a)\n'
    one = nest + '    return a and b\n'
    chain = 'def f(a):\n    if a:\n        g()\n    elif b:\n        g()\n    else:\n        g()\n'
    text = "x = ['two words', 'two words', 'two words', 'name', 'name', 'name']\n"
    ok = (
        not faults(nest)
        and len(faults(one)) == 1
        and weigh_all(ast.parse(chain).body[0].body, 0) == 3
        and len(faults(text)) == 1
        and not faults(text.replace("'two words', ", '', 1))
    )
    print('pyclean self-test: %s' % ('ok' if ok else 'FAILED'))
    return 0 if ok else 1


def main(argv):
    """Checks the files named, or every Python file git knows, and prints each fault."""
    if '--self-test' in argv:
        return self_test()
    files = argv or subprocess.run([GIT, 'ls-files', '*.py'], capture_output=True, text=True, check=True).stdout.split()
    bad = 0
    for path in files:
        with open(path, encoding='utf-8') as f:
            for line, words in faults(f.read()):
                print('%s:%d %s' % (path, line, words))
                bad += 1
    print('pyclean: %d file(s), %d fault(s)' % (len(files), bad))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
