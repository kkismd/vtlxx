local entry, body, loop, enable, irq, halt = ENTRY, BODY, LOOP, ENABLE, IRQ, HALT
local case = CASE
local function read(a) return emu.read(a, emu.memType.nesMemory) end
local function state() return emu.getState() end
local n, returned, calls, enabled, halted, irqs = 0, 0, 0, false, false, 0
local pending = false
emu.addMemoryCallback(function()
 assert(read(0x7fe)==0 and n==0, 'NMI before enable')
 assert(not state()['ppu.control.nmiOnVerticalBlank'], 'RESET enabled NMI')
 enabled=true
end, emu.callbackType.exec, enable)
emu.addMemoryCallback(function()
 assert(enabled and not pending, 'NMI before enable or nested NMI')
 local s=state()
 assert(s['cpu.a']==0x45 and s['cpu.x']==0x56 and s['cpu.y']==0x67, 'main registers at entry')
 assert(s['cpu.sp']==0xfa, 'CPU frame SP')
 assert(read(0x1fb)==0x25, 'CPU frame flags')
 assert(read(0x1fc)+256*read(0x1fd)==loop, 'CPU frame PC')
 assert(read(0x1f5)==0xa5 and read(0x1f0)==0x5a, 'entry stack sentinel')
 n=n+1
 pending=true
end, emu.callbackType.exec, entry)
emu.addMemoryCallback(function()
 calls=calls+1
 assert(case==0 and pending and calls==n, 'unexpected body call')
end, emu.callbackType.exec, body)
emu.addMemoryCallback(function()
 if not pending then return end
 local s=state()
 assert(s['cpu.a']==0x45 and s['cpu.x']==0x56 and s['cpu.y']==0x67, 'register restoration')
 assert((s['cpu.ps'] & 0xcf)==0x05 and s['cpu.sp']==0xfd, 'flags or SP restoration '..s['cpu.ps']..' '..s['cpu.sp'])
 assert(read(0x1f5)==0xa5 and read(0x1f0)==0x5a, 'return stack sentinel')
 assert(read(0x7fe)==(case==0 and n or 0), 'body side effect')
 returned=returned+1
 pending=false
end, emu.callbackType.exec, loop)
emu.addMemoryCallback(function()
 irqs=irqs+1
 assert(case==2 and irqs==1, 'unexpected IRQ')
end, emu.callbackType.exec, irq)
emu.addMemoryCallback(function()
 halted=true
 assert(case==2 and irqs==1 and state()['cpu.a']==9, 'IRQ halt reason')
end, emu.callbackType.exec, halt)
emu.addMemoryCallback(function(a)
 if halted then assert(a>=halt and a<=halt+11, 'returned from halt') end
end,emu.callbackType.exec,0x8000,0xffff)
local frames=0
local previous_n, previous_returned = 0, 0
emu.addEventCallback(function()
 frames=frames+1
 if case~=2 and frames>=4 and frames<=8 then
  assert(n==previous_n+1 and returned==previous_returned+1 and not pending,
   'missing or duplicate NMI/return in frame '..frames)
 end
 previous_n, previous_returned = n, returned
 if frames==8 then
  if case==2 then
   assert(halted and irqs==1, 'missing IRQ halt')
   local s=state()
   assert(not s['ppu.control.nmiOnVerticalBlank'] and not s['ppu.mask.backgroundEnabled'] and not s['ppu.mask.spritesEnabled'], 'halt controls')
  else
   assert(n>=4 and returned==n and not pending, 'missing NMI or return')
   assert(calls==(case==0 and n or 0), 'body count')
  end
  emu.log(string.format('interrupt case %d: entries=%d returns=%d body=%d',case,n,returned,calls))
  emu.log('VTLXX_NES_CHECK_COMPLETE')
 end
end,emu.eventType.endFrame)
