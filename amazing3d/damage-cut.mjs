// harness/amazing3d/damage-cut.mjs - GENERATED: a solid column cut across, so its top can break off.
// Never edit by hand: a new kit release brings a new copy (harness/amazing3d/STUDIO-GUIDE.md).
// damage-cut.mjs - cuts a solid column or spire across, so its top can snap off and fall.
//
// Why: a part comes off by the pieces a model is made of (damage-building.mjs). A building carved as
// one column has no pieces: hurt, it could only crack. This breaks it along a jagged line into meshes of their own and
// gives each broken end a rough face, so it is solid stone inside and not a hollow shell.
//
// What is in it:
//   cutGlb(bytes, cuts)   the GLB with its cut meshes, as bytes, and what each one became (pure)
//   the command           node damage-cut.mjs <plan.json> [...]: cuts the plan's model in all versions
// A plan's `cuts` is { mesh, at, jag, dip }: the pattern of the mesh names it cuts, the heights in metres from the
// lowest up, how far the break wanders above and below them, and how deep each broken face is worn. A mesh `part_x`
// keeps its name below the first cut and is `part_x_cut1`, `part_x_cut2` above each.
//
// Edges: whole, the model looks exactly as it did: every triangle stays where it was with its own paint, and the new
// faces lie inside. It reads plain GLBs only (no packed shapes) and leaves a file alone that is cut already.
// Flow: write the plan with its cuts, run this once, then amazing3d-damage-building.mjs make.
// Works with: damage-building.mjs, the project's own plans, STUDIO-GUIDE.md section 11
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import * as THREE from './engine/amazing3d.min.js';

// The number kinds a GLB may hold: its code to the array that reads it.
const ARRAYS = { 5120: Int8Array, 5121: Uint8Array, 5122: Int16Array, 5123: Uint16Array, 5125: Uint32Array, 5126: Float32Array };
// How many numbers each accessor type has.
const WIDE = { SCALAR: 1, VEC2: 2, VEC3: 3, VEC4: 4 };
// The marks a GLB file and its two chunks start with, and the version.
const GLB = 0x46546c67, JSON_CHUNK = 0x4e4f534a, BIN_CHUNK = 0x004e4942, GLB_VERSION = 2;
// The most corners a mesh may have and still be numbered in two bytes.
const SHORT = 65535;
// How finely two corners in one place are told apart, in parts of a metre.
const SAME_PLACE = 2e4;
// How far a broken face's light tips from flat: 0 is a cut as smooth as a saw's.
const ROUGH = 0.3;
// How far in from a broken edge the face's ring lies, as a share of the way to its middle.
const RING = 0.35;
// How far inside the paint a face's own edge stays, as a share of its width, so nothing of it shows on a whole model.
const INSIDE = 0.02;
// A break narrower than this, in metres, is a band's and closes with a plain face.
const BAND = 0.09;
// The name a mesh gets above each cut.
const ABOVE = '_cut';

/** A GLB's JSON and its binary chunk. */
function open(bytes) {
  const b = Buffer.from(bytes);
  if (b.readUInt32LE(0) !== GLB || b.readUInt32LE(4) !== GLB_VERSION) throw new Error('not a GLB 2 file');
  const long = b.readUInt32LE(12);
  return { json: JSON.parse(b.subarray(20, 20 + long).toString('utf8')), bin: b.subarray(28 + long, 28 + long + b.readUInt32LE(20 + long)) };
}

/** An accessor's numbers, one after the other. */
function numbers({ json, bin }, id) {
  const a = json.accessors[id], view = json.bufferViews[a.bufferView], n = WIDE[a.type], Kind = ARRAYS[a.componentType], size = Kind.BYTES_PER_ELEMENT;
  if (a.sparse || view.extensions || !n) throw new Error('packed shapes cannot be cut');
  const out = new Kind(a.count * n), step = view.byteStride || n * size, from = (view.byteOffset || 0) + (a.byteOffset || 0);
  const row = new Uint8Array(out.buffer);
  for (let i = 0; i < a.count; i += 1) row.set(bin.subarray(from + i * step, from + i * step + n * size), i * n * size);
  return out;
}

