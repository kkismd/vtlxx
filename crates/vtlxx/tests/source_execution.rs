use vtlxx::{CompileError, Machine, RuntimeError, SourceError};

#[test]
fn logical_shifts_have_width_specific_results_and_do_not_touch_the_prefix() {
    let prefix = (1..=41).map(|n| format!("~={n} ")).collect::<String>();
    let expected = (1..=41).collect::<Vec<i16>>();
    for (count, left, right) in [
        (1, 0x234E_u16, 0x48D3),
        (4, 0x1A70, 0x091A),
        (7, 0xD380, 0x0123),
        (8, 0xA700, 0x0091),
        (15, 0x8000, 1),
    ] {
        let source = format!("{prefix} ~=99,$91A7 A=~>>{count} B=$91A7<<{count} C=~");
        let m = Machine::new().execute_source(&source).unwrap();
        assert_eq!(
            (m.register(0), m.register(1), m.register(2)),
            (Some(right), Some(left as i16), Some(99))
        );
        assert_eq!(m.stack(), expected);
    }
    for (count, left, right) in [(1, 0x4A, 0x52), (4, 0x50, 0x0A), (7, 0x80, 1)] {
        let source = format!(
            "{prefix} A=$3CA5 B=$5EA5 C=$A503 D=$A504 Z=$CAFE \
             &=p,8 [ AL=AL<<{count} DH=DH>>{count} ] p=() BL=BL>>{count} CH=CH<<{count}"
        );
        let m = Machine::new().execute_source(&source).unwrap();
        for (index, bits) in [
            (0, 0x3C00 | left),
            (1, 0x5E00 | right),
            (2, left * 256 + 3),
            (3, right * 256 + 4),
            (25, 0xCAFE_u16),
        ] {
            assert_eq!(m.register(index), Some(bits as i16), "{source} reg {index}");
        }
        assert_eq!(m.stack(), expected);
    }
    assert_eq!(
        Machine::new().execute_source("A=~>>1").map(|_| ()),
        Err(SourceError::Runtime(RuntimeError::StackUnderflow))
    );
}

#[test]
fn logical_shift_composes_left_to_right_and_binds_counts_in_each_owner() {
    let mut m = Machine::new();
    m.set_input(std::io::Cursor::new([0x51, 0xA3, 0xE2]));
    let m = m
        .execute_source(concat!(
            ".FOUR:=4 .ONE:=1 &=p,8 [ ~=BL>>.FOUR+2 CL=~<<.ONE ] ",
            "&=q [ D=($FFFF>>.FOUR)+2 EL=BL>>.ONE+2 ] ",
            "B=$A5 A=($<<8)|$ F=$ G=-1/16 H=-1%16 I=$FFFF>>$4 ",
            "J=1<<2+3 K=1+(2<<3) L=$91A7>>8>=145 M=2<1<<1 N=1>2 O=2<=2 ",
            "PL=$80<<1 QL=$FF>>1 RL=$80>>7 SL=$FF<<7 T=$8000>>15 U=$8000<<1 "
        ))
        .unwrap()
        .execute_source(".FOUR:=1 .ONE:=7 p=() q=()")
        .unwrap();
    for (index, value) in [
        (0, 0x51A3),
        (1, 165),
        (2, 24),
        (3, 4097),
        (4, 84),
        (5, 226),
        (6, 0),
        (7, -1),
        (8, 4095),
        (9, 7),
        (10, 17),
        (11, 1),
        (12, 0),
        (13, 0),
        (14, 1),
        (15, 0),
        (16, 127),
        (17, 1),
        (18, 128),
        (19, 1),
        (20, 0),
    ] {
        assert_eq!(m.register(index), Some(value), "register {index}");
    }
    assert!(m.stack().is_empty());
}

#[test]
fn invalid_counts_and_restricted_contexts_do_not_start_runtime() {
    struct NoOutput;
    impl std::io::Write for NoOutput {
        fn write(&mut self, _: &[u8]) -> std::io::Result<usize> {
            panic!("runtime started")
        }
        fn flush(&mut self) -> std::io::Result<()> {
            Ok(())
        }
    }
    let rejects = |bad: &str| {
        let mut m = Machine::new();
        m.set_output(NoOutput);
        let source = format!(r#"?="before" .TABLE:=[1] .ZERO:=0 {bad}"#);
        assert!(
            matches!(m.execute_source(&source), Err(SourceError::Compile(_))),
            "{source}"
        );
    };
    for count in [
        "",
        "0",
        "-0",
        "-1",
        "16",
        "256",
        "$0101",
        "$FFFF",
        "$00001",
        "$a",
        ".ZERO",
        ".NO",
        ".TABLE",
        ".TABLE(0)",
        "B",
        "BL",
        ":(1)",
        "~",
        "(1+2)",
        "$",
        "'1'",
        "1(2)",
        "+1",
        ">1",
        "１",
        "255",
    ] {
        for bad in [
            format!("A=1<<{count}"),
            format!("AL=1>>{count}"),
            format!("&=p,8 [ ~=1<<{count} ]"),
        ] {
            rejects(&bad);
        }
    }
    for bad in [
        "AL=1<<8",
        "&=p,8 [ ~=1>>8 ]",
        "A=1>>.NN .NN:=2",
        "A=1< <2",
        "AL=1> >2",
        "A=>>1",
        "AL=<<1",
        "AL=1 BL=~>>1",
        "&=p,8 [ ~=~<<1 ]",
        ".NN:=4<<1",
        ".TB:=[1<<1]",
        "^=1<<1",
        "%=AL<<1 [ ]",
        "@L=1,2<<1",
        "AL=@H(1<<1)",
        "AL=.TABLE(0>>1)",
        "&=p,8 [ ~=:(1<<1) ]",
    ] {
        rejects(bad);
    }
}

#[test]
fn bitwise_operators_follow_existing_expression_rules() {
    let mut machine = Machine::new();
    machine = machine
        .execute_source(concat!(
            "A=1|2&4 B=1|(2&4) C=2+3&1 D=(128&128)!=0 ",
            "~=5 E=~^3 @=1|2,42 F=@(7&3) %=1&1 [ G=9 ] ",
            "H=$CAFE&$00FF I=$8000|$1 J=$ACE1^$FFFF ",
            "&=p [ K=7 ] p=() #=1 K=99 ^=1 L=1!=2"
        ))
        .unwrap();
    for (index, expected) in [0, 1, 1, 1, 6, 42, 9, 254, -32767, 21278, 7, 1]
        .into_iter()
        .enumerate()
    {
        assert_eq!(machine.register(index), Some(expected), "register {index}");
    }
}

#[test]
fn bitwise_operands_are_evaluated_once_in_order_without_short_circuit() {
    let mut machine = Machine::new();
    machine.set_input(std::io::Cursor::new(vec![1, 2, 3, 4, 5, 6, 7, 8]));
    machine = machine
        .execute_source("A=($*256)|$ B=0&$ C=-1|$ D=$^$ E=$ F=$")
        .unwrap();
    for (index, expected) in [258, 0, -1, 3, 7, 8].into_iter().enumerate() {
        assert_eq!(machine.register(index), Some(expected), "register {index}");
    }
}

#[test]
fn bitwise_operators_reject_unsupported_positions_and_forms() {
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
        assert!(
            matches!(
                Machine::new().execute_source(source).map(|_| ()),
                Err(SourceError::Compile(_))
            ),
            "{source}"
        );
    }
}

#[test]
fn invalid_bitwise_expression_after_definition_is_rejected() {
    assert!(matches!(
        Machine::new().execute_source("A=7 &=p [ B=8 ] &=q [ C=1||2 ]"),
        Err(SourceError::Compile(_))
    ));
}

#[test]
fn failed_rhs_in_top_level_and_procedure_is_rejected() {
    for source in [
        "A=99 ?=$ B=$+ &=later [ ?=9 ]",
        "&=bad [ ?=$ A=$+ ] &=later [ ?=9 ]",
    ] {
        assert_eq!(
            Machine::new().execute_source(source).map(|_| ()),
            Err(SourceError::Compile(CompileError::Syntax))
        );
    }
}

#[test]
fn hex_literals_work_in_all_constant_positions() {
    let mut machine = Machine::new();
    machine = machine
        .execute_source(concat!(
            ".AA:=$E000+1 .BB:=$2+$3*$4 ",
            ".DATA:=[\"A\",$00 $A $00FF 255] ",
            "A=$0 B=$A C=$00FF D=$7FFF E=$8000 F=$ACE1 G=$CAFE H=$FFFF ",
            "I=.AA J=.BB K=.DATA(0) L=.DATA(1) M=.DATA(2) N=.DATA(3) ",
            "O=$FFFF==-1 P=$2+$3*$4 #=$10 P=99 ^=$10 Q=1; comment"
        ))
        .unwrap();
    for (index, value) in [
        0, 10, 255, 32767, -32768, -21279, -13570, -1, -8191, 20, 65, 0, 10, 255, 1, 20, 1,
    ]
    .into_iter()
    .enumerate()
    {
        assert_eq!(machine.register(index), Some(value), "register {index}");
    }
    machine = machine.execute_source("#=$7FFF ^=$7FFF R=$41").unwrap();
    assert_eq!(machine.register(17), Some(65));
}

#[test]
fn malformed_hex_and_out_of_range_literals_fail_compilation() {
    for literal in [
        "$00000", "$10000", "$12345", "$a", "$ff", "$1f", "$1G", "$$", "-$1", "+$1", "$1$2",
    ] {
        for source in [
            format!("A={literal}"),
            format!(".AA:={literal}"),
            format!(".AA:=[{literal}]"),
            format!("^={literal}"),
            format!("#={literal}"),
        ] {
            assert!(
                matches!(
                    Machine::new().execute_source(&source).map(|_| ()),
                    Err(SourceError::Compile(_))
                ),
                "{source}"
            );
        }
    }
    for source in [
        ".AA:=$",
        ".AA:=[$]",
        "^=$",
        "#=$",
        ".AA:=[$0100]",
        ".AA:=[$FFFF]",
        "^=$8000",
        "#=$FFFF",
        ".AA:=[$1\"x\"]",
        ".AA:=$1Afoo",
    ] {
        assert!(
            matches!(
                Machine::new().execute_source(source).map(|_| ()),
                Err(SourceError::Compile(_))
            ),
            "{source}"
        );
    }
}

#[test]
fn malformed_hex_after_definition_is_rejected() {
    for bad in [".AA:=$10000", ".AA:=[$0100]", "&=q [ A=$10000 ]"] {
        let source = format!("A=$41 &=p [ B=$42 ] {bad}");
        assert!(
            matches!(
                Machine::new().execute_source(&source),
                Err(SourceError::Compile(_))
            ),
            "{source}"
        );
    }
}

#[path = "common/removed_templates.rs"]
mod removed_templates;

#[test]
fn named_integers_resolve_in_rhs_procedures_and_numeric_labels() {
    let mut machine = Machine::new();
    machine = machine.execute_source(".BOARD_BASE:=16\n.NEG_ONE:=-1\n.ABCDEFGHIJKLMNOP:=7\n.ALIAS:=16\n.LOOP:=3\n&=p [ B=.BOARD_BASE+2 C=.NEG_ONE D=.ABCDEFGHIJKLMNOP ] #=.LOOP A=99 ^=.LOOP A=.ALIAS p=()").unwrap();
    assert_eq!(
        (
            machine.register(0),
            machine.register(1),
            machine.register(2),
            machine.register(3)
        ),
        (Some(16), Some(18), Some(-1), Some(7))
    );
    let mut machine = Machine::new();
    machine = machine
        .execute_source(".LOOP:=1\n^=.LOOP A=A+1 %=A<3 [ #=.LOOP ]")
        .unwrap();
    assert_eq!(machine.register(0), Some(3));
}

#[test]
fn named_integer_errors_reject_invalid_definitions_and_references() {
    for source in [
        "==OLD,1",
        "A=MAX",
        "^=LOOP",
        "#=LOOP",
        "A=.UNDEFINED\n.UNDEFINED:=1",
        ".DUP:=1\n.DUP:=2",
        ".A:=1",
        ".lower:=1",
        ".Bad:=1",
        ".BAD-CHAR:=1",
        ".ABCDEFGHIJKLMNOPQ:=1",
        ".BAD:=32768",
        ".BAD:=-32769",
        ".BAD:=+1",
        ".BAD:=1,2",
        ". NAME:=1",
        ".BAD : =1",
        ".BAD:=\n1",
        ".BAD:=16A=1",
        ".BAD:=16.NEXT:=2",
        ".BAD\n:=1",
        "&=t{} [ .BAD:=1 ]",
        "&=p [\n.INNER:=2\n]",
        "%=1 [\n.INNER:=2\n]",
        "*=0 [\n.INNER:=2\n]",
        ".NEG:=-1\n^=.NEG",
        ".NEG:=-1\n#=.NEG",
        ".UNKNOWN:=1\nA=.MISSING",
        ".MAX:=2\nA=.MAXIMUM",
        ".MAX:=2\nA=.MAXfoo",
        "A=.A",
        "A=..MAX",
        "A=.max",
    ] {
        assert!(
            matches!(
                Machine::new().execute_source(source).map(|_| ()),
                Err(SourceError::Compile(_))
            ),
            "{source}"
        );
    }
}

