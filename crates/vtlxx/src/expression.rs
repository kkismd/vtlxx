use crate::{
    Cell,
    binding::SourceRole,
    builder::CodeBuilder,
    cell,
    executable::{ByteSelector, Instruction, register_byte},
    machine::Machine,
    primitive::Primitive,
    source::{CompileError, NameTable, NamedValue},
};

pub(crate) fn compile_rhs(
    source: &str,
    machine: &Machine,
    names: &NameTable,
    builder: &mut CodeBuilder,
) -> Result<(), CompileError> {
    let mut parser = Parser {
        source,
        position: 0,
        machine,
        names,
        builder,
    };
    let seeded = parser.consume('~');
    parser.operand_list(None, seeded)?;
    Ok(())
}

struct Parser<'a> {
    source: &'a str,
    // Byte offset at a UTF-8 boundary, also accepted by the name/literal scanner.
    position: usize,
    machine: &'a Machine,
    names: &'a NameTable,
    builder: &'a mut CodeBuilder,
}

impl Parser<'_> {
    fn peek(&self) -> Option<char> {
        self.source[self.position..].chars().next()
    }

    fn next_char(&self) -> Option<char> {
        self.source[self.position..].chars().nth(1)
    }

    fn consume(&mut self, expected: char) -> bool {
        if self.peek() == Some(expected) {
            self.position += expected.len_utf8();
            true
        } else {
            false
        }
    }

    fn operand_list(
        &mut self,
        close: Option<char>,
        first_seeded: bool,
    ) -> Result<(), CompileError> {
        self.operand(close, first_seeded)?;
        while self.consume(',') {
            self.operand(close, false)?;
        }
        match close {
            Some(delimiter) if self.consume(delimiter) => Ok(()),
            None if self.peek().is_none() => Ok(()),
            _ => Err(CompileError::Syntax),
        }
    }

    fn operand(&mut self, close: Option<char>, seeded: bool) -> Result<(), CompileError> {
        if !seeded {
            self.value()?;
        }
        loop {
            match self.peek() {
                None if close.is_none() => return Ok(()),
                Some(',') | Some(')') => return Ok(()),
                None => return Err(CompileError::Syntax),
                _ => {}
            }
            if let Some((direction, count)) =
                self.names.shift(self.source, &mut self.position, 16)?
            {
                self.builder
                    .emit(Instruction::Shift(direction, count))
                    .map_err(|_| CompileError::Builder)?;
                continue;
            }
            let operator = self.operator()?;
            self.value()?;
            self.builder.emit_call(operator);
        }
    }

    fn value(&mut self) -> Result<(), CompileError> {
        let current = self.peek().ok_or(CompileError::Syntax)?;
        if current == '(' {
            self.position += 1;
            self.operand(Some(')'), false)?;
            if !self.consume(')') {
                return Err(CompileError::Syntax);
            }
            return Ok(());
        }
        if current == '\'' {
            return self.char_literal();
        }
        if current == '.' {
            return self.named_value();
        }
        if current == '$'
            && self
                .next_char()
                .is_some_and(|c| matches!(c, '0'..='9' | 'A'..='F'))
        {
            let (value, count) = cell::scan_hex(self.source[self.position + 1..].chars())
                .map_err(|_| CompileError::Syntax)?;
            self.position += count + 1;
            self.builder
                .emit(Instruction::PushConst(value as Cell))
                .map_err(|_| CompileError::Builder)?;
            return Ok(());
        }
        if current.is_ascii_digit()
            || (current == '-' && self.next_char().is_some_and(|c| c.is_ascii_digit()))
        {
            return self.literal();
        }
        if matches!(current, '[' | '~' | ')' | ',' | '=' | '"') {
            return Err(CompileError::Syntax);
        }
        if current == '@' {
            let selector = match self.next_char() {
                Some('H') => Some(ByteSelector::High),
                Some('L') => Some(ByteSelector::Low),
                _ => None,
            };
            if let Some(selector) = selector {
                self.position += 2;
                if !self.consume('(') {
                    return Err(CompileError::Syntax);
                }
                self.operand_list(Some(')'), false)?;
                self.builder
                    .emit(Instruction::ReadStorageByte(selector))
                    .map_err(|_| CompileError::Builder)?;
                return Ok(());
            }
        }
        if let Some((index, selector)) = self
            .next_char()
            .and_then(|next| register_byte(current, next))
        {
            self.position += 2;
            self.builder
                .emit(Instruction::ReadRegisterByte(index, selector))
                .map_err(|_| CompileError::Builder)?;
            return Ok(());
        }
        self.position += current.len_utf8();
        let role = if self.consume('(') {
            self.operand_list(Some(')'), false)?;
            SourceRole::AppliedRead
        } else {
            SourceRole::PrimaryRead
        };
        let id = self
            .machine
            .resolve(current, role)
            .ok_or(CompileError::UndefinedBinding)?;
        self.builder.emit_call(id);
        Ok(())
    }

    /// A `.NAME` reference resolves directly against the compile-local name
    /// table (ADR #618): an integer name is a plain value and must not be
    /// followed by `(`, while a byte-data name must be followed by exactly
    /// one parenthesized Cell expression and lowers to a byte read carrying
    /// only the private data ID. The name is read with maximal munch over
    /// the same characters the declaration scanner accepts, so a lowercase
    /// operator still ends the name.
    fn named_value(&mut self) -> Result<(), CompileError> {
        self.position += 1;
        let start = self.position;
        while self
            .peek()
            .is_some_and(|c| c.is_ascii_uppercase() || c.is_ascii_digit() || c == '_')
        {
            self.position += 1;
        }
        let name = &self.source[start..self.position];
        match self.names.lookup(name) {
            Some(NamedValue::Integer(value)) => {
                if self.peek() == Some('(') {
                    return Err(CompileError::Syntax);
                }
                self.builder
                    .emit(Instruction::PushConst(value))
                    .map_err(|_| CompileError::Builder)?;
                Ok(())
            }
            Some(NamedValue::ByteData(id)) => {
                if !self.consume('(') {
                    return Err(CompileError::Syntax);
                }
                self.operand(Some(')'), false)?;
                if !self.consume(')') {
                    return Err(CompileError::Syntax);
                }
                self.builder
                    .emit(Instruction::ReadStaticByte(id))
                    .map_err(|_| CompileError::Builder)?;
                Ok(())
            }
            None => Err(CompileError::Syntax),
        }
    }

    /// A character literal is exactly one printable ASCII byte other than
    /// `'` itself between single quotes, with no escape syntax (ADR #613).
    /// It lowers to the same `PushConst` as a decimal integer literal.
    fn char_literal(&mut self) -> Result<(), CompileError> {
        let payload = self.next_char().ok_or(CompileError::Syntax)?;
        if !payload.is_ascii() || !('\u{20}'..='\u{7e}').contains(&payload) || payload == '\'' {
            return Err(CompileError::Syntax);
        }
        if self.source.as_bytes().get(self.position + 2) != Some(&b'\'') {
            return Err(CompileError::Syntax);
        }
        self.position += 3;
        self.builder
            .emit(Instruction::PushConst(Cell::from(payload as u8)))
            .map_err(|_| CompileError::Builder)?;
        Ok(())
    }

    fn literal(&mut self) -> Result<(), CompileError> {
        let start = self.position;
        if self.peek() == Some('-') {
            self.position += 1;
        }
        while self.peek().is_some_and(|c| c.is_ascii_digit()) {
            self.position += 1;
        }
        let text = &self.source[start..self.position];
        let value: Cell = text.parse().map_err(|_| CompileError::Syntax)?;
        self.builder
            .emit(Instruction::PushConst(value))
            .map_err(|_| CompileError::Builder)?;
        Ok(())
    }

    fn operator(&mut self) -> Result<crate::executable::ExecutableId, CompileError> {
        let current = self.peek().ok_or(CompileError::Syntax)?;
        let next = self.next_char();
        let composite = match (current, next) {
            ('=', Some('=')) => Some(Primitive::Eq),
            ('!', Some('=')) => Some(Primitive::Ne),
            ('<', Some('=')) => Some(Primitive::Le),
            ('>', Some('=')) => Some(Primitive::Ge),
            _ => None,
        };
        if let Some(primitive) = composite {
            self.position += 2;
            return self
                .machine
                .builtin_id(primitive)
                .ok_or(CompileError::UndefinedBinding);
        }
        if matches!(current, '=' | '(' | ')' | '[' | '~' | '"' | ';') {
            return Err(CompileError::Syntax);
        }
        self.position += current.len_utf8();
        self.machine
            .resolve(current, SourceRole::BinaryOperator)
            .ok_or(CompileError::UndefinedBinding)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn instructions(machine: &Machine, source: &str) -> Vec<Instruction> {
        let mut builder = CodeBuilder::new();
        compile_rhs(source, machine, &NameTable::default(), &mut builder).unwrap();
        builder.finish().unwrap().into_instructions()
    }

    #[test]
    fn shift_lowers_only_the_evaluated_value_and_immediate_operations() {
        use crate::executable::ShiftDirection::{Left, Right};
        let mut machine = Machine::new();
        let custom = machine
            .publish_initial(
                'λ',
                SourceRole::BinaryOperator,
                CodeBuilder::new().finish().unwrap(),
            )
            .unwrap();
        assert_eq!(
            instructions(&machine, ":(42)>>4<<$Fλ1"),
            vec![
                Instruction::PushConst(42),
                Instruction::Call(machine.resolve(':', SourceRole::AppliedRead).unwrap()),
                Instruction::Shift(Right, 4),
                Instruction::Shift(Left, 15),
                Instruction::PushConst(1),
                Instruction::Call(custom),
                Instruction::Return,
            ]
        );
    }

    #[test]
    fn hex_literals_lower_to_existing_constants() {
        let machine = Machine::new();
        for (source, value) in [
            ("$0", 0),
            ("$A", 10),
            ("$00FF", 255),
            ("$7FFF", 32767),
            ("$8000", -32768),
            ("$ACE1", -21279),
            ("$CAFE", -13570),
            ("$FFFF", -1),
        ] {
            assert_eq!(
                instructions(&machine, source),
                vec![Instruction::PushConst(value), Instruction::Return]
            );
        }
    }

    #[test]
    fn operators_are_left_associative_and_grouping_changes_order() {
        let machine = Machine::new();
        let load_a = machine.resolve('A', SourceRole::PrimaryRead).unwrap();
        let load_b = machine.resolve('B', SourceRole::PrimaryRead).unwrap();
        let mul = machine.resolve('*', SourceRole::BinaryOperator).unwrap();
        let add = machine.resolve('+', SourceRole::BinaryOperator).unwrap();
        assert_eq!(
            instructions(&machine, "A+B*2"),
            vec![
                Instruction::Call(load_a),
                Instruction::Call(load_b),
                Instruction::Call(add),
                Instruction::PushConst(2),
                Instruction::Call(mul),
                Instruction::Return,
            ]
        );
        assert_eq!(
            instructions(&machine, "A+(B*2)"),
            vec![
                Instruction::Call(load_a),
                Instruction::Call(load_b),
                Instruction::PushConst(2),
                Instruction::Call(mul),
                Instruction::Call(add),
                Instruction::Return,
            ]
        );
    }

    #[test]
    fn roles_and_operand_lists_resolve_before_runtime() {
        let mut machine = Machine::new();
        let primary = machine
            .publish_initial(
                'a',
                SourceRole::PrimaryRead,
                CodeBuilder::new().finish().unwrap(),
            )
            .unwrap();
        let applied = machine
            .publish_initial(
                'a',
                SourceRole::AppliedRead,
                CodeBuilder::new().finish().unwrap(),
            )
            .unwrap();
        let load_b = machine.resolve('B', SourceRole::PrimaryRead).unwrap();
        assert_eq!(
            instructions(&machine, "a"),
            vec![Instruction::Call(primary), Instruction::Return]
        );
        assert_eq!(
            instructions(&machine, "a(B,2)"),
            vec![
                Instruction::Call(load_b),
                Instruction::PushConst(2),
                Instruction::Call(applied),
                Instruction::Return,
            ]
        );
        assert_eq!(
            instructions(&machine, "B,2"),
            vec![
                Instruction::Call(load_b),
                Instruction::PushConst(2),
                Instruction::Return,
            ]
        );
        let mut builder = CodeBuilder::new();
        assert_eq!(
            compile_rhs("a(B)(C)", &machine, &NameTable::default(), &mut builder),
            Err(CompileError::Syntax)
        );
    }

    #[test]
    fn composite_operators_and_seeded_stack_emit_only_resolved_calls() {
        let machine = Machine::new();
        let eq = machine.builtin_id(Primitive::Eq).unwrap();
        assert_eq!(
            instructions(&machine, "~==0"),
            vec![
                Instruction::PushConst(0),
                Instruction::Call(eq),
                Instruction::Return,
            ]
        );
        assert_eq!(instructions(&machine, "~"), vec![Instruction::Return]);
        for (source, expected) in [
            ("1!=2", Primitive::Ne),
            ("1<=2", Primitive::Le),
            ("1>=2", Primitive::Ge),
        ] {
            let code = instructions(&machine, source);
            assert_eq!(
                code[2],
                Instruction::Call(machine.builtin_id(expected).unwrap())
            );
        }
    }

    #[test]
    fn character_literals_lower_to_push_const() {
        let machine = Machine::new();
        for (source, expected) in [
            ("'A'", 65),
            ("'0'", 48),
            ("' '", 32),
            ("';'", 59),
            ("'\"'", 34),
            ("'.'", 46),
            ("'!'", 33),
            ("'='", 61),
            ("'['", 91),
            ("']'", 93),
            ("'('", 40),
            ("')'", 41),
            ("','", 44),
            ("'\\'", 92),
        ] {
            assert_eq!(
                instructions(&machine, source),
                vec![Instruction::PushConst(expected), Instruction::Return],
                "{source}"
            );
        }
        // A quoted parenthesis is a value, not grouping.
        assert_eq!(
            instructions(&machine, "('(')"),
            vec![Instruction::PushConst(40), Instruction::Return]
        );
        let add = machine.resolve('+', SourceRole::BinaryOperator).unwrap();
        assert_eq!(
            instructions(&machine, "'A'+1"),
            vec![
                Instruction::PushConst(65),
                Instruction::PushConst(1),
                Instruction::Call(add),
                Instruction::Return,
            ]
        );
    }

    #[test]
    fn malformed_character_literals_are_syntax_errors() {
        let machine = Machine::new();
        for source in ["'", "''", "'AB'", "'é'", "'A", "'\\n'", "'A\"", "1+'"] {
            let mut builder = CodeBuilder::new();
            assert_eq!(
                compile_rhs(source, &machine, &NameTable::default(), &mut builder),
                Err(CompileError::Syntax),
                "{source}"
            );
        }
    }

    #[test]
    fn bang_reads_entropy_and_coexists_with_not_equal() {
        let machine = Machine::new();
        let entropy = machine.builtin_id(Primitive::ReadEntropy).unwrap();
        assert_eq!(machine.resolve('!', SourceRole::PrimaryRead), Some(entropy));
        assert_eq!(machine.resolve('\'', SourceRole::PrimaryRead), None);
        let ne = machine.builtin_id(Primitive::Ne).unwrap();
        let eq = machine.builtin_id(Primitive::Eq).unwrap();
        assert_eq!(
            instructions(&machine, "!!=0"),
            vec![
                Instruction::Call(entropy),
                Instruction::PushConst(0),
                Instruction::Call(ne),
                Instruction::Return,
            ]
        );
        assert_eq!(
            instructions(&machine, "1!=!"),
            vec![
                Instruction::PushConst(1),
                Instruction::Call(entropy),
                Instruction::Call(ne),
                Instruction::Return,
            ]
        );
        let add = machine.resolve('+', SourceRole::BinaryOperator).unwrap();
        assert_eq!(
            instructions(&machine, "!+1"),
            vec![
                Instruction::Call(entropy),
                Instruction::PushConst(1),
                Instruction::Call(add),
                Instruction::Return,
            ]
        );
        assert_eq!(
            instructions(&machine, "1==!"),
            vec![
                Instruction::PushConst(1),
                Instruction::Call(entropy),
                Instruction::Call(eq),
                Instruction::Return,
            ]
        );
        // `!` has no applied-read or write role.
        let mut builder = CodeBuilder::new();
        assert!(compile_rhs("!(1)", &machine, &NameTable::default(), &mut builder).is_err());
    }

    #[test]
    fn failed_expression_preserves_diagnostics() {
        let machine = Machine::new();
        for (source, error) in [
            ("A+", CompileError::Syntax),
            ("A+z", CompileError::UndefinedBinding),
            ("A+(B+", CompileError::Syntax),
            ("A+@(B)(C)", CompileError::Syntax),
        ] {
            let mut parent = CodeBuilder::new();
            parent.emit(Instruction::PushConst(99)).unwrap();
            assert_eq!(
                compile_rhs(source, &machine, &NameTable::default(), &mut parent),
                Err(error)
            );
        }
    }
}
