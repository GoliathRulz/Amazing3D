import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';

export const AUDIT_VIEWS = ['front', 'side', 'back'];
export const AUDIT_PARTS = [
  'silhouette',
  'proportions',
  'head shape',
  'face',
  'face profile',
  'expression and look',
  'eyes',
  'mouth',
  'ears',
  'back of head',
  'hair or fur, feathers, scales',
  'colour match',
  'surface paint and markings',
  'texture',
  'arms',
  'hands',
  'legs and feet',
  'tail',
  'clothing',
  'accessories and props',
  'extra parts',
];
export const EXTRA_COUNTS = ['hands', 'feet', 'fingers', 'toes'];
export const SIDE_STRICT = ['head shape', 'face', 'face profile', 'ears', 'arms', 'expression and look'];
export const ARM_AT = ['shoulder', 'upper arm', 'elbow', 'forearm', 'wrist'];
export const ARM_TOL = 0.05;
export const ARM_LEN_TOL = 0.05;
export const ARM_SEGS = ['upper arm', 'forearm'];
export const HAND_POS_TOL = 0.03;
export const HINGE_MAX = 10;
export const HAND_AT = ['palm width', 'hand length', 'finger length', 'thumb length'];
export const HAND_SIDE_AT = ['palm thickness', 'finger thickness'];
export const HAND_TOL = 0.05;
export const FOOT_AT = ['foot width', 'toe length'];
export const FOOT_SIDE_AT = ['foot length', 'foot height'];
export const FOOT_TOL = 0.05;
export const OUTLINE_MIN = 0.85;
export const ITEM_PARTS = ['clothing', 'accessories and props'];
export const ITEM_TOL = 0.05;
export function signedOff(r) {
  const s = r && r.approved;
  return !!(
    s &&
    String(s.by || '').trim() &&
    /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(String(s.at || '')) &&
    String(s.why || '').trim().length >= 20
  );
}
export const AUDIT_VERDICTS = ['match', 'fixed', 'mismatch', 'n/a'];

