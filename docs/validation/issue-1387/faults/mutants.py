"""Mutate only private CPU images. Oracle tests protocol, not byte equality."""
from pathlib import Path
from itertools import chain,repeat
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'timing'))
from trace import trace,fmt,loadprg
prg=loadprg(Path(__file__).resolve().parents[1]/'products/maze.prg')
def test(img):
 fields={0x3b6:1,0x3b4:99,0x3b5:129}
 # Prior frame's hit remains for 5 polls, then clear, remains clear for 6,
 # current hit. The 12th wait status bus access is the first legal split.
 f=fmt(trace(img,fields,0,[128]+[64]*5+[0]*6+[64]*1000))
 assert len(f['status'])==13,'stale hit / wrong wait order'
 assert f['pp'][-3:] and [w[1] for w in f['pp'][-3:]]==[129,99,0],'wrong committed camera'
 for flag in (0,64):
  f=fmt(trace(img,fields,0,chain([128],repeat(flag))))
  assert len(f['pp'])==3 and len(f['notify'])==1 and f['cycles']<29765,'failed split or notification'
test(prg)
for name,hexpat,idx,val in [('ignore_previous_hit','c900d0034c9799',2,0xf0),('unbounded_WaitHit','c900f0034cb699ca',7,0xea),('write_stale_split_on_timeout','e000f0034cae9960',3,0x0c)]:
 old=bytes.fromhex(hexpat); assert prg.count(old)==1
 m=bytearray(prg);m[prg.index(old)+idx]=val
 try:test(m)
 except (AssertionError,StopIteration) as err: print(name,'detected',str(err))
 else: raise AssertionError('incorrect candidate passed '+name)
