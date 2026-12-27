//! The person's own models: adding one from the app, and the studio's Bin (put a model aside, restore it within 30
//! days, after which its files go at the next start). Everything stays inside <data>/project/assets/models/. Same rules
//! as the web edition's app/web/lib/project.mjs.
//!
//! ADDING. A model is three glTF 2.0 binary files (.glb): the Original and its PC and Phone builds (the library's
//! three-versions rule, kit S46: the studio refuses a library entry without all three).
//! Each is checked to be a real GLB (its header and its own length) and at most 200 MB before it is kept. The entry in
//! library.json is written here, never sent by the page: only the name, category and kind come from the person.
//! Works with: lib.rs (the models_* commands, the Bin routes), serve.rs (EMPTY_LIBRARY), app/shell/shell.js.
//! Flow: lib.rs makes a Project over the project folder; upload() keeps each version's file under incoming/, add()
//! checks the three and writes the library entry, bin_put, bin_restore and bin_rows run the Bin, and clean_up() at
//! start removes what has passed its days.

use serde_json::{json, Value};
use std::path::{Path, PathBuf};

/// The largest model file kept, the three versions a model needs, how long the Bin keeps a model, and a day in
/// milliseconds.
pub const MAX_MODEL: usize = 200 * 1024 * 1024;
pub const SLOTS: [&str; 3] = ["original", "pc", "phone"];
const BIN_DAYS: u64 = 30;
const DAY: u64 = 24 * 60 * 60 * 1000;
/// The desktop app has one person, so its uploads wait under one key.
const KEY: &str = "desktop";

/// Errors carry an HTTP-like status so the Bin routes can answer with it.
pub struct Fail(pub u16, pub String);
/// Returns a refusal with its HTTP status and the words the person sees.
fn fail<T>(status: u16, msg: &str) -> Result<T, Fail> {
    Err(Fail(status, msg.to_string()))
}
/// Turns a file error into a refusal with status 500.
fn io(e: std::io::Error) -> Fail {
    Fail(500, e.to_string())
}

/// Errs unless the bytes are a glTF 2.0 binary file whose header length matches.
pub fn check_glb(b: &[u8]) -> Result<(), Fail> {
    if b.len() < 20 {
        return fail(400, "that is not a .glb model file");
    }
    let u32le = |at: usize| u32::from_le_bytes([b[at], b[at + 1], b[at + 2], b[at + 3]]);
    if &b[0..4] != b"glTF" || u32le(4) != 2 {
        return fail(400, "that is not a glTF 2.0 .glb file");
    }
    if u32le(8) as usize != b.len() {
        return fail(400, "the .glb file is cut short or has extra bytes");
    }
    if b.len() > MAX_MODEL {
        return fail(413, "a model file may be at most 200 MB");
    }
    Ok(())
}

