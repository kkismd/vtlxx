-- Same checked Lua program as #946 above. These extra, read-only observations
-- only concern its two representative updates; net() excludes measured NMI.
local bodyStart,spentStart,nmiStart,measure=nil,nil,nil,false
local seen,cost,since={},{},{}
local finishedWait=false
local doneAt,clearAt,doneCount,clearCount=0,0,0,0
at(gamecall,function()
 if not finished then
  local expected=turn==1 and initial or want[1]
  for i,w in ipairs(expected) do assert(rd(storage+i-1)+256*rd(storage+255+i)==w) end
  local bx=rd(storage+6); local cx=rd(storage+7)
  assert(bx==(turn==1 and 40 or 42) and cx==(turn==1 and 100 or 102))
  for i=8,14 do assert(rd(storage+256+i)==1) end
  for i=16,19 do assert(rd(storage+i)==(turn==1 and 0 or 15)) end
  emu.log(('BEFORE update=%d live=7 bulletX=%d,%d NPCremaining=%d'):format(turn,bx,cx,rd(storage+16)))
  bodyStart=cyc(); spentStart=spent; nmiStart=nmis; measure=true; seen={}; cost={}; since={}
 end
end)
at(gamecall+3,function()
 if not measure then return end
 measure=false
 local wall=cyc()-bodyStart; local intr=spent-spentStart
 emu.log(('EXACT update=%d wall=%d nmi=%d count=%d net=%d'):format(turn,wall,intr,nmis-nmiStart,wall-intr))
 local keys={}
 for k in pairs(sitepc) do table.insert(keys,k) end
 table.sort(keys)
 local v={}
 for _,k in ipairs(keys) do
  assert(since[k]==nil)
  table.insert(v,k..':'..(seen[k] or 0)..':'..(cost[k] or 0))
 end
 if #v>0 then emu.log('SITES '..turn..' '..table.concat(v,' ')) end
end)
for k,p in pairs(sitepc) do
 at(p[1],function() if measure then
  assert(not since[k]); since[k]=net(); seen[k]=(seen[k] or 0)+1
 end end)
 at(p[1]+p[2],function() if measure and since[k] then
  cost[k]=(cost[k] or 0)+net()-since[k]; since[k]=nil
 end end)
end
onwrite(0x610,0x610,function(_,v)
 if enabled and v==0 then clearAt=cyc(); clearCount=nmis end
end)
onwrite(0x611,0x611,function(_,v)
 if enabled and v==0xb2 then doneAt=cyc(); doneCount=nmis end
 if not finishedWait and enabled and v==0xc3 and turn<=#want and clearAt>0 then
  emu.log(('WAIT update=%d doneClearWall=%d delayNMI=%d clearPublishWall=%d freshNMI=%d'):format(turn,clearAt-doneAt,clearCount-doneCount,cyc()-clearAt,nmis-clearCount))
  if turn==#want then finishedWait=true end
  clearAt=0
 end
end)
