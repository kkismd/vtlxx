-- Natural #1171 death/victory routes, with static title/result cycling.
-- No state injection. Wait 137 updates for death; next game up, queue
-- right at y=180, up at x=84, and A edges every other update. The old
-- play-relative winning coordinate/score oracle is retained.
local seen={"title","play","dead","title","play","win","title","play"}
local start_samples,death,victory=0,137,244
local verified_nonstart,verified_hold=false,false
fixture.choose_input=function()
  local n=fixture.samples
  if fixture.scene=="boot" then return {start=true,a=true} end
  if fixture.scene~="play" then
    -- Hold Start across startup/result publication and ignore other buttons.
    -- Only a release then new Start may open the next screen.
    if n<3 then return {start=true,a=true} end
    if n<5 then return {a=true,b=true,select=true,left=true} end
    -- The second game's first real direction must be honoured; include Up
    -- on the title-exit sample as the first game sample may share a frame.
    return {start=true,a=fixture.play~=1,up=fixture.scene=="title" and fixture.play==1}
  end
  local w=fixture.n+1
  if fixture.play==1 then
    -- Keep the starter A depressed for several updates; release without
    -- another press, preserving the natural idle-player death trajectory.
    return {a=w<=4,start=w<=4 or w>=death}
  elseif fixture.play==2 then
    return {up=w==1 or w==24,right=w==16,a=w%2==0,start=w>=victory}
  end
  return {a=true,start=true,right=true}
end
fixture.on_scene=function()
  assert(seen[fixture.scenes]==fixture.scene,"scene order/duplicate reset")
  if fixture.scenes>1 and seen[fixture.scenes-1]~="play" then
    assert(start_samples>=6 and verified_hold and verified_nonstart,
           "held Start or unrelated button skipped static wait")
  end
  verified_nonstart,verified_hold=false,false
  if fixture.scene=="play" then
    start_samples=0
  elseif fixture.scene=="dead" or fixture.scene=="win" then
    assert(fixture.play==1 and fixture.scene=="dead" or fixture.play==2 and fixture.scene=="win",
           "terminal scene out of order")
    assert(score()==(fixture.scene=="dead" and 0 or 300),"wrong result score")
  end
end
fixture.on_sample=function()
  if fixture.scene~="play" then
    start_samples=fixture.samples
    assert(fixture.samples<20,"no transition after release/new Start")
  end
end
fixture.on_static_pad=function(pad)
  if fixture.samples<=3 then
    assert(pad&8~=0,"test must actually hold Start at the static screen")
    verified_hold=true
  elseif fixture.samples<=5 then
    assert(pad&8==0 and pad&0xf7~=0,"test must release Start with other buttons held")
    verified_nonstart=true
  end
end
fixture.on_update=function()
  local w=fixture.n
  if fixture.play==1 then
    assert(w<=death,"game updated after death")
    if w<=4 then
      assert(fixture.pad&1~=0,"test must actually hold A across title exit")
      assert(ram(0x318)&1==0,"title-exit held A fired")
      for slot=0,3 do assert(ram(0x428+slot)==0,"unexpected held-A shot") end
    end
    if w==death then
      hud(0,3,"DEAD")
      assert(phase()==2 and sprite(0)==255 and sprite(3)==255,"death update did not publish")
    else assert(phase()==0,"unexpected early death") end
  elseif fixture.play==2 then
    assert(w<=victory,"game updated after victory")
    if w==1 then assert(ram(0x301)==20 and ram(0x401)==195 and ram(0x308)==0,
                        "first actual direction lost") end
    local points=w>=victory and 300 or w>=124 and 200 or w>=99 and 100 or 0
    hud(points,3-points//100,w==victory and "WIN" or "RUN")
    if w==victory then
      assert(phase()==1 and sprite(0)==111 and sprite(1)==3 and sprite(3)==84,"victory publication")
      for i=8,16,4 do assert(sprite(i)==255,"winning screen must hide enemies") end
    else assert(phase()==0,"unexpected terminal phase") end
  elseif fixture.play==3 then
    assert(phase()==0 and fixture.scenes==8 and ram(0x318)&1==0,
           "third game did not start cleanly")
    fixture.finish("MAZE_ENDINGS_OK")
  end
end
