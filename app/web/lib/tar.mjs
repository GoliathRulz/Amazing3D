// app/web/lib/tar.mjs - the web edition's package format: a gzipped ustar archive of plain files, read and written with
// Node's own zlib. Only regular files and folders are accepted; a link, a device, an absolute path, a ".." part, a
// backslash or a name listed twice refuses the whole archive, so an update can never write outside its own folder.
// Flow: readTarGz() unzips and walks the archive's 512-byte headers, checking every name with safePath(), and returns
// the files; writeTarGz() makes one from a file list.
// Works with: updates.mjs (installs), tools/pack-web.mjs (builds the package), the web edition tests.
import zlib from 'node:zlib';

// The most files and bytes one archive may unpack to, so a hostile archive cannot fill the disk.
const MAX_FILES = 5000;
const MAX_BYTES = 512 * 1024 * 1024;

// Reads a header field as text, up to its first zero byte.
function field(buf, off, len) {
  const s = buf.subarray(off, off + len);
  const z = s.indexOf(0);
  return s.subarray(0, z < 0 ? len : z).toString('utf8');
}
// Reads a header field as an octal number, refusing anything that is not one.
function octal(buf, off, len) {
  const t = field(buf, off, len).trim();
  if (!/^[0-7]*$/.test(t)) throw new Error('bad number in the archive');
  return t ? parseInt(t, 8) : 0;
}

/** A safe relative path, or throws. */
export function safePath(name) {
  const p = String(name).replace(/^\.\//, '');
  if (
    !p ||
    p.startsWith('/') ||
    p.includes('\\') ||
    /^[a-z]:/i.test(p) ||
    p.split('/').some((x) => x === '..' || x === '.' || x === '')
  )
    throw new Error('unsafe path in the archive: ' + JSON.stringify(name));
  // eslint-disable-next-line no-control-regex -- the guard is for control characters: an archive path may hold none
  if (/[\u0000-\u001f]/.test(p)) throw new Error('control character in an archive path');
  return p;
}

/** Reads a .tar.gz into [{ path, data }] (files only, folders implied). */
export function readTarGz(gz) {
  const buf = zlib.gunzipSync(gz, { maxOutputLength: MAX_BYTES });
  const out = [];
  const seen = new Set();
  let off = 0;
  let paxPath = null;
  while (off + 512 <= buf.length) {
    const h = buf.subarray(off, off + 512);
    if (h.every((b) => b === 0)) break;
    let sum = 0;
    for (let i = 0; i < 512; i++) sum += i >= 148 && i < 156 ? 32 : h[i];
    if (sum !== octal(h, 148, 8)) throw new Error('archive header checksum is wrong');
    const type = String.fromCharCode(h[156] || 48);
    const prefix = field(h, 345, 155);
    let name = (prefix ? prefix + '/' : '') + field(h, 0, 100);
    const size = octal(h, 124, 12);
    off += 512;
    // pax headers (git archive writes them): a global one is skipped; a per-file one may carry the next file's path
    if (type === 'g' || type === 'x') {
      if (off + size > buf.length) throw new Error('the archive is cut short');
      if (type === 'x') {
        const m = /(?:^|\n)\d+ path=([^\n]*)\n/.exec(buf.subarray(off, off + size).toString('utf8'));
        paxPath = m ? m[1] : null;
      }
      off += Math.ceil(size / 512) * 512;
      continue;
    }
    if (paxPath) {
      name = paxPath;
      paxPath = null;
    }
    if (type === '5') {
      safePath(name.replace(/\/$/, ''));
      off += Math.ceil(size / 512) * 512;
      continue;
    }
    if (type !== '0')
      throw new Error('the archive holds something other than files and folders: ' + JSON.stringify(name));
    const p = safePath(name);
    if (seen.has(p)) throw new Error('the archive lists ' + p + ' twice');
    seen.add(p);
    if (off + size > buf.length) throw new Error('the archive is cut short');
    out.push({ path: p, data: Buffer.from(buf.subarray(off, off + size)) });
    if (out.length > MAX_FILES) throw new Error('the archive holds too many files');
    off += Math.ceil(size / 512) * 512;
  }
  return out;
}

/** Writes [{ path, data }] as a .tar.gz (ustar, files only, fixed times and owners so the bytes repeat). */
export function writeTarGz(files) {
  const parts = [];
  for (const f of [...files].sort((a, b) => (a.path < b.path ? -1 : 1))) {
    const p = safePath(f.path);
    const h = Buffer.alloc(512);
    let name = p;
    let prefix = '';
    if (Buffer.byteLength(name) > 100) {
      const cut = p.lastIndexOf('/', 154);
      prefix = p.slice(0, cut);
      name = p.slice(cut + 1);
    }
    if (Buffer.byteLength(name) > 100 || Buffer.byteLength(prefix) > 155)
      throw new Error('path too long for ustar: ' + p);
    h.write(name, 0);
    h.write('0000644\0', 100);
    h.write('0000000\0', 108);
    h.write('0000000\0', 116);
    h.write(f.data.length.toString(8).padStart(11, '0') + '\0', 124);
    h.write('00000000000\0', 136);
    h.write('        ', 148);
    h[156] = 48;
    h.write('ustar\0', 257);
    h.write('00', 263);
    h.write(prefix, 345);
    let sum = 0;
    for (let i = 0; i < 512; i++) sum += h[i];
    h.write(sum.toString(8).padStart(6, '0') + '\0 ', 148);
    parts.push(h, f.data, Buffer.alloc((512 - (f.data.length % 512)) % 512));
  }
  parts.push(Buffer.alloc(1024));
  return zlib.gzipSync(Buffer.concat(parts), { level: 9 });
}