#[test]
fn integer_declaration_expressions_evaluate_left_to_right_with_cell_wrap() {
    let mut machine = Machine::new();
    machine = machine
        .execute_source(concat!(
            ".BASE := 2\r\n.ABCDEFGHIJKLMNOP:=.BASE+1; comment\r\n",
            ".ALIAS:=.ABCDEFGHIJKLMNOP .SAME:=3 .RESULT:=.ALIAS+.SAME*4 ",
            ".MIN:=32767+1 .MAX:=-32768-1 .MUL:=30000*3 .NEG:=-32768*-1 ",
            ".SUB:=1--2 .ADD:=1+-2 .LEFT\t:=\t2+3*4 A=.RESULT B=.MIN C=.MAX D=.MUL E=.NEG F=.SUB G=.ADD I=.LEFT"
        ))
        .unwrap();
    for (index, value) in [24, -32768, 32767, 24464, -32768, 3, -1]
        .into_iter()
        .enumerate()
    {
        assert_eq!(machine.register(index), Some(value));
    }
    assert_eq!(machine.register(8), Some(20));
    machine = machine
        .execute_source(".LOOP:=1+0 &=p [ H=.LOOP+8 ] #=.LOOP H=99 ^=.LOOP p=()")
        .unwrap();
    assert_eq!(machine.register(7), Some(9));
    machine = machine.execute_source(".LOOP:=4 p=()").unwrap();
    assert_eq!(machine.register(7), Some(9));
}

#[test]
fn integer_declaration_expression_errors_are_syntax_errors() {
    for rhs in [
        "32768-1",
        "1+32768-1",
        "-32769+1",
        ".MISSING",
        ".SELF",
        "1+.MISSING",
        "1+2+.MISSING",
        "1.TWO",
        ".TWO.TWO",
        "1+",
        "1++2",
        "+1",
        "-.TWO",
        "(1)",
        "1/2",
        "1%2",
        "1<2",
        "'A'",
        "A",
        "?",
        "!",
        "$",
        "~",
        "1,2",
        "1+ 2",
        "1 +2",
        "1+\n2",
        "é",
        "1+é",
        ".BYTES",
        ".BYTES(0)",
    ] {
        let source = format!(".TWO:=2 .BYTES:=[1] .SELF:={rhs}");
        assert_eq!(
            Machine::new().execute_source(&source).map(|_| ()),
            Err(SourceError::Compile(CompileError::Syntax)),
            "{source}"
        );
    }
    for source in [
        ".FIRST:=.LATER .LATER:=1",
        ".TWO:=1 .TWO:=2",
        ".BYTES:=[1] .BYTES:=2",
    ] {
        assert_eq!(
            Machine::new().execute_source(source).map(|_| ()),
            Err(SourceError::Compile(CompileError::Syntax)),
            "{source}"
        );
    }
}

#[test]
fn integer_declarations_preserve_state_on_success_and_reject_missing_names() {
    let machine = Machine::new()
        .execute_source("A=7 @=3,9 ?=A")
        .unwrap()
        .execute_source(".ONE:=1 .TWO:=.ONE+1 .LONG:=.TWO*3")
        .unwrap();
    assert_eq!(machine.register(0), Some(7));
    assert_eq!(machine.storage(3), 9);
    assert_eq!(machine.output(), b"7");
    assert_eq!(
        machine
            .execute_source("B=8 &=q [ C=1 ] .GOOD:=1 .BAD:=.GOOD+2+.MISSING")
            .map(|_| ()),
        Err(SourceError::Compile(CompileError::Syntax))
    );
}

#[test]
fn integer_declaration_long_expression_has_no_fixed_operation_limit() {
    let source = format!(".VALUE:=1{} A=.VALUE", "+1".repeat(10000));
    let mut machine = Machine::new();
    machine = machine.execute_source(&source).unwrap();
    assert_eq!(machine.register(0), Some(10001));
    assert!(machine.stack().is_empty());
}

#[test]
fn declarations_share_normal_source_form_separators() {
    let mut machine = Machine::new();
    machine = machine
        .execute_source("A=1 .MAX := 16 .MIN:=-1 B=.MAX C=.MIN .END:=4;comment\nD=.END")
        .unwrap();
    assert_eq!(
        (
            machine.register(0),
            machine.register(1),
            machine.register(2),
            machine.register(3)
        ),
        (Some(1), Some(16), Some(-1), Some(4))
    );
}

#[test]
fn constant_references_remain_distinct_values() {
    let mut machine = Machine::new();
    machine = machine
        .execute_source(".TWO:=2 .NEG:=-1 .TWO3:=23 A=.TWO+.TWO B=1+.TWO C=.NEG D=.TWO3")
        .unwrap();
    assert_eq!(
        (
            machine.register(0),
            machine.register(1),
            machine.register(2),
            machine.register(3)
        ),
        (Some(4), Some(3), Some(-1), Some(23))
    );
    assert!(machine.stack().is_empty());
    for rhs in [
        "1.TWO", ".TWO.TWO", "1.NEG", ".NEG.TWO", "(1).TWO", "A.TWO", "@(1.TWO)",
    ] {
        let source = format!(".TWO:=2 .NEG:=-1 A={rhs}");
        assert!(
            matches!(
                Machine::new().execute_source(&source).map(|_| ()),
                Err(SourceError::Compile(_))
            ),
            "{source}"
        );
    }
}

#[test]
fn named_integer_boundaries_and_failed_compilation() {
    let mut machine = Machine::new();
    machine = machine.execute_source("  .MAX_CELL \t:=\t32767 ; comment\r\n.MIN_CELL:=-32768\r\n.AB:=2\r\nA=.MAX_CELL B=.MIN_CELL C=.AB ?=\".MAX_CELL\"").unwrap();
    assert_eq!(machine.register(0), Some(32767));
    assert_eq!(machine.register(1), Some(-32768));
    assert_eq!(machine.register(2), Some(2));
    assert_eq!(machine.output(), b".MAX_CELL");
    assert!(matches!(
        Machine::new()
            .execute_source(".GOOD:=1\nC=.GOOD D=.UNKNOWN")
            .map(|_| ()),
        Err(SourceError::Compile(_))
    ));
    assert_eq!(machine.register(2), Some(2));
    assert!(matches!(
        Machine::new().execute_source("C=.GOOD").map(|_| ()),
        Err(SourceError::Compile(_))
    ));
}

#[test]
fn named_integer_namespace_is_one_execute_source_call() {
    let mut machine = Machine::new();
    machine = machine
        .execute_source(".VALUE:=9\n&=p [ A=.VALUE ]")
        .unwrap();
    machine = machine.execute_source("p=()").unwrap();
    assert_eq!(machine.register(0), Some(9));
    assert!(matches!(
        Machine::new().execute_source("B=.VALUE").map(|_| ()),
        Err(SourceError::Compile(_))
    ));
    machine = machine.execute_source(".VALUE:=4\nC=.VALUE").unwrap();
    assert_eq!(machine.register(2), Some(4));
    assert!(matches!(
        Machine::new().execute_source("A=.VALUE").map(|_| ()),
        Err(SourceError::Compile(_))
    ));
}

#[test]
fn dotted_constants_work_in_storage_control_and_procedures() {
    let mut machine = Machine::new();
    machine = machine.execute_source(".ADDR:=5\n.LIMIT:=3\n.GAINA:=2\n.AB:=7\n&=t [ A=A*.GAINA ] A=1 B=7 @=.ADDR,.AB C=@(.ADDR) %=B==.AB [ t=() ] *=A<.LIMIT [ A=A+1 ]").unwrap();
    assert_eq!(machine.register(0), Some(3));
    assert_eq!(machine.register(2), Some(7));
}

#[test]
fn removed_template_forms_are_syntax_errors_in_all_source_contexts() {
    for form in removed_templates::FORMS {
        for source in [
            format!("{form} B=9"),
            format!("&=q [ {form} B=9 ]"),
            format!("%=1 [ {form} B=9 ] [ B=8 ]"),
            format!("%=0 [ B=8 ] [ {form} B=9 ]"),
            format!("*=0 [ {form} B=9 ]"),
        ] {
            assert_eq!(
                Machine::new().execute_source(&source).map(|_| ()),
                Err(SourceError::Compile(CompileError::Syntax)),
                "{source}"
            );
            assert_eq!(
                Machine::new().execute_source("q=()").map(|_| ()),
                Err(SourceError::Compile(CompileError::UndefinedBinding)),
                "{source}"
            );
        }
    }
}

#[test]
fn removed_template_forms_after_definition_are_rejected() {
    for form in removed_templates::FORMS {
        let source = format!("A=7 ?=A &=p [ C=~ ] {form} B=9");
        assert_eq!(
            Machine::new().execute_source(&source).map(|_| ()),
            Err(SourceError::Compile(CompileError::Syntax)),
            "{source}"
        );
    }
}

#[test]
fn invalid_constant_in_unfinished_procedure_is_rejected() {
    assert!(matches!(
        Machine::new().execute_source("A=7 &=p [ B=.MISSING ]"),
        Err(SourceError::Compile(_))
    ));
}

#[test]
fn registers_arithmetic_grouping_and_comparisons() {
    let mut machine = Machine::new();
    machine = machine
        .execute_source(
            "A=2 B=3 C=A+B*4 D=A+(B*4) E=-7/3 F=-7%3\nG=A==2 H=A!=2 I=A<=2 J=A>=3 K=A<B",
        )
        .unwrap();
    for (index, value) in [2, 3, 20, 14, -2, -1, 1, 0, 1, 0, 1]
        .into_iter()
        .enumerate()
    {
        assert_eq!(machine.register(index), Some(value));
    }
    assert!(machine.stack().is_empty());
}

#[test]
fn storage_and_comma_operands_run_left_to_right() {
    let mut machine = Machine::new();
    machine = machine
        .execute_source("I=-1 @=I,41 A=@(I) B=@(I)+1")
        .unwrap();
    assert_eq!(machine.storage(u16::MAX), 41);
    assert_eq!(machine.register(0), Some(41));
    assert_eq!(machine.register(1), Some(42));
}

#[test]
fn labels_work_across_lines_within_one_source_owner() {
    let mut machine = Machine::new();
    machine = machine
        .execute_source("#=10\nA=99\n^=10 A=3\n^=20 A=A-1 %=A [ #=20 ]")
        .unwrap();
    assert_eq!(machine.register(0), Some(0));
    assert_eq!(
        Machine::new().execute_source("#=10").map(|_| ()),
        Err(SourceError::Compile(CompileError::Builder))
    );
    assert_eq!(machine.register(0), Some(0));
}

#[test]
fn explicit_return_exits_the_procedure_through_nested_blocks() {
    let mut machine = Machine::new();
    machine = machine
        .execute_source("&=p [ A=0 *=1 [ %=1 [ #=() ] A=99 ] B=99 ] p=() C=3")
        .unwrap();
    assert_eq!(machine.register(0), Some(0));
    assert_eq!(machine.register(1), Some(0));
    assert_eq!(machine.register(2), Some(3));

    let mut machine = Machine::new();
    machine = machine
        .execute_source("&=p [ %=0 [ #=() ] A=2 ] p=()")
        .unwrap();
    assert_eq!(machine.register(0), Some(2));
}

#[test]
fn explicit_return_preserves_stack_and_top_level_unit_boundaries() {
    let mut machine = Machine::new();
    machine = machine
        .execute_source("~=41 &=p [ #=() ~=99 ] p=() A=~")
        .unwrap();
    assert_eq!(machine.register(0), Some(41));
    assert!(machine.stack().is_empty());

    let mut machine = Machine::new();
    machine = machine
        .execute_source(
            "~=11 &=p [ A=7 @=3,9 ?=\"x\" ~=42 ~=43 #=() A=99 @=3,8 ?=\"bad\" ~=99 ] p=() B=~ C=~ D=~",
        )
        .unwrap();
    assert_eq!(machine.register(0), Some(7));
    assert_eq!(machine.register(1), Some(43));
    assert_eq!(machine.register(2), Some(42));
    assert_eq!(machine.register(3), Some(11));
    assert_eq!(machine.storage(3), 9);
    assert_eq!(machine.output(), b"x");
    assert!(machine.stack().is_empty());

    let mut machine = Machine::new();
    machine = machine.execute_source("A=1 #=() B=99 &=p [ ] C=7").unwrap();
    assert_eq!(machine.register(0), Some(1));
    assert_eq!(machine.register(1), Some(0));
    assert_eq!(machine.register(2), Some(7));
}

