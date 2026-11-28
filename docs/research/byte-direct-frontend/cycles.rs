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
    let mut active = None;
    let mut procedure_cycles = Vec::new();
    loop {
        let pc = cpu.registers.program_counter;
        let procedure = labels[".cc_arena"] + 1;
        if pc == procedure {
            assert!(active.is_none());
            active = Some((cpu.cycles, cpu.registers.stack_pointer.0));
        }
        for (index, name) in names.iter().enumerate() {
            if pc == labels[*name] {
                assert!(times[index].replace(cpu.cycles).is_none(), "repeated marker {name}");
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
            cpu.single_step();
            if returning {
                let (start, _) = active.take().unwrap();
                procedure_cycles.push(cpu.cycles - start);
            }
        }
    }
    let t = times.map(|time| time.expect("missing phase marker"));
    assert_eq!(output, args[4].as_bytes(), "fixture output");
    assert!(!procedure_cycles.is_empty(), "no procedure calls observed");
    println!("{} source={} startup={} compile={} setup={} runtime={} return={} total={} procedure_including_rts={:?} including_jsr={:?} output={:?}",
        args[3], source.len(), t[0], t[1]-t[0], t[2]-t[1], t[3]-t[2],
        t[4]-t[3], cpu.cycles, procedure_cycles,
        procedure_cycles.iter().map(|cycles| cycles + 6).collect::<Vec<_>>(), output);
}
