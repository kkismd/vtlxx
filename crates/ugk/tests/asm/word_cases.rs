use super::{Temp, check_failure, compile, execute, fs};

fn prg(d: &Temp, source: &str) -> Vec<u8> {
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
fn word_arithmetic_uses_both_bytes_and_only_low_initializes_carry() {
    let d = Temp::new();
    // Entry C varies independently of the incoming word. Operands and destination
    // alias; both immediate positions and noncommutative subtraction are exercised.
    for (expression, k) in [
        ("n+1", 0u8),
        ("1+n", 0),
        ("n-1", 1),
        ("1-n", 2),
        ("n+n", 3),
        ("n&$a539", 4),
        ("n|$a539", 5),
        ("n^$a539", 6),
        ("65535", 7),
        ("0", 8),
        ("255", 9),
        ("limit", 10),
        ("limit+65535", 11),
    ] {
        let p = prg(
            &d,
            &format!("const limit=256;word n;proc p(clobber A){{n={expression};}}entry p;"),
        );
        for n in [0u16, 0xff, 0x100, 0x1ff, 0x200, 0x5193, 0x8000, 0xffff] {
            let [lo, hi] = n.to_le_bytes();
            let v = match k {
                0 => n.wrapping_add(1),
                1 => n.wrapping_sub(1),
                2 => 1u16.wrapping_sub(n),
                3 => n.wrapping_add(n),
                4 => n & 0xa539,
                5 => n | 0xa539,
                6 => n ^ 0xa539,
                7 => 65535,
                8 => 0,
                9 | 11 => 255,
                _ => 256,
            };
            for flags in [0, 0xc1] {
                let (regs, m) = execute(&p, [0x5e, 0x24, 0x81], [lo, hi, 0xa7], flags).0;
                assert_eq!(&regs[1..], &[0x24, 0x81]);
                assert_eq!(
                    m,
                    [v as u8, (v >> 8) as u8, 0xa7, 0xc7],
                    "{expression}, {n:04x}"
                );
            }
        }
    }
}

#[test]
fn word_unsigned_comparisons_and_control_owners() {
    let d = Temp::new();
    for op in ["==", "!=", "<", ">=", "<=", ">"] {
        for reverse in [false, true] {
            let cond = if reverse {
                format!("K{op}n")
            } else {
                format!("n{op}K")
            };
            let p = prg(
                &d,
                &format!(
                    "word n;byte b;const K=$8000;proc p(clobber A){{if {cond}{{{}b=7;}}else{{b=11;}}}}entry p;",
                    "b++;".repeat(50)
                ),
            );
            for n in [0x7fffu16, 0x8000, 0x8001, 0xffff] {
                let (l, r) = if reverse { (0x8000, n) } else { (n, 0x8000) };
                let truth = match op {
                    "==" => l == r,
                    "!=" => l != r,
                    "<" => l < r,
                    ">=" => l >= r,
                    "<=" => l <= r,
                    _ => l > r,
                };
                for flags in [0, 0xc1] {
                    let m = execute(&p, [0x4a, 11, 239], [n as u8, (n >> 8) as u8, 81], flags)
                        .0
                        .1;
                    assert_eq!(
                        m,
                        [n as u8, (n >> 8) as u8, if truth { 7 } else { 11 }, 0xc7],
                        "{l} {op} {r}"
                    );
                }
            }
        }
    }
    let p = prg(
        &d,
        "word n;byte count;proc p(clobber A){while n<257{n=n+1;count++;}do{n=n-1;count++;}while 254<n;}entry p;",
    );
    assert_eq!(
        execute(&p, [0, 13, 91], [255, 0, 0], 1).0.1,
        [254, 0, 5, 0xc7]
    );
}

#[test]
fn word_width_abi_protection_and_index_errors_do_not_publish() {
    let d = Temp::new();
    let decl = "word w;word t[1];byte b;rom tbl={21};oam spr;proc f(in X;out X){}";
    fs::write(d.0.join("out.prg"), b"previous").unwrap();
    for (code, stmt) in [
        (4, "@w=b;"),
        (4, "b=@w;"),
        (4, "@w=X;"),
        (4, "@w=spr[1];"),
        (4, "@w=tbl[0];"),
        (4, "@tbl[0]=w;"),
        (4, "w=@t;"),
        (4, "@t=w;"),
        (4, "w=t[@1];"),
        (4, "w=t[@A];"),
        (4, "@w++;"),
        (4, "@t[0]--;"),
        (4, "if w==@b{}"),
        (4, "if b==@w{}"),
        (4, "if @256==1{}"),
        (4, "b=@256;"),
        (4, "if @256==b{}"),
        (4, "if b==@256{}"),
        (4, "using X{@w=f(X);}"),
        (4, "using X{b=f(@w);}"),
        (4, "using A{A=1;@w=1;}"),
        (4, "using A{A=1;@if w<w{}}"),
        (2, "w=w@==w;"),
        (2, "w=w+1@+1;"),
    ] {
        check_failure(
            &d,
            code,
            &format!("{decl}proc p(clobber A,X,Y){{{stmt}}}entry p;"),
        );
        assert_eq!(fs::read(d.0.join("out.prg")).unwrap(), b"previous");
    }
    for body in ["@w=1;", "@w=w+w;", "@if w==w{}"] {
        check_failure(&d, 4, &format!("word w;proc p(){{{body}}}entry p;"));
    }
}

#[test]
fn word_last_high_store_and_final_rts_share_the_user_prg_limit() {
    // 3,224 non-ZP two-plane immediate transfers (10 B), plus 9 one-byte
    // instructions and the final RTS = all 32,250 user bytes. No padding rule.
    let d = Temp::new();
    let head = format!(
        "word n;proc p(clobber A,X){{{}{}",
        "n=256;".repeat(3224),
        "X++;".repeat(9)
    );
    let p = prg(&d, &format!("{head}}}entry p;"));
    assert_eq!(&p[0x7feb..0x7ff0], &[0xa9, 1, 0x8d, 1, 3]);
    assert_eq!(p[0x7ff9], 0x60);
    check_failure(&d, 8, &format!("{head}X++;@}}entry p;"));
    assert_eq!(fs::read(d.0.join("out.prg")).unwrap(), p);
}

#[test]
fn explicit_width_operations_on_completed_prg() {
    let d = Temp::new();
    let decl = "word w;byte b;const K=216;const four=4;";
    for (stmt, word, byte) in [
        ("w=widen(b);", 216u16, 216u8),
        ("w=widen(K);", 216, 216),
        ("w=widen(X);", 0x47, 216),
        ("w=widen(Y);", 0xa1, 216),
        ("b=lo(w);", 760, 248),
        ("b=hi(w);", 760, 2),
        ("b=hi($12ab);", 760, 0x12),
        ("b=lo($12ab);", 760, 0xab),
        ("w=w<+>b;", 976, 216),
        ("w=b<+>w;", 976, 216),
        ("w=255<+>255;", 510, 216),
        ("w=X<+>b;", 0x47 + 216, 216),
        ("w=Y<+>K;", 0xa1 + 216, 216),
        ("w=w<<four;", 760 << 4, 216),
        ("w=w>>four;", 760 >> 4, 216),
    ] {
        let p = prg(&d, &format!("{decl}proc p(clobber A){{{stmt}}}entry p;"));
        for flags in [0, 0xc1] {
            let ((r, m), _) = execute(&p, [0x5c, 0x47, 0xa1], [248, 2, 216], flags);
            assert_eq!(&r[1..], &[0x47, 0xa1]);
            assert_eq!(m, [word as u8, (word >> 8) as u8, byte, 0xc7], "{stmt}");
        }
    }
    // Explicit register destinations do not need an implicit A clobber.
    for (stmt, contract, regs) in [
        ("using A{A=hi(w);}", "A", [0x12, 7, 19]),
        ("X=lo(w);", "X", [0x5c, 0xab, 19]),
        ("Y=hi(w);", "Y", [0x5c, 7, 0x12]),
    ] {
        let p = prg(
            &d,
            &format!("{decl}proc p(clobber {contract}){{{stmt}}}entry p;"),
        );
        let ((r, m), _) = execute(&p, [0x5c, 7, 19], [0xab, 0x12, 88], 0);
        assert_eq!((r, m), (regs, vec![0xab, 0x12, 88, 0xc7]));
    }
}

#[test]
fn width_contract_and_conversion_grammar_errors_do_not_publish() {
    let d = Temp::new();
    let decl = "const big=256;word w;word t[1];byte b;rom tab={8};";
    fs::write(d.0.join("out.prg"), b"previous").unwrap();
    for (code, stmt) in [
        (4, "@t[0]=widen(b);"),
        (4, "w=widen(@w);"),
        (4, "w=widen(@A);"),
        (4, "w=widen(@big);"),
        (4, "w=widen(@t[0]);"),
        (4, "b=lo(@t[0]);"),
        (4, "b=hi(@t[X]);"),
        (4, "b=lo(@b);"),
        (4, "@w=hi(7);"),
        (4, "@tab[0]=hi(w);"),
        (4, "@A=lo(w);"),
        (2, "w=widen @b;"),
        (2, "w=widen(@);"),
        (2, "b=lo(w@,1);"),
        (2, "b=lo(w@;"),
        (2, "b=lo(@hi(w));"),
        (2, "b=lo(w)@+1;"),
        (2, "@lo(w)=b;"),
        (2, "if @hi(w)==0{}"),
        (2, "b=1+@lo(w);"),
        (4, "w=@A<+>b;"),
        (4, "w=w<+>@X;"),
        (4, "w=b<+>@Y;"),
        (4, "w=w<+>@w;"),
        (4, "w=@big<+>w;"),
        (4, "w=w<+>@big;"),
        (4, "@t[0]=b<+>b;"),
        (4, "w=@t[0]<+>b;"),
        (4, "w=b<+>@t[0];"),
        (4, "@w=b+w;"),
        (4, "@w=w+b;"),
        (2, "w=w@< +>b;"),
        (2, "w=w@<+ >b;"),
        (2, "w=w@<# split\n+>b;"),
        (2, "w=b<+>1@<+>2;"),
        (4, "w=@1<<1;"),
        (4, "w=w<<@0;"),
        (4, "w=w>>@16;"),
        (4, "w=w>>@big;"),
        (4, "w=w>>@w;"),
        (4, "w=w<<@b;"),
        (4, "w=@t[0]<<1;"),
        (4, "@t[0]=w>>1;"),
        (4, "@t[X]=w<<1;"),
        (4, "b=@w<<1;"),
        (4, "@w=b<<1;"),
        (4, "using A{A=1;@b=lo(w);}"),
        (4, "using A{A=1;@w=widen(X);}"),
        (4, "using A{A=1;@w=w<+>1;}"),
        (4, "using A{A=1;@w=w>>1;}"),
    ] {
        check_failure(
            &d,
            code,
            &format!("{decl}proc p(clobber A,X,Y){{{stmt}}}entry p;"),
        );
        assert_eq!(fs::read(d.0.join("out.prg")).unwrap(), b"previous");
    }
    for stmt in [
        "@b=hi(w);",
        "@w=widen(b);",
        "@w=w<+>1;",
        "@w=w<<1;",
        "@X=lo(w);",
    ] {
        check_failure(&d, 4, &format!("{decl}proc p(){{{stmt}}}entry p;"));
    }
}

#[test]
fn repeated_word_shift_reaches_exact_prg_end() {
    // Each abs shift by 15 costs 90 bytes; 29 INCs + 358 shifts + RTS = 32,250.
    let d = Temp::new();
    let shifts = "w=w>>15;".repeat(358);
    let prefix = format!("word w;proc p(clobber A,X){{{}", "X++;".repeat(29));
    let p = prg(&d, &format!("{prefix}{shifts}}}entry p;"));
    assert_eq!(&p[0x7ff3..0x7ffa], &[0x4e, 1, 3, 0x6e, 0, 3, 0x60]);
    check_failure(&d, 8, &format!("{prefix}X++;{shifts}@}}entry p;"));
    let first = "w=w>>15;".repeat(357);
    check_failure(
        &d,
        8,
        &format!("{prefix}X++;X++;{first}@w=w>>15;}}entry p;"),
    );
    assert_eq!(fs::read(d.0.join("out.prg")).unwrap(), p);
}
