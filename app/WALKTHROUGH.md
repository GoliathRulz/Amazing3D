# Amazing3D app walkthrough: every feature, step by step

A training guide for new users of the Amazing3D app, desktop or web edition. Work through the lessons in order; each
one says what the feature is for, the steps to try it, and what you should see. A lesson takes 5 to 10 minutes. The
same walkthrough, shorter, is in the app: **Help**, then **Walkthrough**. The studio's own guide to every workspace is
[How to Use Amazing3D](../amazing3d/STUDIO-GUIDE.md) (in the studio: **How to Use**).

The app has two parts on one screen:

- **The bar** at the top: the version, **Models**, **Updates**, **Security**, **Help**, and in the desktop app
  **New window**, in the web edition **Account**.
- **The studio** below it: the Amazing3D library, 3D view, workspaces and kit rules.

## Lesson 1. Install and first start

**Desktop app.** Download the installer for your system from the
[latest release](https://github.com/GoliathRulz/Amazing3D/releases/latest) (Windows `x64-setup.exe`, Linux `.AppImage` or
`.deb`) and install it. Everything it shows is inside it, so it works with no internet.

On Windows, the installer lists its publisher as **GoliathRulz**. It is not code-signed, so Windows may warn that it
comes from an unrecognised app the first time you run it. Check the download first: its SHA-256 must match the line
for it in `SHA256SUMS-app.txt` on the same release page (in PowerShell: `Get-FileHash <file>`). Then choose **More
info**, then **Run anyway**. Uninstalling keeps your settings and projects unless you tick **Delete app data**.

**Web edition.** Follow [web/INSTALL.md](./web/INSTALL.md) on your server (Node.js 22 or newer, behind HTTPS).

1. Start it. The web edition prints a one-time **setup code** in the server's log.
2. Web edition only: open the site. The setup page asks for the setup code, a user name and a password of at least 12
   characters. Press **Set up this Amazing3D**.

You should see: the bar with `app <version> · rules <version>`, and the studio's front page with **Enter Amazing3D**
and four doors: Landscapes, Characters, Objects, Complex Machines. Each door shows how many pieces it holds.

## Lesson 2. A first look round the studio

1. Press **Enter Amazing3D**. A seven-step tour starts: **Next** moves on, **Back** goes back, **Skip** ends it. You can
   start it again any time with **Walkthrough** in the studio's bar.
2. **Working on** (top right of the studio) picks the kind of work: Characters, Objects, Complex Machines or
   Landscapes. It changes what Build offers and which budgets Versions holds a piece to.
3. The tabs under the menus are the **workspaces**: Library, Build, Rig, Author, Animate, Fit to Art, Versions, Queue
   and From a picture. Open each one once. The left and right arrow keys move along the tabs.
4. **Search everything** (Ctrl K, or Cmd K on a Mac) finds pieces, rules, menu commands and help.

You should see: one workspace at a time, each showing only what that work needs.

## Lesson 3. Add your own model

Every model in Amazing3D has three versions, each a glTF 2.0 binary file (`.glb`): the detailed **Original**, a **PC**
game version and a **Phone** game version, each no heavier (no more triangles) than the one before it.

1. Press **Models** in the bar.
2. Type a **Name**, pick a **Category** and, if you like, a **Kind** (such as bird or house).
3. Pick the **Original** file.
4. Say what **It is** (a person or creature, or a vehicle, machine, building or prop) and press **Make PC and
   Phone**. Or pick your own **PC version** and **Phone version** files; a file you pick is used instead.
5. Press **Add to the library**.

Make PC and Phone tells you each version's triangles and whether the face is as built or lightly thinned. If it was
thinned, look at it close up in the studio. "Not made" means the model cannot get that light without the cuts
showing: make that version by hand and pick its file.

You should see: "Added <name>. The studio is reloading to show it." The studio's **Ours** shelf count goes up by one.

Try these to see the checks at work, and read what each says:

- Give a PC file heavier than the Original: "Not added: each version must be no heavier than the one before it",
  with the three triangle counts.
- Give a file that is not a real `.glb`: "Not added: that is not a glTF 2.0 .glb file".
- Add the same name twice: the second copy is kept beside the first (its id ends in `-2`).

Desktop app: **Open project folder** shows where the files are kept. Web edition: the Models window names the folder
on the server.

**Make the model** (desktop app on Windows, with an NVIDIA graphics card of 8 GB or more and the model tools of lesson
12) makes the Original from three pictures of a figure:

