# Amazing3D app: release notes

Each version's section is what the update window shows, signed with the app key. Newest first. The first line of the
window names the version; write the rest for the person deciding whether to install now.

## 1.11.13 (2027-01-01)

- **Each person keeps their own pictures**: the turned and other-side pictures are now copied into that person's work
  folder, so making the next person can no longer change the pictures a saved face is checked against.

## 1.11.12 (2027-01-01)

- **Your person's game files keep the face you approved**: the PC and Phone versions made by Make a person now carry
  the resting expression the face was checked in, so eyelids, brows and lashes sit as they do in the preview instead of
  a wide stare.
- **Skin tone from your picture**: the base skin tone is now read from the cheeks in your front picture instead of
  starting from one fixed light tone.

## 1.11.11 (2026-12-30)

- **A braid's tie keeps its colour**: a band colour set for a person (the "band" setting in the person file, for a
  braid's hair tie) is no longer dropped when you press Make again.

## 1.11.10 (2026-12-30)

- **More pictures, a more exact face from every angle**: Make a person now takes three more pictures, all optional:
  the face turned a little one way, turned a little the other way, and the head from its other side. The face is held
  to each one you give: it is tuned against the turned pictures every round, and checked against both sides before it
  counts as made. A picture added, changed or taken away starts a new face, and so does the first Make after this
  update.
- **The hair step says what it is doing** while it runs, and the finished person now always carries the hairstyle
  picked for it.

## 1.11.9 (2026-12-30)

- **The hair credits are back in NOTICE**: the rules release after 1.11.7 rewrote NOTICE from an older copy and
  dropped the hair pack credits, so the installed app's NOTICE did not name Elvaerwyn. They are restored, and the copy
  the rules releases write from now holds them too.

## 1.11.8 (2026-12-30)

