// app/web/lib/updates.mjs - what can be newer, the weekly security scan, and installing a signed update on the web
// edition.
//
// SOURCES ARE FIXED HERE. Nothing on the screen or in a request can point the server anywhere else:
//   the app        https://github.com/GoliathRulz/Amazing3D/releases/download/app-updater/web.json (the feed), then
//                  .../releases/download/app-v<version>/amazing3d-web-<version>.tar.gz and its .sig
//   the rules      the newest plain vX.Y.Z release of GoliathRulz/Amazing3D: its SHA256SUMS and SHA256SUMS.sig assets,
//                  RELEASE-NOTES.md at the tag, and the tag's archive from codeload.github.com
//   the scan       https://api.osv.dev/v1/querybatch (OSV.dev: GitHub Advisory Database, RustSec, NVD and more) for
//                  every component this install carries, and https://nodejs.org/dist/index.json for the Node running
//                  the server
// TRUST. The app package and its notes must carry a minisign signature from the app key (keys/update.pub); a rules
// release's SHA256SUMS must carry one from the rules key (keys/rules.pub). The notes a popup shows are signed too, and
// name their version, so old notes cannot be passed off as new ones. A version older than or equal to the one installed
// is never offered. A package whose VERSION.json does not name the version the feed promised is refused.
// REQUIRED. When the scan finds a known vulnerability in a component, the update that carries the part is marked
// required: the owner still approves it, but Later becomes "remind me tomorrow".
// Flow: the server calls createUpdates(); check() reads the feed and the rules releases, scan() asks OSV.dev and
// nodejs.org, install and rollback fetch, verify and unpack a signed version, then record it in the store.
// Works with: minisign.mjs (signatures), tar.mjs (archives), version.mjs (comparing versions), store.mjs (the cached
// results), server.mjs (the routes).
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { readPublicKey, verify } from './minisign.mjs';
import { readTarGz } from './tar.mjs';
import { compare, parse } from './version.mjs';

// The one repository every update comes from, and every address the server may fetch: nothing on the screen or in a
// request can add another.
export const REPO = 'GoliathRulz/Amazing3D';
export const URLS = {
  feed: `https://github.com/${REPO}/releases/download/app-updater/web.json`,
  appPackage: (v) => `https://github.com/${REPO}/releases/download/app-v${v}/amazing3d-web-${v}.tar.gz`,
  releases: `https://api.github.com/repos/${REPO}/releases?per_page=30`,
  rulesAsset: (v, name) => `https://github.com/${REPO}/releases/download/v${v}/${name}`,
  rulesNotes: (v) => `https://raw.githubusercontent.com/${REPO}/v${v}/RELEASE-NOTES.md`,
  rulesArchive: (v) => `https://codeload.github.com/${REPO}/tar.gz/refs/tags/v${v}`,
  osv: 'https://api.osv.dev/v1/querybatch',
  osvVuln: (id) => `https://api.osv.dev/v1/vulns/${encodeURIComponent(id)}`,
  osvPage: (id) => `https://osv.dev/vulnerability/${encodeURIComponent(id)}`,
  node: 'https://nodejs.org/dist/index.json',
};
// Size and time units for the download caps and the check and scan intervals.
const MB = 1024 * 1024;
const DAY = 24 * 60 * 60 * 1000;
const sha = (b) => crypto.createHash('sha256').update(b).digest('hex');

/** Reads a sha256sum file into a Map, refusing unsafe paths and repeats. */
export function parseSums(text) {
  const out = new Map();
  for (const line of String(text).split('\n')) {
    if (!line.trim()) continue;
    const m = /^([0-9a-f]{64}) [ *]?(.+)$/.exec(line.trim());
    if (!m) throw new Error('SHA256SUMS has a line that is not "<sha256>  <path>"');
    const p = m[2];
    if (p.startsWith('/') || p.includes('\\') || p.split('/').some((x) => x === '..' || x === '' || x === '.'))
      throw new Error('SHA256SUMS names an unsafe path');
    if (out.has(p)) throw new Error('SHA256SUMS lists ' + p + ' twice');
    out.set(p, m[1]);
  }
  if (!out.size) throw new Error('SHA256SUMS is empty');
  return out;
}

