//! Opt-in external NES emulator verification. See fixtures/nes/README.md.

use std::ffi::OsStr;

#[path = "common/nes_python.rs"]
mod nes_python;
use nes_python::run_python;

fn check(script: &str, args: &[&OsStr]) {
    let script = std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("tests/common")
        .join(script);
    run_python(std::env::var_os("NES_PYTHON"), script.as_os_str(), args)
        .unwrap_or_else(|error| panic!("{error}"));
}

#[test]
#[ignore = "requires the pinned mesen-agent, ca65, ld65, Python 3 and ffmpeg"]
fn nes_emulator_fixtures() {
    check("nes_checks.py", &[]);
}

#[test]
#[ignore = "requires the pinned mesen-agent, ca65, ld65, Python 3 and ffmpeg"]
fn nes_emulator_formal_rom() {
    check(
        "nes_formal.py",
        &[OsStr::new(env!("CARGO_BIN_EXE_vtlxx6502"))],
    );
}

#[test]
#[ignore = "requires the pinned mesen-agent, ca65, ld65, Python 3 and ffmpeg"]
fn nes_emulator_static_example() {
    check(
        "nes_static.py",
        &[OsStr::new(env!("CARGO_BIN_EXE_vtlxx6502"))],
    );
}

#[test]
#[ignore = "requires the pinned mesen-agent, ca65, ld65, Python 3 and ffmpeg"]
fn nes_emulator_animated_example() {
    check(
        "nes_animate.py",
        &[OsStr::new(env!("CARGO_BIN_EXE_vtlxx6502"))],
    );
}

#[test]
#[ignore = "requires the pinned mesen-agent, ca65, ld65, Python 3 and ffmpeg"]
fn nes_emulator_controller_example() {
    check(
        "nes_controller.py",
        &[OsStr::new(env!("CARGO_BIN_EXE_vtlxx6502"))],
    );
}

#[test]
#[ignore = "requires the pinned mesen-agent, ca65, ld65 and Python 3"]
fn nes_emulator_sound_example() {
    check(
        "nes_sound.py",
        &[OsStr::new(env!("CARGO_BIN_EXE_vtlxx6502"))],
    );
}

#[test]
#[ignore = "requires ca65, ld65 and Python 3"]
fn nes_maze_example_standalone_build() {
    check(
        "nes_maze.py",
        &[OsStr::new(env!("CARGO_BIN_EXE_vtlxx6502"))],
    );
}

#[test]
#[ignore = "requires the pinned mesen-agent, ca65, ld65 and Python 3"]
fn nes_maze_example_buffered_turn() {
    check(
        "nes_maze.py",
        &[
            OsStr::new(env!("CARGO_BIN_EXE_vtlxx6502")),
            OsStr::new("--turns"),
        ],
    );
}

#[test]
#[ignore = "requires the pinned mesen-agent, ca65, ld65 and Python 3"]
fn nes_maze_example_independent_shots() {
    check(
        "nes_maze.py",
        &[
            OsStr::new(env!("CARGO_BIN_EXE_vtlxx6502")),
            OsStr::new("--volleys"),
        ],
    );
}

#[test]
#[ignore = "requires the pinned mesen-agent, ca65, ld65 and Python 3"]
fn nes_maze_example_endings_and_restart() {
    check(
        "nes_maze.py",
        &[
            OsStr::new(env!("CARGO_BIN_EXE_vtlxx6502")),
            OsStr::new("--endings"),
        ],
    );
}
