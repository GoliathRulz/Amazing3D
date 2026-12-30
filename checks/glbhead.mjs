import { apply, branchOf, childMap, jointPlaces, mul, readAccessor, rimBare, trs, worldMatrix } from './glbread.mjs';
import { lookCheck } from './glbseats.mjs';

function indexAndBounds({ json, F, W, pr, who, at, P, nv, I }) {
  if ((pr.mode === undefined ? 4 : pr.mode) !== 4) return true;
  let bad = 0;
  for (const v of I) if (v >= nv || v < 0 || !Number.isInteger(v)) bad++;
  if (bad) {
    F('S130', who + ' has ' + bad + ' indices past its ' + nv + ' vertices');
    return true;
  }
  const a = json.accessors[at.POSITION];
  if (a.min && a.max) {
    const mn = [Infinity, Infinity, Infinity],
      mx = [-Infinity, -Infinity, -Infinity];
    for (let k = 0; k < P.length; k++) {
      mn[k % 3] = Math.min(mn[k % 3], P[k]);
      mx[k % 3] = Math.max(mx[k % 3], P[k]);
    }
    const off = Math.max(...mn.map((v, k) => Math.abs(v - a.min[k])), ...mx.map((v, k) => Math.abs(v - a.max[k])));
    if (off > 1e-4)
      W('S135', who + ' POSITION min/max are off the data by ' + off.toFixed(4) + ' m (wrong bounds cull it wrongly)');
  }
  return false;
}
function jointsInRange(F, acc, sk, who, at) {
  if (sk && at.JOINTS_0 !== undefined) {
    const J = acc(at.JOINTS_0);
    let out = 0;
    for (const j of J) if (j >= sk.joints.length) out++;
    if (out) F('S136', who + ': ' + out + " joint indices past the skin's " + sk.joints.length + ' joints');
  }
}
function normalsAndJoints(F, W, acc, sk, who, at) {
  if (at.NORMAL !== undefined) {
    const N = acc(at.NORMAL);
    let off = 0;
    for (let k = 0; k < N.length; k += 3) if (Math.abs(Math.hypot(N[k], N[k + 1], N[k + 2]) - 1) > 0.01) off++;
    if (off) W('S132', who + ': ' + off + ' normals are not unit length (light reads wrong there)');
  }
  jointsInRange(F, acc, sk, who, at);
}
function weldEdges(W, who, P, nv, I, key, id) {
  for (let v = 0; v < nv; v++) {
    const k = Math.round(P[3 * v] * 1e4) + ',' + Math.round(P[3 * v + 1] * 1e4) + ',' + Math.round(P[3 * v + 2] * 1e4);
    if (!key.has(k)) key.set(k, key.size);
    id[v] = key.get(k);
  }
  let degen = 0;
  const edges = new Map(),
    parent = Int32Array.from({ length: key.size }, (_, k) => k);
  const find = (x) => {
    while (parent[x] !== x) {
      parent[x] = parent[parent[x]];
      x = parent[x];
    }
    return x;
  };
  for (let t = 0; t + 2 < I.length; t += 3) {
    const [a0, b0, c0] = [I[t], I[t + 1], I[t + 2]],
      [a1, b1, c1] = [id[a0], id[b0], id[c0]];
    const ux = P[3 * b0] - P[3 * a0],
      uy = P[3 * b0 + 1] - P[3 * a0 + 1],
      uz = P[3 * b0 + 2] - P[3 * a0 + 2],
      vx = P[3 * c0] - P[3 * a0],
      vy = P[3 * c0 + 1] - P[3 * a0 + 1],
      vz = P[3 * c0 + 2] - P[3 * a0 + 2];
    if (Math.hypot(uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx) < 1e-12) {
      degen++;
      continue;
    }
    for (const [p, q] of [
      [a1, b1],
      [b1, c1],
      [c1, a1],
    ]) {
      const e = p < q ? p + ':' + q : q + ':' + p;
      edges.set(e, (edges.get(e) || 0) + 1);
      parent[find(p)] = find(q);
    }
  }
  if (degen > Math.max(2, (I.length / 3) * 0.001)) W('S131', who + ': ' + degen + ' triangles have no area');
  return { edges, find };
}
function bodyRims({ bodyHoles, ni, who, nv, id, edges, Wp, rim }) {
  for (const [e, c] of edges) if (c === 1) for (const x of e.split(':')) rim.add(+x);
  if (rim.size) {
    const pts = [];
    const firstOf = new Map();
    for (let v = 0; v < nv; v++) if (!firstOf.has(id[v])) firstOf.set(id[v], v);
    for (const w of rim) {
      const v = firstOf.get(w);
      pts.push([Wp[3 * v], Wp[3 * v + 1], Wp[3 * v + 2]]);
    }
    bodyHoles.push({ who, ni, pts });
  }
}
function looseBits({ laid, ni, who, P, nv, id, find, Wp, size, box }) {
  for (let v = 0; v < nv; v++) {
    const r = find(id[v]);
    size.set(r, (size.get(r) || 0) + 1);
    const b = box.get(r) || [Infinity, Infinity, Infinity, -Infinity, -Infinity, -Infinity];
    for (let k = 0; k < 3; k++) {
      b[k] = Math.min(b[k], P[3 * v + k]);
      b[k + 3] = Math.max(b[k + 3], P[3 * v + k]);
    }
    box.set(r, b);
  }
  if (size.size > 1 && size.size < 400) {
    const big = [...size].filter(([, c]) => c >= nv * 0.01).map(([r]) => box.get(r));
    const near = (b, g) => ![0, 1, 2].some((k) => b[k] > g[k + 3] + 0.02 || b[k + 3] < g[k] - 0.02);
    let small = [...size].filter(([, c]) => c < nv * 0.01).map(([r]) => Object.assign(box.get(r), { r })),
      grew = true;
    while (grew) {
      grew = false;
      small = small.filter((b) => {
        if (big.some((g) => near(b, g))) {
          big.push(b);
          grew = true;
          return false;
        }
        return true;
      });
    }
    if (small.length) {
      const sum = new Map();
      for (let v = 0; v < nv; v++) {
        const r = find(id[v]),
          s = sum.get(r) || [0, 0, 0, 0];
        s[0] += Wp[3 * v];
        s[1] += Wp[3 * v + 1];
        s[2] += Wp[3 * v + 2];
        s[3]++;
        sum.set(r, s);
      }
      laid.push({
        who,
        ni,
        pts: small.map((b) => {
          const s = sum.get(b.r);
          return [s[0] / s[3], s[1] / s[3], s[2] / s[3]];
        }),
      });
    }
  }
}
export function deepCheck(json, buffers, F, W, info, opts = {}) {
  const acc = (i) => readAccessor(json, buffers, i);
  (json.skins || []).forEach((sk, si) => {
    if (sk.inverseBindMatrices !== undefined && json.accessors[sk.inverseBindMatrices].count !== sk.joints.length)
      F(
        'S136',
        'skin ' +
          si +
          ' has ' +
          json.accessors[sk.inverseBindMatrices].count +
          ' inverse bind matrices for ' +
          sk.joints.length +
          ' joints (glTF 2.0: one each)',
      );
    for (const j of sk.joints) if (!json.nodes[j]) F('S136', 'skin ' + si + ' names joint ' + j + ', which is no node');
  });
  const bodyHoles = [],
    placed = [],
    laid = [],
    looseIn = [];
  let loose = 0;
  const par = {};
  (json.nodes || []).forEach((n, i) =>
    (n.children || []).forEach((c) => {
      par[c] = i;
    }),
  );
  const worldOf = (i) => worldMatrix(json, par, i);
  (json.nodes || []).forEach((n, ni) => {
    if (n.mesh === undefined) return;
    const WM = n.skin !== undefined ? null : worldOf(ni);
    const me = json.meshes[n.mesh],
      sk = n.skin !== undefined ? json.skins[n.skin] : null;
    me.primitives.forEach((pr, pi) => {
      const who = 'mesh ' + (n.name || me.name || n.mesh) + '/' + pi,
        at = pr.attributes || {};
      if (at.POSITION === undefined) return;
      const P = acc(at.POSITION),
        nv = P.length / 3,
        I = pr.indices !== undefined ? acc(pr.indices) : Float64Array.from({ length: nv }, (_, k) => k);
      if (indexAndBounds({ json, F, W, pr, who, at, P, nv, I })) return;
      normalsAndJoints(F, W, acc, sk, who, at);
      const key = new Map(),
        id = new Int32Array(nv);
      const { edges, find } = weldEdges(W, who, P, nv, I, key, id);
      const Wp = WM
        ? Float64Array.from({ length: P.length }, (_, k) => {
            const v = k - (k % 3);
            return WM[k % 3] * P[v] + WM[4 + (k % 3)] * P[v + 1] + WM[8 + (k % 3)] * P[v + 2] + WM[12 + (k % 3)];
          })
        : P;
      placed.push({ who, P: Wp, I, ni });
      if (/^(body|skin)$|base-?body|^Human/i.test(n.name || me.name || '')) {
        const rim = new Set();
        bodyRims({ bodyHoles, ni, who, nv, id, edges, Wp, rim });
      }
      const size = new Map(),
        box = new Map();
      looseBits({ laid, ni, who, P, nv, id, find, Wp, size, box });
    });
  });
  for (const h of bodyHoles) {
    const bare = rimBare(
      h.pts,
      placed.filter((q) => q.ni !== h.ni),
      0.01,
    );
    if (bare.length)
      W(
        'S133',
        h.who +
          ': ' +
          bare.length +
          ' of ' +
          h.pts.length +
          ' open skin points have nothing within 1 cm over them, around ' +
          bare
            .slice(0, 3)
            .map((p) => '[' + p.map((v) => v.toFixed(2)).join(', ') + ']')
            .join(' ') +
          ' (a hole a player can see into: L242, A11)',
      );
  }
  for (const l of laid) {
    const n_ = rimBare(
      l.pts,
      placed.filter((q) => q.ni !== l.ni),
      0.03,
    ).length;
    if (n_) {
      loose += n_;
      looseIn.push(l.who + ' ' + n_);
    }
  }
  headCheck(json, buffers, F, W, info, opts);
  shoulderCheck(json, buffers, F, W, info, opts);
  lookCheck(json, buffers, F, W, info, opts);
  if (loose)
    W(
      'S134',
      loose +
        ' small loose pieces float clear of the rest of their mesh and of every other mesh (' +
        looseIn.slice(0, 4).join(', ') +
        '; a ghost scrap or a detached part? look at each)',
    );
  const used = { materials: new Set(), images: new Set(), textures: new Set(), meshes: new Set() };
  (json.nodes || []).forEach((n) => {
    if (n.mesh !== undefined) used.meshes.add(n.mesh);
  });
  (json.meshes || []).forEach((m) =>
    m.primitives.forEach((p) => {
      if (p.material !== undefined) used.materials.add(p.material);
    }),
  );
  const texOf = (o) => {
    if (!o || typeof o !== 'object') return;
    if (Number.isInteger(o.index)) used.textures.add(o.index);
    for (const v of Object.values(o)) if (v && typeof v === 'object') texOf(v);
  };
  (json.materials || []).forEach((m, i) => {
    if (used.materials.has(i)) texOf(m);
  });
  (json.textures || []).forEach((t, i) => {
    if (!used.textures.has(i)) return;
    if (t.source !== undefined) used.images.add(t.source);
    for (const e of Object.values(t.extensions || {})) if (e.source !== undefined) used.images.add(e.source);
  });
  const unused = [
    ['materials', json.materials],
    ['images', json.images],
    ['meshes', json.meshes],
  ]
    .map(([k, l]) => [k, (l || []).length - used[k].size])
    .filter(([, c]) => c > 0);
  if (unused.length)
    W('S137', 'carried but never used: ' + unused.map(([k, c]) => c + ' ' + k).join(', ') + ' (bytes for nothing)');
  info.deep = true;
}

