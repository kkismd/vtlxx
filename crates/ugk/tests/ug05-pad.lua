-- All pad bit combinations in the real packaged game, without writing CPU memory.
local i,done=0,false
local names={'a','b','select','start','up','down','left','right'}
emu.addEventCallback(function()
 local p=i%256;local v={};for j,k in ipairs(names) do v[k]=(p&(1<<(j-1)))~=0 end
 emu.setInput(v,0)
end,emu.eventType.inputPolled)
local strobes,reads,serialValue=0,0,0
local inside=false
emu.addMemoryCallback(function() inside=true end,emu.callbackType.exec,
 0x8120,0x8120,emu.cpuType.nes,emu.memType.nesMemory)
emu.addMemoryCallback(function() inside=false end,emu.callbackType.exec,
 0x814e,0x814e,emu.cpuType.nes,emu.memType.nesMemory)
emu.addMemoryCallback(function(_,v)
 assert(not inside,"NMI controller access")
 if done then return end
 if v==1 then assert(strobes==0);strobes=1;reads=0;serialValue=0 else assert(v==0 and strobes==1);strobes=2 end
end,emu.callbackType.write,0x4016,0x4016,emu.cpuType.nes,emu.memType.nesMemory)
emu.addMemoryCallback(function(_,v)
 assert(not inside,"NMI controller access")
 if done then return end
 assert(strobes==2 and reads<8)
 serialValue=serialValue|((v&1)<<reads);reads=reads+1
end,
 emu.callbackType.read,0x4016,0x4016,emu.cpuType.nes,emu.memType.nesMemory)
emu.addMemoryCallback(function(_,v)
 if strobes==0 or done then return end
 assert(strobes==2 and reads==8 and v==serialValue and v==i,'serial pad sample order')
 strobes=0;i=i+1
 if i==256 then done=true;emu.log('PASS 256 pad samples') end
end,emu.callbackType.write,0x387,0x387,emu.cpuType.nes,emu.memType.nesMemory)
