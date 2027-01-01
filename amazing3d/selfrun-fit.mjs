// harness/amazing3d/selfrun-fit.mjs - GENERATED: the outline fit: moves a model's outline toward the art, band by band.
// Never edit by hand: a new kit release brings a new copy (harness/amazing3d/SELF-RUN.md).
// selfrun-fit.mjs - THE OUTLINE FIT: Amazing3D's first native way to correct a model by itself. It
// takes the measured outline of a model and of its art (selfrun/measure.js), band by band up the
// height, and widens or narrows the model's geometry in each band toward the art: front view sets the side to side
// width (x), side view the front to back depth (z). No Blender, no AI: plain arithmetic on the GLB's own points.
//
// Why: Amazing3D corrects its own models first; only after five measured failures does it go to Blender or AI
// (SELF-RUN.md).
//
// What is in it:
//   worldBox(glb)                       the rest pose's world box as this file computes it (checked against the
//                                       drawing)
//   fitOutline(glb, measure, settings)  a new { json, bin } with each band scaled and shifted toward the art; the input
//                                       is unchanged
//
// Its edges: pure functions on a parsed GLB (project.mjs readNativeGlb). Moves only POSITION
// points (and their accessor min/max); bones, weights, morph deltas, paint and clips are untouched, so a rig still
// fits. Refuses what it cannot move honestly: packed or quantised positions, one point list shared by two places in
// the scene, or a rest pose whose world box differs from the drawing's (then the measurement would be of another
// shape). A step is capped (FIT_LIMIT) so one bad measurement cannot wreck a model; the next attempt measures again.
// Rules: SELF-RUN.md; held by tools/verify-amazing3d-selfrun.mjs (check:amazing3d-jobs).
// Flow: worldBox() checks the model against the drawing; fitOutline() moves each band's points toward the art.
// Works with: selfrun.mjs (the loop) and project.mjs (the GLB reader).

// at most a quarter wider or a fifth narrower per band per attempt: a fit is a nudge measured again, never a remodel
export const FIT_LIMIT = { min: 0.8, max: 1.25 };
// a band moves at most 5% of the figure's height sideways per attempt (a leaning tail, a gown worn forward)
export const SHIFT_LIMIT = 0.05;
const FLOAT = 5126; // glTF componentType for 32-bit floats, the only positions this edits

// Multiplies two 4 x 4 matrices.
function multiply(a, b) {
  const out = new Array(16).fill(0);
  for (let r = 0; r < 4; r++) for (let c = 0; c < 4; c++) for (let k = 0; k < 4; k++) out[c * 4 + r] += a[k * 4 + r] * b[c * 4 + k];
  return out;
}

// Builds a node's matrix from its position, turn and scale.
function compose(node) {
  if (node.matrix) return node.matrix.slice();
  const [tx, ty, tz] = node.translation || [0, 0, 0];
  const [x, y, z, w] = node.rotation || [0, 0, 0, 1];
  const [sx, sy, sz] = node.scale || [1, 1, 1];
  return [
    (1 - 2 * (y * y + z * z)) * sx, 2 * (x * y + z * w) * sx, 2 * (x * z - y * w) * sx, 0,
    2 * (x * y - z * w) * sy, (1 - 2 * (x * x + z * z)) * sy, 2 * (y * z + x * w) * sy, 0,
    2 * (x * z + y * w) * sz, 2 * (y * z - x * w) * sz, (1 - 2 * (x * x + y * y)) * sz, 0,
    tx, ty, tz, 1,
  ];
}

