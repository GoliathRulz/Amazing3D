#!/usr/bin/env node
// app/tools/push-to-game.mjs - proves that a models folder the app wrote is ready for a game: its library.json passes
// the studio's own library check (the one a game's library is held to), and every file the library names is a real
// glTF 2.0 .glb whose triangle count matches the count written for it.
//
//   node app/tools/push-to-game.mjs <models folder>     exit 0 when ready, 1 with every problem listed
// Flow: read <folder>/library.json, run the studio's checkLibrary on it, then open each listed file under
// <folder>/<id>/ and compare its triangles with versions.tris; print what is wrong and exit with the verdict.
// Works with: amazing3d/studio/amazing3d.js (checkLibrary), web/lib/project.mjs (checkGlb, glbTris), the web test and
// the desktop job of app-check.yml, which runs it on the library the Rust tests write.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { checkGlb, glbTris } from '../web/lib/project.mjs';

// The studio folder of this tree: the library check lives in its amazing3d.js.
const STUDIO = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..', 'amazing3d', 'studio');

// Lists every reason the models folder at dir is not ready for a game; an empty list means it is ready.
export async function pushToGame(dir) {
  // the studio's modules expect a browser window; the check itself reads only the library object
  globalThis.window ??= globalThis;
  // a file URL, not a path: on Windows a path's drive letter reads as a URL scheme
  const { checkLibrary } = await import(pathToFileURL(path.join(STUDIO, 'amazing3d.js')).href);
  let lib;
  try {
    lib = JSON.parse(fs.readFileSync(path.join(dir, 'library.json'), 'utf8'));
  } catch (err) {
    return ['library.json could not be read: ' + err.message];
  }
  const bad = checkLibrary(lib);
  for (const it of Array.isArray(lib.items) ? lib.items : []) {
    const tris = (it.versions && it.versions.tris) || {};
    for (const [slot, name] of Object.entries(it.versions || {})) {
      if (slot === 'tris') continue;
      const f = path.join(dir, it.id, name);
      let buf;
      try {
        buf = fs.readFileSync(f);
        checkGlb(buf);
      } catch (err) {
        bad.push(it.id + ': ' + name + ' is missing or not a .glb (' + err.message + ')');
        continue;
      }
      if (glbTris(buf) !== tris[slot])
        bad.push(it.id + ': ' + name + ' draws ' + glbTris(buf) + ' triangles, the library says ' + tris[slot]);
    }
  }
  return bad;
}

// run as a command when node was started on this file (Windows may spell the drive letter in either case)
const same = (a, b) => (process.platform === 'win32' ? a.toLowerCase() === b.toLowerCase() : a === b);
if (process.argv[1] && same(path.resolve(process.argv[1]), fileURLToPath(import.meta.url))) {
  const dir = process.argv[2];
  if (!dir) {
    console.error('usage: node app/tools/push-to-game.mjs <models folder>');
    process.exit(1);
  }
  const bad = await pushToGame(path.resolve(dir));
  for (const b of bad) console.error('push-to-game: ' + b);
  console.log(bad.length ? 'push-to-game: NOT READY, ' + bad.length + ' problem(s)' : 'push-to-game: ready');
  process.exit(bad.length ? 1 : 0);
}