/** The signed notes text for a version, checked: { ok, text, reason }. */
export function checkNotes(notes, sig, version, pub) {
  const text = String(notes || '');
  if (!text.startsWith('Amazing3D ' + version + '\n'))
    return { ok: false, reason: 'the notes do not name version ' + version };
  const v = verify(Buffer.from(text, 'utf8'), sig, pub);
  return v.ok
    ? { ok: true, text }
    : { ok: false, reason: 'the notes are not signed by the update key (' + v.reason + ')' };
}

/** The kind of a RustSec informational advisory ("unmaintained") when every part of its OSV record (d) says so: a
 *  notice that a part is no longer kept up, not a vulnerability. Anything else, a record that could not be read
 *  included, is a finding. Returns the kind, or '' for a finding. */
export function noticeKind(d) {
  const aff = d && Array.isArray(d.affected) ? d.affected : [];
  if (!aff.length || (Array.isArray(d.severity) && d.severity.length)) return '';
  const kinds = new Set(aff.map((a) => String((a && a.database_specific && a.database_specific.informational) || '')));
  return kinds.size === 1 && kinds.has('unmaintained') ? 'unmaintained' : '';
}

/**
 * paths: { install (the folder with start.mjs and versions/), version (the running version's folder), data }.
 * opts.fetch replaces global fetch in tests only; there is no setting or variable that changes a URL.
 */