1. The first time, type a folder on a drive with 22 GB free in **Folder for the shape tools** and press **Set up shape
   tools**. A folder that does not exist yet is made. When your system drive is short of room, the app fills in a
   folder on a roomier drive for you to take or change. It downloads about 13 GB. **Stop** ends it; pressing Set up again goes on from there.
2. Pick the **Front**, **Side** and **Back** views: `.png` pictures of the same standing figure, each alone on a clear
   background. Give its **Height in metres**.
   You can also drop the pictures anywhere on the Models window: files named with front, side or back go into the
   matching box.
3. Press **Make the model only** and wait several minutes. The app makes two shapes, fits each closer to all three
   pictures, and keeps the best. The studio stays usable, and the time it has run shows under it.
4. Look at the three pictures: grey is where the shape and your art agree, red is art the shape misses and blue is
   shape your art does not have. The line above them gives each view's match; the art check needs 96%.
5. Press **Use as the Original**, or **Leave it**. Then Paint it.

**Make it all** does every step in one press: type a **Name** first, pick the three views and the height, and press
**Make it all**. It makes the shape, paints it, rigs a figure, makes the PC and Phone versions, adds the model to the
library and runs its checks, then says which steps ran. Tick **Stop to look after each step** to see each result and
press its Use or Leave yourself. If a step cannot be done (a Phone version that cannot get light enough, or a result
that cannot be read back, say), it stops there and says why under that step. Your height, what the model is and its category are kept for next time.

The shape has no paint and no skeleton yet: Paint it comes next. Its three views are kept with the model, so lesson 12's checks can run at once.
Your art stays on your computer.

**First shape** (desktop app, once the model tools of lesson 12 are set up) makes a start from the same three pictures
with no graphics card and no AI:

1. Pick the **Front**, **Side** and **Back** views, give the **Height in metres**, and say which way the figure's nose
   points in the side picture. The wrong way round builds it back to front, so the app always asks.
2. Press **Make a first shape** and wait a minute or more. It cuts one shape out of your art's outlines and bends up to
   three of your own finished models, the ones closest to your art.
3. Look at the clay picture and the three outlines (grey, red and blue as above). **Show the next try** goes through all
   of them; the text says which one it would keep and what each began from.
4. Press **Use as the Original**, or **Leave it**. Your art goes into Paint it for the next step.

It gives the right outline and size, not a finished figure: a shape cut from art has no face or fingers, and a bent
model keeps the face and clothes of the one it began from. With an NVIDIA card, Make the model gives far more detail.
More finished models in your library mean closer ones to begin from.

**Make a person** (desktop app on Windows, Linux or a Mac with Apple silicon, once the model tools of lesson 12 are set
up) builds a realistic person from two close-up pictures, with no AI service and no graphics card:

1. The first time, press **Set up person tools**. It downloads about 1 GB: MediaPipe's libraries, its face points
   model and its picture segmenter (Apache 2.0), MakeHuman's body data and hair (CC0). Each file is checked against
   the fingerprint the app carries before it is kept. **Stop** ends it; pressing Set up again goes on from there.
2. Pick **Face from the front** and **Head from the side**: `.png` close-ups of the same adult, the whole head in
   view. Say which way the nose points in the side picture, pick **woman** or **man**, give the **Age**, and pick the
   **Fit level**: Realistic (0.95, the one for realistic people), Normal (0.90) or Lite (0.80). For a face that is
   exact from every angle, also pick the optional pictures: the face **turned a little** each way (three-quarter
   views) and the **head from the other side**. The face is tuned against the turned ones and checked against each
   one given; a box left empty is not used.
3. Press **Make the person**. The first run takes hours on a laptop: it reads the face, builds and paints it, and
   tunes it against both pictures until every part of the face meets the level. The step it is on shows under it,
   and the studio stays usable.
4. Look at the picture: your face picture, the model's face and where they differ. The line above it gives the score
   of each part of the face and of the side, against the level.
5. When the face met its level, press **Use the person**: the Original, PC and Phone versions go in their boxes.
   Give it a name and press Add. When it fell short, the line says by how much: press **Make the person** again with
   the same pictures and it goes on tuning from where it stopped. Other pictures or choices start a new face.

The person talks and blinks: the face carries 52 face shapes (Apple's ARKit names) and 15 speech shapes (Meta's
visemes), as glTF morph targets.
Your pictures stay on your computer.

**Paint it** (desktop app, once the model tools of lesson 12 are set up) lays your art on a model with no paint:

1. Use the shape just made, or pick an **Original**: one figure standing up, facing front, with no skeleton.
2. After Make the model, leave the art pictures empty: it uses the same art. Otherwise pick the **Front art**,
   **Side art** and **Back art**: `.png` pictures of that figure, each alone on a clear background. A picture on a flat
   one-colour background, such as plain green, is fine: the app clears that background for you and says so.
