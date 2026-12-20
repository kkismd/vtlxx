"""PCs come from isolated formal emissions matched inside each linked game owner."""
import csv
from collections import defaultdict
import json
import os
import re
from measure_game import B, U, prev, s3
from nes import FIXTURES, capture_link


def rows(s):
    body=(s3.s2.HERE/'evidence/S2.vtl').read_text()
    with (B/'evidence/sites.tsv').open() as f:
        census=list(csv.DictReader(f,delimiter='\t'))
    selected=[]
    for r in census:
        if r['source']!='S1' or r['token']==r['S2'] or r['reason'].startswith('seed to WH'):
            continue
        owner=r['owner']
        forms=[r['token'],r['S2'],s3.reduce_s2('&='+owner+' [ '+r['S2']+' ]','site').split(' [ ',1)[1].rsplit(' ]',1)[0]]
        assert forms[1] in body
        selected.append((r['line']+'.'+r['column'],owner,forms[s-1]))
    assert len(selected)==47 and sum(o=='restart' for _,o,_ in selected)==28
    return selected


def templates(cli,d,rows):
    const=''.join(m[0]+'\n' for m in re.finditer(r'^[ \t]*\.\w+[ \t]*:=[ \t]*\d+\b', (U/'evidence/S1.vtl').read_text(),re.M))
    tokens=list(dict.fromkeys(v for _,_,seq in rows for v in [seq,*seq.split()]))
    emitted={}
    for start in range(0,len(tokens),12):
        batch=tokens[start:start+12]
        path=d/str(start);path.mkdir(parents=True)
        src=path/'unit.vtl'; rom=path/'unit.nes'
        src.write_text(const+''.join(f'&=p{chr(97+i)} [ {s} ]\n' for i,s in enumerate(batch))+'A=0\n')
        prev.cmd(cli,src,'--target','nes-nrom','--chr',FIXTURES/'fixtures/nes/formal.chr','--mirroring','horizontal','-o',rom,env=capture_link(path))
        img=rom.read_bytes()[16:32784]
        def word(p):return int.from_bytes(img[p-32768:p-32766],'little')
        p=word(prev.labels(path/'cross.lbl')['nes_driver_operand'])
        chunks=[]
        while img[p-32768]==0x20:
            chunks.append(word(p+1));p+=3
        assert img[p-32768]==0x60 and len(chunks)==len(batch)+1
        for tok,a,b in zip(batch,chunks,chunks[1:]):
            assert img[a-32768]==img[b-32769]==0x60
            emitted[tok]=img[a-32767:b-32769]
    return emitted


def matched(romdir,rows,units):
    m=json.loads((romdir/'addresses.json').read_text())
    img=(romdir/'game.nes').read_bytes()[16:32784]
    groups=defaultdict(list)
    for key,owner,seq in rows:
        groups[owner,units[seq]].append((key,seq))
    probes={}
    desc={}
    occupied=set()
    for (owner,code),sites in groups.items():
        lo,hi=m['entries'][owner],m['stops'][owner]
        offsets=[x.start() for x in re.finditer(re.escape(code),img[lo-32768:hi-32768])]
        assert len(offsets)==len(sites),(owner,sites,offsets)
        for offset,(key,seq) in zip(offsets,sites):
            a=lo+offset
            assert not occupied.intersection(range(a,a+len(code)))
            occupied.update(range(a,a+len(code)))
            pieces=seq.split()
            assert b''.join(units[t] for t in pieces)==code
            for j,t in enumerate(pieces):
                k=key+'.'+str(j+1)
                data=units[t]
                probes[k]=[a,len(data)]
                desc[k]=(key,owner,t,f'{a:04x}',data.hex())
                a+=len(data)
    return probes,desc


def repeat(d,table,pad):
    case=prev.sim.CASES['load'][0]
    expect=prev.sim.cells(case[0],case[1],case[2],0,case[3])
    lua=d/'observed.lua'
    lua.write_text((d/'check.lua').read_text()+'\nsitepc='+prev.nesrun.lua(table)+'\ninitial='+prev.nesrun.lua(expect)+'\n'+(U/'integration/extra.lua').read_text())
    logs=prev.nesrun.run(os.environ['MESEN_AGENT'],d/'game.nes',lua,90,marker='VTLXX_MAZE_GAME_COMPLETE',input_spec='0:right@1-89' if pad else None,timeout=60)
    text=next(e['text'] for e in map(json.loads,(logs/'stdout.jsonl').read_text().splitlines()) if e['event']=='lua_log')
    base=(d/'trace.txt').read_text().splitlines()
    handoff=lambda lines:[v for v in lines if v.startswith('HANDOFF ')]
    assert len(handoff(base))==2 and handoff(text.splitlines())==handoff(base)
    (d/'observed.txt').write_text(text+'\n')
    return text.splitlines()
