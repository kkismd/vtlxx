# Issue #877 follow-up experiment

This report corrects the first experiment. The original issue comment remains
as history; its high-byte formula, ordinary-expression byte counts, and direct
byte counts are superseded here.

## Baseline and environment

- `main` and the experiment branch were checked before the follow-up;
  `main` remains `7b3f2abadfda3d0b5c486d0bf27e7da686b1de90`.
- Review target before corrections: `f119daf4f082ff3b7cb8c236bea2d7b12124999d`.
- Linux x86_64; ca65/ld65/sim65 V2.18 (Ubuntu 2.19-1), Cargo 1.99.1,
  rustc 1.99.1. Exact version output is saved as `tool-versions.txt`.
- Run `cargo build -p vtlxx --bin vtlxx6502`, then
  `python3 docs/experiments/issue-877/verify.py --keep /tmp/issue-877-followup`.
  The keep directory contains generated machine-code bytes, assembler
  listings, per-run cycle totals, stdout/stderr/status, CSV summaries, and
  tool versions.

## Corrections and semantic checks

The first upper-byte formula added sign compensation incorrectly for positive
raw Cells. Use `B=((A&$FF00)/256)&255`: signed division may return a negative
quotient when bit 15 is set, and `&255` maps it to the unsigned upper byte.
Each grouping is intentional under the existing left-to-right expression
parser. The formal compiler/runtime produced the following independent
expected values:

| A raw value | Expected B | Result |
|---|---:|---|
| `$0000` | 0 | pass |
| `$1234` | 18 | pass |
| `$7FFF` | 127 | pass |
| `$8000` | 128 | pass |
| `$ABCD` | 171 | pass |
| `$FFFF` | 255 | pass |

The corrected source uses `A=(A&$FF00)|1` for low-byte constant storage and
`A=(A&$00FF)|$0100` for high-byte storage. Other comparisons retain their
necessary masks: different-Cell copy must discard the source high byte,
same-Cell copy duplicates a low byte with `*257`, and increment must preserve
the original high byte while selecting the updated low byte.

All ordinary-source checks passed: low/high reads, both partial stores,
different-Cell and same-Cell copies, `$FF` wrap, storage of 256 and -1, and
full-width evaluation. The dedicated partial-RHS case starts from `$00FF` and
evaluates `(low+1)/2` before merging; its independent result is 128. An
implementation that truncates the intermediate 256 to 8 bits would produce
0, so this case distinguishes final-store truncation from an intermediate
truncation.

The corrected `direct.s` also passed independent assertions for zero extension
from negative `$ABCD`, the retained byte on both partial stores, source-byte
preservation during same-Cell copy, no carry into the other byte on increment,
the low bytes of 256 and -1, and the full-width ordinary-expression case in the
formal CLI fixture. In particular, the AH read starts from exactly `A=$ABCD`.

## Bytes and cycles

The ordinary byte counts are taken from the actual emitted chunk bytes dumped
after `fe_compile_only`; each dump includes the generated chunk's final RTS,
which is excluded from the table's statement-body count. The saved `.bin`
files contain the raw chunk including that RTS. The table also matches the
current emitter template sizes: register load/store 5 B, pushed constant 7 B,
and runtime-operation call 3 B.

Ordinary execution cycles are measured by sim65, not statically estimated.
For each row the runner compiles the same source frame twice in one executable:
one run skips the completed driver and the other executes it. `rt_init`, case
setup, source frame, generated-code dump, runtime-input reads, process exit,
and compilation are identical in both runs. Their totals are subtracted. A
same-image empty source run measures the fixed skip/run/driver delta (28 cycles
here); subtracting it leaves the generated statement chunk body, including
its calls to existing runtime helpers. No output or assertions run inside this
timed body. Thus compile, initialization, output observation, and top-level
driver/chunk call and return costs are excluded. The code dump is performed
before the timed run and is common to both paths.

| Operation | Current ordinary chunk bytes | Ordinary body cycles (measured) | Direct instruction bytes | Direct cycles (static) |
|---|---:|---:|---:|---:|
| `B=AL` | 20 | 345 | 8 | 11 |
| `B=AH` | 40 | 1926 | 8 | 11 |
| `AL=1` | 30 | 531 | 4 | 5 |
| `AH=1` | 30 | 531 | 4 | 5 |
| `AL=BL` | 38 | 741 | 4 | 6 |
| `AH=AL` | 30 | 1212 | 4 | 6 |
| `AL=AL+1` | 48 | 941 | 2 | 5 |

Direct instruction layouts (each `zp` address is a 2-byte operand):

