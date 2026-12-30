#!/usr/bin/env node
// app/tools/stage-desktop.mjs - gathers what the desktop app carries into app/desktop/bundle/ and writes
// src-tauri/tauri.stage.json (the version and the updater's public key), both git-ignored, before
// `tauri build --config src-tauri/tauri.stage.json`.
//
//   node app/tools/stage-desktop.mjs            a release: stops when app/keys/update.pub holds no key
//   node app/tools/stage-desktop.mjs --dev      a local build: with no key, a throwaway one is made, so updates are
//                                               refused (nothing can be signed for it), which is the safe failure
//
// bundle/: shell/ (the bar), amazing3d/, checks/ and kit/ (each file checked against the tree's SHA256SUMS),
// model-tools/ (the checks, Rig it, Make the model and the hash-pinned package locks), keys/, LICENSE and NOTICE
// (the credits a downloaded CC-BY hairstyle needs shown), VERSION.json and components.json (the rules pack's parts
// plus every crates.io crate in Cargo.lock, for the security scan).
// Flow: read the versions, copy the bar, the checked rules files and the keys into bundle/, write VERSION.json and
// components.json, then write tauri.stage.json.
// Works with: lib.mjs, desktop/src-tauri/tauri.conf.json (the config the stage file extends), the app-check and
// app-release workflows.
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { APP, cargoCrates, components, info, rulesFiles, walk } from './lib.mjs';

const dev = process.argv.includes('--dev');
// The desktop app's folder and the bundle/ folder this tool fills.
const DESK = path.join(APP, 'desktop');
const OUT = path.join(DESK, 'bundle');
const i = info();

let pub = fs.readFileSync(path.join(APP, 'keys', 'update.pub'), 'utf8');
if (!pub.startsWith('untrusted comment:')) {
  if (!dev) {
    console.error(
      'stage-desktop: app/keys/update.pub holds no public key yet (app/keys/README.md): no release is built without it',
    );
    process.exit(1);
  }
  const { publicKey } = crypto.generateKeyPairSync('ed25519');
  const id = crypto.randomBytes(8);
  pub =
    'untrusted comment: minisign public key: ' +
    Buffer.from(id).reverse().toString('hex').toUpperCase() +
    ' (throwaway, dev build)\n' +
    Buffer.concat([Buffer.from('Ed'), id, publicKey.export({ format: 'der', type: 'spki' }).subarray(12)]).toString(
      'base64',
    ) +
    '\n';
  console.warn('stage-desktop: dev build with a throwaway update key: this build can never install an update');
}

fs.rmSync(OUT, { recursive: true, force: true });
const put = (p, data) => {
  const f = path.join(OUT, p);
  fs.mkdirSync(path.dirname(f), { recursive: true });
  fs.writeFileSync(f, data);
};
for (const f of walk(path.join(APP, 'shell'))) put('shell/' + f, fs.readFileSync(path.join(APP, 'shell', f)));
for (const f of rulesFiles(['kit'])) put(f.path, f.data);
for (const f of walk(path.join(APP, 'model-tools')))
  put('model-tools/' + f, fs.readFileSync(path.join(APP, 'model-tools', f)));
for (const f of ['LICENSE', 'NOTICE']) put(f, fs.readFileSync(path.join(APP, '..', f)));
put('keys/update.pub', pub);
put('keys/rules.pub', fs.readFileSync(path.join(APP, 'keys', 'rules.pub')));
put(
  'VERSION.json',
  JSON.stringify({ edition: 'desktop', version: i.app, rules: i.rules, three: i.three }, null, 1) + '\n',
);
put(
  'components.json',
  JSON.stringify(components(cargoCrates(path.join(DESK, 'src-tauri', 'Cargo.lock'))), null, 1) + '\n',
);

// merged over tauri.conf.json by --config: the version, and the updater key (Tauri wants the .pub file's text
// base64-wrapped, inline)
const stage = { version: i.app, plugins: { updater: { pubkey: Buffer.from(pub).toString('base64') } } };
fs.writeFileSync(path.join(DESK, 'src-tauri', 'tauri.stage.json'), JSON.stringify(stage, null, 2) + '\n');
console.log('stage-desktop: bundle/ for app ' + i.app + ' (rules ' + i.rules + ')' + (dev ? ', dev' : ''));
