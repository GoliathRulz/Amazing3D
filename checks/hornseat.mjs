#!/usr/bin/env node
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const ROUND = 24;
const AIR = 0.0012;
const RIDE = 0.05;
const READ = {
  5120: ['readInt8', 1, 127],
  5121: ['readUInt8', 1, 255],
  5122: ['readInt16LE', 2, 32767],
  5123: ['readUInt16LE', 2, 65535],
  5125: ['readUInt32LE', 4, 1],
  5126: ['readFloatLE', 4, 1],
};
const WIDE = { SCALAR: 1, VEC2: 2, VEC3: 3, VEC4: 4, MAT4: 16 };
const sub = (a, b) => a.map((v, i) => v - b[i]);
const dot = (a, b) => a.reduce((s, v, i) => s + v * b[i], 0);
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const unit = (a) => a.map((v) => v / (Math.hypot(...a) || 1));

function open(buf) {
  if (buf.length < 20 || buf.readUInt32LE(0) !== 0x46546c67) return null;
  const n = buf.readUInt32LE(12);
  return { g: JSON.parse(buf.subarray(20, 20 + n).toString('utf8')), bin: buf.subarray(28 + n) };
}

function rows({ g, bin }, index) {
  const a = g.accessors[index],
    v = g.bufferViews[a.bufferView],
    wide = WIDE[a.type],
    [read, size, full] = READ[a.componentType],
    step = v.byteStride || size * wide,
    from = (v.byteOffset || 0) + (a.byteOffset || 0);
  return Array.from({ length: a.count }, (_, i) =>
    Array.from({ length: wide }, (_, k) => bin[read](from + i * step + k * size) / (a.normalized ? full : 1)),
  );
}

function times(a, b) {
  return Array.from({ length: 16 }, (_, i) =>
    [0, 1, 2, 3].reduce((s, k) => s + a[(i % 4) + k * 4] * b[Math.floor(i / 4) * 4 + k], 0),
  );
}

function local(n) {
  if (n.matrix) return n.matrix;
  const [x, y, z, w] = n.rotation || [0, 0, 0, 1],
    s = n.scale || [1, 1, 1],
    t = n.translation || [0, 0, 0];
  const turn = [
    [1 - 2 * (y * y + z * z), 2 * (x * y + z * w), 2 * (x * z - y * w)],
    [2 * (x * y - z * w), 1 - 2 * (x * x + z * z), 2 * (y * z + x * w)],
    [2 * (x * z + y * w), 2 * (y * z - x * w), 1 - 2 * (x * x + y * y)],
  ];
  return [...turn.flatMap((c, i) => [...c.map((v) => v * s[i]), 0]), ...t, 1];
}

function meshes(file) {
  const { g } = file,
    above = new Map(),
    joints = new Set((g.skins || []).flatMap((s) => s.joints)),
    seen = new Map();
  g.nodes.forEach((n, i) => (n.children || []).forEach((c) => above.set(c, i)));
  const world = (i) => {
    if (!seen.has(i)) seen.set(i, above.has(i) ? times(world(above.get(i)), local(g.nodes[i])) : local(g.nodes[i]));
    return seen.get(i);
  };
  const put = (m, p) => [0, 1, 2].map((k) => m[k] * p[0] + m[k + 4] * p[1] + m[k + 8] * p[2] + m[k + 12]);
  const out = [];
  g.nodes.forEach((n, i) => {
    if (n.mesh === undefined) return;
    const skin = n.skin === undefined ? null : g.skins[n.skin],
      back = skin && rows(file, skin.inverseBindMatrices),
      bones = skin && skin.joints.map((j, k) => times(world(j), back[k]));
    let hung = i;
    while (hung !== undefined && !joints.has(hung)) hung = above.get(hung);
    for (const p of g.meshes[n.mesh].primitives) {
      const raw = rows(file, p.attributes.POSITION),
        J = skin && rows(file, p.attributes.JOINTS_0),
        W = skin && rows(file, p.attributes.WEIGHTS_0);
      const at = raw.map((v, r) => {
        if (!skin) return put(world(i), v);
        const sum = [0, 0, 0];
        W[r].forEach((w, k) => {
          if (w) put(bones[J[r][k]], v).forEach((c, q) => (sum[q] += c * w));
        });
        return sum;
      });
      const flat = p.indices === undefined ? raw.map((_, r) => r) : rows(file, p.indices).map((r) => r[0]);
      const faces = Array.from({ length: flat.length / 3 }, (_, f) => flat.slice(f * 3, f * 3 + 3));
      const material = g.materials?.[p.material]?.name || '';
      const ride = (r) => {
        const o = {};
        if (!skin && hung !== undefined) o[hung] = 1;
        if (skin) W[r].forEach((w, k) => (o[skin.joints[J[r][k]]] = (o[skin.joints[J[r][k]]] || 0) + w));
        return o;
      };
      out.push({ name: `${n.name || ''} ${g.meshes[n.mesh].name || ''} ${material}`, at, faces, ride });
    }
  });
  return out;
}

