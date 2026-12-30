// app/shell/person.js - Make a person in the Models window (desktop app): set up the person tools, send a face
// picture and a side picture (and, if given, three-quarter views and the other side) with who the person is and the
// fit level, follow the long run, and put the three versions made in the Original, PC and Phone boxes. The web
// edition does not have it.
// Flow: the section shows when the model tools are ready (as Rig it does) and asks person_status; Set up runs
// person_setup; Make the person sends both pictures (person_art) and runs person_make while person_progress is asked
// every few seconds; a person made is shown beside the art, and Use the person fills the three boxes.
// Works with: app/desktop/src-tauri/src/person.rs (the person_* commands), shell.js (the Models window and its boxes),
// ground.js (clears a flat background), index.html. Everything shown is set as text, never as markup.
(function () {
  'use strict';
  const tauri = window.__TAURI__ && window.__TAURI__.core;
  if (!tauri) return;
  const $ = (id) => document.getElementById(id);
  // The two pictures a person is made from, by their box on the page.
  const VIEWS = ['face', 'side'];
  // The pictures a person may add, each with the name its notes use: the face turned a little either way, and the
  // head from its other side.
  const MORE_VIEWS = { 'quarter-left': 'first turned', 'quarter-right': 'second turned', 'side-other': 'other side' };
  // The largest picture taken, in bytes.
  const MOST_ART = 30 * 1024 * 1024;
  // How often a running job is asked how far it is, in milliseconds.
  const ASK_EVERY = 3000;
  // The three versions a person is made in, with the box each goes in.
  const BOXES = { 'person.glb': 'm-original', 'person.pc.glb': 'm-pc', 'person.phone.glb': 'm-phone' };
  // What went wrong, as one line of text.
  const err = (e) => String((e && e.message) || e);

  // Shows the tools' state: why people cannot be made here, Set up, or the pictures and Make.
  function paint(s) {
    const can = s.supported && s.modelTools && s.rules;
    $('pp-tools').textContent = !s.supported
      ? 'People are not made on this system yet.'
      : !s.rules
        ? 'Make a person needs a newer rules pack: press Updates, then Check now.'
        : !s.modelTools
          ? 'Set up the model tools first (Checks, Set up): their Blender builds the person.'
          : s.ready
            ? ''
            : 'Set up the person tools once: MediaPipe and its two models, MakeHuman body data and hair, each checked against its fingerprint.';
    $('pp-setup-row').hidden = !can || s.ready;
    $('pp-body').hidden = !can || !s.ready;
  }
  // Asks the tools' state and shows it.
  async function look() {
    try {
      paint(await tauri.invoke('person_status'));
    } catch (e) {
      $('pp-said').textContent = err(e);
    }
  }
  // Make a person shows when the model tools are ready, which is when Rig it shows.
  const follow = () => {
    $('pp').hidden = $('m-rig').hidden;
    if (!$('pp').hidden) look();
  };
  new MutationObserver(follow).observe($('m-rig'), { attributes: true, attributeFilter: ['hidden'] });
  follow();

  // Turns bytes into a picture address for an img.
  function address(bytes, type) {
    return new Promise((resolve, reject) => {
      const r = new FileReader();
      r.onload = () => resolve(r.result);
      r.onerror = () => reject(r.error);
      r.readAsDataURL(new Blob([bytes], { type }));
    });
  }
  // Says how the face scored against its level, from the face's report.
  function score(rep) {
    if (!rep || rep.front === undefined) return '';
    const parts = Object.entries(rep.parts || {})
      .map(([k, v]) => k + ' ' + v.toFixed(2))
      .join(', ');
    return (
      'The face from the front: worst part ' +
      rep.front.toFixed(2) +
      (parts ? ' (' + parts + ')' : '') +
      '; from the side ' +
      rep.side.toFixed(2) +
      '. The ' +
      rep.level +
      ' level asks for ' +
      rep.bars.front.toFixed(2) +
      ' or better.'
    );
  }
  // Shows the comparison picture and the score of the last run, made or not.
  async function show(r) {
    $('pp-score').textContent = score(r.report);
    // a run that stopped before the face was checked has no comparison picture
    const pic = await tauri.invoke('person_file', { name: 'compare.png' }).catch(() => null);
    $('pp-compare').hidden = !pic;
    if (pic) $('pp-compare').src = await address(pic, 'image/png');
    $('pp-keep').hidden = !r.made;
    $('pp-made').hidden = !pic && !r.report;
  }
  // Makes the person from what was picked. Each choice is asked, never guessed.
  async function make() {
    $('pp-made').hidden = true;
    const facing = $('pp-facing').value;
    const gender = $('pp-gender').value;
    const level = $('pp-level').value;
    const age = Number($('pp-age').value);
    if (!facing) throw new Error('Say which way the nose points in the side picture first.');
    if (!gender) throw new Error('Pick woman or man first.');
    const notes = [];
    for (const v of VIEWS) {
      const f = $('pp-' + v).files[0];
      if (!f) throw new Error('Pick the ' + (v === 'face' ? 'face' : 'side') + ' picture first.');
      if (f.size > MOST_ART) throw new Error(f.name + ' is over 30 MB');
      // a flat background is cleared first (ground.js), as the side view is read from its outline
      const bytes = await window.A3DGround.read(f, v === 'face' ? 'front' : 'side', notes);
      await tauri.invoke('person_art', bytes, { headers: { 'a3d-view': v } });
    }
    for (const [v, said] of Object.entries(MORE_VIEWS)) {
      const f = $('pp-' + v).files[0];
      if (f && f.size > MOST_ART) throw new Error(f.name + ' is over 30 MB');
      // no picture in a box takes away the one kept from before, so the face is held only to the ones given now
      const bytes = f ? await window.A3DGround.read(f, said, notes) : new Uint8Array(0);
      await tauri.invoke('person_art', bytes, { headers: { 'a3d-view': v } });
    }
    $('pp-said').textContent =
      (notes.length ? notes.join(' ') + ' ' : '') +
      'Starting. This takes hours the first time; the studio stays usable...';
    const r = await tauri.invoke('person_make', { gender, age, level, facing });
    $('pp-said').textContent = r.said;
    await show(r);
  }
  // Puts one file in a file box, as if it had been picked there.
  function put(id, file) {
    const t = new DataTransfer();
    t.items.add(file);
    $(id).files = t.files;
    $(id).dispatchEvent(new Event('change', { bubbles: true }));
  }
  // Runs a long job with the form held, asking how far it is, and says what went wrong if it fails.
  async function hold(work) {
    const held = [...$('m-form').querySelectorAll('button, input, select')].filter((b) => b.id !== 'pp-stop');
    for (const b of held) b.disabled = true;
    $('pp-stop').hidden = false;
    const ask = setInterval(async () => {
      const p = await tauri.invoke('person_progress').catch(() => '');
      if (p && !$('pp-stop').hidden) $('pp-said').textContent = p + '...';
    }, ASK_EVERY);
    try {
      // the button is hidden before the answer is written, so a late look never writes over it
      await work().finally(() => ($('pp-stop').hidden = true));
    } catch (e) {
      $('pp-said').textContent = err(e);
    } finally {
      clearInterval(ask);
      for (const b of held) b.disabled = false;
    }
  }
  $('pp-setup').onclick = () =>
    hold(async () => {
      $('pp-said').textContent = 'Setting up...';
      paint(await tauri.invoke('person_setup'));
      $('pp-said').textContent = 'The person tools are set up.';
    });
  $('pp-make').onclick = () => hold(make);
  $('pp-stop').onclick = () => tauri.invoke('person_stop').catch((e) => ($('pp-said').textContent = err(e)));
  $('pp-drop').onclick = () => {
    $('pp-made').hidden = true;
    $('pp-said').textContent = 'Left. Make the person again goes on tuning the same face.';
  };
  $('pp-keep').onclick = () =>
    hold(async () => {
      for (const [name, box] of Object.entries(BOXES)) {
        const bytes = await tauri.invoke('person_file', { name });
        put(box, new File([bytes], name, { type: 'model/gltf-binary' }));
      }
      $('pp-made').hidden = true;
      $('pp-said').textContent = 'The person is in the Original, PC and Phone boxes. Give it a name and Add it.';
    });
})();
