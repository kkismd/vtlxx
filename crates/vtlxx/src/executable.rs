use crate::{Cell, primitive::Primitive};
use std::num::NonZeroU8;

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub(crate) struct ExecutableId(pub(crate) usize);

/// Private identity of one immutable static byte body owned by the Machine.
/// Assigned when a byte-array declaration completes compilation; compiled
/// instructions embed only this ID, never a source name (ADR #618).
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub(crate) struct StaticDataId(pub(crate) usize);

#[derive(Clone, Debug, PartialEq, Eq)]
pub(crate) struct Executable {
    pub(crate) body: ExecutableBody,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub(crate) enum ExecutableBody {
    Primitive(Primitive),
    Compiled(Vec<Instruction>),
    ByteCompiled(Vec<ByteInstruction>),
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum ByteSelector {
    High,
    Low,
}

pub(crate) fn register_byte(register: char, selector: char) -> Option<(usize, ByteSelector)> {
    if !register.is_ascii_uppercase() {
        return None;
    }
    let selector = match selector {
        'H' => ByteSelector::High,
        'L' => ByteSelector::Low,
        _ => return None,
    };
    Some(((register as u8 - b'A') as usize, selector))
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum ByteOperand {
    Immediate(u8),
    Memory(u16),
    Cell(usize, ByteSelector),
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum PureByte {
    Immediate(u8),
    Cell(usize, ByteSelector),
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum ByteComparison {
    Eq,
    Ne,
    Lt,
    Le,
    Gt,
    Ge,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) struct ByteCondition {
    pub(crate) left: (usize, ByteSelector),
    pub(crate) comparison: Option<(ByteComparison, PureByte)>,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum ByteAlu {
    And,
    Or,
    Xor,
    Add,
    Sub,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum ShiftDirection {
    Left,
    Right,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum ByteWaitCondition {
    Clear,
    AnySet,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum ByteInstruction {
    Load(ByteOperand),
    LoadIndexed(u16, usize),
    LoadStorage(ByteSelector, PureByte),
    LoadStatic(StaticDataId, PureByte),
    Wait(u16, NonZeroU8, ByteWaitCondition),
    Alu(ByteAlu, ByteOperand),
    Shift(ShiftDirection, u8),
    Store(u16),
    StoreIndexed(u16, usize),
    StoreCell(usize, ByteSelector),
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub(crate) enum Instruction {
    PushConst(Cell),
    Shift(ShiftDirection, u8),
    ReadRegisterByte(usize, ByteSelector),
    ByteAssignment(Vec<ByteInstruction>),
    ReadStorageByte(ByteSelector),
    StoreStorageByte(ByteSelector, PureByte, PureByte),
    Call(ExecutableId),
    Jump(usize),
    JumpIfZero(usize),
    JumpIfByteFalse(ByteCondition, usize),
    Return,
    /// Replace the index Cell on top of the stack with the unsigned byte at
    /// that 0-origin position of the identified static byte body.
    ReadStaticByte(StaticDataId),
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum RuntimeError {
    InputError,
    EntropyError,
    OutputError,
    StackUnderflow,
    DivisionByZero,
    RemainderByZero,
    InvalidExecutable,
    InvalidInstructionTarget,
    MissingReturn,
    InvalidRegister,
    /// A static byte read whose index is negative, at least the body length,
    /// or any index into an empty body (ADR #618). The failed read leaves
    /// the value stack, registers, storage, and static data unchanged.
    StaticDataOutOfBounds,
}
