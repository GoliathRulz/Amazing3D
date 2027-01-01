// harness/amazing3d/selfrun.mjs - GENERATED: the self-run loop: up to five measured attempts at one stage, then a
// hand-off.
// Never edit by hand: a new kit release brings a new copy (harness/amazing3d/SELF-RUN.md).
// selfrun.mjs - AMAZING3D'S SELF-RUN LOOP: it tries to finish one stage of one model by itself, up to
// five measured attempts, comparing every attempt against the art from every view it has; it stops the moment an
// attempt passes, and only after five measured failures does it hand the stage to Blender or AI, with its best attempt
// and what still fails. Each pass teaches it which settings work for which kind of model, so the next model starts
// there.
//
// Why: a model should be made and improved by measuring it, and paid help is asked for only when five measured runs
// fail. The attempt rules it keeps (NATIVE-PRODUCTION-200.md): an identical output
// or a broken run is not an attempt; a changed source starts the count again; a learned recipe is quarantined until a
// second model of its family passes with it. SELF-RUN.md is the guide.
//
//   node selfrun.mjs --piece amber --stage fit --model amber.glb --front f.png --side s.png [--back
//   b.png]
//        [--family biped] [--work <dir>] [--wip <dir>] [--max 5]
//   node selfrun.mjs --piece nib --stage tiers --model nib.glb --kind character [--kit <rig kit>]
//   node selfrun.mjs --piece merc-ferris --stage build --recipe recipe.json --family coated-biped
//        [--kit <rig kit>] [--python <python with bpy>]
//
// What is in it:
//   selfRun(options)   runs the loop; resolves { verdict: 'pass' | 'escalate', attempts, best, ledger, escalation? }
//   STAGES             each stage's pass bar and its native strategies: fit (the outline fit toward the art) and tiers
//                      (PC and Phone versions by the kit's lod.mjs, checked for budget, outline and face close-ups)
//   countTriangles(), kitLod(kit), faceWith()   the tiers stage's parts
//   MAX_ATTEMPTS       5, the owner's number
//   startServer(), measureWith(), outlineOf()   the measuring parts, for the self-test and later stages
// Exit codes: 0 passed, 2 escalated (needs Blender or AI), 1 the run itself failed (nothing counted).
//
// Its edges: reads the model and art files it is given; writes only under --work (default AMAZING3D_WORK or
// .harness/amazing3d-selfrun): per stage an append-only ledger.jsonl (one line per event, never rewritten: the
// storage rule), each attempt's GLB and overlay pictures, and escalation.json; the learned book is append-only
// learned.jsonl beside them. With --wip (or AMAZING3D_WIP) a passing model is copied into the kit's WIP folder
// (<wip>/<piece>/wip/, viewer.json) for the owner to see; it never publishes, approves or turns a queue light green.
// The tiers stage runs the rig kit's own lod.mjs (AMAZING3D_KIT) as a child process, 10 minutes at most per cut.
// It starts one headless Chrome on 127.0.0.1 with a server that serves only the measure page, the engine and the
// files of this run, and stops both before it returns. It calls no AI and no Blender, and spends nothing.
// Rules: SELF-RUN.md, lesson PZ-135; held by check:amazing3d-jobs (tools/verify-amazing3d-selfrun.mjs).
// Flow: a stage's settings are tried one by one; each try is measured and written to the ledger; a pass is learned,
// five fails hand off.
// Works with: amazing3d-selfrun-fit.mjs, amazing3d-selfrun/measure.js and amazing3d-selfrun-report.mjs.
import crypto from 'node:crypto';
import fs from 'node:fs';
import http from 'node:http';
import os from 'node:os';
import { execFile } from 'node:child_process';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { launch } from '../vr/chrome.mjs';
import { readNativeGlb, writeNativeGlb } from './project.mjs';
import { fitOutline } from './selfrun-fit.mjs';

const root = fileURLToPath(new URL('../', import.meta.url));
// How many measured attempts a stage gets before it hands off.
export const MAX_ATTEMPTS = 5;
/** Settings learned by hand before the loop ran them, one JSON line each like learned.jsonl (committed). */
export const SEED_BOOK = path.join(root, '../.harness/amazing3d-selfrun/learned-seed.jsonl');

