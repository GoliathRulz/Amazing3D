# Amazing3D release notes

Newest first. Each version is a tag `vX.Y.Z` with a `SHA256SUMS` file in it.

## 1.17.79 (2027-01-02)

- A person moves while they talk: the Moves panel lists fifteen Talk moves, each a personality of hands, head and
  shifting weight, over feet that stay put. Hands rest between gestures, as people's do.
- Five Ideas to start from: teach, advertise, show a product, talk about a game, and help someone.
- Nine Poses (standing, sitting with the legs crossed or not, kneeling, leaning on a table) and fifteen actions (wave,
  write, tap a screen, show a product, pick up, put down and more).
- It is an option: no model changes, and the line under the moves is what your own page calls to use it with a real
  voice (`studio/talk.js`).
- Rules from Character Rig Kit commit 121a86e, as in 1.17.78: 1364 rules.

## 1.17.78 (2027-01-02)

- Rules from Character Rig Kit commit 121a86e: 1364 rules.
  - Make a person: every band of the three-quarter outline now has a dial of its own, so the chin's corner, the temple
    and the stretch between the nose and the mouth can be tuned (L1560); the width step after the tune is kept only if
    the three-quarter views hold (L1561). Rebuild a person from the build step to get the new dials.
  - Talking people move the whole body in fifteen personalities, and sit, kneel and bend (L1550, L1551).
  - The pack check's self-test uses a neutral file name (L1549).

## 1.17.77 (2027-01-02)

- Rules from Character Rig Kit commit d8a4821: 1359 rules.
  - Make a person: the hair's shine is .05, so copper hair reads auburn instead of brown (L1548); the eye colour is no
    longer matched twice after the second pupil step (L1547); a run from a middle step starts clean (L1546).

## 1.17.76 (2027-01-02)

- Rules from Character Rig Kit commit 805839c: 1357 rules.
  - Make a person: the hair's shine is brought down before its colour is matched, so copper hair no longer renders
    dull brown (L1544); the pupils get a second sizing step fitted to the person's own eyes (L1545).

## 1.17.75 (2027-01-01)

- Rules from Character Rig Kit commit a1b1219: 1356 rules.
  - A face with more than 5% of its triangles folded back round the eyes, nose or mouth fails its check (L1358).

## 1.17.74 (2027-01-01)

- Rules from Character Rig Kit commit ce6fd52: 1355 rules.
  - Make a person: each three-quarter picture now scores the far and the near eye's opening on its own (L1543).

## 1.17.73 (2027-01-01)

- Rules from Character Rig Kit commit 79edd22: 1354 rules.
  - Make a person: a saved face stops, naming the picture, when an art picture it was started on has changed (L1542).

## 1.17.72 (2027-01-01)

- Rules from Character Rig Kit commit 0d0d2bb: 1353 rules.
  - Make a person: the pupil's size is fitted by its measured slope, and a hair lift that opens gaps between the
    strips is refused (L1541).
  - Check a four-legged model: the leg check no longer fills open rows out to the edge (L1357).

## 1.17.71 (2027-01-01)

- Rules from Character Rig Kit commit 1f7b6b0: 1351 rules.
  - Make a person: the hair lift keeps the forehead's hairline where it is; only the hair above it rises (L1540).

## 1.17.70 (2027-01-01)

- Rules from Character Rig Kit commit 3fec6f1: 1350 rules.
  - Make a person: 1.17.69's hair step stopped every person on a missing name; it runs again, and a check now holds
    every name the hair step takes from the make (L1539).

## 1.17.69 (2027-01-01)

- Rules from Character Rig Kit commit 0074715: 1349 rules.
  - Make a person: the picked hair is raised where the art's hair stands higher from the side, the hairline kept
    where it is, and kept only when the hair scores better (L1538).

## 1.17.68 (2027-01-01)

- Rules from Character Rig Kit commit be9e2b2: 1348 rules.
  - Make a person: when the art shows a braid, the best braided style is the main hair even when a loose style scores
    higher (L1537).

## 1.17.67 (2027-01-01)

- Rules from Character Rig Kit commit fc2c59d: 1347 rules.
  - Make a person: when the art shows a braid, the braided style can be the main hair, with the loose style kept as
    the second look (L1536).

## 1.17.66 (2027-01-01)

- Rules from Character Rig Kit commit 13b17aa: 1346 rules.
  - Face points are read eight times on slightly moved copies of each picture and averaged, so a point-based score
    no longer swings with an edit elsewhere on the face (L1534).
  - Make a person: the nose wing's new skin points are laid on the surface, removing the sharp ridge from the wing
    toward the lip (L1535).

## 1.17.65 (2027-01-01)

- Rules from Character Rig Kit commit 6ee87dc: 1344 rules.
  - Make a person: the side eye finder no longer takes pale skin behind the eye for the eye's white after the skin
    tone step (L1533).

## 1.17.64 (2027-01-01)

- Rules from Character Rig Kit commit 347b5bc: 1343 rules.
  - Make a person: the side eye corner keeps its landmark when the eye finder lands far from it, as it could on a
    toned head (L1532).

## 1.17.63 (2027-01-01)

- Rules from Character Rig Kit commit 821e9d8: 1342 rules.
  - Make a person: the side view's eye corner is measured the same way on the model as on the picture (the back edge
    of the eye's opening, at mid height), so a well placed eye no longer reads as off (L1531).

## 1.17.62 (2027-01-01)

- Rules from Character Rig Kit commit d734368: 1341 rules.
  - Make a person: a tune that ends with a side point just past the point limit no longer stops the make. The later
    steps and the gate run, and the points are named in the report as "tune past limit". A tune that starts past the
    limit still uses its strongest moves, and the time limit guesses each round at the longest so far (L1530).

## 1.17.61 (2027-01-01)

- Rules from Character Rig Kit commit 0ea4728: 1340 rules.
  - Make a person: the tune's two hour limit counts only the time it works. Time the computer holds it paused for
    other work is left out (L1529).

## 1.17.60 (2027-01-01)

- Rules from Character Rig Kit commit 1ccffb3: 1339 rules.
  - Make a person: the face's tuning ends on its own. It stops after two hours of rounds, or once two rounds in a row
    lift no part under the bar; pressing Make again finishes the rounds left instead of starting them over. The parts
    it could not lift are listed in the report as "tune stuck" (L1528).

## 1.17.59 (2027-01-01)

- Rules from Character Rig Kit commit 3eb809a, with its moves file 1.66.0 (it stood at 1.63.1) in the studio's
  `moves.js`: the player can turn a person's eyes to look, follow a point and wink, the lids follow the eyes, and each
  pupil rests on its own aim (L1504, L1508, L1509).