export function auditCheck(a, opt = {}) {
  const fails = [],
    open = [];
  if (!a || typeof a !== 'object')
    return {
      ok: false,
      fails: [
        'S150 no art audit: every character is audited against its art, view by view and part by part, before delivery (S247)',
      ],
      open,
    };
  const views = Object.keys(a.art || {});
  for (const v of AUDIT_VIEWS)
    if (!views.includes(v))
      fails.push(
        'S150 the audit has no ' +
          v +
          ' view of the art: every view the art has is audited, front, side and back at least',
      );
  if (opt.exists)
    for (const v of views)
      if (!opt.exists(a.art[v])) fails.push('S150 the ' + v + ' art "' + a.art[v] + '" is not there');
  if (opt.sha && a.sha256 !== opt.sha)
    fails.push("S150 the audit is of another build (its sha256 is not the model's): audit the build being delivered");
  const rows = Array.isArray(a.rows) ? a.rows : [],
    key = (v, p) => v + ' / ' + p,
    have = new Map();
  for (const r of rows) have.set(key(r.view, r.part), r);
  const missing = [];
  for (const v of views)
    for (const p of AUDIT_PARTS) {
      const r = have.get(key(v, p));
      if (!r) {
        missing.push(key(v, p));
        continue;
      }
      if (!AUDIT_VERDICTS.includes(r.verdict)) {
        fails.push('S150 ' + key(v, p) + ': verdict "' + r.verdict + '" is not one of ' + AUDIT_VERDICTS.join(', '));
        continue;
      }
      const so = signedOff(r);
      if (r.verdict === 'mismatch' && !so) {
        open.push(key(v, p) + (r.model ? ': ' + r.model : '') + (r.art ? ' (art: ' + r.art + ')' : ''));
        continue;
      }
      const strict = v === 'side' && SIDE_STRICT.includes(p);
      if (r.verdict === 'n/a') {
        if (!r.why) fails.push('S150 ' + key(v, p) + ' is n/a with no reason');
        else if (p === 'extra parts')
          fails.push('S1131 ' + key(v, p) + ' is n/a: every view is looked over for parts the art does not have');
        else if (strict && !((p === 'ears' || p === 'arms') && /^the art has no/i.test(r.why)))
          fails.push(
            'S150 ' + key(v, p) + ' is n/a: the side view of the ' + p + ' is always audited (the owner 15:21Z)',
          );
        continue;
      }
      if (strict && !r.overlay)
        fails.push('S150 ' + key(v, p) + ": no outline overlay on the art's own side view (`overlay`)");
      else if (strict && opt.exists && !opt.exists(r.overlay))
        fails.push('S150 ' + key(v, p) + ': its overlay "' + r.overlay + '" is not there');
      if (p === 'arms' && (v === 'front' || v === 'side') && !/^(bug|insect|robot)$/i.test(a.kind || '')) {
        const W = Array.isArray(r.widths) ? r.widths : [],
          miss = ARM_AT.filter((at) => !W.some((w) => w.at === at && w.art > 0 && w.model > 0));
        if (miss.length)
          fails.push(
            'S1113 ' +
              key(v, p) +
              ': no art and model arm ' +
              (v === 'side' ? 'thickness' : 'width') +
              ' at ' +
              miss.join(', ') +
              ' (`widths`: [{at, art, model}] in metres)',
          );
        for (const w of W)
          if (w.art > 0 && w.model > 0 && Math.abs(w.model / w.art - 1) > ARM_TOL + 1e-9 && !so)
            fails.push(
              'S1113 ' +
                key(v, p) +
                ' at the ' +
                w.at +
                ': the model is ' +
                Math.round((100 * w.model) / w.art) +
                '% of the art (within ' +
                Math.round(100 * ARM_TOL) +
                '%), ' +
                (w.model < w.art ? 'too skinny' : 'too thick'),
            );
        if (v === 'front') {
          const L = r.length || {};
          if (!(L.art > 0 && L.model > 0))
            fails.push(
              'S1113 ' +
                key(v, p) +
                ': no art and model arm length, shoulder to wrist (`length`: {art, model} in metres)',
            );
          else if (Math.abs(L.model / L.art - 1) > ARM_LEN_TOL + 1e-9 && !so)
            fails.push(
              'S1113 ' +
                key(v, p) +
                ': the arm is ' +
                Math.round((100 * L.model) / L.art) +
                "% of the art's length (within " +
                Math.round(100 * ARM_LEN_TOL) +
                '%), ' +
                (L.model > L.art ? 'too long' : 'too short'),
            );
        }
        if (r.smooth !== true)
          fails.push(
            'S1113 ' +
              key(v, p) +
              ': the shoulder, elbow and wrist joins are not marked smooth (`smooth: true`, no step where the pieces meet)',
          );
        for (const sg of ARM_SEGS) {
          const X = W.filter((w) => w.at === sg && w.by === 'across');
          if (!X.length)
            fails.push(
              'S1134 ' +
                key(v, p) +
                ': the ' +
                sg +
                ' width is not measured across the arm by the tool (tools/artmeasure.py `joints`, widths `by: "across"`)',
            );
          for (const w of X)
            if (!(w.art > 0 && w.model > 0))
              fails.push(
                'S1134 ' +
                  key(v, p) +
                  ': the ' +
                  sg +
                  ' across reads nothing (' +
                  JSON.stringify(w) +
                  '): its joints miss the arm',
              );
        }
        if (v === 'front') {
          const S = Array.isArray(r.segs) ? r.segs : [];
          for (const sg of ARM_SEGS)
            if (!S.some((x) => x.seg === sg && x.art > 0 && x.model > 0))
              fails.push('S1134 ' + key(v, p) + ': no art and model ' + sg + ' length (`segs`, from the joints)');
          for (const x of S)
            if (x.art > 0 && x.model > 0 && Math.abs(x.model / x.art - 1) > ARM_LEN_TOL + 1e-9 && !so)
              fails.push(
                'S1134 ' +
                  key(v, p) +
                  ': the ' +
                  (x.side ? x.side + ' ' : '') +
                  x.seg +
                  ' is ' +
                  Math.round((100 * x.model) / x.art) +
                  "% of the art's length (within " +
                  Math.round(100 * ARM_LEN_TOL) +
                  '%), ' +
                  (x.model > x.art ? 'too long' : 'too short'),
              );
          const H = Array.isArray(r.hands_at) ? r.hands_at : [];
          if (!H.length)
            fails.push('S1134 ' + key(v, p) + ': no hand position against the art (`hands_at`, from the joints)');
          for (const h of H) {
            const d = [0, 1].map((k) => Math.abs((h.model || [])[k] - (h.art || [])[k]));
            if (d.some((x) => !(x <= HAND_POS_TOL + 1e-9)) && !so)
              fails.push(
                'S1134 ' +
                  key(v, p) +
                  ': the ' +
                  (h.side ? h.side + ' ' : '') +
                  'hand stands ' +
                  d.map((x) => Math.round(100 * x)).join(', ') +
                  "% of the height off the art's (across, up; within " +
                  Math.round(100 * HAND_POS_TOL) +
                  '%)',
              );
          }
          const G = r.hinge || {};
          if (!(typeof G.deg === 'number'))
            fails.push(
              'S1134 ' +
                key(v, p) +
                ': no elbow hinge reading (`hinge`: {deg, by: "glbhinge"}, tools/glbhinge.py --report over every view and clip)',
            );
          else if (G.deg > HINGE_MAX)
            fails.push(
              'S1134 ' +
                key(v, p) +
                ': an elbow bends ' +
                G.deg +
                ' degrees off its hinge (at most ' +
                HINGE_MAX +
                '; tools/glbhinge.py fixes it)',
            );
        }
      }
      if (p === 'hands' && (v === 'front' || v === 'side')) {
        const at = v === 'side' ? HAND_SIDE_AT : HAND_AT,
          D = Array.isArray(r.dims) ? r.dims : [],
          miss = at.filter(
            (x) =>
              !D.some(
                (d) =>
                  d.at === x &&
                  ((d.art > 0 && d.model > 0) ||
                    (x === 'thumb length' && d.art === 0 && d.model === 0 && String(d.none || '').trim().length >= 10)),
              ),
          );
        if (miss.length)
          fails.push(
            'S1114 ' + key(v, p) + ': no art and model ' + miss.join(', ') + ' (`dims`: [{at, art, model}] in metres)',
          );
        for (const d of D)
          if (d.art > 0 && d.model > 0 && Math.abs(d.model / d.art - 1) > HAND_TOL + 1e-9 && !so)
            fails.push(
              'S1114 ' +
                key(v, p) +
                ', ' +
                d.at +
                ': the model is ' +
                Math.round((100 * d.model) / d.art) +
                '% of the art (within ' +
                Math.round(100 * HAND_TOL) +
                '%), ' +
                (d.model > d.art ? 'too big (balloon hands)' : 'too small'),
            );
        if (v === 'front') {
          const F = r.fingers || {};
          if (!(F.art > 0 && F.model > 0))
            fails.push(
              'S1114 ' + key(v, p) + ': no finger count, art and model (`fingers`: {art, model}, thumb included)',
            );
          else if (F.art !== F.model)
            fails.push('S1114 ' + key(v, p) + ': the art has ' + F.art + ' fingers, the model ' + F.model);
        }
        if (r.works !== true)
          fails.push(
            'S1114 ' +
              key(v, p) +
              ': the hand is not marked working (`works: true`: open, fist and grip played on it, props gripped)',
          );
      }
      if (p === 'legs and feet' && (v === 'front' || v === 'side')) {
        const at = v === 'side' ? FOOT_SIDE_AT : FOOT_AT,
          D = Array.isArray(r.dims) ? r.dims : [],
          miss = at.filter((x) => !D.some((d) => d.at === x && d.art > 0 && d.model > 0));
        if (miss.length)
          fails.push(
            'S1116 ' + key(v, p) + ': no art and model ' + miss.join(', ') + ' (`dims`: [{at, art, model}] in metres)',
          );
        for (const d of D)
          if (d.art > 0 && d.model > 0 && Math.abs(d.model / d.art - 1) > FOOT_TOL + 1e-9 && !so)
            fails.push(
              'S1116 ' +
                key(v, p) +
                ', ' +
                d.at +
                ': the model is ' +
                Math.round((100 * d.model) / d.art) +
                '% of the art (within ' +
                Math.round(100 * FOOT_TOL) +
                '%), ' +
                (d.model > d.art ? 'too big' : 'too small'),
            );
        if (r.shod !== true) {
          if (v === 'front') {
            const T = r.toes || {};
            if (!(T.art > 0 && T.model > 0))
              fails.push(
                'S1116 ' +
                  key(v, p) +
                  ': no toe count, art and model (`toes`: {art, model}; `shod: true` when the art draws boots)',
              );
            else if (T.art !== T.model)
              fails.push('S1116 ' + key(v, p) + ': the art has ' + T.art + ' toes, the model ' + T.model);
          }
          if (r.split !== true)
            fails.push(
              'S1116 ' +
                key(v, p) +
                ': the toes are not marked split (`split: true`: each toe shaped, split lines in the fur, never a blob foot)',
            );
        }
      }
      if (ITEM_PARTS.includes(p) && v === 'front') {
        const I = Array.isArray(r.items) ? r.items : [];
        if (!I.length)
          fails.push(
            'S1115 ' +
              key(v, p) +
              ': no add-ons listed (`items`: [{name, art, model, fits, clean, material}]; n/a only when the art has none)',
          );
        for (const it of I) {
          const n = key(v, p) + ', ' + (it.name || 'an unnamed item');
          if (!(it.art > 0 && it.model > 0)) fails.push('S1115 ' + n + ': no art and model size in metres');
          else if (Math.abs(it.model / it.art - 1) > ITEM_TOL + 1e-9 && !so)
            fails.push(
              'S1115 ' +
                n +
                ': the model is ' +
                Math.round((100 * it.model) / it.art) +
                '% of the art (within ' +
                Math.round(100 * ITEM_TOL) +
                '%), ' +
                (it.model < it.art ? 'too small' : 'too big'),
            );
          if (it.fits !== true)
            fails.push(
              'S1115 ' + n + ': not marked fitting (`fits: true`: where the art puts it, on the body, no float or gap)',
            );
          if (it.clean !== true)
            fails.push('S1115 ' + n + ': not marked clean (`clean: true`: no clip in any frame, S517)');
          if (!String(it.material || '').trim())
            fails.push('S1115 ' + n + ': no `material` (what it reads as: leather, brass, cotton...)');
        }
      }
      if (p === 'extra parts') {
        if (!Array.isArray(r.extras))
          fails.push(
            'S1131 ' + key(v, p) + ': no `extras` list (what the model shows that the art does not; [] when nothing)',
          );
        else if (r.extras.length)
          fails.push(
            'S1131 ' +
              key(v, p) +
              ': the model has what the art does not, an immediate fail until removed: ' +
              r.extras.join('; '),
          );
        if (v === 'front') {
          const C = r.counts || {};
          for (const k of EXTRA_COUNTS) {
            const c = C[k] || {};
            if (!(Number.isInteger(c.art) && Number.isInteger(c.model)))
              fails.push(
                'S1131 ' +
                  key(v, p) +
                  ': no ' +
                  k +
                  ' count, art and model (`counts.' +
                  k +
                  '`: {art, model}, 0 when the art has none)',
              );
            else if (c.art !== c.model)
              fails.push('S1131 ' + key(v, p) + ': the art has ' + c.art + ' ' + k + ', the model ' + c.model);
          }
        }
      }
      if (p === 'silhouette' && AUDIT_VIEWS.includes(v)) {
        if (!(typeof r.overlap === 'number' && r.overlap > 0))
          fails.push(
            'S1117 ' + key(v, p) + ': no measured outline overlap (`overlap`, from tools/artmeasure.py --audit)',
          );
        else if (r.overlap < OUTLINE_MIN) {
          const ac = r.art_conflict,
            fol = ac && rows.find((q) => q.view === ac.follows && q.part === 'silhouette');
          const settled =
            ac &&
            ac.decided &&
            ac.why &&
            fol &&
            fol !== r &&
            typeof fol.overlap === 'number' &&
            fol.overlap >= OUTLINE_MIN;
          if (!settled && !so)
            fails.push(
              'S1117 ' +
                key(v, p) +
                ': the outlines overlap ' +
                Math.round(100 * r.overlap) +
                '% (at least ' +
                Math.round(100 * OUTLINE_MIN) +
                '%): reshape to the art (rig/creature.py "conform", L500)' +
                (ac ? '; an art_conflict needs decided, why and a followed view whose outline passes' : ''),
            );
        }
      }
      if (p === 'expression and look' && !r.closeup)
        fails.push('S150 ' + key(v, p) + ": no face close-up beside the art's face (`closeup`)");
      else if (p === 'expression and look' && opt.exists && !opt.exists(r.closeup))
        fails.push('S150 ' + key(v, p) + ': its close-up "' + r.closeup + '" is not there');
      if (!r.art || !r.model)
        fails.push(
          'S150 ' + key(v, p) + ': says ' + r.verdict + ' without what the art shows and what the model shows',
        );
      if (r.verdict === 'fixed' && !/^(S\d{3}|L\d{3}|new:\s*\S.{10,})/.test(String(r.rule || '').trim()))
        fails.push(
          'S150 ' +
            key(v, p) +
            ': fixed with no rule: name the S rule that covers it, or "new: what to look for and how to fix it"',
        );
      if (!r.evidence) fails.push('S150 ' + key(v, p) + ': ' + r.verdict + ' with no side-by-side picture');
      else if (opt.exists && !opt.exists(r.evidence))
        fails.push('S150 ' + key(v, p) + ': its side-by-side "' + r.evidence + '" is not there');
    }
  const B = a.below;
  if (!B || !B.evidence)
    fails.push(
      'S1131 no look from below (`below`: {evidence, extras: []}): a leftover between the legs hides from every side view',
    );
  else {
    if (opt.exists && !opt.exists(B.evidence))
      fails.push('S1131 the view from below "' + B.evidence + '" is not there');
    if (!Array.isArray(B.extras)) fails.push('S1131 below: no `extras` list ([] when nothing)');
    else if (B.extras.length)
      fails.push(
        'S1131 below: the model has what the art does not, an immediate fail until removed: ' + B.extras.join('; '),
      );
  }
  if (missing.length)
    fails.push(
      'S150 ' +
        missing.length +
        ' parts not audited: ' +
        missing.slice(0, 12).join('; ') +
        (missing.length > 12 ? ' ...' : ''),
    );
  if (open.length)
    fails.push(
      'S150 ' +
        open.length +
        ' mismatches with the art still open, an immediate fail until fixed: ' +
        open.slice(0, 8).join('; ') +
        (open.length > 8 ? ' ...' : ''),
    );
  return { ok: !fails.length, fails, open, rows: rows.length };
}

