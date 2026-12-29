use super::*;

// No source-language parser here: expected traces are explicit independent examples.
fn fixture(mode: u8, paint: u8) -> Linked {
    link(&format!("mode={mode}\npaint={paint}\n.include \"front.s\"")).unwrap()
}
fn ok(g: &Linked, source: &[u8]) -> Stop {
    let r = g.run(source, None).unwrap();
    assert_eq!(
        r.terminal,
        Terminal::Internal,
        "input length {}",
        source.len()
    );
    assert_eq!(r.prg_snapshot()[0], 0xc7);
    assert_eq!(r.consumed, source.len());
    r
}
fn fail(g: &Linked, s: &[u8], code: u8, offset: usize) {
    let r = g.run(s, None).unwrap();
    assert_eq!(
        r.terminal,
        Terminal::Diagnostic {
            code,
            offset: offset as u16
        },
        "input length {}",
        s.len()
    );
    assert_ne!(r.prg_snapshot()[0], 0xc7);
}
fn trace(g: &Linked, s: &[u8], expected: &[(usize, u8, &[u8])]) {
    let r = ok(g, s);
    let mut bytes = Vec::new();
    for &(at, id, payload) in expected
        .iter()
        .chain(std::iter::once(&(s.len(), 0, &[][..])))
    {
        bytes.push(id);
        bytes.extend_from_slice(&(at as u16).to_le_bytes());
        bytes.extend_from_slice(payload);
    }
    assert_eq!(
        &r.prg_snapshot()[16..16 + bytes.len()],
        bytes,
        "{}",
        s_utf8(s)
    );
}
fn s_utf8(s: &[u8]) -> String {
    String::from_utf8_lossy(s).into_owned()
}

#[test]
fn front_tokens_are_streamed_at_raw_offsets() {
    let g = fixture(0, 0);
    let keywords=b"A X Y byte word zp oam const rom mmio read write readwrite proc nmi entry in out clobber using call return if else while do widen lo hi wait_frame";

    for (i, word) in keywords.split(|&b| b == b' ').enumerate() {
        trace(&g, word, &[(0, 0xa0 + i as u8, &[])]);
        let mut ordinary = word.to_vec();
        ordinary.push(b'0');
        let mut expect = vec![ordinary.len() as u8];
        expect.extend_from_slice(&ordinary);
        trace(&g, &ordinary, &[(0, 1, &expect)]);
    }

    trace(
        &g,
        b" Foo Foo1 foo _x",
        &[
            (1, 1, b"\x03Foo"),
            (5, 1, b"\x04Foo1"),
            (10, 1, b"\x03foo"),
            (14, 1, b"\x02_x"),
        ],
    );
    trace(
        &g,
        b"\t#$\xff\r\n<+><+ ><<= <= >= == != ++ -- >> - <!=",
        &[
            (6, 0x88, &[]),
            (9, b'<', &[]),
            (10, b'+', &[]),
            (12, b'>', &[]),
            (13, 0x86, &[]),
            (15, b'=', &[]),
            (17, 0x82, &[]),
            (20, 0x83, &[]),
            (23, 0x80, &[]),
            (26, 0x81, &[]),
            (29, 0x84, &[]),
            (32, 0x85, &[]),
            (35, 0x87, &[]),
            (38, b'-', &[]),
            (40, b'<', &[]),
            (41, 0x81, &[]),
        ],
    );
    trace(&g, b"<+", &[(0, b'<', &[]), (1, b'+', &[])]);
    trace(
        &g,
        b"<+#x\n>",
        &[(0, b'<', &[]), (1, b'+', &[]), (5, b'>', &[])],
    );
    for c in b";{}[](),=+-&|^<>" {
        trace(&g, &[*c], &[(0, *c, &[])]);
    }
    trace(
        &g,
        b"\"#;{}\\\" foo",
        &[(0, b'"', b"#;{}\\\0"), (8, 1, b"\x03foo")],
    );
    trace(&g, b"\"\"", &[(0, b'"', b"\0")]); // length belongs to ROM declarations, not this reader
    trace(&g, b"#\xff\xfe", &[]);
    let g = fixture(1, 0);
    for input in [vec![b' '; 65535], vec![b')'; 65535], vec![b'('; 65535]] {
        ok(&g, &input);
    }
    let mut last = vec![b' '; 65535];
    last[65534] = b'!';
    fail(&g, &last, 2, 65534);
    last[65534] = b'"';
    fail(&g, &last, 2, 65535);
}

#[test]
fn front_numbers_strings_and_faults() {
    let g = fixture(0, 0);
    for (spelling, value) in [
        ("0", 0u16),
        ("0009", 9),
        ("255", 255),
        ("256", 256),
        ("65535", 65535),
        ("$000f", 15),
        ("$Ff", 255),
        ("$100", 256),
        ("$FFFF", 65535),
    ] {
        trace(&g, spelling.as_bytes(), &[(0, 2, &value.to_le_bytes())]);
    }
    for bad in [
        "65536", "99999", "$10000", "$", "$G", "12abc", "$FFG", "0x12", "9_", "$10_",
    ] {
        fail(&g, format!("\n{bad}").as_bytes(), 2, 1);
    }
    let name = vec![b'z'; 63];
    let mut spelling = vec![63];
    spelling.extend_from_slice(&name);
    trace(&g, &name, &[(0, 1, &spelling)]);
    let mut s = vec![b' '; 261];
    s.extend(vec![b'z'; 64]);
    fail(&g, &s, 11, 261);
    for (s, at) in [
        (b"\x00".as_slice(), 0),
        (b" \xff", 1),
        (b"\xef\xbb\xbf", 0),
        (b"#ab\0", 3),
        (b"#ab\r!", 3),
        (b"\r", 0),
        (b"\"u\n", 2),
        (b"\"\r\n", 1),
        (b"\"\xff", 1),
        (b"\"\t", 1),
        (b"\"\x00", 1),
        (b"\"\x7f", 1),
        (b"\"abc", 4),
        (b"! =", 0),
    ] {
        fail(&g, s, 2, at);
    }
    let broken = [
        Ok(b'<'),
        Ok(b'+'),
        Err(io::Error::other("transport during lookahead")),
    ];
    assert_eq!(
        run(&g.image(), broken.into_iter(), None).unwrap_err(),
        Fault::Transport
    );
    let s = [b"\"".to_vec(), vec![b'a'; 257], b"\"".to_vec()].concat();
    ok(&g, &s);
}