/** How far the break has wandered at this angle, -1 to 1: the same for every mesh, so they part along one line. */
const wander = (a) => 0.5 * Math.sin(a * 2 + 0.7) + 0.3 * Math.sin(a * 5 + 2.1) + 0.2 * Math.sin(a * 11 + 4.4);

/** How many of the cuts a point is above. */
const levelOf = ([x, y, z], { at, jag }) => at.filter((h) => y > h + jag * wander(Math.atan2(z, x))).length;

/** The closed lines along which triangles of one level meet another level's: lists of edges, each two corners. */
function brokenEdges(corners, level, mine, other) {
  const edges = new Map(), up = new Map(), find = (k) => { while (up.get(k) !== k) { k = up.get(k); } return k; };
  corners.forEach((tri, t) => { if (level[t] === other) for (let i = 0; i < 3; i += 1) edges.set(tri[(i + 1) % 3].key + '|' + tri[i].key, true); });
  const found = [];
  corners.forEach((tri, t) => {
    if (level[t] !== mine) return;
    for (let i = 0; i < 3; i += 1) {
      const a = tri[i], b = tri[(i + 1) % 3];
      if (!edges.has(a.key + '|' + b.key)) continue;
      for (const c of [a, b]) if (!up.has(c.key)) up.set(c.key, c.key);
      up.set(find(a.key), find(b.key)); found.push([a, b]);
    }
  });
  const loops = new Map();
  for (const e of found) { const k = find(e[0].key); loops.set(k, (loops.get(k) || []).concat([e])); }
  return [...loops.values()];
}

/**
 * The rough face that closes one broken end, painted as its edge is: from the ragged edge steeply in to a ring, then
 * flat to its worn middle, with no ridges of its own (the smooth rule): the rough look is in its light. A break as
 * thin as a band's needs no ring.
 */
function faceOf(loop, dip) {
  const mid = [0, 1, 2].map((c) => loop.reduce((sum, [a]) => sum + a.at[c], 0) / loop.length);
  const wide = Math.max(...loop.map(([a]) => Math.hypot(a.at[0] - mid[0], a.at[2] - mid[2]))), { uv } = loop[0][0], way = -Math.sign(dip);
  const flat = mid[1] + dip * wide;
  mid[1] = flat;
  const inner = ({ at: [x, , z] }) => { const p = [x + (mid[0] - x) * RING, 0, z + (mid[2] - z) * RING]; p[1] = flat; return p; };
  const edge = ({ at: [x, y, z] }) => [x + (mid[0] - x) * INSIDE, y - way * wide * INSIDE, z + (mid[2] - z) * INSIDE];
  const tris = loop.flatMap(([a, b]) => (wide < BAND ? [[edge(b), edge(a), mid]] : [[edge(b), edge(a), inner(a)], [edge(b), inner(a), inner(b)], [inner(b), inner(a), mid]]));
  return tris.map((tri) => tri.map((at) => ({ at, uv, way })));
}

/** Which way a broken face looks at a point: up or down, tipped this way and that as rough stone is. */
function roughNormal(p, way) {
  const tip = (a, b, c) => ROUGH * Math.sin(p.x * a + p.z * b + c);
  return new THREE.Vector3(tip(31, 17, 0.4) + tip(-13, 43, 2), way, tip(23, -29, 1.1) + tip(47, 11, 3)).normalize().toArray();
}

