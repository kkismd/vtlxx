use std::{
    collections::HashMap,
    num::NonZeroU8,
    sync::atomic::{AtomicUsize, Ordering},
};

use crate::executable::{
    ByteAlu, ByteCondition, ByteInstruction, ByteOperand, ByteSelector, ByteWaitCondition,
    ExecutableBody, ExecutableId, Instruction, PureByte, ShiftDirection, StaticDataId,
};

static NEXT_OWNER: AtomicUsize = AtomicUsize::new(1);

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) struct BranchTarget {
    owner: usize,
    index: usize,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum BuildError {
    ForeignTarget,
    DuplicateTarget,
    UnresolvedTarget,
    DuplicateLabel,
    UnresolvedLabel,
    LabelOutOfRange,
    RawBranch,
    UninitializedByte,
    InvalidByteRegister,
}

#[derive(Clone, Debug, PartialEq, Eq)]
enum PendingInstruction {
    Ready(Instruction),
    TargetJump(BranchTarget, bool),
    ByteBranch(BranchTarget, ByteCondition),
    NumericJump(u16),
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub(crate) struct CompletedBody(ExecutableBody);

impl CompletedBody {
    #[cfg(test)]
    pub(crate) fn into_instructions(self) -> Vec<Instruction> {
        match self.0 {
            ExecutableBody::Compiled(code) => code,
            _ => panic!("not a normal body"),
        }
    }

    pub(crate) fn into_body(self) -> ExecutableBody {
        self.0
    }
}

#[derive(Debug, Default)]
pub(crate) struct ByteBodyBuilder {
    code: Vec<ByteInstruction>,
    initialized: bool,
}

fn validate_pure_byte(operand: PureByte) -> Result<(), BuildError> {
    if matches!(operand, PureByte::Cell(i, _) if i >= 26) {
        Err(BuildError::InvalidByteRegister)
    } else {
        Ok(())
    }
}

impl ByteBodyBuilder {
    pub(crate) fn new() -> Self {
        Self::default()
    }
    fn check_operand(operand: ByteOperand) -> Result<(), BuildError> {
        if matches!(operand, ByteOperand::Cell(index, _) if index >= 26) {
            Err(BuildError::InvalidByteRegister)
        } else {
            Ok(())
        }
    }
    pub(crate) fn load(&mut self, operand: ByteOperand) -> Result<(), BuildError> {
        Self::check_operand(operand)?;
        self.code.push(ByteInstruction::Load(operand));
        self.initialized = true;
        Ok(())
    }
    pub(crate) fn load_storage(
        &mut self,
        plane: ByteSelector,
        index: PureByte,
    ) -> Result<(), BuildError> {
        validate_pure_byte(index)?;
        self.code.push(ByteInstruction::LoadStorage(plane, index));
        self.initialized = true;
        Ok(())
    }
    pub(crate) fn load_static(
        &mut self,
        id: StaticDataId,
        index: PureByte,
    ) -> Result<(), BuildError> {
        validate_pure_byte(index)?;
        self.code.push(ByteInstruction::LoadStatic(id, index));
        self.initialized = true;
        Ok(())
    }
    pub(crate) fn load_indexed(&mut self, base: u16, index: usize) -> Result<(), BuildError> {
        if index >= 26 {
            return Err(BuildError::InvalidByteRegister);
        }
        self.code.push(ByteInstruction::LoadIndexed(base, index));
        self.initialized = true;
        Ok(())
    }
    // The frontend must validate the mask and condition before constructing these types.
    pub(crate) fn wait(&mut self, address: u16, mask: NonZeroU8, condition: ByteWaitCondition) {
        self.code
            .push(ByteInstruction::Wait(address, mask, condition));
        self.initialized = true;
    }
    pub(crate) fn seed_working(&self) -> Result<(), BuildError> {
        if self.initialized {
            Ok(())
        } else {
            Err(BuildError::UninitializedByte)
        }
    }
    pub(crate) fn alu(&mut self, op: ByteAlu, operand: ByteOperand) -> Result<(), BuildError> {
        self.seed_working()?;
        Self::check_operand(operand)?;
        self.code.push(ByteInstruction::Alu(op, operand));
        Ok(())
    }
    pub(crate) fn shift(&mut self, direction: ShiftDirection, count: u8) -> Result<(), BuildError> {
        self.seed_working()?;
        self.code.push(ByteInstruction::Shift(direction, count));
        Ok(())
    }
    pub(crate) fn store(&mut self, address: u16) -> Result<(), BuildError> {
        self.seed_working()?;
        self.code.push(ByteInstruction::Store(address));
        Ok(())
    }
    pub(crate) fn store_indexed(&mut self, base: u16, index: usize) -> Result<(), BuildError> {
        self.seed_working()?;
        if index >= 26 {
            return Err(BuildError::InvalidByteRegister);
        }
        self.code.push(ByteInstruction::StoreIndexed(base, index));
        Ok(())
    }
    pub(crate) fn store_cell(
        &mut self,
        index: usize,
        selector: ByteSelector,
    ) -> Result<(), BuildError> {
        self.seed_working()?;
        if index >= 26 {
            return Err(BuildError::InvalidByteRegister);
        }
        self.code.push(ByteInstruction::StoreCell(index, selector));
        Ok(())
    }
    pub(crate) fn finish_cell_assignment(
        mut self,
        index: usize,
        selector: ByteSelector,
    ) -> Result<Instruction, BuildError> {
        self.store_cell(index, selector)?;
        Ok(Instruction::ByteAssignment(self.code))
    }
    pub(crate) fn finish(self) -> CompletedBody {
        CompletedBody(ExecutableBody::ByteCompiled(self.code))
    }
}

#[derive(Debug, PartialEq, Eq)]
pub(crate) struct CodeBuilder {
    owner: usize,
    code: Vec<PendingInstruction>,
    targets: Vec<Option<usize>>,
    labels: HashMap<u16, usize>,
}

impl CodeBuilder {
    pub(crate) fn new() -> Self {
        Self {
            owner: NEXT_OWNER.fetch_add(1, Ordering::Relaxed),
            code: Vec::new(),
            targets: Vec::new(),
            labels: HashMap::new(),
        }
    }

    pub(crate) fn emit(&mut self, instruction: Instruction) -> Result<(), BuildError> {
        if matches!(
            instruction,
            Instruction::Jump(_) | Instruction::JumpIfZero(_) | Instruction::JumpIfByteFalse(..)
        ) {
            return Err(BuildError::RawBranch);
        }
        if let Instruction::StoreStorageByte(_, index, value) = instruction {
            validate_pure_byte(index)?;
            validate_pure_byte(value)?;
        }
        self.code.push(PendingInstruction::Ready(instruction));
        Ok(())
    }

    pub(crate) fn emit_call(&mut self, id: ExecutableId) {
        self.code
            .push(PendingInstruction::Ready(Instruction::Call(id)));
    }

    pub(crate) fn new_target(&mut self) -> BranchTarget {
        let target = BranchTarget {
            owner: self.owner,
            index: self.targets.len(),
        };
        self.targets.push(None);
        target
    }

    fn target_index(&self, target: BranchTarget) -> Result<usize, BuildError> {
        if target.owner != self.owner || target.index >= self.targets.len() {
            Err(BuildError::ForeignTarget)
        } else {
            Ok(target.index)
        }
    }

    pub(crate) fn complete_target(&mut self, target: BranchTarget) -> Result<(), BuildError> {
        let index = self.target_index(target)?;
        if self.targets[index].is_some() {
            return Err(BuildError::DuplicateTarget);
        }
        self.targets[index] = Some(self.code.len());
        Ok(())
    }

    pub(crate) fn emit_jump(&mut self, target: BranchTarget) -> Result<(), BuildError> {
        self.target_index(target)?;
        self.code
            .push(PendingInstruction::TargetJump(target, false));
        Ok(())
    }

    pub(crate) fn emit_jump_if_zero(&mut self, target: BranchTarget) -> Result<(), BuildError> {
        self.target_index(target)?;
        self.code.push(PendingInstruction::TargetJump(target, true));
        Ok(())
    }

    pub(crate) fn emit_byte_branch(
        &mut self,
        condition: ByteCondition,
        target: BranchTarget,
    ) -> Result<(), BuildError> {
        self.target_index(target)?;
        self.code
            .push(PendingInstruction::ByteBranch(target, condition));
        Ok(())
    }

    fn checked_label(label: i32) -> Result<u16, BuildError> {
        u16::try_from(label)
            .ok()
            .filter(|value| *value <= 32767)
            .ok_or(BuildError::LabelOutOfRange)
    }

    pub(crate) fn define_numeric_label(&mut self, label: i32) -> Result<(), BuildError> {
        let label = Self::checked_label(label)?;
        if self.labels.contains_key(&label) {
            return Err(BuildError::DuplicateLabel);
        }
        self.labels.insert(label, self.code.len());
        Ok(())
    }

    pub(crate) fn emit_numeric_jump(&mut self, label: i32) -> Result<(), BuildError> {
        let label = Self::checked_label(label)?;
        self.code.push(PendingInstruction::NumericJump(label));
        Ok(())
    }

    pub(crate) fn finish(mut self) -> Result<CompletedBody, BuildError> {
        if self.targets.iter().any(Option::is_none) {
            return Err(BuildError::UnresolvedTarget);
        }
        self.code
            .push(PendingInstruction::Ready(Instruction::Return));
        let mut instructions = Vec::with_capacity(self.code.len());
        for pending in self.code {
            let instruction = match pending {
                PendingInstruction::Ready(instruction) => instruction,
                PendingInstruction::TargetJump(target, conditional) => {
                    let position =
                        self.targets[target.index].ok_or(BuildError::UnresolvedTarget)?;
                    if conditional {
                        Instruction::JumpIfZero(position)
                    } else {
                        Instruction::Jump(position)
                    }
                }
                PendingInstruction::ByteBranch(target, condition) => Instruction::JumpIfByteFalse(
                    condition,
                    self.targets[target.index].ok_or(BuildError::UnresolvedTarget)?,
                ),
                PendingInstruction::NumericJump(label) => {
                    Instruction::Jump(*self.labels.get(&label).ok_or(BuildError::UnresolvedLabel)?)
                }
            };
            instructions.push(instruction);
        }
        Ok(CompletedBody(ExecutableBody::Compiled(instructions)))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn storage_transfer_rejects_invalid_selectors_before_completion() {
        let plane = ByteSelector::High;
        let valid = PureByte::Immediate(255);
        let invalid = PureByte::Cell(26, ByteSelector::Low);
        let mut bytes = ByteBodyBuilder::new();
        assert_eq!(
            bytes.load_storage(plane, invalid),
            Err(BuildError::InvalidByteRegister)
        );
        assert_eq!(
            bytes.finish_cell_assignment(0, plane),
            Err(BuildError::UninitializedByte)
        );
        let mut code = CodeBuilder::new();
        for (index, value) in [(invalid, valid), (valid, invalid)] {
            assert_eq!(
                code.emit(Instruction::StoreStorageByte(plane, index, value)),
                Err(BuildError::InvalidByteRegister)
            );
        }
    }

    #[test]
    fn byte_wait_initializes_and_preserves_instruction_order() {
        let mut builder = ByteBodyBuilder::new();
        assert!(NonZeroU8::new(0).is_none());
        let mask = NonZeroU8::new(64).unwrap();
        builder.wait(256, mask, ByteWaitCondition::Clear);
        builder.seed_working().unwrap();
        builder
            .alu(ByteAlu::Add, ByteOperand::Immediate(1))
            .unwrap();
        builder.store(255).unwrap();
        assert_eq!(
            builder.finish().into_body(),
            ExecutableBody::ByteCompiled(vec![
                ByteInstruction::Wait(256, mask, ByteWaitCondition::Clear),
                ByteInstruction::Alu(ByteAlu::Add, ByteOperand::Immediate(1)),
                ByteInstruction::Store(255),
            ])
        );
    }

    #[test]
    fn byte_builder_rejects_uninitialized_and_invalid_operands() {
        assert_eq!(
            ByteBodyBuilder::new().seed_working(),
            Err(BuildError::UninitializedByte)
        );
        assert_eq!(
            ByteBodyBuilder::new().alu(ByteAlu::Add, ByteOperand::Immediate(1)),
            Err(BuildError::UninitializedByte)
        );
        assert_eq!(
            ByteBodyBuilder::new().store(0),
            Err(BuildError::UninitializedByte)
        );
        assert_eq!(
            ByteBodyBuilder::new().store_cell(0, ByteSelector::Low),
            Err(BuildError::UninitializedByte)
        );
        for selector in [ByteSelector::High, ByteSelector::Low] {
            assert_eq!(
                ByteBodyBuilder::new().load(ByteOperand::Cell(26, selector)),
                Err(BuildError::InvalidByteRegister)
            );
            let mut builder = ByteBodyBuilder::new();
            builder.load(ByteOperand::Immediate(0)).unwrap();
            assert_eq!(
                builder.alu(ByteAlu::And, ByteOperand::Cell(26, selector)),
                Err(BuildError::InvalidByteRegister)
            );
        }
        let mut builder = ByteBodyBuilder::new();
        builder.load(ByteOperand::Immediate(0)).unwrap();
        assert_eq!(
            builder.store_cell(26, ByteSelector::High),
            Err(BuildError::InvalidByteRegister)
        );
    }

    #[test]
    fn byte_builder_keeps_order_and_repeated_stores() {
        let mut builder = ByteBodyBuilder::new();
        builder.load(ByteOperand::Memory(42)).unwrap();
        builder.seed_working().unwrap();
        builder.store(42).unwrap();
        builder.store(42).unwrap();
        assert_eq!(
            builder.finish().into_body(),
            ExecutableBody::ByteCompiled(vec![
                ByteInstruction::Load(ByteOperand::Memory(42)),
                ByteInstruction::Store(42),
                ByteInstruction::Store(42)
            ])
        );
    }

    #[test]
    fn byte_builder_validates_indexed_operations_and_preserves_order() {
        let mut invalid_load = ByteBodyBuilder::new();
        assert_eq!(
            invalid_load.load_indexed(0x1234, 26),
            Err(BuildError::InvalidByteRegister)
        );
        assert_eq!(
            invalid_load.seed_working(),
            Err(BuildError::UninitializedByte)
        );
        let mut uninitialized = ByteBodyBuilder::new();
        assert_eq!(
            uninitialized.store_indexed(0x1234, 0),
            Err(BuildError::UninitializedByte)
        );
        assert_eq!(
            uninitialized.store_indexed(0x1234, 26),
            Err(BuildError::UninitializedByte)
        );
        assert_eq!(
            uninitialized.seed_working(),
            Err(BuildError::UninitializedByte)
        );

        let mut builder = ByteBodyBuilder::new();
        builder.load_indexed(0x1234, 25).unwrap();
        assert_eq!(
            builder.store_indexed(0x5678, 26),
            Err(BuildError::InvalidByteRegister)
        );
        builder.store_indexed(0x5678, 0).unwrap();
        builder.store_indexed(0x5678, 0).unwrap();
        assert_eq!(
            builder.finish().into_body(),
            ExecutableBody::ByteCompiled(vec![
                ByteInstruction::LoadIndexed(0x1234, 25),
                ByteInstruction::StoreIndexed(0x5678, 0),
                ByteInstruction::StoreIndexed(0x5678, 0),
            ])
        );
    }

    #[test]
    fn forward_backward_and_end_targets_resolve_to_local_instructions() {
        let mut builder = CodeBuilder::new();
        let start = builder.new_target();
        let end = builder.new_target();
        builder.complete_target(start).unwrap();
        builder.emit_jump(end).unwrap();
        builder.emit_jump_if_zero(start).unwrap();
        builder.complete_target(end).unwrap();
        assert_eq!(
            builder.finish().unwrap().into_instructions(),
            vec![
                Instruction::Jump(2),
                Instruction::JumpIfZero(0),
                Instruction::Return
            ]
        );
    }

    #[test]
    fn foreign_target_and_duplicate_completion_are_rejected() {
        let mut other = CodeBuilder::new();
        let foreign = other.new_target();
        let mut builder = CodeBuilder::new();
        assert_eq!(builder.emit_jump(foreign), Err(BuildError::ForeignTarget));
        let mut builder = CodeBuilder::new();
        assert_eq!(
            builder.emit_jump_if_zero(foreign),
            Err(BuildError::ForeignTarget)
        );
        let mut builder = CodeBuilder::new();
        assert_eq!(
            builder.complete_target(foreign),
            Err(BuildError::ForeignTarget)
        );
        let mut builder = CodeBuilder::new();
        let own = builder.new_target();
        builder.complete_target(own).unwrap();
        assert_eq!(
            builder.complete_target(own),
            Err(BuildError::DuplicateTarget)
        );

        let mut builder = CodeBuilder::new();
        let own = builder.new_target();
        builder.complete_target(own).unwrap();
        builder.emit(Instruction::PushConst(7)).unwrap();
        builder.emit_jump(own).unwrap();
        assert_eq!(
            builder.finish().unwrap().into_instructions(),
            vec![
                Instruction::PushConst(7),
                Instruction::Jump(0),
                Instruction::Return
            ]
        );
    }

    #[test]
    fn byte_branch_only_resolves_owned_completed_targets() {
        let condition = ByteCondition {
            left: (25, ByteSelector::High),
            comparison: None,
        };
        let mut builder = CodeBuilder::new();
        let other = CodeBuilder::new().new_target();
        assert_eq!(
            builder.emit_byte_branch(condition, other),
            Err(BuildError::ForeignTarget)
        );
        assert_eq!(
            builder.emit(Instruction::JumpIfByteFalse(condition, 0)),
            Err(BuildError::RawBranch)
        );
        let target = builder.new_target();
        builder.emit_byte_branch(condition, target).unwrap();
        assert_eq!(builder.finish(), Err(BuildError::UnresolvedTarget));
        let mut builder = CodeBuilder::new();
        let target = builder.new_target();
        builder.emit_byte_branch(condition, target).unwrap();
        builder.complete_target(target).unwrap();
        assert_eq!(
            builder.complete_target(target),
            Err(BuildError::DuplicateTarget)
        );
        assert_eq!(
            builder.finish().unwrap().into_instructions(),
            vec![
                Instruction::JumpIfByteFalse(condition, 1),
                Instruction::Return
            ]
        );
    }

    #[test]
    fn unresolved_target_and_raw_branch_do_not_complete() {
        let mut builder = CodeBuilder::new();
        assert_eq!(
            builder.emit(Instruction::Jump(99)),
            Err(BuildError::RawBranch)
        );
        let mut builder = CodeBuilder::new();
        assert_eq!(
            builder.emit(Instruction::JumpIfZero(99)),
            Err(BuildError::RawBranch)
        );
        let mut builder = CodeBuilder::new();
        let target = builder.new_target();
        builder.emit_jump(target).unwrap();
        assert_eq!(builder.finish(), Err(BuildError::UnresolvedTarget));

        let mut unused = CodeBuilder::new();
        unused.new_target();
        assert_eq!(unused.finish(), Err(BuildError::UnresolvedTarget));
    }

    #[test]
    fn numeric_labels_support_forward_backward_and_end() {
        let mut builder = CodeBuilder::new();
        builder.define_numeric_label(0).unwrap();
        builder.emit_numeric_jump(32767).unwrap();
        builder.emit_numeric_jump(0).unwrap();
        builder.define_numeric_label(32767).unwrap();
        assert_eq!(
            builder.finish().unwrap().into_instructions(),
            vec![
                Instruction::Jump(2),
                Instruction::Jump(0),
                Instruction::Return
            ]
        );
    }

    #[test]
    fn numeric_label_failures_are_rejected() {
        let mut builder = CodeBuilder::new();
        builder.define_numeric_label(12).unwrap();
        assert_eq!(
            builder.define_numeric_label(12),
            Err(BuildError::DuplicateLabel)
        );
        for value in [-1, 32768, 65536] {
            let mut builder = CodeBuilder::new();
            assert_eq!(
                builder.define_numeric_label(value),
                Err(BuildError::LabelOutOfRange)
            );
            let mut builder = CodeBuilder::new();
            assert_eq!(
                builder.emit_numeric_jump(value),
                Err(BuildError::LabelOutOfRange)
            );
        }
        let mut builder = CodeBuilder::new();
        builder.define_numeric_label(12).unwrap();
        builder.emit(Instruction::PushConst(1)).unwrap();
        builder.emit_numeric_jump(12).unwrap();
        assert_eq!(
            builder.finish().unwrap().into_instructions(),
            vec![
                Instruction::PushConst(1),
                Instruction::Jump(0),
                Instruction::Return
            ]
        );

        let mut unresolved = CodeBuilder::new();
        unresolved.emit_numeric_jump(1).unwrap();
        assert_eq!(unresolved.finish(), Err(BuildError::UnresolvedLabel));
    }

    #[test]
    fn completed_call_contains_only_executable_id_and_fallthrough_returns() {
        let mut builder = CodeBuilder::new();
        builder.emit_call(ExecutableId(42));
        assert_eq!(
            builder.finish().unwrap().into_instructions(),
            vec![Instruction::Call(ExecutableId(42)), Instruction::Return]
        );
    }
}
