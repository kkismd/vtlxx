"""#989 unit evidence, no game timing. Run with a NEW output directory."""
import csv, hashlib, io, operator, os, platform, re, shutil, struct, subprocess as sp, sys, tarfile
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
B=ROOT/'experiments/byte-storage-875'
U=ROOT/'experiments/unified-byte-875'
sys.path.insert(0,str(B/'integration'))
import measure_game as old
from measure_game import prev
sys.path.insert(0,str(ROOT/'experiments/maze-game-872/terrain'))
from nes import FIXTURES, capture_link
sha=prev.sha
PATCHES=[U/'fixed/compiler.patch',U/'ordinary/compiler.patch',B/'read/compiler.patch',B/'write/compiler.patch']
OPS={'==':(operator.eq,0xf0),'!=':(operator.ne,0xd0),'<':(operator.lt,0x90),'>=':(operator.ge,0xb0),'>':(operator.gt,0x90),'<=':(operator.le,0xb0)}
EDGE=(0,127,128,255)
def checksum(b):return hashlib.sha256(b).hexdigest()
def w16(i):return i.to_bytes(2,'little')
def frame(src,n=None):
    b=src.encode('ascii');return w16(len(b) if n is None else n)+b
def execute(img,src,code=0,want=b'',n=None):
    p=sp.run(['sim65','-x','200000000',img],input=frame(src,n),capture_output=True)
    assert (p.returncode,p.stdout)==(code,want),(src[:400],p.returncode,p.stdout[:200],p.stderr[:200],code,want[:200])
def table(ev,name,head,rows):
    with (ev/name).open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n');w.writerow(head.split());w.writerows(rows)
def build(d,c3):
    tree=d/'tree';tree.mkdir(parents=True)
    arc=sp.check_output(['git','archive',old.BASE,'crates','Cargo.toml','Cargo.lock'],cwd=ROOT)
    with tarfile.open(fileobj=io.BytesIO(arc)) as t:t.extractall(tree,filter='data')
    sp.run(['git','init','-q'],cwd=tree,check=True)
    pinned=(B/'write/evidence/report.txt').read_text().splitlines()
    for p in PATCHES+([HERE/'compiler.patch'] if c3 else []):
        if p in PATCHES:assert f'{p.relative_to(ROOT)} {sha(p)}' in pinned
        sp.run(['git','apply',p],cwd=tree,check=True)
    sp.run(['cargo','build','--locked','--bin','vtlxx6502','--target-dir',tree/'target'],cwd=tree,check=True)
    cli=tree/'target/debug/vtlxx6502'
    # Official raw and NES CLI entry points with their actual linker invocations.
    # Use the same input for both compilers, inspecting the direct NES target body below.
    rawbin=d/'raw.bin'; env=prev.capture(d)
    linker=d/'bin/ld65'
    # Same formal linker arguments; retain the produced raw image before the CLI cleans up.
    linker.write_text("#!/usr/bin/env python3\nimport shutil,subprocess,sys\na=sys.argv[1:]\n"+
        f"subprocess.run([{shutil.which('ld65')!r},*a,'-m',{str(d/'raw.map')!r},'-Ln',{str(d/'raw.lbl')!r}],check=True)\n"+
        f"shutil.copyfile(a[a.index('-o')+1],{str(rawbin)!r})\n")
    prev.native(cli,d,'A=$8000 Z=127 %=AH>ZL [ ?=42 ] [ ?=7 ]',0,'42',env=env)
    n=d/'nes';n.mkdir()
    src=n/'unit.vtl';src.write_text('&=p [ %=AH<=255 [ ] ] A=$FF26 p=() :=$0610,$5A')
    rom=n/'unit.nes'
    sp.run([cli,src,'--target','nes-nrom','--chr',FIXTURES/'fixtures/nes/formal.chr','--mirroring','horizontal','-o',rom],env=capture_link(n),check=True)
    m=prev.labels(n/'cross.lbl');buf=rom.read_bytes()
    assert len(buf)==40976 and buf[:8]==b'NES\x1a\x02\x01\x00\x00'
    def romread(a,n):assert 0x8000<=a<=0xffff;return buf[16+a-0x8000:16+a-0x8000+n]
    def word(a):return int.from_bytes(romread(a,2),'little')
    driver=word(m['nes_driver_operand'])
    # First chunk before named owner p is empty and starts with RTS.
    assert romread(driver,1)==b'\x20'
    first=word(driver+1);assert romread(first,1)==b'\x60'
    if c3:
        addr=first+1;r=m['rt_regs']
        assert romread(addr,10)==bytes([0xa9,255,0xc5,r+1,0xb0,3,0x4c])+w16(addr+9)+b'\x60'
    sim=d/'sim';sim.mkdir()
    with patch.object(prev.terrain,'ROOT',tree):img,_=prev.terrain.sim65_cli(sim)
    return tree,img,prev.labels(img.with_suffix('.lbl')),cli
