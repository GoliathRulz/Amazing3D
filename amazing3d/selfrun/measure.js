// harness/amazing3d/selfrun/measure.js - GENERATED: the measure page's script: renders a model's outline from each view
// of the art and scores the overlap.
// Never edit by hand: a new kit release brings a new copy (harness/amazing3d/SELF-RUN.md).
// selfrun/measure.js - AMAZING3D'S OWN EYES: renders a model's outline from the art's views in the
// browser with studio/amazing3d.js (no Blender, no AI) and measures it against the painted views, the way the kit's
// compare.py
// does in Blender (outline overlap, intersection over union, 1.0 a perfect match).
//
// Why: the loop needs one honest measure of how near a model is to its art. This page is that comparison;
// selfrun.mjs drives it.
//
// What is in it: window.selfrunMeasure({ model, art, size }) loads one GLB by URL, renders each view's outline
// (front: camera on +Z looking at the face; side: +X, the model's left, as kit compare.py turn 90; back: -Z) on an
// orthographic camera, then lays both outlines on one grid: the same height, the feet on the same row, centred on
// their box. It gives back, for each view: iou, the outline's width in each of BANDS height bands for the model and
// the art, each band's centre, the model's world box, and an overlay picture (data URL) for the evidence folder.
//
// Its edges: reads only the URLs it is given (the driver serves them from 127.0.0.1); writes nothing; runs no fetched
// code (a GLB is data to the loader). It trusts nothing in the art but its pixels.
// Rules: SELF-RUN.md; held by check:amazing3d-jobs (tools/verify-amazing3d-selfrun.mjs).
// Flow: the driver opens this page; selfrunMeasure() loads the model and the art and returns the scores and overlays.
// Works with: selfrun.mjs, which serves the page and reads the answer.
import * as THREE from '/engine/amazing3d.min.js';

// 48 bands: fine enough to tell a neck from shoulders on a 2 m figure (about 4 cm each), coarse enough that a
// painting's brush edge does not swing one band on its own
export const BANDS = 48;
const TURNS = { front: [0, 0, 1], side: [1, 0, 0], back: [0, 0, -1] };

// Renders the model once and marks every pixel it covers.
function maskFromRender(renderer, scene, camera, size) {
  renderer.render(scene, camera);
  const canvas = document.createElement('canvas');
  canvas.width = size; canvas.height = size;
  const ctx = canvas.getContext('2d', { willReadFrequently: true });
  ctx.drawImage(renderer.domElement, 0, 0, size, size);
  const data = ctx.getImageData(0, 0, size, size).data;
  const mask = new Uint8Array(size * size);
  // the model is drawn pure white on black; anything over a quarter grey is the model (edge smoothing included)
  for (let i = 0; i < mask.length; i++) mask[i] = data[i * 4] > 64 ? 1 : 0;
  return { mask, width: size, height: size };
}

// Marks every painted pixel of an art picture.
async function maskFromArt(url) {
  const img = new Image();
  img.src = url;
  await img.decode();
  const canvas = document.createElement('canvas');
  canvas.width = img.naturalWidth; canvas.height = img.naturalHeight;
  const ctx = canvas.getContext('2d', { willReadFrequently: true });
  ctx.drawImage(img, 0, 0);
  const { data, width, height } = ctx.getImageData(0, 0, canvas.width, canvas.height);
  const mask = new Uint8Array(width * height);
  let seeThrough = 0;
  for (let i = 0; i < mask.length; i++) if (data[i * 4 + 3] < 250) seeThrough++;
  if (seeThrough > mask.length * 0.05) {
    // a cut-out painting (kit cutout.py): the figure is what is not see-through
    for (let i = 0; i < mask.length; i++) mask[i] = data[i * 4 + 3] >= 128 ? 1 : 0;
  } else {
    // a painting on a plain ground: the ground is the corners' colour; 48 of 255 per channel apart is the figure
    const corner = [0, width - 1, (height - 1) * width, height * width - 1].map((p) => [data[p * 4], data[p * 4 + 1], data[p * 4 + 2]]);
    const ground = [0, 1, 2].map((c) => corner.reduce((s, k) => s + k[c], 0) / 4);
    for (let i = 0; i < mask.length; i++) {
      const d = Math.max(Math.abs(data[i * 4] - ground[0]), Math.abs(data[i * 4 + 1] - ground[1]), Math.abs(data[i * 4 + 2] - ground[2]));
      mask[i] = d > 48 ? 1 : 0;
    }
  }
  return { mask, width, height };
}

