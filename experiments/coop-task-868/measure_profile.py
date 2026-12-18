"""Host-side opcode-boundary profiler; no measured ROM instruction added."""
import re
from pathlib import Path


def script(out, symbols, case):
    start = symbols["coop_start"]
    listing = (out / ("continuation.lst" if case == 14 else "control.lst")).read_text()
    # Actual emitted source rows only. Continuation rows of a macro inherit it.
    rows = {}
    for line in listing.splitlines():
        m = re.match(r"^([0-9A-F]{6})r +[12]  [0-9A-F]{2} .{9} +(\S.*)", line)
        if not m:
            continue
        pc = start + int(m[1], 16)
        op = m[2].strip().lower()
        if pc < start or (case == 14 and pc < symbols["entry0"]):
            continue
        if case == 15 and pc < symbols["entry0"]:
            continue
        if op.startswith("lda tick"):
            tag = "stall"
        elif op.startswith(("push_cell 1","push_cell 60","push_cell 30","waitfor","jsr coop_wait","jmp","inc game","jsr inner","rts")):
            tag = "manage"
        elif op.startswith(("push_cell","ldx #0","dec rt_depth","jsr rt_")):
            tag = "work"
        else:
            continue
        rows[pc] = tag
    # Only classify transitions: helper code inherits its call site's class.
    defs = ["local classes={}"]
    for pc, name in sorted(rows.items()):
        defs.append(f'classes[{pc}]="{name}"')
    return "\n".join(defs)+"\n"+Path(__file__).with_name("profile.lua").read_text()
