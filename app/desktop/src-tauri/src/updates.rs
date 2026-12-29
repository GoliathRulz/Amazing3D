//! Updates and the weekly security scan for the desktop app. The same rules as the web edition
//! (app/web/lib/updates.mjs):
//!
//! SOURCES ARE FIXED HERE: the app through Tauri's updater (endpoint in tauri.conf.json, the release tagged
//! app-updater), the rules pack from the newest plain vX.Y.Z release of GoliathRulz/Amazing3D, the scan from
//! api.osv.dev. Nothing the window sends can name another address.
//! TRUST: the installer is checked by Tauri's updater against the built-in app key; the notes the window shows must be
//! signed by the same key and name their version; a rules pack's SHA256SUMS must be signed by the rules key, and every
//! amazing3d/ file must match it. Older or equal versions are never offered. A new major rules version never installs
//! alone. REQUIRED: a scan finding in a part makes the update that carries it required ("remind me tomorrow").
//! Works with: lib.rs (commands, the daily and weekly timer), serve.rs (reads the active rules folder).
//! Flow: lib.rs calls check_app (through Tauri's updater) and check_rules, then finish() keeps the answers; scan() asks
//! OSV.dev; install_rules and rollback_rules swap the rules pack; Paths reads and writes the app's own files.

use serde::Serialize;
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::collections::BTreeMap;
use std::io::Read;
use std::path::PathBuf;

/// The one repository every rules update comes from, a day in milliseconds, and the megabyte the download caps count
/// in.
pub const REPO: &str = "GoliathRulz/Amazing3D";
pub const DAY_MS: u64 = 24 * 60 * 60 * 1000;
const MB: usize = 1024 * 1024;

/// The time now in milliseconds since 1970.
pub fn now_ms() -> u64 {
    std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_millis() as u64)
        .unwrap_or(0)
}

/// Writes a time as YYYY-MM-DDTHH:MM:SSZ, in UTC.
pub fn iso(ms: u64) -> String {
    // UTC, as YYYY-MM-DDTHH:MM:SSZ (the window shows it in local time)
    let s = ms / 1000;
    let (days, rem) = (s / 86400, s % 86400);
    let (y, m, d) = civil(days as i64);
    format!(
        "{y:04}-{m:02}-{d:02}T{:02}:{:02}:{:02}Z",
        rem / 3600,
        (rem % 3600) / 60,
        rem % 60
    )
}

/// Turns a count of days since 1970 into its year, month and day.
fn civil(z: i64) -> (i64, u32, u32) {
    // Howard Hinnant's days-to-civil
    let z = z + 719468;
    let era = if z >= 0 { z } else { z - 146096 } / 146097;
    let doe = z - era * 146097;
    let yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
    let y = yoe + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = (doy - (153 * mp + 2) / 5 + 1) as u32;
    let m = if mp < 10 { mp + 3 } else { mp - 9 } as u32;
    (if m <= 2 { y + 1 } else { y }, m, d)
}

// ----- versions -----

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub struct Version(pub u64, pub u64, pub u64);

impl Version {
    /// A plain X.Y.Z (or vX.Y.Z); anything else is not a version.
    pub fn parse(t: &str) -> Option<Version> {
        let t = t.trim();
        let t = t.strip_prefix('v').unwrap_or(t);
        let p: Vec<&str> = t.split('.').collect();
        if p.len() != 3 {
            return None;
        }
        let mut n = [0u64; 3];
        for (i, s) in p.iter().enumerate() {
            if s.is_empty()
                || s.len() > 9
                || !s.bytes().all(|b| b.is_ascii_digit())
                || (s.len() > 1 && s.starts_with('0'))
            {
                return None;
            }
            n[i] = s.parse().ok()?;
        }
        Some(Version(n[0], n[1], n[2]))
    }
}

impl std::fmt::Display for Version {
    /// Writes a version as X.Y.Z.
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "{}.{}.{}", self.0, self.1, self.2)
    }
}

// ----- signatures -----

/// A minisign key from its .pub text (plain two lines, or Tauri's base64 wrap of them).
pub fn public_key(text: &str) -> Result<minisign_verify::PublicKey, String> {
    minisign_verify::PublicKey::decode(&unwrap(text)?).map_err(|e| format!("not a minisign public key: {e}"))
}

/// Returns a minisign file's text, taking off Tauri's extra base64 layer when there is one.
fn unwrap(text: &str) -> Result<String, String> {
    let t = text.trim();
    if t.starts_with("untrusted comment:") {
        return Ok(t.to_string());
    }
    let raw = b64(t).ok_or("not a minisign file")?;
    let s = String::from_utf8(raw).map_err(|_| "not a minisign file")?;
    if !s.trim_start().starts_with("untrusted comment:") {
        return Err("not a minisign file".into());
    }
    Ok(s.trim().to_string())
}

