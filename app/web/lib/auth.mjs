// app/web/lib/auth.mjs - one owner account for a self-hosted Amazing3D.
//
// FIRST RUN. With no owner yet, the server prints a one-time setup code on its own console. The setup page needs that
// code, so a stranger who finds a fresh install first cannot claim it; the code changes on every start and is gone once
// used. Passwords: at least 12 characters, kept as scrypt (N 2^15, r 8, p 1) with a random salt.
// SIGN-IN. A session is a random id in an HttpOnly, SameSite=Strict cookie (Secure behind HTTPS), 12 hours at most,
// held in memory (a restart signs everyone out). Every POST needs the session's CSRF token in X-A3D-CSRF and, when the
// browser sends one, an Origin of this site. Five wrong tries from one address lock it out for 15 minutes.
// SENSITIVE STEPS (install an update, roll back, change the authenticator or the password) ask for the password again,
// and the authenticator code when one is set. A code is never accepted twice. A new password signs out every other
// session.
// LOAD. Password checks run off the main thread (async scrypt), two at a time; a crowd of sign-in tries waits its turn
// or is turned away (503), so it cannot stall the server. A wrong user name costs the same time as a wrong password.
// Flow: the server calls createAuth(store); setup() makes the owner with the console's one-time code, login() checks
// the password and the authenticator code and returns a session, session() reads the cookie on every request.
// Works with: store.mjs (owner.json), totp.mjs (authenticator codes), server.mjs (the sign-in and account routes).
import crypto from 'node:crypto';
import * as totp from './totp.mjs';

// How long a session lasts, how long five wrong tries lock an address out, the scrypt cost, and the shape a user name
// must have.
const SESSION_MS = 12 * 60 * 60 * 1000;
const LOCK_MS = 15 * 60 * 1000;
const MAX_FAILS = 5;
const SCRYPT = { N: 1 << 15, r: 8, p: 1, maxmem: 64 * 1024 * 1024 };
const USER = /^[A-Za-z0-9._-]{3,40}$/;

// At most two password checks run at once and twenty wait, so a crowd of sign-in tries cannot stall the server.
const MAX_RUNNING = 2;
const MAX_WAITING = 20;
let running = 0;
const waiting = [];
/** scrypt off the main thread, at most MAX_RUNNING at once. */
async function scrypt(pw, salt) {
  if (running >= MAX_RUNNING) {
    if (waiting.length >= MAX_WAITING)
      throw Object.assign(new Error('the server is busy: try again in a moment'), { status: 503 });
    await new Promise((r) => waiting.push(r));
  }
  running += 1;
  try {
    return await new Promise((ok, no) => crypto.scrypt(pw, salt, 32, SCRYPT, (e, k) => (e ? no(e) : ok(k))));
  } finally {
    running -= 1;
    const next = waiting.shift();
    if (next) next();
  }
}
const hashPassword = async (pw, salt = crypto.randomBytes(16)) => ({
  salt: salt.toString('base64'),
  hash: (await scrypt(pw, salt)).toString('base64'),
});
// A record a wrong user name is checked against, so it costs the same time as a wrong password.
const DUMMY = { salt: Buffer.alloc(16).toString('base64'), hash: Buffer.alloc(32).toString('base64') };
// True when the password matches the record's scrypt hash, compared in constant time; with no record it still spends
// the time and answers false.
async function samePassword(pw, rec) {
  const r = rec || DUMMY;
  const k = await scrypt(String(pw), Buffer.from(r.salt, 'base64'));
  return !!rec && crypto.timingSafeEqual(k, Buffer.from(r.hash, 'base64'));
}

