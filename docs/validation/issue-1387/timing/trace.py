"""Execute real compiled NMI opcodes in py65, with PPUSTATUS samples
and parity-specific OAM DMA stalls modeled at the IO boundary."""
import argparse,csv,collections,json,sys
from pathlib import Path
from py65.devices.mpu6502 import MPU
from py65.disassembler import Disassembler

class Bus:
 def __init__(self,prg,fields,status):
  self.mem=bytearray(65536)
  self.mem[0x8000:]=prg
  for a,v in fields.items(): self.mem[a]=v
  self.status=iter(status)
  self.events=[]
 def __getitem__(self,a):
  if isinstance(a,slice): return self.mem[a]
  if a==0x2002:
   v=next(self.status)
   self.events.append(("R",a,v))
   return v
  v=self.mem[a]
  if 0x300<=a<0x500: self.events.append(("r",a,v))
  return v
 def __setitem__(self,a,v):
  self.mem[a]=v
  if a==0x4014 or 0x2000<=a<=0x2007 or 0x4000<=a<=0x4017 or a==1:
   self.events.append(("W",a,v))
  elif 0x300<=a<0x500: self.events.append(("w",a,v))

def trace(prg,fields,stall,status):
 b=Bus(prg,fields,status)
 cpu=MPU(memory=b, pc=int.from_bytes(prg[-6:-4],"little"))
 cpu.sp=0xfc # synthetic hardware NMI frame: interrupted PC high=$80
 b.mem[0x1ff]=0x90;b.mem[0x1fe]=0x10;b.mem[0x1fd]=0x24
 dec=Disassembler(cpu)
 hist=[];ev=[];branches=[];maxcost=0
 for i in range(20000):
  pc=cpu.pc;op=b.mem[pc];n,ins=dec.instruction_at(pc);t=cpu.processorCycles;b.events.clear();cpu.step()
  c=cpu.processorCycles-t
  for opkind,a,v in b.events:
   ev.append((opkind,a,v,cpu.processorCycles,pc))
   if opkind=='W' and a==0x4014: cpu.processorCycles+=stall
  hist.append((pc,ins,c,t))
  if op&0x1f==0x10 and c>2: branches.append((pc,c))
  if op==0x40:
   assert cpu.pc==0x9010,(hex(cpu.pc),cpu.sp)
   return {'cycles':cpu.processorCycles,'events':ev,'hist':hist,'branches':branches}
 raise AssertionError('NMI did not return')
def fmt(data):
 ev=data['events'];status=[e[3] for e in ev if e[0]=='R']
 pp=[e for e in ev if e[0]=='W' and 0x2000<=e[1]<=0x2007]
 return {'status':status,'pp':[(hex(e[1]),e[2],e[3]) for e in pp], 'dma':[(e[2],e[3]) for e in ev if e[0]=='W' and e[1]==0x4014],'audio':[(e[1],e[2],e[3]) for e in ev if e[0]=='W' and 0x4000<=e[1]<=0x4007], 'notify':[e[3] for e in ev if e[0]=='W' and e[1]==1],'cycles':data['cycles'],'cross':sorted(set(hex(pc) for pc,c in data['branches'] if c==4))}
def loadprg(path):
 prg=Path(path).read_bytes();return prg[16:32784] if prg[:4]==b'NES\x1a' else prg
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('prg');p.add_argument('fields',nargs='*');p.add_argument('--dma',type=int,default=513);p.add_argument('--q0',type=int,default=0);p.add_argument('--q1',type=int,default=1);p.add_argument('--detail',action='store_true');args=p.parse_args();prg=loadprg(args.prg)
 f={int(k,16):int(v,0) for k,v in (x.split('=') for x in args.fields)}
 data=trace(prg,f,args.dma,[128,args.q0*64,args.q1*64]);print(json.dumps(fmt(data)))
 if args.detail:
  for e in data['events']: print(e[0],hex(e[1]),e[2],e[3],hex(e[4]))
  print('---')
  for pc,ins,c,t in data['hist']: print(hex(pc),ins,c,t)