// The smallest box that holds a mask.
function box(m) {
  let x0 = m.width, y0 = m.height, x1 = -1, y1 = -1;
  for (let y = 0; y < m.height; y++) for (let x = 0; x < m.width; x++) if (m.mask[y * m.width + x]) {
    if (x < x0) { x0 = x; } if (x > x1) { x1 = x; } if (y < y0) { y0 = y; } if (y > y1) y1 = y;
  }
  if (x1 < 0) throw new Error('nothing to measure: the outline is empty');
  return { x0, y0, x1, y1 };
}

/** Lays a mask on a grid GRID tall: its box's height fills the grid, feet on the bottom row, its box centred. */
function normalise(m, grid) {
  const b = box(m);
  const scale = grid / (b.y1 - b.y0 + 1);
  const width = grid * 2; // twice as wide as tall: room for spread arms, wings and tails
  const out = new Uint8Array(width * grid);
  const cx = (b.x0 + b.x1 + 1) / 2;
  for (let gy = 0; gy < grid; gy++) for (let gx = 0; gx < width; gx++) {
    const sx = Math.floor(cx + (gx - width / 2 + 0.5) / scale);
    const sy = Math.floor(b.y0 + (gy + 0.5) / scale);
    if (sx >= 0 && sx < m.width && sy >= 0 && sy < m.height) out[gy * width + gx] = m.mask[sy * m.width + sx];
  }
  return { mask: out, width, height: grid };
}

/** Each band's outline width and centre, both as a share of the figure's height (top band first). */
function bands(n) {
  const rows = n.height / BANDS, widths = [], centres = [];
  for (let b = 0; b < BANDS; b++) {
    let sum = 0, mid = 0, count = 0;
    for (let y = Math.floor(b * rows); y < Math.floor((b + 1) * rows); y++) {
      let x0 = -1, x1 = -1;
      for (let x = 0; x < n.width; x++) if (n.mask[y * n.width + x]) { if (x0 < 0) { x0 = x; } x1 = x; }
      if (x0 >= 0) { sum += x1 - x0 + 1; mid += (x0 + x1 + 1) / 2 - n.width / 2; count++; }
    }
    widths.push(count ? sum / count / n.height : 0);
    centres.push(count ? mid / count / n.height : 0);
  }
  return { widths, centres };
}

// Draws the model's outline over the art's as a picture.
function overlay(model, art) {
  const canvas = document.createElement('canvas');
  canvas.width = model.width; canvas.height = model.height;
  const ctx = canvas.getContext('2d');
  const img = ctx.createImageData(model.width, model.height);
  for (let i = 0; i < model.mask.length; i++) {
    // art only: blue; model only: red; both: white. The eye sees where the model must grow or shrink.
    const a = art.mask[i], m = model.mask[i];
    img.data.set(a && m ? [235, 235, 235, 255] : a ? [60, 120, 255, 255] : m ? [255, 70, 60, 255] : [20, 20, 28, 255], i * 4);
  }
  ctx.putImageData(img, 0, 0);
  return canvas.toDataURL('image/png');
}

