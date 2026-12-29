use super::{Temp, check_failure, compile};
use mos6502::{
    cpu::CPU,
    instruction::Nmos6502,
    memory::{Bus, Memory},
};
use std::fs;

fn prg(d: &Temp, s: &str) -> Vec<u8> {
    let out = compile(d, s.as_bytes());
    assert!(
        out.status.success(),
        "{}",
        String::from_utf8_lossy(&out.stderr)
    );
    let p = fs::read(d.0.join("out.prg")).unwrap();
    assert_eq!(p.len(), 32768);
    p
}

// Actual target CPU and exact JSR/RTS pairs; no compiler metadata is consulted.
// Logical depth is independent of the wrapping 8-bit SP.
fn observe(p: &[u8], x: u8, y: u8) -> (Vec<u16>, usize, [u8; 3], u8) {
    let mut mem = Memory::new();
    mem.set_bytes(0x8000, p);
    for a in 0x100..0x200 {
        mem.set_byte(a, 0xaf);
    }
    mem.set_byte(0x300, 0x73);
    let mut cpu = CPU::new(mem, Nmos6502);
    cpu.registers.program_counter = 0x8100;
    cpu.registers.stack_pointer.0 = 0xff;
    cpu.registers.accumulator = 0x9a;
    cpu.registers.index_x = x;
    cpu.registers.index_y = y;
    let mut live = Vec::<u16>::new();
    let mut targets = Vec::new();
    let mut max = 0;
    for _ in 0..4096 {
        let pc = cpu.registers.program_counter;
        let sp = cpu.registers.stack_pointer.0;
        let op = cpu.memory.get_byte(pc);
        let dest = u16::from_le_bytes([cpu.memory.get_byte(pc + 1), cpu.memory.get_byte(pc + 2)]);
        assert!(cpu.single_step());
        match op {
            0x20 => {
                assert!(live.len() < 128);
                assert_eq!(cpu.registers.program_counter, dest);
                assert_eq!(cpu.registers.stack_pointer.0, sp.wrapping_sub(2));
                let [lo, hi] = (pc + 2).to_le_bytes();
                assert_eq!(cpu.memory.get_byte(0x100 + u16::from(sp)), hi);
                assert_eq!(
                    cpu.memory.get_byte(0x100 + u16::from(sp.wrapping_sub(1))),
                    lo
                );
                live.push(pc + 3);
                targets.push(dest);
                max = max.max(live.len());
            }
            0x60 => {
                assert_eq!(Some(cpu.registers.program_counter), live.pop());
                assert_eq!(cpu.registers.stack_pointer.0, sp.wrapping_add(2));
                if live.is_empty() {
                    assert_eq!(
                        (cpu.registers.program_counter, cpu.registers.stack_pointer.0),
                        (0x8103, 0xff)
                    );
                    let r = cpu.registers;
                    return (
                        targets,
                        max,
                        [r.accumulator, r.index_x, r.index_y],
                        cpu.memory.get_byte(0x300),
                    );
                }
            }
            _ => assert_eq!(cpu.registers.stack_pointer.0, sp),
        }
    }
    panic!("startup did not return");
}

#[test]
fn ug03_direct_call_effects_and_early_return() {
    let d = Temp::new();
    let p = prg(
        &d,
        "byte n; proc leaf(in X,Y;out X){if Y==0{return;}X++;n=X;} proc middle(in Y,X;out X){using X{call leaf;}} proc main(clobber X){using X{call middle;call middle;}}entry main;",
    );
    // An explicit call adds no hidden moves or saves; using emits no code.
    assert_eq!(
        &p[512..539],
        &[
            0xc0, 0, 0xf0, 3, 0x4c, 8, 0x82, 0x60, 0xe8, 0x8e, 0, 3, 0x60, 0x20, 0, 0x82, 0x60,
            0x20, 13, 0x82, 0x20, 13, 0x82, 0x60, 0, 0, 0
        ]
    );
    for (y, final_x, ram) in [(0, 0x41, 0x73), (0xcf, 0x43, 0x43)] {
        assert_eq!(
            observe(&p, 0x41, y),
            (
                vec![0x8211, 0x820d, 0x8200, 0x820d, 0x8200],
                3,
                [0x9a, final_x, y],
                ram
            )
        );
    }
    let p = prg(
        &d,
        "byte n;proc reader(in Y){n=Y;}proc f(in X;clobber X){call reader; X++;}proc p(clobber X){call f;}entry p;",
    );
    assert_eq!(observe(&p, 17, 0xbb).2, [0x9a, 18, 0xbb]);
    assert_eq!(observe(&p, 17, 0xbb).3, 0xbb);
}

