# Amazing3D app: release notes

Each version's section is what the update window shows, signed with the app key. Newest first. The first line of the
window names the version; write the rest for the person deciding whether to install now.

## 0.1.0 (2026-12-14)

The first Amazing3D app, in two editions.

- Desktop: the whole studio, its rules, help and engine on your computer, working with no internet. Open any number of
  windows (New window, top right) and spread them across your screens; each comes back where you left it.
- Web edition: the studio on your own server for one owner, with sign-in, an optional authenticator code, password
  change (which signs out every other session) and an audit log of every sign-in and install.
- Updates: the Update button at the top lights up when a newer app or rules pack is out, shows what it changes, and
  installs only when you press Install now. Every update is checked against the signature key built into the app.
- Security: a weekly scan (or Scan now) checks every open-source part against OSV.dev, and the web edition checks its
  server's Node.js against nodejs.org. The Security button shows the result and the date of the last scan. A part with
  a known vulnerability makes the update that fixes it Required.
- Rules pack 1.2.0 inside (three.js 0.186.1), with the Rig workspace.
