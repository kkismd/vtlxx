# Issue #877: fixed Cell byte view experiment

This directory contains a disposable experiment only. It does not change the
VTLXX grammar, compiler, runtime, tests, or CI.

## Reproduction

Baseline: `7b3f2abadfda3d0b5c486d0bf27e7da686b1de90` (main, 2026-12-13).
Run from the repository root on Linux with `ca65`, `ld65`, and the
`vtlxx6502` host requirements installed:

```sh
cargo build -p vtlxx --bin vtlxx6502
python3 docs/experiments/issue-877/verify.py --keep /tmp/issue-877-followup
```

The script executes ordinary-expression cases through the formal
`vtlxx6502` compiler/runtime, checks independent expected values, builds an
instrumented differential cycle runner, and executes direct and stack-aware
6502 fixtures. It saves generated code bytes, cycle totals, assembler
listings, stdout/stderr/status, and tool versions in the requested directory.
See [`FOLLOWUP.md`](FOLLOWUP.md) for the corrected comparison and measurement
conditions.

## Cost model

The source-side generated instruction bytes are dumped from the actual runtime
compile into the measurement fixture. The emitter templates account for those
bytes: `cc_push_const` emits `LDA #lo; LDX #hi; JSR rt_push` (7 B), register
load/store emits `LDX #index; JSR rt_load_reg/rt_store_reg` (5 B), and each
binary operation emits `JSR rt_add/sub/...` (3 B).

Direct examples use `rt_regs = zp_phase+33`, with each Cell in little-endian
order and a two-byte stride. For A (register 0), the current addresses are
`rt_regs` and `rt_regs+1`; the addresses are private implementation details.
Instruction sizes and NMOS 6502 base cycles are hand-counted for D=0 and zero
page operands. They exclude entry/return and any contract adapter. The
runtime stack is not touched by these fragments. See the issue comment for
the comparison table and the additional value-stack contract cost.

## Scope limits

`sim65 -c` reports whole guest totals. The follow-up runner uses the same image
and source frame in skip/run modes, dumps the generated chunk before the
measurement window, and subtracts a same-image empty-chunk run to remove the
compile, initialization, setup, output-observation, entry, and return costs.
The correction and its scope are recorded in `FOLLOWUP.md`.
