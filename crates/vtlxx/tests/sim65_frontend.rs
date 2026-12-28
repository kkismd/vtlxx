use std::ffi::{OsStr, OsString};
use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Command, Output, Stdio};
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::{SystemTime, UNIX_EPOCH};

#[path = "common/free_memory.rs"]
mod free_memory;
#[path = "common/removed_templates.rs"]
mod removed_templates;

static NEXT_TEMP_ID: AtomicU64 = AtomicU64::new(0);

struct TempDir(PathBuf);

impl TempDir {
    fn new() -> Self {
        let nonce = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let path = std::env::temp_dir().join(format!(
            "vtlxx-frontend-sim65-{}-{nonce}-{}",
            std::process::id(),
            NEXT_TEMP_ID.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&path).unwrap();
        Self(path)
    }
}

impl Drop for TempDir {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn run(tool: &str, args: &[&OsStr], input: &[u8]) -> Output {
    use std::io::Write;
    let mut child = Command::new(tool)
        .args(args)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap_or_else(|error| panic!("start {tool}: {error}"));
    child.stdin.take().unwrap().write_all(input).unwrap();
    child.wait_with_output().unwrap()
}

fn build_and_run_input(input: &[u8]) -> Output {
    build_and_run_input_with_frontend(input, "tests/fixtures/sim65/frontend_basic.s")
}

fn build_and_run_input_with_frontend(input: &[u8], frontend_fixture: &str) -> Output {
    build_and_run_custom(input, frontend_fixture, None, None)
}

fn build_and_run_custom(
    input: &[u8],
    frontend_fixture: &str,
    basic: Option<&str>,
    entropy: Option<i16>,
) -> Output {
    build_and_run_custom_configured(input, frontend_fixture, basic, entropy, false)
}

fn build_and_run_custom_configured(
    input: &[u8],
    frontend_fixture: &str,
    basic: Option<&str>,
    entropy: Option<i16>,
    entropy_sequence: bool,
) -> Output {
    build_and_run_custom_with_adapter(
        input,
        frontend_fixture,
        basic,
        entropy,
        entropy_sequence,
        false,
    )
}

fn build_and_run_custom_with_adapter(
    input: &[u8],
    frontend_fixture: &str,
    basic: Option<&str>,
    entropy: Option<i16>,
    entropy_sequence: bool,
    scripted_adapter: bool,
) -> Output {
    let root = Path::new(env!("CARGO_MANIFEST_DIR"));
    let sources = [
        frontend_fixture,
        "6502/target/zp_layout.s",
        "6502/frontend/basic.s",
        "6502/frontend/source.s",
        "6502/compiler/session.s",
        "6502/compiler/arena.s",
        "6502/compiler/emitter.s",
        "6502/compiler/owner.s",
        "6502/compiler/binding.s",
        "6502/runtime/state.s",
        "6502/runtime/primitives.s",
        "6502/runtime/arithmetic.s",
        if scripted_adapter {
            "6502/target/sim65_scripted_adapter.s"
        } else {
            "6502/target/sim65_adapter.s"
        },
    ];
    let temp = TempDir::new();
    if let Some(basic) = basic {
        // Instrumented probes use halt independently of the frontend guard.
        fs::write(temp.0.join("basic.s"), format!(".import halt\n{basic}")).unwrap();
    }
    let mut objects = Vec::new();
    for (index, source_file) in sources.iter().enumerate() {
        let object = temp.0.join(format!("{index}.o"));
        let source_file = if basic.is_some() && *source_file == "6502/frontend/basic.s" {
            temp.0.join("basic.s")
        } else {
            root.join(source_file)
        };
        let mut args = vec![OsStr::new("-t"), OsStr::new("sim6502")];
        let entropy_define;
        if (entropy.is_some() || entropy_sequence)
            && (source_file.ends_with("6502/target/sim65_adapter.s")
                || source_file.ends_with("6502/runtime/state.s"))
        {
            args.extend([OsStr::new("-D"), OsStr::new("ENTROPY16_TEST")]);
        }
        if entropy_sequence {
            args.extend([OsStr::new("-D"), OsStr::new("ENTROPY16_TEST_SEQUENCE")]);
        } else if let Some(entropy) = entropy
            && source_file.ends_with("6502/target/sim65_adapter.s")
        {
            entropy_define =
                OsString::from(format!("ENTROPY16_TEST_VALUE=${:04X}", entropy as u16));
            args.extend([OsStr::new("-D"), entropy_define.as_os_str()]);
        }
        args.extend([
            source_file.as_os_str(),
            OsStr::new("-o"),
            object.as_os_str(),
        ]);
        let output = run("ca65", &args, &[]);
        assert!(
            output.status.success(),
            "assemble {source_file:?}: {output:?}"
        );
        objects.push(object);
    }
    let executable = temp.0.join("frontend.prg");
    let map = temp.0.join("frontend.map");
    let mut args = vec![
        OsStr::new("-t"),
        OsStr::new("sim6502"),
        OsStr::new("-o"),
        executable.as_os_str(),
        OsStr::new("-m"),
        map.as_os_str(),
    ];
    args.extend(objects.iter().map(|object| object.as_os_str()));
    args.push(OsStr::new("sim6502.lib"));
    let output = run("ld65", &args, &[]);
    assert!(output.status.success(), "link: {output:?}");

    if input
        .windows(b".BASE:=-4096".len())
        .any(|w| w == b".BASE:=-4096")
    {
        // Confirm the active cc65 configuration still reserves its software
        // stack above $f000, as well as checking the linked segments.
        let target = run("cl65", &[OsStr::new("--print-target-path")], &[]);
        assert!(target.status.success(), "{target:?}");
        let target = String::from_utf8(target.stdout).unwrap();
        let config = fs::read_to_string(Path::new(target.trim()).join("../cfg/sim6502.cfg"))
            .expect("active sim6502 configuration");
        assert!(
            config.contains("value = $0800"),
            "software stack size changed"
        );
        assert!(
            config.contains("$FDF0 - __STACKSIZE__"),
            "software stack placement changed"
        );
        free_memory::assert_free(&map, 0xf000, 0xf1ff);
    }

    run(
        "sim65",
        &[
            OsStr::new("-x"),
            OsStr::new("200000000"),
            executable.as_os_str(),
        ],
        input,
    )
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn byte_memory_reads_writes_and_nested_calls() {
    for (source, expected) in [
        (".BASE:=-4096 :=.BASE,128 ?=:(.BASE)", "128"),
        (".BASE:=-4096 :=.BASE,128 @=0,.BASE ?=:(@(0))", "128"),
        (".BASE:=-4096 :=.BASE+1,255 @=1,1 ?=@(:(.BASE+1)-254)", "1"),
        (
            ".BASE:=-4096 :=.BASE+1,255 .DATA:=[1,0] ?=:(.BASE+.DATA(0))",
            "255",
        ),
        (
            ".BASE:=-4096 :=.BASE+1,255 ?=:(.BASE+:(.BASE+1)-254)",
            "255",
        ),
        (
            ".BASE:=-4096 :=42,.BASE,65 ~=.BASE+1,66 :=~ ~=.BASE+2,67 :=() ?=:(.BASE) ?=:(.BASE+1) ?=:(.BASE+2) ?=~",
            "65666742",
        ),
        (
            ".BASE:=-4096 :=(.BASE+1),256 :=.BASE,-1 ?=:(.BASE) ?=:(.BASE+1)",
            "2550",
        ),
    ] {
        let output = build_and_run(source.as_bytes(), b"Z");
        assert!(output.status.success(), "{source}: {output:?}");
        assert_eq!(output.stdout, format!("{expected}Z").as_bytes(), "{source}");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn byte_memory_rejects_bad_syntax_before_runtime() {
    for source in [
        "?=42 A=:",
        "?=42 A=:()",
        "?=42 A=:(~)",
        "?=42 :=",
        "?=42 A=:(1",
        "?=42 A=1:2",
        "?=42 :=1,",
        "?=42 A=:(1,)",
    ] {
        let output = build_and_run(source.as_bytes(), b"Z");
        assert!(!output.status.success(), "{source}: {output:?}");
        assert!(output.stdout.is_empty(), "{source}: {output:?}");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn byte_memory_runtime_underflow_and_input_order() {
    for source in [":=()", ":=1"] {
        let output = build_and_run(source.as_bytes(), b"Z");
        assert_eq!(output.status.code(), Some(1), "{source}: {output:?}");
        assert!(output.stdout.is_empty(), "{source}: {output:?}");
    }
    let source = b".BASE:=-4096 ~=.BASE :=~,$ ?=:(.BASE) ?=$";
    let output = build_and_run(source, b"ABZ");
    assert!(output.status.success(), "{output:?}");
    assert_eq!(output.stdout, b"6566Z");
    let source = b".BASE:=-4096 :=($+.BASE),$ ?=:(.BASE+1) ?=$";
    let output = build_and_run(source, b"\x01\x02\x03Q");
    assert!(output.status.success(), "{output:?}");
    assert_eq!(output.stdout, b"23Q");
}

fn build_and_run(source: &[u8], runtime_input: &[u8]) -> Output {
    let mut input = vec![source.len() as u8, (source.len() >> 8) as u8];
    input.extend_from_slice(source);
    input.extend_from_slice(runtime_input);
    build_and_run_input(&input)
}

fn run_scripted_frontend(source: &[u8], runtime_events: &[(u8, u8)], mode: u8) -> Output {
    let temp = TempDir::new();
    let declared_len = source.len() + usize::from(mode == 2);
    let fixture_path = temp.0.join("frontend_scripted_try.s");
    let mut fixture = String::from(
        ".setcpu \"6502\"\n.export _main, test_input_events, test_input_end\n.import fe_compile_run, halt, script_try_calls, script_read_calls, script_cursor\n.segment \"DATA\"\ntest_input_events:\n",
    );
    fixture.push_str(&format!(
        "    .byte 0, {}, 0, {}\n",
        declared_len & 255,
        declared_len >> 8
    ));
    for byte in source {
        fixture.push_str(&format!("    .byte 0, {byte}\n"));
    }
    if mode == 2 {
        fixture.push_str("    .byte 2, 0\n");
    }
    fixture.push_str("runtime_start:\n");
    for (tag, byte) in runtime_events {
        fixture.push_str(&format!("    .byte {tag}, {byte}\n"));
    }
    fixture.push_str("test_input_end:\n.segment \"CODE\"\n_main:\n    jsr fe_compile_run\n");
    if mode == 0 {
        fixture.push_str(
            "    bcs @bad\n    lda script_try_calls\n    sec\n    sbc script_read_calls\n    cmp #7\n    bne @bad\n    lda script_cursor\n    cmp #<test_input_end\n    bne @bad\n    lda script_cursor+1\n    cmp #>test_input_end\n    bne @bad\n    lda #0\n    jmp halt\n",
        );
    } else {
        fixture.push_str(
            "    bcc @bad\n    lda script_try_calls\n    cmp script_read_calls\n    bne @bad\n    lda script_cursor\n    cmp #<runtime_start\n    bne @bad\n    lda script_cursor+1\n    cmp #>runtime_start\n    bne @bad\n    lda #0\n    jmp halt\n",
        );
    }
    fixture.push_str("@bad:\n    lda #91\n    jmp halt\n");
    fs::write(&fixture_path, fixture).unwrap();
    build_and_run_custom_with_adapter(&[], fixture_path.to_str().unwrap(), None, None, false, true)
}

fn build_and_run_read_char(source: &[u8], runtime_input: &[u8]) -> Output {
    let mut input = vec![source.len() as u8, (source.len() >> 8) as u8];
    input.extend_from_slice(source);
    input.extend_from_slice(runtime_input);
    build_and_run_input_with_frontend(&input, "tests/fixtures/sim65/frontend_read_char.s")
}

fn expect(source: &str, status: i32, output: &[u8]) {
    let result = build_and_run(source.as_bytes(), b"Z");
    assert_eq!(result.status.code(), Some(status), "{source}: {result:?}");
    assert_eq!(result.stdout, output, "{source}: {result:?}");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn entropy_primary_read_returns_the_xorshift16_sequence() {
    for (raw, expected) in [
        (0, [27015, 30930, 2970, 32697, 2984, 6343]),
        (1, [16576, 12304, 29900, 5893, 23247, 27857]),
        (-1, [16319, 12239, 25515, 18160, 4399, 27244]),
        (i16::MIN, [24608, 26648, 20010, 23687, 22344, 753]),
        (i16::MAX, [24479, 18391, 11649, 6775, 18023, 26781]),
        (-21279, [27015, 30930, 2970, 32697, 2984, 6343]),
    ] {
        let source = (0..6).map(|_| "?=!").collect::<Vec<_>>().join(" ");
        let mut input = (source.len() as u16).to_le_bytes().to_vec();
        input.extend_from_slice(source.as_bytes());
        let result = build_and_run_custom(
            &input,
            "tests/fixtures/sim65/frontend_basic.s",
            None,
            Some(raw),
        );
        assert_eq!(result.status.code(), Some(0), "{raw}: {result:?}");
        let expected = expected.iter().map(i16::to_string).collect::<String>();
        assert_eq!(result.stdout, expected.as_bytes(), "{raw}: {result:?}");
    }

    let source = b"@=192,! ?=@(192)";
    let mut input = (source.len() as u16).to_le_bytes().to_vec();
    input.extend_from_slice(source);
    let result = build_and_run_custom(
        &input,
        "tests/fixtures/sim65/frontend_basic.s",
        None,
        Some(1),
    );
    assert_eq!(result.status.code(), Some(0), "{result:?}");
    assert_eq!(result.stdout, b"16576", "{result:?}");

    let source = b"?=!+!";
    let mut input = (source.len() as u16).to_le_bytes().to_vec();
    input.extend_from_slice(source);
    let result = build_and_run_custom(
        &input,
        "tests/fixtures/sim65/frontend_basic.s",
        None,
        Some(1),
    );
    assert_eq!(result.status.code(), Some(0), "{result:?}");
    assert_eq!(result.stdout, b"28880", "{result:?}");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn each_entropy_evaluation_calls_the_adapter_once() {
    let source = b"?=! ?=!";
    let mut input = (source.len() as u16).to_le_bytes().to_vec();
    input.extend_from_slice(source);
    let output = build_and_run_custom_configured(
        &input,
        "tests/fixtures/sim65/frontend_basic.s",
        None,
        None,
        true,
    );
    assert_eq!(output.status.code(), Some(0), "{output:?}");
    assert_eq!(output.stdout, b"1657612304", "{output:?}");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn unavailable_entropy_is_fatal_and_old_apostrophe_forms_are_rejected() {
    let mut input = (3u16).to_le_bytes().to_vec();
    input.extend_from_slice(b"?=!");
    let result = build_and_run_input(&input);
    assert_eq!(result.status.code(), Some(5), "{result:?}");
    assert!(result.stdout.is_empty(), "{result:?}");

    for source in ["?='", "?='=1", "?='(1)"] {
        let result = build_and_run(source.as_bytes(), b"");
        assert_eq!(result.status.code(), Some(2), "{source}: {result:?}");
        assert!(result.stdout.is_empty(), "{source}: {result:?}");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn bang_primary_read_binds_in_value_positions() {
    // Entropy raw value 1 yields the fixed xorshift16 sequence starting at
    // 16576, exactly as the old apostrophe spelling did.
    for (source, expected) in [
        ("?=!", "16576"),
        ("A=! ?=A", "16576"),
        ("A=!!=0 ?=A", "1"),
        ("A=1!=! ?=A", "1"),
        ("A=!+1 ?=A", "16577"),
        ("A=(!) ?=A", "16576"),
        ("A=1,! ?=A", "16576"),
        ("@=192,! ?=@(192)", "16576"),
        ("&=p [ A=! ] p=() ?=A", "16576"),
        ("%=!!=0 [ ?=7 ]", "7"),
        ("A=0 *=A<1 [ A=! ] ?=A", "16576"),
    ] {
        let mut input = (source.len() as u16).to_le_bytes().to_vec();
        input.extend_from_slice(source.as_bytes());
        let result = build_and_run_custom(
            &input,
            "tests/fixtures/sim65/frontend_basic.s",
            None,
            Some(1),
        );
        assert_eq!(result.status.code(), Some(0), "{source}: {result:?}");
        assert_eq!(result.stdout, expected.as_bytes(), "{source}: {result:?}");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn char_literals_lower_to_ascii_values() {
    expect("?='A'", 0, b"65Z");
    expect("?='0'", 0, b"48Z");
    expect("?=' '", 0, b"32Z");
    expect("?=';'", 0, b"59Z");
    expect("?='\"'", 0, b"34Z");
    expect("?='.'", 0, b"46Z");
    expect("?='!'", 0, b"33Z");
    expect("?='='", 0, b"61Z");
    expect("?='[' ?=']'", 0, b"9193Z");
    expect("?='(' ?=')'", 0, b"4041Z");
    expect("?=','", 0, b"44Z");
    expect("?='\\'", 0, b"92Z");
    // Payload bytes are never reparsed as separators or structure, and a
    // statement on the same line after a literal still compiles.
    expect("A=';' ?=A B=' ' ?=B", 0, b"5932Z");
    expect("A=('(') ?=A", 0, b"40Z");
    expect("A='A'+2 ?=A", 0, b"67Z");
    // Named constants coexist with literals; '.' inside quotes is a value.
    expect(".MAX:=100\nA='A'+.MAX ?=A", 0, b"165Z");
    expect("C='Q' %=C=='Q' [ ?=1 ]", 0, b"1Z");
    // A quote inside a string literal is still string content.
    expect("?=\"'\"", 0, b"'Z");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn malformed_char_literals_and_old_entropy_spelling_are_compile_errors() {
    for source in [
        "A='", "A=''", "A='AB'", "A='é'", "A='\\n'", "A='A", "A=' ", "A='A\"", "?='",
        // A compile failure anywhere suppresses all runtime output, even
        // from statements that appear earlier in the source.
        "?=1 A='",
    ] {
        let result = build_and_run(source.as_bytes(), b"");
        assert_eq!(result.status.code(), Some(2), "{source}: {result:?}");
        assert!(result.stdout.is_empty(), "{source}: {result:?}");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn backtick_primary_read_binds_in_value_positions_and_fails_closed_on_sim65() {
    for source in ["A=`", "A=1+`", "A=(`)", "A=@(`)", "?=`", "&=p [ A=` ] p=()"] {
        let result = build_and_run(source.as_bytes(), b"Z");
        assert_eq!(result.status.code(), Some(6), "{source}: {result:?}");
        assert!(result.stdout.is_empty(), "{source}: {result:?}");
    }

    for source in ["A=`=1", "A=`(1)"] {
        let result = build_and_run(source.as_bytes(), b"Z");
        assert_eq!(result.status.code(), Some(2), "{source}: {result:?}");
        assert!(result.stdout.is_empty(), "{source}: {result:?}");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn scripted_frontend_executes_backtick_primary_reads_after_complete_compile() {
    let source = b"&=p [ ?=` ] p=() ?=(`) A=` ?=A @=127,127 ?=@(`) ?=`+0 &=q [ ?=` ] q=() ?=` ?=`";
    let events = [(1, 0), (0, 0), (0, 1), (0, 127), (0, 128), (0, 255), (2, 0)];
    let output = run_scripted_frontend(source, &events, 0);
    assert_eq!(output.status.code(), Some(0), "{output:?}");
    assert_eq!(output.stdout, b"001127128255-1-1", "{output:?}");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn scripted_frontend_compile_errors_leave_runtime_events_unread() {
    let events = [(0, 65), (0, 66), (2, 0)];
    let compile_error = run_scripted_frontend(b"?=1 A=", &events, 1);
    assert_eq!(compile_error.status.code(), Some(0), "{compile_error:?}");
    assert!(compile_error.stdout.is_empty(), "{compile_error:?}");

    let truncated = run_scripted_frontend(b"?=1", &events, 2);
    assert_eq!(truncated.status.code(), Some(0), "{truncated:?}");
    assert!(truncated.stdout.is_empty(), "{truncated:?}");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn compile_only_returns_callable_driver_without_starting_runtime() {
    let fixture = "tests/fixtures/sim65/frontend_compile_only.s";
    // Separate top-level chunks, a Write, and constant-folded multiplication.
    let source = b"?=1 &=p [ ?=2 ] p=() ?=3 .KK:=6*7 ?=.KK";
    let mut input = (source.len() as u16).to_le_bytes().to_vec();
    input.extend_from_slice(source);
    input.push(b'Z');
    let result = build_and_run_input_with_frontend(&input, fixture);
    assert_eq!(result.status.code(), Some(0), "{result:?}");
    assert_eq!(result.stdout, b"12342Z", "{result:?}");

    // All failures follow an emitted chunk; no generated output may occur.
    for (input, status) in [
        (vec![8, 0, b'?', b'=', b'4', b'2'], 65),
        ([&[7, 0][..], b"?=42 A="].concat(), 66),
        ([&[10, 0][..], b"?=42 a=()\n"].concat(), 40),
    ] {
        let result = build_and_run_input_with_frontend(&input, fixture);
        assert_eq!(result.status.code(), Some(status), "{result:?}");
        assert!(result.stdout.is_empty(), "{result:?}");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn phase_transition_initializes_runtime_and_preserves_return_state() {
    let root = Path::new(env!("CARGO_MANIFEST_DIR"));
    let basic = fs::read_to_string(root.join("6502/frontend/basic.s")).unwrap();
    let marker = "    jsr rt_init";
    assert_eq!(basic.matches(marker).count(), 1);
    // All compilation and publication have completed here. Fill the entire
    // shared range with a nonzero pattern before runtime initialization.
    let basic = basic.replace(marker, "    lda entry\n    sta phase_expected_entry\n    lda entry+1\n    sta phase_expected_entry+1\n    ldx #99\n    lda #$a5\n@poison_phase:\n    sta zp_phase,x\n    dex\n    bpl @poison_phase\n    jsr rt_init");
    let basic = format!(
        "{basic}\n.importzp zp_phase\n.export phase_expected_entry\n.segment \"BSS\"\nphase_expected_entry: .res 2\n"
    );
    let fixture = r#"
.setcpu "6502"
.export _main
.import fe_compile_run, serial_in, halt, phase_expected_entry
.importzp fe_compile_status, cc_status, rt_depth
.segment "CODE"
_main:
    jsr fe_compile_run
    bcs failed
    cmp phase_expected_entry
    bne failed
    cpx phase_expected_entry+1
    bne failed
    lda fe_compile_status
    ora cc_status
    ora rt_depth
    bne failed
    jsr serial_in
    bcc failed
    lda fe_compile_status
    ora cc_status
    bne failed
    lda #0
    jmp halt
failed:
    lda #99
    jmp halt
"#;
    let temp = TempDir::new();
    let fixture_path = temp.0.join("phase_transition.s");
    fs::write(&fixture_path, fixture).unwrap();
    let source = format!(
        "{}?=$ ?=$ ?=-32768 ?=32767",
        (b'A'..=b'Z')
            .map(|reg| format!("?={} ", char::from(reg)))
            .collect::<String>()
    );
    let mut input = (source.len() as u16).to_le_bytes().to_vec();
    input.extend_from_slice(source.as_bytes());
    let result = build_and_run_custom(&input, fixture_path.to_str().unwrap(), Some(&basic), None);
    assert_eq!(result.status.code(), Some(0), "{result:?}");
    assert_eq!(
        result.stdout, b"00000000000000000000000000-1-1-3276832767",
        "{result:?}"
    );
}

// Install a test-only probe on the actual compile failure path. Exit 98 proves
// that the probe ran to completion, while 99 identifies a table mismatch.
fn inject_constant_table_probe(basic: &str, entries: &[(&str, u8, u16)], status: u8) -> String {
    let marker = "compile_abort:";
    assert_eq!(basic.matches(marker).count(), 1);
    let publish = "@published:\n    inc constant_count";
    assert_eq!(basic.matches(publish).count(), 1);
    let basic = basic.replacen(
        publish,
        r#"@published:
    lda definition_kind
    beq :+
    ldx constant_count
    ldy #18
    lda (constant_ptr),y
    sta probe_start_lo,x
    iny
    lda (constant_ptr),y
    sta probe_start_hi,x
:
    inc constant_count"#,
        1,
    );
    let check = format!(
        r#"compile_abort:
    lda fe_compile_status
    cmp #{status}
    beq :+
    jmp @table_corrupt
:
    lda constant_count
    cmp #{}
    beq :+
    jmp @table_corrupt
:
    lda #<probe_expected
    sta probe_ptr
    lda #>probe_expected
    sta probe_ptr+1
    ldx #0
@probe_entry:
    stx constant_slot
    jsr constant_address
    ldy #17
    lda (probe_ptr),y
    sta probe_kind
    ldy #0
@probe_byte:
    cpy #18
    bcc @probe_compare
    cpy #20
    bcs @probe_compare
    lda probe_kind
    beq @probe_compare
    lda (constant_ptr),y
    cpy #18
    bne @probe_static_hi
    cmp probe_start_lo,x
    jmp @probe_checked
@probe_static_hi:
    cmp probe_start_hi,x
@probe_checked:
    beq @probe_next
    jmp @table_corrupt
@probe_compare:
    lda (constant_ptr),y
    cmp (probe_ptr),y
    beq :+
    jmp @table_corrupt
:
@probe_next:
    iny
    cpy #22
    bne @probe_byte
    clc
    lda probe_ptr
    adc #22
    sta probe_ptr
    bcc :+
    inc probe_ptr+1
:
    inx
    cpx #{}
    bne @probe_entry
    lda #98
    jmp halt
@table_corrupt:
    lda #99
    jmp halt"#,
        entries.len(),
        entries.len()
    );
    let mut data = Vec::new();
    for (name, kind, value) in entries {
        let mut entry = [0u8; 22];
        entry[..name.len()].copy_from_slice(name.as_bytes());
        entry[17] = *kind;
        let offset = if *kind == 0 { 18 } else { 20 };
        entry[offset..offset + 2].copy_from_slice(&value.to_le_bytes());
        data.extend(entry);
    }
    let bytes = data.iter().map(u8::to_string).collect::<Vec<_>>().join(",");
    format!(
        "{}\n.segment \"ZEROPAGE\"\nprobe_ptr: .res 2\nprobe_kind: .res 1\n.segment \"BSS\"\nprobe_start_lo: .res 128\nprobe_start_hi: .res 128\n.segment \"RODATA\"\nprobe_expected: .byte {}\n",
        basic.replacen(marker, &check, 1),
        bytes
    )
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn invalid_constant_does_not_publish_a_partial_entry() {
    let basic =
        fs::read_to_string(Path::new(env!("CARGO_MANIFEST_DIR")).join("6502/frontend/basic.s"))
            .unwrap();
    for (invalid, status) in [
        (".BAD:=.GOOD+2+.MISSING", 2),
        (".BAD:=.GOOD+2+32768", 3),
        (".BAD:=32768", 3),
        (".BAD:=1A=2", 2),
        (".BAD:=[1,]", 2),
        (".BAD:=[1]X=2", 2),
        (".BAD:=[\"unfinished", 2),
        (".GOOD:=2", 2),
        (".BAD :=", 3),
    ] {
        let basic = inject_constant_table_probe(&basic, &[("GOOD", 0, 1)], status);
        let source = format!(".GOOD:=1 {invalid}");
        let mut input = (source.len() as u16).to_le_bytes().to_vec();
        input.extend_from_slice(source.as_bytes());
        let result = build_and_run_custom(
            &input,
            "tests/fixtures/sim65/frontend_basic.s",
            Some(&basic),
            None,
        );
        assert!(result.status.code() == Some(98), "{source}: {result:?}");
        assert!(result.stdout.is_empty(), "{source}: {result:?}");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn integer_declaration_reports_truncated_transport() {
    for source in ["?=42 .BAD:=1+", "?=42 .BAD:=-", "?=42 .GOOD:=1 .BAD:=.GO"] {
        // The frame promises one more byte than the transport provides.
        let mut input = ((source.len() + 1) as u16).to_le_bytes().to_vec();
        input.extend_from_slice(source.as_bytes());
        let result = build_and_run_input(&input);
        assert_eq!(result.status.code(), Some(1), "{source}: {result:?}");
        assert!(result.stdout.is_empty(), "{source}: {result:?}");
    }
    for source in ["?=42 .BAD:=1+", "?=42 .BAD:=-"] {
        let result = build_and_run(source.as_bytes(), b"");
        assert!(
            matches!(result.status.code(), Some(2 | 3)),
            "{source}: {result:?}"
        );
        assert!(result.stdout.is_empty(), "{source}: {result:?}");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn statement_and_form_boundaries_preserve_separators_and_errors() {
    for (mode, target) in [("", "A"), (",8", "AL")] {
        for separator in [" ", "\t", "\n", "\r", "; comment\n"] {
            let source = format!(
                "&=p{mode}{separator}[{separator}{target}=1{separator}]{separator}p=(){separator}?=A"
            );
            let result = build_and_run(source.as_bytes(), b"");
            assert_eq!(result.status.code(), Some(0), "{source:?}: {result:?}");
            assert_eq!(result.stdout, b"1", "{source:?}");
        }
        for source in [
            format!("&=p{mode} [ {target}=1 ]"),
            format!("&=p{mode} [ ] &=q{mode} [ ]"),
            format!("&=p{mode} [ ] ; trailing comment"),
        ] {
            let result = build_and_run(source.as_bytes(), b"");
            assert_eq!(result.status.code(), Some(0), "{source:?}: {result:?}");
        }
        for source in [
            format!("?=42 &=p{mode}[ ]"),
            format!("?=42 &=p{mode} [{target}=1 ]"),
            format!("?=42 &=p{mode} [ {target}=1]"),
            format!("?=42 &=p{mode} [ {target}=1"),
            format!("?=42 &=p{mode} ["),
            format!("&=p{mode} [ {target}=1 ; trailing comment"),
            format!("?=42 &=p{mode} [ ]X=1"),
        ] {
            let result = build_and_run(source.as_bytes(), b"");
            assert_eq!(result.status.code(), Some(2), "{source:?}: {result:?}");
            assert!(result.stdout.is_empty());
        }
        for source in [
            format!("?=42 &=p{mode}"),
            format!("?=42 &=p{mode} ["),
            format!("?=42 &=p{mode} [ {target}=1 ; trailing comment"),
            format!("?=42 &=p{mode} [ ]"),
        ] {
            let mut input = ((source.len() + 1) as u16).to_le_bytes().to_vec();
            input.extend_from_slice(source.as_bytes());
            let result = build_and_run_input(&input);
            assert_eq!(result.status.code(), Some(1), "{source:?}: {result:?}");
            assert!(result.stdout.is_empty());
        }
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn byte_procedure_distinguishes_frame_end_from_transport_failure() {
    for (source, eof_status) in [
        ("?=42 &=p,", 2),
        ("?=42 &=p,8", 2),
        ("?=42 &=p,8 [ Z", 2),
        ("?=42 &=p,8 [ ZH", 2),
        ("?=42 &=p,8 [ ZH=", 2),
        ("?=42 &=p,8 [ ~=A", 2),
        ("?=42 &=p,8 [ ~=:", 2),
        ("?=42 &=p,8 [ ~=:(", 2),
        ("?=42 &=p,8 [ :=1", 2),
        ("?=42 &=p,8 [ ~=.", 2),
        ("?=42 &=p,8 [ ~=.N", 2),
        ("?=42 &=p,8 [ ~=1", 2),
        ("?=42 &=p,8 [ ~=:($F000)", 2),
        ("?=42 &=p,8 [ ~=AH", 2),
        ("?=42 &=p,8 [ ~=1+", 2),
        ("?=42 &=p,8 [ ~=-", 3),
        ("?=42 &=p,8 [ ~=$", 3),
    ] {
        let mut truncated = ((source.len() + 1) as u16).to_le_bytes().to_vec();
        truncated.extend_from_slice(source.as_bytes());
        let result = build_and_run_input(&truncated);
        assert_eq!(
            result.status.code(),
            Some(1),
            "transport: {source}: {result:?}"
        );
        assert!(result.stdout.is_empty(), "transport: {source}: {result:?}");

        let result = build_and_run(source.as_bytes(), b"");
        assert_eq!(
            result.status.code(),
            Some(eof_status),
            "frame: {source}: {result:?}"
        );
        assert!(result.stdout.is_empty(), "frame: {source}: {result:?}");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn byte_immediates_after_address_and_cell_emit_expected_bytes() {
    let root = Path::new(env!("CARGO_MANIFEST_DIR"));
    let basic = fs::read_to_string(root.join("6502/frontend/basic.s")).unwrap();
    let marker = "    jsr cc_complete_owner\n    ldx definition_length";
    assert_eq!(basic.matches(marker).count(), 1);
    let basic = basic.replace(marker, "    jsr probe_byte_body\n    ldx definition_length");
    // The address byte of the Cell load is linker-dependent.
    let basic = format!(
        "{basic}\n\
         .segment \"ZEROPAGE\"\n\
         probe_byte_ptr: .res 2\n\
         .segment \"RODATA\"\n\
         probe_byte_expected: .byte $AD,$00,$F0,$18,$69,$05,$A5,$00,$18,$69,$07,$A9,$09,$60\n\
         .segment \"CODE\"\n\
         probe_byte_body:\n\
             jsr cc_complete_owner\n\
             sta probe_byte_ptr\n\
             stx probe_byte_ptr+1\n\
             ldy #0\n\
         @next:\n\
             cpy #7\n\
             beq @skip\n\
             lda (probe_byte_ptr),y\n\
             cmp probe_byte_expected,y\n\
             bne @bad\n\
         @skip:\n\
             iny\n\
             cpy #14\n\
             bne @next\n\
             rts\n\
         @bad:\n\
             lda #99\n\
             jmp halt\n"
    );
    let source = b"&=p,8 [ ~=:($F000)+5 ~=AH+7 ~=9 ]";
    let mut input = (source.len() as u16).to_le_bytes().to_vec();
    input.extend_from_slice(source);
    let result = build_and_run_custom(
        &input,
        "tests/fixtures/sim65/frontend_basic.s",
        Some(&basic),
        None,
    );
    assert_eq!(result.status.code(), Some(0), "{result:?}");
    assert!(result.stdout.is_empty(), "{result:?}");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn label_and_byte_numbers_preserve_range_and_scratch_state() {
    // Hex parsing uses the same scratch byte as decimal sign parsing. A
    // subsequent named or hexadecimal label must not inherit that state.
    expect("&=p,8 [ ~=-0 ~=0 ~=255 ]", 0, b"Z");
    expect(".END:=2 #=$7FFF ^=$7FFF #=.END ^=.END ^=0 ?=7", 0, b"7Z");
    for (source, status) in [
        ("^=-0", 3),
        ("^=-1", 3),
        ("^=$8000", 3),
        ("#=12", 4),
        ("^=.MISSING", 2),
        (".DATA:=[1] ^=.DATA", 2),
        ("&=p,8 [ ~=256 ]", 3),
        ("&=p,8 [ ~=-1 ]", 3),
        ("&=p,8 [ ~=$FFFF ]", 3),
        ("&=p,8 [ ~=.MISSING ]", 2),
        (".DATA:=[1] &=p,8 [ ~=.DATA ]", 2),
    ] {
        let result = build_and_run(format!("?=42 {source}").as_bytes(), b"");
        assert_eq!(result.status.code(), Some(status), "{source}: {result:?}");
        assert!(result.stdout.is_empty(), "{source}: {result:?}");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn label_number_transport_diagnostics_keep_their_existing_order() {
    for (source, transport_status, eof_status) in [
        ("?=42 ^=-", 3, 3),
        ("?=42 ^=$", 1, 3),
        ("?=42 ^=.", 2, 2),
        ("?=42 ^=.MISSING", 2, 2),
        ("?=42 .NEG:=-1 ^=.NEG", 3, 3),
        ("?=42 .DATA:=[1] ^=.DATA", 2, 2),
    ] {
        let mut truncated = ((source.len() + 1) as u16).to_le_bytes().to_vec();
        truncated.extend_from_slice(source.as_bytes());
        let result = build_and_run_input(&truncated);
        assert_eq!(
            result.status.code(),
            Some(transport_status),
            "{source}: {result:?}"
        );
        assert!(result.stdout.is_empty(), "{source}: {result:?}");
        let result = build_and_run(source.as_bytes(), b"");
        assert_eq!(
            result.status.code(),
            Some(eof_status),
            "{source}: {result:?}"
        );
        assert!(result.stdout.is_empty(), "{source}: {result:?}");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn byte_procedure_emits_each_memory_access_in_source_order() {
    let root = Path::new(env!("CARGO_MANIFEST_DIR"));
    let basic = fs::read_to_string(root.join("6502/frontend/basic.s")).unwrap();
    let marker = "    jsr cc_complete_owner\n    ldx definition_length";
    assert_eq!(basic.matches(marker).count(), 1);
    let basic = basic.replace(marker, "    jsr probe_byte_body\n    ldx definition_length");
    // Check the completed owner, before runtime, without executing the raw
    // addresses. Two identical writes must remain two STA instructions.
    let basic = format!(
        "{basic}\n\
         .segment \"ZEROPAGE\"\n\
         probe_byte_ptr: .res 2\n\
         .segment \"RODATA\"\n\
         probe_byte_expected: .byte $AD,$00,$F0,$8D,$00,$F0,$8D,$00,$F0,$AD,$01,$F0,$8D,$02,$F0,$60\n\
         .segment \"CODE\"\n\
         probe_byte_body:\n\
             jsr cc_complete_owner\n\
             sta probe_byte_ptr\n\
             stx probe_byte_ptr+1\n\
             ldy #0\n\
         @next:\n\
             lda (probe_byte_ptr),y\n\
             cmp probe_byte_expected,y\n\
             bne @bad\n\
             iny\n\
             cpy #16\n\
             bne @next\n\
             rts\n\
         @bad:\n\
             lda #99\n\
             jmp halt\n"
    );
    let source = b"&=p,8 [ ~=:($F000) :=$F000,~ :=$F000,~ ~=:($F001) :=$F002,~ ]";
    let mut input = (source.len() as u16).to_le_bytes().to_vec();
    input.extend_from_slice(source);
    let result = build_and_run_custom(
        &input,
        "tests/fixtures/sim65/frontend_basic.s",
        Some(&basic),
        None,
    );
    assert_eq!(result.status.code(), Some(0), "{result:?}");
    assert!(result.stdout.is_empty(), "{result:?}");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn indexed_byte_sources_execute_with_distinct_read_and_store_indices() {
    // $f000..$f1ff is checked against the linked map above. Deliberately
    // distinguish both bases, indices, high bytes and the retained work value.
    let source = concat!(
        ".BASE:=-4096 .DEST:=-3840 ",
        ":=.BASE,13 :=.BASE+1,41 :=.BASE+255,63 :=.DEST,22 :=.DEST+3,7 ",
        "A=258 B=257 J=515 K=256 Z=511 ",
        "&=p,8 [ :=(.DEST,JL),:(.BASE,BL)+AL CL=~ ",
        "JL=JL+1 :=(.DEST,JL),9 :=(.DEST,AL),ZL ",
        "DL=:(.BASE,ZL) GL=:(.BASE,KL) EL=:($F0FF,BL) ",
        ":=(.DEST,KL),~ :=$F000,~ FL=~ HL=1+:($F001) ] ",
        "p=() ?=C ?=\",\" ?=D ?=\",\" ?=E ?=\",\" ?=F ?=\",\" ",
        "?=:(.DEST+3) ?=\",\" ?=:(.DEST+4) ?=\",\" ?=:(.DEST+2) ?=\",\" ?=:(.BASE) ?=\",\" ?=G ?=\",\" ?=H"
    );
    expect(source, 0, b"43,63,22,22,43,9,255,22,13,42Z");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn indexed_byte_source_emits_exact_templates_in_order() {
    let root = Path::new(env!("CARGO_MANIFEST_DIR"));
    let basic = fs::read_to_string(root.join("6502/frontend/basic.s")).unwrap();
    let marker = "    jsr cc_complete_owner\n    ldx definition_length";
    assert_eq!(basic.matches(marker).count(), 1);
    let basic = basic.replace(
        marker,
        "    jsr probe_indexed_body\n    ldx definition_length",
    );
    // Check the completed owner before runtime, including wrap base $ffff
    // without accessing a reserved physical address. Identical stores remain.
    let basic = format!(
        "{basic}\n\
         .importzp rt_regs\n\
         .segment \"ZEROPAGE\"\n\
         probe_indexed_ptr: .res 2\n\
         .segment \"RODATA\"\n\
         probe_indexed_expected: .byte $A4,<(rt_regs+50),$B9,$FF,$FF,$A4,<rt_regs,$99,$00,$F1,$A4,<rt_regs,$99,$00,$F1,$60\n\
         .segment \"CODE\"\n\
         probe_indexed_body:\n\
             jsr cc_complete_owner\n\
             sta probe_indexed_ptr\n\
             stx probe_indexed_ptr+1\n\
             ldy #0\n\
         @next:\n\
             lda (probe_indexed_ptr),y\n\
             cmp probe_indexed_expected,y\n\
             bne @bad\n\
             iny\n\
             cpy #16\n\
             bne @next\n\
             rts\n\
         @bad:\n\
             lda #99\n\
             jmp halt\n"
    );
    let source = b"&=p,8 [ ~=:($FFFF,ZL) :=($F100,AL),~ :=($F100,AL),~ ]";
    let mut input = (source.len() as u16).to_le_bytes().to_vec();
    input.extend_from_slice(source);
    let result = build_and_run_custom(
        &input,
        "tests/fixtures/sim65/frontend_basic.s",
        Some(&basic),
        None,
    );
    assert_eq!(result.status.code(), Some(0), "{result:?}");
    assert!(result.stdout.is_empty(), "{result:?}");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn indexed_byte_syntax_rejects_invalid_forms_before_runtime() {
    for body in [
        "~=:(1,AH)",
        "~=:(1,A)",
        "~=:(1,1)",
        "~=:(1,~)",
        "~=:(1,@L)",
        "~=:(A,AL)",
        "~=:(1,Al)",
        "~=:(1, AL)",
        "~=:(1 AL)",
        "~=:(1,AL",
        "~=:(1,AL,)",
        "~=:(1,,AL)",
        ":=(1,AH),1",
        ":=(1,AL)1",
        ":=(1,AL),~",
        "~=1+:(1,AL)",
        "~=:(.MISSING,AL)",
    ] {
        let source = format!("?=42 &=p,8 [ {body} ]");
        let result = build_and_run(source.as_bytes(), b"");
        assert_eq!(result.status.code(), Some(2), "{source}: {result:?}");
        assert!(result.stdout.is_empty(), "{source}: {result:?}");
    }
    for source in [
        "?=42 .DATA:=[1] &=p,8 [ ~=:(.DATA,AL) ]",
        "?=42 &=p,8 [ ~=1 ] &=q,8 [ :=(1,AL),~ ]",
    ] {
        let result = build_and_run(source.as_bytes(), b"");
        assert_eq!(result.status.code(), Some(2), "{source}: {result:?}");
        assert!(result.stdout.is_empty(), "{source}: {result:?}");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn ordinary_byte_selectors_alias_and_preserve_destination() {
    let mut source = String::new();
    let mut expected = String::new();
    for (i, letter) in ('A'..='Z').enumerate() {
        let low = i + 1;
        let high = 255 - i;
        source.push_str(&format!(
            "{letter}=${value:04X} ?={letter}L $=',' ?={letter}H $=',' ",
            value = high * 256 + low
        ));
        expected.push_str(&format!("{low},{high},"));
        source.push_str(&format!(
            "{letter}L={high} {letter}H={low} ?={letter}L $=',' ?={letter}H $=',' "
        ));
        expected.push_str(&format!("{high},{low},"));
    }
    source.push_str("A=$12FF AL=AL+1 ?=A $=',' AL=255 W=(AL+1)/2 AL=WL ?=AL $=',' B=$1234 C=$000F W=(BL+(CL&15)) AH=WL ?=A $=',' ~=77 W=~ AL=WL ?=AL");
    expected.push_str("4608,128,17280,77");
    let result = build_and_run(source.as_bytes(), b"");
    assert_eq!(result.status.code(), Some(0), "{result:?}");
    assert_eq!(String::from_utf8_lossy(&result.stdout), expected);
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn storage_byte_operands_and_selector_lifetimes() {
    let source = concat!(
        ".IDX:=[2,3] .BASE:=$F000 ~=77 @=1,$0311 @=2,$0401 @=3,$12FF ",
        "?=@L(1) $=',' ?=@H(1) $=',' ",
        "I=@H(1) V=@H(@L(2)) @L=IL,VL ?=@(3) $=',' ",
        "?=@H(.IDX(1)) $=',' ?=.IDX(@L(2)) $=',' ",
        "@L=3,255 W=(@L(3)+1)/2 @L=3,WL WL=@L(3) @H=2,WL ",
        "?=@(3) $=',' ?=@(2) $=',' ",
        "@=-1,$ABCD @L=255,255 @H=255,0 ?=@(-1) $=',' ",
        "A=$1234 AL=128 :=.BASE,9 @=0,7 ?=A $=',' ?=:(.BASE) $=',' ?=@(0) $=',' ",
        "?=@H(1,2) $=',' ~=1 @L=2,3 ?=@(2) $=',' ?=~ $=',' ?=~ $=',' ",
        "~=5,6 V=~ I=~ @H=IL,VL ?=@(5) $=',' ~=5,1 V=~+1 I=~ @L=IL,VL ?=@(5) $=',' ?=~ $=',' ",
        "&=p [ WL=@L(6)+1 @L=6,WL ] *=@L(6)<2 [ p=() ] ",
        "%=@L(6)==2 [ @H=6,9 ] ?=@(6) $=',' I=$ V=$ @L=IL,VL ?=@(7) $=',' ?=$"
    );
    let result = build_and_run(source.as_bytes(), &[7, 65, 66]);
    assert_eq!(result.status.code(), Some(0), "{result:?}");
    assert_eq!(
        result.stdout,
        b"17,3,4611,18,3,4736,-32767,255,4736,9,7,128,-32765,1,1,1536,1538,77,2306,65,66"
    );
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn storage_byte_compile_errors_and_frame_boundaries() {
    for body in [
        "A=@H()",
        "A=@H",
        "A=@h(1)",
        "A=@ H(1)",
        "A=@HH(1)",
        "A=@L(1",
        "@L=",
        "@h=1,2",
        "@ L=1,2",
        "@HH=1,2",
        "@L=(1",
        "@L=()+1",
        "@L=(),1",
        ".BAD:=@H(1)",
        "^=@L(1)",
        "#=@H(1)",
        "&=p,8 [ AL=@L(1) ]",
        "&=p,8 [ @H=1,2 ]",
    ] {
        let source = format!("?=42 {body}");
        let result = build_and_run(source.as_bytes(), b"");
        assert_eq!(
            result.status.code(),
            Some(if body.starts_with(".BAD") { 3 } else { 2 }),
            "{source}: {result:?}"
        );
        assert!(result.stdout.is_empty(), "{source}: {result:?}");
    }
    for body in [
        "A=@H", "A=@H(", "@L", "@L=", "@L=AL,", "AL=@H(", "AL=@H(A", "AL=@H(AL",
    ] {
        let source = format!("?=42 {body}");
        let mut truncated = ((source.len() + 1) as u16).to_le_bytes().to_vec();
        truncated.extend_from_slice(source.as_bytes());
        let result = build_and_run_input(&truncated);
        assert_eq!(result.status.code(), Some(1), "{source}: {result:?}");
        assert!(result.stdout.is_empty(), "{source}");
        let result = build_and_run(source.as_bytes(), b"");
        assert_eq!(result.status.code(), Some(2), "{source}: {result:?}");
        assert!(result.stdout.is_empty(), "{source}");
    }
    for (body, status) in [
        ("@L=(", 2),
        ("@L=()", 2),
        ("@L=1,2,3", 2),
        ("AL=1+@L(2)", 2),
        ("@L=1,256 ", 3),
        ("AL=@L(-1)", 3),
    ] {
        let source = format!("?=42 {body}");
        for extra in [0, 1] {
            let mut frame = ((source.len() + extra) as u16).to_le_bytes().to_vec();
            frame.extend_from_slice(source.as_bytes());
            let result = build_and_run_input(&frame);
            assert_eq!(
                result.status.code(),
                Some(status),
                "{source}/{extra}: {result:?}"
            );
            assert!(result.stdout.is_empty());
        }
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn ordinary_byte_selector_errors_and_frame_boundaries() {
    for body in [
        "AHH=1",
        "Ah=1",
        "A H=1",
        "AL(1)",
        "AL=",
        "AL=(1",
        "AL=()+1",
        "AL=(),1",
        "B=AHH",
        "B=Ah",
        "B=A H",
        "B=AL(1)",
        "^=AH",
        "#=AL",
        ".X:=AL",
        "&=p,8 [ A=1 ]",
    ] {
        let source = format!("?=42 {body}");
        let result = build_and_run(source.as_bytes(), b"");
        assert_eq!(result.status.code(), Some(2), "{source}: {result:?}");
        assert!(result.stdout.is_empty());
    }
    for source in ["?=A", "?=AH", "AH", "AH=", "AH=:(", "AL=1"] {
        let mut truncated = ((source.len() + 1) as u16).to_le_bytes().to_vec();
        truncated.extend_from_slice(source.as_bytes());
        let result = build_and_run_input(&truncated);
        assert_eq!(result.status.code(), Some(1), "{source}: {result:?}");
        assert!(result.stdout.is_empty());
        let result = build_and_run(source.as_bytes(), b"");
        let expected = if source.starts_with('?') || source == "AL=1" {
            0
        } else {
            2
        };
        assert_eq!(result.status.code(), Some(expected), "{source}: {result:?}");
        if source.starts_with('?') {
            assert_eq!(result.stdout, b"0", "{source}: {result:?}");
        }
    }
    for source in ["?=42 A", "?=42 p"] {
        let mut truncated = ((source.len() + 1) as u16).to_le_bytes().to_vec();
        truncated.extend_from_slice(source.as_bytes());
        for result in [
            build_and_run_input(&truncated),
            build_and_run(source.as_bytes(), b""),
        ] {
            assert_eq!(result.status.code(), Some(2), "{source}: {result:?}");
            assert!(result.stdout.is_empty(), "{source}: {result:?}");
        }
    }
    for (suffix, eof_status) in [
        ("AH", 2),
        ("AH=", 2),
        ("AH=:(", 2),
        ("AH=.", 2),
        ("AH=.N", 2),
        ("AH=-", 3),
    ] {
        let source = format!("?=42 {suffix}");
        let mut truncated = ((source.len() + 1) as u16).to_le_bytes().to_vec();
        truncated.extend_from_slice(source.as_bytes());
        for (result, expected) in [
            (build_and_run_input(&truncated), 1),
            (build_and_run(source.as_bytes(), b""), eof_status),
        ] {
            assert_eq!(result.status.code(), Some(expected), "{source}: {result:?}");
            assert!(result.stdout.is_empty(), "{source}: {result:?}");
        }
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn ordinary_selector_writes_preserve_every_other_cell() {
    for target in 0..26 {
        for high in [false, true] {
            let mut cells: Vec<u16> = (0..26).map(|i| 0x1000 + i * 0x101).collect();
            let mut source = String::new();
            for (i, value) in cells.iter().enumerate() {
                source.push_str(&format!("{}=${value:04X} ", char::from(b'A' + i as u8)));
            }
            let byte = 0x80 + target as u16;
            let letter = char::from(b'A' + target as u8);
            source.push_str(&format!("{letter}{}={byte} ", if high { 'H' } else { 'L' }));
            cells[target] = if high {
                (cells[target] & 0xff) | (byte << 8)
            } else {
                (cells[target] & 0xff00) | byte
            };
            let mut expected = String::new();
            for (i, value) in cells.iter().enumerate() {
                source.push_str(&format!("?={} ?=\",\" ", char::from(b'A' + i as u8)));
                expected.push_str(&format!("{},", *value as i16));
            }
            let result = build_and_run(source.as_bytes(), b"");
            assert_eq!(result.status.code(), Some(0), "{letter} {high}: {result:?}");
            assert_eq!(
                String::from_utf8_lossy(&result.stdout),
                expected,
                "{letter} {high}"
            );
        }
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn ordinary_selector_read_checks_value_stack_capacity() {
    let source = format!("A=$1200 {} ?=AH ?=\",\" ?=~", "~=7 ".repeat(15));
    let result = build_and_run(source.as_bytes(), b"");
    assert_eq!(result.status.code(), Some(0), "{result:?}");
    assert_eq!(result.stdout, b"18,7");

    let source = format!("?=42 {} ?=AH", "~=7 ".repeat(16));
    let result = build_and_run(source.as_bytes(), b"");
    assert_eq!(result.status.code(), Some(2), "{result:?}");
    assert_eq!(result.stdout, b"42");
    let source = format!("?=42 {} ?=~", "~=7 ".repeat(16));
    let control = build_and_run(source.as_bytes(), b"");
    assert_eq!(control.status.code(), Some(0), "{control:?}");
    assert_eq!(control.stdout, b"427");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn byte_assignment_after_full_cell_stack_or_input_operand() {
    let source = b"A=$1234 W=1,2 AL=WL ?=~ ?=\",\" ?=A ?=\",\" ~=255 W=~+1 AL=WL ?=A ?=\",\" W=$ AL=WL F=$ ?=AL ?=\",\" ?=F ?=\",\" B=99 BH=255+1 BL=0-1 ?=B";
    let result = build_and_run(source, b"AB");
    assert_eq!(result.status.code(), Some(0), "{result:?}");
    assert_eq!(result.stdout, b"1,4610,4608,65,66,255");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn ordinary_byte_selectors_in_procedures_and_control_flow() {
    let source = b".DATA:=[3] @=3,15 A=$1200 B=20 C=0 &=p [ W=(BL+(@(.DATA(CL))&15)) AH=WL ] p=() %=AH==35 [ BL=BL+1 ] *=CL<2 [ CL=CL+1 ] ?=A ?=\",\" ?=B ?=\",\" ?=C";
    let result = build_and_run(source, b"");
    assert_eq!(result.status.code(), Some(0), "{result:?}");
    assert_eq!(result.stdout, b"8960,21,2");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn ordinary_selector_deep_expression_preserves_stack_guard() {
    let source = format!("W={}AH{} AL=WL ?=AL", "(".repeat(15), ")".repeat(15));
    let result = build_and_run(source.as_bytes(), b"");
    assert_eq!(result.status.code(), Some(0), "{result:?}");
    assert_eq!(result.stdout, b"0");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn ordinary_selector_emits_resolved_offsets_before_store() {
    assert_procedure_bytes(
        b"&=p [ AH=BL AL=1 AL=BL AL=AL+1 ZH=:($F000,BL)+:($F001)-:($F002) A=B ]",
        concat!(
            "$A5,<(rt_regs+2),$85,<(rt_regs+1),",
            "$A9,1,$85,<rt_regs,$A5,<(rt_regs+2),$85,<rt_regs,",
            "$A5,<rt_regs,$18,$69,1,$85,<rt_regs,",
            "$A4,<(rt_regs+2),$B9,0,$F0,$18,$6D,1,$F0,$38,$ED,2,$F0,$85,<(rt_regs+51),",
            "$A5,<(rt_regs+2),$A6,<(rt_regs+3),$85,<rt_regs,$86,<(rt_regs+1),$60",
        ),
    );
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn storage_byte_emits_linked_planes_and_only_real_16bit_reads_use_helpers() {
    assert_procedure_bytes(
        b"&=p [ AL=@L(255) BH=@H(BH) @L=1,2 @H=255,BH @L=BH,3 @H=AL,AL ~=@H(1),@L(2) ]",
        concat!(
            "$AD,<(rt_storage+255),>(rt_storage+255),$85,<rt_regs,",
            "$A4,<(rt_regs+3),$B9,<rt_storage,>(rt_storage+256),$85,<(rt_regs+3),",
            "$A9,2,$8D,<(rt_storage+1),>(rt_storage+1),",
            "$A5,<(rt_regs+3),$8D,<(rt_storage+511),>(rt_storage+511),",
            "$A4,<(rt_regs+3),$A9,3,$99,<rt_storage,>rt_storage,",
            "$A4,<rt_regs,$A5,<rt_regs,$99,<rt_storage,>(rt_storage+256),",
            "$A9,1,$A2,0,$20,<rt_push,>rt_push,$20,<rt_load_storage_high,>rt_load_storage_high,",
            "$A9,2,$A2,0,$20,<rt_push,>rt_push,$20,<rt_load_storage_low,>rt_load_storage_low,$60"
        ),
    );
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn direct_assignment_exact_bytes_and_cached_terminators() {
    assert_procedure_bytes(
        b".NN:=$A1F2 &=p [ Z=-258\tA=$3579\rB=.NN; comment\nZ=Z ]",
        concat!(
            "$a9,$fe,$85,<(rt_regs+50),$a9,$fe,$85,<(rt_regs+51),",
            "$a9,$79,$85,<rt_regs,$a9,$35,$85,<(rt_regs+1),",
            "$a9,$f2,$85,<(rt_regs+2),$a9,$a1,$85,<(rt_regs+3),",
            "$a5,<(rt_regs+50),$a6,<(rt_regs+51),$85,<(rt_regs+50),$86,<(rt_regs+51),$60",
        ),
    );
    // At true frame end there is no delimiter byte to consume.
    let full = "~=3 ".repeat(16);
    for tail in ["A=1", "A=B", "A=$AF02", "A=.NN"] {
        expect(&format!(".NN:=3 {full}{tail}"), 0, b"Z");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn direct_assignment_fallbacks_emit_real_stack_operations() {
    const B: &str = "$a5,<(rt_regs+2),$a6,<(rt_regs+3),$20,<rt_push,>rt_push,";
    const BL: &str = "$a5,<(rt_regs+2),$a2,0,$20,<rt_push,>rt_push,";
    const ONE: &str = "$a9,1,$a2,0,$20,<rt_push,>rt_push,";
    const A_STORE: &str = "$a2,0,$20,<rt_store_reg,>rt_store_reg,";
    let expected = format!(
        "{BL}{A_STORE}\
         $a9,99,$a2,0,$20,<rt_push,>rt_push,{A_STORE}{B}{A_STORE}\
         {B}{ONE}$20,<rt_add,>rt_add,{A_STORE}\
         {ONE}$a9,2,$a2,0,$20,<rt_push,>rt_push,{A_STORE}{A_STORE}\
         $20,<rt_read_char,>rt_read_char,{A_STORE}\
         {ONE}$20,<rt_load_storage,>rt_load_storage,{A_STORE}$60"
    );
    assert_procedure_bytes(
        b"&=p [ A=BL A='c' A=(B) A=B+(1) A=1,2 A=~ A=$ A=@(1) ]",
        &expected,
    );
    // A completed nested operand must never be mistaken for the outer RHS.
    expect(
        ".DATA:=[7,8] B=1 @=8,257 A=@(.DATA(B)) C=.DATA(B)+2 ?=A ?=C",
        0,
        b"25710Z",
    );
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn direct_assignment_preserves_prefix_and_other_cells_without_a_push() {
    for depth in [0_u16, 15, 16] {
        let mut cells: Vec<u16> = (0..26).map(|n| 0x2413 + 0x0103 * n).collect();
        let mut source = String::new();
        for (index, value) in cells.iter().enumerate() {
            source.push_str(&format!("{}=${value:04X} ", char::from(b'A' + index as u8)));
        }
        for n in 0..depth {
            source.push_str(&format!("~={} ", 100 + n));
        }
        source.push_str("A=1 Z=B C=C DL=255+1 YH=BL-1 ");
        cells[0] = 1;
        cells[25] = cells[1];
        cells[3] &= 0xff00;
        cells[24] = (cells[24] & 255) | (((cells[1] & 255) - 1) << 8);
        let mut expected = String::new();
        // Drain the existing prefix before any observation that requires a push.
        for n in (0..depth).rev() {
            source.push_str("?=~ ?=\",\" ");
            expected.push_str(&format!("{},", 100 + n));
        }
        for (index, value) in cells.iter().enumerate() {
            source.push_str(&format!("?={} ?=\",\" ", char::from(b'A' + index as u8)));
            expected.push_str(&format!("{value},"));
        }
        expected.push('Z');
        expect(&source, 0, expected.as_bytes());
    }
    for tail in ["A=B+(1)", "A=1,2", "A=BL", "A=(B)", "A='c'"] {
        let source = format!("?=42 {}{tail}", "~=3 ".repeat(16));
        expect(&source, 2, b"42");
    }
    expect("?=42 AL=B", 2, b"");
    expect("?=42 A=~", 1, b"42");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn direct_assignment_does_not_reclassify_reader_or_syntax_failures() {
    for body in ["A=B", "A=1", "A=$1F", "A=.NN"] {
        let source = format!("?=42 .NN:=5 {body}");
        let mut frame = ((source.len() + 1) as u16).to_le_bytes().to_vec();
        frame.extend_from_slice(source.as_bytes());
        let result = build_and_run_input(&frame);
        assert_eq!(result.status.code(), Some(1), "{body}: {result:?}");
        assert!(result.stdout.is_empty());
    }
    // The named-integer scanner has cached transport failure, not a legal
    // terminator. With six bytes left, the old 7-byte push fails first;
    // without that capacity pressure the same cutoff reported source error.
    let source = format!("?=42 .NN:=5 {}A=.NN", "A=1 ".repeat(3070));
    let mut frame = ((source.len() + 1) as u16).to_le_bytes().to_vec();
    frame.extend_from_slice(source.as_bytes());
    let result = build_and_run_input(&frame);
    assert_eq!(result.status.code(), Some(4), "{result:?}");
    assert!(result.stdout.is_empty());
    for (body, status) in [
        ("A=32768", 3),
        ("A=$10000", 3),
        ("A=.MISSING", 2),
        ("A=.NN(1)", 2),
        ("A=B]", 2),
        ("&=p [ A=B]", 2),
        ("A=1)", 2),
        ("A=1,]", 2),
        ("A=1+]", 2),
    ] {
        expect(&format!("?=42 .NN:=5 {body}"), status, b"");
    }
}

fn assert_procedure_bytes(source: &[u8], expected: &str) {
    let root = Path::new(env!("CARGO_MANIFEST_DIR"));
    let basic = fs::read_to_string(root.join("6502/frontend/basic.s")).unwrap();
    let marker = "    jsr cc_complete_owner\n    ldx definition_length";
    assert_eq!(basic.matches(marker).count(), 1);
    let basic = basic.replace(
        marker,
        "    jsr probe_selector_body\n    ldx definition_length",
    );
    let basic = format!(
        "{basic}\n\
         .importzp rt_regs\n\
         .import rt_store_reg, rt_push, rt_storage\n\
         .segment \"ZEROPAGE\"\n\
         probe_selector_ptr: .res 2\n\
         .segment \"RODATA\"\n\
         probe_selector_expected: .byte {expected}\n\
         probe_selector_end:\n\
         .segment \"CODE\"\n\
         probe_selector_body:\n\
             jsr cc_complete_owner\n\
             sta probe_selector_ptr\n\
             stx probe_selector_ptr+1\n\
             ldy #0\n\
         @next:\n\
             lda (probe_selector_ptr),y\n\
             cmp probe_selector_expected,y\n\
             bne @bad\n\
             iny\n\
             cpy #(probe_selector_end-probe_selector_expected)\n\
             bne @next\n\
             rts\n\
         @bad:\n\
             lda #99\n\
             jmp halt\n"
    );
    let mut input = (source.len() as u16).to_le_bytes().to_vec();
    input.extend_from_slice(source);
    let result = build_and_run_custom(
        &input,
        "tests/fixtures/sim65/frontend_basic.s",
        Some(&basic),
        None,
    );
    assert_eq!(result.status.code(), Some(0), "{result:?}");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn indexed_byte_source_frame_end_and_transport_are_distinct() {
    for source in [
        "?=42 &=p,8 [ ~=:($F000,",
        "?=42 &=p,8 [ ~=:($F000,A",
        "?=42 &=p,8 [ ~=:($F000,AL",
        "?=42 &=p,8 [ :=($F000,AL",
        "?=42 &=p,8 [ :=($F000,AL),",
    ] {
        let mut truncated = ((source.len() + 1) as u16).to_le_bytes().to_vec();
        truncated.extend_from_slice(source.as_bytes());
        let transport = build_and_run_input(&truncated);
        assert_eq!(transport.status.code(), Some(1), "{source}: {transport:?}");
        assert!(transport.stdout.is_empty(), "{source}: {transport:?}");
        let frame = build_and_run(source.as_bytes(), b"");
        assert_eq!(frame.status.code(), Some(2), "{source}: {frame:?}");
        assert!(frame.stdout.is_empty(), "{source}: {frame:?}");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn integer_declaration_long_expression_uses_bounded_stack() {
    let source = format!(".TOTAL:=1{} ?=.TOTAL", "+1".repeat(1000));
    expect(&source, 0, b"1001Z");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn mixed_constant_table_survives_failed_lookup_chain() {
    let basic =
        fs::read_to_string(Path::new(env!("CARGO_MANIFEST_DIR")).join("6502/frontend/basic.s"))
            .unwrap();
    let basic = inject_constant_table_probe(
        &basic,
        &[("GOOD", 0, 7), ("DATA", 1, 3), ("OTHER", 0, 9)],
        2,
    );
    let source = b"?=42 .GOOD:=7 .DATA:=[1,2,3] .OTHER:=.GOOD+2 .BAD:=.OTHER+.GOOD+.MISSING";
    let mut input = (source.len() as u16).to_le_bytes().to_vec();
    input.extend_from_slice(source);
    let result = build_and_run_custom(
        &input,
        "tests/fixtures/sim65/frontend_basic.s",
        Some(&basic),
        None,
    );
    assert_eq!(result.status.code(), Some(98), "{result:?}");
    assert!(result.stdout.is_empty(), "{result:?}");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn full_constant_table_survives_failed_declarations_and_references() {
    let original =
        fs::read_to_string(Path::new(env!("CARGO_MANIFEST_DIR")).join("6502/frontend/basic.s"))
            .unwrap();
    for (count, invalid, status) in [
        (127, ".BAD:=32768", 3),
        (128, ".N0:=7", 2),
        (128, "A=.MISSING", 2),
        (128, ".ABCDEFGHIJKLMNOPQ:=1", 2),
        (128, ".EXTRA:=1", 2),
    ] {
        let entries: Vec<_> = (0..count).map(|i| (format!("N{i}"), i as u16)).collect();
        let refs: Vec<_> = entries
            .iter()
            .map(|(name, value)| (name.as_str(), 0, *value))
            .collect();
        let basic = inject_constant_table_probe(&original, &refs, status);
        let definitions: String = (0..count).map(|i| format!(".N{i}:={i}\n")).collect();
        let source = format!("?=42\n{definitions}{invalid}\n");
        let mut input = (source.len() as u16).to_le_bytes().to_vec();
        input.extend_from_slice(source.as_bytes());
        let result = build_and_run_custom(
            &input,
            "tests/fixtures/sim65/frontend_basic.s",
            Some(&basic),
            None,
        );
        assert!(result.status.code() == Some(98), "{invalid}: {result:?}");
        assert!(result.stdout.is_empty(), "{invalid}: {result:?}");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn micro_trek_passes_the_old_constant_limit() {
    let root = Path::new(env!("CARGO_MANIFEST_DIR"));
    let source = fs::read(root.join("examples/micro_trek.vtl")).unwrap();
    let mut input = (source.len() as u16).to_le_bytes().to_vec();
    input.extend_from_slice(&source);
    input.extend_from_slice(b"0\n");
    let result = build_and_run_custom(
        &input,
        "tests/fixtures/sim65/frontend_basic.s",
        None,
        Some(0),
    );
    assert_eq!(result.status.code(), Some(0), "{result:?}");
    assert!(result.stdout.starts_with(b"IT IS STARDATE"), "{result:?}");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn basic_source_compiles_and_executes() {
    expect("", 0, b"Z");
    expect("A=40", 0, b"Z");
    expect("A=40 ?=A", 0, b"40Z");
    expect("A=40\nA=A+2\n?=A", 0, b"42Z");
    expect("?=()", 0, b"\nZ");
    expect("?=() ?=()", 0, b"\n\nZ");
    expect("~=42 ?=() ?=~", 0, b"\n42Z");
    expect("?=1 ?=() ?=2", 0, b"1\n2Z");
    expect("?=(42)", 0, b"42Z");
    expect("?=(1)+2", 0, b"3Z");
    expect("?=() ; comment\n?=7", 0, b"\n7Z");
    expect("?=1 ?=2 A=3 ?=A ?=4", 0, b"1234Z");
    expect("&=p [ ] p=()", 0, b"Z");
    expect("&=p [ ?=~ ] p=42", 0, b"42Z");
    expect("&=p [ ?=~ ] p=(40+2)", 0, b"42Z");
    expect("&=p [ ?=~ ?=~ ] p=10,42", 0, b"4210Z");
    expect("&=p [ ] &=q [ ] p=() q=()", 0, b"Z");
    expect("&=p [ ?=1 ] &=q [ ?=2 ] q=() p=()", 0, b"21Z");
    expect("&=p [ ?=1 ] &=q [ p=() ] q=()", 0, b"1Z");
    expect(".VALUE:=42 &=p [ ?=.VALUE ] p=()", 0, b"42Z");
    expect("~=42 &=p [ ] p=~ ?=~", 0, b"42Z");
    expect("A=0 &=p [ A=A+1 ] p=() ?=A", 0, b"1Z");
    expect("&=p [ %=1 [ ?=7 ] ] p=()", 0, b"7Z");
    expect("&=p [ A=0 *=A<2 [ A=A+1 ] ?=A ] p=()", 0, b"2Z");
    expect("&=p [ #=3 ?=1 ^=3 ?=9 ] p=()", 0, b"9Z");
    expect("&=p [ ^=3 ?=9 ] ^=3 ?=8 p=()", 0, b"89Z");
    expect("?=1 &=p [ ?=8 ] ?=2 p=() ?=3", 0, b"1283Z");
    expect("&=p [ ?=1 ] ?=2 &=q [ ?=3 ] ?=4 q=() p=()", 0, b"2431Z");
    expect("&=p [ ?=1 #=() ; return\n ?=9 ] p=() ?=2", 0, b"12Z");
    expect(
        "&=p [ %=1 [ *=1 [ %=1 [ ?=3 #=() ] ] ] ?=9 ] p=() ?=4",
        0,
        b"34Z",
    );
    expect("&=p [ %=0 [ #=() ] ?=5 ] p=() ?=6", 0, b"56Z");
    expect(
        "~=11 &=p [ A=7 @=3,9 ?=\"x\" ~=42 ~=43 #=() A=99 @=3,8 ?=\"bad\" ~=99 ] p=() B=~ C=~ D=~ ?=B ?=C ?=D ?=A ?=@(3)",
        0,
        b"x43421179Z",
    );
    expect("#=() ?=9 &=p [ ] B=7 ?=B", 0, b"7Z");
    expect("#=()", 0, b"Z");
    expect("&=p [ ?=() ] p=()", 0, b"\nZ");
    expect("%=1 [ ?=() ]", 0, b"\nZ");
    expect("A=0 *=A<1 [ ?=() A=A+1 ]", 0, b"\nZ");
    expect("%=1 [ ] ?=7", 0, b"7Z");
    expect("%=1 [ ?=1 ]", 0, b"1Z");
    expect("%=0 [ ?=1 ]", 0, b"Z");
    expect("%=1 [ ?=1 ] [ ?=2 ]", 0, b"1Z");
    expect("%=0 [ ?=1 ] [ ?=2 ]", 0, b"2Z");
    expect("%=1 [ ?=1 ] ; else follows comment\n [ ?=2 ]", 0, b"1Z");
    expect("%=1 [ ] ?=3", 0, b"3Z");
    expect("%=1 [ %=0 [ ?=1 ] [ ?=2 ] ] [ ?=3 ]", 0, b"2Z");
    expect("%=0 [ %=1 [ ?=1 ] ] [ ?=2 ]", 0, b"2Z");
    expect("~=1 %=~ [ ?=7 ]", 0, b"7Z");
    expect("~=0 %=~ [ ?=1 ] [ ?=2 ]", 0, b"2Z");
    expect("~=1 %=~+1 [ ?=3 ]", 0, b"3Z");
    expect("~=1 ~=0 %=~ [ ?=1 ] [ ?=2 ] ?=~", 0, b"21Z");
    expect(
        "~=1 %=~ ; condition continues after comment\n [ ?=8 ]",
        0,
        b"8Z",
    );
    expect("A=0 *=0 [ A=99 ] ?=A", 0, b"0Z");
    expect("A=0 *=A<1 [ A=A+1 ] ?=A", 0, b"1Z");
    expect("A=0 *=A<4 [ A=A+1 ] ?=A", 0, b"4Z");
    expect("A=1 *=A [ A=0 ] ?=A", 0, b"0Z");
    expect("A=-2 *=A [ A=A+1 ] ?=A", 0, b"0Z");
    expect(".LIMIT:=3 A=0 *=(A<.LIMIT) [ A=A+1 ] ?=A", 0, b"3Z");
    expect("A=0 *=A<3*2 [ A=A+1 ] ?=A*4", 0, b"12Z");
    expect("~=1 *=~ [ A=1 ~=0 ] ?=A", 0, b"1Z");
    expect("~=2 *=~-1 [ ~=1 ] ?=A", 0, b"0Z");
    expect("A=0 *=A<3 [ A=A+1 ] A=A+5 ?=A", 0, b"8Z");
    // A jump from an inline While body resolves in the surrounding owner's
    // label namespace and reaches the label after the loop.
    expect("A=0 *=A<1 [ #=9 A=99 ] ^=9 ?=A", 0, b"0Z");
    expect("A=0 *=A<2 [ %=1 [ A=A+1 ] ] ?=A", 0, b"2Z");
    expect("A=0 %=1 [ *=A<2 [ A=A+1 ] ] ?=A", 0, b"2Z");
    expect("A=0 *=A<2 [ A=A+1 *=0 [ A=99 ] ] ?=A", 0, b"2Z");
    // Each pending patch must survive both kinds of nested frame, including
    // the replacement of an IF false patch by its else-end patch.
    expect(
        "A=0 %=1 [ *=A<2 [ %=A [ ?=8 ] [ ?=7 ] A=A+1 ] ] [ ?=9 ] ?=A",
        0,
        b"782Z",
    );
    expect(
        "A=0 *=A<2 [ %=A [ *=0 [ ?=9 ] ?=8 ] [ ?=7 ] A=A+1 ] ?=A",
        0,
        b"782Z",
    );
    expect(
        "%=0 [ ?=9 ] [ ?=1 ] *=0 [ ?=9 ] %=1 [ ?=2 ] [ ?=9 ] ?=3",
        0,
        b"123Z",
    );
    expect(
        "&=p [ A=0 %=1 [ *=A<2 [ %=A [ ?=8 ] [ ?=7 ] A=A+1 ] ] [ ?=9 ] ?=A ] p=()",
        0,
        b"782Z",
    );
    let mixed_16 = format!("{}?=9{}", "%=1 [ *=1 [ ".repeat(8), " ]".repeat(16));
    // The innermost statement is unreachable at runtime; all frames are
    // nevertheless compiled and patched. Avoid executing the infinite loops.
    let mixed_16 = mixed_16.replacen("*=1", "*=0", 1);
    expect(&mixed_16, 0, b"Z");
    expect(".VALUE:=42 %=1 [ ?=.VALUE ]", 0, b"42Z");
    expect("%=1 [ #=2 ?=1 ^=2 ?=8 ]", 0, b"8Z");
    let nested_16 = format!("{}?=9{}", "%=1 [ ".repeat(16), " ]".repeat(16));
    expect(&nested_16, 0, b"9Z");
    let nested_while_16 = format!("{}?=9{}", "*=0 [ ".repeat(16), " ]".repeat(16));
    expect(&nested_while_16, 0, b"Z");
    // Keep expression grouping at its independent limit while all sixteen
    // While frames are active during source compilation.
    let mut nested_while_grouping = "*=0 [ ".repeat(15);
    nested_while_grouping.push_str(&format!("*={}0{} [ ]", "(".repeat(16), ")".repeat(16)));
    nested_while_grouping.push_str(&" ]".repeat(15));
    expect(&nested_while_grouping, 0, b"Z");
    let grouped_condition = format!("%={}1{} [ ?=9 ]", "(".repeat(16), ")".repeat(16));
    expect(&grouped_condition, 0, b"9Z");
    expect("A=2+3*4 ?=A $=65", 0, b"20AZ");
    expect("A=2+(3*4) ?=A", 0, b"14Z");
    expect("@=10,42 ?=@(10)", 0, b"42Z");
    expect("~=40 A=~+2 ?=A", 0, b"42Z");
    expect("~=10,20 @=~ ?=@(10)", 0, b"20Z");
    expect("?=-32768 ?=32767", 0, b"-3276832767Z");
    expect("?=2==2 ?=2!=3 ?=2<3 ?=2<=2 ?=3>2 ?=3>=3", 0, b"111111Z");
    expect("?=2==3 ?=2!=2 ?=3<2 ?=3<=2 ?=2>3 ?=2>=3", 0, b"000000Z");
    expect("?=7/2 ?=7%2 ?=3-8", 0, b"31-5Z");
    expect(".BOARD_BASE:=16 A=.BOARD_BASE+2 ?=A", 0, b"18Z");
    expect(".NEG_ONE:=-1 A=.NEG_ONE ?=A", 0, b"-1Z");
    // The first jump reaches END; the later backward jump is compiled and
    // patched but remains unreachable, keeping this fixture finite.
    expect(
        ".LOOP:=1 .END:=2 A=.LOOP #=.END ^=.LOOP #=.LOOP ^=.END ?=A",
        0,
        b"1Z",
    );
    expect("#=32767 ^=32767 #=0 ^=0 ?=7", 0, b"7Z");
    expect(
        ".SAME_ONE:=1 .SAME_TWO:=1 A=.SAME_ONE+.SAME_TWO ?=A",
        0,
        b"2Z",
    );
    expect(".ABCDEFGHIJKLMNOP:=32767 ?=.ABCDEFGHIJKLMNOP", 0, b"32767Z");
    expect(
        ".C0:=100 .C1:=101 .C2:=102 .C3:=103 .C4:=104 .C5:=105 .C6:=106 .C7:=107 .C8:=108 .C9:=109 .C10:=110 .C11:=111 .C12:=112 .C13:=113 .ABCDEFGHIJKLMNOP:=114 .C15:=115 ?=.C0 ?=.C7 ?=.C13 ?=.ABCDEFGHIJKLMNOP ?=.C15",
        0,
        b"100107113114115Z",
    );
    expect(".ZERO:=0 ?=2==2", 0, b"1Z");
    expect("A=1 ; a comment\n\tA=A+1 ?=A", 0, b"2Z");
    let long_source = format!("{}?=42", " ".repeat(254));
    expect(&long_source, 0, b"42Z");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn malformed_source_never_starts_runtime() {
    for source in [
        "#=",
        "#=!",
        "#=(1)",
        "#=()x",
        "^=()",
        "?=42 #=()x",
        "A=",
        "A=()",
        "?=( )",
        "?=()?=1",
        "?=(",
        "?=()+1",
        "A=32768",
        "A=-32769",
        "A=1+",
        "A=1+~",
        "A=(~+1)",
        "A=1,~+1",
        "[=1",
        "A=[",
        "A=[+1",
        "A=Q(1)",
        "A=@(1",
        "A=1 garbage",
        "?=7 A=",
        "?=1 ?=",
        "A=1+z",
        "A=.BEFORE\n.BEFORE:=1",
        ".DUP:=1 .DUP:=2",
        ".A:=1",
        ".aB:=1",
        ".AB$:=1",
        ".ABCDEFGHIJKLMNOPQ:=1",
        ".LOW:=-32769",
        ".HIGH:=32768",
        ".EXPR:=1+2+.MISSING",
        ".REF:=OTHER",
        "A=UNKNOWN",
        "&=",
        "&=P [ ]",
        "&=p[ ]",
        "&=p",
        "&=p [",
        "&=p []",
        "&=p [ ?=1",
        "&=p [ &=q [ ] ]",
        "?=7 &=p: [ ]",
        "?=7 p:()",
        "&=p [ %=1 [ &=q [ ] ] ]",
        "&=p [ ^=1 #=2 ]",
        "#=2 &=p [ ] ^=2",
        "?=7 &=p [ A= ]",
        "p=() &=p [ ]",
        "&=p [ ] &=p [ ]",
        "&=p [ p=() ]",
        "&=p [ q=() ] &=q [ ]",
        "p=1",
        "^=",
        "#=",
        "^=12x",
        "#=UNKNOWN",
        "%=1 A=2",
        "%=1 [ A=2",
        "%=1 [ ] [ A=",
        "%=1 [ ] [",
        "%= [ ]",
        "%=~",
        "%=1[ ?=1 ]",
        "%=1 []",
        "%=1 [?=1 ]",
        "%=1 [ ?=1 ][ ?=2 ]",
        "%=1+~ [ ?=1 ]",
        "%=(~) [ ?=1 ]",
        "%=1 [ ]?=3",
        "%=1 [ ?=1]",
        "*=",
        "*=1",
        "*=() [ ~=0 ] [ A=1 ]",
        "*=() [ ] [ ]",
        "*=1",
        "*=1 A=1",
        "*=1 [ A=1",
        "*=1 [ A= ]",
        "*=0[ ]",
        "*=0 [A=1 ]",
        "*=0 [ A=1]",
        "*=0 [ ] [ ]",
        "*=A+ [ ]",
        "[ ]",
        "]",
        "%=1 [ ] ]",
        ".NEG:=-1 ^=.NEG",
        "^=-1",
        "#=32768",
        "^=32768",
        "^=12 ^=12",
        "#=12",
    ] {
        expect(
            source,
            if source == "^=12 ^=12" || source == "#=12" {
                4
            } else if source.contains("3276")
                || source.contains("32768")
                || source == ".REF:=OTHER"
                || source == ".NEG:=-1 ^=.NEG"
                || source == "^=-1"
            {
                3
            } else if source == "&=p [ ^=1 #=2 ]"
                || source == "p=() &=p [ ]"
                || source == "&=p [ p=() ]"
                || source == "&=p [ q=() ] &=q [ ]"
                || source == "#=2 &=p [ ] ^=2"
                || source == "p=1"
            {
                4
            } else {
                2
            },
            b"",
        );
    }
    expect("%=~ [ ?=1 ]", 1, b"");
    let nested_17 = format!("{}?=9{}", "%=1 [ ".repeat(17), " ]".repeat(17));
    expect(&nested_17, 2, b"");
    let nested_while_17 = format!("{}?=9{}", "*=0 [ ".repeat(17), " ]".repeat(17));
    expect(&nested_while_17, 2, b"");
    let mixed_17 = format!("{}%=1 [ ?=9 ]{}", "%=1 [ *=0 [ ".repeat(8), " ]".repeat(16));
    expect(&mixed_17, 2, b"");
    expect("?=7 %=1 [ *=0 [ %=1 [ ] [", 2, b"");
    let mut too_many_labels = String::new();
    for label in 0..33 {
        too_many_labels.push_str(&format!("^={label} "));
    }
    expect(&too_many_labels, 4, b"");

    let mut too_many_fixups = String::new();
    for label in 0..33 {
        too_many_fixups.push_str(&format!("#={label} "));
    }
    expect(&too_many_fixups, 4, b"");
    let source = format!("?=7 {}", "A=1 ".repeat(3100));
    expect(&source, 4, b"");
    let mut driver_arena_full = "A=(1) ".repeat(2047);
    driver_arena_full.push_str("?=7 #=1 ^=1 #=2 ^=2");
    expect(&driver_arena_full, 4, b"");
    let source = format!("{}A=~ A=~", "A=1 ".repeat(3072));
    expect(&source, 4, b"");
    let truncated = build_and_run_input(&[4, 0, b'?', b'=', b'1']);
    assert_eq!(truncated.status.code(), Some(1), "{truncated:?}");
    assert!(truncated.stdout.is_empty(), "{truncated:?}");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn bitwise_operators_work_in_expressions_and_evaluate_both_operands() {
    expect(
        concat!(
            "A=1|2&4 B=1|(2&4) C=2+3&1 D=(128&128)!=0 ",
            "~=5 E=~^3 @=1|2,42 F=@(7&3) %=1&1 [ G=9 ] ",
            "H=$CAFE&$00FF I=$8000|$1 J=$ACE1^$FFFF ",
            "&=p [ K=7 ] p=() #=1 K=99 ^=1 L=1!=2 M=B^-1 ",
            "?=A ?=\",\" ?=B ?=\",\" ?=C ?=\",\" ?=D ?=\",\" ",
            "?=E ?=\",\" ?=F ?=\",\" ?=G ?=\",\" ?=H ?=\",\" ",
            "?=I ?=\",\" ?=J ?=\",\" ?=K ?=\",\" ?=L ?=\",\" ?=M"
        ),
        0,
        b"0,1,1,1,6,42,9,254,-32767,21278,7,1,-2Z",
    );
    let output = build_and_run_read_char(
        b"A=($*256)|$ B=0&$ C=-1|$ D=$^$ E=$ F=$ ?=A ?=\",\" ?=B ?=\",\" ?=C ?=\",\" ?=D ?=\",\" ?=E ?=\",\" ?=F",
        &[1, 2, 3, 4, 5, 6, 7, 8],
    );
    assert_eq!(output.status.code(), Some(0), "{output:?}");
    assert_eq!(output.stdout, b"258,0,-1,3,7,8", "{output:?}");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn invalid_bitwise_forms_fail_before_runtime() {
    for source in [
        "A=&",
        "A=|",
        "A=^",
        "A=1&",
        "A=1|",
        "A=1^",
        "A=1&&2",
        "A=1||2",
        "A=1^^2",
        "A=&1",
        "A=|1",
        "A=^1",
        "|1",
        ".MASK:=1|2",
        ".MASK:=$1|$2",
        ".DATA:=[1&2]",
        "^=1|2",
        "#=1^2",
    ] {
        let result = build_and_run(format!("?=42 {source}").as_bytes(), b"Z");
        assert!(!result.status.success(), "{source}: {result:?}");
        assert!(result.stdout.is_empty(), "{source}: {result:?}");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn hexadecimal_literals_share_cell_and_existing_input_semantics() {
    expect(
        "?=$0 ?=$A ?=$00FF ?=$7FFF ?=$8000 ?=$ACE1 ?=$CAFE ?=$FFFF",
        0,
        b"01025532767-32768-21279-13570-1Z",
    );
    expect(
        ".NUM:=$FFFF+$1 .DATA:=[$0,10,$00FF] ?=.NUM ?=.DATA(1) ?=.DATA(2)",
        0,
        b"010255Z",
    );
    expect("#=$10 ?=9 ^=$10 ?=$A+1 %=($A==10) [ ?=7 ]", 0, b"117Z");
    expect("^=$7FFF ; $FFFF is a comment", 0, b"Z");
    let output = build_and_run_read_char(b"$=$41 A=$+1 B=$==65 ?=A ?=B ?=$", &[64, 65, 66]);
    assert_eq!(output.status.code(), Some(0), "{output:?}");
    assert_eq!(output.stdout, b"A65166", "{output:?}");
    let output = build_and_run_read_char(b"$=$ $=$41", b"B");
    assert_eq!(output.status.code(), Some(0), "{output:?}");
    assert_eq!(output.stdout, b"BA", "{output:?}");
    let output = build_and_run_read_char(b"A=$41 ?=A B=$", b"Z");
    assert_eq!(output.status.code(), Some(0), "{output:?}");
    assert_eq!(output.stdout, b"65", "{output:?}");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn malformed_hexadecimal_literals_fail_before_runtime() {
    for source in [
        "A=$00000",
        "A=$12345",
        "A=$a",
        "A=$1G",
        "A=+$41",
        "A=-$41",
        ".NUM:=$",
        ".NUM:=$00000",
        ".NUM:=-$1",
        ".DATA:=[$]",
        ".DATA:=[$0100]",
        ".DATA:=[$FFFF]",
        "^=$",
        "#=$",
        "^=$8000",
        "#=$FFFF",
    ] {
        let result = build_and_run(format!("?=42 {source}").as_bytes(), b"Z");
        assert!(!result.status.success(), "{source}: {result:?}");
        assert!(result.stdout.is_empty(), "{source}: {result:?}");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn primary_read_waits_discards_nul_and_maps_ff_and_eof() {
    let output = build_and_run_read_char(
        b"A=$ B=$ C=$ D=$ E=$ ?=A ?=B ?=C ?=D ?=E",
        &[0, 0x7f, 0x80, 0xff],
    );
    assert_eq!(output.status.code(), Some(0), "{output:?}");
    assert_eq!(output.stdout, b"127128255-1-1", "{output:?}");

    let output = build_and_run_read_char(b"A=$ ?=A", &[0, 0, b'A']);
    assert_eq!(output.status.code(), Some(0), "{output:?}");
    assert_eq!(output.stdout, b"65", "{output:?}");

    let output = build_and_run_read_char(b"A=$ ?=A", &[]);
    assert_eq!(output.status.code(), Some(0), "{output:?}");
    assert_eq!(output.stdout, b"-1", "{output:?}");

    let output = build_and_run_read_char(b"A=$ ?=A", &[0, 0]);
    assert_eq!(output.status.code(), Some(0), "{output:?}");
    assert_eq!(output.stdout, b"-1", "{output:?}");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn primary_read_works_in_expressions_and_preserves_character_write() {
    let output = build_and_run_read_char(b"?=$ ?=$", &[65, 66]);
    assert_eq!(output.status.code(), Some(0), "{output:?}");
    assert_eq!(output.stdout, b"6566", "{output:?}");

    let output = build_and_run_read_char(b"A=1+$ B=($) ?=A ?=B $=A $=0", &[41, 42]);
    assert_eq!(output.status.code(), Some(0), "{output:?}");
    assert_eq!(output.stdout, b"4242*\0", "{output:?}");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn primary_read_compile_failure_does_not_start_runtime() {
    let output = build_and_run_read_char(b"A=$+", b"Z");
    assert_eq!(output.status.code(), Some(2), "{output:?}");
    assert_eq!(output.stdout, b"", "{output:?}");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn removed_template_forms_fail_before_runtime() {
    for form in removed_templates::FORMS {
        expect(&format!("?=9 {form} ?=99"), 2, b"");
    }
    expect("&=a [ ?=7 ] a=()", 0, b"7Z");
}

fn stack_fixture() -> String {
    format!(
        "%=0 [ {}A={}0+0{}{} ?=A",
        "%=1 [ ".repeat(15),
        "0+(".repeat(16),
        ")".repeat(16),
        " ]".repeat(16)
    )
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn byte_parser_stack_guard_checks_each_entry_at_boundary() {
    for source in [
        "?=42 &=p,8 [ ~=1+2 AL=AL ] p=()",
        ".BASE:=-4096 ?=42 &=p,8 [ ~=:(.BASE,AL) :=(.BASE,ZL),~ ] p=()",
    ] {
        for entry in ["byte_block", "byte_stmt", "byte_arg", "byte_number"] {
            for observed in [24, 25] {
                let basic = stack_probe_basic();
                let marker = format!("{entry}:\n    compile_stack_guard\n");
                assert_eq!(basic.matches(&marker).count(), 1, "{entry}");
                // Inject only the selected comparison; the real S and frames stay
                // untouched, and all other guards continue to run normally.
                let check = format!(
                    "{entry}:\n    ldx #{observed}\n    cpx #25\n    bcs :+\n    jmp compile_stack_exhausted\n:\n    compile_stack_guard\n"
                );
                let result = run_stack_probe(source, &basic.replace(&marker, &check));
                assert_eq!(
                    result.status.code(),
                    Some(if observed == 24 { 132 } else { 0 }),
                    "{entry}: {result:?}"
                );
                assert_eq!(
                    result.stdout,
                    if observed == 24 {
                        b"".as_slice()
                    } else {
                        b"42".as_slice()
                    },
                    "{entry}"
                );
            }
        }
        for (start, end, marker) in [
            (
                "byte_block:",
                "byte_require_input:",
                "@next:\n    compile_stack_guard\n",
            ),
            (
                "byte_stmt:",
                "byte_operator_chars:",
                "byte_operators:\n    compile_stack_guard\n",
            ),
        ] {
            for observed in [24, 25] {
                let mut basic = stack_probe_basic();
                let begin = basic.find(start).unwrap();
                let finish = basic[begin..].find(end).unwrap() + begin;
                let section = &basic[begin..finish];
                assert_eq!(section.matches(marker).count(), 1);
                let check = marker.replace(
                "    compile_stack_guard\n",
                &format!("    ldx #{observed}\n    cpx #25\n    bcs :+\n    jmp compile_stack_exhausted\n:\n    compile_stack_guard\n"),
            );
                let updated = section.replace(marker, &check);
                basic.replace_range(begin..finish, &updated);
                let result = run_stack_probe(source, &basic);
                assert_eq!(
                    result.status.code(),
                    Some(if observed == 24 { 132 } else { 0 }),
                    "{marker}: {result:?}"
                );
                assert_eq!(
                    result.stdout,
                    if observed == 24 {
                        b"".as_slice()
                    } else {
                        b"42".as_slice()
                    },
                    "{marker}"
                );
            }
        }
    }
}

// Instrument only a temporary assembly copy. No test switches or symbols are
// added to the production ABI, and no probe pushes change the observed S.
fn stack_probe_basic() -> String {
    let root = Path::new(env!("CARGO_MANIFEST_DIR"));
    let basic = fs::read_to_string(root.join("6502/frontend/basic.s")).unwrap();
    let basic = basic.replace(".segment \"BSS\"", ".segment \"BSS\"\naudit_min: .res 1");
    let basic = basic.replace(
        "fe_compile_run:\n",
        "fe_compile_run:\n    lda #$a5\n    ldx #24\n:\n    sta $0100,x\n    dex\n    bpl :-\n    lda #255\n    sta audit_min\n",
    );
    let basic = basic.replace(
        "    tsx\n    cpx #25",
        "    tsx\n    cpx audit_min\n    bcs :+\n    stx audit_min\n:\n    cpx #25",
    );
    let fatal = "compile_stack_exhausted:\n    lda #4\n    sta fe_compile_status\n";
    assert_eq!(basic.matches(fatal).count(), 1);
    basic.replace(
        fatal,
        &format!("{fatal}    lda audit_min\n    jeq audit_failed\n    ldx #24\n:\n    lda $0100,x\n    cmp #$a5\n    jne audit_failed\n    dex\n    bpl :-\n"),
    ) + "\n.segment \"CODE\"\naudit_failed:\n    lda #99\n    jmp halt\n"
}

fn run_stack_probe(source: &str, basic: &str) -> Output {
    let mut input = (source.len() as u16).to_le_bytes().to_vec();
    input.extend_from_slice(source.as_bytes());
    build_and_run_custom(&input, "6502/target/sim65_cli.s", Some(basic), None)
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn compile_stack_guard_comparison_boundary_preserves_operand_modes() {
    for (source, expected) in [
        ("~=40 ?=~+2", b"42".as_slice()),
        ("A=$1234 Z=A ?=Z", b"4660".as_slice()),
        (".BASE:=-4096 :=.BASE,0 ?=:(.BASE+@(0))", b"0".as_slice()),
    ] {
        for observed in [24, 25] {
            // Change the comparison input, never TXS or the live return frames.
            // Both the value-first and stack-root operand entry branches execute.
            let basic = stack_probe_basic()
                .replace("    cpx #25", &format!("    ldx #{observed}\n    cpx #25"));
            let result = run_stack_probe(source, &basic);
            assert_eq!(
                result.status.code(),
                Some(if observed == 24 { 132 } else { 0 }),
                "{result:?}"
            );
            assert_eq!(
                result.stdout,
                if observed == 24 {
                    b"".as_slice()
                } else {
                    expected
                }
            );
        }
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn compile_stack_guard_halts_deep_sources_before_runtime_or_wrap() {
    let cases = [
        (
            "statement",
            format!("?=9 {}A=1{}", "%=1 [ ".repeat(16), " ]".repeat(16)),
        ),
        (
            "required_block",
            format!("?=9 {}A=1{}", "%=1 [ ".repeat(16), " ]".repeat(16)),
        ),
        (
            "operand",
            format!("?=9 %=0 [ A={}0{} ]", "0+(".repeat(16), ")".repeat(16)),
        ),
        (
            "value",
            format!("?=9 %=0 [ A={}0{} ]", "0+(".repeat(16), ")".repeat(16)),
        ),
    ];
    for (entry, source) in cases {
        let mut basic = stack_probe_basic();
        let baseline = run_stack_probe(&source, &basic);
        assert_eq!(baseline.status.code(), Some(0), "{baseline:?}");
        assert_eq!(baseline.stdout, b"9");
        let check = "    tsx\n    cpx #200\n    bcs :+\n    jmp compile_stack_exhausted\n:\n";
        // Operand's first BNE must consume the incoming Z before any probe.
        let marker = if entry == "operand" {
            "operand:\n    bne @operators\n    compile_stack_guard\n".to_owned()
        } else {
            format!("{entry}:\n    compile_stack_guard\n")
        };
        assert_eq!(basic.matches(&marker).count(), 1);
        basic = basic.replace(&marker, &format!("{marker}{check}"));
        basic = basic.replace("    jsr rt_init", "    jmp audit_failed");
        let result = run_stack_probe(&source, &basic);
        assert_eq!(result.status.code(), Some(132), "{entry}: {result:?}");
        assert!(result.stdout.is_empty(), "{result:?}");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn compile_stack_guard_halts_deep_selector_before_runtime() {
    for source in [
        format!("?=9 W={}AH{} AL=WL", "0+(".repeat(15), ")".repeat(15)),
        format!("?=9 W={}@H(0){} @L=0,WL", "0+(".repeat(14), ")".repeat(14)),
    ] {
        let mut basic = stack_probe_basic();
        let baseline = run_stack_probe(&source, &basic);
        assert_eq!(baseline.status.code(), Some(0), "{baseline:?}");
        assert_eq!(baseline.stdout, b"9");
        let marker = "value:\n    compile_stack_guard\n";
        assert_eq!(basic.matches(marker).count(), 1);
        basic = basic.replace(
            marker,
            &format!(
                "{marker}    tsx\n    cpx #200\n    bcs :+\n    jmp compile_stack_exhausted\n:\n"
            ),
        );
        basic = basic.replace("    jsr rt_init", "    jmp audit_failed");
        let result = run_stack_probe(&source, &basic);
        assert_eq!(result.status.code(), Some(132), "{result:?}");
        assert!(result.stdout.is_empty(), "{result:?}");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn compile_stack_guard_accepts_201_byte_fixture_and_observes_headroom() {
    let source = stack_fixture();
    assert_eq!(source.len(), 201);
    let basic = stack_probe_basic().replace(
        "@returned:\n",
        "@returned:\n    lda audit_min\n    jmp halt\n",
    );
    let result = run_stack_probe(&source, &basic);
    let minimum = result.status.code().unwrap();
    assert!((25..132).contains(&minimum), "{result:?}");
    assert_eq!(result.stdout, b"0");
    eprintln!("201-byte fixture: minimum guard S={minimum}");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn compile_stack_guard_observes_nested_static_reads() {
    let source = format!(".DATA:=[0] ?={}0{}", ".DATA(".repeat(16), ")".repeat(16));
    let basic = stack_probe_basic().replace(
        "@returned:\n",
        "@returned:\n    lda audit_min\n    jmp halt\n",
    );
    let result = run_stack_probe(&source, &basic);
    let minimum = result.status.code().unwrap();
    assert!((25..255).contains(&minimum), "{result:?}");
    assert_eq!(result.stdout, b"0");
    eprintln!("16 nested static reads: minimum guard S={minimum}");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn compile_stack_guard_observes_nested_byte_and_storage_reads() {
    let source = format!(
        ".BASE:=-4096 :=.BASE,0 ?={}0{}",
        ":(.BASE+@(".repeat(8),
        "))".repeat(8)
    );
    let basic = stack_probe_basic().replace(
        "@returned:\n",
        "@returned:\n    lda audit_min\n    jmp halt\n",
    );
    let result = run_stack_probe(&source, &basic);
    let minimum = result.status.code().unwrap();
    assert!((25..255).contains(&minimum), "{result:?}");
    assert_eq!(result.stdout, b"0");
    eprintln!("8 nested :/@ pairs: minimum guard S={minimum}");
}

// Capture a completed byte owner emitted from source, before any runtime call.
fn capture_wait_owner(source: &str, length: usize) -> Vec<u8> {
    let root = Path::new(env!("CARGO_MANIFEST_DIR"));
    let basic = fs::read_to_string(root.join("6502/frontend/basic.s")).unwrap();
    let marker = "    jsr cc_complete_owner\n    ldx definition_length";
    assert_eq!(basic.matches(marker).count(), 1);
    let basic = basic.replace(
        marker,
        "    jsr probe_wait_owner\n    ldx definition_length",
    );
    let basic = format!(
        "{basic}\n.import serial_out\n.segment \"ZEROPAGE\"\nprobe_wait_ptr: .res 2\n\
         .segment \"CODE\"\nprobe_wait_owner:\n\
             jsr cc_complete_owner\n    sta probe_wait_ptr\n    stx probe_wait_ptr+1\n\
             ldy #0\n@next:\n    tya\n    pha\n\
             lda (probe_wait_ptr),y\n    jsr serial_out\n    pla\n    tay\n\
             iny\n    cpy #{length}\n    bne @next\n    rts\n"
    );
    let mut input = (source.len() as u16).to_le_bytes().to_vec();
    input.extend_from_slice(source.as_bytes());
    input.push(b'Z');
    let output = build_and_run_custom(
        &input,
        "tests/fixtures/sim65/frontend_basic.s",
        Some(&basic),
        None,
    );
    assert_eq!(output.status.code(), Some(0), "{source}: {output:?}");
    assert_eq!(output.stdout.len(), length + 1, "{output:?}");
    assert_eq!(output.stdout[length], b'Z');
    output.stdout[..length].to_vec()
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn byte_wait_source_traces_match_reference() {
    use mos6502::{
        cpu::CPU,
        instruction::Nmos6502,
        memory::{Bus, Memory},
    };
    #[derive(Debug, PartialEq, Eq)]
    enum Access {
        Read(u16, u8),
        Write(u16, u8),
    }
    struct Scripted {
        memory: Memory,
        values: [Vec<u8>; 2],
        counts: [usize; 2],
        trace: Vec<Access>,
    }
    impl Bus for Scripted {
        fn get_byte(&mut self, address: u16) -> u8 {
            if (0xf000..=0xf001).contains(&address) {
                let i = usize::from(address - 0xf000);
                let value = self.values[i][self.counts[i].min(self.values[i].len() - 1)];
                self.counts[i] += 1;
                self.trace.push(Access::Read(address, value));
                value
            } else {
                self.memory.get_byte(address)
            }
        }
        fn set_byte(&mut self, address: u16, value: u8) {
            if (0xf002..=0xf003).contains(&address) {
                self.trace.push(Access::Write(address, value));
            }
            self.memory.set_byte(address, value);
        }
    }
    // This model evaluates the source semantics directly, without decoding 6502 instructions.
    fn reference(reads: [&[u8]; 2]) -> Vec<Access> {
        let mut trace = Vec::new();
        for (i, (mask, condition)) in [(0x40, true), (0x80, false)].into_iter().enumerate() {
            let raw = reads[i]
                .iter()
                .copied()
                .find(|&raw| {
                    trace.push(Access::Read(0xf000 + i as u16, raw));
                    (raw & mask != 0) == condition
                })
                .unwrap();
            trace.push(Access::Write(0xf002 + i as u16, raw));
        }
        trace
    }
    let source = ".ADDR:=$F000 .MASK:=$40 .COND:=1 &=p,8 [ *=.ADDR,.MASK,.COND :=$F002,~ *=$F001,$80,0 :=$F003,~ ]";
    let code = capture_wait_owner(source, 25);
    let reads = [vec![0x80, 0xc1, 0x41], vec![0x80, 0x80, 0x25, 0]];
    let expected = reference([&reads[0], &reads[1]]);
    assert_eq!(
        expected,
        vec![
            Access::Read(0xf000, 0x80),
            Access::Read(0xf000, 0xc1),
            Access::Write(0xf002, 0xc1),
            Access::Read(0xf001, 0x80),
            Access::Read(0xf001, 0x80),
            Access::Read(0xf001, 0x25),
            Access::Write(0xf003, 0x25)
        ]
    );
    let mut memory = Memory::new();
    memory.set_bytes(0x0300, &code);
    let mut cpu = CPU::new(
        Scripted {
            memory,
            values: reads,
            counts: [0; 2],
            trace: Vec::new(),
        },
        Nmos6502,
    );
    cpu.registers.program_counter = 0x0300;
    for _ in 0..100 {
        if cpu.registers.program_counter == 0x0300 + (code.len() - 1) as u16 {
            break;
        }
        cpu.single_step();
    }
    assert_eq!(
        cpu.registers.program_counter,
        0x0300 + (code.len() - 1) as u16
    );
    assert_eq!(cpu.memory.trace, expected);

    // Bound observation on the host: a permanently false condition never
    // reaches either write or the next statement, and introduces no timeout.
    let mut memory = Memory::new();
    memory.set_bytes(0x0300, &code);
    let mut cpu = CPU::new(
        Scripted {
            memory,
            values: [vec![0x80], vec![0]],
            counts: [0; 2],
            trace: Vec::new(),
        },
        Nmos6502,
    );
    cpu.registers.program_counter = 0x0300;
    for _ in 0..20 {
        cpu.single_step();
    }
    assert_eq!(
        cpu.memory.trace,
        vec![
            Access::Read(0xf000, 0x80),
            Access::Read(0xf000, 0x80),
            Access::Read(0xf000, 0x80),
            Access::Read(0xf000, 0x80),
            Access::Read(0xf000, 0x80)
        ]
    );
    assert!(cpu.registers.program_counter < 0x0300 + 9);
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn byte_wait_source_rejects_invalid_input_before_runtime() {
    for (fragment, status) in [
        ("*=$F000,0,1", 3),
        ("*=$F000,-1,1", 3),
        ("*=$F000,257,1", 3),
        ("*=$F000,1,-1", 3),
        ("*=$F000,1,257", 3),
        ("*=$F000,1,$100", 3),
        ("*=65536,1,1", 3),
        ("*=-32769,1,1", 3),
        ("*=($F000,AL),1,1", 2),
        ("*=$F000,1,1,1", 2),
        ("*=$F000,,1", 2),
        ("*=$F000, 1,1", 2),
        ("*=$F000,1, 1", 2),
        ("*=.MISSING,1,1", 2),
        ("*=$F000,.DATA,1", 2),
        ("*=$F000,1,.DATA", 2),
        ("*=$F000,256,1", 3),
        ("*=$F000,$100,1", 3),
        ("*=$F000,1,2", 3),
        ("*=$F000,1,256", 3),
        ("*=$F000 1,1", 2),
        ("*=$F000,1 1", 2),
        ("*=$F000,1,1+1", 2),
        ("*=A,1,1", 2),
        ("*=.DATA,1,1", 2),
        ("*=$F000,1,", 2),
    ] {
        let source = format!(".DATA:=[1] ?=42 &=p,8 [ {fragment} ]");
        let result = build_and_run(source.as_bytes(), b"");
        assert_eq!(result.status.code(), Some(status), "{source}: {result:?}");
        assert!(result.stdout.is_empty(), "{source}: {result:?}");
    }
    for source in [
        "?=42 *=$F000,1,1",
        "?=42 &=p,8 [ *=$F000,1,1 ] ?=",
        "?=42 &=p,8 [ *=$F000,1,",
        ".BASE:=-4096 :=.BASE,64 &=p,8 [ *=.BASE,64,1 ] p=() ?=99 ?=",
    ] {
        let result = build_and_run(source.as_bytes(), b"");
        assert_eq!(result.status.code(), Some(2), "{source}: {result:?}");
        assert!(result.stdout.is_empty(), "{source}: {result:?}");
    }
    for fragment in ["*=.LATER,1,1", "*=$F000,.LATER,1", "*=$F000,1,.LATER"] {
        for declaration in ["", " .LATER:=1"] {
            let source = format!("?=42 &=p,8 [ {fragment} ]{declaration}");
            let result = build_and_run(source.as_bytes(), b"");
            assert_eq!(result.status.code(), Some(2), "{source}: {result:?}");
            assert!(result.stdout.is_empty(), "{source}: {result:?}");
        }
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn byte_wait_source_clear_then_set_same_address() {
    use mos6502::{
        cpu::CPU,
        instruction::Nmos6502,
        memory::{Bus, Memory},
    };
    struct Scripted {
        memory: Memory,
        reads: usize,
        trace: Vec<(char, u16, u8)>,
    }
    impl Bus for Scripted {
        fn get_byte(&mut self, address: u16) -> u8 {
            if address == 0xa000 {
                let value = [0xc0, 0x80, 0x80, 0xc0][self.reads];
                self.reads += 1;
                self.trace.push(('R', address, value));
                value
            } else {
                self.memory.get_byte(address)
            }
        }
        fn set_byte(&mut self, address: u16, value: u8) {
            if address == 0xa002 {
                self.trace.push(('W', address, value));
            }
            self.memory.set_byte(address, value);
        }
    }
    let source = "&=p,8 [ *=$A000,$40,0 *=$A000,$40,1 :=$A002,1 :=$A002,2 ]";
    let code = capture_wait_owner(source, 29);
    assert_eq!(
        &code[..18],
        &[
            0xad, 0x00, 0xa0, 0xaa, 0x29, 0x40, 0xd0, 0xf8, 0x8a, 0xad, 0x00, 0xa0, 0xaa, 0x29,
            0x40, 0xf0, 0xf8, 0x8a
        ]
    );
    let mut memory = Memory::new();
    memory.set_bytes(0x300, &code);
    let mut cpu = CPU::new(
        Scripted {
            memory,
            reads: 0,
            trace: Vec::new(),
        },
        Nmos6502,
    );
    cpu.registers.program_counter = 0x300;
    let mut times = Vec::new();
    for _ in 0..100 {
        if cpu.registers.program_counter == 0x300 + (code.len() - 1) as u16 {
            break;
        }
        let before = cpu.memory.trace.len();
        cpu.single_step();
        if cpu.memory.trace.len() != before {
            times.push(cpu.cycles);
        }
        assert!(times.len() <= 6);
    }
    assert_eq!(
        cpu.registers.program_counter,
        0x300 + (code.len() - 1) as u16
    );
    assert_eq!(
        cpu.memory.trace,
        vec![
            ('R', 0xa000, 0xc0),
            ('R', 0xa000, 0x80),
            ('R', 0xa000, 0x80),
            ('R', 0xa000, 0xc0),
            ('W', 0xa002, 1),
            ('W', 0xa002, 2)
        ]
    );
    let intervals: Vec<_> = times[..4].windows(2).map(|w| w[1] - w[0]).collect();
    let write_delays = [times[4] - times[3], times[5] - times[3]];
    assert_eq!(intervals, [11, 12, 11]);
    assert_eq!(write_delays, [14, 20]);
    eprintln!(
        "actual clear/set: bytes={} read intervals={intervals:?} final read to writes={write_delays:?}",
        code.len()
    );
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn byte_wait_source_operands_and_cell_result() {
    for (address, mask, condition) in [
        (0x35u16, 1u8, 0u8),
        (0x35, 64, 1),
        (0xf000, 128, 0),
        (0xf001, 255, 1),
    ] {
        let source = format!(
            ".ADDR:=${address:04X} .MASK:={mask} .COND:={condition} &=p,8 [ ~=$77 *=.ADDR,.MASK,.COND ]"
        );
        let length = if address < 256 { 11 } else { 12 };
        let code = capture_wait_owner(&source, length);
        let mut expected = vec![0xa9, 0x77];
        if address < 256 {
            expected.extend([0xa5, address as u8]);
        } else {
            expected.extend([0xad, address as u8, (address >> 8) as u8]);
        }
        expected.extend([
            0xaa,
            0x29,
            mask,
            if condition == 0 { 0xd0 } else { 0xf0 },
            if address < 256 { 0xf9 } else { 0xf8 },
            0x8a,
            0x60,
        ]);
        assert_eq!(code, expected, "{source}");
    }
    let source = ".BASE:=-4096 :=.BASE,193 A=4660 &=p,8 [ *=$F000,$40,1 AL=~ :=$F001,~ ] p=() ?=A ?=:(.BASE+1)";
    let result = build_and_run(source.as_bytes(), b"Z");
    assert_eq!(result.status.code(), Some(0), "{result:?}");
    assert_eq!(result.stdout, b"4801193Z");
    // The procedure must leave both existing stack values in order.
    let source = ".BASE:=-4096 :=.BASE,193 &=p,8 [ *=$F000,$40,1 ] ~=42,99 p=() ?=~ ?=~";
    let result = build_and_run(source.as_bytes(), b"Z");
    assert_eq!(result.status.code(), Some(0), "{result:?}");
    assert_eq!(result.stdout, b"9942Z");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn byte_wait_guard_threshold_and_fatal_return() {
    let source = "?=42 &=p,8 [ *=$F000,$40,1 ]";
    for entry in ["byte_stmt", "byte_number"] {
        for observed in [24, 25] {
            let basic = stack_probe_basic();
            let marker = format!("{entry}:\n    compile_stack_guard\n");
            assert_eq!(basic.matches(&marker).count(), 1);
            let check = format!(
                "{entry}:\n    ldx #{observed}\n    cpx #25\n    bcs :+\n    jmp compile_stack_exhausted\n:\n    compile_stack_guard\n"
            );
            let result = run_stack_probe(source, &basic.replace(&marker, &check));
            assert_eq!(
                result.status.code(),
                Some(if observed == 24 { 132 } else { 0 }),
                "{entry}: {result:?}"
            );
            assert_eq!(
                result.stdout,
                if observed == 24 {
                    b"".as_slice()
                } else {
                    b"42".as_slice()
                },
                "{entry}"
            );
        }
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn byte_wait_repeated_calls_preserve_each_snapshot_and_stack() {
    let source = ".BASE:=-4096 :=.BASE,193 ~=42,99 A=7 @=3,9 &=p,8 [ *=-4096,64,1 AL=~ :=($F001,ZL),~ ~=:($F001,ZL) BL=~+1 ] p=() ?=A ?=:(.BASE+1) ?=B :=.BASE,66 p=() ?=A ?=:(.BASE+1) ?=B ?=~ ?=~ ?=@(3)";
    let result = build_and_run(source.as_bytes(), b"Z");
    assert_eq!(result.status.code(), Some(0), "{result:?}");
    assert_eq!(result.stdout, b"19319319466666799429Z");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn byte_wait_frame_end_and_transport_are_distinct() {
    for source in [
        "?=42 &=p,8 [ *=$F000",
        "?=42 &=p,8 [ *=$F000,",
        "?=42 &=p,8 [ *=$F000,64",
        "?=42 &=p,8 [ *=$F000,64,",
        "?=42 &=p,8 [ *=$F000,64,1",
    ] {
        let mut truncated = ((source.len() + 1) as u16).to_le_bytes().to_vec();
        truncated.extend_from_slice(source.as_bytes());
        let transport = build_and_run_input(&truncated);
        assert_eq!(transport.status.code(), Some(1), "{source}: {transport:?}");
        assert!(transport.stdout.is_empty(), "{source}: {transport:?}");
        let frame = build_and_run(source.as_bytes(), b"");
        assert_eq!(frame.status.code(), Some(2), "{source}: {frame:?}");
        assert!(frame.stdout.is_empty(), "{source}: {frame:?}");
    }
}

fn run_external(name: &[u8], declared_len: u8, source: &[u8]) -> Output {
    let mut input = vec![declared_len];
    let mut padded = [b'x'; 8];
    let n = name.len().min(8);
    padded[..n].copy_from_slice(&name[..n]);
    input.extend_from_slice(&padded);
    input.extend_from_slice(&(source.len() as u16).to_le_bytes());
    input.extend_from_slice(source);
    input.push(b'Z');
    build_and_run_input_with_frontend(&input, "tests/fixtures/sim65/frontend_external.s")
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn external_compile_only_selects_exact_completed_byte_entry() {
    let source = b".BASE:=-4096 :=.BASE,11 &=a,8 [ :=$F001,21 ] &=ab,8 [ :=$F001,22 ] &=ac,8 [ :=$F001,23 ] &=abcdefgh,8 [ :=$F001,24 ] &=ordinary [ A=1 ]";
    for (name, value) in [("a", 21), ("ab", 22), ("ac", 23), ("abcdefgh", 24)] {
        let output = run_external(name.as_bytes(), name.len() as u8, source);
        assert_eq!(output.status.code(), Some(0), "{name}: {output:?}");
        assert_eq!(output.stdout, [11, value, b'Z'], "{name}: {output:?}");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn external_compile_only_rejects_bad_request_without_consuming_source() {
    let source = b".BASE:=-4096 &=a,8 [ :=$F001,1 ]";
    for (name, length) in [
        (b"a".as_slice(), 0),
        (b"abcdefghi".as_slice(), 9),
        (b"A".as_slice(), 1),
        (b"a1".as_slice(), 2),
        (b"a8".as_slice(), 2),
        (b"\x80".as_slice(), 1),
    ] {
        let output = run_external(name, length, source);
        assert_eq!(output.status.code(), Some(69), "{name:?}: {output:?}");
        assert_eq!(output.stdout, [source.len() as u8], "{name:?}: {output:?}");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn external_compile_only_reports_unresolved_and_prioritizes_source_errors() {
    for source in [
        ".BASE:=-4096 &=other,8 [ :=$F001,1 ]",
        ".BASE:=-4096 &=target [ A=1 ]",
    ] {
        let output = run_external(b"target", 6, source.as_bytes());
        assert_eq!(output.status.code(), Some(69), "{source}: {output:?}");
        assert_eq!(output.stdout, b"Z", "{source}: {output:?}");
    }
    for (source, status) in [
        (".BASE:=-4096 &=target,8 [ :=$F001,1 ", 66),
        (".BASE:=-4096 &=target,8 [ :=$F001,1 ] &=target [ A=1 ]", 66),
        (".BASE:=-4096 &=target,8 [ :=$F001,1 ] ?=", 66),
        (".BASE:=-4096 &=other,8 [ :=$F001,1 ] ?=", 66),
        (
            ".BASE:=-4096 &=target,8 [ :=$F001,1 ] &=target,8 [ :=$F001,2 ]",
            66,
        ),
        (".BASE:=-4096 &=target [ A=1 ] &=target,8 [ :=$F001,1 ]", 66),
        (".BASE:=-4096 target=() &=target,8 [ :=$F001,1 ]", 40),
    ] {
        let output = run_external(b"target", 6, source.as_bytes());
        assert_eq!(output.status.code(), Some(status), "{source}: {output:?}");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn external_request_is_reset_between_successful_sessions_and_normal_entry() {
    let mut input = Vec::new();
    for source in [
        ".BASE:=-4096 &=a,8 [ :=$F001,21 ]",
        // The old entry now executes a (99), while b has a later entry (22).
        ".BASE:=-4096 &=a,8 [ :=$F001,99 ] &=b,8 [ :=$F001,22 ]",
        ".BASE:=-4096 &=ordinary [ A=1 ]",
    ] {
        input.extend_from_slice(&(source.len() as u16).to_le_bytes());
        input.extend_from_slice(source.as_bytes());
    }
    input.push(b'Z');
    let output = build_and_run_input_with_frontend(
        &input,
        "tests/fixtures/sim65/frontend_external_sessions.s",
    );
    assert_eq!(output.status.code(), Some(0), "{output:?}");
    assert_eq!(output.stdout, b"Z");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn byte_condition_frame_end_and_transport_are_distinct() {
    for rhs in [
        "A", "AL", "AL=", "AL!", "AL<", "AL>=", "AL==Z", "AL==ZH", "AL==.", "AL==.N", "AL==.NN",
        "AL==-", "AL==15", "AL==$FF",
    ] {
        let source = format!(".NN:=42 ?=42 %={rhs}");
        let mut frame = ((source.len() + 1) as u16).to_le_bytes().to_vec();
        frame.extend_from_slice(source.as_bytes());
        let transport = build_and_run_input(&frame);
        assert_eq!(transport.status.code(), Some(1), "{rhs}: {transport:?}");
        assert!(transport.stdout.is_empty());
        let eof = build_and_run(source.as_bytes(), b"");
        // A decimal minus without digits is a literal error; otherwise the
        // ambiguous/incomplete token or missing required block is syntax.
        let expected = if rhs == "AL==-" { 3 } else { 2 };
        assert_eq!(eof.status.code(), Some(expected), "{rhs}: {eof:?}");
        assert!(eof.stdout.is_empty());
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn static_byte_seed_distinguishes_missing_input_from_true_eof() {
    for (tail, eof) in [
        ("AL=.TB", 2),
        ("AL=.TB(", 2),
        ("AL=.TB(I", 2),
        ("AL=.TB(IL", 2),
        ("AL=.TB(.", 2),
        ("AL=.TB(.IX", 2),
        ("AL=.TB(-", 3),
        ("AL=.TB(0)", 0),
        ("AL=.TB(0)+", 2),
    ] {
        let source = format!(".TB:=[19] .IX:=0 ?=42 {tail}");
        let mut frame = ((source.len() + 1) as u16).to_le_bytes().to_vec();
        frame.extend_from_slice(source.as_bytes());
        for (r, want) in [
            (build_and_run_input(&frame), 1),
            (build_and_run(source.as_bytes(), b""), eof),
        ] {
            assert_eq!(r.status.code(), Some(want), "{tail}: {r:?}");
            assert_eq!(
                r.stdout.as_slice(),
                if want == 0 { b"42".as_slice() } else { b"" },
                "{tail}"
            );
        }
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn shifts_distinguish_truncation_from_syntax_and_range() {
    // Two input frames per tail: a real frame end, and one missing transport byte.
    for (tail, eof, truncated) in [
        ("A=B<", 2, 1),
        ("A=B>", 2, 1),
        ("A=B<=", 2, 1),
        ("A=B>=", 2, 1),
        ("A=B>>", 2, 1),
        ("A=B>>-", 3, 1),
        ("A=B<<$", 3, 1),
        ("A=B>>.XX", 2, 1),
        ("A=B>>15", 0, 1),
        ("A=B<<16 ", 3, 3),
        ("A=B>>AH", 2, 2),
        ("A=B>>(1", 2, 2),
        ("AL=1<", 2, 1),
        ("AL=1>>", 2, 1),
        ("AL=1>>-", 3, 1),
        ("AL=1>>$", 3, 1),
        ("AL=1>>.XX", 2, 1),
        ("AL=1>>4", 0, 1),
        ("AL=1>>8 ", 3, 3),
        ("AL=1><", 2, 2),
        ("AL=1>>AH", 2, 2),
    ] {
        let src = format!("?=42 {tail}");
        for (extra, expected) in [(0, eof), (1, truncated)] {
            let mut frame = ((src.len() + extra) as u16).to_le_bytes().to_vec();
            frame.extend_from_slice(src.as_bytes());
            let out = build_and_run_input(&frame);
            assert_eq!(out.status.code(), Some(expected), "{tail}: {out:?}");
            assert_eq!(
                out.stdout.as_slice(),
                if expected == 0 { b"42".as_slice() } else { b"" },
                "{tail}"
            );
        }
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn signed_if_preserves_reader_status_and_guard_entry() {
    // Ordinary (not byte-mode) minus/name diagnostics are intentionally
    // distinct: preserve their actual baseline status on truncated frames.
    for (tail, eof, short) in [
        ("A==", 2, 1),
        ("A!=", 2, 1),
        ("A==B", 2, 1),
        ("A!=$FF", 2, 1),
        ("A==.NN", 2, 1),
        ("A!=-", 3, 3),
        ("A==B)", 2, 2),
        ("A!=B+", 2, 1),
        ("A<", 2, 1),
        ("A>", 2, 1),
        ("A>=", 2, 1),
        ("A<B", 2, 1),
        ("A<$", 2, 1),
        ("A<$FF", 2, 1),
        ("A<-", 3, 3),
        ("A<.", 2, 2),
        ("A<=-", 3, 3),
        ("A>.", 2, 2),
        ("A>.NN", 2, 1),
        ("A<=$8000", 2, 1),
        ("A>B+", 2, 1),
        ("A<=B,", 2, 2),
        ("A<.N", 2, 2),
        ("A<.NN", 2, 1),
        ("A<B+", 2, 1),
        ("A<32768", 3, 3),
        ("A<B)", 2, 2),
        ("A<B,", 2, 2),
        ("A<<", 2, 1),
    ] {
        let src = format!(".NN:=2 ?=42 %={tail}");
        let mut truncated = ((src.len() + 1) as u16).to_le_bytes().to_vec();
        truncated.extend_from_slice(src.as_bytes());
        for (out, code) in [
            (build_and_run(src.as_bytes(), b""), eof),
            (build_and_run_input(&truncated), short),
        ] {
            assert_eq!(out.status.code(), Some(code), "{tail}: {out:?}");
            assert!(out.stdout.is_empty());
        }
    }
    // 32 unresolved numeric jumps + 16 nested IFs + the temporary ELSE
    // end patch = the existing 49-entry maximum, no extra slot required.
    let src = format!(
        "{}{} ] [ ] {} ^=1 ?=42",
        "#=1 ".repeat(32),
        "%=A>B [ %=A<=B [ ".repeat(8),
        " ]".repeat(15)
    );
    let out = build_and_run(src.as_bytes(), b"");
    assert_eq!(out.status.code(), Some(0), "{out:?}");
    assert_eq!(out.stdout, b"42");
    let basic = stack_probe_basic();
    let marker = "signed_if:\n    compile_stack_guard\n";
    assert_eq!(basic.matches(marker).count(), 1);
    for (s, want) in [(24, 132), (25, 0)] {
        let probe=basic.replace(marker,&format!("signed_if:\n    ldx #{s}\n    cpx #25\n    bcs :+\n    jmp compile_stack_exhausted\n:\n    compile_stack_guard\n"));
        for source in ["?=42 %=A<B [ ]", "?=42 %=A==0 [ ]", "?=42 %=A!=Z [ ]"] {
            let out = run_stack_probe(source, &probe);
            assert_eq!(out.status.code(), Some(want), "{source}: {out:?}");
            assert_eq!(out.stdout, if want == 0 { b"42".as_slice() } else { b"" });
        }
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn signed_if_does_not_drop_suffix_or_reserve_unknown_template() {
    let source = "A=7 B=1 %=A<B+1 [ ?=\"t\" ] [ ?=\"f\" ]";
    let frame = |s: &str| {
        let mut f = (s.len() as u16).to_le_bytes().to_vec();
        f.extend(s.bytes());
        f
    };
    let basic = stack_probe_basic();
    let old = "    jsr is_statement_separator\n    beq @direct\n";
    assert_eq!(basic.matches(old).count(), 1);
    let fault=basic.replace(old,"    cmp #'+'\n    bne :+\n    jsr take\n    jsr peek\n    jsr take\n    jsr peek\n    jmp @direct\n:\n    lda look_byte\n    jsr is_statement_separator\n    beq @direct\n");
    for (asm, answer) in [(&basic, b"t"), (&fault, b"f")] {
        let out = build_and_run_custom(
            &frame(source),
            "tests/fixtures/sim65/frontend_basic.s",
            Some(asm),
            None,
        );
        assert_eq!(out.status.code(), Some(0), "{out:?}");
        assert_eq!(out.stdout, answer);
    }
    // 3072 * 8 B fills the arena exactly. A pending pure comparison has
    // no known template size; an already disqualified shift or impure RHS
    // must flush left (and fail immediately), not read to a later syntax error.
    let fill = "A=0 ".repeat(3072);
    for (rhs, code) in [
        ("A==-32769", 3),
        ("A!=.QQ(0)", 2),
        ("A==%", 4),
        ("A!=B", 4),
        ("A<-32769", 3),
        ("A<.QQ(0)", 2),
        ("A<<0", 4),
        ("A<%", 4),
        ("A>-32769", 3),
        ("A<=.QQ(0)", 2),
        ("A>%", 4),
        ("A<=B", 4),
        ("A<B", 4),
    ] {
        let src = format!(".QQ:=7 {fill}%={rhs} [ ]");
        let out = build_and_run(&src.into_bytes(), &[]);
        assert_eq!(out.status.code(), Some(code), "{rhs}: {out:?}");
        assert!(out.stdout.is_empty());
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn word_transfer_preserves_eof_transport_and_first_error() {
    // Golden pairs from the prior product link, not from the new parser.
    for (tail, eof, short) in [
        ("A=@", 2, 2),
        ("A=@(", 2, 1),
        ("A=@(W", 2, 1),
        ("A=@(WL", 2, 1),
        ("A=@(WL)", 0, 1),
        ("A=@(WL)!", 2, 2),
        ("@=", 2, 2),
        ("@=WL,", 2, 1),
        ("@=WL,X", 0, 1),
        ("@=WL,X!", 2, 2),
        ("A=@(WZ)", 2, 2),
        ("@=WL,X,", 2, 1),
    ] {
        let src = format!("?=42 {tail}");
        let mut frame = ((src.len() + 1) as u16).to_le_bytes().to_vec();
        frame.extend(src.bytes());
        for (out, status) in [
            (build_and_run(src.as_bytes(), b""), eof),
            (build_and_run_input(&frame), short),
        ] {
            assert_eq!(out.status.code(), Some(status), "{tail}: {out:?}");
            assert_eq!(out.stdout, if status == 0 { b"42".as_slice() } else { b"" });
        }
    }
    // No speculative 7-byte reservation: with no room the already invalid
    // syntax/reader at the second Cell can be known before a template exists.
    let fill = "A=0 ".repeat(3072);
    for tail in ["A=@(WL)", "@=WL,X", "A=@(WL+32768)", "@=WL,0"] {
        let src = fill.clone() + tail;
        expect(&src, 4, b"");
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn word_transfer_does_not_discard_suffix_or_extra_comma() {
    let basic = stack_probe_basic();
    for (anchor, suffix, source, correct, wrong) in [
        (
            "    bcc @storage_suffix",
            "+",
            "W=2 @=2,17 D=@(WL)+1 ?=D",
            "18",
            "17",
        ),
        (
            "    bcc @whole_rhs",
            ",",
            "W=2 X=3 Y=9 ~=42 @=WL,X,Y ?=@(2) ?=\",\" ?=@(3) ?=\",\" ?=~",
            "0,9,2",
            "3,0,42",
        ),
    ] {
        assert_eq!(basic.matches(anchor).count(), 1);
        // Deliberately swallow the two source bytes and pretend it was exact.
        let mutation=basic.replace(anchor,&format!("    bcs :+\n    lda look_byte\n    cmp #'{}'\n    bne :++\n    jsr take\n    jsr peek\n    jsr take\n    jsr peek\n    sec\n:\n:\n{anchor}",suffix));
        let mut frame = (source.len() as u16).to_le_bytes().to_vec();
        frame.extend(source.bytes());
        for (asm, want) in [(&basic, correct), (&mutation, wrong)] {
            let out = build_and_run_custom(
                &frame,
                "tests/fixtures/sim65/frontend_basic.s",
                Some(asm),
                None,
            );
            assert_eq!(out.status.code(), Some(0), "{out:?}");
            assert_eq!(out.stdout, want.as_bytes());
        }
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn whole_cell_arithmetic_eof_transport_and_competing_errors() {
    for (tail, eof, short) in [
        ("D=L", 0, 1),
        ("D=L+", 2, 1),
        ("D=L-R", 0, 1),
        ("D=L-RH", 0, 1),
        ("D=L-R*", 2, 1),
        ("D=L-R,", 2, 1),
        ("D=L-R!", 2, 2),
    ] {
        let src = format!("?=42 {tail}");
        let mut frame = ((src.len() + 1) as u16).to_le_bytes().to_vec();
        frame.extend(src.bytes());
        for (o, code) in [
            (build_and_run(src.as_bytes(), b""), eof),
            (build_and_run_input(&frame), short),
        ] {
            assert_eq!(o.status.code(), Some(code), "{tail}: {o:?}");
            assert_eq!(o.stdout, if code == 0 { b"42".as_slice() } else { b"" });
        }
    }
    // No synthetic reservation for the old left load while the right Cell
    // has yet to be classified. Truncating its selector lookahead is source
    // error; a real EOF completes the candidate, whose real reserve fails.
    let src = format!("{}D=L-R", "A=0 ".repeat(3072));
    expect(&src, 4, b"");
    let mut frame = ((src.len() + 1) as u16).to_le_bytes().to_vec();
    frame.extend(src.bytes());
    let out = build_and_run_input(&frame);
    assert_eq!(out.status.code(), Some(1));
    assert!(out.stdout.is_empty());
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn cell_arithmetic_cannot_swallow_comma() {
    let src = "L=8 R=3 S=42 ~=91 D=L-R,S ?=D ?=\",\" ?=~";
    let anchor = "    bcc @both";
    let basic = stack_probe_basic();
    assert_eq!(basic.matches(anchor).count(), 1);
    let mutant = basic.replace(anchor, &format!("    bcs :+\n    lda look_byte\n    cmp #','\n    bne :++\n    jsr take\n    jsr peek\n    jsr take\n    jsr peek\n    ldy #3\n    sec\n:\n:\n{anchor}"));
    let mut frame = (src.len() as u16).to_le_bytes().to_vec();
    frame.extend(src.bytes());
    for (asm, want) in [(&basic, "42,5"), (&mutant, "5,91")] {
        let o = build_and_run_custom(
            &frame,
            "tests/fixtures/sim65/frontend_basic.s",
            Some(asm),
            None,
        );
        assert_eq!(o.status.code(), Some(0), "{o:?}");
        assert_eq!(o.stdout, want.as_bytes());
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn cell_immediate_exact_templates_and_diagnostics() {
    // The two immediate bytes really are the little-endian signed literal,
    // not addresses or low-byte-only arithmetic. A/Z exercise both ends.
    assert_procedure_bytes(
        b"&=p [ Z=A+255 A=Z--32768 Z=Z+0 ]",
        "$18,$a5,<rt_regs,$69,$ff,$85,<(rt_regs+50),$a5,<(rt_regs+1),$69,0,$85,<(rt_regs+51),         $38,$a5,<(rt_regs+50),$e9,0,$85,<rt_regs,$a5,<(rt_regs+51),$e9,$80,$85,<(rt_regs+1),         $18,$a5,<(rt_regs+50),$69,0,$85,<(rt_regs+50),$a5,<(rt_regs+51),$69,0,$85,<(rt_regs+51),$60",
    );
    for (tail, eof, short) in [
        ("D=L+0", 0, 1),
        ("D=L--32768", 0, 1),
        ("D=L+-", 3, 3), // old ordinary word literal classification
        ("D=L--", 3, 3),
        ("D=L+", 2, 1),
        ("D=L+32768", 3, 3),
        ("D=L+-32769", 3, 3),
        ("D=L+1+", 2, 1),
        ("D=L+1!", 2, 2),
        ("D=L-1,", 2, 1),
    ] {
        let src = format!("?=42 {tail}");
        let mut frame = ((src.len() + 1) as u16).to_le_bytes().to_vec();
        frame.extend(src.bytes());
        for (out, code) in [
            (build_and_run(src.as_bytes(), b""), eof),
            (build_and_run_input(&frame), short),
        ] {
            assert_eq!(out.status.code(), Some(code), "{tail}: {out:?}");
            assert_eq!(out.stdout, if code == 0 { b"42".as_slice() } else { b"" });
        }
    }
    let fill = "A=0 ".repeat(3072);
    // A complete valid literal has no physical reserve until classification.
    // A fatal reader error can therefore precede the template reservation.
    let src = format!("{fill}D=L+32767");
    expect(&src, 4, b"");
    let mut frame = ((src.len() + 1) as u16).to_le_bytes().to_vec();
    frame.extend(src.bytes());
    let out = build_and_run_input(&frame);
    assert_eq!(out.status.code(), Some(1), "{out:?}");
    assert!(out.stdout.is_empty());
    expect(&format!("{fill}D=L+1+R"), 4, b"");
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn cell_immediate_negative_swallowing_suffix_changes_observable_prefix() {
    let src = "L=8 S=42 ~=91 D=L-1,S ?=D ?=\",\" ?=~";
    let basic = stack_probe_basic();
    let anchor = "    bcc @decimal_prefix";
    assert_eq!(basic.matches(anchor).count(), 1);
    let mutant = basic.replace(anchor, &format!("    bcs :+\n    lda look_byte\n    cmp #','\n    bne :++\n    jsr take\n    jsr peek\n    jsr take\n    jsr peek\n    ldy #3\n    sec\n:\n:\n{anchor}"));
    for (asm, want) in [(&basic, "42,7"), (&mutant, "7,91")] {
        let mut frame = (src.len() as u16).to_le_bytes().to_vec();
        frame.extend(src.bytes());
        let out = build_and_run_custom(
            &frame,
            "tests/fixtures/sim65/frontend_basic.s",
            Some(asm),
            None,
        );
        assert_eq!(out.status.code(), Some(0), "{out:?}");
        assert_eq!(out.stdout, want.as_bytes());
    }
}

#[test]
#[ignore = "requires ca65, ld65, and sim65; run with --ignored"]
fn cell_immediate_existing_guard_boundary() {
    let source = "A=255 Z=A+1 Z=Z--32768 ?=Z";
    let basic = stack_probe_basic();
    let marker = "value:\n    compile_stack_guard\n";
    assert_eq!(basic.matches(marker).count(), 1);
    for (s, status, output) in [(24, 132, b"".as_slice()), (25, 0, b"-32512".as_slice())] {
        let probe = basic.replace(marker, &format!("value:\n    ldx #{s}\n    cpx #25\n    bcs :+\n    jmp compile_stack_exhausted\n:\n    compile_stack_guard\n"));
        let out = run_stack_probe(source, &probe);
        assert_eq!(out.status.code(), Some(status), "{out:?}");
        assert_eq!(out.stdout, output);
    }
}
