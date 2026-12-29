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

#[test]
fn restricted_assignment_matches_explicit_transfers_and_call() {
    let d = Temp::new();
    // n is both the old input and result slot. The callee overwrites it
    // with the other argument, so loading it late or storing early is visible.
    // No assertion about A's accidental value when a cross transfer clobbers it.
    for (abi, actual, explicit, callee, contract, x, y, expected, preserve_a) in [
        (
            "out X",
            "",
            "call f;n=X;",
            "X++;",
            "X",
            0x42,
            0x92,
            (0x43, 0x92, 0x43),
            true,
        ),
        (
            "in Y;out Y",
            "n",
            "Y=n;call f;n=Y;",
            "Y++;",
            "Y",
            0x42,
            0x92,
            (0x42, 0x74, 0x74),
            true,
        ),
        (
            "in X,Y;out X",
            "n,k",
            "X=n;Y=k;call f;n=X;",
            "n=Y;X++;",
            "X,Y",
            0x42,
            0x92,
            (0x74, 0xd2, 0x74),
            true,
        ),
        (
            "in Y,X;out Y",
            "n,19",
            "Y=n;X=19;call f;n=Y;",
            "n=X;Y--;",
            "X,Y",
            0x42,
            0x92,
            (19, 0x72, 0x72),
            true,
        ),
        (
            "in X,Y;out X",
            "X,Y",
            "X=X;Y=Y;call f;n=X;",
            "n=Y;X++;",
            "X,Y",
            0x42,
            0x92,
            (0x43, 0x92, 0x43),
            true,
        ),
        (
            "in Y,X;out Y",
            "Y,X",
            "Y=Y;X=X;call f;n=Y;",
            "n=X;Y--;",
            "X,Y",
            0x42,
            0x92,
            (0x42, 0x91, 0x91),
            true,
        ),
        (
            "in X;out X",
            "Y",
            "X=Y;call f;n=X;",
            "X++;",
            "A,X",
            0x42,
            0x92,
            (0x93, 0x92, 0x93),
            false,
        ),
        (
            "in Y;out Y",
            "X",
            "Y=X;call f;n=Y;",
            "Y--;",
            "A,Y",
            0x42,
            0x92,
            (0x42, 0x41, 0x41),
            false,
        ),
    ] {
        let pre = format!(
            "byte n;const k=$d2;proc decoy(out X){{X--;}}proc f({abi}){{{callee}}} proc p(clobber {contract}){{using X,Y{{"
        );
        let tail = "}}entry p;";
        let p = prg(&d, &format!("{pre}n=f({actual});{tail}"));
        assert_eq!(
            p,
            prg(&d, &format!("{pre}{explicit}{tail}")),
            "{abi}/{actual}"
        );
        let (path, depth, regs, n) = observe(&p, x, y);
        assert_eq!((path.len(), path[1], depth), (2, 0x8202, 2)); // after decoy, not first proc
        assert_eq!((regs[1], regs[2], n), expected, "{abi}/{actual}");
        if preserve_a {
            assert_eq!(regs[0], 0x9a);
        }
    }
}

