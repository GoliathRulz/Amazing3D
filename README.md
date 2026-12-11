# Amazing3D

The rules and checks for building game characters that match their art: every rule the Character Rig Kit has paid for,
the art audit, the rules desk and studio, and the checks that measure a built model against its picture.

This repository is generated. Rules are changed in the kit and come here with each kit version; nothing here is edited
by hand. `SOURCE.json` names the kit commit every file came from, with each file's sha256.

## What is here

| Folder | What it holds |
|---|---|
| `amazing3d/` | The rules (`rules.json`, one row per rule: what it says, the kinds of model it is for, what holds it), the art audit (`artaudit.mjs`), the rules desk (`desk.mjs`), the studio, the self-run loop and the engine. Its own `README.md` says how to use each. |
| `checks/` | The checks run on a built model against its art (below). |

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
| `checks/shapetrim.py` | A shape (a head, a part) checked against the art's outline: `--check` fails when any point lies past the outline by more than `--tol` of the height; without it the points past the outline are cut off. | `python3 checks/shapetrim.py shape.glb out.obj --ref figure.glb --art front=f.png side=s.png --check` |
| `checks/limbwiden.py` | A fix, not a check: widens a limb to the art's measure, in the bind pose, keeping its depth. | `python3 checks/limbwiden.py in.glb out.glb --bones upper_armL,upper_armR --width 0.067` |
| `checks/slimlimb.py` | A fix: scales a limb's girth along a segment (under 1 slims, over 1 fattens). | `python3 checks/slimlimb.py in.obj out.obj ax,ay,az bx,by,bz R factor` |

The docstrings inside each check still name them by their kit path (`tools/...`); here they are in `checks/`.

Needs: Python 3 with numpy, Pillow and scipy (`shapetrim.py` also trimesh); Blender 4.x for the checks that render
(`limbcheck.py`, `layover.py`, `orthoshot.py`). `amazing3d/selfrun.mjs` also needs the Harness Kit's `vr/chrome.mjs`.

## Licence

MIT (`LICENSE`). The engines in `amazing3d/engine/` keep their own licences beside them.
