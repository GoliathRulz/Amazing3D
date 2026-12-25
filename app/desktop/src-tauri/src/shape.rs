//! Make the model: turns front, side and back art into a 3D shape on this computer's own graphics card.
//!
//! SETTING UP. The shape tools are a second, larger set beside the model tools: PyTorch and a few libraries, TripoSG's
//! code and its weights, about 13 GB in a folder the person picks. shapesetup.py fetches them, each file held to a
//! fingerprint the app or its rules pack carries, and goes on from where it was when it is run again. They are offered
//! only where the app has a lock file for them and the computer has an NVIDIA card with enough memory.
//!
//! MAKING. autoshape.py runs the rules pack's makeshape.py on the three views kept here, with fixed arguments and a
//! time limit, and leaves the better of two shapes with a comparison picture for each view. Nothing is sent anywhere.
//! Works with: tools.rs (the model tools' Python, and how a program is run), lib.rs (the shape_* commands),
//! model-tools/shapesetup.py and autoshape.py, app/shell (Models, Make the model).
//! Flow: status() says what is there and how far a job is; setup() fetches the tools; put_art() keeps a view; make()
//! makes the shape; file() hands over the results; stop() asks the running job to end.

use crate::tools::{check_png, last_line, run_for, run_guarded, write_whole, Tools, NEED_SHAPE_MB, VIEWS};
use serde_json::{json, Value};
use std::path::{Path, PathBuf};

/// The shape tools' own folder inside one the person picks.
pub const OWN_FOLDER: &str = "Amazing3D shape tools";
/// The files Make the model leaves for the page: the shape and its comparison pictures.
pub const FILES: [&str; 4] = ["shape.glb", "front.png", "side.png", "back.png"];
/// How long the two jobs may take. Each script keeps shorter limits of its own and says why it stopped.
const SETUP_SECONDS: u64 = 8 * 60 * 60;
const MAKE_SECONDS: u64 = 60 * 60;
/// How long the drives may take to tell their free space.
const ROOM_SECONDS: u64 = 20;
/// The least memory a graphics card must have, in MB: what a card sold as 8 GB reports.
const CARD_MB: u64 = 8000;
/// The shortest and tallest figure that can be asked for, in metres.
const HEIGHTS: (f64, f64) = (0.1, 20.0);

/// Errs unless a height is one a figure can have, in metres.
pub fn check_height(height: f64) -> Result<(), String> {
    // written this way round so that a height that is not a number is refused too
    if !(height >= HEIGHTS.0 && height <= HEIGHTS.1) {
        return Err(format!("the height is {} to {} metres", HEIGHTS.0, HEIGHTS.1));
    }
    Ok(())
}

/// The lock file of the shape tools' libraries for this computer's system, or None where shapes are not offered.
pub fn lock_name() -> Option<&'static str> {
    match (std::env::consts::OS, std::env::consts::ARCH) {
        ("windows", "x86_64") => Some("shape-lock-windows-x64.txt"),
        _ => None,
    }
}

/// Reads the first card's name and memory in MB from what nvidia-smi printed.
fn read_card(out: &str) -> Option<(String, u64)> {
    let (name, mb) = out.lines().next()?.rsplit_once(',')?;
    Some((name.trim().to_string(), mb.trim().parse().ok()?))
}

/// The NVIDIA card in this computer: its name and memory in MB, or None when there is none.
fn card() -> Option<(String, u64)> {
    let args = ["--query-gpu=name,memory.total", "--format=csv,noheader,nounits"].map(String::from);
    let r = run_for(Path::new("nvidia-smi"), &args, &std::env::temp_dir(), None, 20).ok()?;
    (r.code == Some(0)).then(|| read_card(&r.out)).flatten()
}

/// The shape tools: where they live, and the model tools they build on.
pub struct Shape {
    pub dir: PathBuf,
    pub tools: Tools,
}

