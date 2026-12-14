# The public keys built into Amazing3D

| File | What it checks | Key id |
|---|---|---|
| `update.pub` | Every app release: the desktop installers (through Tauri's updater), the web edition package, and the signed notes both show. Its private half is the repository secret `AMAZING3D_APP_SIGNING_KEY` (password `AMAZING3D_APP_SIGNING_KEY_PASSWORD`). | set when the owner makes the key |
| `rules.pub` | Every rules release (`vX.Y.Z`): its `SHA256SUMS`, through `SHA256SUMS.sig`. Its private half is the repository secret `TAURI_SIGNING_PRIVATE_KEY`. | 0DD73B131FEE3564 |

Both are minisign public keys in the plain two-line form that `tauri signer generate` writes to its `.pub` file
(after base64-decoding, or `minisign -G` directly). A public key is not secret.

Each key checks only its own kind of release, so a leak of one key cannot push an update of the other kind.

## Making the app key (the owner, once)

1. `npx @tauri-apps/cli@2.13.0 signer generate -w <safe place>/amazing3d-app.key` and pick a password.
2. In GoliathRulz/Amazing3D, Settings, Secrets and variables, Actions: add `AMAZING3D_APP_SIGNING_KEY` (the whole text
   of the `.key` file) and `AMAZING3D_APP_SIGNING_KEY_PASSWORD`.
3. Put the public key in `update.pub`: the `.key.pub` file holds it base64-wrapped; `base64 -d` gives the two lines.
4. Keep the `.key` file backed up somewhere safe. Without it, installed apps cannot be updated again.

Until `update.pub` holds a real key, the release workflow stops before it builds anything.
