//! Model tools and model checks: the rules pack's Python checks (checks/), run on the person's own models with a
//! Python the app sets up once, so a model is checked against its art before it counts as done.
//!
//! SETTING UP. The checks need Python 3.13 with Blender's bpy module and a few libraries. Setting up makes a private
//! Python environment under <data>/model-tools/venv from a Python 3.13 already on the computer (the one the person
//! names, else the Windows py launcher, else python3.13 on the PATH) and installs the exact packages in the app's lock
//! file for this system (model-tools/lock-<system>.txt). pip runs with --require-hashes, --no-deps and
//! --only-binary, so every file is checked against the SHA-256 in the lock before it is used and nothing is built
//! or fetched that the lock does not name. Nothing is set up until the person presses Set up.
//!
//! CHECKING. Only the checks in model-tools/checks.json run, each with its fixed arguments filled from the model's
//! own files (never from anything typed), with no shell, a time limit, and its output cut to the last 64 KB. Exit 0 is
//! a pass, 1 or 3 a fault, 2 a check that does not apply (or a view it needs is missing); anything else is a check
//! that could not run. The results go in the model's folder (checks.json) with the time and each file's hash, so a
//! changed file makes them stale.
//!
//! DONE. A model is marked done only when every check passed or does not apply, on the files it has now.
//! Works with: lib.rs (the tools_* and checks_* commands), project.rs (the models folder, art views), app/shell.
//! Flow: status() says what is set up; setup() makes the environment; run() runs the checks for one model and writes
//! its results; done() reads them back and marks the library entry.

use crate::levels::{check_bar, level_bar, level_of};
use serde_json::{json, Value};
use std::io::Read;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Mutex;
use std::time::{Duration, Instant};

/// The art views a model can have, and the largest art picture kept.
pub const VIEWS: [&str; 3] = ["front", "side", "back"];
pub const MAX_ART: usize = 30 * 1024 * 1024;
/// The most of a check's output kept, and how long setting up may take.
const MAX_OUT: usize = 64 * 1024;
const SETUP_SECONDS: u64 = 60 * 60;

/// Something made from a model by one script: the folder it works in (also what it is called when a file is asked for
/// too early), how long it may take, a little more than the script's own limit so it normally ends itself and says why,
/// and the files it leaves for the page.
struct Job {
    folder: &'static str,
    script: &'static str,
    seconds: u64,
    files: &'static [&'static str],
}
/// Rig it: leaves the rigged model and two pictures of it.
const RIG: Job = Job {
    folder: "rig",
    script: "autorig.py",
    seconds: 22 * 60,
    files: &["rigged.glb", "rest.png", "posed.png"],
};
/// Paint it: leaves the painted model, a picture of each view beside the art, and one from the front corner.
const PAINT: Job = Job {
    folder: "paint",
    script: "autopaint.py",
    seconds: 17 * 60,
    files: &["painted.glb", "front.png", "side.png", "back.png", "corner.png"],
};

/// The lock file for this computer's system, or None where no lock exists.
pub fn lock_name() -> Option<&'static str> {
    match (std::env::consts::OS, std::env::consts::ARCH) {
        ("windows", "x86_64") => Some("lock-windows-x64.txt"),
        ("linux", "x86_64") => Some("lock-linux-x64.txt"),
        ("macos", "aarch64") => Some("lock-macos-arm64.txt"),
        _ => None,
    }
}

/// The Python inside the environment, by system.
fn venv_python(venv: &Path) -> PathBuf {
    if cfg!(windows) {
        venv.join("Scripts").join("python.exe")
    } else {
        venv.join("bin").join("python")
    }
}

/// How a program ended: its exit code (None when stopped for running too long) and the end of its output.
#[derive(Default)]
pub struct Ran {
    pub code: Option<i32>,
    pub out: String,
    pub err: String,
    /// The memory left free, in MB, when the program was stopped because the computer was nearly out of it.
    pub low_memory: Option<u64>,
}

impl Ran {
    /// What the person reads: the last line printed, else the last error line. A Python crash shows its error.
    pub fn said(&self) -> String {
        let l = last_line(&self.out);
        if l.is_empty() || self.crashed() {
            last_line(&self.err)
        } else {
            l
        }
    }
    /// Why a setup step or a tool failed: the error it printed (pip and Python write errors there), else its last
    /// line, and in plain words when it ran out of time.
    pub fn why(&self, seconds: u64) -> String {
        if let Some(free) = self.low_memory {
            return format!(
                "the computer was nearly out of memory ({} free), so it was stopped before the computer froze; \
                 your files are kept. Close other programs and try again",
                gb(free)
            );
        }
        if self.code.is_none() {
            return format!("it took longer than {} minutes and was stopped", seconds.div_ceil(60));
        }
        let e = last_line(&self.err);
        if e.is_empty() {
            last_line(&self.out)
        } else {
            e
        }
    }
    /// Whether the program was Python crashing.
    fn crashed(&self) -> bool {
        self.err.contains("Traceback (most recent call last)")
    }
    /// The check's verdict: a Python crash (a traceback) is a check that could not run, whatever its exit code.
    pub fn verdict(&self) -> &'static str {
        if self.crashed() {
            "error"
        } else {
            verdict(self.code)
        }
    }
}

/// The least memory, in MB, kept free while a job runs: below this (or below 5% of the computer's memory, if that
/// is more) for STARVED_SAMPLES readings in a row, the job is stopped before the computer freezes or other programs
/// crash. Each reading is a second apart, so a short spike does not stop a job.
const FLOOR_MB: u64 = 1024;
const STARVED_SAMPLES: u32 = 3;
/// How much memory each kind of job must find free before it starts, in MB: what it used at its peak, with room
/// to spare. Making a shape peaked at 6.5 GB on a test computer; the Blender jobs are set from the same tests.
pub const NEED_SHAPE_MB: u64 = 7 * 1024;
pub const NEED_BLENDER_MB: u64 = 2 * 1024;

/// Megabytes in words for the person, in GB with one decimal.
fn gb(mb: u64) -> String {
    format!("{:.1} GB", mb as f64 / 1024.0)
}

/// The memory free now and the computer's whole memory, in MB, or None where it cannot be read.
pub fn memory_mb() -> Option<(u64, u64)> {
    let mut s = sysinfo::System::new().ok()?;
    s.refresh_memory();
    let (free, all) = (s.available_memory() / (1024 * 1024), s.total_memory() / (1024 * 1024));
    (all > 0).then_some((free, all))
}

/// The memory a job may not take the computer below, in MB.
fn floor_mb(all: u64) -> u64 {
    #[cfg(test)]
    if let Some(f) = TEST_FLOOR.with(|f| f.get()) {
        return f;
    }
    FLOOR_MB.max(all / 20)
}

#[cfg(test)]
thread_local! {
    /// A floor a test sets for its own thread, to see a job stopped for memory without using the memory up.
    static TEST_FLOOR: std::cell::Cell<Option<u64>> = const { std::cell::Cell::new(None) };
}

/// Refuses to start a job when the computer has too little memory free for it, saying how much it needs and has.
/// Where memory cannot be read, the job starts and the watch while it runs is the only guard.
pub fn room_for(need_mb: u64) -> Result<(), String> {
    match memory_mb() {
        Some((free, all)) if need_mb > 0 && free < need_mb.saturating_add(floor_mb(all)) => Err(format!(
            "this needs about {} of free memory and the computer has {} free: close other programs and try again",
            gb(need_mb.saturating_add(floor_mb(all))),
            gb(free)
        )),
        _ => Ok(()),
    }
}

/// The programs running now, by process id, so the app can end them, and what they started, when it closes.
static RUNNING: Mutex<Vec<u32>> = Mutex::new(Vec::new());

