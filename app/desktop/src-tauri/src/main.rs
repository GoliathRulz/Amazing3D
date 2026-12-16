// Amazing3D desktop: see lib.rs.
// Flow: main() calls amazing3d_lib::run(), which never returns until the app quits.
// Works with: lib.rs.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]
/// Starts the desktop app, all of which lives in lib.rs.
fn main() {
    amazing3d_lib::run();
}
