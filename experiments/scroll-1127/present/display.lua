-- endFrame is scanline 240, before that frame's NMI. Use first displayed world x=0
-- only to calibrate this renderer's color-number->RGB LUT; require bijection.
local colors,inverse={},{}
local pictures,latePictures,seams,fines=0,0,0,0
local function pixelIndex(wx,y)
 local c,r=wx//16,y//16
 local id=tile(c,y//8,(wx//8)%2)
 local col=wx%8;local a=16*id+y%8
 local p0=emu.read(a,M.nesChrRom);local p1=emu.read(a+8,M.nesChrRom)
 local v=((p0>>(7-col))&1)+2*((p1>>(7-col))&1)
 return pal[1+(v==0 and 0 or palette(c,r)*4+v)]
end
local lastPic=nil
local function picture()
 if screen==nil then return end
 if pictures==0 then
  assert(screen==0)
  for y=0,31 do for xx=0,255 do
   local idx=pixelIndex(xx,y);local rgb=emu.getPixel(xx,y)
   assert((not colors[idx] or colors[idx]==rgb) and (not inverse[rgb] or inverse[rgb]==idx),'distinct palette calibration')
   colors[idx]=rgb;inverse[rgb]=idx
  end end
 end
 for _,y in ipairs({0,1,13,45,134,239}) do for _,px in ipairs({0,1,7,8,31,73,129,220,255}) do
  local idx=pixelIndex(screen+px,y);assert(emu.getPixel(px,y)==colors[idx],('display x%d pixel %d,%d color%d'):format(screen,px,y,idx))
 end end
 if lastPic==255 and screen==256 or lastPic==511 and screen==512 then seams=seams+1 end
 if lastPic==256 and screen==257 then fines=fines+1 end
 if cat=='delay' then latePictures=latePictures+1 end
 pictures=pictures+1;lastPic=screen
end
-- At a few distinct camera positions sample the real v register during prerender
-- after both the horizontal copy (dot 257) and the vertical copy (280..304).
-- Limit getState overhead to selected frames, without deriving v from a write trace.
local vseen,needV={},nil;local sampleRows={}
local function witness()
 if not needV then return end
 local s=st();local d=s['ppu.cycle']
 if s['ppu.scanline']==-1 and d>=305 and d<=319 then
  local t=((needV//256)%2)*1024+(needV%256)//8
  assert(s['ppu.videoRamAddr']==t,'prerender horizontal/vertical transfer')
  assert(screen==needV and s['ppu.xScroll']==needV%8 and s['ppu.tmpVideoRamAddr']==t)
  sampleRows[#sampleRows+1]=('SAMPLE x=%d scanline=%d dot=%d v=%d t=%d fine=%d'):format(needV,s['ppu.scanline'],d,s['ppu.videoRamAddr'],t,s['ppu.xScroll'])
  vseen[needV]=true;needV=nil
 end
end
-- These loop PCs have several sampling phases. Only enable the expensive checks
-- in preselected frames not yet witnessed.
for _,a in ipairs(L.wait) do for _,off in ipairs({0,3,4,6}) do pc(a+off,witness) end end
for _,r in ipairs({{0x8000,0x85ff},{L.entry.rowput,L.entry.first-1},{L.entry.shadow,L.entry.idle}}) do
 emu.addMemoryCallback(witness,emu.callbackType.exec,r[1],r[2])
end
pc(L.entry.idle,witness)
for _,off in ipairs({0,3,4,6}) do pc(L.entry.idle+off,witness) end
local function count(t) local n=0;for _ in pairs(t) do n=n+1 end;return n end
hook('write',0x611,0x611,function()
 needV=nil
 local sx=kind=='partial' and x or k
 if en and (sx==0 or sx==128 or sx==256 or sx==512) and not vseen[sx] then
  needV=sx
 end
end)
emu.addEventCallback(function()
 picture()
 if tidle and not success and retCount>=nn-1 and pictures>=#rows+3 then
  assert(#rows==#steps+(mode=='detail' and 1 or 0) and count(vseen)>=3,'pre-render samples '..count(vseen)..' rows='..#rows)
  assert(mode~='detail' or seams==2 and fines==1 and lateTicks>=2 and latePictures>=1,'seam/fine/late coverage')
  assert(nn>256 and minsp<255 and maxdepth>0);success=true
  emu.log(('INIT resetToDriver=%d driverToInit=%d init=%d toEnable=%d enableToFirstTurn=%d nt=%d attr=%d palette=%d'):format(driverAt-resetAt,initStart-driverAt,initEnd-initStart,enabledAt-initEnd,firstEpoch-enabledAt,nt0,at0,pal0))
  -- Chunk records to avoid thousands of separate UI log entries.
  for j=1,#rows,32 do emu.log('ROWS '..table.concat(rows,';',j,math.min(#rows,j+31))) end
  for j=1,#periods,32 do emu.log('PERIOD '..table.concat(periods,';',j,math.min(#periods,j+31))) end
  for _,v in ipairs(sampleRows) do emu.log(v) end
  assert(maxDrop==8 and preps>0);emu.log('PREP calls='..preps..' entrySPdrop='..maxDrop..' valueDepth=0')
  emu.log('INITSTACK minSP='..initMin..' depth='..initDepth)
  emu.log(('RESULT %s turns=%d presents=%d screenshotsChecked=%d minSP=%d depth=%d static=%d lastX=%d lateNMI=%d lateImages=%d seams=%d fine=%d vSamples=%d'):format(mode,turn,#rows,pictures,minsp,maxdepth,transitions,x,lateTicks,latePictures,seams,fines,count(vseen)))
  emu.log('SCROLL_PRESENT_OK')
 end
end,emu.eventType.endFrame)

