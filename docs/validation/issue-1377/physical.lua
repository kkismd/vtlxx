local mem=emu.memType
local function rd(a) return emu.read(a,mem.nesInternalRam) end
local function st() return emu.getState() end
local function now() return st()['cpu.cycleCount'] end
local function fr() return st()['ppu.frameCount'] end
local function hook(t,a,b,f) emu.addMemoryCallback(f,emu.callbackType[t],a,b,emu.cpuType.nes,mem.nesMemory) end
local mask=0;local scene=0;local polls=0
local showAt,showFrame=nil,nil
local pressAt=nil
local mode='title'
local bits,count,lastSample=0,0,nil
local currentSample=0
local updates=0;local publications=0;local fired={}
local pressed=false
local strobeAt=0
local lastPPU=0
local function feed()
 local p=mode=='title' and ((polls<4 or polls>=7) and 8 or 0) or (pressed and 1 or 0)
 emu.setInput({a=(p&1)~=0,b=false,select=false,start=(p&8)~=0,up=false,down=false,left=false,right=false},0)
end
emu.addEventCallback(feed,emu.eventType.inputPolled)
hook('write',0x2001,0x2001,function(_,v)
 mask=v;if v==0 and mode=='title' and scene==1 then mode='blank';feed() end
 if v==10 then scene=1;mode='title';polls=0;feed()
 elseif v==30 then scene=2;mode='play';feed() end
end)
hook('write',0x2000,0x2000,function(_,v)
 if mode=='play' and (v&128)~=0 and not showAt then
  showAt=now();showFrame=fr();emu.log(('SHOW %d,%d'):format(showAt,showFrame))
 end
end)
-- Time of the same intended physical press, measured from last initial PPU write.
-- Controller is held through at least the first 3 samples. Do not feed scheduled
-- ordinal values, let each real falling strobe decide whether press was observed.
hook('exec',0x8000,0xfff9,function()
 if showAt and not pressAt and now()>=showAt+8000 then
  pressAt=now();pressed=true;feed()
  local s=st();emu.log(('EDGE %d,%d,%d,%d'):format(pressAt-showAt,fr(),s['ppu.scanline'],s['ppu.cycle']))
 end
end)
hook('write',0x4016,0x4016,function(_,v)
 if mode=='play' and showAt then
  if v==1 then bits=0;count=0
  else strobeAt=now();currentSample=currentSample+1;emu.log(('STROBE %d,%d,%d'):format(currentSample,strobeAt-showAt,fr())) end
 end
end)
hook('read',0x4016,0x4016,function(_,v)
 if mode=='play' and showAt then bits=bits|((v&1)<<count);count=count+1 end
end)
hook('write',0x387,0x387,function(_,v)
 if mode=='title' and mask~=0 then polls=polls+1
 elseif mode=='play' and showAt then assert(count==8 and bits==v,'sample bits');lastSample=v;emu.log(('SAMPLE %d,%d,%d'):format(currentSample,v,now()-showAt)) end
end)
hook('exec',TICKPC,TICKPC,function()
 if mode=='play' and showAt then updates=updates+1;assert(lastSample==rd(0x324));emu.log(('TICK %d,%d,%d,%d'):format(updates,rd(0x324),rd(0x374),now()-showAt)) end
end)
hook('exec',TICKPC+3,TICKPC+3,function()
 if mode=='play' and showAt then fired[updates]=rd(0x373)&1;emu.log(('EVENT %d,%d,%d'):format(updates,fired[updates],now()-showAt)) end
end)
hook('write',0x2005,0x2007,function()
 if mode=='play' and showAt then lastPPU=now() end
end)
hook('write',0x386,0x386,function(_,v)
 if mode=='play' and showAt and v==0 then
  publications=publications+1
  emu.log(('PUB %d,%d,%d,%d,%d'):format(publications,fr()-showFrame,lastPPU-showAt,fired[publications] or -1,rd(0x36c)))
  if publications==3 then emu.log('PASS auxiliary physical input') end
 end
end)