// Inverts a 4 x 4 matrix.
function invert(m) {
  // general 4 x 4 inverse (cofactors); node matrices are affine, so this never meets a projective one
  const inv = new Array(16);
  inv[0] = m[5] * m[10] * m[15] - m[5] * m[11] * m[14] - m[9] * m[6] * m[15] + m[9] * m[7] * m[14] + m[13] * m[6] * m[11] - m[13] * m[7] * m[10];
  inv[4] = -m[4] * m[10] * m[15] + m[4] * m[11] * m[14] + m[8] * m[6] * m[15] - m[8] * m[7] * m[14] - m[12] * m[6] * m[11] + m[12] * m[7] * m[10];
  inv[8] = m[4] * m[9] * m[15] - m[4] * m[11] * m[13] - m[8] * m[5] * m[15] + m[8] * m[7] * m[13] + m[12] * m[5] * m[11] - m[12] * m[7] * m[9];
  inv[12] = -m[4] * m[9] * m[14] + m[4] * m[10] * m[13] + m[8] * m[5] * m[14] - m[8] * m[6] * m[13] - m[12] * m[5] * m[10] + m[12] * m[6] * m[9];
  inv[1] = -m[1] * m[10] * m[15] + m[1] * m[11] * m[14] + m[9] * m[2] * m[15] - m[9] * m[3] * m[14] - m[13] * m[2] * m[11] + m[13] * m[3] * m[10];
  inv[5] = m[0] * m[10] * m[15] - m[0] * m[11] * m[14] - m[8] * m[2] * m[15] + m[8] * m[3] * m[14] + m[12] * m[2] * m[11] - m[12] * m[3] * m[10];
  inv[9] = -m[0] * m[9] * m[15] + m[0] * m[11] * m[13] + m[8] * m[1] * m[15] - m[8] * m[3] * m[13] - m[12] * m[1] * m[11] + m[12] * m[3] * m[9];
  inv[13] = m[0] * m[9] * m[14] - m[0] * m[10] * m[13] - m[8] * m[1] * m[14] + m[8] * m[2] * m[13] + m[12] * m[1] * m[10] - m[12] * m[2] * m[9];
  inv[2] = m[1] * m[6] * m[15] - m[1] * m[7] * m[14] - m[5] * m[2] * m[15] + m[5] * m[3] * m[14] + m[13] * m[2] * m[7] - m[13] * m[3] * m[6];
  inv[6] = -m[0] * m[6] * m[15] + m[0] * m[7] * m[14] + m[4] * m[2] * m[15] - m[4] * m[3] * m[14] - m[12] * m[2] * m[7] + m[12] * m[3] * m[6];
  inv[10] = m[0] * m[5] * m[15] - m[0] * m[7] * m[13] - m[4] * m[1] * m[15] + m[4] * m[3] * m[13] + m[12] * m[1] * m[7] - m[12] * m[3] * m[5];
  inv[14] = -m[0] * m[5] * m[14] + m[0] * m[6] * m[13] + m[4] * m[1] * m[14] - m[4] * m[2] * m[13] - m[12] * m[1] * m[6] + m[12] * m[2] * m[5];
  inv[3] = -m[1] * m[6] * m[11] + m[1] * m[7] * m[10] + m[5] * m[2] * m[11] - m[5] * m[3] * m[10] - m[9] * m[2] * m[7] + m[9] * m[3] * m[6];
  inv[7] = m[0] * m[6] * m[11] - m[0] * m[7] * m[10] - m[4] * m[2] * m[11] + m[4] * m[3] * m[10] + m[8] * m[2] * m[7] - m[8] * m[3] * m[6];
  inv[11] = -m[0] * m[5] * m[11] + m[0] * m[7] * m[9] + m[4] * m[1] * m[11] - m[4] * m[3] * m[9] - m[8] * m[1] * m[7] + m[8] * m[3] * m[5];
  inv[15] = m[0] * m[5] * m[10] - m[0] * m[6] * m[9] - m[4] * m[1] * m[10] + m[4] * m[2] * m[9] + m[8] * m[1] * m[6] - m[8] * m[2] * m[5];
  const det = m[0] * inv[0] + m[1] * inv[4] + m[2] * inv[8] + m[3] * inv[12];
  if (Math.abs(det) < 1e-12) throw new Error('a scene node has a flat (non-invertible) transform: the fit cannot move its points');
  return inv.map((v) => v / det);
}

const apply = (m, x, y, z) => [m[0] * x + m[4] * y + m[8] * z + m[12], m[1] * x + m[5] * y + m[9] * z + m[13], m[2] * x + m[6] * y + m[10] * z + m[14]];