#[test]
fn explicit_return_uses_normal_separators_and_rejects_other_rhs_forms() {
    let mut machine = Machine::new();
    machine = machine
        .execute_source("&=p [ ; before\n #=() ; after\n A=99 ] p=()\tB=3")
        .unwrap();
    assert_eq!(machine.register(0), Some(0));
    assert_eq!(machine.register(1), Some(3));

    for source in ["#=", "#=!", "#=(1)", "#=()x", "^=()"] {
        assert!(
            matches!(
                Machine::new().execute_source(source).map(|_| ()),
                Err(SourceError::Compile(_))
            ),
            "{source}"
        );
    }

    assert!(matches!(
        Machine::new()
            .execute_source("&=bad [ #=() A=1+ ]")
            .map(|_| ()),
        Err(SourceError::Compile(_))
    ));
    assert!(matches!(
        Machine::new().execute_source("bad=()").map(|_| ()),
        Err(SourceError::Compile(_))
    ));
}

#[test]
fn one_arm_if_leaves_following_statements_outside_the_block() {
    let mut machine = Machine::new();
    machine = machine
        .execute_source("A=0 %=A [ B=1 C=1 ] D=2\n%=1 [ %=0 [ E=3 ] F=4 ]\n%=1 [ %=1 [ G=5 ] ]\n%=0 [ H=99 ] H=6")
        .unwrap();
    for (index, expected) in [(1, 0), (2, 0), (3, 2), (4, 0), (5, 4), (6, 5), (7, 6)] {
        assert_eq!(machine.register(index), Some(expected));
    }
}

#[test]
fn if_executes_one_or_two_bracket_blocks() {
    for (source, expected) in [
        ("%=1 [ A=1 ]", 1),
        ("%=0 [ A=1 ]", 0),
        ("%=1 [ A=1 ] [ A=2 ]", 1),
        ("%=0 [ A=1 ] [ A=2 ]", 2),
        ("%=1 [ A=1 A=A+1 ]", 2),
        ("%=0 [ A=1 A=A+1 ]", 0),
        ("%=1 [ A=1 A=A+1 ] [ A=3 A=A+1 ]", 2),
        ("%=0 [ A=1 A=A+1 ] [ A=3 A=A+1 ]", 4),
    ] {
        let mut machine = Machine::new();
        machine = machine.execute_source(source).unwrap();
        assert_eq!(machine.register(0), Some(expected), "{source}");
        assert!(machine.stack().is_empty(), "{source}");
    }
}

#[test]
fn if_else_crosses_comments_and_blank_lines_and_empty_blocks_are_valid() {
    for (condition, expected) in [(1, 1), (0, 2)] {
        let mut machine = Machine::new();
        let source = format!("%={condition} [ A=1 ]\n; between arms\n\n[ A=2 ]");
        machine = machine.execute_source(&source).unwrap();
        assert_eq!(machine.register(0), Some(expected));
    }

    let mut machine = Machine::new();
    machine = machine
        .execute_source("%=1 [ ] [ A=2 ] %=0 [ A=3 ] [ ]")
        .unwrap();
    assert_eq!(machine.register(0), Some(0));
}

#[test]
fn third_sibling_block_is_outside_the_if_and_is_invalid_as_a_bare_form() {
    assert_eq!(
        Machine::new()
            .execute_source("%=1 [ A=1 ] [ A=2 ] [ A=3 ]")
            .map(|_| ()),
        Err(SourceError::Compile(CompileError::Syntax))
    );
}

#[test]
fn nested_if_uses_explicit_block_ownership() {
    for (source, expected) in [
        ("%=1 [ %=0 [ A=1 ] [ A=2 ] ] [ A=3 ]", 2),
        ("%=0 [ %=1 [ A=1 ] [ A=2 ] ] [ A=3 ]", 3),
        ("%=1 [ %=0 [ A=1 ] ] [ A=3 ]", 0),
        ("%=0 [ %=0 [ A=1 ] ] [ A=3 ]", 3),
    ] {
        let mut machine = Machine::new();
        machine = machine.execute_source(source).unwrap();
        assert_eq!(machine.register(0), Some(expected), "{source}");
    }
}

#[test]
fn if_else_blocks_cross_lines_and_share_the_owner_labels() {
    let mut machine = Machine::new();
    machine = machine
        .execute_source("%=1 [\n #=10 A=99\n ] [\n A=2\n ] ^=10 B=3")
        .unwrap();
    assert_eq!(machine.register(0), Some(0));
    assert_eq!(machine.register(1), Some(3));

    let mut machine = Machine::new();
    machine = machine
        .execute_source("&=p [ %=0 [ A=1 ] [ #=10 A=99 ] A=3 ^=10 B=3 ] p=()")
        .unwrap();
    assert_eq!(machine.register(0), Some(0));
    assert_eq!(machine.register(1), Some(3));
}

#[test]
fn bracket_blocks_work_for_if_and_while() {
    let mut machine = Machine::new();
    machine = machine.execute_source("%=1 [\n A=1\n]").unwrap();
    assert_eq!(machine.register(0), Some(1));

    let mut machine = Machine::new();
    machine = machine.execute_source("%=1 [ B=1 ] [ B=2 ]").unwrap();
    assert_eq!(machine.register(1), Some(1));
    let mut machine = Machine::new();
    machine = machine.execute_source("%=0 [ B=1 ] [ B=2 ]").unwrap();
    assert_eq!(machine.register(1), Some(2));

    let mut machine = Machine::new();
    machine = machine.execute_source("A=0 *=A<3 [ A=A+1 ]").unwrap();
    assert_eq!(machine.register(0), Some(3));
    assert!(machine.stack().is_empty());
}

#[test]
fn bracket_blocks_nest_and_allow_same_line_forms() {
    let mut machine = Machine::new();
    machine = machine
        .execute_source("%=1 [ %=1 [ A=1 ] [ A=A+1 ] ]")
        .unwrap();
    assert_eq!(machine.register(0), Some(1));

    let mut machine = Machine::new();
    machine = machine.execute_source("%=0 [ B=1 ] [ B=2 ]").unwrap();
    assert_eq!(machine.register(0), Some(0));
    assert_eq!(machine.register(1), Some(2));
}

#[test]
fn bracket_delimiters_preserve_stack_surface_quotes_and_comments() {
    let mut machine = Machine::new();
    machine.push(10);
    machine = machine.execute_source("~=~+1 B=~").unwrap();
    assert_eq!(machine.register(1), Some(11));

    machine.push(10);
    machine = machine
        .execute_source("A=~+2 %=1 [ ?=\"[]\" ; ] ignored\n C=3 ]")
        .unwrap();
    assert_eq!(machine.register(0), Some(12));
    assert_eq!(machine.register(2), Some(3));
    assert_eq!(machine.output(), b"[]");
}

#[test]
fn bracket_block_errors_are_rejected() {
    for source in [
        "[ A=1 ]",
        "]",
        "%=1 [ A=1",
        "%=1 [ A=1 =|",
        "%=1 |= A=1 ] =|",
        "%=1 [ A=1 =| ] [ B=2 ]",
        "%=1 [ A=1 ] |= B=2 =|",
        "%=1 |= A=1 =| [ B=2 ]",
        "*=0 |= A=1 =|",
        "*=0 [ A=1 =|",
        "*=0 [ A=1",
        "%=1 [ A=1 ] [ B=2",
        "%=1 [ A=1 ] |= B=2 ]",
    ] {
        assert!(
            matches!(
                Machine::new().execute_source(source).map(|_| ()),
                Err(SourceError::Compile(_))
            ),
            "{source}"
        );
    }
}

#[test]
fn if_rejects_legacy_conditionals_and_ordinary_arms() {
    for source in [
        "&=1 A=1",
        "&=1 [ A=1 ]",
        "%=1 A=1 A=2",
        "%=0 A=1 [ A=2 ]",
        "%=1 [ A=1 ] A=2 [ A=3 ]",
    ] {
        assert_eq!(
            Machine::new().execute_source(source).map(|_| ()),
            Err(SourceError::Compile(CompileError::Syntax)),
            "{source}"
        );
    }
}

#[test]
fn if_requires_then_block_and_preserves_remainder() {
    for source in ["%=1", "%=1 A=1", "%=1 A=1 A=2", "%=1 A=1 [ A=2 ]"] {
        assert!(
            matches!(
                Machine::new().execute_source(source).map(|_| ()),
                Err(SourceError::Compile(_))
            ),
            "{source}"
        );
    }
    let mut machine = Machine::new();
    machine = machine.execute_source("%=7%3 [ A=7%3 ] [ A=0 ]").unwrap();
    assert_eq!(machine.register(0), Some(1));
}

#[test]
fn while_rechecks_condition_and_handles_zero_iterations() {
    let mut machine = Machine::new();
    machine = machine
        .execute_source("A=0 B=0 *=A<3 [ A=A+1 B=B+2 ] C=A")
        .unwrap();
    assert_eq!(machine.register(0), Some(3));
    assert_eq!(machine.register(1), Some(6));
    assert_eq!(machine.register(2), Some(3));
    assert!(machine.stack().is_empty());

    let mut machine = Machine::new();
    machine = machine.execute_source("A=3 *=A<3 [ A=99 ] B=7").unwrap();
    assert_eq!(machine.register(0), Some(3));
    assert_eq!(machine.register(1), Some(7));
}

#[test]
fn nested_while_and_following_source_keep_their_own_arguments() {
    let mut machine = Machine::new();
    machine = machine
        .execute_source("A=0 B=0 *=A<2 [ C=0 *=C<3 [ B=B+1 C=C+1 ] A=A+1 ] D=9")
        .unwrap();
    for (index, expected) in [(0, 2), (1, 6), (2, 3), (3, 9)] {
        assert_eq!(machine.register(index), Some(expected));
    }
    assert!(machine.stack().is_empty());
}

#[test]
fn while_uses_shared_stack_without_cleanup() {
    let mut machine = Machine::new();
    machine.push(7);
    machine = machine.execute_source("A=0 *=A<2 [ ~=88 A=A+1 ]").unwrap();
    assert_eq!(machine.register(0), Some(2));
    assert_eq!(machine.stack(), &[7, 88, 88]);
}

#[test]
fn while_rhs_preserves_operand_order_and_stack_input() {
    let mut machine = Machine::new();
    machine.push(7);
    machine = machine.execute_source("A=0 *=A,A<2 [ A=A+1 ]").unwrap();
    assert_eq!(machine.stack(), &[7, 0, 1, 2]);

    let mut machine = Machine::new();
    machine.push(7);
    machine.push(1);
    machine = machine.execute_source("*=~ [ A=A+1 ~=0 ]").unwrap();
    assert_eq!(machine.register(0), Some(1));
    assert_eq!(machine.stack(), &[7]);
    assert_eq!(
        Machine::new().execute_source("*=~ [ ]").map(|_| ()),
        Err(SourceError::Runtime(RuntimeError::StackUnderflow))
    );
}

#[test]
fn while_requires_condition_and_one_block() {
    for source in [
        "*=",
        "*=()",
        "*=() [ ~=0 ] [ A=1 ]", // Removed predicate-block syntax.
        "*=A+ [ A=1 ]",
        "*=(A [ A=1 ]",
        "*=MISSING [ ]",
        "*=1",
        "*=1 A=1",
        "*=1 [ A=1",
        "*=1 [ A=1+ ]",
        "*=0[ A=1 ]",
        "*=0 [A=1 ]",
        "*=0 [ A=1]",
        "*=0 [ A=1 ] [ A=2 ]",
    ] {
        assert!(
            matches!(
                Machine::new().execute_source(source).map(|_| ()),
                Err(SourceError::Compile(_))
            ),
            "{source}"
        );
    }
}

#[test]
fn while_conditions_use_normal_rhs_expressions() {
    for (source, expected) in [
        ("A=3 *=0 [ A=99 ] ?=A", b"3".as_slice()),
        ("A=1 *=A [ A=0 ] ?=A", b"0"),
        ("A=-2 *=A [ A=A+1 ] ?=A", b"0"),
        (".LIMIT:=3\nA=0 *=(A<.LIMIT) [ A=A+1 ] ?=A", b"3"),
        ("A=0 *=(A<3)*2 [ A=A+1 ] ?=A*4", b"12"),
    ] {
        let mut machine = Machine::new();
        machine = machine.execute_source(source).unwrap();
        assert_eq!(machine.output(), expected, "{source}");
        assert!(machine.stack().is_empty(), "{source}");
    }
}

