// harness/amazing3d/damage-building.mjs - GENERATED: a building's damage file, made from a plan.
// Never edit by hand: a new kit release brings a new copy (harness/amazing3d/STUDIO-GUIDE.md).
// damage-building.mjs - the damage file of a building, or any still model with no skeleton: from a
// short plan that names its parts by the boxes they stand in.
//
// Why: a machine's parts are its bones, so a first damage file drafts itself (damage-bake.mjs find). A
// building has no bones: a person says where its roof, chimney and door are, and everything a computer can work out
// from the shapes (each part's weight, middle and collision shape, the walls left standing, what each mesh is made of,
// the pieces that would hang in the air) is worked out here, the same way for every building.
//
// What is in it:
//   pieces <model.glb> [smallest]   every connected piece at least that long: its mesh and box, for a plan
//   make <plan.json> [...]          the damage file of each plan, its falls worked out, written beside the model
//   readPieces, specOf              the same, for another tool (the maker's own check)
// A plan: { model, piece, name, size, hp of the walls in `body`, bodyName, splinters, parts, loose }. A part has its
// id, name, kind and hp, `take` ([{ lo, hi, only, not }], the two last being patterns for the mesh's name), and may
// carry `on`, `blows`, `open` and `shape: "box"`, as STUDIO-GUIDE.md section 11 has them. `loose` are single
// small pieces ({ lo, hi, only, at }) that snap off the walls.
//
// Edges: reads the model's Original, PC and Phone files and writes only the damage file. It stops, and writes nothing,
// when a part takes no shapes or the file would have a fault.
// Flow: pieces, write the plan, make, then look at every stage in the studio's Damage box.
// Works with: damage-bake.mjs, studio/damage-look.js, the project's own plans, STUDIO-GUIDE.md
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import * as THREE from './engine/amazing3d.min.js';
import { checkDamage } from './studio/damage.js';
import { islandsOf, placeGeometry } from './studio/damage-look.js';
import { buildGltf, unpackGlb } from './studio/amazing3d.js';
import { asText, bakeAll, engine } from './damage-bake.mjs';

// What a mesh is made of, by the words in its material's name and then its own; the first that fits wins.
const STUFFS = [
  [/fire|flame|fcand|(?:core$)|(?:^beam$)/i, 'flame'],
  [/stone|slate|brick|plaster|rock|cobble|flags|sand|obsidian|bone|ivory|^ring$|^blocks$|^drum$|parch(?!ment)/i, 'stone'],
  [/flower|grass|leaf|bloom|^part_f(blue|pink|white|yellow|l\d)|^part_p(blue|yellow)|vine|wheat|husk|^cob$|kernpaint|^leaf$|corn|shroom|stem|pumpkin|moss|sfl\d|bark$/i, 'plant'],
  [/cloth|^flag$|^hat$|scarf|purple|leather|hide|burlap|rope|sail/i, 'cloth'],
  [/iron|bronze|^heart$|gold$|metal|chain|copper|rust|lampiron/i, 'metal'],
  [/crystal|glow|^warm$|goo|lamp|window|eyeglow|green|water/i, 'glow'],
  [/wood|timber|pole|stake|woodlite|thatch|straw|sheaf/i, 'wood'],
];
// A mesh that is live fire in the game, whatever its material says.
const LIVE_FIRE = /fire|flame|green/i;
// A part's weight, in kilograms a cubic metre of its box, and the least any part weighs.
const WEIGHT = 50, LIGHTEST = 5;
// The weight of the walls, in kilograms: they never move.
const WALLS_WEIGHT = 5000;
// How near two pieces stand and count as touching, and how low a piece starts and counts as on the ground, for the
// size.
const TOUCHING = 0.065, ON_GROUND = 0.08;
// The walls' grid: a cell's width for the building's size, and the shortest wall piece that is worth a box.
const CELL = 0.16, WORTH_A_WALL = 0.2;
// How much of its own size a part's collision shape keeps, so it does not start inside its neighbour.
const HULL_KEEPS = 0.95, BOX_KEEPS = 0.94;
// A part thinner than this for the building's size falls as a plain box.
const THIN = 0.015;
// How far round its middle a small piece is looked for on each version of the model, in metres.
const NEAR = 0.04;
// The 26 ways out from a middle: a part's hull is its farthest point along each.
const WAYS = [-1, 0, 1].flatMap((a) => [-1, 0, 1].flatMap((b) => [-1, 0, 1].map((c) => [a, b, c]))).filter((d) => d.some(Boolean));

