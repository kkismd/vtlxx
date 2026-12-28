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

fn build_and_run(case: u16) -> Result<Output, String> {
    build_and_run_with_emitter(case, None)
}

fn build_and_run_with_emitter(case: u16, emitter: Option<&str>) -> Result<Output, String> {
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
    for (index, original) in sources.iter().enumerate() {
        let mutated = temp.0.join("emitter.s");
        let source = if let Some(asm) = emitter
            && original.ends_with("compiler/emitter.s")
        {
            fs::write(&mutated, asm).map_err(|e| e.to_string())?;
            &mutated
        } else {
            original
        };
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
        if matches!(case, 113 | 114 | 132..=145 | 197 | 198) && source.ends_with("runtime/state.s")
        {
            args.extend([OsStr::new("-D"), OsStr::new("RT_TEST_PROBE=1")]);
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

fn expect(case: u16, stdout: &[u8]) {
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
    for case in (58..=71).chain([146, 147]) {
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
                let expected_cycles = if op == 1 || (base & 255) + u16::from(index) >= 256 {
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

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn byte_wait_immediate_and_failures() {
    for case in (82..=86).chain([88, 90, 91]) {
        expect(case, b"K");
    }
}

// Execute the actual generated code with an independent NMOS 6502 core and
// scripted logical reads. The step limit only bounds the test observation.
fn run_wait(code: &[u8], start: u16, reads: &[u8], limit: usize) -> (Option<u8>, usize, u32) {
    use mos6502::{
        cpu::CPU,
        instruction::Nmos6502,
        memory::{Bus, Memory},
    };
    struct Provider<'a> {
        memory: Memory,
        address: u16,
        reads: &'a [u8],
        count: usize,
    }
    impl Bus for Provider<'_> {
        fn get_byte(&mut self, address: u16) -> u8 {
            if address == self.address {
                let value = self.reads[self.count.min(self.reads.len() - 1)];
                self.count += 1;
                value
            } else {
                self.memory.get_byte(address)
            }
        }
        fn set_byte(&mut self, address: u16, value: u8) {
            self.memory.set_byte(address, value);
        }
    }
    let address = if code[0] == 0xa5 {
        u16::from(code[1])
    } else {
        u16::from_le_bytes([code[1], code[2]])
    };
    let mut memory = Memory::new();
    memory.set_bytes(start, code);
    let mut cpu = CPU::new(
        Provider {
            memory,
            address,
            reads,
            count: 0,
        },
        Nmos6502,
    );
    cpu.registers.program_counter = start;
    cpu.registers.accumulator = 0x42;
    for _ in 0..limit {
        cpu.single_step();
        if cpu.registers.program_counter == start + code.len() as u16 {
            return (
                Some(cpu.registers.accumulator),
                cpu.memory.count,
                cpu.cycles as u32,
            );
        }
    }
    (None, cpu.memory.count, cpu.cycles as u32)
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn byte_wait_actual_bytes_and_dynamic_reads() {
    let output = build_and_run(87).unwrap();
    assert_eq!(output.status.code(), Some(0));
    let mut offset = 0;
    for mode in 0..2 {
        for condition in 0..2 {
            for (mask, selected) in [(1u8, 1u8), (64, 64), (128, 128), (255, 1)] {
                let len = 8 + mode;
                let code = &output.stdout[offset..offset + len];
                let mut expected = if mode == 0 {
                    vec![0xa5, 0x35]
                } else {
                    vec![0xad, 0x35, 1]
                };
                expected.extend([
                    0xaa,
                    0x29,
                    mask,
                    if condition == 0 { 0xd0 } else { 0xf0 },
                    if mode == 0 { 0xf9 } else { 0xf8 },
                    0x8a,
                ]);
                assert_eq!(code, expected);
                let success = if condition == 0 {
                    !mask
                } else {
                    selected | (!mask & 0x80)
                };
                let failure = if condition == 0 { selected } else { !mask };
                assert_eq!(
                    run_wait(code, 0x300, &[failure, failure, success], 30),
                    (Some(success), 3, if mode == 0 { 31 } else { 34 })
                );
                assert_eq!(run_wait(code, 0x300, &[success, failure], 30).1, 1);
                let endless = run_wait(code, 0x300, &[failure], 20);
                assert!(endless.0.is_none());
                assert_eq!(endless.1, 5);
                let crossing_start = if mode == 0 { 0x03fa } else { 0x03f9 };
                let crossed = run_wait(code, crossing_start, &[failure, success], 20);
                assert_eq!(crossed.2, if mode == 0 { 22 } else { 24 });
                offset += len;
            }
        }
    }
    assert_eq!(&output.stdout[offset..], b"K");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn byte_wait_address_boundaries() {
    let result = build_and_run(89).unwrap();
    assert_eq!(result.status.code(), Some(0));
    assert_eq!(
        result.stdout,
        [
            0xa5, 0x00, 0xaa, 0x29, 0x40, 0xf0, 0xf9, 0x8a, 0xa5, 0xff, 0xaa, 0x29, 0x40, 0xf0,
            0xf9, 0x8a, 0xad, 0x00, 0x01, 0xaa, 0x29, 0x40, 0xf0, 0xf8, 0x8a, 0xad, 0xff, 0xff,
            0xaa, 0x29, 0x40, 0xf0, 0xf8, 0x8a, b'K',
        ]
    );
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn register_byte_templates_and_owner_contract() {
    for case in 92..=102 {
        expect(case, b"K");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn ordinary_cell_load_capacity_and_runtime_stack_contract() {
    for case in 103..=112 {
        expect(case, b"K");
    }
    for case in [113, 114] {
        let output = build_and_run(case).unwrap();
        assert_eq!(output.status.code(), Some(2), "case {case}: {output:?}");
        assert_eq!(output.stdout, b"P", "case {case}: {output:?}");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn direct_assignment_templates_require_owner_space_and_completion() {
    for case in 115..=122 {
        expect(case, b"K");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn static_read_actual_templates_and_owner_capacity() {
    for case in 123..=131 {
        expect(case, b"K");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn static_read_executes_ordinary_index_and_preserves_state() {
    for case in 132..=137 {
        expect(case, b"K");
    }
    for (case, status) in [
        (138, 1),
        (139, 7),
        (140, 7),
        (141, 7),
        (142, 7),
        (143, 7),
        (144, 2),
        (145, 7),
    ] {
        let out = build_and_run(case).unwrap();
        assert_eq!(out.status.code(), Some(status), "case {case}: {out:?}");
        assert_eq!(out.stdout, b"P", "fatal state probe {case}: {out:?}");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn byte_branch_templates_reserve_patch_and_publish() {
    for case in 148..=159 {
        expect(case, b"K");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn direct_byte_branch_cycles_distinguish_taken_page_cross() {
    use mos6502::{
        cpu::CPU,
        instruction::Nmos6502,
        memory::{Bus, Memory},
    };
    let output = build_and_run(160).unwrap();
    assert_eq!(output.status.code(), Some(0), "{output:?}");
    let bytes = &output.stdout;
    assert_eq!(bytes.len(), 10);
    assert_eq!(bytes[9], b'K');
    assert_eq!(&bytes[..3], &[0xa9, 128, 0xc5]);
    assert_eq!(&bytes[4..7], &[0x90, 3, 0x4c]);
    for (start, crosses) in [(0x400u16, false), (0x4f9, true)] {
        for (left, result) in [(127, false), (128, false), (129, true), (255, true)] {
            let mut memory = Memory::new();
            // Relocate only JMP's absolute target, not the tested branch.
            let mut code = bytes[..9].to_vec();
            code[7..].copy_from_slice(&0x700u16.to_le_bytes());
            memory.set_bytes(start, &code);
            memory.set_byte(u16::from(code[3]), left);
            let mut cpu = CPU::new(memory, Nmos6502);
            cpu.registers.program_counter = start;
            for _ in 0..if result { 3 } else { 4 } {
                cpu.single_step();
            }
            assert_eq!(
                cpu.registers.program_counter,
                if result { start + 9 } else { 0x700 }
            );
            assert_eq!(cpu.cycles, if result { 8 + u64::from(crosses) } else { 10 });
        }
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn storage_transfer_reserves_exact_size_and_requires_valid_operands_and_owner() {
    for case in 161..=178 {
        expect(case, b"K");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn static_byte_seed_templates_check_capacity_owner_and_fatal_state() {
    for case in 179..=196 {
        expect(case, b"K");
    }
    for case in [197, 198] {
        let out = build_and_run(case).unwrap();
        assert_eq!(out.status.code(), Some(7), "case {case}: {out:?}");
        assert_eq!(out.stdout, b"P", "case {case}: {out:?}");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn accumulator_shift_checks_direction_count_owner_and_exact_capacity() {
    for case in 199..=208 {
        expect(case, b"K");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn word_shift_checks_capacity_owner_and_executes_the_linked_guard() {
    use mos6502::{
        cpu::CPU,
        instruction::Nmos6502,
        memory::{Bus, Memory},
    };
    for case in 209..=218 {
        expect(case, b"K");
    }
    let out = build_and_run(219).unwrap();
    assert_eq!(out.status.code(), Some(0));
    let code = &out.stdout;
    assert_eq!(code.len(), 25);
    assert_eq!(code[23..], [0x60, b'K']);
    // The BNE has its own page-cross penalty; the indexed zero-page steps do not.
    for (start, cross) in [(0x400u16, 0), (0x4f9, 1)] {
        for depth in [0u8, 16] {
            let mut mem = Memory::new();
            mem.set_bytes(start, &code[..23]);
            mem.set_byte(u16::from(code[1]), depth);
            let hi = u16::from(code[8]) + 16;
            let lo = u16::from(code[10]) + 16;
            mem.set_byte(hi, 0x81);
            mem.set_byte(lo, 0xa7);
            let mut cpu = CPU::new(mem, Nmos6502);
            cpu.registers.program_counter = start;
            for _ in 0..if depth == 0 { 3 } else { 10 } {
                assert!(cpu.single_step());
            }
            if depth == 0 {
                assert_eq!(
                    cpu.registers.program_counter,
                    u16::from_le_bytes([code[5], code[6]])
                );
                assert_eq!(cpu.cycles, 8);
            } else {
                assert_eq!(cpu.registers.program_counter, start + 23);
                assert_eq!(cpu.cycles, 54 + cross);
                assert_eq!(
                    (cpu.memory.get_byte(hi), cpu.memory.get_byte(lo)),
                    (0x08, 0x1a)
                );
                assert_eq!(cpu.memory.get_byte(u16::from(code[1])), 16);
            }
        }
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn signed_if_capacity_owner_and_6502_overflow_borrow_page_boundaries() {
    use mos6502::{
        cpu::CPU,
        instruction::Nmos6502,
        memory::{Bus, Memory},
    };
    for case in (220..=228).chain(265..=277) {
        expect(case, b"K");
    }
    // Header bytes are from the real emitter, not a model of its instructions.
    for (case, ge, reverse) in [
        (229, false, false),
        (230, true, false),
        (263, false, true),
        (264, true, true),
    ] {
        let out = build_and_run(case).unwrap();
        assert_eq!(out.status.code(), Some(0));
        assert_eq!(out.stdout.len(), 18);
        let bytes = &out.stdout[..17];
        assert_eq!(
            &bytes[8..15],
            &[0x50, 2, 0x49, 128, if ge { 0x10 } else { 0x30 }, 3, 0x4c]
        );
        // Exercised branch offsets: BVC crosses at F5, BMI/BPL at F0.
        for start in [0x400u16, 0x4f5, 0x4f0] {
            for (a, b) in [
                (i16::MIN, 1),
                (i16::MAX, -1),
                (-1, 0),
                (256, 255),
                (255, 256),
                (0, 1),
                (0, 0),
                (1, 0),
            ] {
                for mutation in 0..3 {
                    let mut code = bytes.to_vec();
                    if mutation == 1 {
                        code[11] = 0;
                    } // EOR #0: lose V
                    if mutation == 2 {
                        code[2] = 0x24;
                    } // BIT zp retains initial C=1: lose low borrow
                    code[15..].copy_from_slice(&0x700u16.to_le_bytes());
                    let mut m = Memory::new();
                    m.set_bytes(start, &code);
                    let (left, right) = if reverse {
                        (bytes[3], bytes[1])
                    } else {
                        (bytes[1], bytes[3])
                    };
                    assert_eq!(right, left + 2, "source Cells A, B in physical order");
                    m.set_bytes(left.into(), &a.to_le_bytes());
                    m.set_bytes(right.into(), &i16::to_le_bytes(b));
                    let mut cpu = CPU::new(m, Nmos6502);
                    // A real SEC before the measurement to poison carry for mutation 2.
                    cpu.memory.set_byte(start - 1, 0x38);
                    cpu.registers.program_counter = start - 1;
                    cpu.single_step();
                    let begin = cpu.cycles;
                    let mut trace = Vec::new();
                    for _ in 0..8 {
                        let pc = cpu.registers.program_counter;
                        if pc == start + 17 || pc == 0x700 {
                            break;
                        }
                        trace.push(pc - start);
                        cpu.single_step();
                    }
                    let truth = match case {
                        229 => a < b,
                        230 => a >= b,
                        263 => a > b,
                        264 => a <= b,
                        _ => unreachable!(),
                    };
                    let actual = cpu.registers.program_counter;
                    let expect = if truth { start + 17 } else { 0x700 };
                    if mutation == 0 {
                        assert_eq!(actual, expect, "{a} {b} {ge}");
                        let corrected = trace.contains(&10);
                        let bcvc = !corrected && (start + 10) / 256 != (start + 12) / 256;
                        let bct = truth && (start + 14) / 256 != (start + 17) / 256;
                        let n = 12 + if corrected { 4 } else { 3 } + if truth { 3 } else { 5 };
                        assert_eq!(cpu.cycles - begin, n + u64::from(bcvc) + u64::from(bct));
                    } else if (mutation == 1 && a == i16::MIN && b == 1)
                        || (mutation == 2
                            && ((!reverse && a == 0 && b == 1) || (reverse && a == 1 && b == 0)))
                    {
                        assert_ne!(actual, expect, "mutation {mutation} escaped");
                    }
                }
            }
        }
    }
}

#[test]
fn signed_high_subtraction_with_low_borrow_matches_i16() {
    for a in 0u16..256 {
        for b in 0u16..256 {
            for borrow in [0u16, 1] {
                let diff = a.wrapping_sub(b).wrapping_sub(borrow);
                let v = (a ^ b) & (a ^ diff) & 128;
                assert_eq!(
                    (diff ^ v) & 128 != 0,
                    ((a << 8) as i16) < (((b << 8) | borrow) as i16)
                );
            }
        }
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn full_storage_templates_require_owner_and_twelve_bytes() {
    for case in 231..=240 {
        expect(case, b"K");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn cell_arithmetic_checks_owner_operands_and_actual_thirteen_bytes() {
    for case in 241..=251 {
        expect(case, b"K");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn cell_immediate_requires_owner_ids_operation_and_exact_capacity() {
    // Both add and subtract: 12 bytes cannot emit, exactly 13 cannot
    // complete (RTS), and 14 publishes and executes the literal bytes.
    for case in 252..=261 {
        expect(case, b"K");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn cell_immediate_negative_lost_carry_changes_actual_cpu_result() {
    // Keep both stores and both source loads, only insert CLC before the
    // upper-byte ADC. The test observes data, not a changed encoding size.
    expect(262, b"K");
    let root = Path::new(env!("CARGO_MANIFEST_DIR"));
    let emitter = fs::read_to_string(root.join("6502/compiler/emitter.s")).unwrap();
    let start = emitter.find("\nword_arithmetic:\n").unwrap();
    let end = emitter.find("\nword_arithmetic_invalid:\n").unwrap();
    let section = &emitter[start..end];
    assert_eq!(section.matches("    lda #13\n").count(), 1);
    assert_eq!(section.matches("@plane:\n").count(), 1);
    let mutant = section.replace("    lda #13\n", "    lda #14\n").replace(
        "@plane:\n",
        "@plane:\n    cpx #1\n    bne :+\n    lda #$18\n    jsr cc_write_byte_raw\n:\n",
    );
    let mutant = format!("{}{}{}", &emitter[..start], mutant, &emitter[end..]).replace(
        "bcs word_arithmetic_invalid",
        "bcc :+\n    jmp word_arithmetic_invalid\n:",
    );
    let out = build_and_run_with_emitter(262, Some(&mutant)).unwrap();
    assert_eq!(out.status.code(), Some(9), "{out:?}");
    assert_eq!(out.stdout, b"F");
}
