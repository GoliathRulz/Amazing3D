import { track, versionOf, lightsFor } from './tracker.mjs';
import { armsFile, auditFile, eyesFile, faceFile, fitFile, hindFile } from './artaudit.mjs';
import { checkFile as legsInBreath } from './forecheck.mjs';
import { kneeWay, failsKnee } from './kneeway.mjs';
import { hornSeat, hornFault } from './hornseat.mjs';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

export const MAX_SINK = 0.1;

export const KINDS = {
  character: { category: 'characters', rigged: true, floor: [0.02, 0.02], tris: 60000 },
  creature: { category: 'characters', rigged: true, floor: false, tris: 60000 },
  prop: { category: 'props', rigged: false, floor: [0.02, 0.02], tris: 8000 },
  tool: { category: 'props', rigged: false, floor: false, tris: 6000 },
  weapon: { category: 'props', rigged: false, floor: false, tris: 8000 },
  vehicle: { category: 'devices', rigged: false, floor: [0.05, 0.02], tris: 80000 },
  device: { category: 'devices', rigged: false, floor: [0.02, 0.02], tris: 20000 },
  building: { category: 'buildings', rigged: false, floor: [0.2, 0.02], tris: 80000 },
  plant: { category: 'plants', rigged: false, floor: [0.2, 0.02], tris: 15000 },
  landscape: { category: 'landscaping', rigged: false, floor: false, tris: 300000 },
  scenery: { category: 'scenery', rigged: false, floor: false, tris: 100000 },
};
export const REQUIRED_OK = ['EXT_texture_webp', 'KHR_texture_transform'];
export const REFUSED = {
  KHR_draco_mesh_compression: 'Draco needs WebAssembly and workers the site CSP refuses (3D standard 6)',
  EXT_meshopt_compression: 'meshopt needs WebAssembly the site CSP refuses (3D standard 6)',
  KHR_meshopt_compression: 'meshopt needs WebAssembly the site CSP refuses (3D standard 6)',
  KHR_texture_basisu: 'KTX2/Basis needs WebAssembly and workers the site CSP refuses (3D standard 6)',
};
const MIME_OK = ['image/jpeg', 'image/png', 'image/webp'];
export const MAX_PICTURE = 2048;
const COMP = {
  5120: [1, Int8Array, 127],
  5121: [1, Uint8Array, 255],
  5122: [2, Int16Array, 32767],
  5123: [2, Uint16Array, 65535],
  5125: [4, Uint32Array, 0],
  5126: [4, Float32Array, 0],
};
const NCOMP = { SCALAR: 1, VEC2: 2, VEC3: 3, VEC4: 4, MAT2: 4, MAT3: 9, MAT4: 16 };

export function fourLegged(file) {
  let names;
  try {
    names = (readModel(file).json.nodes || []).map((n) => n.name || '');
  } catch {
    return false;
  }
  return names.some((n) => /^leg2_\d/.test(n)) && !names.some((n) => /^leg3_\d/.test(n));
}

export function readModel(file) {
  const bytes = fs.readFileSync(file);
  if (bytes.readUInt32LE(0) === 0x46546c67) {
    const len = bytes.readUInt32LE(8);
    let o = 12,
      json = null,
      bin = null;
    while (o < len) {
      const cl = bytes.readUInt32LE(o),
        ct = bytes.readUInt32LE(o + 4),
        c = bytes.subarray(o + 8, o + 8 + cl);
      if (ct === 0x4e4f534a) json = JSON.parse(c.toString('utf8'));
      else if (ct === 0x004e4942) bin = c;
      o += 8 + cl;
    }
    if (!json) throw new Error('a GLB with no JSON chunk');
    return { json, buffers: (json.buffers || []).map((b, i) => (i === 0 && !b.uri ? bin : loadUri(file, b.uri))) };
  }
  const json = JSON.parse(bytes.toString('utf8'));
  return { json, buffers: (json.buffers || []).map((b) => loadUri(file, b.uri)) };
}
function loadUri(file, uri) {
  if (!uri) return null;
  if (/^data:/.test(uri)) return Buffer.from(uri.split(',')[1] || '', 'base64');
  if (/^[a-z]+:/i.test(uri)) return null;
  const p = path.join(path.dirname(file), decodeURIComponent(uri));
  return fs.existsSync(p) ? fs.readFileSync(p) : null;
}

function rawNumber(sz, A, dv, p) {
  if (sz === 1) return A === Int8Array ? dv.getInt8(p) : dv.getUint8(p);
  if (sz === 2) return A === Int16Array ? dv.getInt16(p, true) : dv.getUint16(p, true);
  return A === Float32Array ? dv.getFloat32(p, true) : dv.getUint32(p, true);
}
function readNumber(a, sz, A, mx, dv, p) {
  let v = rawNumber(sz, A, dv, p);
  if (a.normalized && mx) v = Math.max(v / mx, -1);
  return v;
}
export function readAccessor(json, buffers, i) {
  const a = json.accessors[i],
    n = NCOMP[a.type],
    out = new Float64Array(a.count * n);
  const view = (bvIx, off, cnt, ctype, ncomp) => {
    const bv = json.bufferViews[bvIx],
      buf = buffers[bv.buffer];
    if (!buf) throw new Error('accessor ' + i + ': its buffer is missing');
    const [sz, A, mx] = COMP[ctype],
      stride = bv.byteStride || sz * ncomp,
      base = buf.byteOffset + (bv.byteOffset || 0) + (off || 0),
      res = [];
    const dv = new DataView(buf.buffer);
    for (let k = 0; k < cnt; k++)
      for (let c = 0; c < ncomp; c++) {
        const p = base + k * stride + c * sz;
        const v = readNumber(a, sz, A, mx, dv, p);
        res.push(v);
      }
    return res;
  };
  if (a.bufferView !== undefined) out.set(view(a.bufferView, a.byteOffset, a.count, a.componentType, n));
  if (a.sparse) {
    const ix = view(
      a.sparse.indices.bufferView,
      a.sparse.indices.byteOffset,
      a.sparse.count,
      a.sparse.indices.componentType,
      1,
    );
    const vs = view(a.sparse.values.bufferView, a.sparse.values.byteOffset, a.sparse.count, a.componentType, n);
    ix.forEach((t, k) => {
      for (let c = 0; c < n; c++) out[t * n + c] = vs[k * n + c];
    });
  }
  return out;
}

export function trs(node) {
  if (node.matrix) return node.matrix.slice();
  const [x, y, z, w] = node.rotation || [0, 0, 0, 1],
    [sx, sy, sz] = node.scale || [1, 1, 1],
    [tx, ty, tz] = node.translation || [0, 0, 0];
  return [
    (1 - 2 * (y * y + z * z)) * sx,
    2 * (x * y + z * w) * sx,
    2 * (x * z - y * w) * sx,
    0,
    2 * (x * y - z * w) * sy,
    (1 - 2 * (x * x + z * z)) * sy,
    2 * (y * z + x * w) * sy,
    0,
    2 * (x * z + y * w) * sz,
    2 * (y * z - x * w) * sz,
    (1 - 2 * (x * x + y * y)) * sz,
    0,
    tx,
    ty,
    tz,
    1,
  ];
}
export function mul(a, b) {
  const o = new Array(16).fill(0);
  for (let c = 0; c < 4; c++)
    for (let r = 0; r < 4; r++) for (let k = 0; k < 4; k++) o[c * 4 + r] += a[k * 4 + r] * b[c * 4 + k];
  return o;
}
function apply(m, p) {
  return [0, 1, 2].map((r) => m[r] * p[0] + m[4 + r] * p[1] + m[8 + r] * p[2] + m[12 + r]);
}
function jpegSize(b) {
  let o = 2;
  while (o + 9 < b.length) {
    if (b[o] !== 0xff) {
      o++;
      continue;
    }
    const m = b[o + 1];
    if (m >= 0xc0 && m <= 0xcf && m !== 0xc4 && m !== 0xc8 && m !== 0xcc)
      return { w: b.readUInt16BE(o + 7), h: b.readUInt16BE(o + 5) };
    o += 2 + b.readUInt16BE(o + 2);
  }
  return null;
}
function webpSize(b) {
  const f = b.toString('ascii', 12, 16);
  if (f === 'VP8X') return { w: 1 + b.readUIntLE(24, 3), h: 1 + b.readUIntLE(27, 3) };
  if (f === 'VP8L') {
    const v = b.readUInt32LE(21);
    return { w: 1 + (v & 0x3fff), h: 1 + ((v >> 14) & 0x3fff) };
  }
  if (f === 'VP8 ') return { w: b.readUInt16LE(26) & 0x3fff, h: b.readUInt16LE(28) & 0x3fff };
  return null;
}

export function pictureSize(b) {
  if (!b || b.length < 30) return null;
  if (b[0] === 0x89 && b[1] === 0x50) return { w: b.readUInt32BE(16), h: b.readUInt32BE(20) };
  if (b[0] === 0xff && b[1] === 0xd8) {
    return jpegSize(b);
  }
  if (b.toString('ascii', 0, 4) === 'RIFF' && b.toString('ascii', 8, 12) === 'WEBP') {
    return webpSize(b);
  }
  return null;
}

