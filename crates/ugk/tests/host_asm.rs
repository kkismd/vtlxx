// Every case executes bytes assembled and linked by the external tools; absence is a failure.
use std::{
    fs, io,
    num::NonZeroU64,
    path::PathBuf,
    process::Command,
    sync::atomic::{AtomicUsize, Ordering},
};
use ugk::{Fault, Image, Stop, Terminal, run};

static SEQ: AtomicUsize = AtomicUsize::new(0);
struct Temp(PathBuf);
impl Temp {
    fn new() -> Self {
        let dir = std::env::temp_dir().join(format!(
            "ugk-{}-{}",
            std::process::id(),
            SEQ.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&dir).unwrap();
        Self(dir)
    }
}
impl Drop for Temp {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}
#[derive(Debug)]
struct Linked(Vec<u8>, String);
impl Linked {
    fn image(&self) -> Image<'_> {
        Image::from_link(&self.0, &self.1).unwrap()
    }
    fn run(&self, input: &[u8], max: Option<u64>) -> Result<Stop, Fault> {
        run(
            &self.image(),
            input.iter().copied().map(Ok),
            max.map(|n| NonZeroU64::new(n).unwrap()),
        )
    }
}
const HEADER: &str =
    ".setcpu \"6502\"\n.segment \"CODE\"\n.export compiler_entry\ncompiler_entry:\n";
fn link(source: &str) -> Result<Linked, String> {
    link_cfg(source, "compiler.cfg")
}
fn link_cfg(source: &str, cfg: &str) -> Result<Linked, String> {
    let config = format!("{}/asm/{cfg}", env!("CARGO_MANIFEST_DIR"));
    let p = Temp::new();
    fs::write(p.0.join("f.s"), source).unwrap();
    for (tool, args) in [
        (
            "ca65",
            vec![
                "--cpu",
                "6502",
                "-I",
                concat!(env!("CARGO_MANIFEST_DIR"), "/asm"),
                "-I",
                concat!(env!("CARGO_MANIFEST_DIR"), "/tests/asm"),
                "f.s",
                "-o",
                "f.o",
            ],
        ),
        (
            "ld65",
            vec![
                "-C", &config, "f.o", "-o", "f.bin", "-Ln", "f.lbl", "-m", "f.map",
            ],
        ),
    ] {
        let out = Command::new(tool)
            .args(args)
            .current_dir(&p.0)
            .output()
            .expect("ca65/ld65 required");
        if !out.status.success() {
            return Err(format!("{tool}: {}", String::from_utf8_lossy(&out.stderr)));
        }
    }
    Ok(Linked(
        fs::read(p.0.join("f.bin")).unwrap(),
        fs::read_to_string(p.0.join("f.lbl")).unwrap(),
    ))
}
fn guest(body: &str) -> Linked {
    link(&format!("{HEADER}{body}\n")).unwrap()
}
fn signal(code: u8) -> String {
    format!("lda #${code:02x}\nsta $3f03\nsta $8000\n")
}
fn store(addr: u16, value: u8) -> String {
    format!("lda #${value:02x}\nsta ${addr:04x}\n")
}
fn generated(skip: Option<usize>, end: u16, entry: u16, nmi: u16) -> String {
    let mut s = String::new();
    for (i, b) in [end, entry, nmi]
        .into_iter()
        .flat_map(u16::to_le_bytes)
        .enumerate()
    {
        if Some(i) != skip {
            s += &store(0x3f06 + i as u16, b);
        }
    }
    s + &signal(1)
}

#[test]
fn terminal_store_cycle_boundaries_and_no_post_store() {
    let g = link(include_str!("asm/stop.s")).unwrap();
    assert_eq!(
        &g.0,
        [
            0x78, 0xd8, 0xa2, 0xff, 0x9a, 0xa9, 10, 0x8d, 3, 0x3f, 0x8d, 0, 0x80
        ]
        .as_slice()
    );
    for limit in [None, Some(14), Some(15)] {
        let r = g.run(&[], limit).unwrap();
        assert!(r.prg_snapshot().iter().all(|&b| b == 0));
        assert_eq!(
            (r.terminal, r.pc, r.sp, r.cycles),
            (Terminal::Internal, 0x400a, 0xff, 14)
        );
    }
    for n in [1, 10, 13] {
        assert_eq!(g.run(&[], Some(n)).unwrap_err(), Fault::Timeout);
    }
    let g = guest(&generated(None, 0x8201, 0x8200, 0));
    // Seven LDA immediate + STA absolute pairs, not including the post-terminal write.
    for n in [42, 43] {
        let r = g.run(&[], Some(n)).unwrap();
        assert_eq!(r.prg_snapshot().len(), 32768);
        assert!(r.prg_snapshot().iter().all(|b| *b == 0));
        assert_eq!(
            r.terminal,
            Terminal::Generated {
                user_end: 0x8201,
                entry: 0x8200,
                nmi: 0
            }
        );
        assert_eq!(r.cycles, 42);
    }
    assert_eq!(g.run(&[], Some(41)).unwrap_err(), Fault::Timeout);
}

