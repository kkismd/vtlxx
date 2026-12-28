"""Replay the same unmarked ROM/inputs; count/exclusively time every eligible
site between its first instruction and actual true/false successor."""
import json
import os
import re
import sys
from pathlib import Path
from measure_equality import HERE, c, g, operands

def run(folder):
    summary=json.loads((folder/'summary.json').read_text())
    sites=[]
    for name,t in summary['templates'].items():
        left,op,right=operands(name.split(':')[-1])
        sites.append(dict(start=t['pc'],body=t['pc']+len(bytes.fromhex(t['code'])),
                          miss=t['false_pc'],left=left,right=right,equal=op=='=='))
    result={}
    for mode in ('peak','journey','natural'):
        d=folder/('capture-'+mode)
        prod=folder/('peak' if mode=='peak' else 'play')
        lua=(d/'observe.lua').read_text()
        labels=dict((k,int(v,16)) for v,k in re.findall(r'^al (\w+) \.(\S+)$',(prod/'cross.lbl').read_text(),re.M))
        nmi=labels['nes_nmi_registered']
        rom=prod/'integrated.nes'
        assert rom.read_bytes()[16+nmi-0x8000+8:16+nmi-0x8000+14]==bytes.fromhex('68a868aa6840')
        pre='local eqsites='+g.g2.lua(sites)+f'\nlocal eqNmi,eqRti={nmi},{nmi+13}\n'
        assert lua.count('local records={}')==1 and lua.count('profLog();')==1
        lua=lua.replace('local records={}',pre+(HERE/'frequency.lua').read_text()+'\nlocal records={}')
        lua=lua.replace('profLog();','frequencyLog();profLog();')
        script=d/'frequency.lua'
        script.write_text(lua)
        logs=g.run(Path(os.environ['MESEN_AGENT']).resolve(),rom,script,g.FRAMES[mode],marker=g.g2.MARKER,timeout=600)
        log=next(x['text'] for x in map(json.loads,(logs/'stdout.jsonl').read_text().splitlines()) if x['event']=='lua_log')
        original=(d/'trace.txt').read_text().splitlines()
        # The second pass intentionally registers extra read-only callbacks.
        def observed(lines):
            return [s for s in lines if not s.startswith(('Registered memory callback','FREQUENCY '))]
        assert observed(log.splitlines())==observed(original)
        totals={}
        for line in log.splitlines():
            if not line.startswith('FREQUENCY '): continue
            i,count,low,high,equal,cycles,nmi_count=map(int,line.split()[1:])
            assert count==low+high+equal
            k=list(summary['templates'])[i-1]
            totals[k]=dict(calls=count,low_different=low,high_different=high,equal=equal,
                           cycles=cycles,interrupts=nmi_count)
        assert totals.keys()==summary['templates'].keys()
        result[mode]=totals
    return result

if __name__=='__main__':
    print(json.dumps(run(Path(sys.argv[1]).resolve()),indent=1))
