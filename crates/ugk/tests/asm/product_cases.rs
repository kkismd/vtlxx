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
        (4, "proc p(in @A) {}"),
        (2, "proc p() {@clobber"),
        (2, "proc p() { return @1; }"),
        (2, "proc p() { return @}"),
        (2, "proc x(){} proc p() {return; call x@();}"),
        (2, "proc p() {@"),
        (2, "proc p() { @entry p; }"),
        (2, "proc p() { @; }"),
        (2, "word n@=1;"),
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

/// Run only the generated user procedure, in a separate target memory. JSR/RTS
/// gets an ordinary stack page. RAM/ZP/OAM and the three registers differ.
fn target(d: &Temp, source: &str) -> ([u8; 3], Vec<u8>) {
    let out = compile(d, source.as_bytes());
    assert!(
        out.status.success(),
        "{source}: {}",
        String::from_utf8_lossy(&out.stderr)
    );
    let p = fs::read(d.0.join("out.prg")).unwrap();
    execute(&p, [0x18, 0x43, 0x95], [0x71, 0xb2, 0x39], 0).0
}

type Observation = ([u8; 3], Vec<u8>);
fn execute(p: &[u8], regs: [u8; 3], ram: [u8; 3], flags: u8) -> (Observation, u64) {
    let mut mem = Memory::new();
    mem.set_bytes(0x8000, p);
    for a in 0..=0x7ff {
        mem.set_byte(a, 0xc7);
    }
    mem.set_bytes(0x300, &ram);
    let mut cpu = CPU::new(mem, Nmos6502);
    cpu.registers.program_counter = 0x8100;
    cpu.registers.stack_pointer.0 = 0xff;
    cpu.registers.accumulator = regs[0];
    cpu.registers.index_x = regs[1];
    cpu.registers.index_y = regs[2];
    cpu.registers.status = mos6502::registers::Status::from_bits_truncate(flags);
    for _ in 0..4096 {
        assert!(cpu.single_step());
        if cpu.registers.program_counter == 0x8103 {
            break;
        }
    }
    let r = cpu.registers;
    assert_eq!((r.program_counter, r.stack_pointer.0), (0x8103, 0xff));
    // Deliberately exclude the two bytes written by the target's startup JSR.
    for a in (0..0x1fe).chain(0x200..0x300).chain(0x303..0x7ff) {
        assert_eq!(cpu.memory.get_byte(a), 0xc7, "unexpected write at {a:04x}");
    }
    (
        (
            [r.accumulator, r.index_x, r.index_y],
            [0x300, 0x301, 0x302, 0x7ff]
                .into_iter()
                .map(|a| cpu.memory.get_byte(a))
                .collect(),
        ),
        cpu.cycles,
    )
}

#[test]
fn scalar_transfers_on_target_cpu() {
    let d = Temp::new();
    let decl = "const wide=65535; const k=$de; const copy=k; byte a; byte b; byte c;";
    // Compare destination and non-clobbered registers with original physical
    // values. A=None for implicit A work, not a promise about its final value.
    type Row<'a> = (&'a str, [Option<u8>; 3], u8);
    let a = Some(0x18);
    let x = Some(0x43);
    let y = Some(0x95);
    let rows: &[Row] = &[
        ("X=copy;", [a, Some(0xde), y], 0xb2),
        ("Y=a;", [a, x, Some(0x71)], 0xb2),
        ("X=a; Y=255;", [a, Some(0x71), Some(255)], 0xb2),
        (
            "using A { A=copy; X=A; A=Y; b=A; }",
            [Some(0x95), Some(0xde), y],
            0x95,
        ),
        (
            "using A { A=a; Y=A; A=X; A=A; }",
            [Some(0x43), x, Some(0x71)],
            0xb2,
        ),
        ("X=Y;", [None, Some(0x95), y], 0xb2),
        ("Y=X;", [None, x, Some(0x43)], 0xb2),
        ("X=X; Y=Y; b=X;", [a, x, y], 0x43),
        ("b=Y;", [a, x, y], 0x95),
        ("b=copy;", [None, x, y], 0xde),
        ("b=a;", [None, x, y], 0x71),
        ("b=b;", [None, x, y], 0xb2),
        (
            "using X { using A { A=1; using A,Y { b=A; } } Y=X; }",
            [None, x, Some(0x43)],
            1,
        ),
    ];
    for (body, expected, second) in rows {
        let (actual, ram) = target(
            &d,
            &format!("{decl} proc p(clobber Y,A,X) {{ {body} }} entry p;"),
        );
        for (value, want) in actual.into_iter().zip(expected) {
            if let Some(v) = want {
                assert_eq!(value, *v, "{body}");
            }
        }
        assert_eq!(ram, [0x71, *second, 0x39, 0xc7], "{body}");
    }
    let (r, ram) = target(
        &d,
        "const K = 7; byte result; proc main(clobber A,X) { using A { A = K; result = A; } X = result; return; } entry main;",
    );
    assert_eq!((r[1], r[2], ram[0]), (7, 0x95, 7));
    let (r, ram) = target(&d, "byte b; proc p() { b=X; } entry p;");
    assert_eq!((r, ram[0]), ([0x18, 0x43, 0x95], 0x43)); // read-only X needs no clobber
}

