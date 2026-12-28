//! Amazing3D desktop: the studio as an app installed for one person, which runs with no internet. Updates to the app
//! and the rules pack are shown with their notes and installed only on the person's Install now; a weekly security
//! scan makes an update that fixes a known vulnerability a required one.
//!
//! Every window shows a3d://localhost/ (serve.rs): the bar (app/shell/) above the studio, all from files inside the
//! app or the person's own project folder, so nothing needs a network. The network is used only to look for updates
//! (daily, or on Check now) and for the security scan (weekly, or on Scan now), both switchable off, and only to the
//! fixed addresses in updates.rs and tauri.conf.json. Nothing installs without the person's Install now.
//! Works with: serve.rs, updates.rs, app/shell/shell.js (the commands below), capabilities/shell.json.
//! Flow: run() starts Tauri: setup() makes the data folders, empties the Bin of expired models, tidies what old runs
//! left, reopens the remembered windows and starts the timer; the bar's commands below answer through state_of(); the
//! timer runs the daily check and weekly scan when switched on.

mod ai;
mod learn;
mod levels;
mod person;
mod project;
mod screens;
mod serve;
mod shape;
mod tools;
mod updates;

use serde_json::{json, Value};
use std::sync::atomic::{AtomicBool, AtomicU32, Ordering};
use tauri::webview::NewWindowResponse;
use tauri::{AppHandle, Manager, WebviewUrl, WebviewWindowBuilder};
use tauri_plugin_opener::OpenerExt;
use tauri_plugin_updater::UpdaterExt;
use updates::{Item, Paths};

/// How often the timer wakes, and how often the weekly scan runs.
const HOUR_MS: u64 = 60 * 60 * 1000;
const WEEK_MS: u64 = 7 * updates::DAY_MS;

struct App {
    paths: Paths,
    next_window: AtomicU32,
    /// One install at a time.
    busy: AtomicBool,
    /// One model-tools job (setting up, or a model's checks) at a time.
    tools_busy: AtomicBool,
    /// The studio's Bin calls carry this as their bearer token (made at start, never saved).
    bin_token: String,
}

/// Holds a busy flag while its job runs and clears it however the job ends.
struct Busy<'a>(&'a AtomicBool);
impl<'a> Busy<'a> {
    /// Takes the install flag, or refuses when another install is already running.
    fn take(flag: &'a AtomicBool) -> Result<Self, String> {
        Self::take_for(flag, "an install is already running")
    }
    /// Takes the model-tools flag, or refuses when another model-tools job runs, in this window or another. Practice
    /// gives way: it is ended first, so a button never waits for it.
    fn tools(flag: &'a AtomicBool) -> Result<Self, String> {
        learn::give_way(flag);
        Self::take_for(
            flag,
            "the model tools are busy with another job (a setup, checks, Rig it, Paint it or a shape): wait for it to end",
        )
    }
    /// Takes a flag, or refuses with the words given.
    fn take_for(flag: &'a AtomicBool, refused: &str) -> Result<Self, String> {
        flag.compare_exchange(false, true, Ordering::SeqCst, Ordering::SeqCst)
            .map(|_| Busy(flag))
            .map_err(|_| refused.to_string())
    }
}
impl Drop for Busy<'_> {
    /// Clears the install flag when the guard goes out of scope, however the install ended.
    fn drop(&mut self) {
        self.0.store(false, Ordering::SeqCst);
    }
}

/// The User-Agent every outside request carries: the app's name and version.
fn ua(app: &AppHandle) -> String {
    format!("Amazing3D-desktop/{}", app.package_info().version)
}

/// Returns everything the bar shows: versions, the last check's updates, the last scan, the switches, the Bin and the
/// library.
fn state_of(app: &AppHandle) -> Value {
    let a = app.state::<App>();
    let s = a.paths.settings();
    let lib = project::Project::new(a.paths.project()).library();
    json!({
        "edition": "desktop",
        "version": app.package_info().version.to_string(),
        "rules": a.paths.active_rules().0,
        "settings": { "autoCheck": s["autoCheck"] != false, "autoScan": s["autoScan"] != false, "lastCheck": s["lastCheck"] },
        "updates": current_check(a.paths.read("updates.json"), &app.package_info().version.to_string(), &a.paths.active_rules().0),
        "scan": a.paths.read("scan.json"),
        "rollback": null,
        "rulesRollback": updates::rules_rollback_target(&a.paths),
        "models": {
            "folder": a.paths.project().to_string_lossy(),
            "categories": lib["categories"].as_array().into_iter().flatten().map(|c| json!({ "id": c["id"], "name": c["name"] })).collect::<Vec<_>>(),
            "count": lib["items"].as_array().map(|i| i.len()).unwrap_or(0),
            "items": lib["items"].as_array().into_iter().flatten().map(|it| json!({ "id": it["id"], "name": it["name"], "done": it["done"] })).collect::<Vec<_>>(),
        },
    })
}

/// The last check, without what it found for a version no longer installed (after an update, the old list would offer
/// the version now running).
fn current_check(mut u: Value, app_version: &str, rules: &str) -> Value {
    if let Some(items) = u.get_mut("items").and_then(|i| i.as_array_mut()) {
        // an item that failed has no installed version: it stays, with its error
        items.retain(|i| {
            i["installed"].is_null()
                || match i["id"].as_str() {
                    Some("app") => i["installed"] == app_version,
                    Some("rules") => i["installed"] == rules,
                    _ => true,
                }
        });
    }
    u
}

/// The app's own update, through Tauri's updater, with its notes checked against the app key.
async fn check_app(app: &AppHandle) -> Item {
    let installed = app.package_info().version.to_string();
    let mut it = Item {
        id: "app".into(),
        name: "Amazing3D desktop app".into(),
        installed: Some(installed),
        ..Default::default()
    };
    let r: Result<(), String> = async {
        let found = app
            .updater_builder()
            .timeout(std::time::Duration::from_secs(updates::ASK_SECONDS))
            .build()
            .map_err(|e| e.to_string())?
            .check()
            .await
            .map_err(|e| e.to_string())?;
        let Some(u) = found else {
            it.latest = it.installed.clone();
            return Ok(());
        };
        let key = app.state::<App>().paths.key("update")?;
        let notes = u.raw_json["notes"].as_str().unwrap_or("");
        let sig = u.raw_json["notes_sig"].as_str().unwrap_or("");
        it.notes = Some(updates::check_notes(notes, sig, &u.version, &key)?);
        // the installer must come from that version's own release, so an old signed installer cannot pose as new
        let want = format!(
            "https://github.com/{}/releases/download/app-v{}/",
            updates::REPO,
            u.version
        );
        if !u.download_url.as_str().starts_with(&want) {
            return Err("the update points somewhere other than its own release".into());
        }
        it.latest = Some(u.version.clone());
        it.newer = true;
        Ok(())
    }
    .await;
    if let Err(e) = r {
        it.error = Some(e);
    }
    it
}