## 1.17.58 (2027-01-01)

- Rules from Character Rig Kit commit 3eb809a: 1338 rules.
  - Make a person: at the end of the match step the face's widths are met to the front picture, eased off round the
    eyes and the brow bone, and the lips' dark corners are sealed; kept only when the front is better for it (L1526).
  - Checks: the gate reads each brow's one worst place, so a tail hooked down no longer passes on the brow's average
    (L1527). A face that passed may now fall under the bar on it.

## 1.17.57 (2027-01-01)

- Rules from Character Rig Kit commit 2ca9572: 1336 rules.
  - Make a person: a side eye is read by its white and iris; lashes and lid shadow no longer count, where they had
    doubled an eye's height (L1521). Side eye scores before and after do not compare.
  - Make a person: a soft highlight at three quarters is read as one (L1522).
  - Make a person: the eye highlight is as bright and as small as the art's (L1523).
  - Make a person: brows are read along the brow only, the tail is aimed for the profile, and a brow is drawn as thick
    and as dark as the art's (L1524).
  - Make a person: the neck and scalp are toned toward the art's neck, and the lashes are made as full and as dark as
    the art's (L1525).

## 1.17.56 (2027-01-01)

- Rules from Character Rig Kit commit e037c5c: 1331 rules. 1.17.55 below was never tagged on its own; its changes
  ship here.
  - Make a person: a face is fitted only to its own picture. The side fit records the front picture's SHA-256 and the
    fit stops when it reads another one (L1513).
  - Make a person: face tracking's look shapes turn the eye truly about its ball, and the lids follow them (L1514).
  - Make a person: the eye's colour is read inside the lid ring only, so lid skin no longer turns an iris pink; only
    grey light counts as a catchlight (L1515).
  - Make a person: the catchlight is laid over the pupil, smaller and softer at its edge (L1516).
  - Make a person: a later settling round is kept only when it is better by a clear margin (L1517).
  - Make a person: the PC and Phone versions keep the person's resting face: the pose's lid and brow values are
    folded in and the fitting corrections dropped, and the Phone lash cards follow the lid (L1518).
  - Make a person: the pupil is painted for the person's own render size, measured against the art (L1519).
  - Make a person: a brow's inner end is raised to the art's height over the eye (L1520).
  - Make a person: the cheek's edge is kept in the paint and the brow guard keeps arched brows whole (L1500, L1502).
  - Checks: an eye's depth is measured from outward facing skin only (L1356).

## 1.17.55 (2026-12-30)

- Rules from Character Rig Kit commit 670b6a4: 1271 rules.
  - Make a person: the braid's top lies on the head and starts inside the cap, so no open end or knob shows; its
    strands are smooth, the tip keeps its colour, and the tuft ends in fine uneven points (L1456).
  - Make a person: person.json takes an optional "band" colour, r, g, b of 0 to 255, for the braid's tie (L1457).
  - Make a person: the braid's tie colour is read from the side picture, as a strip darker than the hair on both
    sides of it, when person.json gives none (L1458).

## 1.17.54 (2026-12-30)

- Rules from Character Rig Kit commit 7b62820: 1268 rules.
  - Make a person: the braid is solid, with fat teardrop lobes bulging past its edge, one bundle leaving the tie,
    thin round bands snug to the head (a band colour can be given), and a tuft that tapers. The cap lifts as one
    piece, so its sheets keep together, and the hairline over the face stays put (L1455).

## 1.17.53 (2026-12-30)

- Rules from Character Rig Kit commit 7e6ba9b: 1267 rules.
  - Make a person: the hair finder sees any hair colour. It reads the figure again on grey and grows the hair by
    colour from what it is sure of; one face's purple hair had been read as 4% hair where about half was (L1452).
  - Make a person: the braid is round and full, with fat teardrop strands growing out of the tie's band, the cap
    lifted off the skull at the crown and back and its blotches evened, and the art's own colours from tie to tip
    (L1453).
  - Make a person: the art's own cut-out is the side's figure. The segmenter had taken a block of cleared ground under
    one face's chin as body, and her throat scored 0 (L1454). A person made before this update needs her steps run
    again from the start, so her masks and side are cut again.

## 1.17.52 (2026-12-30)

- Rules from Character Rig Kit commit a6e9bfa: 1264 rules.
  - Make a person: the braid is tied where the art ties it, at the nape, and the back of the cap is pulled down to
    it, so no stub or bare patch is left; its strands are fat and touch, narrowing to a band near the end with a
    tuft below and a band at the tie; it lies on the neck and back; the cap's dark blotches are evened; its length
    is read from the art's side hair (L1451).

## 1.17.51 (2026-12-30)

- Rules from Character Rig Kit commit 15aa416: 1263 rules.
  - Make a person: the hair pick also looks at each style from the side and scores how alike its outline is to the
    art's side hair, so a long tail down the back beats a short cut that only matches from the front (L1448).
  - Make a person: the front check scores each brow's slope and its inner end's height, and the tuner tunes both, so
    brows that sit low at the inner end and read stern no longer pass on their points' mean distance (L1449). A
    person tuned before this update gets the new scores on a rerun from the tune.
  - Make a person: a braid builder. `rig/braid.py` plaits a slicked ponytail's tail into one three strand braid down
    the back, in the hair's own colours, and the hair pick scores the braided style beside the others, so art with
    one braid gets one (L1450).

## 1.17.50 (2026-12-30)

- Rules from Character Rig Kit commit 1bff445: 1260 rules.
  - Make a person: new controls for the profile above the nose. The build adds `tune:brow-ridge`, `tune:nose-root`
    and `tune:forehead` (each out and in, `rig/profilefill.py`), which the tuner sets like its other dials. The nose's
    root and the forehead are placed by height from the eye corners, where one tuned head missed its art (its
    forehead sat back 6 to 8.5% of eye to chin height), and the outer eye corners keep still (L1440, L1442). A person
    made before this update needs a rebuild (`--from build`) to get them.
  - Make a person: after each wide round the tuner also tries one mix of every dial the round measured, guarded so a
    passing part stays at the bar (allowing .005 for reading noise) and others fall little, and solves it a second
    time from the first try's misses; it is kept only when it beats the round's own pick (`--no-joint` turns it
    off; needs scipy, L1439, L1443).
  - Make a person: each round's front and three-quarter pictures are read in one MediaPipe run (L1441).
  - Make a person: the side's feature match leaves out freckle specks and lines cut by the crop's edge, on both
    pictures; on one tuned face's round it read .60 to .62 before and .71 to .72 after (`facelike.py`, L1444).
  - Make a person: the side scores the forehead, from just above the eyes up to the art's hairline, in the tune and
    the last check, so a forehead that sits back is no longer missed; it stops at the hairline and never goes above .70 of eye to
    chin height (`facetune.py`, L1445, L1447). The brow ridge control
    is built only outward: set in, it showed white beside the outer eye corner (L1446).

