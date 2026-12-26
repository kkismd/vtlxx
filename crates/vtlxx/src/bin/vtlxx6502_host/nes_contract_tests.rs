use super::*;

#[test]
#[ignore = "requires ca65 and ld65"]
fn nrom_packaging_preserves_images_and_sets_vectors() {
    use crate::nes_config::Mirroring;
    let image = build().unwrap();
    let chr: Vec<u8> = (0..8192)
        .map(|i| ((i * 37 + i / 256) & 255) as u8)
        .collect();
    let source = b"&=handler,8 [ :=$2001,21 ] &=p [ C=42 ] p=() .DATA:=[11,22,33] B=.DATA(1)";
    for external in [None, Some(b"handler".as_slice())] {
        let artifact = compile_nes(&image, source, external, Some(10_000_000)).unwrap();
        let original_target = artifact.target.as_ref().clone();
        let original_arena = artifact.bytes.clone();
        let horizontal = pack_nrom(&artifact, &chr, Mirroring::Horizontal).unwrap();
        let vertical = pack_nrom(&artifact, &chr, Mirroring::Vertical).unwrap();
        assert_eq!(horizontal.len(), 40976);
        assert_eq!(&horizontal[..16], b"NES\x1a\x02\x01\0\0\0\0\0\0\0\0\0\0");
        let mut expected_vertical = horizontal.clone();
        expected_vertical[6] = 1;
        assert_eq!(vertical, expected_vertical);
        assert_eq!(&horizontal[32784..], chr);
        let offset = |address: u32| 16 + (address - 0x8000) as usize;
        let symbol = |name: &str| image.symbols[name] as u16;
        let vectors = [
            if external.is_some() {
                symbol("nes_nmi_registered")
            } else {
                symbol("nes_nmi_unregistered")
            },
            symbol("nes_reset"),
            symbol("nes_irq"),
        ];
        for (i, value) in vectors.into_iter().enumerate() {
            assert_eq!(
                &horizontal[32778 + i * 2..32780 + i * 2],
                &value.to_le_bytes()
            );
        }
        let mut expected_runtime = original_target.clone();
        let driver =
            usize::from(artifact.metadata.driver_operand) - artifact.metadata.region.start as usize;
        expected_runtime[driver..driver + 2].copy_from_slice(&artifact.driver.to_le_bytes());
        let nmi =
            usize::from(artifact.metadata.nmi_operand) - artifact.metadata.region.start as usize;
        if let Some(entry) = artifact.external {
            expected_runtime[nmi..nmi + 2].copy_from_slice(&entry.to_le_bytes());
            let entry_offset = usize::from(entry - artifact.origin);
            assert_eq!(
                &artifact.bytes[entry_offset..entry_offset + 6],
                &[0xa9, 21, 0x8d, 1, 0x20, 0x60]
            );
        } else {
            assert_eq!(
                &expected_runtime[nmi..nmi + 2],
                &original_target[nmi..nmi + 2]
            );
            assert_eq!(
                horizontal[offset(u32::from(symbol("nes_nmi_unregistered")))],
                0x40
            );
        }
        let start = offset(artifact.metadata.region.start);
        assert_eq!(
            &horizontal[start..start + expected_runtime.len()],
            expected_runtime
        );
        let arena = offset(0x9ffa);
        assert_eq!(
            &horizontal[arena..arena + original_arena.len()],
            original_arena
        );
        assert!(horizontal[16..start].iter().all(|&b| b == 0xff));
        assert!(
            horizontal[start + expected_runtime.len()..arena]
                .iter()
                .all(|&b| b == 0xff)
        );
        assert!(
            horizontal[arena + original_arena.len()..32778]
                .iter()
                .all(|&b| b == 0xff)
        );
        assert!(original_arena.windows(3).any(|w| w == [11, 22, 33]));
        assert_eq!(*artifact.target, original_target);
        assert_eq!(artifact.bytes, original_arena);
    }
}

