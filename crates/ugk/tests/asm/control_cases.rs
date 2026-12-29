use super::{Temp, check_failure, compile, execute};
use std::fs;

fn prg(d: &Temp, source: &str) -> Vec<u8> {
    let r = compile(d, source.as_bytes());
    assert!(
        r.status.success(),
        "{source}: {}",
        String::from_utf8_lossy(&r.stderr)
    );
    let p = fs::read(d.0.join("out.prg")).unwrap();
    assert_eq!(p.len(), 32768);
    p
}

const EXAMPLE: &str = include_str!("../../examples/ug02.ugk");

#[test]
fn ug02_cli_target_loop_and_branches() {
    let d = Temp::new();
    let p = prg(&d, EXAMPLE);
    let body = &p[0x200..0x238];
    for (offset, dest) in [(17, 0x8221u16), (30, 0x820c), (40, 0x8231), (46, 0x8236)] {
        assert_eq!(body[offset], 0x4c);
        assert_eq!(&body[offset + 1..offset + 3], dest.to_le_bytes());
    }
    for flags in [0, 0xc3] {
        let ((regs, m), cycles) = execute(&p, [flags, 23, 0x94], [0x77, 0x81, 32], flags);
        assert_eq!((regs[1], regs[2], m), (3, 0x94, vec![3, 16, 32, 0xc7]));
        println!("sample: 56 user bytes, {cycles} cycles including startup JSR and procedure RTS");
    }
    let multi = prg(
        &d,
        "byte n; byte m; proc p(clobber X,Y){while X<n {X++;m++;} do{Y--;}while Y>n; if X<=n {using Y {if X>=n {return;}}} m--; } entry p;",
    );
    for (x, y, n, times, y_end) in [(2, 1, 2, 0, 0), (2, 4, 3, 1, 3), (0, 7, 3, 3, 3)] {
        let ((regs, m), _) = execute(&multi, [0xaa, x, y], [n, 0, 0x33], 0xc3);
        assert_eq!((regs, m), ([0xaa, n, y_end], vec![n, times, 0x33, 0xc7]));
    }
    // Nested loops own distinct backedges and false targets. Bounded
    // early return skips both enclosing continuations on the second path.
    let nested = prg(
        &d,
        "byte n; byte m; proc p(clobber X,Y){ while X<n { Y=0; do {Y++; if Y==m {return;} }while Y<3; X++; } } entry p;",
    );
    for (m, x, y) in [(4, 2, 3), (2, 0, 2)] {
        let ((r, ram), _) = execute(&nested, [0x55, 0, 8], [2, m, 9], 0);
        assert_eq!((r, ram), ([0x55, x, y], vec![2, m, 9, 0xc7]));
    }
    let p = prg(
        &d,
        "byte count; proc p(clobber X){ do {X++; count++;} while X!=0; }entry p;",
    );
    let ((r, m), cycles) = execute(&p, [7, 0, 9], [19, 0x12, 0x34], 0);
    assert_eq!((r, m), ([7, 0, 9], vec![19, 0x12, 0x34, 0xc7]));
    assert!(cycles > 256 * 6);
    // Preceding owner remains unmodified. False operand straddles $82ff/$8300,
    // true body >127 bytes. Not consuming the lookahead as 'else' loses n--.
    let src = format!(
        "byte n;proc first(){{{}}}proc p(clobber X){{if X==0{{{}}}n--;}}entry p;",
        "return;".repeat(249),
        "n++;".repeat(60)
    );
    let p = prg(&d, &src);
    assert!(p[512..762].iter().all(|v| *v == 0x60));
    assert_eq!(&p[0x2fe..0x301], &[0x4c, 0xb5, 0x83]);
    for (x, expected) in [(0, 60), (9, 0)] {
        let ((r, m), _) = execute(&p, [0x95, x, 0xca], [1, 8, 9], 0);
        assert_eq!((r, m), ([0x95, x, 0xca], vec![expected, 8, 9, 0xc7]));
    }
}