/** A number to three places. */
const r3 = (v) => Math.round(v * 1000) / 1000;
/** A number to two places. */
const r2 = (v) => Math.round(v * 100) / 100;
/** A mesh name as every loader spells it. */
const plain = (name) => String(name || '').replace(/[.\s]/g, '');
/** One value for each of x, y and z. */
const xyz = (make) => [0, 1, 2].map((c) => make(c));
/** Whether a piece's middle lies in a box. */
const within = (box, piece) => piece.mid.every((v, c) => v >= box.lo[c] && v <= box.hi[c]);
/** Whether a damage file's box, which names its mesh, picks a piece. */
const picks = (take, piece) => plain(take.mesh) === plain(piece.mesh) && within(take, piece);
/** The gap between two pieces' boxes, in metres. */
const gapOf = (a, b) => Math.hypot(...xyz((c) => Math.max(0, a.lo[c] - b.hi[c], b.lo[c] - a.hi[c])));

/** The name a damage file calls a mesh by: its `part_` group's, or the node's that holds it. */
function meshName(mesh, model) {
  let up = mesh;
  while (up && !/^part_/.test(up.name)) up = up.parent;
  if (up) return up.name;
  const over = mesh.parent;
  return over && over !== model && over.name && !/scene/i.test(over.name) ? over.name : mesh.name;
}

/** Every connected piece of a GLB, in the model's metres: [{ mesh, material, lo, hi, mid, tri }]. */
export function readPieces(file) {
  const { json, bins } = unpackGlb(new Uint8Array(fs.readFileSync(file))), model = buildGltf(THREE, json, bins, {}), out = [];
  model.updateMatrixWorld(true);
  model.traverse((o) => {
    if (!o.isMesh) return;
    const { attributes: { position }, index } = placeGeometry(THREE, o.geometry, o.matrixWorld), { of, list } = islandsOf(position, index);
    const tri = list.map(() => []), corners = index ? index.count : position.count;
    for (let i = 0; i < corners; i += 1) { const v = index ? index.getX(i) : i; tri[of[v]].push(position.getX(v), position.getY(v), position.getZ(v)); }
    const mesh = meshName(o, model), material = [].concat(o.material)[0].name;
    list.forEach(({ lo, hi }, i) => out.push({ mesh, material, lo, hi, mid: xyz((c) => (lo[c] + hi[c]) / 2), tri: tri[i] }));
  });
  return out;
}

/** The plan's boxes for one part as the damage file's: one for each mesh with a piece in them, on any version. */
function takesOf(part, versions) {
  const take = [];
  for (const box of part.take) {
    const only = box.only && new RegExp(box.only), not = box.not && new RegExp(box.not);
    const meshes = new Set(versions.flat().filter((x) => within(box, x) && !(only && !only.test(x.mesh)) && !(not && not.test(x.mesh))).map((x) => x.mesh));
    for (const mesh of [...meshes].sort((a, b) => (a < b ? -1 : Number(a > b)))) take.push({ mesh, lo: box.lo.map(r3), hi: box.hi.map(r3) });
  }
  if (!take.length) throw new Error(part.id + ' takes no shapes: nothing stands in its boxes');
  return take;
}

/** Give every piece its part's number, or -1 for the walls: the last part that picks it wins, as in the look. */
function shareOut(versions, takes) {
  for (const x of versions.flat()) x.own = takes.findLastIndex((take) => take.some((t) => picks(t, x)));
}

