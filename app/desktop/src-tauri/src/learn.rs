//! Learning: a first shape made from the person's art and their own finished models, a record of what every button
//! tried, and practice that teaches the maker while the computer is idle. No AI model, no graphics card, and nothing
//! is sent anywhere.
//!
//! FIRST SHAPE. ownmake.py runs the rules pack's ownshape.py on three art views: it cuts a shape out of the outlines,
//! bends the closest finished models to the art, and marks the try to keep. The person may keep another.
//!
//! THE RECORD. Every Make, Paint, Rig and First shape adds one row: when, which button, what it said and whether the
//! result was kept. It holds words and numbers only, and at most KEEP_TRIES rows.
//!
//! PRACTICE. A finished model is its own right answer, so idlelearn.py rebuilds one from its outlines and keeps the
//! score as a lesson. What was learned is used only while it picks better than the plain rule on models it never saw;
//! the rules pack decides that anew each time. Practice runs only when the computer is idle or the person asks, one
//! lesson at a time, and ends at once when a button needs the model tools.
//! Works with: tools.rs (the model tools' Python, and how a program is run), project.rs (the finished models), lib.rs
//! (starts practise_when_idle, and notes what its own buttons did), app/shell/learn.js, model-tools/ownmake.py and
//! idlelearn.py.
//! Flow: of() finds the folder; note() and kept() write the record; make() and file() are First shape; practise()
//! takes lessons; undo(), forget(), import() and export() change what is known; status() tells the page all of it.

use crate::tools::{check_png, last_line, run_guarded, run_until, write_whole, Ran, Tools, NEED_BLENDER_MB, VIEWS};
use crate::{project, App, Busy};
use serde_json::{json, Value};
use std::path::PathBuf;
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::{Duration, Instant};
use tauri::{AppHandle, Manager};
use tauri_plugin_opener::OpenerExt;

/// The most rows the record of tries keeps; the oldest go first.
const KEEP_TRIES: usize = 500;
/// How many of them the page shows.
const SHOW_TRIES: usize = 50;
/// How long First shape may take, and one round of practice the person asked for, in seconds and minutes.
const MAKE_SECONDS: u64 = 30 * 60;
const ASKED_MINUTES: f64 = 30.0;
/// The minutes given for one lesson while idle: no second lesson is begun, so each is a chance to stop.
const ONE_LESSON: f64 = 0.01;
/// The longest a round may run past its minutes before it is ended, in seconds: the lesson it is in.
const LAST_LESSON_SECONDS: u64 = 20 * 60;
/// How long the keyboard and mouse must be still before practice starts, in seconds.
const STILL_SECONDS: u64 = 10 * 60;
/// The most the processor may be in use, in percent, for the computer to count as idle.
const QUIET_PERCENT: f32 = 30.0;
/// How often idleness is looked at, and how long practice rests when there is nothing new to learn and after a round
/// that failed (too little memory, say), in seconds.
const LOOK_SECONDS: u64 = 60;
const REST_SECONDS: u64 = 6 * 60 * 60;
const RETRY_SECONDS: u64 = 30 * 60;
/// How long a button waits for practice to end.
const GIVE_WAY: Duration = Duration::from_secs(15);
/// The largest file of lessons taken in, in bytes, and the most lessons in one.
const MOST_IMPORT: usize = 4 * 1024 * 1024;
const MOST_LESSONS: usize = 5000;
/// The files of one try of First shape that the page may ask for.
const FILES: [&str; 5] = ["shape.glb", "front.png", "side.png", "back.png", "corner.png"];

/// Whether practice is running, and whether it was asked to end.
static PRACTISING: AtomicBool = AtomicBool::new(false);
static HALT: AtomicBool = AtomicBool::new(false);

/// Ends practice when it holds the model tools, and waits until it has let go, so a button never waits behind it.
pub fn give_way(flag: &AtomicBool) {
    if !PRACTISING.load(Ordering::SeqCst) {
        return;
    }
    HALT.store(true, Ordering::SeqCst);
    let start = Instant::now();
    while PRACTISING.load(Ordering::SeqCst) || flag.load(Ordering::SeqCst) {
        if start.elapsed() > GIVE_WAY {
            return;
        }
        std::thread::sleep(Duration::from_millis(100));
    }
}

/// What the app has learned: where it is kept, the tools that do the work, and the finished models it learns from.
pub struct Learn {
    pub dir: PathBuf,
    pub tools: Tools,
    pub models: PathBuf,
}