function pieces({ at, faces }) {
  const up = at.map((_, i) => i),
    top = (i) => {
      while (up[i] !== i) i = up[i] = up[up[i]];
      return i;
    },
    first = new Map();
  at.forEach((p, i) => {
    const key = p.map((v) => Math.round(v * 1e5)).join();
    if (first.has(key)) up[top(i)] = top(first.get(key));
    else first.set(key, i);
  });
  for (const [x, y, z] of faces) {
    up[top(y)] = top(x);
    up[top(z)] = top(x);
  }
  const out = new Map();
  at.forEach((_, i) => {
    const t = top(i);
    if (!out.has(t)) out.set(t, []);
    out.get(t).push(i);
  });
  return [...out.values()];
}

function hits(mesh, o, a, e1, e2) {
  const found = [];
  for (const f of mesh.faces) {
    const q = f.map((r) => {
      const d = sub(mesh.at[r], o);
      return [dot(d, e1), dot(d, e2), dot(d, a)];
    });
    if (Math.min(q[0][0], q[1][0], q[2][0]) > 0 || Math.max(q[0][0], q[1][0], q[2][0]) < 0) continue;
    const area = (q[1][0] - q[0][0]) * (q[2][1] - q[0][1]) - (q[2][0] - q[0][0]) * (q[1][1] - q[0][1]);
    if (Math.abs(area) < 1e-14) continue;
    const l0 = (q[1][0] * q[2][1] - q[2][0] * q[1][1]) / area,
      l1 = (q[2][0] * q[0][1] - q[0][0] * q[2][1]) / area,
      l2 = 1 - l0 - l1;
    if (l0 < 0 || l1 < 0 || l2 < 0) continue;
    found.push({ t: l0 * q[0][2] + l1 * q[1][2] + l2 * q[2][2], corners: f, share: [l0, l1, l2] });
  }
  return found;
}

function line(at) {
  const mid = [0, 1, 2].map((k) => at.reduce((s, p) => s + p[k], 0) / at.length);
  let a = [0, 1, 0.5];
  for (let turn = 0; turn < 40; turn++) {
    const next = [0, 0, 0];
    for (const p of at) {
      const d = sub(p, mid),
        s = dot(d, a);
      d.forEach((v, k) => (next[k] += v * s));
    }
    a = unit(next);
  }
  if (a[1] < 0) a = a.map((v) => -v);
  const t = at.map((p) => dot(sub(p, mid), a)),
    low = Math.min(...t),
    long = Math.max(...t) - low;
  const foot = at.filter((_, i) => t[i] < low + long * 0.12);
  const at0 = [0, 1, 2].map((k) => foot.reduce((s, p) => s + p[k], 0) / foot.length);
  const wide = Math.max(
    ...foot.map((p) =>
      Math.hypot(
        ...sub(
          sub(p, at0),
          a.map((v) => v * dot(sub(p, at0), a)),
        ),
      ),
    ),
  );
  return { a, at0, wide, long };
}

