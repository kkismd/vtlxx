local rd=function(a) return emu.read(a,emu.memType.nesMemory) end
local at=function(a,f) emu.addMemoryCallback(f,emu.callbackType.exec,a) end
local phase,n,boot,entered,done=0,0,false,false,false
at(reset,function() boot=true end)
at(driver,function() assert(boot); entered=true end)
local function cell(a) return rd(a)+256*rd(a+1) end
emu.addMemoryCallback(function(_,v)
 if not raw or not entered then return end
 assert(v==phase+1 and ((phase==0 and n==0) or n==3))
 if phase~=0 then assert(cell(reg+50)==0x0245) end
 phase=v; n=0
end,emu.callbackType.write,0x615,0x615)
emu.addMemoryCallback(function(a,v)
 if not raw or phase<1 or phase>2 then return end
 assert(n<3 and a==(n==0 and 0x611 or 0x610) and v==(n==0 and 0xfc or 3))
 n=n+1
end,emu.callbackType.read,0x610,0x611)
emu.addMemoryCallback(function(_,v)
 if not entered then return end
 assert(not done and v==0x5a)
 if raw then assert(phase==3 and cell(reg+2)==0x4501 and cell(reg+50)==0x0245)
 else assert(rd(0x612)==0 and rd(0x613)==0x12 and cell(reg)==0x1200 and cell(reg+2)==0x12) end
 done=true; emu.log('UNIT963')
end,emu.callbackType.write,0x614,0x614)
