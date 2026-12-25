//! The a3d:// pages every Amazing3D window shows, served from the app's own files (no web server, no port, no network):
//! the bar (`/` and `/app/shell/`), the studio (`/amazing3d/`, from the active rules pack) and the person's project
//! (`/amazing3d/library.json`, `/assets/models/`, from the project folder in the app's data). The path rules match the
//! Harness Kit's Admin and the web edition (app/web/lib/studio.mjs): a fixed set of folders, plain file names, no "..".
//! Works with: lib.rs (registers the protocol), updates.rs (which rules pack is active).
//! Flow: lib.rs hands every a3d:// request to respond(), which finds the file with route() (or refuses), reads it and
//! answers with its type and the page's Content-Security-Policy.

use std::path::{Path, PathBuf};
use tauri::http::{Response, StatusCode};

/// The bar's policy: its own scripts, the app's IPC, the studio in a frame from the same origin.
const SHELL_CSP: &str = "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self' ipc: http://ipc.localhost; frame-src 'self'; font-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'";
/// The tier maker's own policy (tiers-worker.js runs off the page): it may run WebAssembly, which the bar may not, and
/// it may load nothing but the app's own scripts and connect to nothing at all.
const WORKER_CSP: &str = "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'";
/// The studio's policy (as the Harness Kit's), framed by the bar.
const STUDIO_CSP: &str = "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self'; font-src 'self'; frame-ancestors 'self'; base-uri 'none'; form-action 'none'";

/// The library answered when the project has none yet: the categories and no items, so the studio shows an empty shelf.
pub const EMPTY_LIBRARY: &str = r#"{"version":1,"categories":[{"id":"characters","name":"Characters","line":"People, creatures, birds and beasts."},{"id":"buildings","name":"Buildings","line":"Houses, shops, towers, walls and gates."},{"id":"devices","name":"Devices and machines","line":"Machines, carts, tools and contraptions."},{"id":"landscaping","name":"Landscaping","line":"Trees, bushes, rocks, grass and ground cover."},{"id":"props","name":"Props and gear","line":"Weapons, armour, furniture, signs and barrels."},{"id":"scenery","name":"Scenery sets","line":"Boards, rooms, paths and fence lines."}],"items":[]}"#;

/// The file types the studio may load from the rules pack, and the only top-level files it may load there.
const STUDIO_CODE: [&str; 9] = ["html", "js", "mjs", "css", "json", "txt", "png", "jpg", "webp"];
const STUDIO_TOP: [&str; 7] = [
    "project.mjs",
    "sculpt.mjs",
    "parts.mjs",
    "artaudit.mjs",
    "glb-bitmaps.js",
    "cues.js",
    "cues-data.js",
];
/// The file types a model's folder may serve.
const MODEL_TYPES: [&str; 12] = [
    "json", "glb", "gltf", "bin", "png", "jpg", "jpeg", "webp", "ogg", "mp3", "wav", "txt",
];

/// Returns a file name's extension in lower case, or an empty string.
fn ext(name: &str) -> String {
    name.rsplit_once('.')
        .map(|(_, e)| e.to_ascii_lowercase())
        .unwrap_or_default()
}

/// A plain file name: starts with a letter or digit, then letters, digits, dot, dash, underscore; never "..".
fn plain(name: &str, max: usize) -> bool {
    let b = name.as_bytes();
    !b.is_empty()
        && b.len() <= max
        && b[0].is_ascii_alphanumeric()
        && !name.contains("..")
        && b.iter()
            .all(|c| c.is_ascii_alphanumeric() || matches!(c, b'.' | b'-' | b'_'))
}

/// A folder name of a model: lower-case letters, digits and dashes.
fn folder(name: &str) -> bool {
    !name.is_empty()
        && name.len() <= 64
        && name
            .bytes()
            .all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || c == b'-')
}

pub enum Target {
    Shell(PathBuf),
    Studio(PathBuf),
    Library,
    /// The free shelf of outside models is not part of Amazing3D (HOW-TO-ADD.md): an empty catalogue, so the studio
    /// says 0.
    Shelf,
    Model(PathBuf),
}

