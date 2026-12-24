//! More than one screen: which screens the computer has, moving a window to one (or filling it), full screen on the
//! screen a window is on, and a watch that brings any window back onto a screen when the one it was on is taken
//! away. Where each window was is kept between starts by the official window-state plugin (lib.rs), which puts a
//! window back only when its screen is still there.
//! Works with: lib.rs (the screens_* and window_* commands, the watch started in setup), app/shell/shell.js (Screens).
//! Flow: a command reads the screens from the window that asked; the watch looks at every window every few seconds.

use serde_json::{json, Value};
use tauri::{AppHandle, Manager, Monitor, PhysicalPosition, Runtime, WebviewWindow};

/// How often the watch looks for windows left off every screen, in seconds.
const WATCH_SECONDS: u64 = 3;
/// How much of a window must show on a screen to count as on it, in pixels each way: enough to take hold of.
const SHOWS: i64 = 80;

/// A rectangle on the desktop, in physical pixels.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Rect {
    pub x: i64,
    pub y: i64,
    pub w: i64,
    pub h: i64,
}

/// How much of one rectangle lies on another, each way, in pixels (0 when they do not meet).
fn overlap(a: Rect, b: Rect) -> (i64, i64) {
    let w = (a.x + a.w).min(b.x + b.w) - a.x.max(b.x);
    let h = (a.y + a.h).min(b.y + b.h) - a.y.max(b.y);
    (w.max(0), h.max(0))
}

/// Where to move a window that shows on no screen: the middle of the first screen given (the main one), never larger
/// than it. None when enough of the window shows on some screen to take hold of.
pub fn rescue(win: Rect, screens: &[Rect]) -> Option<(i64, i64)> {
    if screens.is_empty()
        || screens
            .iter()
            .any(|s| matches!(overlap(win, *s), (w, h) if w >= SHOWS && h >= SHOWS))
    {
        return None;
    }
    let s = screens[0];
    Some((s.x + (s.w - win.w.min(s.w)) / 2, s.y + (s.h - win.h.min(s.h)) / 2))
}

/// A screen's working area (without the taskbar) as a rectangle.
fn area(m: &Monitor) -> Rect {
    let a = m.work_area();
    Rect {
        x: a.position.x as i64,
        y: a.position.y as i64,
        w: a.size.width as i64,
        h: a.size.height as i64,
    }
}

/// The screens, the main one first, so a rescued window goes there.
fn screens<R: Runtime>(w: &WebviewWindow<R>) -> Vec<Monitor> {
    let mut all = w.available_monitors().unwrap_or_default();
    if let Ok(Some(main)) = w.primary_monitor() {
        if let Some(i) = all.iter().position(|m| m.position() == main.position()) {
            let m = all.remove(i);
            all.insert(0, m);
        }
    }
    all
}

/// A window's place and size as a rectangle, or None when it cannot be read (a minimized window, say).
fn place<R: Runtime>(w: &WebviewWindow<R>) -> Option<Rect> {
    if w.is_minimized().unwrap_or(false) {
        return None;
    }
    let (p, s) = (w.outer_position().ok()?, w.outer_size().ok()?);
    Some(Rect {
        x: p.x as i64,
        y: p.y as i64,
        w: s.width as i64,
        h: s.height as i64,
    })
}

/// Starts the watch: every few seconds, any window that shows on no screen (its screen was unplugged or turned off)
/// is moved to the middle of the main screen.
pub fn watch<R: Runtime>(app: AppHandle<R>) {
    std::thread::spawn(move || loop {
        std::thread::sleep(std::time::Duration::from_secs(WATCH_SECONDS));
        for w in app.webview_windows().values() {
            let (Some(win), list) = (place(w), screens(w)) else {
                continue;
            };
            let rects: Vec<Rect> = list.iter().map(area).collect();
            if let Some((x, y)) = rescue(win, &rects) {
                let _ = w.set_position(PhysicalPosition::new(x as i32, y as i32));
            }
        }
    });
}

/// The screens as the page shows them: a number from 1, a name, size, scaling, whether it is the main one and whether
/// this window is on it.
pub fn list<R: Runtime>(w: &WebviewWindow<R>) -> Value {
    let here = w.current_monitor().ok().flatten().map(|m| *m.position());
    let all = screens(w);
    let rows: Vec<Value> = all
        .iter()
        .enumerate()
        .map(|(i, m)| {
            json!({
                "number": i + 1,
                "name": m.name().cloned().unwrap_or_else(|| format!("Screen {}", i + 1)),
                "width": m.size().width,
                "height": m.size().height,
                "scale": m.scale_factor(),
                "main": i == 0,
                "here": Some(*m.position()) == here,
            })
        })
        .collect();
    json!({ "screens": rows, "fullscreen": w.is_fullscreen().unwrap_or(false) })
}

/// Moves a window to a screen, by its number from list(): in the middle of it, or filling it (maximized there).
pub fn move_to<R: Runtime>(w: &WebviewWindow<R>, number: usize, fill: bool) -> Result<(), String> {
    let all = screens(w);
    let m = all.get(number.wrapping_sub(1)).ok_or("there is no such screen now")?;
    let s = area(m);
    let _ = w.set_fullscreen(false);
    let _ = w.unmaximize();
    let size = w.outer_size().map_err(|e| e.to_string())?;
    let (ww, wh) = ((size.width as i64).min(s.w), (size.height as i64).min(s.h));
    w.set_position(PhysicalPosition::new(
        (s.x + (s.w - ww) / 2) as i32,
        (s.y + (s.h - wh) / 2) as i32,
    ))
    .map_err(|e| e.to_string())?;
    if fill {
        w.maximize().map_err(|e| e.to_string())?;
    }
    Ok(())
}

/// Turns full screen on or off for a window, on the screen it is on now.
pub fn full<R: Runtime>(w: &WebviewWindow<R>, on: bool) -> Result<(), String> {
    w.set_fullscreen(on).map_err(|e| e.to_string())
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A rectangle, shorter to write.
    fn r(x: i64, y: i64, w: i64, h: i64) -> Rect {
        Rect { x, y, w, h }
    }

    #[test]
    fn a_window_on_a_screen_stays_and_one_on_no_screen_comes_back_to_the_main_one() {
        let two = [r(0, 0, 1920, 1040), r(1920, 0, 1920, 1040)];
        assert_eq!(rescue(r(2100, 100, 1360, 860), &two), None, "on the second screen");
        assert_eq!(rescue(r(1800, 100, 1360, 860), &two), None, "across both screens");
        // the second screen was unplugged: the window is left where it was, off every screen
        let one = [r(0, 0, 1920, 1040)];
        assert_eq!(rescue(r(2100, 100, 1360, 860), &one), Some((280, 90)));
        assert_eq!(
            rescue(r(1890, 100, 1360, 860), &one),
            Some((280, 90)),
            "only 30 pixels showed"
        );
        // a window larger than the screen is placed at its corner
        assert_eq!(rescue(r(5000, 0, 2560, 1440), &one), Some((0, 0)));
        // a screen left of the main one has negative places
        assert_eq!(
            rescue(r(-1500, 50, 1360, 860), &[r(0, 0, 1920, 1040), r(-1920, 0, 1920, 1040)]),
            None
        );
        assert_eq!(rescue(r(0, 0, 10, 10), &[]), None, "no screens read: nothing is moved");
    }
}
