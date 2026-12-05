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
