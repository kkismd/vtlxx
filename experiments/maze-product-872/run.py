"""Rebuild the pinned, unmodified product. Output dir must be new."""
from pathlib import Path
import csv, json, os, re, struct, subprocess as sp, sys
sys.dont_write_bytecode=True
from inputs import HERE,ROOT,ARCHIVE,PRODUCT,load,sha
import nes_check

def dump(path,name,obj):
    (path/name).write_text(json.dumps(obj,ensure_ascii=False,sort_keys=True,indent=1)+'\n')
def check(*args,**kw): return sp.check_output(args,**kw)
def labels(file):
    return {k:int(a,16) for a,k in re.findall(r'^al (\w+) \.(\S+)$',file.read_text(),re.M)}
def segments(file):
    s=file.read_text().split('Segment list:')[1].split('Exports list')[0]
    return {k:[a,b,int(n,16)] for k,a,b,n in re.findall(r'^(\w+)\s+([0-9A-F]{6})\s+([0-9A-F]{6})\s+([0-9A-F]{6})\s+',s,re.M)}
def simlink(out):
    modules='target/sim65_cli frontend/basic frontend/source compiler/session compiler/arena compiler/emitter compiler/owner compiler/binding target/zp_layout runtime/state runtime/primitives runtime/arithmetic target/sim65_adapter'.split()
    objects=[]
    for m in modules:
        o=out/(m.split('/')[-1]+'.o')
        check('ca65','-t','sim6502',ROOT/f'crates/vtlxx/6502/{m}.s','-o',o); objects.append(o)
    check('ld65','-t','sim6502','-m',out/'sim.map','-Ln',out/'sim.lbl','-o',out/'sim.prg',*objects,'sim6502.lib')
    return labels(out/'sim.lbl')
def stdout(data): return [[int(word) for word in line.split(',')] for line in data.decode('ascii').splitlines()]
def fields(line): return dict(re.findall(r'(\w+)=(\w+)',line))

