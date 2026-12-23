// app/web/server.mjs - the Amazing3D web edition: the studio on your own server, for one owner, with signed updates,
// a weekly security scan and a roll back. Node 22 or newer, no packages. Started by ../../start.mjs (the launcher,
// which restarts it after an update); see app/web/INSTALL.md.
//
// Settings (environment):
//   A3D_HOST        where to listen (default 127.0.0.1). Anything but loopback needs A3D_PUBLIC_URL on https.
//   A3D_PORT        port (default 8380)
//   A3D_PUBLIC_URL  the https address people use (behind your reverse proxy); turns on Secure cookies and HSTS
//   A3D_TRUST_PROXY 1 to take the client address from X-Forwarded-For (only behind your own proxy)
//   A3D_DATA        the data folder (default <install>/data): owner, settings, audit log, scans, rules packs, project
// The project (your library and models) is <data>/project/assets/models/library.json and the files beside it.
// Flow: createApp() builds the stores, sign-in, updates and project for one install and returns its request handler;
// handle() answers files and pages, api() the /app/api/ routes, and tick() runs the daily check and weekly scan when
// due; started directly, it listens on the configured address.
// Works with: lib/auth.mjs, lib/http.mjs, lib/project.mjs, lib/store.mjs, lib/updates.mjs, lib/studio.mjs,
// launcher/start.mjs (restarts it), ../shell/ (the bar it serves).
import fs from 'node:fs';
import fsp from 'node:fs/promises';
import http from 'node:http';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createAuth } from './lib/auth.mjs';
import { STUDIO_CSP, TYPES, WORKER_CSP, cookies, ext, json, readBody, readJson, send } from './lib/http.mjs';
import { createProject, uploadKey, MAX_MODEL } from './lib/project.mjs';
import { createStore } from './lib/store.mjs';
import { createUpdates } from './lib/updates.mjs';
import { studioFile, modelFile, EMPTY_LIBRARY } from './lib/studio.mjs';

// This version's own folder, the time units for the check and scan timers, and the addresses that count as this machine
// (no HTTPS needed there).
const VERSION_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const HOUR = 60 * 60 * 1000;
const DAY = 24 * HOUR;
const WEEK = 7 * DAY;
const LOOPBACK = new Set(['127.0.0.1', '::1', 'localhost']);

