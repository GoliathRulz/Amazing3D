// harness/amazing3d/help-pack.mjs - GENERATED: the help pack maker: STUDIO-GUIDE.md to studio/help-pack.js, one entry a
// topic.
// Never edit by hand: a new kit release brings a new copy (harness/amazing3d/STUDIO-GUIDE.md).
// help-pack.mjs: Amazing3D's help, from ONE source. Reads STUDIO-GUIDE.md (the detailed
// user guide, with its "try this" examples) and writes amazing3d-help-pack.js: every `###` topic with a
// `<!-- help id=".." ws=".." keys=".." -->` line becomes one entry, in the shape Avalon's engine takes (help/,
// help/: { id, title, text, context, keywords, tryThis }), plus the blocks the How to Use box draws
// (paragraphs, lists, tables). The page needs nothing else: the pack is a plain script, so the help chat runs
// on its own, with no server.
//
//   node help-pack.mjs           write the pack
//   node help-pack.mjs --check   fail when the pack is behind the guide (check:amazing3d runs this)
//
// Pure apart from reading the guide and writing the pack; no network. Exports parse() for the suite.
// Flow: the guide is read; parse() turns each topic into an entry; the pack is written, or compared with --check.
// Works with: STUDIO-GUIDE.md (the source) and studio/help.js (which shows it).
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

// The guide it reads, the pack it writes, and the workspaces a topic may name.
const ROOT = path.dirname(fileURLToPath(import.meta.url));
export const GUIDE = 'STUDIO-GUIDE.md';
export const PACK = 'studio/help-pack.js';
export const WORKSPACES = ['library', 'build', 'rig', 'author', 'animate', 'fit', 'versions', 'queue', 'picture'];
// A person's words and the words the guide uses for them (Avalon's synonyms: { word: [guide words] }).
export const SYNONYMS = {
  delete: ['bin'], remove: ['bin'], trash: ['bin'], erase: ['bin'], recycle: ['bin'],
  download: ['export', 'files'], keep: ['save'], store: ['save'],
  animation: ['moves', 'action'], anim: ['moves', 'action'], motion: ['moves', 'action'], clip: ['moves', 'action'],
  photo: ['picture'], image: ['picture'], drawing: ['picture'], art: ['picture', 'fit'], reference: ['sheet', 'picture'],
  turnaround: ['sheet'], angle: ['views'], angles: ['views'], view: ['views'],
  naked: ['clothes', 'base'], nude: ['clothes', 'base'], undress: ['clothes', 'base'], outfit: ['clothes'],
  mesh: ['author', 'vertex'], polygon: ['triangles'], polys: ['triangles'], poly: ['triangles'], lod: ['versions'],
  mobile: ['phone'], iphone: ['phone'], ipad: ['tablet'], desktop: ['pc'], computer: ['pc'],
  hotkey: ['shortcuts', 'keys'], hotkeys: ['shortcuts', 'keys'], keyboard: ['keys', 'shortcuts'],
  monitor: ['screen'], monitors: ['screens'], undock: ['pop'], detach: ['pop'],
  bones: ['rig'], skeleton: ['rig'], joint: ['rig'], rigging: ['rig'], symmetry: ['mirror'], symmetric: ['mirror'], weight: ['weights'], skinning: ['weights'],
  terrain: ['land'], landscape: ['land'], ground: ['land'], map: ['land'],
  car: ['machine'], vehicle: ['machine'], robot: ['machine'],
  noise: ['sound'], audio: ['sound'], sfx: ['sound'], particles: ['effects'], vfx: ['effects'],
  price: ['cost'], money: ['cost'], pay: ['cost'], paid: ['cost'], charge: ['cost'],
  find: ['search'], where: ['search', 'screen'],
  broken: ['wrong'], bug: ['wrong'], error: ['wrong'], stuck: ['wrong'],
  colour: ['material', 'tint'], color: ['material', 'tint'], paint: ['material', 'tint'], metal: ['material'],
  request: ['queue'], ask: ['queue', 'help'], order: ['queue'],
  tour: ['walkthrough'], tutorial: ['walkthrough', 'guide'], manual: ['guide'],
};

