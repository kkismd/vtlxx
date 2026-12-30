use super::{Temp, check_failure, compile, fs};

fn image(d: &Temp, src: &str) -> Vec<u8> {
    let result = compile(d, src.as_bytes());
    assert!(
        result.status.success(),
        "{src}: {}",
        String::from_utf8_lossy(&result.stderr)
    );
    fs::read(d.0.join("out.prg")).unwrap()
}

#[test]
fn canonical_ports_and_direction_subsets_only() {
    let d = Temp::new();
    let tail = "byte v;proc p(clobber A){v=31;}entry p;";
    let blank = image(&d, tail);
    // Independent enumerations, not the compiler's mask table/range checks.
    let read = [0x2002, 0x2004, 0x2007, 0x4015, 0x4016, 0x4017];
    let write = [
        0x2000, 0x2001, 0x2003, 0x2004, 0x2005, 0x2006, 0x2007, 0x4000, 0x4001, 0x4002, 0x4003,
        0x4004, 0x4005, 0x4006, 0x4007, 0x4008, 0x400a, 0x400b, 0x400c, 0x400e, 0x400f, 0x4010,
        0x4011, 0x4012, 0x4013, 0x4014, 0x4015, 0x4016, 0x4017,
    ];
    for addr in (0x1fff..=0x2010).chain(0x3fff..=0x4020).chain([
        0, 0x100, 0x7ff, 0x800, 0x200f, 0x3ffa, 0x6000, 0x8000, 0xffff,
    ]) {
        for (direction, ok) in [
            ("read", read.contains(&addr)),
            ("write", write.contains(&addr)),
            ("readwrite", read.contains(&addr) && write.contains(&addr)),
        ] {
            let decl = format!("mmio {direction} port=");
            if ok {
                assert_eq!(image(&d, &format!("{decl}${addr:04x};{tail}")), blank);
            } else {
                check_failure(&d, 4, &format!("{decl}@${addr:04x};{tail}"));
                assert_eq!(fs::read(d.0.join("out.prg")).unwrap(), blank);
            }
        }
    }
}

#[test]
fn declarations_are_scoped_directional_and_allocate_no_target_storage() {
    let d = Temp::new();
    let normal = "const adr=$4017;zp byte z;byte ar[2];oam page;rom t={5};proc q(){byte v;}";
    let tail = "byte result;proc p(clobber X){X=z;result=X;}entry p;";
    let baseline = image(&d, &format!("{normal}{tail}"));
    for (a, b) in [("read", "write"), ("write", "read")] {
        assert_eq!(
            image(
                &d,
                &format!("{normal}mmio {a} one=adr;mmio {b} two=$4017;{tail}")
            ),
            baseline
        );
    }
    for a in ["read", "write", "readwrite"] {
        for b in ["read", "write", "readwrite"] {
            if a != b && a != "readwrite" && b != "readwrite" {
                continue;
            }
            check_failure(
                &d,
                4,
                &format!("{normal}mmio {a} one=adr;mmio {b} two=@adr;{tail}"),
            );
        }
    }
    let shadow = image(
        &d,
        "mmio read port=$2002;proc p(clobber X){byte port;X=port;}entry p;",
    );
    assert_eq!(&shadow[0x200..0x204], &[0xae, 0, 3, 0x60]); // published private above global
    for (code, source) in [
        (3, "byte r;mmio read @r=$2002;"),
        (3, "mmio write a=$4000;const @a=1;"),
        (3, "mmio read @if=$2002;"),
        (3, "mmio read r=@r;"),
        (3, "mmio read a=@n;const n=$2002;"),
        (4, "byte k;mmio read a=@k;"),
        (4, "mmio read r=$2002;const k=@r;"),
        (4, "mmio read r=$2002;byte a[@r];"),
        (4, "mmio read r=$2002;rom t={@r};"),
        (2, "proc p(){@mmio read r=$2002;}"),
        (2, "mmio @byte r=$2002;"),
        (2, "mmio read a@[2]=$2002;"),
        (2, "mmio read a=$2002@+1;"),
        (2, "mmio read a=@65536;"),
    ] {
        check_failure(&d, code, source);
    }
}

