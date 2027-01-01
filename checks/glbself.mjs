import { pictureSize } from './glbread.mjs';
import { checkModel } from './glbbasics.mjs';
import { headCheck } from './glbhead.mjs';
import { EYE_OUT, faceRound, outOfFace } from './glblook.mjs';

function eyeOnFace(up, roof) {
  const P = [],
    N = [];
  const sheet = (z, way) => {
    for (let x = -2; x <= 2; x += 0.25) for (let y = -2; y <= 2; y += 0.25) (P.push(x, y, z), N.push(0, 0, way));
  };
  sheet(0, 1);
  if (roof) sheet(up - 1.2, -0.5);
  const q = [0, 0, 0],
    nn = [0, 0, 0],
    n = faceRound([{ P, N }], [0, 0, up], 1, 0, q, nn);
  return outOfFace([0, 0, up], 1, n, q, nn);
}

export function tinyModel({
  tris = 1,
  weights = null,
  rotation = null,
  required = [],
  image = null,
  clip = null,
  y0 = 0,
} = {}) {
  const pos = new Float32Array([0, y0, 0, 1, y0, 0, 0, y0 + 1, 0]),
    parts = [Buffer.from(pos.buffer)];
  const json = {
    asset: { version: '2.0' },
    scene: 0,
    scenes: [{ nodes: [0] }],
    nodes: [{ name: 'root', mesh: 0 }],
    meshes: [{ primitives: [{ attributes: { POSITION: 0 } }] }],
    accessors: [{ bufferView: 0, componentType: 5126, count: 3, type: 'VEC3', min: [0, y0, 0], max: [1, y0 + 1, 0] }],
    bufferViews: [{ buffer: 0, byteOffset: 0, byteLength: 36 }],
    buffers: [{ byteLength: 0 }],
  };
  let off = 36;
  const add = (buf) => {
    const b = Buffer.from(buf.buffer || buf);
    json.bufferViews.push({ buffer: 0, byteOffset: off, byteLength: b.length });
    parts.push(b);
    off += b.length;
    const pad = (4 - (off % 4)) % 4;
    if (pad) {
      parts.push(Buffer.alloc(pad));
      off += pad;
    }
    return json.bufferViews.length - 1;
  };
  if (weights) {
    const j = add(new Uint8Array(12));
    const w = add(new Float32Array(weights));
    json.accessors.push(
      { bufferView: j, componentType: 5121, count: 3, type: 'VEC4' },
      { bufferView: w, componentType: 5126, count: 3, type: 'VEC4' },
    );
    Object.assign(json.meshes[0].primitives[0].attributes, { JOINTS_0: 1, WEIGHTS_0: 2 });
    json.nodes.push({ name: 'bone' });
    json.nodes[0].skin = 0;
    json.nodes[0].children = [1];
    json.skins = [{ joints: [1] }];
  }
  if (tris > 1)
    json.meshes[0].primitives[0].indices =
      (json.accessors.push({
        bufferView: add(new Uint16Array(tris * 3)),
        componentType: 5123,
        count: tris * 3,
        type: 'SCALAR',
      }),
      json.accessors.length - 1);
  if (rotation) json.nodes[0].rotation = rotation;
  if (required.length) json.extensionsUsed = json.extensionsRequired = required;
  if (image) {
    json.images = [{ bufferView: add(image), mimeType: 'image/png' }];
  }
  if (clip) {
    const t = add(new Float32Array(clip.times)),
      v = add(new Float32Array(clip.times.length * 3));
    json.accessors.push(
      { bufferView: t, componentType: 5126, count: clip.times.length, type: 'SCALAR', min: [0], max: [1] },
      { bufferView: v, componentType: 5126, count: clip.times.length, type: 'VEC3' },
    );
    json.animations = [
      {
        name: clip.name,
        samplers: [{ input: json.accessors.length - 2, output: json.accessors.length - 1 }],
        channels: [{ sampler: 0, target: { node: 0, path: 'translation' } }],
      },
    ];
  }
  const bin = Buffer.concat(parts);
  json.buffers[0].byteLength = bin.length;
  return { json, buffers: [bin] };
}
function png(w, h) {
  const b = Buffer.alloc(33);
  b.set([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);
  b.writeUInt32BE(13, 8);
  b.write('IHDR', 12, 'ascii');
  b.writeUInt32BE(w, 16);
  b.writeUInt32BE(h, 20);
  return b;
}

export function armModel({ joined = true } = {}) {
  const pos = [0.15, 0, 0, 0.15, 0.05, 0, 0.15, 0, 0.05, 0.25, 0, 0, 0.25, 0.05, 0, 0.25, 0, 0.05, 0.2, 0.05, 0];
  const wt = [1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 0.5, 0.5, 0, 0],
    jn = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0];
  const idx = joined ? [0, 1, 2, 3, 4, 5, 0, 3, 6] : [0, 1, 2, 3, 4, 5],
    at = [0, 0.2, 0.5],
    ib = at.flatMap((x) => [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, -x, 0, 0, 1]);
  const parts = [],
    views = [];
  let off = 0;
  const add = (b) => {
    views.push({ buffer: 0, byteOffset: off, byteLength: b.length });
    parts.push(b);
    off += b.length;
    const pad = (4 - (off % 4)) % 4;
    if (pad) {
      parts.push(Buffer.alloc(pad));
      off += pad;
    }
    return views.length - 1;
  };
  const P = add(Buffer.from(new Float32Array(pos).buffer)),
    J = add(Buffer.from(new Uint8Array(jn))),
    Wv = add(Buffer.from(new Float32Array(wt).buffer)),
    I = add(Buffer.from(new Uint16Array(idx).buffer)),
    B = add(Buffer.from(new Float32Array(ib).buffer));
  const json = {
    asset: { version: '2.0' },
    scene: 0,
    scenes: [{ nodes: [0, 1] }],
    nodes: [
      { name: 'body', mesh: 0, skin: 0 },
      { name: 'spine', children: [2] },
      { name: 'arm_1.L', translation: [0.2, 0, 0], children: [3] },
      { name: 'arm_2.L', translation: [0.3, 0, 0] },
    ],
    meshes: [{ primitives: [{ attributes: { POSITION: 0, JOINTS_0: 1, WEIGHTS_0: 2 }, indices: 3 }] }],
    skins: [{ joints: [1, 2, 3], inverseBindMatrices: 4 }],
    accessors: [
      { bufferView: P, componentType: 5126, count: 7, type: 'VEC3', min: [0.15, 0, 0], max: [0.25, 0.05, 0.05] },
      { bufferView: J, componentType: 5121, count: 7, type: 'VEC4' },
      { bufferView: Wv, componentType: 5126, count: 7, type: 'VEC4' },
      { bufferView: I, componentType: 5123, count: idx.length, type: 'SCALAR' },
      { bufferView: B, componentType: 5126, count: 3, type: 'MAT4' },
    ],
    bufferViews: views,
    buffers: [{ byteLength: 0 }],
  };
  const bin = Buffer.concat(parts);
  json.buffers[0].byteLength = bin.length;
  return { json, buffers: [bin] };
}

