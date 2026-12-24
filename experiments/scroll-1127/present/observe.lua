-- Actual CPU bus, packaged ROM PCs and real PPU state. No emulated inputs are patched.
local function st() return emu.getState() end
local function cyc() return st()['cpu.cycleCount'] end
local function pc(a,f) emu.addMemoryCallback(f,emu.callbackType.exec,a) end
local function hook(kind,a,b,f) emu.addMemoryCallback(f,emu.callbackType[kind],a,b,emu.cpuType.nes,M.nesMemory) end
local function vb(s) return s['ppu.scanline']>=241 and s['ppu.scanline']<=260 end
local en,enabledAt,started,tidle,success=nil,nil,false,false,false
local turn,x,k,l,n,c,kind,screen,part=0,0,0,0,0,nil,nil,nil,false
local nt0,at0,pal0,initDest=0,0,0,{}
local ix,dmac,clearN,stream=0,0,nil,{}
local function command(a,v) stream[#stream+1]={a,v} end
local function address(a) command(0x2006,a>>8);command(0x2006,a&255) end
local function expect(name)
 local show=name=='partial' and x or k
 stream={};ix=0;dmac=0
 command(0x2003,0);command(0x4014,2);command(0x2002,-1)
 if c then
  local m=c%16;local base=0x2000+0x400*(c%32//16)
  command(0x2000,0x84)
  for side=0,1 do
   if (side==0 and name~='finish') or (side==1 and name~='partial') then
    address(base+2*m+side);for y=0,29 do command(0x2007,tile(c,y,side)) end
   end
  end
  if name~='partial' then for r=0,7 do
   address(base+0x3c0+8*r+m//2);command(0x2007,attr(n,c%32//16,r,m//2))
  end end
 end
 command(0x2000,128+(show//256)%2);command(0x2005,show%256);command(0x2005,0)
 if name=='first' then command(0x2001,30) end
end
local function bus(a,v)
 ix=ix+1
 assert(stream[ix] and stream[ix][1]==a and stream[ix][2]==v,
        ('bus %s turn%d ix%d got %04X:%d'):format(tostring(kind),turn,ix,a,v))
end
-- Partition elapsed CPU walls into disjoint intervals. JSR into named routine is caller time;
-- its final RTS belongs to the callee. NMI pushes interrupt and restores the interrupted class.
local cat,last,origin,counts='driver',nil,nil,{}
local keys={'driver','camera','terrain','attrs','headers','e1','oam','wait','nmi','dma','transfer','commit','delay'}
local rows,minsp,maxdepth={},255,0
local periods,per,perStart={},{},nil
local remAtRTS,vbCost,markerRem
local initMin,initDepth,preps,prepSP,maxDrop=255,0,0,nil,0
local function switch(to,t)
 if not last then return end
 t=t or cyc();assert(t>=last,'time order '..cat..' -> '..to)
 counts[cat]=(counts[cat] or 0)+t-last
 if perStart then per[cat]=(per[cat] or 0)+t-last end
 cat=to;last=t
end
local function closePeriod(t)
 if not perStart then return end
 local total=0;local list={}
 for i,key in ipairs(keys) do list[i]=per[key] or 0;total=total+list[i] end
 assert(total==t-perStart)
 periods[#periods+1]=table.concat({#periods+1,turn,t-perStart,table.concat(list,',')},',')
 per={};perStart=t
end
local function finishrow(t)
 switch('driver',t)
 local total=0;local list={}
 for i,key in ipairs(keys) do list[i]=counts[key] or 0;total=total+list[i] end
 assert(total==t-origin and total>0 and counts.nmi and counts.dma and counts.wait and counts.transfer,'wall partition')
 rows[#rows+1]=table.concat({turn,kind,k,st()['ppu.frameCount'],total,table.concat(list,','),markerRem,remAtRTS,vbCost},',')
 counts={};origin=t
end
local names={'first','plain','whole','partial','finish'}
local nn,nbegin,edge,ntype,phase,retinfo,retCount=0,nil,nil,nil,nil,nil,0
local seenRet={}
local lateTicks,hold,firstEpoch=0,0,nil
local initStart,initEnd,resetAt,driverAt
pc(L.reset,function() resetAt=cyc() end)
pc(L.driver,function() driverAt=cyc() end)
pc(L.entry.init,function() initStart=cyc() end)
pc(L.stop.init-1,function() initEnd=cyc()+6 end)
pc(L.entry.turn,function()
 assert(not tidle and not part and not nbegin)
 if not started then started=true;last=cyc();firstEpoch=last;origin=last;perStart=last end
 turn=turn+1;assert(steps[turn] and rr('Y')==x and rr('L')==l,'owner/input count')
 assert(rr('W')==steps[turn]%65536,'actual step')
 k=clamp(x+steps[turn],0,768);n=left(k);c=nil
 if n~=l then c=n>l and n+31 or n end
end)
local function timed(proc,group,back)
 pc(L.entry[proc],function()
  if started and not tidle then switch(group) end
 end)
 pc(L.stop[proc]-1,function()
  if started and not tidle then switch(back,cyc()+6) end
 end)
end
timed('camera','camera','driver');timed('prepare','e1','camera')
for _,p in ipairs({'terrain','attrs','headers'}) do timed(p,p,'e1') end
pc(L.entry.prepare,function() if started then prepSP=st()['cpu.sp'];preps=preps+1;assert(rd(L.depth)==0) end end)
pc(L.stop.prepare-1,function() if started then assert(st()['cpu.sp']==prepSP and rd(L.depth)==0);prepSP=nil end end)
timed('sprite','oam','driver');timed('delay','delay','driver')
pc(L.entry.delay,function() assert(c and k~=x and left(x)~=n);stage(c,k);checknt(l);shadow(l);oam(x);hold=nn end)
pc(L.stop.delay-1,function() assert(nn-hold>=2 and rd(0x610)==1,'late old notification');lateTicks=nn-hold end)
pc(L.entry.commit,function() switch('commit');assert(kind~='partial' and rr('Y')==x and rr('L')==l);shadow(l) end)
pc(L.stop.commit-1,function()
 assert(rr('Y')==k and rr('L')==n);shadow(n);x=k;l=n
 finishrow(cyc()+6);kind=nil
end)
pc(L.entry.idle,function() switch('driver');closePeriod(last);perStart=nil;tidle=true;assert(turn==#steps and not kind and not part and x==(mode=='round' and 0 or 512)) end)
pc(L.stop.idle-1,function() error('finite idle returned') end)
local waiting=false
local d0,gotFlag,stSeen,opening=nil,false,0,0
for idx,name in ipairs(names) do
 pc(L.entry[name],function()
  assert(not nbegin and not waiting and rr('K')==k and rr('N')==n and rr('Y')==x and rr('L')==l)
  assert(rr('V')%256==32+k%64,'pending OAM X')
  local special=mode=='detail' and x==126 and k==128
  assert(name==(turn==1 and 'first' or c and (special and (part and 'finish' or 'partial') or 'whole') or 'plain'))
  if c then assert(rr('C')%256==c);stage(c,k) end
  kind=name;expect(name);shadow(l)
  for i=0,255 do assert(rd(0x200+i)==oamb(i,name=='partial' and x or k),'shadow OAM before wait') end
 end)
 pc(L.wait[idx],function() if not waiting then waiting=true;switch('wait') end end)
 pc(L.wait[idx]+9,function() assert(waiting and clearN==nn-1 and retCount==nn);waiting=false;switch('driver') end)
 pc(L.dma[idx],function() d0=cyc() end)
 pc(L.dma[idx]+6,function()
  assert(dmac==256 and d0);local t=cyc();local stall=t-d0-8;assert(stall==513 or stall==514)
  switch('dma',d0+4);switch('transfer',t-4);d0=nil
 end)
 pc(L.publish[idx]-2,function() switch('driver') end)
 pc(L.stop[name]-1,function()
  local s=st();remAtRTS=((261-s['ppu.scanline'])*341+1-s['ppu.cycle'])//3-6;vbCost=cyc()+6-edge;assert(remAtRTS>0 and vbCost>600)
 end)
 if name=='partial' then pc(L.stop[name]-1,function()
   assert(part and rr('Y')==126 and rr('L')==0);shadow(0);finishrow(cyc()+6)
 end) end
end
hook('write',0x610,0x610,function(_,v)
 if not en then return end
 if v==0 then assert(kind and not nbegin);clearN=nn
 else assert(v==1 and phase==3 and nbegin);phase=4 end
end)
pc(L.nmi,function()
 local s=st();nn=nn+1;assert(en and vb(s) and s['ppu.frameCount']==en+nn and not nbegin and not retinfo)
 edge=cyc()-7;nbegin=edge;ntype=cat;switch('nmi',edge);closePeriod(edge);phase=0
 local sp=s['cpu.sp'];local addr=rd(0x102+sp)+256*rd(0x103+sp)
 retinfo={addr,sp+3,s['cpu.a'],s['cpu.x'],s['cpu.y'],rd(0x101+sp)}
 if not seenRet[addr] then
  seenRet[addr]=true;pc(addr,function()
   if not retinfo or nbegin or retinfo[1]~=addr then return end
   local r=st();assert(r['cpu.sp']==retinfo[2] and r['cpu.a']==retinfo[3] and r['cpu.x']==retinfo[4]
    and r['cpu.y']==retinfo[5] and (r['cpu.ps']&207)==(retinfo[6]&207),'RTI restore')
   retinfo=nil;retCount=retCount+1
  end)
 end
 if ntype=='delay' then assert(screen==x);checknt(l);shadow(l);oam(x) end
end)
pc(L.rti,function() assert(nbegin and phase==4 and cyc()+6-nbegin==98);switch(ntype,cyc()+6);nbegin=nil end)
local function au(a,v)
 if not en then return end
 if a==0x4014 then assert(not nbegin);bus(a,v);return end
 assert(nbegin);phase=phase+1
 assert(a==({0x4002,0x4000,0x640})[phase] and v==({((nn-1)&16)|239,(((nn-1)&8)~8)|176,nn%256})[phase],'periodic register')
end
hook('write',0x4000,0x4017,au);hook('write',0x640,0x640,au)
hook('write',0x100,0x1ff,function(a) if prepSP and not nbegin then maxDrop=math.max(maxDrop,prepSP-(a-0x101)) end; if started then minsp=math.min(minsp,a-0x101) elseif initStart and not initEnd then initMin=math.min(initMin,a-0x101) end end)
hook('write',L.depth,L.depth,function(_,v) if prepSP then assert(v==0,'unexpected E1 stack use') end; if started then maxdepth=math.max(v,maxdepth) elseif initStart and not initEnd then initDepth=math.max(v,initDepth) end end)
local initAddr,half,inc=0,false,1
hook('read',0x2000,0x3fff,function(a,v)
 assert(a==0x2002 and not nbegin)
 if en then assert(vb(st()) and kind and dmac==256);bus(a,-1)
 else half=false;if initEnd then stSeen=stSeen+1;if stSeen>1 and (v&128)~=0 then gotFlag=true end;opening=v end end
end)
hook('write',0x2000,0x3fff,function(a,v)
 assert(not nbegin)
 if not en then
  if a==0x2000 and v==128 then
   assert(initEnd and nt0==1920 and at0==128 and pal0==32 and gotFlag and (opening&128)==0 and stSeen>=3)
   checknt(0);checkpal();shadow(0);mirrors(0)
   for i=0,255 do assert(rd(0x200+i)==255) end
   en=st()['ppu.frameCount'];enabledAt=cyc()
  elseif a==0x2000 then assert(v==0 or v==4);inc=v==0 and 1 or 32
  elseif a==0x2001 then assert(v==0)
  elseif a==0x2006 then if not half then initAddr=v*256 else initAddr=initAddr+v end;half=not half
  elseif a==0x2007 then
   local i=initAddr-0x2000
   assert(not half and not initDest[initAddr],'duplicate init destination');initDest[initAddr]=true
   if i>=0 and i<2048 then
    assert(v==image(0)[i]);if i%1024<960 then nt0=nt0+1 else at0=at0+1 end
   else assert(initAddr>=0x3f00 and initAddr<0x3f20 and v==pal[1+initAddr%16]);pal0=pal0+1 end
   initAddr=initAddr+inc
  else error('unexpected PPU init write') end
  return
 end
 assert(kind and not tidle)
 if a==0x2004 then
  local show=kind=='partial' and x or k
  assert(d0 and v==oamb(dmac,show) and dmac<256);dmac=dmac+1
 else assert(vb(st()) and clearN+1==nn,'PPU write outside fresh blank');bus(a,v) end
end)
hook('write',0x611,0x611,function(_,v)
 if not en then return end
 local s=st();assert(ix==#stream and vb(s) and dmac==256 and retCount==nn)
 local partial=kind=='partial';assert(v==(partial and 161 or 195))
 local sx=partial and x or k
 assert(s['ppu.tmpVideoRamAddr']==((sx//256%2)*1024+(sx%256)//8) and s['ppu.xScroll']==sx%8 and not s['ppu.writeToggle'],'t/fine/w')
 assert(not s['ppu.control.verticalWrite'] and s['ppu.control.nmiOnVerticalBlank']
   and s['ppu.mask.backgroundEnabled'] and s['ppu.mask.spritesEnabled'] and s['ppu.mask.backgroundMask'] and s['ppu.mask.spriteMask'])
 checknt(partial and l or n,partial);if not partial then mirrors(n) end;oam(sx);shadow(l);checkpal()
 assert(rr('Y')==x and rr('L')==l,'early publication')
 markerRem=((261-s['ppu.scanline'])*341+1-s['ppu.cycle'])//3
 assert(markerRem>9);screen=sx;part=partial
end)

