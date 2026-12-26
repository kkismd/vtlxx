-- Real pad; preserve the published #1171 turn/held-A oracle.
-- Start on the title only after a released sample. Tap up on game update 7,
-- queue right on 14, then up on 30, and fire along the actual direction on 36.
fixture.choose_input=function()
  if fixture.scene=="title" then return {start=fixture.samples>=1} end
  local n=fixture.n
  return {up=n==6 or n==29,right=n==13,a=n==35 or n==36}
end
fixture.on_update=function()
  local samples=fixture.n
  local x=20+math.min(64,math.max(0,samples-22))
  local y=196-math.min(16,math.max(0,samples-6))-math.max(0,samples-86)
  local heading=samples<7 and 1 or ((samples<23 or samples>=87) and 0 or 1)
  assert(sprite(3)==x and sprite(0)==y-1 and sprite(1)==3+heading,
         string.format("sample %d: expected player (%d,%d) heading %d",samples,x,y,heading))
  assert(ram(0x301)==x and ram(0x401)==y and ram(0x308)==heading,
         "player game state differs from publication")
  if samples>=30 and samples<=86 then
    assert(ram(0x319)==0, "released up request must survive closed junctions")
  elseif samples>=87 then
    assert(ram(0x319)==4, "successful turn must consume the request")
  end
  if samples==36 or samples==37 then
    -- Fired from (34,180) facing right, NOT toward the pending up turn.
    -- Holding A on the next sample must not create a second shot.
    local shot_x=40+2*(samples-36)
    assert(sprite(23)==shot_x and sprite(20)==183 and sprite(21)==15,
           "shot must follow actual direction, not the pending turn")
    assert(sprite(24)==255 and ram(0x429)==0, "held A must not repeat")
    assert((ram(0x318)&1)==(samples==36 and 1 or 0),"one rising-edge fire event")
  end
  if samples==89 then fixture.finish("MAZE_TURN_OK") end
end
