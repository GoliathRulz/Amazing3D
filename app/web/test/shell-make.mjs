// app/web/test/shell-make.mjs - Make it all, run as the page runs it: app/shell/shell.js with a stand-in page and
// stand-in desktop commands, so no browser, graphics card or model tools are needed. It proves that a shape, painting
// or rig that cannot be read back stops the run, with nothing older or unfinished added to the library.
// Flow: open() starts shell.js on a fresh stand-in page built from the ids in index.html; each test fills the form,
// presses Make it all, presses Keep or Leave where asked, and reads what reached the library.
// Works with: app/shell/shell.js, app/shell/index.html (the ids and what starts hidden), web.test.mjs (imports this).
import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

// The page and the script under test.
const SHELL = new URL('../../shell/', import.meta.url);
const PAGE = fs.readFileSync(new URL('index.html', SHELL), 'utf8');
const SCRIPT = fs.readFileSync(new URL('shell.js', SHELL), 'utf8');
// Each step: the file it reads back, its Keep and Leave buttons, and the box its result shows in.
const STEPS = {
  shape: { file: 'shape.glb', keep: 'sh-keep', drop: 'sh-drop', box: 'sh-made' },
  paint: { file: 'painted.glb', keep: 'm-paint-keep', drop: 'm-paint-drop', box: 'm-painted' },
  rig: { file: 'rigged.glb', keep: 'm-keep', drop: 'm-drop', box: 'm-rigged' },
};
// How long a run may take before the test gives up, in milliseconds.
const LONGEST = 10000;

const bytesOf = (text) => new TextEncoder().encode(text);
const textOf = (bytes) => new TextDecoder().decode(bytes);
const file = (name) => ({ name, size: 1, arrayBuffer: async () => bytesOf(name).buffer });

// One element of the stand-in page: only what shell.js touches.
class Element extends EventTarget {
  constructor(id = '', hidden = false) {
    super();
    Object.assign(this, { id, hidden, disabled: false, checked: false, value: '', textContent: '', files: [] });
    Object.assign(this, { options: [], dataset: {}, className: '', classList: { add() {}, remove() {}, toggle() {} } });
    this.contentWindow = { postMessage() {}, addEventListener() {}, location: { reload() {} } };
  }
  append(...more) {
    this.options.push(...more);
  }
  replaceChildren() {
    this.options = [];
  }
  querySelectorAll() {
    return this.held || [];
  }
  closest() {
    return this;
  }
  showModal() {
    this.open = true;
  }
  reset() {}
  // Presses the element as a browser does: its onclick first, then its listeners. A disabled one does nothing.
  press() {
    if (this.disabled) return;
    if (this.onclick) this.onclick();
    this.dispatchEvent(new Event('click'));
  }
}

// Starts shell.js on a fresh page. Returns the page's elements by id, and the desktop: its switches (which file cannot
// be read, whether painting works) and what was added to the library.
async function open() {
  const ids = {};
  for (const m of PAGE.matchAll(/<[a-z]+[^>]*\sid="([^"]+)"[^>]*>/g))
    ids[m[1]] = new Element(m[1], /\shidden/.test(m[0]));
  ids['m-form'].held = Object.values(ids).filter((e) =>
    /^(sh|m)-(all|keep|drop|make|stop|look|paint|rig|tiers)/.test(e.id),
  );
  const desk = { unreadable: null, paints: true, shapes: 0, sent: {}, added: [] };
  let given = '';
  // Reads back one file a step made: its pictures always, its model unless the test says it cannot be read.
  const read = (name, model) => {
    if (!name.endsWith('.glb')) return bytesOf('picture');
    if (name === desk.unreadable) throw name + ' could not be read';
    return bytesOf(model);
  };
  const commands = {
    app_state: () => ({ version: '1', rules: '1', updates: { items: [] }, models: { items: [], categories: [] } }),
    tools_status: () => ({ supported: true, ready: true }),
    shape_status: () => ({ supported: true, ready: true, cardFits: true }),
    shape_make: () => ({ made: true, said: 'Made.', sideRight: false, number: ++desk.shapes }),
    shape_file: ({ name }) => read(name, 'shape ' + desk.shapes),
    model_paint: (bytes) => {
      given = textOf(bytes);
      return { painted: desk.paints, said: desk.paints ? 'Painted.' : 'No paint.' };
    },
    paint_file: ({ name }) => read(name, given + ', painted'),
    model_rig: (bytes) => {
      given = textOf(bytes);
      return { rigged: true, said: 'Rigged.' };
    },
    rig_file: ({ name }) => read(name, given + ', rigged'),
    models_upload: (bytes, { headers }) => (desk.sent[headers['a3d-slot']] = textOf(bytes)),
    models_add: ({ name }) => {
      desk.added.push({ name, ...desk.sent });
      return { added: { id: 'one', name } };
    },
    checks_get: () => ({}),
  };
  const invoke = async (name, ...args) => (commands[name] ? commands[name](...args) : null);
  // Gives each version back as the model it was handed.
  class Worker {
    postMessage({ bytes }) {
      for (const version of ['pc', 'phone'])
        this.onmessage({ data: { version, made: { bytes, before: 1, after: 1, face: 'same' } } });
      this.onmessage({ data: { done: true } });
    }
    terminate() {}
  }
  class FileReader {
    readAsDataURL() {
      this.onload();
    }
  }
  const document = Object.assign(new EventTarget(), {
    getElementById: (id) => (ids[id] ??= new Element(id)),
    createElement: () => new Element(),
    querySelectorAll: () => [],
  });
  const window = Object.assign(new EventTarget(), {
    __TAURI__: { core: { invoke } },
    A3DResults: { mount: () => () => {} },
  });
  const page = { window, document, Worker, FileReader, Blob, Event, Uint8Array, setTimeout, clearTimeout };
  const location = { origin: 'http://localhost' };
  const localStorage = { getItem: () => null, setItem() {} };
  // the page's own repeating looks must not keep the tests from ending
  const repeat = (...given) => setInterval(...given).unref();
  vm.runInNewContext(SCRIPT, { ...page, setInterval: repeat, clearInterval, location, localStorage });
  await new Promise((r) => setTimeout(r, 20));
  ids['b-models'].press();
  await new Promise((r) => setTimeout(r, 20));
  ids['m-shape'].value = 'figure';
  ids['sh-height'].value = '1.75';
  return { ids, desk };
}

