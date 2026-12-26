//! Private, single-link NES cross compiler image and host execution.
use std::collections::HashMap;
use std::ffi::{OsStr, OsString};
use std::path::Path;
use std::sync::Arc;

use mos6502::{
    cpu::CPU,
    instruction::Nmos6502,
    memory::{Bus, Memory},
};

use super::{HostError, HostOutcome, input::HostInput, services};

#[derive(Debug, Clone, Copy)]
struct Region {
    start: u32,
    len: u32,
}

impl Region {
    fn end(self) -> Result<u32, String> {
        self.start
            .checked_add(self.len)
            .filter(|end| *end <= 0x10000)
            .ok_or_else(|| "link region wraps address space".into())
    }
    fn within(self, start: u32, end: u32) -> bool {
        self.start >= start && self.end().is_ok_and(|value| value <= end)
    }
    fn contains(self, address: u32, bytes: u32) -> bool {
        address >= self.start
            && address
                .checked_add(bytes)
                .is_some_and(|end| self.end().is_ok_and(|limit| end <= limit))
    }
}

#[derive(Debug, Clone)]
struct Metadata {
    host: Region,
    target: Region,
    host_bss: Region,
    target_bss: Region,
    zp: Region,
    arena: Region,
    entry: u16,
    complete: u16,
    wait: u16,
    halt: u16,
    external_name: u16,
    external_len: u16,
    result: u16,
    reset: u16,
    nmi: u16,
    nmi_empty: u16,
    irq: u16,
    driver_operand: u16,
    nmi_operand: u16,
}

#[derive(Debug)]
struct NesLinkedImage {
    host: Vec<u8>,
    target: Arc<Vec<u8>>,
    metadata: Metadata,
    #[cfg(test)]
    symbols: HashMap<String, u32>,
}

fn labels(text: &str) -> Result<HashMap<String, u32>, String> {
    let mut result = HashMap::new();
    for line in text.lines() {
        let parts: Vec<_> = line.split_whitespace().collect();
        if parts.len() != 3 || parts[0] != "al" {
            continue;
        }
        let value =
            u32::from_str_radix(parts[1], 16).map_err(|_| format!("invalid label: {line}"))?;
        let name = parts[2].trim_start_matches('.').to_owned();
        if result
            .insert(name.clone(), value)
            .is_some_and(|old| old != value)
        {
            return Err(format!("conflicting label {name}"));
        }
    }
    Ok(result)
}

