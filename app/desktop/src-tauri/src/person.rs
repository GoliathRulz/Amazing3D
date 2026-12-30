//! Make a person: turns a face picture and a side picture into a realistic person, on this computer's own processor.
//!
//! SETTING UP. The person tools sit beside the model tools: MediaPipe's libraries in their own Python environment,
//! its face points model and picture segmenter, MakeHuman's CC0 body data and its CC0 hair, about 1 GB under the
//! app's data folder. personsetup.py fetches them, each file held to a fingerprint the app carries, and goes on from
//! where it was when it is run again. They need the model tools first, whose Blender builds the person.
//!
//! MAKING. autoperson.py runs the rules pack's facemake.py on the two pictures kept here, with fixed arguments and a
//! time limit: it builds, paints and tunes the face until it meets the fit level picked, then makes the Original, PC
//! and Phone versions. A face short of its level keeps its work, so Make again goes on tuning. Nothing is sent out.
//! Works with: tools.rs (the model tools' Python, and how a program is run), lib.rs (the person_* commands),
//! levels.rs (the fit levels), model-tools/personsetup.py and autoperson.py, app/shell/person.js.
//! Flow: status() says what is there and how far a job is; setup() fetches the tools; put_art() keeps a picture;
//! make() makes the person; file() hands over the results; stop() asks the running job to end.

use crate::tools::{check_png, last_line, run_guarded, write_whole, Tools, NEED_BLENDER_MB};
use serde_json::{json, Value};
use std::path::PathBuf;

/// The pictures a person is made from: the face from the front, and the head from the side.
pub const VIEWS: [&str; 2] = ["face", "side"];
/// The pictures a person may add: the face turned a little to the left and to the right (three-quarter views), and
/// the head from its other side. The face is held to each one given (rules 1.17.45 and later).
pub const MORE_VIEWS: [&str; 3] = ["quarter-left", "quarter-right", "side-other"];
/// The files Make a person leaves for the page: the three versions and the picture comparing the face with the art.
pub const FILES: [&str; 4] = ["person.glb", "person.pc.glb", "person.phone.glb", "compare.png"];
/// What the rules pack must hold for a person to be made: the face route, the three versions, the base bodies, the
/// fit levels and the talking face's packs. An older rules pack has the face route without the rest.
const RULES_NEED: [&str; 5] = [
    "tools/facemake.py",
    "tools/persontiers.py",
    "specs/base-female-human.json",
    "specs/fit-levels.json",
    "third_party/makehuman/face/faceunits01.zip",
];
/// How long the two jobs may take. Each script keeps shorter limits of its own and says why it stopped.
const SETUP_SECONDS: u64 = 2 * 60 * 60;
const MAKE_SECONDS: u64 = 11 * 60 * 60;
/// The youngest and oldest age a person can be made at: adults only.
const AGES: (u32, u32) = (18, 90);

/// The lock file of the person tools' libraries for this computer's system, or None where people are not made.
pub fn lock_name() -> Option<&'static str> {
    match (std::env::consts::OS, std::env::consts::ARCH) {
        ("windows", "x86_64") => Some("person-lock-windows-x64.txt"),
        ("linux", "x86_64") => Some("person-lock-linux-x64.txt"),
        ("macos", "aarch64") => Some("person-lock-macos-arm64.txt"),
        _ => None,
    }
}

/// Errs unless what was asked is something a person can be made with: woman or man, an adult's age, a fit level, and
/// the way the side picture faces.
pub fn check_ask(gender: &str, age: u32, level: &str, facing: &str) -> Result<(), String> {
    if !["woman", "man"].contains(&gender) {
        return Err("pick woman or man".into());
    }
    if !(AGES.0..=AGES.1).contains(&age) {
        return Err(format!("the age is {} to {}", AGES.0, AGES.1));
    }
    if crate::levels::level_bar(level).is_none() {
        return Err("the fit level is lite, normal or realistic".into());
    }
    if !["left", "right"].contains(&facing) {
        return Err("the side picture faces left or right".into());
    }
    Ok(())
}

/// The person tools: where they live, and the model tools they build on.
pub struct Person {
    pub dir: PathBuf,
    pub tools: Tools,
}

