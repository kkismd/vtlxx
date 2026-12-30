use super::{Dir, V, valid};
use std::fs;

/// The literal target oracle below is independent of the guest's symbol table
/// and the host validator. The ordinary and NMI procedures deliberately use
/// the same local name, with different values and separate static RAM.
#[test]
fn nmi_domain_calls_and_runtime_patches_in_both_formats() {
    let d = Dir::new();
    let source = r#"
proc fg_leaf(in X;out X) { byte slot; slot=X; X++; }
proc fg(clobber A,X) { byte slot; using X { slot=fg_leaf(17); } call wait_frame; }
entry fg;
nmi proc irq_leaf(in X;out X) { byte slot; slot=X; X++; }
nmi proc irq_mid(clobber X) { byte slot; using X { slot=irq_leaf(137); } }
nmi entry irq(clobber X) { call irq_mid; }
"#;
    d.write("s", source);
    let p = d.build("s", "prg", "raw", &[]);
    assert!(valid(&d.build("s", "nes", "rom", &[]), &V, &p, &[0; 8192]));
    let expected = [
        0x8e, 0x00, 0x03, 0xe8, 0x60, // fg_leaf, $8200
        0xa2, 17, 0x20, 0x00, 0x82, 0x8e, 0x01, 0x03, 0x20, 0x50, 0x81, 0x60, // fg, $8205
        0x8e, 0x02, 0x03, 0xe8, 0x60, // irq_leaf, $8211
        0xa2, 137, 0x20, 0x11, 0x82, 0x8e, 0x03, 0x03, 0x60, // irq_mid, $8216
        0x20, 0x16, 0x82, 0x60, // irq, $821f
    ];
    assert_eq!(&p[0x200..0x200 + expected.len()], expected);
    assert!(p[0x200 + expected.len()..0x7ffa].iter().all(|&b| b == 0));
    assert_eq!(&p[0x100..0x103], &[0x20, 0x05, 0x82]);
    assert_eq!(&p[0x13a..0x13d], &[0x20, 0x1f, 0x82]);
    assert_eq!(
        &p[0x14e..0x159],
        &[0x40, 0x60, 0xa9, 0, 0x85, 1, 0xa5, 1, 0xf0, 0xfc, 0x60]
    );
    assert_eq!(&p[0x7ffa..], &[0x20, 0x81, 0, 0x80, 0x1d, 0x81]);

    // Placing entry registration after the NMI declaration must not change a byte.
    d.write(
        "s",
        format!("{}entry fg;\n", source.replace("entry fg;", "")),
    );
    assert_eq!(p, d.build("s", "prg", "raw", &[]));
    // Merely declaring an NMI callable does not register a handler.
    d.write(
        "s",
        source.replace(
            "nmi entry irq(clobber X) { call irq_mid; }",
            "nmi proc irq(clobber X) { call irq_mid; }",
        ),
    );
    let no_irq = d.build("s", "prg", "raw", &[]);
    assert_eq!(
        &no_irq[0x200..],
        &[&p[0x200..0x7ffa], &[0x4e, 0x81, 0, 0x80, 0x1d, 0x81]].concat()
    );
    assert_eq!(&no_irq[0x13a..0x13d], &[0x20, 0x4f, 0x81]);
}

// Require a real guest diagnostic, and prove that failure does not leave a
// partial PRG/NES, replace the user's completed output, or create a temp file.
fn guest_failure(d: &Dir, source: &str, code: u8, format: &str, old: bool) -> String {
    d.write("s", source);
    let path = d.0.join("bad-out");
    if old {
        d.write("bad-out", b"previous completed output");
    } else if path.exists() {
        fs::remove_file(&path).unwrap();
    }
    let count = fs::read_dir(&d.0).unwrap().count();
    let r = d.cmd(["s", "--format", format, "-o", "bad-out"]);
    let err = String::from_utf8(r.stderr).unwrap();
    assert!(
        !r.status.success() && err.contains(&format!("compiler error {code:02X} ")),
        "{source}\n{err}"
    );
    if old {
        assert_eq!(fs::read(&path).unwrap(), b"previous completed output");
    } else {
        assert!(!path.exists());
    }
    assert_eq!(fs::read_dir(&d.0).unwrap().count(), count);
    err
}