/// The bar's first call on load: the app's whole state.
#[tauri::command]
fn app_state(app: AppHandle) -> Value {
    state_of(&app)
}

/// Check now: looks for a newer app and rules pack, keeps the answers and returns the new state.
#[tauri::command]
async fn updates_check(app: AppHandle) -> Result<Value, String> {
    let a = check_app(&app).await;
    let r = updates::check_rules(&app.state::<App>().paths, &ua(&app)).await;
    updates::finish(&app.state::<App>().paths, vec![a, r]);
    Ok(state_of(&app))
}

/// Later: puts the offer of one version aside until tomorrow and returns the new state.
#[tauri::command]
fn updates_later(app: AppHandle, id: String, version: String) -> Result<Value, String> {
    updates::later(&app.state::<App>().paths, &id, &version)?;
    Ok(state_of(&app))
}

/// Install now, for one update the person confirmed: the rules pack is checked and swapped in place; the app is checked
/// again, then downloaded, its signature checked by Tauri, installed and restarted.
#[tauri::command]
async fn updates_install(app: AppHandle, id: String, version: String) -> Result<Value, String> {
    let a = app.state::<App>();
    let _guard = Busy::take(&a.busy)?;
    match id.as_str() {
        "rules" => {
            updates::install_rules(&a.paths, &version, &ua(&app)).await?;
            Ok(json!({ "installed": version, "restart": false }))
        }
        "app" => {
            // check again here: the version must still be the newest, signed, from its own release
            let it = check_app(&app).await;
            if let Some(e) = it.error {
                return Err(e);
            }
            if !it.newer || it.latest.as_deref() != Some(version.as_str()) {
                return Err("that version is not the newest, or not newer than this one".into());
            }
            let u = app
                .updater_builder()
                .timeout(std::time::Duration::from_secs(updates::FETCH_SECONDS))
                .build()
                .map_err(|e| e.to_string())?
                .check()
                .await
                .map_err(|e| e.to_string())?
                .ok_or("the update is no longer offered")?;
            if u.version != version {
                return Err("the update changed while it was being installed: try again".into());
            }
            // Tauri checks the installer's signature against the built-in key before it runs anything
            u.download_and_install(|_, _| {}, || {})
                .await
                .map_err(|e| format!("not installed: {e}"))?;
            app.restart();
        }
        _ => Err("unknown update".into()),
    }
}

/// Scan now: runs the security scan, then the update check, so a required update shows at once.
#[tauri::command]
async fn security_scan(app: AppHandle) -> Result<Value, String> {
    updates::scan(&app.state::<App>().paths, &ua(&app)).await;
    updates_check(app).await
}

/// Saves the daily check and weekly scan switches and returns the new state.
#[tauri::command]
fn settings_set(app: AppHandle, auto_check: bool, auto_scan: bool) -> Result<Value, String> {
    app.state::<App>().paths.change_settings(|s| {
        s["autoCheck"] = json!(auto_check);
        s["autoScan"] = json!(auto_scan);
    })?;
    Ok(state_of(&app))
}

/// The AI window's state: provider, addresses, models and which secrets are saved (never a secret itself).
#[tauri::command]
async fn ai_state(app: AppHandle) -> Result<Value, String> {
    let paths = app.state::<App>().paths.clone();
    tokio::task::spawn_blocking(move || ai::state(&paths))
        .await
        .map_err(|e| e.to_string())
}

/// Saves the AI provider, its address and model and the other-computers switch.
#[tauri::command]
fn ai_save(app: AppHandle, provider: String, address: String, model: String, other: bool) -> Result<(), String> {
    ai::save(&app.state::<App>().paths, &provider, &address, &model, other)
}

/// Keeps a provider's key or token in the computer's protected store; an empty one removes it.
#[tauri::command]
async fn ai_secret(provider: String, secret: String) -> Result<(), String> {
    tokio::task::spawn_blocking(move || ai::set_secret(&provider, &secret))
        .await
        .map_err(|e| e.to_string())?
}

/// Try it: the provider's models, and whether it is running, wants a token or has no model.
#[tauri::command]
async fn ai_try(app: AppHandle) -> Result<Value, String> {
    let paths = app.state::<App>().paths.clone();
    let u = tokio::task::spawn_blocking(move || ai::using(&paths))
        .await
        .map_err(|e| e.to_string())?;
    Ok(ai::try_it(u).await)
}

/// Ask: one question, with an optional picture and form, to the provider in use.
#[tauri::command]
async fn ai_ask(app: AppHandle, question: ai::Question) -> Result<Value, String> {
    let paths = app.state::<App>().paths.clone();
    let u = tokio::task::spawn_blocking(move || ai::using(&paths))
        .await
        .map_err(|e| e.to_string())?;
    ai::ask(u, question).await
}

/// One model file for the Add model form, sent as raw bytes with its slot (original, pc or phone) in a header.
#[tauri::command]
fn models_upload(app: AppHandle, request: tauri::ipc::Request<'_>) -> Result<Value, String> {
    let tauri::ipc::InvokeBody::Raw(bytes) = request.body() else {
        return Err("send the model file as bytes".into());
    };
    let slot = request
        .headers()
        .get("a3d-slot")
        .and_then(|v| v.to_str().ok())
        .unwrap_or("");
    project::Project::new(app.state::<App>().paths.project())
        .upload(slot, bytes)
        .map_err(|e| e.1)
}

/// Adds the model whose versions were uploaded to the library, with the given name, category and kind, and returns the
/// state with the new model named.
#[tauri::command]
fn models_add(
    app: AppHandle,
    name: String,
    category: String,
    kind: String,
    slots: Vec<String>,
) -> Result<Value, String> {
    let today = updates::iso(updates::now_ms())[..10].to_string();
    let it = project::Project::new(app.state::<App>().paths.project())
        .add(&name, &category, &kind, &slots, &today)
        .map_err(|e| e.1)?;
    let mut st = state_of(&app);
    st["added"] = json!({ "id": it["id"], "name": it["name"] });
    Ok(st)
}