impl Shape {
    /// The fingerprint of the lock file the app carries now: tools set up from another one need setting up again.
    fn lock_mark(&self) -> Option<String> {
        let b = std::fs::read(self.tools.kit.join(lock_name()?)).ok()?;
        Some(crate::updates::sha256(&b))
    }
    /// The fingerprint of the code and weights the rules pack pins now (makeshape.py's CODE and WEIGHTS): a rules
    /// update that pins others needs them fetched, so the tools are set up again.
    fn pins_mark(&self) -> Option<String> {
        let text = std::fs::read_to_string(self.tools.rules.join("kit").join("tools").join("makeshape.py")).ok()?;
        let from = text.find("\nCODE = {")?;
        let weights = from + text[from..].find("\nWEIGHTS = {")?;
        let to = weights + 1 + text[weights + 1..].find("\n}")? + 2;
        Some(crate::updates::sha256(&text.as_bytes()[from..to]))
    }
    /// Whether the shape tools are set up, from the lock file the app carries now and the code and weights the rules
    /// pin, with their Python still there.
    pub fn ready(&self) -> bool {
        let s: Value = serde_json::from_slice(&std::fs::read(self.dir.join("state.json")).unwrap_or_default())
            .unwrap_or(Value::Null);
        let now = self.lock_mark();
        now.is_some()
            && s["lock"].as_str() == now.as_deref()
            && s["pins"].as_str() == self.pins_mark().as_deref()
            && self.python().is_file()
    }
    /// Whether the tools were set up by an app from before the rules' pins were noted: the lock matches and their
    /// Python is there, but no pins were written. What is there may well be whole, so it is checked before any setup
    /// is asked.
    pub fn unnoted(&self) -> bool {
        let s: Value = serde_json::from_slice(&std::fs::read(self.dir.join("state.json")).unwrap_or_default())
            .unwrap_or(Value::Null);
        let now = self.lock_mark();
        now.is_some() && s["lock"].as_str() == now.as_deref() && s["pins"].is_null() && self.python().is_file()
    }
    /// Where the shape tools' own Python is.
    fn python(&self) -> PathBuf {
        if cfg!(windows) {
            self.dir.join("venv").join("Scripts").join("python.exe")
        } else {
            self.dir.join("venv").join("bin").join("python")
        }
    }
    /// Checks the tools an older app set up against what the rules pin now, fetching nothing, and notes them as set
    /// up when they are whole. Tools that are not whole are left for Set up shape tools.
    pub fn recheck(&self) -> Result<Value, String> {
        if !self.unnoted() {
            return Ok(self.status());
        }
        let lock = lock_name()
            .map(|n| self.tools.kit.join(n))
            .ok_or("shapes are not made on this system yet")?;
        let args = ["--check".into(), self.tools.rules.join("kit"), lock, self.dir.clone()];
        let (code, _) = self.job("shapesetup.py", &args, SETUP_SECONDS, 0)?;
        if code == Some(0) {
            self.note()?;
        }
        Ok(self.status())
    }
    /// Notes the tools as set up from the lock file and pins of now.
    fn note(&self) -> Result<(), String> {
        write_whole(
            &self.dir.join("state.json"),
            json!({ "lock": self.lock_mark(), "pins": self.pins_mark() })
                .to_string()
                .as_bytes(),
        )
    }
    /// Whether a setup has fetched anything into the folder yet. A folder holding only what a setup makes before its
    /// first download (its temp folder, a progress line) has not begun, so another folder may still be picked.
    pub fn begun(&self) -> bool {
        ["state.json", "venv", "code", "weights", "libraries.sha256"]
            .iter()
            .any(|n| self.dir.join(n).exists())
    }
    /// Takes away a folder a setup made but never fetched anything into. A folder that has begun is left alone.
    pub fn forget(&self) {
        if self.dir.exists() && !self.begun() {
            let _ = std::fs::remove_dir_all(&self.dir);
        }
    }
    /// Removes what a run that never finished left: its temporary folder and progress line. The shape tools, their
    /// weights and the last shape made stay. Called when the app starts, while nothing runs.
    pub fn tidy(&self) {
        let _ = std::fs::remove_dir_all(self.dir.join("tmp"));
        let _ = std::fs::remove_file(self.dir.join("progress.txt"));
        self.unstop();
    }
    /// Clears a Stop left from before, at the start of a new job.
    pub fn unstop(&self) {
        let _ = std::fs::remove_file(self.dir.join("stop"));
    }
    /// The running job's progress line, or nothing.
    pub fn progress(&self) -> String {
        std::fs::read_to_string(self.dir.join("progress.txt")).unwrap_or_default()
    }

