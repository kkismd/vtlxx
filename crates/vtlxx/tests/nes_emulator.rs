//! Opt-in external NES emulator verification. See fixtures/nes/README.md.

use std::ffi::{OsStr, OsString};
use std::process::Command;

fn python_executable(value: Option<OsString>, windows: bool) -> Result<OsString, &'static str> {
    match value {
        Some(value) if value.is_empty() => Err("NES_PYTHON must not be empty"),
        Some(value) => Ok(value),
        None if windows => Err("set NES_PYTHON to the Python executable path"),
        None => Ok("python3".into()),
    }
}

fn run_python(python: Option<OsString>, script: &OsStr, args: &[&OsStr]) -> Result<(), String> {
    let executable = python_executable(python, cfg!(windows))?;
    let status = Command::new(&executable)
        .arg(script)
        .args(args)
        .env("PYTHONDONTWRITEBYTECODE", "1")
        .status()
        .map_err(|error| format!("cannot start NES Python {executable:?}: {error}"))?;
    if !status.success() {
        return Err(format!("NES Python {executable:?} failed: {status}"));
    }
    Ok(())
}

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
fn python_configuration() {
    assert_eq!(python_executable(None, false).unwrap(), "python3");
    assert!(
        python_executable(None, true)
            .unwrap_err()
            .contains("NES_PYTHON")
    );
    assert!(
        python_executable(Some(OsString::new()), false)
            .unwrap_err()
            .contains("empty")
    );
    let path = OsString::from("path with spaces/日本語/python");
    assert_eq!(python_executable(Some(path.clone()), true).unwrap(), path);
}

#[test]
#[ignore = "requires Python 3; set NES_PYTHON on Windows"]
fn python_launch_contract() {
    let root = std::env::temp_dir().join(format!("vtlxx python 日本語 {}", std::process::id()));
    std::fs::create_dir_all(&root).unwrap();
    let script = root.join("check script.py");
    std::fs::write(&script, "import os, sys\nassert os.environ['PYTHONDONTWRITEBYTECODE'] == '1'\nassert sys.argv[1:] == ['argument with spaces', '日本語']\n").unwrap();
    let python = std::env::var_os("NES_PYTHON");
    let args = [OsStr::new("argument with spaces"), OsStr::new("日本語")];
    run_python(python.clone(), script.as_os_str(), &args).unwrap();
    assert!(
        run_python(
            Some(root.join("missing python").into_os_string()),
            script.as_os_str(),
            &args
        )
        .unwrap_err()
        .contains("cannot start")
    );
    std::fs::write(&script, "import sys\nsys.exit(7)\n").unwrap();
    assert!(
        run_python(python, script.as_os_str(), &args)
            .unwrap_err()
            .contains("failed")
    );
    std::fs::remove_dir_all(root).unwrap();
}
