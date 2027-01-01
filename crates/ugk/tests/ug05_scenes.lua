-- References, pad sequences and camera ledger are supplied by the external runner.
local scene,n,polls,shown,tot = 0,0,0,0,0
local mask,enabled,inside,pending,consumed = 0,false,false,false,false
local term=mode=='win' and 1 or 2
local score=term==1 and 300 or 0
local last,oldwin,swap,events = nil,0,0,{}
local bits,strobes,pulse,lastpad=0,{},0,8
local dma,writes,nstart,lastio=0,0,0,0
local cost,fore,jsr,begin=0,0,0,0
local lastFrame,lastBlank,blankDma,blankWrites,blankCycles=nil,0,0,0,{}
local margin,minSP=9999,255
local activeTick,finished=false,false
local raw_hook=hook
hook=function(t,a,b,f) raw_hook(t,a,b,function(...) if not finished then return f(...) end end) end
local natural,second={},{}
local physical,sampled=0,0
local sampleCount,consumedCount=0,0
local firstFrameComplete=false
local pictures={}
local initAPU={}
local soundClock=0
local function real() return scene==2 or scene==5 end
local function records() return scene==5 and again or rec end
local function state(r,name)
 for _,b in ipairs({{0x306,r[3]},{0x348,r[4]}}) do
  for i=0,#b[2]//2-1 do eq(rd(b[1]+i),hex(b[2],i),name..' '..i) end
 end
