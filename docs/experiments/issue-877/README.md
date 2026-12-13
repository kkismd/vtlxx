# Issue #877: fixed Cell byte view experiment

This directory contains a disposable experiment only. It does not change the
VTLXX grammar, compiler, runtime, tests, or CI.

## Reproduction

Baseline: `7b3f2abadfda3d0b5c486d0bf27e7da686b1de90` (main, 2026-12-13).
Run from the repository root on Linux with `ca65`, `ld65`, and the
`vtlxx6502` host requirements installed:

```sh
cargo build -p vtlxx --bin vtlxx6502
python3 docs/experiments/issue-877/verify.py
```

The script executes each ordinary-expression case through the formal
`vtlxx6502` compiler/runtime and compares stdout with an independent expected
decimal value. It keeps each fixture source and raw stdout/stderr/status in a
temporary directory printed at the end; pass `--keep DIR` to retain evidence.

## Cost model

The source-side generated instruction costs are counted from the actual
emitter templates. `cc_push_const` emits `LDA #lo; LDX #hi; JSR rt_push` (7 B),
register load/store emits `LDX #index; JSR rt_load_reg/rt_store_reg` (5 B),
and each binary operation emits `JSR rt_add/sub/...` (3 B). Runtime helpers
check/update the shared 16-cell value stack. These costs exclude source
compile time, top-level driver calls, initialization, and output.

Direct examples use `rt_regs = zp_phase+33`, with each Cell in little-endian
order and a two-byte stride. For A (register 0), the current addresses are
`rt_regs` and `rt_regs+1`; the addresses are private implementation details.
Instruction sizes and NMOS 6502 base cycles are hand-counted for D=0 and zero
page operands. They exclude entry/return and any contract adapter. The
runtime stack is not touched by these fragments. See the issue comment for
the comparison table and the additional value-stack contract cost.

## Scope limits

The measured CLI executions establish semantic results, not per-operation
cycle counts. The cycle values reported in the issue are static instruction
costs, with helper paths identified separately; no emulator-specific cycle
total is presented as an isolated operation measurement. A follow-up timed
benchmark would need an instrumented runner that isolates the runtime window
after compile and before observation.