## 1.17.49 (2026-12-30)

- Rules from Character Rig Kit commit 7005b25: 1251 rules.
  - Make a person: the wide tuning rounds score their sets side by side (`facetune.py --jobs`, default 4, L1438).
    On one person's real round of 151 sets, scoring took 186 s instead of 617 s, with every score identical; the first
    set is still scored alone when no fit is held, so the fit never depends on which set finished first.

## 1.17.48 (2026-12-30)

- Rules from Character Rig Kit commit 246d28e: 1251 rules.
  - Make a person: hair over the face is scored. The hair check adds `hair over face`, the share of the art's bare
    face skin the model's hair covers, so a style with strands over the brow and eyes is no longer picked for hair
    pulled back; the hair pick and the last check both use it (`hairlike.py`, `facemake.py`, L1437).

## 1.17.47 (2026-12-30)

- Rules from Character Rig Kit commit c4aadc9: 1250 rules.
  - Make a person paints again. On 1.17.46 every face stopped at the paint step with an error, before any tuning:
    two things in `facebake.py` shared one name. The paint now matches the paint from before that change pixel for
    pixel (L1433). Update from 1.17.46 before making a person.
  - Face points sit on the face. Some points of the face, brow points among them, were tied to the back of the head
    when no front skin was close enough; they now tie only to the front skin under them (`facefit.py`, L1434), so the
    fit moves the brow, not the skull, and the hair check reads the brows where they are.
  - The hair step runs. Since 1.17.41 it stopped with an error after all the tuning, as it named its folder wrongly
    (`facemake.py`, L1435).
  - The hair picked keeps the face's paint. The head with the picked hair lost its skin paint when its folder was
    copied, so the last check scored a face with no paint; the pictures now travel inside it, and a render that finds
    a picture missing stops and says so (`hairswap.py`, `tunerender.py`, L1436).

## 1.17.46 (2026-12-30)

- Rules from Character Rig Kit commit 08a4ac5: 1246 rules.
  - Make a person: every profile the art has. Give a person `"sides": [{"art": picture, "facing": "right"}]` and the
    gate scores each other profile as it scores the side, and the side passes only if all of them do (`facemake.py`,
    L1432). No face is the same on both sides.

## 1.17.45 (2026-12-30)

- Rules from Character Rig Kit commit 9ab4971: 1245 rules.
  - Make a person: three-quarter pictures. Give a person `"quarters": [{"art": picture}]` and the gate scores each
    one: the head is rendered at the picture's own turn (found to half a degree), then its eyes, nose, mouth and brows
    and its far cheek line, band by band from forehead to chin plus the worst short stretch, are each held to the bar
    (`quartercheck.py`, L1429). A face that passes from the front and the side can no longer pass with a dent beside
    the eye or a puffy cheek at three-quarters.
  - Make a person: new dials that move the three-quarter cheek line beside the eye, at the cheek and from the mouth
    to the chin, in or out (`quarterfill.py`, L1430), and the tuner scores every three-quarter picture each round, so
    a side point is never bought with the cheek (`facetune.py --quarter`, L1431). Rebuild a person (`--from build`)
    to get the new dials. `mpbatch.py` reads many renders' face points and classes with MediaPipe opened once.
  - Models: long kit files are split into parts kept beside them; Python held to SonarQube's complexity limits.

## 1.17.44 (2026-12-30)

- Rules from Character Rig Kit commit a80475b: 1241 rules.
  - Make a person: the eyes are turned to the art's gaze before the tune as well as after it, so the tuner scores the
    side eye the finished head will have instead of one looking straight ahead (`facemake.py`, L1428).

## 1.17.43 (2026-12-30)

- Rules from Character Rig Kit commit abda3fe: 1240 rules.
  - Make a person: the eye-front setting moves the lids as far as the eyeball they touch, so a tuned eye no longer
    shows its ball below the lower lid from the side (`eyefront.py`, L1427). Rebuild a person tuned with eye-front
    above 0.4 on an earlier pack.

## 1.17.42 (2026-12-30)

- Rules from Character Rig Kit commit 501aeba: 1239 rules.
  - Make a person: a profile whose points are all squeezed between the nose and the lip is refused instead of passed
    (`profilemarks.py`, L1425). Crop a side picture to the head.
  - Make a person: a tune stops its every-dial rounds once one gains less than 0.02, so long tunes spend their time
    where the gain still is (`facetune.py`, L1426).
  - Models: the rig viewer's script moved into rig/viewer*.js beside the page; tools share tools/program.mjs.

## 1.17.41 (2026-12-30)

- Rules from Character Rig Kit commit 112cab9: 1236 rules.
  - Make a person: a headset view of a finished person, for each eye at life size from 1 m, and again from 0.4 m
    to show how fine the skin picture is up close (new `vrview.py`, L1420 and L1421).
  - Make a person: the hair render writes its own exact hair mask, and the hair score reads it instead of guessing
    (L1422).
  - Make a person: the hair step tries every hairstyle in every CC0 or CC-BY hair pack on the finished head and keeps
    the one most like the art's hair (new `hairswap.py`, L1423). A CC-BY style writes its author's credit into the
    person's spec. Pictures with a broken colour profile load, styles fitted by shear boxes build, and a style that
    does not build is left out (L1424). Needs app 1.11.7 for the extra packs.
  - Models: stacked level shelves are measured and failed (`shelfcheck.py`, L1250); robes get two legs, a lone mouth
    corner builds, armless figures rig and a foot with no sole gets a toe (L1211 to L1214); a wing bends at every
    joint (L1354); every code file passes Prettier, ESLint and Ruff, and a spec's formula is read by a safe parser
    (L1366 to L1368).

## 1.17.40 (2026-12-29)

- Rules from Character Rig Kit commit 56d9e5b: 1222 rules.
  - Make a person: the catchlight is found in the brightest 3% of the art's iris, so a pale iris keeps its glint
    (`irispaint.py`, L1413).
  - Make a person: the eye socket seen past the eyeball's outer corner is a wet pink, not a black sliver
    (`applyface.py`, L1414).
  - Make a person: the hair is scored from the front with it on (shape, hairline, colour, dark patches) and held to
    the level at the gate (new `hairlike.py`, `facemake.py`, `tunerender.py` HAIR=1, L1415). A face whose hair is
    unlike the art's now fails the gate.
  - Make a person: the hair render is framed wide enough for a tail, colourless blotches are scored (grey patches),
    and a new hair step brings the hair to the art's colour before the gate (`hairtone.py`, L1416).
  - Make a person: the hair render keeps the clothes on, and the hair's colour is set from the side as well as the
    front, so the side's hair is no longer pushed past the art's colour (L1417).
  - Make a person: the hair is pictured from just above the crown down to the shoulders only, never the chest (L1418).
  - Make a person: a face expression no longer pushes the chest out through the clothes (each face shape is the
    smoothed body plus only its own movement, and the build stops if one moves skin it should not); rebuild any
    person made with an earlier pack (L1419).

