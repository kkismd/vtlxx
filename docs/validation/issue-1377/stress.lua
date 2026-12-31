-- Peak and right-NT: official scene ROM, #1305 input and initial state. No ROM mutation.
local phase,polls,pending,finished=0,0,false,false
local inside,mask= false,0
local start,gameStart,projectStart,projectEnd,gameCycles,fg=0,0,0,0,0,0
local nmiStart,lastIO,lastVBlank,lastF,initialIO,initialF=0,0,0,0,0,0
local tickStartFrame,lastPreTickNmiFrame,lastPreTickNmi=0,0,0
local injectCount,calib,fgNmi,nmiDuringFG=0,0,0,0
local artificialPrev,previousPixels=false,false
local replayN,replayPending=0,false
local replayLast=0
local resultPixels,overPixels,titlePixels=false,false,false
local callStart,callFg=0,0
local function staticTiles(which)
 local t={}
 local function put(a,p) for j,v in ipairs(p) do t[a+j-1]=v end end
 put(0x14b,which=='over' and {40,35,36,28,0,41,42,28,29} or {36,35,37,28,0,32,35,29,26})
 put(0x24a,{38,29,28,26,26,0,26,39,35,29,39})
 if which=='over' then put(0x1ca,{26,43,41,29,28,0,16,16,16,16,16}) end
 return t
end
local function palette()
 for i=0,31 do eq(emu.read(0x3f00+i,M.nesPpuMemory),({15,1,33,48})[1+i%4],'palette') end
end
local function staticView(which,screen)
 palette()
 local tiles=staticTiles(which)
 for i=0,2047 do eq(emu.read(i,M.nesNametableRam),tiles[i] or 0,'static CIRAM') end
 for i=0,255 do
  eq(rd(512+i),255,'static shadow')
  eq(emu.read(i,M.nesSpriteRam),i%4==2 and 0xe3 or 255,'static OAM')
 end
 if screen then
  local b=emu.getScreenBuffer()
  for i=0,61439 do
   local x,y=i%256,i//256;local a=16*(tiles[y//8*32+x//8] or 0)+y%8;local sh=7-x%8
   local index=((chr[a]>>sh)&1)+2*((chr[a+8]>>sh)&1)
   eq(b[1+i]&0xffffff,rgb[1+index],'static pixel')
  end
 end
end
local function playView(r)
 local win=view(r[1],r[2],true);palette()
 eq(rd(0x388),win,'committed window');eq(rd(0x389),win,'candidate window')
 return win
end
local serialReads,readyIO,readyMargin,readyFrame=0,0,0,0
local dma,writes=0,0
local function state(r,name,inject)
 for _,b in ipairs({{0x306,r[3]},{0x348,r[4]}}) do
  for i=0,#b[2]//2-1 do
   local v=hex(b[2],i)
   if inject then emu.write(b[1]+i,v,M.nesMemory) else eq(rd(b[1]+i),v,name..' '..i) end
  end
 end
end
local function input()
 if phase==2 then return 128 end
 if phase==5 then return replaypads[math.min(6,replayN+(replayPending and 2 or 1))] end
 if polls<4 then return 8 elseif polls<6 then return 0 else return phase==1 and 136 or phase==4 and 137 or 8 end
