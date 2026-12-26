-- Real 1P, unmodified #1171 layout. No direct state writes.
-- From the new player start, waiting lets enemy 1 reach us at sample 137.
-- After Start, go up, queue right for the passage at y=180, then queue up
-- for x=84. Keep pressing/releasing A (every second sample). This leaves
-- the player at (84,112), firing up, and all three enemies eventually die.
-- Sample numbers and scores below are from the map and 1px actor/2px shot
-- rules, independently modeled before running the ROM.
local n, published, dma_frame, scroll = 0, 0, nil, 0
local death, first_restart, victory, second_restart = 137, 141, 141+244, 390
local frozen, last_frame = nil, nil
local function time()
  local s=emu.getState()
  return s['ppu.frameCount'],s['ppu.scanline'],s['ppu.cycle']
end
local function vblank(sl,d)
  return (sl==241 and d>1) or (sl>=242 and sl<=260)
end
local function sprite(i) return emu.read(i,emu.memType.nesSpriteRam) end
local function ram(i) return emu.read(i,emu.memType.nesInternalRam) end
local function hud(score,enemies,phase)
  local text=string.format('S:%05d E:%d %s',score,enemies,phase)
  local tiles={[' ']=0,S=26,[':']=27,E=28,R=29,U=30,N=31,W=32,I=33,D=34,A=35}
  for i=1,16 do
    local char=text:sub(i,i)
    local expected=char=='' and 0 or tiles[char] or (16+tonumber(char))
    assert(emu.read(0x380+i-1,emu.memType.nesNametableRam)==expected,
           string.format('sample %d: HUD column %d (%s)',n,i,text))
  end
end
local function check_restart()
  -- Start publishes restart itself without a same-update move.
  local expected={{20,196,4},{228,196,8},{52,84,14},{116,84,14},{180,84,11}}
  for i,p in ipairs(expected) do
    local offset=(i-1)*4
    assert(sprite(offset)==p[2]-1 and sprite(offset+1)==p[3]
           and sprite(offset+2)==0 and sprite(offset+3)==p[1],
           'restart must restore each actor to its new initial position and heading')
  end
  for i=20,252,4 do assert(sprite(i)==255,'restart must hide all shots and unused sprites') end
  assert(ram(0x319)==4 and ram(0x419)==0 and ram(0x31a)==4,
         'restart must clear movement and pending heading')
  for k=0,7 do assert(ram(0x428+k)==0,'restart must clear every shot slot') end
end
emu.addEventCallback(function()
  local sample=n+1
  local w=sample-first_restart
  local active=w>0 and sample<=victory
  emu.setInput({up=active and (w==1 or w==24),right=active and w==16,
                a=active and w%2==0,start=sample==first_restart or sample==second_restart},0)
end,emu.eventType.inputPolled)
emu.addMemoryCallback(function(_,v)
  if v==1 then
    if n<=second_restart then
      assert(dma_frame==nil and published==n,'new sample before previous publication')
    end
    n=n+1
  end
end,emu.callbackType.write,0x4016)
emu.addMemoryCallback(function(_,v)
  if n>second_restart then return end
  local f,sl,d=time()
  assert(n>0 and v==2 and dma_frame==nil and vblank(sl,d),'unexpected OAM DMA')
  dma_frame,scroll=f,0
end,emu.callbackType.write,0x4014)
emu.addMemoryCallback(function(_,v)
  if dma_frame==nil then return end
  local f,sl,d=time()
  assert(f==dma_frame and vblank(sl,d) and v==0,'scroll outside DMA VBlank')
  scroll=scroll+1
  if scroll~=2 then return end
  dma_frame=nil
  published=published+1
  assert(n==published,'sample must publish exactly once')
  assert(last_frame==nil or f>last_frame,'repeated publication in a frame')
  last_frame=f
  local won=n>=victory and n<second_restart
  local dead=n>=death and n<first_restart
  local w=n-first_restart
  local score=won and 300 or (n>first_restart and n<second_restart and
                            (w>=124 and 200 or w>=99 and 100 or 0) or 0)
  local phase=dead and 'DEAD' or won and 'WIN' or 'RUN'
  hud(score,3-score//100,phase)
  assert(ram(0x317)==(dead and 2 or won and 1 or 0),'game phase differs from HUD')
  if dead or won then
    if dead then
      assert(sprite(0)==255 and sprite(3)==255,'dead player still visible')
    else
      assert(sprite(0)==111 and sprite(1)==3 and sprite(3)==84,'winning player position')
      for i=8,16,4 do assert(sprite(i)==255,'winning screen must hide enemies') end
    end
    if n==death or n==victory then
      frozen={}
      for i=0,255 do frozen[i]=sprite(i) end
    else
      for i=0,255 do assert(sprite(i)==frozen[i],'terminal frame did not freeze') end
    end
  elseif n==first_restart or n==second_restart then
    check_restart()
    if n==second_restart then emu.log('MAZE_ENDINGS_OK') end
  end
end,emu.callbackType.write,0x2005)
