// app/shell/glb.js - reads and writes binary glTF files (.glb) with typed arrays, for the tier maker.
// Flow: readGlb() splits a file into its JSON and its data; readAccessor() gives one accessor's numbers, sparse parts
// filled in; addAccessor() stores new numbers; writeGlb() drops the data nothing uses any more and joins it all again.
// Works with: tiers.js (the only caller).

// The first word of every .glb file, and the names of its JSON and data blocks.
const MAGIC = 0x46546c67;
const JSON_BLOCK = 0x4e4f534a;
const DATA_BLOCK = 0x004e4942;
// The typed array for each glTF component type.
const ARRAYS = {
  5120: Int8Array,
  5121: Uint8Array,
  5122: Int16Array,
  5123: Uint16Array,
  5125: Uint32Array,
  5126: Float32Array,
};
// How many numbers one element of each accessor type holds.
const WIDTH = { SCALAR: 1, VEC2: 2, VEC3: 3, VEC4: 4, MAT2: 4, MAT3: 9, MAT4: 16 };

// Splits a .glb file's bytes into { doc, data }, or throws in plain words when it is not one.
export function readGlb(bytes) {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  if (bytes.byteLength < 20 || view.getUint32(0, true) !== MAGIC || view.getUint32(4, true) !== 2)
    throw new Error('This is not a glTF 2.0 .glb file.');
  let doc = null;
  let data = new Uint8Array(0);
  for (let at = 12; at + 8 <= bytes.byteLength;) {
    const size = view.getUint32(at, true);
    const kind = view.getUint32(at + 4, true);
    const body = bytes.subarray(at + 8, at + 8 + size);
    if (body.length < size) throw new Error('The file is cut short.');
    if (kind === JSON_BLOCK) doc = JSON.parse(new TextDecoder().decode(body));
    else if (kind === DATA_BLOCK) data = body;
    at += 8 + size;
  }
  if (!doc) throw new Error('The file holds no model.');
  if ((doc.buffers || []).some((b, i) => i > 0 || b.uri)) throw new Error('The model keeps its data in other files.');
  return { doc, data };
}

// Copies count elements of width numbers out of a buffer view, whatever its spacing.
function copyView(glb, viewIndex, offset, type, count, width) {
  const view = glb.doc.bufferViews[viewIndex];
  if (view.extensions && view.extensions.EXT_meshopt_compression)
    throw new Error('The model is stored compressed. Export it without compression.');
  const size = type.BYTES_PER_ELEMENT;
  const step = view.byteStride || size * width;
  const start = (view.byteOffset || 0) + offset;
  const out = new type(count * width);
  const bytes = new Uint8Array(out.buffer);
  if (count && start + step * (count - 1) + size * width > glb.data.length) throw new Error('The file is cut short.');
  for (let i = 0; i < count; i++)
    bytes.set(glb.data.subarray(start + i * step, start + i * step + size * width), i * size * width);
  return out;
}

// Returns one accessor's stored numbers as { array, width, count }, its sparse changes laid in.
export function readAccessor(glb, index) {
  const a = glb.doc.accessors[index];
  const type = ARRAYS[a.componentType];
  const width = WIDTH[a.type];
  const array =
    a.bufferView === undefined
      ? new type(a.count * width)
      : copyView(glb, a.bufferView, a.byteOffset || 0, type, a.count, width);
  if (a.sparse) {
    const { count, indices, values } = a.sparse;
    const where = copyView(glb, indices.bufferView, indices.byteOffset || 0, ARRAYS[indices.componentType], count, 1);
    const what = copyView(glb, values.bufferView, values.byteOffset || 0, type, count, width);
    where.forEach((v, i) => array.set(what.subarray(i * width, (i + 1) * width), v * width));
  }
  return { array, width, count: a.count };
}

// Returns an accessor's numbers as plain values: whole numbers that stand for fractions are turned back into them.
export function readValues(glb, index) {
  const a = glb.doc.accessors[index];
  const got = readAccessor(glb, index);
  if (a.componentType === 5126) return got;
  const most = { 5120: 127, 5121: 255, 5122: 32767, 5123: 65535 }[a.componentType];
  const scale = a.normalized && most ? 1 / most : 1;
  return { ...got, array: Float32Array.from(got.array, (x) => Math.max(-1, x * scale) || x * scale) };
}

