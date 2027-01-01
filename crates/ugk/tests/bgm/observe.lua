-- Read-only CPU/bus observation. The restart scenario alone requests emulator reset.
local dev = emu.memType.nesMemory
local cb = emu.callbackType
local log = assert(io.open(OUTPUT_PATH, "w"))
local function line(s) log:write(s, "\n"); log:flush() end
local function word(a) return emu.read(a,dev) + 256*emu.read(a+1,dev) end
local function hook(addr, f) emu.addMemoryCallback(f,cb.exec,addr,addr,dev) end
local function clk() return emu.getState()["cpu.cycleCount"] end
local vector, tick, boot = word(0xfffa), word(0x813b), word(0x8101)
assert(emu.read(0x814e,dev)==0x40 and emu.read(boot-1,dev)==0x60)
local active, ni, resets, stopped = false, 0, 0, false
local tvector, ttick, dt, minsp, bus, halts = nil,nil,0,255,{},0
hook(vector,function()
  if active then tvector=clk(); ni=ni+1; bus={} end
end)
hook(tick,function()
  ttick=clk(); minsp=emu.getState()["cpu.sp"]
end)
hook(boot-1,function() dt=clk()+6-ttick end)
hook(0x814e,function()
  if tvector~=nil then
    local now=clk()+6
    line(string.format("T %d %d %d %d %d %d %s",ni,tvector,ttick,dt,now-tvector,minsp,table.concat(bus,",")))
    tvector=nil
  end
end)
emu.addMemoryCallback(function(a,v)
  local w=string.format("%04x:%02x",a,v)
  if tvector then table.insert(bus,w) else line("W "..ni.." "..w) end
end,cb.write,0x4000,0x4017,dev)
emu.addMemoryCallback(function(a,v)
  if v==128 then
    assert(not active); ni=0; active=true; stopped=false; halts=0
    line("START "..clk())
  elseif active and v==0 then
    active=false; stopped=true; line("STOP "..ni.." "..clk())
  end
end,cb.write,0x2000,0x2000,dev)
hook(0x811a,function() if stopped and halts<1 then halts=1;line("HALT "..clk()) end end)
emu.addEventCallback(function()
  if (SCENARIO=="resets" and ((resets==0 and ni==6) or (resets==1 and ni==38))) or
     (SCENARIO=="finite_reset" and stopped and resets==0 and halts==1) then
    line("RESET "..ni.." "..clk())
    resets=resets+1;active=false;stopped=false;ni=0;emu.reset()
  end
end,emu.eventType.endFrame)
