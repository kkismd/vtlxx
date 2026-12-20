-- Read-only on the two fixed load turns. Attribute each generated instruction
-- up to the next generated instruction (a runtime JSR includes that callee).
-- The finite range contains only the game owners, not shell or compiler.
local lastPC,lastTime,window,sum,count=nil,nil,false,{},{}
local function stamp(pc)
 local now=net()
 if lastPC then
  local t=now-lastTime; assert(t>0)
  sum[lastPC]=(sum[lastPC] or 0)+t; count[lastPC]=(count[lastPC] or 0)+1
 end
 lastPC,lastTime=pc,now
end
at(gamecall,function()
 if not finished then
  assert(not window);window=true;sum={};count={};stamp(gamecall)
 end
end)
emu.addMemoryCallback(function(pc)
 if window and not taken then stamp(pc) end
end,emu.callbackType.exec,entry.tile,stop.game)
at(gamecall+3,function()
 if not window then return end
 stamp(nil);window=false
 local lines={}
 for pc=entry.tile,stop.game do
  if sum[pc] then lines[#lines+1]=('PC %d %04x %d %d'):format(turn,pc,count[pc],sum[pc]) end
 end
 lines[#lines+1]=('PC %d %04x %d %d'):format(turn,gamecall,count[gamecall],sum[gamecall])
 emu.log(table.concat(lines,'\n'))
end)