## 1.17.39 (2026-12-29)

- Rules from Character Rig Kit commit c233554: 1217 rules.
  - Make a person: the tune also tries half a step on every dial it has moved, and refuses a step that drops one
    part by more than 0.05 for a value gain under 0.05 (`facetune.py`, L1411).
  - Make a person: the iris is lifted below the pupil by the art's own ratio and carries the art's catchlight where
    both art eyes agree on it (`irispaint.py`, L1412).

## 1.17.38 (2026-12-29)

- Rules from Character Rig Kit commit 2879dfa: 1215 rules.
  - Make a person: each fit level sets the most tuning rounds (`specs/fit-levels.json`: realistic 12, lite and
    normal 4), and `facemake.py` takes the level's when no round count is given; the tune still stops after two flat
    rounds (L1410). App 1.11.6 stops asking for 4 rounds.

## 1.17.37 (2026-12-29)

- Rules from Character Rig Kit commit 94e32d2: 1214 rules.
  - Make a person: the side light is chosen by its tone and likeness, never by the side eye's reading, and a lower
    light is tried too; its first looks render only the side, so the search is no slower (`facetune.py`, L1408,
    L1409).

## 1.17.36 (2026-12-29)

- Rules from Character Rig Kit commit 5141878: 1213 rules.
  - Make a person: the fit no longer shrinks the nose away, and a new tune key rounds the nostril wing with its crease
    (`facefit.py`, new `rig/nosewing.py`, L1405, L1406).
  - Make a person: the side picture paints the side of the nose and near the mouth (`facebake.py`, L1404).
  - Make a person: the mouth can be tuned up and down, and a render says when it is asked for a dial the head does not
    carry (`face-dials.json`, `facetune.py`, `tunerender.py`, L1407).

## 1.17.35 (2026-12-29)

- Rules from Character Rig Kit commit 5353fab: 1209 rules.
  - Make a person: the face paint mirrors only the light of the better lit half, so freckles and moles are no longer
    copied in pairs onto both cheeks (`facebake.py`, L1403).

## 1.17.34 (2026-12-29)

- Rules from Character Rig Kit commit 98d71f6: 1208 rules.
  - Make a person: the face paint reads the art near each mouth corner where the art's own drawn corner is, so a
    smiling art's corner is no longer painted a second time above the lip line (`facebake.py`, L1402).

## 1.17.33 (2026-12-29)

- Rules from Character Rig Kit commit 88b5200: 1207 rules.
  - Make a person: the side view's mouth corner is found on the art and scored against the model's, and a new tune
    dial moves the corner back without pushing the lips out (`profilemarks.py`, `facetune.py`, `face-dials.json`,
    L1401).

## 1.17.32 (2026-12-29)

- Rules from Character Rig Kit commit d756483: 1206 rules.
  - Make a person: the inside of each eye socket is painted the eye white and given a plain material, so a small gap
    between lid and eye at the outer corner reads as a soft shadow instead of red skin (`facebake.py`,
    `applyface.py`, L1400).

## 1.17.31 (2026-12-29)

- Rules from Character Rig Kit commit a0faee0: 1205 rules.
  - Make a person: a new tune dial brings each eye, its lashes and the lids round it forward together, 4.8 mm at
    most, so the side view's lids can reach the art's (`eyefront.py`, L1399).
- Ships `checks/hornseat.mjs`, which `checks/glbcheck.mjs` now imports (a horn's seat on the head, from the rig kit).

## 1.17.30 (2026-12-29)

- Rules from Character Rig Kit commit 22c9040: 1199 rules.
  - Make a person: the profile's eye corner mark is read from the art's own side eye opening instead of guessed from
    the face's proportions, so the side eye and brow are fitted at the art's height (`profilemarks.py`, L1398).

## 1.17.29 (2026-12-29)

- Rules from Character Rig Kit commit 69d20eb: 1198 rules.
  - Make a person: faint front art (brow tails, lids at a glancing angle) is painted instead of blurred over, the
    red-strand rule works only near the hair, each eye's opening is guarded, and only an eyeliner on the rim is kept
    (`facebake.py`, L1397).

## 1.17.28 (2026-12-29)

- Rules from Character Rig Kit commit 6d3d33e: 1197 rules.
  - Make a person: the upper lashes lift 0.5 mm at most, so no bare lid shows between lashes and eye from the front
    (`lashlift.py`, L1396).

## 1.17.27 (2026-12-29)

- Rules from Character Rig Kit commit cefae36: 1197 rules.
  - Make a person: the light is picked by the face's own scores as well as its lightness, so it no longer costs the
    face (`facetune.py`, L1394); the eyeballs can come forward up to 0.5 mm (`tunerender.py`, `facetune.py`, L1395)
    and the upper lashes can lift up to 1 mm (`lashlift.py`, `facemake.py`, L1396), so a side eye opens like the
    art's.

## 1.17.26 (2026-12-29)

- Rules from Character Rig Kit commit 60b2b5e: 1195 rules.
  - Make a person: the tune can fill the throat under the chin without widening the jaw (`throatfill.py`,
    `facemake.py`, `facetune.py`, L1393), and a round no longer retries every dial right after one that tried them
    all, which cost one run 16 minutes.

## 1.17.25 (2026-12-29)

- Rules from Character Rig Kit commit 9a442a4: 1194 rules.
  - Make a person: a tune stops once two rounds in a row each gain almost nothing, instead of running on until its
    step is smallest (`facetune.py`, L1392). A recent run spent 20 minutes on a round that gained 0.001.

## 1.17.24 (2026-12-29)

- Rules from Character Rig Kit commit c90cc4d: 1193 rules.
  - Make a person: a painted eye has no shine, so its pupil renders black and the iris shows its own colour
    (`applyface.py`, L1391).

## 1.17.23 (2026-12-29)

- Rules from Character Rig Kit commit 9d60fa0: 1192 rules.
  - Make a person: the gate scores the side on the finished head, laid by the tune's saved fit, instead of the
    tuner's last reading (`facemake.py`, L1386); the side render turns the eyes up to 10 degrees toward the camera,
    as a profile's art often looks a little toward the viewer, in side renders only (`tunerender.py`,
    `facetune.py`, L1390).

