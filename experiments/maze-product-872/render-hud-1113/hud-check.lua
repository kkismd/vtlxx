-- Extends the #1107 game oracle and #1112 BG/OAM checks with the HUD oracle,
-- delayed presentation and disjoint timing of preparation and transfer.
local function pos()
 local s=st()
 return s['ppu.frameCount'],s['ppu.scanline'],s['ppu.cycle']
end
local function blank()
 local _,s,d=pos()
 return (s==241 and d>1) or (s>=242 and s<=260)
end
local pal={15,1,33,48}
-- The oracle formats decimal independently of the VTL repeated subtraction.
local glyph='0123456789S:ERUNWIDA'
local publishedHUD, nextHUD, hudText={},nil,nil
local function wantHUD(idx)
 local r=want[idx];local live=0
 for i=11,13 do if r[i]>>8~=0 then live=live+1 end end
 local phase=({[0]='RUN ',[1]='WIN ',[2]='DEAD'})[r[24]]
 assert(phase and r[21]>=0 and r[21]<=32767)
 local text=('S:%05d E:%d %s'):format(r[21],live,phase)
 assert(#text==16); local tiles={}
 for i=1,16 do local c=text:sub(i,i); tiles[i]=c==' ' and 0 or 15+assert(glyph:find(c,1,true)) end
 return tiles,text
end
local function ramHUD(w)
 for i=1,16 do assert(rd(0x61f+i)==w[i],'staging tile '..i) end
end
local function expected(i)
 if i>=896 and i<912 then return publishedHUD[i-895] or 0 end
 if i>=896 then return 0 end
 local x,y=i%32,i//32
 return maze[(y//2)*16+x//2+1]==0 and 1 or 2
end
local function image(ignoreLiveHUD)
 for i=0,1023 do
  assert((ignoreLiveHUD and i>=896 and i<912) or emu.read(i,emu.memType.nesNametableRam)==expected(i),
         ('BG nametable/attribute mismatch at $%04X'):format(0x2000+i))
 end
 for i=0,31 do
  -- $3F10/14/18/1C alias $3F00/04/08/0C; only 28 distinct colors.
  local addr=(i>=16 and i%4==0) and i-16 or i
  assert(emu.read(addr,emu.memType.nesPaletteRam)==pal[1+i%4],'BG palette mismatch')
 end

end
local entered, init, initEnd, initSP, initDepth=false,nil,nil,255,0
local writes,addr,half,opening=0,0,false,0
local lastStatus,passed,waitReads=0,false,0
local enableFrame,enableTime,prevFrame,prevWall,prevSpent
local winSP,winDepth=255,0
local finishFrame,published,idled,completed=nil,0,false,false
local waitStart,waitNet=nil,nil
local delayMark,delayNet=nil,0
local firstNMI=false
local preparing,ready,prepStart,prepNet=false,false,nil,0
local expectedShadow,previousPPU,shadowWrites=nil,nil,0
local hudBusy,hudDone,hudWrites,hudBegin,hudNet=false,false,0,nil,0
local transferPhase,bgNet,transferAt=0,0,nil
local hudDataPos,scrollPos,maskPos=nil,nil,nil
local oamaddr,dmaStart,dmaCount,lastByte,firstMask=nil,nil,0,nil,nil
local dmaBefore,dmaStall,edgeCPU,rtiEnd=nil,0,nil,nil
local dmaPos,lastPos,waitExit={}, {},nil
local holding,flagWrites=0,0
-- Whitelist CPU I/O for the main program, separate from PPU register checks above.
onwrite(0x4000,0x401f,function(a)
 if main then assert(a==0x4014 or (a==0x4016 and physical),'unexpected CPU I/O write') end
end)
emu.addMemoryCallback(function(a)
 if main then assert(a==0x4016 and physical,'unexpected CPU I/O read') end
end,emu.callbackType.read,0x4000,0x401f,emu.memType.nesMemory)
local function snapshot(idx)
 local row=want[idx]; local bytes={}
 for i=0,255 do bytes[i]=255 end
 for slot=0,6 do
  local xy,flags=row[slot+2],row[slot+9]
  local dir,live=flags&255,flags>>8
  if live~=0 then
   local j=4*slot
   local tile=(slot==0 and 3 or slot==1 and 7 or slot<=4 and 11 or 15)
   bytes[j]=((xy>>8)-1)&255;bytes[j+1]=tile+(slot<5 and dir or 0)
   bytes[j+2]=0;bytes[j+3]=xy&255
  end
 end
 return bytes
end
local function shadow(w)
 for i=0,255 do assert(rd(0x200+i)==w[i],('OAM shadow mismatch at %02x'):format(i)) end
end
local function ppuOAM(w)
 for i=0,255 do
  local mask=(i%4==2) and 0xe3 or 255
  assert(emu.read(i,emu.memType.nesSpriteRam)==(w[i]&mask),('PPU OAM mismatch at %02x'):format(i))
 end
end
local resetAt,driverAt,edgeFrame
at(RESET,function() resetAt=cyc() end)
at(DRIVER,function() driverAt=cyc() end)
-- Time the ordinary driver directly, pausing at the component boundaries.
local driverMark,driverCount=nil,0
local function pauseDriver(t)
 assert(driverMark and t>=driverMark)
 driverCount=driverCount+t-driverMark;driverMark=nil
end
local function resumeDriver(t)
 assert(not driverMark);driverMark=t
end
at(gamecall,function() if not finishFrame then pauseDriver(net()) end end)
at(gamecall+3,function() if not finishFrame then resumeDriver(net()) end end)
at(entry.sample,function() if not finishFrame then pauseDriver(net()) end end)
at(stop.sample-1,function() if not finishFrame then resumeDriver(net()+6) end end)
at(prepCall,function()
 if finishFrame then return end
 assert(not preparing and not ready and rd(depth)==0 and stage=='done')
 preparing=true;shadowWrites=0;expectedShadow=snapshot(published+1)
 prepStart=net();pauseDriver(net())
end)
at(prepCall+3,function()
 if finishFrame then return end
 assert(preparing and shadowWrites==28 and rd(depth)==0)
 preparing=false;ready=true;shadow(expectedShadow);row(published+1)
 prepNet=net()-prepStart;resumeDriver(net())
end)
at(hudCall,function()
 if finishFrame then return end
 assert(ready and not preparing and not hudBusy and not hudDone and stage=='done' and rd(depth)==0)
 nextHUD,hudText=wantHUD(published+1);hudBusy=true;hudWrites=0;hudBegin=net();pauseDriver(net())
end)
at(hudCall+3,function()
 if finishFrame then return end
 assert(hudBusy and hudWrites==16 and rd(depth)==0)
 ramHUD(nextHUD);shadow(expectedShadow);row(published+1)
 hudBusy=false;hudDone=true;hudNet=net()-hudBegin;resumeDriver(net())
end)
at(entry.bginit,function()
 assert(not entered and not init and main and rd(depth)==0)
 init=cyc();entered=true
end)
at(stop.bginit-1,function()
 assert(writes==1056, ('BG write total %d expected 1056'):format(writes))
 assert(entered and rd(depth)==0 and not half)
 entered=false;initEnd=cyc()+6
end)
onwrite(storage,storage+511,function() assert(not entered and not preparing and not hudBusy,'BG/OAM prep touched game storage') end)
onwrite(0x100,0x1ff,function(a)
 if entered then initSP=math.min(initSP,a-0x101) end
 if enableTime and not finishFrame then winSP=math.min(winSP,a-0x101) end
end)
onwrite(depth,depth,function(_,v)
 if entered then initDepth=math.max(initDepth,v) end
 if enableTime and not finishFrame then winDepth=math.max(winDepth,v) end
end)
-- Directly witness the command stream to distinguish a full explicit init
-- from coincidentally correct power-on zeros in empty rows or attributes.
onwrite(0x2000,0x3fff,function(a,v)
 if not main then return end
 if enableTime then
  if finishFrame and physical then return end
  assert(blank() and ready and frame()==edgeFrame and clearN==nmis-1 and resumed==nmis and not taken,'OAM not in fresh VBlank')
  if a==0x2003 then
   assert(hudDone and transferPhase==0)
   assert(v==0 and waitNet and not oamaddr);oamaddr=cyc()
  elseif a==0x2004 then
   assert(dmaStart and dmaCount<256 and v==expectedShadow[dmaCount],'DMA bus byte/order')
   dmaCount=dmaCount+1
   if dmaCount==256 then lastByte=cyc();lastPos={pos()} end
  elseif a==0x2006 then
   assert((transferPhase==1 and v==0x23) or (transferPhase==2 and v==0x80),'HUD address/order')
   transferPhase=transferPhase+1
  elseif a==0x2007 then
   assert(transferPhase>=3 and transferPhase<=18 and v==nextHUD[transferPhase-2],'HUD data/order')
   transferPhase=transferPhase+1
   if transferPhase==19 then hudDataPos={pos()} end
  elseif a==0x2000 then
   assert(transferPhase==19 and v==0x80,'HUD ctrl restore');transferPhase=20
  elseif a==0x2005 then
   assert((transferPhase==20 or transferPhase==21) and v==0,'HUD scroll restore')
   transferPhase=transferPhase+1
   if transferPhase==22 then scrollPos={pos()} end
  elseif a==0x2001 then
   assert(transferPhase==22);maskPos={pos()}
   assert(published==0 and lastByte and dmaCount==256 and v==0x1e and not firstMask,'first MASK before completed DMA')
   firstMask=cyc()
  else error('unexpected steady PPU write') end
  return
 end
 assert(a<0x2008,'unexpected mirrored PPU write')
 if entered then
  if a==0x2000 or a==0x2001 then assert(v==0 and writes==0)
  elseif a==0x2006 then
   if not half then addr=v*256;half=true else addr=addr+v;half=false end
  elseif a==0x2007 then
   assert(not half and writes<1056)
   local i=writes
   local target=i<32 and 0x3f00+i or 0x2000+i-32
   local wantByte=i<32 and pal[i%4+1] or expected(i-32)
   assert(addr==target and v==wantByte,('BG write %d $%04X got %d want %d'):format(i,addr,v,wantByte))
   writes=writes+1;addr=addr+1
  else error('unexpected BG init I/O') end
 else
  local sequence={{0x2000,0},{0x2005,0},{0x2005,0},{0x2001,10},{0x2000,128}}
  opening=opening+1
  assert(initEnd and waitReads>=3 and passed and (lastStatus&128)==0 and blank(),'BG enable ordering/VBlank')
  assert(sequence[opening] and a==sequence[opening][1] and v==sequence[opening][2],'BG scroll/mask/ctrl')
  if opening==4 then
   image();for i=0,255 do assert(rd(0x200+i)==255,'RESET shadow must be hidden') end
   assert(rd(0x613)==0,'first-present flag not reset')
  end
  if opening==5 then
   enableTime=cyc();enableFrame=frame()
   prevWall=enableTime;prevFrame=enableFrame;prevSpent=spent;resumeDriver(net())
   local f,s,d=pos()
   emu.log(('BGENABLE frame=%d scanline=%d dot=%d writes=%d resetDriver=%d driverInit=%d init=%d initEnable=%d initSP=%02x initDepth=%d'):format(f,s,d,writes,driverAt-resetAt,init-driverAt,initEnd-init,enableTime-initEnd,initSP,initDepth))
  end
 end
end)
emu.addMemoryCallback(function(a,v)
 if not main then return end
 if finishFrame and physical then return end
 assert(a==0x2002,'non-status PPU read')
 if enableTime then
  assert(hudDone and transferPhase==0 and lastByte and dmaCount==256 and blank() and edgeFrame==frame(),'HUD latch reset')
  transferPhase=1;return
 end
 if entered then assert(writes==0);half=false
 else
  assert(initEnd and opening==0); waitReads=waitReads+1
  if waitReads>1 and (v&128)~=0 then assert(not passed);passed=true end
  lastStatus=v
 end
end,emu.callbackType.read,0x2000,0x3fff,emu.memType.nesMemory)
onwrite(0x0200,0x02ff,function(a,v)
 if not main or (finishFrame and physical) then return end
 assert(preparing and shadowWrites<28 and a==0x200+shadowWrites and v==expectedShadow[shadowWrites],
        ('unexpected shadow write %04x/%02x'):format(a,v))
 shadowWrites=shadowWrites+1
end)
onwrite(0x613,0x613,function(_,v)
 if main then
  assert(v==1 and published==1 and firstMask and flagWrites==0 and not preparing,'main first-presentation flag')
  flagWrites=flagWrites+1
 end
end)
onwrite(0x614,0x7ff,function(a,v)
 if not main then return end
 assert(a>=0x620 and a<=0x62f,'unreserved RAM write')
 if finishFrame and physical then return end
 assert(hudBusy and not taken and hudWrites<16 and a==0x620+hudWrites and v==nextHUD[hudWrites+1],
        ('HUD staging offset/value %04x/%02x #%d'):format(a,v,hudWrites))
 hudWrites=hudWrites+1
end)
onwrite(0x4014,0x4014,function(_,v)
 if finishFrame and physical then return end
 assert(ready and dmaBefore and not dmaStart and oamaddr and oamaddr<cyc() and v==2 and blank()
        and edgeFrame==frame() and clearN==nmis-1 and resumed==nmis and waitNet)
 shadow(expectedShadow);dmaStart=cyc();dmaPos={pos()}
end)
for idx,pc in ipairs(dmaPC) do
 at(pc,function()
  if not finishFrame then assert(oamaddr and not dmaBefore);dmaBefore=cyc() end
 end)
 at(pc+6,function()
  if finishFrame then return end
  assert(lastByte and dmaBefore and dmaCount==256,'CPU did not resume after all DMA writes')
  dmaStall=cyc()-dmaBefore-8 -- STA $4014 (4) + LDA $2002 (4); DMA stalls the fetch.
  transferAt=net()-4
  assert(dmaStall==513 or dmaStall==514,'unexpected DMA stall '..dmaStall)
  -- Keep STA $4014 in driver; debit the latch/transfer/restore separately.
  driverCount=driverCount-dmaStall
 end)
 at(transferEnd[idx],function()
  if not finishFrame then
   assert(transferPhase==22 and transferAt);bgNet=net()-transferAt
   assert(bgNet==162,'HUD transfer/restore timing');driverCount=driverCount-bgNet
  end
 end)
end
at(NMI,function()
 assert(enableTime and frame()>enableFrame and blank(),'NMI must be a later periodic VBlank')
 assert(frame()==(edgeFrame or enableFrame)+1,'missing periodic NMI frame');edgeFrame=frame();firstNMI=true
 -- In particular, verify the previous picture while late work is in flight.
 edgeCPU=cyc()-7
 if delayed and not finishFrame then
  image()
  if hudDone and stage=='done' then
   ramHUD(nextHUD)
   if previousPPU then
    shadow(expectedShadow);ppuOAM(previousPPU)
    if lateMotion then assert(expectedShadow[3]~=previousPPU[3],'late 2 does not distinguish old/new OAM') end
    if restartDelay and published==2 then
     assert(hudText=='S:00000 E:3 RUN ' and table.concat(publishedHUD,',')~=table.concat(nextHUD,','))
     assert(expectedShadow[3]~=previousPPU[3],'restart does not distinguish old/new OAM')
    end
   else assert(not firstMask and not dmaStart,'first delay displayed sprites') end
   holding=holding+1
  end
 end
end)
for i,pc in ipairs(waitPC) do
at(pc,function() if not finishFrame and not waitStart then waitStart=net();pauseDriver(net()) end end)
at(waitEnd[i],function()
 if not finishFrame then assert(waitStart and blank() and edgeFrame==frame());waitNet=net()-waitStart;waitStart=nil;waitExit=cyc();resumeDriver(net()) end
end)
end
at(RTI,function() assert(blank() and edgeFrame==frame());rtiEnd=cyc()+6 end)
if delayed then
 at(delayStart,function() if not finishFrame then delayMark=net();pauseDriver(net()) end end)
 at(delayEnd,function()
  if not finishFrame then assert(delayMark);delayNet=net()-delayMark;delayMark=nil;resumeDriver(net()) end
 end)
end
at(entry.bgidle,function()
 if not idled then assert(not physical and finishFrame);idled=true end
end)
at(stop.bgidle-1,function() error('finite idle unexpectedly returned') end)
onwrite(0x611,0x611,function(_,v)
 if not enableTime then return end
 if finishFrame then assert(physical,'finite driver updated in idle');return end
 if v~=0xc3 then return end
 assert(ready and edgeCPU and rtiEnd and waitExit>=rtiEnd and oamaddr>waitExit and lastByte and lastByte<cyc()
        and blank() and edgeFrame==frame() and dmaCount==256 and firstMask and firstMask<cyc())
 if delayed then assert(holding>=2,'late did not hold the old picture across NMIs') end
 ppuOAM(expectedShadow);shadow(expectedShadow);previousPPU=expectedShadow
 assert(transferPhase==22 and hudDataPos and scrollPos and hudDataPos[1]==frame() and scrollPos[1]==frame())
 if published==0 then assert(maskPos and maskPos[1]==frame()) end
 ramHUD(nextHUD);publishedHUD=nextHUD
 published=published+1;image()
 local f,s,d=pos()
 emu.log(('OAMVB update=%d frame=%d rti=%d waitExit=%d oamaddr=%d start=%d final=%d mask=%d marker=%d startLine=%d startDot=%d endLine=%d endDot=%d markLine=%d markDot=%d hold=%d'):format(published,f,rtiEnd-edgeCPU,waitExit-edgeCPU,oamaddr-edgeCPU,dmaStart-edgeCPU,lastByte-edgeCPU,published==1 and firstMask-edgeCPU or 0,cyc()-edgeCPU,dmaPos[2],dmaPos[3],lastPos[2],lastPos[3],s,d,holding))
 local remaining=((261-s)*341+1-d)//3
 emu.log(('HUD update=%d text="%s" frame=%d dataLine=%d dataDot=%d scrollLine=%d scrollDot=%d maskLine=%d maskDot=%d markLine=%d markDot=%d remaining=%d'):format(published,hudText,f,hudDataPos[2],hudDataPos[3],scrollPos[2],scrollPos[3],published==1 and maskPos[2] or 0,published==1 and maskPos[3] or 0,s,d,remaining))
 local f,wall,nmi=frame(),cyc()-prevWall,spent-prevSpent
 local sample=mmio[published] or 0
 -- sample includes RTS but excludes its caller's JSR, which is driver work.
 -- All callbacks share the same CPU counter, intervals are half open.
 pauseDriver(net());local driver=driverCount;driverCount=0;resumeDriver(net())
 assert(wall==nmi+bodyTime+sample+prepNet+hudNet+delayNet+waitNet+driver+dmaStall+bgNet,"cycle partition")
 assert(driver>0 and waitNet>0 and nmi>=1 and f>prevFrame)
 emu.log(('OAMFRAME update=%d frame=%d frameGap=%d wall=%d game=%d sample=%d nmi=%d wait=%d delay=%d driver=%d prep=%d hudPrep=%d transfer=%d remaining=%d dma=%d minSP=%d valueDepth=%d'):format(published,f,f-prevFrame,wall,bodyTime,sample,nmi,waitNet,delayNet,driver,prepNet,hudNet,bgNet,remaining,dmaStall,winSP,winDepth))
 prevWall=cyc();prevSpent=spent;prevFrame=f;waitNet=nil;delayNet=0;winSP=st()['cpu.sp'];winDepth=rd(depth)
 hudDone=false;transferPhase=0;hudDataPos=nil;scrollPos=nil;transferAt=nil
 ready=false;oamaddr=nil;dmaStart=nil;dmaBefore=nil;dmaCount=0;lastByte=nil;holding=0
 if published==#want then finishFrame=f end
end)
emu.addEventCallback(function()
 if finishFrame and not completed and frame()>=finishFrame+2 then
  assert((physical or idled) and firstNMI and published==#want and flagWrites==1)
  image(physical);if not physical then ppuOAM(previousPPU) end;completed=true;emu.log('VTLXX_HUD_COMPLETE')
 end
end,emu.eventType.endFrame)
