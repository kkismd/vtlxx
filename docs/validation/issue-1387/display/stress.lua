-- Same fixture as saved #1305 peak/#1377 C1; only the changed display geometry is rederived.
local phase,polls,inside,enabled=0,0,false,false
local serialReads,mask=0,0
local nmiStart,initialIO,initialF,lastIO,lastF,margin=0,0,0,0,0,99999
local callStart,start,gameStart,projectStart,projectEnd,gameCycles,fg=0,0,0,0,0,0,0
local firstTick,sampleNmi,nmiDuringFG=0,0,0
local pending,done,observedEnd=false,false,false
local dma,writes,split=0,0,{}
local pubNmi,readyIO,readyFrame,ring=0,0,0,0
local out=assert(io.open(tracefile,'w'))
local function log(k,a,v)
 local s=emu.getState()
 out:write(table.concat({k,frame(),now(),s['ppu.scanline'],s['ppu.cycle'],a,v},','),'\n');out:flush()
end
local function state(r,inject)
 for _,b in ipairs({{0x306,r[4]},{0x348,r[5]}}) do
  for i=0,#b[2]//2-1 do
   local v=hex(b[2],i)
   if inject then emu.write(b[1]+i,v,M.nesInternalRam)
   else eq(rd(b[1]+i),v,'state '..(b[1]+i)) end
  end
 end
end
local function pad()
 if phase==2 then return 128 end
 if polls<4 then return 8 elseif polls<6 then return 0 else return 136 end
end
emu.addEventCallback(function()
 local p=pad(); if mask==0 and phase==1 then p=128 end; local d={}
 for i,k in ipairs(names) do d[k]=(p&(1<<(i-1)))~=0 end
 emu.setInput(d,0)
end,emu.eventType.inputPolled)
hook('write',0x2001,0x2001,function(_,v)
 if done then return end
 if v~=0 then phase=phase+1;polls=0 end
 mask=v
end)
hook('write',0x4016,0x4016,function(_,v)
 if done then return end
 if v==1 then serialReads=0;assert(not inside,'controller owner') end
end)
hook('read',0x4016,0x4016,function()
 if not done then serialReads=serialReads+1 end
end)
hook('write',0x387,0x387,function(_,v)
 if done or mask==0 then return end
 eq(serialReads,8,'serial read count');eq(v,pad(),'consumed pad');polls=polls+1
end)
hook('exec',0x8120,0x8120,function()
 if done then return end
 inside=true;nmiStart=now();dma=0;writes=0;split={};margin=99999
 if enabled then log('N',0x8120,0) end
end)
hook('exec',0x814e,0x814e,function()
 if done then return end
 if callStart>0 and fg==0 then sampleNmi=sampleNmi+now()-nmiStart+6+7 end
 if pending then
  pending=false;eq(dma,1,'exactly one DMA');eq(writes,56,'paired stripe count')
  eq(table.concat(split,','),'8192,8197,8197','split sequence')
  state(result,false);ring=view(result[1],result[2],result[3],true);eq(ring,1,'window')
  local rti=now()-nmiStart+6
  readyIO=lastIO;readyFrame=lastF
  local row={'peak',1,128,result[1],ring,readyFrame-initialF,readyIO-initialIO,gameCycles-projectEnd+projectStart,gameCycles,projectEnd-projectStart,fg,readyIO-nmiStart,rti,margin,nmiDuringFG,readyFrame-firstTick,readyIO-start,now()-callStart,fg+start-callStart}
  emu.log('ROW '..table.concat(row,','))
  observedEnd=true
 end
 inside=false
 if enabled then log('I',0x814e,0) end
end)
hook('write',0x2000,0x2007,function(a,v)
 if done or phase~=2 then return end
 local s=emu.getState()
 if not inside and a==0x2000 and v==128 and not enabled then
  enabled=true;initialIO=now();initialF=frame()
  assert(mask==30);state(initial,false);view(0,initial[2],initial[3],true)
  log('SHOW',a,v)
 elseif inside and enabled then
  log('W',a,v)
  if s['ppu.scanline']>=241 and s['ppu.scanline']<=260 then
   lastIO=now();lastF=frame();margin=math.min(margin,((261-s['ppu.scanline'])*341+1-s['ppu.cycle'])//3)
   if a==0x2007 then writes=writes+1 end
  else
   eq(s['ppu.scanline'],15,'raster wait line')
   assert(s['ppu.cycle']<257,'late raster')
   split[#split+1]=a
  end
 end
end)
hook('read',0x2002,0x2002,function(a,v) if enabled and inside and not done then log('R',a,v) end end)
hook('write',0x4014,0x4014,function(a,v)
 if enabled and inside and not done then eq(v,2,'DMA page');dma=dma+1;log('DMA',a,v) end
end)
hook('exec',tickpc-9,tickpc-9,function()
 if callStart==0 then
  assert(enabled and phase==2);callStart=now()
  eq(frame(),initialF,'same-show, no extra NMI')
  state(initial,false);state(injected,true)
 end
end)
hook('exec',tickpc-6,tickpc-6,function()
 if start==0 then
  state(injected,false);eq(rd(0x387),128,'buttons before game')
  start=now();firstTick=frame()
 end
end)
hook('exec',tickpc,tickpc,function()
 if gameStart==0 then eq(rd(0x324),128,'pad input');gameStart=now() end
end)
hook('exec',projpc,projpc,function() if projectStart==0 then projectStart=now() end end)
hook('exec',projpc+3,projpc+3,function() if projectEnd==0 then projectEnd=now() end end)
hook('exec',tickpc+3,tickpc+3,function() if gameCycles==0 then gameCycles=now()-gameStart end end)
hook('write',0x386,0x386,function(_,v)
 if not enabled or done then return end
 log('READY',0x386,v)
 if v==1 and fg==0 then
  fg=now()-start;nmiDuringFG=sampleNmi
 elseif v==0 and inside and not observedEnd then
  pending=true
  -- Capture the publication's VBlank last I/O again after fixed scroll has completed.
  readyIO=lastIO;readyFrame=lastF
 end
end)
-- We need last VBlank IO timestamp, not active split. The actual instruction after
-- clearing ready may still perform fixed HUD scroll restore. Resolve it at RTI,
-- hence update publication metrics there before final ROW is emitted.
emu.addEventCallback(function()
 if done or not observedEnd then return end
 local n=pixels(result[1],result[2],result[3],true,snaps..'/peak.rgb')
 eq(n,61440,'full peak pixels')
 emu.log('STRESS_PASS')
 done=true
end,emu.eventType.endFrame)
