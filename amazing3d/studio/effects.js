// harness/amazing3d/studio/effects.js - GENERATED: the realism effects, sized for PC, phone and slow devices.
// Never edit by hand: a new kit release brings a new copy (harness/amazing3d/STUDIO-GUIDE.md).
/**
 * studio/effects.js - AMAZING3D's realism effects: twelve ways a 3D view stops looking like a toy,
 * each its own switch, and a Realism button that turns on the ones that fit what is in the view.
 *
 * The twelve, by name (EFFECTS): noise (a slow wander of colour and grain on surfaces), normal (light bends round fine
 * bumps read from the paint, or from noise on an unpainted surface), roughness (shine that varies over a surface), ao
 * (ambient occlusion: creases and contacts darken), shadows (soft edged sun shadows), sss (subsurface scattering: light
 * glows through thin skin, cloth, leaves and wax), reflect (a mirror floor under the piece, or the land's water
 * mirroring the scene), caustics (the rippling light on anything under water), rim (a Fresnel rim of sky light round
 * the edges), fog (volumetric fog lit by the sun, with light shafts through the shadow map), bloom (glowing parts bleed
 * light) and aces (ACES filmic tone mapping).
 *
 * HOW IT DRAWS. Surface effects (noise, normal, roughness, rim, sss, caustics) are added to each standard material
 * once, with onBeforeCompile, and switched by uniforms, so turning one on or off never compiles a shader again. Screen
 * effects (ao, fog, bloom) draw the scene into a half float target with its depth, then a pass for ambient occlusion at
 * half size, a pass that lays the occlusion and the fog on the picture, three.js's UnrealBloomPass, and its OutputPass,
 * which applies ACES and the screen's colour space. With no screen effect on, the scene draws straight to the screen as
 * before. A frame-time governor halves the samples, then the post targets' size, when frames run slow.
 *
 * SIZED BY DEVICE (BUDGETS): a PC may run all twelve; a phone the light ones (aces, shadows, normal, roughness, rim,
 * bloom); a slow device only those that cost no extra pass (aces, normal, roughness, rim). auto() never turns on an
 * effect past the device's budget, and set() refuses one, so the view shows what that device will draw.
 *
 *   createRealism({ THREE, renderer, scene, camera, sun, catcher, piece, model, reduce })
 *     -> { EFFECTS, BUDGETS, set(name, on), get(name), auto(), fits(), setDevice(d), device(), state(), draw(),
 *          tick(t, dt), moving(), resize(), dispose() }
 *   fitsFor(facts, device)   pure: the effects that fit a view's facts on a device (what auto() turns on)
 *   bindRealismBar(realism, { doc, canvas, redraw }) -> { paint(), follow() }   the Realism bar's switches
 *
 * Flow: the studio makes one after its renderer; the studio's draw() asks this draw() first; the loop calls tick()
 * while moving(); auto() reads the view (water, land, glow, skin, metal) and switches the fitting effects on.
 * Works with: studio/amazing3d.js (the view, its draw and loop), index.html (the Realism bar),
 * studio/land-core.js (the land's water mesh, named "water", and its ground, named "ground"), three.js r186 from
 * engine/three-bundle.min.js (EffectComposer's passes), tools/verify-amazing3d.mjs (its check).
 */

// the twelve effects, in the order the Realism bar lists them
export const EFFECTS = Object.freeze(['aces', 'shadows', 'normal', 'roughness', 'noise', 'ao', 'rim', 'sss', 'reflect', 'caustics', 'fog', 'bloom']);
// the words the bar shows for each effect
export const LABELS = Object.freeze({
  aces: 'ACES filmic tone', shadows: 'Soft shadows', normal: 'Normal detail', roughness: 'Roughness detail',
  noise: 'Procedural noise', ao: 'Ambient occlusion', rim: 'Fresnel rim light', sss: 'Subsurface glow',
  reflect: 'Reflections', caustics: 'Water caustics', fog: 'Volumetric fog', bloom: 'Glow bloom',
});
// what each device may draw: a PC all twelve, a phone no extra full screen pass but bloom, a slow device no extra pass
export const BUDGETS = Object.freeze({
  pc: EFFECTS,
  phone: Object.freeze(['aces', 'shadows', 'normal', 'roughness', 'rim', 'bloom']),
  slow: Object.freeze(['aces', 'normal', 'roughness', 'rim']),
});
// the effects that draw through the post passes (the others are uniforms on the materials or renderer settings)
const SCREEN = ['ao', 'fog', 'bloom'];
// names that mark a surface light passes through: skin, flesh, ears, leaves, petals, wax, cloth
const THIN = /skin|flesh|body|face|head|ear|hand|finger|leaf|leaves|petal|fern|grass|wax|candle|cloth|robe|cape|fur/i;
// the names studio/land-core.js gives a land's group and its parts: anything under one is land, not the piece
const LAND_PARTS = /^(amazing3d-land|ground|grass|scatter|water)$/;
// the slowest middle frame (ms) the governor accepts before it lowers quality, and the frames it measures over
const SLOW_FRAME_MS = 34;
const GOVERN_FRAMES = 45;

/**
 * The effects that fit a view on a device. Pure. facts: { water, land, glow, thin, metal, night, fogged }, each a
 * boolean. Always: ACES, soft shadows, normal and roughness detail and the rim light; occlusion on every view; noise
 * on land; subsurface glow where light passes through thin parts; reflections where there is water or the piece is
 * mostly metal; caustics with water; volumetric fog on land or in weather fog; bloom where something glows or at night.
 */
