// harness/amazing3d/cues.js - GENERATED: the cue player: plays a model's cue file as it moves, its sounds and its
// particle effects.
// Never edit by hand: a new kit release brings a new copy (harness/amazing3d/SOUND-AND-FX.md).
/**
 * cues.js - THE AMAZING3D CUE PLAYER: plays a model's cue book (cues-data.js) as it moves,
 * its sounds through Web Audio and its particle effects in the three.js scene it stands in. The studio and every game
 * use this one player, so a model sounds and looks the same everywhere.
 *
 * The engine is our fork of three open source releases, engine/amazing3d-fx.min.js (Howler.js, ZzFX and
 * three.quarks, tools/amazing3d-engine/sound-fx/README.md), loaded only when a cue first plays.
 *
 *   loadCues(glbUrl, fallback)  the model's cue file beside its GLB (<id>.cues.json), or `fallback`, or null
 *   createCuePlayer(THREE, opts) a player for one figure; opts:
 *        scene, object3d, height    where it stands and how tall it is (body heights size every effect)
 *        file                       its cue file (loadCues)
 *        foe()                      the foe's world position (a THREE.Vector3), or null (then one body length in front)
 *        forward()                  the figure's facing in world space (a unit THREE.Vector3)
 *        volume()                   0 to 1, the game's sound effects level times its mute (0 is silence)
 *        effects                    false for sound only (a device that cannot afford particles)
 *        lamp                       a THREE.PointLight already in the scene at intensity 0, lent to an effect that
 *                                   lights what is near (a firefly), one at a time; without it the effect only glows
 *        tone                       overrides the file's tone (a Gate power's element)
 *      .prime(clip, compile) readies its sounds and effect shaders before the show
 *      .play(clip, seconds)  schedules that clip's cues over the clip's length; .update(dt); .dispose()
 *      .cues(clip)           the cue list it would play (the file's own or its kind's defaults)
 *   playSound(name, { file, volume, rate }) one sound now (the studio's preview); unlock() wakes the audio on a touch
 *
 * Quiet by design: no audio before a touch (a browser refuses it anyway), nothing when volume() is 0 or the page is
 * hidden, at most MAX_VOICES sounds at once and MAX_SYSTEMS effects alive; a sound or effect that fails is silence or
 * nothing, never an error. Under reduced motion the effects stay small and still (no aura, no ring), sound plays.
 * Flow: loadCues() reads the model's cues; play() schedules a clip's; each cue fires its sound and effect on its beat.
 * Works with: cues-data.js (the cue book) and engine/amazing3d-fx.min.js (the engine).
 */
import { SOUNDS, FX, GLOW, glowAt, cuesForClip, colorsFor, cuePathFor, faults } from './cues-data.js';

// Where the sound and effects engine is, and how much may play at once.
const ENGINE_URL = new URL('./engine/amazing3d-fx.min.js', import.meta.url).href;
const MAX_VOICES = 6;
const MAX_SYSTEMS = 10;
let engineP = null;
/** The forked engine, loaded once (null when it cannot load: then cues are silent and still). */
export function engine() {
  if (!engineP) engineP = import(ENGINE_URL).catch(() => null);
  return engineP;
}

