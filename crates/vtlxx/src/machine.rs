use std::{
    collections::HashMap,
    io::{self, Read, Write},
};

use crate::{
    Cell,
    binding::{BindingError, Bindings, SourceRole},
    builder::CompletedBody,
    executable::{
        ByteAlu, ByteComparison, ByteCondition, ByteInstruction, ByteOperand, ByteSelector,
        ByteWaitCondition, Executable, ExecutableBody, ExecutableId, Instruction, PureByte,
        RuntimeError, ShiftDirection, StaticDataId,
    },
    primitive::Primitive,
    source::{SourceError, compile_source},
};

const REGISTER_COUNT: usize = 26;
const STORAGE_SIZE: usize = 1 << 16;

/// Whether runtime input should wait for a byte or make one immediate attempt.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ReadMode {
    Wait,
    Try,
}

/// The result of one runtime input operation.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum InputEvent {
    Byte(u8),
    NotReady,
    Eof,
}

/// A single runtime input session shared by waiting and non-blocking reads.
///
/// `Wait` must return a byte or EOF, waiting inside the provider as needed.
/// `Try` performs one non-blocking attempt and may return `NotReady`.
pub trait RuntimeInput {
    fn read_event(&mut self, mode: ReadMode) -> io::Result<InputEvent>;
}

struct ReadInput<R>(R);

impl<R: Read> RuntimeInput for ReadInput<R> {
    fn read_event(&mut self, mode: ReadMode) -> io::Result<InputEvent> {
        if mode == ReadMode::Try {
            return Err(io::Error::new(
                io::ErrorKind::Unsupported,
                "blocking Read cannot provide non-blocking input",
            ));
        }
        let mut byte = [0];
        loop {
            match self.0.read(&mut byte) {
                Ok(0) => return Ok(InputEvent::Eof),
                Ok(_) => return Ok(InputEvent::Byte(byte[0])),
                Err(error) if error.kind() == io::ErrorKind::Interrupted => continue,
                Err(error) => return Err(error),
            }
        }
    }
}

struct EmptyInput;

