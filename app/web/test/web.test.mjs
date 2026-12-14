// app/web/test/web.test.mjs - the web edition end to end, offline: a package built by pack-web.mjs is installed into a
// temporary folder, started, set up, signed in, updated to a newer signed package, scanned and rolled back. GitHub,
// OSV.dev and nodejs.org are stood in for by a fake fetch; every signature is made with a test key made here.
// Run: node --test app/web/test/
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import crypto from 'node:crypto';
import fs from 'node:fs';
import http from 'node:http';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { makeKey } from './sign-helper.mjs';
import { readTarGz, writeTarGz } from '../lib/tar.mjs';
import { readPublicKey, verify } from '../lib/minisign.mjs';
import * as totp from '../lib/totp.mjs';

const APP = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const TMP = fs.mkdtempSync(path.join(os.tmpdir(), 'a3d-web-test-'));
test.after(() => fs.rmSync(TMP, { recursive: true, force: true }));
const appKey = makeKey();
const rulesKey = makeKey();
const otherKey = makeKey();
fs.writeFileSync(path.join(TMP, 'app.pub'), appKey.pubText);
fs.writeFileSync(path.join(TMP, 'rules.pub'), rulesKey.pubText);
const sha = (b) => crypto.createHash('sha256').update(b).digest('hex');

function pack(version) {
  const out = path.join(TMP, 'pkg-' + version);
  execFileSync(process.execPath, [path.join(APP, 'tools', 'pack-web.mjs'), '--out', out, '--pubkey', path.join(TMP, 'app.pub'), '--rules-pubkey', path.join(TMP, 'rules.pub'), '--as-version', version], { stdio: 'pipe' });
  return fs.readFileSync(path.join(out, 'amazing3d-web-' + version + '.tar.gz'));
}
function extract(gz, dest) {
  for (const f of readTarGz(gz)) { const p = path.join(dest, f.path); fs.mkdirSync(path.dirname(p), { recursive: true }); fs.writeFileSync(p, f.data); }
}
const notes = (v) => 'Amazing3D ' + v + '\n\nA test update.\n';

// ----- unit checks -----
test('minisign: the real signed SHA256SUMS of rules v1.0.1 passes with keys/rules.pub, and fails changed', () => {
  const fx = path.join(APP, 'web', 'test', 'fixtures');
  const data = fs.readFileSync(path.join(fx, 'v1.0.1-SHA256SUMS'));
  const sig = fs.readFileSync(path.join(fx, 'v1.0.1-SHA256SUMS.sig'), 'utf8');
  const pub = readPublicKey(fs.readFileSync(path.join(APP, 'keys', 'rules.pub'), 'utf8'));
  assert.equal(verify(data, sig, pub).ok, true);
  assert.equal(verify(Buffer.concat([data, Buffer.from('x')]), sig, pub).ok, false);
});

test('minisign: signatures made like tauri signer pass, others fail', () => {
  const k = makeKey(); const data = Buffer.from('hello');
  const pub = readPublicKey(k.pubTauri);
  assert.equal(verify(data, k.sign(data), pub).ok, true);
  assert.equal(verify(Buffer.from('hellO'), k.sign(data), pub).ok, false);
  assert.match(verify(data, otherKey.sign(data), pub).reason, /different key/);
  // a changed trusted comment is caught
  const sig = Buffer.from(k.sign(data), 'base64').toString().replace('file:x', 'file:y');
  assert.match(verify(data, Buffer.from(sig).toString('base64'), pub).reason, /trusted comment/);
});

test('tar: links, absolute paths, ".." and repeats are refused', () => {
  assert.throws(() => writeTarGz([{ path: '../x', data: Buffer.from('a') }]), /unsafe/);
  assert.throws(() => writeTarGz([{ path: '/etc/x', data: Buffer.from('a') }]), /unsafe/);
  const good = writeTarGz([{ path: 'a/b.txt', data: Buffer.from('hi') }]);
  assert.deepEqual(readTarGz(good).map((f) => f.path), ['a/b.txt']);
  // forge a symlink entry: change the type flag of a valid header and fix its checksum
  const raw = Buffer.from(require_gunzip(good));
  raw[156] = '2'.charCodeAt(0); raw.write('        ', 148); let s = 0; for (let i = 0; i < 512; i++) s += raw[i]; raw.write(s.toString(8).padStart(6, '0') + '\0 ', 148);
  assert.throws(() => readTarGz(require_gzip(raw)), /other than files/);
});
import zlib from 'node:zlib';
function require_gunzip(b) { return zlib.gunzipSync(b); }
function require_gzip(b) { return zlib.gzipSync(b); }

