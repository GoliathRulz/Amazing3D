#!/usr/bin/env node
// start.mjs - starts the Amazing3D web edition and keeps it running across updates. It reads current.json (the version
// to run, written by the server after a signed update or a roll back), starts versions/<version>/web/server.mjs, and
// starts it again when it exits with 75 (an update or roll back asked for a restart). Any other exit ends this launcher
// with the same code, so systemd, Docker or your own service manager sees it. This file is not replaced by updates.
// Flow: check the Node version, read current.json, start that version's server as a child, and start it again on exit
// 75.
// Works with: versions/<version>/web/server.mjs (the server it runs), current.json (written by updates.mjs).
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

// The install folder (where this launcher sits beside current.json and versions/), and the Node 22 floor.
const ROOT = path.dirname(fileURLToPath(import.meta.url));
const major = Number(process.versions.node.split('.')[0]);
if (major < 22) {
  console.error('Amazing3D needs Node 22 or newer (this is ' + process.version + ').');
  process.exit(1);
}

// Returns the version current.json names, refusing a name that is not X.Y.Z.
function current() {
  const c = JSON.parse(fs.readFileSync(path.join(ROOT, 'current.json'), 'utf8'));
  if (!/^\d+\.\d+\.\d+$/.test(String(c.version))) throw new Error('current.json names no version');
  return c.version;
}

// Starts the current version's server, passes on a stop signal, and restarts it when it exits with 75.
function run() {
  const v = current();
  const server = path.join(ROOT, 'versions', v, 'web', 'server.mjs');
  console.log('[start] Amazing3D web edition ' + v);
  const child = spawn(process.execPath, [server], { stdio: 'inherit', env: process.env });
  const stop = (sig) => child.kill(sig);
  process.once('SIGINT', stop);
  process.once('SIGTERM', stop);
  child.on('exit', (code, signal) => {
    process.off('SIGINT', stop);
    process.off('SIGTERM', stop);
    if (code === 75) {
      console.log('[start] restarting after an update or roll back');
      setTimeout(run, 500);
      return;
    }
    process.exit(signal ? 1 : (code ?? 1));
  });
}
run();
