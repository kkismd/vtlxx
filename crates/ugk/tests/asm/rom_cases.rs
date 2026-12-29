use super::{Temp, check_failure, compile, execute, fs};

fn image(d: &Temp, src: &str) -> Vec<u8> {
    let out = compile(d, src.as_bytes());
    assert!(
        out.status.success(),
        "{}",
        String::from_utf8_lossy(&out.stderr)
    );
    let p = fs::read(d.0.join("out.prg")).unwrap();
    assert_eq!(p.len(), 32768);
    p
}

#[test]
fn declaration_order_and_ascii_are_identical_to_numeric_data() {
    let d = Temp::new();
    let payload = b" #;{}\\~";
    let pre = "const last=6;const max=$ff;rom opcodes={$00,max};proc sub(clobber X){X=opcodes[1];}";
    let tail =
        "byte result;proc p(clobber X,Y){call sub;Y=text[last];result=Y;}entry p;rom after={0};";
    let ascii = r#"rom text=" #;{}\~";"#;
    let nums = "rom text={32,35,59,123,125,92,126};";
    let p = image(&d, &format!("{pre}{nums}{tail}"));
    assert_eq!(p, image(&d, &format!("{pre}{ascii}{tail}")));
    fs::write(d.0.join("dep.ugk"), format!("{pre}{ascii}")).unwrap();
    assert_eq!(p, image(&d, &format!("#@import \"dep.ugk\"\n{tail}")));
    assert_eq!(&p[0x200..0x206], &[0, 255, 0xae, 1, 0x82, 0x60]);
    assert_eq!(&p[0x206..0x20d], payload);
    assert_eq!(&p[0x100..0x103], &[0x20, 0x0d, 0x82]);
    assert_eq!(
        &p[0x20d..0x218],
        &[0x20, 2, 0x82, 0xac, 0x0c, 0x82, 0x8c, 0, 3, 0x60, 0]
    );
    assert!(p[0x218..0x7ffa].iter().all(|&b| b == 0));
    let blank = image(&d, "proc p(){}entry p;");
    assert_eq!(&p[0x7ffa..], &blank[0x7ffa..]);
}

#[test]
fn fixed_and_indexed_rom_sources_execute() {
    let d = Temp::new();
    let decl = "const k=1;rom t={252,9};byte m;byte n;byte q;";
    for (op, value) in [
        ("+", 5),
        ("-", 243),
        ("&", 8),
        ("|", 253),
        ("^", 245),
        ("<<", 248),
        (">>", 126),
    ] {
        let right = if op.len() == 2 { "k" } else { "t[Y]" };
        let p = image(
            &d,
            &format!("{decl}proc p(clobber A){{m=t[X]{op}{right};}}entry p;"),
        );
        for flags in [0, 1] {
            let (regs, ram) = execute(&p, [73, 0, 1], [3, 4, 5], flags).0;
            assert_eq!((regs[1], regs[2], ram), (0, 1, vec![value, 4, 5, 0xc7]));
        }
    }
    for (op, cond) in [
        ("==", false),
        ("!=", true),
        ("<", false),
        (">", true),
        ("<=", false),
        (">=", true),
    ] {
        let p = image(
            &d,
            &format!(
                "{decl}proc p(clobber A){{using A{{A=t[X];if A{op}t[Y]{{m++;}}}}if t[0]{op}t[k]{{n++;}}}}entry p;"
            ),
        );
        let (_, ram) = execute(&p, [0, 0, 1], [3, 4, 5], 0).0;
        assert_eq!(ram, vec![3 + u8::from(cond), 4 + u8::from(cond), 5, 0xc7]);
    }
    for (body, regs) in [
        ("X=t[Y];", [73, 9, 1]),
        ("Y=t[X];", [73, 0, 252]),
        ("X=t[X];", [252, 252, 1]),
        ("Y=t[Y];", [9, 0, 9]),
        ("using A{A=t[Y];}", [9, 0, 1]),
    ] {
        let p = image(
            &d,
            &format!("{decl}proc p(clobber A,X,Y){{{body}}}entry p;"),
        );
        assert_eq!(execute(&p, [73, 0, 1], [3, 4, 5], 0).0.0, regs);
    }
}

