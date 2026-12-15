//! Compile the actual two role-specific functions. Keep the controller mock in
//! this test crate instead of adding a second timing implementation to RMK.
use std::{env, fs, path::PathBuf};
fn main() {
    let path = "../../.upstream/rmk/rmk/src/split/ble/central.rs";
    let config = "../../firmware/receiver/keyboard.toml";
    println!("cargo:rerun-if-changed={path}");
    println!("cargo:rerun-if-changed={config}");
    let text = fs::read_to_string(path).unwrap();
    let board = fs::read_to_string(config).unwrap();
    let seconds: u32 = board
        .lines()
        .find_map(|l| {
            l.trim()
                .strip_prefix("split_central_sleep_timeout_seconds = ")?
                .parse()
                .ok()
        })
        .unwrap();
    assert_eq!(seconds, 300);
    let profiles = &text[text.find("fn default_split_conn_params()").unwrap()..];
    let profiles = profiles
        .split_once("#[cfg(feature = \"subrating\")]")
        .unwrap()
        .0;
    let task = &text[text.find("async fn track_timing<").unwrap()..];
    let task = task.split_once("async fn ble_central_task<").unwrap().0;
    let out = PathBuf::from(env::var_os("OUT_DIR").unwrap());
    fs::write(
        out.join("task.rs"),
        format!("const SPLIT_CENTRAL_SLEEP_TIMEOUT_SECONDS: u32 = {seconds};\n{profiles}\n{task}"),
    )
    .unwrap();
}