// THE STAGES. Each stage says how to start (prepare), how to make one attempt from the best so far (build: the files it
// writes), how to measure an attempt (measure: scores, what fails, one score to rank attempts by, overlay pictures),
// and its native strategies, tried in order after anything learned. More strategies than five, so an attempt that
// repeats an earlier output (not counted) still leaves five real tries.
export const STAGES = {
  fit: {
    // 0.94 outline overlap in every view: the overlay bar a model meets before the owner sees it (OVERLAY >= 0.94 rule)
    bar: 0.94,
    // what fails in one measurement: each view under the bar, by name (pure, so the kit's selftest checks it alone)
    pass(raw) {
      const fails = [];
      for (const [view, m] of Object.entries(raw.views)) if (!(m.iou >= this.bar)) fails.push(view + ' outline ' + m.iou.toFixed(3) + ' < ' + this.bar);
      return fails;
    },
    async prepare(ctx) {
      const art = Object.fromEntries(Object.entries(ctx.options.art || {}).filter(([, f]) => f));
      if (!Object.keys(art).length) throw new Error('give at least one view of the art (--front, --side, --back)');
      for (const f of Object.values(art)) if (!fs.existsSync(f)) throw new Error('not found: ' + f);
      return { art, sources: Object.keys(art).sort((a, b) => (a < b ? -1 : Number(a > b))).map((v) => v + ':' + art[v]), start: { main: ctx.options.model } };
    },
    // gain: how much of the measured gap one attempt closes; smooth: bands averaged each side. Gentle first (paint
    // edges are noisy), then bolder, then a wide smooth for a lumpy result
    strategies: [
      { gain: 0.7, smooth: 2 }, { gain: 0.9, smooth: 1 }, { gain: 1, smooth: 0 }, { gain: 1, smooth: 3 },
      { gain: 0.5, smooth: 5 }, { gain: 0.8, smooth: 4 }, { gain: 1, smooth: 2 }, { gain: 0.6, smooth: 0 },
    ],
    async build(best, settings) {
      const built = fitOutline(readNativeGlb(fs.readFileSync(best.files.main)), best.raw, settings);
      return { main: writeNativeGlb(built.json, built.bin) };
    },
    async measure(files, ctx, prepared) {
      const raw = await measureWith(ctx.browser, ctx.server, files.main, prepared.art);
      const scores = {}, fails = this.pass(raw), pictures = {};
      for (const [view, m] of Object.entries(raw.views)) {
        scores[view] = m.iou;
        pictures[view] = m.overlay;
        delete m.overlay; // the picture goes to disk; what is kept in memory and the ledger is numbers only
      }
      return { scores, fails, score: mean(Object.values(scores)), pictures, raw };
    },
  },

  tiers: {
    // THE THREE VERSIONS (CLAUDE.md, kit S46/S113): PC and Phone made from the Original by the kit's lod.mjs, each
    // under its kind's budget, its outline the Original's from every side (0.98), and its face unchanged in close-up
    // (at most 0.5% of the face's pixels changed, the kit's face check bar). Every attempt starts from the Original.
    outlineBar: 0.98,
    faceBar: 0.005,
    budgets: { character: { pc: 60000, phone: 20000 }, creature: { pc: 60000, phone: 20000 }, vehicle: { pc: 80000, phone: 30000 }, machine: { pc: 80000, phone: 30000 } },
    async prepare(ctx) {
      const kind = String(ctx.options.kind || 'character');
      const budget = this.budgets[kind];
      if (!budget) throw new Error('no such kind: ' + kind + ' (kinds: ' + Object.keys(this.budgets).join(', ') + ')');
      const outlines = {};
      for (const view of ['front', 'side', 'back']) {
        outlines[view] = path.join(ctx.dir, 'original-' + view + '.png');
        fs.writeFileSync(outlines[view], await outlineOf(ctx.browser, ctx.server, ctx.options.model, view));
      }
      // no start state: a tier is always cut from the Original, never from an earlier cut
      return { kind, budget, outlines, sources: ['kind:' + kind], start: null };
    },
    // the kit's own switches, the ones a thread may use without asking. Never --thin-face or --eye-err: those need
    // the owner's OK (kit lod README), so a face that cannot fit without them is an escalation, not an attempt
    strategies: [
      {}, { covered: true }, { joinShare: 0.45 }, { covered: true, joinShare: 0.45 }, { joinShare: 0.6 }, { small: 16 },
      { joinShare: 0.45, small: 16 }, { covered: true, joinShare: 0.6, small: 16 },
    ],
    // what to say to the helper when the cuts run out: a face too heavy for the budget is the owner's call (kit lod
    // README)
    help(best) {
      return best.fails.some((f) => /budget/.test(f)) && best.fails.some((f) => /^phone|^pc/.test(f))
        ? ['the face alone may be over the budget: kit lod.mjs --thin-face or --face-box, only with the owner\'s OK (kit lod README)']
        : [];
    },
    async build(best, settings, ctx, prepared) {
      const out = {};
      for (const tier of ['pc', 'phone']) out[tier] = await ctx.lod(ctx.options.model, prepared.budget[tier], settings);
      return out;
    },
    async measure(files, ctx, prepared) {
      const scores = {}, fails = [], pictures = {};
      const looked = new Map(); // two tiers with the very same bytes are looked at once
      for (const tier of ['pc', 'phone']) {
        const triangles = countTriangles(readNativeGlb(fs.readFileSync(files[tier])));
        scores[tier + ' triangles'] = triangles;
        if (triangles > prepared.budget[tier]) fails.push(tier + ' has ' + triangles + ' triangles, over the ' + prepared.kind + ' budget of ' + prepared.budget[tier]);
        const bytes = sha(fs.readFileSync(files[tier]));
        if (!looked.has(bytes)) looked.set(bytes, { raw: await measureWith(ctx.browser, ctx.server, files[tier], prepared.outlines), face: await faceWith(ctx.browser, ctx.server, ctx.options.model, files[tier]) });
        const { raw, face } = looked.get(bytes);
        for (const [view, m] of Object.entries(raw.views)) {
          scores[tier + ' ' + view] = m.iou;
          if (!(m.iou >= this.outlineBar)) fails.push(tier + ' ' + view + ' outline ' + m.iou.toFixed(3) + ' < ' + this.outlineBar + ' of the Original');
          pictures[tier + '-' + view] = m.overlay;
        }
        for (const [angle, changed] of Object.entries(face.changed)) {
          scores[tier + ' face ' + angle] = changed;
          if (!(changed <= this.faceBar)) fails.push(tier + ' face ' + angle + ' changed ' + (changed * 100).toFixed(2) + '% > 0.5%');
        }
      }
      // rank: outline overlap, halved while any version is over budget (a light cut that keeps the shape beats a heavy
      // one)
      const outlineScores = Object.entries(scores).filter(([k]) => /(front|side|back)$/.test(k)).map(([, v]) => v);
      const over = fails.some((f) => /budget/.test(f));
      return { scores, fails, score: mean(outlineScores) * (over ? 0.5 : 1), pictures, raw: null };
    },
  },

  build: {
    // THE BUILD: the whole model made from its art by the rig kit's recipe runner (tools/recipe.py: carve, head
    // fitter, outline fit, side rounder, paint, creature, skeleton, export), with no AI, and scored by the kit's
    // tools/layover.py: the art's outline within 2% of the height of the model's and the reverse, 0.96 in front, side
    // and back, and no ghost face or stray paint from three-quarters. Each try is the recipe with other settings (flags
    // per step); Ferris Quickstep's are the first learned entry for coated bipeds.
    bar: 0.96,
    async prepare(ctx) {
      const file = ctx.options.recipe || ctx.options.model;
      const recipe = readRecipe(file);
      const dir = path.dirname(path.resolve(file));
      const views = Object.values(recipe.views).map((v) => path.join(dir, v));
      for (const f of views) if (!fs.existsSync(f)) throw new Error('the recipe names a view that is not there: ' + f);
      const tools = new Set(recipe.steps.map(stepName));
      if (!recipe.steps.some(isLayover)) throw new Error('the recipe has no layover step: a build the loop cannot score is not a try');
      // only tries the recipe can take: a setting for a step it does not have is dropped, and a try left empty is the
      // plain recipe and a flag set to the value the recipe already gives it changes nothing: left out, so a seed that
      // matches the recipe (Ferris's own) is the plain recipe and is not built twice (a build's bytes differ run to
      // run, so only the settings can tell two tries apart)
      const has = (tool, flag, value) => recipe.steps.some((step) => stepName(step) === tool && (step.args || []).some((a, i, all) => a === flag && (value === true || all[i + 1] === String(value))));
      const fits = (settings) => Object.fromEntries(Object.entries(settings).filter(([tool]) => tools.has(tool))
        .map(([tool, flags]) => [tool, Object.fromEntries(Object.entries(flags).filter(([flag, value]) => !has(tool, flag, value)))])
        .filter(([, flags]) => Object.keys(flags).length));
      // the source is the recipe, its art, and the files it builds from (a saved carve, a spec, its script, a joints
      // file named in a step), so a changed spec starts the count again like changed art
      const inputs = [];
      if (recipe.start?.carve) inputs.push(path.join(dir, recipe.start.carve, 'carve.obj'));
      for (const step of recipe.steps) {
        if (step.spec) inputs.push(path.join(dir, step.spec));
        if (step.script) inputs.push(path.join(dir, step.script));
        for (const arg of step.args || []) if (/^\{recipe\}\//.test(arg)) inputs.push(path.join(dir, arg.slice(9)));
      }
      return { recipe: file, family: recipe.family, tools, fits, built: new Set(), sources: ['recipe:' + file, ...views.map((v) => 'art:' + v), ...inputs.filter((f) => fs.existsSync(f)).map((f) => 'input:' + f)], start: null, cache: new Map() };
    },
    // settings: { step: { flag: value } }, laid over the recipe's own flags by recipe.py --settings. First the recipe
    // as written, then the part-paint finder (L1048), a closer outline fit, a softer mirror, a rounder head side, a
    // bolder fit
    strategies: [
      {},
      { paint: { '--auto-patch': true } },
      { outlinefit: { '--rounds': '7' } },
      { paint: { '--auto-patch': true, '--auto-over': 'hand,head' } },
      { paint: { '--mirror-blur': '25' } },
      { roundsides: { '--order': '4', '--face': '42' } },
      { outlinefit: { '--rounds': '7', '--most': '0.035' } },
      { paint: { '--auto-patch': true, '--auto-grow': '5' } },
    ],
    help(best) {
      const out = [];
      if (best.fails.some((f) => /ghost/.test(f))) out.push('a second face from three-quarters: kit rig/paint.py --front-to-side band (L1045) or --front-only on the head');
      if (best.fails.some((f) => /stray/.test(f))) out.push('part paint left on the body: a --patch zone for what --auto-patch missed (L1048), then teach the finder');
      if (best.fails.some((f) => /layover/.test(f))) out.push('outline off the art: headfit heights, outlinefit --keep, or the carve\'s views (L1043)');
      return out;
    },
    async build(best, settings, ctx, prepared) {
      const tries = prepared.fits(settings);
      const key = settingsKey(Object.fromEntries(Object.entries(tries).map(([tool, flags]) => [tool, settingsKey(flags)])));
      if (prepared.built.has(key)) throw Object.assign(new Error('the same recipe settings as an earlier try'), { retry: true });
      prepared.built.add(key);
      const run = await ctx.recipe(prepared.recipe, tries);
      if (run.verdict === 'failed') {
        const step = run.steps.find((s) => s.exit !== 0 && s.exit !== undefined) || {};
        throw Object.assign(new Error('the recipe stopped at ' + (step.tool || 'a step') + ': ' + String(step.tail || '').slice(-300)), { retry: true });
      }
      if (!run.glb || !fs.existsSync(run.glb) || !run.layoverReport) throw Object.assign(new Error('the recipe made no game file or no layover report'), { retry: true });
      const bytes = fs.readFileSync(run.glb);
      prepared.cache.set(sha(bytes), { report: run.layoverReport, run: run.summary, settings: tries });
      return { main: bytes };
    },
    async measure(files, ctx, prepared) {
      const hit = prepared.cache.get(sha(fs.readFileSync(files.main)));
      if (!hit) throw new Error('no layover report for this build');
      const { report } = hit;
      const scores = {};
      for (const [view, r] of Object.entries(report.views || {})) scores[view + ' layover'] = r.layover;
      for (const [view, r] of Object.entries(report.quarters || {})) { scores[view + ' ghost'] = r.ghost; scores[view + ' stray'] = r.stray; }
      const fails = [...(report.fails || [])];
      for (const view of ['front', 'side', 'back']) if (!report.views?.[view]) fails.push(view + ' not scored: the recipe gives no ' + view + ' view');
      // rank by the mean layover, less each three-quarter fault, so a clean build a little off the outline beats a
      // close one with a second face
      const faults = Object.values(report.quarters || {}).reduce((sum, r) => sum + (r.ghost || 0) + (r.stray || 0), 0);
      return { scores, fails, score: (report.mean || 0) - faults, pictures: {}, raw: null };
    },
  },
};

/** Triangles a GLB draws: every triangle-list primitive of every node that draws a mesh (an instance counts again). */
export function countTriangles(glb) {
  let total = 0;
  for (const node of glb.json.nodes) {
    if (node.mesh === undefined) continue;
    for (const prim of glb.json.meshes[node.mesh].primitives) {
      if ((prim.mode ?? 4) !== 4) continue;
      const count = prim.indices !== undefined ? glb.json.accessors[prim.indices].count : glb.json.accessors[prim.attributes.POSITION].count;
      total += Math.floor(count / 3);
    }
  }
  return total;
}

/** The kit's lod.mjs (AMAZING3D_KIT/tools/lod/lod.mjs, its npm ci done once) cutting one copy to a budget: bytes. */
export function kitLod(kit) {
  const script = path.join(kit || '', 'tools/lod/lod.mjs');
  return async (original, triangles, settings) => {
    if (!kit || !fs.existsSync(script)) throw new Error('the kit\'s lod.mjs is not at ' + script + ': set AMAZING3D_KIT to the Character Rig Kit checkout');
    const out = path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'amazing3d-lod-')), 'cut.glb');
    const args = [script, original, out, '--tris', String(triangles)];
    if (settings.covered) args.push('--covered');
    if (settings.joinShare) args.push('--join-share', String(settings.joinShare));
    if (settings.small) args.push('--small', String(settings.small));
    try {
      // 10 minutes per cut: a bound so a stuck cut ends the run instead of holding the machine (NO RESOURCE HOGS,
      // CI-180)
      await new Promise((resolve, reject) => execFile(process.execPath, args, { timeout: 600000, maxBuffer: 8 << 20 }, (error, stdout, stderr) => (error ? reject(new Error('lod.mjs failed: ' + (stderr || error.message).slice(-400))) : resolve(stdout))));
      return fs.readFileSync(out);
    } finally { fs.rmSync(path.dirname(out), { recursive: true, force: true }); }
  };
}

