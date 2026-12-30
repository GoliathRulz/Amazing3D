#!/usr/bin/env node
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const PRESS = 12;
const OF_HIP = 0.5;
const OF_TOP = 0.545;
const OF_ELBOW = 0.66;
const ELBOW_STANDS = 12;

function open(buf) {
  if (buf.length < 20 || buf.readUInt32LE(0) !== 0x46546c67) return null;
  const n = buf.readUInt32LE(12);
  return { g: JSON.parse(buf.subarray(20, 20 + n).toString('utf8')), bin: buf.subarray(28 + n) };
}

function turns(g, bin, index) {
  const a = g.accessors[index],
    v = g.bufferViews[a.bufferView],
    whole = a.componentType === 5122;
  if (!whole && a.componentType !== 5126) throw new Error('kneeway: unread number type ' + a.componentType);
  const size = whole ? 2 : 4,
    step = v.byteStride || size * 4,
    from = (v.byteOffset || 0) + (a.byteOffset || 0);
  return Array.from({ length: a.count }, (_, i) =>
    [0, 1, 2, 3].map((k) => {
      const at = from + i * step + k * size;
      return whole ? bin.readInt16LE(at) / 32767 : bin.readFloatLE(at);
    }),
  );
}

export function foldOf([x, y, z, w]) {
  const s = w < 0 ? -1 : 1,
    long = Math.hypot(x, y, z);
  return long < 1e-9 ? 0 : (((s * x) / long) * 2 * Math.atan2(long, s * w) * 180) / Math.PI;
}

function foldsPerClip(g, bin, folds, wrong) {
  for (const clip of g.animations || []) {
    let least = 0;
    for (const c of clip.channels) {
      if (c.target.path !== 'rotation' || !folds.test(g.nodes[c.target.node]?.name || '')) continue;
      for (const q of turns(g, bin, clip.samplers[c.sampler].output)) least = Math.min(least, foldOf(q));
    }
    if (least < -PRESS) wrong.push([clip.name, Math.round(-least)]);
  }
}
export function kneeWay(buf) {
  const { g, bin } = open(buf) || {};
  if (!g) return { joint: 'none', wrong: [] };
  const above = new Map(),
    id = new Map();
  g.nodes.forEach((n, i) => {
    id.set(String(n.name).replace('.', ''), i);
    (n.children || []).forEach((c) => above.set(c, i));
  });
  const place = (name) => {
    const at = [0, 0, 0];
    for (let i = id.get(name); i !== undefined; i = above.get(i))
      (g.nodes[i].translation || at.map(() => 0)).forEach((v, k) => {
        at[k] += v;
      });
    return at;
  };
  const high = (name) => place(name)[1];
  if (!['leg1_1L', 'leg1_2L', 'leg1_3L', 'leg2_1L'].every((n) => id.has(n))) return { joint: 'none', wrong: [] };
  const whole = id.has('leg1_4L') && place('leg1_4L')[1] < place('leg1_3L')[1],
    first = whole ? 2 : 1,
    folds = new RegExp(`^leg1_${first + 1}\\.?[LR]$`);
  const [top, mid, low] = [0, 1, 2].map((k) => place(`leg1_${first + k}L`));
  const stands =
    ((Math.atan2(low[2] - mid[2], mid[1] - low[1]) - Math.atan2(mid[2] - top[2], top[1] - mid[1])) * 180) / Math.PI;
  if (mid[1] >= OF_HIP * high('leg2_1L') || mid[1] >= (whole ? OF_ELBOW : OF_TOP) * top[1] || stands > ELBOW_STANDS)
    return { joint: 'elbow', wrong: [] };
  const wrong = [];
  foldsPerClip(g, bin, folds, wrong);
  return { joint: 'knee', wrong };
}

function sample(mid, back, deg, top = 1, shoulder = 0) {
  const half = (deg * Math.PI) / 360;
  const bin = Buffer.alloc(40);
  [0, 1, 0, 0, 0, 1, Math.sin(half), 0, 0, Math.cos(half)].forEach((v, i) => bin.writeFloatLE(v, i * 4));
  const joints = [
    { name: 'leg1_1L', translation: [0, top, 0], children: [1] },
    { name: 'leg1_2L', translation: [0, mid - top, back], children: [2] },
    { name: 'leg1_3L', translation: [0, 0.2 - mid, -back] },
    { name: 'leg2_1L', translation: [0, 1, -1] },
  ];
  if (shoulder) {
    joints.slice(0, 3).forEach((j, i) => (j.name = `leg1_${i + 2}L`));
    joints.push({ name: 'leg1_1L', translation: [0, shoulder, 0], children: [0] });
    joints[0].translation = [0, top - shoulder, 0];
  }
  const g = {
    nodes: joints,
    accessors: [
      { bufferView: 0, componentType: 5126, count: 2, type: 'SCALAR' },
      { bufferView: 1, componentType: 5126, count: 2, type: 'VEC4' },
    ],
    bufferViews: [
      { byteOffset: 0, byteLength: 8 },
      { byteOffset: 8, byteLength: 32 },
    ],
    animations: [
      {
        name: 'walk',
        samplers: [{ input: 0, output: 1 }],
        channels: [{ sampler: 0, target: { node: 1, path: 'rotation' } }],
      },
    ],
  };
  let json = Buffer.from(JSON.stringify(g));
  json = Buffer.concat([json, Buffer.alloc((4 - (json.length % 4)) % 4, 32)]);
  const head = Buffer.alloc(20),
    mark = Buffer.alloc(8);
  [0x46546c67, 2, 28 + json.length + bin.length, json.length, 0x4e4f534a].forEach((v, i) =>
    head.writeUInt32LE(v, i * 4),
  );
  mark.writeUInt32LE(bin.length, 0);
  mark.writeUInt32LE(0x004e4942, 4);
  return Buffer.concat([head, json, mark, bin]);
}

