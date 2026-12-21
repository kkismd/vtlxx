"""Independent oracle; no fixtures, symbols or probes are linked into the game."""
from pathlib import Path
import subprocess as sp, hashlib
from run_static import HERE, prev
from probes_const import CELLS, PREFIX, INIT, raw16, frame, invoke, check, fixture

def expected(m, length, base, inline):
    word=lambda x:x.to_bytes(2,'little')
    if inline and 1<=length<=256:
        j=lambda k:b'\x4c'+word(m[k])
        s=m['rt_stack']; d=m['rt_depth']
        return (bytes([0xa6,d,0xd0,3])+j('rt_underflow')+
                bytes([0xca,0x8a,0x0a,0xaa,0xb5,s+1,0xf0,3])+j('rt_static_bounds')+
                bytes([0xb4,s])+(bytes([0xc0,length,0x90,3])+j('rt_static_bounds') if length!=256 else b'')+
                b'\xb9'+word(base)+bytes([0x95,s]))
    return (b''.join(bytes([0xa9,v,0x85,p]) for v,p in zip(word(base)+word(length),
            (m['rt_lhs'],m['rt_lhs']+1,m['rt_rhs'],m['rt_rhs']+1)))+
            b'\x20'+word(m['rt_read_static']))

def backend(d,v):
    rows=[];q=d/'probes';q.mkdir(exist_ok=True)
    for l in (1,256):
        n=(32 if l==1 else 25) if v=='inline' else 19
        for active,left,run in [(1,n-1,0),(1,n,0),(1,n+1,0),(1,n+1,1)]+([(0,n+1,0)] if v=='inline' else []):
            exe=q/f'tail-{l}-{active}-{left}-{run}'; o=exe.with_suffix('.o'); lbl=exe.with_suffix('.lbl')
            sp.run(['ca65','-t','sim6502',*[a for k,val in dict(ACTIVE=active,LEFT=left,LEN=l,RUN=run).items()
                    for a in ('-D',f'{k}={val}')],HERE/'backend.s','-o',o],check=True)
            sp.run(['ld65','-t','sim6502','-Ln',lbl,'-o',exe,o,
                    *[d/'sim'/f'correctness-{i}.o' for i in range(1,13)],'sim6502.lib'],check=True)
            m=prev.labels(lbl); pat=expected(m,l,m['cc_arena']+0x4023,v=='inline')
            assert len(pat)==n
            why=3 if not active else int(left<n+1)
            tail=bytearray([0xed]*40)
            if active and left>=n:
                tail[40-left:40-left+n]=pat
                if left>n:tail[40-left+n]=0x60
            want=bytes([why,int(not why)])+tail
            status,out=invoke(exe)
            assert (status,out)==((132 if why else int(run)),want),(l,active,left,run,status,out,want)
            rows.append([v,l,active,left,run,status,why,int(not why),tail.hex()])
    return rows

def hook(d):
    q=d/'probes';q.mkdir(exist_ok=True)
    src=q/'snapshot.s';src.write_text('''.export rt_test_probe
.importzp rt_depth, rt_stack, rt_regs
.import cc_arena, rt_storage, serial_out
.segment "CODE"
rt_test_probe:
    lda rt_depth
    jsr serial_out
.repeat 32,I
    lda rt_stack+I
    jsr serial_out
.endrepeat
.repeat 52,I
    lda rt_regs+I
    jsr serial_out
.endrepeat
    ldx #0
:   txa
    pha
    lda rt_storage,x
    jsr serial_out
    pla
    tax
    inx
    bne :-
    ldx #0
:   txa
    pha
    lda rt_storage+256,x
    jsr serial_out
    pla
    tax
    inx
    bne :-
.repeat 257,I
    lda cc_arena+3+I
    jsr serial_out
.endrepeat
    rts
''')
    so=q/'snapshot-state.o'
    sp.run(['ca65','-t','sim6502','-D','RT_TEST_PROBE',d/'tree/crates/vtlxx/6502/runtime/state.s','-o',so],check=True)
    return fixture(d,'snapshot',src,rest=[so if i==9 else d/'sim'/f'correctness-{i}.o' for i in range(13)])[0]

def payload(n):
    return bytes([((i*61)^0x80)&255 if i!=1 else 255 for i in range(n)])