#[test]
fn ug03_call_diagnostics_preserve_output() {
    let d = Temp::new();
    let dest = d.0.join("out.prg");
    for (code, input) in [
        (2, "proc p(in @){}"),
        (2, "proc p(in X,@){}"),
        (2, "proc p(out X;@){}"),
        (2, "proc p(out X;@in Y){}"),
        (2, "proc p(in X;@in Y){}"),
        (4, "proc p(in X,@X){}"),
        (4, "proc p(out Y,@Y){}"),
        (4, "proc p(out @A){}"),
        (4, "proc p(out Y;clobber A,@Y){}"),
        (4, "proc p(in X){} entry @p;"),
        (4, "proc p(out Y){} entry @p;"),
        (3, "proc p(){call @p;}"),
        (3, "proc p(){call @later;}proc later(){}"),
        (3, "byte n;proc p(){call @n;}"),
        (4, "proc q(out X,Y){}proc p(clobber X,Y){using X{@call q;}}"),
        (4, "proc q(clobber Y){}proc p(clobber Y){using Y{@call q;}}"),
        (4, "proc q(in X;out X){}proc p(){using X{@call q;}}"),
        (4, "proc q(clobber X){}proc p(){@call q;}"),
        (4, "proc q(){}proc p(clobber A){using A{@call q;}}"),
        (
            4,
            "proc q(out Y){}proc m(out Y){@call q;}proc p(clobber Y){using Y{call m;}}",
        ),
        (4, "proc q(in X){@X++; X--;}"),
        (4, "byte n;proc q(in X){@if n==0{}}"),
        (2, "proc q(){}proc p(){call q@();}"),
    ] {
        check_failure(&d, code, input);
        assert!(!dest.exists());
        fs::write(&dest, b"previous").unwrap();
        check_failure(&d, code, input);
        assert_eq!(fs::read(&dest).unwrap(), b"previous");
        fs::remove_file(&dest).unwrap();
    }
}

#[test]
fn ug03_call_stack_only_the_selected_path() {
    let d = Temp::new();
    let mut s = String::from("proc p0(){}");
    // More than 256 nodes exposes a wrapping 8-bit *count*, not just a
    // wrapping byte size. Selecting an unrelated short path remains legal.
    for i in 1..=258 {
        s += &format!("proc p{i}(){{call p{};}}", i - 1);
    }
    let p = prg(&d, &format!("{s}entry p127;"));
    let (path, max, regs, ram) = observe(&p, 0xa3, 0x17);
    assert_eq!(max, 128);
    assert_eq!(path.len(), 128);
    assert_eq!(path[127], 0x8200);
    assert_eq!((regs, ram), ([0x9a, 0xa3, 0x17], 0x73));
    for n in [128, 256, 258] {
        check_failure(&d, 9, &format!("{s}entry @p{n};"));
        assert_eq!(fs::read(d.0.join("out.prg")).unwrap(), p);
    }
    let p = prg(
        &d,
        &format!(
            "{s}proc siblings(){{{}}}entry siblings;",
            "call p0;".repeat(130)
        ),
    );
    let (path, max, _, _) = observe(&p, 0x44, 0xac);
    assert_eq!(max, 2);
    assert_eq!(path.len(), 131);
}