impl NesLinkedImage {
    fn from_link(bytes: Vec<u8>, label_text: &str) -> Result<Self, String> {
        let symbols = labels(label_text)?;
        let get = |name: &str| {
            symbols
                .get(name)
                .copied()
                .ok_or_else(|| format!("missing link symbol {name}"))
        };
        let region = |name: &str| -> Result<Region, String> {
            Ok(Region {
                start: get(&format!("__{name}_LOAD__"))?,
                len: get(&format!("__{name}_SIZE__"))?,
            })
        };
        let joined = |names: &[&str]| -> Result<Region, String> {
            let first = region(names[0])?;
            let mut end = first.end()?;
            for name in &names[1..] {
                let next = region(name)?;
                if next.start != end {
                    return Err(format!("noncontiguous {name}"));
                }
                end = next.end()?;
            }
            Ok(Region {
                start: first.start,
                len: end - first.start,
            })
        };
        let host = joined(&["HOST_ENTRY", "HOST_CODE", "HOST_RODATA"])?;
        let target = joined(&["TARGET_CODE", "TARGET_RODATA"])?;
        let host_bss = region("HOST_BSS")?;
        let target_bss = region("TARGET_BSS")?;
        let arena = region("ARENA")?;
        let zp = region("ZEROPAGE")?;
        if host.len == 0
            || target.len == 0
            || !host.within(0x800, 0x7ff0)
            || !host_bss.within(0x800, 0x7ff0)
            || host.end()? > host_bss.start
            || !target.within(0x8000, 0x9ffa)
            || !target_bss.within(0x300, 0x800)
            || arena.start != 0x9ffa
            || arena.len != 0x6000
            || arena.end()? != 0xfffa
            || zp.start != 0
            || !zp.within(0, 0x100)
            || zp.len < 100
            || get("zp_phase")? != 0
            || get("cc_status")? < 100
            || get("cc_status")? >= zp.end()?
            || get("cc_arena")? != arena.start
        {
            return Err("invalid NES cross link layout".into());
        }
        let symbol = |name: &str, within: Region, len: u32| -> Result<u16, String> {
            let value = get(name)?;
            if !within.contains(value, len) {
                return Err(format!("{name} outside expected region"));
            }
            u16::try_from(value).map_err(|_| format!("invalid {name}"))
        };
        let metadata = Metadata {
            host,
            target,
            host_bss,
            target_bss,
            zp,
            arena,
            entry: symbol("nes_cross_entry", host, 1)?,
            complete: symbol("nes_cross_complete", host, 1)?,
            wait: u16::try_from(get("nes_cross_wait")?).map_err(|_| "invalid wait service")?,
            halt: u16::try_from(get("nes_cross_stop")?).map_err(|_| "invalid halt service")?,
            external_name: symbol("fe_external_name", host_bss, 8)?,
            external_len: symbol("fe_external_name_len", host_bss, 1)?,
            result: symbol("nes_cross_result", host_bss, 7)?,
            reset: symbol("nes_reset", target, 1)?,
            nmi: symbol("nes_nmi_registered", target, 1)?,
            nmi_empty: symbol("nes_nmi_unregistered", target, 1)?,
            irq: symbol("nes_irq", target, 1)?,
            driver_operand: symbol("nes_driver_operand", target, 2)?,
            nmi_operand: symbol("nes_nmi_operand", target, 2)?,
        };
        for name in [
            "source_in",
            "compile_halt",
            "fe_compile_only",
            "fe_compile_only_external",
        ] {
            symbol(name, host, 1)?;
        }
        for name in [
            "serial_in",
            "serial_try_in",
            "serial_out",
            "entropy16",
            "halt",
            "cell_add",
            "cell_sub",
            "cell_mul",
        ] {
            symbol(name, target, 1)?;
        }
        if metadata.wait != 0x7ff0
            || metadata.halt != 0x7ff1
            || bytes.len() != (host.len + target.len) as usize
        {
            return Err("invalid service addresses or linked byte length".into());
        }
        let (host_bytes, target_bytes) = bytes.split_at(host.len as usize);
        for (operand, stub) in [
            (metadata.driver_operand, "nes_driver"),
            (metadata.nmi_operand, "nes_nmi_body"),
        ] {
            let offset = usize::from(operand) - target.start as usize;
            if offset == 0
                || target_bytes[offset - 1] != 0x20
                || u32::from(u16::from_le_bytes([
                    target_bytes[offset],
                    target_bytes[offset + 1],
                ])) != get(stub)?
                || !target.contains(get(stub)?, 1)
                || target_bytes[(get(stub)? - target.start) as usize] != 0x60
            {
                return Err(format!("invalid target JSR or {stub} stub"));
            }
        }
        Ok(Self {
            host: host_bytes.to_vec(),
            target: Arc::new(target_bytes.to_vec()),
            metadata,
            #[cfg(test)]
            symbols,
        })
    }

    fn memory(&self) -> Memory {
        let mut memory = Memory::new();
        for (region, bytes) in [
            (self.metadata.host, &self.host),
            (self.metadata.target, self.target.as_ref()),
        ] {
            for (index, byte) in bytes.iter().enumerate() {
                memory.set_byte((region.start + index as u32) as u16, *byte);
            }
        }
        memory
    }
}

#[derive(Debug)]
struct NesCompiledArtifact {
    target: Arc<Vec<u8>>,
    metadata: TargetMetadata,
    origin: u16,
    bytes: Vec<u8>,
    driver: u16,
    external: Option<u16>,
}

#[derive(Debug)]
struct TargetMetadata {
    region: Region,
    reset: u16,
    nmi: u16,
    nmi_empty: u16,
    irq: u16,
    driver_operand: u16,
    nmi_operand: u16,
}

// The configuration parser already owns the two supported mirroring values.
pub(crate) fn build_rom(
    source: &[u8],
    chr: &[u8],
    mirroring: crate::nes_config::Mirroring,
    nmi: Option<&[u8]>,
    limit: Option<u64>,
) -> Result<Vec<u8>, String> {
    let image = build()?;
    let artifact = compile_nes(&image, source, nmi, limit)?;
    pack_nrom(&artifact, chr, mirroring)
}