impl Person {
    /// The fingerprint of the lock file and the setup script the app carries now: tools set up from others (other
    /// libraries, or other pinned models and data) need setting up again.
    fn mark(&self) -> Option<String> {
        let mut b = std::fs::read(self.tools.kit.join(lock_name()?)).ok()?;
        b.extend(std::fs::read(self.tools.kit.join("personsetup.py")).ok()?);
        Some(crate::updates::sha256(&b))
    }
    /// Whether the person tools are set up from what the app carries now, with their Python still there.
    pub fn ready(&self) -> bool {
        let s: Value = serde_json::from_slice(&std::fs::read(self.dir.join("state.json")).unwrap_or_default())
            .unwrap_or(Value::Null);
        let now = self.mark();
        now.is_some() && s["mark"].as_str() == now.as_deref() && self.python().is_file()
    }
    /// Whether the rules pack in use holds everything Make a person runs.
    pub fn rules_ready(&self) -> bool {
        let kit = self.tools.rules.join("kit");
        RULES_NEED.iter().all(|f| kit.join(f).is_file())
    }
    /// Where the person tools' own Python is.
    fn python(&self) -> PathBuf {
        if cfg!(windows) {
            self.dir.join("venv").join("Scripts").join("python.exe")
        } else {
            self.dir.join("venv").join("bin").join("python")
        }
    }
    /// Removes what a run that never finished left: its temporary folder and progress line. The tools, the face work
    /// and the last person made stay. Called when the app starts, while nothing runs.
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

    /// What the page shows: whether people can be made here, whether the tools are there, how far a job is, the
    /// pictures kept and the last person's report.
    pub fn status(&self) -> Value {
        let art: Vec<&str> = VIEWS
            .iter()
            .chain(MORE_VIEWS.iter())
            .copied()
            .filter(|v| self.dir.join("art").join(format!("{v}.png")).is_file())
            .collect();
        let report: Value =
            serde_json::from_slice(&std::fs::read(self.dir.join("out").join("report.json")).unwrap_or_default())
                .unwrap_or(Value::Null);
        json!({
            "ready": self.ready(), "supported": self.mark().is_some(), "modelTools": self.tools.python().is_some(),
            "rules": self.rules_ready(),
            "progress": self.progress(), "art": art, "report": report,
            "made": FILES.iter().all(|f| self.dir.join("out").join(f).is_file()),
        })
    }

    /// Runs one of the two scripts with the model tools' Python and returns its exit code and last line. A job that
    /// needs memory (need_mb) starts only when that much is free.
    fn job(&self, script: &str, args: &[String], seconds: u64, need_mb: u64) -> Result<(Option<i32>, String), String> {
        let py = self
            .tools
            .python()
            .ok_or("set up the model tools first (Models, Checks, Set up)")?;
        let tmp = self.dir.join("tmp");
        std::fs::create_dir_all(&tmp).map_err(|e| format!("the person tools' folder cannot be used: {e}"))?;
        let all: Vec<String> = std::iter::once(self.tools.kit.join(script).display().to_string())
            .chain(args.iter().cloned())
            .collect();
        let ran = run_guarded(&py, &all, &self.dir, Some(&tmp), seconds, need_mb);
        let _ = std::fs::remove_dir_all(&tmp);
        let _ = std::fs::remove_file(self.dir.join("progress.txt"));
        let ran = ran?;
        // the scripts say in plain words why they stopped (exit 3); anything else is a fault of the tools
        let said = match ran.code {
            Some(0) | Some(3) => last_line(&ran.out),
            _ => format!("The person tools stopped: {}", ran.why(seconds)),
        };
        Ok((ran.code, said))
    }

    /// Fetches what is missing of the person tools. Long: run it off the main thread.
    pub fn setup(&self) -> Result<Value, String> {
        let lock = lock_name()
            .map(|n| self.tools.kit.join(n))
            .filter(|p| p.is_file())
            .ok_or("people are not made on this system yet")?;
        let args = [lock.display().to_string(), self.dir.display().to_string()];
        let (code, said) = self.job("personsetup.py", &args, SETUP_SECONDS, 0)?;
        if code != Some(0) {
            return Err(said);
        }
        write_whole(
            &self.dir.join("state.json"),
            json!({ "mark": self.mark() }).to_string().as_bytes(),
        )?;
        Ok(self.status())
    }

