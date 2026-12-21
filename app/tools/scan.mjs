#!/usr/bin/env node
// app/tools/scan.mjs - the weekly security scan of what this tree ships (the app's weekly-scan workflow runs it):
// every part in the release's component list (the rules pack's engines and every crates.io crate of the desktop app)
// is looked up on OSV.dev by its package address; only names and versions are sent.
//
//   node app/tools/scan.mjs [--json <file>]     exit 0 when nothing is known, 3 when a part has a known vulnerability,
//                                               1 when OSV.dev could not be asked; an "unmaintained" advisory is
//                                               listed as a notice and never fails the run
// Flow: list the components with a package address, ask OSV.dev in one batch, print what it finds (or write it with
// --json) and exit with the verdict.
// Works with: lib.mjs (the component list), web/lib/updates.mjs (noticeKind, the rule the installed apps use too),
// the app-security workflow.
import fs from 'node:fs';
import path from 'node:path';
import { APP, cargoCrates, components } from './lib.mjs';
import { noticeKind } from '../web/lib/updates.mjs';

const list = components(cargoCrates(path.join(APP, 'desktop', 'src-tauri', 'Cargo.lock'))).components.filter(
  (c) => c.purl,
);
let body;
try {
  const res = await fetch('https://api.osv.dev/v1/querybatch', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'User-Agent': 'Amazing3D-scan' },
    body: JSON.stringify({ queries: list.map((c) => ({ package: { purl: c.purl } })) }),
  });
  if (!res.ok) throw new Error('HTTP ' + res.status);
  body = await res.json();
} catch (err) {
  console.error('scan: OSV.dev could not be asked: ' + err.message);
  process.exit(1);
}
const findings = [];
const notices = [];
for (const [i, r] of (body.results || []).entries())
  for (const v of r.vulns || []) {
    // the full record says whether it is only a notice ("unmaintained"); one that cannot be read counts as a finding
    let d = null;
    try {
      d = await (
        await fetch('https://api.osv.dev/v1/vulns/' + encodeURIComponent(v.id), {
          headers: { 'User-Agent': 'Amazing3D-scan' },
        })
      ).json();
    } catch {
      /* stays a finding */
    }
    const kind = noticeKind(d);
    (kind ? notices : findings).push({
      ...(kind ? { kind } : {}),
      component: list[i].name,
      version: list[i].version,
      in: list[i].in,
      id: v.id,
      link: 'https://osv.dev/vulnerability/' + v.id,
    });
  }
const i = process.argv.indexOf('--json');
if (i > 0)
  fs.writeFileSync(
    process.argv[i + 1],
    JSON.stringify({ at: new Date().toISOString(), parts: list.length, findings, notices }, null, 1) + '\n',
  );
console.log('scan: ' + list.length + ' parts checked on OSV.dev, ' + findings.length + ' known vulnerabilities');
for (const f of findings) console.log('  ' + f.component + ' ' + f.version + ' (' + f.in + '): ' + f.id + ' ' + f.link);
for (const f of notices)
  console.log('  notice, not a vulnerability: ' + f.component + ' ' + f.version + ' is ' + f.kind + ': ' + f.id);
process.exit(findings.length ? 3 : 0);