fn pack_nrom(
    artifact: &NesCompiledArtifact,
    chr: &[u8],
    mirroring: crate::nes_config::Mirroring,
) -> Result<Vec<u8>, String> {
    const PRG_START: u32 = 0x8000;
    const ARENA_START: u32 = 0x9ffa;
    const VECTOR_START: u32 = 0xfffa;
    const HEADER: usize = 16;
    const PRG: usize = 32768;
    const CHR: usize = 8192;

    if chr.len() != CHR {
        return Err("invalid CHR length".into());
    }
    let runtime = artifact.metadata.region;
    if runtime.len == 0
        || usize::try_from(runtime.len).ok() != Some(artifact.target.len())
        || !runtime.within(PRG_START, ARENA_START)
    {
        return Err("invalid runtime range or length".into());
    }
    let arena_len = u32::try_from(artifact.bytes.len()).map_err(|_| "invalid arena length")?;
    let arena = Region {
        start: u32::from(artifact.origin),
        len: arena_len,
    };
    if arena.start != ARENA_START || arena.len == 0 || !arena.within(ARENA_START, VECTOR_START) {
        return Err("invalid arena range or length".into());
    }
    let m = &artifact.metadata;
    if [m.reset, m.nmi, m.nmi_empty, m.irq]
        .into_iter()
        .any(|entry| !runtime.contains(u32::from(entry), 1))
        || !arena.contains(u32::from(artifact.driver), 1)
        || artifact
            .external
            .is_some_and(|entry| !arena.contains(u32::from(entry), 1))
    {
        return Err("entry outside its image range".into());
    }
    let mut instructions = [0u32; 2];
    for (index, operand) in [m.driver_operand, m.nmi_operand].into_iter().enumerate() {
        let operand = u32::from(operand);
        let Some(opcode) = operand.checked_sub(1) else {
            return Err("invalid JSR operand range".into());
        };
        if !runtime.contains(opcode, 3) {
            return Err("invalid JSR operand range".into());
        }
        if artifact.target[(opcode - runtime.start) as usize] != 0x20 {
            return Err("invalid JSR opcode".into());
        }
        instructions[index] = opcode;
    }
    if instructions[0] < instructions[1] + 3 && instructions[1] < instructions[0] + 3 {
        return Err("overlapping JSR instructions".into());
    }

    let mut rom = vec![0xff; HEADER + PRG + CHR];
    rom[..HEADER].copy_from_slice(&[
        b'N',
        b'E',
        b'S',
        0x1a,
        2,
        1,
        u8::from(matches!(mirroring, crate::nes_config::Mirroring::Vertical)),
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
    ]);
    let offset = |address: u32| HEADER + (address - PRG_START) as usize;
    let target_offset = offset(runtime.start);
    rom[target_offset..target_offset + artifact.target.len()].copy_from_slice(&artifact.target);
    let arena_offset = offset(arena.start);
    rom[arena_offset..arena_offset + artifact.bytes.len()].copy_from_slice(&artifact.bytes);
    let driver_offset = offset(u32::from(m.driver_operand));
    rom[driver_offset..driver_offset + 2].copy_from_slice(&artifact.driver.to_le_bytes());
    if let Some(entry) = artifact.external {
        let nmi_offset = offset(u32::from(m.nmi_operand));
        rom[nmi_offset..nmi_offset + 2].copy_from_slice(&entry.to_le_bytes());
    }
    for (index, entry) in [
        if artifact.external.is_some() {
            m.nmi
        } else {
            m.nmi_empty
        },
        m.reset,
        m.irq,
    ]
    .into_iter()
    .enumerate()
    {
        let position = offset(VECTOR_START) + index * 2;
        rom[position..position + 2].copy_from_slice(&entry.to_le_bytes());
    }
    rom[HEADER + PRG..].copy_from_slice(chr);
    Ok(rom)
}

fn compile_nes(
    image: &NesLinkedImage,
    source: &[u8],
    external: Option<&[u8]>,
    limit: Option<u64>,
) -> Result<NesCompiledArtifact, String> {
    if external.is_some_and(|name| {
        name.is_empty() || name.len() > 8 || !name.iter().all(u8::is_ascii_lowercase)
    }) {
        return Err("invalid external name".into());
    }
    let framed = crate::frame_input(source, b"")?;
    let (outcome, mut cpu) = compile(image, framed, external, limit).map_err(|e| e.to_string())?;
    match outcome {
        HostOutcome::GuestExit { status: 0, .. } => {}
        HostOutcome::GuestExit { status, .. } => {
            let cause = match status {
                0x81 => "source or transport error",
                0x82 => "syntax error",
                0x83 => "literal range error",
                0x84 => "compiler resource error",
                0x85 => "external entry not found or invalid",
                _ => "unexpected guest status",
            };
            return Err(format!("NES compile guest status ${status:02x}: {cause}"));
        }
        HostOutcome::CycleLimit { cycles } => {
            return Err(format!("compile cycle limit at {cycles}"));
        }
        HostOutcome::Interrupted { signal } => {
            return Err(format!("compile interrupted by signal {signal}"));
        }
    }
    artifact_from_memory(image, &mut cpu.memory, external.is_some())
}

