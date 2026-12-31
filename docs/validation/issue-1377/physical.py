"""Apply A at the same show-relative physical time in two official ROMs.
Usage: python3 physical.py Mesen OLD.nes C1.nes NEW_OUTPUT_DIR
"""
from pathlib import Path
import json
import re
import subprocess
import sys

agent, old, new, dest = map(lambda p: Path(p).resolve(), sys.argv[1:])
dest.mkdir()
for label, rom in (('base',old),('C1',new)):
    prg = rom.read_bytes()[16:32784]
    call = bytes.fromhex('ad87038d240320')
    assert prg.count(call)==1
    tick = 0x8000 + prg.index(call) + 6
    lua = dest/(label+'.lua')
    lua.write_text(f'TICKPC={tick}\n'+Path(__file__).with_suffix('.lua').read_text())
    result = subprocess.run([agent,rom,'--home',dest/label,'--frames','45','--lua',lua,'--timeout','60'],
                            capture_output=True,check=True,timeout=75)
    events = [json.loads(line) for line in result.stdout.splitlines()]
    log = next(e for e in events if e['event']=='lua_log')
    assert events[-1]['ok'] and log['error_count']==0
    records = log['text'].splitlines()
    (dest/(label+'.log')).write_text(log['text'])
    for key in ('SHOW','EDGE','STROBE','SAMPLE','TICK','EVENT','PUB'):
        assert any(row.startswith(key+' ') for row in records),key
    first = next(int(x.split(',')[0].split()[1]) for x in records if x.startswith('EVENT ') and x.split(',')[1]=='1')
    pub = next(x for x in records if x.startswith(f'PUB {first},')).split(',')
    assert (first,int(pub[1]),int(pub[2]),int(pub[3]))==((1,2,59995,1) if label=='base' else (2,2,59589,1)), pub
    print(label, *[x for x in records if x.startswith(('EDGE ','STROBE 1,','SAMPLE 1,','EVENT 1,','EVENT 2,','PUB 1,','PUB 2,'))],sep='\n')
