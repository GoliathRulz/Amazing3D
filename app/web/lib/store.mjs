// app/web/lib/store.mjs - the web edition's own files, kept in its data folder (never inside a version folder, so an
// update or a roll back never touches them): the owner (owner.json), settings (settings.json) and the audit log
// (audit.jsonl, one line per sign-in, update, roll back). Writes go to a temporary file and are renamed into place.
// Flow: createStore(dir) returns read(), write() and audit(); every other part of the server keeps its files through
// it.
// Works with: server.mjs, auth.mjs, updates.mjs, project.mjs.
import fs from 'node:fs';
import path from 'node:path';

// Opens the data folder (made private to this user) and returns its JSON read and write and the audit log.
export function createStore(dir) {
  fs.mkdirSync(dir, { recursive: true, mode: 0o700 });
  const file = (n) => path.join(dir, n);
  const read = (n, dflt) => {
    try {
      return JSON.parse(fs.readFileSync(file(n), 'utf8'));
    } catch (err) {
      if (err.code === 'ENOENT') return dflt;
      throw err;
    }
  };
  const write = (n, v) => {
    const t = file(n) + '.' + process.pid + '.tmp';
    fs.writeFileSync(t, JSON.stringify(v, null, 1) + '\n', { mode: 0o600 });
    fs.renameSync(t, file(n));
  };
  return {
    dir,
    read,
    write,
    audit(event, detail) {
      // the log keeps the last 5 MB and the 5 MB before it (audit.1.jsonl), so it never fills the disk
      try {
        if (fs.statSync(file('audit.jsonl')).size > 5 * 1024 * 1024)
          fs.renameSync(file('audit.jsonl'), file('audit.1.jsonl'));
      } catch {
        /* none yet */
      }
      fs.appendFileSync(
        file('audit.jsonl'),
        JSON.stringify(Object.assign({ at: new Date().toISOString(), event }, detail || {})) + '\n',
        { mode: 0o600 },
      );
    },
    auditTail(n = 50) {
      try {
        return fs
          .readFileSync(file('audit.jsonl'), 'utf8')
          .trim()
          .split('\n')
          .slice(-n)
          .map((l) => JSON.parse(l));
      } catch {
        return [];
      }
    },
  };
}
