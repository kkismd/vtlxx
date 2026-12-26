-- Limited-state test on the current product ROM and map (not a route
-- from the normal spawn). Real A edges on 2/5/7/9 and 11, hold on 3.
local pressed={[2]=true,[3]=true,[5]=true,[7]=true,[9]=true,[11]=true}
fixture.choose_input=function()
  if fixture.scene=="title" then return {start=fixture.samples>=1} end
  return {a=pressed[fixture.n+1] or false}
end
-- Place three actors once, after the independent natural spawn/publication
-- checks and at the first real game strobe, before any game update.
-- Row 11 is a continuous open corridor including columns 1, 5 and 9.
fixture.on_sample=function()
  if fixture.scene~="play" or fixture.n~=1 then return end
  local mem=emu.memType.nesInternalRam
  for id,pos in ipairs({{20,196},{228,196},{52,84},{116,84},{180,84}}) do
    assert(emu.read(0x300+id,mem)==pos[1] and emu.read(0x400+id,mem)==pos[2],
           'unexpected actual spawn before volley setup: actor '..id)
  end
  for id,x in ipairs({20,84,148}) do
    emu.write(0x300+id,x,mem)
    emu.write(0x400+id,180,mem)
  end
end
fixture.on_update=function()
  local n=fixture.n
  local fired=false
  for id,born in ipairs({2,5,7,9}) do
    local slot=id-1
    local i=4*(5+slot)
    if n>=born then
      local x=24+2*(n-born+1)
      assert(ram(0x428+slot)==1 and ram(0x328+slot)==1,'player slot active/right')
      assert(ram(0x320+slot)==x and ram(0x420+slot)==184,'independent trajectory')
      assert(sprite(i)==183 and sprite(i+1)==15 and sprite(i+2)==0 and sprite(i+3)==x,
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
      assert(ram(0x320+slot)==x and ram(0x420+slot)==184,'independent ally trajectory')
      local i=4*(5+slot)
      assert(sprite(i)==183 and sprite(i+1)==15 and sprite(i+2)==0 and sprite(i+3)==x,
             'ally shot OAM order and trajectory')
    else
      assert(ram(0x428+slot)==0 and sprite(4*(5+slot))==255,'premature ally shot')
    end
  end
  assert((ram(0x318)&2)==(n<=4 and 2 or 0),'full ally pool does not borrow player slots')
  assert((ram(0x318)&1)==(fired and 1 or 0),'fire event only on successful allocation')
  if n==12 then fixture.finish("MAZE_VOLLEYS_OK") end
end