/// Decodes standard base64 (with or without padding), or None on any other character.
fn b64(s: &str) -> Option<Vec<u8>> {
    const A: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let mut out = Vec::new();
    let mut buf = 0u32;
    let mut bits = 0;
    for c in s.bytes().filter(|c| !c.is_ascii_whitespace()) {
        if c == b'=' {
            break;
        }
        let v = A.iter().position(|&x| x == c)? as u32;
        buf = (buf << 6) | v;
        bits += 6;
        if bits >= 8 {
            bits -= 8;
            out.push((buf >> bits) as u8);
            buf &= (1 << bits) - 1;
        }
    }
    Some(out)
}

/// True only when `sig` (a .sig file's text) is a valid prehashed minisign signature of `data` by `key`.
pub fn verify(data: &[u8], sig: &str, key: &minisign_verify::PublicKey) -> Result<(), String> {
    let s = minisign_verify::Signature::decode(&unwrap(sig)?).map_err(|e| format!("not a minisign signature: {e}"))?;
    key.verify(data, &s, false)
        .map_err(|e| format!("the signature does not match ({e})"))
}

/// Notes are trusted only when signed and when they name the version they describe first.
pub fn check_notes(notes: &str, sig: &str, version: &str, key: &minisign_verify::PublicKey) -> Result<String, String> {
    if !notes.starts_with(&format!("Amazing3D {version}\n")) {
        return Err(format!("the notes do not name version {version}"));
    }
    verify(notes.as_bytes(), sig, key).map_err(|e| format!("the notes are not signed by the update key: {e}"))?;
    Ok(notes.to_string())
}

/// A sha256sum file: path to hash. Refuses unsafe paths and repeats.
pub fn parse_sums(text: &str) -> Result<BTreeMap<String, String>, String> {
    let mut out = BTreeMap::new();
    for line in text.lines().filter(|l| !l.trim().is_empty()) {
        let (h, rest) = line.split_at(line.find(' ').ok_or("SHA256SUMS has a line with no path")?);
        let p = rest.trim_start_matches(' ').trim_start_matches('*');
        if h.len() != 64 || !h.bytes().all(|b| b.is_ascii_hexdigit()) {
            return Err("SHA256SUMS has a line with no SHA-256".into());
        }
        if p.is_empty()
            || p.starts_with('/')
            || p.contains('\\')
            || p.split('/').any(|x| x.is_empty() || x == ".." || x == ".")
        {
            return Err("SHA256SUMS names an unsafe path".into());
        }
        if out.insert(p.to_string(), h.to_ascii_lowercase()).is_some() {
            return Err(format!("SHA256SUMS lists {p} twice"));
        }
    }
    if out.is_empty() {
        return Err("SHA256SUMS is empty".into());
    }
    Ok(out)
}

/// The parts of a rules pack the app installs: the rules, the model checks and the kit tools Make a person and Rig it
/// run. A kit fix sent as a rules pack only reaches the person's runs when kit/ comes with it.
pub const PACK_PARTS: [&str; 3] = ["amazing3d/", "checks/", "kit/"];

/// Whether a pack path is in one of the parts the app installs.
fn in_pack(rel: &str) -> bool {
    PACK_PARTS.iter().any(|p| rel.starts_with(p))
}

/// The files of a GitHub tag archive (.tar.gz) under `<top>/amazing3d/`, `<top>/checks/` and `<top>/kit/`, as paths
/// from the top. Only plain files and folders; links or unsafe paths refuse the whole archive.
pub fn archive_rules(gz: &[u8]) -> Result<Vec<(String, Vec<u8>)>, String> {
    let mut ar = tar::Archive::new(flate2::read::GzDecoder::new(gz));
    let mut out = Vec::new();
    for e in ar.entries().map_err(|e| e.to_string())? {
        let mut e = e.map_err(|e| e.to_string())?;
        let kind = e.header().entry_type();
        let p = e
            .path()
            .map_err(|e| e.to_string())?
            .to_string_lossy()
            .replace('\\', "/");
        if p.starts_with('/') || p.split('/').any(|x| x == "..") {
            return Err(format!("unsafe path in the archive: {p}"));
        }
        if kind.is_dir() || kind.is_pax_global_extensions() || kind.is_pax_local_extensions() {
            continue;
        }
        if !kind.is_file() {
            return Err(format!("the archive holds something other than files: {p}"));
        }
        let rel = match p.split_once('/') {
            Some((_, r)) => r.to_string(),
            None => continue,
        };
        if !in_pack(&rel) {
            continue;
        }
        let mut data = Vec::new();
        e.by_ref()
            .take(64 * MB as u64)
            .read_to_end(&mut data)
            .map_err(|e| e.to_string())?;
        out.push((rel, data));
    }
    Ok(out)
}