const strip = (t) => t.replace(/\*\*([^*]+)\*\*/g, '$1').replace(/`([^`]+)`/g, '$1').replace(/\s+/g, ' ').trim();
const attrs = (line) => Object.fromEntries([...line.matchAll(/\b(\w+)="([^"]*)"/g)].map((m) => [m[1], m[2]]));

/** The guide's help topics, in order: { sections: [{ title, ids }], entries: [...] }. Throws on a malformed topic. */
export function parse(md) {
  const lines = md.replace(/\r\n/g, '\n').split('\n');
  const sections = []; const entries = []; const seen = new Set();
  let section = null; let cur = null; let block = null; let inTry = false; let devs = false;
  const close = () => { block = null; };
  const finish = () => {
    if (!cur) return;
    if (!cur.tryThis.length) throw new Error('"' + cur.title + '" has no Try this list');
    cur.text = cur.blocks.map((b) => b.p || (b.ul || b.ol || []).join(' ') || (b.table || []).map((r) => r.join(': ')).join('. ')).concat(cur.tryThis).join(' ');
    entries.push(cur); cur = null; close(); inTry = false;
  };
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    if (/^## /.test(line)) { finish(); const title = strip(line.slice(3)); devs = /^For developers$/i.test(title); section = devs ? null : { title, ids: [] }; if (section) { sections.push(section); } continue; }
    if (/^### /.test(line)) {
      finish();
      if (devs || !section) continue;
      const title = strip(line.slice(4)); const meta = /^<!-- help /.test(lines[i + 1] || '') ? attrs(lines[++i]) : null;
      if (!meta || !meta.id) throw new Error('"' + title + '" has no <!-- help id=".." --> line under it');
      if (seen.has(meta.id)) { throw new Error('two topics are "' + meta.id + '"'); } seen.add(meta.id);
      const ws = (meta.ws || 'all').split(',').map((x) => x.trim()).filter(Boolean);
      for (const w of ws) if (w !== 'all' && !WORKSPACES.includes(w)) throw new Error('"' + title + '": no workspace "' + w + '"');
      cur = { id: meta.id, title, section: section.title, context: ws.includes('all') ? [] : ws, keywords: (meta.keys || '').split(',').map((x) => x.trim()).filter(Boolean), blocks: [], tryThis: [], text: '' };
      section.ids.push(meta.id); continue;
    }
    if (!cur) continue;
    if (/^Try this:\s*$/.test(line)) { close(); inTry = true; continue; }
    if (inTry) { const m = /^- (.+)$/.exec(line); if (m) { cur.tryThis.push(strip(m[1])); } else if (/^\s{2,}\S/.test(line) && cur.tryThis.length) { cur.tryThis[cur.tryThis.length - 1] += ' ' + strip(line); } continue; }
    if (!line.trim()) { close(); continue; }
    let m;
    m = /^\|(.+)\|\s*$/.exec(line);
    if (m) {
      const cells = m[1].split('|').map(strip);
      if (cells.every((c) => /^-+$/.test(c))) continue;
      if (!block || !block.table) { block = { table: [] }; cur.blocks.push(block); }
      block.table.push(cells); continue;
    }
    m = /^- (.+)$/.exec(line);
    if (m) { if (!block || !block.ul) { block = { ul: [] }; cur.blocks.push(block); } block.ul.push(strip(m[1])); continue; }
    m = /^\d+\. (.+)$/.exec(line);
    if (m) { if (!block || !block.ol) { block = { ol: [] }; cur.blocks.push(block); } block.ol.push(strip(m[1])); continue; }
    if (/^\s{2,}\S/.test(line) && block && (block.ul || block.ol)) { const l = block.ul || block.ol; l[l.length - 1] = strip(l[l.length - 1] + ' ' + line); continue; }
    if (block && block.p != null) { block.p = strip(block.p + ' ' + line); continue; }
    block = { p: strip(line) }; cur.blocks.push(block);
  }
  finish();
  if (!entries.length) throw new Error('no help topics in the guide');
  return { sections: sections.filter((s) => s.ids.length), entries };
}

/**
 * The pack as text: each field on its own line, and each entry of a list on one line, so a change shows as one line.
 */
function rowsOf(data) {
  const row = (v) => Array.isArray(v) && v.length ? '[\n  ' + v.map((x) => JSON.stringify(x)).join(',\n  ') + '\n ]' : JSON.stringify(v);
  return '{\n' + Object.entries(data).map(([k, v]) => ' ' + JSON.stringify(k) + ': ' + row(v)).join(',\n') + '\n}';
}

/** The pack file, as text. Deterministic: the same guide gives the same bytes. */
export function packText(md) {
  const { sections, entries } = parse(md);
  const data = { source: GUIDE, workspaces: WORKSPACES, sections, entries: entries.map(({ section, ...e }) => e), synonyms: SYNONYMS };
  return '/* GENERATED by harness/amazing3d/help-pack.mjs from ' + GUIDE + '. Do not edit: change the guide and run it again\n' +
    ' * (the kit selftest fails when this file is behind the guide). Amazing3D\'s help topics for How to Use and its Ask box\n' +
    ' * (Avalon, harness/amazing3d/help/): data only, no network, no storage.\n' +
    ' * Flow: the page loads it once as a plain script, then How to Use and the Ask box read the same topics.\n' +
    ' * Works with: the studio\'s help panel and Avalon\'s Ask box. */\n' +
    '(function (root) { \'use strict\'; root.A3DHelpPack = ' + rowsOf(data) + '; })(typeof window !== \'undefined\' ? window : globalThis);\n';
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const md = fs.readFileSync(path.join(ROOT, GUIDE), 'utf8');
  const out = packText(md);
  const file = path.join(ROOT, PACK);
  if (process.argv.includes('--check')) {
    const have = fs.existsSync(file) ? fs.readFileSync(file, 'utf8') : '';
    if (have !== out) { console.error('amazing3d help pack: ' + PACK + ' is behind ' + GUIDE + '; run node harness/amazing3d/help-pack.mjs'); process.exit(1); }
    console.log('amazing3d help pack: current (' + parse(md).entries.length + ' topics)');
  } else {
    fs.writeFileSync(file, out);
    console.log('amazing3d help pack: wrote ' + PACK + ' (' + parse(md).entries.length + ' topics)');
  }
}
