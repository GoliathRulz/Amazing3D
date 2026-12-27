// app/shell/results.js - one model's check results in the Models window: what each check found in plain words,
// with the check's own printed line one click away, its pictures, and a fault accepted with a written reason.
// Flow: shell.js calls mount() with its helpers and gets paintResults(results, model id) back; the model's art
// settings (which way its side view faces, its fit level) are saved from here and repaint the results.
// Works with: app/shell/shell.js (mount, the Checks panel), app/desktop/src-tauri/src/tools.rs (the results),
// index.html (#mc-list, #mc-msg, #mc-sideright, #mc-level).
'use strict';
(() => {
  // Mounts the results list on the page's own helpers and returns the painter.
  function mount({ $, el, when, api, err, models }) {
    const VERDICT = { pass: 'Passed', fault: 'Fault', 'n/a': 'Does not apply', error: 'Could not run' };
    // What each result means in plain words, by check; the check's own printed line stays one click away.
    const PLAIN = {
      pass: { '': 'Nothing to fix.' },
      'n/a': { '': 'This check does not fit this model, or an art view it needs is missing.' },
      fault: {
        loose: 'A part floats free of the body. Any pictures below show where.',
        holes: 'The skin has a gap you could see through. Any pictures below show where.',
        stretch: 'Some faces are pulled long and thin, so the paint will streak there.',
        hind: 'A back leg pulls away from the body when it moves.',
        art: 'In at least one view the outline does not lie over the art closely enough.',
        limbs: 'An arm, hand or leg is longer, shorter, thicker or thinner than in the art.',
        '': 'The check found something to fix.',
      },
    };
    // Shows one model's results: each check's verdict, plain words, pictures and acceptance.
    function paintResults(r, id) {
      if (id !== $('mc-model').value) return;
      const list = $('mc-list');
      list.replaceChildren();
      $('mc-sideright').checked = !!r.sideRight;
      $('mc-level').value = r.level || 'normal';
      const art = r.art || [];
      $('mc-when').textContent =
        (art.length ? 'Art views: ' + art.join(', ') + '. ' : 'No art views yet: add them above. ') +
        (r.at
          ? 'Last checked ' +
            when(r.at) +
            (r.checkedLevel
              ? ' at the ' + r.checkedLevel + ' fit level (' + Number(r.floor).toFixed(2) + ' or better)'
              : '') +
            (r.current ? '.' : ', before the files or settings changed: run the checks again.')
          : 'Not checked yet.');
      for (const c of r.checks || []) {
        const li = el('li', 'check ' + String(c.result).replace('/', ''));
        const h = el('h4', null, c.name + ': ');
        h.append(el('b', null, VERDICT[c.result] || c.result));
        li.append(h, el('p', 'muted', c.what));
        const plain = c.result === 'error' ? null : PLAIN[c.result] && (PLAIN[c.result][c.id] || PLAIN[c.result]['']);
        if (plain) {
          li.append(el('p', null, plain));
          if (c.said) {
            const raw = el('details', 'printed');
            raw.append(el('summary', null, 'What the check printed'), el('p', 'muted', c.said));
            li.append(raw);
          }
        } else li.append(el('p', null, c.said));
        if (c.result === 'fault') li.append(acceptBox(id, c));
        for (const pic of c.pictures || []) {
          const img = el('img');
          img.src = '/assets/models/' + id + '/checks/' + pic + '?t=' + encodeURIComponent(r.at || '');
          img.alt = c.name + ': ' + pic.replace(/\.png$/, '').replace(/-/g, ' ');
          img.loading = 'lazy';
          li.append(img);
        }
        list.append(li);
      }
      $('mc-done').disabled = !r.clear;
      const item = ((models() && models().items) || []).find((x) => x.id === id);
      $('mc-undone').hidden = !(item && item.done);
    }
    // A fault's acceptance: the owner's reason and a Take back button, or Accept this fault, which asks for the reason.
    function acceptBox(id, c) {
      const box = el('div', 'accept');
      if (c.accepted) {
        box.append(el('p', null, 'Accepted ' + when(c.accepted.at) + ': ' + c.accepted.reason));
        const back = el('button', null, 'Take back');
        back.type = 'button';
        back.onclick = () => saveAccept(id, c.id, null);
        box.append(back);
        return box;
      }
      const open = el('button', null, 'Accept this fault');
      open.type = 'button';
      open.onclick = () => {
        const why = el('input');
        why.type = 'text';
        why.maxLength = 500;
        why.placeholder = 'Why this fault is right for this model';
        why.setAttribute('aria-label', 'Why the ' + c.name + ' fault is accepted');
        const save = el('button', 'go', 'Accept');
        save.type = 'button';
        save.onclick = () => {
          if (why.value.trim()) return saveAccept(id, c.id, why.value.trim());
          $('mc-msg').textContent = 'Write why this fault is right for this model first.';
          why.focus();
        };
        why.onkeydown = (e) => {
          if (e.key === 'Enter') save.onclick();
        };
        box.replaceChildren(why, save);
        why.focus();
      };
      box.append(open);
      return box;
    }
    // Saves or takes back one acceptance and repaints the results.
    async function saveAccept(id, check, reason) {
      try {
        paintResults(await api.accept(id, check, reason), id);
        $('mc-msg').textContent = reason ? 'Accepted, with your reason.' : 'Taken back: the fault counts again.';
      } catch (e) {
        $('mc-msg').textContent = 'Not accepted: ' + err(e);
      }
    }
    // Saves one art setting of the chosen model and repaints its results.
    async function saveSetting(save) {
      try {
        const id = $('mc-model').value;
        paintResults(await save(id), id);
      } catch (e) {
        $('mc-msg').textContent = err(e);
      }
    }
    $('mc-sideright').onchange = (ev) => saveSetting((id) => api.artSide(id, ev.target.checked));
    $('mc-level').onchange = (ev) => saveSetting((id) => api.artLevel(id, ev.target.value));
    return paintResults;
  }
  window.A3DResults = { mount };
})();
