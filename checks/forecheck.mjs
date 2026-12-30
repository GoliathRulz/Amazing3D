import fs from 'node:fs';
import crypto from 'node:crypto';
import os from 'node:os';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

export const IDLE_BEND = 1;
export const BUCKLE = 0.006;
export const DOWN = 0.01;
const FRONT = /^leg1_(\d+)\.?([LR])$/;
const BACK = /^leg2_(\d+)\.?([LR])$/;

function readGlb(file) {
  const b = fs.readFileSync(file);
  if (b.readUInt32LE(0) !== 0x46546c67) throw new Error('not a GLB: ' + file);
  let o = 12,
    json = null,
    bin = null;
  while (o < b.length) {
    const n = b.readUInt32LE(o),
      t = b.readUInt32LE(o + 4),
      d = b.subarray(o + 8, o + 8 + n);
    if (t === 0x4e4f534a) json = JSON.parse(d.toString('utf8'));
    else if (t === 0x004e4942) bin = d;
    o += 8 + n;
  }
  return { json, bin, sha: crypto.createHash('sha256').update(b).digest('hex') };
}
function accessor(g, i) {
  const a = g.json.accessors[i],
    v = g.json.bufferViews[a.bufferView],
    n = { SCALAR: 1, VEC2: 2, VEC3: 3, VEC4: 4 }[a.type];
  if (a.componentType !== 5126) throw new Error('forecheck reads float accessors only');
  const st = v.byteStride || n * 4,
    base = (v.byteOffset || 0) + (a.byteOffset || 0),
    out = [];
  for (let k = 0; k < a.count; k++) {
    const r = [];
    for (let c = 0; c < n; c++) r.push(g.bin.readFloatLE(base + k * st + c * 4));
    out.push(n === 1 ? r[0] : r);
  }
  return out;
}
function trs(t, q, s) {
  const [x, y, z, w] = q;
  return [
    (1 - 2 * (y * y + z * z)) * s[0],
    2 * (x * y + z * w) * s[0],
    2 * (x * z - y * w) * s[0],
    0,
    2 * (x * y - z * w) * s[1],
    (1 - 2 * (x * x + z * z)) * s[1],
    2 * (y * z + x * w) * s[1],
    0,
    2 * (x * z + y * w) * s[2],
    2 * (y * z - x * w) * s[2],
    (1 - 2 * (x * x + y * y)) * s[2],
    0,
    t[0],
    t[1],
    t[2],
    1,
  ];
}
function mul(a, b) {
  const o = new Array(16).fill(0);
  for (let c = 0; c < 4; c++)
    for (let r = 0; r < 4; r++) for (let k = 0; k < 4; k++) o[c * 4 + r] += a[k * 4 + r] * b[c * 4 + k];
  return o;
}
function worldPos(nodes, local, parent) {
  const W = [];
  const get = (i) => W[i] || (W[i] = parent[i] === undefined ? local[i] : mul(get(parent[i]), local[i]));
  return nodes.map((_, i) => {
    const m = get(i);
    return [m[12], m[13], m[14]];
  });
}
function height(g) {
  let lo = Infinity,
    hi = -Infinity;
  for (const m of g.json.meshes || [])
    for (const p of m.primitives) {
      const a = g.json.accessors[p.attributes.POSITION];
      if (a && a.min) {
        lo = Math.min(lo, a.min[1]);
        hi = Math.max(hi, a.max[1]);
      }
    }
  return Number.isFinite(hi - lo) && hi > lo ? hi - lo : 1;
}
function frontLegs(nodes, re) {
  const by = {};
  nodes.forEach((n, i) => {
    const m = re.exec(n.name || '');
    if (m) {
      by[m[2]] ||= [];
      by[m[2]].push([+m[1], i]);
    }
  });
  return Object.entries(by)
    .map(([side, js]) => ({ side, js: js.sort((a, b) => a[0] - b[0]).map((x) => x[1]) }))
    .filter((L) => L.js.length >= 3);
}
function bend(a, b, c) {
  const u = a.map((x, k) => x - b[k]),
    v = c.map((x, k) => x - b[k]),
    d = u.reduce((s, x, k) => s + x * v[k], 0);
  return (Math.acos(Math.max(-1, Math.min(1, d / (Math.hypot(...u) * Math.hypot(...v) || 1)))) * 180) / Math.PI;
}
function forward(top, p, foot) {
  const d = foot.map((x, k) => x - top[k]),
    L2 = d.reduce((s, x) => s + x * x, 0) || 1,
    t = p.reduce((s, x, k) => s + (x - top[k]) * d[k], 0) / L2;
  return p[2] - (top[2] + t * d[2]);
}