export function earModel(limb = 'ear.L') {
  const at = [
      [0, 0, 0],
      [0, 1, 0],
      [0.4, 1.2, 0],
    ],
    ring = (n, c, r) =>
      Array.from({ length: n }, (_, i) => [
        c[0] + r * Math.sin(i * 2.4),
        c[1] + r * ((2 * i) / n - 1),
        c[2] + r * Math.cos(i * 2.4),
      ]);
  const pts = [...ring(60, at[1], 0.1).map((p) => [p, 1]), ...ring(120, at[2], 0.1).map((p) => [p, 2])],
    n = pts.length;
  const bufs = [
    new Float32Array(pts.flatMap((q) => q[0])),
    new Uint8Array(pts.flatMap((q) => [q[1], 0, 0, 0])),
    new Float32Array(pts.flatMap(() => [1, 0, 0, 0])),
    new Float32Array(at.flatMap((p) => [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, -p[0], -p[1], -p[2], 1])),
  ].map((a) => Buffer.from(a.buffer));
  let off = 0;
  const views = bufs.map((b) => {
    const v = { buffer: 0, byteOffset: off, byteLength: b.length };
    off += b.length;
    return v;
  });
  const json = {
    nodes: [
      { name: 'body', mesh: 0, skin: 0 },
      { name: 'spine', children: [2] },
      { name: 'head', children: [3] },
      { name: limb },
    ],
    meshes: [{ primitives: [{ attributes: { POSITION: 0, JOINTS_0: 1, WEIGHTS_0: 2 } }] }],
    skins: [{ joints: [1, 2, 3], inverseBindMatrices: 3 }],
    bufferViews: views,
    buffers: [{ byteLength: off }],
    accessors: [
      ['VEC3', 5126, n],
      ['VEC4', 5121, n],
      ['VEC4', 5126, n],
      ['MAT4', 5126, 3],
    ].map(([type, componentType, count], i) => ({ bufferView: i, type, componentType, count })),
  };
  return { json, buffers: [Buffer.concat(bufs)] };
}

