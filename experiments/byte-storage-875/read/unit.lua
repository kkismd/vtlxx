local function at(a,fn) emu.addMemoryCallback(fn,emu.callbackType.exec,a) end
local function read(a) return emu.read(a,emu.memType.nesMemory) end
local function cell(a) return read(a)+256*read(a+1) end
local boot,frame,done=false,false,false
local n=0
at(reset,function() assert(not boot);boot=true end)
at(driver,function() assert(boot and not frame);frame=true end)
local expected={0x39,new and 0xfe or 0,0x5a}
emu.addMemoryCallback(function(a,v)
 if not frame then return end
 n=n+1
 assert(a==0x60f+n and v==expected[n], 'wrong result/marker')
end,emu.callbackType.write,0x610,0x612,emu.memType.nesMemory)
at(halt,function()
 if done then return end
 assert(boot and frame and n==3 and emu.getState()['cpu.a']==0)
 assert(cell(reg)==(new and 0xff39 or 0x39))
 if new then
  assert(cell(reg+50)==0xfe00 and cell(reg+4)==0xa6 and cell(reg+32)==0xfe00)
 end
 done=true
 emu.log('UNIT973')
end)
