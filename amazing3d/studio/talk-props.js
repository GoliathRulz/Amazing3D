// harness/amazing3d/studio/talk-props.js - GENERATED: a plain chair, stool, table and box to preview the poses with.
// Never edit by hand: a new kit release brings a new copy (harness/amazing3d/STUDIO-GUIDE.md).
// talk-props.js - Plain furniture to preview a talking person's poses with: a chair, a stool, a table and a box.
// Flow: a viewer asks furnish for what a pose needs, adds it beside the person, and takes it away with the pose.
// Works with: rig/talk-moves.js (says where the seat is), rig/talk-poses.js (the poses), three.js (passed in).

const WOOD = 0x8a6a4c; // the seat and table tops
const STEEL = 0x3c4048; // the legs under them

// One plain part: a shape in a colour at a place.
function part(THREE, group, shape, colour, at) {
  const m = new THREE.Mesh(shape, new THREE.MeshStandardMaterial({ color: colour, roughness: 0.7, metalness: 0.1 }));
  m.position.set(...at);
  m.castShadow = m.receiveShadow = true;
  group.add(m);
  return m;
}

// A top of a width and depth on four legs, its upper side at a height.
function topOnLegs(THREE, { wide, deep, height, thick }) {
  const g = new THREE.Group();
  part(THREE, g, new THREE.BoxGeometry(wide, thick, deep), WOOD, [0, height - thick / 2, 0]);
  const leg = new THREE.CylinderGeometry(0.014, 0.011, height - thick, 10);
  for (const x of [-1, 1])
    for (const z of [-1, 1])
      part(THREE, g, leg, STEEL, [x * (wide / 2 - 0.03), (height - thick) / 2, z * (deep / 2 - 0.03)]);
  return g;
}

// A chair, its seat's top at a height and its back behind.
export function chair(THREE, height) {
  const g = topOnLegs(THREE, { wide: 0.46, deep: 0.44, height, thick: 0.04 });
  part(THREE, g, new THREE.BoxGeometry(0.42, 0.26, 0.025), WOOD, [0, height + 0.34, -0.24]);
  for (const x of [-0.17, 0.17])
    part(THREE, g, new THREE.BoxGeometry(0.022, 0.5, 0.022), STEEL, [x, height + 0.2, -0.215]);
  g.name = 'prop_chair';
  return g;
}

// A small box with its middle at the place it is put.
export function box(THREE, size = 0.1) {
  const g = new THREE.Group();
  part(THREE, g, new THREE.BoxGeometry(size * 0.75, size * 1.5, size * 0.75), 0x2f7f86, [0, 0, 0]);
  part(THREE, g, new THREE.BoxGeometry(size * 0.76, size * 0.3, size * 0.76), 0xe9e2d0, [0, size * 0.25, 0]);
  g.name = 'prop_box';
  return g;
}

// What a pose needs to stand in a room: a chair to sit on, a stool to perch on, a table to lean on, or nothing.
export function furnish(THREE, pose, seat) {
  let g = null;
  if (pose.startsWith('sit')) {
    g = chair(THREE, seat.height);
    g.position.z = seat.z + 0.02;
  }
  if (pose === 'perch') {
    g = topOnLegs(THREE, { wide: 0.34, deep: 0.3, height: seat.height, thick: 0.04 });
    g.position.z = seat.z - 0.04;
  }
  if (pose === 'leanTable') {
    g = topOnLegs(THREE, { wide: 1.2, deep: 0.55, height: seat.table, thick: 0.035 });
    g.position.z = seat.tableZ + 0.1;
  }
  return g;
}