fn artifact_from_memory(
    image: &NesLinkedImage,
    memory: &mut Memory,
    requested: bool,
) -> Result<NesCompiledArtifact, String> {
    let result = image.metadata.result;
    if memory.get_byte(result + 6) != 1 {
        return Err("invalid compile result marker".into());
    }
    let mut word = |offset| {
        u16::from_le_bytes([
            memory.get_byte(result + offset),
            memory.get_byte(result + offset + 1),
        ])
    };
    let driver = word(0);
    let end = u32::from(word(2));
    let external = word(4);
    let origin = image.metadata.arena.start;
    if end <= origin
        || end > image.metadata.arena.end()?
        || end - origin > 0x6000
        || !(origin..end).contains(&u32::from(driver))
        || (requested && !(origin..end).contains(&u32::from(external)))
        || (!requested && external != 0)
    {
        return Err("invalid compile result range or entry".into());
    }
    let bytes = (origin..end)
        .map(|address| memory.get_byte(address as u16))
        .collect();
    Ok(NesCompiledArtifact {
        target: Arc::clone(&image.target),
        metadata: TargetMetadata {
            region: image.metadata.target,
            reset: image.metadata.reset,
            nmi: image.metadata.nmi,
            nmi_empty: image.metadata.nmi_empty,
            irq: image.metadata.irq,
            driver_operand: image.metadata.driver_operand,
            nmi_operand: image.metadata.nmi_operand,
        },
        origin: origin as u16,
        bytes,
        driver,
        external: requested.then_some(external),
    })
}

fn build() -> Result<NesLinkedImage, String> {
    let root = Path::new(env!("CARGO_MANIFEST_DIR"));
    let temp = crate::TempDir::new()?;
    let sources = [
        ("6502/target/zp_layout.s", false),
        ("6502/target/nes_cross_host.s", true),
        ("6502/frontend/basic.s", true),
        ("6502/frontend/source.s", true),
        ("6502/compiler/session.s", true),
        ("6502/compiler/arena.s", true),
        ("6502/compiler/emitter.s", true),
        ("6502/compiler/owner.s", true),
        ("6502/compiler/binding.s", true),
        ("6502/runtime/state.s", false),
        ("6502/runtime/primitives.s", false),
        ("6502/runtime/arithmetic.s", false),
        ("6502/target/nes_adapter.s", false),
        ("6502/target/nes_startup.s", false),
        ("6502/target/nes_interrupt.s", false),
        ("6502/target/nes_cross_stubs.s", false),
    ];
    let mut objects = Vec::new();
    for (index, (source, host)) in sources.iter().enumerate() {
        let object = temp.0.join(format!("{index}.o"));
        let path = root.join(source);
        let mut args = vec![
            OsStr::new("-D"),
            OsStr::new("NES_CROSS=1"),
            OsStr::new("-D"),
            OsStr::new("VTLXX_RAW"),
        ];
        if *host {
            args.extend([OsStr::new("-D"), OsStr::new("NES_CROSS_HOST=1")]);
        }
        args.extend([path.as_os_str(), OsStr::new("-o"), object.as_os_str()]);
        let output = crate::run_tool("ca65", "assemble NES cross", &args, &[])?;
        crate::require_success("assemble NES cross", "ca65", &output)?;
        objects.push(object);
    }
    let image = temp.0.join("cross.bin");
    let labels = temp.0.join("cross.lbl");
    let config = root.join("6502/target/nes_cross.cfg");
    let mut args: Vec<OsString> = vec![
        "-C".into(),
        config.into(),
        "-o".into(),
        image.clone().into(),
        "-Ln".into(),
        labels.clone().into(),
    ];
    args.extend(objects.into_iter().map(Into::into));
    let args: Vec<_> = args.iter().map(OsString::as_os_str).collect();
    let output = crate::run_tool("ld65", "link NES cross", &args, &[])?;
    crate::require_success("link NES cross", "ld65", &output)?;
    NesLinkedImage::from_link(
        std::fs::read(image).map_err(|e| e.to_string())?,
        &std::fs::read_to_string(labels).map_err(|e| e.to_string())?,
    )
}