/// Returns the SHA-256 of the bytes as lower-case hex.
pub fn sha256(b: &[u8]) -> String {
    hex::encode(Sha256::digest(b))
}

// ----- the app's files -----

/// Held while the settings are changed, so two changes never overlap.
static SETTINGS: std::sync::Mutex<()> = std::sync::Mutex::new(());

#[derive(Clone)]
pub struct Paths {
    pub bundle: PathBuf,
    pub data: PathBuf,
}

impl Paths {
    /// The person's project folder, inside the app's data.
    pub fn project(&self) -> PathBuf {
        self.data.join("project")
    }
    /// The path of one of the app's own files in its data folder.
    fn file(&self, n: &str) -> PathBuf {
        self.data.join(n)
    }
    /// Reads one of the app's JSON files, or Null when it is missing or not JSON.
    pub fn read(&self, n: &str) -> Value {
        std::fs::read(self.file(n))
            .ok()
            .and_then(|b| serde_json::from_slice(&b).ok())
            .unwrap_or(Value::Null)
    }
    /// Writes one of the app's JSON files through a temporary file of its own renamed into place.
    pub fn write(&self, n: &str, v: &Value) -> Result<(), String> {
        std::fs::create_dir_all(&self.data).map_err(|e| e.to_string())?;
        crate::tools::write_whole(&self.file(n), &serde_json::to_vec_pretty(v).map_err(|e| e.to_string())?)
    }
    /// Changes the person's settings: read, changed and written while no other change runs, so the daily check and a
    /// setup saving its folder at the same moment cannot undo each other.
    pub fn change_settings(&self, change: impl FnOnce(&mut Value)) -> Result<(), String> {
        let _held = SETTINGS.lock().unwrap_or_else(|e| e.into_inner());
        let mut s = self.settings();
        change(&mut s);
        self.write("settings.json", &s)
    }
    /// Returns the person's settings, or an empty object when there are none yet.
    pub fn settings(&self) -> Value {
        let s = self.read("settings.json");
        if s.is_object() {
            s
        } else {
            json!({})
        }
    }
    /// Returns the bundle's VERSION.json: the app and rules versions it was built with.
    pub fn info(&self) -> Value {
        serde_json::from_slice(&std::fs::read(self.bundle.join("VERSION.json")).unwrap_or_default())
            .unwrap_or(Value::Null)
    }
    /// Returns the version of the rules pack built into the app.
    pub fn bundled_rules(&self) -> String {
        self.info()["rules"].as_str().unwrap_or("0.0.0").to_string()
    }

    /// The rules folder in use: an installed newer pack of the same major version, else the one the app carries.
    pub fn active_rules(&self) -> (String, PathBuf) {
        let bundled = self.bundled_rules();
        let b = Version::parse(&bundled);
        if let Some(v) = self.settings()["rules"].as_str().and_then(Version::parse) {
            let dir = self.data.join("rules").join(format!("v{v}")).join("amazing3d");
            if let Some(b) = b {
                if v > b && v.0 == b.0 && dir.join("rules.json").is_file() {
                    return (v.to_string(), dir);
                }
            }
        }
        (bundled, self.bundle.join("amazing3d"))
    }

    /// The folder the model checks, Rig it and Make a person run the pack's checks/ and kit/ from: the installed pack
    /// in use when it came with its kit (rules installed by app 1.11.5 or later), else the one the app carries.
    pub fn rules_root(&self) -> PathBuf {
        let (v, dir) = self.active_rules();
        match dir.parent() {
            Some(root)
                if v != self.bundled_rules()
                    && root.join("kit").join("tools").is_dir()
                    && root.join("checks").is_dir() =>
            {
                root.to_path_buf()
            }
            _ => self.bundle.clone(),
        }
    }

    /// Reads one of the built-in public keys (app or rules) from the bundle.
    pub fn key(&self, which: &str) -> Result<minisign_verify::PublicKey, String> {
        public_key(
            &std::fs::read_to_string(self.bundle.join("keys").join(format!("{which}.pub")))
                .map_err(|e| e.to_string())?,
        )
    }