function growWorldBox(json, lo, hi, m, n, w, pr) {
  const a = pr.attributes && json.accessors[pr.attributes.POSITION];
  if (!a || !a.min || !a.max) return;
  for (let c = 0; c < 8; c++) {
    const p = apply(n.skin !== undefined ? m.map((v, k) => (k % 5 === 0 ? 1 : 0)) : w, [
      c & 1 ? a.max[0] : a.min[0],
      c & 2 ? a.max[1] : a.min[1],
      c & 4 ? a.max[2] : a.min[2],
    ]);
    for (let k = 0; k < 3; k++) {
      lo[k] = Math.min(lo[k], p[k]);
      hi[k] = Math.max(hi[k], p[k]);
    }
  }
}
function drawAndSets({ F, W, json, tris, meshTex, pr, who, at, pa, mode }) {
  if (mode === 4) tris += (pr.indices !== undefined ? json.accessors[pr.indices].count : pa.count) / 3;
  else if (mode === 5 || mode === 6)
    tris += Math.max(0, (pr.indices !== undefined ? json.accessors[pr.indices].count : pa.count) - 2);
  else W('S102', who + ' draws mode ' + mode + ' (points or lines), not triangles');
  if (at.NORMAL === undefined) W('S102', who + ' has no NORMAL: readers make flat normals (glTF 2.0)');
  for (const s of meshTex.get(pr.material) || [])
    if (at['TEXCOORD_' + s] === undefined) F('S102', who + ' has a texture on TEXCOORD_' + s + ' but no such uv set');
  if (at.JOINTS_1 !== undefined || at.WEIGHTS_1 !== undefined)
    F('S107', who + ' has a second JOINTS/WEIGHTS set: three.js takes four influences and drops the rest');
  return tris;
}
function weightSums(unweighted, badSum, negative, w) {
  for (let v = 0; v < w.length; v += 4) {
    const s = w[v] + w[v + 1] + w[v + 2] + w[v + 3];
    if (w[v] < 0 || w[v + 1] < 0 || w[v + 2] < 0 || w[v + 3] < 0) negative++;
    if (s === 0) unweighted++;
    else if (Math.abs(s - 1) > 0.02) badSum++;
  }
  return { unweighted, badSum, negative };
}
function versionAndTurns(F, W, json) {
  if (!json.asset || json.asset.version !== '2.0')
    F('S101', 'asset.version is not "2.0" (glTF 2.0: a valid asset MUST give its version)');
  for (const e of json.extensionsRequired || []) {
    if (REFUSED[e]) F('S108', e + ' is required: ' + REFUSED[e]);
    else if (!REQUIRED_OK.includes(e))
      F('S108', e + ' is required and our readers do not take it yet (A9: tell Amazing3D first)');
  }
  {
    const short = (json.nodes || [])
      .filter((n) => n.rotation && 1 - n.rotation.reduce((a, x) => a + x * x, 0) > 1e-9)
      .map((n) => n.name || '?');
    if (short.length)
      W(
        'S151',
        short.length +
          ' node rotations are under unit length (' +
          short.slice(0, 4).join(', ') +
          (short.length > 4 ? ', ...' : '') +
          '): an angle check reads them as turned off their rest; node tools/glbfix.mjs stores them at unit length or a float32 step over (L915)',
      );
  }
  {
    const flat = (json.materials || [])
      .filter(
        (m) =>
          m.extras &&
          m.extras.metal &&
          (((m.pbrMetallicRoughness || {}).metallicFactor ?? 1) < 0.85 ||
            (m.emissiveFactor || [0, 0, 0]).some((v) => v > 0.05)),
      )
      .map((m) => m.name || '?');
    if (flat.length)
      F(
        'S152',
        flat.length +
          ' metal parts are not metal (' +
          flat.slice(0, 4).join(', ') +
          '): metalness under 0.85 or a glow over them, so they read as paint; rebuild with kit rig/export.py 1.47 or later (L920)',
      );
  }
}
function fileBasics(F, W, json) {
  versionAndTurns(F, W, json);
  for (const e of json.extensionsUsed || [])
    if (REFUSED[e] && !(json.extensionsRequired || []).includes(e)) W('S108', e + ' is used: ' + REFUSED[e]);
}
function budgets(opts, info, F, W, kind, tris, verts) {
  if (tris >= 1000 && verts / tris >= 2)
    F(
      'S127',
      verts +
        ' vertices for ' +
        info.triangles +
        ' triangles (' +
        (verts / tris).toFixed(2) +
        ' a triangle): a triangle soup; share vertices and use charted UVs',
    );
  else if (tris >= 1000 && verts / tris > 1.5)
    W(
      'S127',
      verts +
        ' vertices for ' +
        info.triangles +
        ' triangles (' +
        (verts / tris).toFixed(2) +
        ' a triangle): many split vertices; check the UV charts',
    );
  const budget = opts.tris || (kind && kind.tris);
  if (budget && tris > budget)
    (opts.tris ? F : W)(
      'S113',
      info.triangles +
        ' triangles is over the ' +
        budget +
        ' budget' +
        (opts.tris ? '' : ' for a ' + opts.kind + ' (a starting number: give --tris N once the owner sets one)'),
    );
}
function countsAndNodes({ opts, info, F, W, json, kind, tris, verts }) {
  budgets(opts, info, F, W, kind, tris, verts);
  const animated = new Set();
  (json.animations || []).forEach((a) =>
    a.channels.forEach((c) => {
      if (c.target && c.target.node !== undefined) animated.add(c.target.node);
    }),
  );
  (json.nodes || []).forEach((n, i) => {
    if (n.rotation) {
      const l = Math.hypot(...n.rotation);
      if (Math.abs(l - 1) > 1e-3)
        F('S105', 'node ' + (n.name || i) + ' rotation is not a unit quaternion (length ' + l.toFixed(4) + ')');
    }
    if (n.matrix && animated.has(i))
      F('S105', 'node ' + (n.name || i) + ' is animated and has a matrix (glTF 2.0: TRS only)');
  });
  const names = new Map();
  (json.nodes || []).forEach((n) => {
    if (n.name) names.set(n.name, (names.get(n.name) || 0) + 1);
  });
  const twice = [...names].filter(([, c]) => c > 1).map(([k]) => k);
  if (twice.length)
    W('S106', 'node names used twice (clips and parts are found by name): ' + twice.slice(0, 6).join(', '));
}
function scaledNodes(opts, json, propNodes) {
  (json.animations || []).forEach((a) =>
    a.channels.forEach((c) => {
      if (c.target && c.target.path === 'scale' && c.target.node !== undefined) propNodes.add(c.target.node);
    }),
  );
  (json.nodes || []).forEach((n, i) => {
    if ((opts.props || []).includes(n.name)) propNodes.add(i);
  });
  const isSkel = new Set((json.skins || []).flatMap((sk) => sk.joints));
  for (const i of [...propNodes])
    if (isSkel.has(i) && !(opts.props || []).includes(json.nodes[i].name)) propNodes.delete(i);
}
function floorAndSpan(opts, info, F, W, kind, lo) {
  const origin = opts.origin && opts.origin !== 'floor' ? opts.origin : '',
    kindSink = kind && kind.floor ? kind.floor[0] : 0,
    sink = opts.floorSink > 0 ? Math.min(opts.floorSink, MAX_SINK) : kindSink;
  if (opts.floorSink > MAX_SINK)
    W(
      'S106',
      'a declared floorSink of ' +
        opts.floorSink +
        ' m is over the ' +
        MAX_SINK +
        ' m most; ' +
        MAX_SINK +
        ' m is used',
    );
  if (origin && kind && kind.floor) info.floorSkipped = 'origin is "' + origin + '", not the floor';
  if (!origin && kind && kind.floor && (lo[1] < -sink - 1e-6 || lo[1] > kind.floor[1]))
    F(
      'S106',
      'its lowest point is at y ' +
        lo[1].toFixed(3) +
        ' m: a ' +
        opts.kind +
        ' stands on the floor (y 0, +Y up), sinking ' +
        sink +
        ' m at most and floating ' +
        kind.floor[1] +
        ' m at most',
    );
  if (Math.max(...info.size) > 2000 && opts.kind !== 'landscape')
    W('S106', 'it is ' + Math.max(...info.size).toFixed(0) + ' m across: exported in centimetres? (glTF is metres)');
}
function sizeAndFloor(opts, info, F, W, kind, lo, hi) {
  if (opts.height) {
    const h = hi[1] - lo[1],
      d = Math.abs(h - opts.height) / opts.height;
    if (d > (opts.tolerance || 0.1))
      F(
        'S106',
        'it stands ' +
          h.toFixed(3) +
          ' m tall, not ' +
          opts.height +
          ' m (+-' +
          Math.round((opts.tolerance || 0.1) * 100) +
          '%): sizes come from the shared size table, metres, +Y up',
      );
  }
  floorAndSpan(opts, info, F, W, kind, lo);
  if (Math.max(...info.size) < 0.005)
    W('S106', 'it is under 5 mm across: exported in kilometres or scaled to nothing?');
}
function clipsAsked(opts, info, F, W, json, buffers) {
  info.clips = (json.animations || []).map((a) => a.name || '');
  const seen = new Set();
  for (const c of info.clips) {
    if (!c) W('S114', 'a clip with no name (games ask for clips by name)');
    else if (seen.has(c)) F('S114', 'clip "' + c + '" is there twice');
    seen.add(c);
  }
  (json.animations || []).forEach((a) =>
    a.samplers.forEach((s, si) => {
      try {
        const t = readAccessor(json, buffers, s.input),
          o = json.accessors[s.output].count,
          interp = s.interpolation || 'LINEAR';
        for (let k = 1; k < t.length; k++)
          if (Number.isNaN(t[k]) || Number.isNaN(t[k - 1]) || t[k] <= t[k - 1]) {
            F('S114', 'clip "' + a.name + '" sampler ' + si + ' has key times that do not rise');
            break;
          }
        if (t[0] < 0) F('S114', 'clip "' + a.name + '" starts before time 0');
        const per = interp === 'CUBICSPLINE' ? 3 : 1,
          ch = a.channels.find((c) => c.sampler === si),
          mw = ch && ch.target.path === 'weights' ? Math.max(1, o / (t.length * per)) : 1;
        if (o !== t.length * per * mw)
          F(
            'S114',
            'clip "' + a.name + '" sampler ' + si + ' has ' + o + ' values for ' + t.length + ' keys (' + interp + ')',
          );
      } catch (e) {
        F('S114', 'clip "' + a.name + '" unreadable: ' + e.message);
      }
    }),
  );
  for (const c of opts.clips || []) if (!seen.has(c)) F('S115', 'clip "' + c + '" is missing (asked for with --clips)');
}
function skinsAndClips({ opts, info, F, W, json, buffers, kind, skinnedPrims }) {
  if (opts.deep) deepCheck(json, buffers, F, W, info, opts);
  info.skins = (json.skins || []).map((s) => s.joints.length);
  if (kind && kind.rigged && !(json.skins || []).length)
    F('S112', 'a ' + opts.kind + ' with no skeleton: every character can move (AGENTS.md rule 7)');
  if (kind && kind.rigged && (json.skins || []).length && !skinnedPrims)
    F('S112', 'a skeleton with no skinned mesh on it');
  clipsAsked(opts, info, F, W, json, buffers);
}
function scenePhysics(F, scene) {
  const ph = scene && scene.extras && scene.extras.sotcPhysics;
  if (ph !== undefined) for (const b of checkPhysicsData(ph)) F('S116', 'extras.sotcPhysics: ' + b);
}
function materialsAndMeshes(opts, info, F, W, json, buffers, kind) {
  (json.materials || []).forEach((m, i) => {
    const p = m.pbrMetallicRoughness || {};
    for (const k of ['metallicFactor', 'roughnessFactor'])
      if (p[k] !== undefined && !(p[k] >= 0 && p[k] <= 1))
        F('S104', 'material ' + (m.name || i) + ' ' + k + ' ' + p[k] + ' is outside 0..1');
    if (p.baseColorFactor && !p.baseColorFactor.every((v) => v >= 0 && v <= 1))
      F('S104', 'material ' + (m.name || i) + ' baseColorFactor outside 0..1');
  });
  let tris = 0,
    verts = 0,
    skinnedPrims = 0,
    unweighted = 0,
    badSum = 0,
    negative = 0;
  const meshTex = new Map();
  (json.materials || []).forEach((m, i) => {
    const sets = [];
    const p = m.pbrMetallicRoughness || {};
    for (const t of [
      p.baseColorTexture,
      p.metallicRoughnessTexture,
      m.normalTexture,
      m.occlusionTexture,
      m.emissiveTexture,
    ])
      if (t) sets.push(t.texCoord || 0);
    meshTex.set(i, sets);
  });
  (json.meshes || []).forEach((me, mi) =>
    me.primitives.forEach((pr, pi) => {
      const who = 'mesh ' + (me.name || mi) + '/' + pi,
        at = pr.attributes || {};
      if (at.POSITION === undefined) {
        F('S102', who + ' has no POSITION');
        return;
      }
      const pa = json.accessors[at.POSITION];
      if (!pa.min || !pa.max) F('S102', who + ' POSITION has no min/max (glTF 2.0: it MUST)');
      const mode = pr.mode === undefined ? 4 : pr.mode;
      verts += pa.count;
      tris = drawAndSets({ F, W, json, tris, meshTex, pr, who, at, pa, mode });
      if (at.JOINTS_0 !== undefined && at.WEIGHTS_0 !== undefined) {
        skinnedPrims++;
        try {
          const w = readAccessor(json, buffers, at.WEIGHTS_0);
          ({ unweighted, badSum, negative } = weightSums(unweighted, badSum, negative, w));
        } catch (e) {
          F('S103', who + ' weights unreadable: ' + e.message);
        }
      }
      if (opts.decode !== false) {
        try {
          const p = readAccessor(json, buffers, at.POSITION);
          if (p.some((v) => !Number.isFinite(v))) F('S102', who + ' has a point that is not a number');
        } catch (e) {
          F('S102', who + ' positions unreadable: ' + e.message);
        }
      }
    }),
  );
  if (negative) F('S103', negative + ' vertices have a negative weight (glTF 2.0: MUST NOT)');
  if (unweighted) F('S103', unweighted + ' skinned vertices are on no bone (every point on a bone, AGENTS.md rule 7)');
  if (badSum)
    F(
      'S103',
      badSum + ' vertices have weights that do not add up to 1 (glTF 2.0: SHOULD be as close to 1 as possible)',
    );
  info.triangles = Math.round(tris);
  info.vertices = verts;
  countsAndNodes({ opts, info, F, W, json, kind, tris, verts });
  const lo = [Infinity, Infinity, Infinity],
    hi = [-Infinity, -Infinity, -Infinity];
  const scene = json.scenes && json.scenes[json.scene || 0];
  const propNodes = new Set();
  scaledNodes(opts, json, propNodes);
  info.props = [...propNodes].map((i) => json.nodes[i].name || String(i));
  const walk = (ix, m) => {
    const n = json.nodes[ix],
      w = mul(m, trs(n));
    if (propNodes.has(ix) || /(^|_)fire[_-]/i.test(n.name || '')) return;
    if (n.mesh !== undefined)
      for (const pr of json.meshes[n.mesh].primitives) {
        growWorldBox(json, lo, hi, m, n, w, pr);
      }
    for (const ch of n.children || []) walk(ch, w);
  };
  const I = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1];
  if (scene) for (const r of scene.nodes || []) walk(r, I);
  if (Number.isFinite(lo[0])) {
    info.size = hi.map((v, k) => +(v - lo[k]).toFixed(3));
    info.floor = +lo[1].toFixed(3);
    sizeAndFloor(opts, info, F, W, kind, lo, hi);
  }
  return { skinnedPrims, scene };
}
export function checkModel(model, opts = {}) {
  const fails = [],
    warns = [],
    info = {};
  const F = (id, s) => fails.push(id + ' ' + s),
    W = (id, s) => warns.push(id + ' ' + s);
  const { json, buffers } = model,
    kind = opts.kind ? KINDS[opts.kind] : null;
  if (opts.kind && !kind) {
    F('S100', 'unknown kind "' + opts.kind + '" (one of ' + Object.keys(KINDS).join(', ') + ')');
    return { fails, warns, info };
  }
  fileBasics(F, W, json);
  const ext = (u) => typeof u === 'string' && /^[a-z][a-z0-9+.-]*:/i.test(u) && !/^data:/i.test(u);
  (json.buffers || []).forEach((b, i) => {
    if (ext(b.uri))
      F('S109', 'buffer ' + i + ' comes from another site (' + b.uri.slice(0, 60) + '): every file is our own');
    else if (!buffers[i]) F('S109', 'buffer ' + i + ' is missing');
  });
  (json.images || []).forEach((im, i) => {
    if (ext(im.uri)) F('S109', 'image ' + i + ' comes from another site: every picture is our own');
    if (im.mimeType && !MIME_OK.includes(im.mimeType))
      F('S110', 'image ' + i + ' is ' + im.mimeType + ' (JPEG, PNG or WebP only)');
    if (im.mimeType === 'image/webp' && !(json.extensionsUsed || []).includes('EXT_texture_webp'))
      F('S110', 'image ' + i + ' is WebP without EXT_texture_webp');
    let b = null;
    if (im.bufferView !== undefined) {
      const bv = json.bufferViews[im.bufferView],
        buf = buffers[bv.buffer];
      if (buf) b = buf.subarray(bv.byteOffset || 0, (bv.byteOffset || 0) + bv.byteLength);
    }
    const s = pictureSize(b);
    if (s && Math.max(s.w, s.h) > (opts.maxPicture || MAX_PICTURE))
      F(
        'S111',
        'image ' + i + ' is ' + s.w + 'x' + s.h + ' (' + (opts.maxPicture || MAX_PICTURE) + ' px at most, VR standard 8)',
      );
  });
  const { skinnedPrims, scene } = materialsAndMeshes(opts, info, F, W, json, buffers, kind);
  skinsAndClips({ opts, info, F, W, json, buffers, kind, skinnedPrims });
  scenePhysics(F, scene);
  return { fails, warns, info };
}

function indexAndBounds({ json, F, W, pr, who, at, P, nv, I }) {
  if ((pr.mode === undefined ? 4 : pr.mode) !== 4) return true;
  let bad = 0;
  for (const v of I) if (v >= nv || v < 0 || !Number.isInteger(v)) bad++;
  if (bad) {
    F('S130', who + ' has ' + bad + ' indices past its ' + nv + ' vertices');
    return true;
  }
  const a = json.accessors[at.POSITION];
  if (a.min && a.max) {
    const mn = [Infinity, Infinity, Infinity],
      mx = [-Infinity, -Infinity, -Infinity];
    for (let k = 0; k < P.length; k++) {
      mn[k % 3] = Math.min(mn[k % 3], P[k]);
      mx[k % 3] = Math.max(mx[k % 3], P[k]);
    }
    const off = Math.max(...mn.map((v, k) => Math.abs(v - a.min[k])), ...mx.map((v, k) => Math.abs(v - a.max[k])));
    if (off > 1e-4)
      W('S135', who + ' POSITION min/max are off the data by ' + off.toFixed(4) + ' m (wrong bounds cull it wrongly)');
  }
  return false;
}
function jointsInRange(F, acc, sk, who, at) {
  if (sk && at.JOINTS_0 !== undefined) {
    const J = acc(at.JOINTS_0);
    let out = 0;
    for (const j of J) if (j >= sk.joints.length) out++;
    if (out) F('S136', who + ': ' + out + " joint indices past the skin's " + sk.joints.length + ' joints');
  }
}
function normalsAndJoints(F, W, acc, sk, who, at) {
  if (at.NORMAL !== undefined) {
    const N = acc(at.NORMAL);
    let off = 0;
    for (let k = 0; k < N.length; k += 3) if (Math.abs(Math.hypot(N[k], N[k + 1], N[k + 2]) - 1) > 0.01) off++;
    if (off) W('S132', who + ': ' + off + ' normals are not unit length (light reads wrong there)');
  }
  jointsInRange(F, acc, sk, who, at);
}
function weldEdges(W, who, P, nv, I, key, id) {
  for (let v = 0; v < nv; v++) {
    const k = Math.round(P[3 * v] * 1e4) + ',' + Math.round(P[3 * v + 1] * 1e4) + ',' + Math.round(P[3 * v + 2] * 1e4);
    if (!key.has(k)) key.set(k, key.size);
    id[v] = key.get(k);
  }
  let degen = 0;
  const edges = new Map(),
    parent = Int32Array.from({ length: key.size }, (_, k) => k);
  const find = (x) => {
    while (parent[x] !== x) {
      parent[x] = parent[parent[x]];
      x = parent[x];
    }
    return x;
  };
  for (let t = 0; t + 2 < I.length; t += 3) {
    const [a0, b0, c0] = [I[t], I[t + 1], I[t + 2]],
      [a1, b1, c1] = [id[a0], id[b0], id[c0]];
    const ux = P[3 * b0] - P[3 * a0],
      uy = P[3 * b0 + 1] - P[3 * a0 + 1],
      uz = P[3 * b0 + 2] - P[3 * a0 + 2],
      vx = P[3 * c0] - P[3 * a0],
      vy = P[3 * c0 + 1] - P[3 * a0 + 1],
      vz = P[3 * c0 + 2] - P[3 * a0 + 2];
    if (Math.hypot(uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx) < 1e-12) {
      degen++;
      continue;
    }
    for (const [p, q] of [
      [a1, b1],
      [b1, c1],
      [c1, a1],
    ]) {
      const e = p < q ? p + ':' + q : q + ':' + p;
      edges.set(e, (edges.get(e) || 0) + 1);
      parent[find(p)] = find(q);
    }
  }
  if (degen > Math.max(2, (I.length / 3) * 0.001)) W('S131', who + ': ' + degen + ' triangles have no area');
  return { edges, find };
}
function bodyRims({ bodyHoles, ni, who, nv, id, edges, Wp, rim }) {
  for (const [e, c] of edges) if (c === 1) for (const x of e.split(':')) rim.add(+x);
  if (rim.size) {
    const pts = [];
    const firstOf = new Map();
    for (let v = 0; v < nv; v++) if (!firstOf.has(id[v])) firstOf.set(id[v], v);
    for (const w of rim) {
      const v = firstOf.get(w);
      pts.push([Wp[3 * v], Wp[3 * v + 1], Wp[3 * v + 2]]);
    }
    bodyHoles.push({ who, ni, pts });
  }
}
function looseBits({ laid, ni, who, P, nv, id, find, Wp, size, box }) {
  for (let v = 0; v < nv; v++) {
    const r = find(id[v]);
    size.set(r, (size.get(r) || 0) + 1);
    const b = box.get(r) || [Infinity, Infinity, Infinity, -Infinity, -Infinity, -Infinity];
    for (let k = 0; k < 3; k++) {
      b[k] = Math.min(b[k], P[3 * v + k]);
      b[k + 3] = Math.max(b[k + 3], P[3 * v + k]);
    }
    box.set(r, b);
  }
  if (size.size > 1 && size.size < 400) {
    const big = [...size].filter(([, c]) => c >= nv * 0.01).map(([r]) => box.get(r));
    const near = (b, g) => ![0, 1, 2].some((k) => b[k] > g[k + 3] + 0.02 || b[k + 3] < g[k] - 0.02);
    let small = [...size].filter(([, c]) => c < nv * 0.01).map(([r]) => Object.assign(box.get(r), { r })),
      grew = true;
    while (grew) {
      grew = false;
      small = small.filter((b) => {
        if (big.some((g) => near(b, g))) {
          big.push(b);
          grew = true;
          return false;
        }
        return true;
      });
    }
    if (small.length) {
      const sum = new Map();
      for (let v = 0; v < nv; v++) {
        const r = find(id[v]),
          s = sum.get(r) || [0, 0, 0, 0];
        s[0] += Wp[3 * v];
        s[1] += Wp[3 * v + 1];
        s[2] += Wp[3 * v + 2];
        s[3]++;
        sum.set(r, s);
      }
      laid.push({
        who,
        ni,
        pts: small.map((b) => {
          const s = sum.get(b.r);
          return [s[0] / s[3], s[1] / s[3], s[2] / s[3]];
        }),
      });
    }
  }
}
export function deepCheck(json, buffers, F, W, info, opts = {}) {
  const acc = (i) => readAccessor(json, buffers, i);
  (json.skins || []).forEach((sk, si) => {
    if (sk.inverseBindMatrices !== undefined && json.accessors[sk.inverseBindMatrices].count !== sk.joints.length)
      F(
        'S136',
        'skin ' +
          si +
          ' has ' +
          json.accessors[sk.inverseBindMatrices].count +
          ' inverse bind matrices for ' +
          sk.joints.length +
          ' joints (glTF 2.0: one each)',
      );
    for (const j of sk.joints) if (!json.nodes[j]) F('S136', 'skin ' + si + ' names joint ' + j + ', which is no node');
  });
  const bodyHoles = [],
    placed = [],
    laid = [],
    looseIn = [];
  let loose = 0;
  const par = {};
  (json.nodes || []).forEach((n, i) =>
    (n.children || []).forEach((c) => {
      par[c] = i;
    }),
  );
  const worldOf = (i) => worldMatrix(json, par, i);
  (json.nodes || []).forEach((n, ni) => {
    if (n.mesh === undefined) return;
    const WM = n.skin !== undefined ? null : worldOf(ni);
    const me = json.meshes[n.mesh],
      sk = n.skin !== undefined ? json.skins[n.skin] : null;
    me.primitives.forEach((pr, pi) => {
      const who = 'mesh ' + (n.name || me.name || n.mesh) + '/' + pi,
        at = pr.attributes || {};
      if (at.POSITION === undefined) return;
      const P = acc(at.POSITION),
        nv = P.length / 3,
        I = pr.indices !== undefined ? acc(pr.indices) : Float64Array.from({ length: nv }, (_, k) => k);
      if (indexAndBounds({ json, F, W, pr, who, at, P, nv, I })) return;
      normalsAndJoints(F, W, acc, sk, who, at);
      const key = new Map(),
        id = new Int32Array(nv);
      const { edges, find } = weldEdges(W, who, P, nv, I, key, id);
      const Wp = WM
        ? Float64Array.from({ length: P.length }, (_, k) => {
            const v = k - (k % 3);
            return WM[k % 3] * P[v] + WM[4 + (k % 3)] * P[v + 1] + WM[8 + (k % 3)] * P[v + 2] + WM[12 + (k % 3)];
          })
        : P;
      placed.push({ who, P: Wp, I, ni });
      if (/^(body|skin)$|base-?body|^Human/i.test(n.name || me.name || '')) {
        const rim = new Set();
        bodyRims({ bodyHoles, ni, who, nv, id, edges, Wp, rim });
      }
      const size = new Map(),
        box = new Map();
      looseBits({ laid, ni, who, P, nv, id, find, Wp, size, box });
    });
  });
  for (const h of bodyHoles) {
    const bare = rimBare(
      h.pts,
      placed.filter((q) => q.ni !== h.ni),
      0.01,
    );
    if (bare.length)
      W(
        'S133',
        h.who +
          ': ' +
          bare.length +
          ' of ' +
          h.pts.length +
          ' open skin points have nothing within 1 cm over them, around ' +
          bare
            .slice(0, 3)
            .map((p) => '[' + p.map((v) => v.toFixed(2)).join(', ') + ']')
            .join(' ') +
          ' (a hole a player can see into: L242, A11)',
      );
  }
  for (const l of laid) {
    const n_ = rimBare(
      l.pts,
      placed.filter((q) => q.ni !== l.ni),
      0.03,
    ).length;
    if (n_) {
      loose += n_;
      looseIn.push(l.who + ' ' + n_);
    }
  }
  headCheck(json, buffers, F, W, info, opts);
  shoulderCheck(json, buffers, F, W, info, opts);
  lookCheck(json, buffers, F, W, info, opts);
  if (loose)
    W(
      'S134',
      loose +
        ' small loose pieces float clear of the rest of their mesh and of every other mesh (' +
        looseIn.slice(0, 4).join(', ') +
        '; a ghost scrap or a detached part? look at each)',
    );
  const used = { materials: new Set(), images: new Set(), textures: new Set(), meshes: new Set() };
  (json.nodes || []).forEach((n) => {
    if (n.mesh !== undefined) used.meshes.add(n.mesh);
  });
  (json.meshes || []).forEach((m) =>
    m.primitives.forEach((p) => {
      if (p.material !== undefined) used.materials.add(p.material);
    }),
  );
  const texOf = (o) => {
    if (!o || typeof o !== 'object') return;
    if (Number.isInteger(o.index)) used.textures.add(o.index);
    for (const v of Object.values(o)) if (v && typeof v === 'object') texOf(v);
  };
  (json.materials || []).forEach((m, i) => {
    if (used.materials.has(i)) texOf(m);
  });
  (json.textures || []).forEach((t, i) => {
    if (!used.textures.has(i)) return;
    if (t.source !== undefined) used.images.add(t.source);
    for (const e of Object.values(t.extensions || {})) if (e.source !== undefined) used.images.add(e.source);
  });
  const unused = [
    ['materials', json.materials],
    ['images', json.images],
    ['meshes', json.meshes],
  ]
    .map(([k, l]) => [k, (l || []).length - used[k].size])
    .filter(([, c]) => c > 0);
  if (unused.length)
    W('S137', 'carried but never used: ' + unused.map(([k, c]) => c + ' ' + k).join(', ') + ' (bytes for nothing)');
  info.deep = true;
}