#[test]
#[ignore = "requires ca65 and ld65"]
fn nrom_packaging_rejects_invalid_ranges_entries_and_patches() {
    use crate::nes_config::Mirroring;
    let image = build().unwrap();
    let make = || compile_nes(&image, b"A=1", None, Some(10_000_000)).unwrap();
    let chr = vec![0; 8192];
    for size in [8191, 8193] {
        assert!(
            pack_nrom(&make(), &vec![0; size], Mirroring::Horizontal)
                .unwrap_err()
                .contains("CHR")
        );
    }
    let reject = |artifact: &NesCompiledArtifact, message: &str| {
        let err = pack_nrom(artifact, &chr, Mirroring::Horizontal).unwrap_err();
        assert!(err.contains(message), "{err}");
    };
    for region in [
        Region {
            start: 0xffff,
            len: 2,
        },
        Region {
            start: 0x8000,
            len: 0,
        },
        Region {
            start: 0x9ff9,
            len: 2,
        },
        Region {
            start: 0x8000,
            len: 1,
        },
    ] {
        let mut a = make();
        a.metadata.region = region;
        reject(&a, "runtime");
    }
    // Keep the declared length and bytes consistent so only placement is invalid.
    let mut a = make();
    let length = (0x9ffb - a.metadata.region.start) as usize;
    Arc::make_mut(&mut a.target).resize(length, 0);
    a.metadata.region.len = length as u32;
    reject(&a, "runtime");
    let mut a = make();
    Arc::make_mut(&mut a.target).insert(0, 0);
    a.metadata.region.start -= 1;
    a.metadata.region.len += 1;
    reject(&a, "runtime");
    let mut a = make();
    a.origin = 0x9ff9;
    reject(&a, "arena");
    let mut a = make();
    a.bytes.clear();
    reject(&a, "arena");
    let mut a = make();
    a.bytes.resize(24577, 0);
    reject(&a, "arena");
    let mut a = make();
    a.driver = 0xfffa;
    reject(&a, "entry");
    let mut a = make();
    a.external = Some(0x9ff9);
    reject(&a, "entry");
    let mut a = make();
    a.metadata.reset = 0x7fff;
    reject(&a, "entry");
    let mut a = make();
    a.metadata.driver_operand = a.metadata.region.start as u16;
    reject(&a, "operand range");
    let mut a = make();
    a.metadata.driver_operand = (a.metadata.region.start + a.metadata.region.len - 1) as u16;
    reject(&a, "operand range");
    let mut a = make();
    let pos = usize::from(a.metadata.driver_operand) - a.metadata.region.start as usize - 1;
    Arc::make_mut(&mut a.target)[pos] = 0xea;
    reject(&a, "opcode");
    let mut a = make();
    a.metadata.nmi_operand = a.metadata.driver_operand;
    reject(&a, "overlapping");
    let mut a = make();
    a.metadata.nmi_operand = a.metadata.driver_operand + 2;
    let opcode = usize::from(a.metadata.nmi_operand) - a.metadata.region.start as usize - 1;
    Arc::make_mut(&mut a.target)[opcode] = 0x20;
    reject(&a, "overlapping");
}

fn run(
    image: &NesLinkedImage,
    source: &[u8],
    name: Option<&[u8]>,
) -> (HostOutcome, CPU<Memory, Nmos6502>, Option<u16>) {
    let mut driver = None;
    let (outcome, cpu) = compile_observed(
        image,
        crate::frame_input(source, b"").unwrap(),
        name,
        Some(10_000_000),
        &mut |cpu| {
            assert!(driver.is_none());
            driver = Some(u16::from_le_bytes([
                cpu.registers.accumulator,
                cpu.registers.index_x,
            ]));
        },
    )
    .unwrap();
    (outcome, cpu, driver)
}

fn byte(cpu: &mut CPU<Memory, Nmos6502>, addr: u16) -> u8 {
    cpu.memory.get_byte(addr)
}