// Builds the web edition for one install from opts (env, install folder, fetch and clock for the tests) and returns {
// handle, close } and its parts.
export function createApp(opts = {}) {
  const env = opts.env || process.env;
  const install = opts.install || path.resolve(VERSION_DIR, '..', '..');
  const data = path.resolve(env.A3D_DATA || path.join(install, 'data'));
  const publicUrl = env.A3D_PUBLIC_URL ? new URL(env.A3D_PUBLIC_URL) : null;
  if (publicUrl && publicUrl.protocol !== 'https:' && !LOOPBACK.has(publicUrl.hostname))
    throw new Error('A3D_PUBLIC_URL must be an https address');
  const secure = !!publicUrl && publicUrl.protocol === 'https:';
  const store = createStore(data);
  const auth = createAuth(store, opts.log || console.log);
  const updates = createUpdates({ install, version: VERSION_DIR, data }, store, { fetch: opts.fetch, now: opts.now });
  const project = path.join(data, 'project');
  const proj = createProject(project, store);
  proj.cleanUp();
  const onRestart = opts.onRestart || (() => setTimeout(() => process.exit(75), 300));

  // behind the owner's own proxy, the address that proxy saw is the LAST one in X-Forwarded-For: earlier ones are
  // whatever the client sent, and would let anyone pick a fresh address for every guess
  const ipOf = (req) =>
    (env.A3D_TRUST_PROXY === '1' && req.headers['x-forwarded-for']
      ? String(req.headers['x-forwarded-for']).split(',').pop().trim()
      : req.socket.remoteAddress) || '?';
  const sidCookie = (sid, maxAge) =>
    'a3d_sid=' + sid + '; Path=/; HttpOnly; SameSite=Strict; Max-Age=' + maxAge + (secure ? '; Secure' : '');

  // True when a request has no Origin or an Origin of this site, the second guard on every POST after the CSRF token.
  function originOk(req) {
    const o = req.headers.origin;
    if (!o) return true;
    if (publicUrl) return o === publicUrl.origin;
    return o === 'http://' + req.headers.host || o === 'https://' + req.headers.host;
  }

  // Answers one file from disk with its type and the security headers, or 404 when it is missing.
  async function file(res, ctx, f, extra) {
    let body;
    try {
      body = await fsp.readFile(f);
    } catch {
      return send(res, ctx, 404, TYPES.txt, 'Not found');
    }
    send(res, ctx, 200, TYPES[ext(f)] || 'application/octet-stream', body, extra);
  }

  // Returns the owner's switches for the daily check and weekly scan and when the last check ran.
  function settingsView() {
    const s = store.read('settings.json', {});
    return { autoCheck: s.autoCheck !== false, autoScan: s.autoScan !== false, lastCheck: s.lastCheck || null };
  }

  // Returns everything the bar shows for a signed-in owner: versions, updates, the last scan, the Bin and the switches.
  function state(sess) {
    return {
      edition: 'web',
      user: sess.user,
      csrf: sess.csrf,
      version: updates.info.version,
      rules: updates.activeRules().version,
      hasCode: auth.hasCode(),
      settings: settingsView(),
      updates: updates.lastCheck(),
      scan: updates.lastScan(),
      rollback: updates.rollbackTarget(),
      rulesRollback: updates.rulesRollbackTarget(),
      models: {
        folder: proj.models,
        categories: proj.library().categories.map((c) => ({ id: c.id, name: c.name })),
        count: proj.library().items.length,
      },
    };
  }

  // Answers one /app/api/ route: setup and sign-in open to all, the rest only with a session, its CSRF token and this
  // site's Origin.
  async function api(req, res, ctx, p, sess) {
    const ip = ipOf(req);
    if (req.method === 'POST' && p === '/app/api/setup') {
      const b = await readJson(req);
      const sid = await auth.setup(b, ip);
      return json(res, ctx, 200, { ok: true }, { 'Set-Cookie': sidCookie(sid, 43200) });
    }
    if (req.method === 'POST' && p === '/app/api/login') {
      const b = await readJson(req);
      const sid = await auth.login(b, ip);
      return json(res, ctx, 200, { ok: true }, { 'Set-Cookie': sidCookie(sid, 43200) });
    }
    if (!sess) return json(res, ctx, 401, { error: 'sign in first' });
    if (req.method === 'GET' && p === '/app/api/state') return json(res, ctx, 200, state(sess));
    if (req.method === 'GET' && p === '/app/api/audit') return json(res, ctx, 200, { audit: store.auditTail(100) });
    if (req.method !== 'POST') return json(res, ctx, 405, { error: 'method not allowed' });
    if (req.headers['x-a3d-csrf'] !== sess.csrf)
      return json(res, ctx, 403, { error: 'refresh the page and try again' });
    // a model file: the raw bytes, up to 200 MB, checked to be a real .glb before it is kept
    if (p === '/app/api/models/upload') {
      if (String(req.headers['content-type'] || '') !== 'application/octet-stream')
        return json(res, ctx, 415, { error: 'send the file as application/octet-stream' });
      const slot = new URL(req.url, 'http://x').searchParams.get('slot') || '';
      const buf = await readBody(req, MAX_MODEL);
      return json(res, ctx, 200, proj.upload(uploadKey(ctx.sid), slot, buf));
    }
    const b = await readJson(req);
    switch (p) {
      case '/app/api/logout':
        auth.logout(ctx.sid);
        return json(res, ctx, 200, { ok: true }, { 'Set-Cookie': sidCookie('', 0) });
      case '/app/api/updates/check':
        await updates.check();
        return json(res, ctx, 200, state(sess));
      case '/app/api/updates/later':
        updates.later(String(b.id), String(b.version));
        return json(res, ctx, 200, state(sess));
      case '/app/api/updates/install': {
        await auth.confirm(b, ip);
        const id = String(b.id);
        const v = String(b.version);
        const r = id === 'app' ? await updates.installApp(v) : id === 'rules' ? await updates.installRules(v) : null;
        if (!r) return json(res, ctx, 400, { error: 'unknown update' });
        json(res, ctx, 200, Object.assign({ ok: true }, r));
        if (r.restart) onRestart();
        return;
      }
      case '/app/api/updates/rollback': {
        await auth.confirm(b, ip);
        const r = updates.rollback();
        json(res, ctx, 200, Object.assign({ ok: true }, r));
        onRestart();
        return;
      }
      case '/app/api/security/scan':
        await updates.scan();
        await updates.check();
        return json(res, ctx, 200, state(sess));
      case '/app/api/settings': {
        const s = store.read('settings.json', {});
        if (typeof b.autoCheck === 'boolean') s.autoCheck = b.autoCheck;
        if (typeof b.autoScan === 'boolean') s.autoScan = b.autoScan;
        store.write('settings.json', s);
        store.audit('settings', { autoCheck: s.autoCheck !== false, autoScan: s.autoScan !== false });
        return json(res, ctx, 200, state(sess));
      }
      // a new authenticator: the password (and the current code, if one is set) first; the secret is the one this
      // server made for this session, never one the page sends
      case '/app/api/code/start':
        await auth.confirm(b, ip);
        return json(res, ctx, 200, { secret: auth.startCode(sess) });
      case '/app/api/code/set':
        auth.setCode(sess, String(b.code));
        return json(res, ctx, 200, state(sess));
      case '/app/api/code/clear':
        await auth.confirm(b, ip);
        auth.clearCode();
        return json(res, ctx, 200, state(sess));
      case '/app/api/models/add': {
        const it = proj.add(uploadKey(ctx.sid), b);
        return json(res, ctx, 200, Object.assign(state(sess), { added: { id: it.id, name: it.name } }));
      }
      case '/app/api/rules/rollback': {
        await auth.confirm(b, ip);
        updates.rollbackRules();
        return json(res, ctx, 200, state(sess));
      }
      case '/app/api/password':
        await auth.changePassword(b, ip, ctx.sid);
        return json(res, ctx, 200, state(sess));
      default:
        return json(res, ctx, 404, { error: 'not found' });
    }
  }

  /** The studio's Bin, as the Harness Kit's Admin answers it: the session call hands back this session's CSRF token,
   * and every other call must carry it as its bearer token (and come from this site, checked above). */
  async function bin(req, res, ctx, p, sess) {
    if (req.method !== 'POST') return json(res, ctx, 405, { message: 'method not allowed' });
    if (!sess) return json(res, ctx, 401, { message: 'sign in first' });
    if (p === '/api/admin/amazing3d/bin/session') return json(res, ctx, 200, { accessToken: sess.csrf });
    if (String(req.headers.authorization || '') !== 'Bearer ' + sess.csrf)
      return json(res, ctx, 401, { message: 'refresh the page' });
    const b = await readJson(req);
    const id = String(b.id || '');
    if (p === '/api/admin/amazing3d/bin/delete') proj.binPut(id);
    else if (p === '/api/admin/amazing3d/bin/restore') proj.binRestore(id);
    else if (p !== '/api/admin/amazing3d/bin') return json(res, ctx, 404, { message: 'not found' });
    return json(res, ctx, 200, { bin: proj.binRows() });
  }

  // Answers one request: the API, the sign-in pages, the bar and the studio's files, each with the security headers.
  async function handle(req, res) {
    const ctx = { secure, method: req.method };
    // a malformed address (a bad %-escape) is answered, never thrown: an unanswered throw here would stop the server
    let p;
    try {
      p = decodeURIComponent(new URL(req.url, 'http://x').pathname);
    } catch {
      return send(res, ctx, 400, TYPES.txt, 'Bad request');
    }
    const sid = cookies(req).a3d_sid;
    const sess = auth.session(sid);
    ctx.sid = sid;
    try {
      if (p.includes('\0')) return send(res, ctx, 400, TYPES.txt, 'Bad request');
      if (req.method === 'POST' && !originOk(req)) return json(res, ctx, 403, { error: 'wrong origin' });
      if (p.startsWith('/app/api/')) return await api(req, res, ctx, p, sess);
      if (p.startsWith('/api/admin/amazing3d/bin')) return await bin(req, res, ctx, p, sess);
      if (req.method !== 'GET' && req.method !== 'HEAD') return send(res, ctx, 405, TYPES.txt, 'Method not allowed');
      // the sign-in pages and their own files are open; everything else needs the owner signed in
      const page = /^\/app\/pages\/([a-z-]+\.(?:html|js|css))$/.exec(p);
      if (page) return await file(res, ctx, path.join(VERSION_DIR, 'web', 'pages', page[1]));
      if (p === '/app/shell/shell.css') return await file(res, ctx, path.join(VERSION_DIR, 'shell', 'shell.css'));
      if (!sess) {
        const to = auth.needsSetup() ? '/app/pages/setup.html' : '/app/pages/login.html';
        if (p === '/' || p.startsWith('/amazing3d')) {
          res.writeHead(302, { Location: to, 'Cache-Control': 'no-store' });
          return res.end();
        }
        return send(res, ctx, 401, TYPES.txt, 'Sign in first');
      }
      if (p === '/') return await file(res, ctx, path.join(VERSION_DIR, 'shell', 'index.html'));
      const shell = /^\/app\/shell\/([a-z-]+\.(?:js|css|svg))$/.exec(p);
      if (shell) {
        const extra = shell[1] === 'tiers-worker.js' ? { 'Content-Security-Policy': WORKER_CSP } : undefined;
        return await file(res, ctx, path.join(VERSION_DIR, 'shell', shell[1]), extra);
      }
      if (p === '/amazing3d') {
        res.writeHead(302, { Location: '/amazing3d/' });
        return res.end();
      }
      // the free shelf of outside models is not part of Amazing3D (HOW-TO-ADD.md): an empty catalogue, so the studio
      // says 0
      if (p === '/amazing3d/polyhaven.json')
        return send(res, ctx, 200, TYPES.json, JSON.stringify({ version: 1, items: [] }), {
          'Cache-Control': 'no-store',
          'Content-Security-Policy': STUDIO_CSP,
          'X-Frame-Options': 'SAMEORIGIN',
        });
      if (p === '/amazing3d/library.json') {
        let body;
        try {
          body = await fsp.readFile(path.join(project, 'assets', 'models', 'library.json'));
        } catch {
          body = Buffer.from(JSON.stringify(EMPTY_LIBRARY));
        }
        return send(res, ctx, 200, TYPES.json, body, {
          'Cache-Control': 'no-store',
          'Content-Security-Policy': STUDIO_CSP,
          'X-Frame-Options': 'SAMEORIGIN',
        });
      }
      if (p.startsWith('/assets/models/')) {
        const f = modelFile(project, p);
        if (!f) return send(res, ctx, 404, TYPES.txt, 'Not found');
        // a link inside the models folder must not lead out of it
        try {
          if (!fs.realpathSync(f).startsWith(fs.realpathSync(path.join(project, 'assets', 'models')) + path.sep))
            return send(res, ctx, 404, TYPES.txt, 'Not found');
        } catch {
          return send(res, ctx, 404, TYPES.txt, 'Not found');
        }
        return await file(res, ctx, f, {
          'Cache-Control': 'no-store',
          'Content-Security-Policy': STUDIO_CSP,
          'X-Frame-Options': 'SAMEORIGIN',
        });
      }
      if (p.startsWith('/amazing3d/')) {
        const f = studioFile(updates.activeRules().dir, p);
        if (!f) return send(res, ctx, 404, TYPES.txt, 'Not found');
        return await file(res, ctx, f, { 'Content-Security-Policy': STUDIO_CSP, 'X-Frame-Options': 'SAMEORIGIN' });
      }
      return send(res, ctx, 404, TYPES.txt, 'Not found');
    } catch (err) {
      const status = err.status || 500;
      if (status === 500) console.error('[amazing3d-web]', (err && err.stack) || err);
      if (res.headersSent) return res.end();
      if (p.startsWith('/app/api/'))
        return json(res, ctx, status, {
          error:
            status === 500 ? (sess ? 'something went wrong: ' + err.message : 'something went wrong') : err.message,
        });
      return send(res, ctx, status, TYPES.txt, status === 500 ? 'Something went wrong' : err.message);
    }
  }

  /** Daily update check and weekly scan, when switched on (both are, until the owner turns them off). */
  async function tick() {
    const s = settingsView();
    const t = (opts.now || Date.now)();
    try {
      if (s.autoScan) {
        const last = updates.lastScan();
        if (!last || t - Date.parse(last.at) >= WEEK) await updates.scan();
      }
    } catch (err) {
      console.error('[amazing3d-web] scan: ' + err.message);
    }
    try {
      if (s.autoCheck && (!s.lastCheck || t - s.lastCheck >= DAY)) await updates.check();
    } catch (err) {
      console.error('[amazing3d-web] update check: ' + err.message);
    }
  }

  return { handle, tick, store, auth, updates, data };
}

