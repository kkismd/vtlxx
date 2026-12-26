#![cfg(any(target_os = "linux", target_os = "windows"))]

use std::fs;
use std::io::{Read, Write};
use std::path::PathBuf;
use std::process::{Child, Command, Output, Stdio};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::mpsc;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

static NEXT_ID: AtomicU64 = AtomicU64::new(0);

struct TestDir(PathBuf);
impl TestDir {
    fn new() -> Self {
        let nonce = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let path = std::env::temp_dir().join(format!(
            "vtlxx-mos-cli-{}-{nonce}-{}",
            std::process::id(),
            NEXT_ID.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&path).unwrap();
        Self(path)
    }
    fn source(&self, source: &[u8]) -> PathBuf {
        let path = self.0.join("program.vtl");
        fs::write(&path, source).unwrap();
        path
    }
}
impl Drop for TestDir {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn cli() -> Command {
    Command::new(env!("CARGO_BIN_EXE_vtlxx6502"))
}
fn run(temp: &TestDir, source: &[u8], input: &[u8], extra: &[&str]) -> Output {
    let source = temp.source(source);
    let input_path = temp.0.join("input.bin");
    fs::write(&input_path, input).unwrap();
    cli()
        .arg(source)
        .args(["--cycle-limit", "200000000", "--runtime-input"])
        .arg(input_path)
        .args(extra)
        .output()
        .unwrap()
}

#[test]
fn argument_errors_precede_source_read() {
    let help = cli().arg("--help").output().unwrap();
    assert!(help.status.success());
    let text = String::from_utf8_lossy(&help.stdout);
    assert!(!text.contains("--engine") && text.contains("--raw-tty"));
    assert!(text.contains("6502") && text.contains("Linux"));
    for args in [
        vec!["missing.vtl", "--engine"],
        vec!["missing.vtl", "--engine", "bad"],
        vec!["missing.vtl", "--engine", "sim65"],
        vec!["missing.vtl", "--engine", "mos6502"],
        vec!["missing.vtl", "--raw-tty"],
        vec!["missing.vtl", "--raw-tty", "--raw-tty"],
        vec!["missing.vtl", "--interactive", "--raw-tty"],
    ] {
        let result = cli().args(&args).stdin(Stdio::null()).output().unwrap();
        let stderr = String::from_utf8_lossy(&result.stderr);
        assert_eq!(result.status.code(), Some(2), "{args:?}: {stderr}");
        assert!(result.stdout.is_empty(), "{args:?}");
        assert!(!stderr.contains("read source"), "{args:?}: {stderr}");
        assert!(
            stderr.contains("--engine") || stderr.contains("--raw-tty"),
            "{args:?}: {stderr}"
        );
    }
}

#[test]
fn oversized_source_is_rejected_before_build() {
    let temp = TestDir::new();
    let source = temp.source(&vec![b' '; 65536]);
    let result = cli().arg(source).output().unwrap();
    assert_eq!(result.status.code(), Some(2));
    assert!(result.stdout.is_empty());
    assert!(String::from_utf8_lossy(&result.stderr).contains("maximum supported length"));
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn batch_reads_binary_input_and_reports_guest_status() {
    let temp = TestDir::new();
    for (source, input, expected) in [
        (&b"?=65"[..], &b""[..], &b"65"[..]),
        (b"A=$ ?=A", b"A", b"65"),
        (b"?=` ?=` ?=$ ?=` ?=$", &[0, 255, 0, 65], b"025565-1-1"),
        (b"?=`", b"", b"-1"),
    ] {
        let result = run(&temp, source, input, &[]);
        assert!(result.status.success(), "{result:?}");
        assert_eq!(result.stdout, expected);
    }
    let syntax = run(&temp, b"A=", b"", &[]);
    assert_eq!(syntax.status.code(), Some(130), "{syntax:?}");
    assert!(syntax.stdout.is_empty());
    assert!(String::from_utf8_lossy(&syntax.stderr).contains("compilation failed"));
    let source = temp.source(b"?=65");
    let limited = cli()
        .arg(source)
        .args(["--cycle-limit", "1"])
        .output()
        .unwrap();
    assert_eq!(limited.status.code(), Some(126), "{limited:?}");
    assert!(limited.stdout.is_empty());
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn batch_stdout_preserves_binary_bytes() {
    let temp = TestDir::new();
    let result = run(&temp, b"$=0 $=255", b"", &[]);
    assert_eq!(result.status.code(), Some(0), "{result:?}");
    assert_eq!(result.stdout, [0, 255]);
}

#[test]
fn missing_input_and_tool_report_distinct_failures() {
    let temp = TestDir::new();
    let source = temp.source(b"?=42");
    let missing = cli()
        .arg(&source)
        .arg("--runtime-input")
        .arg(temp.0.join("missing.bin"))
        .env("PATH", &temp.0)
        .output()
        .unwrap();
    assert_eq!(missing.status.code(), Some(2));
    assert!(missing.stdout.is_empty());
    assert!(String::from_utf8_lossy(&missing.stderr).contains("read runtime input"));
    assert!(!temp.0.join("ca65.exe").exists());
    assert!(!temp.0.join("ca65").exists());
    let tool = cli()
        .current_dir(&temp.0)
        .arg(&source)
        .arg("--seed")
        .arg("1")
        .env("PATH", &temp.0)
        .output()
        .unwrap();
    assert_eq!(tool.status.code(), Some(2));
    assert!(tool.stdout.is_empty());
    assert!(
        String::from_utf8_lossy(&tool.stderr).contains("assemble: could not start ca65"),
        "{tool:?}"
    );
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn fixed_seed_vector_matches_reference() {
    let temp = TestDir::new();
    let result = run(
        &temp,
        b"A=! B=! C=! D=! E=! F=! ?=A ?=B ?=C ?=D ?=E ?=F",
        b"",
        &["--seed", "1"],
    );
    assert!(result.status.success(), "{result:?}");
    assert_eq!(result.stdout, b"16576123042990058932324727857");
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn native_runs_shared_programs() {
    let temp = TestDir::new();
    let input = temp.0.join("shared-input.bin");
    fs::write(&input, [0, 0, 65]).unwrap();
    for (source, expected_status, expected) in [
        ("?=65", 0, &b"65"[..]),
        ("A=$ ?=A", 0, &b"65"[..]),
        (".NUM:=4 &=p [ ?=.NUM ?=\"!\" ] p=()", 0, &b"4!"[..]),
        ("A=! B=! ?=A ?=B", 0, &b"1657612304"[..]),
        ("?=42 A=", 130, &b""[..]),
    ] {
        let path = temp.source(source.as_bytes());
        {
            let engine = None::<&str>;
            let mut command = cli();
            command
                .arg(&path)
                .args([
                    "--seed",
                    "1",
                    "--cycle-limit",
                    "200000000",
                    "--runtime-input",
                ])
                .arg(&input);
            let output = command.output().unwrap();
            assert_eq!(
                output.status.code(),
                Some(expected_status),
                "{source}: {engine:?}: {output:?}"
            );
            assert_eq!(output.stdout, expected, "{source}: {engine:?}");
            if expected_status == 0 {
                assert!(output.stderr.is_empty(), "{source}: {engine:?}: {output:?}");
            } else {
                assert!(String::from_utf8_lossy(&output.stderr).contains("compilation failed"));
            }
        }
    }
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn static_data_fixture_and_failures_match_reference() {
    #[derive(Clone, Copy, Debug)]
    enum Expected {
        Success(&'static [u8]),
        CompileError,
        BoundsError,
    }
    use Expected::{BoundsError, CompileError, Success};

    let temp = TestDir::new();
    let cases: &[(&[u8], Expected)] = &[
        (
            include_bytes!("fixtures/static_levels.vtl"),
            Success(include_bytes!("fixtures/static_levels.txt")),
        ),
        (b"A=.MISSING(0)", CompileError),
        (b".DATA:=[1] .DATA:=2", CompileError),
        (b".DATA:=1 A=.DATA(0)", CompileError),
        (b".DATA:=[1] #=.DATA", CompileError),
        (b".DATA:=[256]", CompileError),
        (b".DATA:=[1", CompileError),
        (".DATA:=[\"é\"]".as_bytes(), CompileError),
        (b".DATA:=[1,,2]", CompileError),
        (b".DATA:=[1] A=.DATA(-1)", BoundsError),
        (b".DATA:=[1] A=.DATA(1)", BoundsError),
        (b".DATA:=[] A=.DATA(0)", BoundsError),
    ];
    for &(source, expected) in cases {
        let path = temp.source(source);
        let reference = Command::new(env!("CARGO_BIN_EXE_vtlxx"))
            .arg(&path)
            .output()
            .unwrap();
        let reference_error = String::from_utf8_lossy(&reference.stderr);
        match expected {
            Success(stdout) => {
                assert!(reference.status.success(), "{source:?}: {reference:?}");
                assert_eq!(reference.stdout, stdout, "{source:?}");
            }
            CompileError | BoundsError => {
                assert!(!reference.status.success(), "{source:?}: {reference:?}");
                assert!(reference.stdout.is_empty(), "{source:?}: {reference:?}");
                let diagnostic = match expected {
                    CompileError => "Compile(",
                    BoundsError => "Runtime(StaticDataOutOfBounds)",
                    Success(_) => unreachable!(),
                };
                assert!(
                    reference_error.contains(diagnostic),
                    "{source:?}: {reference:?}"
                );
            }
        }
        {
            let engine = "native";
            let output = cli()
                .arg(&path)
                .args(["--cycle-limit", "200000000"])
                .output()
                .unwrap();
            let diagnostic = String::from_utf8_lossy(&output.stderr);
            match expected {
                Success(stdout) => {
                    assert!(output.status.success(), "{engine}: {source:?}: {output:?}");
                    assert_eq!(output.stdout, stdout, "{engine}: {source:?}");
                }
                CompileError => {
                    assert!(!output.status.success(), "{engine}: {source:?}: {output:?}");
                    assert!(output.stdout.is_empty(), "{engine}: {source:?}: {output:?}");
                    assert!(
                        diagnostic.contains("compilation failed"),
                        "{engine}: {source:?}: {output:?}"
                    );
                }
                BoundsError => {
                    assert_eq!(
                        output.status.code(),
                        Some(7),
                        "{engine}: {source:?}: {output:?}"
                    );
                    assert!(output.stdout.is_empty(), "{engine}: {source:?}: {output:?}");
                    assert!(
                        diagnostic.contains("status 7"),
                        "{engine}: {source:?}: {output:?}"
                    );
                }
            }
        }
    }
    // Whole-program compilation must suppress even an earlier output statement.
    {
        let engine = "native";
        let path = temp.source(b"?=42 .DATA:=[256]");
        let output = cli().arg(path).output().unwrap();
        assert!(!output.status.success(), "{engine}: {output:?}");
        assert!(output.stdout.is_empty(), "{engine}: {output:?}");
        assert!(
            String::from_utf8_lossy(&output.stderr).contains("compilation failed"),
            "{engine}: {output:?}"
        );
    }
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn constant_expressions_conform_to_reference() {
    // Expected values are calculated independently of the reference implementation.
    let successes: &[(&str, &[u8], &[u8])] = &[
        ("layout", b".STATE:=1 .NEXT:=.STATE+1 .WIDTH:=8 .HEIGHT:=8 .SIZE:=.WIDTH*.HEIGHT .BASE:=.SIZE+7 .ALIAS:=.BASE ?=.NEXT ?=() ?=.SIZE ?=() ?=.BASE ?=() ?=.ALIAS", b"2\n64\n71\n71"),
        ("long-names", b".ABCDEFGHIJKLMNOP:=2 .QRSTUVWXYZABCDEF:=3 .RESULT:=.ABCDEFGHIJKLMNOP+.QRSTUVWXYZABCDEF*4 ?=.RESULT", b"20"),
        ("wrap-and-sign", b".AA:=32767+1 .BB:=-32768-1 .CC:=30000*3 .DD:=-32768*-1 .EE:=1--2 .FF:=1+-2 ?=.AA ?=() ?=.BB ?=() ?=.CC ?=() ?=.DD ?=() ?=.EE ?=() ?=.FF", b"-32768\n32767\n24464\n-32768\n3\n-1"),
        ("forms", b"; comment\r\n\t.AA \t:=\t1+0; comment\r\n.AA2:=.AA+1 *=0 [ A=2 ] ?=.AA2", b"2"),
        ("procedure-label-data", b".ONE:=1+0 .TWO:=.ONE+1 .DATA:=[10,20,30] &=p [ ?=.DATA(.TWO) ] A=0 ^=.ONE A=A+1 %=A<.TWO [ #=.ONE ] p=() ?=A", b"302"),
    ];
    let failures: &[(&str, &[u8], Option<i32>)] = &[
        ("undefined", b".AA:=.MISSING", None),
        ("self", b".AA:=.AA", None),
        ("forward", b".AA:=.BB .BB:=1", None),
        ("duplicate", b".AA:=1 .AA:=2", None),
        ("mixed-duplicate", b".AA:=[1] .AA:=2", None),
        ("data-name", b".DATA:=[1] .AA:=.DATA", None),
        ("data-index", b".DATA:=[1] .AA:=.DATA(0)", None),
        ("literal-high", b".AA:=32768", Some(131)),
        ("literal-low", b".AA:=-32769", Some(131)),
        ("intermediate-literal", b".AA:=1+32768-1", Some(131)),
        ("adjacent-number", b".AA:=1.TWO", None),
        ("adjacent-name", b".BB:=1 .AA:=.BB.BB", None),
        ("incomplete", b".AA:=1+", None),
        ("double-plus", b".AA:=1++2", None),
        ("space-before", b".AA:=1 +2", None),
        ("space-after", b".AA:=1+ 2", None),
        ("tab", b".AA:=1+\t2", None),
        ("newline", b".AA:=1+\n2", None),
        ("crlf", b".AA:=1+\r\n2", None),
        ("minus-name", b".BB:=1 .AA:=-.BB", None),
        ("parentheses", b".AA:=(1+2)", None),
        ("division", b".AA:=1/2", None),
        ("remainder", b".AA:=1%2", None),
        ("comparison", b".AA:=1==2", None),
        ("character", b".AA:='A'", None),
        ("register", b".AA:=A", None),
        ("input", b".AA:=$", None),
        ("output", b".AA:=?", None),
        ("random", b".AA:=!", None),
        ("stack", b".AA:=~", None),
        ("comma", b".AA:=1,2", None),
        ("block", b"%=1 [ .AA:=1 ]", None),
        ("byte-expression", b".DATA:=[1+2]", None),
        ("byte-constant", b".AA:=1 .DATA:=[.AA]", None),
        ("label-range", b".AA:=0-1 ^=.AA", None),
    ];
    let temp = TestDir::new();
    for (name, source, expected) in successes {
        let path = temp.source(source);
        for is_reference in [true, false] {
            let mut command = if is_reference {
                Command::new(env!("CARGO_BIN_EXE_vtlxx"))
            } else {
                cli()
            };
            command.arg(&path).stdin(Stdio::null());
            if !is_reference {
                command.args(["--cycle-limit", "200000000"]);
            }
            let output = command.output().unwrap();
            assert_eq!(
                output.status.code(),
                Some(0),
                "{name} reference={is_reference}: {output:?}"
            );
            assert_eq!(
                &output.stdout, expected,
                "{name} reference={is_reference}: {output:?}"
            );
            assert!(
                output.stderr.is_empty(),
                "{name} reference={is_reference}: {output:?}"
            );
        }
    }
    for (name, source, status) in failures.iter().copied().chain(std::iter::once((
        "flush",
        &b"?=42 &=p [ A=1 ] .GOOD:=1 .BAD:=.GOOD+2+.MISSING"[..],
        None,
    ))) {
        let path = temp.source(source);
        for is_reference in [true, false] {
            let mut command = if is_reference {
                Command::new(env!("CARGO_BIN_EXE_vtlxx"))
            } else {
                cli()
            };
            command.arg(&path).stdin(Stdio::null());
            if !is_reference {
                command.args(["--cycle-limit", "200000000"]);
            }
            let output = command.output().unwrap();
            let diagnostic = String::from_utf8_lossy(&output.stderr);
            if is_reference {
                assert!(
                    !output.status.success() && diagnostic.contains("Compile("),
                    "{name} reference={is_reference}: {output:?}"
                );
                assert!(
                    output.stdout.is_empty(),
                    "{name} reference={is_reference}: {output:?}"
                );
            } else {
                assert!(
                    matches!(output.status.code(), Some(130 | 131)),
                    "{name} reference={is_reference}: {output:?}"
                );
                if let Some(code) = status {
                    assert_eq!(
                        output.status.code(),
                        Some(code),
                        "{name} reference={is_reference}: {output:?}"
                    );
                }
                assert!(
                    output.stdout.is_empty() && diagnostic.contains("compilation failed"),
                    "{name} reference={is_reference}: {output:?}"
                );
            }
        }
    }
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn batch_output_arrives_while_guest_is_running() {
    let temp = TestDir::new();
    let source = temp.source(b"?=\"prefix\" .LOOP:=1 ^=.LOOP #=.LOOP");
    {
        let engine = None::<&str>;
        let mut command = cli();
        command.arg(&source).args(["--cycle-limit", "1200000000"]);
        let mut child = TimedChild(
            command
                .stdin(Stdio::null())
                .stdout(Stdio::piped())
                .stderr(Stdio::piped())
                .spawn()
                .unwrap(),
        );
        let mut stdout = child.0.stdout.take().unwrap();
        let (tx, rx) = mpsc::channel();
        let reader = std::thread::spawn(move || {
            let mut prefix = [0; 6];
            let result = stdout.read_exact(&mut prefix);
            let _ = tx.send(result.map(|()| prefix));
        });
        let received = rx.recv_timeout(Duration::from_secs(20));
        let running = child.0.try_wait().unwrap().is_none();
        let _ = child.0.kill();
        let _ = child.0.wait();
        reader.join().unwrap();
        assert_eq!(received.unwrap().unwrap(), *b"prefix", "{engine:?}");
        assert!(
            running,
            "guest exited before prefix was observed: {engine:?}"
        );
    }
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn batch_output_and_failures_preserve_prefix_and_diagnostics() {
    let temp = TestDir::new();
    for (source, limit, status, stdout, diagnostic) in [
        (
            &b"?=\"first\" ?=\"second\""[..],
            "200000000",
            0,
            &b"firstsecond"[..],
            "",
        ),
        (b"?=\"prefix\" ?=1/0", "200000000", 3, b"prefix", "status 3"),
        (
            b"?=\"prefix\" .LOOP:=1 ^=.LOOP #=.LOOP",
            "2000000",
            126,
            b"prefix",
            "cycle limit exceeded",
        ),
        (
            b"?=\"prefix\" A=",
            "200000000",
            130,
            b"",
            "compilation failed",
        ),
    ] {
        let path = temp.source(source);
        let output = cli()
            .arg(path)
            .args(["--cycle-limit", limit])
            .output()
            .unwrap();
        assert_eq!(output.status.code(), Some(status), "{output:?}");
        assert_eq!(output.stdout, stdout, "{output:?}");
        let stderr = String::from_utf8_lossy(&output.stderr);
        if diagnostic.is_empty() {
            assert!(stderr.is_empty(), "{output:?}");
        } else {
            assert_eq!(stderr.matches(diagnostic).count(), 1, "{output:?}");
        }
    }
}

#[test]
#[cfg(target_os = "linux")]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn batch_output_failure_stops_guest_before_cycle_limit() {
    let temp = TestDir::new();
    let source = temp.source(b"?=\"prefix\" .LOOP:=1 ^=.LOOP #=.LOOP");
    let output = cli()
        .arg(source)
        .args(["--cycle-limit", "2000000"])
        .stdout(Stdio::from(
            fs::OpenOptions::new()
                .write(true)
                .open("/dev/full")
                .unwrap(),
        ))
        .output()
        .unwrap();
    assert_eq!(output.status.code(), Some(2), "{output:?}");
    let stderr = String::from_utf8_lossy(&output.stderr);
    assert!(stderr.contains("mos6502 host: guest output:"), "{output:?}");
    assert!(!stderr.contains("cycle limit exceeded"), "{output:?}");
}

#[test]
#[cfg(target_os = "windows")]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn closed_output_pipe_stops_guest() {
    let temp = TestDir::new();
    let source = temp.source(b"?=\"prefix\" .LOOP:=1 ^=.LOOP #=.LOOP");
    let mut child = cli()
        .arg(source)
        .args(["--cycle-limit", "2000000"])
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    drop(child.stdout.take());
    let output = child.wait_with_output().unwrap();
    assert_eq!(output.status.code(), Some(2), "{output:?}");
    let stderr = String::from_utf8_lossy(&output.stderr);
    assert!(stderr.contains("mos6502 host: guest output:"), "{output:?}");
    assert!(!stderr.contains("cycle limit exceeded"), "{output:?}");
}

#[test]
#[cfg(target_os = "linux")]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn busy_try_obeys_cycle_limit() {
    let temp = TestDir::new();
    let source = temp.source(b".LOOP:=1 ^=.LOOP A=` #=.LOOP");
    let mut child = TimedChild(
        cli()
            .arg(source)
            .args(["--interactive", "--cycle-limit", "2000000"])
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .spawn()
            .unwrap(),
    );
    assert_eq!(wait(&mut child.0).code(), Some(126));
}

struct TimedChild(Child);
impl Drop for TimedChild {
    fn drop(&mut self) {
        let _ = self.0.kill();
        let _ = self.0.wait();
    }
}
fn wait(child: &mut Child) -> std::process::ExitStatus {
    let deadline = Instant::now() + Duration::from_secs(20);
    loop {
        if let Some(status) = child.try_wait().unwrap() {
            return status;
        }
        assert!(Instant::now() < deadline, "CLI timed out");
        std::thread::sleep(Duration::from_millis(10));
    }
}

#[test]
#[cfg(target_os = "linux")]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn interactive_try_then_wait_streams_before_input() {
    let temp = TestDir::new();
    let source = temp.source(b"?=` ?=\"> \" A=$ ?=A B=$ ?=B");
    let mut child = TimedChild(
        cli()
            .arg(source)
            .arg("--interactive")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .spawn()
            .unwrap(),
    );
    let mut stdout = child.0.stdout.take().unwrap();
    let (tx, rx) = mpsc::channel();
    std::thread::spawn(move || {
        let mut byte = [0];
        while let Ok(1) = stdout.read(&mut byte) {
            if tx.send(byte[0]).is_err() {
                break;
            }
        }
    });
    for byte in b"0> " {
        assert_eq!(rx.recv_timeout(Duration::from_secs(20)).unwrap(), *byte);
    }
    assert!(rx.recv_timeout(Duration::from_millis(100)).is_err());
    let mut stdin = child.0.stdin.take().unwrap();
    stdin.write_all(&[0, 255]).unwrap();
    drop(stdin);
    for byte in b"255-1" {
        assert_eq!(rx.recv_timeout(Duration::from_secs(20)).unwrap(), *byte);
    }
    assert!(wait(&mut child.0).success());
    assert!(rx.recv_timeout(Duration::from_secs(2)).is_err());
}

#[test]
#[cfg(target_os = "linux")]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn interactive_compilation_failure_does_not_wait_for_stdin() {
    let temp = TestDir::new();
    let source = temp.source(b"A=$+");
    let mut child = TimedChild(
        cli()
            .arg(source)
            .arg("--interactive")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .spawn()
            .unwrap(),
    );
    assert_eq!(wait(&mut child.0).code(), Some(130));
    let mut output = Vec::new();
    child
        .0
        .stdout
        .take()
        .unwrap()
        .read_to_end(&mut output)
        .unwrap();
    assert!(output.is_empty());
}

// Exercise the real example in the native CI path, with deadlines even if input
// handling regresses into an endless polling loop.
#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn game_1024_batch_matches_reference() {
    let temp = TestDir::new();
    let input = temp.0.join("1024-input.bin");
    fs::write(&input, b"hJkLrQ").unwrap();
    let source = concat!(env!("CARGO_MANIFEST_DIR"), "/examples/1024.vtl");
    let mut reference = Command::new(env!("CARGO_BIN_EXE_vtlxx"));
    // Windows' Rust CLI only supports blocking Read, which cannot implement Try.
    // This finite input contains no NUL, so Wait returns the same bytes as Try.
    #[cfg(target_os = "windows")]
    let reference_source = {
        let original = fs::read_to_string(source).unwrap();
        assert_eq!(original.matches("X=`").count(), 1);
        let path = temp.0.join("reference.vtl");
        fs::write(&path, original.replace("X=`", "X=$")).unwrap();
        path
    };
    #[cfg(target_os = "linux")]
    let reference_source = PathBuf::from(source);
    reference
        .arg(reference_source)
        .stdin(Stdio::from(fs::File::open(&input).unwrap()));
    let mut native = cli();
    native
        .arg(source)
        .args(["--cycle-limit", "200000000", "--runtime-input"])
        .arg(&input);
    let reference = output_with_deadline(&mut reference);
    let native = output_with_deadline(&mut native);
    assert!(reference.status.success(), "{reference:?}");
    assert!(native.status.success(), "{native:?}");
    assert_eq!(reference.stdout, native.stdout);
}

// Repeat one move/restart sequence so this finite session exceeds the batch
// default even with directly generated Cell reads. Both input modes run
// exactly the same commands, with the same seed.
const CYCLE_LIMIT_GAME_INPUT: &[u8] = b"hJkLrhJkLrQ";

#[test]
#[cfg(target_os = "linux")]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn cycle_defaults_and_explicit_limits_apply_to_finite_workload() {
    let temp = TestDir::new();
    let input = temp.0.join("1024-input.bin");
    fs::write(&input, CYCLE_LIMIT_GAME_INPUT).unwrap();
    let source = concat!(env!("CARGO_MANIFEST_DIR"), "/examples/1024.vtl");
    let mut outputs = Vec::new();
    for (interactive, limit) in [
        (false, None),
        (true, Some("4000000")),
        (false, Some("200000000")),
        (true, None),
    ] {
        let mut command = cli();
        command.arg(source).args(["--seed", "4660"]);
        if interactive {
            command.arg("--interactive").stdin(Stdio::piped());
        } else {
            command.arg("--runtime-input").arg(&input);
        }
        if let Some(limit) = limit {
            command.args(["--cycle-limit", limit]);
        }
        outputs.push(output_with_input_and_deadline(
            &mut command,
            interactive.then_some(CYCLE_LIMIT_GAME_INPUT),
        ));
    }
    assert_eq!(outputs[0].status.code(), Some(126), "{:?}", outputs[0]);
    assert_eq!(outputs[1].status.code(), Some(126), "{:?}", outputs[1]);
    assert!(outputs[2].status.success(), "{:?}", outputs[2]);
    assert!(outputs[3].status.success(), "{:?}", outputs[3]);
    assert_eq!(outputs[2].stdout, outputs[3].stdout);
}

#[test]
#[cfg(target_os = "windows")]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn batch_cycle_defaults_and_explicit_limit_apply_to_finite_workload() {
    let temp = TestDir::new();
    let input = temp.0.join("1024-input.bin");
    fs::write(&input, CYCLE_LIMIT_GAME_INPUT).unwrap();
    let source = concat!(env!("CARGO_MANIFEST_DIR"), "/examples/1024.vtl");
    let run = |limit: Option<&str>| {
        let mut command = cli();
        command
            .arg(source)
            .args(["--seed", "4660", "--runtime-input"])
            .arg(&input);
        if let Some(limit) = limit {
            command.args(["--cycle-limit", limit]);
        }
        output_with_deadline(&mut command)
    };
    let default = run(None);
    assert_eq!(default.status.code(), Some(126), "{default:?}");
    let explicit = run(Some("200000000"));
    assert!(explicit.status.success(), "{explicit:?}");
}

fn output_with_deadline(command: &mut Command) -> Output {
    output_with_input_and_deadline(command, None)
}

fn output_with_input_and_deadline(command: &mut Command, input: Option<&[u8]>) -> Output {
    let mut child = TimedChild(
        command
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .spawn()
            .unwrap(),
    );
    if let Some(input) = input {
        child.0.stdin.take().unwrap().write_all(input).unwrap();
    }
    let mut stdout = child.0.stdout.take().unwrap();
    let mut stderr = child.0.stderr.take().unwrap();
    let out = std::thread::spawn(move || {
        let mut bytes = Vec::new();
        stdout.read_to_end(&mut bytes).unwrap();
        bytes
    });
    let err = std::thread::spawn(move || {
        let mut bytes = Vec::new();
        stderr.read_to_end(&mut bytes).unwrap();
        bytes
    });
    let status = wait(&mut child.0);
    Output {
        status,
        stdout: out.join().unwrap(),
        stderr: err.join().unwrap(),
    }
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn nes_cli_settings_build_identical_complete_roms_without_running_guest() {
    let temp = TestDir::new();
    let src_dir = temp.0.join("src");
    fs::create_dir(&src_dir).unwrap();
    let chr: Vec<u8> = (0..8192).map(|i| (i * 37) as u8).collect();
    fs::write(src_dir.join("tiles.chr"), &chr).unwrap();
    fs::write(temp.0.join("tiles.chr"), vec![0x55; 8192]).unwrap();
    let program = b"&=handler,8 [ :=$2001,21 ] ?=\"guest must not run\"";
    let source = src_dir.join("game.vtl");
    fs::write(&source, program).unwrap();
    let build = |args: &[&str]| {
        let output = output_with_deadline(cli().current_dir(&temp.0).arg(&source).args(args));
        assert!(output.status.success(), "{output:?}");
        assert!(!String::from_utf8_lossy(&output.stdout).contains("guest must not run"));
        output
    };
    let first = build(&[
        "--target",
        "nes-nrom",
        "--chr",
        "src/tiles.chr",
        "--mirroring",
        "vertical",
        "--nmi",
        "handler",
        "-o",
        "cli.nes",
    ]);
    assert!(String::from_utf8_lossy(&first.stdout).contains("cli.nes"));
    let cli_rom = fs::read(temp.0.join("cli.nes")).unwrap();
    assert_eq!(cli_rom.len(), 40976);
    assert_eq!(&cli_rom[..16], b"NES\x1a\x02\x01\x01\0\0\0\0\0\0\0\0\0");
    assert_eq!(&cli_rom[16 + 32768..], chr);
    // The NMI vector must reach a runtime wrapper which calls the compiled
    // handler, and reset's driver call must point into the compiled arena.
    let handler = cli_rom[16..16 + 32768]
        .windows(6)
        .position(|w| w == [0xa9, 21, 0x8d, 0x01, 0x20, 0x60])
        .unwrap() as u16
        + 0x8000;
    let vector = u16::from_le_bytes([cli_rom[32778], cli_rom[32779]]);
    let wrapper = 16 + usize::from(vector - 0x8000);
    let call = [0x20, handler as u8, (handler >> 8) as u8];
    assert!(cli_rom[wrapper..wrapper + 32].windows(3).any(|w| w == call));
    assert!(
        cli_rom[16..16 + 0x1ffa].windows(3).any(|w| {
            w[0] == 0x20 && (0x9ffa..0xfffa).contains(&u16::from_le_bytes([w[1], w[2]]))
        })
    );
    let configured = [
        b";@target nes-nrom\n;@chr tiles.chr\n;@mirroring vertical\n;@nmi handler\n".as_slice(),
        program,
    ]
    .concat();
    fs::write(&source, &configured).unwrap();
    let second = build(&[]);
    assert!(String::from_utf8_lossy(&second.stdout).contains("game.nes"));
    assert_eq!(fs::read(src_dir.join("game.nes")).unwrap(), cli_rom);
    let conflicting = [
        b";@target nes-nrom\n;@chr missing.chr\n;@mirroring horizontal\n;@nmi other\n".as_slice(),
        program,
    ]
    .concat();
    fs::write(&source, &conflicting).unwrap();
    build(&[
        "--chr",
        "src/tiles.chr",
        "--mirroring",
        "vertical",
        "--nmi",
        "handler",
        "-o",
        "override.nes",
    ]);
    assert_eq!(fs::read(temp.0.join("override.nes")).unwrap(), cli_rom);
    assert_eq!(fs::read(&source).unwrap(), conflicting);
    assert_eq!(fs::read(src_dir.join("tiles.chr")).unwrap(), chr);
    fs::write(&source, program).unwrap();
    build(&[
        "--target",
        "nes-nrom",
        "--chr",
        "src/tiles.chr",
        "-o",
        "unregistered.nes",
    ]);
    let unregistered = fs::read(temp.0.join("unregistered.nes")).unwrap();
    assert_eq!(unregistered[6], 0);
    assert_ne!(&unregistered[32778..32780], &cli_rom[32778..32780]);
    let empty_vector = u16::from_le_bytes([unregistered[32778], unregistered[32779]]);
    assert_eq!(unregistered[16 + usize::from(empty_vector - 0x8000)], 0x40);
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn nes_builds_over_four_million_cycles_are_only_limited_on_request() {
    let temp = TestDir::new();
    let program = "&=handler,8 [ :=$2001,21 ] A=1\n";
    let source = temp.source(program.as_bytes());
    let rom = temp.0.join("out.nes");
    fs::write(temp.0.join("tiles.chr"), vec![0xa5; 8192]).unwrap();
    let build = |from_header: bool, limit: Option<&str>| {
        let mut command = cli();
        command
            .current_dir(&temp.0)
            .arg(&source)
            .arg("-o")
            .arg(&rom);
        if !from_header {
            command.args([
                "--target",
                "nes-nrom",
                "--chr",
                "tiles.chr",
                "--nmi",
                "handler",
            ]);
        }
        if let Some(limit) = limit {
            command.args(["--cycle-limit", limit]);
        }
        output_with_deadline(&mut command)
    };
    let take_success = |result: Output| {
        assert!(result.status.success(), "{result:?}");
        let bytes = fs::read(&rom).unwrap();
        fs::remove_file(&rom).unwrap();
        bytes
    };
    // Short control: the registered NMI must call the named handler containing
    // LDA #21; STA $2001; RTS, and include the supplied CHR, not merely produce a file.
    let expected = take_success(build(false, Some("4000000")));
    assert_eq!(expected.len(), 40976);
    assert_eq!(&expected[..6], b"NES\x1a\x02\x01");
    assert_eq!(&expected[32784..], &[0xa5; 8192]);
    let prg = &expected[16..32784];
    let handler = 0x8000
        + prg
            .windows(6)
            .position(|w| w == [0xa9, 21, 0x8d, 1, 0x20, 0x60])
            .unwrap() as u16;
    let vector = usize::from(u16::from_le_bytes([prg[0x7ffa], prg[0x7ffb]]) - 0x8000);
    let [lo, hi] = handler.to_le_bytes();
    assert!(
        prg[vector..vector + 32]
            .windows(3)
            .any(|w| w == [0x20, lo, hi])
    );

    for from_header in [false, true] {
        let header = if from_header {
            ";@target nes-nrom\n;@chr tiles.chr\n;@nmi handler\n"
        } else {
            ""
        };
        // The long trailing comment costs compile cycles but emits no code.
        fs::write(
            &source,
            format!("{header}{program};{}\n", "x".repeat(50_000)),
        )
        .unwrap();
        let rejected = build(from_header, Some("4000000"));
        assert!(!rejected.status.success());
        assert!(
            String::from_utf8_lossy(&rejected.stderr).contains("compile cycle limit at"),
            "{rejected:?}"
        );
        assert!(!rom.exists());
        assert_eq!(take_success(build(from_header, None)), expected);
        assert_eq!(take_success(build(from_header, Some("20000000"))), expected);
    }
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn nes_unicode_paths_and_crlf_source() {
    let temp = TestDir::new();
    let directory = temp.0.join("空白 folder");
    fs::create_dir(&directory).unwrap();
    let chr = directory.join("素材 tiles.chr");
    let source = directory.join("入力 game.vtl");
    fs::write(&chr, vec![0x5a; 8192]).unwrap();
    let prefix = ";@target nes-nrom\n;@chr 素材 tiles.chr\nA=1\n";
    fs::write(&source, prefix).unwrap();
    let first = directory.join("結果 one.nes");
    let output = output_with_deadline(cli().arg(&source).arg("-o").arg(&first));
    assert!(output.status.success(), "{output:?}");
    let expected = fs::read(&first).unwrap();
    assert_eq!(expected.len(), 40976);
    assert_eq!(&expected[32784..], vec![0x5a; 8192]);
    fs::write(&source, prefix.replace('\n', "\r\n")).unwrap();
    let second = directory.join("結果 two.nes");
    let output = output_with_deadline(cli().arg(&source).arg("-o").arg(&second));
    assert!(output.status.success(), "{output:?}");
    assert_eq!(fs::read(second).unwrap(), expected);
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn nes_cli_rejects_invalid_inputs_without_publishing() {
    let temp = TestDir::new();
    let source = temp.source(b"A=1");
    let chr = temp.0.join("tiles.chr");
    let output = temp.0.join("out.nes");
    let run = |extra: &[&str]| {
        output_with_deadline(
            cli()
                .arg(&source)
                .args(["--target", "nes-nrom", "--chr"])
                .arg(&chr)
                .arg("-o")
                .arg(&output)
                .args(extra),
        )
    };
    fs::remove_file(&source).unwrap();
    let missing_source = run(&[]);
    assert!(!missing_source.status.success());
    assert!(String::from_utf8_lossy(&missing_source.stderr).contains("source"));
    assert!(!output.exists());
    fs::write(&source, b";@mirroring diagonal\nA=1").unwrap();
    let invalid = run(&[]);
    assert!(!invalid.status.success());
    assert!(String::from_utf8_lossy(&invalid.stderr).contains("mirroring"));
    assert!(!output.exists());
    fs::write(&source, b"A=1").unwrap();
    for size in [8191, 8193] {
        fs::write(&chr, vec![0; size]).unwrap();
        let result = run(&[]);
        assert!(!result.status.success(), "{result:?}");
        assert!(
            String::from_utf8_lossy(&result.stderr)
                .to_ascii_lowercase()
                .contains("chr"),
            "{result:?}"
        );
        assert!(!output.exists());
    }
    fs::write(&chr, vec![0; 8192]).unwrap();
    fs::remove_file(&chr).unwrap();
    let missing = run(&[]);
    assert!(!missing.status.success(), "{missing:?}");
    assert!(
        String::from_utf8_lossy(&missing.stderr)
            .to_ascii_lowercase()
            .contains("chr")
    );
    assert!(!output.exists());
    fs::write(&chr, vec![0; 8192]).unwrap();
    for (bytes, options, diagnostic) in [
        (b"A=".as_slice(), vec![], "$82: syntax error"),
        (
            b"?=42 &=handler8 [ ]".as_slice(),
            vec!["--nmi", "handler"],
            "$82: syntax error",
        ),
        (
            b"&=handler,8 [ ]".as_slice(),
            vec!["--nmi", "handler,8"],
            "invalid nmi value",
        ),
        (
            b"A=1".as_slice(),
            vec!["--nmi", "missing"],
            "$85: external entry",
        ),
        (b"A=1".as_slice(), vec!["--cycle-limit", "1"], "cycle limit"),
    ] {
        fs::write(&source, bytes).unwrap();
        let result = run(&options);
        assert!(!result.status.success(), "{result:?}");
        assert!(
            String::from_utf8_lossy(&result.stderr).contains(diagnostic),
            "{result:?}"
        );
        assert!(!output.exists());
    }
    fs::write(&source, vec![b' '; 65536]).unwrap();
    let oversized = run(&[]);
    assert!(!oversized.status.success());
    assert!(String::from_utf8_lossy(&oversized.stderr).contains("maximum supported length"));
    assert!(!output.exists());
    let arena = format!(".DATA:=[{}]", vec!["0"; 24577].join(","));
    fs::write(&source, arena).unwrap();
    let overflow = run(&["--cycle-limit", "100000000"]);
    assert!(!overflow.status.success(), "{overflow:?}");
    assert!(
        String::from_utf8_lossy(&overflow.stderr).contains("$84: compiler resource error"),
        "{overflow:?}"
    );
    assert!(!output.exists());
}

#[test]
#[cfg(target_os = "linux")]
fn nes_cli_preserves_existing_outputs_and_links() {
    use std::os::unix::fs::symlink;
    let temp = TestDir::new();
    let source = temp.source(b"A=1");
    let chr = temp.0.join("tiles.chr");
    fs::write(&chr, vec![42; 8192]).unwrap();
    let existing = temp.0.join("existing.nes");
    fs::write(&existing, b"keep").unwrap();
    let empty = temp.0.join("empty.nes");
    fs::write(&empty, b"").unwrap();
    let hard = temp.0.join("hard.nes");
    fs::hard_link(&source, &hard).unwrap();
    let sym = temp.0.join("sym.nes");
    symlink(&chr, &sym).unwrap();
    let dangling = temp.0.join("dangling.nes");
    symlink(temp.0.join("missing"), &dangling).unwrap();
    for path in [&existing, &empty, &source, &chr, &hard, &sym, &dangling] {
        let result = output_with_deadline(
            cli()
                .arg(&source)
                .args(["--target", "nes-nrom", "--chr"])
                .arg(&chr)
                .arg("-o")
                .arg(path),
        );
        assert!(!result.status.success(), "{path:?}: {result:?}");
        assert!(!result.stderr.is_empty());
    }
    assert_eq!(fs::read(existing).unwrap(), b"keep");
    assert_eq!(fs::read(empty).unwrap(), b"");
    assert_eq!(fs::read(&source).unwrap(), b"A=1");
    assert_eq!(fs::read(&chr).unwrap(), vec![42; 8192]);
    assert!(fs::symlink_metadata(sym).unwrap().file_type().is_symlink());
    assert!(
        fs::symlink_metadata(dangling)
            .unwrap()
            .file_type()
            .is_symlink()
    );
}

#[test]
#[cfg(target_os = "windows")]
fn nes_cli_preserves_existing_outputs_and_hardlinks() {
    let temp = TestDir::new();
    let source = temp.source(b"A=1");
    let chr = temp.0.join("tiles.chr");
    fs::write(&chr, vec![42; 8192]).unwrap();
    let existing = temp.0.join("existing.nes");
    fs::write(&existing, b"keep").unwrap();
    let hard = temp.0.join("hard.nes");
    fs::hard_link(&source, &hard).unwrap();
    let uppercase = temp.0.join("EXISTING.NES");
    let relative = PathBuf::from("existing.nes");
    for path in [&existing, &source, &chr, &hard, &uppercase, &relative] {
        let result = output_with_deadline(
            cli()
                .current_dir(&temp.0)
                .arg(&source)
                .args(["--target", "nes-nrom", "--chr"])
                .arg(&chr)
                .arg("-o")
                .arg(path),
        );
        assert_eq!(result.status.code(), Some(2), "{path:?}: {result:?}");
        assert!(!result.stderr.is_empty());
    }
    assert_eq!(fs::read(existing).unwrap(), b"keep");
    assert_eq!(fs::read(source).unwrap(), b"A=1");
    assert_eq!(fs::read(chr).unwrap(), vec![42; 8192]);
}
