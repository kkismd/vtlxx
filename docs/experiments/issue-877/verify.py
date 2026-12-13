#!/usr/bin/env python3
"""Run ordinary VTLXX equivalents and check independent expected results."""

import argparse
import pathlib
import re
import struct
import subprocess
import tempfile


CASES = [
    ("low-read", "A=$1234 B=A&$00FF ?=B", "52"),
    (
        "high-read-zero",
        "A=$0000 B=((A&$FF00)/256)&255 ?=B",
        "0",
    ),
    ("high-read-1234", "A=$1234 B=((A&$FF00)/256)&255 ?=B", "18"),
    ("high-read-7fff", "A=$7FFF B=((A&$FF00)/256)&255 ?=B", "127"),
    ("high-read-8000", "A=$8000 B=((A&$FF00)/256)&255 ?=B", "128"),
    ("high-read-abcd", "A=$ABCD B=((A&$FF00)/256)&255 ?=B", "171"),
    ("high-read-ffff", "A=$FFFF B=((A&$FF00)/256)&255 ?=B", "255"),
    ("low-constant-store", "A=$1234 A=(A&$FF00)|1 ?=A", "4609"),
    ("high-constant-store", "A=$1234 A=(A&$00FF)|$0100 ?=A", "308"),
    (
        "different-cell-copy",
        "A=$1234 B=$ABCD A=(A&$FF00)|(B&$00FF) ?=A ?=\",\" ?=B",
        "4813,-21555",
    ),
    ("same-cell-copy", "A=$1234 A=(A&$00FF)*257 ?=A", "13364"),
    (
        "low-increment-wrap",
        "A=$12FF A=(A&$FF00)|((A+1)&$00FF) ?=A",
        "4608",
    ),
    ("store-truncate-256", "A=$1234 A=(A&$FF00)|(256&$00FF) ?=A", "4608"),
    ("store-negative-minus-one", "A=$1234 A=(A&$FF00)|(-1&$00FF) ?=A", "4863"),
    ("full-width-evaluation", "A=255 A=(A+1)/2 ?=A", "128"),
    (
        "partial-rhs-full-width-evaluation",
        "A=$00FF A=(A&$FF00)|(((A&$00FF)+1)/2) ?=A",
        "128",
    ),
]

STACK_CASES = [
    ("stack-capacity-16", "~=0 " * 16, 0, b""),
    ("stack-underflow", "A=~", 1, b""),
    ("stack-overflow-17", "~=0 " * 17, 2, b""),
    ("stack-merge-constant-depth-15", "~=0 " * 15 + "A=(A&$FF00)|1", 2, b""),
    ("stack-simple-rhs-depth-15", "~=0 " * 15 + "A=1", 0, b""),
    ("stack-simple-rhs-depth-16", "~=0 " * 16 + "A=1", 2, b""),
]

CYCLE_CASES = [
    ("B=AL", "B=A&$00FF", 0, 20),
    ("B=AH", "B=((A&$FF00)/256)&255", 1, 40),
    ("AL=1", "A=(A&$FF00)|1", 2, 30),
    ("AH=1", "A=(A&$00FF)|$0100", 3, 30),
    ("AL=BL", "A=(A&$FF00)|(B&$00FF)", 4, 38),
    ("AH=AL", "A=(A&$00FF)*257", 5, 30),
    ("AL=AL+1", "A=(A&$FF00)|((A+1)&$00FF)", 6, 48),
]


FRONTEND_SOURCES = [
    "docs/experiments/issue-877/cycle_runner.s",
    "crates/vtlxx/6502/target/zp_layout.s",
    "crates/vtlxx/6502/frontend/basic.s",
    "crates/vtlxx/6502/frontend/source.s",
    "crates/vtlxx/6502/compiler/session.s",
    "crates/vtlxx/6502/compiler/arena.s",
    "crates/vtlxx/6502/compiler/emitter.s",
    "crates/vtlxx/6502/compiler/owner.s",
    "crates/vtlxx/6502/compiler/binding.s",
    "crates/vtlxx/6502/runtime/state.s",
    "crates/vtlxx/6502/runtime/primitives.s",
    "crates/vtlxx/6502/runtime/arithmetic.s",
    "crates/vtlxx/6502/target/sim65_adapter.s",
]

