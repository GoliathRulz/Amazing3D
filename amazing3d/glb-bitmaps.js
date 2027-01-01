// harness/amazing3d/glb-bitmaps.js - GENERATED: a GLB's embedded pictures decoded from its own bytes, for pages that
// refuse blob: fetches.
// Never edit by hand: a new kit release brings a new copy (harness/amazing3d/README.md).
/**
 * glb-bitmaps.js - A .glb's embedded pictures decoded from their own bytes, SHARED.
 *
 * Why: three.js's GLTFLoader reads an embedded picture by fetching a `blob:` URL, and the site's page rules
 * (server/security-headers.js, connect-src 'self' ...) refuse that fetch, so a model drew with every picture refused
 * (lessons AR-56 and AR-63). One shared piece answers it, never another copy.
 *
 * WebP pictures too (lesson AR-71): the kit's models carry their pictures as EXT_texture_webp, whose texture names its
 * picture inside the extension, not in `source`, and three.js's own EXT_texture_webp plugin is asked first and reads it
 * through the same refused blob: fetch. Every model then drew with no pictures at all: white or black shapes. So this
 * plugin takes the name EXT_texture_webp: the loader keeps its plugins by name, so this one stands in that plugin's
 * place, ahead of the rest, and decodes both a WebP picture and a plain one. The page rules stay as they are; nothing
 * is fetched.
 *
 *   const loader = new THREE.GLTFLoader();
 *   loader.register(AMAZING3D_GLB_BITMAPS.plugin(THREE));   then loader.parse(buf, '', ok, no) as before
 *
 * Each texture's picture is taken from its bufferView and decoded with createImageBitmap (no fetch, no blob: URL);
 * a picture that is not embedded (a uri) is left to the loader's own path. A WebP picture this browser cannot decode
 * falls back to the texture's plain `source` when the file has one, as three.js's own plugin does.
 *
 * A device short of memory may ask for smaller pictures: plugin(THREE, { most: 256 }) hands out none wider or taller
 * than that, and decodes a few at a time so the full size ones are never all held together.
 * Flow: a texture names its picture, its bytes are known or decoded once, and each texture shows that one source.
 * Works with: a game's own memory saver, the games' model loaders, tools/kit-amazing3d.mjs,
 * tools/verify-small-memory.mjs
 */
