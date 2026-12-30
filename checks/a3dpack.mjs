import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import os from 'node:os';
import { fileURLToPath } from 'node:url';
import { readModel, checkModel, tinyModel } from './glbcheck.mjs';

export const NOT_RUN = [
  'face likeness on front, both three-quarters and side, and a clay head beside the art (tools/facelike.py, L1109, L1110)',
  'Khronos glTF validator',
  'opened in the game and on a real phone and headset (S126)',
];

function glbs(root, dir = '') {
  const out = [];
  for (const e of fs.readdirSync(path.join(root, dir), { withFileTypes: true })) {
    const rel = path.join(dir, e.name);
    if (e.isDirectory() && e.name !== 'node_modules' && !e.name.startsWith('.')) out.push(...glbs(root, rel));
    else if (e.isFile() && /\.glb$/i.test(e.name)) out.push(rel);
  }
  return out.sort((a, b) => Number(a > b) - Number(a < b));
}

export function tierOf(rel) {
  const parts = rel.toLowerCase().split(/[\\/]/);
  const name = parts.pop();
  const has = (t) => parts.includes(t) || new RegExp('(^|[._-])' + t + '([._-]|$)').test(name.replace(/\.glb$/, ''));
  return ['slow', 'phone', 'pc'].find(has) || 'original';
}

function tierTotals(caps, slowBytes, files, fails) {
  for (const f of files) for (const x of f.fails) fails.push(f.file + ': ' + x);
  for (const f of files)
    if (f.tier === 'slow' && f.bytes > slowBytes)
      fails.push(f.file + ': slow file ' + f.bytes + ' bytes over ' + slowBytes);
  const tiers = {};
  for (const t of ['original', 'pc', 'phone', 'slow']) {
    const body = files.filter((f) => f.tier === t && f.role === 'body'),
      wear = files.filter((f) => f.tier === t && f.role === 'outfit');
    if (!body.length && !wear.length) continue;
    const top = (l) => l.reduce((m, f) => (f.triangles > m ? f.triangles : m), 0);
    const dressed = top(body) + top(wear);
    tiers[t] = {
      bodies: body.length,
      outfits: wear.length,
      heaviestBody: top(body),
      heaviestOutfit: top(wear),
      dressed,
      cap: caps[t] || null,
    };
    if (caps[t] && dressed > caps[t])
      fails.push(
        t +
          ': dressed figure ' +
          dressed +
          ' triangles (heaviest body ' +
          top(body) +
          ' + heaviest outfit ' +
          top(wear) +
          ') is over the ' +
          caps[t] +
          ' cap (S113, S46)',
      );
  }
  return tiers;
}
export function pack(root, opts = {}) {
  const caps = { pc: opts.pc || 60000, phone: opts.phone || 20000, slow: opts.slow || opts.phone || 20000 };
  const slowBytes = opts.slowBytes || 2000000;
  const outfitDir = (opts.outfits || 'outfits').toLowerCase();
  const files = glbs(root).map((rel) => {
    const abs = path.join(root, rel);
    const bytes = fs.readFileSync(abs);
    const outfit = rel.toLowerCase().split(/[\\/]/)[0] === outfitDir;
    let r;
    try {
      r = checkModel(readModel(abs), outfit ? {} : { kind: opts.kind || 'character' });
    } catch (e) {
      r = { fails: ['S101 unreadable: ' + e.message], warns: [], info: {} };
    }
    return {
      file: rel.split(path.sep).join('/'),
      role: outfit ? 'outfit' : 'body',
      tier: tierOf(rel),
      sha256: crypto.createHash('sha256').update(bytes).digest('hex'),
      bytes: bytes.length,
      triangles: r.info.triangles || 0,
      vertices: r.info.vertices || 0,
      size: r.info.size || null,
      fails: r.fails,
      warns: r.warns,
    };
  });
  const fails = [];
  const tiers = tierTotals(caps, slowBytes, files, fails);
  const verdict = fails.length ? 'PROTOTYPE: fails' : 'PROTOTYPE: structure passes; open checks remain';
  return {
    tool: 'a3dpack',
    at: new Date().toISOString(),
    folder: path.basename(path.resolve(root)),
    verdict,
    files,
    tiers,
    checksRan: [
      'tools/glbcheck.mjs on every file (incl. S111 picture size, S112 rig, S113 budget, S127 shared vertices)',
      'dressed budget per version',
    ],
    checksNotRun: NOT_RUN,
    fails,
  };
}

