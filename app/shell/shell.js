// app/shell/shell.js - the bar above the studio, for both editions. The desktop app answers through its own commands
// (window.__TAURI__), the web edition through /app/api/. Everything shown from a release, a scan or the server is set
// as text, never as markup. Works with: app/desktop/src-tauri/src/lib.rs (commands), app/web/server.mjs (routes).
// Flow: on load it reads the state (state()), paints the bar, and opens the Update, Security, Models, Bin and Account
// dialogs on a press; each action calls api, which goes to Tauri commands or the web routes.
(function () {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const tauri = window.__TAURI__ && window.__TAURI__.core;
  let state = null;

  // One API, two editions.
  const api = tauri
    ? {
        state: () => tauri.invoke('app_state'),
        check: () => tauri.invoke('updates_check'),
        later: (id, version) => tauri.invoke('updates_later', { id, version }),
        install: (id, version) => tauri.invoke('updates_install', { id, version }),
        scan: () => tauri.invoke('security_scan'),
        settings: (s) => tauri.invoke('settings_set', { autoCheck: s.autoCheck, autoScan: s.autoScan }),
        newWindow: () => tauri.invoke('window_new'),
        screens: () => tauri.invoke('screens_list'),
        toScreen: (number, fill) => tauri.invoke('window_to_screen', { number, fill }),
        fullscreen: (on) => tauri.invoke('window_fullscreen', { on }),
        upload: (slot, bytes) => tauri.invoke('models_upload', bytes, { headers: { 'a3d-slot': slot } }),
        addModel: (body) =>
          tauri.invoke('models_add', { name: body.name, category: body.category, kind: body.kind, slots: body.slots }),
        openProject: () => tauri.invoke('project_open'),
        rulesBack: () => tauri.invoke('rules_rollback'),
        openLink: (url) => tauri.invoke('open_link', { url }),
        tools: () => tauri.invoke('tools_status'),
        toolsSetup: (python, folder) => tauri.invoke('tools_setup', { python: python || null, folder: folder || null }),
        art: (id, view, bytes) => tauri.invoke('model_art', bytes, { headers: { 'a3d-model': id, 'a3d-view': view } }),
        artSide: (id, sideRight) => tauri.invoke('model_art_side', { id, sideRight }),
        checks: (id) => tauri.invoke('checks_get', { id }),
        checksRun: (id) => tauri.invoke('checks_run', { id }),
        rig: (bytes) => tauri.invoke('model_rig', bytes),
        shape: () => tauri.invoke('shape_status'),
        shapeSetup: (folder) => tauri.invoke('shape_setup', { folder: folder || null }),
        shapeRecheck: () => tauri.invoke('shape_recheck'),
        shapeArt: (view, bytes) => tauri.invoke('shape_art', bytes, { headers: { 'a3d-view': view } }),
        shapeMake: (height) => tauri.invoke('shape_make', { height }),
        shapeFile: (name) => tauri.invoke('shape_file', { name }),
        shapeStop: () => tauri.invoke('shape_stop'),
        shapeProgress: () => tauri.invoke('shape_progress'),
        paintArt: (view, bytes) => tauri.invoke('paint_art', bytes, { headers: { 'a3d-view': view } }),
        paint: (bytes) => tauri.invoke('model_paint', bytes),
        paintFile: (name) => tauri.invoke('paint_file', { name }),
        rigFile: (name) => tauri.invoke('rig_file', { name }),
        done: (id, done) => tauri.invoke('model_done', { id, done }),
        accept: (id, check, reason) => tauri.invoke('checks_accept', { id, check, reason: reason || null }),
        aiState: () => tauri.invoke('ai_state'),
        aiSave: (provider, address, model, other) => tauri.invoke('ai_save', { provider, address, model, other }),
        aiSecret: (provider, secret) => tauri.invoke('ai_secret', { provider, secret }),
        aiTry: () => tauri.invoke('ai_try'),
        aiAsk: (question) => tauri.invoke('ai_ask', { question }),
      }
    : {
        state: () => web('GET', '/app/api/state'),
        check: () => web('POST', '/app/api/updates/check', {}),
        later: (id, version) => web('POST', '/app/api/updates/later', { id, version }),
        install: (id, version, confirm) =>
          web('POST', '/app/api/updates/install', Object.assign({ id, version }, confirm)),
        rollback: (confirm) => web('POST', '/app/api/updates/rollback', confirm),
        scan: () => web('POST', '/app/api/security/scan', {}),
        settings: (s) => web('POST', '/app/api/settings', s),
        logout: () => web('POST', '/app/api/logout', {}),
        audit: () => web('GET', '/app/api/audit'),
        upload: async (slot, bytes) => {
          const res = await fetch('/app/api/models/upload?slot=' + encodeURIComponent(slot), {
            method: 'POST',
            credentials: 'same-origin',
            headers: { 'Content-Type': 'application/octet-stream', 'X-A3D-CSRF': (state && state.csrf) || '' },
            body: bytes,
          });
          const out = await res.json().catch(() => ({}));
          if (!res.ok) throw new Error(out.error || 'HTTP ' + res.status);
          return out;
        },
        addModel: (body) => web('POST', '/app/api/models/add', body),
        rulesBack: (confirm) => web('POST', '/app/api/rules/rollback', confirm),
        codeStart: (confirm) => web('POST', '/app/api/code/start', confirm),
        codeSet: (code) => web('POST', '/app/api/code/set', { code }),
        password: (body) => web('POST', '/app/api/password', body),
        codeClear: (confirm) => web('POST', '/app/api/code/clear', confirm),
      };

  // Calls one web edition route with the session's CSRF token and returns its JSON, or throws its error message.
  async function web(method, url, body) {
    const res = await fetch(url, {
      method,
      credentials: 'same-origin',
      headers:
        method === 'POST' ? { 'Content-Type': 'application/json', 'X-A3D-CSRF': (state && state.csrf) || '' } : {},
      body: body ? JSON.stringify(body) : undefined,
    });
    if (res.status === 401) {
      location.href = '/';
      throw new Error('Sign in again.');
    }
    const out = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(out.error || 'HTTP ' + res.status);
    return out;
  }

  const el = (tag, cls, text) => {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = String(text);
    return e;
  };
  const when = (iso) => {
    if (!iso) return 'never';
    const d = new Date(iso);
    return isNaN(d) ? 'never' : d.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });
  };
  const err = (e) => (e && e.message) || String(e);

  // Returns the update items of the last check, or none.
  function items() {
    return (state && state.updates && state.updates.items) || [];
  }
  // Returns the update items that are newer than what is installed.
  function pending() {
    return items().filter((i) => i.newer);
  }

  // Paints the bar: the versions, the Update button with its count and the Security button's state.
  function paint() {
    $('ver').textContent = 'app ' + state.version + ' · rules ' + state.rules;
    const p = pending();
    const req = p.some((i) => i.required);
    const b = $('b-update');
    // always there, so Check now is one press away; lit when something newer is out
    b.classList.toggle('update', p.length > 0);
    b.classList.toggle('required', req);
    b.textContent = req
      ? 'Security update required'
      : !p.length
        ? 'Updates'
        : p.length === 1
          ? 'Update ' + p[0].latest
          : 'Updates (' + p.length + ')';
    const scan = state.scan;
    $('sec-dot').className = 'dot ' + (scan ? scan.status : '');
    $('b-window').hidden = !tauri;
    $('b-screens').hidden = !tauri;
    $('b-ai').hidden = !tauri;
    $('b-account').hidden = !!tauri;
    if (state.edition === 'web' && state.rollback) $('u-rollback').hidden = false;
    $('u-rules-back').hidden = !state.rulesRollback;
    if (state.rulesRollback) $('u-rules-back').textContent = 'Roll back rules to ' + state.rulesRollback;
  }

  // Reads the state again from the app or the server and repaints the bar.
  async function refresh() {
    state = await api.state();
    paint();
  }

  // ----- Updates -----
  let confirming = null;
  // Fills the Update dialog: when it last looked and one row for each update with its notes and buttons.
  function paintUpdates() {
    $('u-when').textContent = 'Last looked: ' + when(state.updates && state.updates.at);
    const list = $('u-list');
    list.replaceChildren();
    for (const it of items()) {
      const box = el('div', 'item' + (it.required ? ' required' : ''));
      const h = el('h3', null, it.name);
      if (it.required) h.append(el('span', 'badge required', 'Required: security'));
      box.append(h);
      if (it.error) {
        box.append(el('p', 'muted', 'Could not check: ' + it.error));
        list.append(box);
        continue;
      }
      if (!it.newer) {
        box.append(el('p', 'muted', 'Up to date (' + it.installed + ').' + (it.note ? ' ' + it.note : '')));
        list.append(box);
        continue;
      }
      box.append(
        el(
          'p',
          null,
          'You have ' +
            it.installed +
            '. Version ' +
            it.latest +
            ' is ready' +
            (it.size ? ' (' + Math.ceil(it.size / 1048576) + ' MB)' : '') +
            '.',
        ),
      );
      // the notes are wrapped as written in the release notes: a line that goes on (two spaces in) joins the one before
      if (it.notes) box.append(el('div', 'notes', it.notes.replace(/\n {2}(?=\S)/g, ' ')));
      if (it.deferred)
        box.append(
          el('p', 'muted', it.required ? 'You asked to be reminded tomorrow.' : 'You chose Later for this version.'),
        );
      const row = el('div', 'row');
      const go = el('button', 'go', 'Install now');
      go.type = 'button';
      go.onclick = () => startInstall(it);
      const later = el('button', null, it.required ? 'Remind me tomorrow' : 'Later');
      later.type = 'button';
      later.onclick = async () => {
        try {
          await api.later(it.id, it.latest);
          await refresh();
          paintUpdates();
        } catch (e) {
          $('u-msg').textContent = err(e);
        }
      };
      row.append(go, later);
      box.append(row);
      list.append(box);
    }
    if (!items().length) list.append(el('p', 'muted', 'Press Check now to look for updates.'));
  }

  // Starts installing one update: the desktop app asks Tauri, the web edition asks to confirm first.
  async function startInstall(it) {
    $('u-msg').textContent = '';
    if (tauri) {
      return doInstall(it, {});
    }
    confirming = it;
    $('u-confirm-text').textContent =
      'Install ' +
      it.name +
      ' ' +
      it.latest +
      '? Enter your password to confirm.' +
      (it.id === 'app' ? ' The server restarts, and you sign in again.' : '');
    $('u-code-row').hidden = !state.hasCode;
    $('u-confirm').hidden = false;
    $('u-pw').value = '';
    $('u-code').value = '';
    $('u-pw').focus();
  }

  // Installs one update with the buttons held, then shows the result and refreshes the bar.
  async function doInstall(it, confirm) {
    $('u-msg').textContent = 'Downloading and checking the signature...';
    for (const b of document.querySelectorAll('#d-update button')) b.disabled = true;
    try {
      const r = await api.install(it.id, it.latest, confirm);
      $('u-msg').textContent =
        r && r.restart ? 'Installed ' + it.latest + '. Restarting...' : 'Installed ' + it.latest + '.';
      if (r && r.restart) {
        setTimeout(() => location.reload(), tauri ? 400 : 4000);
        return;
      }
      await refresh();
      paintUpdates();
      $('studio').contentWindow.location.reload();
    } catch (e) {
      $('u-msg').textContent = 'Not installed: ' + err(e);
    } finally {
      for (const b of document.querySelectorAll('#d-update button')) b.disabled = false;
    }
  }

  $('u-confirm').onsubmit = async (ev) => {
    ev.preventDefault();
    const it = confirming;
    confirming = null;
    $('u-confirm').hidden = true;
    const confirm = { password: $('u-pw').value, code: $('u-code').value };
    if (it && it.rulesBack) {
      try {
        state = await api.rulesBack(confirm);
        paint();
        paintUpdates();
        $('u-msg').textContent = 'Rules pack ' + state.rules + ' is in use again.';
        $('studio').contentWindow.location.reload();
      } catch (e) {
        $('u-msg').textContent = err(e);
      }
      return;
    }
    if (it && it.rollback) {
      try {
        await api.rollback(confirm);
        $('u-msg').textContent = 'Going back. Restarting...';
        setTimeout(() => location.reload(), 4000);
      } catch (e) {
        $('u-msg').textContent = err(e);
      }
      return;
    }
    if (it) doInstall(it, confirm);
  };
  $('u-cancel').onclick = () => {
    $('u-confirm').hidden = true;
    confirming = null;
  };
  $('u-check').onclick = async () => {
    $('u-msg').textContent = 'Looking...';
    try {
      state = await api.check();
      paint();
      paintUpdates();
      $('u-msg').textContent = pending().length ? '' : 'Everything is up to date.';
    } catch (e) {
      $('u-msg').textContent = err(e);
    }
  };
  $('u-rollback').onclick = () => {
    confirming = { rollback: true };
    $('u-confirm-text').textContent =
      'Go back to version ' + state.rollback + '? Enter your password to confirm. The server restarts.';
    $('u-code-row').hidden = !state.hasCode;
    $('u-confirm').hidden = false;
    $('u-pw').value = '';
    $('u-code').value = '';
    $('u-pw').focus();
  };
  $('u-rules-back').onclick = async () => {
    $('u-msg').textContent = '';
    if (tauri) {
      try {
        state = await api.rulesBack();
        paint();
        paintUpdates();
        $('u-msg').textContent = 'Rules pack ' + state.rules + ' is in use again.';
        $('studio').contentWindow.location.reload();
      } catch (e) {
        $('u-msg').textContent = err(e);
      }
      return;
    }
    confirming = { rulesBack: true };
    $('u-confirm-text').textContent =
      'Go back to rules pack ' + state.rulesRollback + '? Enter your password to confirm.';
    $('u-code-row').hidden = !state.hasCode;
    $('u-confirm').hidden = false;
    $('u-pw').value = '';
    $('u-code').value = '';
    $('u-pw').focus();
  };
  $('b-update').onclick = () => {
    paintUpdates();
    $('d-update').showModal();
  };

  // ----- Security -----
  const STATUS = {
    ok: 'Safe: no known vulnerabilities in any part',
    'at-risk': 'At risk: a part has a known vulnerability',
    unknown: 'Not checked: the sources could not be reached',
  };
  // Fills the Security dialog with the last scan's date, its findings and the switches.
  function paintSecurity() {
    const s = state.scan;
    const st = $('s-status');
    st.className = 'status ' + (s ? s.status : '');
    st.textContent = s ? STATUS[s.status] || s.status : 'Not scanned yet';
    $('s-when').textContent =
      'Last scan: ' + when(s && s.at) + (state.settings.autoScan ? ' · next within a week' : ' · weekly scans are off');
    const f = $('s-findings');
    f.replaceChildren();
    for (const x of (s && s.findings) || []) {
      const d = el('div', 'finding');
      d.append(el('b', null, x.component + ' ' + x.version), document.createTextNode(' · '));
      const a = el('a', null, x.id);
      a.href = x.link;
      a.rel = 'noopener noreferrer';
      a.target = '_blank';
      d.append(a);
      d.append(el('div', null, x.summary || ''));
      const fix = items().find((i) => i.id === x.in && i.newer);
      d.append(
        el(
          'div',
          'muted',
          (x.fixed ? 'Fixed in ' + x.component + ' ' + x.fixed + '. ' : '') +
            (x.in === 'host'
              ? 'This is on your server: update it there.'
              : fix
                ? 'Fixed by the ' + fix.name + ' update ' + fix.latest + ': it is required.'
                : 'No fixed Amazing3D release yet: it is being worked on.') +
            ' Source: ' +
            x.source +
            '.',
        ),
      );
      f.append(d);
    }
    // notices: a part no longer kept up by its makers; not a vulnerability, so nothing turns red or is required
    for (const x of (s && s.notices) || []) {
      const d = el('div', 'finding notice');
      d.append(el('b', null, x.component + ' ' + x.version), document.createTextNode(' · '));
      const a = el('a', null, x.id);
      a.href = x.link;
      a.rel = 'noopener noreferrer';
      a.target = '_blank';
      d.append(a);
      d.append(el('div', null, x.summary || ''));
      d.append(
        el(
          'div',
          'muted',
          'A notice, not a vulnerability: this part is no longer kept up as its own package. It is replaced when the ' +
            'parts that use it move on. Source: ' +
            x.source +
            '.',
        ),
      );
      f.append(d);
    }
    for (const e of (s && s.errors) || []) f.append(el('p', 'muted', 'Could not reach ' + e));
    $('s-autoscan').checked = !!state.settings.autoScan;
    $('s-autocheck').checked = !!state.settings.autoCheck;
    const c = $('s-components');
    c.replaceChildren();
    const t = el('table');
    const head = el('tr');
    head.append(el('th', null, 'Part'), el('th', null, 'Version'), el('th', null, 'Checked as'));
    t.append(head);
    for (const x of (s && s.components) || []) {
      const r = el('tr');
      r.append(el('td', null, x.name), el('td', null, x.version), el('td', null, x.purl || 'not an outside package'));
      t.append(r);
    }
    c.append(s && s.components && s.components.length ? t : el('p', 'muted', 'The list shows after the first scan.'));
  }
  $('b-security').onclick = () => {
    paintSecurity();
    $('d-security').showModal();
  };
  $('s-scan').onclick = async () => {
    $('s-msg').textContent = 'Scanning...';
    $('s-scan').disabled = true;
    try {
      state = await api.scan();
      paint();
      paintSecurity();
      $('s-msg').textContent = '';
    } catch (e) {
      $('s-msg').textContent = err(e);
    } finally {
      $('s-scan').disabled = false;
    }
  };
  const saveSettings = async () => {
    try {
      state = await api.settings({ autoCheck: $('s-autocheck').checked, autoScan: $('s-autoscan').checked });
      paint();
      paintSecurity();
    } catch (e) {
      $('s-msg').textContent = err(e);
    }
  };
  $('s-autoscan').onchange = saveSettings;
  $('s-autocheck').onchange = saveSettings;
  $('s-help').onclick = () => {
    $('d-security').close();
    $('d-help').showModal();
  };
  $('b-help').onclick = () => $('d-help').showModal();

  // ----- Desktop: windows and links -----
  $('b-window').onclick = () => api.newWindow && api.newWindow().catch(() => {});

  // ----- Screens (desktop): move this window to another screen, fill one, or full screen -----
  // Lists the computer's screens, each with Move here and Fill, and says which this window is on.
  async function paintScreens() {
    const list = $('sc-list');
    list.textContent = '';
    try {
      const r = await api.screens();
      $('sc-full').textContent = r.fullscreen ? 'Leave full screen (F11)' : 'Full screen (F11)';
      for (const sc of r.screens) {
        const row = el('li', sc.here ? 'here' : null);
        const what =
          sc.number +
          '. ' +
          sc.name +
          ', ' +
          sc.width +
          ' by ' +
          sc.height +
          (sc.scale !== 1 ? ' at ' + Math.round(sc.scale * 100) + '%' : '') +
          (sc.main ? ', the main screen' : '') +
          (sc.here ? ' (this window is here)' : '');
        row.append(el('span', null, what));
        const move = el('button', null, 'Move here');
        move.type = 'button';
        move.onclick = () => screenDo(() => api.toScreen(sc.number, false), 'Moved to screen ' + sc.number + '.');
        const fill = el('button', null, 'Fill it');
        fill.type = 'button';
        fill.onclick = () =>
          screenDo(() => api.toScreen(sc.number, true), 'This window fills screen ' + sc.number + '.');
        row.append(move, fill);
        list.append(row);
      }
      $('sc-msg').textContent =
        r.screens.length > 1 ? '' : 'One screen is connected. Plug in another and press Look again to use it.';
    } catch (e) {
      $('sc-msg').textContent = err(e);
    }
  }
  // Runs one screen action, then lists the screens again so the one this window is on is marked.
  async function screenDo(work, said) {
    try {
      await work();
      await paintScreens();
      $('sc-msg').textContent = said;
    } catch (e) {
      $('sc-msg').textContent = err(e);
    }
  }
  // Turns full screen on or off for this window.
  async function toggleFull() {
    if (!api.screens) return;
    const r = await api.screens();
    await api.fullscreen(!r.fullscreen);
    if ($('d-screens').open) await paintScreens();
  }
  // Your own AI: its window lives in ai.js, given what it needs from here.
  if (window.A3DAi) window.A3DAi.mount({ $, api, err, clock });

  $('b-screens').onclick = () => {
    $('d-screens').showModal();
    paintScreens();
  };
  $('sc-again').onclick = paintScreens;
  $('sc-full').onclick = () => toggleFull().catch((e) => ($('sc-msg').textContent = err(e)));
  // F11 turns full screen on or off, from the bar or from inside the studio (the same site, so its keys can be heard).
  const onF11 = (ev) => {
    if (ev.key === 'F11' && api.screens) {
      ev.preventDefault();
      toggleFull().catch(() => {});
    }
  };
  document.addEventListener('keydown', onF11);
  $('studio').addEventListener('load', () => {
    try {
      $('studio').contentWindow.addEventListener('keydown', onF11);
    } catch {
      /* not the same site: the bar's own F11 still works */
    }
  });
  if (tauri)
    document.addEventListener('click', (ev) => {
      const a = ev.target.closest && ev.target.closest('a[href^="https://"]');
      if (a) {
        ev.preventDefault();
        api.openLink(a.href).catch(() => {});
      }
    });

  // ----- Web: account -----
  // Fills the Account dialog (web edition): who is signed in and whether an authenticator is set.
  async function paintAccount() {
    $('a-user').textContent = 'Signed in as ' + state.user + '.';
    $('p-code').hidden = !state.hasCode;
    const box = $('a-code');
    box.replaceChildren();
    const pw = el('input');
    pw.type = 'password';
    pw.autocomplete = 'current-password';
    pw.placeholder = 'Password';
    pw.setAttribute('aria-label', 'Password');
    const code = el('input');
    code.setAttribute('inputmode', 'numeric');
    code.placeholder = 'Current authenticator code';
    code.setAttribute('aria-label', 'Current authenticator code');
    code.maxLength = 6;
    if (state.hasCode) {
      box.append(
        el('p', null, 'Authenticator codes are on. To turn them off, confirm with your password and a current code.'),
        pw,
        code,
      );
      const off = el('button', null, 'Turn codes off');
      off.type = 'button';
      off.onclick = async () => {
        try {
          state = await api.codeClear({ password: pw.value, code: code.value });
          paintAccount();
          $('a-msg').textContent = 'Codes are off.';
        } catch (e) {
          $('a-msg').textContent = err(e);
        }
      };
      box.append(el('div', 'row'));
      box.lastChild.append(off);
    } else {
      box.append(
        el(
          'p',
          null,
          'Add an authenticator app code to sign-in and to every install. Confirm with your password first.',
        ),
        pw,
      );
      const on = el('button', null, 'Set up codes');
      on.type = 'button';
      on.onclick = async () => {
        try {
          const r = await api.codeStart({ password: pw.value });
          box.replaceChildren(
            el('p', null, 'In your authenticator app, add an account with this key (time-based, 6 digits):'),
            el('p', null, r.secret),
            el('p', 'muted', 'Then type the code it shows:'),
          );
          const c2 = el('input');
          c2.setAttribute('inputmode', 'numeric');
          c2.setAttribute('aria-label', 'Code from your authenticator app');
          c2.autocomplete = 'one-time-code';
          c2.maxLength = 6;
          box.append(c2);
          const ok = el('button', 'go', 'Turn codes on');
          ok.type = 'button';
          ok.onclick = async () => {
            try {
              state = await api.codeSet(c2.value);
              paintAccount();
              $('a-msg').textContent = 'Codes are on.';
            } catch (e) {
              $('a-msg').textContent = err(e);
            }
          };
          box.append(el('div', 'row'));
          box.lastChild.append(ok);
        } catch (e) {
          $('a-msg').textContent = err(e);
        }
      };
      box.append(el('div', 'row'));
      box.lastChild.append(on);
    }
    try {
      const a = await api.audit();
      const ol = $('a-audit');
      ol.replaceChildren();
      for (const x of a.audit.slice().reverse())
        ol.append(
          el('li', null, when(x.at) + ': ' + x.event + (x.to ? ' ' + x.to : '') + (x.ip ? ' from ' + x.ip : '')),
        );
    } catch {
      /* the list is optional */
    }
  }
  $('b-account').onclick = () => {
    $('a-msg').textContent = '';
    paintAccount();
    $('d-account').showModal();
  };
  $('p-change').onclick = async () => {
    const body = { password: $('p-old').value, code: $('p-code').value, newPassword: $('p-new').value };
    if (body.newPassword !== $('p-again').value) {
      $('a-msg').textContent = 'The two new passwords are not the same.';
      return;
    }
    try {
      state = await api.password(body);
      for (const id of ['p-old', 'p-code', 'p-new', 'p-again']) $(id).value = '';
      $('a-msg').textContent = 'Password changed. Every other sign-in has been signed out.';
    } catch (e) {
      $('a-msg').textContent = err(e);
    }
  };
  // ----- Models: add one to the library -----
  function paintModels() {
    const m = state.models || { categories: [], count: 0 };
    $('m-where').textContent =
      'Your library has ' +
      m.count +
      (m.count === 1 ? ' model' : ' models') +
      '. ' +
      (tauri ? 'Its files are in your project folder.' : 'Its files are on the server in ' + m.folder + '.');
    const sel = $('m-cat');
    sel.replaceChildren();
    for (const c of m.categories) {
      const o = el('option', null, c.name);
      o.value = c.id;
      sel.append(o);
    }
    $('m-open').hidden = !tauri;
    restoreForm();
  }
  // The three views of a figure's art.
  const VIEWS = ['front', 'side', 'back'];
  // The largest model file taken, in bytes.
  const MOST_BYTES = 200 * 1024 * 1024;
  // What the Make buttons produced for the Original now picked: { original (rigged), pc, phone }, each a file's bytes.
  let made = {};
  // The art a made shape came from, kept so the new model has its art views for the checks: { front, side, back }, and
  // whether its side view shows the figure's right side.
  let madeArt = {};
  let madeSideRight = false;
  // Forgets everything made, as when another Original is picked.
  function dropMade() {
    made = {};
    madeArt = {};
    $('m-made').textContent = '';
    $('m-rigged').hidden = true;
    $('m-painted').hidden = true;
  }
  // Returns the bytes to use for one version: the file picked (or the rigged one for an Original), else the made one.
  async function versionBytes(slot) {
    if (slot === 'original' && made.original) return made.original;
    const f = $('m-' + slot).files[0];
    if (!f) return made[slot] || null;
    if (f.size > MOST_BYTES) throw new Error(f.name + ' is over 200 MB');
    return new Uint8Array(await f.arrayBuffer());
  }
  // Returns one art picture's bytes with a flat background cleared, noting that in `notes` (ground.js).
  const artBytes = (f, view, notes) =>
    window.A3DGround ? window.A3DGround.read(f, view, notes) : f.arrayBuffer().then((b) => new Uint8Array(b));
  // Runs one Make button with every button of the form held, and says what went wrong if it fails. Returns what the
  // work returned, or null when it failed.
  async function making(work) {
    const buttons = [...$('m-form').querySelectorAll('button, input, select')];
    for (const b of buttons) b.disabled = true;
    const stop = clock('m-clock');
    try {
      const bytes = await versionBytes('original');
      if (!bytes) throw new Error('Pick the Original file first.');
      return await work(bytes);
    } catch (e) {
      $('m-made').textContent = err(e);
      return null;
    } finally {
      stop();
      for (const b of buttons) b.disabled = heldByAll(b);
    }
  }
  // Shows how long a job has run, each second, in the given element; returns the function that stops it. When the
  // window is in the background as the job ends, its title says so until the person comes back.
  function clock(id) {
    const start = Date.now();
    const tick = () => {
      const s = Math.round((Date.now() - start) / 1000);
      $(id).textContent = 'Running for ' + Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0');
    };
    tick();
    const timer = setInterval(tick, 1000);
    return () => {
      clearInterval(timer);
      $(id).textContent = '';
      if (document.hidden) {
        document.title = 'Finished: Amazing3D';
        document.addEventListener('visibilitychange', () => (document.title = 'Amazing3D'), { once: true });
      }
    };
  }
  // Cuts the PC and Phone versions from the Original in a worker and says what each came to.
  function makeTiers(bytes) {
    $('m-made').textContent = 'Making the PC and Phone versions...';
    delete made.pc;
    delete made.phone;
    const said = [];
    const count = (n) => n.toLocaleString();
    // how the face came through, in words
    const FACES = {
      same: ', the face as built',
      thinned: ', the face lightly thinned: look at it close up',
      rough: ', cut harder than usual to fit, any face kept as built: look it over before you use it',
      none: '',
    };
    return new Promise((resolve, reject) => {
      const worker = new Worker('/app/shell/tiers-worker.js', { type: 'module' });
      worker.onerror = () => {
        worker.terminate();
        reject(new Error('The versions could not be made: the maker did not start.'));
      };
      worker.onmessage = (ev) => {
        const { version, made: got, error, done } = ev.data;
        if (done) {
          worker.terminate();
          resolve();
          return;
        }
        const name = version === 'pc' ? 'PC' : 'Phone';
        if (got) {
          made[version] = got.bytes;
          $('m-' + version).value = '';
          said.push(name + ': ' + count(got.after) + ' of ' + count(got.before) + ' triangles' + FACES[got.face] + '.');
        } else said.push(name + ' not made: ' + error);
        $('m-made').textContent = said.join(' ');
      };
      worker.postMessage({ bytes, kind: $('m-shape').value });
    });
  }
  // Shows one picture the app made, from its bytes.
  async function showPicture(id, bytes) {
    const blob = new Blob([bytes], { type: 'image/png' });
    $(id).src = await new Promise((resolve, reject) => {
      const r = new FileReader();
      r.onload = () => resolve(r.result);
      r.onerror = () => reject(r.error);
      r.readAsDataURL(blob);
    });
  }
  // An Original made here needs no file picked; the form asks for one only when there is none.
  function paintOriginal() {
    $('m-original').required = !made.original;
  }
  $('m-original').onchange = () => {
    dropMade();
    paintOriginal();
  };
  $('m-tiers').onclick = () => making(makeTiers);
  // A new file or art picked makes the last Added or Not added line old news.
  $('m-form').addEventListener('change', (ev) => {
    if (ev.target.type === 'file') $('m-msg').textContent = '';
  });
  // The largest art picture taken, in bytes.
  const MOST_ART = 30 * 1024 * 1024;
  // The art the last painting was made from, kept with the model when the painting is.
  let paintedFrom = {};
  // Whether that art's side view shows the figure's right side, as the painter found.
  let paintedSideRight = false;
  // Returns the art to paint from: the three pictures picked beside Paint it, else those the shape was made from.
  async function paintArt() {
    const picked = VIEWS.map((v) => $('m-art-' + v).files[0]);
    if (!picked.some(Boolean) && madeArt.side) return madeArt;
    const art = {};
    const notes = [];
    for (const [k, v] of VIEWS.entries()) {
      if (!picked[k]) throw new Error('Pick the ' + v + ' art first.');
      if (picked[k].size > MOST_ART) throw new Error(picked[k].name + ' is over 30 MB');
      art[v] = await artBytes(picked[k], v, notes);
    }
    if (notes.length) $('m-msg').textContent = notes.join(' ');
    return art;
  }
  // Paint it: paints the Original from the art and shows the result beside it. Returns whether a painting was made.
  async function paintStep(bytes) {
    $('m-painted').hidden = true;
    paintedFrom = await paintArt();
    $('m-made').textContent = 'Painting. This takes a minute or more; the studio stays usable...';
    for (const v of VIEWS) await api.paintArt(v, paintedFrom[v]);
    const r = await api.paint(bytes);
    $('m-made').textContent = r.said;
    if (!r.painted) return false;
    paintedSideRight = r.sideRight;
    for (const v of [...VIEWS, 'corner']) await showPicture('m-p-' + v, await api.paintFile(v + '.png'));
    $('m-painted').hidden = false;
    return true;
  }
  // Makes the painted model the Original. Returns true once it is; throws, changing nothing, when it cannot be read.
  async function keepPaint() {
    // the PC and Phone versions made before have no paint, so they are made again
    made = { original: new Uint8Array(await api.paintFile('painted.glb')) };
    madeArt = paintedFrom;
    madeSideRight = paintedSideRight;
    $('m-painted').hidden = true;
    $('m-made').textContent = 'The painted model is now the Original. Next: Rig it, or Make PC and Phone.';
    return true;
  }
  $('m-paint').onclick = () => making(paintStep);
  $('m-paint-keep').onclick = () => (keeping = making(keepPaint));
  $('m-paint-drop').onclick = () => {
    $('m-painted').hidden = true;
    $('m-made').textContent = 'Left as it was.';
  };
  // Rig it: gives the Original a skeleton and shows it at rest and posed. Returns whether it was rigged.
  async function rigStep(bytes) {
    $('m-rigged').hidden = true;
    $('m-made').textContent = 'Rigging. This takes from one to twenty minutes; the studio stays usable...';
    const r = await api.rig(bytes);
    $('m-made').textContent = r.said;
    if (!r.rigged) return false;
    await showPicture('m-rest', await api.rigFile('rest.png'));
    await showPicture('m-posed', await api.rigFile('posed.png'));
    $('m-rigged').hidden = false;
    return true;
  }
  // Makes the rigged model the Original. Returns true once it is; throws, changing nothing, when it cannot be read.
  async function keepRig() {
    // the art stays: rigging does not change which pictures the model is checked against
    made = { original: new Uint8Array(await api.rigFile('rigged.glb')) };
    $('m-rigged').hidden = true;
    $('m-made').textContent = 'The rigged model is now the Original. Next: Make PC and Phone.';
    return true;
  }
  $('m-rig').onclick = () => making(rigStep);
  $('m-keep').onclick = () => (keeping = making(keepRig));
  $('m-drop').onclick = () => {
    $('m-rigged').hidden = true;
    $('m-made').textContent = 'Left as it was.';
  };

  // ----- Models: make one from its art (desktop) -----
  // How often a running job is asked how far it is, in milliseconds.
  const ASK_EVERY = 3000;
  // Whether a shape job of this window is running: the form keeps its shape until it ends.
  let shaping = false;
  // Whether shape tools an older app set up have been checked in this window, so the check runs once.
  let rechecked = false;
  // Shows whether shapes can be made on this computer, and what is needed first. Hidden where they never can be.
  async function paintShape() {
    if (!api.shape || shaping) return;
    const s = await api.shape();
    $('sh').hidden = !s.supported;
    if (!s.supported) return;
    const ready = s.ready && s.cardFits && tools && tools.ready;
    // tools an older app set up are checked first, fetching nothing, so an update does not ask for them again
    if (s.recheck && !ready && !rechecked && api.shapeRecheck) {
      rechecked = true;
      $('sh-setup-row').hidden = true;
      $('sh-tools').textContent = 'Checking the shape tools you already have. Nothing is downloaded...';
      await api.shapeRecheck().catch(() => null);
      return paintShape();
    }
    $('sh-body').hidden = !ready;
    $('sh-setup-row').hidden = ready || !s.cardFits || !(tools && tools.ready);
    $('sh-tools').textContent = !s.cardFits
      ? 'Making a shape needs an NVIDIA graphics card with at least 8 GB of memory' +
        (s.card ? '; this computer has ' + s.card + '.' : ', and none was found here.')
      : !(tools && tools.ready)
        ? 'Set up the model tools first (Checks, below).'
        : ready
          ? 'Made on this computer with ' + s.card + '. Your art is not sent anywhere.'
          : 'This needs the shape tools: about 13 GB, in ' +
            s.folder +
            ' unless you name another folder, with 22 GB free to set them up. ' +
            offerRoom(s) +
            'Each file is checked against its fingerprint. If it is stopped, it goes on from there next time.';
  }
  // When the drive the shape tools would go on is short of room, offers a folder on a roomier one in the empty box, for
  // the person to take, change or clear. Returns the sentence that says so.
  function offerRoom(s) {
    if (!s.room || !s.room.better) return '';
    const { drive, free } = s.room.better;
    const box = $('sh-folder');
    if (!box.value && !box.dataset.offered) box.value = drive + 'Amazing3D';
    box.dataset.offered = '1';
    return (
      'That drive has ' +
      s.room.free +
      ' GB free and ' +
      drive +
      ' has ' +
      free +
      ' GB, so a folder there is filled in. '
    );
  }
  // Whether Stop was pressed during the job that runs now, so a Stop pressed while the art is still being sent ends it
  // before the shape is started.
  let stopAsked = false;
  // Runs one shape job with the form held and Stop shown, telling the person how far it is. Each look for progress
  // waits for the one before it to answer, so slow answers never pile up.
  async function shapeJob(work) {
    const held = [...$('m-form').querySelectorAll('button, input, select')].filter((b) => b.id !== 'sh-stop');
    for (const b of held) b.disabled = true;
    shaping = true;
    stopAsked = false;
    $('sh-stop').hidden = false;
    $('sh-stop').disabled = false;
    let ask;
    const look = async () => {
      try {
        const progress = await api.shapeProgress();
        if (shaping && progress) $('sh-said').textContent = progress + '...';
      } catch {
        /* the next look tries again */
      }
      if (shaping) ask = setTimeout(look, ASK_EVERY);
    };
    ask = setTimeout(look, ASK_EVERY);
    const stop = clock('sh-clock');
    try {
      return await work();
    } catch (e) {
      $('sh-said').textContent = err(e);
      return null;
    } finally {
      stop();
      clearTimeout(ask);
      shaping = false;
      for (const b of held) b.disabled = heldByAll(b);
      $('sh-stop').hidden = true;
    }
  }
  $('sh-setup').onclick = async () => {
    const ok = await shapeJob(async () => {
      $('sh-said').textContent = 'Setting up the shape tools...';
      return api.shapeSetup($('sh-folder').value.trim());
    });
    if (ok) $('sh-said').textContent = 'The shape tools are set up.';
    await paintShape();
  };
  $('sh-stop').onclick = async () => {
    $('sh-stop').disabled = true;
    stopAsked = true;
    $('sh-said').textContent = 'Stopping...';
    try {
      await api.shapeStop();
    } catch {
      // nothing is running yet (the art is still being sent): the job sees stopAsked before it starts
    }
  };
  // Make the model: sends the art and makes the shape, then shows it laid over each view. Returns the art and which
  // side the side view shows when a shape was made, else null.
  async function shapeStep() {
    $('sh-made').hidden = true;
    const art = {};
    const notes = [];
    for (const v of VIEWS) {
      const f = $('sh-' + v).files[0];
      if (!f) throw new Error('Pick the ' + v + ' view first.');
      if (f.size > MOST_ART) throw new Error(f.name + ' is over 30 MB');
      art[v] = await artBytes(f, v, notes);
    }
    const height = Number($('sh-height').value);
    if (!(height >= 0.1 && height <= 20)) throw new Error('The height is 0.1 to 20 metres.');
    $('sh-said').textContent = (notes.length ? notes.join(' ') + ' ' : '') + 'Starting. This takes several minutes...';
    for (const v of VIEWS) await api.shapeArt(v, art[v]);
    if (stopAsked) throw new Error('Stopped before the shape was started.');
    const r = await api.shapeMake(height);
    $('sh-said').textContent = r.said;
    if (!r.made) return null;
    for (const v of VIEWS) await showPicture('sh-p-' + v, await api.shapeFile(v + '.png'));
    $('sh-keep').onclick = () => (keeping = keepShape(art, r.sideRight));
    $('sh-made').hidden = false;
    return { art, sideRight: r.sideRight };
  }
  $('sh-make').onclick = () => shapeJob(shapeStep);
  // Makes the shape the Original and remembers its art for the checks. Returns true once it is, or null when it could
  // not be read; the form is then left as it was.
  async function keepShape(art, sideRight) {
    try {
      const bytes = new Uint8Array(await api.shapeFile('shape.glb'));
      dropMade();
      $('m-original').value = '';
      made = { original: bytes };
      madeArt = art;
      madeSideRight = sideRight;
      paintOriginal();
      $('sh-made').hidden = true;
      $('sh-said').textContent = 'The shape is now the Original. Next: Paint it.';
      return true;
    } catch (e) {
      $('sh-said').textContent = err(e);
      return null;
    }
  }
  $('sh-drop').onclick = () => {
    $('sh-made').hidden = true;
    $('sh-said').textContent = 'Left. Your art is still picked: Make the model tries again.';
  };
  $('b-models').onclick = () => {
    $('m-msg').textContent = '';
    paintModels();
    $('d-models').showModal();
    paintChecks()
      .then(paintShape)
      .catch((e) => {
        $('mc-msg').textContent = err(e);
      });
  };
  // The studio is told it runs in the app (same origin only), so its Fit to Art and Queue offer this Models window,
  // and asking for it opens it.
  const studio = $('studio');
  const tellStudio = () => studio.contentWindow && studio.contentWindow.postMessage({ a3d: 'app' }, location.origin);
  studio.addEventListener('load', tellStudio);
  tellStudio();
  window.addEventListener('message', (ev) => {
    if (ev.source !== studio.contentWindow || ev.origin !== location.origin || !ev.data) return;
    if (ev.data.a3d === 'open-models' && !$('d-models').open) $('b-models').onclick();
  });
  $('m-open').onclick = async () => {
    try {
      await api.openProject();
    } catch (e) {
      $('m-msg').textContent = err(e);
    }
  };
  // Adds the model in the form to the library with its three versions and, for one made from art, its art views.
  // Returns the new entry's id. Throws when it was not added.
  async function addToLibrary() {
    const slots = [];
    for (const slot of ['original', 'pc', 'phone']) {
      const bytes = await versionBytes(slot);
      if (!bytes) throw new Error('pick or make the ' + (slot === 'pc' ? 'PC' : 'Phone') + ' version first.');
      slots.push(slot);
      $('m-msg').textContent = 'Sending the ' + slot + ' version...';
      await api.upload(slot, bytes);
    }
    $('m-msg').textContent = 'Adding to the library...';
    const r = await api.addModel({
      name: $('m-name').value,
      category: $('m-cat').value,
      kind: $('m-kind').value,
      slots,
    });
    state = Object.assign(state, r.models ? { models: r.models } : {});
    await refresh();
    paintModels();
    // the model is in the library now: whatever follows, the form is cleared so Add is not pressed twice
    const name = (r.added && r.added.name) || 'the model';
    let artSaid = '';
    // a model made from art keeps that art as its views, so its checks can run at once
    if (r.added && r.added.id && madeArt.side) {
      try {
        for (const v of Object.keys(madeArt)) await api.art(r.added.id, v, madeArt[v]);
        await api.artSide(r.added.id, madeSideRight);
      } catch (e) {
        artSaid = ' Its art views were not kept (' + err(e) + '): give them in Checks below.';
      }
    }
    $('m-form').reset();
    restoreForm();
    dropMade();
    paintOriginal();
    $('m-msg').textContent = 'Added ' + name + '. The studio is reloading to show it.' + artSaid;
    $('studio').contentWindow.location.reload();
    // the new model joins the Checks list at once
    await paintChecks().catch((e) => {
      $('mc-msg').textContent = err(e);
    });
    return r.added && r.added.id;
  }
  $('m-form').onsubmit = async (ev) => {
    ev.preventDefault();
    const btn = $('m-add');
    btn.disabled = true;
    try {
      await addToLibrary();
    } catch (e) {
      $('m-msg').textContent = 'Not added: ' + err(e);
    } finally {
      btn.disabled = false;
    }
  };

  // ----- Models: Make it all, from the art to a model in the library with its checks run -----
  // The keeping a Keep button started last, so Make it all can wait for the new Original before the next step.
  let keeping = Promise.resolve();
  // Waits for the person to press Keep or Leave on a result, when they asked to look after each step; otherwise keeps
  // it at once. The Keep button's own handler does the keeping, so this only waits for it to finish. Returns true when
  // the result is the new Original, false when it was left, and null when keeping it failed.
  function review(keepId, dropId, keep) {
    if (!$('sh-look').checked) return keep();
    return new Promise((resolve) => {
      const kept = () => {
        $(dropId).removeEventListener('click', left);
        // the button's own handler runs first; the next step waits until it has made the new Original
        setTimeout(() => resolve(keeping), 0);
      };
      const left = () => {
        $(keepId).removeEventListener('click', kept);
        resolve(false);
      };
      $(keepId).addEventListener('click', kept, { once: true });
      $(dropId).addEventListener('click', left, { once: true });
    });
  }
  // Waits until no shape job or Make button is running.
  async function idle() {
    while (shaping || $('m-tiers').disabled) await new Promise((r) => setTimeout(r, 50));
  }
  // What the checks panel says when Make it all stopped before a model was added.
  const NO_CHECKS =
    'Make it all stopped before a model was added, so there are no checks to show. Pick a model above to see its last results.';
  // Whether Make it all is running: its own button stays off between its steps, so a second run cannot start on top.
  let allRunning = false;
  // Whether a button stays off when a step ends: Make it all's own, while it runs.
  function heldByAll(b) {
    return allRunning && b.id === 'sh-all';
  }
  // Runs every step in order from the art picked in Make the model: the shape, Paint it, Rig it for a figure, the PC
  // and Phone versions, Add to the library and the checks. Stops at the first step that fails or is left, and says
  // which steps ran.
  async function makeItAll() {
    if (allRunning) return;
    const done = [];
    // why the figure was not rigged, kept for the last line, as the steps after it write over the line under Rig it
    let unrigged = '';
    const say = (t) => ($('sh-said').textContent = t);
    // the checks panel never keeps an older model's results under a run that added nothing
    const stopped = (why) => {
      $('mc-when').textContent = NO_CHECKS;
      say((done.length ? 'Done: ' + done.join(', ') + '.' + unrigged + ' ' : '') + 'Stopped at ' + why);
    };
    if (!$('m-name').value.trim()) return say('Give the model a name first (Name, above).');
    $('mc-list').replaceChildren();
    $('mc-when').textContent = "Make it all is running: the new model's checks show here once it is in the library.";
    allRunning = true;
    $('sh-all').disabled = true;
    try {
      const shape = await shapeJob(shapeStep);
      // the step's own words say why it stopped; the last line keeps them, as it writes over the same line
      if (!shape) return stopped('the shape: ' + $('sh-said').textContent);
      // a result that could not be kept stops here: going on would use the Original from before it
      let kept = await review('sh-keep', 'sh-drop', () => keepShape(shape.art, shape.sideRight));
      if (!kept) return stopped('the shape: ' + (kept === null ? $('sh-said').textContent : 'left.'));
      await idle();
      done.push('shape');
      if (!$('m-paint-row').hidden) {
        if (!(await making(paintStep))) return stopped('Paint it: ' + $('m-made').textContent);
        kept = await review('m-paint-keep', 'm-paint-drop', () => making(keepPaint));
        if (!kept) return stopped('Paint it: ' + (kept === null ? $('m-made').textContent : 'left.'));
        await idle();
        done.push('painted');
      }
      if (!$('m-rig').hidden && $('m-shape').value === 'figure') {
        // a figure that cannot be rigged (not standing, say) still goes on, unrigged
        if (!(await making(rigStep))) unrigged = ' Not rigged: ' + $('m-made').textContent;
        else {
          kept = await review('m-keep', 'm-drop', () => making(keepRig));
          if (kept === null) return stopped('Rig it: ' + $('m-made').textContent);
          if (kept) done.push('rigged');
          else unrigged = ' Not rigged: the rig was left.';
        }
        await idle();
      }
      await making(makeTiers);
      if (!made.pc || !made.phone) return stopped('Make PC and Phone: the reason is under it.');
      done.push('PC and Phone made');
      let id;
      try {
        id = await addToLibrary();
      } catch (e) {
        $('m-msg').textContent = 'Not added: ' + err(e);
        return stopped('Add to the library.');
      }
      done.push('added');
      if (!id) return say('Done: ' + done.join(', ') + '.' + unrigged);
      $('mc-model').value = id;
      const said = await runChecks();
      done.push('checks run');
      say('Done: ' + done.join(', ') + '.' + unrigged + ' ' + said + ' Its results are in Checks, below.');
    } finally {
      allRunning = false;
      $('sh-all').disabled = false;
    }
  }
  $('sh-all').onclick = makeItAll;

  // ----- Models: files dropped anywhere on the window, and the form remembered -----
  // Which art view a picture's name points to, or null.
  function viewOf(name) {
    const n = name.toLowerCase();
    if (/front/.test(n)) return 'front';
    if (/back|rear/.test(n)) return 'back';
    if (/side|left|right|profile/.test(n)) return 'side';
    return null;
  }
  // Puts one file in a file box, as if it had been picked there.
  function putFile(id, file) {
    const t = new DataTransfer();
    t.items.add(file);
    $(id).files = t.files;
    $(id).dispatchEvent(new Event('change', { bubbles: true }));
  }
  // The art boxes a drop fills: those of the part of the window it lands on, else the first part showing.
  function artPrefix(target) {
    const near = target.closest && target.closest('#sh, #m-make, #mc');
    if (near) return { sh: 'sh-', 'm-make': 'm-art-', mc: 'mc-' }[near.id];
    if (!$('sh').hidden && !$('sh-body').hidden) return 'sh-';
    if (!$('m-paint-row').hidden) return 'm-art-';
    return 'mc-';
  }
  // The Models window, which takes files dropped anywhere on it.
  const dropZone = $('d-models');
  dropZone.addEventListener('dragover', (ev) => {
    if (ev.target.type === 'file') return;
    ev.preventDefault();
    dropZone.classList.add('dropping');
  });
  dropZone.addEventListener('dragleave', (ev) => {
    if (ev.target === dropZone) dropZone.classList.remove('dropping');
  });
  dropZone.addEventListener('drop', (ev) => {
    dropZone.classList.remove('dropping');
    // a file box takes its own drop as usual
    if (ev.target.type === 'file') return;
    ev.preventDefault();
    const prefix = artPrefix(ev.target);
    const put = [];
    const left = [];
    for (const f of ev.dataTransfer.files) {
      const view = viewOf(f.name);
      if (/\.glb$/i.test(f.name) && !$('m-original').disabled) {
        putFile('m-original', f);
        put.push(f.name + ' as the Original');
      } else if (/\.png$/i.test(f.name) && view && !$(prefix + view).disabled) {
        putFile(prefix + view, f);
        put.push(f.name + ' as the ' + view + ' view');
      } else left.push(f.name);
    }
    const where = { 'sh-': 'sh-said', 'mc-': 'mc-msg' }[prefix] || 'm-made';
    $(where).textContent =
      (put.length ? 'Put ' + put.join(', ') + '.' : '') +
      (left.length ? ' Not placed: ' + left.join(', ') + ' (name a picture front, side or back).' : '');
  });
  // The form choices kept for next time on this computer: the height, what the model is and its category.
  const KEPT = ['sh-height', 'm-shape', 'm-cat'];
  // Where those choices are kept.
  const KEPT_KEY = 'a3d-models-form';
  // Puts the kept choices back in the form.
  function restoreForm() {
    let kept = {};
    try {
      kept = JSON.parse(localStorage.getItem(KEPT_KEY) || '{}');
    } catch {
      /* nothing kept */
    }
    for (const id of KEPT) {
      const box = $(id);
      const ok = box.tagName !== 'SELECT' || [...box.options].some((o) => o.value === kept[id]);
      if (kept[id] != null && ok) box.value = kept[id];
    }
  }
  for (const id of KEPT)
    $(id).addEventListener('change', () => {
      try {
        localStorage.setItem(KEPT_KEY, JSON.stringify(Object.fromEntries(KEPT.map((k) => [k, $(k).value]))));
      } catch {
        /* private mode: not kept */
      }
    });

  // ----- Models: checks against the art, and done -----
  // What each verdict reads as: a word beside its mark, never colour alone.
  // Paints one model's check results (results.js).
  const paintResults = window.A3DResults.mount({ $, el, when, api, err, models: () => state.models });
  let tools = null;
  // Whether the checks are running now: the model list and its controls stay held until they end, also when the
  // Models window is closed and opened again.
  let checking = false;
  // The checks panel's controls that change which model or art the checks see.
  const CHECK_HELD = [
    'mc-model',
    'mc-run',
    'mc-done',
    'mc-undone',
    'mc-sideright',
    'mc-front',
    'mc-side',
    'mc-back',
    'mc-setup',
  ];
  // Shows whether the model tools are set up, the model list and the chosen model's last results.
  async function paintChecks() {
    $('mc-msg').textContent = '';
    if (!api.tools) {
      $('mc-tools').textContent =
        'Model checks run in the desktop app: it checks each model against its art before it can be marked done.';
      $('mc-setup-row').hidden = true;
      $('mc-body').hidden = true;
      return;
    }
    tools = await api.tools();
    $('mc-tools').textContent = !tools.supported
      ? 'Model checks are not offered on this system yet.'
      : tools.ready
        ? 'Model tools are set up (Python ' +
          tools.python +
          ', Blender ' +
          tools.bpy +
          '), set up ' +
          when(tools.setUpAt) +
          ', in ' +
          tools.folder +
          '.'
        : 'Model checks need the model tools: Python ' +
          tools.python +
          ' with Blender ' +
          tools.bpy +
          ' and a few libraries, about 1.2 GB, in ' +
          tools.folder +
          ' unless you name another folder. Set up installs them once, each file checked against its fingerprint.';
    // stays offered once set up, to move the tools to another folder or set them up again
    $('mc-setup-row').hidden = !tools.supported;
    $('m-rig').hidden = !tools.ready;
    $('m-paint-row').hidden = !tools.ready;
    $('mc-setup').textContent = tools.ready ? 'Set up again' : 'Set up model tools';
    $('mc-body').hidden = !tools.ready;
    const sel = $('mc-model');
    const was = sel.value;
    sel.replaceChildren();
    for (const it of (state.models && state.models.items) || []) {
      const o = el('option', null, it.name + (it.done ? ' (done)' : ''));
      o.value = it.id;
      sel.append(o);
    }
    if (was && [...sel.options].some((o) => o.value === was)) sel.value = was;
    // with no model there is nothing to give art to, run or mark done
    const none = !sel.value;
    for (const b of ['mc-run', 'mc-done', 'mc-sideright', 'mc-front', 'mc-side', 'mc-back']) $(b).disabled = none;
    if (checking) {
      for (const b of CHECK_HELD) $(b).disabled = true;
      return;
    }
    if (none) {
      $('mc-list').replaceChildren();
      $('mc-undone').hidden = true;
      $('mc-when').textContent = 'Add a model above first.';
    }
    if (tools.ready && sel.value) paintResults(await api.checks(sel.value), sel.value);
  }
  // Shows one model's check results: each verdict in words, what it said, and its pictures. Results for a model that
  // is no longer the chosen one (an answer that came late) are left unshown.
  $('mc-setup').onclick = async () => {
    const b = $('mc-setup');
    b.disabled = true;
    $('mc-msg').textContent = 'Setting up the model tools. This downloads about 1.2 GB and takes several minutes...';
    try {
      await api.toolsSetup($('mc-python').value.trim(), $('mc-folder').value.trim());
      await paintChecks();
      await paintShape();
      $('mc-msg').textContent = 'Model tools are set up.';
    } catch (e) {
      $('mc-msg').textContent = 'Not set up: ' + err(e);
    } finally {
      b.disabled = false;
    }
  };
  $('mc-model').onchange = async () => {
    try {
      const id = $('mc-model').value;
      paintResults(await api.checks(id), id);
    } catch (e) {
      $('mc-msg').textContent = err(e);
    }
  };
  for (const view of ['front', 'side', 'back'])
    $('mc-' + view).onchange = async (ev) => {
      const f = ev.target.files[0];
      if (!f) return;
      try {
        if (f.size > MOST_ART) throw new Error(f.name + ' is over 30 MB');
        const id = $('mc-model').value;
        const notes = [];
        paintResults(await api.art(id, view, await artBytes(f, view, notes)), id);
        $('mc-msg').textContent = 'Kept the ' + view + ' view.' + (notes.length ? ' ' + notes.join(' ') : '');
      } catch (e) {
        $('mc-msg').textContent = 'Not kept: ' + err(e);
      }
      ev.target.value = '';
    };
  $('mc-sideright').onchange = async (ev) => {
    try {
      const id = $('mc-model').value;
      paintResults(await api.artSide(id, ev.target.checked), id);
    } catch (e) {
      $('mc-msg').textContent = err(e);
    }
  };
  // Runs every check on the chosen model and draws the panel again. Returns what to tell the person.
  async function runChecks() {
    const id = $('mc-model').value;
    checking = true;
    for (const b of CHECK_HELD) $(b).disabled = true;
    $('mc-msg').textContent = 'Running the checks. Each takes up to a few minutes...';
    let said = 'Checks finished.';
    try {
      await api.checksRun(id);
    } catch (e) {
      said = 'Checks did not run: ' + err(e);
    }
    checking = false;
    for (const b of CHECK_HELD) $(b).disabled = false;
    // the panel is drawn again for the model now chosen, then says how the run went
    await paintChecks().catch(() => {});
    $('mc-msg').textContent = said;
    return said;
  }
  $('mc-run').onclick = runChecks;
  // Marks the chosen model done (refused unless its checks are clear) or not done.
  async function setDone(done) {
    try {
      await api.done($('mc-model').value, done);
      await refresh();
      await paintChecks();
      $('mc-msg').textContent = done ? 'Marked done.' : 'No longer marked done.';
    } catch (e) {
      $('mc-msg').textContent = 'Not marked done: ' + err(e);
    }
  }
  $('mc-done').onclick = () => setDone(true);
  $('mc-undone').onclick = () => setDone(false);

  $('a-logout').onclick = async () => {
    try {
      await api.logout();
    } finally {
      location.href = '/';
    }
  };

  for (const b of document.querySelectorAll('[data-close]')) b.onclick = () => b.closest('dialog').close();

  refresh().catch((e) => {
    $('ver').textContent = err(e);
  });
  setInterval(() => refresh().catch(() => {}), 10 * 60 * 1000);
})();