## 1.17.22 (2026-12-29)

- Rules from Character Rig Kit commit 055c6e2: 1190 rules.
  - Make a person: a tune saves its fit on the art and can hold an earlier one, so scores compare (`facetune.py`,
    L1385); the front scores the jaw's width at four heights, so a square jaw shows (`frontcheck.py`, L1387); the
    side eye counts a dark, brown or purple iris in its opening, finding its front by walking from the white to the
    skin (`facetune.py`, L1388, L1389). Side eye scores drop where the iris was read short before.

## 1.17.21 (2026-12-29)

- Rules from Character Rig Kit commit 567c319: 1186 rules.
  - Make a person: the side scores the nose's bridge by how its outline bends from the art's, so a hump is seen
    (L1383), and the side render is laid on the art once at the tune's start and held, so a nose dial no longer
    shifts the throat's score (L1384) (`facetune.py`).

## 1.17.20 (2026-12-29)

- Rules from Character Rig Kit commit b17e54c: 1185 rules.
  - Make a person: a part that passes is kept, so the tune no longer gives it away for the others (`facetune.py`,
    L1381), and a saved head carries its own face, iris and hair pictures, so the next person's run never changes
    it (`applyface.py`, `skintone.py`, `eyegaze.py`, L1382).

## 1.17.19 (2026-12-29)

- Rules from Character Rig Kit commit e9fe9bc: 1183 rules.
  - Make a person: the light's search starts from a look at five turns by three fills of the side light, and steps
    from the best, so it no longer stops near a better light (`facetune.py`, L1380).

## 1.17.18 (2026-12-29)

- Rules from Character Rig Kit commit 9e522f0: 1182 rules.
  - Make a person: the light is set to the art's light and shade first, in rounds of its own, and then held while
    the shape is tuned, so a darker side can no longer buy likeness (`facetune.py`, L1379).

## 1.17.17 (2026-12-29)

- Rules from Character Rig Kit commit d5759a6: 1181 rules.
  - Make a person: the neck's place is fitted with the face and tuned, over a profile that runs down the throat, and
    the side scores the throat and the fold under the lower lip, so a throat set back no longer makes the chin jut
    (`facefit.py`, `facemake.py`, `facetune.py`, `specs/face-dials.json`, L1378).

## 1.17.16 (2026-12-29)

- Rules from Character Rig Kit commit c216c9c: 1180 rules.
  - Make a person: the chin is matched to the art front and side. The front check scores the chin's width, the
    jaw's width and the chin's height as parts of their own; the side chin is scored round its underside; the tuner
    moves the jaw's jut dial at most 0.4 (`frontcheck.py`, `facetune.py`, L1377).

## 1.17.15 (2026-12-29)

- Rules from Character Rig Kit commit 5f93995: 1179 rules (from 1179).
  - Make a person: the side render is laid on the art without the estimated eye corner, so moving the eye no longer
    shifts the whole face; the side eye is its opening (white and iris between the lids), scored on its size and its
    place, so a shut eye fails and a longer, more open eye scores best (`facetune.py`, L1376).

## 1.17.14 (2026-12-29)

- Rules from Character Rig Kit commit 0ae3a62: 1179 rules (from 1176).
  - Make a person: a slider's two ends are never on together in the tuner (L1373); the side view's eye (its lids,
    lashes and iris) is scored against the art as a part of its own and left out of the whole side likeness, which
    had rewarded a closed eye (L1374); the tuner moves the lid dials at most 0.4, so a lid keeps a human shape
    (L1375) (`facetune.py`).

## 1.17.13 (2026-12-29)

- Rules from Character Rig Kit commit ed76f74: 1176 rules (from 1175).
  - Make a person: each eye's opening, lid to lid, is scored against the art as a part of its own, and the tuner
    works toward it, so a half shut eye no longer passes (`frontcheck.py`, `facetune.py`, L1372).

## 1.17.12 (2026-12-29)

- Rules from Character Rig Kit commit c247b3e: 1175 rules (from 1174).
  - Make a person: lips are matched to the art. The front check scores the upper lip's height, the lower lip's and
    the mouth's width as parts of their own, and the tuner works toward them and the profile's lips
    (`frontcheck.py`, `facetune.py`, L1371).

## 1.17.11 (2026-12-29)

- Rules from Character Rig Kit commit b5db1d8: 1174 rules (from 1173).
  - Make a person: the face renders that are scored show the paint's own colours (Standard view, not a film look
    that greyed the skin and sent the tone step chasing red) (`tunerender.py`, L1349); the tuner values each set of
    dials by how far all its parts fall short of the fit level, so it no longer trades one part away for another or
    stalls on the worst part (`facetune.py --bar`, L1370).

## 1.17.10 (2026-12-29)

- Rules from Character Rig Kit commit 062aed3: 1173 rules (from 1169).
  - Make a person: the side picture no longer paints over the front's brows, eyes and mouth, so brow tails and the
    outer eyeliner are kept (`facebake.py`, L1346); the lash set is picked to match the art's own lashes
    (`facemake.py`, `specs/lash-styles.json`, L1347); the art's lash strands are not painted on the lids, where they
    doubled the built lashes into a dark ring (`facebake.py`, L1348).
  - A horn, crest or helmet must not move against the head bone in any move (`hornride.py`, L1353).

## 1.17.9 (2026-12-29)

- Rules from Character Rig Kit commit d45014d: 1169 rules (from 1168).
  - A four-legged hoofed model must bend its front leg at the knee, never fold it at the elbow; `glbcheck.mjs` runs
    the knee check on every four-legged model, and animals with paws are named with `--paw` (`kneeway.mjs`, L1352).
    Older hoofed models with this fault now fail.
- App 1.11.5 installs a rules pack's `kit/` and `checks/` with it, so these fixes reach Make a person and Rig it.

## 1.17.8 (2026-12-28)

- Rules from Character Rig Kit commit 1bfb120: 1168 rules (from 1165).
  - The face fit stops with a plain message when the side picture's profile runs to its box edge on most rows (no
    clear ground and no green screen), instead of painting the side of the head far back (`facefit.py`, L1345). App
    1.11.4 keeps Make a person's pictures clear.
  - A four-legged model fails when a hind leg drags tail hair or pulls a sheet of tail skin in a walk or run
    (`taildrag.py`, L1350).
  - A model with wing joints must carry `fly` and `flyattack` moves (`flymoves.py`, L1351).

## 1.17.7 (2026-12-28)