/** A recipe step's name: its tool, or a kit step's own name (kit tools/recipe.py L1072). */
export const stepName = (step) => (step.tool === 'kit' ? step.name || path.basename(String(step.script || ''), '.py') : step.tool);
const isLayover = (step) => step.tool === 'layover' || (step.tool === 'kit' && /(^|\/)layover\.py$/.test(String(step.script || '')));

// THE RECIPE BOOK. The settings book above tunes the flags of a recipe a model already has; this one keeps WHOLE
// recipes, so a new model of a family starts from the chain of steps the last one needed (Piper's shape-model body,
// unbridge, the copy scored without props) instead of from nothing. A recipe is learned when the build stage passes
// with it (the winning settings laid in) or when a person teaches it one built by hand (--learn); it is promoted once
// two models of the family pass with the same chain. A recipe whose model was approved as it shipped says so (approved;
// tools/amazing3d-recipe-seed.mjs writes those lines), keeps the scores it really had, and is never counted as a pass:
// it goes after a promoted chain and before one nobody approved. --draft writes a new model's recipe from the family's
// best: its own views and start in place of the old model's, and a list of the files it still needs of its own (a
// joints file, a parts script), which are never copied from the other model: they are that model's measurements.
/** A chain with a step repeated in a row counted once: three paint-evening steps or five are the same way to build. */
export const sameChain = (chain) => chain.split(' > ').filter((step, i, all) => step !== all[i - 1]).join(' > ');

