use std::ffi::OsStr;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Command, Output, Stdio};
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::{SystemTime, UNIX_EPOCH};

const CYCLE_LIMIT: &str = "30000000";
static NEXT_TEMP_ID: AtomicU64 = AtomicU64::new(0);

struct TempDir(PathBuf);

impl TempDir {
    fn new() -> Result<Self, String> {
        let nonce = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map_err(|error| format!("temporary directory clock: {error}"))?
            .as_nanos();
        let path = std::env::temp_dir().join(format!(
            "vtlxx-backend-sim65-{}-{nonce}-{}",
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

fn run_tool(tool: &str, stage: &str, args: &[&OsStr]) -> Result<Output, String> {
    let child = Command::new(tool)
        .args(args)
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|error| format!("{stage}: could not start {tool}: {error}"))?;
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

fn build_and_run(case: u8) -> Result<Output, String> {
    let root = Path::new(env!("CARGO_MANIFEST_DIR"));
    let sources = [
        root.join("tests/fixtures/sim65/backend_probe.s"),
        root.join("6502/compiler/session.s"),
        root.join("6502/compiler/arena.s"),
        root.join("6502/compiler/emitter.s"),
        root.join("6502/compiler/owner.s"),
        root.join("6502/compiler/binding.s"),
        root.join("6502/target/zp_layout.s"),
        root.join("6502/runtime/state.s"),
        root.join("6502/runtime/primitives.s"),
        root.join("6502/runtime/arithmetic.s"),
        root.join("6502/target/sim65_adapter.s"),
    ];
    let fixture_include = root.join("tests/fixtures/sim65");
    let temp = TempDir::new()?;
    let mut objects = Vec::new();
    let case_define = format!("TEST_CASE={case}");
    for (index, source) in sources.iter().enumerate() {
        let object = temp.0.join(format!("{index}.o"));
        let mut args = vec![
            OsStr::new("-t"),
            OsStr::new("sim6502"),
            OsStr::new("-I"),
            fixture_include.as_os_str(),
        ];
        if index == 0 {
            args.extend([OsStr::new("-D"), OsStr::new(&case_define)]);
        }
        args.extend([source.as_os_str(), OsStr::new("-o"), object.as_os_str()]);
        let output = run_tool("ca65", "assemble", &args)?;
        require_success("assemble", "ca65", &output)?;
        objects.push(object);
    }

    let executable = temp.0.join("backend.prg");
    let mut args: Vec<&OsStr> = vec![
        OsStr::new("-t"),
        OsStr::new("sim6502"),
        OsStr::new("-o"),
        executable.as_os_str(),
    ];
    args.extend(objects.iter().map(|object| object.as_os_str()));
    args.push(OsStr::new("sim6502.lib"));
    let output = run_tool("ld65", "link", &args)?;
    require_success("link", "ld65", &output)?;

    run_tool(
        "sim65",
        "sim65 execute",
        &[
            OsStr::new("-x"),
            OsStr::new(CYCLE_LIMIT),
            executable.as_os_str(),
        ],
    )
}

fn expect(case: u8, stdout: &[u8]) {
    let output = build_and_run(case).unwrap();
    assert_eq!(output.status.code(), Some(0), "case {case}: {output:?}");
    assert_eq!(output.stdout, stdout, "case {case}: {output:?}");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn emitted_native_code_executes_fixed_templates() {
    expect(1, b"42K");
    expect(2, b"BK");
    expect(3, b"ZNK");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn patch_range_and_arena_boundaries() {
    for case in 4..=7 {
        expect(case, b"K");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn completed_owner_binding_and_owner_local_labels() {
    for case in 8..=9 {
        expect(case, b"K");
    }
    expect(10, b"LK");
    for case in 11..=13 {
        expect(case, b"K");
    }
    expect(15, b"K");
    expect(16, b"K");
    expect(17, b"QK");
    for case in 35..=39 {
        expect(case, b"K");
    }
    expect(41, b"K");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn register_templates_cover_index_bounds_and_reserve_failure() {
    expect(18, b"AZK");
    expect(19, b"K");
    expect(40, b"K");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn binding_availability_query_is_non_destructive() {
    for case in [20, 42, 43] {
        expect(case, b"K");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn code_arena_u16_wrap_and_completion_publication() {
    expect(21, b"K");
    expect(22, b"K");
    expect(28, b"K");
    for case in 44..=52 {
        expect(case, b"K");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn static_data_skip_read_and_completion_guards() {
    expect(29, b"A255K");
    for case in 30..=34 {
        expect(case, b"K");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn bounded_pending_patch_registry() {
    for case in 53..=57 {
        expect(case, b"K");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn byte_templates_and_owner_contract() {
    for case in 58..=71 {
        expect(case, b"K");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn indexed_byte_templates_and_owner_contract() {
    for case in 72..=78 {
        expect(case, b"K");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn indexed_generated_bytes_match_address_and_cycle_model() {
    let output = build_and_run(79).unwrap();
    assert_eq!(output.status.code(), Some(0));
    assert_eq!(output.stdout.len(), 41);
    assert_eq!(output.stdout[40], b'K');
    let bytes = &output.stdout[..40];
    let cell_a = bytes[1];
    for (n, base) in [0_u16, 255, 256, 65535].into_iter().enumerate() {
        for op in 0..2 {
            let code = &bytes[(n * 2 + op) * 5..][..5];
            assert_eq!(
                code,
                &[
                    0xa4,
                    cell_a + 50 * op as u8,
                    if op == 0 { 0xb9 } else { 0x99 },
                    base as u8,
                    (base >> 8) as u8
                ]
            );
            for index in [0_u8, 1, 255] {
                // Execute the emitted bytes with the independent NMOS CPU model.
                let expected = ((u32::from(base) + u32::from(index)) & 0xffff) as u16;
                let mut bus = TraceBus {
                    bytes: vec![0; 65536],
                    accesses: Vec::new(),
                };
                bus.bytes[0x8000..0x8005].copy_from_slice(code);
                bus.bytes[usize::from(expected)] = 0x3c;
                bus.bytes[usize::from(code[1])] = index;
                let mut cpu = mos6502::cpu::CPU::new(bus, mos6502::instruction::Nmos6502);
                cpu.registers.program_counter = 0x8000;
                cpu.registers.accumulator = 0x5a;
                assert!(cpu.single_step());
                assert!(cpu.single_step());
                assert_eq!(cpu.registers.program_counter, 0x8005);
                let accesses: Vec<_> = cpu
                    .memory
                    .accesses
                    .iter()
                    .copied()
                    .filter(|(_, addr, _)| !(0x8000..0x8005).contains(addr))
                    .collect();
                let value = if op == 0 { 0x3c } else { 0x5a };
                assert_eq!(
                    accesses,
                    [
                        (false, u16::from(code[1]), index),
                        (op == 1, expected, value)
                    ]
                );
                assert_eq!(cpu.registers.accumulator, value);
                let expected_cycles = if op == 1 {
                    8
                } else if (base & 255) + u16::from(index) >= 256 {
                    8
                } else {
                    7
                };
                assert_eq!(cpu.cycles, expected_cycles);
            }
        }
    }
}

// This records the emulator logical bus operations; it does not model NMOS dummy reads.
struct TraceBus {
    bytes: Vec<u8>,
    accesses: Vec<(bool, u16, u8)>,
}
impl mos6502::memory::Bus for TraceBus {
    fn get_byte(&mut self, address: u16) -> u8 {
        let value = self.bytes[usize::from(address)];
        self.accesses.push((false, address, value));
        value
    }
    fn set_byte(&mut self, address: u16, value: u8) {
        self.bytes[usize::from(address)] = value;
        self.accesses.push((true, address, value));
    }
}
