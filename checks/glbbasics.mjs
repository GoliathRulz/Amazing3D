import {
  KINDS,
  MAX_PICTURE,
  MAX_SINK,
  MIME_OK,
  REFUSED,
  REQUIRED_OK,
  apply,
  checkPhysicsData,
  mul,
  pictureSize,
  readAccessor,
  trs,
} from './glbread.mjs';
import { deepCheck } from './glbhead.mjs';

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
