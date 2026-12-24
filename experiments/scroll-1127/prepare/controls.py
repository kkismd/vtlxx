"""Make three deliberately wrong, uncommitted copies of the already verified official ROM."""
import json
import os
from pathlib import Path
import re
import sys
sys.dont_write_bytecode = True
from run import MARKER, run
from nes_runner import RunFailure


def main(out):
    meta=json.loads((out/"layout.json").read_text())
    original=(out/"fixture.nes").read_bytes()
    def offset(a): return 16+a-0x8000
    def swapped(a,b):
        a,n=meta["tables"][a]; b,m=meta["tables"][b]
        assert n==m
        x,y=offset(a),offset(b)
        data=bytearray(original)
        data[x:x+n],data[y:y+n]=data[y:y+n],data[x:x+n]
        return data
    bad_mask=bytearray(original)
    begin=offset(meta["entries"]["attrs"]);end=offset(meta["ends"]["attrs"])
    needle=bytes.fromhex("29 fc")
    assert bad_mask[begin:end].count(needle)==1
    bad_mask[bad_mask.index(needle,begin,end)+1]=0xcc
    lines=[]
    for name,data in [("wrong-bank",swapped("MAPA","MAPB")),("top-bottom",swapped("TL","BL")),("last-mask",bad_mask)]:
        rom=out/(name+".nes")
        if rom.exists(): raise FileExistsError(rom)
        rom.write_bytes(data)
        try:
            run(os.environ["MESEN_AGENT"],rom,out/"check.lua",10,marker=MARKER,timeout=30)
        except RunFailure as e:
            events=map(json.loads,(e.directory/"stdout.jsonl").read_text().splitlines())
            log=next(event["text"] for event in events if event["event"]=="lua_log")
            diagnostic=re.search(r"output c=(\d+) @([0-9a-f]+) expected=[0-9a-f]+ got=[0-9a-f]+",log)
            if not diagnostic: raise
            c,a=int(diagnostic[1]),int(diagnostic[2],16)
            assert c==0 and (a==0x6b7 if name=="last-mask" else
                             0x660<=a<=0x67d if name=="top-bottom" else 0x660<=a<=0x6b7)
            lines.append(f"{name}: {diagnostic[0]}")
        else: raise AssertionError(name+" passed incorrectly")
    assert len(lines)==3
    (out/"controls.log").write_text("\n".join(lines)+"\n")
    print("\n".join(lines))


if __name__=="__main__": main(Path(sys.argv[1]).resolve())