#[test]
fn front_names_scope_frames_and_capacity() {
    let g = fixture(2, 0);
    // +g reserves, ; completes global; -g reserves private, ) completes private; =g lookup.
    let src = b"+abc =abc ; +p -abc =abc ) =abc ; =abc =p =Abc =ab";
    let r = ok(&g, src);
    assert_eq!(
        &r.prg_snapshot()[16..31],
        &[0, b'+', 1, 0, b'-', 16, 0, b'+', 1, 0, b'+', 13, 0, 0, 0]
    );
    let n1 = "a".repeat(62) + "x";
    let n2 = "a".repeat(62) + "y";
    let s = format!("+{n1};+{n2};={n2}={n1}");
    let r = ok(&g, s.as_bytes());
    assert_eq!(&r.prg_snapshot()[16..22], &[b'+', 66, 0, b'+', 1, 0]);
    let r = ok(&g, b"{{}}");
    assert_eq!(&r.prg_snapshot()[16..22], &[2, 1, 0, 1, 0, 0]);
    // 15616 work - 64 fixed = 15552 free; actual header=4B, frame=3B.
    let g = fixture(2, 0xff);
    for (names, frames) in [(0usize, 5184usize), (232, 0), (231, 8)] {
        let mut src = String::new();
        for i in 0..names {
            src.push('+');
            src.push_str(&format!("n{i:062}"));
            src.push(';');
        }
        src.push_str(&"{".repeat(frames));
        // Fill any remaining gap with one name of an exact size; length 1+ is legal.
        let rest = 15552 - names * 67 - frames * 3;
        if rest > 0 {
            assert!((5..=67).contains(&rest));
            src.push('+');
            src.push_str(&"z".repeat(rest - 4));
            src.push(';');
        }
        let r = ok(&g, src.as_bytes());
        let mem = r.prg_snapshot();
        assert_eq!(&mem[1..3], &mem[3..5]);
        let mut full = src.clone();
        full.push('{');
        fail(&g, full.as_bytes(), 5, src.len());
        if rest > 0 {
            let ix = src.len() - 1;
            src.insert(ix, 'z');
            fail(&g, src.as_bytes(), 5, ix - (rest - 4));
        }
    }
    // Exactly 2 bytes free: a three-byte control frame would exceed work by one.
    let s = format!("+abc;{}", "{".repeat((15552 - 7 - 2) / 3));
    let mut over = s.clone();
    over.push('{');
    ok(&g, s.as_bytes());
    fail(&g, over.as_bytes(), 5, s.len());
    let r = g.run(b"}", None).unwrap();
    assert_eq!(r.terminal, Terminal::Internal);
    assert_eq!(r.prg_snapshot()[0], 0);
}

#[test]
fn front_stack_bound_independent_of_input_depth() {
    let src = b"   #example\r\ninteger if 65535 $ff <+> \"hello\" private_name1";
    for (mode, short, long) in [
        (
            1,
            src.to_vec(),
            std::iter::repeat_n(b"foo 0 ".as_slice(), 10000)
                .flatten()
                .copied()
                .collect(),
        ),
        (
            2,
            b"+g;{{".to_vec(),
            format!("+g;{}", "{".repeat(5000)).into_bytes(),
        ),
    ] {
        let mut low = [255; 2];
        for paint in [0, 255] {
            let g = fixture(mode, paint);
            for (j, input) in [&short, &long].into_iter().enumerate() {
                low[j] = low[j].min(ok(&g, input).prg_snapshot()[5]);
            }
        }
        assert_eq!(low[0], low[1]);
        assert_eq!(low, [0xfa; 2]); // 6 occupied bytes: minimum SP=$f9
        assert!(256 - usize::from(low[0]) <= 64);
    }
}

#[test]
fn diagnostic_reaches_original_import_location() {
    let g = fixture(1, 0);
    let dir = Temp::new();
    let root = dir.0.join("root.ugk");
    let output = dir.0.join("out.prg");
    fs::write(&root, b"#@import \"dep.ugk\"\r\n").unwrap();
    fs::write(dir.0.join("dep.ugk"), b"#\xff\r\n  $FFG").unwrap();
    fs::write(&output, b"previous").unwrap();
    // Only a diagnostic is possible; these dummy runtime labels are never used.
    let rt = ugk::product::Runtime {
        entry_operand: 0,
        nmi_operand: 0,
        wrapper: 0,
        rti_stub: 0,
        rts_stub: 0,
        irq_stop: 0,
    };
    let args = [
        "compile".into(),
        root.into_os_string(),
        "--format".into(),
        "prg".into(),
        "-o".into(),
        output.clone().into_os_string(),
    ];
    let err = ugk::host::compile(args.into_iter(), Some((&g.image(), rt))).unwrap_err();
    assert!(
        err.contains("compiler error 02 (syntax)") && err.contains("dep.ugk:2:3 (flat byte 6)"),
        "{err}"
    );
    assert_eq!(fs::read(output).unwrap(), b"previous");
}