/// The model tools for this app: its manifest and locks, the environment under the data folder, and the checks the
/// app carries.
fn tools_of(a: &App) -> tools::Tools {
    let chosen = a.paths.settings()["toolsDir"]
        .as_str()
        .map(std::path::PathBuf::from)
        .filter(|p| p.is_absolute());
    tools::Tools {
        dir: chosen.unwrap_or_else(|| a.paths.data.join("model-tools")),
        kit: a.paths.bundle.join("model-tools"),
        rules: a.paths.bundle.clone(),
    }
}

/// Model checks' state: whether the model tools are set up, and the checks they run.
#[tauri::command]
fn tools_status(app: AppHandle) -> Value {
    tools_of(&app.state::<App>()).status()
}

/// Set up: makes the model tools' environment from a Python 3.13 (the named one, else one found), installing only the
/// locked, hash-checked packages. Takes minutes; one model-tools job at a time.
#[tauri::command]
async fn tools_setup(app: AppHandle, python: Option<String>, folder: Option<String>) -> Result<Value, String> {
    let h = app.clone();
    tauri::async_runtime::spawn_blocking(move || {
        let a = h.state::<App>();
        let _guard = Busy::tools(&a.tools_busy)?;
        let before = tools_of(&a);
        let Some(dir) = folder.as_deref().filter(|f| !f.trim().is_empty()) else {
            return before.setup(python.as_deref());
        };
        // a folder the user picked: the tools go in our own folder inside it, kept in the settings for every later run
        let dir = tools::chosen_dir(dir)?;
        // the same folder, however it is typed (D:\Tools or d:\tools): set up again where they are
        if tools::same_folder(&dir, &before.dir) {
            return before.setup(python.as_deref());
        }
        if tools::inside(&dir, &before.dir) {
            return Err("pick a folder outside the model tools' own folder".into());
        }
        let after = tools::Tools {
            dir: dir.clone(),
            ..before.clone()
        };
        after.setup(python.as_deref())?;
        // kept only once the tools work there, so a failed setup leaves the old ones in use
        a.paths
            .change_settings(|s| s["toolsDir"] = json!(dir.display().to_string()))?;
        // the old place held only our own tools (its state file says so): it goes, so they are not kept twice
        if !tools::same_folder(&before.dir, &after.dir) && before.dir.join("state.json").is_file() {
            let _ = std::fs::remove_dir_all(&before.dir);
        }
        Ok(tools_of(&a).status())
    })
    .await
    .map_err(|e| e.to_string())?
}

/// One art view of a model, sent as raw bytes with the model's id and the view in headers.
#[tauri::command]
fn model_art(app: AppHandle, request: tauri::ipc::Request<'_>) -> Result<Value, String> {
    let tauri::ipc::InvokeBody::Raw(bytes) = request.body() else {
        return Err("send the picture as bytes".into());
    };
    let h = |k: &str| {
        request
            .headers()
            .get(k)
            .and_then(|v| v.to_str().ok())
            .unwrap_or("")
            .to_string()
    };
    let (id, view) = (h("a3d-model"), h("a3d-view"));
    let p = project::Project::new(app.state::<App>().paths.project());
    p.put_art(&id, &view, bytes).map_err(|e| e.1)?;
    checks_get(app, id)
}

/// Saves which way the model's side view faces, and returns its check results (now stale if they used the side).
#[tauri::command]
fn model_art_side(app: AppHandle, id: String, side_right: bool) -> Result<Value, String> {
    project::Project::new(app.state::<App>().paths.project())
        .put_art_settings(&id, side_right)
        .map_err(|e| e.1)?;
    checks_get(app, id)
}

/// Saves the model's fit level (lite, normal or realistic), and returns its check results (stale until run again).
#[tauri::command]
fn model_art_level(app: AppHandle, id: String, level: String) -> Result<Value, String> {
    project::Project::new(app.state::<App>().paths.project())
        .put_art_level(&id, &level)
        .map_err(|e| e.1)?;
    checks_get(app, id)
}

/// A model's last check results, with whether they still match its files and whether it may be marked done.
#[tauri::command]
fn checks_get(app: AppHandle, id: String) -> Result<Value, String> {
    let (dir, _) = project::Project::new(app.state::<App>().paths.project())
        .find(&id)
        .map_err(|e| e.1)?;
    Ok(results_of(&dir))
}

/// Accept a fault: keeps the owner's written reason for one check's fault (or takes it back with no reason), so Mark
/// done can count it.
#[tauri::command]
fn checks_accept(app: AppHandle, id: String, check: String, reason: Option<String>) -> Result<Value, String> {
    let (dir, _) = project::Project::new(app.state::<App>().paths.project())
        .find(&id)
        .map_err(|e| e.1)?;
    tools::accept(&dir, &check, reason.as_deref(), &updates::iso(updates::now_ms()))?;
    Ok(results_of(&dir))
}

/// One model's results as the Checks panel shows them: the review, the side setting and which art views it has.
fn results_of(dir: &std::path::Path) -> Value {
    let mut r = tools::review(dir);
    r["sideRight"] = json!(tools::art_settings(dir)["sideRight"] == true);
    r["level"] = json!(levels::level_of(dir));
    r["art"] = json!(tools::VIEWS
        .iter()
        .filter(|v| dir.join("art").join(format!("{v}.png")).is_file())
        .collect::<Vec<_>>());
    r
}

/// Run checks: runs every check on one model with the model tools; one model-tools job at a time.
#[tauri::command]
async fn checks_run(app: AppHandle, id: String) -> Result<Value, String> {
    let h = app.clone();
    let i = id.clone();
    tauri::async_runtime::spawn_blocking(move || {
        let a = h.state::<App>();
        let _guard = Busy::tools(&a.tools_busy)?;
        let (dir, entry) = project::Project::new(a.paths.project()).find(&i).map_err(|e| e.1)?;
        tools_of(&a).run(&dir, &entry)
    })
    .await
    .map_err(|e| e.to_string())??;
    checks_get(app, id)
}

/// Rig it: gives the model sent as raw bytes a skeleton with the model tools; one model-tools job at a time.
#[tauri::command]
async fn model_rig(app: AppHandle, request: tauri::ipc::Request<'_>) -> Result<Value, String> {
    let tauri::ipc::InvokeBody::Raw(bytes) = request.body() else {
        return Err("send the model file as bytes".into());
    };
    let bytes = bytes.clone();
    project::check_glb(&bytes).map_err(|e| e.1)?;
    tauri::async_runtime::spawn_blocking(move || {
        let a = app.state::<App>();
        let _guard = Busy::tools(&a.tools_busy)?;
        let r = tools_of(&a).rig(&bytes);
        learn::of(&a).note("Rig it", "rigged", &r);
        r
    })
    .await
    .map_err(|e| e.to_string())?
}