/** Measures one model against its art. args: { model: url, art: { front?, side?, back?: url }, size?: px }. */
window.selfrunMeasure = async function selfrunMeasure(args) {
  const size = Math.min(1024, Math.max(128, Number(args.size) || 512));
  const grid = 256;
  const renderer = new THREE.WebGLRenderer({ antialias: false, preserveDrawingBuffer: true });
  renderer.setPixelRatio(1);
  renderer.setSize(size, size, false);
  renderer.setClearColor(0x000000, 1);
  try {
    const gltf = await new THREE.GLTFLoader().loadAsync(args.model);
    const scene = new THREE.Scene();
    scene.add(gltf.scene);
    // outlines only: every surface white and unlit, both faces, so a thin cloth card still shows
    scene.overrideMaterial = new THREE.MeshBasicMaterial({ color: 0xffffff, side: THREE.DoubleSide });
    scene.updateMatrixWorld(true);
    const world = new THREE.Box3().setFromObject(gltf.scene, true);
    if (world.isEmpty()) throw new Error('the model has no visible geometry');
    const centre = world.getCenter(new THREE.Vector3());
    const span = world.getSize(new THREE.Vector3());
    const half = Math.max(span.x, span.y, span.z) * 0.55;
    const camera = new THREE.OrthographicCamera(-half, half, half, -half, 0.01, half * 20);
    const views = {};
    for (const [view, url] of Object.entries(args.art || {})) {
      if (!TURNS[view] || !url) continue;
      const dir = new THREE.Vector3(...TURNS[view]);
      camera.position.copy(centre).addScaledVector(dir, half * 8);
      camera.up.set(0, 1, 0);
      camera.lookAt(centre);
      camera.updateProjectionMatrix();
      const model = normalise(maskFromRender(renderer, scene, camera, size), grid);
      const art = normalise(await maskFromArt(url), grid);
      let both = 0, either = 0;
      for (let i = 0; i < model.mask.length; i++) { both += model.mask[i] & art.mask[i]; either += model.mask[i] | art.mask[i]; }
      views[view] = { iou: either ? both / either : 0, model: bands(model), art: bands(art), overlay: overlay(model, art) };
    }
    return { views, world: { min: world.min.toArray(), max: world.max.toArray() }, bands: BANDS };
  } finally {
    renderer.dispose();
    renderer.forceContextLoss();
  }
};
/** One view's outline as a cut-out picture (white figure, see-through ground), PNG data URL: a model as art for
 *  another model (a PC or Phone version against its Original, and the self-test's targets). */
window.selfrunOutline = async function selfrunOutline({ model, view, size }) {
  size = Math.min(1024, Math.max(128, Number(size) || 512));
  const renderer = new THREE.WebGLRenderer({ antialias: false, preserveDrawingBuffer: true });
  renderer.setPixelRatio(1);
  renderer.setSize(size, size, false);
  renderer.setClearColor(0x000000, 1);
  try {
    const gltf = await new THREE.GLTFLoader().loadAsync(model);
    const scene = new THREE.Scene();
    scene.add(gltf.scene);
    scene.overrideMaterial = new THREE.MeshBasicMaterial({ color: 0xffffff, side: THREE.DoubleSide });
    scene.updateMatrixWorld(true);
    const world = new THREE.Box3().setFromObject(gltf.scene, true);
    const centre = world.getCenter(new THREE.Vector3());
    const span = world.getSize(new THREE.Vector3());
    const half = Math.max(span.x, span.y, span.z) * 0.55;
    const camera = new THREE.OrthographicCamera(-half, half, half, -half, 0.01, half * 20);
    camera.position.copy(centre).addScaledVector(new THREE.Vector3(...TURNS[view]), half * 8);
    camera.lookAt(centre);
    const { mask } = maskFromRender(renderer, scene, camera, size);
    const canvas = document.createElement('canvas');
    canvas.width = size; canvas.height = size;
    const ctx = canvas.getContext('2d');
    const img = ctx.createImageData(size, size);
    for (let i = 0; i < mask.length; i++) if (mask[i]) img.data.set([255, 255, 255, 255], i * 4);
    ctx.putImageData(img, 0, 0);
    return canvas.toDataURL('image/png');
  } finally {
    renderer.dispose();
    renderer.forceContextLoss();
  }
};
/** The face box of a model in world space: around its head (or skull) bone, else the top 18% of its height. */
function faceBox(root) {
  const world = new THREE.Box3().setFromObject(root, true);
  const height = world.max.y - world.min.y;
  let head = null;
  root.traverse((o) => { if (!head && /^(head|skull)$/i.test(o.name)) head = o; });
  // without a head bone: the top 18% of the figure, centred on its box
  if (!head) {
    const centre = new THREE.Vector3((world.min.x + world.max.x) / 2, world.max.y - height * 0.09, (world.min.z + world.max.z) / 2);
    return { centre, half: height * 0.09, head: null, topY: world.max.y - height * 0.18 };
  }
  // with one: the box of every point the head bone or a bone under it pulls (kit lod.mjs locks the same points)
  const heads = new Set();
  head.traverse((o) => heads.add(o));
  const box = new THREE.Box3();
  const point = new THREE.Vector3();
  root.traverse((mesh) => {
    if (!mesh.isMesh) return;
    const pos = mesh.geometry.attributes.position;
    for (let i = 0; i < pos.count; i++) if (onHead(mesh, i, heads)) box.expandByPoint(mesh.getVertexPosition ? mesh.getVertexPosition(i, point).applyMatrix4(mesh.matrixWorld) : point.fromBufferAttribute(pos, i).applyMatrix4(mesh.matrixWorld));
  });
  const size = box.getSize(new THREE.Vector3());
  return { centre: box.getCenter(new THREE.Vector3()), half: Math.max(size.x, size.y, size.z) / 2, head, heads };
}