function worstBend(H, legs, back, P0, idle, worst, P) {
  if (idle)
    for (const { js: j } of back)
      for (let i = 1; i < j.length - 1; i++)
        worst.backBend = Math.max(
          worst.backBend,
          Math.abs(bend(P[j[i - 1]], P[j[i]], P[j[i + 1]]) - bend(P0[j[i - 1]], P0[j[i]], P0[j[i + 1]])),
        );
  for (const L of legs) {
    const j = L.js,
      top = j[0],
      ft = j[j.length - 1];
    const down = Math.abs(P[ft][1] - P0[ft][1]) < DOWN * H;
    for (let i = 1; i < j.length - 1; i++) {
      if (idle)
        worst.bend = Math.max(
          worst.bend,
          Math.abs(bend(P[j[i - 1]], P[j[i]], P[j[i + 1]]) - bend(P0[j[i - 1]], P0[j[i]], P0[j[i + 1]])),
        );
      if (down)
        worst.buckle = Math.max(
          worst.buckle,
          (forward(P[top], P[j[i]], P[ft]) - forward(P0[top], P0[j[i]], P0[ft])) / H,
        );
    }
  }
}
function clipRow(out, a, frames, idle, worst) {
  const row = {
    clip: a.name,
    frames,
    ...(idle ? { bend: +worst.bend.toFixed(2), backBend: +worst.backBend.toFixed(2) } : {}),
    buckle: +worst.buckle.toFixed(4),
  };
  out.clips.push(row);
  if (idle && worst.bend > IDLE_BEND)
    out.fails.push(`${a.name}: a front joint bends ${row.bend} degrees in a breath (at most ${IDLE_BEND})`);
  if (idle && worst.backBend > IDLE_BEND)
    out.fails.push(`${a.name}: a back joint bends ${row.backBend} degrees in a breath (at most ${IDLE_BEND})`);
  if (idle && worst.buckle > BUCKLE)
    out.fails.push(
      `${a.name}: a planted front knee comes forward ${(100 * row.buckle).toFixed(2)}% of the height (at most ${100 * BUCKLE}%)`,
    );
}
export function checkFile(file, { front = FRONT } = {}) {
  const g = readGlb(file),
    nodes = g.json.nodes,
    H = height(g),
    parent = [];
  nodes.forEach((n, i) =>
    (n.children || []).forEach((c) => {
      parent[c] = i;
    }),
  );
  const legs = frontLegs(nodes, front),
    back = frontLegs(nodes, BACK),
    out = { file, sha: g.sha, legs: legs.length, backLegs: back.length, clips: [], fails: [] };
  if (!legs.length && !back.length) {
    out.none = 'no leg bones (' + front + ', ' + BACK + ')';
    return out;
  }
  const anims = g.json.animations || [],
    isIdle = (a) => /^(idle|breathe)/i.test(a.name || '');
  const trackOf = (a) =>
    a.channels.map((ch) => ({
      node: ch.target.node,
      path: ch.target.path,
      v: accessor(g, a.samplers[ch.sampler].output),
      n: accessor(g, a.samplers[ch.sampler].input).length,
    }));
  const pose = (tracks, f) => {
    const T = nodes.map((n) => [n.translation || [0, 0, 0], n.rotation || [0, 0, 0, 1], n.scale || [1, 1, 1]]);
    for (const t of tracks) {
      const k = Math.min(f, t.n - 1),
        slot = { translation: 0, rotation: 1, scale: 2 }[t.path];
      if (slot !== undefined) T[t.node][slot] = t.v[k];
    }
    return worldPos(
      nodes,
      T.map((x, i) => (nodes[i].matrix && !tracks.some((t) => t.node === i) ? nodes[i].matrix : trs(...x))),
      parent,
    );
  };
  const idle0 = anims.find(isIdle);
  if (!idle0) {
    out.none = 'no idle clip: bake {"creature": "idle"} first';
    return out;
  }
  const P0 = pose(trackOf(idle0), 0);
  for (const a of anims) {
    const tracks = trackOf(a),
      frames = Math.max(0, ...tracks.map((t) => t.n)),
      idle = isIdle(a);
    const worst = { bend: 0, backBend: 0, buckle: 0 };
    for (let f = 0; f < frames; f++) {
      const P = pose(tracks, f);
      worstBend(H, legs, back, P0, idle, worst, P);
    }
    clipRow(out, a, frames, idle, worst);
  }
  return out;
}

