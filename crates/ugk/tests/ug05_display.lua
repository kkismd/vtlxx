local lastH=initialHud
local n=0;local pending=false;local enabled=false;local inNmi=false
local held,delay=0,0
local history={};local pictured={};local lastOam=nil;local lastC=0
local writes,swaps,dmas,lastL=0,0,0,0
local nstart,lastio,boot,initdma=0,0,0,0
local prevF,gameCost,fore,tickstart=nil,0,0,0
local minBlank,minSP=99999,255
local consumed=nil;local foregroundStart=0;local serialReads,serialValue,strobe,samples=0,0,0,0
emu.addEventCallback(function()
 local pad=(pads and pads[math.min(#pads,n+(pending and 2 or 1))]) or 0
 local v={}; for i,k in ipairs(names) do v[k]=(pad & (1<<(i-1)))~=0 end
 emu.setInput(v,0)
end,emu.eventType.inputPolled)
local valid
hook('exec',0x8120,0x8120,function() nstart=now();inNmi=true end)
hook('exec',0x814e,0x814e,function()
 if consumed then
  valid(records[n]);pending=false
  local z=emu.getState()
  local int=prevF and frame()-prevF or 1; prevF=frame()
  if natural then eq(int,1,'natural interval') end
  if natural then
   history[#history+1]={gameCost,fore,fore-gameCost,lastio-nstart,now()-nstart+6,int}
  else
   history[#history+1]={lastio-nstart,now()-nstart+6,int}
  end
  consumed=nil
 elseif delay==1 then
  eq(writes,0,'held VRAM');eq(dmas,0,'held DMA')
  view(lastC,lastOam,false,lastH);held=held+1
 end
 inNmi=false
end)
-- sample_pad owns the controller in the foreground. Sweep never samples:
-- its camera/payload comes from the fixture, not a hardware button.
hook('write',0x4016,0x4016,function(_,v)
 assert(not inNmi and natural and enabled,'controller owner')
 if v==1 then
  assert(strobe==0 and not pending,'premature foreground sample')
  serialReads=0;serialValue=0;strobe=1
 else
  assert(v==0 and strobe==1,'controller strobe order');strobe=2
 end
end)
hook('read',0x4016,0x4016,function(_,v)
 assert(not inNmi and natural and strobe==2,'controller read owner')
 assert(serialReads<8,'excess serial read')
 serialValue=serialValue|((v&1)<<serialReads);serialReads=serialReads+1
end)
hook('write',0x387,0x387,function(_,v)
 if enabled then
  assert(not inNmi and natural and strobe==2,'wrong owner')
  eq(serialReads,8,'serial reads')
  eq(v,serialValue,'pad bit order')
  eq(v,pads[math.min(#pads,n+1)],'pad bit order')
  strobe=0;samples=samples+1
 end
end)
hook('write',0x2000,0x2000,function(_,v)
 if not enabled and v==128 then
  boot=now();enabled=true;eq(initdma,1,'startup DMA')
  for i=0,31 do eq(emu.read(0x3f00+i,M.nesPpuMemory),i==5 and 15 or ({15,1,33,48})[1+i%4],'palette') end
  lastOam=initial;view(0,initial,true,initialHud);writes=0
 end
end)
hook('write',0x2005,0x2007,function(a)
 if not enabled then return end
 assert(inNmi,'foreground PPU write');if a==0x2007 then assert(pending,'unpublished PPU write') end
 local z=emu.getState();local y,d=z['ppu.scanline'],z['ppu.cycle']
 if y==15 then assert(a==0x2005 and d<257,'invalid split');return end
 assert(y>=241 and y<=260,'outside VBlank')
 lastio=now();minBlank=math.min(minBlank,((261-y)*341+1-d)//3)
 if a==0x2007 then writes=writes+1 end
end)
hook('write',0x4014,0x4014,function(_,v)
 eq(v,2,'DMA page')
 if not enabled then initdma=initdma+1;return end
 assert(inNmi and pending,'unpublished DMA');dmas=dmas+1
end)
hook('write',0x100,0x1ff,function(a) minSP=math.min(minSP,a-256-1) end)
if natural then
 hook('exec',tickpc-6,tickpc-6,function()
  foregroundStart=now();eq(samples,n+1,'one game sample per update')
 end)
 hook('exec',tickpc,tickpc,function() tickstart=now() end)
 hook('exec',tickpc+3,tickpc+3,function() gameCost=now()-tickstart end)
end
valid=function(r)
 local c=r[1];local o=r[2]
 if natural then
  for _,b in ipairs({{0x306,r[4]},{0x348,r[5]}}) do
   for i=0,#b[2]//2-1 do eq(rd(b[1]+i),hex(b[2],i),'game state '..i) end
  end
 end
 local l=view(c,o,true,r[3])
 local z=emu.getState();eq(z['ppu.tmpVideoRamAddr'],1024*(c//256)+(c%256)//8,'nametable/coarse scroll');eq(z['ppu.xScroll'],c%8,'fine scroll')
 eq(rd(0x388),l,'committed window');eq(rd(0x38a),c%256,'scroll payload')
 eq(writes,(l==lastL and 0 or 56)+((not natural or (r[6]&52)~=0) and 7 or 0),'column writes');eq(dmas,1,'exactly one DMA')
 if l~=lastL then swaps=swaps+1 end
 lastH=r[3];lastL=l;lastC=c;lastOam=o;dmas=0;writes=0
end
hook('write',0x386,0x386,function(_,v)
 if not enabled then return end
 if v==1 then
  assert(not pending and not inNmi,'payload overwrite')
  assert(delay~=1,'premature publication')
  pending=true;fore=now()-foregroundStart
 else
  assert(pending and inNmi,'consume without ready');n=n+1
  assert(records[n],'extra publication');consumed=n
 end
end)
-- The frame which has just been drawn used the last committed payload.
emu.addEventCallback(function()
 if not enabled or not lastOam then return end
 if selected[n] and not pictured[n] then
  pixels(lastC,lastOam,true,lastH);pictured[n]=true
 end
 if delay==1 then pixels(lastC,lastOam,true,lastH) end
end,emu.eventType.endFrame)
if marker then hook('write',marker,marker,function(_,v)
 if v==1 then assert(not pending);delay=1;held=0
 elseif v==2 then delay=0;eq(held,6,'retained NMIs') end
end) end
local reported=false
emu.addEventCallback(function()
 if reported or n~=#records or #history<n then return end
 reported=true
 eq(n,#records,'completed publications')
 for i in pairs(selected) do assert(pictured[i],'missing screen '..i) end
 if natural then eq(samples,n,'one sample per update including initial seed')
 else eq(samples,0,'sweep uses no controller');eq(swaps,28,'sweep exchanges');eq(held,6,'held NMIs') end
 local out={}
 for k=1,#history[1] do
  local a={};for _,r in ipairs(history) do a[#a+1]=r[k] end;table.sort(a)
  out[#out+1]=('%d/%d/%d'):format(a[1],a[1+#a//2],a[#a])
 end
 emu.log(('PASS %s %d publications, %d swaps, %d margin, min SP %02X, boot %d cycles, min/upper-median/max (natural: game, foreground, non-game; both: NMI last PPU, full NMI incl RTI, frames): %s'):format(label,n,swaps,minBlank,minSP,boot,table.concat(out,' ')))
end,emu.eventType.endFrame)