/** Every POSITION point list the scene draws, once each, with the world matrix of the one node that draws it. */
function positionLists(json) {
  const scene = json.scenes?.[json.scene ?? 0];
  const roots = scene ? scene.nodes : json.nodes.map((_, i) => i);
  const found = new Map();
  const walk = (index, parent) => {
    const node = json.nodes[index];
    const world = multiply(parent, compose(node));
    if (node.mesh !== undefined) for (const prim of json.meshes[node.mesh].primitives) {
      const accessor = prim.attributes?.POSITION;
      if (accessor === undefined) continue;
      if (found.has(accessor) && found.get(accessor).node !== index) throw new Error('one point list is drawn in two places (accessor ' + accessor + '): the fit would move both; refused');
      found.set(accessor, { node: index, world });
    }
    for (const child of node.children || []) walk(child, world);
  };
  const identity = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1];
  for (const r of roots) walk(r, identity);
  return found;
}

// Opens one accessor's points for reading and writing.
function view(json, bin, index) {
  const accessor = json.accessors[index];
  if (accessor.componentType !== FLOAT || accessor.type !== 'VEC3' || accessor.normalized || accessor.sparse) throw new Error('positions in accessor ' + index + ' are packed, quantised or sparse: the fit edits plain float points only');
  const bufferView = json.bufferViews[accessor.bufferView];
  const stride = bufferView.byteStride || 12;
  const start = (bufferView.byteOffset || 0) + (accessor.byteOffset || 0);
  const data = new DataView(bin.buffer, bin.byteOffset, bin.byteLength);
  return { accessor, count: accessor.count, get: (i, c) => data.getFloat32(start + i * stride + c * 4, true), set: (i, c, v) => data.setFloat32(start + i * stride + c * 4, v, true) };
}

/** The rest pose's world box, { min: [x,y,z], max: [x,y,z] }, from the GLB's own points and node transforms. */
export function worldBox(glb) {
  const min = [Infinity, Infinity, Infinity], max = [-Infinity, -Infinity, -Infinity];
  for (const [index, { world }] of positionLists(glb.json)) {
    const points = view(glb.json, glb.bin, index);
    for (let i = 0; i < points.count; i++) {
      const p = apply(world, points.get(i, 0), points.get(i, 1), points.get(i, 2));
      for (let c = 0; c < 3; c++) { if (p[c] < min[c]) { min[c] = p[c]; } if (p[c] > max[c]) max[c] = p[c]; }
    }
  }
  return { min, max };
}

/** One view's band ratios: art width over model width, eased by gain, averaged over smooth bands each side, capped. */
function ratios(measured, gain, smooth) {
  const raw = measured.model.widths.map((m, b) => {
    const a = measured.art.widths[b];
    // a band with almost nothing in it (a hat tip, between the feet) says nothing reliable: leave it
    if (m < 0.004 || a < 0.004) return 1;
    return 1 + gain * (a / m - 1);
  });
  return raw.map((_, b) => {
    let sum = 0, n = 0;
    for (let k = Math.max(0, b - smooth); k <= Math.min(raw.length - 1, b + smooth); k++) { sum += raw[k]; n++; }
    return Math.min(FIT_LIMIT.max, Math.max(FIT_LIMIT.min, sum / n));
  });
}

/** One view's band shifts toward the art's band centres, as a share of the height, eased, smoothed and capped. */
function shifts(measured, gain, smooth) {
  const raw = measured.model.centres.map((m, b) => (measured.model.widths[b] < 0.004 || measured.art.widths[b] < 0.004) ? 0 : gain * (measured.art.centres[b] - m));
  return raw.map((_, b) => {
    let sum = 0, n = 0;
    for (let k = Math.max(0, b - smooth); k <= Math.min(raw.length - 1, b + smooth); k++) { sum += raw[k]; n++; }
    return Math.min(SHIFT_LIMIT, Math.max(-SHIFT_LIMIT, sum / n));
  });
}