function worldMatrix(json, par, i) {
  let m = trs(json.nodes[i]);
  for (let q = par[i]; q !== undefined; q = par[q]) m = mul(trs(json.nodes[q]), m);
  return m;
}

export function rimBareOf(model) {
  const { json, buffers } = model,
    par = {};
  (json.nodes || []).forEach((n, i) =>
    (n.children || []).forEach((c) => {
      par[c] = i;
    }),
  );
  const worldOf = (i) => worldMatrix(json, par, i);
  const others = [];
  (json.nodes || []).forEach((n, ni) => {
    if (n.mesh === undefined || /^(body|skin)$|base-?body|^Human/i.test(n.name || json.meshes[n.mesh].name || ''))
      return;
    const WM = n.skin !== undefined ? null : worldOf(ni);
    for (const pr of json.meshes[n.mesh].primitives) {
      if (!pr.attributes || pr.attributes.POSITION === undefined) continue;
      const P = readAccessor(json, buffers, pr.attributes.POSITION),
        nv = P.length / 3;
      const W = WM
        ? Float64Array.from({ length: P.length }, (_, k) => {
            const v = k - (k % 3);
            return WM[k % 3] * P[v] + WM[4 + (k % 3)] * P[v + 1] + WM[8 + (k % 3)] * P[v + 2] + WM[12 + (k % 3)];
          })
        : P;
      others.push({
        P: W,
        I:
          pr.indices !== undefined
            ? readAccessor(json, buffers, pr.indices)
            : Float64Array.from({ length: nv }, (_, k) => k),
      });
    }
  });
  return (pts) => rimBare(pts, others, 0.01).length > pts.length / 2;
}
export const HEAD = { minCarried: 0.45, minDepth: 0.7, minRise: 0.45 };
function shownPoints(I, shown) {
  if (I) {
    for (let t = 0; t + 2 < I.length; t += 3)
      if (I[t] !== I[t + 1] && I[t + 1] !== I[t + 2] && I[t] !== I[t + 2])
        shown[I[t]] = shown[I[t + 1]] = shown[I[t + 2]] = 1;
  } else shown.fill(1);
}
function headEarWeight(hk, isEar, J, Wt, v, w, ear) {
  for (let k = 0; k < 4; k++) {
    if (isEar[J[4 * v + k]]) ear += Wt[4 * v + k];
    else if (hk.has(J[4 * v + k])) w += Wt[4 * v + k];
  }
  return { w, ear };
}
function headPoint({ jp, isS, lo, hiB, own, hidden, sTop, P, shown, v, w }) {
  if (w >= 0.5) {
    own++;
    if (!shown[v]) hidden++;
    for (let k = 0; k < 3; k++) {
      lo[k] = Math.min(lo[k], P[3 * v + k]);
      hiB[k] = Math.max(hiB[k], P[3 * v + k]);
    }
  }
  let bk = 0,
    bd = Infinity;
  for (let k = 0; k < jp.length; k++) {
    const dd = (P[3 * v] - jp[k][0]) ** 2 + (P[3 * v + 1] - jp[k][1]) ** 2 + (P[3 * v + 2] - jp[k][2]) ** 2;
    if (dd < bd) {
      bd = dd;
      bk = k;
    }
  }
  if (isS[bk] && w < 0.5) sTop = Math.max(sTop, P[3 * v + 1]);
  return { own, hidden, sTop, bk };
}
function bodyBoneOf(hk, J, Wt, v, b) {
  for (let k = 0; k < 4; k++) if (!hk.has(J[4 * v + k]) && (b < 0 || Wt[4 * v + k] > Wt[4 * v + b])) b = k;
  return b;
}
function worldPlaces(json) {
  const Wm = {},
    sc = (json.scenes || [])[json.scene || 0],
    go = (i, m) => {
      Wm[i] = mul(m, trs(json.nodes[i]));
      for (const c of json.nodes[i].children || []) go(c, Wm[i]);
    };
  if (sc) for (const r of sc.nodes || []) go(r, [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]);
  return Wm;
}
function growByBox(lo, hiB, Wm, i, a) {
  if (!a || !a.min) return;
  for (let c = 0; c < 8; c++) {
    const p = apply(Wm[i], [c & 1 ? a.max[0] : a.min[0], c & 2 ? a.max[1] : a.min[1], c & 4 ? a.max[2] : a.min[2]]);
    for (let k = 0; k < 3; k++) {
      lo[k] = Math.min(lo[k], p[k]);
      hiB[k] = Math.max(hiB[k], p[k]);
    }
  }
}
function growByRigid(json, lo, hiB, Wm, i, n) {
  if (n.mesh === undefined || n.skin !== undefined || !Wm[i]) return;
  for (const pr of json.meshes[n.mesh].primitives) {
    const a = json.accessors[(pr.attributes || {}).POSITION];
    growByBox(lo, hiB, Wm, i, a);
  }
}
function headSkin(F, info, own, hidden, rigid, name) {
  info.headHidden = own ? +(hidden / own).toFixed(3) : 0;
  if (own > 50 && hidden / own > 0.1)
    F(
      'S138',
      Math.round((hidden / own) * 100) +
        "% of the head's skin is hidden (its triangles emptied, as under clothes): the head shows holes; only skin a piece truly covers is hidden",
    );
  const say = ' (if it has no head by design, say "head": "none" in its .meta.json)';
  if (!own && !rigid) {
    F(
      'S138',
      'the head bone "' +
        name +
        '" carries no skin and no part: the head is a clump of the body, not its own part' +
        say,
    );
    return true;
  }
  return false;
}
function headCarry(info, by, near, carried, inW) {
  for (const q of inW) if (!q[2]) by[q[3]] = (by[q[3]] || 0) + 1;
  info.head.near = near;
  info.head.carried = near ? +(carried / near).toFixed(2) : 0;
}
function headPointRead({ T, hk, isEar, J, Wt, jp, isS, lo, hiB, P, shown, names, by, NP, v }) {
  const { w, ear } = headEarWeight(hk, isEar, J, Wt, v, 0, 0);
  if (ear >= 0.5) return;
  const { own, hidden, sTop, bk } = headPoint({
    jp,
    isS,
    lo,
    hiB,
    own: T.own,
    hidden: T.hidden,
    sTop: T.sTop,
    P,
    shown,
    v,
    w,
  });
  Object.assign(T, { own, hidden, sTop });
  if (!hk.has(bk)) return;
  T.near++;
  T.nearTop = Math.max(T.nearTop, P[3 * v + 1]);
  T.nearBot = Math.min(T.nearBot, P[3 * v + 1]);
  if (w >= 0.5) {
    T.carried++;
    NP.push([P[3 * v], P[3 * v + 2], 1, null]);
    return;
  }
  const b = bodyBoneOf(hk, J, Wt, v, -1);
  if (b < 0) return;
  const nm = names[J[4 * v + b]] || '?';
  by[nm] = (by[nm] || 0) + 1;
  NP.push([P[3 * v], P[3 * v + 2], 0, nm]);
}
function sayHead({ F, opts, name, near, carried, own, top, dw, rise, wide, deep }) {
  if (near > 50 && carried / near < HEAD.minCarried)
    F(
      'S138',
      'only ' +
        Math.round((carried / near) * 100) +
        '% of the skin around the head bone "' +
        name +
        '" moves with it (the rest rides on ' +
        top +
        '): the head is a lump of the body, not a head',
    );
  if (own > 50 && dw < HEAD.minDepth)
    F(
      'S138',
      'the head is ' +
        wide.toFixed(3) +
        ' m wide but only ' +
        deep.toFixed(3) +
        ' m deep (' +
        dw.toFixed(2) +
        ', ' +
        HEAD.minDepth +
        ' at least): a flat front panel, not a head',
    );
  if (rise !== null && near > 50 && rise < HEAD.minRise && opts.head !== 'sunk')
    F(
      'S138',
      "the head's top is only " +
        rise.toFixed(2) +
        " of a head's height above the shoulders (" +
        HEAD.minRise +
        ' at least): a face on the chest, the head sunk into the shoulders',
    );
}
function headSkinRead({ json, buffers, F, info, opts, acc, sk0, joints, names, hi }) {
  const hs = branchOf(childMap(json), hi);
  const jp = jointPlaces(json, buffers, sk0);
  const hk = new Set(joints.map((j, k) => (hs.has(j) ? k : -1)).filter((k) => k >= 0));
  const isS = names.map((n, k) => !hk.has(k) && /shoulder|clavicle|upper_?arm|^arm_1|^arm[._]?[LR]?$/i.test(n));
  const lo = [Infinity, Infinity, Infinity],
    hiB = [-Infinity, -Infinity, -Infinity],
    NP = [];
  let by = {};
  const T = { near: 0, carried: 0, own: 0, hidden: 0, nearTop: -Infinity, nearBot: Infinity, sTop: -Infinity };
  const isEar = names.map((n) => /^(ear|feeler|antenna|horn[._])/i.test(n));
  (json.nodes || []).forEach((n) => {
    if (n.mesh === undefined || n.skin === undefined || String(json.skins[n.skin].joints) !== String(sk0.joints))
      return;
    for (const pr of json.meshes[n.mesh].primitives) {
      const at = pr.attributes || {};
      if (at.JOINTS_0 === undefined || at.WEIGHTS_0 === undefined) continue;
      const P = acc(at.POSITION),
        J = acc(at.JOINTS_0),
        Wt = acc(at.WEIGHTS_0),
        I = pr.indices !== undefined ? acc(pr.indices) : null,
        shown = new Uint8Array(P.length / 3);
      shownPoints(I, shown);
      for (let v = 0; v < P.length / 3; v++)
        headPointRead({ T, hk, isEar, J, Wt, jp, isS, lo, hiB, P, shown, names, by, NP, v });
    }
  });
  const { own, hidden, nearTop, nearBot, sTop } = T;
  let { near, carried } = T;
  const rigid = [...hs].filter((i) => json.nodes[i].mesh !== undefined).length,
    name = json.nodes[hi].name;
  if (own > 50 && rigid) {
    const Wm = worldPlaces(json);
    for (const i of hs) {
      const n = json.nodes[i];
      growByRigid(json, lo, hiB, Wm, i, n);
    }
  }
  const nH = Math.max(1, Math.round(+opts.heads || 1));
  const dw = own ? (hiB[2] - lo[2]) / Math.max((hiB[0] - lo[0]) / nH, 1e-6) : 0,
    hh = nearTop - nearBot,
    rise = near && sTop > -Infinity && hh > 0 ? (nearTop - sTop) / hh : null;
  info.head = {
    bone: name,
    near,
    carried: near ? +(carried / near).toFixed(2) : 0,
    depthOverWidth: +dw.toFixed(2),
    riseOverShoulders: rise === null ? null : +rise.toFixed(2),
    rigidParts: rigid,
  };
  if (headSkin(F, info, own, hidden, rigid, name)) return;
  if (opts.head === 'sunk' && own > 50) {
    const inW = NP.filter(
      (q) => q[0] >= lo[0] - 0.05 && q[0] <= hiB[0] + 0.05 && q[1] >= lo[2] - 0.05 && q[1] <= hiB[2] + 0.05,
    );
    near = inW.length;
    carried = inW.filter((q) => q[2]).length;
    by = {};
    headCarry(info, by, near, carried, inW);
  }
  const top = Object.entries(by)
    .sort((a, b) => b[1] - a[1])
    .slice(0, 2)
    .map(([k, c]) => k + ' ' + c)
    .join(', ');
  sayHead({ F, opts, name, near, carried, own, top, dw, rise, wide: (hiB[0] - lo[0]) / nH, deep: hiB[2] - lo[2] });
}
export function headCheck(json, buffers, F, W, info, opts = {}) {
  const acc = (i) => readAccessor(json, buffers, i),
    sk0 = (json.skins || [])[0];
  if (!sk0 || sk0.inverseBindMatrices === undefined) return;
  if (opts.head === 'none') {
    info.head = { none: true };
    return;
  }
  const joints = sk0.joints,
    names = joints.map((j) => (json.nodes[j] || {}).name || ''),
    hiK = names.findIndex((n) => /head$/i.test(n) && !/end|top|tip/i.test(n));
  if (hiK < 0) return;
  const hi = joints[hiK];
  return headSkinRead({ json, buffers, F, info, opts, acc, sk0, joints, names, hi });
}