export function auditPath(model) {
  return model.replace(/(\.gz)?(\.b64\.txt)?$/, '').replace(/\.(glb|gltf)$/i, '') + '.audit.json';
}
export function shaOf(file) {
  return crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex');
}
export function auditFile(model) {
  const p = auditPath(model),
    dir = path.dirname(p);
  let a = null;
  try {
    a = JSON.parse(fs.readFileSync(p, 'utf8'));
  } catch (e) {
    if (fs.existsSync(p)) return { ok: false, fails: ['S150 ' + p + ' cannot be read: ' + e.message], open: [] };
  }
  return {
    file: p,
    ...auditCheck(a, { sha: shaOf(model), exists: (f) => !!f && fs.existsSync(path.resolve(dir, f)) }),
  };
}

export function eyesFile(model) {
  return gateFile(
    model,
    'eyes',
    'S152',
    'the eye gate',
    'run tools/eyegate.py on this file (L1202)',
    'leftover eye paint and eye shape are both checked before delivery',
  );
}

export function armsFile(model) {
  return gateFile(
    model,
    'arms',
    'S153',
    'the arm paint check',
    'run tools/armpaint.py --record on this file (L1203)',
    'skin or fur painted on the clothes beside the arms is checked before delivery',
    true,
  );
}

