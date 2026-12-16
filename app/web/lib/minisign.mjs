// app/web/lib/minisign.mjs - checks a minisign signature (the format `tauri signer sign` writes) with Node's own
// crypto. No packages: Ed25519 and BLAKE2b-512 are both in Node 22's OpenSSL. A release is trusted only when its
// signature was made by the one public key built into this edition (app/keys/update.pub); there is no way to pass
// another key in.
//
// Formats (minisign, https://jedisct1.github.io/minisign/):
//   public key file: "untrusted comment: ..." then base64("Ed" + key id (8 bytes) + Ed25519 key (32 bytes))
//   signature file:  "untrusted comment: ..." then base64("ED" + key id + signature (64)) of BLAKE2b-512(file),
//                    "trusted comment: ..." then base64(global signature (64)) over signature + trusted comment
// Tauri wraps both files in one more base64 layer; read() takes either form.
// Flow: readPublicKey() reads a key file; verify(data, sig, key) unwraps the signature, checks its key id, its Ed25519
// signature over the file's BLAKE2b-512 and the trusted comment's, and returns { ok: true, trusted } or { ok: false,
// reason }. Works with: updates.mjs (every download), the web edition tests, app/keys/ (the keys it is given).
import crypto from 'node:crypto';

// The DER prefix that turns a raw 32-byte Ed25519 key into the SPKI form Node's crypto reads.
const SPKI_ED25519 = Buffer.from('302a300506032b6570032100', 'hex');

/** The text of a minisign file, whether given plain or wrapped in Tauri's base64. */
function unwrap(text) {
  const t = String(text || '').trim();
  if (t.startsWith('untrusted comment:')) return t;
  const plain = Buffer.from(t, 'base64').toString('utf8').trim();
  if (!plain.startsWith('untrusted comment:')) throw new Error('not a minisign file');
  return plain;
}

/** Reads a public key: { id (hex, as minisign prints it), key (KeyObject) }. */
export function readPublicKey(text) {
  const lines = unwrap(text).split('\n');
  const raw = Buffer.from((lines[1] || '').trim(), 'base64');
  if (raw.length !== 42 || raw.subarray(0, 2).toString('latin1') !== 'Ed')
    throw new Error('not an Ed25519 minisign public key');
  return {
    idBytes: raw.subarray(2, 10),
    id: Buffer.from(raw.subarray(2, 10)).reverse().toString('hex').toUpperCase(),
    key: crypto.createPublicKey({ key: Buffer.concat([SPKI_ED25519, raw.subarray(10)]), format: 'der', type: 'spki' }),
  };
}

/**
 * True only when sigText is a valid prehashed (ED) minisign signature of data by pub, trusted comment included.
 * Legacy unhashed (Ed) signatures are refused: tauri signer always writes ED. Returns { ok, reason, trusted }.
 */
export function verify(data, sigText, pub) {
  let lines;
  try {
    lines = unwrap(sigText)
      .split('\n')
      .map((l) => l.replace(/\r$/, ''));
  } catch {
    return { ok: false, reason: 'the signature is not a minisign file' };
  }
  if (lines.length < 4 || !lines[2].startsWith('trusted comment: '))
    return { ok: false, reason: 'the signature has no trusted comment' };
  const sig = Buffer.from(lines[1].trim(), 'base64');
  if (sig.length !== 74) return { ok: false, reason: 'the signature has the wrong length' };
  if (sig.subarray(0, 2).toString('latin1') !== 'ED')
    return { ok: false, reason: 'only prehashed (ED) signatures are accepted' };
  if (!sig.subarray(2, 10).equals(pub.idBytes)) return { ok: false, reason: 'signed by a different key' };
  const trusted = lines[2].slice('trusted comment: '.length);
  const global = Buffer.from(lines[3].trim(), 'base64');
  const hash = crypto.createHash('blake2b512').update(data).digest();
  if (!crypto.verify(null, hash, pub.key, sig.subarray(10)))
    return { ok: false, reason: 'the signature does not match the file' };
  if (
    global.length !== 64 ||
    !crypto.verify(null, Buffer.concat([sig.subarray(10), Buffer.from(trusted, 'utf8')]), pub.key, global)
  )
    return { ok: false, reason: 'the trusted comment was changed' };
  return { ok: true, trusted };
}
