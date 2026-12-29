use std::fs;
#[cfg(target_os = "linux")]
use std::io::Read;
use std::io::Write;
use std::path::PathBuf;
#[cfg(target_os = "linux")]
use std::process::Stdio;
use std::process::{Child, Command, Output};
use std::sync::atomic::{AtomicU64, Ordering};
#[cfg(target_os = "linux")]
use std::sync::mpsc;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

fn assert_rust_compile_error_without_output(source: &str) {
    use std::{cell::RefCell, rc::Rc};
    struct Sink(Rc<RefCell<Vec<u8>>>);
    impl Write for Sink {
        fn write(&mut self, bytes: &[u8]) -> std::io::Result<usize> {
            self.0.borrow_mut().extend_from_slice(bytes);
            Ok(bytes.len())
        }
        fn flush(&mut self) -> std::io::Result<()> {
            Ok(())
        }
    }
    let output = Rc::new(RefCell::new(Vec::new()));
    let mut machine = vtlxx::Machine::new();
    machine.set_output(Sink(output.clone()));
    assert!(
        matches!(
            machine.execute_source(source),
            Err(vtlxx::SourceError::Compile(_))
        ),
        "{source}"
    );
    assert!(output.borrow().is_empty(), "{source}");
}

#[path = "common/removed_templates.rs"]
mod removed_templates;

static NEXT_ID: AtomicU64 = AtomicU64::new(0);
type RuntimeInputCase = (&'static str, &'static [u8], &'static [u8], &'static [u8]);

struct TestDir(PathBuf);

