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
local sample_on,sample_off,sample_last,sample_dot,sample_line,sample_frame=0,0,0,0,0,0
local snapshot,ready_time,jstart=0,0,0
local on,off,r8,dot,scan,sframe=0,0,0,0,0,0
local physical=nil;local sampledBits=0;local edge,accepted=0,0;local onf,onl,ond,offf,offl,offd=0,0,0,0,0,0;local ef,el,ed,ff,fl,fd=0,0,0,0,0,0;local tickin,tickout,cleared,notified=0,0,0,0
local natural,second={},{}
-- Additional observations, for the C1 shipping image. All timestamps
-- CPU cycles in Mesen; hooks are bus callbacks (write) or before instruction (exec).
local camT,camCost,gameOpen,inGameNmi,consumedPad=0,0,false,0,0
local lastPPU,ppuFrame,priorPPU,priorFrame,headroom,blankStart=0,0,0,0,0,nil
local prevInput,ioLine,ioDot,firstShow=0,0,0,false
local function bench_jsr()
 if scene==5 and n>=#replaypads then gameOpen=false;return end -- no seventh replay sample in scope
 tickin=now();gameOpen=true;inGameNmi=0;camCost=0;consumedPad=rd(0x324);prevInput=rd(0x374)
 eq(consumedPad,(scene==2 and pads or replaypads)[n+1],'pad actually consumed')
end
local function bench_rts() if not gameOpen then return end;tickout=now();gameOpen=false;assert(camCost>0 and inGameNmi==0,'interrupted or missing camera') end
hook('exec',cameracall,cameracall,function() if gameOpen then camT=now() end end)
hook('exec',cameracall+3,cameracall+3,function() if gameOpen then camCost=now()-camT end end)
hook('exec',0x8120,0x8120,function() if gameOpen then inGameNmi=inGameNmi+1 end end)
hook('write',0x2000,0x2007,function(a)
 if firstShow and a==0x2000 then
  priorPPU=now();priorFrame=frame();firstShow=false;local q=emu.getState();emu.log(("SHOW %d,%d,%d,%d,%d"):format(scene,now(),frame(),q["ppu.scanline"],q["ppu.cycle"]))
 end
 if mask~=0 and pending then
  local s=emu.getState();local y,d=s['ppu.scanline'],s['ppu.cycle']
  assert(y>=241 and y<=260,'deadline PPU write outside VBlank')
  ioLine,ioDot=y,d;lastPPU=now();ppuFrame=frame();headroom=((261-y)*341+1-d)//3
 end
end)
local function bench_blank() blankStart=now() end
local function bench_show(s)
 if blankStart then emu.log(('BLANK %d,%d'):format(s,now()-blankStart)) end
 firstShow=true -- next $2000 write enables NMI: last screen-init PPU write, not a normal update.
end
local function bench_row()
 local wall=lastPPU-priorPPU;local f=ppuFrame-priorFrame
 emu.log(('OBS %d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d'):format(
  scene,n,consumedPad,last[1],oldwin,f,wall,cost-camCost,cost,camCost,fore,
  lastPPU-nstart,now()-nstart+6,headroom,inGameNmi,prevInput,ppuFrame,ioLine,ioDot,sample_on,sample_off,sample_last,sample_dot,sample_line,sample_frame,snapshot,ready_time,sample_last-sample_on,snapshot-sample_last,ready_time-jstart,ef,el,ed,ff,fl,fd,tickin,tickout,cleared,notified,nstart,lastPPU,now()+6))
 priorPPU=lastPPU;priorFrame=ppuFrame
end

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
 for i=0,31 do eq(emu.read(0x3f00+i,M.nesPpuMemory),({15,1,33,48})[1+i%4],'palette') end
