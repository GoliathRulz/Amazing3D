// app/shell/ai.js - the AI window of the desktop app: Claude with your own key, or Ollama or LM Studio on this
// computer. It only calls the app's own commands (ai_state, ai_save, ai_secret, ai_try, ai_ask); the app makes every
// call to the AI, so this page never holds a key and never talks to another site.
// Flow: shell.js calls mount() with its helpers; the AI button opens the window, Save and try it saves and lists the
// models, Ask sends a question with an optional picture and form.
// Works with: app/shell/shell.js (mount, api, clock), app/desktop/src-tauri/src/ai.rs (the calls), index.html (#d-ai).
(function () {
  'use strict';
  /** Wires the AI window to the app's commands, with the helpers shell.js lends it. */
  function mount({ $, api, err, clock }) {
    // ---- Your own AI (desktop): Claude with your key, or Ollama or LM Studio on this computer ----
    // The form a "form answer" fills: enough to show the model filled named fields, not prose.
    const AI_FORM = {
      type: 'object',
      properties: {
        subject: { type: 'string' },
        colours: { type: 'array', items: { type: 'string' } },
        count: { type: 'integer' },
      },
      required: ['subject', 'colours', 'count'],
      additionalProperties: false,
    };
    let aiNow = null;
    // The provider ticked in the AI window.
    const aiPicked = () => (document.querySelector('input[name="ai-p"]:checked') || {}).value || 'claude';
    // Fills the AI window from the saved settings: the provider, its address, model and whether a secret is kept.
    async function paintAi() {
      aiNow = await api.aiState();
      const p = document.querySelector('input[name="ai-p"][value="' + aiNow.provider + '"]');
      if (p) p.checked = true;
      $('ai-other').checked = !!aiNow.otherComputers;
      showAiProvider();
    }
    // Shows the address, secret and model rows for the ticked provider.
    function showAiProvider() {
      const p = aiPicked();
      const it = (aiNow && aiNow.providers[p]) || {};
      const claude = p === 'claude';
      $('ai-address').hidden = $('ai-address-l').hidden = claude;
      $('ai-address').value = it.address || '';
      $('ai-secret-l').textContent = claude ? 'Claude API key' : 'Token (if it asks for one)';
      $('ai-secret').value = '';
      $('ai-secret').placeholder = it.secret
        ? 'Saved: leave empty to keep it'
        : claude
          ? 'sk-ant-...'
          : 'Not needed unless it asks';
      $('ai-secret-clear').hidden = !it.secret;
      const sel = $('ai-model');
      sel.textContent = '';
      const want = it.model || (claude ? 'claude-opus-5-6' : '');
      if (want) sel.append(new Option(want, want, true, true));
      else sel.append(new Option('Press Save and try it to list the models', '', true, true));
      $('ai-state').textContent = '';
    }
    // Saves the form (and a typed secret), then lists the models and says how the provider stands.
    async function tryAi() {
      const p = aiPicked();
      $('ai-state').textContent = 'Trying...';
      await api.aiSave(p, $('ai-address').value, $('ai-model').value, $('ai-other').checked);
      if ($('ai-secret').value.trim()) await api.aiSecret(p, $('ai-secret').value.trim());
      $('ai-secret').value = '';
      const r = await api.aiTry();
      const keep = $('ai-model').value;
      if (r.models && r.models.length) {
        const sel = $('ai-model');
        sel.textContent = '';
        for (const m of r.models) sel.append(new Option(m, m, false, m === keep));
        if (!r.models.includes(keep)) sel.value = r.models[0];
        await api.aiSave(p, $('ai-address').value, sel.value, $('ai-other').checked);
      }
      $('ai-state').textContent = r.say;
      $('ai-state').dataset.state = r.state;
      aiNow = await api.aiState();
      $('ai-secret-clear').hidden = !aiNow.providers[p].secret;
      $('ai-secret').placeholder = aiNow.providers[p].secret
        ? 'Saved: leave empty to keep it'
        : $('ai-secret').placeholder;
    }
    // Reads a picked picture as base64 for the question.
    const pictureOf = (file) =>
      new Promise((ok, bad) => {
        const r = new FileReader();
        r.onload = () => ok(String(r.result).split(',')[1]);
        r.onerror = () => bad(new Error('The picture could not be read.'));
        r.readAsDataURL(file);
      });
    // Asks the provider in use, with the picture and form if ticked, and shows the answer and how long it took.
    async function askAi() {
      const f = $('ai-img').files[0];
      if (f && f.size > 20 * 1024 * 1024) throw new Error('Use a picture under 20 MB.');
      await api.aiSave(aiPicked(), $('ai-address').value, $('ai-model').value, $('ai-other').checked);
      const question = { text: $('ai-q').value, schema: $('ai-form').checked ? AI_FORM : null };
      if (f) Object.assign(question, { image: await pictureOf(f), image_type: f.type });
      $('ai-answer').textContent = '';
      $('ai-go').disabled = true;
      const stop = clock('ai-clock');
      let r;
      try {
        r = await api.aiAsk(question);
      } finally {
        stop();
        $('ai-go').disabled = false;
      }
      let text = r.answer;
      if (question.schema) {
        try {
          text = JSON.stringify(JSON.parse(text), null, 2);
        } catch {
          text = 'Not a form answer:\n' + text;
        }
      }
      $('ai-answer').textContent = text;
      $('ai-msg').textContent = r.model + ' answered in ' + r.seconds.toFixed(1) + ' s.';
    }
    $('b-ai').onclick = () => {
      $('d-ai').showModal();
      $('ai-msg').textContent = '';
      paintAi().catch((e) => ($('ai-msg').textContent = err(e)));
    };
    for (const r of document.querySelectorAll('input[name="ai-p"]')) r.onchange = showAiProvider;
    $('ai-try').onclick = () => tryAi().catch((e) => ($('ai-state').textContent = err(e)));
    $('ai-secret-clear').onclick = () =>
      api
        .aiSecret(aiPicked(), '')
        .then(paintAi)
        .then(() => ($('ai-msg').textContent = 'Forgotten.'))
        .catch((e) => ($('ai-msg').textContent = err(e)));
    $('ai-go').onclick = () => askAi().catch((e) => ($('ai-msg').textContent = err(e)));
  }
  window.A3DAi = { mount };
})();