/// One result of the last rig (the rigged model or one of its pictures), as raw bytes.
#[tauri::command]
fn rig_file(app: AppHandle, name: String) -> Result<tauri::ipc::Response, String> {
    let a = app.state::<App>();
    let read = tools_of(&a).rig_file(&name);
    learn::of(&a)
        .handed("Rig it", name == "rigged.glb", read)
        .map(tauri::ipc::Response::new)
}

/// One art view for the next painting, sent as raw bytes with the view in a header.
#[tauri::command]
fn paint_art(app: AppHandle, request: tauri::ipc::Request<'_>) -> Result<(), String> {
    let tauri::ipc::InvokeBody::Raw(bytes) = request.body() else {
        return Err("send the picture as bytes".into());
    };
    let view = request.headers().get("a3d-view").and_then(|v| v.to_str().ok());
    let a = app.state::<App>();
    let _guard = Busy::tools(&a.tools_busy)?;
    tools_of(&a).put_paint_art(view.unwrap_or(""), bytes)
}

/// Paint it: paints the model sent as raw bytes from the three views sent before; one model-tools job at a time.
#[tauri::command]
async fn model_paint(app: AppHandle, request: tauri::ipc::Request<'_>) -> Result<Value, String> {
    let tauri::ipc::InvokeBody::Raw(bytes) = request.body() else {
        return Err("send the model file as bytes".into());
    };
    let bytes = bytes.clone();
    project::check_glb(&bytes).map_err(|e| e.1)?;
    tauri::async_runtime::spawn_blocking(move || {
        let a = app.state::<App>();
        let _guard = Busy::tools(&a.tools_busy)?;
        let r = tools_of(&a).paint(&bytes);
        learn::of(&a).note("Paint it", "painted", &r);
        r
    })
    .await
    .map_err(|e| e.to_string())?
}

/// One result of the last painting (the painted model or one of its pictures), as raw bytes.
#[tauri::command]
fn paint_file(app: AppHandle, name: String) -> Result<tauri::ipc::Response, String> {
    let a = app.state::<App>();
    let read = tools_of(&a).paint_file(&name);
    learn::of(&a)
        .handed("Paint it", name == "painted.glb", read)
        .map(tauri::ipc::Response::new)
}

/// The shape tools for this app: in the folder the person picked for them, else under the data folder.
fn shape_of(a: &App) -> shape::Shape {
    let chosen = a.paths.settings()["shapeDir"]
        .as_str()
        .map(std::path::PathBuf::from)
        .filter(|p| p.is_absolute());
    shape::Shape {
        dir: chosen.unwrap_or_else(|| a.paths.data.join("shape-tools")),
        tools: tools_of(a),
    }
}

/// Make the model's state: whether this computer can make shapes, whether the tools are there, how far a job is.
#[tauri::command]
async fn shape_status(app: AppHandle) -> Result<Value, String> {
    tauri::async_runtime::spawn_blocking(move || shape_of(&app.state::<App>()).status())
        .await
        .map_err(|e| e.to_string())
}

/// Set up shape tools, in our own folder inside the one named if any; one model-tools job at a time.
#[tauri::command]
async fn shape_setup(app: AppHandle, folder: Option<String>) -> Result<Value, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let a = app.state::<App>();
        let _guard = Busy::tools(&a.tools_busy)?;
        let before = shape_of(&a);
        // a Stop pressed before this setup is not meant for it
        before.unstop();
        if let Some(f) = folder.as_deref().filter(|f| !f.trim().is_empty()) {
            let dir = tools::picked_folder(f)?.join(shape::OWN_FOLDER);
            if !tools::same_folder(&dir, &before.dir) {
                if before.begun() {
                    return Err(format!(
                        "shape tools are already in {}: delete that folder first to move them",
                        before.dir.display()
                    ));
                }
                // nothing was fetched there yet (a setup that stopped before its first download): it goes
                before.forget();
                // kept before the work starts, so a setup that was stopped goes on in the same folder
                a.paths
                    .change_settings(|s| s["shapeDir"] = json!(dir.display().to_string()))?;
            }
        }
        shape_of(&a).setup()
    })
    .await
    .map_err(|e| e.to_string())?
}

/// Checks shape tools an older app set up, fetching nothing, so an update does not ask for them to be set up again.
#[tauri::command]
async fn shape_recheck(app: AppHandle) -> Result<Value, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let a = app.state::<App>();
        let _guard = Busy::tools(&a.tools_busy)?;
        shape_of(&a).recheck()
    })
    .await
    .map_err(|e| e.to_string())?
}

/// One art view for the next shape, sent as raw bytes with the view in a header.
#[tauri::command]
fn shape_art(app: AppHandle, request: tauri::ipc::Request<'_>) -> Result<(), String> {
    let tauri::ipc::InvokeBody::Raw(bytes) = request.body() else {
        return Err("send the picture as bytes".into());
    };
    let view = request.headers().get("a3d-view").and_then(|v| v.to_str().ok());
    let a = app.state::<App>();
    let _guard = Busy::tools(&a.tools_busy)?;
    shape_of(&a).put_art(view.unwrap_or(""), bytes)
}

/// Make the model: makes a shape from the three views sent; one model-tools job at a time.
#[tauri::command]
async fn shape_make(app: AppHandle, height: f64) -> Result<Value, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let a = app.state::<App>();
        let _guard = Busy::tools(&a.tools_busy)?;
        let s = shape_of(&a);
        s.unstop();
        let r = s.make(height);
        learn::of(&a).note("Make the model", "made", &r);
        r
    })
    .await
    .map_err(|e| e.to_string())?
}

/// One result of the last shape (the model or one of its comparison pictures), as raw bytes.
#[tauri::command]
fn shape_file(app: AppHandle, name: String) -> Result<tauri::ipc::Response, String> {
    let a = app.state::<App>();
    let read = shape_of(&a).file(&name);
    learn::of(&a)
        .handed("Make the model", name == "shape.glb", read)
        .map(tauri::ipc::Response::new)
}

/// Stop: asks a running shape setup or shape to end.
#[tauri::command]
fn shape_stop(app: AppHandle) -> Result<(), String> {
    let a = app.state::<App>();
    if !a.tools_busy.load(Ordering::SeqCst) {
        return Err("nothing is running".into());
    }
    shape_of(&a).stop()
}

/// How far a running shape job is: only its progress line, so asking often costs nothing.
#[tauri::command]
fn shape_progress(app: AppHandle) -> String {
    shape_of(&app.state::<App>()).progress()
}

