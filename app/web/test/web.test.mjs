// app/web/test/web.test.mjs - the web edition end to end, offline: a package built by pack-web.mjs is installed into a
// temporary folder, started, set up, signed in, updated to a newer signed package, scanned and rolled back. GitHub,
// OSV.dev and nodejs.org are stood in for by a fake fetch; every signature is made with a test key made here.
// Run: node --test app/web/test/
// Flow: each test builds on the last: pack, install, set up, sign in, update, scan, roll back, with the server's fetch
// pointed at a stand-in.
// Works with: pack-web.mjs, server.mjs, lib/tar.mjs, lib/minisign.mjs, lib/totp.mjs, sign-helper.mjs, and
// shell-make.mjs (the tests of Make it all) and ground.test.mjs (the background clearer), run with these.
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import crypto from 'node:crypto';
import fs from 'node:fs';
import http from 'node:http';
import net from 'node:net';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { makeKey } from './sign-helper.mjs';
import { readTarGz, writeTarGz } from '../lib/tar.mjs';
import { readPublicKey, verify } from '../lib/minisign.mjs';
import * as totp from '../lib/totp.mjs';
import { studioFile } from '../lib/studio.mjs';
import './ground.test.mjs';
import './shell-make.mjs';

// The app folder, a temporary folder removed after the run, and the test keys.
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
  execFileSync(
    process.execPath,
    [
      path.join(APP, 'tools', 'pack-web.mjs'),
      '--out',
      out,
      '--pubkey',
      path.join(TMP, 'app.pub'),
      '--rules-pubkey',
      path.join(TMP, 'rules.pub'),
      '--as-version',
      version,
    ],
    { stdio: 'pipe' },
  );
  return fs.readFileSync(path.join(out, 'amazing3d-web-' + version + '.tar.gz'));
}
function extract(gz, dest) {
  for (const f of readTarGz(gz)) {
    const p = path.join(dest, f.path);
    fs.mkdirSync(path.dirname(p), { recursive: true });
    fs.writeFileSync(p, f.data);
  }
}
// Every address the rules pack's studio loads: from its page, through each script's imports. The two catalogues
// (.json) are left out: the app answers them itself.
function studioLoads(root) {
  const seen = new Set();
  const todo = ['/amazing3d/'];
  while (todo.length) {
    const at = todo.pop();
    if (seen.has(at) || at.endsWith('.json')) continue;
    seen.add(at);
    const file = studioFile(path.join(root, 'amazing3d'), at);
    if (!file || !fs.existsSync(file) || at.endsWith('.min.js')) continue;
    const loads = /(?:from |import )'([^']+)'|(?:src|href)="([^"]+)"/g;
    for (const m of fs.readFileSync(file, 'utf8').matchAll(loads)) {
      const to = m[1] || m[2];
      if (/^(\/amazing3d\/|\.\.?\/)/.test(to)) todo.push(new URL(to, 'http://a' + at).pathname);
    }
  }
  return [...seen];
}
const notes = (v) => 'Amazing3D ' + v + '\n\nA test update.\n';

// ----- unit checks -----
test("studio: every file the rules pack's studio loads is one the app serves", () => {
  const files = studioLoads(path.dirname(APP));
  assert.ok(files.includes('/amazing3d/engine/amazing3d.min.js'), "the walk reads the studio's imports");
  for (const f of files) {
    const on = studioFile(path.join(APP, '..', 'amazing3d'), f);
    assert.ok(on && fs.existsSync(on), f + ' must be served');
  }
});

test('minisign: the real signed SHA256SUMS of rules v1.0.1 passes with keys/rules.pub, and fails changed', () => {
  const fx = path.join(APP, 'web', 'test', 'fixtures');
  const data = fs.readFileSync(path.join(fx, 'v1.0.1-SHA256SUMS'));
  const sig = fs.readFileSync(path.join(fx, 'v1.0.1-SHA256SUMS.sig'), 'utf8');
  const pub = readPublicKey(fs.readFileSync(path.join(APP, 'keys', 'rules.pub'), 'utf8'));
  assert.equal(verify(data, sig, pub).ok, true);
  assert.equal(verify(Buffer.concat([data, Buffer.from('x')]), sig, pub).ok, false);
});

test('minisign: signatures made like tauri signer pass, others fail', () => {
  const k = makeKey();
  const data = Buffer.from('hello');
  const pub = readPublicKey(k.pubTauri);
  assert.equal(verify(data, k.sign(data), pub).ok, true);
  assert.equal(verify(Buffer.from('hellO'), k.sign(data), pub).ok, false);
  assert.match(verify(data, otherKey.sign(data), pub).reason, /different key/);
  // a changed trusted comment is caught
  const sig = Buffer.from(k.sign(data), 'base64').toString().replace('file:x', 'file:y');
  assert.match(verify(data, Buffer.from(sig).toString('base64'), pub).reason, /trusted comment/);
});

test('scan: only an advisory whose every part says "unmaintained" is a notice; all else is a finding', async () => {
  const { noticeKind } = await import('../lib/updates.mjs');
  // RUSTSEC-2026-0370 (zvariant) as OSV.dev serves it, cut to the parts read here
  const real = {
    id: 'RUSTSEC-2026-0370',
    severity: [],
    affected: [
      {
        package: { ecosystem: 'crates.io', name: 'zvariant' },
        database_specific: { categories: [], cvss: null, informational: 'unmaintained' },
        ranges: [{ type: 'SEMVER', events: [{ introduced: '0.0.0-0' }] }],
      },
    ],
  };
  assert.equal(noticeKind(real), 'unmaintained');
  assert.equal(noticeKind({ ...real, severity: [{ type: 'CVSS_V3', score: 'x' }] }), '', 'a scored one is a finding');
  assert.equal(
    noticeKind({ affected: [{ database_specific: { informational: 'unsound' } }] }),
    '',
    'unsound is a finding',
  );
  assert.equal(noticeKind({ affected: [real.affected[0], { database_specific: {} }] }), '', 'every part must say so');
  assert.equal(noticeKind({ affected: [] }), '');
  assert.equal(noticeKind(null), '', 'a record that could not be read is a finding');
});

test('tar: links, absolute paths, ".." and repeats are refused', () => {
  assert.throws(() => writeTarGz([{ path: '../x', data: Buffer.from('a') }]), /unsafe/);
  assert.throws(() => writeTarGz([{ path: '/etc/x', data: Buffer.from('a') }]), /unsafe/);
  const good = writeTarGz([{ path: 'a/b.txt', data: Buffer.from('hi') }]);
  assert.deepEqual(
    readTarGz(good).map((f) => f.path),
    ['a/b.txt'],
  );
  // forge a symlink entry: change the type flag of a valid header and fix its checksum
  const raw = Buffer.from(require_gunzip(good));
  raw[156] = '2'.charCodeAt(0);
  raw.write('        ', 148);
  let s = 0;
  for (let i = 0; i < 512; i++) s += raw[i];
  raw.write(s.toString(8).padStart(6, '0') + '\0 ', 148);
  assert.throws(() => readTarGz(require_gzip(raw)), /other than files/);
});
import zlib from 'node:zlib';
function require_gunzip(b) {
  return zlib.gunzipSync(b);
}
function require_gzip(b) {
  return zlib.gzipSync(b);
}