    /// What the page shows: whether shapes can be made here, why not, and how far a running job is.
    pub fn status(&self) -> Value {
        let mut r = json!({
            "ready": self.ready(), "folder": self.dir.display().to_string(), "supported": self.lock_mark().is_some(),
            "progress": self.progress(), "recheck": self.unnoted(),
        });
        if r["supported"] == true {
            match card() {
                Some((name, mb)) => {
                    r["card"] = json!(name);
                    r["cardFits"] = json!(mb >= CARD_MB);
                }
                None => r["cardFits"] = json!(false),
            }
        }
        // once a setup has begun in a folder it goes on there, so no other drive is offered
        if r["cardFits"] == true && !self.begun() {
            r["room"] = self.room();
        }
        r
    }

    /// How much room the drives have for the shape tools, as shapesetup.py tells it, or null when it cannot be told.
    fn room(&self) -> Value {
        let Some(py) = self.tools.python() else {
            return Value::Null;
        };
        let args = [self.tools.kit.join("shapesetup.py"), "--room".into(), self.dir.clone()];
        let args = args.map(|p| p.display().to_string());
        run_for(&py, &args, &std::env::temp_dir(), None, ROOM_SECONDS)
            .ok()
            .filter(|r| r.code == Some(0))
            .and_then(|r| serde_json::from_str(last_line(&r.out).trim()).ok())
            .unwrap_or(Value::Null)
    }

    /// Runs one of the two scripts with the model tools' Python and returns its exit code and last line. A job that
    /// needs memory (need_mb) starts only when that much is free.
    fn job(&self, script: &str, args: &[PathBuf], seconds: u64, need_mb: u64) -> Result<(Option<i32>, String), String> {
        let py = self
            .tools
            .python()
            .ok_or("set up the model tools first (Models, Checks, Set up)")?;
        let tmp = self.dir.join("tmp");
        std::fs::create_dir_all(&tmp).map_err(|e| format!("that folder cannot be used: {e}"))?;
        let all: Vec<String> = std::iter::once(self.tools.kit.join(script))
            .chain(args.iter().cloned())
            .map(|p| p.display().to_string())
            .collect();
        let ran = run_guarded(&py, &all, &self.dir, Some(&tmp), seconds, need_mb);
        let _ = std::fs::remove_dir_all(&tmp);
        let _ = std::fs::remove_file(self.dir.join("progress.txt"));
        let ran = ran?;
        // the scripts say in plain words why they stopped (exit 3); anything else is a fault of the tools
        let said = match ran.code {
            Some(0) | Some(3) => last_line(&ran.out),
            _ => format!("The shape tools stopped: {}", ran.why(seconds)),
        };
        Ok((ran.code, said))
    }

    /// Fetches what is missing of the shape tools. Long: run it off the main thread.
    pub fn setup(&self) -> Result<Value, String> {
        let lock = lock_name()
            .map(|n| self.tools.kit.join(n))
            .filter(|p| p.is_file())
            .ok_or("shapes are not made on this system yet")?;
        if !card().is_some_and(|(_, mb)| mb >= CARD_MB) {
            return Err("making shapes needs an NVIDIA graphics card with at least 8 GB of memory".into());
        }
        let (code, said) = self.job(
            "shapesetup.py",
            &[self.tools.rules.join("kit"), lock, self.dir.clone()],
            SETUP_SECONDS,
            0,
        )?;
        if code != Some(0) {
            // a setup that stopped before fetching anything leaves no folder behind, so another can be picked
            self.forget();
            return Err(said);
        }
        self.note()?;
        Ok(self.status())
    }

    /// Keeps one art view for the next shape.
    pub fn put_art(&self, view: &str, png: &[u8]) -> Result<(), String> {
        if !VIEWS.contains(&view) {
            return Err("a view is front, side or back".into());
        }
        check_png(png)?;
        let art = self.dir.join("art");
        std::fs::create_dir_all(&art).map_err(|e| e.to_string())?;
        std::fs::write(art.join(format!("{view}.png")), png).map_err(|e| e.to_string())
    }