function writeGlb(file, m) {
  const json = Buffer.from(JSON.stringify(m.json));
  const jp = Buffer.concat([json, Buffer.alloc((4 - (json.length % 4)) % 4, 0x20)]);
  const bin = Buffer.concat([m.buffers[0], Buffer.alloc((4 - (m.buffers[0].length % 4)) % 4)]);
  const head = Buffer.alloc(12);
  head.writeUInt32LE(0x46546c67, 0);
  head.writeUInt32LE(2, 4);
  head.writeUInt32LE(12 + 8 + jp.length + 8 + bin.length, 8);
  const ch = (b, t) => {
    const h = Buffer.alloc(8);
    h.writeUInt32LE(b.length, 0);
    h.writeUInt32LE(t, 4);
    return Buffer.concat([h, b]);
  };
  fs.writeFileSync(file, Buffer.concat([head, ch(jp, 0x4e4f534a), ch(bin, 0x004e4942)]));
}

export function selfTest() {
  const bad = [];
  const t = (n, ok) => {
    if (!ok) bad.push('FAIL ' + n);
  };
  t('pc by name', tierOf('characters/Samantha_PC.glb') === 'pc');
  t('phone by folder', tierOf('outfits/Phone/01_Casual.glb') === 'phone');
  t(
    'kit names',
    tierOf('merc.phone.glb') === 'phone' && tierOf('merc.pc.glb') === 'pc' && tierOf('merc.glb') === 'original',
  );
  t('a word that only holds pc is not pc', tierOf('npcs/epic.glb') === 'original');
  t('slow by name and folder', tierOf('merc.slow.glb') === 'slow' && tierOf('Slow/merc.glb') === 'slow');
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'a3dpack-'));
  try {
    fs.mkdirSync(path.join(dir, 'outfits'));
    writeGlb(path.join(dir, 'body.phone.glb'), tinyModel({ tris: 15000 }));
    writeGlb(path.join(dir, 'outfits', 'coat.phone.glb'), tinyModel({ tris: 6000 }));
    writeGlb(path.join(dir, 'body.slow.glb'), tinyModel({ tris: 21000 }));
    const m = pack(dir, {});
    t('every file hashed', m.files.length === 3 && m.files.every((f) => /^[0-9a-f]{64}$/.test(f.sha256)));
    t(
      'dressed phone over 20000 fails',
      m.fails.some((f) => f.startsWith('phone: dressed figure 21000')),
    );
    t(
      'slow over 20000 fails',
      m.fails.some((f) => f.startsWith('slow: dressed figure 21000')),
    );
    t('never called done', m.verdict.startsWith('PROTOTYPE') && m.checksNotRun.length === NOT_RUN.length);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
  return bad;
}

function report(argv, root, m) {
  if (argv.includes('--write'))
    fs.writeFileSync(path.join(root, 'A3D-PACKAGE.json'), JSON.stringify(m, null, 1) + '\n');
  if (argv.includes('--json')) {
    console.log(JSON.stringify(m, null, 1));
  } else {
    for (const f of m.files)
      console.log(
        '%s %s %s %d tris %d verts %s',
        f.fails.length ? 'FAIL' : 'pass',
        f.tier.padEnd(8),
        f.file,
        f.triangles,
        f.vertices,
        f.fails.map((x) => x.split(' ')[0]).join(','),
      );
    for (const [k, v] of Object.entries(m.tiers)) console.log('%s: dressed %d (cap %s)', k, v.dressed, v.cap || 'none');
    for (const x of m.fails.filter((y) => /dressed/.test(y))) console.log('FAIL ' + x);
    console.log(m.verdict + '. Not run: ' + m.checksNotRun.length + ' checks (see A3D-PACKAGE.json with --write).');
  }
  if (m.fails.length) process.exit(1);
}
function main(argv) {
  if (argv.includes('--self-test')) {
    const bad = selfTest();
    if (bad.length) {
      console.error(bad.join('\n'));
      process.exit(1);
    }
    console.log('a3dpack: self-test passes');
    return;
  }
  const arg = (k) => {
    const i = argv.indexOf(k);
    return i >= 0 ? argv[i + 1] : undefined;
  };
  const root = argv.find(
    (a, i) => !a.startsWith('--') && !(i > 0 && /^--(kind|pc|phone|slow|slow-bytes|outfits)$/.test(argv[i - 1])),
  );
  if (!root || !fs.existsSync(root)) {
    console.error(
      'usage: node tools/a3dpack.mjs <folder> [--kind character] [--pc N] [--phone N] [--slow N] [--slow-bytes B] [--outfits dir] [--write] [--json]',
    );
    process.exit(2);
  }
  const m = pack(root, {
    kind: arg('--kind'),
    pc: +arg('--pc') || 0,
    phone: +arg('--phone') || 0,
    slow: +arg('--slow') || 0,
    slowBytes: +arg('--slow-bytes') || 0,
    outfits: arg('--outfits'),
  });
  report(argv, root, m);
}
if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) main(process.argv.slice(2));
