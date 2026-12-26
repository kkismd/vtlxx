-- Current maze, unmodified product ROM, real pad (no RAM injection).
-- Independent geometry oracle: columns/rows below are 0-based map cells.
-- 1 = passage, 0 = wall; each cell occupies four 8x8 background tiles.
local rows = {
  "0000000000000000", "0111111111111110", "0100010001000010",
  "0111111101111010", "0100010001000010", "0101111111111110",
  "0101000100010010", "0111111111111010", "0100010000010010",
  "0111011111111110", "0100010001000010", "0111111111111110",
  "0100000000000010", "0000000000000000"
}
local samples, reads, dma, scroll, complete = 0, 0, false, 0, 0
local enabled, publication_frame, finished = false, nil, false
local initial = {{20,196,1}, {228,196,1}, {52,84,3}, {116,84,3}, {180,84,0}}
local function ram(i) return emu.read(i, emu.memType.nesInternalRam) end
local function sprite(i) return emu.read(i, emu.memType.nesSpriteRam) end
local function vram(i) return emu.read(i, emu.memType.nesNametableRam) end
local function vblank(s)
  return (s["ppu.scanline"] == 241 and s["ppu.cycle"] > 1)
    or (s["ppu.scanline"] >= 242 and s["ppu.scanline"] <= 260)
end

-- NMI is enabled only after bginit and restart and before the first sample.
-- Check the initialized state rather than the already moving NPCs on sample 1.
emu.addMemoryCallback(function(_, v)
  if enabled or v & 0x80 == 0 then return end
  enabled = true
  for i, actor in ipairs(initial) do
    assert(ram(0x300+i)==actor[1] and ram(0x400+i)==actor[2]
       and ram(0x307+i)==actor[3] and ram(0x407+i)==1,
       "initial actor placement/direction/live: "..i)
  end
  for y=0,27 do
    for x=0,31 do
      local row, col = y//2+1, x//2+1
      local expected = tonumber(rows[row]:sub(col,col))+1
      assert(vram(y*32+x)==expected,
             string.format("maze background tile (%d,%d) expected %d", x,y,expected))
    end
  end
  for i=896,1023 do assert(vram(i)==0, "initial blank HUD/attributes: "..i) end
end, emu.callbackType.write, 0x2000)

-- Tap up on sample 7. Queue right while still moving up on sample 14;
-- enter row 11 at (20,180) then take the turn on sample 23.
-- Queue up at x=27 on sample 30, release it, and shoot on sample 36.
-- Row 10 above columns 2..4 is walled. The first open exit in that
-- direction comes at column 5 (84,180), and the turn succeeds on 87.
emu.addEventCallback(function()
  emu.setInput({up=samples==6 or samples==29, right=samples==13,
                a=samples==35 or samples==36}, 0)
end, emu.eventType.inputPolled)
emu.addMemoryCallback(function(_, v)
  if not enabled or finished then return end
  if v==1 then
    assert(complete==samples, "previous sample did not publish")
    samples, reads = samples+1, 0
  end
end, emu.callbackType.write, 0x4016)
emu.addMemoryCallback(function()
  if not enabled or finished then return end
  reads=reads+1
end, emu.callbackType.read, 0x4016)
emu.addMemoryCallback(function(_, v)
  if not enabled or finished then return end
  assert(samples==complete+1 and reads==8 and not dma, "one pad sample per DMA")
  assert(v==2 and vblank(emu.getState()), "DMA page or VBlank")
  dma, scroll = true, 0
end, emu.callbackType.write, 0x4014)

local min_margin
emu.addMemoryCallback(function(_, v)
  if not dma or finished then return end
  assert(v==0, "scroll restoration")
  scroll = scroll+1
  if scroll~=2 then return end
  dma=false
  local state=emu.getState()
  local frame=state["ppu.frameCount"]
  assert(vblank(state), "HUD/scroll not completed in VBlank")
  if publication_frame then
    assert(frame==publication_frame+1, "representative update missed publication frame")
  end
  publication_frame=frame
  local margin=(261*341-state["ppu.scanline"]*341-state["ppu.cycle"])//3
  min_margin=not min_margin and margin or math.min(min_margin,margin)
  complete=complete+1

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
  for i=0,255 do
    -- The PPU implements only bits 7,6,5,1,0 of an attribute byte.
    local shadow=ram(0x200+i)
    if i%4==2 then shadow=shadow&0xe3 end
    assert((i%4==2 and sprite(i)&0xe3 or sprite(i))==shadow,
           "OAM shadow/bus mismatch: "..i)
  end
  if samples==89 then
    finished=true
    emu.log(string.format("current maze: %d publications, minimum VBlank margin %d cycles",complete,min_margin))
    emu.log("MAZE_TURN_OK")
  end
end, emu.callbackType.write, 0x2005)
