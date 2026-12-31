-- All pad bit combinations in the real packaged game, without writing CPU memory.
local i,done=0,false
local names={'a','b','select','start','up','down','left','right'}
emu.addEventCallback(function()
 local p=i%256;local v={};for j,k in ipairs(names) do v[k]=(p&(1<<(j-1)))~=0 end
 emu.setInput(v,0)
end,emu.eventType.inputPolled)
local strobes,reads=0,0
emu.addMemoryCallback(function(_,v)
 if v==1 then strobes=1;reads=0 else assert(v==0 and strobes==1);strobes=2 end
end,emu.callbackType.write,0x4016,0x4016,emu.cpuType.nes,emu.memType.nesMemory)
emu.addMemoryCallback(function() assert(strobes==2);reads=reads+1 end,
 emu.callbackType.read,0x4016,0x4016,emu.cpuType.nes,emu.memType.nesMemory)
emu.addMemoryCallback(function(_,v)
 if strobes==0 or done then return end
 assert(strobes==2 and reads==8 and v==i,'serial pad sample order')
 strobes=0;i=i+1
 if i==256 then done=true;emu.log('PASS 256 pad samples') end
end,emu.callbackType.write,0x387,0x387,emu.cpuType.nes,emu.memType.nesMemory)
