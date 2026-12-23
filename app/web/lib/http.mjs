// app/web/lib/http.mjs - small HTTP helpers for the web edition: bodies with a size cap, JSON answers, cookies and the
// security headers every answer carries.
// Flow: server.mjs calls these for every answer: send() and json() write a body with headers(), readBody() and
// readJson() read a request with a size cap, cookies() parses the Cookie header.
// Works with: server.mjs.
// The bar's Content-Security-Policy: only this site's own files, no inline script or style, never framed by another
// site.
export const SHELL_CSP =
  "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; " +
  "frame-src 'self'; font-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'";
// The tier maker's own policy (tiers-worker.js runs off the page): it may run WebAssembly, which the bar may not,
// and it may load nothing but the app's own scripts and connect to nothing at all.
export const WORKER_CSP = "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'";
// the studio's own policy (as the Harness Kit's), except that the shell on the same site may frame it
export const STUDIO_CSP =
  "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; " +
  "connect-src 'self'; font-src 'self'; frame-ancestors 'self'; base-uri 'none'; form-action 'self'";

// The Content-Type answered for each file extension the server serves.
export const TYPES = {
  html: 'text/html; charset=utf-8',
  js: 'text/javascript; charset=utf-8',
  mjs: 'text/javascript; charset=utf-8',
  css: 'text/css; charset=utf-8',
  json: 'application/json; charset=utf-8',
  txt: 'text/plain; charset=utf-8',
  md: 'text/plain; charset=utf-8',
  svg: 'image/svg+xml',
  png: 'image/png',
  jpg: 'image/jpeg',
  jpeg: 'image/jpeg',
  webp: 'image/webp',
  glb: 'model/gltf-binary',
  gltf: 'model/gltf+json',
  bin: 'application/octet-stream',
  ogg: 'audio/ogg',
  mp3: 'audio/mpeg',
  wav: 'audio/wav',
};
export const ext = (f) => String((/\.([a-z0-9]+)$/i.exec(f) || [])[1] || '').toLowerCase();

// Returns the security headers every answer carries, with HSTS behind HTTPS and any extra headers added.
export function headers(secure, extra) {
  const h = {
    'X-Content-Type-Options': 'nosniff',
    'Referrer-Policy': 'no-referrer',
    'Cross-Origin-Opener-Policy': 'same-origin',
    'Cross-Origin-Resource-Policy': 'same-origin',
    'Permissions-Policy': 'camera=(), microphone=(), geolocation=(), payment=()',
  };
  if (secure) h['Strict-Transport-Security'] = 'max-age=31536000';
  return Object.assign(h, extra || {});
}

// Writes one answer: status, type, length and the security headers, then the body (none for a HEAD request).
export function send(res, ctx, status, type, body, extra) {
  const b = Buffer.isBuffer(body) ? body : Buffer.from(String(body));
  res.writeHead(
    status,
    headers(
      ctx.secure,
      Object.assign(
        {
          'Content-Type': type,
          'Content-Length': b.length,
          'Cache-Control': 'no-cache',
          'Content-Security-Policy': SHELL_CSP,
          'X-Frame-Options': 'DENY',
        },
        extra || {},
      ),
    ),
  );
  res.end(ctx.method === 'HEAD' ? undefined : b);
}

// Writes one JSON answer that is never cached.
export function json(res, ctx, status, payload, extra) {
  send(
    res,
    ctx,
    status,
    TYPES.json,
    JSON.stringify(payload),
    Object.assign({ 'Cache-Control': 'no-store' }, extra || {}),
  );
}

// Reads a request body into a Buffer, refusing with 413 once it passes max bytes.
export function readBody(req, max) {
  return new Promise((resolve, reject) => {
    const chunks = [];
    let size = 0;
    // past the cap: answer 413 and throw the rest away unread (the request time limit still ends it)
    let over = false;
    req.on('data', (c) => {
      if (over) return;
      size += c.length;
      if (size > max) {
        over = true;
        chunks.length = 0;
        reject(Object.assign(new Error('too large'), { status: 413 }));
        return;
      }
      chunks.push(c);
    });
    req.on('end', () => {
      if (!over) resolve(Buffer.concat(chunks));
    });
    req.on('error', reject);
  });
}

// Reads a JSON request body (application/json only, 16 KB by default) and returns the parsed object.
export async function readJson(req, max = 16 * 1024) {
  const type = String(req.headers['content-type'] || '');
  if (!type.startsWith('application/json')) throw Object.assign(new Error('send JSON'), { status: 415 });
  const b = await readBody(req, max);
  try {
    const v = JSON.parse(b.toString('utf8') || '{}');
    if (!v || typeof v !== 'object' || Array.isArray(v)) throw new Error();
    return v;
  } catch {
    throw Object.assign(new Error('bad JSON'), { status: 400 });
  }
}

// Parses the request's Cookie header into an object of names and values.
export function cookies(req) {
  const out = {};
  for (const part of String(req.headers.cookie || '').split(';')) {
    const i = part.indexOf('=');
    if (i > 0) out[part.slice(0, i).trim()] = part.slice(i + 1).trim();
  }
  return out;
}