BRIDGE_SOURCES = [
    "docs/experiments/issue-877/stack_bridge.s",
    "docs/experiments/issue-877/bridge_adapter.s",
    "crates/vtlxx/6502/target/zp_layout.s",
    "crates/vtlxx/6502/runtime/state.s",
]


def assemble_link(sources, root, name, include_runtime_lib=True, probe=False):
    objects = []
    for index, source in enumerate(sources):
        obj = root / f"{name}-{index}.o"
        cmd = ["ca65", "-t", "sim6502", "-l", str(root / f"{name}-{index}.lst")]
        if probe and source.endswith("runtime/state.s"):
            cmd += ["-D", "RT_TEST_PROBE"]
        cmd += [source, "-o", str(obj)]
        run = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
        if run.returncode:
            raise RuntimeError(f"{cmd}: {run.stderr.decode(errors='replace')}")
        objects.append(obj)
    output = root / f"{name}.prg"
    cmd = ["ld65", "-t", "sim6502", "-o", str(output)] + [str(x) for x in objects]
    if include_runtime_lib:
        cmd.append("sim6502.lib")
    run = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    if run.returncode:
        raise RuntimeError(f"{cmd}: {run.stderr.decode(errors='replace')}")
    return output


def sim65_cycles(image, input_bytes, expected_status=0):
    run = subprocess.run(
        ["sim65", "-c", "-x", "200000000", str(image)],
        input=input_bytes,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    output = run.stdout + run.stderr
    match = re.search(rb"(\d+) cycles", output)
    if run.returncode != expected_status or not match:
        raise RuntimeError(f"sim65 failed/status missing: {run.returncode} {output!r}")
    return int(match.group(1)), run


def framed(source, case_id, run_flag):
    encoded = source.encode("ascii")
    return struct.pack("<H", len(encoded)) + encoded + bytes([case_id, run_flag])


def measure_frontend_cycles(root):
    image = assemble_link(FRONTEND_SOURCES, root, "frontend-cycle")
    rows = []
    empty_source = ""
    empty_skip, empty_skip_run = sim65_cycles(image, framed(empty_source, 0, 0))
    empty_run, empty_run_result = sim65_cycles(image, framed(empty_source, 0, 1))
    fixed_overhead = empty_run - empty_skip
    if empty_run_result.stdout[:1] != b"\x60":
        raise AssertionError("empty completed chunk was not a single RTS")
    (root / "cycle-calibration-skip.stdout").write_bytes(empty_skip_run.stdout)
    (root / "cycle-calibration-run.stdout").write_bytes(empty_run_result.stdout)
    (root / "cycle-calibration.csv").write_text(
        f"empty_skip_total,empty_run_total,fixed_delta\n{empty_skip},{empty_run},{fixed_overhead}\n",
        encoding="ascii",
    )
    for label, source, case_id, generated_bytes in CYCLE_CASES:
        baseline, baseline_run = sim65_cycles(image, framed(source, case_id, 0))
        total, run = sim65_cycles(image, framed(source, case_id, 1))
        # Calibrate the same wrapper/driver overhead using an empty one-RTS
        # chunk on the same binary, removing layout-sensitive branch timing.
        operation_cycles = total - baseline - fixed_overhead
        if operation_cycles <= 0:
            raise AssertionError(f"invalid cycle delta for {label}: {total} - {baseline}")
        chunk_bytes = generated_bytes + 1  # completed top-level chunk also emits RTS
        generated = run.stdout[:chunk_bytes]
        baseline_generated = baseline_run.stdout[:chunk_bytes]
        if len(generated) != chunk_bytes or generated != baseline_generated:
            raise AssertionError(f"generated code dump mismatch for {label}")
        (root / f"cycle-{case_id}-generated.bin").write_bytes(generated)
        rows.append((label, generated_bytes, operation_cycles, baseline, total, generated.hex()))
        (root / f"cycle-{case_id}-source.vtl").write_text(source, encoding="ascii")
        (root / f"cycle-{case_id}-skip.stdout").write_bytes(baseline_run.stdout)
        (root / f"cycle-{case_id}-skip.stderr").write_bytes(baseline_run.stderr)
        (root / f"cycle-{case_id}-run.stdout").write_bytes(run.stdout)
        (root / f"cycle-{case_id}-run.stderr").write_bytes(run.stderr)
        (root / f"cycle-{case_id}-baseline.txt").write_text(f"{baseline}\n")
        (root / f"cycle-{case_id}-total.txt").write_text(f"{total}\n")
    summary = ["operation,generated_body_bytes,operation_cycles,skip_total,run_total,generated_chunk_hex"]
    summary.extend(",".join(map(str, row)) for row in rows)
    (root / "ordinary-cycle-measurements.csv").write_text("\n".join(summary) + "\n", encoding="ascii")
    return rows, fixed_overhead


def measure_bridge(root):
    image = assemble_link(BRIDGE_SOURCES, root, "stack-bridge", probe=True)
    results = []
    bridge_measurements = []
    for case_id, name, expected_status in [
        (0, "read-low-depth-0", 0),
        (1, "read-high-depth-0", 0),
        (2, "read-low-depth-15", 0),
        (3, "read-overflow-depth-16", 2),
        (4, "store-low-depth-2", 0),
        (5, "store-underflow-depth-0", 1),
        (6, "store-high-depth-2", 0),
    ]:
        baseline_cycles, baseline = sim65_cycles(image, bytes([case_id, 0]))
        operation_cycles, operation = sim65_cycles(
            image, bytes([case_id, 1]), expected_status=expected_status
        )
        (root / f"bridge-{case_id}-skip.stdout").write_bytes(baseline.stdout)
        (root / f"bridge-{case_id}-skip.stderr").write_bytes(baseline.stderr)
        (root / f"bridge-{case_id}-run.stdout").write_bytes(operation.stdout)
        (root / f"bridge-{case_id}-run.stderr").write_bytes(operation.stderr)
        (root / f"bridge-{case_id}-skip.status").write_text(f"{baseline.returncode}\n")
        (root / f"bridge-{case_id}-run.status").write_text(f"{operation.returncode}\n")
        if case_id in (3, 5):
            ok = baseline.returncode == 0 and operation.returncode == expected_status
            print(f"{name}: {'PASS' if ok else 'FAIL'} status={operation.returncode}")
            results.append((name, None, ok))
        else:
            # Skip path takes BEQ (3cy); operation path takes BNE (2cy),
            # JSR selector (6cy), and two post-call instructions (7cy).
            # Delta is helper-body + 12; add the helper's own JSR (6cy).
            helper_call_cycles = operation_cycles - baseline_cycles - 1
            ok = operation.returncode == 0
            print(f"{name}: {'PASS' if ok else 'FAIL'} helper_call={helper_call_cycles} cycles totals={baseline_cycles}/{operation_cycles}")
            results.append((name, helper_call_cycles, ok))
            bridge_measurements.append((name, helper_call_cycles, baseline_cycles, operation_cycles))
        if not ok:
            raise AssertionError(f"stack bridge failed {name}")

    for case_id, mode, expected_status, name in [
        (0, 2, 0, "read-low-values"),
        (1, 2, 0, "read-high-zero-extension"),
        (2, 2, 0, "read-depth-15-retains-stack"),
        (4, 2, 0, "store-low-retains-lower-stack"),
        (6, 2, 0, "store-high-retains-lower-stack"),
        (7, 2, 0, "store-256-keeps-low-byte"),
        (8, 2, 0, "store-minus-one-keeps-low-byte"),
        (9, 2, 0, "store-at-depth-16-consumes-top"),
    ]:
        _, run = sim65_cycles(image, bytes([case_id, mode]))
        (root / f"bridge-{case_id}-assert.stderr").write_bytes(run.stderr)
        (root / f"bridge-{case_id}-assert.status").write_text(f"{run.returncode}\n")
        if run.returncode != expected_status:
            raise AssertionError(f"stack bridge assertion failed {name}: {run.returncode}")
        print(f"{name}: PASS")
    lines = ["operation,helper_call_cycles,skip_total,run_total"]
    lines.extend(",".join(map(str, row)) for row in bridge_measurements)
    (root / "stack-bridge-measurements.csv").write_text("\n".join(lines) + "\n", encoding="ascii")
    return results


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--keep", type=pathlib.Path)
    parser.add_argument(
        "--binary", type=pathlib.Path, default=pathlib.Path("target/debug/vtlxx6502")
    )
    args = parser.parse_args()
    binary = args.binary.resolve()
    if not binary.is_file():
        raise SystemExit(f"missing {binary}; run cargo build -p vtlxx --bin vtlxx6502")

    if args.keep:
        args.keep.mkdir(parents=True, exist_ok=True)
        root = args.keep
    else:
        root = pathlib.Path(tempfile.mkdtemp(prefix="vtlxx-issue-877-"))
    failures = []
    for name, source, expected in CASES:
        source_path = root / f"{name}.vtl"
        stdout_path = root / f"{name}.stdout"
        stderr_path = root / f"{name}.stderr"
        status_path = root / f"{name}.status"
        source_path.write_text(source, encoding="ascii")
        run = subprocess.run(
            [str(binary), str(source_path), "--seed", "0"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        stdout_path.write_bytes(run.stdout)
        stderr_path.write_bytes(run.stderr)
        status_path.write_text(f"{run.returncode}\n", encoding="ascii")
        ok = run.returncode == 0 and run.stdout.decode() == expected
        print(f"{name}: {'PASS' if ok else 'FAIL'} expected={expected!r} got={run.stdout!r} status={run.returncode}")
        if not ok:
            failures.append(name)

    for name, source, expected_status, expected_stdout in STACK_CASES:
        source_path = root / f"{name}.vtl"
        source_path.write_text(source, encoding="ascii")
        run = subprocess.run(
            [str(binary), str(source_path), "--seed", "0"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        (root / f"{name}.stdout").write_bytes(run.stdout)
        (root / f"{name}.stderr").write_bytes(run.stderr)
        (root / f"{name}.status").write_text(f"{run.returncode}\n", encoding="ascii")
        ok = run.returncode == expected_status and run.stdout == expected_stdout
        print(f"{name}: {'PASS' if ok else 'FAIL'} expected_status={expected_status} got_status={run.returncode}")
        if not ok:
            failures.append(name)

    cycle_rows, fixed_overhead = measure_frontend_cycles(root)
    print(f"ordinary-runtime-cycle-window (sim65 total delta minus calibrated empty-driver overhead {fixed_overhead}):")
    for label, code_bytes, cycles, baseline, total, code_hex in cycle_rows:
        print(f"{label}: generated_body={code_bytes} B operation={cycles} cycles totals={baseline}/{total} code={code_hex}")

    bridge_rows = measure_bridge(root)

    direct_obj = root / "direct.o"
    direct_prg = root / "direct.prg"
    commands = [
        ["ca65", "-t", "sim6502", "-l", str(root / "direct.lst"), "docs/experiments/issue-877/direct.s", "-o", str(direct_obj)],
        ["ld65", "-t", "sim6502", "-o", str(direct_prg), str(direct_obj), "sim6502.lib"],
        ["sim65", "-c", "-x", "200000000", str(direct_prg)],
    ]
    for index, command in enumerate(commands):
        run = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
        (root / f"direct-{index}.stdout").write_bytes(run.stdout)
        (root / f"direct-{index}.stderr").write_bytes(run.stderr)
        (root / f"direct-{index}.status").write_text(f"{run.returncode}\n", encoding="ascii")
        if run.returncode:
            failures.append(f"direct-command-{index}")
    print("direct-6502-assertions: " + ("PASS" if not any(name.startswith("direct-") for name in failures) else "FAIL"))
    print("stack-bridge-measurements: " + ", ".join(f"{name}={cycles}" for name, cycles, _ok in bridge_rows if cycles is not None))
    versions = []
    for tool in [["ca65", "--version"], ["ld65", "--version"], ["sim65", "--version"], ["cargo", "--version"], ["rustc", "--version"]]:
        result = subprocess.run(tool, capture_output=True, text=True, check=True)
        versions.append(result.stdout.strip() or result.stderr.strip())
    (root / "tool-versions.txt").write_text("\n".join(versions) + "\n", encoding="utf-8")
    print(f"evidence: {root.resolve()}")
    if failures:
        raise SystemExit("failed cases: " + ", ".join(failures))


if __name__ == "__main__":
    main()
