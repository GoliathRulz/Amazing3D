import { triDist } from './glbread.mjs';

export const FLUID_NAME =
    /blood|ooze|slime|drool|drip|goo|spit|smoke|steam|mist|liquid|puddle|ichor|lava|magma|splash|spill/i,
  LIVE_FLUID = /(?:^|_)fluid-[a-z]+[_-]/i,
  LIVE_DRIP = /(?:^|_)(?:drip|drool|goo)[a-z]*\d*(?:[._]?[LR])?$/i,
  EYE_OUT = 0.4,
  EYE_OUT_COMPOUND = 0.8,
  EYE = /eye/i,
  NOT_EYE = /lid|brow|lash|shine|socket|iris|pupil|glint|cornea|sclera|eyeshine/i,
  FIRE = /fire(?!fl(y|ies)|proof|place|wood|work)|flame|blaze/i,
  EYE_BONE = /^eye(?:ball|(?:[._-]?(?:[LR]|left|right|\d))*$)/i;
export const NOT_LIMB = new RegExp(
  'hand claw finger paw chand hold thorn fur ice trim vamb elbow ring band core edge cuff plate rivet crack spike gold feather wing membrane bell chain lantern charm pendant'.replaceAll(
    ' ',
    '|',
  ),
  'i',
);
function riddenBone(acc, par, sk, p) {
  let r = null;
  if (!p.skinned) {
    for (let q = p.ni; q !== undefined; q = par[q])
      if (sk.joints.includes(q)) {
        r = q;
        break;
      }
  } else if (p.pr.attributes.JOINTS_0 !== undefined) {
    const J = acc(p.pr.attributes.JOINTS_0),
      Wt = acc(p.pr.attributes.WEIGHTS_0),
      cnt = {};
    for (let v = 0; v < J.length; v++) if (Wt[v] > 0.5) cnt[J[v]] = (cnt[J[v]] || 0) + 1;
    const top = Object.entries(cnt).sort((a, b) => b[1] - a[1])[0];
    if (top) r = sk.joints[+top[0]];
  }
  return r;
}
export function boneUnder({ acc, par, sk, jp, p, c }) {
  let r = riddenBone(acc, par, sk, p),
    least = Infinity;
  if (r !== null) return r;
  jp.forEach((q, k) => {
    const d = (q[0] - c[0]) ** 2 + (q[1] - c[1]) ** 2 + (q[2] - c[2]) ** 2;
    if (d < least) {
      least = d;
      r = sk.joints[k];
    }
  });
  return r;
}
export function placedPart({ json, acc, nm, parts, lo, hi, n, ni, M, pr }) {
  const at = pr.attributes || {};
  if (at.POSITION === undefined) return { lo, hi };
  let P = acc(at.POSITION);
  if (M)
    P = Float64Array.from({ length: P.length }, (_, k) => {
      const v = k - (k % 3);
      return M[k % 3] * P[v] + M[4 + (k % 3)] * P[v + 1] + M[8 + (k % 3)] * P[v + 2] + M[12 + (k % 3)];
    });
  const b = [Infinity, Infinity, Infinity, -Infinity, -Infinity, -Infinity];
  for (let v = 0; v < P.length; v += 3)
    for (let k = 0; k < 3; k++) {
      b[k] = Math.min(b[k], P[v + k]);
      b[3 + k] = Math.max(b[3 + k], P[v + k]);
    }
  lo = Math.min(lo, b[1]);
  hi = Math.max(hi, b[4]);
  const mat = (json.materials || [])[pr.material] || {},
    pbr = mat.pbrMetallicRoughness || {};
  let N_ = null;
  if (at.NORMAL !== undefined) {
    const n0 = acc(at.NORMAL);
    N_ = !M
      ? n0
      : Float64Array.from({ length: n0.length }, (_, k) => {
          const v = k - (k % 3);
          return M[k % 3] * n0[v] + M[4 + (k % 3)] * n0[v + 1] + M[8 + (k % 3)] * n0[v + 2];
        });
  }
  parts.push({
    ni,
    name: nm(ni),
    P,
    N: N_,
    b,
    size: Math.max(b[3] - b[0], b[4] - b[1], b[5] - b[2]),
    skinned: n.skin !== undefined,
    pr,
    plain: !pbr.baseColorTexture && !mat.emissiveTexture && at.COLOR_0 === undefined,
    mat: mat.name || '',
    glow: Math.max(...(mat.emissiveFactor || [0])) > 0.2,
    clear: mat.alphaMode === 'BLEND',
  });
  return { lo, hi };
}
export function stillParts(F, info, parts, flat) {
  if (flat.length) {
    const by = {};
    for (const p of flat) by[p.name] = (by[p.name] || 0) + 1;
    info.flatParts = flat.length;
    F(
      'S140',
      flat.length +
        ' parts are one flat colour with no texture: ' +
        Object.entries(by)
          .slice(0, 12)
          .map(([k, c]) => k + (c > 1 ? ' x' + c : ''))
          .join(', ') +
        (Object.keys(by).length > 12 ? ', ...' : '') +
        ' (texture that makes sense, never a toy; tools/flatcheck.py also finds parts painted flat)',
    );
  }
  const fire = parts.filter(
    (p) =>
      FIRE.test(p.name) &&
      !/(^|_)fire[_-]/i.test(p.name) &&
      !/fireplace|firepit|brazier|bowl|torch_?handle/i.test(p.name),
  );
  if (fire.length)
    F(
      'S142',
      fire.length +
        ' fire parts are built as solids (' +
        [...new Set(fire.map((p) => p.name))].slice(0, 8).join(', ') +
        '): name each fire_* so kit-moves draws it as live fire that flickers and trails in the wind of its motion (L278), never cones',
    );
  const liquid = parts.filter(
    (p) =>
      FLUID_NAME.test(p.name) && !LIVE_FLUID.test(p.name) && !LIVE_DRIP.test(p.name) && !/^(body|skin)$/i.test(p.name),
  );
  if (liquid.length)
    F(
      'S143',
      liquid.length +
        ' fluid parts stand still (' +
        [...new Set(liquid.map((p) => p.name.replace(/_\d+([._]?[LR])?$/, '')))].slice(0, 8).join(', ') +
        '): name each fluid-<kind>_* (slime, ooze, drool, blood, water, lava, smoke) so it hangs, drips, spills, splashes and trails (kit-moves FLUIDS), never dried paint',
    );
}
function jawPoint({ sk7, hs7, jawK, hb, skinOnJaw, p, J, Wt, v, bk }) {
  for (let k = 1; k < 4; k++) if (Wt[4 * v + k] > Wt[4 * v + bk]) bk = k;
  const jt = sk7.joints[J[4 * v + bk]];
  if (hs7.has(jt))
    for (let k = 0; k < 3; k++) {
      hb[k] = Math.min(hb[k], p.P[3 * v + k]);
      hb[3 + k] = Math.max(hb[3 + k], p.P[3 * v + k]);
    }
  if (jawK >= 0)
    for (let k = 0; k < 4; k++)
      if (J[4 * v + k] === jawK && Wt[4 * v + k] > 0.2) {
        skinOnJaw++;
        break;
      }
  return skinOnJaw;
}
export function countJawSkin({ acc, sk7, hs7, jawK, MOUTH, hb, skinOnJaw, p }) {
  if (!p.skinned || MOUTH.test(p.name) || p.pr.attributes.JOINTS_0 === undefined) return skinOnJaw;
  const J = acc(p.pr.attributes.JOINTS_0),
    Wt = acc(p.pr.attributes.WEIGHTS_0);
  for (let v = 0; v < p.P.length / 3; v++) {
    let bk = 0;
    skinOnJaw = jawPoint({ sk7, hs7, jawK, hb, skinOnJaw, p, J, Wt, v, bk });
  }
  return skinOnJaw;
}
export function lidMouth(F, opts, say7, jawJ) {
  const lid7 = opts.mouth === 'lid' && jawJ !== undefined;
  if (opts.mouth === 'lid' && !opts.mouthWhy)
    F('S147', '"mouth": "lid" needs "mouth_why" in .meta.json: where the art opens the upper half' + say7);
  return lid7;
}
function lidHalves({ json, jaw7, rides7, LOWER, UPPER, mouth, bad, home }) {
  for (const p of mouth) {
    const c = [0, 1, 2].map((k) => (p.b[k] + p.b[3 + k]) / 2),
      r = rides7(p, c),
      rn = (json.nodes[r] || {}).name || '?',
      base = p.name.replace(/_\d+([._]?[LR])?$/, '');
    if (!home.has(r)) {
      bad.off.push(base + ' on ' + rn);
      continue;
    }
    if (UPPER.test(p.name) && !LOWER.test(p.name) && !jaw7.has(r)) bad.wrong.push(base + ' (upper) off the lid');
    else if (LOWER.test(p.name) && jaw7.has(r)) bad.wrong.push(base + ' (lower) on the lid');
  }
}
export function lidParts({ json, F, info, parts, say7, jaw7, rides7, MOUTH, LOWER, UPPER, mouth, bad, home, shell }) {
  for (const p of parts) {
    if (MOUTH.test(p.name) || EYE.test(p.name) || p.skinned) continue;
    const c = [0, 1, 2].map((k) => (p.b[k] + p.b[3 + k]) / 2);
    if (jaw7.has(rides7(p, c))) shell += p.P.length / 3;
  }
  lidHalves({ json, jaw7, rides7, LOWER, UPPER, mouth, bad, home });
  info.lidShell = shell;
  if (bad.off.length)
    F(
      'S147',
      'mouth parts ride a bone off the body the lid hinges on (' +
        [...new Set(bad.off)].slice(0, 6).join(', ') +
        ')' +
        say7,
    );
  if (bad.wrong.length)
    F(
      'S147',
      "a lid mouth's parts ride the wrong half (" +
        [...new Set(bad.wrong)].slice(0, 6).join(', ') +
        '): the upper ones go on the lid (the jaw bone), the lower ones on the body' +
        say7,
    );
  if (shell < 20) F('S147', 'the lid opens but no built shell rides it: the teeth part from a shut chest' + say7);
}
function lipOfPart(acc, jawK, MOUTH, lip, hx, cx, q) {
  if (!q.skinned || MOUTH.test(q.name) || EYE.test(q.name) || q.pr.attributes.JOINTS_0 === undefined) return lip;
  const J = acc(q.pr.attributes.JOINTS_0),
    Wt = acc(q.pr.attributes.WEIGHTS_0);
  for (let v = 0; v < q.P.length / 3; v++) {
    let on = false;
    for (let k = 0; k < 4; k++) if (J[4 * v + k] === jawK && Wt[4 * v + k] > 0.5) on = true;
    if (on && Math.abs(q.P[3 * v] - cx) < hx) lip = Math.max(lip, q.P[3 * v + 1]);
  }
  return lip;
}
function tongueUnderLip({ F, acc, parts, jawK, MOUTH, p, lip, hx, cx }) {
  for (const q of parts) {
    lip = lipOfPart(acc, jawK, MOUTH, lip, hx, cx, q);
  }
  if (Number.isFinite(lip) && p.b[4] > lip + 0.001)
    F(
      'S1141',
      'the tongue (' +
        p.name +
        ') stands ' +
        ((p.b[4] - lip) * 1000).toFixed(1) +
        ' mm above the lower lip: it lies on the lower jaw, never in the middle of the mouth (L1004)',
    );
}
function mouthBox(mouth, mb) {
  for (const p of mouth)
    for (let k = 0; k < 3; k++) {
      mb[k] = Math.min(mb[k], p.b[k]);
      mb[3 + k] = Math.max(mb[3 + k], p.b[3 + k]);
    }
}
function shutsOver({ sk7, hs7, jaw7, shutOver, mb, p, J, Wt }) {
  for (let v = 0; v < p.P.length / 3; v++) {
    let bk = 0;
    for (let k = 1; k < 4; k++) if (Wt[4 * v + k] > Wt[4 * v + bk]) bk = k;
    const jt = sk7.joints[J[4 * v + bk]];
    if (!hs7.has(jt) || jaw7.has(jt)) continue;
    if ([0, 1, 2].every((k) => p.P[3 * v + k] > mb[k] && p.P[3 * v + k] < mb[3 + k])) shutOver++;
  }
  return shutOver;
}
function shellAndShut({ acc, sk7, hs7, jaw7, rides7, MOUTH, shellOnJaw, shutOver, mb, p }) {
  if (MOUTH.test(p.name) || EYE.test(p.name)) return { shellOnJaw, shutOver };
  if (!p.skinned) {
    const c = [0, 1, 2].map((k) => (p.b[k] + p.b[3 + k]) / 2);
    if (jaw7.has(rides7(p, c))) shellOnJaw += p.P.length / 3;
    return { shellOnJaw, shutOver };
  }
  if (p.pr.attributes.JOINTS_0 === undefined) return { shellOnJaw, shutOver };
  const J = acc(p.pr.attributes.JOINTS_0),
    Wt = acc(p.pr.attributes.WEIGHTS_0);
  shutOver = shutsOver({ sk7, hs7, jaw7, shutOver, mb, p, J, Wt });
  return { shellOnJaw, shutOver };
}
export function tongueLow({ F, info, acc, parts, sk7, say7, hs7, jawJ, jawK, jaw7, rides7, MOUTH, mouth, skinOnJaw }) {
  if (jawK >= 0 && skinOnJaw >= 20)
    for (const p of mouth.filter((q) => /tongue/i.test(q.name))) {
      let lip = -Infinity;
      const hx = Math.max(0.004, (p.b[3] - p.b[0]) / 2),
        cx = (p.b[0] + p.b[3]) / 2;
      tongueUnderLip({ F, acc, parts, jawK, MOUTH, p, lip, hx, cx });
    }
  let shellOnJaw = 0,
    shutOver = 0;
  if (jawJ !== undefined && mouth.length && skinOnJaw < 20) {
    const mb = [Infinity, Infinity, Infinity, -Infinity, -Infinity, -Infinity];
    mouthBox(mouth, mb);
    for (const p of parts) {
      ({ shellOnJaw, shutOver } = shellAndShut({ acc, sk7, hs7, jaw7, rides7, MOUTH, shellOnJaw, shutOver, mb, p }));
    }
    info.jawShell = shellOnJaw;
    info.shutOverMouth = shutOver;
  }
  if (jawJ !== undefined && mouth.length && skinOnJaw < 20 && !(shellOnJaw >= 20 && shutOver === 0))
    F(
      'S147',
      'the jaw opens but only ' +
        skinOnJaw +
        ' points of skin move with it' +
        (shellOnJaw >= 20
          ? ' (its built shell does, but ' + shutOver + " points of the head's shut skin lie over the mouth)"
          : '') +
        ': the teeth part from a shut face (the skin round the mouth goes on the jaw)' +
        say7,
    );
}
function firstLimbBone(json, sk9, depth, r, Jt, Wt, seen) {
  for (let v = 0; v < Jt.length; v++) if (Wt[v] > 0.3) seen.add(sk9.joints[Jt[v]]);
  for (const j of seen)
    if (
      !/^(root|pelvis|hips?|spine|chest|neck|head|body|torso|skel)([_.\d]|$)/i.test((json.nodes[j] || {}).name || '') &&
      (r === null || depth(j) < depth(r))
    )
      r = j;
  return r;
}
function limbBone(json, acc, par, sk9, depth, p, r) {
  if (!p.skinned) {
    for (let q = p.ni; q !== undefined; q = par[q])
      if (sk9.joints.includes(q)) {
        r = q;
        break;
      }
  } else if (p.pr.attributes.JOINTS_0 !== undefined) {
    const Jt = acc(p.pr.attributes.JOINTS_0),
      Wt = acc(p.pr.attributes.WEIGHTS_0),
      seen = new Set();
    r = firstLimbBone(json, sk9, depth, r, Jt, Wt, seen);
  }
  return r;
}
function touchInCell({ parts, gap, pi, p, touch, x, y, z, a }) {
  if (a)
    for (let i = 0; i < a.length && !touch; i += 4)
      if (a[i] !== pi && parts[a[i]].name !== p.name && Math.hypot(a[i + 1] - x, a[i + 2] - y, a[i + 3] - z) <= gap)
        touch = true;
  return touch;
}
function touchesNear({ parts, gap, cell, grid, pi, p, touch, x, y, z }) {
  for (let dx = -1; dx <= 1 && !touch; dx++)
    for (let dy = -1; dy <= 1 && !touch; dy++)
      for (let dz = -1; dz <= 1 && !touch; dz++) {
        const a = grid.get(
          Math.floor(x / cell + dx) + ',' + Math.floor(y / cell + dy) + ',' + Math.floor(z / cell + dz),
        );
        touch = touchInCell({ parts, gap, pi, p, touch, x, y, z, a });
      }
  return touch;
}
export function limbTouches({ json, acc, par, parts, sk9, jp9, gap, cell, grid, out, depth, pi, p, r }) {
  r = limbBone(json, acc, par, sk9, depth, p, r);
  if (r === null || /wing/i.test((json.nodes[r] || {}).name || '')) return;
  const J = jp9[sk9.joints.indexOf(r)];
  let dj = Infinity,
    touch = false;
  for (let v = 0; v < p.P.length; v += 3) {
    dj = Math.min(dj, Math.hypot(p.P[v] - J[0], p.P[v + 1] - J[1], p.P[v + 2] - J[2]));
    if (!touch) {
      const [x, y, z] = [p.P[v], p.P[v + 1], p.P[v + 2]];
      touch = touchesNear({ parts, gap, cell, grid, pi, p, touch, x, y, z });
    }
  }
  const thick = Math.min(p.b[3] - p.b[0], p.b[4] - p.b[1], p.b[5] - p.b[2]);
  if (!touch) out.push(p.name + ' touches nothing');
  else if (!/^prop_/i.test(p.name) && dj > Math.max(2 * gap, 0.6 * thick))
    out.push(p.name + ' starts ' + dj.toFixed(3) + ' m from its joint "' + ((json.nodes[r] || {}).name || '') + '"');
}
function outOfPocket({ F, say8, pk, sl, it, through, below, m }) {
  for (let v = 0; v < it.P.length; v += 3) {
    if (it.P[v + 1] > pk.b[4]) continue;
    m++;
    if (it.P[v] < pk.b[0] - sl || it.P[v] > pk.b[3] + sl || it.P[v + 2] < pk.b[2] - sl || it.P[v + 2] > pk.b[5] + sl)
      through++;
    if (it.P[v + 1] < pk.b[1] - sl) below++;
  }
  if (through + below > 0.02 * Math.max(m, 1))
    F(
      'S148',
      '"' +
        it.name +
        '" goes through the pocket "' +
        pk.name +
        '" (' +
        through +
        ' points out through its walls, ' +
        below +
        ' under its bottom): what rides in a pocket stays inside it' +
        say8,
    );
}
function ridesInPocket(F, say8, pk, sl, it) {
  if (it === pk || /pocket|body|skin|apron|cloth|shirt|coat|vest|pants|trouser|skirt|dress|belt|strap/i.test(it.name))
    return true;
  let lowY = Infinity;
  for (let v = 1; v < it.P.length; v += 3) lowY = Math.min(lowY, it.P[v]);
  let inPk = 0,
    n = 0;
  for (let v = 0; v < it.P.length; v += 3)
    if (it.P[v + 1] < lowY + 0.1 * (it.b[4] - it.b[1]) + 1e-6) {
      n++;
      if (
        it.P[v] > pk.b[0] &&
        it.P[v] < pk.b[3] &&
        it.P[v + 2] > pk.b[2] - sl &&
        it.P[v + 2] < pk.b[5] + sl &&
        it.P[v + 1] > pk.b[1] - sl &&
        it.P[v + 1] < pk.b[4]
      )
        inPk++;
    }
  if (!n || inPk < 0.5 * n) return true;
  let through = 0,
    below = 0,
    m = 0;
  outOfPocket({ F, say8, pk, sl, it, through, below, m });
  return false;
}
export function pocketItem({ json, F, say8, rides8, pk, sl, rp, it }) {
  if (ridesInPocket(F, say8, pk, sl, it)) return;
  const ri = rides8(it);
  if (rp !== null && ri !== null && ri !== rp)
    F(
      'S148',
      '"' +
        it.name +
        '" rides "' +
        ((json.nodes[ri] || {}).name || '') +
        '", not the pocket\'s bone "' +
        ((json.nodes[rp] || {}).name || '') +
        '": a move pulls it out of the pocket or through it' +
        say8,
    );
}
export function nearerSkin(acc, c, d, h) {
  if (
    h.b[0] - c[0] > d ||
    c[0] - h.b[3] > d ||
    h.b[1] - c[1] > d ||
    c[1] - h.b[4] > d ||
    h.b[2] - c[2] > d ||
    c[2] - h.b[5] > d
  )
    return d;
  const I = h.pr.indices !== undefined ? acc(h.pr.indices) : null;
  if (I) {
    for (let t = 0; t + 2 < I.length; t += 3) {
      const dd = triDist(c, h.P, 3 * I[t], 3 * I[t + 1], 3 * I[t + 2]);
      if (dd < d) d = dd;
    }
  } else
    for (let v = 0; v < h.P.length; v += 3) {
      const dd = Math.sqrt((h.P[v] - c[0]) ** 2 + (h.P[v + 1] - c[1]) ** 2 + (h.P[v + 2] - c[2]) ** 2);
      if (dd < d) d = dd;
    }
  return d;
}
export function skinnedRide(acc, sk, e, rides) {
  const J = e.pr.attributes.JOINTS_0 !== undefined ? acc(e.pr.attributes.JOINTS_0) : null,
    Wt = J ? acc(e.pr.attributes.WEIGHTS_0) : null;
  if (J) {
    const cnt = {};
    for (let v = 0; v < J.length; v++) if (Wt[v] > 0.5) cnt[J[v]] = (cnt[J[v]] || 0) + 1;
    const top = Object.entries(cnt).sort((a, b) => b[1] - a[1])[0];
    if (top) rides = sk.joints[+top[0]];
  }
  return rides;
}
function skinNear(holders, c, r) {
  const out = [];
  for (const h of holders) {
    if (!h.N) continue;
    for (let v = 0; v < h.P.length; v += 3) {
      const dd = Math.sqrt((h.P[v] - c[0]) ** 2 + (h.P[v + 1] - c[1]) ** 2 + (h.P[v + 2] - c[2]) ** 2);
      if (dd < 1.05 * r || dd > 2 * r) continue;
      out.push([h.P[v], h.P[v + 1], h.P[v + 2], h.N[v], h.N[v + 1], h.N[v + 2]]);
    }
  }
  return out;
}
export function faceRound(holders, c, r, n, q, nn) {
  const near = skinNear(holders, c, r),
    way = [0, 0, 0];
  for (const p of near) for (let k = 0; k < 3; k++) way[k] += p[3 + k];
  for (const p of near) {
    if (p[3] * way[0] + p[4] * way[1] + p[5] * way[2] < 0) continue;
    n++;
    for (let k = 0; k < 3; k++) {
      q[k] += p[k];
      nn[k] += p[3 + k];
    }
  }
  return n;
}
export function outOfFace(c, r, n, q, nn) {
  const L = Math.hypot(...nn) || 1;
  return (
    (((c[0] - q[0] / n) * nn[0]) / L + ((c[1] - q[1] / n) * nn[1]) / L + ((c[2] - q[2] / n) * nn[2]) / L + r) / (2 * r)
  );
}
export function growWay(up) {
  if (up > 0.6) return '; the gap is above and below it: make the eye taller (its height radius)';
  return up < 0.4
    ? '; the gap is at its sides: make the eye wider (its width radius)'
    : '; the gap runs all round it: make the eye larger';
}
export function rimPast({ NB, rim, eyeR, U, V }) {
  let gap = 0,
    seen = 0,
    worst = 0,
    upw = 0;
  for (let k = 0; k < NB; k++) {
    if (!Number.isFinite(rim[k]) || !eyeR[k]) continue;
    seen++;
    const g = rim[k] / eyeR[k];
    if (g > 1.2) {
      gap++;
      const th = ((k + 0.5) / NB) * 2 * Math.PI - Math.PI;
      upw += Math.abs(Math.cos(th) * U[1] + Math.sin(th) * V[1]);
    }
    worst = Math.max(worst, g);
  }
  return { gap, seen, worst, upw };
}
