// app/web/test/ground.test.mjs - the background clearer, app/shell/ground.js, on pictures made here: a figure on flat
// green is cut out with its closed-in gaps, a picture already cut out or on a busy background is left alone, and the
// green tint is taken off the figure's edge.
// Flow: load() runs ground.js in a sandbox and returns its cut(); each test draws a picture as RGBA pixels and cuts it.
// Works with: app/shell/ground.js, web.test.mjs (imports this).
import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

// The script under test.
const SCRIPT = fs.readFileSync(new URL('../../shell/ground.js', import.meta.url), 'utf8');
// The picture's size in pixels, and the flat ground's colour.
const SIZE = 200;
const GREEN = [0, 177, 64];
// The figure's colour.
const SKIN = [214, 160, 130];

// Returns ground.js's cut(), run as a browser runs it.
function load() {
  const window = {};
  vm.runInNewContext(SCRIPT, { window, Math, Uint8Array, Float32Array, Promise, Blob: globalThis.Blob });
  return window.A3DGround.cut;
}

// Returns RGBA pixels of a SIZE square: the ground, a ring-shaped figure (its hole closed in), and a body below it.
function picture(ground = GREEN) {
  const px = new Uint8ClampedArray(SIZE * SIZE * 4);
  for (let y = 0; y < SIZE; y++)
    for (let x = 0; x < SIZE; x++) {
      const r = Math.hypot(x - 100, y - 70);
      const inFigure = (r < 45 && r > 20) || (x > 70 && x < 130 && y > 110 && y < 190);
      px.set([...(inFigure ? SKIN : ground), 255], (y * SIZE + x) * 4);
    }
  return px;
}

const alphaAt = (px, x, y) => px[(y * SIZE + x) * 4 + 3];

test('a figure on flat green comes out cut, its closed-in gap with it', () => {
  const cut = load();
  const px = picture();
  const r = cut(px, SIZE, SIZE);
  assert.equal(r.cleared, true);
  assert.equal(alphaAt(px, 2, 2), 0, 'the ground is clear');
  assert.equal(alphaAt(px, 100, 70), 0, 'the gap inside the ring is clear');
  assert.equal(alphaAt(px, 100, 150), 255, 'the body stays solid');
  assert.equal(alphaAt(px, 100, 35), 255, 'the ring stays solid');
});

test('the green tint is taken off the edge', () => {
  const cut = load();
  const px = picture();
  // an edge pixel part figure, part green
  const i = (150 * SIZE + 70) * 4;
  px.set([130, 175, 110, 255], i);
  cut(px, SIZE, SIZE);
  assert.ok(px[i + 1] <= Math.max(px[i], px[i + 2]), 'green no higher than red or blue');
  assert.ok(px[i + 3] > 0 && px[i + 3] < 255, 'the edge is soft');
});

test('a picture already cut out is left as it came', () => {
  const cut = load();
  const px = picture();
  for (let p = 0; p < SIZE * 10; p++) px[p * 4 + 3] = 0;
  const before = Buffer.from(px);
  const r = cut(px, SIZE, SIZE);
  assert.equal(r.cleared, false);
  assert.deepEqual(Buffer.from(px), before);
});

test('a head and shoulders close-up, its shirt filling the bottom edge, is cut', () => {
  const px = picture();
  for (let y = 150; y < SIZE; y++) for (let x = 0; x < SIZE; x++) px.set([40, 60, 140, 255], (y * SIZE + x) * 4);
  const r = load()(px, SIZE, SIZE);
  assert.equal(r.cleared, true, r.why);
  assert.equal(alphaAt(px, 5, 5), 0, 'the green above the shoulders is cleared');
  assert.equal(alphaAt(px, 100, 190), 255, 'the shirt along the bottom stays');
});

test('a busy background is left as it came', () => {
  const cut = load();
  const px = picture();
  for (let p = 0; p < SIZE * SIZE; p++) if (p % 3 === 0) px.set([255, 255, 255, 255], p * 4);
  const before = Buffer.from(px);
  const r = cut(px, SIZE, SIZE);
  assert.equal(r.cleared, false);
  assert.deepEqual(Buffer.from(px), before);
});

test('a picture of one colour only is not taken for a figure', () => {
  const cut = load();
  const px = new Uint8ClampedArray(SIZE * SIZE * 4).fill(200);
  const r = cut(px, SIZE, SIZE);
  assert.equal(r.cleared, false);
  assert.ok(px.every((v) => v === 200));
});