/** The walls' pieces that touch the ground, or each other all the way down to it. */
function standing(pieces, size) {
  const walls = pieces.filter((x) => x.own < 0), up = new Set(walls.filter((x) => x.lo[1] < ON_GROUND * size));
  for (let edge = [...up]; edge.length;) {
    const next = walls.filter((x) => !up.has(x) && edge.some((y) => gapOf(x, y) < TOUCHING * size));
    next.forEach((x) => up.add(x)); edge = next;
  }
  return up;
}

/** Give what would hang in the air once every part is off to the part nearest to it. */
function takeHanging(versions, takes, size) {
  const lots = new Map();
  for (const pieces of versions) {
    const up = standing(pieces, size), off = pieces.filter((x) => x.own >= 0);
    for (const x of pieces.filter((p) => p.own < 0 && !up.has(p))) {
      const near = off.reduce((best, y) => { const gap = gapOf(x, y); return gap < best.gap ? { gap, own: y.own } : best; }, { gap: Infinity, own: 0 });
      const key = near.own + '|' + x.mesh;
      lots.set(key, (lots.get(key) || []).concat(x));
    }
  }
  for (const [key, lot] of lots) {
    const own = Number(key.split('|')[0]), { mesh } = lot[0], held = new Set(lot);
    const box = { mesh, lo: xyz((c) => r3(Math.min(...lot.map((x) => x.mid[c])) - 0.02)), hi: xyz((c) => r3(Math.max(...lot.map((x) => x.mid[c])) + 0.02)) };
    // one box for them all, unless it would also take a piece that belongs elsewhere
    if (!versions.flat().some((x) => !held.has(x) && x.own !== own && picks(box, x))) { takes[own].push(box); continue; }
    for (const x of lot) if (!takes[own].some((t) => picks(t, x))) takes[own].push({ mesh, lo: x.mid.map((v) => r3(v - 0.015)), hi: x.mid.map((v) => r3(v + 0.015)) });
  }
}

/** A part's collision shape: the hull of its farthest points, or a box when it is thin or the plan asks for one. */
function shapeOf(pieces, mid, h, size, asBox) {
  const best = WAYS.map(() => ({ far: -Infinity, at: null }));
  if (!asBox && Math.min(...h) > THIN * size) for (const { tri } of pieces) for (let k = 0; k < tri.length; k += 3) WAYS.forEach((w, j) => {
    const far = w[0] * tri[k] + w[1] * tri[k + 1] + w[2] * tri[k + 2];
    if (far > best[j].far) best[j] = { far, at: [tri[k], tri[k + 1], tri[k + 2]] };
  });
  const points = [...new Set(best.filter((b) => b.at).map((b) => b.at.map((v, c) => r2((v - mid[c]) * HULL_KEEPS)).join()))].map((t) => t.split(',').map(Number));
  return points.length >= 6 ? { type: 'hull', points } : { type: 'box', h };
}

/** One part of the damage file, measured on the Original. */
function partOf(plan, take, pieces, size) {
  if (!pieces.length) throw new Error(plan.id + ' has no shapes of its own: a later part takes them all');
  const lo = xyz((c) => Math.min(...pieces.map((x) => x.lo[c]))), hi = xyz((c) => Math.max(...pieces.map((x) => x.hi[c])));
  const mid = xyz((c) => r3((lo[c] + hi[c]) / 2)), h = xyz((c) => r3(Math.max(0.03, (hi[c] - lo[c]) / 2 * BOX_KEEPS)));
  const { id, name, kind, on, hp, blows, open } = plan;
  return { id, name, kind, ...(on ? { on } : {}), hp, mass: r2(Math.max(LIGHTEST, h[0] * h[1] * h[2] * 8 * WEIGHT)), pivot: mid,
    shape: shapeOf(pieces, mid, h, size, plan.shape === 'box'), ...(blows ? { blows } : {}), ...(open ? { open } : {}), take };
}