/**
 * Whether a point is face: a skinned point pulled over 2% by the head bones (kit lod.mjs), or a plain mesh under the
 * head.
 */
function onHead(mesh, i, heads) {
  // a worn piece (part_*) or a built prop the head carries (prop_*: ears, fins, frills) is not face: kit lod.mjs
  // (L726, L871) reduces them like any other piece, so the face check must not count them either
  if (/^(part|prop)_/.test(mesh.name) || /^(part|prop)_/.test(mesh.geometry?.name || '')) return false;
  if (mesh.isSkinnedMesh) {
    const j = mesh.geometry.attributes.skinIndex, w = mesh.geometry.attributes.skinWeight;
    let pull = 0;
    for (let k = 0; k < 4; k++) if (heads.has(mesh.skeleton.bones[j.getComponent(i, k)])) pull += w.getComponent(i, k);
    return pull > 0.02;
  }
  for (let up = mesh; up; up = up.parent) if (heads.has(up)) return true;
  return false;
}

/** A copy of a loaded scene drawn as a face mask: face triangles white, everything else black (so it still hides
 *  what is behind it), unlit. Only the Original gets one: its face is what a version must keep. */
function maskScene(root, face) {
  const heads = face.heads || null;
  const point = new THREE.Vector3();
  // with no head bone, a point in the top 18% of the figure is face (faceBox)
  const isFace = (mesh, v) => (heads ? onHead(mesh, v, heads) : !/^(part|prop)_/.test(mesh.name) && mesh.getVertexPosition(v, point).applyMatrix4(mesh.matrixWorld).y >= face.topY);
  const scene = new THREE.Scene();
  const copy = root.clone(true);
  // SkeletonUtils is not in the bundle: rebind each skinned copy to the copied bones by name
  const bones = new Map();
  copy.traverse((o) => { if (o.isBone) bones.set(o.name, o); });
  const black = new THREE.MeshBasicMaterial({ color: 0x000000, side: THREE.DoubleSide });
  const white = new THREE.MeshBasicMaterial({ color: 0xffffff, side: THREE.DoubleSide });
  const originals = [];
  root.traverse((o) => { if (o.isMesh) originals.push(o); });
  const copies = [];
  copy.traverse((o) => { if (o.isMesh) copies.push(o); });
  copies.forEach((mesh, n) => {
    const source = originals[n];
    if (mesh.isSkinnedMesh) mesh.bind(new THREE.Skeleton(source.skeleton.bones.map((b) => bones.get(b.name)), source.skeleton.boneInverses), source.bindMatrix);
    const geometry = source.geometry;
    const index = geometry.index ? geometry.index.array : Array.from({ length: geometry.attributes.position.count }, (_, i) => i);
    // each point is asked once: a skinned point's place is worked out bone by bone, and most points sit in several
    // triangles
    const known = Uint8Array.from({ length: geometry.attributes.position.count }, (_, v) => (isFace(source, v) ? 1 : 0));
    const faceTris = [], rest = [];
    for (let t = 0; t < index.length; t += 3) {
      const tri = [index[t], index[t + 1], index[t + 2]];
      (tri.some((v) => known[v]) ? faceTris : rest).push(...tri);
    }
    const restGeometry = geometry.clone(); restGeometry.setIndex(rest);
    mesh.geometry = restGeometry; mesh.material = black;
    if (faceTris.length) {
      const faceGeometry = geometry.clone(); faceGeometry.setIndex(faceTris);
      const faceMesh = mesh.isSkinnedMesh ? new THREE.SkinnedMesh(faceGeometry, white) : new THREE.Mesh(faceGeometry, white);
      if (mesh.isSkinnedMesh) faceMesh.bind(mesh.skeleton, mesh.bindMatrix);
      faceMesh.position.copy(mesh.position); faceMesh.quaternion.copy(mesh.quaternion); faceMesh.scale.copy(mesh.scale);
      mesh.parent.add(faceMesh);
    }
  });
  scene.add(copy);
  scene.updateMatrixWorld(true);
  return scene;
}