3. Press **Paint it** and wait a minute or more. The studio stays usable.
4. Look at the pictures: your art beside the painted model from each view, then the model from the front corner. Skin
   your art does not show takes the paint beside it: look under the chin, inside sleeves and between the fingers.
5. Press **Use the painted model**, or **Leave it unpainted**. Then Rig it, or make PC and Phone.

Any paint the model had is replaced. One side picture paints both sides, so a mark on one side shows on the other.

**Rig it** (desktop app, once the model tools of lesson 12 are set up) gives a figure with no skeleton its bones:

1. Pick the **Original**: one figure standing on two legs, facing front, with both arms held away from the body.
2. Press **Rig it** and wait, from one to twenty minutes. The studio stays usable.
3. Look at the two pictures: the model at rest, and with a knee up and both arms swung.
4. Press **Use the rigged model** to make it the Original, or **Leave it as it was**. Then make PC and Phone.

Look closely at the posed picture: a bag or coat tail that touches a hand or leg can be pulled along with it. The
model's shape, size and paint do not change. The fingers of each hand move as one, and it comes with no moves:
the studio's Rig workspace covers fingers and faces. When it can't be rigged, the message says why.

## Lesson 4. Your model in the studio, and ready for a game

1. In the studio, choose **Library**, then the **Ours** shelf. Type part of the name in **Search names, tags and notes**.
2. Press the piece. It opens in the 3D view; the inspector on the right shows its category, kind, source, triangles,
   parts, size and physics.
3. Turn the view with the arrow pad or by dragging; **+** and **-** zoom.
4. Choose **Versions**. The **Original**, **PC** and **Phone** rows each say **Made** for a piece added in Lesson 3.

