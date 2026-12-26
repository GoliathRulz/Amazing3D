// harness/amazing3d/damage-world.mjs - GENERATED: machine damage, the physics.
// Never edit by hand: a new kit release brings a new copy (harness/amazing3d/STUDIO-GUIDE.md).
// MACHINE DAMAGE, THE PHYSICS: a machine from its damage file as real bodies and joints, so a
// part that breaks off falls, rolls, bounces and settles by a proper physics engine.
//
// Why: a wheel that comes off has to roll away and lie down, not slide along a drawn path. The engine is Rapier
// (Apache 2.0, pinned in engine/), handed in by whoever calls: this file loads nothing.
//
// What is in it:
//   buildMachine(RAPIER, spec)   the machine standing on flat ground: { world, step(), breakOff(id, dir), pose(id),
//                                hull(), resting(), free() }
//   bakeFall(RAPIER, spec, id, dir)   one part's fall as whole numbers a game plays back without the engine
//   STEP                         the engine's time step
//
// Edges: pure but for the world it makes in the engine, which free() gives back. Rapier is WebAssembly, which the live
// site's page rules refuse and keep refusing, so games never run this: they play the falls it baked (studio/damage.js
// fallAt). It runs on the build machine.
// Flow: buildMachine() makes the body and its parts and joins them (a wheel on its axle, a turret on its ring, the rest
// held fast); breakOff() takes a joint away and kicks the part; step() moves time on.
// Works with: studio/damage.js, damage-bake.mjs,
// the maker's own check
// The engine's step in seconds: 120 a second keeps a spinning wheel from sinking into the ground.
export const STEP = 1 / 120;
// Frames a second kept in a baked fall; the player blends between them.
const BAKE_HZ = 20;
// The longest fall kept, in seconds.
const BAKE_MOST = 6;
// The kick a part comes off with, metres a second away from the blow and up; a wheel leaves faster, rolling.
const KICK_OUT = 2.4, KICK_UP = 1.9, WHEEL_OUT = 2.2, WHEEL_ASIDE = 1.6, WHEEL_TURN = 6, WHEEL_LEAN = 1.5;
// How hard the brake holds the wheels that are still on: free wheels let the blow roll the whole wagon away.
const BRAKE = 60;
// The engine's passes over the joints each step: at its own 4 the body sagged 18 mm on its axles.
const SOLVER_PASSES = 24;
// The share of the body's weight that slides to a corner that lost its wheel (restPose() leans the same way): an evenly
// loaded wagon would else stand balanced on its other three.
const LOAD_SLIDES = 0.4;
// Kinds that turn on their pivot while they are on; every other kind is held fast.
const TURNS = new Set(['wheel', 'gear', 'turret', 'door']);
// How bouncy and how grippy wood and iron on grass are (0 to 1; picked by eye against a wagon's wheels).
const BOUNCE = 0.22, GRIP = 0.75;
// How much harder each new try knocks a part that did not clear the machine.
const HARDER = [1, 1.2, 1.4, 1.6, 1.8, 2, 2.3];
// How round a wheel's tread is, in metres.
const TREAD_ROUND = 0.06;

/** A list of three as the engine's { x, y, z }. */
const vec = (v) => ({ x: v[0], y: v[1], z: v[2] });
/** The turn that lays the engine's upright cylinder along an axis. */
function alongAxis(axis) {
  const len = Math.hypot(...axis), [x, y, z] = axis.map((v) => v / len);
  if (y < -0.9999) return { x: 1, y: 0, z: 0, w: 0 };
  const q = [z, 0, -x, 1 + y], l = Math.hypot(...q);
  return { x: q[0] / l, y: q[1] / l, z: q[2] / l, w: q[3] / l };
}

/** A part's collider in its own frame, from its `shape` or, for a wheel or gear, its size. */
function shapeOf(RAPIER, p) {
  const s = p.shape || { type: 'cylinder', r: p.r, half: p.half || 0.06, axis: p.axis };
  // a wheel's tread is rounded: on a flat one it rolled upright for ever and never fell over
  const round = p.kind === 'wheel' ? Math.min(TREAD_ROUND, s.half * 0.9) : 0;
  const desc = s.type === 'box' ? RAPIER.ColliderDesc.cuboid(...s.h)
    : (round ? RAPIER.ColliderDesc.roundCylinder(s.half - round, s.r - round, round) : RAPIER.ColliderDesc.cylinder(s.half, s.r)).setRotation(alongAxis(s.axis || p.axis));
  if (s.at) desc.setTranslation(...s.at);
  return desc.setMass(p.mass).setRestitution(BOUNCE).setFriction(GRIP);
}

/**
 * The machine on flat ground at 0, every part on. `pose(id)` gives { p, q } of a part's pivot in the machine's own
 * metres; `breakOff(id, dir)` takes it off with a kick along `dir` ([x, z], away from the blow).
 */