/// The learning of this app, in its own folder under the data folder.
pub fn of(a: &App) -> Learn {
    Learn {
        dir: a.paths.data.join("learning"),
        tools: crate::tools_of(a),
        models: project::Project::new(a.paths.project()).models(),
    }
}

/// The lines of a text file that are whole, or none when there is no file.
fn lines(path: &std::path::Path) -> Vec<String> {
    let text = std::fs::read_to_string(path).unwrap_or_default();
    // a line without its end was cut off by a stop: it goes
    let whole = text.rfind('\n').map(|i| &text[..i]).unwrap_or("");
    whole
        .lines()
        .filter(|l| !l.trim().is_empty())
        .map(String::from)
        .collect()
}

/// Writes lines to a text file, whole or not at all.
fn write_lines(path: &std::path::Path, rows: &[String]) -> Result<(), String> {
    if let Some(d) = path.parent() {
        std::fs::create_dir_all(d).map_err(|e| e.to_string())?;
    }
    write_whole(
        path,
        rows.iter().map(|r| format!("{r}\n")).collect::<String>().as_bytes(),
    )
}

/// One lesson read from a file someone else may have written: only its known numbers are taken, each in its range.
/// Returns None for anything that is not a lesson.
fn clean_lesson(line: &str) -> Option<Value> {
    let v: Value = serde_json::from_str(line).ok()?;
    let tag = |t: &Value| {
        t.as_str()
            .filter(|s| s.len() == 16 && s.bytes().all(|b| b.is_ascii_hexdigit()))
            .map(String::from)
    };
    let share = |t: &Value| t.as_f64().filter(|n| (0.0..=1.0).contains(n));
    let size = |t: &Value| t.as_f64().filter(|n| (0.0..=1000.0).contains(n));
    let mut shapes = Vec::new();
    for s in v["shapes"].as_array().filter(|a| (1..=20).contains(&a.len()))? {
        let way = s["way"].as_str().filter(|w| ["cut", "body"].contains(w))?;
        let over = &s["over"];
        let mut row = json!({
            "way": way,
            "over": { "front": share(&over["front"])?, "side": share(&over["side"])?, "back": share(&over["back"])? },
            "area": size(&s["area"])?, "vol": size(&s["vol"])?, "cut": share(&s["cut"])?, "near": share(&s["near"])?,
        });
        for k in ["alike", "moved", "agree"] {
            if !s[k].is_null() {
                row[k] = json!(share(&s[k])?);
            }
        }
        shapes.push(row);
    }
    let twins: Vec<String> = v["twins"].as_array().into_iter().flatten().filter_map(tag).collect();
    Some(json!({ "tag": tag(&v["tag"])?, "twins": twins, "shapes": shapes }))
}

impl Learn {
    /// The lessons this computer has, one on a line.
    fn lessons(&self) -> PathBuf {
        self.dir.join("store").join("lessons.jsonl")
    }
    /// The record of what each button tried.
    fn tries(&self) -> PathBuf {
        self.dir.join("tries.jsonl")
    }
    /// The rounds the lessons came in, newest last: [{ at, kind, count }].
    fn history(&self) -> Vec<Value> {
        serde_json::from_slice(&std::fs::read(self.dir.join("history.json")).unwrap_or_default()).unwrap_or_default()
    }
    /// Writes the list of rounds back.
    fn save_history(&self, rows: &[Value]) -> Result<(), String> {
        std::fs::create_dir_all(&self.dir).map_err(|e| e.to_string())?;
        write_whole(&self.dir.join("history.json"), json!(rows).to_string().as_bytes())
    }
    /// Remembers that some lessons came now. Practice of one day counts as one round, so it is undone together.
    fn came(&self, kind: &str, count: usize) -> Result<(), String> {
        if count == 0 {
            return Ok(());
        }
        let at = crate::updates::iso(crate::updates::now_ms());
        let mut rows = self.history();
        match rows.last_mut() {
            Some(r)
                if kind == "practice"
                    && r["kind"] == kind
                    && r["at"].as_str().and_then(|t| t.get(..10)) == at.get(..10) =>
            {
                r["count"] = json!(r["count"].as_u64().unwrap_or(0) + count as u64);
            }
            _ => rows.push(json!({ "at": at, "kind": kind, "count": count })),
        }
        self.save_history(&rows)
    }