fn check_failure(d: &Temp, code: u8, marked: &str) {
    let (before, after) = marked.split_once('@').unwrap();
    let src = format!("{before}{after}");
    let out = compile(d, src.as_bytes());
    assert!(!out.status.success(), "{src}");
    let msg = String::from_utf8(out.stderr).unwrap();
    assert!(
        msg.contains(&format!("compiler error {code:02X}"))
            && msg.contains(&format!("flat byte {})", before.len())),
        "{marked}: {msg}"
    );
    let line = before.bytes().filter(|c| *c == b'\n').count() + 1;
    let col = before.rsplit('\n').next().unwrap().len() + 1;
    assert!(msg.contains(&format!("root.ugk:{line}:{col}")), "{msg}");
}

#[test]
fn scalar_bindings_and_protection() {
    let d = Temp::new();
    fs::write(d.0.join("out.prg"), b"previous").unwrap();
    for (code, marked) in [
        (3, "const @A=7;"),
        (3, "byte b; const @b=1;"),
        (3, "proc p(){} byte @p;"),
        (3, "const k=@k;"),
        (3, "const k=@next; const next=7;"),
        (4, "byte b; const k=@b;"),
        (3, "const k=4; entry @k;"),
        (4, "const K=1; proc p(){ @K=2; }"),
        (3, "proc p(){ X=@missing; }"),
        (4, "proc p(clobber X){ X=@256; }"),
        (4, "const n=$ffff; proc p(clobber X){ X=@n; }"),
        (4, "proc p(clobber A,X){ X=@A; }"),
        (4, "proc p(clobber A){ @A=3; }"),
        (4, "proc p(){ @X=X; }"),
        (4, "proc p(clobber X){ @X=Y; }"),
        (4, "byte b; proc p(){ @b=1; }"),
        (4, "proc p(clobber A){ using A { A=@A; } }"),
        (4, "proc p(clobber A){ using A { @} }"),
        (4, "proc p(clobber A){ using A { @return; } }"),
        (4, "proc p(clobber A,X){ using A { @X=1; } }"),
        (4, "proc p(clobber A){ using A { @using A { A=1; } } }"),
        (4, "proc p(clobber A,X){ using A { A=Y; @X=Y; } }"),
        (4, "byte b; proc p(clobber A){ using A { A=1; @b=b; } }"),
        (
            4,
            "byte b; proc p(clobber A){ using A { A=1; } using A { @b=A; } }",
        ),
        (4, "proc p(clobber A){ using X { using A { A=1; } @A=1; } }"),
        (4, "proc p(clobber X,@X){}"),
        (2, "proc p(clobber X,@){}"),
        (2, "proc p(clobber X@;){}"),
        (4, "proc p(){ using Y,@Y {} }"),
        (2, "proc p(){ using X,@{ } }"),
        (2, "const k=1@+2;"),
        (2, "byte b[1]@=1;"),
        (4, "byte b; proc p(clobber X){return;\r\n @X=b+1;}"),
        (2, "byte b; proc p(){ return; @byte x; }"),
    ] {
        check_failure(&d, code, marked);
        assert_eq!(fs::read(d.0.join("out.prg")).unwrap(), b"previous");
    }
    fs::remove_file(d.0.join("out.prg")).unwrap();
    check_failure(&d, 2, "byte b; proc p(clobber X){X=b;} entry p; @;");
    assert!(!d.0.join("out.prg").exists());
}