/** The chain a recipe is made of: each step's tool or kit script, in order (what two models share). */
export function recipeChain(recipe) {
  return sameChain(recipe.steps.map((step) => (step.tool === 'kit' ? 'kit:' + step.script : step.tool)).join(' > '));
}

/**
 * The recipe with these settings laid over its steps' flags, as recipe.py --settings does (null removes, true is bare).
 */
export function withSettings(recipe, settings = {}) {
  const out = JSON.parse(JSON.stringify(recipe));
  for (const step of out.steps) {
    const flags = settings[stepName(step)];
    if (!flags) continue;
    const args = [...(step.args || [])];
    for (const [flag, value] of Object.entries(flags)) {
      for (let i = args.length - 1; i >= 0; i--) if (args[i] === flag) args.splice(i, i + 1 < args.length && !/^--\D/.test(args[i + 1]) ? 2 : 1);
      if (value === null) continue;
      args.push(...(value === true ? [flag] : [flag, typeof value === 'string' ? value : JSON.stringify(value)]));
    }
    step.args = args;
  }
  return out;
}

/** The files of a model's own that a recipe reads from its folder ({recipe}/..., a spec, a script, a start). */
export function recipeNeeds(recipe) {
  const needs = new Set();
  for (const step of recipe.steps) {
    if (step.spec) needs.add(step.spec);
    if (step.script && step.tool === 'run') needs.add(step.script);
    for (const arg of step.args || []) for (const m of String(arg).matchAll(/\{recipe\}\/([^\s'"]+)/g)) needs.add(m[1]);
  }
  return [...needs].sort((a, b) => (a < b ? -1 : Number(a > b)));
}

// A flag's value that is one model's own measurement: a place on the body (an expression in x, y or z), a mark on its
// painting, a height. Another model cannot use it as it stands.
const place = /(^|[^a-z.])n?[xyz]\s*[)<>*/+-]|=\s*-?[\d.]+,-?[\d.]+|^\d+,\d+,\d+,\d+(;|$)/i;
const ownFlags = new Set(['--height', '--head-z', '--axis', '--color', '--into', '--shift']);

/** The flags whose values were measured on the old model ("paint --erase"): the new one needs its own or none. */
export const recipeMeasured = (steps) => {
  const out = new Set();
  for (const step of steps) {
    const args = (step.args || []).map(String);
    args.forEach((value, i) => {
      const flag = i && args[i - 1].startsWith('--') ? args[i - 1] : '';
      if (!value.startsWith('--') && ((flag && ownFlags.has(flag)) || place.test(value))) out.add((stepName(step) + ' ' + flag).trim());
    });
  }
  return [...out];
};

/**
 * A book line for a recipe: its chain, the recipe itself, how it scored and where it came from; approved ({ by, at })
 * when its model shipped on that word; shape and fit when its start was made by a recipe of its own.
 */
export function recipeEntry(recipe, { family, piece, source, scores = null, passed = false, approved = null, shape = null, fit = null }) {
  const { views, start, ...rest } = recipe;
  return {
    kind: 'recipe', stage: 'build', family: family || recipe.family || 'any', piece: piece || recipe.piece, passed, ...(approved ? { approved } : {}), scores, source,
    chain: recipeChain(recipe), needs: recipeNeeds(recipe), start: Object.keys(start || {}), recipe: rest, ...(shape ? { shape } : {}), ...(fit ? { fit } : {}),
  };
}

/** How sure the book is of one recipe line, for choosing between two of the same chain. */
const surety = (r) => (r.passed ? 2 : r.approved ? 1 : 0);

/**
 * The family's recipes, best first: chains two models passed with, then the chains most models passed with or were
 * approved with, then hand recipes by score. A family the book does not know gets the recipes of its body plan (the
 * family name's last word: biped, quadruped), each marked with the family it came from (borrowed).
 */
export function recipesFor(book, family) {
  const recipes = book.filter((r) => r.kind === 'recipe');
  const own = recipes.filter((r) => r.family === family);
  const plan = String(family).split('-').pop();
  const chains = new Map();
  for (const r of own.length ? own : recipes.filter((x) => String(x.family).split('-').pop() === plan)) {
    const chain = sameChain(r.chain);
    if (!chains.has(chain)) chains.set(chain, { chain, passedBy: new Set(), backedBy: new Set(), latest: null, best: -Infinity });
    const c = chains.get(chain);
    if (r.passed) c.passedBy.add(r.piece);
    if (surety(r)) c.backedBy.add(r.piece);
    const score = r.scores?.mean ?? (r.passed ? 1 : 0);
    if (!c.latest || surety(r) > surety(c.latest) || (surety(r) === surety(c.latest) && score >= c.best)) { c.latest = r; c.best = score; }
  }
  const promoted = (c) => Number(c.passedBy.size >= 2);
  const word = (c) => (promoted(c) ? 'promoted' : c.passedBy.size ? 'passed once' : c.backedBy.size ? 'approved, ' + c.backedBy.size + (c.backedBy.size === 1 ? ' model' : ' models') : 'by hand, not passed');
  return [...chains.values()].sort((a, b) => promoted(b) - promoted(a) || b.backedBy.size - a.backedBy.size || b.passedBy.size - a.passedBy.size || b.best - a.best)
    .map((c) => ({ ...c.latest, chain: c.chain, learned: word(c), ...(own.length ? {} : { borrowed: c.latest.family }) }));
}

/**
 * A new model's recipe from its family's best: { recipe, from, needs (files to make, by path), measured (flags to
 * measure again), missingStart, shape (the recipe that makes its start, or null), fit (the scripts run after it) }.
 */
export function draftRecipe(book, family, { piece, views, start = {}, turns, height }) {
  const best = recipesFor(book, family)[0];
  if (!best) throw new Error('the recipe book has no recipe for the family ' + family + ': build one by hand and teach it (--learn)');
  // the old model's id in a step's args (a views folder's prefix, a copy's file name) becomes the new one's
  const swap = (x) => (typeof x === 'string' ? x.split(best.piece).join(piece) : x);
  const steps = best.recipe.steps.map((step) => ({ ...JSON.parse(JSON.stringify(step)), ...(step.args ? { args: step.args.map(swap) } : {}) }));
  const measured = [...(height ? [] : ['height']), ...recipeMeasured(steps)];
  const recipe = { ...JSON.parse(JSON.stringify(best.recipe)), steps, piece, family, views, start, notes: 'Drafted by amazing3d-selfrun --draft from ' + best.piece + ' (' + best.learned + ', chain ' + best.chain + '). Give this model its own files under needs before the build stage runs it.' + (measured.length ? ' These flags still hold ' + best.piece + '\'s own measurements, so measure them again or take them out: ' + measured.join(', ') + '.' : '') };
  if (turns) recipe.turns = turns; else delete recipe.turns;
  delete recipe.turns_why;
  if (height) recipe.height = height;
  const missingStart = best.start.filter((k) => !start[k]);
  const shape = best.shape ? { piece, family, views, start: start.mesh ? { mesh: start.mesh } : {}, notes: 'Drafted with ' + piece + '\'s recipe from ' + best.piece + ': makes its start from a shape model. Measure again: ' + (recipeMeasured(best.shape).join(', ') || 'nothing') + '.', ...(turns ? { turns } : {}), steps: JSON.parse(JSON.stringify(best.shape)) } : null;
  return { recipe, from: { piece: best.piece, learned: best.learned, chain: best.chain, ...(best.borrowed ? { borrowed: best.borrowed } : {}) }, needs: recipeNeeds(recipe), measured, missingStart, shape, fit: best.fit || [] };
}

/** A kit build recipe (tools/recipe.py's JSON), checked for what the build stage needs. */
export function readRecipe(file) {
  if (!file || !fs.existsSync(file)) throw new Error('give the build recipe (--recipe recipe.json): not found: ' + file);
  const recipe = JSON.parse(fs.readFileSync(file, 'utf8'));
  if (!recipe.piece || !recipe.views || !Array.isArray(recipe.steps)) throw new Error('a recipe needs piece, views and steps (kit tools/recipe.py)');
  return recipe;
}

/**
 * The rig kit's recipe runner (AMAZING3D_KIT/tools/recipe.py) in the Python that has bpy (AMAZING3D_PYTHON, default
 * python3): one build of the recipe with these settings, in its own folder under the stage's work. Resolves
 * { verdict, glb, layoverReport, steps, summary }. Only the logs, recipe-run.json and the layover pictures are kept:
 * the carve, paint and rig folders are hundreds of megabytes a try and are removed (the clean-up rule).
 */
export function kitRecipe(kit, python, dir) {
  const script = path.join(kit || '', 'tools/recipe.py');
  return async (recipe, settings) => {
    if (!kit || !fs.existsSync(script)) throw new Error('the kit\'s recipe.py is not at ' + script + ': set AMAZING3D_KIT to the Character Rig Kit checkout');
    const key = sha(Buffer.from(settingsKey(settings) + '|' + JSON.stringify(settings))).slice(0, 12);
    const work = path.join(dir, 'build-' + key);
    fs.rmSync(work, { recursive: true, force: true });
    fs.mkdirSync(work, { recursive: true });
    const settingsFile = path.join(work, 'settings.json');
    fs.writeFileSync(settingsFile, JSON.stringify(settings));
    // 40 minutes a build at most: a bound so a stuck step ends the try instead of holding the machine (CI-180)
    await new Promise((resolve) => execFile(python || process.env.AMAZING3D_PYTHON || 'python3', [script, recipe, '--work', work, '--settings', settingsFile], { timeout: 2400000, maxBuffer: 16 << 20, cwd: path.dirname(path.resolve(recipe)) }, () => resolve()));
    const runFile = path.join(work, 'recipe-run.json');
    if (!fs.existsSync(runFile)) return { verdict: 'failed', steps: [{ tool: 'recipe.py', exit: 1, tail: 'no recipe-run.json (the runner did not start: check AMAZING3D_PYTHON has bpy)' }] };
    const run = JSON.parse(fs.readFileSync(runFile, 'utf8'));
    // the layover's report: a layover step's, or a kit step that runs tools/layover.py (Piper scores a copy without her
    // bow and flask, L1072): recipe.py keeps a kit step's own .json reports under reports
    const lay = run.steps.find((step) => step.tool === 'layover' && step.layover) || run.steps.find((step) => step.tool === 'kit' && step.reports?.layover && /layover/.test(step.cmd || ''));
    if (lay && !lay.layover) lay.layover = lay.reports.layover;
    let glb = null;
    if (run.glb && fs.existsSync(run.glb)) { glb = path.join(work, path.basename(run.glb)); fs.copyFileSync(run.glb, glb); }
    for (const entry of fs.readdirSync(work, { withFileTypes: true })) {
      if (!entry.isDirectory() && !entry.name.endsWith('.blend') && !entry.name.endsWith('-joints.json')) continue;
      if (entry.isDirectory() && (entry.name === 'logs' || /-layover$/.test(entry.name))) continue;
      fs.rmSync(path.join(work, entry.name), { recursive: true, force: true });
    }
    return { verdict: run.verdict, glb, layoverReport: lay ? lay.layover : null, steps: run.steps, summary: { seconds: run.steps.reduce((t, step) => t + (step.seconds || 0), 0), work } };
  };
}

const sha = (bytes) => crypto.createHash('sha256').update(bytes).digest('hex');
const mean = (values) => (values.length ? values.reduce((sum, x) => sum + x, 0) / values.length : 0);
const settingsKey = (s) => JSON.stringify(Object.keys(s).sort((a, b) => (a < b ? -1 : Number(a > b))).reduce((o, k) => (o[k] = s[k], o), {}));

// Reads a file of JSON lines, or nothing when there is no file yet.
function readLines(file) {
  if (!fs.existsSync(file)) return [];
  return fs.readFileSync(file, 'utf8').split('\n').filter(Boolean).map((line) => JSON.parse(line));
}
const append = (file, record) => fs.appendFileSync(file, JSON.stringify({ at: new Date().toISOString(), ...record }) + '\n');

/** What the learned book says to try first for a stage and family: promoted settings, then quarantined ones. */
export function learnedOrder(book, stage, family) {
  const pieces = new Map();
  for (const r of book) if (r.kind !== 'recipe' && r.stage === stage && r.family === family) {
    const key = settingsKey(r.settings);
    if (!pieces.has(key)) pieces.set(key, { settings: r.settings, pieces: new Set() });
    pieces.get(key).pieces.add(r.piece);
  }
  const all = [...pieces.values()];
  // promoted: two different models of the family passed with it (a held-out second model, not the same one twice)
  const promoted = all.filter((e) => e.pieces.size >= 2).sort((a, b) => b.pieces.size - a.pieces.size).map((e) => ({ ...e.settings, learned: 'promoted' }));
  const quarantined = all.filter((e) => e.pieces.size < 2).map((e) => ({ ...e.settings, learned: 'quarantined' }));
  return [...promoted, ...quarantined];
}

/** Serves the measure page, the engine and this run's files on 127.0.0.1 only; names map to files, never to paths. */
export async function startServer() {
  const files = new Map([
    ['/measure.html', path.join(root, 'amazing3d/selfrun/measure.html')],
    ['/measure.js', path.join(root, 'amazing3d/selfrun/measure.js')],
    ['/engine/amazing3d.min.js', path.join(root, 'amazing3d/engine/amazing3d.min.js')],
  ]);
  const server = http.createServer((req, res) => {
    const file = files.get(new URL(req.url, 'http://localhost').pathname);
    if (!file) { res.writeHead(404).end(); return; }
    const type = file.endsWith('.js') ? 'text/javascript' : file.endsWith('.html') ? 'text/html' : file.endsWith('.png') ? 'image/png' : file.endsWith('.webp') ? 'image/webp' : file.endsWith('.jpg') ? 'image/jpeg' : 'model/gltf-binary';
    fs.readFile(file, (error, bytes) => { if (error) res.writeHead(404).end(); else res.writeHead(200, { 'Content-Type': type, 'Cache-Control': 'no-store' }).end(bytes); });
  });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  let count = 0;
  return {
    url: 'http://127.0.0.1:' + server.address().port,
    /** Lets the page read one file under a fresh name; the name carries the extension so the art decodes. */
    share(file) { const name = '/file/' + (++count) + path.extname(file).toLowerCase(); files.set(name, file); return name; },
    close: () => new Promise((resolve) => server.close(resolve)),
  };
}

// The measure page: loading the engine costs more than most measurements, so each Chrome keeps one page open. A page
// that failed is closed, so the next question gets a fresh one.
const measurePage = {
  open: new WeakMap(),
  async ask(browser, server, work, args) {
    let page = this.open.get(browser);
    try {
      if (!page) {
        page = await browser.newPage({ width: 800, height: 800 });
        this.open.set(browser, page);
        await page.goto(server.url + '/measure.html');
        // answers once the page has its engine and its measurements, and fails by name after 20 s without them
        await page.eval(`new Promise((ready, never) => {
          const end = Date.now() + 20000;
          const look = () => (window.selfrunReady === true ? ready(true) : Date.now() > end ? never(new Error('the measure page never became ready')) : setTimeout(look, 25));
          look();
        })`);
      }
      const result = await page.eval('window.' + work + '(' + JSON.stringify(args) + ')', 120000);
      if (page.errors.length) throw new Error('the measure page failed: ' + page.errors.join('; '));
      return result;
    } catch (error) {
      this.open.delete(browser);
      if (page) await page.close().catch(() => {});
      throw error;
    }
  },
};

/** One model's outline against its art, per view (the page's selfrunMeasure). */
export async function measureWith(browser, server, modelFile, art) {
  return measurePage.ask(browser, server, 'selfrunMeasure', { model: server.share(modelFile), art: Object.fromEntries(Object.entries(art).map(([v, f]) => [v, server.share(f)])) });
}

/** Renders one view of a model as a cut-out outline PNG (bytes): a model used as the art for another. */
export async function outlineOf(browser, server, modelFile, view, size = 512) {
  const url = await measurePage.ask(browser, server, 'selfrunOutline', { model: server.share(modelFile), view, size });
  return Buffer.from(url.split(',')[1], 'base64');
}

/** How much of the Original's face changed in a version, per close-up angle (the page's selfrunFace). */
export async function faceWith(browser, server, originalFile, versionFile) {
  return measurePage.ask(browser, server, 'selfrunFace', { original: server.share(originalFile), version: server.share(versionFile) });
}

// Saves an attempt's overlay pictures beside its ledger.
function savePictures(dir, label, pictures) {
  for (const [name, url] of Object.entries(pictures || {})) fs.writeFileSync(path.join(dir, label + '-' + name + '.png'), Buffer.from(url.split(',')[1], 'base64'));
}

// Puts an attempt's model and pictures where the viewer looks.
function toWip(wip, piece, stage, files, label) {
  const dir = path.join(wip, piece, 'wip');
  fs.mkdirSync(dir, { recursive: true });
  const viewerFile = path.join(dir, 'viewer.json');
  const viewer = fs.existsSync(viewerFile) ? JSON.parse(fs.readFileSync(viewerFile, 'utf8')) : { name: piece, sub: 'Work in progress', notes: '', poses: [] };
  viewer.poses = (viewer.poses || []).filter((p) => !String(p.id).startsWith('selfrun-' + stage));
  const shown = [];
  for (const [role, file] of Object.entries(files)) {
    const name = piece + '.selfrun-' + stage + (role === 'main' ? '' : '.' + role) + '.glb';
    fs.copyFileSync(file, path.join(dir, name));
    viewer.poses.push({ id: 'selfrun-' + stage + (role === 'main' ? '' : '-' + role), label: label + (role === 'main' ? '' : ' (' + role + ')'), file: name });
    shown.push(path.join(dir, name));
  }
  fs.writeFileSync(viewerFile, JSON.stringify(viewer, null, 2) + '\n');
  return shown;
}

/**
 * Runs the loop for one piece and stage. options: { piece, stage, model, art: { front, side, back } (fit), kind
 * (tiers), family, work, wip, max, lod (tiers: a cutting function; default the kit's lod.mjs at AMAZING3D_KIT) }.
 * Writes the ledger, attempts and (on failure) escalation.json under work/<piece>/<stage>/.
 * Throws only when the run itself cannot start (bad arguments, no Chrome); a failed attempt is recorded, not thrown.
 */
export async function selfRun(options) {
  const { piece } = options;
  const stageName = options.stage || 'fit';
  const stage = STAGES[stageName];
  if (!stage) throw new Error('no such stage: ' + stageName + ' (stages: ' + Object.keys(STAGES).join(', ') + ')');
  // a piece id is a folder name: letters, digits, dot, dash and underscore only, so it can never climb out of work/
  if (!/^[a-z0-9][a-z0-9._-]{0,80}$/i.test(String(piece || ''))) throw new Error('give --piece as a plain id (letters, digits, . _ -)');
  if (stageName === 'build' && !options.model && options.recipe) options = { ...options, model: options.recipe };
  if (!options.model || !fs.existsSync(options.model)) throw new Error('not found: ' + options.model);
  const model = options.model;
  const max = Math.min(MAX_ATTEMPTS, Math.max(1, Number(options.max) || MAX_ATTEMPTS));
  const family = String(options.family || 'any');
  const work = path.resolve(options.work || process.env.AMAZING3D_WORK || path.join(root, '../.harness/amazing3d-selfrun'));
  const dir = path.join(work, piece, stageName);
  fs.mkdirSync(dir, { recursive: true });
  const ledgerFile = path.join(dir, 'ledger.jsonl');
  const bookFile = path.join(work, 'learned.jsonl');
  const earlier = readLines(ledgerFile);

  // Chrome starts at the first page asked of it: a decided source and the build stage never need one
  let started = null;
  const browser = {
    newPage: async (viewport) => { started ||= launch(); return (await started).newPage(viewport); },
    close: async () => { if (started) await started.then((chrome) => chrome.close(), () => {}); },
  };
  const server = await startServer();
  try {
    const ctx = { browser, server, options, dir, lod: options.lod || kitLod(options.kit || process.env.AMAZING3D_KIT), recipe: options.recipeRunner || kitRecipe(options.kit || process.env.AMAZING3D_KIT, options.python, dir) };
    const prepared = await stage.prepare(ctx);
    // THE SOURCE: the model and everything the stage measures against (art, kind). A changed source makes earlier
    // attempts measure another problem, so the count starts again (NATIVE-PRODUCTION-200.md); a decided one never
    // reruns
    const sourceKey = sha(Buffer.concat([fs.readFileSync(model), ...prepared.sources.map((s) => {
      const [label, file] = [s.slice(0, s.indexOf(':')), s.slice(s.indexOf(':') + 1)];
      return Buffer.concat([Buffer.from(label), fs.existsSync(file) && !['kind'].includes(label) ? fs.readFileSync(file) : Buffer.from(file)]);
    })]));
    const lastSourceAt = earlier.findLastIndex((r) => r.event === 'source');
    const sameSource = lastSourceAt >= 0 && earlier[lastSourceAt].source === sourceKey;
    const segment = sameSource ? earlier.slice(lastSourceAt) : [];
    const done = segment.find((r) => r.event === 'pass' || r.event === 'escalate');
    if (done) return { verdict: done.event, attempts: done.attempts, best: done.best, ledger: ledgerFile, note: 'already decided for this source; change the model or what it is measured against to run again' };
    if (!sameSource) append(ledgerFile, { event: 'source', source: sourceKey, piece, stage: stageName, family, model: path.basename(model), against: prepared.sources.map((s) => path.basename(s)), restarted: lastSourceAt >= 0 });
    const seen = new Set(segment.filter((r) => r.event === 'attempt' && r.candidate).map((r) => r.candidate));
    let counted = segment.filter((r) => r.event === 'attempt' && r.counted).length;

    // ATTEMPT 0: the starting model as it is (stages that have one). Not an attempt (nothing was changed); it may pass.
    let best = { files: null, score: -Infinity, attempt: 0, fails: ['no attempt yet'] };
    if (prepared.start) {
      const m = await stage.measure.call(stage, prepared.start, ctx, prepared);
      savePictures(dir, 'start', m.pictures);
      append(ledgerFile, { event: 'start', scores: m.scores, fails: m.fails });
      best = { files: prepared.start, raw: m.raw, score: m.score, attempt: 0, fails: m.fails };
      seen.add(sha(Buffer.concat(Object.values(prepared.start).map((f) => fs.readFileSync(f)))));
      if (!m.fails.length) {
        append(ledgerFile, { event: 'pass', best: { attempt: 0, score: m.score }, attempts: counted });
        return { verdict: 'pass', attempts: counted, best, ledger: ledgerFile };
      }
    }
    // the learned book: this work's own, and the seed book in the repository (a hand-built model's settings, waiting
    // for a second model of its family to promote them: Ferris Quickstep's for coated bipeds, 12-09)
    const order = [...learnedOrder([...readLines(SEED_BOOK), ...readLines(bookFile)], stageName, family), ...stage.strategies];
    const tried = new Set();
    for (const settings of order) {
      if (counted >= max) break;
      const { learned, ...plain } = settings;
      const key = settingsKey(plain);
      if (tried.has(key)) continue;
      tried.add(key);
      const started = Date.now();
      let built;
      try {
        built = await stage.build.call(stage, best, plain, ctx, prepared);
      } catch (error) {
        // a try that broke (a recipe step stopped under these settings) is recorded and not counted; the next settings
        // run
        if (error.retry) { append(ledgerFile, { event: 'attempt', settings: plain, learned: learned || null, counted: false, why: 'build failed: ' + error.message, ms: Date.now() - started }); continue; }
        // the stage cannot apply to this model at all (a packed file, a posed rig, no kit): no attempt can change that,
        // so it goes to help now, with the reason, rather than burning four more tries on the same refusal
        append(ledgerFile, { event: 'refused', settings: plain, reason: error.message, counted: false });
        return escalate(dir, ledgerFile, { piece, stage: stageName, best, counted, reason: 'native ' + stageName + ' cannot apply: ' + error.message });
      }
      const candidate = sha(Buffer.concat(Object.values(built)));
      if (seen.has(candidate)) {
        // the same output as before measures the same: not an attempt (the attempt rules), try the next settings
        append(ledgerFile, { event: 'attempt', settings: plain, learned: learned || null, candidate, counted: false, why: 'same output as an earlier attempt' });
        continue;
      }
      seen.add(candidate);
      const files = {};
      for (const [role, bytes] of Object.entries(built)) { files[role] = path.join(dir, 'attempt-' + (counted + 1) + (role === 'main' ? '' : '.' + role) + '.glb'); fs.writeFileSync(files[role], bytes); }
      let m;
      try { m = await stage.measure.call(stage, files, ctx, prepared); } catch (error) {
        // a measuring fault (Chrome, the page) is the run's fault, not the model's: recorded, not counted
        append(ledgerFile, { event: 'attempt', settings: plain, candidate, counted: false, why: 'measure failed: ' + error.message });
        seen.delete(candidate); // never measured, so a later identical output is not a repeat of a measured one
        for (const f of Object.values(files)) fs.rmSync(f, { force: true });
        continue;
      }
      counted++;
      savePictures(dir, 'attempt-' + counted, m.pictures);
      append(ledgerFile, { event: 'attempt', attempt: counted, settings: plain, learned: learned || null, candidate, counted: true, ms: Date.now() - started, scores: m.scores, fails: m.fails });
      if (m.score > best.score) best = { files, raw: m.raw, score: m.score, attempt: counted, fails: m.fails };
      if (!m.fails.length) {
        best = { files, raw: m.raw, score: m.score, attempt: counted, fails: [] };
        append(ledgerFile, { event: 'pass', best: { attempt: counted, files: Object.values(files).map((f) => path.basename(f)), score: m.score }, attempts: counted });
        append(bookFile, { stage: stageName, family, piece, settings: plain, attempts: counted, source: sourceKey });
        if (stageName === 'build') append(bookFile, recipeEntry(withSettings(readRecipe(prepared.recipe), plain), { family, piece, source: 'loop', passed: true, scores: { mean: prepared.cache.get(candidate)?.report?.mean ?? null } }));
        const wip = options.wip || process.env.AMAZING3D_WIP;
        const shown = wip ? toWip(wip, piece, stageName, files, 'Self-run ' + stageName + ', attempt ' + counted) : null;
        return { verdict: 'pass', attempts: counted, best, ledger: ledgerFile, wip: shown };
      }
    }
    return escalate(dir, ledgerFile, { piece, stage: stageName, best, counted, reason: counted >= max ? max + ' measured attempts did not reach the bar' : 'no untried settings were left before ' + max + ' attempts' });
  } finally {
    await browser.close();
    await server.close();
  }
}

/** Writes escalation.json (what to hand Blender or AI: the best attempt and what still fails) and the ledger line. */
function escalate(dir, ledgerFile, { piece, stage, best, counted, reason }) {
  const escalation = {
    piece, stage, attempts: counted, reason,
    best: { attempt: best.attempt, files: best.files ? Object.values(best.files).map((f) => path.basename(f)) : [], score: best.score, fails: best.fails },
    // THE HELP ORDER: Blender by the kit's own scripts first (deterministic, no tokens), then AI with a budget OK.
    // The fix comes back as a recipe (settings, deltas), replayed here and quarantined until a second model passes.
    next: [...(STAGES[stage].help ? STAGES[stage].help(best) : []), 'kit Blender recipe for this stage (rig kit scripts, no AI)', 'AI help, only with the owner\'s spending OK'],
  };
  fs.writeFileSync(path.join(dir, 'escalation.json'), JSON.stringify(escalation, null, 2) + '\n');
  append(ledgerFile, { event: 'escalate', best: escalation.best, attempts: counted, reason });
  return { verdict: 'escalate', attempts: counted, best, ledger: ledgerFile, escalation };
}

/**
 * --learn <recipe.json> [--family F] [--run recipe-run.json]: teach the book a recipe built by hand (passed when its
 * run says built). --draft <piece> --family F --front f.png --side s.png --back b.png [--view q045=..] [--start
 * mesh=..] --out <new recipe.json>: a new model's recipe from the family's best (and <new recipe>-shape.json, the
 * recipe that makes its start, when the book has one). Both read and write only the book under --work.
 */
export function recipeBookCommand(args) {
  const work = path.resolve(args.work || process.env.AMAZING3D_WORK || path.join(root, '../.harness/amazing3d-selfrun'));
  const bookFile = path.join(work, 'learned.jsonl');
  if (args.learn) {
    const recipe = readRecipe(args.learn);
    const run = args.run && fs.existsSync(args.run) ? JSON.parse(fs.readFileSync(args.run, 'utf8')) : null;
    const passed = !!run && run.verdict === 'built';
    const entry = recipeEntry(withSettings(recipe, run?.settings || {}), { family: args.family, source: 'hand: ' + path.basename(path.dirname(path.resolve(args.learn))), passed, scores: run?.layover ? { mean: run.layover.mean } : null });
    fs.mkdirSync(work, { recursive: true });
    append(bookFile, entry);
    return { learned: entry.piece, family: entry.family, chain: entry.chain, passed, needs: entry.needs, book: bookFile };
  }
  if (!/^[a-z0-9][a-z0-9._-]{0,80}$/i.test(String(args.draft))) throw new Error('give --draft a plain piece id');
  if (!args.family) throw new Error('--draft needs --family');
  if (!args.out) throw new Error('--draft needs --out <new recipe.json>');
  const outDir = path.dirname(path.resolve(args.out));
  const views = { ...args.views };
  for (const v of ['front', 'side', 'back']) if (args.art[v]) views[v] = args.art[v];
  for (const v of ['front', 'side', 'back']) if (!views[v]) throw new Error('--draft needs --' + v);
  const rel = (f) => path.relative(outDir, path.resolve(f)).split(path.sep).join('/');
  const d = draftRecipe([...readLines(SEED_BOOK), ...readLines(bookFile)], args.family, { piece: args.draft, views: Object.fromEntries(Object.entries(views).map(([k, f]) => [k, rel(f)])), start: Object.fromEntries(Object.entries(args.start || {}).map(([k, f]) => [k, rel(f)])) });
  const shapeOut = d.shape ? args.out.replace(/\.json$/, '') + '-shape.json' : null;
  for (const file of [args.out, shapeOut]) if (file && fs.existsSync(file)) throw new Error('not overwriting ' + file);
  fs.mkdirSync(outDir, { recursive: true });
  fs.writeFileSync(args.out, JSON.stringify(d.recipe, null, 1) + '\n');
  if (shapeOut) fs.writeFileSync(shapeOut, JSON.stringify(d.shape, null, 1) + '\n');
  return { drafted: args.out, ...(shapeOut ? { shape: shapeOut, fit: d.fit } : {}), from: d.from, measured: d.measured, needs: d.needs.filter((f) => !fs.existsSync(path.join(outDir, f))), missingStart: d.missingStart };
}

// Reads the command line into options.
function parseArgs(argv) {
  const out = { art: {} };
  for (let i = 0; i < argv.length; i++) {
    const flag = argv[i], value = argv[i + 1];
    if (['--front', '--side', '--back'].includes(flag)) { out.art[flag.slice(2)] = value; i++; }
    else if (['--piece', '--stage', '--model', '--family', '--work', '--wip', '--max', '--kind', '--kit', '--recipe', '--python', '--learn', '--draft', '--out', '--run'].includes(flag)) { out[flag.slice(2)] = value; i++; }
    else if (flag === '--view') { const [k, v] = String(value).split('='); out.views ||= {}; out.views[k] = v; i++; }
    else if (flag === '--start') { const [k, v] = String(value).split('='); out.start ||= {}; out.start[k] = v; i++; }
    else throw new Error('unknown argument: ' + flag);
  }
  return out;
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  try {
    const args = parseArgs(process.argv.slice(2));
    if (args.learn || args.draft) { console.log(JSON.stringify(recipeBookCommand(args), null, 2)); process.exit(0); }
    const result = await selfRun(args);
    console.log(JSON.stringify({ verdict: result.verdict, attempts: result.attempts, best: { attempt: result.best.attempt, score: result.best.score }, ledger: result.ledger, escalation: result.escalation?.reason || null, wip: result.wip || null, note: result.note || null }, null, 2));
    process.exit(result.verdict === 'pass' ? 0 : 2);
  } catch (error) {
    console.error('amazing3d-selfrun: ' + error.message);
    process.exit(1);
  }
}
