-- Real pad, unmodified ROM. Count game samples (not frames since RESET).
-- Tap right on sample 7, down on 15, and fire on 21 while still facing right.
local samples, dma, scroll = 0, false, 0
emu.addMemoryCallback(function(_, v)
  if v == 1 then samples = samples + 1 end
end, emu.callbackType.write, 0x4016)
emu.addEventCallback(function()
  emu.setInput({right=samples==6, down=samples==14, a=samples==20}, 0)
end, emu.eventType.inputPolled)

emu.addMemoryCallback(function() dma, scroll = true, 0 end, emu.callbackType.write, 0x4014)
local function sprite(i) return emu.read(i, emu.memType.nesSpriteRam) end
emu.addMemoryCallback(function()
  if not dma then return end
  scroll = scroll + 1
  if scroll ~= 2 then return end
  dma = false
  if samples > 73 then return end
  -- Top-row passages form a straight line. Down from columns 2..4 is
  -- blocked; the first open passage after our tap at x=28 is column 5.
  local x = 20 + math.min(64, math.max(0, samples-6))
  local y = 20 + math.max(0, samples-70)
  assert(sprite(3)==x and sprite(0)==y-1 and sprite(1)==(y==20 and 4 or 5),
         string.format('sample %d: expected player (%d,%d) and its actual heading', samples,x,y))
  if samples==21 or samples==22 then
    -- Fired from (35,20) facing right, NOT toward the queued passage.
    assert(sprite(23)==41+2*(samples-21) and sprite(20)==23 and sprite(21)==15,
           'shot must follow actual heading, not the pending turn')
  end
  if samples==73 then emu.log("MAZE_TURN_OK") end
end, emu.callbackType.write, 0x2005)