#[test]
fn nmi_domain_registration_and_abi_diagnostics() {
    let d = Dir::new();
    for (code, source) in [
        // Register only a completed ordinary callable as foreground entry.
        (3, "nmi proc p(){} entry p;"),
        (3, "nmi entry p(){} entry p;"),
        (3, "entry p;proc p(){}"),
        (3, "proc p(){}entry p;entry p;"),
        (3, "nmi entry p(){}"),
        (3, "proc fg(){}entry fg;nmi entry p(){}nmi entry q(){}"),
        (3, "proc p(){} nmi proc p(){}entry p;"),
        (3, "nmi proc p(){} proc p(){}"),
        (3, "byte p;nmi entry p(){}"),
        (3, "nmi entry p(){}byte p;"),
        (3, "const p=0;nmi proc p(){}"),
        (2, "proc p(){}entry p;nmi p(){}"),
        (2, "proc p(){}entry p;nmi entry irq;"),
        (4, "proc p(in X){}entry p;"),
        (4, "proc p(out Y){}entry p;"),
        (4, "proc p(){}entry p;nmi entry irq(in X){}"),
        (4, "proc p(){}entry p;nmi entry irq(out Y){}"),
        (4, "proc p(){}entry p;nmi proc irq(in A){}"),
        (4, "proc p(){}entry p;nmi proc irq(out A){}"),
        (4, "proc p(){}entry p;nmi proc irq(in X,X){}"),
        (4, "proc p(){}entry p;nmi proc irq(out Y;clobber Y){}"),
        (4, "proc p(){}entry p;nmi entry irq(clobber A,A){}"),
        (2, "proc p(){}entry p;nmi proc irq(clobber A;in X){}"),
        (2, "proc p(){}entry p;nmi proc irq(in X;in Y){}"),
        (2, "proc p(){}entry p;nmi proc irq(in X,){}"),
        (2, "proc p(){}entry p;nmi entry irq(clobber A;){}"),
        // Domain mistakes in each call spelling, even when the ABI is valid.
        (3, "nmi proc irq(){}proc fg(){call irq;}entry fg;"),
        (3, "proc fg(){}entry fg;nmi proc irq(){call fg;}"),
        (3, "proc fg(){}entry fg;nmi entry irq(){call fg;}"),
        (
            3,
            "byte n;nmi proc irq(out X){}proc fg(clobber X){using X{n=irq();}}entry fg;",
        ),
        (
            3,
            "byte n;proc fg(out X){}nmi proc irq(clobber X){using X{n=fg();}}",
        ),
        (
            3,
            "proc fg(){}entry fg;nmi entry irq(){}nmi proc other(){call irq;}",
        ),
        (
            3,
            "proc fg(){}entry fg;nmi entry irq(){}proc other(){call irq;}",
        ),
        (
            3,
            "byte n;proc fg(){}entry fg;nmi entry irq(){}nmi proc other(){n=irq();}",
        ),
        (
            3,
            "byte n;proc fg(){}entry fg;nmi entry irq(){}proc other(){n=irq();}",
        ),
        (3, "nmi proc p(){call p;}"),
        (3, "nmi entry p(){call q;}nmi proc q(){}"),
        (3, "nmi proc p(){call q;}nmi proc q(){call p;}"),
        (3, "byte n;nmi proc p(out X){using X{n=p();}}"),
        (3, "nmi proc p(){}nmi entry q(){byte p;call p;}"),
        (
            2,
            "nmi proc p(out X){}nmi entry q(clobber A,X){byte p;byte n;using X{n=p();}}",
        ),
        (2, "nmi proc p(){}nmi entry q(clobber A){byte n;n=p;}"),
        (4, "nmi proc p(){}nmi entry q(clobber A){byte n;if n<p{}}"),
        (3, "nmi proc p(){byte t;}nmi entry q(){call t;}"),
    ] {
        guest_failure(&d, source, code, "prg", false);
    }
    // Imports are flattened once, but identical names from distinct files still collide.
    d.write("dep", "nmi proc p(){}\n");
    let err = guest_failure(
        &d,
        "#@import \"dep\"\nproc p(){}\nentry p;\n",
        3,
        "nes",
        true,
    );
    assert!(err.contains("/s:2:6 "), "{err}");
}