#[test]
fn ram_allocation_and_work_diagnostics() {
    let d = Temp::new();
    // 1,280 distinct names * (4+5) bytes + the entry procedure fit in work.
    let decl = (0..1280)
        .map(|n| format!("byte b{n:04};"))
        .collect::<String>();
    let (r, ram) = target(
        &d,
        &format!("{decl}proc p(clobber A,X){{b1279=X;X=b0000;}}entry p;"),
    );
    assert_eq!((r[1], ram[0], ram[3]), (0x71, 0x71, 0x43));
    check_failure(&d, 7, &format!("{decl}byte @extra;"));
    // Long spellings run out of name/work bytes before target normal RAM.
    let long = (0..232)
        .map(|n| format!("byte b{n:0>62};"))
        .collect::<String>();
    check_failure(&d, 5, &format!("{long}byte @b{:0>62};", 232));
    let full = "word w[256];word v[256];byte a[256];";
    check_failure(&d, 7, &format!("{full}byte @extra;"));
    let source = format!("{full}zp word q[127];oam sprites;proc p(){{}}entry p;");
    let ok = compile(&d, source.as_bytes());
    assert!(
        ok.status.success(),
        "{}",
        String::from_utf8_lossy(&ok.stderr)
    );
    let complete = fs::read(d.0.join("out.prg")).unwrap();
    for (code, marked) in [
        (6, "zp word @bad[128];"),
        (6, "zp byte a[253];zp word @b;"),
        (6, "zp word a[127];zp byte @b;"),
        (3, "oam a;oam @b;"),
        (3, "oam a;word @a;"),
        (3, "byte a;oam @a;"),
        (4, "byte b[@0];"),
        (4, "byte b[@257];"),
        (3, "byte b[@k];const k=1;"),
        (4, "const k=3;proc p(){byte k;byte b[@k];}"),
        (3, "byte a;proc p(){word a;zp byte @a;}"),
        (3, "proc p(){byte @if;}"),
        (2, "proc p(){@oam a;}"),
        (2, "proc p(){using X{@byte a;}}"),
        (2, "proc p(){@const n=3;}"),
        (2, "word a@,b;"),
        (2, "byte a[2@+2];"),
        (4, "byte a[1];proc p(clobber X){X=@a;}"),
        (4, "word a;proc p(){@a=X;}"),
        (4, "oam a;proc p(){@a=X;}"),
        (3, "proc f(){}proc p(){byte f;call @f;}"),
        (3, "proc f(){byte n;}proc p(){@n=X;}"),
    ] {
        check_failure(&d, code, marked);
        assert_eq!(fs::read(d.0.join("out.prg")).unwrap(), complete);
    }
}

#[path = "control_cases.rs"]
mod structured;

#[path = "call_cases.rs"]
mod calls;

#[test]
fn static_layout_and_local_resolution() {
    let d = Temp::new();
    let decls = "const n=256; oam sprites; zp byte first; byte aa[255];word odd;word words[n];byte bytes[n];word pad[127];byte endbyte;zp byte zpad[252];zp byte last;";
    let stmt = "proc p(){first=X;last=Y;endbyte=X;}entry p;";
    let o = compile(&d, format!("{decls}{stmt}").as_bytes());
    assert!(o.status.success(), "{}", String::from_utf8_lossy(&o.stderr));
    let p = fs::read(d.0.join("out.prg")).unwrap();
    assert_eq!(&p[0x200..0x208], &[0x86, 2, 0x84, 255, 0x8e, 255, 7, 0x60]);
    for s in [
        "proc f(){}entry f;",
        "zp byte z;word w[256];oam o;proc f(){word q;byte a[256];}entry f;",
    ] {
        assert!(compile(&d, s.as_bytes()).status.success());
        let output = fs::read(d.0.join("out.prg")).unwrap();
        assert_eq!(output[0x200], 0x60);
        assert!(output[0x201..0x7ffa].iter().all(|v| *v == 0));
    }
    let s = "const n=3;proc f(out X){word n[n];zp byte a; a++;X=a;}proc g(clobber X){zp byte a;using X{a=f();}}entry g;";
    let o = compile(&d, s.as_bytes());
    assert!(o.status.success(), "{}", String::from_utf8_lossy(&o.stderr));
    let p = fs::read(d.0.join("out.prg")).unwrap();
    assert_eq!(
        &p[0x200..0x20b],
        &[0xe6, 2, 0xa6, 2, 0x60, 0x20, 0, 0x82, 0x86, 3, 0x60]
    );
}

