from pathlib import Path
from py65.devices.mpu6502 import MPU
import sys
from itertools import product
class Bus(bytearray):
 def __init__(self,p,values,ready,stripe,busy,hi,lo):
  super().__init__(65536)
  self[0x8000:]=p;self[0]=busy;self[0x386]=ready
  self[0x388:0x390]=bytes([5,9,0x37,0x81,stripe,0,hi,lo]);self[0x390:0x3ae]=values
  self[0x200:0x300]=bytes((i*13+5)&255 for i in range(256));self.oam=None;self.ev=[]
 def __getitem__(self,a):
  if a==0x2002:
   self.ev.append(('r',a,0x80));return 0x80
  if a==0x4016:
   self.ev.append(('r',a,1));return 0x41
  v=super().__getitem__(a)
  if isinstance(a,int) and (0x388<=a<=0x3ad or 0x2000<=a<=0x2007):self.ev.append(('r',a,v))
  return v
 def __setitem__(self,a,v):
  if isinstance(a,int):
   if a==0x4014:self.oam=bytes(self[256*v:256*v+256])
   if hasattr(self,'ev') and (0x2000<=a<=0x2007 or a in (0x4014,0x4016,0x388,0x386,0x387,1)):self.ev.append(('w',a,v))
  super().__setitem__(a,v)
def regs(c):return c.pc,c.sp,c.a,c.x,c.y,c.p&~0x30
def measure(k, rom, *, mutation=False):
 p=Path(rom).read_bytes()[16:32784]
 direct=k.startswith('C');front=k in ('A1','C1')
 # Decode the actual linked helper and both call sites. Indexed loop begins with
 # LDX #0, LDA column_tiles,X, STA $2007, INX, CPX #30, BCS +3, JMP abs.
 if mutation:
  calls=[];length=0
 elif direct:
  body=b''.join(bytes([0xad,0x90+i,3,0x8d,7,0x20]) for i in range(30))+b'\x60'
  assert p.count(body)==1;target=0x8000+p.index(body)
  sig=bytes([0x20,target&255,target>>8])
  calls=[0x8000+i for i in range(len(p)) if p.startswith(sig,i)]
  assert len(calls)==2
  length=3
 else:
  sig=bytes.fromhex('a200bd90038d0720e8e01eb0034c')
  calls=[0x8000+i for i in range(len(p)) if p.startswith(sig,i) and int.from_bytes(p[i+14:i+16],'little')==0x8000+i+2]
  ctrl=0x8000+p.index(bytes.fromhex('a9848d0020'));calls=[a for a in calls if ctrl<a<ctrl+100]
  assert len(calls)==2,(k,calls)
  length=16
 counts=0
 for hi,low,pattern in product((0x20,0x24),range(0,32,2),(0,1)):
  values=bytes((i*19+pattern*113+low)&255 for i in range(30));assert len(set(values))==30
  for ready,stripe,busy in ((0,1,0),(1,0,0),(1,1,0),(1,1,1)):
   b=Bus(p,values,ready,stripe,busy,hi,low);c=MPU(memory=b,pc=0x8500)
   c.sp=0xfd;c.a=0xdd;c.x=0x67;c.y=0xa9;c.p=0xa5;orig=regs(c)
   start=None;cost=[];lowSP=c.sp;c.nmi()
   for step in range(10000):
    if c.pc in calls:
     assert start is None;start=(c.pc,c.processorCycles,c.sp,c.x,c.y)
    if start and c.pc==start[0]+length:
     cost.append(c.processorCycles-start[1]);assert c.sp==start[2] and c.y==start[4] and (not direct or c.x==start[3]);start=None
    c.step();lowSP=min(lowSP,c.sp)
    if regs(c)[:2]==orig[:2]:break
   else:raise AssertionError('NMI did not return')
   assert regs(c)==orig
   bus=[e for e in b.ev if 0x2000<=e[1]<=0x2007 or e[1] in (0x4014,0x388,0x386)]
   column_reads=[(a,v) for op,a,v in b.ev if op=='r' and 0x390<=a<=0x3ad]
   want=[]
   if ready and not busy:
    want=[('w',0x2003,0),('w',0x4014,2),('r',0x2002,0x80)]
    if stripe:
     want += [('w',0x2000,0x84)]
     for a in (low,low+1):
      want += [('w',0x2006,hi),('w',0x2006,a)]+[('w',0x2007,v) for v in values]
    want += [('w',0x2000,0x81),('w',0x2005,0x37),('w',0x2005,0),('w',0x388,9),('w',0x386,0)]
   assert bus==want,('ordered PPU/DMA/ready',k,hi,low,ready,stripe,busy,bus)
   assert b.oam==(bytes(b[512:768]) if ready and not busy else None), 'DMA shadow snapshot'
   assert column_reads==([(0x390+i,v) for i,v in enumerate(values)]*2 if ready and stripe and not busy else [])
   if not mutation:assert cost==(([252,252] if direct else [510,510]) if ready and stripe and not busy else [])
   if not mutation and ready and stripe and not busy:
    assert lowSP==orig[1]-(12 if direct else 10)
   joy=[e for e in b.ev if e[1]==0x4016]
   assert len(joy)==(0 if busy or front else 10)
   if ready and not busy: assert b[0x386]==0
   counts+=1
 print(k,counts,'independent NMI cases; actual reads/PPU order, 2 transfer times, clobber/stack, READY/BUSY/JOY')

if __name__=='__main__':
 if len(sys.argv)!=3 or sys.argv[1] not in ('base','C1'):
  raise SystemExit('python3 column_cpu.py base|C1 official-maze.nes')
 measure(sys.argv[1],sys.argv[2])