def matrix(img,m):
    rows=[]; arena=m['cc_arena']+1;reg=m['rt_regs']
    # Named owner has an empty true arm. Read back *all* emitted bytes incl.
    # patched absolute address. Separate nonempty arms distinguish truth at run time.
    def one(op,mode,l,r):
        rev=op in ('>','<=')
        a,b=reg+1,reg+50 # AH and ZL; unselected AL/ZH intentionally nonzero
        rhs='ZL' if mode=='selector' else '.RHS' if mode=='named' else str(r)
        expr='AH' if not op else 'AH'+op+rhs
        if not op: seq=[0xa5,a,0xd0,3,0x4c]
        else:
            operand=b if mode=='selector' else r
            load=0xa5 if mode=='selector' else 0xa9
            seq=([load,operand,0xc5,a] if rev else [0xa5,a,load^0x60,operand])+[OPS[op][1],3,0x4c]
        code=bytes(seq)+w16(arena+len(seq)+2)
        ok=bool(l) if not op else OPS[op][0](l,r)
        decl=f'.RHS:={r} ' if mode=='named' else ''
        src=decl+f'&=f [ %={expr} [ ] ] A=${256*l+37:04X} Z=${256*23+r:04X} f=() %={expr} [ ?="T" ] [ ?="F" ] '
        src+=' '.join(f'$=:({arena+i})' for i in range(len(code)))
        execute(img,src,want=(b'T' if ok else b'F')+code)
        rows.append((expr,mode,l,r,int(ok),code.hex(),checksum(src.encode())))
    for l in EDGE:one('','single',l,0)
    for op in OPS:
        for l in EDGE:
            for r in EDGE:
                for mode in ('immediate','selector'):one(op,mode,l,r)
        for r in EDGE:one(op,'named',128,r)
    return rows
def native_cases(img,c3):
    rows=[]
    def ck(label,src,code=0,expected='',length=None):
        execute(img,src,code,expected.encode(),length)
        rows.append((label,repr(src),length,code,expected))
    for n in (14,15,16):
        # Deliberately use different nonzero high/low bytes. Print both Cells
        # *after* consuming the prefix, so the checkpoint reads cannot overflow.
        for expr,room,ok in [('AH',1,True),('ZL',1,False),('AH<=ZL',2,False),('AH>255',2,False),('AH==128',2,True),('A!=0',2,True),('A',1,True),('(AH)==128',2,True)]:
            full=c3 and not expr.startswith(('A!','(')) and expr!='A'
            safe=full or n+room<=16
            src='A=$8025 Z=$1700 ~='+','.join(map(str,range(1,n+1)))+' %='+expr+' [ ?="T" ] [ ?="F" ] ?="E"'+' ?="," ?=~'*n+' ?="|" ?=A ?="," ?=Z'
            out=('T' if ok else 'F')+'E'+''.join(','+str(i) for i in range(n,0,-1))+'|-32731,5888'
            ck('capacity'+str(n),src,0 if safe else 2,out if safe else '')
    ck('group16','A=128 B=129 %=(AL+BL)>256 [ ?="Y" ]',0,'Y')
    ck('stack-truth','~=7 %=~ [ ?="Y" ]',0,'Y')
    ck('value','A=255 ~=AL>128 ?=~',0,'1')
    ck('bare-cell-multi','A=1 B=2 %=A+B==3 [ ?="Y" ]',0,'Y')
    for op,(fn,_) in OPS.items():
        for a,b in [(-1,255),(256,255),(128,128)]:
            ck('signed16',f'A={a} B={b} %=A{op}B [ ?="T" ] [ ?="F" ]',0,'T' if fn(a,b) else 'F')
    ck('while-old','A=0 *=AL+1<4 [ AL=AL+1 ] ?=AL',0,'3')
    ck('fixed','&=f,8 [ AH=128 AL=~+1 ] f=() ?=AH ?="," ?=AL',0,'128,129')
    ck('loop-recheck','A=0 *=A<4 [ %=AL<=1 [ ?="a" ] [ ?="b" ] A=A+1 ]',0,'aabb')
    ck('long-then-else','A=0 %=AL [ '+'?="X" '*35+'] [ ?="F" ] A=255 %=AL [ ?="T" ] [ '+'?="X" '*35+']',0,'FT')
    ck('return-mode','A=2 %=AL [ B=123 ] ?=B',0,'123')
    ck('legacy-selector-leading','A=128 B=129 %=AL+BL>256 [ ?="Y" ]',130 if c3 else 0,'' if c3 else 'Y')
    if c3:
        for bad in ('AH==A','AH==A+1','AH==AL+1','AH==3,4','AH==3<5','AH==AL()','AH*2','AH!2','AH=3','AH<','AH==','AH[','AH==1[','AH==a'):
            ck('syntax','?="unexpected" &='+ 'bad [ %='+bad+' [ ] ]',130)
        for bad in ('AH>256','AH>-1','AH>.WIDE'):
            ck('range','.WIDE:=256 ?="unexpected" &=bad [ %='+bad+' [ ] ]',131)
        for end in ('AH','AH=', 'AH!', 'AH>','AH==','AH==Z','AH==ZH','AH==.','AH==.RHS','AH==-','AH==25','AH==255'):
            ck('transport','.RHS:=127 &=f [ %='+end,129,'',200)
    return rows
