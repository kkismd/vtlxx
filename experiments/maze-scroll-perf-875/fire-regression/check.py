"""#1207: two unmodified, hash-pinned ROMs; observations, not a performance test."""
import argparse
import csv
import hashlib
import json
import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]/'maze-scroll-1156/integrated'))
import verify as g
from model import OWN, spawn, tick
from nes_runner import run

SOURCE = '667865762e7a5068a391ddb5535a59a2db549dd50cd1f69b16fb971c3473ba6b'
CHR = '7c04a93f2e5b592c20ce3bf403e88515ae2d6d2fb3476666be476d274513e3d5'
VERSIONS = {
    'latest': ('619f38290490660301ae8d6003a41de135019501e8f7a101e62c5c7ce76150e1','reprofile'),
    'g3': ('0a79ca19ed139fed1446994c0f3cf03f2d0422573419698f3698452beca793b5','profile'),
}
U,R,L,D,A = 16,128,64,32,1
BASE = [U]*16
RIGHT = BASE + [R,L,L,R]   # approach (20,180) from x=19
LEFT = BASE + [R,L]        # approach from x=21
ROUTES = {
    'right-down': RIGHT+[D,0],
    'left-down': LEFT+[D,0],
    'right-chord': RIGHT+[R|D,D,0]+[L]*2,
    'left-chord': LEFT+[L|D,R,R,D]+[0]*3,
    'released': BASE+[R,R,L,0,D,0],
    'ally-visible': BASE+[R]*208+[D,0],
    'reserved': BASE+[R]*17+[L,D]+[0]*17,
    'fresh-held': LEFT+[D|A,D|A,D,0],
    'already-held': LEFT[:-1]+[L|A,D|A,D,0],
}


def layout(product, where):
    rows = list(csv.reader((HERE.parent/where/'evidence/sites.csv').open()))[1:]
    def addr(owner, token):
        pcs = [int(row[0],16) for row in rows if row[1].split(':',2)[::2]==[owner,token]]
        pc, = pcs
        return pc
    rom = product['rom'].read_bytes()
    def target(pc):
        i=16+pc-0x8000
        assert rom[i]==0x20
        return int.from_bytes(rom[i+1:i+3],'little')
    labs=product['labs']
    e = {k:addr('game',k+'=()') for k in ('actors','sight','shots')}
    e.update(saved=addr('game','player=()'),pop=addr('shots','%=~'),
             attempt=target(addr('shots','tryfire=()') if where=='profile' else
                            next(int(r[0],16) for r in rows if r[1]=='shots:300:tryfire=()')),
             fire=target(addr('tryfire','fire=()')),sample=target(addr('tick','sample=()')),
             commit=target(addr('publish','commit=()')),
             reg=labs['rt_regs'],lo=labs['rt_stack_lo'],hi=labs['rt_stack_hi'],depth=labs['rt_depth'])
    assert target(e['pop'])==labs['rt_pop_condition']
    edit=addr('game','WL=EL&1')-0x8000+16+2
    assert rom[edit:edit+2]==bytes.fromhex('2901') # AND #1 to ORA #1, private negative only
    return e,edit


def capture(d,rom,e,pads):
    d.mkdir()
    lua=d/'observe.lua'
    lua.write_text('\n'.join('local '+k+'='+g.g2.lua(v) for k,v in
                             dict(L=e,pads=pads,OWN=OWN).items())+'\n'+(HERE/'observe.lua').read_text())
    logs=run(os.environ['MESEN_AGENT'],rom,lua,5*len(pads)+100,marker='FIRE_TRACE_COMPLETE',timeout=90)
    log=next(x['text'] for x in map(json.loads,(logs/'stdout.jsonl').read_text().splitlines())
             if x['event']=='lua_log')
    rows=[line[5:].split('|') for line in log.splitlines() if line.startswith('SHOT ')]
    assert len(rows)==1+len(pads),('publication count',len(rows))
    (d/'trace.txt').write_text('\n'.join('|'.join(r) for r in rows)+'\n')
    return rows


