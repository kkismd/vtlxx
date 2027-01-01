"""Boundary-level independent checks from a formal ROM. PPUSTATUS values injected, not raster timing."""
from pathlib import Path
import sys,itertools
from py65.devices.mpu6502 import MPU
root=Path(__file__).resolve().parents[1]
rom=Path(sys.argv[1]).read_bytes()[16:32784]
address=dict(ready=0x386,buttons=0x387,win=0x388,next=0x389,low=0x38a,ctrl=0x38b,stripe=0x38c,hi=0x38e,lo=0x38f,tiles=0x390,dirty=0x3ac,hud=0x3ad,comlow=0x3b4,comctrl=0x3b5,play=0x3b6,req=0x3b7,ack=0x3b8)
class Bus(bytearray):
 def __init__(self,prg,vals,reads=(128,0,64)):
  super().__init__(65536);self.trace=[];self.reads=iter(reads);self.prg=prg
  self[0x8000:]=prg
  for k,v in vals.items():super().__setitem__(address[k],v)
  self[512:768]=bytes((i*13+11)&255 for i in range(256))
  self[0x390:0x3ac]=bytes((i*17+7)&255 for i in range(28));self[0x3ad:0x3b4]=bytes((46,46,47,48,49,50,56))
 def __getitem__(self,a):
  if a==0x2002:
   v=next(self.reads);self.trace.append(('r',a,v));return v
  v=super().__getitem__(a)
  if isinstance(a,int) and (0x386<=a<=0x3b8 or a==0x4016):self.trace.append(('r',a,v))
  return v
 def __setitem__(self,a,v):
  if isinstance(a,int):self.trace.append(('w',a,v))
  super().__setitem__(a,v)
def run(prg=rom,**fields):
 vals=dict(ready=1,win=8,next=11,low=0xe0,ctrl=129,stripe=1,hi=36,lo=0x5e,dirty=1,comlow=55,comctrl=128,play=1,req=0,ack=0)
 vals.update(fields)
 b=Bus(prg,vals);b.trace.clear()
 c=MPU(memory=b,pc=0x9000);c.sp=0xec;c.a=0x79;c.x=0x52;c.y=0x4e;c.p=0x65;c.nmi()
 for i in range(10000):
  c.step()
  if c.pc==0x9000 and c.sp==0xec: break
 else:raise AssertionError('return')
 assert (c.a,c.x,c.y,c.p&0xcf)==(0x79,0x52,0x4e,0x65&0xcf)
 assert sum(op=='w' and a==1 for op,a,v in b.trace)==1,'fresh flag'
 assert not any(a==0x4016 for op,a,v in b.trace),'sampled input in NMI'
 ports=[(a,v) for op,a,v in b.trace if op=='w' and (0x2000<=a<=0x2007 or a==0x4014)]
 if vals['req']:
  assert ports==[(0x2001,0),(0x2000,0)],'blank bus'
  assert b.trace.index(('w',0x2000,0))<b.trace.index(('w',address['ack'],1)),'ack before PPU off'
  assert not any(a==0x2002 for op,a,v in b.trace),'blank poll'
 elif not vals['play']: assert not ports and not any(a==0x2002 for op,a,v in b.trace),'static PPU ownership'
 else:
  assert sum(a==0x2002 for op,a,v in b.trace)==3,'raster status count'
  exp=[];m=lambda a,v:exp.append((a,v))
  if vals['ready']:
   m(0x2003,0);m(0x4014,2)
   if vals['stripe']:
    m(0x2000,132)
    for lo in (vals['lo'],vals['lo']+1):
     m(0x2006,vals['hi']);m(0x2006,lo)
     for i in range(28):m(0x2007,(i*17+7)&255)
   if vals['dirty']:
    m(0x2000,128)
    for lo,tiles in ((34,[46,46,47,48,49]),(42,[50]),(45,[56])):
     m(0x2006,32);m(0x2006,lo)
     for t in tiles:m(0x2007,t)
   assert b[address['ready']]==0 and b[address['win']]==vals['next']
   assert b.trace.index(('w',address['ready'],0))>b.trace.index(('w',address['comlow'],vals['low'])),'ready cleared before commit'
  else:
   assert not any(op=='r' and (address['next']<=a<=address['hud']+6 or 0x200<=a<0x300) for op,a,v in b.trace),'ready0 staged read'
  for a,v in [(0x2000,128),(0x2005,0),(0x2005,0),(0x2000,vals['ctrl'] if vals['ready'] else vals['comctrl']),(0x2005,vals['low'] if vals['ready'] else vals['comlow']),(0x2005,0)]:m(a,v)
  assert ports==exp,'PPU writes/payload/staged read'
 return b
cnt=0
for hi,lo,ready,st,dirty in itertools.product([32,36],range(64,96,2),range(2),range(2),range(2)):
 run(hi=hi,lo=lo,ready=ready,stripe=st,dirty=dirty);cnt+=1
for ready,scene,req in itertools.product(range(2),range(2),range(2)):
 run(ready=ready,play=scene,req=req);cnt+=1
def mutant(old,new,**fields):
 assert len(old)==len(new) and rom.count(old)==1
 try:run(rom.replace(old,new),**fields)
 except AssertionError as e: print('negative:',e);return
 raise AssertionError('mutant accepted')
mutant(bytes.fromhex('ad b4 03 8d 05 20'),bytes.fromhex('ad 8a 03 8d 05 20'),ready=0)
mutant(bytes.fromhex('a9 22 8d 06 20 ad ad 03'),bytes.fromhex('a9 42 8d 06 20 ad ad 03'))
mutant(bytes.fromhex('ad ab 03 8d 07 20 60'),bytes.fromhex('ad aa 03 8d 07 20 60'))
print('PASS',cnt,'CPU all legal stripe addresses, deliberately disparate old/new camera, ack/static, 3 negative controls')