fn word(cpu: &mut CPU<Memory, Nmos6502>, addr: u16) -> u16 {
    u16::from_le_bytes([byte(cpu, addr), byte(cpu, addr + 1)])
}

// Both sources start with the same early-bound A=.MM (24).
fn assert_named_assignment(image: &NesLinkedImage, arena: &[u8]) {
    let a = u8::try_from(image.symbols["rt_regs"]).unwrap();
    assert!(
        arena.starts_with(&[0xa9, 24, 0x85, a, 0xa9, 0, 0x85, a + 1]),
        "{arena:02x?}"
    );
}

#[test]
#[ignore = "requires ca65 and ld65"]
fn owned_artifact_contains_completed_code_and_selected_entry() {
    let source = b".NN:=3*7 .MM:=.NN+5-2 A=.MM .DATA:=[11,22,33] &=a,8 [ :=$2001,21 ] &=abcdefgh,8 [ :=$2001,24 ]";
    let image = build().unwrap();
    for (name, value) in [(b"a".as_slice(), 21), (b"abcdefgh".as_slice(), 24)] {
        let artifact = compile_nes(&image, source, Some(name), Some(10_000_000)).unwrap();
        assert_eq!(artifact.origin, 0x9ffa);
        assert!(!artifact.target.is_empty());
        assert!(artifact.bytes.windows(3).any(|w| w == [11, 22, 33]));
        assert_named_assignment(&image, &artifact.bytes);
        let entry = artifact.external.unwrap();
        let offset = usize::from(entry - artifact.origin);
        assert_eq!(
            &artifact.bytes[offset..offset + 6],
            &[0xa9, value, 0x8d, 0x01, 0x20, 0x60]
        );
        let driver = usize::from(artifact.driver - artifact.origin);
        assert_eq!(artifact.bytes[driver], 0x20);
    }
    let artifact = compile_nes(&build().unwrap(), b"A=1", None, Some(10_000_000)).unwrap();
    assert_eq!(artifact.external, None);
}

#[test]
#[ignore = "requires ca65 and ld65"]
fn owned_artifact_rejects_invalid_requests_and_compile_failures() {
    let image = build().unwrap();
    for name in [b"".as_slice(), b"abcdefghi", b"A", b"a1", b"a8", b"\x80"] {
        assert!(
            compile_nes(&image, b"A=1", Some(name), Some(10_000_000)).is_err(),
            "{name:?}"
        );
    }
    for source in [
        b"&=other,8 [ :=$2001,1 ]".as_slice(),
        b"&=target [ A=1 ]",
        b"&=target,8 [ :=$2001,1 ",
        b"&=target,8 [ :=$2001,1 ] ?=",
        b"&=target,8 [ :=$2001,1 ] &=target,8 [ :=$2001,2 ]",
    ] {
        assert!(
            compile_nes(&image, source, Some(b"target"), Some(10_000_000)).is_err(),
            "{source:?}"
        );
    }
    assert!(crate::frame_input(&vec![b' '; 65535], b"").is_ok());
    assert!(compile_nes(&image, &vec![b' '; 65536], None, Some(10_000_000)).is_err());
    let source = format!(".DATA:=[{}]", vec!["0"; 24577].join(","));
    let error = compile_nes(&image, source.as_bytes(), None, Some(100_000_000)).unwrap_err();
    assert!(error.contains("compile guest status $8"), "{error}");
}