// ---- THE SOUND: one AudioContext (Howler's, so its unlock covers ours), each preset rendered once and kept ----------
let ctx = null;
const rendered = new Map();   // key -> AudioBuffer
let voices = 0;
// The one audio context, made when first needed.
function context(E) {
  if (ctx) return ctx;
  try {
    if (E.Howler && !E.Howler.ctx) E.Howler.volume(E.Howler.volume());   // makes Howler's context (its setupAudioContext)
    ctx = (E.Howler && E.Howler.ctx) || new globalThis.AudioContext();
    E.ZZFX.audioContext = ctx;
  } catch { ctx = null; }
  return ctx;
}
/** Wake the audio inside a touch or a key press (a phone keeps it silent until then). */
export async function unlock() {
  const E = await engine(); if (!E) return false;
  const c = context(E); if (!c) return false;
  try { if (c.state === 'suspended') await c.resume(); } catch { return false; }
  return c.state === 'running';
}
// Turns base64 text into bytes.
function decodeBase64(s) {
  const bin = globalThis.atob(s); const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out.buffer;
}
// The decoded sound for a cue, from the file's own sounds or the presets.
async function bufferFor(E, name, file) {
  const own = file && file.sounds && file.sounds[name];
  const key = (own ? (file.id || '') + ':' : '') + name;
  if (rendered.has(key)) return rendered.get(key);
  const c = context(E); if (!c) return null;
  let buf;
  if (own && typeof own.wav === 'string') {
    try { buf = await c.decodeAudioData(decodeBase64(own.wav)); } catch { buf = null; }
  } else {
    const preset = own && Array.isArray(own.recipe) ? { layers: own.recipe, gain: own.gain ?? 1 } : SOUNDS[name];
    if (!preset) return null;
    const layers = preset.layers.map((l) => E.ZZFX.buildSamples(...l));
    const n = Math.max(1, ...layers.map((b) => b.length));
    const mix = new Float32Array(n);
    for (const b of layers) for (let i = 0; i < b.length; i++) mix[i] += b[i];
    let peak = 0; for (let i = 0; i < n; i++) peak = Math.max(peak, Math.abs(mix[i]));
    const k = peak > 0 ? (0.9 * (preset.gain ?? 1)) / peak : 0;
    for (let i = 0; i < n; i++) mix[i] *= k;
    buf = c.createBuffer(1, n, E.ZZFX.sampleRate); buf.getChannelData(0).set(mix);
  }
  if (buf) rendered.set(key, buf);
  return buf;
}
/** Play one sound now: a preset (SOUNDS) or one of `file`'s own; volume 0 to 1, rate 1 is as made. */
export async function playSound(name, { file = null, volume = 1, rate = 1, pan = 0 } = {}) {
  if (!(volume > 0) || voices >= MAX_VOICES || (globalThis.document && globalThis.document.hidden)) return null;
  const E = await engine(); if (!E) return null;
  const c = context(E); if (!c || c.state !== 'running') return null;
  const buf = await bufferFor(E, name, file); if (!buf) return null;
  try {
    const src = c.createBufferSource(); src.buffer = buf; src.playbackRate.value = rate * (0.96 + Math.random() * 0.08);
    const gain = c.createGain(); gain.gain.value = Math.min(1, volume);
    const panner = c.createStereoPanner ? c.createStereoPanner() : null;
    if (panner) { panner.pan.value = Math.max(-1, Math.min(1, pan)); src.connect(panner).connect(gain); } else src.connect(gain);
    gain.connect(c.destination);
    voices++; src.onended = () => { voices--; try { gain.disconnect(); } catch { /* gone */ } };
    src.start();
    return src;
  } catch { return null; }
}

// ---- THE EFFECTS: three.quarks particle systems, one batched renderer a scene ------------------------------------
const batches = new WeakMap();   // scene -> { renderer, systems: Set, users }
let dotTexture = null;
// A soft round dot, the picture every particle uses.
function dot(T) {
  if (dotTexture) return dotTexture;
  const doc = globalThis.document; if (!doc) return null;
  const cv = doc.createElement('canvas'); cv.width = cv.height = 64;
  const g = cv.getContext('2d'); const gr = g.createRadialGradient(32, 32, 0, 32, 32, 32);
  gr.addColorStop(0, 'rgba(255,255,255,1)'); gr.addColorStop(0.35, 'rgba(255,255,255,0.65)'); gr.addColorStop(1, 'rgba(255,255,255,0)');
  g.fillStyle = gr; g.fillRect(0, 0, 64, 64);
  dotTexture = new T.CanvasTexture(cv); dotTexture.colorSpace = T.SRGBColorSpace;
  return dotTexture;
}
// The particle renderer for a scene, made once a scene.
function batchFor(Q, scene) {
  let b = batches.get(scene);
  if (!b) { b = { renderer: new Q.BatchedRenderer(), systems: new Set(), users: 0 }; scene.add(b.renderer); batches.set(scene, b); }
  return b;
}
// A random value between two bounds, scaled.
function rand(Q, r, k = 1) { return new Q.IntervalValue(r[0] * k, r[1] * k); }

