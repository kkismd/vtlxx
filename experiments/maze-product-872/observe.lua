-- 'want' contains independently predetermined whole storage snapshots.
local st=emu.getState
local function cyc() return st()['cpu.cycleCount'] end
local function frame() return st()['ppu.frameCount'] end
local function rd(a) return emu.read(a,emu.memType.nesMemory) end
local function at(a,f) emu.addMemoryCallback(f,emu.callbackType.exec,a) end
local function onwrite(a,b,f) emu.addMemoryCallback(f,emu.callbackType.write,a,b,emu.memType.nesMemory) end
local reset,main,enabled,finished=false,false,false,false
local turn,stage,nmis,lastNmi,clearN,flagSet=0,'idle',0,-1,nil,false
local taken,rtiCount,spent=nil,0,0
local saved,resumed,armed={},0,{}
local synthSeen=false
local start,endWork,previousHandoff,startNmi,doneNmi=nil,nil,nil,nil,nil
local minSP,maxDepth,bodyTime,active,section,stamp=255,0,0,false,'',0
local tally,sectionTime,counts,chooseTime,chooseStart={}, {}, {},0,0
local mmio,tx,input,reads,strobes,startedSample={},0,0,0,0,nil
local clearTime
local cw,ci,cn=nil,nil,nil
local function net() return cyc()-spent end
local function row(k)
 for i,w in ipairs(want[k]) do
  local a=storage+i-1
  local actual=rd(a)+256*rd(a+256)
  assert(actual==w,('update %d cell %d got %d expected %d'):format(k,i-1,actual,w))
 end
 assert(rd(depth)==0,'value stack leaked')
