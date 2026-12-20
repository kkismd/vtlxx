local function at(a,f) emu.addMemoryCallback(f,emu.callbackType.exec,a) end
local function read(a) return emu.read(a,emu.memType.nesMemory) end
local boot,run,done=false,false,false
local n=0
at(reset,function() assert(not boot);boot=true end)
at(driver,function() assert(boot and not run);run=true end)
local want={0x56,0x78,0x92,0xab,0x5a}
emu.addMemoryCallback(function(a,v)
 if not run then return end
 n=n+1
 assert(a==0x60f+n and v==want[n],'wrong write')
end,emu.callbackType.write,0x610,0x614,emu.memType.nesMemory)
at(halt,function()
 if done then return end
 assert(boot and run and n==5 and emu.getState()['cpu.a']==0)
 assert(read(plane)==0x56 and read(plane+256)==0x78)
 assert(read(plane+255)==0x92 and read(plane+511)==0xab)
 done=true
 emu.log('UNIT974')
end)

