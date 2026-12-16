// Test only: makes minisign keys and prehashed signatures the way `tauri signer` does, so tests never need the real
// key.
// Flow: makeKey() returns a key pair and a sign(data, comment) that writes a signature file as tauri signer does.
// Works with: web.test.mjs, ../lib/minisign.mjs (which reads what it writes).
import crypto from 'node:crypto';

export function makeKey() {
  const { publicKey, privateKey } = crypto.generateKeyPairSync('ed25519');
  const id = crypto.randomBytes(8);
  const raw = publicKey.export({ format: 'der', type: 'spki' }).subarray(12);
  const pubText =
    'untrusted comment: minisign public key: ' +
    Buffer.from(id).reverse().toString('hex').toUpperCase() +
    '\n' +
    Buffer.concat([Buffer.from('Ed'), id, raw]).toString('base64') +
    '\n';
  return {
    pubText,
    pubTauri: Buffer.from(pubText).toString('base64'),
    sign: (data, comment = 'timestamp:1\tfile:x') => {
      const s = crypto.sign(null, crypto.createHash('blake2b512').update(data).digest(), privateKey);
      const g = crypto.sign(null, Buffer.concat([s, Buffer.from(comment)]), privateKey);
      const text =
        'untrusted comment: signature from tauri secret key\n' +
        Buffer.concat([Buffer.from('ED'), id, s]).toString('base64') +
        '\ntrusted comment: ' +
        comment +
        '\n' +
        g.toString('base64') +
        '\n';
      return Buffer.from(text).toString('base64');
    },
  };
}
