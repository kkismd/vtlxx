use super::{SIZE, binary, text};
use crate::host_tests::Scratch;
use std::{fs, path::Path};

const TILE: &str = "123.....\n.......3\n1......2\n..3.....\n....2...\n...1....\n......3.\n........";
const HEX: &str = "a0 01 80 20 00 10 02 00\n60 01 01 20 08 00 02 00";
const BYTES: [u8; 16] = [
    0xa0, 1, 0x80, 0x20, 0, 0x10, 2, 0, 0x60, 1, 1, 0x20, 8, 0, 2, 0,
];

#[test]
fn single_tile_hex_and_binary_match_fixed_planes_at_table_edges() {
    let d = Scratch::new();
    let p = d.0.join("any.extension");
    for (position, offset) in [("0", 0), ("$fF", 4080), ("00256", 4096), ("$1ff", 8176)] {
        let mut expected = [0; SIZE];
        expected[offset..offset + 16].copy_from_slice(&BYTES);
        for (kind, rows) in [("tile", TILE), ("hex", HEX)] {
            let input = format!(
                " \t# 日本語\r\n\t\r\n {kind}\t {position}\t \r\n \t{}  ",
                rows.replace('\n', "\t \r\n \t")
            );
            fs::write(&p, &input).unwrap();
            assert_eq!(text(&p).unwrap(), expected);
            assert_eq!(fs::read(&p).unwrap(), input.as_bytes());
        }
        fs::write(&p, expected).unwrap();
        assert_eq!(binary(&p).unwrap(), expected);
    }
}
#[test]
fn mixed_order_zero_fill_and_empty_input() {
    let d = Scratch::new();
    let p = d.0.join("tiles");
    let mut expected = [0; SIZE];
    expected[8176..].fill(0xff);
    expected[4096..4112].copy_from_slice(&BYTES);
    expected[0] = 0x80;
    expected[4088] = 0x01;
    let input = format!(
        "hex 511\n{}\n{}\n# tiles in any order\ntile 255\n\t.......2 \n{}hex 0\n80\t00 00 00 00 00 00 00\n00 00 00 00 00 00 00 00\n\ntile 256\n{TILE}\n",
        "FF ".repeat(8),
        "fF ".repeat(8),
        "........\n".repeat(7)
    );
    fs::write(&p, input).unwrap();
    assert_eq!(text(&p).unwrap(), expected);
    for empty in ["", "\t ", "\r\n\t# タイル\n #2", "\n"] {
        fs::write(&p, empty).unwrap();
        assert_eq!(text(&p).unwrap(), [0; SIZE]);
    }
}
fn invalid(p: &Path, bytes: &[u8], line: usize, reason: &str) {
    fs::write(p, bytes).unwrap();
    let e = text(p).unwrap_err();
    assert!(
        e.starts_with(&format!("{}:{line}: ", p.display())) && e.contains(reason),
        "{bytes:?}: {e}"
    );
    assert_eq!(fs::read(p).unwrap(), bytes);
}
#[test]
fn header_position_and_physical_line_errors() {
    let d = Scratch::new();
    let p = d.0.join("malformed.chrtxt");
    for (bad, reason) in [
        ("TILE 1", "header"),
        ("Tile 0", "header"),
        ("hex", "missing"),
        ("tile 1 # hi", "extra"),
        ("tile 2 3", "extra"),
        ("hex $", "invalid"),
        ("hex -0", "invalid"),
        ("hex +0", "invalid"),
        ("hex $+2", "invalid"),
        ("hex F0", "invalid"),
        ("hex 0x0", "invalid"),
        ("hex 512", "exceeds"),
        ("tile $200", "exceeds"),
        ("tile 184467440737095516160", "exceeds"),
        ("tile３", "header"),
        ("tile\u{a0}1", "header"),
        ("tile\u{b}1", "header"),
    ] {
        invalid(&p, format!("#\r\n\t\n{bad}").as_bytes(), 3, reason);
    }
    for (bad, reason) in [
        (b"# hi\r".as_slice(), "bare CR"),
        (b"#\rX\r\n", "bare CR"),
        (b"#\0\n", "NUL"),
        (b"#\xff\n", "UTF-8"),
        (b"\xef\xbb\xbf#\n", "BOM"),
    ] {
        invalid(&p, bad, 1, reason);
    }
}
#[test]
fn record_bodies_have_exact_lengths_and_do_not_skip_lines() {
    let d = Scratch::new();
    let p = d.0.join("malformed.chrtxt");
    for (row, reason) in [
        (".......", "eight pixels"),
        (".........", "eight pixels"),
        (".... ....", "eight pixels"),
        ("00000000", "invalid pixel"),
        (".......4", "invalid pixel"),
        (".... ..1", "invalid pixel"),
        ("...é...", "invalid pixel"),
        ("........ #x", "eight pixels"),
        ("# remark", "invalid pixel"),
        ("tile 2", "eight pixels"),
        ("   ", "eight pixels"),
    ] {
        invalid(
            &p,
            format!("tile 1\n........\n{row}\n").as_bytes(),
            3,
            reason,
        );
    }
    for row in [
        "00 00 00 00 00 00 00 0",
        "00 00 00 00 00 00 00 000",
        "00 00 00 00 00 00 00 $ff",
        "00 00 00 00 00 00 00 gF",
        "00 00 00 00 00 00 00 +0",
        "hex 8",
        "# comment",
    ] {
        invalid(
            &p,
            format!("hex 0\n{row}\n").as_bytes(),
            2,
            "two hex digits",
        );
    }
    for (row, reason) in [
        ("00 00 00 00 00 00 00", "eight hex bytes"),
        ("00 00 00 00 00 00 00 00 00", "extra hex byte"),
        ("00 00 00 00 00 00 00 00 #", "extra hex byte"),
        ("", "eight hex bytes"),
    ] {
        invalid(&p, format!("hex 1\n{row}\n").as_bytes(), 2, reason);
    }
    let prefix = format!("tile 2\n{TILE}\nhex 8\n");
    invalid(
        &p,
        format!("{prefix}00 00 00 00 00 00 00 00").as_bytes(),
        12,
        "found EOF",
    );
    invalid(
        &p,
        format!("tile 0\n{}", "........\n".repeat(7)).as_bytes(),
        9,
        "found EOF",
    );
    invalid(
        &p,
        format!("tile 0\n{TILE}\n........\n").as_bytes(),
        10,
        "header",
    );
    invalid(
        &p,
        format!("hex 0\n{HEX}\n00 00 00 00 00 00 00 00\n").as_bytes(),
        4,
        "header",
    );
}
#[test]
fn duplicate_index_between_records_is_not_an_overlay() {
    let d = Scratch::new();
    let p = d.0.join("duplicates");
    for (kind, rows, line) in [("hex", HEX, 4), ("tile", TILE, 10)] {
        for next in ["tile", "hex"] {
            invalid(
                &p,
                format!("{kind} $100\n{rows}\n{next} 256\n").as_bytes(),
                line,
                "duplicate tile position 256",
            );
        }
    }
}
#[test]
fn exact_binary_and_io_errors_stay_host_errors() {
    let d = Scratch::new();
    let p = d.0.join("asset");
    for path in [&p, &d.0] {
        assert!(
            binary(path)
                .unwrap_err()
                .contains(&path.display().to_string())
        );
        assert!(
            text(path)
                .unwrap_err()
                .contains(&path.display().to_string())
        );
    }
    for (n, reason) in [(8191, "shorter"), (8193, "longer")] {
        fs::write(&p, vec![0xff; n]).unwrap();
        let msg = binary(&p).unwrap_err();
        assert!(msg.contains(reason) && msg.contains(&p.display().to_string()));
    }
    let bytes = std::array::from_fn(|i| i as u8);
    fs::write(&p, bytes).unwrap();
    assert_eq!(binary(&p).unwrap(), bytes);
}