    /// Makes the shape from the three views kept. Returns whether it was made and what to tell the person.
    pub fn make(&self, height: f64) -> Result<Value, String> {
        if !self.ready() {
            return Err("set up the shape tools first".into());
        }
        check_height(height)?;
        let art = self.dir.join("art");
        if let Some(v) = VIEWS.iter().find(|v| !art.join(format!("{v}.png")).is_file()) {
            return Err(format!("give the {v} view first"));
        }
        let out = self.dir.join("out");
        let _ = std::fs::remove_dir_all(&out);
        let args = [
            self.tools.rules.join("kit"),
            self.dir.clone(),
            art,
            height.to_string().into(),
            out.clone(),
        ];
        let (code, said) = self.job("autoshape.py", &args, MAKE_SECONDS, NEED_SHAPE_MB)?;
        let made = code == Some(0) && FILES.iter().all(|f| out.join(f).is_file());
        let side: Value =
            serde_json::from_slice(&std::fs::read(out.join("side.json")).unwrap_or_default()).unwrap_or(Value::Null);
        Ok(json!({ "made": made, "said": said, "sideRight": side["right"] == true }))
    }

    /// One file of the last shape, by its fixed name.
    pub fn file(&self, name: &str) -> Result<Vec<u8>, String> {
        if !FILES.contains(&name) {
            return Err("unknown shape file".into());
        }
        std::fs::read(self.dir.join("out").join(name)).map_err(|_| "make a shape first".to_string())
    }