    /// Keeps one picture for the next person: the face from the front, the head from the side, or one of the
    /// pictures a person may add. No bytes for one of those takes it away, so the next person is not held to it.
    pub fn put_art(&self, view: &str, png: &[u8]) -> Result<(), String> {
        let more = MORE_VIEWS.contains(&view);
        if !VIEWS.contains(&view) && !more {
            return Err("a picture is the face, the side, a three-quarter view or the other side".into());
        }
        let art = self.dir.join("art");
        if more && png.is_empty() {
            return match std::fs::remove_file(art.join(format!("{view}.png"))) {
                Err(e) if e.kind() != std::io::ErrorKind::NotFound => Err(e.to_string()),
                _ => Ok(()),
            };
        }
        check_png(png)?;
        std::fs::create_dir_all(&art).map_err(|e| e.to_string())?;
        write_whole(&art.join(format!("{view}.png")), png)
    }

    /// Makes the person from the two pictures kept: woman or man, their age, the fit level and the way the side
    /// picture faces. Returns whether the three versions were made, what to tell the person and the face's report.
    pub fn make(&self, gender: &str, age: u32, level: &str, facing: &str) -> Result<Value, String> {
        if !self.ready() {
            return Err("set up the person tools first".into());
        }
        if !self.rules_ready() {
            return Err("Make a person needs a newer rules pack: press Updates, then Check now".into());
        }
        check_ask(gender, age, level, facing)?;
        let art = self.dir.join("art");
        if let Some(v) = VIEWS.iter().find(|v| !art.join(format!("{v}.png")).is_file()) {
            return Err(format!("give the {v} picture first"));
        }
        let out = self.dir.join("out");
        let _ = std::fs::remove_dir_all(&out);
        let args = [
            self.tools.rules.join("kit").display().to_string(),
            self.dir.display().to_string(),
            art.display().to_string(),
            gender.into(),
            age.to_string(),
            level.into(),
            facing.into(),
            out.display().to_string(),
        ];
        let (code, said) = self.job("autoperson.py", &args, MAKE_SECONDS, NEED_BLENDER_MB)?;
        let made = code == Some(0) && FILES.iter().all(|f| out.join(f).is_file());
        Ok(json!({ "made": made, "said": said, "report": self.status()["report"] }))
    }

    /// One file of the last person, by its fixed name.
    pub fn file(&self, name: &str) -> Result<Vec<u8>, String> {
        if !FILES.contains(&name) {
            return Err("unknown person file".into());
        }
        std::fs::read(self.dir.join("out").join(name)).map_err(|_| "make a person first".to_string())
    }