test('totp: RFC 6238 test vector (SHA-1, 59 s)', () => {
  // RFC 6238 appendix B: secret "12345678901234567890" -> base32 GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ, T=59 -> 94287082 (8
  // digits; 6 = 287082)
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
  let feedVersion = '0.1.1';
  let feedNotes = notes('0.1.1');
  let pkgBytes = pkg011;
  let pkgSig = appKey.sign(pkg011);
  // the next rules version after the one this tree carries (the test must not go stale when the pack moves on)
  const bundled = JSON.parse(fs.readFileSync(path.join(APP, '..', 'SOURCE.json'), 'utf8'))
    .version.split('.')
    .map(Number);
  const rulesV = bundled[0] + '.' + (bundled[1] + 1) + '.0';
  const rulesTree = {
    'README.md': Buffer.from('readme'),
    'RELEASE-NOTES.md': Buffer.from(
      '# notes\n\n## ' + rulesV + ' (2026-12-14)\n\nFace checks.\n\n## 1.0.1 (2026-12-11)\n\nOld.\n',
    ),
  };
  for (const f of fs.readdirSync(path.join(install, 'versions', '0.1.0', 'amazing3d'), { recursive: true })) {
    const full = path.join(install, 'versions', '0.1.0', 'amazing3d', f);
    if (fs.statSync(full).isFile()) rulesTree['amazing3d/' + f.split(path.sep).join('/')] = fs.readFileSync(full);
  }
  rulesTree['amazing3d/studio/help.js'] = Buffer.from('/* rules pack v' + rulesV + ' */');
  const rulesSums = Buffer.from(
    Object.keys(rulesTree)
      .sort()
      .map((p) => sha(rulesTree[p]) + '  ' + p)
      .join('\n') + '\n',
  );
  const rulesArchive = writeTarGz(
    Object.entries(rulesTree).map(([p, d]) => ({ path: 'Amazing3D-' + rulesV + '/' + p, data: d })),
  );
  let osvVulns = [];
  const ok = (body, type = 'application/octet-stream') =>
    new Response(body, { status: 200, headers: { 'content-type': type } });
  const fetchFake = async (url, init = {}) => {
    const u = String(url);
    if (u.endsWith('/releases/download/app-updater/web.json'))
      return ok(
        JSON.stringify({
          version: feedVersion,
          notes: feedNotes,
          notes_sig: appKey.sign(Buffer.from(feedNotes)),
          size: pkgBytes.length,
        }),
      );
    if (u.endsWith('/app-v' + feedVersion + '/amazing3d-web-' + feedVersion + '.tar.gz')) return ok(pkgBytes);
    if (u.endsWith('/app-v' + feedVersion + '/amazing3d-web-' + feedVersion + '.tar.gz.sig')) return ok(pkgSig);
    if (u.startsWith('https://api.github.com/repos/GoliathRulz/Amazing3D/releases'))
      return ok(
        JSON.stringify([
          { tag_name: 'app-v0.1.1' },
          { tag_name: 'v' + rulesV },
          { tag_name: 'v1.0.1' },
          { tag_name: 'v2.0.0', draft: true },
        ]),
      );
    if (u.endsWith('/releases/download/v' + rulesV + '/SHA256SUMS')) return ok(rulesSums);
    if (u.endsWith('/releases/download/v' + rulesV + '/SHA256SUMS.sig')) return ok(rulesKey.sign(rulesSums));
    if (u === 'https://raw.githubusercontent.com/GoliathRulz/Amazing3D/v' + rulesV + '/RELEASE-NOTES.md')
      return ok(rulesTree['RELEASE-NOTES.md']);
    if (u === 'https://codeload.github.com/GoliathRulz/Amazing3D/tar.gz/refs/tags/v' + rulesV) return ok(rulesArchive);
    if (u === 'https://api.osv.dev/v1/querybatch') {
      const q = JSON.parse(init.body).queries;
      net.set('osvq', q);
      return ok(
        JSON.stringify({
          results: q.map((x) => (x.package.purl.startsWith('pkg:npm/three@') ? { vulns: osvVulns } : {})),
        }),
      );
    }
    if (u === 'https://api.osv.dev/v1/vulns/RUSTSEC-test-0002')
      return ok(
        JSON.stringify({
          summary: 'three is unmaintained',
          severity: [],
          affected: [
            { database_specific: { informational: 'unmaintained' }, ranges: [{ events: [{ introduced: '0.0.0-0' }] }] },
          ],
        }),
      );
    if (u.startsWith('https://api.osv.dev/v1/vulns/'))
      return ok(
        JSON.stringify({
          summary: 'Test issue in three',
          affected: [{ ranges: [{ events: [{ introduced: '0' }, { fixed: '0.187.0' }] }] }],
        }),
      );
    if (u === 'https://nodejs.org/dist/index.json') {
      const [maj, min, pat] = process.versions.node.split('.').map(Number);
      return ok(
        JSON.stringify([
          { version: 'v' + maj + '.' + min + '.' + (pat + 1), security: true, lts: 'Jod' },
          { version: process.version, security: false },
        ]),
      );
    }
    return new Response('not found', { status: 404 });
  };

  const { createApp } = await import(path.join(install, 'versions', '0.1.0', 'web', 'server.mjs'));
  let printed = '';
  let restarts = 0;
  const app = createApp({
    install,
    env: { A3D_DATA: path.join(install, 'data') },
    fetch: fetchFake,
    log: (m) => {
      printed += m;
    },
    onRestart: () => {
      restarts++;
    },
  });
  const server = http.createServer((q, r) => app.handle(q, r));
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = 'http://127.0.0.1:' + server.address().port;
  let cookie = '';
  let csrf = '';
  const call = async (method, p, body, extra = {}) => {
    const res = await fetch(base + p, {
      method,
      redirect: 'manual',
      headers: Object.assign(
        { cookie },
        body ? { 'content-type': 'application/json' } : {},
        csrf ? { 'x-a3d-csrf': csrf } : {},
        extra,
      ),
      body: body ? JSON.stringify(body) : undefined,
    });
    const sc = res.headers.get('set-cookie');
    if (sc) cookie = sc.split(';')[0];
    const text = await res.text();
    let j = null;
    try {
      j = JSON.parse(text);
    } catch {
      /* not JSON */
    }
    return { status: res.status, json: j, text, headers: res.headers };
  };
  try {
    // a fresh install sends everyone to setup, and the setup code is on the console only
    assert.equal((await call('GET', '/')).headers.get('location'), '/app/pages/setup.html');
    const code = /setup code: ([A-Z0-9]{12})/.exec(printed)[1];
    assert.equal(
      (await call('POST', '/app/api/setup', { code: 'WRONGWRONGXX', user: 'owner', password: 'a long password 1' }))
        .status,
      403,
    );
    assert.equal((await call('POST', '/app/api/setup', { code, user: 'owner', password: 'short' })).status, 400);
    assert.equal(
      (await call('POST', '/app/api/setup', { code, user: 'owner', password: 'a long password 1' })).status,
      200,
    );
    assert.equal(
      (await call('POST', '/app/api/setup', { code, user: 'again', password: 'a long password 2' })).status,
      409,
    );
    let st = (await call('GET', '/app/api/state')).json;
    csrf = st.csrf;
    assert.equal(st.version, '0.1.0');

    // the studio and the shell, with their policies
    const studio = await call('GET', '/amazing3d/');
    assert.equal(studio.status, 200);
    assert.match(studio.headers.get('content-security-policy'), /frame-ancestors 'self'/);
    assert.equal((await call('GET', '/')).status, 200);
    assert.equal((await call('GET', '/amazing3d/library.json')).json.items.length, 0);
    assert.equal((await call('GET', '/amazing3d/../keys/update.pub')).status, 404);
    assert.equal((await call('GET', '/assets/models/a/../../x.glb')).status, 404);

    // POSTs need the CSRF token and this site's origin
    const saved = csrf;
    csrf = '';
    assert.equal((await call('POST', '/app/api/updates/check', {})).status, 403);
    csrf = saved;
    assert.equal((await call('POST', '/app/api/updates/check', {}, { origin: 'https://evil.example' })).status, 403);

    // check: the newer app with its signed notes, the newer rules pack with notes proven by the signed SHA256SUMS
    st = (await call('POST', '/app/api/updates/check', {})).json;
    const appItem = st.updates.items.find((i) => i.id === 'app');
    const rulesItem = st.updates.items.find((i) => i.id === 'rules');
    assert.equal(appItem.newer, true);
    assert.equal(appItem.latest, '0.1.1');
    assert.match(appItem.notes, /^Amazing3D 0\.1\.1\n/);
    assert.equal(rulesItem.newer, true);
    assert.equal(rulesItem.latest, rulesV);
    assert.match(rulesItem.notes, /Face checks/);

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
    osvVulns = [{ id: 'GHSA-test-0001' }, { id: 'RUSTSEC-test-0002' }];
    st = (await call('POST', '/app/api/security/scan', {})).json;
    assert.equal(st.scan.status, 'at-risk');
    // an "unmaintained" advisory is a notice, not a vulnerability: it never makes an update required
    assert.deepEqual(
      st.scan.notices.map((n) => [n.id, n.kind]),
      [['RUSTSEC-test-0002', 'unmaintained']],
    );
    assert.ok(!st.scan.findings.some((f) => f.id === 'RUSTSEC-test-0002'));
    assert.ok(st.scan.findings.some((f) => f.component === 'three' && f.in === 'rules' && f.fixed === '0.187.0'));
    assert.ok(st.scan.findings.some((f) => f.component === 'Node.js' && f.in === 'host'));
    assert.equal(st.updates.items.find((i) => i.id === 'rules').required, true);
    assert.ok(
      net.get('osvq').every((q) => /^pkg:(npm|cargo)\//.test(q.package.purl)),
      'only package names and versions leave the server',
    );

    // installing needs the password again; a wrong one is refused and logged
    assert.equal(
      (await call('POST', '/app/api/updates/install', { id: 'rules', version: rulesV, password: 'nope' })).status,
      403,
    );
    const r1 = await call('POST', '/app/api/updates/install', {
      id: 'rules',
      version: rulesV,
      password: 'a long password 1',
    });
    assert.equal(r1.status, 200, r1.text);
    assert.match(
      (await call('GET', '/amazing3d/studio/help.js')).text,
      new RegExp('v' + rulesV.replace(/\./g, '\\.')),
      'the studio now reads the new rules pack',
    );

    // the rules pack can go back to the one before, with the password; the newer one is offered again
    const bundledV = bundled.join('.');
    st = (await call('GET', '/app/api/state')).json;
    assert.equal(st.rules, rulesV);
    assert.equal(st.rulesRollback, bundledV);
    assert.equal((await call('POST', '/app/api/rules/rollback', { password: 'nope' })).status, 403);
    const back = await call('POST', '/app/api/rules/rollback', { password: 'a long password 1' });
    assert.equal(back.status, 200, back.text);
    assert.equal(back.json.rules, bundledV);
    assert.equal(back.json.rulesRollback, rulesV);
    assert.doesNotMatch(
      (await call('GET', '/amazing3d/studio/help.js')).text,
      /rules pack v/,
      'the studio reads the bundled pack again',
    );
    assert.equal(
      (await call('POST', '/app/api/rules/rollback', { password: 'a long password 1' })).json.rules,
      rulesV,
      'and forward again',
    );

    // a package signed by another key installs nothing
    pkgSig = otherKey.sign(pkg011);
    const bad = await call('POST', '/app/api/updates/install', {
      id: 'app',
      version: '0.1.1',
      password: 'a long password 1',
    });
    assert.equal(bad.status, 500);
    assert.match(bad.json.error, /not signed by the update key/);
    assert.equal(fs.existsSync(path.join(install, 'versions', '0.1.1')), false);

    // a signed package of an older version passed off as the new one is refused
    pkgBytes = pack('0.1.0');
    pkgSig = appKey.sign(pkgBytes);
    const swapped = await call('POST', '/app/api/updates/install', {
      id: 'app',
      version: '0.1.1',
      password: 'a long password 1',
    });
    assert.match(swapped.json.error, /does not hold version 0\.1\.1/);

    // the real one installs beside the old version and asks for a restart
    pkgBytes = pkg011;
    pkgSig = appKey.sign(pkg011);
    const good = await call('POST', '/app/api/updates/install', {
      id: 'app',
      version: '0.1.1',
      password: 'a long password 1',
    });
    assert.equal(good.status, 200, good.text);
    assert.equal(restarts, 1);
    const cur = JSON.parse(fs.readFileSync(path.join(install, 'current.json'), 'utf8'));
    assert.deepEqual([cur.version, cur.previous], ['0.1.1', '0.1.0']);
    assert.ok(
      fs.existsSync(path.join(install, 'versions', '0.1.0', 'web', 'server.mjs')),
      'the old version is kept for a roll back',
    );

    // five wrong passwords lock the address out
    for (let i = 0; i < 5; i++) await call('POST', '/app/api/login', { user: 'owner', password: 'wrong' });
    assert.equal((await call('POST', '/app/api/login', { user: 'owner', password: 'a long password 1' })).status, 429);

    const audit = fs.readFileSync(path.join(install, 'data', 'audit.jsonl'), 'utf8');
    for (const e of [
      'setup',
      'security-scan',
      'rules-installed',
      'rules-rolled-back',
      'update-installed',
      'confirm-refused',
    ])
      assert.match(audit, new RegExp('"event":"' + e + '"'));
  } finally {
    server.close();
  }

  // the updated version starts and can roll back to the kept one
  const { createApp: createApp2 } = await import(path.join(install, 'versions', '0.1.1', 'web', 'server.mjs'));
  const app2 = createApp2({
    install,
    env: { A3D_DATA: path.join(install, 'data') },
    fetch: fetchFake,
    log: () => {},
    onRestart: () => {
      restarts++;
    },
  });
  assert.equal(app2.updates.info.version, '0.1.1');
  assert.ok(
    !app2.updates.lastCheck().items.some((i) => i.id === 'app'),
    'after the update, the old check does not offer the version now running',
  );
  assert.equal(app2.updates.rollbackTarget(), '0.1.0');
  app2.updates.rollback();
  assert.equal(JSON.parse(fs.readFileSync(path.join(install, 'current.json'), 'utf8')).version, '0.1.0');
});

test('attacks: bad addresses, spoofed proxy addresses, authenticator takeover, password change, links out of models', async () => {
  const install = path.join(TMP, 'install-attacks');
  extract(pack('0.1.0'), path.join(TMP, 'attacks'));
  fs.renameSync(path.join(TMP, 'attacks', 'amazing3d-web'), install);
  const { createApp } = await import(path.join(install, 'versions', '0.1.0', 'web', 'server.mjs') + '?attacks');
  let printed = '';
  const app = createApp({
    install,
    env: { A3D_DATA: path.join(install, 'data'), A3D_TRUST_PROXY: '1' },
    fetch: async () => new Response('no', { status: 404 }),
    log: (m) => {
      printed += m;
    },
    onRestart: () => {},
  });
  const server = http.createServer((q, r) => {
    app.handle(q, r).catch(() => r.destroy());
  });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const port = server.address().port;
  const base = 'http://127.0.0.1:' + port;
  const raw = (line) =>
    new Promise((resolve) => {
      const s = net.connect(port, '127.0.0.1', () => s.end(line + '\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n'));
      let out = '';
      s.on('data', (d) => {
        out += d;
      });
      s.on('close', () => resolve(out));
      s.on('error', () => resolve(out));
    });
  const jar = () => {
    const j = { cookie: '', csrf: '' };
    j.call = async (method, p, body, extra = {}) => {
      const res = await fetch(base + p, {
        method,
        redirect: 'manual',
        headers: Object.assign(
          { cookie: j.cookie },
          body ? { 'content-type': 'application/json' } : {},
          j.csrf ? { 'x-a3d-csrf': j.csrf } : {},
          extra,
        ),
        body: body ? JSON.stringify(body) : undefined,
      });
      const sc = res.headers.get('set-cookie');
      if (sc) j.cookie = sc.split(';')[0];
      const text = await res.text();
      let js = null;
      try {
        js = JSON.parse(text);
      } catch {
        /* not JSON */
      }
      return { status: res.status, json: js, text };
    };
    return j;
  };
  try {
    // a malformed %-escape is a 400, and the server is still there afterwards
    assert.match(await raw('GET /%E0%A4%A HTTP/1.1'), /^HTTP\/1\.1 400/);
    assert.match(await raw('GET /amazing3d/%ZZ HTTP/1.1'), /^HTTP\/1\.1 400/);
    assert.equal((await fetch(base + '/app/pages/login.html')).status, 200);

    // nothing in the API answers without a session
    assert.equal((await fetch(base + '/app/api/state')).status, 401);

    const code = /setup code: ([A-Z0-9]{12})/.exec(printed)[1];
    const a = jar();
    assert.equal(
      (await a.call('POST', '/app/api/setup', { code, user: 'owner', password: 'a long password 1' })).status,
      200,
    );
    a.csrf = (await a.call('GET', '/app/api/state')).json.csrf;

    // signed in, encoded dots and slashes still never climb out of a served folder
    for (const line of [
      'GET /amazing3d/%2e%2e/keys/update.pub HTTP/1.1',
      'GET /amazing3d/..%2fkeys/update.pub HTTP/1.1',
      'GET /assets/models/%2e%2e%2f%2e%2e%2fkeys/update.pub HTTP/1.1',
      'GET /app/%2e%2e/keys/update.pub HTTP/1.1',
    ])
      assert.match(await raw(line + '\r\nCookie: ' + a.cookie), /^HTTP\/1\.1 40[04]/, line);

    // the session cookie is HttpOnly and SameSite=Strict, and one session's CSRF token does not work for another
    const e = jar();
    const signIn = await fetch(base + '/app/api/login', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ user: 'owner', password: 'a long password 1' }),
    });
    assert.equal(signIn.status, 200);
    const sc = signIn.headers.get('set-cookie') || '';
    assert.match(sc, /HttpOnly/i);
    assert.match(sc, /SameSite=Strict/i);
    e.cookie = sc.split(';')[0];
    e.csrf = a.csrf;
    assert.equal((await e.call('POST', '/app/api/settings', {})).status, 403);

    // a body too big, or not JSON, is refused before it is read
    assert.equal((await a.call('POST', '/app/api/settings', { pad: 'x'.repeat(20000) })).status, 413);
    assert.equal(
      (
        await fetch(base + '/app/api/settings', {
          method: 'POST',
          headers: { cookie: a.cookie, 'x-a3d-csrf': a.csrf, 'content-type': 'text/plain' },
          body: '{}',
        })
      ).status,
      415,
    );

    // behind a proxy, a client cannot dodge the lockout by sending a new X-Forwarded-For each time
    const b = jar();
    for (let i = 0; i < 5; i++)
      assert.equal(
        (
          await b.call(
            'POST',
            '/app/api/login',
            { user: 'owner', password: 'wrong password ' + i },
            { 'x-forwarded-for': '10.0.0.' + i + ', 203.0.113.9' },
          )
        ).status,
        403,
      );
    assert.equal(
      (
        await b.call(
          'POST',
          '/app/api/login',
          { user: 'owner', password: 'a long password 1' },
          { 'x-forwarded-for': '10.9.9.9, 203.0.113.9' },
        )
      ).status,
      429,
    );

    // a new password needs the old one, and signs out every other session
    const c = jar();
    assert.equal(
      (await c.call('POST', '/app/api/login', { user: 'owner', password: 'a long password 1' })).status,
      200,
    );
    assert.equal(
      (
        await a.call('POST', '/app/api/password', {
          password: 'not the password',
          newPassword: 'another long password',
        })
      ).status,
      403,
    );
    assert.equal(
      (await a.call('POST', '/app/api/password', { password: 'a long password 1', newPassword: 'short' })).status,
      400,
    );
    assert.equal(
      (
        await a.call('POST', '/app/api/password', {
          password: 'a long password 1',
          newPassword: 'another long password',
        })
      ).status,
      200,
    );
    assert.equal((await c.call('GET', '/app/api/state')).status, 401, 'the other session is signed out');
    assert.equal((await a.call('GET', '/app/api/state')).status, 200, 'this one stays');
    assert.ok(app.store.auditTail(50).some((x) => x.event === 'password-changed'));
    const pw = 'another long password';

    // an authenticator cannot be set from a stolen session: setting one needs the password first, and the secret is
    // the server's own (a secret the page sends is ignored)
    assert.equal(
      (
        await a.call('POST', '/app/api/code/set', {
          secret: 'A'.repeat(32),
          code: totp.code('A'.repeat(32), Date.now()),
        })
      ).status,
      409,
    );
    assert.equal((await a.call('POST', '/app/api/code/start', { password: 'not it at all' })).status, 403);
    const secret = (await a.call('POST', '/app/api/code/start', { password: pw })).json.secret;
    assert.equal(
      (
        await a.call('POST', '/app/api/code/set', {
          secret: 'A'.repeat(32),
          code: totp.code('A'.repeat(32), Date.now()),
        })
      ).status,
      400,
    );
    const now = Date.now();
    assert.equal((await a.call('POST', '/app/api/code/set', { code: totp.code(secret, now - 30000) })).status, 200);
    assert.equal((await a.call('GET', '/app/api/state')).json.hasCode, true);

    // each code works once, and never an older one after a newer one
    const d = jar();
    assert.equal(
      (await d.call('POST', '/app/api/login', { user: 'owner', password: pw, code: totp.code(secret, now - 30000) }))
        .status,
      403,
      'the same code again',
    );
    assert.equal((await d.call('POST', '/app/api/login', { user: 'owner', password: pw })).status, 403, 'no code');
    assert.equal(
      (await d.call('POST', '/app/api/login', { user: 'owner', password: pw, code: totp.code(secret, now + 30000) }))
        .status,
      200,
    );
    assert.equal(
      (await jar().call('POST', '/app/api/login', { user: 'owner', password: pw, code: totp.code(secret, now) }))
        .status,
      403,
      'an older code',
    );

    // a link inside the models folder that points out of it is not followed
    const models = path.join(install, 'data', 'project', 'assets', 'models', 'sneaky');
    fs.mkdirSync(models, { recursive: true });
    fs.writeFileSync(path.join(install, 'data', 'secret.txt'), 'owner only');
    fs.symlinkSync(path.join(install, 'data', 'secret.txt'), path.join(models, 'leak.txt'));
    fs.writeFileSync(path.join(models, 'fine.txt'), 'a model note');
    assert.equal((await a.call('GET', '/assets/models/sneaky/leak.txt')).status, 404);
    assert.equal((await a.call('GET', '/assets/models/sneaky/fine.txt')).text, 'a model note');

    // two installs at once: the second is turned away
    const both = await Promise.all([
      app.updates.installRules('9.0.0').catch((e) => e),
      app.updates.installRules('9.0.0').catch((e) => e),
    ]);
    assert.ok(both.some((e) => /already running/.test(e.message)));
  } finally {
    server.close();
  }
});