end
emu.addEventCallback(function()
 local p=input();if mask==0 and (phase==1 or phase==4) then p=phase==1 and 128 or replaypads[1] end;local d={}
 for i,k in ipairs(names) do d[k]=(p&(1<<(i-1)))~=0 end
 emu.setInput(d,0)
end,emu.eventType.inputPolled)
hook('exec',0x8120,0x8120,function()
 if finished then return end
 nmiStart=now();inside=true;serialReads=0
end)
hook('write',0x4016,0x4016,function(_,v) if not finished and v==1 then serialReads=0;assert(not inside,'owner') end end)
hook('read',0x4016,0x4016,function() if not finished then serialReads=serialReads+1 end end)
hook('write',0x387,0x387,function(_,v)
 if finished or mask==0 then return end;assert(not inside,'owner');
 eq(serialReads,8,'controller bits');eq(v,input(),'sampled input');polls=polls+1
end)
hook('exec',0x814e,0x814e,function()
 if finished then return end
 inside=false
 if injectCount==0 then lastPreTickNmiFrame=frame();lastPreTickNmi=nmiStart end
 if start>0 and fg==0 then fgNmi=fgNmi+now()-nmiStart+6+7 end
 if false then
  eq(dma,1,'setup DMA');eq(writes,0,'setup stripe')
  playView(injected);initialIO=lastIO;initialF=lastF
  dma=0;writes=0
 elseif pending then
  pending=false
  eq(dma,1,'DMA');eq(writes,mode=='peak' and 60 or 0,'paired column count');state(result,'peak result',false)
  local window=playView(result);eq(window,mode=='peak' and 1 or 14,'window')
  eq(nmiDuringFG,0,'no interrupt overlap in these measured fixtures')
  local nmiRti=now()-nmiStart+6
  local wall=readyIO-initialIO
  local interval=readyFrame-initialF
  local row={ mode,1,128,result[1],window,interval,wall,gameCycles-(projectEnd-projectStart),gameCycles,projectEnd-projectStart,fg,readyIO-nmiStart,nmiRti,readyMargin,nmiDuringFG,readyFrame-tickStartFrame,readyIO-start,readyFrame-lastPreTickNmiFrame,readyIO-lastPreTickNmi,callFg }
  emu.log('ROW '..table.concat(row,','))
  lastF=frame();calib=1
 end
end)
hook('write',0x2001,0x2001,function(_,v)
 if finished then return end
 if v~=0 then
  phase=phase+1;polls=0
  if mode=='right' and (phase==3 or phase==4) then
   assert(resultPixels,'terminal screen was not rendered');state(result,'frozen terminal state',false);staticView(phase==3 and 'over' or 'title',false)
  elseif phase==5 then state(replayRows[1],'restart seed',false);playView(replayRows[1]) end
  if phase==2 then state(initial,'initial state',false);playView(initial) end
 end
 mask=v
end)
local function ppuIO()
 local s=emu.getState();lastIO=now();lastF=frame()
 local y,d=s['ppu.scanline'],s['ppu.cycle']
 assert(y>=241 and y<=260,'deadline')
 lastVBlank=((261-y)*341+1-d)//3