export function failsKnee({ joint, wrong }, paw = false) {
  return wrong.length > 0 || (joint === 'elbow' && !paw);
}

const AT_THE_KNEE = {
  'bell-ringer': [0.76, 0.36],
  carpenter: [0.76, 0.35],
  'gardener-saint': [0.67, 0.34],
  gatekeeper: [0.8, 0.37],
  hearthfire: [0.76, 0.4],
  lamplighter: [0.94, 0.49],
  'mirror-unicorn': [0.75, 0.33],
  'pony-courier': [0.77, 0.36],
  'prism-unicorn': [0.75, 0.34],
  shepherd: [0.88, 0.47],
  stag: [0.84, 0.43],
  'swift-wind': [0.76, 0.36],
  'town-crier': [0.79, 0.36],
  vanguard: [0.78, 0.36],
  wisp: [0.78, 0.36],
};

const AT_THE_ELBOW = {
  'cart-horse': [1.05, 0.63],
  'foal-scout': [0.95, 0.54],
  stonemason: [0.9, 0.51],
  'lantern-keeper': [0.75, 0.42],
};

function testPaws(bad, paws) {
  for (const [name, bytes, paw, fails] of paws) {
    const ok = failsKnee(kneeWay(bytes), paw) === fails;
    if (!ok) bad++;
    console.log((ok ? 'ok    ' : 'FAIL  ') + name + (fails ? ' fails' : ' passes'));
  }
  console.log(bad ? `kneeway self-test: ${bad} wrong` : 'kneeway self-test: pass');
  process.exit(bad ? 1 : 0);
}
function selfTest() {
  const cases = [
    ['a knee that folds the lower leg back', sample(0.45, 0, 80), 'knee', 0],
    ['a knee that folds the lower leg forward', sample(0.45, 0, -80), 'knee', 1],
    ['a planted knee pressed back a little', sample(0.45, 0, -8), 'knee', 0],
    ['an elbow under the belly', sample(0.6, 0, -80), 'elbow', 0],
    ["a hare's low elbow, standing folded back", sample(0.48, -0.08, -80), 'elbow', 0],
    ['a leg with a shoulder that folds at the knee', sample(0.38, 0, 80, 0.65, 0.95), 'knee', 0],
    ['a leg with a shoulder that folds forward', sample(0.38, 0, -80, 0.65, 0.95), 'knee', 1],
    ['a leg with a shoulder whose knee sits too high', sample(0.48, 0, 80, 0.65, 0.95), 'elbow', 0],
  ];
  let bad = 0;
  for (const [name, bytes, joint, wrong] of cases) {
    const r = kneeWay(bytes);
    const ok = r.joint === joint && r.wrong.length === wrong;
    if (!ok) bad++;
    console.log((ok ? 'ok    ' : 'FAIL  ') + name + (ok ? '' : ': ' + JSON.stringify(r)));
  }
  const paws = [
    ['a hoofed animal that bends at the elbow', sample(0.6, 0, -80), false, true],
    ['an animal with paws that bends at the elbow', sample(0.6, 0, -80), true, false],
    ['a knee that folds forward, called a paw', sample(0.45, 0, -80), true, true],
    ...Object.entries(AT_THE_KNEE).map(([n, [top, mid]]) => [n, sample(mid, 0, 80, top), false, false]),
    ...Object.entries(AT_THE_ELBOW).map(([n, [top, mid]]) => [n, sample(mid, 0, -80, top), false, true]),
  ];
  testPaws(bad, paws);
}

const isMain = process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url);
if (isMain && process.argv.includes('--self-test')) selfTest();
else if (isMain) {
  let bad = 0;
  const paw = process.argv.includes('--paw');
  for (const file of process.argv.slice(2).filter((a) => a !== '--paw')) {
    const { joint, wrong } = kneeWay(fs.readFileSync(file));
    const failed = failsKnee({ joint, wrong }, paw);
    if (failed) bad++;
    const bend = failed
      ? 'FAIL a hoofed animal folds at the knee: set the middle joint at the knee it shows (--paw for paws)'
      : 'pass';
    const said = wrong.length
      ? 'FAIL the front knees fold backwards: ' + wrong.map(([c, d]) => `${c} ${d} degrees`).join(', ')
      : bend;
    console.log(
      `${path.basename(file)}: ${joint === 'none' ? 'no front legs of that kind' : 'bends at the ' + joint}, ${said}`,
    );
  }
  process.exit(bad ? 1 : 0);
}