/** One effect at `at` (world), `dir` the way the mover faces, `H` its height; gives a system or null. */
function spawn(T, Q, scene, name, at, dir, H, { scale = 1, tone = null, reduced = false, lamp = null } = {}) {
  const spec = FX[name]; if (!spec) return null;
  const b = batchFor(Q, scene);
  if (b.systems.size >= MAX_SYSTEMS) return null;
  const tex = dot(T); if (!tex) return null;
  const [c0, c1] = colorsFor(name, tone);
  const k = H * scale * (reduced ? 0.6 : 1);
  // dust is dull, so it is drawn as it is; every other effect glows (additive)
  const material = new T.MeshBasicMaterial({ map: tex, transparent: true, blending: spec.color === 'dust' ? T.NormalBlending : T.AdditiveBlending, depthWrite: false });
  let shape;
  if (spec.kind === 'arc') shape = new Q.CircleEmitter({ radius: 0.45 * k, arc: Math.PI * 0.75, thickness: 0.15 });
  else if (spec.kind === 'ringout') shape = new Q.CircleEmitter({ radius: 0.15 * k, thickness: 1 });
  else if (spec.kind === 'cone') shape = new Q.ConeEmitter({ radius: 0.08 * k, angle: 0.35, thickness: 1 });
  else if (spec.kind === 'aura') shape = new Q.SphereEmitter({ radius: 0.42 * k, thickness: 0.3 });
  else if (spec.up) shape = new Q.HemisphereEmitter({ radius: 0.12 * k, thickness: 1 });
  else shape = new Q.SphereEmitter({ radius: 0.08 * k, thickness: 1 });
  const aura = spec.kind === 'aura';
  if (aura && reduced) { material.dispose(); return null; }   // reduced motion: no swirling glow
  const count = Math.round(spec.count * Math.min(2, scale) * (reduced ? 0.5 : 1));
  const life = rand(Q, spec.life), speed = rand(Q, spec.speed, k);
  const system = new Q.ParticleSystem({
    duration: aura ? 1.4 : 0.25, looping: false, autoDestroy: false, worldSpace: true,
    startLife: life, startSpeed: speed, startSize: rand(Q, spec.size, k),
    startColor: new Q.ColorRange(new Q.Vector4(c0[0], c0[1], c0[2], 1), new Q.Vector4(c1[0], c1[1], c1[2], 1)),
    emissionOverTime: new Q.ConstantValue(aura ? count / 1.4 : 0),
    emissionBursts: aura ? [] : [{ time: 0, count: new Q.ConstantValue(count), cycle: 1, interval: 0.01, probability: 1 }],
    shape, material, renderMode: Q.RenderMode.BillBoard,
  });
  const glow = spec.kind === 'glow', whole = GLOW.swell + GLOW.hold + GLOW.fade;
  // a glow keeps its size and breathes; every other effect shrinks and thins away from the start
  system.addBehavior(new Q.SizeOverLife(new Q.PiecewiseBezier([[glow ? new Q.Bezier(1, 1, 1, 1) : new Q.Bezier(1, 0.9, 0.6, 0), 0]])));
  const alphas = glow ? [0, 0.06, GLOW.swell / whole, (GLOW.swell + GLOW.hold) / whole, 0.6, 0.8, 1].map((t) => [glowAt(t * whole), t]) : [[1, 0], [0.9, 0.5], [0, 1]];
  system.addBehavior(new Q.ColorOverLife(new Q.Gradient([[new Q.Vector3(1, 1, 1), 0], [new Q.Vector3(1, 1, 1), 1]], alphas)));
  if (spec.gravity) system.addBehavior(new Q.ApplyForce(new Q.Vector3(0, -1, 0), new Q.ConstantValue(spec.gravity * k)));
  const em = system.emitter;
  em.position.copy(at);
  if (spec.kind === 'arc') em.position.y = Math.max(at.y, 0.55 * H);   // a slash is swung at body height, never on the ground
  // the emitters throw along their own +z (a cone, a hemisphere's dome is +z): turn it to face the way it should
  const look = new T.Vector3();
  if (spec.kind === 'cone') look.copy(dir);
  else if (spec.kind === 'arc') look.copy(dir).cross(new T.Vector3(0, 1, 0));   // the slash's plane holds the facing and up
  else if (spec.kind === 'ringout' || spec.up) look.set(0, 1, 0);
  if (look.lengthSq() > 0) em.quaternion.setFromUnitVectors(new T.Vector3(0, 0, 1), look.normalize());
  if (spec.kind === 'arc') em.rotateZ(Math.PI * 0.6);   // the arc's open side down, a diagonal slash
  scene.add(em); b.renderer.addSystem(system); b.systems.add(system);
  let ring = null;
  if (spec.ring && !reduced) {
    const geo = new T.RingGeometry(0.75, 1, 48), mat = new T.MeshBasicMaterial({ color: new T.Color(c0[0], c0[1], c0[2]), transparent: true, opacity: 0.8, blending: T.AdditiveBlending, depthWrite: false, side: T.DoubleSide });
    ring = new T.Mesh(geo, mat); ring.position.copy(at); ring.position.y = Math.max(0.01, at.y - 0); ring.scale.setScalar(0.05 * k);
    if (spec.kind === 'cone') ring.quaternion.setFromUnitVectors(new T.Vector3(0, 0, 1), dir.clone().normalize());
    else { ring.rotation.x = -Math.PI / 2; ring.position.y = 0.015; }
    scene.add(ring);
  }
  const lifeMax = (aura ? 1.4 : 0) + spec.life[1] + 0.1;
  let age = 0;
  // the page's own lamp, never a new one: a light added to a scene makes every shader in it again, a stall mid-game
  const light = spec.lamp && lamp && !lamp.userData.lent ? lamp : null;
  if (light) { light.userData.lent = true; light.color.setRGB(c0[0], c0[1], c0[2]); light.distance = spec.lamp.reach * k; light.decay = 2; light.position.copy(at); light.position.y += 0.1 * k; }
  return {
    update(dt) {
      age += dt;
      // inverse square: a figure twice as tall is lit from twice as far, so the lamp is four times as strong
      if (light) light.intensity = spec.lamp.power * k * k * glowAt(age);
      if (ring) { const f = Math.min(1, age / 0.55); ring.scale.setScalar((0.05 + 1.2 * f) * k); ring.material.opacity = 0.8 * (1 - f); }
      return age < lifeMax;
    },
    dispose() {
      if (light) { light.intensity = 0; light.userData.lent = false; }   // the lamp goes back dark
      b.renderer.deleteSystem(system); b.systems.delete(system); em.removeFromParent();
      try { system.dispose(); } catch { /* already gone */ }
      material.dispose();
      if (ring) { ring.removeFromParent(); ring.geometry.dispose(); ring.material.dispose(); }
    },
  };
}