// Builds the owner's sign-in for one store: first-run setup, sign in and out, sessions with their CSRF tokens, and the
// password and authenticator changes.
export function createAuth(store, log = console.log) {
  const sessions = new Map();
  const fails = new Map();
  let setupCode = null;

  const owner = () => store.read('owner.json', null);
  if (!owner()) {
    setupCode = crypto
      .randomBytes(9)
      .toString('base64url')
      .toUpperCase()
      .replace(/[^A-Z0-9]/g, 'X')
      .slice(0, 12);
    log('\n  Amazing3D web edition: no owner yet. Open the site and use this one-time setup code: ' + setupCode + '\n');
  }

  // old entries go, so neither map grows without end
  function prune() {
    const t = Date.now();
    for (const [k, v] of sessions) if (t - v.at > SESSION_MS) sessions.delete(k);
    for (const [k, v] of fails) if (t - v.at > LOCK_MS) fails.delete(k);
  }
  setInterval(prune, 10 * 60 * 1000).unref();

  // True while an address has failed five times within the lock-out window.
  function throttled(ip) {
    const f = fails.get(ip);
    return f && f.count >= MAX_FAILS && Date.now() - f.at < LOCK_MS;
  }
  // Counts one failed try for an address, starting the count again once the lock-out window has passed.
  function fail(ip) {
    const f = fails.get(ip) || { count: 0, at: 0 };
    if (Date.now() - f.at > LOCK_MS) f.count = 0;
    f.count += 1;
    f.at = Date.now();
    fails.set(ip, f);
  }
  // a code is good once: its step must be later than the last one accepted, so neither the same code nor an older one
  // seen over someone's shoulder works again
  function codeOk(o, given) {
    if (!o.totp) return true;
    const st = totp.step(o.totp, given);
    if (st < 0 || st <= (o.lastStep || 0)) return false;
    o.lastStep = st;
    delete o.lastCode;
    store.write('owner.json', o);
    return true;
  }

  // Starts a session for the user with a random id and its own CSRF token, and returns the id for the cookie.
  function newSession(user) {
    const sid = crypto.randomBytes(32).toString('base64url');
    sessions.set(sid, { user, at: Date.now(), csrf: crypto.randomBytes(24).toString('base64url') });
    return sid;
  }

  return {
    needsSetup: () => !owner(),
    async setup(body, ip) {
      if (owner()) throw Object.assign(new Error('this site already has an owner'), { status: 409 });
      if (throttled(ip)) throw Object.assign(new Error('too many tries: wait 15 minutes'), { status: 429 });
      const given = String(body.code || '')
        .trim()
        .toUpperCase();
      if (
        !setupCode ||
        given.length !== setupCode.length ||
        !crypto.timingSafeEqual(Buffer.from(given), Buffer.from(setupCode))
      ) {
        fail(ip);
        throw Object.assign(new Error('that setup code is not right: it is printed on the server console'), {
          status: 403,
        });
      }
      if (!USER.test(String(body.user || '')))
        throw Object.assign(new Error('a user name is 3 to 40 letters, digits, dots, dashes or underscores'), {
          status: 400,
        });
      if (String(body.password || '').length < 12)
        throw Object.assign(new Error('the password needs at least 12 characters'), { status: 400 });
      const password = await hashPassword(String(body.password));
      if (owner()) throw Object.assign(new Error('this site already has an owner'), { status: 409 });
      store.write('owner.json', { user: body.user, password, created: new Date().toISOString() });
      setupCode = null;
      store.audit('setup', { user: body.user, ip });
      return newSession(body.user);
    },
    async login(body, ip) {
      if (throttled(ip)) throw Object.assign(new Error('too many tries: wait 15 minutes'), { status: 429 });
      const o = owner();
      const passOk = await samePassword(String(body.password || ''), o && o.password);
      const ok = o && passOk && String(body.user || '') === o.user && codeOk(o, body.code);
      if (!ok) {
        fail(ip);
        store.audit('sign-in-refused', { ip });
        throw Object.assign(new Error('that sign-in is not right'), { status: 403 });
      }
      fails.delete(ip);
      store.audit('sign-in', { user: o.user, ip });
      return newSession(o.user);
    },
    /** The session a request carries, or null. */
    session(sid) {
      const s = sid && sessions.get(sid);
      if (!s) return null;
      if (Date.now() - s.at > SESSION_MS) {
        sessions.delete(sid);
        return null;
      }
      return s;
    },
    logout(sid) {
      sessions.delete(sid);
    },
    /** The password (and code) again, for a sensitive step. Throws when wrong. */
    async confirm(body, ip) {
      if (throttled(ip)) throw Object.assign(new Error('too many tries: wait 15 minutes'), { status: 429 });
      const o = owner();
      if (!o || !(await samePassword(String(body.password || ''), o.password)) || !codeOk(o, body.code)) {
        fail(ip);
        store.audit('confirm-refused', { ip });
        throw Object.assign(new Error('the password or code is not right'), { status: 403 });
      }
    },
    hasCode: () => !!(owner() || {}).totp,
    /** A new authenticator secret, kept with this session for 10 minutes (after the password check). */
    startCode(sess) {
      sess.newCode = { secret: totp.newSecret(), at: Date.now() };
      return sess.newCode.secret;
    },
    setCode(sess, given) {
      const o = owner();
      const n = sess.newCode;
      if (!n || Date.now() - n.at > 10 * 60 * 1000)
        throw Object.assign(new Error('start again: press Set up and confirm your password'), { status: 409 });
      const st = totp.step(n.secret, given);
      if (st < 0) throw Object.assign(new Error('that code does not match the new secret'), { status: 400 });
      delete sess.newCode;
      o.totp = n.secret;
      o.lastStep = st;
      delete o.lastCode;
      store.write('owner.json', o);
      store.audit('code-on', { user: o.user });
    },
    /** A new password, after the old one (and the code); every other session is signed out. */
    async changePassword(body, ip, keepSid) {
      await this.confirm(body, ip);
      const next = String(body.newPassword || '');
      if (next.length < 12)
        throw Object.assign(new Error('the new password needs at least 12 characters'), { status: 400 });
      const o = owner();
      o.password = await hashPassword(next);
      store.write('owner.json', o);
      for (const k of [...sessions.keys()]) if (k !== keepSid) sessions.delete(k);
      store.audit('password-changed', { user: o.user, ip });
    },
    clearCode() {
      const o = owner();
      delete o.totp;
      store.write('owner.json', o);
      store.audit('code-off', { user: o.user });
    },
  };
}
