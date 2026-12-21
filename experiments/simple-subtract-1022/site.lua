-- Uses the formal test's net clock (wall cycles minus NMI), no guest writes.
local visits,cost,entered,stamp,in_game=0,0,nil,0,false
local wall,nmi_start
at(gamecall,function()
 if finished then return end
 in_game=true; visits=0; cost=0; stamp=net(); wall=cyc(); nmi_start=nmis
end)
at(subPC,function()
 if in_game then
  assert(not taken and not entered)
  entered=net(); visits=visits+1
 end
end)
at(subEnd,function()
 if in_game and entered then
  assert(not taken)
  cost=cost+net()-entered
  entered=nil
 end
end)
at(gamecall+3,function()
 if in_game then
  assert(not entered)
  in_game=false
  local body=net()-stamp
  emu.log(('SUB %d %d %d %d %d %d %d'):format(turn,visits,cost,body,cyc()-wall,nmis-nmi_start,cyc()-wall-body))
 end
end)