fn compile(
    image: &NesLinkedImage,
    framed: Vec<u8>,
    external: Option<&[u8]>,
    limit: Option<u64>,
) -> Result<(HostOutcome, CPU<Memory, Nmos6502>), HostError> {
    compile_observed(image, framed, external, limit, &mut |_| {})
}

fn compile_observed(
    image: &NesLinkedImage,
    framed: Vec<u8>,
    external: Option<&[u8]>,
    limit: Option<u64>,
    on_complete: &mut impl FnMut(&CPU<Memory, Nmos6502>),
) -> Result<(HostOutcome, CPU<Memory, Nmos6502>), HostError> {
    let mut cpu = CPU::new(image.memory(), Nmos6502);
    cpu.registers.program_counter = image.metadata.entry;
    cpu.registers.stack_pointer.0 = 0xff;
    let name = external.unwrap_or_default();
    if name.len() > 8 {
        return Err(HostError::Image("external name exceeds eight bytes".into()));
    }
    cpu.memory
        .set_byte(image.metadata.external_len, name.len() as u8);
    for (index, byte) in name.iter().enumerate() {
        cpu.memory
            .set_byte(image.metadata.external_name + index as u16, *byte);
    }
    let mut input = HostInput::memory(framed);
    loop {
        if limit.is_some_and(|limit| cpu.cycles >= limit) {
            return Ok((HostOutcome::CycleLimit { cycles: cpu.cycles }, cpu));
        }
        let pc = cpu.registers.program_counter;
        if pc == image.metadata.complete {
            on_complete(&cpu);
        }
        if pc == image.metadata.wait {
            services::input_service(&mut cpu, false, &mut input);
        } else if pc == image.metadata.halt {
            return Ok((
                HostOutcome::GuestExit {
                    status: cpu.registers.accumulator,
                    cycles: cpu.cycles,
                },
                cpu,
            ));
        } else if (0x7ff0..=0x7fff).contains(&pc) {
            return Err(HostError::Service(format!(
                "unsupported NES host service at ${pc:04x}"
            )));
        } else {
            cpu.single_step();
        }
    }
}

#[cfg(test)]
#[path = "nes_contract_tests.rs"]
mod contract_tests;

#[cfg(test)]
mod image_tests {
    use super::*;

    #[test]
    fn label_parser_rejects_conflicting_values() {
        assert!(labels("al 000001 .same\nal 000002 .same\n").is_err());
        assert!(labels("al nothex .name\n").is_err());
    }

    #[test]
    #[ignore = "requires ca65 and ld65"]
    fn linker_rejects_host_capacity_overflow() {
        let temp = crate::TempDir::new().unwrap();
        let source = temp.0.join("overflow.s");
        let object = temp.0.join("overflow.o");
        let output = temp.0.join("overflow.bin");
        std::fs::write(&source, ".segment \"HOST_CODE\"\n.res $7800\n").unwrap();
        let assembled = crate::run_tool(
            "ca65",
            "assemble overflow",
            &[source.as_os_str(), OsStr::new("-o"), object.as_os_str()],
            &[],
        )
        .unwrap();
        assert!(assembled.status.success());
        let config = Path::new(env!("CARGO_MANIFEST_DIR")).join("6502/target/nes_cross.cfg");
        let linked = crate::run_tool(
            "ld65",
            "link overflow",
            &[
                OsStr::new("-C"),
                config.as_os_str(),
                OsStr::new("-o"),
                output.as_os_str(),
                object.as_os_str(),
            ],
            &[],
        )
        .unwrap();
        assert!(!linked.status.success());
        assert!(String::from_utf8_lossy(&linked.stderr).contains("overflow"));
    }

