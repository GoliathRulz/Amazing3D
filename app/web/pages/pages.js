// app/web/pages/pages.js - sends the sign-in or setup form as JSON and goes to the studio when it is accepted.
// Flow: on submit it posts the form's fields as JSON to the route the form names, shows an error in place, or opens the
// studio.
// Works with: pages/login.html and pages/setup.html, server.mjs (the setup and login routes).
(function () {
  'use strict';
  const f = document.getElementById('f');
  const msg = document.getElementById('msg');
  f.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    msg.textContent = '';
    const body = Object.fromEntries(new FormData(f));
    try {
      const res = await fetch('/app/api/' + f.dataset.kind, {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      const out = await res.json().catch(() => ({}));
      if (!res.ok) {
        msg.textContent = out.error || 'That did not work.';
        return;
      }
      location.href = '/';
    } catch {
      msg.textContent = 'The server could not be reached.';
    }
  });
})();
