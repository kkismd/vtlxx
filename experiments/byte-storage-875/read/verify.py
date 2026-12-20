"""Usage: python3 verify.py NEW_OUTPUT_DIR ; requires gcc-built cc65 V2.19, cargo."""
import csv,io,os,re,shutil,subprocess as sp,sys,tarfile
from hashlib import sha256
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
U=ROOT/'experiments/unified-byte-875'
sys.path.insert(0,str(U/'fixed'))
from native import native,labels
from cases import checks
from measure import measure
from probes import probes
sys.path.insert(0,str(ROOT/'experiments/maze-game-872/terrain'))
from nes import capture_link,FIXTURES,run as run_nes
BASE='55d4d2fd33899dec17727fcec0f18bfa318d8b70'
PARENTS=['013096cdc096aec7fe9b6cbd604f6329502fb1e31a78c6b886f54265e7add7c5',
         'fab7338cc7bcb9a9b505b2417d195c826870c4f5cb4d1226d11d062272886fa7']
def sha(p): return sha256(p.read_bytes()).hexdigest()
def capture(d):
    linker=shutil.which('ld65');assert linker
    b=d/'bin';b.mkdir();wrapper=b/'ld65'
    wrapper.write_text('#!/usr/bin/env python3\nimport sys,shutil,subprocess\n'
        +f'cmd=sys.argv[1:]\nsubprocess.run([{linker!r},*cmd,"-m",{str(d/"raw.map")!r},"-Ln",{str(d/"raw.lbl")!r}],check=True)\n'
        +f'shutil.copyfile(cmd[cmd.index("-o")+1],{str(d/"raw.bin")!r})\n')
    wrapper.chmod(0o755);return dict(os.environ,PATH=str(b)+os.pathsep+os.environ['PATH'])

def segments(path):
    return {n:tuple(int(h,16) for h in (start,end,size))
            for n,start,end,size in re.findall(r'^(\w+)\s+(\w{6})\s+(\w{6})\s+(\w{6})\s+\w+$',
                                                path.read_text().split('Segment list:')[1].split('Exports list')[0],re.M)}
def nes(cli,d,new):
    n=d/'nes';n.mkdir()
    src=n/'unit.vtl';rom=n/'unit.nes'
    src.write_text(('.LAST:=255 &=a [ AL=@L(BL) ] &=z,8 [ ZH=@H(AH) ] &=c [ CL=@L(0) ] &=q,8 [ QH=@H(.LAST) ] B=255 A=$FF00 @=0,$12A6 @=255,$FE39 a=() z=() c=() q=()'
                    if new else '&=a [ A=(A&$FF00)|@L(BL) ] B=255 @=255,$FE39 a=()')+
                   ' :=$0610,AL :=$0611,ZH :=$0612,$5A')
    sp.run([cli,src,'--target','nes-nrom','--chr',FIXTURES/'fixtures/nes/formal.chr','--mirroring','horizontal','-o',rom],
           env=capture_link(n),check=True)
    img=rom.read_bytes();assert len(img)==40976 and img.startswith(b'NES\x1a')
    m=labels(n/'cross.lbl')
    def read(a,count): assert 0x8000<=a<=0xffff;return img[16+a-0x8000:16+a-0x8000+count]
    def word(a): return int.from_bytes(read(a,2),'little')
    driver=word(m['nes_driver_operand'])
    assert word(0xfffc)==m['nes_reset'] and read(driver,1)==b'\x20'
    lines=[f'NES source={sha(src)} ROM={sha(rom)} reset={m["nes_reset"]:04x} driver={driver:04x}']
    if new:
        plane=m['rt_storage'];regs=m['rt_regs'];lo,hi,_=segments(n/'cross.map')['TARGET_BSS']
        assert lo<=plane<=plane+511<=hi<0x610
        for off,ind,pl,dest in [(0,regs+2,plane,regs),(3,regs+1,plane+256,regs+51),
                                  (6,None,plane,regs+4),(9,None,plane+511,regs+33)]:
            assert read(driver+off,1)==b'\x20'
            addr=word(driver+off+1);assert read(addr,1)==b'\x60'
            want=bytes(([173] if ind is None else [164,ind,185])+[pl&255,pl>>8,133,dest,96])
            assert read(addr+1,len(want))==want
            lines.append(f'NES TARGET_BSS {lo:04x}..{hi:04x} storage {plane:04x} owner {addr+1:04x} '+want.hex(' '))
    if os.environ.get('MESEN_AGENT'):
        lua=n/'unit.lua'
        lua.write_text(f'reset={m["nes_reset"]}; driver={driver}; halt={m["halt"]}; reg={m["rt_regs"]}; new={str(new).lower()}\n'+(HERE/'unit.lua').read_text())
        run_nes(os.environ['MESEN_AGENT'],rom,lua,12,marker='UNIT973',timeout=30)
        lines.append('Mesen v0.1.0: RESET, driver, ordered result writes, linked registers, normal halt')
    else:
        lines.append('NES execution skipped (MESEN_AGENT unset)')
    return lines