    #[test]
    #[ignore = "requires ca65 and ld65"]
    fn malformed_link_metadata_and_bytes_are_rejected() {
        let image = build().unwrap();
        let bytes = [image.host.as_slice(), image.target.as_slice()].concat();
        let encode = |symbols: &HashMap<String, u32>| {
            symbols
                .iter()
                .map(|(name, value)| format!("al {value:06x} .{name}\n"))
                .collect::<String>()
        };
        assert!(NesLinkedImage::from_link(bytes.clone(), &encode(&image.symbols)).is_ok());
        for (name, value) in [
            ("__ARENA_SIZE__", 1),
            ("__HOST_BSS_LOAD__", 0x7ff0),
            ("__ZEROPAGE_SIZE__", 0x101),
            ("nes_driver_operand", 0xffff),
            ("nes_cross_wait", 0xfff0),
            ("cc_arena", 0xffff),
        ] {
            let mut symbols = image.symbols.clone();
            symbols.insert(name.into(), value);
            assert!(
                NesLinkedImage::from_link(bytes.clone(), &encode(&symbols)).is_err(),
                "{name}"
            );
        }
        let mut symbols = image.symbols.clone();
        symbols.remove("nes_reset");
        assert!(NesLinkedImage::from_link(bytes.clone(), &encode(&symbols)).is_err());
        assert!(
            NesLinkedImage::from_link(bytes[..bytes.len() - 1].to_vec(), &encode(&image.symbols))
                .is_err()
        );
        let mut damaged = bytes;
        let operand =
            usize::from(image.metadata.driver_operand) - image.metadata.target.start as usize;
        damaged[image.host.len() + operand - 1] = 0xea;
        assert!(NesLinkedImage::from_link(damaged, &encode(&image.symbols)).is_err());
    }

    #[test]
    #[ignore = "requires ca65 and ld65"]
    fn compile_uses_shared_scratch_without_starting_runtime() {
        let image = build().unwrap();
        let mut cpu = CPU::new(image.memory(), Nmos6502);
        cpu.registers.program_counter = image.metadata.entry;
        cpu.registers.stack_pointer.0 = 0xff;
        for address in image.metadata.target_bss.start..image.metadata.target_bss.end().unwrap() {
            cpu.memory.set_byte(address as u16, 0xa5);
        }
        let mut input =
            HostInput::memory(crate::frame_input(b".NN:=3*7 .MM:=.NN+5-2 A=.MM", b"").unwrap());
        let scratch = image.symbols["work_q"] as u16;
        let divisor = image.symbols["work_d"] as u16;
        let mut saw_scratch_write = false;
        loop {
            assert!(cpu.cycles < 10_000_000);
            let pc = cpu.registers.program_counter;
            if pc == image.metadata.complete {
                break;
            }
            assert_ne!(pc, image.metadata.halt, "unexpected compile failure");
            for name in [
                "rt_init",
                "nes_reset",
                "nes_driver",
                "serial_in",
                "serial_out",
                "halt",
            ] {
                assert_ne!(
                    u32::from(pc),
                    image.symbols[name],
                    "runtime started: {name}"
                );
            }
            if pc == image.metadata.wait {
                services::input_service(&mut cpu, false, &mut input);
            } else {
                cpu.single_step();
            }
            saw_scratch_write |= (scratch..scratch + 2)
                .chain(divisor..divisor + 2)
                .any(|address| cpu.memory.get_byte(address) != 0xa5);
        }
        assert!(saw_scratch_write);
        println!("constant-expression compile: {} cycles", cpu.cycles);
        for address in image.metadata.target_bss.start..image.metadata.target_bss.end().unwrap() {
            let address = address as u16;
            if !(scratch..scratch + 2).contains(&address)
                && !(divisor..divisor + 2).contains(&address)
            {
                assert_eq!(
                    cpu.memory.get_byte(address),
                    0xa5,
                    "runtime BSS changed at {address:04x}"
                );
            }
        }
    }

    #[test]
    #[ignore = "requires ca65 and ld65"]
    fn source_wait_fatal_reaches_host_stop() {
        let image = build().unwrap();
        let mut cpu = CPU::new(image.memory(), Nmos6502);
        cpu.registers.program_counter = image.metadata.entry;
        cpu.registers.stack_pointer.0 = 0xff;
        let mut injected = false;
        loop {
            assert!(cpu.cycles < 100_000);
            let pc = cpu.registers.program_counter;
            if pc == image.metadata.halt {
                break;
            }
            assert_ne!(pc, image.metadata.complete);
            assert_ne!(u32::from(pc), image.symbols["halt"]);
            if pc == image.metadata.wait {
                cpu.registers.index_x = 3;
                services::return_from_service(&mut cpu);
                injected = true;
            } else {
                cpu.single_step();
            }
        }
        assert!(injected);
        assert_eq!(cpu.registers.accumulator, 6);
    }
}