export function rimBareOf(model) {
  const { json, buffers } = model,
    par = {};
  (json.nodes || []).forEach((n, i) =>
    (n.children || []).forEach((c) => {
      par[c] = i;
    }),
  );
  const worldOf = (i) => worldMatrix(json, par, i);
  const others = [];
  (json.nodes || []).forEach((n, ni) => {
    if (n.mesh === undefined || /^(body|skin)$|base-?body|^Human/i.test(n.name || json.meshes[n.mesh].name || ''))
      return;
    const WM = n.skin !== undefined ? null : worldOf(ni);
    for (const pr of json.meshes[n.mesh].primitives) {
      if (!pr.attributes || pr.attributes.POSITION === undefined) continue;
      const P = readAccessor(json, buffers, pr.attributes.POSITION),
        nv = P.length / 3;
      const W = WM
        ? Float64Array.from({ length: P.length }, (_, k) => {
            const v = k - (k % 3);
            return WM[k % 3] * P[v] + WM[4 + (k % 3)] * P[v + 1] + WM[8 + (k % 3)] * P[v + 2] + WM[12 + (k % 3)];
          })
        : P;
      others.push({
        P: W,
        I:
          pr.indices !== undefined
            ? readAccessor(json, buffers, pr.indices)
            : Float64Array.from({ length: nv }, (_, k) => k),
      });
    }
  });
  return (pts) => rimBare(pts, others, 0.01).length > pts.length / 2;
}
export const HEAD = { minCarried: 0.45, minDepth: 0.7, minRise: 0.45 };
function shownPoints(I, shown) {
  if (I) {
    for (let t = 0; t + 2 < I.length; t += 3)
      if (I[t] !== I[t + 1] && I[t + 1] !== I[t + 2] && I[t] !== I[t + 2])
        shown[I[t]] = shown[I[t + 1]] = shown[I[t + 2]] = 1;
  } else shown.fill(1);
}
function headEarWeight(hk, isEar, J, Wt, v, w, ear) {
  for (let k = 0; k < 4; k++) {
    if (isEar[J[4 * v + k]]) ear += Wt[4 * v + k];
    else if (hk.has(J[4 * v + k])) w += Wt[4 * v + k];
  }
  return { w, ear };
}
function headPoint({ jp, isS, lo, hiB, own, hidden, sTop, P, shown, v, w }) {
  if (w >= 0.5) {
    own++;
    if (!shown[v]) hidden++;
    for (let k = 0; k < 3; k++) {
      lo[k] = Math.min(lo[k], P[3 * v + k]);
      hiB[k] = Math.max(hiB[k], P[3 * v + k]);
    }
  }
  let bk = 0,
    bd = Infinity;
  for (let k = 0; k < jp.length; k++) {
    const dd = (P[3 * v] - jp[k][0]) ** 2 + (P[3 * v + 1] - jp[k][1]) ** 2 + (P[3 * v + 2] - jp[k][2]) ** 2;
    if (dd < bd) {
      bd = dd;
      bk = k;
    }
  }
  if (isS[bk] && w < 0.5) sTop = Math.max(sTop, P[3 * v + 1]);
  return { own, hidden, sTop, bk };
}
function bodyBoneOf(hk, J, Wt, v, b) {
  for (let k = 0; k < 4; k++) if (!hk.has(J[4 * v + k]) && (b < 0 || Wt[4 * v + k] > Wt[4 * v + b])) b = k;
  return b;
}
function worldPlaces(json) {
  const Wm = {},
    sc = (json.scenes || [])[json.scene || 0],
    go = (i, m) => {
      Wm[i] = mul(m, trs(json.nodes[i]));
      for (const c of json.nodes[i].children || []) go(c, Wm[i]);
    };
  if (sc) for (const r of sc.nodes || []) go(r, [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]);
  return Wm;
}
function growByBox(lo, hiB, Wm, i, a) {
  if (!a || !a.min) return;
  for (let c = 0; c < 8; c++) {
    const p = apply(Wm[i], [c & 1 ? a.max[0] : a.min[0], c & 2 ? a.max[1] : a.min[1], c & 4 ? a.max[2] : a.min[2]]);
    for (let k = 0; k < 3; k++) {
      lo[k] = Math.min(lo[k], p[k]);
      hiB[k] = Math.max(hiB[k], p[k]);
    }
  }
}
function growByRigid(json, lo, hiB, Wm, i, n) {
  if (n.mesh === undefined || n.skin !== undefined || !Wm[i]) return;
  for (const pr of json.meshes[n.mesh].primitives) {
    const a = json.accessors[(pr.attributes || {}).POSITION];
    growByBox(lo, hiB, Wm, i, a);
  }
}
function headSkin(F, info, own, hidden, rigid, name) {
  info.headHidden = own ? +(hidden / own).toFixed(3) : 0;
  if (own > 50 && hidden / own > 0.1)
    F(
      'S138',
      Math.round((hidden / own) * 100) +
        "% of the head's skin is hidden (its triangles emptied, as under clothes): the head shows holes; only skin a piece truly covers is hidden",
    );
  const say = ' (if it has no head by design, say "head": "none" in its .meta.json)';
  if (!own && !rigid) {
    F(
      'S138',
      'the head bone "' +
        name +
        '" carries no skin and no part: the head is a clump of the body, not its own part' +
        say,
    );
    return true;
  }
  return false;
}
function headCarry(info, by, near, carried, inW) {
  for (const q of inW) if (!q[2]) by[q[3]] = (by[q[3]] || 0) + 1;
  info.head.near = near;
  info.head.carried = near ? +(carried / near).toFixed(2) : 0;
}
function headPointRead({ T, hk, isEar, J, Wt, jp, isS, lo, hiB, P, shown, names, by, NP, v }) {
  const { w, ear } = headEarWeight(hk, isEar, J, Wt, v, 0, 0);
  if (ear >= 0.5) return;
  const { own, hidden, sTop, bk } = headPoint({
    jp,
    isS,
    lo,
    hiB,
    own: T.own,
    hidden: T.hidden,
    sTop: T.sTop,
    P,
    shown,
    v,
    w,
  });
  Object.assign(T, { own, hidden, sTop });
  if (!hk.has(bk)) return;
  T.near++;
  T.nearTop = Math.max(T.nearTop, P[3 * v + 1]);
  T.nearBot = Math.min(T.nearBot, P[3 * v + 1]);
  if (w >= 0.5) {
    T.carried++;
    NP.push([P[3 * v], P[3 * v + 2], 1, null]);
    return;
  }
  const b = bodyBoneOf(hk, J, Wt, v, -1);
  if (b < 0) return;
  const nm = names[J[4 * v + b]] || '?';
  by[nm] = (by[nm] || 0) + 1;
  NP.push([P[3 * v], P[3 * v + 2], 0, nm]);
}
function sayHead({ F, opts, name, near, carried, own, top, dw, rise, wide, deep }) {
  if (near > 50 && carried / near < HEAD.minCarried)
    F(
      'S138',
      'only ' +
        Math.round((carried / near) * 100) +
        '% of the skin around the head bone "' +
        name +
        '" moves with it (the rest rides on ' +
        top +
        '): the head is a lump of the body, not a head',
    );
  if (own > 50 && dw < HEAD.minDepth)
    F(
      'S138',
      'the head is ' +
        wide.toFixed(3) +
        ' m wide but only ' +
        deep.toFixed(3) +
        ' m deep (' +
        dw.toFixed(2) +
        ', ' +
        HEAD.minDepth +
        ' at least): a flat front panel, not a head',
    );
  if (rise !== null && near > 50 && rise < HEAD.minRise && opts.head !== 'sunk')
    F(
      'S138',
      "the head's top is only " +
        rise.toFixed(2) +
        " of a head's height above the shoulders (" +
        HEAD.minRise +
        ' at least): a face on the chest, the head sunk into the shoulders',
    );
}
function headSkinRead({ json, buffers, F, info, opts, acc, sk0, joints, names, hi }) {
  const hs = branchOf(childMap(json), hi);
  const jp = jointPlaces(json, buffers, sk0);
  const hk = new Set(joints.map((j, k) => (hs.has(j) ? k : -1)).filter((k) => k >= 0));
  const isS = names.map((n, k) => !hk.has(k) && /shoulder|clavicle|upper_?arm|^arm_1|^arm[._]?[LR]?$/i.test(n));
  const lo = [Infinity, Infinity, Infinity],
    hiB = [-Infinity, -Infinity, -Infinity],
    NP = [];
  let by = {};
  const T = { near: 0, carried: 0, own: 0, hidden: 0, nearTop: -Infinity, nearBot: Infinity, sTop: -Infinity };
  const isEar = names.map((n) => /^(ear|feeler|antenna|horn[._])/i.test(n));
  (json.nodes || []).forEach((n) => {
    if (n.mesh === undefined || n.skin === undefined || String(json.skins[n.skin].joints) !== String(sk0.joints))
      return;
    for (const pr of json.meshes[n.mesh].primitives) {
      const at = pr.attributes || {};
      if (at.JOINTS_0 === undefined || at.WEIGHTS_0 === undefined) continue;
      const P = acc(at.POSITION),
        J = acc(at.JOINTS_0),
        Wt = acc(at.WEIGHTS_0),
        I = pr.indices !== undefined ? acc(pr.indices) : null,
        shown = new Uint8Array(P.length / 3);
      shownPoints(I, shown);
      for (let v = 0; v < P.length / 3; v++)
        headPointRead({ T, hk, isEar, J, Wt, jp, isS, lo, hiB, P, shown, names, by, NP, v });
    }
  });
  const { own, hidden, nearTop, nearBot, sTop } = T;
  let { near, carried } = T;
  const rigid = [...hs].filter((i) => json.nodes[i].mesh !== undefined).length,
    name = json.nodes[hi].name;
  if (own > 50 && rigid) {
    const Wm = worldPlaces(json);
    for (const i of hs) {
      const n = json.nodes[i];
      growByRigid(json, lo, hiB, Wm, i, n);
    }
  }
  const nH = Math.max(1, Math.round(+opts.heads || 1));
  const dw = own ? (hiB[2] - lo[2]) / Math.max((hiB[0] - lo[0]) / nH, 1e-6) : 0,
    hh = nearTop - nearBot,
    rise = near && sTop > -Infinity && hh > 0 ? (nearTop - sTop) / hh : null;
  info.head = {
    bone: name,
    near,
    carried: near ? +(carried / near).toFixed(2) : 0,
    depthOverWidth: +dw.toFixed(2),
    riseOverShoulders: rise === null ? null : +rise.toFixed(2),
    rigidParts: rigid,
  };
  if (headSkin(F, info, own, hidden, rigid, name)) return;
  if (opts.head === 'sunk' && own > 50) {
    const inW = NP.filter(
      (q) => q[0] >= lo[0] - 0.05 && q[0] <= hiB[0] + 0.05 && q[1] >= lo[2] - 0.05 && q[1] <= hiB[2] + 0.05,
    );
    near = inW.length;
    carried = inW.filter((q) => q[2]).length;
    by = {};
    headCarry(info, by, near, carried, inW);
  }
  const top = Object.entries(by)
    .sort((a, b) => b[1] - a[1])
    .slice(0, 2)
    .map(([k, c]) => k + ' ' + c)
    .join(', ');
  sayHead({ F, opts, name, near, carried, own, top, dw, rise, wide: (hiB[0] - lo[0]) / nH, deep: hiB[2] - lo[2] });
}
export function headCheck(json, buffers, F, W, info, opts = {}) {
  const acc = (i) => readAccessor(json, buffers, i),
    sk0 = (json.skins || [])[0];
  if (!sk0 || sk0.inverseBindMatrices === undefined) return;
  if (opts.head === 'none') {
    info.head = { none: true };
    return;
  }
  const joints = sk0.joints,
    names = joints.map((j) => (json.nodes[j] || {}).name || ''),
    hiK = names.findIndex((n) => /head$/i.test(n) && !/end|top|tip/i.test(n));
  if (hiK < 0) return;
  const hi = joints[hiK];
  return headSkinRead({ json, buffers, F, info, opts, acc, sk0, joints, names, hi });
}