/// Triangles a .glb draws, counted as the studio counts them (index count, else vertex count, over 3, for each
/// triangle-list primitive of each mesh placed in the scene). 0 when its JSON cannot be read.
pub fn glb_tris(b: &[u8]) -> u64 {
    if b.len() < 20 || &b[16..20] != b"JSON" {
        return 0;
    }
    let len = u32::from_le_bytes([b[12], b[13], b[14], b[15]]) as usize;
    let Some(text) = b.get(20..20 + len) else { return 0 };
    let Ok(g) = serde_json::from_slice::<Value>(text) else {
        return 0;
    };
    let empty = Vec::new();
    let acc = g["accessors"].as_array().unwrap_or(&empty);
    let meshes = g["meshes"].as_array().unwrap_or(&empty);
    let nodes = g["nodes"].as_array().unwrap_or(&empty);
    let mesh_tris = |m: &Value| -> u64 {
        m["primitives"]
            .as_array()
            .into_iter()
            .flatten()
            .filter(|p| p["mode"].is_null() || p["mode"] == 4)
            .map(|p| {
                let a = match p["indices"].as_u64() {
                    Some(i) => acc.get(i as usize),
                    None => p["attributes"]["POSITION"].as_u64().and_then(|i| acc.get(i as usize)),
                };
                a.and_then(|a| a["count"].as_u64()).unwrap_or(0) / 3
            })
            .sum()
    };
    let mut total = 0u64;
    let mut seen = 0u32;
    let mut stack: Vec<(u64, u32)> = Vec::new();
    match g["scenes"]
        .get(g["scene"].as_u64().unwrap_or(0) as usize)
        .and_then(|s| s["nodes"].as_array())
    {
        Some(roots) => stack.extend(roots.iter().filter_map(|v| v.as_u64()).map(|i| (i, 0))),
        None => return meshes.iter().map(mesh_tris).sum(),
    }
    while let Some((i, depth)) = stack.pop() {
        seen += 1;
        if depth > 64 || seen > 100_000 {
            break;
        }
        let Some(nd) = nodes.get(i as usize) else { continue };
        if let Some(m) = nd["mesh"].as_u64().and_then(|m| meshes.get(m as usize)) {
            total += mesh_tris(m);
        }
        stack.extend(
            nd["children"]
                .as_array()
                .into_iter()
                .flatten()
                .filter_map(|v| v.as_u64())
                .map(|c| (c, depth + 1)),
        );
    }
    total
}

/// A folder and id from a name: lower case letters, digits and dashes (any other letter counts as a gap here).
pub fn slug(name: &str) -> String {
    let mut s = String::new();
    for c in name.to_lowercase().chars() {
        if c.is_ascii_lowercase() || c.is_ascii_digit() {
            s.push(c);
        } else if !s.ends_with('-') {
            s.push('-');
        }
    }
    let t: String = s.trim_matches('-').chars().take(40).collect();
    let t = t.trim_end_matches('-').to_string();
    if t.is_empty() {
        "model".into()
    } else {
        t
    }
}

pub struct Project {
    root: PathBuf,
}

impl Project {
    /// Makes a Project over the given project folder; nothing is read until asked.
    pub fn new(root: PathBuf) -> Project {
        Project { root }
    }
    /// The folder every model lives in: assets/models/ in the project.
    pub fn models(&self) -> PathBuf {
        self.root.join("assets").join("models")
    }
    /// The folder uploaded files wait in until the model is added.
    fn incoming(&self) -> PathBuf {
        self.root.join("incoming")
    }
    /// The library file the studio reads: library.json in the models folder.
    fn lib_file(&self) -> PathBuf {
        self.models().join("library.json")
    }
    /// The file that lists the Bin's models and when each went in.
    fn bin_file(&self) -> PathBuf {
        self.root.join("bin.json")
    }

    /// Reads a JSON file: None when it is missing, a refusal when it is not JSON.
    fn read(f: &Path) -> Result<Option<Value>, Fail> {
        match std::fs::read(f) {
            Ok(b) => serde_json::from_slice(&b)
                .map(Some)
                .map_err(|e| Fail(500, format!("{} cannot be read: {e}", f.display()))),
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(None),
            Err(e) => Err(io(e)),
        }
    }
    /// Writes a JSON file through a temporary file renamed into place, so a crash never leaves half a file.
    fn write(f: &Path, v: &Value) -> Result<(), Fail> {
        let tmp = f.with_extension(format!("{}.tmp", std::process::id()));
        let mut text = serde_json::to_string_pretty(v).map_err(|e| Fail(500, e.to_string()))?;
        text.push('\n');
        std::fs::write(&tmp, text).map_err(io)?;
        std::fs::rename(&tmp, f).map_err(io)
    }

