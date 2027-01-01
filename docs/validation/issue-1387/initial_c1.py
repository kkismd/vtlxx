"""Replay just the frozen same-show C1 peak, not its early camera=480 case."""
import csv, json, re, subprocess, sys
from pathlib import Path
w=Path.cwd()
source=json.loads((Path(__file__).parent/'display/frozen-peak.json').read_text())
def lua(x): return '{'+','.join(lua(i) for i in x)+'}' if isinstance(x,list) else json.dumps(x)
c1=w/'c1'; rom=w/'baseline/C1.nes'
prg=rom.read_bytes()[16:32784]
tickpc=0x8000+prg.index(bytes.fromhex('ad87038d240320'))+6
assert tickpc==39845 and prg[37340-0x8000]==0x20
source.update(mode='peak',tickpc=tickpc,projpc=37340,exit_show=39826)
code='\n'.join(k+'='+lua(v) for k,v in source.items())+'\n'
code+=(c1/'crates/ugk/tests/ug05_video.lua').read_text()+'\n'+(c1/'docs/validation/issue-1377/stress.lua').read_text()
dest=w/'baseline'; (dest/'initial-c1.lua').write_text(code)
p=subprocess.run([sys.argv[1],rom,'--home',dest/'home','--lua',dest/'initial-c1.lua','--frames','90','--timeout','100'],capture_output=True,check=True)
(dest/'initial-c1.jsonl').write_bytes(p.stdout)
events=[json.loads(x) for x in p.stdout.splitlines()];q=next(e for e in events if e.get('event')=='lua_log')
assert not q['error_count'] and events[-1]['ok'] and 'STRESS_PASS' in q['text']
r=re.search(r'^ROW (.+)$',q['text'],re.M)[1].split(',')
assert (r[5],r[6],r[13],r[-1])==('1','30351','1090','26937')
print('same-show C1 (interval/wall/margin/sample-to-ready):',r[5],r[6],r[13],r[-1])