end
local function static_tiles()
 local t={}
 local function place(a,s) for j,v in ipairs(s) do t[a+j-1]=v end end
 place(0x14b,scene==3 and words[term==1 and 3 or 2] or words[1])
 place(0x24a,words[5])
 if scene==3 then
  place(0x1ca,words[4])
  for j=0,4 do t[0x1d0+j]=16+(score//10^(4-j))%10 end
 end
 return t
end
local function static_bus()
 local tiles=static_tiles()
 for i=0,2047 do eq(emu.read(i,M.nesNametableRam),tiles[i] or 0,'static CIRAM '..i) end
 for i=0,255 do
  eq(rd(512+i),255,'static shadow '..i)
  eq(emu.read(i,M.nesSpriteRam),i%4==2 and 0xe3 or 255,'static OAM')
 end
end
local function palette()
 for i=0,31 do eq(emu.read(0x3f00+i,M.nesPpuMemory),real() and i==5 and 15 or ({15,1,33,48})[1+i%4],'palette') end
end
local function input()
 if real() then
  local list=scene==2 and pads or replaypads
  return list[math.min(#list,n+(pending and 2 or 1))]
 end
 if polls<4 then return 8 elseif polls<6 then return 0 else return scene==1 and startseed or scene==4 and restartseed or 8 end
end
emu.addEventCallback(function()
 local p=input()
 -- During the blanked setup, stabilize the next physical controller state.
 -- The first foreground sample may now occur before any new inputPolled event.
 if mask==0 and (scene==1 or scene==4) then p=(scene==1 and pads or replaypads)[1] end
 physical=p;local d={};for i,k in ipairs(names) do d[k]=(p&(1<<(i-1)))~=0 end
 emu.setInput(d,0)
end,emu.eventType.inputPolled)
local function picture(name)
 if pictures[name] then return end
 local buf=emu.getScreenBuffer();local idx={[0]=0,[0x002a88]=1,[0x64b0ff]=2,[0xfffeff]=3}
 local tiles=not real() and static_tiles()
 local packed={};local prev=-1;local len=0
 for i=0,61439 do
  local v=buf[i+1]&0xffffff;local id=idx[v];assert(id,'unexpected RGB')
  if tiles then
   local x,y=i%256,i//256;local a=16*(tiles[y//8*32+x//8] or 0)+y%8;local b=7-x%8
   eq(id,((chr[a]>>b)&1)+2*((chr[a+8]>>b)&1),'static pixel '..i)
  end
  if prev~=id then if len>0 then packed[#packed+1]=prev..':'..len end;prev=id;len=0 end
  len=len+1
 end
 packed[#packed+1]=prev..':'..len
 emu.log('PIC '..name..' '..table.concat(packed,';'));pictures[name]=true
end
hook('write',0x4016,0x4016,function(_,v)
 assert(not inside,'NMI strobe')
 if v==1 then
  assert(not pending and rd(0x386)==0,'unconsumed publication at poll')
  bits=0;strobes={};sampled=0
 end
 strobes[#strobes+1]=v
end)
hook('read',0x4016,0x4016,function(_,v)
 assert(not inside,'NMI pad read');sampled=sampled|((v&1)<<bits);bits=bits+1
end)
hook('write',0x387,0x387,function(_,v)
 if mask~=0 then
  assert(not inside,'NMI sample');eq(bits,8,'serial reads');eq(table.concat(strobes,','),'1,0','strobe sequence')
  eq(v,sampled,'serial bits');eq(v,physical,'physical pad');eq(v,input(),'sampled input')
  lastpad=v;polls=polls+1;sampleCount=sampleCount+1
 end
end)
hook('exec',0x8120,0x8120,function() nstart=now();inside=true;pulse=0 end)
hook('exec',0x814e,0x814e,function()
 if finished then return end
 eq(pulse,2,'periodic controls per NMI');soundClock=(soundClock+1)%256
 if consumed then
  local int=lastFrame and frame()-lastFrame or 1;eq(int,1,'natural interval')
  lastFrame=frame();local dest=scene==5 and second or natural
  dest[#dest+1]={cost,fore,lastio-nstart,now()-nstart+6,int};consumed=false
 end
 inside=false
end)
hook('write',0x4000,0x4007,function(a,v)
 if finished then return end
 if inside then
  if a==0x4002 then eq(v,(soundClock&16)|0xef,'pulse periodic timer');eq(pulse,0,'pulse order')
  else eq(a,0x4000,'NMI pulse register');eq(v,((soundClock&8)~8)|0xb0,'periodic envelope');eq(pulse,1,'pulse order') end
  pulse=pulse+1
 elseif scene==0 then initAPU[a]=v
 elseif a==0x4006 or a==0x4007 then
  assert(real() and activeTick,'effect outside tick');events[#events+1]={a,v}
 else eq(a,0x4003,'channel length');eq(v,0,'pulse length');eq(mask,0,'length during blank');assert(blankWrites==3960,'pulse before play is prepared') end
end)
local channel=nil
hook('write',0x4015,0x4015,function(_,v) assert(not inside);channel=v end)
hook('exec',tickpc-9,tickpc-9,function() begin=now() end)
hook('exec',tickpc-6,tickpc-6,function()
 if not (scene==5 and n>=#replaypads) then
  eq(sampleCount,consumedCount+1,'extra/missing sample per tick');consumedCount=sampleCount
 end
 activeTick=true;events={}
end)
hook('exec',tickpc,tickpc,function()
 if n<#records()-1 then eq(rd(0x324),(scene==2 and pads or replaypads)[n+1],'pad actually consumed') end
 jsr=now()
end)
hook('exec',tickpc+3,tickpc+3,function() cost=now()-jsr end)
local function effect_ok(e)
 for _,v in ipairs({{16,192,72},{32,80,72},{8,160,56},{4,128,56},{1,64,40},{2,96,40}}) do
  if (e&v[1])~=0 then
   eq(#events,2,'effect pair count')
   eq(events[1][1],0x4006,'effect low register');eq(events[1][2],v[2],'effect priority')
   eq(events[2][1],0x4007,'effect high register');eq(events[2][2],v[3],'effect duration')
   return
  end
 end
 eq(#events,0,'spurious effect')
end
hook('write',0x386,0x386,function(_,v)
 if finished or mask==0 then return end
 if scene==5 and n>=#replaypads then return end
 if v==1 then
  assert(real() and activeTick and not pending and not inside,'incorrect ready')
  fore=now()-begin;activeTick=false;pending=true;effect_ok(records()[n+2][5])
 else
  assert(pending and inside,'consumed without ready')
  n=n+1;tot=tot+1;last=records()[n+1];assert(last,'extra tick')
  state(last,'game state');local window=view(last[1],last[2],true,last[6])
  eq(writes,(oldwin==window and 0 or 56)+((last[5]&52)~=0 and 7 or 0),'stripe size');eq(dma,1,'DMA per publication')
  if window~=oldwin then swap=swap+1 end;oldwin=window
  writes=0;dma=0;pending=false;consumed=true
 end
end)
hook('write',0x4014,0x4014,function(_,v)
 eq(v,2,'DMA page')
 if mask==0 then assert(not enabled,'DMA before ownership');blankDma=blankDma+1
 else assert(inside and pending,'unpublished DMA');dma=dma+1 end
end)
hook('write',0x2005,0x2007,function(a)
 if mask==0 then
  assert(not enabled,'foreground PPU without ownership')
  if a==0x2007 then blankWrites=blankWrites+1 end
 else
  assert(inside,'foreground PPU while enabled');if a==0x2007 then assert(pending,'unpublished PPU') end
  local z=emu.getState();local y,d=z['ppu.scanline'],z['ppu.cycle'];if y==15 then assert(a==0x2005 and d<257,'invalid split');return end;assert(y>=241 and y<=260,'outside VBlank')
  margin=math.min(margin,((261-y)*341+1-d)//3);lastio=now()
  if a==0x2007 then writes=writes+1 end
 end
end)
hook('write',0x2000,0x2000,function(_,v)
 enabled=(v&128)~=0
 if real() and mask~=0 and not inside and enabled and n==0 then lastFrame=frame() end
end)
hook('write',0x2001,0x2001,function(_,v)
 if finished then return end
 if v==0 then
  if mask~=0 then
   if real() then assert(pictures.final,'last play frame hidden') end
   assert(inside and not pending,'blank during publication')
   local z=emu.getState();assert(z['ppu.scanline']>=241 and z['ppu.scanline']<=260,'blank outside VBlank')
   if real() then eq(n,#rec-1,'final game tick');assert(pictures.final,'last play frame hidden')
   else assert(polls>=7 and lastpad==(scene==1 and startseed or scene==4 and restartseed or 8),'Start release/press') end
   lastBlank=now();blankWrites=0;blankDma=0
  end
 else
  assert(mask==0 and not enabled and blankDma==1,'before scene complete')
  assert(blankWrites>=2048,'full nametable initialization')
  scene=scene+1;polls=0;n=0;oldwin=0;lastFrame=nil;consumedCount=sampleCount;firstFrameComplete=false
  eq(v,real() and 30 or 10,'scene mask')
  eq(channel,real() and 3 or scene==3 and 2 or 0,'channel enable for scene')
  if scene==1 then
   for a,b in pairs({[0x4000]=176,[0x4001]=8,[0x4002]=239,[0x4004]=90,[0x4005]=8,[0x4006]=64}) do eq(initAPU[a],b,'audio initialization') end
  end
  palette();local z=emu.getState()
  eq(z['ppu.xScroll'],0,'scene scroll');eq(z['ppu.writeToggle'],false,'scene latch')
  eq(z['ppu.tmpVideoRamAddr'],0,'scene coarse scroll')
  if real() then
   last=records()[1];state(last,'initial state');view(0,last[2],true,last[6])
  else static_bus();if scene>=3 then state(rec[#rec],'frozen game') end end
  blankCycles[#blankCycles+1]=now()-lastBlank
 end
 mask=v
end)
hook('write',0x100,0x1ff,function(a) minSP=math.min(minSP,a-257) end)
emu.addEventCallback(function()
 if finished or mask==0 then return end
 if not real() then
  if scene>=3 then state(rec[#rec],'frozen game') end
  static_bus();picture(scene==1 and 'title' or scene==4 and 'returned' or term==1 and 'clear' or 'over')
 elseif n==0 or n==1 then
  pixels(last[1],last[2],true,last[6])
  if n==0 then firstFrameComplete=true else assert(firstFrameComplete,'initial play frame hidden') end
  picture((scene==2 and 'start' or 'restart')..n)
  if n==1 and scene==2 and term==2 then picture('play') end
 elseif scene==2 and (n==377 or n==#rec-1) then
  pixels(last[1],last[2],true,last[6])
  if n==#rec-1 then picture('final') elseif n==(term==1 and 377 or 1) then picture('play') end
 elseif scene==5 and n==6 then
  pixels(last[1],last[2],true,last[6]);picture('replay')
  eq(swap,term==1 and (forcedRight and 13 or 12) or 0,'natural stripe exchanges')
  local stats={}
  for _,series in ipairs({natural,second}) do
   for col=1,4 do
    local all={};for _,v in ipairs(series) do all[#all+1]=v[col] end;table.sort(all)
    stats[#stats+1]=('%d/%d/%d'):format(all[1],all[1+#all//2],all[#all])
   end
  end
  assert(margin>=0,'VBlank deadline');finished=true
  emu.log(('PASS %s: %d+6 ticks; %d transfers; VBlank margin %d, SP %02x, blank cycles %s; game/foreground/NMI-lastPPU/NMI-RTI (min/median/max) %s'):format(mode,#natural,swap,margin,minSP,table.concat(blankCycles,','),table.concat(stats,' ')))
 end
end,emu.eventType.endFrame)
