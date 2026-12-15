# Security

## Reporting a weakness

Please do not describe a weakness in a public issue, pull request or discussion.

Report it privately through this repository's **Security** tab, with **Report a vulnerability**. If that button is
not there, open an issue that says only that you have a security report to make, with no details, and we will reply
with a private way to send it.

Say what is affected (the desktop app, the web edition or the rules pack, and its version), what someone could do with
it, and the steps to show it. You will hear back, and be told when a fix is released.

## Versions that get fixes

| Part | Fixed |
| --- | --- |
| The Amazing3D app (desktop and web edition) | the newest `app-vX.Y.Z` release |
| The rules pack | the newest `vX.Y.Z` release |

Older versions are not fixed: update from the app's **Updates** button, or install the newest release.

## What is already in place

- Every app update and every rules pack is signed (minisign) and checked against the key built into the app before it
  installs. Nothing installs without the owner's confirmation.
- The app scans what it is built from for known vulnerabilities every week (OSV.dev, and nodejs.org for the web
  edition's server) and makes an update that fixes one a required update. The app's Help names the sources.
- The web edition needs a password (and, if the owner turns it on, an authenticator code) for everything, checks a
  token and the origin on every change, and locks out an address after five wrong passwords.