export function createUpdates(paths, store, opts = {}) {
  const fetchFn = opts.fetch || globalThis.fetch;
  const now = opts.now || (() => Date.now());
  const appKey = readPublicKey(fs.readFileSync(path.join(paths.version, 'keys', 'update.pub'), 'utf8'));
  const rulesKey = readPublicKey(fs.readFileSync(path.join(paths.version, 'keys', 'rules.pub'), 'utf8'));
  const info = JSON.parse(fs.readFileSync(path.join(paths.version, 'VERSION.json'), 'utf8'));
  const components = JSON.parse(fs.readFileSync(path.join(paths.version, 'components.json'), 'utf8'));
  const rulesRoot = path.join(paths.data, 'rules');

  // Fetches one fixed address with this app's User-Agent and returns its body as JSON, text or bytes; refuses a body
  // over max bytes or a failed answer.
  async function get(url, max, type) {
    const res = await fetchFn(url, {
      redirect: 'follow',
      headers: { 'User-Agent': 'Amazing3D-web/' + info.version, Accept: type === 'json' ? 'application/json' : '*/*' },
    });
    if (!res.ok) throw new Error('could not fetch ' + url + ' (HTTP ' + res.status + ')');
    const len = Number(res.headers.get('content-length') || 0);
    if (len > max) throw new Error(url + ' is larger than expected');
    const buf = Buffer.from(await res.arrayBuffer());
    if (buf.length > max) throw new Error(url + ' is larger than expected');
    return type === 'json' ? JSON.parse(buf.toString('utf8')) : type === 'text' ? buf.toString('utf8') : buf;
  }

  /** The rules version in use: an installed newer pack, else the one this version carries. */
  function activeRules() {
    const s = store.read('settings.json', {});
    if (
      s.rules &&
      parse(s.rules) &&
      compare(s.rules, info.rules) > 0 &&
      fs.existsSync(path.join(rulesRoot, 'v' + s.rules, 'amazing3d', 'rules.json'))
    )
      return { version: s.rules, dir: path.join(rulesRoot, 'v' + s.rules, 'amazing3d') };
    return { version: info.rules, dir: path.join(paths.version, 'amazing3d') };
  }

  /** The components in use now, for the scan: this version's own list plus the engine of the active rules. */
  function inventory() {
    const list = components.components.map((c) => Object.assign({ in: 'app' }, c));
    const rules = activeRules();
    try {
      const src = JSON.parse(fs.readFileSync(path.join(rules.dir, 'source.json'), 'utf8'));
      const m = /^three (\d+\.\d+\.\d+)$/.exec(String((src.engine && src.engine.upstream) || ''));
      if (m) {
        const i = list.findIndex((c) => c.name === 'three');
        const row = {
          name: 'three',
          version: m[1],
          purl: 'pkg:npm/three@' + m[1],
          in: 'rules',
          what: 'the 3D engine inside the rules pack (amazing3d.js)',
        };
        if (i >= 0) list[i] = row;
        else list.push(row);
      }
    } catch {
      /* no source.json: keep the app's own list */
    }
    return list;
  }

  // Reads the signed app feed and returns the app's update item: the newest version, whether it is newer, its notes and
  // whether a scan made it required.
  async function checkApp() {
    const feed = await get(URLS.feed, MB, 'json');
    const latest = String(feed.version || '');
    if (!parse(latest)) throw new Error('the update feed names no version');
    const item = {
      id: 'app',
      name: 'Amazing3D web edition',
      installed: info.version,
      latest,
      newer: compare(latest, info.version) > 0,
    };
    if (item.newer) {
      const n = checkNotes(feed.notes, feed.notes_sig, latest, appKey);
      if (!n.ok) throw new Error(n.reason);
      item.notes = n.text;
      item.size = Number(feed.size) || null;
    }
    return item;
  }

  // Finds the newest plain vX.Y.Z rules release and returns its update item, with its notes read from the tag.
  async function checkRules() {
    const list = await get(URLS.releases, 4 * MB, 'json');
    const tags = (Array.isArray(list) ? list : [])
      .filter((r) => !r.draft && /^v\d+\.\d+\.\d+$/.test(String(r.tag_name)))
      .map((r) => r.tag_name.slice(1));
    const latest = tags.sort((a, b) => compare(b, a))[0];
    const installed = activeRules().version;
    const item = {
      id: 'rules',
      name: 'Amazing3D rules pack',
      installed,
      latest: latest || null,
      newer: !!latest && compare(latest, installed) > 0,
    };
    // a new major version of the rules changes the layout the studio reads: it comes with a new app, never alone
    if (item.newer && parse(latest)[0] !== parse(info.rules)[0]) {
      item.newer = false;
      item.note = 'Rules ' + latest + ' needs a newer Amazing3D app; it comes with the app update.';
    }
    if (item.newer) item.notes = await rulesNotes(latest);
    return item;
  }

  /** A rules release's notes, trusted only through its signed SHA256SUMS. */
  async function rulesNotes(v) {
    const sums = await signedSums(v);
    const notes = await get(URLS.rulesNotes(v), MB, 'buf');
    if (sums.get('RELEASE-NOTES.md') !== sha(notes))
      throw new Error('the rules notes do not match the signed SHA256SUMS');
    const text = notes.toString('utf8');
    const at = text.indexOf('## ' + v);
    const part = at >= 0 ? text.slice(at).split(/\n## /)[0] : text.slice(0, 2000);
    return 'Amazing3D rules ' + v + '\n\n' + part.replace(/^## [^\n]*\n/, '').trim();
  }

  // Downloads a rules release's SHA256SUMS and its signature, checks the signature with the rules key and returns the
  // parsed sums.
  async function signedSums(v) {
    const text = await get(URLS.rulesAsset(v, 'SHA256SUMS'), 2 * MB, 'buf');
    const sig = await get(URLS.rulesAsset(v, 'SHA256SUMS.sig'), 64 * 1024, 'text');
    const r = verify(text, sig, rulesKey);
    if (!r.ok) throw new Error('the rules SHA256SUMS is not signed by the rules key (' + r.reason + ')');
    return parseSums(text.toString('utf8'));
  }

  /** Every update source, with Later choices and the last scan applied. Never throws: a failed source carries error. */
  async function check() {
    const s = store.read('settings.json', {});
    const later = s.later || {};
    const scan = store.read('scan.json', null);
    const items = [];
    for (const [id, fn] of [
      ['app', checkApp],
      ['rules', checkRules],
    ]) {
      try {
        items.push(await fn());
      } catch (err) {
        items.push({ id, name: id === 'app' ? 'Amazing3D web edition' : 'Amazing3D rules pack', error: err.message });
      }
    }
    for (const it of items) {
      it.required = !!(it.newer && scan && scan.findings && scan.findings.some((f) => f.in === it.id));
      const l = later[it.id];
      it.deferred = !!(
        it.newer &&
        l &&
        (it.required ? now() < l.until : l.version && compare(l.version, it.latest) >= 0)
      );
    }
    store.write('updates.json', { at: new Date(now()).toISOString(), items });
    s.lastCheck = now();
    store.write('settings.json', s);
    return items;
  }

  // Puts the offer of one version aside until tomorrow (Later), only for the version the last check offered.
  function later(id, version) {
    const s = store.read('settings.json', {});
    s.later = s.later || {};
    const cached = (store.read('updates.json', { items: [] }).items || []).find((i) => i.id === id);
    if (!cached || !cached.newer || cached.latest !== version)
      throw Object.assign(new Error('nothing newer to put off'), { status: 400 });
    // a required update comes back the next day; any other stays quiet until a newer version is out
    s.later[id] = cached.required ? { version, until: now() + DAY } : { version };
    store.write('settings.json', s);
  }

  // one install at a time: two at once would write the same incoming folder
  let busy = false;
  const oneAtATime =
    (fn) =>
    async (...a) => {
      if (busy) throw Object.assign(new Error('an install is already running: wait for it to finish'), { status: 409 });
      busy = true;
      try {
        return await fn(...a);
      } finally {
        busy = false;
      }
    };

  // Installs the newest app version: downloads the package and its signature, checks both, unpacks it beside the
  // current one and makes it current for the launcher's restart.
  async function installApp(version) {
    const item = await checkApp();
    if (!item.newer || item.latest !== version)
      throw Object.assign(new Error('that version is not the newest, or not newer than this one'), { status: 409 });
    const pkg = await get(URLS.appPackage(version), 300 * MB, 'buf');
    const sig = await get(URLS.appPackage(version) + '.sig', 64 * 1024, 'text');
    const v = verify(pkg, sig, appKey);
    if (!v.ok) throw new Error('the package is not signed by the update key (' + v.reason + '): nothing was installed');
    const prefix = 'amazing3d-web/versions/' + version + '/';
    const files = readTarGz(pkg)
      .filter((f) => f.path.startsWith(prefix))
      .map((f) => ({ path: f.path.slice(prefix.length), data: f.data }));
    if (!files.length) throw new Error('the package does not hold version ' + version + ': nothing was installed');
    const byPath = new Map(files.map((f) => [f.path, f.data]));
    const vinfo = JSON.parse((byPath.get('VERSION.json') || '{}').toString('utf8'));
    if (vinfo.version !== version)
      throw new Error('the package holds version ' + vinfo.version + ', not ' + version + ': nothing was installed');
    const sums = parseSums((byPath.get('SHA256SUMS') || '').toString('utf8'));
    for (const f of files)
      if (f.path !== 'SHA256SUMS' && sums.get(f.path) !== sha(f.data))
        throw new Error(f.path + ' is not in, or does not match, the package SHA256SUMS: nothing was installed');
    if (files.length - 1 !== sums.size)
      throw new Error('the package is missing files its SHA256SUMS lists: nothing was installed');
    const dest = path.join(paths.install, 'versions', version);
    const tmp = dest + '.incoming-' + process.pid;
    fs.rmSync(tmp, { recursive: true, force: true });
    for (const f of files) {
      const p = path.join(tmp, f.path);
      fs.mkdirSync(path.dirname(p), { recursive: true });
      fs.writeFileSync(p, f.data);
    }
    fs.rmSync(dest, { recursive: true, force: true });
    fs.renameSync(tmp, dest);
    setCurrent(version, info.version);
    store.audit('update-installed', { from: info.version, to: version });
    return { installed: version, restart: true };
  }

  // Writes current.json (the version the launcher starts, and the one before it) in one atomic rename.
  function setCurrent(version, previous) {
    const file = path.join(paths.install, 'current.json');
    const t = file + '.' + process.pid + '.tmp';
    fs.writeFileSync(t, JSON.stringify({ version, previous, at: new Date(now()).toISOString() }, null, 1) + '\n');
    fs.renameSync(t, file);
  }

  // Returns the earlier app version still kept on disk that a roll back would start, or null when there is none.
  function rollbackTarget() {
    try {
      const c = JSON.parse(fs.readFileSync(path.join(paths.install, 'current.json'), 'utf8'));
      if (
        c.previous &&
        parse(c.previous) &&
        fs.existsSync(path.join(paths.install, 'versions', c.previous, 'VERSION.json'))
      )
        return c.previous;
    } catch {
      /* none */
    }
    return null;
  }

  // Makes the kept earlier version current again and records the roll back in the audit log.
  function rollback() {
    const to = rollbackTarget();
    if (!to) throw Object.assign(new Error('there is no earlier version kept to go back to'), { status: 409 });
    setCurrent(to, info.version);
    store.audit('rolled-back', { from: info.version, to });
    return { installed: to, restart: true };
  }

  // Installs the newest rules release: checks its signed sums, unpacks the tag's archive, checks every file against the
  // sums, then swaps the rules folder, keeping the old one for a roll back.
  async function installRules(version) {
    const item = await checkRules();
    if (!item.newer || item.latest !== version)
      throw Object.assign(new Error('that rules version is not the newest, or not newer than the one in use'), {
        status: 409,
      });
    const sums = await signedSums(version);
    const archive = await get(URLS.rulesArchive(version), 200 * MB, 'buf');
    const entries = readTarGz(archive);
    const top = (entries[0] && entries[0].path.split('/')[0]) || '';
    const files = entries
      .filter((e) => e.path.startsWith(top + '/amazing3d/'))
      .map((e) => ({ path: e.path.slice(top.length + 1), data: e.data }));
    const want = [...sums.keys()].filter((p) => p.startsWith('amazing3d/'));
    if (!want.length || files.length !== want.length)
      throw new Error(
        'the rules archive does not hold exactly the amazing3d/ files its signed SHA256SUMS lists: nothing was installed',
      );
    for (const f of files)
      if (sums.get(f.path) !== sha(f.data))
        throw new Error(f.path + ' does not match the signed SHA256SUMS: nothing was installed');
    const dest = path.join(rulesRoot, 'v' + version);
    const tmp = dest + '.incoming-' + process.pid;
    fs.rmSync(tmp, { recursive: true, force: true });
    for (const f of files) {
      const p = path.join(tmp, f.path);
      fs.mkdirSync(path.dirname(p), { recursive: true });
      fs.writeFileSync(p, f.data);
    }
    fs.rmSync(dest, { recursive: true, force: true });
    fs.renameSync(tmp, dest);
    const s = store.read('settings.json', {});
    const from = activeRules().version;
    s.rules = version;
    s.rulesPrevious = from;
    store.write('settings.json', s);
    store.audit('rules-installed', { from, to: version });
    return { installed: version, restart: false };
  }

  /** The last check, without what it found for a version no longer installed (after an update or a roll back, the
   * old list would offer the version now running). */
  function lastCheck() {
    const u = store.read('updates.json', null);
    if (!u || !Array.isArray(u.items)) return u;
    const running = { app: info.version, rules: activeRules().version };
    return Object.assign({}, u, {
      items: u.items.filter(
        (i) => !Object.hasOwn(running, i.id) || i.installed == null || i.installed === running[i.id],
      ),
    });
  }

  /** The rules version Roll back would return to (the one in use before the last rules install), or null. */
  function rulesRollbackTarget() {
    const s = store.read('settings.json', {});
    const prev = s.rulesPrevious;
    if (!prev || !parse(prev) || activeRules().version === prev) return null;
    if (prev === info.rules || fs.existsSync(path.join(rulesRoot, 'v' + prev, 'amazing3d', 'rules.json'))) return prev;
    return null;
  }

  /** Goes back to the rules pack in use before the last install; the newer one stays on disk and is offered again. */
  function rollbackRules() {
    const to = rulesRollbackTarget();
    if (!to) throw Object.assign(new Error('there is no earlier rules pack to go back to'), { status: 409 });
    const s = store.read('settings.json', {});
    const from = activeRules().version;
    if (to === info.rules) delete s.rules;
    else s.rules = to;
    s.rulesPrevious = from;
    if (s.later) delete s.later.rules;
    store.write('settings.json', s);
    store.audit('rules-rolled-back', { from, to });
    return { installed: to, restart: false };
  }

  /** The weekly scan: OSV.dev for every component, nodejs.org for the server's own Node. Saves and returns
   *  scan.json. */
  async function scan() {
    const list = inventory().filter((c) => c.purl);
    const findings = [];
    const notices = [];
    const errors = [];
    try {
      const res = await fetchFn(URLS.osv, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'User-Agent': 'Amazing3D-web/' + info.version },
        body: JSON.stringify({ queries: list.map((c) => ({ package: { purl: c.purl } })) }),
      });
      if (!res.ok) throw new Error('OSV.dev answered HTTP ' + res.status);
      const body = await res.json();
      const results = Array.isArray(body.results) ? body.results : [];
      for (let i = 0; i < list.length; i++) {
        for (const v of ((results[i] || {}).vulns || []).slice(0, 20)) {
          let summary = '';
          let fixed = '';
          let kind = '';
          try {
            const d = await (
              await fetchFn(URLS.osvVuln(v.id), { headers: { 'User-Agent': 'Amazing3D-web/' + info.version } })
            ).json();
            summary = String(d.summary || d.details || '').slice(0, 300);
            kind = noticeKind(d);
            for (const a of d.affected || [])
              for (const r of a.ranges || []) for (const e of r.events || []) if (e.fixed) fixed = String(e.fixed);
          } catch {
            /* the id and link still show */
          }
          (kind ? notices : findings).push({
            ...(kind ? { kind } : {}),
            in: list[i].in,
            component: list[i].name,
            version: list[i].version,
            id: String(v.id),
            summary,
            fixed,
            link: URLS.osvPage(v.id),
            source: 'OSV.dev',
          });
        }
      }
    } catch (err) {
      errors.push('OSV.dev: ' + err.message);
    }
    let node = { running: process.version };
    try {
      const rel = await get(URLS.node, 4 * MB, 'json');
      const major = process.versions.node.split('.')[0];
      const same = rel.filter((r) => String(r.version).startsWith('v' + major + '.'));
      const newerSecurity = same
        .filter((r) => r.security && compare(r.version, process.version) > 0)
        .sort((a, b) => compare(b.version, a.version))[0];
      const newest = same.sort((a, b) => compare(b.version, a.version))[0];
      node = {
        running: process.version,
        newest: newest ? newest.version : null,
        lts: newest ? newest.lts : null,
        security: newerSecurity ? newerSecurity.version : null,
      };
      if (newerSecurity)
        findings.push({
          in: 'host',
          component: 'Node.js',
          version: process.version,
          id: 'node-security-release',
          summary:
            'Node.js ' +
            newerSecurity.version +
            " is a security release for this server's Node line. Update Node on the server, then restart Amazing3D.",
          fixed: newest.version,
          link: 'https://nodejs.org/en/blog/vulnerability',
          source: 'nodejs.org',
        });
      if (!newest)
        findings.push({
          in: 'host',
          component: 'Node.js',
          version: process.version,
          id: 'node-line-unknown',
          summary:
            "This Node line is no longer in Node.js's release list. Move the server to a current LTS line (22 or newer).",
          fixed: '',
          link: 'https://nodejs.org/en/about/previous-releases',
          source: 'nodejs.org',
        });
    } catch (err) {
      errors.push('nodejs.org: ' + err.message);
    }
    const status = errors.length && !findings.length ? 'unknown' : findings.length ? 'at-risk' : 'ok';
    const result = {
      at: new Date(now()).toISOString(),
      status,
      findings,
      notices,
      errors,
      node,
      components: inventory(),
    };
    store.write('scan.json', result);
    store.audit('security-scan', { status, findings: findings.length });
    return result;
  }

  return {
    info,
    activeRules,
    inventory,
    check,
    later,
    installApp: oneAtATime(installApp),
    installRules: oneAtATime(installRules),
    rollback,
    rollbackTarget,
    rollbackRules,
    rulesRollbackTarget,
    scan,
    lastScan: () => store.read('scan.json', null),
    lastCheck,
  };
}
