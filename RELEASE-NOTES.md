# Amazing3D release notes

Newest first. Each version is a tag `vX.Y.Z` with a `SHA256SUMS` file in it.

## 1.2.0 (2026-12-14)

- The studio's **Rig** workspace (`amazing3d/studio/rig.js`), in eight steps: the piece's skeleton drawn over the model
  and following every move, the left and right mirror check (a pair more than 3% of the height off is marked red),
  bones added from a menu or from plain words (a fixed word list, no AI), the fingers, **Face points** (eyes, brows,
  nose, mouth corners, ears picked on the model), **Skin weights** with a brush, and **Moves** with a size slider and
  a timeline. Each step gives the Character Rig Kit command for your build machine; the picks copy out as the file the
  Rig Kit's `tools/rigpicks.py` reads.
- A **3MF** download (one object a part with its colour, in millimetres), a **part picker** in the inspector (pick a
  part from the list or the view, show it alone, download it on its own as OBJ, STL or 3MF) and **Shape guide and
  game-ready** (a Rig Kit guide file drawn over the piece and measured against it).
- `amazing3d/STUDIO-GUIDE.md` and the help pack gain the Rig and Parts topics.
- The Rig Kit commands the studio gives need Character Rig Kit at ef4830a or later. Rules and checks are unchanged from
  1.1.0 (rig kit c58d714).

## 1.1.0 (2026-12-13)

- Rules from Character Rig Kit commit c58d714: 1009 rules (from 974). New among them: an outline score never proves a
  face, so a face is checked close up against the art, feature by feature (L1109), and a face is checked in every view
  and in clay, and a model whose triangles share no vertices fails (L1110, standard S127).
- `checks/facelike.py`: the face likeness check. It compares the art's face with the model's render from the same view
  (eyes, brows, nostrils, mouth line), fails eyes moved or sized wrong and a mouth too wide or missing, and writes an
  overlay picture for the person who looks next. It needs no Blender: two pictures in, a pass or fail out.

## 1.0.1 (2026-12-11)

- Studio moves 1.53.0 (from 1.46.4): the humanoid test moves (reach overhead, toe touch, lunge, side bend, torso twist,
  high knees, jumping jacks and more) for checking a rigged character for glitches.
- Signed releases: each version's GitHub release now carries `SHA256SUMS` and `SHA256SUMS.sig` (minisign). `SHA256SUMS`
  lists every file in the tree except itself, `.github/` included.
- `.github/workflows/release.yml` tags the version and publishes the signed release when it lands on `main`.

## 1.0.0 (2026-12-11)

- First public release, built from Character Rig Kit commit 505d56e (lessons up to L1065).
- `amazing3d/`: 974 rules in `rules.json`, the art audit, the rules desk, the studio, the self-run loop and the engines
  with their licences.
- `checks/`: limbcheck, artmeasure with orthoshot, layover, shapetrim, and the limbwiden and slimlimb fixes.
- Rules that name the kit author's own characters or places are left out whole.
- Licence: Apache 2.0 with a `NOTICE` (the first commit, before any tag, was MIT).
