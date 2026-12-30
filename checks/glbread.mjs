import fs from 'node:fs';
import path from 'node:path';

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
export const MIME_OK = ['image/jpeg', 'image/png', 'image/webp'];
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
export function apply(m, p) {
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

export function worldMatrix(json, par, i) {
  let m = trs(json.nodes[i]);
  for (let q = par[i]; q !== undefined; q = par[q]) m = mul(trs(json.nodes[q]), m);
  return m;
}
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
export function childMap(json) {
  const kids = {};
  for (const [i, n] of (json.nodes || []).entries()) if (n.children && n.children.length) kids[i] = [...n.children];
  return kids;
}
export function branchOf(kids, start) {
  const all = new Set(),
    walk = (i) => {
      all.add(i);
      for (const c of kids[i] || []) walk(c);
    };
  walk(start);
  return all;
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
export function rimBare(pts, others, r) {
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
export function triDist(p, P, ia, ib, ic) {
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