- Rules from Character Rig Kit commit bb188ab: 1165 rules (from 1158). Five fixes from the first full person runs:
  - A light red brow in the profile is no longer painted as a second brow tail (`facebake.py`, L1329).
  - The chin's foot (152) is marked under the chin, where the model's own sits, so the tuner no longer pulls the
    chin forward and leaves the jaw short (`profilemarks.py`, L1340). Find a person's side marks again.
  - A warm, flushed skin is toned, held to 0.7 to 1.4 a pass, and refused only past 0.5 to 2.0 (`skintone.py`,
    L1341).
  - The profile's nose and chin are scored by their own outline, and the side score is the lowest of those and the
    likeness, so a stepped nose no longer passes (`facetune.py`, L1342).
  - An ear's fold is no longer taken for stray hair, which stopped a run at the paint step (`hairspot.py`, L1344).
- Two troop fixes: legs at rest are judged by a winding test with fold points confirmed in every frame
  (`moveclash.py`, L1339), and tail hair hanging free once the dock is taken out is not counted as rump
  (`haunchcheck.py`, L1343).

## 1.17.6 (2026-12-28)

- Rules from Character Rig Kit commit 98d8bd7: 1158 rules (from 1157). A face's gate takes the lowest of the scores
  `frontcheck.py` names in `parts.json`, never the lash and skin readings written beside them: the art's own lash
  darkness (0.365) had been read as a part, so no face could pass (`facemake.py`, L1328). Make a person needs this.

## 1.17.5 (2026-12-28)

- Rules from Character Rig Kit commit 6c6f3b2: 1157 rules (from 1156). Two animals drawn side by side have their
  shared visible eye judged once for both: eyes closer than half the smaller radius count together, and touching eyes
  stay apart (`eyeart.py`, L1338).

## 1.17.4 (2026-12-28)

- Rules from Character Rig Kit commit efabe0a: 1156 rules (from 1155). A four-legged model fails if its thigh swings
  more than 74 degrees in a walk or run, or its tail holds more than 0.15 of the rump's skin (new `haunchcheck.py`,
  L1337): the rump moves with the thigh, not as a shell.

## 1.17.3 (2026-12-27)

- Rules from Character Rig Kit commit 0c0f446: 1155 rules (from 1154). A stance fit that folds the skin longer than
  0.28 of the height fails (new `fitcrease.py`), and `quadstance.py` fits sideways more gently (L1336).

## 1.17.2 (2026-12-27)

- Rules from Character Rig Kit commit 68b6a70: 1154 rules (from 1150). The whole body, not only the face, is held to
  its fit level in front, side and back, or the owner signs an exception for that build (new `bodyfloor.py`, run by
  `glbcheck.mjs --deliver`, L1333; the one who may sign goes in `kit/specs/owner.json`, `{"owner": "<name>"}`, which
  this repository leaves for each user to write). Art sheets are cut where the figures are, not in equal thirds that slice wings and
  tails (L1334), and a body is modelled no longer than it is drawn (L1335).

## 1.17.1 (2026-12-27)

- Rules from Character Rig Kit commit 005fc02: 1150 rules (from 1148). Later tune rounds in `facemake.py` score the
  dials on the toned and gazed face the gate sees, not the bare paint (L1327). Horns with bones of their own are left
  out of the flat head check, as ears and feelers are (L1332).

## 1.17.0 (2026-12-27)

- Rules from Character Rig Kit commit 2ed2d51: 1148 rules (from 1134). Three fit levels, each a floor: lite 0.80,
  normal 0.90, realistic 0.95 (`kit/specs/fit-levels.json`, `kit/tools/fitlevel.py`, L1324). A face is judged part by
  part, placed by the eye corners, with its gaze, skin colour and lashes (`frontcheck.py`, new `eyegaze.py` and
  `skintone.py`, L1324, L1325), and the front picture gets its own light in the tuner (`facetune.py`,
  `rig/tunerender.py`, L1326). A person's head is grown to the art, the body fitted around it, and the Original, PC and
  Phone versions made with the head kept whole (new `headgrow.py`, `headsize.py`, `personbody.py`, `persontiers.py`,
  L1320 to L1323). A drawing in another pose is scored in that pose by turning only the model's joints and the
  camera (new `drawnpose.py`, L1330), and a four-legged stance, mane and tail are fitted to the front and back drawings
  (new `quadstance.py` and `flatfit.py`, L1331).
- The base bodies `facemake.py` starts from: `kit/specs/base-female-human.json` and `base-male-human.json`.
- MakeHuman's CC0 talking-face packs and lash pack, byte for byte as published by the MakeHuman Community, each pinned
  by its SHA-256, with a `SOURCES.json` naming its source, author and licence: `kit/third_party/makehuman/face/`
  (`faceunits01.zip`, `visemes02.zip`) and `kit/third_party/makehuman/lashes/eyelashes01_cc0.zip`. Amazing3D app 1.11.0's
  Make a person needs this pack.

## 1.16.0 (2026-12-27)

- Rules from Character Rig Kit commit 4251dbe: several rebuilds are worth more read together than picked from (L1275).
- First shapes read their closest finished models: new `kit/tools/learned-company.npz` (plain number arrays, read with
  `allow_pickle` off, copied byte for byte), with `bodysense.py`, `bodyteach.py`, `experience.py`, `ownshape.py` and
  `learned-shapes.jsonl`. All go together.

## 1.15.0 (2026-12-27)

- Rules from Character Rig Kit commit 01939b6: 1133 rules (from 1120): a leg the outlines place far from the body is
  still a leg (L1273); outlines do not say how deep a body is, finished models do (L1274); an animal's legs stand still
  while it breathes, the breath goes in the ribs (S156, L1263, L1300); leg joints and worn pieces are checked in motion
  (L1301, L1302); ears, the importer's bone marker, side-facing eyes, cloaks and straps are read right (L1260 to L1262,
  L1290, L1303); darker skin, temple hair and grey stubble are not stray hair (L1316).
- First shapes with real bodies in them: new `kit/tools/bodysense.py` and `kit/tools/bodyteach.py`, with the learned
  numbers they read, `kit/tools/learned-bodies.npz` (plain number arrays, read with `allow_pickle` off, copied byte for
  byte); `carve.py`, `ownshape.py`, `learn.py` and `learned-shapes.jsonl` change with them, and all go together.
- New `kit/tools/legjoints.py`, `clothmoves.py` and `wornoff.py`; `eyegate.py`, `eyepaint.py`, `hindcheck.py`,
  `loosecheck.py`, `flatcheck.py`, `glbcheck.mjs` and the face tools changed.

## 1.14.0 (2026-12-26)

- Rules from Character Rig Kit commit ea0256a: 1120 rules (from 1117): the body is not a limb, and a cut keeps the size
  it was cut at (L1271); a part on a thin stem stays on the body, and a ghost of the outlines does not (L1272); one
  command takes a person from pictures to a gated face, and a beard is not stray hair (L1315).