#[test]
fn success_requires_every_metadata_byte_valid_ranges_and_exact_consumption() {
    for i in 0..6 {
        let g = guest(&generated(Some(i), 0x8300, 0x8200, 0));
        assert_eq!(g.run(&[], None).unwrap_err(), Fault::MissingFields);
    }
    for (end, entry, nmi) in [
        (0x81ff, 0x8200, 0),
        (0xfffb, 0x8200, 0),
        (0x8200, 0x8200, 0),
        (0x8300, 0x81ff, 0),
        (0xfffa, 0xfffa, 0),
        (0x8300, 0x8200, 0x81ff),
        (0x8300, 0x8200, 0x8300),
    ] {
        assert_eq!(
            guest(&generated(None, end, entry, nmi))
                .run(&[], None)
                .unwrap_err(),
            Fault::BadMetadata
        );
    }
    let g = guest(&generated(None, 0xfffa, 0x8200, 0xfff9));
    assert!(g.run(&[], None).is_ok());
    assert_eq!(g.run(&[0], None).unwrap_err(), Fault::UnconsumedSource);
}

#[test]
fn input_length_bytes_and_independent_cursor_do_not_wrap() {
    // Assembly counts DOWN from immutable LE length; host separately counts actual port reads UP.
    let body = "lda $3f00\nsta $00\nsta $8001\nlda $3f01\nsta $01\nsta $8002\nloop: lda $00\nora $01\nbeq done\nlda $3f02\nsta $8000\nlda $00\nbne low\ndec $01\nlow: dec $00\njmp loop\ndone:\n";
    let g = guest(&format!("{body}{}", generated(None, 0x8201, 0x8200, 0)));
    for data in [vec![], vec![0], vec![255], vec![0, 255], {
        let mut v = vec![1; 65535];
        v[65534] = 0xc3;
        v
    }] {
        let len = data.len();
        let r = g.run(&data, None).unwrap();
        assert_eq!(r.consumed, len);
        assert_eq!(
            &r.prg_snapshot()[..3],
            &[
                data.last().copied().unwrap_or(0),
                len as u8,
                (len >> 8) as u8
            ]
        );
    }
    assert_eq!(
        g.run(&vec![0; 65536], None).unwrap_err(),
        Fault::SourceTooLong
    );
    let bad = guest(&format!("{body}lda $3f02\n{}", signal(10)));
    assert_eq!(
        bad.run(&vec![255; 65535], None).unwrap_err(),
        Fault::Overread
    );
    let source = [Ok(0), Err(io::Error::other("broken source")), Ok(255)].into_iter();
    assert_eq!(run(&g.image(), source, None).unwrap_err(), Fault::Transport);
}

#[test]
fn diagnostic_positions_use_explicit_bytes_and_allow_eof() {
    for code in (2..=9).chain([11]) {
        let g = guest(&(store(0x3f04, 0xff) + &store(0x3f05, 0xff) + &signal(code)));
        let r = g.run(&vec![0; 65535], None).unwrap();
        assert_eq!(
            r.terminal,
            Terminal::Diagnostic {
                code,
                offset: 65535
            }
        );
        assert_eq!(r.consumed, 0);
        assert_eq!(g.run(&[], None).unwrap_err(), Fault::BadMetadata);
    }
    for address in [0x3f04, 0x3f05] {
        let g = guest(&(store(address, 0) + &signal(2)));
        assert_eq!(g.run(&[], None).unwrap_err(), Fault::MissingFields);
    }
    for code in [0, 12, 255] {
        assert_eq!(
            guest(&signal(code)).run(&[], None).unwrap_err(),
            Fault::BadStatus(code)
        );
    }
}

#[test]
fn direction_errors_fault_before_any_later_notification() {
    for address in (0x3f03..=0x3f0c).chain([0x3fff]) {
        let g = guest(&format!("lda ${address:04x}\n{}", signal(10)));
        assert_eq!(g.run(&[], None).unwrap_err(), Fault::Read(address));
    }
    for address in [0x3f00, 0x3f01, 0x3f02, 0x3f0c, 0x3fff, 0x4000, 0x7fff] {
        assert_eq!(
            guest(&(store(address, 1) + &signal(10)))
                .run(&[], None)
                .unwrap_err(),
            Fault::Write(address)
        );
    }
    assert_eq!(
        guest(&format!("lda $3f02\n{}", signal(10)))
            .run(&[], None)
            .unwrap_err(),
        Fault::Overread
    );
}

#[test]
fn bad_control_flow_and_absent_terminal_do_not_succeed() {
    for (body, e) in [
        ("brk", Fault::Break),
        (".byte $02", Fault::Halted),
        (".byte $eb,$00", Fault::BadOpcode(0xeb)),
        ("jmp $8000", Fault::OutsideImage(0x8000)),
        ("jmp $0000", Fault::OutsideImage(0)),
        ("nop", Fault::OutsideImage(0x4001)),
        (".byte $ad,$ff", Fault::OutsideImage(0x4000)),
    ] {
        assert_eq!(guest(body).run(&[], None).unwrap_err(), e);
    }
    assert_eq!(
        guest("loop: jmp loop").run(&[], Some(30)).unwrap_err(),
        Fault::Timeout
    );
}