export function faceFile(model) {
  return gateFile(
    model,
    'face',
    'S154',
    'the face gate',
    'run tools/facegate.py on this file (L1204)',
    'the face is laid on the art and read row by row before delivery',
    true,
  );
}

export function hindFile(model) {
  return gateFile(
    model,
    'hind',
    'S155',
    'the back leg check',
    'run tools/hindcheck.py --record on this file (L1206)',
    'the form, attachment and movement of the back legs are checked before delivery',
  );
}

export function fitFile(model) {
  return gateFile(
    model,
    'fit',
    'S157',
    'the body fit',
    'run tools/layover.py, then tools/bodyfloor.py on this file (L1333)',
    'every view of the body reaches its fit level, or the owner signs for it, before delivery',
  );
}

function gateFile(model, ext, code, what, run, why, looked = false) {
  const p = auditPath(model).replace(/\.audit\.json$/, '.' + ext + '.json');
  let e;
  try {
    e = JSON.parse(fs.readFileSync(p, 'utf8'));
  } catch {
    return [code + ' no ' + what + ' record: ' + why + ': ' + run];
  }
  if (!e || e.sha256 !== shaOf(model)) return [code + ' the ' + what + ' record is of another build: ' + run];
  if (e.result === 'pass' || (looked && e.result === 'looked' && e.looked && e.looked.shows)) return [];
  return [code + ' ' + what + ' failed: ' + (e.fails || []).join('; ')];
}

export function findsOf(a, from = '') {
  return (a && Array.isArray(a.rows) ? a.rows : [])
    .filter((r) => /^new:/.test(String(r.rule || '').trim()))
    .map((r) => ({
      model: a.model || from,
      view: r.view,
      part: r.part,
      art: r.art,
      model_was: r.model,
      find: String(r.rule)
        .trim()
        .replace(/^new:\s*/, ''),
      evidence: r.evidence,
    }));
}
function walk(d, out = []) {
  for (const e of fs.readdirSync(d, { withFileTypes: true })) {
    const f = path.join(d, e.name);
    if (e.isDirectory()) walk(f, out);
    else if (e.name.endsWith('.audit.json')) out.push(f);
  }
  return out;
}

