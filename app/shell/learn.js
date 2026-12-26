// app/shell/learn.js - learning in the desktop app: the Learning window (what was learned, practice, undo, export and
// import, and what each button tried) and First shape in the Models window. The web edition has neither.
// Flow: the bar's Learning button asks learn_status and paints the window; each button there runs one command and
// paints its answer. First shape sends three pictures, shows each try, and puts the one kept in the Original box, as if
// that file had been picked, so everything after it works as it does for any other model.
// Works with: app/desktop/src-tauri/src/learn.rs (the learn_* and own_* commands), shell.js (the Models window, whose
// Rig it button shows when the model tools are ready), index.html. Everything shown is set as text, never as markup.
(function () {
  'use strict';
  const tauri = window.__TAURI__ && window.__TAURI__.core;
  if (!tauri) return;
  const $ = (id) => document.getElementById(id);
  // The three views a first shape is made from.
  const VIEWS = ['front', 'side', 'back'];
  // The largest art picture and the largest file of lessons taken, in bytes.
  const MOST_ART = 30 * 1024 * 1024;
  const MOST_LESSONS = 4 * 1024 * 1024;
  // How often a running job is asked how far it is, in milliseconds.
  const ASK_EVERY = 3000;
  // What went wrong, as one line of text.
  const err = (e) => String((e && e.message) || e);
  // A count with its word, such as 1 lesson or 12 lessons.
  const many = (n, word) => n.toLocaleString() + ' ' + word + (n === 1 ? '' : 's');
  // A share as a percentage that never rounds up past what was measured.
  const percent = (n) => (Math.floor(n * 1000) / 10).toFixed(1) + '%';

  // ----- The Learning window -----
  // Whether Practise now runs in this window, and whether Forget waits for its second press.
  const now = { practising: false, forgetting: false };
  // Puts the learning state in the window.
  function paint(s) {
    const busy = now.practising || s.practising;
    $('l-on').checked = s.on;
    $('l-state').textContent = !s.can
      ? 'Learning needs a newer rules pack: press Updates, then Check now.'
      : !s.ready
        ? 'Set up the model tools first (Models, Checks). Practice starts once they are there.'
        : (busy ? 'Practising now. ' : '') +
          (s.lessons
            ? many(s.lessons, 'lesson') + ' learned on this computer.'
            : 'Nothing learned on this computer yet: First shape uses the lessons that come with Amazing3D.');
    const l = s.learned;
    $('l-worth').textContent =
      l && l.learned
        ? 'Tested on ' +
          many(l.models, 'finished model') +
          ' it had not seen: the learned choice matches the real model at ' +
          percent(l.learned) +
          ', the plain rule at ' +
          percent(l.plain) +
          ', and a perfect choice would reach ' +
          percent(l.best) +
          '. ' +
          (l.won ? 'What was learned is in use.' : 'What was learned is not better, so the plain rule is in use.')
        : '';
    $('l-idle').textContent = s.sees
      ? 'It starts after ten minutes with no key or mouse used, when the processor is mostly free and the computer is not on its battery. It stops as soon as a button needs the model tools.'
      : 'This system does not say when the computer is idle, so practice waits for Practise now.';
    $('l-now').hidden = busy;
    $('l-now').disabled = !s.ready || !s.can;
    $('l-stop').hidden = !busy;
    $('l-undo').disabled = busy || !s.last;
    $('l-undo').textContent = s.last
      ? 'Undo the last ' +
        (s.last.kind === 'import' ? 'import' : 'practice') +
        ' (' +
        many(s.last.count, 'lesson') +
        ')'
      : 'Undo the last round';
    $('l-forget').disabled = busy || !(s.lessons || s.tries.length);
    $('l-export').disabled = !s.lessons;
    $('l-import').disabled = busy;
    const list = $('l-tries');
    list.replaceChildren();
    for (const t of s.tries) {
      const row = document.createElement('li');
      const when = new Date(t.at).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' });
      row.textContent =
        when + ', ' + t.button + ': ' + (t.kept ? 'kept. ' : t.made ? 'not kept. ' : 'nothing made. ') + t.said;
      list.append(row);
    }
    if (!s.tries.length)
      list.append(Object.assign(document.createElement('li'), { textContent: 'Nothing tried yet.' }));
  }
  // Asks for the state and paints it, again every few seconds while practice runs and the window is open.
  async function look() {
    clearTimeout(look.timer);
    try {
      const s = await tauri.invoke('learn_status');
      paint(s);
      if ($('d-learn').open && (s.practising || now.practising)) look.timer = setTimeout(look, ASK_EVERY);
    } catch (e) {
      $('l-msg').textContent = err(e);
    }
  }
  // Runs one command, says how it went and shows the new state.
  async function act(work) {
    $('l-msg').textContent = 'Working...';
    try {
      $('l-msg').textContent = (await work()) || '';
    } catch (e) {
      $('l-msg').textContent = err(e);
    }
    await look();
  }
  // Puts Forget back to its first press.
  function calm() {
    now.forgetting = false;
    $('l-forget').textContent = 'Forget everything';
  }
  $('b-learn').hidden = false;
  $('b-learn').onclick = () => {
    $('l-msg').textContent = '';
    calm();
    $('d-learn').showModal();
    look();
  };
  $('l-on').onchange = () =>
    act(async () => {
      const s = await tauri.invoke('learn_set', { on: $('l-on').checked });
      return s.on ? 'Practice while idle is on.' : 'Practice while idle is off.';
    });
  $('l-now').onclick = async () => {
    now.practising = true;
    $('l-msg').textContent = '';
    const done = tauri.invoke('learn_now');
    look();
    try {
      const r = await done;
      $('l-msg').textContent = r.new
        ? 'Learned ' +
          many(r.new, 'new lesson') +
          '.' +
          (r.left ? ' ' + many(r.left, 'model') + ' still to learn from.' : '')
        : r.models
          ? 'Nothing new to learn from: every finished model has been used. Add more models and practise again.'
          : 'There are no finished models to learn from yet.';
    } catch (e) {
      $('l-msg').textContent = err(e);
    }
    now.practising = false;
    await look();
  };
  $('l-stop').onclick = () =>
    act(async () => {
      await tauri.invoke('learn_stop');
      return 'Stopping. The lesson it was in is dropped; the others are kept.';
    });
  $('l-undo').onclick = () =>
    act(async () => {
      await tauri.invoke('learn_undo');
      return 'Taken back.';
    });
  $('l-forget').onclick = () => {
    if (!now.forgetting) {
      now.forgetting = true;
      $('l-forget').textContent = 'Press again to forget everything';
      $('l-msg').textContent = 'This deletes every lesson from this computer and the list of tries. Your models stay.';
      return;
    }
    calm();
    act(async () => {
      await tauri.invoke('learn_forget');
      return 'Forgotten. The lessons that come with Amazing3D are still used.';
    });
  };
  $('l-export').onclick = () =>
    act(async () => {
      const name = await tauri.invoke('learn_export');
      return (
        'Written to ' + name + ' in your project folder. It holds numbers and file fingerprints, no names or models.'
      );
    });
  $('l-import').onchange = () => {
    const f = $('l-import').files[0];
    if (!f) return;
    act(async () => {
      $('l-import').value = '';
      if (f.size > MOST_LESSONS) throw new Error('A file of lessons may be at most 4 MB.');
      const s = await tauri.invoke('learn_import', new Uint8Array(await f.arrayBuffer()));
      return s.new ? 'Took in ' + many(s.new, 'lesson') + '.' : 'Every lesson in that file was already known.';
    });
  };

  // ----- First shape, in the Models window -----
  // The last first shape: its art files, its tries, the one shown, and which one the maker marked.
  const first = { art: {}, tries: [], shown: 0, best: 0 };
  // First shape shows when the model tools are ready, which is when Rig it shows.
  const follow = () => ($('fs').hidden = $('m-rig').hidden);
  new MutationObserver(follow).observe($('m-rig'), { attributes: true, attributeFilter: ['hidden'] });
  follow();
  // Shows one picture of the try on show.
  async function picture(name) {
    const bytes = await tauri.invoke('own_file', { number: first.shown, name: name + '.png' });
    const img = $('fs-p-' + name);
    img.src = await new Promise((resolve, reject) => {
      const r = new FileReader();
      r.onload = () => resolve(r.result);
      r.onerror = () => reject(r.error);
      r.readAsDataURL(new Blob([bytes], { type: 'image/png' }));
    });
  }
  // Shows one try with its pictures and its match.
  async function show(number) {
    first.shown = number;
    const t = first.tries[number];
    $('fs-which').textContent =
      'Try ' +
      (number + 1) +
      ' of ' +
      first.tries.length +
      (number === first.best ? ', the one it would keep' : '') +
      ', begun from ' +
      t.from +
      '. Outline shared with your art: ' +
      VIEWS.map((v) => v + ' ' + percent(t.match[v])).join(', ') +
      '. That compares outlines only, not the face, the fingers or the surface. Grey: both agree. Red: art the shape misses. Blue: shape your art does not have.';
    for (const p of ['corner', ...VIEWS]) await picture(p);
    $('fs-next').hidden = first.tries.length < 2;
    $('fs-made').hidden = false;
  }
  // Makes the first shape from the three pictures picked. Returns whether one was made.
  async function make() {
    $('fs-made').hidden = true;
    for (const v of VIEWS) {
      const f = $('fs-' + v).files[0];
      if (!f) throw new Error('Pick the ' + v + ' view first.');
      if (f.size > MOST_ART) throw new Error(f.name + ' is over 30 MB');
      first.art[v] = f;
    }
    const height = Number($('fs-height').value);
    // asked, never guessed: the wrong way round builds the figure back to front
    const faces = $('fs-faces').value;
    if (!faces) throw new Error('Say which way the nose points in the side picture first.');
    const notes = [];
    const art = {};
    // a flat background is cleared first (ground.js), as the model tools need the figure alone
    for (const v of VIEWS) art[v] = await window.A3DGround.read(first.art[v], v, notes);
    $('fs-said').textContent =
      (notes.length ? notes.join(' ') + ' ' : '') + 'Starting. This takes a minute or more; the studio stays usable...';
    for (const v of VIEWS) await tauri.invoke('own_art', art[v], { headers: { 'a3d-view': v } });
    const r = await tauri.invoke('own_make', { height, sideRight: faces === 'right' });
    $('fs-said').textContent = r.said;
    if (!r.made) return;
    first.tries = r.tries;
    first.best = r.kept;
    await show(r.kept);
  }
  // Puts one file in a file box, as if it had been picked there.
  function put(id, file) {
    const t = new DataTransfer();
    t.items.add(file);
    $(id).files = t.files;
    $(id).dispatchEvent(new Event('change', { bubbles: true }));
  }
  // Runs First shape work with the form held, and says what went wrong if it fails.
  async function hold(work) {
    const held = [...$('m-form').querySelectorAll('button, input, select')].filter((b) => b.id !== 'fs-stop');
    for (const b of held) b.disabled = true;
    try {
      await work();
    } catch (e) {
      $('fs-said').textContent = err(e);
    } finally {
      for (const b of held) b.disabled = false;
    }
  }
  $('fs-make').onclick = async () => {
    $('fs-stop').hidden = false;
    const ask = setInterval(async () => {
      const s = await tauri.invoke('learn_status').catch(() => null);
      if (s && s.progress && !$('fs-stop').hidden) $('fs-said').textContent = s.progress + '...';
    }, ASK_EVERY);
    // the button is hidden before the answer is written, so a late look never writes over it
    await hold(() => make().finally(() => ($('fs-stop').hidden = true)));
    clearInterval(ask);
  };
  $('fs-stop').onclick = () => tauri.invoke('learn_stop').catch((e) => ($('fs-said').textContent = err(e)));
  $('fs-next').onclick = () => hold(() => show((first.shown + 1) % first.tries.length));
  $('fs-drop').onclick = () => {
    $('fs-made').hidden = true;
    $('fs-said').textContent = 'Left. Your art is still picked.';
  };
  $('fs-keep').onclick = () =>
    hold(async () => {
      const bytes = await tauri.invoke('own_file', { number: first.shown, name: 'shape.glb' });
      put('m-original', new File([bytes], 'first-shape.glb', { type: 'model/gltf-binary' }));
      // the same art goes into Paint it, the next step
      for (const v of VIEWS) put('m-art-' + v, first.art[v]);
      $('fs-made').hidden = true;
      $('fs-said').textContent = 'The first shape is now the Original, and its art is in Paint it, the next step.';
    });
  // Pictures dropped on First shape go into its own boxes, by the view their names say.
  $('fs').addEventListener('drop', (ev) => {
    if (ev.target.type === 'file') return;
    ev.preventDefault();
    ev.stopPropagation();
    $('d-models').classList.remove('dropping');
    const left = [];
    for (const f of ev.dataTransfer.files) {
      const view = VIEWS.find((v) => f.name.toLowerCase().includes(v));
      if (view && /\.png$/i.test(f.name) && !$('fs-' + view).disabled) put('fs-' + view, f);
      else left.push(f.name);
    }
    $('fs-said').textContent = left.length
      ? 'Not placed: ' + left.join(', ') + ' (a .png named front, side or back).'
      : 'Pictures placed.';
  });
})();