- **Credits travel with the app**: the desktop app now carries LICENSE and NOTICE beside its tools, so the credit a
  CC-BY hairstyle needs (Elvaerwyn's hair02 pack) is in every install, not only in the repository.

## 1.11.7 (2026-12-30)

Make a person can choose from 56 hairstyles instead of 10.

- **More hairstyles**: setting up the person tools now also downloads the MakeHuman community hair packs hair01 (25
  styles, CC0) and hair02 (21 realistic styles by Elvaerwyn, CC-BY), each checked against its fingerprint. With rules
  1.17.41 or newer, Make a person tries every style on the finished head and keeps the one most like the art's hair.
  A person wearing an Elvaerwyn style carries the credit to show with her (see NOTICE). Setting up again downloads
  about 300 MB more.

## 1.11.6 (2026-12-29)

Make a person tunes a realistic face until it stops getting better.

- **Longer tuning for realistic faces**: Make a person no longer stops the tune after 4 rounds. The rules pack now
  sets how many rounds each fit level gets (realistic 12, lite and normal 4), and the tune still ends early once two
  rounds in a row barely change the face. Most realistic faces were still improving when round 4 ended. A realistic
  Make can take about 30 minutes longer. With a rules pack older than 1.17.38 the tune keeps 4 rounds.

## 1.11.5 (2026-12-29)

Rules updates now bring their model tools with them.

- **Rules updates carry the kit**: installing a rules pack now also installs its model checks and the kit tools that
  Make a person and Rig it run. Before, those always came from the app itself, so a fix sent in a rules pack (such as
  1.17.8's stop for a side picture with no clear background) did not reach Make a person until the next app update.
  Every file is still checked against the pack's signed list before anything is installed. A rules pack installed
  by an older app keeps using the app's own tools until you install a rules pack again.

## 1.11.4 (2026-12-28)

Make a person paints the side of the face in the right place.

- **Side paint**: Make a person now keeps the pictures' cleared background clear when it lays them side by side.
  Before, the cleared background turned black, the fit read the picture's edge as the profile, and the side of the
  face was painted too far back: an ear behind the ear and a second eye on each temple. Faces made with 1.11.3 or
  earlier are made fresh on the next Make.

## 1.11.3 (2026-12-28)

Make again after an early stop picks up where it stopped, and a new rules pack makes the face fresh.

- **Make again after an early stop**: when a face stopped before it was painted, pressing Make a person again now
  finishes the steps it had not done. Before, it tried to go on tuning a face that was never built and stopped at once.
- **New rules, fresh face**: after a rules pack update, Make a person starts the face over with the new rules, so the
  side view's marks are found again. With the same rules, pictures and choices, Make again still goes on tuning.

## 1.11.2 (2026-12-28)

Make again really goes on from the tune, and head close-ups lose their green ground.

- **Make again**: pressing Make a person again with the same pictures and choices now goes on from where the face's
  tuning stopped, as it says. Before, the pictures' new save times made it start the face over and lose the tuning.
- **Head close-ups**: a flat background is now cleared from a head and shoulders picture too, where the shirt fills
  the bottom edge. Before, it was left in as "not one flat colour".

## 1.11.1 (2026-12-28)

Make a person now works on Windows, and takes a JPEG.

- **Make a person on Windows**: it stopped within seconds on Windows, as the app handed its tools folder in a form
  Windows cannot follow back up a level in. The app now hands on ordinary folder names, so the person tools find their
  own files.
- **Any common picture**: a face or side picture that is a JPEG or WebP, even one named .png, is turned into a PNG for
  you, and the note says so. Before, it was refused as "not a .png picture".

## 1.11.0 (2026-12-27)

Make a person from two pictures, and pick how closely every model must match its art, with rules pack 1.17.0 inside.

- New in Models: **Make a person** (desktop app, model tools set up). Give a close-up of the face from the front and
  one of the head from the side, say woman or man and the age, and it builds a realistic person on your computer, with
  no AI service and no graphics card: the face is built, painted from your pictures and tuned until it meets the fit
  level, then made into the Original, PC and Phone versions. The person talks and blinks.
- It needs the person tools once, about 1 GB, each file checked against its fingerprint before it is kept. The first
  person takes hours on a laptop; a face that falls short keeps its work, and Make the person goes on from there.
- In **Models**, under **Checks**, each model now has a **Fit level**: Lite (0.80 or better), Normal (0.90 or better,
  the default) or Realistic (0.95 or better, for realistic people).
- The level is the least a match check takes. A check that already asks for more keeps its own bar: the outline check
  still asks for 0.96, so no model passes on a lower score than before.
- The results say which level the model was checked at. Change the level and run the checks again.

## 1.10.14 (2026-12-27)

First shapes that learn from your closest finished models, with rules pack 1.16.0 inside.

- First shape now also looks at the three finished models in your library that are closest to your art, and reads from
  them how wings, legs and clothes stand apart. It only does that when one of them is really alike, and it says so
  under the picture: "your art and your closest finished models". The more finished models you have, the better it gets.
- In our test on 143 finished models, the shape it keeps came out closer to the real one on average.
- It is still a first shape to work on: no face and no fingers.
- If you used Learning before, press Forget everything there, then Practise now: older lessons do not know the new shapes.

## 1.10.13 (2026-12-27)

First shapes with real bodies in them, with rules pack 1.15.0 inside.

- First shape now knows how deep bodies really are. Your three pictures only show outlines, so it used to fill
  everything between them with ovals. A small set of rules learned from 143 finished models now corrects that: necks,
  tails, wings and aprons come out thinner and rounder where they should. It runs on your computer, with no AI service
  and no graphics card.
- Legs that stand far apart from the body stay on.
- It is still a first shape to work on: no face and no fingers.
- If you used Learning before, press Forget everything there, then Practise now: older lessons were taken from the old cut.

## 1.10.12 (2026-12-26)

First shapes that come closer to the art, with rules pack 1.14.0 inside.

- Four-legged animals keep their head and rump. Before, First shape could cut them off a long body.
- Horn tips, leaves and other parts on a thin stem stay on, and losing one no longer stretches the whole figure.
- First shape is quicker again: the outlines are cut once, not twice.
- If you used Learning before, press Forget everything there, then Practise now: older lessons were taken from the old cut.

## 1.10.11 (2026-12-26)

Art on a plain background now works.

- Pictures of a figure on a flat one-colour background, such as plain green, are no longer refused. Before, Make it
  all, Make the model, First shape, Paint it and the Checks all stopped with "not a cut-out". The app now clears that
  background on your computer before the model tools see the picture, including the gaps the figure closes in (between
  an arm and the body, or the hair and the neck), and takes the background's tint off the figure's edge. It says when it
  did this. A picture that is already cut out is used as it is; a busy background is left alone, with a note saying so.
- When Make it all stops before a model is added, the Checks list no longer shows the last model's results as if they
  were the new one's.
- The web edition's postcss is updated to 8.5.35 (npm audit is clean).

## 1.10.10 (2026-12-25)

Better first shapes, with rules pack 1.12.0 inside.

- First shape no longer puts a flat disc on the body where the tip of a braid or the end of a strap hangs free in the
  side picture. It takes a little longer, because the outlines are cut once more. A first shape still has no face or
  fingers of its own.
- On a model with no skeleton, the stretch and limb checks now say they do not apply.

## 1.10.9 (2026-12-25)

- Make it all now stops when a shape, painting or rig it just made cannot be read back, and its last line says why.
  Before, it went on without it: an older model still in the form, or the new one unpainted or unrigged, could be
  added to the library under the new name, and the last line said every step had worked. If a model you made with
  Make it all does not look like its art, make it again.
- The Learning list marks a result as kept only once its model was read.

## 1.10.8 (2026-12-25)

- Fixes a freeze: if Amazing3D was closed while a pane was popped out, the next pop out after starting again froze the
  whole app. Popped-out windows no longer have their place saved, so this cannot happen, and a saved place left by an
  earlier version is passed over. A popped-out window now opens where the page puts it each time.

## 1.10.7 (2026-12-25)

- Amazing3D now cleans up after itself. Each check, Rig it and Paint it removes its temporary files when it ends,
  whether it worked or not, and keeps only its results. Only the rules pack in use and the one Roll back returns to
  stay on disk. When the app starts, it removes what an earlier run left unfinished. Your models, the model and
  shape tools, and the last results are never removed.

## 1.10.6 (2026-12-25)

- On Windows, Put back now closes the popped-out window completely. Before, the pane went back but an empty window
  could stay on screen.

## 1.10.5 (2026-12-25)

- A check's result line passes over Blender's notes that carry a time ("05:14:08 | INFO: glTF import finished"),
  so it shows what the check found.

## 1.10.4 (2026-12-25)

- A check's result line now shows what the check found, not a note from Blender that came after it (the Limbs check
  said "INFO: glTF import finished" instead of its fault).

## 1.10.3 (2026-12-25)

- Popped-out panes now look like the studio. They opened in windows of their own but unstyled, because the window
  had no way to the app's files; each is now made as a window of the app. A pop-out still opens only blank and has
  no app commands, and the pop-outs close when the last app window closes.
- When Make it all stops at the shape or at Paint it, its last line now says why (not enough free memory, say),
  instead of only where.
- While the app checks shape tools from an older setup, the Set up button is hidden, so it cannot be pressed midway.

## 1.10.2 (2026-12-25)

- Make it all can no longer be pressed again while it runs. Its button stayed live between steps, so a second run
  could start on top of the first.
- When Make it all cannot rig a figure, its last line now says why. The reason was written over by the steps after it.
- After an update, shape tools set up by an older app are checked where they are, with nothing downloaded, instead
  of asking for Set up shape tools again. Each weight file's fingerprint is now noted once it is checked, so a later
  rules pack that pins new weights fetches them afresh rather than keeping the old file.

## 1.10.1 (2026-12-25)

- Pop out works in the desktop app. Every pane's Pop out button said the window was blocked, because the app let no
  page open a window. The studio may now open its own blank pop-out windows; any other address stays blocked.

## 1.10.0 (2026-12-25)

Brushes in the studio, with rules pack 1.11.0 inside.

- Author, Brushes: grab, smooth or inflate the surface, both sides at once if you like; paint, or pick a colour from
  the model; clear a painted eye. Each stroke is one step to undo.
- Author, Paint from the art: the model's front, side and back pictures colour what each of them can see.
- Author, Parts library: keep a hat, a buckle or a bag from one model and add it to another.
- Versions before this one cannot open the Author with rules pack 1.11.0. If it stopped opening, this update brings it
  back.
- First shape now says that its match compares outlines only, not the face, the fingers or the surface.

## 1.9.2 (2026-12-25)

- The studio knows it is inside the app. With the next rules pack, Fit to Art offers Open Models in the app instead of
  a command to copy, and the Queue says Models makes your models, instead of pointing to a board the app does not
  have. Until that rules pack arrives, nothing changes.

## 1.9.1 (2026-12-25)

Fixes from a full test on Windows.

- Make PC and Phone no longer stops at "Make this version by hand" for a dense made shape. When the gentle cuts cannot
  fit, the body is cut harder, only as hard as the limit needs, any face is kept as built, and the line under the
  button tells you to look it over first. A model whose kept face alone is over the limit is still refused, with why.
- Check results say what was found in plain words. The check's own printed line is one click away, under What the
  check printed.
- Accept with an empty reason now asks for the reason instead of taking the acceptance back.
- Picking a new file clears the old "Added" or "Not added" line.
- The studio's front page no longer reads every version of each model it shows: asking whether the PC and Phone
  versions exist now reads nothing from the file, so the front page loads faster and holds less memory.

## 1.9.0 (2026-12-24)

Amazing3D learns from your own models, on your computer, with no AI.

- First shape (Models): front, side and back art becomes a first 3D shape with no graphics card. It is cut from your
  art's outlines and bent from your closest finished models, and you can look through every try before you keep one.
  It has the right outline and size but no face or fingers of its own: a start, not a finished figure.
- Learning (in the bar): each finished model teaches it which try to keep. What was learned is used only while it
  beats the plain rule on models it had not seen, and the window shows those numbers.
- It practises when you press Practise now and, on Windows, while the computer is idle: after ten minutes with no key
  or mouse used, never on the battery, and it stops as soon as a button needs the model tools. Clear the box to turn
  that off.
- Undo the last practice, forget everything, or export and import lessons. They hold numbers and file fingerprints, no
  names, pictures or models.
- A list of what First shape, Make the model, Paint it and Rig it tried, how close each came and what you kept.
- Make the model fits each shape closer to all three pictures before it keeps the best.

## 1.8.0 (2026-12-24)

Your own AI, in the desktop app.

- AI in the bar: use Claude with your own API key, or a model running on this computer in Ollama or LM Studio. Save
  and try it lists the models and says whether the program is running, wants a token or has no model yet.
- Ask it something: a question, with a picture if you like, or as a form with named fields.
- Keys and tokens are kept in the computer's protected store, never in a file, and every call goes from the app
  straight to the AI you pick.

## 1.7.0 (2026-12-24)

Easier from art to a finished model, and more than one screen.

- Make it all: give the name, the three art views and the height, and one press makes the shape, paints it, rigs a
  figure, makes the PC and Phone versions, adds it to the library and runs its checks. It says which steps ran, and
  stops with the reason at a step that cannot be done. Stop to look after each step shows each result for you to use
  or leave.
- Drop files anywhere on the Models window: pictures named with front, side or back go into the matching boxes of the
  part you drop them on, and a .glb becomes the Original.
- The height, what the model is and its category are kept for next time.
- Every long job shows how long it has run, and the window's title says Finished when one ends while you are in
  another program.
- Screens (desktop app): lists every screen with its size and scaling, marks the one the window is on, and moves the
  window to any screen or fills one. Full screen, and F11 from the bar or the studio.
- A window left on a screen that is unplugged or turned off comes back to the main screen within a few seconds.
- Every pull request now runs the desktop tests on Windows too.

## 1.6.3 (2026-12-24)

Fixes from the Windows walk of every screen. 1.6.2 was never published: its Windows build stopped on the folder fix
below, so 1.6.3 carries all of 1.6.2.

- Set up again on Windows: a folder that did not exist yet was never seen as inside the tools folder when Windows
  spelled the same place two ways (a short name such as RUNNER~1 and its long name), so the same-folder guard could
  miss. A new folder is now named from its nearest folder that exists.

- New window no longer freezes the app on Windows. The new window stayed blank and the app stopped answering until it
  was forced closed; the window is now opened the way Tauri's documentation gives for Windows.
- Rows the app hides stay hidden: "Set up shape tools" no longer shows once the shape tools are set up, and the
  update form shows the authenticator code box only when a code is set.

## 1.6.2 (2026-12-24)

Fixes from a deep check of the whole app, and a memory guard.

- Memory guard: Make the model, Paint it, Rig it and the checks start only when the computer has enough memory free,
  and say how much they need and how much is free when it does not. While any of them runs, the app watches memory
  once a second; if the computer stays nearly out of it (under 1 GB free, or 5% of its memory on a big one) for three
  seconds, the app stops that job and everything it started, says why, and keeps your files. It only ever stops its
  own jobs, never your other programs. On Windows the jobs also run at a lower priority, so the computer stays usable.

- Set up again: naming the same tools folder typed another way, such as d:\tools for D:\Tools, deleted the tools it
  had just set up. It now sets them up again in place. A Set up again that fails, for example with no internet, now
  leaves the tools that worked before in use.
- Your model list: a library file that cannot be read is no longer replaced by an empty one when you add a model or
  mark one done. The app says so and leaves the file for you to mend.
- Make the model: if a setup stops before downloading anything (a drive short of room), you can pick another folder
  without deleting one first. A Stop pressed while your art is being sent, or before the card has been checked, is no
  longer lost. Tools set up for weights an updated rules pack no longer pins ask to be set up again, and a fault in
  the tools or a graphics card out of memory is no longer reported as "This art cannot be used". A score just under
  the bar no longer rounds up: 95.9% shows as 95.9%, not 96%.
- Checks: picking another model while the checks run no longer shows one model's results under another's name, and
  Accept can no longer save a fault on the wrong model. Run checks stays held until they end, even if Models is
  closed and opened again.
- Add model: if the model was added but its art views could not be kept, it now says so instead of "Not added".
- Messages: a failed setup says pip's or Python's own error, a job that ran out of time says so, and a job refused
  because another is running says which kind of job instead of "an install is already running".
- Temporary files from the checks, Rig it and Paint it stay in the tools' folder instead of falling back to C:.
- Closing the app ends any setup, shape or check it was running. Starting the app a second time brings the open
  window forward instead of running two copies.
- Checking for updates, installing one and the security scan give up on a stalled connection instead of waiting for
  ever. A scan answer without a result for each part now reads as "could not tell", never "Safe".
- Names in any language print correctly from the model tools.

## 1.6.1 (2026-12-24)

- Paint it: a painted back is often lit along its outline, and that light showed from the side as pale bands down the
  hat, sleeves and trousers. The side picture now paints those places.
- Set up tools: a folder you name that does not exist yet is made, where it used to stop with an error.
- Make the model: when the drive the shape tools would go on is short of room, the app says how much is free and fills
  in a folder on a roomier drive, for you to take, change or clear.

## 1.6.0 (2026-12-24)

- **Paint it** (desktop, with the model tools set up; no graphics card needed): in Models, lays your front, side and
  back art on a model that has no paint, such as one Make the model just made. It shows your art beside the painted
  model from each view, and the model from the front corner, for you to keep or leave. Skin your art does not show
  takes the paint beside it, so look under the chin, inside sleeves and between the fingers. One side picture paints
  both sides. Paint before Rig it. Nothing is sent anywhere.

## 1.5.0 (2026-12-23)

- **Make the model** (desktop, Windows, with an NVIDIA graphics card of 8 GB or more): in Models, give the front, side
  and back of a standing figure, each alone on a clear background, and the app makes its 3D shape on your own
  computer. It makes two and keeps the one that lies closer to your art, and shows it laid over each view with how
  much of the outline matches. Use it as the Original, and its three views are kept with the model for the checks.
  The shape has no paint and no skeleton yet. Nothing is sent anywhere.
- It needs the shape tools, a second set up of about 12 GB in a folder you pick. Every file is checked against its
  fingerprint before it is used, and a set up that was stopped goes on from where it was.
- With Smart App Control on, Windows may block these tools. The app then says so; leave that protection on.

## 1.4.0 (2026-12-23)

- **Make PC and Phone**: in Models, pick the Original, say whether it is a person or creature or something else, and
  press it. Both versions are cut on your own machine in a few seconds: at most 60,000 triangles for PC, and 20,000
  (people and creatures) or 30,000 (everything else) for Phone. The eyes are never cut, and the window says whether
  the rest of the face was thinned. When a version cannot get that light without the cuts showing, it says so and
  leaves that one to you. Works in both editions.
- **Rig it** (desktop, with the model tools set up): gives a standing figure with no skeleton its bones, then shows it
  at rest and with a knee up and both arms swung, for you to keep or leave. Its shape, size and paint stay as they
  were. It needs both arms held away from the body, and the fingers of each hand move as one. It keeps
  a rig only when the body bends cleanly and the hands follow the arms, so gowns and wide coats are often refused; a
  bag hanging beside a hand can be pulled along, which the posed picture shows.

## 1.3.0 (2026-12-23)

- Accept a fault with your reason: a check's fault you have decided is right for the model (an approved art
  exception) can be accepted on its row with a written reason, which is kept with the model and shown beside the
  check. Mark done counts it like a pass. It holds only for the files it was given on, and a check that could not run
  can never be accepted. Take back removes it.

