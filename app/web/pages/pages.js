// app/web/pages/pages.js - sends the sign-in or setup form as JSON and goes to the studio when it is accepted.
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
    } catch (err) {
      msg.textContent = 'The server could not be reached.';
    }
  });
})();
