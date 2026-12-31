from pathlib import Path
import sys,re,shutil,json,os,subprocess
from concurrent.futures import ThreadPoolExecutor
w=Path(sys.argv[1]).resolve();src=Path(__file__).resolve().parents[3]/'crates/ugk/examples/maze-scroll';o=w/'mutants-input';o.mkdir(exist_ok=True)
# Consecutive source mutations (never published). Expected diagnostic is explicit.
changes=[
('reverse','renderer','bits = bits >> 1;','bits = bits << 1;','serial bits',12),
('missing-read','renderer','  X = 8;','  X = 7;','serial reads',12),
('extra-read','renderer','  X = 8;','  X = 9;','serial reads',12),
('double-game','maze','      call sample_pad;','      call sample_pad; call sample_pad;','extra/missing sample per tick',23),
('early-game','maze','      ready = 1;','      ready = 1; call sample_pad;','unconsumed publication at poll',23),
('seed','maze','pad = start_pad;','pad = 0;','initial state',24),
('skip-start-release','maze','} while down != 0;','} while down == 255;','Start release/press',20),
('NMI-owner','',None,None,'wrong strobe owner',12),
('use-start-for-game','maze','      pad = buttons;','      pad = start_pad;','pad actually consumed',23),
('early-ready','maze','      call stage_objects;','      ready = 1; call stage_objects;','incorrect ready',23),
('skip-final-frame','maze','    }\n    call blank;\n    X = phase;','    }\n    mask = 0; ctrl = 0;\n    X = phase;','last play frame hidden',262)]
def run(c):
 name,f,a,b,reason,frames=c
 d=o/name;d.mkdir(exist_ok=True);mode='loss' if name=='skip-final-frame' else 'win'
 tmpl=(w/f'natural-{mode}/run.lua').read_text()
 if f:
  t=d/'src';shutil.copytree(src,t,dirs_exist_ok=True);s=(t/(f+'.ugk')).read_text()
  if f=='renderer' and a=='  X = 8;':
   cur,tail=s.split('proc sample_pad(clobber A,X) {');part,end=tail.split('nmi proc publish(');assert part.count(a)==1;s=cur+'proc sample_pad(clobber A,X) {'+part.replace(a,b)+'nmi proc publish('+end
  else:assert s.count(a)==1,(name,s.count(a));s=s.replace(a,b)
  (t/(f+'.ugk')).write_text(s);rom=d/'bad.nes'
  subprocess.run([os.environ['CLI'],'compile',t/'maze.ugk','--format','nes','--mirroring','vertical','--chr-bin',src/'maze-scroll.chr','-o',rom],capture_output=True,check=True)
 else:rom=w/'base.nes'
 p=rom.read_bytes()[16:32784]
 sig=bytes.fromhex('ad' + ('d303' if name=='use-start-for-game' else '8703') + '8d240320')
 if name=='use-start-for-game':
  assert p.count(bytes.fromhex('8d2403206191'))==1;tick=32768+p.index(bytes.fromhex('8d2403206191'))+3
 else:assert p.count(sig)==1;tick=32768+p.index(sig)+6
 (d/'probe.lua').write_text(re.sub(r'^tickpc=\d+',f'tickpc={tick}',tmpl,count=1,flags=re.M))
 proc=subprocess.run([os.environ['MESEN'],rom,'--home',d,'--frames',str(frames),'--lua',d/'probe.lua','--timeout','220'],capture_output=True,timeout=240)
 r=next(j for s in proc.stdout.splitlines() if (j:=json.loads(s)).get('event')=='lua_log')
 lines=[l for l in r['text'].splitlines() if reason in l]
 assert r['error_count'] and lines,(name,r['text'][-350:])
 (d/'result.txt').write_text(lines[0]+'\n')
 return name+' rejected: '+lines[0][-180:]
with ThreadPoolExecutor(4) as ex:
 for x in ex.map(run,changes):print(x,flush=True)