    /// The parts the scan looks up: the app's list, with three.js taken from the active rules pack.
    pub fn inventory(&self) -> Vec<Value> {
        let comp: Value =
            serde_json::from_slice(&std::fs::read(self.bundle.join("components.json")).unwrap_or_default())
                .unwrap_or(Value::Null);
        let mut list: Vec<Value> = comp["components"].as_array().cloned().unwrap_or_default();
        let (_, dir) = self.active_rules();
        let src: Value =
            serde_json::from_slice(&std::fs::read(dir.join("source.json")).unwrap_or_default()).unwrap_or(Value::Null);
        if let Some(v) = src["engine"]["upstream"]
            .as_str()
            .and_then(|s| s.strip_prefix("three "))
            .and_then(Version::parse)
        {
            let row = json!({ "name": "three", "version": v.to_string(), "purl": format!("pkg:npm/three@{v}"), "in": "rules", "what": "the 3D engine inside the rules pack" });
            match list.iter().position(|c| c["name"] == "three") {
                Some(i) => list[i] = row,
                None => list.push(row),
            }
        }
        list
    }
}

// ----- checking -----

#[derive(Serialize, Clone, Debug, Default)]
pub struct Item {
    pub id: String,
    pub name: String,
    pub installed: Option<String>,
    pub latest: Option<String>,
    pub newer: bool,
    pub notes: Option<String>,
    pub size: Option<u64>,
    pub note: Option<String>,
    pub error: Option<String>,
    pub required: bool,
    pub deferred: bool,
}

/// How long one question to a server may take (the update check, the scan), and how long a download may take: a
/// connection that stalls (flaky Wi-Fi, a computer just woken) ends with a message instead of waiting for ever.
pub const ASK_SECONDS: u64 = 30;
pub const FETCH_SECONDS: u64 = 10 * 60;

/// A web client with the app's User-Agent and the given time limit.
fn client(ua: &str, seconds: u64) -> reqwest::Result<reqwest::Client> {
    reqwest::Client::builder()
        .user_agent(ua)
        .connect_timeout(std::time::Duration::from_secs(ASK_SECONDS))
        .timeout(std::time::Duration::from_secs(seconds))
        .build()
}

/// Fetches one address with the app's User-Agent and returns its bytes, refusing a failed answer or one over max bytes.
pub async fn get(url: &str, max: usize, ua: &str) -> Result<Vec<u8>, String> {
    let res = client(ua, FETCH_SECONDS)
        .map_err(|e| e.to_string())?
        .get(url)
        .send()
        .await
        .map_err(|e| format!("could not reach {url}: {e}"))?;
    if !res.status().is_success() {
        return Err(format!("could not fetch {url} (HTTP {})", res.status().as_u16()));
    }
    if res.content_length().unwrap_or(0) as usize > max {
        return Err(format!("{url} is larger than expected"));
    }
    let b = res.bytes().await.map_err(|e| e.to_string())?;
    if b.len() > max {
        return Err(format!("{url} is larger than expected"));
    }
    Ok(b.to_vec())
}

/// The newest rules release and its notes, proven through the signed SHA256SUMS.
pub async fn check_rules(paths: &Paths, ua: &str) -> Item {
    let (installed, _) = paths.active_rules();
    let mut it = Item {
        id: "rules".into(),
        name: "Amazing3D rules pack".into(),
        installed: Some(installed.clone()),
        ..Default::default()
    };
    let r: Result<(), String> = async {
        let list: Value = serde_json::from_slice(
            &get(
                &format!("https://api.github.com/repos/{REPO}/releases?per_page=30"),
                4 * MB,
                ua,
            )
            .await?,
        )
        .map_err(|e| e.to_string())?;
        let latest = list
            .as_array()
            .into_iter()
            .flatten()
            .filter(|r| !r["draft"].as_bool().unwrap_or(false))
            .filter_map(|r| {
                r["tag_name"]
                    .as_str()
                    .filter(|t| t.starts_with('v'))
                    .and_then(Version::parse)
            })
            .max();
        let (Some(l), Some(i)) = (latest, Version::parse(&installed)) else {
            return Ok(());
        };
        it.latest = Some(l.to_string());
        if l <= i {
            return Ok(());
        }
        let bundled = Version::parse(&paths.bundled_rules()).unwrap_or(i);
        if l.0 != bundled.0 {
            it.note = Some(format!(
                "Rules {l} needs a newer Amazing3D app; it comes with the app update."
            ));
            return Ok(());
        }
        let sums = signed_sums(paths, &l.to_string(), ua).await?;
        let notes = get(
            &format!("https://raw.githubusercontent.com/{REPO}/v{l}/RELEASE-NOTES.md"),
            MB,
            ua,
        )
        .await?;
        if sums.get("RELEASE-NOTES.md") != Some(&sha256(&notes)) {
            return Err("the rules notes do not match the signed SHA256SUMS".into());
        }
        let text = String::from_utf8_lossy(&notes).to_string();
        let part = text
            .find(&format!("## {l}"))
            .map(|at| {
                let s = &text[at..];
                let body = s.split_once('\n').map(|x| x.1).unwrap_or("");
                body.split("\n## ").next().unwrap_or("").trim().to_string()
            })
            .unwrap_or_default();
        it.notes = Some(format!("Amazing3D rules {l}\n\n{part}"));
        it.newer = true;
        Ok(())
    }
    .await;
    if let Err(e) = r {
        it.error = Some(e);
    }
    it
}