def exercise(d,v):
    rows=[];tests=[]; img=d/'sim/correctness.prg';probe=hook(d); m=prev.labels(d/'sim/correctness.lbl')
    vals=[((i*59)&255)+256*((i*133+9)&255) for i in range(256)]
    backing=bytes(i&255 for i in vals)+bytes(i>>8 for i in vals)
    init=INIT+' '+' '.join(f'@={i},${a:04X}' for i,a in enumerate(vals))
    for n in (0,1,224,255,256,257):
        b=payload(n); tables='.DATA := ['+' '.join(map(str,b))+']\n'
        for ix in sorted({0,1,223,224,254,255,256,257,65535,n-1 if n else 0}):
            for prior in (0,14,15,16):
                prefix=PREFIX[:prior]
                prep=' ~='+','.join(map(str,prefix)) if prior else ''
                program=tables+init+prep+f' ~=.DATA(${ix:04X})'
                # Only the actual index push is done when full. No data load or marker.
                status=2 if prior==16 else 7 if ix>=n else 0
                if status:
                    live=prefix if prior==16 else prefix+[ix]
                    rc,out=invoke(probe,frame(program+' $=90'))
                    assert rc==status and len(out)==854 and out[0]==len(live) and out[1:1+2*len(live)]==raw16(live) and out[33:597]==raw16(CELLS)+backing and out[597:597+n]==b,(n,ix,prior,rc,out[:34])
                    saved=out[:1+len(live)*2]+out[33:597]+out[597:597+n]
                else:
                    pops=' '.join('?=~ ?=","' for _ in range(prior+1))
                    want=','.join(map(str,[b[ix],*reversed(prefix)]))+',Z'
                    check(img,program+' '+pops+' $=90',want.encode())
                    saved=want.encode()
                rows.append([v,n,ix,prior,status,hashlib.sha256(saved).hexdigest()])
    # Nested index reads: same general mechanism, different bound names and data.
    for prog,want in [('.OUT := [77 128 255]\n.IN := [2]\n&=f [ ~=.OUT(.IN(0)) ]\nf=() ?=~',b'255'),
                      ('.XX := [128 255]\n?=.XX(0) ?="," ?=.XX(1)',b'128,255'),
                      ('.XX := [19 53]\n?=.XX($)',b'53')]:
        check(img,prog,want,trailing=b'\x01');tests.append([v,prog,0,want.decode()])
    # Index expression already made an input read after an existing prefix.
    # Keep its prefix (and consumed byte) even when the subsequent read fails.
    prog='.DATA := [0]\n'+init+' ~=29 ~=.DATA($) $=90'
    rc,out=invoke(probe,frame(prog,trailing=b'Q'));assert rc==7 and out[:5]==bytes([2])+raw16([29,81]) and out[33:597]==raw16(CELLS)+backing and out[597]==0,(rc,out[:10])
    tests.append([v,'input before bounds',7,'prefix=29,index=81'])
    neg,_=fixture(d,'syntax',d/'tree/crates/vtlxx/tests/fixtures/sim65/negative_compile_probe.s')
    for s,miss,why in [('.DATA := [1]\nA=.DATA',0,66),('.NUM := 1\nA=.NUM(0)',0,66),('A=.BAD(0)',0,66),
                       ('.DATA := [1]\nA=.DATA(0',0,66),('.DATA := [1]\nA=.DATA(',1,65),
                       ('.DATA := [1]\nA=.DATA(0',1,65),('.DATA := [1]\nA=.DATA($FFFFF)',0,67)]:
        check(neg,s,status=why,missing=miss);tests.append([v,s,why,'truncated='+str(miss)])
    return rows,tests