What "ready for a game" means: the app writes the library entry a game reads (`library.json`), with the three file
names, each file's triangle count and the tags `original`, `pc version` and `phone version`. The studio's own library
check (the one a game's library is held to) passes on it, and the app's tests prove that for both editions
(`app/tools/push-to-game.mjs`). To use a model in a game, copy its folder and its library entry into the game's
`assets/models/`.

## Lesson 5. Delete, the Bin and Restore

1. Open your piece. In the inspector, open the folded **Files** section (press its heading or arrow) and press
   **Delete**. Confirm.
2. The piece leaves **Ours** and appears on the **Bin** shelf with the days it has left (30).
3. Open it on the Bin shelf; under **Files** it says how many days are left. Press **Restore**. It is back in **Ours**.

After 30 days in the Bin, its files are removed the next time Amazing3D starts. Nothing is removed before that.

## Lesson 6. The other shelves

- **Free shelf**: outside models. It is empty in the app, by design.
- **Kit rules**: every rule of the Character Rig Kit that Amazing3D checks against. Pick a **Building** and a
  **Part or system** to see the rules for that work.
- **Lands**: ready landscapes made from a seed. Open one to sculpt, paint, add water and walk it.
- **Surfaces**: every walking surface and transition piece, seen from standing height.

**Author** changes a model: open a working copy, then pick a brush under **Brushes** and drag on the model. **Grab**,
**Smooth** and **Inflate** shape it, **Paint** colours it, **Clear eye** takes off a painted eye, and **Undo** takes back
one stroke. **Paint from the art** colours it from its front, side and back pictures. **Pick piece** and **Parts
library** move a hat or a bag to another model. The original file stays as it is: **Export working GLB** saves yours.

## Lesson 7. Updates

1. Press **Updates**, then **Check now**.
2. Each newer version shows what it changes. **Install now** asks for your password again (web edition, and your
   authenticator code if you set one up); **Later** puts it off.
3. When everything is current: "Everything is up to date."

Two things update: **the app** (this program) and **the rules pack** (the rules, the art audit, the studio and the 3D
engine). Every update is signed, and an unsigned, changed or older one is refused with nothing changed. After an
update, **Roll back** (web edition) returns to the version you had, and **Roll back rules** returns to the rules pack
you had. The app also looks once a day by itself; Security has the switch.

## Lesson 8. Security

1. Press **Security**. The light beside the button and the line at the top say the state: not scanned yet, all
   clear, or at risk.
2. Press **Scan now**. Only the names and versions of the open-source parts are sent to OSV.dev (and, for the web
   edition, the server's Node.js version is checked against nodejs.org). Your models and files are never sent.
3. Open **What is checked, and where from** to see every part and version.
4. The two switches: **Scan for known vulnerabilities every week** and **Look for updates every day**.
5. **How scans work** opens the Help on scans and their sources.

A part with a known vulnerability makes the update that fixes it **Required** (red). A part that is only no longer kept up
by its makers ("unmaintained") shows as a grey notice, not a vulnerability, and never turns the light red. On the web edition a finding can
also be the server's own Node.js: the line says which version to install on the server.

## Lesson 9. Your account (web edition)

1. Press **Account**. It says who is signed in.
2. **Change password**: the current password, then the new one twice (12 or more characters). Every other sign-in
   is signed out.
3. **Set up codes**: confirm with your password, add the key shown to your authenticator app (time-based, 6 digits),
   type the code it shows, press **Turn codes on**. From then on, signing in and every install asks for a code.
4. **Recent sign-ins and changes** lists what happened and from where.
5. **Sign out**, then sign in again with your password and a fresh code. A code works once: wait for the next one if
   you just used it.

Five wrong passwords lock that address out for a while.

## Lesson 10. Windows (desktop app)

1. Press **New window**. Each window can show a different workspace, on any screen.
2. Press **Screens**. It lists every screen with its size and scaling and marks the one this window is on. **Move
   here** puts the window in the middle of that screen; **Fill it** fills it. **Full screen** (or F11, also inside
   the studio) hides everything but the window.
3. Close Amazing3D and start it again: every window comes back where you left it, on the same screen.
4. Unplug a screen with a window on it: within a few seconds that window comes back to the main screen.

## Lesson 11. Your data is kept

Your models, the Bin, your settings, your account and the record of changes live in the app's data folder, apart
from the program. A restart, an update and a roll back keep all of them; the app's tests prove it on every change.

## Lesson 12. Check a model against its art (desktop app)

The checks look at your model the way a reviewer would: nothing floating loose, no holes in the skin, no faces pulled
long and thin, a four-legged model's back legs joined to the body, the outline lying over the art from the front, side
and back, and arms and legs as long and thick as drawn. A model can be marked **done** only when every check passes or
does not apply, on its files as they are now.

**Set up once.** The checks run on Python 3.13 with Blender's own module (bpy 5.3.1) and a few libraries, about
1.2 GB. Install Python 3.13 from python.org if you have none.

1. Press **Models**. Under **Checks**, press **Set up model tools**. The app finds Python 3.13 itself; if it can't,
   type the full path of its python program and press Set up again.
2. To keep the 1.2 GB off your system drive, type the full path of a folder, for example `D:\Tools`, in
   **Folder for the model tools**. The app makes the folder if it is not there yet, and its own folder, `Amazing3D
   model tools`, inside it, and keeps its temporary files there too. They are removed when each check or job ends.
   Leave it empty to use the app's data folder.
3. Wait a few minutes. Every file is checked against the fingerprint (SHA-256) written into the app before it is used.

You should see: "Model tools are set up", with the Python and Blender versions and the folder they are in. To move
them later, type another folder and press **Set up again**: the old copy is removed once the new one works.

**Check a model.**

1. Pick the **Model**.
2. Give its art views as `.png` pictures: **Front**, **Side**, **Back**. If the side view shows the character's right
   side, tick **The side view shows the character's right side**.
   Pick its **Fit level**: **Lite** (matches the art at 0.80 or better), **Normal** (0.90, the default) or
   **Realistic** (0.95, for realistic people). The level is the least a match check takes; a check that asks for more
   keeps its own bar, so the outline check still asks for 0.96.
3. Press **Run checks**. Each check takes up to a few minutes.

You should see one row per check, each with its verdict in words: **Passed**, **Fault**, **Does not apply** (for
example, the back-leg check on a two-legged model) or **Could not run**, what the check said, and its pictures beside
the art. In the outline pictures the art is red, the model blue and where they agree grey.

4. Fix what a check found and run the checks again. When every row is Passed or Does not apply, **Mark done** lights
   up. A model marked done says "(done)" in the list; **Not done** takes the mark off.
5. A fault you have decided is right for this model (an approved art exception, say) can be accepted: press **Accept
   this fault** on its row, write why in one line (8 to 500 characters) and press **Accept**. The row shows your reason
   and when you gave it; **Take back** removes it. An accepted fault counts like a pass for Mark done. A check that
   could not run can never be accepted.

Change any file of the model, or its art, and the last results go stale: run the checks again before Mark done. An
acceptance holds only for the files it was given on, so a changed model needs its faults accepted again.

The web edition shows the Checks section with a note: the checks run in the desktop app for now.

## Lesson 13. Your own AI (desktop app)

Press **AI** in the bar. Pick one:

- **Claude (your API key).** Paste a key from your Claude Console account (platform.claude.com, API keys). It uses
  Claude Opus 5.6, which needs your organization's data retention left at 30 days; if a model declines a question,
  Anthropic's own fallback answers it instead. You pay Anthropic for what you ask.
- **Ollama on this computer.** Start Ollama and pull a model first (for example `ollama pull gemma3`; one that reads
  pictures for picture questions). The address is `http://127.0.0.1:11434` unless you changed it.
- **LM Studio on this computer.** Load a model and start its server in the Developer tab. The address is
  `http://127.0.0.1:1234` unless LM Studio shows another; if its server asks for a token, copy it from LM Studio.

Press **Save and try it**. It saves your choice, lists the models and says one of: running (pick a model from the
list), not running (start the program, or check the address), wants a token (paste it and try again) or no model
(get one in the program). **Forget** removes a saved key or token.

Then open **Ask it something**: write a question, add a picture if you like, tick **Answer as a form** for an answer
with named fields (what it shows, its colours, how many), and press **Ask**. The answer shows with the model and how
long it took.

Keys and tokens are kept in this computer's protected store (Windows Credential Manager, the macOS keychain or the
Linux secret service), never in a file, and never shown again. Addresses on this computer and your home network work
as they are; another computer must be turned on with **Allow another computer** and reached over https. The app makes
every call itself, so the page never holds a key. The web edition does not offer the AI window yet.

## Lesson 14. Learning (desktop app)

Amazing3D gets better at picking its best first shape by practising on your own finished models. There is no AI in it,
and nothing leaves your computer. It needs the model tools of lesson 12.

1. Press **Learning** in the bar. It says how many lessons this computer has learned and, once some practice is done, how
   often the learned choice beats the plain one on models it had not seen. What was learned is used only while it does.
2. Press **Practise now**. Each finished model gives one lesson, about a minute each, for up to half an hour. **Stop** ends
   it and keeps the lessons already learned.
3. On Windows, **Practise while this computer is idle** does the same by itself: after ten minutes with no key or mouse
   used, when the processor is mostly free and the computer is not on its battery. It stops as soon as a button needs
   the model tools. Clear the box to turn it off.
4. **Undo the last practice** takes back a day's lessons, or the last import, and does not learn them again.
   **Forget everything** (press it twice) deletes all lessons and the list of tries. Your models are never touched.
5. **Export lessons** writes `learned-lessons.jsonl` into your project folder, and **Import lessons** takes such a file
   from another computer. It holds numbers and file fingerprints: no names, pictures or models.

**What each button tried** lists what First shape, Make the model, Paint it and Rig it did, how close each came, and
whether you kept it.

## When something goes wrong

| What you see | What to do |
|---|---|
| "Not added: ..." in Models | Read the reason; fix that file and add again. Nothing half-added is kept. |
| Updates shows an error after Check now | Check the internet connection and try again; the app works on without it. |
| Security shows the date of an old scan | The last scan could not reach OSV.dev; it tries again, or press Scan now. |
| "No skeleton could be read from its shape" at Rig it | The arms touch the body, or it does not stand on two legs. Use a model with its arms held out. |
| "the body does not bend cleanly" or "the hands did not follow" at Rig it | Long skirts and wide coats can do this. Rig it in the studio's Rig workspace, which lets you place the bones. |
| "This art cannot be used" at Make the model | Each view must be a `.png` of the whole figure on a clear (see-through) background. Cut the figure out and save it again. |
| "Not enough free memory just now" at Make the model | Close other programs, games above all: it needs 8 GB of memory and 7 GB on the graphics card free. |
| "This needs about N GB of free memory" | The app checks memory before a heavy job starts. Close other programs and press it again. |
| "The computer was nearly out of memory, so it was stopped" | The app stopped its own job before the computer froze; your files are kept. Close other programs and run it again. |
| "Windows blocked one of the shape tools" | Smart App Control or a policy on that computer stopped it. Leave that protection on: shapes cannot be made on that computer. |
| Sign-in refused with a correct code | The code was already used; wait for the next one. |
| "refresh the page and try again" | The page's session token is old: reload the page. |
| "no Python 3.13 was found" at Set up | Install Python 3.13 from python.org, or type the full path of its python program. |
| "the model tools do not start" on Windows | Windows may have blocked Blender's files (Smart App Control). Do not turn that protection off: run the checks on another computer, or ask for help. |
| Not enough room on your system drive for the model tools | Type a folder on another drive in **Folder for the model tools** and press Set up again. |
| A check says "Could not run" | Read what it said; run the checks again. If it stays, send the words to support. |
| Mark done stays grey | A check found a fault, or the results are older than the files: fix it and run the checks again. |