#[test]
fn invalid_rom_inputs_and_all_write_forms_leave_completed_output() {
    let d = Temp::new();
    fs::write(d.0.join("out.prg"), b"old").unwrap();
    for (code, src) in [
        (4, "rom t={@};"),
        (4, "rom t=\"@\";"),
        (2, "rom t={1,@};"),
        (4, "rom t={@256};"),
        (4, "byte b;rom t={@b};"),
        (3, "rom t={@t};"),
        (3, "rom t={@f};const f=1;"),
        (3, "const k=1;rom @k={1};"),
        (3, "rom @if={1};"),
        (2, "proc p(){@rom t={1};}"),
        (2, "rom t={1@+2};"),
        (2, "rom t=\"a\"@\"b\";"),
        (2, "rom t=\"a\"@,0;"),
        (2, "rom t={1,@\"a\"};"),
        (2, "rom t=\"a@\t\";"),
        (2, "rom t=\"a@\r\n\";"),
        (2, "rom t=\"a@\n\";"),
        (2, "rom t=\"a@\u{7f}\";"),
        (2, "rom t=\"a@あ\";"),
        (2, "rom t=\"a@\0\";"),
        (2, "rom t=\"a@"),
        (2, r#"rom t="\"@x";"#),
        (2, "rom t@[1]={0};"),
        (2, "rom t={1}@"),
        (4, "rom t={0};const bad=@t;"),
        (3, "rom t={0};entry @t;"),
    ] {
        check_failure(&d, code, src);
        assert_eq!(fs::read(d.0.join("out.prg")).unwrap(), b"old");
    }
    for (code, body) in [
        (4, "@r[0]=1;"),
        (4, "@r[X]=X;"),
        (4, "@r[0]=m+1;"),
        (4, "@r[Y]=m>>1;"),
        (4, "@r[0]++;"),
        (4, "@r[Y]--;"),
        (4, "@r[0]=f(X);"),
        (4, "using X{m=f(@r[0]);}"),
        (4, "X=@r;"),
        (4, "X=r[@1];"),
        (4, "X=r[@256];"),
        (4, "X=r[@A];"),
        (4, "if X==@r[Y]{}"),
        (4, "if Y<@r[X]{}"),
        (4, "using A{A=1;@X=r[X];}"),
        (4, "using A{A=@A+r[0];}"),
    ] {
        check_failure(
            &d,
            code,
            &format!(
                "rom r={{0}};byte m;proc f(in X;out X){{}}proc p(clobber A,X,Y){{{body}}}entry p;"
            ),
        );
        assert_eq!(fs::read(d.0.join("out.prg")).unwrap(), b"old");
    }
    for too_long in [
        format!("rom r=\"{}@x\";", "z".repeat(256)),
        format!("rom r={{{}@1}};", "0,".repeat(256)),
    ] {
        check_failure(&d, 4, &too_long);
        assert_eq!(fs::read(d.0.join("out.prg")).unwrap(), b"old");
    }
}

#[test]
fn last_rom_byte_and_last_proc_rts_obey_same_prg_limit() {
    let d = Temp::new();
    let mut fill = String::new();
    for n in 0..125 {
        fill.push_str(&format!("rom blob{n}=\"{}\";", "x".repeat(256)));
    }
    let x = "y".repeat(249); // 32000+249 bytes plus one RTS
    let p = image(&d, &format!("{fill}rom end=\"{x}\";proc p(){{}}entry p;"));
    assert!(p[0x200..0x200 + 32000].iter().all(|&b| b == b'x'));
    assert!(p[0x200 + 32000..0x7ff9].iter().all(|&b| b == b'y'));
    assert_eq!(p[0x7ff9], 0x60);
    assert_eq!(&p[0x100..0x103], &[0x20, 0xf9, 0xff]);
    check_failure(
        &d,
        8,
        &format!("{fill}rom end=\"{x}y\";proc p(){{@}}entry p;"),
    );
    assert_eq!(fs::read(d.0.join("out.prg")).unwrap(), p);
    check_failure(
        &d,
        8,
        &format!("proc p(){{}}entry p;{fill}rom end=\"{x}@y\";"),
    );
    assert_eq!(fs::read(d.0.join("out.prg")).unwrap(), p);
}