#[test]
fn zp_opcodes_on_actual_scalar_statements() {
    let d = Temp::new();
    for (stmt, expected) in [
        ("v=v+r;", vec![0xa5, 2, 0x18, 0x65, 3, 0x85, 2]),
        ("v=v-r;", vec![0xa5, 2, 0x38, 0xe5, 3, 0x85, 2]),
        ("v=v&r;", vec![0xa5, 2, 0x25, 3, 0x85, 2]),
        ("v=v|r;", vec![0xa5, 2, 0x05, 3, 0x85, 2]),
        ("v=v^r;", vec![0xa5, 2, 0x45, 3, 0x85, 2]),
        (
            "v=v<<2;v=v>>1;",
            vec![0xa5, 2, 0x0a, 0x0a, 0x85, 2, 0xa5, 2, 0x4a, 0x85, 2],
        ),
        ("v++;r--;", vec![0xe6, 2, 0xc6, 3]),
        ("X=v;r=Y;Y=r;v=X;", vec![0xa6, 2, 0x84, 3, 0xa4, 3, 0x86, 2]),
    ] {
        let src = format!("zp byte v;zp byte r;proc p(clobber A,X,Y){{{stmt}}}entry p;");
        let o = compile(&d, src.as_bytes());
        assert!(o.status.success(), "{}", String::from_utf8_lossy(&o.stderr));
        let rom = fs::read(d.0.join("out.prg")).unwrap();
        assert_eq!(rom[0x200..0x200 + expected.len()], expected);
    }
    for op in ["==", "!=", "<", ">", ">=", "<="] {
        for (left, expected) in [
            ("v", vec![0xa5, 2, 0xc5, 3]),
            ("X", vec![0xe4, 3]),
            ("Y", vec![0xc4, 3]),
        ] {
            let src =
                format!("zp byte v;zp byte r;proc p(clobber A){{if {left}{op}r{{}}}}entry p;");
            let o = compile(&d, src.as_bytes());
            assert!(o.status.success(), "{}", String::from_utf8_lossy(&o.stderr));
            let rom = fs::read(d.0.join("out.prg")).unwrap();
            assert_eq!(rom[0x200..0x200 + expected.len()], expected);
        }
    }
}

#[path = "element_cases.rs"]
mod elements;

#[path = "rom_cases.rs"]
mod rom;

#[path = "word_cases.rs"]
mod words;

#[path = "mmio_cases.rs"]
mod mmio;

#[test]
fn ug03_sample_executes_and_late_error_preserves_the_completed_prg() {
    let d = Temp::new();
    let sample = include_str!("../../examples/ug03.ugk");
    let good = compile(&d, sample.as_bytes());
    assert!(
        good.status.success(),
        "{}",
        String::from_utf8_lossy(&good.stderr)
    );
    let path = d.0.join("out.prg");
    let prg = fs::read(&path).unwrap();
    assert_eq!(prg.len(), 32768);
    assert_eq!(&prg[0x200..0x209], &[148, 100, 148, 0, 1, 2, 84, 84, 84]);

    // Always exercise the sample in CI, without a Python dependency. The
    // separate py65 probe supplies asymmetric ports and observes every access.
    let mut mem = Memory::new();
    mem.set_bytes(0x8000, &prg);
    mem.set_bytes(0x300, &[0xaa; 28]);
    let mut cpu = CPU::new(mem, Nmos6502);
    cpu.registers.program_counter = 0x8100;
    cpu.registers.stack_pointer.0 = 0xff;
    for _ in 0..2000 {
        assert!(cpu.single_step());
        if cpu.registers.program_counter == 0x8103 {
            break;
        }
    }
    assert_eq!(
        (cpu.registers.program_counter, cpu.registers.stack_pointer.0),
        (0x8103, 0xff)
    );
    for (i, distance) in [192_u16, 240, 544].into_iter().enumerate() {
        let index = i as u16;
        assert_eq!(
            [
                cpu.memory.get_byte(0x309 + index),
                cpu.memory.get_byte(0x30c + index)
            ],
            distance.to_le_bytes()
        );
    }
    assert_eq!(cpu.memory.get_byte(0x312), 2);

    // A direct word-to-MMIO transfer after both loops must not publish a prefix.
    let invalid = sample.replace("data = chosen;", "data = best;");
    let at = invalid.find("data = best;").unwrap() + "data = ".len();
    let bad = compile(&d, invalid.as_bytes());
    let diagnostic = String::from_utf8(bad.stderr).unwrap();
    assert!(!bad.status.success());
    assert!(
        diagnostic.contains("compiler error 04")
            && diagnostic.contains(&format!("flat byte {at})")),
        "{diagnostic}"
    );
    assert_eq!(fs::read(path).unwrap(), prg);
}
