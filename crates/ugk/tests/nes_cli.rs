//! Black-box product CLI, independent cartridge fixtures (not the production packager).
#![cfg(target_os = "linux")]
use std::{
    ffi::{OsStr, OsString},
    fs,
    path::PathBuf,
    process::{Command, Output},
    sync::atomic::{AtomicUsize, Ordering},
};
const V: [u8; 16] = [0x4e, 0x45, 0x53, 0x1a, 2, 1, 1, 8, 0, 0, 0, 0, 0, 0, 0, 0];
const H: [u8; 16] = [0x4e, 0x45, 0x53, 0x1a, 2, 1, 0, 8, 0, 0, 0, 0, 0, 0, 0, 0];
const SRC: &str = "proc main() {} entry main;";
struct Dir(PathBuf);
impl Dir {
    fn new() -> Self {
        static SEQ: AtomicUsize = AtomicUsize::new(0);
        let d = std::env::temp_dir().join(format!(
            "ugk-nes-{}-{}",
            std::process::id(),
            SEQ.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&d).unwrap();
        Self(d)
    }
    fn cmd(&self, a: impl IntoIterator<Item = impl AsRef<OsStr>>) -> Output {
        Command::new(env!("CARGO_BIN_EXE_ugk6502"))
            .current_dir(&self.0)
            .arg("compile")
            .args(a)
            .output()
            .unwrap()
    }
    fn build(&self, s: &str, f: &str, out: &str, opts: &[&str]) -> Vec<u8> {
        let r = self.cmd(
            [s, "-o", out, "--format", f]
                .into_iter()
                .chain(opts.iter().copied()),
        );
        assert!(r.status.success(), "{}", String::from_utf8_lossy(&r.stderr));
        fs::read(self.0.join(out)).unwrap()
    }
    fn write(&self, p: &str, b: impl AsRef<[u8]>) {
        fs::write(self.0.join(p), b).unwrap()
    }
}
impl Drop for Dir {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}
fn valid(rom: &[u8], header: &[u8; 16], prg: &[u8], chr: &[u8]) -> bool {
    rom.len() == 40976 && &rom[..16] == header && &rom[16..32784] == prg && &rom[32784..] == chr
}
#[test]
fn product_examples_import_and_fixed_nrom_layout() {
    let d = Dir::new();
    d.write("ug02", include_bytes!("../examples/ug02.ugk"));
    d.write("ug03", include_bytes!("../examples/ug03.ugk"));
    d.write("mod", "proc foo() {}");
    d.write(
        "game",
        "#@import \"mod\"\nproc main() { call foo; } entry main;",
    );
    let binary: Vec<u8> = (0..8192).map(|i| (i * 37 + i / 256) as u8).collect();
    d.write("asset", &binary);
    for s in ["ug02", "ug03", "game"] {
        let prg = d.build(s, "prg", "raw.nes", &[]);
        let zero = d.build(s, "nes", "rom.prg", &[]);
        assert!(valid(&zero, &V, &prg, &[0; 8192]));
        assert_eq!(&zero[32778..32784], &prg[32762..]);
        assert_eq!(
            zero,
            d.build(s, "nes", "rom.prg", &["--mirroring", "vertical"])
        );
        let rom = d.build(s, "nes", "out", &["--chr-bin", "asset"]);
        assert!(valid(&rom, &V, &prg, &binary));
        let h = d.build(
            s,
            "nes",
            "out",
            &["--chr-bin", "asset", "--mirroring", "horizontal"],
        );
        assert!(valid(&h, &H, &prg, &binary));
        for index in [6, 7, 16, 32783, 32784, 40975] {
            let mut bad = rom.clone();
            bad[index] ^= 1;
            assert!(!valid(&bad, &V, &prg, &binary), "byte {index}");
        }
        let mut shifted = rom.clone();
        shifted[16..].rotate_left(1);
        assert!(!valid(&shifted, &V, &prg, &binary));
    }
}
#[test]
fn independent_tile_hex_bin_and_empty_chr() {
    let d = Dir::new();
    d.write("s", SRC);
    let prg = d.build("s", "prg", "raw", &[]);
    let mut chr = [0; 8192];
    let mut t = String::new();
    let mut h = String::new();
    for pos in [0, 255, 256, 511] {
        t += &format!(
            "tile {pos}\n123.....\n.......3\n1......2\n..3.....\n....2...\n...1....\n......3.\n........\n"
        );
        h += &format!("hex {pos}\nA0 01 80 20 00 10 02 00\n60 01 01 20 08 00 02 00\n");
        chr[pos * 16..pos * 16 + 16].copy_from_slice(&[
            0xa0, 1, 0x80, 0x20, 0, 0x10, 2, 0, 0x60, 1, 1, 0x20, 8, 0, 2, 0,
        ]);
    }
    d.write("t", t);
    d.write("h", h);
    d.write("b", chr);
    std::os::unix::fs::symlink("b", d.0.join("link")).unwrap();
    for (op, p) in [
        ("--chr-bin", "b"),
        ("--chr-bin", "link"),
        ("--chr-text", "h"),
        ("--chr-text", "t"),
    ] {
        let bytes = d.build("s", "nes", "rom", &[op, p]);
        assert!(valid(&bytes, &V, &prg, &chr));
        let mut wrong = bytes.clone();
        wrong[32784..32800].rotate_left(8);
        assert!(!valid(&wrong, &V, &prg, &chr));
    }
    for text in ["", "# comment only\r\n"] {
        d.write("t", text);
        assert!(valid(
            &d.build("s", "nes", "rom", &["--chr-text", "t"]),
            &V,
            &prg,
            &[0; 8192]
        ));
    }
}
#[test]
fn preflight_host_errors_keep_old_and_absent_files() {
    let d = Dir::new();
    d.write("good", SRC);
    d.write("bad", "proc ?");
    d.write("short", [1; 8191]);
    d.write("long", [1; 8193]);
    d.write("text", "# ok\nhex 1\nnot hex\n");
    for old in [false, true] {
        if old {
            d.write("out", b"old");
        }
        for src in ["good", "bad"] {
            for (op, p, why) in [
                ("--chr-bin", "short", "shorter"),
                ("--chr-bin", "long", "longer"),
                ("--chr-bin", ".", "regular file"),
                ("--chr-text", "missing", "missing"),
                ("--chr-text", "text", "text:3:"),
            ] {
                let r = d.cmd([src, op, p, "-o", "out", "--format", "nes"]);
                let e = String::from_utf8(r.stderr).unwrap();
                assert!(
                    !r.status.success()
                        && e.contains("host error:")
                        && e.contains(why)
                        && e.contains(p),
                    "{e}"
                );
            }
        }
        for bad in [
            "--format NES",
            "--format nes --format nes",
            "--format nes --chr-bin good --chr-text bad",
            "--format nes --chr-text good --chr-text bad",
            "--format nes --mirroring vertical --mirroring vertical",
            "--format nes --mirroring Vertical",
            "--format nes --chr-bin --max-cycles 1",
            "--format nes --chr-text",
            "--format nes --mirroring --chr-text good",
            "--format prg --chr-bin good",
            "--format prg --chr-text good",
            "--format prg --mirroring vertical",
            "--format nes --max-cycles +1",
            "--format nes --max-cycles 0",
            "--format nes --max-cycles -1",
            "--format nes --max-cycles 18446744073709551616",
            "--format nes --max-cycles x",
            "--format nes --max-cycles 1 --max-cycles 2",
            "--format nes --unknown",
        ] {
            let r = d.cmd(
                ["good", "-o", "out"]
                    .into_iter()
                    .chain(bad.split_ascii_whitespace()),
            );
            assert!(
                !r.status.success() && String::from_utf8_lossy(&r.stderr).contains("host error:"),
                "{bad}"
            );
        }
        if old {
            assert_eq!(fs::read(d.0.join("out")).unwrap(), b"old");
        } else {
            assert!(!d.0.join("out").exists());
        }
        assert_eq!(fs::read_dir(&d.0).unwrap().count(), 5 + usize::from(old));
    }
}
#[test]
fn source_import_and_chr_are_never_overwritten() {
    let d = Dir::new();
    d.write("s", "#@import \"dep\"\nproc main() {} entry main;");
    d.write("dep", "# shared input");
    d.write("chr", b"# CHR");
    fs::create_dir(d.0.join("dir")).unwrap();
    // Input/input alias is legal: dep is both a source comment and comment-only text CHR.
    d.build("s", "nes", "ok", &["--chr-text", "dep"]);
    for name in ["s", "dep", "chr"] {
        let expected = fs::read(d.0.join(name)).unwrap();
        let symlink = format!("{name}-sym");
        let hard = format!("{name}-hard");
        std::os::unix::fs::symlink(name, d.0.join(&symlink)).unwrap();
        fs::hard_link(d.0.join(name), d.0.join(&hard)).unwrap();
        for path in [name.to_string(), format!("dir/../{name}"), symlink, hard] {
            let r = d.cmd(["s", "-o", &path, "--format", "nes", "--chr-text", "chr"]);
            assert!(
                !r.status.success() && String::from_utf8_lossy(&r.stderr).contains("also an input")
            );
            assert_eq!(fs::read(d.0.join(path)).unwrap(), expected);
        }
    }
    std::os::unix::fs::symlink("absent", d.0.join("dangling")).unwrap();
    for p in ["dir", "dangling", "absent/out"] {
        assert!(!d.cmd(["s", "-o", p, "--format", "nes"]).status.success());
    }
    use std::os::unix::ffi::OsStringExt;
    let p = OsString::from_vec(vec![0xff, b'C']);
    fs::write(d.0.join(&p), [0; 8192]).unwrap();
    let a = ["s", "--format", "nes", "-o", "ok", "--chr-bin"].map(OsString::from);
    assert!(d.cmd(a.into_iter().chain([p])).status.success());
}
#[test]
fn exact_guest_cycle_boundary_is_format_independent() {
    let d = Dir::new();
    d.write("s", SRC);
    // Determine the smallest successful cycle limit independently, via the raw product CLI.
    let limit = |fmt: &str, c: u64| {
        d.cmd([
            "s",
            "--format",
            fmt,
            "-o",
            "out",
            "--max-cycles",
            &c.to_string(),
        ])
    };
    let mut high = 1u64;
    while !limit("prg", high).status.success() {
        high = high.checked_mul(2).unwrap();
    }
    let mut low = high / 2;
    while high - low > 1 {
        let mid = low + (high - low) / 2;
        if limit("prg", mid).status.success() {
            high = mid;
        } else {
            low = mid;
        }
    }
    println!("CLI compile terminal C={high} cycles for {SRC}");
    for format in ["prg", "nes"] {
        let reference = d.build("s", format, "unlimited", &[]);
        d.write("out", "preserve");
        let r = limit(format, high - 1);
        assert!(
            !r.status.success()
                && String::from_utf8_lossy(&r.stderr).contains("host error: Timeout")
        );
        assert_eq!(fs::read(d.0.join("out")).unwrap(), b"preserve");
        for c in [high, high + 1] {
            assert!(limit(format, c).status.success());
            assert_eq!(fs::read(d.0.join("out")).unwrap(), reference);
        }
    }
}

#[path = "nes_cli/nmi.rs"]
mod nmi;
