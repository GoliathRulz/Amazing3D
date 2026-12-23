// app/tools/lib.mjs - shared by the app's build tools: the repository's file list checked against SHA256SUMS, the
// component list a release carries, and the release notes section of a version.
// Flow: the build tools import these: info() reads the versions, rulesFiles() the checked amazing3d/ files,
// components() and cargoCrates() the parts a release carries, notesFor() and signedNotesText() a version's notes.
// Works with: pack-web.mjs, stage-desktop.mjs, scan.mjs, release-block.mjs.
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

// The app folder and the repository root, and the small helpers every tool uses (a SHA-256 and a JSON read).
export const APP = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
export const ROOT = path.resolve(APP, '..');
export const sha = (b) => crypto.createHash('sha256').update(b).digest('hex');
export const readJson = (p) => JSON.parse(fs.readFileSync(p, 'utf8'));

// Lists every file under dir as sorted paths relative to base, refusing a symbolic link anywhere in a release.
export function walk(dir, base = dir) {
  const out = [];
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, e.name);
    if (e.isSymbolicLink()) throw new Error('links are not allowed in a release: ' + p);
    if (e.isDirectory()) out.push(...walk(p, base));
    else out.push(path.relative(base, p).split(path.sep).join('/'));
  }
  return out.sort();
}

/**
 * The released files of this tree the app carries, each checked against the tree's SHA256SUMS: [{ path, data }]. The
 * studio (amazing3d/) and the model checks (checks/), plus any folder named in more (the desktop app adds kit/).
 */
export function rulesFiles(more = []) {
  const dirs = ['amazing3d', 'checks', ...more];
  const sums = new Map(
    fs
      .readFileSync(path.join(ROOT, 'SHA256SUMS'), 'utf8')
      .trim()
      .split('\n')
      .map((l) => {
        const m = /^([0-9a-f]{64}) {2}(.+)$/.exec(l);
        return [m[2], m[1]];
      }),
  );
  const files = dirs.flatMap((dir) =>
    walk(path.join(ROOT, dir)).map((f) => ({ path: dir + '/' + f, data: fs.readFileSync(path.join(ROOT, dir, f)) })),
  );
  for (const f of files)
    if (sums.get(f.path) !== sha(f.data))
      throw new Error(f.path + ' does not match SHA256SUMS: the rules in this tree are not the released ones');
  const listed = [...sums.keys()].filter((p) => dirs.some((dir) => p.startsWith(dir + '/')));
  if (listed.length !== files.length) throw new Error(dirs.join('/, ') + '/ and SHA256SUMS list different files');
  return files;
}

// Returns the app, rules, three.js and Avalon versions this tree carries, checking that each is named.
export function info() {
  const app = readJson(path.join(APP, 'version.json')).version;
  const rules = readJson(path.join(ROOT, 'SOURCE.json')).version;
  const src = readJson(path.join(ROOT, 'amazing3d', 'source.json'));
  const three = (/^three (\d+\.\d+\.\d+)$/.exec(String(src.engine && src.engine.upstream)) || [])[1];
  if (!/^\d+\.\d+\.\d+$/.test(app)) throw new Error('app/version.json has no X.Y.Z version');
  if (!three) throw new Error('amazing3d/source.json names no three.js version');
  const avalon = readJson(path.join(ROOT, 'amazing3d', 'help', 'VERSION.json')).version;
  return { app, rules, three, avalon };
}

/** The components a release carries, for the security scan. extra: rows to add (the desktop's crates). */
export function components(extra = []) {
  const i = info();
  const pins = readJson(path.join(APP, 'components.pins.json')).components.map((c) =>
    c.name === 'avalon-kit' ? Object.assign({}, c, { version: i.avalon }) : c,
  );
  return {
    app: i.app,
    rules: i.rules,
    components: [
      {
        name: 'three',
        version: i.three,
        purl: 'pkg:npm/three@' + i.three,
        in: 'rules',
        what: 'the 3D engine (engine/amazing3d.min.js)',
      },
      ...pins,
      ...extra,
    ],
  };
}

/** Rust crates from a Cargo.lock that come from crates.io: rows for components(). */
export function cargoCrates(lockFile) {
  const text = fs.readFileSync(lockFile, 'utf8');
  const out = [];
  for (const block of text.split('[[package]]').slice(1)) {
    const name = (/\nname = "([^"]+)"/.exec(block) || [])[1];
    const version = (/\nversion = "([^"]+)"/.exec(block) || [])[1];
    const source = (/\nsource = "([^"]+)"/.exec(block) || [])[1] || '';
    if (name && version && source.startsWith('registry+https://github.com/rust-lang/crates.io-index'))
      out.push({
        name,
        version,
        purl: 'pkg:cargo/' + name + '@' + version,
        in: 'app',
        what: 'Rust crate in the desktop app',
      });
  }
  return out;
}

/** The "## X.Y.Z (date)" section of app/RELEASE-NOTES.md, without its heading. Throws when missing. */
export function notesFor(version) {
  const text = fs.readFileSync(path.join(APP, 'RELEASE-NOTES.md'), 'utf8');
  const parts = text.split(/\n(?=## )/);
  const part = parts.find((p) => p.startsWith('## ' + version + ' ('));
  if (!part) throw new Error('app/RELEASE-NOTES.md has no "## ' + version + ' (date)" section');
  return part.replace(/^## [^\n]*\n/, '').trim();
}

/** The exact text the update window shows and the release signs: it names its version first. */
export function signedNotesText(version) {
  return 'Amazing3D ' + version + '\n\n' + notesFor(version) + '\n';
}

// Returns the app's update public key, or stops a release build when app/keys/update.pub holds none yet.
export function publicKeyOrStop() {
  const t = fs.readFileSync(path.join(APP, 'keys', 'update.pub'), 'utf8');
  if (!t.startsWith('untrusted comment:'))
    throw new Error('app/keys/update.pub holds no public key yet (app/keys/README.md): no release is built without it');
  return t;
}