// Builds a .glb figure: a dense round body and a head on a head bone, each a ball of rows by rows squares.
// bump: how far the body's skin rises and falls, as a share of its width (0 for a smooth ball).
function figure(rows, bump = 0) {
  const place = [];
  const index = [];
  const joints = [];
  const pulls = [];
  for (const [bone, up, wide] of [
    [0, 0.8, 0.5],
    [1, 1.6, 0.25],
  ]) {
    const first = place.length / 3;
    for (let i = 0; i <= rows; i++)
      for (let j = 0; j <= rows; j++) {
        const a = (Math.PI * i) / rows;
        const b = (2 * Math.PI * j) / rows;
        const r = wide * (1 + (bone === 0 ? bump * Math.sin(i * 7.3 + j * 3.1) * Math.sin(j * 5.7) : 0));
        place.push(r * Math.sin(a) * Math.cos(b), up + r * Math.cos(a), r * Math.sin(a) * Math.sin(b));
        joints.push(bone, 0, 0, 0);
        pulls.push(1, 0, 0, 0);
        if (i < rows && j < rows) {
          const v = first + i * (rows + 1) + j;
          // the ends of the ball close to a point: no triangle with two corners there
          if (i > 0) index.push(v, v + 1, v + rows + 1);
          if (i < rows - 1) index.push(v + 1, v + rows + 2, v + rows + 1);
        }
      }
  }
  const parts = [new Float32Array(place), new Uint32Array(index), new Uint8Array(joints), new Float32Array(pulls)];
  const views = [];
  let size = 0;
  for (const p of parts) {
    views.push({ buffer: 0, byteOffset: size, byteLength: p.byteLength });
    size += p.byteLength;
  }
  const count = place.length / 3;
  const doc = {
    asset: { version: '2.0' },
    scene: 0,
    scenes: [{ nodes: [0, 1] }],
    nodes: [{ mesh: 0, skin: 0, name: 'body' }, { name: 'spine', children: [2] }, { name: 'head' }],
    skins: [{ joints: [1, 2] }],
    meshes: [{ primitives: [{ attributes: { POSITION: 0, JOINTS_0: 2, WEIGHTS_0: 3 }, indices: 1 }] }],
    accessors: [
      { bufferView: 0, componentType: 5126, count, type: 'VEC3', min: [-1, 0, -1], max: [1, 2, 1] },
      { bufferView: 1, componentType: 5125, count: index.length, type: 'SCALAR' },
      { bufferView: 2, componentType: 5121, count, type: 'VEC4' },
      { bufferView: 3, componentType: 5126, count, type: 'VEC4' },
    ],
    bufferViews: views,
    buffers: [{ byteLength: size }],
  };
  const text = Buffer.from(JSON.stringify(doc));
  const json = Buffer.concat([text, Buffer.alloc((4 - (text.length % 4)) % 4, 0x20)]);
  const words = Buffer.alloc(28);
  [0x46546c67, 2, 28 + json.length + size, json.length, 0x4e4f534a].forEach((x, i) => words.writeUInt32LE(x, i * 4));
  words.writeUInt32LE(size, 20);
  words.writeUInt32LE(0x004e4942, 24);
  return new Uint8Array(
    Buffer.concat([
      words.subarray(0, 20),
      json,
      words.subarray(20),
      ...parts.map((p) => Buffer.from(p.buffer, p.byteOffset, p.byteLength)),
    ]),
  );
}

