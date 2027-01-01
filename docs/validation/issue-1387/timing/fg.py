"""Reachable NMOS6502 foreground instruction timing table incl. all branch arms.
Calls, unconditional jumps and branch targets followed, RTS terminal.
Dynamic indexed read page crossing charged pessimistically.
"""
from trace import loadprg,MPU,Disassembler
import sys,collections
prg=loadprg(sys.argv[1])
cpu=MPU();cpu.memory[0x8000:]=prg;d=Disassembler(cpu)
todo=[0x8100]; seen={}; returns=[]
while todo:
 pc=todo.pop()
 if pc in seen:continue
 assert pc>=0x8000 and pc<0xfffa,hex(pc)
 op=cpu.memory[pc];n,ins=d.instruction_at(pc); nxt=pc+n
 cyc=cpu.cycletime[op]+cpu.extracycles[op]
 if op&0x1f==0x10:
  t=nxt+((cpu.memory[pc+1]+128)%256-128)
  cyc=3+((t>>8)!=(nxt>>8))
  todo.extend([t,nxt])
 elif op in (0x20,0x4c):
  t=cpu.memory[pc+1]+256*cpu.memory[pc+2]
  todo.append(t)
  if op==0x20:todo.append(nxt)
 elif op in (0x60,0x40,0x00):returns.append((pc,ins))
 else:
  assert op!=0x6c and cyc>0 and '???' not in ins,(hex(pc),ins)
  todo.append(nxt)
 seen[pc]=(ins,cyc)
print('Reachable:',len(seen),'max:',max(c for _,c in seen.values()))
print('Opcode counts by maximum cycles:',collections.Counter(c for _,c in seen.values()))
print('Max instructions examples:',[(hex(pc),i,c) for pc,(i,c) in seen.items() if c>=6][:50])
for pc,(ins,c) in sorted(seen.items()):print(f'{pc:04x}\t{ins}\t{c}')
