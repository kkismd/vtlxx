"""Write stable evidence from the two independent links and the formal programs."""
from run_seed import HERE,PINS,SIM,old,prev,read,put,sha,state
from seed_checks import exercise, tails, micro, target
import json,re,os,shutil,subprocess as sp
from pathlib import Path

def collect(out):
    ev=out/'evidence';ev.mkdir(exist_ok=True)
    def save(name,h,rows):put(ev,name+'.csv',h,rows)
    roms=[];timing=[];sims=[];segments=[];resources=[];comp=[];images=[];checks=[]
    for v in 'AB':
        d=out/v/'both'
        for mode,*_ in old.MODES:
            n=d/'nes'/mode
            src,rom=sha(n/'game.vtl'),sha(n/'game.nes')
            assert src==PINS[mode]['source_sha'] and (v!='A' or rom==PINS[mode]['rom_sha'])
            roms.append([v,mode,src,rom])
            log=(n/'trace.txt').read_text().splitlines();assert any('VTLXX_MAZE_GAME_COMPLETE' in l for l in log)
            checks.extend([v+' '+mode,*[l for l in (n/'check.lua').read_text().splitlines() if l.startswith('want=')],
                *[l for l in log if l.startswith(('RESET ','NMI ','RTI ','CLEAR ','PAD ','HANDOFF ','synthetic ','VTLXX_'))]])
            if mode not in ('pad','late','cost'):continue
            lines=(n/'observed.txt').read_text().splitlines()
            events=lambda tag:[state.fields(l) for l in lines if l.startswith(tag+' ')]
            for idx,(e,h,w) in enumerate(zip(events('EXACT'),events('HANDOFF'),events('WAIT'),strict=True),1):
                assert int(e['wall'])-int(e['nmi'])==int(e['net'])==int(h['bodyCPU']) and w['freshNMI']=='1'
                timing.append([v,mode,idx,e['wall'],e['nmi'],e['count'],e['net'],h['minSP'],h['maxDepth']])
        for n,p in sorted(SIM.items()):
            f=d/'sim'/f'{n}.stdout';sims.append([v,n,sha(f.with_suffix('.vtl')),sha(f)])
            assert sims[-1][2:]==[p['source_sha'],p['stdout_sha']]
        m=json.loads((d/'nes/cost/addresses.json').read_text());sizes={k:m['stops'][k]-b for k,b in m['entries'].items()}
        shell=sum(sizes[k] for k in ('notify','enable','begin','done','sync','sample','turn'))
        resources.append([v,sum(sizes.values())-shell,shell,m['driverEnd']-m['driver'],m['driverEnd']-m['arena'],24576])
        z=(d/'compile.txt').read_text().split();assert z[4]=='WINDOW'
        comp.append([v,*z[:4],*z[5:8],sha(d/'sim/load.stdout')])
        for k,path in [('raw',d/'raw.map'),('sim',d/'sim/correctness.map'),('nes',d/'nes/cost/cross.map')]:
            s=path.read_text().split('Segment list:')[1].split('Exports list')[0]
            segments.extend([v,k,name,b,e,int(n,16)] for name,b,e,n in re.findall(r'^(\w+)\s+([0-9A-F]{6})\s+([0-9A-F]{6})\s+([0-9A-F]{6})\s+',s,re.M))
        cross=(d/'nes/cost/cross.bin').read_bytes()
        cols={r[2]:r[5] for r in segments if r[:2]==[v,'nes']}
        off=sum(cols[k] for k in ('HOST_ENTRY','HOST_CODE','HOST_RODATA'))
        import hashlib
        images.append([v,sha(d/'sim/correctness.prg'),sha(d/'nes/cost/cross.bin'),hashlib.sha256(cross[off:]).hexdigest()])
        f=out/v/'evidence'/f'{v}-attribution.csv'
        if v=='A':assert read(f)==read(HERE.parent/'shared-choose-1014/evidence/B-attribution.csv')
    assert images[0][-1]==images[1][-1]
    # With no new syntax in the game the actual ROMs and every measured PC agree.
    assert [r[2:] for r in roms if r[0]=='A']==[r[2:] for r in roms if r[0]=='B']
    assert read(out/'A/evidence/A-attribution.csv')==read(out/'B/evidence/B-attribution.csv')
    save('roms','variant condition source_sha rom_sha',roms);save('sim','variant case source_sha stdout_sha',sims)
    save('timing','variant mode update wall nmi nmi_count body min_SP max_depth',timing)
    save('resources','variant game shell driver arena_used arena_capacity',resources)
    save('segments','variant link segment start end bytes',segments)
    save('compile','variant source_sha bytes jsr return cycles entry_SP min_SP output_sha',comp)
    save('images','variant sim_sha nes_cross_sha target_code_rodata_sha',images)
    values,syntax=exercise(out/'B/both')
    save('values','fixed length index index_form destination depth status checked_sha',values)
    save('syntax','fixed case status',syntax)
    save('tails','length dynamic index seed_bytes active remaining execution status compiler_reason published tail40 X_Y_A_depth',tails(out/'B/both'))
    save('micro','variant length index_form index payload_base index_crosses_page statement_bytes body_cycles stack_peak hardware_stack_bytes generated_hex',micro(out))
    save('target','target index status observed_cell bounds_addr artifact_sha code',target(out/'B/both'))
    (ev/'nes.txt').write_text('\n'.join(checks)+'\n')