export const SHOULDER = { minBlend: 0.1, minTopOverMid: 0.9 };
export function jointPlaces(json, buffers, sk) {
  const IB = readAccessor(json, buffers, sk.inverseBindMatrices);
  return sk.joints.map((j, k) => {
    const m = IB.slice(16 * k, 16 * k + 16),
      [a, d, g, b, e, h, c, f, i] = [m[0], m[1], m[2], m[4], m[5], m[6], m[8], m[9], m[10]],
      t = [m[12], m[13], m[14]];
    const det = a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g) || 1,
      inv = [
        [e * i - f * h, c * h - b * i, b * f - c * e],
        [f * g - d * i, a * i - c * g, c * d - a * f],
        [d * h - e * g, b * g - a * h, a * e - b * d],
      ];
    return [0, 1, 2].map((r) => -(inv[r][0] * t[0] + inv[r][1] * t[1] + inv[r][2] * t[2]) / det);
  });
}
function armWeights({ S, ak, win, mid, P, Jn, Wt, I, nv, wa, d, shown }) {
  for (let v = 0; v < nv; v++) {
    let w = 0;
    for (let q = 0; q < 4; q++) if (ak.has(Jn[4 * v + q])) w += Wt[4 * v + q];
    wa[v] = w;
    d[v] = Math.hypot(P[3 * v] - S[0], P[3 * v + 1] - S[1], P[3 * v + 2] - S[2]);
  }
  let span = 0,
    a0 = 0,
    b0 = 0;
  const m0 = mid.length;
  for (let t = 0; t + 2 < I.length; t += 3) {
    const a = I[t],
      b = I[t + 1],
      c = I[t + 2];
    if (a === b || b === c || a === c) continue;
    shown[a] = shown[b] = shown[c] = 1;
    if (
      (d[a] < 1.2 * win || d[b] < 1.2 * win || d[c] < 1.2 * win) &&
      Math.max(wa[a], wa[b], wa[c]) >= 0.5 &&
      Math.min(wa[a], wa[b], wa[c]) < 0.5
    )
      span++;
  }
  return { span, a0, b0, m0 };
}
function countBlend(blend, wa, v) {
  if (wa[v] > 0.1 && wa[v] < 0.9) blend++;
  return blend;
}
function armWidthAt({ S, L, u, top, mid, P, wa, v }) {
  if (wa[v] >= 0.5) {
    const tt = (P[3 * v] - S[0]) * u[0] + (P[3 * v + 1] - S[1]) * u[1] + (P[3 * v + 2] - S[2]) * u[2],
      rr = Math.hypot(P[3 * v] - S[0] - u[0] * tt, P[3 * v + 1] - S[1] - u[1] * tt, P[3 * v + 2] - S[2] - u[2] * tt);
    if (tt > 0.08 * L && tt < 0.22 * L) top.push(rr);
    else if (tt > 0.4 * L && tt < 0.6 * L) mid.push(rr);
  }
}
function pastClavicle(nm, kids, kOf, r, s) {
  if (/clavicle|shoulder/i.test(nm(r))) {
    const c = (kids[r] || []).find((c) => kOf.has(c));
    if (c !== undefined) s = c;
  }
  return s;
}
function fatArm(nm, arms, s, L, scan, st) {
  if (!st.joined && st.armNear && !st.body) {
    const m = st.mid.slice().sort((x, y) => x - y),
      ar = m.length ? m[Math.floor(m.length * 0.9)] : 0;
    if (2 * ar > L) {
      const t2 = scan(2 * ar, true);
      t2.top = st.top;
      t2.mid = st.mid;
      st = t2;
    }
  }
  if (!st.armNear) {
    const m = st.mid.slice().sort((x, y) => x - y),
      ar = m.length ? m[Math.floor(m.length * 0.9)] : 0;
    if (1.3 * ar > 0.5 * L) {
      const t2 = scan(1.3 * ar, true);
      t2.top = st.top;
      t2.mid = st.mid;
      st = t2;
    }
  }
  const { near, armNear, blend, joined, top, mid } = st;
  const p90 = (a) => {
      a.sort((x, y) => x - y);
      return a.length ? a[Math.floor(a.length * 0.9)] : 0;
    },
    tm = p90(mid) ? +(p90(top) / p90(mid)).toFixed(2) : null;
  arms.push({ bone: nm(s), near, armNear, joined, blend: near ? +(blend / near).toFixed(2) : 0, topOverMid: tm });
}
function shoulderRead(info, nm, arms, s, L, scan) {
  if (!scan(Infinity).armNear) {
    info.armsUnused ||= [];
    info.armsUnused.push(nm(s));
    return;
  }
  let st = scan(0.5 * L);
  if (!st.body && st.dmin > 0.25 * L && st.dmin < L) {
    const t3 = scan(0.5 * L + st.dmin);
    if (t3.body && t3.joined) {
      t3.top = st.top;
      t3.mid = st.mid;
      st = t3;
    }
  }
  fatArm(nm, arms, s, L, scan, st);
}
function sayShoulders(F, W, info, opts, arms) {
  if (!arms.length) return;
  info.arms = arms;
  if (opts.robot) {
    info.armsRobot = true;
    return;
  }
  const say = ' (arms join smooth and move with the skin; a robot says "robot": true in its .meta.json)';
  for (const a of arms) {
    if (!a.armNear) {
      F(
        'S139',
        'the arm "' +
          a.bone +
          '" has no skin within half an upper arm of its shoulder joint: the arm starts away from the shoulder, a gap or a tube set off the body' +
          say,
      );
      continue;
    }
    if (!a.joined) {
      F(
        'S139',
        'the arm "' +
          a.bone +
          '" shares no triangle with the body at the shoulder: a separate tube laid on the body, a hard edge from the back and the side that cannot move with the skin' +
          say,
      );
      continue;
    }
    if (a.blend < SHOULDER.minBlend)
      F(
        'S139',
        'only ' +
          Math.round(a.blend * 100) +
          '% of the skin at the shoulder of "' +
          a.bone +
          '" blends arm and body (' +
          SHOULDER.minBlend * 100 +
          '% at least): a hard cut that creases instead of bending' +
          say,
      );
    if (a.topOverMid !== null && a.topOverMid < SHOULDER.minTopOverMid)
      W(
        'S139',
        'the arm "' +
          a.bone +
          '" is narrower at its top than at its middle (' +
          a.topOverMid +
          "): a pinched shoulder (a wing's feathers widen its middle, fine for a bird); check it against the art from every side and the back (S233)",
      );
  }
}
function armScan({ T, acc, pr, S, L, u, ak, win, own }) {
  const at = pr.attributes || {};
  if (at.JOINTS_0 === undefined || at.WEIGHTS_0 === undefined || pr.indices === undefined) return;
  const P = acc(at.POSITION),
    Jn = acc(at.JOINTS_0),
    Wt = acc(at.WEIGHTS_0),
    I = acc(pr.indices),
    nv = P.length / 3,
    wa = new Float32Array(nv),
    d = new Float32Array(nv),
    shown = new Uint8Array(nv);
  const { span, m0 } = armWeights({ S, ak, win, mid: T.mid, P, Jn, Wt, I, nv, wa, d, shown });
  let onArm = 0,
    onBody = 0;
  for (let v = 0; v < nv; v++) {
    if (!shown[v]) continue;
    T.dmin = Math.min(T.dmin, d[v]);
    if (d[v] < win) {
      T.near++;
      T.blend = countBlend(T.blend, wa, v);
      if (wa[v] >= 0.5) onArm++;
      else onBody++;
    }
    armWidthAt({ S, L, u, top: T.top, mid: T.mid, P, wa, v });
  }
  T.armNear += onArm;
  T.body += onBody;
  if (onArm && onBody && span && (!own || T.mid.length > m0)) T.joined += span;
}
export function shoulderCheck(json, buffers, F, W, info, opts = {}) {
  const acc = (i) => readAccessor(json, buffers, i),
    sk = (json.skins || [])[0];
  if (!sk || sk.inverseBindMatrices === undefined) return;
  const ARM = /shoulder|clavicle|upper_?arm|^arm/i,
    nm = (i) => (json.nodes[i] || {}).name || '',
    par = {},
    kids = {};
  (json.nodes || []).forEach((n, i) =>
    (n.children || []).forEach((c) => {
      par[c] = i;
      kids[i] ||= [];
      kids[i].push(c);
    }),
  );
  const jp = jointPlaces(json, buffers, sk),
    kOf = new Map(sk.joints.map((j, k) => [j, k])),
    arms = [];
  for (const r of sk.joints.filter(
    (j) => ARM.test(nm(j)) && !ARM.test(nm(par[j])) && !/forearm|lower_?arm|^low_/i.test(nm(j)),
  )) {
    let s = r;
    s = pastClavicle(nm, kids, kOf, r, s);
    const e = (kids[s] || []).find((c) => kOf.has(c));
    if (e === undefined) continue;
    const S = jp[kOf.get(s)],
      ax = jp[kOf.get(e)].map((v, i) => v - S[i]),
      L = Math.hypot(...ax);
    if (L < 1e-4) continue;
    const u = ax.map((v) => v / L),
      ak = new Set(),
      walk = (i) => {
        if (kOf.has(i)) ak.add(kOf.get(i));
        for (const c of kids[i] || []) walk(c);
      };
    walk(r);
    const scan = (win, own) => {
      const T = { near: 0, armNear: 0, blend: 0, joined: 0, body: 0, top: [], mid: [], dmin: Infinity };
      for (const n of json.nodes || []) {
        if (n.mesh === undefined || n.skin === undefined || json.skins[n.skin] !== sk) continue;
        for (const pr of json.meshes[n.mesh].primitives) armScan({ T, acc, pr, S, L, u, ak, win, own });
      }
      return T;
    };
    shoulderRead(info, nm, arms, s, L, scan);
  }
  return sayShoulders(F, W, info, opts, arms);
}

const FLUID_NAME = /blood|ooze|slime|drool|drip|goo|spit|smoke|steam|mist|liquid|puddle|ichor|lava|magma|splash|spill/i,
  LIVE_FLUID = /(?:^|_)fluid-[a-z]+[_-]/i,
  LIVE_DRIP = /(?:^|_)(?:drip|drool|goo)[a-z]*\d*(?:[._]?[LR])?$/i,
  EYE_OUT = 0.4,
  EYE_OUT_COMPOUND = 0.8,
  EYE = /eye/i,
  NOT_EYE = /lid|brow|lash|shine|socket|iris|pupil|glint|cornea|sclera|eyeshine/i,
  FIRE = /fire(?!fl(y|ies)|proof|place|wood|work)|flame|blaze/i,
  EYE_BONE = /^eye(?:ball|(?:[._-]?(?:[LR]|left|right|\d))*$)/i;
