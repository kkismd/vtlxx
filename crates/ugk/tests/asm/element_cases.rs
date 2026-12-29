use super::{Temp, check_failure, compile, execute, fs};

fn image(d: &Temp, source: &str) -> Vec<u8> {
    let o = compile(d, source.as_bytes());
    assert!(
        o.status.success(),
        "{source}: {}",
        String::from_utf8_lossy(&o.stderr)
    );
    let p = fs::read(d.0.join("out.prg")).unwrap();
    assert_eq!(p.len(), 32768);
    p
}

#[test]
fn element_transfer_modes_keep_the_old_index() {
    let d = Temp::new();
    let decl = "const end=255;zp byte z[254];byte pad[255];byte b[256];oam o;";
    // Distinguish zero-page X, full-width Y, actual LDX zp,Y/LDY zp,X,
    // same-index replacements, absolute page crossing, and fixed base+255.
    let body = "z[0]=X;z[253]=Y;X=z[Y];Y=z[X];X=z[X];Y=z[Y];z[Y]=Y;z[X]=X;b[end]=X;o[end]=Y;o[0]=X;b[X]=o[Y];";
    let p = image(
        &d,
        &format!("{decl}proc p(clobber A,X,Y){{{body}}}entry p;"),
    );
    let expected = [
        0x86, 2, 0x84, 255, 0xb6, 2, 0xb4, 2, 0xb5, 2, 0xaa, 0xb9, 2, 0, 0xa8, 0x98, 0x99, 2, 0,
        0x8a, 0x95, 2, 0x8e, 0xfe, 4, 0x8c, 255, 2, 0x8e, 0, 2, 0xb9, 0, 2, 0x9d, 0xff, 3, 0x60,
    ];
    assert_eq!(&p[512..512 + expected.len()], expected);
    // Non-symmetric old X/Y, new indexes and neighbors. No target zero initialization.
    let p = image(
        &d,
        "byte a[3];proc p(clobber A,X,Y){using A{A=11;X=a[Y];Y=a[0];}X=1;X=a[X];Y=0;Y=a[Y];}entry p;",
    );
    let (r, m) = execute(&p, [79, 1, 2], [2, 0x8f, 0x93], 0).0;
    assert_eq!((r[1], r[2], m), (0x8f, 2, vec![2, 0x8f, 0x93, 0xc7]));
    // Each opposite-index load preserves A and its index, including under
    // protection. Observe the values before another statement can hide a bad load.
    for (stmt, registers) in [
        ("X=a[Y];", [11, 0x93, 2]),
        ("Y=a[X];", [11, 1, 0x8f]),
        ("if X<a[2]{a[0]++;}", [11, 1, 2]),
    ] {
        let p = image(
            &d,
            &format!("byte a[3];proc p(clobber A,X,Y){{using A{{A=11;{stmt}}}}}entry p;"),
        );
        let (r, m) = execute(&p, [79, 1, 2], [2, 0x8f, 0x93], 0).0;
        assert_eq!(r, registers);
        assert_eq!(m[0], if stmt.starts_with("if") { 3 } else { 2 });
    }
    let p = image(&d, "byte a[1];proc p(clobber A){a[X]=a[0]+a[Y];}entry p;");
    let (r, m) = execute(&p, [12, 0, 0], [0x81, 77, 92], 1).0;
    assert_eq!((r[1], r[2], m), (0, 0, vec![2, 77, 92, 0xc7]));
}

#[test]
fn indexed_alu_compares_and_loops_on_target() {
    let d = Temp::new();
    for (op, expected) in [
        ("+", 0x05u8),
        ("-", 0xf3),
        ("&", 8),
        ("|", 0xfd),
        ("^", 0xf5),
    ] {
        let p = image(
            &d,
            &format!("byte m[3];proc p(clobber A){{m[Y]=m[X]{op}m[Y];}}entry p;"),
        );
        for c in [0, 1] {
            let (r, m) = execute(&p, [0, 1, 2], [55, 0xfc, 9], c).0;
            assert_eq!((r[1], r[2], m), (1, 2, vec![55, 0xfc, expected, 0xc7]));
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
        let src = format!(
            "byte m[3];proc p(clobber A){{using A{{A=m[X];if A{op}m[Y]{{m[0]++;}}}}}}entry p;"
        );
        let p = image(&d, &src);
        let (r, m) = execute(&p, [0, 1, 2], [70, 0xfe, 9], 1).0;
        assert_eq!(
            (r, m),
            ([0xfe, 1, 2], vec![70 + u8::from(cond), 0xfe, 9, 0xc7])
        );
    }
    let p = image(
        &d,
        "byte m[3];proc p(clobber X,A){X=0;while X<2{m[X]=m[X]<<1;X++;}do{X--;m[X]=m[X]>>1;}while X!=0;}entry p;",
    );
    let (r, m) = execute(&p, [0, 77, 2], [0xfe, 16, 0x93], 1).0;
    assert_eq!((r[1], r[2], m), (0, 2, vec![0x7e, 16, 0x93, 0xc7]));
    let p = image(
        &d,
        "byte m[1];proc p(clobber A){m[0]++;m[0]=m[0]+1;m[0]--;}entry p;",
    );
    assert_eq!(
        &p[512..528],
        &[
            0xee, 0, 3, 0xad, 0, 3, 0x18, 0x69, 1, 0x8d, 0, 3, 0xce, 0, 3, 0x60
        ]
    );
}

#[test]
fn indexed_operand_rejections_do_not_publish() {
    let d = Temp::new();
    let decl = "const big=256;byte m[256];byte one[1];word w[1];byte s;proc f(in X;out X){}";
    fs::write(d.0.join("out.prg"), b"old").unwrap();
    for (code, body) in [
        (4, "X=m[@256];"),
        (4, "X=m[@big];"),
        (4, "X=one[@1];"),
        (4, "X=m[@A];"),
        (4, "X=m[@s];"),
        (4, "X=m[@one[0]];"),
        (2, "X=m[X@+1];"),
        (3, "X=m[@missing];"),
        (2, "X=s@[0];"),
        (4, "X=@m;"),
        (4, "X=@w[0];"),
        (4, "@m[Y]++;"),
        (4, "@m[X]--;"),
        (4, "using A{A=1;@X=m[X];}"),
        (4, "using A{A=1;@m[Y]=X;}"),
        (4, "using A{A=@A+m[X];}"),
        (4, "using A{A=1;@m[X]=A+m[Y];}"),
        (4, "@Y=m[X]+1;"),
        (4, "if X==@m[Y]{}"),
        (4, "if Y<@m[X]{}"),
        (4, "using X{@m[0]=f(X);}"),
        (4, "using X{s=f(@m[0]);}"),
    ] {
        check_failure(
            &d,
            code,
            &format!("{decl}proc p(clobber A,X,Y){{{body}}}entry p;"),
        );
        assert_eq!(fs::read(d.0.join("out.prg")).unwrap(), b"old");
    }
    check_failure(&d, 4, "byte b[1];proc p(clobber X){@X=b[X];}");
    check_failure(&d, 4, "byte b[1];proc p(){@X=b[Y];}");
    check_failure(&d, 4, "byte b[1];proc p(){@b[Y]=X;}");
    // Explicitly protected A can initialize from a dynamic element; opposite
    // index loads and direct A stores must not falsely acquire a clobber.
    image(
        &d,
        "byte m[256];proc p(clobber A,X,Y){using A{A=m[X];X=m[Y];Y=m[X];m[Y]=A;}m[255]=X;}entry p;",
    );
}
