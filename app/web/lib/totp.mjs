// app/web/lib/totp.mjs - authenticator codes (RFC 6238: SHA-1, 30 seconds, 6 digits), the kind every authenticator app
// reads. The secret is shown once as text for the owner to type into their app.
// Flow: auth.mjs calls newSecret() when the owner turns codes on, then check() and step() on every sign-in; code()
// makes the code for a time.
// Works with: auth.mjs, the web edition tests.
import crypto from 'node:crypto';

// The base32 alphabet authenticator apps read secrets in (RFC 4648).
const B32 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';
// Makes a new random 160-bit secret, written in base32 for the owner to type into their app.
export function newSecret() {
  const b = crypto.randomBytes(20);
  let bits = '';
  for (const x of b) bits += x.toString(2).padStart(8, '0');
  let s = '';
  for (let i = 0; i + 5 <= bits.length; i += 5) s += B32[parseInt(bits.slice(i, i + 5), 2)];
  return s;
}
// Turns a base32 secret back into its bytes, refusing any character outside the alphabet.
function decode(s) {
  let bits = '';
  for (const c of s.replace(/=+$/, '').toUpperCase()) {
    const v = B32.indexOf(c);
    if (v < 0) throw new Error('bad secret');
    bits += v.toString(2).padStart(5, '0');
  }
  const out = [];
  for (let i = 0; i + 8 <= bits.length; i += 8) out.push(parseInt(bits.slice(i, i + 8), 2));
  return Buffer.from(out);
}
// Returns the six-digit code for the secret at time t (HMAC-SHA1 over the 30 second step, RFC 6238).
export function code(secret, t = Date.now()) {
  const counter = Buffer.alloc(8);
  counter.writeBigUInt64BE(BigInt(Math.floor(t / 30000)));
  const h = crypto.createHmac('sha1', decode(secret)).update(counter).digest();
  const o = h[h.length - 1] & 15;
  return String((h.readUInt32BE(o) & 0x7fffffff) % 1000000).padStart(6, '0');
}
/** True when the code fits now or one step either side (clock drift). */
export function check(secret, given, t = Date.now()) {
  const g = String(given || '').replace(/\s/g, '');
  if (!/^\d{6}$/.test(g)) return false;
  return [-1, 0, 1].some((k) => crypto.timingSafeEqual(Buffer.from(code(secret, t + k * 30000)), Buffer.from(g)));
}
/** The 30 s step the code belongs to (now or one either side), or -1. */
export function step(secret, given, t = Date.now()) {
  const g = String(given || '').replace(/\s/g, '');
  if (!/^\d{6}$/.test(g)) return -1;
  for (const k of [-1, 0, 1])
    if (crypto.timingSafeEqual(Buffer.from(code(secret, t + k * 30000)), Buffer.from(g)))
      return Math.floor(t / 30000) + k;
  return -1;
}