function footPoints({ all, horns, a, at0, wide, e1, e2, foot }) {
  for (const m of all.filter((x) => horns.includes(x) || /gold|band|ring|metal/i.test(x.name)))
    for (const piece of pieces(m)) {
      const near = [];
      for (const r of piece) {
        const d = sub(m.at[r], at0),
          t = dot(d, a),
          far = Math.hypot(dot(d, e1), dot(d, e2));
        if (Math.abs(t) < wide * 2.5 && far < wide * 2)
          near.push({ t, far, turn: Math.atan2(dot(d, e2), dot(d, e1)), m, r });
      }
      if (new Set(near.map((f) => Math.floor((f.turn / Math.PI + 1) * 4))).size >= 7) foot.push(...near);
    }
}
export function hornSeat(buf) {
  const file = open(buf);
  if (!file) return { horn: false, gaps: [], rides: 0 };
  const all = meshes(file);
  const horns = all.filter((m) => /(^|[^a-z])horn/i.test(m.name) && !/feather|hoof/i.test(m.name));
  const skin = all.filter((m) => /body|skin/i.test(m.name) && !horns.includes(m));
  const none = { horn: false, gaps: [], rides: 0 };
  if (!horns.length || !skin.length) return none;
  const tall = Math.max(...skin.map((m) => m.at.reduce((s, p) => Math.max(s, p[1]), 0)));
  const { a, at0, wide } = line(horns.flatMap((m) => m.at));
  const nearest = horns.reduce((s, m) => m.at.reduce((x, p) => Math.min(x, Math.abs(p[0])), s), Infinity);
  if (Math.abs(at0[0]) > tall * 0.02 || nearest > tall * 0.01) return none;
  const e1 = unit(cross(a, [1, 0, 0])),
    e2 = cross(a, e1);
  const foot = [];
  footPoints({ all, horns, a, at0, wide, e1, e2, foot });
  const gaps = [];
  let rides = 0;
  for (let s = 0; s < ROUND; s++) {
    const way = -Math.PI + ((s + 0.5) / ROUND) * 2 * Math.PI;
    const near = foot.filter((f) => Math.abs(Math.atan2(Math.sin(f.turn - way), Math.cos(f.turn - way))) < 0.27);
    if (!near.length) continue;
    const edge = Math.max(...near.map((f) => f.far)),
      rim = near.filter((f) => f.far > edge * 0.86),
      low = rim.reduce((x, f) => (f.t < x.t ? f : x), rim[0]);
    const o = at0.map((v, k) => v + (e1[k] * Math.cos(way) + e2[k] * Math.sin(way)) * edge * 0.95);
    const under = skin.flatMap((m) => hits(m, o, a, e1, e2).map((h) => ({ ...h, m }))).filter((h) => h.t < wide * 3);
    const top = under.reduce((x, h) => (!x || h.t > x.t ? h : x), null);
    const air = top ? (low.t - top.t) / tall : 1;
    if (air > AIR) gaps.push([Math.round((way * 180) / Math.PI), air]);
    if (!top) continue;
    const have = low.m.ride(low.r),
      want = {};
    top.corners.forEach((r, k) =>
      Object.entries(top.m.ride(r)).forEach(([b, w]) => (want[b] = (want[b] || 0) + w * top.share[k])),
    );
    const names = new Set([...Object.keys(have), ...Object.keys(want)]);
    rides = Math.max(rides, [...names].reduce((x, b) => x + Math.abs((have[b] || 0) - (want[b] || 0)), 0) / 2);
  }
  return { horn: true, gaps, rides };
}

export function hornFault({ gaps, rides }) {
  if (gaps.length) {
    const most = Math.max(...gaps.map(([, d]) => d));
    const size =
      most >= 1 ? 'no skin under it at all' : `up to ${(most * 100).toFixed(1)}% of the model's height of air`;
    return `the horn is not joined to the head in ${gaps.length} of ${ROUND} directions round its foot, ${size}`;
  }
  return rides > RIDE
    ? `the skin under the horn rides other bones than the horn (${Math.round(rides * 100)}% apart), so a move opens a gap`
    : '';
}