function template(model, art) {
  const names = ['front', 'side', 'back'],
    A = {};
  art.forEach((f, i) => {
    A[names[i] || path.basename(f).replace(/\.[^.]+$/, '')] = f;
  });
  return {
    model: path.basename(model),
    sha256: shaOf(model),
    kind: '',
    art: A,
    below: { evidence: '', extras: [] },
    rows: Object.keys(A).flatMap((v) =>
      AUDIT_PARTS.map((part) => ({
        view: v,
        part,
        art: '',
        model: '',
        verdict: 'mismatch',
        evidence: '',
        ...(v === 'side' && SIDE_STRICT.includes(part) ? { overlay: '' } : {}),
        ...(part === 'expression and look' ? { closeup: '' } : {}),
        ...(part === 'arms' && v !== 'back'
          ? {
              smooth: false,
              ...(v === 'front' ? { length: { art: 0, model: 0 }, segs: [], hands_at: [], hinge: {} } : {}),
              widths: ARM_AT.map((at) => ({ at, art: 0, model: 0 })),
            }
          : {}),
        ...(part === 'hands' && v !== 'back'
          ? {
              works: false,
              ...(v === 'front' ? { fingers: { art: 0, model: 0 } } : {}),
              dims: (v === 'side' ? HAND_SIDE_AT : HAND_AT).map((at) => ({ at, art: 0, model: 0 })),
            }
          : {}),
        ...(part === 'legs and feet' && v !== 'back'
          ? {
              split: false,
              ...(v === 'front' ? { toes: { art: 0, model: 0 } } : {}),
              dims: (v === 'side' ? FOOT_SIDE_AT : FOOT_AT).map((at) => ({ at, art: 0, model: 0 })),
            }
          : {}),
        ...(ITEM_PARTS.includes(part) && v === 'front'
          ? { items: [{ name: '', art: 0, model: 0, fits: false, clean: false, material: '' }] }
          : {}),
        ...(part === 'extra parts'
          ? {
              extras: null,
              ...(v === 'front'
                ? { counts: Object.fromEntries(EXTRA_COUNTS.map((k) => [k, { art: null, model: null }])) }
                : {}),
            }
          : {}),
      })),
    ),
  };
}