## 1.2.2 (2026-12-23)

- A model you add shows in the Checks list at once; before, it showed only after the app was opened again, and art or
  Run checks answered "unknown model".
- With no model in the list, the art pickers, Run checks and Mark done are greyed out.
- The skin-hole check looks at the model's main mesh when none is named "body" (once the rules pack carries the
  updated check), so an unnamed skin is checked and not passed as "does not apply".

## 1.2.1 (2026-12-23)

- The model tools can live on any drive: Models, Checks, **Folder for the model tools**. The app makes its own folder
  inside the one you name and keeps its temporary files there, with no download cache, so nothing of the 1.2 GB lands
  on the system drive. Set up again moves them; the old copy is removed once the new one works.

## 1.2.0 (2026-12-23)

- Check a model against its art, inside the app (desktop): Models, Checks. Six checks look for loose pieces, holes in
  the skin, stretched faces, back legs coming away from the body, an outline that does not lie over the art, and arms
  and legs thinner or shorter than drawn. Each says Passed, Fault, Does not apply or Could not run, with its pictures
  beside the art.
- Mark done: a model is marked done only when every check passed or does not apply, on its files as they are now.
- Set up model tools, once: the checks run on Python 3.13 with Blender's module (about 1.2 GB). Every file is checked
  against the fingerprint written into the app before it is used.