// Presses Make it all for a model of this name and waits for it to end. With look, each result is kept when it shows,
// but for the step named in leave. Returns the last line the page says.
async function makeAll({ ids }, name, { look = false, leave = '' } = {}) {
  ids['m-name'].value = name;
  for (const v of ['front', 'side', 'back']) ids['sh-' + v].files = [file(v + '.png')];
  ids['sh-look'].checked = look;
  ids['sh-all'].press();
  // the steps still to be answered, in order: a result left showing by an earlier run is not this one's
  const ahead = look ? Object.keys(STEPS) : [];
  for (const end = Date.now() + LONGEST; ids['sh-all'].disabled;) {
    assert.ok(Date.now() < end, 'Make it all did not end: ' + ids['sh-said'].textContent);
    await new Promise((r) => setTimeout(r, 5));
    if (!ahead.length) continue;
    const s = STEPS[ahead[0]];
    const button = ids[ahead[0] === leave ? s.drop : s.keep];
    if (ids[s.box].hidden || button.disabled) continue;
    ahead.shift();
    button.press();
  }
  return ids['sh-said'].textContent;
}

// Opens the page with an earlier model left in the form: its painting failed, so it stayed the Original.
async function openWithOlder() {
  const page = await open();
  page.desk.paints = false;
  assert.match(await makeAll(page, 'Older'), /Stopped at Paint it: No paint/);
  page.desk.paints = true;
  return page;
}

for (const look of [false, true]) {
  const how = look ? 'looking after each step' : 'in one go';
  test('Make it all adds the model it made, ' + how, async () => {
    const page = await openWithOlder();
    assert.match(await makeAll(page, 'New', { look }), /^Done: shape, painted, rigged, PC and Phone made, added/);
    const whole = 'shape 2, painted, rigged';
    assert.deepEqual(page.desk.added, [{ name: 'New', original: whole, pc: whole, phone: whole }]);
  });
  for (const [step, { file: unreadable }] of Object.entries(STEPS))
    test('Make it all stops when the ' + step + ' cannot be read back, ' + how, async () => {
      const page = await openWithOlder();
      page.desk.unreadable = unreadable;
      const said = await makeAll(page, 'New', { look });
      assert.ok(said.endsWith(unreadable + ' could not be read'), said);
      assert.match(
        said,
        { shape: /^Stopped at the shape/, paint: /Stopped at Paint it/, rig: /Stopped at Rig it/ }[step],
      );
      assert.deepEqual(page.desk.added, [], 'nothing is added');
      // the same art made again once the file can be read is added whole
      page.desk.unreadable = null;
      await makeAll(page, 'Again', { look });
      assert.equal(page.desk.added[0].original, 'shape 3, painted, rigged');
    });
}

test('Leaving the shape or the painting stops Make it all; leaving the rig goes on unrigged', async () => {
  for (const leave of ['shape', 'paint']) {
    const page = await openWithOlder();
    assert.match(await makeAll(page, 'New', { look: true, leave }), /: left\.$/);
    assert.deepEqual(page.desk.added, []);
  }
  const page = await openWithOlder();
  assert.match(await makeAll(page, 'New', { look: true, leave: 'rig' }), /Not rigged: the rig was left/);
  assert.equal(page.desk.added[0].original, 'shape 2, painted');
});

test('A result that could not be kept can be kept by hand afterwards', async () => {
  const page = await openWithOlder();
  page.desk.unreadable = 'painted.glb';
  await makeAll(page, 'New');
  page.desk.unreadable = null;
  page.ids['m-paint-keep'].press();
  await new Promise((r) => setTimeout(r, 20));
  assert.match(page.ids['m-made'].textContent, /painted model is now the Original/);
});

test("A run that adds nothing leaves no older model's checks on show", async () => {
  const page = await openWithOlder();
  page.ids['mc-list'].options = ["an older model's check"];
  page.ids['mc-when'].textContent = 'Last checked yesterday.';
  page.desk.unreadable = 'shape.glb';
  await makeAll(page, 'New');
  assert.deepEqual(page.ids['mc-list'].options, []);
  assert.match(page.ids['mc-when'].textContent, /no checks to show/);
});