#[test]
fn wait_frame_reserved_leaf_and_effects() {
    let d = Dir::new();
    d.write(
        "s",
        "proc f(clobber A){using X,Y{call wait_frame;}}entry f;",
    );
    let p = d.build("s", "prg", "raw", &[]);
    assert_eq!(&p[0x200..0x204], &[0x20, 0x50, 0x81, 0x60]);
    assert_eq!(&p[0x7ffa..0x7ffc], &[0x4e, 0x81]); // unregistered NMI is legal
    for (code, source) in [
        (4, "proc p(){call wait_frame;}entry p;"),
        (
            4,
            "proc p(clobber A){using A{A=7;call wait_frame;}}entry p;",
        ),
        (4, "proc p(clobber A){using A{call wait_frame;}}entry p;"),
        (
            3,
            "proc p(){}entry p;nmi proc q(clobber A){call wait_frame;}",
        ),
        (
            3,
            "proc p(){}entry p;nmi entry q(clobber A){call wait_frame;}",
        ),
        (
            3,
            "proc p(clobber A){call wait_frame;}entry p;nmi entry q(clobber A){call p;}",
        ),
        (2, "proc p(clobber A){call wait_frame();}entry p;"),
        (2, "proc p(clobber A){wait_frame;}entry p;"),
        (2, "byte n;proc p(clobber A){n=wait_frame();}entry p;"),
        (3, "entry wait_frame;"),
        (3, "proc wait_frame(){}"),
        (3, "nmi proc wait_frame(){}"),
        (3, "nmi entry wait_frame(){}"),
        (3, "byte wait_frame;"),
        (3, "word wait_frame;"),
        (3, "zp byte wait_frame;"),
        (3, "oam wait_frame;"),
        (3, "const wait_frame=1;"),
        (3, "rom wait_frame={1};"),
        (3, "mmio read wait_frame=$2002;"),
        (2, "byte n;proc p(clobber A){n=wait_frame;}entry p;"),
        (3, "proc p(){byte wait_frame;}entry p;"),
        (3, "nmi entry p(){byte wait_frame;}"),
    ] {
        guest_failure(&d, source, code, "prg", true);
    }
}

#[test]
fn nmi_header_control_locals_and_ordered_arguments() {
    let d = Dir::new();
    let leaf = "nmi proc f(in Y,X;out Y;clobber A){Y--;}";
    let caller = "nmi proc g(clobber A,X,Y){byte n;using X,Y{n=f(19,7);}}";
    let end = "proc main(){}entry main;nmi entry irq(clobber A,X,Y){call g;}";
    d.write("s", format!("{leaf}{caller}{end}"));
    let a = d.build("s", "prg", "raw", &[]);
    d.write(
        "s",
        format!(
            "{leaf}{}{end}",
            caller.replace("n=f(19,7);", "Y=19;X=7;call f;n=Y;")
        ),
    );
    assert_eq!(d.build("s", "prg", "raw", &[]), a);
    for bad in [
        "n=f(X,Y);",
        "n=f(Y,Y);",
        "n=f(A,2);",
        "n=f(1);",
        "n=f(1,2,3);",
    ] {
        // in Y,X: a second argument reading Y would see an overwritten value.
        guest_failure(
            &d,
            &format!("{leaf}{}{end}", caller.replace("n=f(19,7);", bad)),
            4,
            "nes",
            true,
        );
    }
    d.write(
        "s",
        r#"
mmio read PAD=$4016;
mmio write PORT=$2006;
word shared;
proc main() {} entry main;
nmi proc tick(clobber A,Y) {
    word temp;
    byte small;
    temp=shared;
    temp=temp+1;
    shared=temp;
    Y=PAD;
    while Y<7 {Y++;}
    do {Y--;} while Y>2;
    if Y==2 {small=Y;} else {small=0;}
    using A {A=small;PORT=A;}
    return;
}
nmi entry irq(clobber A,Y) {call tick;}
"#,
    );
    let p = d.build("s", "prg", "raw", &[]);
    assert!(valid(&d.build("s", "nes", "rom", &[]), &V, &p, &[0; 8192]));
}

fn chain(prefix: &str, nmi: bool, depth: usize, wait: bool) -> String {
    assert!(!wait || depth > 0);
    let domain = if nmi { "nmi proc" } else { "proc" };
    let abi = if wait { "clobber A" } else { "" };
    let first = if wait { "call wait_frame;" } else { "" };
    let mut source = format!("{domain} {prefix}0({abi}){{{first}}}\n");
    // The optional intrinsic contributes exactly one live call.
    for i in 1..=depth - usize::from(wait) {
        source += &format!("{domain} {prefix}{i}({abi}){{call {prefix}{};}}\n", i - 1);
    }
    source
}

fn stack_case(fg: usize, irq: Option<usize>, fg_first: bool, wait: bool) -> (String, usize) {
    let mut source = chain("fg", false, fg, wait);
    let select = format!("entry fg{};\n", fg - usize::from(wait));
    if fg_first {
        source += &select;
    }
    if let Some(depth) = irq {
        let head = "nmi entry handler()";
        if depth == 0 {
            source += &format!("{head}{{}}\n");
        } else {
            source += &chain("irq", true, depth - 1, false);
            source += &format!("{head}{{call irq{};}}\n", depth - 1);
        }
    }
    if !fg_first {
        source += &select;
    }
    let at = if fg_first && irq.is_some() && fg <= 127 {
        source.rfind("nmi entry handler").unwrap() + "nmi entry ".len()
    } else {
        source.rfind("entry fg").unwrap() + "entry ".len()
    };
    (source, at)
}

