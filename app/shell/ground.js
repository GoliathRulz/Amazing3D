// app/shell/ground.js - clears a flat background from a picture of art, so a figure drawn on a plain green (or any
// one-colour) ground can be used at once: every model tool needs the figure alone on a clear background.
// Flow: ready(bytes) reads the picture into a canvas; when it already has a clear ground, or its edges are not one
// colour, it is sent back as it came. Otherwise cut() clears the ground joined to the edges, and the gaps of that
// colour the figure closes in (between an arm and the body, say), softens the figure's edge and takes the ground's
// tint off it, then the picture goes back as a PNG with its alpha. Nothing leaves the computer.
// Works with: shell.js and learn.js (they send every art picture through read() before the model tools see it),
// web/test/ground.test.mjs (the tests of cut()).
(function (root) {
  'use strict';
  // The alpha under which a pixel counts as clear, and the share of clear pixels that makes a picture a cut-out
  // already (the same as the rules pack's makeshape.py check).
  const CLEAR = 13;
  const CUT_ALREADY = 0.01;
  // How many pixels in from each edge are read to find the ground's colour.
  const RING = 2;
  // The share of the edge pixels that must be near one colour for the ground to count as flat.
  const FLAT = 0.9;
  // The share of the picture's height, from the top, whose edges are read when the whole ring is not flat.
  const UPPER = 0.6;
  // Colour distances from the ground (0 to 441): near enough to be ground when joined to the edge, near enough for a
  // closed-in gap, and the end of the soft edge (a pixel this far from the ground stays solid).
  const JOINED = 60;
  const GAP = 32;
  const SOLID_AT = 90;
  // The smallest closed-in gap cleared, as a share of the picture: smaller spots of that colour are left as drawn.
  const LEAST_GAP = 0.00001;
  // How far one channel of the ground must stand above the other two for its tint to be taken off the figure's edge.
  const TINTED = 40;
  // On a tinted ground: the distance given to a pixel with none of the ground's tint, and how much plain colour
  // distance a shaded or lit patch of the ground may have before that counts too.
  const TINT_SCALE = 133;
  const SHADE = 100;
  // The most of the picture the ground may cover: past this the figure was taken for ground, and nothing is changed.
  const MOST_GROUND = 0.97;

  // Returns the ground's colour and whether the edges are flat, from the outer RING pixels of the picture. A picture
  // cut off at the bottom (a head and shoulders close-up, whose shirt fills the lower edges) is judged by its top and
  // the upper part of its sides instead, when the whole ring is not flat.
  function edgeColour(px, w, h) {
    const whole = ringColour(px, w, h, h);
    return whole.flat ? whole : ringColour(px, w, h, Math.round(h * UPPER));
  }

  // Returns the colour and flatness of the outer RING pixels in the rows above `below`.
  function ringColour(px, w, h, below) {
    const rs = [],
      gs = [],
      bs = [];
    for (let y = 0; y < below; y++)
      for (let x = 0; x < w; x++) {
        if (x >= RING && x < w - RING && y >= RING && y < h - RING) {
          x = w - RING - 1;
          continue;
        }
        const i = (y * w + x) * 4;
        rs.push(px[i]);
        gs.push(px[i + 1]);
        bs.push(px[i + 2]);
      }
    const mid = (a) => a.sort((p, q) => p - q)[a.length >> 1];
    const colour = [mid(rs.slice()), mid(gs.slice()), mid(bs.slice())];
    let near = 0;
    for (let k = 0; k < rs.length; k++)
      if (Math.hypot(rs[k] - colour[0], gs[k] - colour[1], bs[k] - colour[2]) <= JOINED) near++;
    return { colour, flat: rs.length > 0 && near / rs.length >= FLAT };
  }

  // Grows one region from the seeds through the pixels whose distance passes `inside`, never through `done` ones, and
  // returns the pixel numbers it reached (each marked in `done`).
  function grow(seeds, w, h, inside, done) {
    const got = [];
    const stack = seeds.filter((p) => !done[p] && inside(p));
    for (const p of stack) done[p] = 1;
    while (stack.length) {
      const p = stack.pop();
      got.push(p);
      const x = p % w;
      const next = [x > 0 ? p - 1 : -1, x < w - 1 ? p + 1 : -1, p >= w ? p - w : -1, p < w * (h - 1) ? p + w : -1];
      for (const q of next)
        if (q >= 0 && !done[q] && inside(q)) {
          done[q] = 1;
          stack.push(q);
        }
    }
    return got;
  }

  // Clears a flat ground from RGBA pixels in place. Returns { cleared, why, share }: cleared says whether anything
  // changed, why says why not, share is the part of the picture now clear.
  function cut(px, w, h) {
    const n = w * h;
    let clear = 0;
    for (let p = 0; p < n; p++) if (px[p * 4 + 3] < CLEAR) clear++;
    if (clear / n >= CUT_ALREADY) return { cleared: false, why: 'already cut out', share: clear / n };
    const { colour, flat } = edgeColour(px, w, h);
    if (!flat) return { cleared: false, why: 'the background is not one flat colour', share: 0 };
    const top = colour.indexOf(Math.max(...colour));
    const others = [0, 1, 2].filter((c) => c !== top);
    const lead = colour[top] - Math.max(...others.map((c) => colour[c]));
    const tinted = lead > TINTED;
    // how far each pixel is from the ground: on a tinted ground by how much less of its tint it carries (a shaded or
    // lit patch of ground keeps its tint, a figure's shadowed skin does not), else by plain colour distance
    const dist = new Float32Array(n);
    for (let p = 0; p < n; p++) {
      const i = p * 4;
      const plain = Math.hypot(px[i] - colour[0], px[i + 1] - colour[1], px[i + 2] - colour[2]);
      if (!tinted) {
        dist[p] = plain;
        continue;
      }
      const own = px[i + top] - Math.max(px[i + others[0]], px[i + others[1]]);
      dist[p] = Math.max(TINT_SCALE * (1 - own / lead), plain - SHADE);
    }
    const ground = new Uint8Array(n);
    const edge = [];
    for (let x = 0; x < w; x++) edge.push(x, (h - 1) * w + x);
    for (let y = 0; y < h; y++) edge.push(y * w, y * w + w - 1);
    const outside = grow(edge, w, h, (p) => dist[p] <= JOINED, ground);
    // the closed-in gaps: regions of nearly the ground's own colour that the figure surrounds
    const seen = new Uint8Array(ground);
    const gaps = [];
    for (let p = 0; p < n; p++) {
      if (seen[p] || dist[p] > GAP) continue;
      const region = grow([p], w, h, (q) => dist[q] <= GAP, seen);
      if (region.length >= Math.max(16, LEAST_GAP * n)) for (const q of region) gaps.push(q);
    }
    for (const p of gaps) ground[p] = 1;
    const share = (outside.length + gaps.length) / n;
    if (share > MOST_GROUND || share < CUT_ALREADY)
      return { cleared: false, why: 'no figure could be told from the background', share: 0 };
    for (let p = 0; p < n; p++) {
      if (ground[p]) {
        px[p * 4 + 3] = 0;
        continue;
      }
      const x = p % w;
      let touches = false;
      for (let dy = -1; dy <= 1 && !touches; dy++)
        for (let dx = -1; dx <= 1; dx++) {
          const q = p + dy * w + dx;
          if (x + dx >= 0 && x + dx < w && q >= 0 && q < n && ground[q]) {
            touches = true;
            break;
          }
        }
      if (!touches) continue;
      const a = Math.min(1, Math.max(0, (dist[p] - GAP) / (SOLID_AT - GAP)));
      px[p * 4 + 3] = Math.round(a * px[p * 4 + 3]);
      if (tinted) {
        const cap = Math.max(...others.map((c) => px[p * 4 + c]));
        if (px[p * 4 + top] > cap) px[p * 4 + top] = cap;
      }
    }
    return { cleared: true, why: '', share };
  }

  const PNG = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]; // the eight bytes every PNG file starts with

  // Returns { bytes, said } for one picture: the bytes to send on, and a line saying what was done to it ('' when it
  // was sent as it came). A picture the window cannot read is sent as it came, for the model tools to judge.
  async function ready(bytes) {
    if (typeof createImageBitmap !== 'function' || typeof document === 'undefined') return { bytes, said: '' };
    let image;
    try {
      image = await createImageBitmap(new Blob([bytes]), {
        premultiplyAlpha: 'none',
        colorSpaceConversion: 'none',
      });
    } catch {
      return { bytes, said: '' };
    }
    const canvas = document.createElement('canvas');
    canvas.width = image.width;
    canvas.height = image.height;
    const ctx = canvas.getContext('2d', { willReadFrequently: true });
    ctx.drawImage(image, 0, 0);
    image.close();
    const data = ctx.getImageData(0, 0, canvas.width, canvas.height);
    const r = cut(data.data, canvas.width, canvas.height);
    // a JPEG or WebP (even one named .png) is written out again as a PNG, the one kind the model tools take
    const png = bytes.length > 8 && PNG.every((b, i) => bytes[i] === b);
    if (!r.cleared && png) return { bytes, said: r.why === 'already cut out' ? '' : 'left as it is: ' + r.why + '.' };
    if (r.cleared) ctx.putImageData(data, 0, 0);
    const blob = await new Promise((done) => canvas.toBlob(done, 'image/png'));
    if (!blob) return { bytes, said: '' };
    const parts = [];
    if (!png) parts.push('it was turned into a .png picture');
    if (r.cleared) parts.push('its flat background was cleared (' + Math.round(100 * r.share) + '% of the picture)');
    else if (r.why !== 'already cut out') parts.push('its background was left as it is: ' + r.why);
    return { bytes: new Uint8Array(await blob.arrayBuffer()), said: parts.join('; ') + '.' };
  }

  // Returns one picked file's bytes ready for the model tools, adding a line to `notes` when it was changed.
  async function read(file, view, notes) {
    const r = await ready(new Uint8Array(await file.arrayBuffer()));
    if (r.said) notes.push('The ' + view + ' picture: ' + r.said);
    return r.bytes;
  }

  root.A3DGround = { cut, ready, read };
})(typeof window !== 'undefined' ? window : globalThis);
