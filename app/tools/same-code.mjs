// tools/same-code.mjs: proves a formatting or comment change moved no behaviour. For every JavaScript, CSS, Python and
// Swift file that differs between two commits, it parses both versions and compares what the parser sees, with
// positions, whitespace, quote style and comments (and Python docstrings) set aside; any difference fails the run.
// Flow: list the changed source files between <base> and <head> (git diff), read both versions (git show), parse
// JavaScript with espree, CSS with postcss and Python with its own ast module, strip Swift to its code, compare; print
// one line per file that differs and exit 1 when any does, 0 when every change was layout or comments only.
// Usage: node tools/same-code.mjs <base> <head>, where head may be WORKTREE for the uncommitted files.
// Works with: espree and postcss (dev dependencies), npm run format (the change it checks), docs/CODE-STANDARD.md
// section 9 (cleanup lands on its own, proven to keep behaviour).
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import * as espree from 'espree';
import postcss from 'postcss';

// Tree keys that hold position or source spelling, not meaning: left out of the comparison.
const SKIP_KEYS = new Set([
  'start',
  'end',
  'loc',
  'range',
  'raw',
  'raws',
  'source',
  'comments',
  'tokens',
  'parent',
  'inputs',
  'inputId',
]);

// Reads one file at one commit, or null when the file does not exist there.
function readAt(commit, file) {
  try {
    return execFileSync('git', ['show', `${commit}:${file}`], { encoding: 'utf8', maxBuffer: 1 << 28 });
  } catch {
    return null;
  }
}

// Parses JavaScript as a module when it imports or exports, else as a script; returns the tree.
function parseJs(text, file) {
  const sourceType = file.endsWith('.mjs') || /^\s*(import|export)\s/m.test(text) ? 'module' : 'script';
  return espree.parse(text.replace(/^#!.*/, ''), { ecmaVersion: 'latest', sourceType });
}

// Reduces a CSS value to its meaning: whitespace collapsed, quotes made one kind, hex colours in lower case and a
// leading zero on every decimal (.5 and 0.5 are the same number), and attribute values unquoted ([a=b] is [a='b']).
function cssValue(v) {
  return String(v)
    .replace(/(^|[^\w.])\.(\d)/g, '$10.$2')
    .replace(/=(['"])([\w-]+)\1\]/g, '=$2]')
    .replace(/#[0-9a-fA-F]{3,8}\b/g, (m) => m.toLowerCase())
    .replace(/\s+/g, ' ')
    .replace(/"/g, "'")
    .replace(/\s*([,()/])\s*/g, '$1')
    .trim();
}

// Turns a parsed tree into plain data with positions, spelling and comments removed, for comparison; css is true for
// a stylesheet, whose values are compared with their spacing and quotes set aside.
function strip(node, css) {
  if (Array.isArray(node)) return node.map((n) => strip(n, css)).filter((n) => !(n && n.type === 'comment'));
  if (!node || typeof node !== 'object') return node;
  if (!css && (node.type === 'Property' || node.type === 'PropertyDefinition') && !node.computed) {
    // A quoted key and a bare one name the same property ('a': 1 and a: 1): compare them as the bare name.
    const k = node.key;
    if (k && k.type === 'Literal' && typeof k.value === 'string')
      node = { ...node, key: { type: 'Identifier', name: k.value } };
  }
  const out = {};
  for (const k of Object.keys(node)) {
    if (SKIP_KEYS.has(k)) continue;
    if (css && /^(value|selector|params|prop)$/.test(k)) out[k] = cssValue(node[k]);
    else out[k] = strip(node[k], css);
  }
  return out;
}

// The Python reader: prints a file's syntax tree with its docstrings left out (a docstring is a comment to a reader).
const PY_TREE = [
  'import ast, sys',
  'tree = ast.parse(sys.stdin.read())',
  'for n in ast.walk(tree):',
  '    body = getattr(n, "body", None)',
  '    if isinstance(body, list) and body and isinstance(body[0], ast.Expr) and isinstance(getattr(body[0], "value", None), ast.Constant) and isinstance(body[0].value.value, str):',
  '        n.body = body[1:] or [ast.Pass()]',
  'print(ast.dump(tree))',
].join('\n');

// Removes Swift comments (line and block) and all spacing, leaving the code's own characters in order.
function swiftCode(text) {
  let out = '';
  let i = 0;
  let str = false;
  while (i < text.length) {
    const two = text.slice(i, i + 2);
    if (!str && two === '//') {
      while (i < text.length && text[i] !== '\n') i++;
    } else if (!str && two === '/*') {
      const end = text.indexOf('*/', i + 2);
      i = end < 0 ? text.length : end + 2;
    } else {
      if (text[i] === '"' && text[i - 1] !== '\\') str = !str;
      if (str || !/\s/.test(text[i])) out += text[i];
      i++;
    }
  }
  return out;
}

// Returns the meaning of one file's text: its parsed, stripped tree as a JSON string (Python: ast.dump without
// docstrings; Swift: the code with comments and spacing removed).
function meaning(text, file) {
  if (file.endsWith('.py')) return execFileSync('python3', ['-I', '-c', PY_TREE], { input: text, encoding: 'utf8' });
  if (file.endsWith('.swift')) return swiftCode(text);
  if (file.endsWith('.css')) return JSON.stringify(strip(postcss.parse(text).toJSON(), true));
  return JSON.stringify(strip(parseJs(text, file), false));
}

// Compares every changed file between the two commits and exits with the verdict.
function main() {
  const [base = 'HEAD~1', head = 'HEAD'] = process.argv.slice(2);
  const range = head === 'WORKTREE' ? [base] : [base, head];
  const changed = execFileSync('git', ['diff', '--name-only', '--diff-filter=M', ...range], { encoding: 'utf8' })
    .split('\n')
    .filter((f) => /\.(js|mjs|cjs|css|py|swift)$/.test(f));
  const moved = [];
  for (const f of changed) {
    const a = readAt(base, f);
    const b = head === 'WORKTREE' ? fs.readFileSync(f, 'utf8') : readAt(head, f);
    try {
      if (meaning(a, f) !== meaning(b, f)) moved.push(f);
    } catch (e) {
      moved.push(`${f} (cannot parse: ${e.message})`);
    }
  }
  if (moved.length && process.env.SAME_CODE_DEBUG) {
    // SAME_CODE_DEBUG=1 prints where the first file's two meanings part, to see what moved.
    const f = moved[0];
    const a = meaning(readAt(base, f), f);
    const b = meaning(head === 'WORKTREE' ? fs.readFileSync(f, 'utf8') : readAt(head, f), f);
    let i = 0;
    while (a[i] === b[i]) i++;
    console.error(`${f}\n  before: ${a.slice(i - 200, i + 200)}\n  after:  ${b.slice(i - 200, i + 200)}`);
  }
  if (moved.length) {
    console.error('These files changed more than their layout:\n' + moved.join('\n'));
    process.exitCode = 1;
    return;
  }
  console.log(`same code: ${changed.length} changed file(s), every change layout only (${base}..${head})`);
}

main();
