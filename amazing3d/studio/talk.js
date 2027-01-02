// harness/amazing3d/studio/talk.js - GENERATED: the talking moves in the Moves panel.
// Never edit by hand: a new kit release brings a new copy (harness/amazing3d/STUDIO-GUIDE.md).
/*
 * studio/talk.js - THE TALKING MOVES in the Moves panel: a person moving the way people do while
 * they talk, in one of the kit's personalities, poses, actions or jobs, to made-up speech with no sound.
 *
 * It is an option: a model is not changed by it, and a game or page that wants it calls the same module with the same
 * name (talkLine gives the line to paste). Pure: no network, no storage, no markup.
 * Flow: studio/amazing3d.js lists talkMoves() for a body that can talk, startTalk() begins one, its tick() runs each
 * frame and stop() stands the body as it was.
 * Works with: studio/amazing3d.js (the Moves panel), talk-moves.js, talk-people.js, talk-poses.js and talk-props.js
 * (the Rig Kit's own talk files).
 */
import { talkOn } from './talk-moves.js';
import { PERSONALITIES } from './talk-people.js';
import { ACTIONS, POSES, SCENES } from './talk-poses.js';
import { box, furnish } from './talk-props.js';

/** The bones a body needs before the talking moves are offered: two hands with fingers, two feet and a head. */
const NEEDS = ['head', 'handl', 'handr', 'finger11l', 'finger11r', 'footl', 'footr'];

/** True when a model has a person's hands, feet and head; a wing or a hoof has no fingers, so it is not offered. */
export function canTalk(model) {
  const have = new Set();
  model.traverse((o) => { if (o.isBone) have.add(o.name.toLowerCase().replaceAll(/[._]/g, '')); });
  return NEEDS.every((n) => have.has(n));
}

/** What each kind of talking move lists: the start of its id, the start of its label, and its table in the kit. */
const KINDS = [
  ['talk:', 'Talk: ', PERSONALITIES],
  ['talk:idea:', 'Idea: ', SCENES],
  ['talk:pose:', 'Pose: ', POSES],
  ['talk:act:', 'Do: ', ACTIONS],
];

/** Seconds between two goes of an action, so its end is seen. */
const AGAIN = 1.2;

/** Where the preview box stands for a person to pick up, in the person's own space at 1.7 m tall. */
const BOX_AT = [-0.1, 0.075, 0.38];

/** The moves to list, each as its id and its label: the personalities, the ideas, the poses and the actions. */
export function talkMoves() {
  return KINDS.flatMap(([id, label, table]) => Object.entries(table).map(([k, row]) => [id + k, label + row.name]));
}

/** An id's kind and name: 'talk:pose:sit' is ['pose', 'sit'] and 'talk:coach' is ['who', 'coach']. */
function readId(id) {
  const parts = id.split(':');
  return parts.length > 2 ? [parts[1], parts[2]] : ['who', parts[1]];
}

/** What one talking move does, and the line that gives a model it in a page of your own. */
export function talkLine(id) {
  const [kind, name] = readId(id);
  const page = ' In a page: ';
  if (kind === 'who') return PERSONALITIES[name].about + page + "talkOn(THREE, model, { personality: '" + name + "' }).";
  if (kind === 'idea') return 'A pose and gestures for the job.' + page + "talk.scene('" + name + "').";
  if (kind === 'pose') return 'They go into it, and talk there.' + page + "talk.pose('" + name + "').";
  return 'Played again and again.' + page + "talk.act('" + name + "').";
}

/** How loud the made-up speech is at a time, 0 to 1: syllables, a stress about every second, a breath every few. */
export function loudness(t) {
  if (t % 4.2 > 3.5) return 0;
  const syllables = Math.max(0, Math.sin(t * 9)) * 0.5 + Math.max(0, Math.sin(t * 23)) * 0.25;
  return Math.min(1, syllables + (t % 0.9 < 0.15 ? 0.45 : 0));
}

/** Starts one talking move on a model: { tick(dt), stop() }, or null when its bones are not a person's. */
export function startTalk(THREE, model, id, reduced) {
  const [kind, name] = readId(id);
  const talk = talkOn(THREE, model, { personality: kind === 'who' ? name : 'professional', reduced });
  if (!talk) return null;
  const props = new THREE.Group(); // the chair, table or box it needs, beside the model and never part of it
  (model.parent || model).add(props);
  model.updateMatrix();
  model.matrix.decompose(props.position, props.quaternion, props.scale);
  if (kind === 'idea') talk.scene(name);
  if (kind === 'pose') talk.pose(name);
  const seat = furnish(THREE, talk.posture, talk.seat);
  if (seat) props.add(seat);
  const size = talk.seat.table / 0.78; // this person against one 1.7 m tall
  const thing = kind === 'act' || name === 'product' ? box(THREE, 0.1 * size) : null;
  const place = new THREE.Vector3(...BOX_AT).multiplyScalar(size);
  if (thing && (name === 'product' || ACTIONS[name]?.held)) talk.carry(thing);
  const next = kind === 'act' ? goes(talk, name, { thing, place, props }) : null;
  let t = 0;
  let wait = 0.6;
  return {
    tick(dt) {
      t += dt;
      if (next && !talk.busy && (wait -= dt) <= 0) {
        next();
        wait = AGAIN;
      }
      talk.update(dt, { speaking: !next && t % 4.2 <= 3.5, level: next ? 0 : loudness(t) });
    },
    stop() {
      talk.stop();
      thing?.removeFromParent();
      props.removeFromParent();
    },
  };
}

/** One go of an action each time it is called. A box is picked up and put down by turns. */
function goes(talk, name, { thing, place, props }) {
  if (name !== 'pickUp' && name !== 'putDown') return () => talk.act(name);
  let held = name === 'putDown';
  if (!held) {
    thing.position.copy(place);
    props.add(thing);
  }
  return () => {
    props.updateWorldMatrix(true, true);
    talk.act(held ? 'putDown' : 'pickUp', held ? { at: place } : { thing });
    held = !held;
  };
}
