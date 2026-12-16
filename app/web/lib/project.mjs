// app/web/lib/project.mjs - the owner's own models: adding one from the app, and the studio's Bin (put a model aside,
// restore it within 30 days, after which its files go at the next start). Everything stays inside
// <data>/project/assets/models/. Same rules as the desktop app's project.rs.
//
// ADDING. A model is three glTF 2.0 binary files (.glb): the Original and its PC and Phone builds (the library's
// three-versions rule, kit S46: the studio refuses a library entry without all three).
// Each is checked to be a real GLB (its header and its own length) and at most 200 MB before it is kept. The entry in
// library.json is written by the server, never sent by the page: only the name, category and kind come from the owner.
// Flow: the server calls createProject(project, store); upload() takes each version's file, add() checks them and adds
// the model to the library, binPut and binRestore move a model in and out of the Bin, and cleanUp() removes what has
// been in the Bin past its days.
// Works with: studio.mjs (the library the studio reads), store.mjs, server.mjs (the routes),
// desktop/src-tauri/src/project.rs (the same rules on the desktop).
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { EMPTY_LIBRARY } from './studio.mjs';

// The largest model file accepted, the three versions a model keeps (Original, PC and Phone), and how long the Bin
// keeps a model.
export const MAX_MODEL = 200 * 1024 * 1024;
export const SLOTS = ['original', 'pc', 'phone'];
const BIN_DAYS = 30;
const DAY = 24 * 60 * 60 * 1000;

/** Throws unless the bytes are a glTF 2.0 binary file whose header length matches. */
export function checkGlb(buf) {
  if (!Buffer.isBuffer(buf) || buf.length < 20)
    throw Object.assign(new Error('that is not a .glb model file'), { status: 400 });
  if (buf.toString('latin1', 0, 4) !== 'glTF' || buf.readUInt32LE(4) !== 2)
    throw Object.assign(new Error('that is not a glTF 2.0 .glb file'), { status: 400 });
  if (buf.readUInt32LE(8) !== buf.length)
    throw Object.assign(new Error('the .glb file is cut short or has extra bytes'), { status: 400 });
  if (buf.length > MAX_MODEL) throw Object.assign(new Error('a model file may be at most 200 MB'), { status: 413 });
}

/** Triangles a .glb draws, counted as the studio counts them (index count, else vertex count, over 3, for each
 * triangle-list primitive of each mesh placed in the scene). 0 when its JSON cannot be read. */
export function glbTris(buf) {
  try {
    const len = buf.readUInt32LE(12);
    if (buf.toString('latin1', 16, 20) !== 'JSON' || 20 + len > buf.length) return 0;
    const g = JSON.parse(buf.toString('utf8', 20, 20 + len));
    const acc = g.accessors || [];
    const meshes = g.meshes || [];
    const nodes = g.nodes || [];
    const meshTris = (m) =>
      (m && Array.isArray(m.primitives) ? m.primitives : []).reduce((n, p) => {
        if (p.mode !== undefined && p.mode !== 4) return n;
        const a = p.indices !== undefined ? acc[p.indices] : acc[(p.attributes || {}).POSITION];
        return n + Math.floor(((a && a.count) || 0) / 3);
      }, 0);
    let total = 0;
    let seen = 0;
    const walk = (i, depth) => {
      const nd = nodes[i];
      if (!nd || depth > 64 || ++seen > 100000) return;
      if (nd.mesh !== undefined) total += meshTris(meshes[nd.mesh]);
      for (const c of nd.children || []) walk(c, depth + 1);
    };
    const sc = (g.scenes || [])[g.scene || 0];
    if (sc && Array.isArray(sc.nodes)) for (const i of sc.nodes) walk(i, 0);
    else total = meshes.reduce((n, m) => n + meshTris(m), 0);
    return total;
  } catch {
    return 0;
  }
}

/** A folder and id from a name: lower case letters, digits and dashes. */
export function slug(name) {
  return (
    String(name)
      .toLowerCase()
      .normalize('NFKD')
      .replace(/[^a-z0-9]+/g, '-')
      .replace(/^-+|-+$/g, '')
      .slice(0, 40)
      .replace(/-+$/, '') || 'model'
  );
}