#[test]
fn while_and_if_share_the_surrounding_label_owner() {
    let mut machine = Machine::new();
    machine = machine
        .execute_source(
            "&=p [ A=0 %=1 [ *=A<3 [ %=A==1 [ #=9 ] A=A+1 ] ] ^=9 ?=A ] \
         ^=9 p=() B=0 *=B<2 [ ^=8 B=B+1 %=B<2 [ #=8 ] ] ?=B",
        )
        .unwrap();
    assert_eq!(machine.output(), b"12");
    assert!(machine.stack().is_empty());
    for source in [
        "^=1 *=0 [ ^=1 ]",
        "*=0 [ ^=1 ] ^=1",
        "&=q [ *=0 [ ^=2 ] ] #=2",
    ] {
        assert!(matches!(
            Machine::new().execute_source(source).map(|_| ()),
            Err(SourceError::Compile(_))
        ));
    }
}

#[test]
fn failed_while_in_top_level_and_procedure_is_rejected() {
    for source in [
        "A=7 ?=A &=p [ ?=8 ] A=99 *=1 [ A=1+ ]",
        "&=q [ *=1 [ A=1+ ] ]",
    ] {
        assert!(matches!(
            Machine::new().execute_source(source),
            Err(SourceError::Compile(_))
        ));
    }
}

#[test]
fn failed_control_forms_are_rejected() {
    for form in ["%=1 [ A=1 ] [ B=2+ ]", "*=1 [ B=2+ ]"] {
        for source in [
            format!("A=7 &=p [ ?=8 ] A=99 {form} &=later [ ?=9 ]"),
            format!("&=bad [ {form} ] &=later [ ?=9 ]"),
        ] {
            assert_eq!(
                Machine::new().execute_source(&source).map(|_| ()),
                Err(SourceError::Compile(CompileError::Syntax))
            );
        }
    }
}

#[test]
fn anonymous_blocks_cross_lines_and_stop_at_the_matching_close() {
    let mut machine = Machine::new();
    machine = machine
        .execute_source("%=1 [\n A=1\n %=0 [ A=9 ]\n B=2\n] C=3\n%=0 [ D=4 ] E=5")
        .unwrap();
    for (index, expected) in [(0, 1), (1, 2), (2, 3), (3, 0), (4, 5)] {
        assert_eq!(machine.register(index), Some(expected));
    }
}

#[test]
fn block_delimiters_in_strings_and_comments_are_ordinary_text() {
    let mut machine = Machine::new();
    machine = machine
        .execute_source("%=1 [ ?=\"[ ]\" ; [ ]\n A=2 ] B=3")
        .unwrap();
    assert_eq!(machine.output(), b"[ ]");
    assert_eq!(machine.register(0), Some(2));
    assert_eq!(machine.register(1), Some(3));
}

#[test]
fn block_and_surrounding_source_share_numeric_labels() {
    let mut machine = Machine::new();
    machine = machine
        .execute_source("#=10 %=1 [ ^=20 A=99 #=30 ] ^=10 A=3 #=20 ^=30")
        .unwrap();
    assert_eq!(machine.register(0), Some(99));

    let mut machine = Machine::new();
    machine = machine
        .execute_source("A=0 ^=1 A=A+1 %=A<3 [ #=1 ]\n%=1 [ #=2 A=99 ] ^=2 B=7")
        .unwrap();
    assert_eq!(machine.register(0), Some(3));
    assert_eq!(machine.register(1), Some(7));
}

#[test]
fn block_in_named_handler_uses_its_handlers_label_namespace() {
    let mut machine = Machine::new();
    machine = machine
        .execute_source("&=p [ #=10 %=1 [ ^=20 A=99 #=30 ] ^=10 A=3 #=20 ^=30 ] p=()")
        .unwrap();
    assert_eq!(machine.register(0), Some(99));
}

#[test]
fn malformed_or_bare_blocks_and_duplicate_owner_labels_fail() {
    for source in [
        "|= A=1 =|",
        "=|",
        "%=1 |= A=1",
        "%=1 [ [ A=1 ]",
        "%=1 [ A=1 ] ]",
        "%=1 [ A=1+ ]",
        "^=1 %=1 [ ^=1 ]",
        "%=1 [ ^=1 ] ^=1",
    ] {
        assert!(
            matches!(
                Machine::new().execute_source(source).map(|_| ()),
                Err(SourceError::Compile(_))
            ),
            "{source}"
        );
    }
}

#[test]
fn stack_connection_uses_existing_top_without_new_value() {
    let mut machine = Machine::new();
    machine = machine.execute_source("~=1").unwrap();
    assert_eq!(machine.stack(), &[1]);
    machine.pop();

    machine.push(10);
    machine = machine.execute_source("A=~+2").unwrap();
    assert_eq!(machine.register(0), Some(12));
    assert!(machine.stack().is_empty());

    machine.push(10);
    machine = machine.execute_source("~=~+1 B=~").unwrap();
    assert_eq!(machine.register(1), Some(11));
    assert!(machine.stack().is_empty());

    machine.push(0);
    machine = machine.execute_source("C=~==0").unwrap();
    assert_eq!(machine.register(2), Some(1));
    machine = machine.execute_source("~=7,8").unwrap();
    assert_eq!(machine.stack(), &[7, 8]);

    machine.pop();
    machine.pop();
    assert_eq!(
        Machine::new().execute_source("D=~").map(|_| ()),
        Err(SourceError::Runtime(RuntimeError::StackUnderflow))
    );
}

#[test]
fn stack_marker_is_restricted_to_output_and_rhs_root() {
    for source in [
        "[=1", "A=[", "A=[+1", "A=1+~", "A=(~+1)", "A=X,~+1", "A=1~2", "A=~+~", "~=1+~", "~=()",
    ] {
        assert_eq!(
            Machine::new().execute_source(source).map(|_| ()),
            Err(SourceError::Compile(CompileError::Syntax)),
            "{source}"
        );
    }
}

#[test]
fn stack_connection_runs_inside_nested_blocks() {
    let mut machine = Machine::new();
    machine = machine
        .execute_source("%=1 [ %=1 [ ~=4 A=~+2 ~=A ] ]")
        .unwrap();
    assert_eq!(machine.register(0), Some(6));
    assert_eq!(machine.stack(), &[6]);
}

#[test]
fn stack_input_calls_a_user_defined_write_handler() {
    let mut machine = Machine::new();
    machine = machine.execute_source("&=p [ B=~ ] ~=9 p=~").unwrap();
    assert_eq!(machine.register(1), Some(9));
    assert!(machine.stack().is_empty());
}

#[test]
fn output_sugar_preserves_quoted_space_and_semicolon() {
    let mut machine = Machine::new();
    machine = machine
        .execute_source("?=-12 $=32 ?=\"hello; world\" ?=() ; comment\n$=65")
        .unwrap();
    assert_eq!(machine.output(), b"-12 hello; world\nA");
}

#[test]
fn zero_operand_call_preserves_the_caller_stack_for_the_handler() {
    let mut machine = Machine::new();
    machine = machine.execute_source("&=q [ ?=\"called\" ]").unwrap();
    machine.push(17);
    machine = machine.execute_source("q=()").unwrap();
    assert_eq!(machine.output(), b"called");
    assert_eq!(machine.stack(), &[17]);

    machine = machine.execute_source("&=p [ A=~ ] p=()").unwrap();
    assert_eq!(machine.register(0), Some(17));
    assert!(machine.stack().is_empty());
}

#[test]
fn zero_operand_call_uses_the_existing_callee_stack_contract() {
    let mut machine = Machine::new();
    machine = machine.execute_source("&=q [ A=~ ]").unwrap();
    assert_eq!(
        machine.execute_source("q=()").map(|_| ()),
        Err(SourceError::Runtime(RuntimeError::StackUnderflow))
    );
    let mut machine = Machine::new();

    assert_eq!(
        Machine::new().execute_source("X=()").map(|_| ()),
        Err(SourceError::Runtime(RuntimeError::StackUnderflow))
    );
    machine.push(23);
    machine = machine.execute_source("X=()").unwrap();
    assert_eq!(machine.register(23), Some(23));
    assert!(machine.stack().is_empty());
}

#[test]
fn newline_requires_explicit_zero_operand_marker() {
    let mut machine = Machine::new();
    machine = machine.execute_source("?=()").unwrap();
    assert_eq!(machine.output(), b"\n");
    assert_eq!(
        Machine::new().execute_source("?=").map(|_| ()),
        Err(SourceError::Compile(CompileError::Syntax))
    );
}

#[test]
fn compile_failures_are_reported() {
    for bad in ["A=99 ?=\"new\" @=2,3 B=1+", "A=99 #=9", "A=99 ?=\"open"] {
        assert!(matches!(
            Machine::new().execute_source(bad),
            Err(SourceError::Compile(_))
        ));
    }
}

#[test]
fn runtime_error_is_reported() {
    assert_eq!(
        Machine::new()
            .execute_source("A=4 ?=\"ok\" B=6/0")
            .map(|_| ()),
        Err(SourceError::Runtime(RuntimeError::DivisionByZero))
    );
}

#[test]
fn invalid_source_forms_are_compile_errors() {
    for bad in [
        "A =1",
        "A= 1",
        "A=1 +2",
        "A=",
        "A=-B",
        "A=32768",
        "A=-32769",
        "A=1=1",
        "A=1+",
        "A=(1+2",
        "A=1+2)",
        "A=1,",
        "A=1+()",
        "A=(())",
        "A=@()",
        "A=@(1)(2)",
        "A=1+[",
        "A=([+1)",
        "A=X,[+1",
        "A=@([+1)",
        "^=-1",
        "#=32768",
        "^=1 ^=1",
        "A=@",
        "A=a",
        "a=1",
        "?=\"a\"tail",
    ] {
        assert!(
            matches!(
                Machine::new().execute_source(bad).map(|_| ()),
                Err(SourceError::Compile(_))
            ),
            "{bad}"
        );
    }
}

#[test]
fn definition_flushes_prior_statements_and_is_callable_in_same_and_later_inputs() {
    let mut machine = Machine::new();
    machine = machine.execute_source("A=7 &=p [ B=~ ?=B ] p=42").unwrap();
    assert_eq!(machine.register(0), Some(7));
    assert_eq!(machine.output(), b"42");
    machine = machine.execute_source("p=A").unwrap();
    assert_eq!(machine.output(), b"427");
    assert!(machine.stack().is_empty());
}

#[test]
fn empty_write_definition_is_completed_and_callable() {
    let mut machine = Machine::new();
    machine = machine.execute_source("&=p [ ] p=()").unwrap();
    assert_eq!(machine.stack(), &[]);
    assert_eq!(machine.register(0), Some(0));
}

#[test]
fn multi_value_handler_uses_shared_stack_in_operand_order() {
    let mut machine = Machine::new();
    machine = machine
        .execute_source("&=p [ B=~ A=~ ?=A ?=B ] p=10,20")
        .unwrap();
    assert_eq!(machine.output(), b"1020");
    assert!(machine.stack().is_empty());

    machine = machine
        .execute_source("&=q [ B=~+1 A=~ ?=A ?=B ] q=5,8")
        .unwrap();
    assert_eq!(machine.output(), b"102059");
}

#[test]
fn handler_stack_connection_and_return_leave_unconsumed_values() {
    let mut machine = Machine::new();
    machine = machine
        .execute_source("&=p [ A=~+2 ~=A,9 B=~ ] p=3")
        .unwrap();
    assert_eq!(machine.register(0), Some(5));
    assert_eq!(machine.register(1), Some(9));
    assert_eq!(machine.stack(), &[5]);
}

#[test]
fn published_handlers_call_each_other_with_owner_local_labels() {
    let mut machine = Machine::new();
    machine = machine
        .execute_source("&=p [ #=2 ?=99 ^=2 A=~ ?=A ] &=q [ ^=1 p=4 %=0 [ #=1 ]\n] q=8")
        .unwrap();
    assert_eq!(machine.output(), b"4");
    assert_eq!(machine.stack(), &[8]);
}

#[test]
fn handler_backward_branch_repeats_within_its_own_body() {
    let mut machine = Machine::new();
    machine = machine
        .execute_source("&=p [ A=~ ^=1 ?=A A=A-1 %=A [ #=1 ]\n] p=3")
        .unwrap();
    assert_eq!(machine.output(), b"321");
}

#[test]
fn malformed_definitions_are_rejected() {
    for bad in [
        "|=p A=1 p=|",
        "&=P [ A=1 ]",
        "&=p? [ A=1 ]",
        "&= A=1",
        "&=p A=1",
        "&=p [ A=1",
        "&=p [ &=q [ ] ]",
        "%=1 [ &=q [ ] ]",
        "&=1 [ ]",
        "&=p [ A=1+ ]",
        "&=p [ #=9 ]",
        "&=p [ p=1 ]",
        "&=p [ q=1 ] &=q [ ]",
    ] {
        let source = format!("{bad} B=9");
        assert!(
            matches!(
                Machine::new().execute_source(&source).map(|_| ()),
                Err(SourceError::Compile(_))
            ),
            "{bad}"
        );
        assert_eq!(
            Machine::new().execute_source("p=3").map(|_| ()),
            Err(SourceError::Compile(CompileError::UndefinedBinding)),
            "{bad}"
        );
    }
}