const NOT_LIMB = new RegExp(
  'hand claw finger paw chand hold thorn fur ice trim vamb elbow ring band core edge cuff plate rivet crack spike gold feather wing membrane bell chain lantern charm pendant'.replaceAll(
    ' ',
    '|',
  ),
  'i',
);
function riddenBone(acc, par, sk, p) {
  let r = null;
  if (!p.skinned) {
    for (let q = p.ni; q !== undefined; q = par[q])
      if (sk.joints.includes(q)) {
        r = q;
        break;
      }
  } else if (p.pr.attributes.JOINTS_0 !== undefined) {
    const J = acc(p.pr.attributes.JOINTS_0),
      Wt = acc(p.pr.attributes.WEIGHTS_0),
      cnt = {};
    for (let v = 0; v < J.length; v++) if (Wt[v] > 0.5) cnt[J[v]] = (cnt[J[v]] || 0) + 1;
    const top = Object.entries(cnt).sort((a, b) => b[1] - a[1])[0];
    if (top) r = sk.joints[+top[0]];
  }
  return r;
}
function boneUnder({ acc, par, sk, jp, p, c }) {
  let r = riddenBone(acc, par, sk, p),
    least = Infinity;
  if (r !== null) return r;
  jp.forEach((q, k) => {
    const d = (q[0] - c[0]) ** 2 + (q[1] - c[1]) ** 2 + (q[2] - c[2]) ** 2;
    if (d < least) {
      least = d;
      r = sk.joints[k];
    }
  });
  return r;
}
function placedPart({ json, acc, nm, parts, lo, hi, n, ni, M, pr }) {
  const at = pr.attributes || {};
  if (at.POSITION === undefined) return { lo, hi };
  let P = acc(at.POSITION);
  if (M)
    P = Float64Array.from({ length: P.length }, (_, k) => {
      const v = k - (k % 3);
      return M[k % 3] * P[v] + M[4 + (k % 3)] * P[v + 1] + M[8 + (k % 3)] * P[v + 2] + M[12 + (k % 3)];
    });
  const b = [Infinity, Infinity, Infinity, -Infinity, -Infinity, -Infinity];
  for (let v = 0; v < P.length; v += 3)
    for (let k = 0; k < 3; k++) {
      b[k] = Math.min(b[k], P[v + k]);
      b[3 + k] = Math.max(b[3 + k], P[v + k]);
    }
  lo = Math.min(lo, b[1]);
  hi = Math.max(hi, b[4]);
  const mat = (json.materials || [])[pr.material] || {},
    pbr = mat.pbrMetallicRoughness || {};
  let N_ = null;
  if (at.NORMAL !== undefined) {
    const n0 = acc(at.NORMAL);
    N_ = !M
      ? n0
      : Float64Array.from({ length: n0.length }, (_, k) => {
          const v = k - (k % 3);
          return M[k % 3] * n0[v] + M[4 + (k % 3)] * n0[v + 1] + M[8 + (k % 3)] * n0[v + 2];
        });
  }
  parts.push({
    ni,
    name: nm(ni),
    P,
    N: N_,
    b,
    size: Math.max(b[3] - b[0], b[4] - b[1], b[5] - b[2]),
    skinned: n.skin !== undefined,
    pr,
    plain: !pbr.baseColorTexture && !mat.emissiveTexture && at.COLOR_0 === undefined,
    mat: mat.name || '',
    glow: Math.max(...(mat.emissiveFactor || [0])) > 0.2,
    clear: mat.alphaMode === 'BLEND',
  });
  return { lo, hi };
}
function stillParts(F, info, parts, flat) {
  if (flat.length) {
    const by = {};
    for (const p of flat) by[p.name] = (by[p.name] || 0) + 1;
    info.flatParts = flat.length;
    F(
      'S140',
      flat.length +
        ' parts are one flat colour with no texture: ' +
        Object.entries(by)
          .slice(0, 12)
          .map(([k, c]) => k + (c > 1 ? ' x' + c : ''))
          .join(', ') +
        (Object.keys(by).length > 12 ? ', ...' : '') +
        ' (texture that makes sense, never a toy; tools/flatcheck.py also finds parts painted flat)',
    );
  }
  const fire = parts.filter(
    (p) =>
      FIRE.test(p.name) &&
      !/(^|_)fire[_-]/i.test(p.name) &&
      !/fireplace|firepit|brazier|bowl|torch_?handle/i.test(p.name),
  );
  if (fire.length)
    F(
      'S142',
      fire.length +
        ' fire parts are built as solids (' +
        [...new Set(fire.map((p) => p.name))].slice(0, 8).join(', ') +
        '): name each fire_* so kit-moves draws it as live fire that flickers and trails in the wind of its motion (L278), never cones',
    );
  const liquid = parts.filter(
    (p) =>
      FLUID_NAME.test(p.name) && !LIVE_FLUID.test(p.name) && !LIVE_DRIP.test(p.name) && !/^(body|skin)$/i.test(p.name),
  );
  if (liquid.length)
    F(
      'S143',
      liquid.length +
        ' fluid parts stand still (' +
        [...new Set(liquid.map((p) => p.name.replace(/_\d+([._]?[LR])?$/, '')))].slice(0, 8).join(', ') +
        '): name each fluid-<kind>_* (slime, ooze, drool, blood, water, lava, smoke) so it hangs, drips, spills, splashes and trails (kit-moves FLUIDS), never dried paint',
    );
}
function jawPoint({ sk7, hs7, jawK, hb, skinOnJaw, p, J, Wt, v, bk }) {
  for (let k = 1; k < 4; k++) if (Wt[4 * v + k] > Wt[4 * v + bk]) bk = k;
  const jt = sk7.joints[J[4 * v + bk]];
  if (hs7.has(jt))
    for (let k = 0; k < 3; k++) {
      hb[k] = Math.min(hb[k], p.P[3 * v + k]);
      hb[3 + k] = Math.max(hb[3 + k], p.P[3 * v + k]);
    }
  if (jawK >= 0)
    for (let k = 0; k < 4; k++)
      if (J[4 * v + k] === jawK && Wt[4 * v + k] > 0.2) {
        skinOnJaw++;
        break;
      }
  return skinOnJaw;
}
function countJawSkin({ acc, sk7, hs7, jawK, MOUTH, hb, skinOnJaw, p }) {
  if (!p.skinned || MOUTH.test(p.name) || p.pr.attributes.JOINTS_0 === undefined) return skinOnJaw;
  const J = acc(p.pr.attributes.JOINTS_0),
    Wt = acc(p.pr.attributes.WEIGHTS_0);
  for (let v = 0; v < p.P.length / 3; v++) {
    let bk = 0;
    skinOnJaw = jawPoint({ sk7, hs7, jawK, hb, skinOnJaw, p, J, Wt, v, bk });
  }
  return skinOnJaw;
}
function lidMouth(F, opts, say7, jawJ) {
  const lid7 = opts.mouth === 'lid' && jawJ !== undefined;
  if (opts.mouth === 'lid' && !opts.mouthWhy)
    F('S147', '"mouth": "lid" needs "mouth_why" in .meta.json: where the art opens the upper half' + say7);
  return lid7;
}
function lidHalves({ json, jaw7, rides7, LOWER, UPPER, mouth, bad, home }) {
  for (const p of mouth) {
    const c = [0, 1, 2].map((k) => (p.b[k] + p.b[3 + k]) / 2),
      r = rides7(p, c),
      rn = (json.nodes[r] || {}).name || '?',
      base = p.name.replace(/_\d+([._]?[LR])?$/, '');
    if (!home.has(r)) {
      bad.off.push(base + ' on ' + rn);
      continue;
    }
    if (UPPER.test(p.name) && !LOWER.test(p.name) && !jaw7.has(r)) bad.wrong.push(base + ' (upper) off the lid');
    else if (LOWER.test(p.name) && jaw7.has(r)) bad.wrong.push(base + ' (lower) on the lid');
  }
}
function lidParts({ json, F, info, parts, say7, jaw7, rides7, MOUTH, LOWER, UPPER, mouth, bad, home, shell }) {
  for (const p of parts) {
    if (MOUTH.test(p.name) || EYE.test(p.name) || p.skinned) continue;
    const c = [0, 1, 2].map((k) => (p.b[k] + p.b[3 + k]) / 2);
    if (jaw7.has(rides7(p, c))) shell += p.P.length / 3;
  }
  lidHalves({ json, jaw7, rides7, LOWER, UPPER, mouth, bad, home });
  info.lidShell = shell;
  if (bad.off.length)
    F(
      'S147',
      'mouth parts ride a bone off the body the lid hinges on (' +
        [...new Set(bad.off)].slice(0, 6).join(', ') +
        ')' +
        say7,
    );
  if (bad.wrong.length)
    F(
      'S147',
      "a lid mouth's parts ride the wrong half (" +
        [...new Set(bad.wrong)].slice(0, 6).join(', ') +
        '): the upper ones go on the lid (the jaw bone), the lower ones on the body' +
        say7,
    );
  if (shell < 20) F('S147', 'the lid opens but no built shell rides it: the teeth part from a shut chest' + say7);
}
function lipOfPart(acc, jawK, MOUTH, lip, hx, cx, q) {
  if (!q.skinned || MOUTH.test(q.name) || EYE.test(q.name) || q.pr.attributes.JOINTS_0 === undefined) return lip;
  const J = acc(q.pr.attributes.JOINTS_0),
    Wt = acc(q.pr.attributes.WEIGHTS_0);
  for (let v = 0; v < q.P.length / 3; v++) {
    let on = false;
    for (let k = 0; k < 4; k++) if (J[4 * v + k] === jawK && Wt[4 * v + k] > 0.5) on = true;
    if (on && Math.abs(q.P[3 * v] - cx) < hx) lip = Math.max(lip, q.P[3 * v + 1]);
  }
  return lip;
}
function tongueUnderLip({ F, acc, parts, jawK, MOUTH, p, lip, hx, cx }) {
  for (const q of parts) {
    lip = lipOfPart(acc, jawK, MOUTH, lip, hx, cx, q);
  }
  if (Number.isFinite(lip) && p.b[4] > lip + 0.001)
    F(
      'S1141',
      'the tongue (' +
        p.name +
        ') stands ' +
        ((p.b[4] - lip) * 1000).toFixed(1) +
        ' mm above the lower lip: it lies on the lower jaw, never in the middle of the mouth (L1004)',
    );
}
function mouthBox(mouth, mb) {
  for (const p of mouth)
    for (let k = 0; k < 3; k++) {
      mb[k] = Math.min(mb[k], p.b[k]);
      mb[3 + k] = Math.max(mb[3 + k], p.b[3 + k]);
    }
}
function shutsOver({ sk7, hs7, jaw7, shutOver, mb, p, J, Wt }) {
  for (let v = 0; v < p.P.length / 3; v++) {
    let bk = 0;
    for (let k = 1; k < 4; k++) if (Wt[4 * v + k] > Wt[4 * v + bk]) bk = k;
    const jt = sk7.joints[J[4 * v + bk]];
    if (!hs7.has(jt) || jaw7.has(jt)) continue;
    if ([0, 1, 2].every((k) => p.P[3 * v + k] > mb[k] && p.P[3 * v + k] < mb[3 + k])) shutOver++;
  }
  return shutOver;
}
function shellAndShut({ acc, sk7, hs7, jaw7, rides7, MOUTH, shellOnJaw, shutOver, mb, p }) {
  if (MOUTH.test(p.name) || EYE.test(p.name)) return { shellOnJaw, shutOver };
  if (!p.skinned) {
    const c = [0, 1, 2].map((k) => (p.b[k] + p.b[3 + k]) / 2);
    if (jaw7.has(rides7(p, c))) shellOnJaw += p.P.length / 3;
    return { shellOnJaw, shutOver };
  }
  if (p.pr.attributes.JOINTS_0 === undefined) return { shellOnJaw, shutOver };
  const J = acc(p.pr.attributes.JOINTS_0),
    Wt = acc(p.pr.attributes.WEIGHTS_0);
  shutOver = shutsOver({ sk7, hs7, jaw7, shutOver, mb, p, J, Wt });
  return { shellOnJaw, shutOver };
}
function tongueLow({ F, info, acc, parts, sk7, say7, hs7, jawJ, jawK, jaw7, rides7, MOUTH, mouth, skinOnJaw }) {
  if (jawK >= 0 && skinOnJaw >= 20)
    for (const p of mouth.filter((q) => /tongue/i.test(q.name))) {
      let lip = -Infinity;
      const hx = Math.max(0.004, (p.b[3] - p.b[0]) / 2),
        cx = (p.b[0] + p.b[3]) / 2;
      tongueUnderLip({ F, acc, parts, jawK, MOUTH, p, lip, hx, cx });
    }
  let shellOnJaw = 0,
    shutOver = 0;
  if (jawJ !== undefined && mouth.length && skinOnJaw < 20) {
    const mb = [Infinity, Infinity, Infinity, -Infinity, -Infinity, -Infinity];
    mouthBox(mouth, mb);
    for (const p of parts) {
      ({ shellOnJaw, shutOver } = shellAndShut({ acc, sk7, hs7, jaw7, rides7, MOUTH, shellOnJaw, shutOver, mb, p }));
    }
    info.jawShell = shellOnJaw;
    info.shutOverMouth = shutOver;
  }
  if (jawJ !== undefined && mouth.length && skinOnJaw < 20 && !(shellOnJaw >= 20 && shutOver === 0))
    F(
      'S147',
      'the jaw opens but only ' +
        skinOnJaw +
        ' points of skin move with it' +
        (shellOnJaw >= 20
          ? ' (its built shell does, but ' + shutOver + " points of the head's shut skin lie over the mouth)"
          : '') +
        ': the teeth part from a shut face (the skin round the mouth goes on the jaw)' +
        say7,
    );
}
function firstLimbBone(json, sk9, depth, r, Jt, Wt, seen) {
  for (let v = 0; v < Jt.length; v++) if (Wt[v] > 0.3) seen.add(sk9.joints[Jt[v]]);
  for (const j of seen)
    if (
      !/^(root|pelvis|hips?|spine|chest|neck|head|body|torso|skel)([_.\d]|$)/i.test((json.nodes[j] || {}).name || '') &&
      (r === null || depth(j) < depth(r))
    )
      r = j;
  return r;
}
function limbBone(json, acc, par, sk9, depth, p, r) {
  if (!p.skinned) {
    for (let q = p.ni; q !== undefined; q = par[q])
      if (sk9.joints.includes(q)) {
        r = q;
        break;
      }
  } else if (p.pr.attributes.JOINTS_0 !== undefined) {
    const Jt = acc(p.pr.attributes.JOINTS_0),
      Wt = acc(p.pr.attributes.WEIGHTS_0),
      seen = new Set();
    r = firstLimbBone(json, sk9, depth, r, Jt, Wt, seen);
  }
  return r;
}
function touchInCell({ parts, gap, pi, p, touch, x, y, z, a }) {
  if (a)
    for (let i = 0; i < a.length && !touch; i += 4)
      if (a[i] !== pi && parts[a[i]].name !== p.name && Math.hypot(a[i + 1] - x, a[i + 2] - y, a[i + 3] - z) <= gap)
        touch = true;
  return touch;
}
function touchesNear({ parts, gap, cell, grid, pi, p, touch, x, y, z }) {
  for (let dx = -1; dx <= 1 && !touch; dx++)
    for (let dy = -1; dy <= 1 && !touch; dy++)
      for (let dz = -1; dz <= 1 && !touch; dz++) {
        const a = grid.get(
          Math.floor(x / cell + dx) + ',' + Math.floor(y / cell + dy) + ',' + Math.floor(z / cell + dz),
        );
        touch = touchInCell({ parts, gap, pi, p, touch, x, y, z, a });
      }
  return touch;
}
function limbTouches({ json, acc, par, parts, sk9, jp9, gap, cell, grid, out, depth, pi, p, r }) {
  r = limbBone(json, acc, par, sk9, depth, p, r);
  if (r === null || /wing/i.test((json.nodes[r] || {}).name || '')) return;
  const J = jp9[sk9.joints.indexOf(r)];
  let dj = Infinity,
    touch = false;
  for (let v = 0; v < p.P.length; v += 3) {
    dj = Math.min(dj, Math.hypot(p.P[v] - J[0], p.P[v + 1] - J[1], p.P[v + 2] - J[2]));
    if (!touch) {
      const [x, y, z] = [p.P[v], p.P[v + 1], p.P[v + 2]];
      touch = touchesNear({ parts, gap, cell, grid, pi, p, touch, x, y, z });
    }
  }
  const thick = Math.min(p.b[3] - p.b[0], p.b[4] - p.b[1], p.b[5] - p.b[2]);
  if (!touch) out.push(p.name + ' touches nothing');
  else if (!/^prop_/i.test(p.name) && dj > Math.max(2 * gap, 0.6 * thick))
    out.push(p.name + ' starts ' + dj.toFixed(3) + ' m from its joint "' + ((json.nodes[r] || {}).name || '') + '"');
}
function outOfPocket({ F, say8, pk, sl, it, through, below, m }) {
  for (let v = 0; v < it.P.length; v += 3) {
    if (it.P[v + 1] > pk.b[4]) continue;
    m++;
    if (it.P[v] < pk.b[0] - sl || it.P[v] > pk.b[3] + sl || it.P[v + 2] < pk.b[2] - sl || it.P[v + 2] > pk.b[5] + sl)
      through++;
    if (it.P[v + 1] < pk.b[1] - sl) below++;
  }
  if (through + below > 0.02 * Math.max(m, 1))
    F(
      'S148',
      '"' +
        it.name +
        '" goes through the pocket "' +
        pk.name +
        '" (' +
        through +
        ' points out through its walls, ' +
        below +
        ' under its bottom): what rides in a pocket stays inside it' +
        say8,
    );
}
function ridesInPocket(F, say8, pk, sl, it) {
  if (it === pk || /pocket|body|skin|apron|cloth|shirt|coat|vest|pants|trouser|skirt|dress|belt|strap/i.test(it.name))
    return true;
  let lowY = Infinity;
  for (let v = 1; v < it.P.length; v += 3) lowY = Math.min(lowY, it.P[v]);
  let inPk = 0,
    n = 0;
  for (let v = 0; v < it.P.length; v += 3)
    if (it.P[v + 1] < lowY + 0.1 * (it.b[4] - it.b[1]) + 1e-6) {
      n++;
      if (
        it.P[v] > pk.b[0] &&
        it.P[v] < pk.b[3] &&
        it.P[v + 2] > pk.b[2] - sl &&
        it.P[v + 2] < pk.b[5] + sl &&
        it.P[v + 1] > pk.b[1] - sl &&
        it.P[v + 1] < pk.b[4]
      )
        inPk++;
    }
  if (!n || inPk < 0.5 * n) return true;
  let through = 0,
    below = 0,
    m = 0;
  outOfPocket({ F, say8, pk, sl, it, through, below, m });
  return false;
}
function pocketItem({ json, F, say8, rides8, pk, sl, rp, it }) {
  if (ridesInPocket(F, say8, pk, sl, it)) return;
  const ri = rides8(it);
  if (rp !== null && ri !== null && ri !== rp)
    F(
      'S148',
      '"' +
        it.name +
        '" rides "' +
        ((json.nodes[ri] || {}).name || '') +
        '", not the pocket\'s bone "' +
        ((json.nodes[rp] || {}).name || '') +
        '": a move pulls it out of the pocket or through it' +
        say8,
    );
}
function nearerSkin(acc, c, d, h) {
  if (
    h.b[0] - c[0] > d ||
    c[0] - h.b[3] > d ||
    h.b[1] - c[1] > d ||
    c[1] - h.b[4] > d ||
    h.b[2] - c[2] > d ||
    c[2] - h.b[5] > d
  )
    return d;
  const I = h.pr.indices !== undefined ? acc(h.pr.indices) : null;
  if (I) {
    for (let t = 0; t + 2 < I.length; t += 3) {
      const dd = triDist(c, h.P, 3 * I[t], 3 * I[t + 1], 3 * I[t + 2]);
      if (dd < d) d = dd;
    }
  } else
    for (let v = 0; v < h.P.length; v += 3) {
      const dd = Math.sqrt((h.P[v] - c[0]) ** 2 + (h.P[v + 1] - c[1]) ** 2 + (h.P[v + 2] - c[2]) ** 2);
      if (dd < d) d = dd;
    }
  return d;
}
function skinnedRide(acc, sk, e, rides) {
  const J = e.pr.attributes.JOINTS_0 !== undefined ? acc(e.pr.attributes.JOINTS_0) : null,
    Wt = J ? acc(e.pr.attributes.WEIGHTS_0) : null;
  if (J) {
    const cnt = {};
    for (let v = 0; v < J.length; v++) if (Wt[v] > 0.5) cnt[J[v]] = (cnt[J[v]] || 0) + 1;
    const top = Object.entries(cnt).sort((a, b) => b[1] - a[1])[0];
    if (top) rides = sk.joints[+top[0]];
  }
  return rides;
}
function faceRound(holders, c, r, n, q, nn) {
  for (const h of holders) {
    if (!h.N) continue;
    for (let v = 0; v < h.P.length; v += 3) {
      const dd = Math.sqrt((h.P[v] - c[0]) ** 2 + (h.P[v + 1] - c[1]) ** 2 + (h.P[v + 2] - c[2]) ** 2);
      if (dd < 1.05 * r || dd > 2 * r) continue;
      n++;
      for (let k = 0; k < 3; k++) {
        q[k] += h.P[v + k];
        nn[k] += h.N[v + k];
      }
    }
  }
  return n;
}
function growWay(up) {
  if (up > 0.6) return '; the gap is above and below it: make the eye taller (its height radius)';
  return up < 0.4
    ? '; the gap is at its sides: make the eye wider (its width radius)'
    : '; the gap runs all round it: make the eye larger';
}
function rimPast({ NB, rim, eyeR, U, V }) {
  let gap = 0,
    seen = 0,
    worst = 0,
    upw = 0;
  for (let k = 0; k < NB; k++) {
    if (!Number.isFinite(rim[k]) || !eyeR[k]) continue;
    seen++;
    const g = rim[k] / eyeR[k];
    if (g > 1.2) {
      gap++;
      const th = ((k + 0.5) / NB) * 2 * Math.PI - Math.PI;
      upw += Math.abs(Math.cos(th) * U[1] + Math.sin(th) * V[1]);
    }
    worst = Math.max(worst, g);
  }
  return { gap, seen, worst, upw };
}
function socketGap({ F, info, holders, e, c, r, nn, L, cmp }) {
  const nrm = nn.map((x) => x / L),
    up0 = Math.abs(nrm[1]) < 0.9 ? [0, 1, 0] : [0, 0, 1],
    dt = up0[0] * nrm[0] + up0[1] * nrm[1] + up0[2] * nrm[2];
  let U = up0.map((x, k) => x - dt * nrm[k]);
  const ul = Math.hypot(...U);
  U = U.map((x) => x / ul);
  const V = [U[1] * nrm[2] - U[2] * nrm[1], U[2] * nrm[0] - U[0] * nrm[2], U[0] * nrm[1] - U[1] * nrm[0]];
  const NB = 24,
    eyeR = new Array(NB).fill(0),
    rim = new Array(NB).fill(Infinity),
    pr2 = (x, y, z) => {
      const d = [x - c[0], y - c[1], z - c[2]];
      const a = d[0] * U[0] + d[1] * U[1] + d[2] * U[2],
        b = d[0] * V[0] + d[1] * V[1] + d[2] * V[2];
      return [
        Math.hypot(a, b),
        Math.floor(((Math.atan2(b, a) + Math.PI) / (2 * Math.PI)) * NB) % NB,
        d[0] * nrm[0] + d[1] * nrm[1] + d[2] * nrm[2],
      ];
    };
  for (let v = 0; v < e.P.length; v += 3) {
    const [rr, k] = pr2(e.P[v], e.P[v + 1], e.P[v + 2]);
    if (rr > eyeR[k]) eyeR[k] = rr;
  }
  for (const h of holders)
    for (let v = 0; v < h.P.length; v += 3) {
      const [rr, k, dz] = pr2(h.P[v], h.P[v + 1], h.P[v + 2]);
      if (rr < 2.5 * r && dz > -0.3 * r && dz < 1.5 * r && rr < rim[k]) rim[k] = rr;
    }
  const { gap, seen, worst, upw } = rimPast({ NB, rim, eyeR, U, V });
  const way = gap ? growWay(upw / gap) : '';
  info.eyeFit ||= {};
  info.eyeFit[e.name] = {
    gap: seen ? +(gap / seen).toFixed(2) : null,
    worst: +worst.toFixed(2),
  };
  if (!cmp && seen >= 12 && gap / seen > 0.25)
    F(
      'S146',
      'the eye "' +
        e.name +
        '" does not fill its socket: in ' +
        Math.round((100 * gap) / seen) +
        '% of the directions round it the socket rim stands past the eye (up to ' +
        Math.round(100 * (worst - 1)) +
        '% of its radius), a dark gap' +
        way +
        '; reshape the eye to the socket, never the socket (S241)',
    );
}
function eyeOutAndSocket({ F, info, opts, say, holders, e, c, r, n, q, nn }) {
  const L = Math.hypot(...nn) || 1,
    out =
      (((c[0] - q[0] / n) * nn[0]) / L + ((c[1] - q[1] / n) * nn[1]) / L + ((c[2] - q[2] / n) * nn[2]) / L + r) /
      (2 * r);
  const cmp = opts.eyes === 'compound',
    lim = cmp ? EYE_OUT_COMPOUND : EYE_OUT;
  e.out = +out.toFixed(2);
  info.eyeOut ||= {};
  info.eyeOut[e.name] = e.out;
  if (out > lim)
    F(
      'S141',
      'the eye "' +
        e.name +
        '" stands ' +
        Math.round(out * 100) +
        '% of its width out of the face (' +
        Math.round(lim * 100) +
        '% at most' +
        (cmp ? ', a compound eye' : '') +
        '): bug-eyed, set on the skin, not sunk into a socket' +
        say,
    );
  socketGap({ F, info, holders, e, c, r, nn, L, cmp });
}
function eyeSeat({ F, info, opts, acc, par, sk, say, holders, jp, e, c, r, d }) {
  for (const h of holders) {
    d = nearerSkin(acc, c, d, h);
  }
  let rides = null;
  if (!e.skinned) {
    for (let q = e.ni; q !== undefined; q = par[q])
      if (sk.joints.includes(q)) {
        rides = q;
        break;
      }
  } else {
    rides = skinnedRide(acc, sk, e, rides);
  }
  if (rides === null) {
    let bd = Infinity;
    jp.forEach((p, k) => {
      const dd = (p[0] - c[0]) ** 2 + (p[1] - c[1]) ** 2 + (p[2] - c[2]) ** 2;
      if (dd < bd) {
        bd = dd;
        rides = sk.joints[k];
      }
    });
  }
  const noSock = opts.eyes === 'nosocket';
  if (noSock && !opts.eyesWhy)
    F('S141', '"eyes": "nosocket" needs "eyes_why" in .meta.json: where the art shows the eye with no socket' + say);
  if (d > r && !noSock)
    F(
      'S141',
      'the eye "' +
        e.name +
        '" stands ' +
        d.toFixed(3) +
        ' m off the skin (its radius ' +
        r.toFixed(3) +
        ' m): not in its socket' +
        say,
    );
  let n = 0;
  const q = [0, 0, 0],
    nn = [0, 0, 0];
  n = faceRound(holders, c, r, n, q, nn);
  if (n >= 6 && !noSock) {
    eyeOutAndSocket({ F, info, opts, say, holders, e, c, r, n, q, nn });
  }
  return rides;
}
function pupilPast(ec, past, E, Q, step) {
  for (let v = 0; v < Q.length && !past; v += step) {
    const q = [Q[v] - ec[0], Q[v + 1] - ec[1], Q[v + 2] - ec[2]],
      L = Math.hypot(...q);
    if (L < 1e-9) continue;
    let sup = 0;
    for (let j = 0; j < E.length; j += 3) {
      const t = ((E[j] - ec[0]) * q[0] + (E[j + 1] - ec[1]) * q[1] + (E[j + 2] - ec[2]) * q[2]) / L;
      if (t > sup) sup = t;
    }
    if (L > 1.06 * sup) past = true;
  }
  return past;
}
function pupilInEye(F, eyes, pu) {
  const num = (pu.name.match(/(?<!\d)(\d+)(?:[._]?[LR])?$/) || [])[1],
    mid = (b) => [0, 1, 2].map((k) => (b[k] + b[3 + k]) / 2);
  const pc = mid(pu.b);
  let ey =
    num !== undefined
      ? eyes.find(
          (e) =>
            (e.name.match(/(?<!\d)(\d+)(?:[._]?[LR])?$/) || [])[1] === num &&
            Math.hypot(...mid(e.b).map((v, k) => v - pc[k])) < e.size,
        )
      : null;
  if (!ey)
    ey = eyes
      .slice()
      .sort(
        (a, b) => Math.hypot(...mid(a.b).map((v, k) => v - pc[k])) - Math.hypot(...mid(b.b).map((v, k) => v - pc[k])),
      )[0];
  if (!ey) return;
  const ec = mid(ey.b),
    er = [0, 1, 2].map((k) => (ey.b[3 + k] - ey.b[k]) / 2 || 1e-6);
  const inside = [0, 1, 2].reduce((t, k) => t + ((pc[k] - ec[k]) / er[k]) ** 2, 0) <= 1.06 ** 2,
    slack = 0.1 * ey.size;
  let past = [0, 1, 2].some((k) => pu.b[k] < ey.b[k] - slack || pu.b[3 + k] > ey.b[3 + k] + slack);
  if (!past) {
    const E = ey.P,
      Q = pu.P,
      step = Math.max(3, 3 * Math.floor(Q.length / 3 / 200));
    past = pupilPast(ec, past, E, Q, step);
  }
  if (!inside || past)
    F('S141', 'the pupil "' + pu.name + '" floats outside its eye "' + ey.name + '": a pupil sits in its eye');
}
function pupilsOnBalls(F, nm2, say5, ridesOf, balls, pupils) {
  for (const p of pupils) {
    const c = [0, 1, 2].map((k) => {
      let t = 0;
      for (let v = k; v < p.P.length; v += 3) t += p.P[v];
      return t / (p.P.length / 3);
    });
    let best = null;
    for (const b of balls) {
      const d = Math.hypot(c[0] - b.c[0], c[1] - b.c[1], c[2] - b.c[2]);
      if (!best || d - b.r < best.d - best.b.r) best = { b, d };
    }
    if (!best || best.d > 2 * best.b.r) {
      F('S145', 'the pupil "' + p.name + '" has no eye round it: a pupil floats on the skin' + say5);
      continue;
    }
    let worst = 0;
    for (let v = 0; v < p.P.length; v += 3) {
      const d = Math.hypot(p.P[v] - best.b.c[0], p.P[v + 1] - best.b.c[1], p.P[v + 2] - best.b.c[2]) - best.b.r;
      worst = Math.max(worst, d);
    }
    if (best.b.e.rides !== undefined && ridesOf(p, c) !== best.b.e.rides)
      F(
        'S145',
        'the pupil "' +
          p.name +
          '" rides "' +
          nm2(ridesOf(p, c)) +
          '", not its eye\'s bone "' +
          nm2(best.b.e.rides) +
          '": the eye would look or blink away from it' +
          say5,
      );
  }
}
function skinOnEyeBones(F, acc, parts, say4, ebk) {
  for (const p of parts) {
    if (
      EYE.test(p.name) ||
      /lid|iris|pupil|glint|lens|cornea|sclera|shine/i.test(p.name) ||
      !p.skinned ||
      p.pr.attributes.JOINTS_0 === undefined
    )
      continue;
    const J = acc(p.pr.attributes.JOINTS_0),
      Wt = acc(p.pr.attributes.WEIGHTS_0);
    let c = 0;
    for (let v = 0; v < J.length; v++) if (Wt[v] > 0.3 && ebk.has(J[v])) c++;
    if (c > 12)
      F(
        'S144',
        '"' +
          p.name +
          '" has ' +
          c +
          ' points on an eye bone: the skin would be dragged as the eye looks and pinched as it blinks (an eye bone carries only the eye)' +
          say4,
      );
  }
}
function partOnHead({ json, hs7, jawJ, jaw7, rides7, LOWER, UPPER, hb, bad, p }) {
  const c = [0, 1, 2].map((k) => (p.b[k] + p.b[3 + k]) / 2),
    r = rides7(p, c),
    rn = (json.nodes[r] || {}).name || '?',
    base = p.name.replace(/_\d+([._]?[LR])?$/, '');
  if (!hs7.has(r)) {
    bad.off.push(base + ' on ' + rn);
    return;
  }
  if (jawJ !== undefined && !/(^|_)jaw/i.test(p.name)) {
    if (LOWER.test(p.name) && !jaw7.has(r)) bad.wrong.push(base + ' (lower) on ' + rn);
    else if (UPPER.test(p.name) && !LOWER.test(p.name) && jaw7.has(r)) bad.wrong.push(base + ' (upper) on the jaw');
  }
  if (Number.isFinite(hb[0])) {
    const sz = [0, 1, 2].map((k) => hb[3 + k] - hb[k]),
      inside = [0, 1, 2].every((k) => c[k] > hb[k] - 0.1 * sz[k] && c[k] < hb[3 + k] + 0.1 * sz[k]);
    if (!inside || c[1] > hb[1] + 0.7 * sz[1]) bad.away.push(base);
  }
}
function partsOnHead({ json, F, say7, hs7, jawJ, jaw7, rides7, LOWER, UPPER, mouth, hb, bad }) {
  for (const p of mouth) {
    partOnHead({ json, hs7, jawJ, jaw7, rides7, LOWER, UPPER, hb, bad, p });
  }
  const u = (a) => [...new Set(a)].slice(0, 6).join(', ');
  if (bad.off.length)
    F('S147', 'mouth parts ride a bone off the head (' + u(bad.off) + '): they stay behind as the head moves' + say7);
  if (bad.wrong.length)
    F(
      'S147',
      'mouth parts ride the wrong half of the mouth (' +
        u(bad.wrong) +
        '): the lower teeth, tongue and floor go on the jaw, the upper teeth and roof on the head' +
        say7,
    );
  if (bad.away.length)
    F(
      'S147',
      'mouth parts sit outside the bottom of the head (' +
        u(bad.away) +
        "): a mouth is in the head's own skin, at its bottom" +
        say7,
    );
}
function limbsAttached({ json, buffers, F, opts, acc, par, parts, H }) {
  {
    const sk9 = (json.skins || [])[0];
    if (sk9 && sk9.inverseBindMatrices !== undefined && !opts.robot) {
      const jp9 = jointPlaces(json, buffers, sk9),
        CLOTH9 = /cape|cloak|robe|skirt|collar|hem|mantle|ribbon|sash|scarf|cloth|ink|crack|flag|banner/i,
        LIMB = /(^|_)(limb_|arm|leg|tentacle|fore|hind)/i;
      const gap = Math.max(0.006, 0.004 * H),
        cell = gap,
        grid = new Map(),
        key = (x, y, z) => Math.floor(x / cell) + ',' + Math.floor(y / cell) + ',' + Math.floor(z / cell);
      parts.forEach((p, pi) => {
        if (CLOTH9.test(p.name)) return;
        for (let v = 0; v < p.P.length; v += 3) {
          const k = key(p.P[v], p.P[v + 1], p.P[v + 2]);
          let a = grid.get(k);
          if (!a) {
            a = [];
            grid.set(k, a);
          }
          a.push(pi, p.P[v], p.P[v + 1], p.P[v + 2]);
        }
      });
      const out = [];
      const depth = (j) => {
        let d = 0;
        for (let q = par[j]; q !== undefined; q = par[q]) d++;
        return d;
      };
      for (const [pi, p] of parts.entries()) {
        if (
          !LIMB.test(p.name) ||
          (/armou?r/i.test(p.name) && /^(vehicle|device)$/.test(opts.kind || '')) ||
          NOT_LIMB.test(p.name)
        )
          continue;
        let r = null;
        limbTouches({ json, acc, par, parts, sk9, jp9, gap, cell, grid, out, depth, pi, p, r });
      }
      if (out.length)
        F(
          'S139',
          'built limbs float free of the body (' +
            [...new Set(out)].slice(0, 6).join('; ') +
            '): a limb touches the body or the limb before it, and reaches its own joint so it stays on as it turns, never floating in the air',
        );
    }
  }
  {
    const sk8 = (json.skins || [])[0],
      say8 = ' (S244: no glitching out of pockets or through them)';
    const rides8 = (p) => {
      if (!sk8) return null;
      if (!p.skinned) {
        for (let q = p.ni; q !== undefined; q = par[q]) if (sk8.joints.includes(q)) return q;
        return null;
      }
      if (p.pr.attributes.JOINTS_0 === undefined) return null;
      const J = acc(p.pr.attributes.JOINTS_0),
        Wt = acc(p.pr.attributes.WEIGHTS_0),
        cnt = {};
      for (let v = 0; v < J.length; v++) if (Wt[v] > 0.5) cnt[J[v]] = (cnt[J[v]] || 0) + 1;
      const top = Object.entries(cnt).sort((a, b) => b[1] - a[1])[0];
      return top ? sk8.joints[+top[0]] : null;
    };
    for (const pk of parts.filter((p) => /pocket/i.test(p.name))) {
      const w = [pk.b[3] - pk.b[0], pk.b[4] - pk.b[1], pk.b[5] - pk.b[2]],
        thin = Math.min(...w),
        wide = Math.max(w[0], w[2]);
      if (thin < 0.15 * wide)
        F(
          'S148',
          'the pocket "' +
            pk.name +
            '" is flat (' +
            (thin * 1000).toFixed(1) +
            ' mm deep, ' +
            (wide * 1000).toFixed(0) +
            ' mm wide): a pocket is built with depth, never painted on' +
            say8,
        );
      const sl = 0.03 * wide,
        rp = rides8(pk);
      for (const it of parts) {
        pocketItem({ json, F, say8, rides8, pk, sl, rp, it });
      }
    }
  }
}
function childMap(json) {
  const kids = {};
  for (const [i, n] of (json.nodes || []).entries()) if (n.children && n.children.length) kids[i] = [...n.children];
  return kids;
}
function branchOf(kids, start) {
  const all = new Set(),
    walk = (i) => {
      all.add(i);
      for (const c of kids[i] || []) walk(c);
    };
  walk(start);
  return all;
}
function mouthRides({ json, buffers, F, info, opts, acc, par, parts }) {
  const sk7 = (json.skins || [])[0],
    say7 = ' (S242: mouth parts stay on the bottom of the head, the skin moves with the mouth)';
  if (!sk7) return;
  const jn = sk7.joints.map((j) => (json.nodes[j] || {}).name || ''),
    hk7 = jn.findIndex((n) => /head$/i.test(n) && !/end|top|tip/i.test(n));
  if (hk7 < 0) return;
  const kids7 = childMap(json),
    hs7 = branchOf(kids7, sk7.joints[hk7]);
  const jawJ = sk7.joints.find((j) => /^jaw$/i.test((json.nodes[j] || {}).name || '')),
    jawK = jawJ === undefined ? -1 : sk7.joints.indexOf(jawJ),
    jaw7 = jawJ === undefined ? new Set() : branchOf(kids7, jawJ);
  const jp7 = jointPlaces(json, buffers, sk7);
  const rides7 = (p, c) => boneUnder({ acc, par, sk: sk7, jp: jp7, p, c });
  const MOUTH = /tooth|teeth|tongue|gum|fang|mouth|jaw_?mesh|^jaw$|(^|_)jaw_/i,
    LOWER = /(^|_)(lo|low|lower|bot|bottom|floor)|_lo|lo_|lower|floor|tongue|mouthfloor/i,
    UPPER = /(^|_)(up|upper|top|roof)|_up|up_|upper|roof/i;
  const mouth = parts.filter(
    (p) =>
      MOUTH.test(p.name) &&
      !EYE.test(p.name) &&
      !/mouthpiece|pipe|horn/i.test(p.name) &&
      !/(^|_)belly/i.test(p.name) &&
      !/(^|_)trophy/i.test(p.name) &&
      !/(^|_)familiar/i.test(p.name),
  );
  const hb = [Infinity, Infinity, Infinity, -Infinity, -Infinity, -Infinity];
  let skinOnJaw = 0;
  for (const p of parts) {
    skinOnJaw = countJawSkin({ acc, sk7, hs7, jawK, MOUTH, hb, skinOnJaw, p });
  }
  info.mouthParts = mouth.length;
  info.skinOnJaw = skinOnJaw;
  const bad = { off: [], wrong: [], away: [] };
  const lid7 = lidMouth(F, opts, say7, jawJ);
  if (lid7) {
    const home = branchOf(kids7, par[jawJ] ?? jawJ);
    let shell = 0;
    lidParts({ json, F, info, parts, say7, jaw7, rides7, MOUTH, LOWER, UPPER, mouth, bad, home, shell });
  } else {
    partsOnHead({ json, F, say7, hs7, jawJ, jaw7, rides7, LOWER, UPPER, mouth, hb, bad });
    tongueLow({ F, info, acc, parts, sk7, say7, hs7, jawJ, jawK, jaw7, rides7, MOUTH, mouth, skinOnJaw });
  }
}
function eyeBonesPaired({ F, info, acc, parts, sk, nm2, headSet, eyes, jp }) {
  const say4 = ' (S239: eyes blink and look, pairs across the face together)';
  const eb = [...new Set(eyes.map((e) => e.rides).filter((r) => headSet.has(r) && EYE.test(nm2(r))))];
  for (const r of eb)
    if (!EYE_BONE.test(nm2(r)))
      F(
        'S144',
        'the eye bone "' +
          nm2(r) +
          '" is not one kit-moves moves (eyeball*, or eye.L / eye_R / eye1): its eye never blinks or looks' +
          say4,
      );
  const at = eb.map((r) => jp[sk.joints.indexOf(r)]).filter(Boolean);
  let span = 0;
  for (const a of at) for (const b of at) span = Math.max(span, Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]));
  const er = Math.max(...eyes.map((e) => e.size / 2));
  info.eyeBones = eb.map((bone) => nm2(bone));
  const mx = at.length ? (Math.min(...at.map((a) => a[0])) + Math.max(...at.map((a) => a[0]))) / 2 : 0;
  at.forEach((a, k) => {
    if (Math.abs(a[0] - mx) < Math.max(2 * er, 0.004)) return;
    const tol = Math.max(0.15 * span, 0.004);
    if (
      !at.some(
        (b, m) =>
          m !== k &&
          Math.sign(b[0] - mx) !== Math.sign(a[0] - mx) &&
          Math.hypot(a[0] + b[0] - 2 * mx, a[1] - b[1], a[2] - b[2]) < tol,
      )
    )
      F(
        'S144',
        'the eye bone "' +
          nm2(eb[k]) +
          '" has no partner mirrored across the face: it would blink alone (pairs across the face blink together; an odd eye sits on the middle line)' +
          say4,
      );
  });
  const ebk = new Set(eb.map((r) => sk.joints.indexOf(r)));
  skinOnEyeBones(F, acc, parts, say4, ebk);
}
function drawnLive(p) {
  return (
    EYE.test(p.name) ||
    /iris|pupil|lens|glass/i.test(p.name) ||
    /(^|_)(fire|energy)[_-]/i.test(p.name) ||
    LIVE_FLUID.test(p.name) ||
    LIVE_DRIP.test(p.name) ||
    p.clear ||
    (p.glow && /crack|vein|rune|seam/i.test(p.name))
  );
}
function eyeHalves(p) {
  if (!(p.b[0] < 0 && p.b[3] > 0 && p.b[3] - p.b[0] > 1.8 * (p.b[4] - p.b[1]))) return [p];
  return [(x) => x < 0, (x) => x > 0].map((side, k) => {
    const Q = [];
    for (let v = 0; v < p.P.length; v += 3) if (side(p.P[v])) Q.push(p.P[v], p.P[v + 1], p.P[v + 2]);
    const b = [Infinity, Infinity, Infinity, -Infinity, -Infinity, -Infinity];
    for (let v = 0; v < Q.length; v += 3)
      for (let j = 0; j < 3; j++) {
        b[j] = Math.min(b[j], Q[v + j]);
        b[3 + j] = Math.max(b[3 + j], Q[v + j]);
      }
    return {
      ...p,
      name: p.name + (k ? '.L' : '.R'),
      P: Q,
      b,
      size: Math.max(b[3] - b[0], b[4] - b[1], b[5] - b[2]),
    };
  });
}
function pupilHalves(p) {
  if (!(p.b[0] < 0 && p.b[3] > 0)) return [p];
  return [(x) => x < 0, (x) => x >= 0]
    .map((sd, k) => {
      const Q = [];
      for (let v = 0; v < p.P.length; v += 3) if (sd(p.P[v])) Q.push(p.P[v], p.P[v + 1], p.P[v + 2]);
      return { ...p, name: p.name + (k ? '.L' : '.R'), P: Q };
    })
    .filter((q) => q.P.length);
}
export function lookCheck(json, buffers, F, W, info, opts = {}) {
  const acc = (i) => readAccessor(json, buffers, i),
    par = {};
  (json.nodes || []).forEach((n, i) =>
    (n.children || []).forEach((c) => {
      par[c] = i;
    }),
  );
  const worldOf = (i) => worldMatrix(json, par, i);
  const nm = (i) => json.nodes[i].name || json.meshes[json.nodes[i].mesh].name || '';
  const parts = [];
  let lo = Infinity,
    hi = -Infinity;
  (json.nodes || []).forEach((n, ni) => {
    if (n.mesh === undefined) return;
    const M = n.skin !== undefined ? null : worldOf(ni);
    for (const pr of json.meshes[n.mesh].primitives) {
      ({ lo, hi } = placedPart({ json, acc, nm, parts, lo, hi, n, ni, M, pr }));
    }
  });
  if (!parts.length) return;
  const H = hi - lo,
    least = Math.max(0.015, 0.02 * H);
  const flat = parts.filter((p) => p.plain && p.size >= least && !drawnLive(p));
  stillParts(F, info, parts, flat);
  mouthRides({ json, buffers, F, info, opts, acc, par, parts });
  limbsAttached({ json, buffers, F, opts, acc, par, parts, H });
  const sk = (json.skins || [])[0];
  if (!sk || opts.eyes === 'none') return;
  const names = sk.joints.map((j) => nm2(j));
  function nm2(j) {
    return (json.nodes[j] || {}).name || '';
  }
  const hk = names.findIndex((n) => /head$/i.test(n) && !/end|top|tip/i.test(n));
  if (hk < 0) return;
  const headSet = branchOf(childMap(json), sk.joints[hk]);
  const eyes = parts.filter((p) => EYE.test(p.name) && !NOT_EYE.test(p.name) && p.size < 0.25 * H).flatMap(eyeHalves);
  info.eyes = eyes.length;
  const say = ' (living, built eyes, always in their sockets; "eyes": "none" in .meta.json if the art has none)';
  if (!eyes.length) {
    F('S141', 'no built eyes: the eyes are painted on, or missing' + say);
    return;
  }
  const holders = parts.filter(
    (p) => !EYE.test(p.name) && !/lid|brow|lash|shine|iris|pupil|glint|lens|glass/i.test(p.name),
  );
  const jp = jointPlaces(json, buffers, sk);
  for (const e of eyes) {
    const c = [0, 1, 2].map((k) => (e.b[k] + e.b[3 + k]) / 2),
      r = e.size / 2;
    let d = Infinity;
    const rides = eyeSeat({ F, info, opts, acc, par, sk, say, holders, jp, e, c, r, d });
    if (!headSet.has(rides) && !EYE.test(nm2(rides)))
      F(
        'S141',
        'the eye "' + e.name + '" rides on "' + nm2(rides) + '", not the head: an eye goes where the art puts it' + say,
      );
    else if (!EYE.test(nm2(rides)))
      F(
        'S141',
        'the eye "' +
          e.name +
          '" rides on "' +
          nm2(rides) +
          '", no eye bone of its own: it cannot look about (an eyeball* bone, kit-moves)' +
          say,
      );
    e.rides = rides;
  }
  for (const pu of parts.filter((p) => /pupil|iris/i.test(p.name) && p.size < 0.25 * H)) {
    pupilInEye(F, eyes, pu);
  }
  const say5 = ' (S240: pupils in the eyes, never floating)';
  const ridesOf = (p, c) => boneUnder({ acc, par, sk, jp, p, c });
  const balls = eyes.map((e) => {
    const c = [0, 1, 2].map((k) => (e.b[k] + e.b[3 + k]) / 2);
    let r = 0;
    for (let v = 0; v < e.P.length; v += 3)
      r = Math.max(r, Math.hypot(e.P[v] - c[0], e.P[v + 1] - c[1], e.P[v + 2] - c[2]));
    return { e, c, r };
  });
  const pupils = parts.filter((p) => /pupil|iris/i.test(p.name)).flatMap(pupilHalves);
  info.pupils = pupils.length;
  pupilsOnBalls(F, nm2, say5, ridesOf, balls, pupils);
  eyeBonesPaired({ F, info, acc, parts, sk, nm2, headSet, eyes, jp });
}