def failures(d):
    """Timing from the first real emitted opcode to existing fatal/RTS (not through it)."""
    import os, re
    q=d/'probes';rows=[]
    for length,depth,index in [(1,0,0),(224,1,256),(224,1,224),(256,1,65535),
                               (1,1,0),(224,1,223),(256,1,255)]:
        n=25 if length==256 else 32;left=n+1
        f=q/f'window-{length}-{depth}-{index}';o=f.with_suffix('.o');lbl=f.with_suffix('.lbl')
        defs=dict(ACTIVE=1,LEFT=left,LEN=length,RUN=1,DEPTH=depth,IX=index,BASE_OFF=0x4023 if length!=224 else 0x4079)
        sp.run(['ca65','-t','sim6502',*[a for k,val in defs.items() for a in ('-D',f'{k}={val}')],HERE/'backend.s','-o',o],check=True)
        sp.run(['ld65','-t','sim6502','-Ln',lbl,'-o',f,o,*[d/'sim'/f'correctness-{i}.o' for i in range(1,13)],'sim6502.lib'],check=True)
        m=prev.labels(lbl);begin=m['cc_arena']+24576-left;base=m['cc_arena']+defs['BASE_OFF']
        bounds=depth and index>=length
        end=m['rt_underflow'] if not depth else m['rt_static_bounds'] if bounds else begin+n
        goal=1 if not depth else 7 if bounds else 0
        opoffset=[2,13]+([22] if length<256 else [])
        taken=opoffset[:0 if not depth else 1 if index>255 else 2 if bounds else len(opoffset)]
        extra=sum((begin+i+2)//256!=(begin+i+5)//256 for i in taken)
        data=int(goal==0 and (base&255)+(index&255)>255)
        nominal=8 if not depth else 23 if index>255 else 32 if bounds else 33 if length==256 else 38
        env=dict(os.environ,VTL963_WINDOW=f'{begin:x},{end:x},{m["rt_depth"]:x}')
        run=sp.run([d.parent/'observer/bin/sim65','-x','200000000',f],env=env,capture_output=True)
        assert run.returncode==goal and len(run.stdout)==42+int(not goal) and (goal or run.stdout[-1]==0x5a)
        win=re.fullmatch(rb'WINDOW (\d+) (\d+) (\d+) (\d+) (\d+) (\d+)\n',run.stderr)
        assert win,(goal,run.stderr)
        cycles,sp0,spmin,d0,peak,final=map(int,win.groups())
        assert cycles==nominal+extra+data and sp0==spmin and d0==peak==final==depth,(cycles,nominal,extra,data)
        rows.append([length,index,depth,f'{begin:04x}',f'{end:04x}',f'{base:04x}',goal,nominal,extra,data,cycles,sp0,spmin])
    assert sum(r[9] for r in rows)>0
    return rows

def links(d):
    """Check ca65's relocatable opcode listing against the raw/cross linked fail entries,
    and the copied runtime-target operands against their actual bytes in both images."""
    from run_static import sha
    import re
    q=d/'probes';rows=[]
    for name in ('native','nes'):
        cross=name=='nes'; target_dir=d/'nes/cost' if cross else d
        m=prev.labels(target_dir/('cross.lbl' if cross else 'raw.lbl'))
        text=(target_dir/('cross.map' if cross else 'raw.map')).read_text()
        for sym in ('rt_static_bounds','rt_underflow','rt_stack','rt_depth'):
            assert re.search(r'\b'+sym+r'\s+0*'+f'{m[sym]:X}'+r'\b',text)
        prefix='HOST' if cross else 'raw'
        for role,unit,flags in [('emitter','compiler/emitter.s',['NES_CROSS_HOST']),('runtime','runtime/state.s',[])]:
            lst=q/f'{name}-{role}.lst'
            opts=[x for f in (['NES_CROSS',*flags] if cross else []) for x in ('-D',f)]
            sp.run(['ca65',*opts,'-l',lst,d/'tree/crates/vtlxx/6502'/unit,'-o',q/'list.o'],check=True)
            s=lst.read_text()
            if role=='emitter':
                frag=s[s.index('static_top_check:\n'):s.index('static_low_end:\n')]
                assert 'A6 rr' in frag and 'B5 rr' in frag and 'B4 rr' in frag and frag.count('4C rr rr')==3
                rows.append([name,role,'relocatable listing',frag.strip()])
            else:
                for sym,status in [('rt_underflow',1),('rt_static_bounds',7)]:
                    pos=m[sym];expected=bytes([0xa9,status,0x4c])+m['halt'].to_bytes(2,'little')
                    if cross:
                        assert 0x8000<=pos<0x9ffa
                        im=(target_dir/'game.nes').read_bytes();actual=im[16+pos-32768:16+pos-32768+5]
                    else:
                        inp=q/'raw-fail.vtl'; inp.write_text(' '.join(f'$=:({pos+i})' for i in range(5)))
                        actual=sp.check_output([d/'tree/target/debug/vtlxx6502',inp])
                    assert actual==expected
                    off=s.index(sym+':\n'); assert re.search(r'A9 '+f'{status:02X}'+r'.*lda #'+str(status),s[off:off+440])
                    rows.append([name,role,sym,f'{pos:04x} {actual.hex()}'])
    return rows