/// Ends one program and every program it started: on Windows the whole process tree, elsewhere its process group
/// (run_for makes each program the leader of its own group).
fn end_tree(pid: u32) {
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        let _ = Command::new("taskkill")
            .args(["/T", "/F", "/PID", &pid.to_string()])
            .creation_flags(0x0800_0000)
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .status();
    }
    #[cfg(unix)]
    {
        let _ = Command::new("kill")
            .args(["-KILL", "--", &format!("-{pid}")])
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .status();
    }
}

/// Ends every program the app started that is still running: called when the app closes, so no setup or shape job
/// goes on using the drive and the graphics card with no window to stop it.
pub fn end_all() {
    let pids: Vec<u32> = RUNNING.lock().map(|mut r| std::mem::take(&mut *r)).unwrap_or_default();
    for pid in pids {
        end_tree(pid);
    }
}

/// How long the output of a program that has ended is waited for: a program it started and left behind could
/// otherwise hold the output open for ever.
const DRAIN_SECONDS: u64 = 10;

/// Runs a program with the given arguments, no shell, in the given folder, for at most the given seconds. Its temp
/// folder, when given, is made first so its temporary files never fall back to the system drive. Python is told to
/// write UTF-8, so a path in any language reads back as written.
pub fn run_for(program: &Path, args: &[String], dir: &Path, tmp: Option<&Path>, seconds: u64) -> Result<Ran, String> {
    run_guarded(program, args, dir, tmp, seconds, 0)
}

/// run_for for a heavy job: it starts only with need_mb of memory free (room_for), and like every job it is stopped
/// if the computer comes close to running out while it runs.
pub fn run_guarded(
    program: &Path,
    args: &[String],
    dir: &Path,
    tmp: Option<&Path>,
    seconds: u64,
    need_mb: u64,
) -> Result<Ran, String> {
    run_until(program, args, dir, tmp, (seconds, need_mb), None)
}

/// run_guarded for a job that gives way: it is ended, with what it started, as soon as the halt flag is set. The
/// limits are the seconds it may take and the memory it must find free, in MB.
pub fn run_until(
    program: &Path,
    args: &[String],
    dir: &Path,
    tmp: Option<&Path>,
    (seconds, need_mb): (u64, u64),
    halt: Option<&AtomicBool>,
) -> Result<Ran, String> {
    room_for(need_mb)?;
    let mut cmd = Command::new(program);
    if let Some(t) = tmp {
        std::fs::create_dir_all(t).map_err(|e| format!("{} cannot be used for temporary files: {e}", t.display()))?;
        // temporary files (pip downloads, Blender renders) stay in the model tools' own folder, never the system drive
        cmd.env("TEMP", t).env("TMP", t).env("TMPDIR", t);
    }
    cmd.args(args)
        .current_dir(dir)
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .env("PYTHONDONTWRITEBYTECODE", "1")
        .env("PYTHONNOUSERSITE", "1")
        .env("PYTHONUTF8", "1")
        .env("PYTHONIOENCODING", "utf-8");
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        // CREATE_NO_WINDOW: no console window flashes up for each check; BELOW_NORMAL_PRIORITY_CLASS: a long job
        // gives way to the person's own programs, so the computer stays usable while it runs
        cmd.creation_flags(0x0800_0000 | 0x0000_4000);
    }
    #[cfg(unix)]
    {
        use std::os::unix::process::CommandExt;
        // its own process group, so ending it ends what it started too
        cmd.process_group(0);
    }
    let mut child = cmd
        .spawn()
        .map_err(|e| format!("{} could not start: {e}", program.display()))?;
    let pid = child.id();
    if let Ok(mut r) = RUNNING.lock() {
        r.push(pid);
    }
    let read = |mut pipe: Box<dyn Read + Send>| {
        let (tx, rx) = std::sync::mpsc::channel();
        std::thread::spawn(move || {
            let mut b = Vec::new();
            let _ = pipe.read_to_end(&mut b);
            let _ = tx.send(b);
        });
        rx
    };
    let so = read(Box::new(child.stdout.take().expect("stdout is piped")));
    let se = read(Box::new(child.stderr.take().expect("stderr is piped")));
    let start = Instant::now();
    let mut watch = sysinfo::System::new().ok();
    let (mut starved, mut low_memory, mut tick) = (0u32, None, 0u32);
    let code = loop {
        match child.try_wait() {
            Ok(Some(st)) => break st.code().or(Some(-1)),
            Ok(None) => {}
            Err(e) => {
                end_tree(pid);
                let _ = child.kill();
                let _ = child.wait();
                forget(pid);
                return Err(e.to_string());
            }
        }
        if start.elapsed() > Duration::from_secs(seconds) || halt.is_some_and(|h| h.load(Ordering::SeqCst)) {
            end_tree(pid);
            let _ = child.kill();
            let _ = child.wait();
            break None;
        }
        tick += 1;
        if let Some(w) = watch.as_mut().filter(|_| tick % 5 == 0) {
            // once a second: the memory left free, and the job stopped when it stays too low
            w.refresh_memory();
            let (free, all) = (w.available_memory() / (1024 * 1024), w.total_memory() / (1024 * 1024));
            starved = if all > 0 && free < floor_mb(all) {
                starved + 1
            } else {
                0
            };
            if starved >= STARVED_SAMPLES {
                end_tree(pid);
                let _ = child.kill();
                let _ = child.wait();
                low_memory = Some(free);
                break None;
            }
        }
        std::thread::sleep(Duration::from_millis(200));
    };
    forget(pid);
    let wait = Duration::from_secs(DRAIN_SECONDS);
    let tail = |v: Vec<u8>| String::from_utf8_lossy(&v[v.len().saturating_sub(MAX_OUT)..]).into_owned();
    Ok(Ran {
        code,
        out: tail(so.recv_timeout(wait).unwrap_or_default()),
        err: tail(se.recv_timeout(wait).unwrap_or_default()),
        low_memory,
    })
}

/// Takes a program that has ended off the list of running ones.
fn forget(pid: u32) {
    if let Ok(mut r) = RUNNING.lock() {
        r.retain(|p| *p != pid);
    }
}

/// Writes a file whole or not at all: into a temporary file beside it, then renamed over it, so a crash or a full
/// drive mid-write never leaves half a file where the old one was.
pub fn write_whole(path: &Path, bytes: &[u8]) -> Result<(), String> {
    let name = path.file_name().and_then(|n| n.to_str()).unwrap_or("file");
    let tmp = path.with_file_name(format!(".{name}.{}.tmp", std::process::id()));
    std::fs::write(&tmp, bytes).map_err(|e| e.to_string())?;
    std::fs::rename(&tmp, path).map_err(|e| {
        let _ = std::fs::remove_file(&tmp);
        e.to_string()
    })
}

/// The last line a check printed that has words on it: what the person reads. Blender's own notes ("05:14:08 |
/// INFO: glTF import finished in 0.06s", with or without its time) are passed over, as they can come after the check's
/// verdict.
pub fn last_line(out: &str) -> String {
    out.lines()
        .rev()
        .map(str::trim)
        .find(|l| !l.is_empty() && !blender_note(l))
        .unwrap_or("")
        .chars()
        .take(300)
        .collect()
}

/// Whether a line is one of Blender's own notes: "INFO: ...", or a time and "| INFO: ...".
fn blender_note(l: &str) -> bool {
    let rest = l.split_once(" | ").map_or(l, |(time, rest)| {
        if time.bytes().all(|b| b.is_ascii_digit() || b == b':' || b == b'.') {
            rest
        } else {
            l
        }
    });
    rest.starts_with("INFO:")
}

/// What an exit code means for a check: pass, fault, n/a (does not apply) or error.
pub fn verdict(code: Option<i32>) -> &'static str {
    match code {
        Some(0) => "pass",
        Some(1) | Some(3) => "fault",
        Some(2) => "n/a",
        _ => "error",
    }
}

