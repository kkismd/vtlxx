# Independent NMOS test used during #1383 review. Modeled PPU status and DMA stall.
# Run from a directory containing products/{maze,play}.prg (raw 32768 bytes).
from py65.devices.mpu6502 import MPU
from pathlib import Path
from itertools import product
from collections import defaultdict
class CPUbus:
 def __init__(self,p,ready,stripe,hud,dma,start,skip,prev,mode,edge):
  self.m=bytearray(65536);self.m[0x8000:]=p
  self.m[0x1fd:0x200]=bytes([0x2d,0x34,0x92])
  for a,v in {0x3b6:1,0x3b4:99,0x3b5:129,0x386:ready,0x38c:stripe,0x3ac:hud,0x38b:128,0x38a:127,0x38e:0x24,0x38f:0x4e,0x388:6,0x389:7}.items():self.m[a]=v
  self.m[0x390:0x3ac]=bytes(range(28))
  self.m[0x3ad:0x3b4]=bytes(range(47,54))
  self.events=[];self.dma=dma;self.start=start;self.skip=skip;self.prev=prev;self.mode=mode;self.edge=edge;self.cy=0
 def __getitem__(self,a):
  if a==0x2002:
   # LDA abs read on fourth cycle. Coordinates relative to NMI at (241,1).
   at=self.cy+4; dot=self.start+3*at
   high= (self.mode=='stuck') or (self.prev and dot<20*341+1+self.edge) or (self.mode=='normal' and dot>=36*341-self.skip+65+self.edge)
   v=(64 if high else 0)|(128 if dot<20*341 else 0)
   self.events.append(('R',a,v,at,dot));return v
  if 0x300<=a<0x400 and self.cy:self.events.append(('r',a,self.m[a],self.cy,0))
  return self.m[a]
 def __setitem__(self,a,v):
  self.m[a]=v
  if a in (0x2000,0x2001,0x2003,0x2005,0x2006,0x2007,0x4014,1,0x386):
   at=self.cy+4 if a>0x100 else self.cy+3
   self.events.append(('W',a,v,at,self.start+3*at))
def run(p,ready,stripe,hud,dma,start,skip,prev,mode,edge):
 b=CPUbus(p,ready,stripe,hud,dma,start,skip,prev,mode,edge);c=MPU(memory=b,pc=int.from_bytes(p[-6:-4],'little'));c.sp=0xfc;c.a=0x9c;c.x=0xa2;c.y=0x68
 for i in range(20000):
  b.cy=c.processorCycles;before=len(b.events)
  opcode=b.m[c.pc];c.step()
  if any(e[:2]==('W',0x4014) for e in b.events[before:]):c.processorCycles+=dma
  if opcode==0x40:break
 else:raise AssertionError('no RTI')
 assert (c.pc,c.sp,c.a,c.x,c.y)==(0x9234,255,0x9c,0xa2,0x68)
 assert c.p&0xcf==0x0d
 ev=b.events
 ps=[e for e in ev if e[0]=='W' and e[1] in (0x2000,0x2005)]
 writes=[e for e in ev if e[0]=='W' and e[1]==0x2007]
 assert len(writes)==(56*stripe+7*hud)*ready
 assert sum(e[:2]==('W',0x4014) for e in ev)==ready
 assert sum(e[:3]==('W',1,1) for e in ev)==1
 assert b.m[0x386]==0
 if not ready:
  assert not any(e[0]=='r' and 0x388<=e[1]<=0x3b3 for e in ev)
 if mode=='normal':
  expect=(128,127) if ready else (129,99)
  assert [e[1:3] for e in ps[-3:]]==[(0x2000,expect[0]),(0x2005,expect[1]),(0x2005,0)]
  dots=[e[4]-(36*341-skip) for e in ps[-3:]]
  assert 65<=dots[0]<dots[1]<dots[2]<257,(dots,start,skip,dma,prev)
  ss=[e for e in ev if e[0]=='R' and e[1]==0x2002]
  assert not ss[0][2]&64 or any(not x[2]&64 for x in ss[1:-1])
  assert ss[-1][2]&64
  return dots+[c.processorCycles,len(ss)]
 else:
  assert ps[-1][1:3]==(0x2005,0)
  assert all(e[4]<(20*341+1) for e in ps)
  assert c.processorCycles+15<29780
  return [c.processorCycles]
for name in ['maze','play']:
 p=Path('products',name+'.prg').read_bytes()
 r=defaultdict(list);n=0
 for ready,stripe,hud in [(0,0,0),(1,0,0),(1,0,1),(1,1,0),(1,1,1)]:
  for dma,start,skip,prev,edge in product([513,514] if ready else [0],range(17,49),[0,1],[0,1],[-2,2]):
   v=run(p,ready,stripe,hud,dma,start,skip,prev,'normal',edge);r['normal'].append(v);n+=1
  for dma,start,skip,prev,mode in product([513,514] if ready else [0],[17,48],[0,1],[0,1],['miss','stuck']):
   v=run(p,ready,stripe,hud,dma,start,skip,prev,mode,0);r[mode].append(v);n+=1
 print(name,n, {k:(len(v),[(min(z),max(z)) for z in zip(*v)]) for k,v in r.items()})