export function fitsFor(facts, device) {
  const f = facts || {};
  const want = ['aces', 'shadows', 'normal', 'roughness', 'rim', 'ao'];
  if (f.land) want.push('noise');
  if (f.thin) want.push('sss');
  if (f.water || f.metal) want.push('reflect');
  if (f.water) want.push('caustics');
  if (f.land || f.fogged) want.push('fog');
  if (f.glow || f.night) want.push('bloom');
  const budget = BUDGETS[device] || BUDGETS.pc;
  return EFFECTS.filter((e) => want.includes(e) && budget.includes(e));
}

// the vertex shader's additions: the world position of each point, instanced or batched pieces included
const VERT_PARS = '\nvarying vec3 vRkWorld;\n';
const VERT_MAIN = `
  vec4 rkWp = vec4(transformed, 1.0);
  #ifdef USE_INSTANCING
  rkWp = instanceMatrix * rkWp;
  #endif
  #ifdef USE_BATCHING
  rkWp = batchingMatrix * rkWp;
  #endif
  vRkWorld = (modelMatrix * rkWp).xyz;
`;
// the fragment shader's uniforms and noise: a value noise and four octaves of it
const FRAG_PARS = `
varying vec3 vRkWorld;
uniform vec4 rkOn;
uniform vec4 rkOn2;
uniform vec4 rkKind;
uniform float rkFreq;
uniform float rkBump;
uniform vec3 rkRim;
uniform vec3 rkSss;
uniform vec3 rkSun;
float rkHash(vec3 p) { return fract(sin(dot(p, vec3(12.9898, 78.233, 37.719))) * 43758.5453); }
float rkNoise(vec3 x) {
  vec3 i = floor(x); vec3 f = fract(x); f = f * f * (3.0 - 2.0 * f);
  return mix(mix(mix(rkHash(i), rkHash(i + vec3(1.0, 0.0, 0.0)), f.x), mix(rkHash(i + vec3(0.0, 1.0, 0.0)), rkHash(i + vec3(1.0, 1.0, 0.0)), f.x), f.y),
    mix(mix(rkHash(i + vec3(0.0, 0.0, 1.0)), rkHash(i + vec3(1.0, 0.0, 1.0)), f.x), mix(rkHash(i + vec3(0.0, 1.0, 1.0)), rkHash(i + vec3(1.0)), f.x), f.y), f.z);
}
float rkFbm(vec3 p) { float a = 0.5, s = 0.0; for (int i = 0; i < 4; i++) { s += a * rkNoise(p); p = p * 2.03 + vec3(1.7, 9.2, 3.1); a *= 0.5; } return s / 0.9375; }
`;
// procedural noise on the colour: rkOn.x is the switch, rkKind.x how much this surface takes
const FRAG_COLOR = `
  float rkN = 0.5;
  if (rkOn.x * rkKind.x > 0.0) { rkN = rkFbm(vRkWorld * rkFreq); diffuseColor.rgb *= mix(1.0, 0.72 + 0.56 * rkN, rkOn.x * rkKind.x); }
`;
// roughness detail where the surface has no roughness map of its own: rkOn.z
const FRAG_ROUGH = `
  #ifndef USE_ROUGHNESSMAP
  if (rkOn.z > 0.0) {
    float rkL = dot(diffuseColor.rgb, vec3(0.299, 0.587, 0.114));
    float rkV = rkOn.x * rkKind.x > 0.0 ? rkN : rkFbm(vRkWorld * rkFreq * 1.8);
    roughnessFactor = clamp(roughnessFactor * mix(1.0, 0.8 + 0.4 * rkV + 0.25 * (0.5 - rkL), rkOn.z), 0.04, 1.0);
  }
  #endif
`;
// normal detail where the surface has no normal map of its own, by the surface gradient of a height: the paint's
// brightness, or noise on an unpainted surface (Mikkelsen's bump mapping without a tangent frame): rkOn.y
const FRAG_NORMAL = `
  #ifndef USE_NORMALMAP
  if (rkOn.y > 0.0) {
    float rkH;
    #ifdef USE_MAP
    rkH = dot(texture2D(map, vMapUv).rgb, vec3(0.299, 0.587, 0.114));
    #else
    rkH = rkFbm(vRkWorld * rkFreq * 3.0);
    #endif
    vec2 rkD = vec2(dFdx(rkH), dFdy(rkH)) * rkBump * rkOn.y;
    vec3 rkSx = dFdx(-vViewPosition), rkSy = dFdy(-vViewPosition);
    vec3 rkR1 = cross(rkSy, normal), rkR2 = cross(normal, rkSx);
    float rkDet = dot(rkSx, rkR1);
    vec3 rkG = sign(rkDet) * (rkD.x * rkR1 + rkD.y * rkR2);
    normal = normalize(abs(rkDet) * normal - rkG);
  }
  #endif
`;
// the Fresnel rim: sky light on the edges that turn from the eye: rkOn.w, rkKind.w
const FRAG_RIM = `
  if (rkOn.w * rkKind.w > 0.0) { float rkF = pow(1.0 - clamp(dot(normal, normalize(vViewPosition)), 0.0, 1.0), 3.0); totalEmissiveRadiance += rkRim * rkF * rkOn.w * rkKind.w; }
`;
// light through thin parts from each sun-like light behind them (rkOn2.x, rkKind.y), and caustics under the water line
// (rkOn2.y, rkKind.z; rkOn2.z the time, rkOn2.w the water's height)
const FRAG_LIGHT = `
  #if NUM_DIR_LIGHTS > 0
  if (rkOn2.x * rkKind.y > 0.0) {
    vec3 rkVv = normalize(vViewPosition);
    for (int i = 0; i < NUM_DIR_LIGHTS; i++) {
      vec3 rkLd = directionalLights[i].direction;
      float rkT = pow(clamp(dot(rkVv, -normalize(rkLd + normal * 0.4)), 0.0, 1.0), 3.0) + 0.15 * clamp(dot(-normal, rkLd), 0.0, 1.0);
      reflectedLight.directDiffuse += rkSss * diffuseColor.rgb * directionalLights[i].color * rkT * rkOn2.x * rkKind.y;
    }
  }
  #endif
  if (rkOn2.y * rkKind.z > 0.0 && vRkWorld.y < rkOn2.w) {
    float rkDp = rkOn2.w - vRkWorld.y;
    vec2 rkP = vRkWorld.xz * rkFreq * 1.5;
    float rkC1 = rkNoise(vec3(rkP, rkOn2.z * 0.6)), rkC2 = rkNoise(vec3(rkP * 1.37 + 4.1, rkOn2.z * 0.45 + 7.0));
    float rkC = pow(1.0 - abs(rkC1 - rkC2) * 2.0, 8.0);
    reflectedLight.directDiffuse += diffuseColor.rgb * rkSun * rkC * exp(-rkDp * rkFreq * 0.5) * smoothstep(0.0, 0.02, rkDp) * rkOn2.y * 1.5;
  }
`;
// where each addition goes: [include it follows, the text]; a material missing one is left without that effect
const FRAG_AT = [
  ['#include <color_fragment>', FRAG_COLOR],
  ['#include <roughnessmap_fragment>', FRAG_ROUGH],
  ['#include <normal_fragment_maps>', FRAG_NORMAL],
  ['#include <emissivemap_fragment>', FRAG_RIM],
  ['#include <lights_fragment_end>', FRAG_LIGHT],
];