/** One mesh's primitive cut: [{ level, position, normal, uv, index }], in the mesh's own space. */
function cutPrimitive(glb, prim, matrix, cuts) {
  const { POSITION, NORMAL, TEXCOORD_0, ...more } = prim.attributes;
  if (Object.keys(more).length || TEXCOORD_0 === undefined || prim.indices === undefined) throw new Error('only still, painted meshes can be cut');
  const P = numbers(glb, POSITION), N = numbers(glb, NORMAL), U = numbers(glb, TEXCOORD_0), index = numbers(glb, prim.indices), V = new THREE.Vector3(), back = matrix.clone().invert();
  if (![P, N, U].every((x) => x instanceof Float32Array)) throw new Error('packed shapes cannot be cut');
  const corner = (v) => { const at = V.fromArray(P, v * 3).applyMatrix4(matrix).toArray(); return { v, at, uv: [U[v * 2], U[v * 2 + 1]], key: at.map((x) => Math.round(x * SAME_PLACE)).join() }; };
  const corners = [];
  for (let i = 0; i < index.length; i += 3) corners.push([corner(index[i]), corner(index[i + 1]), corner(index[i + 2])]);
  const level = corners.map((tri) => levelOf([0, 1, 2].map((c) => (tri[0].at[c] + tri[1].at[c] + tri[2].at[c]) / 3), cuts));
  return [...new Set(level)].sort((a, b) => Number(a > b) - Number(a < b)).map((mine) => {
    const position = [], normal = [], uv = [], order = [], known = new Map();
    corners.forEach((tri, t) => { if (level[t] === mine) for (const { v } of tri) {
      if (!known.has(v)) { known.set(v, known.size); position.push(...P.subarray(v * 3, v * 3 + 3)); normal.push(...N.subarray(v * 3, v * 3 + 3)); uv.push(U[v * 2], U[v * 2 + 1]); }
      order.push(known.get(v));
    } });
    let next = known.size;
    const faces = [[mine + 1, -cuts.dip], [mine - 1, cuts.dip]].flatMap(([other, dip]) => brokenEdges(corners, level, mine, other).flatMap((loop) => faceOf(loop, dip)));
    for (const tri of faces) {
      tri.map((x) => new THREE.Vector3(...x.at).applyMatrix4(back)).forEach((p, i) => { position.push(...p.toArray()); normal.push(...roughNormal(p, tri[i].way)); uv.push(...tri[i].uv); order.push(next); next += 1; });
    }
    return { level: mine, kept: order.length / 3 - faces.length, faces: faces.length, position, normal, uv, index: order };
  });
}

/** The file's bytes again, with only the pictures and shapes it still uses. */
function close(json, bin, fresh) {
  const views = [], parts = [], moved = new Map();
  let long = 0;
  const add = (bytes, more) => { views.push({ buffer: 0, byteOffset: long, byteLength: bytes.length, ...more }); parts.push(bytes, Buffer.alloc(-bytes.length & 3)); long += bytes.length + (-bytes.length & 3); return views.length - 1; };
  const keep = (id) => {
    if (!moved.has(id)) { const { byteOffset = 0, byteLength, buffer, ...more } = json.bufferViews[id]; moved.set(id, add(bin.subarray(byteOffset, byteOffset + byteLength), more)); }
    return moved.get(id);
  };
  const used = [...new Set(json.meshes.flatMap((m) => m.primitives.flatMap((p) => [p.indices, ...Object.values(p.attributes)])))], to = new Map(used.map((id, i) => [id, i]));
  json.accessors = used.map((id) => {
    const { byteOffset, ...was } = json.accessors[id] || {};
    const { array, target, ...rest } = fresh.get(id) || { ...was, array: numbers({ json, bin }, id), target: was.type === 'SCALAR' ? 34963 : 34962 };
    return { ...rest, bufferView: add(Buffer.from(array.buffer), { target }) };
  });
  for (const p of json.meshes.flatMap((m) => m.primitives)) { p.indices = to.get(p.indices); for (const k of Object.keys(p.attributes)) p.attributes[k] = to.get(p.attributes[k]); }
  for (const im of json.images || []) im.bufferView = keep(im.bufferView);
  json.bufferViews = views; json.buffers = [{ byteLength: long }];
  const text = Buffer.from(JSON.stringify(json)), pad = Buffer.alloc(-text.length & 3, ' '), head = Buffer.alloc(20), mid = Buffer.alloc(8);
  [GLB, GLB_VERSION, 28 + text.length + pad.length + long, text.length + pad.length, JSON_CHUNK].forEach((v, i) => head.writeUInt32LE(v, i * 4));
  mid.writeUInt32LE(long, 0); mid.writeUInt32LE(BIN_CHUNK, 4);
  return Buffer.concat([head, text, pad, mid, ...parts]);
}