impl TestDir {
    fn new() -> Self {
        let nonce = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let path = std::env::temp_dir().join(format!(
            "vtlxx-cli-test-{}-{nonce}-{}",
            std::process::id(),
            NEXT_ID.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&path).unwrap();
        Self(path)
    }
}

impl Drop for TestDir {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn run_cli(args: &[&str]) -> Output {
    Command::new(env!("CARGO_BIN_EXE_vtlxx6502"))
        .args(args)
        .output()
        .unwrap()
}

fn run_program_with_input(temp: &TestDir, name: &str, source: &[u8], input: &[u8]) -> Output {
    let source_path = temp.0.join(format!("{name}.vtl"));
    let input_path = temp.0.join(format!("{name}.bin"));
    fs::write(&source_path, source).unwrap();
    fs::write(&input_path, input).unwrap();

    Command::new(env!("CARGO_BIN_EXE_vtlxx6502"))
        .arg(&source_path)
        .arg("--runtime-input")
        .arg(&input_path)
        .args(["--cycle-limit", "200000000"])
        .output()
        .unwrap()
}

fn assert_runtime_input_output(
    temp: &TestDir,
    name: &str,
    source: &[u8],
    input: &[u8],
    expected: &[u8],
) {
    let output = run_program_with_input(temp, name, source, input);
    assert!(
        output.status.success(),
        "{name}: {}",
        String::from_utf8_lossy(&output.stderr)
    );
    assert_eq!(output.stdout, expected, "{name}");
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn byte_memory_via_product_cli() {
    let temp = TestDir::new();
    let source = b".BASE:=-4096 :=.BASE,128 :=$F001,$CAFE ?=:(.BASE) ?=() ?=:(.BASE+1)&$FF";
    let path = temp.0.join("byte-memory.vtl");
    fs::write(&path, source).unwrap();
    let output = Command::new(env!("CARGO_BIN_EXE_vtlxx6502"))
        .arg(path)
        .args(["--seed", "1234", "--cycle-limit", "200000000"])
        .output()
        .unwrap();
    assert!(output.status.success(), "{output:?}");
    assert_eq!(output.stdout, b"128\n254");
}

// Byte procedures are tested through the actual compiler and runtime.
#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn byte_procedure_executes_with_cells_memory_and_stack() {
    let temp = TestDir::new();
    let source = concat!(
        ".BASE:=-4096 :=.BASE,77 A=$CAFE ~=42 ",
        "&=p,8 [ AL=AH+AL :=.BASE,~ :=.BASE,~ ",
        "~=~+100-50&$F0|1^3 BL=~ CL=:(.BASE) ~=~ ] ",
        "&=q [ D=7 ] p=() q=() ",
        "?=A ?=\",\" ?=B ?=\",\" ?=C ?=\",\" ?=D ?=\",\" ",
        "?=:(.BASE) ?=\",\" ?=~"
    );
    assert_runtime_input_output(
        &temp,
        "byte-procedure",
        source.as_bytes(),
        b"",
        b"-13624,242,200,7,200,42",
    );
    let operators = concat!(
        "A=$1234 B=$5678 &=p,8 [ CL=AH+BL DL=AH-BH EL=AH&BH FL=AH|BL GL=AH^BL HL=AL+BH IL=AL+BL ] ",
        "&=empty,8 [ ] empty=() p=() ?=C ?=\",\" ?=D ?=\",\" ?=E ?=\",\" ?=F ?=\",\" ?=G ?=\",\" ?=H ?=\",\" ?=I"
    );
    assert_runtime_input_output(
        &temp,
        "byte-operators",
        operators.as_bytes(),
        b"",
        b"138,188,18,122,106,138,172",
    );
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn byte_procedure_keeps_store_destination_during_address_operands() {
    let temp = TestDir::new();
    // $F000..$F1FF are checked against the product link map by the existing
    // byte-access fixture. The two reads must not overwrite the destination.
    let source = concat!(
        ".DST:=-4096 .SRC:=-4095 .OTHER:=-4094 ",
        ":=.DST,77 :=.SRC,180 :=.OTHER,100 ",
        "&=p,8 [ :=.DST,:(.SRC)+:(.OTHER) ] p=() ",
        "?=:(.DST) ?=\",\" ?=:(.SRC) ?=\",\" ?=:(.OTHER)"
    );
    assert_runtime_input_output(
        &temp,
        "byte-address-operands",
        source.as_bytes(),
        b"",
        b"24,180,100",
    );
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn byte_immediates_follow_address_and_cell_operands() {
    let temp = TestDir::new();
    let source = concat!(
        ".BASE:=-4096 :=.BASE,40 A=$1234 ",
        "&=p,8 [ BL=:(.BASE)+5 CL=AH+7 ~=AH DL=9 ] p=() ",
        "?=B ?=\",\" ?=C ?=\",\" ?=D"
    );
    assert_runtime_input_output(
        &temp,
        "byte-immediates-after-operands",
        source.as_bytes(),
        b"",
        b"45,25,9",
    );
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn byte_procedure_reads_all_cell_selectors() {
    let temp = TestDir::new();
    let mut source = String::from(".BASE:=-4096 ");
    for register in b'A'..=b'Z' {
        let name = char::from(b'a' + register - b'A');
        let register = char::from(register);
        source.push_str(&format!(
            "&={name},8 [ :=.BASE,{register}H BL={register}L ] "
        ));
    }
    let values = [0_u16, 255, 256, 0x8000, 0xffff, 0xcafe];
    let mut expected = String::new();
    for register in b'A'..=b'Z' {
        let name = char::from(b'a' + register - b'A');
        let value = values[usize::from(register - b'A') % values.len()];
        let register = char::from(register);
        source.push_str(&format!(
            "{register}=${value:04X} {name}=() ?=:(.BASE) ?=\",\" ?=BL ?=\";\" "
        ));
        expected.push_str(&format!("{},{};", value >> 8, value & 255));
    }
    assert_runtime_input_output(
        &temp,
        "byte-selectors",
        source.as_bytes(),
        b"",
        expected.as_bytes(),
    );
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn byte_procedure_preserves_existing_write_calls_and_capacity() {
    let temp = TestDir::new();
    let source = concat!(
        "&=q [ D=~ ] &=p,8 [ AL=255 ] &=r [ E=3 ] ",
        "~=9 p=() ?=~ ?=\",\" p=23 ?=~ ?=\",\" ",
        "~=41 p=~ ?=~ ?=\",\" q=17 r=() ?=D ?=\",\" ?=E ?=\",\" ?=A"
    );
    assert_runtime_input_output(
        &temp,
        "byte-caller-stack",
        source.as_bytes(),
        b"",
        b"9,23,41,17,3,255",
    );

    // Both forms consume the same 64-entry namespace.
    let mut definitions = String::new();
    for index in 0..64_u8 {
        let first = char::from(b'a' + index / 26);
        let second = char::from(b'a' + index % 26);
        let modifier = if index % 2 == 0 { ",8" } else { "" };
        definitions.push_str(&format!("&=p{first}{second}{modifier} [ ] "));
    }
    let valid = format!("{definitions}paa=() pcl=() ?=7");
    assert_runtime_input_output(&temp, "byte-capacity", valid.as_bytes(), b"", b"7");
    let too_many = format!("?=42 {definitions}&=pzz,8 [ ]");
    let output = run_program_with_input(&temp, "byte-over-capacity", too_many.as_bytes(), b"");
    assert_eq!(output.status.code(), Some(132), "{output:?}");
    assert!(output.stdout.is_empty(), "{output:?}");
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn byte_procedure_cell_operands_and_named_integers() {
    let temp = TestDir::new();
    let operators = ['+', '-', '&', '|', '^'];
    let mut source = String::from("A=$1234 B=$5678 &=p,8 [ ");
    let mut expected = Vec::new();
    for (index, operator) in operators.into_iter().enumerate() {
        for (selector_index, (selector, rhs)) in
            [('H', 0x56_u8), ('L', 0x78_u8)].into_iter().enumerate()
        {
            let destination = char::from(b'C' + (index * 2 + selector_index) as u8);
            source.push_str(&format!("{destination}L=AH{operator}B{selector} "));
            let value = match operator {
                '+' => 0x12_u8.wrapping_add(rhs),
                '-' => 0x12_u8.wrapping_sub(rhs),
                '&' => 0x12_u8 & rhs,
                '|' => 0x12_u8 | rhs,
                '^' => 0x12_u8 ^ rhs,
                _ => unreachable!(),
            };
            expected.push(value.to_string());
        }
    }
    source.push_str("] p=() ");
    for destination in b'C'..=b'L' {
        source.push_str(&format!("?={} ?=\",\" ", char::from(destination)));
    }
    let expected = format!("{},", expected.join(","));
    assert_runtime_input_output(
        &temp,
        "byte-cell-operators",
        source.as_bytes(),
        b"",
        expected.as_bytes(),
    );

    // Each phase observes the whole Cell, so writing the wrong selector,
    // clearing the other half or skipping a store cannot compare equal.
    let mut all_cells = String::new();
    for register in 'A'..='Z' {
        all_cells.push_str(&format!("{register}=$A55A "));
    }
    for (name, selector, value) in [("low", 'L', 255), ("high", 'H', 18)] {
        all_cells.push_str(&format!("&={name},8 [ "));
        for register in 'A'..='Z' {
            all_cells.push_str(&format!("{register}{selector}={value} "));
        }
        all_cells.push_str(&format!("] {name}=() "));
        for register in 'A'..='Z' {
            all_cells.push_str(&format!("?={register} ?=\",\" "));
        }
    }
    let expected = format!("{}{}", "-23041,".repeat(26), "4863,".repeat(26));
    let reference = vtlxx::Machine::new().execute_source(&all_cells).unwrap();
    assert_eq!(reference.output(), expected.as_bytes());
    assert_runtime_input_output(
        &temp,
        "byte-all-cell-stores",
        all_cells.as_bytes(),
        b"",
        expected.as_bytes(),
    );

    let named = concat!(
        ".BASE:=-4096 .ZERO:=0 .MAX:=255 :=.BASE,99 ",
        "&=p,8 [ ; comment between forms\n",
        " ~=.ZERO+.MAX\n :=.BASE,~ ; retain result\n AL=:(.BASE)\n ] ",
        "p=() ?=A ?=\",\" ?=:(.BASE)"
    );
    assert_runtime_input_output(&temp, "byte-named", named.as_bytes(), b"", b"255,255");
    for (index, declaration) in [".BIG:=256", ".BIG:=-1", ".BIG:=$FFFF"].iter().enumerate() {
        let source = format!("?=42 {declaration} &=p,8 [ ~=.BIG ]");
        let output = run_program_with_input(
            &temp,
            &format!("byte-named-range-{index}"),
            source.as_bytes(),
            b"",
        );
        assert_eq!(output.status.code(), Some(131), "{source}: {output:?}");
        assert!(output.stdout.is_empty(), "{source}: {output:?}");
    }
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn byte_procedure_rejects_invalid_sources_before_runtime() {
    let temp = TestDir::new();
    let syntax = [
        "&=p,8 [ ~=~ ]",
        "?=42 &=p,8 [ ~=1 ] &=q,8 [ ~=~ ]",
        "&=p,8 [ AL=~ ]",
        "&=p,8 [ ~=A ]",
        "&=p,8 [ ~=Ah ]",
        "&=p,8 [ ~=Al ]",
        "&=p,8 [ ~=$AH ]",
        "&=p,8 [ ~=A0 ]",
        "&=p,8 [ ~=A1 ]",
        "&=p,8 [ ~=A(1) ]",
        "&=p,8 [ ~=AX ]",
        "&=p,8 [ ~=AHH ]",
        "&=p,8 [ ~=AHBL ]",
        "&=p,8 [ ~=A H ]",
        "&=p,8 [ A=1 ]",
        "&=p,8 [ ~=1+~ ]",
        "&=p,8 [ ~=(1) ]",
        "&=p,8 [ :=1+2,1 ]",
        "&=p,8 [ :=1,,1 ]",
        "&=p,8 [ p=() ]",
        "&=p,8 [ .N:=1 ]",
        "&=p,8 [ .DATA:=[1] ]",
        "&=p,8 [ #=() ]",
        "&=p,8 [ :=1,~ ]",
        "&=8 [ ]",
        "&=p8 [ ]",
        "&=abcdefghi,8 [ ]",
        "&=p 8 [ ]",
        "&=p, [ ]",
        "&=p,08 [ ]",
        "&=p,$8 [ ]",
        "&=p,16 [ ]",
        "&=p, 8 [ ]",
        "&=p ,8 [ ]",
        "&=p,8x [ ]",
        "&=p,8,8 [ ]",
        "&=p,8 [ ] p8=()",
        "&=p,8 [ ] p,8=()",
        "&=p,8 [ ~='x' ]",
        "&=p,8 [ ^=1 ]",
        "&=p,8 [ #=1 ]",
        "&=p,8 [ %=1 [ ] ]",
        "&=p,8 [ *=1 [ ] ]",
        "&=p,8 [ &= ]",
        "&=p,8 [ [ ] ]",
        "&=p,8 [ &=q [ ] ]",
        "&=p,8 [ :=1, 2 ]",
        "&=p,8 [ :=1 ,2 ]",
        "&=p,8 [ ~=1 +2 ]",
        "&=p,8 [ ~=1+ 2 ]",
        "&=p88 [ ]",
        "&=p,8[ ]",
        "&=p,8 [~=1 ]",
        "&=p,8 [ ~=1]",
        "&=p,8 [ ~=1",
        "&=p,8 [ ~=.MISSING ]",
        ".DATA:=[1] &=p,8 [ ~=.DATA ]",
        "&=p,8 [ ] &=p [ ]",
        "&=p [ ] &=p,8 [ ]",
    ];
    let literal = ["-1", "256", "$FFFF", "$100", "$", "-"];
    for (index, invalid) in syntax.iter().enumerate() {
        let source = format!("?=42 {invalid}");
        let output = run_program_with_input(
            &temp,
            &format!("byte-syntax-{index}"),
            source.as_bytes(),
            b"",
        );
        assert_eq!(output.status.code(), Some(130), "{source}: {output:?}");
        assert!(output.stdout.is_empty(), "{source}: {output:?}");
    }
    for (index, value) in literal.iter().enumerate() {
        let source = format!("?=42 &=p,8 [ ~={value} ]");
        let output = run_program_with_input(
            &temp,
            &format!("byte-literal-{index}"),
            source.as_bytes(),
            b"",
        );
        assert_eq!(output.status.code(), Some(131), "{source}: {output:?}");
        assert!(output.stdout.is_empty(), "{source}: {output:?}");
    }
    // An unresolved ordinary Write call uses the existing backend status.
    let forward = b"?=42 p=() &=p,8 [ ]";
    let output = run_program_with_input(&temp, "byte-forward", forward, b"");
    assert_eq!(output.status.code(), Some(132), "{output:?}");
    assert!(output.stdout.is_empty(), "{output:?}");
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn byte_procedure_sources_match_reference() {
    use std::io::Cursor;
    use vtlxx::{Machine, SourceError};

    let temp = TestDir::new();
    // The product link-map test checks $F000..$F1FF with this same seed.
    let run = |name: &str, source: &str, input: &[u8]| {
        let path = temp.0.join(format!("byte-procedure-shared-{name}.vtl"));
        let input_path = temp.0.join(format!("byte-procedure-shared-{name}.bin"));
        fs::write(&path, source).unwrap();
        fs::write(&input_path, input).unwrap();
        Command::new(env!("CARGO_BIN_EXE_vtlxx6502"))
            .arg(path)
            .arg("--runtime-input")
            .arg(input_path)
            .args(["--seed", "1234", "--cycle-limit", "200000000"])
            .output()
            .unwrap()
    };
    let cases: &[(&str, &str, &[u8])] = &[
        (
            "memory",
            ".BASE:=$F000 .VALUE:=7 :=.BASE,10 :=$F001,20 :=-4094,30 :=$F003,40 &=p,8 [ ~=:(.BASE)+.VALUE :=-4095,~ :=$F001,~ :=$F002,:($F003) AL=:(-4095) ] p=() ?=A ?=\",\" ?=:(.BASE) ?=\",\" ?=:($F001) ?=\",\" ?=:($F002) ?=\",\" ?=:($F003)",
            b"17,10,17,40,40",
        ),
        (
            "cells",
            "A=$CAFE B=$FFFF &=p,8 [ AL=AH+AL-3&$F0|1^3 BL=~ ~=~ CL=~ ] p=() ?=A ?=\",\" ?=B ?=\",\" ?=C",
            b"-13630,-62,194",
        ),
        (
            "alias-high-low-prefix",
            concat!(
                ".BASE:=$F000 Z=$5AA5 A=$FE01 :=.BASE+1,129 ~=23,47 ",
                "&=p,8 [ AH=:(.BASE,AL)+AH :=.BASE,~ ZL=AH+ZL ",
                "ZH=~^ZL AL=AH+AL :=.BASE,~ ] ",
                "p=() ?=A ?=\",\" ?=Z ?=\",\" ?=:(.BASE) ?=\",\" ?=~ ?=\",\" ?=~",
            ),
            b"32640,36,128,47,23",
        ),
        (
            "calls",
            "~=42 &=abcdefgh,8 [ ] &=normal [ A=7 ] abcdefgh=() abcdefgh=12 ~=13 abcdefgh=~ normal=() ?=A ?=\",\" ?=~ ?=\",\" ?=~ ?=\",\" ?=~",
            b"7,13,12,42",
        ),
        (
            "readme",
            ".BASE:=$F000 :=.BASE,10 &=inc,8 [ AL=:(.BASE)+1 :=.BASE,~ ] inc=() ?=A ?=\",\" ?=:(.BASE)",
            b"11,11",
        ),
    ];
    for &(name, source, expected) in cases {
        let input = b"";
        let mut machine = Machine::new();
        machine.set_input(Cursor::new(input.to_vec()));
        machine = machine.execute_source(source).unwrap();
        let target = run(name, source, input);
        assert!(target.status.success(), "{name}: {target:?}");
        assert_eq!(machine.output(), expected, "{name}");
        assert_eq!(target.stdout, expected, "{name}");
        assert_eq!(target.stdout, machine.output(), "{name}");
    }

    // Indexed reads and stores share source with the Rust reference. Keep
    // expected output independent of the cross-implementation comparison.
    let indexed_cases: &[(&str, &str, &[u8])] = &[
        (
            "indexed-readme",
            ".BASE:=$F000 .DEST:=$F100 :=.BASE+1,23 A=$0001 B=$0002 &=copy,8 [ CL=:(.BASE,AL) :=(.DEST,BL),CL ] copy=() ?=C ?=\",\" ?=:($F102)",
            b"23,23",
        ),
        (
            "indexed-distinct-indices",
            concat!(
                ".BASE:=-4096 .DEST:=-3840 ",
                ":=.BASE,13 :=.BASE+1,41 :=.BASE+255,63 ",
                ":=.DEST,5 :=.DEST+1,99 :=.DEST+3,7 :=.DEST+4,8 ",
                "A=258 B=257 J=515 K=256 Z=511 ",
                "&=p,8 [ :=(.DEST,JL),:(.BASE,BL)+AL CL=~ ",
                "JL=JL+1 :=(.DEST,JL),9 :=(.DEST,AL),ZL ",
                "DL=:(.BASE,ZL) GL=:(.BASE,KL) EL=:($F0FF,BL) ",
                "~=7 :=(.DEST,KL),~ :=$F000,~ FL=~ HL=1+:($F001) ] ",
                "p=() ?=C ?=\",\" ?=D ?=\",\" ?=E ?=\",\" ?=F ?=\",\" ",
                "?=:(.DEST+3) ?=\",\" ?=:(.DEST+4) ?=\",\" ?=:(.DEST+2) ",
                "?=\",\" ?=:(.DEST) ?=\",\" ?=:(.DEST+1) ",
                "?=\",\" ?=:(.BASE) ?=\",\" ?=G ?=\",\" ?=H"
            ),
            b"43,63,5,7,43,9,255,7,99,7,13,42",
        ),
        (
            "indexed-updated-read-and-stack-call",
            concat!(
                ".BASE:=$F000 :=.BASE,11 :=.BASE+1,22 A=0 ",
                "&=p,8 [ BL=:(.BASE,AL) AL=AL+1 CL=:(.BASE,AL) ] ",
                "&=q [ p=() ] &=seed [ ] seed=123 q=() ",
                "?=B ?=\",\" ?=C ?=\",\" ?=~"
            ),
            b"11,22,123",
        ),
    ];
    for &(name, source, expected) in indexed_cases {
        let mut machine = Machine::new();
        machine.set_input(Cursor::new(Vec::new()));
        let machine = machine
            .execute_source(source)
            .unwrap_or_else(|error| panic!("{name}: {error:?}: {source}"));
        let target = run(name, source, b"");
        assert!(target.status.success(), "{name}: {target:?}");
        assert_eq!(machine.output(), expected, "{name}");
        assert_eq!(target.stdout, expected, "{name}");
    }

    let invalid_sources: &[(&str, i32)] = &[
        ("&=p,8 [ ~=~ ]", 130),
        ("&=p,8 [ ~=256 ]", 131),
        ("&=p,8 [ ~=$FFFF ]", 131),
        ("&=p,8 [ ~=Ah ]", 130),
        ("&=p,8 [ :=1+2,1 ]", 130),
        ("&=p,8 [ ~=:($F000,AL)+:($F001,BL) ]", 130),
        ("&=p,8 [ :=(1,AH),1 ]", 130),
        ("&=p,8 [ ~=:($F000,al) ]", 130),
        ("&=p,8 [ ~=:(1,AH) ]", 130),
        ("&=p,8 [ ~=:(1,A) ]", 130),
        ("&=p,8 [ ~=:(1,@L) ]", 130),
        ("&=p,8 [ ~=:(1,1) ]", 130),
        ("&=p,8 [ ~=:(1,~) ]", 130),
        ("&=p,8 [ ~=:(1,Al) ]", 130),
        ("&=p,8 [ ~=:(A,AL) ]", 130),
        (".DATA:=[1] &=p,8 [ ~=:(.DATA,AL) ]", 130),
        ("&=p,8 [ ~=:(.MISSING,AL) ]", 130),
        ("&=p,8 [ ~=:(1, AL) ]", 130),
        ("&=p,8 [ ~=:(1,,AL) ]", 130),
        ("&=p,8 [ ~=:(1,AL+1) ]", 130),
        ("&=p,8 [ ~=1+:(1,AL) ]", 130),
        ("&=p,8 [ :=($F000,AL),1+:($F001,BL) ]", 130),
        ("&=p,8 [ :=($F000,AL),~ ]", 130),
        ("&=p,8 [ ~=:(1,AL)", 130),
        ("&=p,8 [ ] &=p [ ]", 130),
        ("p=() &=p,8 [ ]", 132),
        ("&=p,8 [ ] p8=()", 130),
        ("&=p,8 [ ] p,8=()", 130),
    ];
    for (index, &(invalid, expected_status)) in invalid_sources.iter().enumerate() {
        let invalid_source = format!("?=42 {invalid}");
        assert_rust_compile_error_without_output(&invalid_source);
        let machine = Machine::new();
        assert!(
            matches!(
                machine.execute_source(&invalid_source),
                Err(SourceError::Compile(_))
            ),
            "{invalid_source}"
        );
        let target = run(&format!("invalid-{index}"), &invalid_source, b"");
        assert_eq!(
            target.status.code(),
            Some(expected_status),
            "expected compile failure for {invalid_source}: {target:?}"
        );
        assert!(target.stdout.is_empty(), "{invalid_source}: {target:?}");
    }

    // The second operand supplies the storage index; the first remains on stack.
    let target = run(
        "ordinary-selector",
        ".BASE:=$F000 BL=7 @=7,37 A=@(0,BL) ?=A ?=\",\" ?=~ :=BL,.BASE,1 ?=~ ?=\",\" ?=:(.BASE)",
        b"",
    );
    assert!(target.status.success(), "{target:?}");
    assert_eq!(target.stdout, b"37,07,1");

    let source = "?=42 &=good,8 [ AL=7 ] good=() ?=A &=bad,8 [ ~=1+ ]";
    assert_rust_compile_error_without_output(source);
    let target = run("profile-failure", source, b"");
    assert!(!target.status.success(), "{target:?}");
    assert!(target.stdout.is_empty(), "{target:?}");
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn ordinary_byte_selectors_match_reference() {
    use std::{cell::RefCell, rc::Rc};
    use vtlxx::{Machine, RuntimeError, SourceError};

    let temp = TestDir::new();
    let cases: &[(&str, &str, &[u8])] = &[
        (
            "alias",
            concat!(
                "A=$1234 B=$ABCD ?=AH ?=\",\" ?=AL ?=\",\" ?=BH ?=\",\" ?=BL ?=\";\" ",
                "AL=BL ?=A ?=\",\" ?=B ?=\";\" AH=AL ?=A ?=\",\" ?=AH ?=\",\" ?=AL ?=\";\" ",
                "A=$12FF AL=AL+1 ?=A ?=\",\" AL=255 W=(AL+1)/2 AL=WL ?=A ?=\",\" ",
                "AL=255+1 ?=A ?=\",\" AL=0-1 ?=A ?=\",\" AH=0 ?=A"
            ),
            b"18,52,171,205;4813,-21555;-12851,205,205;4608,4736,4608,4863,255",
        ),
        (
            "byte-expression",
            concat!(
                ".NN:=255 .BASE:=$F000 :=.BASE,3 :=.BASE+1,9 A=$A1FF Z=$B302 ",
                "AL=.NN B=AL+1 CL=AL+1 &=f,8 [ ~=8 XL=~+1 YL=~ ] ",
                "&=p [ AL=:(.BASE,ZL)+:(.BASE)+AL ZH=AL-1 ] ",
                "ZL=1 p=() %=CL [ AL=7 ] *=CL<1 [ CL=CL+1 ] ",
                "DL=0-1+2&15|16^3 :=.BASE,AL f=() ",
                "?=B ?=\",\" ?=C ?=\",\" ?=A ?=\",\" ?=Z ?=\",\" ?=D ",
                "?=\",\" ?=:(.BASE) ?=\",\" ?=X ?=\",\" ?=Y"
            ),
            b"256,1,-24309,2561,18,11,9,9",
        ),
        (
            "stack-control-memory",
            concat!(
                ".DATA:=[11,22,33] .BASE:=$F000 A=$1200 ~=77 ~=88 ",
                "&=step [ AL=AL+1 ] *=AL<2 [ step=() ] %=AH==18 [ @=AL,.DATA(AL) ] ",
                ":=.BASE,@(AL) ?=:(.BASE) ?=\",\" ?=A ?=\",\" ",
                "W=1,255 AL=WL ?=A ?=\",\" W=~ AH=WL ?=A ?=\",\" W=~ AL=WL ?=A ?=\",\" ?=~"
            ),
            b"33,4610,4863,511,344,77",
        ),
        (
            "fixed-body",
            concat!(
                "A=$ABCD B=$1234 &=fixed,8 [ CL=AH DL=AL AL=BL BL=BH ] ",
                "fixed=() ?=C ?=\",\" ?=D ?=\",\" ?=A ?=\",\" ?=AH ?=\",\" ?=AL ?=\",\" ?=B ?=\";\" ",
                "AH=255 AL=128 BH=171 BL=205 fixed=() ?=C ?=\",\" ?=D ?=\",\" ?=A ?=\",\" ?=B"
            ),
            b"171,205,-21708,171,52,4626;255,128,-51,-21589",
        ),
    ];
    for &(name, source, expected) in cases {
        let machine = Machine::new()
            .execute_source(source)
            .unwrap_or_else(|e| panic!("{name}: {e:?}"));
        let target = run_program_with_input(&temp, name, source.as_bytes(), b"");
        assert!(target.status.success(), "{name}: {target:?}");
        assert_eq!(machine.output(), expected, "{name}");
        assert_eq!(target.stdout, expected, "{name}");
    }

    for (index, invalid) in [
        "AHH=1",
        "A H=1",
        "Ah=1",
        "AL(1)",
        "AL=",
        "&=p,8 [ A=1 ]",
        "AL=256",
        "AL=-1",
        "AL=~",
        "AL=()",
        "AL=1,2",
        "AL=B",
        "AL=(AL+1)/2",
        "AL=(1)",
        "AL=1/1",
        "AL=1*2",
        "AL=1%2",
        "AL=1==1",
        "AL='a'",
        "AL=$",
        "AL=!",
        "AL=@(0)",
        "AL=@L(0+1)",
        ".DATA:=[1] AL=1+.DATA(0)",
        ".BIG:=256 AL=.BIG",
        "AL=.UNKNOWN",
        "AL=:(1,AH)",
        "AL=1+:(1,AL)",
        "&=p,8 [ ~=77 ] p=() AL=~",
        "&=p [ AL=3 BL=~ ]",
        "%=0 [ AL=~ ]",
    ]
    .iter()
    .enumerate()
    {
        let source = format!("?=42 {invalid}");
        assert_rust_compile_error_without_output(&source);
        let target = run_program_with_input(
            &temp,
            &format!("selector-invalid-{index}"),
            source.as_bytes(),
            b"",
        );
        assert!(!target.status.success(), "{source}: {target:?}");
        assert!(target.stdout.is_empty(), "{source}: {target:?}");
    }

    struct Sink(Rc<RefCell<Vec<u8>>>);
    impl Write for Sink {
        fn write(&mut self, bytes: &[u8]) -> std::io::Result<usize> {
            self.0.borrow_mut().extend_from_slice(bytes);
            Ok(bytes.len())
        }
        fn flush(&mut self) -> std::io::Result<()> {
            Ok(())
        }
    }
    for (index, source) in ["?=42 W=~", "?=42 W=~+1"].iter().enumerate() {
        let output = Rc::new(RefCell::new(Vec::new()));
        let mut machine = Machine::new();
        machine.set_output(Sink(output.clone()));
        assert!(
            matches!(
                machine.execute_source(source),
                Err(SourceError::Runtime(RuntimeError::StackUnderflow))
            ),
            "{source}"
        );
        assert_eq!(&*output.borrow(), b"42", "{source}");
        let target = run_program_with_input(
            &temp,
            &format!("selector-underflow-{index}"),
            source.as_bytes(),
            b"",
        );
        assert_eq!(target.status.code(), Some(1), "{source}: {target:?}");
        assert_eq!(target.stdout, b"42", "{source}");
    }
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn storage_byte_selectors_match_reference() {
    use std::{cell::RefCell, rc::Rc};
    use vtlxx::{Machine, RuntimeError, SourceError};
    let temp = TestDir::new();
    let source = concat!(
        "@=1,$1234 ?=@L(1) $=',' ?=@H(1) $=',' ",
        "@L=1,$56 @H=1,$AB ?=@(1) $=',' ",
        "@=255,$12FF W=(@L(255)+1)/2 @L=255,WL ?=@(255) $=',' ",
        "@=2,$1234 WL=@L(255) @H=2,WL ?=@(2) $=',' ",
        "~=77 ?=@H(4,1) $=',' ?=~ $=',' ?=~ $=',' ",
        "~=3,-1 V=~ I=~ @L=IL,VL ~=3,0 V=~+2 I=~ @H=IL,VL ?=@(3) $=',' ",
        ".IDX:=[2,3] &=p [ I=.IDX(@L(0)) VL=@L(2)+1 @L=IL,VL ] ",
        "*=@L(2)<54 [ p=() ] %=@L(2)==54 [ @H=2,255 ] ?=@(2)"
    );
    let machine = Machine::new().execute_source(source).unwrap();
    let expected = b"52,18,-21674,4736,-32716,171,4,77,767,-202";
    assert_eq!(machine.output(), expected);
    let result = run_program_with_input(&temp, "storage-byte-selectors", source.as_bytes(), b"");
    assert_eq!(result.status.code(), Some(0), "{result:?}");
    assert_eq!(result.stdout, expected);

    let invalid = "?=42 @L=()";
    assert_rust_compile_error_without_output(invalid);
    let result = run_program_with_input(&temp, "storage-byte-syntax", invalid.as_bytes(), b"");
    assert!(!result.status.success(), "{result:?}");
    assert!(result.stdout.is_empty(), "{result:?}");

    let underflow = "?=42 A=~";
    struct Sink(Rc<RefCell<Vec<u8>>>);
    impl Write for Sink {
        fn write(&mut self, bytes: &[u8]) -> std::io::Result<usize> {
            self.0.borrow_mut().extend_from_slice(bytes);
            Ok(bytes.len())
        }
        fn flush(&mut self) -> std::io::Result<()> {
            Ok(())
        }
    }
    let sink = Rc::new(RefCell::new(Vec::new()));
    let mut machine = Machine::new();
    machine.set_output(Sink(sink.clone()));
    assert!(matches!(
        machine.execute_source(underflow),
        Err(SourceError::Runtime(RuntimeError::StackUnderflow))
    ));
    assert_eq!(&*sink.borrow(), b"42");
    let result = run_program_with_input(&temp, "storage-byte-underflow", underflow.as_bytes(), b"");
    assert_eq!(result.status.code(), Some(1), "{result:?}");
    assert_eq!(result.stdout, b"42", "{result:?}");
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn storage_transfers_do_not_use_a_value_stack_slot() {
    let temp = TestDir::new();
    let prefix = (0..16)
        .map(|i| format!("~={} ", 100 + i))
        .collect::<String>();
    // Two deliberately different bytes per Cell: observe aliasing, other
    // halves, index 0/255, unchanged neighbours and every prefix value.
    let setup = ".ZERO:=0 .NN:=33 @=0,$3456 @=1,$7812 @=254,$389A @=255,$4EBC I=$00FF V=$4361 ";
    let work = concat!(
        "@L=.ZERO,.NN @H=0,VH @H=IL,VL @L=IL,IL ",
        "IL=@H(IL)+2 @H=IH,IL VL=@L(0)^255 "
    );
    let observe = (0..16).map(|_| "?=~ $=',' ").collect::<String>();
    let source = format!(
        "{setup}{prefix}{work}{observe}?=I $=',' ?=V $=',' ?=@(0) $=',' ?=@(1) $=',' ?=@(254) $=',' ?=@(255)"
    );
    let mut expect = (100..116).rev().map(|v| v.to_string()).collect::<Vec<_>>();
    expect.extend([99, 0x43de, 0x6321, 0x7812, 0x389a, 0x61ff].map(|v| v.to_string()));
    let expected = expect.join(",");
    assert_eq!(
        vtlxx::Machine::new()
            .execute_source(&source)
            .unwrap()
            .output(),
        expected.as_bytes()
    );
    let out = run_program_with_input(&temp, "storage-full", source.as_bytes(), b"");
    assert_eq!(out.status.code(), Some(0), "{out:?}");
    assert_eq!(out.stdout, expected.as_bytes());
    let control = format!("{setup}{prefix}{work} W=@H(0)");
    assert_eq!(
        vtlxx::Machine::new()
            .execute_source(&control)
            .unwrap()
            .stack()
            .len(),
        16
    );
    let out = run_program_with_input(&temp, "storage-real-push", control.as_bytes(), b"");
    assert_eq!(out.status.code(), Some(2), "{out:?}");
    assert!(out.stdout.is_empty());
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn byte_wait_sources_match_reference() {
    // A reversed condition or erroneously accepted invalid source can wait
    // forever in static Rust RAM. Bound the whole test in a child process.
    const CHILD: &str = "VTLXX_SHARED_BYTE_WAIT_CHILD";
    if std::env::var_os(CHILD).is_none() {
        let mut child = TimedChild(
            Command::new(std::env::current_exe().unwrap())
                .args(["--ignored", "--exact", "byte_wait_sources_match_reference"])
                .env(CHILD, "1")
                .spawn()
                .unwrap(),
        );
        assert!(wait_bounded(&mut child.0).success());
        return;
    }

    let temp = TestDir::new();
    // The product link map checks $F000..$F1FF with seed 1234.
    let run = |name: &str, source: &str| {
        let path = temp.0.join(format!("wait-{name}.vtl"));
        fs::write(&path, source).unwrap();
        Command::new(env!("CARGO_BIN_EXE_vtlxx6502"))
            .arg(path)
            .args(["--seed", "1234", "--cycle-limit", "200000000"])
            .output()
            .unwrap()
    };
    let source = concat!(
        ".ADDR:=$F000 .MASK:=$C0 .SET:=1 .CLEAR:=0 ",
        ":=.ADDR,65 :=$F001,65 :=$F002,77 :=$F003,19 :=$F013,99 :=$F023,55 ",
        "Z=$1234 I=3 ~=1234 ",
        "&=p,8 [ *=.ADDR,.MASK,.SET AL=~ :=$F004,~+1 ",
        "*=$F001,128,.CLEAR BL=~ *=$F003,2,1 CL=~ ",
        ":=($F010,IL),~ DL=:($F020,IL) ] ",
        "p=() ?=A ?=\",\" ?=B ?=\",\" ?=C ?=\",\" ?=D ?=\",\" ?=:($F013) ?=\",\" ?=:($F004) ?=\";\" ",
        ":=.ADDR,192 :=$F003,34 :=$F013,88 :=$F023,66 p=() ",
        "?=A ?=\",\" ?=B ?=\",\" ?=C ?=\",\" ?=D ?=\",\" ?=:($F013) ?=\",\" ?=:($F004) ",
        "?=\",\" ?=Z ?=\",\" ?=:($F002) ?=\",\" ?=~"
    );
    let expected = b"65,65,19,55,19,66;192,65,34,66,34,193,4660,77,1234";
    let machine = vtlxx::Machine::new().execute_source(source).unwrap();
    let target = run("valid", source);
    assert!(target.status.success(), "{target:?}");
    assert_eq!(machine.output(), expected);
    assert_eq!(target.stdout, expected);

    let invalid = [
        "&=p,8 [ *=$F000,0,1 ]",
        "&=p,8 [ *=$F000,256,1 ]",
        "&=p,8 [ *=$F000,1,257 ]",
        "&=p,8 [ *=$F000,1,2 ]",
        "&=p,8 [ *=.LATER,1,1 ] .LATER:=$F000",
        ".DATA:=[1] &=p,8 [ *=$F000,.DATA,1 ]",
        "&=p,8 [ *=$F000,1,1,1 ]",
        "&=p [ *=$F000,1,1 ]",
        "&=p,8 [ *=$F000,1,1",
        "&=p,8 [ *=$F000,1,1 ] &=q,8 [ ~=1+ ]",
    ];
    for (index, fragment) in invalid.iter().enumerate() {
        let source = format!("?=42 {fragment}");
        assert_rust_compile_error_without_output(&source);
        let target = run(&format!("invalid-{index}"), &source);
        assert!(
            matches!(target.status.code(), Some(130 | 131)),
            "{source}: {target:?}"
        );
        assert!(target.stdout.is_empty(), "{source}: {target:?}");
    }
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn byte_memory_sources_match_reference() {
    use std::io::Cursor;
    use vtlxx::{Machine, RuntimeError, SourceError};

    let temp = TestDir::new();
    // This seed matches the product link-map test for $F000..$F1FF.
    let run = |name: &str, source: &str, input: &[u8]| {
        let path = temp.0.join(format!("byte-shared-{name}.vtl"));
        let input_path = temp.0.join(format!("byte-shared-{name}.bin"));
        fs::write(&path, source).unwrap();
        fs::write(&input_path, input).unwrap();
        Command::new(env!("CARGO_BIN_EXE_vtlxx6502"))
            .arg(path)
            .arg("--runtime-input")
            .arg(input_path)
            .args(["--seed", "1234", "--cycle-limit", "200000000"])
            .output()
            .unwrap()
    };
    let cases: &[(&str, &str, &[u8], &[u8])] = &[
        (
            "values",
            ".BASE:=-4096 :=.BASE+1,77 :=.BASE,0 ?=:(.BASE) ?=\",\" :=.BASE,128 ?=:(.BASE) ?=\",\" :=.BASE,255 ?=:(.BASE) ?=\",\" :=.BASE,256 ?=:(.BASE) ?=\",\" :=.BASE,-1 ?=:(.BASE) ?=\",\" :=.BASE,511 ?=:(.BASE) ?=\",\" ?=:(.BASE+1)",
            b"",
            b"0,128,255,0,255,255,77",
        ),
        (
            "nested",
            ".BASE:=-4096 .DATA:=[2,3] :=.BASE,1 :=.BASE+1,44 :=.BASE+2,55 :=.BASE+3,66 @=0,.BASE @=1,99 @=255,123 I=0 A=.BASE ?=:(@(I)) ?=\",\" ?=@(:(A)) ?=\",\" ?=:(.BASE+:(A)) ?=\",\" ?=:(.BASE+.DATA(0)) ?=\",\" ?=@(255)",
            b"",
            b"1,99,44,55,123",
        ),
        (
            "stack",
            ".BASE:=-4096 ~=90 :=42,.BASE,65 ~=.BASE+1,66 :=~ ~=.BASE+2,67 :=() A=:(7,.BASE) ?=A ?=\",\" ?=~ ?=\",\" ?=~ ?=\",\" ?=~ ?=\",\" ?=:(.BASE+1) ?=\",\" ?=:(.BASE+2)",
            b"",
            b"65,7,42,90,66,67",
        ),
        (
            "input",
            ".BASE:=-4096 :=($+.BASE),$ ?=:(.BASE+1) ?=\",\" ?=$",
            &[1, 2, 3],
            b"2,3",
        ),
        (
            "hex",
            ":=$F000,$CAFE ?=:(-4096)&$FF ?=\",\" :=-4095,511 ?=:($F001)",
            b"",
            b"254,255",
        ),
    ];
    for &(name, source, input, expected) in cases {
        let mut machine = Machine::new();
        machine.set_input(Cursor::new(input.to_vec()));
        machine = machine.execute_source(source).unwrap();
        let target = run(name, source, input);
        assert!(target.status.success(), "{name}: {target:?}");
        assert_eq!(machine.output(), expected, "{name}");
        assert_eq!(target.stdout, machine.output(), "{name}");
    }
    for (index, invalid) in ["A=:", "A=:()", ":=", "A=:(1", ":=1,", "A=1:2", "A=:(~)"]
        .iter()
        .enumerate()
    {
        let source = format!("?=42 &=p [ ?=1 ] {invalid}");
        assert_rust_compile_error_without_output(&source);
        let target = run(&format!("invalid-{index}"), &source, b"");
        assert_eq!(target.status.code(), Some(130), "{source}: {target:?}");
        assert!(
            String::from_utf8_lossy(&target.stderr).contains("syntax error"),
            "{source}: {target:?}"
        );
        assert!(target.stdout.is_empty(), "{source}: {target:?}");
    }
    for (index, source) in [":=()", ":=1"].iter().enumerate() {
        let machine = Machine::new();
        assert!(matches!(
            machine.execute_source(source),
            Err(SourceError::Runtime(RuntimeError::StackUnderflow))
        ));
        let target = run(&format!("underflow-{index}"), source, b"");
        assert_eq!(target.status.code(), Some(1), "{source}: {target:?}");
        assert!(
            String::from_utf8_lossy(&target.stderr).contains("guest exited with status 1"),
            "{source}: {target:?}"
        );
    }
}

#[test]
fn help_and_argument_errors_do_not_need_cc65() {
    let help = run_cli(&["--help"]);
    assert!(help.status.success());
    assert!(String::from_utf8_lossy(&help.stdout).contains("--runtime-input"));
    assert!(String::from_utf8_lossy(&help.stdout).contains("--cycle-limit"));
    assert!(String::from_utf8_lossy(&help.stdout).contains("--interactive"));

    let conflict = run_cli(&["source.vtl", "--interactive", "--runtime-input", "input"]);
    assert_eq!(conflict.status.code(), Some(2));
    assert!(conflict.stdout.is_empty());
    assert!(!conflict.stderr.is_empty());

    let invalid = run_cli(&["--unknown"]);
    assert!(!invalid.status.success());
    assert!(invalid.stdout.is_empty());
    assert!(String::from_utf8_lossy(&invalid.stderr).contains("unknown option"));
}

#[test]
fn invalid_cycle_limits_are_rejected_before_toolchain_start() {
    for args in [
        vec!["source.vtl", "--cycle-limit", "0"],
        vec!["source.vtl", "--cycle-limit", "-1"],
        vec!["source.vtl", "--cycle-limit", ""],
        vec!["source.vtl", "--cycle-limit", "12x"],
        vec!["source.vtl", "--cycle-limit", "4294967296"],
        vec!["source.vtl", "--cycle-limit"],
        vec!["source.vtl", "--cycle-limit", "10", "--cycle-limit", "20"],
    ] {
        let output = run_cli(&args);
        assert_eq!(output.status.code(), Some(2), "args={args:?}");
        assert!(output.stdout.is_empty(), "args={args:?}");
        let stderr = String::from_utf8_lossy(&output.stderr);
        assert!(stderr.contains("--cycle-limit"), "args={args:?}: {stderr}");
    }
}

#[test]
fn invalid_seed_arguments_are_rejected_before_reading_source_or_starting_cc65() {
    for args in [
        vec!["missing.vtl", "--seed", ""],
        vec!["missing.vtl", "--seed", "32768"],
        vec!["missing.vtl", "--seed", "-32769"],
        vec!["missing.vtl", "--seed", "1", "--seed", "2"],
        vec!["missing.vtl", "--seed"],
    ] {
        let output = run_cli(&args);
        assert_eq!(output.status.code(), Some(2), "args={args:?}");
        let stderr = String::from_utf8_lossy(&output.stderr);
        assert!(stderr.contains("--seed"), "args={args:?}: {stderr}");
        assert!(!stderr.contains("read source"), "args={args:?}: {stderr}");
    }
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn compiles_native_source_and_reads_binary_runtime_input() {
    let temp = TestDir::new();
    let source = temp.0.join("program.vtl");
    let input = temp.0.join("input.bin");
    fs::write(&source, b"A=65 ?=A").unwrap();
    fs::write(&input, [0, 0xff, 65]).unwrap();

    let output = Command::new(env!("CARGO_BIN_EXE_vtlxx6502"))
        .arg(&source)
        .arg("--runtime-input")
        .arg(&input)
        .output()
        .unwrap();
    assert!(
        output.status.success(),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    assert_eq!(output.stdout, b"65");
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn explicit_cycle_limit_stops_execution() {
    let temp = TestDir::new();
    let source = temp.0.join("cycle-limit.vtl");
    fs::write(&source, b"A=1").unwrap();

    let output = Command::new(env!("CARGO_BIN_EXE_vtlxx6502"))
        .arg(&source)
        .args(["--cycle-limit", "1"])
        .output()
        .unwrap();
    assert!(!output.status.success());
    assert!(output.stdout.is_empty());
    assert!(String::from_utf8_lossy(&output.stderr).contains("cycle limit"));
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn cli_seed_matches_the_fixed_xorshift16_reference_vectors() {
    let temp = TestDir::new();
    let source = temp.0.join("random.vtl");
    fs::write(&source, b"A=! B=! C=! D=! E=! F=! ?=A ?=B ?=C ?=D ?=E ?=F").unwrap();
    let cases = [
        (0, "270153093029703269729846343"),
        (1, "16576123042990058932324727857"),
        (-1, "16319122392551518160439927244"),
        (-32768, "2460826648200102368722344753"),
        (32767, "24479183911164967751802326781"),
        (-21279, "270153093029703269729846343"),
    ];
    for (seed, expected) in cases {
        let output = Command::new(env!("CARGO_BIN_EXE_vtlxx6502"))
            .arg(&source)
            .args(["--seed", &seed.to_string(), "--cycle-limit", "200000000"])
            .output()
            .unwrap();
        assert!(
            output.status.success(),
            "seed={seed}: {}",
            String::from_utf8_lossy(&output.stderr)
        );
        assert_eq!(output.stdout, expected.as_bytes(), "seed={seed}");
        let rust = Command::new(env!("CARGO_BIN_EXE_vtlxx"))
            .arg(&source)
            .args(["--seed", &seed.to_string()])
            .output()
            .unwrap();
        assert!(rust.status.success(), "seed={seed}: {rust:?}");
        assert_eq!(output.stdout, rust.stdout, "Rust/native seed={seed}");
        let repeated = Command::new(env!("CARGO_BIN_EXE_vtlxx6502"))
            .arg(&source)
            .args(["--seed", &seed.to_string(), "--cycle-limit", "200000000"])
            .output()
            .unwrap();
        assert!(repeated.status.success(), "seed={seed}: {repeated:?}");
        assert_eq!(output.stdout, repeated.stdout, "native repeat seed={seed}");
    }
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn cli_without_seed_uses_os_entropy_for_bang() {
    let temp = TestDir::new();
    let source = temp.0.join("os-entropy.vtl");
    fs::write(&source, b"A=! ?=A").unwrap();
    let output = Command::new(env!("CARGO_BIN_EXE_vtlxx6502"))
        .arg(&source)
        .output()
        .unwrap();
    assert!(
        output.status.success(),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    let value = std::str::from_utf8(&output.stdout)
        .unwrap()
        .parse::<u16>()
        .unwrap();
    assert!(value <= 32767);
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn cli_char_literals_execute_and_old_entropy_spelling_is_rejected() {
    let temp = TestDir::new();
    let output = run_program_with_input(
        &temp,
        "char-literals",
        b"A='A' B=' ' C=';' ?=A ?=B ?=C",
        b"",
    );
    assert!(output.status.success(), "{output:?}");
    assert_eq!(output.stdout, b"653259", "{output:?}");

    for (index, source) in ["A='", "A=''", "A='AB'", "?='"].iter().enumerate() {
        let result = run_program_with_input(
            &temp,
            &format!("rejected-literal-{index}"),
            source.as_bytes(),
            b"",
        );
        assert_eq!(result.status.code(), Some(130), "{source}: {result:?}");
        assert!(result.stdout.is_empty(), "{source}: {result:?}");
    }
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn bitwise_operators_execute_and_reject_invalid_forms() {
    let temp = TestDir::new();
    let source = concat!(
        "A=1|2&4 B=1|(2&4) C=2+3&1 D=(128&128)!=0 ",
        "~=5 E=~^3 @=1|2,42 F=@(7&3) %=1&1 [ G=9 ] ",
        "H=$CAFE&$00FF I=$8000|$1 J=$ACE1^$FFFF ",
        "&=p [ K=7 ] p=() #=1 K=99 ^=1 L=1!=2 M=B^-1 ",
        "?=A ?=\",\" ?=B ?=\",\" ?=C ?=\",\" ?=D ?=\",\" ",
        "?=E ?=\",\" ?=F ?=\",\" ?=G ?=\",\" ?=H ?=\",\" ",
        "?=I ?=\",\" ?=J ?=\",\" ?=K ?=\",\" ?=L ?=\",\" ?=M"
    );
    assert_runtime_input_output(
        &temp,
        "bitwise",
        source.as_bytes(),
        b"",
        b"0,1,1,1,6,42,9,254,-32767,21278,7,1,-2",
    );
    assert_runtime_input_output(
        &temp,
        "bitwise-input-order",
        b"A=($*256)|$ B=0&$ C=-1|$ D=$^$ E=$ F=$ ?=A ?=\",\" ?=B ?=\",\" ?=C ?=\",\" ?=D ?=\",\" ?=E ?=\",\" ?=F",
        &[1, 2, 3, 4, 5, 6, 7, 8],
        b"258,0,-1,3,7,8",
    );
    for (index, source) in [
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
    ]
    .iter()
    .enumerate()
    {
        let source = format!("?=42 {source}");
        let result = run_program_with_input(
            &temp,
            &format!("bitwise-invalid-{index}"),
            source.as_bytes(),
            b"Z",
        );
        assert!(!result.status.success(), "{source}: {result:?}");
        assert!(result.stdout.is_empty(), "{source}: {result:?}");
    }
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn hexadecimal_literals_and_input_execute_in_the_cli() {
    let temp = TestDir::new();
    assert_runtime_input_output(&temp, "hex", b".NUM:=$FFFF+$1 .DATA:=[$0,10,$00FF] #=$10 ?=9 ^=$10 ?=.NUM ?=.DATA(1) ?=.DATA(2) ?=$7FFF ?=$8000 ?=$ACE1 ?=$CAFE ?=$FFFF $=$41 A=$ ?=A", b"B", b"01025532767-32768-21279-13570-1A66");
    for (index, source) in [
        "A=$00000",
        "A=$a",
        "A=$1G",
        "A=+$1",
        ".NUM:=$",
        ".NUM:=-$1",
        ".DATA:=[$]",
        ".DATA:=[$0100]",
        ".DATA:=[$FFFF]",
        "^=$",
        "#=$8000",
        "^=$FFFF",
    ]
    .iter()
    .enumerate()
    {
        let source = format!("?=42 {source}");
        let result = run_program_with_input(
            &temp,
            &format!("hex-invalid-{index}"),
            source.as_bytes(),
            b"Z",
        );
        assert!(!result.status.success(), "{source}: {result:?}");
        assert!(result.stdout.is_empty(), "{source}: {result:?}");
    }
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn runtime_input_primary_read_matches_waiting_input_semantics() {
    let temp = TestDir::new();
    let cases: &[RuntimeInputCase] = &[
        ("basic", b"A=$ ?=A", &[0x41], b"65"),
        ("nul_then_basic", b"A=$ ?=A", &[0x00, 0x41], b"65"),
        (
            "repeated_nul_then_basic",
            b"A=$ ?=A",
            &[0x00, 0x00, 0x41],
            b"65",
        ),
        ("high_bytes", b"A=$ B=$ ?=A ?=B", &[0x80, 0xff], b"128255"),
        ("eof", b"A=$ ?=A", &[], b"-1"),
        ("repeated_eof", b"A=$ B=$ ?=A ?=B", &[], b"-1-1"),
        ("nul_then_eof", b"A=$ ?=A", &[0x00], b"-1"),
    ];

    for (name, source, input, expected) in cases {
        assert_runtime_input_output(&temp, name, source, input, expected);
    }

    // NUL is physically transported but discarded; 0xff remains a valid byte,
    // and only transport EOF becomes -1.
    assert_runtime_input_output(
        &temp,
        "nul_high_bytes_and_eof",
        b"A=$ B=$ C=$ D=$ ?=A ?=B ?=C ?=D",
        &[0x00, 0x7f, 0x80, 0xff],
        b"127128255-1",
    );
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn removed_template_syntax_fails_before_runtime() {
    let temp = TestDir::new();
    for (index, form) in removed_templates::FORMS.iter().enumerate() {
        let source = format!("?=42 {form} ?=99");
        let result = run_program_with_input(
            &temp,
            &format!("removed-template-{index}"),
            source.as_bytes(),
            b"",
        );
        assert_eq!(result.status.code(), Some(130), "{source}: {result:?}");
        assert!(result.stdout.is_empty(), "{source}: {result:?}");
    }
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn dotted_constants_compile_and_execute_in_source_order() {
    let temp = TestDir::new();
    let cases: &[(&str, &str, &[u8])] = &[
        (
            "forms",
            "A=1 .MAX:=16 .MIN:=-1 B=.MAX C=.MIN ?=A ?=B ?=C",
            b"116-1",
        ),
        (
            "whitespace",
            "; comment\r\n \t.AB \t:=\t-1; comment\r\n.ABCDEFGHIJKLMNOP:=32767 .LOW:=-32768 ?=.AB ?=.ABCDEFGHIJKLMNOP ?=.LOW",
            b"-132767-32768",
        ),
        (
            "arithmetic",
            ".TWO:=2 .NEG:=-1 .TWO3:=23 A=.TWO+.TWO B=1+.TWO C=.NEG D=.TWO3 ?=A ?=B ?=C ?=D ?=(A==4) ?=(B!=2)",
            b"43-12311",
        ),
        (
            "storage-control",
            ".ADDR:=5 .LIMIT:=3 .VALUE:=7 @=.ADDR,.VALUE A=@(.ADDR) %=A==.VALUE [ ?=A ] B=0 *=B<.LIMIT [ B=B+1 ] ?=B",
            b"73",
        ),
        (
            "labels-procedure",
            ".LOOP:=1 .INNER:=4 &=p [ ?=.INNER ] A=0 ^=.LOOP A=A+1 %=A<3 [ #=.LOOP ] p=() ?=A",
            b"43",
        ),
        ("same-value", ".FOO:=2 .BAR:=2 ?=.FOO ?=.BAR", b"22"),
        ("declaration-while", ".AA:=1 *=0 [ A=2 ] ?=.AA", b"1"),
        (
            "declaration-expressions",
            ".ABCDEFGHIJKLMNOP:=2 .QRSTUVWXYZABCDEF:=3 .LONGRESULTNAMEAA:=.ABCDEFGHIJKLMNOP+.QRSTUVWXYZABCDEF*4 .XX:=.LONGRESULTNAMEAA-1 ?=.XX ?=() ?=.LONGRESULTNAMEAA",
            b"19\n20",
        ),
        (
            "declaration-wrap",
            ".AA:=32767+1 .BB:=-32768-1 .CC:=30000*3 .DD:=-32768*-1 .EE:=1--2 .FF:=1+-2 ?=.AA ?=() ?=.BB ?=() ?=.CC ?=() ?=.DD ?=() ?=.EE ?=() ?=.FF",
            b"-32768\n32767\n24464\n-32768\n3\n-1",
        ),
        (
            "declaration-control",
            ".ONE:=1+0 .TWO:=.ONE+1 ; comment\r\n.ANSWER:=.TWO*2 &=p [ ?=.ANSWER ] A=0 ^=.ONE A=A+1 %=A<.TWO [ #=.ONE ] p=() ?=A",
            b"42",
        ),
    ];
    for &(name, source, expected) in cases {
        assert_runtime_input_output(&temp, name, source.as_bytes(), b"", expected);
    }
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn constant_lookup_fits_default_cycle_limit() {
    let temp = TestDir::new();
    let definitions: String = (0..93).map(|i| format!(".N{i}:={i}\n")).collect();
    let path = temp.0.join("constant-default-limit.vtl");
    fs::write(&path, format!("{definitions}?=.N0 ?=() ?=.N46 ?=() ?=.N92")).unwrap();
    let output = Command::new(env!("CARGO_BIN_EXE_vtlxx6502"))
        .arg(&path)
        .output()
        .unwrap();
    assert!(output.status.success(), "{output:?}");
    assert_eq!(output.stdout, b"0\n46\n92");
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn constant_lookup_distinguishes_prefixes_across_pages_and_kinds() {
    let temp = TestDir::new();
    let fillers: String = (0..30).map(|i| format!(".N{i}:={i}\n")).collect();
    let source = format!(
        ".AB:=17 .ABC:=[31,47] {fillers} .ABCD:=63 \
         ?=.AB ?=() ?=.ABC(1) ?=() ?=.N15 ?=() ?=.ABCD"
    );
    assert_runtime_input_output(
        &temp,
        "constant-prefix-pages",
        source.as_bytes(),
        b"",
        b"17\n47\n15\n63",
    );
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn constant_table_accepts_128_entries_and_rejects_129() {
    let temp = TestDir::new();
    let definitions: String = (0..128).map(|i| format!(".N{i}:={i}+0\n")).collect();
    let path = temp.0.join("constants.vtl");
    // Exercise every constant entry within the code arena.
    for start in (0..128).step_by(16) {
        let references: String = (start..start + 16)
            .map(|i| format!("?=.N{i} ?=()\n"))
            .collect();
        fs::write(&path, format!("{definitions}{references}")).unwrap();
        let output = Command::new(env!("CARGO_BIN_EXE_vtlxx6502"))
            .arg(&path)
            .args(["--cycle-limit", "200000000"])
            .output()
            .unwrap();
        let expected: String = (start..start + 16).map(|i| format!("{i}\n")).collect();
        assert!(output.status.success(), "{output:?}");
        assert_eq!(output.stdout, expected.as_bytes());
    }
    fs::write(&path, format!("?=42\n{definitions}.EXTRA:=1\n")).unwrap();
    let output = Command::new(env!("CARGO_BIN_EXE_vtlxx6502"))
        .arg(&path)
        .args(["--cycle-limit", "200000000"])
        .output()
        .unwrap();
    assert_eq!(output.status.code(), Some(130), "{output:?}");
    assert!(output.stdout.is_empty());
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn static_bytes_compile_and_resolve_nested_indices() {
    let temp = TestDir::new();
    let cases: &[(&str, &str, &[u8])] = &[
        (
            "mixed",
            ".DATA:=[0,127,128,255] ?=.DATA(0) ?=() ?=.DATA(1) ?=() ?=.DATA(2) ?=() ?=.DATA(3)",
            b"0\n127\n128\n255",
        ),
        (
            "lines",
            ".DATA:=[\r\n \"A; B\" ; comment\r\n 10,\"\", 0\r\n] ?=.DATA(0) ?=() ?=.DATA(1) ?=() ?=.DATA(4) ?=() ?=.DATA(5)",
            b"65\n59\n10\n0",
        ),
        (
            "nested",
            ".INDEX:=1 .INNER:=[2,0] .OUTER:=[11,22,33] @=0,1 I=0 ?=.OUTER(.INNER(I)) ?=() ?=.OUTER(.INDEX) ?=() ?=.OUTER(@(0))",
            b"33\n22\n22",
        ),
        (
            "interleaved",
            "?=1 .EMPTY:=[] .DATA:=[\"AB\"] &=p [ ?=.DATA(1) ] .NUM:=3 p=() ?=.NUM",
            b"1663",
        ),
        ("adjacent-form", ".DATA:=[\"A\"] ?=.DATA(0)", b"65"),
    ];
    for &(name, source, expected) in cases {
        assert_runtime_input_output(&temp, name, source.as_bytes(), b"", expected);
    }
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn static_bytes_share_the_constant_table_limit() {
    let temp = TestDir::new();
    let definitions: String = (0..127).map(|i| format!(".N{i}:={i}+0\n")).collect();
    let source = format!("{definitions}.DATA:=[255] ?=.N126 ?=.DATA(0)");
    assert_runtime_input_output(&temp, "mixed-table", source.as_bytes(), b"", b"126255");
    let source = format!("?=42\n{definitions}.DATA:=[] .EXTRA:=1");
    let result = run_program_with_input(&temp, "mixed-table-full", source.as_bytes(), b"");
    assert!(!result.status.success(), "{result:?}");
    assert!(result.stdout.is_empty(), "{result:?}");
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn static_byte_index_nesting_is_bounded() {
    let temp = TestDir::new();
    let nested = |depth: usize| format!("{}0{}", ".DATA(".repeat(depth), ")".repeat(depth));
    let source = format!(".DATA:=[0] ?={}", nested(16));
    assert_runtime_input_output(&temp, "static-depth-16", source.as_bytes(), b"", b"0");
    let source = format!("?=42 .DATA:=[0] ?={}", nested(17));
    let result = run_program_with_input(&temp, "static-depth-17", source.as_bytes(), b"");
    assert!(!result.status.success(), "{result:?}");
    assert!(result.stdout.is_empty(), "{result:?}");
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn invalid_static_byte_sources_do_not_start_runtime() {
    let temp = TestDir::new();
    let cases = [
        ".DATA:=[,1]",
        ".DATA:=[1,]",
        ".DATA:=[1,,2]",
        ".DATA:=[256]",
        ".DATA:=[-1]",
        ".DATA:=[1+2]",
        ".DATA:=[1\"A\"]",
        ".DATA:=[\"A\"2]",
        ".DATA:=[\"A\nB\"]",
        ".DATA:=[\"unterminated]",
        ".DATA:=[1",
        ".DATA:=\n[1]",
        ".DATA:=[1]A=2",
        ".DATA:=[1] .DATA:=2",
        ".DATA:=2 .DATA:=[1]",
        ".DATA:=[1] A=.DATA",
        ".DATA:=1 A=.DATA(0)",
        ".DATA:=[1] A=.DATA()",
        ".DATA:=[1] A=.DATA(0,1)",
        ".DATA:=[1] #=.DATA",
        ".DATA:=[1] ^=.DATA",
        "A=.DATA(0) .DATA:=[1]",
        "&=p [ .DATA:=[1] ]",
        "%=1 [ .DATA:=[1] ]",
        "*=0 [ .DATA:=[1] ]",
        ".DATA:=[1; comment\n,]",
        ".DATA:=[\"é\"]",
    ];
    for (index, source) in cases.iter().enumerate() {
        let source = format!("?=42 {source}");
        let result = run_program_with_input(
            &temp,
            &format!("static-invalid-{index}"),
            source.as_bytes(),
            b"",
        );
        assert!(!result.status.success(), "{source}: {result:?}");
        assert!(result.stdout.is_empty(), "{source}: {result:?}");
        assert!(
            String::from_utf8_lossy(&result.stderr).contains("compilation failed"),
            "{source}: {result:?}"
        );
    }
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn static_byte_reads_report_out_of_range_at_runtime() {
    let temp = TestDir::new();
    for (index, source) in [
        ".DATA:=[5] A=.DATA(-1)",
        ".DATA:=[5] A=.DATA(1)",
        ".DATA:=[] A=.DATA(0)",
    ]
    .iter()
    .enumerate()
    {
        let result = run_program_with_input(
            &temp,
            &format!("static-bounds-{index}"),
            source.as_bytes(),
            b"",
        );
        assert!(!result.status.success(), "{source}: {result:?}");
        assert!(
            !String::from_utf8_lossy(&result.stderr).contains("compilation failed"),
            "{source}: {result:?}"
        );
    }
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn oversized_static_bytes_do_not_start_runtime() {
    let temp = TestDir::new();
    // Exceed the entire 24 KiB arena, while keeping the source framing valid.
    let source = format!("?=42 .DATA:=[\"{}\"]", "A".repeat(25_000));
    let result = run_program_with_input(&temp, "static-arena-full", source.as_bytes(), b"");
    assert!(!result.status.success(), "{result:?}");
    assert!(result.stdout.is_empty(), "{result:?}");
    assert!(
        String::from_utf8_lossy(&result.stderr).contains("compilation failed"),
        "{result:?}"
    );
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn dotted_constant_errors_do_not_start_runtime() {
    let temp = TestDir::new();
    let cases = [
        "==OLD,1",
        "A=MAX",
        "^=LOOP",
        "#=LOOP",
        ". NAME:=1",
        ".MAX : =1",
        ".MAX\n:=16",
        ".MAX:=\n16",
        ".MAX:=16A=1",
        ".MAX:=16.NEXT:=2",
        ".A:=1",
        ".lower:=1",
        ".ABCDEFGHIJKLMNOPQ:=1",
        ".MAX:=32768",
        ".MAX:=-32769",
        ".MAX:=+1",
        ".MAX:=1,2",
        ".MAX:=1+",
        ".MAX:=1++2",
        ".MAX:=1+ 2",
        ".MAX:=1 +2",
        ".MAX:=1+\n2",
        ".MAX:=-.MAX",
        ".MAX:=.MAX",
        ".MAX:=.LATER .LATER:=1",
        ".DATA:=[1] .MAX:=.DATA",
        ".DATA:=[1] .MAX:=.DATA(0)",
        ".TWO:=2 .MAX:=1.TWO",
        ".TWO:=2 .MAX:=.TWO.TWO",
        ".MAX:=1+32768",
        ".MAX:=(1)",
        ".MAX:=1/2",
        ".MAX:=1%2",
        ".MAX:=1==2",
        ".MAX:='A'",
        ".MAX:=A",
        ".MAX:=!",
        ".MAX:=~",
        ".DUP:=1 .DUP:=2",
        "A=.LATER .LATER:=1",
        ".MAX:=2 A=.MAXIMUM",
        "A=.MISSING",
        "A=.A",
        "A=..MAX",
        "A=.max",
        ".NEG:=-1 ^=.NEG",
        ".NEG:=-1 #=.NEG",
        "&=p [ .INNER:=1 A=.INNER ]",
        "%=1 [ .INNER:=1 ]",
        "*=0 [ .INNER:=1 ]",
        "&=p [ ==INNER,1 ]",
        "%=1 [ ==INNER,1 ]",
        "*=0 [ ==INNER,1 ]",
        ".TWO:=2 A=1.TWO",
        ".TWO:=2 A=.TWO.TWO",
        ".NEG:=-1 A=1.NEG",
        ".TWO:=2 A=.TWO3",
    ];
    for (index, source) in cases.iter().enumerate() {
        let source = format!("?=42 {source}");
        let result = run_program_with_input(
            &temp,
            &format!("constant-error-{index}"),
            source.as_bytes(),
            b"",
        );
        assert!(!result.status.success(), "{source}: {result:?}");
        assert!(result.stdout.is_empty(), "{source}: {result:?}");
        assert!(
            String::from_utf8_lossy(&result.stderr).contains("compilation failed"),
            "{source}: {result:?}"
        );
    }
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn dotted_constant_sources_match_both_implementations() {
    use vtlxx::Machine;

    let temp = TestDir::new();
    for (name, source, expected) in [
        (
            "shared-forms",
            "A=1 .MAX \t:=\t3 .LOOP:=1 ; comment\r\n^=.LOOP A=A+1 %=A<.MAX [ #=.LOOP ] ?=A ?=\".MAX\"",
            b"3.MAX".as_slice(),
        ),
        (
            "shared-storage",
            ".ADDR:=7 .TWO:=2 @=.ADDR,.TWO ?=@(.ADDR)+.TWO",
            b"4".as_slice(),
        ),
    ] {
        let mut machine = Machine::new();
        machine = machine.execute_source(source).unwrap();
        assert_eq!(machine.output(), expected, "{name}");
        assert_runtime_input_output(&temp, name, source.as_bytes(), b"", expected);
    }

    for (index, source) in [
        ".TWO:=2 A=1.TWO",
        ".TWO:=2 A=.TWO.TWO",
        ".NEG:=-1 A=1.NEG",
        ".MAX:=16.NEXT:=2",
        "A=.UNDEFINED",
        "&=p [ .INNER:=1 ]",
    ]
    .iter()
    .enumerate()
    {
        let machine = Machine::new();
        assert!(machine.execute_source(source).is_err(), "{source}");
        let output = run_program_with_input(
            &temp,
            &format!("shared-error-{index}"),
            source.as_bytes(),
            b"",
        );
        assert!(!output.status.success(), "{source}: {output:?}");
        assert!(output.stdout.is_empty(), "{source}: {output:?}");
    }

    let source = ".GOOD:=1 ?=42 &=p [ ?=.GOOD ] A=.MISSING";
    assert_rust_compile_error_without_output(source);
    let output = run_program_with_input(&temp, "shared-failure-profile", source.as_bytes(), b"");
    assert!(!output.status.success());
    assert!(output.stdout.is_empty());
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn bitwise_sources_match_reference() {
    use std::io::Cursor;
    use vtlxx::Machine;

    let temp = TestDir::new();
    let cases: &[(&str, &str, &[u8], &[u8])] = &[
        (
            "decimal-bits",
            "?=255&-256 ?=\",\" ?=255|-256 ?=\",\" ?=255^-256 ?=\",\" ?=-32768&32767 ?=\",\" ?=-32768|1 ?=\",\" ?=-32768^32767 ?=\",\" ?=1|2&4 ?=\",\" ?=1|(2&4) ?=\",\" ?=5^-1 ~=42 ~=255&-256 ?=\",\" ?=~ ?=\",\" ?=~",
            b"",
            b"0,-1,-1,0,-32767,-1,0,1,-6,0,42",
        ),
        (
            "masks",
            "A=160 B=A|5 C=B&(5^-1) D=C^128 E=(D&32)!=0 F=255&((160|5)^(5&255)) ?=B ?=\",\" ?=C ?=\",\" ?=D ?=\",\" ?=E ?=\",\" ?=F",
            b"",
            b"165,160,32,1,160",
        ),
        (
            "hex-bits",
            "?=$CAFE&$00FF ?=\",\" ?=$8000|$1 ?=\",\" ?=$ACE1^$FFFF &=p [ A=7 ] p=() #=1 A=99 ^=1 ?=\",\" ?=A",
            b"",
            b"254,-32767,21278,7",
        ),
        (
            "input-order",
            "A=($*256)|$ B=0&$ C=-1|$ D=$^$ E=$ F=$ ?=A ?=\",\" ?=B ?=\",\" ?=C ?=\",\" ?=D ?=\",\" ?=E ?=\",\" ?=F",
            &[1, 2, 3, 4, 5, 6, 7, 8],
            b"258,0,-1,3,7,8",
        ),
    ];
    for &(name, source, input, expected) in cases {
        let mut machine = Machine::new();
        machine.set_input(Cursor::new(input.to_vec()));
        machine = machine.execute_source(source).unwrap();
        let target = run_program_with_input(&temp, name, source.as_bytes(), input);
        assert!(target.status.success(), "{name}: {target:?}");
        assert_eq!(machine.output(), expected, "{name}");
        assert_eq!(target.stdout, machine.output(), "{name}");
    }

    for (index, invalid) in [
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
    ]
    .iter()
    .enumerate()
    {
        let source = format!("?=42 &=p [ ?=1 ] {invalid}");
        assert_rust_compile_error_without_output(&source);
        let target = run_program_with_input(
            &temp,
            &format!("bitwise-shared-error-{index}"),
            source.as_bytes(),
            b"",
        );
        assert!(!target.status.success(), "{source}: {target:?}");
        assert!(target.stdout.is_empty(), "{source}: {target:?}");
    }
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn hexadecimal_sources_match_reference() {
    use std::io::Cursor;
    use vtlxx::Machine;

    let temp = TestDir::new();
    let cases: &[(&str, &str, &[u8], &[u8])] = &[
        (
            "values",
            ".NUM:=$7FFF+$1 .CALC:=$2+$3*$4 .DATA:=[\"AB\", $0 $A, $00FF] ?=$7FFF ?=\",\" ?=$8000 ?=\",\" ?=$FFFF ?=\",\" ?=.NUM ?=\",\" ?=.CALC ?=\",\" ?=.DATA(0) ?=\",\" ?=.DATA(1) ?=\",\" ?=.DATA(2) ?=\",\" ?=.DATA(3) ?=\",\" ?=.DATA(4)",
            b"",
            b"32767,-32768,-1,-32768,20,65,66,0,10,255",
        ),
        (
            "labels",
            "#=$7FFF ?=9 ^=$7FFF ?=1 #=$0 ?=9 ^=$0 ?=2",
            b"",
            b"12",
        ),
        (
            "input",
            "A=$ B=$+1 C=$==65 D=$CAFE $=$41 $=$ E=$ F=$ ?=A ?=\",\" ?=B ?=\",\" ?=C ?=\",\" ?=D ?=\",\" ?=E ?=\",\" ?=F",
            &[0, 65, 66, 65, 67, 68],
            b"AC65,67,1,-13570,68,-1",
        ),
    ];
    for &(name, source, input, expected) in cases {
        let mut machine = Machine::new();
        machine.set_input(Cursor::new(input.to_vec()));
        machine = machine.execute_source(source).unwrap();
        let target = run_program_with_input(&temp, name, source.as_bytes(), input);
        assert!(target.status.success(), "{name}: {target:?}");
        assert_eq!(machine.output(), expected, "{name}");
        assert_eq!(target.stdout, machine.output(), "{name}");
    }

    for (index, invalid) in [
        "A=$10000",
        "A=$00000",
        "A=$ff",
        "A=$1G",
        "A=$1$2",
        "A=-$1",
        "A=+$1",
        ".NUM:=$",
        ".NUM:=-$1",
        ".NUM:=$00000",
        ".NUM:=$a",
        ".NUM:=$1G",
        ".DATA:=[$]",
        ".DATA:=[$0100]",
        ".DATA:=[$FFFF]",
        ".DATA:=[$ff]",
        "^=$",
        "#=$",
        "^=$8000",
        "#=$FFFF",
        "^=$00000",
    ]
    .iter()
    .enumerate()
    {
        let source = format!("?=42 &=p [ ?=1 ] {invalid}");
        assert_rust_compile_error_without_output(&source);
        let target = run_program_with_input(
            &temp,
            &format!("hex-shared-error-{index}"),
            source.as_bytes(),
            b"",
        );
        assert!(!target.status.success(), "{source}: {target:?}");
        assert!(target.stdout.is_empty(), "{source}: {target:?}");
    }
}

#[test]
#[cfg(any(target_os = "linux", target_os = "windows"))]
fn oversized_source_is_rejected_before_toolchain_start() {
    let temp = TestDir::new();
    let source = temp.0.join("oversized.vtl");
    fs::write(&source, vec![b' '; u16::MAX as usize + 1]).unwrap();
    let output = Command::new(env!("CARGO_BIN_EXE_vtlxx6502"))
        .arg(&source)
        .output()
        .unwrap();
    assert!(!output.status.success());
    assert!(output.stdout.is_empty());
    assert!(String::from_utf8_lossy(&output.stderr).contains("maximum supported length"));
}

#[test]
#[cfg(not(any(target_os = "linux", target_os = "windows")))]
fn execution_is_rejected_before_source_or_tool_access() {
    let temp = TestDir::new();
    let output = Command::new(env!("CARGO_BIN_EXE_vtlxx6502"))
        .arg(temp.0.join("missing.vtl"))
        .env("PATH", &temp.0)
        .output()
        .unwrap();
    assert_eq!(output.status.code(), Some(2));
    assert!(output.stdout.is_empty());
    assert!(String::from_utf8_lossy(&output.stderr).contains("supported only on Linux"));
}

#[test]
#[cfg(target_os = "windows")]
fn interactive_is_rejected_before_source_or_tool_access() {
    let temp = TestDir::new();
    for options in [&["--interactive"][..], &["--interactive", "--raw-tty"][..]] {
        let output = Command::new(env!("CARGO_BIN_EXE_vtlxx6502"))
            .arg(temp.0.join("missing.vtl"))
            .args(options)
            .env("PATH", &temp.0)
            .output()
            .unwrap();
        assert_eq!(output.status.code(), Some(2));
        assert!(output.stdout.is_empty());
        let stderr = String::from_utf8_lossy(&output.stderr);
        assert!(stderr.contains("supported only on Linux"), "{stderr}");
        assert!(!stderr.contains("read source"), "{stderr}");
    }
    let source = temp.0.join("nes.vtl");
    fs::write(&source, b";@target nes-nrom\n;@chr missing.chr\nA=1\n").unwrap();
    let output = Command::new(env!("CARGO_BIN_EXE_vtlxx6502"))
        .arg(source)
        .arg("--interactive")
        .env("PATH", &temp.0)
        .output()
        .unwrap();
    assert_eq!(output.status.code(), Some(2));
    assert!(String::from_utf8_lossy(&output.stderr).contains("supported only on Linux"));
    let output = run_cli(&["missing.vtl", "--target", "nes-nrom", "--interactive"]);
    assert_eq!(output.status.code(), Some(2));
    assert!(String::from_utf8_lossy(&output.stderr).contains("NES target does not support"));
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn while_rhs_runs_in_native_and_rejects_legacy_syntax() {
    let temp = TestDir::new();
    let success = run_program_with_input(&temp, "while-rhs", b"A=0 *=A<3 [ ?=A A=A+1 ] ?=A", &[]);
    assert!(success.status.success(), "{:?}", success.stderr);
    assert_eq!(success.stdout, b"0123");

    let failure = run_program_with_input(&temp, "while-legacy", b"*=() [ ~=0 ] [ ?=9 ]", &[]);
    assert!(!failure.status.success());
    assert!(failure.stdout.is_empty());
    assert!(String::from_utf8_lossy(&failure.stderr).contains("compilation failed"));
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn compile_stack_201_byte_fixture_matches_reference() {
    let temp = TestDir::new();
    let source = format!(
        "%=0 [ {}A={}0+0{}{} ?=A",
        "%=1 [ ".repeat(15),
        "0+(".repeat(16),
        ")".repeat(16),
        " ]".repeat(16)
    );
    assert_eq!(source.len(), 201);
    let path = temp.0.join("stack-201.vtl");
    fs::write(&path, &source).unwrap();
    let reference = Command::new(env!("CARGO_BIN_EXE_vtlxx"))
        .arg(&path)
        .output()
        .unwrap();
    let target = run_program_with_input(&temp, "stack-201", source.as_bytes(), b"");
    assert_eq!(reference.status.code(), Some(0), "{reference:?}");
    assert_eq!(target.status.code(), reference.status.code(), "{target:?}");
    assert_eq!(reference.stdout, b"0");
    assert_eq!(target.stdout, reference.stdout);
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn literal_output_matches_reference_and_preserves_runtime_state() {
    let temp = TestDir::new();
    let cases: &[(&str, &str, &[u8])] = &[
        ("hello", "?=\"HELLO\"", b"HELLO"),
        ("empty", "?=\"\"", b""),
        ("contents", "?=\"A B;[ ]\\C\"", b"A B;[ ]\\C"),
        ("nul-tab", "?=\"A\0\tB\"", b"A\0\tB"),
        ("adjacent", "?=\"A\" ?=42 ?=() $=66", b"A42\nB"),
        ("stack", "~=7 ?=\"OK\" A=~ ?=A", b"OK7"),
        (
            "control",
            "?=\"T\" &=p [ ?=\"P\" ?=1 ] p=() %=1 [ ?=\"I\" ] A=0 *=A<2 [ ?=\"W\" A=A+1 ] p=() ?=() $=66",
            b"TP1IWWP1\nB",
        ),
    ];
    for &(name, source, expected) in cases {
        let path = temp.0.join(format!("{name}-reference.vtl"));
        fs::write(&path, source).unwrap();
        let reference = Command::new(env!("CARGO_BIN_EXE_vtlxx"))
            .arg(&path)
            .output()
            .unwrap();
        let target = run_program_with_input(&temp, name, source.as_bytes(), b"");
        assert!(reference.status.success(), "{name}: {reference:?}");
        assert!(target.status.success(), "{name}: {target:?}");
        assert_eq!(reference.stdout, expected, "{name}");
        assert_eq!(target.stdout, reference.stdout, "{name}");
    }

    let input = run_program_with_input(&temp, "input", b"?=\"PROMPT: \" A=$ ?=A", b"A");
    assert!(input.status.success(), "{input:?}");
    assert_eq!(input.stdout, b"PROMPT: 65");
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn literal_output_crosses_chunk_boundaries() {
    let temp = TestDir::new();
    for length in [255, 256, 511] {
        // Vary the bytes around chunk boundaries so omissions and repeats are visible.
        let literal: String = (0..length)
            .map(|i| (b'A' + (i % 26) as u8) as char)
            .collect();
        let source = format!("?=\"{literal}\"");
        let path = temp.0.join(format!("reference-{length}.vtl"));
        fs::write(&path, &source).unwrap();
        let reference = Command::new(env!("CARGO_BIN_EXE_vtlxx"))
            .arg(&path)
            .output()
            .unwrap();
        let target =
            run_program_with_input(&temp, &format!("chunk-{length}"), source.as_bytes(), b"");
        assert!(reference.status.success(), "{length}: {reference:?}");
        assert!(target.status.success(), "{length}: {target:?}");
        assert_eq!(reference.stdout, literal.as_bytes());
        assert_eq!(target.stdout, reference.stdout);
    }
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn invalid_or_oversized_literals_do_not_start_runtime() {
    let temp = TestDir::new();
    for (index, source) in [
        "?=\"unterminated",
        "?=\"line\nend\"",
        "?=\"line\rend\"",
        "?=\"A\"tail",
        "?=\"é\"",
        "?=\"A\"+1",
        "?=\"A\"?=2",
        "A=\"A\"",
    ]
    .iter()
    .enumerate()
    {
        let source = format!("?=42 {source}");
        let result =
            run_program_with_input(&temp, &format!("invalid-{index}"), source.as_bytes(), b"");
        assert!(!result.status.success(), "{source}: {result:?}");
        assert!(result.stdout.is_empty(), "{source}: {result:?}");
        assert_eq!(result.status.code(), Some(130), "{source}: {result:?}");
        assert!(
            String::from_utf8_lossy(&result.stderr).contains("syntax error"),
            "{source}: {result:?}"
        );
    }

    let source = format!(
        "&=a{{}} [ {{}}=1 ] &=p [ ?=\"{}\" ] ?=\"{}\" p=()",
        "A".repeat(13000),
        "B".repeat(13000)
    );
    let result = run_program_with_input(&temp, "arena-full", source.as_bytes(), b"");
    assert!(!result.status.success(), "{result:?}");
    assert!(result.stdout.is_empty(), "{result:?}");
    assert!(
        String::from_utf8_lossy(&result.stderr).contains("compilation failed"),
        "{result:?}"
    );
}

// A timeout must also clean up a stuck CLI, so failing streaming tests cannot
// leave a child running or wait forever for its output.
struct TimedChild(Child);

impl Drop for TimedChild {
    fn drop(&mut self) {
        let _ = self.0.kill();
        let _ = self.0.wait();
    }
}

fn wait_bounded(child: &mut Child) -> std::process::ExitStatus {
    let deadline = Instant::now() + Duration::from_secs(20);
    loop {
        if let Some(status) = child.try_wait().unwrap() {
            return status;
        }
        assert!(Instant::now() < deadline, "interactive CLI timed out");
        std::thread::sleep(Duration::from_millis(10));
    }
}

#[test]
#[cfg(target_os = "linux")]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn interactive_prompts_are_visible_before_each_input() {
    let temp = TestDir::new();
    let source = temp.0.join("prompt.vtl");
    fs::write(&source, b"$=62 $=32 A=$ ?=A $=62 $=32 B=$ ?=B").unwrap();
    let mut child = TimedChild(
        Command::new(env!("CARGO_BIN_EXE_vtlxx6502"))
            .arg(&source)
            .arg("--interactive")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .spawn()
            .unwrap(),
    );
    let mut stdout = child.0.stdout.take().unwrap();
    let (tx, rx) = mpsc::channel();
    std::thread::spawn(move || {
        let mut byte = [0];
        while let Ok(1) = stdout.read(&mut byte) {
            if tx.send(byte[0]).is_err() {
                break;
            }
        }
    });
    let receive = |expected: &[u8]| {
        for &byte in expected {
            assert_eq!(rx.recv_timeout(Duration::from_secs(20)).unwrap(), byte);
        }
    };
    receive(b"> ");
    let mut stdin = child.0.stdin.take().unwrap();
    stdin.write_all(b"A").unwrap();
    receive(b"65> ");
    stdin.write_all(b"B").unwrap();
    receive(b"66");
    assert!(wait_bounded(&mut child.0).success());
    assert!(rx.recv_timeout(Duration::from_secs(2)).is_err());
}

#[test]
#[cfg(target_os = "linux")]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn interactive_literal_prompt_precedes_input() {
    let temp = TestDir::new();
    let source = temp.0.join("interactive-input.vtl");
    fs::write(
        &source,
        b"?=\"ENTER ONE CHARACTER: \"\nA=$\n?=\"ASCII: \"\n?=A\n?=()\n",
    )
    .unwrap();
    let mut child = TimedChild(
        Command::new(env!("CARGO_BIN_EXE_vtlxx6502"))
            .arg(&source)
            .arg("--interactive")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .spawn()
            .unwrap(),
    );
    let mut stdout = child.0.stdout.take().unwrap();
    let (tx, rx) = mpsc::channel();
    std::thread::spawn(move || {
        let mut byte = [0];
        while let Ok(1) = stdout.read(&mut byte) {
            if tx.send(byte[0]).is_err() {
                break;
            }
        }
    });
    let receive = |expected: &[u8]| {
        for &byte in expected {
            assert_eq!(rx.recv_timeout(Duration::from_secs(20)).unwrap(), byte);
        }
    };
    receive(b"ENTER ONE CHARACTER: ");
    assert!(rx.recv_timeout(Duration::from_millis(100)).is_err());
    child.0.stdin.take().unwrap().write_all(b"A\n").unwrap();
    receive(b"ASCII: 65\n");
    assert!(wait_bounded(&mut child.0).success());
    assert!(rx.recv_timeout(Duration::from_secs(2)).is_err());
}

#[test]
#[cfg(target_os = "linux")]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn interactive_input_bytes_eof_and_output_match_batch() {
    let temp = TestDir::new();
    let source_bytes = b"A=$ B=$ C=$ D=$ ?=A ?=B ?=C ?=D";
    let input = [0, 0x7f, 0x80, 0xff];
    let batch = run_program_with_input(&temp, "batch-comparison", source_bytes, &input);
    assert!(batch.status.success(), "{:?}", batch.stderr);
    let source = temp.0.join("interactive-comparison.vtl");
    fs::write(&source, source_bytes).unwrap();
    let mut child = TimedChild(
        Command::new(env!("CARGO_BIN_EXE_vtlxx6502"))
            .arg(&source)
            .arg("--interactive")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .spawn()
            .unwrap(),
    );
    child.0.stdin.take().unwrap().write_all(&input).unwrap();
    assert!(wait_bounded(&mut child.0).success());
    let mut actual = Vec::new();
    child
        .0
        .stdout
        .take()
        .unwrap()
        .read_to_end(&mut actual)
        .unwrap();
    assert_eq!(actual, batch.stdout);
    assert_eq!(actual, b"127128255-1");
}

#[test]
#[cfg(target_os = "linux")]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn interactive_early_exit_compile_failure_and_cycle_limit() {
    let temp = TestDir::new();
    let source = temp.0.join("early.vtl");
    fs::write(&source, b"?=42").unwrap();
    let mut child = TimedChild(
        Command::new(env!("CARGO_BIN_EXE_vtlxx6502"))
            .arg(&source)
            .arg("--interactive")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .spawn()
            .unwrap(),
    );
    // Keep stdin open throughout: the child must not wait for an input EOF.
    assert!(wait_bounded(&mut child.0).success());
    let mut output = Vec::new();
    child
        .0
        .stdout
        .take()
        .unwrap()
        .read_to_end(&mut output)
        .unwrap();
    assert_eq!(output, b"42");

    let limited = Command::new(env!("CARGO_BIN_EXE_vtlxx6502"))
        .arg(&source)
        .args(["--interactive", "--cycle-limit", "1"])
        .stdin(Stdio::null())
        .output()
        .unwrap();
    assert!(!limited.status.success());
    assert!(limited.stdout.is_empty());
    assert!(String::from_utf8_lossy(&limited.stderr).contains("cycle limit"));

    fs::write(&source, b"A=").unwrap();
    let invalid = Command::new(env!("CARGO_BIN_EXE_vtlxx6502"))
        .arg(&source)
        .arg("--interactive")
        .stdin(Stdio::null())
        .output()
        .unwrap();
    assert!(!invalid.status.success());
    assert!(invalid.stdout.is_empty());
    assert!(String::from_utf8_lossy(&invalid.stderr).contains("compilation failed"));
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn direct_byte_conditions_are_unsigned_pure_branches() {
    let temp = TestDir::new();
    let check = |source: &str, expected: &[u8]| {
        let rust = vtlxx::Machine::new().execute_source(source).unwrap();
        assert_eq!(rust.output(), expected, "{source}");
        assert_runtime_input_output(&temp, "condition", source.as_bytes(), b"", expected);
    };
    for left in [0_u8, 127, 128, 255] {
        for right in [0_u8, 127, 128, 255] {
            let mut src = format!(
                ".NN:={right} A={} Z={} &=p [ ",
                u16::from_le_bytes([left, right]) as i16,
                u16::from_be_bytes([right, 13]) as i16
            );
            let mut expected = Vec::new();
            for (op, result) in [
                ("==", left == right),
                ("!=", left != right),
                ("<", left < right),
                ("<=", left <= right),
                (">", left > right),
                (">=", left >= right),
            ] {
                for rhs in ["ZH", "AH", ".NN", &right.to_string()] {
                    src.push_str(&format!("%=AL{op}{rhs} [ ?=\"t\" ] [ ?=\"f\" ] "));
                    expected.push(if result { b't' } else { b'f' });
                }
            }
            src.push_str("%=AL [ ?=\"n\" ] ] p=()");
            if left != 0 {
                expected.push(b'n');
            }
            check(&src, &expected);
        }
    }
    let prefix = (1..=16).map(|n| format!("~={n} ")).collect::<String>();
    let drain = "?=~ ?=\",\" ".repeat(16);
    let expected = (1..=16).rev().map(|n| format!("{n},")).collect::<String>();
    let long_arm = "CL=CL+1 ".repeat(40);
    let source = format!(
        "A=$807F Z=$FF00 {prefix} &=p [ %=AL>ZH [ {long_arm} ] [ %=ZH>AH [ X=1 ] ] ] p=() {drain} ?=X ?=\",\" ?=A ?=\",\" ?=Z"
    );
    check(&source, format!("{expected}1,-32641,-256").as_bytes());
    for text in ["%=(AL) [ ]", "%=AL [ ~=42 ]"] {
        let source = format!("A=1 {prefix} {text}");
        let out = run_program_with_input(&temp, "overflow", source.as_bytes(), b"");
        assert_eq!(out.status.code(), Some(2), "{out:?}");
    }
    check(
        "A=0 B=2 *=AL<3 [ AL=AL+1 %=AL<=2 [ ?=AL ] ] %=(AL)==B [ ?=\"x\" ] %=(AL+1) [ ?=\"a\" ] %=A>BL [ ?=\"b\" ] ~=5 %=~ [ ?=\"c\" ] C=AL>BL ?=C",
        b"12abc1",
    );
    for tail in [
        "==B",
        "==:(1)",
        "==:(1,ZL)",
        "==@L(0)",
        "==.DATA(0)",
        "==.DATA",
        "==.BIG",
        "==.UNKNOWN",
        "==-1",
        "==256",
        "=='x'",
        "==",
        "==1,2",
        "==1+2",
        "=1",
        "!1",
        ">=1<2",
        "+1",
        "<=(1)",
    ] {
        let source = format!("?=42 .DATA:=[7] .BIG:=256 %=AL{tail} [ ]");
        assert_rust_compile_error_without_output(&source);
        let out = run_program_with_input(&temp, "invalid", source.as_bytes(), b"");
        assert!(
            !out.status.success() && out.stdout.is_empty(),
            "{source}: {out:?}"
        );
    }
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn ordinary_static_byte_seed_is_a_pure_early_bound_operand() {
    let temp = TestDir::new();
    let fillers = (0..83).map(|n| format!(".N{n}:={n} ")).collect::<String>();
    let prefix = (100..116).map(|v| format!("~={v} ")).collect::<String>();
    let drain = "?=~ $=',' ".repeat(16);
    let source = format!(
        ".IX:=1 .OTHER:=[8,71,9] {fillers}.TB:=[13,29,91] {prefix} A=$A555 \
         AL=.TB(.IX)+.IX B=A A=$A501 AL=.TB(AL) {drain}?=B $=',' ?=A"
    );
    let expected = (100..116)
        .rev()
        .map(|v| format!("{v},"))
        .collect::<String>()
        + "-23266,-23267";
    assert_eq!(
        vtlxx::Machine::new()
            .execute_source(&source)
            .unwrap()
            .output(),
        expected.as_bytes()
    );
    assert_runtime_input_output(
        &temp,
        "static-seed-stack",
        source.as_bytes(),
        b"",
        expected.as_bytes(),
    );
    let control = format!(".TB:=[1] {prefix} AL=.TB(0) B=.TB(0)");
    assert_eq!(
        vtlxx::Machine::new()
            .execute_source(&control)
            .unwrap()
            .stack()
            .len(),
        16
    );
    let out = run_program_with_input(&temp, "static-real-push", control.as_bytes(), b"");
    assert_eq!(out.status.code(), Some(2), "{out:?}");
    for suffix in [
        "AL=.TB",
        "AL=.TB()",
        "AL=.TB(1,0)",
        "AL=.TB(I)",
        "AL=.TB(-1)",
        "AL=.TB(256)",
        "AL=.TB(.BIG)",
        "AL=.TB(1+1)",
        "AL=.TB(.TB)",
        "AL=.TB(.TB(0))",
        "AL=.TB(:($F000))",
        "AL=.XX(0)",
        "AL=.NEXT(0) .NEXT:=[1]",
        "AL=.IX(0)",
        "AL=1+.TB(0)",
        "&=p,8 [ AL=.TB(0) ]",
        "@H=0,.TB(0)",
        "%=IL==.TB(0) [ ]",
        "AL=.TB(3)+",
    ] {
        let src = format!(".IX:=1 .BIG:=256 .TB:=[0,255,91] ?=42 {suffix}");
        assert_rust_compile_error_without_output(&src);
        let out = run_program_with_input(&temp, "static-bad", src.as_bytes(), b"");
        assert!(
            matches!(out.status.code(), Some(130 | 131)) && out.stdout.is_empty(),
            "{src}: {out:?}"
        );
    }
    for len in [0usize, 1, 255, 256, 257] {
        let table = (0..len)
            .map(|n| (n as u8 ^ 255).to_string())
            .collect::<Vec<_>>()
            .join(",");
        let mut indices = vec![0, len.saturating_sub(1).min(255), len.min(255), 255];
        indices.dedup();
        for ix in indices {
            for operand in [ix.to_string(), "IH".to_owned()] {
                let src = format!(
                    ".TB:=[{table}] A=$A55A I={} ?=42 AH=.TB({operand}) ?=A",
                    ((ix << 8) | 17) as u16 as i16
                );
                let out = run_program_with_input(&temp, "static-bound", src.as_bytes(), b"");
                if ix < len {
                    let want = format!("42{}", ((((ix ^ 255) << 8) | 0x5a) as u16) as i16);
                    assert_eq!(
                        vtlxx::Machine::new().execute_source(&src).unwrap().output(),
                        want.as_bytes()
                    );
                    assert_eq!(
                        (out.status.code(), out.stdout.as_slice()),
                        (Some(0), want.as_bytes()),
                        "{src}"
                    );
                } else {
                    assert!(matches!(
                        vtlxx::Machine::new().execute_source(&src),
                        Err(vtlxx::SourceError::Runtime(
                            vtlxx::RuntimeError::StaticDataOutOfBounds
                        ))
                    ));
                    assert_eq!(
                        (out.status.code(), out.stdout.as_slice()),
                        (Some(7), b"42".as_slice()),
                        "{src}"
                    );
                }
            }
        }
    }
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn ordinary_and_fixed_byte_shifts_use_a_resolved_count_and_no_stack_slot() {
    let temp = TestDir::new();
    let mut src = String::from(".SH:=4 A=$5A33 ");
    let mut expected = String::new();
    // Arithmetic oracle does not run the Rust compiler or duplicate 6502 opcodes.
    for v in [0u16, 1, 0x80, 0xff, 0x97] {
        for (n, count) in [(1, "1"), (4, ".SH"), (7, "$7")] {
            for (op, value) in [("<<", v * (1 << n) % 256), (">>", v / (1 << n))] {
                src.push_str(&format!("B={v} AL=BL{op}{count} ?=A $=',' "));
                expected.push_str(&format!("{},", 0x5a00 + value));
            }
        }
    }
    assert_runtime_input_output(&temp, "shift", src.as_bytes(), b"", expected.as_bytes());
    for (src, expected) in [
        ("A=$A181 AH=AL>>1+2<<1|AL ?=AH ?=AL", "133129"),
        (
            ".SH:=4 .TB:=[233 151] I=1 @L=1,197 AL=.TB(IL)>>.SH BL=@L(IL)<<1 ?=AL ?=BL",
            "9138",
        ),
        (
            ".ADDR:=$F020 .SH:=4 I=1 J=3 :=$F021,147 &=p,8 [ :=(.ADDR,JL),:(.ADDR,IL)>>.SH CL=~<<1 :=.ADDR,~ BL=~ ] p=() ?=CL ?=BL ?=:($F023) ?=:($F020)",
            "1818918",
        ),
        ("A=$5A01 %=AL<=1 [ BL=8>>1 ] %=A>2 [ BH=1 ] ?=B", "260"),
    ] {
        assert_runtime_input_output(&temp, "shift", src.as_bytes(), b"", expected.as_bytes());
    }
    let prefix = (0..16)
        .map(|i| format!("~={} ", 0x1181 + 0x103 * i))
        .collect::<String>();
    let drain = "?=~ $=',' ".repeat(16);
    let src = format!("{prefix}A=$6F81 AL=AL<<1 {drain}?=A");
    let expected = (0..16)
        .rev()
        .map(|i| format!("{},", 0x1181 + 0x103 * i))
        .collect::<String>()
        + "28418";
    assert_runtime_input_output(
        &temp,
        "shift-full",
        src.as_bytes(),
        b"",
        expected.as_bytes(),
    );
    let src = format!("{prefix}A=$6F81 AL=AL<<1 ~=1");
    let out = run_program_with_input(&temp, "shift-overflow", src.as_bytes(), b"");
    assert_eq!(out.status.code(), Some(2), "{out:?}");
    for (tail, status) in [
        ("AL=1>>0", 131),
        ("AL=1>>-0", 131),
        ("AL=1>>-1", 131),
        ("AL=1>>8", 131),
        ("AL=1>>256", 131),
        ("AL=1>>$a", 131),
        ("AL=1>>.XX", 130),
        ("AL=1>>.TT", 130),
        ("AL=1<<.FF .FF:=4", 130),
        ("AL=1>>A", 130),
        ("AL=1>>AH", 130),
        ("AL=1>>~", 130),
        ("AL=1>>:(0)", 130),
        ("AL=1>>(1+2)", 130),
        ("AL=1>>", 130),
        ("AL=1>>4Z", 130),
        ("AL=1< >1", 130),
        ("AL=1><1", 130),
        ("AL=1>> 1", 130),
        ("%=AL>>1 [ ]", 130),
        ("&=p,8 [ ~=~<<1 ]", 130),
        ("AL=8>>1 BL=~<<1", 130),
        ("&=p,8 [ *=$2002,1>>1,0 ]", 130),
    ] {
        let src = format!("?=42 .TT:=[1] {tail}");
        assert_rust_compile_error_without_output(&src);
        let out = run_program_with_input(&temp, "shift-invalid", src.as_bytes(), b"");
        assert_eq!(
            (out.status.code(), out.stdout.as_slice()),
            (Some(status), b"".as_slice()),
            "{src}: {out:?}"
        );
    }
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn word_shifts_change_only_the_top_and_evaluate_only_the_value() {
    let temp = TestDir::new();
    let mut src = String::from(".SH:=4 ");
    let mut expected = String::new();
    for value in [0u32, 1, 255, 0x8000, 0xffff, 0x81a7] {
        for (n, count) in [(1, "1"), (4, ".SH"), (8, "$8"), (15, "$F")] {
            for (op, result) in [("<<", value * (1 << n)), (">>", value / (1 << n))] {
                src.push_str(&format!("B=${value:04X} ?=B{op}{count} $=',' "));
                expected.push_str(&format!("{},", result as i16));
            }
        }
    }
    assert_runtime_input_output(
        &temp,
        "word-shifts",
        src.as_bytes(),
        b"",
        expected.as_bytes(),
    );
    for (src, want, input) in [
        ("?=-1/16 ?=$FFFF>>4", "04095", b"".as_slice()),
        ("?=1+2<<4+5>>1 ?=(3<<4)+5", "2653", b""),
        ("~=3,4<<8,5>>1 ?=~ ?=~ ?=~", "210243", b""),
        ("?=$<<1 ?=$", "13066", b"AB"),
        ("A=8 ?=A<9 ?=A<=8 ?=A>9 ?=A>=8 ?=A!=8 ?=A==8", "110101", b""),
    ] {
        assert_runtime_input_output(
            &temp,
            "word-shift-expression",
            src.as_bytes(),
            input,
            want.as_bytes(),
        );
    }
    let prefix = (0..16)
        .map(|i| format!("~={} ", 0x1181 + 0x103 * i))
        .collect::<String>();
    let drain = "?=~ $=',' ".repeat(16);
    let src = format!("{prefix}~=~>>8 {drain}");
    let expected = (0..16)
        .rev()
        .map(|i| {
            let v = 0x1181 + 0x103 * i;
            format!("{},", if i == 15 { v / 256 } else { v })
        })
        .collect::<String>();
    assert_runtime_input_output(
        &temp,
        "word-shift-full",
        src.as_bytes(),
        b"",
        expected.as_bytes(),
    );
    for (src, status) in [(format!("{prefix} A=B>>1"), 2), ("~=~>>1".into(), 1)] {
        let out = run_program_with_input(&temp, "word-shift-stack", src.as_bytes(), b"");
        assert_eq!(
            (out.status.code(), out.stdout.as_slice()),
            (Some(status), b"".as_slice()),
            "{src}"
        );
    }
    for (stmt, status) in [
        ("A=1>>0", 131),
        ("A=1>>-0", 131),
        ("A=1>>-1", 131),
        ("A=1<<16", 131),
        ("A=1>>256", 131),
        ("A=1>>$FFFF", 131),
        ("A=1>>$10000", 131),
        ("A=1>>.XX", 130),
        ("A=1>>.BB", 130),
        ("A=1<<.FF .FF:=4", 130),
        ("A=1>>AH", 130),
        ("A=1>>B", 130),
        ("A=1>>~", 130),
        ("A=1>>:(0)", 130),
        ("A=1>>(1+2)", 130),
        ("A=1>>", 130),
        ("A=1>>4Z", 130),
        ("%=AL>>1 [ ]", 130),
        (".NN:=1<<2", 130),
        (".DATA:=[1<<2]", 130),
        ("@L=1,2>>1", 130),
    ] {
        let src = format!("?=42 .BB:=[1] {stmt}");
        assert_rust_compile_error_without_output(&src);
        let out = run_program_with_input(&temp, "word-shift-invalid", src.as_bytes(), b"");
        assert_eq!(
            (out.status.code(), out.stdout.as_slice()),
            (Some(status), b"".as_slice()),
            "{src}"
        );
    }
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn constant_shifts_match_independent_results_on_both_product_clis() {
    let temp = TestDir::new();
    // Each implementation must match the literal oracle, not just the other CLI.
    for (name, source, input, expected) in [
        (
            "word",
            ".SH:=4 K=$FFFF N=(K>>.SH)-7 ?=N $=',' ?=-1/16 $=',' ?=1<<$F $=',' ?=(K>>15)>=1",
            "",
            "4088,0,-32768,1",
        ),
        (
            "byte",
            "A=$5A11 B=129 AL=BL>>1+2 &=p,8 [ CL=AL<<1 DH=~>>7 ] p=() ?=A $=',' ?=CL $=',' ?=DH",
            "",
            "23106,132,1",
        ),
        (
            "input-stack",
            "~=37,67 ~=~<<1 ?=$>>1 $=',' ?=$ $=',' ?=~ $=',' ?=~",
            "BC",
            "33,67,134,37",
        ),
        (
            "condition",
            "A=4 %=(AL>>1) [ $='I' ] *=AL>>1 [ $='W' AL=0 ] %=AL<=1 [ $='B' ]",
            "",
            "IWB",
        ),
    ] {
        let target = run_program_with_input(&temp, name, source.as_bytes(), input.as_bytes());
        let reference = Command::new(env!("CARGO_BIN_EXE_vtlxx"))
            .arg(temp.0.join(format!("{name}.vtl")))
            .stdin(fs::File::open(temp.0.join(format!("{name}.bin"))).unwrap())
            .output()
            .unwrap();
        for output in [reference, target] {
            assert!(output.status.success(), "{name}: {output:?}");
            assert_eq!(output.stdout, expected.as_bytes(), "{name}");
        }
    }
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn signed_if_direct_and_ordinary_fallbacks() {
    let temp = TestDir::new();
    let check = |src: &str, input: &[u8], want: &[u8]| {
        let mut rust = vtlxx::Machine::new();
        rust.set_input(std::io::Cursor::new(input.to_vec()));
        assert_eq!(
            rust.execute_source(src)
                .unwrap_or_else(|e| panic!("{src}: {e:?}"))
                .output(),
            want,
            "{src}"
        );
        assert_runtime_input_output(&temp, "signed-if", src.as_bytes(), input, want);
    };
    let bounds = [
        -32768i16, -32767, -257, -256, -255, -1, 0, 1, 127, 128, 255, 256, 257, 511, 766, 767,
        32766, 32767,
    ];
    for a in bounds {
        for chunk in bounds.chunks(7) {
            let mut src = format!(".MIN:=$8000 A={a} ");
            let mut expected = Vec::new();
            for &b in chunk {
                src += &format!("B={b} ");
                for (rhs, n) in [
                    ("B".to_owned(), b),
                    (b.to_string(), b),
                    ("A".into(), a),
                    (".MIN".into(), i16::MIN),
                    ("$FFFF".into(), -1),
                ] {
                    for (op, r) in [
                        ("<", a < n),
                        (">=", a >= n),
                        (">", a > n),
                        ("<=", a <= n),
                        ("==", a == n),
                        ("!=", a != n),
                    ] {
                        src += &format!("%=A{op}{rhs} [ ?=\"t\" ] [ ?=\"f\" ] ");
                        expected.push(if r { b't' } else { b'f' });
                    }
                }
            }
            check(&src, b"", &expected);
        }
    }
    for depth in [0, 15, 16] {
        let prefix = (0..depth)
            .map(|v| format!("~={} ", 100 + v))
            .collect::<String>();
        let drain = "?=~ ?=\",\" ".repeat(depth);
        let long = "CL=CL+1 ".repeat(40);
        let src = format!(
            "A=$8000 Z=32767 {prefix} &=p [ %=A>=Z [ {long} ] [ %=Z>A [ %=A<=-32768 [ D=17 ] ] ] ] &=q [ %=A==Z [ {long} ] [ %=Z!=A [ %=A==$8000 [ %=Z!=0 [ E=19 ] ] ] ] ] p=() q=() {drain} ?=E ?=A ?=\",\" ?=Z ?=\",\" ?=D"
        );
        let mut want = (0..depth)
            .rev()
            .map(|i| format!("{},", 100 + i))
            .collect::<String>();
        want += "19-32768,32767,17";
        check(&src, b"", want.as_bytes());
    }
    // With A=7, B=1, a dropped +1 incorrectly selects the false arm.
    let mut src = String::from(".KK:=1 .TB:=[0,8] A=7 B=1 C=0 @=2,9 :=$F000,8 ");
    let mut want = Vec::new();
    for (expr, yes) in [
        ("A<B+1", true),
        ("A<B<C", false),
        ("A<BL", false),
        ("A<.KK+1", true),
        ("A<.TB(1)", true),
        ("A<@(2)", true),
        ("A<:($F000)", true),
        ("A<(B+8)", true),
        ("A<'X'", true),
        ("A<$", true),
        ("A<$8000", false),
        ("A<<1", true),
        ("A>>1", true),
        ("A<=B", false),
        ("A>B", true),
        ("A>B-1", false),
        ("A<=B+1", true),
        ("A>BL", true),
        ("A>($0008)", false),
        ("A<=.KK+1", true),
        ("A<=.TB(1)", true),
        ("A>$", false),
        ("A<=@(2)", true),
        ("A==B+1", true),
        ("A!=B-1", false),
        ("A==.TB(1)", false),
        ("A!=@(2)", true),
        ("A==(B)", false),
        ("A!=BL", true),
        ("A==B", false),
        ("A!=B", true),
        ("A", true),
        ("(A<B)", false),
    ] {
        src += &format!("%={expr} [ ?=\"t\" ] [ ?=\"f\" ] ");
        want.push(if yes { b't' } else { b'f' });
    }
    src += "?=$ ~=1 %=~ [ ?=\"z\" ] C=A<B ?=C A=0 *=A<B [ A=A+1 ] ?=A";
    want.extend_from_slice(b"67z01");
    check(&src, b"ABC", &want);
    check("A=65 %=A==$ [ $='t' ] %=A!=$ [ $='u' ] $=$", b"ABC", b"tuC");
    check(
        "A=0 *=A!=2 [ A=A+1 ] Z=A==2 ?=A ?=Z %=AL==2 [ $='b' ]",
        b"",
        b"21b",
    );
    let full = "~=1 ".repeat(16);
    for (src, status) in [
        (format!("{full} %=A==B+1 [ ]"), 2),
        (format!("{full} %=A!=B [ ] ~=0"), 2),
        ("%=A==A [ ] ?=~".into(), 1),
        (format!("{full} %=A<B+1 [ ]"), 2),
        (format!("{full} %=A<B [ ] ~=0"), 2),
        (format!("{full} %=A>B+1 [ ]"), 2),
        (format!("{full} %=A<=B [ ] ~=0"), 2),
        ("%=~ [ ]".into(), 1),
    ] {
        let out = run_program_with_input(&temp, "signed-real-stack", src.as_bytes(), b"");
        assert_eq!(out.status.code(), Some(status), "{out:?}");
    }
    for invalid in [
        "A==B,",
        "A!=.MISSING",
        "A==B)",
        "A!=",
        "A<B,",
        "A<=B,",
        "A>B)",
        "A<B)",
        "A<.MISSING",
        "A<.K+1",
        "A<.KK(0)",
        "A<",
        "AH<B",
    ] {
        let s = format!(".KK:=1 ?=42 %={invalid} [ ]");
        assert_rust_compile_error_without_output(&s);
        let out = run_program_with_input(&temp, "signed-invalid", s.as_bytes(), b"");
        assert!(
            !out.status.success() && out.stdout.is_empty(),
            "{invalid}: {out:?}"
        );
    }
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn pure_word_storage_transfers_and_stack_fallbacks() {
    let temp = TestDir::new();
    let check = |src: &str, input: &[u8], want: &str| {
        let mut machine = vtlxx::Machine::new();
        machine.set_input(std::io::Cursor::new(input.to_vec()));
        assert_eq!(
            machine
                .execute_source(src)
                .unwrap_or_else(|e| panic!("{src}: {e:?}"))
                .output(),
            want.as_bytes(),
            "{src}"
        );
        assert_runtime_input_output(
            &temp,
            "word-storage",
            src.as_bytes(),
            input,
            want.as_bytes(),
        );
    };
    let words = [0u16, 255, 256, 32768, 0xa17e, 65535];
    let indices = [0u8, 1, 127, 128, 254, 255];
    for high in [false, true] {
        let mut src = String::new();
        let mut want = String::new();
        for n in 0u8..26 {
            let i = indices[usize::from(n) % 6];
            let w = words[usize::from(n) % 6] as i16;
            let ix = if high {
                u16::from_be_bytes([i, 0xc7])
            } else {
                u16::from_be_bytes([0xc7, i])
            } as i16;
            let s = char::from(b'A' + n);
            let d = char::from(b'A' + (n + 9) % 26);
            let sel = if high { 'H' } else { 'L' };
            let left = i.wrapping_sub(1);
            let right = i.wrapping_add(1);
            src += &format!(
                "@={left},10 @={right},20 {s}={ix} {d}={w} @={s}{sel},{d} {d}=333 {d}=@({s}{sel}) ?={d} ?=\",\" ?={s} ?=\",\" ?=@({left}) ?=\",\" ?=@({right}) ?=\",\" "
            );
            want += &format!("{w},{ix},10,20,");
        }
        check(&src, &[], &want);
    }
    for depth in [0, 15, 16] {
        let prefix = (0..depth)
            .map(|i| format!("~={} ", 100 + i))
            .collect::<String>();
        let drain = "?=~ ?=\",\" ".repeat(depth);
        let mut want = (0..depth)
            .rev()
            .map(|i| format!("{},", 100 + i))
            .collect::<String>();
        want += "382,382,513,513";
        // Distinguish a high-plane read that reloads the now changed AL.
        let src = format!(
            "@=2,382 @=126,610 {prefix} &=p [ A=$C702 A=@(AL) @=AL,A Z=$0262 @=ZH,Z Z=@(ZH) ] p=() {drain}?=A ?=\",\" ?=@(126) ?=\",\" A=$0201 @=AH,A A=@(AH) ?=A ?=\",\" ?=@(2)"
        );
        check(&src, &[], &want);
    }
    for (suffix, want, input) in [
        ("D=@(WL)+1 ?=D", "18", &b""[..]),
        ("D=@(WL,BL) ?=D ?=\",\" ?=~", "41,2", &b""[..]),
        ("D=@(WL),X ?=D ?=\",\" ?=~", "3,17", &b""[..]),
        ("D=(@(WL)) ?=D D=@(W) ?=D D=@(.KK) ?=D", "171717", &b""[..]),
        ("D=@H(WL) ?=D D=@L(WL) ?=D", "017", &b""[..]),
        (
            "D=@(WL+1) ?=D D=@(@(WL)) ?=D D=@($) ?=D",
            "413141",
            &b"\x03"[..],
        ),
        ("D=@(:($F000)) ?=D D=@(WL<<1) ?=D", "4145", &b""[..]),
        ("@=WL,X+1 ?=@(2)", "4", &b""[..]),
        ("@=WL,X,Y ?=@(3) ?=\",\" ?=~", "89,2", &b""[..]),
        ("~=7 @=WL ?=@(7)", "2", &b""[..]),
        (
            "@=WL,XL ?=@(2) @=W,X ?=@(2) @=.KK,Y ?=@(2)",
            "3389",
            &b""[..],
        ),
        ("@=WL,$ ?=@(2) ?=$", "6566", &b"AB"[..]),
        ("~=3,9 @=~ ?=@(3)", "9", &b""[..]),
    ] {
        let src =
            format!(".KK:=2 W=2 B=3 X=3 Y=89 @=2,17 @=3,41 @=4,45 @=17,31 :=$F000,3 {suffix}");
        check(&src, input, want);
    }
    // Check all non-destination Cells together; the indexed source Cell and
    // destination deliberately coincide on the final high-selector read.
    let mut src = String::new();
    for n in 0..26u8 {
        src += &format!("{}={} ", char::from(b'A' + n), i16::from(n) + 400);
    }
    src += "Z=$02C7 @=2,$A17E Z=@(ZH) @=ZH,Z ";
    let mut want = String::new();
    for n in 0..26u8 {
        src += &format!("?={} ?=\",\" ", char::from(b'A' + n));
        want += &format!(
            "{},",
            if n == 25 {
                0xa17eu16 as i16
            } else {
                i16::from(n) + 400
            }
        );
    }
    src += "?=@(161)";
    want += &format!("{}", 0xa17eu16 as i16);
    check(&src, &[], &want);

    let full = "~=9 ".repeat(16);
    for (src, status) in [
        (format!("{full} D=@(WL)+1"), 2),
        (format!("{full} @=WL,X+1"), 2),
        ("@=~".into(), 1),
    ] {
        let out = run_program_with_input(&temp, "actual-stack", src.as_bytes(), &[]);
        assert_eq!(out.status.code(), Some(status), "{out:?}");
    }
    let ring =
        b"@=0,1 @=256,2 @=512,3 @=255,4 @=-1,5 W=512 D=@(W) ?=D ?=@(0) ?=@(256) ?=@(255) ?=@(-1)";
    assert_runtime_input_output(&temp, "ring", ring, b"", b"33355");
    assert_eq!(
        vtlxx::Machine::new()
            .execute_source(std::str::from_utf8(ring).unwrap())
            .unwrap()
            .output(),
        b"31245"
    );
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn direct_cell_arithmetic_preserves_aliases_carry_and_real_stack_effects() {
    let temp = TestDir::new();
    let check = |src: &str, input: &[u8], want: &str| {
        let mut rust = vtlxx::Machine::new();
        rust.set_input(std::io::Cursor::new(input.to_vec()));
        assert_eq!(rust.execute_source(src).unwrap().output(), want.as_bytes());
        assert_runtime_input_output(
            &temp,
            "word-arithmetic",
            src.as_bytes(),
            input,
            want.as_bytes(),
        );
    };
    let reg = |n: usize| char::from(b'A' + n as u8);
    let words = [
        0u16, 1, 255, 256, 0xffff, 0x8107, 0x8000, 0x7fff, 0xa15e, 0x176f,
    ];
    for op in ['+', '-'] {
        for depth in [0usize, 15, 16] {
            let mut src = String::new();
            let mut cells = [0u16; 26];
            for (n, v) in cells.iter_mut().enumerate() {
                *v = words[n % words.len()];
                src += &format!("{}=${:04X} ", reg(n), *v);
            }
            for n in 0..depth {
                src += &format!("~={} ", n + 101);
            }
            // Rotate all three IDs. Alternate alias patterns and use distinct
            // high/low bytes. Test both arithmetic wrap and carry/borrow.
            src += "&=p [ ";
            for n in 0..26 {
                let l = (n + 1) % 26;
                let r = (n + 25) % 26;
                let (d, l, r) = match n % 5 {
                    0 => (n, n, r),
                    1 => (n, l, n),
                    2 => (n, l, l),
                    3 => (n, n, n),
                    _ => (n, l, r),
                };
                src += &format!("{}={}{}{} ", reg(d), reg(l), op, reg(r));
                cells[d] = if op == '+' {
                    cells[l].wrapping_add(cells[r])
                } else {
                    cells[l].wrapping_sub(cells[r])
                };
            }
            src += "] p=() ";
            let mut want = String::new();
            for n in (0..depth).rev() {
                src += "?=~ ?=\",\" ";
                want += &format!("{},", n + 101);
            }
            for (n, v) in cells.iter().enumerate() {
                src += &format!("?={} ?=\",\" ", reg(n));
                want += &format!("{},", *v as i16);
            }
            check(&src, &[], &want);
        }
    }
    check(
        "A=255 B=1 Z=A+B ?=Z A=$FFFF Z=A+B ?=Z A=256 Z=A-B ?=Z A=0 Z=A-B ?=Z",
        &[],
        "2560255-1",
    );
    check(
        "L=8 R=3 S=2 D=L-R+1 ?=D D=L-R<<1 ?=D D=L-R,S ?=D ?=~ D=L-(R) ?=D D=L+RL ?=D D=(L+R) ?=D D=L+$ ?=D ?=$",
        b"AB",
        "61025511117366",
    );
    let full = "~=7 ".repeat(16);
    for tail in [
        "D=L+1+R", "D=L-(R)", "D=L+RL", "D=L+R+1", "D=L+R,S", "D=(L+R)", "~=9",
    ] {
        let src = format!("{full}{tail}");
        let o = run_program_with_input(&temp, "real-overflow", src.as_bytes(), &[]);
        assert_eq!(o.status.code(), Some(2), "{tail}: {o:?}");
    }
    let o = run_program_with_input(&temp, "real-underflow", b"D=~", &[]);
    assert_eq!(o.status.code(), Some(1));
}

#[test]
#[ignore = "requires ca65 and ld65; run with --ignored"]
fn cell_immediate_preserves_signed_wrap_aliases_and_every_prefix() {
    let temp = TestDir::new();
    let reg = |n: usize| char::from(b'A' + n as u8);
    let constants = [0i16, 1, 255, 256, 32767, -1, -32768];
    let words = [0u16, 1, 255, 256, 65535, 32767, 32768, 0x8123, 0x12fe];
    for op in ['+', '-'] {
        for depth in [0, 15, 16] {
            for (i, imm) in constants.into_iter().enumerate() {
                let mut src = String::new();
                let mut cells = [0u16; 26];
                for (n, v) in cells.iter_mut().enumerate() {
                    *v = words[n % words.len()];
                    src += &format!("{}=${:04X} ", reg(n), *v);
                }
                for n in 0..depth {
                    src += &format!("~={} ", n + 101);
                }
                src += "&=p [ ";
                for d in 0..26 {
                    let l = if (d + i) % 2 == 0 { d } else { (d + 25) % 26 };
                    src += &format!("{}={}{}{} ", reg(d), reg(l), op, imm);
                    cells[d] = if op == '+' {
                        cells[l].wrapping_add(imm as u16)
                    } else {
                        cells[l].wrapping_sub(imm as u16)
                    };
                }
                src += "] p=() ";
                let mut want = String::new();
                for n in (0..depth).rev() {
                    src += "?=~ ?=\",\" ";
                    want += &format!("{},", n + 101);
                }
                for (d, v) in cells.into_iter().enumerate() {
                    src += &format!("?={} ?=\",\" ", reg(d));
                    want += &format!("{},", v as i16);
                }
                let rust = vtlxx::Machine::new();
                assert_eq!(rust.execute_source(&src).unwrap().output(), want.as_bytes());
                assert_runtime_input_output(
                    &temp,
                    "word-immediate",
                    src.as_bytes(),
                    &[],
                    want.as_bytes(),
                );
            }
        }
    }
    let src = ".NN:=3 L=8 R=3 S=42 D=L+1+R ?=D ?=\",\" ~=91 D=L-1,S ?=D ?=\",\" ?=~ ?=\",\" ?=~ ?=\",\" D=L+$03 ?=D ?=\",\" D=L+.NN ?=D ?=\",\" D=L+'c' ?=D ?=\",\" D=L+1+$ ?=D ?=\",\" ?=$";
    assert_runtime_input_output(
        &temp,
        "word-immediate-fallback",
        src.as_bytes(),
        b"AB",
        b"12,42,7,91,11,11,107,74,66",
    );
    let full = "~=7 ".repeat(16);
    for tail in [
        "D=L+1+R", "D=L-1,S", "D=L+$01", "D=L+'c'", "D=L+.NN", "D=L+(1)", "~=9",
    ] {
        let src = format!(".NN:=1 {full}{tail}");
        let out = run_program_with_input(&temp, "word-immediate-overflow", src.as_bytes(), &[]);
        assert_eq!(out.status.code(), Some(2), "{tail}: {out:?}");
    }
    for tail in ["D=L+1", "D=L--32768"] {
        let src = format!("{full}{tail}");
        let out = run_program_with_input(&temp, "word-immediate-eof", src.as_bytes(), &[]);
        assert_eq!(out.status.code(), Some(0), "{tail}: {out:?}");
    }
    let out = run_program_with_input(&temp, "word-immediate-underflow", b"D=L+1 D=~", &[]);
    // The optimized statement must leave the value stack empty; the real
    // subsequent pop still underflows.
    assert_eq!(out.status.code(), Some(1));
}