fn assert_stack_location(err: &str, s: &str, at: usize) {
    let line = s[..at].bytes().filter(|&b| b == b'\n').count() + 1;
    let col = s[..at].rsplit('\n').next().unwrap().len() + 1;
    assert!(
        err.contains(&format!("/s:{line}:{col} (flat byte {at})")),
        "{err}, want line {line} col {col} offset {at}"
    );
}

#[test]
fn nmi_combined_stack_boundary_saturation_and_order() {
    let d = Dir::new();
    for (fg, irq, wait, valid_depth) in [
        (127, None, false, true),
        (128, None, false, false),
        (129, None, false, false),
        (121, Some(0), false, true),
        (122, Some(0), false, false),
        (0, Some(121), false, true),
        (0, Some(122), false, false),
        (60, Some(61), false, true),
        (60, Some(62), false, false),
        (60, Some(61), true, true),
        (61, Some(61), true, false),
        (128, Some(128), false, false),
        (129, Some(129), false, false),
    ] {
        for fg_first in [true, false] {
            let (s, at) = stack_case(fg, irq, fg_first, wait);
            if valid_depth {
                d.write("s", &s);
                let p = d.build("s", "prg", "raw", &[]);
                assert!(valid(&d.build("s", "nes", "rom", &[]), &V, &p, &[0; 8192]));
            } else {
                let err = guest_failure(&d, &s, 9, "prg", false);
                assert_stack_location(&err, &s, at);
                let err = guest_failure(&d, &s, 9, "nes", true);
                assert_stack_location(&err, &s, at);
            }
        }
    }
}

#[test]
fn nmi_unselected_and_serial_calls_do_not_sum_depth() {
    let d = Dir::new();
    let mut s = chain("deep", false, 129, false);
    s += &chain("irqdeep", true, 129, false);
    s += "proc main(){}entry main;nmi proc step(){}nmi entry irq(){using X{if X==0{";
    s += &"call step;".repeat(1000);
    s += "}while X<2{call step;}do{call step;}while X>8;}}";
    d.write("s", &s);
    d.build("s", "prg", "raw", &[]);
    // Even without a registered NMI, a deep unselected callable is legal.
    d.write(
        "s",
        format!(
            "{}proc main(){{}}entry main;",
            chain("irqdeep", true, 129, false)
        ),
    );
    d.build("s", "nes", "rom", &[]);
}

#[test]
fn nmi_work_name_and_prg_exact_bounds() {
    let d = Dir::new();
    let name = "a".repeat(63);
    let other = format!("{}b", "a".repeat(62));
    let s = format!(
        "nmi proc {name}(){{}}proc {other}(){{}}entry {other};nmi entry irq(){{call {name};}}"
    );
    d.write("s", &s);
    d.build("s", "prg", "raw", &[]);
    guest_failure(&d, &s.replace(&name, &"a".repeat(64)), 11, "prg", true);
    // Three 9-byte names (ordinary proc, NMI proc and NMI entry)
    // plus 5,175 3-byte using frames fill the 15,552-byte work area.
    let prefix = format!(
        "proc s(){{}}entry s;nmi proc f(){{}}nmi entry p(){{{}",
        "using Y{".repeat(5175)
    );
    let suffix = "}".repeat(5176);
    d.write("s", format!("{prefix}call f;{suffix}"));
    d.build("s", "prg", "raw", &[]);
    guest_failure(
        &d,
        &format!("{prefix}using Y{{}}call f;{suffix}"),
        5,
        "prg",
        true,
    );
    // Three RTS, one JSR, and 2,687 12-byte shifts occupy all 32,250 user bytes.
    let prefix = format!(
        "byte n;proc main(){{}}entry main;nmi proc f(){{}}nmi entry p(clobber A,X){{{}call f;",
        "n=0<<7;".repeat(2687)
    );
    d.write("s", format!("{prefix}}}"));
    let p = d.build("s", "prg", "raw", &[]);
    assert_eq!(&p[0x7ff6..0x7ffa], &[0x20, 0x01, 0x82, 0x60]);
    guest_failure(&d, &format!("{prefix}X++;}}"), 8, "nes", true);
}
