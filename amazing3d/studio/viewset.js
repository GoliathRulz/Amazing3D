// harness/amazing3d/studio/viewset.js - GENERATED: the image set: its sheets, the prompt to paste into your own AI, the
// sheet check.
// Never edit by hand: a new kit release brings a new copy (harness/amazing3d/STUDIO-GUIDE.md).
/*
 * studio/viewset.js - THE IMAGE SET Amazing3D asks for up front: clear instructions and a clear
 * prompt that anyone can paste into their own AI.
 *
 * The seven views are the Rig Kit's own (tools/views.mjs --seven): front, side and back on one sheet, the four
 * three-quarters on a second. Each sheet is one picture with its views left to right in a fixed order on a flat green
 * (or magenta) key, so the order IS the label: the build machine cuts a sheet into its views by that order (the kit's
 * key.py --split), and the engine knows each view by its sheet and place, never by words painted on the picture (the
 * prompts ban words, as the kit's do). Top and bottom, and the clothes-off base body, are optional sheets of the same
 * kind.
 *
 * The person's own AI paints the sheets, so Amazing3D spends nothing on pictures: a job with both required sheets needs
 * no paid picture on the build machine (server/amazing3d-jobs.js estimateFor). No picture is made from words here.
 *
 * One file for the page (window.A3DViewSet), the server and the build machine (require), and the kit: pure data and two
 * pure pixel readers, no network, no storage, no markup. Held by tools/verify-amazing3d-jobs.mjs and check:amazing3d.
 * Flow: the page shows each sheet's prompt; the person's own AI paints it; the readers here check its key colour and
 * its views.
 * Works with: amazing3d-picture.js (the panel), server/amazing3d-jobs.js (the job) and the build machine's worker,
 * which cuts the sheets.
 */
