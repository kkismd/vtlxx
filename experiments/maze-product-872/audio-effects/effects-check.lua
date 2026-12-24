-- Runs in the D1 observer's lexical scope. Game oracle and expected pairs
-- come from saved game results and an independent priority table.
local priority={{16,192,72},{32,80,72},{8,160,56},{4,128,56},{1,64,40},{2,96,40}}
local inSelect,fxStart,pair,mask,step,reads,supp,post=false,0,nil,0,0,0,0,false
local lastDone,realCount,lastFx=nil,0,nil
local function expected(m)
 for _,r in ipairs(priority) do if m&r[1]~=0 then return r end end
end
onwrite(0x611,0x611,function(_,v)
 if v==0xb2 and not finished then lastDone=cyc() end
end)
at(entry.effect,function()
 assert(not inSelect and not idled and not begin and enabled and rd(depth)==0,'selection owner')
 post=finished
 if not post then
  assert(stage=='done' and lastDone~=nil and not preparing and not hudBusy,'selection before done')
  mask=want[turn][25]&255
 elseif physical then mask=rd(storage+24) -- outside finite pad observation
 else
  supp=supp+1; mask=assert(fixture[supp],'unexpected selection after publication')
 end
 assert(rd(storage+24)==mask,'game event differs from independent oracle')
 pair=expected(mask);step=0;reads=0;inSelect=true;fxStart=net()-6;lastFx=nil
end)
emu.addMemoryCallback(function()
 if inSelect then reads=reads+1 end
end,emu.callbackType.read,storage+24,storage+24,emu.memType.nesMemory)
onwrite(storage,storage+511,function() assert(not inSelect,'selection modified game storage') end)
onwrite(depth,depth,function() assert(not inSelect,'selection touched value stack') end)
at(entry.trigger,function() assert(inSelect and not begin and pair and step==0,'trigger without selected event') end)
onwrite(0x4006,0x4007,function(a,v)
 if initActive then return end
 assert(inSelect and not begin and pair and step<2,'Pulse2 owner/count')
 local pc=st()['cpu.pc']
 assert(pc>=entry.trigger and pc<stop.trigger,'Pulse2 outside trigger')
 step=step+1
 assert(a==0x4005+step and v==pair[step+1],'effect register/value/priority')
 if step==2 then lastFx=cyc() end
end)
local function finishEffect()
 assert(inSelect and reads==1 and step==(pair and 2 or 0) and rd(depth)==0,'effect read/write count')
 local now=cyc()
 if not post then
  if pair then realCount=realCount+1 end
  emu.log(('FX update=%d event=%d winner=%d timer=%d length=%d done=%d trigger=%d cycles=%d'):format(turn,mask,pair and pair[1] or 0,pair and pair[2] or 0,pair and pair[3] or 0,lastDone,lastFx or 0,net()-fxStart))
  assert(not lastFx or (lastDone<lastFx and lastFx<now))
  lastDone=nil
 elseif not physical then
  emu.log(('FIXTURE index=%d event=%d winner=%d trigger=%d'):format(supp,mask,pair and pair[1] or 0,lastFx or 0))
 end
 inSelect=false
end
for _,pc in ipairs(effectReturns) do at(pc,finishEffect) end
emu.addEventCallback(function()
 if completedAudio and not checkedFX then
  assert(realCount==expectedCount and supp==#fixture and not inSelect,'effect totals/idle')
  emu.log('VTLXX_EFFECTS_COMPLETE');checkedFX=true
 end
end,emu.eventType.endFrame)