#[test]
fn byte_alu_shift_and_explicit_steps() {
    let d = Temp::new();
    for (body, expected) in [
        ("n=255+1;", 0),
        ("n=0-1;", 255),
        ("n=Y-n;", 0x82),
        ("n=n&$a6;", 0x20),
        ("n=$80|n;", 0xb1),
        ("n=X^n;", 0x72),
        ("n=$81<<1;", 2),
        ("n=$81>>1;", 0x40),
        ("n=$81<<K;", 0x80),
        ("using A { A=$81>>K; using A { A=A+3; n=A; } }", 4),
        ("using A { A=X-m; n=A; }", 0x22),
        ("n=n+n;", 0x62),
        ("n=0; n--; n++;", 0),
        ("X=255;X++;n=X;", 0),
        ("Y=0;Y--;n=Y;", 255),
    ] {
        let p = prg(
            &d,
            &format!("const K=7;byte n;byte m;proc p(clobber A,X,Y){{{body}}}entry p;"),
        );
        for flags in [0, 0xc3] {
            let ((r, m), _) = execute(&p, [0xb7, 0x43, 0xb3], [0x31, 0x21, 6], flags);
            assert_eq!(m, [expected, 0x21, 6, 0xc7], "{body}");
            if !body.starts_with("X=") {
                assert_eq!(r[1], 0x43);
            }
            if !body.starts_with("Y=") {
                assert_eq!(r[2], 0xb3);
            }
        }
    }
    let p = prg(
        &d,
        "byte n;proc p(clobber A,X,Y){n=n+1;n=n-1;n++;n--;X++;X--;Y++;Y--;}entry p;",
    );
    assert_eq!(
        &p[512..512 + 29],
        &[
            0xad, 0, 3, 0x18, 0x69, 1, 0x8d, 0, 3, 0xad, 0, 3, 0x38, 0xe9, 1, 0x8d, 0, 3, 0xee, 0,
            3, 0xce, 0, 3, 0xe8, 0xca, 0xc8, 0x88, 0x60
        ]
    );
    let p = prg(
        &d,
        "byte n;proc p(clobber X,Y){using X,Y{X++;Y--;n++;}}entry p;",
    );
    let ((r, m), _) = execute(&p, [123, 255, 0], [255, 4, 5], 0xc3);
    assert_eq!((r, m), ([123, 0, 255], vec![0, 4, 5, 0xc7]));
}

#[test]
fn unsigned_conditions_are_not_values() {
    let d = Temp::new();
    for op in ["==", "!=", "<", "<=", ">", ">="] {
        for lhs in ["X", "Y", "A", "l"] {
            let test = format!("if {lhs}{op}r {{ m++; }}else{{ m--; }}");
            let protected = if lhs == "A" {
                format!("using A {{ A=l; {test} }}")
            } else {
                test
            };
            let p = prg(
                &d,
                &format!("byte l;byte r;byte m;proc p(clobber A){{{protected}}}entry p;"),
            );
            for (a, b) in [
                (0, 255),
                (255, 0),
                (127, 128),
                (128, 127),
                (0, 0),
                (255, 255),
            ] {
                let yes = match op {
                    "==" => a == b,
                    "!=" => a != b,
                    "<" => a < b,
                    "<=" => a <= b,
                    ">" => a > b,
                    _ => a >= b,
                };
                let x = if lhs == "X" { a } else { 0x71 };
                let y = if lhs == "Y" { a } else { 0x8a };
                for flags in [0, 0xc3] {
                    let ((r, m), _) = execute(&p, [0x98, x, y], [a, b, 1], flags);
                    assert_eq!(
                        (r[1], r[2], m),
                        (x, y, vec![a, b, if yes { 2 } else { 0 }, 0xc7])
                    );
                    if lhs != "l" {
                        assert_eq!(r[0], if lhs == "A" { a } else { 0x98 });
                    }
                }
            }
        }
    }
    let p = prg(&d, "byte m;proc p(clobber A){ if 0<m {m--;} } entry p;");
    assert_eq!(execute(&p, [0, 1, 2], [3, 4, 5], 0xc3).0.1[0], 2);
}