def parts(s):
    n,vec=s.split(':'); assert len(vec)==4*int(n)
    return [int(vec[i:i+4],16) for i in range(0,len(vec),4)]


def state(s):
    return dict(zip(OWN,[int(s[i:i+4],16) for i in range(0,len(s),4)],strict=True))


def verify(rows,pads):
    previous=None; events=[]; expected=spawn(0)
    for i,(index,bus,old,new,pp,stacks,attempt,fire,camera,oam,effect) in enumerate(rows):
        assert i==int(index) and len(bus)==10 and bus.startswith('HL') and set(bus[2:])<={'0','1'}, ('serial protocol',i,bus)
        pad=int(bus[2:][::-1],2)
        assert pad==([0]+pads)[i], ('decoded controller',i,pad)
        before,after=state(old),state(new)
        if i:
            edge=int(bool(pad&1) and not previous&1)
            args=[tuple(map(int,x.split(':'))) for x in fire.split(',') if x]
            tries=[tuple(map(int,x.split(':'))) for x in attempt.split(',') if x]
            saved,actors,sight,shots,consumed=map(parts,stacks.split(';'))
            if not edge and (any(j==0 for j,k in args) or after[24]&1):
                raise AssertionError(f'no-A-edge player fire at tick {i}: bus={bus}, saved={saved}, consumed={consumed}, fire={args}, event={after[24]}')
            assert saved==actors==sight==consumed==[edge] and len(shots)==2 and shots[0]==edge, ('fire request',i,bus,stacks)
            # tryfire's loop label shares its entry PC. Full slots revisit it
            # with the next K; distinguish a scan from a new owner request.
            groups=[]
            for owner,start,request in [(0,0,edge),(1,4,shots[1])]:
                ids=[k for j,k in tries if j==owner]
                assert bool(ids)==bool(request) and len(ids)<=4 and ids==list(range(start,start+len(ids)))
                groups.extend((owner,k) for k in ids)
            assert shots[1] in (0,1) and tries==groups, ('owner scans',i,tries)
            assert all(j in (0,1) and 4*j<=k<4*j+4 for j,k in args)
            assert (before[21],before[22])==(previous,previous) and pp==f'{pad}:{pad}'
            assert before==expected and before[23]==0
            tick(expected,pad)
            writes=next((f'4006={lo:02x},4007={hi:02x}' for bit,lo,hi in
                         [(16,192,72),(32,80,72),(8,160,56),(4,128,56),(1,64,40),(2,96,40)]
                         if after[24]&bit),'')
            assert effect==writes, ('effect register writes',i,effect,writes)
            events.append(dict(tick=i,pad=pad,bus=bus,from_dir=before[8]%256,to_dir=after[8]%256,
                               xy0=[before[1],before[48]],xy1=[after[1],after[48]],
                               turn=[before[25],after[25]],inputdir=[before[26],after[26]],
                               stack=[saved[0],shots[1],consumed[0]],event=after[24],fire=args,effect=effect,
                               active=[j for j in range(8) if after[40+j]>=256]))
        assert after==expected, ('semantic state',i,[(k,after[k],expected[k]) for k in OWN if after[k]!=expected[k]])
        im=bytes.fromhex(oam)
        for j in range(8):
            x=after[32+j]-int(camera); active=after[40+j]>=256 and 0<=x<256
            assert im[4*j:4*j+4]==(bytes([(after[56+j]-1)%256,15,0,x]) if active else bytes([255,255,227,255])),('projectile OAM',i,j)
        previous=pad
    return events


