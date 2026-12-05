use mos6502::{cpu::CPU, instruction::Nmos6502, memory::{Bus, Memory}};
use std::{env, fs};

fn call(cpu: &mut CPU<Memory, Nmos6502>, entry: u16) {
    cpu.memory.set_byte(0x1ff, 0x6f);
    cpu.memory.set_byte(0x1fe, 0xff);
    cpu.registers.stack_pointer.0 = 0xfd;
    cpu.registers.program_counter = entry;
    for _ in 0..1_000_000 {
        if cpu.registers.program_counter == 0x7000 { return; }
        cpu.single_step();
    }
    panic!("execution did not return: ${:04x}", cpu.registers.program_counter);
}

fn main() {
    let args: Vec<_> = env::args().collect();
    let image = fs::read(".tmp/issue-748/split/split.bin").unwrap();
    let artifact = fs::read(&args[1]).unwrap();
    let mut memory = Memory::new();
    for (i, byte) in image[0x18fc..image.len()-6].iter().enumerate() {
        memory.set_byte(0x8000 + i as u16, *byte);
    }
    let start = u16::from_le_bytes([artifact[0], artifact[1]]);
    let driver = u16::from_le_bytes([artifact[4], artifact[5]]);
    for (i, byte) in artifact[6..].iter().enumerate() { memory.set_byte(start + i as u16, *byte); }
    let mut cpu = CPU::new(memory, Nmos6502);
    call(&mut cpu, 0x8000); // rt_init, independently obtained from link map
    call(&mut cpu, driver);
    let mut cell = |addr| u16::from_le_bytes([cpu.memory.get_byte(addr), cpu.memory.get_byte(addr+1)]);
    let a = cell(0x29); let b = cell(0x2b);
    let storage3 = cell(0x306);
    let mem600 = cpu.memory.get_byte(0x600);
    match args[2].as_str() {
        "call" => assert_eq!((a,b), (7,0)),
        "labels" => assert_eq!((a,b), (1,0)),
        "flow" => assert_eq!((a,b), (2,3)),
        "static" => assert_eq!((a,b), (b'Y' as u16,0)),
        "storage" => assert_eq!((a,b,storage3), (0x1234,0x1234,0x1234)),
        "indexed" => assert_eq!((a,b,mem600), (0,7,7)),
        "chunks" => assert_eq!((a,b), (3,2)),
        _ => panic!("unknown fixture"),
    }
    println!("{}: A={a:#06x} B={b:#06x} @3={storage3:#06x} $0600={mem600:#04x}, cycles {}", args[2], cpu.cycles);
}