// Stores numbers as a new accessor of the given shape and returns its index. Vertex data is spaced to 4 bytes.
export function addAccessor(glb, array, like, target) {
  const width = WIDTH[like.type];
  const count = array.length / width;
  const size = array.BYTES_PER_ELEMENT * width;
  const step = target === 34962 ? Math.ceil(size / 4) * 4 : size;
  const bytes = new Uint8Array(step * count);
  const from = new Uint8Array(array.buffer, array.byteOffset, array.byteLength);
  for (let i = 0; i < count; i++) bytes.set(from.subarray(i * size, (i + 1) * size), i * step);
  glb.added = glb.added || new Map();
  const view = { buffer: 0, byteLength: bytes.length, target };
  if (step !== size) view.byteStride = step;
  glb.doc.bufferViews.push(view);
  glb.added.set(view, bytes);
  const made = {
    bufferView: glb.doc.bufferViews.length - 1,
    componentType: like.componentType,
    count,
    type: like.type,
  };
  if (like.normalized) made.normalized = true;
  if (like.min) {
    made.min = new Array(width).fill(Infinity);
    made.max = new Array(width).fill(-Infinity);
    array.forEach((x, i) => {
      made.min[i % width] = Math.min(made.min[i % width], x);
      made.max[i % width] = Math.max(made.max[i % width], x);
    });
  }
  glb.doc.accessors.push(made);
  return glb.doc.accessors.length - 1;
}

// Calls fn(holder, key) for every place in the file that names an accessor.
function eachAccessor(doc, fn) {
  for (const mesh of doc.meshes || [])
    for (const part of mesh.primitives) {
      if (part.indices !== undefined) fn(part, 'indices');
      for (const set of [part.attributes, ...(part.targets || [])]) for (const k of Object.keys(set)) fn(set, k);
    }
  for (const skin of doc.skins || []) if (skin.inverseBindMatrices !== undefined) fn(skin, 'inverseBindMatrices');
  for (const clip of doc.animations || [])
    for (const s of clip.samplers) {
      fn(s, 'input');
      fn(s, 'output');
    }
  for (const node of doc.nodes || []) {
    const copies = node.extensions && node.extensions.EXT_mesh_gpu_instancing;
    if (copies) for (const k of Object.keys(copies.attributes)) fn(copies.attributes, k);
  }
}

// Keeps only the listed items of a list and tells every holder its item's new place.
function pack(list, holders) {
  const used = [...new Set(holders.map(([o, k]) => o[k]))].sort((a, b) => a - b);
  const place = new Map(used.map((old, i) => [old, i]));
  for (const [o, k] of holders) o[k] = place.get(o[k]);
  return used.map((i) => list[i]);
}

// Joins the model into .glb bytes again, leaving out accessors and data nothing uses.
export function writeGlb(glb) {
  const { doc } = glb;
  const accessors = [];
  eachAccessor(doc, (o, k) => accessors.push([o, k]));
  doc.accessors = pack(doc.accessors, accessors);
  const views = [];
  for (const a of doc.accessors) {
    if (a.bufferView !== undefined) views.push([a, 'bufferView']);
    if (a.sparse) views.push([a.sparse.indices, 'bufferView'], [a.sparse.values, 'bufferView']);
  }
  for (const image of doc.images || []) if (image.bufferView !== undefined) views.push([image, 'bufferView']);
  doc.bufferViews = pack(doc.bufferViews, views);
  const parts = [];
  let size = 0;
  for (const view of doc.bufferViews) {
    const start = view.byteOffset || 0;
    const bytes = (glb.added && glb.added.get(view)) || glb.data.subarray(start, start + view.byteLength);
    view.byteOffset = size;
    parts.push([size, bytes]);
    size += Math.ceil(bytes.length / 4) * 4;
  }
  doc.buffers = [{ byteLength: size }];
  const text = new TextEncoder().encode(JSON.stringify(doc));
  const textSize = Math.ceil(text.length / 4) * 4;
  const out = new Uint8Array(12 + 8 + textSize + 8 + size);
  const head = new DataView(out.buffer);
  [MAGIC, 2, out.length, textSize, JSON_BLOCK].forEach((x, i) => head.setUint32(i * 4, x, true));
  out.fill(0x20, 20, 20 + textSize);
  out.set(text, 20);
  head.setUint32(20 + textSize, size, true);
  head.setUint32(24 + textSize, DATA_BLOCK, true);
  for (const [at, bytes] of parts) out.set(bytes, 28 + textSize + at);
  return out;
}