// Adds the plain lights a scene is measured under.
function lit(scene) {
  scene.add(new THREE.AmbientLight(0xffffff, 1.2));
  const key = new THREE.DirectionalLight(0xffffff, 2.2); key.position.set(1, 2, 3); scene.add(key);
  const fill = new THREE.DirectionalLight(0xffffff, 0.8); fill.position.set(-2, 1, -1); scene.add(fill);
}

/** Close-ups of the Original's face box from four angles, the version from the same cameras, and the share of the
 *  Original's face pixels whose colour moved by more than 24 of 255 in any channel (kit lod face check, 0.5% bar). */
window.selfrunFace = async function selfrunFace({ original, version, size }) {
  size = Math.min(1024, Math.max(128, Number(size) || 384));
  const renderer = new THREE.WebGLRenderer({ antialias: false, preserveDrawingBuffer: true });
  renderer.setPixelRatio(1);
  renderer.setSize(size, size, false);
  renderer.setClearColor(0x000000, 0);
  try {
    const loader = new THREE.GLTFLoader();
    const scenes = [];
    for (const url of [original, version]) {
      const gltf = await loader.loadAsync(url);
      const scene = new THREE.Scene();
      scene.add(gltf.scene); lit(scene); scene.updateMatrixWorld(true);
      scenes.push(scene);
    }
    const face = faceBox(scenes[0].children[0]);
    const mask = maskScene(scenes[0].children[0], face);
    const camera = new THREE.OrthographicCamera(-face.half * 1.2, face.half * 1.2, face.half * 1.2, -face.half * 1.2, 0.001, face.half * 400);
    const changed = {};
    const grab = (scene) => {
      renderer.clear();
      renderer.render(scene, camera);
      const canvas = document.createElement('canvas');
      canvas.width = size; canvas.height = size;
      const ctx = canvas.getContext('2d', { willReadFrequently: true });
      ctx.drawImage(renderer.domElement, 0, 0);
      return ctx.getImageData(0, 0, size, size).data;
    };
    for (const [label, degrees] of [['front', 0], ['three-quarter left', 35], ['three-quarter right', -35], ['side', 90]]) {
      const turn = degrees * Math.PI / 180;
      camera.position.copy(face.centre).add(new THREE.Vector3(Math.sin(turn), 0, Math.cos(turn)).multiplyScalar(face.half * 100));
      camera.lookAt(face.centre);
      camera.updateProjectionMatrix();
      const [before, after] = scenes.map(grab);
      const faceMask = grab(mask);
      let facePixels = 0, moved = 0;
      for (let i = 0; i < size * size; i++) {
        // the Original's face where it is in front: the mask drew its face white and the rest black over it
        if (faceMask[i * 4] < 128 || faceMask[i * 4 + 3] < 128) continue;
        facePixels++;
        const d = after[i * 4 + 3] < 128 ? 255 : Math.max(Math.abs(before[i * 4] - after[i * 4]), Math.abs(before[i * 4 + 1] - after[i * 4 + 1]), Math.abs(before[i * 4 + 2] - after[i * 4 + 2]));
        if (d > 24) moved++;
      }
      changed[label] = facePixels ? moved / facePixels : 1;
    }
    return { changed, byBone: !!face.head };
  } finally {
    renderer.dispose();
    renderer.forceContextLoss();
  }
};
window.selfrunReady = true;
