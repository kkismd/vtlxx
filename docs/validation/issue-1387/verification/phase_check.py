"""Real shipped opcode interleaving checks; PPU flags injected, no raster claims."""
from pathlib import Path
import json,re,sys,subprocess,os
from py65.devices.mpu6502 import MPU
bdir=Path(__file__).resolve().parents[1]; d=bdir/'verification'
prg=(bdir/'products/maze.prg').read_bytes()
rt=lambda lo: int.from_bytes(lo,'little')
def sig(s,after=0):
 p=bytes.fromhex(s);assert prg[after:].count(p)==1,s;return 0x8000+prg.index(p,after)
sample=sig('a9018d1640a9008d1640');pc=sig('ad87038d240320')-3
pre=sig('a9018d8603ad8603')+2;post=pre+3
blank=sig('a9008db803a9018db703');ack_pc=blank+10
assert prg[pc-0x8000:pc-0x8000+3]==b'\x20'+sample.to_bytes(2,'little')
if not (d/'sample-ram.bin').exists():
 lua="""local mask=0;local taken=false
local function cb(t,a,f) emu.addMemoryCallback(f,emu.callbackType[t],a,a,emu.cpuType.nes,emu.memType.nesMemory) end
cb('write',0x2001,function(a,v) mask=v end)
emu.addEventCallback(function() local f=emu.getState()['ppu.frameCount'];emu.setInput({start=mask~=30 and f%12>=6,right=true},0) end,emu.eventType.inputPolled)
cb('exec',PC,function()
 if not taken then taken=true; local a=emu.getState();local r={};for _,k in ipairs({'pc','sp','ps','a','x','y'}) do r[#r+1]=a['cpu.'..k] end;emu.log('REG '..table.concat(r,','))
 local h={};for i=0,2047 do h[#h+1]=('%02x'):format(emu.read(i,emu.memType.nesInternalRam)) end;emu.log('RAM '..table.concat(h)) end
end)""".replace('PC',str(pc))
 (d/'snapshot.lua').write_text(lua)
 out=subprocess.check_output([os.environ['MESEN'],bdir/'products/maze.nes','--home',d/'phase-home','--frames','65','--lua',d/'snapshot.lua'])
 log=next(json.loads(x)['text'] for x in out.splitlines() if json.loads(x)['event']=='lua_log')
 (d/'sample-ram.bin').write_bytes(bytes.fromhex(re.search(r'^RAM (\w+)',log,re.M)[1]))
 (d/'sample-reg.txt').write_text(re.search(r'^REG ([\d,]+)',log,re.M)[1])
reg=list(map(int,(d/'sample-reg.txt').read_text().split(',')))
snap=(d/'sample-ram.bin').read_bytes()
assert len(snap)==2048 and reg[0]==pc
class Bus(bytearray):
 def __init__(self,pad):
  super().__init__(65536);self.log=[];self.joy=pad;self.bit=0;self.query=0;self[0:2048]=snap;self[0x8000:]=prg
 def __getitem__(self,a):
  if a==0x2002:self.query+=1;v=[128,0,64][(self.query-1)%3]
  elif a==0x4016:v=64|((self.joy>>self.bit)&1);self.bit+=1
  else:v=super().__getitem__(a)
  if isinstance(a,int) and (0x386<=a<=0x3b8 or a in(0x2002,0x4016)):self.log.append(('r',a,v))
  return v
 def __setitem__(self,a,v):
  if isinstance(a,int):self.log.append(('w',a,v))
  super().__setitem__(a,v)
def cpu(b):c=MPU(memory=b,pc=pc);c.pc,c.sp,c.p,c.a,c.x,c.y=reg;return c
def irq(c,b):
 old=(c.pc,c.sp,c.p&0xcf,c.a,c.x,c.y);k=len(b.log);c.nmi()
 for _ in range(8000):
  c.step()
  if (c.pc,c.sp)==old[:2]:break
 assert (c.pc,c.sp,c.p&0xcf,c.a,c.x,c.y)==old
 return b.log[k:]
def callpad(n):
 b=Bus(n);c=cpu(b)
 for _ in range(250):
  c.step()
  if c.pc==pc+3:break
 assert c.pc==pc+3 and b.bit==8 and b[0x387]==n
for n in range(256):callpad(n)
# Inject same staged peak state as #1377 at first sample, not natural input.
src=(bdir/'display/peak/observe.lua').read_text();a=re.search(r'^injected=(.*)$',src,re.M)[1];peak=json.loads(a.replace('{','[').replace('}',']'))
def run(phase):
 b=Bus(128);c=cpu(b)
 for base,k in [(0x306,3),(0x348,4)]: z=bytes.fromhex(peak[k]);b[base:base+len(z)]=z
 found=phase=='none'; port=None
 for i in range(40000):
  e=len(b.log);c.step();ev=b.log[e:]
  if not found and (phase=='serial' and b.bit==4 or phase=='game' and any(x[0]=='w' and 0x306<=x[1]<0x328 for x in ev) or phase=='stripe' and any(x[0]=='w' and x[1]==0x39e for x in ev) or phase=='oam' and any(x[0]=='w' and x[1]==0x21c for x in ev) or phase=='pre' and c.pc==pre or phase=='post' and c.pc==post):
   found=True;actual=irq(c,b)
   if phase=='post':port=actual
   else:
    assert not any(x[0]=='r' and 0x389<=x[1]<=0x3b3 for x in actual),'staging in hold'
    assert [(a,v) for o,a,v in actual if o=='w' and 0x2000<=a<=0x2007]==[(0x2000,128),(0x2005,0),(0x2005,0),(0x2000,128),(0x2005,0),(0x2005,0)]
  if c.pc==post:break
 assert found and c.pc==post
 if port is None:port=irq(c,b)
 assert b.bit==8 and b[0x386]==0 and b[0x388]==1
 assert sum(x[0]=='w' and x[1]==0x2007 for x in port)==56
 return bytes(b[0x306:0x386]),bytes(b[512:768]),[(a,v) for o,a,v in port if o=='w' and 0x2000<=a<=0x2007]
expected=run('none')
for phase in ['serial','game','stripe','oam','pre','post']:assert run(phase)==expected,phase
# Direct-ACK: interrupt immediately after store requesting blank; with NMI now
# disabled there is no second notification. FG must return from blank itself.
def race(mutate=False):
 b=Bus(0);c=cpu(b);c.pc=blank;c.sp=0xfd;b[0x1fe]=0x22;b[0x1ff]=0x90
 if mutate:
  # Replace first instruction after request by JSR to runtime fresh helper.
  b[ack_pc:ack_pc+3]=bytes.fromhex('205081')
 for _ in range(8):
  c.step()
  if c.pc==ack_pc:break
 assert b[0x3b7]==1 and c.pc==ack_pc
 ops=irq(c,b);assert b[0x3b8]==1 and sum(q[0]=='r' and q[1]==0x2002 for q in ops)==0
 for _ in range(90):
  c.step()
  if c.pc==0x9023:return True
 return False
assert race() and not race(True)
print('PASS 256 pad values; interrupt while reading bit 4 / writing game, stripe, OAM, pre/post ready, identical completed world+OAM+PPU. Blank immediate IRQ then zero further IRQ returned; fresh-wait control stayed blocked.')