```asm
; B=AL / B=AH: 8 B, 11 cycles
LDA A_LOW_OR_HIGH    ; 2 B, 3 cycles
STA B_LOW            ; 2 B, 3 cycles
LDA #0               ; 2 B, 2 cycles
STA B_HIGH           ; 2 B, 3 cycles

; AL=1 / AH=1: 4 B, 5 cycles
LDA #1               ; 2 B, 2 cycles
STA A_SELECTED       ; 2 B, 3 cycles

; AL=BL / AH=AL: 4 B, 6 cycles
LDA SOURCE_BYTE      ; 2 B, 3 cycles
STA TARGET_BYTE      ; 2 B, 3 cycles

; AL=AL+1: 2 B, 5 cycles
INC A_LOW            ; 2 B, 5 cycles
```

The direct values are instruction-level NMOS 6502 counts for zero-page
operands, not emulator timing observations. Setup and assertion code in
`direct.s` is excluded. The assembler listing is retained by the reproduction
script.

### Stack-connected helpers (方式C)

The experiment added only two primitive shapes for A; it did not connect them
to a frontend or emitter:

| Primitive | Stack effect | Resident helper code | Callsite | Measured invocation cycles |
|---|---|---:|---:|---:|
| Push zero-extended A.low or A.high | `( -- byte )` | 7 B per fixed-byte entry | 3 B | 65 |
| Store top low byte to A.low or A.high | `( value -- )` | 18 B per fixed-byte entry | 3 B | 53 |

The low/high entries are separate in this prototype. Existing `rt_push` and
`rt_need_one` are reused and are not included in incremental resident CODE;
their runtime cycles are included in the measured invocation. Thus all four
fixed A entries would occupy 50 B resident helper CODE plus 12 B of callsites
when all are used. The 50 B helper total and 3 B per callsite are distinct
costs; this is not a projection for all 26 registers.

Read measurements at initial depths 0 and 15 both cost 65 cycles, increase
depth by one, zero-extend the result, and retain prior values. At depth 16,
read reports the existing overflow status 2. Store measurements at depth 2
cost 53 cycles, consume exactly one Cell, write only its low byte, and retain
the lower sentinel. A full depth-16 store also succeeds and leaves depth 15.
Top values `$0100` and `$FFFF` store `$00` and `$FF` respectively. At depth 0,
store reports underflow status 1 and the probe confirms the target and depth
remain unchanged. Error-path probes run outside the success timing window.

The successful helper cycle windows were measured by run/skip total difference
with the same stack setup in both modes. The helper dispatch has one
mode-branch cycle of difference; correcting that gives 65/53 cycles including
the 6-cycle caller JSR. The helper bodies therefore account for 59/47 cycles.
The helper call uses additional hardware-stack space: read has the JSR return
plus `rt_push`'s two temporary PHA bytes; store has the helper JSR plus nested
`rt_need_one` JSR (four bytes beyond its caller's existing return frame).
Neither helper adds runtime ZP, BSS, or scratch.

## Stack semantics and equivalence

The static peak-depth estimates below count additional value-stack Cells
above the statement's starting depth. They are not timed measurements or
guarantees about a future compiler's lowering.

| Operation | Ordinary mask/merge peak | Candidate byte-operation peak |
|---|---:|---:|
| Read to B | 2 | 1 |
| Constant partial store | 2 | 1 |
| Different-Cell byte copy | 3 | 1 |
| Same-Cell byte copy | 2 | 1 |
| Low-byte increment | 3 | 2 |

The corrected mask/merge forms and the candidate AH/AL forms need not have
the same peak value-stack depth. For example, at starting depth 15,
`A=(A&$FF00)|1` fails with overflow because the left masked value remains on
the stack while the constant is pushed. Ordinary `A=1` succeeds at depth 15,
and the stack-connected partial-store primitive can consume one RHS Cell at
depth 16. The experiment confirms these cases. Therefore the source-level
partial operation has its own stack behavior; the cheaper RHS depth does not
prove a transparent optimization of the old mask/merge statement. A future
semantics decision must preserve the specified `( -- )` partial-write stack
effect and its error ordering.

## Assessment and limits

Corrected ordinary formulas materially reduce the first report's byte gap:
for example, constant partial stores are 30 B, not 40/67 B. Direct fragments
remain very short, but omit the normal stack effect. The stack-aware primitives
cost 65 cycles to push a selected byte or 53 cycles to consume/store a Cell;
they do not by themselves implement complete statements, RHS evaluation, or
all target registers. The ordinary body measurements show the expected
runtime-helper cost (especially signed high-byte extraction and multiply-based
same-Cell copy), but they are not total language-level comparisons against a
fully connected AH/AL implementation.

Recommendation: keep AH/AL as a plausible narrow operation candidate, but do
not adopt syntax or choose helper versus direct emission from this experiment
alone. A helper reuses stack validation and update semantics with small
per-entry code, while direct inline bytes are smaller before stack connection.
Full stack-connected statement cycles, a generic multi-register helper,
hardware-stack high-water across production call paths, and Rust integration
remain unmeasured. No parser, emitter, runtime production file, Rust reference,
formal test, CI, storage layout, or implementation PR was changed.
