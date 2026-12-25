-- Unmodified product ROM, real 1P. The player remains at (20,20), facing
-- right along the first corridor. Fire on samples 2, 5, 7, 9; hold on 3,
-- then press a fifth time on 11. No player bullet can hit anything yet.
local n, publish, scroll = 0, false, 0
local pressed = {[2]=true,[3]=true,[5]=true,[7]=true,[9]=true,[11]=true}
emu.addEventCallback(function()
  emu.setInput({a=pressed[n+1] or false}, 0)
end, emu.eventType.inputPolled)
emu.addMemoryCallback(function(_,v) if v==1 then n=n+1 end end, emu.callbackType.write, 0x4016)
emu.addMemoryCallback(function() publish=true;scroll=0 end, emu.callbackType.write, 0x4014)
local function ram(i) return emu.read(i,emu.memType.nesInternalRam) end
local function sprite(i) return emu.read(i,emu.memType.nesSpriteRam) end
emu.addMemoryCallback(function()
  if not publish then return end
  scroll=scroll+1
  if scroll~=2 then return end
  publish=false
  if n>12 then return end
  local fired=false
  for id,born in ipairs({2,5,7,9}) do
    local slot=id-1
    local i=4*(5+slot)
    if n>=born then
      local x=24+2*(n-born+1)
      assert(ram(0x428+slot)==1 and ram(0x328+slot)==1,'player slot active/right')
      assert(ram(0x320+slot)==x and ram(0x420+slot)==24,'independent trajectory')
      assert(sprite(i)==23 and sprite(i+1)==15 and sprite(i+2)==0 and sprite(i+3)==x,
             'published player shot')
      fired=fired or n==born
    else
      assert(ram(0x428+slot)==0 and sprite(i)==255,'premature shot/held A')
    end
  end
  -- The ally walks right 1px/update from x=84. With three live enemies
  -- it has sight on every sample here: fill IDs 4..7 in the first four.
  for born=1,4 do
    local slot=3+born
    if n>=born then
      local x=88+born+2*(n-born+1)
      assert(ram(0x428+slot)==1 and ram(0x328+slot)==1,'ally slot active/right')
      assert(ram(0x320+slot)==x and ram(0x420+slot)==24,'independent ally trajectory')
      assert(sprite(4*(5+slot)+3)==x,'ally shot OAM order')
    else
      assert(ram(0x428+slot)==0,'premature ally shot')
    end
  end
  assert((ram(0x318)&2)==(n<=4 and 2 or 0),'full ally pool does not borrow player slots')
  assert((ram(0x318)&1)==(fired and 1 or 0),'fire event only on successful allocation')
  if n==12 then emu.log('MAZE_VOLLEYS_OK') end
end, emu.callbackType.write, 0x2005)
