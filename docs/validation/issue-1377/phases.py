"""py65 instruction-boundary artificial interrupts. Uses actual C1 Mesen first-call register/RAM snapshot.
No claim to emulate PPU or physical input timing. Port writes + OAM DMA payload compared."""
from pathlib import Path
import sys
out=Path(sys.argv[1])
import re,json
from py65.devices.mpu6502 import MPU
p=(out/'release-maze.nes').read_bytes()[16:32784]
snapshot=(out/'snapshot/ram.bin').read_bytes()
reg=dict((k,int(v)) for k,v in re.findall(r'cpu\.(\w+)=(\d+)',(out/'snapshot/reg.txt').read_text()))
text=(out/'stress-peak/run.lua').read_text()
def get(k):
 s=re.search(r'^'+k+r'=(.*)$',text,re.M)[1]
 return json.loads(s.replace('{','[').replace('}',']'))
peak=get('injected')
class Bus(bytearray):
 def __init__(self,p,pad):
  super().__init__(65536);self[:2048]=snapshot;self[0x8000:]=p;self.physical=pad;self.bit=0;self.ev=[];self.oam=bytes(self[512:768])
 def __setitem__(self,a,v):
  if isinstance(a,int):
   if a==0x4016: self.bit=0
   if a==0x4014:self.oam=bytes(self[v*256:v*256+256])
   self.ev.append(('w',a,v))
  super().__setitem__(a,v)
 def __getitem__(self,a):
  if a==0x4016:
   bit=(self.physical>>self.bit)&1;self.bit+=1;self.ev.append(('r',a,bit));return bit|0x40
  if isinstance(a,int) and (0x2000<=a<=0x2007 or a in (0x388,0x389,0x38a,0x38b,0x38c)):
   self.ev.append(('r',a,super().__getitem__(a)))
  return super().__getitem__(a)
def regs(c):return c.pc,c.sp,c.x,c.y,c.a,c.p&~0x30
def irq(c,b,ready):
 prev=regs(c);used=len(b.ev);hh=bytes(b[0x300:0x3d6]);oldO=b.oam
 c.nmi()
 for _ in range(10000):
  c.step()
  if regs(c)[:2]==prev[:2]:break
 assert regs(c)==prev
 ev=b.ev[used:];assert not any(x[1]==0x4016 for x in ev)
 ports=[x for x in ev if 0x2000<=x[1]<=0x2007 or x[1]==0x4014]
 if not ready:
  assert not ports and b.oam==oldO and not any(0x388<=x[1]<=0x38c for x in ev)
  changed=[i+0x300 for i in range(len(hh)) if b[0x300+i]!=hh[i]];assert not set(changed)-{0x3cb,0x3ce,0x3ca,0x3cc,0x3cd},[hex(i) for i in changed]
 else:
  assert sum(x[1]==0x4014 for x in ports)==1 and b.oam==bytes(b[512:768]) and b[0x386]==0
 return ports
def run(phase):
 b=Bus(p,128)
 for addr,data in [(0x306,peak[2]),(0x348,peak[3])]:
  db=bytes.fromhex(data);b[addr:addr+len(db)]=db
 c=MPU(memory=b,pc=reg['pc']);c.sp=reg['sp'];c.p=reg['ps'];c.x=reg['x'];c.y=reg['y'];c.a=reg['a']
 mark=None;pc=reg['pc'];assert p[pc-0x8000:pc-0x8000+3]==bytes.fromhex('20ff96')
 want=phase;before=after=0
 for i in range(40000):
  addr=c.pc;ev0=len(b.ev);c.step();these=b.ev[ev0:]
  if mark is None:
   found=(want=='serial' and any(q[0]=='r' and q[1]==0x4016 for q in these) and b.bit==4
          or want=='game' and any(q[0]=='w' and 0x306<=q[1]<0x328 for q in these) and addr<0x9800
          or want=='column' and any(q[0]=='w' and q[1]==0x39e for q in these)
          or want=='OAM' and any(q[0]=='w' and 0x210<=q[1]<0x220 for q in these)
          or want=='pre-ready' and c.pc==0x9bc8
          or want=='post-ready' and c.pc==0x9bcb)
   if found:
    assert b[0x386]==(want=='post-ready');mark=(i,hex(c.pc),c.processorCycles)
    if want=='post-ready':actual=irq(c,b,True)
    else:irq(c,b,False)
  if c.pc==0x9bcb:break
 else:raise RuntimeError('no ready')
 if want!='none':assert mark,(want,i)
 if want!='post-ready':actual=irq(c,b,True)
 assert len([q for q in actual if q[0]=='w' and q[1]==0x2007])==60
 assert b[0x388]==1 and b[0x387]==128 and b[0x324]==128
 assert len([q for q in b.ev if q[0]=='r' and q[1]==0x4016])==8
 irq(c,b,False);return bytes(b[0x300:0x3c8]),b.oam,actual,mark
ref=run('none')
for phase in ['serial','game','column','OAM','pre-ready','post-ready']:
 result=run(phase);assert result[:3]==ref[:3];print(phase,'PASS',result[3])
print('same one complete 60-byte stripe, 1 DMA, single sample, unchanged CPU/private/game, hold has no PPU or DMA or next-window reads')