test('tiers: a lighter version is under its limit, a sound file, and keeps the face; what cannot be cut is refused', async () => {
  // the bar's scripts are browser modules (.js): copied beside a package.json that says so, for Node to read them
  const dir = path.join(TMP, 'tiers');
  fs.mkdirSync(dir);
  fs.writeFileSync(path.join(dir, 'package.json'), '{"type":"module"}');
  for (const f of ['tiers.js', 'glb.js', 'meshopt-simplifier.js'])
    fs.copyFileSync(path.join(APP, 'shell', f), path.join(dir, f));
  const { makeTier } = await import(path.join(dir, 'tiers.js'));
  const { readGlb, readAccessor } = await import(path.join(dir, 'glb.js'));
  const whole = figure(80);
  // triangles, and those on the head, whose points stand on the head bone (joint 1)
  const facts = (bytes) => {
    const glb = readGlb(bytes);
    const part = glb.doc.meshes[0].primitives[0];
    const index = readAccessor(glb, part.indices).array;
    const joints = readAccessor(glb, part.attributes.JOINTS_0);
    const count = glb.doc.accessors[part.attributes.POSITION].count;
    assert.ok(index.every((v) => v < count) && joints.count === count, 'every triangle names a real point');
    let head = 0;
    for (let t = 0; t < index.length; t += 3) if (joints.array[index[t] * 4] === 1) head++;
    return { all: index.length / 3, head };
  };
  const was = facts(whole);
  assert.equal(was.all, 25280);
  const same = await makeTier(whole, 60000);
  assert.equal(same.bytes, whole, 'a model already under the limit is its own version');
  const lighter = await makeTier(whole, 15000);
  const now = facts(lighter.bytes);
  assert.equal(now.all, lighter.after);
  assert.ok(now.all <= 15000 && now.all > 10000, 'cut to the limit and not far past it: ' + now.all);
  assert.equal(now.head, was.head, 'the head keeps every triangle');
  assert.equal(lighter.face, 'same');
  const phone = await makeTier(whole, 8000);
  assert.equal(phone.face, 'thinned');
  assert.ok(facts(phone.bytes).all <= 8000);
  // a bumpy body no gentle step brings under the limit is cut harder and said to be, never a dead end
  // (a raw made shape: one bumpy skin with no head bone)
  const bumpy = Buffer.from(figure(80, 0.05));
  bumpy.write('"name":"hxad"', bumpy.indexOf('"name":"head"'));
  const rough = await makeTier(new Uint8Array(bumpy), 4000);
  assert.equal(rough.face, 'rough');
  assert.ok(facts(rough.bytes).all <= 4000 && facts(rough.bytes).all > 3000, 'cut to the limit');
  // with a head, the face is never thinned to make the rough cut: too small for a kept head is still refused
  await assert.rejects(makeTier(figure(80, 0.05), 4000), /cannot go under 4,000 triangles/);
  await assert.rejects(makeTier(whole, 20), /cannot go under 20 triangles/);
  await assert.rejects(makeTier(new Uint8Array(40), 20), /not a glTF 2.0/);
  await assert.rejects(makeTier(whole.subarray(0, whole.length - 400), 9000), /cut short/);
});