#[test]
#[ignore = "requires ca65 and ld65"]
fn completed_callback_does_not_publish_before_guest_stop() {
    let image = build().unwrap();
    let mut completion_cycles = None;
    let (outcome, _) = compile_observed(
        &image,
        crate::frame_input(b"A=1", b"").unwrap(),
        None,
        Some(10_000_000),
        &mut |cpu| completion_cycles = Some(cpu.cycles),
    )
    .unwrap();
    let HostOutcome::GuestExit { status: 0, cycles } = outcome else {
        panic!("{outcome:?}")
    };
    println!(
        "host image {} B, BSS {} B; completion to stop {} cycles",
        image.metadata.host.len,
        image.metadata.host_bss.len,
        cycles - completion_cycles.unwrap()
    );
    let limit = cycles - 1;
    assert!(limit > completion_cycles.unwrap());
    let (outcome, mut cpu) = compile(
        &image,
        crate::frame_input(b"A=1", b"").unwrap(),
        None,
        Some(limit),
    )
    .unwrap();
    assert!(matches!(outcome, HostOutcome::CycleLimit { .. }));
    assert_eq!(cpu.memory.get_byte(image.metadata.result + 6), 1);
    assert!(compile_nes(&image, b"A=1", None, Some(limit)).is_err());
    // The stop service cannot run at equality: the cycle guard precedes it.
    assert!(
        compile_nes(&image, b"A=1", None, Some(cycles))
            .unwrap_err()
            .contains("compile cycle limit")
    );
    compile_nes(&image, b"A=1", None, Some(cycles + 1)).unwrap();
}

#[test]
#[ignore = "requires ca65 and ld65"]
fn result_block_rejects_bad_markers_ranges_and_entries() {
    let image = build().unwrap();
    let result = image.metadata.result;
    let mut memory = image.memory();
    let set_result = |memory: &mut Memory, driver: u16, end: u16, external: u16, valid: u8| {
        let block = [
            driver.to_le_bytes(),
            end.to_le_bytes(),
            external.to_le_bytes(),
        ]
        .concat();
        for (index, byte) in block.into_iter().chain([valid]).enumerate() {
            memory.set_byte(result + index as u16, byte);
        }
    };
    set_result(&mut memory, 0x9ffa, 0xfffa, 0xfff9, 1);
    let artifact = artifact_from_memory(&image, &mut memory, true).unwrap();
    assert_eq!(artifact.bytes.len(), 24576);
    assert_eq!(artifact.external, Some(0xfff9));
    for (driver, end, external, valid, requested) in [
        (0x9ffa, 0x9ffb, 0, 0, false),
        (0x9ffa, 0x9ffb, 0, 2, false),
        (0x9ffa, 0x9ffa, 0, 1, false),
        (0x9ffa, 0x9ff9, 0, 1, false),
        (0x9ffa, 0xfffb, 0, 1, false),
        (0x9ff9, 0x9ffb, 0, 1, false),
        (0x9ffb, 0x9ffb, 0, 1, false),
        (0x9ffa, 0x9ffb, 0, 1, true),
        (0x9ffa, 0x9ffb, 0x9ffb, 1, true),
        (0x9ffa, 0x9ffb, 0x9ffa, 1, false),
    ] {
        set_result(&mut memory, driver, end, external, valid);
        assert!(
            artifact_from_memory(&image, &mut memory, requested).is_err(),
            "{driver:04x} {end:04x} {external:04x} {valid} {requested}"
        );
    }
}

#[test]
#[ignore = "requires ca65 and ld65"]
fn compiled_constants_and_external_entry_have_expected_machine_code() {
    let image = build().unwrap();
    let source = b".NN:=3*7 .MM:=.NN+5-2 A=.MM &=handler,8 [ :=$2001,21 ]";
    let (outcome, mut cpu, driver) = run(&image, source, Some(b"handler"));
    assert!(
        matches!(outcome, HostOutcome::GuestExit { status: 0, .. }),
        "{outcome:?}"
    );
    assert_eq!(cpu.registers.program_counter, image.metadata.halt);
    assert_eq!(cpu.registers.accumulator, 0);
    let driver = driver.expect("success must pass the completion point");
    assert!((0x9ffa..0xfffa).contains(&driver));
    let cursor = word(&mut cpu, 45);
    assert!(driver < cursor && cursor <= 0xfffa);
    let generated: Vec<_> = (0x9ffa..cursor).map(|a| byte(&mut cpu, a)).collect();
    assert_named_assignment(&image, &generated);
    let external = image.symbols["fe_external_entry"] as u16;
    let entry = word(&mut cpu, external);
    assert!((0x9ffa..cursor).contains(&entry));
    let actual: Vec<_> = (entry..entry + 6).map(|a| byte(&mut cpu, a)).collect();
    assert_eq!(actual, [0xa9, 21, 0x8d, 0x01, 0x20, 0x60]);
    assert_eq!(byte(&mut cpu, driver), 0x20, "driver starts with a JSR");
    let chunk = word(&mut cpu, driver + 1);
    assert!((0x9ffa..cursor).contains(&chunk));
}