def cover(name,events):
    if name in ('right-down','left-down','fresh-held','already-held'):
        e=events[len(RIGHT if name=='right-down' else LEFT)]
        assert (e['from_dir'],e['to_dir'],e['xy0'],e['xy1'])==(1 if name=='right-down' else 3,2,[20,180],[20,181])
    if name=='released':
        e=events[-2]
        assert events[-3]['pad']==0 and (e['from_dir'],e['to_dir'],e['xy0'],e['xy1'])==(3,2,[20,180],[20,181])
    if name=='ally-visible':
        a=events[160]
        assert a['event']==2 and a['fire']==[(1,4)] and a['active']==[4] and a['stack']==[0,1,0]
        assert a['effect']=='4006=60,4007=28'
        assert events[-2]['from_dir']==1 and events[-2]['to_dir']==2 and events[-2]['xy1']==[228,181]
    if name=='fresh-held':
        assert e['event']&1 and (0,0) in e['fire'] and e['stack'][0]==1
        assert events[e['tick']]['stack'][0]==0 and 0 in events[e['tick']]['active']
    if name=='already-held':
        assert e['stack'][0]==0 and not e['event']&1 and 0 in e['active']
    if name.endswith('chord'):
        e=events[len(RIGHT if name=='right-chord' else LEFT)]
        assert e['pad']&32 and e['to_dir']==e['from_dir']!=2
    if name=='reserved':
        e=events[len(BASE)+18]
        assert e['xy0']==[36,180] and e['pad']==32 and e['turn'][1]%256==2 and e['to_dir']==3
        assert any(z['pad']==0 and z['from_dir']==3 and z['to_dir']==2 and z['xy0']==[20,180] and z['xy1']==[20,181] for z in events)


def row_summary(d,events):
    return dict(updates=len(events),samples=len(events)+1,
                trace_sha256=hashlib.sha256((d/'trace.txt').read_bytes()).hexdigest(),
                player_edges=sum(e['stack'][0] for e in events),
                player_events=sum(e['event']&1 for e in events),
                ally_events=sum(bool(e['event']&2) for e in events),
                horizontal_to_down=[e['tick'] for e in events if e['from_dir'] in (1,3) and e['to_dir']==2])


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('out',type=Path);p.add_argument('latest_cli',type=Path);p.add_argument('g3_cli',type=Path)
    a=p.parse_args();out=a.out.resolve();assert not out.is_relative_to(g.ROOT);out.mkdir()
    summary={}; matched={}; ledger={}
    for ver,(digest,where) in VERSIONS.items():
        d=out/ver;d.mkdir()
        pr=g.build(d/'play',getattr(a,ver+'_cli').resolve(),g.compose('play'))
        info=pr['info'];assert [info[k+'_sha256'] for k in ('source','chr','rom')]==[SOURCE,CHR,digest]
        e,offset=layout(pr,where)
        summary[ver]={'rom':digest,'pc':{k:hex(v) for k,v in e.items()},'routes':{}}
        for name,pads in ROUTES.items():
            rows=capture(d/name,pr['rom'],e,pads)
            events=verify(rows,pads);cover(name,events)
            if ver=='latest':
                matched[name]=rows
                ledger[name]=row_summary(d/name,events)
            else:assert rows==matched[name], ('ROM observation difference',name)
            summary[ver]['routes'][name]={'updates':len(events),'last':events[-1],'witnesses':
                [v for v in events if (v['tick'] in (161,225) if name=='ally-visible' else v['tick']>=len(BASE) and (v['to_dir']!=v['from_dir'] or v['fire'] or v['pad']&32))]}
        if ver=='latest':
            neg=d/'negative.nes';b=bytearray(pr['rom'].read_bytes());b[offset]=0x09;neg.write_bytes(b)
            rows=capture(d/'negative',neg,e,[0])
            try:verify(rows,[0])
            except AssertionError as err:
                if not str(err).startswith('no-A-edge player fire at tick 1'):raise
                summary[ver]['negative']=str(err)
            else:raise AssertionError('accepted forced no-A fire')
        print(ver,'OK',flush=True)
    (out/'ledger.json').write_text(json.dumps(ledger,indent=2)+'\n')
    (out/'report.json').write_text(json.dumps(summary,indent=2)+'\n')

if __name__=='__main__':main()
