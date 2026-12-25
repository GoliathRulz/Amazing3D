import fs from 'node:fs';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const KIT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const RANKED = ['red', 'yellow', 'green'];

export function versionOf(file) {
  const m = /^(.+?)(\.(pc|phone|slow))?\.(glb|gltf)$/i.exec(path.basename(String(file)));
  return m ? { name: m[1].toLowerCase(), tier: (m[3] || 'original').toLowerCase() } : null;
}

export function lightsFor(tier, passed) {
  if (tier === 'pc') return { pc: passed ? 'green' : 'yellow' };
  if (tier === 'phone') return { mobile: passed ? 'green' : 'yellow' };
  if (tier === 'slow') return {};
  return { base: 'yellow' };
}

export function findConfig(file, env = process.env) {
  if (String(env.KIT_TRACKER || '').toLowerCase() === 'off') return null;
  const read = (f) => ({ cfg: JSON.parse(fs.readFileSync(f, 'utf8')), at: f });
  if (env.KIT_TRACKER_CONFIG) return read(env.KIT_TRACKER_CONFIG);
  let dir = path.dirname(path.resolve(String(file)));
  for (;;) {
    const f = path.join(dir, 'kit-tracker.json');
    if (fs.existsSync(f)) return read(f);
    const up = path.dirname(dir);
    if (up === dir) return null;
    dir = up;
  }
}

export function commandFor(cfg, file, lights, env = process.env, exists = fs.existsSync) {
  const v = versionOf(file);
  if (!v) return { skip: 'not a model file' };
  if ((cfg.skip || []).some((re) => new RegExp(re).test(v.name))) return { skip: v.name + ' is skipped by the config' };
  const ref = (cfg.refs || {})[v.name] || v.name;
  if (!/^[a-z0-9][a-z0-9-]{0,63}$/.test(ref)) return { bad: 'no tracker ref can be made from ' + v.name };
  if (!Array.isArray(cfg.run) || !cfg.run.length) return { bad: 'kit-tracker.json has no run command' };
  const fill = (s, root) =>
    String(s)
      .replaceAll('{kit}', KIT)
      .replaceAll('{ref}', ref)
      .replaceAll('{root}', root || '');
  const roots = [env.KIT_TRACKER_ROOT, ...(cfg.roots || [])].filter(Boolean).map((r) => path.resolve(fill(r)));
  const needsRoot = cfg.run.some((s) => String(s).includes('{root}'));
  const fileArg = cfg.run.find((s) => String(s).includes('{root}'));
  const root = needsRoot ? roots.find((r) => exists(fill(fileArg, r))) : '';
  if (needsRoot && !root)
    return {
      bad: 'the project checkout named in kit-tracker.json is not here (set KIT_TRACKER_ROOT): ' + roots.join(', '),
    };
  const argv = cfg.run.map((s) => fill(s, root));
  for (const [k, l] of Object.entries(lights)) {
    if (!RANKED.includes(l)) return { bad: 'a light is red, yellow or green: ' + l };
    argv.push('--' + k, l);
  }
  return { argv, ref };
}

export function track(file, lights, env = process.env) {
  let found;
  try {
    found = findConfig(file, env);
  } catch (e) {
    return { configured: true, ok: false, said: 'kit-tracker.json cannot be read: ' + e.message };
  }
  if (!found)
    return {
      configured: false,
      ok: true,
      said:
        'no kit-tracker.json above ' +
        path.dirname(path.resolve(String(file))) +
        ' (KIT_TRACKER=off or none): the tracker is not told',
    };
  const c = commandFor(found.cfg, file, lights, env);
  if (c.skip) return { configured: true, ok: true, said: c.skip };
  if (c.bad) return { configured: true, ok: false, said: c.bad };
  const r = spawnSync(c.argv[0], c.argv.slice(1), { encoding: 'utf8', env, timeout: 60000 });
  const said = (String(r.stdout || '') + String(r.stderr || '')).trim().split('\n').filter(Boolean).pop() || '';
  if (r.error) return { configured: true, ok: false, said: 'the tracker command did not run: ' + r.error.message };
  return { configured: true, ok: r.status === 0, said: said || 'exit ' + r.status };
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const a = process.argv.slice(2),
    file = a.find((x, i) => !x.startsWith('--') && !(i > 0 && a[i - 1].startsWith('--')));
  if (!file) {
    console.error('usage: node tools/tracker.mjs <file.glb> [--<stage> red|yellow|green]...');
    process.exit(2);
  }
  const lights = {};
  for (let i = 0; i < a.length; i++) if (a[i].startsWith('--')) lights[a[i].slice(2)] = a[++i];
  if (!Object.keys(lights).length) {
    const found = findConfig(file);
    const v = versionOf(file);
    console.log(
      found
        ? JSON.stringify(commandFor(found.cfg, file, lightsFor(v ? v.tier : 'original', true))) +
            ' (from ' +
            found.at +
            ')'
        : 'no kit-tracker.json applies to ' + file,
    );
    process.exit(0);
  }
  const r = track(file, lights);
  console.log('tracker: ' + r.said);
  process.exit(r.ok ? 0 : 1);
}
