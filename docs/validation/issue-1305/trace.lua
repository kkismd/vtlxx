-- Natural runs use only 1P input. Peak/right are explicitly injected fixtures.
local M,E=emu.memType,L.entry
local function eq(a,b,msg) assert(a==b,('%s: got %s expected %s'):format(msg,tostring(a),tostring(b))) end
local function hook(t,a,b,f) emu.addMemoryCallback(f,emu.callbackType[t],a,b,emu.cpuType.nes,M.nesMemory) end
local function at(a,f) hook('exec',a,a,f) end
local function rd(a) return emu.read(a,M.nesMemory) end
local function st() return emu.getState() end
local function cyc() return st()['cpu.cycleCount'] end
local function frame() return st()['ppu.frameCount'] end
local function stored(i) return rd(0x300+i)+256*rd(0x400+i) end
local function assigned(i,v)
 emu.write(0x300+i,v%256,M.nesMemory);emu.write(0x400+i,v//256,M.nesMemory)
end
local function storage(w) for i,v in pairs(w) do eq(stored(i),v,'storage '..i) end end
local game,tick,staticCount,polls,pad=0,0,0,0,8
local kind='reset';local terminal,frozen=nil,nil
local done=false;local series=seq
local nmi,clear=0,-10
local active,dma,mask=false,0,0
local oldState,oldCamera,oldNMI=nil,nil,0
local wait,waitAt,last,lastF=0,nil,nil,nil
local blankAt,blankF=nil,nil
local stack,hw,shots,pulses,restarts,initializations=0,0,0,0,0,0
local effectExpected={};local effectCount=0
local staticReady=false
local pictureName
local titles={{36,35,37,28,0,32,35,29,26},{40,35,36,28,0,43,44,28,35,29},{40,35,36,28,0,41,42,28,29}}
local prompt={38,29,28,26,26,0,26,39,35,29,39}
local function staticNT(which,score)
 local img={}
 local function put(a,p) for i,t in ipairs(p) do img[a+i-1]=t end end
 put(0x14b,titles[which+1]);put(0x24a,prompt)
 if which~=0 then
  put(0x1ca,{26,43,41,29,28,0})
  for i=0,4 do img[0x1d0+i]=16+(score//10^(4-i))%10 end
 end
 return img
end
local function image(which,c)
 local img=which=='play' and {} or staticNT(which,stored(20))
 if which=='play' then
  local l=math.max(0,math.min(14,c//16-7))
  for a=0,2047 do
   local b=a%1024;local col=(a//1024)*16+(b%32)//2
   img[a]=b<896 and 1+tonumber(rows[1+b//64]:sub(1+l+(col-l)%32,1+l+(col-l)%32)) or 0
  end
 end
 for i=0,2047 do eq(emu.read(i,M.nesNametableRam),img[i] or 0,'CIRAM '..i) end
 for i=0,31 do eq(emu.read(0x3f00+i,M.nesPpuMemory),({15,1,33,48})[1+i%4],'palette') end
end
local function oam(w,c,onlyReal)
 for i=0,63 do
  local y,t,a,x=255,255,255,255
  if w and i<13 then
   local j=i<5 and i or i-5
   local wx=w[(i<5 and 1 or 32)+j];local state=w[(i<5 and 8 or 40)+j]
   if state>=256 and wx>=c and wx-c<256 then
    x=wx-c;y=(w[(i<5 and 48 or 56)+j]-1)%256;a=0
    t=i>=5 and 15 or state%256+(i==0 and 3 or i==1 and 7 or 11)
   end
  elseif w and i<20 then
   y=223;a=0;x=({16,24,32,40,48,80,104})[i-12]
   if i<=17 then t=16+(w[20]//10^(17-i))%10
   elseif i==18 then t=16;for j=10,12 do if w[j]>=256 then t=t+1 end end
   else t=({29,32,34})[1+w[23]] end
  end
  for k,v in ipairs({y,t,a,x}) do
   local n=4*i+k-1;if not onlyReal then eq(rd(512+n),v,'shadow OAM '..n) end
   eq(emu.read(n,M.nesSpriteRam),v&(k==3 and 0xe3 or 255),'OAM '..n)
  end
 end
end
local function scroll(c)
 local s=st()
 eq(s['ppu.tmpVideoRamAddr'],1024*(c//256)+(c%256)//8,'nametable/scroll')
 eq(s['ppu.xScroll'],c%8,'fine X');eq(s['ppu.writeToggle'],false,'latch')
 eq(s['ppu.control.verticalWrite'],false,'increment');eq(s['ppu.control.nmiOnVerticalBlank'],true,'NMI')
end
local function margin()
 local s=st();local y=s['ppu.scanline'];assert(y>=241 and y<=260,'not in VBlank')
 return ((261-y)*341+1-s['ppu.cycle'])//3
end
local names={'a','b','select','start','up','down','left','right'}
emu.addEventCallback(function()
 local v={};for i,k in ipairs(names) do v[k]=(pad&(1<<(i-1)))~=0 end
 emu.setInput(v,0)
end,emu.eventType.inputPolled)
at(E.notify,function()
 nmi=nmi+1
 if mode=='hold' and game==1 and tick==1 and active and not done then
  eq(stored(64),oldCamera,'old camera during delayed publish');scroll(oldCamera)
  image('play',oldCamera);oam(oldState,oldCamera,true);oldNMI=oldNMI+1
 end
end)
hook('write',0x610,0x610,function(_,v) if v==0 then clear=nmi end end)
hook('write',0x2001,0x2001,function(_,v)
 if mask~=v and (mask~=0 or v~=0) then eq(nmi,clear+1,'stale NMI at PPUMASK');margin() end
 mask=v;if v==0 then active=false;blankAt=cyc();blankF=frame() end
end)
local writes=0
at(E.clearnts,function() writes=0 end)
hook('read',0x2007,0x2007,function() error('unexpected PPUDATA read') end)
hook('write',0x2007,0x2007,function(_,v)
 if mask==0 then
  writes=writes+1
  local a=st()['ppu.videoRamAddr']
  if writes<=2048 then eq(a,0x1fff+writes,'clear order');eq(v,0,'clear byte')
  elseif writes<=2080 then eq(a,0x3eff+writes-2048,'clear order');eq(v,({15,1,33,48})[1+(writes-2049)%4],'palette byte')
  elseif kind=='static' then
   local which=staticCount==2 and terminal or 0
   local expected=staticNT(which,stored(20));local ordered={}
   for x in pairs(expected) do ordered[#ordered+1]=x end;table.sort(ordered)
   eq(a,0x2000+ordered[writes-2080],'static write address');eq(v,expected[a-0x2000],'static write byte')
  end
 else margin();assert(kind=='play','static PPUDATA outside blank') end
end)
hook('write',0x2000,0x2000,function(_,v) if nmi>0 then assert((v&128)~=0,'disabled NMI') end end)
hook('write',0x4014,0x4014,function(_,v) eq(v,2,'DMA page');eq(clear+1,nmi,'stale DMA');margin();dma=dma+1 end)
at(E.apuinit,function() initializations=initializations+1;eq(initializations,1,'repeated apuinit') end)
hook('write',0x4015,0x4015,function(_,v) pulses=v end)
hook('write',0x4006,0x4007,function(a,v)
 if kind=='reset' then return end
 eq(kind,'play','Pulse 2 retrigger outside play')
 effectCount=effectCount+1;eq(a,0x4005+effectCount,'effect register');eq(v,effectExpected[effectCount],'effect value')
 if a==0x4007 then shots=shots+1 end
end)
at(E.restart,function() restarts=restarts+1;eq(restarts,game,'restart count') end)
hook('write',0x100,0x1ff,function(a) if initializations>0 then hw=math.max(hw,512-a) end end)
hook('write',L.depth,L.depth,function(_,v) stack=math.max(stack,v) end)
local pictures={}
emu.addEventCallback(function()
 if not pictureName or not active then return end
 local name=pictureName;pictureName=nil;if pictures[name] then return end;pictures[name]=true
 local rle={};local prev=-1;local n=0
 local isStatic=name=='title' or name=='clear' or name=='over'
 local which=name=='title' and 0 or name=='clear' and 1 or 2
 local staticImage=isStatic and staticNT(which,stored(20)) or nil
 local c=stored(64)
 local tiles={}
 for i=0,44 do for j=0,15 do tiles[16*i+j]=emu.read(16*i+j,M.nesChrRom) end end
 local sprites={}
 for i=0,19 do sprites[i]={emu.read(4*i,M.nesSpriteRam)+1,emu.read(4*i+3,M.nesSpriteRam),emu.read(4*i+1,M.nesSpriteRam)} end
 local function color(id,x,y)
  local a=16*id+y%8;local shift=7-x%8
  return ((tiles[a]>>shift)&1)+2*((tiles[a+8]>>shift)&1)
 end
 for y=0,239 do for x=0,255 do
  local v=emu.getPixel(x,y)&0xffffff;local index
  if isStatic then index=color(staticImage[32*(y//8)+x//8] or 0,x,y)
  else
   local wx=x+c;local t=y<224 and 1+tonumber(rows[1+y//16]:sub(wx//16+1,wx//16+1)) or 0
   index=color(t,wx,y);local selected=0
   for i=0,19 do
    local sy,sx=sprites[i][1],sprites[i][2]
    if y>=sy and y<sy+8 then
     selected=selected+1;if selected>8 then break end
     if x>=sx and x<sx+8 then
      local v=color(sprites[i][3],x-sx,y-sy)
      if v~=0 then index=v;break end
     end
    end
   end
  end
  eq(v,({0,0x002a88,0x64b0ff,0xfffeff})[1+index],name..' CHR pixel')
  if v==prev then n=n+1 else
   if n>0 then rle[#rle+1]=('%d:%06x,'):format(n,prev) end
   n=1;prev=v
  end
 end end
 rle[#rle+1]=('%d:%06x,'):format(n,prev);emu.log('PIX '..name..' '..table.concat(rle))
end,emu.eventType.endFrame)
at(E.text,function()
 if done then return end
 kind='static';staticCount=staticCount+1;staticReady=false
 assert(staticCount<=3,'unrequested static transition')
 if staticCount==3 then eq(polls,7,'result Start release/press') end
 polls=0
 if staticCount==2 then
  eq(tick,#series-1,'terminal update');storage(series[#series].state)
  terminal=stored(23);assert(terminal~=0,'premature result');frozen=series[#series].state
 end
end)
at(E.getstart,function()
 if done or staticReady then return end
 staticReady=true
 local which=staticCount==2 and terminal or 0
 eq(mask,10,'static mask');eq(pulses,which==0 and 0 or 2,'static Pulse enable')
 scroll(0);image(which,0);oam(nil,0);eq(dma,1,'single static DMA');dma=0
 eq(writes,2080+(which==0 and 9 or which==1 and 21 or 20)+11,'clear/text write count');active=true
 local name=which==0 and 'title' or which==1 and 'clear' or 'over'
 emu.log(('SCENE %s blank %d cycles %d frames'):format(name,cyc()-blankAt,frame()-blankF))
 pictureName=name;pad=8
end)
local buttons,reads,sampleNmi=0,0,-1
hook('read',0x4016,0x4016,function() reads=reads+1 end)
hook('write',0x4016,0x4016,function(_,v) if v==1 then buttons=buttons+1 end end)
at(E.sample,function()
 if done then return end
 assert(active,'pad sampled during blank');buttons=0;reads=0
 assert(nmi>sampleNmi,'two samples in one NMI');sampleNmi=nmi
 if kind=='static' then polls=polls+1;if frozen then storage(frozen) end end
end)
local returnTo={}
for _,v in ipairs(L.returns) do
 local t=rd(v-2)+256*rd(v-1)
 if t==E.sample or t==E.fresh or t==E.commit then returnTo[v]=t end
end
for site,target in pairs(returnTo) do at(site,function()
 if done then return end
 if target==E.sample then
  eq(reads,8,'8 reads');eq(buttons,1,'one pad strobe')
  if kind=='static' then
   if polls<3 then pad=8 elseif polls==3 then pad=247
   elseif polls==4 or polls==5 then pad=0
   elseif polls>=6 then pad=staticCount==1 and seq[1].pad or staticCount==3 and replay[1].pad or 8 end
  end
 elseif target==E.fresh then
  eq(nmi,clear+1,'fresh return');if waitAt then wait=cyc()-waitAt;waitAt=nil end
 else
  local w=series[tick+1].state;storage(w);eq(effectCount,#effectExpected,'effect write count')
  local c=math.max(0,math.min(480,w[1]-124));local l=math.max(0,math.min(14,c//16-7))
  eq(stored(64),c,'committed camera');eq(stored(65),l,'committed L')
  eq(stored(66),c,'candidate camera');eq(stored(67),l,'candidate L')
  scroll(c);image('play',c);oam(w,c);eq(mask,30,'play mask');eq(pulses,3,'play Pulse enable')
  eq(dma,1,'single play DMA');dma=0;local residual=margin()
  if tick==0 then
   eq(stored(68),0,'initial dirty');eq(writes,2048+32+1920,'clear/resident writes');active=true
   emu.log(('SCENE play%d blank %d cycles %d frames'):format(game,cyc()-blankAt,frame()-blankF))
   pictureName=game==1 and 'play' or 'replay'
  else
   local interval=frame()-lastF;local wall=cyc()-last
   emu.log(('ROW %d,%d,%d,%d,%d,%d,%d,%d,%d'):format(game,tick,c,l,interval,wall,wait,wall-wait,residual))
   if mode=='hold' then assert(oldNMI>=7 and interval>=7,'missing six-NMI hold');emu.log('HOLD old display NMIs '..oldNMI)
   elseif mode~='peak' and mode~='right' then eq(interval,1,'natural one-frame gate') end
  end
  last=cyc();lastF=frame();oldState=w;oldCamera=c
  if (game==2 and tick==#series-1) or ((mode=='peak' or mode=='hold') and tick==1) then
   done=true;emu.log(('RESOURCES value-depth=%d hardware-depth=%d triggers=%d'):format(stack,hw,shots));emu.log('G4C_COMPLETE')
  end
 end
end) end
at(E.play,function()
 if done then return end
 eq(polls,7,'Start release/press');game=game+1;series=game==1 and seq or replay
 kind='play';tick=0;frozen=nil;pad=series[2].pad;effectExpected={};effectCount=0
end)
at(E.tick,function()
 if done then return end
 tick=tick+1;assert(active)
 if game==1 and (mode=='peak' or mode=='hold') and tick==1 then for i,v in pairs(series[2].before) do assigned(i,v) end end
end)
at(E.game,function()
 if done then return end
 eq(rd(L.spbase+30),series[tick+1].pad,'game pad');pad=series[tick+2] and series[tick+2].pad or 8
end)
at(E.effect,function()
 if done then return end
 storage(series[tick+1].state);effectExpected={};effectCount=0
 local event=stored(24)
 for _,e in ipairs({{16,192,72},{32,80,72},{8,160,56},{4,128,56},{1,64,40},{2,96,40}}) do
  if event&e[1]~=0 then effectExpected={e[2],e[3]};break end
 end
end)
at(E.project,function()
 if mode=='right' and game==1 and tick==0 then for i,v in pairs(seq[1].state) do assigned(i,v) end end
end)
at(E.fresh,function()
 if done then return end
 if kind=='play' then waitAt=cyc() end
end)
