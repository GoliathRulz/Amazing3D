// harness/amazing3d/artaudit.mjs - GENERATED from the Character Rig Kit's art audit (its pure check). Never edit by
// hand: a new kit release brings a new copy (harness/amazing3d/README.md, "Where the rules come from").
// Flow: auditCheck() reads one audit, view by view and part by part, and returns its verdict and every fault.
// Works with: desk.mjs and the studio, which both show the verdict.
export const AUDIT_VIEWS = ['front', 'side', 'back'];
// the parts of a figure an audit scores one by one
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
// THE EXTRA PARTS RULE (S1131, L540): the model has nothing the art does not. Every view's `extra parts` row lists what
// the model shows that the art does not (`extras`, empty to pass: a second hand, stray fingers, toes or paws, a carved
// prop or limb left beside its built copy), and is never n/a. The front row counts hands, feet, fingers on a hand and
// toes on a foot in the art and in the model (`counts`, each {art, model}, equal; 0 when the art has none). And the
// model is looked at from BELOW (`below`: {evidence, extras: []}), where a carve's leftover between the legs hides from
// every side view.
export const EXTRA_COUNTS = ['hands', 'feet', 'fingers', 'toes'];
// THE SIDE IS AUDITED AS HARD AS THE FRONT (S247): in the side view these parts are never n/a (ears and arms only when
// the art has none: a `why` starting "the art has no"), and each needs an outline overlay laid on the art's own side
// (`overlay`); the expression row in every view needs a face close-up beside the art's face (`closeup`).
export const SIDE_STRICT = ['head shape', 'face', 'face profile', 'ears', 'arms', 'expression and look'];
// THE ARM RULE (S1113): the front and side arms rows carry `widths`, the art's and the model's arm width in metres at
// each of ARM_AT (front: width, side: thickness), each within ARM_TOL of the art, and `smooth: true` (shoulder, elbow
// and wrist joins without a step).
// An audit whose `kind` is bug, insect or robot, or an arms row that is n/a because the art has none, is exempt.
export const ARM_AT = ['shoulder', 'upper arm', 'elbow', 'forearm', 'wrist'];
// THE 5% RULE (S1130): every measured size (arm widths and length, hand, foot and add-on sizes) is within 5% of the
// art; aim for 99 to 100%. A reading taken by eye on a grid says its grid in `by`, and the grid is fine enough to tell
// 5% (a 2 mm grid at 4x on anything under 10 cm, L533).
export const ARM_TOL = 0.05;
// arm LENGTH too: the front arms row's `length` {art, model}, shoulder to wrist in metres on one scale, within
// ARM_LEN_TOL
export const ARM_LEN_TOL = 0.05;
// THE ARM MEASURE (S1134, L604): the front and side arms rows carry widths at the upper arm and the forearm taken
// ACROSS the arm by tools/artmeasure.py (`by: "across"`, from the joints; a level line read a sloping arm wide and
// passed a gun carrier's thin sleeves, L601), each within ARM_TOL; the front row carries `segs` [{side, seg, art,
// model}],
// the upper arm and the forearm's lengths, each within ARM_LEN_TOL, `hands_at` [{side, art: [x, y], model: [x, y]}],
// where each hand stands against the figure in shares of its height, within HAND_POS_TOL each way, and `hinge` {deg,
// by: "glbhinge"}, the worst sideways elbow over the views and clips (tools/glbhinge.py --report), at most HINGE_MAX.
// Same exemptions as S1113.
export const ARM_SEGS = ['upper arm', 'forearm'];
export const HAND_POS_TOL = 0.03;
export const HINGE_MAX = 10;
// THE HAND RULE (S1114): the front and side hands rows carry `dims`, the art's and the model's hand measures in metres
// at each of HAND_AT (front) or HAND_SIDE_AT (side), each within HAND_TOL of the art; the front row carries `fingers`
// {art, model} (the same count, thumb included) and both rows `works: true` (open, fist and grip poses played on the
// built hand, S4). Only a hands row that is n/a because the art has none is exempt; no kind is.
export const HAND_AT = ['palm width', 'hand length', 'finger length', 'thumb length'];
export const HAND_SIDE_AT = ['palm thickness', 'finger thickness'];
export const HAND_TOL = 0.05;
// THE ADD-ON RULE (S1115): the front clothing and accessories rows list every add-on in `items` [{name, art, model,
// fits, clean, material}]: its size in the art and on the model in metres within ITEM_TOL, `fits: true` (sits where the
// art puts it, follows the body, no float or gap),
// `clean: true` (no clip with the body or another piece in any frame, S517) and `material`, what it reads as (leather,
// brass, cotton...), built and painted as that material (S234). Only a row the art has none of is n/a.
// THE FOOT RULE (S1116): the front and side legs-and-feet rows carry `dims` at FOOT_AT (front) or FOOT_SIDE_AT (side)
// within FOOT_TOL, and, unless `shod: true` (boots or shoes the art draws), the front row `toes` {art, model} (the same
// count) and both rows `split: true` (each toe shaped, with the split lines or gaps, in the fur for a furred foot).
// Only a row the art has no feet in is n/a.
export const FOOT_AT = ['foot width', 'toe length'];
export const FOOT_SIDE_AT = ['foot length', 'foot height'];
export const FOOT_TOL = 0.05;
// THE OUTLINE RULE (S1117, L500): each view's silhouette row carries `overlap`, the share of the art's and the model's
// outlines that lie over each other (intersection over union) when tools/artmeasure.py lays them on one metre scale, at
// OUTLINE_MIN or more. An eye read of a turntable passed models whose side was 15% thin or a third off (Slimeling 81%,
// Ironhoof
// 62%).
export const OUTLINE_MIN = 0.85;
export const ITEM_PARTS = ['clothing', 'accessories and props'];
export const ITEM_TOL = 0.05;
// THE SIGNED EXCEPTION (L693): a row may carry `approved`: {by, at, why}, the owner who saw the build beside the art,
// when (date and time) and why it stands (20 characters or more). Such a row passes on a mismatch verdict and on a
// measure outside its tolerance (outline overlap, arm, hand, foot and add-on sizes, hand places), and keeps its honest
// wording and numbers. Nothing else is excused: a missing measure, count or picture, an extra part, an unsplit foot
// still fail; and the audit's sha256 ties the sign-off to one build, so a rebuild needs a new one.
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

