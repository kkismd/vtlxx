"""Locate each of the 25 fixed statements in the *linked* S1 cost ROM.
Generate the same tokens separately with the selected formal NES compiler.
No reference ROM PC or generic instruction profiler."""
import json,re,subprocess
from collections import defaultdict
from nes import capture_link,FIXTURES
from native import labels
from adapt import sources

def templates(cli,d):
    d.mkdir()
    rows=[r for r in sources()[2] if r[4]!='-']
    src=''.join(f'&=p{chr(97+i)} [ {r[4]} ]\n' for i,r in enumerate(rows))+'A=0\n'
    f=d/'units.vtl'; f.write_text(src); rom=d/'units.nes'
    subprocess.run([cli,f,'--target','nes-nrom','--chr',FIXTURES/'fixtures/nes/formal.chr',
                    '--mirroring','horizontal','-o',rom],check=True,env=capture_link(d))
    img=rom.read_bytes()[16:32784]
    def byte(a):return img[a-32768]
    def word(a):return byte(a)+256*byte(a+1)
    m=labels(d/'cross.lbl'); p=word(m['nes_driver_operand']); chunks=[]
    while byte(p)==0x20:
        chunks.append(word(p+1)); p+=3
    assert byte(p)==0x60 and len(chunks)==len(rows)+1
    result=[]
    for r,a,b in zip(rows,chunks,chunks[1:]):
        assert byte(a)==byte(b-1)==0x60
        result.append((r[0],str(r[1])+'.'+str(r[2]),r[4],img[a+1-32768:b-1-32768].hex()))
    (d/'units.json').write_text(json.dumps(result,indent=2)+'\n')
    return result

def site_table(d):
    units=json.loads((d.parents[1]/'templates/units.json').read_text())
    meta=json.loads((d/'addresses.json').read_text())
    img=(d/'game.nes').read_bytes()[16:32784]
    groups=defaultdict(list)
    for owner,site,token,h in units: groups[owner,h].append((site,token))
    table={}; evidence=[]
    for (owner,h),sites in groups.items():
        a=meta['entries'][owner]; b=meta['stops'][owner]
        block=img[a-32768:b-32768]; pattern=bytes.fromhex(h)
        off=[m.start() for m in re.finditer(re.escape(pattern),block)]
        assert len(off)==len(sites),(owner,h,sites,off)
        for (site,token),i in zip(sites,off):
            table[site]=[a+i,len(pattern)]
            evidence.append(f'{site} {owner} {token} {a+i:04x} {h}')
    assert len(table)==25 and len({v[0] for v in table.values()})==25
    (d/'sites.txt').write_text('\n'.join(evidence)+'\n')
    return table
