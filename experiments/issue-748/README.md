# Issue #748: NES address experiment

Experimental material only; do not merge this branch into main. The baseline is
`dc8d4784f78de38bc52adf0438a8643e8eae7e47`. Scripts copy and transform the
6502 source from that checkout into `.tmp/issue-748/split`: the transformation
in `map_experiment.py` is the complete experimental compiler/linker diff. It
inserts a compile-only return after `fe_build_driver`, splits segments, and
generates the host adapter, target stubs, startup, vectors and linker config.
The Rust runner uses `mos6502` 0.10.1 to execute the actual 6502 compiler; it
is not a VTLXX compiler. NMI entry is fixture-specific and hardcoded by the
packager; name and type resolution are not implemented.

Requirements: Python 3, ca65/ld65 (tested V2.18, Ubuntu 2.19-1), Rust and
Cargo (tested rustc 1.99.1). Cargo must have access to the locked dependencies.
Run from a clean checkout at the baseline with these experimental files present:

```sh
mkdir -p .tmp/issue-748
python3 experiments/issue-748/fixture.py
python3 experiments/issue-748/map_experiment.py
cargo run --manifest-path experiments/issue-748/runner/Cargo.toml -- .tmp/issue-748/split/split.bin .tmp/issue-748/source.bin .tmp/issue-748/artifact.bin
python3 experiments/issue-748/package_nrom.py
python3 experiments/issue-748/map_nrom128.py
cargo build --offline --manifest-path experiments/issue-748/runner/Cargo.toml --bins
python3 experiments/issue-748/address_cases.py
cargo run --manifest-path experiments/issue-748/runner/Cargo.toml -- --reset .tmp/issue-748/minimal.nes 85DD
cargo run --manifest-path experiments/issue-748/runner/Cargo.toml -- --nmi .tmp/issue-748/minimal.nes
cargo run --manifest-path experiments/issue-748/runner/Cargo.toml -- .tmp/issue-748/split/split.bin .tmp/issue-748/failing-source.bin .tmp/issue-748/failing-artifact.bin; test $? -eq 130
test ! -e .tmp/issue-748/failing-artifact.bin
```

Expected artifact SHA-256 `5029e2994c56c3ca776c9257428c9fa320be4f5f1020fb1e459dfb6382e49f67`,
NROM-256 `9d0d39b16823559d7ab6399974d931000f2e387bcd52cb191ce74f6012f9caa8`.
The final compiler error probe exits with status `$82` (130). Link maps and intermediate assembly
are generated under `.tmp/issue-748`. No build caches or generated ROMs are
required in version control. RESET and NMI probes model flat CPU memory, not
NES PPU, DMA, timing or hardware. The fixed host output sizes and fixture
addresses are specific to this baseline and are not an API.

The NMI tracking experiment accepts an option and source as arguments. It
embeds the option as assembly data at build time, validates it in the host
script, tracks only that name after publication, and returns its entry in the
experimental artifact. Example:

```sh
python3 experiments/issue-748/nmi_probe.py nmi '&=nmix8 [ :=$2003,0 ] &=nmi8 [ :=$2003,1 ]'
```

Expected output includes entry `$8808` and the same ROM wrapper JSR operand.
It is a local PoC, not a host/compiler option API. `-` disables registration.
Other tested arguments (`name`, `source`) are:

| name | source | expected |
| --- | --- | --- |
| nmi | `&=nmi8 [ :=$2003,0 ]` | entry `$8801` |
| - | `&=a8 [ :=$2003,0 ]` | entry 0 |
| nmi | `&=nmix8 [ :=$2003,1 ]` | `$82`, no artifact |
| nmi | `&=nmi [ A=1 ]` | `$82`, no artifact |
| nmi | `&=nmi8 [ :=$2003,0 ] &=nmi8 [ :=$2003,0 ]` | `$82`, no artifact |
| nmi | `&=nmi8 [ :=$2003,0` | `$82`, no artifact |
| nmi | `&=nmi8 [ :=$2003,0 ] @` | `$82`, no artifact |
| nmi | `nmi=() &=nmi8 [ :=$2003,0 ]` | `$84`, no artifact |
| NMI | `A=1` | host rejects invalid name before compilation |

For the split compile-run comparison, create the scratch directories and run:

```sh
mkdir -p .tmp/issue-748-compat/runner/src
python3 experiments/issue-748/compat/setup.py
python3 .tmp/issue-748-compat/map_run.py
python3 experiments/issue-748/compat/fixtures.py
cargo run --offline --manifest-path .tmp/issue-748-compat/runner/Cargo.toml -- .tmp/issue-748-compat/split/split.bin .tmp/issue-748-compat/ok.bin .tmp/issue-748-compat/ok.out
cat .tmp/issue-748-compat/ok.out
cargo run --offline --manifest-path .tmp/issue-748-compat/runner/Cargo.toml -- .tmp/issue-748-compat/split/split.bin .tmp/issue-748-compat/bad.bin .tmp/issue-748-compat/bad.out; test $? -eq 130
```

Expected output is `00` for `?=A ?=@(0)` and error `$82` with zero output
bytes for `?=65 A=1 @`. This split map overlaps host code and target BSS;
success of these fixtures does not establish safety for arbitrary programs.