// Builds the owner's model library over one project folder: adding models, the Bin and its clean-up.
export function createProject(project, store) {
  const models = path.join(project, 'assets', 'models');
  const incoming = path.join(project, 'incoming');
  const libFile = path.join(models, 'library.json');
  const binFile = path.join(project, 'bin.json');
  fs.mkdirSync(models, { recursive: true });

  const readJson = (f, dflt) => {
    try {
      return JSON.parse(fs.readFileSync(f, 'utf8'));
    } catch (err) {
      if (err.code === 'ENOENT') return dflt;
      throw err;
    }
  };
  const writeJson = (f, v) => {
    const t = f + '.' + process.pid + '.tmp';
    fs.writeFileSync(t, JSON.stringify(v, null, 1) + '\n');
    fs.renameSync(t, f);
  };
  const library = () => {
    const l = readJson(libFile, null);
    return l && Array.isArray(l.items) ? l : JSON.parse(JSON.stringify(EMPTY_LIBRARY));
  };

  /** Keeps one uploaded file for this session, until add() takes it (or the next upload replaces it). */
  function upload(sessKey, slot, buf) {
    if (!SLOTS.includes(slot)) throw Object.assign(new Error('unknown file slot'), { status: 400 });
    checkGlb(buf);
    fs.mkdirSync(incoming, { recursive: true, mode: 0o700 });
    fs.writeFileSync(path.join(incoming, sessKey + '-' + slot + '.glb'), buf);
    return { slot, bytes: buf.length };
  }

  /** Adds the uploaded files as a new library entry. */
  function add(sessKey, body) {
    const name = String(body.name || '')
      .trim()
      .replace(/\s+/g, ' ');
    // eslint-disable-next-line no-control-regex -- the guard is for control characters: a name may hold none
    if (name.length < 1 || name.length > 60 || /[\u0000-\u001f<>]/.test(name))
      throw Object.assign(new Error('a name is 1 to 60 characters, with no < or >'), { status: 400 });
    const lib = library();
    const category = String(body.category || '');
    if (!lib.categories.some((c) => c.id === category))
      throw Object.assign(new Error("pick one of the library's categories"), { status: 400 });
    const kind = String(body.kind || '')
      .trim()
      .toLowerCase();
    if (!/^[a-z ]{0,30}$/.test(kind))
      throw Object.assign(new Error('a kind is up to 30 letters, such as bird or house'), { status: 400 });
    // only the files the page sent for this model (a file left from an earlier try that failed is not taken)
    const sent = Array.isArray(body.slots) ? body.slots.map(String) : ['original'];
    const got = SLOTS.filter((s) => sent.includes(s) && fs.existsSync(path.join(incoming, sessKey + '-' + s + '.glb')));
    const missing = SLOTS.filter((s) => !got.includes(s));
    if (missing.length)
      throw Object.assign(
        new Error(
          'every model needs all three files: add the ' +
            missing.map((s) => ({ original: 'Original', pc: 'PC', phone: 'Phone' })[s]).join(' and ') +
            ' version',
        ),
        { status: 400 },
      );
    const tris = {};
    for (const s of SLOTS) tris[s] = glbTris(fs.readFileSync(path.join(incoming, sessKey + '-' + s + '.glb')));
    if (!SLOTS.every((s) => tris[s] > 0))
      throw Object.assign(new Error('a model file draws no triangles the studio can count'), { status: 400 });
    if (tris.pc > tris.original || tris.phone > tris.pc)
      throw Object.assign(
        new Error(
          'each version must be no heavier than the one before it: Original ' +
            tris.original +
            ', PC ' +
            tris.pc +
            ', Phone ' +
            tris.phone +
            ' triangles',
        ),
        { status: 400 },
      );
    let id = slug(name);
    const base = id;
    let n = 2;
    while (lib.items.some((it) => it.id === id) || fs.existsSync(path.join(models, id))) id = base + '-' + n++;
    const dir = path.join(models, id);
    const fileOf = { original: id + '.glb', pc: id + '.pc.glb', phone: id + '.phone.glb' };
    fs.mkdirSync(dir);
    for (const s of got) fs.renameSync(path.join(incoming, sessKey + '-' + s + '.glb'), path.join(dir, fileOf[s]));
    const versions = {};
    for (const s of got) versions[s] = fileOf[s];
    versions.tris = tris;
    const item = {
      id,
      name,
      category,
      kind: kind || undefined,
      format: 'gltf-2',
      base: '/assets/models/' + id + '/',
      entry: fileOf.original,
      files: got.map((s) => fileOf[s]),
      versions,
      tags: [
        ...new Set(
          [
            ...name
              .toLowerCase()
              .split(/[^a-z0-9]+/)
              .filter(Boolean),
            category,
            kind,
          ]
            .filter(Boolean)
            .concat(got.map((s) => (s === 'original' ? 'original' : s + ' version'))),
        ),
      ],
      usedIn: [],
      source: 'added in the Amazing3D app ' + new Date().toISOString().slice(0, 10),
    };
    lib.items.push(item);
    writeJson(libFile, lib);
    for (const s of SLOTS) fs.rmSync(path.join(incoming, sessKey + '-' + s + '.glb'), { force: true });
    if (store) store.audit('model-added', { id, files: item.files.length });
    return item;
  }

  // Returns the Bin's models with the days each has left before it goes.
  function binRows() {
    const bin = readJson(binFile, {});
    const t = Date.now();
    return Object.entries(bin).map(([id, r]) => {
      const days = Math.floor((t - r.at) / DAY);
      return { id, left: Math.max(0, BIN_DAYS - days), emptied: days >= BIN_DAYS };
    });
  }
  // Puts one model aside in the Bin by id, refusing an id the library does not have.
  function binPut(id) {
    if (!library().items.some((it) => it.id === id))
      throw Object.assign(new Error('there is no model with that id'), { status: 404 });
    const bin = readJson(binFile, {});
    if (!Object.hasOwn(bin, id)) {
      bin[id] = { at: Date.now() };
      writeJson(binFile, bin);
      if (store) store.audit('model-binned', { id });
    }
  }
  // Brings one model back from the Bin to the library, refusing one that is not in it.
  function binRestore(id) {
    const bin = readJson(binFile, {});
    const r = Object.hasOwn(bin, id) ? bin[id] : null;
    if (!r) throw Object.assign(new Error('that model is not in the bin'), { status: 404 });
    if (Date.now() - r.at >= BIN_DAYS * DAY)
      throw Object.assign(new Error('over 30 days in the bin: it can no longer be restored'), { status: 409 });
    delete bin[id];
    writeJson(binFile, bin);
    if (store) store.audit('model-restored', { id });
  }
  /** At start: models over 30 days in the bin lose their entry and their folder; stray uploads go. */
  function cleanUp() {
    const bin = readJson(binFile, {});
    const t = Date.now();
    const old = Object.keys(bin).filter((id) => t - bin[id].at >= BIN_DAYS * DAY);
    if (old.length) {
      const lib = library();
      for (const id of old) {
        const it = lib.items.find((x) => x.id === id);
        const m = it && /^\/assets\/models\/([a-z0-9-]+)\/$/.exec(String(it.base || ''));
        // only a folder no other entry uses
        if (m && !lib.items.some((x) => x !== it && String(x.base || '').startsWith('/assets/models/' + m[1] + '/')))
          fs.rmSync(path.join(models, m[1]), { recursive: true, force: true });
        lib.items = lib.items.filter((x) => x.id !== id);
        delete bin[id];
        if (store) store.audit('model-emptied', { id });
      }
      writeJson(libFile, lib);
      writeJson(binFile, bin);
    }
    fs.rmSync(incoming, { recursive: true, force: true });
  }

  return { models, upload, add, binRows, binPut, binRestore, cleanUp, library };
}

/** A key for one session's uploads that does not reveal the session id. */
export const uploadKey = (sid) =>
  crypto
    .createHash('sha256')
    .update('a3d-upload:' + sid)
    .digest('hex')
    .slice(0, 24);