/** Cut the meshes a plan's `cuts` names: { bytes, made: [{ name, kept, faces }] }; `made` is empty for a cut file. */
export function cutGlb(bytes, cuts) {
  const glb = open(bytes), { json } = glb, re = new RegExp(cuts.mesh), fresh = new Map(), made = [];
  if (json.nodes.some((n) => String(n.name).includes(ABOVE))) return { bytes, made };
  const top = json.scenes[json.scene || 0].nodes;
  let id = json.accessors.length;
  const store = (values, Kind, type, componentType, target, more) => { fresh.set(id, { array: Kind.from(values), target, componentType, type, count: values.length / WIDE[type], ...more }); id += 1; return id - 1; };
  for (const at of [...top]) {
    const node = json.nodes[at];
    if (node.mesh === undefined || !re.test(node.name)) continue;
    if (json.meshes[node.mesh].primitives.length !== 1 || node.matrix) throw new Error(node.name + ' is no plain mesh');
    const [prim] = json.meshes[node.mesh].primitives, matrix = new THREE.Matrix4().compose(new THREE.Vector3(...(node.translation || [0, 0, 0])), new THREE.Quaternion(...(node.rotation || [0, 0, 0, 1])), new THREE.Vector3(...(node.scale || [1, 1, 1])));
    for (const x of cutPrimitive(glb, prim, matrix, cuts)) {
      const name = node.name + (x.level ? ABOVE + x.level : ''), side = (pick) => [0, 1, 2].map((c) => x.position.reduce((best, v, i) => (i % 3 === c ? pick(best, Math.fround(v)) : best), pick === Math.min ? Infinity : -Infinity));
      const attributes = { POSITION: store(x.position, Float32Array, 'VEC3', 5126, 34962, { min: side(Math.min), max: side(Math.max) }), NORMAL: store(x.normal, Float32Array, 'VEC3', 5126, 34962), TEXCOORD_0: store(x.uv, Float32Array, 'VEC2', 5126, 34962) };
      const small = x.position.length / 3 <= SHORT, mesh = { name, primitives: [{ ...prim, attributes, indices: store(x.index, small ? Uint16Array : Uint32Array, 'SCALAR', small ? 5123 : 5125, 34963) }] };
      if (!x.level) json.meshes[node.mesh] = mesh; else { json.meshes.push(mesh); json.nodes.push({ ...node, name, mesh: json.meshes.length - 1 }); top.push(json.nodes.length - 1); }
      made.push({ name, kept: x.kept, faces: x.faces });
    }
  }
  if (!made.length) throw new Error('no mesh is named ' + cuts.mesh);
  return { bytes: close(json, glb.bin, fresh), made };
}

/** Cut every version of each plan's model, in place. */
function main(plans) {
  if (!plans.length) throw new Error('use: node harness/amazing3d/damage-cut.mjs <plan.json> [...]');
  for (const file of plans) {
    const plan = JSON.parse(fs.readFileSync(file, 'utf8'));
    if (!plan.cuts) throw new Error(plan.name + ' has no cuts in its plan');
    for (const end of ['.glb', '.pc.glb', '.phone.glb']) {
      const to = plan.model.replace(/\.glb$/, end), { bytes, made } = cutGlb(fs.readFileSync(to), plan.cuts);
      if (made.length) fs.writeFileSync(to, bytes);
      console.log(path.basename(to) + ': ' + (made.length ? made.map((m) => m.name + ' ' + m.kept + ' + ' + m.faces).join(', ') : 'cut already'));
    }
  }
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) try { main(process.argv.slice(2)); } catch (err) { console.error(err.message); process.exitCode = 1; }