(function (root, make) {
  const api = make();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.A3DViewSet = api;
})(typeof window !== 'undefined' ? window : globalThis, function () {
  'use strict';
  // the neutral pose every sheet is painted in (tools/amazing3d-recipes.json `pose`, the kit's --pose)
  const POSE = 'standing upright in a neutral pose facing the viewer, arms held out about 45 degrees from the body, legs clearly apart, hands open and empty, nothing held or carried';
  const KEYS = Object.freeze({ green: 'green (#00FF00)', magenta: 'magenta (#FF00FF)' });
  const BARE_FILL = '[a female character: a plain, modest sporty bikini; a male character: plain swim trunks]';
  const tail = (key) => ' Even studio lighting, no shadows on the ground, a perfectly flat, uniform, solid pure chroma-key ' + KEYS[key] +
    ' background edge to edge, orthographic-looking camera at chest height, every figure the same height and the whole body head to feet. Suitable for all ages. No words, letters or logos anywhere.';
  const bareLine = 'BASE BODY for the 3D modeller: the same character with ALL clothing, glasses, jewellery, bags and props taken off; it wears only ' + BARE_FILL + '. Keep the body, colours, markings and face exactly.';

  /** The prompt for a sheet, ready to paste (the kit's own wording, tools/views.mjs SHEET and QUARTER). Pure. */
  function prompt(sheet, key) {
    const k = KEYS[key] ? key : 'green';
    const bare = /^bare-/.test(sheet);
    const base = sheet.replace(/^bare-/, '');
    if (base === 'turn') {
      return 'Character turnaround reference sheet for a 3D modeller, in the same rendering technique, materials and proportions as the attached image: this exact character in three views side by side with clear space between them, left to right: FRONT (square to the viewer), SIDE (exact profile, facing the left edge of the picture, one eye visible) and BACK (seen from directly behind). The same character in every view, identical in every detail of the design: species, colours and markings, face, build' +
        (bare ? '. ' + bareLine : ', every piece of clothing, every accessory and prop. Do not redesign anything; fully clothed in the same outfit as the attached image.') +
        ' Pose in all three views: ' + POSE + '.' + tail(k);
    }
    if (base === 'quarter') {
      return 'Character turnaround reference sheet for a 3D modeller: the SAME character as the attached turnaround sheet, identical in every detail of the design, in the same rendering technique, colours and pose, now in four THREE-QUARTER views side by side with clear space between them, left to right: (1) FRONT THREE-QUARTER, turned 45 degrees so the character faces the lower LEFT corner of the picture; (2) FRONT THREE-QUARTER, turned 45 degrees the other way, facing the lower RIGHT corner; (3) BACK THREE-QUARTER, seen from behind and 45 degrees to one side, the head turned away toward the upper RIGHT; (4) BACK THREE-QUARTER, the other side, the head turned away toward the upper LEFT. ' +
        (bare ? 'Wearing only what the attached sheet wears.' : 'Fully clothed in the same outfit.') + tail(k);
    }
    if (base === 'topbottom') {
      return 'Character turnaround reference sheet for a 3D modeller: the SAME character as the attached turnaround sheet, identical in every detail of the design, in the same rendering technique, colours and pose, now in two views side by side with clear space between them, left to right: (1) TOP, seen from directly above, the head toward the top edge of the picture; (2) BOTTOM, seen from directly below, the head toward the top edge of the picture, the soles of the feet nearest the viewer. ' +
        (bare ? 'Wearing only what the attached sheet wears.' : 'Fully clothed in the same outfit.') + tail(k);
    }
    return '';
  }

  // THE SHEETS, in the order they are made. `views` is left to right, the split's own names (the kit's q045 q315 q135
  // q225: where the camera stands round the character, 0 in front, 90 at its left side). `attach` says what the person
  // attaches in their AI with the prompt.
  const SHEETS = Object.freeze([
    { id: 'turn', title: 'Sheet 1: front, side and back', required: true, views: ['front', 'side', 'back'], labels: ['Front', 'Side', 'Back'], attach: 'your picture of the character' },
    { id: 'quarter', title: 'Sheet 2: the four three-quarter views', required: true, views: ['q045', 'q315', 'q135', 'q225'], labels: ['Front 3/4 left', 'Front 3/4 right', 'Back 3/4 right', 'Back 3/4 left'], attach: 'Sheet 1' },
    { id: 'topbottom', title: 'Optional: top and bottom', required: false, views: ['top', 'bottom'], labels: ['Top', 'Bottom'], attach: 'Sheet 1' },
    { id: 'bare-turn', title: 'Optional: clothes off, front, side and back', required: false, bare: true, views: ['front', 'side', 'back'], labels: ['Front', 'Side', 'Back'], attach: 'Sheet 1' },
    { id: 'bare-quarter', title: 'Optional: clothes off, the four three-quarters', required: false, bare: true, views: ['q045', 'q315', 'q135', 'q225'], labels: ['Front 3/4 left', 'Front 3/4 right', 'Back 3/4 right', 'Back 3/4 left'], attach: 'the clothes-off Sheet 1' },
  ]);
  const IDS = Object.freeze(SHEETS.map((s) => s.id));
  // the kinds that are asked for the set (a character, creature or bird; an object or a land is one picture)
  const SET_KINDS = Object.freeze(['character', 'creature', 'bird']);
  const sheet = (id) => SHEETS.find((s) => s.id === id) || null;
  /** True when a job of this kind holds every required sheet (sheets: { id: anything }). Pure. */
  function complete(kind, sheets) { return SET_KINDS.includes(kind) && SHEETS.filter((s) => s.required).every((s) => !!(sheets && sheets[s.id])); }
  /** The steps the import shows, in plain words. */
  const STEPS = Object.freeze([
    'Have any picture of the character: a drawing, a painting, a photo of a toy, a screenshot.',
    'Open your own AI image tool (Gemini, ChatGPT or another that takes a picture). Attach your picture, press Copy prompt for Sheet 1 below, paste it in and send. Save the picture it makes.',
    'For Sheet 2, attach the Sheet 1 picture it just made, copy the Sheet 2 prompt, paste it in and send. Save that picture too.',
    'Drop each picture on its sheet below. Amazing3D checks each one: the right number of figures, side by side, on a flat green background.',
    'Optional: top and bottom, and the same views with the clothes off (the base body). Fill in the [brackets] in that prompt first.',
    'If a figure in your character is green, choose Magenta for the background before you copy, so the background never matches the character.',
  ]);

  /**
   * The key colour a sheet is painted on, from its corners: 'green', 'magenta' or null (rgba: Uint8 RGBA, w by h).
   * Pure.
   */
  function keyOf(rgba, w, h) {
    let gr = 0, mg = 0;
    const pts = [[0, 0], [w - 1, 0], [0, h - 1], [w - 1, h - 1], [Math.floor(w / 2), 0], [Math.floor(w / 2), h - 1]];
    for (const [x, y] of pts) {
      const i = (y * w + x) * 4, r = rgba[i], g = rgba[i + 1], b = rgba[i + 2];
      if (g - Math.max(r, b) > 60) gr++; else if (Math.min(r, b) - g > 60) mg++;
    }
    return gr >= 4 ? 'green' : mg >= 4 ? 'magenta' : null;
  }
  /**
   * The figures standing side by side on a sheet: runs of columns holding the character, split by clear key columns.
   * A run narrower than 2% of the width is a speck, not a figure. Returns [{ from, to }] in columns. Pure.
   */
  function figures(rgba, w, h, key) {
    const lean = key === 'magenta' ? (r, g, b) => Math.min(r, b) - g : (r, g, b) => g - Math.max(r, b);
    const filled = new Array(w).fill(0);
    for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) { const i = (y * w + x) * 4; if (lean(rgba[i], rgba[i + 1], rgba[i + 2]) < 40) filled[x]++; }
    const min = Math.max(1, Math.round(h * 0.01)), out = [];
    let at = -1;
    for (let x = 0; x <= w; x++) {
      const on = x < w && filled[x] >= min;
      if (on && at < 0) at = x;
      if (!on && at >= 0) { if (x - at >= Math.max(2, w * 0.02)) { out.push({ from: at, to: x - 1 }); } at = -1; }
    }
    return out;
  }
  /** What the import says about one sheet's pixels: { ok, key, found, want, say }. Pure. */
  function checkSheet(id, rgba, w, h) {
    const s = sheet(id); if (!s) return { ok: false, say: 'Not a sheet Amazing3D knows.' };
    const key = keyOf(rgba, w, h);
    if (!key) return { ok: false, key: null, found: 0, want: s.views.length, say: 'The background is not flat green or magenta at the edges. Ask your AI again with the prompt as it is.' };
    const found = figures(rgba, w, h, key).length;
    if (found !== s.views.length) return { ok: false, key, found, want: s.views.length, say: 'It shows ' + found + (found === 1 ? ' figure' : ' figures') + ' side by side; this sheet needs ' + s.views.length + ' (' + s.labels.join(', ') + '), with clear space between them.' };
    return { ok: true, key, found, want: s.views.length, say: s.views.length + ' figures on ' + key + ': ' + s.labels.join(', ') + '.' };
  }
  return Object.freeze({ VERSION: 1, POSE, SHEETS, IDS, SET_KINDS, STEPS, BARE_FILL, sheet, complete, prompt, keyOf, figures, checkSheet });
});