function selfTest() {
  const bad = [],
    full = {
      sha256: 'x',
      art: { front: 'f', side: 's', back: 'b' },
      below: { evidence: 'u.png', extras: [] },
      rows: AUDIT_VIEWS.flatMap((view) =>
        AUDIT_PARTS.map((part) => ({
          view,
          part,
          art: 'a',
          model: 'm',
          verdict: 'match',
          evidence: 'e.png',
          overlay: 'o.png',
          closeup: 'c.png',
          ...(part === 'silhouette' ? { overlap: 0.9 } : {}),
          ...(part === 'arms'
            ? {
                smooth: true,
                length: { art: 0.4, model: 0.4 },
                widths: ARM_AT.map((at) => ({ at, art: 0.05, model: 0.05 })).concat(
                  ARM_SEGS.map((at) => ({ at, art: 0.05, model: 0.05, by: 'across', side: 'R' })),
                ),
                segs: ARM_SEGS.map((seg) => ({ side: 'R', seg, art: 0.2, model: 0.2 })),
                hands_at: [{ side: 'R', art: [-0.2, 0.45], model: [-0.21, 0.46] }],
                hinge: { deg: 0, by: 'glbhinge' },
              }
            : {}),
          ...(part === 'hands'
            ? {
                works: true,
                fingers: { art: 5, model: 5 },
                dims: [...HAND_AT, ...HAND_SIDE_AT].map((at) => ({ at, art: 0.04, model: 0.04 })),
              }
            : {}),
          ...(part === 'legs and feet'
            ? {
                split: true,
                toes: { art: 4, model: 4 },
                dims: [...FOOT_AT, ...FOOT_SIDE_AT].map((at) => ({ at, art: 0.08, model: 0.08 })),
              }
            : {}),
          ...(ITEM_PARTS.includes(part)
            ? {
                items: [
                  { name: 'belt', art: 0.9, model: 0.9, fits: true, clean: true, material: 'leather' },
                  { name: 'shells', art: 0.07, model: 0.07, fits: true, clean: true, material: 'brass and card' },
                ],
              }
            : {}),
          ...(part === 'extra parts'
            ? {
                extras: [],
                counts: {
                  hands: { art: 2, model: 2 },
                  feet: { art: 2, model: 2 },
                  fingers: { art: 5, model: 5 },
                  toes: { art: 4, model: 4 },
                },
              }
            : {}),
        })),
      ),
    };
  if (!auditCheck(full, { sha: 'x' }).ok) bad.push('a full audit with every part matching must pass');
  if (auditCheck(null).ok) bad.push('no audit must fail');
  if (auditCheck(full, { sha: 'y' }).ok) bad.push('an audit of another build must fail');
  const one = JSON.parse(JSON.stringify(full));
  one.rows[3].verdict = 'mismatch';
  if (auditCheck(one, { sha: 'x' }).ok) bad.push('an open mismatch must fail');
  const gap = JSON.parse(JSON.stringify(full));
  gap.rows.pop();
  if (auditCheck(gap, { sha: 'x' }).ok) bad.push('a part not audited must fail');
  const na = JSON.parse(JSON.stringify(full));
  na.rows[0] = { ...na.rows[0], verdict: 'n/a' };
  if (auditCheck(na, { sha: 'x' }).ok) bad.push('n/a without a reason must fail');
  const fx = JSON.parse(JSON.stringify(full));
  fx.rows[2].verdict = 'fixed';
  if (auditCheck(fx, { sha: 'x' }).ok) bad.push('a fix with no rule must fail');
  fx.rows[2].rule = 'new: ears read flat from the side; cup them and paint the hollow';
  if (!auditCheck(fx, { sha: 'x' }).ok || findsOf(fx).length !== 1)
    bad.push('a fix with a new rule must pass and be listed as a find');
  const sd = JSON.parse(JSON.stringify(full));
  const fp = sd.rows.find((r) => r.view === 'side' && r.part === 'face profile');
  fp.verdict = 'n/a';
  fp.why = 'not needed';
  if (auditCheck(sd, { sha: 'x' }).ok) bad.push('a side face profile marked n/a must fail');
  const ov = JSON.parse(JSON.stringify(full));
  delete ov.rows.find((r) => r.view === 'side' && r.part === 'arms').overlay;
  if (auditCheck(ov, { sha: 'x' }).ok) bad.push('a side arms row with no overlay must fail');
  const cu = JSON.parse(JSON.stringify(full));
  delete cu.rows.find((r) => r.part === 'expression and look').closeup;
  if (auditCheck(cu, { sha: 'x' }).ok) bad.push('an expression row with no close-up must fail');
  const ne = JSON.parse(JSON.stringify(full));
  const ea = ne.rows.find((r) => r.view === 'side' && r.part === 'ears');
  ea.verdict = 'n/a';
  ea.why = 'the art has no ears (a slime)';
  if (!auditCheck(ne, { sha: 'x' }).ok) bad.push('side ears n/a when the art has none must pass');
  const sk = JSON.parse(JSON.stringify(full));
  sk.rows.find((r) => r.view === 'front' && r.part === 'arms').widths[2].model = 0.035;
  if (auditCheck(sk, { sha: 'x' }).ok) bad.push("an arm 70% of the art's width must fail");
  sk.kind = 'robot';
  if (!auditCheck(sk, { sha: 'x' }).ok) bad.push("a robot's arms are exempt from the arm rule");
  const w8 = JSON.parse(JSON.stringify(full));
  w8.rows.find((r) => r.view === 'front' && r.part === 'arms').widths[0].model = 0.054;
  if (auditCheck(w8, { sha: 'x' }).ok) bad.push('an arm 8% wider than the art must fail (S1130: within 5%)');
  const w5 = JSON.parse(JSON.stringify(full));
  w5.rows.find((r) => r.view === 'front' && r.part === 'arms').widths[0].model = 0.0525;
  if (!auditCheck(w5, { sha: 'x' }).ok) bad.push('an arm exactly 5% wider than the art is within 5% (S1130)');
  const i8 = JSON.parse(JSON.stringify(full));
  i8.rows.find((r) => r.view === 'front' && r.part === 'clothing').items[1].model = 0.0756;
  if (auditCheck(i8, { sha: 'x' }).ok) bad.push('an add-on 8% bigger than the art must fail (S1130)');
  const lg = JSON.parse(JSON.stringify(full));
  lg.rows.find((r) => r.view === 'front' && r.part === 'arms').length.model = 0.46;
  if (auditCheck(lg, { sha: 'x' }).ok) bad.push('an arm 15% longer than the art must fail');
  const nw = JSON.parse(JSON.stringify(full));
  delete nw.rows.find((r) => r.view === 'side' && r.part === 'arms').widths;
  if (auditCheck(nw, { sha: 'x' }).ok) bad.push('side arms with no measured thickness must fail');
  const bh = JSON.parse(JSON.stringify(full));
  bh.rows.find((r) => r.view === 'front' && r.part === 'hands').dims[0].model = 0.05;
  if (auditCheck(bh, { sha: 'x' }).ok) bad.push('a palm 25% wider than the art (balloon hands) must fail');
  bh.kind = 'robot';
  if (auditCheck(bh, { sha: 'x' }).ok) bad.push('no kind is exempt from the hand rule');
  const fc = JSON.parse(JSON.stringify(full));
  fc.rows.find((r) => r.view === 'front' && r.part === 'hands').fingers.model = 4;
  if (auditCheck(fc, { sha: 'x' }).ok) bad.push('a finger count off the art must fail');
  const wk = JSON.parse(JSON.stringify(full));
  delete wk.rows.find((r) => r.view === 'side' && r.part === 'hands').works;
  if (auditCheck(wk, { sha: 'x' }).ok) bad.push('a hand not marked working must fail');
  const nh = JSON.parse(JSON.stringify(full));
  for (const r of nh.rows.filter((r) => r.part === 'hands')) {
    r.verdict = 'n/a';
    r.why = 'the art has no hands (hooves)';
  }
  if (!auditCheck(nh, { sha: 'x' }).ok) bad.push('hands n/a when the art has none must pass');
  const bl = JSON.parse(JSON.stringify(full));
  bl.rows.find((r) => r.view === 'front' && r.part === 'legs and feet').split = false;
  if (auditCheck(bl, { sha: 'x' }).ok) bad.push('a blob foot with no toe split must fail');
  bl.rows.find((r) => r.view === 'front' && r.part === 'legs and feet').shod = true;
  if (!auditCheck(bl, { sha: 'x' }).ok) bad.push('a booted foot needs no toe split');
  const tc = JSON.parse(JSON.stringify(full));
  tc.rows.find((r) => r.view === 'front' && r.part === 'legs and feet').toes.model = 0;
  if (auditCheck(tc, { sha: 'x' }).ok) bad.push('a bare foot with no toe count must fail');
  const fl = JSON.parse(JSON.stringify(full));
  fl.rows.find((r) => r.view === 'side' && r.part === 'legs and feet').dims[0].model = 0.1;
  if (auditCheck(fl, { sha: 'x' }).ok) bad.push('a foot 25% longer than the art must fail');
  const sh = JSON.parse(JSON.stringify(full));
  sh.rows.find((r) => r.view === 'front' && r.part === 'accessories and props').items[1].model = 0.04;
  if (auditCheck(sh, { sha: 'x' }).ok) bad.push("shells 57% of the art's size must fail");
  const bt = JSON.parse(JSON.stringify(full));
  bt.rows.find((r) => r.view === 'front' && r.part === 'clothing').items[0].fits = false;
  if (auditCheck(bt, { sha: 'x' }).ok) bad.push('a belt not fitting must fail');
  const mt = JSON.parse(JSON.stringify(full));
  mt.rows.find((r) => r.view === 'front' && r.part === 'clothing').items[0].material = '';
  if (auditCheck(mt, { sha: 'x' }).ok) bad.push('an add-on with no material must fail');
  const ni = JSON.parse(JSON.stringify(full));
  ni.rows.find((r) => r.view === 'front' && r.part === 'accessories and props').items = [];
  if (auditCheck(ni, { sha: 'x' }).ok) bad.push('an accessories row listing nothing must fail');
  const ol = JSON.parse(JSON.stringify(full));
  ol.rows.find((r) => r.view === 'side' && r.part === 'silhouette').overlap = 0.62;
  if (auditCheck(ol, { sha: 'x' }).ok) bad.push('a side outline overlapping the art 62% must fail');
  {
    const ac = JSON.parse(JSON.stringify(full)),
      sd = ac.rows.find((r) => r.view === 'side' && r.part === 'silhouette'),
      fr = ac.rows.find((r) => r.view === 'front' && r.part === 'silhouette');
    fr.overlap = 0.9;
    sd.overlap = 0.53;
    sd.art_conflict = { decided: 'the owner 11-21 04:16Z', follows: 'front', why: 'the side art sweeps the wings back' };
    if (!auditCheck(ac, { sha: 'x' }).ok)
      bad.push("a side outline the art itself contradicts, with the owner's pick and a passing front, must pass (L655)");
    fr.overlap = 0.8;
    if (auditCheck(ac, { sha: 'x' }).ok) bad.push('an art_conflict whose followed view fails must fail (L655)');
    fr.overlap = 0.9;
    delete sd.art_conflict.decided;
    if (auditCheck(ac, { sha: 'x' }).ok) bad.push('an art_conflict nobody decided must fail (L655)');
  }
  {
    const so = JSON.parse(JSON.stringify(full)),
      sr = so.rows.find((r) => r.view === 'side' && r.part === 'silhouette'),
      fr2 = so.rows.find((r) => r.view === 'side' && r.part === 'legs and feet'),
      mr = so.rows.find((r) => r.view === 'front' && r.part === 'texture');
    const ok = { by: 'the owner', at: '2026-11-23T20:46Z', why: 'seen in the viewer beside the art; approved as built' };
    sr.overlap = 0.62;
    fr2.dims[0].model = 0.1;
    mr.verdict = 'mismatch';
    if (auditCheck(so, { sha: 'x' }).ok) bad.push('an unsigned mismatch and measures off the art must fail (L693)');
    sr.approved = fr2.approved = mr.approved = ok;
    if (!auditCheck(so, { sha: 'x' }).ok)
      bad.push('rows the owner signed off must pass (L693): ' + auditCheck(so, { sha: 'x' }).fails[0]);
    sr.approved = { by: 'the owner', at: 'today', why: 'x' };
    if (auditCheck(so, { sha: 'x' }).ok) bad.push('a sign-off with no time or why must fail (L693)');
    sr.approved = ok;
    delete sr.overlap;
    if (auditCheck(so, { sha: 'x' }).ok) bad.push('a sign-off never stands for a missing measure (L693)');
  }
  delete ol.rows.find((r) => r.view === 'side' && r.part === 'silhouette').overlap;
  if (auditCheck(ol, { sha: 'x' }).ok) bad.push('a silhouette with no measured overlap must fail');
  const xa = JSON.parse(JSON.stringify(full));
  xa.rows.find((r) => r.view === 'front' && r.part === 'extra parts').extras = [
    'a second hand hanging under the carved fist',
  ];
  if (auditCheck(xa, { sha: 'x' }).ok) bad.push('a model with a part the art does not have must fail (S1131)');
  const xb = JSON.parse(JSON.stringify(full));
  delete xb.below;
  if (auditCheck(xb, { sha: 'x' }).ok) bad.push('an audit with no look from below must fail (S1131)');
  const xc = JSON.parse(JSON.stringify(full));
  xc.below.extras = ['finger-like carve leftovers between the legs'];
  if (auditCheck(xc, { sha: 'x' }).ok) bad.push('a leftover seen from below must fail (S1131)');
  const xd = JSON.parse(JSON.stringify(full));
  xd.rows.find((r) => r.view === 'front' && r.part === 'extra parts').counts.hands.model = 4;
  if (auditCheck(xd, { sha: 'x' }).ok) bad.push('four hands where the art has two must fail (S1131)');
  const xe = JSON.parse(JSON.stringify(full));
  const xr = xe.rows.find((r) => r.view === 'back' && r.part === 'extra parts');
  xr.verdict = 'n/a';
  xr.why = 'nothing to see';
  if (auditCheck(xe, { sha: 'x' }).ok) bad.push('an extra parts row marked n/a must fail (S1131)');
  const xf = JSON.parse(JSON.stringify(full));
  delete xf.rows.find((r) => r.view === 'side' && r.part === 'extra parts').extras;
  if (auditCheck(xf, { sha: 'x' }).ok) bad.push('an extra parts row with no extras list must fail (S1131)');
  const fa = (o) => o.rows.find((r) => r.view === 'front' && r.part === 'arms');
  const am = JSON.parse(JSON.stringify(full));
  fa(am).widths = fa(am).widths.filter((w) => w.by !== 'across');
  if (auditCheck(am, { sha: 'x' }).ok) bad.push('arm widths not measured across by the tool must fail (S1134)');
  const as = JSON.parse(JSON.stringify(full));
  fa(as).widths.find((w) => w.by === 'across' && w.at === 'upper arm').model = 0.035;
  if (auditCheck(as, { sha: 'x' }).ok) bad.push('an upper arm 70% of the art across must fail (S1134)');
  const sl = JSON.parse(JSON.stringify(full));
  fa(sl).segs[1].model = 0.23;
  if (auditCheck(sl, { sha: 'x' }).ok) bad.push('a forearm 15% longer than the art must fail (S1134)');
  const sn = JSON.parse(JSON.stringify(full));
  delete fa(sn).segs;
  if (auditCheck(sn, { sha: 'x' }).ok) bad.push('no segment lengths must fail (S1134)');
  const hp = JSON.parse(JSON.stringify(full));
  fa(hp).hands_at[0].model = [-0.2, 0.52];
  if (auditCheck(hp, { sha: 'x' }).ok) bad.push("a hand 7% of the height above the art's must fail (S1134)");
  const hn = JSON.parse(JSON.stringify(full));
  delete fa(hn).hands_at;
  if (auditCheck(hn, { sha: 'x' }).ok) bad.push('no hand position must fail (S1134)');
  const hg = JSON.parse(JSON.stringify(full));
  fa(hg).hinge = { deg: 70, by: 'glbhinge' };
  if (auditCheck(hg, { sha: 'x' }).ok) bad.push('an elbow 70 degrees off its hinge must fail (S1134)');
  const nt = JSON.parse(JSON.stringify(full)),
    fh = (a) => a.rows.find((r) => r.view === 'front' && r.part === 'hands');
  fh(nt).dims = fh(nt).dims.map((d) =>
    d.at === 'thumb length' ? { at: d.at, art: 0, model: 0, none: 'the art draws four fingers and no thumb' } : d,
  );
  if (!auditCheck(nt, { sha: 'x' }).ok)
    bad.push('a hand with no thumb in the art and none built, said so, must pass (L801)');
  const nu = JSON.parse(JSON.stringify(nt));
  fh(nu).dims.find((d) => d.at === 'thumb length').model = 0.1;
  if (auditCheck(nu, { sha: 'x' }).ok) bad.push('a thumb the art does not draw must fail (L801)');
  const hz = JSON.parse(JSON.stringify(full));
  delete fa(hz).hinge;
  if (auditCheck(hz, { sha: 'x' }).ok) bad.push('no hinge reading must fail (S1134)');
  hz.kind = 'robot';
  if (!auditCheck(hz, { sha: 'x' }).ok) bad.push('a robot is exempt from the arm measure as from S1113');
  const ev = JSON.parse(JSON.stringify(full));
  ev.rows[1].evidence = '';
  if (auditCheck(ev, { sha: 'x' }).ok) bad.push('a match with no side-by-side must fail');
  console.log('artaudit: self-test ' + (bad.length ? 'FAILS: ' + bad.join('; ') : 'passes'));
  return bad.length ? 1 : 0;
}

