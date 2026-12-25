// app/shell/tiers.js - makes a model's PC game and Phone game versions from its Original.
// Flow: makeTier() reads the file, marks the triangles that must stay as built (the face, the eyes, the shoulders where
// the arms join, small pieces), then cuts the rest by one shape error for the whole model, the smallest that brings it
// under the limit, so the triangles whose loss shows least go first. Points nothing uses are dropped. Bones, weights,
// materials, pictures and moves are the Original's own.
// Works with: glb.js (the file), meshopt-simplifier.js (the cut), tiers-worker.js (the only caller in the app).
import { addAccessor, readAccessor, readGlb, readValues, writeGlb } from './glb.js';
import { MeshoptSimplifier } from './meshopt-simplifier.js';

// The most triangles each version may have: people and creatures, then vehicles, machines, buildings and props.
export const LIMITS = { pc: { figure: 60000, object: 60000 }, phone: { figure: 20000, object: 30000 } };
// A worn or carried piece (a hat, a helmet, a pack): cloth and metal, not face, unless it is hair on the face.
const WORN = /^(part|prop)_/i;
const FACE_HAIR = /^prop_(moustache|mustache|beard|sideburn)/i;
// Bones that carry the head, and the parts of a face that are never cut.
const HEAD = /^(mixamorig:?)?(head|skull)$/i;
const DETAIL =
  /^(eye|eyeball|pupil|iris|lid|brow|lip|teeth|tooth|mouth|tongue|nose|ear|whisk|shape_eye|shape_lash|lash)/i;
// The top bone of an arm, and any bone of an arm: skin pulled by both an arm and the body is where they join.
const ARM_TOP = /^(upper_?arm|arm_?1|clavicle|shoulder)/i;
const ARM = /arm|elbow|wrist|hand|palm|finger|thumb|claw|clavicle|shoulder/i;
// A bone's pull on a point that makes it part of the face, and the pull from each side that makes it part of a join.
const FACE_PULL = 0.02;
const JOIN_PULL = 0.3;
// A piece this small (a claw, a tooth, a stud) is kept whole.
const SMALL = 64;
// How far a cut may go, tried in turn until one fits, each as a share of the model's size: the body, the face's plain
// skin, and the face's details (lids, brows, lips, nose, ears), which move at most half a millimetre on a person. The
// eyes are never cut. Past the last one a cut would show.
const STEPS = [
  { body: 0.005, skin: 0, detail: 0, face: 'same' },
  { body: 0.005, skin: 0.00125, detail: 0, face: 'thinned' },
  { body: 0.0075, skin: 0.0019, detail: 0.0003, face: 'thinned' },
];
// The last resorts when no step fits: the body may move by up to 4 in 100 of the model's size, first with the face as
// built, then with the face thinned as lightly as the last step thins it.
const ROUGH = [
  { body: 0.04, skin: 0, detail: 0, face: 'rough' },
  { body: 0.04, skin: 0.0019, detail: 0.0003, face: 'roughThinned' },
];
// The eyes and the layers laid on them, cut for no version.
const EYE = /^(shape_)?eye(ball)?s?\d*[._]?[LR]?(_(iris|irisring|pupil|shine))?$|iris|pupil/i;
// How much a changed normal or texture place counts against a changed shape.
const LOOK_WEIGHTS = [0.25, 0.25, 0.25, 0.5, 0.5];

// Returns the set of node numbers at and under every node whose name matches.
function under(doc, match) {
  const found = new Set();
  const add = (n) => {
    if (found.has(n)) return;
    found.add(n);
    for (const c of doc.nodes[n].children || []) add(c);
  };
  doc.nodes.forEach((node, n) => match.test(node.name || '') && add(n));
  return found;
}

// Gives every point that shares its place with a marked point the same mark, so a seam cannot open.
function spread(marks, twin) {
  const on = new Uint8Array(marks.length);
  for (let v = 0; v < marks.length; v++) if (marks[v]) on[twin[v]] = 1;
  for (let v = 0; v < marks.length; v++) marks[v] = on[twin[v]];
}

// Marks the points of every triangle that has a marked corner.
function whole(marks, index) {
  const out = new Uint8Array(marks.length);
  for (let t = 0; t < index.length; t += 3)
    if (marks[index[t]] || marks[index[t + 1]] || marks[index[t + 2]])
      out[index[t]] = out[index[t + 1]] = out[index[t + 2]] = 1;
  return out;
}

