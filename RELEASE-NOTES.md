# Amazing3D release notes

Newest first. Each version is a tag `vX.Y.Z` with a `SHA256SUMS` file in it.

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