// the full screen vertex shader every pass shares
const QUAD_VERT = 'varying vec2 vUv;\nvoid main() { vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }';
// the occlusion pass: up to 16 samples in the hemisphere over each point, from the depth alone
const AO_FRAG = `
#include <packing>
varying vec2 vUv;
uniform sampler2D tDepth;
uniform mat4 proj;
uniform mat4 projInv;
uniform vec2 texel;
uniform vec3 kernel[16];
uniform int samples;
uniform float radius;
vec3 viewAt(vec2 uv) { float d = texture2D(tDepth, uv).x; vec4 v = projInv * vec4(uv * 2.0 - 1.0, d * 2.0 - 1.0, 1.0); return v.xyz / v.w; }
void main() {
  float d = texture2D(tDepth, vUv).x;
  if (d >= 1.0) { gl_FragColor = vec4(1.0); return; }
  vec3 P = viewAt(vUv);
  vec3 N = normalize(cross(viewAt(vUv + vec2(texel.x, 0.0)) - P, viewAt(vUv + vec2(0.0, texel.y)) - P));
  float a = 6.2831853 * fract(52.9829189 * fract(dot(gl_FragCoord.xy, vec2(0.06711056, 0.00583715))));
  vec3 r = vec3(cos(a), sin(a), 0.0);
  vec3 T = normalize(r - N * dot(r, N)); vec3 B = cross(N, T); mat3 TBN = mat3(T, B, N);
  float occ = 0.0;
  for (int i = 0; i < 16; i++) {
    if (i >= samples) break;
    vec3 S = P + TBN * kernel[i] * radius;
    vec4 o = proj * vec4(S, 1.0); vec2 suv = o.xy / o.w * 0.5 + 0.5;
    float sz = viewAt(suv).z;
    float range = smoothstep(0.0, 1.0, radius / max(abs(P.z - sz), 1e-4));
    occ += (sz >= S.z + radius * 0.03 ? 1.0 : 0.0) * range;
  }
  gl_FragColor = vec4(vec3(1.0 - occ / float(samples)), 1.0);
}`;
// the laying pass: the occlusion, blurred by depth, darkens the picture; then the fog is marched along each ray, lit
// by the sky and by the sun where the shadow map says the sun reaches
const COMP_FRAG = `
#include <packing>
varying vec2 vUv;
uniform sampler2D tColor;
uniform sampler2D tDepth;
uniform sampler2D tAo;
uniform sampler2DShadow tShadow;
uniform mat4 projInv;
uniform mat4 camWorld;
uniform mat4 shadowMatrix;
uniform vec2 aoTexel;
uniform float aoOn;
uniform float fogOn;
uniform float shadowOn;
uniform int steps;
uniform float fogDensity;
uniform float fogHeight;
uniform float fogBase;
uniform float fogFar;
uniform float fogFreq;
uniform float time;
uniform vec3 fogColor;
uniform vec3 sunColor;
uniform vec3 sunDir;
float hash3(vec3 p) { return fract(sin(dot(p, vec3(12.9898, 78.233, 37.719))) * 43758.5453); }
float noise3(vec3 x) {
  vec3 i = floor(x); vec3 f = fract(x); f = f * f * (3.0 - 2.0 * f);
  return mix(mix(mix(hash3(i), hash3(i + vec3(1.0, 0.0, 0.0)), f.x), mix(hash3(i + vec3(0.0, 1.0, 0.0)), hash3(i + vec3(1.0, 1.0, 0.0)), f.x), f.y),
    mix(mix(hash3(i + vec3(0.0, 0.0, 1.0)), hash3(i + vec3(1.0, 0.0, 1.0)), f.x), mix(hash3(i + vec3(0.0, 1.0, 1.0)), hash3(i + vec3(1.0)), f.x), f.y), f.z);
}
vec3 worldAt(vec2 uv, float d) { vec4 v = projInv * vec4(uv * 2.0 - 1.0, d * 2.0 - 1.0, 1.0); return (camWorld * vec4(v.xyz / v.w, 1.0)).xyz; }
void main() {
  vec3 col = texture2D(tColor, vUv).rgb;
  float d = texture2D(tDepth, vUv).x;
  if (aoOn > 0.0) {
    float z0 = d, sum = 0.0, wsum = 0.0;
    for (int x = -1; x <= 2; x++) for (int y = -1; y <= 2; y++) {
      vec2 o = (vec2(float(x), float(y)) - 0.5) * aoTexel;
      float w = 1.0 / (1e-4 + abs(texture2D(tDepth, vUv + o).x - z0) * 400.0);
      sum += texture2D(tAo, vUv + o).r * w; wsum += w;
    }
    col *= mix(1.0, sum / wsum, aoOn);
  }
  if (fogOn > 0.0) {
    vec3 C = camWorld[3].xyz;
    vec3 Pw = worldAt(vUv, min(d, 0.99999));
    vec3 dir = normalize(Pw - C);
    float L = min(length(Pw - C), fogFar);
    // past everything drawn, a ray that falls meets the floor's plane as if the floor went on, so the fog shows no edge
    // where the shadow catcher ends
    if (d >= 1.0) L = dir.y < -1e-3 ? min(fogFar, (fogBase - C.y) / dir.y) : fogFar;
    float stepL = L / float(steps);
    float jit = fract(52.9829189 * fract(dot(gl_FragCoord.xy, vec2(0.06711056, 0.00583715))));
    float mu = dot(dir, sunDir);
    float phase = 0.0795775 * (1.0 - 0.36) / pow(1.36 - 1.2 * mu, 1.5);
    float T = 1.0; vec3 inS = vec3(0.0);
    for (int i = 0; i < 24; i++) {
      if (i >= steps) break;
      vec3 p = C + dir * (float(i) + jit) * stepL;
      float h = max(p.y - fogBase, 0.0);
      float dens = fogDensity * exp(-h / fogHeight) * (0.55 + 0.9 * noise3(p * fogFreq + vec3(time * 0.05, 0.0, time * 0.03)));
      float lit = 1.0;
      if (shadowOn > 0.0) {
        vec4 sc = shadowMatrix * vec4(p, 1.0); sc.xyz /= sc.w;
        if (sc.x > 0.0 && sc.x < 1.0 && sc.y > 0.0 && sc.y < 1.0 && sc.z < 1.0) lit = texture(tShadow, vec3(sc.xy, sc.z - 0.002));
      }
      float a = dens * stepL;
      inS += T * a * (fogColor * 0.6 + sunColor * phase * 4.0 * lit);
      T *= exp(-a);
    }
    col = col * T + inS * fogOn;
  }
  gl_FragColor = vec4(col, 1.0);
}`;
// the mirror floor: the mirrored view, blended faintly over the shadow catcher, darker where it fades out
const MIRROR_FRAG = `
uniform sampler2D tMirror;
uniform float strength;
varying vec4 vMirror;
varying vec2 vUv;
void main() {
  vec3 m = texture2DProj(tMirror, vMirror).rgb;
  float edge = smoothstep(0.5, 0.2, length(vUv - 0.5));
  gl_FragColor = vec4(m, strength * edge);
}`;
// the mirror floor's vertex shader: each point's place in the mirrored camera's picture
const MIRROR_VERT = `
uniform mat4 textureMatrix;
varying vec4 vMirror;
varying vec2 vUv;
void main() { vUv = uv; vMirror = textureMatrix * modelMatrix * vec4(position, 1.0); gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`;

