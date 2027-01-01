"""Summarize source-independent complete play and scene proof."""
import os,csv,json,re,statistics as st,sys
from pathlib import Path
here=Path(__file__).resolve().parent
BASE=Path(os.environ['C1_TREE'])/'docs/validation/issue-1377'
for mode in ['win','loss']:
    d=here/f'{mode}-ledger'
    r=[{k:int(v) for k,v in x.items()} for x in csv.DictReader((d/'observations.csv').open())]
    b=[{k:int(v) for k,v in x.items()} for x in csv.DictReader((BASE/f'natural-{mode}.csv').open())]
    assert len(r)==len(b) and len(r)=={'win':433,'loss':239}[mode]
    for x,y in zip(r,b):
        for k in ['scene','tick','pad','prev','camera','window','frame_delta','world','game_with_cam','camera_part']:
            assert x[k]==y[k],(k,x['scene'],x['tick'],x[k],y[k])
    result={}
    for key in ['world','game_with_cam','camera_part','fg','vblank','nmi_last_ppu','nmi_rti','wall_last_ppu','spent_sample','sample_to_tick','frame_delta','nmi_during_game']:
        def stats(q): return [min(x[key] for x in q),st.mean(x[key] for x in q),max(x[key] for x in q)]
        result[key] = dict(baseline=stats([x for x in b if x['scene']==2]),candidate=stats([x for x in r if x['scene']==2]),replay=stats([x for x in r if x['scene']==5]))
    raw=(d/'observed.log').read_text().splitlines()
    rr=[s for s in raw if s.startswith('RASTER ')]
    q=[[],[]]; w=[[],[],[]]
    no_raster=0
    for row in rr:
        a=row.split(',',4)[4].split(';')
        actual=[(int(addr,16),int(v,16),int(y),int(dot)) for addr,v,y,dot in (x.split(':') for x in a) if int(y)==15]
        if not actual:
            no_raster+=1;continue
        assert [v[0] for v in actual[-3:]]==[0x2000,0x2005,0x2005]
        polls=actual[:-3]
        assert polls and all(v[0]==0x2002 for v in polls) and polls[-1][1]&64 and all(not v[1]&64 for v in polls[:-1])
        for z in polls[:-1]:q[0].append(z[-1])
        q[1].append(polls[-1][-1])
        for z,arr in zip(actual[-3:],w):arr.append(z[-1])
    result['raster']={'normal':len(q[1]),'nonraster':no_raster,'ranges':[[min(z),max(z)] for z in [*q,*w]]}
    result['full_play_frames']=sum(z.startswith('PIX ') for z in raw)
    result['full_play_pixels']=result['full_play_frames']*61440
    result['scene_times']=[z for z in raw if z.startswith(('SHOW ','BLANK ','REQ ','ACK ','FGOWNER ','PASS '))]
    print(mode,json.dumps(result,ensure_ascii=False))