// Reads one piece of a mesh: its shape, its look and which points stay as built.
function readPart(glb, part, node, faces) {
  const { doc } = glb;
  const at = part.attributes;
  const place = readValues(glb, at.POSITION);
  const count = place.count;
  const index =
    part.indices === undefined
      ? Uint32Array.from({ length: count }, (_, i) => i)
      : Uint32Array.from(readAccessor(glb, part.indices).array);
  const look = new Float32Array(count * 5);
  const normal = at.NORMAL === undefined ? null : readValues(glb, at.NORMAL).array;
  const uv = at.TEXCOORD_0 === undefined ? null : readValues(glb, at.TEXCOORD_0).array;
  for (let v = 0; v < count; v++) {
    if (normal) look.set(normal.subarray(v * 3, v * 3 + 3), v * 5);
    if (uv) look.set(uv.subarray(v * 2, v * 2 + 2), v * 5 + 3);
  }
  const face = new Uint8Array(count);
  const detail = new Uint8Array(count);
  const join = new Uint8Array(count);
  const name = doc.nodes[node].name || '';
  const isDetail =
    faces.detail.has(node) || DETAIL.test(name) || DETAIL.test(doc.meshes[doc.nodes[node].mesh].name || '');
  const skin = doc.nodes[node].skin === undefined ? null : doc.skins[doc.nodes[node].skin];
  const worn = WORN.test(name) && !FACE_HAIR.test(name) && !DETAIL.test(name.replace(WORN, ''));
  if (!worn && (isDetail || FACE_HAIR.test(name))) detail.fill(1);
  if (!worn && (isDetail || (!skin && faces.head.has(node)))) face.fill(1);
  if (skin && at.JOINTS_0 !== undefined) {
    const joints = readAccessor(glb, at.JOINTS_0).array;
    const pulls = readValues(glb, at.WEIGHTS_0).array;
    for (let v = 0; v < count; v++) {
      const pull = { head: 0, detail: 0, arm: 0, body: 0 };
      for (let k = v * 4; k < v * 4 + 4; k++) {
        const bone = skin.joints[joints[k]];
        const boneName = (doc.nodes[bone] && doc.nodes[bone].name) || '';
        if (faces.head.has(bone)) pull.head += pulls[k];
        if (faces.detail.has(bone)) pull.detail += pulls[k];
        if (ARM_TOP.test(boneName)) pull.arm += pulls[k];
        else if (!ARM.test(boneName)) pull.body += pulls[k];
      }
      if (!worn && pull.head > FACE_PULL) face[v] = 1;
      if (!worn && pull.detail > FACE_PULL) detail[v] = 1;
      if (pull.arm > JOIN_PULL && pull.body > JOIN_PULL) join[v] = 1;
    }
  }
  const twin = MeshoptSimplifier.generatePositionRemap(place.array, 3);
  const small = index.length / 3 <= SMALL;
  const lock = whole(
    face.map((x, v) => x || join[v]),
    index,
  );
  const fine = whole(detail, index);
  if (small) lock.fill(1);
  if (small) fine.fill(1);
  spread(lock, twin);
  spread(fine, twin);
  const eye = EYE.test(name);
  return { part, place: place.array, look, index, face, lock, fine, eye, small, twin, cut: index };
}

// Cuts one piece by a shape error, leaving the locked points and open edges where they are.
function cut(p, index, lock, error, edges) {
  const flags = edges ? ['ErrorAbsolute', 'LockBorder'] : ['ErrorAbsolute'];
  return MeshoptSimplifier.simplifyWithAttributes(index, p.place, 3, p.look, 5, LOOK_WEIGHTS, lock, 0, error, flags)[0];
}

// Cuts every piece by a share (0 to 1) of one step's errors and returns the triangles left.
function cutAll(parts, step, share) {
  let left = 0;
  for (const p of parts) {
    p.cut = cut(p, p.index, p.lock, step.body * share, true);
    if (step.skin > 0) {
      // the body stays as just cut, and so do the eyes, lids, brows, lips, nose and ears
      const lock = Uint8Array.from(p.fine);
      for (let t = 0; t < p.cut.length; t += 3) {
        const [a, b, c] = p.cut.subarray(t, t + 3);
        if (!(p.face[a] || p.face[b] || p.face[c])) lock[a] = lock[b] = lock[c] = 1;
      }
      spread(lock, p.twin);
      p.cut = cut(p, p.cut, lock, step.skin * share, false);
    }
    if (step.detail > 0 && !p.eye && !p.small) {
      // now only the face's details may move, and only by a hair
      const lock = p.fine.map((x) => (x ? 0 : 1));
      spread(lock, p.twin);
      p.cut = cut(p, p.cut, lock, step.detail, false);
    }
    left += p.cut.length / 3;
  }
  return left;
}