end
local function input()
 if real() then
  local list=scene==2 and pads or replaypads
  return list[math.min(#list,n+(pending and 2 or 1))]
 end
 if polls<3 then return 8 elseif polls==3 then return 247 elseif polls<6 then return 0 else return scene==1 and startseed or scene==4 and 137 or 8 end
end
emu.addEventCallback(function()
 local p=input();if mask==0 and (scene==1 or scene==4) then p=(scene==1 and pads or replaypads)[1] end;local d={};for i,k in ipairs(names) do d[k]=(p&(1<<(i-1)))~=0 end
 physical=p;emu.setInput(d,0)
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
hook('write',0x4016,0x4016,function(_,v) assert(not inside,'wrong strobe owner');if v==1 then assert(not pending and rd(0x386)==0,'unconsumed publication at poll');on=now();local z=emu.getState();onf=frame();onl=z['ppu.scanline'];ond=z['ppu.cycle'];bits=0;sampledBits=0;strobes={} else off=now();local z=emu.getState();offf=frame();offl=z['ppu.scanline'];offd=z['ppu.cycle'];eq(physical,input(),'physical pad at falling strobe') end;strobes[#strobes+1]=v end)
hook('read',0x4016,0x4016,function(_,v) assert(not inside,'wrong read owner');sampledBits=sampledBits|((v&1)<<bits);bits=bits+1;if bits==8 then r8=now();local z=emu.getState();dot=z['ppu.cycle'];scan=z['ppu.scanline'];sframe=frame() end end)
hook('write',0x387,0x387,function(_,v)
 if mask~=0 then
  assert(not inside,"NMI sample");eq(bits,8,'serial reads');eq(table.concat(strobes,','),'1,0','strobe sequence')
  eq(v,sampledBits,'serial bits');eq(v,physical,'actual sampled value');eq(v,input(),'sampled input');edge=edge+1;lastpad=v;polls=polls+1
 end
end)
hook('write',1,1,function(_,v) if inside and v==1 then notified=now() end end)
hook('exec',0x8120,0x8120,function() nstart=now();inside=true;pulse=0 end)
hook('exec',0x814e,0x814e,function()
 if finished then return end
 eq(pulse,2,'periodic controls per NMI');soundClock=(soundClock+1)%256
 if consumed then
  bench_row()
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
 else eq(a,0x4003,'channel length');eq(v,0,'pulse length');eq(mask,0,'length during blank');assert(blankWrites>=4000,'pulse before play is prepared') end
end)
local channel=nil
hook('write',0x4015,0x4015,function(_,v) assert(not inside);channel=v end)
hook('exec',tickpc-9,tickpc-9,function() jstart=now() end)
hook('exec',tickpc-6,tickpc-6,function() if not finished and not (scene==5 and n>=#replaypads) then eq(edge,accepted+1,'extra/missing sample per tick');accepted=edge end;ef=onf;el=onl;ed=ond;ff=offf;fl=offl;fd=offd;begin=now();snapshot=begin;sample_on=on;sample_off=off;sample_last=r8;sample_dot=dot;sample_line=scan;sample_frame=sframe;activeTick=true;events={} end)
hook('exec',tickpc,tickpc,function() jsr=now();bench_jsr() end)
hook('exec',tickpc+3,tickpc+3,function() cost=now()-jsr;bench_rts() end)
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
  ready_time=now();fore=now()-begin;activeTick=false;pending=true;effect_ok(records()[n+2][5])
 else
  cleared=now();assert(pending and inside,'consumed without ready')
  n=n+1;tot=tot+1;last=records()[n+1];assert(last,'extra tick')
  state(last,'game state');local window=view(last[1],last[2],true)
  eq(writes,oldwin==window and 0 or 60,'stripe size');eq(dma,1,'DMA per publication')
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
  assert(inside and pending,'unpublished PPU')
  local z=emu.getState();local y,d=z['ppu.scanline'],z['ppu.cycle'];assert(y>=241 and y<=260,'outside VBlank')
  margin=math.min(margin,((261-y)*341+1-d)//3);lastio=now()
  if a==0x2007 then writes=writes+1 end
 end
end)
hook('write',0x2000,0x2000,function(_,v) enabled=(v&128)~=0 end)
hook('write',0x2001,0x2001,function(_,v)
 if finished then return end
 if v==0 then
  if mask~=0 then
   assert(not inside and not pending,'blank during publication')
   local z=emu.getState();assert(z['ppu.scanline']>=241 and z['ppu.scanline']<=260,'blank outside VBlank')
   if real() then eq(n,#rec-1,'final game tick');assert(pictures.final,'last play frame hidden')
   else assert(polls>=7 and lastpad==(scene==1 and startseed or scene==4 and 137 or 8),'Start release/press') end
   lastBlank=now();bench_blank();blankWrites=0;blankDma=0
  end
 else
  assert(mask==0 and not enabled and blankDma==1,'before scene complete')
  assert(blankWrites>=2048,'full nametable initialization')
  bench_show(scene+1);scene=scene+1;polls=0;accepted=edge;n=0;oldwin=0;lastFrame=nil
  eq(v,real() and 30 or 10,'scene mask')
  eq(channel,real() and 3 or scene==3 and 2 or 0,'channel enable for scene')
  if scene==1 then
   for a,b in pairs({[0x4000]=176,[0x4001]=8,[0x4002]=239,[0x4004]=90,[0x4005]=8,[0x4006]=64}) do eq(initAPU[a],b,'audio initialization') end
  end
  palette();local z=emu.getState()
  eq(z['ppu.xScroll'],0,'scene scroll');eq(z['ppu.writeToggle'],false,'scene latch')
  eq(z['ppu.tmpVideoRamAddr'],0,'scene coarse scroll')
  if real() then
   last=records()[1];state(last,'initial state');view(0,last[2],true)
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
 elseif real() and (n==0 or n==1) then
  local tag=(scene==2 and 'start' or 'restart')..tostring(n)
  local ok,why=true,pixels(last[1],last[2],true,nil)
  emu.log(('INITIAL %d,%d,%d,%s,%s'):format(scene,n,frame(),tostring(ok),tostring(why)))
  if ok then picture(tag) end
  if n==1 and scene==2 and term==2 then picture('play') end
 elseif scene==2 and (n==1 or n==377 or n==#rec-1) then
  pixels(last[1],last[2],true,nil)
  if n==#rec-1 then picture('final') elseif n==(term==1 and 377 or 1) then picture('play') end
 elseif scene==5 and n==6 then
  pixels(last[1],last[2],true,nil);picture('replay')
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
