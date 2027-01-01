-- Actual product ROM with externally forced five publication classes.
-- This is a timing fixture, not a natural-game or correctness proof.
local M=emu.memType
local out=assert(io.open(os.getenv("TRACE"),"w"))
local count=0
local active=false
local enabled=false
local first=true
local mask=0
local function log(...) local a={...};for i,x in ipairs(a) do a[i]=tostring(x) end;out:write(table.concat(a,","),"\n") end
local function emit(t,a,v)
 local s=emu.getState()
 log(t,s['cpu.cycleCount'],s['ppu.frameCount'],s['ppu.scanline'],s['ppu.cycle'],s['cpu.pc'],a,v)
end
local function cb(t,a,b,f) emu.addMemoryCallback(f,emu.callbackType[t],a,b,emu.cpuType.nes,M.nesMemory) end
local function rd(a) return emu.read(a,M.nesInternalRam) end
local function wr(a,v) emu.write(a,v,M.nesInternalRam) end
emu.addEventCallback(function()
 local s=emu.getState()
 local f=s["ppu.frameCount"]
 local start=false
 if mask~=0x1e then
   start=f%12>=6
 end
 emu.setInput({start=start,right=mask==0x1e},0)
end,emu.eventType.inputPolled)
cb("write",0x2001,0x2001,function(a,v) mask=v;if active then emit("W",a,v) end end)
cb("exec",0x8120,0x8120,function(a,v)
 active=false
 if mask~=0x1e or rd(0x3b6)~=1 or rd(0x3b7)~=0 or count>=50 then return end
 local kind=count%5
 count=count+1
 -- Independent class selection and stable hold data.
 -- Normal NMI mechanism reads these actual generated RAM addresses.
 wr(0x386,kind==0 and 0 or 1)
 wr(0x38c,kind>=3 and 1 or 0)
 wr(0x3ac,(kind==2 or kind==4) and 1 or 0)
 wr(0x38a,((count//5)%2)*17)
 wr(0x38b,0x80)
 wr(0x38e,0x20);wr(0x38f,0x40)
 for i=0,27 do wr(0x390+i,1+i%2) end
 for i=0,5 do wr(0x3ad+i,46+i) end
 wr(0x3b3,56)
 active=true
 log("CLASS",count,kind)
 emit("N",a,v)
end)
cb("read",0x2002,0x2002,function(a,v) if active then emit("R",a,v) end end)
cb("write",0x2000,0x2000,function(a,v) if active then emit("W",a,v) end end)
cb("write",0x2003,0x2007,function(a,v) if active then emit("W",a,v) end end)
cb("write",0x4014,0x4014,function(a,v) if active then emit("DMA",a,v) end end)
cb("write",0x4000,0x4007,function(a,v) if active then emit("AUDIO",a,v) end end)
cb("write",1,1,function(a,v) if active and v==1 then emit("NOTIFY",a,v) end end)
cb("exec",0x814e,0x814e,function(a,v) if active then emit("I",a,v);active=false;out:flush() end end)
