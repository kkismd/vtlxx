use crate::{Image, host::compile, product::Runtime, source::Flat};
use std::{
    ffi::OsString,
    fs,
    path::{Path, PathBuf},
    sync::atomic::{AtomicUsize, Ordering},
};

pub(super) struct Scratch(pub(super) PathBuf);
impl Scratch {
    pub(super) fn new() -> Self {
        static SEQ: AtomicUsize = AtomicUsize::new(0);
        let d = std::env::temp_dir().join(format!(
            "ugk-host-{}-{}",
            std::process::id(),
            SEQ.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&d).unwrap();
        Self(d)
    }
    fn write(&self, name: &str, data: &[u8]) -> PathBuf {
        let p = self.0.join(name);
        fs::write(&p, data).unwrap();
        p
    }
}
impl Drop for Scratch {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}
#[test]
fn canonical_diamond_order_and_host_only_bytes() {
    let d = Scratch::new();
    fs::create_dir(d.0.join("sub")).unwrap();
    let tail = b"normal #@unknown\n# \xe7\x8c\xab\n\xff\0";
    d.write("雪 #.ugk", tail);
    d.write(
        "sub/b",
        b"   # ordinary\r\n\t#@import\t\"../\xe9\x9b\xaa #.ugk\"  \nB\n",
    );
    d.write("c", b"#@import \"sub/../\xe9\x9b\xaa #.ugk\"\nC");
    let a = d.write("a", b"\n#@import \"sub/b\"\n#@import \"c\"\nA");
    let f = Flat::load(&a).unwrap();
    assert_eq!(
        f.bytes(),
        [tail.as_slice(), b"\n   # ordinary\r\n\nB\n\nC\n\n\n\nA"].concat()
    );
    assert_eq!(f.paths().count(), 4);
    let pos = tail.iter().position(|&b| b == 0xab).unwrap() as u16;
    let (p, line, col) = f.location(pos).unwrap();
    assert_eq!(
        (p.file_name().unwrap(), line, col),
        ("雪 #.ugk".as_ref(), 2, 5)
    );
}
#[test]
fn framing_errors_precede_execution_without_general_lexing() {
    let d = Scratch::new();
    let a = d.write("a", b"");
    for text in [
        "#@other",
        "#@import\"a\"",
        "#@import \"\"",
        "#@import \"a\" # no",
        "#@import \"../nonexistent\"",
        "#@import \"/a\"",
        "#@import \"C:a\"",
        "#@import \"https://example/a\"",
        "#@import \"a\\b\"",
        "#@import \"a\tb\"",
        "#@import \"a\"b\"",
        "a\n  #@import \"c\"",
        "#@import \"a\"",
    ] {
        fs::write(&a, text).unwrap();
        assert!(Flat::load(&a).is_err(), "{text}");
    }
    for name in ["missing", "loop", "bom", "lone"] {
        match name {
            "loop" => {
                d.write(name, b"#@import \"a\"");
            }
            "bom" => {
                d.write(name, b"\xef\xbb\xbf# BOM");
            }
            "lone" => {
                d.write(name, b"# x\r");
            }
            _ => {}
        }
        fs::write(&a, format!("#@import \"{name}\"\nx")).unwrap();
        assert!(Flat::load(&a).is_err());
    }
    fs::write(&a, b"# x\ry").unwrap();
    assert_eq!(Flat::load(&a).unwrap().bytes(), b"# x\ry");
    fs::write(&a, b"#@import \"\xff\"").unwrap();
    assert!(Flat::load(&a).is_err());
}
#[test]
fn independent_flat_offsets_and_limits() {
    let d = Scratch::new();
    let dep = d.write("dep.ugk", b"const V=1;");
    let a = d.write("a", b"#@import \"dep.ugk\"\r\nbyte @;\r\n");
    let f = Flat::load(&a).unwrap();
    assert_eq!(f.bytes(), b"const V=1;\n\r\nbyte @;\r\n");
    for (offset, path, line, col) in [
        (10, &dep, 1, 11),
        (11, &a, 1, 19),
        (12, &a, 1, 20),
        (18, &a, 2, 6),
        (22, &a, 3, 1),
    ] {
        assert_eq!(f.location(offset), Some((path.as_path(), line, col)));
    }
    fs::write(&dep, b"changed").unwrap();
    assert_eq!(&f.bytes()[..10], b"const V=1;");
    let direct = Flat::identity(a.clone(), b"xx\r\n\0".to_vec()).unwrap();
    assert_eq!(direct.location(3), Some((a.as_path(), 1, 4)));
    assert_eq!(direct.location(5), Some((a.as_path(), 2, 2)));
    fs::write(&a, vec![b'x'; 65535]).unwrap();
    assert_eq!(
        Flat::load(&a).unwrap().location(65535),
        Some((a.as_path(), 1, 65536))
    );
    fs::write(&a, vec![b'x'; 65536]).unwrap();
    assert!(Flat::load(&a).is_err());
}
fn args(input: &Path, out: &Path) -> Vec<OsString> {
    vec![
        "compile".into(),
        input.into(),
        "--format".into(),
        "prg".into(),
        "-o".into(),
        out.into(),
    ]
}
#[cfg(target_os = "linux")]
#[test]
fn input_alias_is_rejected_before_guest() {
    let d = Scratch::new();
    let dep = d.write("d", b"d");
    let root = d.write("r", b"#@import \"d\"");
    let symlink = d.0.join("sym");
    let hard = d.0.join("hard");
    std::os::unix::fs::symlink(&dep, &symlink).unwrap();
    fs::hard_link(&dep, &hard).unwrap(); // test input identity only; never used to publish
    for output in [&root, &dep, &symlink, &hard] {
        assert!(
            compile(args(&root, output).into_iter(), None)
                .unwrap_err()
                .contains("also an input")
        );
    }
    assert_eq!(fs::read(dep).unwrap(), b"d");
}
#[cfg(target_os = "linux")]
#[test]
fn pipeline_gates_on_real_stop_and_diagnostic_offset_not_cursor() {
    let d = Scratch::new();
    let root = d.write("r", b"#@import \"dep.ugk\"\r\nbyte @;\r\n");
    d.write("dep.ugk", b"const V=1;");
    let out = d.0.join("game.prg");
    let rt = Runtime {
        entry_operand: 0x8104,
        nmi_operand: 0x8143,
        wrapper: 0x8140,
        rti_stub: 0x8161,
        rts_stub: 0x8162,
        irq_stop: 0x8170,
    };
    // A byte-level guest double (test only). Exercises actual run/status/mask/consumption.
    let store = |s: &mut Vec<u8>, a: u16, b: u8| {
        s.extend([0xa9, b, 0x8d, a as u8, (a >> 8) as u8]);
    };
    let reads = [0xad, 0x02, 0x3f].repeat(22);
    let mut good = reads.clone();
    for (addr, bytes) in [
        (0x8103, &[0x20, 0x00, 0x82][..]),
        (0x8142, &[0x20, 0x62, 0x81]),
        (0x8161, &[0x40, 0x60]),
        (0xfffa, &[0x61, 0x81, 0, 0x80, 0x70, 0x81]),
        (0x3f06, &[1, 0x82, 0, 0x82, 0, 0]),
    ] {
        for (i, &b) in bytes.iter().enumerate() {
            store(&mut good, addr + i as u16, b);
        }
    }
    let execute = |bytes: &[u8], limit: bool| {
        let labels = format!(
            "al 004000 .__CODE_LOAD__\nal 004000 .__CODE_RUN__\nal {:06x} .__CODE_SIZE__\nal 004000 .compiler_entry",
            bytes.len()
        );
        let image = Image::from_link(bytes, &labels).unwrap();
        let mut a = args(&root, &out);
        if limit {
            a.extend(["--max-cycles".into(), "1".into()]);
        }
        compile(a.into_iter(), Some((&image, rt)))
    };
    let mut candidate = good.clone();
    store(&mut candidate, 0x3f03, 1);
    let mut wrong = good;
    store(&mut wrong, 0xfffd, 0x81);
    store(&mut wrong, 0x3f03, 1);
    for existing in [false, true] {
        if existing {
            fs::write(&out, b"old").unwrap();
        }
        // A short read from an actual source iterator is a host transport failure, not EOF.
        let labels = "al 004000 .__CODE_LOAD__\nal 004000 .__CODE_RUN__\nal 000003 .__CODE_SIZE__\nal 004000 .compiler_entry";
        let image = Image::from_link(&[0xad, 2, 0x3f], labels).unwrap();
        let broken = [Err(std::io::Error::other("input fault"))].into_iter();
        let flat = Flat::load(&root).unwrap();
        let error =
            crate::host::finish(&flat, &out, rt, crate::run(&image, broken, None)).unwrap_err();
        assert!(error.contains("host error: Transport"));
        for (trial, limit, msg) in [
            (&candidate[..], true, "Timeout"),
            (&wrong, false, "inconsistent PRG"),
            (&candidate[3..], false, "UnconsumedSource"),
            (
                &[0xa9, 10, 0x8d, 3, 0x3f],
                false,
                "compiler internal error 0A",
            ),
        ] {
            assert!(execute(trial, limit).unwrap_err().contains(msg));
        }
        for code in (2..=9).chain([11]) {
            let mut diag = reads.clone();
            store(&mut diag, 0x3f04, 18);
            store(&mut diag, 0x3f05, 0);
            store(&mut diag, 0x3f03, code);
            let e = execute(&diag, false).unwrap_err();
            assert!(e.contains(&format!("compiler error {code:02X}")));
            assert!(e.contains("r:2:6 (flat byte 18)"));
        }
        if existing {
            assert_eq!(fs::read(&out).unwrap(), b"old");
        } else {
            assert!(!out.exists());
        }
    }
    execute(&candidate, false).unwrap();
    let bytes = fs::read(out).unwrap();
    assert_eq!(bytes.len(), 32768);
    assert_eq!(&bytes[0x7ffa..], &[0x61, 0x81, 0, 0x80, 0x70, 0x81]);
}
