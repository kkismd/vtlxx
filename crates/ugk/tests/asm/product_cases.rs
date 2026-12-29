use super::{HEADER, Temp, guest, link_cfg};
use mos6502::{
    cpu::CPU,
    instruction::Nmos6502,
    memory::{Bus, Memory},
};
use std::{
    fs,
    process::{Command, Output},
};
use ugk::Terminal;

fn compile(d: &Temp, source: &[u8]) -> Output {
    fs::write(d.0.join("root.ugk"), source).unwrap();
    Command::new(env!("CARGO_BIN_EXE_ugk6502"))
        .current_dir(&d.0)
        .args(["compile", "root.ugk", "--format", "prg", "-o", "out.prg"])
        .output()
        .unwrap()
}

#[test]
fn real_compiler_cli_generated_entry_executes() {
    let d = Temp::new();
    // Different lengths, including an entry other than the first or last procedure.
    fs::write(d.0.join("dep.ugk"), "proc before() { return; return; }").unwrap();
    for (src, pc, user_bytes) in [
        ("proc main() { return; } entry main;", 0x8200u16, 2usize),
        ("proc a() {} entry a;", 0x8200, 1),
        (
            "#@import \"dep.ugk\"\r\nproc second() {} entry second; proc last() { return; }",
            0x8203,
            6,
        ),
    ] {
        let out = compile(&d, src.as_bytes());
        assert!(
            out.status.success(),
            "{}",
            String::from_utf8_lossy(&out.stderr)
        );
        let p = fs::read(d.0.join("out.prg")).unwrap();
        assert_eq!(p.len(), 32768);
        assert_eq!(&p[0x200..0x200 + user_bytes], vec![0x60; user_bytes]);
        assert!(p[0x200 + user_bytes..0x7ffa].iter().all(|b| *b == 0));
        assert_eq!(&p[0x7ffc..0x7ffe], &[0, 0x80]);
        assert_eq!(p[0x100], 0x20);
        assert_eq!(&p[0x101..0x103], &pc.to_le_bytes());
        let nmi = u16::from_le_bytes([p[0x7ffa], p[0x7ffb]]);
        let irq = u16::from_le_bytes([p[0x7ffe], p[0x7fff]]);
        assert!((0x8100..0x8200).contains(&nmi) && (0x8100..0x8200).contains(&irq));
        assert_eq!(p[usize::from(nmi) - 0x8000], 0x40);
        let i = usize::from(irq) - 0x8000;
        assert_eq!(&p[i..i + 3], &[0x4c, irq as u8, (irq >> 8) as u8]);
        // Separate target CPU, actual generated startup JSR -> selected user RTS.
        let mut mem = Memory::new();
        mem.set_bytes(0x8000, &p);
        let mut cpu = CPU::new(mem, Nmos6502);
        let r = &mut cpu.registers;
        r.program_counter = 0x8100;
        r.stack_pointer.0 = 0xff;
        r.accumulator = 0xa5;
        r.index_x = 0x35;
        r.index_y = 0x87;
        assert!(cpu.single_step());
        assert_eq!(
            (cpu.registers.program_counter, cpu.registers.stack_pointer.0),
            (pc, 0xfd)
        );
        assert!(cpu.single_step());
        let r = cpu.registers;
        assert_eq!(
            (
                r.program_counter,
                r.stack_pointer.0,
                r.accumulator,
                r.index_x,
                r.index_y
            ),
            (0x8103, 0xff, 0xa5, 0x35, 0x87)
        );
    }
}

#[test]
fn real_compiler_diagnostics_do_not_publish() {
    let d = Temp::new();
    let path = d.0.join("out.prg");
    // '@' separates valid prefix from the byte which must be diagnosed.
    for (code, marked) in [
        (3, "@"),
        (3, "proc p() {}@"),
        (3, "entry @later; proc later() {}"),
        (3, "proc @return() {} entry foo;"),
        (3, "proc foo() {} proc @foo() {}"),
        (3, "proc p() {} entry p; @entry p;"),
        (3, "proc p() {} entry @if;"),
        (2, "proc @"),
        (2, "proc p(@in A) {}"),
        (2, "proc p() {@clobber"),
        (2, "proc p() { return @1; }"),
        (2, "proc p() { return @}"),
        (2, "proc p() {return; @call x();}"),
        (2, "proc p() {@"),
        (2, "proc p() { @entry p; }"),
        (2, "proc p() { @; }"),
        (2, "@const n = 1;"),
        (2, "proc p() {} entry p; @;"),
        (2, "proc p() {} entry p; @%"),
    ] {
        let (left, right) = marked.split_once('@').unwrap();
        let src = format!("{left}{right}");
        for old in [false, true] {
            if old {
                fs::write(&path, b"previous").unwrap();
            } else if path.exists() {
                fs::remove_file(&path).unwrap();
            }
            let out = compile(&d, src.as_bytes());
            assert!(!out.status.success(), "{src}");
            let e = String::from_utf8(out.stderr).unwrap();
            assert!(
                e.contains(&format!("compiler error {code:02X}"))
                    && e.contains(&format!("flat byte {})", left.len())),
                "{src:?}: {e}"
            );
            if old {
                assert_eq!(fs::read(&path).unwrap(), b"previous");
            } else {
                assert!(!path.exists());
            }
        }
    }
}

#[test]
fn actual_emit_boundary_and_link_pages() {
    // Source cannot encode 32250 returns within 65535 input bytes. Invoke the
    // same primitive at the last byte, without replacing its range check.
    for extra in [false, true] {
        let head = ".segment \"ZEROPAGE\": zeropage\ncursor: .res 2\n.segment \"CODE\"\n";
        let tail = if extra {
            "lda #$77\njsr emit_byte\n"
        } else {
            ""
        };
        let g = guest(&format!(
            "jmp test\n{}\ntest: ldx #$ff\ntxs\nlda #$f9\nsta cursor\nlda #$ff\nsta cursor+1\nlda #$aa\nsta $fffa\nlda #$60\njsr emit_byte\n{tail}lda #10\nsta $3f03\ndiagnose: ldx #0\nstx $3f04\nstx $3f05\nsta $3f03\n.include \"emit.s\"",
            head
        ));
        let r = g.run(&[], None).unwrap();
        assert_eq!(
            r.terminal,
            if extra {
                Terminal::Diagnostic { code: 8, offset: 0 }
            } else {
                Terminal::Internal
            }
        );
        assert_eq!(&r.prg_snapshot()[0x7ff9..], &[0x60, 0xaa, 0, 0, 0, 0, 0]);
    }
    for (a, b, ok) in [(256, 256, true), (257, 1, false), (1, 257, false)] {
        let s = format!(
            "{HEADER}nop\n.segment \"ZEROPAGE\": zeropage\n.res 1\n.segment \"RESET\"\n.res {a}, $12\n.segment \"RUNTIME\"\n.res {b}, $34\n"
        );
        let r = link_cfg(&s, "product.cfg");
        if ok {
            assert_eq!(r.unwrap().0.len(), 513);
        } else {
            assert!(r.unwrap_err().contains("ld65"));
        }
    }
}
