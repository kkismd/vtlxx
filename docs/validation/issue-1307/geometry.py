"""Qualify historical game/geometry results against the current uninstrumented CLI."""
from pathlib import Path
import hashlib
import re
import subprocess
import sys

current, previous, cli, dest=map(lambda x:Path(x).resolve(),sys.argv[1:5])
dest.mkdir(parents=True,exist_ok=False)
offset=16+0x9ffa-0x8000
def compile_variant(src, char, tag):
    work=dest/tag;work.mkdir()
    text=src.read_text()
    lines=text.splitlines(keepends=True)
    coords=[i for i,l in enumerate(lines) if re.fullmatch(r'  "[01]{46}"\n',l)]
    assert len(coords)==14 and lines[coords[4]][5]=='0'
    if char=='1':
        j=coords[4];lines[j]=lines[j][:5]+'1'+lines[j][6:]
        assert sum(a!=b for a,b in zip(text,''.join(lines),strict=True))==1
    path=work/src.name;path.write_text(''.join(lines))
    (work/'maze-scroll.chr').write_bytes(src.with_suffix('.chr').read_bytes())
    rom=work/'game.nes'
    subprocess.run([cli,path,'-o',rom],check=True)
    return rom.read_bytes()
def sha(x):return hashlib.sha256(x).hexdigest()
def diffs(a,b):return [(i,x,y) for i,(x,y) in enumerate(zip(a,b,strict=True)) if x!=y]
frames={}
for root,tag,expect in [(current,'g4c','1e6d4b61fe2e64c6893e7a3459660c6c4461897b4401c349acca9969b16da1a9'),
                        (previous,'g4b','2bbb1ccd3c86171e86068cc42774355fae1af6013e10358750d9f0f119d7e0ac')]:
    source=root/'crates/vtlxx/examples/nes/maze-scroll/maze-scroll.vtl'
    for char in '01':frames[tag+char]=compile_variant(source,char,tag+char)
    assert sha(frames[tag+'0'])==expect
    delta=diffs(frames[tag+'0'],frames[tag+'1']);assert len(delta)==1 and delta[0][1:]==(48,49)
    print(tag,'single edited byte at ROM offset',delta[0][0])
for char in '01':
    old=frames['g4b'+char][offset:];new=frames['g4c'+char][offset:]
    first=next(i for i,(a,b) in enumerate(zip(old,new)) if a!=b)
    # G4c directory offsets: game at 5307, transfer 5667, prepare 6393,
    # oamprep 6705, hudwrite 7255, digits 7397. No relocation in this prefix.
    assert first==7627
    print('input '+char+':',first,'identical initial arena bytes')
