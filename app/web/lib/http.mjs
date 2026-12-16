// app/web/lib/http.mjs - small HTTP helpers for the web edition: bodies with a size cap, JSON answers, cookies and the
// security headers every answer carries.
export const SHELL_CSP =
  "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; " +
  "frame-src 'self'; font-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'";
// the studio's own policy (as the Harness Kit's), except that the shell on the same site may frame it
export const STUDIO_CSP =
  "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; " +
  "connect-src 'self'; font-src 'self'; frame-ancestors 'self'; base-uri 'none'; form-action 'self'";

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

export async function readJson(req, max = 16 * 1024) {
  const type = String(req.headers['content-type'] || '');
  if (!type.startsWith('application/json')) throw Object.assign(new Error('send JSON'), { status: 415 });
  const b = await readBody(req, max);
  try {
    const v = JSON.parse(b.toString('utf8') || '{}');
    if (!v || typeof v !== 'object' || Array.isArray(v)) throw new Error();
    return v;
  } catch (err) {
    throw Object.assign(new Error('bad JSON'), { status: 400 });
  }
}

export function cookies(req) {
  const out = {};
  for (const part of String(req.headers.cookie || '').split(';')) {
    const i = part.indexOf('=');
    if (i > 0) out[part.slice(0, i).trim()] = part.slice(i + 1).trim();
  }
  return out;
}
