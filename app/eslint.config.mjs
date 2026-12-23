// app/eslint.config.mjs: the JavaScript lint rules for the app: ESLint's recommended rules, with the right globals for
// each part (the bar and the sign-in pages run in a browser window, the web server and the tools run in Node).
// Flow: npm run lint (in app/) reads this file and checks every .js and .mjs file it does not ignore.
// Works with: package.json (lint), .prettierignore (the same built and third-party files are left out).
import js from '@eslint/js';
import globals from 'globals';

export default [
  {
    ignores: [
      '**/node_modules/**',
      'desktop/bundle/**',
      'desktop/src-tauri/target/**',
      'desktop/src-tauri/gen/**',
      'shell/meshopt-simplifier.js',
    ],
  },
  js.configs.recommended,
  {
    files: ['shell/**/*.js', 'web/pages/**/*.js'],
    languageOptions: { ecmaVersion: 'latest', sourceType: 'script', globals: { ...globals.browser } },
  },
  {
    files: ['shell/glb.js', 'shell/tiers.js', 'shell/tiers-worker.js'],
    languageOptions: { ecmaVersion: 'latest', sourceType: 'module', globals: { ...globals.worker } },
  },
  {
    files: ['**/*.mjs'],
    languageOptions: { ecmaVersion: 'latest', sourceType: 'module', globals: { ...globals.node } },
  },
];
