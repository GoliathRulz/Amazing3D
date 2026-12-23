// app/shell/tiers-worker.js - runs the tier maker off the page, so the window stays usable while it works.
// Flow: the bar posts { bytes, kind } (kind: 'figure' or 'object'); for the PC version, then the Phone version, this
// answers { version, made } with its bytes and counts or { version, error } in plain words, and last { done: true }.
// Works with: shell.js (starts it, one for each press), tiers.js (does the work).
// It is served with a policy of its own: it may run the simplifier's WebAssembly, and it may reach nothing else.
import { LIMITS, makeTier } from './tiers.js';

self.onmessage = async (ev) => {
  const { bytes, kind } = ev.data;
  for (const version of ['pc', 'phone'])
    try {
      self.postMessage({ version, made: await makeTier(bytes, LIMITS[version][kind]) });
    } catch (e) {
      self.postMessage({ version, error: e.message || String(e) });
    }
  self.postMessage({ done: true });
};
