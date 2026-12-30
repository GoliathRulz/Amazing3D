# Amazing3D

<!-- proving-ground -->
## About: built and proven on Shadows of the Corn

Amazing3D was built using **Shadows of the Corn**, a live browser game, as the foundation for validating every rule and
check here. Each rule was paid for there first, on a real model that missed its art, before it was written down for
anyone else. Go to the game to see the results and try it out for yourself:

[![Play Shadows of the Corn](https://img.shields.io/badge/Play-Shadows%20of%20the%20Corn-2f6b3a?style=for-the-badge)](https://shadowsofthecorn.com/)

**[Play Shadows of the Corn at shadowsofthecorn.com](https://shadowsofthecorn.com/)**
<!-- /proving-ground -->

<!-- app-release -->
## Download

**[Download the latest Amazing3D app](https://github.com/GoliathRulz/Amazing3D/releases/latest)**: the newest desktop installers and web edition are always on that page, each with its SHA-256 and its signature.

### What the latest release includes

| Part | In this release |
|---|---|
| App version | 1.11.10 (`app-v1.11.10`) |
| Desktop app | Windows 10 and 11, 64-bit: `Amazing3D_1.11.10_x64-setup.exe` (installs for you alone, no administrator needed). Linux, 64-bit: `Amazing3D_1.11.10_amd64.AppImage` or `Amazing3D_1.11.10_amd64.deb`. Works with no internet. |
| Web edition | `amazing3d-web-1.11.10.tar.gz`, to run on your own server with Node.js 22 or newer, behind HTTPS ([install guide](./app/web/INSTALL.md)). |
| Rules pack | 1.17.47 (1250 rules): the rules, art audit, studio, help and self-run loop in `amazing3d/`. |
| 3D engine | three.js 0.186.1, as amazing3d.js |
| Sound and effects | Howler.js 2.2.4, ZzFX 1.4.0, three.quarks 0.18.0 |
| Help chat | Avalon 1.0.3 (no network, no key) |
| Your models | Models (top right) adds your own model to the library: its Original, PC and Phone versions as .glb files, each checked before it is kept. The studio's Bin puts a model aside and restores it for 30 days. The desktop app opens its project folder for you. |
| Updates | The Update button at the top shows each newer app or rules pack, what it changes, and installs it only when you press Install now. Every update must be signed: the app with the Amazing3D app key, the rules with the rules key. A rules pack can be rolled back to the one before it; the web edition can also roll the app back. |
| Security | A weekly scan, or Scan now, checks every open-source part against OSV.dev, and the web edition also checks its server's Node.js against nodejs.org. The Security button shows the result and the date. A known vulnerability makes the update that fixes it Required. To report a weakness: [SECURITY.md](./.github/SECURITY.md). |

What changed in each app version: [`app/RELEASE-NOTES.md`](./app/RELEASE-NOTES.md). Building it yourself: [`app/README.md`](./app/README.md).
<!-- /app-release -->

The rules and checks for building game characters that match their art: every rule the Character Rig Kit has paid for,
the art audit, the rules desk and studio, and the checks that measure a built model against its picture.

This repository is generated. Rules are changed in the kit and come here with each kit version; nothing here is edited
by hand. `SOURCE.json` names the kit commit every file came from, with each file's sha256.

## What is here

| Folder | What it holds |
|---|---|
| `amazing3d/` | The rules (`rules.json`, one row per rule: what it says, the kinds of model it is for, what holds it), the art audit (`artaudit.mjs`), the rules desk (`desk.mjs`), the studio, the self-run loop and the engine. Its own `README.md` says how to use each. |
| `checks/` | The checks run on a built model against its art (below). |
| `kit/` | The build tools (1.7.0): `kit/tools/` and `kit/rig/`, every Python tool the checks and the studio call to carve, rig, dress, paint and export a model, with the free (CC0) cloth textures in `kit/rig/textures/` (below). |

Rules that name the kit author's own characters or places are left out whole, never rewritten, so every rule here is
for any project.

## The checks

Each measures the model against the art views (cut-out PNGs: the figure on a transparent ground) and exits 0 on a pass,
3 on a fail. Run them after every export: a check that is not run holds nothing.

| Check | What it holds | Run with |
|---|---|---|
| `checks/limbcheck.py` | **No forearm or hand thinner than the art.** Arms within 5% of the art at each measured line, hands within 5% (`--tol`, `--hand-tol`), front and side. | Blender's Python: `blender -b -P checks/limbcheck.py -- model.glb out_dir --art front=f.png side=s.png` |
| `checks/artmeasure.py` | Widths, lengths and sizes of arms, legs and hands against the art in each view; `--max-off 0.05` fails any that is more than 5% off. Reads the pictures `orthoshot.py` writes. | `python3 checks/artmeasure.py --art art-side.png --shot shots/model-side --max-off 0.05` |
| `checks/orthoshot.py` | Draws the model's front, side and back flat at a known scale, for `artmeasure.py`. | `blender -b -P checks/orthoshot.py -- model.glb out_prefix` |
| `checks/layover.py` | The layover score: the model laid over its art from every view and scored on outline (bar 0.96), plus stray paint and ghost faces in the three-quarter views. | `blender -b -P checks/layover.py -- model.glb out_dir --art front=f.png side=s.png back=b.png` |
| `checks/facelike.py` | **A face is checked close up, not by its outline.** The art's face against the model's render from the same view: eyes, brows, nostrils and mouth line must overlap (bar 0.80), eyes within 5% of place and 30% of size, mouth within 25% of width. Writes an overlay picture to look at. Run it on front, both three-quarters and side. | `python3 checks/facelike.py art-front.png render-front.png out --box x0,y0,x1,y1 --view front` |
| `checks/faceshape.py` | **The face's own shape, with the hair hidden.** The face's skin is measured row by row from brow to chin, its width in front and its profile from the side, against the art; a row more than 3% of the face's height off is bad, and more than 15% bad rows fails, named by upper, middle and lower third. Render the model with its hair hidden. Writes an overlay picture to look at. | `python3 checks/faceshape.py art-front.png render-front.png out --view front --band x0,y0,x1,y1` |
| `checks/skinholes.py` | **No hole in a finished model's skin.** Welds the skin mesh's points by place (so a seam is no hole) and names every open loop by its edge count and where it is. Exit 1 on a hole. | `python3 checks/skinholes.py model.glb --skin body` |
| `checks/holefill.py` | A fix, not a check: closes the holes in a body's skin before the rig is built, each loop capped from its own rim points. | `python3 checks/holefill.py in.obj out.obj` |
| `checks/shapetrim.py` | A shape (a head, a part) checked against the art's outline: `--check` fails when any point lies past the outline by more than `--tol` of the height; without it the points past the outline are cut off. | `python3 checks/shapetrim.py shape.glb out.obj --ref figure.glb --art front=f.png side=s.png --check` |
| `checks/limbwiden.py` | A fix, not a check: widens a limb to the art's measure, in the bind pose, keeping its depth. | `python3 checks/limbwiden.py in.glb out.glb --bones upper_armL,upper_armR --width 0.067` |
| `checks/slimlimb.py` | A fix: scales a limb's girth along a segment (under 1 slims, over 1 fattens). | `python3 checks/slimlimb.py in.obj out.obj ax,ay,az bx,by,bz R factor` |

Added in 1.5.0 (each file's docstring gives its command and options):

| Check | What it holds |
|---|---|
| `checks/eyegate.py` | **Eye gate.** Decides whether a model's eyes are done: no drawn eye paint left beside or under the built eye, and the eye's shape right. Writes the record delivery asks for. |
| `checks/facegate.py` | **Face gate.** Decides whether a model's face is the art's face: draws it from the side (and front) with hair, hats and props hidden, laid on the art, and runs the face checks. Writes the record delivery asks for. |
| `checks/hindcheck.py` | **Back leg check.** A four-legged model's hind legs have the right form, are joined to the body and move with it. |
| `checks/hindshots.py` | The back leg sheet: a four-legged model from the side, both rear corners, behind and below, grey and painted, to look at. |
| `checks/loosecheck.py` | **No floating parts.** No part of a model floats clear of the rest, measured at the surface, not by boxes. |
| `checks/stretchcheck.py` | **No stretched skin.** No edge of a rigged model grows past four times its rest length in any move. |
| `checks/armpaint.py` | Finds skin or fur colour painted on a clothed body's sides where the arms hung in the art, and can paint it out. |
| `checks/eyefill.py` | A fix: clears the art's painted eyes out of the paint pictures before painting, and checks none is left. |
| `checks/tailfill.py` | A fix: keeps the art's tail paint on the built tail, so none lands on the seat or legs. |
| `checks/dropbits.py` | A fix: drops the small loose pieces a shape run leaves in a carve, so nothing floats when the model moves. |
| `checks/armclean.py` | A fix (Blender): a rigged body's arm points lose any spine, chest, pelvis or neck weight. |
| `checks/armskin.py` | A fix: clothes paint laid on a bare arm becomes the arm's own skin colour. |
| `checks/handsolid.py` | A fix (Blender): finger and thumb weights on a one-piece hand move to the hand bone. |
| `checks/lockend.py` | A fix (Blender): hair locks that end in round beads are smoothed into tapered ends. |
| `checks/ponytail.py` | A build step (Blender): a ponytail built from a centre line, skinned to the head and painted with strands. |
| `checks/rimskirt.py` | A fix (Blender): a grafted head's open bottom rim is eased down into the clothes below. |
| `checks/glbio.py` | A small glTF/GLB reader the checks above share (numpy only). |

Node checks (1.6.0; Node 20 or newer, no packages):

| Check | What it holds | Run |
|---|---|---|
| `checks/glbcheck.mjs` | **The hand-over check for any model file** (character, creature, prop, vehicle, building, plant): glTF 2.0 rules (version, bounds, weights, unit rotations, metres with +Y up), four bone influences a vertex, no Draco, meshopt or KTX2, pictures 2048 px at most, the triangle budget for its kind, and the built-model rules (eyes in sockets, pupils in eyes, limbs attached, mouth parts on the head). `--deliver` also asks for the art audit and the eye, face, arm paint and back leg records. Physics, when given, are read from the scene's `extras.sotcPhysics`. | `node checks/glbcheck.mjs model.glb --kind character --deliver` |
| `checks/a3dpack.mjs` | **The delivery package check.** Every .glb in a folder, Original, PC and Phone and each outfit, checked with `glbcheck.mjs`, hashed and counted; the heaviest body plus the heaviest outfit must fit each version's budget. `--write` puts `A3D-PACKAGE.json` in the folder, which says PROTOTYPE while anything fails or a check that needs a person or renders has not run. | `node checks/a3dpack.mjs <folder> --kind character --write` |
| `checks/artaudit.mjs` | The art audit records `glbcheck.mjs --deliver` reads (eyes, face, arms, back legs). | used by `glbcheck.mjs` |
| `checks/tracker.mjs` | An optional hook that tells a project's model tracker when a version passes or fails. With no `kit-tracker.json` it does nothing; `KIT_TRACKER=off` turns it off. | used by `glbcheck.mjs` |

Each has `--self-test`.

The docstrings inside each check still name them by their kit path (`tools/...`); here they are in `checks/`.

Needs: Python 3 with numpy, Pillow and scipy (`shapetrim.py` and `holefill.py` also trimesh; `facelike.py`, `faceshape.py` and `skinholes.py` need no Blender); Blender 4.x for the checks that render
(`limbcheck.py`, `layover.py`, `orthoshot.py`). `amazing3d/selfrun.mjs` also needs the Harness Kit's `vr/chrome.mjs`.

## The build tools (`kit/`)

From 1.7.0, `kit/` holds the build side of the Character Rig Kit, so an app or a project can run a whole build, not
only the checks: `kit/tools/*.py` (136 files in 1.10.0, with `learned-shapes.jsonl`, the data one of them reads) and `kit/rig/*.py` (28 files), laid out as in the kit so the tools find
each other by their relative paths. Comments are left out and kit-author names are replaced, as in `checks/`; every
file compiles.

- Needs: Python 3.11 or later with `bpy` 5.2.3 (`pip install bpy==5.2.3`) or Blender 5.2, with numpy, Pillow and
  scipy (the carve also needs scikit-image; `gameready.py` also needs `xatlas`). No GPU is needed.
- `kit/rig/textures/` holds only the Poly Haven textures under CC0, with their `SOURCES.json` (page, file links,
  licence). The kit's own painted textures are not published.
- Left out: the picture tools (the kit's image painting and view sheet tools; no text to image is in any kit), the
  kit's texture library folder (`library.py build`, then `library.py fetch`, fills it from the free libraries' own APIs), the kit's own rules file (the public
  rules are `amazing3d/rules.json` and `amazing3d/studio/rules.js`), and the kit's viewer and moves files (the studio
  and `amazing3d/studio/moves.js` cover them).

## Updates and releases

Take Amazing3D from a release tag, never from `main`. Each release is a tag `vMAJOR.MINOR.PATCH`. `SHA256SUMS` in the
tag has one `sha256  path` line for every other file in it, the format `sha256sum -c` reads; `SOURCE.json` holds the
version and the Character Rig Kit commit. From 1.0.1 each release also carries `SHA256SUMS` and `SHA256SUMS.sig`, a
minisign signature of it, as assets: check the signature before trusting the list. Other tags (such as `app-v...`) are
not rule versions.

To take an update:

1. Pick the newest tag (`git ls-remote --tags https://github.com/GoliathRulz/Amazing3D`).
2. Fetch that tag, check every file against its `SHA256SUMS` (`sha256sum -c SHA256SUMS`), and refuse the update when
   any line fails or a file is not listed.
3. Copy `amazing3d/` over your own copy whole (it is generated: do not edit it in place) and record the tag you took.
4. Have your own check fail when a newer tag exists than the one you recorded, so falling behind is seen.

What changed in each version is in [`RELEASE-NOTES.md`](./RELEASE-NOTES.md).

## Licence

Apache 2.0 (`LICENSE`, with `NOTICE`). The engines in `amazing3d/engine/`, the forked land code and the ground surfaces
keep their own licences beside them; `NOTICE` lists each.