    /// Adds one row to the record: which button ran, whether it made something (its answer's `made` field) and what
    /// it said. The record never stops the work it is about, so a drive that is full is passed over.
    pub fn note(&self, button: &str, made: &str, r: &Result<Value, String>) {
        let (ok, said) = match r {
            Ok(v) => (v[made] == true, v["said"].as_str().unwrap_or("").to_string()),
            Err(e) => (false, e.clone()),
        };
        let at = crate::updates::iso(crate::updates::now_ms());
        let row = json!({ "at": at, "button": button, "made": ok, "kept": false, "said": said });
        let mut rows = lines(&self.tries());
        rows.push(row.to_string());
        let from = rows.len().saturating_sub(KEEP_TRIES);
        let _ = write_lines(&self.tries(), &rows[from..]);
    }

    /// Marks the last thing a button made as kept by the person.
    fn kept(&self, button: &str) {
        let mut rows = lines(&self.tries());
        for l in rows.iter_mut().rev() {
            let mut v: Value = serde_json::from_str(l).unwrap_or(Value::Null);
            if v["button"] == button {
                if v["made"] == true && v["kept"] != true {
                    v["kept"] = json!(true);
                    *l = v.to_string();
                    let _ = write_lines(&self.tries(), &rows);
                }
                return;
            }
        }
    }

    /// Passes on a file a button made, as it was read. The page asks for the model itself only when the person keeps
    /// it, so a model that was read is marked kept; one that could not be read is not.
    pub fn handed(&self, button: &str, model: bool, read: Result<Vec<u8>, String>) -> Result<Vec<u8>, String> {
        if model && read.is_ok() {
            self.kept(button);
        }
        read
    }

    /// Runs one of the two scripts with the model tools' Python: the rules pack, this folder, the finished models and
    /// what else it takes. Practice gives way to a button; First shape does not.
    fn script(&self, name: &str, more: &[String], seconds: u64, gives_way: bool) -> Result<Ran, String> {
        let py = self
            .tools
            .python()
            .ok_or("set up the model tools first (Models, Checks, Set up)")?;
        let tmp = self.dir.join("tmp");
        std::fs::create_dir_all(&tmp).map_err(|e| e.to_string())?;
        std::fs::create_dir_all(self.dir.join("store")).map_err(|e| e.to_string())?;
        let args: Vec<String> = [
            self.tools.kit.join(name),
            self.tools.rules.join("kit"),
            self.dir.clone(),
            self.models.clone(),
        ]
        .iter()
        .map(|p| p.display().to_string())
        .chain(more.iter().cloned())
        .collect();
        let ran = if gives_way {
            run_until(
                &py,
                &args,
                &self.dir,
                Some(&tmp),
                (seconds, NEED_BLENDER_MB),
                Some(&HALT),
            )
        } else {
            run_guarded(&py, &args, &self.dir, Some(&tmp), seconds, NEED_BLENDER_MB)
        };
        let _ = std::fs::remove_dir_all(&tmp);
        ran
    }

    /// Keeps one art view for the next first shape.
    pub fn put_art(&self, view: &str, png: &[u8]) -> Result<(), String> {
        if !VIEWS.contains(&view) {
            return Err("a view is front, side or back".into());
        }
        check_png(png)?;
        let art = self.dir.join("art");
        std::fs::create_dir_all(&art).map_err(|e| e.to_string())?;
        std::fs::write(art.join(format!("{view}.png")), png).map_err(|e| e.to_string())
    }

    /// First shape: builds the shape up to four ways from the three views kept. Returns whether it was made, what to
    /// tell the person, each try with its match, and the one marked to keep.
    pub fn make(&self, height: f64, side_right: bool) -> Result<Value, String> {
        crate::shape::check_height(height)?;
        let art = self.dir.join("art");
        if let Some(v) = VIEWS.iter().find(|v| !art.join(format!("{v}.png")).is_file()) {
            return Err(format!("give the {v} view first"));
        }
        let out = self.dir.join("out");
        let _ = std::fs::remove_dir_all(&out);
        let faces = if side_right { "right" } else { "left" };
        let more = [height.to_string(), faces.into(), out.display().to_string()];
        let ran = self.script("ownmake.py", &more, MAKE_SECONDS, false);
        // the next shape is given its own art, never what an earlier one left
        let _ = std::fs::remove_dir_all(&art);
        let _ = std::fs::remove_file(self.dir.join("progress.txt"));
        let ran = ran?;
        // the script says in plain words why it cannot be done (exit 3); anything else is a fault of the tools
        let said = match ran.code {
            Some(0) | Some(3) => last_line(&ran.out),
            _ => format!("The model tools stopped: {}", ran.why(MAKE_SECONDS)),
        };
        let r: Value =
            serde_json::from_slice(&std::fs::read(out.join("made.json")).unwrap_or_default()).unwrap_or(Value::Null);
        let made = ran.code == Some(0) && r["tries"].is_array();
        Ok(json!({ "made": made, "said": said, "tries": r["tries"], "kept": r["kept"] }))
    }

