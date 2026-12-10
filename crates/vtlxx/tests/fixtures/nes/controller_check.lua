-- Observe one independently scheduled controller run against the production ROM.
local input_start = __INPUT_START__
local input_end = __INPUT_END__
local input_dx = __INPUT_DX__
local input_dy = __INPUT_DY__
local check_until = __CHECK_UNTIL__
local marker = "VTLXX_NES_CONTROLLER_COMPLETE"

local function time()
  local s=emu.getState()
  return s['ppu.frameCount'],s['ppu.scanline'],s['ppu.cycle']
end

local enabled, enable_frame = false, nil
local current, transactions, dmas, oamaddr_writes = nil, {}, {}, {}
local expected_x, expected_y = 64, 48
local checked_frames = 0
local latest_dma_end = 0

local function safe_vblank(scanline, dot)
  return (scanline==241 and dot>1) or (scanline>=242 and scanline<=260)
end

emu.addMemoryCallback(function(a,v)
  local f,sl,d=time()
  if a==0x2000 and (v & 0x80)~=0 then
    assert(not enabled, 'duplicate NMI enable')
    enabled, enable_frame = true, f
    assert(emu.read(0,emu.memType.nesPaletteRam)==0x0f,
           'backdrop palette was not initialized: '..tostring(emu.read(0,emu.memType.nesPaletteRam)))
    assert(emu.read(17,emu.memType.nesPaletteRam)==0x30, 'sprite palette was not initialized')
    assert(emu.read(0,emu.memType.nesSpriteRam)==111 and emu.read(1,emu.memType.nesSpriteRam)==1
       and emu.read(2,emu.memType.nesSpriteRam)==0 and emu.read(3,emu.memType.nesSpriteRam)==128,
       'initial OAM entry differs from (128,112), tile 1')
    emu.log(string.format('controller enabled frame=%d scanline=%d dot=%d',f,sl,d))
    return
  end
  if enabled then
    assert(a~=0x2000 and a~=0x2001 and a~=0x2005 and a~=0x2006 and a~=0x2007,
           string.format('main changed PPU state after NMI enable: $%04x',a))
    assert(a~=0x4010 and a~=0x4015, 'DMC/APU state changed after NMI enable')
  end
  if a==0x4016 then
    if v==1 then
      assert(current==nil, 'nested controller strobe')
      current={frame=f, phase=1, reads=0}
      transactions[f]=current
    else
      assert(v==0 and current and current.frame==f and current.phase==1,
             'controller strobe must be one then zero in the NMI frame')
      current.phase=2
    end
  elseif a==0x2003 then
    assert(v==0, 'OAMADDR must be reset to zero before DMA')
    oamaddr_writes[f]=(oamaddr_writes[f] or 0)+1
  elseif a==0x4014 then
    assert(v==2, 'OAM DMA must use page $02')
    assert(dmas[f]==nil, 'duplicate OAM DMA in one frame')
    assert(safe_vblank(sl,d), string.format('DMA started outside VBlank frame=%d scanline=%d dot=%d',f,sl,d))
    if enabled and f>enable_frame then
      assert(current and current.frame==f and current.phase==2 and current.reads==8,
             'DMA did not follow one strobe and exactly eight controller reads')
      current.phase=3
      current=nil
    end
    dmas[f]={page=v, count=0, start_scanline=sl, start_dot=d}
  elseif a==0x2004 then
    local dma=dmas[f]
    assert(dma, 'OAM write occurred without a same-frame DMA')
    local i=dma.count
    assert(i<256, 'more than 256 OAM writes in one DMA')
    dma.count=i+1
    if dma.count==256 then
      assert(safe_vblank(sl,d), string.format('DMA did not finish in VBlank frame=%d scanline=%d dot=%d',f,sl,d))
      dma.end_scanline, dma.end_dot=sl,d
      latest_dma_end=math.max(latest_dma_end,sl)
    end
  end
end,emu.callbackType.write,0x2000,0x4016,emu.memType.nesMemory)

emu.addMemoryCallback(function(a,v)
  if a~=0x4016 then return end
  local f=time()
  assert(current and current.frame==f and current.phase==2 and current.reads<8,
         'unexpected controller read outside the eight-read serial transaction')
  current.reads=current.reads+1
end,emu.callbackType.read,0x4016,0x4016,emu.memType.nesMemory)

local function check_oam()
  assert(emu.read(0,emu.memType.nesSpriteRam)==63+expected_y, 'OAM Y differs from expected coordinate')
  assert(emu.read(1,emu.memType.nesSpriteRam)==1, 'sprite tile changed')
  assert(emu.read(2,emu.memType.nesSpriteRam)==0, 'sprite attribute changed')
  assert(emu.read(3,emu.memType.nesSpriteRam)==64+expected_x, 'OAM X differs from expected coordinate')
  for sprite=1,63 do
    assert(emu.read(sprite*4,emu.memType.nesSpriteRam)==0xff,
           'nonzero Y byte could expose unused sprite '..sprite)
  end
  assert(emu.read(0x200,emu.memType.nesInternalRam)==63+expected_y
     and emu.read(0x203,emu.memType.nesInternalRam)==64+expected_x,
     'NMI-owned OAM shadow differs from expected coordinate')
end

emu.addEventCallback(function()
  local f=time()
  if not enabled or f<enable_frame+1 or f>check_until then return end
  local transaction_frame=f-1
  local dma=dmas[transaction_frame]
  assert(dma and dma.page==2 and dma.count==256 and dma.end_scanline,
         'missing or incomplete same-VBlank DMA on expected frame '..transaction_frame)
  assert(oamaddr_writes[transaction_frame]==1, 'expected exactly one OAMADDR reset per frame')
  if transaction_frame>enable_frame then
    local t=transactions[transaction_frame]
    assert(t and t.phase==3 and t.reads==8, 'missing strobe or eight controller reads on frame '..transaction_frame)
    if transaction_frame>=input_start and transaction_frame<=input_end then
      expected_x=(expected_x+input_dx)&127
      expected_y=(expected_y+input_dy)&127
    end
  end
  check_oam()
  checked_frames=checked_frames+1
  if f==check_until then
    assert(checked_frames==check_until-enable_frame, 'expected-frame observation has a gap')
    emu.log(string.format('controller verified enable=%d input=%d..%d final=(%d,%d) frames=%d latest_dma_end_scanline=%d',
      enable_frame,input_start,input_end,expected_x,expected_y,checked_frames,latest_dma_end))
    emu.log(marker)
  end
end,emu.eventType.endFrame)