end
hook('write',0x2000,0x2000,function(a,v)
 if finished then return end
 if mask==30 and phase==2 then
  ppuIO()
  if not inside and injectCount==0 and v==128 then
   initialIO=lastIO;initialF=lastF
   if false then
    -- The production bootstrap always renders camera=0. Construct the exact
    -- right-hand precondition externally. Only differing physical CIRAM
    -- columns and the shadow OAM/renderer payload are supplied by the fixture;
    -- the next actual NMI publishes via the unmodified product DMA/scroll.
    for i=0,2047 do
     local p=i%1024;local slot=i//1024*16+(p%32)//2;local wx=14+(slot-14)%32
     local want=p<896 and 1+tonumber(rows[1+p//64]:sub(wx+1,wx+1)) or 0
     if emu.read(i,M.nesNametableRam)~=want then emu.write(i,want,M.nesNametableRam) end
    end
    for i=0,255 do emu.write(512+i,hex(injected[2],i),M.nesMemory) end
    state(injected,'right initial',true)
    local payload={ [0x388]=14,[0x389]=14,[0x38a]=224,[0x38b]=129,[0x38c]=0,[0x386]=1 }
    for addr,v in pairs(payload) do emu.write(addr,v,M.nesMemory) end
    artificialPrev=true
   end
  end
 end
end)
hook('write',0x2005,0x2007,function(a)
 if not finished and mask==30 and inside then ppuIO();if a==0x2007 then writes=writes+1 end end
end)
hook('write',0x4014,0x4014,function(_,v)
 if not finished and inside and mask==30 then eq(v,2,'DMA page');ppuIO();dma=dma+1 end
end)
-- Controlled right-side starting state. Populate physical nametables/OAM/scroll during
-- the actual completed show's VBlank; no 'setup NMI' or waiting in either product.
-- Mesen API writes alter mapped data outside emulated instruction time.
hook('exec',exit_show,exit_show,function()
 if phase==2 and injectCount==0 and mode=='right' then
  -- Same instruction immediately after the completed show (before A0's extra wait)
  -- on *both* candidates; inject no gameplay changes here for the peak case.
  eq(frame(),initialF,'common setup before any intervening NMI')
  for i=0,2047 do local p=i%1024;local slot=i//1024*16+(p%32)//2;local wx=14+(slot-14)%32
   local want=p<896 and 1+tonumber(rows[1+p//64]:sub(wx+1,wx+1)) or 0
   if emu.read(i,M.nesNametableRam)~=want then emu.write(i,want,M.nesNametableRam) end
  end
  for i=0,255 do local b=hex(injected[2],i);emu.write(512+i,b,M.nesInternalRam);emu.write(i,b&(i%4==2 and 0xe3 or 255),M.nesSpriteRam) end
  state(injected,'right injected',true)
  for a,b in pairs({[0x388]=14,[0x389]=14,[0x38a]=224,[0x38b]=129,[0x38c]=0}) do emu.write(a,b,M.nesInternalRam) end
  emu.read(0x2002,M.nesMemory)
  emu.write(0x2000,129,M.nesMemory);emu.write(0x2005,224,M.nesMemory);emu.write(0x2005,0,M.nesMemory)
  artificialPrev=true;playView(injected)
 end
end)
hook('exec',tickpc-9,tickpc-9,function() if injectCount==0 then callStart=now();if mode=='peak' then state(initial,'before first sample',false);state(injected,'inject',true) end end end)
hook('exec',tickpc-6,tickpc-6,function()
 if finished or injectCount>0 then return end
 if mode=='peak' then state(injected,'peak seeded before strobe',false)
 else state(injected,'right precondition',false);playView(injected) end
 eq(rd(0x387),128,'buttons before game');injectCount=1;start=now();tickStartFrame=frame()
end)
hook('exec',tickpc,tickpc,function()
 if finished or injectCount~=1 or gameStart~=0 then return end
 eq(rd(0x324),128,'consumed pad');gameStart=now()
end)
hook('exec',projpc,projpc,function() if injectCount==1 and projectStart==0 then projectStart=now() end end)
hook('exec',projpc+3,projpc+3,function() if injectCount==1 and projectEnd==0 then projectEnd=now() end end)
hook('exec',tickpc+3,tickpc+3,function()
 if finished or gameCycles~=0 then return end
 gameCycles=now()-gameStart
end)
hook('write',0x386,0x386,function(_,v)
 if finished then return end
 if phase==5 then
  if v==1 then replayPending=true
  elseif inside and replayPending then
   replayPending=false;replayN=replayN+1
   if replayN<=6 then
    local r=replayRows[1+replayN];state(r,'replay state',false)
    playView(r);if replayLast~=0 then eq(frame()-replayLast,1,'replay intervals') end
    replayLast=frame()
   end
  end
  return
 end
 if injectCount~=1 then return end
 if v==1 and fg==0 then callFg=now()-callStart;fg=now()-start; nmiDuringFG=fgNmi
 elseif v==0 and inside and calib==0 then
  readyIO=lastIO;readyMargin=lastVBlank;readyFrame=lastF;pending=true
 end
end)
emu.addEventCallback(function()
 if finished then return end
 if mode=='right' and phase>=3 then
  if phase==3 and not overPixels then staticView('over',true);overPixels=true
  elseif phase==4 and not titlePixels then staticView('title',true);titlePixels=true
  elseif phase==5 and replayN==6 then
   local r=replayRows[7];emu.log('replay pixels');pixels(r[1],r[2],true,nil)
   assert(previousPixels and resultPixels and overPixels and titlePixels,'missing scene')
   finished=true;emu.log('RIGHT_SCENES_PASS: right display, terminal update, result, title, 6 replay ticks')
   emu.log('STRESS_PASS')
  end
  return
 end
 if mode=='right' and artificialPrev and not previousPixels and calib==0 then
  emu.log('right initial pixels: frame '..frame());pixels(injected[1],injected[2],true,nil);previousPixels=true
 end
 if calib~=1 or resultPixels then return end
  -- Pixels from a whole displayed frame after the injected update.
 emu.log('result pixels');pixels(result[1],result[2],true,nil)
 resultPixels=true
 if mode=='peak' then finished=true;emu.log('STRESS_PASS') end
end,emu.eventType.endFrame)