test('models: add your own, put in the Bin, restore, emptied after 30 days; the free shelf is empty', async () => {
  const install = path.join(TMP, 'install-models');
  extract(pack('0.1.0'), path.join(TMP, 'models'));
  fs.renameSync(path.join(TMP, 'models', 'amazing3d-web'), install);
  const { createApp } = await import(path.join(install, 'versions', '0.1.0', 'web', 'server.mjs') + '?models');
  let printed = '';
  const app = createApp({
    install,
    env: { A3D_DATA: path.join(install, 'data') },
    fetch: async () => new Response('no', { status: 404 }),
    log: (m) => {
      printed += m;
    },
    onRestart: () => {},
  });
  const server = http.createServer((q, r) => {
    app.handle(q, r).catch(() => r.destroy());
  });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = 'http://127.0.0.1:' + server.address().port;
  let cookie = '';
  let csrf = '';
  const call = async (method, p, body, extra = {}) => {
    const raw = Buffer.isBuffer(body);
    const res = await fetch(base + p, {
      method,
      headers: Object.assign(
        { cookie },
        body ? { 'content-type': raw ? 'application/octet-stream' : 'application/json' } : {},
        csrf ? { 'x-a3d-csrf': csrf } : {},
        extra,
      ),
      body: body ? (raw ? body : JSON.stringify(body)) : undefined,
    });
    const sc = res.headers.get('set-cookie');
    if (sc) cookie = sc.split(';')[0];
    const text = await res.text();
    let j = null;
    try {
      j = JSON.parse(text);
    } catch {
      /* not JSON */
    }
    return { status: res.status, json: j, text };
  };
  // only the tier maker may run WebAssembly, and it may connect to nothing
  const policy = async (p) => (await fetch(base + p, { headers: { cookie } })).headers.get('content-security-policy');
  // a .glb whose one mesh draws n triangles (the JSON only: enough for the server's checks)
  const glb = (n) => {
    let j = Buffer.from(
      JSON.stringify({
        asset: { version: '2.0' },
        scene: 0,
        scenes: [{ nodes: [0] }],
        nodes: [{ mesh: 0 }],
        meshes: [{ primitives: [{ attributes: { POSITION: 0 } }] }],
        accessors: [{ count: n * 3 }],
      }),
    );
    j = Buffer.concat([j, Buffer.alloc((4 - (j.length % 4)) % 4, 0x20)]);
    const h = Buffer.alloc(20);
    h.write('glTF', 0, 'latin1');
    h.writeUInt32LE(2, 4);
    h.writeUInt32LE(20 + j.length, 8);
    h.writeUInt32LE(j.length, 12);
    h.write('JSON', 16, 'latin1');
    return Buffer.concat([h, j]);
  };
  try {
    const code = /setup code: ([A-Z0-9]{12})/.exec(printed)[1];
    assert.equal(
      (await call('POST', '/app/api/setup', { code, user: 'owner', password: 'a long password 1' })).status,
      200,
    );
    let st = (await call('GET', '/app/api/state')).json;
    csrf = st.csrf;
    assert.equal(st.models.count, 0);
    assert.ok(st.models.categories.some((c) => c.id === 'characters'));
    assert.deepEqual((await call('GET', '/amazing3d/polyhaven.json')).json, { version: 1, items: [] });

    assert.match(
      await policy('/app/shell/tiers-worker.js'),
      /^default-src 'none'; script-src 'self' 'wasm-unsafe-eval'$/,
    );
    for (const p of ['/', '/app/shell/shell.js', '/app/shell/tiers.js'])
      assert.doesNotMatch(await policy(p), /wasm|unsafe/, p);

    // only real .glb files, sent as raw bytes with the CSRF token
    assert.equal(
      (await call('POST', '/app/api/models/upload?slot=original', Buffer.from('not a model file, really'))).status,
      400,
    );
    const cut = glb(64);
    cut.writeUInt32LE(cut.length + 4, 8);
    assert.equal((await call('POST', '/app/api/models/upload?slot=original', cut)).status, 400);
    assert.equal((await call('POST', '/app/api/models/upload?slot=../x', glb(64))).status, 400);
    const saved = csrf;
    csrf = '';
    assert.equal((await call('POST', '/app/api/models/upload?slot=original', glb(64))).status, 403);
    csrf = saved;
    assert.equal(
      (await call('POST', '/app/api/models/add', { name: 'Goose', category: 'characters' })).status,
      400,
      'no Original yet',
    );
    assert.equal((await call('POST', '/app/api/models/upload?slot=original', glb(64))).status, 200);
    assert.equal((await call('POST', '/app/api/models/upload?slot=phone', glb(32))).status, 200);
    assert.match(
      (
        await call('POST', '/app/api/models/add', {
          name: 'Goose',
          category: 'characters',
          slots: ['original', 'pc', 'phone'],
        })
      ).json.error,
      /PC version/,
      'all three versions',
    );
    assert.equal((await call('POST', '/app/api/models/upload?slot=pc', glb(48))).status, 200);
    assert.equal((await call('POST', '/app/api/models/add', { name: 'Goose', category: 'nope' })).status, 400);
    assert.equal((await call('POST', '/app/api/models/add', { name: '<script>', category: 'characters' })).status, 400);
    const added = await call('POST', '/app/api/models/add', {
      name: 'Goose',
      category: 'characters',
      kind: 'bird',
      slots: ['original', 'pc', 'phone'],
    });
    assert.equal(added.status, 200, added.text);
    assert.equal(added.json.added.id, 'goose');
    assert.equal(added.json.models.count, 1);
    const lib = (await call('GET', '/amazing3d/library.json')).json;
    assert.deepEqual(lib.items[0].versions, {
      original: 'goose.glb',
      pc: 'goose.pc.glb',
      phone: 'goose.phone.glb',
      tris: { original: 64, pc: 48, phone: 32 },
    });
    assert.equal((await call('GET', '/assets/models/goose/goose.phone.glb')).status, 200);

    // the studio's Bin: a session token first, then bearer calls; another site or no token is refused
    assert.equal(
      (await call('POST', '/api/admin/amazing3d/bin/session', {}, { origin: 'https://evil.example' })).status,
      403,
    );
    const token = (await call('POST', '/api/admin/amazing3d/bin/session', {})).json.accessToken;
    assert.equal((await call('POST', '/api/admin/amazing3d/bin/delete', { id: 'goose' })).status, 401);
    const auth = { authorization: 'Bearer ' + token };
    assert.equal((await call('POST', '/api/admin/amazing3d/bin/delete', { id: 'nobody' }, auth)).status, 404);
    assert.deepEqual((await call('POST', '/api/admin/amazing3d/bin/delete', { id: 'goose' }, auth)).json.bin, [
      { id: 'goose', left: 30, emptied: false },
    ]);
    assert.deepEqual((await call('POST', '/api/admin/amazing3d/bin/restore', { id: 'goose' }, auth)).json.bin, []);
    await call('POST', '/api/admin/amazing3d/bin/delete', { id: 'goose' }, auth);
  } finally {
    server.close();
  }

  // 31 days on, the next start empties it: entry and folder go
  const binFile = path.join(install, 'data', 'project', 'bin.json');
  const bin = JSON.parse(fs.readFileSync(binFile, 'utf8'));
  bin.goose.at -= 31 * 24 * 60 * 60 * 1000;
  fs.writeFileSync(binFile, JSON.stringify(bin));
  createApp({
    install,
    env: { A3D_DATA: path.join(install, 'data') },
    fetch: async () => new Response('no', { status: 404 }),
    log: () => {},
    onRestart: () => {},
  });
  assert.equal(fs.existsSync(path.join(install, 'data', 'project', 'assets', 'models', 'goose')), false);
  assert.equal(
    JSON.parse(fs.readFileSync(path.join(install, 'data', 'project', 'assets', 'models', 'library.json'), 'utf8')).items
      .length,
    0,
  );
});

