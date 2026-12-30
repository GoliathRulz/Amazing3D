import { lightsFor, track, versionOf } from './tracker.mjs';
import { armsFile, auditFile, eyesFile, faceFile, fitFile, hindFile } from './artaudit.mjs';
import { checkFile as legsInBreath } from './forecheck.mjs';
import { failsKnee, kneeWay } from './kneeway.mjs';
import { hornFault, hornSeat } from './hornseat.mjs';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { KINDS, fourLegged, readModel } from './glbread.mjs';
import { checkModel } from './glbbasics.mjs';
import { selfTest } from './glbself.mjs';
export {
  KINDS,
  MAX_PICTURE,
  MAX_SINK,
  REFUSED,
  REQUIRED_OK,
  checkPhysicsData,
  fourLegged,
  jointPlaces,
  mul,
  pictureSize,
  readAccessor,
  readModel,
  trs,
} from './glbread.mjs';
export { checkModel } from './glbbasics.mjs';
export { HEAD, SHOULDER, deepCheck, headCheck, rimBareOf, shoulderCheck } from './glbhead.mjs';
export { lookCheck } from './glbseats.mjs';
export { armModel, earModel, selfTest, tinyModel } from './glbself.mjs';

function readMeta(file) {
  try {
    return JSON.parse(fs.readFileSync(file.replace(/\.(glb|gltf)$/i, '.meta.json'), 'utf8')) || {};
  } catch {
    return {};
  }
}
function metaProps(file) {
  return Object.keys(readMeta(file).props || {});
}
function askedChecks(argv, file, arg) {
  const opts = {
    kind: arg('--kind'),
    height: arg('--height') ? +arg('--height') : 0,
    clips: arg('--clips') ? arg('--clips').split(',').filter(Boolean) : [],
    tris: arg('--tris') ? +arg('--tris') : 0,
    deep: argv.includes('--deep'),
    props: arg('--props') ? arg('--props').split(',') : metaProps(file),
    origin: arg('--origin') || readMeta(file).origin || '',
    floorSink: arg('--floor-sink') ? +arg('--floor-sink') : +readMeta(file).floorSink || 0,
    head: argv.includes('--no-head') ? 'none' : readMeta(file).head || '',
    heads: +readMeta(file).heads || 1,
    robot: argv.includes('--robot') || readMeta(file).robot === true,
    eyes: argv.includes('--no-eyes') ? 'none' : readMeta(file).eyes || '',
    eyesWhy: readMeta(file).eyes_why || '',
    mouth: readMeta(file).mouth || '',
    mouthWhy: readMeta(file).mouth_why || '',
    tolerance: arg('--tolerance') ? +arg('--tolerance') : 0,
    maxPicture: arg('--max-picture') ? +arg('--max-picture') : 0,
  };
  return opts;
}
function readOptions(argv, file, arg) {
  const opts = askedChecks(argv, file, arg);
  return opts;
}
function hornAndDelivery(argv, file, opts, r) {
  const seat = /\.glb$/i.test(file) ? hornSeat(fs.readFileSync(file)) : { horn: false };
  if (seat.horn && hornFault(seat)) r.fails.push('L1360 ' + hornFault(seat));
  if (argv.includes('--deliver')) {
    const au = auditFile(file);
    r.fails.push(...au.fails);
    r.info.audit = au.ok ? au.rows + ' rows' : 'fail';
    if (!opts.kind || opts.kind === 'character' || opts.kind === 'creature')
      r.fails.push(...eyesFile(file), ...faceFile(file), ...fitFile(file));
    if (!opts.kind || opts.kind === 'character') r.fails.push(...armsFile(file));
    if (fourLegged(file)) r.fails.push(...hindFile(file));
  }
}
function deepLegsAndHorn(argv, file, opts, r) {
  if (fourLegged(file)) {
    try {
      r.fails.push(...legsInBreath(file).fails.map((x) => 'S156 ' + x));
    } catch (e) {
      r.fails.push('S156 the standing clip cannot be read: ' + e.message);
    }
    const knees = kneeWay(fs.readFileSync(file));
    if (failsKnee(knees, argv.includes('--paw')))
      r.fails.push(
        'L1352 the front legs ' +
          (knees.wrong.length
            ? 'fold forward'
            : 'bend at the elbow, not at the knee it shows (--paw for an animal with paws)'),
      );
  }
  hornAndDelivery(argv, file, opts, r);
}
function sayOne(argv, file, r) {
  if (argv.includes('--json')) console.log(JSON.stringify({ file, ...r }, null, 1));
  else {
    console.log(
      '%s: %s%s',
      file,
      r.fails.length ? 'FAIL' : 'pass',
      r.info.triangles !== undefined
        ? ' (' +
            r.info.triangles +
            ' triangles, size ' +
            (r.info.size || []).join(' x ') +
            ' m, skins ' +
            JSON.stringify(r.info.skins) +
            ', clips ' +
            (r.info.clips || []).join(',') +
            ')'
        : '',
    );
    for (const f of r.fails) console.log('  FAIL ' + f);
    for (const w of r.warns) console.log('  WARN ' + w);
    if (r.info.tracker) console.log('  tracker: ' + r.info.tracker);
  }
  if (r.fails.length) process.exit(1);
}
function checkOne(argv, file, opts) {
  let r;
  try {
    r = checkModel(readModel(file), opts);
  } catch (e) {
    r = { fails: ['S101 the file cannot be read: ' + e.message], warns: [], info: {} };
  }
  deepLegsAndHorn(argv, file, opts, r);
  if (!argv.includes('--no-track')) {
    const v = versionOf(file),
      lt = v ? lightsFor(v.tier, !r.fails.length) : {};
    const tr = Object.keys(lt).length
      ? track(file, lt)
      : {
          configured: false,
          ok: true,
          said: v && v.tier === 'slow' ? 'no Slow column on the tracker yet (L1226)' : '',
        };
    r.info.tracker = tr.said;
    if (tr.configured && !tr.ok)
      r.fails.push(
        'S160 the model tracker was not told (' +
          tr.said +
          '): every model is on the tracker (npm run queue -- add <board>/<ref>), or pass --no-track for a throwaway file',
      );
  }
  sayOne(argv, file, r);
}
function main(argv) {
  if (argv.includes('--self-test')) {
    const bad = selfTest();
    if (bad.length) {
      console.error(bad.join('\n'));
      process.exit(1);
    }
    console.log('glbcheck: self-test passes');
    return;
  }
  const file = argv.find(
    (a, i) =>
      !a.startsWith('--') &&
      !(i > 0 && /^--(kind|height|clips|tris|tolerance|max-picture|props|origin|floor-sink)$/.test(argv[i - 1])),
  );
  if (!file) {
    console.error(
      'usage: node tools/glbcheck.mjs <file.glb|file.gltf> [--kind ' +
        Object.keys(KINDS).join('|') +
        '] [--height M] [--clips a,b] [--tris N] [--json]',
    );
    process.exit(2);
  }
  const arg = (k) => {
    const i = argv.indexOf(k);
    return i >= 0 ? argv[i + 1] : undefined;
  };
  const opts = readOptions(argv, file, arg);
  checkOne(argv, file, opts);
}
if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) main(process.argv.slice(2));
