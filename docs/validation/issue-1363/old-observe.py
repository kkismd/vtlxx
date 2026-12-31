"""Run archived #1305 oracle against its fixed checkout; add read-only hooks.
Usage: old-observe.py OLD_CHECKOUT MODEL_CHECKOUT CLI OUTPUT MODE
Use the fixed toolchain and MESEN_AGENT from #1305 README.
"""
import csv
import hashlib
import subprocess
import sys
import subprocess
from pathlib import Path

here = Path(__file__).resolve().parent
old = Path(sys.argv.pop(1)).resolve()
assert subprocess.check_output(["git","-C",old,"rev-parse","HEAD"],text=True).strip() == "e00b63d4ad04a750013e53315db75dbe249e1e5f"
subprocess.run(["git","-C",old,"diff","--quiet","HEAD","--","crates/vtlxx","docs/validation/issue-1305"],check=True)
assert subprocess.check_output(["git", "-C", old, "rev-parse", "HEAD"], text=True).strip() == "e00b63d4ad04a750013e53315db75dbe249e1e5f"
subprocess.run(["git", "-C", old, "diff", "--quiet", "HEAD", "--", "docs/validation", "crates/vtlxx"], check=True)
verify = old / "docs/validation/issue-1305/verify.py"
overlay = (here / "old-observe.lua").read_text()
source = verify.read_text()
trace = (verify.parent / "trace.lua").read_text()
# Insert near the oracle's live local variables; preserve all original checks.
site = "local pictures={}"
assert trace.count(site) == 1
trace = trace.replace(site, overlay + "\n" + site)
site = "  last=cyc();lastF=frame();oldState=w;oldCamera=c"
assert trace.count(site) == 1
trace = trace.replace(site, "  comparisonRow()\n" + site)
site = "emu.log('G4C_COMPLETE')"
assert trace.count(site) == 1
trace = trace.replace(site, "emu.log('OBSBATCH '..table.concat(comparisonRows,';'));" + site)
site = '(here/"trace.lua").read_text()'
assert source.count(site) == 1
source = source.replace(site, 'comparison_trace')
# This is a host callback deadline only, not a guest cycle/frame allowance.
site = '"--lua-timeout","60"'
assert source.count(site) == 1
source = source.replace(site, '"--lua-timeout","180"')
scope = dict(__name__="__main__", __file__=str(verify), comparison_trace=trace)
sys.argv[0] = str(verify)
mode = sys.argv[4]
# Execute archived verifier with its original __file__/imports, no checkout edit.
exec(compile(source, str(verify), "exec"), scope)
out = Path(sys.argv[3])
if mode != "hold":
    assert hashlib.sha256((out/"production.nes").read_bytes()).hexdigest() == "1e6d4b61fe2e64c6893e7a3459660c6c4461897b4401c349acca9969b16da1a9"
lines=(out/"trace.txt").read_text().splitlines()
batch,=[line.removeprefix("OBSBATCH ") for line in lines if line.startswith("OBSBATCH ")]
measurements=[list(map(int,row.split(","))) for row in batch.split(";")]
original=list(csv.DictReader((out/"updates.csv").open()))
assert len(measurements)==len(original)=={"win":433,"loss":239,"peak":1,"right":7,"hold":1}[mode]
for game in (1,2):
    ticks=[r[1] for r in measurements if r[0]==game]
    assert ticks==list(range(1,len(ticks)+1)), (game,len(ticks))
with (out/"paired.csv").open("w", newline="") as f:
    w=csv.writer(f,lineterminator="\n")
    w.writerow(("mode","game","tick","pad","prev","camera","window","interval","wall_cycles","game_cycles","game_nmi_cycles","project_cycles","project_nmi_cycles","last_ppu_frame","last_ppu_scanline","last_ppu_dot","vblank_remaining","nmi_cycles_in_wall","old_commit_interval","old_commit_wall","old_fresh_wait","old_net","old_commit_margin"))
    for m,o in zip(measurements,original,strict=True):
        assert m[:2]==[int(o["game"]),int(o["tick"])]
        assert m[4]==int(o["interval"])
        w.writerow([mode,*m[:4],o["camera"],o["window"],*m[4:],*[o[k] for k in ("interval","wall","wait","net","VBlank")]])
blank=[line.removeprefix("OBSBLANK ").split(",") for line in lines if line.startswith("OBSBLANK ")]
assert len(blank)==(2 if mode in ("peak","hold") else 5)
with (out/"blank.csv").open("w",newline="") as f:
    w=csv.writer(f,lineterminator="\n")
    w.writerow(("game","tick","blank_cycles","off_cycle"))
    w.writerows(blank)