// Starts one app over the install on a free loopback port and gives back a signed-out client for it: call(method,
// path, body) keeps the cookie and CSRF token like the page does; close() stops it.
async function startClient(createApp, install, fetchImpl) {
  let printed = '';
  const app = createApp({
    install,
    env: { A3D_DATA: path.join(install, 'data') },
    fetch: fetchImpl,
    log: (m) => {
      printed += m;
    },
    onRestart: () => {},
  });
  const server = http.createServer((q, r) => {
    app.handle(q, r).catch(() => r.destroy());
  });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = 'http://127.0.0.1:' + server.address().port;
  const c = { app, cookie: '', csrf: '', printed: () => printed, close: () => server.close() };
  c.call = async (method, p, body, extra = {}) => {
    const raw = Buffer.isBuffer(body);
    const res = await fetch(base + p, {
      method,
      headers: Object.assign(
        { cookie: c.cookie },
        body ? { 'content-type': raw ? 'application/octet-stream' : 'application/json' } : {},
        c.csrf ? { 'x-a3d-csrf': c.csrf } : {},
        extra,
      ),
      body: body ? (raw ? body : JSON.stringify(body)) : undefined,
    });
    const sc = res.headers.get('set-cookie');
    if (sc) c.cookie = sc.split(';')[0];
    const text = await res.text();
    let j = null;
    try {
      j = JSON.parse(text);
    } catch {
      /* not JSON */
    }
    if (j && j.csrf) c.csrf = j.csrf;
    return { status: res.status, json: j, text };
  };
  return c;
}

