use std::ffi::{OsStr, OsString};
use std::process::Command;

pub(super) fn python_executable(
    value: Option<OsString>,
    windows: bool,
) -> Result<OsString, &'static str> {
    match value {
        Some(value) if value.is_empty() => Err("NES_PYTHON must not be empty"),
        Some(value) => Ok(value),
        None if windows => Err("set NES_PYTHON to the Python executable path"),
        None => Ok("python3".into()),
    }
}

pub(super) fn run_python(
    python: Option<OsString>,
    script: &OsStr,
    args: &[&OsStr],
) -> Result<(), String> {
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