impl RuntimeInput for EmptyInput {
    fn read_event(&mut self, _: ReadMode) -> io::Result<InputEvent> {
        Ok(InputEvent::Eof)
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct Continuation {
    executable: ExecutableId,
    instruction: usize,
}

pub struct Machine {
    pub(crate) registers: [Cell; REGISTER_COUNT],
    pub(crate) storage: Box<[Cell; STORAGE_SIZE]>,
    memory: Box<[u8; STORAGE_SIZE]>,
    pub(crate) value_stack: Vec<Cell>,
    executables: Vec<Executable>,
    static_data: Vec<Box<[u8]>>,
    bindings: Bindings,
    long_writes: HashMap<String, ExecutableId>,
    builtins: Vec<(Primitive, ExecutableId)>,
    pub(crate) output: Vec<u8>,
    input: Box<dyn RuntimeInput>,
    input_eof: bool,
    entropy_source: Box<dyn FnMut() -> io::Result<Cell>>,
    entropy_state: Option<u16>,
    output_sink: Option<Box<dyn Write>>,
}

impl Default for Machine {
    fn default() -> Self {
        Self::new()
    }
}

impl Machine {
    pub fn execute_source(mut self, source: &str) -> Result<Self, SourceError> {
        let entries = compile_source(&mut self, source).map_err(SourceError::Compile)?;
        for entry in entries {
            self.execute_completed(entry)
                .map_err(SourceError::Runtime)?;
        }
        Ok(self)
    }

    pub fn new() -> Self {
        let mut machine = Self {
            registers: [0; REGISTER_COUNT],
            storage: Box::new([0; STORAGE_SIZE]),
            memory: Box::new([0; STORAGE_SIZE]),
            value_stack: Vec::new(),
            executables: Vec::new(),
            static_data: Vec::new(),
            bindings: Bindings::default(),
            long_writes: HashMap::new(),
            builtins: Vec::new(),
            output: Vec::new(),
            input: Box::new(EmptyInput),
            input_eof: true,
            entropy_source: Box::new(default_entropy),
            entropy_state: None,
            output_sink: None,
        };
        machine.seed_builtins();
        machine
    }

    /// Replace the runtime input stream for this machine session.
    pub fn set_input(&mut self, input: impl Read + 'static) {
        self.input = Box::new(ReadInput(input));
        self.input_eof = false;
    }

    /// Replace the shared runtime input session with a provider for both modes.
    pub fn set_runtime_input(&mut self, input: impl RuntimeInput + 'static) {
        self.input = Box::new(input);
        self.input_eof = false;
    }

    /// Replace the source used to initialize this machine's `!` sequence.
    /// It is called only when the first runtime evaluation needs a seed.
    pub fn set_entropy_source(&mut self, source: impl FnMut() -> io::Result<Cell> + 'static) {
        self.entropy_source = Box::new(source);
    }

    pub(crate) fn read_entropy(&mut self) -> Result<(), RuntimeError> {
        let state = match self.entropy_state {
            Some(state) => state,
            None => {
                let seed = (self.entropy_source)().map_err(|_| RuntimeError::EntropyError)? as u16;
                if seed == 0 { 0xACE1 } else { seed }
            }
        };
        let state = xorshift16(state);
        self.value_stack.push((state >> 1) as Cell);
        self.entropy_state = Some(state);
        Ok(())
    }

    /// Send runtime output to a sink as well as retaining it in the output buffer.
    pub fn set_output(&mut self, output: impl Write + 'static) {
        self.output_sink = Some(Box::new(output));
    }

    pub(crate) fn emit(&mut self, mut bytes: &[u8]) -> Result<(), RuntimeError> {
        if let Some(sink) = &mut self.output_sink {
            while !bytes.is_empty() {
                match sink.write(bytes) {
                    Ok(0) => return Err(RuntimeError::OutputError),
                    Ok(n) => {
                        self.output.extend_from_slice(&bytes[..n]);
                        bytes = &bytes[n..];
                    }
                    Err(e) if e.kind() == io::ErrorKind::Interrupted => continue,
                    Err(_) => return Err(RuntimeError::OutputError),
                }
            }
            sink.flush().map_err(|_| RuntimeError::OutputError)?;
        } else {
            self.output.extend_from_slice(bytes);
        }
        Ok(())
    }

    pub(crate) fn read_char(&mut self) -> Result<Cell, RuntimeError> {
        if self.input_eof {
            return Ok(-1);
        }
        loop {
            match self
                .input
                .read_event(ReadMode::Wait)
                .map_err(|_| RuntimeError::InputError)?
            {
                InputEvent::Eof => {
                    self.input_eof = true;
                    return Ok(-1);
                }
                InputEvent::Byte(byte) if byte != 0 => return Ok(byte as Cell),
                InputEvent::Byte(_) => {}
                InputEvent::NotReady => return Err(RuntimeError::InputError),
            }
        }
    }

    pub(crate) fn try_read_char(&mut self) -> Result<Cell, RuntimeError> {
        if self.input_eof {
            return Ok(-1);
        }
        match self
            .input
            .read_event(ReadMode::Try)
            .map_err(|_| RuntimeError::InputError)?
        {
            InputEvent::Byte(byte) => Ok(byte as Cell),
            InputEvent::NotReady => Ok(0),
            InputEvent::Eof => {
                self.input_eof = true;
                Ok(-1)
            }
        }
    }

    pub fn push(&mut self, value: Cell) {
        self.value_stack.push(value);
    }

    pub fn pop(&mut self) -> Option<Cell> {
        self.value_stack.pop()
    }

    pub fn register(&self, index: usize) -> Option<Cell> {
        self.registers.get(index).copied()
    }

    pub fn storage(&self, address: u16) -> Cell {
        self.storage[address as usize]
    }

    pub fn stack(&self) -> &[Cell] {
        &self.value_stack
    }

    pub fn output(&self) -> &[u8] {
        &self.output
    }

    pub fn clear_output(&mut self) {
        self.output.clear();
    }

    pub(crate) fn validate_register(&self, index: usize) -> Result<(), RuntimeError> {
        if index < REGISTER_COUNT {
            Ok(())
        } else {
            Err(RuntimeError::InvalidRegister)
        }
    }

    pub(crate) fn read_register(&self, index: usize) -> Result<Cell, RuntimeError> {
        self.validate_register(index)?;
        Ok(self.registers[index])
    }

    fn install_body(&mut self, body: ExecutableBody) -> ExecutableId {
        let id = ExecutableId(self.executables.len());
        self.executables.push(Executable { body });
        id
    }

    pub(crate) fn install_completed(&mut self, body: CompletedBody) -> ExecutableId {
        self.install_body(body.into_body())
    }

    /// Take ownership of one fully validated static byte body and return its
    /// private ID. Bodies are immutable and never removed, so an ID embedded
    /// in a completed body keeps reading the same bytes even when a later
    /// source redefines the same source name (ADR #618).
    pub(crate) fn install_static_data(&mut self, bytes: Vec<u8>) -> StaticDataId {
        let id = StaticDataId(self.static_data.len());
        self.static_data.push(bytes.into_boxed_slice());
        id
    }

    /// Execute one static byte read: `( index -- value )`. The index Cell is
    /// replaced by the unsigned byte only when `0 <= index < len`; any other
    /// index (including every index into an empty body) is a bounds error
    /// that leaves the stack, including the index, unchanged.
    pub(crate) fn read_static_data(&mut self, id: StaticDataId) -> Result<(), RuntimeError> {
        let index = *self
            .value_stack
            .last()
            .ok_or(RuntimeError::StackUnderflow)?;
        let byte = self.static_byte(id, index)?;
        *self.value_stack.last_mut().expect("index was read above") = Cell::from(byte);
        Ok(())
    }

    fn static_byte(&self, id: StaticDataId, index: Cell) -> Result<u8, RuntimeError> {
        let data = self
            .static_data
            .get(id.0)
            .ok_or(RuntimeError::InvalidExecutable)?;
        let offset = usize::try_from(index).map_err(|_| RuntimeError::StaticDataOutOfBounds)?;
        data.get(offset)
            .copied()
            .ok_or(RuntimeError::StaticDataOutOfBounds)
    }

    pub(crate) fn resolve(&self, identity: char, role: SourceRole) -> Option<ExecutableId> {
        self.bindings.resolve(identity, role)
    }

    pub(crate) fn resolve_write(&self, name: &str) -> Option<ExecutableId> {
        if name.chars().count() == 1 {
            self.resolve(name.chars().next().unwrap(), SourceRole::Write)
        } else {
            self.long_writes.get(name).copied()
        }
    }

    pub(crate) fn publish_write(
        &mut self,
        name: &str,
        body: CompletedBody,
    ) -> Result<ExecutableId, BindingError> {
        if name.len() == 1 {
            return self.publish_initial(name.as_bytes()[0] as char, SourceRole::Write, body);
        }
        if self.long_writes.contains_key(name) {
            return Err(BindingError::AlreadyBound);
        }
        let id = self.install_completed(body);
        self.long_writes.insert(name.to_owned(), id);
        Ok(id)
    }

    pub(crate) fn builtin_id(&self, primitive: Primitive) -> Option<ExecutableId> {
        self.builtins
            .iter()
            .find(|(candidate, _)| *candidate == primitive)
            .map(|(_, id)| *id)
    }

    pub(crate) fn read_byte(&self, address: Cell) -> u8 {
        self.memory[address as u16 as usize]
    }

    pub(crate) fn write_byte(&mut self, address: Cell, value: u8) {
        self.memory[address as u16 as usize] = value;
    }

    pub(crate) fn publish_initial(
        &mut self,
        identity: char,
        role: SourceRole,
        body: CompletedBody,
    ) -> Result<ExecutableId, BindingError> {
        if self.resolve(identity, role).is_some() {
            return Err(BindingError::AlreadyBound);
        }
        let id = self.install_completed(body);
        self.bindings.bind_initial(identity, role, id)?;
        Ok(id)
    }

    fn seed(&mut self, primitive: Primitive, binding: Option<(char, SourceRole)>) {
        let id = self.install_body(ExecutableBody::Primitive(primitive));
        self.builtins.push((primitive, id));
        if let Some((identity, role)) = binding {
            self.bindings
                .bind_initial(identity, role, id)
                .expect("unique built-in binding");
        }
    }

    fn seed_builtins(&mut self) {
        for index in 0..REGISTER_COUNT {
            let identity = char::from(b'A' + index as u8);
            self.seed(
                Primitive::LoadReg(index),
                Some((identity, SourceRole::PrimaryRead)),
            );
            self.seed(
                Primitive::StoreReg(index),
                Some((identity, SourceRole::Write)),
            );
        }
        for (primitive, binding) in [
            (Primitive::LoadStorage, Some(('@', SourceRole::AppliedRead))),
            (Primitive::StoreStorage, Some(('@', SourceRole::Write))),
            (Primitive::LoadByte, Some((':', SourceRole::AppliedRead))),
            (Primitive::StoreByte, Some((':', SourceRole::Write))),
            (Primitive::PrintNumber, Some(('?', SourceRole::Write))),
            (Primitive::ReadChar, Some(('$', SourceRole::PrimaryRead))),
            (Primitive::TryReadChar, Some(('`', SourceRole::PrimaryRead))),
            (Primitive::ReadEntropy, Some(('!', SourceRole::PrimaryRead))),
            (Primitive::PrintChar, Some(('$', SourceRole::Write))),
            (Primitive::Add, Some(('+', SourceRole::BinaryOperator))),
            (Primitive::Sub, Some(('-', SourceRole::BinaryOperator))),
            (Primitive::Mul, Some(('*', SourceRole::BinaryOperator))),
            (Primitive::Div, Some(('/', SourceRole::BinaryOperator))),
            (Primitive::Rem, Some(('%', SourceRole::BinaryOperator))),
            (Primitive::BitAnd, Some(('&', SourceRole::BinaryOperator))),
            (Primitive::BitOr, Some(('|', SourceRole::BinaryOperator))),
            (Primitive::BitXor, Some(('^', SourceRole::BinaryOperator))),
            (Primitive::Lt, Some(('<', SourceRole::BinaryOperator))),
            (Primitive::Gt, Some(('>', SourceRole::BinaryOperator))),
            (Primitive::Eq, None),
            (Primitive::Ne, None),
            (Primitive::Le, None),
            (Primitive::Ge, None),
        ] {
            self.seed(primitive, binding);
        }
    }

    #[cfg(test)]
    fn install(&mut self, body: ExecutableBody) -> ExecutableId {
        self.install_body(body)
    }

    #[cfg(test)]
    fn execute(&mut self, entry: ExecutableId) -> Result<(), RuntimeError> {
        self.execute_completed(entry)
    }

    fn execute_bytes(&mut self, code: Vec<ByteInstruction>) -> Result<(), RuntimeError> {
        let mut value = 0u8;
        for operation in code {
            match operation {
                ByteInstruction::Load(operand) => value = self.byte_operand(operand),
                ByteInstruction::LoadStatic(id, index) => {
                    value = self.static_byte(id, Cell::from(self.pure_byte(index)))?;
                }
                ByteInstruction::LoadStorage(plane, index) => {
                    let bytes = self.storage[usize::from(self.pure_byte(index))].to_le_bytes();
                    value = bytes[usize::from(plane == ByteSelector::High)];
                }
                ByteInstruction::LoadIndexed(base, index) => {
                    let offset = self.registers[index] as u16 as u8;
                    let address = base.wrapping_add(u16::from(offset)) as Cell;
                    value = self.read_byte(address);
                }
                ByteInstruction::Wait(address, mask, condition) => {
                    value = wait_for_byte(mask, condition, || self.read_byte(address as Cell));
                }
                ByteInstruction::Alu(op, operand) => {
                    let rhs = self.byte_operand(operand);
                    value = match op {
                        ByteAlu::And => value & rhs,
                        ByteAlu::Or => value | rhs,
                        ByteAlu::Xor => value ^ rhs,
                        ByteAlu::Add => value.wrapping_add(rhs),
                        ByteAlu::Sub => value.wrapping_sub(rhs),
                    };
                }
                ByteInstruction::Shift(direction, count) => {
                    value = match direction {
                        ShiftDirection::Left => value << count,
                        ShiftDirection::Right => value >> count,
                    };
                }
                ByteInstruction::Store(address) => self.write_byte(address as Cell, value),
                ByteInstruction::StoreIndexed(base, index) => {
                    let offset = self.registers[index] as u16 as u8;
                    let address = base.wrapping_add(u16::from(offset)) as Cell;
                    self.write_byte(address, value);
                }
                ByteInstruction::StoreCell(index, selector) => {
                    let [mut lo, mut hi] = self.registers[index].to_le_bytes();
                    match selector {
                        ByteSelector::Low => lo = value,
                        ByteSelector::High => hi = value,
                    }
                    self.registers[index] = Cell::from_le_bytes([lo, hi]);
                }
            }
        }
        Ok(())
    }

    pub(crate) fn execute_completed(&mut self, entry: ExecutableId) -> Result<(), RuntimeError> {
        let mut current = entry;
        let mut instruction = 0usize;
        let mut call_stack: Vec<Continuation> = Vec::new();

        loop {
            let body = self
                .executables
                .get(current.0)
                .map(|executable| &executable.body)
                .ok_or(RuntimeError::InvalidExecutable)?;

            match body {
                ExecutableBody::ByteCompiled(code) => {
                    self.execute_bytes(code.clone())?;
                    match call_stack.pop() {
                        Some(continuation) => {
                            current = continuation.executable;
                            instruction = continuation.instruction;
                        }
                        None => return Ok(()),
                    }
                }
                ExecutableBody::Primitive(primitive) => {
                    primitive.execute(self)?;
                    match call_stack.pop() {
                        Some(continuation) => {
                            current = continuation.executable;
                            instruction = continuation.instruction;
                        }
                        None => return Ok(()),
                    }
                }
                ExecutableBody::Compiled(code) => {
                    let next = code
                        .get(instruction)
                        .cloned()
                        .ok_or(RuntimeError::MissingReturn)?;
                    match next {
                        Instruction::PushConst(value) => {
                            self.value_stack.push(value);
                            instruction += 1;
                        }
                        Instruction::Shift(direction, count) => {
                            let top = self
                                .value_stack
                                .last_mut()
                                .ok_or(RuntimeError::StackUnderflow)?;
                            let bits = *top as u16;
                            *top = match direction {
                                ShiftDirection::Left => bits << count,
                                ShiftDirection::Right => bits >> count,
                            } as Cell;
                            instruction += 1;
                        }
                        Instruction::ReadRegisterByte(index, selector) => {
                            let raw = self.read_register(index)? as u16;
                            let byte = match selector {
                                ByteSelector::High => (raw >> 8) as u8,
                                ByteSelector::Low => raw as u8,
                            };
                            self.value_stack.push(Cell::from(byte));
                            instruction += 1;
                        }
                        Instruction::ByteAssignment(code) => {
                            self.execute_bytes(code)?;
                            instruction += 1;
                        }
                        Instruction::ReadStorageByte(selector) => {
                            let index = *self
                                .value_stack
                                .last()
                                .ok_or(RuntimeError::StackUnderflow)?
                                as u16 as usize;
                            let raw = self.storage[index] as u16;
                            let byte = match selector {
                                ByteSelector::High => (raw >> 8) as u8,
                                ByteSelector::Low => raw as u8,
                            };
                            *self.value_stack.last_mut().unwrap() = Cell::from(byte);
                            instruction += 1;
                        }
                        Instruction::StoreStorageByte(plane, index, value) => {
                            let index = usize::from(self.pure_byte(index));
                            let value = self.pure_byte(value);
                            let mut bytes = self.storage[index].to_le_bytes();
                            bytes[usize::from(plane == ByteSelector::High)] = value;
                            self.storage[index] = Cell::from_le_bytes(bytes);
                            instruction += 1;
                        }
                        Instruction::ReadStaticByte(id) => {
                            self.read_static_data(id)?;
                            instruction += 1;
                        }
                        Instruction::Call(target) => {
                            if self.executables.get(target.0).is_none() {
                                return Err(RuntimeError::InvalidExecutable);
                            }
                            call_stack.push(Continuation {
                                executable: current,
                                instruction: instruction + 1,
                            });
                            current = target;
                            instruction = 0;
                        }
                        Instruction::Jump(target) => {
                            validate_target(code, target)?;
                            instruction = target;
                        }
                        Instruction::JumpIfZero(target) => {
                            validate_target(code, target)?;
                            let condition = *self
                                .value_stack
                                .last()
                                .ok_or(RuntimeError::StackUnderflow)?;
                            self.value_stack.pop();
                            if condition == 0 {
                                instruction = target;
                            } else {
                                instruction += 1;
                            }
                        }
                        Instruction::JumpIfByteFalse(condition, target) => {
                            validate_target(code, target)?;
                            instruction = if self.byte_condition(condition)? {
                                instruction + 1
                            } else {
                                target
                            };
                        }
                        Instruction::Return => match call_stack.pop() {
                            Some(continuation) => {
                                current = continuation.executable;
                                instruction = continuation.instruction;
                            }
                            None => return Ok(()),
                        },
                    }
                }
            }
        }
    }

    fn byte_condition(&self, condition: ByteCondition) -> Result<bool, RuntimeError> {
        let read = |(index, selector)| -> Result<u8, RuntimeError> {
            let raw = self.read_register(index)? as u16;
            Ok(match selector {
                ByteSelector::Low => raw as u8,
                ByteSelector::High => (raw >> 8) as u8,
            })
        };
        let left = read(condition.left)?;
        let Some((op, right)) = condition.comparison else {
            return Ok(left != 0);
        };
        let right = match right {
            PureByte::Immediate(value) => value,
            PureByte::Cell(i, s) => read((i, s))?,
        };
        Ok(match op {
            ByteComparison::Eq => left == right,
            ByteComparison::Ne => left != right,
            ByteComparison::Lt => left < right,
            ByteComparison::Le => left <= right,
            ByteComparison::Gt => left > right,
            ByteComparison::Ge => left >= right,
        })
    }

    fn pure_byte(&self, operand: PureByte) -> u8 {
        match operand {
            PureByte::Immediate(value) => value,
            PureByte::Cell(index, selector) => {
                self.byte_operand(ByteOperand::Cell(index, selector))
            }
        }
    }

    fn byte_operand(&self, operand: ByteOperand) -> u8 {
        match operand {
            ByteOperand::Immediate(value) => value,
            ByteOperand::Memory(address) => self.read_byte(address as Cell),
            ByteOperand::Cell(index, selector) => {
                let raw = self.registers[index] as u16;
                match selector {
                    ByteSelector::High => (raw >> 8) as u8,
                    ByteSelector::Low => raw as u8,
                }
            }
        }
    }
}

fn xorshift16(mut state: u16) -> u16 {
    state ^= state.wrapping_shl(7);
    state ^= state >> 9;
    state ^= state.wrapping_shl(8);
    state
}

fn default_entropy() -> io::Result<Cell> {
    let mut bytes = [0_u8; 2];
    getrandom::fill(&mut bytes).map_err(|error| io::Error::other(error.to_string()))?;
    Ok(i16::from_le_bytes(bytes))
}

fn validate_target(code: &[Instruction], target: usize) -> Result<(), RuntimeError> {
    if target < code.len() {
        Ok(())
    } else {
        Err(RuntimeError::InvalidInstructionTarget)
    }
}

fn wait_for_byte(
    mask: std::num::NonZeroU8,
    condition: ByteWaitCondition,
    mut read: impl FnMut() -> u8,
) -> u8 {
    loop {
        let raw = read();
        if (raw & mask.get() != 0) == (condition == ByteWaitCondition::AnySet) {
            return raw;
        }
    }
}

#[cfg(test)]
mod tests {
    #[test]
    fn storage_byte_reads_reject_missing_stack_values() {
        use super::*;
        let mut machine = Machine::new();
        for operation in [
            Instruction::ReadStorageByte(ByteSelector::High),
            Instruction::ReadStorageByte(ByteSelector::Low),
        ] {
            let mut builder = CodeBuilder::new();
            builder.emit(operation).unwrap();
            let id = machine.install_completed(builder.finish().unwrap());
            assert_eq!(machine.execute(id), Err(RuntimeError::StackUnderflow));
        }
    }
    #[test]
    fn register_byte_read_validates_without_disturbing_prefix() {
        use super::*;
        let mut machine = Machine::new();
        machine.value_stack.push(42);
        let mut builder = CodeBuilder::new();
        builder
            .emit(Instruction::ReadRegisterByte(26, ByteSelector::High))
            .unwrap();
        let id = machine.install_completed(builder.finish().unwrap());
        assert_eq!(machine.execute(id), Err(RuntimeError::InvalidRegister));
        assert_eq!(machine.stack(), &[42]);
    }
    #[test]
    fn wait_reads_until_first_match_and_retains_raw_byte() {
        use super::{ByteWaitCondition, wait_for_byte};
        use std::num::NonZeroU8;
        for (condition, readings, expected, count) in [
            (ByteWaitCondition::AnySet, vec![0x80, 0x81, 0xff], 0x81, 2),
            (ByteWaitCondition::Clear, vec![0xc0, 0x41, 0x80, 0], 0x80, 3),
            (ByteWaitCondition::AnySet, vec![0x41, 0xff], 0x41, 1),
        ] {
            let mut iter = readings.into_iter();
            let mut reads = 0;
            let raw = wait_for_byte(NonZeroU8::new(0x41).unwrap(), condition, || {
                reads += 1;
                iter.next().expect("unexpected extra read")
            });
            assert_eq!((raw, reads), (expected, count));
        }
    }

    #[test]
    fn byte_wait_dispatch_preserves_raw_and_machine_state() {
        use super::*;
        use crate::{
            builder::ByteBodyBuilder,
            executable::{ByteAlu, ByteOperand, ByteWaitCondition},
        };
        use std::num::NonZeroU8;
        for (address, mask, condition, values) in [
            (
                0,
                1,
                ByteWaitCondition::AnySet,
                [(0x81, 0x82), (0x03, 0x04)],
            ),
            (
                255,
                64,
                ByteWaitCondition::Clear,
                [(0x80, 0x81), (0x21, 0x22)],
            ),
            (
                256,
                128,
                ByteWaitCondition::AnySet,
                [(0x81, 0x82), (0xc2, 0xc3)],
            ),
            (
                65535,
                255,
                ByteWaitCondition::AnySet,
                [(0x40, 0x41), (0xff, 0x00)],
            ),
        ] {
            let mut machine = Machine::new();
            machine.write_byte(0x1234, 0x5a);
            machine.registers[2] = -123;
            machine.push(1234);
            let mut body = ByteBodyBuilder::new();
            body.load(ByteOperand::Immediate(17)).unwrap();
            body.wait(address, NonZeroU8::new(mask).unwrap(), condition);
            body.store_cell(0, ByteSelector::Low).unwrap();
            body.store(0x1235).unwrap();
            body.alu(ByteAlu::Add, ByteOperand::Immediate(1)).unwrap();
            body.store_cell(1, ByteSelector::Low).unwrap();
            body.wait(address, NonZeroU8::new(mask).unwrap(), condition);
            body.store_cell(3, ByteSelector::Low).unwrap();
            let id = machine.publish_write("wait", body.finish()).unwrap();
            let mut caller = CodeBuilder::new();
            caller.emit_call(id);
            let caller = machine.install_completed(caller.finish().unwrap());
            for (entry, (raw, incremented)) in [caller, id].into_iter().zip(values) {
                machine.write_byte(address as Cell, raw);
                machine.registers[0] = -1;
                machine.registers[1] = -1;
                machine.registers[3] = -1;
                machine.write_byte(0x1235, 0xee);
                machine.execute_completed(entry).unwrap();
                assert_eq!(machine.register(0), Some(i16::from_be_bytes([255, raw])));
                assert_eq!(
                    machine.register(1),
                    Some(i16::from_be_bytes([255, incremented as u8]))
                );
                assert_eq!(machine.register(3), Some(i16::from_be_bytes([255, raw])));
                assert_eq!(machine.register(2), Some(-123));
                assert_eq!(machine.stack(), &[1234]);
                assert_eq!(machine.read_byte(0x1234), 0x5a);
                assert_eq!(machine.read_byte(0x1235), raw);
                assert_eq!(machine.read_byte(address as Cell), raw);
            }
        }
    }
    use super::*;
    use crate::builder::{BuildError, CodeBuilder};

    #[test]
    fn static_byte_bounds_failures_preserve_evaluated_stack_and_state() {
        for (source, stack) in [
            (".DATA:=[10,20] A=.DATA(-1)", vec![7, -1]),
            (".DATA:=[10,20] A=.DATA(2)", vec![7, 2]),
            (".EMPTY:=[] A=.EMPTY(0)", vec![7, 0]),
            (".DATA:=[1] ~=1,.DATA(5)", vec![7, 1, 5]),
            (".DATA:=[1] A=.DATA(B+1)", vec![7, 43]),
        ] {
            let mut machine = Machine::new().execute_source("~=7 B=42 @=1,9").unwrap();
            let entries = compile_source(&mut machine, source).unwrap();
            assert_eq!(entries.len(), 1);
            assert_eq!(
                machine.execute_completed(entries[0]),
                Err(RuntimeError::StaticDataOutOfBounds),
                "{source}"
            );
            assert_eq!(machine.stack(), stack, "{source}");
            assert_eq!(machine.register(0), Some(0));
            assert_eq!(machine.register(1), Some(42));
            assert_eq!(machine.storage(1), 9);
        }
    }

    #[test]
    fn builtins_have_their_source_roles_and_composites_have_only_ids() {
        let machine = Machine::new();
        for (index, identity) in ('A'..='Z').enumerate() {
            assert_eq!(
                machine.resolve(identity, SourceRole::PrimaryRead),
                machine.builtin_id(Primitive::LoadReg(index))
            );
            assert_eq!(
                machine.resolve(identity, SourceRole::Write),
                machine.builtin_id(Primitive::StoreReg(index))
            );
        }
        for (identity, role, primitive) in [
            ('@', SourceRole::AppliedRead, Primitive::LoadStorage),
            ('@', SourceRole::Write, Primitive::StoreStorage),
            (':', SourceRole::AppliedRead, Primitive::LoadByte),
            (':', SourceRole::Write, Primitive::StoreByte),
            ('?', SourceRole::Write, Primitive::PrintNumber),
            ('$', SourceRole::Write, Primitive::PrintChar),
            ('$', SourceRole::PrimaryRead, Primitive::ReadChar),
            ('!', SourceRole::PrimaryRead, Primitive::ReadEntropy),
            ('+', SourceRole::BinaryOperator, Primitive::Add),
            ('-', SourceRole::BinaryOperator, Primitive::Sub),
            ('*', SourceRole::BinaryOperator, Primitive::Mul),
            ('/', SourceRole::BinaryOperator, Primitive::Div),
            ('%', SourceRole::BinaryOperator, Primitive::Rem),
            ('&', SourceRole::BinaryOperator, Primitive::BitAnd),
            ('|', SourceRole::BinaryOperator, Primitive::BitOr),
            ('^', SourceRole::BinaryOperator, Primitive::BitXor),
            ('<', SourceRole::BinaryOperator, Primitive::Lt),
            ('>', SourceRole::BinaryOperator, Primitive::Gt),
        ] {
            assert_eq!(
                machine.resolve(identity, role),
                machine.builtin_id(primitive)
            );
        }
        for primitive in [Primitive::Eq, Primitive::Ne, Primitive::Le, Primitive::Ge] {
            assert!(machine.builtin_id(primitive).is_some());
        }
        for identity in ['#', '[', '='] {
            for role in [
                SourceRole::Write,
                SourceRole::PrimaryRead,
                SourceRole::AppliedRead,
                SourceRole::BinaryOperator,
            ] {
                assert_eq!(machine.resolve(identity, role), None);
            }
        }
        for identity in ['&', '|', '^'] {
            for role in [
                SourceRole::Write,
                SourceRole::PrimaryRead,
                SourceRole::AppliedRead,
            ] {
                assert_eq!(machine.resolve(identity, role), None);
            }
        }
        assert_eq!(machine.resolve('?', SourceRole::PrimaryRead), None);
        assert_eq!(machine.resolve('@', SourceRole::PrimaryRead), None);
        assert_eq!(machine.resolve(':', SourceRole::PrimaryRead), None);
        assert_eq!(machine.resolve(':', SourceRole::BinaryOperator), None);
        // The old PRNG spelling is not kept as an alias (ADR #613).
        assert_eq!(machine.resolve('\'', SourceRole::PrimaryRead), None);
        assert_eq!(machine.resolve('!', SourceRole::Write), None);
        assert_eq!(machine.resolve('!', SourceRole::AppliedRead), None);
    }

    #[test]
    fn install_without_binding_and_publish_only_completed_body() {
        let mut machine = Machine::new();
        let mut unit = CodeBuilder::new();
        unit.emit(Instruction::PushConst(7)).unwrap();
        let id = machine.install_completed(unit.finish().unwrap());
        assert_eq!(machine.resolve('p', SourceRole::Write), None);
        machine.execute_completed(id).unwrap();
        assert_eq!(machine.pop(), Some(7));

        let mut unfinished = CodeBuilder::new();
        let missing = unfinished.new_target();
        unfinished.emit_jump(missing).unwrap();
        assert_eq!(unfinished.finish(), Err(BuildError::UnresolvedTarget));
        assert_eq!(machine.resolve('p', SourceRole::Write), None);

        let mut body = CodeBuilder::new();
        body.emit(Instruction::PushConst(9)).unwrap();
        let published = machine
            .publish_initial('p', SourceRole::Write, body.finish().unwrap())
            .unwrap();
        assert_eq!(machine.resolve('p', SourceRole::Write), Some(published));
        assert_eq!(machine.resolve('p', SourceRole::PrimaryRead), None);

        let before = machine.executables.len();
        let duplicate = CodeBuilder::new().finish().unwrap();
        assert_eq!(
            machine.publish_initial('p', SourceRole::Write, duplicate),
            Err(BindingError::AlreadyBound)
        );
        assert_eq!(machine.executables.len(), before);
        assert_eq!(machine.resolve('p', SourceRole::Write), Some(published));
        assert_eq!(
            machine.publish_initial('A', SourceRole::Write, CodeBuilder::new().finish().unwrap()),
            Err(BindingError::AlreadyBound)
        );

        let mut caller = CodeBuilder::new();
        caller.emit_call(published);
        let caller_id = machine.install_completed(caller.finish().unwrap());
        machine.execute_completed(caller_id).unwrap();
        assert_eq!(machine.stack(), &[9]);
    }

    #[test]
    fn source_definition_preserves_another_role_of_the_same_identity() {
        let mut machine = Machine::new();
        let mut read = CodeBuilder::new();
        read.emit(Instruction::PushConst(11)).unwrap();
        let read_id = machine
            .publish_initial('p', SourceRole::PrimaryRead, read.finish().unwrap())
            .unwrap();

        let machine = machine.execute_source("&=p [ A=~ ] A=p p=7").unwrap();
        assert_eq!(machine.resolve('p', SourceRole::PrimaryRead), Some(read_id));
        assert_eq!(machine.register(0), Some(7));
        assert!(machine.stack().is_empty());
    }

    #[test]
    fn completed_call_keeps_resolved_id_without_runtime_binding_lookup() {
        let mut machine = Machine::new();
        let id = machine.resolve('A', SourceRole::PrimaryRead).unwrap();
        let mut caller = CodeBuilder::new();
        caller.emit_call(id);
        let completed = caller.finish().unwrap();
        assert_eq!(
            completed.clone().into_instructions(),
            vec![Instruction::Call(id), Instruction::Return]
        );
        let caller_id = machine.install_completed(completed);
        machine.registers[0] = 17;
        machine.execute_completed(caller_id).unwrap();
        assert_eq!(machine.stack(), &[17]);
    }

    #[test]
    fn branch_to_body_end_executes_implicit_return() {
        let mut machine = Machine::new();
        let mut builder = CodeBuilder::new();
        let end = builder.new_target();
        builder.emit_jump(end).unwrap();
        builder.emit(Instruction::PushConst(99)).unwrap();
        builder.complete_target(end).unwrap();
        let id = machine.install_completed(builder.finish().unwrap());
        machine.execute_completed(id).unwrap();
        assert!(machine.stack().is_empty());
    }

    #[test]
    fn machine_starts_zeroed_and_empty() {
        let machine = Machine::new();
        for index in 0..REGISTER_COUNT {
            assert_eq!(machine.register(index), Some(0));
        }
        for address in [0, 0x7fff, 0x8000, u16::MAX] {
            assert_eq!(machine.storage(address), 0);
        }
        assert!(machine.stack().is_empty());
        assert!(machine.output().is_empty());
    }

    #[test]
    fn top_level_primitive_uses_common_dispatch() {
        let mut machine = Machine::new();
        let add = machine.install(ExecutableBody::Primitive(Primitive::Add));
        machine.push(20);
        machine.push(22);
        machine.execute(add).unwrap();
        assert_eq!(machine.stack(), &[42]);
    }

    #[test]
    fn primitive_and_compiled_share_executable_dispatch() {
        let mut machine = Machine::new();
        let add = machine.install(ExecutableBody::Primitive(Primitive::Add));
        let program = machine.install(ExecutableBody::Compiled(vec![
            Instruction::PushConst(20),
            Instruction::PushConst(22),
            Instruction::Call(add),
            Instruction::Return,
        ]));
        machine.execute(program).unwrap();
        assert_eq!(machine.stack(), &[42]);
    }

    #[test]
    fn nested_compiled_calls_return_without_stack_cleanup() {
        let mut machine = Machine::new();
        let leaf = machine.install(ExecutableBody::Compiled(vec![
            Instruction::PushConst(2),
            Instruction::Return,
        ]));
        let middle = machine.install(ExecutableBody::Compiled(vec![
            Instruction::PushConst(1),
            Instruction::Call(leaf),
            Instruction::Return,
        ]));
        let root = machine.install(ExecutableBody::Compiled(vec![
            Instruction::PushConst(0),
            Instruction::Call(middle),
            Instruction::Return,
        ]));
        machine.execute(root).unwrap();
        assert_eq!(machine.stack(), &[0, 1, 2]);
    }

    #[test]
    fn forward_and_backward_jumps_are_local() {
        let mut machine = Machine::new();
        let program = machine.install(ExecutableBody::Compiled(vec![
            Instruction::Jump(2),
            Instruction::PushConst(99),
            Instruction::PushConst(1),
            Instruction::PushConst(0),
            Instruction::JumpIfZero(6),
            Instruction::Jump(2),
            Instruction::Return,
        ]));
        machine.execute(program).unwrap();
        assert_eq!(machine.stack(), &[1]);
    }

    #[test]
    fn backward_jump_repeats_within_current_body() {
        let mut machine = Machine::new();
        let load = machine.install(ExecutableBody::Primitive(Primitive::LoadReg(0)));
        let store = machine.install(ExecutableBody::Primitive(Primitive::StoreReg(0)));
        let sub = machine.install(ExecutableBody::Primitive(Primitive::Sub));
        let program = machine.install(ExecutableBody::Compiled(vec![
            Instruction::PushConst(2),
            Instruction::Call(store),
            Instruction::Call(load),
            Instruction::PushConst(1),
            Instruction::Call(sub),
            Instruction::Call(store),
            Instruction::Call(load),
            Instruction::JumpIfZero(9),
            Instruction::Jump(2),
            Instruction::Return,
        ]));
        machine.execute(program).unwrap();
        assert_eq!(machine.register(0), Some(0));
        assert!(machine.stack().is_empty());
    }

    #[test]
    fn invalid_jump_if_zero_keeps_condition() {
        let mut machine = Machine::new();
        let program = machine.install(ExecutableBody::Compiled(vec![
            Instruction::PushConst(0),
            Instruction::JumpIfZero(99),
            Instruction::Return,
        ]));
        assert_eq!(
            machine.execute(program),
            Err(RuntimeError::InvalidInstructionTarget)
        );
        assert_eq!(machine.stack(), &[0]);
    }

    #[test]
    fn invalid_call_does_not_change_data_stack() {
        let mut machine = Machine::new();
        let program = machine.install(ExecutableBody::Compiled(vec![
            Instruction::PushConst(7),
            Instruction::Call(ExecutableId(999)),
            Instruction::Return,
        ]));
        assert_eq!(
            machine.execute(program),
            Err(RuntimeError::InvalidExecutable)
        );
        assert_eq!(machine.stack(), &[7]);
    }

    #[test]
    fn missing_return_is_an_error() {
        let mut machine = Machine::new();
        let program = machine.install(ExecutableBody::Compiled(vec![Instruction::PushConst(1)]));
        assert_eq!(machine.execute(program), Err(RuntimeError::MissingReturn));
        assert_eq!(machine.stack(), &[1]);
    }

    #[test]
    fn runtime_error_keeps_persistent_state_and_machine_is_reusable() {
        let mut machine = Machine::new();
        let div = machine.install(ExecutableBody::Primitive(Primitive::Div));
        let bad = machine.install(ExecutableBody::Compiled(vec![
            Instruction::PushConst(6),
            Instruction::PushConst(0),
            Instruction::Call(div),
            Instruction::Return,
        ]));
        assert_eq!(machine.execute(bad), Err(RuntimeError::DivisionByZero));
        assert_eq!(machine.stack(), &[6, 0]);

        machine.value_stack.clear();
        let good = machine.install(ExecutableBody::Compiled(vec![
            Instruction::PushConst(9),
            Instruction::Return,
        ]));
        machine.execute(good).unwrap();
        assert_eq!(machine.stack(), &[9]);
    }

    #[test]
    fn nested_underflow_preserves_completed_effects_and_clears_control() {
        let mut machine = Machine::new();
        let store_reg = machine.install(ExecutableBody::Primitive(Primitive::StoreReg(0)));
        let store_storage = machine.install(ExecutableBody::Primitive(Primitive::StoreStorage));
        let print_char = machine.install(ExecutableBody::Primitive(Primitive::PrintChar));
        let add = machine.install(ExecutableBody::Primitive(Primitive::Add));
        let leaf = machine.install(ExecutableBody::Compiled(vec![
            Instruction::PushConst(7),
            Instruction::Call(add),
            Instruction::Return,
        ]));
        let middle = machine.install(ExecutableBody::Compiled(vec![
            Instruction::Call(leaf),
            Instruction::PushConst(99),
            Instruction::Return,
        ]));
        let root = machine.install(ExecutableBody::Compiled(vec![
            Instruction::PushConst(41),
            Instruction::Call(store_reg),
            Instruction::PushConst(Cell::MIN),
            Instruction::PushConst(23),
            Instruction::Call(store_storage),
            Instruction::PushConst(65),
            Instruction::Call(print_char),
            Instruction::Call(middle),
            Instruction::PushConst(88),
            Instruction::Return,
        ]));

        assert_eq!(machine.execute(root), Err(RuntimeError::StackUnderflow));
        assert_eq!(machine.stack(), &[7]);
        assert_eq!(machine.register(0), Some(41));
        assert_eq!(machine.storage(0x8000), 23);
        assert_eq!(machine.output(), b"A");

        let good = machine.install(ExecutableBody::Compiled(vec![
            Instruction::PushConst(9),
            Instruction::Return,
        ]));
        machine.execute(good).unwrap();
        assert_eq!(machine.stack(), &[7, 9]);
        assert_eq!(machine.register(0), Some(41));
        assert_eq!(machine.storage(0x8000), 23);
        assert_eq!(machine.output(), b"A");
    }

    #[test]
    fn conditional_branch_consumes_condition_only_after_target_validation() {
        let mut machine = Machine::new();
        let program = machine.install(ExecutableBody::Compiled(vec![
            Instruction::PushConst(1),
            Instruction::JumpIfZero(3),
            Instruction::Return,
            Instruction::Return,
        ]));
        machine.execute(program).unwrap();
        assert!(machine.stack().is_empty());
    }

    #[test]
    fn invalid_register_is_reported_without_consuming_value() {
        let mut machine = Machine::new();
        machine.push(5);
        assert_eq!(
            Primitive::StoreReg(REGISTER_COUNT).execute(&mut machine),
            Err(RuntimeError::InvalidRegister)
        );
        assert_eq!(machine.stack(), &[5]);
    }

    #[test]
    fn byte_body_publication_dispatch_and_stack_preservation() {
        use crate::{builder::ByteBodyBuilder, executable::ByteOperand};

        let mut machine = Machine::new();
        let mut byte = ByteBodyBuilder::new();
        byte.load(ByteOperand::Immediate(42)).unwrap();
        byte.store_cell(0, ByteSelector::Low).unwrap();
        let id = machine.publish_write("p", byte.finish()).unwrap();
        assert_eq!(machine.resolve_write("p"), Some(id));

        let before = machine.executables.len();
        assert_eq!(
            machine.publish_write("p", CodeBuilder::new().finish().unwrap()),
            Err(BindingError::AlreadyBound)
        );
        assert_eq!(machine.executables.len(), before);

        let normal = machine
            .publish_write("normal", CodeBuilder::new().finish().unwrap())
            .unwrap();
        assert_eq!(
            machine.publish_write("normal", ByteBodyBuilder::new().finish()),
            Err(BindingError::AlreadyBound)
        );
        assert_eq!(machine.resolve_write("normal"), Some(normal));

        let mut caller = CodeBuilder::new();
        caller.emit(Instruction::PushConst(17)).unwrap();
        caller.emit_call(id);
        caller.emit(Instruction::PushConst(19)).unwrap();
        let caller_id = machine.install_completed(caller.finish().unwrap());
        machine.push(11);
        machine.execute_completed(caller_id).unwrap();
        assert_eq!(machine.stack(), &[11, 17, 19]);
        assert_eq!(machine.register(0), Some(42));

        machine.registers[0] = -1;
        machine.execute_completed(id).unwrap();
        machine.execute_completed(id).unwrap();
        let empty = machine.install_completed(ByteBodyBuilder::new().finish());
        machine.execute_completed(empty).unwrap();
        assert_eq!(machine.stack(), &[11, 17, 19]);
        assert_eq!(machine.register(0), Some(-214));
    }

    #[test]
    fn byte_alu_operands_wrap_and_share_memory_with_primitives() {
        use crate::{
            builder::ByteBodyBuilder,
            executable::{ByteAlu, ByteOperand, ByteSelector},
        };

        for (op, lhs, rhs, expected) in [
            (ByteAlu::And, 0xf0, 0x5a, 0x50),
            (ByteAlu::Or, 0xf0, 0x5a, 0xfa),
            (ByteAlu::Xor, 0xf0, 0x5a, 0xaa),
            (ByteAlu::Add, 255, 1, 0),
            (ByteAlu::Sub, 0, 1, 255),
        ] {
            for kind in 0..4 {
                let mut machine = Machine::new();
                machine.push(-1);
                machine.push(rhs.into());
                Primitive::StoreByte.execute(&mut machine).unwrap();
                machine.registers[0] = i16::from_be_bytes([rhs, rhs]);
                let operand = match kind {
                    0 => ByteOperand::Immediate(rhs),
                    1 => ByteOperand::Memory(0xffff),
                    2 => ByteOperand::Cell(0, ByteSelector::High),
                    _ => ByteOperand::Cell(0, ByteSelector::Low),
                };
                let mut body = ByteBodyBuilder::new();
                body.load(ByteOperand::Immediate(lhs)).unwrap();
                body.alu(op, operand).unwrap();
                body.store(0x8000).unwrap();
                body.store_cell(1, ByteSelector::Low).unwrap();
                let id = machine.install_completed(body.finish());
                machine.execute_completed(id).unwrap();
                machine.push(i16::MIN);
                Primitive::LoadByte.execute(&mut machine).unwrap();
                assert_eq!(machine.pop(), Some(expected));
                assert_eq!(machine.register(1), Some(expected));
            }
        }
    }

    #[test]
    fn byte_cell_selectors_and_ordered_reads_use_old_values() {
        use crate::{
            builder::ByteBodyBuilder,
            executable::{ByteOperand, ByteSelector},
        };

        for index in 0..REGISTER_COUNT {
            for value in [0, 0x7fff, i16::MIN, -1, -255] {
                for selector in [ByteSelector::High, ByteSelector::Low] {
                    let mut machine = Machine::new();
                    machine.registers[index] = value;
                    let expected = match selector {
                        ByteSelector::High => ((value as u16) >> 8) as u8,
                        ByteSelector::Low => value as u8,
                    };
                    let mut body = ByteBodyBuilder::new();
                    body.load(ByteOperand::Cell(index, selector)).unwrap();
                    body.store_cell(index, ByteSelector::Low).unwrap();
                    body.store(0xffff).unwrap();
                    body.load(ByteOperand::Memory(0xffff)).unwrap();
                    body.store(0x8000).unwrap();
                    let id = machine.install_completed(body.finish());
                    machine.execute_completed(id).unwrap();
                    assert_eq!(
                        machine.register(index),
                        Some((value & !255) | i16::from(expected))
                    );
                    assert_eq!(machine.read_byte(i16::MIN), expected);
                }
            }
        }
    }

    #[test]
    fn indexed_byte_reads_and_stores_use_unsigned_low_cell_byte_and_wrap() {
        use crate::builder::ByteBodyBuilder;

        let mut machine = Machine::new();
        machine.push(0x4567);
        let mut case = 0usize;
        for base in [0, 255, 256, u16::MAX] {
            for offset in [0u8, 1, 255] {
                for index in 0..REGISTER_COUNT {
                    let raw_index = match (case + index) % 3 {
                        0 => i16::from(offset),
                        1 => i16::from_be_bytes([0x12, offset]),
                        _ => i16::from_be_bytes([0xff, offset]),
                    };
                    machine.registers[index] = raw_index;
                    let address = base.wrapping_add(u16::from(offset));
                    let expected_read = (case as u8).wrapping_mul(17).wrapping_add(index as u8);
                    let wrong = expected_read.wrapping_add(1);
                    machine.write_byte(address as Cell, expected_read);
                    machine.write_byte(address.wrapping_add(1) as Cell, wrong);

                    let mut read = ByteBodyBuilder::new();
                    read.load_indexed(base, index).unwrap();
                    read.store(0x7f00).unwrap();
                    let read_id = machine
                        .publish_write(&format!("indexed_read_{case}"), read.finish())
                        .unwrap();
                    machine.execute_completed(read_id).unwrap();
                    assert_eq!(machine.read_byte(0x7f00), expected_read);

                    let expected_store = (case as u8).wrapping_mul(31).wrapping_add(9);
                    let mut store = ByteBodyBuilder::new();
                    store.load(ByteOperand::Immediate(expected_store)).unwrap();
                    store.store_indexed(base, index).unwrap();
                    store.store(0x7f01).unwrap();
                    let store_id = machine
                        .publish_write(&format!("indexed_store_{case}"), store.finish())
                        .unwrap();
                    machine.execute_completed(store_id).unwrap();
                    assert_eq!(machine.read_byte(address as Cell), expected_store);
                    assert_eq!(machine.read_byte(0x7f01), expected_store);
                    assert_eq!(machine.stack(), &[0x4567]);
                    case += 1;
                }
            }
        }
        assert_eq!(case, 4 * 3 * REGISTER_COUNT);
    }

    #[test]
    fn indexed_accesses_read_the_current_index_and_use_distinct_bases() {
        use crate::builder::ByteBodyBuilder;

        let mut machine = Machine::new();
        machine.registers[0] = -1;
        machine.registers[25] = 2;
        machine.write_byte(0x0201, 0x31);
        machine.write_byte(0x0202, 0x42);

        let mut body = ByteBodyBuilder::new();
        body.load_indexed(0x0102, 0).unwrap();
        body.store_indexed(0x0200, 25).unwrap();
        body.store(0x7f10).unwrap();
        let id = machine
            .publish_write("indexed_distinct", body.finish())
            .unwrap();
        machine.execute_completed(id).unwrap();
        assert_eq!(machine.read_byte(0x0202), 0x31);
        assert_eq!(machine.read_byte(0x7f10), 0x31);

        machine.push(0x4567);
        machine.push(0x0202);
        machine.push(0x66);
        Primitive::StoreByte.execute(&mut machine).unwrap();
        machine.push(0x0202);
        Primitive::LoadByte.execute(&mut machine).unwrap();
        assert_eq!(machine.pop(), Some(0x66));
        let mut peeked = ByteBodyBuilder::new();
        peeked.load_indexed(0x0200, 25).unwrap();
        peeked.store(0x7f12).unwrap();
        let peeked_id = machine
            .publish_write("indexed_peek", peeked.finish())
            .unwrap();
        machine.execute_completed(peeked_id).unwrap();
        assert_eq!(machine.read_byte(0x7f12), 0x66);

        // Both indexed reads and the indexed store must observe A at their
        // instruction position within this one body execution.
        machine.write_byte(0x10ff, 0x31);
        machine.write_byte(0x107a, 0x63);
        machine.write_byte(0x20ff, 0xa5);
        machine.write_byte(0x207a, 0x5a);
        let mut update_and_reread = ByteBodyBuilder::new();
        update_and_reread.load_indexed(0x1000, 0).unwrap();
        update_and_reread.store(0x7f13).unwrap();
        update_and_reread
            .load(ByteOperand::Immediate(0x7a))
            .unwrap();
        update_and_reread.store_cell(0, ByteSelector::Low).unwrap();
        update_and_reread.load_indexed(0x1000, 0).unwrap();
        update_and_reread.store_indexed(0x2000, 0).unwrap();
        update_and_reread.store(0x7f14).unwrap();
        let update_and_reread_id = machine
            .publish_write("indexed_update_and_reread", update_and_reread.finish())
            .unwrap();
        machine.execute_completed(update_and_reread_id).unwrap();

        assert_eq!(machine.read_byte(0x7f13), 0x31);
        assert_eq!(machine.read_byte(0x7f14), 0x63);
        assert_eq!(machine.read_byte(0x20ff), 0xa5);
        assert_eq!(machine.read_byte(0x207a), 0x63);
        assert_eq!(machine.register(0), Some(0xff7au16 as i16));
        assert_eq!(machine.stack(), &[0x4567]);
    }

    #[test]
    fn indexed_byte_body_runs_through_calls_direct_entry_and_repeated_execution() {
        use crate::builder::ByteBodyBuilder;

        let mut machine = Machine::new();
        machine.registers[25] = 3;
        machine.write_byte(0x3003, 0x5a);
        let mut body = ByteBodyBuilder::new();
        body.load_indexed(0x3000, 25).unwrap();
        body.store_cell(0, ByteSelector::Low).unwrap();
        let body_id = machine
            .publish_write("indexed_entry", body.finish())
            .unwrap();

        let mut caller = CodeBuilder::new();
        caller.emit(Instruction::PushConst(17)).unwrap();
        caller.emit_call(body_id);
        caller.emit_call(body_id);
        caller.emit(Instruction::PushConst(19)).unwrap();
        let caller_id = machine.install_completed(caller.finish().unwrap());
        machine.push(11);
        machine.execute_completed(caller_id).unwrap();
        assert_eq!(machine.stack(), &[11, 17, 19]);
        assert_eq!(machine.register(0), Some(0x5a));

        machine.write_byte(0x3003, 0xa5);
        machine.execute_completed(body_id).unwrap();
        assert_eq!(machine.register(0), Some(0xa5));
        assert_eq!(machine.stack(), &[11, 17, 19]);
    }
}
