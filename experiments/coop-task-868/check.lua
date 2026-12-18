-- Tested expectations: 3 distinct consecutive VBlank frames, +1 each,
-- RTI restores interrupted state, then root marker / RTS / normal halt.
local function read(a) return emu.read(a, emu.memType.nesMemory) end
local function word(a) return read(a)+256*read(a+1) end
local function exec(a, f) emu.addMemoryCallback(f, emu.callbackType.exec, a) end
local function write(a, f)
  emu.addMemoryCallback(f, emu.callbackType.write, a, a, emu.memType.nesMemory)
end
local sets, entries, returns, markers = 0, 0, 0, 0
local reset, init, driver, enabled, root_rts, root_return, halted = false,false,false,false,false,false,false
local active, prior_frame
local min_sp = 255

exec(RESET, function() reset=true end)
exec(INIT, function() assert(reset and not driver); init=true end)
exec(DRIVER, function()
  assert(init and not driver and emu.getState()['cpu.sp']==0xfd, 'root entry')
  driver=true
end)
write(0x2001, function(_,v) assert(v==0, 'rendering enabled') end)
write(0x2000, function(_,v)
  if (v & 0x80)~=0 then
    assert(driver and not enabled and sets==1 and read(TICK)==0 and read(MARKER)==0, 'bad enable order')
    enabled=true
  end
end)
write(TICK, function(_,v)
  if not enabled then
    -- RESET clears this BSS byte before the root explicitly initializes it.
    assert(v==0)
    if driver then sets=sets+1 end
  else
    assert(active and active.body, 'tick written outside NMI body')
    assert(v==active.tick or (v==active.tick+1 and not active.increment), 'wrong tick write')
    if v==active.tick+1 then active.increment=true end
  end
end)
exec(NMI, function()
  local s=emu.getState()
  local frame, sl = s['ppu.frameCount'],s['ppu.scanline']
  assert(enabled and not active and not root_rts and entries<3, 'unexpected NMI')
  assert(sl>=241 and sl<=242 and (not prior_frame or frame==prior_frame+1), 'not consecutive VBlank')
  local sp=s['cpu.sp']
  assert(sp==0xfa and read(TICK)==entries, 'invalid NMI entry')
  prior_frame=frame
  active={sp=sp, pc=word(0x102+sp), p=read(0x101+sp),
          a=s['cpu.a'], x=s['cpu.x'], y=s['cpu.y'], tick=entries}
  entries=entries+1
  emu.log(string.format('NMI %d frame=%d scanline=%d tick=%d return=%04X SP=%02X',
    entries,frame,sl,active.tick,active.pc,sp))
end)
exec(BODY, function()
  local sp=emu.getState()['cpu.sp']
  assert(active and not active.body and sp==active.sp-5, 'wrong wrapper/body entry')
  min_sp=math.min(min_sp,sp)
  active.body=true
end)
exec(NMI_RTI, function()
  assert(active and active.increment and emu.getState()['cpu.sp']==active.sp, 'wrong RTI path')
end)
emu.addMemoryCallback(function(a)
  if active and a==active.pc then
    local s=emu.getState()
    assert(active.increment and read(TICK)==active.tick+1, 'tick did not increment once')
    assert(s['cpu.sp']==active.sp+3 and s['cpu.a']==active.a and s['cpu.x']==active.x
      and s['cpu.y']==active.y and (s['cpu.ps'] & 0xcf)==(active.p & 0xcf), 'RTI did not restore CPU')
    active=nil
    returns=returns+1
    emu.log(string.format('RTI %d SP=%02X tick=%d',returns,s['cpu.sp'],read(TICK)))
  end
end,emu.callbackType.exec,DRIVER,ROOT_RTS)
write(MARKER, function(_,v)
  if v==0 then return end
  assert(v==0xa5 and not active and entries==3 and returns==3, 'early root marker')
  markers=markers+1
end)
exec(ROOT_RTS, function()
  assert(markers==1 and emu.getState()['cpu.sp']==0xfd, 'root RTS without marker')
  root_rts=true
end)
exec(ROOT_RETURN, function()
  assert(root_rts and emu.getState()['cpu.sp']==0xff, 'root did not return to RESET continuation')
  root_return=true
end)
exec(HALT, function()
  assert(root_return and emu.getState()['cpu.a']==0 and read(TICK)==3 and read(MARKER)==0xa5, 'not normal halt')
  halted=true
end)
local done=false
emu.addEventCallback(function()
  if halted and not done then
    done=true
    assert(entries==3 and returns==3 and markers==1 and min_sp==0xf5)
    emu.log(string.format('normal halt tick=%d marker=%02X minSP=%02X',read(TICK),read(MARKER),min_sp))
    emu.log('VTLXX_COOP_915_COMPLETE')
  end
end,emu.eventType.endFrame)