/// Which file a path names, or None. `bundle` is the app's own files, `rules` the active amazing3d/ folder,
/// `project` the person's project folder.
pub fn route(path: &str, bundle: &Path, rules: &Path, project: &Path) -> Option<Target> {
    if path == "/" || path == "/index.html" {
        return Some(Target::Shell(bundle.join("shell").join("index.html")));
    }
    if let Some(f) = path.strip_prefix("/app/shell/") {
        let ok = plain(f, 80) && matches!(ext(f).as_str(), "js" | "css" | "svg");
        return ok.then(|| Target::Shell(bundle.join("shell").join(f)));
    }
    if path == "/amazing3d/library.json" {
        return Some(Target::Library);
    }
    if path == "/amazing3d/polyhaven.json" {
        return Some(Target::Shelf);
    }
    if path == "/amazing3d/" {
        return Some(Target::Studio(rules.join("studio").join("index.html")));
    }
    if let Some(rest) = path.strip_prefix("/amazing3d/") {
        let parts: Vec<&str> = rest.split('/').collect();
        let (dir, name) = match parts.as_slice() {
            [name] => (None, *name),
            [dir, name] if matches!(*dir, "studio" | "help" | "engine" | "ground") => (Some(*dir), *name),
            _ => return None,
        };
        if !plain(name, 80) || !STUDIO_CODE.contains(&ext(name).as_str()) {
            return None;
        }
        if dir.is_none() && !STUDIO_TOP.contains(&name) {
            return None;
        }
        return Some(Target::Studio(match dir {
            Some(d) => rules.join(d).join(name),
            None => rules.join(name),
        }));
    }
    if let Some(rest) = path.strip_prefix("/assets/models/") {
        let parts: Vec<&str> = rest.split('/').collect();
        let (dirs, name): (Vec<&str>, &str) = match parts.as_slice() {
            [a, name] => (vec![*a], *name),
            [a, b, name] => (vec![*a, *b], *name),
            _ => return None,
        };
        if !dirs.iter().all(|d| folder(d)) || !plain(name, 80) || !MODEL_TYPES.contains(&ext(name).as_str()) {
            return None;
        }
        let mut p = project.join("assets").join("models");
        for d in dirs {
            p = p.join(d);
        }
        return Some(Target::Model(p.join(name)));
    }
    None
}

/// Returns the Content-Type for a file by its extension.
fn mime(name: &str) -> &'static str {
    match ext(name).as_str() {
        "html" => "text/html; charset=utf-8",
        "js" | "mjs" => "text/javascript; charset=utf-8",
        "css" => "text/css; charset=utf-8",
        "json" => "application/json; charset=utf-8",
        "txt" | "md" => "text/plain; charset=utf-8",
        "svg" => "image/svg+xml",
        "png" => "image/png",
        "jpg" | "jpeg" => "image/jpeg",
        "webp" => "image/webp",
        "glb" => "model/gltf-binary",
        "gltf" => "model/gltf+json",
        "ogg" => "audio/ogg",
        "mp3" => "audio/mpeg",
        "wav" => "audio/wav",
        _ => "application/octet-stream",
    }
}

/// Builds one answer with its status, type, Content-Security-Policy and the headers every page carries.
fn answer(status: StatusCode, mime: &str, csp: &str, body: Vec<u8>) -> Response<Vec<u8>> {
    Response::builder()
        .status(status)
        .header("Content-Type", mime)
        .header("Content-Security-Policy", csp)
        .header("X-Content-Type-Options", "nosniff")
        .header("Referrer-Policy", "no-referrer")
        .header("Cache-Control", "no-cache")
        .body(body)
        .expect("a response from fixed parts")
}

/// A JSON answer to the studio (the Bin's calls).
pub fn json_answer(status: u16, body: &serde_json::Value) -> Response<Vec<u8>> {
    answer(
        StatusCode::from_u16(status).unwrap_or(StatusCode::INTERNAL_SERVER_ERROR),
        "application/json; charset=utf-8",
        STUDIO_CSP,
        body.to_string().into_bytes(),
    )
}

