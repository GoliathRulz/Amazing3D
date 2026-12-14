// app/web/lib/auth.mjs - one owner account for a self-hosted Amazing3D.
//
// FIRST RUN. With no owner yet, the server prints a one-time setup code on its own console. The setup page needs that
// code, so a stranger who finds a fresh install first cannot claim it; the code changes on every start and is gone once
// used. Passwords: at least 12 characters, kept as scrypt (N 2^15, r 8, p 1) with a random salt.
// SIGN-IN. A session is a random id in an HttpOnly, SameSite=Strict cookie (Secure behind HTTPS), 12 hours at most, held
// in memory (a restart signs everyone out). Every POST needs the session's CSRF token in X-A3D-CSRF and, when the browser
// sends one, an Origin of this site. Five wrong tries from one address lock it out for 15 minutes.
// SENSITIVE STEPS (install an update, roll back, change the authenticator) ask for the password again, and the
// authenticator code when one is set. A code is never accepted twice.
import crypto from 'node:crypto';
import * as totp from './totp.mjs';

const SESSION_MS = 12 * 60 * 60 * 1000;
const LOCK_MS = 15 * 60 * 1000;
const MAX_FAILS = 5;
const SCRYPT = { N: 1 << 15, r: 8, p: 1, maxmem: 64 * 1024 * 1024 };
const USER = /^[A-Za-z0-9._-]{3,40}$/;

const hashPassword = (pw, salt = crypto.randomBytes(16)) => ({ salt: salt.toString('base64'), hash: crypto.scryptSync(pw, salt, 32, SCRYPT).toString('base64') });
const samePassword = (pw, rec) => crypto.timingSafeEqual(crypto.scryptSync(String(pw), Buffer.from(rec.salt, 'base64'), 32, SCRYPT), Buffer.from(rec.hash, 'base64'));

export function createAuth(store, log = console.log) {
  const sessions = new Map();
  const fails = new Map();
  let setupCode = null;
  let lastStep = 0;

  const owner = () => store.read('owner.json', null);
  if (!owner()) {
    setupCode = crypto.randomBytes(9).toString('base64url').toUpperCase().replace(/[^A-Z0-9]/g, 'X').slice(0, 12);
    log('\n  Amazing3D web edition: no owner yet. Open the site and use this one-time setup code: ' + setupCode + '\n');
  }

  function throttled(ip) { const f = fails.get(ip); return f && f.count >= MAX_FAILS && Date.now() - f.at < LOCK_MS; }
  function fail(ip) { const f = fails.get(ip) || { count: 0, at: 0 }; if (Date.now() - f.at > LOCK_MS) f.count = 0; f.count += 1; f.at = Date.now(); fails.set(ip, f); }
  function codeOk(o, given) {
    if (!o.totp) return true;
    if (!totp.check(o.totp, given)) return false;
    const step = Math.floor(Date.now() / 30000);
    if (step <= lastStep - 1 && given === o.lastCode) return false;
    if (given === o.lastCode && Math.abs(step - (o.lastStep || 0)) <= 2) return false;
    o.lastCode = String(given); o.lastStep = step; lastStep = step; store.write('owner.json', o);
    return true;
  }

  function newSession(user) {
    const sid = crypto.randomBytes(32).toString('base64url');
    sessions.set(sid, { user, at: Date.now(), csrf: crypto.randomBytes(24).toString('base64url') });
    return sid;
  }

  return {
    needsSetup: () => !owner(),
    setup(body, ip) {
      if (owner()) throw Object.assign(new Error('this site already has an owner'), { status: 409 });
      if (throttled(ip)) throw Object.assign(new Error('too many tries: wait 15 minutes'), { status: 429 });
      const given = String(body.code || '').trim().toUpperCase();
      if (!setupCode || given.length !== setupCode.length || !crypto.timingSafeEqual(Buffer.from(given), Buffer.from(setupCode))) { fail(ip); throw Object.assign(new Error('that setup code is not right: it is printed on the server console'), { status: 403 }); }
      if (!USER.test(String(body.user || ''))) throw Object.assign(new Error('a user name is 3 to 40 letters, digits, dots, dashes or underscores'), { status: 400 });
      if (String(body.password || '').length < 12) throw Object.assign(new Error('the password needs at least 12 characters'), { status: 400 });
      store.write('owner.json', { user: body.user, password: hashPassword(String(body.password)), created: new Date().toISOString() });
      setupCode = null;
      store.audit('setup', { user: body.user, ip });
      return newSession(body.user);
    },
    login(body, ip) {
      if (throttled(ip)) throw Object.assign(new Error('too many tries: wait 15 minutes'), { status: 429 });
      const o = owner();
      const ok = o && String(body.user || '') === o.user && samePassword(String(body.password || ''), o.password) && codeOk(o, body.code);
      if (!ok) { fail(ip); store.audit('sign-in-refused', { ip }); throw Object.assign(new Error('that sign-in is not right'), { status: 403 }); }
      fails.delete(ip);
      store.audit('sign-in', { user: o.user, ip });
      return newSession(o.user);
    },
    /** The session a request carries, or null. */
    session(sid) {
      const s = sid && sessions.get(sid);
      if (!s) return null;
      if (Date.now() - s.at > SESSION_MS) { sessions.delete(sid); return null; }
      return s;
    },
    logout(sid) { sessions.delete(sid); },
    /** The password (and code) again, for a sensitive step. Throws when wrong. */
    confirm(body, ip) {
      if (throttled(ip)) throw Object.assign(new Error('too many tries: wait 15 minutes'), { status: 429 });
      const o = owner();
      if (!o || !samePassword(String(body.password || ''), o.password) || !codeOk(o, body.code)) { fail(ip); store.audit('confirm-refused', { ip }); throw Object.assign(new Error('the password or code is not right'), { status: 403 }); }
    },
    hasCode: () => !!(owner() || {}).totp,
    startCode() { const s = totp.newSecret(); return s; },
    setCode(secret, given) {
      const o = owner();
      if (!/^[A-Z2-7]{32}$/.test(String(secret)) || !totp.check(secret, given)) throw Object.assign(new Error('that code does not match the new secret'), { status: 400 });
      o.totp = secret; o.lastCode = String(given); o.lastStep = Math.floor(Date.now() / 30000); store.write('owner.json', o);
      store.audit('code-on', { user: o.user });
    },
    clearCode() { const o = owner(); delete o.totp; store.write('owner.json', o); store.audit('code-off', { user: o.user }); },
  };
}
