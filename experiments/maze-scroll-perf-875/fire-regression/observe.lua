-- Only controller input changes. No writes to CPU/PPU memory.
local mem=emu.memType.nesMemory
local function rd(a) return emu.read(a,mem) end
local function hook(t,a,f) emu.addMemoryCallback(f,emu.callbackType[t],a,a,emu.cpuType.nes,mem) end
local function pc(a,f) hook('exec',a,f) end
local function slot(i) return rd(L.lo+i)+256*rd(L.hi+i) end
local function reg(k) local a=L.reg+2*(k:byte()-65);return rd(a)+256*rd(a+1) end
local function stor(i) return rd(0x300+i)+256*rd(0x400+i) end
local function snapshot()
 local s={};for _,i in ipairs(OWN) do s[#s+1]=('%04x'):format(stor(i)) end
 return table.concat(s)
end
local function stack()
 local n=rd(L.depth);local s={};for i=0,n-1 do s[#s+1]=('%04x'):format(slot(i)) end
 return n..':'..table.concat(s)
end
local now,idx,armed,pad,done=nil,0,false,0,false
local names={'a','b','select','start','up','down','left','right'}
emu.addEventCallback(function()
 local keys={};for i,k in ipairs(names) do keys[k]=pad&(1<<(i-1))~=0 end
 emu.setInput(keys,0)
end,emu.eventType.inputPolled)
pc(L.sample,function()
 if done then return end
 assert(not armed and not now,'sample without previous publication')
 now={bus='',before=snapshot(),effect={},attempt={},fire={},stacks={}};armed=true
end)
hook('write',0x4016,function(_,v) if not done then assert(armed,'unexpected strobe');now.bus=now.bus..(v&1==1 and 'H' or 'L') end end)
hook('read',0x4016,function(_,v) if not done then assert(armed,'unexpected pad read');now.bus=now.bus..tostring(v&1);if #now.bus==10 then pad=pads[idx+1] or 0 end end end)
pc(L.saved,function()
 if done then return end
 assert(armed and idx>0);armed=false
 now.afterPad=stor(21)..':'..stor(22)
 now.stacks[1]=stack()
end)
for i,name in ipairs({'actors','sight','shots','pop'}) do
 pc(L[name],function() if not done then now.stacks[i+1]=stack() end end)
end
pc(L.attempt,function()
 if not done then now.attempt[#now.attempt+1]=reg('J')..':'..reg('K') end
end)
pc(L.fire,function()
 if not done then now.fire[#now.fire+1]=reg('J')..':'..reg('K') end
end)
for _,port in ipairs({0x4006,0x4007}) do
 hook('write',port,function(a,v)
  if idx>0 and now and not done then now.effect[#now.effect+1]=('%04x=%02x'):format(a,v) end
 end)
end
pc(L.commit,function()
 if done then return end
 assert(now,'commit without sampling')
 if idx==0 then assert(armed);armed=false end
 local o={};for i=20,51 do o[#o+1]=('%02x'):format(emu.read(i,emu.memType.nesSpriteRam)) end
 local a={idx,now.bus,now.before,snapshot(),now.afterPad or '-',table.concat(now.stacks,';'),
 table.concat(now.attempt,','),table.concat(now.fire,','),stor(66),table.concat(o),table.concat(now.effect,',')}
 emu.log('SHOT '..table.concat(a,'|'))
 idx=idx+1; now=nil
 if idx>#pads then done=true;emu.log('FIRE_TRACE_COMPLETE')
 end
end)
