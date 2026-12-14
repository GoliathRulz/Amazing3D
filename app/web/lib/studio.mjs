// app/web/lib/studio.mjs - which file a studio path names, by the same rules the Harness Kit's Admin uses: studio code
// from the active rules pack's amazing3d/ folder, models only under the project's assets/models/. Pure path checks.
import path from 'node:path';

const CODE = new Set(['html', 'js', 'mjs', 'css', 'json', 'txt', 'png', 'jpg', 'webp']);
const TOP = new Set(['project.mjs', 'artaudit.mjs', 'glb-bitmaps.js', 'cues.js', 'cues-data.js']);
const NAME = /^[a-z0-9][a-z0-9._-]{0,80}$/i;
const MODEL = /^\/assets\/models\/([a-z0-9-]+)\/(?:([a-z0-9-]+)\/)?([a-z0-9][a-z0-9._-]{0,80})$/i;
const MODEL_TYPES = new Set(['json', 'glb', 'gltf', 'bin', 'png', 'jpg', 'jpeg', 'webp', 'ogg', 'mp3', 'wav', 'txt']);
const ext = (f) => String((/\.([a-z0-9]+)$/i.exec(f) || [])[1] || '').toLowerCase();

export const EMPTY_LIBRARY = {
  version: 1,
  categories: [
    { id: 'characters', name: 'Characters', line: 'People, creatures, birds and beasts.' },
    { id: 'buildings', name: 'Buildings', line: 'Houses, shops, towers, walls and gates.' },
    { id: 'devices', name: 'Devices and machines', line: 'Machines, carts, tools and contraptions.' },
    { id: 'landscaping', name: 'Landscaping', line: 'Trees, bushes, rocks, grass and ground cover.' },
    { id: 'props', name: 'Props and gear', line: 'Weapons, armour, furniture, signs and barrels.' },
    { id: 'scenery', name: 'Scenery sets', line: 'Boards, rooms, paths and fence lines.' },
  ],
  items: [],
};

/** The studio file a path names inside an amazing3d/ folder, or null. */
export function studioFile(root, p) {
  if (p === '/amazing3d/') return path.join(root, 'studio', 'index.html');
  const m = /^\/amazing3d\/(?:(studio|help|engine|ground)\/)?([^/]+)$/.exec(p);
  if (!m || !NAME.test(m[2]) || m[2].includes('..') || !CODE.has(ext(m[2]))) return null;
  if (!m[1] && !TOP.has(m[2])) return null;
  return path.join(root, m[1] || '', m[2]);
}

/** The project file a model path names, or null: never outside <project>/assets/models/. */
export function modelFile(project, p) {
  const m = MODEL.exec(p);
  if (!m || m[3].includes('..') || !MODEL_TYPES.has(ext(m[3]))) return null;
  return path.join(project, 'assets', 'models', m[1], m[2] || '', m[3]);
}
