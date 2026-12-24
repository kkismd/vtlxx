-- Appended after the unchanged #1107 observer: it validates all original
-- game/pad/interrupt/notification assertions; this adds PPU and timing checks.
local function pos()
 local s=st()
 return s['ppu.frameCount'],s['ppu.scanline'],s['ppu.cycle']
end
local function blank()
 local _,s,d=pos()
 return (s==241 and d>1) or (s>=242 and s<=260)
end
local pal={15,1,33,48}
local function expected(i)
 if i>=896 then return 0 end
 local x,y=i%32,i//32
 return maze[(y//2)*16+x//2+1]==0 and 1 or 2
end
local function image()
 for i=0,1023 do
  assert(emu.read(i,emu.memType.nesNametableRam)==expected(i),
         ('BG nametable/attribute mismatch at $%04X'):format(0x2000+i))
 end
 for i=0,31 do
  -- $3F10/14/18/1C alias $3F00/04/08/0C; only 28 distinct colors.
  local addr=(i>=16 and i%4==0) and i-16 or i
  assert(emu.read(addr,emu.memType.nesPaletteRam)==pal[1+i%4],'BG palette mismatch')
 end
 for i=0,255 do assert(rd(0x200+i)==255,'BG CPU OAM shadow') end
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
at(entry.bginit,function()
 assert(not entered and not init and main and rd(depth)==0)
 init=cyc();entered=true
end)
at(stop.bginit-1,function()
 assert(writes==1056, ('BG write total %d expected 1056'):format(writes))
 assert(entered and rd(depth)==0 and not half)
 entered=false;initEnd=cyc()+6
end)
onwrite(storage,storage+511,function() assert(not entered,'BG init touched game storage') end)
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
 assert(not enableTime,'steady write to PPU register')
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
  if opening==4 then image() end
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
 assert(a==0x2002 and not enableTime,'non-status or steady PPU read')
 if entered then assert(writes==0);half=false
 else
  assert(initEnd and opening==0); waitReads=waitReads+1
  if waitReads>1 and (v&128)~=0 then assert(not passed);passed=true end
  lastStatus=v
 end
end,emu.callbackType.read,0x2000,0x3fff,emu.memType.nesMemory)
onwrite(0x0200,0x02ff,function() assert(not main,'BG wrote OAM shadow after RESET') end)
onwrite(0x4014,0x4014,function() error('BG unexpectedly issued OAM DMA') end)
at(NMI,function()
 assert(enableTime and frame()>enableFrame and blank(),'NMI must be a later periodic VBlank')
 assert(frame()==(edgeFrame or enableFrame)+1,'missing periodic NMI frame');edgeFrame=frame();firstNMI=true
 -- In particular, verify the previous picture while late work is in flight.
 if delayed and not finishFrame then image() end
end)
at(waitPC,function() if not finishFrame and not waitStart then waitStart=net();pauseDriver(net()) end end)
at(waitEnd,function()
 if not finishFrame then assert(waitStart);waitNet=net()-waitStart;waitStart=nil;resumeDriver(net()) end
end)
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
 published=published+1;image()
 local f,wall,nmi=frame(),cyc()-prevWall,spent-prevSpent
 local sample=mmio[published] or 0
 -- sample includes RTS but excludes its caller's JSR, which is driver work.
 -- All callbacks share the same CPU counter, intervals are half open.
 pauseDriver(net());local driver=driverCount;driverCount=0;resumeDriver(net())
 assert(wall==nmi+bodyTime+sample+delayNet+waitNet+driver,"cycle partition")
 assert(driver>0 and waitNet>0 and nmi>=1 and f>prevFrame)
 emu.log(('BGFRAME update=%d frame=%d frameGap=%d wall=%d game=%d sample=%d nmi=%d wait=%d delay=%d driver=%d minSP=%d valueDepth=%d'):format(published,f,f-prevFrame,wall,bodyTime,sample,nmi,waitNet,delayNet,driver,winSP,winDepth))
 prevWall=cyc();prevSpent=spent;prevFrame=f;waitNet=nil;delayNet=0;winSP=st()['cpu.sp'];winDepth=rd(depth)
 if published==#want then finishFrame=f end
end)
emu.addEventCallback(function()
 if finishFrame and not completed and frame()>=finishFrame+2 then
  assert((physical or idled) and firstNMI and published==#want)
  image();completed=true;emu.log('VTLXX_BG_COMPLETE')
 end
end,emu.eventType.endFrame)