function fileTriangle(grid, P, a, b, c, lo, hi) {
  if ((hi[0] - lo[0] + 1) * (hi[1] - lo[1] + 1) * (hi[2] - lo[2] + 1) > 512) return;
  for (let x = lo[0]; x <= hi[0]; x++)
    for (let y = lo[1]; y <= hi[1]; y++)
      for (let z = lo[2]; z <= hi[2]; z++) {
        const k = x + ',' + y + ',' + z;
        (grid.get(k) || grid.set(k, []).get(k)).push([P, a, b, c]);
      }
}
function rimBare(pts, others, r) {
  const cell = r * 4,
    grid = new Map(),
    keyOf = (x, y, z) => Math.floor(x / cell) + ',' + Math.floor(y / cell) + ',' + Math.floor(z / cell);
  for (const { P, I } of others)
    for (let t = 0; t + 2 < I.length; t += 3) {
      const a = I[t] * 3,
        b = I[t + 1] * 3,
        c = I[t + 2] * 3;
      const lo = [0, 1, 2].map((k) => Math.floor((Math.min(P[a + k], P[b + k], P[c + k]) - r) / cell)),
        hi = [0, 1, 2].map((k) => Math.floor((Math.max(P[a + k], P[b + k], P[c + k]) + r) / cell));
      fileTriangle(grid, P, a, b, c, lo, hi);
    }
  return pts.filter((p) => !(grid.get(keyOf(...p)) || []).some(([P, a, b, c]) => triDist(p, P, a, b, c) <= r));
}
function nearOnRest({ A, B, C, ab, ac, d1, d2, q, d3, d4, vc, d5, d6 }) {
  if (d6 >= 0 && d5 <= d6) q = C;
  else {
    const vb = d5 * d2 - d1 * d6;
    if (vb <= 0 && d2 >= 0 && d6 <= 0) {
      const w = d2 / (d2 - d6);
      q = [A[0] + w * ac[0], A[1] + w * ac[1], A[2] + w * ac[2]];
    } else {
      const va = d3 * d6 - d5 * d4;
      if (va <= 0 && d4 - d3 >= 0 && d5 - d6 >= 0) {
        const w = (d4 - d3) / (d4 - d3 + (d5 - d6));
        q = [B[0] + w * (C[0] - B[0]), B[1] + w * (C[1] - B[1]), B[2] + w * (C[2] - B[2])];
      } else {
        const den = 1 / (va + vb + vc),
          v = vb * den,
          w = vc * den;
        q = [A[0] + ab[0] * v + ac[0] * w, A[1] + ab[1] * v + ac[1] * w, A[2] + ab[2] * v + ac[2] * w];
      }
    }
  }
  return q;
}
function nearOnTriangle({ p, A, B, C, sub, dot, ab, ac, d1, d2, q, d3, d4, vc }) {
  if (vc <= 0 && d1 >= 0 && d3 <= 0) {
    const v = d1 / (d1 - d3);
    q = [A[0] + v * ab[0], A[1] + v * ab[1], A[2] + v * ab[2]];
  } else {
    const cp = sub(p, C),
      d5 = dot(ab, cp),
      d6 = dot(ac, cp);
    q = nearOnRest({ A, B, C, ab, ac, d1, d2, q, d3, d4, vc, d5, d6 });
  }
  return q;
}
function triDist(p, P, ia, ib, ic) {
  const A = [P[ia], P[ia + 1], P[ia + 2]],
    B = [P[ib], P[ib + 1], P[ib + 2]],
    C = [P[ic], P[ic + 1], P[ic + 2]];
  const sub = (u, v) => [u[0] - v[0], u[1] - v[1], u[2] - v[2]],
    dot = (u, v) => u[0] * v[0] + u[1] * v[1] + u[2] * v[2];
  const ab = sub(B, A),
    ac = sub(C, A),
    ap = sub(p, A),
    d1 = dot(ab, ap),
    d2 = dot(ac, ap);
  let q;
  if (d1 <= 0 && d2 <= 0) q = A;
  else {
    const bp = sub(p, B),
      d3 = dot(ab, bp),
      d4 = dot(ac, bp);
    if (d3 >= 0 && d4 <= d3) q = B;
    else {
      const vc = d1 * d4 - d3 * d2;
      q = nearOnTriangle({ p, A, B, C, sub, dot, ab, ac, d1, d2, q, d3, d4, vc });
    }
  }
  return Math.hypot(p[0] - q[0], p[1] - q[1], p[2] - q[2]);
}