/// Fills a check's arguments: {model}, {out}, {sideturn}, {bar} (the fit level's floor) and the views. An argument
/// that starts with ? is left out when a view it names is missing. Returns None when a view the check needs is missing.
pub fn fill_args(
    check: &Value,
    model: &Path,
    out: &Path,
    art: &[(String, PathBuf)],
    side_turn: u32,
    bar: f64,
) -> Option<Vec<String>> {
    let view = |v: &str| art.iter().find(|(n, _)| n == v).map(|(_, p)| p.display().to_string());
    for need in check["needs"]
        .as_array()
        .into_iter()
        .flatten()
        .filter_map(Value::as_str)
    {
        view(need)?;
    }
    let mut args = Vec::new();
    'arg: for a in check["args"].as_array().into_iter().flatten().filter_map(Value::as_str) {
        let (optional, a) = match a.strip_prefix('?') {
            Some(rest) => (true, rest),
            None => (false, a),
        };
        let mut s = a
            .replace("{model}", &model.display().to_string())
            .replace("{out}", &out.display().to_string())
            .replace("{sideturn}", &side_turn.to_string())
            .replace("{bar}", &format!("{bar:.2}"));
        for v in VIEWS {
            let key = format!("{{{v}}}");
            if s.contains(&key) {
                match view(v) {
                    Some(p) => s = s.replace(&key, &p),
                    None if optional => continue 'arg,
                    None => return None,
                }
            }
        }
        args.push(s);
    }
    Some(args)
}

/// Errs unless the bytes are a PNG picture of a sensible size.
pub fn check_png(b: &[u8]) -> Result<(), String> {
    if b.len() < 24 || &b[0..8] != b"\x89PNG\r\n\x1a\n" || &b[12..16] != b"IHDR" {
        return Err("an art view is a .png picture".into());
    }
    if b.len() > MAX_ART {
        return Err("an art view may be at most 30 MB".into());
    }
    let w = u32::from_be_bytes([b[16], b[17], b[18], b[19]]);
    let h = u32::from_be_bytes([b[20], b[21], b[22], b[23]]);
    if !(64..=8192).contains(&w) || !(64..=8192).contains(&h) {
        return Err("an art view is 64 to 8192 pixels on each side".into());
    }
    Ok(())
}

/// The name of the model tools' own folder inside a folder the user picks, so Set up never touches their other files.
pub const OWN_FOLDER: &str = "Amazing3D model tools";

/// A folder the user picked for tools, given as a full path. It is made when it does not exist yet.
pub fn picked_folder(folder: &str) -> Result<PathBuf, String> {
    let p = PathBuf::from(folder.trim());
    if !p.is_absolute() {
        return Err("give the folder for the tools as a full path, such as D:\\Tools".into());
    }
    std::fs::create_dir_all(&p).map_err(|e| format!("{} cannot be used for the tools: {e}", p.display()))?;
    Ok(p)
}