/** A model's cue file beside its GLB, or `fallback` (a pure object), or null; a faulty file is left out (fallback). */
export async function loadCues(glbUrl, fallback = null) {
  const url = cuePathFor(glbUrl);
  if (!url) return fallback;
  try {
    const r = await globalThis.fetch(url, { credentials: 'same-origin' });
    if (!r.ok) return fallback;
    const file = await r.json();
    return faults(file).length ? fallback : file;
  } catch { return fallback; }
}

/** A cue player for one figure (see the head of this file). */
export function createCuePlayer(T, opts) {
  const { scene, object3d } = opts;
  const H = Math.max(0.05, opts.height || 1);
  const reduced = !!(globalThis.matchMedia && globalThis.matchMedia('(prefers-reduced-motion: reduce)').matches);
  let file = opts.file || null, E = null, Q = null, dead = false;
  const pending = [];   // { t, cue }
  const live = new Set();
  let clock = 0;
  engine().then((e) => { if (dead || !e) { return; } E = e; Q = e.Quarks; });
  const tmp = new T.Vector3(), fwd = new T.Vector3();
  // The way the figure faces, or straight ahead.
  function forward() { const f = opts.forward ? opts.forward() : null; if (f) { return fwd.copy(f).setY(0).normalize(); } object3d.getWorldDirection(fwd); fwd.y = 0; return fwd.lengthSq() ? fwd.normalize() : fwd.set(0, 0, 1); }
  // The world position a cue plays at.
  function where(w) {
    object3d.getWorldPosition(tmp);
    const f = forward();
    if (w === 'feet') return tmp.clone().setY(0.02);
    if (w === 'self') return tmp.clone().setY(tmp.y + 0.5 * H);
    if (w === 'mouth') return tmp.clone().addScaledVector(f, 0.35 * H).setY(tmp.y + 0.7 * H);
    const foe = opts.foe ? opts.foe() : null;
    if (w === 'foe') return foe ? foe.clone().setY(foe.y + 0.45 * H) : tmp.clone().addScaledVector(f, 1.0 * H).setY(tmp.y + 0.45 * H);
    // front: between the mover and the foe, on the ground
    const front = foe ? tmp.clone().lerp(foe, 0.6) : tmp.clone().addScaledVector(f, 0.6 * H);
    return front.setY(0.03);
  }
  // Plays one cue now: its sound and its effect.
  function fire(cue) {
    const vol = opts.volume ? opts.volume() : 1;
    const tone = opts.tone || (file && file.tone) || null;
    if (cue.sound && vol > 0) void playSound(cue.sound, { file, volume: vol * Math.min(1.3, cue.scale || 1) });
    if (cue.fx && opts.effects !== false && Q) {
      const at = where(cue.where || 'foe');
      const s = spawn(T, Q, scene, cue.fx, at, forward().clone(), H, { scale: cue.scale || 1, tone, reduced, lamp: opts.lamp || null });
      if (s) live.add(s);
    }
  }
  return {
    cues: (clip) => cuesForClip(file, clip),
    setFile(f) { file = f; },
    /** Schedule `clip`'s cues over `seconds` (its length), from now. */
    play(clip, seconds) {
      pending.length = 0;
      const len = Math.max(0.1, seconds || 1.6);
      for (const cue of cuesForClip(file, clip)) pending.push({ t: clock + cue.at * len, cue });
      pending.sort((a, b) => a.t - b.t);
    },
    update(dt) {
      if (dead) return;
      const d = Math.max(0, Math.min(0.1, dt || 0)); clock += d;
      while (pending.length && pending[0].t <= clock) fire(pending.shift().cue);
      if (Q && live.size) for (const s of [...live]) { if (!s.update(d)) { s.dispose(); live.delete(s); } }
      const b = batches.get(scene); if (b && b.systems.size) b.renderer.update(d);
    },
    /** Ready `clip` before it plays: renders its sounds and builds its effects once, hidden, so `compile(scene)` (the
     *  page's renderer.compileAsync) makes their shaders now and the blow's own frame does not stall (a software GPU
     *  took 1.5 s on the first effect). Gives a promise; nothing is left in the scene. */
    async prime(clip, compile) {
      const e = await engine(); if (dead || !e) return false;
      E = e; Q = e.Quarks;
      const list = cuesForClip(file, clip), tone = opts.tone || (file && file.tone) || null;
      for (const cue of list) if (cue.sound) { try { await bufferFor(E, cue.sound, file); } catch { /* silent */ } }
      if (opts.effects === false) return true;
      const made = [], seen = new Set();
      for (const cue of list) {
        if (!cue.fx || seen.has(cue.fx)) { continue; } seen.add(cue.fx);
        const s = spawn(T, Q, scene, cue.fx, where(cue.where || 'foe'), forward().clone(), H, { scale: cue.scale || 1, tone, reduced });
        if (s) made.push(s);
      }
      const b = batches.get(scene);
      try { if (b && b.systems.size) { b.renderer.update(0.016); } if (compile && made.length) await compile(scene); } catch { /* drawn late, still drawn */ }
      for (const s of made) s.dispose();
      return !dead;
    },
    stop() { pending.length = 0; },
    dispose() {
      dead = true; pending.length = 0;
      for (const s of live) { s.dispose(); } live.clear();
      const b = batches.get(scene);
      if (b && !b.systems.size) { b.renderer.removeFromParent(); batches.delete(scene); }
    },
  };
}