function physicsNumbers(p, bad) {
  for (const k of ['bounce', 'friction']) if (!(p[k] >= 0 && p[k] <= 1)) bad.push(k + ' ' + p[k]);
  if (!Array.isArray(p.centre) || p.centre.length !== 3 || !p.centre.every(Number.isFinite)) bad.push('centre');
  const c = p.collider;
  if (!c || !['box', 'sphere', 'capsule'].includes(c.shape)) bad.push('collider shape');
  else if (
    c.shape === 'box'
      ? !(Array.isArray(c.half) && c.half.length === 3 && c.half.every((v) => v > 0 && v < 1e5))
      : !(c.radius > 0 && c.radius < 1e5)
  )
    bad.push('collider size');
  else if (c.shape === 'capsule' && !(c.height >= 2 * c.radius && c.height < 1e5)) bad.push('capsule height');
}
export function checkPhysicsData(p) {
  const bad = [];
  if (!p || typeof p !== 'object') return ['not an object'];
  if (p.version !== 1) bad.push('version ' + p.version + ' is not 1');
  if (!(p.mass > 0 && p.mass < 1e9)) bad.push('mass ' + p.mass);
  physicsNumbers(p, bad);
  return bad;
}

export function tinyModel({
  tris = 1,
  weights = null,
  rotation = null,
  required = [],
  image = null,
  clip = null,
  y0 = 0,
} = {}) {
  const pos = new Float32Array([0, y0, 0, 1, y0, 0, 0, y0 + 1, 0]),
    parts = [Buffer.from(pos.buffer)];
  const json = {
    asset: { version: '2.0' },
    scene: 0,
    scenes: [{ nodes: [0] }],
    nodes: [{ name: 'root', mesh: 0 }],
    meshes: [{ primitives: [{ attributes: { POSITION: 0 } }] }],
    accessors: [{ bufferView: 0, componentType: 5126, count: 3, type: 'VEC3', min: [0, y0, 0], max: [1, y0 + 1, 0] }],
    bufferViews: [{ buffer: 0, byteOffset: 0, byteLength: 36 }],
    buffers: [{ byteLength: 0 }],
  };
  let off = 36;
  const add = (buf) => {
    const b = Buffer.from(buf.buffer || buf);
    json.bufferViews.push({ buffer: 0, byteOffset: off, byteLength: b.length });
    parts.push(b);
    off += b.length;
    const pad = (4 - (off % 4)) % 4;
    if (pad) {
      parts.push(Buffer.alloc(pad));
      off += pad;
    }
    return json.bufferViews.length - 1;
  };
  if (weights) {
    const j = add(new Uint8Array(12));
    const w = add(new Float32Array(weights));
    json.accessors.push(
      { bufferView: j, componentType: 5121, count: 3, type: 'VEC4' },
      { bufferView: w, componentType: 5126, count: 3, type: 'VEC4' },
    );
    Object.assign(json.meshes[0].primitives[0].attributes, { JOINTS_0: 1, WEIGHTS_0: 2 });
    json.nodes.push({ name: 'bone' });
    json.nodes[0].skin = 0;
    json.nodes[0].children = [1];
    json.skins = [{ joints: [1] }];
  }
  if (tris > 1)
    json.meshes[0].primitives[0].indices =
      (json.accessors.push({
        bufferView: add(new Uint16Array(tris * 3)),
        componentType: 5123,
        count: tris * 3,
        type: 'SCALAR',
      }),
      json.accessors.length - 1);
  if (rotation) json.nodes[0].rotation = rotation;
  if (required.length) json.extensionsUsed = json.extensionsRequired = required;
  if (image) {
    json.images = [{ bufferView: add(image), mimeType: 'image/png' }];
  }
  if (clip) {
    const t = add(new Float32Array(clip.times)),
      v = add(new Float32Array(clip.times.length * 3));
    json.accessors.push(
      { bufferView: t, componentType: 5126, count: clip.times.length, type: 'SCALAR', min: [0], max: [1] },
      { bufferView: v, componentType: 5126, count: clip.times.length, type: 'VEC3' },
    );
    json.animations = [
      {
        name: clip.name,
        samplers: [{ input: json.accessors.length - 2, output: json.accessors.length - 1 }],
        channels: [{ sampler: 0, target: { node: 0, path: 'translation' } }],
      },
    ];
  }
  const bin = Buffer.concat(parts);
  json.buffers[0].byteLength = bin.length;
  return { json, buffers: [bin] };
}
function png(w, h) {
  const b = Buffer.alloc(33);
  b.set([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);
  b.writeUInt32BE(13, 8);
  b.write('IHDR', 12, 'ascii');
  b.writeUInt32BE(w, 16);
  b.writeUInt32BE(h, 20);
  return b;
}

export function armModel({ joined = true } = {}) {
  const pos = [0.15, 0, 0, 0.15, 0.05, 0, 0.15, 0, 0.05, 0.25, 0, 0, 0.25, 0.05, 0, 0.25, 0, 0.05, 0.2, 0.05, 0];
  const wt = [1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 0.5, 0.5, 0, 0],
    jn = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0];
  const idx = joined ? [0, 1, 2, 3, 4, 5, 0, 3, 6] : [0, 1, 2, 3, 4, 5],
    at = [0, 0.2, 0.5],
    ib = at.flatMap((x) => [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, -x, 0, 0, 1]);
  const parts = [],
    views = [];
  let off = 0;
  const add = (b) => {
    views.push({ buffer: 0, byteOffset: off, byteLength: b.length });
    parts.push(b);
    off += b.length;
    const pad = (4 - (off % 4)) % 4;
    if (pad) {
      parts.push(Buffer.alloc(pad));
      off += pad;
    }
    return views.length - 1;
  };
  const P = add(Buffer.from(new Float32Array(pos).buffer)),
    J = add(Buffer.from(new Uint8Array(jn))),
    Wv = add(Buffer.from(new Float32Array(wt).buffer)),
    I = add(Buffer.from(new Uint16Array(idx).buffer)),
    B = add(Buffer.from(new Float32Array(ib).buffer));
  const json = {
    asset: { version: '2.0' },
    scene: 0,
    scenes: [{ nodes: [0, 1] }],
    nodes: [
      { name: 'body', mesh: 0, skin: 0 },
      { name: 'spine', children: [2] },
      { name: 'arm_1.L', translation: [0.2, 0, 0], children: [3] },
      { name: 'arm_2.L', translation: [0.3, 0, 0] },
    ],
    meshes: [{ primitives: [{ attributes: { POSITION: 0, JOINTS_0: 1, WEIGHTS_0: 2 }, indices: 3 }] }],
    skins: [{ joints: [1, 2, 3], inverseBindMatrices: 4 }],
    accessors: [
      { bufferView: P, componentType: 5126, count: 7, type: 'VEC3', min: [0.15, 0, 0], max: [0.25, 0.05, 0.05] },
      { bufferView: J, componentType: 5121, count: 7, type: 'VEC4' },
      { bufferView: Wv, componentType: 5126, count: 7, type: 'VEC4' },
      { bufferView: I, componentType: 5123, count: idx.length, type: 'SCALAR' },
      { bufferView: B, componentType: 5126, count: 3, type: 'MAT4' },
    ],
    bufferViews: views,
    buffers: [{ byteLength: 0 }],
  };
  const bin = Buffer.concat(parts);
  json.buffers[0].byteLength = bin.length;
  return { json, buffers: [bin] };
}

export function earModel(limb = 'ear.L') {
  const at = [
      [0, 0, 0],
      [0, 1, 0],
      [0.4, 1.2, 0],
    ],
    ring = (n, c, r) =>
      Array.from({ length: n }, (_, i) => [
        c[0] + r * Math.sin(i * 2.4),
        c[1] + r * ((2 * i) / n - 1),
        c[2] + r * Math.cos(i * 2.4),
      ]);
  const pts = [...ring(60, at[1], 0.1).map((p) => [p, 1]), ...ring(120, at[2], 0.1).map((p) => [p, 2])],
    n = pts.length;
  const bufs = [
    new Float32Array(pts.flatMap((q) => q[0])),
    new Uint8Array(pts.flatMap((q) => [q[1], 0, 0, 0])),
    new Float32Array(pts.flatMap(() => [1, 0, 0, 0])),
    new Float32Array(at.flatMap((p) => [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, -p[0], -p[1], -p[2], 1])),
  ].map((a) => Buffer.from(a.buffer));
  let off = 0;
  const views = bufs.map((b) => {
    const v = { buffer: 0, byteOffset: off, byteLength: b.length };
    off += b.length;
    return v;
  });
  const json = {
    nodes: [
      { name: 'body', mesh: 0, skin: 0 },
      { name: 'spine', children: [2] },
      { name: 'head', children: [3] },
      { name: limb },
    ],
    meshes: [{ primitives: [{ attributes: { POSITION: 0, JOINTS_0: 1, WEIGHTS_0: 2 } }] }],
    skins: [{ joints: [1, 2, 3], inverseBindMatrices: 3 }],
    bufferViews: views,
    buffers: [{ byteLength: off }],
    accessors: [
      ['VEC3', 5126, n],
      ['VEC4', 5121, n],
      ['VEC4', 5126, n],
      ['MAT4', 5126, 3],
    ].map(([type, componentType, count], i) => ({ bufferView: i, type, componentType, count })),
  };
  return { json, buffers: [Buffer.concat(bufs)] };
}