function sample({ drop = 0, ear = 0, side = 0, horn = 'horn', hung = -1 }) {
  const brow = { at: [], faces: [], w: [] },
    cone = { at: [], faces: [], w: [] };
  const back = [-0.3, 0, 0.3].map((z) => [z, z < 0.1 ? 1 - drop : 1]);
  for (const [z, y] of back)
    for (const x of [-0.3, 0.3]) {
      brow.at.push([x, y, z]);
      brow.w.push([1 - ear, ear, 0, 0]);
    }
  brow.faces.push([0, 1, 2], [1, 3, 2], [2, 3, 4], [3, 5, 4]);
  for (const [r, y] of [
    [0.05, 0.99],
    [0.03, 1.2],
    [0, 1.4],
  ])
    for (let k = 0; k < 16; k++) {
      const turn = (k / 16) * 2 * Math.PI;
      cone.at.push([side + r * Math.cos(turn), y, r * Math.sin(turn)]);
      cone.w.push([1, 0, 0, 0]);
    }
  for (let ring = 0; ring < 2; ring++)
    for (let k = 0; k < 16; k++) {
      const [a, b] = [ring * 16 + k, ring * 16 + ((k + 1) % 16)];
      cone.faces.push([a, b, a + 16], [b, b + 16, a + 16]);
    }
  const parts = [],
    g = { accessors: [], bufferViews: [] };
  const add = (list, type, kind) => {
    const flat = list.flat(),
      bytes = Buffer.alloc(flat.length * 4);
    flat.forEach((v, i) => (kind === 5126 ? bytes.writeFloatLE(v, i * 4) : bytes.writeUInt32LE(v, i * 4)));
    g.bufferViews.push({ byteOffset: parts.reduce((s, p) => s + p.length, 0), byteLength: bytes.length });
    parts.push(bytes);
    return g.accessors.push({ bufferView: parts.length - 1, componentType: kind, count: list.length, type }) - 1;
  };
  const still = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1];
  const mesh = (name, { at, faces, w }) => ({
    name,
    primitives: [
      {
        attributes: {
          POSITION: add(at, 'VEC3', 5126),
          JOINTS_0: add(
            at.map(() => [0, 1, 0, 0]),
            'VEC4',
            5125,
          ),
          WEIGHTS_0: add(w, 'VEC4', 5126),
        },
        indices: add(
          faces.flat().map((v) => [v]),
          'SCALAR',
          5125,
        ),
      },
    ],
  });
  g.meshes = [mesh('body', brow), mesh(horn, cone)];
  g.skins = [{ joints: [0, 1], inverseBindMatrices: add([still, still], 'MAT4', 5126) }];
  g.nodes = [{ name: 'head' }, { name: 'ear' }, { mesh: 0, skin: 0 }, { mesh: 1, skin: 0 }];
  if (hung >= 0) {
    delete g.nodes[3].skin;
    g.nodes[hung].children = [3];
  }
  let json = Buffer.from(JSON.stringify(g));
  json = Buffer.concat([json, Buffer.alloc((4 - (json.length % 4)) % 4, 32)]);
  const bin = Buffer.concat(parts),
    head = Buffer.alloc(20),
    mark = Buffer.alloc(8);
  [0x46546c67, 2, 28 + json.length + bin.length, json.length, 0x4e4f534a].forEach((v, i) =>
    head.writeUInt32LE(v, i * 4),
  );
  mark.writeUInt32LE(bin.length, 0);
  mark.writeUInt32LE(0x004e4942, 4);
  return Buffer.concat([head, json, mark, bin]);
}

function selfTest() {
  const cases = [
    ['a horn set into a level brow', {}, true, ''],
    ['a brow that falls away behind the horn', { drop: 0.05 }, true, 'not joined'],
    ['a brow that moves with the ears', { ear: 0.6 }, true, 'other bones'],
    ['a horn hung on the head bone, not skinned', { hung: 0 }, true, ''],
    ['a horn hung on the ear bone', { hung: 1 }, true, 'other bones'],
    ['a horn to one side, one of a pair', { side: 0.12, drop: 0.05 }, false, ''],
    ['a head with no horn', { horn: 'hat', drop: 0.05 }, false, ''],
  ];
  let bad = 0;
  for (const [name, how, horn, said] of cases) {
    const r = hornSeat(sample(how)),
      fault = r.horn ? hornFault(r) : '',
      ok = r.horn === horn && (said ? fault.includes(said) : !fault);
    if (!ok) bad++;
    console.log((ok ? 'ok    ' : 'FAIL  ') + name + (ok ? '' : `: ${fault || 'no fault'}`));
  }
  console.log(bad ? `hornseat self-test: ${bad} wrong` : 'hornseat self-test: pass');
  process.exit(bad ? 1 : 0);
}

const isMain = process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url);
if (isMain && process.argv.includes('--self-test')) selfTest();
else if (isMain) {
  let bad = 0;
  for (const file of process.argv.slice(2)) {
    const r = hornSeat(fs.readFileSync(file)),
      fault = r.horn ? hornFault(r) : '';
    if (fault) bad++;
    const good = r.horn ? 'pass, the horn is joined all round' : 'no single horn';
    console.log(`${path.basename(file)}: ${fault ? 'FAIL ' + fault : good}`);
  }
  process.exit(bad ? 1 : 0);
}
