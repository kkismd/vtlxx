-- Additional observations, only for validated #1362 shipping image. All timestamps
-- CPU cycles in Mesen; hooks are bus callbacks (write) or before instruction (exec).
local camT,camCost,gameOpen,inGameNmi,consumedPad=0,0,false,0,0
local lastPPU,ppuFrame,priorPPU,priorFrame,headroom,blankStart=0,0,0,0,0,nil
local prevInput,ioLine,ioDot,firstShow=0,0,0,false
local function bench_jsr()
 if scene==5 and n>=#replaypads then gameOpen=false;return end -- no seventh replay sample in scope
 gameOpen=true;inGameNmi=0;camCost=0;consumedPad=rd(0x324);prevInput=rd(0x374)
 eq(consumedPad,(scene==2 and pads or replaypads)[n+1],'pad actually consumed')
end
local function bench_rts() if not gameOpen then return end;gameOpen=false;assert(camCost>0 and inGameNmi==0,'interrupted or missing camera') end
hook('exec',cameracall,cameracall,function() if gameOpen then camT=now() end end)
hook('exec',cameracall+3,cameracall+3,function() if gameOpen then camCost=now()-camT end end)
hook('exec',0x8120,0x8120,function() if gameOpen then inGameNmi=inGameNmi+1 end end)
hook('write',0x2000,0x2007,function(a)
 if firstShow and a==0x2000 then
  priorPPU=now();priorFrame=frame();firstShow=false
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
 emu.log(('OBS %d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d'):format(
  scene,n,consumedPad,last[1],oldwin,f,wall,cost-camCost,cost,camCost,fore,
  lastPPU-nstart,now()-nstart+6,headroom,inGameNmi,prevInput,ppuFrame,ioLine,ioDot))
 priorPPU=lastPPU;priorFrame=ppuFrame
end