/**
 * A per-height lookup between band centres (top band first), so neighbouring points never tear apart at a band edge.
 */
function lookup(values, top, height) {
  const bands = values.length;
  return (y) => {
    const t = Math.min(bands - 1, Math.max(0, (top - y) / height * bands - 0.5));
    const lo = Math.floor(t), hi = Math.min(bands - 1, lo + 1), f = t - lo;
    return values[lo] * (1 - f) + values[hi] * f;
  };
}

/**
 * Scales each height band of the model toward the art. measure: the measure page's answer (views.front for x,
 * views.side for z; a missing view leaves that axis alone). settings: { gain 0..1, smooth 0..8 }. Returns a new
 * { json, bin, ratios }; throws when the rest pose's world box and the drawing's disagree by over 1% of the height.
 */
export function fitOutline(glb, measure, settings = {}) {
  const gain = Math.min(1, Math.max(0.1, Number(settings.gain ?? 0.7)));
  const smooth = Math.min(8, Math.max(0, Math.round(Number(settings.smooth ?? 2))));
  const json = JSON.parse(JSON.stringify(glb.json));
  const bin = glb.bin.slice();
  const box = worldBox({ json, bin });
  const height = box.max[1] - box.min[1];
  const seen = measure.world;
  // the drawing's box and ours must agree (1% of the height): a rig posed away from its bind pose would otherwise be
  // measured in one shape and moved in another
  for (let c = 0; c < 3; c++) if (Math.abs(seen.min[c] - box.min[c]) > height * 0.01 || Math.abs(seen.max[c] - box.max[c]) > height * 0.01) throw new Error('the rendered rest pose is not the file\'s bind pose (world boxes differ by over 1% of the height): fit refused');
  const front = measure.views.front ? ratios(measure.views.front, gain, smooth) : null;
  const side = measure.views.side ? ratios(measure.views.side, gain, smooth) : null;
  const centreX = measure.views.front ? lookup(measure.views.front.model.centres.map((c) => (box.min[0] + box.max[0]) / 2 + c * height), box.max[1], height) : () => 0;
  // the side camera sits on +X looking back along -X, so the picture's right hand is the model's -Z
  const centreZ = measure.views.side ? lookup(measure.views.side.model.centres.map((c) => (box.min[2] + box.max[2]) / 2 - c * height), box.max[1], height) : () => 0;
  // band centres move toward the art's as well as widths: a gown or tail that sits further forward in the art than
  // in the model cannot be fixed by width alone (found by the self-test: side stalled at 0.83 without it)
  const moveX = measure.views.front ? lookup(shifts(measure.views.front, gain, smooth).map((d) => d * height), box.max[1], height) : () => 0;
  const moveZ = measure.views.side ? lookup(shifts(measure.views.side, gain, smooth).map((d) => -d * height), box.max[1], height) : () => 0;
  const scaleX = front ? lookup(front, box.max[1], height) : () => 1;
  const scaleZ = side ? lookup(side, box.max[1], height) : () => 1;
  for (const [index, { world }] of positionLists(json)) {
    const back = invert(world);
    const points = view(json, bin, index);
    const min = [Infinity, Infinity, Infinity], max = [-Infinity, -Infinity, -Infinity];
    for (let i = 0; i < points.count; i++) {
      const p = apply(world, points.get(i, 0), points.get(i, 1), points.get(i, 2));
      const y = p[1];
      const cx = centreX(y), cz = centreZ(y);
      const local = apply(back, cx + (p[0] - cx) * scaleX(y) + moveX(y), y, cz + (p[2] - cz) * scaleZ(y) + moveZ(y));
      for (let c = 0; c < 3; c++) { points.set(i, c, local[c]); if (local[c] < min[c]) { min[c] = local[c]; } if (local[c] > max[c]) max[c] = local[c]; }
    }
    // glTF requires POSITION min/max to be the true bounds; loaders use them for culling
    points.accessor.min = min; points.accessor.max = max;
  }
  return { json, bin, ratios: { front, side } };
}
