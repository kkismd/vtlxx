//! Tests for the private NES Python launcher, independent of the six emulator tests.

use std::ffi::{OsStr, OsString};
use std::io;
use std::path::{Path, PathBuf};

#[path = "common/nes_python.rs"]
mod nes_python;
use nes_python::{python_executable, run_python};

fn create_directory(parent: &Path, prefix: &str) -> io::Result<PathBuf> {
    for index in 0..100 {
        let candidate = parent.join(format!("{prefix} {} {index}", std::process::id()));
        match std::fs::create_dir(&candidate) {
            Ok(()) => return Ok(candidate),
            Err(error) if error.kind() == io::ErrorKind::AlreadyExists => continue,
            Err(error) => return Err(error),
        }
    }
    Err(io::Error::new(
        io::ErrorKind::AlreadyExists,
        "no free test directory",
    ))
}

#[test]
fn existing_directory_is_not_reused() {
    let root = create_directory(&std::env::temp_dir(), "vtlxx collision").unwrap();
    let existing = root.join(format!("test {} 0", std::process::id()));
    std::fs::create_dir(&existing).unwrap();
    std::fs::write(existing.join("sentinel"), b"unchanged").unwrap();
    let selected = create_directory(&root, "test").unwrap();
    assert_ne!(selected, existing);
    assert_eq!(
        std::fs::read(existing.join("sentinel")).unwrap(),
        b"unchanged"
    );
    std::fs::remove_dir_all(root).unwrap();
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
    let root = create_directory(&std::env::temp_dir(), "vtlxx python 日本語").unwrap();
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