def window(trace,img,src,a,b,depth,want):
    p=sp.run([trace,'-x','200000000',img],input=frame(src),env=dict(os.environ,VTL963_WINDOW=f'{a:x},{b:x},{depth:x}'),capture_output=True,check=True)
    m=re.fullmatch(rb'WINDOW (\d+) (\d+) (\d+) (\d+) (\d+) (\d+)\n',p.stderr)
    assert m and p.stdout==want,(a,b,p.stdout,p.stderr)
    return list(map(int,m.groups()))
def costs(img,m,trace,c3):
    rows=[]
    image=img.read_bytes();entry=m['fe_compile_run']
    off=12+entry-int.from_bytes(image[8:10],'little')
    assert image[off:off+3]==b'\x20'+w16(m['fe_compile_only'])
    for expr in ('AH','AH==128','AH>ZL'):
        for l in (0,128):
            # Same public input in both compilers. The empty true arm means
            # both paths stop at the RTS in this owner.
            z=1
            src='&=f [ %='+expr+' [ ] ] '+f'A=${l*256+37:04X} Z={z} f=() ?="Y"'
            execute(img,src,want=b'Y')
            pc=m['cc_arena']+1; width=7 if expr=='AH' else 9
            if not c3:
                # LDX #byte_offset; JSR rt_load_reg_byte; optional rhs+cmp;
                # pop; BNE +3; JMP false. Read actual complete owner until RTS
                # by source-compatible target RAM reads; validate each operand.
                w=lambda x:bytes([0x20])+w16(m[x])
                literal=bytes([0xa9,128,0xa2,0])+w('rt_push')
                lhs=bytes([0xa2,1])+w('rt_load_reg_byte')
                rhs=b'' if expr=='AH' else literal+w('rt_eq') if expr=='AH==128' else bytes([0xa2,50])+w('rt_load_reg_byte')+w('rt_gt')
                seq=lhs+rhs+w('rt_pop_condition')+bytes([0xd0,3,0x4c])
                width=len(seq)+2
                expect=seq+w16(pc+width)+bytes([96])
                execute(img,'&=f [ %='+expr+' [ ] ] '+' '.join(f'$=:({pc+i})' for i in range(width+1)),want=expect)
            rc=window(trace,img,src,pc,pc+width,m['rt_depth'],b'Y')
            cc=window(trace,img,src,m['fe_compile_run'],m['fe_compile_run']+3,m['rt_depth'],b'Y')
            ok=l!=0 if expr=='AH' else l==128 if expr=='AH==128' else l>z
            if c3:
                page=(pc+width-3)>>8!=(pc+width)>>8
                base={'AH':3,'AH==128':5,'AH>ZL':6}[expr]
                assert rc[0]==base+(3+page if ok else 5) and rc[3:]==[0,0,0]
            rows.append(('C3' if c3 else 'C2',expr,l,z,int(ok),pc,width,rc[0],rc[3],rc[4],rc[5],cc[0],checksum(src.encode())))
    return rows