#[test]
fn malformed_and_duplicate_definitions_are_rejected() {
    for source in ["&=p [ A=~ ] &=q [ B=1+ ] C=9", "&=p [ ] &=p [ ]"] {
        assert!(matches!(
            Machine::new().execute_source(source),
            Err(SourceError::Compile(_))
        ));
    }
}

#[test]
fn definition_failure_is_reported() {
    assert_eq!(
        Machine::new()
            .execute_source("A=7 ?=\"ok\" &=p [ B=1+ ] C=9")
            .map(|_| ()),
        Err(SourceError::Compile(CompileError::Syntax))
    );
}

#[test]
fn definition_boundary_isolates_labels_and_runtime_failure_is_reported() {
    assert_eq!(
        Machine::new().execute_source("^=1 &=p [ ] #=1").map(|_| ()),
        Err(SourceError::Compile(CompileError::Builder))
    );
    assert_eq!(
        Machine::new()
            .execute_source("A=5 &=q [ B=~ C=~ ] q=6 C=9")
            .map(|_| ()),
        Err(SourceError::Runtime(RuntimeError::StackUnderflow))
    );
}

#[test]
fn runtime_failure_before_header_is_reported() {
    assert_eq!(
        Machine::new()
            .execute_source("A=5 B=~ &=p [ ] p=1")
            .map(|_| ()),
        Err(SourceError::Runtime(RuntimeError::StackUnderflow))
    );
}

#[test]
fn character_literals_work_in_value_positions() {
    let mut machine = Machine::new();
    machine = machine
        .execute_source(
            "A='A' B='0' C=' ' D=';' E='\"' F='.' G='!' H='=' I='[' J=']' K='(' L=')' M=',' N='\\'",
        )
        .unwrap();
    let expected = [65, 48, 32, 59, 34, 46, 33, 61, 91, 93, 40, 41, 44, 92];
    for (index, value) in expected.iter().enumerate() {
        assert_eq!(machine.register(index), Some(*value), "register {index}");
    }
    assert!(machine.stack().is_empty());

    // Output through the character write, comparison results, an If
    // condition, a storage write argument, and grouping.
    let mut machine = Machine::new();
    machine = machine
        .execute_source("$='.' C='Q' R=C=='Q' %=C=='Q' [ A=1 ] @=192,'!' B=(('('))")
        .unwrap();
    assert_eq!(machine.output(), b".");
    assert_eq!(machine.register(17), Some(1));
    assert_eq!(machine.register(0), Some(1));
    assert_eq!(machine.storage(192), 33);
    assert_eq!(machine.register(1), Some(40));
    machine = machine.execute_source("@=65,7 A=@('A') ?='A'").unwrap();
    assert_eq!(machine.register(0), Some(7));
    assert_eq!(machine.output(), b".65");
}

#[test]
fn character_literals_coexist_with_output_strings_on_one_line() {
    let mut machine = Machine::new();
    machine = machine
        .execute_source("A=';' ?=\"'\" B=' ' ?=\"a;b\" C=3")
        .unwrap();
    assert_eq!(machine.register(0), Some(59));
    assert_eq!(machine.register(1), Some(32));
    assert_eq!(machine.register(2), Some(3));
    assert_eq!(machine.output(), b"'a;b");
}

#[test]
fn character_literals_and_named_integers_interact_by_the_existing_rules() {
    let mut machine = Machine::new();
    machine = machine
        .execute_source(".MAX:=100\nA='A'+.MAX B=.MAX")
        .unwrap();
    assert_eq!(machine.register(0), Some(165));
    assert_eq!(machine.register(1), Some(100));

    // A literal is a completed value, so directly adjacent constant
    // references stay rejected, and quoted parentheses do not open groups.
    for source in [
        ".MAX:=100\nA='A'.MAX",
        ".MAX:=100\nA=1.MAX",
        ".MAX:=100\nA='.'.MAX",
        ".MAX:=100\nA='('.MAX",
        ".MAX:=100\nA='A'+.MISSING",
        ".MAX:=100\nA=.MAXIMUM",
    ] {
        assert!(
            matches!(
                Machine::new().execute_source(source).map(|_| ()),
                Err(SourceError::Compile(_))
            ),
            "{source}"
        );
    }

    // Quoted parentheses inside a group do not change its depth, so a
    // constant reference after them still resolves.
    let mut machine = Machine::new();
    machine = machine
        .execute_source(".MAX:=100\nA=('(')+.MAX B=(')')+.MAX")
        .unwrap();
    assert_eq!(machine.register(0), Some(140));
    assert_eq!(machine.register(1), Some(141));
}

#[test]
fn malformed_character_literals_and_old_entropy_spelling_are_compile_errors() {
    for source in [
        "A='",
        "A=''",
        "A='AB'",
        "A='é'",
        "A='A",
        "A='\\n'",
        "A='A\"",
        "A=1 ' B=2",
        "A=' A=1",
    ] {
        assert!(
            matches!(
                Machine::new().execute_source(source).map(|_| ()),
                Err(SourceError::Compile(_))
            ),
            "{source}"
        );
    }
}

#[test]
fn bang_entropy_and_not_equal_coexist_in_source() {
    let mut machine = Machine::new();
    machine.set_entropy_source(|| Ok(1));
    machine = machine.execute_source("A=! B=!+1 C=1!=! D=!!=0").unwrap();
    // Seed 1 xorshift16 steps, consumed left to right: the first three
    // registers use successive reads, and D compares a fourth read with 0.
    assert_eq!(machine.register(0), Some(16576));
    assert_eq!(machine.register(1), Some(12305));
    assert_eq!(machine.register(3), Some(1));
    assert!(machine.stack().is_empty());
}

#[test]
fn static_byte_arrays_declare_and_read_by_zero_origin_index() {
    let mut machine = Machine::new();
    machine = machine
        .execute_source(".DATA := [10,20,255]\nA=.DATA(0) B=.DATA(1) C=.DATA(2)")
        .unwrap();
    assert_eq!(
        (
            machine.register(0),
            machine.register(1),
            machine.register(2)
        ),
        (Some(10), Some(20), Some(255))
    );
    assert!(machine.stack().is_empty());

    // Boundary byte values come back as unsigned Cells.
    let mut machine = Machine::new();
    machine = machine
        .execute_source(".VALS := [0,127,128,255] A=.VALS(0) B=.VALS(1) C=.VALS(2) D=.VALS(3)")
        .unwrap();
    assert_eq!(
        (
            machine.register(0),
            machine.register(1),
            machine.register(2),
            machine.register(3)
        ),
        (Some(0), Some(127), Some(128), Some(255))
    );

    // A successful read replaces exactly the index Cell.
    let mut machine = Machine::new();
    machine = machine
        .execute_source(".DATA := [10,20] ~=1,.DATA(1)")
        .unwrap();
    assert_eq!(machine.stack(), &[1, 20]);
}

#[test]
fn static_byte_arrays_span_lines_and_mix_strings_and_numbers() {
    let mut machine = Machine::new();
    machine = machine
        .execute_source(".MAP := [\n  \"AB\"\n  \"CD\"\n]\nA=.MAP(0) B=.MAP(1) C=.MAP(2) D=.MAP(3)")
        .unwrap();
    assert_eq!(
        (
            machine.register(0),
            machine.register(1),
            machine.register(2),
            machine.register(3)
        ),
        (Some(65), Some(66), Some(67), Some(68))
    );

    // Strings and numbers concatenate in source order; nothing is appended.
    let mut machine = Machine::new();
    machine = machine
        .execute_source(
            ".MIX := [\"NEWLINE\",10,\"TERMINATE\",0] A=.MIX(0) B=.MIX(7) C=.MIX(8) D=.MIX(17)",
        )
        .unwrap();
    assert_eq!(
        (
            machine.register(0),
            machine.register(1),
            machine.register(2),
            machine.register(3)
        ),
        (Some(78), Some(10), Some(84), Some(0))
    );
    // Index 18 is one past the last byte: no terminator was appended.
    assert_eq!(
        Machine::new()
            .execute_source(".MIX := [\"NEWLINE\",10,\"TERMINATE\",0] E=.MIX(18)")
            .map(|_| ()),
        Err(SourceError::Runtime(RuntimeError::StaticDataOutOfBounds))
    );

    // Spaces and semicolons inside quotes are data bytes, not separators.
    let mut machine = Machine::new();
    machine = machine
        .execute_source(".STR := [\"A B;C\"] A=.STR(1) B=.STR(3)")
        .unwrap();
    assert_eq!(
        (machine.register(0), machine.register(1)),
        (Some(32), Some(59))
    );
}

#[test]
fn static_byte_array_declaration_forms() {
    // Empty array, several names on one line, and a statement following the
    // closing bracket on the same line.
    let mut machine = Machine::new();
    machine = machine
        .execute_source(".EMPTY := [] .DATA := [10,20,255] A=.DATA(2)")
        .unwrap();
    assert_eq!(machine.register(0), Some(255));

    // A procedure defined after the declaration reads the completed body.
    let mut machine = Machine::new();
    machine = machine
        .execute_source(".DATA := [7,8]\n&=p [ A=.DATA(0) B=.DATA(1) ]\np=()")
        .unwrap();
    assert_eq!(
        (machine.register(0), machine.register(1)),
        (Some(7), Some(8))
    );

    // Comments run to the end of the line, even when they contain `]`.
    let mut machine = Machine::new();
    machine = machine
        .execute_source(".DATA := [1, ; ] not the end\n 2] A=.DATA(1)")
        .unwrap();
    assert_eq!(machine.register(0), Some(2));

    // Tabs and line crossings separate elements without commas.
    let mut machine = Machine::new();
    machine = machine
        .execute_source(".DATA:=[1\t2\n3] A=.DATA(2)")
        .unwrap();
    assert_eq!(machine.register(0), Some(3));
}

#[test]
fn static_byte_array_length_limit_is_32768() {
    let longest = format!(".BIG := [{}] A=.BIG(32767)", "0,".repeat(32767) + "0");
    let mut machine = Machine::new();
    machine = machine.execute_source(&longest).unwrap();
    assert_eq!(machine.register(0), Some(0));

    let too_long = format!(".BIG := [{}]", "0,".repeat(32768) + "0");
    assert!(matches!(
        Machine::new().execute_source(&too_long).map(|_| ()),
        Err(SourceError::Compile(_))
    ));
}

#[test]
fn static_byte_reads_work_in_expression_contexts() {
    let mut machine = Machine::new();
    machine = machine
        .execute_source(".WIDTH:=3 .TABLE := [10,20,30] A=.WIDTH+.TABLE(2)")
        .unwrap();
    assert_eq!(machine.register(0), Some(33));

    let mut machine = Machine::new();
    machine = machine
        .execute_source(".MAP := [5,6,7] I=1 A=.MAP(I+1)")
        .unwrap();
    assert_eq!(machine.register(0), Some(7));

    // If and While conditions, with reads inside the loop body.
    let mut machine = Machine::new();
    machine = machine
        .execute_source(
            ".TABLE := [10,20,30] %=.TABLE(0)==10 [ A=1 ] I=0 S=0 *=I<3 [ S=S+.TABLE(I) I=I+1 ]",
        )
        .unwrap();
    assert_eq!(machine.register(0), Some(1));
    assert_eq!(machine.register(18), Some(60));

    // Grouping.
    let mut machine = Machine::new();
    machine = machine
        .execute_source(".TABLE := [10,20,30] A=(.TABLE(0)+.TABLE(1))*.TABLE(2)")
        .unwrap();
    assert_eq!(machine.register(0), Some(900));

    // A Write argument.
    let mut machine = Machine::new();
    machine = machine
        .execute_source(".TABLE := [10,20,30] ?=.TABLE(1)")
        .unwrap();
    assert_eq!(machine.output(), b"20");

    // A data read inside an AppliedRead index, and an AppliedRead inside a
    // data-read index.
    let mut machine = Machine::new();
    machine = machine
        .execute_source(".PTR := [3] .TABLE := [10,20,30] @=3,77 @=0,2 A=@(.PTR(0)) B=.TABLE(@(0))")
        .unwrap();
    assert_eq!(
        (machine.register(0), machine.register(1)),
        (Some(77), Some(30))
    );

    // Character literals, comparisons, integer names, and output strings
    // keep their existing behavior alongside data reads.
    let mut machine = Machine::new();
    machine = machine
        .execute_source(".WD := [65] .ONE:=1 A=.WD(0)=='A' B='Q'+.ONE ?=\"A\"")
        .unwrap();
    assert_eq!(
        (machine.register(0), machine.register(1)),
        (Some(1), Some(82))
    );
    assert_eq!(machine.output(), b"A");
}