    /// Returns the library, or the built-in empty one when the file is missing or has no items.
    pub fn library(&self) -> Value {
        self.library_to_change()
            .unwrap_or_else(|_| serde_json::from_str(crate::serve::EMPTY_LIBRARY).expect("the built-in empty library"))
    }
    /// Returns the library to change and write back: the built-in empty one only when there is no file yet. A file
    /// that cannot be read (damaged, locked, or with no list of items) is refused rather than taken as empty, so a
    /// change never writes an empty library over the person's own models.
    fn library_to_change(&self) -> Result<Value, Fail> {
        match Self::read(&self.lib_file())? {
            None => Ok(serde_json::from_str(crate::serve::EMPTY_LIBRARY).expect("the built-in empty library")),
            Some(l) if l["items"].is_array() => Ok(l),
            Some(_) => fail(
                500,
                "library.json has no list of models: it is left as it is (open the project folder to mend or restore it)",
            ),
        }
    }
    /// Returns the Bin's list of model ids and when each went in.
    fn bin(&self) -> Result<serde_json::Map<String, Value>, Fail> {
        Ok(Self::read(&self.bin_file())?
            .and_then(|v| v.as_object().cloned())
            .unwrap_or_default())
    }

    /// Keeps one uploaded file until add() takes it (or the next upload replaces it).
    pub fn upload(&self, slot: &str, b: &[u8]) -> Result<Value, Fail> {
        if !SLOTS.contains(&slot) {
            return fail(400, "unknown file slot");
        }
        check_glb(b)?;
        std::fs::create_dir_all(self.incoming()).map_err(io)?;
        std::fs::write(self.incoming().join(format!("{KEY}-{slot}.glb")), b).map_err(io)?;
        Ok(json!({ "slot": slot, "bytes": b.len() }))
    }

    /// Adds the uploaded files as a new library entry.
    pub fn add(&self, name: &str, category: &str, kind: &str, slots: &[String], today: &str) -> Result<Value, Fail> {
        let name = name.split_whitespace().collect::<Vec<_>>().join(" ");
        let n = name.chars().count();
        if !(1..=60).contains(&n) || name.chars().any(|c| (c as u32) < 0x20 || c == '<' || c == '>') {
            return fail(400, "a name is 1 to 60 characters, with no < or >");
        }
        let mut lib = self.library_to_change()?;
        if !lib["categories"]
            .as_array()
            .into_iter()
            .flatten()
            .any(|c| c["id"] == category)
        {
            return fail(400, "pick one of the library's categories");
        }
        let kind = kind.trim().to_lowercase();
        if kind.len() > 30 || !kind.chars().all(|c| c.is_ascii_lowercase() || c == ' ') {
            return fail(400, "a kind is up to 30 letters, such as bird or house");
        }
        // only the files the page sent for this model (a file left from an earlier try that failed is not taken)
        let got: Vec<&str> = SLOTS
            .iter()
            .copied()
            .filter(|s| slots.iter().any(|x| x == s) && self.incoming().join(format!("{KEY}-{s}.glb")).is_file())
            .collect();
        if got.len() != SLOTS.len() {
            return fail(
                400,
                "every model needs all three files: the Original, PC and Phone versions",
            );
        }
        let mut tris = serde_json::Map::new();
        for s in SLOTS {
            tris.insert(
                s.into(),
                json!(glb_tris(
                    &std::fs::read(self.incoming().join(format!("{KEY}-{s}.glb"))).map_err(io)?
                )),
            );
        }
        let t = |s: &str| tris[s].as_u64().unwrap_or(0);
        if SLOTS.iter().any(|s| t(s) == 0) {
            return fail(400, "a model file draws no triangles the studio can count");
        }
        if t("pc") > t("original") || t("phone") > t("pc") {
            return Err(Fail(
                400,
                format!(
                    "each version must be no heavier than the one before it: Original {}, PC {}, Phone {} triangles",
                    t("original"),
                    t("pc"),
                    t("phone")
                ),
            ));
        }
        let items = lib["items"].as_array().cloned().unwrap_or_default();
        let base = slug(&name);
        let mut id = base.clone();
        let mut k = 2;
        while items.iter().any(|it| it["id"] == id.as_str()) || self.models().join(&id).exists() {
            id = format!("{base}-{k}");
            k += 1;
        }
        let file_of = |s: &str| match s {
            "original" => format!("{id}.glb"),
            other => format!("{id}.{other}.glb"),
        };
        let dir = self.models().join(&id);
        std::fs::create_dir(&dir).map_err(io)?;
        for s in &got {
            std::fs::rename(self.incoming().join(format!("{KEY}-{s}.glb")), dir.join(file_of(s))).map_err(io)?;
        }
        let mut versions = serde_json::Map::new();
        for s in &got {
            versions.insert(s.to_string(), json!(file_of(s)));
        }
        versions.insert("tris".into(), Value::Object(tris));
        let mut tags: Vec<String> = Vec::new();
        let mut tag = |t: String| {
            if !t.is_empty() && !tags.contains(&t) {
                tags.push(t)
            }
        };
        for w in name
            .to_lowercase()
            .split(|c: char| !(c.is_ascii_lowercase() || c.is_ascii_digit()))
        {
            tag(w.to_string());
        }
        tag(category.to_string());
        tag(kind.clone());
        for s in &got {
            tag(if *s == "original" {
                "original".into()
            } else {
                format!("{s} version")
            });
        }
        let mut item = json!({
            "id": id, "name": name, "category": category, "format": "gltf-2", "base": format!("/assets/models/{id}/"),
            "entry": file_of("original"), "files": got.iter().map(|s| file_of(s)).collect::<Vec<_>>(), "versions": versions,
            "tags": tags, "usedIn": [], "source": format!("added in the Amazing3D app {today}"),
        });
        if !kind.is_empty() {
            item["kind"] = json!(kind);
        }
        let mut list = items;
        list.push(item.clone());
        lib["items"] = Value::Array(list);
        Self::write(&self.lib_file(), &lib)?;
        for s in SLOTS {
            let _ = std::fs::remove_file(self.incoming().join(format!("{KEY}-{s}.glb")));
        }
        Ok(item)
    }