def cross_page(img,m,trace):
    # Uncalled padding owner advances the code address by one byte per ASCII
    # character. No inserted CPU instructions or clock callback inside f.
    expr='AH==128';sz=9
    # arena: prior chunk RTS; pad: JMP/N data/9 B print/RTS; new chunk RTS.
    start=m['cc_arena']+1+3+9+1+1
    pad=(0xfe-(start+sz-3))%256
    assert 0<pad<=255
    pc=start+pad
    assert (pc+sz-3)&255==254 and (pc+sz)>>8==((pc+sz-3)>>8)+1
    defs='&=pad [ ?="'+('P'*pad)+'" ] &=f [ %='+expr+' [ ] ] '
    code=bytes([0xa5,m['rt_regs']+1,0xc9,128,0xf0,3,0x4c])+w16(pc+sz)+b'\x60'
    execute(img,defs+' '.join(f'$=:({pc+i})' for i in range(sz+1)),want=code)
    rows=[]
    for hi,cy in [(128,9),(0,10)]:
        src=defs+f'A=${hi*256+37:04X} f=() ?="Y"'; execute(img,src,want=b'Y')
        v=window(trace,img,src,pc,pc+sz,m['rt_depth'],b'Y')
        assert v[0]==cy and v[3:]==[0,0,0]
        rows.append(f'page-cross compile-generated {expr} AH={hi} entry={pc:04x} branch-next={pc+sz-3:04x} target={pc+sz:04x} cycles={cy} bytes={code[:-1].hex()} src={checksum(src.encode())}')
    return rows

def main(out):
    assert __debug__;out.mkdir(parents=True,exist_ok=False)
    ev=out/'evidence';ev.mkdir()
    trace=prev.tracer(out)
    lines=[f'baseline {old.BASE}',f'issue branch base 6f063c943a929f94a24bbe688a836664dd303a8b','Python '+platform.python_version()]
    for cmd in ('cargo','ca65','ld65','sim65'):lines.append(sp.check_output([cmd,'--version'],text=True,stderr=sp.STDOUT).strip())
    for p in [*PATCHES,HERE/'compiler.patch']:lines.append(f'{p.relative_to(ROOT)} {sha(p)}')
    maps=[];cycles=[];cases=[]
    for c3,name in ((False,'C2'),(True,'C3')):
        d=out/name;tree,img,m,cli=build(d,c3)
        lines.append(name)
        for p in [img,d/'nes/unit.vtl',d/'nes/unit.nes',d/'nes/cross.bin',d/'raw.bin',d/'raw.lbl']:
            lines.append(f'{p.relative_to(d)} {sha(p)}')
        for n in ('native','nes'):
            mapfile=d/'raw.map' if n=='native' else d/'nes/cross.map'
            main_seg=mapfile.read_text().split('Segment list:')[1].split('Exports list')[0]
            for seg,st,end,size in re.findall(r'^(\w+)\s+(\w{6})\s+(\w{6})\s+(\w{6})\s+\w+$',main_seg,re.M):maps.append([name,n,seg,st,end,int(size,16)])
        cases += [(name,*r) for r in native_cases(img,c3)]
        cycles+=costs(img,m,trace,c3)
        if c3:
            table(ev,'generated.csv','condition rhs_form left right expected_true bytes source_sha256',matrix(img,m))
            from guards import guards
            lines+=cross_page(img,m,trace)+guards(tree,d)
    table(ev,'cases.csv','compiler check source declared_length status stdout',cases)
    table(ev,'segments.csv','compiler platform segment start end bytes',maps)
    table(ev,'cycles.csv','compiler condition lhs rhs_ZL true start_PC bytes run_cycles stack_entry stack_peak stack_end compile_cycles input_sha256',cycles)
    (ev/'report.txt').write_text('\n'.join(lines)+'\n')
if __name__=='__main__': main(Path(sys.argv[1]).resolve())
