import { branchOf, childMap, jointPlaces, readAccessor, worldMatrix } from './glbread.mjs';
import {
  EYE,
  EYE_BONE,
  EYE_OUT,
  EYE_OUT_COMPOUND,
  LIVE_DRIP,
  LIVE_FLUID,
  NOT_EYE,
  NOT_LIMB,
  boneUnder,
  countJawSkin,
  faceRound,
  growWay,
  lidMouth,
  lidParts,
  limbTouches,
  nearerSkin,
  placedPart,
  pocketItem,
  rimPast,
  skinnedRide,
  stillParts,
  tongueLow,
} from './glblook.mjs';

function socketGap({ F, info, holders, e, c, r, nn, L, cmp }) {
  const nrm = nn.map((x) => x / L),
    up0 = Math.abs(nrm[1]) < 0.9 ? [0, 1, 0] : [0, 0, 1],
    dt = up0[0] * nrm[0] + up0[1] * nrm[1] + up0[2] * nrm[2];
  let U = up0.map((x, k) => x - dt * nrm[k]);
  const ul = Math.hypot(...U);
  U = U.map((x) => x / ul);
  const V = [U[1] * nrm[2] - U[2] * nrm[1], U[2] * nrm[0] - U[0] * nrm[2], U[0] * nrm[1] - U[1] * nrm[0]];
  const NB = 24,
    eyeR = new Array(NB).fill(0),
    rim = new Array(NB).fill(Infinity),
    pr2 = (x, y, z) => {
      const d = [x - c[0], y - c[1], z - c[2]];
      const a = d[0] * U[0] + d[1] * U[1] + d[2] * U[2],
        b = d[0] * V[0] + d[1] * V[1] + d[2] * V[2];
      return [
        Math.hypot(a, b),
        Math.floor(((Math.atan2(b, a) + Math.PI) / (2 * Math.PI)) * NB) % NB,
        d[0] * nrm[0] + d[1] * nrm[1] + d[2] * nrm[2],
      ];
    };
  for (let v = 0; v < e.P.length; v += 3) {
    const [rr, k] = pr2(e.P[v], e.P[v + 1], e.P[v + 2]);
    if (rr > eyeR[k]) eyeR[k] = rr;
  }
  for (const h of holders)
    for (let v = 0; v < h.P.length; v += 3) {
      const [rr, k, dz] = pr2(h.P[v], h.P[v + 1], h.P[v + 2]);
      if (rr < 2.5 * r && dz > -0.3 * r && dz < 1.5 * r && rr < rim[k]) rim[k] = rr;
    }
  const { gap, seen, worst, upw } = rimPast({ NB, rim, eyeR, U, V });
  const way = gap ? growWay(upw / gap) : '';
  info.eyeFit ||= {};
  info.eyeFit[e.name] = {
    gap: seen ? +(gap / seen).toFixed(2) : null,
    worst: +worst.toFixed(2),
  };
  if (!cmp && seen >= 12 && gap / seen > 0.25)
    F(
      'S146',
      'the eye "' +
        e.name +
        '" does not fill its socket: in ' +
        Math.round((100 * gap) / seen) +
        '% of the directions round it the socket rim stands past the eye (up to ' +
        Math.round(100 * (worst - 1)) +
        '% of its radius), a dark gap' +
        way +
        '; reshape the eye to the socket, never the socket (S241)',
    );
}
function eyeOutAndSocket({ F, info, opts, say, holders, e, c, r, n, q, nn }) {
  const L = Math.hypot(...nn) || 1,
    out =
      (((c[0] - q[0] / n) * nn[0]) / L + ((c[1] - q[1] / n) * nn[1]) / L + ((c[2] - q[2] / n) * nn[2]) / L + r) /
      (2 * r);
  const cmp = opts.eyes === 'compound',
    lim = cmp ? EYE_OUT_COMPOUND : EYE_OUT;
  e.out = +out.toFixed(2);
  info.eyeOut ||= {};
  info.eyeOut[e.name] = e.out;
  if (out > lim)
    F(
      'S141',
      'the eye "' +
        e.name +
        '" stands ' +
        Math.round(out * 100) +
        '% of its width out of the face (' +
        Math.round(lim * 100) +
        '% at most' +
        (cmp ? ', a compound eye' : '') +
        '): bug-eyed, set on the skin, not sunk into a socket' +
        say,
    );
  socketGap({ F, info, holders, e, c, r, nn, L, cmp });
}
function eyeSeat({ F, info, opts, acc, par, sk, say, holders, jp, e, c, r, d }) {
  for (const h of holders) {
    d = nearerSkin(acc, c, d, h);
  }
  let rides = null;
  if (!e.skinned) {
    for (let q = e.ni; q !== undefined; q = par[q])
      if (sk.joints.includes(q)) {
        rides = q;
        break;
      }
  } else {
    rides = skinnedRide(acc, sk, e, rides);
  }
  if (rides === null) {
    let bd = Infinity;
    jp.forEach((p, k) => {
      const dd = (p[0] - c[0]) ** 2 + (p[1] - c[1]) ** 2 + (p[2] - c[2]) ** 2;
      if (dd < bd) {
        bd = dd;
        rides = sk.joints[k];
      }
    });
  }
  const noSock = opts.eyes === 'nosocket';
  if (noSock && !opts.eyesWhy)
    F('S141', '"eyes": "nosocket" needs "eyes_why" in .meta.json: where the art shows the eye with no socket' + say);
  if (d > r && !noSock)
    F(
      'S141',
      'the eye "' +
        e.name +
        '" stands ' +
        d.toFixed(3) +
        ' m off the skin (its radius ' +
        r.toFixed(3) +
        ' m): not in its socket' +
        say,
    );
  let n = 0;
  const q = [0, 0, 0],
    nn = [0, 0, 0];
  n = faceRound(holders, c, r, n, q, nn);
  if (n >= 6 && !noSock) {
    eyeOutAndSocket({ F, info, opts, say, holders, e, c, r, n, q, nn });
  }
  return rides;
}
function pupilPast(ec, past, E, Q, step) {
  for (let v = 0; v < Q.length && !past; v += step) {
    const q = [Q[v] - ec[0], Q[v + 1] - ec[1], Q[v + 2] - ec[2]],
      L = Math.hypot(...q);
    if (L < 1e-9) continue;
    let sup = 0;
    for (let j = 0; j < E.length; j += 3) {
      const t = ((E[j] - ec[0]) * q[0] + (E[j + 1] - ec[1]) * q[1] + (E[j + 2] - ec[2]) * q[2]) / L;
      if (t > sup) sup = t;
    }
    if (L > 1.06 * sup) past = true;
  }
  return past;
}
function pupilInEye(F, eyes, pu) {
  const num = (pu.name.match(/(?<!\d)(\d+)(?:[._]?[LR])?$/) || [])[1],
    mid = (b) => [0, 1, 2].map((k) => (b[k] + b[3 + k]) / 2);
  const pc = mid(pu.b);
  let ey =
    num !== undefined
      ? eyes.find(
          (e) =>
            (e.name.match(/(?<!\d)(\d+)(?:[._]?[LR])?$/) || [])[1] === num &&
            Math.hypot(...mid(e.b).map((v, k) => v - pc[k])) < e.size,
        )
      : null;
  if (!ey)
    ey = eyes
      .slice()
      .sort(
        (a, b) => Math.hypot(...mid(a.b).map((v, k) => v - pc[k])) - Math.hypot(...mid(b.b).map((v, k) => v - pc[k])),
      )[0];
  if (!ey) return;
  const ec = mid(ey.b),
    er = [0, 1, 2].map((k) => (ey.b[3 + k] - ey.b[k]) / 2 || 1e-6);
  const inside = [0, 1, 2].reduce((t, k) => t + ((pc[k] - ec[k]) / er[k]) ** 2, 0) <= 1.06 ** 2,
    slack = 0.1 * ey.size;
  let past = [0, 1, 2].some((k) => pu.b[k] < ey.b[k] - slack || pu.b[3 + k] > ey.b[3 + k] + slack);
  if (!past) {
    const E = ey.P,
      Q = pu.P,
      step = Math.max(3, 3 * Math.floor(Q.length / 3 / 200));
    past = pupilPast(ec, past, E, Q, step);
  }
  if (!inside || past)
    F('S141', 'the pupil "' + pu.name + '" floats outside its eye "' + ey.name + '": a pupil sits in its eye');
}
function pupilsOnBalls(F, nm2, say5, ridesOf, balls, pupils) {
  for (const p of pupils) {
    const c = [0, 1, 2].map((k) => {
      let t = 0;
      for (let v = k; v < p.P.length; v += 3) t += p.P[v];
      return t / (p.P.length / 3);
    });
    let best = null;
    for (const b of balls) {
      const d = Math.hypot(c[0] - b.c[0], c[1] - b.c[1], c[2] - b.c[2]);
      if (!best || d - b.r < best.d - best.b.r) best = { b, d };
    }
    if (!best || best.d > 2 * best.b.r) {
      F('S145', 'the pupil "' + p.name + '" has no eye round it: a pupil floats on the skin' + say5);
      continue;
    }
    let worst = 0;
    for (let v = 0; v < p.P.length; v += 3) {
      const d = Math.hypot(p.P[v] - best.b.c[0], p.P[v + 1] - best.b.c[1], p.P[v + 2] - best.b.c[2]) - best.b.r;
      worst = Math.max(worst, d);
    }
    if (best.b.e.rides !== undefined && ridesOf(p, c) !== best.b.e.rides)
      F(
        'S145',
        'the pupil "' +
          p.name +
          '" rides "' +
          nm2(ridesOf(p, c)) +
          '", not its eye\'s bone "' +
          nm2(best.b.e.rides) +
          '": the eye would look or blink away from it' +
          say5,
      );
  }
}
function skinOnEyeBones(F, acc, parts, say4, ebk) {
  for (const p of parts) {
    if (
      EYE.test(p.name) ||
      /lid|iris|pupil|glint|lens|cornea|sclera|shine/i.test(p.name) ||
      !p.skinned ||
      p.pr.attributes.JOINTS_0 === undefined
    )
      continue;
    const J = acc(p.pr.attributes.JOINTS_0),
      Wt = acc(p.pr.attributes.WEIGHTS_0);
    let c = 0;
    for (let v = 0; v < J.length; v++) if (Wt[v] > 0.3 && ebk.has(J[v])) c++;
    if (c > 12)
      F(
        'S144',
        '"' +
          p.name +
          '" has ' +
          c +
          ' points on an eye bone: the skin would be dragged as the eye looks and pinched as it blinks (an eye bone carries only the eye)' +
          say4,
      );
  }
}
function partOnHead({ json, hs7, jawJ, jaw7, rides7, LOWER, UPPER, hb, bad, p }) {
  const c = [0, 1, 2].map((k) => (p.b[k] + p.b[3 + k]) / 2),
    r = rides7(p, c),
    rn = (json.nodes[r] || {}).name || '?',
    base = p.name.replace(/_\d+([._]?[LR])?$/, '');
  if (!hs7.has(r)) {
    bad.off.push(base + ' on ' + rn);
    return;
  }
  if (jawJ !== undefined && !/(^|_)jaw/i.test(p.name)) {
    if (LOWER.test(p.name) && !jaw7.has(r)) bad.wrong.push(base + ' (lower) on ' + rn);
    else if (UPPER.test(p.name) && !LOWER.test(p.name) && jaw7.has(r)) bad.wrong.push(base + ' (upper) on the jaw');
  }
  if (Number.isFinite(hb[0])) {
    const sz = [0, 1, 2].map((k) => hb[3 + k] - hb[k]),
      inside = [0, 1, 2].every((k) => c[k] > hb[k] - 0.1 * sz[k] && c[k] < hb[3 + k] + 0.1 * sz[k]);
    if (!inside || c[1] > hb[1] + 0.7 * sz[1]) bad.away.push(base);
  }
}
function partsOnHead({ json, F, say7, hs7, jawJ, jaw7, rides7, LOWER, UPPER, mouth, hb, bad }) {
  for (const p of mouth) {
    partOnHead({ json, hs7, jawJ, jaw7, rides7, LOWER, UPPER, hb, bad, p });
  }
  const u = (a) => [...new Set(a)].slice(0, 6).join(', ');
  if (bad.off.length)
    F('S147', 'mouth parts ride a bone off the head (' + u(bad.off) + '): they stay behind as the head moves' + say7);
  if (bad.wrong.length)
    F(
      'S147',
      'mouth parts ride the wrong half of the mouth (' +
        u(bad.wrong) +
        '): the lower teeth, tongue and floor go on the jaw, the upper teeth and roof on the head' +
        say7,
    );
  if (bad.away.length)
    F(
      'S147',
      'mouth parts sit outside the bottom of the head (' +
        u(bad.away) +
        "): a mouth is in the head's own skin, at its bottom" +
        say7,
    );
}
function limbsAttached({ json, buffers, F, opts, acc, par, parts, H }) {
  {
    const sk9 = (json.skins || [])[0];
    if (sk9 && sk9.inverseBindMatrices !== undefined && !opts.robot) {
      const jp9 = jointPlaces(json, buffers, sk9),
        CLOTH9 = /cape|cloak|robe|skirt|collar|hem|mantle|ribbon|sash|scarf|cloth|ink|crack|flag|banner/i,
        LIMB = /(^|_)(limb_|arm|leg|tentacle|fore|hind)/i;
      const gap = Math.max(0.006, 0.004 * H),
        cell = gap,
        grid = new Map(),
        key = (x, y, z) => Math.floor(x / cell) + ',' + Math.floor(y / cell) + ',' + Math.floor(z / cell);
      parts.forEach((p, pi) => {
        if (CLOTH9.test(p.name)) return;
        for (let v = 0; v < p.P.length; v += 3) {
          const k = key(p.P[v], p.P[v + 1], p.P[v + 2]);
          let a = grid.get(k);
          if (!a) {
            a = [];
            grid.set(k, a);
          }
          a.push(pi, p.P[v], p.P[v + 1], p.P[v + 2]);
        }
      });
      const out = [];
      const depth = (j) => {
        let d = 0;
        for (let q = par[j]; q !== undefined; q = par[q]) d++;
        return d;
      };
      for (const [pi, p] of parts.entries()) {
        if (
          !LIMB.test(p.name) ||
          (/armou?r/i.test(p.name) && /^(vehicle|device)$/.test(opts.kind || '')) ||
          NOT_LIMB.test(p.name)
        )
          continue;
        let r = null;
        limbTouches({ json, acc, par, parts, sk9, jp9, gap, cell, grid, out, depth, pi, p, r });
      }
      if (out.length)
        F(
          'S139',
          'built limbs float free of the body (' +
            [...new Set(out)].slice(0, 6).join('; ') +
            '): a limb touches the body or the limb before it, and reaches its own joint so it stays on as it turns, never floating in the air',
        );
    }
  }
  {
    const sk8 = (json.skins || [])[0],
      say8 = ' (S244: no glitching out of pockets or through them)';
    const rides8 = (p) => {
      if (!sk8) return null;
      if (!p.skinned) {
        for (let q = p.ni; q !== undefined; q = par[q]) if (sk8.joints.includes(q)) return q;
        return null;
      }
      if (p.pr.attributes.JOINTS_0 === undefined) return null;
      const J = acc(p.pr.attributes.JOINTS_0),
        Wt = acc(p.pr.attributes.WEIGHTS_0),
        cnt = {};
      for (let v = 0; v < J.length; v++) if (Wt[v] > 0.5) cnt[J[v]] = (cnt[J[v]] || 0) + 1;
      const top = Object.entries(cnt).sort((a, b) => b[1] - a[1])[0];
      return top ? sk8.joints[+top[0]] : null;
    };
    for (const pk of parts.filter((p) => /pocket/i.test(p.name))) {
      const w = [pk.b[3] - pk.b[0], pk.b[4] - pk.b[1], pk.b[5] - pk.b[2]],
        thin = Math.min(...w),
        wide = Math.max(w[0], w[2]);
      if (thin < 0.15 * wide)
        F(
          'S148',
          'the pocket "' +
            pk.name +
            '" is flat (' +
            (thin * 1000).toFixed(1) +
            ' mm deep, ' +
            (wide * 1000).toFixed(0) +
            ' mm wide): a pocket is built with depth, never painted on' +
            say8,
        );
      const sl = 0.03 * wide,
        rp = rides8(pk);
      for (const it of parts) {
        pocketItem({ json, F, say8, rides8, pk, sl, rp, it });
      }
    }
  }
}
function mouthRides({ json, buffers, F, info, opts, acc, par, parts }) {
  const sk7 = (json.skins || [])[0],
    say7 = ' (S242: mouth parts stay on the bottom of the head, the skin moves with the mouth)';
  if (!sk7) return;
  const jn = sk7.joints.map((j) => (json.nodes[j] || {}).name || ''),
    hk7 = jn.findIndex((n) => /head$/i.test(n) && !/end|top|tip/i.test(n));
  if (hk7 < 0) return;
  const kids7 = childMap(json),
    hs7 = branchOf(kids7, sk7.joints[hk7]);
  const jawJ = sk7.joints.find((j) => /^jaw$/i.test((json.nodes[j] || {}).name || '')),
    jawK = jawJ === undefined ? -1 : sk7.joints.indexOf(jawJ),
    jaw7 = jawJ === undefined ? new Set() : branchOf(kids7, jawJ);
  const jp7 = jointPlaces(json, buffers, sk7);
  const rides7 = (p, c) => boneUnder({ acc, par, sk: sk7, jp: jp7, p, c });
  const MOUTH = /tooth|teeth|tongue|gum|fang|mouth|jaw_?mesh|^jaw$|(^|_)jaw_/i,
    LOWER = /(^|_)(lo|low|lower|bot|bottom|floor)|_lo|lo_|lower|floor|tongue|mouthfloor/i,
    UPPER = /(^|_)(up|upper|top|roof)|_up|up_|upper|roof/i;
  const mouth = parts.filter(
    (p) =>
      MOUTH.test(p.name) &&
      !EYE.test(p.name) &&
      !/mouthpiece|pipe|horn/i.test(p.name) &&
      !/(^|_)belly/i.test(p.name) &&
      !/(^|_)trophy/i.test(p.name) &&
      !/(^|_)familiar/i.test(p.name),
  );
  const hb = [Infinity, Infinity, Infinity, -Infinity, -Infinity, -Infinity];
  let skinOnJaw = 0;
  for (const p of parts) {
    skinOnJaw = countJawSkin({ acc, sk7, hs7, jawK, MOUTH, hb, skinOnJaw, p });
  }
  info.mouthParts = mouth.length;
  info.skinOnJaw = skinOnJaw;
  const bad = { off: [], wrong: [], away: [] };
  const lid7 = lidMouth(F, opts, say7, jawJ);
  if (lid7) {
    const home = branchOf(kids7, par[jawJ] ?? jawJ);
    let shell = 0;
    lidParts({ json, F, info, parts, say7, jaw7, rides7, MOUTH, LOWER, UPPER, mouth, bad, home, shell });
  } else {
    partsOnHead({ json, F, say7, hs7, jawJ, jaw7, rides7, LOWER, UPPER, mouth, hb, bad });
    tongueLow({ F, info, acc, parts, sk7, say7, hs7, jawJ, jawK, jaw7, rides7, MOUTH, mouth, skinOnJaw });
  }
}
function eyeBonesPaired({ F, info, acc, parts, sk, nm2, headSet, eyes, jp }) {
  const say4 = ' (S239: eyes blink and look, pairs across the face together)';
  const eb = [...new Set(eyes.map((e) => e.rides).filter((r) => headSet.has(r) && EYE.test(nm2(r))))];
  for (const r of eb)
    if (!EYE_BONE.test(nm2(r)))
      F(
        'S144',
        'the eye bone "' +
          nm2(r) +
          '" is not one kit-moves moves (eyeball*, or eye.L / eye_R / eye1): its eye never blinks or looks' +
          say4,
      );
  const at = eb.map((r) => jp[sk.joints.indexOf(r)]).filter(Boolean);
  let span = 0;
  for (const a of at) for (const b of at) span = Math.max(span, Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]));
  const er = Math.max(...eyes.map((e) => e.size / 2));
  info.eyeBones = eb.map((bone) => nm2(bone));
  const mx = at.length ? (Math.min(...at.map((a) => a[0])) + Math.max(...at.map((a) => a[0]))) / 2 : 0;
  at.forEach((a, k) => {
    if (Math.abs(a[0] - mx) < Math.max(2 * er, 0.004)) return;
    const tol = Math.max(0.15 * span, 0.004);
    if (
      !at.some(
        (b, m) =>
          m !== k &&
          Math.sign(b[0] - mx) !== Math.sign(a[0] - mx) &&
          Math.hypot(a[0] + b[0] - 2 * mx, a[1] - b[1], a[2] - b[2]) < tol,
      )
    )
      F(
        'S144',
        'the eye bone "' +
          nm2(eb[k]) +
          '" has no partner mirrored across the face: it would blink alone (pairs across the face blink together; an odd eye sits on the middle line)' +
          say4,
      );
  });
  const ebk = new Set(eb.map((r) => sk.joints.indexOf(r)));
  skinOnEyeBones(F, acc, parts, say4, ebk);
}
function drawnLive(p) {
  return (
    EYE.test(p.name) ||
    /iris|pupil|lens|glass/i.test(p.name) ||
    /(^|_)(fire|energy)[_-]/i.test(p.name) ||
    LIVE_FLUID.test(p.name) ||
    LIVE_DRIP.test(p.name) ||
    p.clear ||
    (p.glow && /crack|vein|rune|seam/i.test(p.name))
  );
}
function eyeHalves(p) {
  if (!(p.b[0] < 0 && p.b[3] > 0 && p.b[3] - p.b[0] > 1.8 * (p.b[4] - p.b[1]))) return [p];
  return [(x) => x < 0, (x) => x > 0].map((side, k) => {
    const Q = [];
    for (let v = 0; v < p.P.length; v += 3) if (side(p.P[v])) Q.push(p.P[v], p.P[v + 1], p.P[v + 2]);
    const b = [Infinity, Infinity, Infinity, -Infinity, -Infinity, -Infinity];
    for (let v = 0; v < Q.length; v += 3)
      for (let j = 0; j < 3; j++) {
        b[j] = Math.min(b[j], Q[v + j]);
        b[3 + j] = Math.max(b[3 + j], Q[v + j]);
      }
    return {
      ...p,
      name: p.name + (k ? '.L' : '.R'),
      P: Q,
      b,
      size: Math.max(b[3] - b[0], b[4] - b[1], b[5] - b[2]),
    };
  });
}
function pupilHalves(p) {
  if (!(p.b[0] < 0 && p.b[3] > 0)) return [p];
  return [(x) => x < 0, (x) => x >= 0]
    .map((sd, k) => {
      const Q = [];
      for (let v = 0; v < p.P.length; v += 3) if (sd(p.P[v])) Q.push(p.P[v], p.P[v + 1], p.P[v + 2]);
      return { ...p, name: p.name + (k ? '.L' : '.R'), P: Q };
    })
    .filter((q) => q.P.length);
}
export function lookCheck(json, buffers, F, W, info, opts = {}) {
  const acc = (i) => readAccessor(json, buffers, i),
    par = {};
  (json.nodes || []).forEach((n, i) =>
    (n.children || []).forEach((c) => {
      par[c] = i;
    }),
  );
  const worldOf = (i) => worldMatrix(json, par, i);
  const nm = (i) => json.nodes[i].name || json.meshes[json.nodes[i].mesh].name || '';
  const parts = [];
  let lo = Infinity,
    hi = -Infinity;
  (json.nodes || []).forEach((n, ni) => {
    if (n.mesh === undefined) return;
    const M = n.skin !== undefined ? null : worldOf(ni);
    for (const pr of json.meshes[n.mesh].primitives) {
      ({ lo, hi } = placedPart({ json, acc, nm, parts, lo, hi, n, ni, M, pr }));
    }
  });
  if (!parts.length) return;
  const H = hi - lo,
    least = Math.max(0.015, 0.02 * H);
  const flat = parts.filter((p) => p.plain && p.size >= least && !drawnLive(p));
  stillParts(F, info, parts, flat);
  mouthRides({ json, buffers, F, info, opts, acc, par, parts });
  limbsAttached({ json, buffers, F, opts, acc, par, parts, H });
  const sk = (json.skins || [])[0];
  if (!sk || opts.eyes === 'none') return;
  const names = sk.joints.map((j) => nm2(j));
  function nm2(j) {
    return (json.nodes[j] || {}).name || '';
  }
  const hk = names.findIndex((n) => /head$/i.test(n) && !/end|top|tip/i.test(n));
  if (hk < 0) return;
  const headSet = branchOf(childMap(json), sk.joints[hk]);
  const eyes = parts.filter((p) => EYE.test(p.name) && !NOT_EYE.test(p.name) && p.size < 0.25 * H).flatMap(eyeHalves);
  info.eyes = eyes.length;
  const say = ' (living, built eyes, always in their sockets; "eyes": "none" in .meta.json if the art has none)';
  if (!eyes.length) {
    F('S141', 'no built eyes: the eyes are painted on, or missing' + say);
    return;
  }
  const holders = parts.filter(
    (p) => !EYE.test(p.name) && !/lid|brow|lash|shine|iris|pupil|glint|lens|glass/i.test(p.name),
  );
  const jp = jointPlaces(json, buffers, sk);
  for (const e of eyes) {
    const c = [0, 1, 2].map((k) => (e.b[k] + e.b[3 + k]) / 2),
      r = e.size / 2;
    let d = Infinity;
    const rides = eyeSeat({ F, info, opts, acc, par, sk, say, holders, jp, e, c, r, d });
    if (!headSet.has(rides) && !EYE.test(nm2(rides)))
      F(
        'S141',
        'the eye "' + e.name + '" rides on "' + nm2(rides) + '", not the head: an eye goes where the art puts it' + say,
      );
    else if (!EYE.test(nm2(rides)))
      F(
        'S141',
        'the eye "' +
          e.name +
          '" rides on "' +
          nm2(rides) +
          '", no eye bone of its own: it cannot look about (an eyeball* bone, kit-moves)' +
          say,
      );
    e.rides = rides;
  }
  for (const pu of parts.filter((p) => /pupil|iris/i.test(p.name) && p.size < 0.25 * H)) {
    pupilInEye(F, eyes, pu);
  }
  const say5 = ' (S240: pupils in the eyes, never floating)';
  const ridesOf = (p, c) => boneUnder({ acc, par, sk, jp, p, c });
  const balls = eyes.map((e) => {
    const c = [0, 1, 2].map((k) => (e.b[k] + e.b[3 + k]) / 2);
    let r = 0;
    for (let v = 0; v < e.P.length; v += 3)
      r = Math.max(r, Math.hypot(e.P[v] - c[0], e.P[v + 1] - c[1], e.P[v + 2] - c[2]));
    return { e, c, r };
  });
  const pupils = parts.filter((p) => /pupil|iris/i.test(p.name)).flatMap(pupilHalves);
  info.pupils = pupils.length;
  pupilsOnBalls(F, nm2, say5, ridesOf, balls, pupils);
  eyeBonesPaired({ F, info, acc, parts, sk, nm2, headSet, eyes, jp });
}
