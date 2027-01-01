#!/usr/bin/env bash
# Run with "bash reproduce.sh /abs/path/to/a/new/output [full|smoke]".
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
export REPO="$(git -C "$here" rev-parse --show-toplevel)"
: "${MESEN:?set MESEN to the Mesen Agent v0.1.0 executable}"
export MESEN="$(realpath "$MESEN")" PYTHONDONTWRITEBYTECODE=1
U="$REPO/crates/ugk"; T="$U/tests"; P="$U/examples/maze-scroll"
if [[ -z ${CLI:-} ]]; then (cd "$U" && cargo build --workspace --locked); CLI="${CARGO_TARGET_DIR:-$U/target}/debug/ugk6502"; fi
export CLI="$(realpath "$CLI")"
test "$#" -ge 1; test ! -e "$1"; mkdir -p "$1"
W="$(realpath "$1")"; cd "$W"; export C1_TREE="$W/c1"; mkdir -p c1 products baseline
base=a510c74aa9c91fccaecffe899f7ae7f2a93f85b5
git -C "$REPO" archive "$base" -- crates/ugk/examples/maze-scroll crates/ugk/tests docs/validation/issue-1305 docs/validation/issue-1377 | tar -x -C c1
cp "$REPO/crates/vtlxx/examples/nes/maze-scroll/maze-scroll.vtl" baseline/reference.vtl
echo '18f0b4c8d66915ff04534432b3c5474ddf544df203831c631eadedab807fbbed  baseline/reference.vtl' | sha256sum -c -
test "$(sha256sum "$MESEN" | cut -c1-64)" = 95bcda9d4ff6428937183093386d993649c2d740273871ced78217d3d8f234d0
cp -r "$here"/{timing,faults,natural,verification,display} .
cp "$T/ug05_top_video.lua" natural/oracle.lua
cp "$T/ug05-sweep.ugk" display/sweep.ugk
for entry in maze play; do
  "$CLI" compile "$P/$entry.ugk" --format nes --mirroring vertical --chr-bin "$P/maze-scroll.chr" -o "products/$entry.nes"
  "$CLI" compile "$P/$entry.ugk" --format prg -o "products/$entry.prg"
done
old="$C1_TREE/crates/ugk/examples/maze-scroll"
"$CLI" compile "$old/maze.ugk" --format nes --mirroring vertical --chr-bin "$old/maze-scroll.chr" -o baseline/C1.nes
cat <<'EOF' | sha256sum -c -
368cd17c12c48c5ec40c6793607e085052cde41c6924e32a56156da9c684ee1c  products/maze.nes
c0fdd05e2f4a3ef2e3755fc2d04d56fc823027243870a06021227998f94b264e  products/maze.prg
48ba040f3d4afb258f36cbd3ec72fe2d081eebf1c9cbd3ea6d4d381c7123ec9b  products/play.nes
2d2bcc9d7b5a3dbe8b0c7d784ded879f7167056cb202a9d2c9b39d7004f4145b  products/play.prg
c41713d52d076989097e9faafdd2cdd4a49eddae8ef534329d33527289c9810d  baseline/C1.nes
EOF
(cd timing; TRACE="$PWD/bus.csv" "$MESEN" ../products/maze.nes --home home --lua-allow-io --frames 250 --lua bus.lua --timeout 100 >bus.log; python3 check.py >results.txt; python3 fg.py ../products/maze.prg >fg.tsv)
TRACE="$W/faults/trace.csv" "$MESEN" products/maze.nes --home faults/home --lua-allow-io --frames 160 --lua faults/game.lua --timeout 90 >faults/log.jsonl
python3 faults/check.py
python3 faults/mutants.py
python3 "$here/initial_c1.py" "$MESEN"
python3 display/display.py peak "$CLI" "$MESEN" --rom products/maze.nes
python3 "$here/steady/run.py" baseline/C1.nes products/maze.nes "$MESEN" baseline/reference.vtl steady
cmp "$here/steady.csv" steady/results.csv
case ${2:-full} in full) ;; smoke) exit 0 ;; *) echo "expected full or smoke" >&2; exit 2 ;; esac
for mode in win loss; do python3 natural/build_observer.py products/maze.nes "$mode" "natural/$mode-ledger" --run; done
for m in win loss; do cmp "$here/records/$m.csv" "natural/$m-ledger/observations.csv"; done
for size in full crop; do cmp "$here/records/play-$size.png" "natural/win-ledger/play-$size.png"; done
python3 natural/summarize.py >natural/summary.log
python3 natural/scene_negatives.py
python3 display/display.py sweep "$CLI" "$MESEN"
python3 display/hud_crowd.py "$CLI" "$MESEN"
python3 verification/poll_cpu.py | tee verification/poll-cpu.log
python3 verification/phase_check.py
python3 verification/ownership.py products/maze.nes
"$MESEN" products/maze.nes --home verification/reset-home --frames 310 --lua verification/game-reset.lua --timeout 100 >verification/game-reset.log
python3 - <<'RESET'
import json
from pathlib import Path
events = [json.loads(s) for s in Path("verification/game-reset.log").read_text().splitlines() if s]
log = next(e for e in events if e.get("event") == "lua_log")
assert events[-1]["ok"] and not log["error_count"] and "PASS active game -> emulator RESET" in log["text"], log
RESET
cd "$U"
ca65 -g -I asm asm/compiler.s -o "$W/verification/locals.o"
ld65 -C asm/product.cfg "$W/verification/locals.o" -Ln "$W/verification/locals.lbl" -o "$W/verification/compiler.bin"
img="$W/verification/compiler.bin"
python3 tests/probe_ug05_scene_cpu.py "$img" "$W/products/maze.nes" "$W/verification/locals.lbl"
for kind in calls storage elements rom words widths mmio ug03 nmi; do python3 "tests/probe_$kind.py" "$img" "$CLI"; done
python3 tests/probe_reset.py "$CLI"
for kind in terrain movement game; do python3 "tests/probe_ug05_$kind.py" "$CLI" "$img" "$W/baseline/reference.vtl"; done
python3 tests/probe_ug04.py "$CLI" "$MESEN" "$W/verification/ug04"
for kind in display scenes; do python3 "tests/probe_ug05_$kind.py" "$CLI" "$MESEN" "$W/baseline/reference.vtl" "$W/full-$kind"; done
