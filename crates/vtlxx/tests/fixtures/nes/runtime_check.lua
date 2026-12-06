local reset, driver, halt, init = RESET, DRIVER, HALT, INIT
local expected = EXPECTED
local entered, halted, initialized = 0, 0, 0
local reset_cycle, init_cycle, driver_cycle
local writes = {}
local vblanks, min_sp = {}, 0xff
local function read(a) return emu.read(a, emu.memType.nesMemory) end
emu.addMemoryCallback(function()
 reset_cycle=emu.getState()['cpu.cycleCount']
 for i=0,0x7ff do emu.write(i, 0xa5, emu.memType.nesMemory) end
 for i=0,0x7ff do assert(read(i)==0xa5, 'precondition RAM '..i) end
end, emu.callbackType.exec, reset)
emu.addMemoryCallback(function(a,v)
 if (v & 0x80)~=0 then vblanks[#vblanks+1]=emu.getState()['cpu.cycleCount'] end
end,emu.callbackType.read,0x2002,0x2002,emu.memType.nesMemory)
emu.addMemoryCallback(function(a)
 local s=emu.getState()
 if initialized>0 and halted==0 then min_sp=math.min(min_sp,s['cpu.sp']) end
 if halted>0 then assert(a>=halt and a<=halt+11,'returned from halt') end
end,emu.callbackType.exec,0x8000,0xffff)
emu.addMemoryCallback(function()
 initialized=initialized+1
 assert(initialized==1,'rt_init entered twice')
 init_cycle=emu.getState()['cpu.cycleCount']
 -- Independently exercise rt_init, despite RESET having already cleared RAM.
 for _,a in ipairs({DEPTH, EOF, REGS, REGS+51, RNG, RNG+1, 0x300, 0x4ff}) do
  assert(read(a)==0,'RAM clear before rt_init')
  emu.write(a,0xa5,emu.memType.nesMemory)
 end
end,emu.callbackType.exec,init)
emu.addMemoryCallback(function(a,v)
 if a==0x2000 or a==0x2001 then writes[#writes+1]={a,v,emu.getState()['cpu.cycleCount']} end
end,emu.callbackType.write,0x2000,0x2001,emu.memType.nesMemory)
emu.addMemoryCallback(function()
 entered=entered+1
 assert(entered==1,'driver entered twice')
 -- The JSR return address occupies $01fe..$01ff.
 for i=0,0x7ff do
  if i<0x1fe or i>=0x200 then
   local want = (i>=0x200 and i<0x300) and 0xff or 0
   assert(read(i)==want, string.format('RAM %04x: %02x expected %02x',i,read(i),want))
  end
 end
 local s=emu.getState()
 driver_cycle=s['cpu.cycleCount']
 assert(not s['ppu.control.nmiOnVerticalBlank'] and not s['ppu.mask.backgroundEnabled'] and not s['ppu.mask.spritesEnabled'],'driver PPU controls')
 assert(#vblanks>=2,'missing two observed VBlanks')
 assert(vblanks[2]>vblanks[1],'VBlank wait order')
 assert(s['cpu.sp']==0xfd,'driver SP')
 assert((s['cpu.ps'] & 0x0c)==4,'driver I/D flags')
 emu.log(string.format('cycles: VBlanks=%d,%d reset-to-init=%d init-to-driver=%d',vblanks[1]-reset_cycle,vblanks[2]-reset_cycle,init_cycle-reset_cycle,driver_cycle-init_cycle))
end,emu.callbackType.exec,driver)
emu.addMemoryCallback(function()
 local s=emu.getState()
 assert(s['ppu.control.nmiOnVerticalBlank'] and s['ppu.mask.backgroundEnabled'] and s['ppu.mask.spritesEnabled'],'fixture PPU controls not enabled')
end,emu.callbackType.exec,driver+10)
emu.addMemoryCallback(function()
 halted=halted+1
 assert(halted==1,'halt entered twice')
 local s=emu.getState()
 assert(s['cpu.a']==expected,'halt status '..tostring(s['cpu.a']))
end,emu.callbackType.exec,halt)
local frames=0
emu.addEventCallback(function()
 frames=frames+1
 if frames==8 then
  assert(initialized==1 and entered==1 and halted==1,'missing init, driver or halt')
  local s=emu.getState()
  assert((s['cpu.ps'] & 4)==4,'halt I flag')
  assert(not s['ppu.control.nmiOnVerticalBlank'] and not s['ppu.mask.backgroundEnabled'] and not s['ppu.mask.spritesEnabled'],'halt PPU controls')
  assert(#writes>=4,'missing control writes')
  assert(writes[1][1]==0x2000 and writes[1][2]==0 and writes[1][3]<vblanks[1],'early control write')
  assert(writes[2][1]==0x2001 and writes[2][2]==0 and writes[2][3]<vblanks[1],'early mask write')
  assert(writes[3][1]==0x2000 and writes[3][2]==0 and writes[3][3]>vblanks[2],'post-wait control write')
  assert(writes[4][1]==0x2001 and writes[4][2]==0 and writes[4][3]>vblanks[2],'post-wait mask write')
  local enabled=false
  for _,w in ipairs(writes) do if w[1]==0x2000 and w[2]==0x80 then enabled=true end end
  assert(enabled,'driver did not enable NMI')
  assert(writes[#writes-1][1]==0x2000 and writes[#writes-1][2]==0,'halt NMI disable')
  assert(writes[#writes][1]==0x2001 and writes[#writes][2]==0,'halt rendering disable')
  if expected==0 then assert(read(0x7ff)==1,'driver effect') end
  emu.log(string.format('minimum observed SP=%02x',min_sp))
  emu.log('VTLXX_NES_CHECK_COMPLETE')
 end
end,emu.eventType.endFrame)
