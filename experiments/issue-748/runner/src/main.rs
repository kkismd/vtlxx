use mos6502::{cpu::CPU, instruction::Nmos6502, memory::{Bus, Memory}, registers::Status};
use std::{env, fs};

fn return_from_service(cpu: &mut CPU<Memory, Nmos6502>) {
    cpu.registers.stack_pointer.increment();
    let low = cpu.memory.get_byte(cpu.registers.stack_pointer.to_u16());
    cpu.registers.stack_pointer.increment();
    let high = cpu.memory.get_byte(cpu.registers.stack_pointer.to_u16());
    cpu.registers.program_counter = u16::from_le_bytes([low, high]).wrapping_add(1);
}

fn run_nmi(rom_path: &str) {
    let rom = fs::read(rom_path).unwrap();
    assert_eq!(rom.len(), 40976);
    assert_eq!(&rom[..4], b"NES\x1a");
    let prg = &rom[16..16 + 32768];
    let mut memory = Memory::new();
    for (offset, byte) in prg.iter().copied().enumerate() {
        memory.set_byte(0x8000 + offset as u16, byte);
    }
    for address in 0x01f7..=0x01ff {
        memory.set_byte(address, 0xa5);
    }
    memory.set_byte(0x01ff, 0x90);
    memory.set_byte(0x01fe, 0x00);
    memory.set_byte(0x01fd, 0xe9);
    let mut cpu = CPU::new(memory, Nmos6502);
    cpu.registers.program_counter = u16::from_le_bytes([
        cpu.memory.get_byte(0xfffa), cpu.memory.get_byte(0xfffb),
    ]);
    cpu.registers.stack_pointer.0 = 0xfc;
    cpu.registers.accumulator = 0x12;
    cpu.registers.index_x = 0x34;
    cpu.registers.index_y = 0x56;
    cpu.registers.status = Status::from_bits_truncate(0xed);
    for _ in 0..1000 {
        if cpu.registers.program_counter == 0x9000 && cpu.registers.stack_pointer.0 == 0xff {
            assert_eq!(cpu.registers.accumulator, 0x12);
            assert_eq!(cpu.registers.index_x, 0x34);
            assert_eq!(cpu.registers.index_y, 0x56);
            assert_eq!(cpu.registers.status.bits(), 0xe9);
            assert_eq!(cpu.registers.stack_pointer.0, 0xff);
            assert_eq!(cpu.memory.get_byte(0x2003), 0);
            assert_eq!(cpu.memory.get_byte(0x4014), 2);
            assert_eq!(cpu.memory.get_byte(0x01f7), 0xa5);
            assert_eq!(cpu.cycles, 59);
            println!("NMI instruction probe: {} cycles + 7-cycle hardware entry; A/X/Y/P restored; S=$FF; MMIO stores observed; no PPU/DMA model", cpu.cycles);
            return;
        }
        cpu.single_step();
    }
    panic!("NMI wrapper did not RTI to the interrupted PC");
}

fn run_reset(rom_path: &str, halt: u16) {
    let rom = fs::read(rom_path).unwrap();
    assert_eq!(rom.len(), 40976);
    let prg = &rom[16..16 + 32768];
    let mut memory = Memory::new();
    for address in 0..0x0800u16 {
        memory.set_byte(address, 0xa5);
    }
    for (offset, byte) in prg.iter().copied().enumerate() {
        memory.set_byte(0x8000 + offset as u16, byte);
    }
    memory.set_byte(0x2002, 0x80); // flat-memory stand-in so both VBlank polls pass
    let mut cpu = CPU::new(memory, Nmos6502);
    cpu.registers.program_counter = u16::from_le_bytes([
        cpu.memory.get_byte(0xfffc), cpu.memory.get_byte(0xfffd),
    ]);
    cpu.registers.stack_pointer.0 = 0x00;
    let mut min_sp = 0xffu8;
    for _ in 0..2_000_000 {
        if cpu.registers.program_counter == halt {
            assert_eq!(cpu.memory.get_byte(0x0200), 0);
            assert_eq!(cpu.memory.get_byte(0x0300), 0);
            assert_eq!(cpu.memory.get_byte(0x04ff), 0);
            assert_eq!(cpu.memory.get_byte(0x0700), 0);
            assert_eq!(cpu.memory.get_byte(0x2003), 0);
            assert_eq!(cpu.memory.get_byte(0x4014), 2);
            println!("RESET/driver instruction probe: halted at ${halt:04X}, cycles {}, min S ${min_sp:02X}; RAM init and MMIO stores observed; PPU/DMA not modeled", cpu.cycles);
            return;
        }
        cpu.single_step();
        min_sp = min_sp.min(cpu.registers.stack_pointer.0);
    }
    panic!("RESET/driver did not reach the expected target halt");
}

fn main() {
    let args: Vec<_> = env::args().collect();
    if args[1] == "--nmi" {
        run_nmi(&args[2]);
        return;
    }
    if args[1] == "--reset" {
        run_reset(&args[2], u16::from_str_radix(&args[3], 16).unwrap());
        return;
    }
    let image = fs::read(&args[1]).unwrap();
    let input = fs::read(&args[2]).unwrap();
    let _ = fs::remove_file(&args[3]);
    let host_size = 0x18fcusize;
    let target_size = image.len() - host_size - 6;
    assert_eq!(image.len(), host_size + target_size + 6);
    let mut memory = Memory::new();
    for (offset, byte) in image[..host_size].iter().copied().enumerate() {
        memory.set_byte(0x0200 + offset as u16, byte);
    }
    for (offset, byte) in image[host_size..host_size + target_size].iter().copied().enumerate() {
        memory.set_byte(0x8000 + offset as u16, byte);
    }
    for (offset, byte) in image[host_size + target_size..].iter().copied().enumerate() {
        memory.set_byte(0xfffa + offset as u16, byte);
    }
    let mut cpu = CPU::new(memory, Nmos6502);
    cpu.registers.program_counter = 0x0200;
    cpu.registers.stack_pointer.0 = 0xff;
    let mut input_at = 0usize;
    let mut output = Vec::new();
    let mut min_sp = 0xffu8;
    for _ in 0..100_000_000u32 {
        match cpu.registers.program_counter {
            0x7ff0 => {
                if let Some(byte) = input.get(input_at).copied() {
                    input_at += 1;
                    cpu.registers.accumulator = byte;
                    cpu.registers.index_x = 0;
                } else {
                    cpu.registers.accumulator = 0;
                    cpu.registers.index_x = 2;
                }
                return_from_service(&mut cpu);
            }
            0x7ff1 => {
                output.push(cpu.registers.accumulator);
                return_from_service(&mut cpu);
            }
            0x7ff2 => {
                let status = cpu.registers.accumulator;
                if status != 0 {
                    eprintln!("guest halt status {status:#04x}, cycles {}, min S ${min_sp:02X}", cpu.cycles);
                    std::process::exit(i32::from(status));
                }
                eprintln!("compile cycles {}, min S ${min_sp:02X}", cpu.cycles);
                fs::write(&args[3], output).unwrap();
                return;
            }
            _ => {
                cpu.single_step();
                min_sp = min_sp.min(cpu.registers.stack_pointer.0);
            }
        }
    }
    panic!("compile-only image exceeded instruction limit");
}