// Finds the smallest share of a step's errors whose cut comes under the limit, by halving, and leaves that cut made.
function smallest(parts, step, limit) {
  let low = 0.001;
  let high = 1;
  for (let k = 0; k < 12; k++) {
    const middle = Math.sqrt(low * high);
    if (cutAll(parts, step, middle) > limit) low = middle;
    else high = middle;
  }
  return cutAll(parts, step, high);
}

// Stores a cut piece's triangles and drops the points they no longer use from every one of its attributes.
function store(glb, p) {
  const { part } = p;
  const { doc } = glb;
  const place = new Int32Array(p.face.length).fill(-1);
  const kept = [];
  const index = p.cut.map((v) => {
    if (place[v] < 0) place[v] = kept.push(v) - 1;
    return place[v];
  });
  const short = kept.length < 65535;
  part.indices = addAccessor(
    glb,
    short ? Uint16Array.from(index) : index,
    { type: 'SCALAR', componentType: short ? 5123 : 5125 },
    34963,
  );
  for (const set of [part.attributes, ...(part.targets || [])])
    for (const key of Object.keys(set)) {
      const like = doc.accessors[set[key]];
      const { array, width } = readAccessor(glb, set[key]);
      const out = new array.constructor(kept.length * width);
      kept.forEach((v, i) => out.set(array.subarray(v * width, (v + 1) * width), i * width));
      set[key] = addAccessor(glb, out, like, 34962);
    }
}

// Makes one lighter version of a model under limit triangles. Returns { bytes, before, after, face }: face says whether
// the face is the Original's own ('same'), was thinned to fit ('thinned'), or there is no head bone to tell ('none').
export async function makeTier(bytes, limit) {
  await MeshoptSimplifier.ready;
  const glb = readGlb(bytes);
  const { doc } = glb;
  if ((doc.extensionsRequired || []).some((x) => /draco|meshopt/i.test(x)))
    throw new Error('The model is stored compressed. Export it without compression.');
  const head = under(doc, HEAD);
  const detail = new Set([...under(doc, DETAIL)].filter((n) => head.has(n)));
  const parts = [];
  const seen = new Set();
  doc.nodes.forEach((node, n) => {
    if (node.mesh === undefined) return;
    for (const part of doc.meshes[node.mesh].primitives) {
      if ((part.mode !== undefined && part.mode !== 4) || seen.has(part)) continue;
      seen.add(part);
      parts.push(readPart(glb, part, n, { head, detail }));
    }
  });
  const before = parts.reduce((s, p) => s + p.index.length / 3, 0);
  const has = parts.some((p) => p.face.some((x) => x));
  if (before <= limit) return { bytes, before, after: before, face: has ? 'same' : 'none' };
  const low = [Infinity, Infinity, Infinity];
  const high = [-Infinity, -Infinity, -Infinity];
  for (const p of parts)
    p.place.forEach((x, i) => {
      low[i % 3] = Math.min(low[i % 3], x);
      high[i % 3] = Math.max(high[i % 3], x);
    });
  const size = Math.max(...high.map((x, k) => x - low[k]));
  let least = before;
  for (const step of STEPS) {
    const real = { body: step.body * size, skin: step.skin * size, detail: step.detail * size };
    least = Math.min(least, cutAll(parts, real, 1));
    if (least > limit) continue;
    const after = smallest(parts, real, limit);
    // pieces that came through whole keep their data
    for (const p of parts) if (p.cut.length !== p.index.length) store(glb, p);
    return { bytes: writeGlb(glb), before, after, face: has ? step.face : 'none' };
  }
  // No step keeps every cut out of sight: cut the body harder, only as hard as the limit needs, the face kept as built
  // where that is enough, and say so, so the person looks at it before using it instead of meeting a dead end.
  for (const step of ROUGH) {
    const rough = { body: step.body * size, skin: step.skin * size, detail: step.detail * size };
    least = Math.min(least, cutAll(parts, rough, 1));
    if (least > limit) continue;
    const after = smallest(parts, rough, limit);
    for (const p of parts) if (p.cut.length !== p.index.length) store(glb, p);
    return { bytes: writeGlb(glb), before, after, face: has || step.face === 'rough' ? step.face : 'rough' };
  }
  throw new Error(
    'It cannot go under ' +
      limit.toLocaleString('en-US') +
      ' triangles without the cuts showing (' +
      least.toLocaleString('en-US') +
      ' is the least, even with the body cut hard and the face lightly thinned). Make this version by hand.',
  );
}