/// A Windows verbatim path (\\?\D:\...) as its ordinary form: the tools are handed these folders, and Windows does
/// not resolve ".." inside a verbatim path, so a kit script joining tools\..\specs could not open its own files.
/// A verbatim network path (\\?\UNC\server\share) becomes \\server\share; any other path is kept as it is.
fn plain_path(p: std::path::PathBuf) -> std::path::PathBuf {
    let s = p.to_string_lossy().into_owned();
    if let Some(rest) = s.strip_prefix(r"\\?\UNC\") {
        return std::path::PathBuf::from(format!(r"\\{rest}"));
    }
    match s.strip_prefix(r"\\?\") {
        Some(rest) if rest.as_bytes().get(1) == Some(&b':') => std::path::PathBuf::from(rest),
        _ => p,
    }
}

/// The person tools for this app, under the data folder.
fn person_of(a: &App) -> person::Person {
    person::Person {
        dir: a.paths.data.join("person-tools"),
        tools: tools_of(a),
    }
}

/// Make a person's state: whether people can be made here, whether the tools are there, how far a job is.
#[tauri::command]
async fn person_status(app: AppHandle) -> Result<Value, String> {
    tauri::async_runtime::spawn_blocking(move || person_of(&app.state::<App>()).status())
        .await
        .map_err(|e| e.to_string())
}

/// Set up person tools; one model-tools job at a time.
#[tauri::command]
async fn person_setup(app: AppHandle) -> Result<Value, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let a = app.state::<App>();
        let _guard = Busy::tools(&a.tools_busy)?;
        let p = person_of(&a);
        // a Stop pressed before this setup is not meant for it
        p.unstop();
        p.setup()
    })
    .await
    .map_err(|e| e.to_string())?
}

/// One picture for the next person (face or side), sent as raw bytes with its name in a header.
#[tauri::command]
fn person_art(app: AppHandle, request: tauri::ipc::Request<'_>) -> Result<(), String> {
    let tauri::ipc::InvokeBody::Raw(bytes) = request.body() else {
        return Err("send the picture as bytes".into());
    };
    let view = request.headers().get("a3d-view").and_then(|v| v.to_str().ok());
    let a = app.state::<App>();
    let _guard = Busy::tools(&a.tools_busy)?;
    person_of(&a).put_art(view.unwrap_or(""), bytes)
}

/// Make a person from the two pictures sent; one model-tools job at a time.
#[tauri::command]
async fn person_make(app: AppHandle, gender: String, age: u32, level: String, facing: String) -> Result<Value, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let a = app.state::<App>();
        let _guard = Busy::tools(&a.tools_busy)?;
        let p = person_of(&a);
        p.unstop();
        let r = p.make(&gender, age, &level, &facing);
        learn::of(&a).note("Make a person", "made", &r);
        r
    })
    .await
    .map_err(|e| e.to_string())?
}

/// One result of the last person (a version of it or the comparison picture), as raw bytes.
#[tauri::command]
fn person_file(app: AppHandle, name: String) -> Result<tauri::ipc::Response, String> {
    let a = app.state::<App>();
    let read = person_of(&a).file(&name);
    learn::of(&a)
        .handed("Make a person", name == "person.glb", read)
        .map(tauri::ipc::Response::new)
}

/// Stop: asks a running person setup or Make a person to end.
#[tauri::command]
fn person_stop(app: AppHandle) -> Result<(), String> {
    let a = app.state::<App>();
    if !a.tools_busy.load(Ordering::SeqCst) {
        return Err("nothing is running".into());
    }
    person_of(&a).stop()
}

/// How far a running person job is: only its progress line, so asking often costs nothing.
#[tauri::command]
fn person_progress(app: AppHandle) -> String {
    person_of(&app.state::<App>()).progress()
}

/// Mark done: only when the model's checks passed (or do not apply) on its files as they are now. Not done clears it.
#[tauri::command]
fn model_done(app: AppHandle, id: String, done: bool) -> Result<Value, String> {
    let p = project::Project::new(app.state::<App>().paths.project());
    if done {
        let (dir, _) = p.find(&id).map_err(|e| e.1)?;
        let r = tools::review(&dir);
        if r["clear"] != true {
            return Err(if r["current"] == true {
                "not every check passed: fix the model, or accept the fault with your reason, and run the checks again"
                    .into()
            } else {
                "run the checks on the model's files as they are now first".into()
            });
        }
    }
    let today = updates::iso(updates::now_ms())[..10].to_string();
    p.set_done(&id, done, &today).map_err(|e| e.1)
}

/// Opens the project folder (the models and library.json) in the system's file manager.
#[tauri::command]
fn project_open(app: AppHandle) -> Result<(), String> {
    let dir = app.state::<App>().paths.project();
    app.opener()
        .open_path(dir.to_string_lossy().to_string(), None::<&str>)
        .map_err(|e| e.to_string())
}

/// Goes back to the rules pack used before the last rules update, one install at a time.
#[tauri::command]
fn rules_rollback(app: AppHandle) -> Result<Value, String> {
    let a = app.state::<App>();
    let _guard = Busy::take(&a.busy)?;
    updates::rollback_rules(&a.paths)?;
    Ok(state_of(&app))
}

/// The studio's Bin, as the Harness Kit's Admin answers it: the session call hands back the app's Bin token, and every
/// other call must carry it as its bearer token.
fn bin(a: &App, path: &str, auth: &str, body: &[u8]) -> tauri::http::Response<Vec<u8>> {
    let p = project::Project::new(a.paths.project());
    if path == "/api/admin/amazing3d/bin/session" {
        return serve::json_answer(200, &json!({ "accessToken": a.bin_token }));
    }
    if auth != format!("Bearer {}", a.bin_token) {
        return serve::json_answer(401, &json!({ "message": "refresh the page" }));
    }
    let id = serde_json::from_slice::<Value>(body)
        .ok()
        .and_then(|b| b["id"].as_str().map(str::to_string))
        .unwrap_or_default();
    let now = updates::now_ms();
    let r = match path {
        "/api/admin/amazing3d/bin" => Ok(()),
        "/api/admin/amazing3d/bin/delete" => p.bin_put(&id, now),
        "/api/admin/amazing3d/bin/restore" => p.bin_restore(&id, now),
        _ => return serve::json_answer(404, &json!({ "message": "not found" })),
    };
    match r.and_then(|_| p.bin_rows(now)) {
        Ok(rows) => serve::json_answer(200, &json!({ "bin": rows })),
        Err(project::Fail(code, msg)) => serve::json_answer(code, &json!({ "message": msg })),
    }
}