- The walkthrough has a twelfth lesson for all of it.

## 1.1.2 (2026-12-22)

- Windows lists the app's publisher as GoliathRulz. It showed "github".
- An update keeps the app in the folder you installed it in, even with the new publisher name.
- The walkthrough's first lesson says how to check the Windows download and what Windows may show for an installer
  that is not code-signed.

## 1.1.1 (2026-12-21)

- Security no longer shows "At risk" for parts that are only no longer kept up by their makers. Three parts inside the
  desktop app for Linux (zbus_names, zvariant and zvariant_derive) were marked "unmaintained" by RustSec: a notice,
  not a known vulnerability, and no update could clear it. They now show as grey notices, and only real
  vulnerabilities turn the light red or make an update required. Press Scan now after updating to see it.
- Also carries everything in 1.1.0, whose Windows build stopped on a test that read a file path the Windows way:
  the walkthrough, the deep-dive tests and their fixes, and rules pack 1.4.1.

## 1.1.0 (2026-12-21)

- A walkthrough of every feature, for training: Help, Walkthrough in the app, and WALKTHROUGH.md in the app folder of
  the repository, with what you should see at each step.
- The studio's Versions workspace shows the open model's Original, PC and Phone files again. It said every model had
  none. The free shelf and the library are read from the addresses the page gives.
- Easier to read: the blue buttons, the blue in the name and the red buttons now have enough contrast, and the
  authenticator code boxes in Account are named for screen readers.
- Tested deeper on every change: your data (account, codes, settings, models, the Bin) is proven kept through a
  restart, an update and a roll back, and every model the app adds is proven ready for a game's library in both
  editions.
- Rules pack 1.4.1 inside.

## 1.0.1 (2026-12-15)

- After an update, the update window no longer offers the version you are already running. The list from the last
  check before the update is shown without it.
- Update notes read as whole lines in the update window.

## 1.0.0 (2026-12-15)

The first full release of the Amazing3D app.

- Your own models: Models (top right) adds a model to your library from its three .glb files (Original, PC and Phone
  versions). Each file is checked before it is kept, and the library entry is written for you. The desktop app has
  Open project folder.
- The studio's Bin works in both editions: put a model aside, restore it within 30 days; after that its files are
  removed when Amazing3D next starts.
- Roll back rules: after a rules pack update, the update window can return to the rules pack you had before.
- Every pull request to Amazing3D is now tested (the web edition end to end and the desktop app), and there is a
  SECURITY.md that says how to report a weakness privately.
- Rules pack 1.3.0 inside.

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