/// A folder as the system names it: the real path when it exists (letter case, links and .. resolved), else as given,
/// with Windows' letter case set aside, since Windows treats D:\Tools and d:\tools as one folder.
fn folder_key(p: &Path) -> String {
    // a folder that does not exist yet is named from its nearest one that does, so both read the same way (Windows
    // gives a canonical path its long names, so C:\Users\RUNNER~1\new and C:\Users\RUNNER~1 would not match)
    let mut real = None;
    for base in p.ancestors() {
        if let Ok(b) = std::fs::canonicalize(base) {
            real = Some(p.strip_prefix(base).map(|rest| b.join(rest)).unwrap_or(b));
            break;
        }
    }
    let real = real.unwrap_or_else(|| p.to_path_buf());
    let k = real.display().to_string();
    let k = k
        .strip_prefix(r"\\?\")
        .unwrap_or(&k)
        .trim_end_matches(['\\', '/'])
        .to_string();
    if cfg!(windows) {
        k.to_lowercase()
    } else {
        k
    }
}

/// Whether two paths name the same folder, however each is typed.
pub fn same_folder(a: &Path, b: &Path) -> bool {
    folder_key(a) == folder_key(b)
}

/// Whether a path is inside another folder (or is it), however each is typed.
pub fn inside(a: &Path, of: &Path) -> bool {
    let (a, of) = (folder_key(a), folder_key(of));
    a == of || a.strip_prefix(&of).is_some_and(|rest| rest.starts_with(['\\', '/']))
}

/// The folder the model tools go in when the user picks one: our own folder inside it.
pub fn chosen_dir(folder: &str) -> Result<PathBuf, String> {
    Ok(picked_folder(folder)?.join(OWN_FOLDER))
}

/// The model tools: where they live and what the app carries for them.
#[derive(Clone)]
pub struct Tools {
    /// <data>/model-tools, or our own folder inside one the user picked: the environment, its state file and temp.
    pub dir: PathBuf,
    /// The app's model-tools folder (checks.json and the locks).
    pub kit: PathBuf,
    /// The rules folder in use, whose checks/ the checks run from.
    pub rules: PathBuf,
}

impl Tools {
    /// The list of checks the app carries.
    pub fn manifest(&self) -> Value {
        serde_json::from_slice(&std::fs::read(self.kit.join("checks.json")).unwrap_or_default()).unwrap_or(Value::Null)
    }
    /// Reads the setup state file, or an empty object when there is none.
    fn state(&self) -> Value {
        serde_json::from_slice(&std::fs::read(self.dir.join("state.json")).unwrap_or_default()).unwrap_or(json!({}))
    }
    /// Writes the setup state file into the model tools' folder.
    fn save_state(&self, v: &Value) -> Result<(), String> {
        std::fs::create_dir_all(&self.dir).map_err(|e| e.to_string())?;
        write_whole(
            &self.dir.join("state.json"),
            &serde_json::to_vec_pretty(v).map_err(|e| e.to_string())?,
        )
    }
    /// The model tools' own temporary folder, emptied after every setup, check and job.
    fn tmp(&self) -> PathBuf {
        self.dir.join("tmp")
    }

    /// Removes what no finished step needs: the temporary folder, a half-made environment a crash left behind and the
    /// copy of the model each job was given. A job's results stay until the next run of that job replaces them.
    /// Called when the app starts, while nothing runs.
    pub fn tidy(&self) {
        let _ = std::fs::remove_dir_all(self.tmp());
        let _ = std::fs::remove_dir_all(self.dir.join("venv-new"));
        for job in [&RIG, &PAINT] {
            let _ = std::fs::remove_file(self.dir.join(job.folder).join("model.glb"));
        }
    }
    /// The environment's Python when set up, else None.
    pub fn python(&self) -> Option<PathBuf> {
        let p = venv_python(&self.dir.join("venv"));
        (self.state()["ready"] == true && p.is_file()).then_some(p)
    }

    /// What the bar shows: set up or not, the versions, and what is needed.
    pub fn status(&self) -> Value {
        let m = self.manifest();
        let s = self.state();
        json!({
            "ready": self.python().is_some(),
            "folder": self.dir.display().to_string(),
            "supported": lock_name().is_some(),
            "python": m["python"], "bpy": m["bpy"],
            "setUpAt": s["at"], "from": s["from"],
            "checks": m["checks"].as_array().into_iter().flatten()
                .map(|c| json!({ "id": c["id"], "name": c["name"], "what": c["what"], "needs": c["needs"] }))
                .collect::<Vec<_>>(),
        })
    }

    /// Finds a Python 3.13 to make the environment from: the named one, else the py launcher's, else one on the PATH.
    fn base_python(&self, named: Option<&str>) -> Result<PathBuf, String> {
        let want = self.manifest()["python"].as_str().unwrap_or("3.13").to_string();
        let probe = |p: &Path, pre: &[&str]| -> Option<PathBuf> {
            let mut args: Vec<String> = pre.iter().map(|s| s.to_string()).collect();
            args.push("-c".into());
            args.push("import sys;print(sys.executable);print('%d.%d'%sys.version_info[:2])".into());
            let r = run_for(p, &args, &std::env::temp_dir(), None, 30).ok()?;
            let mut l = r.out.lines().map(str::trim);
            let exe = l.next()?.to_string();
            (r.code == Some(0) && l.next()? == want).then(|| PathBuf::from(exe))
        };
        if let Some(n) = named.map(str::trim).filter(|n| !n.is_empty()) {
            let p = PathBuf::from(n);
            let file = p.file_name().and_then(|f| f.to_str()).unwrap_or("").to_lowercase();
            if !p.is_absolute() || !p.is_file() || !file.starts_with("python") {
                return Err("name the full path of a python program, such as C:\\Python313\\python.exe".into());
            }
            return probe(&p, &[]).ok_or_else(|| format!("that Python is not version {want}"));
        }
        if cfg!(windows) {
            if let Some(p) = probe(Path::new("py"), &[&format!("-{want}")]) {
                return Ok(p);
            }
        }
        for n in [format!("python{want}"), "python3".into(), "python".into()] {
            if let Some(p) = probe(Path::new(&n), &[]) {
                return Ok(p);
            }
        }
        Err(format!(
            "no Python {want} was found: install Python {want} from python.org, or name its python program here"
        ))
    }

    /// Makes the environment and installs the locked packages. Long: run it off the main thread. The new environment is
    /// built beside the old one and takes its place only once it starts, so a setup that fails (no internet, a full
    /// drive) leaves the tools that worked before in use.
    pub fn setup(&self, named: Option<&str>) -> Result<Value, String> {
        let lock = lock_name().ok_or("model tools are not offered on this system yet")?;
        let lock = self.kit.join(lock);
        if !lock.is_file() {
            return Err("the app's lock file for this system is missing".into());
        }
        let base = self.base_python(named)?;
        let venv = self.dir.join("venv");
        let fresh = self.dir.join("venv-new");
        let _ = std::fs::remove_dir_all(&fresh);
        let _ = std::fs::remove_dir_all(self.tmp());
        std::fs::create_dir_all(&self.dir).map_err(|e| format!("{} cannot be used: {e}", self.dir.display()))?;
        let step = |prog: &Path, args: Vec<String>, what: &str| -> Result<(), String> {
            let r = run_for(prog, &args, &self.dir, Some(&self.tmp()), SETUP_SECONDS)?;
            if r.code != Some(0) {
                let _ = std::fs::remove_dir_all(&fresh);
                return Err(format!("{what} failed: {}", r.why(SETUP_SECONDS)));
            }
            Ok(())
        };
        step(
            &base,
            vec!["-m".into(), "venv".into(), fresh.display().to_string()],
            "making the environment",
        )?;
        let py = venv_python(&fresh);
        step(
            &py,
            [
                "-m",
                "pip",
                "install",
                "--disable-pip-version-check",
                "--no-input",
                "--no-cache-dir",
                "--require-hashes",
                "--no-deps",
                "--only-binary",
                ":all:",
                "-r",
            ]
            .iter()
            .map(|s| s.to_string())
            .chain([lock.display().to_string()])
            .collect(),
            "installing the model tools",
        )?;
        let r = run_for(
            &py,
            &[
                "-c".into(),
                "import bpy, numpy, scipy, PIL, trimesh, skimage; print(bpy.app.version_string)".into(),
            ],
            &self.dir,
            Some(&self.tmp()),
            300,
        )?;
        if r.code != Some(0) {
            let _ = std::fs::remove_dir_all(&fresh);
            let hint = if cfg!(windows) && r.err.contains("DLL") {
                " (Windows may have blocked Blender's files: see Help, Model checks)"
            } else {
                ""
            };
            return Err(format!("the model tools do not start: {}{hint}", r.why(300)));
        }
        // the new environment works: it takes the old one's place
        self.save_state(&json!({ "ready": false }))?;
        let _ = std::fs::remove_dir_all(&venv);
        std::fs::rename(&fresh, &venv).map_err(|e| format!("the new model tools could not be put in place: {e}"))?;
        let _ = std::fs::remove_dir_all(self.tmp());
        self.save_state(&json!({
            "ready": true, "at": crate::updates::iso(crate::updates::now_ms()),
            "from": base.display().to_string(), "bpy": last_line(&r.out),
        }))?;
        Ok(self.status())
    }

    /// Runs one of the scripts that make something from a model (checked .glb bytes), in a fresh folder of its own. It
    /// is given the rules pack, the model, what else it reads and the folder to write in. Returns whether every file it
    /// should leave is there, and what to tell the person.
    fn make(&self, job: &Job, model: &[u8], more: &[PathBuf]) -> Result<(bool, String), String> {
        let py = self
            .python()
            .ok_or("set up the model tools first (Models, Checks, Set up)")?;
        let dir = self.dir.join(job.folder);
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).map_err(|e| e.to_string())?;
        let input = dir.join("model.glb");
        std::fs::write(&input, model).map_err(|e| e.to_string())?;
        let args: Vec<String> = [self.kit.join(job.script), self.rules.join("kit"), input.clone()]
            .iter()
            .chain(more)
            .chain([&dir.join("out")])
            .map(|p| p.display().to_string())
            .collect();
        let ran = run_guarded(&py, &args, &dir, Some(&self.tmp()), job.seconds, NEED_BLENDER_MB);
        // a job leaves only its results: its temporary files and its copy of the model go, whether it worked or not
        let _ = std::fs::remove_dir_all(self.tmp());
        let _ = std::fs::remove_file(&input);
        let ran = ran?;
        let made = ran.code == Some(0) && job.files.iter().all(|f| dir.join("out").join(f).is_file());
        // the scripts say in plain words why it cannot be done (exit 3); anything else is a fault of the tools
        let said = match ran.code {
            Some(0) | Some(3) => last_line(&ran.out),
            _ => format!("The model tools stopped: {}", ran.why(job.seconds)),
        };
        Ok((made, said))
    }

    /// One file a job left the last time it ran, by its fixed name.
    fn made_file(&self, job: &Job, name: &str) -> Result<Vec<u8>, String> {
        if !job.files.contains(&name) {
            return Err(format!("unknown {} file", job.folder));
        }
        std::fs::read(self.dir.join(job.folder).join("out").join(name))
            .map_err(|_| format!("{} a model first", job.folder))
    }

    /// Rig it: gives one unrigged model a skeleton with the rules pack's own rig tools, through autorig.py. Returns
    /// whether it worked and what to tell the person; rig_file hands over the results.
    pub fn rig(&self, model: &[u8]) -> Result<Value, String> {
        let (rigged, said) = self.make(&RIG, model, &[])?;
        Ok(json!({ "rigged": rigged, "said": said }))
    }

    /// One file of the last rig, by its fixed name.
    pub fn rig_file(&self, name: &str) -> Result<Vec<u8>, String> {
        self.made_file(&RIG, name)
    }

    /// The folder that keeps the art for Paint it.
    fn paint_art(&self) -> PathBuf {
        self.dir.join("paint-art")
    }

    /// Keeps one art view for the next painting.
    pub fn put_paint_art(&self, view: &str, png: &[u8]) -> Result<(), String> {
        if !VIEWS.contains(&view) {
            return Err("a view is front, side or back".into());
        }
        check_png(png)?;
        std::fs::create_dir_all(self.paint_art()).map_err(|e| e.to_string())?;
        std::fs::write(self.paint_art().join(format!("{view}.png")), png).map_err(|e| e.to_string())
    }

    /// Paint it: lays the three art views kept here on one model that has no skeleton yet, through autopaint.py.
    /// Returns whether it worked and what to tell the person; paint_file hands over the results.
    pub fn paint(&self, model: &[u8]) -> Result<Value, String> {
        let art = self.paint_art();
        if let Some(v) = VIEWS.iter().find(|v| !art.join(format!("{v}.png")).is_file()) {
            return Err(format!("give the {v} view first"));
        }
        let ran = self.make(&PAINT, model, std::slice::from_ref(&art));
        // the next painting is given its own art, never what an earlier one left
        let _ = std::fs::remove_dir_all(&art);
        let (painted, said) = ran?;
        // which side of the figure the side art shows: the painter worked it out, and the checks need to know
        let report = std::fs::read(self.dir.join(PAINT.folder).join("out/shapepaint.json")).unwrap_or_default();
        let report: Value = serde_json::from_slice(&report).unwrap_or(Value::Null);
        Ok(json!({ "painted": painted, "said": said, "sideRight": report["side"] == "right" }))
    }

    /// One file of the last painting, by its fixed name.
    pub fn paint_file(&self, name: &str) -> Result<Vec<u8>, String> {
        self.made_file(&PAINT, name)
    }

    /// Runs every check on one model and writes its results to the model's checks.json.
    pub fn run(&self, model_dir: &Path, entry: &str) -> Result<Value, String> {
        let py = self
            .python()
            .ok_or("set up the model tools first (Models, Checks, Set up)")?;
        let model = model_dir.join(entry);
        if !model.is_file() {
            return Err("the model's Original file is missing".into());
        }
        // one answer before any check starts, rather than every check saying the computer has too little memory
        room_for(NEED_BLENDER_MB)?;
        let art: Vec<(String, PathBuf)> = VIEWS
            .iter()
            .map(|v| (v.to_string(), model_dir.join("art").join(format!("{v}.png"))))
            .filter(|(_, p)| p.is_file())
            .collect();
        let side_turn = if art_settings(model_dir)["sideRight"] == true {
            270
        } else {
            90
        };
        let level = level_of(model_dir);
        let floor = level_bar(&level).unwrap_or(0.90);
        let shots = model_dir.join("checks");
        let _ = std::fs::remove_dir_all(&shots);
        let mut rows = Vec::new();
        for c in self.manifest()["checks"].as_array().into_iter().flatten() {
            let id = c["id"].as_str().unwrap_or("check");
            let script = self.rules.join(c["script"].as_str().unwrap_or(""));
            let out = shots.join(format!("run-{id}"));
            let mut row = json!({ "id": id, "name": c["name"], "what": c["what"] });
            let bar = check_bar(c, floor);
            match fill_args(c, &model, &out, &art, side_turn, bar) {
                None => {
                    row["result"] = json!("n/a");
                    row["said"] = json!(format!(
                        "needs the {} art view",
                        c["needs"]
                            .as_array()
                            .into_iter()
                            .flatten()
                            .filter_map(Value::as_str)
                            .filter(|v| !art.iter().any(|(n, _)| n == v))
                            .collect::<Vec<_>>()
                            .join(", ")
                    ));
                }
                Some(_) if !script.is_file() => {
                    row["result"] = json!("error");
                    row["said"] = json!("this rules pack has no such check: update the rules");
                }
                Some(args) => {
                    std::fs::create_dir_all(&out).map_err(|e| e.to_string())?;
                    let mut all = vec![script.display().to_string()];
                    all.extend(args);
                    let secs = c["seconds"].as_u64().unwrap_or(600);
                    match run_guarded(&py, &all, model_dir, Some(&self.tmp()), secs, NEED_BLENDER_MB) {
                        Ok(r) => {
                            row["result"] = json!(r.verdict());
                            row["said"] = json!(if r.low_memory.is_some() {
                                format!("Stopped: {}", r.why(secs))
                            } else if r.code.is_none() {
                                format!("stopped after {secs} seconds")
                            } else {
                                r.said()
                            });
                        }
                        Err(e) => {
                            row["result"] = json!("error");
                            row["said"] = json!(e);
                        }
                    }
                    // the pictures move up beside the results as <check>-<name>.png: the page reads a model's
                    // files at most two folders deep
                    let mut pics: Vec<String> = Vec::new();
                    for e in std::fs::read_dir(&out).into_iter().flatten().flatten() {
                        let n = e.file_name().to_string_lossy().into_owned();
                        let ok = n.ends_with(".png") && n.len() <= 60 && !n.starts_with('.');
                        let to = format!("{id}-{n}");
                        if ok && std::fs::rename(e.path(), shots.join(&to)).is_ok() {
                            pics.push(to);
                        }
                    }
                    pics.sort();
                    let _ = std::fs::remove_dir_all(&out);
                    if !pics.is_empty() {
                        row["pictures"] = json!(pics);
                    }
                }
            }
            rows.push(row);
        }
        // the checks leave only their results and pictures: Blender's temporary files go
        let _ = std::fs::remove_dir_all(self.tmp());
        let res = json!({
            "at": crate::updates::iso(crate::updates::now_ms()),
            "files": fingerprint(model_dir),
            "checkedLevel": level,
            "floor": floor,
            "checks": rows,
        });
        write_whole(
            &model_dir.join("checks.json"),
            &serde_json::to_vec_pretty(&res).map_err(|e| e.to_string())?,
        )?;
        Ok(res)
    }
}