    /// Asks the running job to end. It looks once a second.
    pub fn stop(&self) -> Result<(), String> {
        std::fs::create_dir_all(&self.dir).map_err(|e| e.to_string())?;
        std::fs::write(self.dir.join("stop"), b"").map_err(|e| e.to_string())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn person(name: &str) -> Person {
        let d = std::env::temp_dir().join(format!("a3d-person-{name}-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&d);
        std::fs::create_dir_all(&d).unwrap();
        let tools = Tools {
            dir: d.join("model-tools"),
            kit: d.join("kit"),
            rules: d.clone(),
        };
        Person {
            dir: d.join("person"),
            tools,
        }
    }

    #[test]
    fn only_what_a_person_can_be_made_with_is_asked() {
        assert!(check_ask("woman", 25, "realistic", "left").is_ok());
        assert!(check_ask("man", 90, "lite", "right").is_ok());
        for (g, a, l, f) in [
            ("child", 25, "normal", "left"),
            ("woman", 17, "normal", "left"),
            ("woman", 91, "normal", "left"),
            ("man", 30, "grand", "left"),
            ("man", 30, "normal", "up"),
        ] {
            assert!(check_ask(g, a, l, f).is_err(), "{g} {a} {l} {f} was taken");
        }
    }

    #[test]
    fn tools_set_up_from_another_lock_or_setup_are_not_ready() {
        let p = person("ready");
        assert!(!p.ready());
        let Some(lock) = lock_name() else {
            return; // people are not made on this system, so there is nothing to check
        };
        std::fs::create_dir_all(&p.tools.kit).unwrap();
        std::fs::write(p.tools.kit.join(lock), "mediapipe==1\n").unwrap();
        std::fs::write(p.tools.kit.join("personsetup.py"), "PINS = 1\n").unwrap();
        std::fs::create_dir_all(p.python().parent().unwrap()).unwrap();
        std::fs::write(p.python(), "").unwrap();
        std::fs::write(p.dir.join("state.json"), json!({ "mark": p.mark() }).to_string()).unwrap();
        assert!(p.ready());
        std::fs::write(p.tools.kit.join("personsetup.py"), "PINS = 2\n").unwrap();
        assert!(!p.ready(), "other pinned models or data need setting up again");
        let _ = std::fs::remove_dir_all(p.dir.parent().unwrap());
    }

    #[test]
    fn only_real_pictures_and_the_persons_own_files_pass() {
        let p = person("files");
        let mut png = b"\x89PNG\r\n\x1a\n\0\0\0\x0dIHDR".to_vec();
        png.extend(512u32.to_be_bytes());
        png.extend(768u32.to_be_bytes());
        p.put_art("face", &png).unwrap();
        for view in ["../face", "front", ""] {
            assert!(p.put_art(view, &png).is_err());
        }
        assert!(p.put_art("side", b"not a picture").is_err());
        assert_eq!(p.status()["art"], json!(["face"]));
        p.put_art("quarter-left", &png).unwrap();
        assert_eq!(p.status()["art"], json!(["face", "quarter-left"]));
        p.put_art("quarter-left", b"").unwrap();
        p.put_art("side-other", b"").unwrap();
        assert!(p.put_art("face", b"").is_err(), "the face picture is never taken away");
        assert_eq!(p.status()["art"], json!(["face"]));
        std::fs::create_dir_all(p.dir.join("out")).unwrap();
        std::fs::write(p.dir.join("out/person.glb"), b"glb").unwrap();
        assert_eq!(p.file("person.glb").unwrap(), b"glb");
        assert_eq!(p.file("compare.png").unwrap_err(), "make a person first");
        for name in ["../art/face.png", "report.json", ""] {
            assert_eq!(p.file(name).unwrap_err(), "unknown person file");
        }
        let _ = std::fs::remove_dir_all(p.dir.parent().unwrap());
    }

    #[test]
    fn nothing_is_made_before_the_tools_are_set_up() {
        let p = person("unready");
        assert_eq!(
            p.make("woman", 25, "realistic", "left").unwrap_err(),
            "set up the person tools first"
        );
        let _ = std::fs::remove_dir_all(p.dir.parent().unwrap());
    }

    #[test]
    fn an_older_rules_pack_is_named_not_run() {
        let p = person("rules");
        assert!(!p.rules_ready());
        for f in RULES_NEED {
            let f = p.tools.rules.join("kit").join(f);
            std::fs::create_dir_all(f.parent().unwrap()).unwrap();
            std::fs::write(f, b"x").unwrap();
        }
        assert!(p.rules_ready());
        std::fs::remove_file(p.tools.rules.join("kit").join(RULES_NEED[1])).unwrap();
        assert!(
            !p.rules_ready(),
            "a rules pack without the three versions cannot make a person"
        );
        let _ = std::fs::remove_dir_all(p.dir.parent().unwrap());
    }

    #[test]
    fn tidy_keeps_the_tools_the_work_and_the_last_person() {
        let p = person("tidy");
        for f in [
            "tmp/x.bin",
            "progress.txt",
            "stop",
            "venv/keep",
            "work/face/report.json",
            "out/person.glb",
        ] {
            let f = p.dir.join(f);
            std::fs::create_dir_all(f.parent().unwrap()).unwrap();
            std::fs::write(f, b"x").unwrap();
        }
        p.tidy();
        for gone in ["tmp", "progress.txt", "stop"] {
            assert!(!p.dir.join(gone).exists(), "{gone} is still there");
        }
        for kept in ["venv/keep", "work/face/report.json", "out/person.glb"] {
            assert!(p.dir.join(kept).is_file(), "{kept} went");
        }
        let _ = std::fs::remove_dir_all(p.dir.parent().unwrap());
    }
}