#[test]
fn static_byte_name_resolution_rejections_are_compile_errors() {
    for source in [
        "A=.MISSING(0)",
        "A=.LATER(0)\n.LATER := [1]",
        ".XX:=1\n.XX := [1]",
        ".XX := [1]\n.XX:=1",
        ".XX := [1]\n.XX := [2]",
        ".WIDTH:=3\nA=.WIDTH(0)",
        ".DATA := [1]\nA=.DATA",
        ".DATA := [1]\nA=.DATA()",
        ".DATA := [1]\nA=.DATA(0,1)",
        ".DATA := [1]\n#=.DATA",
        ".DATA := [1]\n^=.DATA",
        ".DATA := [1]\n#=.DATA(0)",
    ] {
        assert!(
            matches!(
                Machine::new().execute_source(source).map(|_| ()),
                Err(SourceError::Compile(_))
            ),
            "{source}"
        );
    }
    for rhs in ["1.DATA", ".WIDTH.DATA", "A.DATA"] {
        let source = format!(".WIDTH:=1 .DATA := [2] A={rhs}");
        assert!(
            matches!(
                Machine::new().execute_source(&source).map(|_| ()),
                Err(SourceError::Compile(_))
            ),
            "{source}"
        );
    }
}

#[test]
fn static_byte_declaration_failures_are_compile_errors() {
    for source in [
        "&=p [ .DATA := [1] ]",
        "%=1 [ .DATA := [1] ]",
        ".DATA := [256]",
        ".DATA := [300]",
        ".DATA := [-1]",
        ".DATA := [1,]",
        ".DATA := [,1]",
        ".DATA := [1,,2]",
        ".DATA := [1\"AB\"]",
        ".DATA := [\"A\"\"B\"]",
        ".DATA := [\"ABC]",
        ".DATA := [\"AB\nCD\"]",
        ".DATA := [\"é\"]",
        ".DATA := [1,2",
        ".DATA := [",
        ".DATA :=\n[1]",
        ".DATA = [1]",
        ".D := [1]",
        ".DATA := [1]A=1",
        ".DATA := [1] .DATA := [2]",
    ] {
        assert!(
            matches!(
                Machine::new().execute_source(source).map(|_| ()),
                Err(SourceError::Compile(_))
            ),
            "{source}"
        );
    }

    // A valid declaration works in a separate source.
    let mut machine = Machine::new();
    assert!(matches!(
        Machine::new().execute_source(".DATA := [256]").map(|_| ()),
        Err(SourceError::Compile(_))
    ));
    machine = machine.execute_source(".DATA := [7] A=.DATA(0)").unwrap();
    assert_eq!(machine.register(0), Some(7));
}

#[test]
fn static_byte_bodies_are_fixed_at_compile_completion() {
    let mut machine = Machine::new();
    machine = machine
        .execute_source(".DATA := [10,20]\n&=p [ A=.DATA(0) B=.DATA(1) ]")
        .unwrap();
    // A later source may redefine the same name for its own compilation;
    // the completed procedure keeps reading the original body.
    machine = machine
        .execute_source(".DATA := [99,98]\nC=.DATA(0) D=.DATA(1)")
        .unwrap();
    assert_eq!(
        (machine.register(2), machine.register(3)),
        (Some(99), Some(98))
    );
    machine = machine.execute_source("p=()").unwrap();
    assert_eq!(
        (machine.register(0), machine.register(1)),
        (Some(10), Some(20))
    );

    // An unresolved static data reference is rejected.
    assert!(matches!(
        Machine::new()
            .execute_source("&=q [ A=.NOPE(0) ]")
            .map(|_| ()),
        Err(SourceError::Compile(_))
    ));
    assert_eq!(
        Machine::new().execute_source("q=()").map(|_| ()),
        Err(SourceError::Compile(CompileError::UndefinedBinding))
    );
}

#[test]
fn static_byte_read_bounds_errors_are_reported() {
    for source in [
        ".DATA := [10,20] A=.DATA(-1)",
        ".DATA := [10,20] A=.DATA(2)",
        ".EMPTY := [] A=.EMPTY(0)",
        ".DATA := [1] ~=1,.DATA(5)",
        ".DATA := [1] B=42 A=.DATA(B+1)",
    ] {
        assert_eq!(
            Machine::new().execute_source(source).map(|_| ()),
            Err(SourceError::Runtime(RuntimeError::StaticDataOutOfBounds)),
            "{source}"
        );
    }
}

#[test]
fn byte_memory_addresses_values_and_machine_lifetime() {
    let mut machine = Machine::new();
    machine = machine
        .execute_source("A=:(0) B=:(255) C=:(256) D=:(32767) E=:(-32768) F=:(-1)")
        .unwrap();
    for index in 0..6 {
        assert_eq!(machine.register(index), Some(0));
    }
    machine = machine
        .execute_source(":=0,0 :=255,127 :=256,128 :=32767,255 :=-32768,256 :=-1,-1")
        .unwrap();
    machine = machine.execute_source("A=:(0) B=:(255) C=:(256) D=:(32767) E=:(-32768) F=:(-1) G=:(254) H=:(257) :=1,511 I=:(1)").unwrap();
    for (index, value) in [0, 127, 128, 255, 0, 255, 0, 0, 255]
        .into_iter()
        .enumerate()
    {
        assert_eq!(machine.register(index), Some(value));
    }
    let mut other = Machine::new();
    other = other.execute_source("A=:(255) B=:(-1)").unwrap();
    assert_eq!((other.register(0), other.register(1)), (Some(0), Some(0)));
}

#[test]
fn byte_memory_composes_with_storage_expressions_and_hex() {
    let mut machine = Machine::new();
    machine = machine
        .execute_source(concat!(
            ".BASE:=10 I=3 @=I,.BASE :=.BASE,42 :=42,7 @=10,3 ",
            "A=:(@(I)) B=@(:(.BASE)) C=:(:(.BASE)) ",
            ":=$ACE1,$CAFE D=:(-21279)&$FF ?=:($ACE1)&$FF"
        ))
        .unwrap();
    for (index, value) in [42, 0, 7, 254].into_iter().enumerate() {
        assert_eq!(machine.register(index), Some(value));
    }
    assert_eq!(machine.storage(10), 3);
    assert_eq!(machine.output(), b"254");
}

#[test]
fn byte_memory_uses_existing_operand_and_stack_rules() {
    let mut machine = Machine::new();
    machine = machine.execute_source(":=2,99 ~=42 A=:(1,2)").unwrap();
    assert_eq!(machine.register(0), Some(99));
    assert_eq!(machine.stack(), &[42, 1]);
    machine = machine
        .execute_source(":=42,8192,65 ~=8193,66 :=~ ~=8194,67 :=() B=:(8192) C=:(8193) D=:(8194)")
        .unwrap();
    assert_eq!(machine.stack(), &[42, 1, 42]);
    assert_eq!(
        (
            machine.register(1),
            machine.register(2),
            machine.register(3)
        ),
        (Some(65), Some(66), Some(67))
    );

    let mut machine = Machine::new();
    machine = machine.execute_source(":=8192,77").unwrap();
    assert_eq!(
        Machine::new().execute_source(":=8192").map(|_| ()),
        Err(SourceError::Runtime(RuntimeError::StackUnderflow))
    );

    machine = machine.execute_source("A=:(8192)").unwrap();
    assert_eq!(machine.register(0), Some(77));
}

#[test]
fn byte_memory_operands_are_evaluated_once_left_to_right() {
    let mut machine = Machine::new();
    machine.set_input(std::io::Cursor::new(vec![3, 65, 7]));
    machine = machine.execute_source(":=$,$ A=:(3) B=$").unwrap();
    assert_eq!(
        (machine.register(0), machine.register(1)),
        (Some(65), Some(7))
    );
}

#[test]
fn byte_memory_rejects_invalid_source() {
    for source in [
        "A=:",
        "A=:()",
        ":=",
        "A=:(1",
        ":=1,",
        "A=:(1,)",
        ":=12,34 &=p [ A=:(12) ] &=q [ B=:() ]",
    ] {
        assert!(
            matches!(
                Machine::new().execute_source(source),
                Err(SourceError::Compile(_))
            ),
            "{source}"
        );
    }
}

#[test]
fn byte_procedures_share_bindings_memory_and_normal_call_stack() {
    let mut machine = Machine::new();
    machine = machine
        .execute_source(concat!(
            ".ADDR:=-1 .VALUE:=255 :=$FFFF,3 A=$1234 ",
            "&=abcdefgh,8 [ ; comment\r\n",
            "~=AL+AH\t:=.ADDR,~+:(.ADDR) BL=~ CL=.VALUE DL=-0 EL=1--0\r\n",
            "FL=255+1 GL=0-1 HL=15&6|8^3 ]\n",
            "&=normal [ I=:(-1) ] abcdefgh=() normal=()"
        ))
        .unwrap();
    for (index, value) in [
        (1, 73),
        (2, 255),
        (3, 0),
        (4, 1),
        (5, 0),
        (6, 255),
        (7, 13),
        (8, 73),
    ] {
        assert_eq!(machine.register(index), Some(value), "register {index}");
    }
    machine = machine
        .execute_source("&=empty,8 [ ] empty=() empty=12 ~=13 empty=~")
        .unwrap();
    assert_eq!(machine.stack(), &[12, 13]);
    machine = machine
        .execute_source("&=last,8 [ ~=1 ~=~ :=1,~ JL=~ ]")
        .unwrap();
    machine = machine.execute_source("last=() K=:(1)").unwrap();
    assert_eq!(
        (machine.register(9), machine.register(10)),
        (Some(1), Some(1))
    );
}

#[test]
fn byte_procedure_cell_stores_keep_the_other_half_and_read_old_values() {
    let mut machine = Machine::new();
    machine = machine
        .execute_source(concat!(
            "A=$ABCD B=$1234 :=1,11 :=2,22 ",
            "&=p,8 [ AL=AH+AL BH=BH+BL :=1,:(2) CL=~ DL=:(1) ] p=()"
        ))
        .unwrap();
    assert_eq!(machine.register(0), Some(0xab78u16 as i16));
    assert_eq!(machine.register(1), Some(0x4634));
    assert_eq!(machine.register(2), Some(22));
    assert_eq!(machine.register(3), Some(22));
    machine = machine.execute_source("E=:(1)").unwrap();
    assert_eq!(machine.register(4), Some(22));
}

#[test]
fn byte_procedure_accepts_h_and_l_register_selectors() {
    let mut machine = Machine::new();
    machine = machine
        .execute_source("H=$1234 L=$5678 &=p,8 [ AL=HH BL=HL CL=LH DL=LL ] p=()")
        .unwrap();
    for (index, value) in [18, 52, 86, 120].into_iter().enumerate() {
        assert_eq!(machine.register(index), Some(value));
    }
}

#[test]
fn byte_procedure_rejects_invalid_headers_and_calls() {
    for source in [
        "&=8 [ ]",
        "&=abcdefghi,8 [ ]",
        "&=p8 [ ]",
        "&=p88 [ ]",
        "&=p 8 [ ]",
        "&=p, [ ]",
        "&=p,08 [ ]",
        "&=p,$8 [ ]",
        "&=p,16 [ ]",
        "&=p, 8 [ ]",
        "&=p ,8 [ ]",
        "&=p,8x [ ]",
        "&=p,8,8 [ ]",
        "&=p,8[ ]",
        "&=p,8 [~=1 ]",
        "&=p,8 [ ~=1]",
        "&=p,8 [ ]x",
        "&=p,8 [",
        "&=p8",
        "&=p,8 [ ] p8=()",
        "&=p,8 [ ] p,8=()",
        "p=() &=p,8 [ ]",
        "&=p [ ] &=p,8 [ ]",
        "&=p,8 [ ] &=p [ ]",
    ] {
        assert!(
            matches!(
                Machine::new().execute_source(source).map(|_| ()),
                Err(SourceError::Compile(_))
            ),
            "{source}"
        );
    }
}

#[test]
fn byte_procedure_rejects_invalid_statements_and_operands() {
    for statement in [
        "~=~",
        ":=1,~",
        "AL=~",
        "~=256",
        "~=-1",
        "~=$100",
        "~=$FFFF",
        "~=$00000",
        "~=$",
        "~=-",
        "~=.MISSING",
        "~=.DATA",
        "~=A",
        "~=AX",
        "~=Ah",
        "A=1",
        "~=:(A)",
        "~=:(1+2)",
        ":=1+2,3",
        ":=1,,2",
        ":=1,",
        "~=1,2",
        "~=1+~",
        "~=1--1",
        "~='A'",
        "~=(1)",
        "~=é",
        "~=1+é",
        "~=1+ 2",
        "~=1 +2",
        ".XX:=1",
        ".INNER:=[1]",
        "&=q [ ]",
        "p=()",
        "^=1",
        "#=1",
        "#=()",
        "%=1 [ ]",
        "*=1 [ ]",
        "[ ]",
    ] {
        let source = format!(".DATA:=[1] &=p,8 [ {statement} ]");
        assert_eq!(
            Machine::new().execute_source(&source).map(|_| ()),
            Err(SourceError::Compile(CompileError::Syntax)),
            "{source}"
        );
    }
    assert_eq!(
        Machine::new()
            .execute_source("&=p,8 [ ~=1 ] &=q,8 [ AL=~ ]")
            .map(|_| ()),
        Err(SourceError::Compile(CompileError::Syntax))
    );
}