#[test]
fn invalid_control_or_operands_do_not_publish() {
    let d = Temp::new();
    fs::write(d.0.join("out.prg"), b"old").unwrap();
    for (code, line) in [
        (4, "@X=X+1;"),
        (4, "m=m+@X;"),
        (4, "m=m<<@0;"),
        (4, "m=m>>@8;"),
        (4, "m=m<<@m;"),
        (4, "m=m+@256;"),
        (4, "@A++;"),
        (2, "@++X;"),
        (2, "m=m+1@+2;"),
        (2, "m=@(m);"),
        (2, "m=m@==1;"),
        (2, "m=@-1;"),
        (2, "m=m@<+>1;"),
        (2, "m=m<<@=1;"),
        (2, "m@+ +;"),
        (2, "m=X@++;"),
        (4, "if X==@Y{}"),
        (4, "if 7==@7{}"),
        (2, "if m@{}"),
        (2, "if @(X==1){}"),
        (2, "if X==0 @&Y==0{}"),
        (2, "if X==0{}else @if X==0{}"),
        (2, "@else{}"),
        (2, "do{}@;"),
        (2, "do{}while X!=0@}"),
        (3, "return;@break;"),
        (4, "using A {@if X==0{} }"),
        (4, "using A{A=@A+1;}"),
        (4, "using A{A=1;@m=A+1;}"),
        (4, "using A{A=1;@if m==0{} }"),
        (4, "using X{using A{A=1;}@A=2;}"),
        (4, "using A{A=1;}using A{@return;}"),
    ] {
        check_failure(
            &d,
            code,
            &format!("byte m; proc p(clobber A,X,Y){{{line}}} entry p;"),
        );
        assert_eq!(fs::read(d.0.join("out.prg")).unwrap(), b"old");
    }
    check_failure(&d, 4, "byte m;proc p(){@while m==0{} }entry p;");
    check_failure(&d, 4, "byte m;proc p(){do{}@while m==1;}entry p;");
    check_failure(&d, 4, "proc p(){@Y--;}");
    check_failure(&d, 2, "proc p(){if X==0{@");
    fs::remove_file(d.0.join("out.prg")).unwrap();
    check_failure(&d, 2, "proc p(){do {} while X!=0@");
    assert!(!d.0.join("out.prg").exists());
}

#[test]
fn shared_work_and_prg_fit_exactly() {
    let d = Temp::new();
    // 4+3 and 4+1 name bytes = 12, leaving (15552-12)/3 = 5180 slots.
    // 5178 saved 'using' masks and one two-record while use the last byte.
    let head = format!(
        "byte mem;proc p(){{{}while X<mem{{",
        "using Y{".repeat(5178)
    );
    let tail = format!("{}entry p;", "}".repeat(5180));
    prg(&d, &format!("{head}{tail}"));
    check_failure(&d, 5, &format!("{head}@using X{{}}{tail}"));
    // One extra spelling byte leaves only two bytes for the final frame.
    let one_over = head.replace("mem", "memm").replace("while", "@while");
    check_failure(&d, 5, &format!("{one_over}{tail}"));
    // 2687 * 12B (LDA #0; 7*ASL; STA abs) + 5B store + final RTS.
    let head = format!("byte b;proc p(clobber A,X){{{}b=0;", "b=0<<7;".repeat(2687));
    let p = prg(&d, &format!("{head}}}entry p;"));
    assert_eq!(&p[0x7ff4..0x7ffa], &[0xa9, 0, 0x8d, 0, 3, 0x60]);
    check_failure(&d, 8, &format!("{head}X++;@}}entry p;"));
    assert_eq!(fs::read(d.0.join("out.prg")).unwrap(), p);
}