#[test]
fn reject_nonsimple_mmio_and_protect_register_contracts() {
    let d = Temp::new();
    let pre = "mmio read r=$4017;mmio write w=$4017;mmio readwrite io=$2007;byte b;byte a[2];word n;rom t={3};proc f(in X;out X){}";
    fs::write(d.0.join("out.prg"), b"sentinel").unwrap();
    for (code, stmt) in [
        (4, "@r=X;"),
        (4, "X=@w;"),
        (4, "io=@io;"),
        (4, "w=@r;"),
        (4, "io=@r;"),
        (4, "io@[0]=1;"),
        (4, "X=io@[X];"),
        (4, "X=io@[0];"),
        (4, "a[@io]=1;"),
        (4, "io@++;"),
        (4, "io@--;"),
        (4, "io=1@+1;"),
        (4, "b=r@+1;"),
        (4, "b=b+@r;"),
        (4, "io=1@<<1;"),
        (4, "b=1<<@r;"),
        (4, "if @r==1{}"),
        (4, "while b!=@io{}"),
        (4, "n=@r;"),
        (4, "w=@n;"),
        (4, "n=widen(@io);"),
        (4, "b=lo(@io);"),
        (4, "b=hi(@io);"),
        (4, "w=@lo(n);"),
        (4, "w=@hi(n);"),
        (4, "w=@widen(b);"),
        (4, "w=b@<+>b;"),
        (4, "n=@r<+>b;"),
        (4, "n=b<+>@r;"),
        (4, "b=f(@io);"),
        (4, "w=@f(X);"),
        (4, "@t[0]=r;"),
        (4, "w=@256;"),
        (4, "w=@A;"),
        (4, "@A=r;"),
        (4, "using A{@w=A;}"),
        (4, "using A{A=r;@w=1;}"),
        (4, "using A{A=r;@b=r;}"),
    ] {
        check_failure(
            &d,
            code,
            &format!("{pre}proc p(clobber A,X,Y){{{stmt}}}entry p;"),
        );
        assert_eq!(fs::read(d.0.join("out.prg")).unwrap(), b"sentinel");
    }
    for stmt in ["@X=r;", "@Y=r;", "@w=5;", "@b=r;", "@w=b;"] {
        check_failure(&d, 4, &format!("{pre}proc p(){{{stmt}}}entry p;"));
    }
    for stmt in ["w@", "w=1@", "X=r@", "w@;", "X=r@}"] {
        check_failure(&d, 2, &format!("{pre}proc p(clobber X){{{stmt}"));
        assert_eq!(fs::read(d.0.join("out.prg")).unwrap(), b"sentinel");
    }
    let p = image(
        &d,
        &format!("{pre}proc p(clobber A,X,Y){{using A{{A=r;w=A;X=r;Y=r;w=X;w=Y;}}}}entry p;"),
    );
    assert_eq!(
        &p[0x202..0x215],
        &[
            0xad, 0x17, 0x40, 0x8d, 0x17, 0x40, 0xae, 0x17, 0x40, 0xac, 0x17, 0x40, 0x8e, 0x17,
            0x40, 0x8c, 0x17, 0x40, 0x60
        ]
    );
}

#[test]
fn exact_work_and_last_mmio_transfer_use_the_existing_limits() {
    let d = Temp::new();
    // Reserve a proc (9 B), then leave exactly 8 B for one 4-letter port record.
    let mut names = "proc p(){}entry p;".to_owned();
    for i in 0..231 {
        names.push_str(&format!("const c{i:062}=0;"));
    }
    // 15552 - 9 - 231*67 - 8 = 58 B (54-letter const).
    names.push_str(&format!("const {}=1;", "z".repeat(54)));
    let p = image(&d, &format!("{names}mmio read port=$2002;"));
    check_failure(&d, 5, &format!("{names}mmio read @ports=$2002;"));
    assert_eq!(fs::read(d.0.join("out.prg")).unwrap(), p);

    let mut fill = "mmio write port=$2006;".to_owned();
    for i in 0..125 {
        fill.push_str(&format!("rom a{i}=\"{}\";", "x".repeat(256)));
    }
    // 32,000 + 246 + STX abs (3) + RTS (1) = 32,250.
    let blob = "y".repeat(246);
    let p = image(
        &d,
        &format!("{fill}rom last=\"{blob}\";proc p(){{port=X;}}entry p;"),
    );
    assert_eq!(&p[0x7ff6..0x7ffa], &[0x8e, 6, 0x20, 0x60]);
    check_failure(
        &d,
        8,
        &format!("{fill}rom last=\"{blob}y\";proc p(){{port=X;@}}entry p;"),
    );
    assert_eq!(fs::read(d.0.join("out.prg")).unwrap(), p);
}