#[test]
fn link_and_host_check_exact_image_and_symbols() {
    let g = guest(".res $4000,$ea");
    assert_eq!(g.0.len(), 16384);
    assert!(Image::from_link(&g.0, &g.1).is_ok());
    assert!(
        link(&format!("{HEADER}.res $4001,$ea\n"))
            .unwrap_err()
            .contains("ld65")
    );
    for bytes in [vec![], vec![0; 16383], vec![0; 16385]] {
        assert!(matches!(Image::from_link(&bytes, &g.1), Err(Fault::Image)));
    }
    for label in [
        ".__CODE_LOAD__",
        ".__CODE_SIZE__",
        ".__CODE_RUN__",
        ".compiler_entry",
    ] {
        let bad =
            g.1.lines()
                .map(|line| {
                    if line.ends_with(label) {
                        format!("al 004001 {label}")
                    } else {
                        line.into()
                    }
                })
                .collect::<Vec<_>>()
                .join("\n");
        assert!(matches!(Image::from_link(&g.0, &bad), Err(Fault::Image)));
    }
}

#[test]
fn fresh_cpu_and_private_memory_each_session() {
    let g = guest(&format!(
        "lda $8000\nsta $8001\nlda $0200\nsta $8002\nlda $00\nsta $8003\nlda $3f02\nsta $8000\nsta $00\nsta $0200\n{}",
        generated(None, 0x8300, 0x8200, 0)
    ));
    for data in [0xa5, 0x5a] {
        let r = g.run(&[data], None).unwrap();
        assert_eq!(&r.prg_snapshot()[..4], &[data, 0, 0, 0]);
        assert_eq!(r.consumed, 1);
    }
    // A previous success must not supply missing zero-valued fields to another execution.
    assert_eq!(
        guest(&generated(Some(5), 0x8300, 0x8200, 0))
            .run(&[], None)
            .unwrap_err(),
        Fault::MissingFields
    );
}

#[test]
fn real_cli_never_publishes_fixture() {
    let p = Temp::new();
    fs::write(p.0.join("a.ugk"), b"").unwrap();
    for existing in [false, true] {
        let out = p.0.join("out.prg");
        if existing {
            fs::write(&out, b"previous").unwrap();
        }
        let c = Command::new(env!("CARGO_BIN_EXE_ugk6502"))
            .args(["compile", "a.ugk", "--format", "prg", "-o", "out.prg"])
            .current_dir(&p.0)
            .output()
            .unwrap();
        assert!(!c.status.success());
        assert!(String::from_utf8_lossy(&c.stderr).contains("compiler error 03 (name)"));
        if existing {
            assert_eq!(fs::read(out).unwrap(), b"previous")
        } else {
            assert!(!out.exists())
        }
    }
}

#[test]
fn cli_preflight_errors_are_not_guest_or_unimplemented_errors() {
    let d = Temp::new();
    fs::write(d.0.join("s"), b"").unwrap();
    let out = d.0.join("out");
    fs::write(&out, b"unchanged").unwrap();
    for (command, message) in [
        ("compile s -o out", "explicit --format"),
        ("compile s --format ines -o out", "--format requires"),
        (
            "compile s --format prg -o out --chr-bin foo",
            "unsupported option",
        ),
        (
            "compile s --format prg -o out --mirroring vertical",
            "unsupported option",
        ),
        (
            "compile s --format prg -o out --max-cycles 0",
            "positive integer",
        ),
        (
            "compile s --format prg -o out --max-cycles -2",
            "positive integer",
        ),
        ("compile s --format prg -o s", "also an input"),
        ("compile absent --format prg -o out", "absent"),
        (
            "compile s --format prg -o out --max-cycles 1",
            "host error: Timeout",
        ),
    ] {
        let r = Command::new(env!("CARGO_BIN_EXE_ugk6502"))
            .current_dir(&d.0)
            .args(command.split_ascii_whitespace())
            .output()
            .unwrap();
        assert!(!r.status.success());
        let e = String::from_utf8(r.stderr).unwrap();
        assert!(e.contains(message), "{e}");
        assert_eq!(fs::read(&out).unwrap(), b"unchanged");
    }
    fs::write(d.0.join("s"), b"x\n#@import \"other\"").unwrap();
    let r = Command::new(env!("CARGO_BIN_EXE_ugk6502"))
        .current_dir(&d.0)
        .args(["compile", "s", "--format", "prg", "-o", "out"])
        .output()
        .unwrap();
    assert!(!r.status.success());
    assert!(
        String::from_utf8(r.stderr)
            .unwrap()
            .contains("host directive")
    );
    assert_eq!(fs::read(out).unwrap(), b"unchanged");
}

#[path = "asm/front_cases.rs"]
mod front;

#[path = "asm/product_cases.rs"]
mod product;
