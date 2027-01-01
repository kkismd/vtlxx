-- Prep stops the foreground in its real wait loop by overriding only its ready
-- read. The NMI always reads physical ready. All injections stop at EPOCH.
local scene,polls,playPolls,setup,epoch,finished=0,0,0,false,false,false
local inside,nmis,pubs,ticks,mask=false,0,0,0,0
local start,gs,ge,ps,pe,readyT,writes,dmas,split=0,0,0,0,0,0,0,0,{}
local nt,lastIO,margin,nmiFG,hold,rti=0,0,0,0,0,0
local pubNmi,pubF,pubLast,pubRTI,pubMargin,pubSplit,pubEpochF
local epochT,epochF,sampleF,measuredPolls,measuredTicks=0,0,0,0,0
local releaseNmi=0
local function stamp() local s=emu.getState();return frame()..':'..s['ppu.scanline']..':'..s['ppu.cycle'] end
local function ckstate(r,put)
 for _,b in ipairs({{0x306,r[4]},{0x348,r[5]}}) do
  for i=0,#b[2]//2-1 do local x=hex(b[2],i)
   if put then emu.write(b[1]+i,x,M.nesInternalRam) else eq(rd(b[1]+i),x,'model state '..(b[1]+i)) end
  end
 end
end
local function ckview(r,shadow)
 if cand then view(r[1],r[2],r[3],shadow) else view(r[1],r[2],shadow) end
end
local function ckpic(r)
 if cand then eq(pixels(r[1],r[2],r[3],true,nil),61440,'RGB pixels') else pixels(r[1],r[2],true,nil) end
end
local function inject()
 -- One uncontrolled game tick has completed normally; no game tick is allowed
 -- between this installation and the common visible epoch. Initialize the ring in
 -- zero simulated setup cycles; the stock NMI publishes actual OAM/camera.
 local r=before;local c=r[1];local l=math.max(0,math.min(14,c//16-7))
 ckstate(r,true)
 for i=0,2047 do
  local t=i%1024;local slot=i//1024*16+(t%32)//2;local wx=l+(slot-l)%32
  if t>=(cand and 64 or 0) and t<(cand and 960 or 896) then
   local y=(t-(cand and 64 or 0))//64
   emu.write(i,1+tonumber(rows[y+1]:sub(wx+1,wx+1)),M.nesNametableRam)
  end
 end
 for i=0,255 do emu.write(512+i,hex(r[2],i),M.nesInternalRam) end
 for a,b in pairs({[0x388]=l,[0x389]=l,[0x38a]=c%256,[0x38b]=128+c//256,[0x38c]=0}) do emu.write(a,b,M.nesInternalRam) end
 setup=true;emu.log('SETUP '..stamp()..' polls='..playPolls..' ticks='..ticks)
end
emu.addEventCallback(function()
 local p=scene==2 and 128 or polls<4 and 8 or polls<6 and 0 or 136
 if scene==1 and mask==0 then p=128 end
 local d={};for i,k in ipairs(names) do d[k]=(p&(1<<(i-1)))~=0 end;emu.setInput(d,0)
end,emu.eventType.inputPolled)
hook('write',0x2001,0x2001,function(_,v) mask=v;if v~=0 then scene=scene+1;polls=0 end end)
hook('write',0x387,0x387,function(_,v)
 if mask==0 or finished then return end
 polls=polls+1
 if scene==2 then playPolls=playPolls+1;eq(v,128,'actual play sample');if setup and not epoch then error('unwanted setup pad') end end
end)
hook('read',0x386,0x386,function()
 if setup and not epoch and not inside then return 1 end
end)
hook('exec',tickpc-9,tickpc-9,function()
 if epoch and not finished and start==0 then start=now();sampleF=frame();ckstate(before,false);eq(rd(0x386),0,'ready before sample') end
end)
hook('exec',tickpc,tickpc,function()
 if scene==2 and not finished then ticks=ticks+1;assert(not setup or epoch,'setup tick')
  if epoch and gs==0 then gs=now();eq(rd(0x324),128,'game input') end
 end
end)
hook('exec',projpc,projpc,function() if gs>0 and ps==0 then ps=now() end end)
hook('exec',projpc+3,projpc+3,function() if ps>0 and pe==0 then pe=now() end end)
hook('exec',tickpc+3,tickpc+3,function() if gs>0 and ge==0 then ge=now() end end)
hook('exec',0x8120,0x8120,function()
 inside=true;nt=now();dmas=0;writes=0;split={};lastIO=0
 if setup then nmis=nmis+1 end
 if epoch and start==0 then releaseNmi=releaseNmi+1 end
end)
hook('write',0x4014,0x4014,function() if inside then dmas=dmas+1 end end)
hook('write',0x2000,0x2007,function(a,v)
 if not setup or not inside or finished then return end
 local s=emu.getState();local y,d=s['ppu.scanline'],s['ppu.cycle']
 if y==15 then split[#split+1]={a,v,d};assert(cand and d<257)
 else assert(y>=241 and y<=260);lastIO=now();margin=((261-y)*341+1-d)//3
  if a==0x2007 then writes=writes+1 end
 end
end)
hook('write',0x386,0x386,function(_,v)
 if finished or scene~=2 then return end
 if v==1 and not inside then
  if not setup then inject() elseif epoch and readyT==0 then readyT=now();ckstate(after,false) end
 elseif v==0 and inside and setup then pubs=pubs+1;if epoch and not pubNmi then pubNmi=nmis end end
end)
hook('exec',0x814e,0x814e,function()
 if setup and not finished then
  if cand then eq(#split,3,'three live raster writes') end
  if epoch and start>0 and readyT==0 then nmiFG=nmiFG+now()-nt+13;hold=hold+1;eq(dmas,0,'lag did not DMA');eq(writes,0,'lag did not update HUD or ring');ckview(before,false) end
  if pubNmi==nmis and not pubF then
   eq(dmas,1,'measured DMA');ckview(after,true);ckstate(after,false)
   measuredPolls=playPolls-1;measuredTicks=ticks-1;eq(measuredPolls,1,'exact sample count');eq(measuredTicks,1,'exact tick count');pubF=frame();pubLast=lastIO;pubRTI=now()-nt+6;pubMargin=margin;pubSplit=cand and split[3][3] or -1
   assert(readyT>0 and lastIO>0);emu.log('PUB '..stamp()..' '..pubLast..' firstNmiOpcode='..nt)
  end
 end
 inside=false
end)
emu.addEventCallback(function()
 if not setup or finished or pubs==0 then return end
 if not epoch and frame()==60 then
  -- End-of-picture hardware event, *after* the actual current BG split; no
  -- scanline scheduling, input patching or pixel forgery. Compare both logs.
  ckview(before,true);ckpic(before);ckstate(before,false);eq(ticks,1,'prep game ticks');eq(playPolls,1,'prep samples')
  epochT=now();epochF=frame();epoch=true;emu.log('EPOCH '..stamp()..' cycle='..epochT..' prepNMI='..nmis..' pubs='..pubs)
 elseif epoch and pubF then
  ckpic(after);eq(pubs,2,'two publications total')
  local row={mode,epochF,pubF-epochF,pubLast-epochT,sampleF,pubF-sampleF,releaseNmi,gs-start,ge-gs-(pe-ps),ge-gs,pe-ps,readyT-start-nmiFG,nmiFG,hold,pubLast-nt,pubRTI,pubMargin,pubSplit,measuredTicks,measuredPolls,pubs}
  emu.log('DONE '..table.concat(row,','));finished=true
 elseif epoch and hold>0 then ckpic(before) end
end,emu.eventType.endFrame)