    /// Asks the running job to end. It looks once a second. The folder is made if a first setup has not made it yet,
    /// so a Stop pressed while the card is still being looked at is kept for the job.
    pub fn stop(&self) -> Result<(), String> {
        std::fs::create_dir_all(&self.dir).map_err(|e| e.to_string())?;
        std::fs::write(self.dir.join("stop"), b"").map_err(|e| e.to_string())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn shape(name: &str) -> Shape {
        let d = std::env::temp_dir().join(format!("a3d-shape-{name}-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&d);
        std::fs::create_dir_all(&d).unwrap();
        let tools = Tools {
            dir: d.join("model-tools"),
            kit: d.join("kit"),
            rules: d.clone(),
        };
        Shape {
            dir: d.join("shape"),
            tools,
        }
    }

    #[test]
    fn tools_an_older_app_set_up_are_checked_not_set_up_again() {
        let s = shape("unnoted");
        assert!(!s.unnoted(), "no tools at all is not an older setup");
        let Some(lock) = lock_name() else {
            return; // shapes are not made on this system, so there is nothing to check
        };
        std::fs::create_dir_all(&s.tools.kit).unwrap();
        std::fs::write(s.tools.kit.join(lock), "torch==1\n").unwrap();
        let pins = s.tools.rules.join("kit").join("tools");
        std::fs::create_dir_all(&pins).unwrap();
        let code = "CODE = {\n    'commit': 'aaa',\n}\nWEIGHTS = {\n    'revision': 'bbb',\n}\n";
        std::fs::write(pins.join("makeshape.py"), format!("x = 1\n{code}")).unwrap();
        std::fs::create_dir_all(s.python().parent().unwrap()).unwrap();
        std::fs::write(s.python(), "").unwrap();
        let state = |v: Value| std::fs::write(s.dir.join("state.json"), v.to_string()).unwrap();
        state(json!({ "lock": s.lock_mark() }));
        assert!(
            s.unnoted() && !s.ready(),
            "a setup from before the pins were noted is checked first"
        );
        s.note().unwrap();
        assert!(!s.unnoted() && s.ready(), "once noted it is ready");
        state(json!({ "lock": "another" }));
        assert!(!s.unnoted(), "tools from another lock file need setting up again");
    }

    #[test]
    fn a_card_is_read_from_what_its_driver_says() {
        assert_eq!(
            read_card("NVIDIA GeForce RTX 4070 SUPER, 12282\n"),
            Some(("NVIDIA GeForce RTX 4070 SUPER".into(), 12282))
        );
        assert_eq!(read_card(""), None);
        assert_eq!(read_card("NVIDIA-SMI has failed, no driver"), None);
    }

    #[test]
    fn only_real_views_and_the_shapes_own_files_pass() {
        let s = shape("files");
        let mut png = b"\x89PNG\r\n\x1a\n\0\0\0\x0dIHDR".to_vec();
        png.extend(512u32.to_be_bytes());
        png.extend(768u32.to_be_bytes());
        s.put_art("front", &png).unwrap();
        for view in ["../front", "top", ""] {
            assert!(s.put_art(view, &png).is_err());
        }
        assert!(s.put_art("side", b"not a picture").is_err());
        std::fs::create_dir_all(s.dir.join("out")).unwrap();
        std::fs::write(s.dir.join("out/shape.glb"), b"glb").unwrap();
        assert_eq!(s.file("shape.glb").unwrap(), b"glb");
        assert_eq!(s.file("back.png").unwrap_err(), "make a shape first");
        for name in ["../art/front.png", "makeshape.json", ""] {
            assert_eq!(s.file(name).unwrap_err(), "unknown shape file");
        }
        let _ = std::fs::remove_dir_all(s.dir.parent().unwrap());
    }

    #[test]
    fn a_folder_nothing_was_fetched_into_can_be_left_for_another() {
        let s = shape("begun");
        std::fs::create_dir_all(s.dir.join("tmp")).unwrap();
        std::fs::write(s.dir.join("progress.txt"), "Checking the drive").unwrap();
        assert!(!s.begun());
        s.forget();
        assert!(!s.dir.exists(), "a folder a setup made but never fetched into goes");
        std::fs::create_dir_all(s.dir.join("weights")).unwrap();
        assert!(s.begun());
        s.forget();
        assert!(s.dir.join("weights").is_dir(), "a folder with downloads in it stays");
        let _ = std::fs::remove_dir_all(s.dir.parent().unwrap());
    }

    #[test]
    fn tidy_keeps_the_tools_and_the_last_shape() {
        let s = shape("tidy");
        for f in ["tmp/x.bin", "progress.txt", "stop", "venv/keep", "out/shape.glb"] {
            let f = s.dir.join(f);
            std::fs::create_dir_all(f.parent().unwrap()).unwrap();
            std::fs::write(f, b"x").unwrap();
        }
        s.tidy();
        for gone in ["tmp", "progress.txt", "stop"] {
            assert!(!s.dir.join(gone).exists(), "{gone} is still there");
        }
        assert!(s.dir.join("venv/keep").is_file() && s.dir.join("out/shape.glb").is_file());
        let _ = std::fs::remove_dir_all(s.dir.parent().unwrap());
    }

    #[test]
    fn a_stop_pressed_before_the_folder_exists_is_kept_until_the_next_job() {
        let s = shape("stop");
        s.stop().unwrap();
        assert!(s.dir.join("stop").is_file());
        s.unstop();
        assert!(!s.dir.join("stop").exists());
        let _ = std::fs::remove_dir_all(s.dir.parent().unwrap());
    }

    #[test]
    fn tools_set_up_for_other_pinned_weights_are_not_ready() {
        let s = shape("pins");
        let tools = s.tools.rules.join("kit").join("tools");
        std::fs::create_dir_all(&tools).unwrap();
        let pins = "x = 1\nCODE = {\n    'commit': 'aaa',\n}\nWEIGHTS = {\n    'revision': 'bbb',\n}\nrest = 2\n";
        std::fs::write(tools.join("makeshape.py"), pins).unwrap();
        let one = s.pins_mark().unwrap();
        std::fs::write(tools.join("makeshape.py"), pins.replace("rest = 2", "rest = 3")).unwrap();
        assert_eq!(
            s.pins_mark().unwrap(),
            one,
            "a change outside the pins keeps the tools ready"
        );
        std::fs::write(tools.join("makeshape.py"), pins.replace("bbb", "ccc")).unwrap();
        assert_ne!(s.pins_mark().unwrap(), one, "new pinned weights need setting up again");
        let _ = std::fs::remove_dir_all(s.dir.parent().unwrap());
    }

    #[test]
    fn nothing_is_made_before_the_tools_are_set_up() {
        let s = shape("unready");
        assert!(!s.ready());
        assert_eq!(s.make(1.75).unwrap_err(), "set up the shape tools first");
        let _ = std::fs::remove_dir_all(s.dir.parent().unwrap());
    }
}