/// A model's art settings (art/art.json): sideRight when its side view shows the character's right side.
pub fn art_settings(model_dir: &Path) -> Value {
    serde_json::from_slice(&std::fs::read(model_dir.join("art").join("art.json")).unwrap_or_default())
        .unwrap_or(json!({}))
}

/// The SHA-256 of each model file and art view in a model's folder, to tell when results are stale.
pub fn fingerprint(model_dir: &Path) -> Value {
    let mut m = serde_json::Map::new();
    let mut add = |rel: String, p: PathBuf| {
        if let Ok(b) = std::fs::read(&p) {
            m.insert(rel, json!(crate::updates::sha256(&b)));
        }
    };
    for e in std::fs::read_dir(model_dir).into_iter().flatten().flatten() {
        let n = e.file_name().to_string_lossy().into_owned();
        if n.ends_with(".glb") {
            add(n, e.path());
        }
    }
    for v in VIEWS {
        add(format!("art/{v}.png"), model_dir.join("art").join(format!("{v}.png")));
    }
    add("art/art.json".into(), model_dir.join("art").join("art.json"));
    Value::Object(m)
}

/// The shortest and longest reason the owner may give for accepting a fault.
const REASON_CHARS: (usize, usize) = (8, 500);

/// Reads the faults the owner accepted, each with its reason, its time and the files it was accepted on.
fn accepted(model_dir: &Path) -> Value {
    serde_json::from_slice(&std::fs::read(model_dir.join("accepted.json")).unwrap_or_default()).unwrap_or(json!({}))
}

/// Accepts one fault of a model with the owner's written reason, or takes an acceptance back (reason None). Only a
/// fault in results on the files as they are now can be accepted; a check that could not run never can.
pub fn accept(model_dir: &Path, check: &str, reason: Option<&str>, at: &str) -> Result<(), String> {
    let mut all = accepted(model_dir);
    if !all.is_object() {
        all = json!({});
    }
    match reason {
        None => {
            all.as_object_mut().expect("an object").remove(check);
        }
        Some(why) => {
            let why = why.trim();
            let n = why.chars().count();
            if n < REASON_CHARS.0 || n > REASON_CHARS.1 || why.chars().any(char::is_control) {
                return Err(format!(
                    "write why this fault is accepted, in {} to {} characters on one line",
                    REASON_CHARS.0, REASON_CHARS.1
                ));
            }
            let r = review(model_dir);
            if r["current"] != true {
                return Err("run the checks on the model's files as they are now first".into());
            }
            let row = r["checks"].as_array().into_iter().flatten().find(|c| c["id"] == check);
            if row.map(|c| c["result"] != "fault").unwrap_or(true) {
                return Err("only a check that found a fault can be accepted".into());
            }
            all[check] = json!({ "reason": why, "at": at, "files": fingerprint(model_dir) });
        }
    }
    std::fs::write(
        model_dir.join("accepted.json"),
        serde_json::to_vec_pretty(&all).map_err(|e| e.to_string())?,
    )
    .map_err(|e| e.to_string())
}