    /// Finds one model of the library that is not in the Bin: its folder and its Original file's name.
    pub fn find(&self, id: &str) -> Result<(PathBuf, String), Fail> {
        if id.is_empty()
            || !id
                .chars()
                .all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || c == '-')
        {
            return fail(400, "unknown model");
        }
        if self.bin()?.contains_key(id) {
            return fail(409, "that model is in the Bin: restore it first");
        }
        let lib = self.library();
        let it = lib["items"]
            .as_array()
            .into_iter()
            .flatten()
            .find(|it| it["id"] == id)
            .ok_or(Fail(404, "unknown model".into()))?;
        let entry = it["entry"].as_str().unwrap_or("").to_string();
        let dir = self.models().join(id);
        if entry.is_empty() || entry.contains('/') || entry.contains('\\') || !dir.join(&entry).is_file() {
            return fail(404, "that model's files are not in this project");
        }
        Ok((dir, entry))
    }

    /// Keeps one art view (front, side or back) of a model as art/<view>.png in its folder.
    pub fn put_art(&self, id: &str, view: &str, b: &[u8]) -> Result<(), Fail> {
        if !crate::tools::VIEWS.contains(&view) {
            return fail(400, "an art view is front, side or back");
        }
        crate::tools::check_png(b).map_err(|e| Fail(400, e))?;
        let (dir, _) = self.find(id)?;
        std::fs::create_dir_all(dir.join("art")).map_err(io)?;
        let f = dir.join("art").join(format!("{view}.png"));
        let tmp = f.with_extension("png.tmp");
        std::fs::write(&tmp, b).map_err(io)?;
        std::fs::rename(&tmp, &f).map_err(io)
    }

    /// Saves a model's art settings (art/art.json): sideRight when its side view shows the character's right side.
    /// The other settings in the file are kept.
    pub fn put_art_settings(&self, id: &str, side_right: bool) -> Result<(), Fail> {
        self.put_art_setting(id, "sideRight", json!(side_right))
    }

    /// Saves a model's fit level (art/art.json "level"): lite, normal or realistic, the floor its match checks keep.
    pub fn put_art_level(&self, id: &str, level: &str) -> Result<(), Fail> {
        if crate::levels::level_bar(level).is_none() {
            return Err(Fail(
                400,
                format!("the fit level is lite, normal or realistic, not {level}"),
            ));
        }
        self.put_art_setting(id, "level", json!(level))
    }

    /// Sets one key of a model's art settings, keeping the rest of the file.
    fn put_art_setting(&self, id: &str, key: &str, value: Value) -> Result<(), Fail> {
        let (dir, _) = self.find(id)?;
        std::fs::create_dir_all(dir.join("art")).map_err(io)?;
        let mut a = crate::tools::art_settings(&dir);
        if !a.is_object() {
            a = json!({});
        }
        a[key] = value;
        Self::write(&dir.join("art").join("art.json"), &a)
    }

    /// Marks a model done (or not done) in library.json, with the date.
    pub fn set_done(&self, id: &str, done: bool, today: &str) -> Result<Value, Fail> {
        self.find(id)?;
        let mut lib = self.library_to_change()?;
        let items = lib["items"]
            .as_array_mut()
            .ok_or(Fail(500, "the library has no items".into()))?;
        let it = items
            .iter_mut()
            .find(|it| it["id"] == id)
            .ok_or(Fail(404, "unknown model".into()))?;
        if done {
            it["done"] = json!(today);
        } else if let Some(o) = it.as_object_mut() {
            o.remove("done");
        }
        let out = it.clone();
        Self::write(&self.lib_file(), &lib)?;
        Ok(out)
    }

    /// Returns the Bin's models with the days each has left, for the studio's Bin.
    pub fn bin_rows(&self, now: u64) -> Result<Value, Fail> {
        let rows: Vec<Value> = self
            .bin()?
            .iter()
            .map(|(id, r)| {
                let days = now.saturating_sub(r["at"].as_u64().unwrap_or(0)) / DAY;
                json!({ "id": id, "left": BIN_DAYS.saturating_sub(days), "emptied": days >= BIN_DAYS })
            })
            .collect();
        Ok(Value::Array(rows))
    }
    /// Puts one model of the library in the Bin, refusing an id the library does not have.
    pub fn bin_put(&self, id: &str, now: u64) -> Result<(), Fail> {
        if !self.library()["items"]
            .as_array()
            .into_iter()
            .flatten()
            .any(|it| it["id"] == id)
        {
            return fail(404, "there is no model with that id");
        }
        let mut bin = self.bin()?;
        if !bin.contains_key(id) {
            bin.insert(id.to_string(), json!({ "at": now }));
            Self::write(&self.bin_file(), &Value::Object(bin))?;
        }
        Ok(())
    }
    /// Takes one model out of the Bin back into the library, refusing one that is not in it.
    pub fn bin_restore(&self, id: &str, now: u64) -> Result<(), Fail> {
        let mut bin = self.bin()?;
        let Some(r) = bin.get(id) else {
            return fail(404, "that model is not in the bin");
        };
        if now.saturating_sub(r["at"].as_u64().unwrap_or(0)) >= BIN_DAYS * DAY {
            return fail(409, "over 30 days in the bin: it can no longer be restored");
        }
        bin.remove(id);
        Self::write(&self.bin_file(), &Value::Object(bin))
    }

    /// At start: models over 30 days in the bin lose their entry and their folder; stray uploads go.
    pub fn clean_up(&self, now: u64) -> Result<(), Fail> {
        let mut bin = self.bin()?;
        let old: Vec<String> = bin
            .iter()
            .filter(|(_, r)| now.saturating_sub(r["at"].as_u64().unwrap_or(0)) >= BIN_DAYS * DAY)
            .map(|(k, _)| k.clone())
            .collect();
        if !old.is_empty() {
            let mut lib = self.library_to_change()?;
            let mut items = lib["items"].as_array().cloned().unwrap_or_default();
            for id in &old {
                if let Some(at) = items.iter().position(|x| x["id"] == id.as_str()) {
                    let base = items[at]["base"].as_str().unwrap_or("").to_string();
                    let folder = base
                        .strip_prefix("/assets/models/")
                        .and_then(|r| r.strip_suffix('/'))
                        .filter(|f| {
                            !f.is_empty()
                                && f.bytes()
                                    .all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || c == b'-')
                        });
                    // only a folder no other entry uses
                    if let Some(f) = folder {
                        let prefix = format!("/assets/models/{f}/");
                        let shared = items
                            .iter()
                            .enumerate()
                            .any(|(i, x)| i != at && x["base"].as_str().unwrap_or("").starts_with(&prefix));
                        if !shared {
                            let _ = std::fs::remove_dir_all(self.models().join(f));
                        }
                    }
                    items.remove(at);
                }
                bin.remove(id);
            }
            lib["items"] = Value::Array(items);
            Self::write(&self.lib_file(), &lib)?;
            Self::write(&self.bin_file(), &Value::Object(bin))?;
        }
        let _ = std::fs::remove_dir_all(self.incoming());
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A .glb whose one mesh draws `tris` triangles (the JSON only: enough for the checks here).
    fn glb(tris: usize) -> Vec<u8> {
        let mut j = format!(r#"{{"asset":{{"version":"2.0"}},"scene":0,"scenes":[{{"nodes":[0]}}],"nodes":[{{"mesh":0}}],"meshes":[{{"primitives":[{{"attributes":{{"POSITION":0}}}}]}}],"accessors":[{{"count":{}}}]}}"#, tris * 3).into_bytes();
        while j.len() % 4 != 0 {
            j.push(b' ');
        }
        let len = 20 + j.len();
        let mut b = Vec::with_capacity(len);
        b.extend_from_slice(b"glTF");
        b.extend_from_slice(&2u32.to_le_bytes());
        b.extend_from_slice(&(len as u32).to_le_bytes());
        b.extend_from_slice(&(j.len() as u32).to_le_bytes());
        b.extend_from_slice(b"JSON");
        b.extend_from_slice(&j);
        b
    }

    fn tmp(name: &str) -> PathBuf {
        let d = std::env::temp_dir().join(format!("a3d-proj-{name}-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&d);
        std::fs::create_dir_all(d.join("assets").join("models")).unwrap();
        d
    }

    #[test]
    fn only_real_glb_files() {
        assert!(check_glb(&glb(64)).is_ok());
        assert_eq!(glb_tris(&glb(64)), 64);
        assert_eq!(glb_tris(b"glTF not json at all, no"), 0);
        assert!(check_glb(b"not a model at all, no").is_err());
        let mut short = glb(64);
        short.truncate(short.len() - 4);
        assert!(check_glb(&short).is_err());
        let mut v1 = glb(64);
        v1[4] = 1;
        assert!(check_glb(&v1).is_err());
        assert_eq!(slug("  Big Goose! 2 "), "big-goose-2");
        assert_eq!(slug("<>"), "model");
    }

    #[test]
    fn what_it_adds_is_ready_for_a_game() {
        let d = tmp("game");
        let p = Project::new(d.clone());
        let all: Vec<String> = SLOTS.iter().map(|s| s.to_string()).collect();
        for (name, cat) in [("Stone Well", "props"), ("Goose", "characters")] {
            p.upload("original", &glb(300)).ok().unwrap();
            p.upload("pc", &glb(200)).ok().unwrap();
            p.upload("phone", &glb(100)).ok().unwrap();
            p.add(name, cat, "test", &all, "2026-12-21").ok().unwrap();
        }
        let tool = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../tools/push-to-game.mjs");
        let out = std::process::Command::new("node")
            .arg(tool)
            .arg(d.join("assets").join("models"))
            .output()
            .expect("node runs the studio's own library check (app/tools/push-to-game.mjs)");
        let said = String::from_utf8_lossy(&out.stdout).to_string() + &String::from_utf8_lossy(&out.stderr);
        assert!(out.status.success(), "{said}");
        assert!(said.contains("push-to-game: ready"), "the check did not run: {said}");
        let _ = std::fs::remove_dir_all(&d);
    }

    #[test]
    fn a_library_that_cannot_be_read_is_never_written_over() {
        let d = tmp("damaged");
        let p = Project::new(d.clone());
        std::fs::create_dir_all(p.models()).unwrap();
        for bad in ["{ not json", r#"{"categories":[]}"#] {
            std::fs::write(p.lib_file(), bad).unwrap();
            p.upload("original", &glb(64)).ok().unwrap();
            p.upload("pc", &glb(48)).ok().unwrap();
            p.upload("phone", &glb(32)).ok().unwrap();
            let all: Vec<String> = SLOTS.iter().map(|s| s.to_string()).collect();
            assert!(p.add("Goose", "characters", "bird", &all, "2026-12-24").is_err());
            assert!(p.set_done("goose", true, "2026-12-24").is_err());
            assert_eq!(
                std::fs::read_to_string(p.lib_file()).unwrap(),
                bad,
                "the file is left as it was"
            );
        }
        let _ = std::fs::remove_dir_all(&d);
    }

    #[test]
    fn add_bin_restore_and_empty() {
        let d = tmp("add");
        let p = Project::new(d.clone());
        let all: Vec<String> = SLOTS.iter().map(|s| s.to_string()).collect();
        let orig = vec!["original".to_string()];
        assert!(
            p.add("Goose", "characters", "bird", &all, "2026-12-15").is_err(),
            "no Original yet"
        );
        p.upload("original", &glb(64)).ok().unwrap();
        p.upload("phone", &glb(32)).ok().unwrap();
        assert!(p.upload("../x", &glb(32)).is_err());
        assert!(
            p.add("Goose", "characters", "bird", &all, "2026-12-15").is_err(),
            "no PC version yet"
        );
        p.upload("pc", &glb(48)).ok().unwrap();
        assert!(p.add("Goose", "nope", "bird", &all, "2026-12-15").is_err());
        assert!(p.add("<b>", "characters", "bird", &all, "2026-12-15").is_err());
        let it = p.add("Goose", "characters", "bird", &all, "2026-12-15").ok().unwrap();
        assert_eq!(it["id"], "goose");
        assert_eq!(it["versions"]["phone"], "goose.phone.glb");
        assert!(d.join("assets/models/goose/goose.glb").is_file());
        p.upload("original", &glb(64)).ok().unwrap();
        p.upload("pc", &glb(48)).ok().unwrap();
        p.upload("phone", &glb(48)).ok().unwrap();
        assert!(
            p.add("Goose", "characters", "", &orig, "2026-12-15").is_err(),
            "files the page did not send this time are not taken"
        );
        let g2 = p.add("Goose", "characters", "", &all, "2026-12-15").ok().unwrap();
        assert_eq!(g2["id"], "goose-2");
        assert_eq!(g2["files"].as_array().unwrap().len(), 3);
        let day0 = 1_000_000_000_000u64;
        p.bin_put("goose", day0).ok().unwrap();
        assert!(p.bin_put("nobody", day0).is_err());
        assert_eq!(p.bin_rows(day0 + 3 * DAY).ok().unwrap()[0]["left"], 27);
        p.bin_restore("goose", day0 + DAY).ok().unwrap();
        p.bin_put("goose", day0).ok().unwrap();
        assert!(p.bin_restore("goose", day0 + 31 * DAY).is_err());
        p.clean_up(day0 + 31 * DAY).ok().unwrap();
        assert!(!d.join("assets/models/goose").exists());
        assert!(d.join("assets/models/goose-2").exists());
        assert_eq!(p.library()["items"].as_array().unwrap().len(), 1);
        let _ = std::fs::remove_dir_all(&d);
    }
}