/** The realism effects for one 3D view. See the head of this file. */
export function createRealism(o) {
  const { THREE, renderer, scene, camera, sun } = o;
  const on = Object.fromEntries(EFFECTS.map((e) => [e, false]));
  let device = 'pc';
  // the uniforms every patched material shares: the switches, the sun's colour and the time
  const U = {
    rkOn: { value: new THREE.Vector4() }, rkOn2: { value: new THREE.Vector4(0, 0, 0, -1e9) },
    rkRim: { value: new THREE.Color(0.35, 0.42, 0.55) }, rkSss: { value: new THREE.Color(1.0, 0.45, 0.32) }, rkSun: { value: new THREE.Color(1, 1, 1) },
  };
  const patched = new Map();   // material -> { onBeforeCompile, customProgramCacheKey, kind }
  const before = { toneMapping: renderer.toneMapping, exposure: renderer.toneMappingExposure, radius: sun.shadow.radius };
  let quality = 2, frames = [], t = 0;
  let size = new THREE.Vector2();

  // ---- the surfaces ----
  /** How much of each surface effect a material takes, by where it sits and what it is called. */
  function kindOf(mesh, mat) {
    const name = (mesh.name || '') + ' ' + (mat.name || '');
    // land first: in the Lands door the land itself is the open piece
    let up = mesh, inLand = false;
    while (up) { if (LAND_PARTS.test(up.name || '')) { inLand = true; } up = up.parent; }
    const thin = THIN.test(name) ? 1 : 0;
    // land takes no rim: a field of thin grass blades, all edge on, would turn white
    if (inLand) return { noise: mesh.name === 'ground' ? 1 : 0.5, sss: thin * 0.5, caustics: 1, rim: 0, freq: 0.35 };
    return { noise: mat.map ? 0.15 : 0.6, sss: thin, caustics: 1, rim: 1, freq: 6 / Math.max(0.05, radius()) };
  }
  /** Adds the surface effects to one standard material, once: uniforms switch them from then on. */
  function patch(mesh, mat) {
    if (!mat || !mat.isMeshStandardMaterial || patched.has(mat) || mat.userData.noRealism) return;
    const prev = { onBeforeCompile: mat.onBeforeCompile, customProgramCacheKey: mat.customProgramCacheKey };
    const k = kindOf(mesh, mat);
    const own = { rkKind: { value: new THREE.Vector4(k.noise, k.sss, k.caustics, k.rim) }, rkFreq: { value: k.freq }, rkBump: { value: 0.002 / Math.max(1e-3, k.freq / 6) } };
    const key = prev.customProgramCacheKey === THREE.Material.prototype.customProgramCacheKey ? String(prev.onBeforeCompile) : prev.customProgramCacheKey.call(mat);
    mat.onBeforeCompile = function (shader, r) {
      prev.onBeforeCompile.call(this, shader, r);
      Object.assign(shader.uniforms, U, own);
      shader.vertexShader = shader.vertexShader.replace('#include <common>', '#include <common>' + VERT_PARS).replace('#include <project_vertex>', '#include <project_vertex>' + VERT_MAIN);
      let f = shader.fragmentShader.replace('#include <common>', '#include <common>' + FRAG_PARS);
      for (const [at, add] of FRAG_AT) f = f.replace(at, at + add);
      shader.fragmentShader = f;
    };
    mat.customProgramCacheKey = () => key + '|realism1';
    mat.needsUpdate = true;
    patched.set(mat, { prev, own });
  }
  /** Patches every standard material in the view that is not patched yet. */
  function patchAll() {
    scene.traverse((x) => { if (!x.isMesh || !x.visible) { return; } for (const m of [].concat(x.material)) patch(x, m); });
  }
  /** Gives every patched material back its own shader. */
  function unpatchAll() {
    for (const [mat, p] of patched) { mat.onBeforeCompile = p.prev.onBeforeCompile; mat.customProgramCacheKey = p.prev.customProgramCacheKey; mat.needsUpdate = true; }
    patched.clear();
  }

  // ---- what the view holds ----
  /** The open piece's radius in metres, or the land's half size when land is open. */
  function radius() {
    const ground = scene.getObjectByName('ground');
    if (ground && ground.visible) { const b = new THREE.Box3().setFromObject(ground); return Math.max(1, b.getSize(new THREE.Vector3()).length() / 2); }
    const model = o.model && o.model();
    if (!model) return 1;
    const b = new THREE.Box3().setFromObject(model);
    return b.isEmpty() ? 1 : Math.max(0.05, b.getSize(new THREE.Vector3()).length() / 2);
  }
  /** The facts auto() decides by: water, land, glow, thin parts, mostly metal, night, weather fog. */
  function facts() {
    const water = scene.getObjectByName('water'), ground = scene.getObjectByName('ground');
    let glow = false, thin = false, metal = 0, all = 0;
    const model = (o.model && o.model()) || scene;
    model.traverse((x) => {
      if (!x.isMesh) return;
      for (const m of [].concat(x.material)) {
        if (!m) continue;
        all++;
        if (m.emissive && (m.emissiveMap || m.emissive.r + m.emissive.g + m.emissive.b > 0.15) && m.emissiveIntensity > 0) glow = true;
        if (THIN.test((x.name || '') + ' ' + (m.name || ''))) thin = true;
        if (m.metalness > 0.5) metal++;
      }
    });
    const it = o.piece && o.piece();
    if (it && /character|creature|cast|hero|bestiary|plant|tree/i.test(String(it.kind) + ' ' + String(it.category))) thin = true;
    return { water: !!(water && water.visible), land: !!(ground && ground.visible), glow, thin, metal: all > 0 && metal / all > 0.3, night: !!(o.night && o.night()), fogged: !!scene.fog };
  }

  // ---- the screen passes ----
  let post = null;
  /** Makes the post targets and passes the first time a screen effect turns on. */
  function makePost() {
    if (post) return post;
    const rt = (opts) => new THREE.WebGLRenderTarget(1, 1, { type: THREE.HalfFloatType, ...opts });
    const sceneRt = rt({ samples: 4 });
    sceneRt.depthTexture = new THREE.DepthTexture(1, 1); sceneRt.depthTexture.type = THREE.UnsignedIntType;
    const aoRt = rt({ type: THREE.UnsignedByteType }), compRt = rt();
    const kernel = [];
    for (let i = 0; i < 16; i++) {
      const v = new THREE.Vector3(Math.random() * 2 - 1, Math.random() * 2 - 1, Math.random()).normalize();
      const s = i / 16; v.multiplyScalar((0.1 + 0.9 * s * s) * (0.5 + Math.random() * 0.5)); kernel.push(v);
    }
    const aoMat = new THREE.ShaderMaterial({
      vertexShader: QUAD_VERT, fragmentShader: AO_FRAG, depthTest: false, depthWrite: false,
      uniforms: { tDepth: { value: null }, proj: { value: new THREE.Matrix4() }, projInv: { value: new THREE.Matrix4() }, texel: { value: new THREE.Vector2() }, kernel: { value: kernel }, samples: { value: 16 }, radius: { value: 0.1 } },
    });
    const compMat = new THREE.ShaderMaterial({
      vertexShader: QUAD_VERT, fragmentShader: COMP_FRAG, depthTest: false, depthWrite: false,
      uniforms: {
        tColor: { value: null }, tDepth: { value: null }, tAo: { value: null }, tShadow: { value: null }, projInv: { value: new THREE.Matrix4() }, camWorld: { value: new THREE.Matrix4() },
        shadowMatrix: { value: new THREE.Matrix4() }, aoTexel: { value: new THREE.Vector2() }, aoOn: { value: 0 }, fogOn: { value: 0 }, shadowOn: { value: 0 }, steps: { value: 16 },
        fogDensity: { value: 0.01 }, fogHeight: { value: 1 }, fogBase: { value: 0 }, fogFar: { value: 100 }, fogFreq: { value: 1 }, time: { value: 0 },
        fogColor: { value: new THREE.Color() }, sunColor: { value: new THREE.Color() }, sunDir: { value: new THREE.Vector3() },
      },
    });
    const quad = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), aoMat); quad.frustumCulled = false;
    const qcam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
    const bloom = new THREE.UnrealBloomPass(new THREE.Vector2(256, 256), 0.55, 0.4, 0.88);
    const out = new THREE.OutputPass(); out.renderToScreen = true;
    // a 1 by 1 depth target with a compare function: a shadow sampler must always be bound to one, or WebGL refuses the
    // draw, so the fog pass reads this when the sun has no shadow map
    const noShadow = new THREE.WebGLRenderTarget(1, 1);
    noShadow.depthTexture = new THREE.DepthTexture(1, 1); noShadow.depthTexture.compareFunction = THREE.LessEqualCompare;
    noShadow.depthTexture.minFilter = THREE.LinearFilter; noShadow.depthTexture.magFilter = THREE.LinearFilter;
    const was = renderer.getRenderTarget(); renderer.setRenderTarget(noShadow); renderer.clear(); renderer.setRenderTarget(was);
    post = { sceneRt, aoRt, compRt, aoMat, compMat, quad, qcam, bloom, out, noShadow, w: 0, h: 0 };
    return post;
  }
  /** Sizes the post targets to the canvas, smaller when the governor stepped down. */
  function fit() {
    renderer.getDrawingBufferSize(size);
    const scale = quality >= 1 ? 1 : 0.75, w = Math.max(1, Math.round(size.x * scale)), h = Math.max(1, Math.round(size.y * scale));
    if (post.w === w && post.h === h) return;
    post.w = w; post.h = h;
    post.sceneRt.setSize(w, h); post.compRt.setSize(w, h); post.aoRt.setSize(Math.max(1, w >> 1), Math.max(1, h >> 1)); post.bloom.setSize(w, h);
  }
  /** Draws one full screen pass into a target. */
  function pass(mat, target) { post.quad.material = mat; renderer.setRenderTarget(target); renderer.render(post.quad, post.qcam); }

  // ---- the mirror floor ----
  let mirror = null;
  /** The mirror floor under the piece, on the shadow catcher's plane, made the first time Reflections turns on. */
  function makeMirror() {
    if (mirror) return mirror;
    const rt = new THREE.WebGLRenderTarget(512, 512, { type: THREE.HalfFloatType });
    const mat = new THREE.ShaderMaterial({ vertexShader: MIRROR_VERT, fragmentShader: MIRROR_FRAG, transparent: true, depthWrite: false, uniforms: { tMirror: { value: rt.texture }, strength: { value: 0.32 }, textureMatrix: { value: new THREE.Matrix4() } } });
    const mesh = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), mat); mesh.rotation.x = -Math.PI / 2; mesh.name = 'realism-mirror'; mesh.renderOrder = -0.5; mesh.userData.noRealism = true;
    const cam = new THREE.PerspectiveCamera();
    const plane = new THREE.Plane(), clip = new THREE.Vector4(), q = new THREE.Vector4(), n = new THREE.Vector3(0, 1, 0);
    const at = new THREE.Vector3(), eye = new THREE.Vector3(), look = new THREE.Vector3(), tgt = new THREE.Vector3(), rot = new THREE.Matrix4();
    // the mirrored camera and its oblique near plane on the floor, after three.js's Reflector (MIT)
    mesh.onBeforeRender = (r, sc, viewCam) => {
      at.setFromMatrixPosition(mesh.matrixWorld); eye.setFromMatrixPosition(viewCam.matrixWorld);
      if (eye.y < at.y) return;
      rot.extractRotation(viewCam.matrixWorld); look.set(0, 0, -1).applyMatrix4(rot).add(eye);
      cam.position.copy(eye).sub(at).reflect(n).negate().add(at);
      tgt.copy(at).sub(look).reflect(n).negate().add(at);
      cam.up.set(0, 1, 0).applyMatrix4(rot).reflect(n); cam.lookAt(tgt);
      cam.far = viewCam.far; cam.updateMatrixWorld(); cam.projectionMatrix.copy(viewCam.projectionMatrix);
      mat.uniforms.textureMatrix.value.set(0.5, 0, 0, 0.5, 0, 0.5, 0, 0.5, 0, 0, 0.5, 0.5, 0, 0, 0, 1).multiply(cam.projectionMatrix).multiply(cam.matrixWorldInverse);
      plane.setFromNormalAndCoplanarPoint(n, at).applyMatrix4(cam.matrixWorldInverse);
      clip.set(plane.normal.x, plane.normal.y, plane.normal.z, plane.constant);
      const pm = cam.projectionMatrix.elements;
      q.set((Math.sign(clip.x) + pm[8]) / pm[0], (Math.sign(clip.y) + pm[9]) / pm[5], -1, (1 + pm[10]) / pm[14]);
      clip.multiplyScalar(2 / clip.dot(q));
      pm[2] = clip.x; pm[6] = clip.y; pm[10] = clip.z + 1; pm[14] = clip.w;
      const was = r.getRenderTarget(), sh = r.shadowMap.autoUpdate;
      mesh.visible = false; r.shadowMap.autoUpdate = false;
      r.setRenderTarget(rt); r.clear(); r.render(sc, cam);
      mesh.visible = true; r.shadowMap.autoUpdate = sh; r.setRenderTarget(was);
    };
    mirror = { mesh, rt, mat };
    return mirror;
  }
  /** Shows the mirror floor where the catcher is (no land), and the land's water mirror where there is water. */
  function placeMirror() {
    const water = scene.getObjectByName('water');
    if (water && water.material && water.material.uniforms && water.material.uniforms.useMirror) {
      if (water.userData.rkMirror === undefined) water.userData.rkMirror = water.material.uniforms.useMirror.value;
      water.material.uniforms.useMirror.value = on.reflect ? water.userData.rkMirror : 0;
    }
    const want = on.reflect && !(scene.getObjectByName('ground') || {}).visible && o.catcher && o.catcher.parent;
    if (!want) { if (mirror && mirror.mesh.parent) { mirror.mesh.parent.remove(mirror.mesh); } return; }
    const m = makeMirror();
    if (m.mesh.parent !== o.catcher.parent) o.catcher.parent.add(m.mesh);
    m.mesh.position.copy(o.catcher.position); m.mesh.position.y += 1e-3;
    m.mesh.scale.copy(o.catcher.scale);
  }

  // ---- the switches ----
  /** Sets the uniforms and renderer settings to the switches. */
  function apply() {
    U.rkOn.value.set(on.noise ? 1 : 0, on.normal ? 1 : 0, on.roughness ? 1 : 0, on.rim ? 1 : 0);
    U.rkOn2.value.x = on.sss ? 1 : 0; U.rkOn2.value.y = on.caustics ? 1 : 0;
    const water = scene.getObjectByName('water');
    U.rkOn2.value.w = water && water.visible ? water.position.y : -1e9;
    const tone = on.aces ? THREE.ACESFilmicToneMapping : before.toneMapping;
    if (renderer.toneMapping !== tone) { renderer.toneMapping = tone; renderer.toneMappingExposure = on.aces ? 1.15 : before.exposure; }
    sun.shadow.radius = on.shadows ? 5 : before.radius;
    placeMirror();
    if (EFFECTS.some((e) => on[e] && !['aces', 'shadows', 'reflect', 'ao', 'fog', 'bloom'].includes(e))) patchAll();
  }
  /** Turns one effect on or off; one past the device's budget stays off. Answers whether it is now on. */
  function set(name, want) {
    if (!EFFECTS.includes(name)) return false;
    on[name] = !!want && (BUDGETS[device] || BUDGETS.pc).includes(name);
    apply();
    return on[name];
  }
  /** Turns on the effects that fit the view on this device and turns the rest off. Answers the list. */
  function auto() {
    const fits = fitsFor(facts(), device);
    for (const e of EFFECTS) on[e] = fits.includes(e);
    apply();
    return fits;
  }
  /** The device the view is sized for: 'pc', 'phone' or 'slow'; effects past its budget go off. */
  function setDevice(d) {
    device = BUDGETS[d] ? d : 'pc';
    for (const e of EFFECTS) if (!BUDGETS[device].includes(e)) on[e] = false;
    apply();
  }

  // ---- drawing ----
  /** Draws the view through the screen effects when any is on; answers false when the plain draw should run. */
  function draw() {
    if (SCREEN.every((e) => !on[e])) {
      if (EFFECTS.some((e) => on[e] && ['noise', 'normal', 'roughness', 'rim', 'sss', 'caustics'].includes(e))) patchAll();
      return false;
    }
    patchAll();
    makePost(); fit();
    const P = post, r = radius();
    U.rkSun.value.copy(sun.color).multiplyScalar(sun.intensity);
    const was = renderer.getRenderTarget();
    renderer.setRenderTarget(P.sceneRt); renderer.clear(); renderer.render(scene, camera);
    camera.updateMatrixWorld();
    if (on.ao) {
      const u = P.aoMat.uniforms;
      u.tDepth.value = P.sceneRt.depthTexture; u.proj.value.copy(camera.projectionMatrix); u.projInv.value.copy(camera.projectionMatrixInverse);
      u.texel.value.set(1 / P.aoRt.width, 1 / P.aoRt.height); u.samples.value = quality >= 2 ? 16 : 8; u.radius.value = Math.min(r * 0.08, 2.5);
      pass(P.aoMat, P.aoRt);
    }
    const c = P.compMat.uniforms;
    c.tColor.value = P.sceneRt.texture; c.tDepth.value = P.sceneRt.depthTexture; c.tAo.value = P.aoRt.texture;
    c.projInv.value.copy(camera.projectionMatrixInverse); c.camWorld.value.copy(camera.matrixWorld);
    c.aoTexel.value.set(1 / P.aoRt.width, 1 / P.aoRt.height); c.aoOn.value = on.ao ? 0.85 : 0;
    c.fogOn.value = on.fog ? 1 : 0;
    const shadowMap = on.fog && sun.castShadow && renderer.shadowMap.enabled && sun.shadow.map && sun.shadow.map.depthTexture;
    c.shadowOn.value = shadowMap ? 1 : 0;
    c.tShadow.value = shadowMap ? sun.shadow.map.depthTexture : P.noShadow.depthTexture;
    if (shadowMap) c.shadowMatrix.value.copy(sun.shadow.matrix);
    if (on.fog) {
      const land = (scene.getObjectByName('ground') || {}).visible;
      const fogR = land ? r : r * 6, catcherY = o.catcher ? o.catcher.position.y : 0;
      c.fogDensity.value = 0.25 / fogR; c.fogHeight.value = fogR * (land ? 0.06 : 0.18); c.fogBase.value = land ? 0 : catcherY; c.fogFar.value = fogR * 2.2;
      c.fogFreq.value = 3 / fogR; c.steps.value = quality >= 2 ? 16 : 8; c.time.value = t;
      c.fogColor.value.copy(scene.fog ? scene.fog.color : new THREE.Color(0.6, 0.66, 0.74));
      c.sunColor.value.copy(sun.color).multiplyScalar(sun.intensity * 0.25);
      c.sunDir.value.copy(sun.position).sub(sun.target.position).normalize();
    }
    pass(P.compMat, P.compRt);
    if (on.bloom) P.bloom.render(renderer, null, P.compRt, 0, false);
    P.out.render(renderer, null, P.compRt);
    renderer.setRenderTarget(was);
    return true;
  }
  /** Each frame while the view moves: the time for caustics and fog, and the governor's frame count. */
  function tick(now, dt) {
    t = now;
    U.rkOn2.value.z = o.reduce ? 0 : now;
    if (!(dt > 0) || SCREEN.every((e) => !on[e])) return;
    frames.push(dt * 1000);
    if (frames.length < GOVERN_FRAMES) return;
    const mid = frames.sort((a, b) => a - b)[frames.length >> 1];
    frames = [];
    if (mid > SLOW_FRAME_MS && quality > 0) quality--;
  }
  /** Whether the effects themselves move: caustics ripple and fog drifts unless motion is reduced. */
  function moving() { return !o.reduce && (on.caustics || on.fog); }
  /** Lets the post targets follow the canvas's size on the next draw. */
  function resize() { if (post) post.w = 0; }
  /** What is on, the device and the quality step, for the studio's check. */
  function state() { return { on: EFFECTS.filter((e) => on[e]), device, quality, patched: patched.size }; }
  /** Turns everything off and gives back every material, setting and target. */
  function dispose() {
    for (const e of EFFECTS) on[e] = false;
    apply(); unpatchAll();
    renderer.toneMapping = before.toneMapping; renderer.toneMappingExposure = before.exposure; sun.shadow.radius = before.radius;
    if (post) { post.sceneRt.dispose(); post.aoRt.dispose(); post.compRt.dispose(); post.aoMat.dispose(); post.compMat.dispose(); post.quad.geometry.dispose(); post.bloom.dispose(); post.out.dispose(); post.noShadow.dispose(); post = null; }
    if (mirror) { if (mirror.mesh.parent) { mirror.mesh.parent.remove(mirror.mesh); } mirror.rt.dispose(); mirror.mat.dispose(); mirror.mesh.geometry.dispose(); mirror = null; }
  }

  return {
    EFFECTS, BUDGETS, LABELS, set, auto, setDevice, draw, tick, moving, resize, state, dispose, facts,
    get: (name) => !!on[name], device: () => device, fits: () => fitsFor(facts(), device),
  };
}

