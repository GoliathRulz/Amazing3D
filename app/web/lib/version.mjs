// app/web/lib/version.mjs - plain X.Y.Z versions only; anything else is not a version here.
// Flow: parse() reads a version into its three numbers or null; compare() orders two versions.
// Works with: updates.mjs, server.mjs.
export function parse(v) {
  const m = /^v?(0|[1-9]\d{0,8})\.(0|[1-9]\d{0,8})\.(0|[1-9]\d{0,8})$/.exec(String(v || '').trim());
  return m ? [Number(m[1]), Number(m[2]), Number(m[3])] : null;
}
/** 1 when a is newer than b, -1 when older, 0 when the same. Throws on a non-version. */
export function compare(a, b) {
  const x = parse(a);
  const y = parse(b);
  if (!x || !y) throw new Error('not a version: ' + (x ? b : a));
  for (let i = 0; i < 3; i++) if (x[i] !== y[i]) return x[i] > y[i] ? 1 : -1;
  return 0;
}