#[test]
fn failed_byte_procedure_is_rejected() {
    assert_eq!(
        Machine::new()
            .execute_source(concat!(
                "&=good,8 [ :=4,42 AL=7 ] good=() ?=A ",
                "&=bad,8 [ BL=99 ~=1+ ] C=88"
            ))
            .map(|_| ()),
        Err(SourceError::Compile(CompileError::Syntax))
    );
}

#[test]
fn compile_error_prevents_all_runtime_provider_calls_and_takes_precedence() {
    use std::{
        cell::RefCell,
        io::{self, Read, Write},
        rc::Rc,
    };
    struct Input(Rc<RefCell<usize>>);
    impl Read for Input {
        fn read(&mut self, _: &mut [u8]) -> io::Result<usize> {
            *self.0.borrow_mut() += 1;
            Ok(0)
        }
    }
    struct Output(Rc<RefCell<Vec<u8>>>);
    impl Write for Output {
        fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
            self.0.borrow_mut().extend_from_slice(bytes);
            Ok(bytes.len())
        }
        fn flush(&mut self) -> io::Result<()> {
            Ok(())
        }
    }
    let reads = Rc::new(RefCell::new(0));
    let output = Rc::new(RefCell::new(Vec::new()));
    let entropy = Rc::new(RefCell::new(0));
    let calls = entropy.clone();
    let mut machine = Machine::new();
    machine.set_input(Input(reads.clone()));
    machine.set_output(Output(output.clone()));
    machine.set_entropy_source(move || {
        *calls.borrow_mut() += 1;
        Ok(1)
    });
    assert!(matches!(
        machine.execute_source("?=\"first\" A=$ B=! C=1/0 &=p [ ?=\"p\" ] p=() &=q [ ] D=1+"),
        Err(SourceError::Compile(_))
    ));
    assert_eq!(*reads.borrow(), 0);
    assert!(output.borrow().is_empty());
    assert_eq!(*entropy.borrow(), 0);
}

#[test]
fn runtime_error_preserves_external_output_and_stops_later_entries() {
    use std::{
        cell::RefCell,
        io::{self, Write},
        rc::Rc,
    };
    struct Output(Rc<RefCell<Vec<u8>>>);
    impl Write for Output {
        fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
            self.0.borrow_mut().extend_from_slice(bytes);
            Ok(bytes.len())
        }
        fn flush(&mut self) -> io::Result<()> {
            Ok(())
        }
    }
    let bytes = Rc::new(RefCell::new(Vec::new()));
    let mut machine = Machine::new();
    machine.set_output(Output(bytes.clone()));
    assert_eq!(
        machine
            .execute_source("?=\"before\" &=p [ ] B=1/0 &=q [ ] ?=\"after\"")
            .map(|_| ()),
        Err(SourceError::Runtime(RuntimeError::DivisionByZero))
    );
    assert_eq!(&*bytes.borrow(), b"before");
}

#[test]
fn indexed_byte_source_reads_and_stores_with_live_cell_indices() {
    let machine = Machine::new()
        .execute_source(concat!(
            ".BASE:=-1 .DEST:=$2000 A=$1200 Z=$12FF H=2 L=0 ",
            ":=$FFFF,10 :=0,20 :=$00FE,30 :=$1001,11 :=$1002,40 ",
            ":=$2000,77 :=$2001,99 :=$2002,88 ",
            "&=p,8 [ BL=:(.BASE,AL) AL=1 CL=:(-1,AL) DL=:($FFFF,ZL) ",
            ":=(.DEST,AL),:($1000,HL)+:(0)+AL+1 EL=~ ",
            ":=($2000,AL),~ :=($3000,LL),ZL :=($4000,LL),7 FL=:(0)+:(1) ] ",
            "p=123 G=:($2000) I=:($2001) J=:($FFFF) K=:(0) ",
            "M=:($2002) N=:($3000) O=:($4000)"
        ))
        .unwrap();
    for (index, value) in [
        (0, 0x1201),
        (1, 10),
        (2, 20),
        (3, 30),
        (4, 62),
        (5, 20),
        (6, 77),
        (8, 62),
        (9, 10),
        (10, 20),
        (12, 88),
        (13, 255),
        (14, 7),
    ] {
        assert_eq!(machine.register(index), Some(value), "register {index}");
    }
    assert_eq!(machine.stack(), &[123]);
}

#[test]
fn byte_wait_source_preserves_raw_values_and_composes_with_existing_operations() {
    use std::{
        process::Command,
        thread,
        time::{Duration, Instant},
    };

    const CHILD: &str = "VTLXX_BYTE_WAIT_TEST_CHILD";
    if std::env::var_os(CHILD).is_none() {
        let mut child = Command::new(std::env::current_exe().unwrap())
            .args([
                "--exact",
                "byte_wait_source_preserves_raw_values_and_composes_with_existing_operations",
                "--nocapture",
            ])
            .env(CHILD, "1")
            .spawn()
            .unwrap();
        let deadline = Instant::now() + Duration::from_secs(10);
        loop {
            if let Some(status) = child.try_wait().unwrap() {
                assert!(status.success(), "byte wait child failed: {status}");
                return;
            }
            if Instant::now() >= deadline {
                child.kill().unwrap();
                child.wait().unwrap();
                panic!("byte wait child timed out");
            }
            thread::sleep(Duration::from_millis(10));
        }
    }
    let mut machine = Machine::new()
        .execute_source(concat!(
            ".ADDR:=$FFFF .MASK:=64 .COND:=1 ",
            ":=0,128 :=255,65 :=256,128 :=-1,65 :=300,77 ",
            "Z=$1234 I=1 ~=1234 ",
            "&=p,8 [ *=.ADDR,.MASK,.COND AL=~ :=302,~+1 ",
            "*=0,1,0 BL=~ *=255,128,0 CL=~ *=255,255,1 RL=~ ",
            "~=7 *=$100,128,1 DL=~ :=(300,IL),~ EL=:(300,IL) ] ",
            "p=() L=:(300) M=:(301) N=:(0) O=:(255) P=:(256) S=:(302) T=:(-1) ",
            "Q=0 *=Q<2 [ Q=Q+1 ]"
        ))
        .unwrap();
    for (index, value) in [
        (0, 65),
        (1, 128),
        (2, 65),
        (3, 128),
        (4, 128),
        (11, 77),
        (12, 128),
        (13, 128),
        (14, 65),
        (15, 128),
        (16, 2),
        (17, 65),
        (18, 66),
        (19, 65),
        (25, 0x1234),
    ] {
        assert_eq!(machine.register(index), Some(value), "register {index}");
    }
    assert_eq!(machine.stack(), &[1234]);

    machine = machine
        .execute_source(concat!(
            ":=-1,192 B=9 C=9 D=9 E=9 R=9 :=301,9 :=302,9 ",
            "p=() L=:(300) M=:(301) N=:(0) O=:(255) P=:(256) S=:(302) T=:(-1)"
        ))
        .unwrap();
    for (index, value) in [
        (0, 192),
        (1, 128),
        (2, 65),
        (3, 128),
        (4, 128),
        (8, 1),
        (11, 77),
        (12, 128),
        (13, 128),
        (14, 65),
        (15, 128),
        (16, 2),
        (17, 65),
        (18, 193),
        (19, 192),
        (25, 0x1234),
    ] {
        assert_eq!(
            machine.register(index),
            Some(value),
            "second call register {index}"
        );
    }
    assert_eq!(machine.stack(), &[1234]);
}

#[test]
fn invalid_byte_wait_prevents_all_runtime_output() {
    use std::{
        cell::RefCell,
        io::{self, Write},
        rc::Rc,
    };
    struct Output(Rc<RefCell<Vec<u8>>>);
    impl Write for Output {
        fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
            self.0.borrow_mut().extend_from_slice(bytes);
            Ok(bytes.len())
        }
        fn flush(&mut self) -> io::Result<()> {
            Ok(())
        }
    }
    for source in [
        "?=\"first\" &=p,8 [ *=0,1,0 ] p=() &=q,8 [ *=0,256,1 ]",
        "?=\"first\" &=p,8 [ *=0,1,0 ] p=() A=1+",
    ] {
        let output = Rc::new(RefCell::new(Vec::new()));
        let mut machine = Machine::new();
        machine.set_output(Output(output.clone()));
        assert!(matches!(
            machine.execute_source(source),
            Err(SourceError::Compile(_))
        ));
        assert!(output.borrow().is_empty());
    }
}

#[test]
fn indexed_byte_source_rejects_invalid_syntax() {
    // The left-hand side is valid: only the malformed RHS should be rejected.
    let control = Machine::new()
        .execute_source("A=$1201 :=2,77 &=p,8 [ AL=:(1,AL) ] p=()")
        .unwrap();
    assert_eq!(control.register(0), Some(0x124d));
    for statement in [
        "AL=:(1,AH)",
        "AL=:(1,A)",
        "AL=:(1,Al)",
        "AL=:(1,@L)",
        "AL=:(1,1)",
        "AL=:(1,~)",
        "AL=:(1,éL)",
        "AL=:(1,AL+1)",
        "AL=:(1,AL",
        "AL=:(1,,AL)",
        "AL=:(1, AL)",
        "AL=:(A,AL)",
        "AL=:(.DATA,AL)",
        "AL=:(.MISSING,AL)",
        "AL=:($10000,AL)",
        ":=(1,AH),1",
        ":=(1,A),1",
        ":=(1,Al),1",
        ":=(1,@L),1",
        ":=(1,1),1",
        ":=(1,~),1",
        ":=(1,éL),1",
        ":=(1,AL+1),1",
        ":=(1,AL,1",
        ":=(1,,AL),1",
        ":=(1, AL),1",
        ":=(A,AL),1",
        ":=(.DATA,AL),1",
        ":=(.MISSING,AL),1",
        ":=($10000,AL),1",
        "AL=1+:(1,AL)",
        ":=(1,AL),~",
        ":=(1),1",
        "AL=:(1,AL)x",
    ] {
        let source = format!(".DATA:=[1] &=p,8 [ {statement} ]");
        assert_eq!(
            Machine::new().execute_source(&source).map(|_| ()),
            Err(SourceError::Compile(CompileError::Syntax)),
            "{source}"
        );
    }
    // In a normal body this is an ordinary AppliedRead with two operands,
    // not the fixed-byte indexed form: AL supplies the address and 1 remains.
    let machine = Machine::new()
        .execute_source("AL=2 :=2,77 &=p [ B=:(1,AL) ] p=()")
        .unwrap();
    assert_eq!(machine.register(1), Some(77));
    assert_eq!(machine.stack(), &[1]);
    for source in ["&=p,8 [ AL=:(1,AL)", "&=p,8 [ AL=:(1,AL) ] &=q,8 [ AL=~ ]"] {
        assert_eq!(
            Machine::new().execute_source(source).map(|_| ()),
            Err(SourceError::Compile(CompileError::Syntax)),
            "{source}"
        );
    }
}

#[test]
fn invalid_indexed_body_prevents_prior_runtime_output() {
    use std::{
        cell::RefCell,
        io::{self, Write},
        rc::Rc,
    };
    struct Output(Rc<RefCell<Vec<u8>>>);
    impl Write for Output {
        fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
            self.0.borrow_mut().extend_from_slice(bytes);
            Ok(bytes.len())
        }
        fn flush(&mut self) -> io::Result<()> {
            Ok(())
        }
    }
    let output = Rc::new(RefCell::new(Vec::new()));
    let mut machine = Machine::new();
    machine.set_output(Output(output.clone()));
    assert_eq!(
        machine
            .execute_source("?=\"first\" &=p,8 [ AL=:(1,AL) ] p=() &=q,8 [ AL=:(1,AH) ]")
            .map(|_| ()),
        Err(SourceError::Compile(CompileError::Syntax))
    );
    assert!(output.borrow().is_empty());
}