    /// One file of one try of the last first shape, by its fixed name.
    pub fn file(&self, number: usize, name: &str) -> Result<Vec<u8>, String> {
        if !FILES.contains(&name) {
            return Err("unknown shape file".into());
        }
        std::fs::read(self.dir.join("out").join(format!("try-{number}")).join(name))
            .map_err(|_| "make a first shape first".to_string())
    }

    /// Practises for so many minutes and returns what learn.py counted: the lessons that are new, and how many models
    /// are left. The caller holds the model tools.
    fn practise(&self, minutes: f64) -> Result<Value, String> {
        // a line cut off by a stop would swallow the lesson after it
        let before = lines(&self.lessons());
        if self.lessons().is_file() {
            write_lines(&self.lessons(), &before)?;
        }
        let seconds = (minutes * 60.0) as u64 + LAST_LESSON_SECONDS;
        let ran = self.script("idlelearn.py", &[minutes.to_string()], seconds, true);
        // lessons already written count, however the round ended
        self.came("practice", lines(&self.lessons()).len().saturating_sub(before.len()))?;
        let ran = ran?;
        if HALT.load(Ordering::SeqCst) {
            return Err("Practice stopped. What it had learned is kept.".into());
        }
        let said = last_line(&ran.out);
        match ran.code {
            Some(0) => serde_json::from_str(said.trim_start_matches("learn: ")).map_err(|_| said),
            Some(3) => Err(said),
            _ => Err(format!("The model tools stopped: {}", ran.why(seconds))),
        }
    }

    /// Counts again what the lessons are worth after some were taken back or came in. Without the model tools the old
    /// count goes, so the page never shows one that no longer holds.
    fn count_again(&self) {
        let ran = self.script("idlelearn.py", &["0".into()], LAST_LESSON_SECONDS, false);
        if !ran.is_ok_and(|r| r.code == Some(0)) {
            let _ = std::fs::remove_file(self.dir.join("store").join("learned.json"));
        }
    }

    /// Takes back the last round of lessons: a day's practice, or one import. Lessons from practice are named in
    /// undone.jsonl so they are not learned again. Returns how many went.
    pub fn undo(&self) -> Result<usize, String> {
        let mut rounds = self.history();
        let last = rounds.pop().ok_or("there is nothing to take back")?;
        let mut rows = lines(&self.lessons());
        let count = (last["count"].as_u64().unwrap_or(0) as usize).min(rows.len());
        let gone = rows.split_off(rows.len() - count);
        if last["kind"] == "practice" {
            let mut undone = lines(&self.dir.join("undone.jsonl"));
            undone.extend(gone);
            write_lines(&self.dir.join("undone.jsonl"), &undone)?;
        }
        write_lines(&self.lessons(), &rows)?;
        self.save_history(&rounds)?;
        Ok(count)
    }

    /// Forgets everything learned on this computer and the record of tries. The lessons that come with the rules pack
    /// stay: they are part of it.
    pub fn forget(&self) -> Result<(), String> {
        if self.dir.exists() {
            std::fs::remove_dir_all(&self.dir).map_err(|e| e.to_string())?;
        }
        Ok(())
    }

    /// Takes in lessons from a file another computer exported. Only their numbers are read, and a model already known
    /// is passed over. Returns how many were new.
    pub fn import(&self, bytes: &[u8]) -> Result<usize, String> {
        if bytes.len() > MOST_IMPORT {
            return Err("a file of lessons may be at most 4 MB".into());
        }
        let text = std::str::from_utf8(bytes).map_err(|_| "that is not a file of lessons")?;
        let mut rows = lines(&self.lessons());
        let name = |l: &str| {
            serde_json::from_str::<Value>(l)
                .ok()
                .and_then(|v| v["tag"].as_str().map(String::from))
        };
        let mut known: std::collections::HashSet<String> = rows.iter().filter_map(|l| name(l)).collect();
        let before = rows.len();
        let mut read = 0;
        for l in text.lines().take(MOST_LESSONS) {
            let Some(v) = clean_lesson(l) else { continue };
            read += 1;
            if known.insert(v["tag"].as_str().unwrap_or("").to_string()) {
                rows.push(v.to_string());
            }
        }
        if read == 0 {
            return Err("that file holds no lessons".into());
        }
        let new = rows.len() - before;
        if new > 0 {
            write_lines(&self.lessons(), &rows)?;
            self.came("import", new)?;
        }
        Ok(new)
    }