// the audit covers every view, its art is there and it is of this very build
function auditFor(a, opt, fails, views) {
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
}
// says when an n/a row has no reason or one that is not allowed
function reasonGood(fails, key, v, p, r, strict) {
  if (!r.why) fails.push('S150 ' + key(v, p) + ' is n/a with no reason');
  else if (p === 'extra parts')
    fails.push('S1131 ' + key(v, p) + ' is n/a: every view is looked over for parts the art does not have');
  else if (strict && !((p === 'ears' || p === 'arms') && /^the art has no/i.test(r.why)))
    fails.push('S150 ' + key(v, p) + ' is n/a: the side view of the ' + p + ' is always audited');
}
// files an open mismatch or an n/a row and answers true when the row needs no more checks
function openOrNotApplicable({ opt, fails, open, key, v, p, r, so }) {
  if (r.verdict === 'mismatch' && !so) {
    open.push(key(v, p) + (r.model ? ': ' + r.model : '') + (r.art ? ' (art: ' + r.art + ')' : ''));
    return true;
  }
  const strict = v === 'side' && SIDE_STRICT.includes(p);
  if (r.verdict === 'n/a') {
    reasonGood(fails, key, v, p, r, strict);
    return true;
  }
  if (strict && !r.overlay)
    fails.push('S150 ' + key(v, p) + ": no outline overlay on the art's own side view (`overlay`)");
  else if (strict && opt.exists && !opt.exists(r.overlay))
    fails.push('S150 ' + key(v, p) + ': its overlay "' + r.overlay + '" is not there');
  return false;
}
// S1113: the arm's length, shoulder to wrist, within reach of the art's
function armLength(fails, row, L, so) {
  if (!(L.art > 0 && L.model > 0))
    fails.push('S1113 ' + row + ': no art and model arm length, shoulder to wrist (`length`: {art, model} in metres)');
  else if (Math.abs(L.model / L.art - 1) > ARM_LEN_TOL + 1e-9 && !so)
    fails.push(
      'S1113 ' +
        row +
        ': the arm is ' +
        Math.round((100 * L.model) / L.art) +
        "% of the art's length (within " +
        Math.round(100 * ARM_LEN_TOL) +
        '%), ' +
        (L.model > L.art ? 'too long' : 'too short'),
    );
}
// S1113: each width and the whole length within reach of the art's
function armNumbers(fails, key, v, p, r, so, W) {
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
  if (v === 'front') armLength(fails, key(v, p), r.length || {}, so);
}
// S1134: one part of the arm, its length within reach of the art's
function segmentLength(fails, row, x, so) {
  if (x.art > 0 && x.model > 0 && Math.abs(x.model / x.art - 1) > ARM_LEN_TOL + 1e-9 && !so)
    fails.push(
      'S1134 ' +
        row +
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
}
// S1134: each hand stands where the art's does, as a share of the height
function handPlaces(fails, row, r, so) {
  const H = Array.isArray(r.hands_at) ? r.hands_at : [];
  if (!H.length) fails.push('S1134 ' + row + ': no hand position against the art (`hands_at`, from the joints)');
  for (const h of H) {
    const d = [0, 1].map((k) => Math.abs((h.model || [])[k] - (h.art || [])[k]));
    if (d.some((x) => Number.isNaN(x) || x > HAND_POS_TOL + 1e-9) && !so)
      fails.push(
        'S1134 ' +
          row +
          ': the ' +
          (h.side ? h.side + ' ' : '') +
          'hand stands ' +
          d.map((x) => Math.round(100 * x)).join(', ') +
          "% of the height off the art's (across, up; within " +
          Math.round(100 * HAND_POS_TOL) +
          '%)',
      );
  }
}
// S1134: the arm's two lengths, the hands' places and the elbows' hinge
function armPlaces(fails, key, v, p, r, so) {
  const S = Array.isArray(r.segs) ? r.segs : [];
  for (const sg of ARM_SEGS)
    if (!S.some((x) => x.seg === sg && x.art > 0 && x.model > 0))
      fails.push('S1134 ' + key(v, p) + ': no art and model ' + sg + ' length (`segs`, from the joints)');
  for (const x of S) segmentLength(fails, key(v, p), x, so);
  handPlaces(fails, key(v, p), r, so);
  const G = r.hinge || {};
  if (typeof G.deg !== 'number')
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
// S1113 and S1134: the arms' widths and lengths, the hands' places and the elbows' hinge
function armsRow(fails, key, v, p, r, so) {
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
  armNumbers(fails, key, v, p, r, so, W);
  if (r.smooth !== true)
    fails.push(
      'S1113 ' +
        key(v, p) +
        ': the shoulder, elbow and wrist joins are not marked smooth (`smooth: true`, no step where the pieces meet)',
    );
  // S1134: the upper arm and forearm measured across by the tool, their lengths, the hands' places, the elbows'
  // hinge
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
    armPlaces(fails, key, v, p, r, so);
  }
}
// S1114: the hand's measures against the art, a hand with no thumb said so
function handDims(fails, key, v, p, r, so) {
  // (L801) a hand the art draws with no thumb (Dirge Bell's four bone fingers) is built with none (creature.py
  // `thumb: false`) and says so: thumb length {art: 0, model: 0, none: why}; a thumb on one side only still fails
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
}
// S1114: the hand's measures, its fingers and whether it works
function handsRow(fails, key, v, p, r, so) {
  handDims(fails, key, v, p, r, so);
  if (v === 'front') {
    const F = r.fingers || {};
    if (!(F.art > 0 && F.model > 0))
      fails.push('S1114 ' + key(v, p) + ': no finger count, art and model (`fingers`: {art, model}, thumb included)');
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
// S1116: the toes counted and split as in the art
function toesRight(fails, key, v, p, r) {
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
// S1116: the foot's measures and its toes
function feetRow(fails, key, v, p, r, so) {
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
  toesRight(fails, key, v, p, r);
}
// S1115: one add-on's size, fit, edges and material
function oneItem(fails, so, it, n) {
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
  if (it.clean !== true) fails.push('S1115 ' + n + ': not marked clean (`clean: true`: no clip in any frame, S517)');
}
// S1115: every add-on's size, fit, edges and material
function itemsRow(fails, key, v, p, r, so) {
  const I = Array.isArray(r.items) ? r.items : [];
  if (!I.length)
    fails.push(
      'S1115 ' +
        key(v, p) +
        ': no add-ons listed (`items`: [{name, art, model, fits, clean, material}]; n/a only when the art has none)',
    );
  for (const it of I) {
    const n = key(v, p) + ', ' + (it.name || 'an unnamed item');
    oneItem(fails, so, it, n);
    if (!String(it.material || '').trim())
      fails.push('S1115 ' + n + ': no `material` (what it reads as: leather, brass, cotton...)');
  }
}
// S1131: nothing on the model that the art does not show
function extrasRow(fails, key, v, p, r) {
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
// S1117: the measured overlap is there and high enough, or the owner settled it
function outlineOverlap(fails, rows, key, v, p, r, so) {
  if (!(typeof r.overlap === 'number' && r.overlap > 0))
    fails.push('S1117 ' + key(v, p) + ': no measured outline overlap (`overlap`, from tools/artmeasure.py --audit)');
  else if (r.overlap < OUTLINE_MIN) {
    // (L655) `art_conflict`: {decided, follows, why}: the art's own views disagree (Moth Matron's side draws the
    // wings swept back broadside while her front spreads them), the owner picked the view the model follows, and
    // that view's outline passes. Only then does this view's outline stand noted, not failed; a conflict nobody
    // decided, or one whose followed view fails too, still fails
    const ac = r.art_conflict,
      fol = ac && rows.find((q) => q.view === ac.follows && q.part === 'silhouette');
    const settled =
      ac && ac.decided && ac.why && fol && fol !== r && typeof fol.overlap === 'number' && fol.overlap >= OUTLINE_MIN;
    // `so` (L693): measured, below the line, and signed off by the owner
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
// S1117: how much of the outline overlaps the art's
function outlineRow(fails, rows, key, v, p, r, so) {
  if (p === 'silhouette' && AUDIT_VIEWS.includes(v)) {
    outlineOverlap(fails, rows, key, v, p, r, so);
  }
}
// S150: the close-up, the words, the rule and the picture that back a verdict
function evidenceRow(opt, fails, key, v, p, r) {
  if (p === 'expression and look' && !r.closeup)
    fails.push('S150 ' + key(v, p) + ": no face close-up beside the art's face (`closeup`)");
  else if (p === 'expression and look' && opt.exists && !opt.exists(r.closeup))
    fails.push('S150 ' + key(v, p) + ': its close-up "' + r.closeup + '" is not there');
  if (!r.art || !r.model)
    fails.push('S150 ' + key(v, p) + ': says ' + r.verdict + ' without what the art shows and what the model shows');
  // every fix names the rule that covers it, or a new one ("new: what to look for, how to fix") that the kit turns
  // into a rule and an Amazing3D rules-engine entry (L378)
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
// checks the hands, the feet, the add-ons and the extra parts
function lowerRows(fails, key, v, p, r, so) {
  if (p === 'hands' && (v === 'front' || v === 'side')) {
    handsRow(fails, key, v, p, r, so);
  }
  if (p === 'legs and feet' && (v === 'front' || v === 'side')) {
    feetRow(fails, key, v, p, r, so);
  }
  if (ITEM_PARTS.includes(p) && v === 'front') {
    itemsRow(fails, key, v, p, r, so);
  }
  if (p === 'extra parts') {
    extrasRow(fails, key, v, p, r);
  }
}
// checks one row of the audit: its verdict, its measures and its evidence
function auditRow({ a, opt, fails, open, rows, key, missing, v, p, r }) {
  if (!r) {
    missing.push(key(v, p));
    return;
  }
  if (!AUDIT_VERDICTS.includes(r.verdict)) {
    fails.push('S150 ' + key(v, p) + ': verdict "' + r.verdict + '" is not one of ' + AUDIT_VERDICTS.join(', '));
    return;
  }
  const so = signedOff(r); // L693: the owner's signed exception for this row
  if (openOrNotApplicable({ opt, fails, open, key, v, p, r, so })) return;
  if (p === 'arms' && (v === 'front' || v === 'side') && !/^(bug|insect|robot)$/i.test(a.kind || '')) {
    armsRow(fails, key, v, p, r, so);
  }
  lowerRows(fails, key, v, p, r, so);
  outlineRow(fails, rows, key, v, p, r, so);
  evidenceRow(opt, fails, key, v, p, r);
}
// the look from below, then the parts not audited and the mismatches still open
function auditBelow(opt, fails, open, missing, B) {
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
}
/** Check an audit object. opt.sha: the model file's sha256;
 * opt.exists(path): whether a picture is there (left out, not checked). */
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
  auditFor(a, opt, fails, views);
  const rows = Array.isArray(a.rows) ? a.rows : [],
    key = (v, p) => v + ' / ' + p,
    have = new Map();
  for (const r of rows) have.set(key(r.view, r.part), r);
  const missing = [];
  for (const v of views)
    for (const p of AUDIT_PARTS) {
      const r = have.get(key(v, p));
      auditRow({ a, opt, fails, open, rows, key, missing, v, p, r });
    }
  const B = a.below;
  auditBelow(opt, fails, open, missing, B);
  return { ok: !fails.length, fails, open, rows: rows.length };
}

// where a model's audit file lies, beside the model