#[test]
fn restricted_assignment_protocol_and_diagnostics() {
    let d = Temp::new();
    let dest = d.0.join("out.prg");
    fs::write(&dest, b"previous").unwrap();
    for (code, body) in [
        (2, "using X,Y{n=xy@;}"),
        (2, "using X,Y{n=xy(1,2)@+1;}"),
        (2, "using X,Y{n=xy(1@+1,2);}"),
        (2, "using X,Y{n=xy(1,@);}"),
        (4, "using X,Y{n=xy(1,2,@3);}"),
        (4, "using X,Y{@n=xy(1);}"),
        (4, "using X,Y{@n=xy();}"),
        (4, "using X,Y{n=xy(1,@256);}"),
        (4, "using X,Y{n=xy(1,@wide);}"),
        (2, "using X,Y{n=xy(n@[0],2);}"),
        (2, "using X,Y{n@[0]=xy(1,2);}"),
        (4, "using X,Y{@X=xy(1,2);}"),
        (4, "using X,Y{@wide=xy(1,2);}"),
        (4, "using X,Y{n=xy(@xy(1,2),0);}"),
        (4, "using X,Y{n=n+@xy(1,2);}"),
        (2, "n=n@(1);"),
        (4, "@xy(1,2);"),
        (2, "call xy@(1,2);"),
        (3, "n=@forward();"),
        (3, "n=@p();"),
        (4, "using X,Y{@n=none(1);}"),
        (4, "using X,Y{@n=both();}"),
        (4, "using X,Y{@n=conflict(1);}"),
        (4, "using X{@n=xy(1,2);}"),
        (4, "using Y{@n=xy(1,2);}"),
        (4, "using X,Y{@n=xy(Y,X);}"),
        (4, "using X,Y{@n=xy(X,X);}"),
        (4, "using X,Y{@n=yx(X,Y);}"),
        (4, "using X,Y{@n=yx(Y,Y);}"),
        (4, "using X,Y{@n=xy(1,X);}"),
        (4, "using X,Y,A{A=1;@n=xy(Y,19);}"),
        (4, "using X,Y,A{A=1;n=xy(@A,2);}"),
        (4, "using X,Y,A{@n=xy(1,2);}"),
        (4, "using X,Y,A{@A=xy(1,2);}"),
    ] {
        let pre = "byte n;const wide=256;proc xy(in X,Y;out X){}proc yx(in Y,X;out Y){}proc none(in X){}proc both(out X,Y){}proc conflict(in X;out Y;clobber X){}proc p(clobber A,X,Y){";
        check_failure(
            &d,
            code,
            &format!("{pre}{body}}}proc forward(out X){{}}entry p;"),
        );
        assert_eq!(fs::read(&dest).unwrap(), b"previous");
    }
    for s in [
        // Even X=X as an input preparation needs permission to write X.
        "byte n;proc f(in X;out Y){}proc p(clobber Y){using X,Y{@n=f(X);}}",
        "byte n;proc f(in X;out X){}proc p(clobber X){using X{@n=f(Y);}}",
        "byte n;proc f(out X;clobber A){}proc p(clobber X){using X{@n=f();}}",
    ] {
        check_failure(&d, 4, s);
    }
    assert_eq!(fs::read(&dest).unwrap(), b"previous");
}

#[test]
fn restricted_assignment_capacity_and_mixed_call_stack() {
    let d = Temp::new();
    let mut s = String::from("byte n;proc p0(out X){X++;}");
    for i in 1..=126 {
        let stmt = if i % 2 == 0 {
            format!("call p{};", i - 1)
        } else {
            format!("n=p{}();", i - 1)
        };
        s += &format!("proc p{i}(out X){{using X{{{stmt}}}}}");
    }
    let p = prg(
        &d,
        &format!("{s}proc main(clobber X){{using X{{n=p126();n=p126();}}}}entry main;"),
    );
    let (path, live, r, n) = observe(&p, 29, 88);
    assert_eq!((path.len(), live, r, n), (255, 128, [0x9a, 31, 88], 31));
    check_failure(
        &d,
        9,
        &format!(
            "{s}proc level(out X){{using X{{n=p126();}}}}proc main(clobber X){{using X{{n=level();}}}}entry @main;"
        ),
    );
    assert_eq!(fs::read(d.0.join("out.prg")).unwrap(), p);
    // 5 + 9 + 10 bytes of names, exactly 5176 frames. Actual args use
    // local compiler metadata, not more shared name/control records.
    let head = format!(
        "byte n;proc f(in X;out X){{}}proc pp(clobber X){{{}",
        "using X{".repeat(5176)
    );
    let tail = format!("{}entry pp;", "}".repeat(5177));
    prg(&d, &format!("{head}n=f(n);{tail}"));
    check_failure(&d, 5, &format!("{head}@using Y{{}}n=f(n);{tail}"));
    // 1 callee RTS, 2686*12 shift bytes, 7 INX + 9 B assignment,
    // and one final RTS: 32,250 bytes. One more INX displaces that RTS.
    let head = format!(
        "byte n;proc f(in X;out X){{}}proc p(clobber A,X){{{}{}using X{{n=f(n);}}",
        "n=0<<7;".repeat(2686),
        "X++;".repeat(7)
    );
    let p = prg(&d, &format!("{head}}}entry p;"));
    assert_eq!(
        &p[0x7ff0..0x7ffa],
        &[0xae, 0, 3, 0x20, 0, 0x82, 0x8e, 0, 3, 0x60]
    );
    check_failure(&d, 8, &format!("{head}X++;@}}entry p;"));
    assert_eq!(fs::read(d.0.join("out.prg")).unwrap(), p);
}
