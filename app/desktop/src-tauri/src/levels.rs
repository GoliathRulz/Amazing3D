//! Fit levels: how closely a model must match its art. Each level is a floor (lite 0.80, normal 0.90, realistic
//! 0.95) that the match checks keep; a check whose own bar is higher keeps it, so a level never lowers a bar, and a
//! build still aims above its level. The rules pack's specs/fit-levels.json holds the same three.
//! Works with: tools.rs (fills {bar} for each check and writes the level in the results), project.rs (saves a
//! model's level in art/art.json), lib.rs (the model_art_level command, the level the Checks panel shows).
//! Flow: level_of() reads a model's level, level_bar() gives its floor, check_bar() gives one check's bar.

use serde_json::Value;
use std::path::Path;

/// The fit levels a model can be held to, each the floor its match checks keep (a run keeps trying to go above it),
/// and the level a model has when its art settings name none. The rules pack's specs/fit-levels.json holds the same.
pub const LEVELS: [(&str, f64); 3] = [("lite", 0.80), ("normal", 0.90), ("realistic", 0.95)];
pub const LEVEL: &str = "normal";

/// The floor of a fit level by name, or None for a name that is not one.
pub fn level_bar(level: &str) -> Option<f64> {
    LEVELS.iter().find(|(n, _)| *n == level).map(|(_, b)| *b)
}

/// A model's fit level from its art settings, the default when it names none or one that is not a level.
pub fn level_of(model_dir: &Path) -> String {
    let l = crate::tools::art_settings(model_dir)["level"]
        .as_str()
        .unwrap_or(LEVEL)
        .to_string();
    if level_bar(&l).is_some() {
        l
    } else {
        LEVEL.into()
    }
}

/// The bar a match check must reach: its own bar from checks.json, raised to the fit level's floor when that is
/// higher. A level never lowers a bar a check already holds.
pub fn check_bar(check: &Value, floor: f64) -> f64 {
    check["bar"].as_f64().unwrap_or(0.0).max(floor)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn fit_levels_are_floors_and_unknown_ones_fall_back() {
        assert_eq!(level_bar("lite"), Some(0.80));
        assert_eq!(level_bar("normal"), Some(0.90));
        assert_eq!(level_bar("realistic"), Some(0.95));
        assert_eq!(level_bar("grand"), None);
        assert_eq!(check_bar(&json!({ "bar": 0.96 }), 0.80), 0.96);
        assert_eq!(check_bar(&json!({ "bar": 0.85 }), 0.95), 0.95);
        assert_eq!(check_bar(&json!({}), 0.90), 0.90);
        let d = std::env::temp_dir().join(format!("a3d-level-{}", std::process::id()));
        std::fs::create_dir_all(d.join("art")).unwrap();
        assert_eq!(level_of(&d), LEVEL);
        std::fs::write(d.join("art/art.json"), r#"{"level":"realistic","sideRight":true}"#).unwrap();
        assert_eq!(level_of(&d), "realistic");
        std::fs::write(d.join("art/art.json"), r#"{"level":"grand"}"#).unwrap();
        assert_eq!(level_of(&d), LEVEL);
        let _ = std::fs::remove_dir_all(&d);
    }
}
