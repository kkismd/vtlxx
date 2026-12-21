"""Match each executed instruction group to its baseline; never assume equal PCs or lengths."""
import json
import os
import platform
import re
import subprocess as sp
from collections import Counter
from pathlib import Path
from run_load import HERE,OLD,VARIANTS,EMITTER,read,prev,old,state,put,sha
from probes_load import seq,check

def rom(d):
    cost=d/'nes/cost'
    return (cost/'game.nes').read_bytes()[16:32784],prev.labels(cost/'cross.lbl')

def cut(name,out,turn):
    """Only a full selector+JSR in the *baseline* can identify a substituted load."""
    ev=out/'evidence';ref=out/'base'; d=out/name
    oldim,oldsy=rom(ref);im,sy=rom(d)
    def rows(n):
        return sorted([r for r in read(ev/(n+'-attribution.csv')) if int(r['update'])==turn],key=lambda r:int(r['pc'],16))
    base,new=rows('base'),rows(name)
    def at(r): return int(r['pc'],16)
    def get(im,p,n): return im[p-32768:p-32768+n]
    def common(r): return r['owner'],r['category'],int(r['visits'])
    def cycle(rs): return sum(int(r['cycles']) for r in rs)
    totals=Counter();site=[]; placement=[]
    a=b=0
    while a<len(base):
        r,c=base[a],new[b]; p,q=at(r),at(c); owner,cat,vis=common(r)
        assert common(c)==common(r),(r,c)
        fn=base[a+1]['runtime'] if a+1<len(base) and at(base[a+1])==p+2 else ''
        if r['opcode']=='a2' and fn in ('rt_load_reg','rt_load_reg_byte'):
            byte=fn.endswith('byte');kind='byte' if byte else 'word';idx=get(oldim,p+1,1)[0]
            direct=name in (kind,'both')
            s=seq(oldsy,byte,idx,False);t=seq(sy,byte,idx,direct)
            assert get(oldim,p,5)==s and get(im,q,len(t))==t
            rs=base[a:a+2];cs=new[b:b+2+direct]
            assert [at(v)-q for v in cs]==([0,2,4] if direct else [0,2])
            assert all(common(x)==common(r) for x in rs+cs)
            assert cs[-1]['runtime']==('rt_push' if direct else fn)
            v,w=cycle(rs),cycle(cs)
            site.append([name,turn,owner,cat,kind,f'{p:04x}',f'{q:04x}',s.hex(),t.hex(),vis,v,w])
            totals[cat,kind,'visits']+=vis
            a+=len(rs);b+=len(cs)
        else:
            assert r['opcode']==c['opcode'] and r['runtime']==c['runtime'],(r,c)
            kind='nonload';v,w=cycle([r]),cycle([c])
            if v!=w:
                op=oldim[p-32768]
                if op in (0x10,0x30,0x50,0x70,0x90,0xb0,0xd0,0xf0):
                    def branch(image,pc,cy):
                        target=pc+2+int.from_bytes(get(image,pc+1,1),'little',signed=True)
                        cross=int((pc+2)//256!=target//256)
                        taken,rest=divmod(cy-2*vis,1+cross)
                        assert not rest and 0<=taken<=vis
                        return cross,taken
                    x,taken=branch(oldim,p,v);y,other=branch(im,q,w)
                    assert taken==other and v-w==(x-y)*taken
                    why=f'taken={taken};page-cross={x}->{y}'
                else:why='unattributed residual'
                placement.append([name,turn,owner,cat,f'{p:04x}',f'{q:04x}',r['opcode'],vis,v,w,v-w,why])
            a+=1;b+=1
        totals[cat,kind,'base']+=v;totals[cat,kind,'new']+=w
    assert b==len(new)
    sums=[[name,turn,cat,kind,totals[cat,kind,'visits'] if kind!='nonload' else '',
           totals[cat,kind,'base'],totals[cat,kind,'new'],totals[cat,kind,'base']-totals[cat,kind,'new']]
          for cat in ('other','condition','value') for kind in ('word','byte','nonload')]
    assert sum(row[6] for row in sums)==cycle(new)
    return sums,site,placement

def collect(out):
    ev=out/'evidence';check(out)
    sums=[];site=[];delta=[];maps=[];sizes=[];timing=[];hashes=[];sim=[];nes=[];comp=[];art=[]
    for name in VARIANTS:
        d=out/name;n=d/'nes';cost=n/'cost'
        for t in (1,2):
            a,b,c=cut(name,out,t);sums+=a;site+=b;delta+=c
        m=json.loads((cost/'addresses.json').read_text());z={k:m['stops'][k]-v for k,v in m['entries'].items()}
        shell=sum(z[k] for k in ('notify','enable','begin','done','sync','sample','turn'))
        sizes.append([name,sum(z.values())-shell,shell,m['driverEnd']-m['driver'],m['driverEnd']-m['arena'],
                      24576,(cost/'game.nes').stat().st_size,sha(cost/'game.nes')])
        for link,path in [('native',d/'raw.map'),('nes',cost/'cross.map')]:
            sec=path.read_text().split('Segment list:')[1].split('Exports list')[0]
            for seg,a,b,num in re.findall(r'^(\w+)\s+([0-9A-F]{6})\s+([0-9A-F]{6})\s+([0-9A-F]{6})\s+',sec,re.M):
                maps.append([name,link,seg,a,b,int(num,16)])
        modes=[m for m,*_ in old.MODES if name in ('base','both') or m=='cost']
        assert sorted(v.name for v in n.iterdir())==sorted(modes)
        for mode in modes:
            dr=n/mode
            for f in ('game.vtl','game.nes'):hashes.append([name,mode,f,sha(dr/f)])
            obs=(dr/'trace.txt').read_text().splitlines()
            nes.extend([name+' '+mode,next(l for l in (dr/'check.lua').read_text().splitlines() if l.startswith('want=')),
                *[l for l in obs if l.startswith(('RESET ','NMI ','RTI ','CLEAR ','PAD ','HANDOFF ','synthetic ','VTLXX_'))]])
            if mode not in ('cost','pad','late'):continue
            records=(dr/'observed.txt').read_text().splitlines()
            sel=lambda tag:[state.fields(l) for l in records if l.startswith(tag+' ')]
            exact,wait,pub=map(sel,['EXACT','WAIT','HANDOFF'])
            assert len(exact)==len(wait)==len(pub)==2
            for turn,(e,w,h) in enumerate(zip(exact,wait,pub),1):
                assert int(e['net'])==int(e['wall'])-int(e['nmi'])==int(h['bodyCPU'])
                assert int(w['freshNMI'])==1 and (mode!='late' or int(w['delayNMI'])>=2)
                timing.append([name,mode,turn,e['wall'],e['nmi'],e['count'],e['net'],h['minSP'],h['maxDepth'],w['doneClearWall'],w['delayNMI'],w['clearPublishWall'],w['freshNMI']])
        for f in sorted((d/'sim').glob('*.vtl')):
            hashes.append([name,'sim',f.name,sha(f)])
        files=sorted((d/'sim').glob('*.stdout'));assert len(files)==15
        for f in files:sim.extend([name+' '+f.name,f.read_text().rstrip()])
        cp=(d/'compile.txt').read_text().split();assert cp[4]=='WINDOW'
        comp.append([name,*cp[:4],cp[5],sha(d/'sim/load.stdout')])
        for f in (d/'tree'/EMITTER,d/'tree/crates/vtlxx/6502/runtime/state.s',d/'sim/correctness.prg',cost/'cross.bin'):
            art.append(f'{sha(f)}  {f.relative_to(out)}')
    for file,head,rows in [('savings','variant update category operation visits baseline measured saved',sums),
            ('loads','variant update owner category operation old_pc pc old_hex hex visits baseline measured',site),
            ('layout','variant update owner category old_pc pc opcode visits baseline measured saved reason',delta),
            ('timing','variant mode update wall nmi_cycles nmi_count net min_SP max_depth done_clear delay_nmis clear_publish fresh_nmis',timing),
            ('inputs-rom','variant condition file sha256',hashes),
            ('resources','variant game_bytes shell_bytes driver_bytes arena_used arena_capacity rom_bytes cost_rom_sha256',sizes),
            ('segments','variant link segment start end bytes',maps),('compile','variant source_sha input_bytes jsr return cycles stdout_sha',comp)]:
        put(ev,file+'.csv',head,rows)
    for fn,rows in [('sim.txt',sim),('nes.txt',nes),('artifacts.txt',art)]:
        (ev/fn).write_text('\n'.join(rows)+'\n')
    host=[platform.platform(),platform.python_version()]
    for cmd in [('cargo','--version'),('rustc','--version'),('ca65','-V'),('ld65','-V'),('sim65','-V')]:
        host.append(sp.check_output(cmd,stderr=sp.STDOUT,text=True).strip())
    for p in [*state.PATCHES,state.COMPARE/'direct/compiler.patch',OLD/'push.patch',OLD/'store.patch',HERE/'compiler.patch',
              Path(os.environ['MESEN_ARCHIVE']),Path(os.environ['MESEN_AGENT']),Path(os.environ['MESEN_AGENT']).with_name('MesenCore.so')]:
        host.append(f'{sha(p)}  {p.name}')
    (out/'host.txt').write_text('\n'.join(host)+'\n')
