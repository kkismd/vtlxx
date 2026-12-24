"""Build #1120 through the unchanged product CLI and replay the D1 scenarios."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess as sp
import sys
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
D1 = HERE.parent/'audio-periodic'
BASE = '46a1ee09dd113dfdd314f825af1cb4110aca3508'
spec = importlib.util.spec_from_file_location('periodic', D1/'run.py')
periodic = importlib.util.module_from_spec(spec)
spec.loader.exec_module(periodic)
hud, once, ROOT, dump, sha = periodic.hud, periodic.once, periodic.ROOT, periodic.dump, periodic.sha
from nes_sound import CPU_HZ, FRAME_RATE, read_pcm
from measurement import measure_signal

def compose(prior, probes, isolated):
    s = once(prior, ':=$4015,1 :=$4003,0',
             ':=$4004,$5A :=$4005,$08 :=$4006,$40 :=$4015,'+('2' if isolated else '3')+' :=$4003,0')
    s = once(s,'&=turn [',(HERE/'effects.vtl').read_text()+'\n&=turn [')
    s = once(s,'done=() oamprep=()', 'done=() effect=() oamprep=()')
    if probes:
        # Only a supplementary ROM: consecutive invocations deliberately overlap.
        s = once(s,'\nbgidle=()\n','\n'+'\n'.join(f'@L=.EVENT,{event} effect=()' for event in probes)+'\n@L=.EVENT,0\nbgidle=()\n')
    return s

def observer(isolated):
    old = periodic.checks()
    s = once(old, 'a==0x4003 or a==0x4015','a==0x4003 or (a>=0x4004 and a<=0x4007) or a==0x4015')
    s = once(s,'{0x4015,1},{0x4003,0}', '{0x4004,90},{0x4005,8},{0x4006,64},{0x4015,'+('2' if isolated else '3')+'},{0x4003,0}')
    # All other I/O still belongs to the precise D1 matcher. For the two event
    # registers the appended observer checks every post-init write, incl. idle.
    s = once(s,'else\n  assert(enabled and initDone and begin','elseif (a==0x4006 or a==0x4007) and not begin then\n  assert(initDone and enabled)\n else\n  assert(enabled and initDone and begin')
    return s+'\n'+(HERE/'effects-check.lua').read_text()

def entries(case, head, res, isolated):
    prg=(case/'game.nes').read_bytes()[16:32784]
    get=lambda n: prg[head['entry'][n]-32768:head['stop'][n]-32768]
    d1=json.loads((D1/'evidence/resources.json').read_text())
    assert get('notify').hex()==d1['code']['notify']
    init=bytes.fromhex('a9b0 8d0040 a908 8d0140 a9ef 8d0240 a900 8d4006 a95a 8d0440 a908 8d0540 a940 8d0640')+bytes((0xa9,2 if isolated else 3))+bytes.fromhex('8d1540 a900 8d0340 60')
    assert get('apuinit')==init
    regs=int(re.search(r'^al (\w+) \.rt_regs$',(case/'cross.lbl').read_text(),re.M)[1],16)
    assert get('trigger')==bytes((0xa5,regs,0x8d,6,0x40,0xa5,regs+2,0x8d,7,0x40,0x60))
    assert d1['cross_sha']==res['cross_sha'] and d1['segments']==res['segments']
    target=b'\x20'+head['entry']['effect'].to_bytes(2,'little')
    # A driver directly JSRs chunks; optionally one chunk contains the probe calls.
    # Do not accidentally classify a pair of operand bytes as a call: search
    # only the known turn owner and the explicitly emitted probe sequence.
    block=get('turn')
    assert block.count(target)==1
    after=[head['entry']['turn']+block.index(target)+3]
    if head['fixture']:
        # First call sits after the end of the last named procedure.
        end=head['DRIVER']-32768
        start=head['stop']['turn']-32768
        for m in re.finditer(re.escape(target),prg[start:end]): after.append(start+32768+m.end())
    assert len(after)==1+len(head['fixture'])
    assert after[0]==head['prepCall']
    head['effectReturns']=after
    return {n:get(n).hex() for n in ('apuinit','notify','trigger','effect')}

def case_run(cli,out,chrpath,name,mode,tail,body,maze,previous,probes=(),isolated=False,save_pcm=False):
    case=out/name;case.mkdir()
    _,prior=hud.compose(body,tail,mode['physical'])
    prior=periodic.compose(prior)
    assert sha(body+prior.encode('ascii'))==previous[mode['origin']]['source']
    data=body+compose(prior,probes,isolated).encode('ascii')
    src=case/'game.vtl';src.write_bytes(data)
    head,res=hud.linked(cli,case,src,chrpath)
    long=name=='cost'
    head.update(fixture=list(probes),longRun=long,lateMotion=name=='late',restartDelay=name.startswith('restart-late'),
                expectedCount=sum(bool(w[24]&63) for w in mode['want']),want=mode['want'],
                physical=mode['physical'],delayed=mode['late'],loadCheck=mode['key']=='load',
                synthetic=mode['key']=='death',maze=maze)
    code=entries(case,head,res,isolated)
    script=case/'check.lua'
    script.write_text('\n'.join(f'{k}={hud.lua(v)}' for k,v in head.items())+'\n'+observer(isolated))
    wav=case/'diagnostic.wav' if save_pcm or long else None
    logs=hud.run(os.environ['MESEN_AGENT'],case/'game.nes',script,280 if long else 150,audio=wav,
                 marker='VTLXX_EFFECTS_COMPLETE',input_spec='0:right@1-149' if mode['physical'] else None,timeout=100)
    events=list(map(json.loads,(logs/'stdout.jsonl').read_text().splitlines()))
    log=next(e['text'] for e in events if e['event']=='lua_log')
    summary=next(e for e in events if e['event']=='summary')
    (case/'trace.txt').write_text(log+'\n')
    for m in ('VTLXX_MAZE_GAME_COMPLETE','VTLXX_HUD_COMPLETE','VTLXX_PERIODIC_COMPLETE','VTLXX_EFFECTS_COMPLETE'):
        assert log.splitlines().count(m)==1
    def parse(kind):
        return [{k:int(v) for k,v in re.findall(r'(\w+)=(\d+)',l)} for l in log.splitlines() if l.startswith(kind+' ')]
    frames,fx,handoff=parse('OAMFRAME'),parse('FX'),parse('HANDOFF')
    assert len(frames)==len(fx)==len(handoff)==len(mode['want'])
    for r,e,h,w in zip(frames,fx,handoff,mode['want']):
        # D1's driver stopwatch also covered the newly inserted call. Split
        # out that independently observed interval (outer JSR through RTS).
        assert r['update']==e['update'] and w[24]&255==e['event'] and r['nmi']==98*r['frameGap']
        assert h['done']==e['done'] and (not e['trigger'] or e['done']<e['trigger']<h['publish'])
        e['publish']=h['publish']
        r['effect']=e['cycles'];r['driver']-=r['effect']
        assert r['driver']>0 and r['remaining']>0
        assert r['wall']==sum(r[k] for k in ('nmi','game','sample','effect','wait','delay','driver','prep','hudPrep','transfer','dma'))
    enable, restored,nmi,spmin=map(int,re.search(r'APUCHECK enable=(\d+) restored=(\d+) cycles=(\d+) nmiMinSP=(\d+)',log).groups())
    assert nmi==98 and (not long or restored>=257)
    row=dict(updates=len(fx),source=sha(data),rom=sha((case/'game.nes').read_bytes()),enable=enable,restored=restored,nmi=nmi,min_nmi_sp=spmin)
    result=dict(row=row,timing=frames,events=fx,supplement=parse('FIXTURE'))
    if save_pcm:
        rate,samples=read_pcm(wav)
        assert summary['start_frame']==1 and abs(len(samples)/rate-summary['frames_executed']/FRAME_RATE)<=1/FRAME_RATE
    if long:
        res.update(code=code,chr_sha=sha(chrpath.read_bytes()),body_sha=sha(body))
        result.update(resources=res,periodic_pcm=periodic.check_pcm(wav,summary,enable))
    print(name,len(fx),'updates;',sum(bool(e['trigger']) for e in fx),'game triggers',flush=True)
    return result

def main(out,only=None):
    assert __debug__;out.mkdir(parents=True,exist_ok=False)
    for ref, path in ((BASE,str(HERE.relative_to(ROOT))),(hud.PRODUCT,'experiments')):
        sp.run(['git','diff','--exit-code',ref,'--','.',':(exclude)'+path],cwd=ROOT,check=True)
    proofs=out/'evidence';proofs.mkdir()
    tails,modes=periodic.cases()
    previous=json.loads((D1/'evidence/roms.json').read_text())
    body=hud.read_pin('game.vtl')
    assert len(body)==9818 and sha(body)=='85f4bcc9f744527841a119c32ae81b6cc2a0628ff113d629c155833717ff54ae'
    maze=list(map(int,re.search(rb'\.MAZE := \[([^\]]+)\]',body)[1].split()))
    chrpath=out/'maze.chr';chrpath.write_bytes(hud.chr_image())
    sp.run(['cargo','build','--workspace','--locked'],cwd=ROOT,check=True)
    cli=Path(os.environ.get('CARGO_TARGET_DIR',ROOT/'target')).resolve()/'debug/vtlxx6502'
    dump(out/'local-cli.json',dict(sha256=sha(cli.read_bytes()),rustc=sp.check_output(['rustc','--version'],text=True).strip()))
    scenarios={k:dict(origin=k) for k in modes}
    scenarios['priority-probe']=dict(origin='cost',probes=(4,4,17,0,36))
    for k in ('edges','death','restart-late'):
        scenarios[k+'-isolated']=dict(origin=k,isolated=True)
    results={}
    for name,options in scenarios.items():
        if only and name!=only: continue
        origin=options['origin']
        mode=dict(modes[origin],origin=origin)
        results[name]=case_run(cli,out,chrpath,name,mode,tails[origin],body,maze,previous,
                    probes=options.get('probes',()),isolated=options.get('isolated',False),
                    save_pcm=origin in ('edges','death','restart-late'))
    if only:
        assert only in results, 'unknown scenario'
        return
    assert len(results)==24
    rows={k:results[k]['row'] for k in modes}
    timings=[dict(mode=k,**r) for k in modes for r in results[k]['timing']]
    effects=[dict(mode=k,**e) for k in modes for e in results[k]['events']]
    assert len(rows)==20 and len(timings)==len(effects)==39 and sum(bool(e['trigger']) for e in effects)==9
    dump(proofs/'roms.json',rows);dump(proofs/'events.json',effects);dump(proofs/'timing.json',timings)
    dump(proofs/'resources.json',results['cost']['resources'])
    logs=[]
    for k in ('cost','edges','death','last-hit','pad','late','restart-late','priority-probe'):
        logs += ['['+k+']']+[l for l in (out/k/'trace.txt').read_text().splitlines()
          if l.startswith(('FX ','FIXTURE ','OAMVB ','BGENABLE ','APU','CLEAR ','PAD ','VTLXX_','synthetic '))]
    (proofs/'representative.log').write_text('\n'.join(logs)+'\n')
    pcm=dict(periodic=results['cost']['periodic_pcm'],signals={})
    for k in ('edges','death','restart-late'):
        muted=k+'-isolated'
        assert results[k]['timing']==results[muted]['timing'] and results[k]['events']==results[muted]['events']
        a,b=[(out/n/'game.nes').read_bytes() for n in (k,muted)]
        assert [(x,y) for x,y in zip(a,b,strict=True) if x!=y]==[(3,2)]
        ev=next(e for e in results[k]['events'] if e['trigger'])
        pcm['signals'][k]=measure_signal(out/k,out/muted,ev)
        pcm['signals'][k].update(control_source=results[muted]['row']['source'],control_rom_sha=results[muted]['row']['rom'])
        if k=='restart-late': assert pcm['signals'][k]['silent_before_publish']
    dump(proofs/'pcm.json',pcm)
    supp=results['priority-probe']['supplement']
    assert [v['winner'] for v in supp]==[4,4,16,0,32]
    assert 0<supp[2]['trigger']-supp[0]['trigger']<CPU_HZ//240
    dump(proofs/'supplement.json',dict(row=results['priority-probe']['row'],events=supp))

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('output',type=Path);p.add_argument('--case')
    a=p.parse_args();main(a.output.resolve(),a.case)
