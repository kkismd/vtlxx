-- Addresses from this ROM's actual link/driver. No bus override or injected read.
local rd=function(a) return emu.read(a,emu.memType.nesMemory) end
local at=function(a,f) emu.addMemoryCallback(f,emu.callbackType.exec,a) end
local active,done,tx,n,packed=false,false,0,0,0
local first,last
at(sample,function()
 if done then return end
 assert(not active and rd(p+1)==0x6d and rd(p)==0x55)
 active=true; first=emu.getState()['cpu.cycleCount']
end)
emu.addMemoryCallback(function(_,v)
 if not active then return end
 assert((tx==0 and v==1) or (tx==1 and v==0))
 tx=tx+1
end,emu.callbackType.write,0x4016,0x4016,emu.memType.nesMemory)
emu.addMemoryCallback(function(_,v)
 if not active then return end
 assert(tx==2 and n<8)
 packed=packed|((v&1)<<n); n=n+1
end,emu.callbackType.read,0x4016,0x4016,emu.memType.nesMemory)
at(ret,function()
 if done then return end
 assert(active and tx==2 and n==8 and packed==want)
 local a=emu.getState()['cpu.a']
 assert(rd(p)+256*rd(p+1)==want and a==want)
 last=emu.getState()['cpu.cycleCount']+6
end)
at(turn,function()
 if done then return end
 assert(last and rd(depth)==1 and rd(stack)+256*rd(stack+1)==want and n==8 and tx==2)
 emu.log(('poison=6d55 strobe=1,0 reads=%d serial=%02x P=%04x argument=%04x A=%02x sample(entry through RTS)=%d'):format(n,packed,rd(p)+256*rd(p+1),rd(stack)+256*rd(stack+1),want,last-first))
 done=true; active=false; emu.log('FIXED_PAD_VERIFIED')
end)
