"""Replay the #1119 periodic Pulse 1 diagnosis on the #1113 formal NES scenarios."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess as sp
import sys
import wave

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
PARENT = HERE.parent / 'render-hud-1113'
spec = importlib.util.spec_from_file_location('hud1113', PARENT/'run.py')
hud = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hud)
from nes_sound import CPU_HZ, FRAME_RATE, read_pcm, window_stats

BASE = '76cc5d91615fab75340be17915cabedd2f9a00a5'
ROOT, dump, sha = hud.ROOT, hud.dump, hud.sha


def once(text, before, after):
    assert text.count(before) == 1, before
    return text.replace(before, after)


def compose(before):
    old = '; No NMI read of Cell/stack/scratch, no I/O transfer.\n&=notify,8 [ :=$0610,1 ]'
    s = once(before, old, (HERE/'periodic.vtl').read_text().strip())
    return once(s, '\nenable=()\n', '\napuinit=()\nenable=()\n')


def cases():
    t = json.loads(hud.read_pin('tails.json'))['nes']
    m = json.loads(hud.read_pin('oracle.json'))['nes']
    assert set(t) == set(m) and len(t) == 18 and sum(len(v['want']) for v in m.values()) == 30
    setup, turns = t['restart'].split('enable=()\n')
    assert turns == 'turn=8\nturn=0\nturn=9\nturn=1\n'
    scores = (9,10,9999,10000,32767)
    t['display'] = setup+'enable=()\n'+''.join(f'@=.SCORE,{s} @H=11,1 turn=0\n' for s in scores)
    wants = []
    for score in scores:
        row = m['restart']['want'][1].copy()
        row[11] |= 0x100
        row[20] = score
        wants.append(row)
    m['display'] = dict(key='display', physical=False, late=False, want=wants)
    t['restart-late'] = once(t['restart'], 'done=()  sync=()', 'done=() I=0 *=I<400 [ I=I+1 ] sync=()')
    m['restart-late'] = {**m['restart'], 'late': True}
    return t,m


def checks():
    game = once((HERE.parent/'observe.lua').read_text(),
        'if (v & 128)~=0 then assert(main and not enabled and',
        'if (v & 128)~=0 and not enabled then assert(main and')
    draw = (PARENT/'hud-check.lua').read_text()
    # Delegate the former unconditional I/O-write prohibition to the precise
    # RESET/init/NMI whitelist. Keep the pad and DMA callbacks of the parent.
    draw = once(draw, "a==0x4014 or (a==0x4016 and physical)",
                "a==0x4000 or a==0x4001 or a==0x4002 or a==0x4003 or a==0x4015 or a==0x4014 or (a==0x4016 and physical)")
    draw = once(draw, "assert(a>=0x620 and a<=0x62f,'unreserved RAM write')",
                "if a==0x640 then return end\n assert(a>=0x620 and a<=0x62f,'unreserved RAM write')")
    return '\n'.join([game, draw, (HERE/'periodic-check.lua').read_text()])


def check_link(case, head, res):
    prg = (case/'game.nes').read_bytes()[16:32784]
    def body(name):
        return prg[head['entry'][name]-32768:head['stop'][name]-32768]
    # Complete emitted bodies (including RTS), not signatures within a larger body.
    nmi = body('notify')
    init = body('apuinit')
    assert nmi == bytes.fromhex('ad4006 2910 09ef 8d0240 ad4006 2908 4908 09b0 8d0040 ad4006 18 6901 8d4006 a901 8d1006 60'), nmi.hex()
    assert init == bytes.fromhex('a9b0 8d0040 a908 8d0140 a9ef 8d0240 a900 8d4006 a901 8d1540 a900 8d0340 60'), init.hex()
    assert res['segments']['TARGET_BSS'][1] < 0x610 < 0x620 <= 0x62f < 0x640 < 0x800
    return {'notify':nmi.hex(), 'apuinit':init.hex(), 'wrapper':prg[head['NMI']-32768:head['RTI']+1-32768].hex()}


def check_pcm(path, summary, enable):
    rate, samples = read_pcm(path)  # validates format and downmixes the two channels
    with wave.open(str(path), 'rb') as f:
        frames = f.getnframes()
        assert frames == len(samples)
    start = summary['start_frame']
    assert start == 1 and abs(frames/rate-summary['frames_executed']/FRAME_RATE)<=1/FRAME_RATE
    obs = []
    for cycle in range(2):
        for i, timer in enumerate((239,None,255,None)):
            off = cycle*32+i*8+3
            rms, hz = window_stats(samples,rate,start,enable,off)
            if timer is not None:
                expected = CPU_HZ/(16*(timer+1))
                assert rms>100 and hz is not None and abs(hz-expected)<=expected*0.02, (rms,hz)
            obs.append(dict(offset=off, start_sample=round((enable-start+off)*rate/FRAME_RATE),
                            rms=round(rms,4),hz=round(hz,4) if timer is not None else None))
    ratio = max(v['rms'] for v in obs[1::2])/min(v['rms'] for v in obs[::2])
    assert ratio<0.10, ratio
    return dict(channels=2,pcm_bits=16,hz=rate,samples_per_channel=frames,frames=summary['frames_executed'],
                start_frame=start,enable=enable,windows=obs,silence_tone_ratio=ratio)


def main(out, only=None):
    assert __debug__
    for ref, pattern in [(hud.PRODUCT, 'experiments'), (BASE, str(HERE.relative_to(ROOT)))]:
        sp.run(['git','diff','--exit-code',ref,'--','.',':(exclude)'+pattern],cwd=ROOT,check=True)
    out.mkdir(parents=True,exist_ok=False)
    proofs = out/'evidence'; proofs.mkdir()
    tails, modes = cases()
    body = hud.read_pin('game.vtl')
    maze = list(map(int,re.search(rb'\.MAZE := \[([^\]]+)\]',body)[1].split()))
    assert (len(maze),maze.count(0),maze.count(1)) == (224,131,93)
    previous = json.loads((PARENT/'evidence/roms.json').read_text())
    assert set(modes)==set(previous)
    chrpath=out/'maze.chr'; chrpath.write_bytes(hud.chr_image())
    sp.run(['cargo','build','--workspace','--locked'],cwd=ROOT,check=True)
    cli=Path(os.environ.get('CARGO_TARGET_DIR',ROOT/'target')).resolve()/'debug/vtlxx6502'
    dump(out/'local-cli.json', dict(sha256=sha(cli.read_bytes()),rustc=sp.check_output(['rustc','--version'],text=True).strip()))
    observer=checks(); rows={}; times=[]; proof=[]
    for name,mode in modes.items():
        if only and name!=only: continue
        case=out/name;case.mkdir()
        old,prior = hud.compose(body,tails[name],mode['physical'])
        assert sha(old)==previous[name]['source']
        data = body+compose(prior).encode('ascii')
        src=case/'game.vtl';src.write_bytes(data)
        head,res=hud.linked(cli,case,src,chrpath)
        code=check_link(case,head,res)
        long=name=='cost'
        head.update(longRun=long,lateMotion=name=='late',restartDelay=name=='restart-late',
                    want=mode['want'],physical=mode['physical'],delayed=mode['late'],
                    loadCheck=mode['key']=='load',synthetic=mode['key']=='death',maze=maze)
        script=case/'check.lua'
        script.write_text('\n'.join(f'{k}={hud.lua(v)}' for k,v in head.items())+'\n'+observer)
        wav=case/'diagnostic.wav' if long else None
        logs=hud.run(os.environ['MESEN_AGENT'],case/'game.nes',script,280 if long else 150,
                     screenshot=long,audio=wav,marker='VTLXX_PERIODIC_COMPLETE',
                     input_spec='0:right@1-149' if mode['physical'] else None,timeout=100)
        events=[json.loads(l) for l in (logs/'stdout.jsonl').read_text().splitlines()]
        log=next(e['text'] for e in events if e['event']=='lua_log')
        (case/'trace.txt').write_text(log+'\n')
        lines=log.splitlines()
        for m in ('VTLXX_MAZE_GAME_COMPLETE','VTLXX_HUD_COMPLETE','VTLXX_PERIODIC_COMPLETE'):
            assert lines.count(m)==1
        enable, restored, nmi, minsp=map(int,re.search(r'APUCHECK enable=(\d+) restored=(\d+) cycles=(\d+) nmiMinSP=(\d+)',log).groups())
        assert not long or restored>=257
        timing=[{k:int(v) for k,v in re.findall(r'(\w+)=(\d+)',l)} for l in lines if l.startswith('OAMFRAME ')]
        assert len(timing)==len(mode['want'])
        for r in timing:
            assert r['nmi']==nmi*r['frameGap'] and r['remaining']>0
            assert r['wall']==sum(r[k] for k in ('nmi','game','sample','wait','delay','driver','prep','hudPrep','transfer','dma'))
            times.append(dict(mode=name,**r))
        rows[name]=dict(updates=len(timing),source=sha(data),rom=sha((case/'game.nes').read_bytes()),enable=enable,nmi=nmi,
                        restored_at_marker=restored,nmi_min_sp=minsp)
        if name in ('cost','pad','late','restart-late','display'):
            proof += ['['+name+']']+[l for l in lines if l.startswith(('BGENABLE ','OAMVB ','APU','CLEAR ','VTLXX_'))]
        if long:
            (out/'screen.png').write_bytes((logs/'screen.png').read_bytes())
            res.update(code=code,chr_sha=sha(chrpath.read_bytes()),body_sha=sha(body))
            dump(proofs/'resources.json',res)
            dump(proofs/'pcm.json',check_pcm(wav,next(e for e in events if e['event']=='summary'),enable))
        print(name,len(timing),'updates verified',flush=True)
    expected_counts = (1,len(modes[only]['want'])) if only else (20,39)
    assert (len(rows),len(times)) == expected_counts
    dump(proofs/'roms.json',rows)
    dump(proofs/'timing.json',times)
    (proofs/'representative.log').write_text('\n'.join(proof)+'\n')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('output',type=Path,help='new output directory')
    p.add_argument('--case',choices=list(cases()[1]))
    args=p.parse_args()
    main(args.output.resolve(),args.case)
