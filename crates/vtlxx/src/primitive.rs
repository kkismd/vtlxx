use crate::{Cell, cell, executable::RuntimeError, machine::Machine};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum Primitive {
    LoadReg(usize),
    StoreReg(usize),
    LoadStorage,
    StoreStorage,
    LoadByte,
    StoreByte,
    Add,
    Sub,
    Mul,
    Div,
    Rem,
    BitAnd,
    BitOr,
    BitXor,
    Eq,
    Ne,
    Lt,
    Le,
    Gt,
    Ge,
    PrintNumber,
    PrintChar,
    ReadChar,
    TryReadChar,
    ReadEntropy,
}

impl Primitive {
    pub(crate) fn execute(self, machine: &mut Machine) -> Result<(), RuntimeError> {
        match self {
            Self::LoadReg(index) => {
                let value = machine.read_register(index)?;
                machine.value_stack.push(value);
            }
            Self::StoreReg(index) => {
                machine.validate_register(index)?;
                let value = *machine
                    .value_stack
                    .last()
                    .ok_or(RuntimeError::StackUnderflow)?;
                machine.registers[index] = value;
                machine.value_stack.pop();
            }
            Self::LoadStorage => {
                let index = *machine
                    .value_stack
                    .last()
                    .ok_or(RuntimeError::StackUnderflow)?;
                let value = machine.storage[index as u16 as usize];
                let last = machine.value_stack.len() - 1;
                machine.value_stack[last] = value;
            }
            Self::StoreStorage => {
                let len = machine.value_stack.len();
                if len < 2 {
                    return Err(RuntimeError::StackUnderflow);
                }
                let index = machine.value_stack[len - 2];
                let value = machine.value_stack[len - 1];
                machine.storage[index as u16 as usize] = value;
                machine.value_stack.truncate(len - 2);
            }
            Self::LoadByte => {
                let address = *machine
                    .value_stack
                    .last()
                    .ok_or(RuntimeError::StackUnderflow)?;
                let value = Cell::from(machine.read_byte(address));
                *machine.value_stack.last_mut().unwrap() = value;
            }
            Self::StoreByte => {
                let len = machine.value_stack.len();
                if len < 2 {
                    return Err(RuntimeError::StackUnderflow);
                }
                let address = machine.value_stack[len - 2];
                let value = machine.value_stack[len - 1] as u8;
                machine.write_byte(address, value);
                machine.value_stack.truncate(len - 2);
            }
            Self::Add => binary(machine, |lhs, rhs| Ok(cell::add(lhs, rhs)))?,
            Self::Sub => binary(machine, |lhs, rhs| Ok(cell::sub(lhs, rhs)))?,
            Self::Mul => binary(machine, |lhs, rhs| Ok(cell::mul(lhs, rhs)))?,
            Self::Div => binary(machine, cell::div)?,
            Self::Rem => binary(machine, cell::rem)?,
            Self::BitAnd => binary(machine, |lhs, rhs| Ok(cell::bit_and(lhs, rhs)))?,
            Self::BitOr => binary(machine, |lhs, rhs| Ok(cell::bit_or(lhs, rhs)))?,
            Self::BitXor => binary(machine, |lhs, rhs| Ok(cell::bit_xor(lhs, rhs)))?,
            Self::Eq => binary(machine, |lhs, rhs| Ok(cell::eq(lhs, rhs)))?,
            Self::Ne => binary(machine, |lhs, rhs| Ok(cell::ne(lhs, rhs)))?,
            Self::Lt => binary(machine, |lhs, rhs| Ok(cell::lt(lhs, rhs)))?,
            Self::Le => binary(machine, |lhs, rhs| Ok(cell::le(lhs, rhs)))?,
            Self::Gt => binary(machine, |lhs, rhs| Ok(cell::gt(lhs, rhs)))?,
            Self::Ge => binary(machine, |lhs, rhs| Ok(cell::ge(lhs, rhs)))?,
            Self::PrintNumber => {
                let value = *machine
                    .value_stack
                    .last()
                    .ok_or(RuntimeError::StackUnderflow)?;
                machine.emit(value.to_string().as_bytes())?;
                machine.value_stack.pop();
            }
            Self::ReadChar => {
                let value = machine.read_char()?;
                machine.value_stack.push(value);
            }
            Self::TryReadChar => {
                let value = machine.try_read_char()?;
                machine.value_stack.push(value);
            }
            Self::ReadEntropy => {
                machine.read_entropy()?;
            }
            Self::PrintChar => {
                let value = *machine
                    .value_stack
                    .last()
                    .ok_or(RuntimeError::StackUnderflow)?;
                machine.emit(&[value as u8])?;
                machine.value_stack.pop();
            }
        }
        Ok(())
    }
}

