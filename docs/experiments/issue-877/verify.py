#!/usr/bin/env python3
"""Run ordinary VTLXX equivalents and check independent expected results."""

import argparse
import pathlib
import subprocess
import tempfile


CASES = [
    ("low-read", "A=$1234 B=A&$00FF ?=B", "52"),
    (
        "high-read-positive",
        "A=$ABCD B=((A&$7F00)/256)+((A&$8000)/256)+256 ?=B",
        "171",
    ),
    (
        "high-read-negative-cell",
        "A=$FEDC B=((A&$7F00)/256)+((A&$8000)/256)+256 ?=B",
        "254",
    ),
    ("low-constant-store", "A=$1234 A=(A&$FF00)|(1&$00FF) ?=A", "4609"),
    ("high-constant-store", "A=$1234 A=(A&$00FF)|((1&$00FF)*256) ?=A", "308"),
    (
        "different-cell-copy",
        "A=$1234 B=$ABCD A=(A&$FF00)|(B&$00FF) ?=A ?=B",
        "4813-21555",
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
]

STACK_CASES = [
    ("stack-capacity-16", "~=0 " * 16, 0, b""),
    ("stack-underflow", "A=~", 1, b""),
    ("stack-overflow-17", "~=0 " * 17, 2, b""),
]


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

    direct_obj = root / "direct.o"
    direct_prg = root / "direct.prg"
    commands = [
        ["ca65", "-t", "sim6502", "docs/experiments/issue-877/direct.s", "-o", str(direct_obj)],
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
    print(f"evidence: {root.resolve()}")
    if failures:
        raise SystemExit("failed cases: " + ", ".join(failures))


if __name__ == "__main__":
    main()