def main(archive,out):
    out.mkdir(parents=True,exist_ok=False); e=out/'evidence';e.mkdir(); tails={}
    # On the issue branch this compares the complete current production tree to the fixed base.
    assert sp.run(['git','-C',ROOT,'diff','--quiet',PRODUCT,'--','.',':(exclude)experiments/maze-product-872']).returncode==0
    body,sims,roms,wants,modes,olddepth=load(archive)
    (e/'game.vtl').write_text(body)
    for family,srcs in [('sim',sims),('nes',roms)]:
        cat=out/family;cat.mkdir()
        tails[family]={}
        for k,src in srcs.items():
            assert src.startswith(body)
            (cat/(k+'.vtl')).write_bytes(src.encode('ascii'))
            tails[family][k]=src[len(body):]
    dump(e,'tails.json',tails)
    dump(e,'oracle.json',{'sim':wants,'nes':modes})
    check('cargo','build','--workspace','--locked',cwd=ROOT)
    target=Path(os.environ.get('CARGO_TARGET_DIR',ROOT/'target')).resolve()/'debug'
    rust=target/'vtlxx'; cli=target/'vtlxx6502'
    probe=out/'probe'; (probe/'src').mkdir(parents=True)
    (probe/'src/main.rs').write_bytes((HERE/'stack.rs').read_bytes())
    (probe/'Cargo.toml').write_text('[package]\nname="maze-stack-probe"\nversion="0.0.0"\nedition="2024"\n[dependencies]\nvtlxx={path='+json.dumps(str(ROOT/'crates/vtlxx'))+'}\n')
    (probe/'Cargo.lock').write_bytes((ROOT/'Cargo.lock').read_bytes())
    check('cargo','build','--offline','--target-dir',probe/'target',cwd=probe)
    stack=probe/'target/debug/maze-stack-probe'
    sm=simlink(out)
    assert sm['rt_depth']==olddepth and [sm[k]-olddepth for k in ['rt_stack_lo','rt_stack_hi']]==[1,17]
    raw=out/'raw';raw.mkdir()
    simrows={}; rust_prefix=0
    for k,src in sims.items():
        p=out/'sim'/(k+'.vtl');data=p.read_bytes()
        # Native raw CLI: explicit seed for repeatable product link. No random call in the workload.
        env=nes_check.capture_link(raw) if k=='synthetic' else os.environ
        rr=check(rust,p,'--seed','1')
        nr=check(cli,p,'--seed','1','--cycle-limit','100000000',env=env)
        sr=check('sim65','-x','200000000',out/'sim.prg',input=struct.pack('<H',len(data))+data)
        want=wants[k]
        assert stdout(sr)==stdout(nr)==want,(k,stdout(sr),stdout(nr),want)
        logical=[r[:25]+[0,4660,0] for r in want] if k!='synthetic' else want
        assert stdout(rr)==logical,(k,stdout(rr),logical)
        if k!='synthetic':
            # Each prefix immediately after game (before observer printing and popping the sentinel);
            # the helper inspects the unmodified Rust Machine, not raw address 8.
            hit=list(re.finditer(r'^game=\d+\n',src,re.M))
            assert len(hit)==len(want)
            for h,row in zip(hit,want,strict=True):
                p2=out/'rust-prefix.vtl';p2.write_text(src[:h.end()])
                state=json.loads(check(stack,p2))
                assert state==[row[:25],[4660]];rust_prefix+=1
        state=json.loads(check(stack,p))
        assert state[1]==[],(k,state)
        simrows[k]=dict(source=sha(data),rust=sha(rr),raw=sha(nr),sim65=sha(sr),rows=len(want),exit=0)
    assert rust_prefix==22
    nesrows={}; logs=[]; timing=[]; addr=None
    for name,mode in modes.items():
        case=out/'runs'/name
        src=out/'nes'/(name+'.vtl')
        m,log=nes_check.check(cli,case,src,mode)
        select=[s for s in log.splitlines() if s.startswith(('RESET ','NMI ','RTI ','PAD ','CLEAR ','HANDOFF ','JSR ','SYNC ','synthetic ','VTLXX_MAZE_GAME_COMPLETE'))]
        assert sum(x.startswith('HANDOFF ') for x in select)==len(mode['want'])
        logs+=['['+name+']',*select]
        nesrows[name]=dict(source=sha(src.read_bytes()),rom=m['sha'],updates=len(mode['want']))
        if name in ('cost','pad','late'):
            get=lambda t:[fields(x) for x in select if x.startswith(t+' ')]
            for j,h,c,s in zip(get('JSR'),get('HANDOFF'),get('CLEAR'),get('SYNC'),strict=True):
                assert int(j['net'])==int(j['wall'])-int(j['nmi'])==int(h['bodyCPU'])
                timing.append(dict(mode=name,**j,minSP=h['minSP'],valueDepth=h['maxDepth'],sample=h['sample'],delayNMIs=c['postworkNMIs'],done_clear=s['done_clear'],clear_publish=s['clear_publish'],fresh=s['new']))
        if name=='cost': addr=m
    assert len(nesrows)==18 and len(timing)==6
    (e/'nes.log').write_text('\n'.join(logs)+'\n')
    dump(e,'sim.json',simrows);dump(e,'nes.json',nesrows);dump(e,'timing.json',timing)
    sizes={k:addr['stops'][k]-v for k,v in addr['entries'].items()}
    shell=sum(sizes[k] for k in ('notify','enable','begin','done','sync','sample','turn'))
    cost=out/'runs/cost';used=addr['driverEnd']-addr['arena']
    maps={k:segments(p) for k,p in [('nes',cost/'cross.map'),('sim65',out/'sim.map'),('raw',raw/'cross.map')]}
    capacity=maps['nes']['ARENA'][2]
    assert addr['arena']==int(maps['nes']['ARENA'][0],16) and 0<used<=capacity
    links={k:{'bytes':p.stat().st_size,'sha256':sha(p.read_bytes())} for k,p in [('nes',cost/'cross.bin'),('sim65',out/'sim.prg'),('raw',raw/'cross.bin')]}
    dump(e,'resources.json',dict(procedures=sizes,game=sum(sizes.values())-shell,shell=shell,driver=addr['driverEnd']-addr['driver'],static_bytes=480,arena_used=used,arena_free=capacity-used,segments=maps,links=links,physical={k:labels(cost/'cross.lbl')[k] for k in ('rt_storage','rt_depth','rt_stack_lo','rt_stack_hi','cc_arena')},cost_jsr=addr['gamecall'],game_entry=addr['entries']['game'] ))
    dump(out,'local-cli-digests.json',{p.name:sha(p.read_bytes()) for p in [rust,cli]})
    print('15 sim65/raw/Rust cases, 22 prefix probes, 18 NES modes verified; evidence:',e)
if __name__=='__main__': main(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve())