/**
 * Wires the Realism bar (#btn-real, #real-device, #real-list, #real-says) to one realism: a switch for each effect,
 * the button that turns on what fits, the device box, and the canvas's data-realism and data-real-device for checks.
 * Returns { paint(), follow() }: paint() shows the switches as the view has them, follow() picks again for a newly
 * opened piece or land while Realism is on. With no realism (no WebGL) the bar is greyed and both do nothing.
 */
export function bindRealismBar(realism, { doc, canvas, redraw }) {
  const $ = (id) => doc.getElementById(id);
  const boxes = {};
  const isOn = () => $('btn-real').getAttribute('aria-pressed') === 'true';
  if (!realism) {
    $('btn-real').disabled = true; $('real-device').disabled = true;
    return { paint() {}, follow() {} };
  }
  /** Shows each effect's switch as the view has it, and greys the ones past the device's budget. */
  function paint() {
    const budget = BUDGETS[realism.device()];
    for (const e of EFFECTS) { boxes[e].checked = realism.get(e); boxes[e].disabled = !budget.includes(e); }
    const st = realism.state();
    canvas.dataset.realism = st.on.join(' ');
    canvas.dataset.realDevice = st.device;
    const lighter = st.on.length && st.quality < 2 ? ', drawn lighter to stay smooth' : '';
    $('real-says').textContent = (st.on.length ? st.on.length + ' of 12 on' : 'off') + lighter;
  }
  /** A newly opened piece or land: with Realism on, the fitting effects are chosen again for what is now in view. */
  function follow() { if (isOn()) { realism.auto(); paint(); redraw(); } }
  for (const e of EFFECTS) {
    const lab = doc.createElement('label'), box = doc.createElement('input');
    lab.className = 'a3d-real-item'; box.type = 'checkbox'; box.dataset.effect = e;
    box.addEventListener('change', () => { realism.set(e, box.checked); paint(); redraw(); });
    lab.append(box, doc.createTextNode(' ' + LABELS[e]));
    $('real-list').appendChild(lab); boxes[e] = box;
  }
  $('btn-real').addEventListener('click', () => {
    const want = !isOn();
    $('btn-real').setAttribute('aria-pressed', String(want));
    if (want) realism.auto(); else for (const e of EFFECTS) realism.set(e, false);
    paint(); redraw();
  });
  $('real-device').addEventListener('change', (ev) => { realism.setDevice(ev.target.value); if (isOn()) { realism.auto(); } paint(); redraw(); });
  paint();
  return { paint, follow };
}