test('totp: RFC 6238 test vector (SHA-1, 59 s)', () => {
  // RFC 6238 appendix B: secret "12345678901234567890" -> base32 GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ, T=59 -> 94287082 (8 digits; 6 = 287082)
  assert.equal(totp.code('GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ', 59000), '287082');
});

// ----- end to end -----
test('install, set up, sign in, update, scan, rules pack, roll back', async () => {
  const install = path.join(TMP, 'install');
  extract(pack('0.1.0'), TMP);
  fs.renameSync(path.join(TMP, 'amazing3d-web'), install);
  const pkg011 = pack('0.1.1');

  // the stand-in internet
  const net = new Map();
  let feedVersion = '0.1.1'; let feedNotes = notes('0.1.1'); let pkgBytes = pkg011; let pkgSig = appKey.sign(pkg011);
  const rulesV = '1.1.0';
  const rulesTree = { 'README.md': Buffer.from('readme'), 'RELEASE-NOTES.md': Buffer.from('# notes\n\n## 1.1.0 (2026-12-14)\n\nFace checks.\n\n## 1.0.1 (2026-12-11)\n\nOld.\n') };
  for (const f of fs.readdirSync(path.join(install, 'versions', '0.1.0', 'amazing3d'), { recursive: true })) {
    const full = path.join(install, 'versions', '0.1.0', 'amazing3d', f);
    if (fs.statSync(full).isFile()) rulesTree['amazing3d/' + f.split(path.sep).join('/')] = fs.readFileSync(full);
  }
  rulesTree['amazing3d/studio/help.js'] = Buffer.from('/* rules pack v1.1.0 */');
  const rulesSums = Buffer.from(Object.keys(rulesTree).sort().map((p) => sha(rulesTree[p]) + '  ' + p).join('\n') + '\n');
  const rulesArchive = writeTarGz(Object.entries(rulesTree).map(([p, d]) => ({ path: 'Amazing3D-' + rulesV + '/' + p, data: d })));
  let osvVulns = [];
  const ok = (body, type = 'application/octet-stream') => new Response(body, { status: 200, headers: { 'content-type': type } });
  const fetchFake = async (url, init = {}) => {
    const u = String(url);
    if (u.endsWith('/releases/download/app-updater/web.json')) return ok(JSON.stringify({ version: feedVersion, notes: feedNotes, notes_sig: appKey.sign(Buffer.from(feedNotes)), size: pkgBytes.length }));
    if (u.endsWith('/app-v' + feedVersion + '/amazing3d-web-' + feedVersion + '.tar.gz')) return ok(pkgBytes);
    if (u.endsWith('/app-v' + feedVersion + '/amazing3d-web-' + feedVersion + '.tar.gz.sig')) return ok(pkgSig);
    if (u.startsWith('https://api.github.com/repos/GoliathRulz/Amazing3D/releases')) return ok(JSON.stringify([{ tag_name: 'app-v0.1.1' }, { tag_name: 'v' + rulesV }, { tag_name: 'v1.0.1' }, { tag_name: 'v2.0.0', draft: true }]));
    if (u.endsWith('/releases/download/v' + rulesV + '/SHA256SUMS')) return ok(rulesSums);
    if (u.endsWith('/releases/download/v' + rulesV + '/SHA256SUMS.sig')) return ok(rulesKey.sign(rulesSums));
    if (u === 'https://raw.githubusercontent.com/GoliathRulz/Amazing3D/v' + rulesV + '/RELEASE-NOTES.md') return ok(rulesTree['RELEASE-NOTES.md']);
    if (u === 'https://codeload.github.com/GoliathRulz/Amazing3D/tar.gz/refs/tags/v' + rulesV) return ok(rulesArchive);
    if (u === 'https://api.osv.dev/v1/querybatch') { const q = JSON.parse(init.body).queries; net.set('osvq', q); return ok(JSON.stringify({ results: q.map((x) => (x.package.purl.startsWith('pkg:npm/three@') ? { vulns: osvVulns } : {})) })); }
    if (u.startsWith('https://api.osv.dev/v1/vulns/')) return ok(JSON.stringify({ summary: 'Test issue in three', affected: [{ ranges: [{ events: [{ introduced: '0' }, { fixed: '0.187.0' }] }] }] }));
    if (u === 'https://nodejs.org/dist/index.json') { const [maj, min, pat] = process.versions.node.split('.').map(Number); return ok(JSON.stringify([{ version: 'v' + maj + '.' + min + '.' + (pat + 1), security: true, lts: 'Jod' }, { version: process.version, security: false }])); }
    return new Response('not found', { status: 404 });
  };

  const { createApp } = await import(path.join(install, 'versions', '0.1.0', 'web', 'server.mjs'));
  let printed = ''; let restarts = 0;
  const app = createApp({ install, env: { A3D_DATA: path.join(install, 'data') }, fetch: fetchFake, log: (m) => { printed += m; }, onRestart: () => { restarts++; } });
  const server = http.createServer((q, r) => app.handle(q, r));
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = 'http://127.0.0.1:' + server.address().port;
  let cookie = ''; let csrf = '';
  const call = async (method, p, body, extra = {}) => {
    const res = await fetch(base + p, { method, redirect: 'manual', headers: Object.assign({ cookie }, body ? { 'content-type': 'application/json' } : {}, csrf ? { 'x-a3d-csrf': csrf } : {}, extra), body: body ? JSON.stringify(body) : undefined });
    const sc = res.headers.get('set-cookie'); if (sc) cookie = sc.split(';')[0];
    const text = await res.text(); let j = null; try { j = JSON.parse(text); } catch (e) { /* not JSON */ }
    return { status: res.status, json: j, text, headers: res.headers };
  };
  try {
    // a fresh install sends everyone to setup, and the setup code is on the console only
    assert.equal((await call('GET', '/')).headers.get('location'), '/app/pages/setup.html');
    const code = /setup code: ([A-Z0-9]{12})/.exec(printed)[1];
    assert.equal((await call('POST', '/app/api/setup', { code: 'WRONGWRONGXX', user: 'owner', password: 'a long password 1' })).status, 403);
    assert.equal((await call('POST', '/app/api/setup', { code, user: 'owner', password: 'short' })).status, 400);
    assert.equal((await call('POST', '/app/api/setup', { code, user: 'owner', password: 'a long password 1' })).status, 200);
    assert.equal((await call('POST', '/app/api/setup', { code, user: 'again', password: 'a long password 2' })).status, 409);
    let st = (await call('GET', '/app/api/state')).json;
    csrf = st.csrf;
    assert.equal(st.version, '0.1.0');

    // the studio and the shell, with their policies
    const studio = await call('GET', '/amazing3d/');
    assert.equal(studio.status, 200); assert.match(studio.headers.get('content-security-policy'), /frame-ancestors 'self'/);
    assert.equal((await call('GET', '/')).status, 200);
    assert.equal((await call('GET', '/amazing3d/library.json')).json.items.length, 0);
    assert.equal((await call('GET', '/amazing3d/../keys/update.pub')).status, 404);
    assert.equal((await call('GET', '/assets/models/a/../../x.glb')).status, 404);

    // POSTs need the CSRF token and this site's origin
    const saved = csrf; csrf = '';
    assert.equal((await call('POST', '/app/api/updates/check', {})).status, 403);
    csrf = saved;
    assert.equal((await call('POST', '/app/api/updates/check', {}, { origin: 'https://evil.example' })).status, 403);

    // check: the newer app with its signed notes, the newer rules pack with notes proven by the signed SHA256SUMS
    st = (await call('POST', '/app/api/updates/check', {})).json;
    const appItem = st.updates.items.find((i) => i.id === 'app');
    const rulesItem = st.updates.items.find((i) => i.id === 'rules');
    assert.equal(appItem.newer, true); assert.equal(appItem.latest, '0.1.1'); assert.match(appItem.notes, /^Amazing3D 0\.1\.1\n/);
    assert.equal(rulesItem.newer, true); assert.equal(rulesItem.latest, '1.1.0'); assert.match(rulesItem.notes, /Face checks/);

    // notes for another version, or not signed, are refused
    feedNotes = notes('0.1.0');
    st = (await call('POST', '/app/api/updates/check', {})).json;
    assert.match(st.updates.items.find((i) => i.id === 'app').error, /do not name version/);
    feedNotes = notes('0.1.1');

    // a downgrade is never offered
    feedVersion = '0.0.9';
    st = (await call('POST', '/app/api/updates/check', {})).json;
    assert.equal(st.updates.items.find((i) => i.id === 'app').newer, false);
    feedVersion = '0.1.1';

    // Later keeps it quiet for that version
    await call('POST', '/app/api/updates/check', {});
    st = (await call('POST', '/app/api/updates/later', { id: 'app', version: '0.1.1' })).json;
    st = (await call('POST', '/app/api/updates/check', {})).json;
    assert.equal(st.updates.items.find((i) => i.id === 'app').deferred, true);

    // the weekly scan: a known issue in three.js (inside the rules pack) makes the rules update required
    osvVulns = [{ id: 'GHSA-test-0001' }];
    st = (await call('POST', '/app/api/security/scan', {})).json;
    assert.equal(st.scan.status, 'at-risk');
    assert.ok(st.scan.findings.some((f) => f.component === 'three' && f.in === 'rules' && f.fixed === '0.187.0'));
    assert.ok(st.scan.findings.some((f) => f.component === 'Node.js' && f.in === 'host'));
    assert.equal(st.updates.items.find((i) => i.id === 'rules').required, true);
    assert.ok(net.get('osvq').every((q) => /^pkg:(npm|cargo)\//.test(q.package.purl)), 'only package names and versions leave the server');

    // installing needs the password again; a wrong one is refused and logged
    assert.equal((await call('POST', '/app/api/updates/install', { id: 'rules', version: '1.1.0', password: 'nope' })).status, 403);
    const r1 = await call('POST', '/app/api/updates/install', { id: 'rules', version: '1.1.0', password: 'a long password 1' });
    assert.equal(r1.status, 200, r1.text);
    assert.match((await call('GET', '/amazing3d/studio/help.js')).text, /v1\.1\.0/, 'the studio now reads the new rules pack');

    // a package signed by another key installs nothing
    pkgSig = otherKey.sign(pkg011);
    const bad = await call('POST', '/app/api/updates/install', { id: 'app', version: '0.1.1', password: 'a long password 1' });
    assert.equal(bad.status, 500); assert.match(bad.json.error, /not signed by the update key/);
    assert.equal(fs.existsSync(path.join(install, 'versions', '0.1.1')), false);

    // a signed package of an older version passed off as the new one is refused
    pkgBytes = pack('0.1.0'); pkgSig = appKey.sign(pkgBytes);
    const swapped = await call('POST', '/app/api/updates/install', { id: 'app', version: '0.1.1', password: 'a long password 1' });
    assert.match(swapped.json.error, /does not hold version 0\.1\.1/);

    // the real one installs beside the old version and asks for a restart
    pkgBytes = pkg011; pkgSig = appKey.sign(pkg011);
    const good = await call('POST', '/app/api/updates/install', { id: 'app', version: '0.1.1', password: 'a long password 1' });
    assert.equal(good.status, 200, good.text); assert.equal(restarts, 1);
    const cur = JSON.parse(fs.readFileSync(path.join(install, 'current.json'), 'utf8'));
    assert.deepEqual([cur.version, cur.previous], ['0.1.1', '0.1.0']);
    assert.ok(fs.existsSync(path.join(install, 'versions', '0.1.0', 'web', 'server.mjs')), 'the old version is kept for a roll back');

    // five wrong passwords lock the address out
    for (let i = 0; i < 5; i++) await call('POST', '/app/api/login', { user: 'owner', password: 'wrong' });
    assert.equal((await call('POST', '/app/api/login', { user: 'owner', password: 'a long password 1' })).status, 429);

    const audit = fs.readFileSync(path.join(install, 'data', 'audit.jsonl'), 'utf8');
    for (const e of ['setup', 'security-scan', 'rules-installed', 'update-installed', 'confirm-refused']) assert.match(audit, new RegExp('"event":"' + e + '"'));
  } finally { server.close(); }

  // the updated version starts and can roll back to the kept one
  const { createApp: createApp2 } = await import(path.join(install, 'versions', '0.1.1', 'web', 'server.mjs'));
  const app2 = createApp2({ install, env: { A3D_DATA: path.join(install, 'data') }, fetch: fetchFake, log: () => {}, onRestart: () => { restarts++; } });
  assert.equal(app2.updates.info.version, '0.1.1');
  assert.equal(app2.updates.rollbackTarget(), '0.1.0');
  app2.updates.rollback();
  assert.equal(JSON.parse(fs.readFileSync(path.join(install, 'current.json'), 'utf8')).version, '0.1.0');
});

test('a public address without https is refused', async () => {
  const { createApp } = await import('../server.mjs');
  assert.throws(() => createApp({ env: { A3D_PUBLIC_URL: 'http://example.com', A3D_DATA: path.join(TMP, 'd2') }, log: () => {} }), /https/);
});