def native_code(cli,d):
    m=labels(d/'raw.lbl');plane=m['rt_storage'];reg=m['rt_regs'];arena=m['cc_arena']
    lines=[f'raw storage {plane:04x} regs {reg:02x} arena {arena:04x}']
    for fixed in ('p','p,8'):
        for arg,code in [('BL',[164,reg+2,185,plane&255,plane>>8]),('255',[173,(plane+255)&255,(plane+255)>>8])]:
            want=[96,*code,133,reg,96]
            src='&='+fixed+' [ AL=@L('+arg+') ] '+ ' $=44 '.join(f'?=:({arena+i})' for i in range(len(want)))
            native(cli,d,src,0,','.join(map(str,want)))
            lines.append(f'raw {fixed} @L({arg}) '+bytes(want).hex(' '))
    return lines

def main(out):
    if not __debug__: raise SystemExit('do not disable assertions')
    out.mkdir(parents=True,exist_ok=False);ev=out/'evidence';ev.mkdir()
    arc=sp.check_output(['git','archive',BASE,'crates','Cargo.toml','Cargo.lock','docs/experiments/issue-883'],cwd=ROOT)
    ps=[U/'fixed/compiler.patch',U/'ordinary/compiler.patch',HERE/'compiler.patch']
    assert list(map(sha,ps[:2]))==PARENTS
    report=['base '+BASE]+[f'{p.relative_to(ROOT)} {sha(p)}' for p in ps]
    report+= [sp.check_output(c,stderr=sp.STDOUT,text=True).strip() for c in [['cargo','--version'],['ca65','--version'],['sim65','--version']]]
    comparison=[];maps=[]
    for new,name in [(False,'C1'),(True,'read')]:
        d=out/name;tree=d/'tree';tree.mkdir(parents=True)
        with tarfile.open(fileobj=io.BytesIO(arc)) as t:t.extractall(tree,filter='data')
        sp.run(['git','init','-q'],cwd=tree,check=True)
        for p in ps[:2+new]:sp.run(['git','apply',p],cwd=tree,check=True)
        sp.run(['cargo','build','--locked','--bin','vtlxx6502'],cwd=tree,check=True)
        cli=tree/'target/debug/vtlxx6502'
        native(cli,d,'?=42',0,'42',capture(d))
        rows=checks(cli,d,new)
        (ev/(name+'-native.tsv')).write_text('case\tsource_sha256\tstatus\tstdout\tdiagnostic\n'+'\n'.join(rows)+'\n')
        report+=[name]+nes(cli,d,new)
        for kind,path in [('raw',d/'raw.map'),('nes',d/'nes/cross.map')]:
            maps+=[f'{name} {kind} segment start end bytes']+[f'{k} {a:06x} {b:06x} {v}' for k,(a,b,v) in segments(path).items()]
        q=d/'cycles';q.mkdir();comparison+=measure(tree,q,new)
        report+=['sim65 measurement image '+sha(q/'fixture.prg')]
        for path in ('raw.map','raw.lbl','raw.bin','nes/cross.map','nes/cross.lbl','nes/cross.bin'):
            f=d/path
            if path.endswith('.map'):
                # ld65 lists absolute source paths in import records, not in the image.
                norm=f.read_text().replace(str(tree)+'/', '')
                report.append(path+' (relative sources) '+sha256(norm.encode()).hexdigest())
            else: report.append(path+' '+sha(f))
        if new:report+=native_code(cli,d)+probes(tree,d)
    (ev/'segments.txt').write_text('\n'.join(maps)+'\n')
    (ev/'report.txt').write_text('\n'.join(report)+'\n')
    with (ev/'cycles.csv').open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow('version context index source body_bytes body_cycles skip run empty_skip empty_run body_hex X_Y_Alo_Ahi_Blo_Bhi_depth_prefixLE'.split())
        w.writerows(comparison)
if __name__=='__main__':main(Path(sys.argv[1]).resolve())
