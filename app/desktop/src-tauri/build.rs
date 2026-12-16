// The app's own commands are listed here so each needs a permission in capabilities/shell.json (least privilege).
fn main() {
    tauri_build::try_build(
        tauri_build::Attributes::new().app_manifest(tauri_build::AppManifest::new().commands(&[
            "app_state",
            "updates_check",
            "updates_later",
            "updates_install",
            "security_scan",
            "settings_set",
            "window_new",
            "open_link",
            "models_upload",
            "models_add",
            "project_open",
            "rules_rollback",
        ])),
    )
    .expect("tauri build script");
}