/// Answers one a3d:// request (GET only; the Bin's POST calls are answered in lib.rs).
pub fn respond(method: &str, path: &str, bundle: &Path, rules: &Path, project: &Path) -> Response<Vec<u8>> {
    let missing = || {
        answer(
            StatusCode::NOT_FOUND,
            "text/plain; charset=utf-8",
            SHELL_CSP,
            b"Not found".to_vec(),
        )
    };
    if method != "GET" && method != "HEAD" {
        return answer(
            StatusCode::METHOD_NOT_ALLOWED,
            "text/plain; charset=utf-8",
            SHELL_CSP,
            b"Method not allowed".to_vec(),
        );
    }
    match route(path, bundle, rules, project) {
        None => missing(),
        Some(Target::Library) => {
            let body = std::fs::read(project.join("assets").join("models").join("library.json"))
                .unwrap_or_else(|_| EMPTY_LIBRARY.as_bytes().to_vec());
            answer(StatusCode::OK, "application/json; charset=utf-8", STUDIO_CSP, body)
        }
        Some(Target::Shelf) => answer(
            StatusCode::OK,
            "application/json; charset=utf-8",
            STUDIO_CSP,
            br#"{"version":1,"items":[]}"#.to_vec(),
        ),
        Some(Target::Shell(f)) => match std::fs::read(&f) {
            Ok(b) => {
                let worker = f.file_name().is_some_and(|n| n == "tiers-worker.js");
                let policy = if worker { WORKER_CSP } else { SHELL_CSP };
                answer(StatusCode::OK, mime(&f.to_string_lossy()), policy, b)
            }
            Err(_) => missing(),
        },
        // A HEAD asks only whether the file is there: the studio asks it of every version of the piece it shows,
        // so it never reads (or sends) a model's bytes.
        Some(Target::Studio(f)) | Some(Target::Model(f)) if method == "HEAD" => {
            if f.is_file() {
                answer(StatusCode::OK, mime(&f.to_string_lossy()), STUDIO_CSP, Vec::new())
            } else {
                missing()
            }
        }
        Some(Target::Studio(f)) | Some(Target::Model(f)) => match std::fs::read(&f) {
            Ok(b) => answer(StatusCode::OK, mime(&f.to_string_lossy()), STUDIO_CSP, b),
            Err(_) => missing(),
        },
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn r(p: &str) -> Option<PathBuf> {
        match route(p, Path::new("/b"), Path::new("/r"), Path::new("/p"))? {
            Target::Shell(f) | Target::Studio(f) | Target::Model(f) => Some(f),
            Target::Library => Some(PathBuf::from("LIBRARY")),
            Target::Shelf => Some(PathBuf::from("SHELF")),
        }
    }

    #[test]
    fn serves_the_fixed_folders_only() {
        assert_eq!(r("/"), Some(PathBuf::from("/b/shell/index.html")));
        assert_eq!(r("/app/shell/shell.js"), Some(PathBuf::from("/b/shell/shell.js")));
        assert_eq!(r("/amazing3d/"), Some(PathBuf::from("/r/studio/index.html")));
        assert_eq!(
            r("/amazing3d/studio/studio.js"),
            Some(PathBuf::from("/r/studio/studio.js"))
        );
        assert_eq!(r("/amazing3d/glb-bitmaps.js"), Some(PathBuf::from("/r/glb-bitmaps.js")));
        assert_eq!(r("/amazing3d/library.json"), Some(PathBuf::from("LIBRARY")));
        assert_eq!(r("/amazing3d/polyhaven.json"), Some(PathBuf::from("SHELF")));
        assert_eq!(
            r("/assets/models/goose/goose.glb"),
            Some(PathBuf::from("/p/assets/models/goose/goose.glb"))
        );
        assert_eq!(
            r("/assets/models/goose/pc/goose.glb"),
            Some(PathBuf::from("/p/assets/models/goose/pc/goose.glb"))
        );
    }

    #[test]
    fn only_the_tier_maker_may_run_webassembly() {
        let bundle = Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");
        let policy = |p: &str| {
            let a = respond("GET", p, &bundle, Path::new("/r"), Path::new("/p"));
            assert_eq!(a.status(), 200, "{p}");
            a.headers()["content-security-policy"].to_str().unwrap().to_string()
        };
        assert_eq!(policy("/app/shell/tiers-worker.js"), WORKER_CSP);
        for p in ["/", "/app/shell/shell.js", "/app/shell/tiers.js"] {
            assert!(!policy(p).contains("wasm"), "{p}");
        }
    }

    #[test]
    fn a_head_says_whether_a_model_is_there_without_its_bytes() {
        let project = std::env::temp_dir().join(format!("a3d-head-{}", std::process::id()));
        let dir = project.join("assets/models/goose");
        std::fs::create_dir_all(&dir).unwrap();
        std::fs::write(dir.join("goose.glb"), vec![7u8; 4096]).unwrap();
        let ask = |m: &str, p: &str| respond(m, p, Path::new("/b"), Path::new("/r"), &project);
        let head = ask("HEAD", "/assets/models/goose/goose.glb");
        assert_eq!(head.status(), 200);
        assert!(head.body().is_empty());
        assert_eq!(ask("GET", "/assets/models/goose/goose.glb").body().len(), 4096);
        assert_eq!(ask("HEAD", "/assets/models/goose/goose.phone.glb").status(), 404);
        std::fs::remove_dir_all(&project).unwrap();
    }

    /// The addresses a studio file loads: its imports, and the scripts and styles a page names (the app answers the
    /// two catalogues, .json, itself).
    fn loads(text: &str) -> Vec<String> {
        let mut found = Vec::new();
        for (before, end) in [("from '", '\''), ("import '", '\''), ("src=\"", '"'), ("href=\"", '"')] {
            for part in text.split(before).skip(1) {
                let to = part.split(end).next().unwrap_or_default();
                if to.starts_with("/amazing3d/") || to.starts_with("./") || to.starts_with("../") {
                    found.push(to.to_string());
                }
            }
        }
        found
    }

    #[test]
    fn serves_every_file_the_studio_loads() {
        let pack = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../amazing3d");
        let base = tauri::Url::parse("http://a3d.localhost/amazing3d/").unwrap();
        let mut todo = vec![base.clone()];
        let mut seen = std::collections::HashSet::new();
        while let Some(url) = todo.pop() {
            if !seen.insert(url.path().to_string()) || url.path().ends_with(".json") {
                continue;
            }
            let Some(Target::Studio(file)) = route(url.path(), Path::new("/b"), &pack, Path::new("/p")) else {
                panic!("{} must be served", url.path());
            };
            let text = String::from_utf8_lossy(&std::fs::read(&file).unwrap()).into_owned();
            if !file.to_string_lossy().ends_with(".min.js") {
                todo.extend(loads(&text).iter().map(|to| url.join(to).unwrap()));
            }
        }
        assert!(
            seen.contains("/amazing3d/sculpt.mjs"),
            "the walk reads the studio's imports"
        );
    }

    #[test]
    fn refuses_everything_else() {
        for p in [
            "/amazing3d/../keys/update.pub",
            "/amazing3d/rules.json",
            "/amazing3d/studio/../../x.js",
            "/amazing3d/selfrun/x.js",
            "/amazing3d/studio/.hidden.js",
            "/amazing3d/studio/x.exe",
            "/assets/models/../x.glb",
            "/assets/models/Goose/x.glb",
            "/assets/models/a/b/c/x.glb",
            "/assets/models/a/x.exe",
            "/app/shell/../keys/update.pub",
            "/app/shell/index.html",
            "/keys/update.pub",
            "/bundle/VERSION.json",
            "/amazing3d/studio/a..b.js",
        ] {
            assert!(r(p).is_none(), "{p} must be refused");
        }
    }
}