/** Call `at` for points all over a piece's triangles, no farther apart than `step`. */
function eachPoint(tri, step, at) {
  for (let k = 0; k < tri.length; k += 9) {
    const [a, b, c] = xyz((i) => tri.slice(k + i * 3, k + i * 3 + 3)), long = (p, q) => Math.hypot(...p.map((v, i) => v - q[i]));
    const n = Math.max(1, Math.ceil(Math.max(long(a, b), long(a, c), long(b, c)) / step));
    for (let i = 0; i <= n; i += 1) for (let j = 0; j <= n - i; j += 1) at(a.map((v, q) => v + (b[q] - v) * i / n + (c[q] - v) * j / n));
  }
}

/** The grid cells the walls fill, less the ones a part fills: Map of "x,y,z" to { c, lo, hi }. */
function wallCells(pieces, size) {
  const cell = CELL * size, walls = new Map(), parts = new Set();
  for (const x of pieces) {
    if (x.own < 0 && Math.max(...x.hi.map((v, c) => v - x.lo[c])) < size * WORTH_A_WALL) continue;
    eachPoint(x.tri, cell / 2, (p) => {
      const c = p.map((v) => Math.floor(v / cell)), key = c.join();
      if (x.own >= 0) { parts.add(key); return; }
      const w = walls.get(key);
      if (!w) walls.set(key, { c, lo: p[1], hi: p[1] }); else { w.lo = Math.min(w.lo, p[1]); w.hi = Math.max(w.hi, p[1]); }
    });
  }
  for (const key of parts) if (walls.has(key) && walls.get(key).c[1] > 0) walls.delete(key);
  return walls;
}

/** The still walls as few boxes as their grid allows: each cell grown along x, then z, then up. */
function wallBoxes(pieces, size) {
  const cell = CELL * size, walls = wallCells(pieces, size), used = new Set(), boxes = [];
  const free = (c) => { const key = c.join(); return walls.has(key) && !used.has(key); };
  for (const w of [...walls.values()].sort((a, b) => a.c[1] - b.c[1] || a.c[2] - b.c[2] || a.c[0] - b.c[0])) {
    if (!free(w.c)) continue;
    const [x, y, z] = w.c, level = (c) => free(c) && Math.abs(walls.get(c.join()).hi - w.hi) < cell / 4;
    let nx = 1, ny = 1, nz = 1;
    const row = (atY, atZ, fits) => { for (let i = 0; i < nx; i += 1) { if (!fits([x + i, atY, atZ])) return false; } return true; };
    const layer = (atY) => { for (let j = 0; j < nz; j += 1) { if (!row(atY, z + j, free)) return false; } return true; };
    while (level([x + nx, y, z])) nx += 1;
    while (row(y, z + nz, level)) nz += 1;
    if (y > 0) while (layer(y + ny)) ny += 1;
    let lo = Infinity, hi = -Infinity;
    for (let i = 0; i < nx; i += 1) for (let j = 0; j < nz; j += 1) for (let k = 0; k < ny; k += 1) {
      const key = [x + i, y + k, z + j].join(), at = walls.get(key);
      used.add(key); lo = Math.min(lo, at.lo); hi = Math.max(hi, at.hi);
    }
    if (y === 0) lo = Math.min(lo, 0);
    hi = Math.max(hi, lo + 0.05);
    boxes.push({ c: [r2((x + nx / 2) * cell), r2((lo + hi) / 2), r2((z + nz / 2) * cell)], h: [r2(nx * cell / 2), r2(Math.max(0.02, (hi - lo) / 2)), r2(nz * cell / 2)] });
  }
  return boxes;
}