/// Downloads a rules release's SHA256SUMS and its signature, checks the signature with the rules key and returns the
/// sums.
async fn signed_sums(paths: &Paths, v: &str, ua: &str) -> Result<BTreeMap<String, String>, String> {
    let text = get(
        &format!("https://github.com/{REPO}/releases/download/v{v}/SHA256SUMS"),
        2 * MB,
        ua,
    )
    .await?;
    let sig = get(
        &format!("https://github.com/{REPO}/releases/download/v{v}/SHA256SUMS.sig"),
        64 * 1024,
        ua,
    )
    .await?;
    verify(&text, &String::from_utf8_lossy(&sig), &paths.key("rules")?)
        .map_err(|e| format!("the rules SHA256SUMS is not signed by the rules key: {e}"))?;
    parse_sums(&String::from_utf8_lossy(&text))
}

/// Downloads, checks and installs a rules pack beside the app's own; it is used from the next page load.
pub async fn install_rules(paths: &Paths, version: &str, ua: &str) -> Result<(), String> {
    let it = check_rules(paths, ua).await;
    if let Some(e) = it.error {
        return Err(e);
    }
    if !it.newer || it.latest.as_deref() != Some(version) {
        return Err("that rules version is not the newest, or not newer than the one in use".into());
    }
    let sums = signed_sums(paths, version, ua).await?;
    let gz = get(
        &format!("https://codeload.github.com/{REPO}/tar.gz/refs/tags/v{version}"),
        200 * MB,
        ua,
    )
    .await?;
    let files = archive_rules(&gz)?;
    let want = sums.keys().filter(|p| in_pack(p)).count();
    if !sums.keys().any(|p| p.starts_with("amazing3d/")) || files.len() != want {
        return Err("the rules archive does not hold exactly the amazing3d/, checks/ and kit/ files its signed SHA256SUMS lists: nothing was installed".into());
    }
    for (p, d) in &files {
        if sums.get(p) != Some(&sha256(d)) {
            return Err(format!(
                "{p} does not match the signed SHA256SUMS: nothing was installed"
            ));
        }
    }
    let dest = paths.data.join("rules").join(format!("v{version}"));
    let tmp = paths.data.join("rules").join(format!("v{version}.incoming"));
    let _ = std::fs::remove_dir_all(&tmp);
    for (p, d) in &files {
        let f = tmp.join(p);
        std::fs::create_dir_all(f.parent().unwrap()).map_err(|e| e.to_string())?;
        std::fs::write(&f, d).map_err(|e| e.to_string())?;
    }
    let _ = std::fs::remove_dir_all(&dest);
    std::fs::rename(&tmp, &dest).map_err(|e| e.to_string())?;
    let from = paths.active_rules().0;
    paths.change_settings(|s| {
        s["rulesPrevious"] = json!(from);
        s["rules"] = json!(version);
    })?;
    tidy_rules(paths);
    Ok(())
}

/// Keeps only the rules packs the app can use: the one in use and the one Roll back returns to. Older installed packs
/// and a half-written download a crash left (v<version>.incoming) are removed. The pack the app carries is never in
/// this folder. Called after every rules install and when the app starts.
pub fn tidy_rules(paths: &Paths) {
    let keep: Vec<String> = [Some(paths.active_rules().0), rules_rollback_target(paths)]
        .into_iter()
        .flatten()
        .map(|v| format!("v{v}"))
        .collect();
    for e in std::fs::read_dir(paths.data.join("rules"))
        .into_iter()
        .flatten()
        .flatten()
    {
        let name = e.file_name().to_string_lossy().into_owned();
        if e.path().is_dir() && name.starts_with('v') && !keep.contains(&name) {
            let _ = std::fs::remove_dir_all(e.path());
        }
    }
}

/// The rules version Roll back would return to (the one in use before the last rules install), or None.
pub fn rules_rollback_target(paths: &Paths) -> Option<String> {
    let prev = paths.settings()["rulesPrevious"].as_str().map(str::to_string)?;
    Version::parse(&prev)?;
    if paths.active_rules().0 == prev {
        return None;
    }
    let kept = paths
        .data
        .join("rules")
        .join(format!("v{prev}"))
        .join("amazing3d")
        .join("rules.json")
        .is_file();
    (prev == paths.bundled_rules() || kept).then_some(prev)
}