#[test]
fn storage_byte_views_cover_raw_indices_and_preserve_cells() {
    let mut machine = Machine::new()
        .execute_source(
            "A=@H(0) B=@L(-1) @=0,$1234 @=1,$ABCD @=32767,$5678 @=-32768,$9ABC @=-1,$DEF0",
        )
        .unwrap();
    assert_eq!(
        (machine.register(0), machine.register(1)),
        (Some(0), Some(0))
    );
    machine = machine.execute_source("C=@H(0) D=@L(1) E=@H(32767) F=@L(-32768) G=@H(-1) @L=0,$56 @H=1,0 @=255,$8833 @=256,$7744 H=@L(255) I=@H(256)").unwrap();
    assert_eq!(
        (machine.register(7), machine.register(8)),
        (Some(0x33), Some(0x77))
    );
    for (index, value) in [18, 205, 86, 188, 222].into_iter().enumerate() {
        assert_eq!(machine.register(index + 2), Some(value));
    }
    for (index, value) in [
        (0, 0x1256u16),
        (1, 0x00cd),
        (255, 0x8833),
        (256, 0x7744),
        (32767, 0x5678),
        (32768, 0x9abc),
        (65535, 0xdef0),
        (2, 0),
    ] {
        assert_eq!(machine.storage(index) as u16, value);
    }
    machine = machine
        .execute_source(
            "@=3,$12FF WL=@L(3)+1 @L=3,WL H=@(3) @L=3,255 W=(@L(3)+1)/2 @L=3,WL I=@(3) WL=@L(3) @H=2,WL J=@(2)",
        )
        .unwrap();
    assert_eq!(
        (
            machine.register(7),
            machine.register(8),
            machine.register(9)
        ),
        (Some(0x1200), Some(0x1280), Some(-32768))
    );
}

#[test]
fn storage_byte_views_follow_stack_and_evaluation_rules() {
    let mut machine = Machine::new();
    machine.set_input(std::io::Cursor::new(vec![4, 65, 9]));
    machine = machine
        .execute_source(
            "@=2,$ABCD ~=77 A=@H(1,2) ~=1 @L=2,3 ~=5,6 V=~ I=~ @H=IL,VL I=$ V=$ @L=IL,VL B=$",
        )
        .unwrap();
    assert_eq!(machine.stack(), &[77, 1, 1]);
    assert_eq!(
        (machine.register(0), machine.register(1)),
        (Some(171), Some(9))
    );
    assert_eq!(
        (
            machine.storage(2) as u16,
            machine.storage(5) as u16,
            machine.storage(4) as u16
        ),
        (0xab03, 0x0600, 65)
    );
    let machine = Machine::new().execute_source(".IDX:=2 @=2,$1234 &=p [ WL=@H(.IDX) @L=.IDX,WL ] p=() %=@L(2)==18 [ @H=2,255 ] *=@L(2)<20 [ WL=@L(2)+1 @L=2,WL ] A=@H(@L(2)-18) B=@(2)").unwrap();
    assert_eq!(
        (machine.register(0), machine.register(1)),
        (Some(255), Some(-236))
    );
    let machine = Machine::new()
        .execute_source(
            ".IDX := [2,3] @=2,$1234 @=1,1 ~=77,.IDX(0),$56 V=~+1 I=~ @L=IL,VL A=@H(.IDX(0)) B=.IDX(@L(1))",
        )
        .unwrap();
    assert_eq!(machine.storage(2), 0x1257);
    assert_eq!(
        (machine.register(0), machine.register(1)),
        (Some(18), Some(3))
    );
    assert_eq!(machine.stack(), &[77]);
}

#[test]
fn storage_byte_views_reject_invalid_source_before_execution() {
    use std::{cell::RefCell, io, rc::Rc};
    struct Output(Rc<RefCell<Vec<u8>>>);
    impl io::Write for Output {
        fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
            self.0.borrow_mut().extend_from_slice(bytes);
            Ok(bytes.len())
        }
        fn flush(&mut self) -> io::Result<()> {
            Ok(())
        }
    }
    for bad in [
        "A=@H()",
        "A=@H",
        "A=@h(1)",
        "A=@ H(1)",
        "A=@HH(1)",
        "@HH=1,2",
        "@h=1,2",
        "@ H=1,2",
        "@H=()",
        "@L=1",
        "@H=~",
        "@L=1,2,3",
        "@L=32767,0",
        "@L=-1,255",
        "@H=0,256",
        "AL=@H(:(0))",
        "AL=0+@L(1)",
        "@L=A,2",
        "@L=1,(2)",
        "AL=@H(1,2)",
        ".WIDE:=256 @L=.WIDE,0",
        "@L=",
        ".BAD:=@H(1)",
        "^=@L(1)",
        "&=p,8 [ @H=1,2 ]",
        "&=p,8 [ AL=@L(1) ]",
    ] {
        let output = Rc::new(RefCell::new(Vec::new()));
        let mut machine = Machine::new();
        machine.set_output(Output(output.clone()));
        assert!(
            matches!(
                machine.execute_source(&format!("?=\"before\" {bad}")),
                Err(SourceError::Compile(_))
            ),
            "{bad}"
        );
        assert!(output.borrow().is_empty(), "{bad}");
    }
}

#[test]
fn register_byte_views_cover_every_cell_and_preserve_neighbors() {
    for index in 0..26 {
        let name = (b'A' + index as u8) as char;
        for selector in ['H', 'L'] {
            let mut machine = Machine::new();
            let setup: String = (0..26)
                .map(|i| format!("{}={} ", (b'A' + i as u8) as char, 0x1200 + i * 257))
                .collect();
            machine = machine.execute_source(&setup).unwrap();
            let initial = 0x1200 + index * 257;
            machine = machine
                .execute_source(&format!("~={name}{selector}"))
                .unwrap();
            let expected_read = if selector == 'H' {
                initial >> 8
            } else {
                initial & 255
            };
            assert_eq!(machine.stack(), &[expected_read as i16], "{name}{selector}");
            machine.pop();
            machine = machine
                .execute_source(&format!("{name}{selector}=165"))
                .unwrap();
            for i in 0..26 {
                let old = 0x1200 + i * 257;
                let expected = if i != index {
                    old
                } else if selector == 'H' {
                    (old & 255) | 0xA500
                } else {
                    (old & 0xFF00) | 165
                };
                assert_eq!(
                    machine.register(i),
                    Some(expected as u16 as i16),
                    "{name}{selector} register {i}"
                );
            }
        }
    }
}

#[test]
fn register_byte_views_share_cells_and_use_16_bit_expressions() {
    let machine = Machine::new()
        .execute_source(concat!(
            "B=AH C=AL A=$1234 AL=$56 AH=$AB D=AH E=AL ",
            "Z=-1 F=ZH G=ZL ZH=0 ZL=255+1 H=Z ",
            "A=$1234 AH=AL I=A A=$1234 AL=AH J=A ",
            "A=255 W=(AL+1)/2 AL=WL K=A A=$12FF AL=AL+1 L=A ",
            "A=$8001 M=AH<0 N=AH==128 O=AH+1*2 P=AH+(1*2) ",
            "Q=$1234 RH=QH RL=QL R=R ",
            "A=0 *=AL<3 [ AL=AL+1 ] %=AL==3 [ S=7 ] ",
            "&=p [ AH=255 ] p=() @=3,91 T=@(AL) U=AH V=AL"
        ))
        .unwrap();
    for (index, expected) in [
        (1, 0),
        (2, 0),
        (3, 171),
        (4, 86),
        (5, 255),
        (6, 255),
        (7, 0),
        (8, 0x3434),
        (9, 0x1212),
        (10, 128),
        (11, 0x1200),
        (12, 0),
        (13, 1),
        (14, 258),
        (15, 130),
        (17, 0x1234),
        (18, 7),
        (19, 91),
        (20, 255),
        (21, 3),
        (25, 0),
    ] {
        assert_eq!(machine.register(index), Some(expected), "register {index}");
    }
    let machine = machine
        .execute_source("A=-1 AH=0 AL=0-1 B=AH C=AL")
        .unwrap();
    assert_eq!(
        (
            machine.register(0),
            machine.register(1),
            machine.register(2)
        ),
        (Some(255), Some(0), Some(255))
    );
}

#[test]
fn full_cell_bridge_evaluates_input_once_and_preserves_stack_semantics() {
    let mut machine = Machine::new();
    machine.set_input(std::io::Cursor::new(vec![7, 8]));
    machine = machine
        .execute_source("A=$1234 ~=77 W=1,2 AL=WL B=~ W=~ AL=WL C=A ~=9 W=~ AL=WL D=A ~=10 W=~+1 AL=WL E=A W=$ AL=WL F=$")
        .unwrap();
    assert_eq!(
        (
            machine.register(1),
            machine.register(2),
            machine.register(3),
            machine.register(4),
            machine.register(5)
        ),
        (Some(1), Some(0x124D), Some(0x1209), Some(0x120B), Some(8))
    );
    assert!(machine.stack().is_empty());
    for source in ["W=~", "W=~+1"] {
        assert_eq!(
            Machine::new().execute_source(source).map(|_| ()),
            Err(SourceError::Runtime(RuntimeError::StackUnderflow)),
            "{source}"
        );
    }
}

#[test]
fn ordinary_byte_expression_starts_fresh_and_never_touches_the_stack() {
    let machine = Machine::new()
        .execute_source(concat!(
            ".NN:=255 .BASE:=6000 :=6001,9 :=6002,3 ~=17,29 ",
            "A=$12FF B=AL+1 Z=$AB01 CL=AL+1 ",
            "&=p [ AH=:(.BASE,ZL)+:(6002)+AL ZH=AH-1 ] p=() ",
            "%=0 [ AL=44 ] *=CL<1 [ CL=CL+1 ] ",
            "DL=.NN+2&15|16^3 :=6003,AH E=:(6003)"
        ))
        .unwrap();
    assert_eq!(machine.stack(), &[17, 29]);
    for (index, expected) in [
        (0, 0x0bff),
        (1, 256),
        (2, 1),
        (3, 18),
        (4, 11),
        (25, 0x0a01),
    ] {
        assert_eq!(machine.register(index), Some(expected));
    }
}

#[test]
fn register_byte_views_reject_invalid_forms_before_execution() {
    use std::{cell::RefCell, io, rc::Rc};
    struct Output(Rc<RefCell<Vec<u8>>>);
    impl io::Write for Output {
        fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
            self.0.borrow_mut().extend_from_slice(bytes);
            Ok(bytes.len())
        }
        fn flush(&mut self) -> io::Result<()> {
            Ok(())
        }
    }
    for bad in [
        "AHH=1",
        "Ah=1",
        "A H=1",
        "B=AHH",
        "B=Ah",
        "B=A H",
        "B=AL(1)",
        "AL=",
        "AL=~",
        "AL=()",
        "AL=1,255",
        "AL=(AL+1)/2",
        "AL=256",
        "AL=-1",
        "AL=B",
        "AL=$",
        "AL='a'",
        "AL=1+@L(0)",
        "AL=1+:(1,AL)",
        ".TABLE:=[1] AL=1+.TABLE(0)",
        "AL=1 BL=~",
        "&=p,8 [ ~=1 ] p=() AL=~",
        ".X:=AH",
        "^=AH",
        "#=AL",
        "&=p,8 [ A=1 ]",
        "&=p,8 [ Z=255 ]",
    ] {
        let output = Rc::new(RefCell::new(Vec::new()));
        let mut machine = Machine::new();
        machine.set_output(Output(output.clone()));
        let source = format!("?=\"before\" &=q [ ?=\"inside\" ] q=() {bad}");
        assert!(
            matches!(
                machine.execute_source(&source),
                Err(SourceError::Compile(_))
            ),
            "{source}"
        );
        assert!(output.borrow().is_empty(), "{source}");
    }
}

#[test]
fn byte_branch_leaves_arbitrary_prefix_and_cell_halves_alone() {
    let prefix: Vec<i16> = (1..=43).collect();
    let source = format!(
        "A=$7FFF Z=$8000 {} &=p [ %=AL>ZH [ %=AH<=ZL [ #=() ] [ #=2 ] ] ^=1 B=99 ^=2 #=() ] p=()",
        prefix.iter().map(|n| format!("~={n} ")).collect::<String>()
    );
    let machine = Machine::new().execute_source(&source).unwrap();
    assert_eq!(machine.stack(), prefix.as_slice());
    assert_eq!(
        (
            machine.register(0),
            machine.register(1),
            machine.register(25)
        ),
        (Some(32767), Some(0), Some(i16::MIN))
    );
}

#[test]
fn static_byte_seed_binds_completed_tables_and_preserves_other_half() {
    let machine = Machine::new()
        .execute_source(".TB:=[13,29,91] .IX:=1 &=read [ AL=.TB(.IX)+.IX ] A=$A555 read=()")
        .unwrap();
    assert_eq!(machine.register(0), Some(0xa51e_u16 as i16));
    // A later source with its own .TB must not retarget the completed read.
    let machine = machine
        .execute_source(".TB:=[0,255] A=$A501 AL=.TB(AL) B=A read=()")
        .unwrap();
    assert_eq!(machine.register(0), Some(0xa51e_u16 as i16));
    assert_eq!(machine.register(1), Some(0xa5ff_u16 as i16));
    for src in [".TB:=[] AL=.TB(0)", ".TB:=[1] I=1 AH=.TB(IL)"] {
        assert!(
            matches!(
                Machine::new().execute_source(src),
                Err(SourceError::Runtime(RuntimeError::StaticDataOutOfBounds))
            ),
            "{src}"
        );
    }
}
