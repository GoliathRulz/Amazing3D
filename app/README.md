# The Amazing3D app

The Amazing3D studio, rules and help as an app, in two editions that share one screen (`shell/`):

| Edition | What it is | Where it runs |
|---|---|---|
| Desktop (`desktop/`) | A Tauri 2 app. Everything it shows is inside the installer and served from inside the app, so it works with no internet. Any number of windows, each remembered where you left it, for spreading the studio across screens. | Windows 10 and 11, Linux (AppImage, deb). macOS later: it needs an Apple Developer ID to install without warnings. |
| Web edition (`web/`) | A small Node.js server with no dependencies, for one owner, on your own server behind HTTPS. | Node.js 22 or newer. Install steps: [`web/INSTALL.md`](./web/INSTALL.md). |

New to it? [WALKTHROUGH.md](./WALKTHROUGH.md) takes you through every feature, step by step (also in the app:
Help, Walkthrough).

Downloads are on the [latest release](https://github.com/GoliathRulz/Amazing3D/releases/latest); the repository README
says what it holds.

## Updates

The Update button at the top shows each newer app version and rules pack, with what it changes, and installs one only
when its owner presses Install now. Nothing installs unsigned:

- **The app** is signed with the Amazing3D app key (`keys/update.pub`). The desktop app uses Tauri's updater, whose
  signature check cannot be turned off, and also checks the signed notes. The web edition checks the package's
  signature, every file against the package's own SHA256SUMS, refuses an older version, asks for the owner's password
  (and authenticator code, when set) again, then switches to the new version and keeps the old one for Roll back.
- **The rules pack** (`vX.Y.Z` releases) is checked against its signed SHA256SUMS with the rules key (`keys/rules.pub`):
  every file in the download must be listed with the right hash, and nothing else may be there. A pack with a new
  major version is never offered: it needs a new app.

Both editions look for updates once a day (a switch in Security turns it off) and on Check now. The feed is the
`app-updater` release: `latest.json` for the desktop app, `web.json` for the web edition.

## Security

A weekly scan (Scan now runs one at once) sends the name and version of every open-source part in the app to
[OSV.dev](https://osv.dev/), the free, open vulnerability database that gathers the GitHub Advisory Database, RustSec
and the National Vulnerability Database, and the web edition checks its server's Node.js against the security flag in
[nodejs.org/dist/index.json](https://nodejs.org/dist/index.json). The Security button shows the result and the date of
the last scan. A part with a known vulnerability makes the update that replaces it Required: it shows in red and can
only be put off a day at a time. The repository runs the same scan every Monday (`.github/workflows/app-security.yml`)
and opens an issue when it finds anything.

The parts checked are listed in `components.pins.json` (the browser libraries and the app's own meshoptimizer), the rules pack's `source.json`
(three.js), the desktop app's `Cargo.lock` and, for the web edition, the server's Node.js.

## Layout

| Path | What it holds |
|---|---|
| `version.json` | The app version. Changing it on `main` builds and publishes that release. |
| `RELEASE-NOTES.md` | One section per version: what the update window shows, signed with the app key. |
| `keys/` | The two public keys and how the app key is made ([`keys/README.md`](./keys/README.md)). |
| `components.pins.json` | Open-source parts the rules pack carries, with their versions, for the security scan. |
| `shell/` | The screen both editions share: the bar, Update, Security, Help, and the studio below; and the PC and Phone version maker (`tiers.js`, with meshoptimizer's simplifier, MIT). |
| `model-tools/` | What the desktop app runs with Python: the checks list, Paint it, Rig it, First shape, practice for Learning, Make the model and Make a person with their set ups, and the hash-pinned package locks. These Python packages are not in the security scan. |
| `desktop/` | The Tauri app (`src-tauri/`). |
| `web/` | The web server (`server.mjs`, `lib/`), its sign-in pages, the launcher (`launcher/start.mjs`) and its tests. |
| `tools/` | `stage-desktop.mjs` and `pack-web.mjs` build the editions, `release-block.mjs` writes the README's Download section, `scan.mjs` is the weekly repository scan, `clean-code.mjs` and `same-code.mjs` hold the clean code standard. |
| `CODE-STANDARD.md` | The clean code standard every file here keeps: headers, comments, no names or history in code, small files, one formatter and linter for each language. |

## Building

You need Node.js 22 or newer; for the desktop app also Rust (stable) and
[Tauri's system packages](https://v2.tauri.app/start/prerequisites/).

```bash
# clean code (CODE-STANDARD.md): Prettier, ESLint, rustfmt, clippy, the clean code check, then the web edition tests
cd app && npm ci && npm test && cd ..

# web edition tests (signatures, archive safety, sign-in, install, roll back, models and the Bin)
node --test app/web/test/web.test.mjs

# web edition package (a release build stops while keys/update.pub is not set)
node app/tools/pack-web.mjs --out dist

# desktop app: run it, test it, build it
cd app/desktop
npm ci
npm run dev      # stages with a throwaway key when keys/update.pub is not set
npm test
npm run build    # release build: needs keys/update.pub
```

Releases are built and signed by `.github/workflows/app-release.yml` when `version.json` changes on `main`, tagged
`app-vX.Y.Z`. The signing key lives only in the repository's secrets (`AMAZING3D_APP_SIGNING_KEY` and
`AMAZING3D_APP_SIGNING_KEY_PASSWORD`).