#[test]
#[ignore = "requires ca65 and ld65"]
fn compile_only_without_request_and_failures_stop_at_host() {
    let image = build().unwrap();
    for (source, name, status) in [
        (b"A=1".as_slice(), None, 0),
        (
            b"&=other,8 [ :=$2001,1 ]".as_slice(),
            Some(b"target".as_slice()),
            0x85,
        ),
        (b"A=".as_slice(), None, 0x82),
    ] {
        let (outcome, cpu, driver) = run(&image, source, name);
        assert!(
            matches!(outcome, HostOutcome::GuestExit { status: actual, .. } if actual == status),
            "{source:?}: {outcome:?}"
        );
        assert_eq!(cpu.registers.program_counter, image.metadata.halt);
        assert_eq!(cpu.registers.accumulator, status);
        assert_eq!(driver.is_some(), status == 0);
    }
    let (outcome, _) =
        compile(&image, vec![5, 0, b'?', b'=', b'6'], None, Some(10_000_000)).unwrap();
    assert!(matches!(
        outcome,
        HostOutcome::GuestExit { status: 0x81, .. }
    ));
    let (outcome, _) = compile(
        &image,
        crate::frame_input(b"A=1", b"").unwrap(),
        None,
        Some(1),
    )
    .unwrap();
    assert!(matches!(outcome, HostOutcome::CycleLimit { .. }));
}

#[test]
#[ignore = "requires ca65 and ld65"]
fn linked_guard_boundary_uses_host_compile_halt() {
    let image = build().unwrap();
    for forced in [24, 25] {
        let mut cpu = CPU::new(image.memory(), Nmos6502);
        cpu.registers.program_counter = image.metadata.entry;
        cpu.registers.stack_pointer.0 = 0xff;
        let mut input = HostInput::memory(crate::frame_input(b"~=40 ?=~+2", b"").unwrap());
        let mut injected = false;
        loop {
            assert!(cpu.cycles < 10_000_000);
            let pc = cpu.registers.program_counter;
            if pc == image.metadata.halt || pc == image.metadata.complete {
                break;
            }
            if pc == image.metadata.wait {
                services::input_service(&mut cpu, false, &mut input);
                continue;
            }
            if !injected
                && byte(&mut cpu, pc) == 0xe0
                && byte(&mut cpu, pc + 1) == 25
                && pc > 0
                && byte(&mut cpu, pc - 1) == 0xba
                && byte(&mut cpu, pc + 2) == 0xb0
            {
                cpu.registers.index_x = forced;
                injected = true;
            }
            cpu.single_step();
        }
        assert!(injected, "linked guard not reached");
        if forced == 24 {
            assert_eq!(cpu.registers.program_counter, image.metadata.halt);
            assert_eq!(cpu.registers.accumulator, 0x84);
        } else {
            assert_eq!(cpu.registers.program_counter, image.metadata.complete);
        }
    }
}