// Builds a .glb whose one mesh draws n triangles from real vertex data, as a modelling program writes one.
function realGlb(n) {
  const pos = new Float32Array(n * 9);
  for (let i = 0; i < n; i++) pos.set([i, 0, 0, i + 1, 0, 0, i, 1, 0], i * 9);
  const bin = Buffer.from(pos.buffer);
  let j = Buffer.from(
    JSON.stringify({
      asset: { version: '2.0' },
      scene: 0,
      scenes: [{ nodes: [0] }],
      nodes: [{ mesh: 0 }],
      meshes: [{ primitives: [{ attributes: { POSITION: 0 } }] }],
      buffers: [{ byteLength: bin.length }],
      bufferViews: [{ buffer: 0, byteLength: bin.length }],
      accessors: [{ bufferView: 0, componentType: 5126, count: n * 3, type: 'VEC3', min: [0, 0, 0], max: [n, 1, 0] }],
    }),
  );
  j = Buffer.concat([j, Buffer.alloc((4 - (j.length % 4)) % 4, 0x20)]);
  const h = Buffer.alloc(20);
  h.write('glTF', 0, 'latin1');
  h.writeUInt32LE(2, 4);
  h.writeUInt32LE(20 + j.length + 8 + bin.length, 8);
  h.writeUInt32LE(j.length, 12);
  h.write('JSON', 16, 'latin1');
  const b = Buffer.alloc(8);
  b.writeUInt32LE(bin.length, 0);
  b.write('BIN\0', 4, 'latin1');
  return Buffer.concat([h, j, b, bin]);
}