export function selfTest() {
  const out = [];
  const t = (name, ok) => {
    if (!ok) out.push('self-test: ' + name);
  };
  const has = (r, id) => r.fails.some((f) => f.startsWith(id));
  t('a clean prop passes', checkModel(tinyModel(), { kind: 'prop' }).fails.length === 0);
  t('a prop off the floor fails S106', has(checkModel(tinyModel({ y0: 0.5 }), { kind: 'prop' }), 'S106'));
  t('a wrong height fails S106', has(checkModel(tinyModel(), { height: 1.8 }), 'S106'));
  t(
    'live fire above the body is not its height (S106)',
    (() => {
      const m = tinyModel();
      m.json.accessors.push({
        bufferView: 0,
        componentType: 5126,
        count: 3,
        type: 'VEC3',
        min: [0, 0, 0],
        max: [1, 2, 0],
      });
      m.json.meshes.push({ primitives: [{ attributes: { POSITION: 1 } }] });
      m.json.nodes.push({ name: 'fire_tuft', mesh: 1 });
      m.json.scenes[0].nodes.push(m.json.nodes.length - 1);
      return !has(checkModel(m, { height: 1 }), 'S106');
    })(),
  );
  t('Draco required fails S108', has(checkModel(tinyModel({ required: ['KHR_draco_mesh_compression'] })), 'S108'));
  t('WebP required passes', !has(checkModel(tinyModel({ required: ['EXT_texture_webp'] })), 'S108'));
  t(
    'weights not adding to 1 fail S103',
    has(checkModel(tinyModel({ weights: [0.5, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0] })), 'S103'),
  );
  t(
    'a point on no bone fails S103',
    has(checkModel(tinyModel({ weights: [0, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0] })), 'S103'),
  );
  t('good weights pass', !has(checkModel(tinyModel({ weights: [1, 0, 0, 0, 0.5, 0.5, 0, 0, 1, 0, 0, 0] })), 'S103'));
  t('an unrigged character fails S112', has(checkModel(tinyModel(), { kind: 'character' }), 'S112'));
  t('a long quaternion fails S105', has(checkModel(tinyModel({ rotation: [0, 0, 0, 2] })), 'S105'));
  t('a 4096 picture fails S111', has(checkModel(tinyModel({ image: png(4096, 4096) })), 'S111'));
  t('a 2048 picture passes', !has(checkModel(tinyModel({ image: png(2048, 1024) })), 'S111'));
  t('over the owner budget fails S113', has(checkModel(tinyModel({ tris: 9000 }), { tris: 8000 }), 'S113'));
  t(
    'a triangle soup fails S127',
    (() => {
      const m = tinyModel();
      m.json.accessors[0].count = 3000;
      return has(checkModel(m, { decode: false }), 'S127');
    })(),
  );
  t(
    'a shared mesh passes S127',
    (() => {
      const m = tinyModel({ tris: 1200 });
      return !has(checkModel(m, { decode: false }), 'S127');
    })(),
  );
  t(
    'over the starting budget warns S113',
    (() => {
      const r = checkModel(tinyModel({ tris: 9000 }), { kind: 'prop' });
      return !has(r, 'S113') && r.warns.some((w) => w.startsWith('S113'));
    })(),
  );
  t(
    'key times that go back fail S114',
    has(checkModel(tinyModel({ clip: { name: 'idle', times: [0, 0.5, 0.4] } })), 'S114'),
  );
  t(
    'a missing asked-for clip fails S115',
    has(checkModel(tinyModel({ clip: { name: 'idle', times: [0, 1] } }), { clips: ['idle', 'walk'] }), 'S115'),
  );
  t(
    'bad physics fails S116',
    (() => {
      const m = tinyModel();
      m.json.scenes[0].extras = { sotcPhysics: { version: 1, mass: -1 } };
      return has(checkModel(m), 'S116');
    })(),
  );
  t(
    'deep: an index past the vertices fails S130',
    (() => {
      const m = tinyModel({ tris: 2 });
      const b = m.buffers[0],
        bv = m.json.bufferViews[m.json.accessors[m.json.meshes[0].primitives[0].indices].bufferView];
      b.writeUInt16LE(9, bv.byteOffset);
      return has(checkModel(m, { deep: true }), 'S130');
    })(),
  );
  t(
    'deep: a material nothing uses warns S137',
    (() => {
      const m = tinyModel();
      m.json.materials = [{ name: 'spare' }];
      return checkModel(m, { deep: true }).warns.some((w) => w.startsWith('S137'));
    })(),
  );
  t(
    'deep: a clean prop has no deep fault but its flat colour',
    checkModel(tinyModel(), { kind: 'prop', deep: true }).fails.every((f) => f.startsWith('S140')),
  );
  t(
    'deep: a fire_ effect host is not a flat part (S140)',
    (() => {
      const m = tinyModel();
      m.json.nodes[0].name = 'prop_fire_0';
      return !has(checkModel(m, { kind: 'prop', deep: true }), 'S140');
    })(),
  );
  t('deep: an untextured part fails S140', has(checkModel(tinyModel(), { kind: 'prop', deep: true }), 'S140'));
  t(
    'deep: a part with vertex colours passes S140',
    (() => {
      const m = tinyModel();
      m.json.meshes[0].primitives[0].attributes.COLOR_0 = 0;
      return !has(checkModel(m, { kind: 'prop', deep: true }), 'S140');
    })(),
  );
  {
    const s139 = (nm, kind) => {
      const m = armModel();
      m.json.nodes[0].name = nm;
      m.json.meshes[0].name = nm;
      return checkModel(m, { deep: true, kind }).fails.some((f) => /S139 built limbs/.test(f));
    };
    t("S139: a character's floating armour piece still fails (L751)", s139('part_armour', 'character'));
    t("S139: a machine's armour plate is not read as an arm (L751)", !s139('part_armour', 'vehicle'));
    t("S139: a machine's floating part named arm still fails (L751)", s139('part_arm', 'vehicle'));
  }
  t(
    'a big ear on its own bone is not skin the head left behind (L1260)',
    (() => {
      const m = earModel(),
        fails = [],
        info = {};
      headCheck(
        m.json,
        m.buffers,
        (id, say) => fails.push(id + say),
        () => {},
        info,
      );
      return !fails.length && info.head.near === 60;
    })(),
  );
  const headOf = (limb) => {
    const m = earModel(limb),
      fails = [],
      info = {};
    headCheck(
      m.json,
      m.buffers,
      (id, say) => fails.push(id + say),
      () => {},
      info,
    );
    return { fails, near: info.head.near };
  };
  t(
    "an insect's feeler on its own bone is not head width (L1306)",
    (() => {
      const r = headOf('feeler_1.L');
      return !r.fails.length && r.near === 60;
    })(),
  );
  t(
    'a curled horn on its own bone is not head width (L1332)',
    (() => {
      const r = headOf('horn.L');
      return !r.fails.length && r.near === 60;
    })(),
  );
  t(
    'a limb of any other name on the head is still head width (L1306)',
    headOf('crest.L').fails.some((f) => f.includes('flat front panel')),
  );
  t('S141: a sunk eye over the roof of a mouth passes (L1356)', eyeOnFace(-0.3, true) <= EYE_OUT);
  t('S141: an eye set on the skin still fails', eyeOnFace(0, false) > EYE_OUT);
  t('S141: an eye set on the skin over the roof of a mouth still fails', eyeOnFace(0, true) > EYE_OUT);
  t(
    'deep: a head with no built eyes fails S141',
    (() => {
      const m = armModel();
      m.json.nodes[3].name = 'head';
      return has(checkModel(m, { deep: true }), 'S141');
    })(),
  );
  t(
    'deep: "eyes": "none" passes S141',
    (() => {
      const m = armModel();
      m.json.nodes[3].name = 'head';
      return !has(checkModel(m, { deep: true, eyes: 'none' }), 'S141');
    })(),
  );
  t(
    'deep: a still puddle fails S143',
    (() => {
      const m = tinyModel();
      m.json.nodes[0].name = 'prop_puddle_0';
      return has(checkModel(m, { kind: 'prop', deep: true }), 'S143');
    })(),
  );
  t(
    'deep: a fluid-slime strand passes S143',
    (() => {
      const m = tinyModel();
      m.json.nodes[0].name = 'fluid-slime_0';
      return !has(checkModel(m, { kind: 'prop', deep: true }), 'S143');
    })(),
  );
  t(
    'a firefly is no fire (L1081)',
    (() => {
      const m = tinyModel();
      m.json.nodes[0].name = 'punt-firefly';
      return !has(checkModel(m, { kind: 'prop', deep: true }), 'S142');
    })(),
  );
  t(
    'deep: a solid flame fails S142',
    (() => {
      const m = tinyModel();
      m.json.nodes[0].name = 'prop_flame_0';
      return has(checkModel(m, { kind: 'prop', deep: true }), 'S142');
    })(),
  );
  t(
    'S151: a rotation under unit length warns',
    (() => {
      const m = tinyModel();
      m.json.nodes[0].rotation = [0, 0, 0, 0.99999];
      const r = checkModel(m, { kind: 'prop' });
      return (r.warns || []).some((w) => w.startsWith('S151'));
    })(),
  );
  t(
    'S151: a unit rotation is quiet',
    (() => {
      const m = tinyModel();
      m.json.nodes[0].rotation = [0, 0, 0, 1];
      const r = checkModel(m, { kind: 'prop' });
      return !(r.warns || []).some((w) => w.startsWith('S151'));
    })(),
  );
  t(
    'S152: a metal part baked matte fails',
    (() => {
      const m = tinyModel();
      m.json.materials = [
        { name: 'baked_prop_yoke', extras: { metal: 1 }, pbrMetallicRoughness: { metallicFactor: 0 } },
      ];
      const r = checkModel(m, { kind: 'prop' });
      return r.fails.some((f) => f.startsWith('S152'));
    })(),
  );
  t(
    'S152: a metal part at metalness 0.9 passes',
    (() => {
      const m = tinyModel();
      m.json.materials = [
        { name: 'baked_prop_yoke', extras: { metal: 1 }, pbrMetallicRoughness: { metallicFactor: 0.9 } },
      ];
      const r = checkModel(m, { kind: 'prop' });
      return !r.fails.some((f) => f.startsWith('S152'));
    })(),
  );
  t(
    'a seat origin is left out of the floor',
    !has(checkModel(tinyModel({ y0: -0.5 }), { kind: 'prop', origin: 'seat' }), 'S106'),
  );
  t(
    'a declared sink is allowed',
    !has(checkModel(tinyModel({ y0: -0.04 }), { kind: 'prop', floorSink: 0.05 }), 'S106'),
  );
  t('a declared sink is capped', has(checkModel(tinyModel({ y0: -0.5 }), { kind: 'prop', floorSink: 5 }), 'S106'));
  t(
    'a prop hidden by scale is left out of the floor',
    (() => {
      const m = tinyModel({ y0: -0.5, clip: { name: 'drink', times: [0, 1] } });
      m.json.animations[0].channels[0].target.path = 'scale';
      return !has(checkModel(m, { kind: 'prop' }), 'S106');
    })(),
  );
  t('deep: an arm joined to the body passes S139', !has(checkModel(armModel(), { deep: true }), 'S139'));
  t(
    'deep: an arm laid on the body as a separate piece fails S139',
    has(checkModel(armModel({ joined: false }), { deep: true }), 'S139'),
  );
  t(
    "deep: a robot's separate arm is reported, not failed",
    !has(checkModel(armModel({ joined: false }), { deep: true, robot: true }), 'S139'),
  );
  t('PNG size read', JSON.stringify(pictureSize(png(64, 32))) === '{"w":64,"h":32}');
  return out;
}