    /// What the page shows: what was learned and what it is worth, the last tries, and whether practice runs.
    pub fn status(&self) -> Value {
        let learned: Value =
            serde_json::from_slice(&std::fs::read(self.dir.join("store").join("learned.json")).unwrap_or_default())
                .unwrap_or(Value::Null);
        let rows = lines(&self.tries());
        let shown: Vec<Value> = rows
            .iter()
            .rev()
            .take(SHOW_TRIES)
            .filter_map(|l| serde_json::from_str(l).ok())
            .collect();
        json!({
            "ready": self.tools.python().is_some(),
            "can": self.tools.rules.join("kit").join("tools").join("learn.py").is_file(),
            "sees": still_seconds().is_some(),
            "practising": PRACTISING.load(Ordering::SeqCst),
            "progress": std::fs::read_to_string(self.dir.join("progress.txt")).unwrap_or_default(),
            "lessons": lines(&self.lessons()).len(),
            "learned": learned,
            "last": self.history().last(),
            "tries": shown,
        })
    }
}

/// How long the keyboard and mouse have been still, in seconds, or None where this system cannot tell. A computer
/// running on its battery counts as in use, so practice never drains it.
#[cfg(windows)]
fn still_seconds() -> Option<u64> {
    use windows_sys::Win32::System::Power::{GetSystemPowerStatus, SYSTEM_POWER_STATUS};
    use windows_sys::Win32::System::SystemInformation::GetTickCount;
    use windows_sys::Win32::UI::Input::KeyboardAndMouse::{GetLastInputInfo, LASTINPUTINFO};
    let mut last = LASTINPUTINFO {
        cbSize: std::mem::size_of::<LASTINPUTINFO>() as u32,
        dwTime: 0,
    };
    // SAFETY: an all-zero SYSTEM_POWER_STATUS is a valid value of that plain structure of numbers
    let mut power: SYSTEM_POWER_STATUS = unsafe { std::mem::zeroed() };
    // SAFETY: both calls only fill the structure they are given, which lives past the call; the size is set above
    let (seen, told, now) = unsafe {
        (
            GetLastInputInfo(&mut last) != 0,
            GetSystemPowerStatus(&mut power) != 0,
            GetTickCount(),
        )
    };
    if !seen {
        return None;
    }
    if told && power.ACLineStatus == 0 {
        return Some(0);
    }
    // both counts are milliseconds since the start and wrap together
    Some(u64::from(now.wrapping_sub(last.dwTime)) / 1000)
}

/// Elsewhere the app cannot tell whether the person is there, so practice waits to be asked.
#[cfg(not(windows))]
fn still_seconds() -> Option<u64> {
    None
}

/// Whether the processor is mostly free, measured over two seconds, so practice stays out of other programs' way.
fn quiet() -> bool {
    let Ok(mut s) = sysinfo::System::new() else {
        return false;
    };
    s.refresh_cpu_usage();
    std::thread::sleep(Duration::from_secs(2));
    s.refresh_cpu_usage();
    s.global_cpu_usage() < QUIET_PERCENT
}

/// Runs one round of practice, holding the model tools while it lasts. Never waits for them: a button comes first.
fn round(a: &App, minutes: f64) -> Result<Value, String> {
    let _guard = Busy::take_for(
        &a.tools_busy,
        "the model tools are busy with another job: wait for it to end",
    )?;
    HALT.store(false, Ordering::SeqCst);
    PRACTISING.store(true, Ordering::SeqCst);
    let r = of(a).practise(minutes);
    PRACTISING.store(false, Ordering::SeqCst);
    r
}

/// How long to rest after a round: not at all while there is more to learn.
fn rest_after(r: &Result<Value, String>) -> Duration {
    Duration::from_secs(match r {
        Ok(v) if v["new"].as_u64().unwrap_or(0) > 0 => 0,
        Ok(_) => REST_SECONDS,
        Err(_) => RETRY_SECONDS,
    })
}