test('data kept: a restart, an update and a roll back keep the owner, codes, settings, scan, models and Bin; the models are ready for a game', async () => {
  const { pushToGame } = await import('../../tools/push-to-game.mjs');
  const install = path.join(TMP, 'install-kept');
  extract(pack('0.1.0'), path.join(TMP, 'kept'));
  fs.renameSync(path.join(TMP, 'kept', 'amazing3d-web'), install);
  extract(pack('0.1.1'), path.join(TMP, 'kept-next'));
  fs.renameSync(
    path.join(TMP, 'kept-next', 'amazing3d-web', 'versions', '0.1.1'),
    path.join(install, 'versions', '0.1.1'),
  );
  const offline = async () => new Response('no', { status: 404 });
  const models = path.join(install, 'data', 'project', 'assets', 'models');
  // codes are good once per 30 s step: the test moves the clock on by a step for each sign-in
  const realNow = Date.now;
  let ahead = 0;
  Date.now = () => realNow() + ahead;
  const later = () => {
    ahead += 30000;
  };
  let secret = '';
  const signIn = async (c) => {
    later();
    const r = await c.call('POST', '/app/api/login', {
      user: 'owner',
      password: 'a long password 1',
      code: totp.code(secret),
    });
    assert.equal(r.status, 200, r.text);
    return (await c.call('GET', '/app/api/state')).json;
  };
  try {
    // first run: set up, codes on, settings changed, a model added and another in the Bin
    const first = await startClient(
      (await import(path.join(install, 'versions', '0.1.0', 'web', 'server.mjs') + '?kept')).createApp,
      install,
      offline,
    );
    const code = /setup code: ([A-Z0-9]{12})/.exec(first.printed())[1];
    assert.equal(
      (await first.call('POST', '/app/api/setup', { code, user: 'owner', password: 'a long password 1' })).status,
      200,
    );
    await first.call('GET', '/app/api/state');
    secret = (await first.call('POST', '/app/api/code/start', { password: 'a long password 1' })).json.secret;
    assert.equal((await first.call('POST', '/app/api/code/set', { code: totp.code(secret) })).status, 200);
    assert.equal((await first.call('POST', '/app/api/settings', { autoCheck: false, autoScan: false })).status, 200);
    for (const [name, tris] of [
      ['Stone Well', [300, 200, 100]],
      ['Old Cart', [90, 60, 30]],
    ]) {
      for (const [i, slot] of ['original', 'pc', 'phone'].entries())
        assert.equal((await first.call('POST', '/app/api/models/upload?slot=' + slot, realGlb(tris[i]))).status, 200);
      const r = await first.call('POST', '/app/api/models/add', {
        name,
        category: 'props',
        kind: 'test',
        slots: ['original', 'pc', 'phone'],
      });
      assert.equal(r.status, 200, r.text);
    }
    const token = (await first.call('POST', '/api/admin/amazing3d/bin/session', {})).json.accessToken;
    const put = await first.call(
      'POST',
      '/api/admin/amazing3d/bin/delete',
      { id: 'old-cart' },
      { authorization: 'Bearer ' + token },
    );
    assert.deepEqual(put.json.bin, [{ id: 'old-cart', left: 30, emptied: false }]);
    first.close();
    assert.deepEqual(await pushToGame(models), [], 'what the app wrote is ready for a game');

    // the same data under a restart, the next version and the roll back to the first
    for (const [label, ver] of [
      ['restart', '0.1.0'],
      ['update', '0.1.1'],
      ['roll back', '0.1.0'],
    ]) {
      const c = await startClient(
        (await import(path.join(install, 'versions', ver, 'web', 'server.mjs') + '?kept-' + label.replace(' ', '-')))
          .createApp,
        install,
        offline,
      );
      try {
        assert.equal(
          (await c.call('POST', '/app/api/login', { user: 'owner', password: 'a long password 1' })).status,
          403,
          label + ': the code is still asked for',
        );
        const st = await signIn(c);
        assert.equal(st.version, ver, label);
        assert.equal(st.hasCode, true, label + ': codes stay on');
        assert.deepEqual([st.settings.autoCheck, st.settings.autoScan], [false, false], label + ': settings kept');
        assert.equal(st.models.count, 2, label + ': models kept');
        const lib = (await c.call('GET', '/amazing3d/library.json')).json;
        assert.deepEqual(
          lib.items.map((i) => [i.id, i.versions.tris.original]),
          [
            ['stone-well', 300],
            ['old-cart', 90],
          ],
          label,
        );
        assert.equal((await c.call('GET', '/assets/models/stone-well/stone-well.pc.glb')).status, 200, label);
        const tk = (await c.call('POST', '/api/admin/amazing3d/bin/session', {})).json.accessToken;
        const bin = await c.call('POST', '/api/admin/amazing3d/bin', {}, { authorization: 'Bearer ' + tk });
        assert.deepEqual(
          bin.json.bin.map((b) => [b.id, b.emptied]),
          [['old-cart', false]],
          label + ': the Bin keeps what was put in it',
        );
        const audit = (await c.call('GET', '/app/api/audit')).json.audit.map((a) => a.event);
        assert.ok(audit.includes('setup') && audit.includes('settings'), label + ': the record is kept');
        assert.deepEqual(await pushToGame(models), [], label + ': still ready for a game');
      } finally {
        c.close();
      }
    }
  } finally {
    Date.now = realNow;
  }
});

test('a public address without https is refused', async () => {
  const { createApp } = await import('../server.mjs');
  assert.throws(
    () => createApp({ env: { A3D_PUBLIC_URL: 'http://example.com', A3D_DATA: path.join(TMP, 'd2') }, log: () => {} }),
    /https/,
  );
});