export function selfTest() {
  const out = [];
  const t = (name, ok) => {
    if (!ok) out.push('self-test: ' + name);
  };
  const has = (r, id) => r.fails.some((f) => f.startsWith(id));
  t('a clean prop passes', checkModel(tinyModel(), { kind: 'prop' }).fails.length === 0);
  t('a prop off the floor fails S106', has(checkModel(tinyModel({ y0: 0.5 }), { kind: 'prop' }), 'S106'));
  t('a wrong height fails S106', has(checkModel(tinyModel(), { height: 1.8 }), 'S106'));
  t(
    'live fire above the body is not its height (S106)',
    (() => {
      const m = tinyModel();
      m.json.accessors.push({
        bufferView: 0,
        componentType: 5126,
        count: 3,
        type: 'VEC3',
        min: [0, 0, 0],
        max: [1, 2, 0],
      });
      m.json.meshes.push({ primitives: [{ attributes: { POSITION: 1 } }] });
      m.json.nodes.push({ name: 'fire_tuft', mesh: 1 });
      m.json.scenes[0].nodes.push(m.json.nodes.length - 1);
      return !has(checkModel(m, { height: 1 }), 'S106');
    })(),
  );
  t('Draco required fails S108', has(checkModel(tinyModel({ required: ['KHR_draco_mesh_compression'] })), 'S108'));
  t('WebP required passes', !has(checkModel(tinyModel({ required: ['EXT_texture_webp'] })), 'S108'));
  t(
    'weights not adding to 1 fail S103',
    has(checkModel(tinyModel({ weights: [0.5, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0] })), 'S103'),
  );
  t(
    'a point on no bone fails S103',
    has(checkModel(tinyModel({ weights: [0, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0] })), 'S103'),
  );
  t('good weights pass', !has(checkModel(tinyModel({ weights: [1, 0, 0, 0, 0.5, 0.5, 0, 0, 1, 0, 0, 0] })), 'S103'));
  t('an unrigged character fails S112', has(checkModel(tinyModel(), { kind: 'character' }), 'S112'));
  t('a long quaternion fails S105', has(checkModel(tinyModel({ rotation: [0, 0, 0, 2] })), 'S105'));
  t('a 4096 picture fails S111', has(checkModel(tinyModel({ image: png(4096, 4096) })), 'S111'));
  t('a 2048 picture passes', !has(checkModel(tinyModel({ image: png(2048, 1024) })), 'S111'));
  t('over the owner budget fails S113', has(checkModel(tinyModel({ tris: 9000 }), { tris: 8000 }), 'S113'));
  t(
    'a triangle soup fails S127',
    (() => {
      const m = tinyModel();
      m.json.accessors[0].count = 3000;
      return has(checkModel(m, { decode: false }), 'S127');
    })(),
  );
  t(
    'a shared mesh passes S127',
    (() => {
      const m = tinyModel({ tris: 1200 });
      return !has(checkModel(m, { decode: false }), 'S127');
    })(),
  );
  t(
    'over the starting budget warns S113',
    (() => {
      const r = checkModel(tinyModel({ tris: 9000 }), { kind: 'prop' });
      return !has(r, 'S113') && r.warns.some((w) => w.startsWith('S113'));
    })(),
  );
  t(
    'key times that go back fail S114',
    has(checkModel(tinyModel({ clip: { name: 'idle', times: [0, 0.5, 0.4] } })), 'S114'),
  );
  t(
    'a missing asked-for clip fails S115',
    has(checkModel(tinyModel({ clip: { name: 'idle', times: [0, 1] } }), { clips: ['idle', 'walk'] }), 'S115'),
  );
  t(
    'bad physics fails S116',
    (() => {
      const m = tinyModel();
      m.json.scenes[0].extras = { sotcPhysics: { version: 1, mass: -1 } };
      return has(checkModel(m), 'S116');
    })(),
  );
  t(
    'deep: an index past the vertices fails S130',
    (() => {
      const m = tinyModel({ tris: 2 });
      const b = m.buffers[0],
        bv = m.json.bufferViews[m.json.accessors[m.json.meshes[0].primitives[0].indices].bufferView];
      b.writeUInt16LE(9, bv.byteOffset);
      return has(checkModel(m, { deep: true }), 'S130');
    })(),
  );
  t(
    'deep: a material nothing uses warns S137',
    (() => {
      const m = tinyModel();
      m.json.materials = [{ name: 'spare' }];
      return checkModel(m, { deep: true }).warns.some((w) => w.startsWith('S137'));
    })(),
  );
  t(
    'deep: a clean prop has no deep fault but its flat colour',
    checkModel(tinyModel(), { kind: 'prop', deep: true }).fails.every((f) => f.startsWith('S140')),
  );
  t(
    'deep: a fire_ effect host is not a flat part (S140)',
    (() => {
      const m = tinyModel();
      m.json.nodes[0].name = 'prop_fire_0';
      return !has(checkModel(m, { kind: 'prop', deep: true }), 'S140');
    })(),
  );
  t('deep: an untextured part fails S140', has(checkModel(tinyModel(), { kind: 'prop', deep: true }), 'S140'));
  t(
    'deep: a part with vertex colours passes S140',
    (() => {
      const m = tinyModel();
      m.json.meshes[0].primitives[0].attributes.COLOR_0 = 0;
      return !has(checkModel(m, { kind: 'prop', deep: true }), 'S140');
    })(),
  );
  {
    const s139 = (nm, kind) => {
      const m = armModel();
      m.json.nodes[0].name = nm;
      m.json.meshes[0].name = nm;
      return checkModel(m, { deep: true, kind }).fails.some((f) => /S139 built limbs/.test(f));
    };
    t("S139: a character's floating armour piece still fails (L751)", s139('part_armour', 'character'));
    t("S139: a machine's armour plate is not read as an arm (L751)", !s139('part_armour', 'vehicle'));
    t("S139: a machine's floating part named arm still fails (L751)", s139('part_arm', 'vehicle'));
  }
  t(
    'a big ear on its own bone is not skin the head left behind (L1260)',
    (() => {
      const m = earModel(),
        fails = [],
        info = {};
      headCheck(
        m.json,
        m.buffers,
        (id, say) => fails.push(id + say),
        () => {},
        info,
      );
      return !fails.length && info.head.near === 60;
    })(),
  );
  const headOf = (limb) => {
    const m = earModel(limb),
      fails = [],
      info = {};
    headCheck(
      m.json,
      m.buffers,
      (id, say) => fails.push(id + say),
      () => {},
      info,
    );
    return { fails, near: info.head.near };
  };
  t(
    "an insect's feeler on its own bone is not head width (L1306)",
    (() => {
      const r = headOf('feeler_1.L');
      return !r.fails.length && r.near === 60;
    })(),
  );
  t(
    'a curled horn on its own bone is not head width (L1332)',
    (() => {
      const r = headOf('horn.L');
      return !r.fails.length && r.near === 60;
    })(),
  );
  t(
    'a limb of any other name on the head is still head width (L1306)',
    headOf('crest.L').fails.some((f) => f.includes('flat front panel')),
  );
  t(
    'deep: a head with no built eyes fails S141',
    (() => {
      const m = armModel();
      m.json.nodes[3].name = 'head';
      return has(checkModel(m, { deep: true }), 'S141');
    })(),
  );
  t(
    'deep: "eyes": "none" passes S141',
    (() => {
      const m = armModel();
      m.json.nodes[3].name = 'head';
      return !has(checkModel(m, { deep: true, eyes: 'none' }), 'S141');
    })(),
  );
  t(
    'deep: a still puddle fails S143',
    (() => {
      const m = tinyModel();
      m.json.nodes[0].name = 'prop_puddle_0';
      return has(checkModel(m, { kind: 'prop', deep: true }), 'S143');
    })(),
  );
  t(
    'deep: a fluid-slime strand passes S143',
    (() => {
      const m = tinyModel();
      m.json.nodes[0].name = 'fluid-slime_0';
      return !has(checkModel(m, { kind: 'prop', deep: true }), 'S143');
    })(),
  );
  t(
    'a firefly is no fire (L1081)',
    (() => {
      const m = tinyModel();
      m.json.nodes[0].name = 'punt-firefly';
      return !has(checkModel(m, { kind: 'prop', deep: true }), 'S142');
    })(),
  );
  t(
    'deep: a solid flame fails S142',
    (() => {
      const m = tinyModel();
      m.json.nodes[0].name = 'prop_flame_0';
      return has(checkModel(m, { kind: 'prop', deep: true }), 'S142');
    })(),
  );
  t(
    'S151: a rotation under unit length warns',
    (() => {
      const m = tinyModel();
      m.json.nodes[0].rotation = [0, 0, 0, 0.99999];
      const r = checkModel(m, { kind: 'prop' });
      return (r.warns || []).some((w) => w.startsWith('S151'));
    })(),
  );
  t(
    'S151: a unit rotation is quiet',
    (() => {
      const m = tinyModel();
      m.json.nodes[0].rotation = [0, 0, 0, 1];
      const r = checkModel(m, { kind: 'prop' });
      return !(r.warns || []).some((w) => w.startsWith('S151'));
    })(),
  );
  t(
    'S152: a metal part baked matte fails',
    (() => {
      const m = tinyModel();
      m.json.materials = [
        { name: 'baked_prop_yoke', extras: { metal: 1 }, pbrMetallicRoughness: { metallicFactor: 0 } },
      ];
      const r = checkModel(m, { kind: 'prop' });
      return r.fails.some((f) => f.startsWith('S152'));
    })(),
  );
  t(
    'S152: a metal part at metalness 0.9 passes',
    (() => {
      const m = tinyModel();
      m.json.materials = [
        { name: 'baked_prop_yoke', extras: { metal: 1 }, pbrMetallicRoughness: { metallicFactor: 0.9 } },
      ];
      const r = checkModel(m, { kind: 'prop' });
      return !r.fails.some((f) => f.startsWith('S152'));
    })(),
  );
  t(
    'a seat origin is left out of the floor',
    !has(checkModel(tinyModel({ y0: -0.5 }), { kind: 'prop', origin: 'seat' }), 'S106'),
  );
  t(
    'a declared sink is allowed',
    !has(checkModel(tinyModel({ y0: -0.04 }), { kind: 'prop', floorSink: 0.05 }), 'S106'),
  );
  t('a declared sink is capped', has(checkModel(tinyModel({ y0: -0.5 }), { kind: 'prop', floorSink: 5 }), 'S106'));
  t(
    'a prop hidden by scale is left out of the floor',
    (() => {
      const m = tinyModel({ y0: -0.5, clip: { name: 'drink', times: [0, 1] } });
      m.json.animations[0].channels[0].target.path = 'scale';
      return !has(checkModel(m, { kind: 'prop' }), 'S106');
    })(),
  );
  t('deep: an arm joined to the body passes S139', !has(checkModel(armModel(), { deep: true }), 'S139'));
  t(
    'deep: an arm laid on the body as a separate piece fails S139',
    has(checkModel(armModel({ joined: false }), { deep: true }), 'S139'),
  );
  t(
    "deep: a robot's separate arm is reported, not failed",
    !has(checkModel(armModel({ joined: false }), { deep: true, robot: true }), 'S139'),
  );
  t('PNG size read', JSON.stringify(pictureSize(png(64, 32))) === '{"w":64,"h":32}');
  return out;
}

function readMeta(file) {
  try {
    return JSON.parse(fs.readFileSync(file.replace(/\.(glb|gltf)$/i, '.meta.json'), 'utf8')) || {};
  } catch {
    return {};
  }
}
function metaProps(file) {
  return Object.keys(readMeta(file).props || {});
}
function askedChecks(argv, file, arg) {
  const opts = {
    kind: arg('--kind'),
    height: arg('--height') ? +arg('--height') : 0,
    clips: arg('--clips') ? arg('--clips').split(',').filter(Boolean) : [],
    tris: arg('--tris') ? +arg('--tris') : 0,
    deep: argv.includes('--deep'),
    props: arg('--props') ? arg('--props').split(',') : metaProps(file),
    origin: arg('--origin') || readMeta(file).origin || '',
    floorSink: arg('--floor-sink') ? +arg('--floor-sink') : +readMeta(file).floorSink || 0,
    head: argv.includes('--no-head') ? 'none' : readMeta(file).head || '',
    heads: +readMeta(file).heads || 1,
    robot: argv.includes('--robot') || readMeta(file).robot === true,
    eyes: argv.includes('--no-eyes') ? 'none' : readMeta(file).eyes || '',
    eyesWhy: readMeta(file).eyes_why || '',
    mouth: readMeta(file).mouth || '',
    mouthWhy: readMeta(file).mouth_why || '',
    tolerance: arg('--tolerance') ? +arg('--tolerance') : 0,
    maxPicture: arg('--max-picture') ? +arg('--max-picture') : 0,
  };
  return opts;
}
function readOptions(argv, file, arg) {
  const opts = askedChecks(argv, file, arg);
  return opts;
}
function hornAndDelivery(argv, file, opts, r) {
  const seat = /\.glb$/i.test(file) ? hornSeat(fs.readFileSync(file)) : { horn: false };
  if (seat.horn && hornFault(seat)) r.fails.push('L1360 ' + hornFault(seat));
  if (argv.includes('--deliver')) {
    const au = auditFile(file);
    r.fails.push(...au.fails);
    r.info.audit = au.ok ? au.rows + ' rows' : 'fail';
    if (!opts.kind || opts.kind === 'character' || opts.kind === 'creature')
      r.fails.push(...eyesFile(file), ...faceFile(file), ...fitFile(file));
    if (!opts.kind || opts.kind === 'character') r.fails.push(...armsFile(file));
    if (fourLegged(file)) r.fails.push(...hindFile(file));
  }
}
function deepLegsAndHorn(argv, file, opts, r) {
  if (fourLegged(file)) {
    try {
      r.fails.push(...legsInBreath(file).fails.map((x) => 'S156 ' + x));
    } catch (e) {
      r.fails.push('S156 the standing clip cannot be read: ' + e.message);
    }
    const knees = kneeWay(fs.readFileSync(file));
    if (failsKnee(knees, argv.includes('--paw')))
      r.fails.push(
        'L1352 the front legs ' +
          (knees.wrong.length
            ? 'fold forward'
            : 'bend at the elbow, not at the knee it shows (--paw for an animal with paws)'),
      );
  }
  hornAndDelivery(argv, file, opts, r);
}
function sayOne(argv, file, r) {
  if (argv.includes('--json')) console.log(JSON.stringify({ file, ...r }, null, 1));
  else {
    console.log(
      '%s: %s%s',
      file,
      r.fails.length ? 'FAIL' : 'pass',
      r.info.triangles !== undefined
        ? ' (' +
            r.info.triangles +
            ' triangles, size ' +
            (r.info.size || []).join(' x ') +
            ' m, skins ' +
            JSON.stringify(r.info.skins) +
            ', clips ' +
            (r.info.clips || []).join(',') +
            ')'
        : '',
    );
    for (const f of r.fails) console.log('  FAIL ' + f);
    for (const w of r.warns) console.log('  WARN ' + w);
    if (r.info.tracker) console.log('  tracker: ' + r.info.tracker);
  }
  if (r.fails.length) process.exit(1);
}
function checkOne(argv, file, opts) {
  let r;
  try {
    r = checkModel(readModel(file), opts);
  } catch (e) {
    r = { fails: ['S101 the file cannot be read: ' + e.message], warns: [], info: {} };
  }
  deepLegsAndHorn(argv, file, opts, r);
  if (!argv.includes('--no-track')) {
    const v = versionOf(file),
      lt = v ? lightsFor(v.tier, !r.fails.length) : {};
    const tr = Object.keys(lt).length
      ? track(file, lt)
      : {
          configured: false,
          ok: true,
          said: v && v.tier === 'slow' ? 'no Slow column on the tracker yet (L1226)' : '',
        };
    r.info.tracker = tr.said;
    if (tr.configured && !tr.ok)
      r.fails.push(
        'S160 the model tracker was not told (' +
          tr.said +
          '): every model is on the tracker (npm run queue -- add <board>/<ref>), or pass --no-track for a throwaway file',
      );
  }
  sayOne(argv, file, r);
}
function main(argv) {
  if (argv.includes('--self-test')) {
    const bad = selfTest();
    if (bad.length) {
      console.error(bad.join('\n'));
      process.exit(1);
    }
    console.log('glbcheck: self-test passes');
    return;
  }
  const file = argv.find(
    (a, i) =>
      !a.startsWith('--') &&
      !(i > 0 && /^--(kind|height|clips|tris|tolerance|max-picture|props|origin|floor-sink)$/.test(argv[i - 1])),
  );
  if (!file) {
    console.error(
      'usage: node tools/glbcheck.mjs <file.glb|file.gltf> [--kind ' +
        Object.keys(KINDS).join('|') +
        '] [--height M] [--clips a,b] [--tris N] [--json]',
    );
    process.exit(2);
  }
  const arg = (k) => {
    const i = argv.indexOf(k);
    return i >= 0 ? argv[i + 1] : undefined;
  };
  const opts = readOptions(argv, file, arg);
  checkOne(argv, file, opts);
}
if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) main(process.argv.slice(2));