export function buildMachine(RAPIER, spec) {
  const world = new RAPIER.World({ x: 0, y: -9.81, z: 0 });
  world.timestep = STEP;
  world.numSolverIterations = SOLVER_PASSES;
  const floor = world.createRigidBody(RAPIER.RigidBodyDesc.fixed());
  world.createCollider(RAPIER.ColliderDesc.cuboid(60, 0.5, 60).setTranslation(0, -0.5, 0).setFriction(GRIP).setRestitution(BOUNCE), floor);
  const body = spec.parts.find((p) => p.kind === 'body');
  const hull = world.createRigidBody(RAPIER.RigidBodyDesc.dynamic());
  // the body's weight is shared over its boxes by their size, so its centre of weight sits where the wood is
  const size = (b) => b.h[0] * b.h[1] * b.h[2], all = spec.hull.boxes.reduce((n, b) => n + size(b), 0);
  for (const b of spec.hull.boxes) world.createCollider(RAPIER.ColliderDesc.cuboid(...b.h).setTranslation(...b.c).setMass(body.mass * size(b) / all).setFriction(GRIP).setRestitution(BOUNCE), hull);
  const parts = new Map();
  for (const p of spec.parts) {
    if (p === body) continue;
    // a rolling part loses its spin to the grass: without this it would roll for ever on flat ground, a barrel most
    const rb = world.createRigidBody(RAPIER.RigidBodyDesc.dynamic().setTranslation(...p.pivot).setAngularDamping(p.kind === 'load' ? 5 : 0.9).setLinearDamping(0.25).setCcdEnabled(true));
    world.createCollider(shapeOf(RAPIER, p), rb);
    const none = { x: 0, y: 0, z: 0 }, still = { x: 0, y: 0, z: 0, w: 1 };
    const data = TURNS.has(p.kind) ? RAPIER.JointData.revolute(vec(p.pivot), none, vec(p.axis || [0, 1, 0])) : RAPIER.JointData.fixed(vec(p.pivot), still, none, still);
    const joint = world.createImpulseJoint(data, hull, rb, true);
    if (p.kind === 'wheel') joint.configureMotorVelocity(0, BRAKE);
    joint.setContactsEnabled(false);   // a part sits inside its own socket: only once it is off can it hit the body
    parts.set(p.id, { p, rb, joint });
  }
  /** A body's place and turn as plain lists. */
  const read = (rb) => { const t = rb.translation(), r = rb.rotation(); return { p: [t.x, t.y, t.z], q: [r.x, r.y, r.z, r.w] }; };
  return {
    world,
    step(n = 1) { for (let i = 0; i < n; i += 1) world.step(); },
    breakOff(id, dir, power = 1) {
      const e = parts.get(id);
      if (!e || !e.joint) return false;
      world.removeImpulseJoint(e.joint, true); e.joint = null;
      const m = e.p.mass, len = Math.hypot(...dir) || 1, [x, z] = dir.map((v) => v / len), at = e.rb.translation();
      if (e.p.kind === 'wheel') {
        // a wheel leaves rolling: its spin matches the speed it goes along its own track
        e.rb.applyImpulse({ x: x * WHEEL_ASIDE * m, y: KICK_UP * 0.3 * m, z: z * WHEEL_OUT * m }, true);
        e.rb.setAngvel({ x: z * WHEEL_OUT / e.p.r, y: x * z * WHEEL_TURN, z: -Math.sign(x) * WHEEL_LEAN }, true);   // it veers and leans away from the body
        world.createCollider(RAPIER.ColliderDesc.ball(0.02).setTranslation(e.p.foot[0] * 0.75, e.p.foot[1], e.p.foot[2] * 0.75).setMass(body.mass * LOAD_SLIDES).setSensor(true), hull);
      } else {
        // the kick lands above the middle, so a part starts to tip as it leaves
        e.rb.applyImpulseAtPoint({ x: x * KICK_OUT * power * m, y: KICK_UP * power * m, z: z * KICK_OUT * power * m }, { x: at.x, y: at.y + 0.05, z: at.z }, true);
      }
      return true;
    },
    pose(id) { return read(parts.get(id).rb); },
    hull() { return read(hull); },
    resting() { return hull.isSleeping() && [...parts.values()].every((e) => e.rb.isSleeping()); },
    free() { world.free(); },
  };
}

/** Half a part's thinnest side: how high its middle is when it lies flat. */
function flatHeight(p) {
  const s = p.shape || { r: p.r, half: p.half || 0.06 }, off = s.at ? Math.max(...s.at.map(Math.abs)) : 0;
  return (s.h ? Math.min(...s.h) : p.kind === 'load' ? s.r : Math.min(s.r, s.half)) + off;
}

/**
 * One part's fall, kicked along `dir` ([x, z]), as { hz, k }: seven whole numbers a frame (studio/damage.js fallAt). A
 * part that ends up lying on the machine or leaning on it is knocked harder until it lies on the ground: the machine
 * drives off, and what leaned on it would hang in the air.
 */
export function bakeFall(RAPIER, spec, id, dir) {
  const p = spec.parts.find((x) => x.id === id);
  let fall = null;
  for (const power of HARDER) {
    fall = oneFall(RAPIER, spec, id, dir, power);
    if (fall.k[fall.k.length - 6] / 1000 <= flatHeight(p) + 0.06) return fall;
  }
  throw new Error('part ' + id + ' never comes to lie on the ground, however hard it is knocked');
}

/** One fall at one strength of blow. */
function oneFall(RAPIER, spec, id, dir, power) {
  const m = buildMachine(RAPIER, spec);
  try {
    m.step(60);   // half a second for the springs in the joints to settle before the blow
    m.breakOff(id, dir, power);
    const every = Math.round(1 / STEP / BAKE_HZ), k = [];
    let still = 0;
    for (let f = 0; f <= BAKE_MOST * BAKE_HZ && still < 6; f += 1) {
      const { p, q } = m.pose(id), row = p.map((v) => Math.round(v * 1000)).concat(q.map((v) => Math.round(v * 10000)));
      still = f && row.every((v, i) => Math.abs(v - k[k.length - 7 + i]) <= (i < 3 ? 1 : 12)) ? still + 1 : 0;
      k.push(...row);
      m.step(every);
    }
    return { hz: BAKE_HZ, k: k.map((v) => v + 0) };
  } finally { m.free(); }
}
