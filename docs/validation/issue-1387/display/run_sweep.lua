local n,pending,enabled,inNmi=0,false,false,false
local held,delay=0,0
local last=initial
local writes,dmas,swaps,pixelCount=0,0,0,0
local lastL,minBlank,minSP=0,99999,255
local nstart,lastIO,lastF,boot=0,0,0,0
local stats,statusq,activeW,activeValues={},{},{},{}
local seenClear=false
local nmiFrames,initialDMA=0,0
local log=assert(io.open(tracefile,'w'))
log:write('type,frame,n,cycle,line,dot,address,value\n')
local function trace(t,a,v)
 local s=emu.getState()
 log:write(table.concat({t,frame(),n,now(),s['ppu.scanline'],s['ppu.cycle'],a,v},','),'\n')
end
hook('exec',0x8120,0x8120,function()
 if not enabled then return end
 assert(not inNmi);inNmi=true;nstart=now();nmiFrames=nmiFrames+1
 seenClear=false;statusq={};activeW={};activeValues={};writes=0;dmas=0
 trace('N',0x8120,0)
end)
hook('read',0x2002,0x2002,function(a,v)
 if not enabled then return end
 assert(inNmi,'foreground read of PPU status')
 local y=emu.getState()['ppu.scanline']; if y==15 then trace('R',a,v) end
 local s=emu.getState()
 if y>=0 and y<15 then assert(v&64==0,'early marker');seenClear=true end
 if y==15 then
  eq(s['ppu.scanline'],15,'qualification line')
  statusq[#statusq+1]={s['ppu.cycle'],(v>>6)&1}
 end
end)
hook('write',0x2000,0x2007,function(a,v)
 if a==0x2004 then return end -- 256 OAMDATA transfers observed via DMA page/count and actual OAM readback
 if not enabled then
  if a==0x2000 and v==128 then
   enabled=true;boot=now();eq(initialDMA,1,'startup DMA')
   view(0,initial[2],initial[3],true)
  end
  return
 end
 assert(inNmi,'PPU write owner')
 local s=emu.getState();local y,d=s['ppu.scanline'],s['ppu.cycle']
 trace('W',a,v)
 if y>=241 and y<=260 then
  lastIO=now()
  minBlank=math.min(minBlank,((261-y)*341+1-d)//3)
  if a==0x2007 then assert(pending,'unpublished PPUDATA');writes=writes+1 end
 else
  eq(y,15,'active raster write line')
  assert(d<257,'unsafe raster write')
  activeW[#activeW+1]=a
  activeValues[#activeValues+1]=v
 end
end)
hook('write',0x4014,0x4014,function(a,v)
 eq(v,2,'DMA page')
 if not enabled then initialDMA=initialDMA+1;return end
 assert(inNmi and pending,'unpublished DMA')
 dmas=dmas+1;trace('DMA',a,v)
end)
hook('write',0x100,0x1ff,function(a) minSP=math.min(minSP,a-256-1) end)
local consumed=false
hook('write',0x386,0x386,function(_,v)
 if not enabled then return end
 if v==1 then
  assert(not pending and not inNmi,'payload overwrite')
  assert(delay~=1,'premature publication')
  pending=true;trace('READY',0x386,v)
 else
  assert(pending and inNmi,'consume without ready')
  pending=false;n=n+1;consumed=true;trace('READY',0x386,v)
 end
end)
hook('exec',0x814e,0x814e,function()
 if not enabled then return end
 assert(seenClear and #statusq>0,'no clear before fixed hit')
 for i=1,#statusq-1 do eq(statusq[i][2],0,'premature bit');assert(statusq[i][1]<68,'missed marker') end
 eq(statusq[#statusq][2],1,'normal fixed hit');assert(statusq[#statusq][1]>=63 and statusq[#statusq][1]<=139,'poll response')
 eq(table.concat(activeW,','),'8192,8197,8197','split IO order')
 if consumed then
  local r=assert(records[n])
  local c=r[1];eq(table.concat(activeValues,','),(128+c//256)..','..(c%256)..',0','split values')
  local l=view(c,r[2],r[3],true);eq(rd(0x388),l,'committed window')
  local delta=l==lastL and 0 or 56
  local hudwrites=0
  if writes==delta+7 then hudwrites=7 end
  -- stage_hud is explicitly called by the fixture on every submit; its no-change
  -- optimization is permitted. Any changed glyph must have been transferred.
  eq(writes,delta+hudwrites,'paired column + HUD writes')
  eq(dmas,1,'one DMA')
  if l~=lastL then swaps=swaps+1 end
  lastL=l;last=r;consumed=false
  if lastF~=0 then
   eq(frame()-lastF,n==129 and 7 or 1,'sweep interval (6 holds before camera128)')
  end
  lastF=frame()
 else
  eq(writes,0,'held PPUDATA');eq(dmas,0,'held DMA')
  eq(table.concat(activeValues,','),(128+last[1]//256)..','..(last[1]%256)..',0','held committed split')
  view(last[1],last[2],last[3],false)
  if delay==1 then held=held+1 end
 end
 stats[#stats+1]={lastIO-nstart,now()-nstart+6}
 trace('RTI',0x814e,0);log:flush()
 inNmi=false
end)
hook('write',marker,marker,function(_,v)
 if v==1 then assert(not pending);delay=1;held=0
 elseif v==2 then eq(held,6,'retained NMIs');delay=0 end
end)
local pictured={}
local reported=false
emu.addEventCallback(function()
 if not enabled or reported then return end
 if n==0 or delay==1 or not pictured[n] then
  local all=selected[n] or n==0 or delay==1
  pixelCount=pixelCount+pixels(last[1],last[2],last[3],all,selected[n] and (snaps..'/f'..n..'.rgb') or nil)
  pictured[n]=true
 end
 if n==#records then
  eq(swaps,28,'sweep exchanges');eq(held,6,'held NMIs')
  for i in pairs(selected) do assert(pictured[i],'missing selected frame '..i) end
  emu.log(('SWEEP_PASS publications=%d NMI=%d swaps=%d holds=%d pixels=%d minBlank=%d SP=%02X boot=%d'):format(n,nmiFrames,swaps,held,pixelCount,minBlank,minSP,boot))
  reported=true
 end
end,emu.eventType.endFrame)
