"""Formal frontend cases with independent RAM, data and failure expectations."""
import hashlib, os, re, subprocess as sp, tempfile
from run_seed import HERE, prev
from static_checks import hook, payload
from probes_const import PREFIX, CELLS, raw16, frame, invoke, check, fixture
from pathlib import Path

def table(n):
    return '.DATA:=['+' '.join(map(str,payload(n)))+']\n'
def owner(b,fixed):
    return '&=f'+(',8' if fixed else '')+' [ '+b+' ] '
def exercise(d):
    img=d/'sim/correctness.prg'
    # Fatal snapshot includes the original stack, every register and storage plane.
    fatal=hook(d)
    neg,_=fixture(d,'negative',d/'tree/crates/vtlxx/tests/fixtures/sim65/negative_compile_probe.s')
    m=prev.labels(d/'sim/correctness.lbl'); regs=m['rt_regs']
    dump=' '.join(f'$=:({regs+j})' for j in range(52))
    rows=[];syntax=[]
    for fixed in (False,True):
        for n in (0,1,224,255,256,257):
            for ix in sorted({0,1,223,224,254,255}):
                for index,dst in [('TL',38),('ZH',51),('.IX',39),(str(ix),0)]:
                    depth=16
                    cells=bytearray(raw16(CELLS)); cells[{'TL':38,'ZH':51}.get(index,3)]=ix
                    init=' '.join(f'{chr(65+i)}=${v:04X}' for i,v in enumerate(int.from_bytes(cells[j:j+2],"little") for j in range(0,52,2)))
                    target=chr(65+dst//2)+'LH'[dst%2]
                    src=table(n)+f'.IX:={ix}\n'+owner(target+'=.DATA('+index+')+1^7',fixed)+init+' @=3,$17BA ~='+','.join(map(str,PREFIX))+' f=() '
                    if ix<n:
                        want=((payload(n)[ix]+1)&255)^7
                        cells[dst]=want
                        drain=' '.join('?=~ $=44' for i in PREFIX)
                        out=','.join(map(str,PREFIX[::-1])).encode()+b','+cells+b'6074'
                        check(img,src+drain+' '+dump+' ?=@(3)',out)
                        rc=0
                    else:
                        rc,out=invoke(fatal,frame(src+' $=90'))
                        backing=bytearray(512);backing[3]=0xba;backing[259]=0x17
                        assert rc==7 and len(out)==854 and out[:597]==bytes([16])+raw16(PREFIX)+cells+backing and out[597:597+n]==payload(n),(fixed,n,ix,index,rc,out[:85])
                    rows.append((fixed,n,ix,index,target,depth,rc,hashlib.sha256(out).hexdigest()))
        for expr,rc in [('.UNDEF(0)',66),('.NUM(0)',66),('.DATA',66),('.DATA(W)',66),('.DATA()',66),
            ('.DATA(~)',66),('.DATA(0+1)',66),('.DATA(0,1)',66),('.DATA((0))',66),('.DATA(0),1',66),
            ('.DATA(.DATA)',66),('.DATA(.XX)',66),('1+.DATA(0)',66),('.DATA(256)',67),('.DATA(-1)',67),('.DATA(.NEG)',67),
            ('.DATA(0',66),('.DATA(0)+',66),('.DATA(3)+~',66)]:
            src='.NUM:=4 .NEG:=-1 '+table(0)+' $=90 '+owner('AL='+expr,fixed)+' f=()'
            check(neg,src,status=rc);syntax.append((fixed,expr,rc))
        for src,rc in [(owner('AL=.LATER(0)',fixed)+'.LATER:=[8]\nf=()',66),
                       ('.NUM:=171 '+owner('AL=.NUM+1',fixed)+' f=() ?=AL',0)]:
            check(neg,src,b'172' if rc==0 else b'',status=rc);syntax.append((fixed,src,rc))
    for src,rc,out in [(table(1)+'&=p,8 [ AL=~ ] p=()',66,b''),
         (table(1)+'&=p,8 [ ~=.DATA(0) AH=~ ] p=() ?=AH',0,b'128'),
         (table(1)+'&=p,8 [ AL=.DATA(0) AH=~ ] p=() ?=A',0,b'-32640'),
         (table(1)+'AL=~',66,b''),
         (table(1)+'?=42 AL=.DATA(1)+~',66,b''),
         (table(1)+'@=0,$31A4 @L=0,7 AL=@L(0) %=AL==7 [ AH=3 ] ?=A',0,b'775'),
         (table(1)+'A=.DATA(0) ?=A',0,b'128'),
         (table(1)+'~='+','.join(map(str,PREFIX))+' A=.DATA(0)',2,b'')]:
        check(neg,src,out,status=rc);syntax.append(('control',src,rc))
    return rows,syntax

def word(n): return n.to_bytes(2,'little')
def seed(m,n,base,ix,selector=None):
    bounds=b'\x4c'+word(m['rt_static_bounds'])
    if not n or (selector is None and ix>=n):return bounds
    if selector is None:return b'\xad'+word(base+ix)
    test=(bytes([0xc0,n,0x90,3])+bounds) if n<256 else b''
    return bytes([0xa4,selector])+test+b'\xb9'+word(base)

def tails(d):
    q=d/'probes';q.mkdir(exist_ok=True);rows=[]
    for ln,dy,ix in [(0,0,0),(0,1,0),(224,0,224),(256,0,255),(224,1,223),(257,1,255)]:
        bounds=not ln or ix>=ln
        sz=3 if bounds or not dy else (5 if ln>=256 else 12)
        for active,left,run in [(1,sz-1,0),(1,sz,0),(0,sz+1,0),(1,sz+1,1)]:
            e=q/f'tail-{ln}-{dy}-{ix}-{active}-{left}-{run}';obj=e.with_suffix('.o');lbl=e.with_suffix('.lbl')
            defs=dict(LEN=ln,DYNAMIC=dy,INDEX=ix,ACTIVE=active,LEFT=left,RUN=run)
            sp.run(['ca65','-t','sim6502',*[a for k,x in defs.items() for a in ('-D',f'{k}={x}')],HERE/'backend.s','-o',obj],check=True)
            sp.run(['ld65','-t','sim6502','-Ln',lbl,'-o',e,obj,*[d/'sim'/f'correctness-{i}.o' for i in range(1,13)],'sim6502.lib'],check=True)
            m=prev.labels(lbl);base=m['cc_arena']+0x40ed
            pat=seed(m,ln,base,ix,m['rt_regs']+51 if dy else None);assert len(pat)==sz
            err=3 if not active else int(left<sz+1)
            tail=bytearray([0xed]*40)
            if active and left>=sz:
                tail[40-left:40-left+sz]=pat
                if left>sz:tail[-1]=0x60
            want=bytes([err,int(not err)])+tail
            if run and not bounds:want+=bytes([0x6d,ix if dy else 0xb2,0x8e,16])
            status,out=invoke(e)
            assert (status,out)==(132 if err else (7 if run and bounds else 0),want),(defs,status,out,want)
            rows.append([ln,dy,ix,sz,active,left,run,status,err,int(not err),tail.hex(),out[42:].hex()])
    return rows

def micro(out):
    rows=[]
    for v in 'AB':
        d=out/v/'both';m=prev.labels(d/'sim/correctness.lbl');prog=d/'sim/correctness.prg'
        arena=m['cc_arena'];reg=m['rt_regs'];trace=d.parent/'observer/bin/sim65'
        for n,ix in [(1,0),(224,0),(224,223),(256,0),(256,255),(257,255)]:
            for arg in ('.IX','BL'):
                e='T=(T&$FF00)|.DATA('+arg+')' if v=='A' else 'TL=.DATA('+arg+')'
                src=table(n)+f'.IX:={ix}\n'+owner(e,False)+f' T=$AC9C BL={ix} f=() $=TL $=TH'
                start=arena+3+n+1
                # Capture the machine code reached by the entry; decode sequentially
                # to the procedure RTS (a 0x60 in an address is not an RTS).
                capture=' '.join(f'$=:({start+i})' for i in range(95))
                rc,data=invoke(prog,frame(src+' '+capture));assert rc==0 and data[:2]==bytes([payload(n)[ix],0xac]),(v,n,ix,arg,rc,data)
                code=data[2:];k=0
                while code[k]!=0x60:
                    op=code[k]
                    k+= (3 if op in (0xad,0xb9,0x20,0x4c) else 1 if op in (0xca,0x8a,0x0a,0xaa) else 2)
                    assert k<len(code)
                code=code[:k]
                if v=='B':
                    assert code==seed(m,n,arena+3,ix,reg+2 if arg=='BL' else None)+bytes([0x85,reg+38])
                else:
                    assert b'\x20'+word(m['rt_push']) in code
                obs=sp.run([trace,'-x','200000000',prog],input=frame(src),env=dict(os.environ,VTL963_WINDOW=f'{start:x},{start+k:x},{m["rt_depth"]:x}'),capture_output=True,check=True)
                assert obs.stdout==data[:2]
                h=re.fullmatch(rb'WINDOW (\d+) (\d+) (\d+) (\d+) (\d+) (\d+)\n',obs.stderr)
                cy,sp0,spmin,d0,peak,end=map(int,h.groups());assert end==d0==0 and (v=='A' or peak==0)
                rows.append((v,n,arg,ix,f'{arena+3:04x}',((arena+3)&255)+ix>=256,k,cy,peak,sp0-spmin,code.hex()))
    return rows

def target(d):
    """Exercise real raw and NES direct reads, including target-relocated bounds."""
    from nes import capture_link, FIXTURES, run as nes_run
    from run_seed import sha
    rows=[];cli=d/'tree/target/debug/vtlxx6502'
    for ix in (1,2):
        work=Path(tempfile.mkdtemp(prefix=f'target-{ix}-',dir=d/'probes'))
        src=table(2)+'&=f,8 [ AL=.DATA(BH) ] '+f' A=$6DA7 B=${ix:02X}00 f=()'
        # On error the original high+low Cell must survive.
        expected=0x6dff if ix==1 else 0x6da7
        status=0 if ix==1 else 7
        path=work/'unit.vtl'; rom=work/'unit.nes'
        path.write_text(src)
        sp.run([cli,path,'--target','nes-nrom','--chr',FIXTURES/'fixtures/nes/formal.chr','--mirroring','horizontal','-o',rom],env=capture_link(work),check=True)
        m=prev.labels(work/'cross.lbl');arena=m['cc_arena'];pat=seed(m,2,arena+3,ix,m['rt_regs']+3)+bytes([0x85,m['rt_regs'],0x60])
        image=rom.read_bytes();at=arena+6;assert image[16+at-32768:16+at-32768+len(pat)]==pat
        lua=work/'check.lua'
        lua.write_text(f"""local p={m['rt_regs']}
local function read(a) return emu.read(a,emu.memType.nesMemory) end
local done=false
emu.addMemoryCallback(function()
 if done then return end
 assert(emu.getState()['cpu.a']=={status} and read(p)+256*read(p+1)=={expected})
 done=true; emu.log('STATICSEED1039')
end,emu.callbackType.exec,{m['halt']})
""")
        nes_run(os.environ['MESEN_AGENT'],rom,lua,12,marker='STATICSEED1039',timeout=30)
        rows.append(('NES',ix,status,hex(expected),hex(m['rt_static_bounds']),sha(rom),pat.hex()))
        m=prev.labels(d/'raw.lbl');arena=m['cc_arena'];pat=seed(m,2,arena+3,ix,m['rt_regs']+3)+bytes([0x85,m['rt_regs'],0x60])
        # Dump actual native image's generated code via its language-visible interface.
        path.write_text(src.split(' A=')[0]+' '+' '.join(f'$=:({arena+6+j})' for j in range(len(pat)))+' '+src.split(' ] ')[1]+' $=AL $=AH')
        p=sp.run([cli,path,'--seed','1234','--cycle-limit','200000000'],capture_output=True)
        # CLI translates runtime failures to a nonzero process status;
        # diagnostic includes the target's status.
        assert p.stdout==pat+(b'' if status else word(expected)) and p.returncode==status,(p.stdout,p.stderr)
        rows.append(('raw',ix,status,hex(expected) if not status else 'see sim/NES',hex(m['rt_static_bounds']),sha(path),pat.hex()))
    return rows