fn binary(
    machine: &mut Machine,
    operation: impl FnOnce(Cell, Cell) -> Result<Cell, RuntimeError>,
) -> Result<(), RuntimeError> {
    let len = machine.value_stack.len();
    if len < 2 {
        return Err(RuntimeError::StackUnderflow);
    }
    let lhs = machine.value_stack[len - 2];
    let rhs = machine.value_stack[len - 1];
    let result = operation(lhs, rhs)?;
    machine.value_stack.truncate(len - 2);
    machine.value_stack.push(result);
    Ok(())
}

#[cfg(test)]
mod tests {
    #[test]
    fn byte_memory_addresses_values_and_atomic_underflow() {
        use super::*;
        let mut machine = Machine::new();
        for address in [0, 255, 256, 32767, -32768, -1] {
            assert_eq!(machine.read_byte(address), 0);
            for value in [0, 127, 128, 255, 256, -1, 511] {
                machine.push(42);
                machine.push(address);
                machine.push(value);
                Primitive::StoreByte.execute(&mut machine).unwrap();
                assert_eq!(machine.stack(), &[42]);
                machine.push(address);
                Primitive::LoadByte.execute(&mut machine).unwrap();
                assert_eq!(machine.pop(), Some(i16::from(value as u8)));
                assert_eq!(machine.pop(), Some(42));
            }
        }
        machine.write_byte(100, 17);
        machine.push(101);
        machine.push(128);
        Primitive::StoreByte.execute(&mut machine).unwrap();
        assert_eq!(machine.read_byte(100), 17);
        assert_eq!(machine.read_byte(102), 0);
        assert_eq!(machine.storage(101), 0);
        machine.push(101);
        machine.push(999);
        Primitive::StoreStorage.execute(&mut machine).unwrap();
        assert_eq!(machine.read_byte(101), 128);
        let before: Vec<_> = (0..=u16::MAX)
            .map(|a| machine.read_byte(a as i16))
            .collect();
        for stack in [&[][..], &[101][..]] {
            machine.value_stack = stack.to_vec();
            assert_eq!(
                Primitive::StoreByte.execute(&mut machine),
                Err(RuntimeError::StackUnderflow)
            );
            assert_eq!(machine.stack(), stack);
            assert!(
                before
                    .iter()
                    .enumerate()
                    .all(|(a, &v)| machine.read_byte(a as i16) == v)
            );
        }
        machine.value_stack.clear();
        assert_eq!(
            Primitive::LoadByte.execute(&mut machine),
            Err(RuntimeError::StackUnderflow)
        );
        assert!(machine.stack().is_empty());
        assert!(
            before
                .iter()
                .enumerate()
                .all(|(a, &v)| machine.read_byte(a as i16) == v)
        );
        assert_eq!(Machine::new().read_byte(101), 0);
    }