/** The small pieces that snap off the walls: single ones every version of the model has in the same place. */
function looseOf(plans, versions) {
  return plans.flatMap(({ lo, hi, only, at, step = 1 }) => {
    const re = new RegExp(only), alone = (x) => versions.every((v) => v.filter((y) => y.mesh === x.mesh && y.mid.every((m, c) => Math.abs(m - x.mid[c]) < NEAR)).length === 1);
    const found = versions[0].filter((x) => x.own < 0 && within({ lo, hi }, x) && re.test(x.mesh)).filter(alone);
    if (found.length <= (at.length - 1) * step) throw new Error('only ' + found.length + ' loose pieces of ' + only + ' for ' + at.length);
    return at.map((health, i) => { const x = found[i * step]; return { mesh: x.mesh, lo: x.mid.map((v) => r3(v - NEAR)), hi: x.mid.map((v) => r3(v + NEAR)), at: health }; });
  });
}

/** What each mesh is made of, where the look could not tell; wood goes without saying. */
function stuffOf(versions) {
  const stuff = {};
  for (const x of versions.flat()) {
    if (stuff[x.mesh]) continue;
    const say = (LIVE_FIRE.test(x.mesh) && STUFFS[0]) || STUFFS.find(([re]) => re.test(x.material)) || STUFFS.find(([re]) => re.test(x.mesh));
    if (say && say[1] !== 'wood') stuff[x.mesh] = say[1];
  }
  return Object.fromEntries(Object.entries(stuff).sort((a, b) => (a < b ? -1 : Number(a > b))));
}

/** The damage file a plan makes, without its falls. `model` is the Original's path. */
export function specOf(plan, model) {
  const versions = ['.glb', '.pc.glb', '.phone.glb'].map((end) => readPieces(model.replace(/\.glb$/, end))), [whole] = versions, { size } = plan;
  const takes = plan.parts.map((p) => takesOf(p, versions));
  shareOut(versions, takes); takeHanging(versions, takes, size); shareOut(versions, takes);
  const parts = plan.parts.map((p, i) => partOf(p, takes[i], whole.filter((x) => x.own === i), size));
  const third = r3(whole.reduce((top, x) => Math.max(top, x.hi[1]), 0) / 3), loose = looseOf(plan.loose || [], versions);
  const body = { id: 'body', name: plan.bodyName || 'Walls', kind: 'body', hp: plan.body, mass: WALLS_WEIGHT, pivot: [0, third, 0], ...(loose.length ? { loose } : {}) };
  const all = [body, ...parts];
  return { format: 'amazing3d-damage-1', piece: plan.piece, name: plan.name, stands: true, size, hp: all.reduce((sum, p) => sum + p.hp, 0), splinters: plan.splinters || 'wood',
    stuff: stuffOf(versions), hull: { com: [0, third, 0], boxes: wallBoxes(whole, size) }, parts: all, systems: [] };
}

/** Run the command line's pieces or make. */
async function main([command, ...files]) {
  if (!['pieces', 'make'].includes(command) || !files.length) throw new Error('use: node harness/amazing3d/damage-building.mjs pieces <model.glb> [smallest] | make <plan.json> [...]');
  if (command === 'pieces') {
    for (const x of readPieces(files[0])) if (Math.max(...xyz((c) => x.hi[c] - x.lo[c])) >= Number(files[1] || 0)) console.log(x.mesh.padEnd(24), x.lo.map(r2).join(' '), '..', x.hi.map(r2).join(' '));
    return;
  }
  const RAPIER = await engine();
  for (const file of files) {
    const plan = JSON.parse(fs.readFileSync(file, 'utf8')), spec = specOf(plan, plan.model), bad = checkDamage({ ...spec, falls: {} });
    if (bad.length) throw new Error(plan.name + ': ' + bad.join('\n'));
    spec.falls = bakeAll(RAPIER, spec);
    const to = plan.model.replace(/\.glb$/, '-damage.json');
    fs.writeFileSync(to, asText(spec));
    console.log(path.basename(to) + ': ' + spec.parts.length + ' parts, ' + spec.hull.boxes.length + ' wall boxes, ' + Math.round(fs.statSync(to).size / 1024) + ' KB');
  }
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) main(process.argv.slice(2)).catch((err) => { console.error(err.message); process.exitCode = 1; });
