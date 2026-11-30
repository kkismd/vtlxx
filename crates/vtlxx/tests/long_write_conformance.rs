use std::fs;
use std::path::PathBuf;
use std::process::Command;
use std::sync::atomic::{AtomicUsize, Ordering};
use vtlxx::{Machine, SourceError};

const SUCCESS: &[(&str, &str, &[u8])] = &[(
    "success",
    include_str!("fixtures/long_write/success.vtl"),
    b"abr8",
)];
const INVALID: &str = include_str!("fixtures/long_write/invalid.vtl");
const PREFIX: &str = "A=7 ?=\"ok\" &=persist [ B=~ ] ";

#[test]
fn rust_shared_success_and_stack() {
    for (name, source, expected) in SUCCESS {
        let mut machine = Machine::new();
        machine = machine.execute_source(source).unwrap();
        assert_eq!(machine.output(), *expected, "{name}");
        assert!(machine.stack().is_empty(), "{name}");
    }
}

#[test]
fn rust_shared_failures_do_not_start_runtime() {
    for source in INVALID.lines() {
        let file = SourceFile::new(&format!("{PREFIX}{source}"));
        let output = Command::new(env!("CARGO_BIN_EXE_vtlxx"))
            .arg(&file.0)
            .output()
            .unwrap();
        assert!(!output.status.success(), "{source}");
        assert!(output.stdout.is_empty(), "{source}");
        assert!(
            String::from_utf8_lossy(&output.stderr).contains("Compile"),
            "{source}"
        );
        assert!(
            matches!(
                Machine::new().execute_source(&format!("{PREFIX}{source}")),
                Err(SourceError::Compile(_))
            ),
            "{source}"
        );
    }
}

static NEXT: AtomicUsize = AtomicUsize::new(0);
struct SourceFile(PathBuf);
impl SourceFile {
    fn new(source: &str) -> Self {
        let path = std::env::temp_dir().join(format!(
            "vtlxx-conformance-{}-{}.vtl",
            std::process::id(),
            NEXT.fetch_add(1, Ordering::Relaxed)
        ));
        fs::write(&path, source).unwrap();
        Self(path)
    }
}
impl Drop for SourceFile {
    fn drop(&mut self) {
        let _ = fs::remove_file(&self.0);
    }
}

#[test]
#[ignore = "requires ca65, ld65, and Linux mos6502; run with --ignored"]
fn native6502_shared_sources_match_expected_bytes_and_failure_profile() {
    let run = |source: &str| {
        let file = SourceFile::new(source);
        Command::new(env!("CARGO_BIN_EXE_vtlxx6502"))
            .arg(&file.0)
            .args(["--cycle-limit", "200000000"])
            .output()
            .unwrap()
    };
    for (name, source, expected) in SUCCESS {
        let output = run(source);
        assert!(output.status.success(), "{name}: {output:?}");
        assert_eq!(output.stdout, *expected, "{name}");
    }
    for source in INVALID.lines() {
        let output = run(&format!("{PREFIX}{source}"));
        assert!(!output.status.success(), "{source}: {output:?}");
        assert!(output.stdout.is_empty(), "{source}: {output:?}");
        assert!(
            String::from_utf8_lossy(&output.stderr).contains("compilation failed"),
            "{source}: {output:?}"
        );
    }
}