    #[test]
    fn output_failures_preserve_operand_and_successful_prefix() {
        use std::{
            cell::RefCell,
            io::{self, Write},
            rc::Rc,
        };
        struct Sink {
            bytes: Rc<RefCell<Vec<u8>>>,
            limit: usize,
            fail_flush: bool,
        }
        impl Write for Sink {
            fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
                let n = bytes
                    .len()
                    .min(self.limit.saturating_sub(self.bytes.borrow().len()));
                if n == 0 {
                    return Err(io::ErrorKind::BrokenPipe.into());
                }
                self.bytes.borrow_mut().extend_from_slice(&bytes[..n]);
                Ok(n)
            }
            fn flush(&mut self) -> io::Result<()> {
                if self.fail_flush {
                    Err(io::ErrorKind::BrokenPipe.into())
                } else {
                    Ok(())
                }
            }
        }
        for (limit, fail_flush, expected) in [(2, false, &b"12"[..]), (10, true, &b"123"[..])] {
            let bytes = Rc::new(RefCell::new(Vec::new()));
            let mut machine = super::Machine::new();
            machine.set_output(Sink {
                bytes: bytes.clone(),
                limit,
                fail_flush,
            });
            machine.push(123);
            assert_eq!(
                super::Primitive::PrintNumber.execute(&mut machine),
                Err(super::RuntimeError::OutputError)
            );
            assert_eq!(machine.stack(), &[123]);
            assert_eq!(machine.output(), expected);
            assert_eq!(&*bytes.borrow(), expected);
        }
    }
    use super::*;

    #[test]
    fn bitwise_stack_effect_and_underflow() {
        for (primitive, result) in [
            (Primitive::BitAnd, 0),
            (Primitive::BitOr, -1),
            (Primitive::BitXor, -1),
        ] {
            for stack in [&[][..], &[42][..]] {
                let mut machine = Machine::new();
                for &value in stack {
                    machine.push(value);
                }
                assert_eq!(
                    primitive.execute(&mut machine),
                    Err(RuntimeError::StackUnderflow)
                );
                assert_eq!(machine.stack(), stack);
            }
            let mut machine = Machine::new();
            for value in [42, 255, -256] {
                machine.push(value);
            }
            primitive.execute(&mut machine).unwrap();
            assert_eq!(machine.stack(), &[42, result]);
        }
    }

    #[test]
    fn read_preserves_stack_on_success_eof_and_error() {
        struct Broken;
        impl std::io::Read for Broken {
            fn read(&mut self, _: &mut [u8]) -> std::io::Result<usize> {
                Err(std::io::Error::other("failure"))
            }
        }
        let mut machine = Machine::new();
        machine.push(42);
        machine.set_input(std::io::Cursor::new(vec![0, 255]));
        Primitive::ReadChar.execute(&mut machine).unwrap();
        assert_eq!(machine.stack(), &[42, 255]);
        Primitive::ReadChar.execute(&mut machine).unwrap();
        assert_eq!(machine.stack(), &[42, 255, -1]);
        machine.set_input(Broken);
        assert_eq!(
            Primitive::ReadChar.execute(&mut machine),
            Err(RuntimeError::InputError)
        );
        assert_eq!(machine.stack(), &[42, 255, -1]);
    }

    #[test]
    fn nonblocking_input_failure_preserves_stack() {
        struct Broken;
        impl crate::machine::RuntimeInput for Broken {
            fn read_event(
                &mut self,
                mode: crate::machine::ReadMode,
            ) -> std::io::Result<crate::machine::InputEvent> {
                assert_eq!(mode, crate::machine::ReadMode::Try);
                Err(std::io::Error::other("failure"))
            }
        }
        let mut machine = Machine::new();
        machine.push(12);
        machine.set_runtime_input(Broken);
        assert_eq!(
            Primitive::TryReadChar.execute(&mut machine),
            Err(RuntimeError::InputError)
        );
        assert_eq!(machine.stack(), &[12]);
    }

    #[test]
    fn register_and_storage_stack_effects() {
        let mut machine = Machine::new();
        machine.push(41);
        Primitive::StoreReg(0).execute(&mut machine).unwrap();
        assert_eq!(machine.stack(), &[]);
        Primitive::LoadReg(0).execute(&mut machine).unwrap();
        assert_eq!(machine.stack(), &[41]);

        machine.push(-1);
        machine.push(77);
        Primitive::StoreStorage.execute(&mut machine).unwrap();
        assert_eq!(machine.storage(0xffff), 77);

        machine.push(-1);
        Primitive::LoadStorage.execute(&mut machine).unwrap();
        assert_eq!(machine.pop(), Some(77));
    }

    #[test]
    fn storage_uses_raw_bits_for_negative_cell_addresses() {
        let mut machine = Machine::new();
        machine.push(Cell::MIN);
        machine.push(123);
        Primitive::StoreStorage.execute(&mut machine).unwrap();

        assert_eq!(machine.storage(0x8000), 123);
        assert_eq!(machine.storage(0), 0);
        machine.push(Cell::MIN);
        Primitive::LoadStorage.execute(&mut machine).unwrap();
        assert_eq!(machine.pop(), Some(123));
    }

    #[test]
    fn failing_binary_primitive_preserves_operands() {
        let mut machine = Machine::new();
        machine.push(7);
        machine.push(0);
        assert_eq!(
            Primitive::Div.execute(&mut machine),
            Err(RuntimeError::DivisionByZero)
        );
        assert_eq!(machine.stack(), &[7, 0]);
    }

    #[test]
    fn underflow_does_not_partially_mutate() {
        let mut machine = Machine::new();
        machine.push(9);
        assert_eq!(
            Primitive::Add.execute(&mut machine),
            Err(RuntimeError::StackUnderflow)
        );
        assert_eq!(machine.stack(), &[9]);
    }

    #[test]
    fn output_primitives_consume_only_on_success() {
        let mut machine = Machine::new();
        machine.push(-12);
        Primitive::PrintNumber.execute(&mut machine).unwrap();
        machine.push(10);
        Primitive::PrintChar.execute(&mut machine).unwrap();
        assert_eq!(machine.output(), b"-12\n");
        assert!(machine.stack().is_empty());
    }
}