/// Practises one lesson at a time while the computer is idle and the switch is on (it is until the person turns it
/// off). Rests when there is nothing new to learn or a round failed.
pub async fn practise_when_idle(app: AppHandle) {
    let mut rest_until = Instant::now();
    loop {
        tokio::time::sleep(Duration::from_secs(LOOK_SECONDS)).await;
        // one lesson after another for as long as the computer stays idle
        while Instant::now() >= rest_until {
            let h = app.clone();
            let went = tauri::async_runtime::spawn_blocking(move || {
                let a = h.state::<App>();
                let on = a.paths.settings()["idleLearn"] != false;
                let still = still_seconds().is_some_and(|s| s >= STILL_SECONDS);
                let l = of(&a);
                if !on || !still || l.tools.python().is_none() || a.tools_busy.load(Ordering::SeqCst) || !quiet() {
                    return None;
                }
                let r = round(&a, ONE_LESSON);
                // ended for a button or by the switch: no rest, the computer is only looked at again
                if HALT.load(Ordering::SeqCst) {
                    return None;
                }
                Some(rest_after(&r))
            })
            .await
            .unwrap_or(None);
            match went {
                Some(rest) => rest_until = Instant::now() + rest,
                None => break,
            }
        }
    }
}

/// Runs work off the main thread with the app's state, as every long command here does.
async fn work<T: Send + 'static>(
    app: AppHandle,
    job: impl FnOnce(&App) -> Result<T, String> + Send + 'static,
) -> Result<T, String> {
    tauri::async_runtime::spawn_blocking(move || job(&app.state::<App>()))
        .await
        .map_err(|e| e.to_string())?
}

/// The state with the switch added: what every command that changes something answers with.
fn told(a: &App) -> Value {
    let mut r = of(a).status();
    r["on"] = json!(a.paths.settings()["idleLearn"] != false);
    r
}

/// Learning's state for the page.
#[tauri::command]
pub async fn learn_status(app: AppHandle) -> Result<Value, String> {
    work(app, |a| Ok(told(a))).await
}

/// Turns practice while idle on or off. Off ends a round that runs now.
#[tauri::command]
pub async fn learn_set(app: AppHandle, on: bool) -> Result<Value, String> {
    work(app, move |a| {
        a.paths.change_settings(|s| s["idleLearn"] = json!(on))?;
        if !on {
            HALT.store(true, Ordering::SeqCst);
        }
        Ok(told(a))
    })
    .await
}

/// Practise now: takes lessons for up to half an hour, idle or not, until Stop.
#[tauri::command]
pub async fn learn_now(app: AppHandle) -> Result<Value, String> {
    work(app, |a| {
        give_way(&a.tools_busy);
        round(a, ASKED_MINUTES)
    })
    .await
}

/// Stop: ends practice, or a first shape that is being made.
#[tauri::command]
pub fn learn_stop(app: AppHandle) -> Result<(), String> {
    HALT.store(true, Ordering::SeqCst);
    let l = of(&app.state::<App>());
    std::fs::create_dir_all(&l.dir).map_err(|e| e.to_string())?;
    std::fs::write(l.dir.join("stop"), b"").map_err(|e| e.to_string())
}

/// Undo: takes back the last round of lessons and counts again what the rest are worth.
#[tauri::command]
pub async fn learn_undo(app: AppHandle) -> Result<Value, String> {
    work(app, |a| {
        let _guard = Busy::tools(&a.tools_busy)?;
        of(a).undo()?;
        of(a).count_again();
        Ok(told(a))
    })
    .await
}

/// Forget: deletes everything learned here and the record of tries.
#[tauri::command]
pub async fn learn_forget(app: AppHandle) -> Result<Value, String> {
    work(app, |a| {
        let _guard = Busy::tools(&a.tools_busy)?;
        of(a).forget()?;
        Ok(told(a))
    })
    .await
}

/// Export: writes this computer's lessons beside the models and opens that folder. Returns the file's name.
#[tauri::command]
pub async fn learn_export(app: AppHandle) -> Result<String, String> {
    let h = app.clone();
    work(app, move |a| {
        let rows = lines(&of(a).lessons());
        if rows.is_empty() {
            return Err("there are no lessons from this computer yet".into());
        }
        let name = "learned-lessons.jsonl";
        write_lines(&a.paths.project().join(name), &rows)?;
        // the file is written whether or not the folder opens
        let _ = h
            .opener()
            .open_path(a.paths.project().to_string_lossy().to_string(), None::<&str>);
        Ok(name.to_string())
    })
    .await
}

/// Import: takes in a file of lessons sent as raw bytes, then counts again what all of them are worth.
#[tauri::command]
pub async fn learn_import(app: AppHandle, request: tauri::ipc::Request<'_>) -> Result<Value, String> {
    let tauri::ipc::InvokeBody::Raw(bytes) = request.body() else {
        return Err("send the file as bytes".into());
    };
    let bytes = bytes.clone();
    work(app, move |a| {
        let _guard = Busy::tools(&a.tools_busy)?;
        let new = of(a).import(&bytes)?;
        if new > 0 {
            of(a).count_again();
        }
        let mut r = told(a);
        r["new"] = json!(new);
        Ok(r)
    })
    .await
}