/// Reads a model's results and says whether it may be marked done: every check passed, does not apply, or found a
/// fault the owner accepted in writing, on its files as they are now. Returns the results with "current" and "clear"
/// added, and each accepted fault's reason on its row.
pub fn review(model_dir: &Path) -> Value {
    let mut r: Value =
        serde_json::from_slice(&std::fs::read(model_dir.join("checks.json")).unwrap_or_default()).unwrap_or(json!({}));
    let now = fingerprint(model_dir);
    let current = r.is_object() && r["files"] == now;
    let ok = accepted(model_dir);
    let mut rows = r["checks"].as_array().cloned().unwrap_or_default();
    for c in rows.iter_mut() {
        let a = &ok[c["id"].as_str().unwrap_or("")];
        // an acceptance holds only for the files it was given on: a changed model or art needs it again
        if c["result"] == "fault" && a.is_object() && a["files"] == now {
            c["accepted"] = json!({ "reason": a["reason"], "at": a["at"] });
        }
    }
    let clear = current
        && !rows.is_empty()
        && rows
            .iter()
            .all(|c| c["result"] == "pass" || c["result"] == "n/a" || c["accepted"].is_object());
    if r.is_object() {
        r["checks"] = json!(rows);
    }
    let ran_any = rows.iter().any(|c| c["result"] == "pass");
    if let Some(o) = r.as_object_mut() {
        o.insert("current".into(), json!(current));
        o.insert("clear".into(), json!(clear && ran_any));
    } else {
        r = json!({ "current": false, "clear": false });
    }
    r
}

#[cfg(test)]
mod tests {
    use super::*;

    fn check(args: &[&str], needs: &[&str]) -> Value {
        json!({ "args": args, "needs": needs })
    }