end
at(RESET,function() assert(not reset); reset=true end)
at(DRIVER,function() assert(reset and not main); main=true; emu.log(('RESET %04x -> driver %04x'):format(RESET,DRIVER)) end)
onwrite(0x2000,0x2000,function(a,v) if (v & 128)~=0 then assert(main and not enabled and (not synthetic or synthSeen)); enabled=true end end)
onwrite(0x612,0x612,function(_,v)
 if not main then return end
 assert(synthetic and not synthSeen and not enabled and v==0x5a)
 assert(rd(storage+23)==2 and rd(storage+24)==16 and rd(storage+256+8)==0)
 synthSeen=true; emu.log('synthetic dead=1 empty=1 -> phase=2 event=16')
end)
at(IRQ,function() error('unexpected IRQ') end)
at(NMI,function()
 if finished then return end
 assert(enabled and not taken and frame()~=lastNmi)
 assert(resumed==nmis)
 local s=st(); local sp=s['cpu.sp']
 local pc=rd(0x102+sp)+256*rd(0x103+sp)
 saved={pc=pc,sp=sp,a=s['cpu.a'],x=s['cpu.x'],y=s['cpu.y'],p=rd(0x101+sp),set=false}
 if not armed[pc] then
  armed[pc]=true
  at(pc,function()
   if finished or saved.pc~=pc or taken then return end
   local r=st()
   assert(saved.set and rtiCount==nmis and r['cpu.sp']==saved.sp+3
      and r['cpu.a']==saved.a and r['cpu.x']==saved.x and r['cpu.y']==saved.y
      and (r['cpu.ps'] & 0xcf)==(saved.p & 0xcf))
   resumed=resumed+1; saved.pc=nil
  end)
 end
 nmis=nmis+1; lastNmi=frame(); taken=cyc()-7
 if nmis<=2 then emu.log(('NMI %d frame %d PC %04x'):format(nmis,lastNmi,NMI)) end
end)
at(RTI,function()
 if finished then return end
 assert(taken and flagSet and saved.set); local dt=cyc()+6-taken; assert(dt>0)
 spent=spent+dt; taken=nil; rtiCount=rtiCount+1
 if nmis<=2 then emu.log(('RTI %d frame %d PC %04x cycles %d'):format(nmis,frame(),RTI,dt)) end
end)
onwrite(0x610,0x610,function(a,v)
 if not enabled or finished then return end
 if v==1 then assert(taken and not saved.set); saved.set=true; flagSet=true
 else
  assert(v==0 and not taken and stage=='done')
  if delayed then assert(nmis-doneNmi>=2 and flagSet,'delay did not cover two NMIs') end
  clearTime=cyc()
  local old=flagSet and 1 or 0; clearN=nmis; flagSet=false; stage='cleared'
  emu.log(('CLEAR update %d frame %d old=%d postworkNMIs=%d'):format(turn,frame(),old,nmis-doneNmi))
 end
end)
onwrite(0x4016,0x4016,function(_,v)
 if not main or finished then return end
 assert(physical and not taken)
 if v==1 then assert(tx==0); tx=1; reads=0; input=0; strobes=strobes+1
 else assert(tx==1 and v==0); tx=2 end
end)
emu.addMemoryCallback(function(_,v)
 if not main or finished then return end
 assert(physical and tx==2 and reads<8); input=input|((v&1)<<reads); reads=reads+1
 if reads==8 then tx=0 end
end,emu.callbackType.read,0x4016,0x4016,emu.memType.nesMemory)
at(entry.sample,function() if not finished then startedSample=net() end end)
at(stop.sample-1,function()
 if not finished then assert(physical and reads==8); mmio[strobes]=net()+6-startedSample end
end)
onwrite(0x611,0x611,function(_,v)
 if not enabled or finished then return end
 assert(not taken)
 if v==0xa1 then
  assert(stage=='idle'); turn=turn+1; stage='started'; start=cyc(); startNmi=nmis
  if physical then assert(tx==0 and reads==8 and strobes==turn and input==want[turn][22], 'pad transaction or snapshot mismatch'); emu.log(('PAD %d strobe 1,0 reads=8 snapshot=%02x'):format(turn,input)) end
 elseif v==0xb2 then
  assert(stage=='started' and not active); row(turn); stage='done'; endWork=cyc(); doneNmi=nmis
 elseif v==0xc3 then
  assert(stage=='cleared' and flagSet and nmis==clearN+1 and nmis==rtiCount and resumed==nmis)
  row(turn); stage='idle'
  emu.log(('SYNC update=%d done_clear=%d clear_publish=%d new=%d'):format(turn,clearTime-endWork,cyc()-clearTime,nmis-clearN))
  local parts={}
  for _,k in ipairs({'player','actors','sight','shots','contacts'}) do
   table.insert(parts,k..'='..(sectionTime[k] or 0))
  end
  local callstr={}
  for _,k in ipairs({'move','actor','step','choose','tile','nearest','fire','advance','hit'}) do
   table.insert(callstr,k..'='..(counts[k] or 0))
  end
  emu.log(('HANDOFF %d frame=%d start=%d done=%d publish=%d interval=%d newNMI=%d bodyCPU=%d nmiInBody=%d sample=%d minSP=%02x maxDepth=%d chooseCPU=%d %s %s'):format(turn,frame(),start,endWork,cyc(),previousHandoff and cyc()-previousHandoff or 0,nmis,bodyTime,doneNmi-startNmi,mmio[turn] or 0,minSP,maxDepth,chooseTime,table.concat(parts,' '),table.concat(callstr,' ')))
  if loadCheck then
   local first=turn==1
   for k,v in pairs({move=1,actor=4,step=4,choose=first and 4 or 0,tile=6,nearest=first and 1 or 0,fire=1,advance=2,hit=4}) do
    assert((counts[k] or 0)==v,k..' invocation count')
   end
  end
  previousHandoff=cyc()
  if turn==#want then
   assert(nmis>=(loadCheck and 2 or 1) and nmis==rtiCount)
   finished=true; emu.log('VTLXX_MAZE_GAME_COMPLETE')
  end
 else error('unexpected stage marker') end
end)
at(gamecall,function()
 if finished then return end
 assert(stage=='started' and not active); active=true; cw=cyc(); ci=spent; cn=nmis; stamp=net(); counts={}; sectionTime={}; chooseTime=0; minSP=255; maxDepth=rd(depth)
end)
at(gamecall+3,function()
 if finished then return end
 assert(active); bodyTime=net()-stamp; active=false
 assert(not taken and cyc()-cw==bodyTime+spent-ci)
 emu.log(('JSR update=%d wall=%d nmi=%d count=%d net=%d'):format(turn,cyc()-cw,spent-ci,nmis-cn,bodyTime))
end)
for k,a in pairs(sections) do
 at(a,function() if active then tally[k]=net() end end)
 at(a+3,function() if active then sectionTime[k]=(sectionTime[k] or 0)+net()-tally[k] end end)
end
for _,k in ipairs({'move','actor','step','choose','tile','nearest','fire','advance','hit'}) do
 at(entry[k],function()
  if active then counts[k]=(counts[k] or 0)+1
   if k=='choose' then chooseStart=net() end
  end
 end)
end
-- Center decision called only via this JSR. Include JSR + RTS in the nested subtotal.
at(chooseReturn,function() if active then chooseTime=chooseTime+net()-chooseStart+6 end end)
onwrite(0x100,0x1ff,function(a) if active then minSP=math.min(minSP,a-0x101) end end)
onwrite(depth,depth,function(_,v) if active then maxDepth=math.max(maxDepth,v) end end)