/// One art view for the next first shape, sent as raw bytes with the view in a header.
#[tauri::command]
pub fn own_art(app: AppHandle, request: tauri::ipc::Request<'_>) -> Result<(), String> {
    let tauri::ipc::InvokeBody::Raw(bytes) = request.body() else {
        return Err("send the picture as bytes".into());
    };
    let view = request.headers().get("a3d-view").and_then(|v| v.to_str().ok());
    let a = app.state::<App>();
    let _guard = Busy::tools(&a.tools_busy)?;
    // a Stop pressed before this shape is not meant for it
    let _ = std::fs::remove_file(of(&a).dir.join("stop"));
    of(&a).put_art(view.unwrap_or(""), bytes)
}

/// First shape: makes it from the three views sent; one model-tools job at a time.
#[tauri::command]
pub async fn own_make(app: AppHandle, height: f64, side_right: bool) -> Result<Value, String> {
    work(app, move |a| {
        let _guard = Busy::tools(&a.tools_busy)?;
        let r = of(a).make(height, side_right);
        of(a).note("First shape", "made", &r);
        r
    })
    .await
}

/// One file of one try of the last first shape, as raw bytes.
#[tauri::command]
pub fn own_file(app: AppHandle, number: usize, name: String) -> Result<tauri::ipc::Response, String> {
    let l = of(&app.state::<App>());
    let read = l.file(number, &name);
    l.handed("First shape", name == "shape.glb", read)
        .map(tauri::ipc::Response::new)
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A learning folder of its own for one test, with no model tools.
    fn learn(name: &str) -> Learn {
        let d = std::env::temp_dir().join(format!("a3d-learn-{name}-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&d);
        Learn {
            dir: d.join("learning"),
            tools: Tools {
                dir: d.join("model-tools"),
                kit: d.join("kit"),
                rules: d.clone(),
            },
            models: d.join("models"),
        }
    }
    fn clear(l: &Learn) {
        let _ = std::fs::remove_dir_all(l.dir.parent().unwrap());
    }
    /// A lesson as learn.py writes it, for the model with the given tag.
    fn lesson(tag: &str) -> String {
        json!({ "tag": tag, "twins": [], "shapes": [{ "way": "cut", "over": { "front": 0.9, "side": 0.8, "back": 0.9 },
            "area": 1.2, "vol": 0.03, "cut": 0.87, "agree": 0.4, "near": 0.5 }], "seconds": 60 })
        .to_string()
    }

    #[test]
    fn the_record_says_what_was_made_and_what_was_kept() {
        let l = learn("record");
        l.note(
            "Paint it",
            "painted",
            &Ok(json!({ "painted": true, "said": "Painted." })),
        );
        l.note("Rig it", "rigged", &Err("no room".into()));
        l.kept("Paint it");
        l.kept("Rig it");
        let t = l.status()["tries"].clone();
        assert_eq!(
            (&t[0]["button"], &t[0]["made"], &t[0]["kept"]),
            (&json!("Rig it"), &json!(false), &json!(false))
        );
        assert_eq!((&t[1]["said"], &t[1]["kept"]), (&json!("Painted."), &json!(true)));
        // a second painting that is left does not take the first one's mark
        l.note("Paint it", "painted", &Ok(json!({ "painted": true, "said": "Again." })));
        assert_eq!(l.status()["tries"][0]["kept"], false);
        for _ in 0..KEEP_TRIES + 5 {
            l.note("Paint it", "painted", &Err("x".into()));
        }
        assert_eq!(lines(&l.tries()).len(), KEEP_TRIES);
        clear(&l);
    }

    #[test]
    fn a_model_is_marked_kept_only_once_it_was_read() {
        let l = learn("handed");
        l.note("Rig it", "rigged", &Ok(json!({ "rigged": true, "said": "Rigged." })));
        let marked = || l.status()["tries"][0]["kept"] == true;
        assert_eq!(l.handed("Rig it", true, Err("gone".into())), Err("gone".into()));
        assert!(!marked(), "a model that could not be read is not kept");
        assert_eq!(l.handed("Rig it", false, Ok(vec![1])), Ok(vec![1]));
        assert!(!marked(), "a picture is not the model");
        assert_eq!(l.handed("Rig it", true, Ok(vec![2])), Ok(vec![2]));
        assert!(marked());
        clear(&l);
    }

    #[test]
    fn a_round_can_be_taken_back_and_is_not_learned_again() {
        let l = learn("undo");
        let rows = [lesson("00000000000000aa"), lesson("00000000000000bb")];
        write_lines(&l.lessons(), &rows).unwrap();
        l.came("practice", 1).unwrap();
        l.came("practice", 1).unwrap();
        assert_eq!(l.history().len(), 1, "one day's practice is one round");
        assert_eq!(l.import(lesson("00000000000000cc").as_bytes()).unwrap(), 1);
        assert_eq!(l.undo().unwrap(), 1);
        assert!(
            !l.dir.join("undone.jsonl").exists(),
            "an import taken back may come again"
        );
        assert_eq!(l.undo().unwrap(), 2);
        assert_eq!(lines(&l.dir.join("undone.jsonl")).len(), 2);
        assert_eq!(l.status()["lessons"], 0);
        assert!(l.undo().is_err());
        l.forget().unwrap();
        assert!(!l.dir.exists());
        clear(&l);
    }

    #[test]
    fn an_import_takes_only_the_numbers_of_real_lessons() {
        let l = learn("import");
        let mut odd: Value = serde_json::from_str(&lesson("00000000000000dd")).unwrap();
        odd["note"] = json!("<b>hello</b>");
        odd["shapes"][0]["from"] = json!("C:\\somewhere");
        let bad = [
            lesson("../../x"),
            lesson("00000000000000ee").replace("0.5", "7"),
            lesson("00000000000000ff").replace("\"way\":\"cut\"", "\"way\":\"other\""),
            "not json".into(),
            "[]".into(),
        ];
        let text = format!("{odd}\n{}\n{odd}\n", bad.join("\n"));
        assert_eq!(l.import(text.as_bytes()).unwrap(), 1);
        let kept = lines(&l.lessons()).join("\n");
        assert!(!kept.contains("hello") && !kept.contains("somewhere"));
        assert_eq!(
            l.import(text.as_bytes()).unwrap(),
            0,
            "a model already known is passed over"
        );
        assert!(l.import(b"hello").is_err());
        assert!(l.import(&[0xff, 0xfe]).is_err());
        assert!(l.import(&vec![b' '; MOST_IMPORT + 1]).is_err());
        clear(&l);
    }

    #[test]
    fn a_line_cut_off_by_a_stop_is_dropped() {
        let l = learn("cut");
        std::fs::create_dir_all(l.dir.join("store")).unwrap();
        std::fs::write(l.lessons(), format!("{}\n{{\"tag\": \"00", lesson("00000000000000aa"))).unwrap();
        assert_eq!(lines(&l.lessons()).len(), 1);
        clear(&l);
    }

    #[test]
    fn a_first_shape_needs_its_views_and_gives_only_its_own_files() {
        let l = learn("shape");
        assert_eq!(l.make(1.75, false).unwrap_err(), "give the front view first");
        assert!(l.make(f64::NAN, false).is_err());
        assert!(l.put_art("../front", b"x").is_err());
        assert!(l.put_art("front", b"not a picture").is_err());
        let one = l.dir.join("out").join("try-1");
        std::fs::create_dir_all(&one).unwrap();
        std::fs::write(one.join("shape.glb"), b"glb").unwrap();
        assert_eq!(l.file(1, "shape.glb").unwrap(), b"glb");
        assert!(l.file(0, "shape.glb").is_err());
        assert!(l.file(1, "../made.json").is_err());
        clear(&l);
    }

    #[test]
    fn practice_rests_only_when_there_is_nothing_to_learn_or_it_failed() {
        assert_eq!(rest_after(&Ok(json!({ "new": 1 }))), Duration::ZERO);
        assert_eq!(rest_after(&Ok(json!({ "new": 0 }))).as_secs(), REST_SECONDS);
        assert_eq!(rest_after(&Err("no room".into())).as_secs(), RETRY_SECONDS);
    }

    #[test]
    fn a_job_that_gives_way_ends_at_once() {
        let halt = AtomicBool::new(true);
        let (program, args) = if cfg!(windows) {
            ("ping", vec!["-n".to_string(), "30".into(), "127.0.0.1".into()])
        } else {
            ("sleep", vec!["30".to_string()])
        };
        let start = Instant::now();
        let dir = std::env::temp_dir();
        let r = run_until(std::path::Path::new(program), &args, &dir, None, (60, 0), Some(&halt)).unwrap();
        assert_eq!(r.code, None);
        assert!(start.elapsed() < Duration::from_secs(10));
        // where the system can tell, it gives an answer without failing
        let _ = still_seconds();
    }
}
