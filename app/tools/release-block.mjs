#!/usr/bin/env node
// app/tools/release-block.mjs - the README's Download section: a link to the newest release and what that release
// includes.
//
//   node app/tools/release-block.mjs --write    rewrites the block between <!-- app-release --> and <!-- /app-release
//                                               -->
//   node app/tools/release-block.mjs --check    exit 1 when the block is not what this tree would release
//
// The link is releases/latest: app releases are published as the repository's latest release and rules releases are
// not, so it always opens the newest installers. The block is written from the tree itself (app/version.json,
// SOURCE.json, amazing3d/source.json, app/components.pins.json), and the app's release workflow runs --check before it
// builds, so the README cannot describe a release other than the one it ships. The repository's publish tool keeps the
// block as it is.
// Flow: main() reads README.md, renders the block from the tree with render(), then writes it (--write) or compares it
// (--check) and exits 1 when they differ.
// Works with: lib.mjs (the versions and components), README.md, the app-check and app-release workflows (which run
// --check).
import fs from 'node:fs';
import path from 'node:path';
import { APP, ROOT, components, readJson } from './lib.mjs';

// The markers around the README's Download section, and the releases page its link opens.
const START = '<!-- app-release -->';
const END = '<!-- /app-release -->';
const REL = 'https://github.com/GoliathRulz/Amazing3D/releases';

// Returns the Download section for this tree: the latest release link and the table of what the release includes.
export function render() {
  const c = components();
  const v = c.app;
  const kept = (readJson(path.join(ROOT, 'amazing3d', 'source.json')).rules || {}).kept;
  const part = (n) => c.components.find((x) => x.name === n) || {};
  const rows = [
    ['App version', v + ' (`app-v' + v + '`)'],
    [
      'Desktop app',
      'Windows 10 and 11, 64-bit: `Amazing3D_' +
        v +
        '_x64-setup.exe` (installs for you alone, no administrator needed). Linux, 64-bit: `Amazing3D_' +
        v +
        '_amd64.AppImage` or `Amazing3D_' +
        v +
        '_amd64.deb`. Works with no internet.',
    ],
    [
      'Web edition',
      '`amazing3d-web-' +
        v +
        '.tar.gz`, to run on your own server with Node.js 22 or newer, behind HTTPS ([install guide](./app/web/INSTALL.md)).',
    ],
    [
      'Rules pack',
      c.rules +
        (kept ? ' (' + kept + ' rules)' : '') +
        ': the rules, art audit, studio, help and self-run loop in `amazing3d/`.',
    ],
    ['3D engine', 'three.js ' + part('three').version + ', as amazing3d.js'],
    [
      'Sound and effects',
      'Howler.js ' +
        part('howler').version +
        ', ZzFX ' +
        part('zzfx').version +
        ', three.quarks ' +
        part('three.quarks').version,
    ],
    ['Help chat', 'Avalon ' + part('avalon-kit').version + ' (no network, no key)'],
    [
      'Your models',
      "Models (top right) adds your own model to the library: its Original, PC and Phone versions as .glb files, each checked before it is kept. The studio's Bin puts a model aside and restores it for 30 days. The desktop app opens its project folder for you.",
    ],
    [
      'Updates',
      'The Update button at the top shows each newer app or rules pack, what it changes, and installs it only when you press Install now. Every update must be signed: the app with the Amazing3D app key, the rules with the rules key. A rules pack can be rolled back to the one before it; the web edition can also roll the app back.',
    ],
    [
      'Security',
      "A weekly scan, or Scan now, checks every open-source part against OSV.dev, and the web edition also checks its server's Node.js against nodejs.org. The Security button shows the result and the date. A known vulnerability makes the update that fixes it Required. To report a weakness: [SECURITY.md](./.github/SECURITY.md).",
    ],
  ];
  return [
    START,
    '## Download',
    '',
    '**[Download the latest Amazing3D app](' +
      REL +
      '/latest)**: the newest desktop installers and web edition are always on that page, each with its SHA-256 and its signature.',
    '',
    '### What the latest release includes',
    '',
    '| Part | In this release |',
    '|---|---|',
    ...rows.map(([a, b]) => '| ' + a + ' | ' + b + ' |'),
    '',
    'What changed in each app version: [`app/RELEASE-NOTES.md`](./app/RELEASE-NOTES.md). Building it yourself: [`app/README.md`](./app/README.md).',
    END,
  ].join('\n');
}

// Writes or checks the README's Download section, by the command line's --write or --check.
function main() {
  const file = path.join(ROOT, 'README.md');
  const text = fs.readFileSync(file, 'utf8');
  const a = text.indexOf(START);
  const b = text.indexOf(END);
  if (a < 0 || b < a) {
    console.error('release-block: README.md has no ' + START + ' ... ' + END + ' block');
    process.exit(1);
  }
  const now = text.slice(a, b + END.length);
  const want = render();
  if (process.argv.includes('--write')) {
    fs.writeFileSync(file, text.slice(0, a) + want + text.slice(b + END.length));
    console.log('release-block: README.md Download section written for app ' + components().app);
    return;
  }
  if (now !== want) {
    console.error(
      "release-block: README.md's Download section does not describe this tree's release: run node app/tools/release-block.mjs --write",
    );
    process.exit(1);
  }
  console.log('release-block: README.md describes app ' + components().app);
}

if (process.argv[1] && path.resolve(process.argv[1]) === path.join(APP, 'tools', 'release-block.mjs')) main();