export const SHOULDER = { minBlend: 0.1, minTopOverMid: 0.9 };
function armWeights({ S, ak, win, mid, P, Jn, Wt, I, nv, wa, d, shown }) {
  for (let v = 0; v < nv; v++) {
    let w = 0;
    for (let q = 0; q < 4; q++) if (ak.has(Jn[4 * v + q])) w += Wt[4 * v + q];
    wa[v] = w;
    d[v] = Math.hypot(P[3 * v] - S[0], P[3 * v + 1] - S[1], P[3 * v + 2] - S[2]);
  }
  let span = 0,
    a0 = 0,
    b0 = 0;
  const m0 = mid.length;
  for (let t = 0; t + 2 < I.length; t += 3) {
    const a = I[t],
      b = I[t + 1],
      c = I[t + 2];
    if (a === b || b === c || a === c) continue;
    shown[a] = shown[b] = shown[c] = 1;
    if (
      (d[a] < 1.2 * win || d[b] < 1.2 * win || d[c] < 1.2 * win) &&
      Math.max(wa[a], wa[b], wa[c]) >= 0.5 &&
      Math.min(wa[a], wa[b], wa[c]) < 0.5
    )
      span++;
  }
  return { span, a0, b0, m0 };
}
function countBlend(blend, wa, v) {
  if (wa[v] > 0.1 && wa[v] < 0.9) blend++;
  return blend;
}
function armWidthAt({ S, L, u, top, mid, P, wa, v }) {
  if (wa[v] >= 0.5) {
    const tt = (P[3 * v] - S[0]) * u[0] + (P[3 * v + 1] - S[1]) * u[1] + (P[3 * v + 2] - S[2]) * u[2],
      rr = Math.hypot(P[3 * v] - S[0] - u[0] * tt, P[3 * v + 1] - S[1] - u[1] * tt, P[3 * v + 2] - S[2] - u[2] * tt);
    if (tt > 0.08 * L && tt < 0.22 * L) top.push(rr);
    else if (tt > 0.4 * L && tt < 0.6 * L) mid.push(rr);
  }
}
function pastClavicle(nm, kids, kOf, r, s) {
  if (/clavicle|shoulder/i.test(nm(r))) {
    const c = (kids[r] || []).find((c) => kOf.has(c));
    if (c !== undefined) s = c;
  }
  return s;
}
function fatArm(nm, arms, s, L, scan, st) {
  if (!st.joined && st.armNear && !st.body) {
    const m = st.mid.slice().sort((x, y) => x - y),
      ar = m.length ? m[Math.floor(m.length * 0.9)] : 0;
    if (2 * ar > L) {
      const t2 = scan(2 * ar, true);
      t2.top = st.top;
      t2.mid = st.mid;
      st = t2;
    }
  }
  if (!st.armNear) {
    const m = st.mid.slice().sort((x, y) => x - y),
      ar = m.length ? m[Math.floor(m.length * 0.9)] : 0;
    if (1.3 * ar > 0.5 * L) {
      const t2 = scan(1.3 * ar, true);
      t2.top = st.top;
      t2.mid = st.mid;
      st = t2;
    }
  }
  const { near, armNear, blend, joined, top, mid } = st;
  const p90 = (a) => {
      a.sort((x, y) => x - y);
      return a.length ? a[Math.floor(a.length * 0.9)] : 0;
    },
    tm = p90(mid) ? +(p90(top) / p90(mid)).toFixed(2) : null;
  arms.push({ bone: nm(s), near, armNear, joined, blend: near ? +(blend / near).toFixed(2) : 0, topOverMid: tm });
}
function shoulderRead(info, nm, arms, s, L, scan) {
  if (!scan(Infinity).armNear) {
    info.armsUnused ||= [];
    info.armsUnused.push(nm(s));
    return;
  }
  let st = scan(0.5 * L);
  if (!st.body && st.dmin > 0.25 * L && st.dmin < L) {
    const t3 = scan(0.5 * L + st.dmin);
    if (t3.body && t3.joined) {
      t3.top = st.top;
      t3.mid = st.mid;
      st = t3;
    }
  }
  fatArm(nm, arms, s, L, scan, st);
}
function sayShoulders(F, W, info, opts, arms) {
  if (!arms.length) return;
  info.arms = arms;
  if (opts.robot) {
    info.armsRobot = true;
    return;
  }
  const say = ' (arms join smooth and move with the skin; a robot says "robot": true in its .meta.json)';
  for (const a of arms) {
    if (!a.armNear) {
      F(
        'S139',
        'the arm "' +
          a.bone +
          '" has no skin within half an upper arm of its shoulder joint: the arm starts away from the shoulder, a gap or a tube set off the body' +
          say,
      );
      continue;
    }
    if (!a.joined) {
      F(
        'S139',
        'the arm "' +
          a.bone +
          '" shares no triangle with the body at the shoulder: a separate tube laid on the body, a hard edge from the back and the side that cannot move with the skin' +
          say,
      );
      continue;
    }
    if (a.blend < SHOULDER.minBlend)
      F(
        'S139',
        'only ' +
          Math.round(a.blend * 100) +
          '% of the skin at the shoulder of "' +
          a.bone +
          '" blends arm and body (' +
          SHOULDER.minBlend * 100 +
          '% at least): a hard cut that creases instead of bending' +
          say,
      );
    if (a.topOverMid !== null && a.topOverMid < SHOULDER.minTopOverMid)
      W(
        'S139',
        'the arm "' +
          a.bone +
          '" is narrower at its top than at its middle (' +
          a.topOverMid +
          "): a pinched shoulder (a wing's feathers widen its middle, fine for a bird); check it against the art from every side and the back (S233)",
      );
  }
}
function armScan({ T, acc, pr, S, L, u, ak, win, own }) {
  const at = pr.attributes || {};
  if (at.JOINTS_0 === undefined || at.WEIGHTS_0 === undefined || pr.indices === undefined) return;
  const P = acc(at.POSITION),
    Jn = acc(at.JOINTS_0),
    Wt = acc(at.WEIGHTS_0),
    I = acc(pr.indices),
    nv = P.length / 3,
    wa = new Float32Array(nv),
    d = new Float32Array(nv),
    shown = new Uint8Array(nv);
  const { span, m0 } = armWeights({ S, ak, win, mid: T.mid, P, Jn, Wt, I, nv, wa, d, shown });
  let onArm = 0,
    onBody = 0;
  for (let v = 0; v < nv; v++) {
    if (!shown[v]) continue;
    T.dmin = Math.min(T.dmin, d[v]);
    if (d[v] < win) {
      T.near++;
      T.blend = countBlend(T.blend, wa, v);
      if (wa[v] >= 0.5) onArm++;
      else onBody++;
    }
    armWidthAt({ S, L, u, top: T.top, mid: T.mid, P, wa, v });
  }
  T.armNear += onArm;
  T.body += onBody;
  if (onArm && onBody && span && (!own || T.mid.length > m0)) T.joined += span;
}
export function shoulderCheck(json, buffers, F, W, info, opts = {}) {
  const acc = (i) => readAccessor(json, buffers, i),
    sk = (json.skins || [])[0];
  if (!sk || sk.inverseBindMatrices === undefined) return;
  const ARM = /shoulder|clavicle|upper_?arm|^arm/i,
    nm = (i) => (json.nodes[i] || {}).name || '',
    par = {},
    kids = {};
  (json.nodes || []).forEach((n, i) =>
    (n.children || []).forEach((c) => {
      par[c] = i;
      kids[i] ||= [];
      kids[i].push(c);
    }),
  );
  const jp = jointPlaces(json, buffers, sk),
    kOf = new Map(sk.joints.map((j, k) => [j, k])),
    arms = [];
  for (const r of sk.joints.filter(
    (j) => ARM.test(nm(j)) && !ARM.test(nm(par[j])) && !/forearm|lower_?arm|^low_/i.test(nm(j)),
  )) {
    let s = r;
    s = pastClavicle(nm, kids, kOf, r, s);
    const e = (kids[s] || []).find((c) => kOf.has(c));
    if (e === undefined) continue;
    const S = jp[kOf.get(s)],
      ax = jp[kOf.get(e)].map((v, i) => v - S[i]),
      L = Math.hypot(...ax);
    if (L < 1e-4) continue;
    const u = ax.map((v) => v / L),
      ak = new Set(),
      walk = (i) => {
        if (kOf.has(i)) ak.add(kOf.get(i));
        for (const c of kids[i] || []) walk(c);
      };
    walk(r);
    const scan = (win, own) => {
      const T = { near: 0, armNear: 0, blend: 0, joined: 0, body: 0, top: [], mid: [], dmin: Infinity };
      for (const n of json.nodes || []) {
        if (n.mesh === undefined || n.skin === undefined || json.skins[n.skin] !== sk) continue;
        for (const pr of json.meshes[n.mesh].primitives) armScan({ T, acc, pr, S, L, u, ak, win, own });
      }
      return T;
    };
    shoulderRead(info, nm, arms, s, L, scan);
  }
  return sayShoulders(F, W, info, opts, arms);
}