if (process.argv[1] && path.resolve(process.argv[1]) === path.resolve(new URL(import.meta.url).pathname)) {
  const a = process.argv.slice(2);
  if (a.includes('--self-test')) process.exit(selfTest());
  if (a.includes('--finds')) {
    const all = a
      .filter((x) => !x.startsWith('--'))
      .flatMap((d) => (fs.statSync(d).isDirectory() ? walk(d) : [d]))
      .flatMap((f) => {
        try {
          return findsOf(JSON.parse(fs.readFileSync(f, 'utf8')), f);
        } catch {
          return [];
        }
      });
    if (a.includes('--json')) console.log(JSON.stringify(all, null, 1));
    else {
      console.log(all.length + ' new finds');
      for (const f of all) console.log('- ' + f.model + ', ' + f.view + ' / ' + f.part + ': ' + f.find);
    }
    process.exit(0);
  }
  const model = a.find((x) => !x.startsWith('--'));
  if (!model) {
    console.log(
      'usage: node tools/artaudit.mjs <model.glb> [--json] | --template front.png side.png back.png | --self-test',
    );
    process.exit(2);
  }
  if (a.includes('--template')) {
    const art = a.slice(a.indexOf('--template') + 1).filter((x) => !x.startsWith('--'));
    const p = auditPath(model);
    if (fs.existsSync(p)) {
      console.log(p + ' is already there; not written');
      process.exit(2);
    }
    fs.writeFileSync(p, JSON.stringify(template(model, art), null, 1));
    console.log('wrote ' + p + ': fill every row, then run this again');
    process.exit(0);
  }
  const r = auditFile(model);
  if (a.includes('--json')) console.log(JSON.stringify(r, null, 1));
  else {
    console.log(model + ': ' + (r.ok ? 'art audit pass (' + r.rows + ' rows)' : 'FAIL S247 art audit'));
    for (const f of r.fails) console.log('  FAIL ' + f);
  }
  process.exit(r.ok ? 0 : 1);
}