#[test]
#[ignore = "requires ca65 and ld65"]
fn runtime_multiplication_and_static_read_use_same_link() {
    let image = build().unwrap();
    let source = b"&=p [ C=42 ] p=() A=3*7 .DATA:=[11,22,33] B=.DATA(1)";
    let (outcome, mut cpu, driver) = run(&image, source, None);
    assert!(
        matches!(outcome, HostOutcome::GuestExit { status: 0, .. }),
        "{outcome:?}"
    );
    let driver = driver.expect("success must pass the completion point");
    let cursor = word(&mut cpu, 45);
    let code: Vec<_> = (0x9ffa..cursor)
        .map(|address| byte(&mut cpu, address))
        .collect();
    let artifact = compile_nes(&image, source, None, Some(10_000_000)).unwrap();
    assert_eq!(artifact.origin, 0x9ffa);
    assert_eq!(artifact.driver, driver);
    assert_eq!(artifact.bytes.len(), usize::from(cursor - artifact.origin));
    assert_eq!(artifact.bytes, code);
    let payload_offset = code
        .windows(3)
        .position(|bytes| bytes == [11, 22, 33])
        .unwrap();
    let payload = 0x9ffau16 + payload_offset as u16;
    let [p0, p1] = payload.to_le_bytes();
    let depth = u8::try_from(image.symbols["rt_depth"]).unwrap();
    let lo = u8::try_from(image.symbols["rt_stack_lo"]).unwrap();
    let hi = u8::try_from(image.symbols["rt_stack_hi"]).unwrap();
    let [u0, u1] = (image.symbols["rt_underflow"] as u16).to_le_bytes();
    let [b0, b1] = (image.symbols["rt_static_bounds"] as u16).to_le_bytes();
    let expected = [
        0xa6, depth, 0xd0, 3, 0x4c, u0, u1, 0xca, 0xb5, hi, 0xf0, 3, 0x4c, b0, b1, 0xb4, lo, 0xc0,
        3, 0x90, 3, 0x4c, b0, b1, 0xb9, p0, p1, 0x95, lo,
    ];
    assert!(
        code.windows(expected.len()).any(|bytes| bytes == expected),
        "static payload, ZP and fatal targets: {code:02x?}"
    );
    let mul = image.symbols["rt_mul"] as u16;
    let [m0, m1] = mul.to_le_bytes();
    assert!(code.windows(3).any(|bytes| bytes == [0x20, m0, m1]));

    // Copy only target runtime and completed arena to a fresh address space.
    let mut memory = Memory::new();
    for (offset, value) in artifact.target.iter().copied().enumerate() {
        memory.set_byte(
            (artifact.metadata.region.start as usize + offset) as u16,
            value,
        );
    }
    for (offset, value) in artifact.bytes.iter().copied().enumerate() {
        memory.set_byte(artifact.origin + offset as u16, value);
    }
    let mut cpu = CPU::new(memory, Nmos6502);
    let init = image.symbols["rt_init"] as u16;
    let [i0, i1] = init.to_le_bytes();
    let [d0, d1] = artifact.driver.to_le_bytes();
    let [s0, s1] = image.metadata.halt.to_le_bytes();
    for (offset, value) in [0x20, i0, i1, 0x20, d0, d1, 0x4c, s0, s1]
        .into_iter()
        .enumerate()
    {
        cpu.memory.set_byte(0x7000 + offset as u16, value);
    }
    cpu.registers.program_counter = 0x7000;
    cpu.registers.stack_pointer.0 = 0xff;
    let end = cpu.cycles + 1_000_000;
    while cpu.registers.program_counter != image.metadata.halt {
        assert!(cpu.cycles < end, "runtime failed to return");
        let pc = cpu.registers.program_counter;
        assert!(
            pc < 0x0800 || (0x7000..0x7009).contains(&pc) || pc >= 0x8000,
            "runtime entered host-only region at ${pc:04x}"
        );
        cpu.single_step();
    }
    let regs = image.symbols["rt_regs"] as u16;
    assert_eq!(word(&mut cpu, regs), 21);
    assert_eq!(word(&mut cpu, regs + 2), 22);
    assert_eq!(word(&mut cpu, regs + 4), 42);
}
