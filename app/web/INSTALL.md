# Installing the Amazing3D web edition on your own server

The web edition is the Amazing3D studio for one owner, on a server you run. It needs no other packages, keeps your
models on your server, and updates itself only when you press Install now, and only with a release signed by the
Amazing3D app key.

## What you need

- Node.js 22 or newer (an LTS line). Amazing3D's Security panel tells you when a security release of your Node line
  is out.
- A reverse proxy with HTTPS in front of it (Caddy, nginx, Apache or your host's). Amazing3D listens on 127.0.0.1 and
  will not listen on a public address without `A3D_PUBLIC_URL` set to an `https://` address.
- About 50 MB of disk for each kept version, plus your models.

## Install

1. Download `amazing3d-web-X.Y.Z.tar.gz` and its `.sig` from the
   [latest release](https://github.com/GoliathRulz/Amazing3D/releases/latest). To check the signature by hand with
   [minisign](https://jedisct1.github.io/minisign/): `base64 -d amazing3d-web-X.Y.Z.tar.gz.sig > web.minisig` and
   `minisign -V -p update.pub -x web.minisig -m amazing3d-web-X.Y.Z.tar.gz`, where `update.pub` is
   [`app/keys/update.pub`](../keys/update.pub).
2. Unpack it where it will live, as the user that will run it (never root): `tar xzf amazing3d-web-X.Y.Z.tar.gz -C /opt`.
   You get `/opt/amazing3d-web/` with `start.mjs`, `current.json` and `versions/X.Y.Z/`.
3. Start it: `A3D_PUBLIC_URL=https://3d.example.com node /opt/amazing3d-web/start.mjs`. The first start prints a
   one-time **setup code** on the console.
4. Open your address, enter the setup code, and choose your user name and a password of at least 12 characters.
5. Optional: Account, Set up codes, to add an authenticator app code to sign-in and to every install.

Your data lives in `amazing3d-web/data/` (or `A3D_DATA`): the owner, settings, the audit log, scans, rules packs and
your project. Updates never touch it. Back it up with your server's backups.

## Settings

| Variable | Default | What it does |
|---|---|---|
| `A3D_HOST` | `127.0.0.1` | Where to listen. Anything but loopback needs `A3D_PUBLIC_URL` on https. |
| `A3D_PORT` | `8380` | The port your proxy forwards to. |
| `A3D_PUBLIC_URL` | none | Your `https://` address: turns on Secure cookies and HSTS, and is the only origin allowed to send changes. |
| `A3D_TRUST_PROXY` | off | `1` to take the client address from `X-Forwarded-For`, for the sign-in lockout. Only behind your own proxy. |
| `A3D_DATA` | `<install>/data` | The data folder. |

## Your models

Put each model's files under `data/project/assets/models/<folder>/` and its entry in
`data/project/assets/models/library.json` (the studio's Help, "Ours", says what an entry needs). The studio reads them on
the next page load. Only the signed-in owner can open them.

## Run it as a service (systemd)

```
[Unit]
Description=Amazing3D web edition
After=network-online.target

[Service]
User=amazing3d
Environment=A3D_PUBLIC_URL=https://3d.example.com
ExecStart=/usr/bin/node /opt/amazing3d-web/start.mjs
Restart=on-failure
NoNewPrivileges=true
ProtectSystem=strict
ReadWritePaths=/opt/amazing3d-web
PrivateTmp=true

[Install]
WantedBy=multi-user.target
```

`start.mjs` restarts the server itself after an update or a roll back; systemd restarts it after a crash.

A Caddy example: `3d.example.com { reverse_proxy 127.0.0.1:8380 }`.

## Updates, roll back and security

- The **Update** button at the top lights up when a newer app or rules pack is out (checked daily, or Check now). It
  shows the signed notes. **Install now** asks for your password (and code). The server downloads the package,
  checks its signature against the key built in, checks every file against the package's own list, installs it beside
  the running version and restarts. Then you sign in again.
- **Roll back** (in the update window) returns to the version you had before, also after your password. **Roll back
  rules** does the same for the rules pack.
- **Models** (top right) adds a model to the library: its Original, PC and Phone versions as .glb files (each up to
  200 MB, so a proxy in front must allow bodies that large on `/app/api/models/upload`, for example nginx's
  `client_max_body_size 200m;`). The files go into `data/project/assets/models/`. The studio's **Delete** puts a model
  in its Bin for 30 days; after that its files are removed at the next start.
- **Security** shows the weekly scan: every open-source part checked on OSV.dev and your server's Node.js on nodejs.org,
  with the date of the last scan. A known vulnerability makes the update that fixes it Required. Node is yours to
  update on the server; the panel says which version.
- **Account** (top right): change your password (every other signed-in session is signed out), turn the authenticator
  code on or off, see recent sign-ins and changes. A wrong password or code five times from one address locks that
  address out for 15 minutes. Behind your proxy with `A3D_TRUST_PROXY=1`, the address used is the last one your proxy
  added to `X-Forwarded-For`, so make sure your proxy sets it (Caddy and nginx's `$proxy_add_x_forwarded_for` do).
- Lost your password or your authenticator? Stop the server, remove `data/owner.json`, start it again, and use the new setup code.

Nothing is sent anywhere except the update checks (to GitHub) and the scan (the names and versions of the parts, to
OSV.dev, and a read of nodejs.org's release list). Turn either off in Security.
