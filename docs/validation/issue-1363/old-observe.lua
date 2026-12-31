-- Extra read-only instrumentation, inserted alongside the archived #1305 oracle.
-- In artificial modes, the original harness's state injection remains unchanged.
local prevInput,nowInput,gameCost,gameIRQ,projectCost,projectIRQ
local priorIO,priorFrame,lastIO,lastFrame,lastLine,lastDot,lastMargin
local irqStart,irqTotal=0,0
local lastIrqAtIO=0
local previousIrqAtIO=0
local priorMask,offAt=0,nil
local function nmiAccounting()
 if irqStart~=0 then return irqTotal+cyc()-irqStart end
 return irqTotal
end
assert(rd(L.rti)==0x40,'registered RTI')
at(L.nmi,function() assert(irqStart==0,'nested NMI');irqStart=cyc()-7 end)
at(L.rti,function()
 assert(irqStart~=0);irqTotal=irqTotal+cyc()+6-irqStart;irqStart=0
end)
local function observeIO()
 local s=st()
 lastIO,lastFrame,lastLine,lastDot=cyc(),frame(),s['ppu.scanline'],s['ppu.cycle']
 lastMargin=((261-lastLine)*341+1-lastDot)//3
 lastIrqAtIO=nmiAccounting()
end
hook('write',0x2000,0x2007,function(a,v)
 if done then return end
 if a==0x2001 then
  if v==0 then offAt=cyc()
  elseif priorMask==0 then
   emu.log(('OBSBLANK %d,%d,%d,%d'):format(game,tick,cyc()-(offAt or 0),offAt or 0))
   offAt=nil
  end
  priorMask=v
 end
 if priorMask~=0 then observeIO() end
end)
hook('write',0x4014,0x4014,function() if not done and priorMask~=0 then observeIO() end end)
-- Match dynamic caller's actual return from the CPU's own stack. A decoded
-- candidate site in generated data alone is not evidence of a return.
local function callCost(target, onEntry, onExit)
 local pending,caller
 at(target,function()
  if done then return end
  assert(not pending,'recursive measurement')
  local sp=st()['cpu.sp']
  local addr=rd(0x100+((sp+1)&255))+256*rd(0x100+((sp+2)&255))+1
  eq(rd(addr-3),0x20,'real JSR')
  eq(rd(addr-2)+256*rd(addr-1),target,'real call target')
  assert(caller and caller[1]==addr and caller[2]==((sp+2)&255),'actual JSR observed')
  eq(cyc()-caller[3],6+nmiAccounting()-caller[4],'JSR elapsed including NMI')
  pending={addr,sp,caller[3],caller[4]};caller=nil
  onEntry()
 end)
 for _,site in ipairs(L.returns) do
  if rd(site-3)==0x20 and rd(site-2)+256*rd(site-1)==target then
   at(site-3,function()
    if done then return end
    assert(not pending and not caller,'overlapping measured calls')
    caller={site,st()['cpu.sp'],cyc(),nmiAccounting()}
   end)
   at(site,function()
    if done or not pending or pending[1]~=site or st()['cpu.sp']~=((pending[2]+2)&255) then return end
    onExit(cyc()-pending[3],nmiAccounting()-pending[4]);pending=nil
   end)
  end
 end
end
callCost(E.game,function()
 prevInput,nowInput=stored(22)&255,rd(L.spbase+30)
end,function(c,i) gameCost,gameIRQ=c,i end)
callCost(E.project,function() end,function(c,i) projectCost,projectIRQ=c,i end)
local comparisonRows={}
local function comparisonRow()
 assert(lastIO and lastFrame and lastLine>=241 and lastLine<=260,'last PPU write VBlank')
 if tick>0 then
  assert(priorIO and gameCost and projectCost,'missing measured boundary')
  eq(nowInput,series[tick+1].pad,'consumed actual pad')
  eq(prevInput,series[tick].state[22]&255,'previous consumed pad')
  comparisonRows[#comparisonRows+1]=('%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d'):format(game,tick,nowInput,prevInput,lastFrame-priorFrame,lastIO-priorIO,gameCost,gameIRQ,projectCost,projectIRQ,lastFrame,lastLine)..(','..lastDot..','..lastMargin..','..(lastIrqAtIO-previousIrqAtIO))
  if game==1 and ((mode=='win' and tick==377) or (mode=='loss' and tick==1)) then
   pictureName='matched-play'
  elseif game==2 and tick==6 and (mode=='win' or mode=='loss') then
   pictureName='matched-replay'
  end
  gameCost,projectCost=nil,nil
 end
 priorIO,priorFrame,previousIrqAtIO=lastIO,lastFrame,lastIrqAtIO
end