/// Goes back to the rules pack in use before the last install; the newer one stays on disk and is offered again.
pub fn rollback_rules(paths: &Paths) -> Result<String, String> {
    let to = rules_rollback_target(paths).ok_or("there is no earlier rules pack to go back to")?;
    let from = paths.active_rules().0;
    let bundled = to == paths.bundled_rules();
    paths.change_settings(|s| {
        if bundled {
            if let Some(o) = s.as_object_mut() {
                o.remove("rules");
            }
        } else {
            s["rules"] = json!(to);
        }
        s["rulesPrevious"] = json!(from);
        if let Some(l) = s.get_mut("later").and_then(|l| l.as_object_mut()) {
            l.remove("rules");
        }
    })?;
    Ok(to)
}

/// Applies Later choices and the last scan's findings, and saves the list for the window.
pub fn finish(paths: &Paths, mut items: Vec<Item>) -> Vec<Item> {
    let s = paths.settings();
    let scan = paths.read("scan.json");
    let now = now_ms();
    for it in items.iter_mut() {
        it.required = it.newer
            && scan["findings"]
                .as_array()
                .map(|f| f.iter().any(|x| x["in"] == it.id.as_str()))
                .unwrap_or(false);
        let later = &s["later"][&it.id];
        it.deferred = it.newer
            && if it.required {
                later["until"].as_u64().map(|u| now < u).unwrap_or(false)
            } else {
                match (
                    later["version"].as_str().and_then(Version::parse),
                    it.latest.as_deref().and_then(Version::parse),
                ) {
                    (Some(a), Some(b)) => a >= b,
                    _ => false,
                }
            };
    }
    let _ = paths.write("updates.json", &json!({ "at": iso(now), "items": items }));
    let _ = paths.change_settings(|s| s["lastCheck"] = json!(now));
    items
}

/// Later: a required update returns tomorrow; any other stays quiet until a newer version comes out.
pub fn later(paths: &Paths, id: &str, version: &str) -> Result<(), String> {
    let cached = paths.read("updates.json");
    let it = cached["items"]
        .as_array()
        .into_iter()
        .flatten()
        .find(|i| i["id"] == id && i["newer"] == true && i["latest"] == version)
        .ok_or("nothing newer to put off")?
        .clone();
    let put_off = if it["required"] == true {
        json!({ "version": version, "until": now_ms() + DAY_MS })
    } else {
        json!({ "version": version })
    };
    paths.change_settings(|s| {
        if !s["later"].is_object() {
            s["later"] = json!({});
        }
        s["later"][id] = put_off;
    })
}

// ----- the scan -----

/// The kind of a RustSec informational advisory ("unmaintained") when every part of its OSV record says so: a notice
/// that a part is no longer kept up, not a vulnerability. Anything else, a record that could not be read included, is
/// a finding: returns None.
pub fn notice_kind(d: &Value) -> Option<&'static str> {
    let aff = d["affected"].as_array().filter(|a| !a.is_empty())?;
    if d["severity"].as_array().is_some_and(|s| !s.is_empty()) {
        return None;
    }
    aff.iter()
        .all(|a| a["database_specific"]["informational"] == "unmaintained")
        .then_some("unmaintained")
}