- First shapes are cut right for four-legged bodies, horns and leaves: `kit/tools/carve.py`, `kit/tools/ownshape.py`
  and `kit/tools/learned-shapes.jsonl` change together and go together.
- New `kit/tools/facemake.py` (pictures to a gated face in one command), with the dial list it reads,
  `kit/specs/face-dials.json`; `kit/tools/hairspot.py` changed.

## 1.13.0 (2026-12-26)

- Rules from Character Rig Kit commit 728e50d: 1117 rules (from 1104): a realistic human may get a working mouth and
  face (L1228); faces fitted to their art by MakeHuman's own face targets and tuned by rendering and measuring (L1288,
  L1289); eyes measured from face points, profiles checked by their own points, lashes and hair as fitted proxies
  (L1280 to L1283); face paint from the art's own skin and irises, dark skin keeping its depth (L1310 to L1314); art on
  a flat one-colour background is cleared, never refused (L1284); a queue checks each input before long work, proves
  why a job waits and puts a time limit on every call (L1285 to L1287).
- New build tools in `kit/tools/`: `facefit.py`, `facetune.py`, `facebake.py`, `irispaint.py`, `frontcheck.py`,
  `profilemarks.py`, `hairspot.py`, and `mpmarks.py` and `hairseg.py` (these two use MediaPipe and its own model files,
  which you download from the address in each tool's opening notes); in `kit/rig/`: `applyface.py`,
  `mhbody.py`, `tunerender.py`. `facelike.py`, `clothslide.py` and `rig/human.py` changed.
- The studio: machine damage (parts bend, break off and fall; Make it breakable; breakable pieces tagged in the
  library), with the Rapier physics engine (`amazing3d/engine/rapier3d.min.js.gz`, Apache 2.0, licence beside it);
  realism (real materials, water ripples near the eye); toolbars where you want them, My tools and pop-outs that
  remember their screen; readable drop-downs on Linux; the Author draws once per edit; more help and cues.

## 1.12.0 (2026-12-25)

- Rules from Character Rig Kit commit fe4bbeb: 1104 rules (from 1097): every model ships a Slow version for slow devices
  that saves bytes, never the face (S46, L1226); every production step cleans up after itself (S47, L1225); a face
  check fails on a blank shot (L1227); posing a model hundreds of times runs a slice a frame (L1223); a check that needs
  a skeleton says it does not apply to a model without one (L1224); what hangs free in the side view is as wide as it
  is deep (L1270).
- `kit/tools/carve.py` takes `--loose` and `--loose-tall` (off by default), and `kit/tools/ownshape.py` passes
  `--loose`, so a hanging braid tip no longer leaves a flat disc: the two go together. `kit/tools/recipe.py` cleans up
  after every run; `checks/limbcheck.py`, `checks/stretchcheck.py`, `checks/glbcheck.mjs` and `checks/tracker.mjs`
  follow the new rules.

## 1.11.0 (2026-12-25)

- The studio's Brushes panel (`amazing3d/studio/brushes.js`, `studio/paint.js`, `sculpt.mjs`, `parts.mjs`, new): sculpt
  with grab, smooth and inflate, mirrored; paint and pick colours on the model; clear a painted eye; paint a model from
  its front, side and back art; keep a piece on a parts shelf and add it to another model. `amazing3d/project.mjs` keeps
  these edits (up to 1,000) and undo no longer replays the whole journal.
- The self-run recipe book (`amazing3d/selfrun.mjs`) takes recipes of models their owner approved, never counted as a
  pass, lends a family it does not know the recipes of its body plan, and a draft writes the recipe that makes its
  start. `amazing3d/SELF-RUN.md` and `amazing3d/STUDIO-GUIDE.md` say how. Rules unchanged: 1097.

## 1.10.0 (2026-12-24)

- Rules from Character Rig Kit commit cbe236e: 1097 rules (from 1095): what was learned is used only where it wins on
  models it never saw (L1248); several rebuilds, the best one kept, beat any one way of building (L1249).
- New in `kit/tools/`: `ownshape.py` (a shape built from approved models, no shape model needed), `learn.py` and
  `experience.py` (the kit learns offline), and `learned-shapes.jsonl`, the data `experience.py` reads by name: numbers
  and file fingerprints only, no names, pictures or models. It goes as it is, with the same word checks as the tools.
- `kit/tools/bodystart.py` knows a lighter copy by its own file name, so a home folder whose name looks like one no
  longer hides every model.

## 1.9.3 (2026-12-24)

- Rules from Character Rig Kit commit 8923313: 1095 rules (from 1091): more views make more shapes, not better ones, so
  far (L1233); a generated shape is finished by tool, and a finish must earn its place (L1234); a fault in the tools is
  never blamed on the art (L1235); a finish that breaks off never costs the shape (L1236).
- New in `kit/tools/`: `shapefinish.py` (finishes a generated shape against its art). `makeshape.py` gains more tries
  and `--finish`, which uses `shapefinish.py`, `threefit.py` and `shapematch.py` beside it; `triposgrun.py` changes to
  match.

## 1.9.2 (2026-12-24)

- Rules from Character Rig Kit commit 0b84da9: 1091 rules: a painted back is lit along its outline, so the side picture
  paints the skin that turns away from it (L1247). `kit/tools/shapepaint.py` follows it: no pale bands down a figure's
  side.

## 1.9.1 (2026-12-24)

- `amazing3d/help/avalon.js` no longer links a private web page from a comment; it points to `docs/AVALON.md`. The
  publish now refuses any file that links a private page, so the repository stands on its own. Rules unchanged: 1090.

## 1.9.0 (2026-12-24)

- Rules from Character Rig Kit commit 79d68c8: 1090 rules (from 1084): a rebuilt shape is measured against the real one
  in 3D, not by its outline (L1241); a shape is bent to all three views at once, coarse to fine (L1242); a build begins
  from the approved model closest to the art (L1243); settings are proven on finished models nobody chose them on
  (L1244); hands and feet come from an approved model, set at the art's own joints (L1245); a picture paints only the
  skin it can see, and hidden skin takes its paint along the skin (L1246).
- New in `kit/tools/`: `shapepaint.py` (paints a finished shape from its front, side and back pictures, with no AI and
  no graphics card), `shapematch.py`, `threefit.py`, `bodystart.py`, `partstart.py` and `practice.py`; `recipe.py`
  gains three steps.

## 1.8.0 (2026-12-23)

- Rules from Character Rig Kit commit 0e0758d: 1084 rules (from 1079): every leg of a many-legged model is one skin
  with the body (L1222); a shape is made by one guarded tool with pinned, licence-clean parts, stood with the turn it
  was scored in, and the layover chooses its seed (L1230 to L1232); a face is held feature by feature, each eye, each
  brow, the nose and the mouth (L1240).
- New in `checks/`: `facemarks.py` (the face's features found and measured); `facegate.py` takes `--marks`;
  `hindcheck.py` takes `--every` for a model with many legs.
- New in `kit/tools/`: `makeshape.py` and `triposgrun.py` (make a character's shape from its locked views on this
  machine, with TripoSG run offline), `facemarks.py`; `repair.py` gains a legs check.

## 1.7.1 (2026-12-23)

- Rules from Character Rig Kit commit 941a006: 1079 rules (from 1076): a leg that is a mesh of its own is joined into
  the body (L1210); a failed check meets its known fix before a person sees it, and the fix stays only if it helps
  (L1220); a skin check that cannot find the skin is no pass (L1221).
- `checks/skinholes.py` takes `--skin auto`: the mesh named body, else the biggest mesh, so a model whose meshes have no
  names is checked instead of skipped.
- `kit/tools/repair.py` (new): runs the checks on a finished model file, applies each fault's known fix and keeps it
  only when it helps; `kit/tools/recipe.py` gains a repair step; `kit/tools/limbjoin.py` takes `--limbs auto`.

## 1.7.0 (2026-12-23)

- New folder `kit/`: the rig kit's build tools, `kit/tools/*.py` (121) and `kit/rig/*.py` (28), from Character Rig
  Kit commit ac8dfd5, so an app can run a whole build as well as the checks. Published with comments left out and
  kit-author names replaced; every file compiles; a secret scan of the tree found nothing.
- `kit/rig/textures/`: the four Poly Haven cloth textures under CC0 with their sources file. The kit's own painted
  textures, its picture tools, its own rules file, viewer and moves file are left out (the README says why).
- Rules unchanged: 1076.

## 1.6.0 (2026-12-22)

- The Node checks join `checks/`: `glbcheck.mjs` (the hand-over check for any model file, glTF 2.0 rules, budgets
  and the built-model rules) and `a3dpack.mjs` (the delivery package check, L1111), with `artaudit.mjs` and the
  optional `tracker.mjs` hook they use. Each is published with its comments left out and passes its own `--self-test`
  as published. Rules unchanged: 1076.

## 1.5.0 (2026-12-22)

- Rules from Character Rig Kit commit ac8dfd5: 1076 rules (from 1035), L1140 to L1148, L1173 to L1178 and L1185 to
  L1206, and standards S152 to S155. Among them: a model's eyes, face, arm paint and back legs are each held by a gate
  on the very file that ships (S152 to S155); the art's painted eyes are cleared before paint and the built eyes go on
  the art's eyes (L1190); tail paint stays on the built tail (L1191, L1192); nothing a shape run leaves loose is built
  (L1193); a floating piece is measured at the surface (L1200); a four-legged animal's back legs are checked for form,
  attachment and movement (L1206).
- 17 new files in `checks/`: the gates `eyegate.py`, `facegate.py`, `hindcheck.py` (with `hindshots.py`),
  `loosecheck.py` and `stretchcheck.py`; the fixes `eyefill.py`, `tailfill.py`, `dropbits.py`, `armpaint.py`,
  `armclean.py`, `armskin.py`, `handsolid.py`, `lockend.py`, `rimskirt.py`, `ponytail.py`; and `glbio.py`, the
  glTF reader they share. The README lists each.
- The checks already here follow the Rig Kit's newer versions: `layover.py`, `facelike.py`, `faceshape.py`,
  `limbcheck.py`, `orthoshot.py`, `shapetrim.py`, `limbwiden.py`, `slimlimb.py` and `skinholes.py`.

## 1.4.1 (2026-12-21)

- **Fix: the studio's Versions and Fit to Art find the open piece.** The page keeps its file links (library, free
  shelf) in an inert template, and the studio looked for them where a template's links never are, so Versions said
  every piece "is not a single model file", even one with its Original, PC and Phone files. The studio now reads the
  links from the template (`amazing3d/studio/studio.js`, `amazing3d/studio/amazing3d.js`; Shadows of the Corn lesson
  PZ-192, Harness Kit 2.32.0). Rules unchanged: 1035.
- **Easier with a keyboard or a screen reader.** The menu bar's Search everything button is named by the words it
  shows; the Author controls and the scrolling picture prompts can be reached with Tab; the green "Made" mark in
  Versions has enough contrast. The page also fills the whole screen on phones with rounded corners.

## 1.4.0 (2026-12-16)

- **Core rule: base bodies wear swimwear (L1172).** Every art request for a base body (the clothes-off view set) asks
  for a plain, modest sporty bikini on a female character and plain swim trunks on a male character. The studio's
  7-view prompt (`amazing3d/studio/viewset.js`), the help pack and `amazing3d/STUDIO-GUIDE.md` say so.
- Rules from Character Rig Kit commit 3eee044: 1035 rules (from 1022). New among them: L1172 above; a base body fitted
  to the art's proportions before its clothes (L1180); worn pieces and the skin under them (L1166 to L1168, L1181,
  L1183, L1184); a fitted limb keeps its direction and helper bones (L1182); a hole a pose shows is capped in the
  finished file (L1171); a thinned face keeps its eye sockets and the Phone cut spends its budget where players look
  (L1169, L1170); a base body's saved slider value is the value it shows (L1165).

## 1.3.0 (2026-12-14)

- Rules from Character Rig Kit commit ba8bc3b: 1022 rules (from 1009). New among them: a model goes out as one checked
  package with its dressed budget (L1111); the head is measured against the art before any face work (L1120); the
  face's own edges are checked with the hair hidden (L1130); bones added by menu or plain words, a side guessed wrong
  mirrored (L1150); a model with no art views rigged through its own look (L1151); face points picked on the model and
  hand-painted weights reach the build (L1152); a box and block-out from the art lock a shape (L1153); any shape made
  game-ready under budget with its head untouched (L1154); a drawing made a solid with its holes and colours kept
  (L1155); a finished head's paint baked back into the texture (L1160); a mirrored bone that moves no skin stays that
  way (L1161); a moved part reads its paint where it came from (L1162); a body's skin closed before the rig, wherever
  the hole came from (L1163).
- `checks/faceshape.py`: the face's shape checked with the hair hidden, against the art, front and side (L1130).
- `checks/skinholes.py`: finds every hole in a finished model's skin and says where it is.
- `checks/holefill.py`: a fix, not a check: closes the holes in a body's skin before the rig is built (L1163).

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