/// A token nobody can guess, from the process's own random hash seeds.
fn fresh_token() -> String {
    use std::hash::{BuildHasher, Hasher};
    let mut out = String::new();
    for i in 0..4u64 {
        let mut h = std::collections::hash_map::RandomState::new().build_hasher();
        h.write_u64(updates::now_ms() ^ i);
        out.push_str(&format!("{:016x}", h.finish()));
    }
    updates::sha256(out.as_bytes())
}

/// The address every window opens: the app's own protocol, spelled as each system serves it.
fn shell_url() -> WebviewUrl {
    // Windows serves custom protocols as http://<name>.localhost; the others as <name>://localhost
    #[cfg(windows)]
    let u = "http://a3d.localhost/";
    #[cfg(not(windows))]
    let u = "a3d://localhost/";
    WebviewUrl::CustomProtocol(u.parse().expect("a fixed address"))
}

/// Whether the studio may open a window: only a blank one, which the studio fills itself (a pane or the 3D view popped
/// out to another screen). Tauri denies every new window unless told, so without this Pop out did nothing; any other
/// address stays denied, so no page can open a site in a window of the app.
fn popup_allowed(url: &tauri::Url) -> bool {
    url.as_str() == "about:blank"
}

/// Opens one Amazing3D window with the given label at the app's own address.
fn open_window(app: &AppHandle, label: &str) -> Result<(), String> {
    WebviewWindowBuilder::new(app, label, shell_url())
        .title("Amazing3D")
        .inner_size(1360.0, 860.0)
        .min_inner_size(900.0, 600.0)
        .on_new_window({
            let app = app.clone();
            move |url, features| pop_window(&app, &url, features)
        })
        .build()
        .map(|_| ())
        .map_err(|e| e.to_string())
}

/// A window the studio opens for a pane or the 3D view. It is made as a window of the app, not left to the system's
/// webview, so it reaches the app's own address and its stylesheets load: a window the webview made itself had no
/// way to the app's files and came up unstyled. Only a blank window is made, and it stays blank: it is given no way
/// to go to any other address, and it has no app commands (only the app's own windows do, by their labels).
fn pop_window(
    app: &AppHandle,
    url: &tauri::Url,
    features: tauri::webview::NewWindowFeatures,
) -> NewWindowResponse<tauri::Wry> {
    if !popup_allowed(url) {
        return NewWindowResponse::Deny;
    }
    let a = app.state::<App>();
    let label = format!("pop-{}", a.next_window.fetch_add(1, Ordering::SeqCst));
    let blank = WebviewUrl::External(url.clone());
    let built = WebviewWindowBuilder::new(app, label, blank)
        .window_features(features)
        .on_navigation(popup_allowed)
        .on_document_title_changed(|w, title| {
            let _ = w.set_title(&title);
        })
        .title("Amazing3D")
        .build();
    match built {
        Ok(window) => {
            close_with_page(&window);
            NewWindowResponse::Create { window }
        }
        Err(_) => NewWindowResponse::Deny,
    }
}

/// Closes a pop-out's whole window when its page asks to close (Put back calls window.close()). On Windows the webview
/// answers that by destroying only its own part, which left the window frame open, so the app closes the window too.
#[cfg(windows)]
fn close_with_page(w: &tauri::WebviewWindow) {
    use webview2_com::WindowCloseRequestedEventHandler;
    let win = w.clone();
    let _ = w.with_webview(move |pv| {
        // SAFETY: the WebView2 calls are made on the main thread, where with_webview runs this, on a live webview
        unsafe {
            let Ok(core) = pv.controller().CoreWebView2() else {
                return;
            };
            let close = WindowCloseRequestedEventHandler::create(Box::new(move |_, _| {
                let _ = win.close();
                Ok(())
            }));
            let mut token = 0i64;
            let _ = core.add_WindowCloseRequested(&close, &mut token);
        }
    });
}

/// Elsewhere the webview closes the whole window itself, so nothing more is needed.
#[cfg(not(windows))]
fn close_with_page(_w: &tauri::WebviewWindow) {}

/// Whether a window's place and size are saved and restored: every window but a pop-out. Restoring a saved pop-out
/// froze the app on the first pop out after a start; a pop-out opens where the page asks instead.
fn remembers_place(label: &str) -> bool {
    !label.starts_with("pop-")
}

/// Whether only pop-out windows are left open: they belong to a window that has closed, so they go too.
fn only_pop_outs_left(labels: &[String]) -> bool {
    !labels.is_empty() && labels.iter().all(|l| l.starts_with("pop-"))
}

/// The labels of the windows to open at start (the main one and any extra ones left open last time).
fn remembered_windows(paths: &Paths) -> Vec<String> {
    let mut out = vec!["main".to_string()];
    for l in paths.read("windows.json")["open"]
        .as_array()
        .into_iter()
        .flatten()
        .filter_map(|v| v.as_str())
    {
        if l.starts_with("w-") && l[2..].bytes().all(|b| b.is_ascii_digit()) && !out.iter().any(|x| x == l) {
            out.push(l.to_string());
        }
    }
    out
}

/// Saves the labels of the open windows, so the next start opens the same set.
fn remember_windows(app: &AppHandle) {
    let open: Vec<String> = app.webview_windows().keys().cloned().collect();
    let _ = app.state::<App>().paths.write("windows.json", &json!({ "open": open }));
}

/// New window: opens another window with the first free label and remembers the set. It is an async command because
/// building a window inside a synchronous command deadlocks on Windows (Tauri's WebviewWindowBuilder docs): the new
/// window stayed blank and the whole app stopped answering.
#[tauri::command]
async fn window_new(app: AppHandle) -> Result<(), String> {
    let a = app.state::<App>();
    let label = loop {
        let n = a.next_window.fetch_add(1, Ordering::SeqCst);
        let l = format!("w-{n}");
        if app.get_webview_window(&l).is_none() {
            break l;
        }
    };
    open_window(&app, &label)?;
    remember_windows(&app);
    Ok(())
}

/// Screens: the computer's screens, the main one first, and which one this window is on.
#[tauri::command]
async fn screens_list(window: tauri::WebviewWindow) -> Result<Value, String> {
    Ok(screens::list(&window))
}

/// Moves this window to a screen by its number, in the middle of it or filling it.
#[tauri::command]
async fn window_to_screen(window: tauri::WebviewWindow, number: usize, fill: bool) -> Result<(), String> {
    screens::move_to(&window, number, fill)
}