/// OSV.dev for every part with a package address. Only names and versions are sent. Saves and returns scan.json.
pub async fn scan(paths: &Paths, ua: &str) -> Value {
    let list: Vec<Value> = paths
        .inventory()
        .into_iter()
        .filter(|c| c["purl"].is_string())
        .collect();
    let mut findings: Vec<Value> = Vec::new();
    let mut notices: Vec<Value> = Vec::new();
    let mut errors: Vec<String> = Vec::new();
    let client = client(ua, ASK_SECONDS);
    let r: Result<(), String> = async {
        let client = client.map_err(|e| e.to_string())?;
        let queries: Vec<Value> = list.iter().map(|c| json!({ "package": { "purl": c["purl"] } })).collect();
        let res = client.post("https://api.osv.dev/v1/querybatch").json(&json!({ "queries": queries })).send().await.map_err(|e| e.to_string())?;
        if !res.status().is_success() { return Err(format!("answered HTTP {}", res.status().as_u16())); }
        let body: Value = res.json().await.map_err(|e| e.to_string())?;
        // an answer without one result for each part is no answer: the scan says it could not tell, never Safe
        let results = body["results"].as_array().filter(|r| r.len() == list.len()).ok_or("the answer had no result for each part")?;
        for (i, r) in results.iter().enumerate() {
            let Some(c) = list.get(i) else { break };
            for v in r["vulns"].as_array().into_iter().flatten().take(20) {
                let id = v["id"].as_str().unwrap_or("").to_string();
                if id.is_empty() || !id.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'-' || b == b'_' || b == b'.') { continue; }
                let d: Value = match client.get(format!("https://api.osv.dev/v1/vulns/{id}")).send().await { Ok(x) => x.json().await.unwrap_or(Value::Null), Err(_) => Value::Null };
                let summary: String = d["summary"].as_str().or(d["details"].as_str()).unwrap_or("").chars().take(300).collect();
                let fixed = d["affected"].as_array().into_iter().flatten().flat_map(|a| a["ranges"].as_array().cloned().unwrap_or_default())
                    .flat_map(|r| r["events"].as_array().cloned().unwrap_or_default()).filter_map(|e| e["fixed"].as_str().map(String::from)).next_back().unwrap_or_default();
                let mut row = json!({ "in": c["in"], "component": c["name"], "version": c["version"], "id": id, "summary": summary, "fixed": fixed, "link": format!("https://osv.dev/vulnerability/{id}"), "source": "OSV.dev" });
                match notice_kind(&d) {
                    Some(kind) => { row["kind"] = json!(kind); notices.push(row); }
                    None => findings.push(row),
                }
            }
        }
        Ok(())
    }.await;
    if let Err(e) = r {
        errors.push(format!("OSV.dev: {e}"));
    }
    let status = if !findings.is_empty() {
        "at-risk"
    } else if !errors.is_empty() {
        "unknown"
    } else {
        "ok"
    };
    let out = json!({ "at": iso(now_ms()), "status": status, "findings": findings, "notices": notices, "errors": errors, "components": paths.inventory() });
    let _ = paths.write("scan.json", &out);
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn versions_are_plain_and_ordered() {
        assert!(Version::parse("1.2.3").unwrap() < Version::parse("v1.10.0").unwrap());
        for bad in ["1.2", "1.2.3.4", "01.2.3", "1.2.3-beta", "app-v1.2.3", ""] {
            assert!(Version::parse(bad).is_none(), "{bad}");
        }
    }

    #[test]
    fn the_real_rules_signature_checks_out_and_a_change_does_not() {
        let key = public_key(include_str!("../../../keys/rules.pub")).unwrap();
        let data = include_bytes!("../../../web/test/fixtures/v1.0.1-SHA256SUMS");
        let sig = include_str!("../../../web/test/fixtures/v1.0.1-SHA256SUMS.sig");
        assert!(verify(data, sig, &key).is_ok());
        let mut changed = data.to_vec();
        changed.push(b'x');
        assert!(verify(&changed, sig, &key).is_err());
    }

    #[test]
    fn notes_must_name_their_version() {
        let key = public_key(include_str!("../../../keys/rules.pub")).unwrap();
        assert!(check_notes("Amazing3D 0.1.0\n\nx", "", "0.2.0", &key)
            .unwrap_err()
            .contains("do not name version 0.2.0"));
    }

    #[test]
    fn sums_refuse_unsafe_paths_and_repeats() {
        let h = "a".repeat(64);
        assert!(parse_sums(&format!("{h}  ../x\n")).is_err());
        assert!(parse_sums(&format!("{h}  /x\n")).is_err());
        assert!(parse_sums(&format!("{h}  a\n{h}  a\n")).is_err());
        assert_eq!(parse_sums(&format!("{h}  amazing3d/rules.json\n")).unwrap().len(), 1);
    }

    #[test]
    fn only_an_all_unmaintained_advisory_is_a_notice() {
        let real = json!({ "id": "RUSTSEC-2026-0370", "severity": [], "affected": [{ "package": { "ecosystem": "crates.io", "name": "zvariant" }, "database_specific": { "categories": [], "cvss": null, "informational": "unmaintained" } }] });
        assert_eq!(notice_kind(&real), Some("unmaintained"));
        let mut scored = real.clone();
        scored["severity"] = json!([{ "type": "CVSS_V3", "score": "x" }]);
        assert_eq!(notice_kind(&scored), None, "a scored one is a finding");
        assert_eq!(
            notice_kind(&json!({ "affected": [{ "database_specific": { "informational": "unsound" } }] })),
            None
        );
        assert_eq!(
            notice_kind(&json!({ "affected": [real["affected"][0], { "database_specific": {} }] })),
            None
        );
        assert_eq!(notice_kind(&json!({ "affected": [] })), None);
        assert_eq!(
            notice_kind(&Value::Null),
            None,
            "a record that could not be read is a finding"
        );
    }

    #[test]
    fn only_the_rules_in_use_and_the_one_to_go_back_to_are_kept() {
        let d = std::env::temp_dir().join(format!("a3d-tidy-rules-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&d);
        let bundle = d.join("bundle");
        std::fs::create_dir_all(&bundle).unwrap();
        std::fs::write(bundle.join("VERSION.json"), r#"{"rules":"1.0.0"}"#).unwrap();
        let p = Paths {
            bundle,
            data: d.join("data"),
        };
        for v in ["v1.1.0", "v1.2.0", "v1.3.0", "v1.4.0.incoming"] {
            let r = p.data.join("rules").join(v).join("amazing3d");
            std::fs::create_dir_all(&r).unwrap();
            std::fs::write(r.join("rules.json"), "{}").unwrap();
        }
        p.write("settings.json", &json!({ "rules": "1.3.0", "rulesPrevious": "1.2.0" }))
            .unwrap();
        tidy_rules(&p);
        let mut left: Vec<String> = std::fs::read_dir(p.data.join("rules"))
            .unwrap()
            .map(|e| e.unwrap().file_name().to_string_lossy().into_owned())
            .collect();
        left.sort();
        assert_eq!(left, vec!["v1.2.0", "v1.3.0"]);
        assert_eq!(p.active_rules().0, "1.3.0");
        assert_eq!(rules_rollback_target(&p).as_deref(), Some("1.2.0"));
        let _ = std::fs::remove_dir_all(&d);
    }

    #[test]
    fn a_rules_archive_brings_its_kit_and_checks_and_nothing_else() {
        let mut t = tar::Builder::new(Vec::new());
        for (p, d) in [
            ("Amazing3D-1.0.0/amazing3d/rules.json", "{}"),
            ("Amazing3D-1.0.0/kit/tools/facefit.py", "EDGE_SHARE = 0.5\n"),
            ("Amazing3D-1.0.0/checks/glbcheck.mjs", "x"),
            ("Amazing3D-1.0.0/app/version.json", "{}"),
            ("Amazing3D-1.0.0/README.md", "x"),
        ] {
            let mut h = tar::Header::new_gnu();
            h.set_size(d.len() as u64);
            h.set_mode(0o644);
            h.set_cksum();
            t.append_data(&mut h, p, d.as_bytes()).unwrap();
        }
        let mut gz = flate2::write::GzEncoder::new(Vec::new(), flate2::Compression::fast());
        std::io::Write::write_all(&mut gz, &t.into_inner().unwrap()).unwrap();
        let mut got: Vec<String> = archive_rules(&gz.finish().unwrap())
            .unwrap()
            .into_iter()
            .map(|(p, _)| p)
            .collect();
        got.sort();
        assert_eq!(
            got,
            vec!["amazing3d/rules.json", "checks/glbcheck.mjs", "kit/tools/facefit.py"]
        );
    }

    #[test]
    fn the_kit_runs_from_the_installed_pack_only_when_it_came_with_one() {
        let d = std::env::temp_dir().join(format!("a3d-rules-root-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&d);
        let bundle = d.join("bundle");
        std::fs::create_dir_all(&bundle).unwrap();
        std::fs::write(bundle.join("VERSION.json"), r#"{"rules":"1.0.0"}"#).unwrap();
        let p = Paths {
            bundle: bundle.clone(),
            data: d.join("data"),
        };
        assert_eq!(p.rules_root(), bundle, "no pack installed");
        let root = p.data.join("rules").join("v1.1.0");
        std::fs::create_dir_all(root.join("amazing3d")).unwrap();
        std::fs::write(root.join("amazing3d").join("rules.json"), "{}").unwrap();
        p.write("settings.json", &json!({ "rules": "1.1.0" })).unwrap();
        assert_eq!(
            p.rules_root(),
            bundle,
            "a pack installed without its kit (app 1.11.4 or older)"
        );
        std::fs::create_dir_all(root.join("kit").join("tools")).unwrap();
        std::fs::create_dir_all(root.join("checks")).unwrap();
        assert_eq!(p.rules_root(), root);
        p.write("settings.json", &json!({ "rules": "1.0.0" })).unwrap();
        assert_eq!(p.rules_root(), bundle, "rolled back to the pack the app carries");
        let _ = std::fs::remove_dir_all(&d);
    }

    #[test]
    fn dates_are_utc_iso() {
        assert_eq!(iso(0), "1970-01-01T00:00:00Z");
        assert_eq!(iso(1_797_034_174_000), "2026-12-12T00:09:34Z");
    }
}
