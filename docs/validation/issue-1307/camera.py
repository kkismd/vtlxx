"""Sweep the shipping procedure bodies via a test-only root driver. No game build depends on this."""
from pathlib import Path
import hashlib
import os
import re
import subprocess
import sys

here = Path(__file__).resolve().parent
root = here.parents[2]
archive, cli, out = map(lambda p: Path(p).resolve(), sys.argv[1:4])
assert subprocess.check_output(["git","-C",archive,"rev-parse","HEAD"],text=True).strip()=="ee778d7cccb27154140a8dc79bae83db88ec8b9a"
subprocess.run(["git","-C",archive,"diff","--quiet","HEAD","--","experiments","crates/vtlxx/tests/common","crates/vtlxx/examples/nes/maze"],check=True)
sys.dont_write_bytecode=True
sys.path[:0]=[str(archive/"experiments/maze-scroll-perf-875/hit-x-first"),str(here.parent/"issue-1304"),str(root/"crates/vtlxx/tests/common")]
import product
from build import build
from nes_runner import execute
import json

g=product.g
out.mkdir(parents=True,exist_ok=False)
sample=root/"crates/vtlxx/examples/nes/maze-scroll/maze-scroll.vtl"
source=sample.read_text()
definitions,driver=source.split("apuinit=() enable=()\n")
assert driver.strip()=="*=1 [ text=0 play=() text=@(.PHASE) ]"
real=out/"shipping.nes"
subprocess.run([cli,sample,"-o",real],check=True)
image=real.read_bytes()
assert hashlib.sha256(image).hexdigest()=="1e6d4b61fe2e64c6893e7a3459660c6c4461897b4401c349acca9969b16da1a9"
def make(name, body):
    return build(out/name,cli,definitions.replace(";@chr maze-scroll.chr",";@chr maze.chr")+body,root,archive,g)
names=re.findall(r"^\s*&=(\w+)(?:,8)?\s*\[",definitions,re.M)
assert len(names)==64
meta=make("map"," ".join(n+"=()" for n in names)+"\n")
j=3*names.index("notify")
width=3*len(names)
mapping=meta['data']

nmi_operand=16+meta["labs"]["nes_nmi_operand"]-0x8000
end,=(i for i in range(len(mapping)-width) if mapping[i:i+width:3]==bytes([32])*len(names) and mapping[i+width]==96 and mapping[i+j+1:i+j+3]==image[nmi_operand:nmi_operand+2])
# Prefix ends where this root driver starts (a data/owner jump precedes it).
arena=16+g.BASE-0x8000
assert end==8813 and mapping[:end]==image[arena:arena+end]
raw=(here/"camera.vtl").read_text()
p=make("sweep",raw)
assert p["data"][:end]==mapping[:end]
rows=[r[:16]+r[17:32]+r[33:] for r in g.g2.ROWS]
assert re.findall(r'^  "([01]{46})"$',source,re.M)==rows
script=out/"observe.lua"
script.write_text("local rows="+g.g2.lua(rows)+"\n"+(here/"camera.lua").read_text())
cmd=[os.environ["MESEN_AGENT"],str(p["rom"]),"--frames","2000","--timeout","598","--lua-timeout","60","--home",str(out/"home"),"--lua",str(script)]
rc=execute(cmd,out,600,dict(os.environ,DISPLAY="",WAYLAND_DISPLAY=""))
events=list(map(json.loads,(out/"stdout.jsonl").read_text().splitlines()))
log,=[e for e in events if e["event"]=="lua_log"]
print(log["text"])
assert rc==0 and events[-1]["ok"] and events[-1]["frames_executed"]==2000
assert log["error_count"]==0 and log["text"].splitlines().count("G4D_SWEEP_COMPLETE")==1