/// Turns full screen on or off for this window, on the screen it is on.
#[tauri::command]
async fn window_fullscreen(window: tauri::WebviewWindow, on: bool) -> Result<(), String> {
    screens::full(&window, on)
}

/// Opens a page in the person's browser: only the sources and the release pages named in the Help.
#[tauri::command]
fn open_link(app: AppHandle, url: String) -> Result<(), String> {
    if !link_allowed(&url) {
        return Err("that link is not one Amazing3D opens".into());
    }
    app.opener().open_url(url, None::<&str>).map_err(|e| e.to_string())
}

/// A link the app opens: https, no user or port, and one of the hosts and paths the Help names, matched as a parsed
/// address (a plain prefix would also take github.com/GoliathRulz/Amazing3D-anything).
fn link_allowed(url: &str) -> bool {
    let Ok(u) = reqwest::Url::parse(url) else { return false };
    if url.len() >= 400
        || url.contains('\\')
        || u.scheme() != "https"
        || !u.username().is_empty()
        || u.password().is_some()
        || u.port().is_some()
    {
        return false;
    }
    let path = u.path();
    match u.host_str() {
        Some("osv.dev") | Some("nodejs.org") => true,
        Some("google.github.io") => path == "/osv.dev" || path.starts_with("/osv.dev/"),
        Some("github.com") => path == "/GoliathRulz/Amazing3D" || path.starts_with("/GoliathRulz/Amazing3D/"),
        _ => false,
    }
}

/// Daily update check and weekly scan, while switched on (both are until the person turns them off).
async fn timer(app: AppHandle) {
    tokio::time::sleep(std::time::Duration::from_secs(60)).await;
    loop {
        let (auto_scan, auto_check, last_check) = {
            let s = app.state::<App>().paths.settings();
            (
                s["autoScan"] != false,
                s["autoCheck"] != false,
                s["lastCheck"].as_u64().unwrap_or(0),
            )
        };
        let now = updates::now_ms();
        if auto_scan {
            let last = app.state::<App>().paths.read("scan.json");
            if scan_age(&last) >= WEEK_MS {
                updates::scan(&app.state::<App>().paths, &ua(&app)).await;
            }
        }
        if auto_check && now.saturating_sub(last_check) >= updates::DAY_MS {
            let _ = updates_check(app.clone()).await;
        }
        tokio::time::sleep(std::time::Duration::from_millis(HOUR_MS)).await;
    }
}

/// How old a scan is, from its saved time (written by updates::iso); one that cannot be read counts as old.
fn scan_age(scan: &Value) -> u64 {
    scan["at"]
        .as_str()
        .and_then(parse_iso)
        .map(|t| updates::now_ms().saturating_sub(t))
        .unwrap_or(u64::MAX)
}

/// Reads a YYYY-MM-DDTHH:MM:SSZ time into milliseconds since 1970, or None for any other shape.
fn parse_iso(s: &str) -> Option<u64> {
    // YYYY-MM-DDTHH:MM:SSZ
    let b = s.as_bytes();
    if b.len() != 20 {
        return None;
    }
    let n = |r: std::ops::Range<usize>| s.get(r)?.parse::<i64>().ok();
    let (y, m, d, hh, mm, ss) = (n(0..4)?, n(5..7)?, n(8..10)?, n(11..13)?, n(14..16)?, n(17..19)?);
    let y2 = if m <= 2 { y - 1 } else { y };
    let era = if y2 >= 0 { y2 } else { y2 - 399 } / 400;
    let yoe = y2 - era * 400;
    let doy = (153 * (if m > 2 { m - 3 } else { m + 9 }) + 2) / 5 + d - 1;
    let doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    let days = era * 146097 + doe - 719468;
    Some(((days * 86400 + hh * 3600 + mm * 60 + ss) * 1000) as u64)
}

/// Starts the desktop app: its plugins, the a3d protocol, the setup, the window events and the bar's commands.
pub fn run() {
    tauri::Builder::default()
        // first, so a second start is answered before it sets anything up: the open copy comes forward
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            if let Some(w) = app.webview_windows().values().next() {
                let _ = w.unminimize();
                let _ = w.set_focus();
            }
        }))
        // pop-out windows are left out: restoring a saved pop-out's place froze the app on the next pop out (1.10.8)
        .plugin(
            tauri_plugin_window_state::Builder::default()
                .with_filter(remembers_place)
                .build(),
        )
        .plugin(tauri_plugin_updater::Builder::new().build())
        .plugin(tauri_plugin_opener::init())
        .register_uri_scheme_protocol("a3d", |ctx, request| {
            let a = ctx.app_handle().state::<App>();
            let (_, rules) = a.paths.active_rules();
            let path = request.uri().path().to_string();
            if path.starts_with("/api/admin/amazing3d/bin") {
                if request.method() != "POST" {
                    return serve::json_answer(405, &json!({ "message": "method not allowed" }));
                }
                let auth = request
                    .headers()
                    .get("authorization")
                    .and_then(|v| v.to_str().ok())
                    .unwrap_or("");
                return bin(&a, &path, auth, request.body());
            }
            serve::respond(
                request.method().as_str(),
                &path,
                &a.paths.bundle,
                &rules,
                &a.paths.project(),
            )
        })
        .setup(|app| {
            // a window whose screen is unplugged comes back onto one that is still there
            screens::watch(app.handle().clone());
            let bundle = plain_path(app.path().resource_dir()?.join("bundle"));
            let data = plain_path(app.path().app_data_dir()?);
            std::fs::create_dir_all(data.join("project").join("assets").join("models"))?;
            let paths = Paths { bundle, data };
            if let Err(e) = project::Project::new(paths.project()).clean_up(updates::now_ms()) {
                eprintln!("Amazing3D: the Bin could not be emptied: {}", e.1);
            }
            let windows = remembered_windows(&paths);
            let next = windows
                .iter()
                .filter_map(|l| l.strip_prefix("w-")?.parse::<u32>().ok())
                .max()
                .map(|n| n + 1)
                .unwrap_or(1);
            app.manage(App {
                paths,
                next_window: AtomicU32::new(next),
                busy: AtomicBool::new(false),
                tools_busy: AtomicBool::new(false),
                bin_token: fresh_token(),
            });
            // before anything runs, what an earlier run left and no longer needs goes
            {
                let a = app.state::<App>();
                tools_of(&a).tidy();
                shape_of(&a).tidy();
                person_of(&a).tidy();
                updates::tidy_rules(&a.paths);
            }
            for l in &windows {
                open_window(app.handle(), l)?;
            }
            tauri::async_runtime::spawn(timer(app.handle().clone()));
            tauri::async_runtime::spawn(learn::practise_when_idle(app.handle().clone()));
            Ok(())
        })
        .on_window_event(|w, e| {
            // a window closed while others stay open is forgotten; the last one keeps the set for next time
            if let tauri::WindowEvent::Destroyed = e {
                let app = w.app_handle();
                let left: Vec<String> = app.webview_windows().keys().cloned().collect();
                if only_pop_outs_left(&left) {
                    for p in app.webview_windows().values() {
                        let _ = p.close();
                    }
                } else if !left.is_empty() {
                    remember_windows(app);
                }
            }
        })
        .invoke_handler(tauri::generate_handler![
            app_state,
            updates_check,
            updates_later,
            updates_install,
            security_scan,
            settings_set,
            window_new,
            screens_list,
            window_to_screen,
            window_fullscreen,
            open_link,
            models_upload,
            models_add,
            project_open,
            rules_rollback,
            tools_status,
            tools_setup,
            model_art,
            model_art_side,
            model_art_level,
            checks_get,
            checks_accept,
            checks_run,
            model_rig,
            rig_file,
            paint_art,
            model_paint,
            paint_file,
            shape_status,
            shape_setup,
            shape_recheck,
            shape_art,
            shape_make,
            shape_file,
            shape_stop,
            shape_progress,
            person_status,
            person_setup,
            person_art,
            person_make,
            person_file,
            person_stop,
            person_progress,
            model_done,
            ai_state,
            ai_save,
            ai_secret,
            ai_try,
            ai_ask,
            learn::learn_status,
            learn::learn_set,
            learn::learn_now,
            learn::learn_stop,
            learn::learn_undo,
            learn::learn_forget,
            learn::learn_export,
            learn::learn_import,
            learn::own_art,
            learn::own_make,
            learn::own_file
        ])
        .build(tauri::generate_context!())
        .expect("Amazing3D could not start")
        .run(|_, event| {
            // closing the app ends the model tools' programs too, so none goes on with no window to stop it
            if let tauri::RunEvent::Exit = event {
                tools::end_all();
            }
        });
}