    #[test]
    fn tidy_leaves_only_what_a_finished_step_needs() {
        let d = std::env::temp_dir().join(format!("a3d-tidy-tools-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&d);
        for f in [
            "tmp/blender/a.png",
            "venv-new/x",
            "rig/model.glb",
            "rig/out/rigged.glb",
            "venv/keep",
            "state.json",
        ] {
            let f = d.join(f);
            std::fs::create_dir_all(f.parent().unwrap()).unwrap();
            std::fs::write(f, b"x").unwrap();
        }
        let t = Tools {
            dir: d.clone(),
            kit: d.clone(),
            rules: d.clone(),
        };
        t.tidy();
        for gone in ["tmp", "venv-new", "rig/model.glb"] {
            assert!(!d.join(gone).exists(), "{gone} is still there");
        }
        for kept in ["rig/out/rigged.glb", "venv/keep", "state.json"] {
            assert!(d.join(kept).is_file(), "{kept} went");
        }
        let _ = std::fs::remove_dir_all(&d);
    }

    #[test]
    fn arguments_come_from_the_models_own_files() {
        let art = vec![("front".to_string(), PathBuf::from("/m/art/front.png"))];
        let c = check(&["--", "{model}", "{out}", "front={front}", "?side={side}"], &["front"]);
        let a = fill_args(&c, Path::new("/m/m.glb"), Path::new("/m/checks/x"), &art, 90, 0.9).unwrap();
        assert_eq!(a, vec!["--", "/m/m.glb", "/m/checks/x", "front=/m/art/front.png"]);
        let need_side = check(&["{model}", "side={side}"], &["side"]);
        assert!(fill_args(&need_side, Path::new("/m/m.glb"), Path::new("/o"), &art, 90, 0.9).is_none());
        let forced = check(&["side={side}"], &[]);
        assert!(fill_args(&forced, Path::new("/m/m.glb"), Path::new("/o"), &art, 90, 0.9).is_none());
        let barred = check(&["--bar", "{bar}"], &[]);
        assert_eq!(
            fill_args(&barred, Path::new("/m/m.glb"), Path::new("/o"), &art, 90, 0.8).unwrap()[1],
            "0.80"
        );
    }

    #[test]
    fn the_same_folder_is_found_however_it_is_typed() {
        let d = std::env::temp_dir().join(format!("a3d-same-{}", std::process::id()));
        std::fs::create_dir_all(d.join("Tools").join(OWN_FOLDER)).unwrap();
        let mine = d.join("Tools").join(OWN_FOLDER);
        assert!(same_folder(&mine, &d.join("Tools").join(".").join(OWN_FOLDER)));
        assert!(same_folder(&mine, &PathBuf::from(format!("{}/", mine.display()))));
        if cfg!(windows) {
            let other_case = PathBuf::from(mine.display().to_string().to_uppercase());
            assert!(same_folder(&mine, &other_case));
        }
        assert!(!same_folder(&mine, &d.join("Tools")));
        assert!(
            inside(&mine.join("venv"), &mine),
            "a folder not made yet is still inside"
        );
        assert!(inside(&mine.join("a").join("b"), &d.join("Tools")));
        assert!(inside(&mine, &mine));
        assert!(!inside(&d.join("Tools2"), &d.join("Tools")));
        let _ = std::fs::remove_dir_all(&d);
    }

    #[cfg(unix)]
    #[test]
    fn a_folder_not_made_yet_is_named_like_its_parent_through_a_link() {
        // a link stands in for a Windows short name: the same folder reached by two spellings
        let d = std::env::temp_dir().join(format!("a3d-link-{}", std::process::id()));
        std::fs::create_dir_all(d.join("real").join("Tools")).unwrap();
        std::os::unix::fs::symlink(d.join("real"), d.join("short")).unwrap();
        assert!(inside(
            &d.join("short").join("Tools").join("venv"),
            &d.join("real").join("Tools")
        ));
        assert!(same_folder(&d.join("short").join("new"), &d.join("real").join("new")));
        let _ = std::fs::remove_dir_all(&d);
    }

    #[test]
    fn a_file_is_written_whole_or_not_at_all() {
        let d = std::env::temp_dir().join(format!("a3d-whole-{}", std::process::id()));
        std::fs::create_dir_all(&d).unwrap();
        write_whole(&d.join("state.json"), b"one").unwrap();
        write_whole(&d.join("state.json"), b"two").unwrap();
        assert_eq!(std::fs::read(d.join("state.json")).unwrap(), b"two");
        assert_eq!(
            std::fs::read_dir(&d).unwrap().count(),
            1,
            "no temporary file is left behind"
        );
        assert!(write_whole(&d.join("missing").join("x.json"), b"x").is_err());
        let _ = std::fs::remove_dir_all(&d);
    }

    #[test]
    fn a_failure_says_its_error_and_a_timeout_says_so() {
        let pip = Ran {
            code: Some(1),
            out: "Collecting bpy\nDownloading bpy-5.3.1.whl\n".into(),
            err: "ERROR: Could not find a version that satisfies the requirement bpy\n".into(),
            ..Default::default()
        };
        assert_eq!(
            pip.why(60),
            "ERROR: Could not find a version that satisfies the requirement bpy"
        );
        let slow = Ran {
            code: None,
            out: "still going".into(),
            err: String::new(),
            ..Default::default()
        };
        assert_eq!(slow.why(17 * 60), "it took longer than 17 minutes and was stopped");
        let quiet = Ran {
            code: Some(1),
            out: "the last words\n".into(),
            err: String::new(),
            ..Default::default()
        };
        assert_eq!(quiet.why(60), "the last words");
        let starved = Ran {
            low_memory: Some(700),
            ..Default::default()
        };
        assert!(starved
            .why(60)
            .starts_with("the computer was nearly out of memory (0.7 GB free)"));
    }

    /// The tests that start programs run one at a time, so each sees only its own on the running list.
    static ONE_AT_A_TIME: Mutex<()> = Mutex::new(());

    #[cfg(unix)]
    #[test]
    fn a_job_is_stopped_when_the_computer_runs_low_on_memory() {
        let _one = ONE_AT_A_TIME.lock();
        let d = std::env::temp_dir().join(format!("a3d-starve-{}", std::process::id()));
        std::fs::create_dir_all(&d).unwrap();
        TEST_FLOOR.with(|f| f.set(Some(u64::MAX / 4)));
        let start = Instant::now();
        let r = run_for(Path::new("sh"), &["-c".into(), "sleep 30".into()], &d, None, 60).unwrap();
        TEST_FLOOR.with(|f| f.set(None));
        assert!(r.low_memory.is_some(), "the job was stopped for memory");
        assert!(
            r.code.is_none() && start.elapsed() < Duration::from_secs(10),
            "it was stopped within seconds"
        );
        let _ = std::fs::remove_dir_all(&d);
    }

    #[test]
    fn a_job_starts_only_with_room_and_keeps_a_floor_of_memory_free() {
        assert!(room_for(0).is_ok(), "a light job never waits on memory");
        let e = room_for(u64::MAX / 2).expect_err("no computer has this much memory free");
        assert!(e.contains("close other programs"), "{e}");
        let (free, all) = memory_mb().expect("this computer's memory can be read");
        assert!(free <= all && all > 0);
        assert_eq!(floor_mb(8 * 1024), FLOOR_MB, "a small computer keeps 1 GB free");
        assert_eq!(floor_mb(64 * 1024), 64 * 1024 / 20, "a big one keeps 5% free");
    }

    #[cfg(unix)]
    #[test]
    fn a_program_out_of_time_is_ended_with_what_it_started_and_its_temp_folder_is_made() {
        let _one = ONE_AT_A_TIME.lock();
        let d = std::env::temp_dir().join(format!("a3d-run-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&d);
        std::fs::create_dir_all(&d).unwrap();
        let tmp = d.join("tmp");
        // a program that starts another that would keep the output open for a minute, and writes where TMPDIR is
        let script = "echo $TMPDIR > where; sleep 60 & sleep 60";
        let start = Instant::now();
        let r = run_for(Path::new("sh"), &["-c".into(), script.into()], &d, Some(&tmp), 1).unwrap();
        assert_eq!(r.code, None);
        assert!(
            start.elapsed() < Duration::from_secs(20),
            "the output was not waited for after it ended"
        );
        assert!(tmp.is_dir(), "the temp folder is made before the program starts");
        assert_eq!(
            std::fs::read_to_string(d.join("where")).unwrap().trim(),
            tmp.display().to_string()
        );
        assert!(
            RUNNING.lock().unwrap().is_empty(),
            "an ended program is no longer listed as running"
        );
        let _ = std::fs::remove_dir_all(&d);
    }

    #[test]
    fn exit_codes_read_as_the_kit_writes_them() {
        assert_eq!(verdict(Some(0)), "pass");
        assert_eq!(verdict(Some(1)), "fault");
        assert_eq!(verdict(Some(3)), "fault");
        assert_eq!(verdict(Some(2)), "n/a");
        assert_eq!(verdict(Some(-1)), "error");
        assert_eq!(verdict(None), "error");
        assert_eq!(
            last_line("a\nlayover: FAIL: front 0.92\n\n"),
            "layover: FAIL: front 0.92"
        );
        let crash = Ran {
            code: Some(1),
            out: String::new(),
            err: "Traceback (most recent call last):\n  x\nKeyError: 'a'".into(),
            ..Default::default()
        };
        assert_eq!((crash.verdict(), crash.said().as_str()), ("error", "KeyError: 'a'"));
        let fault = Ran {
            code: Some(3),
            out: "limbcheck: FAIL: 10 of 18\n".into(),
            err: "a warning\n".into(),
            ..Default::default()
        };
        assert_eq!(
            (fault.verdict(), fault.said().as_str()),
            ("fault", "limbcheck: FAIL: 10 of 18")
        );
        let crash = Ran {
            code: Some(1),
            out: String::new(),
            err: "Traceback (most recent call last):\n  x\nKeyError: 'a'".into(),
            ..Default::default()
        };
        assert_eq!(crash.verdict(), "error");
        assert_eq!(crash.said(), "KeyError: 'a'");
        assert_eq!(
            last_line("limbs: the left arm is 12% short\nINFO: glTF import finished in 0.06s\n"),
            "limbs: the left arm is 12% short",
            "Blender's notes never hide the verdict"
        );
        assert_eq!(
            last_line("limbs: fine\n05:14:08 | INFO: glTF import finished in 0.06s\n"),
            "limbs: fine",
            "a timed Blender note is passed over too"
        );
        assert_eq!(
            last_line("a | INFO: kept"),
            "a | INFO: kept",
            "only a time before the bar makes it a note"
        );
        let fault = Ran {
            code: Some(3),
            out: "limbcheck: FAIL: 10 of 18\n".into(),
            err: "a warning\n".into(),
            ..Default::default()
        };
        assert_eq!(
            (fault.verdict(), fault.said().as_str()),
            ("fault", "limbcheck: FAIL: 10 of 18")
        );
    }

    #[test]
    fn an_accepted_fault_needs_a_reason_and_the_same_files() {
        let d = std::env::temp_dir().join(format!("a3d-accept-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&d);
        std::fs::create_dir_all(&d).unwrap();
        std::fs::write(d.join("m.glb"), b"glb").unwrap();
        let rows = json!([
            { "id": "loose", "result": "pass" },
            { "id": "art", "result": "fault" },
            { "id": "limbs", "result": "error" }
        ]);
        let r = json!({ "files": fingerprint(&d), "checks": rows });
        std::fs::write(d.join("checks.json"), serde_json::to_vec(&r).unwrap()).unwrap();
        assert!(accept(&d, "art", Some("short"), "t").is_err());
        assert!(accept(&d, "limbs", Some("it is fine as it is"), "t").is_err());
        assert!(accept(&d, "loose", Some("it is fine as it is"), "t").is_err());
        accept(&d, "art", Some("approved by the owner with this outline"), "t").unwrap();
        assert_eq!(
            review(&d)["checks"][1]["accepted"]["reason"],
            "approved by the owner with this outline"
        );
        assert_eq!(
            review(&d)["clear"],
            false,
            "a check that could not run still blocks done"
        );
        let r = json!({ "files": fingerprint(&d), "checks": [rows[0], rows[1]] });
        std::fs::write(d.join("checks.json"), serde_json::to_vec(&r).unwrap()).unwrap();
        assert_eq!(review(&d)["clear"], true);
        std::fs::write(d.join("m.glb"), b"changed").unwrap();
        let r = json!({ "files": fingerprint(&d), "checks": [rows[0], rows[1]] });
        std::fs::write(d.join("checks.json"), serde_json::to_vec(&r).unwrap()).unwrap();
        assert_eq!(
            review(&d)["clear"],
            false,
            "a changed model needs the fault accepted again"
        );
        accept(&d, "art", None, "t").unwrap();
        let _ = std::fs::remove_dir_all(&d);
    }

    #[test]
    fn a_picked_folder_is_made_and_gets_our_own_folder() {
        let d = std::env::temp_dir().join(format!("a3d-pick-{}", std::process::id()));
        std::fs::create_dir_all(&d).unwrap();
        assert_eq!(chosen_dir(&d.display().to_string()).unwrap(), d.join(OWN_FOLDER));
        assert!(chosen_dir("relative/folder").is_err());
        let new = d.join("not-there").join("yet");
        assert_eq!(chosen_dir(&new.display().to_string()).unwrap(), new.join(OWN_FOLDER));
        assert!(new.is_dir());
        // a file where the folder should be is said, not replaced
        std::fs::write(d.join("file"), b"kept").unwrap();
        assert!(chosen_dir(&d.join("file").display().to_string()).is_err());
        assert_eq!(std::fs::read(d.join("file")).unwrap(), b"kept");
        let _ = std::fs::remove_dir_all(&d);
    }

    #[test]
    fn only_a_real_png_is_kept_as_art() {
        let mut png = b"\x89PNG\r\n\x1a\n\0\0\0\x0dIHDR".to_vec();
        png.extend(512u32.to_be_bytes());
        png.extend(768u32.to_be_bytes());
        assert!(check_png(&png).is_ok());
        assert!(check_png(b"GIF89a not a png at all......").is_err());
        let mut tiny = png.clone();
        tiny[16..20].copy_from_slice(&8u32.to_be_bytes());
        assert!(check_png(&tiny).is_err());
    }

    #[test]
    fn done_needs_current_results_with_no_fault() {
        let d = std::env::temp_dir().join(format!("a3d-review-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&d);
        std::fs::create_dir_all(d.join("art")).unwrap();
        std::fs::write(d.join("m.glb"), b"one").unwrap();
        let write = |rows: Value| {
            let r = json!({ "files": fingerprint(&d), "checks": rows });
            std::fs::write(d.join("checks.json"), serde_json::to_vec(&r).unwrap()).unwrap();
        };
        write(json!([{ "result": "pass" }, { "result": "n/a" }]));
        assert_eq!(review(&d)["clear"], true);
        write(json!([{ "result": "pass" }, { "result": "fault" }]));
        assert_eq!(review(&d)["clear"], false);
        write(json!([{ "result": "n/a" }]));
        assert_eq!(review(&d)["clear"], false, "nothing that applies was checked");
        write(json!([{ "result": "pass" }]));
        std::fs::write(d.join("m.glb"), b"changed").unwrap();
        let r = review(&d);
        assert_eq!(r["current"], false);
        assert_eq!(r["clear"], false);
        let _ = std::fs::remove_dir_all(&d);
    }

    #[test]
    fn only_the_rigs_own_files_are_handed_over() {
        let d = std::env::temp_dir().join(format!("a3d-rig-{}", std::process::id()));
        std::fs::create_dir_all(d.join("rig/out")).unwrap();
        std::fs::write(d.join("rig/out/rest.png"), b"picture").unwrap();
        std::fs::write(d.join("rig/model.glb"), b"input").unwrap();
        let t = Tools {
            dir: d.clone(),
            kit: d.clone(),
            rules: d.clone(),
        };
        assert_eq!(t.rig_file("rest.png").unwrap(), b"picture");
        assert_eq!(t.rig_file("posed.png").unwrap_err(), "rig a model first");
        for name in ["../model.glb", "model.glb", "", "/etc/passwd"] {
            assert_eq!(t.rig_file(name).unwrap_err(), "unknown rig file");
        }
        assert!(t.rig(b"x").unwrap_err().starts_with("set up the model tools first"));
        // Paint it: three real views first, its own files only, and the art goes once it was used
        assert_eq!(t.paint(b"x").unwrap_err(), "give the front view first");
        let mut png = b"\x89PNG\r\n\x1a\n\0\0\0\x0dIHDR".to_vec();
        png.extend(512u32.to_be_bytes());
        png.extend(768u32.to_be_bytes());
        for view in ["../front", "top", ""] {
            assert!(t.put_paint_art(view, &png).is_err());
        }
        assert!(t.put_paint_art("front", b"not a picture").is_err());
        for view in VIEWS {
            t.put_paint_art(view, &png).unwrap();
        }
        assert!(t.paint(b"x").unwrap_err().starts_with("set up the model tools first"));
        assert_eq!(t.paint(b"x").unwrap_err(), "give the front view first");
        assert_eq!(t.paint_file("painted.glb").unwrap_err(), "paint a model first");
        assert_eq!(t.paint_file("rigged.glb").unwrap_err(), "unknown paint file");
        let _ = std::fs::remove_dir_all(&d);
    }

    /// With A3D_TEST_VENV and A3D_TEST_UNRIGGED (an unrigged standing figure as .glb), rigs it for real.
    #[test]
    fn a_real_figure_gets_a_skeleton() {
        let (Ok(venv), Ok(model)) = (std::env::var("A3D_TEST_VENV"), std::env::var("A3D_TEST_UNRIGGED")) else {
            return;
        };
        let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../..");
        let d = std::env::temp_dir().join(format!("a3d-rigs-{}", std::process::id()));
        std::fs::create_dir_all(&d).unwrap();
        #[cfg(unix)]
        std::os::unix::fs::symlink(&venv, d.join("venv")).unwrap();
        std::fs::write(d.join("state.json"), r#"{"ready":true}"#).unwrap();
        let t = Tools {
            dir: d.clone(),
            kit: root.join("app/model-tools"),
            rules: root,
        };
        let r = t.rig(&std::fs::read(model).unwrap()).unwrap();
        assert_eq!(r["rigged"], true, "{r}");
        crate::project::check_glb(&t.rig_file("rigged.glb").unwrap())
            .map_err(|e| e.1)
            .unwrap();
        check_png(&t.rig_file("posed.png").unwrap()).unwrap();
        let _ = std::fs::remove_dir_all(&d);
    }

    /// With A3D_TEST_VENV and A3D_TEST_UNPAINTED (a folder with shape.glb, front.png, side.png and back.png), paints it
    /// for real.
    #[test]
    fn a_real_shape_gets_its_paint() {
        let (Ok(venv), Ok(from)) = (std::env::var("A3D_TEST_VENV"), std::env::var("A3D_TEST_UNPAINTED")) else {
            return;
        };
        let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../..");
        let d = std::env::temp_dir().join(format!("a3d-paints-{}", std::process::id()));
        std::fs::create_dir_all(&d).unwrap();
        #[cfg(unix)]
        std::os::unix::fs::symlink(&venv, d.join("venv")).unwrap();
        std::fs::write(d.join("state.json"), r#"{"ready":true}"#).unwrap();
        let t = Tools {
            dir: d.clone(),
            kit: root.join("app/model-tools"),
            rules: root,
        };
        let from = Path::new(&from);
        for v in VIEWS {
            t.put_paint_art(v, &std::fs::read(from.join(format!("{v}.png"))).unwrap())
                .unwrap();
        }
        let r = t.paint(&std::fs::read(from.join("shape.glb")).unwrap()).unwrap();
        assert_eq!(r["painted"], true, "{r}");
        crate::project::check_glb(&t.paint_file("painted.glb").unwrap())
            .map_err(|e| e.1)
            .unwrap();
        check_png(&t.paint_file("corner.png").unwrap()).unwrap();
        let _ = std::fs::remove_dir_all(&d);
    }

    /// With A3D_TEST_VENV (a Python 3.13 environment holding the locked packages) and A3D_TEST_MODEL (a folder with
    /// m.glb and art/front.png, side.png, back.png), runs the real checks: every one ends in a verdict, none in error.
    #[test]
    fn the_real_checks_run_on_a_real_model() {
        let (Ok(venv), Ok(model)) = (std::env::var("A3D_TEST_VENV"), std::env::var("A3D_TEST_MODEL")) else {
            return;
        };
        let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../..");
        let d = std::env::temp_dir().join(format!("a3d-tools-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&d);
        std::fs::create_dir_all(&d).unwrap();
        #[cfg(unix)]
        std::os::unix::fs::symlink(&venv, d.join("venv")).unwrap();
        std::fs::write(d.join("state.json"), r#"{"ready":true}"#).unwrap();
        let t = Tools {
            dir: d.clone(),
            kit: root.join("app/model-tools"),
            rules: root.clone(),
        };
        let r = t.run(Path::new(&model), "m.glb").unwrap();
        let rows = r["checks"].as_array().unwrap();
        assert_eq!(rows.len(), t.manifest()["checks"].as_array().unwrap().len());
        for c in rows {
            eprintln!("{} {} {}", c["id"], c["result"], c["said"]);
            assert_ne!(c["result"], "error", "{c}");
        }
        assert_eq!(review(Path::new(&model))["current"], true);
        let _ = std::fs::remove_dir_all(&d);
    }
}
