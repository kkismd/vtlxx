use std::ffi::{OsStr, OsString};
use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Command, Output, Stdio};
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::{SystemTime, UNIX_EPOCH};

const CYCLE_LIMIT: &str = "2000000";
static NEXT_TEMP_ID: AtomicU64 = AtomicU64::new(0);

struct TempDir(PathBuf);

impl TempDir {
    fn new() -> Result<Self, String> {
        let nonce = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map_err(|error| format!("temporary directory clock: {error}"))?
            .as_nanos();
        let path = std::env::temp_dir().join(format!(
            "vtlxx-runtime-sim65-{}-{nonce}-{}",
            std::process::id(),
            NEXT_TEMP_ID.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&path)
            .map_err(|error| format!("create temporary directory {}: {error}", path.display()))?;
        Ok(Self(path))
    }
}

impl Drop for TempDir {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn run_tool(tool: &str, stage: &str, args: &[&OsStr], input: &[u8]) -> Result<Output, String> {
    let mut child = Command::new(tool)
        .args(args)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|error| format!("{stage}: could not start {tool}: {error}"))?;
    if !input.is_empty() {
        use std::io::Write;
        child
            .stdin
            .take()
            .expect("piped stdin")
            .write_all(input)
            .map_err(|error| format!("{stage}: could not write stdin to {tool}: {error}"))?;
    }
    child
        .wait_with_output()
        .map_err(|error| format!("{stage}: could not collect {tool} output: {error}"))
}

fn require_success(stage: &str, tool: &str, output: &Output) -> Result<(), String> {
    if output.status.success() {
        return Ok(());
    }
    Err(format!(
        "{stage}: {tool} exited with {}\nstdout: {}\nstderr: {}",
        output.status,
        String::from_utf8_lossy(&output.stdout),
        String::from_utf8_lossy(&output.stderr)
    ))
}

fn build_and_run(fixture: &str, probe_case: Option<u8>) -> Result<Output, String> {
    build_and_run_with_input(fixture, probe_case, &[])
}

fn build_and_run_with_input(
    fixture: &str,
    probe_case: Option<u8>,
    input: &[u8],
) -> Result<Output, String> {
    build_and_run_configured(fixture, probe_case, input, false)
}

fn build_and_run_configured(
    fixture: &str,
    probe_case: Option<u8>,
    input: &[u8],
    scripted: bool,
) -> Result<Output, String> {
    let root = Path::new(env!("CARGO_MANIFEST_DIR"));
    let sources = [
        root.join("tests/fixtures/sim65")
            .join(format!("{fixture}.s")),
        root.join("6502/target/zp_layout.s"),
        root.join("6502/runtime/state.s"),
        root.join("6502/runtime/primitives.s"),
        root.join("6502/runtime/arithmetic.s"),
        root.join(if scripted {
            "6502/target/sim65_scripted_adapter.s"
        } else {
            "6502/target/sim65_adapter.s"
        }),
    ];
    let fixture_include = root.join("tests/fixtures/sim65");
    let case_define = probe_case.map(|case| OsString::from(format!("TEST_CASE={case}")));
    let temp = TempDir::new()?;
    let mut objects = Vec::new();
    for (index, source) in sources.iter().enumerate() {
        let object = temp.0.join(format!("{index}.o"));
        let mut args = vec![
            OsStr::new("-t"),
            OsStr::new("sim6502"),
            OsStr::new("-I"),
            fixture_include.as_os_str(),
        ];
        if probe_case.is_some() && source.ends_with("6502/runtime/state.s") {
            args.extend([OsStr::new("-D"), OsStr::new("RT_TEST_PROBE")]);
        }
        if probe_case.is_some() && source.ends_with("6502/target/sim65_adapter.s") {
            args.extend([OsStr::new("-D"), OsStr::new("ENTROPY16_TEST")]);
        }
        if let Some(case_define) = &case_define
            && index == 0
        {
            args.extend([OsStr::new("-D"), case_define.as_os_str()]);
        }
        if matches!(probe_case, Some(11 | 12)) && source.ends_with("6502/target/sim65_adapter.s") {
            args.extend([OsStr::new("-D"), OsStr::new("ENTROPY16_TEST_VALUE=$0001")]);
        }
        args.extend([source.as_os_str(), OsStr::new("-o"), object.as_os_str()]);
        let output = run_tool("ca65", "assemble", &args, &[])?;
        require_success("assemble", "ca65", &output)?;
        objects.push(object);
    }

    let executable = temp.0.join("runtime.prg");
    let mut args: Vec<&OsStr> = vec![
        OsStr::new("-t"),
        OsStr::new("sim6502"),
        OsStr::new("-o"),
        executable.as_os_str(),
    ];
    args.extend(objects.iter().map(|object| object.as_os_str()));
    args.push(OsStr::new("sim6502.lib"));
    let output = run_tool("ld65", "link", &args, &[])?;
    require_success("link", "ld65", &output)?;

    run_tool(
        "sim65",
        "sim65 execute",
        &[
            OsStr::new("-x"),
            OsStr::new(CYCLE_LIMIT),
            executable.as_os_str(),
        ],
        input,
    )
}

fn expect(fixture: &str, status: i32, stdout: &[u8]) {
    let output = build_and_run(fixture, None).unwrap();
    assert_eq!(output.status.code(), Some(status), "{fixture}: {output:?}");
    assert_eq!(output.stdout, stdout, "{fixture}: {output:?}");
}

fn expect_probe(case: u8, status: i32) {
    let output = build_and_run("runtime_probe", Some(case)).unwrap();
    assert_eq!(
        output.status.code(),
        Some(status),
        "case {case}: {output:?}"
    );
    assert_eq!(output.stdout, b"K", "case {case}: {output:?}");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn runtime_state_and_ring_aliases() {
    expect(
        "runtime_state",
        0,
        b"0,0,0,0,4660,22136,4660,22136,22136,4660,22136,0,0,0,0",
    );
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn register_byte_access_and_stack_limits() {
    for (case, status) in [(1, 0), (2, 2), (3, 1)] {
        let output = build_and_run("runtime_reg_byte", Some(case)).unwrap();
        assert_eq!(
            output.status.code(),
            Some(status),
            "case {case}: {output:?}"
        );
        assert_eq!(output.stdout, b"K", "case {case}: {output:?}");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn direct_byte_access_preserves_stack_and_guards() {
    for (case, status) in [(1, 0), (2, 1), (3, 1), (4, 1)] {
        let output = build_and_run("runtime_byte", Some(case)).unwrap();
        assert_eq!(
            output.status.code(),
            Some(status),
            "case {case}: {output:?}"
        );
        assert_eq!(output.stdout, b"K", "case {case}: {output:?}");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn static_byte_read_checks_bounds_and_preserves_stack_on_failure() {
    for (case, status) in [(1, 0), (2, 0), (3, 7), (4, 7), (5, 7), (6, 7), (7, 1)] {
        let output = build_and_run("runtime_static", Some(case)).unwrap();
        assert_eq!(
            output.status.code(),
            Some(status),
            "case {case}: {output:?}"
        );
        assert_eq!(output.stdout, b"K", "case {case}: {output:?}");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn storage_all_cells_aliases_and_reinitialization() {
    expect("runtime_storage", 0, b"");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn storage_byte_views_share_cells_and_preserve_stack() {
    expect("runtime_storage_byte", 0, b"");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn storage_byte_read_and_whole_cell_store_abort_on_underflow() {
    expect("runtime_storage_byte_read_underflow", 1, b"");
    expect("runtime_storage_write_underflow", 1, b"");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn arithmetic_matches_signed_cell_edges() {
    expect(
        "runtime_arithmetic",
        0,
        b"-32768,32767,-32768,-2,-2,-1,1,-32768,0",
    );
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn shared_arithmetic_is_independent_of_runtime_initialization() {
    expect("runtime_shared_arithmetic", 0, b"K");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn binary_arithmetic_wrappers_preserve_stack_contract() {
    for case in 1..=9 {
        let output = build_and_run("runtime_binary_contract", Some(case)).unwrap();
        let status = if case <= 6 { 1 } else { 0 };
        assert_eq!(
            output.status.code(),
            Some(status),
            "case {case}: {output:?}"
        );
        assert_eq!(output.stdout, b"K", "case {case}: {output:?}");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn bitwise_truth_tables_cover_all_cell_bits() {
    expect("runtime_bitwise", 0, b"K");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn bitwise_wrappers_preserve_stack_contract() {
    for case in 1..=9 {
        let output = build_and_run("runtime_bitwise_contract", Some(case)).unwrap();
        let status = if case <= 6 { 1 } else { 0 };
        assert_eq!(
            output.status.code(),
            Some(status),
            "case {case}: {output:?}"
        );
        assert_eq!(output.stdout, b"K", "case {case}: {output:?}");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn comparisons_are_signed_and_normalized() {
    expect("runtime_comparisons", 0, b"1,0,1,0,1,0,0,1,0,1,0,1");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn output_formats_numbers_and_low_byte_character() {
    expect("runtime_output", 0, b"0,-12,32767,-32768,A");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn sixteen_stack_cells_fit() {
    expect(
        "runtime_stack_16",
        0,
        b"15,14,13,12,11,10,9,8,7,6,5,4,3,2,1,0",
    );
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn fatal_errors_halt_with_distinct_status() {
    for (fixture, status) in [
        ("runtime_underflow", 1),
        ("runtime_overflow", 2),
        ("runtime_div_zero", 3),
        ("runtime_rem_zero", 4),
    ] {
        expect(fixture, status, b"");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn fatal_helpers_preserve_committed_operands_and_depth() {
    for (case, status) in [
        (1, 1),
        (2, 2),
        (3, 3),
        (4, 4),
        (5, 1),
        (6, 1),
        (8, 2),
        (10, 2),
        (9, 5),
        (11, 0),
        (12, 0),
    ] {
        expect_probe(case, status);
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn read_char_overflow_does_not_consume_transport_input() {
    let output = build_and_run_with_input("runtime_probe", Some(7), b"Z").unwrap();
    assert_eq!(output.status.code(), Some(2), "{output:?}");
    assert_eq!(output.stdout, b"K", "{output:?}");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn try_read_char_overflow_precedes_unsupported_provider() {
    expect_probe(13, 2);
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn try_read_char_commits_each_event_once_and_shares_sticky_eof() {
    let output = build_and_run_configured("runtime_try_sequence", None, &[], true).unwrap();
    assert_eq!(output.status.code(), Some(0), "{output:?}");
    assert_eq!(output.stdout, b"K", "{output:?}");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn try_read_char_fatal_preserves_stack_and_eof_state() {
    let output = build_and_run_configured("runtime_try_fatal", Some(1), &[], true).unwrap();
    assert_eq!(output.status.code(), Some(6), "{output:?}");
    assert_eq!(output.stdout, b"K", "{output:?}");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn wait_and_try_share_order_nul_and_eof_session() {
    let output = build_and_run_configured("runtime_try_mixed", None, &[], true).unwrap();
    assert_eq!(output.status.code(), Some(0), "{output:?}");
    assert_eq!(output.stdout, b"K", "{output:?}");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn scripted_try_capacity_checks_depth_before_eof_or_provider() {
    for (case, status) in [(15, 0), (16, 2), (17, 2)] {
        let output =
            build_and_run_configured("runtime_try_capacity", Some(case), &[], true).unwrap();
        assert_eq!(
            output.status.code(),
            Some(status),
            "case {case}: {output:?}"
        );
        assert_eq!(output.stdout, b"K", "case {case}: {output:?}");
    }
}
