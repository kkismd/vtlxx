//! Opt-in external NES emulator verification. See fixtures/nes/README.md.

use std::process::Command;

#[test]
#[ignore = "requires the pinned mesen-agent, ca65, ld65, Python 3 and ffmpeg"]
fn nes_emulator_fixtures() {
    let script = concat!(env!("CARGO_MANIFEST_DIR"), "/tests/common/nes_checks.py");
    let status = Command::new("python3")
        .arg(script)
        .env("PYTHONDONTWRITEBYTECODE", "1")
        .status()
        .expect("failed to start python3 for NES emulator checks");
    assert!(status.success(), "NES emulator checks failed: {status}");
}

#[test]
#[ignore = "requires the pinned mesen-agent, ca65, ld65, Python 3 and ffmpeg"]
fn nes_emulator_formal_rom() {
    let script = concat!(env!("CARGO_MANIFEST_DIR"), "/tests/common/nes_formal.py");
    let status = Command::new("python3")
        .arg(script)
        .arg(env!("CARGO_BIN_EXE_vtlxx6502"))
        .env("PYTHONDONTWRITEBYTECODE", "1")
        .status()
        .expect("failed to start python3 for formal NES checks");
    assert!(
        status.success(),
        "formal NES emulator checks failed: {status}"
    );
}

#[test]
#[ignore = "requires the pinned mesen-agent, ca65, ld65, Python 3 and ffmpeg"]
fn nes_emulator_static_example() {
    let script = concat!(env!("CARGO_MANIFEST_DIR"), "/tests/common/nes_static.py");
    let status = Command::new("python3")
        .arg(script)
        .arg(env!("CARGO_BIN_EXE_vtlxx6502"))
        .env("PYTHONDONTWRITEBYTECODE", "1")
        .status()
        .expect("failed to start python3 for static NES example checks");
    assert!(
        status.success(),
        "static NES example checks failed: {status}"
    );
}

#[test]
#[ignore = "requires the pinned mesen-agent, ca65, ld65, Python 3 and ffmpeg"]
fn nes_emulator_animated_example() {
    let script = concat!(env!("CARGO_MANIFEST_DIR"), "/tests/common/nes_animate.py");
    let status = Command::new("python3")
        .arg(script)
        .arg(env!("CARGO_BIN_EXE_vtlxx6502"))
        .env("PYTHONDONTWRITEBYTECODE", "1")
        .status()
        .expect("failed to start python3 for animated NES example checks");
    assert!(
        status.success(),
        "animated NES example checks failed: {status}"
    );
}

#[test]
#[ignore = "requires the pinned mesen-agent, ca65, ld65, Python 3 and ffmpeg"]
fn nes_emulator_controller_example() {
    let script = concat!(
        env!("CARGO_MANIFEST_DIR"),
        "/tests/common/nes_controller.py"
    );
    let status = Command::new("python3")
        .arg(script)
        .arg(env!("CARGO_BIN_EXE_vtlxx6502"))
        .env("PYTHONDONTWRITEBYTECODE", "1")
        .status()
        .expect("failed to start python3 for NES controller example checks");
    assert!(
        status.success(),
        "controller NES example checks failed: {status}"
    );
}

#[test]
#[ignore = "requires the pinned mesen-agent, ca65, ld65 and Python 3"]
fn nes_emulator_sound_example() {
    let script = concat!(env!("CARGO_MANIFEST_DIR"), "/tests/common/nes_sound.py");
    let status = Command::new("python3")
        .arg(script)
        .arg(env!("CARGO_BIN_EXE_vtlxx6502"))
        .env("PYTHONDONTWRITEBYTECODE", "1")
        .status()
        .expect("failed to start python3 for NES sound example checks");
    assert!(
        status.success(),
        "sound NES emulator checks failed: {status}"
    );
}
