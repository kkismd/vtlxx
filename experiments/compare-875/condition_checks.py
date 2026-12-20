"""Representative independent runtime check and isolated instruction-template controls."""
import json,operator,os,re,subprocess
from baseline import HERE,ROM,prev
from conditions import write,form

def spot(d,ev,sy):
    # Independent of source template generation and the site lookup table:
    # the tail of hit scans L=3,4,5 after its increment. Identify the real
    # caller via literal load of 5 + rt_push + JSR rt_lt + JSR condition pop.
    b=(d/'game.nes').read_bytes()[16:32784];m=json.loads((d/'addresses.json').read_text())
    lo,hi=m['entries']['hit'],m['stops']['hit']
    needle=bytes.fromhex('a20b')+form(sy['rt_load_reg'])+bytes.fromhex('a905a200')+form(sy['rt_push'])+form(sy['rt_lt'])+form(sy['rt_pop_condition'])+bytes.fromhex('d0034c')
    off,=[lo+i.start() for i in re.finditer(re.escape(needle),b[lo-32768:hi-32768])]
    cmp=off+12; pop=cmp+3; yes=pop+8; no=int.from_bytes(b[pop-32768+6:pop-32768+8],'little')
    lua=d/'counter.lua'; lua.write_text((d/'check.lua').read_text()+f"""
local held,t0,t1,t2,t3=nil,0,0,0,0
at({off},function() if active then
 assert(not held); held=rd({sy['rt_regs']+22})+256*rd({sy['rt_regs']+23}); t0=net() end end)
at({sy['rt_lt']},function() if held then
 local sp=st()['cpu.sp']; assert(rd(0x101+sp)+256*rd(0x102+sp)=={cmp+2});t1=net()-6 end end)
at({pop},function() if held then t2=net() end end)
at({pop+3},function() if held then t3=net() end end)
local function endAt(a,ok) at(a,function() if held then
 assert((held<5)==ok);emu.log(('COUNTER %d %d %d %d %d %d'):format(turn,held,t1-t0,t2-t1,t3-t2,net()-t3));held=nil end end) end
endAt({yes},true);endAt({no},false)
""")
    logs=prev.nesrun.run(os.environ['MESEN_AGENT'],d/'game.nes',lua,90,marker='VTLXX_MAZE_GAME_COMPLETE',timeout=60)
    log=next(e['text'] for e in map(json.loads,(logs/'stdout.jsonl').read_text().splitlines()) if e['event']=='lua_log')
    counter=[l for l in log.splitlines() if l.startswith('COUNTER ')]
    events=[l.split() for l in (ev/'observations.txt').read_text().splitlines() if l.startswith('OBS ') and l.split()[2]=='199.13']
    assert len(counter)==len(events)==24
    for i,(line,raw) in enumerate(zip(counter,events)):
        _,turn,value,*interval=line.split()
        assert turn==raw[1] and int(value)==3+i%3 and interval==raw[5:9]
    assert prev.sha(d/'game.nes')==ROM
    (ev/'counter.txt').write_text(f'hit PC ${off:04X}, runtime lt ${sy["rt_lt"]:04X}, actual return ${pop:04X}\n'+ '\n'.join(counter)+'\n')

def controls(cli,out,ev):
    limits=[]
    for n in (14,15,16):
        for e,room in [('AL',1),('AL==1',2)]:
            src=out/'depth.vtl';src.write_text('A=1 ~='+','.join(map(str,range(1,n+1)))+' %='+e+' [ ?="T" ] ?="E" '+' ?="," ?=~'*n)
            p=subprocess.run([cli,src],capture_output=True)
            status=0 if n+room<=16 else 2
            want=('TE'+''.join(','+str(k) for k in range(n,0,-1))) if not status else ''
            assert p.returncode==status and p.stdout.decode()==want
            limits.append(f'depth {n} condition {e}: status {status}, stdout {want!r}')
    (ev/'stack.txt').write_text('\n'.join(limits)+'\n')
    ops={'==':(operator.eq,'beq'), '!=':(operator.ne,'bne'), '<':(operator.lt,'bcc'), '>=':(operator.ge,'bcs'),'>':(operator.gt,'bcc'),'<=':(operator.le,'bcs')}
    edges=(0,127,128,255);asm=['.export _main','.segment "ZEROPAGE"','left:.res 1','right:.res 1','.segment "CODE"','_main:'];n=0
    fragment=[]
    for op in ['nonzero',*ops]:
        for mode in (['single'] if op=='nonzero' else ['immediate','selector']):
            cycles=3 if mode=='single' else (5 if mode=='immediate' else 6)
            reverse=op in ('>','<=')
            for l in edges:
                for r in ((0,) if mode=='single' else edges):
                    n+=1; asm+=['lda #'+str(l),'sta left','lda #'+str(r),'sta right']
                    rhs='#'+str(r) if mode=='immediate' else 'right'
                    seq=['lda '+(rhs if reverse else 'left')]
                    if mode!='single':seq+=['cmp '+('left' if reverse else rhs)]
                    ok=bool(l) if mode=='single' else ops[op][0](l,r)
                    branch='bne' if mode=='single' else ops[op][1]
                    asm+=seq+[branch+' yes'+str(n),'jmp no'+str(n),'yes'+str(n)+':','jmp '+('next'+str(n) if ok else 'fail'),'no'+str(n)+':','jmp '+('fail' if ok else 'next'+str(n)),'next'+str(n)+':']
            fragment.append(dict(op=op,rhs=mode,order='rhs,lhs' if reverse else 'lhs,rhs',branch=branch,bytes=7 if mode=='single' else 9,true_no_cross=cycles+3,false=cycles+5,true_cross=cycles+4))
    asm+=['lda #0','ldx #0','rts','fail: lda #1','ldx #0','rts'];s=out/'fragments.s';s.write_text('\n'.join(asm)+'\n')
    prev.cmd('cl65','-t','sim6502',s,'-o',out/'fragments.bin'); prev.cmd('sim65',out/'fragments.bin')
    write(ev/'templates.csv',fragment)
    (ev/'fragment-check.txt').write_text(f'{n} isolated unsigned true/false routing checks passed (sim65); cycles in templates.csv are static, not game measurements.\n')
