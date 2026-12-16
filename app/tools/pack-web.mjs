#!/usr/bin/env node
// app/tools/pack-web.mjs - builds the web edition's package, amazing3d-web-<version>.tar.gz, from this tree.
//
//   node app/tools/pack-web.mjs --out <dir> [--pubkey <file> --rules-pubkey <file> --as-version X.Y.Z]
//
// The archive is the whole install: amazing3d-web/start.mjs (the launcher), current.json, and
// versions/<version>/ (VERSION.json, SHA256SUMS of that folder, components.json, keys/, shell/, web/, amazing3d/).
// The same file is the first download and every later update; the server installs only versions/<version>/ from it.
// amazing3d/ is copied only after each file matches the tree's SHA256SUMS. --pubkey is for tests: a release uses
// app/keys/update.pub, and stops when that holds no key. --rules-pubkey and --as-version are for tests too (an
// update to a newer version, signed by a test key); the release workflow passes none of the three.
// Flow: read the versions and the key, gather versions/<version>/ (with its SHA256SUMS) and the launcher, and write the
// archive with writeTarGz().
// Works with: lib.mjs, ../web/lib/tar.mjs, web/launcher/start.mjs, the app-release workflow and the web edition tests.
import fs from 'node:fs';
import path from 'node:path';
import { APP, components, info, publicKeyOrStop, rulesFiles, sha, walk } from './lib.mjs';
import { writeTarGz } from '../web/lib/tar.mjs';

const arg = (n) => {
  const i = process.argv.indexOf(n);
  return i > 0 ? process.argv[i + 1] : null;
};
const out = arg('--out');
if (!out) {
  console.error('pack-web: --out <dir> is required');
  process.exit(2);
}

const i = info();
if (arg('--as-version')) {
  if (!/^\d+\.\d+\.\d+$/.test(arg('--as-version'))) throw new Error('--as-version X.Y.Z');
  i.app = arg('--as-version');
}
const pub = arg('--pubkey') ? fs.readFileSync(arg('--pubkey'), 'utf8') : publicKeyOrStop();
const base = 'amazing3d-web/versions/' + i.app + '/';
const files = [];
const add = (p, data) => files.push({ path: p, data: Buffer.isBuffer(data) ? data : Buffer.from(data) });

for (const f of walk(path.join(APP, 'shell'))) add(base + 'shell/' + f, fs.readFileSync(path.join(APP, 'shell', f)));
for (const f of walk(path.join(APP, 'web')).filter((f) => !f.startsWith('test/') && !f.startsWith('launcher/')))
  add(base + 'web/' + f, fs.readFileSync(path.join(APP, 'web', f)));
for (const f of rulesFiles()) add(base + f.path, f.data);
add(base + 'keys/update.pub', pub);
add(base + 'keys/rules.pub', fs.readFileSync(arg('--rules-pubkey') || path.join(APP, 'keys', 'rules.pub')));
add(base + 'components.json', JSON.stringify(Object.assign(components(), { app: i.app }), null, 1) + '\n');
add(
  base + 'VERSION.json',
  JSON.stringify({ edition: 'web', version: i.app, rules: i.rules, three: i.three, node: '>=22' }, null, 1) + '\n',
);
const inVersion = files.filter((f) => f.path.startsWith(base));
add(
  base + 'SHA256SUMS',
  inVersion
    .map((f) => sha(f.data) + '  ' + f.path.slice(base.length))
    .sort((a, b) => (a.slice(66) < b.slice(66) ? -1 : 1))
    .join('\n') + '\n',
);
add('amazing3d-web/start.mjs', fs.readFileSync(path.join(APP, 'web', 'launcher', 'start.mjs')));
add('amazing3d-web/current.json', JSON.stringify({ version: i.app, previous: null }, null, 1) + '\n');

fs.mkdirSync(out, { recursive: true });
const file = path.join(out, 'amazing3d-web-' + i.app + '.tar.gz');
fs.writeFileSync(file, writeTarGz(files));
console.log('pack-web: ' + file + ' (' + files.length + ' files, app ' + i.app + ', rules ' + i.rules + ')');