function sample(deg, pair = 1) {
  const f = [0, 1, 2, 3, 4],
    ang = f.map((i) => (deg * Math.sin((Math.PI * i) / 4) * Math.PI) / 360),
    q = ang.map((a) => [Math.sin(a), 0, 0, Math.cos(a)]);
  const floats = [...f.map((i) => i / 4), ...q.flat(), 0, 0, 0, 0, 1, 1, 1, 1, 1, 1, 1, 1, 1];
  const bin = Buffer.alloc(floats.length * 4);
  floats.forEach((x, i) => bin.writeFloatLE(x, i * 4));
  const json = {
    asset: { version: '2.0' },
    nodes: [
      { name: 'root', children: [1] },
      { name: `leg${pair}_1.L`, translation: [0, 1, 0], children: [2] },
      { name: `leg${pair}_2.L`, translation: [0, -0.5, 0], children: [3] },
      { name: `leg${pair}_3.L`, translation: [0, -0.5, 0] },
    ],
    meshes: [{ primitives: [{ attributes: { POSITION: 2 } }] }],
    bufferViews: [
      { buffer: 0, byteOffset: 0, byteLength: 20 },
      { buffer: 0, byteOffset: 20, byteLength: 80 },
      { buffer: 0, byteOffset: 100, byteLength: 36 },
    ],
    accessors: [
      { bufferView: 0, componentType: 5126, count: 5, type: 'SCALAR' },
      { bufferView: 1, componentType: 5126, count: 5, type: 'VEC4' },
      { bufferView: 2, componentType: 5126, count: 3, type: 'VEC3', min: [0, 0, 0], max: [1, 1, 1] },
    ],
    animations: [
      {
        name: 'idle',
        samplers: [{ input: 0, output: 1 }],
        channels: [{ sampler: 0, target: { node: 2, path: 'rotation' } }],
      },
    ],
    buffers: [{ byteLength: bin.length }],
  };
  const js = Buffer.from(JSON.stringify(json).padEnd(Math.ceil(JSON.stringify(json).length / 4) * 4)),
    head = Buffer.alloc(12),
    jh = Buffer.alloc(8),
    bh = Buffer.alloc(8);
  head.writeUInt32LE(0x46546c67, 0);
  head.writeUInt32LE(2, 4);
  head.writeUInt32LE(12 + 8 + js.length + 8 + bin.length, 8);
  jh.writeUInt32LE(js.length, 0);
  jh.writeUInt32LE(0x4e4f534a, 4);
  bh.writeUInt32LE(bin.length, 0);
  bh.writeUInt32LE(0x004e4942, 4);
  return Buffer.concat([head, jh, js, bh, bin]);
}
function selfTest() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'forecheck-')),
    still = dir + '/still.glb',
    bad = dir + '/bad.glb',
    hind = dir + '/hind.glb';
  try {
    fs.writeFileSync(still, sample(0));
    fs.writeFileSync(bad, sample(-20));
    fs.writeFileSync(hind, sample(-20, 2));
    const a = checkFile(still),
      b = checkFile(bad);
    if (a.fails.length) throw new Error('a still leg failed: ' + a.fails.join('; '));
    if (!b.fails.some((x) => /bends/.test(x))) throw new Error('a bending knee passed');
    if (!checkFile(hind).fails.some((x) => /back joint bends/.test(x))) throw new Error('a bending hock passed');
    console.log(
      'forecheck self-test: pass (a still leg passes; a knee or a hock bending 20 degrees in a breath fails)',
    );
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
}

function sayFile(argv, f, r) {
  if (argv.includes('--json')) console.log(JSON.stringify(r));
  else {
    const result = r.fails.length ? 'FAIL' : 'pass';
    console.log(`${f}: ${r.none ? 'NONE ' + r.none : result}`);
    for (const c of r.clips) {
      const knee = `knee forward ${(100 * c.buckle).toFixed(2)}%`;
      if (c.bend === undefined) console.log(`  ${c.clip}: ${knee} (shown, not judged)`);
      else console.log(`  ${c.clip}: front bend ${c.bend} deg, back bend ${c.backBend} deg, ${knee}`);
    }
    for (const x of r.fails) console.log('  FAIL ' + x);
  }
}
function main(argv) {
  if (argv.includes('--self-test')) return selfTest();
  const fi = argv.indexOf('--front'),
    front = fi >= 0 ? new RegExp(argv[fi + 1]) : FRONT,
    files = argv.filter((a, i) => !a.startsWith('--') && argv[i - 1] !== '--front');
  if (!files.length) {
    console.error('usage: node tools/forecheck.mjs <moves.glb> [...] [--front REGEX] [--json] [--record]');
    process.exit(2);
  }
  let code = 0;
  for (const f of files) {
    const r = checkFile(f, { front });
    sayFile(argv, f, r);
    if (r.none) code = Math.max(code, 2);
    else if (r.fails.length) code = 1;
    else if (argv.includes('--record'))
      fs.writeFileSync(
        f.replace(/\.glb$/, '.fore.json'),
        JSON.stringify(
          {
            sha256: r.sha,
            result: 'pass',
            clips: r.clips,
            limits: { IDLE_BEND, BUCKLE, DOWN },
            tool: 'forecheck.mjs (L1300)',
          },
          null,
          1,
        ) + '\n',
      );
  }
  process.exit(code);
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) main(process.argv.slice(2));