const isMain = process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url);
if (isMain) {
  const host = process.env.A3D_HOST || '127.0.0.1';
  const port = Number(process.env.A3D_PORT || 8380);
  if (!LOOPBACK.has(host) && !(process.env.A3D_PUBLIC_URL || '').startsWith('https://')) {
    console.error(
      'Amazing3D web edition: listening on ' +
        host +
        ' needs A3D_PUBLIC_URL set to your https address. Put it behind a reverse proxy with TLS (INSTALL.md).',
    );
    process.exit(2);
  }
  const app = createApp();
  const server = http.createServer((req, res) => {
    app.handle(req, res).catch((err) => {
      console.error('[amazing3d-web]', (err && err.stack) || err);
      try {
        res.destroy();
      } catch {
        /* gone */
      }
    });
  });
  server.headersTimeout = 20000;
  server.requestTimeout = 5 * 60000; // a 200 MB model upload on a slow line
  server.listen(port, host, () =>
    console.log(
      'Amazing3D web edition ' +
        app.updates.info.version +
        ' on http://' +
        host +
        ':' +
        port +
        ' (data ' +
        app.data +
        ')',
    ),
  );
  setTimeout(() => app.tick(), 60 * 1000);
  setInterval(() => app.tick(), HOUR).unref();
}
