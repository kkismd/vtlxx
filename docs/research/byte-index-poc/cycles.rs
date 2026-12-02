use mos6502::{cpu::CPU, instruction::Nmos6502, memory::{Bus, Memory}};
use std::{collections::HashMap, env, fs};

fn main() {
    let args: Vec<_> = env::args().collect();
    let image = fs::read(&args[1]).unwrap();
    let labels: HashMap<String, u16> = fs::read_to_string(&args[2]).unwrap().lines()
        .filter_map(|line| {
            let fields: Vec<_> = line.split_whitespace().collect();
            if fields.len() != 3 { return None; }
            Some((fields[2].to_string(), u16::from_str_radix(fields[1], 16).ok()?))
        }).collect();
    let source = fs::read(&args[3]).unwrap();
    let mut input = Vec::from(u16::try_from(source.len()).unwrap().to_le_bytes());
    input.extend_from_slice(&source);
    let mut memory = Memory::new();
    for (offset, byte) in image.into_iter().enumerate() {
        memory.set_byte(0x0200 + u16::try_from(offset).unwrap(), byte);
    }
    let mut cpu = CPU::new(memory, Nmos6502);
    cpu.registers.program_counter = 0x0200;
    cpu.registers.stack_pointer.0 = 0xff;
    let mut cursor = 0;
    let mut output = Vec::new();
    let names = [".fe_compile_run", ".probe_compiled", ".probe_runtime", ".probe_returned", ".probe_success"];
    let mut times = [None; 5];
    // Observe S before every guest instruction and after each host-service
    // return, without inserting probe instructions into the product image.
    // Sample on both sides of marker transitions, so each phase includes its
    // entry S and the result of its last instruction.
    let mut phase = 0;
    let mut phase_start = [None; 5];
    let mut phase_min = [u8::MAX; 5];
    phase_start[0] = Some(cpu.registers.stack_pointer.0);
    let mut active = None;
    let mut main_active = None;
    let main = labels[".cc_arena"] + args[7].parse::<u16>().unwrap();
    let mut main_cycles = None;
    let mut procedure_cycles = Vec::new();
    loop {
        let pc = cpu.registers.program_counter;
        phase_min[phase] = phase_min[phase].min(cpu.registers.stack_pointer.0);
        let procedure = labels[".cc_arena"] + 1;
        if pc == procedure {
            assert!(active.is_none());
            active = Some((cpu.cycles, cpu.registers.stack_pointer.0));
        }
        if pc == main { main_active = Some((cpu.cycles, cpu.registers.stack_pointer.0)); }
        for (index, name) in names.iter().enumerate() {
            if pc == labels[*name] {
                assert!(times[index].replace(cpu.cycles).is_none(), "repeated marker {name}");
                if index < 4 {
                    phase = index + 1;
                    phase_start[phase] = Some(cpu.registers.stack_pointer.0);
                }
                if index == 2 {
                    for y in 0..16u16 { for x in 0..16u16 {
                        cpu.memory.set_byte(0xa000+y*16+x, ((x*3+y*5)%4) as u8);
                    }}
                    for id in 0..4u16 { for t in 0..4u16 {
                        cpu.memory.set_byte(0xa500+t*256+id, (11+id*10+t) as u8);
                    }}
                    if args.get(8).is_some_and(|v| v == "window" || v == "band") {
                        for i in 0..256u16 {
                            cpu.memory.set_byte(0xa000+i, (10+((i%16)*3+(i/16)*5)%4) as u8);
                            cpu.memory.set_byte(0xa100+i, (20+((i%16)*3+(16+i/16)*5)%4) as u8);
                        }
                    }
                    if args.get(8).is_some_and(|v| v == "band") {
                        for y in 0..32u16 { for x in 0..16u16 { cpu.memory.set_byte(0xa000+y*16+x, ((x*3+y*5+y/16)%4) as u8); } }
                    }
                    if args.get(8).is_some_and(|v| v == "attribute" || v == "attributes") {
                        for i in 0..32u16 { cpu.memory.set_byte(0xb000+i, 0xac); }
                        for i in 0..4u16 { for q in 0..4u16 { cpu.memory.set_byte(0xa500+q*256+i, (i << (2*q)) as u8); } }
                    }
                }
                if index == 1 {
                    let pointer = labels[".cc_cursor"];
                    let end = u16::from_le_bytes([cpu.memory.get_byte(pointer), cpu.memory.get_byte(pointer + 1)]);
                    let start = labels[".cc_arena"];
                    assert_eq!(cpu.memory.get_byte(start), 0x60, "expected empty first chunk");
                    let bytes: Vec<_> = (start..end).map(|address| format!("{:02X}", cpu.memory.get_byte(address))).collect();
                    println!("{} generated ${start:04X}..${end:04X} (exclusive): {}", args[3], bytes.join(" "));
                }
            }
        }
        let sp = cpu.registers.stack_pointer.0;
        phase_min[phase] = phase_min[phase].min(sp);
        if cpu.cycles > 500_000_000 { panic!("cycle limit"); }
        if pc == 0xfff2 {
            assert_eq!(cpu.registers.accumulator, 0, "guest failure");
            break;
        }
        if matches!(pc, 0xffef..=0xfff1) {
            match pc {
                0xffef | 0xfff0 => {
                    if let Some(byte) = input.get(cursor) {
                        cpu.registers.accumulator = *byte;
                        cpu.registers.index_x = 0;
                        cursor += 1;
                    } else { cpu.registers.index_x = 2; }
                }
                0xfff1 => output.push(cpu.registers.accumulator),
                _ => unreachable!(),
            }
            cpu.registers.stack_pointer.increment();
            let low = cpu.memory.get_byte(cpu.registers.stack_pointer.to_u16());
            cpu.registers.stack_pointer.increment();
            let high = cpu.memory.get_byte(cpu.registers.stack_pointer.to_u16());
            cpu.registers.program_counter = u16::from_le_bytes([low, high]).wrapping_add(1);
        } else {
            let returning = active.is_some_and(|(_, sp)| {
                cpu.registers.stack_pointer.0 == sp && cpu.memory.get_byte(pc) == 0x60
            });
            let main_returning = main_active.is_some_and(|(_, sp)| cpu.registers.stack_pointer.0 == sp && cpu.memory.get_byte(pc) == 0x60);
            cpu.single_step();
            if main_returning { let (start, _) = main_active.take().unwrap(); main_cycles = Some(cpu.cycles - start); }
            if returning {
                println!("body_bytes={}", pc - procedure + 1);
                let (start, _) = active.take().unwrap();
                procedure_cycles.push(cpu.cycles - start);
            }
        }
    }
    let t = times.map(|time| time.expect("missing phase marker"));
    assert_eq!(output, args[4].as_bytes(), "fixture output");
    let expected = fs::read(&args[5]).unwrap();
    let actual: Vec<u8> = (0..expected.len()).map(|i| cpu.memory.get_byte(0xb000+i as u16)).collect();
    assert_eq!(actual, expected, "all output bytes");
    let regs = labels[".rt_regs"];
    let cells: Vec<u16> = (0..26).map(|i| u16::from_le_bytes([cpu.memory.get_byte(regs+i*2), cpu.memory.get_byte(regs+i*2+1)])).collect();
    let expected_cells: Vec<u16> = args[6].split(',').map(|s| s.parse().unwrap()).collect();
    let cell_indices: &[usize] = match args.get(8).map(String::as_str) { Some("attribute") => &[9,16], Some("attributes") => &[1,9,15,16], Some("window") => &[8,9,16], Some("band") => &[0,1,8,9], _ => &[0,1,8,9] };
    for (i, expected) in cell_indices.iter().zip(expected_cells) { assert_eq!(cells[*i], expected, "Cell {}", i); }
    println!("verified {} bytes; A,B,I,J={:?}", expected.len(), [cells[0],cells[1],cells[8],cells[9]]);
    for i in 0..26 { if !cell_indices.contains(&i) { assert_eq!(cells[i], 0, "Cell {}", i); } }
    println!("main_including_rts={}", main_cycles.expect("main not observed"));
    if args.get(8).is_none() { assert!(!procedure_cycles.is_empty(), "no procedure calls observed"); }
    let starts = phase_start.map(|value| value.expect("missing phase entry"));
    println!("{} source={} startup={} compile={} setup={} runtime={} return={} total={} procedure_including_rts={:?} including_jsr={:?} output={:?}",
        args[3], source.len(), t[0], t[1]-t[0], t[2]-t[1], t[3]-t[2],
        t[4]-t[3], cpu.cycles, procedure_cycles,
        procedure_cycles.iter().map(|cycles| cycles + 6).collect::<Vec<_>>(), output);
    println!("{} stack_s_start={starts:02X?} stack_s_min={phase_min:02X?} phases=[startup,compile,setup,runtime,return]", args[3]);
}