#[cfg(test)]
mod tests {
    use super::popup_allowed;

    #[test]
    fn verbatim_windows_paths_are_handed_on_plain() {
        let p = |s: &str| super::plain_path(std::path::PathBuf::from(s));
        assert_eq!(
            p(r"\\?\D:\Amazing3D\bundle"),
            std::path::PathBuf::from(r"D:\Amazing3D\bundle")
        );
        assert_eq!(
            p(r"\\?\UNC\tower\share\bundle"),
            std::path::PathBuf::from(r"\\tower\share\bundle")
        );
        assert_eq!(
            p(r"\\?\Volume{1234}\bundle"),
            std::path::PathBuf::from(r"\\?\Volume{1234}\bundle")
        );
        assert_eq!(
            p("/opt/amazing3d/bundle"),
            std::path::PathBuf::from("/opt/amazing3d/bundle")
        );
    }

    #[test]
    fn pop_outs_close_with_the_last_app_window() {
        let l = |v: &[&str]| v.iter().map(|x| x.to_string()).collect::<Vec<_>>();
        assert!(super::only_pop_outs_left(&l(&["pop-3", "pop-4"])));
        assert!(!super::only_pop_outs_left(&l(&["main", "pop-3"])));
        assert!(!super::only_pop_outs_left(&l(&["w-2"])));
        assert!(
            !super::only_pop_outs_left(&[]),
            "nothing left is the app closing, not pop-outs to close"
        );
    }

    #[test]
    fn a_pop_outs_place_is_never_saved_or_restored() {
        // a saved pop-out place froze the next pop out after a start (1.10.4: 4 of 4 with one saved, 0 of 4 clean)
        assert!(!super::remembers_place("pop-1"));
        assert!(!super::remembers_place("pop-12"));
        assert!(super::remembers_place("main"));
        assert!(super::remembers_place("w-2"));
    }

    #[test]
    fn only_a_blank_window_may_pop_out() {
        assert!(popup_allowed(&"about:blank".parse().unwrap()));
        for u in [
            "https://example.com/",
            "http://a3d.localhost/",
            "a3d://localhost/",
            "about:srcdoc",
            "file:///C:/x",
        ] {
            assert!(!popup_allowed(&u.parse().unwrap()), "{u}");
        }
    }

    use super::*;

    #[test]
    fn an_old_check_does_not_offer_what_is_running() {
        let u = json!({ "at": "x", "items": [
            { "id": "app", "installed": "0.1.0", "latest": "1.0.0", "newer": true },
            { "id": "rules", "installed": "1.3.0", "latest": "1.4.0", "newer": true },
        ] });
        let c = current_check(u, "1.0.0", "1.3.0");
        assert_eq!(c["items"].as_array().unwrap().len(), 1);
        assert_eq!(c["items"][0]["id"], "rules");
        assert_eq!(current_check(Value::Null, "1.0.0", "1.3.0"), Value::Null);
    }

    #[test]
    fn links() {
        assert!(link_allowed("https://osv.dev/vulnerability/GHSA-xxxx"));
        assert!(link_allowed("https://github.com/GoliathRulz/Amazing3D/releases/latest"));
        assert!(link_allowed("https://google.github.io/osv.dev/data/"));
        assert!(!link_allowed("https://github.com/GoliathRulz/Amazing3D-evil/releases"));
        assert!(!link_allowed("https://github.com/someone/else"));
        assert!(!link_allowed("http://osv.dev/"));
        assert!(!link_allowed("https://osv.dev.evil.example/"));
        assert!(!link_allowed("https://user@osv.dev/"));
        assert!(!link_allowed("https://osv.dev:8443/"));
        assert!(!link_allowed("file:///etc/passwd"));
        assert!(!link_allowed("https://google.github.io/other/"));
    }

    #[test]
    fn iso_dates_read_back() {
        let t = 1_797_034_174_000;
        assert_eq!(parse_iso(&updates::iso(t)), Some(t));
        assert_eq!(parse_iso("not a date"), None);
    }

    #[test]
    fn remembered_windows_keep_only_our_labels() {
        let dir = std::env::temp_dir().join(format!("a3d-win-{}", std::process::id()));
        let p = Paths {
            bundle: dir.clone(),
            data: dir.clone(),
        };
        p.write(
            "windows.json",
            &json!({ "open": ["main", "w-2", "evil", "w-x", "w-2"] }),
        )
        .unwrap();
        assert_eq!(remembered_windows(&p), vec!["main".to_string(), "w-2".to_string()]);
        let _ = std::fs::remove_dir_all(dir);
    }
}