(function (global) {
  'use strict';

  // The extension this stands in for: the loader keeps its plugins by name, so it is asked ahead of the rest.
  const NAME = 'EXT_texture_webp';

  /** The picture index a texture reads (pure): its EXT_texture_webp source first, then its plain source, or null. */
  function sources(tdef) {
    if (!tdef) return [];
    const out = [];
    const ext = tdef.extensions && tdef.extensions[NAME];
    if (ext && ext.source != null) out.push(ext.source);
    if (tdef.source != null && !out.includes(tdef.source)) out.push(tdef.source);
    return out;
  }

  // ONE COPY PER PICTURE ON THE PAGE. The library's models share their stuffs: a crate, a lamp post and a watchtower
  // carry the same plank picture inside each file, and two chipmunks the same fur. Each picture is known by its bytes,
  // so a second model that carries it shows the first one's, decoded once and held once by the graphics card. A picture
  // is remembered only while something still shows it, so nothing is kept back for a model that has gone.
  const shown = new Map(), bytesOf = new WeakMap();

  /** A picture's own name (pure): its kind, its size and a 64 bit sum of every byte. */
  function pictureKey(bytes, kind) {
    const b = new Uint8Array(bytes);
    let x = 0x811c9dc5, y = 0x9e3779b9;
    for (let i = 0; i < b.length; i += 1) {
      x = Math.imul(x ^ b[i], 0x01000193);
      y = Math.imul(y ^ b[i], 0x85ebca6b); y ^= y >>> 13;
    }
    return `${kind}:${b.length}:${x >>> 0}:${y >>> 0}`;
  }

  /** The size a picture is handed out at (pure): its own, or shrunk evenly until neither side is over `most`. */
  function fitted(width, height, most) {
    const share = most > 0 ? Math.min(1, most / Math.max(width, height)) : 1;
    return { width: Math.max(1, Math.round(width * share)), height: Math.max(1, Math.round(height * share)) };
  }

  /** A decoded picture made smaller, the big one let go at once. */
  async function shrink(full, size) {
    try {
      const small = await createImageBitmap(full, { resizeWidth: size.width, resizeHeight: size.height, resizeQuality: 'high' });
      if (small.width === size.width) return small;
      // a browser that does not know the resize words: a canvas does it
      small.close();
      const canvas = Object.assign(global.document.createElement('canvas'), size);
      canvas.getContext('2d').drawImage(full, 0, 0, size.width, size.height);
      return await createImageBitmap(canvas);
    } finally { full.close(); }
  }

  // The last small picture asked for in each lane: the next one in that lane waits for it.
  const lanes = [Promise.resolve(), Promise.resolve(), Promise.resolve(), Promise.resolve()];
  let asked = 0;
  /** One picture decoded the way glTF stores it, its first row at the top, and no bigger than `most` when given. */
  function decode(file, most) {
    const read = () => createImageBitmap(file, { imageOrientation: 'none' });
    if (!most) return read();
    const lane = asked % lanes.length;
    asked += 1;
    const mine = lanes[lane].then(read).then((full) => {
      const size = fitted(full.width, full.height, most);
      return size.width === full.width && size.height === full.height ? full : shrink(full, size);
    });
    lanes[lane] = mine.catch(() => null);
    return mine;
  }

  /** Whether a source is one of this decoder's, so it can be had again. */
  function known(source) { return bytesOf.has(source); }

  /** A source's picture decoded again from the bytes its model carried, for a page that let the first one go. */
  function again(source) { const { file, most } = bytesOf.get(source); return decode(file, most); }

  /** The three.js source for a picture's bytes: the one already on the page at that size, or a new one decoded now. */
  function sourceOf(THREE, bytes, kind, most) {
    const key = pictureKey(bytes, kind) + (most ? `:${most}` : ''), seen = shown.get(key), held = seen && (seen.ready ? seen.ready.deref() : seen.coming);
    // a page may have let a picture's pixels go once the card had them (`again` below): that one is decoded anew
    if (held && held.data !== null) return Promise.resolve(held);
    const entry = { coming: null, ready: null }, file = new Blob([bytes], { type: kind });
    entry.coming = decode(file, most).then((bmp) => {
      const source = new THREE.Texture(bmp).source;
      source.needsUpdate = true;
      bytesOf.set(source, { file, most });
      // a browser that cannot hold a thing loosely shares only while the first copy is still being decoded
      if (typeof WeakRef === 'function') { entry.ready = new WeakRef(source); entry.coming = null; } else shown.delete(key);
      return source;
    });
    entry.coming.catch(() => shown.delete(key));
    for (const [k, e] of shown) if (e.ready && !e.ready.deref()) shown.delete(k);
    shown.set(key, entry);
    return entry.coming;
  }

  /** The loader plugin that hands out those sources, for `loader.register()`; `most` is the longest side allowed. */
  function plugin(THREE, { most = 0 } = {}) {
    return (parser) => {
      const decoded = new Map();
      /** The source of one of the file's pictures, asked for once. */
      function picture(src) {
        if (!decoded.has(src)) decoded.set(src, parser.getDependency('bufferView', src.bufferView).then((bytes) => sourceOf(THREE, bytes, src.mimeType, most)));
        return decoded.get(src);
      }
      return {
        name: NAME,
        loadTexture(index) {
          const json = parser.json, tdef = json.textures && json.textures[index];
          if (!tdef || typeof createImageBitmap !== 'function' || !json.images) return null;
          const pics = sources(tdef).map((i) => json.images[i]).filter(Boolean);
          // a picture by uri (not embedded) is the loader's own to read
          if (!pics.length || pics.some((p) => p.bufferView == null)) return null;
          let got = picture(pics[0]);
          for (let i = 1; i < pics.length; i++) got = got.catch(() => picture(pics[i]));
          return got.then((source) => {
            const tex = new THREE.Texture();
            tex.source = source;
            tex.version += 1;   // ready to draw; the source keeps its own mark, so a shared one is not sent again
            tex.flipY = false; tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
            const smp = tdef.sampler != null && json.samplers ? json.samplers[tdef.sampler] : null;
            if (smp && smp.wrapS === 33071) tex.wrapS = THREE.ClampToEdgeWrapping;
            if (smp && smp.wrapT === 33071) tex.wrapT = THREE.ClampToEdgeWrapping;
            return tex;
          });
        },
      };
    };
  }

  global.AMAZING3D_GLB_BITMAPS = { plugin, sources, pictureKey, fitted, known, again, NAME };
  if (typeof module !== 'undefined' && module.exports) module.exports = global.AMAZING3D_GLB_BITMAPS;
})(typeof window !== 'undefined' ? window : globalThis);
