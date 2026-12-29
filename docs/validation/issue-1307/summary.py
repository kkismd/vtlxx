"""Check saved ledgers and screenshots and count occupancy for OAM validated by G4c."""
from pathlib import Path
import csv
import sys
import json

here=Path(__file__).resolve().parent
archive,out=map(lambda p:Path(p).resolve(),sys.argv[1:3])
sys.path.insert(0,str(archive/"experiments/maze-scroll-1156/game"))
sys.dont_write_bytecode=True
import model

base=here.parent/"issue-1305"
rows=[r[:16]+r[17:32]+r[33:] for r in model.WORLD]
model.tile=lambda x,y:0<=x<736 and 0<=y<224 and rows[y//16][x//16]=="1"
for mode in ("win","loss","peak","right","hold"):
    real=(out/mode/"updates.csv").read_bytes()
    assert real==(base/(mode+".csv")).read_bytes()
    with (out/mode/"updates.csv").open() as f: ledger=list(csv.DictReader(f))
    first=[r for r in ledger if r["game"]=="1"]
    print(mode,len(first),max(int(r["net"]) for r in first),min(int(r["VBlank"]) for r in first))
    if mode not in ("win","loss"):continue
    win=mode=="win";s=model.spawn(8+(16 if win else 128));s[4]=356;s[5]=660
    assert len(first)==(427 if win else 233)
    highest=overlap=0
    def count():
        camera=max(0,min(480,s[1]-124))
        lines=[0]*240
        for i in range(13):
            j=i if i<5 else i-5
            state=s[(8 if i<5 else 40)+j]
            x=s[(1 if i<5 else 32)+j]
            if state>=256 and 0<=x-camera<256:
                y=s[(48 if i<5 else 56)+j]
                for row in range(y,min(240,y+8)):lines[row]+=1
        overlap=max(lines[224:232])
        for y in range(224,232):lines[y]+=7
        return max(lines),overlap
    highest,overlap=count()
    for i,r in enumerate(first):
        pad=((16 if i<16 else ((128 if i<400 else 64)|int(i%31==0))) if win else 128)|(8 if i in (4,426 if win else 232) else 0)
        model.tick(s,pad)
        assert int(r["interval"])==1 and int(r["camera"])==max(0,min(480,s[1]-124))
        peak,mixed=count();highest=max(peak,highest);overlap=max(mixed,overlap)
    assert highest==7 and overlap==0 and s[23]==(1 if win else 2)
    replay=[r for r in ledger if r["game"]=="2"]
    assert len(replay)==6 and all(r["interval"]=="1" for r in replay)
    print("max sprites/scanline",highest,"game/HUD overlap",overlap,"replay +6")
    for group in ["title","play","clear" if win else "over","replay"]:
        for crop in ["full","crop"]:
            n=group+"-"+crop+".png"
            assert (out/mode/n).read_bytes()==(base/n).read_bytes()
assert json.loads((out/"win/resources.json").read_bytes())==json.loads((base/"resources.json").read_bytes())
